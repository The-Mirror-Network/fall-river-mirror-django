"""SQLite-portable ToDate / meeting_date_annotation coverage."""

from datetime import date

from django.test import TestCase
from django.utils import timezone

from api.meeting_dates import meeting_date_annotation, parse_stored_meeting_date
from api.models import Anchor, Transcript
from api.models.category import get_uncategorized


class ToDateSqliteTests(TestCase):
    def setUp(self):
        self.category = get_uncategorized()

    def _make(self, youtube_id: str, meeting_date: str) -> Transcript:
        return Transcript.objects.create(
            category=self.category,
            youtube_id=youtube_id,
            meeting_date=meeting_date,
        )

    def test_annotation_parses_zero_padded_mm_dd_yyyy(self):
        transcript = self._make("todate-padded", "08-19-2026")
        Anchor.objects.create(
            transcript=transcript,
            run_id="r1",
            doc_type="factual_anchor",
            anchor_headline="Pad",
            anchor_text="padded date",
            text_to_embed="padded date",
            extractor_name="test",
            created_at=timezone.now(),
        )
        row = (
            Anchor.objects.annotate(_meeting_day=meeting_date_annotation())
            .filter(transcript=transcript)
            .first()
        )
        self.assertEqual(row._meeting_day, date(2026, 8, 19))

    def test_annotation_parses_single_digit_month_and_day(self):
        transcript = self._make("todate-single", "8-9-2026")
        Anchor.objects.create(
            transcript=transcript,
            run_id="r2",
            doc_type="factual_anchor",
            anchor_headline="Single",
            anchor_text="single digit",
            text_to_embed="single digit",
            extractor_name="test",
            created_at=timezone.now(),
        )
        row = (
            Anchor.objects.annotate(_meeting_day=meeting_date_annotation())
            .filter(transcript=transcript)
            .first()
        )
        self.assertEqual(row._meeting_day, date(2026, 8, 9))

    def test_parse_stored_meeting_date_helper(self):
        self.assertEqual(parse_stored_meeting_date("12-05-2026"), date(2026, 12, 5))
        self.assertEqual(parse_stored_meeting_date("1-2-2026"), date(2026, 1, 2))
        self.assertIsNone(parse_stored_meeting_date("not-a-date"))
