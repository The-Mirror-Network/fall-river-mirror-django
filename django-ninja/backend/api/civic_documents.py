"""City Council agenda and minutes PDFs from the Fall River listing page."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from urllib.parse import quote, unquote, urljoin, urlsplit, urlunsplit
from urllib.request import Request, urlopen

from api.rag_constants import SOURCE_AGENDAS, SOURCE_MINUTES

LISTING_URL = "https://www.fallriverma.gov/government/city_council/city_council_agendas.php"
USER_AGENT = "FallRiverMirror/civic-pdfs"
_DATE = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{2,4})")


class CivicPdfError(Exception):
    """The listing, a download, or page-reading failed."""


@dataclass(frozen=True)
class CivicDocument:
    kind: str
    url: str
    label: str
    meeting_date: str
    meeting_note: str


def fetch_listing(url: str = LISTING_URL):
    """Download the agendas page. Returns a Scrapling selector."""
    from scrapling.fetchers import Fetcher

    page = Fetcher.get(url, stealthy_headers=True)
    status = int(getattr(page, "status", 200) or 200)
    if status >= 400:
        raise CivicPdfError(f"Listing page returned {status}")
    return page


def parse_civic_listing(page, page_url: str = LISTING_URL) -> list[CivicDocument]:
    """Read agenda and minutes links out of one listing page."""
    if isinstance(page, (str, bytes)):
        from scrapling import Selector

        page = Selector(page, url=page_url)
    documents: list[CivicDocument] = []
    seen: set[str] = set()
    for table in page.css("table"):
        cells = table.css("td")
        if len(cells) < 2:
            continue
        meeting_date, meeting_note = _meeting_date(str(cells[0].text or ""))
        if not meeting_date:
            continue
        for cell in cells[1:]:
            for link in cell.css("a"):
                href = _href(link)
                label = " ".join(str(link.text or "").split())
                kind = _kind(label, href)
                if not kind:
                    continue
                url = absolute_pdf_url(href, page_url)
                if url in seen:
                    continue
                seen.add(url)
                documents.append(
                    CivicDocument(
                        kind=kind,
                        url=url,
                        label=label or kind,
                        meeting_date=meeting_date,
                        meeting_note=meeting_note,
                    )
                )
    return documents


def select_documents(
    documents: list[CivicDocument],
    *,
    meetings: int = 2,
    dates: list[str] | None = None,
) -> list[CivicDocument]:
    """Keep a few meetings. Prefer ones that have both an agenda and minutes."""
    if dates:
        wanted = {date.strip() for date in dates if date.strip()}
        return [doc for doc in documents if doc.meeting_date in wanted]
    if meetings <= 0:
        return list(documents)
    by_date: dict[str, list[CivicDocument]] = {}
    order: list[str] = []
    for doc in documents:
        if doc.meeting_date not in by_date:
            by_date[doc.meeting_date] = []
            order.append(doc.meeting_date)
        by_date[doc.meeting_date].append(doc)
    chosen: list[str] = []
    for meeting_date in order:
        kinds = {doc.kind for doc in by_date[meeting_date]}
        if SOURCE_AGENDAS in kinds and SOURCE_MINUTES in kinds:
            chosen.append(meeting_date)
        if len(chosen) >= meetings:
            break
    if not chosen:
        chosen = order[:meetings]
    wanted = set(chosen)
    return [doc for doc in documents if doc.meeting_date in wanted]


def absolute_pdf_url(href: str, page_url: str) -> str:
    joined = urljoin(page_url, (href or "").strip())
    parts = urlsplit(joined)
    path = quote(unquote(parts.path), safe="/")
    return urlunsplit((parts.scheme, parts.netloc, path, parts.query, ""))


def file_name_for(doc: CivicDocument) -> str:
    digest = hashlib.sha256(doc.url.encode()).hexdigest()[:8]
    label = re.sub(r"[^a-z0-9]+", "-", doc.label.lower()).strip("-") or doc.kind
    return f"{doc.meeting_date}-{label}-{digest}.pdf"


def download_pdf(url: str, dest: Path) -> str:
    """Save a PDF and return its sha256 hex digest."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    request = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=180) as response:
        data = response.read()
    if not data.startswith(b"%PDF"):
        raise CivicPdfError(f"Not a PDF: {url}")
    dest.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


_WORD = re.compile(r"[A-Za-z]{4,}")
_SPARSE_WORDS = 12


def readable_word_count(text: str) -> int:
    """Words long enough to be a name or a table cell, not OCR dust."""
    return len(_WORD.findall(text or ""))


def page_is_sparse(text: str) -> bool:
    return readable_word_count(text) < _SPARSE_WORDS


