import { fetchExperimentsData } from "./api.js";
import { labelScenario } from "./labels.js";

const $ = (id) => document.getElementById(id);
const SCENARIO_ORDER = [
  "trudge", "robe", "headman", "huntsman", "snatcher",
  "gnomes", "cleanup", "mixed", "hard_mix", "actual_map_roster",
];
const PROTOCOLS = {
  v2: "Approx enemy sim, fixed spawns; no held-out test split. Not comparable with later versions.",
  v3: "Ported enemy state machines, fixed spawns; no held-out test split. Not comparable with later versions.",
  v4: "Randomized real-NavMesh spawns, per-episode RNG, dropped-loot recovery, held-out test seeds 500000+ (eval_version 4).",
  v5: "44-feature perception schema v2, view cones, masked PPO + value net + GAE, randomized spawns, held-out test seeds 500000+ (eval_version 5).",
  v6: "v6 map-traversal task: start at a real valuable location (18-75 m walking route to real extraction), carry that valuable's value, real loot values; masked PPO + GAE, held-out test seeds 500000+ (eval_version 6).",
  v7: "v7: v6 map-traversal task (real valuable starts, real loot values) + actual per-tick movement speed in features/enemy context (stale-speed fix); masked PPO + GAE, held-out test seeds 500000+ (eval_version 7).",
  v8: "v8 multi-dump training: deterministic per-seed rotation across 8 real Desert map dumps (different nav/doors/extraction/loot layouts) + v7 traversal task/speed fixes; held-out eval dump kept separate; masked PPO + GAE, test seeds 500000+ (eval_version 8).",
  v9: "v9: v8 multi-dump rotation + loop fixes (cover-target commitment/hysteresis, passive far-enemy only CONTINUE mask, explicit timeout -0.5 reward); masked PPO + GAE, test seeds 500000+ (eval_version 9).",
  v10: "v10: 17 ported enemy SMs (added Animal, Reaper, Rugrat, Spewer, Apex Predator/Duck, Tick, Shadow Child, Peeper, Elsa big form, Oogly), unknown enemies fail safe, human-calibrated movement speeds, sound/noise + extraction convergence + loot steal/throw/explosion mechanics, 23 valid dumps split 18 train / 5 held-out; masked PPO + GAE, test seeds 500000+ (eval_version 10).",
  v11: "v11 realism + honest eval: Huntsman shot 100 (telemetry), removed invented walking noise (real extraction 20 m / impact investigate events), telemetry-calibrated enemy speeds + player speeds (walk 2.0/carry 2.0/sprint 4.9), Tick stolen-health cap 100, actual_map_roster spawns each dump's recorded enemies at recorded positions, rules baseline + survival-guarded best selection + held-out-dump test eval; masked PPO + GAE, test seeds 500000+ (eval_version 11).",
  v12: "v12: Snatcher safety mask (FLEE becomes MOVE_TO_COVER when cover is reachable; open-field FLEE only without cover), warm-start from v11 latest candidate (119,744 eps, val +0.445), 1.5 SE survival guard, rules baseline + held-out-dump test eval; masked PPO + GAE (eval_version 12).",
  v13: "v13: values read from the game itself (docs/PREFAB_VALUES.md): Huntsman is blind and hunts by sound (sprint heard at 25 m, walking at 5 m), footsteps make noise (sprint 5 m, walk 1 m, crouch silent), Trudge/Headman/Snatcher/Gnome hear noise, real sight/speed/damage per enemy (Robe 100, Oogly 4, Elsa 5), Robe speeds up while watched, Trudge/Robe no longer force FLEE; warm-start from v12 best; masked PPO + GAE (eval_version 13).",
  v14: "v14: movement options SNEAK, SPRINT, SLIDE, JUMP, TUMBLE and HIDE (crawl under furniture) from PlayerController, PlayerTumble and the player prefab; real stamina (4 s sprint, 20 s recharge); crawl/hop spots from each map's collider boxes; look-under enemies only look under for a crawling player; Cleanup Crew bomb corrected (3 m blast, no proximity fuse) and walking on near it allowed; warm-start from v13 best; masked PPO + GAE (eval_version 14).",
  v15: "v15: every enemy now runs its own game code. Added Gambit, Heart Hugger, Mentalist, Birthday Boy, Bowtie, Bangers, Hidden, Upscream, Virus, Chef, Headgrab, Loom and the real Bella (before, she used the Clown's code); Elsa and Oogly are full ports. Enemies can knock the player over, throw, drag and carry; hits of 25 or less cannot kill a player who has 6 to 20 health; older enemies roam as far as in the game (10-25 m, was 3-9 m); 14 scenarios plus a hard mix added; warm-start from v14 best; masked PPO + GAE (eval_version 15).",
  v16: "v16: hands and fighting. New options THROW_LOOT (throw what you carry at an enemy), SLAM (grab a stunned enemy and slam it) and WEAPON (use the weapon in the inventory); every enemy has its real health and can be killed; half of the episodes start with one of 8 weapons. Robe's look-under attack corrected to 50 damage and a 2 s knock-down (was 100). Warm-start from v15 best; masked PPO + GAE (eval_version 16).",
  v17: "v17: a whole round instead of one walk. The player starts at the truck with empty hands, fetches loot and brings it to extraction until the quota is met (28% of the map value, as on level 1); enemies killed drop their orb; the level_5 scenario rolls three enemies with the game's own curves and counts four times. Straight paths, the player's real speed build-up and the live bot's rule for where to run replace grid steps and running into corners. Warm-start from v16 best; masked PPO + GAE (eval_version 17).",
  v18: "v18: throwing loot is switched off and weak loot breaks. Simulated throws hit 92% of the time and made about half of all kills, while none of 117 enemy injuries in 87 minutes of recorded play came from thrown loot; throwing returns once real aim has been measured. Orbs, diamonds and other weak loot now break completely in a hard knock, as in the game (before, an orb lost about 20%). The start policy is the v17 robot retrained without throwing: on maps it never trained on, it survives 41% of Level 5 rounds against 31% before (400 rounds each, same seeds). Masked PPO + GAE (eval_version 18).",
};

