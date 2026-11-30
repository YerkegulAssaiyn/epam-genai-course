"""Qdrant vector database: stores chunk text + metadata + embedding vector,
and finds the chunks closest to a question vector (cosine similarity)."""
from __future__ import annotations

import uuid
from dataclasses import dataclass

from qdrant_client import QdrantClient, models

from .chunking import Chunk
from .config import Settings


@dataclass
class SearchHit:
    score: float  # cosine similarity: 1.0 = same meaning, lower = less similar
    text: str
    metadata: dict


class QdrantStore:
    def __init__(self, settings: Settings):
        if settings.qdrant_path:
            # Embedded mode: Qdrant runs inside Python and saves to a folder (no Docker).
            self.client = QdrantClient(path=settings.qdrant_path)
        else:
            self.client = QdrantClient(url=settings.qdrant_url)
        self.is_local = bool(settings.qdrant_path)
        self.collection = settings.collection

    def recreate(self, dim: int) -> None:
        if self.client.collection_exists(self.collection):
            self.client.delete_collection(self.collection)
        self.client.create_collection(
            collection_name=self.collection,
            vectors_config=models.VectorParams(size=dim, distance=models.Distance.COSINE),
        )
        # Payload indexes speed up filtering on the server (not used in local mode).
        if not self.is_local:
            for field_name in ("lang", "track", "section_type"):
                self.client.create_payload_index(
                    self.collection, field_name=field_name,
                    field_schema=models.PayloadSchemaType.KEYWORD,
                )
            self.client.create_payload_index(
                self.collection, field_name="lesson", field_schema=models.PayloadSchemaType.INTEGER,
            )

    def upsert(self, chunks: list[Chunk], vectors: list[list[float]], batch_size: int = 128) -> None:
        points = [
            models.PointStruct(
                id=str(uuid.uuid5(uuid.NAMESPACE_URL, chunk.id)),  # stable id -> re-ingest overwrites
                vector=vector,
                payload={"chunk_id": chunk.id, "text": chunk.text, **chunk.metadata},
            )
            for chunk, vector in zip(chunks, vectors, strict=True)
        ]
        for i in range(0, len(points), batch_size):
            self.client.upsert(self.collection, points=points[i:i + batch_size], wait=True)

    def search(self, vector: list[float], top_k: int = 5, min_score: float | None = None,
               langs: list[str] | None = None, tracks: list[str] | None = None,
               lessons: list[int] | None = None,
               section_types: list[str] | None = None) -> list[SearchHit]:
        conditions = []
        if langs:
            conditions.append(models.FieldCondition(key="lang", match=models.MatchAny(any=list(langs))))
        if tracks:
            conditions.append(models.FieldCondition(key="track", match=models.MatchAny(any=list(tracks))))
        if lessons:
            conditions.append(models.FieldCondition(key="lesson", match=models.MatchAny(any=list(lessons))))
        if section_types:
            conditions.append(models.FieldCondition(key="section_type",
                                                    match=models.MatchAny(any=list(section_types))))
        result = self.client.query_points(
            collection_name=self.collection,
            query=vector,
            limit=top_k,
            query_filter=models.Filter(must=conditions) if conditions else None,
            score_threshold=min_score,
            with_payload=True,
        )
        hits = []
        for p in result.points:
            payload = dict(p.payload or {})
            text = payload.pop("text", "")
            hits.append(SearchHit(score=float(p.score), text=text, metadata=payload))
        return hits

    def get_by_chunk_ids(self, chunk_ids: list[str]) -> list[SearchHit]:
        """Fetch chunks directly by id (score 1.0 marks them as picked by metadata, not similarity)."""
        ids = [str(uuid.uuid5(uuid.NAMESPACE_URL, cid)) for cid in chunk_ids]
        hits = []
        for p in self.client.retrieve(self.collection, ids=ids, with_payload=True):
            payload = dict(p.payload or {})
            text = payload.pop("text", "")
            hits.append(SearchHit(score=1.0, text=text, metadata=payload))
        order = {cid: i for i, cid in enumerate(chunk_ids)}
        return sorted(hits, key=lambda h: order.get(h.metadata.get("chunk_id"), 99))

    def count(self) -> int:
        if not self.client.collection_exists(self.collection):
            return 0
        return self.client.count(self.collection, exact=True).count
