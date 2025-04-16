import uuid
import requests
import logging
import trafilatura
import scrapy
from scrapy.crawler import CrawlerProcess
from bs4 import BeautifulSoup
from urllib.parse import urlparse, urljoin
from datetime import datetime
import threading
import re
import time
import queue

class WebsiteCrawler(scrapy.Spider):
    """Scrapy spider for crawling websites"""
    name = 'website_crawler'
    
    def __init__(self, start_url, max_pages=None, allowed_domains=None, *args, **kwargs):
        super(WebsiteCrawler, self).__init__(*args, **kwargs)
        self.start_urls = [start_url]
        self.allowed_domains = allowed_domains or [urlparse(start_url).netloc]
        self.visited_urls = set()
        self.page_queue = queue.Queue()
        self.max_pages = max_pages
        self.scraped_pages = 0
        self.results = []
        
    def parse(self, response):
        # Stop if we've reached the maximum number of pages
        if self.max_pages and self.scraped_pages >= self.max_pages:
            return
        
        # Add current URL to visited set
        self.visited_urls.add(response.url)
        self.scraped_pages += 1
        
        # Extract content using trafilatura
        try:
            downloaded = trafilatura.fetch_url(response.url)
            if downloaded:
                main_content = trafilatura.extract(downloaded)
            else:
                main_content = None
                
            # Extract title and meta description
            title = response.css('title::text').get() or response.url
            meta_description = response.css('meta[name="description"]::attr(content)').get() or response.css('meta[property="og:description"]::attr(content)').get() or ""
            
            # Store the result
            self.results.append({
                'url': response.url,
                'title': title,
                'description': meta_description,
                'text': main_content or "No content extracted",
                'links': [urljoin(response.url, link) for link in response.css('a::attr(href)').getall()]
            })
            
            # Follow links if we haven't reached the maximum pages
            if not self.max_pages or self.scraped_pages < self.max_pages:
                for link in response.css('a::attr(href)').getall():
                    absolute_url = urljoin(response.url, link)
                    parsed_url = urlparse(absolute_url)
                    
                    # Only follow links to the same domain and not visited yet
                    if parsed_url.netloc in self.allowed_domains and absolute_url not in self.visited_urls:
                        yield scrapy.Request(absolute_url, callback=self.parse)
                        
        except Exception as e:
            self.logger.error(f"Error processing {response.url}: {str(e)}")

