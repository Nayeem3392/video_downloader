"""Core download logic for GrabReel (yt-dlp based, network-mockable).

Legal note: this tool is for content you own or have the rights/permission
to download (your own uploads, Creative Commons, public domain, or with the
creator's permission). It does not bypass DRM or paywalls.
"""
from __future__ import annotations

import re
import shutil
import subprocess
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
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]|\x1b\][^\x07]*\x07")
MAX_DURATION_SECONDS = 2 * 60 * 60  # 2 hours, keeps the laptop light

# Do NOT pin player_client by default. In 2026 the android/ios clients
# are PO-token-gated and can return zero formats ("Requested format is
# not available") when pinned manually; yt-dlp's own default client
# choice is maintained upstream and works with the JS challenge solver.
# Only on 403/format failure do we retry other web-family clients.
FALLBACK_PLAYER_CLIENTS = [["web_safari"], ["mweb"]]
# Metadata fetch must never die in format selection: permissive selector
# plus ignore_no_formats_error (yt-dlp then returns metadata even when a
# client exposes no downloadable formats for this video).
FETCH_FORMAT = "bv*+ba/b"
FETCH_PLAYER_CLIENTS: list[list[str] | None] = [None, ["web_safari"], ["mweb"]]

# YouTube now requires an external JavaScript runtime for yt-dlp's
# challenge solver (yt-dlp-ejs). Deno >= 2.3 is yt-dlp's default; Node
# >= 22 works only when explicitly enabled via js_runtimes. Without a
# runtime, formats go missing and downloads 403 -- this, not the video,
# was the root cause of the repeated format-not-available failures.
JS_RUNTIME_MINIMUMS = {"deno": (2, 3, 0), "node": (22, 0, 0)}
MISSING_JS_RUNTIME_MESSAGE = (
    "GrabReel needs a JavaScript runtime for YouTube (yt-dlp challenge "
    "solver) and none was found. Install Deno: open PowerShell and run "
    "winget install DenoLand.Deno -- then close and reopen VS Code / the "
    "terminal, restart GrabReel (python run.py), and try again. "
    "(Node 22+ also works if already installed.)"
)
_js_runtime_cache: dict[str, Any] | None = None
_js_runtime_checked = False


def _parse_version(text: str) -> tuple[int, ...]:
    match = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", text or "")
    if not match:
        return ()
    return tuple(int(g or 0) for g in match.groups())


def detect_js_runtime(which=None, runner=None) -> dict[str, Any] | None:
    """Find a supported JS runtime: Deno >= 2.3 first, else Node >= 22.

    Returns {name, path, version, supported} for the best runtime found
    (supported=False if found but too old), or None if neither exists.
    ``which``/``runner`` are injectable so tests never touch the system.
    """
    which = which or shutil.which
    runner = runner or (lambda path: subprocess.run(
        [path, "--version"], capture_output=True, text=True, timeout=5))
    found: dict[str, Any] | None = None
    for name, minimum in JS_RUNTIME_MINIMUMS.items():
        path = which(name)
        if not path:
            continue
        try:
            result = runner(path)
            output = f"{getattr(result, 'stdout', '')} {getattr(result, 'stderr', '')}"
        except Exception:
            continue
        version = _parse_version(output)
        info = {"name": name, "path": path,
                "version": ".".join(map(str, version)) or "unknown",
                "supported": bool(version) and version >= minimum}
        if info["supported"]:
            return info
        found = found or info
    return found


def js_runtime_status(refresh: bool = False) -> dict[str, Any]:
    """Cached JS-runtime status for health checks / startup log."""
    global _js_runtime_cache, _js_runtime_checked
    if refresh or not _js_runtime_checked:
        _js_runtime_cache = detect_js_runtime()
        _js_runtime_checked = True
    runtime = _js_runtime_cache
    return {
        "found": bool(runtime and runtime["supported"]),
        "name": runtime["name"] if runtime else None,
        "version": runtime["version"] if runtime else None,
        "path": runtime["path"] if runtime else None,
        "supported": bool(runtime and runtime["supported"]),
        "message": None if (runtime and runtime["supported"])
                   else MISSING_JS_RUNTIME_MESSAGE,
    }


def _js_runtimes_opts() -> dict[str, Any]:
    """yt-dlp js_runtimes option for the detected runtime.

    Deno is yt-dlp's default, Node must be explicitly enabled:
    {'node': {'path': ...}}. Missing/old runtime -> friendly error
    before any network call, instead of a cryptic format failure.
    """
    status = js_runtime_status()
    if not status["supported"]:
        raise DownloadError(MISSING_JS_RUNTIME_MESSAGE)
    return {status["name"]: {"path": status["path"]}}


def yt_dlp_version() -> str | None:
    try:
        import yt_dlp
        return yt_dlp.version.__version__
    except Exception:
        return None
