"""Retrieval strategies for Module 4 (Advanced RAG). Each one is a named "system" that the
benchmark can measure and the app can switch to.

baseline          Module 3 as submitted: vector search (+ LLM query expansion) + metadata filters.
v1_hybrid         + BM25 keyword search fused with vector search (Reciprocal Rank Fusion).
v2_crosslingual   + the query rewrite also gives a RUSSIAN search query (the guides are in Russian
                    and Kazakh, Game Dev only in Russian), searched together with the original.
v3_lesson_graph   + a small knowledge graph of the guides: chunk -> lesson (RU and KK versions are
                    one lesson node), table-of-contents row -> lesson. Lessons collect evidence from
                    all their chunks, the best lesson is chosen, and its chunks fill the context.
v4_graph_tuned    the lesson graph after the Run 1 error analysis: lesson evidence is weighted by RANK
                    (1/rank), not by the flat RRF score, so "hub" lessons (final projects, AI-tools
                    lessons) can no longer win only by having many weak matches; and the context is
                    adaptive: when the best lesson clearly wins (score ratio >= R), all 5 chunks come
                    from it, otherwise 3 + 2 from the two best lessons. R is tuned on the dev split
                    (python -m urpaq_rag.tune -> data/eval/tuned_params.json).
v5_rerank         + a multilingual cross-encoder re-scores the candidates before the graph step (optional).

Every strategy returns hits plus a debug dict (shown in the app and saved by the benchmark).
"""
from __future__ import annotations

import math
import re
import json
from collections import defaultdict
from dataclasses import dataclass, field, replace
from pathlib import Path

from .lexical import BM25Index, normalize, tokenize
from .vector_store import SearchHit


@dataclass(frozen=True)
class RetrievalConfig:
    name: str
    hybrid: bool = False         # add BM25 results to vector results (RRF)
    crosslingual: bool = False   # extra Russian search query from the LLM rewrite
    lesson_graph: bool = False   # lesson-level evidence aggregation + neighbour expansion
    toc_links: bool = True       # graph edges from track overview tables to lessons
    rerank: bool = False         # cross-encoder re-scoring of candidates
    candidates: int = 30         # how many hits each search list contributes
    rrf_k: int = 60              # standard RRF constant
    bm25_weight: float = 1.0     # weight of keyword lists in the fusion
    lesson_slots: tuple[int, ...] = (3, 2)   # context chunks from the 1st and 2nd best lesson
    evidence_decay: float = 0.5  # lesson score = s1 + 0.5*s2 + 0.25*s3
    toc_weight: float = 0.6      # share of an overview row's score passed to its lesson
    confident_ratio: float | None = None  # best lesson >= ratio x second -> whole context from it
    confident_slots: tuple[int, ...] = (5,)
    aggregation: str = "flat"    # "flat": RRF score / top score; "rank": 1 / rank in the fused list
    description: str = ""


SYSTEMS: dict[str, RetrievalConfig] = {
    "baseline": RetrievalConfig("baseline", description="Module 3: vector search + metadata filters"),
    "v1_hybrid": RetrievalConfig("v1_hybrid", hybrid=True, description="+ BM25 hybrid search (RRF)"),
    "v2_crosslingual": RetrievalConfig("v2_crosslingual", hybrid=True, crosslingual=True,
                                       description="+ Russian search query from the rewrite"),
    "v3_lesson_graph": RetrievalConfig("v3_lesson_graph", hybrid=True, crosslingual=True, lesson_graph=True,
                                       description="+ lesson graph: evidence aggregation, TOC links"),
}

TUNED_PARAMS = Path(__file__).resolve().parents[1] / "data" / "eval" / "tuned_params.json"
TUNABLE = ("aggregation", "confident_ratio", "lesson_slots", "confident_slots", "evidence_decay", "toc_weight")


def _tuned_graph() -> RetrievalConfig:
    """v4: defaults chosen before tuning, overridden by the dev-split tuning result if it exists."""
    cfg = RetrievalConfig("v4_graph_tuned", hybrid=True, crosslingual=True, lesson_graph=True,
                          aggregation="rank", confident_ratio=2.0,
                          description="+ rank-weighted lesson evidence, adaptive context (tuned on dev)")
    if TUNED_PARAMS.exists():
        params = json.loads(TUNED_PARAMS.read_text(encoding="utf-8")).get("params", {})
        params = {k: (tuple(v) if isinstance(v, list) else v) for k, v in params.items() if k in TUNABLE}
        cfg = replace(cfg, **params)
    return cfg


