import os
import logging
import re
from datetime import datetime
from collections import Counter
import uuid
from urllib.parse import urlparse, urljoin
import threading
import requests
from bs4 import BeautifulSoup
from flask import Flask, render_template, request, redirect, url_for, jsonify, flash, current_app
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, JSON
from sqlalchemy.orm import relationship

# Configure logging
logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)

# Create Flask application
app = Flask(__name__)

# Database configuration
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "a-default-secret-key")
db_url = os.environ.get("DATABASE_URL")
if db_url:
    app.config["SQLALCHEMY_DATABASE_URI"] = db_url
    logger.info(f"Using database: {db_url.split('@')[-1] if '@' in db_url else 'PostgreSQL'}")
else:
    logger.warning("DATABASE_URL environment variable not found.")
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
    logger.warning("Using in-memory SQLite as fallback (data will be lost when the app stops).")

app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
    "pool_recycle": 300,
    "pool_pre_ping": True,
}
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

# Initialize SQLAlchemy
db = SQLAlchemy(app)

# Database Models
class Document(db.Model):
    """Model for storing scraped documents"""
    __tablename__ = 'documents'
    
    id = Column(String(36), primary_key=True)  # UUID as string
    url = Column(String(2048), nullable=False)
    title = Column(String(500), nullable=False)
    description = Column(Text, nullable=True)
    text = Column(Text, nullable=False)
    category = Column(String(100), nullable=False)
    timestamp = Column(DateTime, default=datetime.utcnow)
    domain = Column(String(255), nullable=False)
    scrape_type = Column(String(50), nullable=False)
    crawl_id = Column(String(36), ForeignKey('crawl_status.id'), nullable=True)
    
    # Store page links for crawled documents (JSON field)
    page_links = Column(JSON, nullable=True)
    
    def to_dict(self):
        """Convert the document to a dictionary"""
        return {
            'id': self.id,
            'url': self.url,
            'title': self.title,
            'description': self.description,
            'text': self.text,
            'category': self.category,
            'timestamp': self.timestamp.isoformat() if self.timestamp else None,
            'domain': self.domain,
            'scrape_type': self.scrape_type,
            'crawl_id': self.crawl_id,
            'page_links': self.page_links
        }

class CrawlStatus(db.Model):
    """Model for tracking website crawl status"""
    __tablename__ = 'crawl_status'
    
    id = Column(String(36), primary_key=True)  # UUID as string
    url = Column(String(2048), nullable=False)
    status = Column(String(50), nullable=False)  # 'in_progress', 'completed', 'failed'
    pages_scraped = Column(Integer, default=0)
    total_pages = Column(String(50), nullable=True)  # Could be 'unknown' for full_site
    start_time = Column(DateTime, nullable=False)
    end_time = Column(DateTime, nullable=True)
    error = Column(Text, nullable=True)
    scrape_type = Column(String(50), nullable=False)
    
    # Relationship with documents
    documents = relationship('Document', 
                            primaryjoin='Document.crawl_id == CrawlStatus.id',
                            backref='crawl',
                            lazy='dynamic')
    
    def to_dict(self):
        """Convert the crawl status to a dictionary"""
        return {
            'crawl_id': self.id,
            'url': self.url,
            'status': self.status,
            'pages_scraped': self.pages_scraped,
            'total_pages': self.total_pages,
            'start_time': self.start_time.isoformat() if self.start_time else None,
            'end_time': self.end_time.isoformat() if self.end_time else None,
            'error': self.error,
            'scrape_type': self.scrape_type,
            'document_ids': [doc.id for doc in self.documents.all()]
        }

# Create database tables
with app.app_context():
    db.create_all()
    logger.info("Database tables created.")

