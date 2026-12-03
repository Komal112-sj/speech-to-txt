// Helpers shared by the Live and History pages.
const LANG_NAMES = {
  en: "English", hi: "Hindi", bn: "Bengali", pa: "Punjabi", gu: "Gujarati", ta: "Tamil",
  te: "Telugu", kn: "Kannada", ml: "Malayalam", ur: "Urdu", mr: "Marathi",
};

// Mirrors app/language.py so the live view can tag languages before saving.
const SCRIPT_RANGES = [
  [0x0900, 0x097f, "hi"], [0x0980, 0x09ff, "bn"], [0x0a00, 0x0a7f, "pa"], [0x0a80, 0x0aff, "gu"],
  [0x0b80, 0x0bff, "ta"], [0x0c00, 0x0c7f, "te"], [0x0c80, 0x0cff, "kn"], [0x0d00, 0x0d7f, "ml"],
  [0x0600, 0x06ff, "ur"],
];

function detectLanguages(text) {
  const counts = {};
  for (const word of text.split(/\s+/)) {
    for (const ch of word) {
      let lang = null;
      if (/[a-z]/i.test(ch)) lang = "en";
      else {
        const cp = ch.codePointAt(0);
        for (const [s, e, code] of SCRIPT_RANGES) if (cp >= s && cp <= e) { lang = code; break; }
      }
      if (lang) { counts[lang] = (counts[lang] || 0) + 1; break; }
    }
  }
  return Object.entries(counts).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(([l]) => l);
}

function langBadges(codes) {
  return (codes || []).map(c => `<span class="badge lang" title="${escapeHtml(LANG_NAMES[c] || c)}">${escapeHtml(LANG_NAMES[c] || c)}</span>`).join(" ");
}

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function countWords(text) {
  const t = text.trim();
  return t ? t.split(/\s+/).length : 0;
}

function formatDuration(sec) {
  sec = Math.round(sec || 0);
  const m = Math.floor(sec / 60), s = sec % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

let toastTimer;
function toast(html, ms = 3200) {
  const el = document.getElementById("toast");
  el.innerHTML = html;
  el.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), ms);
}

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: options.body ? { "Content-Type": "application/json" } : {},
    ...options,
  });
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      if (body.detail) msg = Array.isArray(body.detail) ? body.detail.map(d => d.msg).join("; ") : body.detail;
    } catch (_) { /* not JSON */ }
    throw new Error(msg);
  }
  return res.status === 204 ? null : res.json();
}

// ---------------------------------------------------------------- theme toggle
(function setupThemeToggle() {
  const btn = document.getElementById("themeToggle");
  if (!btn) return;
  const sync = () => btn.setAttribute("aria-pressed", String(document.documentElement.dataset.theme === "dark"));
  btn.addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem("stt.theme", next); } catch (_) { /* storage unavailable */ }
    sync();
  });
  sync();
})();
