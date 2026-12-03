// Live transcription page.
// Two engines:
//   browser  -> Web Speech API (Chrome / Edge), no keys needed
//   deepgram -> mic audio streamed over WebSocket to our server, which relays to Deepgram (language=multi)

const $ = id => document.getElementById(id);
const el = {
  engine: $("engine"), lang: $("lang"), langField: $("langField"), hint: $("engineHint"),
  mic: $("micBtn"), state: $("state"), timer: $("timer"), level: $("level"),
  transcript: $("transcript"), wordCount: $("wordCount"), langBadges: $("langBadges"),
  title: $("title"), clear: $("clearBtn"), copy: $("copyBtn"), download: $("downloadBtn"), save: $("saveBtn"), autoSave: $("autoSave"), banner: $("banner"),
};

const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
const PLACEHOLDER = el.transcript.innerHTML;

let phase = "idle";          // idle | starting | recording | stopping
let committed = "";          // finalised text (all sessions)
let interim = "";            // words still being recognised
let sessionFinal = "";       // finals of the current Web Speech session
let engineTags = new Set();  // language tags reported by the server engine
let engineText = "";         // text the tags belong to (tags are dropped if the user edits)
let lastSavedText = null;
let startedAt = 0, durationSec = 0, timerId = null;

let recognition = null;                 // browser engine
let ws = null, mediaRecorder = null;    // server engine
let micStream = null, audioCtx = null, meterRaf = null, stopTimeout = null;

// ---------------------------------------------------------------- setup
init();

async function init() {
  try {
    const cfg = await api("/api/config");
    const opt = el.engine.querySelector('option[value="deepgram"]');
    if (cfg.server_engine_available) {
      opt.disabled = false;
      opt.textContent = `Server · ${cfg.server_engine} — best for Hinglish`;
      el.engine.value = "deepgram";
    }
  } catch (_) { /* server engine stays disabled */ }

  try { el.autoSave.checked = localStorage.getItem("stt.autoSave") === "1"; } catch (_) {}
  try { const l = localStorage.getItem("stt.lang"); if (l) el.lang.value = l; } catch (_) {}

  el.engine.addEventListener("change", updateEngineUi);
  el.lang.addEventListener("change", () => { try { localStorage.setItem("stt.lang", el.lang.value); } catch (_) {} });
  el.autoSave.addEventListener("change", () => { try { localStorage.setItem("stt.autoSave", el.autoSave.checked ? "1" : "0"); } catch (_) {} });
  el.mic.addEventListener("click", toggle);
  el.clear.addEventListener("click", clearAll);
  el.copy.addEventListener("click", copyText);
  el.download.addEventListener("click", downloadText);
  // Warn before leaving with a recording in progress or text that was never saved.
  window.addEventListener("beforeunload", e => {
    if (hasUnsavedWork()) { e.preventDefault(); e.returnValue = ""; }
  });
  el.save.addEventListener("click", () => save(false));
  el.transcript.addEventListener("input", updateMeta);
  document.addEventListener("keydown", e => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
      e.preventDefault();
      if (!el.save.disabled) save(false);
      return;
    }
    const t = e.target;
    if (e.code === "Space" && !(t.isContentEditable || /INPUT|TEXTAREA|SELECT|BUTTON/.test(t.tagName))) {
      e.preventDefault(); toggle();
    }
  });
  updateEngineUi();
}

function updateEngineUi() {
  const server = el.engine.value === "deepgram";
  el.langField.hidden = server;
  el.hint.textContent = server
    ? "Audio streams to this server, which relays it to Deepgram Nova-3 with language=multi: it switches between Hindi and English mid-sentence by itself and tags every word's language."
    : "Uses your browser's built-in recogniser (Chrome or Edge, needs internet). Choose hi-IN for Hinglish: Hindi words come out in Devanagari, English words usually in Latin script.";
  hideBanner();
  if (!server && !SpeechRecognition) {
    showBanner("This browser has no Web Speech API. Open the app in Chrome or Edge, or configure the server engine (DEEPGRAM_API_KEY).");
  }
}

