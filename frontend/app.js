"use strict";
const $ = (id) => document.getElementById(id);
const headers = { "Content-Type": "application/json", "X-GrabReel-Request": "1" };
let currentUrl = "", selectedPreset = null, pollTimer = null;

function showError(msg) { const e = $("error"); e.textContent = msg; e.hidden = !msg; }
function fmtDuration(s) {
  if (!s && s !== 0) return "";
  const m = Math.floor(s / 60), sec = String(s % 60).padStart(2, "0");
  return `${m}:${sec}`;
}
function fmtSize(b) {
  if (!b) return "";
  const units = ["B", "KB", "MB", "GB"]; let i = 0;
  while (b >= 1024 && i < 3) { b /= 1024; i++; }
  return `${b.toFixed(1)} ${units[i]}`;
}

async function loadHistory() {
  try {
    const data = await (await fetch("/api/history")).json();
    const list = $("historyList");
    if (!data.items.length) {
      list.innerHTML = '<li class="meta">Nothing yet. Your downloads will show up here.</li>';
      return;
    }
    list.innerHTML = "";
    for (const item of data.items) {
      const li = document.createElement("li");
      const left = document.createElement("span"); left.textContent = item.title;
      const right = document.createElement("span"); right.className = "meta";
      right.textContent = `${item.preset} · ${fmtSize(item.size_bytes)} · ${new Date(item.downloaded_at * 1000).toLocaleDateString()}`;
      li.append(left, right); list.appendChild(li);
    }
  } catch { /* history is optional */ }
}

$("paste").addEventListener("click", async () => {
  try { $("url").value = await navigator.clipboard.readText(); }
  catch { showError("Clipboard blocked — paste the link manually."); }
});

$("fetch").addEventListener("click", async () => {
  showError(""); $("preview").hidden = true; $("saveFile").hidden = true;
  const url = $("url").value.trim();
  if (!url) return showError("Paste a YouTube link first.");
  $("fetch").disabled = true; $("fetch").textContent = "Fetching…";
  try {
    const res = await fetch("/api/info", { method: "POST", headers, body: JSON.stringify({ url }) });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Could not fetch that video.");
    currentUrl = data.url;
    $("title").textContent = data.title;
    $("meta").textContent = [data.channel, fmtDuration(data.duration_seconds),
      data.view_count ? `${Number(data.view_count).toLocaleString()} views` : ""]
      .filter(Boolean).join(" · ");
    if (data.thumbnail) $("thumb").src = data.thumbnail;
    const box = $("presets"); box.innerHTML = ""; selectedPreset = null;
    for (const preset of data.presets) {
      const chip = document.createElement("button");
      chip.type = "button"; chip.className = "chip"; chip.setAttribute("role", "radio");
      chip.setAttribute("aria-checked", "false"); chip.textContent = preset.label;
      chip.addEventListener("click", () => {
        selectedPreset = preset.id;
        box.querySelectorAll(".chip").forEach(c => c.setAttribute("aria-checked", "false"));
        chip.setAttribute("aria-checked", "true");
      });
      box.appendChild(chip);
      if (!selectedPreset && preset.id === "mp4-720") chip.click();
    }
    if (!selectedPreset && box.firstChild) box.firstChild.click();
    $("preview").hidden = false;
  } catch (err) { showError(err.message); }
  finally { $("fetch").disabled = false; $("fetch").textContent = "Fetch →"; }
});

$("download").addEventListener("click", async () => {
  showError("");
  if (!selectedPreset) return showError("Pick a format first.");
  if (!$("rights").checked)
    return showError("Please confirm you have the rights to download this content.");
  $("download").disabled = true; $("saveFile").hidden = true;
  $("progressBox").hidden = false; $("barFill").style.width = "2%";
  $("progressText").textContent = "Starting…";
  try {
    const res = await fetch("/api/download", {
      method: "POST", headers,
      body: JSON.stringify({ url: currentUrl, preset: selectedPreset, confirm_rights: true }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Download could not start.");
    clearInterval(pollTimer);
    pollTimer = setInterval(() => poll(data.job_id), 800);
    poll(data.job_id);
  } catch (err) {
    showError(err.message); $("download").disabled = false; $("progressBox").hidden = true;
  }
});

async function poll(jobId) {
  try {
    const job = await (await fetch(`/api/jobs/${jobId}`)).json();
    const pct = job.percent ?? 0;
    $("barFill").style.width = `${Math.max(pct, 2)}%`;
    if (job.status === "downloading") {
      const speed = job.speed ? ` · ${fmtSize(job.speed)}/s` : "";
      const eta = job.eta_seconds ? ` · ${job.eta_seconds}s left` : "";
      $("progressText").textContent = `Downloading… ${pct}%${speed}${eta}`;
    } else if (job.status === "processing") {
      $("progressText").textContent = "Processing / converting…";
    } else if (job.status === "done") {
      clearInterval(pollTimer);
      $("progressText").textContent = `Done! ${job.filename} (${fmtSize(job.size_bytes)})`;
      const save = $("saveFile");
      save.href = `/api/jobs/${jobId}/file`; save.hidden = false;
      $("download").disabled = false; loadHistory();
    } else if (job.status === "error") {
      clearInterval(pollTimer);
      showError(job.error || "Download failed. Try again.");
      $("download").disabled = false;
    }
  } catch { /* keep polling */ }
}

$("clearHistory").addEventListener("click", async () => {
  await fetch("/api/history", { method: "DELETE", headers }); loadHistory();
});
$("url").addEventListener("keydown", (e) => { if (e.key === "Enter") $("fetch").click(); });
loadHistory();
