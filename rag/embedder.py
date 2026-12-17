# Document embedding and text processing for legal documents

import logging
from typing import List, Dict, Optional, Tuple, Any
import numpy as np
from datetime import datetime
import hashlib
import sys
import os

# Try to import sentence_transformers with comprehensive error handling
SENTENCE_TRANSFORMERS_AVAILABLE = False
SentenceTransformer = None

try:
    from sentence_transformers import SentenceTransformer
    SENTENCE_TRANSFORMERS_AVAILABLE = True
    logging.info("SentenceTransformers imported successfully")
except Exception as e:
    logging.warning(f"SentenceTransformers not available: {e}. Will use fallback embedder.")
    SENTENCE_TRANSFORMERS_AVAILABLE = False
    SentenceTransformer = None

# Add backend to path for imports
backend_path = os.path.join(os.path.dirname(__file__), '..', 'backend')
if backend_path not in sys.path:
    sys.path.append(backend_path)

# Try to import config with fallback
try:
    from config import settings
except ImportError as e:
    logging.warning(f"Could not import config: {e}. Using fallback settings.")
    
    class FallbackSettings:
        embedding_model = "all-MiniLM-L6-v2"
        chunk_size = 512
        chunk_overlap = 50
    
    settings = FallbackSettings()

from rag.chunking import ClauseChunker

logger = logging.getLogger(__name__)


class LegalDocumentEmbedder(ClauseChunker):
    """Specialized embedder for legal documents with legal-specific preprocessing."""
    
    def __init__(self, model_name: str = None):
        """Initialize the embedder with a sentence transformer model."""
        self.model_name = model_name or settings.embedding_model
        self.model = None
        self.chunk_size = settings.chunk_size
        self.chunk_overlap = settings.chunk_overlap
        self._load_model()
        
    def _load_model(self):
        """Load the sentence transformer model or use fallback."""
        if not SENTENCE_TRANSFORMERS_AVAILABLE:
            logger.warning("SentenceTransformers not available. Using fallback embedding method.")
            self.model = None
            self.use_fallback = True
            return
            
        try:
            logger.info(f"Loading embedding model: {self.model_name}")
            self.model = SentenceTransformer(self.model_name)
            self.use_fallback = False
            logger.info(f"Model loaded successfully. Embedding dimension: {getattr(self.model, 'get_embedding_dimension', getattr(self.model, 'get_sentence_embedding_dimension', lambda: '?'))()}")
        except Exception as e:
            logger.error(f"Failed to load embedding model: {e}. Using fallback method.")
            self.model = None
            self.use_fallback = True

    def _create_fallback_embedding(self, text: str) -> np.ndarray:
        """Create a simple hash-based embedding as fallback."""
        # Create a simple 384-dimensional vector based on text properties
        text_hash = hashlib.md5(text.encode()).hexdigest()
        
        # Convert hex to numbers and create a pseudo-embedding
        embedding = []
        for i in range(0, len(text_hash), 2):
            hex_pair = text_hash[i:i+2]
            embedding.append(int(hex_pair, 16) / 255.0)  # Normalize to 0-1
        
        # Pad or truncate to 384 dimensions to match common models
        while len(embedding) < 384:
            embedding.extend(embedding[:min(len(embedding), 384 - len(embedding))])
        
        return np.array(embedding[:384], dtype=np.float32)

    def embed_chunks(self, chunks: List[Dict]) -> List[Dict]:
        """Generate embeddings for text chunks."""
        try:
            texts = [chunk['text'] for chunk in chunks]
            logger.info(f"Generating embeddings for {len(texts)} chunks")
            
            if self.use_fallback:
                # Use fallback embedding method
                embeddings = [self._create_fallback_embedding(text) for text in texts]
                logger.info("Using fallback embedding method")
            else:
                # Use sentence transformers
                embeddings = self.model.encode(
                    texts,
                    batch_size=32,
                    show_progress_bar=True,
                    convert_to_numpy=True
                )
            
            # Add embeddings to chunks
            enriched_chunks = []
            for chunk, embedding in zip(chunks, embeddings):
                enriched_chunk = chunk.copy()
                enriched_chunk['embedding'] = embedding.tolist()
                enriched_chunk['metadata']['embedding_model'] = self.model_name if not self.use_fallback else 'fallback'
                enriched_chunk['metadata']['embedding_dimension'] = len(embedding)
                enriched_chunks.append(enriched_chunk)
            
            logger.info(f"Successfully generated embeddings for {len(enriched_chunks)} chunks")
            return enriched_chunks
            
        except Exception as e:
            logger.error(f"Failed to generate embeddings: {e}")
            raise
    
    def embed_query(self, query: str) -> np.ndarray:
        """Generate embedding for a query."""
        try:
            # Preprocess query
            query = self.preprocess_legal_text(query)
            
            if self.use_fallback:
                # Use fallback embedding
                return self._create_fallback_embedding(query)
            else:
                # Use sentence transformers
                embedding = self.model.encode([query], convert_to_numpy=True)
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
                'embedding_model': self.model_name,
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
            query_vec = np.array(query_embedding)
            doc_vecs = np.array(embeddings)
            
            # Calculate cosine similarities
            similarities = np.dot(doc_vecs, query_vec) / (
                np.linalg.norm(doc_vecs, axis=1) * np.linalg.norm(query_vec)
            )
            
            # Get top k indices
            top_indices = np.argsort(similarities)[::-1][:top_k]
            
            # Return index and similarity pairs
            results = [(int(idx), float(similarities[idx])) for idx in top_indices]
            
            return results
            
        except Exception as e:
            logger.error(f"Similarity search failed: {e}")
            raise


# Global embedder instance
embedder = LegalDocumentEmbedder()


def get_embedder() -> LegalDocumentEmbedder:
    """Get the global embedder instance."""
    return embedder 