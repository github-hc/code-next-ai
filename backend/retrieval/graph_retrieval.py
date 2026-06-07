"""
Graph retrieval module for code analysis.
Extracts relationships between code chunks and performs graph-based search.
"""

import re
from typing import List, Dict, Tuple, Set
from pathlib import Path
from backend.retrieval.graph_store import Neo4jGraphStore


class CodeRelationshipExtractor:
    """
    Extracts relationships between code chunks.
    Identifies calls, imports, references, and other connections.
    """

    def __init__(self):
        self.import_pattern = re.compile(r'^\s*(from|import)\s+[\w.]+', re.MULTILINE)
        self.function_call_pattern = re.compile(r'\b(\w+)\s*\(')
        self.class_usage_pattern = re.compile(r'(?:^|\s)(\w+)\s*\(')

    def extract_imports(self, code: str) -> List[str]:
        """Extract import statements from code."""
        imports = []
        for line in code.split('\n'):
            if line.strip().startswith('import ') or line.strip().startswith('from '):
                imports.append(line.strip())
        return imports

    def extract_function_calls(self, code: str) -> List[str]:
        """Extract function calls from code."""
        calls = []
        for match in self.function_call_pattern.finditer(code):
            calls.append(match.group(1))
        return list(set(calls))  # Remove duplicates

    def extract_class_references(self, code: str) -> List[str]:
        """Extract class instantiations from code."""
        references = []
        for match in self.class_usage_pattern.finditer(code):
            references.append(match.group(1))
        return list(set(references))

    def get_relationships(self, chunk: Dict) -> Dict[str, List[str]]:
        """
        Extract all relationships from a chunk.
        
        Returns:
            Dict with relationship types as keys and lists of referenced symbols as values
        """
        code = chunk.get('code', '')
        symbol_name = chunk.get('symbol_name', '')
        symbol_type = chunk.get('symbol_type', '')
        
        return {
            'imports': self.extract_imports(code),
            'calls': self.extract_function_calls(code),
            'references': self.extract_class_references(code),
            'symbol_type': symbol_type,
            'symbol_name': symbol_name,
        }


class GraphRetriever:
    """
    Retrieves information from the Neo4j graph for answering queries.
    """

    def __init__(self, graph_store: Neo4jGraphStore):
        self.graph_store = graph_store
        self.extractor = CodeRelationshipExtractor()

    def search_by_keywords(self, keywords: List[str], limit: int = 10) -> List[Dict]:
        """
        Search for chunks containing keywords.
        
        Args:
            keywords: List of keywords to search for
            limit: Maximum number of results
            
        Returns:
            List of matching chunks
        """
        results = self.graph_store.simple_graph_search(keywords, limit=limit)
        return results

    def search_with_context(self, keywords: List[str], hop_depth: int = 2, limit: int = 10) -> List[Dict]:
        """
        Search with graph context (related chunks).
        
        Args:
            keywords: Keywords to search for
            hop_depth: Number of hops in the graph to traverse
            limit: Maximum results
            
        Returns:
            List of chunks with their contextual relationships
        """
        primary_results = self.graph_store.simple_graph_search(keywords, limit=limit * 2)
        
        results_with_context = []
        for result in primary_results[:limit]:
            context = self.graph_store.get_chunk_context(result['id'], hop_depth=hop_depth)
            if context:
                results_with_context.append(context)
        
        return results_with_context

    def get_related_chunks(self, chunk_id: str, depth: int = 2) -> List[Dict]:
        """
        Get chunks related to a given chunk.
        
        Args:
            chunk_id: ID of the chunk
            depth: Graph traversal depth
            
        Returns:
            List of related chunks
        """
        context = self.graph_store.get_chunk_context(chunk_id, hop_depth=depth)
        if context:
            return context.get('context', [])
        return []

    def format_search_results(self, results: List[Dict]) -> str:
        """
        Format search results for presentation to the LLM.
        
        Args:
            results: List of search results
            
        Returns:
            Formatted string representation
        """
        if not results:
            return "No relevant code chunks found in the graph."
        
        formatted = "Graph Search Results:\n"
        formatted += "=" * 50 + "\n"
        
        for i, result in enumerate(results, 1):
            formatted += f"\n[{i}] {result.get('symbol_name', 'Unknown')}\n"
            formatted += f"    File: {result.get('file_path', 'Unknown')}\n"
            formatted += f"    Type: {result.get('symbol_type', 'Unknown')}\n"
            formatted += f"    Lines: {result.get('start_line', '?')}-{result.get('end_line', '?')}\n"
            
            if 'related_symbols' in result and result['related_symbols']:
                formatted += f"    Related: {', '.join(result['related_symbols'][:5])}\n"
            
            # Add code snippet
            code = result.get('code', '')
            if len(code) > 200:
                code = code[:200] + "..."
            formatted += f"    Code: {code}\n"
        
        return formatted


