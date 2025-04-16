import uuid
import requests
import logging
import trafilatura
from bs4 import BeautifulSoup
from urllib.parse import urlparse
from datetime import datetime

class Scraper:
    """A class to handle web scraping and document storage"""
    
    def __init__(self):
        """Initialize the scraper with empty storage"""
        self.documents = {}  # In-memory storage for scraped documents
        self.logger = logging.getLogger(__name__)
    
    def scrape_url(self, url, category='General'):
        """
        Scrape content from a given URL and store it
        
        Args:
            url (str): The URL to scrape
            category (str): Category to assign to the document
            
        Returns:
            str: The document ID of the scraped content
        """
        self.logger.info(f"Scraping URL: {url}")
        
        # Validate URL
        parsed_url = urlparse(url)
        if not parsed_url.scheme or not parsed_url.netloc:
            raise ValueError("Invalid URL format")
        
        try:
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
                if meta_tag and meta_tag.get('content'):
                    meta_description = meta_tag.get('content')
                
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
                    'domain': parsed_url.netloc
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
                if meta_tag and meta_tag.get('content'):
                    meta_description = meta_tag.get('content')
                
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
                    'domain': parsed_url.netloc
                }
                
                return doc_id
                
        except Exception as e:
            self.logger.error(f"Error scraping {url}: {str(e)}")
            raise Exception(f"Failed to scrape URL: {str(e)}")
    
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
