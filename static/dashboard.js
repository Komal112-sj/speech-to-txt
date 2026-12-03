// History dashboard: list + search + filters + pagination, and Create / Read / Update / Delete.
const $ = id => document.getElementById(id);
const PAGE_SIZE = 10;
const state = { page: 1, total: 0, items: [], editing: null, deleting: null, selected: new Set() };

const ui = {
  list: $("list"), q: $("q"), fLang: $("fLang"), fEngine: $("fEngine"), sort: $("sort"),
  prev: $("prevBtn"), next: $("nextBtn"), pageInfo: $("pageInfo"), banner: $("banner"),
  editDialog: $("editDialog"), editForm: $("editForm"), editHeading: $("editHeading"), editMeta: $("editMeta"),
  editTitle: $("editTitle"), editText: $("editText"), deleteDialog: $("deleteDialog"), deleteText: $("deleteText"),
};

const dateFmt = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

// ---------------------------------------------------------------- data
async function loadStats() {
  try {
    const s = await api("/api/transcriptions/stats");
    $("sTotal").textContent = s.total.toLocaleString();
    $("sWords").textContent = s.total_words.toLocaleString();
    $("sDuration").textContent = formatDuration(s.total_duration_seconds);
    const codes = Object.keys(s.by_language);
    $("sLangs").innerHTML = codes.length
      ? codes.map(c => `<span class="badge lang">${escapeHtml(LANG_NAMES[c] || c)} · ${s.by_language[c]}</span>`).join("")
      : "–";
    // keep the language filter in sync with what is in the database
    const current = ui.fLang.value;
    ui.fLang.innerHTML = '<option value="">All languages</option>' +
      codes.map(c => `<option value="${escapeHtml(c)}">${escapeHtml(LANG_NAMES[c] || c)}</option>`).join("");
    if (codes.includes(current)) ui.fLang.value = current;
  } catch (err) { showBanner(`Could not load stats: ${err.message}`); }
}

async function loadList() {
  const params = new URLSearchParams({ page: state.page, page_size: PAGE_SIZE, sort: ui.sort.value });
  if (ui.q.value.trim()) params.set("q", ui.q.value.trim());
  if (ui.fLang.value) params.set("language", ui.fLang.value);
  if (ui.fEngine.value) params.set("engine", ui.fEngine.value);
  try {
    const data = await api(`/api/transcriptions?${params}`);
    // If we deleted the last item on a page, step back a page.
    if (!data.items.length && state.page > 1) { state.page--; return loadList(); }
    state.items = data.items;
    state.total = data.total;
    state.selected.clear();
    hideBanner();
    renderList();
  } catch (err) { showBanner(`Could not load transcriptions: ${err.message}`); }
}

function refresh() { loadStats(); loadList(); }

// ---------------------------------------------------------------- render
function renderList() {
  if (!state.items.length) {
    const filtered = ui.q.value || ui.fLang.value || ui.fEngine.value;
    ui.list.innerHTML = `<div class="card empty">${filtered
      ? "No transcriptions match these filters."
      : 'No transcriptions yet. <a href="/">Record your first one</a> or add one with “+ New”.'}</div>`;
  } else {
    ui.list.innerHTML = state.items.map(t => `
      <article class="card item${state.selected.has(t.id) ? " selected" : ""}" data-id="${t.id}">
        <h3><input type="checkbox" data-act="select" aria-label="Select ${escapeHtml(t.title)}" ${state.selected.has(t.id) ? "checked" : ""}>${escapeHtml(t.title)}</h3>
        <div class="row-actions">
          <button class="btn sm ghost" data-act="view">View / Edit</button>
          <button class="btn sm ghost" data-act="delete" style="color:var(--danger)">Delete</button>
        </div>
        <p class="snippet">${escapeHtml(t.text)}</p>
        <div class="meta">
          ${langBadges(t.languages)}
          <span class="badge engine-${escapeHtml(t.engine)}">${escapeHtml(t.engine)}</span>
          <span>${t.word_count} words</span>
          ${t.duration_seconds ? `<span>⏱ ${formatDuration(t.duration_seconds)}</span>` : ""}
          <span title="Created">${dateFmt.format(new Date(t.created_at))}</span>
          ${t.updated_at !== t.created_at && Math.abs(new Date(t.updated_at) - new Date(t.created_at)) > 1000 ? `<span>· edited ${dateFmt.format(new Date(t.updated_at))}</span>` : ""}
        </div>
      </article>`).join("");
  }
  updateSelectionUi();
  const pages = Math.max(1, Math.ceil(state.total / PAGE_SIZE));
  const from = state.total ? (state.page - 1) * PAGE_SIZE + 1 : 0;
  ui.pageInfo.textContent = `${from}–${Math.min(state.page * PAGE_SIZE, state.total)} of ${state.total}`;
  ui.prev.disabled = state.page <= 1;
  ui.next.disabled = state.page >= pages;
}

// ---------------------------------------------------------------- create / edit
function openEditor(item) {
  state.editing = item;
  ui.editHeading.textContent = item ? "View / edit transcription" : "New transcription";
  ui.editTitle.value = item ? item.title : "";
  ui.editText.value = item ? item.text : "";
  ui.editMeta.innerHTML = item
    ? `${langBadges(item.languages)} <span class="badge engine-${escapeHtml(item.engine)}">${escapeHtml(item.engine)}</span>
       <span>#${item.id}</span><span>${item.word_count} words</span><span>Created ${dateFmt.format(new Date(item.created_at))}</span>`
    : "<span>Type or paste text. Languages are detected automatically.</span>";
  $("copyBtn").hidden = $("downloadBtn").hidden = !item;
  ui.editDialog.showModal();
  ui.editText.focus();
}

