"""NewsAgent - fetches headlines or topic news via the News MCP server."""
from __future__ import annotations

from .base import AgentProfile, AgentResponse, ScopedGateway
from .mcp_client import MCPCallError, ToolGateway

PROFILE = AgentProfile(
    name="NewsAgent",
    role="News curator",
    goal="Return the latest relevant headlines, with sources and links.",
    allowed_servers=frozenset({"news"}),
    constraints=(
        "Only show articles returned by the news MCP server, always with source and link.",
        "Show at most 10 articles per request (default 5).",
        "Never summarise beyond what the source provides.",
    ),
)


class NewsAgent:
    profile = PROFILE

    def __init__(self, gateway: ToolGateway, limit: int = 5):
        self.tools = ScopedGateway(gateway, PROFILE)
        self.limit = limit

    def answer(self, topic: str | None = None) -> AgentResponse:
        try:
            if topic:
                data, via = self.tools.call("news", "search_news", {"topic": topic, "limit": self.limit})
            else:
                data, via = self.tools.call("news", "get_top_headlines", {"limit": self.limit})
        except MCPCallError as exc:
            return AgentResponse("news", "error", f"⚠️ The news service is unavailable right now ({exc}).")

        if not data.get("ok"):
            if data.get("error_type") == "no_results":
                return AgentResponse("news", "text",
                                     f"🔎 I couldn't find recent news about **{topic}**. Try a broader topic.",
                                     via=via)
            return AgentResponse("news", "error",
                                 f"⚠️ {data.get('error', 'News is unavailable.')} Please try again shortly.",
                                 via=via)

        provider = data.get("provider", "news feed")
        if topic:
            text = f"📰 Latest news about **{topic}** _(source: {provider})_:"
        else:
            text = f"📰 Top headlines right now _(source: {provider})_:"
        if data.get("fallback_used"):
            text += "\n\n_Primary source was unavailable, so a backup feed was used._"
        return AgentResponse("news", "news", text, data=data, via=via)
