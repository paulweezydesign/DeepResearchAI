import os
import logging
from flask import Flask, render_template, request, jsonify, session, flash, redirect, url_for
from scraper import Scraper
from search import SearchEngine

# Configure logging
logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)

# Initialize app
app = Flask(__name__)
app.secret_key = os.environ.get("SESSION_SECRET", "development_secret_key")

# Initialize scraper and search engine
scraper = Scraper()
search_engine = SearchEngine()

@app.route('/')
def index():
    """Render the main page with scraping form and search functionality"""
    return render_template('index.html', 
                           scraped_sites=scraper.get_scraped_sites(),
                           categories=scraper.get_categories())

@app.route('/scrape', methods=['POST'])
def scrape():
    """Handle scraping request"""
    url = request.form.get('url')
    category = request.form.get('category', 'General')
    scrape_type = request.form.get('scrape_type', 'single')
    max_pages = request.form.get('max_pages')
    
    if not url:
        flash('Please enter a URL to scrape', 'danger')
        return redirect(url_for('index'))
    
    # Convert max_pages to integer if provided
    if max_pages and max_pages.isdigit():
        max_pages = int(max_pages)
    else:
        max_pages = None if scrape_type != 'limited' else 10  # Default to 10 pages for limited scraping
    
    try:
        # Perform the scraping based on type
        result = scraper.scrape_url(url, category, scrape_type, max_pages)
        
        # Handle different result types
        if scrape_type == 'single':
            # For single page scraping, result is a document ID
            doc_id = result
            flash(f'Successfully scraped content from {url}', 'success')
            
            # Index the content in search engine
            content = scraper.get_document(doc_id)
            if content:
                search_engine.index_document(doc_id, content['title'], content['text'], content['category'])
        
        elif scrape_type == 'sitemap':
            # For sitemap generation, result is a document ID
            doc_id = result
            flash(f'Successfully generated sitemap for {url}', 'success')
            
            # Index the sitemap in search engine
            content = scraper.get_document(doc_id)
            if content:
                search_engine.index_document(doc_id, content['title'], content['text'], content['category'])
            
            # Redirect to view the sitemap
            return redirect(url_for('view_document', doc_id=doc_id))
        
        else:
            # For multi-page scraping, result is a crawl ID
            crawl_id = result
            flash(f'Started scraping website {url}. This may take some time. Check the status in the crawl status page.', 'info')
            
            # Redirect to crawl status page
            return redirect(url_for('crawl_status', crawl_id=crawl_id))
        
        return redirect(url_for('index'))
    except Exception as e:
        logger.error(f"Error scraping URL {url}: {str(e)}")
        flash(f'Error scraping content: {str(e)}', 'danger')
        return redirect(url_for('index'))

@app.route('/search', methods=['GET'])
def search():
    """Handle search request"""
    query = request.args.get('query', '')
    category = request.args.get('category', '')
    
    if not query:
        return render_template('results.html', 
                           results=[],
                           query='',
                           categories=scraper.get_categories())
    
    try:
        results = search_engine.search(query, category)
        return render_template('results.html', 
                           results=results,
                           query=query,
                           categories=scraper.get_categories())
    except Exception as e:
        logger.error(f"Error searching for '{query}': {str(e)}")
        flash(f'Error performing search: {str(e)}', 'danger')
        return render_template('results.html', 
                           results=[],
                           query=query,
                           categories=scraper.get_categories())

@app.route('/document/<doc_id>')
def view_document(doc_id):
    """View a specific scraped document"""
    document = scraper.get_document(doc_id)
    if not document:
        flash('Document not found', 'danger')
        return redirect(url_for('index'))
    
    return render_template('results.html', 
                       document=document,
                       categories=scraper.get_categories())

@app.route('/crawl-status/<crawl_id>')
def crawl_status(crawl_id):
    """View the status of a website crawl"""
    status = scraper.crawl_status.get(crawl_id)
    if not status:
        flash('Crawl not found', 'danger')
        return redirect(url_for('index'))
    
    # Make sure crawl_id is in the status dictionary for the template
    if 'crawl_id' not in status:
        status['crawl_id'] = crawl_id
    
    return render_template('crawl_status.html', 
                        status=status,
                        categories=scraper.get_categories(),
                        crawl_id=crawl_id)

@app.route('/api/crawl-status/<crawl_id>', methods=['GET'])
def get_crawl_status(crawl_id):
    """API endpoint to get current crawl status"""
    status = scraper.crawl_status.get(crawl_id)
    if not status:
        return jsonify({"status": "not_found"}), 404
    
    return jsonify(status)

@app.route('/api/documents', methods=['GET'])
def get_documents():
    """API endpoint to get all scraped documents"""
    documents = scraper.get_all_documents()
    return jsonify(documents)

@app.route('/api/delete/<doc_id>', methods=['POST'])
def delete_document(doc_id):
    """Delete a specific document"""
    try:
        scraper.delete_document(doc_id)
        search_engine.remove_document(doc_id)
        flash('Document deleted successfully', 'success')
        return jsonify({"status": "success"})
    except Exception as e:
        logger.error(f"Error deleting document {doc_id}: {str(e)}")
        return jsonify({"status": "error", "message": str(e)}), 400

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)
