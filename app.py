import logging
import os
from flask import Flask, render_template, request, redirect, url_for, jsonify, flash
from models import Document, CrawlStatus, db
from scraper import Scraper
from search import SearchEngine

# Configure logging
logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)

# Initialize the scraper and search engine (outside of any function)
scraper = Scraper()
search_engine = SearchEngine()

def create_app():
    """Create and configure the Flask application"""
    # Create the application
    app = Flask(__name__)
    
    # Set up the secret key
    app.secret_key = os.environ.get("FLASK_SECRET_KEY", "a-default-secret-key")
    
    # Configure database
    db_url = os.environ.get("DATABASE_URL")
    if db_url:
        app.config["SQLALCHEMY_DATABASE_URI"] = db_url
        logger.info(f"Using database: {db_url.split('@')[-1] if '@' in db_url else 'PostgreSQL'}")
    else:
        logger.warning("DATABASE_URL environment variable not found.")
        # Handle not having a database URL
        app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
        logger.warning("Using in-memory SQLite as fallback (data will be lost when the app stops).")
    
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
        "pool_recycle": 300,
        "pool_pre_ping": True,
    }
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    
    # Initialize the database with the Flask app
    db.init_app(app)
    
    # Route: Home page
    @app.route('/')
    def index():
        """Render the main page with scraping form and search functionality"""
        # Get categories and scraped sites for the sidebar
        categories = get_categories()
        scraped_sites = get_scraped_sites()
        
        return render_template('index.html', 
                              categories=categories,
                              scraped_sites=scraped_sites)

    # Route: Handle scraping form submission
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

    # Route: Handle search form submission
    @app.route('/search')
    def search():
        """Handle search request"""
        query = request.args.get('query', '')
        category = request.args.get('category', '')
        
        # Perform the search
        results = search_engine.search(query, category)
        
        # Get categories for the filter dropdown
        categories = get_categories()
        
        return render_template('results.html', 
                              query=query,
                              results=results,
                              category=category,
                              categories=categories)

    # Route: View a specific document
    @app.route('/document/<doc_id>')
    def view_document(doc_id):
        """View a specific scraped document"""
        document = scraper.get_document(doc_id)
        
        if not document:
            flash('Document not found', 'danger')
            return redirect(url_for('index'))
        
        return render_template('document.html', document=document)

    # Route: View crawl status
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

    # API: Get crawl status
    @app.route('/api/crawl-status/<crawl_id>')
    def get_crawl_status(crawl_id):
        """API endpoint to get current crawl status"""
        # Query the database for the crawl status
        status = CrawlStatus.query.get(crawl_id)
        
        if status:
            return jsonify(status.to_dict())
        else:
            return jsonify({'status': 'not_found'})

    # API: Get all documents
    @app.route('/api/documents')
    def get_documents():
        """API endpoint to get all scraped documents"""
        documents = scraper.get_all_documents()
        return jsonify(documents)

    # API: Delete a document
    @app.route('/api/delete/<doc_id>', methods=['POST'])
    def delete_document(doc_id):
        """Delete a specific document"""
        success = scraper.delete_document(doc_id)
        
        if success:
            return jsonify({'status': 'success'})
        else:
            return jsonify({'status': 'error', 'message': 'Document not found'})

    # Create all tables
    with app.app_context():
        logger.info("Creating database tables...")
        db.create_all()
        logger.info("Database tables created successfully.")
    
    return app

# Helper function to get categories
def get_categories():
    """Get all unique categories"""
    return scraper.get_categories()

# Helper function to get scraped sites
def get_scraped_sites():
    """Get all scraped sites"""
    return scraper.get_scraped_sites()