ui.editForm.addEventListener("submit", async e => {
  e.preventDefault();
  const text = ui.editText.value.trim();
  if (!text) { ui.editText.focus(); return; }
  const body = JSON.stringify({ title: ui.editTitle.value.trim(), text });
  try {
    if (state.editing) {
      await api(`/api/transcriptions/${state.editing.id}`, { method: "PUT", body });
      toast("Transcription updated");
    } else {
      await api("/api/transcriptions", { method: "POST", body: JSON.stringify({ title: ui.editTitle.value.trim() || null, text, engine: "manual" }) });
      state.page = 1;
      toast("Transcription created");
    }
    ui.editDialog.close();
    refresh();
  } catch (err) { toast(`Save failed: ${escapeHtml(err.message)}`); }
});

$("editCancel").addEventListener("click", () => ui.editDialog.close());

$("copyBtn").addEventListener("click", async () => {
  try { await navigator.clipboard.writeText(ui.editText.value); toast("Copied to clipboard"); }
  catch (_) { ui.editText.select(); toast("Press Ctrl+C to copy"); }
});

$("downloadBtn").addEventListener("click", () => {
  const name = (ui.editTitle.value || "transcription").replace(/[^\p{L}\p{N} _-]+/gu, "").trim().slice(0, 60) || "transcription";
  const url = URL.createObjectURL(new Blob([ui.editText.value], { type: "text/plain;charset=utf-8" }));
  const a = Object.assign(document.createElement("a"), { href: url, download: `${name}.txt` });
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});

// ---------------------------------------------------------------- selection (bulk delete)
function updateSelectionUi() {
  const n = state.selected.size;
  $("selectedCount").textContent = n ? `${n} selected` : "";
  $("bulkDeleteBtn").hidden = !n;
  $("bulkDeleteBtn").textContent = `Delete selected (${n})`;
  const all = $("selectAll");
  all.disabled = !state.items.length;
  all.checked = n > 0 && n === state.items.length;
  all.indeterminate = n > 0 && n < state.items.length;
}

$("selectAll").addEventListener("change", e => {
  state.selected = new Set(e.target.checked ? state.items.map(t => t.id) : []);
  renderList();
});

$("bulkDeleteBtn").addEventListener("click", () => {
  const n = state.selected.size;
  if (!n) return;
  state.deleting = { bulk: [...state.selected] };
  ui.deleteText.textContent = `${n} transcription${n === 1 ? "" : "s"} will be permanently removed.`;
  ui.deleteDialog.returnValue = "";
  ui.deleteDialog.showModal();
});

// ---------------------------------------------------------------- delete
function openDelete(item) {
  state.deleting = item;
  ui.deleteText.textContent = `“${item.title}” will be permanently removed.`;
  ui.deleteDialog.returnValue = "";
  ui.deleteDialog.showModal();
}

ui.deleteDialog.addEventListener("close", async () => {
  if (ui.deleteDialog.returnValue !== "confirm" || !state.deleting) return;
  try {
    if (state.deleting.bulk) {
      const res = await api("/api/transcriptions/bulk-delete", { method: "POST", body: JSON.stringify({ ids: state.deleting.bulk }) });
      toast(`${res.deleted} transcription${res.deleted === 1 ? "" : "s"} deleted`);
    } else {
      await api(`/api/transcriptions/${state.deleting.id}`, { method: "DELETE" });
      toast("Transcription deleted");
    }
    refresh();
  } catch (err) { toast(`Delete failed: ${escapeHtml(err.message)}`); }
  state.deleting = null;
});

// ---------------------------------------------------------------- events
ui.list.addEventListener("change", e => {
  if (e.target.dataset.act !== "select") return;
  const id = Number(e.target.closest(".item").dataset.id);
  if (e.target.checked) state.selected.add(id); else state.selected.delete(id);
  e.target.closest(".item").classList.toggle("selected", e.target.checked);
  updateSelectionUi();
});

ui.list.addEventListener("click", async e => {
  const btn = e.target.closest("button[data-act]");
  if (!btn) return;
  const id = Number(btn.closest(".item").dataset.id);
  if (btn.dataset.act === "view") {
    try { openEditor(await api(`/api/transcriptions/${id}`)); }   // Read (single record)
    catch (err) { toast(`Could not open: ${escapeHtml(err.message)}`); }
  } else if (btn.dataset.act === "delete") {
    openDelete(state.items.find(t => t.id === id));
  }
});

let searchTimer;
ui.q.addEventListener("input", () => { clearTimeout(searchTimer); searchTimer = setTimeout(() => { state.page = 1; loadList(); }, 250); });
[ui.fLang, ui.fEngine, ui.sort].forEach(s => s.addEventListener("change", () => { state.page = 1; loadList(); }));
ui.prev.addEventListener("click", () => { state.page--; loadList(); });
ui.next.addEventListener("click", () => { state.page++; loadList(); });
$("newBtn").addEventListener("click", () => openEditor(null));

function showBanner(msg) { ui.banner.textContent = msg; ui.banner.hidden = false; }
function hideBanner() { ui.banner.hidden = true; }

refresh();
