"""
Multi-Agent Weather & News Assistant - Streamlit UI.

Run:  streamlit run app.py
"""
from __future__ import annotations

from datetime import datetime, timezone

import streamlit as st

from agents.base import AgentResponse
from agents.mcp_client import ToolGateway
from agents.news_agent import PROFILE as NEWS_PROFILE
from agents.orchestrator import PROFILE as ORCH_PROFILE, Orchestrator
from agents.weather_agent import PROFILE as WEATHER_PROFILE

st.set_page_config(page_title="Weather & News Agent", page_icon="🌦️", layout="centered")

EXAMPLES = [
    "What's the weather in Astana?",
    "Will it rain tomorrow in London?",
    "Weather in Tokyo this weekend",
    "What are the latest headlines?",
    "News about artificial intelligence",
    "Weather in Paris and the latest news",
]


@st.cache_resource
def get_gateway() -> ToolGateway:
    """One gateway (and tool-result cache) shared by all sessions."""
    return ToolGateway.from_config()


def get_orchestrator() -> Orchestrator:
    if "orchestrator" not in st.session_state:
        st.session_state.orchestrator = Orchestrator(get_gateway())
        st.session_state.messages = []
    return st.session_state.orchestrator


# ---------------------------------------------------------------- rendering
def _ago(iso: str | None) -> str:
    if not iso:
        return ""
    try:
        published = datetime.fromisoformat(iso)
        if published.tzinfo is None:
            published = published.replace(tzinfo=timezone.utc)
        minutes = int((datetime.now(timezone.utc) - published).total_seconds() // 60)
    except ValueError:
        return ""
    if minutes < 1:
        return "just now"
    if minutes < 60:
        return f"{minutes} min ago"
    if minutes < 60 * 24:
        return f"{minutes // 60} h ago"
    return f"{minutes // (60 * 24)} d ago"


VIA_BADGE = {
    "mcp": "🔌 via MCP",
    "cache": "⚡ cached result (no new tool call)",
    "fallback": "🛟 direct fallback (MCP server unavailable)",
}


def render_weather(resp: AgentResponse) -> None:
    data = resp.data or {}
    cur = data.get("current", {})
    focus = data.get("focus_days") or [0]
    st.markdown(resp.text)
    if focus == [0]:
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Temperature", f"{cur.get('temperature_c', 0):.0f}°C")
        c2.metric("Feels like", f"{cur.get('feels_like_c', 0):.0f}°C")
        c3.metric("Humidity", f"{cur.get('humidity_pct', 0)}%")
        c4.metric("Wind", f"{cur.get('wind_kmh', 0):.0f} km/h")
    rows = [
        {
            "Day": datetime.fromisoformat(d["date"]).strftime("%a %d %b"),
            "Sky": d["icon"],
            "Conditions": d["description"],
            "Min °C": round(d["temp_min_c"]) if d["temp_min_c"] is not None else None,
            "Max °C": round(d["temp_max_c"]) if d["temp_max_c"] is not None else None,
            "Precip. %": d.get("precip_probability_pct"),
            "Precip. mm": d.get("precip_sum_mm"),
            "Snow cm": d.get("snowfall_cm"),
        }
        for d in data.get("daily", [])
    ]
    if rows:
        with st.expander("7-day forecast", expanded=len(focus) > 1):
            st.table(rows)


def render_news(resp: AgentResponse) -> None:
    st.markdown(resp.text)
    for i, art in enumerate((resp.data or {}).get("articles", []), start=1):
        meta = " · ".join(x for x in (art.get("source"), _ago(art.get("published"))) if x)
        block = f"**{i}. [{art['title']}]({art['url']})**"
        if meta:
            block += f"  \n<small>{meta}</small>"
        if art.get("summary"):
            block += f"  \n{art['summary']}"
        st.markdown(block, unsafe_allow_html=True)


def render_response(resp: AgentResponse) -> None:
    if resp.kind == "weather":
        render_weather(resp)
    elif resp.kind == "news":
        render_news(resp)
    elif resp.kind == "error":
        st.error(resp.text)
    elif resp.kind == "clarify":
        st.info(resp.text)
    else:
        st.markdown(resp.text)
    if resp.via:
        st.caption(f"{resp.agent.title()}Agent · {VIA_BADGE.get(resp.via, resp.via)}")


def render_assistant(entry: dict) -> None:
    for resp in entry["responses"]:
        render_response(resp)
    if st.session_state.get("show_trace") and entry.get("trace"):
        with st.expander("🧭 Agent trace (how this answer was produced)"):
            st.code("\n".join(entry["trace"]), language="text")


# ---------------------------------------------------------------- sidebar
orchestrator = get_orchestrator()

with st.sidebar:
    st.header("🌦️ Weather & News Agent")
    st.caption("Multi-agent assistant · Open-Meteo + RSS news via MCP · no API keys")
    st.toggle("Show agent trace", key="show_trace", value=True)

    st.subheader("Try an example")
    for example in EXAMPLES:
        if st.button(example, width="stretch"):
            st.session_state.queued_prompt = example

    st.subheader("MCP servers")
    if st.button("Check server status", width="stretch"):
        with st.spinner("Connecting to MCP servers…"):
            st.session_state.health = get_gateway().health()
    for name, info in st.session_state.get("health", {}).items():
        if info["ok"]:
            st.success(f"**{name}** ✓ {info['ms']} ms  \ntools: {', '.join(info['tools'])}")
        else:
            st.error(f"**{name}** ✗ {info['error'][:160]}")

    with st.expander("Agent profiles"):
        for prof in (ORCH_PROFILE, WEATHER_PROFILE, NEWS_PROFILE):
            st.markdown(f"**{prof.name}** - {prof.role}  \n*Goal:* {prof.goal}  \n"
                        f"*Tools:* {', '.join(sorted(prof.allowed_servers)) or 'none (delegates)'}")

    if st.button("🗑️ Clear conversation", width="stretch"):
        orchestrator.reset()
        st.session_state.messages = []
        st.rerun()

# ---------------------------------------------------------------- chat
st.title("Weather & News Assistant")
st.caption("Ask about current weather, forecasts and the latest news - in plain English.")

if not st.session_state.messages:
    with st.chat_message("assistant", avatar="🤖"):
        st.markdown("Hi! I'm a small team of agents: an **orchestrator** that understands your "
                    "question, a **weather agent** and a **news agent**. Ask me something, e.g. "
                    "*“Will it rain tomorrow in London?”* or *“News about AI”*.")

for entry in st.session_state.messages:
    if entry["role"] == "user":
        with st.chat_message("user"):
            st.markdown(entry["content"])
    else:
        with st.chat_message("assistant", avatar="🤖"):
            render_assistant(entry)

prompt = st.chat_input("Ask about weather or news…") or st.session_state.pop("queued_prompt", None)
if prompt:
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)
    with st.chat_message("assistant", avatar="🤖"):
        with st.spinner("Agents at work…"):
            result = orchestrator.handle(prompt)
        entry = {"role": "assistant", "responses": result.responses, "trace": result.trace}
        st.session_state.messages.append(entry)
        render_assistant(entry)

# Rendered last so it reflects the memory *after* this turn.
with st.sidebar:
    mem = orchestrator.memory
    with st.expander("Conversation memory (short-term)"):
        st.json({"last_city": mem.last_city, "last_topic": mem.last_topic,
                 "last_intents": mem.last_intents, "pending_question": mem.pending,
                 "turns": mem.turns})
