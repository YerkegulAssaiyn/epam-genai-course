"""Tunes the lesson-graph parameters on the DEV split only, then saves the choice to
data/eval/tuned_params.json (read by system v4_graph_tuned) and appends the grid to REPORT.md.

Selection rule (fixed before looking at results): maximise CP@5 on dev, subject to
  Recall@5 >= baseline Recall@5 - 0.03   (guard from the kick-off)
  Acc@1    >= baseline Acc@1             (the primary metric must not get worse)
ties -> higher Acc@1, then higher MRR@10.

Run:  python -m urpaq_rag.tune
"""
from __future__ import annotations

import itertools
import json
import statistics
from dataclasses import replace
from datetime import datetime

from .benchmark import REPORT, CachingEmbedder, CachingLLM, git_commit, score_question
from .config import get_settings
from .rag import RAGPipeline
from .retrieval import SYSTEMS, TUNED_PARAMS, Retriever

GRID = {  # the flat aggregation (v3) is measured as a reference above
    "aggregation": ["rank"],
    "confident_ratio": [None, 3.0, 2.0, 1.5, 1.2],
    "lesson_slots": [(3, 2), (4, 1)],
    "confident_slots": [(5,), (4,)],
}


def evaluate(rag: RAGPipeline, cfg, questions: list[dict]) -> dict:
    retriever = Retriever(rag, cfg)
    rows = []
    for q in questions:
        queries = rag.build_queries(q["question"], True, crosslingual=cfg.crosslingual)
        hits5 = retriever.retrieve(q["question"], queries, top_k=5, min_score=0.0).hits
        hits10 = retriever.retrieve(q["question"], queries, top_k=10, min_score=0.0).hits
        expected = {(t, int(lesson)) for t, lesson in q["expected"]}
        rows.append(score_question(expected, hits5, hits10))
    return {m: statistics.mean(r[m] for r in rows) for m in ("acc1", "cp5", "r5", "mrr10")}


def main() -> None:
    settings = get_settings()
    rag = RAGPipeline(settings)
    model = getattr(rag.llm, "model", settings.llm_model)
    slug = "".join(ch if ch.isalnum() else "-" for ch in model)
    rag.llm = CachingLLM(rag.llm, settings.eval_dir / "cache" / f"rewrites_{slug}.json",
                         min_interval=0.0 if settings.llm_provider == "fake" else 2.5)
    rag.embedder = CachingEmbedder(rag.embedder)
    questions = [json.loads(x) for x in (settings.eval_dir / "benchmark.jsonl").read_text(encoding="utf-8").splitlines() if x]
    dev = [q for q in questions if q["split"] == "dev" and q["answerable"]]

    refs = {name: evaluate(rag, SYSTEMS[name], dev) for name in ("baseline", "v2_crosslingual", "v3_lesson_graph")}
    base = refs["baseline"]
    print(f"dev questions: {len(dev)}")
    for name, m in refs.items():
        print(f"  {name:18} Acc@1 {m['acc1']:.2f}  CP@5 {m['cp5']:.2f}  Recall@5 {m['r5']:.2f}  MRR@10 {m['mrr10']:.2f}")

    start = replace(SYSTEMS["v3_lesson_graph"], name="v4_graph_tuned")
    grid = []
    for values in itertools.product(*GRID.values()):
        params = dict(zip(GRID.keys(), values))
        m = evaluate(rag, replace(start, **params), dev)
        ok = m["r5"] >= base["r5"] - 0.03 - 1e-9 and m["acc1"] >= base["acc1"] - 1e-9
        grid.append((params, m, ok))
        print(f"  {str(params):75} Acc@1 {m['acc1']:.2f} CP@5 {m['cp5']:.2f} R@5 {m['r5']:.2f} "
              f"MRR {m['mrr10']:.2f} {'ok' if ok else '-'}", flush=True)
    candidates = [g for g in grid if g[2]] or grid
    best = max(candidates, key=lambda g: (round(g[1]["cp5"], 4), round(g[1]["acc1"], 4), g[1]["mrr10"]))
    params, metrics, _ = best

    TUNED_PARAMS.write_text(json.dumps({
        "chosen": datetime.now().strftime("%Y-%m-%d %H:%M"), "commit": git_commit(),
        "rule": "max CP@5 on dev s.t. Recall@5 >= baseline-0.03 and Acc@1 >= baseline",
        "params": {k: (list(v) if isinstance(v, tuple) else v) for k, v in params.items()},
        "dev": metrics, "dev_baseline": base,
    }, indent=1), encoding="utf-8")
    print(f"\nChosen: {params} -> {TUNED_PARAMS.name}")

    lines = [f"### Tuning on dev {datetime.now():%Y-%m-%d %H:%M} (`python -m urpaq_rag.tune`)", "",
             f"Commit `{git_commit()}` · {len(dev)} dev questions · rewrite ON · rule: max CP@5 subject to "
             "Recall@5 ≥ baseline − 0.03 and Acc@1 ≥ baseline.", "",
             "| Config | Acc@1 | CP@5 | Recall@5 | MRR@10 | passes guards |", "|---|---|---|---|---|---|"]
    for name, m in refs.items():
        lines.append(f"| {name} | {m['acc1']:.2f} | {m['cp5']:.2f} | {m['r5']:.2f} | {m['mrr10']:.2f} | reference |")
    for p, m, ok in grid:
        mark = " **← chosen**" if p == params else ""
        desc = (f"agg={p['aggregation']}, R={p['confident_ratio']}, slots={p['lesson_slots']}, "
                f"confident={p['confident_slots']}")
        lines.append(f"| {desc}{mark} | {m['acc1']:.2f} | {m['cp5']:.2f} | {m['r5']:.2f} | {m['mrr10']:.2f} | {'yes' if ok else 'no'} |")
    with REPORT.open("a", encoding="utf-8") as f:
        f.write("\n" + "\n".join(lines) + "\n")
    print(f"Appended the grid to {REPORT.name}")


if __name__ == "__main__":
    main()
