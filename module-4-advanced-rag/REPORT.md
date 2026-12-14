# Module 4 — Advanced RAG: improving Urpaq Assistant

**Author:** Yerkegul Assaiyn · **System:** Urpaq Assistant from [Module 3](../module-3-rag/README.md), a
multilingual (RU / KK / EN) RAG assistant over the real track guides of the Urpaq online school.

> **Result.** The target metric **Context Precision@5** grew from **0.55 to 0.78 (+43%,
> 95% CI [+28%, +58%])** on the 92-question test split. Lesson Accuracy@1 grew from 0.71 to 0.79 (+12%).
>
> The end-to-end check on 32 expert-labelled questions confirms the gain:
> - key-fact recall 0.69 → **0.88** (+27%);
> - SME score 3.72 → **4.50** out of 5;
> - acceptable answers 69% → **84%**;
> - noisy answers halved: 12% → 6%;
> - false "not found" answers 12% → 3%.
>
> What made the difference:
> - a Russian search query produced by the existing rewrite call, so English and Kazakh questions find
>   Russian-only guides;
> - a lesson graph that ranks lessons by their strongest evidence;
> - an adaptive context: when one lesson clearly wins, the model gets that whole lesson.
>
> The price: Recall@5 fell from 0.91 to 0.83 (section 7.2). No LLM calls were added.

How this report is organised:
- **Sections 1–5** are the kick-off. They go from the product's value to requirements, metrics and the
  research setup, and were written **before** any enhancement was measured.
- **Section 6** is the enhancement plan, **section 7** the iteration log, **section 8** the conclusions.
- The **measurement log** at the end is appended automatically by the two evaluation scripts after
  every run.

---

## 1. Vision: what value the system gives

Urpaq is a free online AI and programming school for children from rural Kazakhstan. Every track has a
detailed methodology guide, 26–31 pages long. For each lesson the guide gives:
- the video script;
- the in-class task;
- the test with answers;
- the summary;
- the homework;
- the rules for passing lessons and getting the certificate.

There are 5 guides (Web development RU + KK, Game Dev RU, AI creativity RU + KK) with 86 lessons, cut
into 659 chunks.

**Value:** anyone in the school gets a correct, short answer from the right lesson in their own
language, without scrolling a 30-page PDF.

| Use case | Who | Example | A good answer needs |
|---|---|---|---|
| UC1. Prepare or check a lesson | mentor | "Что задают на дом в 9 уроке гейм дева?" | the right lesson and its section (task, test, homework) |
| UC2. "How do I…" during homework | student 8–16 y.o., often typing with mistakes, in Kazakh without special letters | "сайт на телефоне вылазит за край экрана что делать", "Ойынга бастапкы мазир калай жасаймын?" | the lesson that teaches it, explained simply, in the student's language |
| UC3. Rules of the school | parent | "Обучение в Urpaq платное?", "Со скольки лет можно на веб?" | the track overview: age, price, group size, certificate rules |
| UC4. Understand the programme | English-speaking partner, volunteer, grant reviewer | "Why does the game track use Scratch instead of real code?" | a Russian-only guide found from an English question, answered in English |

The Module 3 pipeline: LLM query rewrite → `multilingual-e5-small` vector search in Qdrant + metadata
filters (a named track or lesson) → 5 chunks → `gpt-oss-120b` on Groq writes the answer with citations
`[1]…[5]` → the UI shows track, lesson and page for every source.

## 2. Requirements analysis

I went through every category of the EPAM checklist "Functional and non-functional requirements for
GenAI projects" and asked what it means for Urpaq Assistant and where Module 3 stands.

| Category | What it means for Urpaq Assistant | State after Module 3 | Priority |
|---|---|---|---|
| **Quality & Accuracy** | Answers only from the guide and from the **right lesson**. A wrong homework, age or score is worse than "not found": a child or parent acts on it. | Prompt: "answer only from the context". On the 25-question Module 3 set: hit@5 0.95 but hit@1 only 0.73. One real wrong-lesson answer: Game Dev age answered "13" from a sentence about online editors. | **High: target** |
| **User experience: multilanguage** | Kazakh-speaking rural children, Russian-speaking parents, English-speaking partners. Game Dev exists **only in Russian**. | Works in 3 languages in the 24 robustness tests, but cross-lingual retrieval was never measured at scale. | **High: target** (every metric is reported per language) |
| User experience: tone, persona | Children 8–16: simple and friendly. | Prompt rule 4. | Medium: keep |
| Explainability & Traceability | Every fact cites `[n]`; the UI shows track, lesson and page so a mentor can check it. | Done. | Medium: covered by Acc@1 (is source [1] right?) |
| Robustness & Reliability | Typos, Kazakh without special letters, off-topic questions, LLM outages. | Similarity gate `MIN_SCORE`, retries, fallback models; 24/24 robustness tests. | High: covered by the typo and kk_plain types and the out-of-scope guard |
| Security & Privacy | Prompt injection (children paste anything). No personal data is stored; the guides are public. | Injection rules; 5/5 injection tests. | Medium: guard |
| Performance & Latency | Slow rural internet; the LLM call takes most of the time. | About 1–2 s with Groq. | Medium: guard, retrieval ≤ 300 ms |
| Scalability: token limits | Groq free plan: 30 requests/min, **8K tokens/min**, 200K tokens/day. Every useless chunk in the prompt means fewer students served per minute. | 5 chunks ≈ 2K tokens per answer. | Medium: covered by CP@5 |
| **Cost** | A free school must stay on free tiers: exactly 1 rewrite call + 1 answer call per question. | Free. | **High: constraint.** Enhancements must not add LLM calls. |
| Data readiness | 3 of the 4 Urpaq tracks have guides. Game Dev is only in Russian. Overviews repeat lesson facts in tables of contents. | Known. | Medium: shapes the design (cross-lingual queries, TOC links); the 4th track is out of scope |
| Ethical & social responsibility | Users are children; the assistant must not invent rules; the mentor stays responsible. | Refuses off-topic questions. | Medium: guard |
| Regulatory compliance | Kazakhstan's personal data law: the assistant stores no user data. | No user logging. | Low: out of scope |
| Feedback & Monitoring | Detect degradation when guides, the model or the provider change. | None. | Medium: the automated benchmark is the regression test |
| Versioning & change management | Model names, prompts and settings in Git. | In Git. | Medium: each run records commit, model and prompt hash |
| Portability (vendor lock) | Already changed provider three times: GitHub Models was retired, then Gemini was overloaded, then Groq. Needs a golden dataset to re-check quality after each change. | No golden set. | Medium: the verification sets of section 4 are that golden set |

**Ranking.**
1. **Quality & Accuracy:** the right lesson and correct facts.
2. **Multilanguage:** equal quality for RU, KK and EN.
3. **Cost and token limits:** a hard constraint.

