"""End-to-end answer evaluation: the full pipeline answers each question of the verification set
(data/eval/answer_set.jsonl), and an LLM judge compares the answer with the SME's key facts.

This is the "integral" check: the retrieval metrics in benchmark.py rely on the assumption "if the
right chunks are on top and there are no noise chunks, the answer will be good". This script checks
the answers themselves.

Per answer:
  key-fact recall  - share of the SME key facts present in the answer (judge, per fact)
  SME score 0-5    - 0 fully wrong ... 4 acceptable ... 5 fully correct (judge, same scale as the SME)
  noise            - the answer contains claims about other lessons / topics (judge)
  right language   - the answer is in the language of the question (rule-based)
  refused          - the system said "not found" (false refusal for these answerable questions)

The answer model is the production model (LLM_MODEL). The judge is a different model with its own
free-tier quota (EVAL_JUDGE_MODEL, default openai/gpt-oss-20b), asked for JSON output.
Answers and judgements are cached in data/eval/cache/, so an interrupted run continues where it stopped.

Run:  python -m urpaq_rag.answer_eval --systems baseline,v3_lesson_graph --label "Answer eval"
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import statistics
import time
from datetime import datetime

from .benchmark import REPORT, CachingLLM, git_commit, paired_bootstrap, pct
from .config import PROJECT_ROOT, get_settings
from .llm_client import OpenAICompatibleLLM
from .rag import RAGPipeline
from .robustness import answer_language, is_refusal

JUDGE_SYSTEM = """You are a strict evaluator of answers given by a school assistant.
You get a QUESTION, the KEY FACTS that a correct answer must contain (written by the subject matter
expert, possibly in another language than the answer) and the ANSWER.
Judge only meaning, not wording or language. Return ONLY a JSON object:
{"facts": [true/false for each key fact, in order: is it clearly stated in the ANSWER?],
 "score": integer 0-5 (0 = wrong or no answer, 1-2 = mostly wrong or missing, 3 = partly correct,
          4 = acceptable: main facts right, small gaps, 5 = fully correct and complete),
 "noise": true if the ANSWER also contains claims unrelated to the question (other lessons or topics),
 "reason": "one short sentence"}"""


class Throttled:
    """Keeps a minimum pause between calls (Groq free plan: 8K tokens per minute per model)
    and waits and retries on rate limits."""

    def __init__(self, llm, min_interval: float):
        self.llm, self.min_interval, self._last = llm, min_interval, 0.0
        self.model = getattr(llm, "model", "")

    def chat(self, messages):
        for attempt in range(1, 8):
            wait = self.min_interval - (time.time() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.time()
            try:
                return self.llm.chat(messages)
            except Exception as e:
                if attempt == 7 or type(e).__name__ in ("AuthenticationError", "BadRequestError", "NotFoundError"):
                    raise
                pause = 20 * attempt
                print(f"    {type(e).__name__}, retry in {pause}s ...", flush=True)
                time.sleep(pause)

    def ask(self, prompt, system=None):
        msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
        return self.chat(msgs)


def parse_judgement(text: str, n_facts: int) -> dict:
    match = re.search(r"\{.*\}", text, re.S)
    data = json.loads(match.group(0)) if match else {}
    facts = [bool(x) for x in data.get("facts", [])][:n_facts]
    facts += [False] * (n_facts - len(facts))
    score = int(data.get("score", 0))
    return {"facts": facts, "score": max(0, min(5, score)), "noise": bool(data.get("noise", False)),
            "reason": str(data.get("reason", ""))[:200]}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--systems", default="baseline,v4_graph_tuned")
    parser.add_argument("--label", default="answer evaluation")
    parser.add_argument("--limit", type=int, default=0, help="only the first N questions (smoke test)")
    parser.add_argument("--no-report", action="store_true")
    args = parser.parse_args()

    settings = get_settings()
    rag = RAGPipeline(settings)
    if rag.store.count() == 0:
        raise SystemExit("The Qdrant collection is empty. Run: python -m urpaq_rag.ingest")
    fake = settings.llm_provider == "fake"
    model = getattr(rag.llm, "model", settings.llm_model)
    slug = "".join(ch if ch.isalnum() else "-" for ch in model)
    cache_dir = settings.eval_dir / "cache"
    answer_llm = Throttled(rag.llm, 0.0 if fake else 20.0)       # ~2.5K tokens per answer
    rag.llm = CachingLLM(answer_llm, cache_dir / f"rewrites_{slug}.json", min_interval=0.0)  # shared with benchmark

    judge_model = os.getenv("EVAL_JUDGE_MODEL", "openai/gpt-oss-20b")
    judge = rag.llm if fake else Throttled(
        OpenAICompatibleLLM(settings.llm_base_url, settings.llm_api_key, judge_model, temperature=0.0,
                            max_tokens=600, timeout=120, reasoning_effort="low"), 8.0)

    store_path = cache_dir / f"answers_{slug}.json"
    store = json.loads(store_path.read_text(encoding="utf-8")) if store_path.exists() else {}

    def save():
        store_path.parent.mkdir(parents=True, exist_ok=True)
        store_path.write_text(json.dumps(store, ensure_ascii=False, indent=1), encoding="utf-8")

    items = [json.loads(x) for x in (settings.eval_dir / "answer_set.jsonl").read_text(encoding="utf-8").splitlines() if x]
    if args.limit:
        items = items[:args.limit]
    systems = [s.strip() for s in args.systems.split(",") if s.strip()]
    prompt_hash = hashlib.sha1(json.dumps(rag.build_messages("x", [], "ru")).encode()).hexdigest()[:8]

    results: dict[str, list[dict]] = {name: [] for name in systems}
    stopped = None
    # question by question, all systems for the same question: if the daily LLM limit stops the run,
    # the finished part is still a fair paired comparison
    for i, item in enumerate(items, 1):
        try:
            rows = {}
            for name in systems:
                rag.set_mode(name)
                key = f"{name}|{prompt_hash}|{item['id']}"
                if key not in store:
                    t0 = time.time()
                    res = rag.answer(item["question"])
                    store[key] = {"answer": res.answer, "used_llm": res.used_llm,
                                  "top5": [f"{h.metadata.get('track')}/{h.metadata.get('lesson')}" for h in res.hits],
                                  "seconds": round(time.time() - t0, 1)}
                    save()
                rec = store[key]
                jkey = f"judge|{judge_model}|{key}"
                if jkey not in store:
                    facts = "\n".join(f"{n}. {f}" for n, f in enumerate(item["key_facts"], 1))
                    raw = judge.ask(f"QUESTION: {item['question']}\n\nKEY FACTS:\n{facts}\n\nANSWER:\n{rec['answer']}",
                                    system=JUDGE_SYSTEM)
                    try:
                        store[jkey] = parse_judgement(raw, len(item["key_facts"]))
                    except (ValueError, TypeError):
                        store[jkey] = {"facts": [False] * len(item["key_facts"]), "score": 0, "noise": False,
                                       "reason": "judge output was not JSON"}
                    save()
                j = store[jkey]
                refused = is_refusal(rec["answer"])
                rows[name] = {"id": item["id"], "type": item["type"], "lang": item["lang"],
                              "fact_recall": sum(j["facts"]) / len(j["facts"]), "score": j["score"],
                              "acceptable": float(j["score"] >= 4), "noise": float(j["noise"]),
                              "right_lang": float(refused or answer_language(rec["answer"]) == item["lang"]),
                              "refused": float(refused), "reason": j["reason"]}
        except Exception as e:  # daily limit reached etc.: report what is finished
            stopped = f"{type(e).__name__} at question {i}/{len(items)}"
            print(f"\nStopped: {stopped}. Re-run the same command later to continue (cached).")
            break
        for name in systems:
            results[name].append(rows[name])
        print(f"  {i:2}/{len(items)} {item['id']} " + "  ".join(
            f"{name}: {rows[name]['score']}/5" for name in systems), flush=True)

    if not results[systems[0]]:
        raise SystemExit("No question finished.")
    md = build_markdown(results, {"time": datetime.now().strftime("%Y-%m-%d %H:%M"), "label": args.label,
                                  "commit": git_commit(), "model": model, "judge": judge_model,
                                  "n": len(results[systems[0]]), "stopped": stopped})
    print("\n" + md)
    out = settings.eval_dir / "results" / f"answers_{datetime.now():%Y%m%d_%H%M%S}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Saved per-question results to {out.relative_to(PROJECT_ROOT)}")
    if not args.no_report:
        with REPORT.open("a", encoding="utf-8") as f:
            f.write("\n" + md + "\n")
        print(f"Appended the run to {REPORT.name}")


METRICS = [("fact_recall", "Key-fact recall"), ("score", "SME score (0-5)"), ("acceptable", "Acceptable (score ≥ 4)"),
           ("noise", "Noise"), ("right_lang", "Right language"), ("refused", "False refusals")]
GROUPS = [("RU (direct, paraphrase, typo, lesson_ref)", {"direct", "paraphrase", "typo", "lesson_ref"}),
          ("KK (kk, kk_plain)", {"kk", "kk_plain"}), ("EN", {"en"})]


def build_markdown(results: dict[str, list[dict]], meta: dict) -> str:
    systems = list(results)
    lines = [f"### Answer evaluation {meta['time']} — {meta['label']}", "",
             f"Commit `{meta['commit']}` · answers by `{meta['model']}` · judge `{meta['judge']}` · "
             f"{meta['n']} test questions with SME key facts (`data/eval/answer_set.jsonl`)"
             + (f" — run stopped early ({meta['stopped']}), partial but paired." if meta.get("stopped") else "."), "",
             "| Metric | " + " | ".join(systems) + " |", "|---" * (len(systems) + 1) + "|"]
    for key, label in METRICS:
        vals = [statistics.mean(r[key] for r in results[s]) for s in systems]
        lines.append(f"| {label} | " + " | ".join(f"{v:.2f}" for v in vals) + " |")
    if len(systems) > 1 and "baseline" in results:
        base = results["baseline"]
        lines += ["", "Change vs baseline (relative, 95% paired-bootstrap CI):", ""]
        for s in systems:
            if s == "baseline":
                continue
            for key in ("fact_recall", "score"):
                b = [r[key] for r in base]
                x = [r[key] for r in results[s]]
                lo, hi = paired_bootstrap(b, x)
                rel = sum(x) / sum(b) - 1 if sum(b) else float("nan")
                lines.append(f"- {s}, {dict(METRICS)[key]}: {pct(rel)} [{pct(lo)}, {pct(hi)}]")
    lines += ["", "Key-fact recall by question language:", "",
              "| Group | n | " + " | ".join(systems) + " |", "|---" * (len(systems) + 2) + "|"]
    for label, types in GROUPS:
        sub = {s: [r for r in results[s] if r["type"] in types] for s in systems}
        n = len(next(iter(sub.values())))
        if n:
            lines.append(f"| {label} | {n} | " + " | ".join(f"{statistics.mean(r['fact_recall'] for r in sub[s]):.2f}"
                                                          for s in systems) + " |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()