function esc(v) {
  return String(v ?? "—").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
}
function fmt(v, digits = 3) {
  if (v === null || v === undefined || !Number.isFinite(Number(v))) return "—";
  const n = Number(v);
  return (n >= 0 ? "+" : "") + n.toFixed(digits);
}
function pct(v) {
  if (v === null || v === undefined || !Number.isFinite(Number(v))) return "—";
  return (Number(v) * 100).toFixed(1).replace(/\.0$/, "") + "%";
}
function usd(v) {
  if (v === null || v === undefined || !Number.isFinite(Number(v))) return "—";
  return "$" + Math.round(Number(v)).toLocaleString();
}
function protoFor(v) { return PROTOCOLS[v] || "Evaluation protocol not recorded for this version."; }
function formatTs(raw) {
  if (!raw) return "—";
  return String(raw).replace("T", " ").replace(/([+-]\d\d:\d\d|Z)$/, "");
}
function countRatio(v, n) {
  if (v === null || v === undefined || !Number.isFinite(Number(v))) return { p: null, k: null };
  const p = Number(v);
  const k = n && Number.isFinite(Number(n)) ? Math.max(0, Math.min(Number(n), Math.round(p * Number(n)))) : null;
  return { p, k };
}

export function wilson(k, n, z = 1.96) {
  if (!n || !Number.isFinite(n) || n <= 0 || k === null || !Number.isFinite(k)) return null;
  const p = k / n;
  const den = 1 + (z * z) / n;
  const centre = (p + (z * z) / (2 * n)) / den;
  const half = (z * Math.sqrt((p * (1 - p)) / n + (z * z) / (4 * n * n))) / den;
  return [Math.max(0, centre - half), Math.min(1, centre + half)];
}

function rateCell(v, n) {
  const { p, k } = countRatio(v, n);
  if (p === null) return "—";
  if (!n || k === null) return `${pct(p)}<div class="small">sample size not reported</div>`;
  const ci = wilson(k, n);
  return `${pct(p)} (${k}/${n})` + (ci ? `<div class="small">95% CI ${pct(ci[0])}–${pct(ci[1])}</div>` : "");
}

function renderError(err) {
  $("dataMeta").textContent = "Experiment data unavailable";
  $("dataAsOf").textContent = "Desert";
  const dot = $("dataStatusDot");
  dot.className = "dot off";
  $("dataStatusText").textContent = "Offline";
  const box = $("dataError");
  box.style.display = "block";
  box.innerHTML = `<b>Experiment data could not be loaded.</b> ${esc(err.message)}<br>` +
    `Generate it with <code>python tools/make_progress_page.py --fetch</code>; the page does not substitute zeros or placeholder metrics.`;
  for (const id of ["summaryGrid", "evalChart", "historyTable", "scenarioTables", "liveContent", "methodologyContent", "environmentContent", "diagContent", "devLog"]) {
    const el = $(id);
    if (el) el.innerHTML = '<div class="empty">Unavailable — experiment data file could not be loaded.</div>';
  }
  $("limitationsList").innerHTML = "<li>Unavailable — data file could not be loaded.</li>";
  $("summaryNote").textContent = "";
  $("protocolNote").textContent = "";
  $("historyNote").textContent = "";
  $("scenarioMeta").textContent = "";
  $("pageFooter").textContent = "";
}

