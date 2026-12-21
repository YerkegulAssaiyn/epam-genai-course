"""WeatherAgent - answers weather questions using the Open-Meteo MCP server."""
from __future__ import annotations

from datetime import date
from typing import Any

from .base import AgentProfile, AgentResponse, ScopedGateway
from .mcp_client import MCPCallError, ToolGateway

PROFILE = AgentProfile(
    name="WeatherAgent",
    role="Weather specialist",
    goal="Give accurate, concise answers about current weather and the forecast for a place.",
    allowed_servers=frozenset({"weather"}),
    constraints=(
        "Only use data returned by the weather MCP server - never invent numbers.",
        "Forecast horizon is limited to 7 days.",
        "If the location is ambiguous or unknown, ask the user to clarify.",
    ),
)

RAIN_CODES = {51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99}
SNOW_CODES = {71, 73, 75, 77, 85, 86}
FORECAST_DAYS = 7


def _fmt_temp(value: Any) -> str:
    return "–" if value is None else f"{value:.0f}°C"


def _day_name(iso: str, offset: int) -> str:
    pretty = date.fromisoformat(iso).strftime("%a %d %b")
    if offset == 0:
        return f"Today ({pretty})"
    if offset == 1:
        return f"Tomorrow ({pretty})"
    return pretty


def _place_name(loc: dict[str, Any]) -> str:
    parts = [loc.get("name")]
    if loc.get("region") and loc.get("region") != loc.get("name"):
        parts.append(loc["region"])
    if loc.get("country"):
        parts.append(loc["country"])
    return ", ".join(p for p in parts if p)


def rain_verdict(day: dict[str, Any]) -> str:
    prob = day.get("precip_probability_pct") or 0
    mm = day.get("precip_sum_mm") or 0
    snow = day.get("snowfall_cm") or 0
    code = day.get("weather_code")
    if snow >= 0.5 and (day.get("temp_max_c") or 0) <= 1:
        return f"precipitation is expected as **snow** rather than rain (~{snow:.1f} cm, {prob}% chance)"
    if code in RAIN_CODES or mm >= 1 or prob >= 60:
        return f"**yes, rain is likely** ({prob}% chance, ~{mm:.1f} mm) - take an umbrella ☂️"
    if prob >= 30 or mm > 0.2:
        return f"**possibly** ({prob}% chance of precipitation, ~{mm:.1f} mm)"
    return f"**unlikely** ({prob}% chance of precipitation)"


def snow_verdict(day: dict[str, Any]) -> str:
    snow = day.get("snowfall_cm") or 0
    prob = day.get("precip_probability_pct") or 0
    code = day.get("weather_code")
    if snow >= 0.5 or code in SNOW_CODES:
        return f"**yes, snow is expected** (~{snow:.1f} cm) ❄️"
    if snow > 0 or (prob >= 30 and (day.get("temp_max_c") or 99) <= 1):
        return f"**possibly** - light snow can't be ruled out ({prob}% chance of precipitation)"
    return "**unlikely**"


def day_line(day: dict[str, Any], offset: int, focus: str) -> str:
    head = f"{day['icon']} **{_day_name(day['date'], offset)}**"
    if focus == "rain":
        return f"{head}: {rain_verdict(day)}"
    if focus == "snow":
        return f"{head}: {snow_verdict(day)}"
    line = (f"{head}: {day['description'].lower()}, {_fmt_temp(day['temp_min_c'])} … "
            f"{_fmt_temp(day['temp_max_c'])}, {day.get('precip_probability_pct') or 0}% chance of precipitation")
    if focus == "wind" and day.get("wind_max_kmh") is not None:
        line += f", wind up to {day['wind_max_kmh']:.0f} km/h"
    return line


class WeatherAgent:
    profile = PROFILE

    def __init__(self, gateway: ToolGateway):
        self.tools = ScopedGateway(gateway, PROFILE)

    def answer(self, city: str, day_offsets: list[int] | None, focus: str = "general",
               day_label: str | None = None) -> AgentResponse:
        try:
            data, via = self.tools.call("weather", "get_weather", {"city": city, "days": FORECAST_DAYS})
        except MCPCallError as exc:
            return AgentResponse("weather", "error",
                                 f"⚠️ The weather service is unavailable right now ({exc}).")

        if not data.get("ok"):
            if data.get("error_type") == "not_found":
                text = (f"🤔 I couldn't find a place called **{city}**. Check the spelling, "
                        f"or add a country - e.g. *“weather in Paris, France”*.")
                return AgentResponse("weather", "clarify", text, data={"needs": "city"}, via=via)
            return AgentResponse("weather", "error",
                                 f"⚠️ {data.get('error', 'Weather data is unavailable.')} Please try again shortly.",
                                 via=via)

        return AgentResponse("weather", "weather", self._compose(data, day_offsets, focus),
                             data={**data, "focus_days": day_offsets or [0]}, via=via)

    def _compose(self, data: dict[str, Any], offsets: list[int] | None, focus: str) -> str:
        place = _place_name(data["location"])
        cur, daily = data["current"], data["daily"]
        lines: list[str] = []

        if offsets is None or (offsets == [0] and focus in ("general", "temperature", "wind")):
            today = daily[0] if daily else {}
            lines.append(
                f"{cur['icon']} Right now in **{place}**: **{_fmt_temp(cur['temperature_c'])}**, "
                f"{cur['description'].lower()} (feels like {_fmt_temp(cur['feels_like_c'])}). "
                f"Humidity {cur.get('humidity_pct', '–')}%, wind {cur.get('wind_kmh') or 0:.0f} km/h."
            )
            if today:
                lines.append(f"Today: {_fmt_temp(today['temp_min_c'])} … {_fmt_temp(today['temp_max_c'])}, "
                             f"{today.get('precip_probability_pct') or 0}% chance of precipitation.")
            if focus in ("rain", "snow") and today:
                lines.append(day_line(today, 0, focus))
            return "\n\n".join(lines)

        valid = [o for o in offsets if 0 <= o < len(daily)]
        lines.append(f"Forecast for **{place}**:")
        for offset in valid:
            lines.append("- " + day_line(daily[offset], offset, focus))
        if len(valid) < len(offsets):
            lines.append(f"_I can only forecast up to {len(daily)} days ahead._")
        return "\n".join(lines)
