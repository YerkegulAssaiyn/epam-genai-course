"""Keyword (lexical) search with BM25 over the same chunks that are stored in Qdrant.

Why: vector search is good at meaning, but weak at exact terms (padding, flexbox, "Угадай число",
"всегда"), and the small embedding model often ranks a lesson table of contents above the lesson
itself. BM25 scores chunks by shared words, weighted by how rare each word is.

Text normalisation makes Kazakh typed without special letters match the guides:
"сабак" == "сабақ", "бiрiншi" (Latin i) == "бірінші". A light stemmer keeps the first 5 letters
of a word, so "картинки", "картинку" and "картинка" become the same token.
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .vector_store import SearchHit

# Kazakh letters -> the closest Russian letter (people type them this way on phones).
_KK_TO_PLAIN = str.maketrans({
    "ә": "а", "ғ": "г", "қ": "к", "ң": "н", "ө": "о", "ұ": "у", "ү": "у", "һ": "х", "і": "и", "ё": "е",
})
# Latin look-alikes inside Cyrillic words ("бiрiншi", "тiзiм") -> Cyrillic
_LATIN_LOOKALIKES = str.maketrans({"i": "и", "a": "а", "e": "е", "o": "о", "p": "р", "c": "с", "x": "х"})
_CYRILLIC = re.compile(r"[а-яёәғқңөұүһі]")
STEM = 5

STOPWORDS = {
    # ru
    "как", "что", "это", "для", "или", "все", "мне", "мой", "моя", "мою", "мои", "его", "она", "они", "так",
    "мож", "можн", "нуж", "нужн", "чтобы", "чтоб", "есть", "был", "будет", "если", "тот", "там", "где",
    "когда", "како", "каки", "какой", "какая", "почем", "зачем",
    # kk
    "калай", "кандай", "не", "неге", "ма", "ме", "ба", "бе", "па", "пе", "мен", "ушин", "жане", "бул",
    # en
    "the", "and", "how", "what", "why", "does", "do", "can", "for", "with", "my", "is", "are", "of", "to",
    "in", "on", "a", "an", "it", "i", "me", "should", "which", "when", "from", "that", "this",
}


def normalize(text: str) -> str:
    text = text.lower()
    words = []
    for word in re.findall(r"\w+", text):
        if _CYRILLIC.search(word):
            word = word.translate(_LATIN_LOOKALIKES)
        words.append(word.translate(_KK_TO_PLAIN))
    return " ".join(words)


def tokenize(text: str) -> list[str]:
    tokens = []
    for word in normalize(text).split():
        if len(word) < 2 or word in STOPWORDS:
            continue
        stem = word[:STEM]
        if stem in STOPWORDS:
            continue
        tokens.append(stem)
    return tokens


@dataclass
class _Doc:
    chunk_id: str
    text: str
    metadata: dict


class BM25:
    """Okapi BM25 (k1 = 1.5, b = 0.75) with the always-positive idf used by Lucene:
    idf = ln(1 + (N - df + 0.5) / (df + 0.5)). Pure Python: 659 chunks need no library."""

    def __init__(self, corpus: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.tf = [Counter(doc) for doc in corpus]
        self.len = [len(doc) for doc in corpus]
        self.avgdl = sum(self.len) / max(1, len(corpus))
        df = Counter(term for doc in self.tf for term in doc)
        n = len(corpus)
        self.idf = {t: math.log(1 + (n - d + 0.5) / (d + 0.5)) for t, d in df.items()}

    def get_scores(self, query: list[str]) -> list[float]:
        scores = [0.0] * len(self.tf)
        for term in set(query):
            idf = self.idf.get(term)
            if idf is None:
                continue
            for i, tf in enumerate(self.tf):
                f = tf.get(term)
                if f:
                    norm = self.k1 * (1 - self.b + self.b * self.len[i] / self.avgdl)
                    scores[i] += idf * f * (self.k1 + 1) / (f + norm)
        return scores


class BM25Index:
    """In-memory BM25 over data/processed/chunks.jsonl (written by ingest, same chunks as Qdrant)."""

    def __init__(self, docs: list[_Doc]):
        self.docs = docs
        self.bm25 = BM25([tokenize(d.text) for d in docs])

    @classmethod
    def from_jsonl(cls, path: Path) -> "BM25Index":
        docs = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                docs.append(_Doc(row["id"], row["text"], {"chunk_id": row["id"], **row["metadata"]}))
        return cls(docs)

    def search(self, query: str, top_k: int = 30, langs: list[str] | None = None,
               tracks: list[str] | None = None) -> list[SearchHit]:
        tokens = tokenize(query)
        if not tokens:
            return []
        scores = self.bm25.get_scores(tokens)
        order = sorted(range(len(self.docs)), key=lambda i: -scores[i])
        hits = []
        for i in order:
            if scores[i] <= 0:
                break
            doc = self.docs[i]
            if langs and doc.metadata.get("lang") not in langs:
                continue
            if tracks and doc.metadata.get("track") not in tracks:
                continue
            hits.append(SearchHit(score=float(scores[i]), text=doc.text, metadata=dict(doc.metadata)))
            if len(hits) >= top_k:
                break
        return hits