SYSTEMS["v4_graph_tuned"] = _tuned_graph()
SYSTEMS["v5_rerank"] = replace(SYSTEMS["v4_graph_tuned"], name="v5_rerank", rerank=True,
                               description="+ cross-encoder re-ranking (optional)")
DEFAULT_SYSTEM = "v4_graph_tuned"


def lesson_key(hit: SearchHit) -> tuple[str, int]:
    return hit.metadata.get("track"), int(hit.metadata.get("lesson") or 0)


@dataclass
class RetrievalOutput:
    hits: list[SearchHit]
    debug: dict = field(default_factory=dict)


class Retriever:
    def __init__(self, pipeline, config: RetrievalConfig):
        self.p = pipeline
        self.cfg = config
        self._bm25: BM25Index | None = None
        self._toc: dict[str, list[tuple[int, set[str]]]] | None = None
        self._reranker = None

    # ---- lazy resources -------------------------------------------------------
    @property
    def bm25(self) -> BM25Index:
        if self._bm25 is None:
            self._bm25 = BM25Index.from_jsonl(self.p.settings.processed_data_dir / "chunks.jsonl")
        return self._bm25

    @property
    def toc(self) -> dict[str, list[tuple[int, set[str]]]]:
        """overview chunk id -> [(lesson number, tokens of its table-of-contents row)]."""
        if self._toc is None:
            self._toc = build_toc_links(self.bm25)
        return self._toc

    @property
    def reranker(self):
        if self._reranker is None:
            from sentence_transformers import CrossEncoder  # heavy import, only for v4

            self._reranker = CrossEncoder(self.p.settings.rerank_model, max_length=384)
        return self._reranker

    # ---- main entry -------------------------------------------------------------
    def retrieve(self, question: str, queries: list[str], top_k: int, min_score: float | None = None,
                 langs: list[str] | None = None, tracks: list[str] | None = None) -> RetrievalOutput:
        if self.cfg.name == "baseline":
            hits = self.p.smart_retrieve(question, queries[0], top_k=top_k, min_score=min_score,
                                         langs=langs, tracks=tracks)
            return RetrievalOutput(hits, {"queries": queries[:1]})

        fused, debug = self._fused_candidates(queries, langs, tracks)
        if self.cfg.rerank and fused:
            fused = self._rerank(question, queries, fused)
            debug["reranked"] = True
        if self.cfg.lesson_graph:
            hits, graph_debug = self._lesson_graph(question, queries, fused, top_k, langs, tracks)
            debug.update(graph_debug)
            return RetrievalOutput(hits, debug)

        general = [hit for hit, _ in fused[:top_k]]
        extras = self.p.metadata_extras(question, queries[0], langs=langs, tracks=tracks)
        return RetrievalOutput(merge_with_extras(general, extras, top_k), debug)

    # ---- step 1: candidates from several queries x (vector, BM25), fused with RRF ----
    def _fused_candidates(self, queries: list[str], langs, tracks):
        lists: list[tuple[str, list[SearchHit], float]] = []
        for i, query in enumerate(queries):
            vector = self.p.embedder.embed_query(query)
            dense = self.p.store.search(vector, top_k=self.cfg.candidates, min_score=0.0,
                                        langs=langs, tracks=tracks)
            lists.append((f"dense:q{i}", dense, 1.0))
            if self.cfg.hybrid:
                lexical = self.bm25.search(query, top_k=self.cfg.candidates, langs=langs, tracks=tracks)
                lists.append((f"bm25:q{i}", lexical, self.cfg.bm25_weight))
        scores: dict[str, float] = defaultdict(float)
        best_hit: dict[str, SearchHit] = {}
        for _, hits, weight in lists:
            for rank, hit in enumerate(hits, start=1):
                cid = hit.metadata.get("chunk_id")
                scores[cid] += weight / (self.cfg.rrf_k + rank)
                # keep the version with the cosine similarity (dense) for display
                if cid not in best_hit or (best_hit[cid].score > 1.0 >= hit.score):
                    best_hit[cid] = hit
        ranked = sorted(scores, key=lambda c: -scores[c])
        fused = [(best_hit[c], scores[c]) for c in ranked]
        for hit, s in fused:
            hit.metadata["fusion_score"] = round(s, 5)
        return fused, {"queries": queries, "lists": [name for name, _, _ in lists]}

    # ---- optional: cross-encoder ---------------------------------------------------
    def _rerank(self, question: str, queries: list[str], fused, depth: int = 20):
        head, tail = fused[:depth], fused[depth:]
        query = queries[-1] if self.cfg.crosslingual and len(queries) > 1 else question
        pairs = [(query, hit.text[:1200]) for hit, _ in head]
        raw = self.reranker.predict(pairs)
        rescored = [(hit, 1 / (1 + math.exp(-float(s)))) for (hit, _), s in zip(head, raw)]
        rescored.sort(key=lambda x: -x[1])
        low = min((s for _, s in rescored), default=0.0)
        # tail keeps its order, below the re-ranked head
        tail = [(hit, low * 0.5 * (1 - i / max(1, len(tail)))) for i, (hit, _) in enumerate(tail)]
        return rescored + tail

    # ---- step 2: lesson graph ------------------------------------------------------
    def _lesson_graph(self, question: str, queries: list[str], fused, top_k: int, langs, tracks):
        from .rag import extract_filters, extract_sections  # local import: rag imports this module

        if not fused:
            return [], {}
        if self.cfg.aggregation == "rank":
            # evidence of a chunk = 1 / its rank in the fused list (1, 0.5, 0.33, ...):
            # RRF scores are almost flat (rank 1 and rank 10 differ by ~15%), so summing them
            # rewarded lessons with MANY weak matches over the lesson with the best match
            cands = [(hit, 1.0 / rank) for rank, (hit, _) in enumerate(fused, start=1)]
        else:
            top = fused[0][1] or 1.0
            cands = [(hit, s / top) for hit, s in fused]

        # 2a. evidence per lesson node (track, lesson); RU and KK chunks fall into one node
        per_lesson: dict[tuple[str, int], list[tuple[SearchHit, float]]] = defaultdict(list)
        for hit, s in cands:
            per_lesson[lesson_key(hit)].append((hit, s))
        scores: dict[tuple[str, int], float] = {}
        for key, items in per_lesson.items():
            ordered = sorted((s for _, s in items), reverse=True)[:3]
            scores[key] = sum(s * self.cfg.evidence_decay ** i for i, s in enumerate(ordered))

        # 2b. table-of-contents edges: an overview chunk that matched because it lists a lesson
        #     ("9 Звук и музыка: четыре звука, громкость фона") passes part of its score to that lesson
        toc_votes = {}
        if self.cfg.toc_links:
            q_tokens = set()
            for query in queries:
                q_tokens |= set(tokenize(query))
            for hit, s in cands[:15]:
                if lesson_key(hit)[1] != 0:
                    continue
                rows = self.toc.get(hit.metadata.get("chunk_id"), [])
                overlaps = [(len(q_tokens & row), n) for n, row in rows]
                best = max((o for o, _ in overlaps), default=0)
                if best >= 2:
                    for o, n in overlaps:
                        if o == best:
                            key = (hit.metadata.get("track"), n)
                            vote = self.cfg.toc_weight * s
                            scores[key] = scores.get(key, 0.0) + vote
                            toc_votes[f"{key[0]}/{n}"] = round(toc_votes.get(f"{key[0]}/{n}", 0) + vote, 3)

        # 2c. priors from the question itself (Module 3 self-querying): a named lesson / track
        named_tracks, lesson = extract_filters(question)
        if tracks:
            named_tracks = [t for t in named_tracks if t in tracks]
        best_score = max(scores.values(), default=1.0)
        if lesson is not None:
            for t in (named_tracks or tracks or ["web", "gamedev", "ai-creativity"]):
                # "+ best_score + 1e-6", not "+ best_score": when search found no chunk of the named
                # lesson, the prior only TIED the best lesson and the tie went to the other lesson
                # (found in the live demo on 14 Dec, see REPORT 7.4)
                scores[(t, lesson)] = scores.get((t, lesson), 0.0) + best_score + 1e-6
        elif named_tracks:
            for key in list(scores):
                if key[0] in named_tracks:
                    scores[key] *= 1.25

        ranked = sorted(scores, key=lambda k: -scores[k])

        # 2d. context: best chunks of the best lessons; neighbours fetched by the lesson relation
        #     when the candidates hold too few chunks of a chosen lesson
        vector = self.p.embedder.embed_query(queries[-1] if len(queries) > 1 else queries[0])
        out: list[SearchHit] = []
        seen: set[str] = set()

        def add(hit: SearchHit) -> None:
            cid = hit.metadata.get("chunk_id")
            if cid not in seen and len(out) < top_k:
                seen.add(cid)
                out.append(hit)

        slots = self.cfg.lesson_slots
        if (self.cfg.confident_ratio and len(ranked) > 1
                and scores[ranked[0]] >= self.cfg.confident_ratio * scores[ranked[1]]):
            slots = self.cfg.confident_slots  # one lesson clearly wins: context from that lesson
        sections = extract_sections(question)  # "домашняя работа", "тест", "конспект"...
        for rank_i, (slot, key) in enumerate(zip(slots, ranked)):
            own = [h for h, _ in sorted(per_lesson.get(key, []), key=lambda x: -x[1])]
            if rank_i == 0 and sections and key[1] != 0:
                # the asked-for section of the best lesson goes first (Module 3 section filter)
                wanted = self.p.store.search(vector, top_k=2, min_score=0.0, langs=langs, tracks=[key[0]],
                                             lessons=[key[1]], section_types=sections)
                wanted_ids = {h.metadata.get("chunk_id") for h in wanted}
                own = wanted + [h for h in own if h.metadata.get("chunk_id") not in wanted_ids]
            if len(own) < slot:
                more = self.p.store.search(vector, top_k=slot + 2, min_score=0.0, langs=langs,
                                           tracks=[key[0]], lessons=[key[1]])
                own += [h for h in more if h.metadata.get("chunk_id") not in {x.metadata.get("chunk_id") for x in own}]
            for hit in own[:slot]:
                add(hit)
        for hit, _ in cands:  # fill the rest with the best remaining candidates
            add(hit)

        debug = {
            "confident": slots != self.cfg.lesson_slots,
            "lesson_scores": [{"lesson": f"{t}/{n}", "score": round(scores[(t, n)], 3)} for t, n in ranked[:5]],
            "toc_votes": toc_votes,
            "named": {"tracks": named_tracks, "lesson": lesson},
        }
        return out, debug


