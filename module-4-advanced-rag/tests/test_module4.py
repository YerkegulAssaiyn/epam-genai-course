"""Unit and integration tests for the Module 4 code. Run:  python -m pytest -q"""
from __future__ import annotations

import json
import math

import pytest

from urpaq_rag.answer_eval import parse_judgement
from urpaq_rag.benchmark import paired_bootstrap, score_question
from urpaq_rag.config import PROJECT_ROOT
from urpaq_rag.lexical import BM25, BM25Index, normalize, tokenize
from urpaq_rag.rag import detect_language, extract_filters, parse_expansion_v2
from urpaq_rag.retrieval import SYSTEMS, build_toc_links, lesson_key, merge_with_extras
from urpaq_rag.robustness import answer_language
from urpaq_rag.vector_store import SearchHit

EVAL = PROJECT_ROOT / "data" / "eval"


def hit(track: str, lesson: int, cid: str | None = None, score: float = 0.9) -> SearchHit:
    return SearchHit(score, "text", {"track": track, "lesson": lesson, "chunk_id": cid or f"{track}-{lesson}-{score}"})


# ---------- lexical search -------------------------------------------------------------
def test_kazakh_typed_without_special_letters_matches_the_guide():
    # Latin "i" and plain letters, as people type on phones
    assert normalize("бiрiншi сабак") == normalize("бірінші сабақ")
    assert tokenize("Ойынға дыбыс") == tokenize("ойынга дыбыс")


def test_tokenize_stems_and_drops_stopwords():
    assert tokenize("картинки картинку картинка") == ["карти"] * 3
    assert tokenize("как что how the") == []


def test_bm25_prefers_rare_matching_terms():
    bm = BM25([["padding", "margin", "блок"], ["цвет", "фон", "блок"], ["игра", "скретч"]])
    scores = bm.get_scores(["padding", "блок"])
    assert scores[0] > scores[1] > scores[2] == 0


def test_bm25_index_on_real_guides(chunks):
    index = BM25Index.from_jsonl(PROJECT_ROOT / "data" / "processed" / "chunks.jsonl")
    top = index.search("Google Fonts шрифт подключить", top_k=3)
    assert lesson_key(top[0]) == ("web", 4)
    only_gamedev = index.search("звук музыка громкость", top_k=5, tracks=["gamedev"])
    assert only_gamedev and all(h.metadata["track"] == "gamedev" for h in only_gamedev)


def test_toc_rows_link_overview_to_lessons():
    links = build_toc_links(BM25Index.from_jsonl(PROJECT_ROOT / "data" / "processed" / "chunks.jsonl"))
    lessons = {n for rows in links.values() for n, _ in rows}
    assert len(links) >= 10 and {1, 9, 18} <= lessons


# ---------- query understanding ----------------------------------------------------------
def test_parse_cross_lingual_rewrite():
    q, ru = parse_expansion_v2("Q: Scratch sound lesson\nRU: звук и музыка в Scratch, урок 9")
    assert q == "Scratch sound lesson" and ru.startswith("звук")
    q, ru = parse_expansion_v2("free text without the format")
    assert q == "free text without the format" and ru == ""


@pytest.mark.parametrize("question, tracks, lesson", [
    ("Что задают на дом в 9 уроке гейм дева?", ["gamedev"], 9),
    ("What is the homework in lesson 7 of the web track?", ["web"], 7),
    pytest.param("AI-шығармашылық 5-сабағында не істейміз?", ["ai-creativity"], 5, marks=pytest.mark.xfail(
        strict=True, reason="known limitation found by this test: in Kazakh «сабақ» becomes «сабағ-» before a "
                            "suffix, and the lesson-number pattern only knows «сабақ». This is the one lesson_ref "
                            "miss of v4 (b117). Not fixed after the measurements, so the reported numbers stay valid.")),
])
def test_named_track_and_lesson_are_extracted(question, tracks, lesson):
    found_tracks, found_lesson = extract_filters(question)
    assert found_lesson == lesson and set(tracks) <= set(found_tracks)


@pytest.mark.xfail(strict=True, reason="known limitation found in the live demo: «задают на дом» is not recognised "
                                      "as a homework request (only домашн/дз/үй тапсырма/homework). See REPORT 7.4.")
def test_everyday_homework_phrase_is_recognised():
    from urpaq_rag.rag import extract_sections
    assert "homework" in extract_sections("Что задают на дом в 9 уроке гейм дева?")


def test_homework_section_is_recognised():
    from urpaq_rag.rag import extract_sections
    assert "homework" in extract_sections("Какое домашнее задание в 9 уроке гейм дева?")
    assert "homework" in extract_sections("What is the homework in lesson 7 of the web track?")


def test_language_detection_handles_kazakh_without_letters():
    assert detect_language("Скретчте жау калай жасаймын?") == "kk"
    assert detect_language("Как сделать таблицу на сайте?") == "ru"
    assert detect_language("How do I add sound?") == "en"
    assert answer_language("Use the «Play» button sprite to start the game.") == "en"


# ---------- metrics ----------------------------------------------------------------------
def test_score_question_lesson_level_metrics():
    expected = {("web", 5)}
    top5 = [hit("web", 5), hit("web", 4), hit("web", 5), hit("gamedev", 2), hit("web", 0)]
    m = score_question(expected, top5, top5)
    assert m == {"acc1": 1.0, "cp5": 0.4, "r5": 1.0, "mrr10": 1.0, "r10": 1.0}
    miss = score_question(expected, [hit("web", 4)] * 5, [hit("web", 4)] * 9 + [hit("web", 5)])
    assert miss["acc1"] == 0 and miss["r5"] == 0 and math.isclose(miss["mrr10"], 0.1)


