/* GapFinder app — vanilla JS single page. */
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const main = () => $("#main");
const state = { quiz: null, qi: 0, answers: {}, ai: null, steps: {}, thread: [], resFilter: "all" };

/* ---------- icons (Lucide-style strokes) ---------- */
const P = {
  upload: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m17 8-5-5-5 5"/><path d="M12 3v12"/>',
  map: '<circle cx="6" cy="6" r="2.5"/><circle cx="18" cy="6" r="2.5"/><circle cx="12" cy="18" r="2.5"/><path d="M8 7.5 10.8 16M16 7.5 13.2 16M8.5 6h7"/>',
  quiz: '<path d="M9 11l2 2 4-4"/><rect x="3" y="3" width="18" height="18" rx="3"/>',
  gap: '<path d="M3 3v18h18"/><path d="M7 15l3-4 3 2 5-6"/>',
  plan: '<rect x="3" y="4" width="18" height="17" rx="2.5"/><path d="M8 2v4M16 2v4M3 10h18M8 14h3M8 17h6"/>',
  chat: '<path d="M21 12a8 8 0 0 1-11.8 7L3 21l2-6A8 8 0 1 1 21 12Z"/>',
  trend: '<path d="m3 17 6-6 4 4 8-8"/><path d="M14 7h7v7"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 16v-4M12 8h.01"/>',
  file: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h4"/>',
  list: '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
  book: '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20V3H6.5A2.5 2.5 0 0 0 4 5.5z"/><path d="M4 19.5A2.5 2.5 0 0 0 6.5 22H20v-5"/>',
  paper: '<path d="M6 2h9l5 5v15H6z"/><path d="M14 2v6h6M9 13h2M9 17h2M13 13h3M13 17h3"/>',
  check: '<path d="m5 12 5 5 9-10"/>', x: '<path d="M18 6 6 18M6 6l12 12"/>', half: '<path d="M5 12h14"/>',
  trash: '<path d="M3 6h18M8 6V4h8v2M6 6l1 15h10l1-15"/>', arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>', left: '<path d="M19 12H5M11 6l-6 6 6 6"/>',
  chev: '<path d="m9 6 6 6-6 6"/>', clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>', send: '<path d="m22 2-7 20-4-9-9-4z"/><path d="M22 2 11 13"/>',
  link: '<path d="M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.7 1.7"/><path d="M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.7-1.7"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>', spark: '<path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5 18 18M6 18l2.5-2.5M15.5 8.5 18 6"/>',
  refresh: '<path d="M21 12a9 9 0 1 1-3-6.7L21 8"/><path d="M21 3v5h-5"/>', swap: '<path d="M7 4 3 8l4 4M3 8h14M17 20l4-4-4-4M21 16H7"/>',
};
const ico = (n, cls = "") => `<svg class="${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${P[n] || ""}</svg>`;

const STATUS = { weak: "Weak", medium: "Medium", strong: "Strong", untested: "Not tested", retest: "Re-test" };
const COLOR = { weak: "#f04438", medium: "#f79009", strong: "#17b26a", untested: "#98a2b3" };
const pill = (s) => `<span class="pill s-${s}">${STATUS[s] || s}</span>`;
const fmtMin = (m) => (m >= 60 ? `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ""}` : `${m} min`);
const pctColor = (p) => (p >= 80 ? "#17b26a" : p >= 50 ? "#f79009" : "#f04438");

/* ---------- api, toasts ---------- */
async function api(path, opts = {}) {
  const init = { method: opts.method || "GET", headers: {} };
  if (opts.form) init.body = opts.form;
  else if (opts.body !== undefined) { init.body = JSON.stringify(opts.body); init.headers["Content-Type"] = "application/json"; }
  const r = await fetch(path, init);
  const data = await r.json().catch(() => ({}));
  if (r.status === 401 && path !== "/api/login") { showLogin(); throw new Error(data.error || "Please log in"); }
  if (r.status === 413) throw new Error(`That file is too big to upload here (up to ${state.uploadMB || 4} MB per upload). Split the PDF or paste the text instead.`);
  if (!r.ok) throw new Error(data.error || `Request failed (${r.status})`);
  // quiz, grading and explain may call the model: show at once if it just ran out of credits
  if (init.method === "POST" && /^\/api\/(quiz|explain)/.test(path)) refreshAI();
  return data;
}
function toast(msg, err) {
  const t = document.createElement("div");
  t.className = "toast" + (err ? " err" : ""); t.textContent = msg;
  $("#toasts").append(t); setTimeout(() => t.remove(), 3800);
}
function busy(btn, on, text) {
  if (!btn) return;
  if (on) { btn.dataset.label = btn.innerHTML; btn.disabled = true; btn.innerHTML = `<span class="spinner"></span>${text ? " " + esc(text) : ""}`; }
  else { btn.disabled = false; btn.innerHTML = btn.dataset.label; }
}

/* ---------- auth ---------- */
function showLogin() { $("#app").classList.add("hidden"); $("#login").classList.remove("hidden"); }
function authMode(m) {
  const reg = m === "register";
  $("#loginForm").classList.toggle("hidden", reg); $("#registerForm").classList.toggle("hidden", !reg);
  $("#authTitle").textContent = reg ? "Create your GapFinder account" : "Log in to find your weak topics";
  $("#authSub").textContent = reg ? "Start with the sample computer science material, or upload your own after signing up." : "Your material, quizzes and revision plan are saved to your account.";
  $("#loginError").textContent = "";
}
$$("[data-auth]").forEach((b) => (b.onclick = () => authMode(b.dataset.auth)));
$("#loginForm").onsubmit = async (e) => {
  e.preventDefault();
  const btn = e.submitter; busy(btn, true, "Logging in");
  try { await api("/api/login", { method: "POST", body: Object.fromEntries(new FormData(e.target)) }); boot(); }
  catch (err) { $("#loginError").textContent = err.message; }
  finally { busy(btn, false); }
};
$("#registerForm").onsubmit = async (e) => {
  e.preventDefault();
  const f = Object.fromEntries(new FormData(e.target)); f.load_sample = !!f.load_sample;
  const btn = e.submitter; busy(btn, true, "Creating account");
  try { await api("/api/register", { method: "POST", body: f }); boot(); }
  catch (err) { $("#loginError").textContent = err.message; }
  finally { busy(btn, false); }
};
$("#logout").onclick = async () => { await api("/api/logout", { method: "POST" }); state.quiz = null; state.thread = []; showLogin(); };
$("#menuBtn").onclick = () => $("#app").classList.toggle("menu-open");

