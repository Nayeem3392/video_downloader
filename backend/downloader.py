"""Core download logic for GrabReel (yt-dlp based, network-mockable).

Legal note: this tool is for content you own or have the rights/permission
to download (your own uploads, Creative Commons, public domain, or with the
creator's permission). It does not bypass DRM or paywalls.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

# A yt-dlp factory: takes an options dict, returns a YoutubeDL-like object.
# Tests inject a fake so no network is ever touched.
YdlFactory = Callable[[dict[str, Any]], Any]
ProgressCallback = Callable[[dict[str, Any]], None]

ALLOWED_HOSTS = {
    "youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com",
    "youtu.be", "www.youtu.be", "youtube-nocookie.com", "www.youtube-nocookie.com",
}
_VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
MAX_DURATION_SECONDS = 2 * 60 * 60  # 2 hours, keeps the laptop light


class DownloadError(ValueError):
    """User-facing download problem."""


def extract_video_id(url: str) -> str:
    """Return the 11-character video ID from a YouTube URL.

    Accepts watch / youtu.be / Shorts / live / embed / Music links on an
    allow-list of YouTube hosts; anything else raises DownloadError with a
    message safe to show the user.
    """
    if not url or not isinstance(url, str):
        raise DownloadError("Paste a YouTube link first.")
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https"):
        raise DownloadError("That does not look like a valid link.")
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_HOSTS:
        raise DownloadError("Only YouTube links are supported right now.")
    candidate = ""
    if host.endswith("youtu.be"):
        candidate = parsed.path.strip("/").split("/")[0]
    elif parsed.path == "/watch":
        candidate = (parse_qs(parsed.query).get("v") or [""])[0]
    else:
        parts = [p for p in parsed.path.split("/") if p]
        if len(parts) >= 2 and parts[0] in ("shorts", "live", "embed", "v"):
            candidate = parts[1]
    if not _VIDEO_ID.match(candidate or ""):
        raise DownloadError("Could not find a video ID in that link.")
    return candidate


def canonical_url(url: str) -> str:
    """Normalise any accepted YouTube link to a plain watch URL."""
    return f"https://www.youtube.com/watch?v={extract_video_id(url)}"


# preset_id -> (label, kind, yt-dlp format, container, max_height or None)
PRESETS: dict[str, dict] = {
    "mp4-best": {"label": "MP4 · Best quality", "kind": "video", "height": None,
                 "format": "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b"},
    "mp4-1080": {"label": "MP4 · 1080p", "kind": "video", "height": 1080,
                 "format": "bv*[ext=mp4][height<=1080]+ba[ext=m4a]/b[ext=mp4][height<=1080]/bv*[height<=1080]+ba/b[height<=1080]"},
    "mp4-720": {"label": "MP4 · 720p", "kind": "video", "height": 720,
                "format": "bv*[ext=mp4][height<=720]+ba[ext=m4a]/b[ext=mp4][height<=720]/bv*[height<=720]+ba/b[height<=720]"},
    "mp4-480": {"label": "MP4 · 480p", "kind": "video", "height": 480,
                "format": "bv*[ext=mp4][height<=480]+ba[ext=m4a]/b[ext=mp4][height<=480]/bv*[height<=480]+ba/b[height<=480]"},
    "mp4-360": {"label": "MP4 · 360p · smallest", "kind": "video", "height": 360,
                "format": "bv*[ext=mp4][height<=360]+ba[ext=m4a]/b[ext=mp4][height<=360]/bv*[height<=360]+ba/b[height<=360]"},
    "mp3-320": {"label": "MP3 · 320 kbps", "kind": "audio", "height": None,
                "format": "ba/b", "audio_codec": "mp3", "audio_quality": "320"},
    "mp3-192": {"label": "MP3 · 192 kbps", "kind": "audio", "height": None,
                "format": "ba/b", "audio_codec": "mp3", "audio_quality": "192"},
    "mp3-128": {"label": "MP3 · 128 kbps · smallest", "kind": "audio", "height": None,
                "format": "ba/b", "audio_codec": "mp3", "audio_quality": "128"},
    "m4a-best": {"label": "M4A · Original audio", "kind": "audio", "height": None,
                 "format": "ba[ext=m4a]/ba/b", "audio_codec": "m4a", "audio_quality": "0"},
}


def _default_ydl_factory(opts: dict[str, Any]) -> Any:
    import yt_dlp  # lazy: tests inject a fake, no network needed
    return yt_dlp.YoutubeDL(opts)


def _base_opts() -> dict[str, Any]:
    """yt-dlp options shared by info and download calls (laptop-light)."""
    return {
        "quiet": True, "no_warnings": True, "noplaylist": True,
        "socket_timeout": 30, "retries": 3, "fragment_retries": 3,
        "restrictfilenames": False, "windowsfilenames": True,
    }


def available_presets(info: dict[str, Any]) -> list[dict[str, str]]:
    """Presets worth offering for this video.

    Video presets above the source's best height are hidden (no fake
    1080p for a 480p upload); audio presets are always offered.
    """
    heights = [f.get("height") for f in info.get("formats") or [] if f.get("height")]
    max_height = max(heights) if heights else None
    out = []
    for pid, preset in PRESETS.items():
        if preset["height"] and max_height and preset["height"] > max_height:
            continue  # do not offer 1080p for a 480p video
        out.append({"id": pid, "label": preset["label"], "kind": preset["kind"]})
    return out


def _friendly_ydl_error(exc: Exception, action: str) -> DownloadError:
    """Turn a raw yt-dlp failure into a short, honest user message."""
    text = str(exc)
    lowered = text.lower()
    known = [
        ("private video", "That video is private, so it cannot be fetched."),
        ("video unavailable", "That video is unavailable (removed or region-blocked)."),
        ("age-restricted", "That video is age-restricted and cannot be fetched without sign-in."),
        ("confirm your age", "That video is age-restricted and cannot be fetched without sign-in."),
        ("sign in to confirm", "YouTube is asking for sign-in confirmation for this video."),
        ("copyright", "That video is blocked on copyright grounds."),
        ("ffmpeg", "ffmpeg is missing or failed. Install it (winget install Gyan.FFmpeg) and retry."),
    ]
    for needle, message in known:
        if needle in lowered:
            return DownloadError(message)
    detail = text.strip().splitlines()[0][:200] if text.strip() else "unknown error"
    return DownloadError(f"{action}: {detail}")


def fetch_info(url: str, ydl_factory: YdlFactory | None = None) -> dict[str, Any]:
    """Fetch title/channel/duration/thumbnail and the usable presets."""
    canonical = canonical_url(url)
    factory = ydl_factory or _default_ydl_factory
    try:
        with factory({**_base_opts(), "skip_download": True}) as ydl:
            info = ydl.extract_info(canonical, download=False)
    except DownloadError:
        raise
    except Exception as exc:  # yt-dlp raises many types
        raise _friendly_ydl_error(exc, "Could not fetch that video") from exc
    if not info:
        raise DownloadError("Could not fetch that video. Check the link and try again.")
    duration = info.get("duration")
    if duration and duration > MAX_DURATION_SECONDS:
        raise DownloadError("That video is over 2 hours. Pick something shorter to keep things light.")
    return {
        "id": info.get("id") or extract_video_id(url),
        "url": canonical,
        "title": info.get("title") or "Untitled video",
        "channel": info.get("channel") or info.get("uploader") or "Unknown channel",
        "duration_seconds": duration,
        "thumbnail": info.get("thumbnail"),
        "view_count": info.get("view_count"),
        "presets": available_presets(info),
    }


def build_download_opts(preset_id: str, dest_dir: Path,
                        progress_hook: Callable[[dict[str, Any]], None] | None = None,
                        ) -> dict[str, Any]:
    """Build yt-dlp options for one preset (audio adds an ffmpeg step)."""
    if preset_id not in PRESETS:
        raise DownloadError("Pick a format first.")
    preset = PRESETS[preset_id]
    opts = {
        **_base_opts(),
        "format": preset["format"],
        "outtmpl": str(Path(dest_dir) / "%(title).80s [%(id)s].%(ext)s"),
        "merge_output_format": "mp4" if preset["kind"] == "video" else None,
        "progress_hooks": [progress_hook] if progress_hook else [],
    }
    if preset["kind"] == "audio":
        opts["postprocessors"] = [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": preset["audio_codec"],
            "preferredquality": preset["audio_quality"],
        }]
    return {k: v for k, v in opts.items() if v is not None}


def download(url: str, preset_id: str, dest_dir: Path,
             progress_cb: ProgressCallback | None = None,
             ydl_factory: YdlFactory | None = None) -> dict[str, Any]:
    """Download one video/audio file; report progress via ``progress_cb``.

    Returns title/filename/path/size/preset/url. Raises DownloadError with
    a user-safe message on any failure.
    """
    canonical = canonical_url(url)
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)

    def hook(event: dict):
        if not progress_cb:
            return
        total = event.get("total_bytes") or event.get("total_bytes_estimate")
        done = event.get("downloaded_bytes") or 0
        progress_cb({
            "status": event.get("status", "downloading"),
            "percent": min(100.0, round(done * 100 / total, 1)) if total else None,
            "speed": event.get("speed"),
            "eta_seconds": event.get("eta"),
            "downloaded_bytes": done,
            "total_bytes": total,
        })

    factory = ydl_factory or _default_ydl_factory
    opts = build_download_opts(preset_id, dest_dir, hook)
    try:
        with factory(opts) as ydl:
            info = ydl.extract_info(canonical, download=True)
            filepath = None
            requested = (info or {}).get("requested_downloads") or []
            if requested and requested[0].get("filepath"):
                filepath = Path(requested[0]["filepath"])
            elif info:
                filepath = Path(ydl.prepare_filename(info))
                if PRESETS[preset_id]["kind"] == "audio":
                    filepath = filepath.with_suffix(
                        "." + PRESETS[preset_id]["audio_codec"])
    except DownloadError:
        raise
    except Exception as exc:
        raise _friendly_ydl_error(exc, "Download failed") from exc
    if not filepath or not filepath.exists():
        raise DownloadError("Download finished but the file was not found. Try again.")
    return {
        "title": (info or {}).get("title") or filepath.stem,
        "filename": filepath.name,
        "path": str(filepath),
        "size_bytes": filepath.stat().st_size,
        "preset": preset_id,
        "url": canonical,
    }
