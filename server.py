#!/usr/bin/env python3
"""RepoBot 2D simulation RL server for DollarDeploy (native Python app).

Serves a small status dashboard on $PORT and keeps the RL trainer running in the
background (auto-restarts on crash, resumes from checkpoint).
"""
from __future__ import annotations
import json, os, subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RUN_DIR = ROOT / "data" / "rl_runs" / "server"
RUN_DIR.mkdir(parents=True, exist_ok=True)
LOG_PATH = RUN_DIR / "worker.log"
STATUS_PATH = ROOT / "data" / "rl_status.json"
PORT = int(os.environ.get("PORT", "8000"))
WORKER_LOCK = threading.Lock()
WORKER = {"proc": None, "started": 0, "restarts": 0}
BASE_SEED = int(os.environ.get("RL_SEED", "7"))
BATCH_EPISODES = os.environ.get("RL_BATCH_EPISODES", "48")
EVAL_EVERY = os.environ.get("RL_EVAL_EVERY", "25")


def start_worker():
    with WORKER_LOCK:
        if WORKER["proc"] is not None and WORKER["proc"].poll() is None:
            return WORKER["proc"]
        cmd = [
            sys.executable, str(ROOT / "tools" / "train_rl_sim.py"),
            "--run-dir", str(RUN_DIR), "--forever", "--resume",
            "--batch-episodes", str(BATCH_EPISODES),
            "--eval-every", str(EVAL_EVERY),
            "--save-every", "10",
            "--seed", str(BASE_SEED),
        ]
        logf = open(LOG_PATH, "a", encoding="utf-8")
        proc = subprocess.Popen(cmd, cwd=str(ROOT), stdout=logf, stderr=subprocess.STDOUT)
        WORKER["proc"] = proc
        WORKER["started"] = time.time()
        print(f"[server] started RL worker pid={proc.pid}", flush=True)
        return proc


def worker_loop():
    while True:
        try:
            proc = start_worker()
            rc = proc.wait()
            print(f"[server] RL worker exited rc={rc}; restarting in 5s", flush=True)
            with WORKER_LOCK:
                WORKER["restarts"] += 1
        except Exception as ex:
            print(f"[server] worker loop error: {ex}", flush=True)
        time.sleep(5)


def tail(path, max_bytes=5000):
    try:
        with open(path, "rb") as f:
            f.seek(max(0, os.path.getsize(path) - max_bytes))
            return f.read().decode("utf-8", "replace")
    except Exception:
        return ""


def status_doc():
    status = {}
    for p in (RUN_DIR / "status.json", STATUS_PATH):
        try:
            if p.exists():
                status = json.loads(p.read_text())
                break
        except Exception:
            pass
    with WORKER_LOCK:
        proc = WORKER["proc"]
        alive = proc is not None and proc.poll() is None
        pid = proc.pid if proc else None
        restarts = WORKER["restarts"]
    return {
        "server_time": time.time(),
        "worker_running": alive,
        "worker_pid": pid,
        "worker_restarts": restarts,
        "run_dir": str(RUN_DIR),
        "status": status,
        "worker_log_tail": tail(LOG_PATH),
    }


