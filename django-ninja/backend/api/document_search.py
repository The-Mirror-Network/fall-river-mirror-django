"""Keyword search over stored agenda and minutes text."""

from __future__ import annotations

from pathlib import Path

from django.conf import settings

from api.models import AgendaChunk, MeetingMinuteChunk
from api.retrieve import _keyword_filter, _keyword_row_score, chat_search_needles

_SNIPPET_CHARS = 320


def search_civic_documents(query: str, limit: int = 8) -> list[dict]:
    """Best matching page from each agenda or minutes file."""
    terms = chat_search_needles(query or "")
    if not terms or limit <= 0:
        return []
    found: list[tuple[float, str, object]] = []
    for model, kind in ((AgendaChunk, "agenda"), (MeetingMinuteChunk, "minutes")):
        rows = list(
            model.objects.filter(_keyword_filter(terms, "text"))
            .select_related("committee")
            .order_by("id")[:300]
        )
        best: dict[str, tuple[float, object]] = {}
        for row in rows:
            score = _keyword_row_score(row.text or "", terms)
            if score <= 0:
                continue
            current = best.get(row.source_path)
            if current is None or score > current[0]:
                best[row.source_path] = (score, row)
        for score, row in best.values():
            found.append((score, kind, row))
    found.sort(key=lambda item: item[0], reverse=True)
    results = []
    for _score, kind, row in found[:limit]:
        text = " ".join((row.text or "").split())
        if len(text) > _SNIPPET_CHARS:
            text = text[: _SNIPPET_CHARS - 1].rstrip() + "…"
        committee = row.committee.name if row.committee_id and row.committee else ""
        results.append(
            {
                "kind": kind,
                "title": "Minutes" if kind == "minutes" else "Agenda",
                "summary": text,
                "category": committee,
                "meeting_date": row.meeting_date or "",
                "page_number": row.page_number,
                "row_id": row.pk,
                "slug": "",
                "published_at": "",
            }
        )
    return results


def civic_pdf_path(kind: str, row_id: int) -> Path:
    """Path to the stored PDF for one search hit, limited to the ingest folder."""
    model = {"agenda": AgendaChunk, "minutes": MeetingMinuteChunk}.get(kind)
    if model is None:
        raise FileNotFoundError(kind)
    source = model.objects.filter(pk=row_id).values_list("source_path", flat=True).first()
    if not source:
        raise FileNotFoundError(row_id)
    root = Path(settings.PDF_INGEST_DIR).resolve()
    path = Path(source).resolve()
    if not path.is_file() or (path != root and root not in path.parents):
        raise FileNotFoundError(source)
    return path
