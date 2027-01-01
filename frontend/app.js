"use strict";
/* GrabReel frontend: fetch preview -> pick format -> download with progress.
   No dependencies. All user-visible text is set via textContent (never
   innerHTML with server data), so titles cannot inject markup. */

const $ = (id) => document.getElementById(id);
const HEADERS = { "Content-Type": "application/json", "X-GrabReel-Request": "1" };
const POLL_MS = 800;
const MAX_POLL_FAILURES = 8; // ~6s of silence before we call it lost

let currentUrl = "";
let selectedPreset = null;
let pollTimer = null;
let pollFailures = 0;

/* ---------- formatting helpers ---------- */

function fmtDuration(seconds) {
  if (seconds == null || Number.isNaN(seconds)) return "";
  const total = Math.round(seconds);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = String(total % 60).padStart(2, "0");
  return h > 0 ? `${h}:${String(m).padStart(2, "0")}:${s}` : `${m}:${s}`;
}

function fmtSize(bytes) {
  if (!bytes) return "";
  const units = ["B", "KB", "MB", "GB"];
  let value = bytes;
  let i = 0;
  while (value >= 1024 && i < units.length - 1) { value /= 1024; i += 1; }
  return `${value.toFixed(1)} ${units[i]}`;
}

function fmtViews(count) {
  if (!count) return "";
  return `${new Intl.NumberFormat("en", { notation: "compact" }).format(count)} views`;
}

/* ---------- status / error reporting ---------- */

function announce(message) {
  // Polite live region for screen-reader-only progress milestones.
  $("status").textContent = message;
}

