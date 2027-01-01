"""Regression tests for nayeem's 2027-01-01 screenshot.

Fetch worked (title/channel/duration/views) but MP4 720p download failed:
    Download failed: [0;31mERROR:[0m unable to download video data:
    HTTP Error 403: Forbidden
ANSI colour codes leaked into the UI and the thumbnail was broken.
All network access is faked through the injected ydl_factory.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend import downloader
from backend.downloader import DownloadError

VID = "H5rPIFJVTF4"  # video from the reported screenshot link shape
# His exact error, with the real ESC bytes yt-dlp emitted.
EXACT_403 = ("\x1b[0;31mERROR:\x1b[0m unable to download video data: "
             "HTTP Error 403: Forbidden")


def test_strip_ansi_removes_colour_codes():
    assert downloader.strip_ansi(EXACT_403) == (
        "ERROR: unable to download video data: HTTP Error 403: Forbidden")
    assert "\x1b" not in downloader.strip_ansi(EXACT_403)


def test_base_opts_no_color_and_no_player_client_pin(tmp_path):
    opts = downloader.build_download_opts("mp4-720", tmp_path)
    assert opts["no_color"] is True
    # v2.1.3: android/ios pinning caused zero-format failures (PO-token
    # gated); default must let yt-dlp choose its own clients.
    assert "extractor_args" not in opts
    assert "Mozilla/5.0" in opts["http_headers"]["User-Agent"]
    assert opts["retries"] >= 3 and opts["continuedl"] is False


class Flaky403YDL:
    """403s on the first N attempts, then downloads successfully."""
    failures_left = 1
    seen_opts = []

    def __init__(self, opts):
        self.opts = opts
        Flaky403YDL.seen_opts.append(opts)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def extract_info(self, url, download=False):
        if Flaky403YDL.failures_left > 0:
            Flaky403YDL.failures_left -= 1
            raise RuntimeError(EXACT_403)
        dest = Path(self.opts["outtmpl"].split("%(")[0])
        fake = dest / "video.mp4"
        fake.write_bytes(b"fake-video-bytes")
        return {"title": "Recovered",
                "requested_downloads": [{"filepath": str(fake)}]}


@pytest.mark.parametrize("failures", [1, 2])
def test_download_recovers_from_403_with_fallback(tmp_path, failures):
    Flaky403YDL.failures_left = failures
    Flaky403YDL.seen_opts = []
    result = downloader.download(
        f"https://youtu.be/{VID}", "mp4-720", tmp_path,
        ydl_factory=Flaky403YDL)
    assert result["filename"] == "video.mp4"
    assert len(Flaky403YDL.seen_opts) == failures + 1
    # Fallback attempts use other player clients + simpler format.
    retry_opts = Flaky403YDL.seen_opts[1]
    assert retry_opts["extractor_args"]["youtube"]["player_client"] == \
        ["web_safari"]
    assert retry_opts["format"].startswith("b[ext=mp4][height<=720]")


def test_download_403_gives_friendly_message_after_retries(tmp_path):
    Flaky403YDL.failures_left = 99
    Flaky403YDL.seen_opts = []
    with pytest.raises(DownloadError) as excinfo:
        downloader.download(f"https://youtu.be/{VID}", "mp4-720", tmp_path,
                            ydl_factory=Flaky403YDL)
    message = str(excinfo.value)
    assert len(Flaky403YDL.seen_opts) == 4  # primary + 2 fallbacks + b/best
    assert "403" in message
    assert "pip install -U yt-dlp" in message
    assert "\x1b" not in message and "[0;31m" not in message


def test_non_403_error_does_not_retry(tmp_path):
    class YDL:
        calls = 0

        def __init__(self, opts):
            YDL.calls += 1

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download=False):
            raise RuntimeError("\x1b[0;31mERROR:\x1b[0m Video unavailable")

    with pytest.raises(DownloadError, match="unavailable"):
        downloader.download(f"https://youtu.be/{VID}", "mp4-720", tmp_path,
                            ydl_factory=YDL)
    assert YDL.calls == 1


def test_fetch_info_thumbnail_fallback():
    def info_ydl(info):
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

    expected = f"https://i.ytimg.com/vi/{VID}/hqdefault.jpg"
    # Missing thumbnail -> stable fallback used directly.
    info = downloader.fetch_info(f"https://youtu.be/{VID}",
                                 ydl_factory=info_ydl({"duration": 198}))
    assert info["thumbnail"] == expected
    assert info["thumbnail_fallback"] == expected
    # Present-but-possibly-broken thumbnail -> fallback still provided.
    info = downloader.fetch_info(
        f"https://youtu.be/{VID}",
        ydl_factory=info_ydl({"duration": 198,
                              "thumbnail": "https://i.ytimg.com/broken.webp"}))
    assert info["thumbnail"].endswith("broken.webp")
    assert info["thumbnail_fallback"] == expected


def test_frontend_thumbnail_and_ansi_guards():
    js = (Path(__file__).resolve().parent.parent
          / "frontend" / "app.js").read_text(encoding="utf-8")
    assert "thumbnail_fallback" in js and "hqdefault.jpg" in js
    assert "thumb.onerror" in js
    assert "cleanMessage" in js  # ANSI stripped before display


def test_requirements_pin_recent_yt_dlp():
    req = (Path(__file__).resolve().parent.parent
           / "requirements.txt").read_text(encoding="utf-8")
    assert "yt-dlp>=2026." in req