def turn_is_worth_keeping(current: str, turned: str) -> bool:
    """A turn earns its place when it produces real words the first read missed."""
    now = readable_word_count(current)
    found = readable_word_count(turned)
    return found >= _SPARSE_WORDS and found >= max(1, now) * 3


def ocr_pdf(source: Path, dest: Path) -> None:
    """Read photographed pages into a PDF that has real text."""
    program = shutil.which("ocrmypdf")
    if not program:
        raise CivicPdfError(
            "ocrmypdf is not installed. The city PDFs are photographs of pages, "
            "so the words cannot be searched until they are read."
        )
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            program,
            "--force-ocr",
            "--output-type",
            "pdf",
            "--optimize",
            "0",
            "--jobs",
            "2",
            str(source),
            str(dest),
        ],
        check=True,
    )
    straighten_sparse_pages(dest, program)


def straighten_sparse_pages(path: Path, program: str | None = None) -> list[int]:
    """Turn pages that came back nearly blank and keep the read with real words."""
    from pypdf import PdfReader, PdfWriter

    program = program or shutil.which("ocrmypdf")
    if not program:
        raise CivicPdfError("ocrmypdf is not installed.")
    reader = PdfReader(str(path))
    chosen: dict[int, Path] = {}
    work = Path(tempfile.mkdtemp(prefix="straighten-"))
    try:
        for index, page in enumerate(reader.pages):
            current = page.extract_text() or ""
            if not page_is_sparse(current):
                continue
            best_words = readable_word_count(current)
            best_path: Path | None = None
            best_text = current
            for degrees in (90, 180, 270):
                dest = work / f"p{index}-{degrees}.pdf"
                try:
                    text = _read_turned_page(page, degrees, dest, program)
                except subprocess.CalledProcessError:
                    continue
                if readable_word_count(text) > best_words and turn_is_worth_keeping(current, text):
                    best_words = readable_word_count(text)
                    best_path = dest
                    best_text = text
            if best_path is not None:
                chosen[index] = best_path
                print(
                    f"Turned page {index + 1} of {path.name}: {readable_word_count(best_text)} words",
                    flush=True,
                )
        if not chosen:
            return []
        reader = PdfReader(str(path))
        writer = PdfWriter()
        for index, page in enumerate(reader.pages):
            if index in chosen:
                writer.add_page(PdfReader(str(chosen[index])).pages[0])
            else:
                writer.add_page(page)
        temp = path.with_suffix(".straight.pdf")
        writer.write(temp)
        temp.replace(path)
        return [index + 1 for index in sorted(chosen)]
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _read_turned_page(page, degrees: int, dest: Path, program: str) -> str:
    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter()
    writer.add_page(page)
    writer.pages[0].rotate(degrees)
    raw = dest.with_suffix(".raw.pdf")
    writer.write(raw)
    subprocess.run(
        [
            program,
            "--force-ocr",
            "--output-type",
            "pdf",
            "--optimize",
            "0",
            "--jobs",
            "1",
            str(raw),
            str(dest),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    raw.unlink(missing_ok=True)
    return PdfReader(str(dest)).pages[0].extract_text() or ""


def load_manifest(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def save_manifest(path: Path, manifest: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(manifest, indent=2, sort_keys=True))
    temporary.replace(path)


def store_chunks(path: Path, *, kind: str, meeting_date: str, committee_name: str) -> tuple[int, int, int]:
    from api.chunking import chunk_pdf_pages, extract_pdf_pages
    from api.models import AgendaChunk, MeetingMinuteChunk
    from api.models.category import resolve_category

    model = AgendaChunk if kind == SOURCE_AGENDAS else MeetingMinuteChunk
    source_path = str(Path(path).resolve())
    pages = extract_pdf_pages(source_path)
    pieces = chunk_pdf_pages(pages)
    committee = resolve_category(committee_name) if committee_name else None
    model.objects.filter(source_path=source_path).delete()
    model.objects.bulk_create(
        [
            model(
                source_path=source_path,
                meeting_date=meeting_date,
                committee=committee,
                page_number=piece.page_number,
                chunk_index=piece.chunk_index,
                text=piece.text,
            )
            for piece in pieces
        ]
    )
    characters = sum(len(text) for _, text in pages)
    return len(pieces), len(pages), characters


def sync_documents(
    documents: list[CivicDocument] | None = None,
    *,
    root: Path,
    meetings: int = 0,
    dates: list[str] | None = None,
    listing_url: str = LISTING_URL,
    committee: str = "City Council",
    ocr: bool = True,
    ingest: bool = True,
    embed: bool = True,
    force: bool = False,
) -> dict:
    """Download every chosen agenda and minutes file that is not already saved.

    ``meetings`` of 0 keeps the whole listing. Files already on disk are left
    alone, so a later run picks up whatever is still missing.
    """
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    manifest_path = root / "manifest.json"
    manifest = load_manifest(manifest_path)
    if documents is None:
        page = fetch_listing(listing_url)
        documents = parse_civic_listing(page, listing_url)
    chosen = select_documents(documents, meetings=meetings, dates=dates)
    status = {
        "running": True,
        "found": len(documents),
        "chosen": len(chosen),
        "saved": 0,
        "already_saved": 0,
        "stored": 0,
        "failed": 0,
        "last": "",
        "errors": [],
    }
    _write_sync_status(root, status)
    for doc in chosen:
        try:
            line, stored = _sync_one(
                doc,
                root,
                manifest,
                committee=committee,
                ocr=ocr,
                ingest=ingest,
                embed=embed,
                force=force,
            )
            status["last"] = line
            if line.startswith("Saved "):
                status["saved"] += 1
            elif line.startswith("Already saved "):
                status["already_saved"] += 1
            status["stored"] += stored
            print(line, flush=True)
        except (CivicPdfError, subprocess.CalledProcessError, OSError) as exc:
            status["failed"] += 1
            message = f"{doc.meeting_date} {doc.label}: {exc}"
            status["errors"] = (status["errors"] + [message])[-10:]
            status["last"] = message
            print(message, flush=True)
        save_manifest(manifest_path, manifest)
        _write_sync_status(root, status)
    status["running"] = False
    if not chosen:
        status["last"] = "No agenda or minutes links found."
    _write_sync_status(root, status)
    return status


def _sync_one(
    doc: CivicDocument,
    root: Path,
    manifest: dict,
    *,
    committee: str,
    ocr: bool,
    ingest: bool,
    embed: bool,
    force: bool,
) -> tuple[str, int]:
    dest = root / doc.kind / file_name_for(doc)
    entry = manifest.get(doc.url) or {}
    if force or not dest.exists() or not entry.get("sha256"):
        digest = download_pdf(doc.url, dest)
        line = f"Saved {doc.kind} {doc.meeting_date} {doc.label} ({dest.stat().st_size} bytes)"
    else:
        digest = entry["sha256"]
        line = f"Already saved {doc.kind} {doc.meeting_date} {doc.label}"
    readable = dest
    if ocr:
        ocr_dest = dest.with_suffix(".ocr.pdf")
        if force or entry.get("ocr_for_sha256") != digest or not ocr_dest.exists():
            ocr_pdf(dest, ocr_dest)
        readable = ocr_dest
    manifest[doc.url] = {
        "url": doc.url,
        "sha256": digest,
        "kind": doc.kind,
        "meeting_date": doc.meeting_date,
        "meeting_note": doc.meeting_note,
        "label": doc.label,
        "path": str(dest),
        "ocr_path": str(readable) if readable != dest else "",
        "ocr_for_sha256": digest if readable != dest else "",
    }
    if not ingest:
        return line, 0
    pieces, _pages, _characters = store_chunks(
        readable,
        kind=doc.kind,
        meeting_date=doc.meeting_date,
        committee_name=committee,
    )
    if embed and pieces:
        from api.embeddings import EmbeddingError
        from api.models import AgendaChunk, MeetingMinuteChunk
        from api.vector_write import embed_queryset

        model = AgendaChunk if doc.kind == SOURCE_AGENDAS else MeetingMinuteChunk
        try:
            embed_queryset(model.objects.filter(source_path=str(readable.resolve())))
        except EmbeddingError as exc:
            raise CivicPdfError(f"Could not build search vectors: {exc}") from exc
    return line, pieces


def _write_sync_status(root: Path, status: dict) -> None:
    path = Path(root) / "sync-status.json"
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(status, indent=2, sort_keys=True))
    temporary.replace(path)


def _href(link) -> str:
    got = link.css("::attr(href)").get()
    if got:
        return str(got).strip()
    attrib = getattr(link, "attrib", None) or {}
    return str(attrib.get("href") or "").strip()


def _kind(label: str, href: str) -> str | None:
    if not href or href.startswith("#"):
        return None
    path = unquote(urlsplit(href).path).lower()
    if not path.endswith(".pdf"):
        return None
    text = f"{label} {path}".lower()
    if "minute" in text:
        return SOURCE_MINUTES
    if "agenda" in text:
        return SOURCE_AGENDAS
    return None


def _meeting_date(text: str) -> tuple[str, str]:
    match = _DATE.search(text or "")
    if not match:
        return "", ""
    month, day, year = (int(match.group(index)) for index in (1, 2, 3))
    if year < 100:
        year += 2000
    try:
        meeting = date(year, month, day)
    except ValueError:
        return "", ""
    note = " ".join(_DATE.sub("", text).split())
    return meeting.isoformat(), note