Everything else is either already in place from Module 3 or is checked as a guard metric.

## 3. Metrics

### 3.1 From requirements to metrics

Evaluating free-text answers is hard: similarity is not enough, extra information may be right or
wrong, and human review is limited. The course material (slide "RAG Evaluation") suggests an
assumption: **"if the required chunks are at the top position and there are no noise chunks, we will
have a good answer"**. With that assumption we can compare references (chunk, lesson, page) instead of
text. This gives two cheap, deterministic metrics that map directly onto the top requirements. A
separate answer-level evaluation then checks that the assumption really holds.

| Requirement | Metric | Definition | Role |
|---|---|---|---|
| Quality & Accuracy + Traceability | **Lesson Accuracy@1 (Acc@1)** | the first chunk comes from a correct `(track, lesson)`, i.e. source `[1]` is right | **primary target** |
| Quality & Accuracy (minimal noise) + Token limits | **Context Precision@5 (CP@5)** | share of the 5 context chunks from a correct lesson | **second target** |
| Quality: the needed information is present at all | Recall@5, MRR@10, Recall@10 | the right lesson is anywhere in the top 5 / top 10 | guard: Recall@5 may not drop by more than 0.03 |
| Quality, end to end (validation) | **Key-fact recall** and **SME score 0–5** | an LLM judge checks each expert key fact in the final answer and scores it 0–5 (0 = fully wrong … 4 = acceptable … 5 = fully correct) | integral check of the assumption |
| Multilanguage | all of the above by language and question type | RU / KK / KK without special letters / EN | reported in every run |
| Robustness, Security | out-of-scope refusals; wrong-language answers | 10 out-of-scope questions must be refused | guard |
| Cost, Latency | LLM calls per question; retrieval ms per question | 2 calls; ≤ 300 ms | guard |

Why not just Recall@5? It is already 0.95, and the LLM sees all 5 chunks. A wrong chunk on top or
four noise chunks are what made the Module 3 answers wrong, and Recall@5 does not see either.

### 3.2 Success criterion (from the task)

- At least one target metric (Acc@1 or CP@5) grows by **≥ 30% relative** over the baseline on the
  **test split**.
- The **95% paired-bootstrap confidence interval** of the change lies above zero: the gain is larger
  than the normal fluctuation caused by which questions are in the set. Retrieval is deterministic, and
  the only random part, the LLM rewrite, is cached, so the remaining noise is question sampling.
- Guard metrics do not get worse, and the answer-level metrics confirm the direction.

## 4. Research setup: data and verification sets

The task's materials describe a process for working with an SME:
1. Build a verification dataset of queries with expected pages and expected answers.
2. Score the answers.
3. Find the reasons for wrong answers: wrong chunking, wrong similarity, hidden knowledge.
4. Change parameters, re-index, re-run.

Here **the SME is me**: Urpaq is my school, and I know what is in its guides.

### 4.1 Retrieval verification set, 132 questions (`data/eval/benchmark.jsonl`)

The Module 3 set (25 questions, mostly Russian and close to the guides' wording) was a proof-of-concept
check: too easy and saturated. The new set is generated by `data/eval/build_benchmark.py` and covers the
four use cases in realistic proportions:

| Type | Use case | Count | Example |
|---|---|---|---|
| direct (RU, guide wording) | UC1 | 24 | Чем отличаются padding и margin? |
| paraphrase (RU, everyday words) | UC2, UC3 | 25 | Почему на моей странице вместо картинки пустой значок? |
| typo (RU, typos, no punctuation) | UC2 | 9 | счет не обнуляется при новой игре продолжаеться со старого |
| kk (Kazakh) | UC2 | 15 | Ойындағы қатені қалай тауып, түзетемін? |
| kk_plain (Kazakh typed without ә, қ, і…) | UC2 | 10 | Веб багытында бiрiншi сабактын уй тапсырмасы кандай? |
| en (English; the guides are RU / KK) | UC4 | 33 | Why does my sprite walk upside down when it turns left? |
| lesson_ref (names the lesson number) | UC1 | 6 | Что задают на дом в 9 уроке гейм дева? |
| oos (out of scope, must be refused) | robustness | 10 | How do I make a 3D game in Unity? |

- **By language** (answerable questions): RU 61, EN 35, KK 26.
- **By track:** Web 46, Game Dev 38, AI creativity 35, cross-track 3.
- **Overview questions:** 16 questions ask about overview facts (UC3).

**Ground truth.** Each question is labelled with the place in the guides that holds the answer: one or
more `(track, lesson)` pairs, where lesson 0 is the track overview.
- The RU and KK versions of a lesson count as the same place.
- Where an overview repeats a fact ("final project: a site of 3 pages"), the overview counts as well.
- Labels were checked against the chunk texts. A BM25-only run, with no embeddings and no tuning, was
  used to find wrong or missing labels.

**Split.** Every 4th question goes to **dev** (30 answerable); the rest is **test** (92 answerable).
Parameters may be tuned only on dev. The success criterion is checked on test. The set was committed
before the first measurement (commit `9c76e57`).

### 4.2 Answer verification set, 32 questions (`data/eval/answer_set.jsonl`)

- **Selection:** 32 test questions, stratified by type: direct 5, paraphrase 5, typo 4, kk 5,
  kk_plain 3, en 8, lesson_ref 2.
- **Expected answers:** each question has the expected answer written as 1–5 atomic **key facts**, with
  the guide page they come from (`data/eval/build_answer_set.py`).
- **Judging:** the judge is a *different* model from the one that writes the answers
  (`openai/gpt-oss-20b` judges, `openai/gpt-oss-120b` answers). It returns JSON: one true/false per key
  fact, a 0–5 score and a noise flag.
- **Size:** it is small because of the free-tier budget. One run of 2 systems costs about 64 answers ×
  2.5K tokens ≈ 160K tokens, against a 200K-token daily limit.

### 4.3 Operating conditions, measured in every run

- **Question type and language:** shows *where* a change helps or hurts.
- **LLM rewrite on / off:** the deployed system rewrites the query, but it must also work when the LLM
  is slow or rate-limited.
- **Depth:** Recall@5 vs Recall@10.
- **Out-of-scope gate:** the same similarity threshold, `MIN_SCORE = 0.81`, for all systems.

### 4.4 Tooling and environment

```bash
python -m urpaq_rag.ingest                                           # once: PDFs -> chunks -> Qdrant
python -m urpaq_rag.benchmark --label "..."                          # retrieval metrics, all systems
python -m urpaq_rag.tune                                            # dev-split tuning of the lesson graph
python -m urpaq_rag.answer_eval --systems baseline,v4_graph_tuned   # end-to-end answer metrics
```

- Both evaluation scripts **append their results to this file** and save per-question JSON to
  `data/eval/results/`.
- LLM rewrites, answers and judgements are cached in `data/eval/cache/`, keyed by model and prompt.
  Every system sees the same rewrite, and an interrupted run continues where it stopped.
- Each retrieval strategy is a named system in `urpaq_rag/retrieval.py`. The app uses the same code,
  and `RETRIEVAL_MODE` in `.env` chooses the system.

| | |
|---|---|
| Machine | GitHub Codespaces, 2 CPUs, 8 GB RAM, no GPU |
| Vector DB | Qdrant, embedded mode |
| Embeddings | `intfloat/multilingual-e5-small`, unchanged in all iterations |
| LLM | Groq `openai/gpt-oss-120b`, temperature 0.2, `reasoning_effort=low` |
| Judge | Groq `openai/gpt-oss-20b`, temperature 0 |

## 5. Hypotheses: where the baseline should fail

These come from the Module 3 robustness tests and the label-checking BM25 probe. The baseline is the
Module 3 system exactly as submitted: system `baseline` in `retrieval.py`.

1. **Wrong similarity across languages.** An English question must find a Russian or Kazakh chunk, and
   Game Dev exists only in Russian; the small embedding model is weakest here. Keyword search cannot
   help either: in the BM25 probe English questions reached only 0.24 Acc@1, against 0.92 for direct
   Russian questions.
2. **Data structure: tables of contents beat lessons.** Every overview lists all lessons with one-line
   descriptions, so for many topic questions an overview chunk ranks above the lesson itself.
3. **Exact terms.** Words such as `padding`, `flexbox`, «всегда» and «Угадай число» are matched better
   by keywords than by a small embedding model.
4. **Kazakh without special letters.** «сабак» vs «сабақ», or Latin «i» instead of «і», break keyword
   and vector matching. In the BM25 probe, normalising these letters raised Acc@1 for kk_plain from
   0.30 to 0.50, with no loss for normal Kazakh (0.60 both ways).
5. **One chunk is weak evidence.** A lesson's evidence is spread over its sections (goal, task, test,
   homework) and over two languages. Ranking single chunks ignores that several chunks of one lesson
   matched, and it fills the context with neighbours from other lessons, which is noise.

