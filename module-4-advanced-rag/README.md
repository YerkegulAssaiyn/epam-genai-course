# Urpaq Assistant v2: Advanced RAG

Module 4 practical task: improvement of a RAG-based AI system
(TechOrda · Generative AI for Software Development).

The system is **Urpaq Assistant** from [Module 3](../module-3-rag/). It answers questions in Russian,
Kazakh and English, using only the real track guides of the Urpaq online school (5 PDFs, 86 lessons).

- **Research report:** [REPORT.md](REPORT.md). It goes from the product's value and a requirements
  analysis to the metrics, the research setup, every iteration and the conclusions, plus a
  measurement log that the evaluation scripts append automatically.
- **Video demo:** _link will be added_

## What is new compared with Module 3

| Part | File | What it does |
|---|---|---|
| Harder test set | `data/eval/build_benchmark.py` → `benchmark.jsonl` | 132 questions: paraphrases, typos, Kazakh with and without special letters, English, lesson numbers, out-of-scope. Split into dev (tuning) and test (final numbers). |
| Answer verification set | `data/eval/build_answer_set.py` → `answer_set.jsonl` | 32 test questions with expected answers written as key facts by the SME, with guide pages |
| End-to-end answer evaluation | `urpaq_rag/answer_eval.py` | The full system answers, then a second LLM judges each key fact and gives a 0–5 SME-style score. Also checks noise, answer language and false refusals. Appends results to `REPORT.md`. |
| Automated benchmark | `urpaq_rag/benchmark.py` | Measures Acc@1, Context Precision@5, Recall@5/10, MRR@10, latency and out-of-scope refusals, by question type and with the LLM rewrite on and off. Computes bootstrap confidence intervals and appends the run to `REPORT.md`. |
| Switchable retrieval systems | `urpaq_rag/retrieval.py` | `baseline` (Module 3), `v1_hybrid` (BM25 + vectors, RRF), `v2_crosslingual` (extra Russian search query), `v3_lesson_graph` (lesson-level evidence, links from tables of contents to lessons), `v4_rerank` (cross-encoder, optional) |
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

## Stack

Qdrant (embedded) · `intfloat/multilingual-e5-small` embeddings · BM25 (own implementation in `lexical.py`) · Groq
`openai/gpt-oss-120b` · Streamlit.
