"""
Open-Meteo Weather MCP server.

Exposes Open-Meteo (https://open-meteo.com) data through the Model Context
Protocol. Open-Meteo is free and needs no API key.

Tools:
    search_location(name)       -> candidate places for a name
    get_weather(city, days=7)   -> current conditions + daily forecast

Run standalone (stdio transport):
    python mcp_servers/weather_server.py
"""
from __future__ import annotations

import json
import logging
import sys
from typing import Any

import httpx

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
HTTP_TIMEOUT = 10.0

# Logs must go to stderr: stdout is reserved for the MCP protocol.
logging.basicConfig(stream=sys.stderr, level=logging.INFO,
                    format="[weather-mcp] %(levelname)s %(message)s")
log = logging.getLogger("weather-mcp")

# WMO weather interpretation codes -> (description, emoji)
WMO_CODES: dict[int, tuple[str, str]] = {
    0: ("Clear sky", "☀️"), 1: ("Mainly clear", "🌤️"), 2: ("Partly cloudy", "⛅"),
    3: ("Overcast", "☁️"), 45: ("Fog", "🌫️"), 48: ("Depositing rime fog", "🌫️"),
    51: ("Light drizzle", "🌦️"), 53: ("Moderate drizzle", "🌦️"), 55: ("Dense drizzle", "🌧️"),
    56: ("Light freezing drizzle", "🌧️"), 57: ("Dense freezing drizzle", "🌧️"),
    61: ("Slight rain", "🌦️"), 63: ("Moderate rain", "🌧️"), 65: ("Heavy rain", "🌧️"),
    66: ("Light freezing rain", "🌧️"), 67: ("Heavy freezing rain", "🌧️"),
    71: ("Slight snowfall", "🌨️"), 73: ("Moderate snowfall", "🌨️"), 75: ("Heavy snowfall", "❄️"),
    77: ("Snow grains", "🌨️"), 80: ("Slight rain showers", "🌦️"),
    81: ("Moderate rain showers", "🌧️"), 82: ("Violent rain showers", "⛈️"),
    85: ("Slight snow showers", "🌨️"), 86: ("Heavy snow showers", "❄️"),
    95: ("Thunderstorm", "⛈️"), 96: ("Thunderstorm with slight hail", "⛈️"),
    99: ("Thunderstorm with heavy hail", "⛈️"),
}


def describe_code(code: int | None) -> tuple[str, str]:
    if code is None:
        return ("Unknown", "❔")
    return WMO_CODES.get(int(code), ("Unknown", "❔"))


def _get(url: str, params: dict[str, Any]) -> dict[str, Any]:
    response = httpx.get(url, params=params, timeout=HTTP_TIMEOUT)
    response.raise_for_status()
    return response.json()


def geocode(name: str, count: int = 5) -> list[dict[str, Any]]:
    """Find places by name. Supports 'City, Country' / 'City, Region' hints."""
    name = (name or "").strip()
    if not name:
        return []
    city, _, hint = name.partition(",")
    city, hint = city.strip(), hint.strip().lower()
    data = _get(GEOCODING_URL, {"name": city, "count": 10 if hint else count,
                                "language": "en", "format": "json"})
    places = [
        {
            "name": r.get("name"),
            "country": r.get("country"),
            "country_code": r.get("country_code"),
            "region": r.get("admin1"),
            "latitude": r.get("latitude"),
            "longitude": r.get("longitude"),
            "timezone": r.get("timezone"),
            "population": r.get("population"),
        }
        for r in (data.get("results") or [])
    ]
    if hint:
        matched = [p for p in places if hint in " ".join(
            str(p.get(k) or "").lower() for k in ("country", "country_code", "region"))]
        places = matched or places
    return places[:count]


def fetch_weather(city: str, days: int = 7) -> dict[str, Any]:
    """Current conditions plus a daily forecast for the best-matching place."""
    try:
        days = max(1, min(int(days), 16))
        places = geocode(city, count=1)
        if not places:
            return {"ok": False, "error_type": "not_found",
                    "error": f"Location '{city}' was not found."}
        place = places[0]
        data = _get(FORECAST_URL, {
            "latitude": place["latitude"],
            "longitude": place["longitude"],
            "current": ",".join([
                "temperature_2m", "apparent_temperature", "relative_humidity_2m",
                "precipitation", "weather_code", "wind_speed_10m", "is_day",
            ]),
            "daily": ",".join([
                "weather_code", "temperature_2m_max", "temperature_2m_min",
                "precipitation_probability_max", "precipitation_sum", "snowfall_sum",
                "wind_speed_10m_max",
            ]),
            "timezone": "auto",
            "forecast_days": days,
        })
    except httpx.HTTPError as exc:
        log.warning("Open-Meteo request failed: %s", exc)
        return {"ok": False, "error_type": "network",
                "error": f"Open-Meteo is unreachable right now ({type(exc).__name__})."}

    cur = data.get("current", {})
    desc, icon = describe_code(cur.get("weather_code"))
    current = {
        "time": cur.get("time"),
        "temperature_c": cur.get("temperature_2m"),
        "feels_like_c": cur.get("apparent_temperature"),
        "humidity_pct": cur.get("relative_humidity_2m"),
        "precipitation_mm": cur.get("precipitation"),
        "wind_kmh": cur.get("wind_speed_10m"),
        "weather_code": cur.get("weather_code"),
        "description": desc,
        "icon": icon,
    }

    d = data.get("daily", {})
    daily = []
    for i, day in enumerate(d.get("time", [])):
        code = d.get("weather_code", [None])[i]
        ddesc, dicon = describe_code(code)
        daily.append({
            "date": day,
            "temp_max_c": d.get("temperature_2m_max", [None])[i],
            "temp_min_c": d.get("temperature_2m_min", [None])[i],
            "precip_probability_pct": (d.get("precipitation_probability_max") or [None] * (i + 1))[i],
            "precip_sum_mm": (d.get("precipitation_sum") or [None] * (i + 1))[i],
            "snowfall_cm": (d.get("snowfall_sum") or [None] * (i + 1))[i],
            "wind_max_kmh": (d.get("wind_speed_10m_max") or [None] * (i + 1))[i],
            "weather_code": code,
            "description": ddesc,
            "icon": dicon,
        })

    return {
        "ok": True,
        "location": place,
        "timezone": data.get("timezone"),
        "current": current,
        "daily": daily,
        "source": "Open-Meteo",
    }


# --------------------------------------------------------------------------
# MCP layer
# --------------------------------------------------------------------------
def build_server():
    from mcp.server.fastmcp import FastMCP

    mcp = FastMCP("open-meteo-weather")

    @mcp.tool()
    def search_location(name: str) -> str:
        """Search for places matching a name (e.g. 'Paris' or 'Paris, France').
        Returns JSON with candidate places and coordinates."""
        try:
            return json.dumps({"ok": True, "places": geocode(name)})
        except httpx.HTTPError as exc:
            return json.dumps({"ok": False, "error_type": "network", "error": str(exc)})

    @mcp.tool()
    def get_weather(city: str, days: int = 7) -> str:
        """Get current weather and a daily forecast (1-16 days) for a city.
        Returns JSON: location, current conditions, daily forecast."""
        return json.dumps(fetch_weather(city, days))

    return mcp


if __name__ == "__main__":
    log.info("Starting Open-Meteo MCP server (stdio)")
    build_server().run()