## 6. Enhancement plan

Each step is a separate named system, so its effect can be measured separately. The steps are
cumulative. None of them adds an LLM call; that is the cost constraint.

| Step | System | Technique | Addresses | Course material |
|---|---|---|---|---|
| 1 | `v1_hybrid` | **Hybrid search:** BM25 (Kazakh-letter normalisation, light stemming) + vector, fused with Reciprocal Rank Fusion | hypotheses 3, 4 | *How to Improve RAG Performance: 5 Key Techniques*, *Better RAG 1* |
| 2 | `v2_crosslingual` | **Cross-lingual query rewriting:** the one rewrite call also returns the query in Russian, the language all guides exist in; both queries are searched | hypothesis 1 | lecture: a query in another language "should be transferred to a format acceptable for your documents"; *Better RAG 3: the text is your friend* |
| 3 | `v3_lesson_graph` | **Lesson graph** (details below) | hypotheses 2, 5 | *GraphRAG*, *Graph-based metadata filtering*, *Knowledge Graphs for RAG*; the task text: "fetch documents by relations with top findings" |
| 4 (optional) | `v5_rerank` | a multilingual cross-encoder re-scores the top 20 before the graph step | ranking errors that remain | *A Hands-on Guide to Enhance RAG with Re-Ranking* |

How the lesson graph in step 3 works:
- **Nodes and edges:** each chunk links to its lesson node, and the RU and KK versions of a lesson are
  one node. Each overview table-of-contents row links to its lesson.
- **Scoring:** lessons collect evidence `s1 + 0.5·s2 + 0.25·s3`, and a named track or lesson adds a
  prior.
- **Context:** the context is filled from the best lessons, and the lesson relation fetches the missing
  neighbour chunks.

_Note added after Run 1: the error analysis of step 3 led to an extra step, `v4_graph_tuned`
(section 7.1). It came before re-ranking, so re-ranking was renamed `v5_rerank`. It is implemented but
was not measured, because the target was reached without it._

Rules:
- Parameters (RRF weights, lesson slots, TOC weight) may be changed only after looking at the **dev**
  split.
- If a step does not help, the report says why and what the next attempt is based on.

## 7. Iteration log

All numbers in this section are from the measurement log. The main condition is the **test split with
the LLM rewrite ON**, because that is how the system is deployed. Relative changes are given with 95%
bootstrap intervals.

### 7.0 Run 1: baseline and iterations 1–3 (measured together)

| System (test, rewrite ON) | Acc@1 | CP@5 | Recall@5 | MRR@10 | Recall@10 | ms |
|---|---|---|---|---|---|---|
| baseline (Module 3) | 0.71 | 0.55 | 0.91 | 0.78 | 0.92 | 66 |
| v1_hybrid | 0.66 | 0.55 | 0.89 | 0.75 | 0.91 | 71 |
| v2_crosslingual | **0.74** | **0.60** | **0.95** | **0.81** | **0.98** | 86 |
| v3_lesson_graph | 0.70 | 0.50 | 0.87 | 0.75 | 0.97 | 84 |

The run was repeated twice with identical per-question results. Retrieval is deterministic and the
rewrites are cached, so the remaining "normal fluctuation" is the sampling of questions, which the
bootstrap intervals cover.

**Baseline findings** (the harder set shows what the 25-question Module 3 set could not):

- **The Module 3 query rewrite hurts.** With the rewrite OFF the same baseline reaches Acc@1 0.79,
  instead of 0.71.
  - Over all 122 questions the rewrite broke 13 correct answers and fixed only 3.
  - The rewrite appends generic words such as "тест, проект, сертификат, критерии оценки". Those words
    pull the search toward overviews and final-project lessons.
  - For example, «Сколько баллов нужно для зачёта мини-проекта…» was rewritten with "requirements to
    the certificate" added.
- **Questions that name the lesson number fail.**
  - Acc@1 for lesson_ref questions is **0.00**.
  - Module 3 puts the lesson-filtered chunks at the *tail* of the context. The right lesson is in the
    context, but never as source [1].
- **Kazakh typed without special letters fails:** Acc@1 is **0.10**.
- **The out-of-scope gate is weak in both directions.**
  - It refused only 5 of 10 out-of-scope questions and wrongly refused 8 of 122 answerable ones.
  - The threshold 0.81 was chosen on the easy Module 3 set.
  - The gate is identical for all systems, so this is not a regression. It is a finding for the next
    module (section 8).

#### Iteration 1: hybrid BM25 + vector (`v1_hybrid`)

**Result:** Acc@1 −6% [−17%, +7%], CP@5 ±0%. **Not accepted.**

Where it helped:
- direct 0.92 → **1.00**;
- typo 0.67 → 0.78;
- kk_plain 0.10 → **0.40**, thanks to the Kazakh-letter normalisation.

