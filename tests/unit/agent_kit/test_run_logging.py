"""Unit tests for per-video pipeline run logging backends."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from app.agent_kit.utility_classes import run_logging


@pytest.fixture(autouse=True)
def _isolate_log_root(tmp_path, monkeypatch):
    monkeypatch.setattr(run_logging, "LOG_ROOT", tmp_path)
    monkeypatch.setenv("PIPELINE_LOG_BACKEND", "files")
    monkeypatch.delenv("PIPELINE_LOG_PAYLOAD_MAX_BYTES", raising=False)
    yield


def test_file_backend_writes_call_log_and_metrics(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PIPELINE_LOG_BACKEND", "files")
    loc = run_logging.write_call_log(
        "abc123",
        "extract",
        "pass1_r1",
        "2026-01-01T00:00:00+00:00",
        {"run_id": "1", "parse_status": "success", "hello": "world"},
    )
    assert loc is not None
    path = Path(loc)
    assert path.exists()
    assert "extract" in path.name
    assert json.loads(path.read_text(encoding="utf-8"))["hello"] == "world"

    run_logging.record_stage("abc123", "transcript_fetch", "fetch", 1.5)
    metrics_path = tmp_path / "abc123" / "metrics.json"
    data = json.loads(metrics_path.read_text(encoding="utf-8"))
    assert "transcript_fetch" in data["stages"]
    assert data["totals"]["elapsed_seconds"] == 1.5


def test_file_metrics_merge_and_run_id_reset(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PIPELINE_LOG_BACKEND", "files")
    run_logging.record_extraction_pass(
        "vid",
        {"pass": "p1", "elapsed_seconds": 1.0, "tokens": run_logging.empty_usage()},
        run_id="run-a",
    )
    run_logging.record_extraction_pass(
        "vid",
        {"pass": "p2", "elapsed_seconds": 2.0, "tokens": run_logging.empty_usage()},
        run_id="run-a",
    )
    data = json.loads((tmp_path / "vid" / "metrics.json").read_text(encoding="utf-8"))
    assert len(data["stages"]["extraction"]["passes"]) == 2

    run_logging.record_extraction_pass(
        "vid",
        {"pass": "p1", "elapsed_seconds": 0.5, "tokens": run_logging.empty_usage()},
        run_id="run-b",
    )
    data = json.loads((tmp_path / "vid" / "metrics.json").read_text(encoding="utf-8"))
    assert data["stages"]["extraction"]["run_id"] == "run-b"
    assert len(data["stages"]["extraction"]["passes"]) == 1

    run_logging.set_stage_duration("vid", "extraction", "extraction", 9.0)
    data = json.loads((tmp_path / "vid" / "metrics.json").read_text(encoding="utf-8"))
    assert data["stages"]["extraction"]["elapsed_seconds"] == 9.0
    assert len(data["stages"]["extraction"]["passes"]) == 1

    run_logging.record_stage("vid", "article_writing", "body", 3.0)
    run_logging.record_stage("vid", "article_writing", "body", 4.0)
    data = json.loads((tmp_path / "vid" / "metrics.json").read_text(encoding="utf-8"))
    assert data["stages"]["article_writing"]["elapsed_seconds"] == 4.0
    stage_keys = list(data["stages"].keys())
    assert stage_keys.index("extraction") < stage_keys.index("article_writing")


def test_gzip_round_trip_and_sha256() -> None:
    payload = {"a": 1, "b": "ü", "nested": {"x": True}}
    compressed, digest, uncompressed_len, compressed_len = run_logging.compress_payload(
        payload
    )
    assert compressed_len > 0
    assert uncompressed_len > 0
    assert len(digest) == 64
    round_trip = run_logging.decompress_payload_bytes(compressed, "gzip")
    assert round_trip == payload
    # gzip header magic
    assert compressed[:2] == b"\x1f\x8b"


def test_backend_dispatch_files_never_calls_orm(monkeypatch) -> None:
    monkeypatch.setenv("PIPELINE_LOG_BACKEND", "files")
    with patch.object(run_logging, "_write_call_log_postgres") as pg:
        loc = run_logging.write_call_log(
            "yt", "extract", "p", "2026-01-01T00:00:00Z", {"x": 1}
        )
        pg.assert_not_called()
    assert loc is not None
    assert not str(loc).startswith("db:")


def test_backend_dispatch_postgres_never_writes_file(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PIPELINE_LOG_BACKEND", "postgres")

    def fake_pg(*_a, **_k):
        return "db:pipeline_debug_log:42"

    with patch.object(run_logging, "_write_call_log_postgres", side_effect=fake_pg):
        loc = run_logging.write_call_log(
            "yt", "extract", "p", "2026-01-01T00:00:00Z", {"x": 1}
        )
    assert loc == "db:pipeline_debug_log:42"
    assert not any(tmp_path.rglob("*.json"))


def test_backend_off_is_noop_success(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PIPELINE_LOG_BACKEND", "off")
    with patch.object(run_logging, "_write_call_log_file") as file_w:
        with patch.object(run_logging, "_write_call_log_postgres") as pg_w:
            loc = run_logging.write_call_log(
                "yt", "extract", "p", None, {"x": 1}
            )
            file_w.assert_not_called()
            pg_w.assert_not_called()
    assert loc == "off"
    assert run_logging.record_stage("yt", "transcript_fetch", "fetch", 1.0) == "off"
    assert list(tmp_path.iterdir()) == []


def test_invalid_backend_falls_back_to_files(tmp_path, monkeypatch, caplog) -> None:
    monkeypatch.setenv("PIPELINE_LOG_BACKEND", "both")
    with caplog.at_level("WARNING"):
        assert run_logging.get_log_backend() == "files"
    assert any("Invalid PIPELINE_LOG_BACKEND" in r.message for r in caplog.records)
    loc = run_logging.write_call_log("yt", "article", "article_body", None, {"ok": True})
    assert loc is not None
    assert Path(loc).exists()


def test_writer_exceptions_are_swallowed(monkeypatch) -> None:
    monkeypatch.setenv("PIPELINE_LOG_BACKEND", "files")

    def boom(*_a, **_k):
        raise RuntimeError("disk full")

    with patch.object(run_logging, "video_log_dir", side_effect=boom):
        assert run_logging.write_call_log("yt", "extract", "p", None, {"x": 1}) is None
        assert run_logging.record_stage("yt", "transcript_fetch", "fetch", 1.0) is None

    monkeypatch.setenv("PIPELINE_LOG_BACKEND", "postgres")
    with patch.object(run_logging, "_write_call_log_postgres", return_value=None):
        assert run_logging.write_call_log("yt", "extract", "p", None, {"x": 1}) is None


def test_size_cap_decision_marks_too_large(monkeypatch) -> None:
    """Compressed size above the cap yields omit metadata without raising."""
    monkeypatch.setenv("PIPELINE_LOG_PAYLOAD_MAX_BYTES", "1")
    payload = {"blob": "x" * 500}
    compressed, digest, uncompressed_len, compressed_len = run_logging.compress_payload(
        payload
    )
    max_bytes = run_logging.get_payload_max_bytes()
    assert compressed_len > max_bytes
    # Mimic writer decision
    omit_reason = "too_large" if compressed_len > max_bytes else ""
    stored = None if omit_reason else compressed
    assert omit_reason == "too_large"
    assert stored is None
    assert digest
    assert uncompressed_len > 0
