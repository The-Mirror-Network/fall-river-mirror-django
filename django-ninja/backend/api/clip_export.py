"""Convert a browser-recorded WebM clip to a Facebook-friendly MP4."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from django.core.files.uploadedfile import UploadedFile

MAX_CLIP_BYTES = int(os.environ.get("CLIP_EXPORT_MAX_BYTES", str(40 * 1024 * 1024)))
FFMPEG_TIMEOUT = int(os.environ.get("CLIP_EXPORT_TIMEOUT", "180"))


class ClipExportError(Exception):
    pass


class FfmpegMissing(ClipExportError):
    pass


def facebook_mp4_args(src: Path, dest: Path, *, audio: bool = True) -> list[str]:
    args = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-fflags",
        "+genpts",
        "-i",
        str(src),
        "-map",
        "0:v:0",
    ]
    if audio:
        args.extend(["-map", "0:a?"])
    args.extend(
        [
            "-vf",
            "scale='min(1280,iw)':-2",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-threads",
            "0",
            "-profile:v",
            "high",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
        ]
    )
    if audio:
        args.extend(["-c:a", "aac", "-b:a", "128k"])
    else:
        args.append("-an")
    args.append(str(dest))
    return args


def _write_upload(upload: UploadedFile, dest: Path) -> int:
    size = 0
    with dest.open("wb") as handle:
        for chunk in upload.chunks():
            size += len(chunk)
            if size > MAX_CLIP_BYTES:
                raise ClipExportError("Clip is too large")
            handle.write(chunk)
    if size == 0:
        raise ClipExportError("Clip is empty")
    return size


def _run_ffmpeg(args: list[str]) -> None:
    if not shutil.which("ffmpeg"):
        raise FfmpegMissing("ffmpeg is not installed")
    try:
        result = subprocess.run(
            args,
            check=False,
            capture_output=True,
            timeout=FFMPEG_TIMEOUT,
        )
    except subprocess.TimeoutExpired as exc:
        raise ClipExportError("Conversion timed out") from exc
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or b"").decode("utf-8", "replace").strip()
        raise ClipExportError(detail or "Conversion failed")


def convert_to_facebook_mp4(upload: UploadedFile) -> bytes:
    if upload.size and upload.size > MAX_CLIP_BYTES:
        raise ClipExportError("Clip is too large")
    suffix = Path(upload.name or "clip.webm").suffix or ".webm"
    with tempfile.TemporaryDirectory() as raw:
        folder = Path(raw)
        src = folder / f"input{suffix}"
        dest = folder / "output.mp4"
        _write_upload(upload, src)
        try:
            _run_ffmpeg(facebook_mp4_args(src, dest, audio=True))
        except ClipExportError:
            _run_ffmpeg(facebook_mp4_args(src, dest, audio=False))
        if not dest.exists() or dest.stat().st_size == 0:
            raise ClipExportError("Conversion produced an empty file")
        return dest.read_bytes()


def concat_list_text(names: list[str]) -> str:
    return "".join(f"file '{name}'\n" for name in names)


def concat_copy_args(listing: Path, dest: Path) -> list[str]:
    return [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(listing),
        "-c",
        "copy",
        "-movflags",
        "+faststart",
        str(dest),
    ]


def _normalize_one(src: Path, dest: Path) -> None:
    try:
        _run_ffmpeg(facebook_mp4_args(src, dest, audio=True))
    except ClipExportError:
        _run_ffmpeg(facebook_mp4_args(src, dest, audio=False))
    if not dest.exists() or dest.stat().st_size == 0:
        raise ClipExportError("Could not read a clip")


def convert_uploads_to_facebook_mp4(uploads: list[UploadedFile]) -> bytes:
    if not uploads:
        raise ClipExportError("Clip is empty")
    if len(uploads) == 1:
        return convert_to_facebook_mp4(uploads[0])
    declared = sum(upload.size or 0 for upload in uploads)
    if declared > MAX_CLIP_BYTES:
        raise ClipExportError("Clip is too large")
    with tempfile.TemporaryDirectory() as raw:
        folder = Path(raw)
        jobs: list[tuple[Path, Path]] = []
        for index, upload in enumerate(uploads):
            suffix = Path(upload.name or "clip.webm").suffix or ".webm"
            src = folder / f"in{index}{suffix}"
            mid = folder / f"mid{index}.mp4"
            _write_upload(upload, src)
            jobs.append((src, mid))
        workers = min(4, len(jobs))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            list(pool.map(lambda pair: _normalize_one(*pair), jobs))
        mids = [mid for _src, mid in jobs]
        listing = folder / "list.txt"
        listing.write_text(concat_list_text([path.name for path in mids]))
        dest = folder / "output.mp4"
        try:
            _run_ffmpeg(concat_copy_args(listing, dest))
        except ClipExportError:
            silent: list[Path] = []
            for index, mid in enumerate(mids):
                quiet = folder / f"silent{index}.mp4"
                _run_ffmpeg(facebook_mp4_args(mid, quiet, audio=False))
                silent.append(quiet)
            listing.write_text(concat_list_text([path.name for path in silent]))
            _run_ffmpeg(concat_copy_args(listing, dest))
        if not dest.exists() or dest.stat().st_size == 0:
            raise ClipExportError("Conversion produced an empty file")
        return dest.read_bytes()


def uploads_from_request(request) -> list[UploadedFile]:
    files = list(request.FILES.getlist("files"))
    if files:
        return files
    return list(request.FILES.getlist("file"))