class Scraper:
    """A class to handle web scraping and document storage"""
    
    def __init__(self):
        """Initialize the scraper with empty storage"""
        self.documents = {}  # In-memory storage for scraped documents
        self.logger = logging.getLogger(__name__)
        self.crawl_status = {}  # Track status of multi-page crawls
    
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
        self.logger.info(f"Scraping URL: {url} (Type: {scrape_type})")
        
        # Validate URL
        parsed_url = urlparse(url)
        if not parsed_url.scheme or not parsed_url.netloc:
            raise ValueError("Invalid URL format")
        
        # Handle different scraping types
        if scrape_type == 'single':
            return self._scrape_single_page(url, category)
        elif scrape_type in ['full_site', 'limited']:
            # Start asynchronous crawling
            crawl_id = str(uuid.uuid4())
            self.crawl_status[crawl_id] = {
                'crawl_id': crawl_id,
                'status': 'in_progress',
                'url': url,
                'pages_scraped': 0,
                'total_pages': max_pages if scrape_type == 'limited' else 'unknown',
                'document_ids': [],
                'start_time': datetime.now().isoformat(),
                'scrape_type': scrape_type  # Store the scrape type
            }
            
            # Start the crawl in a separate thread
            threading.Thread(
                target=self._crawl_website,
                args=(url, category, max_pages, crawl_id),
                daemon=True
            ).start()
            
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
                
            # Try using trafilatura first (better for content extraction)
            downloaded = trafilatura.fetch_url(url)
            
            if downloaded:
                # Extract main content using trafilatura
                main_content = trafilatura.extract(downloaded)
                
                # Extract title and additional metadata with BeautifulSoup
                response = requests.get(url, timeout=10)
                soup = BeautifulSoup(response.text, 'html.parser')
                
                title = soup.title.string if soup.title else url
                meta_description = ""
                
                meta_tag = soup.find('meta', attrs={'name': 'description'}) or soup.find('meta', attrs={'property': 'og:description'})
                if meta_tag and meta_tag.has_attr('content'):
                    meta_description = meta_tag['content']
                
                # Generate a unique document ID
                doc_id = str(uuid.uuid4())
                
                # Store the document
                self.documents[doc_id] = {
                    'id': doc_id,
                    'url': url,
                    'title': title,
                    'description': meta_description,
                    'text': main_content or "No content extracted",
                    'category': category,
                    'timestamp': datetime.now().isoformat(),
                    'domain': parsed_url.netloc,
                    'scrape_type': 'single'
                }
                
                return doc_id
            else:
                # Fallback to BeautifulSoup
                response = requests.get(url, timeout=10)
                soup = BeautifulSoup(response.text, 'html.parser')
                
                title = soup.title.string if soup.title else url
                
                # Extract text from paragraph tags
                paragraphs = soup.find_all('p')
                main_content = '\n'.join([p.get_text(strip=True) for p in paragraphs])
                
                # Extract meta description
                meta_description = ""
                meta_tag = soup.find('meta', attrs={'name': 'description'}) or soup.find('meta', attrs={'property': 'og:description'})
                if meta_tag and meta_tag.has_attr('content'):
                    meta_description = meta_tag['content']
                
                # Generate a unique document ID
                doc_id = str(uuid.uuid4())
                
                # Store the document
                self.documents[doc_id] = {
                    'id': doc_id,
                    'url': url,
                    'title': title,
                    'description': meta_description,
                    'text': main_content or "No content extracted",
                    'category': category,
                    'timestamp': datetime.now().isoformat(),
                    'domain': parsed_url.netloc,
                    'scrape_type': 'single'
                }
                
                return doc_id
                
        except Exception as e:
            self.logger.error(f"Error scraping {url}: {str(e)}")
            raise Exception(f"Failed to scrape URL: {str(e)}")
    
    def _crawl_website(self, url, category, max_pages, crawl_id):
        """Crawl a website and store each page as a separate document"""
        try:
            # Get the scrape type from the status
            scrape_type = self.crawl_status[crawl_id].get('scrape_type', 'limited')
            
            # Create a simple page scraper instead of using Scrapy for now
            # This is a simplification to avoid the complexities of Scrapy
            self.crawl_status[crawl_id]['status'] = 'in_progress'
            
            # Start with the initial URL
            to_visit = [url]
            visited = set()
            document_ids = []
            
            # Set the limit of pages to scrape based on scrape type
            # For full_site, we'll use a very high number to make it practically unlimited
            # For limited, we'll enforce a limit
            if scrape_type == 'full_site':
                # Using a very high number for full site crawling
                limit = 500000  # 500,000 pages should be enough for most websites
            else:
                # For limited crawling, use the specified max_pages
                limit = max_pages if max_pages is not None else 10  # Default to 10 if not specified
            
            self.logger.info(f"Starting crawl with limit of {limit} pages")
            
            while to_visit and len(visited) < limit:
                current_url = to_visit.pop(0)
                
                if current_url in visited:
                    continue
                    
                visited.add(current_url)
                
                try:
                    # Use trafilatura to extract content
                    downloaded = trafilatura.fetch_url(current_url)
                    
                    if downloaded:
                        # Extract main content
                        main_content = trafilatura.extract(downloaded)
                        
                        # Get more info with BeautifulSoup
                        response = requests.get(current_url, timeout=10)
                        soup = BeautifulSoup(response.text, 'html.parser')
                        
                        title = soup.title.string if soup.title else current_url
                        
                        # Extract meta description
                        meta_description = ""
                        meta_tag = soup.find('meta', attrs={'name': 'description'}) or soup.find('meta', attrs={'property': 'og:description'})
                        if meta_tag and meta_tag.has_attr('content'):
                            meta_description = meta_tag['content']
                        
                        # Find links for further crawling
                        links = []
                        base_domain = urlparse(url).netloc
                        
                        for a_tag in soup.find_all('a', href=True):
                            href = a_tag['href']
                            absolute_link = urljoin(current_url, href)
                            link_domain = urlparse(absolute_link).netloc
                            
                            # Only follow links from the same domain
                            if link_domain == base_domain and absolute_link not in visited:
                                links.append(absolute_link)
                                if absolute_link not in to_visit:
                                    to_visit.append(absolute_link)
                        
                        # Create a document
                        doc_id = str(uuid.uuid4())
                        self.documents[doc_id] = {
                            'id': doc_id,
                            'url': current_url,
                            'title': title,
                            'description': meta_description,
                            'text': main_content or "No content extracted",
                            'category': category,
                            'timestamp': datetime.now().isoformat(),
                            'domain': urlparse(current_url).netloc,
                            'scrape_type': 'full_site' if max_pages is None else 'limited',
                            'crawl_id': crawl_id,
                            'page_links': links
                        }
                        
                        # Add to search index
                        document_ids.append(doc_id)
                        
                        # Update status
                        self.crawl_status[crawl_id]['pages_scraped'] = len(document_ids)
                        self.crawl_status[crawl_id]['document_ids'] = document_ids
                        
                except Exception as e:
                    self.logger.error(f"Error processing {current_url}: {str(e)}")
                    continue
            
            # Mark as completed
            self.crawl_status[crawl_id]['status'] = 'completed'
            self.crawl_status[crawl_id]['end_time'] = datetime.now().isoformat()
            
        except Exception as e:
            self.logger.error(f"Error crawling {url}: {str(e)}")
            self.crawl_status[crawl_id]['status'] = 'failed'
            self.crawl_status[crawl_id]['error'] = str(e)
    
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
            
            # Store the document
            self.documents[doc_id] = {
                'id': doc_id,
                'url': url,
                'title': f"Sitemap for {domain}",
                'description': f"Automatically generated sitemap for {domain}",
                'text': sitemap_content,
                'category': category,
                'timestamp': datetime.now().isoformat(),
                'domain': domain,
                'scrape_type': 'sitemap',
                'links': list(links)
            }
            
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
        return self.documents.get(doc_id)
    
    def get_all_documents(self):
        """
        Get all scraped documents
        
        Returns:
            list: List of all documents
        """
        return list(self.documents.values())
    
    def delete_document(self, doc_id):
        """
        Delete a document from storage
        
        Args:
            doc_id (str): The document ID to delete
            
        Returns:
            bool: True if successfully deleted, False otherwise
        """
        if doc_id in self.documents:
            del self.documents[doc_id]
            return True
        return False
    
    def get_scraped_sites(self):
        """
        Get a list of all scraped sites
        
        Returns:
            list: List of all scraped documents with basic info
        """
        sites = []
        for doc_id, doc in self.documents.items():
            sites.append({
                'id': doc_id,
                'title': doc['title'],
                'url': doc['url'],
                'category': doc['category'],
                'timestamp': doc['timestamp'],
                'domain': doc['domain']
            })
        return sites
    
    def get_categories(self):
        """
        Get a list of all unique categories
        
        Returns:
            list: List of unique categories
        """
        categories = set()
        for doc in self.documents.values():
            categories.add(doc['category'])
        
        # Always include default categories even if no documents exist
        default_categories = {'General', 'Programming', 'Documentation', 'Tutorial', 'API', 'Reference'}
        categories.update(default_categories)
        
        return sorted(list(categories))
