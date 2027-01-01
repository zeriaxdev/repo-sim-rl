#!/usr/bin/env python3
"""Continuous 2D scenario-lab worker with a live visual feed for the phone.

- A showcase loop runs episodes slowly (default 5x real-time) and writes the
  current map/player/enemies/trail/option to data/sim_live.json. The stream
  server exposes that at /api/sim and /r7k2m9q4/sim.html renders it on a phone.
- A background batch loop runs fast rollouts of pure neural (NO hand-coded
  veto rules), neural + mechanics vetoes, and rule baseline, updating aggregate
  survival/delivery/reward stats continuously while the real game is playing.

Run:  .venv/bin/python tools/sim_live.py
"""
from __future__ import annotations

import argparse, collections, json, os, threading, time
from pathlib import Path

import sim_repo as S

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "sim_live.json"
CONTROL = ROOT / "data" / "sim_control.json"


class ResetEpisode(Exception):
    pass


def read_control():
    try:
        return json.loads(CONTROL.read_text(encoding="utf-8"))
    except Exception:
        return {}
POLICIES = {
    "pure": ("PURE NEURAL (no hardcoded rules)", lambda: S.NeuralPolicy(), False),
    "neural_veto": ("NEURAL + mechanics vetoes", lambda: S.NeuralPolicy(), True),
    "rules": ("OLD HARDCODED RULES", lambda: S.RulesPolicy(), True),
    "random": ("RANDOM (floor)", lambda: S.RandomPolicy(3), False),
}
WALLS_CACHE = {}
STATS_LOCK = threading.Lock()
STATS = {p: {"episodes": 0, "survived": 0, "delivered": 0, "reward_sum": 0.0,
             "scenarios": collections.defaultdict(lambda: {"episodes": 0, "survived": 0, "delivered": 0, "reward_sum": 0.0})}
         for p in POLICIES}
SHOWCASE = {"policy": "pure", "scenario": "headman", "episode": 0, "result": None, "last_seed": None}


def walls_for(m):
    key = getattr(m, "real_source", None) or ("synth", m.n, id(m))
    if key not in WALLS_CACHE:
        walls = []
        cell = S.CELL
        for cz in range(m.n):
            cx = 0
            while cx < m.n:
                if not m.walls[cz, cx]:
                    cx += 1; continue
                x0 = cx
                while cx < m.n and m.walls[cz, cx]: cx += 1
                walls.append([round(x0 * cell, 2), round(cz * cell, 2), round(cx * cell, 2), round((cz + 1) * cell, 2)])
        WALLS_CACHE[key] = walls
    return WALLS_CACHE[key]


def record(policy_name, scenario, r):
    with STATS_LOCK:
        st = STATS[policy_name]
        st["episodes"] += 1
        st["survived"] += 1 if r["alive"] else 0
        st["delivered"] += 1 if r.get("delivered", 0) > 0 else 0
        st["reward_sum"] += r.get("reward", -1.0)
        sc = st["scenarios"][scenario]
        sc["episodes"] += 1
        sc["survived"] += 1 if r["alive"] else 0
        sc["delivered"] += 1 if r.get("delivered", 0) > 0 else 0
        sc["reward_sum"] += r.get("reward", -1.0)


def stats_snapshot():
    with STATS_LOCK:
        out = {}
        for p, st in STATS.items():
            n = max(1, st["episodes"])
            out[p] = {
                "episodes": st["episodes"],
                "survival": round(st["survived"] / n, 3),
                "delivered": round(st["delivered"] / n, 3),
                "reward": round(st["reward_sum"] / n, 3),
                "scenarios": {k: {"episodes": v["episodes"],
                                  "survival": round(v["survived"] / max(1, v["episodes"]), 3),
                                  "delivered": round(v["delivered"] / max(1, v["episodes"]), 3),
                                  "reward": round(v["reward_sum"] / max(1, v["episodes"]), 3)}
                              for k, v in st["scenarios"].items()},
            }
        return out


def write_snapshot(doc):
    try:
        tmp = OUT.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(doc, separators=(",", ":")))
        os.replace(tmp, OUT)
    except Exception:
        pass


