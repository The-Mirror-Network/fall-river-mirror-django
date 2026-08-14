"""Map free-text category labels onto the active taxonomy pack."""

from __future__ import annotations

import re

from app.data.taxonomies.registry import get_category_taxonomy

_DATE_PREFIX = re.compile(
    r"^(?:\d{1,2}[./-]\d{1,2}[./-]\d{2,4}|\d{4}[./-]\d{1,2}[./-]\d{1,2})\s+"
)
_LEADING_JUNK = re.compile(r"^[\s\-_–—:|]+")
_MULTI_SPACE = re.compile(r"\s+")
_SPORTS_RE = re.compile(
    r"(?i)\b("
    r"soccer|football|basketball|baseball|softball|volleyball|"
    r"hockey|lacrosse|tennis|golf|wrestling|cheerleading|sports|"
    r"cross[\s-]?country|track\s+and\s+field|varsity|"
    r"hilltoppers|bengals|whalers|durfee\s+vs|diman\s+vs|"
    r"five-set|walk-off"
    r")\b"
)
_SPORTS_SCHOOL_RE = re.compile(
    r"(?i)\b(durfee|diman|hilltoppers|bengals|whalers|brockton|dartmouth)\b"
)
_SPORTS_SCORE_RE = re.compile(r"\b\d{1,3}-\d{1,3}\b")
SPORTS_NAME = "Sports"


def normalize_key(raw: str) -> str:
    """Lowercase key used for alias lookup."""
    text = (raw or "").strip()
    text = _DATE_PREFIX.sub("", text)
    text = _LEADING_JUNK.sub("", text)
    text = text.replace("–", "-").replace("—", "-")
    text = text.replace("&", " and ")
    text = _MULTI_SPACE.sub(" ", text).strip(" -")
    return text.casefold()


def strip_boilerplate(text: str) -> str:
    """Remove common municipal title prefixes, then re-trim."""
    t = text
    # Repeat a few times for stacked prefixes.
    for _ in range(3):
        prev = t
        t = re.sub(r"(?i)^fall\s+river\s+", "", t).strip(" -")
        t = re.sub(r"(?i)^city\s+council\s*[-:]\s*", "", t).strip(" -")
        t = re.sub(r"(?i)^committee\s+on\s+", "", t).strip(" -")
        t = re.sub(r"(?i)^subcommittee\s+on\s+", "", t).strip(" -")
        if t == prev:
            break
    return t


def looks_like_sports(text: str) -> bool:
    """True when ``text`` is a game, match, or athletics label."""
    blob = text or ""
    if _SPORTS_RE.search(blob):
        return True
    return bool(_SPORTS_SCHOOL_RE.search(blob) and _SPORTS_SCORE_RE.search(blob))


def canonicalize_category(raw: str, hint: str = "") -> str:
    """Return a canonical taxonomy name for ``raw`` (aggressive shoehorn).

    ``hint`` (article title / video title) is only used when the category
    itself would otherwise land on the catch-all, so committee meetings
    that mention athletics stay on their board.
    """
    tax = get_category_taxonomy()
    original = (raw or "").strip()
    if not original:
        if looks_like_sports(hint) and SPORTS_NAME in tax.names:
            return SPORTS_NAME
        return tax.catch_all
    if tax.is_canonical(original) and original != tax.catch_all:
        return original
    if looks_like_sports(original) and SPORTS_NAME in tax.names:
        return SPORTS_NAME

    key = normalize_key(original)
    if key in tax.aliases:
        mapped = tax.aliases[key]
        if mapped != tax.catch_all:
            return mapped

    # Exact case-insensitive match against pack names.
    by_lower = {n.casefold(): n for n in tax.names}
    if key in by_lower and by_lower[key] != tax.catch_all:
        return by_lower[key]

    stripped = strip_boilerplate(original)
    stripped_key = normalize_key(stripped)
    if stripped_key in tax.aliases:
        mapped = tax.aliases[stripped_key]
        if mapped != tax.catch_all:
            return mapped
    if stripped_key in by_lower and by_lower[stripped_key] != tax.catch_all:
        return by_lower[stripped_key]

    # Longest unique substring match against canonical names.
    haystack = stripped_key or key
    matches = [
        name
        for name in tax.names
        if name.casefold() in haystack or haystack in name.casefold()
    ]
    if len(matches) == 1 and matches[0] != tax.catch_all:
        return matches[0]
    if matches:
        best = max(matches, key=len)
        if best != tax.catch_all:
            return best

    if looks_like_sports(hint) and SPORTS_NAME in tax.names:
        return SPORTS_NAME
    return tax.catch_all
