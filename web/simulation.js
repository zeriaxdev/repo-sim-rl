import {
  fetchSim, fetchStatus, fetchControl, fetchMapInfo, fetchScenarios, sendControl,
} from "./api.js";
import { MapRenderer } from "./map-renderer.js";

const $ = (id) => document.getElementById(id);
const SCENARIO_LABELS = {
  trudge: "Trudge", robe: "Robe", headman: "Headman", huntsman: "Huntsman",
  snatcher: "Snatcher", gnomes: "Gnomes", cleanup: "Cleanup", mixed: "Mixed",
  hard_mix: "Hard mix", actual_map_roster: "Actual map roster",
};
const TYPE_LABELS = {
  trudge: "Trudge", gnome: "Gnome", robe: "Robe", headman: "Headman",
  huntsman: "Huntsman", snatcher: "Snatcher", cleanup: "Cleanup Crew", bella: "Bella", clown: "Clown",
  animal: "Animal", reaper: "Reaper", rugrat: "Rugrat", spewer: "Spewer", duck: "Apex Predator", tick: "Tick",
  shadow: "Shadow Child", peeper: "Peeper", elsa: "Elsa", oogly: "Oogly", gambit: "Gambit", heart: "Heart Hugger",
  mentalist: "Mentalist", banger: "Banger", birthday: "Birthday Boy", bowtie: "Bowtie", hidden: "Hidden",
  upscream: "Upscream", virus: "Virus", tumbler: "Chef", headgrab: "Headgrab", loom: "Loom",
};
const ICON_PAUSE = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4 3h3v10H4zM9 3h3v10H9z" fill="currentColor"/></svg>';
const ICON_PLAY = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4 3l9 5-9 5z" fill="currentColor"/></svg>';

const state = {
  sim: null,
  mapInfo: null,
  statusDoc: null,
  controlDoc: { paused: false, speed: 8, scenario: null, policy: "rl_best", reset: 0, step: 0 },
  scenarios: [],
  selected: null,
  inspectorOpen: false,
  userRotateTouched: false,
  autoRotateInit: false,
  lastSimOk: 0,
  lastStatusOk: 0,
  simError: null,
  statusError: null,
  controlError: null,
  commandError: null,
  mapError: null,
  scenariosError: null,
  uiTick: 0,
  lastInspectorSig: "",
};

const canvas = $("map");
const renderer = new MapRenderer(canvas);

