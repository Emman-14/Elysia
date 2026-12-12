from __future__ import annotations

from datetime import datetime
import logging
import urllib.parse
import webbrowser

import requests

from elysia import net

log = logging.getLogger(__name__)

_WEATHER_CODES = {
    0: "clear sky",
    1: "mainly clear",
    2: "partly cloudy",
    3: "overcast",
    45: "foggy",
    48: "depositing rime fog",
    51: "light drizzle",
    53: "moderate drizzle",
    55: "dense drizzle",
    56: "light freezing drizzle",
    57: "dense freezing drizzle",
    61: "slight rain",
    63: "moderate rain",
    65: "heavy rain",
    66: "light freezing rain",
    67: "heavy freezing rain",
    71: "slight snow",
    73: "moderate snow",
    75: "heavy snow",
    77: "snow grains",
    80: "slight rain showers",
    81: "moderate rain showers",
    82: "violent rain showers",
    85: "slight snow showers",
    86: "heavy snow showers",
    95: "a thunderstorm",
    96: "a thunderstorm with slight hail",
    99: "a thunderstorm with heavy hail",
}


def get_time() -> str:
    now = datetime.now()
    time_str = now.strftime("%I:%M %p").lstrip("0")
    date_str = now.strftime("%A, %B %d").replace(" 0", " ")
    return f"It's {time_str} on {date_str}."


def open_website(url: str) -> str:
    target = (url or "").strip()
    if not target:
        return "Please tell me which website to open."
    if not target.startswith(("http://", "https://")):
        if "." not in target:
            target = f"https://www.{target}.com"
        else:
            target = f"https://{target}"
    webbrowser.open(target)
    return f"Opening {target}."


def web_search(query: str) -> str:
    q = (query or "").strip()
    if not q:
        return "Please tell me what to search for."
    if not net.is_online():
        return "I'm offline right now, so I can't run a web search."
    url = "https://www.google.com/search?q=" + urllib.parse.quote_plus(q)
    webbrowser.open(url)
    return f"Searching Google for {q}."


def get_weather(city: str | None = None, default_city: str = "") -> str:
    if not net.is_online():
        return "I'm offline right now."

    chosen = (city or default_city or "").strip()
    lat: float | None = None
    lon: float | None = None
    place_label = chosen

    try:
        if chosen:
            geo = requests.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={"name": chosen, "count": 1, "language": "en"},
                timeout=5,
            )
            geo.raise_for_status()
            results = geo.json().get("results") or []
            if not results:
                return f"I couldn't find weather data for {chosen}."
            lat = float(results[0]["latitude"])
            lon = float(results[0]["longitude"])
            place_label = results[0].get("name", chosen)
        else:
            ip_resp = requests.get("http://ip-api.com/json", timeout=5)
            ip_resp.raise_for_status()
            ip_data = ip_resp.json()
            lat = float(ip_data["lat"])
            lon = float(ip_data["lon"])
            place_label = ip_data.get("city") or "your area"

        wx = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": lat,
                "longitude": lon,
                "current": "temperature_2m,weather_code,wind_speed_10m",
            },
            timeout=5,
        )
        wx.raise_for_status()
        current = wx.json().get("current") or {}
        temp = current.get("temperature_2m")
        code = int(current.get("weather_code", -1))
        wind = current.get("wind_speed_10m")
        desc = _WEATHER_CODES.get(code, "fair conditions")
        return (
            f"In {place_label}, it's currently {temp:.0f} degrees Celsius with {desc} "
            f"and wind at {wind:.0f} kilometers per hour."
        )
    except Exception as exc:
        log.warning("Weather lookup failed: %s", exc)
        return "I couldn't fetch the weather right now."
