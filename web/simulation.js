import {
  fetchSim, fetchStatus, fetchControl, fetchMapInfo, fetchScenarios, sendControl,
} from "./api.js";
import { MapRenderer } from "./map-renderer.js";
import { describeAction, describeEvent, labelScenario, labelType, lootName } from "./labels.js";

const $ = (id) => document.getElementById(id);
const ICON_PAUSE = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M5.5 3.5v9M10.5 3.5v9" stroke-width="2.6"/></svg>';
const ICON_PLAY = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M5 3.2l7.5 4.8L5 12.8z" fill="currentColor"/></svg>';

const state = {
  sim: null,
  mapInfo: null,
  statusDoc: null,
  controlDoc: { paused: false, speed: 8, scenario: null, policy: "rl_latest", reset: 0, step: 0 },
  scenarios: [],
  selected: null,
  inspectorOpen: false,
  userRotateTouched: false,
  rotatedFor: null,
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
  feed: [],
  feedEpisode: null,
  seen: new Set(),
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
  btn.title = paused ? "Play" : "Pause";
  btn.setAttribute("aria-label", paused ? "Play" : "Pause");
  const sp = Number(state.controlDoc.speed);
  const ss = $("selSpeed");
  if ([...ss.options].some((o) => Number(o.value) === sp)) ss.value = String(sp);
  if (state.controlDoc.policy) {
    $("selPolicy").value = state.controlDoc.policy;
  }
  const sc = $("selScenario");
  const want = state.controlDoc.scenario || "";
  if ([...sc.options].some((o) => o.value === want)) sc.value = want;
}

function setFollowUI(on) {
  renderer.setFollow(on);
  const b = $("btnFollow");
  b.setAttribute("aria-pressed", on ? "true" : "false");
}

function setRotateUI(on) {
  renderer.setRotation(on);
  const b = $("btnRotate");
  b.setAttribute("aria-pressed", on ? "true" : "false");
}

function maybeAutoRotate() {
  const geom = renderer.geometry(state.sim, state.mapInfo);
  if (!geom || !geom.bounds) return;
  const w = geom.bounds.xmax - geom.bounds.xmin;
  const h = geom.bounds.zmax - geom.bounds.zmin;
  // Turn each new map so its long side follows the long side of the view.
  if (state.userRotateTouched || state.rotatedFor === geom) return;
  state.rotatedFor = geom;
  const m = renderer.insets();
  setRotateUI((h > w) !== (renderer.ch - m.t - m.b > renderer.cw - m.l - m.r));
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
  $("enemyList").addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (b) openInspector({ kind: "enemy", id: Number(b.dataset.id) });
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
    if (drag) {
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      if (Math.abs(dx) + Math.abs(dy) > 3) drag.moved = true;
      if (drag.moved && !renderer.follow) {
        renderer.panBy(dx, dy);
        drag.x = e.clientX; drag.y = e.clientY;
      }
      return;
    }
  });
  const endDrag = (e) => {
    if (!drag) return;
    const d = drag;
    drag = null;
    canvas.classList.remove("dragging");
    try { canvas.releasePointerCapture(e.pointerId); } catch (_) {}
    if (!d.moved) {
      const r = canvas.getBoundingClientRect();
      const picked = renderer.pick(e.clientX - r.left, e.clientY - r.top);
      if (picked) openInspector(picked);
      else closeInspector();
    }
  };
  canvas.addEventListener("pointerup", endDrag);
  canvas.addEventListener("pointercancel", () => { drag = null; canvas.classList.remove("dragging"); });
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
    renderer.feed(state.sim);
    collectEvents();
    if (state.sim.policy === "rl_latest" && state.sim.policy_label) {
      const newest = $("selPolicy").querySelector('option[value="rl_latest"]');
      if (newest.textContent !== state.sim.policy_label) newest.textContent = state.sim.policy_label;
    }
  } catch (err) {
    state.simError = err.message;
  }
  maybeAutoRotate();
  const now = performance.now();
  if (now - state.uiTick > 150) {
    state.uiTick = now;
    updateTelemetry();
    updateEnemies();
    updateFeed();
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
    fx: $("tglFx").checked,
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
    title = "The simulation feed is not answering";
    detail = state.simError;
  } else if (showcaseOff) {
    title = "The live view is restarting";
    detail = "This takes about five seconds.";
  } else if (!state.sim) {
    title = "Loading the simulation…";
  } else if (!state.sim.player) {
    title = "Waiting for the first round…";
  } else if (simStale) {
    title = "The feed stopped";
    detail = `Last update came ${ageSeconds(state.lastSimOk).toFixed(1)}s ago.` +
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
    txt.textContent = on ? "Training" : "Training stopped";
  } else if (state.statusDoc && state.statusError) {
    dot.className = "dot warn";
    txt.textContent = "Reconnecting";
  } else {
    const feedOk = state.lastSimOk && ageSeconds(state.lastSimOk) < 4;
    dot.className = "dot " + (feedOk ? "warn" : "off");
    txt.textContent = feedOk ? "Online" : "Offline";
  }
  if (simStale || state.simError) dot.className = "dot warn";
  dot.closest(".conn").title = errors.length ? errors.join("\n") : "Connection status";
}

