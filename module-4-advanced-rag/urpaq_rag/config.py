"""Settings for Urpaq Assistant (Module 4), read from environment variables (.env file)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values, load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")
# Values written in .env win over environment variables (e.g. a Codespaces secret),
# but empty lines in .env (like "LLM_API_KEY=") do not erase them.
for _key, _value in dotenv_values(PROJECT_ROOT / ".env").items():
    if _value:
        os.environ[_key] = _value


def _env(name: str, default: str | None = None) -> str | None:
    value = os.getenv(name)
    return value if value not in (None, "") else default


def _resolve(path: str | None) -> str | None:
    """Relative paths in .env (./qdrant_local) are relative to this project folder, not to the
    folder the command is started from."""
    if not path:
        return None
    p = Path(path)
    return str(p if p.is_absolute() else (PROJECT_ROOT / p).resolve())


@dataclass(frozen=True)
class Settings:
    # Vector database (Qdrant)
    qdrant_url: str
    qdrant_path: str | None  # set to use Qdrant's embedded local mode instead of the Docker server
    collection: str

    # Embeddings
    embedding_provider: str  # "local" | "openai" | "hash" (hash = offline tests only)
    embedding_model: str
    embedding_dim: int
    embedding_base_url: str | None
    embedding_api_key: str | None

    # LLM (any OpenAI-compatible API: Gemini, CodeMie proxy, Ollama...)
    llm_provider: str  # "openai" | "fake" (fake = offline tests only)
    llm_base_url: str | None
    llm_api_key: str | None
    llm_model: str
    llm_temperature: float
    llm_timeout: float
    llm_reasoning_effort: str | None  # e.g. "low" for Gemini: less thinking -> faster answers
    llm_fallback_models: list[str]  # tried in order if the main model is overloaded (HTTP 5xx / timeout)

    # Retrieval
    chunk_size: int
    chunk_overlap: int
    top_k: int
    min_score: float
    query_expansion: bool
    retrieval_mode: str  # baseline | v1_hybrid | v2_crosslingual | v3_lesson_graph | v4_rerank
    rerank_model: str    # cross-encoder for v4_rerank

    # Paths
    raw_data_dir: Path
    processed_data_dir: Path
    eval_dir: Path


def get_settings() -> Settings:
    return Settings(
        qdrant_url=_env("QDRANT_URL", "http://localhost:6333"),
        qdrant_path=_resolve(_env("QDRANT_PATH")),
        collection=_env("QDRANT_COLLECTION", "urpaq_tracks_m4"),
        embedding_provider=_env("EMBEDDING_PROVIDER", "local"),
        embedding_model=_env("EMBEDDING_MODEL", "intfloat/multilingual-e5-small"),
        embedding_dim=int(_env("EMBEDDING_DIM", "384")),
        embedding_base_url=_env("EMBEDDING_BASE_URL"),
        embedding_api_key=_env("EMBEDDING_API_KEY"),
        llm_provider=_env("LLM_PROVIDER", "openai"),
        llm_base_url=_env("LLM_BASE_URL"),
        llm_api_key=_env("LLM_API_KEY"),
        llm_model=_env("LLM_MODEL", "openai/gpt-oss-120b"),
        llm_temperature=float(_env("LLM_TEMPERATURE", "0.2")),
        llm_timeout=float(_env("LLM_TIMEOUT", "120")),
        llm_reasoning_effort=_env("LLM_REASONING_EFFORT"),
        llm_fallback_models=[m.strip() for m in (_env("LLM_FALLBACK_MODELS", "") or "").split(",") if m.strip()],
        chunk_size=int(_env("CHUNK_SIZE", "900")),
        chunk_overlap=int(_env("CHUNK_OVERLAP", "150")),
        top_k=int(_env("TOP_K", "5")),
        min_score=float(_env("MIN_SCORE", "0.81")),
        query_expansion=_env("QUERY_EXPANSION", "true").lower() == "true",
        retrieval_mode=_env("RETRIEVAL_MODE", "v3_lesson_graph"),
        rerank_model=_env("RERANK_MODEL", "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"),
        raw_data_dir=PROJECT_ROOT / "data" / "raw",
        processed_data_dir=PROJECT_ROOT / "data" / "processed",
        eval_dir=PROJECT_ROOT / "data" / "eval",
    )
