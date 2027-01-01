"""GrabReel API: video info, download jobs with progress, and history.

Runs locally on the user's laptop. State is deliberately simple: jobs live
in memory (a restart forgets them, files stay on disk) and history is one
JSON file under ``data/``. Nothing leaves the machine except the yt-dlp
requests to YouTube itself.

Legal note: only for content the user owns or has the rights/permission to
download. Every download requires an explicit rights confirmation; there
is no DRM or paywall bypass.
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import __version__, downloader
from .downloader import DownloadError

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend"
DATA_DIR = Path(os.environ.get("GRABREEL_DATA_DIR", ROOT / "data"))
DOWNLOAD_DIR = DATA_DIR / "downloads"
HISTORY_FILE = DATA_DIR / "history.json"

MAX_HISTORY_ITEMS = 50
MAX_REMEMBERED_JOBS = 50  # finished jobs are pruned beyond this

app = FastAPI(title="GrabReel", version=__version__)
_jobs: dict[str, dict[str, Any]] = {}
_lock = threading.Lock()


class InfoRequest(BaseModel):
    """POST /api/info body."""

    url: str


class DownloadRequest(BaseModel):
    """POST /api/download body; rights confirmation is mandatory."""

    url: str
    preset: str
    confirm_rights: bool = False


@app.middleware("http")
async def security_headers(request: Request, call_next):
    """Small hardening headers; the app is local-only but cheap to add."""
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    return response


def _require_header(value: str | None) -> None:
    """Require the custom header on state-changing calls.

    A cross-site form/fetch cannot set custom headers without a CORS
    preflight (which this app never approves), so this blocks drive-by
    POSTs from other sites open in the same browser.
    """
    if value != "1":
        raise HTTPException(400, "Missing request header.")


def _load_history() -> list[dict[str, Any]]:
    """Read history, tolerating a missing or corrupt file."""
    try:
        items = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(items, list):
        return []
    return [item for item in items if isinstance(item, dict)][:MAX_HISTORY_ITEMS]


def _save_history(items: list[dict[str, Any]]) -> None:
    """Write history atomically (temp file + replace) so a crash mid-write
    cannot leave a half-written JSON file behind."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = HISTORY_FILE.with_suffix(".json.tmp")
    tmp.write_text(
        json.dumps(items[:MAX_HISTORY_ITEMS], indent=2), encoding="utf-8")
    tmp.replace(HISTORY_FILE)


def _prune_jobs() -> None:
    """Forget the oldest finished jobs so memory stays flat. Caller holds
    ``_lock``. Running jobs are never pruned."""
    finished = [job_id for job_id, job in _jobs.items()
                if job.get("status") in ("done", "error")]
    excess = len(_jobs) - MAX_REMEMBERED_JOBS
    for job_id in finished[:max(excess, 0)]:
        del _jobs[job_id]


def _run_job(job_id: str, url: str, preset: str) -> None:
    """Background-thread worker: download, then record job + history."""

    def progress(update: dict[str, Any]) -> None:
        with _lock:
            if job_id in _jobs:
                _jobs[job_id].update(update)
                if update.get("status") == "finished":
                    # Bytes are down; ffmpeg merge/convert may still run.
                    _jobs[job_id]["status"] = "processing"
                    _jobs[job_id]["percent"] = 100

    try:
        result = downloader.download(url, preset, DOWNLOAD_DIR, progress)
        with _lock:
            _jobs[job_id].update({
                "status": "done", "percent": 100,
                "title": result["title"], "filename": result["filename"],
                "path": result["path"], "size_bytes": result["size_bytes"],
            })
            history = _load_history()
            history.insert(0, {
                "title": result["title"], "filename": result["filename"],
                "preset": preset, "size_bytes": result["size_bytes"],
                "url": result["url"], "downloaded_at": int(time.time()),
            })
            _save_history(history)
            _prune_jobs()
    except Exception as exc:  # surfaced to the user via job status
        with _lock:
            if job_id in _jobs:
                _jobs[job_id].update({"status": "error", "error": str(exc)})
            _prune_jobs()


@app.get("/api/health")
def health() -> dict[str, Any]:
    """Liveness + version + yt-dlp/JS-runtime probe.

    YouTube needs a JS runtime (Deno >= 2.3 or Node >= 22) for yt-dlp's
    challenge solver; without it formats go missing. The frontend shows
    a warning banner with install steps when ``js_runtime.found`` is
    false, instead of letting Fetch/Download fail cryptically.
    """
    runtime = downloader.js_runtime_status()
    return {"ok": True, "app": "GrabReel", "version": __version__,
            "yt_dlp_version": downloader.yt_dlp_version(),
            "js_runtime": runtime}


@app.post("/api/info")
def info(req: InfoRequest,
         x_grabreel_request: str | None = Header(default=None)) -> dict[str, Any]:
    """Preview metadata and the presets this video actually supports."""
    _require_header(x_grabreel_request)
    try:
        return downloader.fetch_info(req.url)
    except DownloadError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/download")
def start_download(req: DownloadRequest,
                   x_grabreel_request: str | None = Header(default=None),
                   ) -> dict[str, str]:
    """Validate, then start a background download job."""
    _require_header(x_grabreel_request)
    if not req.confirm_rights:
        raise HTTPException(
            400, "Please confirm you have the rights to download this content.")
    try:
        downloader.canonical_url(req.url)
        if req.preset not in downloader.PRESETS:
            raise DownloadError("Pick a format first.")
    except DownloadError as exc:
        raise HTTPException(400, str(exc)) from exc
    job_id = uuid.uuid4().hex[:12]
    with _lock:
        _jobs[job_id] = {"id": job_id, "status": "downloading", "percent": 0,
                         "preset": req.preset}
        _prune_jobs()
    threading.Thread(target=_run_job, args=(job_id, req.url, req.preset),
                     daemon=True).start()
    return {"job_id": job_id}


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str) -> dict[str, Any]:
    """Poll one job. The server-side file path is never exposed."""
    with _lock:
        job = dict(_jobs.get(job_id) or {})
    if not job:
        raise HTTPException(404, "Job not found.")
    job.pop("path", None)  # never leak server paths
    return job


@app.get("/api/jobs/{job_id}/file")
def job_file(job_id: str) -> FileResponse:
    """Serve a finished download, only from inside the download folder."""
    with _lock:
        job = dict(_jobs.get(job_id) or {})
    if job.get("status") != "done" or not job.get("path"):
        raise HTTPException(404, "File is not ready yet.")
    path = Path(job["path"]).resolve()
    if not path.is_relative_to(DOWNLOAD_DIR.resolve()):
        raise HTTPException(404, "File is not available.")
    if not path.exists():
        raise HTTPException(404, "File was removed from disk.")
    return FileResponse(path, filename=job["filename"],
                        media_type="application/octet-stream")


@app.get("/api/history")
def history() -> dict[str, list[dict[str, Any]]]:
    """Recent downloads, newest first (local file only)."""
    return {"items": _load_history()}


@app.delete("/api/history")
def clear_history(x_grabreel_request: str | None = Header(default=None),
                  ) -> dict[str, bool]:
    """Clear the local download history."""
    _require_header(x_grabreel_request)
    _save_history([])
    return {"ok": True}


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    """Serve the single-page frontend."""
    return (FRONTEND / "index.html").read_text(encoding="utf-8")


if FRONTEND.exists():
    app.mount("/static", StaticFiles(directory=FRONTEND), name="static")
