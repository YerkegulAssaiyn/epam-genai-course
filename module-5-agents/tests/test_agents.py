"""Offline tests: intent parsing, orchestration/routing, memory, RSS parsing.
Run:  python -m pytest -q
"""
from datetime import date

import pytest

from agents.intent import parse
from agents.mcp_client import MCPClient, ToolGateway
from agents.orchestrator import Orchestrator
from mcp_servers.news_server import parse_rss

TODAY = date(2026, 12, 21)  # a Monday


# ------------------------------------------------------------------ fixtures
def fake_weather(city, days=7):
    if city.lower().startswith("atlantis"):
        return {"ok": False, "error_type": "not_found", "error": "not found"}
    daily = []
    for i in range(days):
        daily.append({"date": f"2026-12-{21 + i:02d}", "temp_max_c": -8 + i, "temp_min_c": -15 + i,
                      "precip_probability_pct": 70 if i == 1 else 5, "precip_sum_mm": 3.0 if i == 1 else 0,
                      "snowfall_cm": 0, "wind_max_kmh": 20, "weather_code": 63 if i == 1 else 0,
                      "description": "Moderate rain" if i == 1 else "Clear sky",
                      "icon": "🌧️" if i == 1 else "☀️"})
    return {"ok": True, "location": {"name": city.split(",")[0].title(), "country": "Testland"},
            "current": {"temperature_c": -10.2, "feels_like_c": -16, "humidity_pct": 80,
                        "wind_kmh": 12, "description": "Clear sky", "icon": "☀️"},
            "daily": daily}


def fake_news(topic=None, limit=5):
    return {"ok": True, "provider": "Fake News Feed", "topic": topic,
            "articles": [{"title": f"Story {i} about {topic or 'world'}", "url": "https://example.com",
                          "source": "Example", "published": None, "summary": ""} for i in range(limit)]}


@pytest.fixture
def orch():
    gateway = ToolGateway(client=MCPClient({}), fallbacks={"weather": fake_weather, "news": fake_news},
                          ttl={"weather": 600, "news": 300}, use_mcp=False)
    return Orchestrator(gateway, today=TODAY)


# ------------------------------------------------------------------ parsing
@pytest.mark.parametrize("text,intents,city,topic,days", [
    ("What's the weather in Astana?", ["weather"], "Astana", None, None),
    ("Will it rain tomorrow in London?", ["weather"], "London", None, [1]),
    ("weather in new york today", ["weather"], "New York", None, [0]),
    ("Paris weather", ["weather"], "Paris", None, None),
    ("forecast for the weekend in Tokyo", ["weather"], "Tokyo", None, [5, 6]),
    ("Weather forecast for the next 3 days in Rome", ["weather"], "Rome", None, [0, 1, 2]),
    ("What are the latest headlines?", ["news"], None, None, None),
    ("News about AI", ["news"], None, "AI", None),
    ("Give me the latest tech news", ["news"], None, "tech", None),
    ("What's happening in Kazakhstan?", ["news"], None, "Kazakhstan", None),
    ("What's the weather in Paris and the latest news?", ["weather", "news"], "Paris", None, None),
    ("headlines about climate change and the weather in Oslo", ["weather", "news"], "Oslo",
     "climate change", None),
    ("Do I need an umbrella in Almaty on Friday?", ["weather"], "Almaty", None, [4]),
])
def test_parse(text, intents, city, topic, days):
    q = parse(text, TODAY)
    assert q.intents == intents
    assert q.city == city
    assert q.topic == topic
    assert q.day_offsets == days


def test_focus_detection():
    assert parse("Will it rain in Oslo?", TODAY).weather_focus == "rain"
    assert parse("Will it snow in Astana?", TODAY).weather_focus == "snow"
    assert parse("How cold is it in Oslo?", TODAY).weather_focus == "temperature"


# ------------------------------------------------------------------ routing
def test_weather_routing(orch):
    res = orch.handle("What's the weather in Astana?")
    assert [r.kind for r in res.responses] == ["weather"]
    assert "Astana" in res.responses[0].text
    assert orch.memory.last_city == "Astana"


def test_rain_question(orch):
    res = orch.handle("Will it rain tomorrow in London?")
    assert "rain is likely" in res.responses[0].text


def test_news_routing(orch):
    res = orch.handle("News about AI")
    assert res.responses[0].kind == "news"
    assert res.responses[0].data["topic"] == "AI"


