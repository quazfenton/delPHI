"""
delPHI Oracle - Vector Database Integration
Semantic search and content indexing using ChromaDB
"""

import asyncio
from typing import List, Dict, Optional, Any, Union
from datetime import datetime
from dataclasses import dataclass
import hashlib
import os

try:
    import chromadb
    from chromadb.config import Settings as ChromaSettings
    from chromadb.utils import embedding_functions
    CHROMADB_AVAILABLE = True
except ImportError:
    CHROMADB_AVAILABLE = False
    chromadb = None

import numpy as np

from ..core.config import config
from ..core.logging import logger, monitor_performance, ProcessingError
from ..storage.sqlite_manager import sqlite_manager
from ..processing.text_processor import text_processor


@dataclass
class VectorDocument:
    """Document for vector storage"""
    id: str
    content: str
    metadata: Dict[str, Any]
    embedding: Optional[List[float]] = None
    created_at: datetime = None
    
    def __post_init__(self):
        if self.created_at is None:
            self.created_at = datetime.utcnow()


@dataclass
class SearchResult:
    """Search result"""
    document: VectorDocument
    score: float
    snippet: str


class ChromaVectorStore:
    """
    Vector store using ChromaDB for semantic search.
    
    Features:
    - Local persistence (no cloud required)
    - Semantic search
    - Metadata filtering
    - Automatic embedding generation
    - Batch operations
    """
    
    def __init__(self, persist_directory: str = "./data/vectors"):
        if not CHROMADB_AVAILABLE:
            raise ImportError(
                "ChromaDB not installed. Run: pip install chromadb"
            )
        
        self.persist_directory = persist_directory
        os.makedirs(persist_directory, exist_ok=True)
        
        # Initialize ChromaDB client with persistence
        self.client = chromadb.PersistentClient(
            path=persist_directory,
            settings=ChromaSettings(
                anonymized_telemetry=False,
                allow_reset=True
            )
        )
        
        # Get or create collection
        # Use sentence transformer for embeddings
        try:
            embedding_func = embedding_functions.SentenceTransformerEmbeddingFunction(
                model_name="all-MiniLM-L6-v2"
            )
        except:
            # Fallback to default
            embedding_func = None
        
        self.collection = self.client.get_or_create_collection(
            name="delphi_content",
            embedding_function=embedding_func,
            metadata={"hnsw:space": "cosine"}  # Cosine similarity
        )
        
        logger.info("ChromaDB vector store initialized",
                   persist_directory=persist_directory)
    
    def _generate_id(self, content: str, metadata: Dict) -> str:
        """Generate unique document ID"""
        key_data = f"{content}:{str(metadata)}"
        return hashlib.sha256(key_data.encode()).hexdigest()[:32]
    
    @monitor_performance("vector_add_document")
    async def add_document(self, doc: VectorDocument) -> str:
        """
        Add document to vector store.
        
        Args:
            doc: Document to add
        
        Returns:
            Document ID
        """
        try:
            # Generate embedding if not provided
            if doc.embedding is None:
                doc.embedding = text_processor.get_embedding(doc.content)
            
            # Add to collection
            self.collection.add(
                ids=[doc.id],
                embeddings=[doc.embedding],
                documents=[doc.content],
                metadatas=[self._serialize_metadata(doc.metadata, doc.created_at)]
            )
            
            logger.debug("Document added to vector store",
                        doc_id=doc.id,
                        content_length=len(doc.content))
            
            return doc.id
            
        except Exception as e:
            logger.error("Failed to add document", error=str(e))
            raise ProcessingError(f"Vector store add failed: {str(e)}")
    
    @monitor_performance("vector_add_batch")
    async def add_documents(self, docs: List[VectorDocument]) -> int:
        """
        Add multiple documents in batch.
        
        Args:
            docs: List of documents
        
        Returns:
            Number of documents added
        """
        if not docs:
            return 0
        
        try:
            ids = []
            embeddings = []
            documents = []
            metadatas = []
            
            for doc in docs:
                # Generate embedding if needed
                if doc.embedding is None:
                    doc.embedding = text_processor.get_embedding(doc.content)
                
                ids.append(doc.id)
                embeddings.append(doc.embedding)
                documents.append(doc.content)
                metadatas.append(self._serialize_metadata(doc.metadata, doc.created_at))
            
            # Batch add
            self.collection.add(
                ids=ids,
                embeddings=embeddings,
                documents=documents,
                metadatas=metadatas
            )
            
            logger.info("Batch documents added", count=len(docs))
            
            return len(docs)
            
        except Exception as e:
            logger.error("Batch add failed", error=str(e))
            raise ProcessingError(f"Vector store batch add failed: {str(e)}")
    
    @monitor_performance("vector_search")
    async def search(
        self,
        query: str,
        top_k: int = 10,
        filter_metadata: Optional[Dict[str, Any]] = None
    ) -> List[SearchResult]:
        """
        Semantic search.
        
        Args:
            query: Search query
            top_k: Number of results
            filter_metadata: Metadata filters (e.g., {"source": "twitter"})
        
        Returns:
            List of search results
        """
        try:
            # Generate query embedding
            query_embedding = text_processor.get_embedding(query)
            
            # Build where clause for filtering
            where_clause = None
            if filter_metadata:
                where_clause = {}
                for key, value in filter_metadata.items():
                    if isinstance(value, dict):
                        # Support operators: $eq, $ne, $gt, $gte, $lt, $lte, $in
                        where_clause[key] = value
                    else:
                        where_clause[key] = {"$eq": value}
            
            # Query collection
            results = self.collection.query(
                query_embeddings=[query_embedding],
                n_results=top_k,
                where=where_clause,
                include=["documents", "metadatas", "distances"]
            )
            
            # Parse results
            search_results = []
            if results and results['ids'] and results['ids'][0]:
                for i, doc_id in enumerate(results['ids'][0]):
                    content = results['documents'][0][i]
                    metadata = results['metadatas'][0][i]
                    distance = results['distances'][0][i] if results['distances'] else 0
                    
                    # Convert distance to similarity score (cosine distance)
                    score = 1 - distance
                    
                    doc = VectorDocument(
                        id=doc_id,
                        content=content,
                        metadata=self._deserialize_metadata(metadata),
                        created_at=datetime.fromisoformat(metadata.get('created_at')) if metadata.get('created_at') else None
                    )
                    
                    # Generate snippet
                    snippet = content[:200] + "..." if len(content) > 200 else content
                    
                    search_results.append(SearchResult(
                        document=doc,
                        score=score,
                        snippet=snippet
                    ))
            
            logger.debug("Vector search completed",
                        query=query[:50],
                        results=len(search_results))
            
            return search_results
            
        except Exception as e:
            logger.error("Vector search failed", error=str(e))
            return []
    
    @monitor_performance("vector_delete")
    async def delete_document(self, doc_id: str) -> bool:
        """Delete document by ID"""
        try:
            self.collection.delete(ids=[doc_id])
            logger.debug("Document deleted", doc_id=doc_id)
            return True
        except Exception as e:
            logger.error("Document delete failed", error=str(e))
            return False
    
    @monitor_performance("vector_delete_by_filter")
    async def delete_by_filter(self, filter_metadata: Dict[str, Any]) -> int:
        """Delete documents matching filter"""
        try:
            # Build where clause
            where_clause = {}
            for key, value in filter_metadata.items():
                where_clause[key] = {"$eq": value}
            
            # Get matching IDs first
            results = self.collection.get(
                where=where_clause,
                include=[]
            )
            
            count = len(results['ids']) if results and results['ids'] else 0
            
            if count > 0:
                self.collection.delete(
                    where=where_clause
                )
                logger.info("Documents deleted by filter", count=count)
            
            return count
            
        except Exception as e:
            logger.error("Delete by filter failed", error=str(e))
            return 0
    
    async def get_document(self, doc_id: str) -> Optional[VectorDocument]:
        """Get document by ID"""
        try:
            results = self.collection.get(
                ids=[doc_id],
                include=["documents", "metadatas", "embeddings"]
            )
            
            if results and results['ids'] and results['ids'][0]:
                doc_id = results['ids'][0]
                content = results['documents'][0]
                metadata = results['metadatas'][0]
                embedding = results['embeddings'][0] if results['embeddings'] else None
                
                return VectorDocument(
                    id=doc_id,
                    content=content,
                    metadata=self._deserialize_metadata(metadata),
                    embedding=embedding,
                    created_at=datetime.fromisoformat(metadata.get('created_at')) if metadata.get('created_at') else None
                )
            
            return None
            
        except Exception as e:
            logger.error("Get document failed", error=str(e))
            return None
    
    async def get_stats(self) -> Dict[str, Any]:
        """Get vector store statistics"""
        try:
            count = self.collection.count()
            
            return {
                "total_documents": count,
                "collection_name": self.collection.name,
                "persist_directory": self.persist_directory
            }
        except Exception as e:
            logger.error("Get stats failed", error=str(e))
            return {}
    
    def _serialize_metadata(self, metadata: Dict, created_at: datetime) -> Dict:
        """Serialize metadata for storage"""
        serialized = metadata.copy()
        serialized['created_at'] = created_at.isoformat()
        
        # Ensure all values are JSON serializable
        for key, value in serialized.items():
            if isinstance(value, (set, tuple)):
                serialized[key] = list(value)
            elif isinstance(value, datetime):
                serialized[key] = value.isoformat()
        
        return serialized
    
    def _deserialize_metadata(self, metadata: Dict) -> Dict:
        """Deserialize metadata from storage"""
        deserialized = metadata.copy()
        
        if 'created_at' in deserialized:
            try:
                deserialized['created_at'] = datetime.fromisoformat(deserialized['created_at'])
            except:
                pass
        
        return deserialized
    
    async def reset(self):
        """Reset/clear all data"""
        try:
            self.client.reset()
            # Recreate collection
            self.collection = self.client.get_or_create_collection(
                name="delphi_content",
                metadata={"hnsw:space": "cosine"}
            )
            logger.info("Vector store reset")
        except Exception as e:
            logger.error("Vector store reset failed", error=str(e))
            raise