async function boot() {
  try {
    const me = await api("/api/me");
    const name = me.user.name || me.user.email;
    $("#avatar").textContent = name.trim().split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase();
    $("#who").innerHTML = `<b>${esc(name)}</b><span>${esc(me.user.email)}</span>`;
    renderAI(me.ai);
    state.uploadMB = me.upload_mb;
    if (me.temporary_storage && !state.warnedTemp) {
      state.warnedTemp = true;
      toast("Online demo: your uploads and quiz history are temporary and may reset.");
    }
    $("#login").classList.add("hidden"); $("#app").classList.remove("hidden");
    await refreshSteps();
    go("materials"); // every visit starts at step 1, Materials
  } catch { showLogin(); }
}

/* ---------- AI status chip ---------- */
const PROVIDER_NAME = { claude: "Claude", huggingface: "Hugging Face", groq: "Groq" };
const FIX_HINT = {
  "no API key": "Add a free GROQ_API_KEY (console.groq.com/keys) to the .env file and restart to turn the AI on",
  "out of Hugging Face credits": "Add credits or PRO on huggingface.co, or put a free GROQ_API_KEY in .env and restart. GapFinder retries every 10 minutes.",
  "out of Claude API credits": "Add credits in the Claude Console. GapFinder retries every 10 minutes, no restart needed.",
  "Groq free limit reached, retrying shortly": "The free Groq limit for this minute or day is used up. GapFinder tries again in a minute.",
  "Groq key rejected": "Create a new key at console.groq.com/keys, put it in .env as GROQ_API_KEY and restart",
  "Hugging Face key rejected": "Create a new token with the Inference preset, put it in .env and restart",
  "Claude API key rejected": "Check ANTHROPIC_API_KEY in .env and restart",
};
function renderAI(ai) {
  if (!ai) return;
  const was = state.ai?.mode;
  state.ai = ai;
  const prov = PROVIDER_NAME[ai.mode];
  const chip = $("#aiChip");
  chip.className = "ai-chip" + (prov ? " on" : ai.reason && ai.reason !== "no API key" ? " warn" : "");
  chip.title = prov ? "AI connected" : FIX_HINT[ai.reason] || (ai.error ? `Last AI error: ${ai.error}` : "Questions are built from your material without an AI model");
  chip.innerHTML = `<span class="dot"></span><div><b>${prov ? `AI: ${prov}` : "AI: offline mode"}</b><span class="muted">${
    prov ? esc(ai.model) : ai.reason && ai.reason !== "no API key" ? esc(cap(ai.reason)) : "Questions built from your textbook's sentences"}</span></div>`;
  if (was && was !== ai.mode) toast(prov ? `AI is back on (${prov})` : `AI switched to offline mode: ${ai.reason || "unavailable"}`, !prov);
}
const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);
async function refreshAI() {
  if ($("#app").classList.contains("hidden")) return;
  try { renderAI(await api("/api/ai-status")); } catch { /* ignore */ }
}
setInterval(refreshAI, 60000);

/* ---------- nav and router ---------- */
const NAV = [
  ["materials", "Materials", "upload", 1], ["topics", "Topic map", "map", 2], ["quiz", "Diagnostic quiz", "quiz", 3],
  ["gaps", "Gap report", "gap", 4], ["plan", "Revision plan", "plan", 5],
  null, ["explain", "Explain a topic", "chat"], ["progress", "Progress", "trend"], ["how", "How the AI works", "info"],
];
function renderNav(active) {
  let html = `<div class="nav-group__label">Diagnosis</div>`;
  for (const n of NAV) {
    if (!n) { html += `<div class="nav-group__label" style="margin-top:12px">Study</div>`; continue; }
    const [id, label, icon, step] = n;
    const done = state.steps[id];
    const locked = !unlocked(id);
    html += locked
      ? `<a class="nav-item locked" aria-disabled="true" title="${esc(LOCK_HINT[id])}">${ico(icon)}${label}${step ? `<span class="step">${step}</span>` : ""}</a>`
      : `<a class="nav-item${id === active ? " active" : ""}" data-view="${id}" href="#${id}">${ico(icon)}${label}${step ? `<span class="step${done ? " done" : ""}">${done ? ico("check") : step}</span>` : ""}</a>`;
  }
  $("#nav").innerHTML = html;
}
/* Each step opens only after the one before it is done. */
const LOCK_HINT = {
  topics: "Upload a syllabus first",
  quiz: "Upload a syllabus and your notes or textbook first",
  gaps: "Take the diagnostic quiz first",
  plan: "Take the diagnostic quiz first",
  explain: "Upload your notes or textbook first",
  progress: "Take the diagnostic quiz first",
};
function unlocked(view) {
  const s = state.steps || {};
  return ({
    topics: s.topics, quiz: s.materials, gaps: s.quiz, plan: s.quiz, progress: s.quiz, explain: s.hasStudy,
  })[view] ?? true;
}
function firstOpenStep() {
  return ["materials", "topics", "quiz"].find((v) => !state.steps[v]) || "gaps";
}
async function refreshSteps() {
  try {
    const [{ documents }, { quizzes }] = await Promise.all([api("/api/documents"), api("/api/quizzes")]);
    const has = (t) => documents.some((d) => d.doc_type === t);
    const done = quizzes.some((q) => q.submitted);
    const hasStudy = has("notes") || has("textbook");
    state.steps = { materials: has("syllabus") && hasStudy, topics: has("syllabus"), quiz: done, gaps: done, plan: done, hasStudy };
  } catch { /* ignore */ }
}
const views = {};
function go(view) {
  if (!views[view]) view = "materials";
  if (!unlocked(view)) { toast(LOCK_HINT[view]); view = firstOpenStep(); }
  if (location.hash.slice(1) !== view) history.replaceState(null, "", "#" + view);
  renderNav(view);
  $("#app").classList.remove("menu-open");
  main().innerHTML = `<div class="view"><div class="skel" style="height:44px;width:40%;margin-bottom:16px"></div><div class="skel" style="height:18px;width:60%;margin-bottom:32px"></div><div class="grid g3"><div class="skel" style="height:160px"></div><div class="skel" style="height:160px"></div><div class="skel" style="height:160px"></div></div></div>`;
  window.scrollTo({ top: 0 });
  views[view]().catch((e) => (main().innerHTML = `<div class="view"><div class="card empty"><div class="ico">${ico("info")}</div><h2>Something went wrong</h2><p>${esc(e.message)}</p></div></div>`));
}
window.addEventListener("hashchange", () => { const v = location.hash.slice(1); if (v && !$("#app").classList.contains("hidden")) go(v); });
document.addEventListener("click", (e) => {
  const a = e.target.closest("[data-go]");
  if (a) { e.preventDefault(); go(a.dataset.go); }
});
const head = (eyebrow, title, sub, actions = "") => `<div class="page-head"><div><div class="eyebrow">${eyebrow}</div><h1>${title}</h1>${sub ? `<p>${sub}</p>` : ""}</div>${actions ? `<div class="row">${actions}</div>` : ""}</div>`;
const nextBtn = (view, label) => `<button class="btn primary" data-go="${view}">${label} ${ico("arrow", "arrow")}</button>`;
const empty = (icon, title, text, action = "") => `<div class="card empty"><div class="ico">${ico(icon)}</div><h2>${title}</h2><p>${text}</p>${action}</div>`;

