#!/usr/bin/env python3
"""RepoBot 2D simulation RL server for DollarDeploy (native Python app).

Serves a status dashboard + live real-map visualization on $PORT and keeps both
the RL trainer and a visual showcase episode worker running in the background.
"""
from __future__ import annotations
import json, os, subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))
try:
    import sim_repo as S
    MAP, MAP_META = S.load_latest_real_map()
except Exception as _e:
    MAP, MAP_META = None, {"error": str(_e)}
RUN_DIR = ROOT / "data" / "rl_runs" / os.environ.get("RL_RUN_NAME", "server_v5")
RUN_DIR.mkdir(parents=True, exist_ok=True)
LOG_PATH = RUN_DIR / "worker.log"
SHOWCASE_LOG = RUN_DIR / "showcase.log"
SIM_LIVE = ROOT / "data" / "sim_live.json"
STATUS_PATH = ROOT / "data" / "rl_status.json"
PORT = int(os.environ.get("PORT", "8000"))
WORKER_LOCK = threading.Lock()
WORKER = {"proc": None, "restarts": 0}
SHOWCASE = {"proc": None, "restarts": 0}
BASE_SEED = int(os.environ.get("RL_SEED", "7"))
BATCH_EPISODES = os.environ.get("RL_BATCH_EPISODES", "64")
EVAL_EVERY = os.environ.get("RL_EVAL_EVERY", "40")
EVAL_EPISODES = os.environ.get("RL_EVAL_EPISODES", "20")


def wall_rects(m):
    walls = []
    cell = S.CELL
    for cz in range(m.n):
        cx = 0
        while cx < m.n:
            if not m.walls[cz, cx]:
                cx += 1
                continue
            x0 = cx
            while cx < m.n and m.walls[cz, cx]:
                cx += 1
            walls.append([round(x0 * cell, 2), round(cz * cell, 2), round(cx * cell, 2), round((cz + 1) * cell, 2)])
    return walls


MAP_INFO = {"loaded": False}
if MAP is not None:
    MAP_INFO = {
        "loaded": True,
        "real_map": bool(getattr(MAP, "real", False)),
        "map_label": getattr(MAP, "real_level", "?") + " / " + getattr(MAP, "real_session", "?"),
        "source": getattr(MAP, "real_source", "synthetic"),
        "size": MAP.n, "cell": S.CELL,
        "walls": wall_rects(MAP),
        "spawn": [round(MAP.spawn[0] * S.CELL, 2), round(MAP.spawn[1] * S.CELL, 2)],
        "extraction": [round(MAP.extract[0] * S.CELL, 2), round(MAP.extract[1] * S.CELL, 2)],
        "enemies_at_dump": getattr(MAP, "real_enemies", []),
        "valuables": len(getattr(MAP, "real_valuables", [])),
        "meta": {k: MAP_META.get(k) for k in ("level", "session", "valuables", "nav_cells", "grid", "cell", "source")},
    }


def _start_proc(kind):
    if kind == "rl":
        with WORKER_LOCK:
            if WORKER["proc"] is not None and WORKER["proc"].poll() is None:
                return WORKER["proc"]
            cmd = [
                sys.executable, str(ROOT / "tools" / "train_rl_sim.py"),
                "--run-dir", str(RUN_DIR), "--forever", "--resume",
                "--batch-episodes", str(BATCH_EPISODES),
                "--eval-every", str(EVAL_EVERY),
                "--eval-episodes", str(EVAL_EPISODES),
                "--test-every", "5",
                "--save-every", "10", "--seed", str(BASE_SEED),
            ]
            logf = open(LOG_PATH, "a", encoding="utf-8")
            proc = subprocess.Popen(cmd, cwd=str(ROOT), stdout=logf, stderr=subprocess.STDOUT)
            WORKER["proc"] = proc
            print(f"[server] started RL worker pid={proc.pid}", flush=True)
            return proc
    else:
        with WORKER_LOCK:
            if SHOWCASE["proc"] is not None and SHOWCASE["proc"].poll() is None:
                return SHOWCASE["proc"]
            cmd = [sys.executable, str(ROOT / "tools" / "sim_live.py"), "--speed", "8", "--seed", "3", "--no-batch"]
            logf = open(SHOWCASE_LOG, "a", encoding="utf-8")
            proc = subprocess.Popen(cmd, cwd=str(ROOT), stdout=logf, stderr=subprocess.STDOUT)
            SHOWCASE["proc"] = proc
            print(f"[server] started showcase worker pid={proc.pid}", flush=True)
            return proc