function summaryCells(data, st, statusOk) {
  if (!st) {
    return `
      <div class="summary-cell"><div class="k">run</div><div class="v muted">Unavailable</div><div class="s">live status not available</div></div>
      <div class="summary-cell"><div class="k">best validation</div><div class="v muted">Unavailable</div><div class="s">not shown as zero</div></div>
      <div class="summary-cell"><div class="k">held-out test</div><div class="v muted">Unavailable</div><div class="s">not shown as pending or zero</div></div>
      <div class="summary-cell"><div class="k">episodes / batches</div><div class="v muted">Unavailable</div><div class="s">status endpoint unreachable</div></div>`;
  }
  const runName = data.status && data.status.run_dir ? data.status.run_dir.split("/").pop() : "—";
  const worker = data.status && data.status.worker_running ? "worker online" : "worker offline";
  const restarts = data.status && data.status.worker_restarts !== undefined ? ` · restarts ${data.status.worker_restarts}` : "";
  const n = st.eval_episodes;
  const valSeeds = st.eval_seed_base !== undefined && st.eval_seed_base !== null ? `${st.eval_seed_base}+` : "not reported";
  const testSeeds = st.test_seed_base !== undefined && st.test_seed_base !== null ? `${st.test_seed_base}+` : "not reported";
  const hasTest = st.test_eval_mean !== null && st.test_eval_mean !== undefined && Number.isFinite(Number(st.test_eval_mean));
  const elapsedH = Number.isFinite(Number(st.elapsed_s)) ? (Number(st.elapsed_s) / 3600).toFixed(2) + " h" : "—";
  const eps = st.episodes !== undefined && st.episodes !== null ? Number(st.episodes).toLocaleString() : "—";
  const batches = st.batches !== undefined && st.batches !== null ? Number(st.batches).toLocaleString() : "—";
  return `
    <div class="summary-cell"><div class="k">run</div><div class="v">${esc(runName)}</div><div class="s">${esc(worker)}${esc(restarts)}${statusOk ? "" : " · cached"}</div></div>
    <div class="summary-cell"><div class="k">evaluation version</div><div class="v">${esc(st.eval_version ?? "—")}</div><div class="s">${esc(n ?? "—")} episodes / scenario</div></div>
    <div class="summary-cell"><div class="k">base BC validation reward</div><div class="v">${fmt(st.base_eval_mean)}</div><div class="s">28-feature BC policy zero-padded to schema v2</div></div>
    <div class="summary-cell"><div class="k">best validation reward</div><div class="v good">${fmt(st.best_eval_mean)}</div><div class="s">selected on validation seeds ${esc(valSeeds)}</div></div>
    <div class="summary-cell"><div class="k">last validation reward</div><div class="v">${fmt(st.last_eval_mean)}</div><div class="s">updated ${esc(formatTs(st.updated))}</div></div>
    <div class="summary-cell"><div class="k">held-out test reward</div><div class="v ${hasTest ? "good" : "muted"}">${hasTest ? fmt(st.test_eval_mean) : "Pending"}</div><div class="s">seeds ${esc(testSeeds)} · not used for selection</div></div>
    <div class="summary-cell"><div class="k">episodes / batches</div><div class="v">${eps} / ${batches}</div><div class="s">elapsed ${esc(elapsedH)}</div></div>
    <div class="summary-cell"><div class="k">training reward (EMA)</div><div class="v">${fmt(st.train_reward_ema)}</div><div class="s">batch mean reward</div></div>`;
}

