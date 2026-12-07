"use strict";
// Todo el texto de proyectos, codigo y notas se inserta con textContent: nunca como HTML.

const $ = (id) => document.getElementById(id);
const state = { project: "", projects: [], tab: "graph", graph: null, polling: null };

function h(tag, props, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (key === "text") el.textContent = value;
    else if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else el.setAttribute(key, value);
  }
  for (const child of children) el.append(child);
  return el;
}

function fail(error) {
  const box = $("error");
  box.textContent = error ? String(error.message || error) : "";
  box.hidden = !error;
}

async function api(name, body) {
  const response = await fetch("/api/" + name, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}),
  });
  let data = {};
  try { data = await response.json(); } catch (_) { /* respuesta sin cuerpo */ }
  if (!response.ok) {
    const error = new Error(data.error || "Error " + response.status);
    error.candidates = data.candidates;
    throw error;
  }
  return data.result;
}

async function guarded(action) {
  try { fail(null); return await action(); } catch (error) { fail(error); return undefined; }
}

const where = (n) => (n.file_path ? n.file_path + (n.start_line ? ":" + n.start_line : "") : "-");

// ---- proyectos ----------------------------------------------------------

async function loadProjects(keep) {
  state.projects = await api("projects");
  const select = $("project");
  select.replaceChildren(...state.projects.map((p) => h("option", { value: p.name, text: p.name })));
  if (keep && state.projects.some((p) => p.name === keep)) state.project = keep;
  else state.project = state.projects.length ? state.projects[0].name : "";
  select.value = state.project;
  renderState();
}

function renderState() {
  const p = state.projects.find((x) => x.name === state.project);
  $("sync").disabled = !p || p.syncing;
  if (!p) { $("state").textContent = "No hay proyectos: registra uno."; return; }
  let text = p.nodes + " nodos, " + p.edges + " relaciones";
  if (p.syncing) text = "Sincronizando… " + text;
  else if (p.last_auto_sync) text += p.last_auto_sync.ok ? "" : " · último sync automático: " + p.last_auto_sync.error;
  if (p.semantic) text += " · significado: " + p.semantic;
  $("state").textContent = text;
  if (p.syncing && !state.polling) state.polling = setInterval(poll, 2000);
}

async function poll() {
  try {
    await loadProjects(state.project);
    const p = state.projects.find((x) => x.name === state.project);
    if (!p || !p.syncing) {
      clearInterval(state.polling); state.polling = null;
      if (p) { showTop(); refreshTab(); }
    }
  } catch (_) { clearInterval(state.polling); state.polling = null; }
}

async function selectProject() {
  state.project = $("project").value;
  renderState();
  state.graph = null;
  drawEmpty();
  $("detail").replaceChildren();
  await refreshTab();
}

// ---- pestanas -----------------------------------------------------------

async function refreshTab() {
  if (!state.project) return;
  if (state.tab === "graph") await showTop();
  else if (state.tab === "notes") await loadNotes();
  else if (state.tab === "backlog") await loadBacklog();
  else if (state.tab === "links") await loadLinks();
  else await loadDocuments();
}

function showTab(name) {
  state.tab = name;
  for (const button of document.querySelectorAll("#tabs button")) button.classList.toggle("on", button.dataset.tab === name);
  for (const id of ["graph", "notes", "backlog", "documents", "links"]) $("tab-" + id).hidden = id !== name;
  guarded(refreshTab);
}

// ---- busqueda y grafo -----------------------------------------------------

function fillList(items, title) {
  $("list-title").textContent = title;
  $("results").replaceChildren(...items.map((n) => {
    const where_ = (n.project && n.project !== state.project ? "[" + n.project + "] " : "") + where(n);
    return h("li", { onclick: () => openNode(n.id, n.project) },
      h("div", { text: n.name }), h("small", { text: n.kind + " · " + where_ }));
  }));
}

async function showTop() {
  if (!state.project) { fillList([], "Más conectados"); return; }
  const data = await api("top", { project: state.project });
  fillList(data.nodes, "Más conectados");
}

async function doSearch(event) {
  event.preventDefault();
  const query = $("q").value.trim();
  if (!query) return;
  await guarded(async () => {
    const data = await api("query", { project: state.project, query, all: $("all").checked, limit: 25 });
    fillList(data.results, data.results.length ? "Resultados" : "Sin resultados");
  });
}