def test_paired_bootstrap_interval():
    same = [1.0, 0.0, 1.0, 1.0] * 10
    assert paired_bootstrap(same, same) == (0.0, 0.0)
    lo, hi = paired_bootstrap([0.5] * 40, [0.75] * 40)
    assert math.isclose(lo, 0.5) and math.isclose(hi, 0.5)
    assert all(math.isnan(x) for x in paired_bootstrap([0.0] * 5, [1.0] * 5))


def test_judge_output_parsing_is_robust():
    j = parse_judgement('Sure! {"facts": [true, false], "score": 7, "noise": true, "reason": "ok"} done', 3)
    assert j == {"facts": [True, False, False], "score": 5, "noise": True, "reason": "ok"}
    assert parse_judgement("no json at all", 2)["score"] == 0


def test_merge_keeps_at_least_two_search_hits():
    general = [hit("web", i, f"g{i}") for i in range(5)]
    extras = [hit("gamedev", 9, f"e{i}") for i in range(5)]
    merged = merge_with_extras(general, extras, 5)
    assert [h.metadata["chunk_id"] for h in merged] == ["g0", "g1", "e0", "e1", "e2"]


# ---------- data sets ----------------------------------------------------------------------
def test_benchmark_set_is_consistent(chunks):
    rows = [json.loads(x) for x in (EVAL / "benchmark.jsonl").read_text(encoding="utf-8").splitlines() if x]
    places = {(c["metadata"]["track"], int(c["metadata"]["lesson"])) for c in chunks}
    assert len(rows) == 132 and len({r["id"] for r in rows}) == 132
    for r in rows:
        assert r["split"] in ("dev", "test")
        assert r["answerable"] == bool(r["expected"])
        assert all((t, int(n)) in places for t, n in r["expected"]), r["id"]
    answers = [json.loads(x) for x in (EVAL / "answer_set.jsonl").read_text(encoding="utf-8").splitlines() if x]
    test_ids = {r["id"] for r in rows if r["split"] == "test"}
    assert len(answers) == 32 and all(a["id"] in test_ids and a["key_facts"] for a in answers)


# ---------- retrieval systems end to end (hashing embeddings, fake LLM) ------------------------
@pytest.mark.parametrize("system", ["baseline", "v1_hybrid", "v2_crosslingual", "v3_lesson_graph", "v4_graph_tuned"])
def test_every_system_returns_five_unique_chunks(pipeline, system):
    pipeline.set_mode(system)
    question = "Как сделать таблицу на сайте?"
    queries = pipeline.build_queries(question, expand=True)
    hits = pipeline.retriever.retrieve(question, queries, top_k=5, min_score=0.0).hits
    ids = [h.metadata["chunk_id"] for h in hits]
    assert len(ids) == 5 and len(set(ids)) == 5


def test_cross_lingual_systems_search_with_a_russian_query(pipeline):
    pipeline.set_mode("v2_crosslingual")
    assert len(pipeline.build_queries("How do I add sound to a Scratch game?", expand=True)) == 2
    pipeline.set_mode("baseline")
    assert len(pipeline.build_queries("How do I add sound to a Scratch game?", expand=True)) == 1


def test_lesson_graph_puts_the_named_lesson_first(pipeline):
    pipeline.set_mode("v4_graph_tuned")
    question = "Что задают на дом в 9 уроке гейм дева?"
    out = pipeline.retriever.retrieve(question, pipeline.build_queries(question, True), top_k=5, min_score=0.0)
    assert lesson_key(out.hits[0]) == ("gamedev", 9)
    assert out.debug["lesson_scores"][0]["lesson"] == "gamedev/9"
    if out.debug["confident"]:  # adaptive context: the whole context comes from that lesson
        assert all(lesson_key(h) == ("gamedev", 9) for h in out.hits)


def test_named_lesson_wins_even_without_search_evidence(pipeline):
    """Regression test for the live-demo bug: search returned only web/18 chunks, the question names
    Game Dev lesson 9 -> lesson 9 must still be first (before the fix it tied and lost)."""
    from urpaq_rag.retrieval import Retriever
    pipeline.set_mode("v4_graph_tuned")
    retriever: Retriever = pipeline.retriever
    web18 = [h for h in pipeline.store.search(pipeline.embedder.embed_query("защита проекта сертификат"),
                                              top_k=20, min_score=0.0, tracks=["web"], lessons=[18])]
    fused = [(h, 1 / (60 + i)) for i, h in enumerate(web18, start=1)]
    question = "Что задают на дом в 9 уроке гейм дева?"
    hits, debug = retriever._lesson_graph(question, [question], fused, 5, None, None)
    assert debug["lesson_scores"][0]["lesson"] == "gamedev/9"
    assert lesson_key(hits[0]) == ("gamedev", 9)


def test_answer_pipeline_runs_and_keeps_debug(pipeline):
    pipeline.set_mode("v4_graph_tuned")
    result = pipeline.answer("Сколько баллов нужно для зачёта мини-проекта игры на два уровня?")
    assert result.used_llm and result.hits and "lesson_scores" in result.debug


def test_tuned_parameters_are_loaded():
    cfg = SYSTEMS["v4_graph_tuned"]
    tuned = json.loads((EVAL / "tuned_params.json").read_text(encoding="utf-8"))["params"]
    assert cfg.aggregation == tuned["aggregation"] == "rank"
    assert cfg.confident_ratio == tuned["confident_ratio"]
    assert list(cfg.lesson_slots) == tuned["lesson_slots"]
