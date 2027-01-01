"""Network-mocked tests: no real YouTube calls."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend import downloader
from backend.downloader import DownloadError


@pytest.mark.parametrize("url,vid", [
    ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"),
    ("https://youtu.be/dQw4w9WgXcQ?t=9", "dQw4w9WgXcQ"),
    ("https://www.youtube.com/shorts/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
    ("https://music.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"),
])
def test_extract_video_id(url, vid):
    assert downloader.extract_video_id(url) == vid


@pytest.mark.parametrize("url", [
    "", "not a url", "https://example.com/watch?v=dQw4w9WgXcQ",
    "https://www.youtube.com/watch?v=short", "javascript:alert(1)",
])
def test_extract_video_id_rejects(url):
    with pytest.raises(DownloadError):
        downloader.extract_video_id(url)


class FakeYDL:
    info = {
        "id": "dQw4w9WgXcQ", "title": "My Own Video", "channel": "Nayeem",
        "duration": 213, "thumbnail": "https://i.ytimg.com/x.jpg",
        "view_count": 42,
        "formats": [{"height": 360}, {"height": 720}],
    }
    last_opts = None

    def __init__(self, opts):
        FakeYDL.last_opts = opts

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def extract_info(self, url, download=False):
        if download:
            for hook in FakeYDL.last_opts.get("progress_hooks", []):
                hook({"status": "downloading", "downloaded_bytes": 50,
                      "total_bytes": 100, "speed": 1024, "eta": 3})
                hook({"status": "finished", "downloaded_bytes": 100,
                      "total_bytes": 100})
            dest = Path(FakeYDL.last_opts["outtmpl"].split("%(")[0])
            dest.mkdir(parents=True, exist_ok=True)
            fake_file = dest / "My Own Video [dQw4w9WgXcQ].mp4"
            fake_file.write_bytes(b"fake-video-bytes")
            return {**self.info, "requested_downloads": [{"filepath": str(fake_file)}]}
        return dict(self.info)

    def prepare_filename(self, info):
        return "My Own Video [dQw4w9WgXcQ].webm"


def test_fetch_info_filters_presets_by_height():
    info = downloader.fetch_info(
        "https://youtu.be/dQw4w9WgXcQ", ydl_factory=FakeYDL)
    ids = [p["id"] for p in info["presets"]]
    assert info["title"] == "My Own Video"
    assert "mp4-720" in ids and "mp3-320" in ids
    assert "mp4-1080" not in ids  # source maxes at 720p


def test_fetch_info_rejects_overlong():
    class LongYDL(FakeYDL):
        info = {**FakeYDL.info, "duration": 99999}
    with pytest.raises(DownloadError, match="2 hours"):
        downloader.fetch_info("https://youtu.be/dQw4w9WgXcQ", ydl_factory=LongYDL)


def test_download_reports_progress(tmp_path):
    seen = []
    result = downloader.download(
        "https://youtu.be/dQw4w9WgXcQ", "mp4-720", tmp_path,
        progress_cb=seen.append, ydl_factory=FakeYDL)
    assert result["filename"].endswith(".mp4")
    assert result["size_bytes"] > 0
    assert seen[0]["percent"] == 50.0


def test_mp3_preset_uses_audio_postprocessor(tmp_path):
    opts = downloader.build_download_opts("mp3-320", tmp_path)
    pp = opts["postprocessors"][0]
    assert pp["preferredcodec"] == "mp3" and pp["preferredquality"] == "320"


def test_unknown_preset_rejected(tmp_path):
    with pytest.raises(DownloadError):
        downloader.build_download_opts("mp4-9999", tmp_path)
