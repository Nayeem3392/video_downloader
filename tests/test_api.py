"""API tests with downloader mocked out."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fastapi.testclient import TestClient

from backend import main

H = {"X-GrabReel-Request": "1"}
client = TestClient(main.app)


def test_health_and_home():
    assert client.get("/api/health").json()["app"] == "GrabReel"
    home = client.get("/")
    assert home.status_code == 200 and "GRAB THE" in home.text
    assert "rights" in home.text  # honest legal note present


def test_info_requires_header_and_valid_url():
    assert client.post("/api/info", json={"url": "x"}).status_code == 400
    res = client.post("/api/info", json={"url": "https://example.com/x"}, headers=H)
    assert res.status_code == 400


def test_download_requires_rights_confirmation():
    res = client.post("/api/download", headers=H, json={
        "url": "https://youtu.be/dQw4w9WgXcQ", "preset": "mp3-320",
        "confirm_rights": False})
    assert res.status_code == 400
    assert "rights" in res.json()["detail"]


def test_download_job_flow_mocked(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DOWNLOAD_DIR", tmp_path)
    monkeypatch.setattr(main, "DATA_DIR", tmp_path)
    monkeypatch.setattr(main, "HISTORY_FILE", tmp_path / "history.json")
    fake_file = tmp_path / "song.mp3"
    fake_file.write_bytes(b"mp3-bytes")

    def fake_download(url, preset, dest, progress_cb=None):
        progress_cb({"status": "downloading", "percent": 50})
        return {"title": "Song", "filename": "song.mp3", "path": str(fake_file),
                "size_bytes": 9, "preset": preset, "url": url}

    monkeypatch.setattr(main.downloader, "download", fake_download)
    res = client.post("/api/download", headers=H, json={
        "url": "https://youtu.be/dQw4w9WgXcQ", "preset": "mp3-320",
        "confirm_rights": True})
    assert res.status_code == 200
    job_id = res.json()["job_id"]
    for _ in range(50):
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] in ("done", "error"):
            break
        time.sleep(0.05)
    assert job["status"] == "done" and "path" not in job
    assert client.get(f"/api/jobs/{job_id}/file").content == b"mp3-bytes"
    history = client.get("/api/history").json()["items"]
    assert history and history[0]["title"] == "Song"
    assert client.delete("/api/history", headers=H).status_code == 200
    assert client.get("/api/history").json()["items"] == []