Where it hurt: **English questions dropped from 0.70 to 0.45.** An English query matches English words
inside the code examples of unrelated lessons, such as Scratch block names or HTML tags. RRF then gives
these keyword hits the same weight as the vector hits.
- Example: "How many testers should play my game…" returned Game Dev lesson 1 instead of lesson 14.

The weakness is the query language, not BM25 itself. The keyword search needs a query in the language
of the documents. → Iteration 2.

#### Iteration 2: cross-lingual query rewriting (`v2_crosslingual`)

**Result:**
- test: Acc@1 **+5%** [−8%, +20%], CP@5 **+8%** [−0%, +18%], Recall@5 0.91 → **0.95**,
  Recall@10 0.92 → **0.98**;
- dev: Acc@1 +31% [+0%, +92%].

The rewrite call now also returns a Russian search query. It is still one LLM call. Example: «Веб
багытында бiрiншi сабактын уй тапсырмасы кандай?» → `RU: Веб-разработка первый урок домашнее задание,
основы HTML`.

By question type (dev + test):

| Type | v1 | v2 |
|---|---|---|
| en | 0.45 | 0.64 |
| kk | 0.60 | 0.73 |
| typo | 0.78 | 0.89 |
| kk_plain | 0.40 | 0.50 |

- It is the best system so far and improves every metric.
- But the gain is far from +30%, and the lesson_ref problem (0.00) is still there.

**Accepted as the base for the next step.**

#### Iteration 3: lesson graph (`v3_lesson_graph`)

**Result:**
- test: Acc@1 −2% [−16%, +15%], CP@5 **−10%** [−18%, −1%];
- dev: Acc@1 **+62%** [+25%, +133%].

**Not accepted.** The dev and test splits disagree.

What worked:
- lesson_ref 0.00 → **0.83**: the named-lesson prior works;
- English questions 0.64 → 0.73.

Error analysis of the **13 questions where v2 is right and v3 is wrong:**
- **In all 13, the correct lesson was ranked 2nd.**
- First place went to a "hub" lesson: a final project (Game Dev 18, AI 16), a mini-project (Web 11,
  Game Dev 12) or the AI-tools lessons (AI 12, Game Dev 15). These lessons recap many topics and exist
  in RU and KK, so they collect many weak matches.

Root cause, part 1: the lesson score `s1 + 0.5·s2 + 0.25·s3` was built from **RRF scores**, and RRF
scores are almost flat. With `1/(60 + rank)`, rank 1 and rank 10 differ by only about 15%. The sum
therefore counted *how many* chunks of a lesson matched, not *how well* the best one did.

Root cause, part 2 (why CP@5 fell): the fixed context of 3 chunks from the best lesson + 2 from the
second-best lesson **caps CP@5 at 0.6**, even when the best lesson is right.

Why dev showed +62%: dev holds only 30 questions, including 2 of the 6 lesson-number questions, which v3
fixes completely. This is why the success criterion is checked on test.

### 7.1 Iteration 4: rank-weighted lesson graph with adaptive context (`v4_graph_tuned`)

The plan, written before the measurement and based on the error analysis above:

1. **Evidence by rank, not by RRF score.** A chunk at fused rank *r* adds `1/r` to its lesson:
   1, 0.5, 0.33, … The lesson holding the best match wins unless another lesson has several strong
   matches. Three weak matches at ranks 8–10 add only about 0.17.
2. **Adaptive context.**
   - If the best lesson's score is ≥ *R* × the second-best, it is a confident case: the context takes
     5 chunks from that lesson (or 4 plus the best remaining chunk). The LLM then sees the whole lesson:
     goal, task, test and homework.
   - Otherwise the context mixes the two best lessons (3 + 2 or 4 + 1).
3. **Tuning on dev only, by a rule fixed in advance** (`python -m urpaq_rag.tune`): maximise CP@5 on dev
   subject to Recall@5 ≥ baseline − 0.03 and Acc@1 ≥ baseline. The grid and the choice are appended to
   the measurement log, and the chosen parameters are saved in `data/eval/tuned_params.json`.

### 7.2 Run 2: results of iteration 4

**Tuning on dev.** The grid is in the measurement log ("Tuning on dev").
- The rule chose **R = 1.5, context 5 chunks from the winning lesson, otherwise 3 + 2, rank-weighted
  evidence**.
- On dev: Acc@1 0.77, CP@5 0.78, Recall@5 0.87. The baseline on dev: 0.53 / 0.47 / 0.83.
- Every rank-weighted variant on dev had the same Acc@1 (0.77). The ratio *R* and the context shape
  only change which chunks fill the context, not which one is first.

**Test, rewrite ON** (Run 2, same rewrites as Run 1):

| System | Acc@1 | CP@5 | Recall@5 | MRR@10 | Recall@10 | ms |
|---|---|---|---|---|---|---|
| baseline (Module 3) | 0.71 | 0.55 | 0.91 | 0.78 | 0.92 | 68 |
| v2_crosslingual | 0.74 | 0.60 | 0.95 | 0.81 | 0.98 | 89 |
| **v4_graph_tuned** | **0.79** | **0.78** | 0.83 | **0.82** | 0.97 | 86 |

| Change of v4 vs baseline | test (92 q.) | dev (30 q.) |
|---|---|---|
| **CP@5** | **+43% [+28%, +58%]** | +65% [+37%, +105%] |
| Acc@1 | +12% [−1%, +31%] | +44% [+5%, +118%] |

Acc@1 by question type (dev + test):

| | direct | paraphrase | typo | kk | kk_plain | en | lesson_ref |
|---|---|---|---|---|---|---|---|
| baseline | 0.92 | 0.80 | 0.67 | 0.60 | 0.10 | 0.70 | 0.00 |
| v4_graph_tuned | 0.96 | 0.84 | **1.00** | **0.73** | **0.50** | 0.67 | **0.83** |

- **The rank weighting fixed the hub-lesson problem.** Direct questions went back from 0.79 in v3 to
  0.96, and v4 keeps the lesson-number fix (0.83).
- **With the rewrite OFF** (LLM unavailable), CP@5 still grows by +24% [+13%, +36%] and Acc@1 does not
  drop.

**Guard metrics:**

| Guard | baseline | v4 | Verdict |
|---|---|---|---|
| Recall@5 (≥ baseline − 0.03) | 0.91 | 0.83 | **failed: −0.08** |
| Recall@10 | 0.92 | 0.97 | better |
| Retrieval latency ≤ 300 ms | 68 ms | 86 ms | ok |
| LLM calls per question | 2 | 2 | ok, unchanged |
| Out-of-scope gate | 5/10 refused | 5/10 refused | unchanged: the same gate for all systems |

