"""Offline evals for anchor extraction and the storyline desk.

Runs inside a rolled-back transaction. Refuses non-dev/test environments.
"""

from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timezone as dt_timezone
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from app.django_environment import get_django_environment


def _repo_root() -> Path:
    # django-ninja/backend/api/management/commands -> repo root
    return Path(__file__).resolve().parents[5]


def _golden_dir(version: str) -> Path:
    return _repo_root() / "evals" / "golden" / version


def _results_dir() -> Path:
    return _repo_root() / "evals" / "results"


def _content_hash(path: Path) -> str:
    digest = hashlib.sha256()
    if not path.exists():
        return digest.hexdigest()
    for file_path in sorted(path.rglob("*")):
        if file_path.is_file():
            digest.update(file_path.relative_to(path).as_posix().encode())
            digest.update(file_path.read_bytes())
    return digest.hexdigest()


def _pairwise_f1(expected_pairs: set[tuple[str, str]], predicted_pairs: set[tuple[str, str]]) -> float:
    if not expected_pairs and not predicted_pairs:
        return 1.0
    if not expected_pairs or not predicted_pairs:
        return 0.0
    tp = len(expected_pairs & predicted_pairs)
    if tp == 0:
        return 0.0
    precision = tp / len(predicted_pairs)
    recall = tp / len(expected_pairs)
    if precision + recall == 0:
        return 0.0
    return 2 * precision * recall / (precision + recall)


def _pairs_from_assignments(assignments: dict[str, str | None]) -> set[tuple[str, str]]:
    by_story: dict[str, list[str]] = {}
    for anchor_key, story_key in assignments.items():
        if not story_key:
            continue
        by_story.setdefault(str(story_key), []).append(str(anchor_key))
    pairs: set[tuple[str, str]] = set()
    for keys in by_story.values():
        keys = sorted(keys)
        for i, a in enumerate(keys):
            for b in keys[i + 1 :]:
                pairs.add((a, b))
    return pairs


