"""ORM / admin / management-command tests for PipelineDebugLog.

Run with:
  python manage.py test api.tests.test_pipeline_debug_log --settings=config.test_settings
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
from datetime import timedelta
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from api.models import PipelineDebugLog
from app.agent_kit.utility_classes import run_logging
from app.django_environment import (
    UNKNOWN_ENVIRONMENT,
    get_django_environment,
    pipeline_log_prefix,
    resolve_django_environment,
)

User = get_user_model()


class DjangoEnvironmentSettingTests(TestCase):
    def test_test_settings_use_test_environment(self):
        self.assertEqual(settings.DJANGO_ENVIRONMENT, "test")
        self.assertEqual(get_django_environment(), "test")

    def test_unset_or_invalid_resolves_to_unknown(self):
        self.assertEqual(resolve_django_environment(""), UNKNOWN_ENVIRONMENT)
        self.assertEqual(resolve_django_environment("local"), UNKNOWN_ENVIRONMENT)
        self.assertEqual(resolve_django_environment("DEV"), "dev")
        with patch.dict(os.environ, {"DJANGO_ENVIRONMENT": ""}, clear=False):
            self.assertEqual(resolve_django_environment(None), UNKNOWN_ENVIRONMENT)


class PipelineDebugLogModelTests(TestCase):
    def test_insert_call_log_and_metrics_defer_payload(self):
        compressed, digest, unc, comp = run_logging.compress_payload(
            {"hello": "world", "run_id": "r1", "parse_status": "success"}
        )
        call_row = PipelineDebugLog.objects.create(
            youtube_id="yt1",
            kind="extract",
            label="pass1_r1",
            run_id="r1",
            status="success",
            metrics={"elapsed_seconds": 1.2},
            payload=compressed,
            payload_codec="gzip",
            payload_sha256=digest,
            payload_bytes=comp,
            payload_uncompressed_bytes=unc,
        )
        metrics_row = PipelineDebugLog.objects.create(
            youtube_id="yt1",
            kind="metrics",
            label="metrics",
            metrics={"stages": {}, "totals": {}},
            payload=None,
            payload_bytes=0,
        )
        qs = PipelineDebugLog.objects.defer("payload")
        ids = list(qs.values_list("id", flat=True))
        self.assertEqual(set(ids), {call_row.id, metrics_row.id})
        self.assertEqual(call_row.environment, "test")
        self.assertEqual(metrics_row.environment, "test")

        fresh = PipelineDebugLog.objects.get(pk=call_row.pk)
        self.assertEqual(fresh.decompress_payload(), {"hello": "world", "run_id": "r1", "parse_status": "success"})

    def test_partial_unique_metrics_per_youtube(self):
        PipelineDebugLog.objects.create(
            youtube_id="yt-unique",
            kind="metrics",
            label="metrics",
            metrics={},
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                PipelineDebugLog.objects.create(
                    youtube_id="yt-unique",
                    kind="metrics",
                    label="metrics",
                    metrics={},
                )
        # extract rows are not constrained
        PipelineDebugLog.objects.create(
            youtube_id="yt-unique",
            kind="extract",
            label="a",
        )
        PipelineDebugLog.objects.create(
            youtube_id="yt-unique",
            kind="extract",
            label="b",
        )

    def test_unique_allows_same_video_in_two_environments(self):
        PipelineDebugLog.objects.create(
            environment="dev",
            youtube_id="yt-shared",
            kind="metrics",
            label="metrics",
            metrics={"env": "dev"},
        )
        PipelineDebugLog.objects.create(
            environment="staging",
            youtube_id="yt-shared",
            kind="metrics",
            label="metrics",
            metrics={"env": "staging"},
        )
        self.assertEqual(
            PipelineDebugLog.objects.filter(
                youtube_id="yt-shared", kind="metrics"
            ).count(),
            2,
        )
        compressed, digest, unc, comp = run_logging.compress_payload({"body": "same"})
        PipelineDebugLog.objects.create(
            environment="dev",
            youtube_id="yt-shared",
            kind="extract",
            label="pass",
            payload=compressed,
            payload_sha256=digest,
            payload_bytes=comp,
            payload_uncompressed_bytes=unc,
        )
        PipelineDebugLog.objects.create(
            environment="staging",
            youtube_id="yt-shared",
            kind="extract",
            label="pass",
            payload=compressed,
            payload_sha256=digest,
            payload_bytes=comp,
            payload_uncompressed_bytes=unc,
        )
        self.assertEqual(
            PipelineDebugLog.objects.filter(
                youtube_id="yt-shared", kind="extract"
            ).count(),
            2,
        )

    def test_migration_backfill_uses_settings_environment(self):
        """0024 backfill reads settings.DJANGO_ENVIRONMENT (test under CI)."""
        import importlib

        from django.apps import apps

        migration = importlib.import_module(
            "api.migrations.0024_pipeline_debug_log_environment"
        )

        row = PipelineDebugLog.objects.create(
            environment="unknown",
            youtube_id="yt-backfill",
            kind="extract",
            label="x",
        )
        # schema_editor is unused by the data migration; pass None for SQLite.
        migration._backfill_environment(apps, None)
        row.refresh_from_db()
        self.assertEqual(row.environment, settings.DJANGO_ENVIRONMENT)


@override_settings()
class PipelineDebugLogWriterTests(TestCase):
    def setUp(self):
        self._prev_backend = run_logging.get_log_backend()

    def tearDown(self):
        # leave env clean for other tests
        import os

        os.environ["PIPELINE_LOG_BACKEND"] = "files"
        os.environ.pop("PIPELINE_LOG_PAYLOAD_MAX_BYTES", None)

    def test_postgres_writer_call_log_and_size_cap(self):
        import os

        os.environ["PIPELINE_LOG_BACKEND"] = "postgres"
        os.environ["PIPELINE_LOG_PAYLOAD_MAX_BYTES"] = str(8 * 1024 * 1024)

        token = run_logging.write_call_log(
            "vid-pg",
            "extract",
            "pass1_r9",
            "2026-02-01T12:00:00+00:00",
            {
                "run_id": "9",
                "parse_status": "success",
                "elapsed_seconds": 1.5,
                "token_usage": run_logging.empty_usage(),
                "model": "gemini",
                "body": "ok",
            },
        )
        self.assertIsNotNone(token)
        self.assertTrue(token.startswith("db:pipeline_debug_log:"))
        row = PipelineDebugLog.objects.get(youtube_id="vid-pg", kind="extract")
        self.assertEqual(row.status, "success")
        self.assertEqual(row.run_id, "9")
        self.assertEqual(row.environment, "test")
        self.assertIsNotNone(row.payload)
        self.assertEqual(row.decompress_payload()["body"], "ok")
        self.assertEqual(row.metrics["model"], "gemini")

        os.environ["PIPELINE_LOG_PAYLOAD_MAX_BYTES"] = "1"
        token2 = run_logging.write_call_log(
            "vid-pg",
            "article",
            "article_body",
            None,
            {"parse_status": "success", "blob": "y" * 200},
        )
        self.assertIsNotNone(token2)
        big = PipelineDebugLog.objects.get(youtube_id="vid-pg", kind="article")
        self.assertIsNone(big.payload)
        self.assertEqual(big.payload_omitted_reason, "too_large")
        self.assertEqual(big.payload_bytes, 0)

    def test_postgres_metrics_upsert_merge(self):
        import os

        os.environ["PIPELINE_LOG_BACKEND"] = "postgres"
        run_logging.record_stage("vid-m", "transcript_fetch", "fetch", 1.0)
        run_logging.record_stage("vid-m", "transcript_fetch", "fetch", 2.0)
        run_logging.record_extraction_pass(
            "vid-m",
            {"pass": "p1", "elapsed_seconds": 1.0, "tokens": run_logging.empty_usage()},
            run_id="r1",
        )
        run_logging.record_extraction_pass(
            "vid-m",
            {"pass": "p1", "elapsed_seconds": 0.4, "tokens": run_logging.empty_usage()},
            run_id="r2",
        )
        run_logging.set_stage_duration("vid-m", "extraction", "extraction", 7.0)

        self.assertEqual(
            PipelineDebugLog.objects.filter(youtube_id="vid-m", kind="metrics").count(),
            1,
        )
        row = PipelineDebugLog.objects.get(youtube_id="vid-m", kind="metrics")
        stages = row.metrics["stages"]
        self.assertEqual(stages["transcript_fetch"]["elapsed_seconds"], 2.0)
        self.assertEqual(stages["extraction"]["run_id"], "r2")
        self.assertEqual(len(stages["extraction"]["passes"]), 1)
        self.assertEqual(stages["extraction"]["elapsed_seconds"], 7.0)
        self.assertIsNone(row.payload)

    def test_postgres_writer_failure_isolated(self):
        import os

        os.environ["PIPELINE_LOG_BACKEND"] = "postgres"
        # Force failure by breaking ensure_django readiness check path via bad youtube
        # that still succeeds — instead patch create to raise.
        from unittest.mock import patch

        with patch(
            "api.models.PipelineDebugLog.objects.create",
            side_effect=RuntimeError("db down"),
        ):
            token = run_logging.write_call_log(
                "vid-fail", "extract", "p", None, {"x": 1}
            )
        self.assertIsNone(token)

    def test_duplicate_payload_sha_is_idempotent(self):
        import os

        os.environ["PIPELINE_LOG_BACKEND"] = "postgres"
        payload = {"run_id": "r", "parse_status": "success", "body": "same"}
        with run_logging.pipeline_log_context(pipeline_run_id="prun-1"):
            first = run_logging.write_call_log(
                "vid-dup", "extract", "pass_r1", None, payload
            )
            second = run_logging.write_call_log(
                "vid-dup", "extract", "pass_r1", None, payload
            )
        self.assertIsNotNone(first)
        self.assertEqual(first, second)
        self.assertEqual(
            PipelineDebugLog.objects.filter(
                youtube_id="vid-dup", kind="extract"
            ).count(),
            1,
        )
        row = PipelineDebugLog.objects.get(youtube_id="vid-dup", kind="extract")
        self.assertEqual(row.pipeline_run_id, "prun-1")


class PruneAndDumpCommandTests(TestCase):
    def test_prune_archives_old_rows_and_dry_run(self):
        from api.models import PipelineDebugLogArchive

        old = timezone.now() - timedelta(days=40)
        recent = timezone.now() - timedelta(days=5)
        compressed, digest, unc, comp = run_logging.compress_payload({"a": 1})

        old_row = PipelineDebugLog.objects.create(
            youtube_id="yt-p",
            kind="extract",
            label="old",
            payload=compressed,
            payload_sha256=digest + "old",
            payload_bytes=comp,
            payload_uncompressed_bytes=unc,
        )
        PipelineDebugLog.objects.filter(pk=old_row.pk).update(created_at=old)
        old_id = old_row.pk

        recent_row = PipelineDebugLog.objects.create(
            youtube_id="yt-p",
            kind="article",
            label="new",
            payload=compressed,
            payload_sha256=digest + "new",
            payload_bytes=comp,
            payload_uncompressed_bytes=unc,
        )
        PipelineDebugLog.objects.filter(pk=recent_row.pk).update(created_at=recent)

        metrics = PipelineDebugLog.objects.create(
            youtube_id="yt-p",
            kind="metrics",
            label="metrics",
            metrics={"ok": True},
            payload=None,
            payload_bytes=0,
        )

        out = StringIO()
        call_command("prune_pipeline_debug_logs", "--days", "30", stdout=out)
        self.assertIn("Dry run: 1 extract/article row(s)", out.getvalue())
        self.assertTrue(PipelineDebugLog.objects.filter(pk=old_id).exists())

        call_command("prune_pipeline_debug_logs", "--days", "30", "--archive")
        self.assertFalse(PipelineDebugLog.objects.filter(pk=old_id).exists())
        self.assertTrue(
            PipelineDebugLogArchive.objects.filter(original_id=old_id).exists()
        )
        recent_row.refresh_from_db()
        metrics.refresh_from_db()
        self.assertIsNotNone(recent_row.payload)
        self.assertEqual(metrics.metrics, {"ok": True})

    def test_prune_delete_hard_deletes_old_rows(self):
        old = timezone.now() - timedelta(days=40)
        compressed, digest, unc, comp = run_logging.compress_payload({"b": 2})
        old_row = PipelineDebugLog.objects.create(
            youtube_id="yt-del",
            kind="article",
            label="old",
            payload=compressed,
            payload_sha256=digest,
            payload_bytes=comp,
            payload_uncompressed_bytes=unc,
        )
        PipelineDebugLog.objects.filter(pk=old_row.pk).update(created_at=old)
        metrics = PipelineDebugLog.objects.create(
            youtube_id="yt-del",
            kind="metrics",
            label="metrics",
            metrics={"keep": True},
        )
        call_command("prune_pipeline_debug_logs", "--days", "30", "--delete")
        self.assertFalse(
            PipelineDebugLog.objects.filter(pk=old_row.pk).exists()
        )
        metrics.refresh_from_db()
        self.assertEqual(metrics.metrics, {"keep": True})

    def test_prune_scopes_to_current_environment(self):
        old = timezone.now() - timedelta(days=40)
        compressed, digest, unc, comp = run_logging.compress_payload({"c": 3})
        other = PipelineDebugLog.objects.create(
            environment="staging",
            youtube_id="yt-env-prune",
            kind="extract",
            label="staging-old",
            payload=compressed,
            payload_sha256=digest + "stg",
            payload_bytes=comp,
            payload_uncompressed_bytes=unc,
        )
        PipelineDebugLog.objects.filter(pk=other.pk).update(created_at=old)
        current = PipelineDebugLog.objects.create(
            environment="test",
            youtube_id="yt-env-prune",
            kind="extract",
            label="test-old",
            payload=compressed,
            payload_sha256=digest + "test",
            payload_bytes=comp,
            payload_uncompressed_bytes=unc,
        )
        PipelineDebugLog.objects.filter(pk=current.pk).update(created_at=old)

        out = StringIO()
        call_command("prune_pipeline_debug_logs", "--days", "30", stdout=out)
        self.assertIn("Dry run: 1 extract/article row(s)", out.getvalue())
        self.assertIn("environment=test", out.getvalue())

        call_command("prune_pipeline_debug_logs", "--days", "30", "--delete")
        self.assertFalse(PipelineDebugLog.objects.filter(pk=current.pk).exists())
        self.assertTrue(PipelineDebugLog.objects.filter(pk=other.pk).exists())

        call_command(
            "prune_pipeline_debug_logs",
            "--days",
            "30",
            "--environment",
            "all",
            "--delete",
        )
        self.assertFalse(PipelineDebugLog.objects.filter(pk=other.pk).exists())

    def test_dump_writes_json_files(self):
        compressed, digest, unc, comp = run_logging.compress_payload({"z": 9})
        row = PipelineDebugLog.objects.create(
            youtube_id="yt-dump",
            kind="extract",
            label="pass",
            payload=compressed,
            payload_codec="gzip",
            payload_sha256=digest,
            payload_bytes=comp,
            payload_uncompressed_bytes=unc,
        )
        PipelineDebugLog.objects.create(
            youtube_id="yt-dump",
            kind="metrics",
            label="metrics",
            metrics={"stages": {"extraction": {}}},
        )
        outdir = Path(self._get_tmpdir())
        call_command(
            "dump_pipeline_debug_log",
            "--youtube-id",
            "yt-dump",
            "--outdir",
            str(outdir),
        )
        metrics_file = outdir / "yt-dump" / "metrics.json"
        self.assertTrue(metrics_file.exists())
        self.assertIn("extraction", json.loads(metrics_file.read_text())["stages"])
        dumped = list((outdir / "yt-dump").glob("*_extract_pass.json"))
        self.assertEqual(len(dumped), 1)
        self.assertEqual(json.loads(dumped[0].read_text())["z"], 9)
        self.assertTrue(row.pk)

    def _get_tmpdir(self) -> str:
        import tempfile

        return tempfile.mkdtemp()


class PipelineDebugLogAdminTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user(
            username="staff",
            email="staff@example.com",
            password="pass12345",
            is_staff=True,
            is_active=True,
        )
        compressed, digest, unc, comp = run_logging.compress_payload({"k": "v"})
        self.row = PipelineDebugLog.objects.create(
            youtube_id="yt-admin",
            kind="extract",
            label="pass",
            payload=compressed,
            payload_codec="gzip",
            payload_sha256=digest,
            payload_bytes=comp,
            payload_uncompressed_bytes=unc,
        )
        self.client = Client()

    def test_staff_changelist_and_download(self):
        self.client.login(username="staff", password="pass12345")
        changelist = reverse("admin:api_pipelinedebuglog_changelist")
        resp = self.client.get(changelist)
        self.assertEqual(resp.status_code, 200)

        download = reverse(
            "admin:api_pipelinedebuglog_download_json", args=[self.row.pk]
        )
        resp = self.client.get(download)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Type"], "application/json")
        self.assertEqual(json.loads(resp.content.decode("utf-8"))["k"], "v")

    def test_anonymous_cannot_download(self):
        download = reverse(
            "admin:api_pipelinedebuglog_download_json", args=[self.row.pk]
        )
        resp = self.client.get(download)
        # admin_view redirects unauthenticated users to login
        self.assertIn(resp.status_code, (302, 403))


FIXTURES_ROOT = Path(__file__).resolve().parent / "fixtures" / "pipeline_debug_logs"


class PipelineDebugLogApiTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user(
            username="api-staff",
            email="api-staff@example.com",
            password="pass12345",
            is_staff=True,
            is_active=True,
        )
        self.reader = User.objects.create_user(
            username="api-reader",
            email="api-reader@example.com",
            password="pass12345",
            is_staff=False,
            is_active=True,
        )
        compressed, digest, unc, comp = run_logging.compress_payload(
            {"secret": "blob", "run_id": "7"}
        )
        self.row = PipelineDebugLog.objects.create(
            youtube_id="yt-api",
            kind="extract",
            label="pass1_r7",
            run_id="7",
            pipeline_run_id="pr-1",
            status="success",
            metrics={"model": "gemini"},
            payload=compressed,
            payload_codec="gzip",
            payload_sha256=digest,
            payload_bytes=comp,
            payload_uncompressed_bytes=unc,
        )
        PipelineDebugLog.objects.create(
            youtube_id="yt-api",
            kind="metrics",
            label="metrics",
            pipeline_run_id="pr-1",
            metrics={"stages": {"extraction": {}}},
            payload=None,
            payload_bytes=0,
        )

    def test_anon_gets_401(self):
        resp = self.client.get("/api/pipeline-debug-logs")
        self.assertEqual(resp.status_code, 401)

    def test_non_staff_gets_403(self):
        self.client.force_login(self.reader)
        resp = self.client.get("/api/pipeline-debug-logs")
        self.assertEqual(resp.status_code, 403)

    def test_staff_list_filters_and_omits_payload_blob(self):
        self.client.force_login(self.staff)
        resp = self.client.get(
            "/api/pipeline-debug-logs",
            {"youtube_id": "yt-api", "kind": "extract", "pipeline_run_id": "pr-1"},
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["total"], 1)
        item = body["items"][0]
        self.assertEqual(item["youtube_id"], "yt-api")
        self.assertEqual(item["kind"], "extract")
        self.assertEqual(item["environment"], "test")
        self.assertTrue(item["has_payload"])
        self.assertNotIn("payload", item)
        raw = resp.content.decode("utf-8")
        self.assertNotIn("secret", raw)
        self.assertNotIn('"blob"', raw)

    def test_list_defaults_to_current_environment_and_all(self):
        PipelineDebugLog.objects.create(
            environment="staging",
            youtube_id="yt-other-env",
            kind="extract",
            label="other",
        )
        self.client.force_login(self.staff)

        default_resp = self.client.get("/api/pipeline-debug-logs")
        self.assertEqual(default_resp.status_code, 200)
        default_body = default_resp.json()
        self.assertTrue(default_body["total"] >= 1)
        self.assertTrue(
            all(item["environment"] == "test" for item in default_body["items"])
        )
        self.assertFalse(
            any(item["youtube_id"] == "yt-other-env" for item in default_body["items"])
        )

        all_resp = self.client.get(
            "/api/pipeline-debug-logs", {"environment": "all"}
        )
        self.assertEqual(all_resp.status_code, 200)
        all_ids = {item["youtube_id"] for item in all_resp.json()["items"]}
        self.assertIn("yt-api", all_ids)
        self.assertIn("yt-other-env", all_ids)

    def test_staff_detail_metadata_only(self):
        self.client.force_login(self.staff)
        resp = self.client.get(f"/api/pipeline-debug-logs/{self.row.pk}")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["id"], self.row.pk)
        self.assertEqual(body["run_id"], "7")
        self.assertNotIn("payload", body)
        self.assertNotIn("secret", resp.content.decode("utf-8"))

    def test_staff_download_returns_json(self):
        self.client.force_login(self.staff)
        resp = self.client.get(f"/api/pipeline-debug-logs/{self.row.pk}/download")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Type"], "application/json")
        self.assertEqual(json.loads(resp.content.decode("utf-8"))["secret"], "blob")


class ImportPipelineDebugLogsCommandTests(TestCase):
    def test_import_fixtures_idempotent_and_dry_run(self):
        out = StringIO()
        call_command(
            "import_pipeline_debug_logs",
            "--path",
            str(FIXTURES_ROOT),
            "--dry-run",
            stdout=out,
        )
        self.assertIn("imported=", out.getvalue())
        self.assertEqual(PipelineDebugLog.objects.count(), 0)

        call_command(
            "import_pipeline_debug_logs",
            "--path",
            str(FIXTURES_ROOT),
            stdout=StringIO(),
        )
        # vid-fixture-1: extract + article + metrics; vid-fixture-2: extract
        self.assertEqual(PipelineDebugLog.objects.count(), 4)
        extract = PipelineDebugLog.objects.get(
            youtube_id="vid-fixture-1", kind="extract"
        )
        self.assertEqual(extract.status, "success")
        self.assertEqual(extract.run_id, "1")
        self.assertEqual(extract.environment, "test")
        self.assertIsNotNone(extract.payload)
        self.assertEqual(extract.decompress_payload()["body"], "extract fixture body")
        metrics = PipelineDebugLog.objects.get(
            youtube_id="vid-fixture-1", kind="metrics"
        )
        self.assertEqual(metrics.environment, "test")
        self.assertIn("extraction", metrics.metrics["stages"])

        out2 = StringIO()
        call_command(
            "import_pipeline_debug_logs",
            "--path",
            str(FIXTURES_ROOT),
            stdout=out2,
        )
        self.assertIn("imported=0", out2.getvalue())
        self.assertIn("skipped=4", out2.getvalue())
        self.assertEqual(PipelineDebugLog.objects.count(), 4)
        # Source fixtures must still exist
        self.assertTrue(
            (FIXTURES_ROOT / "vid-fixture-1" / "metrics.json").is_file()
        )

    @override_settings()
    def test_import_respects_payload_max_bytes(self):
        import os
        import tempfile

        os.environ["PIPELINE_LOG_PAYLOAD_MAX_BYTES"] = "1"
        try:
            with tempfile.TemporaryDirectory() as tmp:
                video = Path(tmp) / "vid-big"
                video.mkdir()
                (video / "2026-01-01T00-00-00+00-00_extract_big.json").write_text(
                    json.dumps({"parse_status": "success", "blob": "x" * 200}),
                    encoding="utf-8",
                )
                call_command(
                    "import_pipeline_debug_logs",
                    "--path",
                    tmp,
                    stdout=StringIO(),
                )
            row = PipelineDebugLog.objects.get(youtube_id="vid-big", kind="extract")
            self.assertIsNone(row.payload)
            self.assertEqual(row.payload_omitted_reason, "too_large")
            self.assertEqual(row.payload_bytes, 0)
            self.assertEqual(row.status, "success")
            self.assertEqual(row.environment, "test")
        finally:
            os.environ.pop("PIPELINE_LOG_PAYLOAD_MAX_BYTES", None)


class PipelineDebugLogPrefixTests(TestCase):
    def test_pipeline_debug_log_file_gets_env_prefix(self):
        from app.services import pipeline_service

        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "pipeline-debug.log"
            with patch.object(pipeline_service, "_PIPELINE_DEBUG_LOG", str(log_path)):
                with run_logging.pipeline_log_context(youtube_id="vid-prefix"):
                    pipeline_service._append_pipeline_debug("hello from pipeline")
            text = log_path.read_text(encoding="utf-8")
        self.assertIn("[test]", text)
        self.assertIn("[yt=vid-prefix]", text)
        self.assertIn("hello from pipeline", text)

    def test_pipeline_logger_console_prefix(self):
        prefix = pipeline_log_prefix(youtube_id="abc123")
        self.assertEqual(prefix, "[test] [yt=abc123]")
        self.assertEqual(pipeline_log_prefix(), "[test]")

        records: list[logging.LogRecord] = []

        class _Capture(logging.Handler):
            def emit(self, record):  # type: ignore[no-untyped-def]
                records.append(record)

        handler = _Capture()
        run_logging.logger.addHandler(handler)
        try:
            with run_logging.pipeline_log_context(youtube_id="console-yt"):
                run_logging.logger.warning("sample warning %s", "x")
        finally:
            run_logging.logger.removeHandler(handler)
        self.assertTrue(records)
        rendered = records[-1].getMessage()
        self.assertTrue(rendered.startswith("[test] [yt=console-yt]"))
        self.assertIn("sample warning x", rendered)