**Why Recall@5 fell and why it passed on dev.** In a confident case all 5 chunks come from one lesson.
When that lesson is wrong (about 1 question in 5), the right lesson is no longer in the context. The
right lesson is still in the top 10 (Recall@10 0.97), so it is a ranking problem, not a lost document.
The guard passed on dev (0.87 vs 0.83) because the dev baseline's Recall@5 is unusually low; on test
the baseline reaches 0.91. The rule "baseline − 0.03" compared with a weak reference.

Next attempt, not run on test, so the test split stays a clean referee: keep one slot for the
runner-up even in confident cases (`confident_slots=(4,)`). On dev this kept Recall@5 at 0.90, but
CP@5 fell to 0.68.

### 7.3 End-to-end validation: do the answers really get better?

`python -m urpaq_rag.answer_eval` on the 32-question answer set, baseline vs v4. Answers come from
`gpt-oss-120b`; the judge is `gpt-oss-20b`.

| Metric | baseline | v4_graph_tuned | Change |
|---|---|---|---|
| **Key-fact recall** | 0.69 | **0.88** | +27% [+4%, +66%] |
| **SME score (0–5)** | 3.72 | **4.50** | +21% [+4%, +47%] |
| Acceptable answers (score ≥ 4) | 69% | **84%** | +15 points |
| Answers with noise from other topics | 12% | **6%** | halved |
| False "not found" | 12% | **3%** | 4 → 1 of 32 |
| Answer in the question's language | 100% | 97% | 1 Kazakh-without-letters question answered in Russian |

Key-fact recall by language:

| Language | baseline | v4 |
|---|---|---|
| RU | 0.72 | **0.94** |
| KK | 0.71 | **0.90** |
| EN | 0.62 | **0.75** |

Per question: 8 answers got better, 2 got worse, 22 stayed the same.

Better answers:
- «Что задают на дом в 9 уроке гейм дева?» and «Какой тест в 4 уроке AI-творчества?» went from
  "not found" or wrong to 5/5. The lesson-number prior and the whole-lesson context did this.
- «Ойындағы қатені қалай тауып, түзетемін?» went from 1 to 5.
- «Обучение в Urpaq платное?» went from a refusal to 5.

Worse answers. In both cases all 5 context chunks came from the correct lesson:
- **Background music volume.** The answer gives the right 30% but is shorter and omits "quieter than
  the effects". This is generation brevity, not retrieval.
- **Number of testers.** The answer says "three people", as the homework says, and adds the lesson's
  pass minimum: "at least one tester and one change". The judge read that as a contradiction. This is
  a strictness error of the judge, and a reminder that an LLM judge also needs spot checks by the SME.

**Conclusion.** The answer-level metrics move in the same direction as CP@5 and Acc@1. The course's
assumption, "right chunks on top + no noise chunks → good answer", holds for this system. The Recall@5
drop does not show up as worse answers: false refusals fell, and fact recall grew in every language.

### 7.4 Live demo found a bug: tie in the named-lesson prior (Run 3)

While recording the demo on 14 Dec, the live app with `v4_graph_tuned` answered «Что задают на дом в 9
уроке гейм дева?» with "not found". The benchmark had scored this question 5/5.

**Cause.** The "Lesson graph" panel showed web/18 and gamedev/9 with the **same score, 1.024**.
- In the live chat the LLM rewrite came out slightly different from the cached one (temperature 0.2).
  With that rewrite, search returned no chunk of lesson 9.
- The named-lesson prior adds the best lesson's score, so lesson 9 only **tied** with the best lesson,
  and the tie went to the lesson inserted first, web/18.

**Fix.** The prior is now `best + 1e-6`, so the lesson named in the question always wins.
`tests/test_module4.py::test_named_lesson_wins_even_without_search_evidence` reproduces the case. It
fails before the fix and passes after it.

**Re-measurement, Run 3** (same cached rewrites):
- the numbers are identical to Run 2 in every cell, and per-question results are identical for all
  122 questions;
- no benchmark question hit the tie, so the headline result is unaffected;
- the regression test now guards the case.

**Live re-check after the fix.**
- Fixed: gamedev/9 is now the top lesson in the Lesson-graph panel.
- Not fixed: with that live rewrite, the answer was still "not found".
  - Search found no chunk of lesson 9 itself, so its chunks were fetched through the lesson relation
    by similarity, and the homework section was evidently not among them.
  - The section parser knows «домашн / дз / үй тапсырма / homework», but not the everyday phrase
    «задают на дом», so the homework-section preference did not switch on.
  - With «Какое домашнее задание в 9 уроке…» the section filter works.
- In the second live session (20:47, used in the demo video):
  - with the wording «Какое домашнее задание…» and the Kazakh bug question, v4 answered correctly;
  - the English question "How do I stop the player from losing all three lives at once?" returned
    "not found", although the cached benchmark run scored it 5/5.
  - This is more evidence that the live variability of the rewrite matters and must be measured
    (section 8).
- This is a second limitation found only by live use. It is documented as an expected-failure test
  (`test_everyday_homework_phrase_is_recognised`) and as a next step: more homework phrasings, and
  fetch the asked section even when a lesson was chosen only by the prior.

**Lesson learned.**
- Caching the rewrites makes runs reproducible, but it hides the variability of the rewrite that real
  users see.
- Next step: measure the run-to-run fluctuation with several fresh rewrites per question, or use
  temperature 0 for the rewrite call.

## 8. Conclusions

1. **Task criterion met.** The target metric CP@5 grew by **+43%** on the held-out test split. The 95%
   bootstrap interval is [+28%, +58%], well above zero, so the gain is larger than question-sampling
   noise. Retrieval runs are bit-for-bit reproducible: three repeated runs gave identical results.
2. **The improvement is qualitative.** It is not a parameter tweak:
   - **cross-lingual query rewriting:** one call gives the same query in the language of the documents;
   - **a lesson graph:** RU and KK chunks of one lesson form one node, TOC rows link to lessons, a named
     lesson is a prior;
   - **rank-weighted evidence;**
   - **an adaptive, lesson-coherent context.**
3. **Requirement view.**
   - *Quality & Accuracy:* acceptable answers went from 69% to 84%, noise was halved, false refusals
     went from 12% to 3%.
   - *Multilanguage:* Kazakh fact recall went from 0.71 to 0.90, English from 0.62 to 0.75, and Kazakh
     typed without special letters from Acc@1 0.10 to 0.50.
   - *Cost:* still 1 rewrite + 1 answer call, about 20 ms more retrieval.
   - *Portability:* the golden sets and scripts re-check quality after any model or provider change.
4. **What did not work, and what was learned.**
   - **Plain hybrid search** hurt English questions: keyword search needs queries in the documents'
     language.
   - **The first lesson graph** summed nearly flat RRF scores and favoured hub lessons.
   - **Dev and test disagreed strongly in v3** (+62% vs −2%): 30 dev questions are too few to decide.
   - **The Module 3 rewrite** actually *lowered* Acc@1 (0.79 → 0.71). A harder test set was needed to
     see it.