// ---------- side panel ----------
const setText = (id, v) => { if ($(id).textContent !== v) $(id).textContent = v; };
const money = (v) => "$" + Math.round(v).toLocaleString("en-US");

function updateTelemetry() {
  const sim = state.sim;
  const p = sim && sim.player;
  if (!p) return;
  const hp = Number(p.hp ?? 0), stamina = Number(p.stamina ?? 0);
  const done = sim.episode_done && sim.result;
  setText("tDecision", done ? (sim.result.alive ? (sim.result.delivered > 0 ? "Quota met" : "Ran out of time") : "Died") : describeAction(sim));
  setText("tHealth", `${Math.ceil(hp)}`);
  $("tHealthMeter").classList.toggle("low", hp < 40);
  setText("tStamina", `${Math.round(stamina * 40)}`);
  const loot = sim.loot || {}, w = sim.weapon;
  setText("tLoot", p.carrying ? lootName(loot.name) : "Empty hands");
  setText("tLootSub", p.carrying ? money(loot.carried_value) : "");
  setText("tHaul", money(sim.haul || 0));
  setText("tQuota", `/ ${money(sim.quota || 0)}`);
  setText("tWeapon", w ? w.name : "No weapon");
  setText("tWeaponSub", w ? `${w.uses} of ${w.max} uses${w.in_hand ? ", in hand" : ""}` : "");
}

/** Enemy state names from the game code, as words. */
function enemyWords(e) {
  if (e.stun > 0) return `Stunned ${e.stun.toFixed(1)} s`;
  const words = String(e.state || "").replace(/([a-z])([A-Z])/g, "$1 $2").toLowerCase();
  if (e.aiming) return "Attacking";
  return words ? words[0].toUpperCase() + words.slice(1) : (e.alerted ? "Hunting" : "Calm");
}

function updateEnemies() {
  const enemies = (state.sim && state.sim.enemies) || [], list = $("enemyList");
  const picked = state.inspectorOpen && state.selected && state.selected.kind === "enemy" ? state.selected.id : null;
  const kills = (state.sim && state.sim.kills) || [];
  setText("enemyCount", kills.length ? `${enemies.length}, ${kills.length} killed` : String(enemies.length));
  // Rows are reused, so bars move smoothly and keyboard focus survives.
  const rows = new Map([...list.children].map((li) => [li.dataset.id, li]));
  for (const e of enemies) {
    let li = rows.get(String(e.id));
    if (!li) {
      li = document.createElement("li");
      li.dataset.id = e.id;
      li.innerHTML = `<button type="button" data-id="${Number(e.id)}"><b>${esc(labelType(e.type))}</b><span class="num"></span>` +
        '<span class="st"></span><span class="num"></span><i class="meter"><i></i></i></button>';
      list.append(li);
    }
    rows.delete(String(e.id));
    const b = li.firstChild, [, dist, st, hp, meter] = b.children;
    b.className = e.stun > 0 ? "stunned" : e.alerted ? "alerted" : "";
    b.setAttribute("aria-pressed", String(e.id === picked));
    dist.textContent = `${Number(e.dist || 0).toFixed(0)} m`;
    st.textContent = enemyWords(e);
    hp.textContent = `${Math.max(0, e.hp ?? 0)} / ${e.max_hp || 1}`;
    meter.firstChild.style.transform = `scaleX(${Math.max(0, Math.min(1, (e.hp ?? 0) / (e.max_hp || 1)))})`;
  }
  for (const li of rows.values()) li.remove();
}

/** Each frame repeats the last seconds of events; keep the ones not seen yet. */
function collectEvents() {
  const sim = state.sim;
  if (!sim) return;
  if (sim.episode !== state.feedEpisode || sim.t < (state.feedT ?? 0)) {
    state.feedEpisode = sim.episode; state.feed = []; state.seen.clear(); state.feedDirty = true;
  }
  state.feedT = sim.t;
  for (const e of sim.events || []) {
    const key = [e.t, e.kind, e.x, e.z, e.v, e.how].join("|");
    if (state.seen.has(key)) continue;
    state.seen.add(key);
    renderer.addFx(e);
    const line = describeEvent(e);
    if (!line) continue;
    const last = state.feed[0];
    if (last && last.text === line.text) last.n += 1;
    else state.feed.unshift({ ...line, t: e.t, n: 1 });
    state.feedDirty = true;
  }
  state.feed.length = Math.min(state.feed.length, 30);
}

