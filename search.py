import re
import logging
from collections import defaultdict

class SearchEngine:
    """Simple in-memory search engine for technical documentation"""
    
    def __init__(self):
        """Initialize the search engine with empty indices"""
        self.documents = {}  # Document store
        self.inverted_index = defaultdict(list)  # Inverted index for text search
        self.category_index = defaultdict(list)  # Index by category
        self.logger = logging.getLogger(__name__)
    
    def index_document(self, doc_id, title, content, category):
        """
        Index a document for searching
        
        Args:
            doc_id (str): Unique document identifier
            title (str): Document title
            content (str): Document text content
            category (str): Document category
        """
        self.logger.debug(f"Indexing document: {doc_id}")
        
        # Store the document
        self.documents[doc_id] = {
            'id': doc_id,
            'title': title,
            'content': content,
            'category': category
        }
        
        # Add to category index
        self.category_index[category].append(doc_id)
        
        # Process the text for the inverted index
        # Combine title and content with title having more weight
        text_to_index = f"{title} {title} {content}"
        
        # Simple tokenization - split by non-alphanumeric chars and convert to lowercase
        tokens = re.findall(r'\w+', text_to_index.lower())
        
        # Create inverted index
        for token in tokens:
            if len(token) > 2:  # Skip very short tokens
                if doc_id not in self.inverted_index[token]:
                    self.inverted_index[token].append(doc_id)
    
    def remove_document(self, doc_id):
        """
        Remove a document from the index
        
        Args:
            doc_id (str): The document ID to remove
        """
        if doc_id in self.documents:
            # Get the document category to remove from category index
            category = self.documents[doc_id]['category']
            if doc_id in self.category_index[category]:
                self.category_index[category].remove(doc_id)
            
            # Remove from inverted index
            for token, docs in self.inverted_index.items():
                if doc_id in docs:
                    docs.remove(doc_id)
            
            # Remove from document store
            del self.documents[doc_id]
    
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
        
        # Tokenize the query
        query_tokens = re.findall(r'\w+', query.lower())
        
        # Get document IDs for each query token
        matching_doc_ids = set()
        for token in query_tokens:
            if len(token) > 2:  # Skip very short tokens
                matching_doc_ids.update(self.inverted_index.get(token, []))
        
        # Apply category filter if provided
        if category and category != "All":
            category_doc_ids = set(self.category_index.get(category, []))
            matching_doc_ids = matching_doc_ids.intersection(category_doc_ids)
        
        # Calculate scores for each matching document
        results = []
        for doc_id in matching_doc_ids:
            doc = self.documents.get(doc_id)
            if not doc:
                continue
                
            score = 0
            for token in query_tokens:
                if len(token) > 2:
                    # Count occurrences in title and content
                    title_count = doc['title'].lower().count(token.lower())
                    content_count = doc['content'].lower().count(token.lower())
                    
                    # Title matches are weighted higher
                    score += (title_count * 3) + content_count
            
            # Add document with score to results
            if score > 0:
                results.append({
                    'id': doc_id,
                    'title': doc['title'],
                    'content': doc['content'],
                    'category': doc['category'],
                    'score': score,
                    # Add a snippet with highlighted match
                    'snippet': self._create_snippet(doc['content'], query_tokens)
                })
        
        # Sort by score (descending)
        results.sort(key=lambda x: x['score'], reverse=True)
        
        return results
    
    def _create_snippet(self, content, query_tokens):
        """Create a snippet of text around the first query match"""
        # Find position of first substantial query token
        position = -1
        
        for token in query_tokens:
            if len(token) > 2:
                pos = content.lower().find(token.lower())
                if pos != -1:
                    position = pos
                    break
        
        # If no match found, return the beginning of the content
        if position == -1:
            return content[:200] + "..."
        
        # Calculate snippet boundaries
        start = max(0, position - 100)
        end = min(len(content), position + 100)
        
        # Adjust to avoid cutting words
        if start > 0:
            # Find the first space before start
            space_before = content.rfind(" ", 0, start)
            if space_before != -1:
                start = space_before + 1
        
        if end < len(content):
            # Find the first space after end
            space_after = content.find(" ", end)
            if space_after != -1:
                end = space_after
        
        # Create the snippet
        snippet = content[start:end]
        
        # Add ellipsis if needed
        if start > 0:
            snippet = "..." + snippet
        if end < len(content):
            snippet = snippet + "..."
        
        return snippet