async function openNode(id, project) {
  await guarded(async () => {
    if (project && project !== state.project && state.projects.some((p) => p.name === project)) {
      state.project = project; $("project").value = project; renderState();
    }
    const data = await api("graph", { project: state.project, node: id, limit: 60 });
    setGraph(data);
    $("graph-note").textContent = data.truncated
      ? "Se muestran " + data.nodes.length + " vecinos; hay más. Haz doble clic en un nodo para centrarlo."
      : data.nodes.length + " nodos. Clic: detalle · doble clic: centrar · arrastra para mover.";
    await showDetail(data.start);
  });
}

async function showDetail(id) {
  const data = await api("explain", { project: state.project, name: id });
  const node = data.node;
  const box = $("detail");
  box.replaceChildren(
    h("h2", { text: node.name + "  [" + node.kind + "]" }),
    h("p", { class: "muted", text: where(node) }),
  );
  if (node.doc) box.append(h("p", { text: node.doc.slice(0, 600) }));
  if (data.content) box.append(h("pre", { text: data.content }));
  box.append(h("h2", { text: "Relaciones (" + data.relations.length + (data.truncated ? "+" : "") + ")" }));
  const list = h("ul", { class: "list" });
  for (const r of data.relations) {
    list.append(h("li", { onclick: () => openNode(r.id) },
      h("div", { text: (r.outgoing ? "→ " : "← ") + r.relation + "  " + r.name }),
      h("small", { text: r.kind + " · " + where(r) + " · " + r.confidence })));
  }
  box.append(list);
}

// ---- dibujo del grafo (canvas, sin librerias) ---------------------------------

const KIND_COLORS = { function: "#2457c5", method: "#2f9e8f", class: "#c2410c", symbol: "#7c5cd6", file: "#8a8f98",
  heading: "#b08900", note: "#b08900", external: "#8a8f98" };
const colorOf = (kind) => KIND_COLORS[kind] || "#5a6472";
const canvas = $("canvas");
const ctx = canvas.getContext("2d");
let sim = null;

function drawEmpty() {
  sim = null;
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  ctx.fillStyle = getComputedStyle(document.body).color;
  ctx.font = "14px system-ui, sans-serif";
  ctx.fillText("Elige un elemento de la lista para ver su vecindad.", 20, 30);
}

function setGraph(data) {
  state.graph = data;
  const w = canvas.width, h_ = canvas.height;
  const nodes = data.nodes.map((n, i) => ({
    ...n, x: w / 2 + (n.distance === 0 ? 0 : Math.cos(i) * (80 + 70 * n.distance)),
    y: h_ / 2 + (n.distance === 0 ? 0 : Math.sin(i) * (80 + 70 * n.distance)), vx: 0, vy: 0,
  }));
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const edges = data.edges.filter((e) => byId.has(e.source) && byId.has(e.target))
    .map((e) => ({ ...e, a: byId.get(e.source), b: byId.get(e.target) }));
  sim = { nodes, edges, ticks: 0, selected: data.start, drag: null };
  requestAnimationFrame(step);
}

function step() {
  if (!sim) return;
  const { nodes, edges } = sim;
  const w = canvas.width, h_ = canvas.height;
  for (const a of nodes) {
    for (const b of nodes) {
      if (a === b) continue;
      let dx = a.x - b.x, dy = a.y - b.y;
      const d2 = Math.max(dx * dx + dy * dy, 25);
      const f = 2600 / d2;
      const d = Math.sqrt(d2);
      a.vx += (dx / d) * f; a.vy += (dy / d) * f;
    }
    a.vx += (w / 2 - a.x) * 0.002; a.vy += (h_ / 2 - a.y) * 0.002;
  }
  for (const e of edges) {
    const dx = e.b.x - e.a.x, dy = e.b.y - e.a.y, d = Math.sqrt(dx * dx + dy * dy) || 1;
    const f = (d - 110) * 0.01;
    e.a.vx += (dx / d) * f; e.a.vy += (dy / d) * f; e.b.vx -= (dx / d) * f; e.b.vy -= (dy / d) * f;
  }
  for (const n of nodes) {
    if (sim.drag === n) { n.vx = n.vy = 0; continue; }
    n.vx *= 0.8; n.vy *= 0.8;
    n.x = Math.min(w - 20, Math.max(20, n.x + n.vx)); n.y = Math.min(h_ - 20, Math.max(20, n.y + n.vy));
  }
  draw();
  sim.ticks += 1;
  if (sim.ticks < 300 || sim.drag) requestAnimationFrame(step);
}

