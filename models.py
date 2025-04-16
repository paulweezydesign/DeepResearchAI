from datetime import datetime
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, JSON
from sqlalchemy.orm import relationship
from flask_sqlalchemy import SQLAlchemy

# Initialize SQLAlchemy without a Flask app (we'll attach the app later)
db = SQLAlchemy()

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
    crawl_id = Column(String(36), nullable=True)
    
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
            'timestamp': self.timestamp.isoformat(),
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
    status = Column(String(50), nullable=False)  # 'in_progress', 'paused', 'completed', 'cancelled', 'failed'
    pages_scraped = Column(Integer, default=0)
    total_pages = Column(String(50), nullable=True)  # Could be 'unknown' for full_site
    start_time = Column(DateTime, nullable=False)
    end_time = Column(DateTime, nullable=True)
    error = Column(Text, nullable=True)
    scrape_type = Column(String(50), nullable=False)
    control_action = Column(String(50), nullable=True)  # 'pause', 'cancel', 'restart', null (no action)
    last_url_crawled = Column(String(2048), nullable=True)  # For resuming from paused state
    remaining_urls = Column(JSON, nullable=True)  # URLs left to crawl when paused
    
    # Relationship with documents
    documents = relationship('Document', 
                            primaryjoin='Document.crawl_id == CrawlStatus.id',
                            backref='crawl',
                            lazy='dynamic')
    
    def to_dict(self):
        """Convert the crawl status to a dictionary"""
        return {
            'id': self.id,
            'crawl_id': self.id,
            'url': self.url,
            'status': self.status,
            'pages_scraped': self.pages_scraped,
            'total_pages': self.total_pages,
            'start_time': self.start_time.isoformat() if self.start_time else None,
            'end_time': self.end_time.isoformat() if self.end_time else None,
            'error': self.error,
            'scrape_type': self.scrape_type,
            'control_action': self.control_action,
            'document_ids': [doc.id for doc in self.documents.all()],
            'can_restart': self.status in ['paused', 'cancelled', 'failed', 'completed'],
            'can_pause': self.status == 'in_progress',
            'can_cancel': self.status in ['in_progress', 'paused']
        }