# Scraper class
class Scraper:
    """A class to handle web scraping and document storage"""
    
    def __init__(self):
        """Initialize the scraper"""
        self.logger = logging.getLogger(__name__)
        
        # In-memory cache for crawl status (for ongoing operations)
        self.crawl_status_cache = {}
        
    def scrape_url(self, url, category='General', scrape_type='single', max_pages=None):
        """
        Scrape content from a given URL or website and store it
        
        Args:
            url (str): The URL to scrape
            category (str): Category to assign to the document
            scrape_type (str): Type of scraping - 'single', 'full_site', or 'limited'
            max_pages (int, optional): Maximum number of pages to scrape if scrape_type is 'limited'
            
        Returns:
            str or list: The document ID(s) of the scraped content
        """
        self.logger.info(f"Scraping {url} with type: {scrape_type}")
        
        # Handle different scraping types
        if scrape_type == 'single':
            return self._scrape_single_page(url, category)
        elif scrape_type in ['full_site', 'limited']:
            # Start asynchronous crawling
            crawl_id = str(uuid.uuid4())
            
            # Create crawl status in database
            crawl_status = CrawlStatus(
                id=crawl_id,
                url=url,
                status='in_progress',
                pages_scraped=0,
                total_pages=str(max_pages) if scrape_type == 'limited' else 'unknown',
                start_time=datetime.utcnow(),
                scrape_type=scrape_type
            )
            db.session.add(crawl_status)
            db.session.commit()
            
            # Use in-memory cache for active crawls
            self.crawl_status_cache[crawl_id] = {
                'crawl_id': crawl_id,
                'status': 'in_progress',
                'url': url,
                'pages_scraped': 0,
                'document_ids': [],
                'scrape_type': scrape_type
            }
            
            # Create application context for the thread
            app_context = app.app_context()
            
            # Start the crawl in a separate thread with app context
            def run_with_context():
                with app_context:
                    self._crawl_website(url, category, max_pages, crawl_id)
            
            thread = threading.Thread(
                target=run_with_context,
                daemon=True
            )
            thread.start()
            
            return crawl_id
        elif scrape_type == 'sitemap':
            return self._generate_sitemap(url, category)
        else:
            raise ValueError(f"Invalid scrape type: {scrape_type}")
    
    def _scrape_single_page(self, url, category):
        """Scrape a single page and return the document ID"""
        try:
            # Validate URL
            parsed_url = urlparse(url)
            if not parsed_url.scheme or not parsed_url.netloc:
                raise ValueError("Invalid URL format")
                
            # Fetch the URL
            response = requests.get(url, timeout=10)
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # Extract title - ensure we never have a null title
            title = soup.title.string if soup.title else f"Page at {url}"
            # Make sure title is never None or empty
            if not title or title.strip() == "":
                title = f"Page at {url}"
            
            # Extract meta description
            meta_description = ""
            meta_tag = soup.find('meta', attrs={'name': 'description'}) or soup.find('meta', attrs={'property': 'og:description'})
            if meta_tag and 'content' in meta_tag.attrs:
                meta_description = meta_tag['content']
            
            # Extract content - more comprehensive approach
            # First try to get content from article or main tags
            main_content = ""
            main_elements = soup.select('article, main, .content, .main-content, #content, #main')
            
            if main_elements:
                # If we found main content containers, extract from them
                for element in main_elements:
                    main_content += element.get_text(separator='\n', strip=True) + "\n\n"
            else:
                # Fall back to extracting from common content tags
                content_tags = soup.find_all(['p', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'li', 'pre', 'code', 'blockquote'])
                main_content = '\n'.join([tag.get_text(strip=True) for tag in content_tags])
            
            # If still no content, try to get all text from body
            if not main_content.strip():
                body = soup.find('body')
                if body:
                    main_content = body.get_text(separator='\n', strip=True)
            
            # Generate a unique document ID
            doc_id = str(uuid.uuid4())
            
            # Store the document in the database
            document = Document(
                id=doc_id,
                url=url,
                title=title,
                description=meta_description,
                text=main_content or "No content extracted",
                category=category,
                timestamp=datetime.utcnow(),
                domain=parsed_url.netloc,
                scrape_type='single'
            )
            db.session.add(document)
            db.session.commit()
            
            return doc_id
                
        except Exception as e:
            self.logger.error(f"Error scraping {url}: {str(e)}")
            raise Exception(f"Failed to scrape URL: {str(e)}")
    
    def _crawl_website(self, url, category, max_pages, crawl_id):
        """Crawl a website and store each page as a separate document"""
        try:
            # Get the crawl status from the database
            crawl_status = CrawlStatus.query.get(crawl_id)
            scrape_type = crawl_status.scrape_type
            
            # Check if this is a restart from a paused state
            if crawl_status.last_url_crawled and crawl_status.remaining_urls:
                # Resume from where we left off
                to_visit = crawl_status.remaining_urls
                # Make sure the last URL is added back to the queue (it might have been partially processed)
                if crawl_status.last_url_crawled not in to_visit:
                    to_visit.insert(0, crawl_status.last_url_crawled)
                # Get already visited URLs from documents
                visited = set(doc.url for doc in Document.query.filter_by(crawl_id=crawl_id).all())
                # Get existing document IDs
                document_ids = [doc.id for doc in Document.query.filter_by(crawl_id=crawl_id).all()]
                self.logger.info(f"Resuming crawl from {len(visited)} visited pages with {len(to_visit)} pages in queue")
            else:
                # Start with the initial URL
                to_visit = [url]
                visited = set()
                document_ids = []
            
            # Set the limit of pages to scrape based on scrape type
            if scrape_type == 'full_site':
                # Using a very high number for full site crawling
                limit = 500000  # 500,000 pages should be enough for most websites
            else:
                # For limited crawling, use the specified max_pages
                limit = max_pages if max_pages is not None else 10  # Default to 10 if not specified
            
            self.logger.info(f"Starting crawl with limit of {limit} pages")
            
            while to_visit and len(visited) < limit:
                # Check for control actions on each iteration
                # Refetching to get the latest status
                crawl_status = CrawlStatus.query.get(crawl_id)
                
                # Check if cancelled
                if crawl_status.control_action == 'cancel' or crawl_status.status == 'cancelled':
                    self.logger.info(f"Crawl {crawl_id} cancelled")
                    crawl_status.status = 'cancelled'
                    crawl_status.end_time = datetime.utcnow()
                    db.session.commit()
                    return document_ids
                
                # Check if paused
                if crawl_status.control_action == 'pause' or crawl_status.status == 'paused':
                    self.logger.info(f"Crawl {crawl_id} paused with {len(visited)} pages visited")
                    # Save the current state for resume later
                    crawl_status.status = 'paused'
                    crawl_status.last_url_crawled = to_visit[0] if to_visit else None
                    crawl_status.remaining_urls = to_visit
                    db.session.commit()
                    return document_ids
                current_url = to_visit.pop(0)
                
                if current_url in visited:
                    continue
                    
                visited.add(current_url)
                
                try:
                    # Fetch the page
                    response = requests.get(current_url, timeout=10)
                    soup = BeautifulSoup(response.text, 'html.parser')
                    
                    # Extract title - ensure we never have a null title
                    title = soup.title.string if soup.title else f"Page at {current_url}"
                    # Make sure title is never None or empty
                    if not title or title.strip() == "":
                        title = f"Page at {current_url}"
                    
                    # Extract meta description
                    meta_description = ""
                    meta_tag = soup.find('meta', attrs={'name': 'description'}) or soup.find('meta', attrs={'property': 'og:description'})
                    if meta_tag and 'content' in meta_tag.attrs:
                        meta_description = meta_tag['content']
                    
                    # Extract content - more comprehensive approach
                    # First try to get content from article or main tags
                    main_content = ""
                    main_elements = soup.select('article, main, .content, .main-content, #content, #main')
                    
                    if main_elements:
                        # If we found main content containers, extract from them
                        for element in main_elements:
                            main_content += element.get_text(separator='\n', strip=True) + "\n\n"
                    else:
                        # Fall back to extracting from common content tags
                        content_tags = soup.find_all(['p', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'li', 'pre', 'code', 'blockquote'])
                        main_content = '\n'.join([tag.get_text(strip=True) for tag in content_tags])
                    
                    # If still no content, try to get all text from body
                    if not main_content.strip():
                        body = soup.find('body')
                        if body:
                            main_content = body.get_text(separator='\n', strip=True)
                    
                    # Find links for further crawling
                    links = []
                    base_domain = urlparse(url).netloc
                    
                    # Find all links in the page
                    for a_tag in soup.find_all('a', href=True):
                        href = a_tag['href']
                        
                        # Clean up the href - remove fragments and query params for deduplication
                        href = href.split('#')[0]  # Remove fragment
                        href = href.split('?')[0]  # Remove query params
                        
                        # Skip empty or javascript links
                        if not href or href.startswith('javascript:') or href == '#':
                            continue
                            
                        # Convert to absolute URL
                        absolute_link = urljoin(current_url, href)
                        link_domain = urlparse(absolute_link).netloc
                        
                        # Only follow links from the same domain
                        if link_domain == base_domain:
                            links.append(absolute_link)
                            
                            # Only add to visit queue if not already visited or in queue
                            if absolute_link not in visited and absolute_link not in to_visit:
                                # Prioritize deeper links by adding them to the front
                                # This helps with depth-first crawling
                                if len(absolute_link.split('/')) > len(current_url.split('/')):
                                    to_visit.insert(0, absolute_link)
                                else:
                                    to_visit.append(absolute_link)
                    
                    # Create a document
                    doc_id = str(uuid.uuid4())
                    
                    # Store the document in the database
                    document = Document(
                        id=doc_id,
                        url=current_url,
                        title=title,
                        description=meta_description,
                        text=main_content or "No content extracted",
                        category=category,
                        timestamp=datetime.utcnow(),
                        domain=urlparse(current_url).netloc,
                        scrape_type=scrape_type,
                        crawl_id=crawl_id,
                        page_links=links
                    )
                    db.session.add(document)
                    db.session.commit()
                    
                    # Add to document IDs list
                    document_ids.append(doc_id)
                    
                    # Update crawl status in database
                    crawl_status = CrawlStatus.query.get(crawl_id)
                    crawl_status.pages_scraped = len(document_ids)
                    db.session.commit()
                    
                    # Update in-memory cache
                    if crawl_id in self.crawl_status_cache:
                        self.crawl_status_cache[crawl_id]['pages_scraped'] = len(document_ids)
                        self.crawl_status_cache[crawl_id]['document_ids'] = document_ids
                    
                except Exception as e:
                    self.logger.error(f"Error processing {current_url}: {str(e)}")
                    continue
            
            # Mark as completed in database
            crawl_status = CrawlStatus.query.get(crawl_id)
            crawl_status.status = 'completed'
            crawl_status.end_time = datetime.utcnow()
            db.session.commit()
            
            # Update in-memory cache
            if crawl_id in self.crawl_status_cache:
                self.crawl_status_cache[crawl_id]['status'] = 'completed'
            
        except Exception as e:
            self.logger.error(f"Error crawling {url}: {str(e)}")
            
            # Mark as failed in database
            crawl_status = CrawlStatus.query.get(crawl_id)
            crawl_status.status = 'failed'
            crawl_status.error = str(e)
            db.session.commit()
            
            # Update in-memory cache
            if crawl_id in self.crawl_status_cache:
                self.crawl_status_cache[crawl_id]['status'] = 'failed'
                self.crawl_status_cache[crawl_id]['error'] = str(e)
    
    def _generate_sitemap(self, url, category):
        """Generate a sitemap of the website and store it as a document"""
        try:
            # Extract domain from URL
            parsed_url = urlparse(url)
            domain = parsed_url.netloc
            base_url = f"{parsed_url.scheme}://{domain}"
            
            # Fetch the root page
            response = requests.get(url, timeout=10)
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # Find all links
            links = set()
            for link in soup.find_all('a', href=True):
                href = link['href']
                if href.startswith('/') or href.startswith(base_url):
                    # Convert relative URLs to absolute
                    if href.startswith('/'):
                        href = urljoin(base_url, href)
                    
                    # Only include links from the same domain
                    if urlparse(href).netloc == domain:
                        links.add(href)
            
            # Create a sitemap in a structured format
            sitemap_content = f"# Sitemap for {domain}\n\n"
            sitemap_content += f"Base URL: {base_url}\n"
            sitemap_content += f"Generated: {datetime.now().isoformat()}\n\n"
            sitemap_content += "## Pages Found\n\n"
            
            # Sort links for better readability
            for link in sorted(links):
                sitemap_content += f"- {link}\n"
            
            # Generate a unique document ID
            doc_id = str(uuid.uuid4())
            
            # Store the document in the database
            document = Document(
                id=doc_id,
                url=url,
                title=f"Sitemap for {domain}",
                description=f"Automatically generated sitemap for {domain}",
                text=sitemap_content,
                category=category,
                timestamp=datetime.utcnow(),
                domain=domain,
                scrape_type='sitemap',
                page_links=list(links)
            )
            db.session.add(document)
            db.session.commit()
            
            return doc_id
                
        except Exception as e:
            self.logger.error(f"Error generating sitemap for {url}: {str(e)}")
            raise Exception(f"Failed to generate sitemap: {str(e)}")
    
    def get_document(self, doc_id):
        """
        Retrieve a document by its ID
        
        Args:
            doc_id (str): The document ID
            
        Returns:
            dict: The document or None if not found
        """
        document = Document.query.get(doc_id)
        if document:
            return document.to_dict()
        return None
    
    def get_all_documents(self):
        """
        Get all scraped documents
        
        Returns:
            list: List of all documents
        """
        documents = Document.query.all()
        return [doc.to_dict() for doc in documents]
    
    def delete_document(self, doc_id):
        """
        Delete a document from storage
        
        Args:
            doc_id (str): The document ID to delete
            
        Returns:
            bool: True if successfully deleted, False otherwise
        """
        document = Document.query.get(doc_id)
        if document:
            db.session.delete(document)
            db.session.commit()
            return True
        return False
    
    def get_scraped_sites(self):
        """
        Get a list of all scraped sites
        
        Returns:
            list: List of all scraped documents with basic info
        """
        sites = Document.query.with_entities(
            Document.id,
            Document.title,
            Document.url,
            Document.category,
            Document.timestamp,
            Document.domain
        ).all()
        
        return [{
            'id': site.id,
            'title': site.title,
            'url': site.url,
            'category': site.category,
            'timestamp': site.timestamp.isoformat() if site.timestamp else None,
            'domain': site.domain
        } for site in sites]
    
    def get_categories(self):
        """
        Get a list of all unique categories
        
        Returns:
            list: List of unique categories
        """
        categories = db.session.query(Document.category).distinct().all()
        category_list = [category[0] for category in categories]
        
        # Always include default categories even if no documents exist
        default_categories = {'General', 'Programming', 'Documentation', 'Tutorial', 'API', 'Reference'}
        category_list = list(set(category_list).union(default_categories))
        
        return sorted(category_list)