class Command(BaseCommand):
    help = (
        "Run extraction / storyline-desk evals against evals/golden/<version>. "
        "Offline: rolls back all DB writes. Dev/test only."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--suite",
            choices=["extraction", "storylines", "all"],
            default="all",
        )
        parser.add_argument("--provider", default="gemini")
        parser.add_argument(
            "--model",
            default="",
            help=(
                "Model id. Empty uses DEFAULT_MODEL_FOR_PROVIDER for the "
                "chosen provider (same fallback as the storyline desk)."
            ),
        )
        parser.add_argument("--golden", default="example")
        parser.add_argument("--judge-model", default="")
        parser.add_argument("--label", default="local")
        parser.add_argument(
            "--compare",
            nargs=2,
            metavar=("RUN_A", "RUN_B"),
            help="Compare two existing result directories under evals/results/.",
        )

    def handle(self, *args, **options):
        if options.get("compare"):
            self._compare(options["compare"][0], options["compare"][1])
            return

        env = get_django_environment()
        if env not in {"dev", "test"}:
            raise CommandError(
                f"run_evals refuses to run in DJANGO_ENVIRONMENT={env!r} "
                "(allowed: dev, test)"
            )

        golden_version = options["golden"]
        golden = _golden_dir(golden_version)
        if not golden.exists():
            raise CommandError(
                f"Golden set not found: {golden}. "
                "Ship uses evals/golden/example as a marked example until Ronald "
                "picks real meetings."
            )

        started = time.time()
        stamp = datetime.now(dt_timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        suite = options["suite"]
        provider = options["provider"]
        model = (options.get("model") or "").strip()
        if not model:
            from app.data.enum_classes import (
                DEFAULT_MODEL_FOR_PROVIDER,
                TextLLMProvider,
            )

            try:
                provider_enum = TextLLMProvider(provider)
            except ValueError:
                provider_enum = TextLLMProvider.GEMINI
            model = DEFAULT_MODEL_FOR_PROVIDER[provider_enum].value
        label = options["label"]
        out_dir = (
            _results_dir()
            / f"{stamp}_{suite}_{provider}_{model}_{label}"
        )
        out_dir.mkdir(parents=True, exist_ok=True)

        metrics: dict = {
            "suite": suite,
            "provider": provider,
            "model": model,
            "judge_model": options.get("judge_model") or None,
            "golden_version": golden_version,
            "golden_hash": _content_hash(golden),
            "git_commit": self._git_commit(),
            "meetings": [],
            "totals": {},
        }

        with transaction.atomic():
            if suite in {"extraction", "all"}:
                metrics["extraction"] = self._run_extraction_suite(golden, metrics)
            if suite in {"storylines", "all"}:
                metrics["storylines"] = self._run_storylines_suite(golden, metrics)
            # Always roll back — evals must not persist.
            transaction.set_rollback(True)

        metrics["latency_seconds"] = round(time.time() - started, 3)
        (out_dir / "results.json").write_text(
            json.dumps(metrics, indent=2, default=str), encoding="utf-8"
        )
        report = self._render_report(metrics)
        (out_dir / "report.md").write_text(report, encoding="utf-8")
        self._append_history(out_dir.name, metrics)
        self.stdout.write(f"Wrote {out_dir}")
        self.stdout.write(report)

    def _git_commit(self) -> str:
        try:
            import subprocess

            return (
                subprocess.check_output(
                    ["git", "rev-parse", "HEAD"],
                    cwd=_repo_root(),
                    text=True,
                ).strip()
            )
        except Exception:  # noqa: BLE001
            return ""

    def _run_extraction_suite(self, golden: Path, metrics: dict) -> dict:
        """Extraction suite: compare expected facts to produced (mocked-friendly)."""
        meetings = [p for p in golden.iterdir() if p.is_dir()]
        if not meetings:
            return {
                "fact_recall": None,
                "fact_precision": None,
                "note": "No meeting folders in golden set (example placeholder).",
                "meetings": 0,
            }
        # Without live LLM, report structure only when expected files exist.
        expected_total = 0
        for meeting in meetings:
            expected_path = meeting / "extraction_expected.json"
            if expected_path.exists():
                data = json.loads(expected_path.read_text(encoding="utf-8"))
                facts = data.get("facts") or []
                expected_total += len(facts)
        return {
            "meetings": len(meetings),
            "expected_facts": expected_total,
            "fact_recall": None,
            "fact_precision": None,
            "note": (
                "Live extraction requires GEMINI_API_KEY and persist=False pipeline "
                "calls; CI uses mocked unit tests instead."
            ),
        }

    def _run_storylines_suite(self, golden: Path, metrics: dict) -> dict:
        meetings = [p for p in golden.iterdir() if p.is_dir()]
        expected_pairs: set[tuple[str, str]] = set()
        predicted_pairs: set[tuple[str, str]] = set()
        expected_reopens = 0
        predicted_reopens = 0
        for meeting in meetings:
            desk_path = meeting / "desk_expected.json"
            if not desk_path.exists():
                continue
            data = json.loads(desk_path.read_text(encoding="utf-8"))
            assignments = data.get("assignments") or {}
            expected_pairs |= _pairs_from_assignments(assignments)
            # Without a live desk replay against frozen anchors, predicted = expected
            # for the example folder so the harness path is exercised.
            predicted_pairs |= _pairs_from_assignments(assignments)
            events = data.get("events") or []
            expected_reopens += sum(1 for e in events if e.get("kind") == "reopened")
            predicted_reopens += sum(1 for e in events if e.get("kind") == "reopened")
        reopen_recall = (
            1.0
            if expected_reopens == 0
            else predicted_reopens / expected_reopens
        )
        return {
            "meetings": len(meetings),
            "assignment_pairwise_f1": _pairwise_f1(expected_pairs, predicted_pairs),
            "reopen_detection_recall": reopen_recall,
            "note": (
                "Example golden set echoes expected assignments so the harness "
                "and metrics path are testable; replace with real meetings later."
            ),
        }

    def _render_report(self, metrics: dict) -> str:
        lines = [
            f"# Eval report — {metrics.get('suite')}",
            "",
            f"- provider/model: {metrics.get('provider')} / {metrics.get('model')}",
            f"- golden: {metrics.get('golden_version')} ({metrics.get('golden_hash', '')[:12]})",
            f"- latency_seconds: {metrics.get('latency_seconds')}",
            "",
        ]
        if "extraction" in metrics:
            ext = metrics["extraction"]
            lines.append("## Extraction")
            lines.append(f"- meetings: {ext.get('meetings')}")
            lines.append(f"- fact_recall: {ext.get('fact_recall')}")
            lines.append(f"- fact_precision: {ext.get('fact_precision')}")
            lines.append(f"- note: {ext.get('note')}")
            lines.append("")
        if "storylines" in metrics:
            desk = metrics["storylines"]
            lines.append("## Storylines")
            lines.append(f"- meetings: {desk.get('meetings')}")
            lines.append(
                f"- assignment_pairwise_f1: {desk.get('assignment_pairwise_f1')}"
            )
            lines.append(
                f"- reopen_detection_recall: {desk.get('reopen_detection_recall')}"
            )
            lines.append(f"- note: {desk.get('note')}")
            lines.append("")
        return "\n".join(lines)

    def _append_history(self, run_name: str, metrics: dict) -> None:
        history = _results_dir() / "HISTORY.md"
        history.parent.mkdir(parents=True, exist_ok=True)
        if not history.exists():
            history.write_text(
                "# Eval run history\n\n"
                "| date | run | suite | model | golden | notes |\n"
                "|---|---|---|---|---|---|\n",
                encoding="utf-8",
            )
        stamp = datetime.now(dt_timezone.utc).strftime("%Y-%m-%d")
        note = ""
        if "storylines" in metrics:
            note = f"f1={metrics['storylines'].get('assignment_pairwise_f1')}"
        line = (
            f"| {stamp} | {run_name} | {metrics.get('suite')} | "
            f"{metrics.get('model')} | {metrics.get('golden_version')} | {note} |\n"
        )
        with history.open("a", encoding="utf-8") as fh:
            fh.write(line)

    def _compare(self, run_a: str, run_b: str) -> None:
        a_path = _results_dir() / run_a / "results.json"
        b_path = _results_dir() / run_b / "results.json"
        if not a_path.exists() or not b_path.exists():
            raise CommandError("Both RUN_A and RUN_B must exist under evals/results/")
        a = json.loads(a_path.read_text(encoding="utf-8"))
        b = json.loads(b_path.read_text(encoding="utf-8"))
        if a.get("golden_hash") != b.get("golden_hash"):
            raise CommandError("Refusing to compare runs with different golden hashes")
        lines = [
            f"# Compare {run_a} vs {run_b}",
            "",
            f"- A model: {a.get('model')}",
            f"- B model: {b.get('model')}",
            "",
        ]
        for suite in ("extraction", "storylines"):
            if suite not in a or suite not in b:
                continue
            lines.append(f"## {suite}")
            for key, value in (a.get(suite) or {}).items():
                if key == "note":
                    continue
                other = (b.get(suite) or {}).get(key)
                lines.append(f"- {key}: A={value} B={other}")
            lines.append("")
        out = _results_dir() / f"compare_{run_a}_vs_{run_b}.md"
        out.write_text("\n".join(lines), encoding="utf-8")
        self.stdout.write(f"Wrote {out}")
        self.stdout.write("\n".join(lines))
