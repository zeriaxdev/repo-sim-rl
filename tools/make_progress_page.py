#!/usr/bin/env python3
"""Build the RepoBot RL Lab progress showcase (self-contained HTML + history JSON).

Usage:
  python tools/make_progress_page.py            # render from docs/progress_history.json + local live-bot log
  python tools/make_progress_page.py --fetch    # also fetch current DollarDeploy /api/status and append a snapshot
"""
from __future__ import annotations
import argparse, datetime as dt, html, json, os, re, statistics, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
HIST = DOCS / "progress_history.json"
OUT = DOCS / "showcase.html"
LIVE_BOT_LOG = Path.home() / "src" / "repo-telemetry" / "data" / "improve_log.md"
API = "https://reposim.s8u5a990.dollardeploy.app/api/status"

SEED_HISTORY = [
    {"ts": "2026-12-23T22:30:00+02:00", "version": "v2", "label": "v2 base", "base": 0.3000, "best": 0.3000, "test": None, "episodes": 0},
    {"ts": "2026-12-23T23:55:00+02:00", "version": "v2", "label": "v2 best (approx lab)", "base": 0.3000, "best": 0.5832, "test": None, "episodes": 183360},
    {"ts": "2026-12-24T00:55:00+02:00", "version": "v3", "label": "v3 base · ported SMs", "base": 0.6722, "best": 0.6722, "test": None, "episodes": 0},
    {"ts": "2026-12-24T01:02:00+02:00", "version": "v3", "label": "v3 best", "base": 0.6722, "best": 1.3172, "test": None, "episodes": 8000},
    {"ts": "2026-12-24T01:07:00+02:00", "version": "v4", "label": "v4 base · random spawns + loot recovery", "base": 1.3147, "best": 1.3147, "test": None, "episodes": 0},
    {"ts": "2026-12-24T01:25:00+02:00", "version": "v4", "label": "v4 best · first test eval", "base": 1.3147, "best": 1.5870, "test": 1.5059, "episodes": 30720},
    {"ts": "2026-12-24T01:27:00+02:00", "version": "v5", "label": "v5 base · 44 features + PPO/GAE", "base": 1.5271, "best": 1.5271, "test": None, "episodes": 0},
]

SCENARIO_ORDER = ["trudge", "robe", "headman", "huntsman", "snatcher", "gnomes", "cleanup", "mixed", "hard_mix", "actual_map_roster"]
ENEMIES = [
    ("Trudge", "EnemySlowWalker", "1:1 timers/states"),
    ("Gnome", "EnemyGnome", "1:1 timers/states"),
    ("Robe", "EnemyRobe", "1:1 timers/states"),
    ("Headman", "EnemyState* + HeadController", "1:1 transitions"),
    ("Huntsman", "EnemyHunter", "aim/shoot/leave timings"),
    ("Snatcher", "EnemySnatcher", "core states + punch/kick/tongue"),
    ("Cleanup Crew", "EnemyBombThrower + Head", "throw/flight/explode timings"),
    ("Clown / Beamer", "EnemyBeamer", "laser tell/sweep/recover"),
    ("Extraction", "ExtractionPoint", "warning 3s → extract 5s"),
    ("Shared Vision", "EnemyVision", "0.25s ticks · 4/10 sightings"),
]


def load_history():
    if HIST.exists():
        try:
            h = json.loads(HIST.read_text())
            if isinstance(h, list) and h:
                return h
        except Exception:
            pass
    return [dict(x) for x in SEED_HISTORY]


