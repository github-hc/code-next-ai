"""
Graph-based storage using Neo4j for code chunks and their relationships.
Stores code chunks as nodes and creates relationships based on:
- File dependencies
- Function/class references
- Import relationships
"""

from neo4j import GraphDatabase
from typing import List, Dict, Optional, Tuple
import os


class Neo4jGraphStore:
    """
    Neo4j-based graph store for code chunks and their relationships.
    Creates a graph DB with chunks as nodes and relationships based on code structure.
    """

    def __init__(self, uri: str = None, username: str = None, password: str = None):
        """
        Initialize Neo4j connection.
        
        Args:
            uri: Neo4j connection URI (default: "neo4j://localhost:7687")
            username: Neo4j username (default: "neo4j")
            password: Neo4j password (default: "password")
        """
        self.uri = uri or os.getenv("NEO4J_URI", "neo4j://localhost:7687")
        self.username = username or os.getenv("NEO4J_USERNAME", "neo4j")
        self.password = password or os.getenv("NEO4J_PASSWORD", "password")
        
        self.driver = None
        try:
            self.driver = GraphDatabase.driver(self.uri, auth=(self.username, self.password))
            self.driver.verify_connectivity()
            print(f"[✓] Connected to Neo4j at {self.uri}")
        except Exception as e:
            if self.driver is not None:
                self.driver.close()
                self.driver = None
            print(f"[!] Failed to connect to Neo4j: {e}")
            print(f"    Make sure Neo4j is running at {self.uri}")
            raise

    def close(self):
        """Close the Neo4j connection."""
        if self.driver:
            self.driver.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

    def clear_database(self):
        """Clear all nodes and relationships from the database."""
        with self.driver.session() as session:
            session.run("MATCH (n) DETACH DELETE n")
            print("[*] Cleared Neo4j database")

    def create_chunk_node(
        self,
        chunk_id: str,
        symbol_name: str,
        file_path: str,
        code: str,
        start_line: int,
        end_line: int,
        symbol_type: str,
        embedding_vector: List[float] = None,
    ) -> bool:
        """
        Create a chunk node in the graph.
        
        Args:
            chunk_id: Unique identifier for the chunk
            symbol_name: Name of the symbol (function, class, etc.)
            file_path: Path to the source file
            code: Code content
            start_line: Starting line number
            end_line: Ending line number
            symbol_type: Type of symbol (function, class, method, etc.)
            embedding_vector: Optional embedding vector for vector search
            
        Returns:
            True if successful, False otherwise
        """
        try:
            with self.driver.session() as session:
                query = """
                CREATE (chunk:CodeChunk {
                    id: $chunk_id,
                    symbol_name: $symbol_name,
                    file_path: $file_path,
                    code: $code,
                    start_line: $start_line,
                    end_line: $end_line,
                    symbol_type: $symbol_type,
                    embedding: $embedding
                })
                RETURN chunk.id as id
                """
                
                result = session.run(
                    query,
                    chunk_id=chunk_id,
                    symbol_name=symbol_name,
                    file_path=file_path,
                    code=code,
                    start_line=start_line,
                    end_line=end_line,
                    symbol_type=symbol_type,
                    embedding=embedding_vector,
                )
                result.consume()
                return True
        except Exception as e:
            print(f"[!] Error creating chunk node: {e}")
            return False

    def create_relationship(
        self,
        from_chunk_id: str,
        to_chunk_id: str,
        relationship_type: str,
        metadata: Dict = None,
    ) -> bool:
        """
        Create a relationship between two chunks.
        
        Args:
            from_chunk_id: Source chunk ID
            to_chunk_id: Target chunk ID
            relationship_type: Type of relationship (CALLS, IMPORTS, REFERENCES, etc.)
            metadata: Optional metadata about the relationship
            
        Returns:
            True if successful, False otherwise
        """
        try:
            with self.driver.session() as session:
                query = f"""
                MATCH (from:CodeChunk {{id: $from_id}})
                MATCH (to:CodeChunk {{id: $to_id}})
                CREATE (from)-[:{relationship_type} $props]->(to)
                RETURN 1
                """
                
                props = metadata or {}
                result = session.run(query, from_id=from_chunk_id, to_id=to_chunk_id, props=props)
                result.consume()
                return True
        except Exception as e:
            print(f"[!] Error creating relationship: {e}")
            return False

    def graph_search(
        self, query_terms: List[str], hop_depth: int = 2, limit: int = 10
    ) -> List[Dict]:
        """
        Search the graph for chunks matching query terms and their related nodes.
        
        Args:
            query_terms: List of terms to search for in chunk content or symbol names
            hop_depth: Number of hops to traverse in the graph (default: 2)
            limit: Maximum number of results to return
            
        Returns:
            List of matching chunks with their relationships
        """
        try:
            with self.driver.session() as session:
                # Build search terms condition
                term_conditions = " OR ".join(
                    [
                        f"chunk.symbol_name CONTAINS '{term}' OR chunk.code CONTAINS '{term}'"
                        for term in query_terms
                    ]
                )
                
                if not term_conditions:
                    term_conditions = "1=1"
                
                # Query to find matching chunks and their related nodes
                query = f"""
                MATCH (chunk:CodeChunk)
                WHERE {term_conditions}
                CALL apoc.path.expandConfig(chunk, {{
                    relationshipFilter: '',
                    maxLevel: $hop_depth,
                    limit: $limit
                }})
                YIELD path
                WITH chunk, NODES(path) as related_nodes
                RETURN DISTINCT chunk.id as id, 
                       chunk.symbol_name as symbol_name,
                       chunk.file_path as file_path,
                       chunk.code as code,
                       chunk.start_line as start_line,
                       chunk.end_line as end_line,
                       chunk.symbol_type as symbol_type,
                       [n in related_nodes WHERE n <> chunk | {{
                           id: n.id,
                           symbol_name: n.symbol_name,
                           type: labels(n)[0]
                       }}] as related_chunks
                LIMIT $limit
                """
                
                results = session.run(query, hop_depth=hop_depth, limit=limit)
                return [dict(record) for record in results]
        except Exception as e:
            print(f"[!] Error during graph search: {e}")
            return []

    def simple_graph_search(
        self, query_terms: List[str], limit: int = 10
    ) -> List[Dict]:
        """
        Simple graph search without APOC (if APOC not available).
        Searches for chunks matching query terms using parameterised queries
        to avoid Cypher injection and handle special characters safely.
        
        Args:
            query_terms: List of terms to search for
            limit: Maximum number of results to return
            
        Returns:
            List of matching chunks
        """
        try:
            with self.driver.session() as session:
                # Filter out stopwords and very short terms to reduce noise
                stopwords = {'how', 'is', 'in', 'the', 'a', 'an', 'this', 'that',
                             'are', 'was', 'were', 'be', 'been', 'being', 'do',
                             'does', 'did', 'to', 'of', 'and', 'or', 'it', 'its'}
                meaningful_terms = [
                    t for t in query_terms
                    if len(t) > 2 and t.lower() not in stopwords
                ]
                # Fall back to all terms if filtering leaves nothing
                search_terms = meaningful_terms if meaningful_terms else query_terms

                # Use a fully parameterised ANY() predicate to avoid injection
                # and handle special characters (e.g. '?') gracefully.
                query = """
                MATCH (chunk:CodeChunk)
                WHERE ANY(term IN $terms WHERE
                    toLower(chunk.symbol_name) CONTAINS toLower(term) OR
                    toLower(chunk.code)        CONTAINS toLower(term)
                )
                OPTIONAL MATCH (chunk)-[rel]->(related:CodeChunk)
                RETURN chunk.id          AS id,
                       chunk.symbol_name AS symbol_name,
                       chunk.file_path   AS file_path,
                       chunk.code        AS code,
                       chunk.start_line  AS start_line,
                       chunk.end_line    AS end_line,
                       chunk.symbol_type AS symbol_type,
                       COLLECT(DISTINCT related.symbol_name) AS related_symbols
                LIMIT $limit
                """

                results = session.run(query, terms=search_terms, limit=limit)
                return [dict(record) for record in results]
        except Exception as e:
            print(f"[!] Error during simple graph search: {e}")
            return []

    def get_chunk_context(self, chunk_id: str, hop_depth: int = 2) -> Dict:
        """
        Get a chunk and its related context from the graph.
        
        Args:
            chunk_id: ID of the chunk
            hop_depth: Number of hops to traverse
            
        Returns:
            Chunk data with context
        """
        try:
            with self.driver.session() as session:
                query = """
                MATCH (chunk:CodeChunk {id: $chunk_id})
                OPTIONAL MATCH (chunk)-[*1..2]->(related:CodeChunk)
                RETURN chunk as main_chunk,
                       COLLECT(DISTINCT related) as context_chunks
                """
                
                result = session.run(query, chunk_id=chunk_id)
                record = result.single()
                
                if not record:
                    return None
                
                chunk = record["main_chunk"]
                context = record["context_chunks"] or []
                
                return {
                    "id": chunk["id"],
                    "symbol_name": chunk["symbol_name"],
                    "file_path": chunk["file_path"],
                    "code": chunk["code"],
                    "start_line": chunk["start_line"],
                    "end_line": chunk["end_line"],
                    "symbol_type": chunk["symbol_type"],
                    "context": [
                        {
                            "id": c["id"],
                            "symbol_name": c["symbol_name"],
                            "file_path": c["file_path"],
                            "code": c["code"],
                        }
                        for c in context
                    ],
                }
        except Exception as e:
            print(f"[!] Error getting chunk context: {e}")
            return None

    def get_chunk_by_id(self, chunk_id: str) -> Optional[Dict]:
        """Get a chunk by its ID."""
        try:
            with self.driver.session() as session:
                query = """
                MATCH (chunk:CodeChunk {id: $chunk_id})
                RETURN chunk
                """
                
                result = session.run(query, chunk_id=chunk_id)
                record = result.single()
                
                if record:
                    chunk = record["chunk"]
                    return dict(chunk)
                return None
        except Exception as e:
            print(f"[!] Error getting chunk: {e}")
            return None

    def get_all_chunks(self, limit: int = 1000) -> List[Dict]:
        """Get all chunks from the database."""
        try:
            with self.driver.session() as session:
                query = """
                MATCH (chunk:CodeChunk)
                RETURN chunk.id as id,
                       chunk.symbol_name as symbol_name,
                       chunk.file_path as file_path,
                       chunk.code as code,
                       chunk.start_line as start_line,
                       chunk.end_line as end_line,
                       chunk.symbol_type as symbol_type
                LIMIT $limit
                """
                
                results = session.run(query, limit=limit)
                return [dict(record) for record in results]
        except Exception as e:
            print(f"[!] Error getting all chunks: {e}")
            return []

    def get_statistics(self) -> Dict:
        """Get statistics about the graph."""
        try:
            with self.driver.session() as session:
                query = """
                MATCH (chunk:CodeChunk)
                MATCH (rel:CodeChunk)-[*]->(:CodeChunk)
                RETURN COUNT(DISTINCT chunk) as total_chunks,
                       COUNT(DISTINCT rel) as chunks_with_relations,
                       COUNT(*) as total_relations
                """
                
                result = session.run(query)
                record = result.single()
                
                return {
                    "total_chunks": record["total_chunks"],
                    "chunks_with_relations": record["chunks_with_relations"],
                    "total_relations": record["total_relations"],
                } if record else {}
        except Exception as e:
            print(f"[!] Error getting statistics: {e}")
            return {}