// ---------------------------------------------------------------- start / stop
function toggle() {
  if (phase === "idle") start();
  else if (phase === "recording") stop();
}

async function start() {
  hideBanner();
  phase = "starting";
  setState("Starting…");
  el.mic.disabled = true;
  if (!committed.trim()) { committed = readEditedText(); } // keep any text already on screen
  interim = ""; sessionFinal = "";
  try {
    if (el.engine.value === "deepgram") await startServerEngine();
    else await startBrowserEngine();
  } catch (err) {
    showBanner(err.message || String(err));
    cleanup();
    phase = "idle";
    setState("Ready");
    el.mic.disabled = false;
    return;
  }
}

function onRecordingStarted() {
  phase = "recording";
  startedAt = Date.now() - durationSec * 1000; // continue the clock if resuming
  timerId = setInterval(() => { el.timer.textContent = formatDuration((Date.now() - startedAt) / 1000); }, 250);
  el.mic.disabled = false;
  el.mic.classList.add("recording");
  el.mic.setAttribute("aria-label", "Stop recording");
  el.engine.disabled = el.lang.disabled = true;
  el.transcript.contentEditable = "false";
  setState("Listening…");
  render();
}

function stop() {
  if (phase !== "recording") return;
  phase = "stopping";
  setState("Finishing…");
  el.mic.disabled = true;
  durationSec = (Date.now() - startedAt) / 1000;
  clearInterval(timerId);
  stopTimeout = setTimeout(finish, 6000); // safety net if the engine never reports back

  if (recognition) {
    recognition.stop();                  // -> onend -> finish()
  } else if (mediaRecorder && mediaRecorder.state !== "inactive") {
    mediaRecorder.stop();                // -> last chunk sent -> {"type":"stop"} -> server "closed" -> finish()
  } else {
    finish();
  }
}

function finish() {
  if (phase === "idle") return;
  clearTimeout(stopTimeout);
  if (phase === "recording") durationSec = (Date.now() - startedAt) / 1000;
  if (sessionFinal) { committed = joinText(committed, sessionFinal); sessionFinal = ""; }
  interim = "";
  cleanup();
  phase = "idle";
  el.mic.disabled = false;
  el.mic.classList.remove("recording");
  el.mic.setAttribute("aria-label", "Start recording");
  el.engine.disabled = el.lang.disabled = false;
  el.timer.textContent = formatDuration(durationSec);
  setState(committed.trim() ? "Stopped · you can edit the text before saving" : "Ready");
  render();
  if (el.autoSave.checked && committed.trim()) save(true);
}

function cleanup() {
  clearInterval(timerId);
  if (recognition) { recognition.onend = recognition.onresult = recognition.onerror = null; try { recognition.abort(); } catch (_) {} recognition = null; }
  if (mediaRecorder) { mediaRecorder.ondataavailable = mediaRecorder.onstop = null; try { if (mediaRecorder.state !== "inactive") mediaRecorder.stop(); } catch (_) {} mediaRecorder = null; }
  if (ws) { ws.onmessage = ws.onclose = ws.onerror = null; try { ws.close(); } catch (_) {} ws = null; }
  if (micStream) { micStream.getTracks().forEach(t => t.stop()); micStream = null; }
  if (meterRaf) cancelAnimationFrame(meterRaf);
  if (audioCtx) { audioCtx.close().catch(() => {}); audioCtx = null; }
  el.level.style.width = "0";
}

