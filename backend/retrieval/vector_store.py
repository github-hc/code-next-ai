import os
import re
import weaviate
import weaviate.classes.config as wvc
import weaviate.classes.query as wvq
from typing import List, Dict, Any

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    VectorParams,
    PointStruct,
    SparseVectorParams,
    SparseIndexParams,
    SparseVector,
    Prefetch,
    FusionQuery,
    Fusion,
)

from backend.models.chunk import CodeChunk

class WeaviateVectorStore:
    """
    Manages storing and retrieving CodeChunks in a local Weaviate instance.
    """
    
    def __init__(self, host: str = "localhost", port: int = 8080, grpc_port: int = 50051, collection_name: str = "CodingAgent"):
        """
        Initializes the Weaviate client.
        """
        self.host = host
        self.port = port
        self.grpc_port = grpc_port
        self.collection_name = collection_name
        self.client = weaviate.connect_to_local(
            host=self.host,
            port=self.port,
            grpc_port=self.grpc_port,
        )
        self._ensure_collection()

    def _ensure_collection(self):
        if not self.client.collections.exists(self.collection_name):
            self.client.collections.create(
                name=self.collection_name,
                vectorizer_config=None,  # We manage embeddings ourselves
                properties=[
                    wvc.Property(name="chunk_id",        data_type=wvc.DataType.TEXT),
                    wvc.Property(name="file_path",       data_type=wvc.DataType.TEXT),
                    wvc.Property(name="symbol_name",     data_type=wvc.DataType.TEXT),
                    wvc.Property(name="chunk_type",      data_type=wvc.DataType.TEXT),
                    wvc.Property(name="start_line",      data_type=wvc.DataType.INT),
                    wvc.Property(name="end_line",        data_type=wvc.DataType.INT),
                    wvc.Property(name="code",            data_type=wvc.DataType.TEXT),
                    wvc.Property(name="docstring",       data_type=wvc.DataType.TEXT),
                    wvc.Property(name="imports",         data_type=wvc.DataType.TEXT),
                    wvc.Property(name="function_calls",  data_type=wvc.DataType.TEXT),
                ]
            )

    def close(self):
        try:
            self.client.close()
        except Exception:
            pass

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

    def clear(self):
        """
        Deletes the entire collection from Weaviate and recreates an empty one.
        """
        try:
            if self.client.collections.exists(self.collection_name):
                self.client.collections.delete(self.collection_name)
        except Exception as e:
            print(f"Error deleting collection: {e}")
        self._ensure_collection()

    def add_chunks(self, chunks: List[CodeChunk]):
        """
        Adds a batch of CodeChunks to the Weaviate collection.
        Assumes that the chunks already have their embeddings populated.
        """
        if not chunks:
            return

        collection = self.client.collections.get(self.collection_name)
        with collection.batch.dynamic() as batch:
            for chunk in chunks:
                if not chunk.embedding:
                    print(f"Warning: Chunk {chunk.chunk_id} has no embedding. Skipping.")
                    continue
                    
                properties = {
                    "chunk_id":       chunk.chunk_id,
                    "file_path":      chunk.file_path,
                    "symbol_name":    chunk.symbol_name,
                    "chunk_type":     chunk.chunk_type,
                    "start_line":     chunk.start_line,
                    "end_line":       chunk.end_line,
                    "code":           chunk.code,
                    "docstring":      chunk.docstring or "",
                    "imports":        "\n".join(chunk.imports),
                    "function_calls": "\n".join(chunk.function_calls),
                }
                
                batch.add_object(
                    properties=properties,
                    vector=chunk.embedding
                )
                
        failed = collection.batch.failed_objects
        if failed:
            print(f"Warning: {len(failed)} errors occurred during batch import.")
            for failed_obj in failed:
                print(f"  Failed object: {failed_obj}")

    def hybrid_search(self, query: str, query_embedding: List[float], n_results: int = 10) -> List[Dict[str, Any]]:
        """
        Performs Weaviate's native hybrid search.
        
        Returns:
            A list of ranked result dictionaries in the structure expected by the orchestrator.
        """
        collection = self.client.collections.get(self.collection_name)
        response = collection.query.hybrid(
            query=query,
            vector=query_embedding,
            limit=n_results,
            return_metadata=wvq.MetadataQuery(score=True)
        )
        
        formatted_results = []
        for obj in response.objects:
            formatted_results.append({
                "chunk_id": obj.properties.get("chunk_id"),
                "file_path": obj.properties.get("file_path"),
                "symbol_name": obj.properties.get("symbol_name"),
                "start_line": int(obj.properties.get("start_line", 0)),
                "end_line": int(obj.properties.get("end_line", 0)),
                "score": obj.metadata.score if obj.metadata.score is not None else 0.0,
                "code": obj.properties.get("code", "")
            })
        return formatted_results