def _supervise(kind, fn):
    while True:
        try:
            proc = fn(kind)
            rc = proc.wait()
            print(f"[server] {kind} worker exited rc={rc}; restarting in 5s", flush=True)
            with WORKER_LOCK:
                if kind == "rl":
                    WORKER["restarts"] += 1
                else:
                    SHOWCASE["restarts"] += 1
        except Exception as ex:
            print(f"[server] {kind} supervise error: {ex}", flush=True)
        time.sleep(5)


def tail(path, max_bytes=6000):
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
        rp = WORKER["proc"]
        sp = SHOWCASE["proc"]
        rl_alive = rp is not None and rp.poll() is None
        sh_alive = sp is not None and sp.poll() is None
        out = {
            "worker_running": rl_alive,
            "worker_pid": rp.pid if rp else None,
            "worker_restarts": WORKER["restarts"],
            "showcase_running": sh_alive,
            "showcase_pid": sp.pid if sp else None,
            "showcase_restarts": SHOWCASE["restarts"],
        }
    out.update({
        "server_time": time.time(),
        "run_dir": str(RUN_DIR),
        "status": status,
        "worker_log_tail": tail(LOG_PATH),
        "showcase_log_tail": tail(SHOWCASE_LOG, 2000),
    })
    return out


def sim_live_doc():
    if SIM_LIVE.exists():
        try:
            return json.loads(SIM_LIVE.read_text())
        except Exception:
            pass
    return {"player": None, "enemies": [], "trail": [], "map_loaded": MAP_INFO.get("loaded", False)}


