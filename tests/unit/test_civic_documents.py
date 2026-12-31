"""Parser tests for the City Council agenda listing. No network."""

from api.civic_documents import (
    CivicDocument,
    absolute_pdf_url,
    file_name_for,
    page_is_sparse,
    parse_civic_listing,
    select_documents,
    sync_documents,
    turn_is_worth_keeping,
)
from api.rag_constants import SOURCE_AGENDAS, SOURCE_MINUTES

PAGE = "https://www.fallriverma.gov/government/city_council/city_council_agendas.php"

LISTING = """
<table>
  <tr>
    <td>10/27/26</td>
    <td><a href="https://www.fallriverma.gov/City Council Agendas/2026/10-27-26/Agenda Packet.pdf?t=1">Agenda Packet</a></td>
    <td><a href="https://www.youtube.com/watch?v=abc">Video</a></td>
    <td><a href="https://www.fallriverma.gov/City Council Agendas/Minutes/2026/10-27-26 - City Council.pdf">Minutes</a></td>
  </tr>
</table>
<table>
  <tr>
    <td>11/10/26</td>
    <td><a href="https://www.fallriverma.gov/City Council Agendas/2026/11-10-26/Agenda Packet.pdf">Agenda Packet</a></td>
  </tr>
</table>
<table>
  <tr>
    <td>10/13/26 Joint Meeting</td>
    <td><a href="/City Council Agendas/2026/10-13-26/Agenda Packet.pdf">Agenda Packet</a></td>
    <td><a href="/City Council Agendas/2026/10-13-26/Revised Agenda.pdf">Revised Agenda</a></td>
    <td><a href="/City Council Agendas/Minutes/2026/10-13-26.pdf">Minutes</a></td>
    <td><a href="/agenda_detail.php">More...</a></td>
  </tr>
</table>
"""


def test_listing_keeps_agenda_and_minutes_only():
    docs = parse_civic_listing(LISTING, PAGE)
    assert [(doc.meeting_date, doc.kind, doc.label) for doc in docs] == [
        ("2026-10-27", SOURCE_AGENDAS, "Agenda Packet"),
        ("2026-10-27", SOURCE_MINUTES, "Minutes"),
        ("2026-11-10", SOURCE_AGENDAS, "Agenda Packet"),
        ("2026-10-13", SOURCE_AGENDAS, "Agenda Packet"),
        ("2026-10-13", SOURCE_AGENDAS, "Revised Agenda"),
        ("2026-10-13", SOURCE_MINUTES, "Minutes"),
    ]
    assert docs[0].url.startswith("https://www.fallriverma.gov/City%20Council%20Agendas/")
    assert " " not in docs[0].url.split("?", 1)[0]
    assert docs[3].meeting_note == "Joint Meeting"


def test_select_prefers_meetings_with_both_documents():
    docs = parse_civic_listing(LISTING, PAGE)
    chosen = select_documents(docs, meetings=1)
    assert {doc.meeting_date for doc in chosen} == {"2026-10-27"}
    both = select_documents(docs, meetings=2)
    assert {doc.meeting_date for doc in both} == {"2026-10-27", "2026-10-13"}
    dated = select_documents(docs, dates=["2026-11-10"])
    assert [doc.meeting_date for doc in dated] == ["2026-11-10"]


def test_sparse_page_is_turned_when_the_new_read_has_real_words():
    sideways = "29"
    turned = " ".join(["Library"] * 12)
    assert page_is_sparse(sideways)
    assert turn_is_worth_keeping(sideways, turned)
    prose = (
        "City Council approved the school bus contract today after the public "
        "hearing and recorded every vote in the minutes"
    )
    assert not page_is_sparse(prose)
    assert not turn_is_worth_keeping(turned, "noise")


def test_sync_saves_missing_files_and_skips_ones_already_stored(tmp_path, monkeypatch):
    saved = CivicDocument(
        kind=SOURCE_AGENDAS,
        url="https://www.fallriverma.gov/already.pdf",
        label="Agenda Packet",
        meeting_date="2026-10-27",
        meeting_note="",
    )
    missing = CivicDocument(
        kind=SOURCE_MINUTES,
        url="https://www.fallriverma.gov/missing.pdf",
        label="Minutes",
        meeting_date="2026-10-13",
        meeting_note="",
    )
    existing = tmp_path / saved.kind / file_name_for(saved)
    existing.parent.mkdir(parents=True)
    existing.write_bytes(b"%PDF-1.4 already")
    (tmp_path / "manifest.json").write_text(
        '{"https://www.fallriverma.gov/already.pdf": {"sha256": "abc"}}'
    )

    def fake_download(url, dest):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"%PDF-1.4 new")
        return "def"

    monkeypatch.setattr("api.civic_documents.download_pdf", fake_download)
    status = sync_documents(
        [saved, missing],
        root=tmp_path,
        meetings=0,
        ocr=False,
        ingest=False,
        embed=False,
    )
    assert status["saved"] == 1
    assert status["already_saved"] == 1
    assert status["failed"] == 0
    assert status["running"] is False
    assert (tmp_path / missing.kind / file_name_for(missing)).exists()


def test_spaces_in_pdf_links_are_encoded():
    url = absolute_pdf_url("/City Council Agendas/Minutes/2026/10-13-26 - City Council.pdf", PAGE)
    assert url == (
        "https://www.fallriverma.gov/City%20Council%20Agendas/Minutes/2026/10-13-26%20-%20City%20Council.pdf"
    )
