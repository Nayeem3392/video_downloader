# 🎬 GrabReel — Video & MP3 Downloader

Paste a YouTube link, pick your quality, download. MP4 (360p → best) or
MP3 (128/192/320 kbps) / M4A, with live progress and download history.
Gen Z cream/coral sticker UI, runs fully on your laptop — no ads, no
sketchy converter sites, no accounts.

> **Honest legal note:** only download content you own, have permission
> for, or that is Creative Commons / public domain. Downloading
> copyrighted content without rights may break YouTube's Terms and
> copyright law. GrabReel does not bypass DRM or paywalls, and asks you
> to confirm your rights before every download.

<!-- Screenshots: add docs/screenshot-home.png (hero + downloader) and
     docs/screenshot-progress.png (preview + format picker + progress),
     then uncomment:
![GrabReel home](docs/screenshot-home.png)
![GrabReel download progress](docs/screenshot-progress.png)
-->

## Run it (VS Code, Windows)

1. Clone / pull this repo, open the folder in **VS Code**.
2. Open the terminal in VS Code (Terminal → New Terminal).
3. Install once:
   ```powershell
   pip install -r requirements.txt
   pip install -U yt-dlp yt-dlp-ejs
   winget install DenoLand.Deno
   ```
   **Deno is required** (Node 22+ also works): YouTube now needs an
   external JavaScript runtime for yt-dlp's challenge solver, otherwise
   formats go missing ("Requested format is not available") and
   downloads fail with HTTP 403. After installing Deno, **close and
   reopen VS Code / the terminal** so it is on PATH. GrabReel checks at
   startup and shows a warning banner in the page if no runtime is
   found (`/api/health` reports yt-dlp + runtime versions).
   Keep yt-dlp updated: `pip install -U yt-dlp yt-dlp-ejs`, then restart
   GrabReel.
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
device" button. History is stored locally in `data/history.json`
(newest 50, written atomically). Nothing is uploaded anywhere; the only
network traffic is yt-dlp talking to YouTube.

## Features

- 🔗 YouTube link validation (watch / youtu.be / Shorts / live / Music /
  embed links, host allow-list — lookalike domains are rejected)
- 🖼️ Preview card: thumbnail, title, channel, duration, views, with a
  loading skeleton while details fetch
- 🎞️ Format + quality picker — only offers qualities the video actually
  has; full keyboard support (arrow keys, Home/End)
- ⚡ Live progress: percent, speed, ETA (real yt-dlp progress hooks),
  indeterminate state while converting
- 🕘 Download history with clear button and a friendly empty state
  (local only)
- ✅ Rights-confirmation checkbox before every download
- 💬 Friendly, honest errors (private / unavailable / age-restricted /
  missing ffmpeg / server unreachable) instead of raw stack traces
- ♿ Accessibility: skip link, semantic landmarks, live regions,
  progressbar semantics, visible focus rings, WCAG AA text contrast,
  reduced-motion support, 44px+ touch targets
- 📱 Responsive phone / tablet / desktop layouts, no horizontal overflow
- 🧪 Tests with the network mocked out — no real YouTube calls in CI

## Architecture

```
frontend/          Dependency-free HTML/CSS/JS (no build step, no CDNs)
  index.html       Semantic page: hero, downloader card, bento, history
  styles.css       Design tokens (colour/spacing/type/radius/shadow) +
                   components; one focus style, reduced-motion rules
  app.js           Fetch preview → radio-group format picker → download
                   job polling with progress; textContent-only rendering
backend/
  main.py          FastAPI app: /api/info, /api/download, /api/jobs/{id},
                   /api/jobs/{id}/file, /api/history, /api/health
  downloader.py    yt-dlp engine (lazy-imported so tests inject a fake):
                   URL validation, presets, progress hooks, error mapping
tests/             pytest suite, network fully mocked
run.py             Entry point: python run.py
```

Design notes:

- **Jobs** run in a background thread; the UI polls `/api/jobs/{id}`.
  Finished jobs are pruned (last 50 kept) so memory stays flat.
- **Guards:** 2-hour duration cap (keeps the laptop light), preset
  allow-list, rights confirmation required server-side, custom-header
  requirement on state-changing calls (blocks drive-by POSTs from other
  sites), finished files served only from inside `data/downloads/`,
  server paths never exposed in API responses.
- **Data:** set `GRABREEL_DATA_DIR` to move downloads + history.
- **CPU-light:** plain yt-dlp + ffmpeg, no GPU, no heavy dependencies —
  built for an integrated-graphics laptop.

## Tests

```powershell
pip install pytest httpx
python -m pytest tests -q
```

The suite covers URL parsing (valid shapes + lookalike-host rejection),
preset filtering/options, progress reporting, friendly error mapping,
the full API job flow with the downloader mocked, history corruption /
capping, path-traversal refusal, security headers, and frontend
contracts (landmarks, live regions, focus/reduced-motion CSS, computed
WCAG AA contrast ratios, keyboard wiring, no `innerHTML` with server
data).

## Security & legal notes

- Local-only by design: binds to `127.0.0.1`. Do not expose it to the
  internet — it has no user authentication.
- Only download content you own or have the rights/permission for
  (your uploads, Creative Commons, public domain, creator permission).
- No DRM or paywall bypass, no cookie-based sign-in features.
- Never commit cookies, tokens or `.env` files; `.gitignore` blocks
  them along with downloads and `data/`.

⚠️ **Security cleanup needed:** an old `cookies.txt` was committed to this
repo in the past. Delete it from GitHub history and revoke/rotate those
cookies — never commit cookies or tokens. `.gitignore` now blocks it.

## Version history

See [CHANGELOG.md](CHANGELOG.md). v2 replaced the old SonicFetch
(Streamlit + Cobalt API, MP3-only, broken when Cobalt's public API
changed) with this local yt-dlp engine; v2.1 is a professional polish
pass: design-system tokens, accessibility, loading/empty/error states,
responsive fixes, code-quality and a much larger test suite.
