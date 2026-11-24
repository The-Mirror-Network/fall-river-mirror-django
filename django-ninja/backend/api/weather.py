"""Fall River conditions for the masthead (Open-Meteo, no API key)."""

from __future__ import annotations

from dataclasses import dataclass
import json
import logging
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.core.cache import cache

logger = logging.getLogger(__name__)

CACHE_KEY = "weather:fall-river:v1"
CACHE_TTL = 600
LOCATION = "Fall River"
LATITUDE = 41.7015
LONGITUDE = -71.15505
_FORECAST_URL = (
    "https://api.open-meteo.com/v1/forecast"
    f"?latitude={LATITUDE}&longitude={LONGITUDE}"
    "&current=temperature_2m,weather_code"
    "&daily=temperature_2m_max,temperature_2m_min"
    "&temperature_unit=fahrenheit"
    "&timezone=America%2FNew_York"
    "&forecast_days=1"
)
_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
_TIMEOUT = 6.0


@dataclass(frozen=True)
class Conditions:
    location: str
    temp_f: int
    high_f: int
    low_f: int
    condition: str


def condition_label(code: int) -> str:
    if code == 0:
        return "Clear"
    if code == 1:
        return "Fair"
    if code in (2, 3):
        return "Cloudy"
    if code in (45, 48):
        return "Fog"
    if code in (51, 53, 55, 56, 57):
        return "Drizzle"
    if code in (61, 63, 65, 66, 67, 80, 81, 82):
        return "Rain"
    if code in (71, 73, 75, 77, 85, 86):
        return "Snow"
    if code in (95, 96, 99):
        return "Storm"
    return "Fair"


def parse_forecast(payload: dict[str, Any]) -> Conditions | None:
    current = payload.get("current") or {}
    daily = payload.get("daily") or {}
    temp = _int(current.get("temperature_2m"))
    code = _int(current.get("weather_code"))
    highs = daily.get("temperature_2m_max") or []
    lows = daily.get("temperature_2m_min") or []
    high = _int(highs[0]) if highs else None
    low = _int(lows[0]) if lows else None
    if temp is None or code is None:
        return None
    return Conditions(
        location=LOCATION,
        temp_f=temp,
        high_f=high if high is not None else temp,
        low_f=low if low is not None else temp,
        condition=condition_label(code),
    )


def fetch_conditions() -> Conditions | None:
    try:
        payload = _get_json(_FORECAST_URL)
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
        logger.warning("weather fetch failed: %s", exc)
        return None
    return parse_forecast(payload)


def cached_conditions() -> tuple[Conditions | None, str]:
    cached = cache.get(CACHE_KEY)
    if isinstance(cached, Conditions):
        return cached, ""
    try:
        conditions = fetch_conditions()
    except Exception as exc:
        logger.exception("weather fetch failed")
        return None, str(exc) or "Weather unavailable"
    if conditions is None:
        return None, "Weather unavailable"
    cache.set(CACHE_KEY, conditions, CACHE_TTL)
    return conditions, ""


def _get_json(url: str) -> dict[str, Any]:
    request = Request(
        url,
        headers={
            "User-Agent": _USER_AGENT,
            "Accept": "application/json",
        },
    )
    with urlopen(request, timeout=_TIMEOUT) as response:
        return json.loads(response.read().decode("utf-8"))


def _int(value: Any) -> int | None:
    try:
        if value is None:
            return None
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:
        return None
    return int(round(number))