5. **Open issues and next steps.**
   - **Recall@5 −0.08:** keep a runner-up slot (dev: Recall@5 0.90 at CP@5 0.68), or pass 6 chunks
     when unsure.
   - **Out-of-scope gate:** only 5/10 refused. Replace the fixed similarity threshold with LLM intent
     routing, which can share the existing rewrite call.
   - **Kazakh lesson numbers in a declined form** («5-сабағында»: before a suffix «сабақ» becomes
     «сабағ-») are not recognised. The unit tests found this, and it explains the only lesson-number
     miss of v4 (b117). Fix: add the «сабағ» stem to the lesson-word pattern, then re-measure.
   - **Kazakh without special letters** is still the weakest type (0.50). Next: normalise the query
     before the vector search too, and add Kazakh queries to the rewrite.
   - **Evaluation:** grow the answer set beyond 32 questions. Before the next model change, put a
     sample of the judge's scores in front of mentors, as in the course's "work with SME" process.
   - **Data readiness:** add the 4th Urpaq track and a Kazakh Game Dev guide.

---

## Measurement log (auto-generated)

<!-- New runs are appended below by `python -m urpaq_rag.benchmark` and `python -m urpaq_rag.answer_eval`. Do not edit by hand. -->

### Run 2026-12-14 07:45 — Run 1

Commit `9e3c117` · embeddings `intfloat/multilingual-e5-small` · rewrite LLM `openai/gpt-oss-120b` (cached) · top-k 5 · 122 answerable questions (dev 30 / test 92) + 10 out-of-scope.

**Test split, rewrite ON**

| System | Acc@1 | CP@5 | Recall@5 | MRR@10 | Recall@10 | ms/query |
|---|---|---|---|---|---|---|
| baseline | 0.71 | 0.55 | 0.91 | 0.78 | 0.92 | 66 |
| v1_hybrid | 0.66 | 0.55 | 0.89 | 0.75 | 0.91 | 71 |
| v2_crosslingual | 0.74 | 0.60 | 0.95 | 0.81 | 0.98 | 86 |
| v3_lesson_graph | 0.70 | 0.50 | 0.87 | 0.75 | 0.97 | 84 |

Change vs baseline (rewrite ON), relative, with 95% bootstrap CI:

| System | Acc@1 test | Acc@1 dev | CP@5 test | CP@5 dev |
|---|---|---|---|---|
| v1_hybrid | -6% [-17%, +7%] | +12% [-15%, +54%] | +0% [-7%, +9%] | +1% [-15%, +20%] |
| v2_crosslingual | +5% [-8%, +20%] | +31% [+0%, +92%] | +8% [-0%, +18%] | +17% [+0%, +39%] |
| v3_lesson_graph | -2% [-16%, +15%] | +62% [+25%, +133%] | -10% [-18%, -1%] | +15% [-2%, +42%] |

Acc@1 by question type (dev + test, rewrite ON):

| System | direct | paraphrase | typo | kk | kk_plain | en | lesson_ref |
|---|---|---|---|---|---|---|---|
| baseline | 0.92 | 0.80 | 0.67 | 0.60 | 0.10 | 0.70 | 0.00 |
| v1_hybrid | 1.00 | 0.80 | 0.78 | 0.60 | 0.40 | 0.45 | 0.00 |
| v2_crosslingual | 0.96 | 0.84 | 0.89 | 0.73 | 0.50 | 0.64 | 0.00 |
| v3_lesson_graph | 0.79 | 0.80 | 0.89 | 0.60 | 0.50 | 0.73 | 0.83 |

Questions per type: direct 24, paraphrase 25, typo 9, kk 15, kk_plain 10, en 33, lesson_ref 6

**Test split, rewrite OFF**

| System | Acc@1 | CP@5 | Recall@5 | MRR@10 | Recall@10 | ms/query |
|---|---|---|---|---|---|---|
| baseline | 0.79 | 0.62 | 0.93 | 0.84 | 0.95 | 29 |
| v1_hybrid | 0.76 | 0.62 | 0.90 | 0.82 | 0.96 | 31 |
| v2_crosslingual | 0.76 | 0.62 | 0.90 | 0.82 | 0.96 | 31 |
| v3_lesson_graph | 0.76 | 0.52 | 0.86 | 0.80 | 0.96 | 30 |

Change vs baseline (rewrite OFF), relative, with 95% bootstrap CI:

| System | Acc@1 test | Acc@1 dev | CP@5 test | CP@5 dev |
|---|---|---|---|---|
| v1_hybrid | -4% [-13%, +4%] | +6% [-11%, +29%] | -0% [-7%, +6%] | +4% [-8%, +18%] |
| v2_crosslingual | -4% [-13%, +4%] | +6% [-11%, +29%] | -0% [-7%, +6%] | +4% [-8%, +18%] |
| v3_lesson_graph | -4% [-14%, +6%] | +28% [+6%, +64%] | -17% [-23%, -10%] | +3% [-14%, +30%] |

Acc@1 by question type (dev + test, rewrite OFF):

| System | direct | paraphrase | typo | kk | kk_plain | en | lesson_ref |
|---|---|---|---|---|---|---|---|
| baseline | 1.00 | 0.84 | 1.00 | 0.67 | 0.30 | 0.70 | 0.17 |
| v1_hybrid | 1.00 | 0.88 | 0.89 | 0.67 | 0.50 | 0.58 | 0.17 |
| v2_crosslingual | 1.00 | 0.88 | 0.89 | 0.67 | 0.50 | 0.58 | 0.17 |
| v3_lesson_graph | 0.92 | 0.84 | 1.00 | 0.53 | 0.50 | 0.70 | 0.83 |

Questions per type: direct 24, paraphrase 25, typo 9, kk 15, kk_plain 10, en 33, lesson_ref 6

Out-of-scope gate (vector similarity < 0.81, same for every system): refused 5/10 out-of-scope questions, false refusals 8/122 answerable questions.

_The same command was run twice more (10:26 and 12:20 UTC, commits `575017b`, `cfbcf34`): **identical numbers in every cell**. Retrieval is deterministic and the LLM rewrites are cached, so the remaining uncertainty is only the choice of questions, which the bootstrap intervals cover. Per-question results of all three runs are in `data/eval/results/bench_20261214_*.json`._

### Tuning on dev 2026-12-14 12:25 (`python -m urpaq_rag.tune`)

Commit `18c1c0d` · 30 dev questions · rewrite ON · rule: max CP@5 subject to Recall@5 ≥ baseline − 0.03 and Acc@1 ≥ baseline.

