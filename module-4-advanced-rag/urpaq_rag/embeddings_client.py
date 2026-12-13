"""Embeddings client: turns text into vectors.

Default: intfloat/multilingual-e5-small (384 dimensions), run locally with
sentence-transformers. It is free, needs no API key, and understands
Russian, English and Kazakh, so a question in one language can find
a lesson written in another.
"""
from __future__ import annotations

import hashlib
import math
import re
from typing import Protocol

from .config import Settings


class EmbeddingsClient(Protocol):
    dim: int

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class LocalSentenceTransformerEmbeddings:
    """Local model via sentence-transformers. Downloads the model once (~470 MB)."""

    def __init__(self, model_name: str, batch_size: int = 32):
        from sentence_transformers import SentenceTransformer  # heavy import, load lazily

        self.model_name = model_name
        self.model = SentenceTransformer(model_name)
        get_dim = getattr(self.model, "get_embedding_dimension", None) or self.model.get_sentence_embedding_dimension
        self.dim = get_dim()
        self.batch_size = batch_size
        # E5 models were trained with these prefixes; using them improves search quality.
        self._is_e5 = "e5" in model_name.lower()

    def _encode(self, texts: list[str]) -> list[list[float]]:
        vectors = self.model.encode(
            texts,
            batch_size=self.batch_size,
            normalize_embeddings=True,  # unit length -> cosine similarity == dot product
            show_progress_bar=len(texts) > 64,
        )
        return [v.tolist() for v in vectors]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        prefix = "passage: " if self._is_e5 else ""
        return self._encode([prefix + t for t in texts])

    def embed_query(self, text: str) -> list[float]:
        prefix = "query: " if self._is_e5 else ""
        return self._encode([prefix + text])[0]


class OpenAICompatibleEmbeddings:
    """Any OpenAI-compatible /embeddings endpoint (e.g. text-embedding-3-small)."""

    def __init__(self, model: str, dim: int, base_url: str | None, api_key: str | None,
                 batch_size: int = 64):
        from openai import OpenAI

        self.client = OpenAI(base_url=base_url, api_key=api_key)
        self.model = model
        self.dim = dim
        self.batch_size = batch_size

    def _embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), self.batch_size):
            batch = texts[i:i + self.batch_size]
            resp = self.client.embeddings.create(model=self.model, input=batch)
            out.extend(item.embedding for item in resp.data)
        return out

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._embed(texts)

    def embed_query(self, text: str) -> list[float]:
        return self._embed([text])[0]


class HashingEmbeddings:
    """Offline stand-in for automated tests only. NOT semantic: it hashes word
    and character n-grams into a fixed-size vector, so it matches shared words,
    not meaning. Never use it for the real demo."""

    def __init__(self, dim: int = 384):
        self.dim = dim

    def _vector(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        words = re.findall(r"\w+", text.lower())
        features = words + [w[i:i + 3] for w in words for i in range(max(1, len(w) - 2))]
        for feat in features:
            h = int(hashlib.md5(feat.encode("utf-8")).hexdigest(), 16)
            vec[h % self.dim] += 1.0 if (h >> 8) % 2 else -1.0
        norm = math.sqrt(sum(x * x for x in vec)) or 1.0
        return [x / norm for x in vec]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)


def create_embeddings_client(settings: Settings) -> EmbeddingsClient:
    provider = settings.embedding_provider.lower()
    if provider == "local":
        return LocalSentenceTransformerEmbeddings(settings.embedding_model)
    if provider == "openai":
        return OpenAICompatibleEmbeddings(
            settings.embedding_model, settings.embedding_dim,
            settings.embedding_base_url, settings.embedding_api_key,
        )
    if provider == "hash":
        return HashingEmbeddings(settings.embedding_dim)
    raise ValueError(f"Unknown EMBEDDING_PROVIDER: {settings.embedding_provider}")
