# Changelog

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
