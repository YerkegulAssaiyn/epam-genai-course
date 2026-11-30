"""Retrieval evaluation on the 25 test questions (baseline for Module 4).

Metrics:
- hit@k: share of answerable questions where at least one of the top-k chunks comes from the
         expected track and lesson (lesson 0 = track overview; RU and KK versions both count)
- MRR:   mean reciprocal rank of the first such chunk
- top-1 similarity for answerable vs unanswerable questions -> helps choose MIN_SCORE

Run:  python -m urpaq_rag.evaluate            (retrieval only, no LLM calls, fast)
      python -m urpaq_rag.evaluate --expand   (with LLM query expansion)
"""
from __future__ import annotations

import argparse
import json
import statistics
from datetime import datetime

from .config import get_settings
from .rag import RAGPipeline


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--expand", action="store_true")
    parser.add_argument("--baseline", action="store_true",
                        help="plain vector search only (no metadata filters), as in the first version")
    args = parser.parse_args()

    settings = get_settings()
    rag = RAGPipeline(settings)
    questions = [json.loads(line) for line in
                 (settings.eval_dir / "questions.jsonl").read_text(encoding="utf-8").splitlines() if line]

    rows, ranks, top1_ok, top1_out = [], [], [], []
    for q in questions:
        query = rag.expand_query(q["question"]) if args.expand else q["question"]
        if args.baseline:
            hits = rag.retrieve(query, top_k=args.top_k, min_score=0.0)  # no threshold: see raw scores
        else:
            hits = rag.smart_retrieve(q["question"], query, top_k=args.top_k, min_score=0.0)
        found = [(h.metadata.get("track"), h.metadata.get("lesson")) for h in hits]
        # similarity of the best plain vector match (metadata-picked chunks have a fake score 1.0)
        plain = hits if args.baseline else rag.retrieve(query, top_k=1, min_score=0.0)
        top1 = max((h.score for h in plain), default=0.0)
        if q["answerable"]:
            target = (q["expected_track"], q["expected_lesson"])
            rank = next((i for i, f in enumerate(found, start=1) if f == target), None)
            ranks.append(rank)
            top1_ok.append(top1)
        else:
            rank = None
            top1_out.append(top1)
        rows.append({**q, "rank": rank, "top1_score": round(top1, 4),
                     "retrieved": [h.metadata.get("chunk_id") for h in hits]})

    answerable = [r for r in ranks]
    hit_at_k = sum(r is not None for r in answerable) / len(answerable)
    hit_at_1 = sum(r == 1 for r in answerable) / len(answerable)
    mrr = statistics.mean(1 / r if r else 0 for r in answerable)

    print(f"\n{'id':4} {'lang':4} {'rank':>4} {'top1':>6}  question")
    for r in rows:
        rank = "-" if r["rank"] is None else r["rank"]
        mark = "" if r["answerable"] else "  (out of scope)"
        print(f"{r['id']:4} {r['lang']:4} {rank:>4} {r['top1_score']:>6.3f}  {r['question'][:60]}{mark}")

    print(f"\nAnswerable questions: {len(answerable)} | hit@1 = {hit_at_1:.2f} | "
          f"hit@{args.top_k} = {hit_at_k:.2f} | MRR = {mrr:.2f}")
    if top1_ok and top1_out:
        print(f"Top-1 similarity: answerable min {min(top1_ok):.3f} / mean {statistics.mean(top1_ok):.3f};"
              f" out-of-scope max {max(top1_out):.3f} / mean {statistics.mean(top1_out):.3f}")
        print("A good MIN_SCORE sits between the out-of-scope max and the answerable min "
              "(if they overlap, the threshold alone cannot separate them).")

    out_dir = settings.eval_dir / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"retrieval_{datetime.now():%Y%m%d_%H%M%S}.json"
    out.write_text(json.dumps({
        "settings": {"embedding_model": settings.embedding_model, "top_k": args.top_k,
                     "expand": args.expand, "baseline": args.baseline, "chunk_size": settings.chunk_size},
        "metrics": {"hit@1": hit_at_1, f"hit@{args.top_k}": hit_at_k, "mrr": mrr},
        "rows": rows,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved {out}")


if __name__ == "__main__":
    main()