function esc(v) {
  return String(v ?? "—").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
}
function fmt(v, digits = 3) {
  if (v === null || v === undefined || !Number.isFinite(Number(v))) return "—";
  const n = Number(v);
  return (n >= 0 ? "+" : "") + n.toFixed(digits);
}
function mono(v) { return `<span class="mono">${esc(v)}</span>`; }
function labelScenario(k) { return SCENARIO_LABELS[k] || k || "—"; }
function labelType(t) { return TYPE_LABELS[t] || t || "unknown"; }
function setKv(el, rows) {
  el.innerHTML = rows.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${v}</dd>`).join("");
}
function ageSeconds(ts) { return ts ? (Date.now() - ts) / 1000 : Infinity; }

// ---------- control ----------
function displayControlError() {
  const parts = [];
  if (state.commandError) parts.push(`Command failed: ${state.commandError}`);
  if (state.controlError) parts.push(`Control fetch failed: ${state.controlError}`);
  $("controlError").textContent = parts.join(" · ");
  $("controlError").title = parts.join("\n");
}

async function postControl(patch) {
  try {
    state.controlDoc = await sendControl(patch);
    state.commandError = null;
    applyControlUI();
    displayControlError();
  } catch (err) {
    state.commandError = err.message;
    displayControlError();
  }
}

function applyControlUI() {
  const paused = !!state.controlDoc.paused;
  const btn = $("btnPause");
  btn.innerHTML = paused ? ICON_PLAY : ICON_PAUSE;
  btn.title = paused ? "Resume simulation" : "Pause simulation";
  btn.setAttribute("aria-label", paused ? "Resume simulation" : "Pause simulation");
  btn.classList.toggle("active", paused);
  const sp = Number(state.controlDoc.speed);
  const ss = $("selSpeed");
  if ([...ss.options].some((o) => Number(o.value) === sp)) ss.value = String(sp);
  if (state.controlDoc.policy) {
    $("selPolicy").value = state.controlDoc.policy;
  }
  const policyNames = { rl_best: "RL candidate", bc_neural: "BC neural", rules: "Rules baseline" };
  $("policyDisplay").textContent = policyNames[state.controlDoc.policy || "rl_best"] || "RL candidate";
  const sc = $("selScenario");
  const want = state.controlDoc.scenario || "";
  if ([...sc.options].some((o) => o.value === want)) sc.value = want;
}

function setFollowUI(on) {
  renderer.setFollow(on);
  const b = $("btnFollow");
  b.setAttribute("aria-pressed", on ? "true" : "false");
  b.classList.toggle("active", on);
}

function setRotateUI(on) {
  renderer.setRotation(on);
  const b = $("btnRotate");
  b.setAttribute("aria-pressed", on ? "true" : "false");
  b.classList.toggle("active", on);
}

function maybeAutoRotate() {
  if (state.userRotateTouched || state.autoRotateInit) return;
  const geom = renderer.geometry(state.sim, state.mapInfo);
  if (!geom || !geom.bounds) return;
  const w = geom.bounds.xmax - geom.bounds.xmin;
  const h = geom.bounds.zmax - geom.bounds.zmin;
  setRotateUI(h > w * 1.3);
  state.autoRotateInit = true;
}

function wireControls() {
  $("btnPause").addEventListener("click", () => postControl({ paused: !state.controlDoc.paused }));
  $("btnStep").addEventListener("click", () => postControl({ paused: true, step: true }));
  $("btnReset").addEventListener("click", () => postControl({ reset: true }));
  $("selSpeed").addEventListener("change", (e) => postControl({ speed: Number(e.target.value) }));
  $("selScenario").addEventListener("change", (e) => {
    postControl({ scenario: e.target.value || null, reset: true });
  });
  $("selPolicy").addEventListener("change", (e) => postControl({ policy: e.target.value, reset: true }));

  $("btnZoomIn").addEventListener("click", () => renderer.zoomAt(renderer.cw / 2, renderer.ch / 2, 1.25));
  $("btnZoomOut").addEventListener("click", () => renderer.zoomAt(renderer.cw / 2, renderer.ch / 2, 0.8));
  $("btnFit").addEventListener("click", () => { setFollowUI(false); renderer.fit(); });
  $("btnFollow").addEventListener("click", () => setFollowUI(!renderer.follow));
  $("btnRotate").addEventListener("click", () => {
    state.userRotateTouched = true;
    setRotateUI(!renderer.rotate90);
  });

  $("btnInspClose").addEventListener("click", closeInspector);
  $("telemetryRow").addEventListener("click", (e) => {
    if (e.target.closest("a")) return;
    openInspector({ kind: "agent" });
  });

  document.addEventListener("pointerdown", (e) => {
    const menu = $("layersMenu");
    if (menu.open && !menu.contains(e.target)) menu.open = false;
  });

  // map interaction: drag to pan, wheel to zoom, click to select
  let drag = null;
  canvas.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    const r = canvas.getBoundingClientRect();
    drag = { x: e.clientX, y: e.clientY, sx: e.clientX - r.left, sy: e.clientY - r.top, moved: false };
    try { canvas.setPointerCapture(e.pointerId); } catch (_) {}
    canvas.classList.add("dragging");
  });
  canvas.addEventListener("pointermove", (e) => {
    const r = canvas.getBoundingClientRect();
    if (drag) {
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      if (Math.abs(dx) + Math.abs(dy) > 3) drag.moved = true;
      if (drag.moved && !renderer.follow) {
        renderer.panBy(dx, dy);
        drag.x = e.clientX; drag.y = e.clientY;
      }
      return;
    }
    const w = renderer.screenToWorld(e.clientX - r.left, e.clientY - r.top);
    $("coord").textContent = w ? `x ${w.x.toFixed(2)}  z ${w.z.toFixed(2)}` : "";
  });
  const endDrag = (e) => {
    if (!drag) return;
    const d = drag;
    drag = null;
    canvas.classList.remove("dragging");
    try { canvas.releasePointerCapture(e.pointerId); } catch (_) {}
    if (!d.moved) {
      const r = canvas.getBoundingClientRect();
      const picked = renderer.pick(e.clientX - r.left, e.clientY - r.top, state.sim, state.mapInfo);
      if (picked) openInspector(picked);
      else closeInspector();
    }
  };
  canvas.addEventListener("pointerup", endDrag);
  canvas.addEventListener("pointercancel", () => { drag = null; canvas.classList.remove("dragging"); });
  canvas.addEventListener("mouseleave", () => { if (!drag) $("coord").textContent = ""; });
  canvas.addEventListener("wheel", (e) => {
    e.preventDefault();
    const r = canvas.getBoundingClientRect();
    const factor = e.deltaY < 0 ? 1.15 : 1 / 1.15;
    renderer.zoomAt(e.clientX - r.left, e.clientY - r.top, factor);
  }, { passive: false });
}

// ---------- polling ----------
async function pollSim() {
  try {
    state.sim = await fetchSim();
    state.lastSimOk = Date.now();
    state.simError = null;
  } catch (err) {
    state.simError = err.message;
  }
  maybeAutoRotate();
  const now = performance.now();
  if (now - state.uiTick > 150) {
    state.uiTick = now;
    updateTelemetry();
    updateEpisodeStatus();
    updateInspector();
  }
  updateOverlay();
  updateConnection();
  setTimeout(pollSim, 110);
}

async function pollStatus() {
  try {
    state.statusDoc = await fetchStatus();
    state.lastStatusOk = Date.now();
    state.statusError = null;
  } catch (err) {
    state.statusError = err.message;
  }
  updateTrainingInline();
  updateConnection();
  setTimeout(pollStatus, 2000);
}

async function pollControl() {
  try {
    state.controlDoc = await fetchControl();
    state.controlError = null;
    applyControlUI();
  } catch (err) {
    state.controlError = err.message;
  }
  displayControlError();
  setTimeout(pollControl, 1000);
}

function redrawLoop() {
  const opts = {
    walls: $("tglWalls").checked,
    grid: $("tglGrid").checked,
    navmesh: $("tglNav").checked,
    cones: $("tglCones").checked,
    trail: $("tglTrail").checked,
    extraction: $("tglExtraction").checked,
    labels: $("tglLabels").checked,
  };
  const selected = state.inspectorOpen ? state.selected : null;
  renderer.draw(state.sim, state.mapInfo, opts, selected);
  requestAnimationFrame(redrawLoop);
}

// ---------- overlay & connection ----------
function updateOverlay() {
  const el = $("overlayMsg");
  const simStale = state.sim && ageSeconds(state.lastSimOk) > 4;
  const statusLive = state.statusDoc && !state.statusError;
  const showcaseOff = statusLive && state.statusDoc.showcase_running === false;
  let title = null, detail = null;
  if (!state.sim && state.simError) {
    title = "Simulation feed unavailable";
    detail = state.simError;
  } else if (showcaseOff) {
    title = "Showcase worker offline";
    detail = "The server supervisor restarts it automatically.";
  } else if (!state.sim) {
    title = "Loading simulation feed…";
  } else if (!state.sim.player) {
    title = "Waiting for first episode frame…";
  } else if (simStale) {
    title = "Feed stale";
    detail = `Last snapshot received ${ageSeconds(state.lastSimOk).toFixed(1)}s ago.` +
      (state.simError ? ` Feed error: ${state.simError}` : "");
  }
  if (title) {
    el.classList.remove("hidden");
    el.innerHTML = `<b>${esc(title)}</b>${detail ? `<span>${esc(detail)}</span>` : ""}`;
  } else {
    el.classList.add("hidden");
  }
}

function updateConnection() {
  const dot = $("connDot"), txt = $("connText");
  const errors = [];
  if (state.statusError) errors.push(`status: ${state.statusError}`);
  if (state.simError) errors.push(`sim: ${state.simError}`);
  if (state.commandError) errors.push(`command: ${state.commandError}`);
  const simStale = state.sim && ageSeconds(state.lastSimOk) > 4;
  if (state.statusDoc && !state.statusError) {
    const on = !!state.statusDoc.worker_running;
    dot.className = "dot " + (on ? "on" : "off");
    txt.textContent = on ? "Online" : "Offline";
  } else if (state.statusDoc && state.statusError) {
    dot.className = "dot warn";
    txt.textContent = "Cached";
  } else {
    const feedOk = state.lastSimOk && ageSeconds(state.lastSimOk) < 4;
    dot.className = "dot " + (feedOk ? "warn" : "off");
    txt.textContent = feedOk ? "Online" : "Offline";
  }
  if (simStale || state.simError) dot.className = "dot warn";
  dot.closest(".conn").title = errors.length ? errors.join("\n") : "Connection status";
}

// ---------- telemetry row ----------
function updateTelemetry() {
  const sim = state.sim;
  const p = sim && sim.player;
  if (!p) {
    for (const id of ["tDecision", "tHealth", "tSpeed", "tExtDist"]) $(id).textContent = "—";
    $("tHealthBar").style.width = "0%";
    return;
  }
  const hp = Number(p.hp ?? 0);
  const ext = sim.extraction;
  const distExt = ext ? Math.hypot(p.x - ext[0], p.z - ext[1]) : null;
  $("tDecision").textContent = p.option || "—";
  $("tHealth").textContent = `${hp >= 99.95 ? Math.round(hp) : hp.toFixed(1)} / 100`;
  $("tHealthBar").style.width = Math.max(0, Math.min(100, hp)) + "%";
  $("tHealthMeter").classList.toggle("low", hp < 40);
  $("tSpeed").textContent = Number(p.speed || 0).toFixed(2) + " m/s";
  $("tExtDist").textContent = distExt === null ? "—" : distExt.toFixed(1) + " m";
}

function updateTrainingInline() {
  const doc = state.statusDoc;
  if (!doc) {
    $("tRun").textContent = "unavailable";
    $("tRun").title = state.statusError || "";
    $("tVal").textContent = "—";
    $("tTest").textContent = "—";
    return;
  }
  const st = doc.status || {};
  const runName = (doc.run_dir || "").split("/").pop() || "—";
  $("tRun").textContent = runName;
  $("tRun").title = state.statusError ? `cached status: ${state.statusError}` : (doc.run_dir || "");
  $("tVal").textContent = fmt(st.best_eval_mean);
  const hasTest = st.test_eval_mean !== null && st.test_eval_mean !== undefined && Number.isFinite(Number(st.test_eval_mean));
  $("tTest").textContent = hasTest ? fmt(st.test_eval_mean) : "pending";
}

function updateEpisodeStatus() {
  const st = $("epStatus");
  const sim = state.sim;
  if (!sim || !sim.player) { st.textContent = "—"; return; }
  const stale = ageSeconds(state.lastSimOk) > 4 ? " · stale" : "";
  if (sim.episode_done && sim.result) {
    const r = sim.result;
    st.innerHTML = `Episode ${mono(sim.episode)} · <b>${r.alive ? "survived" : "died"}</b> · reward ${mono(fmt(r.reward))} · ${mono(Number(r.t || 0).toFixed(1) + "s")}${stale}`;
  } else {
    st.innerHTML = `Episode ${mono(sim.episode)} · ${mono(Number(sim.t || 0).toFixed(1) + "s")} · ${esc(labelScenario(sim.scenario))}${stale}`;
  }
}

// ---------- on-demand inspector ----------
function openInspector(sel) {
  state.selected = sel;
  state.inspectorOpen = true;
  $("inspectorPop").classList.remove("hidden");
  updateInspector(true);
}

function closeInspector() {
  state.inspectorOpen = false;
  $("inspectorPop").classList.add("hidden");
}

function updateInspector(force = false) {
  if (!state.inspectorOpen) return;
  const sim = state.sim;
  const kv = $("inspectorKv");
  if (!sim || !sim.player) {
    $("inspKind").textContent = "none";
    setKv(kv, [["state", state.simError ? "feed unavailable" : "waiting for frame"]]);
    return;
  }
  const p = sim.player;
  const enemies = Array.isArray(sim.enemies) ? sim.enemies : [];
  if (state.selected && state.selected.kind === "enemy" && state.selected.idx >= enemies.length) {
    state.selected = { kind: "agent" };
  }
  const sel = state.selected || { kind: "agent" };
  const kindTxt = sel.kind === "enemy" ? `enemy #${sel.idx + 1}` : sel.kind;
  $("inspKind").textContent = kindTxt;

  const hp = Number(p.hp ?? 0);
  const sta = Number(p.stamina ?? 0);
  const ext = sim.extraction;
  const distExt = ext ? Math.hypot(p.x - ext[0], p.z - ext[1]) : null;
  let rows;
  if (sel.kind === "agent") {
    const posture = p.crouching ? "Crouching" : (p.sprinting ? "Sprinting" : "Standing");
    rows = [
      ["Health", mono(hp.toFixed(1))],
      ["Stamina", mono(sta.toFixed(2))],
      ["Decision", mono(p.option || "—")],
      ["Speed", `${mono(Number(p.speed || 0).toFixed(2))} m/s`],
      ["Posture", esc(posture)],
      ["Carrying", p.carrying ? "Yes" : "No"],
      ["Position", `${mono(Number(p.x).toFixed(2))}, ${mono(Number(p.z).toFixed(2))} m`],
      ["Extraction distance", distExt === null ? "—" : `${mono(distExt.toFixed(1))} m`],
      ["Extraction state", mono(sim.extraction_state || "—")],
    ];
  } else if (sel.kind === "extraction") {
    rows = [
      ["Entity", "Extraction"],
      ["State", mono(sim.extraction_state || "—")],
      ["Timer", sim.extraction_t ? `${mono(Number(sim.extraction_t).toFixed(1))} s` : "—"],
      ["Distance from agent", distExt === null ? "—" : `${mono(distExt.toFixed(1))} m`],
      ["Position", ext ? `${mono(Number(ext[0]).toFixed(2))}, ${mono(Number(ext[1]).toFixed(2))} m` : "—"],
    ];
  } else {
    const e = enemies[sel.idx];
    rows = [
      ["Entity", `${esc(labelType(e.type))} ${mono(`#${sel.idx + 1}`)}`],
      ["State", mono(e.state || "—")],
      ["Alerted", e.alerted ? '<span class="bad">Yes</span>' : "No"],
      ["Aiming", e.aiming ? '<span class="warn">Yes</span>' : "No"],
      ["Distance", `${mono(Number(e.dist || 0).toFixed(1))} m`],
      ["Heading", Number.isFinite(e.heading) ? `${mono(Number(e.heading).toFixed(2))} rad` : "not reported"],
      ["Position", `${mono(Number(e.x).toFixed(2))}, ${mono(Number(e.z).toFixed(2))} m`],
    ];
  }
  const sig = kindTxt + "|" + rows.map(([k, v]) => `${k}:${v}`).join("|");
  if (force || sig !== state.lastInspectorSig) {
    state.lastInspectorSig = sig;
    setKv(kv, rows);
  }
}

// ---------- init ----------
async function init() {
  renderer.resize();
  wireControls();
  try {
    state.mapInfo = await fetchMapInfo();
    const fullLabel = state.mapInfo.map_label || (state.mapInfo.real_map ? "Real map" : "Synthetic map");
    const shortLabel = fullLabel.split(" / ")[0].replace(/^Level\s*-\s*/i, "");
    $("mapName").textContent = shortLabel;
    $("mapName").title = fullLabel;
  } catch (err) {
    state.mapError = err.message;
    $("mapName").textContent = "map unavailable";
  }
  maybeAutoRotate();
  try {
    const r = await fetchScenarios();
    state.scenarios = Array.isArray(r.scenarios) ? r.scenarios : [];
    const sel = $("selScenario");
    sel.innerHTML = '<option value="">Auto</option>' +
      state.scenarios.map((s) => `<option value="${esc(s)}">${esc(labelScenario(s))}</option>`).join("");
  } catch (err) {
    state.scenariosError = err.message;
    $("selScenario").innerHTML = '<option value="">Unavailable</option>';
  }
  new ResizeObserver(() => { renderer.resize(); }).observe($("canvasWrap"));
  applyControlUI();
  displayControlError();
  pollSim();
  pollStatus();
  pollControl();
  requestAnimationFrame(redrawLoop);
}

init();