function renderChart(st) {
  const chart = $("evalChart");
  const legend = $("evalChartLegend");
  const note = $("evalChartNote");
  if (!st) {
    chart.innerHTML = '<div class="empty">Live status unavailable; no current-run evaluation checkpoints to plot.</div>';
    legend.innerHTML = "";
    note.textContent = "";
    return;
  }
  const hist = (Array.isArray(st.eval_history) ? st.eval_history : [])
    .filter((p) => p && Number.isFinite(Number(p.episodes)) && Number.isFinite(Number(p.val)))
    .slice()
    .sort((a, b) => Number(a.episodes) - Number(b.episodes));
  if (!hist.length) {
    chart.innerHTML = '<div class="empty">No per-evaluation checkpoints recorded for this run yet. Checkpoints are appended after each evaluation round.</div>';
    legend.innerHTML = "";
    note.textContent = `Current run only (eval_version ${st.eval_version ?? "—"}). Different evaluation versions are kept separate and are not connected into one curve.`;
    return;
  }
  const W = 920, H = 250, ml = 54, mr = 18, mt = 14, mb = 40;
  const xs = hist.map((p) => Number(p.episodes));
  const vals = hist.map((p) => Number(p.val));
  const tests = hist.filter((p) => p.test !== null && p.test !== undefined && Number.isFinite(Number(p.test)));
  let xmin = Math.min(...xs), xmax = Math.max(...xs);
  if (xmin === xmax) { xmin -= 1000; xmax += 1000; }
  const yPool = vals.concat(tests.map((p) => Number(p.test)));
  let ymin = Math.min(...yPool), ymax = Math.max(...yPool);
  const padY = Math.max(0.15, (ymax - ymin) * 0.15);
  ymin -= padY; ymax += padY;
  const X = (v) => ml + ((v - xmin) / (xmax - xmin)) * (W - ml - mr);
  const Y = (v) => mt + ((ymax - v) / (ymax - ymin)) * (H - mt - mb);
  const parts = [];
  for (let i = 0; i <= 4; i++) {
    const v = ymin + ((ymax - ymin) * i) / 4;
    const y = Y(v);
    parts.push(`<line x1="${ml}" y1="${y.toFixed(1)}" x2="${W - mr}" y2="${y.toFixed(1)}" stroke="#2c3543" stroke-width="1"/>`);
    parts.push(`<text x="${ml - 7}" y="${(y + 4).toFixed(1)}" text-anchor="end" fill="#a0abba" font-size="11">${fmt(v, 2)}</text>`);
  }
  for (let i = 0; i <= 4; i++) {
    const v = xmin + ((xmax - xmin) * i) / 4;
    const x = X(v);
    parts.push(`<line x1="${x.toFixed(1)}" y1="${mt}" x2="${x.toFixed(1)}" y2="${H - mb}" stroke="#222a36" stroke-width="1"/>`);
    parts.push(`<text x="${x.toFixed(1)}" y="${H - mb + 16}" text-anchor="middle" fill="#a0abba" font-size="11">${Math.round(v).toLocaleString()}</text>`);
  }
  parts.push(`<text x="${ml}" y="${H - 6}" fill="#8692a3" font-size="11">training episodes</text>`);
  const path = hist.map((p, i) => `${i === 0 ? "M" : "L"}${X(Number(p.episodes)).toFixed(1)},${Y(Number(p.val)).toFixed(1)}`).join(" ");
  if (hist.length > 1) {
    parts.push(`<path d="${path}" fill="none" stroke="#5fd6a0" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>`);
  }
  for (const p of hist) {
    const x = X(Number(p.episodes)).toFixed(1), y = Y(Number(p.val)).toFixed(1);
    parts.push(`<circle cx="${x}" cy="${y}" r="3" fill="#161b24" stroke="#5fd6a0" stroke-width="2"><title>validation batch ${esc(p.batch ?? "?")} · episodes ${Number(p.episodes).toLocaleString()} · reward ${fmt(p.val)}</title></circle>`);
  }
  for (const p of tests) {
    const x = X(Number(p.episodes)).toFixed(1), y = Y(Number(p.test)).toFixed(1);
    parts.push(`<circle cx="${x}" cy="${y}" r="4.2" fill="#161b24" stroke="#f2c14e" stroke-width="2"><title>held-out test batch ${esc(p.batch ?? "?")} · episodes ${Number(p.episodes).toLocaleString()} · reward ${fmt(p.test)}</title></circle>`);
  }
  chart.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Validation reward and held-out test reward against training episodes for the current run">${parts.join("")}</svg>`;
  legend.innerHTML = '<span><i style="background:#5fd6a0"></i>validation reward (connected line)</span>' +
    '<span><i style="background:#f2c14e"></i>held-out test reward (discrete points, not connected)</span>';
  note.textContent = `x-axis: training episodes on a linear scale. ${hist.length} validation checkpoint(s); ${tests.length} held-out test checkpoint(s) present. Missing test points are not interpolated. Only the current run (eval_version ${st.eval_version ?? "—"}) is plotted; versions are not combined.`;
}

function renderHistory(history) {
  const note = $("historyNote");
  note.innerHTML = "<b>Evaluation definitions differ by version.</b> This table lists recorded snapshots; it is not a continuous comparable series. " +
    "Older entries lack sample size and seed metadata. v4 added randomized real spawns/RNG and a held-out test split; v5 changed perception to 44 features and training to masked PPO + GAE.";
  const rows = Array.isArray(history) ? history.slice() : [];
  if (!rows.length) {
    $("historyTable").innerHTML = '<div class="empty">No experiment history recorded.</div>';
    return;
  }
  const body = rows.map((e) => {
    const v = e.version || "—";
    const evalN = e.eval_episodes !== undefined && e.eval_episodes !== null ? e.eval_episodes : "not recorded";
    const seeds = e.val_seed_base !== undefined && e.val_seed_base !== null ? `${e.val_seed_base}+` : "not recorded";
    return `<tr>
      <td class="mono" title="${esc(e.ts || "")}">${esc(formatTs(e.ts))}</td>
      <td class="mono">${esc(v)}</td>
      <td style="white-space:normal;max-width:190px">${esc(e.run || e.label || "—")}</td>
      <td style="white-space:normal;text-align:left;min-width:200px">${esc(e.protocol || protoFor(v))}</td>
      <td class="mono">${fmt(e.base)}</td>
      <td class="mono">${fmt(e.best)}</td>
      <td class="mono">${e.test === null || e.test === undefined ? "—" : fmt(e.test)}</td>
      <td class="mono">${e.episodes !== undefined && e.episodes !== null ? Number(e.episodes).toLocaleString() : "—"}<div class="small">${esc(evalN)} / scenario · seeds ${esc(seeds)}</div></td>
    </tr>`;
  }).join("");
  $("historyTable").innerHTML = `<table>
    <thead><tr>
      <th>Recorded</th><th>Version</th><th>Run / label</th><th style="text-align:left">Evaluation protocol</th>
      <th>Base BC</th><th>Best validation</th><th>Held-out test</th><th>Episodes / eval n / seeds</th>
    </tr></thead><tbody>${body}</tbody></table>`;
}

