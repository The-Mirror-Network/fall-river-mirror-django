"""Parser tests for the City Council agenda listing. No network."""

from api.civic_documents import (
    absolute_pdf_url,
    page_is_sparse,
    parse_civic_listing,
    select_documents,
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


def test_spaces_in_pdf_links_are_encoded():
    url = absolute_pdf_url("/City Council Agendas/Minutes/2026/10-13-26 - City Council.pdf", PAGE)
    assert url == (
        "https://www.fallriverma.gov/City%20Council%20Agendas/Minutes/2026/10-13-26%20-%20City%20Council.pdf"
    )
