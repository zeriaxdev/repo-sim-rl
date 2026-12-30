#!/usr/bin/env python3
"""Extract 10-30 Hz human encounter tracks from real game telemetry and compare
against simulator samples (#5).

The earlier parity report used short human_enemy_episodes.json snippets (1-29
per enemy). This tool reads the raw metalport telemetry (actions.jsonl +
entities.jsonl) from a tail window, aligns the local player's action samples
with 2 Hz entity snapshots, and summarizes player speed/posture/distance around
ported enemies for calibration against the simulator.

It is calibration only: different levels/maps and no exact LOS/map alignment.
Usage:
  python tools/human_track_parity.py --write
  python tools/human_track_parity.py --max-mb 200 --write
"""
from __future__ import annotations

import argparse
import bisect
import collections
import datetime as dt
import json
import math
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

TELEMETRY_DIR = Path.home() / "Library" / "Application Support" / "metalport" / "maunopotti3000"
DEFAULT_ENTITIES = TELEMETRY_DIR / "entities.jsonl"
DEFAULT_ACTIONS = TELEMETRY_DIR / "actions.jsonl"
DEFAULT_POLICY = ROOT / "data" / "candidates"

NAME_TO_TYPE = {
    "trudge": "trudge", "robe": "robe", "headman": "headman", "huntsman": "huntsman",
    "snatcher": "snatcher", "cleanup crew": "cleanup", "bella": "bella", "clown": "clown",
}
TYPE_TO_SCENARIO = {
    "trudge": "trudge", "robe": "robe", "headman": "headman", "huntsman": "huntsman",
    "snatcher": "snatcher", "cleanup": "cleanup", "gnome": "gnomes",
}
PORTED = set(TYPE_TO_SCENARIO) | {"bella", "clown"}


def parse_ts(s):
    try:
        return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


def iter_tail_jsonl(path, max_mb=200):
    path = Path(path).expanduser()
    if not path.exists():
        return
    size = path.stat().st_size
    with open(path, "rb") as f:
        f.seek(max(0, size - int(max_mb * 1_000_000)))
        if f.tell() > 0:
            f.readline()  # skip partial line
        for raw in f:
            if not raw.startswith(b"{"):
                continue
            try:
                yield json.loads(raw)
            except Exception:
                continue


