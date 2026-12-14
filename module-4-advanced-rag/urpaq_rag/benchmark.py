"""Automated retrieval benchmark for Module 4. Measures every retrieval system on the frozen test set
(data/eval/benchmark.jsonl) under several operating conditions and APPENDS the results to REPORT.md.

Metrics (lesson level: a chunk is relevant if it comes from an expected (track, lesson);
the RU and KK versions of a lesson both count):
  Acc@1     - the first chunk is from the right lesson (this is source [1] the answer cites)
  CP@5      - context precision: share of the 5 chunks sent to the LLM that are from the right lesson
  Recall@5  - at least one of the 5 chunks is from the right lesson (guard metric: must not drop)
  MRR@10    - 1 / rank of the first right chunk in the top 10
  Recall@10, ms/query, out-of-scope refusals (guard metrics)

Conditions: split (dev / test), question type (direct, paraphrase, typo, kk, kk_plain, en,
lesson_ref), language, LLM rewrite on / off.
Statistics: paired bootstrap (2000 resamples of questions) -> 95% confidence interval of the
relative change of each system vs the baseline.

LLM rewrites are cached in data/eval/cache/rewrites_<model>.json, so all systems see exactly the same
rewrites and repeated runs are deterministic and free.

Run:   python -m urpaq_rag.benchmark                       # all systems, rewrite on and off
       python -m urpaq_rag.benchmark --systems baseline,v3_lesson_graph --label "Iteration 3"
       python -m urpaq_rag.benchmark --expand off          # no LLM calls at all
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import statistics
import subprocess
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from .config import PROJECT_ROOT, get_settings
from .rag import RAGPipeline
from .retrieval import SYSTEMS, lesson_key

REPORT = PROJECT_ROOT / "REPORT.md"
TYPES = ["direct", "paraphrase", "typo", "kk", "kk_plain", "en", "lesson_ref"]
MAIN = ("acc1", "cp5", "r5", "mrr10", "r10")
LABELS = {"acc1": "Acc@1", "cp5": "CP@5", "r5": "Recall@5", "mrr10": "MRR@10", "r10": "Recall@10"}


# ---- helpers: cached LLM, cached embeddings --------------------------------------------
class CachingLLM:
    """Wraps the LLM client: same (system, prompt) -> same answer from a JSON cache.
    New calls are throttled for the Groq free tier (30 requests and 8K tokens per minute)."""

    def __init__(self, llm, path: Path, min_interval: float = 2.5):
        self.llm, self.path, self.min_interval = llm, path, min_interval
        self.cache = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        self.live_calls, self._last = 0, 0.0

    def ask(self, prompt: str, system: str | None = None) -> str:
        key = hashlib.sha1(f"{system}\n---\n{prompt}".encode("utf-8")).hexdigest()
        if key not in self.cache:
            self.cache[key] = {"prompt": prompt, "answer": self._live(prompt, system)}
            self.live_calls += 1
            if self.live_calls % 10 == 0:
                self.save()
        return self.cache[key]["answer"]

    def _live(self, prompt: str, system: str | None) -> str:
        for attempt in range(1, 8):
            wait = self.min_interval - (time.time() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.time()
            try:
                return self.llm.ask(prompt, system=system)
            except Exception as e:  # rate limit / overload: wait and retry
                if attempt == 7 or type(e).__name__ in ("AuthenticationError", "PermissionDeniedError",
                                                        "NotFoundError", "BadRequestError"):
                    raise
                pause = 15 * attempt
                print(f"    LLM {type(e).__name__}, retry in {pause}s ...", flush=True)
                time.sleep(pause)
        raise RuntimeError("unreachable")

    def chat(self, messages):
        return self.llm.chat(messages)

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.cache, ensure_ascii=False, indent=1), encoding="utf-8")


class CachingEmbedder:
    def __init__(self, embedder):
        self.inner, self.dim, self.cache = embedder, embedder.dim, {}

    def embed_query(self, text: str):
        if text not in self.cache:
            self.cache[text] = self.inner.embed_query(text)
        return self.cache[text]

    def embed_documents(self, texts):
        return self.inner.embed_documents(texts)


# ---- metrics --------------------------------------------------------------------------
def score_question(expected: set[tuple[str, int]], hits5, hits10) -> dict:
    rel5 = [lesson_key(h) in expected for h in hits5]
    rel10 = [lesson_key(h) in expected for h in hits10]
    first = next((i for i, r in enumerate(rel10, start=1) if r), None)
    return {
        "acc1": float(bool(rel5) and rel5[0]),
        "cp5": sum(rel5) / 5,
        "r5": float(any(rel5)),
        "mrr10": 1 / first if first else 0.0,
        "r10": float(any(rel10)),
    }


def mean(rows, key):
    return statistics.mean(r[key] for r in rows) if rows else float("nan")


def paired_bootstrap(base: list[float], new: list[float], n: int = 2000, seed: int = 42):
    """95% CI of the relative change mean(new)/mean(base) - 1, resampling questions."""
    rng = random.Random(seed)
    idx = range(len(base))
    rel = []
    for _ in range(n):
        sample = [rng.choice(idx) for _ in idx]
        b = sum(base[i] for i in sample)
        x = sum(new[i] for i in sample)
        if b > 0:
            rel.append(x / b - 1)
    if not rel:
        return float("nan"), float("nan")
    rel.sort()
    return rel[int(0.025 * len(rel))], rel[int(0.975 * len(rel)) - 1]


def git_commit() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=PROJECT_ROOT,
                                       text=True, stderr=subprocess.DEVNULL).strip()
    except Exception:
        return "unknown"


# ---- run --------------------------------------------------------------------------------
def run_system(rag: RAGPipeline, name: str, questions: list[dict], expand: bool) -> list[dict]:
    rag.set_mode(name)
    rag.embedder = CachingEmbedder(rag.embedder.inner if isinstance(rag.embedder, CachingEmbedder)
                                   else rag.embedder)
    cfg = SYSTEMS[name]
    rows = []
    for q in questions:
        if not q["answerable"]:
            continue
        queries = rag.build_queries(q["question"], expand, crosslingual=cfg.crosslingual)
        t0 = time.perf_counter()
        out5 = rag.retriever.retrieve(q["question"], queries, top_k=5, min_score=0.0)
        ms = (time.perf_counter() - t0) * 1000
        out10 = rag.retriever.retrieve(q["question"], queries, top_k=10, min_score=0.0)
        expected = {(t, int(lesson)) for t, lesson in q["expected"]}
        row = {"id": q["id"], "split": q["split"], "type": q["type"], "lang": q["lang"], "ms": ms,
               **score_question(expected, out5.hits, out10.hits),
               "top5": [f"{t}/{n}" for t, n in map(lesson_key, out5.hits)]}
        rows.append(row)
    return rows


def gate_check(rag: RAGPipeline, questions: list[dict]) -> dict:
    """Relevance gate (same for all systems): vector similarity of the original question."""
    thr = rag.settings.min_score
    refused_oos = refused_ok = 0
    n_oos = sum(not q["answerable"] for q in questions)
    for q in questions:
        hit = rag.retrieve(q["question"], top_k=1, min_score=0.0)
        refused = not hit or hit[0].score < thr
        if q["answerable"]:
            refused_ok += refused
        else:
            refused_oos += refused
    return {"threshold": thr, "oos_refused": refused_oos, "oos_total": n_oos,
            "false_refusals": refused_ok, "answerable_total": len(questions) - n_oos}


def fmt(x: float) -> str:
    return f"{x:.2f}"


def pct(x: float) -> str:
    return f"{x * 100:+.0f}%"


def build_markdown(results: dict, meta: dict, gate: dict) -> str:
    lines = [f"### Run {meta['time']} — {meta['label']}", "",
             f"Commit `{meta['commit']}` · embeddings `{meta['embedding']}` · rewrite LLM `{meta['llm']}` "
             f"(cached) · top-k 5 · {meta['n_answerable']} answerable questions "
             f"(dev {meta['n_dev']} / test {meta['n_test']}) + {gate['oos_total']} out-of-scope.", ""]
    systems = list(dict.fromkeys(s for s, _ in results))
    for cond in [c for c in ("on", "off") if any(k[1] == c for k in results)]:
        lines += [f"**Test split, rewrite {cond.upper()}**", "",
                  "| System | " + " | ".join(LABELS[m] for m in MAIN) + " | ms/query |",
                  "|---" * (len(MAIN) + 2) + "|"]
        for s in systems:
            rows = [r for r in results.get((s, cond), []) if r["split"] == "test"]
            if rows:
                lines.append(f"| {s} | " + " | ".join(fmt(mean(rows, m)) for m in MAIN)
                             + f" | {statistics.median(r['ms'] for r in rows):.0f} |")
        lines.append("")
        base = results.get(("baseline", cond))
        if base:
            lines += [f"Change vs baseline (rewrite {cond.upper()}), relative, with 95% bootstrap CI:", "",
                      "| System | Acc@1 test | Acc@1 dev | CP@5 test | CP@5 dev |", "|---|---|---|---|---|"]
            for s in systems:
                if s == "baseline" or (s, cond) not in results:
                    continue
                cells = []
                for metric in ("acc1", "cp5"):
                    for split in ("test", "dev"):
                        b = [r[metric] for r in base if r["split"] == split]
                        x = [r[metric] for r in results[(s, cond)] if r["split"] == split]
                        lo, hi = paired_bootstrap(b, x)
                        rel = (sum(x) / sum(b) - 1) if sum(b) else float("nan")
                        cells.append(f"{pct(rel)} [{pct(lo)}, {pct(hi)}]")
                lines.append(f"| {s} | " + " | ".join(cells) + " |")
            lines.append("")
        lines += [f"Acc@1 by question type (dev + test, rewrite {cond.upper()}):", "",
                  "| System | " + " | ".join(TYPES) + " |", "|---" * (len(TYPES) + 1) + "|"]
        for s in systems:
            rows = results.get((s, cond), [])
            if rows:
                cells = []
                for t in TYPES:
                    sub = [r for r in rows if r["type"] == t]
                    cells.append(f"{mean(sub, 'acc1'):.2f}" if sub else "-")
                lines.append(f"| {s} | " + " | ".join(cells) + " |")
        counts = defaultdict(int)
        for r in next(iter(results.values())):
            counts[r["type"]] += 1
        lines += ["", "Questions per type: " + ", ".join(f"{t} {counts[t]}" for t in TYPES), ""]
    lines += [f"Out-of-scope gate (vector similarity < {gate['threshold']}, same for every system): "
              f"refused {gate['oos_refused']}/{gate['oos_total']} out-of-scope questions, "
              f"false refusals {gate['false_refusals']}/{gate['answerable_total']} answerable questions.", ""]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--systems", default="baseline,v1_hybrid,v2_crosslingual,v3_lesson_graph,v4_graph_tuned")
    parser.add_argument("--expand", choices=["on", "off", "both"], default="both")
    parser.add_argument("--label", default="benchmark run")
    parser.add_argument("--no-report", action="store_true", help="do not append to REPORT.md")
    args = parser.parse_args()

    settings = get_settings()
    rag = RAGPipeline(settings)
    model = getattr(rag.llm, "model", settings.llm_model)
    slug = "".join(ch if ch.isalnum() else "-" for ch in model)
    cache = CachingLLM(rag.llm, settings.eval_dir / "cache" / f"rewrites_{slug}.json",
                       min_interval=0.0 if settings.llm_provider == "fake" else 2.5)
    rag.llm = cache
    if rag.store.count() == 0:
        raise SystemExit("The Qdrant collection is empty. Run: python -m urpaq_rag.ingest")

    questions = [json.loads(x) for x in (settings.eval_dir / "benchmark.jsonl").read_text(encoding="utf-8").splitlines() if x]
    systems = [s.strip() for s in args.systems.split(",") if s.strip()]
    has_llm = bool(settings.llm_api_key) or settings.llm_provider == "fake"
    conds = {"on": ["on"], "off": ["off"], "both": ["on", "off"]}[args.expand]
    if not has_llm and "on" in conds:
        print("No LLM_API_KEY: measuring with rewrite OFF only.")
        conds = ["off"]

    results: dict[tuple[str, str], list[dict]] = {}
    for cond in conds:
        for name in systems:
            t0 = time.time()
            print(f"- {name:16} rewrite {cond:3} ...", end=" ", flush=True)
            try:
                rows = run_system(rag, name, questions, expand=(cond == "on"))
            finally:
                cache.save()
            results[(name, cond)] = rows
            test = [r for r in rows if r["split"] == "test"]
            print(f"Acc@1 {mean(test, 'acc1'):.2f}  CP@5 {mean(test, 'cp5'):.2f}  "
                  f"Recall@5 {mean(test, 'r5'):.2f}  MRR@10 {mean(test, 'mrr10'):.2f}  (test)  "
                  f"[{time.time() - t0:.0f}s, {cache.live_calls} new LLM calls so far]", flush=True)

    gate = gate_check(rag, questions)
    answerable = [q for q in questions if q["answerable"]]
    meta = {"time": datetime.now().strftime("%Y-%m-%d %H:%M"), "label": args.label, "commit": git_commit(),
            "embedding": settings.embedding_model, "llm": settings.llm_model,
            "n_answerable": len(answerable), "n_dev": sum(q["split"] == "dev" for q in answerable),
            "n_test": sum(q["split"] == "test" for q in answerable)}
    md = build_markdown(results, meta, gate)
    print("\n" + md)

    out_dir = settings.eval_dir / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"bench_{datetime.now():%Y%m%d_%H%M%S}.json"
    out.write_text(json.dumps({"meta": meta, "gate": gate,
                               "results": {f"{s}|{c}": rows for (s, c), rows in results.items()}},
                              ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Saved per-question results to {out.relative_to(PROJECT_ROOT)}")
    if not args.no_report:
        with REPORT.open("a", encoding="utf-8") as f:
            f.write("\n" + md + "\n")
        print(f"Appended the run to {REPORT.name}")


if __name__ == "__main__":
    main()