function draw() {
  const style = getComputedStyle(document.body);
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  for (const e of sim.edges) {
    ctx.strokeStyle = style.getPropertyValue("--line") || "#999";
    ctx.setLineDash(e.confidence === "EXTRACTED" ? [] : [4, 4]);
    ctx.beginPath(); ctx.moveTo(e.a.x, e.a.y); ctx.lineTo(e.b.x, e.b.y); ctx.stroke();
  }
  ctx.setLineDash([]);
  ctx.font = "12px system-ui, sans-serif";
  for (const n of sim.nodes) {
    ctx.fillStyle = colorOf(n.kind);
    ctx.beginPath(); ctx.arc(n.x, n.y, n.id === sim.selected ? 9 : 6, 0, Math.PI * 2); ctx.fill();
    if (n.id === sim.selected) { ctx.strokeStyle = style.color; ctx.lineWidth = 2; ctx.stroke(); ctx.lineWidth = 1; }
    ctx.fillStyle = style.color;
    ctx.fillText(n.name.length > 28 ? n.name.slice(0, 27) + "…" : n.name, n.x + 10, n.y + 4);
  }
}

function pointer(event) {
  const rect = canvas.getBoundingClientRect();
  return { x: (event.clientX - rect.left) * (canvas.width / rect.width), y: (event.clientY - rect.top) * (canvas.height / rect.height) };
}

function nodeAt(point) {
  if (!sim) return null;
  return sim.nodes.find((n) => (n.x - point.x) ** 2 + (n.y - point.y) ** 2 < 144) || null;
}

canvas.addEventListener("pointerdown", (event) => {
  const n = nodeAt(pointer(event));
  if (!n) return;
  sim.drag = n; sim.selected = n.id; canvas.setPointerCapture(event.pointerId);
  guarded(() => showDetail(n.id)); sim.ticks = 0; requestAnimationFrame(step);
});
canvas.addEventListener("pointermove", (event) => {
  if (!sim || !sim.drag) return;
  const p = pointer(event); sim.drag.x = p.x; sim.drag.y = p.y;
});
canvas.addEventListener("pointerup", () => { if (sim) sim.drag = null; });
canvas.addEventListener("dblclick", (event) => {
  const n = nodeAt(pointer(event));
  if (n) openNode(n.id);
});

// ---- notas y backlog (solo lectura) -------------------------------------------

async function loadNotes() {
  $("note-title").textContent = ""; $("note-body").textContent = "";
  try {
    const data = await api("notes", { project: state.project });
    $("note-list").replaceChildren(...data.notes.map((path) => h("li", { text: path, onclick: () => guarded(() => readNote(path)) })));
    if (!data.notes.length) $("note-list").replaceChildren(h("li", { text: "Este proyecto no tiene notas." }));
  } catch (error) { $("note-list").replaceChildren(h("li", { text: error.message })); }
}

async function readNote(path) {
  let text = "", offset = 0;
  for (;;) {
    const part = await api("note", { project: state.project, note: path, offset });
    text += part.content;
    if (part.next_offset == null || text.length > 400000) break;
    offset = part.next_offset;
  }
  $("note-title").textContent = path;
  $("note-body").textContent = text;
}

async function loadBacklog() {
  const body = $("tasks").tBodies[0];
  $("tasks-note").textContent = "";
  try {
    const tasks = await api("backlog", { project: state.project, status: $("status").value });
    body.replaceChildren(...tasks.map((t) => h("tr", {}, ...[t.id, t.title, t.status, t.priority, t.progress == null ? "" : String(t.progress)]
      .map((value) => h("td", { text: value })))));
    if (!tasks.length) $("tasks-note").textContent = "No hay tareas con este filtro.";
  } catch (error) { body.replaceChildren(); $("tasks-note").textContent = error.message; }
}

const JOB_STATES = { queued: "En cola", running: "Procesando…", done: "Listo", error: "Error" };
let jobTimer = null;

