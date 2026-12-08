"""The weekly download starts one full catch-up and will not start a second."""

from unittest.mock import patch

from django.test import override_settings

from api.civic_sync import start_civic_sync


def test_start_skips_when_a_download_is_already_running(tmp_path):
    (tmp_path / "sync.pid").write_text("1")
    with override_settings(PDF_INGEST_DIR=tmp_path), patch("api.civic_sync._running", return_value=True):
        result = start_civic_sync()
    assert result["started"] is False
    assert result["running"] is True


def test_start_launches_every_meeting_that_is_not_saved(tmp_path):
    with (
        override_settings(PDF_INGEST_DIR=tmp_path, BASE_DIR=tmp_path),
        patch("api.civic_sync.subprocess.Popen") as popen,
    ):
        popen.return_value.pid = 4321
        result = start_civic_sync()
    command = popen.call_args.args[0]
    assert result["started"] is True
    assert result["pid"] == 4321
    assert command[-4:] == ["scrape_civic_pdfs", "--meetings", "0", "--embed"]
    assert (tmp_path / "sync.pid").read_text() == "4321"
