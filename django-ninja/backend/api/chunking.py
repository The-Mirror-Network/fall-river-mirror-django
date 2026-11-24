"""Split transcripts and extracted PDF text into RAG chunk rows."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Iterable

from api.rag_constants import CHUNK_CHAR_OVERLAP, CHUNK_CHAR_TARGET

_TIMESTAMP_LINE = re.compile(
    r"^(?:\[)?(?P<ts>(?:\d{1,2}:)?\d{1,2}:\d{2})(?:\])?\s+(?P<text>.+)$"
)


@dataclass(frozen=True)
class TextChunk:
    text: str
    chunk_index: int
    start_char: int | None = None
    end_char: int | None = None
    start_seconds: float | None = None
    end_seconds: float | None = None
    page_number: int | None = None


def _parse_clock(raw: str) -> float | None:
    parts = [int(p) for p in raw.split(":")]
    if len(parts) == 2:
        minutes, seconds = parts
        return float(minutes * 60 + seconds)
    if len(parts) == 3:
        hours, minutes, seconds = parts
        return float(hours * 3600 + minutes * 60 + seconds)
    return None


def _window_text(pieces: list[str]) -> str:
    return re.sub(r"\s+", " ", " ".join(piece.strip() for piece in pieces if piece.strip())).strip()


def _pack_blocks(
    blocks: Iterable[tuple[str, float | None, float | None, int | None]],
    *,
    target: int = CHUNK_CHAR_TARGET,
    overlap: int = CHUNK_CHAR_OVERLAP,
) -> list[TextChunk]:
    packed: list[TextChunk] = []
    current: list[tuple[str, float | None, float | None, int | None]] = []
    current_chars = 0
    char_cursor = 0

    def flush() -> None:
        nonlocal current, current_chars, char_cursor
        if not current:
            return
        text = _window_text(item[0] for item in current)
        if not text:
            current = []
            current_chars = 0
            return
        starts = [item[1] for item in current if item[1] is not None]
        ends = [item[2] for item in current if item[2] is not None]
        pages = [item[3] for item in current if item[3] is not None]
        start_char = char_cursor
        end_char = start_char + len(text)
        packed.append(
            TextChunk(
                text=text,
                chunk_index=len(packed),
                start_char=start_char,
                end_char=end_char,
                start_seconds=starts[0] if starts else None,
                end_seconds=ends[-1] if ends else None,
                page_number=pages[0] if pages else None,
            )
        )
        char_cursor = end_char
        if overlap > 0 and len(text) > overlap:
            tail = text[-overlap:]
            last = current[-1]
            current = [(tail, last[1], last[2], last[3])]
            current_chars = len(tail)
        else:
            current = []
            current_chars = 0

    for text, start, end, page in blocks:
        piece = (text or "").strip()
        if not piece:
            continue
        extra = len(piece) + (1 if current else 0)
        if current and current_chars + extra > target:
            flush()
        current.append((piece, start, end, page))
        current_chars += extra
    flush()
    return packed


def chunk_plain_text(
    content: str,
    *,
    page_number: int | None = None,
    target: int = CHUNK_CHAR_TARGET,
    overlap: int = CHUNK_CHAR_OVERLAP,
) -> list[TextChunk]:
    """Split plain text, preferring timestamp / speaker lines when present."""
    text = (content or "").strip()
    if not text:
        return []

    blocks: list[tuple[str, float | None, float | None, int | None]] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        match = _TIMESTAMP_LINE.match(line)
        if match:
            seconds = _parse_clock(match.group("ts"))
            blocks.append((match.group("text"), seconds, seconds, page_number))
        else:
            blocks.append((line, None, None, page_number))
    if len(blocks) == 1 and len(blocks[0][0]) > target:
        return _split_long_string(blocks[0][0], page_number=page_number, target=target, overlap=overlap)
    return _pack_blocks(blocks, target=target, overlap=overlap)


def _split_long_string(
    text: str,
    *,
    page_number: int | None,
    target: int,
    overlap: int,
) -> list[TextChunk]:
    chunks: list[TextChunk] = []
    start = 0
    while start < len(text):
        end = min(len(text), start + target)
        if end < len(text):
            space = text.rfind(" ", start, end)
            if space > start:
                end = space
        piece = text[start:end].strip()
        if piece:
            chunks.append(
                TextChunk(
                    text=piece,
                    chunk_index=len(chunks),
                    start_char=start,
                    end_char=end,
                    page_number=page_number,
                )
            )
        if end >= len(text):
            break
        start = max(0, end - overlap)
    return chunks


def _snippets_from_payload(payload: Any) -> list[dict[str, Any]] | None:
    if isinstance(payload, list):
        if payload and isinstance(payload[0], dict) and "text" in payload[0]:
            return payload
        return None
    if not isinstance(payload, dict):
        return None
    for key in ("snippets", "transcript", "events"):
        value = payload.get(key)
        if isinstance(value, list) and value and isinstance(value[0], dict) and "text" in value[0]:
            return value
        if isinstance(value, str) and key == "transcript":
            nested = _try_json(value)
            found = _snippets_from_payload(nested) if nested is not None else None
            if found:
                return found
    return None


def _try_json(raw: str) -> Any | None:
    try:
        return json.loads(raw)
    except (TypeError, ValueError, json.JSONDecodeError):
        return None


def chunk_transcript_content(content: str) -> list[TextChunk]:
    """Chunk YouTube JSON snippets or fallback plain/whisper text."""
    raw = (content or "").strip()
    if not raw:
        return []
    payload = _try_json(raw)
    snippets = _snippets_from_payload(payload) if payload is not None else None
    if snippets:
        blocks: list[tuple[str, float | None, float | None, int | None]] = []
        for snippet in snippets:
            text = str(snippet.get("text") or "").strip()
            if not text:
                continue
            start = snippet.get("start")
            duration = snippet.get("duration")
            try:
                start_f = float(start) if start is not None else None
            except (TypeError, ValueError):
                start_f = None
            try:
                end_f = (
                    start_f + float(duration)
                    if start_f is not None and duration is not None
                    else start_f
                )
            except (TypeError, ValueError):
                end_f = start_f
            blocks.append((text, start_f, end_f, None))
        return _pack_blocks(blocks)
    return chunk_plain_text(raw)


def extract_pdf_pages(path: str) -> list[tuple[int, str]]:
    """Return (1-based page number, text) pairs from a PDF file."""
    from pypdf import PdfReader

    reader = PdfReader(path)
    pages: list[tuple[int, str]] = []
    for index, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if text:
            pages.append((index, text))
    return pages


def chunk_pdf_pages(pages: Iterable[tuple[int, str]]) -> list[TextChunk]:
    chunks: list[TextChunk] = []
    for page_number, text in pages:
        for piece in chunk_plain_text(text, page_number=page_number):
            chunks.append(
                TextChunk(
                    text=piece.text,
                    chunk_index=len(chunks),
                    start_char=piece.start_char,
                    end_char=piece.end_char,
                    page_number=page_number,
                )
            )
    return chunks
