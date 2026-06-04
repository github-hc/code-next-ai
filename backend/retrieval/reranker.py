from typing import List, Dict, Any
from sentence_transformers import CrossEncoder

class CrossEncoderReranker:
    """
    Reranks search results using a Cross-Encoder model.
    """
    def __init__(self, model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"):
        self.model_name = model_name
        self._model = None

    @property
    def model(self) -> CrossEncoder:
        if self._model is None:
            self._model = CrossEncoder(self.model_name, max_length=512)
        return self._model

    def rerank(self, query: str, results: List[Dict[str, Any]], top_k: int = 10) -> List[Dict[str, Any]]:
        """
        Reranks a list of candidate results against a query.
        """
        if not results:
            return []
            
        pairs = []
        for r in results:
            code = r.get("code", "")
            symbol_name = r.get("symbol_name", "")
            file_path = r.get("file_path", "")
            doc_text = f"File: {file_path}\nSymbol: {symbol_name}\nCode:\n{code}"
            pairs.append((query, doc_text))
            
        scores = self.model.predict(pairs)
        
        # Attach scores to the results
        for r, score in zip(results, scores):
            r["score"] = float(score)
            
        # Sort results by score in descending order
        reranked_results = sorted(results, key=lambda x: x["score"], reverse=True)
        return reranked_results[:top_k]
