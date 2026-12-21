"""
Rule-based natural-language understanding for the orchestrator.

Turns a user message into a ParsedQuery: which intents (weather / news / both),
which entities (city, news topic, days) and whether the message is a follow-up
("and tomorrow?", "what about Paris?"). Deterministic, fast and key-free.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

WEATHER_WORDS = {
    "weather", "forecast", "temperature", "temperatures", "temp", "degrees", "celsius",
    "rain", "raining", "rainy", "drizzle", "shower", "showers", "umbrella",
    "snow", "snowing", "snowy", "snowfall", "sunny", "sunshine", "cloudy", "clouds",
    "wind", "windy", "humid", "humidity", "storm", "storms", "thunderstorm",
    "fog", "foggy", "freezing", "cold", "hot", "warm", "chilly", "jacket", "coat",
}
NEWS_STRONG = {"news", "headline", "headlines", "stories", "articles", "article", "breaking"}
NEWS_WEAK = {"latest", "updates", "update", "happening"}

RAIN_WORDS = {"rain", "raining", "rainy", "drizzle", "shower", "showers", "umbrella", "wet"}
SNOW_WORDS = {"snow", "snowing", "snowy", "snowfall"}
TEMP_WORDS = {"temperature", "temperatures", "temp", "degrees", "celsius", "cold", "hot",
              "warm", "chilly", "freezing", "jacket", "coat"}
WIND_WORDS = {"wind", "windy"}

GREETINGS = {"hi", "hello", "hey", "hiya", "salem", "privet", "good morning", "good evening"}
THANKS = {"thanks", "thank you", "thx", "ty", "cheers", "great", "awesome", "cool", "ok", "okay"}
HELP_RE = re.compile(r"\b(help|what can you do|how does this work|capabilities)\b", re.I)

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]

# Words that can never be a city name on their own.
NOT_A_CITY = {
    "today", "tomorrow", "tonight", "now", "me", "us", "you", "it", "there", "here",
    "the weekend", "weekend", "the week", "this week", "next week", "a while",
    "the morning", "the afternoon", "the evening", "the night", "general",
    "the", "a", "an", "my", "our", "your",
    *WEEKDAYS,
}

BAD_FIRST_WORDS = {"the", "a", "an", "my", "our", "your", "this", "that", "his", "her", "their"}

_CITY_STOP = (r"(?:today|tomorrow|tonight|now|right\s+now|this|next|on|and|over|during|later|"
              r"please|currently|at\s+the\s+moment|the\s+day|for\s+the|in\s+the|be|is|will|like|"
              r"look|looking|going|gonna|this\s+week|weekend)")
_END = r"(?=\s+" + _CITY_STOP + r"\b|\s*[?!.;]|\s*,\s*(?:and|what|how|also|please)\b|\s*$)"
CITY_AFTER_PREP = re.compile(
    r"\b(?:in|for|at|near|around)\s+(?!the\s+(?:morning|afternoon|evening|night|weekend|week)\b)"
    r"(?P<c>[^\W\d_][\w.\-' ,]*?)" + _END, re.I)
CITY_BEFORE_WORD = re.compile(
    r"\b(?P<c>[A-Z][\w\-]*(?:\s+[A-Z][\w\-]*){0,2})(?:'s)?\s+(?:weather|forecast|temperature)\b")

_TOPIC_END = r"(?=\s+and\s+(?:the\s+|what\S*\s+)?(?:weather|forecast|temperature)\b|\s*[?!.;]|\s*$)"
TOPIC_PATTERNS = [
    re.compile(r"\b(?:news|headlines|stories|articles|updates?)\s+(?:about|on|regarding|"
               r"related\s+to|concerning|for|from|in|of|around)\s+(?P<t>.+?)" + _TOPIC_END, re.I),
    re.compile(r"\b(?:latest|recent)\s+(?:on|about|regarding|in)\s+(?P<t>.+?)" + _TOPIC_END, re.I),
    re.compile(r"\bwhat(?:'s|\s+is)\s+(?:happening|going\s+on|new)\s+(?:in|with|at)\s+(?P<t>.+?)"
               + _TOPIC_END, re.I),
    re.compile(r"\b(?P<t>(?:[\w\-']+\s+){0,2}[\w\-']+)\s+(?:news|headlines)\b", re.I),
]
TOPIC_STOP = {
    "the", "a", "an", "latest", "top", "today", "today's", "todays", "recent", "breaking",
    "any", "some", "me", "give", "show", "tell", "get", "find", "what", "what's", "whats",
    "are", "is", "world", "current", "new", "newest", "fresh", "big", "major", "main",
    "daily", "please", "and", "of", "all", "more", "other", "about", "in", "for", "on",
    "with", "there", "general", "important", "headline", "headlines", "news", "now",
    "this", "week", "right", "can", "you", "i", "want", "see", "read", "the latest",
}
TRAILING_TIME = re.compile(r"\s+(?:today|now|right now|this week|recently|lately|please)$", re.I)

FOLLOWUP_RE = re.compile(
    r"^\s*(?:ok(?:ay)?[,!]?\s+)?(?:and\s+what\s+about|and\s+how\s+about|what\s+about|how\s+about|"
    r"what\s+of|and)\s+(?:in\s+|for\s+|on\s+|with\s+)?(?P<v>.+?)\s*[?!.]*\s*$", re.I)


@dataclass
class ParsedQuery:
    text: str
    intents: list[str] = field(default_factory=list)      # "weather", "news"
    city: str | None = None
    topic: str | None = None
    day_offsets: list[int] | None = None                  # None = "right now"
    day_label: str | None = None
    weather_focus: str = "general"                        # general|rain|snow|temperature|wind
    followup_value: str | None = None
    smalltalk: str | None = None                          # greeting|thanks|help
    matched_keywords: list[str] = field(default_factory=list)


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z']+", text.lower())


def _tidy_place(raw: str) -> str:
    raw = re.sub(r"\s+", " ", raw).strip(" ,.'\"")
    raw = re.sub(r"^(?:the\s+city\s+of\s+)", "", raw, flags=re.I)
    if raw.islower():
        raw = raw.title()
    return raw


def extract_city(text: str) -> str | None:
    for match in CITY_AFTER_PREP.finditer(text):
        candidate = _tidy_place(match.group("c"))
        first = candidate.lower().split()[0] if candidate else ""
        if candidate and candidate.lower() not in NOT_A_CITY and first not in BAD_FIRST_WORDS:
            return candidate
    match = CITY_BEFORE_WORD.search(text)
    if match:
        candidate = _tidy_place(match.group("c"))
        if candidate.lower() not in NOT_A_CITY and candidate.lower() not in {"what", "how", "the"}:
            return candidate
    return None


def extract_topic(text: str) -> str | None:
    for pattern in TOPIC_PATTERNS:
        match = pattern.search(text)
        if not match:
            continue
        words = [w for w in re.split(r"\s+", match.group("t").strip(" ,.'\""))
                 if w and w.lower() not in TOPIC_STOP]
        topic = TRAILING_TIME.sub("", " ".join(words)).strip(" ,.")
        if topic:
            return topic
    return None


def parse_days(text: str, today: date | None = None) -> tuple[list[int] | None, str | None]:
    today = today or date.today()
    low = text.lower()
    if re.search(r"\bday after tomorrow\b", low):
        return [2], "the day after tomorrow"
    if re.search(r"\btomorrow\b", low):
        return [1], "tomorrow"
    if re.search(r"\bweekend\b", low):
        to_sat = (5 - today.weekday()) % 7
        if today.weekday() == 6:      # Sunday: "this weekend" = today
            return [0], "this weekend (today)"
        return [to_sat, to_sat + 1], "this weekend"
    m = re.search(r"\bnext\s+(\d{1,2})\s+days\b", low)
    if m:
        n = max(1, min(int(m.group(1)), 7))
        return list(range(n)), f"the next {n} days"
    if re.search(r"\b(this\s+week|next\s+week|the\s+week|week|weekly|7[\s-]day|seven\s+days)\b", low):
        return list(range(7)), "the next 7 days"
    for idx, name in enumerate(WEEKDAYS):
        if re.search(rf"\b{name}\b", low):
            offset = (idx - today.weekday()) % 7
            return [offset], "today" if offset == 0 else f"on {name.title()}"
    if re.search(r"\b(today|tonight|this\s+(?:morning|afternoon|evening))\b", low):
        return [0], "today"
    return None, None


def _weather_focus(tokens: set[str]) -> str:
    if tokens & RAIN_WORDS:
        return "rain"
    if tokens & SNOW_WORDS:
        return "snow"
    if tokens & WIND_WORDS:
        return "wind"
    if tokens & TEMP_WORDS:
        return "temperature"
    return "general"


def parse(text: str, today: date | None = None) -> ParsedQuery:
    q = ParsedQuery(text=text)
    clean = text.strip()
    low = clean.lower().strip(" !.?")
    tokens = set(_tokens(clean))

    weather_hits = sorted(tokens & WEATHER_WORDS)
    news_hits = sorted(tokens & NEWS_STRONG)
    weak_hits = sorted(tokens & NEWS_WEAK)
    if re.search(r"\bwhat(?:'s|\s+is)\s+(?:happening|going\s+on)\b", low):
        news_hits.append("what's happening")
    if weather_hits:
        q.intents.append("weather")
    if news_hits or (weak_hits and not weather_hits):
        q.intents.append("news")
    q.matched_keywords = weather_hits + news_hits + ([] if weather_hits else weak_hits)

    q.day_offsets, q.day_label = parse_days(clean, today)
    q.weather_focus = _weather_focus(tokens)
    if "weather" in q.intents:
        q.city = extract_city(clean)
    if "news" in q.intents:
        q.topic = extract_topic(clean)

    if not q.intents:
        if low in GREETINGS or re.match(r"^(hi|hello|hey)\b", low):
            q.smalltalk = "greeting"
        elif low in THANKS or re.match(r"^(thanks|thank you)\b", low):
            q.smalltalk = "thanks"
        elif HELP_RE.search(low):
            q.smalltalk = "help"
        else:
            m = FOLLOWUP_RE.match(clean)
            if m:
                q.followup_value = m.group("v").strip()
    return q