function scenarioTable(title, ev, n, seedBase, kind) {
  if (!ev || !Object.keys(ev).length) {
    return `<h3>${esc(title)}</h3><div class="notice">No ${esc(kind)} evaluation recorded for the current run.</div>`;
  }
  const names = SCENARIO_ORDER.filter((k) => ev[k]).concat(Object.keys(ev).filter((k) => !SCENARIO_ORDER.includes(k)));
  const seedTxt = seedBase !== undefined && seedBase !== null ? `${seedBase}+` : "not reported";
  const rows = names.map((k) => {
    const v = ev[k];
    return `<tr>
      <td>${esc(labelScenario(k))}</td>
      <td class="mono">${rateCell(v.survival, n)}</td>
      <td class="mono">${rateCell(v.delivered, n)}</td>
      <td class="mono">${fmt(v.reward, 2)}</td>
      <td class="mono">${v.avg_hp === null || v.avg_hp === undefined ? "—" : Number(v.avg_hp).toFixed(1)}</td>
    </tr>`;
  }).join("");
  const scored = names.filter((k) => Number(ev[k].survival || 0) >= 1 && Number(ev[k].delivered || 0) >= 1).length;
  return `<h3>${esc(title)}</h3>
    <div class="small" style="margin-bottom:5px">Seeds ${esc(seedTxt)} · ${esc(n ?? "sample size not reported")} episodes per scenario · ${scored}/${names.length} scenarios at 100% survival and delivery</div>
    <div class="table-wrap"><table>
      <thead><tr>
        <th>Scenario</th><th>Survival (95% CI)</th><th>Delivery (95% CI)</th><th>Reward</th><th>Avg HP</th>
      </tr></thead><tbody>${rows}</tbody></table></div>`;
}

function renderScenarios(st) {
  if (!st) {
    $("scenarioMeta").textContent = "Live status unavailable; scenario evaluation is not shown.";
    $("scenarioTables").innerHTML = '<div class="notice">Status endpoint unavailable at generation time. No scenario evaluation is fabricated or displayed as zero.</div>';
    return;
  }
  const n = st.eval_episodes;
  $("scenarioMeta").textContent =
    `Validation and held-out test are separate evaluations. Survival and delivery are reported separately with Wilson 95% confidence intervals computed from the reported rate and sample size.` +
    (n !== undefined && n !== null ? ` Each scenario uses ${n} episodes per evaluation.` : " Sample size per scenario was not reported.");
  let html = scenarioTable("Validation", st.eval, n, st.eval_seed_base, "validation");
  const testEv = st.test_eval;
  if (testEv && Object.keys(testEv).length) {
    html += scenarioTable("Held-out test", testEv, n, st.test_seed_base, "held-out test");
  } else {
    const seedTxt = st.test_seed_base !== undefined && st.test_seed_base !== null ? `${st.test_seed_base}+` : "not reported";
    html += `<h3>Held-out test</h3><div class="notice">Held-out test evaluation pending. Test seeds (${esc(seedTxt)}) are reported separately and are not used for checkpoint selection.</div>`;
  }
  $("scenarioTables").innerHTML = html;
}