// ---------------------------------------------------------------- browser engine (Web Speech API)
async function startBrowserEngine() {
  if (!SpeechRecognition) throw new Error("Web Speech API is not available in this browser. Use Chrome or Edge.");
  // Mic stream only drives the level meter; the recogniser opens the mic itself.
  try { micStream = await navigator.mediaDevices.getUserMedia({ audio: true }); startMeter(micStream); } catch (_) {}

  recognition = new SpeechRecognition();
  recognition.lang = el.lang.value;
  recognition.continuous = true;
  recognition.interimResults = true;
  recognition.maxAlternatives = 1;

  recognition.onstart = () => { if (phase === "starting") onRecordingStarted(); };

  recognition.onresult = e => {
    // Rebuild from the full result list each time: avoids duplicated words.
    let fin = "", inter = "";
    for (let i = 0; i < e.results.length; i++) {
      const r = e.results[i];
      if (r.isFinal) fin = joinText(fin, r[0].transcript);
      else inter = joinText(inter, r[0].transcript);
    }
    sessionFinal = fin;
    interim = inter;
    render();
  };

  recognition.onerror = e => {
    if (e.error === "no-speech" || e.error === "aborted") return; // harmless; onend restarts
    const msg = {
      "not-allowed": "Microphone permission was denied. Allow mic access in the address bar and try again.",
      "service-not-allowed": "Speech service is not allowed here. Serve the app over https or localhost.",
      "network": "The browser's speech service needs an internet connection.",
      "audio-capture": "No microphone was found.",
      "language-not-supported": `Language ${recognition.lang} is not supported by this browser.`,
    }[e.error] || `Speech recognition error: ${e.error}`;
    showBanner(msg);
    if (phase === "starting") phase = "stopping";
    if (phase === "recording") phase = "stopping";
  };

  recognition.onend = () => {
    // Chrome ends a session after silence or ~1 minute; carry on transparently.
    committed = joinText(committed, sessionFinal);
    sessionFinal = ""; interim = "";
    if (phase === "recording") {
      try { recognition.start(); return; } catch (_) { /* fall through */ }
    }
    finish();
  };

  recognition.start();
}

// ---------------------------------------------------------------- server engine (WebSocket -> Deepgram)
async function startServerEngine() {
  if (!window.MediaRecorder) throw new Error("MediaRecorder is not supported in this browser.");
  micStream = await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 },
  }).catch(() => { throw new Error("Microphone permission was denied."); });
  startMeter(micStream);

  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${proto}://${location.host}/ws/transcribe`);

  await new Promise((resolve, reject) => {
    ws.onerror = () => reject(new Error("Could not connect to the transcription server."));
    ws.onclose = () => reject(new Error("Transcription server closed the connection."));
    ws.onmessage = ev => {
      const msg = JSON.parse(ev.data);
      if (msg.type === "ready") resolve();
      else if (msg.type === "error") reject(new Error(msg.message));
    };
  });

  ws.onmessage = ev => {
    const msg = JSON.parse(ev.data);
    if (msg.type === "transcript") {
      if (msg.is_final) {
        committed = joinText(committed, msg.text);
        engineText = committed;
        interim = "";
        (msg.languages || []).forEach(l => engineTags.add(l));
      } else {
        interim = msg.text;
      }
      render();
    } else if (msg.type === "error") {
      showBanner(msg.message);
    } else if (msg.type === "closed") {
      finish();
    }
  };
  ws.onclose = () => { if (phase !== "idle") { if (phase === "recording") showBanner("Connection to the server was lost."); finish(); } };
  ws.onerror = null;

  const mime = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus"].find(t => MediaRecorder.isTypeSupported(t));
  mediaRecorder = new MediaRecorder(micStream, mime ? { mimeType: mime } : undefined);
  mediaRecorder.ondataavailable = e => { if (e.data.size && ws && ws.readyState === WebSocket.OPEN) ws.send(e.data); };
  mediaRecorder.onstop = () => { if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: "stop" })); };
  mediaRecorder.start(250); // send a chunk every 250 ms
  onRecordingStarted();
}

// ---------------------------------------------------------------- mic level meter
function startMeter(stream) {
  try {
    audioCtx = new (window.AudioContext || window.webkitAudioContext)();
    const analyser = audioCtx.createAnalyser();
    analyser.fftSize = 512;
    audioCtx.createMediaStreamSource(stream).connect(analyser);
    const buf = new Uint8Array(analyser.fftSize);
    const loop = () => {
      analyser.getByteTimeDomainData(buf);
      let sum = 0;
      for (const v of buf) { const x = (v - 128) / 128; sum += x * x; }
      el.level.style.width = Math.min(100, Math.sqrt(sum / buf.length) * 400) + "%";
      meterRaf = requestAnimationFrame(loop);
    };
    loop();
  } catch (_) { /* meter is cosmetic */ }
}

