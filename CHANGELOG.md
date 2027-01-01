# Changelog

## v2.0.0 — GrabReel
- Replaced Streamlit + Cobalt API (MP3-only, broken) with FastAPI + yt-dlp.
- New Gen Z cream/coral sticker frontend: marquee, bento tiles, chunky type.
- Format/quality picker (MP4 360p–best, MP3 128/192/320, M4A), filtered
  to qualities the source actually has.
- Live download progress (percent/speed/ETA), background jobs, save-to-device.
- Local download history with clear button.
- Rights-confirmation checkbox + honest legal note; no DRM/paywall bypass.
- Link validation, 2-hour duration guard, honest error messages.
- Network-mocked pytest suite. README with VS Code steps.
- `.gitignore` now blocks `cookies.txt`, downloads and `data/`.