/* ---------- 1. materials ---------- */
const TYPES = { syllabus: ["Syllabus", "list"], textbook: ["Textbook chapter", "book"], notes: ["Notes", "file"], past_paper: ["Past paper", "paper"] };
views.materials = async () => {
  const { documents } = await api("/api/documents");
  const has = (t) => documents.some((d) => d.doc_type === t);
  const chk = (ok, text) => `<div class="it${ok ? " done" : ""}"><span class="c">${ok ? ico("check") : ""}</span>${text}</div>`;
  main().innerHTML = `<div class="view">
    ${head("Step 1 of 5", "Your study material", "Everything GapFinder asks or explains comes from these files, and nothing else.", documents.length ? nextBtn("topics", "See the topic map") : "")}
    <div class="grid upload-split">
      <form id="up" class="card stack" style="gap:18px">
        <div class="row"><h2>Add material</h2></div>
        <div class="seg" role="radiogroup" aria-label="Document type">${Object.entries(TYPES).map(([k, [l]], i) => `<button type="button" role="radio" aria-checked="${i === 0}" class="${i === 0 ? "on" : ""}" data-type="${k}">${l}</button>`).join("")}</div>
        <input type="hidden" name="doc_type" value="syllabus">
        <label class="drop" id="drop">
          <span class="ico">${ico("upload")}</span>
          <b style="font-weight:500">Drop PDFs or text files here</b>
          <span class="muted small">or click to choose · PDF, .txt, .md · up to ${state.uploadMB || 25} MB</span>
          <input type="file" name="files" multiple accept=".pdf,.txt,.md" hidden>
          <div class="files" id="fileList"></div>
        </label>
        <details><summary class="small" style="cursor:pointer;color:var(--accent)">Or paste text instead</summary>
          <div class="stack" style="margin-top:12px"><input name="title" placeholder="Title, for example Chapter 3 notes"><textarea name="text" placeholder="Paste a syllabus, notes or a past paper"></textarea></div></details>
        <p class="xs muted" id="typeHint"></p>
        <div class="row"><span class="spacer"></span><button class="btn primary">${ico("upload")} Upload and index</button></div>
        <p id="upErr" class="error"></p>
      </form>
      <div class="stack">
        <div class="card"><h3 style="margin-bottom:14px">Checklist</h3><div class="checklist">
          ${chk(has("syllabus") || state.steps.topics, "A syllabus, or topics built from your notes")}
          ${chk(has("textbook") || has("notes"), "Textbook chapters or notes, for the questions")}
          ${chk(has("past_paper"), "Past papers, to weight topics by exam frequency")}
        </div></div>
      </div>
    </div>
    <div class="section-title"><h2>Uploaded <span class="faint">${documents.length}</span></h2></div>
    <div class="card" style="padding:4px 8px">${documents.map((d) => `
      <div class="doc"><span class="ico t-${d.doc_type}">${ico(TYPES[d.doc_type][1])}</span>
        <div style="min-width:0"><b>${esc(d.title)}</b><span class="small muted">${TYPES[d.doc_type][0]} · ${d.doc_type === "past_paper" ? `${d.questions} questions` : `${d.chunks} passages indexed`}</span></div>
        <button class="icon-btn" data-del="${d.id}" title="Remove" aria-label="Remove ${esc(d.title)}">${ico("trash")}</button></div>`).join("") ||
      `<div class="empty"><div class="ico">${ico("file")}</div><p>Nothing yet. Start with a syllabus, then add notes and past papers.</p></div>`}
    </div></div>`;

  const form = $("#up"), input = form.querySelector('input[type="file"]'), drop = $("#drop");
  const HINT = { syllabus: "Lines like “- Stacks: push, pop, LIFO” under “Unit 1: …” become topics with keywords.", textbook: "Headings become the sections that every citation points to.", notes: "Headings become the sections that every citation points to.", past_paper: "Questions are split on Q1. or 1. numbering and mapped to topics." };
  const setType = (t) => { form.doc_type.value = t; $$(".seg button", form).forEach((b) => { b.classList.toggle("on", b.dataset.type === t); b.setAttribute("aria-checked", b.dataset.type === t); }); $("#typeHint").textContent = HINT[t]; };
  $$(".seg button", form).forEach((b) => (b.onclick = () => setType(b.dataset.type)));
  setType(has("syllabus") ? (has("textbook") || has("notes") ? "past_paper" : "textbook") : "syllabus");
  const showFiles = () => ($("#fileList").innerHTML = [...input.files].map((f) => `<span class="tag">${esc(f.name)}</span>`).join(""));
  input.onchange = showFiles;
  ["dragenter", "dragover"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
  drop.addEventListener("drop", (e) => { input.files = e.dataTransfer.files; showFiles(); });
  form.onsubmit = async (e) => {
    e.preventDefault();
    const btn = e.submitter; busy(btn, true, "Indexing");
    try { await api("/api/upload", { method: "POST", form: new FormData(form) }); toast("Uploaded and indexed"); await refreshSteps(); go("materials"); }
    catch (err) { $("#upErr").textContent = err.message; busy(btn, false); }
  };
  $$("[data-del]").forEach((b) => (b.onclick = async () => {
    if (!confirm("Remove this document? Its passages and questions are deleted.")) return;
    await api(`/api/documents/${b.dataset.del}`, { method: "DELETE" }); toast("Removed"); await refreshSteps(); go("materials");
  }));
};

/* ---------- 2. topic map ---------- */
function fromNotesCard(docs, hasTopics) {
  const notes = docs.filter((d) => d.doc_type === "notes" || d.doc_type === "textbook");
  if (!notes.length) return "";
  return `<div class="card tight" style="margin-bottom:24px;display:grid;gap:14px">
    <div class="row"><span class="ico" style="width:40px;height:40px;border-radius:11px;display:grid;place-items:center;background:var(--accent-softer);color:var(--accent)">${ico("spark")}</span>
      <div style="flex:1;min-width:240px"><h3>No syllabus for your notes?</h3><p class="small muted">Build the topic map from your notes' own section headings. ${hasTopics ? "This replaces the current topics." : ""}</p></div></div>
    <div class="row"><select id="fnDoc" style="flex:1;min-width:220px">${notes.map((d) => `<option value="${d.id}">${esc(d.title)}</option>`).join("")}</select>
      <button class="btn primary" id="fnBtn">${ico("map")} Build topics from these notes</button></div>
    <p id="fnErr" class="error" style="min-height:0"></p></div>`;
}
function wireFromNotes(hasTopics) {
  const b = $("#fnBtn"); if (!b) return;
  b.onclick = async () => {
    if (hasTopics && !confirm("Replace the current topic map with topics from these notes? Quiz history for removed topics stops counting.")) return;
    busy(b, true, "Reading headings");
    try { const r = await api("/api/topic-map/from-notes", { method: "POST", body: { doc_ids: [+$("#fnDoc").value] } }); toast(`${r.topics} topics built from your notes`); await refreshSteps(); go("topics"); }
    catch (err) { $("#fnErr").textContent = err.message; busy(b, false); }
  };
}
views.topics = async () => {
  const [tm, { documents }] = await Promise.all([api("/api/topic-map"), api("/api/documents")]);
  if (!tm.units.length) { main().innerHTML = `<div class="view">${head("Step 2 of 5", "Topic map")}${fromNotesCard(documents, false)}${empty("map", "No syllabus yet", "Upload a syllabus and GapFinder turns it into topics, then links each one to your textbook and past papers.", nextBtn("materials", "Upload a syllabus"))}</div>`; wireFromNotes(false); return; }
  const all = tm.units.flatMap((u) => u.topics);
  const maxF = Math.max(1, ...all.map((t) => t.exam_freq));
  const totalQ = all.reduce((s, t) => s + t.exam_freq, 0);
  main().innerHTML = `<div class="view">
    ${head("Step 2 of 5", "Topic map", `${all.length} topics from your syllabus. Each is linked by retrieval to the textbook sections that cover it and the ${totalQ} past-paper questions that test it.`, nextBtn("quiz", "Take the diagnostic quiz"))}
    ${fromNotesCard(documents, true)}
    ${tm.units.map((u, ui) => `<div class="unit">
      <div class="unit__head"><span class="unit__num">${ui + 1}</span><h2>${esc(u.unit.replace(/^unit\s*\d*\s*[:.-]\s*/i, ""))}</h2><span class="faint small">${u.topics.length} topics</span></div>
      <div class="grid g3">${u.topics.map((t) => `
        <article class="card topic lift">
          <div class="topic__head"><h3>${esc(t.name)}</h3>
            <div class="freq"><span class="dots" title="${t.exam_freq} past-paper questions">${Array.from({ length: Math.min(maxF, 6) }, (_, i) => `<i class="${i < Math.round((t.exam_freq / maxF) * Math.min(maxF, 6)) ? "on" : ""}"></i>`).join("")}</span>${t.exam_freq} exam Q${t.exam_freq === 1 ? "" : "s"}</div></div>
          ${t.keywords.length ? `<div class="kw">${t.keywords.slice(0, 5).map((k) => `<span class="tag">${esc(k)}</span>`).join("")}</div>` : ""}
          <div class="stack" style="gap:6px">${t.sources.slice(0, 2).map((s) => `<span class="cite" title="Retrieval score ${s.score}">${ico("book")}${esc(s.cite.split(" › ").slice(-1)[0])}</span>`).join("") || `<span class="small" style="color:var(--weak)">No matching material found</span>`}</div>
          ${t.past_questions.length ? `<details class="pq"><summary>${ico("chev")}Past-paper questions</summary><ol>${t.past_questions.map((q) => `<li>${esc(q.text)}</li>`).join("")}</ol></details>` : ""}
        </article>`).join("")}</div></div>`).join("")}
    ${tm.unmapped_past_questions.length ? `<div class="section-title"><h2>Unmapped past-paper questions</h2></div><div class="card"><ol class="small">${tm.unmapped_past_questions.map((q) => `<li>${esc(q.text)}</li>`).join("")}</ol></div>` : ""}
  </div>`;
  wireFromNotes(true);
};

/* ---------- 3. quiz ---------- */
views.quiz = async () => {
  if (state.quiz) return renderQuestion();
  const [{ quizzes }, gr, tm] = await Promise.all([api("/api/quizzes"), api("/api/gap-report"), api("/api/topic-map")]);
  const done = quizzes.filter((q) => q.submitted);
  const ai = state.ai?.mode !== "offline";
  // preview: the student's own highest-priority topics and the section each one is read from
  const section = {};
  for (const u of tm.units) for (const t of u.topics) section[t.id] = t.sources[0]?.cite.split(" › ").slice(-1)[0].replace(/\s*\(p\.\d+\)$/, "") || "";
  const preview = gr.topics.slice(0, 3).map((t) => {
    const sec = section[t.topic_id] || "";
    const num = (sec.match(/^\d+(\.\d+)*/) || [""])[0];
    return `<div class="mini-q"><span>${esc(t.topic)}</span>${sec ? `<span class="cite" style="padding:3px 7px" title="${esc(sec)}">${esc(num || sec.slice(0, 14))}</span>` : ""}</div>`;
  }).join("");
  main().innerHTML = `<div class="view">
    ${head("Step 3 of 5", "Diagnostic quiz", done.length ? "This quiz focuses on your weak and untested topics, with one spot-check on a strong topic." : "The first quiz covers every topic once, plus extra questions on the most-examined topics.")}
    <div class="card start-card">
      <div class="stack" style="gap:16px">
        <h2 style="font-size:28px">${done.length ? `Quiz ${done.length + 1}: adaptive` : "Your first diagnostic"}</h2>
        <p class="muted">Every question comes from a passage of your own textbook and shows its section. Answer honestly: guessing hides the gaps you're here to find.</p>
        <div class="row small muted">${ico("clock")} About 10 minutes &nbsp;·&nbsp; Keys <span class="kbd">A</span>–<span class="kbd">D</span> to answer, <span class="kbd">Enter</span> for next</div>
        <div class="row"><button id="gen" class="btn primary lg">${done.length ? "Start adaptive quiz" : "Start diagnostic quiz"} ${ico("arrow", "arrow")}</button></div>
        <p class="xs muted">${ai ? "The AI model writes questions from retrieved passages; this takes 20 to 60 seconds." : "Offline mode: questions are cut from your textbook's sentences."}</p>
        <p id="qErr" class="error"></p>
      </div>
      <div class="art" aria-hidden="true">${preview}</div>
    </div>
    ${done.length ? `<div class="section-title"><h2>Past attempts</h2></div>
      <div class="card" style="padding:4px 8px">${done.map((q, i) => `
        <div class="doc"><span class="ico" style="background:var(--panel-2);font:500 14px var(--font-mono);color:var(--ink-strong)">#${done.length - i}</span>
          <div><b>${q.score}% <span class="faint" style="font-weight:400">· ${esc(q.mode)}</span></b><span class="small muted">${esc(q.created)} UTC</span></div>
          <button class="btn sm" data-res="${q.id}">Review answers</button></div>`).join("")}</div>` : ""}
  </div>`;
  $("#gen").onclick = async (e) => {
    busy(e.currentTarget, true, ai ? "Retrieving passages and writing questions" : "Building questions");
    try { state.quiz = await api("/api/quiz", { method: "POST", body: {} }); state.qi = 0; state.answers = {}; renderQuestion(); }
    catch (err) { $("#qErr").textContent = err.message; busy(e.currentTarget, false); }
  };
  $$("[data-res]").forEach((b) => (b.onclick = async () => renderResults(await api(`/api/quiz/${b.dataset.res}/results`))));
};

function renderQuestion() {
  const q = state.quiz, i = state.qi, x = q.questions[i], n = q.questions.length;
  const ans = state.answers[x.id];
  const answered = Object.values(state.answers).filter((v) => String(v).trim()).length;
  main().innerHTML = `<div class="view" style="max-width:820px">
    <div class="quiz-top"><button class="icon-btn" id="quit" title="Leave quiz" aria-label="Leave quiz">${ico("x")}</button>
      <div class="qprog">${q.questions.map((qq, k) => `<button title="Question ${k + 1}" class="${k === i ? "cur" : state.answers[qq.id] ? "ans" : ""}" data-k="${k}"></button>`).join("")}</div>
      <span class="small muted mono">${i + 1}/${n}</span></div>
    <div class="card qcard">
      <div class="meta"><span class="tag">${esc(x.topic)}</span><span class="cite">${ico("book")}${esc(x.citation.split(" › ").slice(-1)[0])}</span>${x.type === "short" ? `<span class="tag">Short answer</span>` : ""}</div>
      <h2>${esc(x.question).replace(/_{3,}/, '<span style="display:inline-block;min-width:72px;border-bottom:2px solid var(--accent)">&nbsp;</span>')}</h2>
      ${x.type === "mcq" ? `<div class="opts" role="radiogroup">${x.options.map((o, k) => `<button class="opt${ans === o ? " sel" : ""}" role="radio" aria-checked="${ans === o}" data-o="${esc(o)}"><span class="key">${"ABCD"[k]}</span>${esc(o)}</button>`).join("")}</div>`
        : `<textarea id="short" placeholder="Answer in one or two sentences">${esc(ans || "")}</textarea>`}
      <div class="qnav">
        <button class="btn" id="prev" ${i === 0 ? "disabled" : ""}>${ico("left")} Back</button><span class="spacer"></span>
        <span class="xs muted">${answered} of ${n} answered</span>
        ${i < n - 1 ? `<button class="btn primary" id="next">Next ${ico("arrow", "arrow")}</button>` : `<button class="btn primary" id="submit">Submit answers ${ico("check")}</button>`}
      </div>
    </div>
    <p id="sErr" class="error" style="margin-top:12px"></p></div>`;
  const move = (k) => { if (k >= 0 && k < n) { state.qi = k; renderQuestion(); } };
  $$(".opt").forEach((b) => (b.onclick = () => { state.answers[x.id] = b.dataset.o; renderQuestion(); }));
  const sh = $("#short"); if (sh) { sh.oninput = () => (state.answers[x.id] = sh.value); sh.focus(); }
  $$(".qprog button").forEach((b) => (b.onclick = () => move(+b.dataset.k)));
  $("#prev").onclick = () => move(i - 1);
  if ($("#next")) $("#next").onclick = () => move(i + 1);
  if ($("#submit")) $("#submit").onclick = submitQuiz;
  $("#quit").onclick = () => { if (confirm("Leave this quiz? Your answers so far are kept until you log out.")) go("gaps"); };
}
document.addEventListener("keydown", (e) => {
  if (!state.quiz || !$(".qcard") || e.target.tagName === "TEXTAREA" || e.target.tagName === "INPUT") return;
  const k = "abcd".indexOf(e.key.toLowerCase());
  if (k >= 0) { const b = $$(".opt")[k]; if (b) b.click(); }
  else if (e.key === "Enter" || e.key === "ArrowRight") { ($("#next") || $("#submit"))?.click(); }
  else if (e.key === "ArrowLeft") $("#prev")?.click();
});
async function submitQuiz(e) {
  const q = state.quiz;
  const missing = q.questions.filter((x) => !String(state.answers[x.id] || "").trim()).length;
  if (missing && !confirm(`${missing} question${missing > 1 ? "s are" : " is"} unanswered and will count as wrong. Submit anyway?`)) return;
  busy(e.currentTarget, true, "Checking answers");
  try {
    const res = await api(`/api/quiz/${q.quiz_id}/submit`, { method: "POST", body: { answers: state.answers } });
    state.quiz = null; state.answers = {}; await refreshSteps(); renderNav("quiz");
    toast("Gap report and revision plan updated"); renderResults(res);
  } catch (err) { $("#sErr").textContent = err.message; busy(e.currentTarget, false); }
}

function renderResults(res) {
  const by = {};
  res.results.forEach((r) => { (by[r.topic] ||= { c: 0, t: 0 }); by[r.topic].c += r.score; by[r.topic].t += 1; });
  const wrong = res.results.filter((r) => r.score < 1).length;
  const filt = state.resFilter;
  const list = res.results.map((r, i) => ({ ...r, i })).filter((r) => filt === "all" || (filt === "wrong" ? r.score < 1 : r.score >= 1));
  main().innerHTML = `<div class="view">
    ${head("Quiz results", `You scored ${res.score}%`, `${res.results.length - wrong} of ${res.results.length} right. Each answer below is explained from the textbook passage the question came from.`, `<button class="btn" data-go="plan">Updated plan</button>${nextBtn("gaps", "See the gap report")}`)}
    <div class="card res-head">
      <div class="ring" style="--v:${res.score};--c:${pctColor(res.score)}"><div><b>${res.score}%</b><small>overall</small></div></div>
      <div><h3>By topic</h3><div class="topic-chips">${Object.entries(by).map(([t, v]) => { const p = Math.round((100 * v.c) / v.t); return `<span class="tchip"><i style="width:8px;height:8px;border-radius:50%;background:${pctColor(p)}"></i>${esc(t)} <b>${+v.c.toFixed(1)}/${v.t}</b></span>`; }).join("")}</div></div>
    </div>
    <div class="section-title"><h2>Answers</h2><div class="seg" id="rf">${[["all", "All"], ["wrong", `Wrong ${wrong}`], ["right", `Right ${res.results.length - wrong}`]].map(([k, l]) => `<button class="${filt === k ? "on" : ""}" data-f="${k}">${l}</button>`).join("")}</div></div>
    <div class="stack">${list.map((r) => `
      <article class="card result ${r.score >= 1 ? "ok" : r.score > 0 ? "half" : "bad"}">
        <span class="mark-i">${ico(r.score >= 1 ? "check" : r.score > 0 ? "half" : "x")}</span>
        <div>
          <div class="row xs muted" style="margin-bottom:6px">Question ${r.i + 1} · ${esc(r.topic)}</div>
          <h3>${esc(r.question)}</h3>
          <div class="answers">${r.score >= 1 ? `<span class="ok">${esc(r.given)}</span>` : `<span>Your answer: <span class="bad">${esc(r.given || "blank")}</span></span><span>Correct: <span class="ok">${esc(r.answer)}</span></span>`}</div>
          <div class="why">${esc(r.explanation).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>")}</div>
          <span class="cite">${ico("book")}${esc(r.citation)}</span>
        </div>
      </article>`).join("") || `<div class="card empty"><p>No answers in this filter.</p></div>`}</div></div>`;
  $$("#rf button").forEach((b) => (b.onclick = () => { state.resFilter = b.dataset.f; renderResults(res); }));
}

/* ---------- 4. gap report ---------- */
views.gaps = async () => {
  const g = await api("/api/gap-report");
  const s = g.summary, total = g.topics.length;
  if (!total) { main().innerHTML = `<div class="view">${head("Step 4 of 5", "Gap report")}${empty("gap", "No topics yet", "Upload a syllabus first.", nextBtn("materials", "Upload material"))}</div>`; return; }
  const untestedAll = (s.untested || 0) === total;
  const order = ["weak", "medium", "strong", "untested"];
  main().innerHTML = `<div class="view">
    ${head("Step 4 of 5", "Gap report", "Topics ranked by priority: how weak you are (65%) and how often the topic appears in past papers (35%). Your latest attempt counts most.", untestedAll ? nextBtn("quiz", "Take the diagnostic quiz") : nextBtn("plan", "Open the revision plan"))}
    <div class="grid g4">${order.map((k) => `<div class="card stat ${k}"><span class="label">${STATUS[k]}</span><div class="v">${s[k] || 0}<small> / ${total}</small></div></div>`).join("")}</div>
    <div class="card tight" style="margin-top:16px">
      <div class="stackbar">${order.filter((k) => s[k]).map((k) => `<i style="flex:${s[k]};background:${COLOR[k]}" title="${STATUS[k]}: ${s[k]}"></i>`).join("")}</div>
      <div class="legend">${order.map((k) => `<span style="--c:${COLOR[k]}">${STATUS[k]} ${s[k] || 0}</span>`).join("")}</div>
    </div>
    ${untestedAll ? `<div class="callout" style="margin-top:16px"><b style="font-weight:500">No quiz yet.</b> <span class="muted">Take the diagnostic quiz and every topic gets a status and a reason.</span></div>` : ""}
    <div class="section-title"><h2>Topics by priority</h2><span class="small muted">Highest priority first</span></div>
    <div class="stack">${g.topics.map((t, i) => `
      <article class="card gap ${t.status}">
        <span class="rank">${String(i + 1).padStart(2, "0")}</span>
        <div><div class="title"><h3>${esc(t.topic)}</h3>${pill(t.status)}</div><p class="reason">${esc(t.reason)}</p>
          ${t.missed_concepts.length ? `<div class="kw" style="margin-top:10px">${t.missed_concepts.map((c) => `<span class="tag">${esc(c)}</span>`).join("")}</div>` : ""}</div>
        <div class="gap__side">
          <div class="row"><span>Mastery</span><b class="mono" style="color:var(--ink)">${t.mastery == null ? "–" : t.mastery + "%"}</b></div>
          <div class="meter" style="--v:${t.mastery ?? 0}%;--c:${COLOR[t.status]}"><i></i></div>
          <div class="row"><span>${t.exam_freq} exam Qs</span><span>priority <b class="mono" style="color:var(--ink)">${t.priority.toFixed(2)}</b></span></div>
        </div>
      </article>`).join("")}</div></div>`;
};

/* ---------- 5. plan ---------- */
views.plan = async () => { const { plan, settings } = await api("/api/plan"); renderPlan(plan, settings); };
function renderPlan(plan, settings) {
  const total = plan.ranking.reduce((s, r) => s + r.minutes, 0);
  main().innerHTML = `<div class="view">
    ${head("Step 5 of 5", "Revision plan", "Weakest and most-examined topics first, fitted to your time. It rebuilds after every quiz.", `<button class="btn" data-go="explain">${ico("chat")} Ask about a topic</button>`)}
    <form id="pf" class="card plan-ctl">
      <label class="field"><span>Days until the exam</span><input name="days" type="number" min="1" max="60" value="${settings.days}"></label>
      <label class="field"><span>Hours per day</span><input name="hours" type="number" min="0.25" max="12" step="0.25" value="${settings.hours}"></label>
      <button class="btn primary">${ico("refresh")} Rebuild plan</button>
      <span class="spacer"></span>
      <div class="small muted" style="text-align:right">${fmtMin(total)} planned<br><span class="xs">Updated ${esc(plan.created || "now")} UTC</span></div>
    </form>
    ${plan.changes?.length ? `<div class="callout" style="margin-top:16px"><h3 style="margin-bottom:12px">What changed since your last plan</h3><div class="changes">${plan.changes.map((c) => `<div class="change">${ico("swap")}<span>${esc(c)}</span></div>`).join("")}</div></div>` : ""}
    <div class="plan-grid" style="margin-top:24px">
      <div class="card" style="position:sticky;top:24px"><h3 style="margin-bottom:8px">Priority order</h3>
        <div class="rank-list">${plan.ranking.map((r, i) => `<div class="rank-item"><span class="n">${i + 1}</span><span style="display:flex;gap:8px;align-items:center;min-width:0"><i style="width:8px;height:8px;border-radius:50%;flex:none;background:${COLOR[r.status]}"></i><span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(r.topic)}</span></span><span class="mins">${r.minutes ? fmtMin(r.minutes) : "skip"}</span></div>`).join("")}</div></div>
      <div>${plan.schedule.map((d) => `
        <div class="day"><div class="day__badge"><div><span>Day</span><b>${d.day}</b></div></div>
          <div class="day__blocks">${d.blocks.map((b) => `
            <div class="block ${b.status}">
              <div class="block__head"><b>${esc(b.topic)}</b>${pill(b.status)}<span class="block__time">${ico("clock")}${fmtMin(b.minutes)}</span></div>
              <p class="why-line">${esc(b.reason)}</p>
              <ul>${b.tasks.map((t) => `<li>${esc(t)}</li>`).join("")}</ul>
            </div>`).join("") || `<div class="block"><span class="muted">Free day: buffer or rest</span></div>`}</div>
        </div>`).join("")}</div>
    </div></div>`;
  $("#pf").onsubmit = async (e) => {
    e.preventDefault();
    const btn = e.submitter; busy(btn, true, "Rebuilding");
    try { const f = Object.fromEntries(new FormData(e.target)); const res = await api("/api/plan", { method: "POST", body: { days: +f.days, hours: +f.hours } }); toast("Plan rebuilt"); renderPlan(res.plan, res.settings); }
    catch (err) { toast(err.message, true); busy(btn, false); }
  };
}

/* ---------- explain ---------- */
views.explain = async () => {
  const g = await api("/api/gap-report");
  const sugg = g.topics.filter((t) => t.status === "weak" || t.status === "medium").slice(0, 5);
  const base = sugg.length ? sugg : g.topics.slice(0, 4);
  main().innerHTML = `<div class="view" style="max-width:1040px">
    ${head("Study", "Explain a topic", "Answers come only from your uploaded material, with numbered citations. If your material doesn't cover it, the assistant says so instead of guessing.")}
    <form id="ef" class="ask"><input name="q" placeholder="For example: why does binary search need a sorted array?" autocomplete="off" aria-label="Your question"><button class="btn primary">${ico("send")} Ask</button></form>
    <div class="chips">${base.map((t) => `<button class="chip ${t.status}" data-ask="Explain ${esc(t.topic)}${t.missed_concepts.length ? ", especially " + esc(t.missed_concepts.join(" and ")) : ""}">${esc(t.topic)}${t.missed_concepts[0] ? ` · ${esc(t.missed_concepts[0])}` : ""}</button>`).join("")}</div>
    <div class="thread" id="thread"></div></div>`;
  const draw = () => {
    $("#thread").innerHTML = state.thread.slice().reverse().map((m) => `
      <div class="qa"><div class="qa__q"><div class="bubble">${esc(m.q)}</div></div>
        ${m.loading ? `<div class="card"><span class="spinner"></span> <span class="muted">Retrieving passages…</span></div>` : `
        <div class="card ${m.r.mode === "refused" ? "refused" : ""}"><div class="row" style="margin-bottom:10px"><span class="label">Answer</span><span class="spacer"></span><span class="mode-tag">${ico(m.r.mode === "refused" ? "info" : "spark")}${esc({ claude: "Claude", huggingface: "Hugging Face", groq: "Groq", extractive: "From your text", refused: "Not in your material", none: "" }[m.r.mode] || m.r.mode)}</span></div>
          <div class="answer">${esc(m.r.answer).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/\[(\d+)\]/g, '<sup data-n="$1">$1</sup>')}</div></div>
        <div class="stack"><span class="label">Retrieved evidence (${m.r.sources.length})</span>${m.r.sources.map((s) => `<div class="src" data-src="${s.n}"><div class="row"><span class="n">[${s.n}]</span><span class="cite" style="padding:3px 7px">${esc(s.cite.split(" › ").slice(-1)[0])}</span></div><p>${esc(s.text)}</p></div>`).join("") || `<p class="small muted">No passage matched well enough.</p>`}</div>`}
      </div>`).join("");
    $$("#thread .qa").forEach((qa) => $$("sup", qa).forEach((s) => {
      const hl = (on) => $$(`.src[data-src="${s.dataset.n}"]`, qa).forEach((x) => x.classList.toggle("hl", on));
      s.onmouseenter = () => hl(true); s.onmouseleave = () => hl(false);
    }));
  };
  const ask = async (q) => {
    const m = { q, loading: true }; state.thread.push(m); draw();
    try { m.r = await api("/api/explain", { method: "POST", body: { question: q } }); }
    catch (err) { m.r = { answer: err.message, sources: [], mode: "refused" }; }
    m.loading = false; draw();
  };
  $("#ef").onsubmit = (e) => { e.preventDefault(); const q = e.target.q.value.trim(); if (q) { e.target.q.value = ""; ask(q); } };
  $$("[data-ask]").forEach((b) => (b.onclick = () => ask(b.dataset.ask)));
  draw();
};

