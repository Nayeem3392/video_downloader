# 🎬 GrabReel — Video & MP3 Downloader

Paste a YouTube link, pick your quality, download. MP4 (360p → best) or
MP3 (128/192/320 kbps) / M4A, with live progress and download history.
Gen Z cream/coral sticker UI, runs fully on your laptop — no ads, no
sketchy converter sites.

> **Honest legal note:** only download content you own, have permission
> for, or that is Creative Commons / public domain. Downloading
> copyrighted content without rights may break YouTube's Terms and
> copyright law. GrabReel does not bypass DRM or paywalls, and asks you
> to confirm your rights before every download.

## Run it (VS Code, Windows)

1. Clone / pull this repo, open the folder in **VS Code**.
2. Open the terminal in VS Code (Terminal → New Terminal).
3. Install once:
   ```powershell
   pip install -r requirements.txt
   ```
   You also need **ffmpeg** for MP3 conversion and merging best-quality
   MP4: `winget install Gyan.FFmpeg` (then reopen the terminal).
4. Start:
   ```powershell
   python run.py
   ```
5. Open **http://127.0.0.1:8000** in Brave. Hard-refresh with Ctrl+Shift+R
   after pulling updates.
6. Stop with Ctrl+C in the terminal.

Downloads land in `data/downloads/` and also offer a "Save file to
device" button. History is stored locally in `data/history.json`.

## Features

- 🔗 YouTube link validation (watch / youtu.be / Shorts / Music links)
- 🖼️ Preview card: thumbnail, title, channel, duration, views
- 🎞️ Format + quality picker — only offers qualities the video actually has
- ⚡ Live progress: percent, speed, ETA (real yt-dlp progress hooks)
- 🕘 Download history with clear button (local only)
- ✅ Rights-confirmation checkbox before every download
- 🧪 Tests with the network mocked out — no real YouTube calls in CI

## Tests

```powershell
pip install pytest httpx
python -m pytest tests -q
```

## How it works

FastAPI backend (`backend/main.py`) + yt-dlp engine
(`backend/downloader.py`, lazy-imported so tests can inject a fake) +
dependency-free frontend (`frontend/`). Download jobs run in a
background thread; the UI polls job status for progress.

## v2 changes (from the old SonicFetch)

The old version was a Streamlit page calling the Cobalt API for MP3 only:
no quality picker, no progress, no history, generic errors, and it broke
when Cobalt's public API changed. v2 replaces it with a local yt-dlp
engine, a proper website-style frontend, format/quality presets, live
progress, history, honest errors, and tests.

⚠️ **Security cleanup needed:** an old `cookies.txt` was committed to this
repo. Delete it from GitHub history and revoke/rotate those cookies —
never commit cookies or tokens. `.gitignore` now blocks it.