HTML = r"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>RepoBot 2D RL Server</title>
<style>
html,body{margin:0;background:#0b0d10;color:#dbe4ee;font-family:-apple-system,system-ui,sans-serif}
.wrap{max-width:900px;margin:0 auto;padding:12px}
h1{font-size:17px;color:#9fc5ec;margin:4px 0 10px;letter-spacing:.04em}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:8px}
.card{background:#11161d;border:1px solid #1e2b3a;border-radius:10px;padding:10px}
.k{font-size:11px;color:#7f93a8;text-transform:uppercase;letter-spacing:.05em}
.v{font-size:20px;font-weight:700;margin-top:3px}
table{width:100%;border-collapse:collapse;font-size:13px;margin-top:10px}
th,td{padding:5px 6px;border-bottom:1px solid #1c2733;text-align:right}
th:first-child,td:first-child{text-align:left}
th{color:#9fc5ec}
pre{background:#0f151d;border:1px solid #1e2b3a;border-radius:10px;padding:10px;font-size:11px;overflow:auto;max-height:260px;color:#9fb3c8}
.good{color:#7ee787}.bad{color:#f85149}.warn{color:#ffd33d}
a{color:#8ec5ff}
</style></head><body><div class="wrap">
<h1>REPOBOT 2D SIM · RL SERVER <span id="w" class="warn" style="font-size:12px"></span></h1>
<div class="grid">
  <div class="card"><div class="k">episodes</div><div class="v" id="eps">—</div></div>
  <div class="card"><div class="k">batches</div><div class="v" id="bat">—</div></div>
  <div class="card"><div class="k">base BC eval</div><div class="v" id="base">—</div></div>
  <div class="card"><div class="k">RL start eval</div><div class="v" id="start">—</div></div>
  <div class="card"><div class="k">RL best eval</div><div class="v good" id="best">—</div></div>
  <div class="card"><div class="k">last eval</div><div class="v" id="last">—</div></div>
  <div class="card"><div class="k">elapsed</div><div class="v" id="el">—</div></div>
  <div class="card"><div class="k">worker</div><div class="v" id="wp">—</div></div>
</div>
<h2 style="font-size:14px;color:#9fc5ec;margin:14px 0 4px">Per-scenario eval (RL)</h2>
<table id="ev"><thead><tr><th>scenario</th><th>survival</th><th>delivered</th><th>reward</th></tr></thead><tbody></tbody></table>
<h2 style="font-size:14px;color:#9fc5ec;margin:14px 0 4px">Worker log tail</h2>
<pre id="log">loading…</pre>
<div style="font-size:11px;color:#7f93a8;margin-top:8px" id="meta"></div>
</div><script>
const $=id=>document.getElementById(id);
function pct(x){return Math.round((Number(x)||0)*100)+'%'}
function num(x){return x==null?'—':(Number(x)>=0?'+':'')+Number(x).toFixed(3)}
async function refresh(){
  try{
    const d=await (await fetch('/api/status',{cache:'no-store'})).json();
    const s=d.status||{};
    $('eps').textContent=s.episodes??'—'; $('bat').textContent=s.batches??'—';
    $('base').textContent=num(s.base_eval_mean); $('start').textContent=num(s.rl_start_eval_mean); $('best').textContent=num(s.best_eval_mean); $('last').textContent=num(s.last_eval_mean);
    $('el').textContent=s.elapsed_s!=null?(Math.round(s.elapsed_s/60)+'m'):'—';
    $('wp').textContent=d.worker_running?('running #'+d.worker_pid):'DOWN';
    $('wp').className='v '+(d.worker_running?'good':'bad');
    $('w').textContent=d.worker_running?'online':'worker restarting';
    const ev=s.eval||{}; $('ev').querySelector('tbody').innerHTML=Object.entries(ev).map(([k,v])=>`<tr><td>${k}</td><td>${pct(v.survival)}</td><td>${pct(v.delivered)}</td><td class="${v.reward>=0?'good':'bad'}">${num(v.reward)}</td></tr>`).join('')||'<tr><td colspan="4">no eval yet</td></tr>';
    $('log').textContent=(d.worker_log_tail||'').slice(-3000);
    $('meta').textContent='updated '+(s.updated||'—')+' · map: '+(s.real_map||'—')+' · scenarios: '+(s.scenarios||[]).join(', ');
  }catch(e){ $('w').textContent='offline'; }
}
refresh(); setInterval(refresh,4000);
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, content_type="application/json"):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            self._send(200, HTML, "text/html; charset=utf-8")
        elif path in ("/health", "/api/health"):
            self._send(200, json.dumps({"ok": True, "worker_running": status_doc()["worker_running"]}))
        elif path in ("/api/status", "/api/rl_status", "/status"):
            self._send(200, json.dumps(status_doc()))
        else:
            self._send(404, json.dumps({"error": "not found"}))

    def log_message(self, fmt, *args):
        print("[http] " + fmt % args, flush=True)


if __name__ == "__main__":
    start_worker()
    threading.Thread(target=worker_loop, daemon=True).start()
    print(f"[server] listening on 0.0.0.0:{PORT}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
