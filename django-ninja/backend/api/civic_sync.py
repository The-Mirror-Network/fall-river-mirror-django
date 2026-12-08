"""Start the weekly agenda and minutes download without holding the request open."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from django.conf import settings

from api.civic_documents import load_manifest


def start_civic_sync() -> dict:
    """Download every agenda and minutes file that is not already saved.

    The work runs in its own process. A later call while that process is
    still going does not start a second copy.
    """
    root = Path(settings.PDF_INGEST_DIR)
    root.mkdir(parents=True, exist_ok=True)
    pid_path = root / "sync.pid"
    if _running(pid_path):
        return {
            "started": False,
            "running": True,
            "message": "A download is already running.",
        }
    log_path = root / "sync.log"
    log = log_path.open("a")
    proc = subprocess.Popen(
        [
            sys.executable,
            str(Path(settings.BASE_DIR) / "manage.py"),
            "scrape_civic_pdfs",
            "--meetings",
            "0",
            "--embed",
        ],
        cwd=str(settings.BASE_DIR),
        stdout=log,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    pid_path.write_text(str(proc.pid))
    return {
        "started": True,
        "running": True,
        "pid": proc.pid,
        "message": "Downloading every agenda and minutes file that is not already saved.",
    }


def civic_sync_status() -> dict:
    root = Path(settings.PDF_INGEST_DIR)
    status_path = root / "sync-status.json"
    status = {}
    if status_path.exists():
        loaded = load_manifest(status_path)
        if isinstance(loaded, dict):
            status = loaded
    status["running"] = _running(root / "sync.pid")
    if not status.get("last") and not status["running"]:
        status["last"] = "No download has run yet."
    return status


def _running(pid_path: Path) -> bool:
    if not pid_path.exists():
        return False
    raw = pid_path.read_text().strip()
    if not raw.isdigit():
        return False
    try:
        os.kill(int(raw), 0)
    except OSError:
        return False
    return True
