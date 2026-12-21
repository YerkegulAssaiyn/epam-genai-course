"""
News MCP server (no API key required).

Primary source:  Google News RSS  (top stories + keyword search)
Fallback source: BBC News RSS     (top stories)  /  Bing News RSS (search)

Why RSS and not TheNews API / GNews / NewsAPI?  All three require registering
for an API token, which conflicts with the task's "work without any API keys"
success criterion. Public RSS feeds are keyless, so this server wraps them
behind a standard MCP interface. See README -> "Design decisions".

Tools:
    get_top_headlines(limit=5)
    search_news(topic, limit=5)

Run standalone (stdio transport):
    python mcp_servers/news_server.py
"""
from __future__ import annotations

import html
import json
import logging
import re
import sys
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

HTTP_TIMEOUT = 10.0
HEADERS = {"User-Agent": "Mozilla/5.0 (WeatherNewsAgent; +https://streamlit.io)"}

GOOGLE_TOP = "https://news.google.com/rss"
GOOGLE_SEARCH = "https://news.google.com/rss/search"
BBC_TOP = "https://feeds.bbci.co.uk/news/rss.xml"
BING_SEARCH = "https://www.bing.com/news/search"
GOOGLE_LOCALE = {"hl": "en-US", "gl": "US", "ceid": "US:en"}

logging.basicConfig(stream=sys.stderr, level=logging.INFO,
                    format="[news-mcp] %(levelname)s %(message)s")
log = logging.getLogger("news-mcp")

_TAG_RE = re.compile(r"<[^>]+>")


def _clean(text: str | None) -> str:
    if not text:
        return ""
    text = html.unescape(_TAG_RE.sub(" ", text))
    return re.sub(r"\s+", " ", text).strip()


def _iso(date_str: str | None) -> str | None:
    if not date_str:
        return None
    try:
        return parsedate_to_datetime(date_str).isoformat()
    except (TypeError, ValueError):
        return None


def parse_rss(xml_text: str, limit: int = 5) -> list[dict[str, Any]]:
    """Parse an RSS 2.0 feed into a list of article dicts."""
    root = ET.fromstring(xml_text)
    articles: list[dict[str, Any]] = []
    for item in root.iter("item"):
        title = _clean(item.findtext("title"))
        if not title:
            continue
        source_el = item.find("source")
        source = _clean(source_el.text) if source_el is not None else ""
        # Google News titles look like "Headline - Source"
        if source and title.endswith(f" - {source}"):
            title = title[: -len(f" - {source}")].strip()
        summary = _clean(item.findtext("description"))
        # Google News descriptions often just repeat the headline + source.
        if summary and (summary.startswith(title) or len(summary) < 25):
            summary = ""
        articles.append({
            "title": title,
            "url": (item.findtext("link") or "").strip(),
            "source": source or None,
            "published": _iso(item.findtext("pubDate")),
            "summary": summary[:300] + ("…" if len(summary) > 300 else ""),
        })
        if len(articles) >= limit:
            break
    return articles


def _fetch_feed(url: str, params: dict[str, Any] | None, limit: int) -> list[dict[str, Any]]:
    response = httpx.get(url, params=params, headers=HEADERS,
                         timeout=HTTP_TIMEOUT, follow_redirects=True)
    response.raise_for_status()
    return parse_rss(response.text, limit)


def fetch_news(topic: str | None = None, limit: int = 5) -> dict[str, Any]:
    """Top headlines (topic=None) or news about a topic, with provider fallback."""
    limit = max(1, min(int(limit), 10))
    topic = (topic or "").strip() or None
    if topic:
        providers = [
            ("Google News", GOOGLE_SEARCH, {"q": topic, **GOOGLE_LOCALE}),
            ("Bing News", BING_SEARCH, {"q": topic, "format": "rss"}),
        ]
    else:
        providers = [
            ("Google News", GOOGLE_TOP, dict(GOOGLE_LOCALE)),
            ("BBC News", BBC_TOP, None),
        ]

    failures: list[str] = []
    for name, url, params in providers:
        try:
            articles = _fetch_feed(url, params, limit)
        except (httpx.HTTPError, ET.ParseError) as exc:
            log.warning("%s failed: %s", name, exc)
            failures.append(f"{name}: {type(exc).__name__}")
            continue
        if articles:
            return {"ok": True, "provider": name, "topic": topic,
                    "articles": articles, "fallback_used": bool(failures)}
        failures.append(f"{name}: no results")

    if all("no results" in f for f in failures):
        return {"ok": False, "error_type": "no_results",
                "error": f"No news found for '{topic}'." if topic else "No headlines found."}
    return {"ok": False, "error_type": "network",
            "error": "News sources are unreachable right now (" + "; ".join(failures) + ")."}


# --------------------------------------------------------------------------
# MCP layer
# --------------------------------------------------------------------------
def build_server():
    from mcp.server.fastmcp import FastMCP

    mcp = FastMCP("rss-news")

    @mcp.tool()
    def get_top_headlines(limit: int = 5) -> str:
        """Get the latest top news headlines. Returns JSON with articles
        (title, url, source, published, summary)."""
        return json.dumps(fetch_news(None, limit))

    @mcp.tool()
    def search_news(topic: str, limit: int = 5) -> str:
        """Search recent news about a topic (e.g. 'AI', 'Kazakhstan', 'football').
        Returns JSON with articles (title, url, source, published, summary)."""
        return json.dumps(fetch_news(topic, limit))

    return mcp


if __name__ == "__main__":
    log.info("Starting RSS News MCP server (stdio)")
    build_server().run()