# Search Engine class
class SearchEngine:
    """Simple search engine for technical documentation"""
    
    def __init__(self):
        """Initialize the search engine with empty indices"""
        self.logger = logging.getLogger(__name__)
        self.stopwords = {
            'the', 'a', 'an', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for',
            'with', 'by', 'about', 'as', 'into', 'like', 'through', 'after',
            'before', 'between', 'from', 'up', 'down', 'of', 'off', 'over', 'under',
            'again', 'further', 'then', 'once', 'here', 'there', 'when', 'where',
            'why', 'how', 'all', 'any', 'both', 'each', 'few', 'more', 'most',
            'other', 'some', 'such', 'no', 'nor', 'not', 'only', 'own', 'same',
            'so', 'than', 'too', 'very', 's', 't', 'can', 'will', 'just', 'don',
            'should', 'now', 'd', 'll', 'm', 'o', 're', 've', 'y', 'isn', 'aren',
            'wasn', 'weren', 'hasn', 'haven', 'hadn', 'doesn', 'don', 'didn',
            'won', 'wouldn', 'shan', 'shouldn', 'mustn', 'couldn', 'wouldn'
        }
    
    def _tokenize(self, text):
        """Split text into tokens and remove stopwords"""
        if not text:
            return []
            
        # Convert to lowercase and split on non-alphanumeric characters
        words = re.findall(r'\b\w+\b', text.lower())
        
        # Remove stopwords and very short words
        words = [word for word in words if word not in self.stopwords and len(word) > 2]
        
        return words
    
    def _compute_relevance(self, content, query_tokens):
        """
        Compute relevance score based on term frequency and proximity
        This is a simplified TF-IDF like scoring
        """
        if not content or not query_tokens:
            return 0
            
        # Tokenize content
        content_tokens = self._tokenize(content)
        
        if not content_tokens:
            return 0
            
        # Count occurrences of query tokens in content
        content_counter = Counter(content_tokens)
        
        # Calculate score based on frequency of query terms
        score = 0
        for token in query_tokens:
            # Add the count of this token in the document
            score += content_counter.get(token, 0)
        
        # Normalize by document length for fair comparison
        return score / len(content_tokens)
    
    def search(self, query, category=None):
        """
        Search for documents matching the query
        
        Args:
            query (str): The search query
            category (str, optional): Filter by category
            
        Returns:
            list: Matching documents with relevance scores
        """
        self.logger.debug(f"Searching for: {query} in category: {category}")
        
        # Tokenize query
        query_tokens = self._tokenize(query)
        
        if not query_tokens:
            return []
        
        results = []
        
        # Build query for database search
        db_query = Document.query
        
        # Add category filter if specified
        if category and category.strip():
            db_query = db_query.filter(Document.category == category)
        
        # For each document, calculate a relevance score
        documents = db_query.all()
        
        for doc in documents:
            # Calculate relevance based on title, description, and content
            title_score = self._compute_relevance(doc.title, query_tokens) * 3  # Title matches are weighted higher
            description_score = self._compute_relevance(doc.description, query_tokens) * 2  # Description matches are also important
            content_score = self._compute_relevance(doc.text, query_tokens)
            
            # Calculate total score
            total_score = title_score + description_score + content_score
            
            # Only include documents with a positive score
            if total_score > 0:
                # Create a snippet for display in search results
                snippet = self._create_snippet(doc.text, query_tokens)
                
                results.append({
                    'id': doc.id,
                    'title': doc.title,
                    'url': doc.url,
                    'category': doc.category,
                    'score': total_score,
                    'snippet': snippet
                })
        
        # Sort results by score (highest first)
        results.sort(key=lambda x: x['score'], reverse=True)
        
        return results
    
    def _create_snippet(self, content, query_tokens):
        """Create a snippet of text around the first query match"""
        if not content or not query_tokens:
            return ""
            
        # Split content into sentences
        sentences = re.split(r'(?<=[.!?])\s+', content)
        
        # Look for sentences containing query tokens
        for sentence in sentences:
            lower_sentence = sentence.lower()
            for token in query_tokens:
                if token in lower_sentence:
                    # Return this sentence as the snippet
                    if len(sentence) > 200:
                        # Truncate long sentences
                        return sentence[:197] + "..."
                    return sentence
        
        # If no matches found, return the beginning of the content
        if content:
            if len(content) > 200:
                return content[:197] + "..."
            return content
        
        return ""

