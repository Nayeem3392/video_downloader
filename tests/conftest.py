"""Shared fixtures: pretend a supported JS runtime exists.

GrabReel refuses to build yt-dlp options without Deno/Node (YouTube
challenge solver), so unit tests must not depend on the test machine
having one. Detection logic itself is tested with injected fakes.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend import downloader


@pytest.fixture(autouse=True)
def fake_js_runtime(monkeypatch):
    monkeypatch.setattr(downloader, "_js_runtime_cache",
                        {"name": "deno", "path": "/fake/deno",
                         "version": "2.3.0", "supported": True})
    monkeypatch.setattr(downloader, "_js_runtime_checked", True)