def merge_with_extras(general: list[SearchHit], extras: list[SearchHit], top_k: int) -> list[SearchHit]:
    """Module 3 rule: keep the best search matches on top, use the tail slots for metadata-picked
    chunks that search missed (always keep at least 2 search matches)."""
    if not extras:
        return general[:top_k]
    general_ids = {h.metadata.get("chunk_id") for h in general}
    extra, seen = [], set()
    for hit in extras:
        key = hit.metadata.get("chunk_id")
        if key not in general_ids and key not in seen:
            seen.add(key)
            extra.append(hit)
    extra = extra[:max(1, top_k - 2)]
    return general[:top_k - len(extra)] + extra


_ROW_LEN = 220


def build_toc_links(index: BM25Index) -> dict[str, list[tuple[int, set[str]]]]:
    """Find the table-of-contents rows ("9 Звук и музыка Четыре обязательных звука...") inside the
    overview chunks and link each row to its lesson node."""
    first_words: dict[tuple[str, str], dict[int, str]] = defaultdict(dict)
    for doc in index.docs:
        m = doc.metadata
        if m.get("lesson"):
            title = normalize(m.get("lesson_title") or "")
            if title:
                first_words[(m["track"], m["lang"])][int(m["lesson"])] = title.split()[0]
    links: dict[str, list[tuple[int, set[str]]]] = {}
    for doc in index.docs:
        m = doc.metadata
        if m.get("lesson"):
            continue
        text = normalize(doc.text)
        starts = []
        for n, word in first_words.get((m["track"], m["lang"]), {}).items():
            match = re.search(rf"(?<!\d){n} {re.escape(word)}", text)
            if match:
                starts.append((match.start(), n))
        starts.sort()
        rows = []
        for i, (pos, n) in enumerate(starts):
            end = starts[i + 1][0] if i + 1 < len(starts) else pos + _ROW_LEN
            row_text = text[pos:min(end, pos + _ROW_LEN)]
            rows.append((n, set(tokenize(row_text))))
        if rows:
            links[doc.chunk_id] = rows
    return links


def create_retriever(pipeline, name: str) -> Retriever:
    if name not in SYSTEMS:
        raise ValueError(f"Unknown RETRIEVAL_MODE {name!r}; choose one of {', '.join(SYSTEMS)}")
    return Retriever(pipeline, SYSTEMS[name])