def batch_loop(stop, seed_base):
    """Fast outcome rollouts for aggregate stats (all policies, real time)."""
    names = list(S.SCENARIOS)
    policies = {p: (factory(), veto) for p, (_label, factory, veto) in POLICIES.items() if p != "random"}
    i = 0
    while not stop.is_set():
        scen = names[i % len(names)]
        seed = seed_base + 100000 + i
        for pname, (pol, veto) in policies.items():
            # pure/rules need fresh rule state per episode
            if pname == "rules":
                pol = S.RulesPolicy()
            r = S.run_episode(seed, S.SCENARIOS[scen], pol, use_veto=veto)
            record(pname, scen, r)
            if stop.is_set():
                break
        i += 1
        time.sleep(0.12)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--speed", type=float, default=5.0, help="sim seconds per wall second for showcase")
    ap.add_argument("--wall-seconds", type=float, default=14.0, help="max wall time per showcase episode")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--no-batch", action="store_true", help="showcase only (no background batch stats)")
    args = ap.parse_args()
    stop = threading.Event()
    if not args.no_batch:
        t = threading.Thread(target=batch_loop, args=(stop, args.seed), daemon=True)
        t.start()
    policies = {(p): (factory(), veto) for p, (_label, factory, veto) in POLICIES.items()}
    label_map = {p: POLICIES[p][0] for p in POLICIES}
    scenarios = list(S.SCENARIOS)
    ep_idx = 0
    # Prefer the latest RL candidate for the showcase so viewers see the actual
    # learned policy; fall back to pure neural until the first candidate exists.
    run_dir = ROOT / "data" / "rl_runs" / os.environ.get("RL_RUN_NAME", "server_v18")
    cache = {}
    def load_trained(name):
        """(policy, rounds trained) of the run's latest or best policy file, read again when it changes."""
        path = run_dir / f"{name}_policy.json"
        try:
            mt = path.stat().st_mtime
            if cache.get(name, (0,))[0] != mt:
                import train_rl_sim as T
                pol = T.RLPolicy(path=path)
                pol.sample_mode = False
                cache[name] = (mt, pol, int(json.loads(path.read_text())["metrics"].get("episodes", 0)))
            return cache[name][1:]
        except Exception:  # half-written or not there yet: keep the last good one
            return cache[name][1:] if name in cache else None
    ctl_state = {"reset": 0, "step": 0, "speed": float(args.speed)}
    try:
        while True:
            c0 = read_control()
            scen_override = c0.get("scenario")
            scen = scen_override if (isinstance(scen_override, str) and scen_override in S.SCENARIOS) else scenarios[ep_idx % len(scenarios)]
            pol, veto = policies["pure"]
            ctl_pol = c0.get("policy")
            if ctl_pol in ("bc_neural", "rules"):
                if ctl_pol == "rules":
                    pname = "rules"; pol, veto = S.RulesPolicy(), True
                    label_map[pname] = "Hand-coded rules baseline"
                else:
                    pname = "bc_neural"; pol, veto = policies["neural_veto"]
                    label_map[pname] = "BC neural policy + mechanics mask"
            else:
                pname = "rl_best" if ctl_pol == "rl_best" else "rl_latest"
                trained = load_trained(pname[3:])
                if trained is not None:
                    pol, rounds = trained; veto = False
                    label_map[pname] = f"{'Best checked' if pname == 'rl_best' else 'Newest'} robot, {rounds:,} rounds trained"
                else:
                    pname = "bc_neural"; pol, veto = policies["neural_veto"]
                    label_map[pname] = "BC neural policy + mechanics mask"
            seed = args.seed + ep_idx * 37
            m = S.get_map(seed)
            state_box = {"last": None}
            frames = collections.deque(maxlen=128)  # every step of the last moments, so the page can play them evenly

            def snap(d):
                while True:
                    c = read_control()
                    paused = bool(c.get("paused", False))
                    try:
                        sp = float(c.get("speed", args.speed))
                    except Exception:
                        sp = float(args.speed)
                    sp = max(0.25, min(16.0, sp))
                    ctl_state["speed"] = sp
                    try:
                        rq = int(c.get("reset", 0) or 0)
                        sq = int(c.get("step", 0) or 0)
                    except Exception:
                        rq, sq = 0, 0
                    if rq != ctl_state["reset"]:
                        ctl_state["reset"] = rq
                        raise ResetEpisode()
                    if not paused:
                        break
                    if sq != ctl_state["step"]:
                        ctl_state["step"] = sq
                        break
                    time.sleep(0.05)
                doc = dict(d)
                doc["walls"] = walls_for(m)
                doc["real_map"] = bool(getattr(m, "real", False))
                doc["map_label"] = (getattr(m, "real_level", "?") + " / " + getattr(m, "real_session", "?")) if getattr(m, "real", False) else "synthetic grid"
                doc["map_source"] = getattr(m, "real_source", "synthetic")
                doc["spawn"] = [round(m.spawn[0] * S.CELL, 2), round(m.spawn[1] * S.CELL, 2)]
                doc["policy"] = pname
                doc["policy_label"] = label_map[pname]
                doc["episode"] = ep_idx + 1
                doc["scenario"] = scen
                doc["ts"] = time.time()
                doc["speed"] = round(ctl_state["speed"], 2)
                doc["stats"] = stats_snapshot()
                doc["episode_done"] = False
                now = time.time(); p = d["player"]
                frames.append((now, [d["t"], p["x"], p["z"], [[e["id"], e["x"], e["z"], e["heading"]] for e in d["enemies"]]]))
                doc["frames"] = [f for at, f in frames if now - at < 0.7]
                state_box["last"] = doc
                write_snapshot(doc)
                time.sleep(0.1 / max(0.25, ctl_state["speed"]))

            try:
                r = S.run_episode(seed, S.SCENARIOS[scen], pol, use_veto=veto, snap_cb=snap)
            except ResetEpisode:
                time.sleep(0.15)
                continue
            done = dict(state_box["last"] or {})
            done.update({"policy": pname, "policy_label": label_map[pname], "episode": ep_idx + 1,
                         "scenario": scen, "ts": time.time(), "episode_done": True,
                         "result": {"alive": r["alive"], "delivered": r["delivered"], "reward": round(r["reward"], 3),
                                    "t": round(r["t"], 1), "hp": round(r.get("hp", 0), 1)},
                         "stats": stats_snapshot()})
            write_snapshot(done)
            SHOWCASE["result"] = done["result"]; SHOWCASE["scenario"] = scen; SHOWCASE["episode"] = ep_idx + 1
            ep_idx += 1
            time.sleep(1.5)  # leave the outcome on screen
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()


if __name__ == "__main__":
    main()