/* ---------- progress ---------- */
function lineChart(series, n, h = 260) {
  const W = 760, H = h, L = 40, R = 16, T = 16, B = 30;
  const N = Math.max(2, n);
  const x = (a) => L + ((a - 1) / (N - 1)) * (W - L - R), y = (v) => T + (1 - v / 100) * (H - T - B);
  let g = "";
  [0, 50, 80, 100].forEach((v) => (g += `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="currentColor" stroke-opacity=".1" stroke-dasharray="${v === 50 || v === 80 ? "4 4" : ""}"/><text x="4" y="${y(v) + 4}">${v}%</text>`));
  for (let a = 1; a <= n; a++) g += `<text x="${x(a)}" y="${H - 8}" text-anchor="middle">Quiz ${a}</text>`;
  series.forEach(({ pts, color, w = 2.5, name }) => {
    if (pts.length > 1) g += `<path d="M${pts.map((p) => `${x(p.attempt)},${y(p.pct)}`).join("L")}" fill="none" stroke="${color}" stroke-width="${w}" stroke-linejoin="round" stroke-linecap="round"/>`;
    g += pts.map((p) => `<circle cx="${x(p.attempt)}" cy="${y(p.pct)}" r="${w + 2}" fill="var(--panel)" stroke="${color}" stroke-width="${w}"><title>${esc(name)}: quiz ${p.attempt}, ${p.pct}%</title></circle>`).join("");
  });
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Scores across quiz attempts" style="color:var(--ink)">${g}</svg>`;
}
views.progress = async () => {
  const p = await api("/api/progress");
  if (!p.attempts.length) { main().innerHTML = `<div class="view">${head("Study", "Progress")}${empty("trend", "No attempts yet", "Take your first diagnostic quiz; each attempt after it shows here, topic by topic.", nextBtn("quiz", "Take the diagnostic quiz"))}</div>`; return; }
  const n = p.attempts.length, first = p.attempts[0].score, last = p.attempts[n - 1].score, d = last - first;
  const names = Object.keys(p.topics);
  const cell = (pct) => pct == null ? `<span class="heat__cell none">–</span>` : `<span class="heat__cell s-${pct >= 80 ? "strong" : pct >= 50 ? "medium" : "weak"}">${pct}%</span>`;
  main().innerHTML = `<div class="view">
    ${head("Study", "Progress", "How your scores move across attempts, overall and topic by topic.", nextBtn("quiz", "Take another quiz"))}
    <div class="grid g4">
      <div class="card stat"><span class="label">Attempts</span><div class="v">${n}</div></div>
      <div class="card stat"><span class="label">First score</span><div class="v">${first}<small>%</small></div></div>
      <div class="card stat"><span class="label">Latest score</span><div class="v">${last}<small>%</small></div></div>
      <div class="card stat"><span class="label">Change</span><div class="v ${d >= 0 ? "delta-up" : "delta-down"}">${d >= 0 ? "+" : ""}${d}</div></div>
    </div>
    <div class="grid" style="grid-template-columns:minmax(0,1.6fr) minmax(0,1fr);margin-top:16px;align-items:start">
      <div class="card chart"><h3 style="margin-bottom:12px">Overall score</h3>${lineChart([{ pts: p.attempts.map((a) => ({ attempt: a.attempt, pct: a.score })), color: "var(--accent)", w: 3, name: "Overall" }], n)}</div>
      <div class="card"><h3 style="margin-bottom:12px">Biggest changes</h3>${p.highlights.length ? `<div class="stack">${p.highlights.slice(0, 6).map((h) => `<div class="row" style="flex-wrap:nowrap"><div style="min-width:0;flex:1"><b style="font-weight:500">${esc(h.topic)}</b><div class="xs muted">${esc(h.text)}</div></div><b class="mono ${h.delta > 0 ? "delta-up" : "delta-down"}">${h.delta > 0 ? "+" : ""}${h.delta}</b></div>`).join("")}</div>` : `<p class="muted small">Take another quiz to see topic-level changes.</p>`}</div>
    </div>
    <div class="section-title"><h2>Topic by attempt</h2><span class="small muted">Percent right per quiz</span></div>
    <div class="card"><div class="heat">
      <div class="heat__row" style="--n:${n}"><span></span>${p.attempts.map((a) => `<span class="heat__head">Quiz ${a.attempt}</span>`).join("")}</div>
      ${names.map((t) => { const m = Object.fromEntries(p.topics[t].map((x) => [x.attempt, x.pct])); return `<div class="heat__row" style="--n:${n}"><span title="${esc(t)}">${esc(t)}</span>${p.attempts.map((a) => cell(m[a.attempt])).join("")}</div>`; }).join("")}
    </div></div></div>`;
};