# ---------------------------------------------------------------------------
# Qdrant Vector Store (local filesystem — no Docker / server required)
# ---------------------------------------------------------------------------

def _bm25_sparse_vector(text: str) -> SparseVector:
    """
    Lightweight BM25-style sparse vector built purely from term frequencies.
    Uses a simple TF weighting so no external BM25 library is required.
    The vocabulary is hashed to integer indices deterministically using md5.
    """
    import math
    import hashlib
    tokens = re.findall(r"[A-Za-z0-9_]+", text.lower())
    if not tokens:
        return SparseVector(indices=[], values=[])

    tf: Dict[int, int] = {}
    for tok in tokens:
        # Use MD5 to make the hash deterministic across processes/restarts
        hash_val = int(hashlib.md5(tok.encode('utf-8')).hexdigest(), 16)
        idx = hash_val % (2 ** 24)  # keep indices in a safe range
        tf[idx] = tf.get(idx, 0) + 1

    n = len(tokens)
    # Qdrant sparse vectors require indices to be sorted in ascending order
    sorted_tf = sorted(tf.items())
    indices = [item[0] for item in sorted_tf]
    values = [float(1 + math.log(item[1])) for item in sorted_tf]
    return SparseVector(indices=indices, values=values)


class QdrantVectorStore:
    """
    Manages storing and retrieving CodeChunks in a **local** Qdrant collection.
    Data is persisted on disk under *storage_path* — no Docker or Qdrant server
    is required.  The collection uses two named vectors:

    * ``dense``  — the float embedding produced by OllamaEmbedder
    * ``sparse`` — a lightweight BM25-style sparse vector for keyword matching

    Hybrid search fuses both signals with Qdrant's built-in RRF fusion.
    """

    DENSE_VECTOR  = "dense"
    SPARSE_VECTOR = "sparse"

    def __init__(
        self,
        storage_path: str = "./qdrant_storage",
        collection_name: str = "CodingAgent",
        vector_size: int = 768,          # nomic-embed-text default
    ):
        self.storage_path     = storage_path
        self.collection_name  = collection_name
        self.vector_size      = vector_size
        self.client           = QdrantClient(path=storage_path)
        self._ensure_collection()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _ensure_collection(self):
        """Create the collection if it does not already exist."""
        existing = {c.name for c in self.client.get_collections().collections}
        if self.collection_name not in existing:
            self.client.create_collection(
                collection_name=self.collection_name,
                vectors_config={
                    self.DENSE_VECTOR: VectorParams(
                        size=self.vector_size,
                        distance=Distance.COSINE,
                    )
                },
                sparse_vectors_config={
                    self.SPARSE_VECTOR: SparseVectorParams(
                        index=SparseIndexParams(on_disk=False)
                    )
                },
            )

    # ------------------------------------------------------------------
    # Context-manager support
    # ------------------------------------------------------------------

    def close(self):
        """Close the underlying Qdrant client gracefully."""
        try:
            self.client.close()
        except Exception:
            pass

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def clear(self):
        """Delete and recreate the collection (full re-index)."""
        try:
            self.client.delete_collection(self.collection_name)
        except Exception as e:
            print(f"[Qdrant] Error deleting collection: {e}")
        self._ensure_collection()

    def add_chunks(self, chunks: List["CodeChunk"]) -> None:  # type: ignore[name-defined]
        """
        Add a batch of CodeChunks to the local Qdrant collection.
        Each chunk must already have its ``embedding`` populated.
        """
        if not chunks:
            return

        points: List[PointStruct] = []
        for chunk in chunks:
            if not chunk.embedding:
                print(f"[Qdrant] Warning: Chunk {chunk.chunk_id} has no embedding. Skipping.")
                continue

            # Enrich sparse vector with symbol name + file path + imports + calls for better keyword recall
            # Including file_path ensures filename keywords (e.g. "app-routing", "auth")
            # are searchable — critical for queries like "routes in app-routing"
            file_basename = os.path.basename(chunk.file_path)  # e.g. "app-routing.module.ts"
            file_stem = os.path.splitext(file_basename)[0]     # e.g. "app-routing.module"
            sparse_text = "\n".join([
                chunk.code,
                chunk.symbol_name,
                file_basename,
                file_stem,
                chunk.file_path,
                " ".join(chunk.imports),
                " ".join(chunk.function_calls),
            ])
            sparse_vec = _bm25_sparse_vector(sparse_text)

            point = PointStruct(
                id=abs(hash(chunk.chunk_id)) % (2 ** 63),
                payload={
                    "chunk_id":       chunk.chunk_id,
                    "file_path":      chunk.file_path,
                    "symbol_name":    chunk.symbol_name,
                    "chunk_type":     chunk.chunk_type,
                    "start_line":     chunk.start_line,
                    "end_line":       chunk.end_line,
                    "code":           chunk.code,
                    "docstring":      chunk.docstring or "",
                    "imports":        chunk.imports,
                    "function_calls": chunk.function_calls,
                },
                vector={
                    self.DENSE_VECTOR:  chunk.embedding,
                    self.SPARSE_VECTOR: sparse_vec,
                },
            )
            points.append(point)

        if points:
            self.client.upsert(collection_name=self.collection_name, points=points)

    def hybrid_search(
        self,
        query: str,
        query_embedding: List[float],
        n_results: int = 10,
    ) -> List[Dict[str, Any]]:
        """
        Hybrid search using Qdrant's native RRF fusion.

        Combines:
        * Dense cosine similarity on the ``dense`` named vector.
        * BM25-style sparse keyword match on the ``sparse`` named vector.

        Returns a list of result dicts matching the format expected by the
        orchestrator / LLM generation layer.
        """
        query_sparse = _bm25_sparse_vector(query)

        results = self.client.query_points(
            collection_name=self.collection_name,
            prefetch=[
                # Dense semantic search — pass raw float list + vector name via `using`
                Prefetch(
                    query=query_embedding,
                    using=self.DENSE_VECTOR,
                    limit=n_results * 3,
                ),
                # Sparse BM25 keyword search — pass SparseVector + vector name via `using`
                Prefetch(
                    query=query_sparse,
                    using=self.SPARSE_VECTOR,
                    limit=n_results * 3,
                ),
            ],
            query=FusionQuery(fusion=Fusion.RRF),
            limit=n_results,
            with_payload=True,
        )

        formatted: List[Dict[str, Any]] = []
        for pt in results.points:
            p = pt.payload or {}
            formatted.append({
                "chunk_id":       p.get("chunk_id"),
                "file_path":      p.get("file_path"),
                "symbol_name":    p.get("symbol_name"),
                "chunk_type":     p.get("chunk_type", ""),
                "start_line":     int(p.get("start_line", 0)),
                "end_line":       int(p.get("end_line", 0)),
                "score":          pt.score if pt.score is not None else 0.0,
                "code":           p.get("code", ""),
                "docstring":      p.get("docstring", ""),
                "imports":        p.get("imports", []),
                "function_calls": p.get("function_calls", []),
            })
        return formatted
