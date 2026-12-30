"""Weather lookup using Open-Meteo (free for non-commercial use, no API key)."""

from __future__ import annotations

from typing import Any

import requests

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
TIMEOUT_SECONDS = 10


def _parse_coordinates(location: str) -> tuple[float, float] | None:
    """Return (latitude, longitude) for text like "5.6, -0.19", else None."""
    parts = location.split(",")
    if len(parts) != 2:
        return None
    try:
        lat, lon = float(parts[0]), float(parts[1])
    except ValueError:
        return None
    return (lat, lon) if abs(lat) <= 90 and abs(lon) <= 180 else None


def _get_json(url: str, params: dict[str, Any]) -> dict[str, Any]:
    response = requests.get(url, params=params, timeout=TIMEOUT_SECONDS)
    response.raise_for_status()
    return response.json()


def fetch_weather(location: str) -> dict[str, Any]:
    """Current weather for a city name or "latitude, longitude". Blocks while loading."""
    location = location.strip()
    if not location:
        return {"ok": False, "error": "no_location",
                "message": "Give a city, or set DEFAULT_LOCATION in config.py."}
    try:
        coordinates = _parse_coordinates(location)
        if coordinates:
            (lat, lon), place = coordinates, location
        else:
            matches = _get_json(GEOCODING_URL, {"name": location, "count": 1}).get("results")
            if not matches:
                return {"ok": False, "error": "location_not_found", "location": location}
            match = matches[0]
            lat, lon = match["latitude"], match["longitude"]
            place = ", ".join(p for p in (match["name"], match.get("country")) if p)

        current = _get_json(FORECAST_URL, {
            "latitude": lat,
            "longitude": lon,
            "current": "temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m",
            "timezone": "auto",
        })["current"]
        return {
            "ok": True,
            "location": place,
            "local_time": current["time"],
            "temperature_c": current["temperature_2m"],
            "humidity_percent": current["relative_humidity_2m"],
            "precipitation_mm": current["precipitation"],
            "raining": current["precipitation"] > 0,
            "wind_kmh": current["wind_speed_10m"],
        }
    except requests.RequestException as exc:
        return {"ok": False, "error": "weather_service_unavailable", "message": str(exc)}
    except (KeyError, TypeError, ValueError) as exc:
        return {"ok": False, "error": "unexpected_weather_response", "message": repr(exc)}
