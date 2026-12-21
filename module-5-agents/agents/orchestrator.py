"""
Orchestrator agent.

Implements the PPALE loop from Module 5 for every user turn:
    Perceive  - parse the message (intent, city, topic, days, follow-up)
    Plan      - resolve missing entities from conversation memory, choose agents
    Act       - delegate to WeatherAgent / NewsAgent (which call MCP tools)
    Learn     - update short-term memory (last city, topic, intents, pending question)
    Evaluate  - turn failures into clarifying questions or friendly errors
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from .base import AgentProfile, AgentResponse
from .intent import ParsedQuery, parse, parse_days
from .mcp_client import ToolGateway
from .news_agent import NewsAgent
from .weather_agent import WeatherAgent

PROFILE = AgentProfile(
    name="Orchestrator",
    role="Router and conversation manager",
    goal="Understand what the user wants (weather, news or both), delegate to the right "
         "specialist agent and combine their answers.",
    allowed_servers=frozenset(),          # the orchestrator never calls tools itself
    constraints=(
        "Ask a clarifying question instead of guessing a city.",
        "Remember the last city/topic so follow-ups like 'and tomorrow?' work.",
    ),
)

HELP_TEXT = (
    "I can help with **weather** 🌦️ and **news** 📰. Try:\n"
    "- *What's the weather in Astana?*\n"
    "- *Will it rain tomorrow in London?*\n"
    "- *Weather in Tokyo this weekend*\n"
    "- *What are the latest headlines?*\n"
    "- *News about artificial intelligence*\n"
    "- *Weather in Paris and the latest news*\n\n"
    "Follow-ups work too: *“and tomorrow?”*, *“what about Berlin?”*."
)


@dataclass
class ConversationMemory:
    """Short-term (session) memory."""
    last_intents: list[str] = field(default_factory=list)
    last_city: str | None = None
    last_topic: str | None = None
    last_days: list[int] | None = None
    last_focus: str = "general"
    pending: dict | None = None            # e.g. {"need": "city", "days": [...], "focus": "rain"}
    turns: int = 0


@dataclass
class TurnResult:
    responses: list[AgentResponse]
    trace: list[str]


class Orchestrator:
    profile = PROFILE

    def __init__(self, gateway: ToolGateway, today: date | None = None):
        self.gateway = gateway
        self.weather = WeatherAgent(gateway)
        self.news = NewsAgent(gateway)
        self.memory = ConversationMemory()
        self._today = today

    @property
    def today(self) -> date:
        return self._today or date.today()

    def reset(self) -> None:
        self.memory = ConversationMemory()

    # ------------------------------------------------------------------ PPALE
    def handle(self, message: str) -> TurnResult:
        mem = self.memory
        mem.turns += 1
        trace: list[str] = []
        message = (message or "").strip()
        if not message:
            return TurnResult([AgentResponse("orchestrator", "text", "Please type a question 🙂")], trace)

        # PERCEIVE
        q = parse(message, self.today)
        trace.append(f"Perceive → intents={q.intents or '∅'}, keywords={q.matched_keywords or '∅'}, "
                     f"city={q.city}, topic={q.topic}, days={q.day_offsets}, focus={q.weather_focus}")

        # PLAN: answer to a clarifying question we asked earlier?
        if mem.pending and not q.intents and not q.smalltalk:
            q = self._resolve_pending(q, message, trace)
        elif mem.pending and q.intents:
            mem.pending = None

        if q.smalltalk:
            return TurnResult([self._smalltalk(q.smalltalk)], trace + [f"Plan → small talk ({q.smalltalk})"])

        if not q.intents:
            q = self._resolve_followup(q, message, trace)
        if not q.intents:
            trace.append("Plan → no intent detected, show help")
            return TurnResult([AgentResponse("orchestrator", "text",
                                             "I'm not sure what you need. " + HELP_TEXT)], trace)

        # PLAN: fill missing entities from memory
        city_from_memory = False
        if "weather" in q.intents and not q.city and mem.last_city:
            q.city, city_from_memory = mem.last_city, True
            trace.append(f"Plan → city taken from memory: {q.city}")

        # ACT
        audit_start = len(self.gateway.audit_log)
        responses: list[AgentResponse] = []
        if "weather" in q.intents:
            if not q.city:
                mem.pending = {"need": "city", "days": q.day_offsets, "focus": q.weather_focus,
                               "label": q.day_label, "also_news": "news" in q.intents,
                               "topic": q.topic}
                trace.append("Evaluate → city missing, ask a follow-up question")
                responses.append(AgentResponse("orchestrator", "clarify",
                                               "📍 Which city should I check the weather for?"))
            else:
                trace.append(f"Act → WeatherAgent(city={q.city}, days={q.day_offsets}, focus={q.weather_focus})")
                resp = self.weather.answer(q.city, q.day_offsets, q.weather_focus, q.day_label)
                responses.append(resp)
                if resp.kind == "weather":
                    mem.last_city = q.city
                    if city_from_memory and not q.followup_value:
                        resp.text = f"_Using **{q.city}** from our conversation._\n\n" + resp.text
                elif resp.kind == "clarify":
                    mem.pending = {"need": "city", "days": q.day_offsets, "focus": q.weather_focus,
                                   "label": q.day_label, "also_news": False, "topic": None}
        if "news" in q.intents and not (mem.pending and mem.pending.get("also_news")):
            trace.append(f"Act → NewsAgent(topic={q.topic or 'top headlines'})")
            responses.append(self.news.answer(q.topic))
            mem.last_topic = q.topic

        # LEARN
        mem.last_intents = list(q.intents)
        mem.last_days = q.day_offsets
        mem.last_focus = q.weather_focus
        for record in self.gateway.audit_log[audit_start:]:
            trace.append(f"Tool → {record.server}.{record.tool} via {record.via.upper()} "
                         f"({record.duration_ms} ms, ok={record.ok})"
                         + (f" — {record.note}" if record.note else ""))
        return TurnResult(responses, trace)

    # --------------------------------------------------------------- helpers
    def _resolve_pending(self, q: ParsedQuery, message: str, trace: list[str]) -> ParsedQuery:
        pending = self.memory.pending or {}
        self.memory.pending = None
        city = re.sub(r"^(?:in|for|at)\s+", "", message.strip(" ?!."), flags=re.I)
        if pending.get("need") == "city" and city and len(city.split()) <= 4:
            q.city = city.title() if city.islower() else city
            q.intents = ["weather"] + (["news"] if pending.get("also_news") else [])
            q.topic = pending.get("topic")
            if q.day_offsets is None:
                q.day_offsets, q.day_label = pending.get("days"), pending.get("label")
            if q.weather_focus == "general":
                q.weather_focus = pending.get("focus", "general")
            trace.append(f"Plan → user answered clarifying question: city={q.city}")
        return q

    def _resolve_followup(self, q: ParsedQuery, message: str, trace: list[str]) -> ParsedQuery:
        mem = self.memory
        if not mem.last_intents:
            return q
        value = q.followup_value
        if value is None:
            # Bare day ("tomorrow?") or a short bare entity ("Berlin") right after a request
            if q.day_offsets is not None or len(message.split()) <= 3:
                value = message.strip(" ?!.")
            else:
                return q
        days, label = parse_days(value, self.today)
        q.intents = list(mem.last_intents)
        if days is not None:
            q.day_offsets, q.day_label = days, label
            q.city, q.topic = mem.last_city, mem.last_topic
            q.weather_focus = mem.last_focus
            trace.append(f"Plan → follow-up about time ({label}), reusing previous intent")
        else:
            entity = value.title() if value.islower() else value
            q.day_offsets = mem.last_days
            q.weather_focus = mem.last_focus
            if "weather" in q.intents:
                q.city = entity
            if "news" in q.intents:
                q.topic = entity
            trace.append(f"Plan → follow-up about new entity '{entity}', reusing intent {q.intents}")
        return q

    @staticmethod
    def _smalltalk(kind: str) -> AgentResponse:
        if kind == "greeting":
            return AgentResponse("orchestrator", "text", "Hi! 👋 " + HELP_TEXT)
        if kind == "thanks":
            return AgentResponse("orchestrator", "text", "You're welcome! Ask me anything else about weather or news. 🙂")
        return AgentResponse("orchestrator", "text", HELP_TEXT)