function renderLive(lb) {
  const el = $("liveContent");
  if (!lb || !lb.available) {
    const reason = lb && lb.reason ? lb.reason : "no live-game data supplied";
    el.innerHTML = `<div class="notice warn"><b>Live-game log unavailable at generation time.</b> ${esc(reason)}. Round statistics are not shown as zero.</div>`;
    return;
  }
  const sr = lb.reasons || {};
  const last = lb.last20 || {};
  el.innerHTML = `
    <div class="notice" style="margin-bottom:10px">${esc(lb.rounds)} live-bot rounds recorded from <code>${esc(lb.source || "improve_log.md")}</code>. The live experiment is paused. ${esc(lb.note || "")}</div>
    <div class="summary-grid" style="margin-bottom:10px">
      <div class="summary-cell"><div class="k">rounds</div><div class="v">${lb.rounds}</div><div class="s">recorded live-game trials</div></div>
      <div class="summary-cell"><div class="k">full completions</div><div class="v">${lb.completed}</div><div class="s">${pct(lb.completion_rate)} completion rate</div></div>
      <div class="summary-cell"><div class="k">deaths</div><div class="v">${sr.death ?? "—"}</div><div class="s">${pct(sr.death_rate)} of rounds</div></div>
      <div class="summary-cell"><div class="k">timeouts</div><div class="v">${sr.timeout ?? "—"}</div><div class="s">${pct(sr.timeout_rate)} of rounds</div></div>
      <div class="summary-cell"><div class="k">median haul</div><div class="v">${usd(lb.median)}</div><div class="s">best round ${usd(lb.best)} (single maximum)</div></div>
      <div class="summary-cell"><div class="k">mean haul</div><div class="v">${usd(lb.mean)}</div><div class="s">all rounds, USD</div></div>
      <div class="summary-cell"><div class="k">zero-value rounds</div><div class="v">${lb.zero}</div><div class="s">${pct(lb.zero_rate)} of rounds</div></div>
      <div class="summary-cell"><div class="k">last 20 rounds</div><div class="v">${usd(last.mean)}</div><div class="s">mean · median ${usd(last.median)} · zero ${last.zero ?? "—"}</div></div>
    </div>
    <div class="two-col">
      <div class="panel">
        <h3 style="margin-top:0">Haul distribution (USD)</h3>
        ${renderHistogram(lb.buckets || [], lb.rounds)}
      </div>
      <div class="panel">
        <h3 style="margin-top:0">Outcome rates</h3>
        <table>
          <thead><tr><th>Outcome</th><th>Count</th><th>Rate</th></tr></thead>
          <tbody>
            <tr><td>Extraction reached</td><td class="mono">${lb.extraction_reached}</td><td class="mono">${pct(lb.extraction_reached / lb.rounds)}</td></tr>
            <tr><td>Full completion</td><td class="mono">${lb.completed}</td><td class="mono">${pct(lb.completion_rate)}</td></tr>
            <tr><td>Death</td><td class="mono">${sr.death ?? "—"}</td><td class="mono">${pct(sr.death_rate)}</td></tr>
            <tr><td>Timeout</td><td class="mono">${sr.timeout ?? "—"}</td><td class="mono">${pct(sr.timeout_rate)}</td></tr>
          </tbody>
        </table>
        <p class="small" style="margin:8px 0 0">Live Game rounds are from the old live policy, not the simulator candidate shown on the Simulation page.</p>
      </div>
    </div>`;
}

function renderHistogram(buckets, total) {
  if (!buckets.length) return '<div class="empty">No distribution data.</div>';
  const maxCount = Math.max(1, ...buckets.map((b) => Number(b.count || 0)));
  return buckets.map((b) => {
    const count = Number(b.count || 0);
    const share = total ? Math.round((count / total) * 100) : null;
    return `<div class="hist-row">
      <span>${esc(b.label)}</span>
      <span class="hist-track"><i style="width:${(count / maxCount) * 100}%"></i></span>
      <span class="n" title="${share === null ? "" : share + "% of rounds"}">${count}</span>
    </div>`;
  }).join("");
}

function renderDiagnostics(data) {
  const doc = data && data.status ? data.status : null;
  const el = $("diagContent");
  if (!el) return;
  if (!doc) {
    el.innerHTML = '<div class="notice">Status endpoint unavailable at generation time; worker diagnostics are not shown.</div>';
    return;
  }
  const st = doc.status || {};
  const cells = [
    ["worker pid", doc.worker_pid ?? "—"],
    ["worker restarts", doc.worker_restarts ?? "—"],
    ["showcase pid", doc.showcase_pid ?? "—"],
    ["showcase restarts", doc.showcase_restarts ?? "—"],
    ["server time", doc.server_time ? new Date(doc.server_time * 1000).toLocaleTimeString() : "—"],
    ["eval version", st.eval_version ?? "—"],
    ["run dir", (doc.run_dir || "—").split("/").pop()],
  ];
  const wl = doc.worker_log_tail && doc.worker_log_tail.trim() ? doc.worker_log_tail : "No worker log output available.";
  const sl = doc.showcase_log_tail && doc.showcase_log_tail.trim() ? doc.showcase_log_tail : "No showcase log output available.";
  el.innerHTML = `<div class="diag-grid">${cells.map(([k, v]) => `<span>${esc(k)}: <b>${esc(v)}</b></span>`).join("")}</div>` +
    `<div class="log-label">RL worker log tail</div><pre class="log">${esc(wl)}</pre>` +
    `<div class="log-label">Showcase worker log tail</div><pre class="log">${esc(sl)}</pre>`;
}

