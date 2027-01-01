# Changelog

## v2.1.3 — JS runtime required (real root cause of format failures)
- Root cause, plainly: YouTube now requires an external JavaScript
  runtime for yt-dlp's challenge solver (yt-dlp-ejs) — Deno >= 2.3 by
  default, or Node >= 22 when explicitly enabled. Without one, formats
  go missing ("Requested format is not available") and downloads 403.
  Worse, v2.1.1 pinned `player_client` to android/ios/web; those
  clients are PO-token-gated and can return zero formats, which likely
  caused/worsened the failures nayeem kept hitting.
- Removed player_client pinning by default (yt-dlp chooses its own
  clients). 403/format fallbacks now try web_safari, then mweb, then
  web with `b/best` — never android/ios first.
- JS runtime detection at startup/download: Deno >= 2.3 on PATH, else
  Node >= 22 enabled via `js_runtimes`. Missing/old runtime gives a
  friendly error with the exact fix: `winget install DenoLand.Deno`,
  reopen terminal/VS Code, restart GrabReel.
- `/api/health` now reports yt-dlp version + JS runtime found/missing;
  frontend shows a warning banner with install steps when missing;
  `run.py` prints both at startup.
- `requirements.txt` adds `yt-dlp-ejs`.
- Regression tests: no default player_client pin, Deno/Node detection
  (mocked), missing-runtime message, health payload, banner wiring.

## v2.1.2 — "Requested format is not available" fetch fix
- Fixed Fetch dying with `ERROR: [youtube] <id>: Requested format is not
  available` on some videos: metadata fetch now uses a permissive format
  selector (`bv*+ba/b`) with `ignore_no_formats_error`, so format
  selection can never fail a metadata-only fetch. If one player-client
  set exposes no usable formats, Fetch retries other client sets and
  still returns title/thumbnail/presets instead of an error.
- Presets are derived from the video's actual formats: webm-only sources
  still get MP4 options (ffmpeg merges to MP4), audio-only sources no
  longer show fake MP4s, and storyboard-only/empty format lists offer
  all presets rather than failing.
- Download now also retries on format-not-available (not just HTTP 403),
  ending with a plain `b/best` attempt, and shows a friendly message
  suggesting MP4 Best quality / 360p + `pip install -U yt-dlp`.
- Regression tests added with the exact reported error and video ID.

## v2.1.1 — HTTP 403 download fix
- Fixed "unable to download video data: HTTP Error 403: Forbidden" after a
  successful Fetch: yt-dlp now uses `player_client` android/ios/web with a
  browser User-Agent, and a 403 automatically retries with backup player
  clients plus a simpler progressive MP4 format before giving up. Stale
  `.part` files are no longer resumed.
- ANSI colour codes can no longer leak into the UI (`no_color` in yt-dlp
  options, stripped again in backend error mapping and in the frontend).
  A still-blocked download now shows a friendly message telling the user
  to run `pip install -U yt-dlp`.
- Thumbnail fallback: if the preview image fails to load, the UI swaps in
  `https://i.ytimg.com/vi/<id>/hqdefault.jpg`, then hides the image
  cleanly instead of showing broken alt text.
- `requirements.txt` now requires a recent yt-dlp (`>=2026.12.6`); old
  yt-dlp versions are the usual cause of YouTube 403s.
- Regression tests added with the exact reported 403 error string.

## v2.1.0 — Professional polish pass
- Design system: CSS tokens for colour, spacing, type, radius, borders and
  shadows; every component now reads from the same scale. Cream/coral
  sticker identity unchanged.
- Contrast fix: white text on bright coral was 3.1:1 (fails WCAG AA);
  filled buttons/headline accent now use a deeper coral at 5.4:1, bright
  coral stays decorative. Secondary/error text colours also AA-checked.
- Accessibility: skip link, semantic landmarks, labelled sections, live
  regions for status/progress, real progressbar semantics, one visible
  focus-ring style, aria-invalid on the link field, arrow-key/Home/End
  navigation in the format radio group (roving tabindex), focus moves to
  the preview title and the save button, 44px+ touch targets,
  reduced-motion stops marquee/shimmer/slide animations.
- States: loading skeleton while fetching, friendly empty-history state
  (Clear disabled when empty), indeterminate progress while converting,
  honest errors for private/unavailable/age-restricted videos, missing
  ffmpeg, and an unreachable local server; polling gives up gracefully
  instead of spinning forever.
- Responsive: tablet/phone breakpoints, flex input can shrink, no
  horizontal overflow; hover effects only on hover-capable devices.
- Backend quality: type hints + docstrings throughout, single version
  source (`backend/__version__`), friendly yt-dlp error mapping with
  truncation, progress percent clamped to 100, atomic history writes,
  corrupt-history tolerance, finished-job pruning, security headers, and
  finished files served only from inside the download folder.
- Tests: 18 -> 70, all network-mocked (URL shapes incl. lookalike hosts,
  error mapping, API hardening, history edges, frontend a11y/contrast
  contracts).
- README rewritten: features, architecture, design notes, security/legal
  notes, screenshot placeholders, VS Code run steps.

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