HTML = r"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>RepoBot 2D RL Server</title>
<style>
html,body{margin:0;background:#0b0d10;color:#dbe4ee;font-family:-apple-system,system-ui,sans-serif}
.wrap{max-width:940px;margin:0 auto;padding:10px}
h1{font-size:16px;color:#9fc5ec;margin:4px 0 8px;letter-spacing:.04em}
h2{font-size:13px;color:#9fc5ec;margin:12px 0 4px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(135px,1fr));gap:6px}
.card{background:#11161d;border:1px solid #1e2b3a;border-radius:10px;padding:8px}
.k{font-size:10px;color:#7f93a8;text-transform:uppercase;letter-spacing:.05em}
.v{font-size:18px;font-weight:700;margin-top:2px}
.head{display:flex;flex-wrap:wrap;gap:4px 12px;font-size:12px;color:#9fb3c8;margin:6px 0}
.head b{color:#fff}
canvas{width:100%;height:auto;display:block;background:#11161d;border-radius:10px;border:1px solid #1e2b3a}
.row{display:flex;justify-content:space-between;gap:8px;align-items:center;margin-top:5px;font-size:12px}
#hpbar{flex:1;height:8px;background:#1c2733;border-radius:4px;overflow:hidden}#hpfill{height:100%;width:100%;background:#3fb950}
#opt{font-weight:700;color:#ffd33d}
table{width:100%;border-collapse:collapse;font-size:12px;margin-top:6px}
th,td{padding:4px 5px;border-bottom:1px solid #1c2733;text-align:right}th:first-child,td:first-child{text-align:left}th{color:#9fc5ec}
pre{background:#0f151d;border:1px solid #1e2b3a;border-radius:10px;padding:8px;font-size:10px;overflow:auto;max-height:180px;color:#9fb3c8}
.good{color:#7ee787}.bad{color:#f85149}.warn{color:#ffd33d}.small{font-size:11px;color:#7f93a8;margin-top:4px;line-height:1.35}
.legend{display:flex;flex-wrap:wrap;gap:8px;font-size:11px;color:#9fb3c8;margin-top:4px}.dot{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:3px}
</style></head><body><div class="wrap">
<h1>REPOBOT 2D SIM · REAL MAP + RL SERVER <span id="w" class="warn" style="font-size:11px"></span> <a href="/progress" style="float:right;font-size:12px;color:#58a6ff;text-decoration:none">progress showcase →</a></h1>
<div class="head"><span>Map: <b id="maplabel">loading…</b></span><span>Showcase: <b id="shw">—</b></span><span>Scenario: <b id="scen">—</b></span><span>Episode: <b id="ep">—</b></span><span>t=<b id="time">0</b>s</span></div>
<canvas id="c" width="840" height="620"></canvas>
<div class="row"><span>HP <b id="hpval">—</b></span><div id="hpbar"><div id="hpfill"></div></div><span id="carry">—</span></div>
<div class="row"><span>Decision: <span id="opt">—</span></span><span id="pos" class="small"></span></div>
<div class="legend"><span><i class="dot" style="background:#3d4c5e"></i>walls/shelves (NavMesh)</span><span><i class="dot" style="background:#f0883e"></i>extraction</span><span><i class="dot" style="background:#fff"></i>bot</span><span><i class="dot" style="background:#ff3b30"></i>alerted enemy</span><span><i class="dot" style="background:#7ee787"></i>gnome</span></div>
<div class="small" id="mapnote">Real Desert map rasterized from the game NavMesh dump (0.5 m cells, doors bridged); enemy state machines: Trudge/Gnome/ExtractionPoint ported, others approximated. Enemy state machines ported from decompiled game (Trudge/Robe/Headman/Huntsman/Snatcher/Cleanup Crew/Clown/Gnome/ExtractionPoint). Showcase runs the best RL candidate when available (else pure neural).</div>
<h2>RL training on this server (REINFORCE in the 2D lab)</h2>
<div class="grid">
  <div class="card"><div class="k">episodes</div><div class="v" id="eps">—</div></div>
  <div class="card"><div class="k">batches</div><div class="v" id="bat">—</div></div>
  <div class="card"><div class="k">base BC eval</div><div class="v" id="base">—</div></div>
  <div class="card"><div class="k">RL start eval</div><div class="v" id="start">—</div></div>
  <div class="card"><div class="k">RL best eval</div><div class="v good" id="best">—</div></div>
  <div class="card"><div class="k">last eval</div><div class="v" id="last">—</div></div>
  <div class="card"><div class="k">elapsed</div><div class="v" id="el">—</div></div>
  <div class="card"><div class="k">RL worker</div><div class="v" id="wp">—</div></div>
</div>
<table id="ev"><thead><tr><th>scenario</th><th>survival</th><th>delivered</th><th>reward</th></tr></thead><tbody></tbody></table>
<pre id="log">loading…</pre>
</div><script>
const $=id=>document.getElementById(id),c=$('c'),ctx=c.getContext('2d');
let MAP=null, wallCanvas=document.createElement('canvas'), wctx=wallCanvas.getContext('2d'), mapSize=1, mapCell=0.5;
function pct(x){return Math.round((Number(x)||0)*100)+'%'}
function num(x){return x==null||x<-1e6?'—':(Number(x)>=0?'+':'')+Number(x).toFixed(3)}
function esc(s){return String(s==null?'':s).replace(/[<>&]/g,c=>({'<':'&lt;','>':'&gt;','&':'&amp;'}[c]))}
async function loadMap(){
  try{
    MAP=await (await fetch('/api/map_info',{cache:'no-store'})).json();
    $('maplabel').textContent=MAP.loaded?MAP.map_label:'no map';
    if(!MAP.loaded) return;
    mapSize=(MAP.size||64)*(MAP.cell||0.5); mapCell=MAP.cell||0.5;
    wallCanvas.width=c.width; wallCanvas.height=c.height; wctx.fillStyle='#3d4c5e';
    const W=c.width,H=c.height, X=x=>x/mapSize*W, Y=z=>H-(z/mapSize)*H;
    for(const w of (MAP.walls||[])){
      const x=X(w[0]), y=Y(w[3]); wctx.fillRect(x,y,X(w[2])-x+0.5,Y(w[1])-y+0.5);
    }
  }catch(e){ $('maplabel').textContent='map failed'; }
}
function drawSim(d){
  const W=c.width,H=c.height, X=x=>x/mapSize*W, Y=z=>H-(z/mapSize)*H;
  ctx.fillStyle='#11161d'; ctx.fillRect(0,0,W,H);
  if(MAP && MAP.loaded){
    ctx.drawImage(wallCanvas,0,0);
    if(MAP.extraction){const ex=X(MAP.extraction[0]),ey=Y(MAP.extraction[1]);ctx.fillStyle='#f0883e';ctx.beginPath();ctx.arc(ex,ey,10,0,7);ctx.fill();ctx.fillStyle='#ffd7b5';ctx.font='bold 12px system-ui';ctx.fillText('EXTRACTION',ex+12,ey+4);}
  }
  if(!d || !d.player){ return; }
  const tr=d.trail||[]; if(tr.length>1){ctx.lineWidth=2.2;ctx.strokeStyle='rgba(88,166,255,.65)';ctx.beginPath();ctx.moveTo(X(tr[0][0]),Y(tr[0][1]));for(let i=1;i<tr.length;i++)ctx.lineTo(X(tr[i][0]),Y(tr[i][1]));ctx.stroke();}
  const EC={trudge:'#b06cff',robe:'#c084fc',headman:'#ff5c5c',huntsman:'#ffb347',snatcher:'#ff3b8d',gnome:'#7ee787',cleanup:'#ff7b00',bella:'#59c7ff'};
  for(const e of (d.enemies||[])){const ex=X(e.x),ey=Y(e.z);ctx.fillStyle=e.alerted?'#ff3b30':(EC[e.type]||'#ff9f0a');ctx.beginPath();ctx.arc(ex,ey,8,0,7);ctx.fill();ctx.strokeStyle='#11161d';ctx.lineWidth=2;ctx.stroke();ctx.fillStyle='#ffd7b5';ctx.font='bold 11px system-ui';ctx.fillText((e.type||'enemy')+' '+(e.state||'')+' '+Number(e.dist||0).toFixed(1)+'m',ex+11,ey-7);}
  const p=d.player,px=X(p.x),pz=Y(p.z);ctx.fillStyle='#fff';ctx.beginPath();ctx.arc(px,pz,9,0,7);ctx.fill();ctx.fillStyle=p.crouching?'#8b949e':'#3fb950';ctx.beginPath();ctx.arc(px,pz,5.5,0,7);ctx.fill();ctx.fillStyle='#fff';ctx.font='bold 12px system-ui';ctx.fillText('BOT',px+12,pz+4);
  $('scen').textContent=d.scenario||'—'; $('ep').textContent=d.episode||'—'; $('time').textContent=Number(d.t||0).toFixed(1);
  $('hpval').textContent=Math.round(p.hp==null?0:p.hp); $('hpfill').style.width=Math.max(0,Math.min(100,Number(p.hp||0)))+'%';
  $('hpfill').style.background=(p.hp||0)>50?'#3fb950':((p.hp||0)>25?'#e3b341':'#f85149');
  $('carry').textContent=(p.carrying?'carrying $1000':'empty')+(p.crouching?' · crouched':'')+(p.sprinting?' · sprinting':'')+' · ext '+esc(d.extraction_state||'Idle');
  $('opt').textContent=(p.option||'—')+' ['+(d.policy_label||d.policy||'')+']';
  $('pos').textContent=`(${Number(p.x).toFixed(1)}, ${Number(p.z).toFixed(1)}) speed ${Number(p.speed||0).toFixed(1)}`;
  $('shw').textContent=d.episode_done&&d.result?(d.result.alive?'last: survived':'last: died')+' · '+(d.result.delivered?'$1000':'$0'):'running';
}
async function refreshSim(){ try{ drawSim(await (await fetch('/api/sim',{cache:'no-store'})).json()); }catch(e){} }
async function refreshStatus(){
  try{
    const d=await (await fetch('/api/status',{cache:'no-store'})).json();
    const s=d.status||{};
    $('eps').textContent=s.episodes??'—'; $('bat').textContent=s.batches??'—';
    $('base').textContent=num(s.base_eval_mean); $('start').textContent=num(s.rl_start_eval_mean); $('best').textContent=num(s.best_eval_mean); $('last').textContent=num(s.last_eval_mean);
    $('el').textContent=s.elapsed_s!=null?(Math.round(s.elapsed_s/60)+'m'):'—';
    $('wp').textContent=d.worker_running?('running #'+d.worker_pid):'DOWN'; $('wp').className='v '+(d.worker_running?'good':'bad');
    $('w').textContent=d.worker_running&&d.showcase_running?'online':'restarting';
    const ev=s.eval||{}; $('ev').querySelector('tbody').innerHTML=Object.entries(ev).map(([k,v])=>`<tr><td>${esc(k)}</td><td>${pct(v.survival)}</td><td>${pct(v.delivered)}</td><td class="${v.reward>=0?'good':'bad'}">${num(v.reward)}</td></tr>`).join('')||'<tr><td colspan="4">no eval yet (first eval at batch 40)</td></tr>';
    $('log').textContent=(d.worker_log_tail||'').slice(-2500);
  }catch(e){ $('w').textContent='offline'; }
}
loadMap().then(()=>{refreshSim(); setInterval(refreshSim,350);});
refreshStatus(); setInterval(refreshStatus,4000);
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
        elif path in ("/api/map_info", "/api/map"):
            self._send(200, json.dumps(MAP_INFO))
        elif path in ("/api/sim", "/sim_state"):
            self._send(200, json.dumps(sim_live_doc()))
        elif path in ("/progress", "/showcase", "/progress.html"):
            p = ROOT / "docs" / "showcase.html"
            if p.exists():
                self._send(200, p.read_bytes(), "text/html; charset=utf-8")
            else:
                self._send(404, json.dumps({"error": "showcase not built"}))
        else:
            self._send(404, json.dumps({"error": "not found"}))

    def log_message(self, fmt, *args):
        print("[http] " + fmt % args, flush=True)


if __name__ == "__main__":
    _start_proc("rl")
    threading.Thread(target=_supervise, args=("rl", _start_proc), daemon=True).start()
    _start_proc("showcase")
    threading.Thread(target=_supervise, args=("showcase", _start_proc), daemon=True).start()
    print(f"[server] listening on 0.0.0.0:{PORT} map_loaded={MAP_INFO.get('loaded')} label={MAP_INFO.get('map_label')}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
