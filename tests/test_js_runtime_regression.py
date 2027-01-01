"""Regression tests for v2.1.3: JS runtime + no player_client pinning.

Root cause of repeated format-not-available: YouTube requires an
external JS runtime (Deno >=2.3 default, or Node >=22 explicitly
enabled) + yt-dlp-ejs for the challenge solver; and manually pinned
android/ios player clients are PO-token-gated, returning zero formats.
"""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend import downloader
from backend.downloader import DownloadError
from backend.main import app

client = TestClient(app)


def fake_runner(outputs):
    def run(path):
        return SimpleNamespace(stdout=outputs[path], stderr="")
    return run


def test_default_opts_have_no_player_client_pin(tmp_path):
    opts = downloader.build_download_opts("mp4-720", tmp_path)
    assert "extractor_args" not in opts
    assert opts["js_runtimes"] == {"deno": {"path": "/fake/deno"}}


def test_detect_deno_supported():
    info = downloader.detect_js_runtime(
        which=lambda n: "/usr/bin/deno" if n == "deno" else None,
        runner=fake_runner({"/usr/bin/deno": "deno 2.4.1 (stable)"}))
    assert info["name"] == "deno" and info["supported"] is True


def test_detect_node_fallback_when_no_deno():
    info = downloader.detect_js_runtime(
        which=lambda n: "/usr/bin/node" if n == "node" else None,
        runner=fake_runner({"/usr/bin/node": "v22.5.0"}))
    assert info["name"] == "node" and info["supported"] is True


def test_detect_old_node_unsupported():
    info = downloader.detect_js_runtime(
        which=lambda n: "/usr/bin/node" if n == "node" else None,
        runner=fake_runner({"/usr/bin/node": "v18.19.0"}))
    assert info["supported"] is False


def test_detect_none_found():
    assert downloader.detect_js_runtime(
        which=lambda n: None, runner=fake_runner({})) is None


def test_missing_runtime_friendly_message(monkeypatch, tmp_path):
    monkeypatch.setattr(downloader, "_js_runtime_cache", None)
    monkeypatch.setattr(downloader, "_js_runtime_checked", True)
    with pytest.raises(DownloadError) as exc:
        downloader.build_download_opts("mp4-720", tmp_path)
    msg = str(exc.value)
    assert "winget install DenoLand.Deno" in msg
    assert "restart" in msg.lower()


def test_health_payload_reports_runtime_and_ytdlp():
    data = client.get("/api/health").json()
    assert data["ok"] is True and data["version"] == "2.1.3"
    assert "yt_dlp_version" in data
    assert data["js_runtime"]["found"] is True
    assert data["js_runtime"]["name"] == "deno"


def test_health_payload_missing_runtime(monkeypatch):
    monkeypatch.setattr(downloader, "_js_runtime_cache", None)
    monkeypatch.setattr(downloader, "_js_runtime_checked", True)
    data = client.get("/api/health").json()
    assert data["js_runtime"]["found"] is False
    assert "winget install DenoLand.Deno" in data["js_runtime"]["message"]


def test_requirements_include_ejs():
    req = (Path(__file__).resolve().parent.parent
           / "requirements.txt").read_text()
    assert "yt-dlp-ejs" in req


def test_frontend_runtime_banner_wired():
    root = Path(__file__).resolve().parent.parent / "frontend"
    assert 'id="runtimeWarning"' in (root / "index.html").read_text()
    js = (root / "app.js").read_text()
    assert "/api/health" in js and "runtimeWarning" in js