function renderMethodology() {
  $("methodologyContent").innerHTML = `<dl class="method-grid">
    <dt>Simulator</dt><dd>2D recreation of the R.E.P.O. Desert NavMesh dump on a 0.5 m grid. Enemy state machines and EnemyVision are ported from decompiled C#. Starting in eval_version 6, each episode starts at a real valuable location from the dump (18-75 m walking route to the recorded extraction point), carrying that valuable's real value; enemy spawns are randomized from real NavMesh candidates with per-episode RNG; dropped loot becomes a world object that can be re-grabbed. Eval_version 7 computes actual per-tick player speed from displacement (fixing stale speed after crouch/loot recovery). Eval_version 8 trains across 8 real Desert dumps with different nav/door/extraction/loot snapshots (per-seed deterministic rotation) to address overfitting seen on the alternate-dump gate check. Eval_version 9 adds loop fixes: MOVE_TO_COVER commits to a target until reached (0.8s dwell), passive unaware far enemies only allow CONTINUE, and timeout/no-delivery gets a -0.5 penalty. Eval_version 10 adds 10 more ported enemy state machines (17 total; enemy coverage by telemetry instances ~94%), fail-safe unknown-enemy mapping, human-calibrated player speeds, dropped-loot steal/throw and explosion damage, and an audited 27-dump split (4 partial dumps rejected; 18 train / 5 held-out dumps). Eval_version 11 is a realism + honesty pass from a concrete trace audit (docs/REALISM_EXAMPLES.md): Huntsman shot damage 100 from telemetry, invented walking noise removed (real extraction 20 m and loot-impact investigate events only), enemy/player speeds calibrated (walk 2.0 / carry 2.0 / sprint 4.9 m/s), Tick stolen-health cap 100, actual_map_roster spawns each dump's recorded enemies at recorded positions. Eval_version 12 adds a Snatcher safety-mask rule (FLEE becomes MOVE_TO_COVER when cover is reachable; FLEE only when no cover exists), warm-starts from the v11 latest candidate, and uses a 1.5 SE survival guard. Eval_version 17 plays whole rounds: from the truck with empty hands, fetching loot until the quota is met, with the game's spawn curves, enemy orbs, straight walking paths and the player's real speed build-up. Mechanics vetoes remain as a safety mask over policy options.</dd>
    <dt>Policy</dt><dd>44-feature perception schema v2: danger-prioritized primary threat, second-threat features, time-since-seen, attack phase/aiming, extraction and loot state, and enemy facing/view-cone features. Five discrete options: CONTINUE, CROUCH_FREEZE, MOVE_TO_COVER, FLEE, GRAB_THROW. Invalid actions are masked before sampling.</dd>
    <dt>Training</dt><dd>Masked PPO with a value network, GAE (gamma 0.99, lambda 0.95), clip 0.2, KL early-stop target 0.02, entropy bonus and an anchor to the initial BC policy. Checkpoints resume from disk; evaluation above the rollback threshold reverts to the best validation checkpoint. Start policy is the 28-feature behaviour-cloning network zero-padded to 44 features.</dd>
    <dt>Evaluation</dt><dd>Deterministic fixed-seed evaluation per scenario. Validation seeds use base 9100+; held-out test seeds use base 500000+ (reported, never used for choosing the best checkpoint). Best checkpoint is chosen by validation reward only. Reward is shaped outcome: extraction alive awards 2× delivered/episode loot value, partial credit for starting extraction, penalties for death, HP loss and time. Since eval_version 17: extracting with the quota met gives +2; running out of time gives between -0.5 and +0.5 and dying between -1.5 and -1, depending on the share of the quota brought in. Best-checkpoint selection in v11 also requires a per-scenario survival guard vs BC and Rules, and periodic test evaluation runs on the 5 held-out dumps; the 1000-episode held-out gate remains the promotion criterion. eval_version 6 changed the task start/route, v7 fixed player-speed features, v8 changed map-dump sampling, v9 fixed decision chattering, v10 changed mechanics/enemy roster/map split, and v11 fixed realism/eval issues, and every version since changed the rules again, so v6–v17 scores are not comparable with earlier versions or each other.</dd>
    <dt>REINFORCE vs PPO</dt><dd>The project originally described the trainer as REINFORCE in older docs and iterations. Starting with eval_version 5 (commit 8cda8e2) the trainer is masked PPO with value network and GAE. Any remaining REINFORCE wording in old notes refers to pre-v5 training; it is not used for current results.</dd>
    <dt>Live integration</dt><dd>Simulator candidates are not promoted automatically. Live RepoBot still uses its existing policy; the live C# adapter accepts the 28-feature v1 schema. Porting the 44-feature schema, replaying real logs, shadow mode and per-enemy canary gating are required before any live replacement.</dd>
  </dl>`;
}

function renderEnvironment(env) {
  if (!Array.isArray(env) || !env.length) {
    $("environmentContent").innerHTML = '<div class="notice">Environment coverage data unavailable.</div>';
    return;
  }
  const rows = env.map((e) => `<tr>
    <td style="text-align:left">${esc(e.system)}</td>
    <td style="text-align:left;white-space:normal"><code>${esc(e.source)}</code></td>
    <td style="text-align:left;white-space:normal">${esc(e.fidelity)}</td>
  </tr>`).join("");
  $("environmentContent").innerHTML = `<div class="table-wrap"><table>
    <thead><tr><th style="text-align:left">System</th><th style="text-align:left">Game code</th><th style="text-align:left">How exact it is</th></tr></thead>
    <tbody>${rows}</tbody></table></div>`;
}