// ---------------------------------------------------------------- rendering
function joinText(a, b) {
  a = (a || "").trim(); b = (b || "").trim();
  return a && b ? `${a} ${b}` : a || b;
}

function currentText() {
  return phase === "idle" ? readEditedText() : joinText(joinText(committed, sessionFinal), interim);
}

function readEditedText() {
  return el.transcript.querySelector(".placeholder") ? "" : el.transcript.innerText.trim();
}

function render() {
  const fin = joinText(committed, sessionFinal);
  if (!fin && !interim) {
    el.transcript.innerHTML = phase === "idle" ? PLACEHOLDER : '<span class="placeholder">Listening… start speaking</span>';
    el.transcript.contentEditable = "false";
  } else {
    el.transcript.innerHTML = escapeHtml(fin) + (interim ? `${fin ? " " : ""}<span class="interim">${escapeHtml(interim)}</span>` : "");
    el.transcript.contentEditable = phase === "idle" ? "true" : "false";
    el.transcript.scrollTop = el.transcript.scrollHeight;
  }
  updateMeta();
}

function languagesForSave(text) {
  return engineTags.size && text === engineText ? [...engineTags] : null;
}

function updateMeta() {
  const text = currentText();
  if (phase === "idle") committed = text; // keep manual edits
  const n = countWords(text);
  el.wordCount.textContent = `${n} word${n === 1 ? "" : "s"}`;
  el.langBadges.innerHTML = langBadges(languagesForSave(text) || detectLanguages(text));
  el.save.disabled = phase !== "idle" || !text || text === lastSavedText;
  el.copy.disabled = el.download.disabled = !text;
}

function hasUnsavedWork() {
  if (phase !== "idle") return true;
  const text = readEditedText();
  return Boolean(text) && text !== lastSavedText;
}

async function copyText() {
  const text = currentText();
  if (!text) return;
  try {
    await navigator.clipboard.writeText(text);
    toast("Transcript copied to clipboard");
  } catch (_) {
    // Clipboard API needs https/localhost and permission; fall back to selecting the text.
    const range = document.createRange();
    range.selectNodeContents(el.transcript);
    const sel = window.getSelection();
    sel.removeAllRanges();
    sel.addRange(range);
    toast("Text selected: press Ctrl+C to copy");
  }
}

function downloadText() {
  const text = currentText();
  if (!text) return;
  const base = (el.title.value.trim() || `transcript-${new Date().toISOString().slice(0, 16).replace(/[:T]/g, "-")}`)
    .replace(/[^\p{L}\p{N} _-]+/gu, "").trim().slice(0, 60) || "transcript";
  const url = URL.createObjectURL(new Blob([text], { type: "text/plain;charset=utf-8" }));
  const a = Object.assign(document.createElement("a"), { href: url, download: `${base}.txt` });
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function setState(s) { el.state.textContent = s; }
function showBanner(msg) { el.banner.textContent = msg; el.banner.hidden = false; }
function hideBanner() { el.banner.hidden = true; }

function clearAll() {
  if (phase !== "idle") return;
  committed = interim = sessionFinal = engineText = "";
  engineTags = new Set();
  durationSec = 0;
  lastSavedText = null;
  el.title.value = "";
  el.timer.textContent = "00:00";
  setState("Ready");
  render();
}

// ---------------------------------------------------------------- save
async function save(auto) {
  const text = readEditedText();
  if (!text || text === lastSavedText) return;
  el.save.disabled = true;
  try {
    const engine = el.engine.value === "deepgram" ? "deepgram" : "browser";
    const saved = await api("/api/transcriptions", {
      method: "POST",
      body: JSON.stringify({
        text,
        title: el.title.value.trim() || null,
        engine,
        duration_seconds: Math.round(durationSec * 100) / 100,
        languages: languagesForSave(text),
      }),
    });
    lastSavedText = text;
    toast(`${auto ? "Auto-saved" : "Saved"} “${escapeHtml(saved.title)}” · <a href="/dashboard">Open history</a>`);
  } catch (err) {
    showBanner(`Could not save: ${err.message}`);
  }
  updateMeta();
}