_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def strip_ansi(text: str) -> str:
    """Remove terminal colour/control codes so they never reach the UI."""
    return _ANSI_RE.sub("", text or "").replace("\r", " ").strip()


def thumbnail_fallback_url(video_id: str) -> str:
    """Stable public thumbnail URL for a video ID."""
    return f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"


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


def _base_opts(player_clients: list[str] | None = None) -> dict[str, Any]:
    """yt-dlp options shared by info and download calls (laptop-light).

    No player_client pin by default (see FALLBACK_PLAYER_CLIENTS note);
    extractor_args is only added for explicit fallback attempts.
    Raises DownloadError with install steps if no JS runtime is found.
    """
    opts: dict[str, Any] = {
        "quiet": True, "no_warnings": True, "noplaylist": True,
        # no_color: yt-dlp must never emit ANSI codes into error text
        # that ends up rendered in the web UI.
        "no_color": True,
        "socket_timeout": 30, "retries": 5, "fragment_retries": 5,
        "extractor_retries": 3, "file_access_retries": 3,
        # A 403 leaves a stale .part file; never resume it on retry.
        "continuedl": False, "overwrites": True,
        "restrictfilenames": False, "windowsfilenames": True,
        "http_headers": {
            "User-Agent": _USER_AGENT,
            "Accept-Language": "en-IN,en;q=0.9",
        },
        "js_runtimes": _js_runtimes_opts(),
    }
    if player_clients:
        opts["extractor_args"] = {
            "youtube": {"player_client": list(player_clients)}}
    return opts


def _usable_formats(info: dict[str, Any]) -> list[dict[str, Any]]:
    """Formats that carry real audio/video (not storyboards/thumbnails)."""
    out = []
    for fmt in info.get("formats") or []:
        if not isinstance(fmt, dict):
            continue
        vcodec, acodec = fmt.get("vcodec"), fmt.get("acodec")
        # Fakes/old extractors may omit codecs; height implies video.
        if vcodec in (None, "none") and acodec in (None, "none") \
                and not fmt.get("height"):
            continue
        if fmt.get("format_note") == "storyboard":
            continue
        out.append(fmt)
    return out


def available_presets(info: dict[str, Any]) -> list[dict[str, str]]:
    """Presets worth offering for this video, from its actual formats.

    Video presets above the source's best height are hidden (no fake
    1080p for a 480p upload). A webm-only source still gets MP4 presets:
    the download selectors fall back to bv*+ba/b and ffmpeg merges to
    MP4. With no format info at all (metadata-only fetch), offer every
    preset rather than failing -- download has its own fallbacks.
    """
    formats = _usable_formats(info)
    if not formats:
        return [{"id": pid, "label": p["label"], "kind": p["kind"]}
                for pid, p in PRESETS.items()]
    heights = [f["height"] for f in formats
               if f.get("height") and f.get("vcodec") != "none"]
    max_height = max(heights) if heights else None
    has_video = bool(heights) or any(
        f.get("vcodec") not in (None, "none") for f in formats)
    out = []
    for pid, preset in PRESETS.items():
        if preset["kind"] == "video" and not has_video:
            continue  # audio-only source: do not offer fake MP4s
        if preset["height"] and max_height and preset["height"] > max_height:
            continue  # do not offer 1080p for a 480p video
        out.append({"id": pid, "label": preset["label"], "kind": preset["kind"]})
    return out or [{"id": "mp4-best", "label": PRESETS["mp4-best"]["label"],
                    "kind": "video"}]


def _is_forbidden(exc: Exception) -> bool:
    text = strip_ansi(str(exc)).lower()
    return "403" in text or "forbidden" in text


def _is_format_unavailable(exc: Exception) -> bool:
    text = strip_ansi(str(exc)).lower()
    return ("requested format is not available" in text
            or "no video formats" in text
            or "format is not available" in text)


def _is_retryable(exc: Exception) -> bool:
    return _is_forbidden(exc) or _is_format_unavailable(exc)


