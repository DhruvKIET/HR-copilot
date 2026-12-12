from __future__ import annotations

import hashlib
import math
from functools import lru_cache

import numpy as np

from ..core.config import settings
from .text_utils import content_tokens


class Embedder:
    """Minimal embedding interface so providers stay swappable."""

    name: str = "base"
    dim: int = 1024

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        raise NotImplementedError

    def embed_query(self, text: str) -> np.ndarray:
        raise NotImplementedError

    def embed_one(self, text: str) -> np.ndarray:
        return self.embed_query(text)


class LocalHashEmbedder(Embedder):
    """Deterministic, dependency-light embedding for the offline demo.

    It is a *lexical* signed-hash embedding: word unigrams, word bigrams and
    character 4-grams are hashed into a fixed vector. It is not a semantic
    transformer; it is fast, reproducible and works with zero downloads.
    Real deployments should switch EMBEDDING_PROVIDER to sentence-transformers
    or a hosted provider.
    """

    def __init__(self, dim: int = 1024) -> None:
        self.dim = dim
        self.name = f"local-hash-v1-{dim}"

    def _vector(self, text: str) -> np.ndarray:
        features: dict[str, float] = {}

        def add(key: str, weight: float) -> None:
            features[key] = features.get(key, 0.0) + weight

        tokens = content_tokens(text)
        for token in tokens:
            add("u:" + token, 1.0)
        for a, b in zip(tokens, tokens[1:]):
            add(f"b:{a}_{b}", 0.6)
        for token in tokens:
            if len(token) >= 6:
                for i in range(len(token) - 3):
                    add("c:" + token[i : i + 4], 0.25)

        vec = np.zeros(self.dim, dtype=np.float32)
        for feature, weight in features.items():
            digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
            index = int.from_bytes(digest[:4], "little") % self.dim
            sign = 1.0 if digest[4] & 1 else -1.0
            vec[index] += sign * (1.0 + math.log(weight))

        norm = float(np.linalg.norm(vec))
        if norm > 0:
            vec /= norm
        return vec

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        return np.vstack([self._vector(t) for t in texts])

    def embed_query(self, text: str) -> np.ndarray:
        return self._vector(text)


class SentenceTransformerEmbedder(Embedder):
    def __init__(self, model_name: str) -> None:
        try:
            from sentence_transformers import SentenceTransformer  # type: ignore
        except ImportError as exc:  # pragma: no cover - optional dependency
            raise RuntimeError(
                "sentence-transformers is not installed. Run "
                "'pip install sentence-transformers' or set EMBEDDING_PROVIDER=local."
            ) from exc
        self._model = SentenceTransformer(model_name)
        self.name = model_name
        self.dim = int(self._model.get_sentence_embedding_dimension())

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        vectors = self._model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
        return np.asarray(vectors, dtype=np.float32)

    def embed_query(self, text: str) -> np.ndarray:
        return self.embed_documents([text])[0]


class OpenAIEmbedder(Embedder):
    def __init__(self, model: str, api_key: str, base_url: str) -> None:
        self.name = f"openai:{model}"
        self._model = model
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self.dim = 1536

    def _call(self, texts: list[str]) -> np.ndarray:
        import httpx

        response = httpx.post(
            f"{self._base_url}/embeddings",
            headers={"Authorization": f"Bearer {self._api_key}"},
            json={"model": self._model, "input": texts},
            timeout=30.0,
        )
        response.raise_for_status()
        data = response.json()["data"]
        vectors = np.asarray([item["embedding"] for item in data], dtype=np.float32)
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        self.dim = vectors.shape[1]
        return vectors / norms

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        return self._call(texts)

    def embed_query(self, text: str) -> np.ndarray:
        return self._call([text])[0]


_warnings: list[str] = []


@lru_cache
def get_embedder() -> Embedder:
    provider = settings.embedding_provider.strip().lower()
    if provider == "local":
        return LocalHashEmbedder(settings.embedding_dim)
    if provider == "sentence-transformers":
        try:
            return SentenceTransformerEmbedder(settings.sentence_transformer_model)
        except Exception as exc:  # noqa: BLE001 - degrade honestly, keep demo usable
            _warnings.append(str(exc))
            return LocalHashEmbedder(settings.embedding_dim)
    if provider == "openai":
        if not settings.openai_api_key:
            _warnings.append(
                "EMBEDDING_PROVIDER=openai but OPENAI_API_KEY is missing; using local hashing embedder."
            )
            return LocalHashEmbedder(settings.embedding_dim)
        return OpenAIEmbedder(
            settings.openai_embedding_model, settings.openai_api_key, settings.openai_base_url
        )
    _warnings.append(f"Unknown EMBEDDING_PROVIDER '{provider}'; using local hashing embedder.")
    return LocalHashEmbedder(settings.embedding_dim)


def embedder_warnings() -> list[str]:
    return list(_warnings)


def normalize(vector: np.ndarray) -> np.ndarray:
    norm = float(np.linalg.norm(vector))
    if norm == 0:
        return vector
    return vector / norm
