"""Regression tests for nayeem's TM94cVYP988 fetch failure.

Fetch died with:
    Could not fetch that video: ERROR: [youtube] TM94cVYP988:
    Requested format is not available. Use --list-formats ...
Root cause: fetch_info set no format, so yt-dlp ran its default format
selection during metadata extraction and raised when the player clients
exposed no matching formats. All network access is faked.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend import downloader
from backend.downloader import DownloadError

VID = "TM94cVYP988"
EXACT = (f"ERROR: [youtube] {VID}: Requested format is not available. "
         "Use --list-formats for a list of available formats")
WEBM_ONLY = [
    {"format_id": "248", "ext": "webm", "height": 1080,
     "vcodec": "vp9", "acodec": "none"},
    {"format_id": "251", "ext": "webm", "height": None,
     "vcodec": "none", "acodec": "opus"},
]


def _ydl_class(behaviour, seen):
    class YDL:
        def __init__(self, opts):
            self.opts = opts
            seen.append(opts)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download=False):
            return behaviour(self.opts, download)
    return YDL


def test_fetch_opts_are_permissive_and_ignore_no_formats():
    seen = []
    info = {"id": VID, "title": "T", "duration": 60,
            "formats": [{"height": 720, "vcodec": "avc1", "acodec": "mp4a"}]}
    downloader.fetch_info(f"https://youtu.be/{VID}",
                          ydl_factory=_ydl_class(lambda o, d: dict(info), seen))
    assert seen[0]["format"] == "bv*+ba/b"
    assert seen[0]["ignore_no_formats_error"] is True
    assert seen[0]["skip_download"] is True


def test_fetch_recovers_when_first_client_has_no_format():
    seen, calls = [], {"n": 0}

    def behaviour(opts, download):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError(EXACT)
        return {"id": VID, "title": "Recovered", "duration": 60,
                "formats": WEBM_ONLY}

    info = downloader.fetch_info(f"https://youtu.be/{VID}",
                                 ydl_factory=_ydl_class(behaviour, seen))
    assert info["title"] == "Recovered"
    assert calls["n"] == 2
    assert info["thumbnail_fallback"] == \
        f"https://i.ytimg.com/vi/{VID}/hqdefault.jpg"


def test_fetch_empty_formats_still_returns_metadata_and_presets():
    seen = []
    info = {"id": VID, "title": "No formats", "duration": 60, "formats": []}
    result = downloader.fetch_info(
        f"https://youtu.be/{VID}",
        ydl_factory=_ydl_class(lambda o, d: dict(info), seen))
    assert result["title"] == "No formats"
    assert [p["id"] for p in result["presets"]] == list(downloader.PRESETS)
    assert result["thumbnail"] == result["thumbnail_fallback"]


def test_fetch_all_clients_format_error_is_friendly():
    seen = []

    def behaviour(opts, download):
        raise RuntimeError(EXACT)

    with pytest.raises(DownloadError) as excinfo:
        downloader.fetch_info(f"https://youtu.be/{VID}",
                              ydl_factory=_ydl_class(behaviour, seen))
    message = str(excinfo.value)
    assert "MP4 Best quality" in message and "360p" in message
    assert "pip install -U yt-dlp" in message
    assert "--list-formats" not in message


def test_available_presets_webm_only_still_offers_mp4():
    ids = [p["id"] for p in downloader.available_presets({"formats": WEBM_ONLY})]
    assert "mp4-1080" in ids and "mp4-720" in ids and "mp3-320" in ids


def test_available_presets_audio_only_hides_video():
    info = {"formats": [{"ext": "m4a", "height": None,
                         "vcodec": "none", "acodec": "mp4a"}]}
    ids = [p["id"] for p in downloader.available_presets(info)]
    assert ids and all(i.startswith(("mp3", "m4a")) for i in ids)


def test_available_presets_storyboard_only_offers_all():
    info = {"formats": [{"format_note": "storyboard", "height": 90,
                         "vcodec": "none", "acodec": "none"}]}
    ids = [p["id"] for p in downloader.available_presets(info)]
    assert ids == list(downloader.PRESETS)


def test_download_format_unavailable_falls_back_to_best(tmp_path):
    seen, calls = [], {"n": 0}

    def behaviour(opts, download):
        calls["n"] += 1
        if calls["n"] < 4:  # preset + simpler fallbacks all unavailable
            raise RuntimeError(EXACT)
        assert opts["format"] == "b/best"
        dest = Path(opts["outtmpl"].split("%(")[0])
        fake = dest / "video.webm"
        fake.write_bytes(b"fake")
        return {"title": "Recovered",
                "requested_downloads": [{"filepath": str(fake)}]}

    result = downloader.download(f"https://youtu.be/{VID}", "mp4-720",
                                 tmp_path,
                                 ydl_factory=_ydl_class(behaviour, seen))
    assert result["filename"] == "video.webm"
    assert calls["n"] == 4


def test_download_format_unavailable_friendly_after_all_retries(tmp_path):
    seen = []

    def behaviour(opts, download):
        raise RuntimeError(EXACT)

    with pytest.raises(DownloadError) as excinfo:
        downloader.download(f"https://youtu.be/{VID}", "mp4-720", tmp_path,
                            ydl_factory=_ydl_class(behaviour, seen))
    assert len(seen) == 4
    assert "not available for this video" in str(excinfo.value)