# Initialize the scraper and search engine
scraper = Scraper()
search_engine = SearchEngine()

# Routes
@app.route('/')
def index():
    """Render the main page with scraping form and search functionality"""
    # Get categories and scraped sites for the sidebar
    categories = scraper.get_categories()
    scraped_sites = scraper.get_scraped_sites()
    
    return render_template('index.html', 
                          categories=categories,
                          scraped_sites=scraped_sites)

@app.route('/scrape', methods=['POST'])
def scrape():
    """Handle scraping request"""
    url = request.form.get('url', '')
    scrape_type = request.form.get('scrape_type', 'single')
    category = request.form.get('category', 'General')
    
    # If category is "Other", use the custom category provided by the user
    if category == 'Other':
        custom_category = request.form.get('other-category', '').strip()
        if custom_category:
            category = custom_category
    
    # For 'limited' scrape type, get the max_pages value
    max_pages = None
    if scrape_type == 'limited':
        try:
            max_pages = int(request.form.get('max_pages', 10))
        except ValueError:
            max_pages = 10
    
    try:
        # Perform the scraping
        result = scraper.scrape_url(url=url, category=category, 
                                   scrape_type=scrape_type, max_pages=max_pages)
        
        # For single page and sitemap scraping, redirect to the document view
        if scrape_type in ['single', 'sitemap']:
            return redirect(url_for('view_document', doc_id=result))
        else:
            # For website crawling, redirect to the crawl status page
            return redirect(url_for('crawl_status', crawl_id=result))
            
    except Exception as e:
        flash(f"Error scraping URL: {str(e)}", 'danger')
        return redirect(url_for('index'))

