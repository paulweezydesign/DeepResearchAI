import re
import logging
from collections import Counter
from flask import current_app
from models import Document, db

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
        
        # Search the database
        with current_app.app_context():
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