def test_combined_query(orch):
    res = orch.handle("Weather in Paris and the latest news")
    assert [r.agent for r in res.responses] == ["weather", "news"]


def test_followup_day_and_city(orch):
    orch.handle("Weather in Berlin")
    res = orch.handle("and tomorrow?")
    assert "Berlin" in res.responses[0].text and "Tomorrow" in res.responses[0].text
    res = orch.handle("what about Rome?")
    assert "Rome" in res.responses[0].text


def test_followup_news_topic(orch):
    orch.handle("Latest news about football")
    res = orch.handle("what about tennis?")
    assert res.responses[0].data["topic"] == "Tennis"


def test_clarifying_question_for_missing_city(orch):
    res = orch.handle("Will it rain tomorrow?")
    assert res.responses[0].kind == "clarify"
    res = orch.handle("Almaty")
    assert res.responses[0].kind == "weather"
    assert "Almaty" in res.responses[0].text and "rain" in res.responses[0].text


def test_unknown_city(orch):
    res = orch.handle("weather in Atlantis")
    assert res.responses[0].kind == "clarify"


def test_smalltalk_and_unknown(orch):
    assert "weather" in orch.handle("hi").responses[0].text.lower()
    assert "not sure" in orch.handle("Tell me a joke about cats please").responses[0].text


def test_least_privilege(orch):
    with pytest.raises(PermissionError):
        orch.weather.tools.call("news", "get_top_headlines", {"limit": 1})


def test_cache(orch):
    orch.handle("Weather in Oslo")
    orch.handle("Weather in Oslo")
    assert orch.gateway.audit_log[-1].via == "cache"


# ------------------------------------------------------------------ RSS parsing
RSS = """<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>
<item><title>Big story happens - Reuters</title><link>https://x/1</link>
<pubDate>Mon, 21 Dec 2026 10:00:00 GMT</pubDate><source url="https://reuters.com">Reuters</source>
<description>&lt;a href="x"&gt;Big story happens&lt;/a&gt; Reuters</description></item>
<item><title>Second story</title><link>https://x/2</link>
<description>A longer summary of the second story with real content.</description></item>
</channel></rss>"""


def test_parse_rss():
    items = parse_rss(RSS, limit=5)
    assert items[0]["title"] == "Big story happens"
    assert items[0]["source"] == "Reuters"
    assert items[0]["summary"] == ""           # duplicate of headline is dropped
    assert items[0]["published"].startswith("2026-12-21")
    assert items[1]["summary"].startswith("A longer summary")


# ------------------------------------------------------------------ weather server (mocked HTTP)
def test_fetch_weather_shapes_open_meteo_payload(monkeypatch):
    from mcp_servers import weather_server as ws

    def fake_get(url, params):
        if url == ws.GEOCODING_URL:
            return {"results": [
                {"name": "Paris", "latitude": 33.66, "longitude": -95.55, "country": "United States",
                 "country_code": "US", "admin1": "Texas", "timezone": "America/Chicago"},
                {"name": "Paris", "latitude": 48.85, "longitude": 2.35, "country": "France",
                 "country_code": "FR", "admin1": "Île-de-France", "timezone": "Europe/Paris"}]}
        return {"timezone": "Europe/Paris",
                "current": {"time": "2026-12-21T12:00", "temperature_2m": 4.2, "apparent_temperature": 1.0,
                            "relative_humidity_2m": 88, "precipitation": 0.1, "weather_code": 61,
                            "wind_speed_10m": 14.0, "is_day": 1},
                "daily": {"time": ["2026-12-21", "2026-12-22"], "weather_code": [61, 3],
                          "temperature_2m_max": [6.0, 5.0], "temperature_2m_min": [2.0, 1.0],
                          "precipitation_probability_max": [80, 10], "precipitation_sum": [4.2, 0.0],
                          "snowfall_sum": [0.0, 0.0], "wind_speed_10m_max": [25.0, 12.0]}}

    monkeypatch.setattr(ws, "_get", fake_get)
    data = ws.fetch_weather("Paris, France", days=2)
    assert data["ok"] and data["location"]["country"] == "France"   # country hint respected
    assert data["current"]["description"] == "Slight rain"
    assert data["daily"][1]["description"] == "Overcast"
    assert len(data["daily"]) == 2