class GraphIndexBuilder:
    """
    Builds a graph index from code chunks.
    """

    def __init__(self, graph_store: Neo4jGraphStore):
        self.graph_store = graph_store
        self.extractor = CodeRelationshipExtractor()

    def build_index(self, chunks: List[Dict]) -> int:
        """
        Build a graph index from chunks.
        
        Args:
            chunks: List of code chunks
            
        Returns:
            Number of chunks indexed
        """
        # Clear existing graph
        self.graph_store.clear_database()
        
        # Create chunk nodes
        chunk_id_map = {}  # Map from symbol name to chunk ID for relationship creation
        
        for i, chunk in enumerate(chunks):
            chunk_id = chunk.get('id', f"chunk-{i}")
            symbol_name = chunk.get('symbol_name', f'symbol-{i}')
            
            chunk_id_map[symbol_name] = chunk_id
            
            # Create node in graph
            self.graph_store.create_chunk_node(
                chunk_id=chunk_id,
                symbol_name=symbol_name,
                file_path=chunk.get('file_path', ''),
                code=chunk.get('code', ''),
                start_line=chunk.get('start_line', 0),
                end_line=chunk.get('end_line', 0),
                symbol_type=chunk.get('symbol_type', 'unknown'),
                embedding_vector=chunk.get('embedding', None),
            )
            
            if (i + 1) % 50 == 0:
                print(f"  Indexed {i + 1}/{len(chunks)} chunks")
        
        # Extract and create relationships
        print(f"[*] Extracting relationships from {len(chunks)} chunks...")
        relationships_created = 0
        
        for i, chunk in enumerate(chunks):
            chunk_id = chunk.get('id', f"chunk-{i}")
            symbol_name = chunk.get('symbol_name', f'symbol-{i}')
            
            # Extract relationships
            rels = self.extractor.get_relationships(chunk)
            
            # Create CALLS relationships
            for called_symbol in rels.get('calls', []):
                if called_symbol in chunk_id_map:
                    if self.graph_store.create_relationship(
                        chunk_id, chunk_id_map[called_symbol], "CALLS"
                    ):
                        relationships_created += 1
            
            # Create REFERENCES relationships
            for ref_symbol in rels.get('references', []):
                if ref_symbol in chunk_id_map:
                    if self.graph_store.create_relationship(
                        chunk_id, chunk_id_map[ref_symbol], "REFERENCES"
                    ):
                        relationships_created += 1
            
            # Create IMPORTS relationships
            for import_stmt in rels.get('imports', []):
                # Try to extract module/symbol name from import
                parts = import_stmt.replace('from ', '').replace('import ', '').split()
                for part in parts:
                    if part in chunk_id_map:
                        if self.graph_store.create_relationship(
                            chunk_id, chunk_id_map[part], "IMPORTS"
                        ):
                            relationships_created += 1
            
            if (i + 1) % 50 == 0:
                print(f"  Processed {i + 1}/{len(chunks)} chunks ({relationships_created} relationships)")
        
        print(f"[✓] Graph index built: {len(chunks)} chunks, {relationships_created} relationships")
        return len(chunks)
