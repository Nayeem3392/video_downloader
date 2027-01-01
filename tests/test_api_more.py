"""Extra API coverage: hardening, history edges, job pruning.

The downloader is mocked/monkeypatched; no network is touched.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fastapi.testclient import TestClient

from backend import __version__, main

H = {"X-GrabReel-Request": "1"}
client = TestClient(main.app)


def _isolate_data(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATA_DIR", tmp_path)
    monkeypatch.setattr(main, "DOWNLOAD_DIR", tmp_path / "downloads")
    monkeypatch.setattr(main, "HISTORY_FILE", tmp_path / "history.json")


def test_health_reports_package_version():
    assert client.get("/api/health").json()["version"] == __version__


def test_security_headers_present():
    headers = client.get("/").headers
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert headers["referrer-policy"] == "no-referrer"


def test_unknown_job_and_file_404():
    assert client.get("/api/jobs/nope123").status_code == 404
    assert client.get("/api/jobs/nope123/file").status_code == 404


def test_download_rejects_unknown_preset_and_bad_url():
    res = client.post("/api/download", headers=H, json={
        "url": "https://youtu.be/dQw4w9WgXcQ", "preset": "mp4-9999",
        "confirm_rights": True})
    assert res.status_code == 400
    res = client.post("/api/download", headers=H, json={
        "url": "https://example.com/x", "preset": "mp3-320",
        "confirm_rights": True})
    assert res.status_code == 400


def test_clear_history_requires_header(tmp_path, monkeypatch):
    _isolate_data(tmp_path, monkeypatch)
    assert client.delete("/api/history").status_code == 400


def test_history_tolerates_corrupt_file(tmp_path, monkeypatch):
    _isolate_data(tmp_path, monkeypatch)
    (tmp_path / "history.json").write_text("{not json", encoding="utf-8")
    assert client.get("/api/history").json()["items"] == []
    (tmp_path / "history.json").write_text(
        json.dumps({"not": "a list"}), encoding="utf-8")
    assert client.get("/api/history").json()["items"] == []
    (tmp_path / "history.json").write_text(
        json.dumps([{"title": "ok"}, "junk", 42]), encoding="utf-8")
    items = client.get("/api/history").json()["items"]
    assert items == [{"title": "ok"}]


def test_history_is_capped_and_written_atomically(tmp_path, monkeypatch):
    _isolate_data(tmp_path, monkeypatch)
    main._save_history([{"title": str(i)} for i in range(80)])
    items = client.get("/api/history").json()["items"]
    assert len(items) == main.MAX_HISTORY_ITEMS
    assert not (tmp_path / "history.json.tmp").exists()


def test_job_file_refuses_paths_outside_download_dir(tmp_path, monkeypatch):
    _isolate_data(tmp_path, monkeypatch)
    outside = tmp_path / "secret.txt"
    outside.write_text("nope", encoding="utf-8")
    main._jobs["traversal1"] = {
        "id": "traversal1", "status": "done",
        "path": str(outside), "filename": "secret.txt"}
    try:
        assert client.get("/api/jobs/traversal1/file").status_code == 404
    finally:
        main._jobs.pop("traversal1", None)


def test_job_file_missing_on_disk_404(tmp_path, monkeypatch):
    _isolate_data(tmp_path, monkeypatch)
    (tmp_path / "downloads").mkdir()
    main._jobs["gone123456"] = {
        "id": "gone123456", "status": "done",
        "path": str(tmp_path / "downloads" / "gone.mp4"),
        "filename": "gone.mp4"}
    try:
        assert client.get("/api/jobs/gone123456/file").status_code == 404
    finally:
        main._jobs.pop("gone123456", None)


def test_finished_jobs_are_pruned_but_running_kept(monkeypatch):
    monkeypatch.setattr(main, "MAX_REMEMBERED_JOBS", 3)
    saved = dict(main._jobs)
    main._jobs.clear()
    main._jobs.update({
        "old-done": {"status": "done"},
        "old-error": {"status": "error"},
        "still-running": {"status": "downloading"},
        "new-done": {"status": "done"},
    })
    try:
        with main._lock:
            main._prune_jobs()
        assert "still-running" in main._jobs
        assert "new-done" in main._jobs
        assert len(main._jobs) == 3
    finally:
        main._jobs.clear()
        main._jobs.update(saved)
