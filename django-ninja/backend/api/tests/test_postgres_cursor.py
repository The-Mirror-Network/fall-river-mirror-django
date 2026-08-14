from django.test import SimpleTestCase

from app.data.postgres_database import _PostgresCursor


class PostgresCursorShimTests(SimpleTestCase):
    def test_sqlite_master_probe_is_synthetic(self):
        cur = _PostgresCursor()
        cur.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='transcripts'"
        )
        self.assertEqual(cur.fetchone(), ("transcripts",))
        self.assertIsNone(cur.fetchone())

    def test_non_catalog_sql_is_not_synthetic(self):
        self.assertIsNone(
            _PostgresCursor._sqlite_catalog_result(
                "SELECT youtube_id FROM video_queue"
            )
        )

    def test_closed_wrapper_is_unusable(self):
        class _Closed:
            closed = True

        self.assertTrue(_PostgresCursor._cursor_unusable(None))
        self.assertTrue(_PostgresCursor._cursor_unusable(_Closed()))
        self.assertFalse(_PostgresCursor._cursor_unusable(object()))
