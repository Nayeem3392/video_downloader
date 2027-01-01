"""Extra downloader coverage: URL shapes, friendly errors, edge cases.

All network access is faked through the injected ydl_factory.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend import downloader
from backend.downloader import DownloadError

VID = "dQw4w9WgXcQ"


@pytest.mark.parametrize("url", [
    f"https://www.youtube.com/live/{VID}",
    f"https://www.youtube.com/embed/{VID}?rel=0",
    f"https://m.youtube.com/watch?v={VID}&feature=share",
    f"https://www.youtube-nocookie.com/embed/{VID}",
    f"http://youtu.be/{VID}",
    f"  https://www.youtube.com/watch?v={VID}&list=PL123  ",
    f"https://WWW.YOUTUBE.COM/watch?v={VID}",
])
def test_extract_video_id_more_shapes(url):
    assert downloader.extract_video_id(url) == VID


@pytest.mark.parametrize("url", [
    None, 42, f"ftp://www.youtube.com/watch?v={VID}",
    "https://www.youtube.com/playlist?list=PL1234567890",
    "https://www.youtube.com/watch?v=dQw4w9WgXc!",   # bad character
    "https://www.youtube.com/watch?v=dQw4w9WgXcQQ",  # too long
    "https://youtube.com.evil.example/watch?v=" + VID,  # lookalike host
    "https://www.youtube.com/@somechannel",
])
def test_extract_video_id_rejects_more(url):
    with pytest.raises(DownloadError):
        downloader.extract_video_id(url)


def test_canonical_url_normalises():
    assert downloader.canonical_url(f"https://youtu.be/{VID}?t=9") == \
        f"https://www.youtube.com/watch?v={VID}"


class RaisingYDL:
    message = "ERROR: Video unavailable"

    def __init__(self, opts):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def extract_info(self, url, download=False):
        raise RuntimeError(self.message)


@pytest.mark.parametrize("raw,expected", [
    ("ERROR: Private video", "private"),
    ("ERROR: Video unavailable", "unavailable"),
    ("Sign in to confirm your age", "age-restricted"),
    ("Sign in to confirm you're not a bot", "sign-in"),
    ("This video is blocked on copyright grounds", "copyright"),
    ("ffmpeg not found", "ffmpeg"),
])
def test_fetch_info_friendly_errors(raw, expected):
    class YDL(RaisingYDL):
        message = raw
    with pytest.raises(DownloadError, match=expected):
        downloader.fetch_info(f"https://youtu.be/{VID}", ydl_factory=YDL)


def test_fetch_info_unknown_error_is_truncated():
    class YDL(RaisingYDL):
        message = "boom " * 200 + "\nsecond line with secrets"
    with pytest.raises(DownloadError) as excinfo:
        downloader.fetch_info(f"https://youtu.be/{VID}", ydl_factory=YDL)
    assert "second line" not in str(excinfo.value)
    assert len(str(excinfo.value)) < 260


def _info_ydl(info):
    class YDL:
        def __init__(self, opts):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download=False):
            return dict(info)
    return YDL


def test_fetch_info_defaults_and_duration_boundary():
    # Exactly at the 2-hour limit is allowed; missing fields get defaults.
    info = downloader.fetch_info(
        f"https://youtu.be/{VID}",
        ydl_factory=_info_ydl({"duration": downloader.MAX_DURATION_SECONDS}))
    assert info["title"] == "Untitled video"
    assert info["channel"] == "Unknown channel"
    assert info["id"] == VID


def test_available_presets_without_formats_offers_all():
    ids = [p["id"] for p in downloader.available_presets({})]
    assert ids == list(downloader.PRESETS)


def test_available_presets_4k_source_offers_everything():
    info = {"formats": [{"height": 2160}, {"height": None}, {}]}
    ids = [p["id"] for p in downloader.available_presets(info)]
    assert "mp4-1080" in ids and "mp4-best" in ids


def test_video_opts_merge_to_mp4_without_postprocessor(tmp_path):
    opts = downloader.build_download_opts("mp4-best", tmp_path)
    assert opts["merge_output_format"] == "mp4"
    assert "postprocessors" not in opts


def test_m4a_opts(tmp_path):
    opts = downloader.build_download_opts("m4a-best", tmp_path)
    assert opts["postprocessors"][0]["preferredcodec"] == "m4a"
    assert "merge_output_format" not in opts


def test_download_audio_suffix_fallback(tmp_path):
    """No requested_downloads: filename is derived + codec suffix applied."""
    class YDL:
        def __init__(self, opts):
            self.opts = opts

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def prepare_filename(self, info):
            return str(tmp_path / "song.webm")

        def extract_info(self, url, download=False):
            (tmp_path / "song.mp3").write_bytes(b"mp3")
            return {"title": "Song"}

    result = downloader.download(
        f"https://youtu.be/{VID}", "mp3-192", tmp_path, ydl_factory=YDL)
    assert result["filename"] == "song.mp3"


def test_download_missing_file_is_honest_error(tmp_path):
    class YDL:
        def __init__(self, opts):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def prepare_filename(self, info):
            return str(tmp_path / "nope.mp4")

        def extract_info(self, url, download=False):
            return {"title": "Ghost"}

    with pytest.raises(DownloadError, match="not found"):
        downloader.download(
            f"https://youtu.be/{VID}", "mp4-720", tmp_path, ydl_factory=YDL)


def test_progress_unknown_total_and_clamped_percent(tmp_path):
    seen = []

    class YDL:
        def __init__(self, opts):
            self.opts = opts

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download=False):
            for hook in self.opts["progress_hooks"]:
                hook({"status": "downloading", "downloaded_bytes": 10})
                hook({"status": "downloading", "downloaded_bytes": 150,
                      "total_bytes": 100})
            fake = tmp_path / "v.mp4"
            fake.write_bytes(b"x")
            return {"title": "V",
                    "requested_downloads": [{"filepath": str(fake)}]}

    downloader.download(f"https://youtu.be/{VID}", "mp4-360", tmp_path,
                        progress_cb=seen.append, ydl_factory=YDL)
    assert seen[0]["percent"] is None       # unknown total -> indeterminate
    assert seen[1]["percent"] == 100.0      # never above 100