function cleanMessage(message) {
  // Defence in depth: strip terminal ANSI colour codes (and the stray
  // "[0;31m" text left if the escape byte was mangled) before display.
  return String(message || "")
    .replace(/\u001b\[[0-9;]*[A-Za-z]/g, "")
    .replace(/\[[0-9;]*m/g, "")
    .trim();
}

function showError(message) {
  message = cleanMessage(message);
  const box = $("error");
  box.textContent = message || "";
  box.hidden = !message;
  $("url").setAttribute("aria-invalid", message ? "true" : "false");
}

function friendlyError(err, fallback) {
  // fetch() rejects with TypeError when the local server is unreachable.
  if (err instanceof TypeError) {
    return "Could not reach GrabReel on this laptop. Is it still running? " +
      "Check the terminal, then try again.";
  }
  return (err && err.message) || fallback;
}

async function apiJson(path, options = {}) {
  const res = await fetch(path, { headers: HEADERS, ...options });
  let data = null;
  try { data = await res.json(); } catch { /* non-JSON error page */ }
  if (!res.ok) {
    throw new Error((data && data.detail) || `Request failed (${res.status}). Try again.`);
  }
  return data;
}

/* ---------- history ---------- */

function renderHistory(items) {
  const list = $("historyList");
  list.textContent = "";
  $("clearHistory").disabled = items.length === 0;
  if (!items.length) {
    const li = document.createElement("li");
    li.className = "empty-state";
    const strong = document.createElement("strong");
    strong.textContent = "Nothing here yet";
    li.append(strong, "Your downloads will show up here, saved only on this device.");
    list.appendChild(li);
    return;
  }
  for (const item of items) {
    const li = document.createElement("li");
    const left = document.createElement("span");
    left.textContent = item.title || "Untitled";
    const right = document.createElement("span");
    right.className = "meta";
    const when = item.downloaded_at
      ? new Date(item.downloaded_at * 1000).toLocaleDateString() : "";
    right.textContent = [item.preset, fmtSize(item.size_bytes), when]
      .filter(Boolean).join(" · ");
    li.append(left, right);
    list.appendChild(li);
  }
}

async function loadHistory() {
  try {
    const data = await apiJson("/api/history");
    renderHistory(Array.isArray(data.items) ? data.items : []);
  } catch { /* history is optional; keep the empty state */ }
}

$("clearHistory").addEventListener("click", async () => {
  $("clearHistory").disabled = true;
  try {
    await apiJson("/api/history", { method: "DELETE" });
    renderHistory([]);
    announce("Download history cleared.");
  } catch (err) {
    showError(friendlyError(err, "Could not clear history."));
    async function checkRuntime() {
  // YouTube needs Deno/Node for yt-dlp; warn up front with install steps.
  try {
    const health = await apiJson("/api/health");
    const runtime = health.js_runtime || {};
    if (!runtime.found) {
      const box = $("runtimeWarning");
      box.textContent = runtime.message ||
        "JavaScript runtime missing: run winget install DenoLand.Deno, " +
        "then restart the terminal and GrabReel.";
      box.hidden = false;
    }
  } catch { /* health check is best-effort; fetch errors still surface */ }
}

loadHistory();
checkRuntime();
  }
});

/* ---------- format picker (radio group, arrow-key navigation) ---------- */

function selectPreset(chip, { focus = false } = {}) {
  selectedPreset = chip.dataset.presetId;
  for (const other of $("presets").querySelectorAll(".chip")) {
    const isSelected = other === chip;
    other.setAttribute("aria-checked", String(isSelected));
    other.tabIndex = isSelected ? 0 : -1; // roving tabindex
  }
  if (focus) chip.focus();
}

function renderPresets(presets) {
  const box = $("presets");
  box.textContent = "";
  selectedPreset = null;
  for (const preset of presets) {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "chip";
    chip.dataset.presetId = preset.id;
    chip.setAttribute("role", "radio");
    chip.setAttribute("aria-checked", "false");
    chip.tabIndex = -1;
    chip.textContent = preset.label;
    chip.addEventListener("click", () => selectPreset(chip));
    box.appendChild(chip);
  }
  const chips = [...box.querySelectorAll(".chip")];
  const preferred = chips.find((c) => c.dataset.presetId === "mp4-720") || chips[0];
  if (preferred) selectPreset(preferred);
}

$("presets").addEventListener("keydown", (event) => {
  const chips = [...$("presets").querySelectorAll(".chip")];
  const index = chips.indexOf(document.activeElement);
  if (index === -1) return;
  let next = null;
  if (event.key === "ArrowRight" || event.key === "ArrowDown") {
    next = chips[(index + 1) % chips.length];
  } else if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
    next = chips[(index - 1 + chips.length) % chips.length];
  } else if (event.key === "Home") {
    next = chips[0];
  } else if (event.key === "End") {
    next = chips[chips.length - 1];
  }
  if (next) {
    event.preventDefault();
    selectPreset(next, { focus: true });
  }
});

/* ---------- fetch preview ---------- */

$("paste").addEventListener("click", async () => {
  try {
    $("url").value = await navigator.clipboard.readText();
    showError("");
    $("url").focus();
  } catch {
    showError("Clipboard blocked — paste the link manually with Ctrl+V.");
    $("url").focus();
  }
});

$("fetchForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  showError("");
  const url = $("url").value.trim();
  if (!url) {
    showError("Paste a YouTube link first.");
    $("url").focus();
    return;
  }
  const fetchBtn = $("fetch");
  $("preview").hidden = true;
  $("saveFile").hidden = true;
  $("loading").hidden = false;
  fetchBtn.disabled = true;
  fetchBtn.setAttribute("aria-busy", "true");
  fetchBtn.textContent = "Fetching…";
  announce("Fetching video details…");
  try {
    const data = await apiJson("/api/info", {
      method: "POST",
      body: JSON.stringify({ url }),
    });
    currentUrl = data.url;
    $("title").textContent = data.title;
    $("meta").textContent = [
      data.channel,
      fmtDuration(data.duration_seconds),
      fmtViews(data.view_count),
    ].filter(Boolean).join(" · ");
    const thumb = $("thumb");
    const fallbackThumb = data.thumbnail_fallback ||
      (data.id ? `https://i.ytimg.com/vi/${data.id}/hqdefault.jpg` : "");
    thumb.alt = ""; // no broken-alt text on the yellow box while loading
    thumb.onload = () => { thumb.alt = `Thumbnail for ${data.title}`; };
    thumb.onerror = () => {
      if (fallbackThumb && thumb.src !== fallbackThumb) {
        thumb.src = fallbackThumb; // one retry with the stable URL
      } else {
        thumb.onerror = null;
        thumb.removeAttribute("src");
        thumb.alt = "";
        thumb.hidden = true;
      }
    };
    const thumbSrc = data.thumbnail || fallbackThumb;
    if (thumbSrc) {
      thumb.hidden = false;
      thumb.src = thumbSrc;
    } else {
      thumb.removeAttribute("src");
      thumb.hidden = true;
    }
    renderPresets(data.presets || []);
    $("rights").checked = false;
    $("preview").hidden = false;
    announce(`Found: ${data.title}. Pick a format, confirm your rights, then download.`);
    $("title").focus();
  } catch (err) {
    showError(friendlyError(err, "Could not fetch that video."));
  } finally {
    $("loading").hidden = true;
    fetchBtn.disabled = false;
    fetchBtn.removeAttribute("aria-busy");
    fetchBtn.textContent = "Fetch →";
  }
});