def extract_tracks(entities_path, actions_path, max_mb=200):
    """Return per-scenario summary of human samples near ported enemies.

    Player snapshots from actions.jsonl are aligned to the nearest entity
    snapshot (entity snapshots are ~2 Hz; actions are sampled faster).
    """
    actions = []
    for rec in iter_tail_jsonl(actions_path, max_mb):
        ts = parse_ts(rec.get("timestamp"))
        if ts is None:
            continue
        d = rec.get("data") or {}
        if d.get("is_local") is False:
            continue
        if not all(k in d for k in ("x", "z")):
            continue
        try:
            actions.append((ts, float(d["x"]), float(d["z"]), float(d.get("speed") or 0.0),
                            1.0 if d.get("crouching") else 0.0,
                            1.0 if d.get("sprinting") else 0.0,
                            1 if d.get("dead") else 0))
        except Exception:
            continue
    if not actions:
        return {"available": False, "reason": "no action samples with player position"}
    actions.sort(key=lambda r: r[0])
    ats = [r[0] for r in actions]

    per_type = collections.defaultdict(lambda: {
        "frames": 0, "near_frames": 0, "speed": [], "crouch": [], "sprint": [],
        "dist": [], "states": collections.Counter(), "levels": collections.Counter(),
        "last_ts": None, "duration": 0.0,
    })
    for rec in iter_tail_jsonl(entities_path, max_mb):
        ts = parse_ts(rec.get("timestamp"))
        if ts is None:
            continue
        d = rec.get("data") or {}
        enemies = d.get("enemies") or []
        if not enemies:
            continue
        idx = bisect.bisect_left(ats, ts)
        if idx <= 0:
            idx = 0
        elif idx >= len(ats):
            idx = len(ats) - 1
        elif abs(ats[idx - 1] - ts) < abs(ats[idx] - ts):
            idx -= 1
        if abs(ats[idx] - ts) > 0.35:
            continue
        _ts, px, pz, speed, crouch, sprint, dead = actions[idx]
        if dead:
            continue
        level = (d.get("run") or {}).get("level_name") or rec.get("level_id") or "?"
        for e in enemies:
            raw_name = str(e.get("enemy_name") or "").strip()
            typ = NAME_TO_TYPE.get(raw_name.lower())
            if not raw_name or not typ:
                # Rugrat is the game's gnome enemy; handle explicitly.
                if raw_name.lower() in ("rugrat", "gnome", "gnome?"):
                    typ = "gnome"
                else:
                    continue
            if e.get("dead") or str(e.get("state") or "") in ("Despawn", "Dead", "None"):
                continue
            if not typ:
                continue
            key = typ if typ in PORTED else None
            if not key:
                continue
            ex, ez = e.get("x"), e.get("z")
            if ex is None or ez is None:
                continue
            dist = math.hypot(float(ex) - px, float(ez) - pz)
            if dist > 15.0:
                # Still track state occupancy for roaming enemies inside 25m.
                if dist > 25.0:
                    continue
            rec_bucket = per_type[key]
            rec_bucket["frames"] += 1
            rec_bucket["states"][str(e.get("state") or "?")] += 1
            rec_bucket["levels"][level] += 1
            if rec_bucket["last_ts"] is not None:
                gapdt = ts - rec_bucket["last_ts"]
                if 0 < gapdt <= 1.0:
                    rec_bucket["duration"] += gapdt
            rec_bucket["last_ts"] = ts
            if dist <= 15.0:
                rec_bucket["near_frames"] += 1
                rec_bucket["speed"].append(speed)
                rec_bucket["crouch"].append(crouch)
                rec_bucket["sprint"].append(sprint)
                rec_bucket["dist"].append(dist)

    out = {}
    for typ, b in sorted(per_type.items()):
        if not b["frames"]:
            continue
        near = max(1, len(b["speed"]))
        out[typ] = {
            "enemy_type": typ,
            "frames": b["frames"],
            "near_frames_le15m": b["near_frames"],
            "duration_s": round(b["duration"], 1),
            "levels": dict(b["levels"].most_common(5)),
            "states": dict(b["states"].most_common(6)),
            "avg_speed_near": round(statistics.mean(b["speed"]), 3) if b["speed"] else None,
            "crouch_frac_near": round(statistics.mean(b["crouch"]), 3) if b["crouch"] else None,
            "sprint_frac_near": round(statistics.mean(b["sprint"]), 3) if b["sprint"] else None,
            "avg_min_dist": round(min(b["dist"]), 2) if b["dist"] else None,
            "avg_dist_near": round(statistics.mean(b["dist"]), 2) if b["dist"] else None,
            "samples_near": len(b["speed"]),
            "sufficient": len(b["speed"]) >= 50,
        }
    return {"available": True, "types": out, "action_samples": len(actions)}


def compare_with_sim(tracks, policy_path, sim_episodes=4):
    import live_parity as LP
    import train_rl_sim as T
    if not tracks.get("available"):
        return []
    policy = T.RLPolicy(path=policy_path)
    policy.sample_mode = False
    rows = []
    for typ, h in tracks["types"].items():
        scenario = TYPE_TO_SCENARIO.get(typ)
        if not scenario:
            continue
        s = LP.simulate_scenario(scenario, policy, episodes=sim_episodes, seed_base=920000)
        diffs = []
        if h.get("avg_speed_near") is not None and abs(h["avg_speed_near"] - s["avg_speed"]) > 1.0:
            diffs.append(f"speed {h['avg_speed_near']:.2f} vs {s['avg_speed']:.2f} m/s")
        if h.get("crouch_frac_near") is not None and abs(h["crouch_frac_near"] - s["crouch_frac"]) > 0.35:
            diffs.append(f"crouch {h['crouch_frac_near']:.2f} vs {s['crouch_frac']:.2f}")
        if h.get("sprint_frac_near") is not None and abs(h["sprint_frac_near"] - s["sprint_frac"]) > 0.35:
            diffs.append(f"sprint {h['sprint_frac_near']:.2f} vs {s['sprint_frac']:.2f}")
        rows.append({"enemy_type": typ, "scenario": scenario, "human": h, "sim": s,
                     "flags": diffs, "sufficient": h.get("sufficient", False)})
    return rows