function updateFeed() {
  if (!state.feedDirty) return;
  state.feedDirty = false;
  const list = $("eventFeed"), lines = state.feed.slice(0, 7);
  const keep = new Set(lines.map((l) => l.li));
  for (const li of [...list.children]) if (!keep.has(li)) li.remove();
  lines.forEach((l, i) => {
    if (!l.li) { l.li = document.createElement("li"); l.li.className = l.tone; }
    l.li.textContent = l.text + (l.n > 1 ? ` (${l.n} times)` : "");
    l.li.style.opacity = 1 - i * 0.11;  // older lines step back
    if (list.children[i] !== l.li) list.insertBefore(l.li, list.children[i] || null);
  });
}

function updateTrainingInline() {
  const doc = state.statusDoc;
  if (!doc) {
    $("tRun").textContent = "no data";
    $("tRun").title = state.statusError || "";
    $("tVal").textContent = "—";
    $("tTest").textContent = "—";
    return;
  }
  const st = doc.status || {};
  const runName = (doc.run_dir || "").split("/").pop() || "—";
  $("tRun").textContent = runName.replace("server_", "");
  $("tRun").title = state.statusError ? `cached status: ${state.statusError}` : (doc.run_dir || "");
  $("tVal").textContent = fmt(st.best_eval_mean);
  const hasTest = st.test_eval_mean !== null && st.test_eval_mean !== undefined && Number.isFinite(Number(st.test_eval_mean));
  $("tTest").textContent = hasTest ? fmt(st.test_eval_mean) : "pending";
}

function updateEpisodeStatus() {
  const sim = state.sim;
  if (!sim || !sim.player) return;
  const late = ageSeconds(state.lastSimOk) > 4 ? ", feed is late" : "";
  const score = sim.episode_done && sim.result ? `, reward ${fmt(sim.result.reward, 2)}` : "";
  const ext = sim.extraction, far = ext ? `, ${Math.hypot(sim.player.x - ext[0], sim.player.z - ext[1]).toFixed(0)} m to extraction` : "";
  $("epStatus").innerHTML = `<b>${esc(labelScenario(sim.scenario))}</b>, round ${esc(sim.episode)}, ${Number(sim.t || 0).toFixed(0)} s${score || far}${late}`;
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
    setKv(kv, [["state", state.simError ? "feed unavailable" : "waiting for frame"]]);
    return;
  }
  const p = sim.player;
  const enemies = Array.isArray(sim.enemies) ? sim.enemies : [];
  if (state.selected && state.selected.kind === "enemy" && !enemies.some((e) => e.id === state.selected.id)) {
    state.selected = { kind: "agent" };
  }
  const sel = state.selected || { kind: "agent" };
  const kindTxt = sel.kind === "enemy" ? labelType(enemies.find((e) => e.id === sel.id).type) : sel.kind === "extraction" ? "Extraction" : "Robot";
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
      ["Option", mono(p.option || "—")],
      ["Speed", `${mono(Number(p.speed || 0).toFixed(2))} m/s`],
      ["Posture", esc(posture)],
      ["Carrying", p.carrying ? "Yes" : "No"],
      ["Position", `${mono(Number(p.x).toFixed(2))}, ${mono(Number(p.z).toFixed(2))} m`],
      ["Extraction distance", distExt === null ? "—" : `${mono(distExt.toFixed(1))} m`],
      ["Extraction state", mono(sim.extraction_state || "—")],
    ];
  } else if (sel.kind === "extraction") {
    rows = [
      ["State", mono(sim.extraction_state || "—")],
      ["Timer", sim.extraction_t ? `${mono(Number(sim.extraction_t).toFixed(1))} s` : "—"],
      ["Distance from robot", distExt === null ? "—" : `${mono(distExt.toFixed(1))} m`],
      ["Position", ext ? `${mono(Number(ext[0]).toFixed(2))}, ${mono(Number(ext[1]).toFixed(2))} m` : "—"],
    ];
  } else {
    const e = enemies.find((e) => e.id === sel.id);
    rows = [
      ["Game state", mono(e.state || "—")],
      ["Health", mono(`${Math.max(0, e.hp ?? 0)} / ${e.max_hp ?? "—"}`)],
      ["Stunned", e.stun > 0 ? `${mono(e.stun.toFixed(1))} s` : "No"],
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
    sel.innerHTML = '<option value="">All, in turn</option>' +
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
