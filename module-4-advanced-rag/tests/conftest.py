"""Shared test fixtures. Everything runs offline: no internet, no API keys, no model downloads.

The test pipeline uses the REAL chunks of the Urpaq guides (data/processed/chunks.jsonl), a hashing
embedder instead of the neural model and a fake LLM, in a temporary embedded Qdrant.
Your real .env, vector database and results are never touched.
"""
from __future__ import annotations

import json
from dataclasses import replace

import pytest

from urpaq_rag.chunking import Chunk
from urpaq_rag.config import PROJECT_ROOT, get_settings
from urpaq_rag.embeddings_client import HashingEmbeddings
from urpaq_rag.llm_client import FakeLLM
from urpaq_rag.rag import RAGPipeline
from urpaq_rag.vector_store import QdrantStore

CHUNKS = PROJECT_ROOT / "data" / "processed" / "chunks.jsonl"


@pytest.fixture(scope="session")
def chunks() -> list[dict]:
    return [json.loads(line) for line in CHUNKS.read_text(encoding="utf-8").splitlines() if line]


@pytest.fixture(scope="session")
def pipeline(tmp_path_factory, chunks) -> RAGPipeline:
    settings = replace(
        get_settings(),
        qdrant_path=str(tmp_path_factory.mktemp("qdrant")),
        qdrant_url="",
        collection="test_urpaq",
        embedding_provider="hash",
        llm_provider="fake",
        llm_api_key="",
        min_score=0.0,
        retrieval_mode="v4_graph_tuned",
    )
    embedder = HashingEmbeddings(settings.embedding_dim)
    store = QdrantStore(settings)
    store.recreate(dim=settings.embedding_dim)
    docs = [Chunk(c["id"], c["text"], c["metadata"]) for c in chunks]
    store.upsert(docs, embedder.embed_documents([d.text for d in docs]))
    return RAGPipeline(settings, embedder=embedder, store=store, llm=FakeLLM())
