"""Turn the Urpaq track methodology PDFs into searchable chunks.

Each PDF is a track guide ("методичка") with the same structure:
  - an overview part: lesson list, how the track works, progress and certificate rules;
  - lessons, each starting with "Урок N. Title" (RU) or "N-сабақ. Title" (KK),
    split into sections with UPPERCASE headings: video script, in-class task,
    test, summary (конспект / түйіндеме), homework.

Chunking strategy (structure-aware):
1. Overview text is packed line by line into chunks of about CHUNK_SIZE characters.
2. Every lesson is split by its UPPERCASE section headings, so one chunk is one
   part of one lesson (for example "Lesson 6 > Test").
3. A section longer than CHUNK_SIZE is split further by lines with a small overlap.
4. Every chunk starts with a context header "[Track (LANG) > Lesson > Section]",
   so a chunk that only says "3 questions..." still knows which lesson it belongs to.
5. Metadata on every chunk: track, lang, lesson number and title, block, section type, page.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

LESSON_RE = re.compile(r"^(?:Урок\s+(\d+)\.|(\d+)-сабақ\.)\s*(.+)$")
BLOCK_RE = re.compile(r"^(?:Блок\s+(\d+)\.\s*(.+)|(\d+)-блок\.\s*(.+))$")
UPPER_HEADING_RE = re.compile(r"^[A-ZА-ЯЁӘҒҚҢӨҰҮҺІ0-9 ·–\-:«»,.+!?()]+$")
LONG_UPPER_WORD_RE = re.compile(r"[А-ЯЁӘҒҚҢӨҰҮҺІ]{4,}")

# Section heading keyword -> section type (RU and KK variants)
SECTION_TYPES = [
    (("СЦЕНАРИЙ", "СЦЕНАРИЙІ"), "video_script"),
    (("ЗАДАЧА НА УРОКЕ", "САБАҚ ТАПСЫРМАСЫ", "РАБОТА НА УРОКЕ", "САБАҚТАҒЫ ЖҰМЫС"), "class_task"),
    (("ТЕСТ",), "test"),
    (("КОНСПЕКТ", "ТҮЙІНДЕМЕ"), "summary"),
    (("ДОМАШНЯЯ РАБОТА", "ҮЙ ТАПСЫРМАСЫ"), "homework"),
    (("СПРОСИ ИИ", "ЖИ-ДЕН СҰРА", "ЗАПРОС"), "ai_tip"),
    (("ПОКАЗ", "КӨРСЕТІЛІМ", "ВСТРЕЧА", "КЕЗДЕСУ"), "mentor_meeting"),
    (("БЕЗОПАСНОСТ", "ҚАУІПСІЗДІК"), "safety"),
]


@dataclass
class Chunk:
    id: str
    text: str
    metadata: dict = field(default_factory=dict)


@dataclass
class Line:
    text: str
    page: int


# ---------- PDF reading ------------------------------------------------------------
def read_pdf_lines(path: Path) -> list[Line]:
    """Extract text page by page with pypdfium2 and return clean non-empty lines."""
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(path))
    lines: list[Line] = []
    for page_no in range(len(pdf)):
        text = pdf[page_no].get_textpage().get_text_range()
        for raw in text.replace("\r\n", "\n").replace("\r", "\n").replace("\f", "\n").split("\n"):
            clean = re.sub(r"[ \t ]+", " ", raw).strip()
            if clean:
                lines.append(Line(clean, page_no + 1))
    pdf.close()
    return lines


def is_section_heading(text: str) -> bool:
    return bool(UPPER_HEADING_RE.match(text) and LONG_UPPER_WORD_RE.search(text)) and len(text) <= 70


def section_type(heading: str) -> str:
    for keywords, kind in SECTION_TYPES:
        if any(k in heading for k in keywords):
            return kind
    return "other"


# ---------- splitting into overview + lessons --------------------------------------
def split_lessons(lines: list[Line]) -> tuple[list[Line], list[dict]]:
    """Return (overview_lines, lessons). A lesson heading is accepted only if its
    number is exactly the previous number + 1, which filters out phrases like
    "6-сабақтан бастап" or lesson numbers mentioned inside the text."""
    lessons: list[dict] = []
    overview: list[Line] = []
    current_block = ""
    expected = 1
    for line in lines:
        block = BLOCK_RE.match(line.text)
        if block and lessons:
            # A block title sits between two lessons: remember it, do not add it to the text.
            current_block = (block.group(2) or block.group(4) or "").strip()
            continue
        lesson = LESSON_RE.match(line.text)
        if lesson and int(lesson.group(1) or lesson.group(2)) == expected:
            if not lessons and overview:
                # The block heading right before lesson 1 ended up in the overview.
                for prev in reversed(overview[-3:]):
                    m = BLOCK_RE.match(prev.text)
                    if m:
                        current_block = (m.group(2) or m.group(4) or "").strip()
                        overview.remove(prev)
                        break
            lessons.append({
                "number": expected,
                "heading": line.text,
                "title": lesson.group(3).strip(),
                "block": current_block,
                "page": line.page,
                "lines": [],
            })
            expected += 1
        elif lessons:
            lessons[-1]["lines"].append(line)
        else:
            overview.append(line)
    return overview, lessons


def split_sections(lesson_lines: list[Line], intro_name: str) -> list[tuple[str, list[Line]]]:
    sections: list[tuple[str, list[Line]]] = [(intro_name, [])]
    for line in lesson_lines:
        if is_section_heading(line.text):
            sections.append((line.text, []))
        else:
            sections[-1][1].append(line)
    return [(h, ls) for h, ls in sections if ls]


def pack_lines(lines: list[Line], size: int, overlap: int) -> list[list[Line]]:
    """Group lines into parts of about `size` characters; repeat the last lines
    (up to `overlap` characters) at the start of the next part."""
    parts: list[list[Line]] = []
    current: list[Line] = []
    length = 0
    for line in lines:
        if current and length + len(line.text) > size:
            parts.append(current)
            tail, tail_len = [], 0
            for prev in reversed(current):
                if tail_len + len(prev.text) > overlap:
                    break
                tail.insert(0, prev)
                tail_len += len(prev.text)
            current, length = tail, tail_len
        current.append(line)
        length += len(line.text) + 1
    if current:
        parts.append(current)
    return parts


# ---------- building chunks -------------------------------------------------------
def chunk_track(path: Path, track: str, lang: str, track_name: str,
                chunk_size: int = 900, overlap: int = 150) -> list[Chunk]:
    lines = read_pdf_lines(path)
    overview, lessons = split_lessons(lines)
    lang_tag = lang.upper()
    base = {"track": track, "track_name": track_name, "lang": lang, "source_file": path.name}
    chunks: list[Chunk] = []

    overview_title = "Общая информация о треке" if lang == "ru" else "Бағыт туралы жалпы ақпарат"
    for n, part in enumerate(pack_lines(overview, chunk_size, overlap)):
        chunks.append(Chunk(
            id=f"{track}-{lang}-overview-{n:02d}",
            text=f"[{track_name} ({lang_tag}) > {overview_title}]\n" + "\n".join(l.text for l in part),
            metadata={**base, "lesson": 0, "lesson_title": overview_title, "block": "",
                      "section": overview_title, "section_type": "overview", "page": part[0].page},
        ))

    intro_name = "Цель урока" if lang == "ru" else "Сабақ мақсаты"
    for lesson in lessons:
        for s_idx, (heading, sec_lines) in enumerate(split_sections(lesson["lines"], intro_name)):
            for p_idx, part in enumerate(pack_lines(sec_lines, chunk_size, overlap)):
                header = f"[{track_name} ({lang_tag}) > {lesson['heading']} > {heading}]"
                chunks.append(Chunk(
                    id=f"{track}-{lang}-L{lesson['number']:02d}-s{s_idx:02d}-p{p_idx}",
                    text=header + "\n" + "\n".join(l.text for l in part),
                    metadata={**base, "lesson": lesson["number"], "lesson_title": lesson["title"],
                              "block": lesson["block"], "section": heading,
                              "section_type": "goal" if s_idx == 0 and heading == intro_name
                              else section_type(heading),
                              "page": part[0].page},
                ))
    return chunks


def load_manifest(raw_dir: Path) -> list[dict]:
    return json.loads((raw_dir / "tracks.json").read_text(encoding="utf-8"))


def build_chunks(raw_dir: Path, chunk_size: int = 900, overlap: int = 150) -> list[Chunk]:
    chunks: list[Chunk] = []
    for item in load_manifest(raw_dir):
        chunks.extend(chunk_track(raw_dir / item["file"], item["track"], item["lang"],
                                  item["track_name"], chunk_size, overlap))
    ids = [c.id for c in chunks]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate chunk ids")
    return chunks
