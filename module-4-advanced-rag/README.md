# Urpaq Assistant v2: Advanced RAG

[![Module 4 tests](https://github.com/YerkegulAssaiyn/epam-genai-course/actions/workflows/module-4-tests.yml/badge.svg)](https://github.com/YerkegulAssaiyn/epam-genai-course/actions/workflows/module-4-tests.yml)

Module 4 practical task: improvement of a RAG-based AI system
(TechOrda · Generative AI for Software Development).

The system is **Urpaq Assistant** from [Module 3](../module-3-rag/). It answers questions in Russian,
Kazakh and English, using only the real track guides of the Urpaq online school (5 PDFs, 86 lessons).

- **Research report:** [REPORT.md](REPORT.md). It goes from the product's value and a requirements
  analysis to the metrics, the research setup, every iteration and the conclusions, plus a
  measurement log that the evaluation scripts append automatically.
- **Video demo (2:58, with voice):** https://youtu.be/lJPPMXw9IVw

## Result

Test split, 92 questions, deployed configuration:

| | Module 3 (baseline) | Module 4 (`v4_graph_tuned`) | Change |
|---|---|---|---|
| **Context Precision@5** (target) | 0.55 | **0.78** | **+43%**, 95% CI [+28%, +58%] |
| Lesson Accuracy@1 | 0.71 | 0.79 | +12% |
| Key-fact recall of answers (32 SME questions) | 0.69 | 0.88 | +27% |
| SME score of answers (0–5) | 3.72 | 4.50 | +21% |
| Acceptable answers (score ≥ 4) | 69% | 84% | |
| Recall@5 (guard) | 0.91 | 0.83 | −0.08, see REPORT 7.2 |

The full story — requirements, metrics, iterations that failed and why — is in [REPORT.md](REPORT.md).

## What is new compared with Module 3

| Part | File | What it does |
|---|---|---|
| Harder test set | `data/eval/build_benchmark.py` → `benchmark.jsonl` | 132 questions: paraphrases, typos, Kazakh with and without special letters, English, lesson numbers, out-of-scope. Split into dev (tuning) and test (final numbers). |
| Answer verification set | `data/eval/build_answer_set.py` → `answer_set.jsonl` | 32 test questions with expected answers written as key facts by the SME, with guide pages |
| End-to-end answer evaluation | `urpaq_rag/answer_eval.py` | The full system answers, then a second LLM judges each key fact and gives a 0–5 SME-style score. Also checks noise, answer language and false refusals. Appends results to `REPORT.md`. |
| Automated benchmark | `urpaq_rag/benchmark.py` | Measures Acc@1, Context Precision@5, Recall@5/10, MRR@10, latency and out-of-scope refusals, by question type and with the LLM rewrite on and off. Computes bootstrap confidence intervals and appends the run to `REPORT.md`. |
| Switchable retrieval systems | `urpaq_rag/retrieval.py` | `baseline` (Module 3), `v1_hybrid` (BM25 + vectors, RRF), `v2_crosslingual` (extra Russian search query), `v3_lesson_graph` (lesson-level evidence, links from tables of contents to lessons), **`v4_graph_tuned`** (rank-weighted lesson evidence, adaptive lesson-coherent context; final), `v5_rerank` (cross-encoder, optional, not measured) |
| Tuning on dev | `urpaq_rag/tune.py` | Grid search on the dev split with a selection rule fixed in advance; writes `data/eval/tuned_params.json` and appends the grid to `REPORT.md` |
| Keyword search | `urpaq_rag/lexical.py` | BM25 with Kazakh-letter normalisation («сабак» = «сабақ») and light stemming |
| App | `app.py` | Lets you choose the retrieval system and shows the lesson graph scores for each answer |

## How to run

In the Codespace (or on any computer with Python 3.11+):

```bash
bash module-4-advanced-rag/setup_codespace.sh   # once: packages, .env, vector DB, LLM check
cd module-4-advanced-rag
python -m urpaq_rag.benchmark --label "Run 1"   # retrieval metrics of all systems -> REPORT.md
python -m urpaq_rag.answer_eval                 # end-to-end answers, baseline vs final -> REPORT.md
streamlit run app.py                            # chat UI; choose the system in the sidebar
```

- The benchmark needs no LLM when run with `--expand off`.
- With the LLM rewrite on, the first run makes about 250 calls to Groq, which takes about 11 minutes
  on the free plan. The answers are cached, so later runs make no LLM calls.
- `RETRIEVAL_MODE` in `.env` sets the system the app uses by default.

## Tests

```bash
pip install pytest
python -m pytest -q        # 27 tests, ~3 s, offline: no internet, API keys or model downloads
```

- **What the tests run:** the real chunks of the guides, a hashing embedder instead of the neural model
  and a fake LLM, in a temporary Qdrant. Your `.env`, vector database and results are never touched.
- **What they cover:**
  - Kazakh-letter normalisation and BM25;
  - links from table-of-contents rows to lessons;
  - parsing of the cross-lingual rewrite and of the judge's JSON;
  - the metric formulas and the bootstrap;
  - the consistency of the test sets (every expected lesson exists, ids are unique);
  - every retrieval system end to end, including that the lesson graph puts a named lesson first.
- **Known limitations:** two tests are marked as expected failures. They found real limitations,
  described in REPORT 7.4 and 8:
  - «5-сабағында» is not recognised as a lesson number;
  - «задают на дом» is not recognised as a homework question.
- **Regression test:** one test keeps the tie bug from the live demo fixed.
- **CI:** GitHub Actions runs the tests on every push (badge above).

## Stack

Qdrant (embedded) · `intfloat/multilingual-e5-small` embeddings · BM25 (own implementation in `lexical.py`) · Groq
`openai/gpt-oss-120b` · Streamlit.
