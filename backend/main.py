"""GrabReel API: info, download jobs with progress, and history."""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import downloader
from .downloader import DownloadError

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend"
DATA_DIR = Path(os.environ.get("GRABREEL_DATA_DIR", ROOT / "data"))
DOWNLOAD_DIR = DATA_DIR / "downloads"
HISTORY_FILE = DATA_DIR / "history.json"

app = FastAPI(title="GrabReel", version="2.0.0")
_jobs: dict[str, dict] = {}
_lock = threading.Lock()


class InfoRequest(BaseModel):
    url: str


class DownloadRequest(BaseModel):
    url: str
    preset: str
    confirm_rights: bool = False


def _require_header(value: str | None):
    if value != "1":
        raise HTTPException(400, "Missing request header.")


def _load_history() -> list[dict]:
    try:
        return json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def _save_history(items: list[dict]):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_FILE.write_text(json.dumps(items[:50], indent=2), encoding="utf-8")


def _run_job(job_id: str, url: str, preset: str):
    def progress(update: dict):
        with _lock:
            if job_id in _jobs:
                _jobs[job_id].update(update)
                if update.get("status") == "finished":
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
    except Exception as exc:
        with _lock:
            if job_id in _jobs:
                _jobs[job_id].update({"status": "error", "error": str(exc)})


@app.get("/api/health")
def health():
    return {"ok": True, "app": "GrabReel", "version": "2.0.0"}


@app.post("/api/info")
def info(req: InfoRequest, x_grabreel_request: str | None = Header(default=None)):
    _require_header(x_grabreel_request)
    try:
        return downloader.fetch_info(req.url)
    except DownloadError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/download")
def start_download(req: DownloadRequest,
                   x_grabreel_request: str | None = Header(default=None)):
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
    threading.Thread(target=_run_job, args=(job_id, req.url, req.preset),
                     daemon=True).start()
    return {"job_id": job_id}


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str):
    with _lock:
        job = dict(_jobs.get(job_id) or {})
    if not job:
        raise HTTPException(404, "Job not found.")
    job.pop("path", None)  # never leak server paths
    return job


@app.get("/api/jobs/{job_id}/file")
def job_file(job_id: str):
    with _lock:
        job = dict(_jobs.get(job_id) or {})
    if job.get("status") != "done" or not job.get("path"):
        raise HTTPException(404, "File is not ready yet.")
    path = Path(job["path"])
    if not path.exists():
        raise HTTPException(404, "File was removed from disk.")
    return FileResponse(path, filename=job["filename"],
                        media_type="application/octet-stream")


@app.get("/api/history")
def history():
    return {"items": _load_history()}


@app.delete("/api/history")
def clear_history(x_grabreel_request: str | None = Header(default=None)):
    _require_header(x_grabreel_request)
    _save_history([])
    return {"ok": True}


@app.get("/", response_class=HTMLResponse)
def index():
    return (FRONTEND / "index.html").read_text(encoding="utf-8")


if FRONTEND.exists():
    app.mount("/static", StaticFiles(directory=FRONTEND), name="static")