/* ---------- how ---------- */
views.how = async () => {
  const steps = ["Upload", "Chunk and index", "Topic map", "Retrieve passages", "Generate quiz", "Grade and explain", "Gap report", "Plan", "Re-test"];
  const layer = (icon, title, items) => `<div class="card layer"><div class="head"><span class="ico">${ico(icon)}</span><h3>${title}</h3></div><ul>${items.map((i) => `<li>${i}</li>`).join("")}</ul></div>`;
  main().innerHTML = `<div class="view">
    ${head("About", "How the AI works", "Retrieval decides which evidence is used. Generation decides how to phrase it. Scoring and planning are plain code, so the diagnosis is measurable.")}
    <div class="card tight"><div class="flow">${steps.map((s, i) => `<span class="tag">${s}</span>${i < steps.length - 1 ? ico("chev") : ""}`).join("")}</div></div>
    <div class="grid g3" style="margin-top:16px">
      ${layer("search", "Retrieval, no AI model", ["Uploads are split into ~110-word passages that remember chapter, section and PDF page.", "A BM25 keyword index ranks passages for each topic, past-paper question and question you ask.", "Past-paper questions are mapped to topics by retrieval, which gives each topic its exam frequency.", "Every citation is the label of a retrieved passage, never text a model wrote."])}
      ${layer("spark", "Generation, Claude or Hugging Face", ["The model only receives retrieved passages and is told to use nothing else.", "Each question must cite a passage retrieved for its topic; any other question is discarded.", "Feedback and short-answer grading see only the cited passage.", "Explain refuses before calling the model when retrieval finds nothing relevant.", "With no key, questions are fill-in-the-blank items cut from retrieved sentences."])}
      ${layer("gap", "Diagnosis, deterministic", ["Multiple-choice marking is exact match; mastery is recency-weighted accuracy per topic.", "Weak under 50%, medium under 80%, strong from 80%.", "Priority = 0.65 × (1 − mastery) + 0.35 × exam frequency.", "The plan splits your time by priority, spreads topics over the days, ends with a re-test and lists what changed."])}
    </div></div>`;
};

boot();