def _friendly_ydl_error(exc: Exception, action: str) -> DownloadError:
    """Turn a raw yt-dlp failure into a short, honest user message."""
    text = strip_ansi(str(exc))
    lowered = text.lower()
    if _is_forbidden(exc):
        return DownloadError(
            "YouTube blocked the download (HTTP 403 Forbidden). GrabReel "
            "already retried with backup settings. Update yt-dlp with: "
            "pip install -U yt-dlp yt-dlp-ejs — then restart GrabReel and "
            "try again. If it still fails, try MP4 360p."
        )
    if _is_format_unavailable(exc):
        return DownloadError(
            "That exact format is not available for this video. GrabReel "
            "already retried with backup formats. Try MP4 Best quality or "
            "MP4 360p, and update with: pip install -U yt-dlp yt-dlp-ejs — "
            "then restart GrabReel and try again."
        )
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
    """Fetch title/channel/duration/thumbnail and the usable presets.

    Metadata only: a permissive format selector + ignore_no_formats_error
    so format selection can never fail the fetch (the TM94cVYP988 bug:
    yt-dlp's default selector raised "Requested format is not available"
    during extract_info). If one player-client set exposes no usable
    formats, retry the next set before settling for metadata-only.
    """
    canonical = canonical_url(url)
    factory = ydl_factory or _default_ydl_factory
    info: dict[str, Any] | None = None
    last_exc: Exception | None = None
    for clients in FETCH_PLAYER_CLIENTS:
        opts = {**_base_opts(clients), "skip_download": True,
                "format": FETCH_FORMAT, "ignore_no_formats_error": True}
        try:
            with factory(opts) as ydl:
                candidate = ydl.extract_info(canonical, download=False)
        except DownloadError:
            raise
        except Exception as exc:  # yt-dlp raises many types
            last_exc = exc
            if _is_format_unavailable(exc):
                continue  # another client may expose formats
            raise _friendly_ydl_error(exc, "Could not fetch that video") from exc
        if candidate:
            info = candidate
            if _usable_formats(candidate):
                break
            # Metadata but no formats from this client set: try next,
            # keeping this as the fallback so fetch still succeeds.
    if not info:
        if last_exc is not None:
            raise _friendly_ydl_error(
                last_exc, "Could not fetch that video") from last_exc
        raise DownloadError("Could not fetch that video. Check the link and try again.")
    duration = info.get("duration")
    if duration and duration > MAX_DURATION_SECONDS:
        raise DownloadError("That video is over 2 hours. Pick something shorter to keep things light.")
    video_id = info.get("id") or extract_video_id(url)
    fallback_thumb = thumbnail_fallback_url(video_id)
    return {
        "id": video_id,
        "url": canonical,
        "title": info.get("title") or "Untitled video",
        "channel": info.get("channel") or info.get("uploader") or "Unknown channel",
        "duration_seconds": duration,
        # yt-dlp's thumbnail can 404 (e.g. a missing max-res variant);
        # always give the UI a stable fallback to swap in on error.
        "thumbnail": info.get("thumbnail") or fallback_thumb,
        "thumbnail_fallback": fallback_thumb,
        "view_count": info.get("view_count"),
        "presets": available_presets(info),
    }


def _simpler_format(preset_id: str) -> str:
    """Progressive/single-file selector used on 403 fallback attempts.

    Merged video+audio format URLs are the ones that most often 403;
    a single progressive MP4 (or plain best audio) is far more reliable.
    """
    preset = PRESETS[preset_id]
    if preset["kind"] == "audio":
        return "ba[ext=m4a]/ba/b"
    height = preset["height"]
    cap = f"[height<={height}]" if height else ""
    return f"b[ext=mp4]{cap}/b{cap}/b"


def build_download_opts(preset_id: str, dest_dir: Path,
                        progress_hook: Callable[[dict[str, Any]], None] | None = None,
                        player_clients: list[str] | None = None,
                        format_override: str | None = None,
                        ) -> dict[str, Any]:
    """Build yt-dlp options for one preset (audio adds an ffmpeg step)."""
    if preset_id not in PRESETS:
        raise DownloadError("Pick a format first.")
    preset = PRESETS[preset_id]
    opts = {
        **_base_opts(player_clients),
        "format": format_override or preset["format"],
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
    if preset_id not in PRESETS:
        raise DownloadError("Pick a format first.")
    # Attempt 1: requested preset format. On HTTP 403 or format-not-
    # available, retry with other player clients + simpler formats.
    # Final attempt: plain b/best -- if the chosen height/container does
    # not exist for this video, take whatever single best file exists
    # instead of failing with "Requested format is not available".
    attempts: list[tuple[list[str] | None, str | None]] = [
        (None, None),
        *[(clients, _simpler_format(preset_id))
          for clients in FALLBACK_PLAYER_CLIENTS],
        (["web"],
         "b/best" if PRESETS[preset_id]["kind"] == "video" else "ba/b/best"),
    ]
    info: dict[str, Any] | None = None
    filepath: Path | None = None
    last_exc: Exception | None = None
    for index, (clients, fmt) in enumerate(attempts):
        opts = build_download_opts(preset_id, dest_dir, hook,
                                   player_clients=clients,
                                   format_override=fmt)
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
            last_exc = None
            break
        except DownloadError:
            raise
        except Exception as exc:  # yt-dlp raises many types
            last_exc = exc
            if not _is_retryable(exc) or index == len(attempts) - 1:
                break
            if progress_cb:
                progress_cb({"status": "downloading", "percent": None,
                             "speed": None, "eta_seconds": None,
                             "downloaded_bytes": 0, "total_bytes": None})
    if last_exc is not None:
        raise _friendly_ydl_error(last_exc, "Download failed") from last_exc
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