function renderLimitations(items) {
  if (!Array.isArray(items) || !items.length) {
    $("limitationsList").innerHTML = "<li>Limitations data unavailable.</li>";
    return;
  }
  $("limitationsList").innerHTML = items.map((t) => `<li>${esc(t)}</li>`).join("");
}

function renderDevLog(commits) {
  const head = '<p class="small" style="margin:0 0 8px">Recent repository commits. Detailed notes are kept in repository documentation: <code>HANDOFF.md</code>, <code>docs/HOURLY_LOG.md</code>, <code>CLAUDE_CONSULTATIONS.md</code>.</p>';
  if (!Array.isArray(commits) || !commits.length) {
    $("devLog").innerHTML = head + '<div class="empty">Git history unavailable at generation time.</div>';
    return;
  }
  const rows = commits.map((c) => `<tr>
    <td class="mono" title="${esc(c.date || "")}">${esc(formatTs(c.date))}</td>
    <td class="mono">${esc(c.hash)}</td>
    <td style="text-align:left;white-space:normal">${esc(c.subject)}</td>
  </tr>`).join("");
  $("devLog").innerHTML = head + `<div class="table-wrap"><table>
    <thead><tr><th>Date</th><th>Commit</th><th style="text-align:left">Subject</th></tr></thead>
    <tbody>${rows}</tbody></table></div>`;
}

function render(data) {
  const st = data.status && data.status.status ? data.status.status : null;
  const statusOk = !!data.status_ok && !!st;
  const dot = $("dataStatusDot");
  dot.className = "dot " + (statusOk ? "on" : (st ? "warn" : "off"));
  $("dataStatusText").textContent = statusOk ? "Online" : (st ? "Cached" : "Offline");
  $("dataAsOf").textContent = "Desert";
  $("dataAsOf").title = `data generated ${formatTs(data.generated_at)}`;
  $("dataMeta").textContent =
    `Data generated ${formatTs(data.generated_at)}` +
    (data.status_fetched_at ? ` · live status fetched ${formatTs(data.status_fetched_at)}` : " · live status never fetched") +
    ` · source /api/experiments_data`;

  const errBox = $("dataError");
  errBox.style.display = "none";
  const stale = $("staleNotice");
  if (!data.status_ok) {
    stale.style.display = "block";
    if (st) {
      stale.innerHTML = `<b>Live status fetch did not succeed at generation time.</b> ${esc(data.status_error || "unknown error")}. ` +
        `Showing cached status captured ${esc(formatTs(data.status_fetched_at || data.generated_at))}.`;
    } else {
      stale.innerHTML = `<b>Live status unavailable at generation time.</b> ${esc(data.status_error || "unknown error")}. ` +
        "Current-run metrics are shown as unavailable rather than zero or fresh.";
    }
  } else {
    stale.style.display = "none";
  }

  $("summaryGrid").innerHTML = summaryCells(data, st, statusOk);
  $("summaryNote").textContent = st
    ? `Best validation reward is selected on validation seeds only; held-out test reward is reported separately and never used for checkpoint selection. ${st.eval_version ? `Current eval protocol: eval_version ${st.eval_version}.` : ""}`
    : "No current-run metrics available.";

  $("protocolNote").innerHTML =
    "<b>Comparability:</b> scores are only directly comparable within the same evaluation version. " +
    "v4 introduced randomized real spawns/RNG, dropped-loot recovery and held-out test seeds; v5 changed perception to 44 features and training to masked PPO + GAE. " +
    "The chart below plots only the current run; history is shown as a table rather than one continuous cross-version curve.";

  renderChart(st);
  renderHistory(data.history || []);
  renderScenarios(st);
  renderLive(data.live_bot);
  renderMethodology();
  renderEnvironment(data.environment);
  renderLimitations(data.limitations);
  renderDiagnostics(data);
  renderDevLog(data.recent_commits);
  $("pageFooter").textContent =
    `Data generated by tools/make_progress_page.py at ${data.generated_at}. ` +
    "Sources: docs/progress_history.json, docs/experiments_data.json, live status API, local live-game log. " +
    "Simulator metrics and live-game trial values come from different environments and are not directly comparable.";
}

async function init() {
  try {
    const data = await fetchExperimentsData();
    render(data);
    // The sections were empty when the browser first followed the #link.
    if (location.hash) document.getElementById(location.hash.slice(1))?.scrollIntoView({ behavior: "instant" });
  } catch (err) {
    renderError(err);
  }
}

init();
