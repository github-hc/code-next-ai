from dataclasses import dataclass, field, asdict
from typing import Optional, List

@dataclass
class CodeChunk:
    """
    Represents a semantic chunk of code extracted from a source file.
    """
    chunk_id: str
    file_path: str
    symbol_name: str
    chunk_type: str  # e.g., "function", "class", "method"
    start_line: int
    end_line: int
    code: str
    docstring: Optional[str] = None
    imports: List[str] = field(default_factory=list)        # file-level import statements
    function_calls: List[str] = field(default_factory=list) # calls made inside this symbol
    embedding: Optional[List[float]] = None

    def to_metadata(self) -> dict:
        """
        Returns a dictionary suitable for metadata payloads (Weaviate / ChromaDB).
        Values must be strings, ints, or floats.
        """
        return {
            "chunk_id":       self.chunk_id,
            "file_path":      self.file_path,
            "symbol_name":    self.symbol_name,
            "chunk_type":     self.chunk_type,
            "start_line":     self.start_line,
            "end_line":       self.end_line,
            "docstring":      self.docstring or "",
            "imports":        "\n".join(self.imports),
            "function_calls": "\n".join(self.function_calls),
        }

    def to_dict(self) -> dict:
        """Serializes the chunk into a dictionary."""
        return asdict(self)