async function loadJobs() {
  const jobs = await api("jobs", { project: state.project });
  const table = $("jobs");
  table.hidden = jobs.length === 0;
  table.tBodies[0].replaceChildren(...jobs.slice().reverse().map((j) => h("tr", {},
    h("td", { text: j.name }), h("td", { text: JOB_STATES[j.state] || j.state }),
    h("td", { text: j.state === "error" ? j.error : j.warnings.join(" · ") || (j.sections == null ? "" : j.sections + " secciones") }))));
  const active = jobs.some((j) => j.state === "queued" || j.state === "running");
  if (active && !jobTimer) jobTimer = setInterval(() => guarded(refreshDocs), 2000);
  if (!active && jobTimer) { clearInterval(jobTimer); jobTimer = null; }
  return active;
}

async function refreshDocs() {
  const wasActive = jobTimer !== null;
  const active = await loadJobs();
  if (wasActive && !active) { await loadDocuments(); await loadProjects(state.project); } // terminó: lista y contadores
}

function readBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",", 2)[1] || "");
    reader.onerror = () => reject(new Error("No se pudo leer el archivo"));
    reader.readAsDataURL(file);
  });
}

async function doUpload(event) {
  event.preventDefault();
  const file = $("file").files[0];
  if (!file || !state.project) return;
  await guarded(async () => {
    if (file.size > 50 * 1000 * 1000) throw new Error("El archivo supera 50 MB");
    await api("upload", { project: state.project, name: file.name, data: await readBase64(file), ocr: $("ocr").checked });
    $("upload").reset();
    await loadJobs();
  });
}

async function loadDocuments() {
  await loadJobs().catch(() => {});
  const body = $("docs").tBodies[0];
  $("docs-note").textContent = "";
  try {
    const docs = await api("documents", { project: state.project });
    body.replaceChildren(...docs.map((d) => h("tr", {}, ...[d.name, d.ext, d.pages ? String(d.pages) : "", String(d.chars),
      d.warnings.join(" · ")].map((value) => h("td", { text: value })))));
    $("docs-note").textContent = docs.length
      ? "Para quitar un documento usa secondbrain documents --borrar, o las herramientas de tu IA."
      : "Este proyecto no tiene documentos ingeridos.";
  } catch (error) { body.replaceChildren(); $("docs-note").textContent = error.message; }
}

async function loadLinks() {
  const body = $("links").tBodies[0];
  $("links-note").textContent = "";
  try {
    const links = await api("links", { project: state.project });
    body.replaceChildren(...links.map((x) => {
      const other = x.direction === "out" ? x.target : x.source;
      const open = h("a", { href: "#", text: other });
      open.addEventListener("click", (event) => {
        event.preventDefault();
        $("project").value = other;
        guarded(selectProject);
      });
      return h("tr", {}, h("td", { text: x.direction === "out" ? "→ hacia" : "← desde" }),
        h("td", {}, open), h("td", { text: x.relation }), h("td", { text: x.note }));
    }));
    $("links-note").textContent = links.length
      ? "Para crear o quitar relaciones usa secondbrain link / unlink, o tu IA."
      : "Este proyecto no tiene relaciones con otros. Crea una con secondbrain link A B.";
  } catch (error) { body.replaceChildren(); $("links-note").textContent = error.message; }
}

// ---- acciones -------------------------------------------------------------------

async function doSync() {
  await guarded(async () => {
    await api("sync", { project: state.project, background: true });
    await loadProjects(state.project);
    if (!state.polling) state.polling = setInterval(poll, 2000);
  });
}

async function doAdd(event) {
  event.preventDefault();
  await guarded(async () => {
    const result = await api("init", { cwd: $("add-path").value.trim(), name: $("add-name").value.trim(),
      vault: $("add-vault").checked });
    $("add").hidden = true;
    await loadProjects(result.project);
    await api("sync", { project: result.project, background: true });
    await loadProjects(result.project);
    if (!state.polling) state.polling = setInterval(poll, 2000);
    await refreshTab();
  });
}

$("project").addEventListener("change", () => guarded(selectProject));
$("sync").addEventListener("click", doSync);
$("add-toggle").addEventListener("click", () => { $("add").hidden = !$("add").hidden; });
$("add").addEventListener("submit", doAdd);
$("search").addEventListener("submit", doSearch);
$("upload").addEventListener("submit", doUpload);
$("status").addEventListener("change", () => guarded(loadBacklog));
for (const button of document.querySelectorAll("#tabs button")) button.addEventListener("click", () => showTab(button.dataset.tab));

guarded(async () => { drawEmpty(); await loadProjects(""); await refreshTab(); });
