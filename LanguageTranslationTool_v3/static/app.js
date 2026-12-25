"use strict";
const $ = (id) => document.getElementById(id);
const MAX = 20000;
let langs = [], busy = false, debounce = null, rec = null;

// ---------- helpers ----------
function toast(msg, isErr) {
  const t = $("toast");
  t.textContent = msg;
  t.className = "show" + (isErr ? " err" : "");
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => (t.className = ""), 2600);
}
async function api(path, opts) {
  const res = await fetch(path, opts);
  let data = {};
  try { data = await res.json(); } catch (e) { /* non-JSON error */ }
  if (!res.ok) throw new Error(data.error || "Request failed (" + res.status + ")");
  return data;
}
const langName = (c) => (langs.find((l) => l.code === c) || {}).name || c;
const store = { get: (k, d) => { try { return localStorage.getItem(k) ?? d; } catch (e) { return d; } },
                set: (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* private mode */ } } };

// ---------- init ----------
async function init() {
  const theme = store.get("theme", matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  document.documentElement.dataset.theme = theme;
  try {
    langs = await api("/api/languages");
    const health = await api("/api/health");
    fillLanguages();
    fillProviders(health.providers);
  } catch (e) { toast(e.message, true); return; }
  $("source").value = store.get("source", "auto");
  $("target").value = store.get("target", "ne");
  loadHistory();
}
function fillLanguages() {
  const opts = langs.map((l) => `<option value="${l.code}">${l.name}</option>`).join("");
  $("source").innerHTML = `<option value="auto">Detect language</option>` + opts;
  $("target").innerHTML = opts;
}
function fillProviders(list) {
  $("provider").innerHTML = `<option value="">Auto (best available)</option>` +
    list.filter((p) => p.configured).map((p) => `<option value="${p.name}">${p.label}</option>`).join("");
}

// ---------- translate ----------
async function translate() {
  const text = $("input").value;
  if (!text.trim()) { $("output").textContent = ""; return; }
  if (busy) return;
  busy = true; $("translateBtn").disabled = true; $("meta").textContent = "Translating...";
  try {
    const r = await api("/api/translate", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, source: $("source").value, target: $("target").value, provider: $("provider").value }) });
    $("output").textContent = r.translation;
    $("meta").textContent = `${r.provider}${r.cached ? " (cached)" : ""}`;
    const d = $("detected");
    if ($("source").value === "auto" && r.detected_source) { d.hidden = false; d.textContent = "Detected: " + langName(r.detected_source); }
    else d.hidden = true;
    loadHistory();
  } catch (e) { toast(e.message, true); $("meta").textContent = ""; }
  finally { busy = false; $("translateBtn").disabled = false; }
}

// ---------- speech ----------
function speak(text, lang) {
  if (!("speechSynthesis" in window)) return toast("Text-to-speech is not supported in this browser.", true);
  if (!text.trim()) return;
  speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(text);
  u.lang = lang === "auto" ? "" : lang;
  speechSynthesis.speak(u);
}
function toggleMic() {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SR) return toast("Voice input is not supported in this browser (try Chrome).", true);
  if (rec) { rec.stop(); return; }
  rec = new SR();
  rec.lang = $("source").value === "auto" ? navigator.language : $("source").value;
  rec.onresult = (e) => { $("input").value += (($("input").value ? " " : "") + e.results[0][0].transcript); updateCounter(); scheduleAuto(); };
  rec.onerror = (e) => toast("Voice input error: " + e.error, true);
  rec.onend = () => { rec = null; $("micBtn").style.borderColor = ""; };
  $("micBtn").style.borderColor = "#d93025";
  rec.start();
}

// ---------- history ----------
async function loadHistory() {
  try {
    const items = await api("/api/history?limit=30");
    $("historyList").innerHTML = items.length ? "" : '<li class="muted">No translations yet.</li>';
    items.forEach((it) => {
      const li = document.createElement("li");
      const pair = document.createElement("div");
      pair.className = "pair";
      pair.textContent = `${langName(it.source)} \u2192 ${langName(it.target)} \u00b7 ${it.created}`;
      const body = document.createElement("div");
      body.textContent = it.text.length > 90 ? it.text.slice(0, 90) + "\u2026" : it.text;
      li.append(pair, body);
      li.onclick = () => { $("source").value = it.source; $("target").value = it.target; $("input").value = it.text;
                           $("output").textContent = it.result; updateCounter(); };
      $("historyList").append(li);
    });
  } catch (e) { /* history is optional */ }
}

// ---------- UI wiring ----------
function updateCounter() {
  const n = $("input").value.length;
  $("counter").textContent = `${n} / ${MAX}`;
  $("counter").style.color = n > MAX ? "#d93025" : "";
}
function scheduleAuto() {
  if (!$("auto").checked) return;
  clearTimeout(debounce);
  debounce = setTimeout(translate, 700);
}
$("input").addEventListener("input", () => { updateCounter(); scheduleAuto(); });
$("translateBtn").onclick = translate;
document.addEventListener("keydown", (e) => { if (e.ctrlKey && e.key === "Enter") translate(); });
$("source").onchange = () => store.set("source", $("source").value);
$("target").onchange = () => { store.set("target", $("target").value); if ($("auto").checked) translate(); };
$("swapBtn").onclick = () => {
  if ($("source").value === "auto") return toast("Choose a specific source language to swap.", true);
  const s = $("source").value; $("source").value = $("target").value; $("target").value = s;
  const out = $("output").textContent;
  if (out) { $("input").value = out; $("output").textContent = ""; updateCounter(); }
};
$("clearBtn").onclick = () => { $("input").value = ""; $("output").textContent = ""; $("detected").hidden = true; updateCounter(); };
$("copyBtn").onclick = async () => {
  const t = $("output").textContent;
  if (!t) return;
  try { await navigator.clipboard.writeText(t); toast("Copied!"); }
  catch (e) { const r = document.createRange(); r.selectNodeContents($("output")); getSelection().removeAllRanges(); getSelection().addRange(r); document.execCommand("copy"); toast("Copied!"); }
};
$("speakBtn").onclick = () => speak($("output").textContent, $("target").value);
$("speakInBtn").onclick = () => speak($("input").value, $("source").value);
$("micBtn").onclick = toggleMic;
$("downloadBtn").onclick = () => {
  const t = $("output").textContent;
  if (!t) return;
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([t], { type: "text/plain;charset=utf-8" }));
  a.download = `translation-${$("target").value}.txt`;
  a.click(); URL.revokeObjectURL(a.href);
};
$("fileInput").onchange = async (e) => {
  const f = e.target.files[0];
  if (!f) return;
  const fd = new FormData();
  fd.append("file", f); fd.append("source", $("source").value); fd.append("target", $("target").value); fd.append("provider", $("provider").value);
  $("meta").textContent = "Translating file...";
  try {
    const r = await api("/api/translate-file", { method: "POST", body: fd });
    $("input").value = await f.text(); updateCounter();
    $("output").textContent = r.translation; $("meta").textContent = r.provider; loadHistory();
  } catch (err) { toast(err.message, true); $("meta").textContent = ""; }
  e.target.value = "";
};
$("clearHistory").onclick = async () => { await api("/api/history", { method: "DELETE" }); loadHistory(); };
$("themeBtn").onclick = () => {
  const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = next; store.set("theme", next);
};
init();