class SemanticSearchEngine:
    """
    High-level semantic search engine.
    Integrates vector search with traditional search.
    """
    
    def __init__(self, vector_store: Optional[ChromaVectorStore] = None):
        self.vector_store = vector_store or ChromaVectorStore()
        self._ensure_index_table()
    
    def _ensure_index_table(self):
        """Create index tracking table"""
        sqlite_manager.execute("""
            CREATE TABLE IF NOT EXISTS vector_index (
                content_id TEXT PRIMARY KEY,
                vector_id TEXT,
                indexed_at TEXT,
                content_hash TEXT
            )
        """)
    
    async def index_content(
        self,
        content: str,
        metadata: Dict[str, Any],
        content_id: Optional[str] = None
    ) -> str:
        """
        Index content for semantic search.
        
        Args:
            content: Content to index
            metadata: Metadata (source, author, etc.)
            content_id: Optional content ID
        
        Returns:
            Vector document ID
        """
        if not content_id:
            content_id = hashlib.sha256(content.encode()).hexdigest()[:16]
        
        # Check if already indexed
        existing = sqlite_manager.fetch_one(
            "SELECT vector_id FROM vector_index WHERE content_id = ?",
            (content_id,)
        )
        
        if existing:
            logger.debug("Content already indexed", content_id=content_id)
            return existing[0]
        
        # Create vector document
        doc = VectorDocument(
            id=content_id,
            content=content,
            metadata=metadata
        )
        
        # Add to vector store
        vector_id = await self.vector_store.add_document(doc)
        
        # Track in SQLite
        sqlite_manager.execute("""
            INSERT INTO vector_index (content_id, vector_id, indexed_at, content_hash)
            VALUES (?, ?, ?, ?)
        """, (
            content_id,
            vector_id,
            datetime.utcnow().isoformat(),
            hashlib.sha256(content.encode()).hexdigest()[:32]
        ))
        
        logger.info("Content indexed",
                   content_id=content_id,
                   vector_id=vector_id)
        
        return vector_id
    
    async def search(
        self,
        query: str,
        top_k: int = 10,
        filters: Optional[Dict[str, Any]] = None,
        min_score: float = 0.5
    ) -> List[SearchResult]:
        """
        Search indexed content.
        
        Args:
            query: Search query
            top_k: Number of results
            filters: Metadata filters
            min_score: Minimum similarity score
        
        Returns:
            Search results
        """
        # Vector search
        results = await self.vector_store.search(
            query=query,
            top_k=top_k * 2,  # Get more for filtering
            filter_metadata=filters
        )
        
        # Filter by score
        filtered = [r for r in results if r.score >= min_score]
        
        # Sort by score
        filtered.sort(key=lambda x: x.score, reverse=True)
        
        # Limit to top_k
        return filtered[:top_k]
    
    async def hybrid_search(
        self,
        query: str,
        keyword_query: Optional[str] = None,
        top_k: int = 10,
        alpha: float = 0.7
    ) -> List[SearchResult]:
        """
        Hybrid search combining semantic and keyword search.
        
        Args:
            query: Semantic search query
            keyword_query: Keyword search query (defaults to query)
            top_k: Number of results
            alpha: Weight for semantic search (0.7 = 70% semantic, 30% keyword)
        
        Returns:
            Combined results
        """
        keyword_query = keyword_query or query
        
        # Semantic search
        semantic_results = await self.search(query, top_k=top_k * 2)
        
        # Keyword search from SQLite
        keyword_results = self._keyword_search(keyword_query, top_k=top_k * 2)
        
        # Combine results with weighted scoring
        combined = {}
        
        # Add semantic results
        for result in semantic_results:
            combined[result.document.id] = {
                'document': result.document,
                'score': result.score * alpha,
                'snippet': result.snippet
            }
        
        # Add keyword results with weight
        for result in keyword_results:
            if result['id'] in combined:
                combined[result['id']]['score'] += (1 - alpha) * result['score']
            else:
                combined[result['id']] = {
                    'document': VectorDocument(
                        id=result['id'],
                        content=result['content'],
                        metadata=result['metadata']
                    ),
                    'score': (1 - alpha) * result['score'],
                    'snippet': result['snippet']
                }
        
        # Sort by combined score
        sorted_results = sorted(
            combined.values(),
            key=lambda x: x['score'],
            reverse=True
        )
        
        # Convert to SearchResult
        return [
            SearchResult(
                document=item['document'],
                score=item['score'],
                snippet=item['snippet']
            )
            for item in sorted_results[:top_k]
        ]
    
    def _keyword_search(self, query: str, top_k: int = 20) -> List[Dict]:
        """Traditional keyword search from SQLite"""
        # Simple full-text search
        rows = sqlite_manager.fetch_all("""
            SELECT id, content, metadata
            FROM posts
            WHERE content LIKE ?
            ORDER BY timestamp DESC
            LIMIT ?
        """, (f"%{query}%", top_k))
        
        results = []
        for row in rows:
            content = row[1]
            # Simple scoring based on keyword frequency
            score = content.lower().count(query.lower()) / len(content.split())
            
            results.append({
                'id': row[0],
                'content': content,
                'metadata': json.loads(row[2]) if row[2] else {},
                'score': score,
                'snippet': content[:200] + "..." if len(content) > 200 else content
            })
        
        return results
    
    async def get_similar_content(
        self,
        content_id: str,
        top_k: int = 5
    ) -> List[SearchResult]:
        """Find content similar to a given document"""
        # Get the document
        doc = await self.vector_store.get_document(content_id)
        
        if not doc or not doc.embedding:
            return []
        
        # Search with document's embedding
        query_embedding = doc.embedding
        
        try:
            results = self.collection.query(
                query_embeddings=[query_embedding],
                n_results=top_k + 1,  # +1 to include the document itself
                include=["documents", "metadatas", "distances"]
            )
            
            # Skip the first result (the document itself)
            search_results = []
            if results and results['ids'] and len(results['ids'][0]) > 1:
                for i in range(1, min(len(results['ids'][0]), top_k + 1)):
                    doc_id = results['ids'][0][i]
                    content = results['documents'][0][i]
                    metadata = results['metadatas'][0][i]
                    distance = results['distances'][0][i] if results['distances'] else 0
                    
                    score = 1 - distance
                    
                    search_results.append(SearchResult(
                        document=VectorDocument(
                            id=doc_id,
                            content=content,
                            metadata=self._deserialize_metadata(metadata)
                        ),
                        score=score,
                        snippet=content[:200] + "..." if len(content) > 200 else content
                    ))
            
            return search_results
            
        except Exception as e:
            logger.error("Similar content search failed", error=str(e))
            return []
    
    def _deserialize_metadata(self, metadata: Dict) -> Dict:
        """Deserialize metadata"""
        deserialized = metadata.copy()
        if 'created_at' in deserialized:
            try:
                deserialized['created_at'] = datetime.fromisoformat(deserialized['created_at'])
            except:
                pass
        return deserialized


