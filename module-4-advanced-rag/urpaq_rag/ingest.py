"""Fill the vector database: track PDFs -> chunks -> embeddings -> Qdrant.

Run:  python -m urpaq_rag.ingest
"""
from __future__ import annotations

import json
import time
from collections import Counter

from .chunking import build_chunks
from .config import get_settings
from .embeddings_client import create_embeddings_client
from .vector_store import QdrantStore


def main() -> None:
    settings = get_settings()
    t0 = time.time()

    chunks = build_chunks(settings.raw_data_dir, settings.chunk_size, settings.chunk_overlap)
    lessons = {(c.metadata["track"], c.metadata["lang"], c.metadata["lesson"]) for c in chunks
               if c.metadata["lesson"]}
    print(f"Parsed {len({c.metadata['source_file'] for c in chunks})} PDFs, {len(lessons)} lessons "
          f"-> {len(chunks)} chunks")
    print("  by track:   ", dict(Counter(f"{c.metadata['track']}/{c.metadata['lang']}" for c in chunks)))
    print("  by section: ", dict(Counter(c.metadata["section_type"] for c in chunks)))
    lengths = sorted(len(c.text) for c in chunks)
    print(f"  chunk length (chars): min {lengths[0]}, median {lengths[len(lengths) // 2]}, max {lengths[-1]}")

    # Save the processed chunks so they can be inspected and reviewed.
    settings.processed_data_dir.mkdir(parents=True, exist_ok=True)
    out_path = settings.processed_data_dir / "chunks.jsonl"
    with out_path.open("w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps({"id": c.id, "text": c.text, "metadata": c.metadata}, ensure_ascii=False) + "\n")
    print(f"Saved chunks to data/processed/{out_path.name}")

    print(f"Embedding with {settings.embedding_provider}:{settings.embedding_model} ...")
    embedder = create_embeddings_client(settings)
    vectors = embedder.embed_documents([c.text for c in chunks])
    print(f"  vector size: {len(vectors[0])}")

    store = QdrantStore(settings)
    store.recreate(dim=len(vectors[0]))
    store.upsert(chunks, vectors)
    print(f"Uploaded {store.count()} points to Qdrant collection '{settings.collection}' "
          f"in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