@app.route('/search')
def search():
    """Handle search request"""
    query = request.args.get('query', '')
    category = request.args.get('category', '')
    
    # Perform the search
    results = search_engine.search(query, category)
    
    # Get categories for the filter dropdown
    categories = scraper.get_categories()
    
    return render_template('results.html', 
                          query=query,
                          results=results,
                          category=category,
                          categories=categories)

@app.route('/document/<doc_id>')
def view_document(doc_id):
    """View a specific scraped document"""
    document = scraper.get_document(doc_id)
    
    if not document:
        flash('Document not found', 'danger')
        return redirect(url_for('index'))
    
    return render_template('document.html', document=document)

@app.route('/crawl/<crawl_id>')
def crawl_status(crawl_id):
    """View the status of a website crawl"""
    # Query the database for the crawl status
    status = CrawlStatus.query.get(crawl_id)
    
    if status:
        return render_template('crawl_status.html', 
                              crawl_id=crawl_id, 
                              initial_status=status.to_dict())
    else:
        flash('Crawl not found', 'danger')
        return redirect(url_for('index'))

@app.route('/api/crawl-status/<crawl_id>')
def get_crawl_status(crawl_id):
    """API endpoint to get current crawl status"""
    # Query the database for the crawl status
    status = CrawlStatus.query.get(crawl_id)
    
    if status:
        return jsonify(status.to_dict())
    else:
        return jsonify({'status': 'not_found'})
        