| Config | Acc@1 | CP@5 | Recall@5 | MRR@10 | passes guards |
|---|---|---|---|---|---|
| baseline | 0.53 | 0.47 | 0.83 | 0.64 | reference |
| v2_crosslingual | 0.70 | 0.55 | 0.90 | 0.77 | reference |
| v3_lesson_graph | 0.87 | 0.55 | 0.93 | 0.88 | reference |
| agg=rank, R=None, slots=(3, 2), confident=(5,) | 0.77 | 0.53 | 0.90 | 0.80 | yes |
| agg=rank, R=None, slots=(3, 2), confident=(4,) | 0.77 | 0.53 | 0.90 | 0.80 | yes |
| agg=rank, R=None, slots=(4, 1), confident=(5,) | 0.77 | 0.65 | 0.90 | 0.80 | yes |
| agg=rank, R=None, slots=(4, 1), confident=(4,) | 0.77 | 0.65 | 0.90 | 0.80 | yes |
| agg=rank, R=3.0, slots=(3, 2), confident=(5,) | 0.77 | 0.70 | 0.90 | 0.80 | yes |
| agg=rank, R=3.0, slots=(3, 2), confident=(4,) | 0.77 | 0.64 | 0.90 | 0.80 | yes |
| agg=rank, R=3.0, slots=(4, 1), confident=(5,) | 0.77 | 0.73 | 0.90 | 0.80 | yes |
| agg=rank, R=3.0, slots=(4, 1), confident=(4,) | 0.77 | 0.67 | 0.90 | 0.80 | yes |
| agg=rank, R=2.0, slots=(3, 2), confident=(5,) | 0.77 | 0.75 | 0.87 | 0.80 | yes |
| agg=rank, R=2.0, slots=(3, 2), confident=(4,) | 0.77 | 0.67 | 0.90 | 0.80 | yes |
| agg=rank, R=2.0, slots=(4, 1), confident=(5,) | 0.77 | 0.76 | 0.87 | 0.80 | yes |
| agg=rank, R=2.0, slots=(4, 1), confident=(4,) | 0.77 | 0.67 | 0.90 | 0.80 | yes |
| agg=rank, R=1.5, slots=(3, 2), confident=(5,) **← chosen** | 0.77 | 0.78 | 0.87 | 0.80 | yes |
| agg=rank, R=1.5, slots=(3, 2), confident=(4,) | 0.77 | 0.68 | 0.90 | 0.80 | yes |
| agg=rank, R=1.5, slots=(4, 1), confident=(5,) | 0.77 | 0.77 | 0.87 | 0.80 | yes |
| agg=rank, R=1.5, slots=(4, 1), confident=(4,) | 0.77 | 0.67 | 0.90 | 0.80 | yes |
| agg=rank, R=1.2, slots=(3, 2), confident=(5,) | 0.77 | 0.75 | 0.80 | 0.80 | no |
| agg=rank, R=1.2, slots=(3, 2), confident=(4,) | 0.77 | 0.67 | 0.90 | 0.80 | yes |
| agg=rank, R=1.2, slots=(4, 1), confident=(5,) | 0.77 | 0.76 | 0.80 | 0.79 | no |
| agg=rank, R=1.2, slots=(4, 1), confident=(4,) | 0.77 | 0.67 | 0.90 | 0.80 | yes |

### Run 2026-12-14 12:26 — Run 2: tuned lesson graph

Commit `18c1c0d` · embeddings `intfloat/multilingual-e5-small` · rewrite LLM `openai/gpt-oss-120b` (cached) · top-k 5 · 122 answerable questions (dev 30 / test 92) + 10 out-of-scope.

**Test split, rewrite ON**

| System | Acc@1 | CP@5 | Recall@5 | MRR@10 | Recall@10 | ms/query |
|---|---|---|---|---|---|---|
| baseline | 0.71 | 0.55 | 0.91 | 0.78 | 0.92 | 68 |
| v1_hybrid | 0.66 | 0.55 | 0.89 | 0.75 | 0.91 | 71 |
| v2_crosslingual | 0.74 | 0.60 | 0.95 | 0.81 | 0.98 | 89 |
| v3_lesson_graph | 0.70 | 0.50 | 0.87 | 0.75 | 0.97 | 86 |
| v4_graph_tuned | 0.79 | 0.78 | 0.83 | 0.82 | 0.97 | 86 |

Change vs baseline (rewrite ON), relative, with 95% bootstrap CI:

| System | Acc@1 test | Acc@1 dev | CP@5 test | CP@5 dev |
|---|---|---|---|---|
| v1_hybrid | -6% [-17%, +7%] | +12% [-15%, +54%] | +0% [-7%, +9%] | +1% [-15%, +20%] |
| v2_crosslingual | +5% [-8%, +20%] | +31% [+0%, +92%] | +8% [-0%, +18%] | +17% [+0%, +39%] |
| v3_lesson_graph | -2% [-16%, +15%] | +62% [+25%, +133%] | -10% [-18%, -1%] | +15% [-2%, +42%] |
| v4_graph_tuned | +12% [-1%, +31%] | +44% [+5%, +118%] | +43% [+28%, +58%] | +65% [+37%, +105%] |

Acc@1 by question type (dev + test, rewrite ON):

| System | direct | paraphrase | typo | kk | kk_plain | en | lesson_ref |
|---|---|---|---|---|---|---|---|
| baseline | 0.92 | 0.80 | 0.67 | 0.60 | 0.10 | 0.70 | 0.00 |
| v1_hybrid | 1.00 | 0.80 | 0.78 | 0.60 | 0.40 | 0.45 | 0.00 |
| v2_crosslingual | 0.96 | 0.84 | 0.89 | 0.73 | 0.50 | 0.64 | 0.00 |
| v3_lesson_graph | 0.79 | 0.80 | 0.89 | 0.60 | 0.50 | 0.73 | 0.83 |
| v4_graph_tuned | 0.96 | 0.84 | 1.00 | 0.73 | 0.50 | 0.67 | 0.83 |

Questions per type: direct 24, paraphrase 25, typo 9, kk 15, kk_plain 10, en 33, lesson_ref 6

**Test split, rewrite OFF**

| System | Acc@1 | CP@5 | Recall@5 | MRR@10 | Recall@10 | ms/query |
|---|---|---|---|---|---|---|
| baseline | 0.79 | 0.62 | 0.93 | 0.84 | 0.95 | 30 |
| v1_hybrid | 0.76 | 0.62 | 0.90 | 0.82 | 0.96 | 33 |
| v2_crosslingual | 0.76 | 0.62 | 0.90 | 0.82 | 0.96 | 33 |
| v3_lesson_graph | 0.76 | 0.52 | 0.86 | 0.80 | 0.96 | 32 |
| v4_graph_tuned | 0.79 | 0.77 | 0.80 | 0.82 | 0.95 | 32 |

Change vs baseline (rewrite OFF), relative, with 95% bootstrap CI:

| System | Acc@1 test | Acc@1 dev | CP@5 test | CP@5 dev |
|---|---|---|---|---|
| v1_hybrid | -4% [-13%, +4%] | +6% [-11%, +29%] | -0% [-7%, +6%] | +4% [-8%, +18%] |
| v2_crosslingual | -4% [-13%, +4%] | +6% [-11%, +29%] | -0% [-7%, +6%] | +4% [-8%, +18%] |
| v3_lesson_graph | -4% [-14%, +6%] | +28% [+6%, +64%] | -17% [-23%, -10%] | +3% [-14%, +30%] |
| v4_graph_tuned | +0% [-9%, +10%] | +17% [-5%, +50%] | +24% [+13%, +36%] | +45% [+19%, +80%] |

Acc@1 by question type (dev + test, rewrite OFF):

| System | direct | paraphrase | typo | kk | kk_plain | en | lesson_ref |
|---|---|---|---|---|---|---|---|
| baseline | 1.00 | 0.84 | 1.00 | 0.67 | 0.30 | 0.70 | 0.17 |
| v1_hybrid | 1.00 | 0.88 | 0.89 | 0.67 | 0.50 | 0.58 | 0.17 |
| v2_crosslingual | 1.00 | 0.88 | 0.89 | 0.67 | 0.50 | 0.58 | 0.17 |
| v3_lesson_graph | 0.92 | 0.84 | 1.00 | 0.53 | 0.50 | 0.70 | 0.83 |
| v4_graph_tuned | 1.00 | 0.88 | 1.00 | 0.67 | 0.50 | 0.58 | 0.83 |

Questions per type: direct 24, paraphrase 25, typo 9, kk 15, kk_plain 10, en 33, lesson_ref 6

Out-of-scope gate (vector similarity < 0.81, same for every system): refused 5/10 out-of-scope questions, false refusals 8/122 answerable questions.


### Answer evaluation 2026-12-14 12:47 — Answer evaluation

Commit `18c1c0d` · answers by `openai/gpt-oss-120b` · judge `openai/gpt-oss-20b` · 32 test questions with SME key facts (`data/eval/answer_set.jsonl`).

| Metric | baseline | v4_graph_tuned |
|---|---|---|
| Key-fact recall | 0.69 | 0.88 |
| SME score (0-5) | 3.72 | 4.50 |
| Acceptable (score ≥ 4) | 0.69 | 0.84 |
| Noise | 0.12 | 0.06 |
| Right language | 1.00 | 0.97 |
| False refusals | 0.12 | 0.03 |

Change vs baseline (relative, 95% paired-bootstrap CI):

- v4_graph_tuned, Key-fact recall: +27% [+4%, +66%]
- v4_graph_tuned, SME score (0-5): +21% [+4%, +47%]

Key-fact recall by question language:

| Group | n | baseline | v4_graph_tuned |
|---|---|---|---|
| RU (direct, paraphrase, typo, lesson_ref) | 16 | 0.72 | 0.94 |
| KK (kk, kk_plain) | 8 | 0.71 | 0.90 |
| EN | 8 | 0.62 | 0.75 |


### Run 2026-12-14 15:41 — Run 3: tie-break fix

Commit `c9fc37f` · embeddings `intfloat/multilingual-e5-small` · rewrite LLM `openai/gpt-oss-120b` (cached) · top-k 5 · 122 answerable questions (dev 30 / test 92) + 10 out-of-scope.

**Test split, rewrite ON**

| System | Acc@1 | CP@5 | Recall@5 | MRR@10 | Recall@10 | ms/query |
|---|---|---|---|---|---|---|
| baseline | 0.71 | 0.55 | 0.91 | 0.78 | 0.92 | 112 |
| v2_crosslingual | 0.74 | 0.60 | 0.95 | 0.81 | 0.98 | 89 |
| v4_graph_tuned | 0.79 | 0.78 | 0.83 | 0.82 | 0.97 | 84 |

Change vs baseline (rewrite ON), relative, with 95% bootstrap CI:

| System | Acc@1 test | Acc@1 dev | CP@5 test | CP@5 dev |
|---|---|---|---|---|
| v2_crosslingual | +5% [-8%, +20%] | +31% [+0%, +92%] | +8% [-0%, +18%] | +17% [+0%, +39%] |
| v4_graph_tuned | +12% [-1%, +31%] | +44% [+5%, +118%] | +43% [+28%, +58%] | +65% [+37%, +105%] |

Acc@1 by question type (dev + test, rewrite ON):

| System | direct | paraphrase | typo | kk | kk_plain | en | lesson_ref |
|---|---|---|---|---|---|---|---|
| baseline | 0.92 | 0.80 | 0.67 | 0.60 | 0.10 | 0.70 | 0.00 |
| v2_crosslingual | 0.96 | 0.84 | 0.89 | 0.73 | 0.50 | 0.64 | 0.00 |
| v4_graph_tuned | 0.96 | 0.84 | 1.00 | 0.73 | 0.50 | 0.67 | 0.83 |

Questions per type: direct 24, paraphrase 25, typo 9, kk 15, kk_plain 10, en 33, lesson_ref 6

**Test split, rewrite OFF**

| System | Acc@1 | CP@5 | Recall@5 | MRR@10 | Recall@10 | ms/query |
|---|---|---|---|---|---|---|
| baseline | 0.79 | 0.62 | 0.93 | 0.84 | 0.95 | 29 |
| v2_crosslingual | 0.76 | 0.62 | 0.90 | 0.82 | 0.96 | 36 |
| v4_graph_tuned | 0.79 | 0.77 | 0.80 | 0.82 | 0.95 | 31 |

Change vs baseline (rewrite OFF), relative, with 95% bootstrap CI:

| System | Acc@1 test | Acc@1 dev | CP@5 test | CP@5 dev |
|---|---|---|---|---|
| v2_crosslingual | -4% [-13%, +4%] | +6% [-11%, +29%] | -0% [-7%, +6%] | +4% [-8%, +18%] |
| v4_graph_tuned | +0% [-9%, +10%] | +17% [-5%, +50%] | +24% [+13%, +36%] | +45% [+19%, +80%] |

Acc@1 by question type (dev + test, rewrite OFF):

| System | direct | paraphrase | typo | kk | kk_plain | en | lesson_ref |
|---|---|---|---|---|---|---|---|
| baseline | 1.00 | 0.84 | 1.00 | 0.67 | 0.30 | 0.70 | 0.17 |
| v2_crosslingual | 1.00 | 0.88 | 0.89 | 0.67 | 0.50 | 0.58 | 0.17 |
| v4_graph_tuned | 1.00 | 0.88 | 1.00 | 0.67 | 0.50 | 0.58 | 0.83 |

Questions per type: direct 24, paraphrase 25, typo 9, kk 15, kk_plain 10, en 33, lesson_ref 6

Out-of-scope gate (vector similarity < 0.81, same for every system): refused 5/10 out-of-scope questions, false refusals 8/122 answerable questions.

