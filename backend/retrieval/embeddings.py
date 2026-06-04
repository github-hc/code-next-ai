import requests
from typing import List

class OllamaEmbedder:
    """
    Generates embeddings using a local Ollama instance.
    """
    
    def __init__(self, model_name: str = "nomic-embed-text", host: str = "http://127.0.0.1:11434"):
        """
        Initialize the Ollama API client for embeddings.
        
        Args:
            model_name: The embedding model to use (default: nomic-embed-text)
            host: The Ollama server URL
        """
        self.model_name = model_name
        self.api_url = f"{host}/api/embed"

    def embed_text(self, text: str) -> List[float]:
        """
        Generates an embedding vector for a given string of text.
        
        Args:
            text: The text to embed.
            
        Returns:
            A list of floats representing the embedding vector.
        """
        payload = {
            "model": self.model_name,
            "input": text
        }
        
        try:
            response = requests.post(self.api_url, json=payload, timeout=30)
            response.raise_for_status()
            data = response.json()
            embeddings = data.get("embeddings", [])
            return embeddings[0] if embeddings else []
        except requests.exceptions.RequestException as e:
            print(f"Error generating embedding for text: {e}")
            return []

    def embed_batch(self, texts: List[str]) -> List[List[float]]:
        """
        Generates embeddings for a batch of texts in a single request.
        """
        if not texts:
            return []
        payload = {
            "model": self.model_name,
            "input": texts
        }
        try:
            response = requests.post(self.api_url, json=payload, timeout=60)
            response.raise_for_status()
            data = response.json()
            return data.get("embeddings", [])
        except requests.exceptions.RequestException as e:
            print(f"Error generating batch embeddings: {e}")
            # Fallback to sequential to prevent failing the entire index run
            return [self.embed_text(t) for t in texts]
