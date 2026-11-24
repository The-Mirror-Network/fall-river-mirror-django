"""Delayed quotes for the masthead ticker (Yahoo Finance chart API)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
import json
import logging
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from django.core.cache import cache

logger = logging.getLogger(__name__)

CACHE_KEY = "markets:quotes:v1"
CACHE_TTL = 60
_CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?interval=1d&range=5d"
_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
_TIMEOUT = 6.0

TICKERS: tuple[tuple[str, str], ...] = (
    ("BTC-USD", "BTC"),
    ("GC=F", "GOLD"),
    ("^GSPC", "S&P"),
    ("QQQ", "QQQ"),
    ("VOO", "VOO"),
    ("^VIX", "VIX"),
    ("^IXIC", "NASDAQ"),
)


@dataclass(frozen=True)
class Quote:
    label: str
    symbol: str
    price: float
    change_pct: float


def parse_chart(payload: dict[str, Any], symbol: str, label: str) -> Quote | None:
    """Read last price and session change from a Yahoo chart payload."""
    result = (payload.get("chart") or {}).get("result") or []
    if not result:
        return None
    meta = result[0].get("meta") or {}
    price = _number(meta.get("regularMarketPrice"))
    previous = _number(meta.get("chartPreviousClose")) or _number(
        meta.get("previousClose")
    )
    if price is None:
        closes = ((result[0].get("indicators") or {}).get("quote") or [{}])[0].get(
            "close"
        ) or []
        for value in reversed(closes):
            price = _number(value)
            if price is not None:
                break
    if price is None:
        return None
    change_pct = 0.0
    if previous and previous != 0:
        change_pct = ((price - previous) / previous) * 100
    return Quote(label=label, symbol=symbol, price=price, change_pct=change_pct)


def fetch_quotes() -> list[Quote]:
    """Fetch the configured tickers, keeping masthead order."""
    found: dict[str, Quote] = {}
    with ThreadPoolExecutor(max_workers=len(TICKERS)) as pool:
        futures = {
            pool.submit(_fetch_one, symbol, label): symbol for symbol, label in TICKERS
        }
        for future in as_completed(futures):
            quote = future.result()
            if quote is not None:
                found[quote.symbol] = quote
    return [found[symbol] for symbol, _label in TICKERS if symbol in found]


def cached_quotes() -> tuple[list[Quote], str]:
    cached = cache.get(CACHE_KEY)
    if isinstance(cached, list):
        return cached, ""
    try:
        items = fetch_quotes()
    except Exception as exc:
        logger.exception("market quotes failed")
        return [], str(exc) or "Quotes unavailable"
    cache.set(CACHE_KEY, items, CACHE_TTL)
    return items, ""


def _fetch_one(symbol: str, label: str) -> Quote | None:
    url = _CHART_URL.format(symbol=quote(symbol, safe=""))
    try:
        payload = _get_json(url)
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
        logger.warning("market quote failed symbol=%s: %s", symbol, exc)
        return None
    return parse_chart(payload, symbol, label)


def _get_json(url: str) -> dict[str, Any]:
    request = Request(
        url,
        headers={
            "User-Agent": _USER_AGENT,
            "Accept": "application/json",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    with urlopen(request, timeout=_TIMEOUT) as response:
        return json.loads(response.read().decode("utf-8"))


def _number(value: Any) -> float | None:
    try:
        if value is None:
            return None
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:  # NaN
        return None
    return number