# Global instances
vector_store = None
search_engine = None
_initialized = False


def get_vector_store(persist_directory: str = "./data/vectors"):
    """
    Get or create vector store instance (lazy initialization).
    
    Args:
        persist_directory: Directory for ChromaDB persistence
    
    Returns:
        ChromaVectorStore instance or None if unavailable
    """
    global vector_store, search_engine, _initialized
    
    if not _initialized:
        if not CHROMADB_AVAILABLE:
            logger.warning("ChromaDB not installed - vector search disabled")
            logger.info("Install with: pip install chromadb")
            return None
        
        try:
            vector_store = ChromaVectorStore(persist_directory)
            search_engine = SemanticSearchEngine(vector_store)
            _initialized = True
            logger.info("Vector store initialized", path=persist_directory)
        except Exception as e:
            logger.error("Vector store initialization failed", error=str(e))
            return None
    
    return vector_store


def init_vector_store(persist_directory: str = "./data/vectors"):
    """Initialize vector store (deprecated - use get_vector_store instead)"""
    return get_vector_store(persist_directory)


# Convenience functions
async def index_content(content: str, metadata: Dict, **kwargs):
    """Index content for search"""
    store = get_vector_store()
    if store and search_engine:
        return await search_engine.index_content(content, metadata, **kwargs)
    return None


async def semantic_search(query: str, **kwargs):
    """Semantic search"""
    if search_engine:
        return await search_engine.search(query, **kwargs)
    return []


async def hybrid_search(query: str, **kwargs):
    """Hybrid search"""
    if search_engine:
        return await search_engine.hybrid_search(query, **kwargs)
    return []
