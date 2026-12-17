# Simple document embedding using basic text processing
# Fallback solution while resolving PyTorch compatibility issues

import logging
from typing import List, Dict, Optional, Tuple, Any
import numpy as np
from datetime import datetime
import sys
import os
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
import pickle

# Add backend to path for imports
sys.path.append(os.path.join(os.path.dirname(__file__), '..', 'backend'))
from config import settings

from rag.chunking import ClauseChunker

logger = logging.getLogger(__name__)


class SimpleLegalDocumentEmbedder(ClauseChunker):
    """Simple embedder for legal documents using TF-IDF as fallback."""
    
    def __init__(self):
        """Initialize the simple embedder."""
        self.chunk_size = getattr(settings, 'chunk_size', 512)
        self.chunk_overlap = getattr(settings, 'chunk_overlap', 50)
        self.vectorizer = None
        self.fitted = False
        
        # Initialize TF-IDF vectorizer with legal-specific settings
        self._init_vectorizer()
        
        logger.info("Simple Legal Document Embedder initialized successfully")
    
    def _init_vectorizer(self):
        """Initialize the TF-IDF vectorizer."""
        self.vectorizer = TfidfVectorizer(
            max_features=1000,  # Reduced for small collections
            ngram_range=(1, 2),
            stop_words='english',
            lowercase=True,
            token_pattern=r'\b[a-zA-Z]{2,}\b',  # Only words with 2+ letters
            min_df=1,  # Allow single occurrence
            max_df=1.0  # Allow words in all documents
        )
    
    def embed_chunks(self, chunks: List[Dict]) -> List[Dict]:
        """Generate TF-IDF embeddings for text chunks."""
        try:
            # Extract texts for embedding
            texts = [chunk['text'] for chunk in chunks]
            
            logger.info(f"Generating TF-IDF embeddings for {len(texts)} chunks")
            
            # Fit vectorizer if not already fitted
            if not self.fitted:
                logger.info("Fitting TF-IDF vectorizer on document corpus")
                self.vectorizer.fit(texts)
                self.fitted = True
            
            # Transform texts to TF-IDF vectors
            embeddings = self.vectorizer.transform(texts).toarray()
            
            # Add embeddings to chunks
            enriched_chunks = []
            for chunk, embedding in zip(chunks, embeddings):
                enriched_chunk = chunk.copy()
                enriched_chunk['embedding'] = embedding.tolist()
                enriched_chunk['metadata']['embedding_model'] = 'tfidf'
                enriched_chunk['metadata']['embedding_dimension'] = len(embedding)
                enriched_chunks.append(enriched_chunk)
            
            logger.info(f"Successfully generated TF-IDF embeddings for {len(enriched_chunks)} chunks")
            return enriched_chunks
            
        except Exception as e:
            logger.error(f"Failed to generate embeddings: {e}")
            raise
    
    def embed_query(self, query: str) -> np.ndarray:
        """Generate TF-IDF embedding for a query."""
        try:
            # Preprocess query
            query = self.preprocess_legal_text(query)
            
            # Check if vectorizer is fitted
            if not self.fitted:
                logger.warning("Vectorizer not fitted. Fitting on query alone (not ideal)")
                self.vectorizer.fit([query])
                self.fitted = True
            
            # Transform query to TF-IDF vector
            embedding = self.vectorizer.transform([query]).toarray()
            return embedding[0]
            
        except Exception as e:
            logger.error(f"Failed to embed query: {e}")
            raise
    
    def process_document(self, 
                        text: str, 
                        metadata: Dict,
                        return_embeddings: bool = True) -> Tuple[List[Dict], Optional[List[np.ndarray]]]:
        """
        Complete document processing pipeline.
        
        Args:
            text: Document text
            metadata: Document metadata
            return_embeddings: Whether to return embeddings
            
        Returns:
            Tuple of (chunks, embeddings)
        """
        try:
            # Validate input
            if not text or not text.strip():
                raise ValueError("Document text cannot be empty")
            
            # Add processing metadata
            processing_metadata = metadata.copy()
            processing_metadata.update({
                'processed_at': datetime.utcnow().isoformat(),
                'embedding_model': 'tfidf',
                'chunk_size': self.chunk_size,
                'chunk_overlap': self.chunk_overlap,
                'original_length': len(text),
                'word_count': len(text.split())
            })
            
            # Chunk the document
            logger.info(f"Processing document: {metadata.get('source', 'unknown')}")
            chunks = self.chunk_legal_document(text, processing_metadata)
            logger.info(f"Created {len(chunks)} chunks")
            
            # Generate embeddings if requested
            embeddings = None
            if return_embeddings:
                enriched_chunks = self.embed_chunks(chunks)
                embeddings = [chunk['embedding'] for chunk in enriched_chunks]
                chunks = enriched_chunks
            
            return chunks, embeddings
            
        except Exception as e:
            logger.error(f"Failed to process document: {e}")
            raise
    
    def similarity_search(self, 
                         query_embedding: np.ndarray, 
                         embeddings: List[np.ndarray], 
                         top_k: int = 5) -> List[Tuple[int, float]]:
        """
        Find most similar embeddings using cosine similarity.
        
        Args:
            query_embedding: Query embedding vector
            embeddings: List of document embeddings
            top_k: Number of top results to return
            
        Returns:
            List of (index, similarity_score) tuples
        """
        try:
            # Convert to numpy arrays
            query_vec = np.array(query_embedding).reshape(1, -1)
            doc_vecs = np.array(embeddings)
            
            # Calculate cosine similarities
            similarities = cosine_similarity(query_vec, doc_vecs)[0]
            
            # Get top k indices
            top_indices = np.argsort(similarities)[::-1][:top_k]
            
            # Return index and similarity pairs
            results = [(int(idx), float(similarities[idx])) for idx in top_indices]
            
            return results
            
        except Exception as e:
            logger.error(f"Similarity search failed: {e}")
            raise


# Global simple embedder instance
simple_embedder = SimpleLegalDocumentEmbedder()


def get_simple_embedder() -> SimpleLegalDocumentEmbedder:
    """Get the simple embedder instance."""
    return simple_embedder 