/* ---------- download + progress polling ---------- */

function setProgress(percent, text) {
  const fill = $("barFill");
  const bar = $("progressBar");
  if (percent == null) {
    fill.classList.add("indeterminate");
    bar.removeAttribute("aria-valuenow");
    bar.setAttribute("aria-valuetext", text);
  } else {
    const clamped = Math.min(100, Math.max(0, percent));
    fill.classList.remove("indeterminate");
    fill.style.width = `${Math.max(clamped, 2)}%`;
    bar.setAttribute("aria-valuenow", String(Math.round(clamped)));
    bar.removeAttribute("aria-valuetext");
  }
  $("progressText").textContent = text;
}

function stopPolling() {
  clearInterval(pollTimer);
  pollTimer = null;
}

function finishDownload(jobId, job) {
  stopPolling();
  setProgress(100, `Done! ${job.filename} (${fmtSize(job.size_bytes)})`);
  const save = $("saveFile");
  save.href = `/api/jobs/${jobId}/file`;
  save.hidden = false;
  $("download").disabled = false;
  announce("Download complete. Use the Save file to device button.");
  save.focus();
  async function checkRuntime() {
  // YouTube needs Deno/Node for yt-dlp; warn up front with install steps.
  try {
    const health = await apiJson("/api/health");
    const runtime = health.js_runtime || {};
    if (!runtime.found) {
      const box = $("runtimeWarning");
      box.textContent = runtime.message ||
        "JavaScript runtime missing: run winget install DenoLand.Deno, " +
        "then restart the terminal and GrabReel.";
      box.hidden = false;
    }
  } catch { /* health check is best-effort; fetch errors still surface */ }
}

loadHistory();
checkRuntime();
}

function failDownload(message) {
  stopPolling();
  $("progressBox").hidden = true;
  $("download").disabled = false;
  showError(message);
}

async function poll(jobId) {
  let job;
  try {
    job = await apiJson(`/api/jobs/${jobId}`);
    pollFailures = 0;
  } catch {
    pollFailures += 1;
    if (pollFailures >= MAX_POLL_FAILURES) {
      failDownload("Lost contact with GrabReel while downloading. " +
        "Check the terminal — the file may still finish in data/downloads.");
    }
    return;
  }
  if (job.status === "downloading") {
    const speed = job.speed ? ` · ${fmtSize(job.speed)}/s` : "";
    const eta = job.eta_seconds ? ` · about ${job.eta_seconds}s left` : "";
    const pct = job.percent ?? null;
    setProgress(pct, pct == null
      ? `Downloading…${speed}${eta}`
      : `Downloading… ${pct}%${speed}${eta}`);
  } else if (job.status === "processing") {
    setProgress(null, "Processing / converting… almost there.");
  } else if (job.status === "done") {
    finishDownload(jobId, job);
  } else if (job.status === "error") {
    failDownload(job.error || "Download failed. Try again.");
  }
}

$("download").addEventListener("click", async () => {
  showError("");
  if (!selectedPreset) return showError("Pick a format first.");
  if (!$("rights").checked) {
    showError("Please confirm you have the rights to download this content.");
    $("rights").focus();
    return;
  }
  $("download").disabled = true;
  $("saveFile").hidden = true;
  $("progressBox").hidden = false;
  setProgress(null, "Starting…");
  announce("Download started.");
  try {
    const data = await apiJson("/api/download", {
      method: "POST",
      body: JSON.stringify({
        url: currentUrl, preset: selectedPreset, confirm_rights: true,
      }),
    });
    stopPolling();
    pollFailures = 0;
    pollTimer = setInterval(() => poll(data.job_id), POLL_MS);
    poll(data.job_id);
  } catch (err) {
    failDownload(friendlyError(err, "Download could not start."));
  }
});

async function checkRuntime() {
  // YouTube needs Deno/Node for yt-dlp; warn up front with install steps.
  try {
    const health = await apiJson("/api/health");
    const runtime = health.js_runtime || {};
    if (!runtime.found) {
      const box = $("runtimeWarning");
      box.textContent = runtime.message ||
        "JavaScript runtime missing: run winget install DenoLand.Deno, " +
        "then restart the terminal and GrabReel.";
      box.hidden = false;
    }
  } catch { /* health check is best-effort; fetch errors still surface */ }
}

loadHistory();
checkRuntime();