def report_markdown(doc):
    lines = ["# Human 10Hz telemetry track calibration", "",
             f"Generated: {doc['generated_at']}", "",
             f"- Telemetry window: last {doc['max_mb']} MB · entities `{doc['entities_path']}` · actions `{doc['actions_path']}`",
             f"- Action samples loaded: {doc.get('action_samples', 0)}", "",
             "| Enemy | Human near frames | Duration s | Speed H/S | Crouch H/S | Sprint H/S | Min dist H/S | Levels | Flags |",
             "|---|---:|---:|---|---|---|---|---|---|"]
    for r in doc["comparisons"]:
        h, s = r["human"], r["sim"]
        flags = "; ".join(r["flags"]) if r["flags"] else "ok"
        if not r["sufficient"]:
            flags = ("INSUFFICIENT (<50 near frames); " + flags) if flags != "ok" else "INSUFFICIENT (<50 near frames)"
        hs = "—" if h.get("avg_speed_near") is None else f"{h['avg_speed_near']:.2f}"
        hc = "—" if h.get("crouch_frac_near") is None else f"{h['crouch_frac_near']:.2f}"
        hsp = "—" if h.get("sprint_frac_near") is None else f"{h['sprint_frac_near']:.2f}"
        hd = "—" if h.get("avg_min_dist") is None else f"{h['avg_min_dist']:.1f}"
        lines.append(
            f"| {r['enemy_type']} | {h['near_frames_le15m']} | {h['duration_s']:.1f} | {hs} / {s['avg_speed']:.2f} | "
            f"{hc} / {s['crouch_frac']:.2f} | {hsp} / {s['sprint_frac']:.2f} | {hd} / {s['avg_min_dist']:.1f} m | "
            f"{', '.join(h['levels'].keys())} | {flags} |"
        )
    if not doc["comparisons"]:
        lines.append("| — | — | — | — | — | — | — | — | no ported enemy telemetry in window |")
    human_only = [t for t in doc.get("human_only") or []]
    if human_only:
        lines += ["", "Ported enemies seen in human telemetry without a simulator scenario:", ""]
        for t in human_only:
            lines.append(f"- {t['enemy_type']}: {t['near_frames_le15m']} near frames, speed {t.get('avg_speed_near')}, crouch {t.get('crouch_frac_near')}, levels {list(t['levels'].keys())}")
    lines += ["", "## Notes", "",
              "- Telemetry entity snapshots are ~2 Hz; player action samples are aligned to the nearest entity snapshot (±0.35 s).",
              "- Human sessions are on live multiplayer levels/maps different from the Desert dump; this is behavioural calibration, not byte-for-byte engine parity, and does not prove live parity.",
              "- Sim samples use the current candidate policy and deterministic held-out seeds with no mechanics veto.", ""]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--entities", default=str(DEFAULT_ENTITIES))
    ap.add_argument("--actions", default=str(DEFAULT_ACTIONS))
    ap.add_argument("--max-mb", type=float, default=200.0)
    ap.add_argument("--policy", default=None, help="candidate policy JSON (default newest in data/candidates)")
    ap.add_argument("--sim-episodes", type=int, default=4)
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    policy_path = Path(args.policy) if args.policy else None
    if policy_path is None:
        cands = sorted((ROOT / "data" / "candidates").glob("*.json"), key=lambda p: p.stat().st_mtime)
        if cands:
            policy_path = cands[-1]
    if policy_path is None or not policy_path.exists():
        policy_path = ROOT / "data" / "decision_policy.json"
    tracks = extract_tracks(args.entities, args.actions, args.max_mb)
    comparisons = compare_with_sim(tracks, policy_path, args.sim_episodes) if tracks.get("available") else []
    compared = {r["enemy_type"] for r in comparisons}
    human_only = [v for k, v in (tracks.get("types") or {}).items() if k not in compared]
    doc = {
        "schema": "repo.human_track_parity.v1",
        "generated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "entities_path": str(args.entities),
        "actions_path": str(args.actions),
        "max_mb": args.max_mb,
        "policy_path": str(policy_path),
        "available": tracks.get("available", False),
        "reason": tracks.get("reason"),
        "action_samples": tracks.get("action_samples", 0),
        "comparisons": comparisons,
        "human_only": human_only,
        "tracks": tracks,
    }
    md = report_markdown(doc)
    if args.write:
        docs = ROOT / "docs"
        (docs / "human_track_parity.md").write_text(md)
        (docs / "human_track_parity.json").write_text(json.dumps(doc, indent=2))
        print(f"wrote {docs / 'human_track_parity.md'} and .json")
    print(json.dumps(doc, indent=2) if args.json else md)


if __name__ == "__main__":
    main()