@app.route('/api/crawl-control/<crawl_id>', methods=['POST'])
def control_crawl(crawl_id):
    """API endpoint to control a crawl job (pause, cancel, restart)"""
    action = request.json.get('action')
    if not action or action not in ['pause', 'cancel', 'restart']:
        return jsonify({'status': 'error', 'message': 'Invalid action'})
    
    # Find the crawl status
    crawl = CrawlStatus.query.get(crawl_id)
    if not crawl:
        return jsonify({'status': 'error', 'message': 'Crawl not found'})
    
    # Check if action is valid for current status
    if action == 'pause' and crawl.status != 'in_progress':
        return jsonify({'status': 'error', 'message': 'Can only pause in-progress crawls'})
    elif action == 'cancel' and crawl.status not in ['in_progress', 'paused']:
        return jsonify({'status': 'error', 'message': 'Can only cancel in-progress or paused crawls'})
    elif action == 'restart' and crawl.status not in ['paused', 'completed', 'failed', 'cancelled']:
        return jsonify({'status': 'error', 'message': 'Can only restart paused, completed, failed, or cancelled crawls'})
    
    # Set the control action
    crawl.control_action = action
    
    # Update status for immediate actions
    if action == 'pause':
        crawl.status = 'paused'
    elif action == 'cancel':
        crawl.status = 'cancelled'
        crawl.end_time = datetime.utcnow()
    elif action == 'restart':
        # For restart, we'll reset status to in-progress and clear the control action
        # The actual restart will be handled by a background process or the next poll
        crawl.status = 'in_progress'
        crawl.control_action = None
        crawl.error = None
        crawl.end_time = None
        # If it was previously completed/failed/cancelled, start a new crawling process
        # This will be handled by the next poll or a background worker
    
    db.session.commit()
    
    return jsonify({
        'status': 'success',
        'message': f'Crawl {action} request processed',
        'crawl_status': crawl.to_dict()
    })

@app.route('/api/documents')
def get_documents():
    """API endpoint to get all scraped documents"""
    documents = scraper.get_all_documents()
    return jsonify(documents)

@app.route('/api/delete/<doc_id>', methods=['POST'])
def delete_document(doc_id):
    """Delete a specific document"""
    success = scraper.delete_document(doc_id)
    
    if success:
        return jsonify({'status': 'success'})
    else:
        return jsonify({'status': 'error', 'message': 'Document not found'})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)