def fetch_status():
    req = urllib.request.Request(API, headers={"User-Agent": "repo-sim-progress/1.0"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode())


def append_snapshot(hist, doc):
    st = doc.get("status") or {}
    if not st:
        return hist
    ts = st.get("updated") or dt.datetime.now().isoformat(timespec="seconds")
    best = st.get("best_eval_mean")
    test = st.get("test_eval_mean")
    # append only if value/version changed or > 5 min since last
    last = hist[-1] if hist else {}
    changed = (best != last.get("best") or test != last.get("test") or st.get("eval_version") != _ver(last))
    if changed or not last.get("ts"):
        hist.append({
            "ts": ts, "version": f"v{st.get('eval_version', '?')}",
            "label": f"v{st.get('eval_version', '?')} live",
            "base": st.get("base_eval_mean"), "best": best, "test": test,
            "episodes": st.get("episodes", 0),
        })
    return hist


def _ver(rec):
    v = str(rec.get("version", ""))
    return int(v[1:]) if v.startswith("v") and v[1:].isdigit() else None


def live_bot_stats():
    out = {"runs": 0, "completed": 0, "best": 0.0, "avg20": 0.0, "zero20": 0}
    if not LIVE_BOT_LOG.exists():
        return out
    vals = []
    try:
        for line in LIVE_BOT_LOG.read_text(errors="replace").splitlines():
            m = re.search(r"map=.*?duration=([\d.]+)s reason=(\w+) dead=(\w+) delivered=(\d+) value=([\d.]+) lost=([\d.]+).*?extraction=(\w+) completed=(\w+)", line)
            if not m:
                continue
            g = m.groups()
            vals.append((float(g[4]), g[6] == "True" or g[7] == "True"))
        if vals:
            out["runs"] = len(vals)
            out["completed"] = sum(1 for _, c in vals if c)
            out["best"] = max(v for v, _ in vals)
            last = [v for v, _ in vals[-20:]]
            out["avg20"] = round(statistics.mean(last), 0) if last else 0
            out["zero20"] = sum(1 for v in last if v == 0)
    except Exception:
        pass
    return out


def esc(x):
    return html.escape(str(x if x is not None else "—"))


def line_chart(hist):
    pts = hist[-28:]
    W, H, ml, mr, mt, mb = 760, 260, 46, 22, 24, 40
    vals = [p.get("best") for p in pts if p.get("best") is not None] + [p.get("test") for p in pts if p.get("test") is not None]
    ymin, ymax = 0.0, max(2.0, max(vals) * 1.08 if vals else 2.0)
    def X(i):
        return ml + (i * (W - ml - mr) / max(1, len(pts) - 1))
    def Y(v):
        return mt + (ymax - v) * (H - mt - mb) / (ymax - ymin)
    grid = []
    for g in range(5):
        v = ymin + (ymax - ymin) * g / 4
        y = Y(v)
        grid.append(f'<line x1="{ml}" y1="{y:.1f}" x2="{W-mr}" y2="{y:.1f}" stroke="#243040" stroke-width="1"/>')
        grid.append(f'<text x="{ml-8}" y="{y+4:.1f}" text-anchor="end" fill="#8296aa" font-size="11">{v:.2f}</text>')
    def poly(key):
        seg = []
        for i, p in enumerate(pts):
            if p.get(key) is None:
                continue
            seg.append((X(i), Y(float(p[key]))))
        if not seg:
            return ""
        path = " ".join(f"{'M' if k == 0 else 'L'}{x:.1f},{y:.1f}" for k, (x, y) in enumerate(seg))
        return f'<path d="{path}" fill="none" stroke="{"#58a6ff" if key == "best" else "#f0b429"}" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round"/>'
    dots = []
    labels = []
    for i, p in enumerate(pts):
        if p.get("best") is not None:
            dots.append(f'<circle cx="{X(i):.1f}" cy="{Y(float(p["best"])):.1f}" r="4.5" fill="#0d1117" stroke="#58a6ff" stroke-width="2.2"><title>{esc(p.get("label"))}: best {float(p["best"]):+.3f}</title></circle>')
        if p.get("test") is not None:
            dots.append(f'<circle cx="{X(i):.1f}" cy="{Y(float(p["test"])):.1f}" r="4" fill="#0d1117" stroke="#f0b429" stroke-width="2"><title>test {float(p["test"]):+.3f}</title></circle>')
        if i == 0 or i == len(pts) - 1 or i % max(1, len(pts) // 5) == 0:
            labels.append(f'<text x="{X(i):.1f}" y="{H-14}" text-anchor="middle" fill="#8296aa" font-size="10">{esc(str(p.get("version", "")))}</text>')
    return f'''<svg viewBox="0 0 {W} {H}" role="img" aria-label="Best eval over versions">
      {''.join(grid)}
      {poly("best")}{poly("test")}
      {''.join(dots)}
      {''.join(labels)}
    </svg>'''


def scenario_bars(ev):
    if not ev:
        return '<p class="muted">No evaluation yet.</p>'
    rows = []
    for name in SCENARIO_ORDER:
        v = ev.get(name)
        if not v:
            continue
        s = float(v.get("survival") or 0) * 100
        d = float(v.get("delivered") or 0) * 100
        cls = "good" if s >= 0.85 and d >= 0.85 else ("warn" if s >= 0.5 else "bad")
        rows.append(f'''<div class="bar-row">
          <div class="bar-name">{esc(name)}</div>
          <div class="bar-track"><div class="bar-fill s" style="width:{s:.0f}%"></div><div class="bar-fill d" style="width:{d:.0f}%"></div></div>
          <div class="bar-num {cls}">{s:.0f}% / {d:.0f}%</div>
        </div>''')
    return "".join(rows)


def build(hist, doc=None):
    st = (doc or {}).get("status") or {}
    if not st:
        try:
            st = fetch_status().get("status") or {}
        except Exception:
            st = {}
    latest = hist[-1] if hist else {}
    best = st.get("best_eval_mean", latest.get("best"))
    test = st.get("test_eval_mean", latest.get("test"))
    base = st.get("base_eval_mean", latest.get("base"))
    ev = st.get("eval") or {}
    eps = st.get("episodes", latest.get("episodes", 0))
    batches = st.get("batches", 0)
    elapsed_h = round(float(st.get("elapsed_s") or 0) / 3600.0, 2)
    ver = st.get("eval_version", latest.get("version", ""))
    updated = st.get("updated") or dt.datetime.now().isoformat(timespec="seconds")
    bot = live_bot_stats()
    hist_json = json.dumps(hist[-80:], ensure_ascii=False)
    enemy_rows = "".join(f'<tr><td>{esc(n)}</td><td><code>{esc(cls)}</code></td><td>{esc(fidelity)}</td></tr>' for n, cls, fidelity in ENEMIES)
    page = f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>RepoBot RL Lab — Progress Showcase</title>
<style>
:root{{--bg:#080b10;--panel:#0e141c;--panel2:#111a24;--line:#1d2b3a;--text:#e6edf3;--muted:#8b98a8;--blue:#58a6ff;--green:#7ee787;--amber:#f0b429;--red:#ff7b72;--violet:#bc8cff}}
*{{box-sizing:border-box}}html,body{{margin:0;background:var(--bg);color:var(--text);font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Inter,system-ui,sans-serif}}
body{{background:radial-gradient(1100px 500px at 15% -10%,#16304d66,transparent),radial-gradient(900px 500px at 100% 0%,#3a235566,transparent),var(--bg)}}
.wrap{{max-width:1120px;margin:0 auto;padding:34px 20px 70px}}
.kicker{{font:600 11px/1.2 ui-monospace,SFMono-Regular,Menlo,monospace;letter-spacing:.18em;text-transform:uppercase;color:var(--blue)}}
h1{{font-size:clamp(34px,6vw,64px);line-height:1.02;letter-spacing:-.035em;margin:12px 0 10px;max-width:900px}}
h1 span{{color:var(--green)}}
.sub{{color:var(--muted);font-size:16px;line-height:1.55;max-width:780px}}
.row{{display:flex;gap:12px;flex-wrap:wrap;align-items:center;margin-top:18px}}
.pill{{border:1px solid var(--line);background:#0c1219cc;border-radius:999px;padding:7px 12px;font:600 12px ui-monospace,Menlo,monospace;color:#b9c7d6}}
.pill b{{color:var(--green)}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(165px,1fr));gap:10px;margin-top:26px}}
.card{{background:linear-gradient(180deg,#101923,#0c1219);border:1px solid var(--line);border-radius:14px;padding:16px 16px 14px}}
.k{{font:600 10px ui-monospace,Menlo,monospace;letter-spacing:.12em;text-transform:uppercase;color:var(--muted)}}
.v{{font-size:30px;font-weight:750;letter-spacing:-.03em;margin-top:7px;font-variant-numeric:tabular-nums}}
.v.good{{color:var(--green)}}.v.blue{{color:var(--blue)}}.v.amber{{color:var(--amber)}}
.small{{font-size:12px;color:var(--muted);margin-top:5px;line-height:1.4}}
section{{margin-top:26px;background:#0c1219cc;border:1px solid var(--line);border-radius:16px;padding:20px}}
h2{{font-size:13px;letter-spacing:.14em;text-transform:uppercase;color:#9fc5ec;margin:0 0 14px;font-family:ui-monospace,Menlo,monospace}}
h3{{margin:0 0 8px;font-size:18px;letter-spacing:-.01em}}
p{{line-height:1.55;color:#c4d0dc;font-size:14px}}
.two{{display:grid;grid-template-columns:1.35fr .9fr;gap:16px}}@media(max-width:820px){{.two{{grid-template-columns:1fr}}}}
.chart svg{{width:100%;height:auto;display:block}} .legend{{display:flex;gap:16px;flex-wrap:wrap;font-size:12px;color:var(--muted);margin-top:8px}}
.dot{{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px}}
.bar-row{{display:grid;grid-template-columns:145px 1fr 94px;gap:10px;align-items:center;padding:5px 0;font-size:12px}}
.bar-name{{font-family:ui-monospace,Menlo,monospace;color:#b9c7d6;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}}
.bar-track{{position:relative;height:12px;background:#172331;border-radius:4px;overflow:hidden}}
.bar-fill{{position:absolute;left:0;top:0;bottom:0;border-radius:4px}}
.bar-fill.s{{background:#1f6febcc}}.bar-fill.d{{background:#2ea043aa;height:5px;bottom:0}}
.bar-num{{text-align:right;font-family:ui-monospace,Menlo,monospace}}.good{{color:var(--green)}}.warn{{color:var(--amber)}}.bad{{color:var(--red)}}
table{{width:100%;border-collapse:collapse;font-size:13px}}th,td{{padding:8px 6px;border-bottom:1px solid #192534;text-align:left}}th{{color:var(--muted);font-weight:600;font-size:11px;text-transform:uppercase;letter-spacing:.08em}}code{{color:#9ecbff;font-size:12px}}
.pipe{{display:grid;grid-template-columns:repeat(5,1fr);gap:8px}}@media(max-width:820px){{.pipe{{grid-template-columns:1fr 1fr}}}}
.step{{background:#101a25;border:1px solid #203144;border-radius:12px;padding:12px}}.step .n{{font:700 11px ui-monospace,Menlo,monospace;color:var(--blue)}}.step h4{{margin:6px 0 5px;font-size:14px}}.step p{{font-size:12px;margin:0;color:var(--muted)}}
.caveat li{{margin:5px 0;color:#aebdcc;font-size:13px;line-height:1.45}}
.quote{{border-left:2px solid var(--violet);padding-left:14px;color:#b7a9cf;font-size:13px;line-height:1.55}}
footer{{margin-top:26px;color:#68798a;font-size:12px;line-height:1.6}}
a{{color:#79c0ff}}
</style></head><body><div class="wrap">
<div class="kicker">REPOBOT // 2D REAL-MAP RL LAB // PROGRESS SHOWCASE</div>
<h1>From decompiled game code to a <span>reinforcement-learned survivor</span>.</h1>
<p class="sub">A 2D lab built on the actual Desert NavMesh dump, ported R.E.P.O. enemy state machines and vision rules, and a compact masked option policy trained with PPO. This page is generated from the live run and commit history.</p>
<div class="row"><span class="pill">live run <b>server_v{esc(ver)}</b></span><span class="pill">policy <b>sim-only · not promoted</b></span><span class="pill">worker <b>{"online" if (doc or {}).get("worker_running", True) else "offline"}</b></span><span class="pill">updated <b>{esc(updated)}</b></span></div>

<div class="grid">
  <div class="card"><div class="k">Best held-out eval</div><div class="v good">{float(best):+.3f}</div><div class="small">base BC {float(base):+.3f} → RL</div></div>
  <div class="card"><div class="k">Test eval (unseen seeds)</div><div class="v {'blue' if test is not None else ''}">{f"{float(test):+.3f}" if test is not None else "pending"}</div><div class="small">never used for selection</div></div>
  <div class="card"><div class="k">Episodes trained</div><div class="v blue">{int(eps):,}</div><div class="small">{int(batches):,} batches · {elapsed_h}h live</div></div>
  <div class="card"><div class="k">Enemy systems ported</div><div class="v">{len(ENEMIES)}</div><div class="small">8 enemies + extraction + vision</div></div>
  <div class="card"><div class="k">Live bot best haul</div><div class="v amber">${bot["best"]:,.0f}</div><div class="small">{bot["runs"]} rounds · {bot["completed"]} full completion</div></div>
  <div class="card"><div class="k">Scenarios at 100/100</div><div class="v good">{sum(1 for k in SCENARIO_ORDER if ev.get(k, {}).get("survival", 0) >= 1.0 and ev.get(k, {}).get("delivered", 0) >= 1.0)}/10</div><div class="small">survival / delivery on validation</div></div>
</div>

<section>
  <h2>01 · Eval progression over versions</h2>
  <div class="chart">{line_chart(hist)}</div>
  <div class="legend"><span><i class="dot" style="background:var(--blue)"></i>best validation eval</span><span><i class="dot" style="background:var(--amber)"></i>held-out test eval</span><span>v4 randomized spawns/RNG · v5 = 44 features + masked PPO</span></div>
</section>

<div class="two">
<section>
  <h2>02 · Latest scenario eval · {esc(updated)[:16]}</h2>
  <div class="small" style="margin-bottom:10px">blue = survival · green = delivery · target: Huntsman 90%+ and hard_mix 80%+ on 200 held-out episodes</div>
  {scenario_bars(ev)}
</section>
<section>
  <h2>03 · Live game experiment</h2>
  <p style="margin-top:0"><b>RepoBot</b> runs the real R.E.P.O. in a windowed trial, with hard-coded movement, carry, door, cart and extraction mechanics and a learned threat option policy on top.</p>
  <div class="grid" style="grid-template-columns:1fr 1fr;margin-top:14px">
    <div class="card"><div class="k">Global best</div><div class="v amber">$17,926</div><div class="small">7 items · 86% retention · first full completion</div></div>
    <div class="card"><div class="k">Last 20 runs avg</div><div class="v blue">${bot["avg20"]:,.0f}</div><div class="small">{bot["zero20"]} zero-dollar runs · high variance</div></div>
  </div>
  <p style="margin-bottom:0">Diagnostics now log exact item touch/contact colliders, impact force, item speed and nearby enemies — turning “loot got damaged” into actionable data.</p>
</section>
</div>

<section>
  <h2>04 · How the lab works</h2>
  <div class="pipe">
    <div class="step"><div class="n">01 / SOURCE</div><h4>Real game artifacts</h4><p>Desert NavMesh dump, colliders, extraction, valuables; decompiled enemy C# in <code>/private/tmp/repodecomp_all</code>.</p></div>
    <div class="step"><div class="n">02 / PORT</div><h4>State machines + vision</h4><p>Enemy timers, transitions, attack tells, and EnemyVision sight ticks ported to pure Python. APPROX marks where prefab values aren’t in code.</p></div>
    <div class="step"><div class="n">03 / SIMULATE</div><h4>Real map, varied episodes</h4><p>0.5 m NavMesh grid, BFS pathing, randomized real spawn points, per-episode RNG, recoverable dropped loot.</p></div>
    <div class="step"><div class="n">04 / LEARN</div><h4>Masked PPO</h4><p>44 features, danger-prioritized threat, second-threat + view cones, value net + GAE, potential-based shaping, KL early stop, rollback.</p></div>
    <div class="step"><div class="n">05 / GATE</div><h4>Validate before live</h4><p>20 val + held-out test seeds, 11 sanity checks; next: live-log parity replay, shadow mode, per-enemy canary.</p></div>
  </div>
</section>

<div class="two">
<section>
  <h2>05 · Ported enemy coverage</h2>
  <table><thead><tr><th>Enemy</th><th>Source</th><th>Fidelity</th></tr></thead><tbody>{enemy_rows}</tbody></table>
</section>
<section>
  <h2>06 · Honest caveats</h2>
  <ul class="caveat">
    <li><b>Sim-only.</b> The live RepoBot still uses its old policy; v5 44-feature candidates need a matched C# feature adapter before shadow/canary.</li>
    <li><b>Prefab constants.</b> State names, timers and transitions are from decompiled code; per-prefab speeds/vision/damage remain APPROX.</li>
    <li><b>Coverage.</b> Huntsman and hard_mix are still below target; home-map dumps are harder than the repo Desert map; 200-episode CI eval is still pending.</li>
    <li><b>Human baseline.</b> A new Dec 23 multiplayer telemetry session with real upgrade pickups (Grab Strength, Health, Energy, Sprint, Tumble Wings, etc.) is available to calibrate against — not yet integrated.</li>
  </ul>
</section>
</div>

<section>
  <h2>07 · Engineering process</h2>
  <div class="quote">Claude Opus 5.6 was used both as an architecture reviewer and as an implementation engineer (via local Claude Code CLI on the user's subscription, documented verbatim in <code>CLAUDE_CONSULTATIONS.md</code>). Every change is locally tested, committed to GitHub, rebuilt on DollarDeploy, and verified against the live worker; hourly overnight check-ins append to <code>docs/HOURLY_LOG.md</code>.</div>
  <p class="small" style="margin-top:12px">Repositories: <code>zeriaxdev/repo-sim-rl</code> · live dashboard: <a href="https://reposim.s8u5a990.dollardeploy.app/">reposim.s8u5a990.dollardeploy.app</a> · history: <code>docs/progress_history.json</code></p>
</section>
<footer>Generated by <code>tools/make_progress_page.py</code> · values are from the live DollarDeploy status endpoint, local run logs, and tiny embedded milestone history. Metrics across versions are not on identical eval definitions — later versions are stricter.</footer>
</div>
<script type="application/json" id="progress-history">{hist_json}</script>
</body></html>'''
    DOCS.mkdir(parents=True, exist_ok=True)
    OUT.write_text(page, encoding="utf-8")
    return OUT


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true", help="fetch DollarDeploy /api/status and append snapshot to history")
    args = ap.parse_args()
    DOCS.mkdir(parents=True, exist_ok=True)
    hist = load_history()
    doc = None
    if args.fetch:
        try:
            doc = fetch_status()
            hist = append_snapshot(hist, doc)
        except Exception as e:
            print("fetch failed:", e)
    HIST.write_text(json.dumps(hist, indent=2))
    out = build(hist, doc)
    print("wrote", out, "history points", len(hist))


if __name__ == "__main__":
    main()
