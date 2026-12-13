"""Command-line interface.

    python -m urpaq_rag.cli "Что делаем на 6 уроке веб-разработки?"
    python -m urpaq_rag.cli            # interactive mode
"""
from __future__ import annotations

import argparse

from .rag import RAGPipeline, RAGResult


def print_result(r: RAGResult, show_sources: bool = True) -> None:
    if r.search_query != r.question:
        print(f"\n[search query] {r.search_query}")
    if show_sources:
        print("\n[retrieved chunks]")
        if not r.hits:
            print("  none above the similarity threshold")
        for i, h in enumerate(r.hits, start=1):
            m = h.metadata
            print(f"  [{i}] score={h.score:.3f}  {m.get('chunk_id'):32} {m.get('section_type'):14} p.{m.get('page')}")
    print(f"\n[answer]\n{r.answer}\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Urpaq Assistant — RAG over the Urpaq track guides")
    parser.add_argument("question", nargs="*", help="question (omit for interactive mode)")
    parser.add_argument("--top-k", type=int, default=None)
    parser.add_argument("--min-score", type=float, default=None)
    parser.add_argument("--no-expand", action="store_true", help="skip LLM query expansion")
    args = parser.parse_args()

    rag = RAGPipeline()
    expand = False if args.no_expand else None

    if args.question:
        print_result(rag.answer(" ".join(args.question), args.top_k, args.min_score, expand=expand))
        return

    print("Urpaq Assistant. Ask a question (empty line to exit).")
    while True:
        q = input("> ").strip()
        if not q:
            break
        print_result(rag.answer(q, args.top_k, args.min_score, expand=expand))


if __name__ == "__main__":
    main()
