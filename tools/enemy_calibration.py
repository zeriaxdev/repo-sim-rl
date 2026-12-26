#!/usr/bin/env python3
"""Calibrate enemy profiles from real local telemetry + map dumps (read-only).

Reads (if present):
  ~/Library/Application Support/metalport/maunopotti3000/entities.jsonl
  ~/Library/Application Support/metalport/maunopotti3000/events.jsonl
  ~/Library/Application Support/metalport/repo-bot/maps/*.json
  ~/Library/Application Support/metalport/repo-bot/bot_events.jsonl

Writes docs/enemy_calibration.json and docs/enemy_calibration.md with:
  - enemy frequency ranking (unique instances, snapshots, map-dump presence)
  - observed runtime health_max / prefab / states / robust speed stats
  - observed damage values from player_damaged events (when enemy_name present)
  - port coverage (state machine vs conservative generic profile)

Usage: python tools/enemy_calibration.py
"""
from __future__ import annotations

import collections
import datetime as dt
import json
import os
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import sim_repo as S  # noqa: E402

TELEMETRY = Path.home() / "Library" / "Application Support" / "metalport" / "maunopotti3000"
BOT_DIR = Path.home() / "Library" / "Application Support" / "metalport" / "repo-bot"
DOCS = ROOT / "docs"

SM_KEYS = {
    "trudge": "TrudgeSM (repo_enemies)", "gnome": "GnomeSM (repo_enemies)",
    "robe": "RobeSM (repo_enemies_extra)", "huntsman": "HunterSM (repo_enemies_extra)",
    "cleanup": "BombThrowerSM (repo_enemies_extra)", "bella": "BeamerSM (repo_enemies_extra)",
    "headman": "HeadmanSM (repo_enemies_extra)", "snatcher": "SnatcherSM (repo_enemies_extra)",
    "animal": "AnimalSM (repo_enemies_new)", "reaper": "RunnerSM (repo_enemies_new)",
    "rugrat": "ValuableThrowerSM (repo_enemies_new)", "spewer": "SlowMouthSM (repo_enemies_new)",
    "duck": "DuckSM (repo_enemies_new)", "tick": "TickSM (repo_enemies_new)",
    "shadow": "ThinManSM (repo_enemies_new)", "peeper": "CeilingEyeSM (repo_enemies_new)",
    "elsa": "ElsaSM big-form approximation (repo_enemies_new)",
    "oogly": "OoglySM simplified teleport/dive (repo_enemies_new)",
}


def robust_speeds(samples):
    a = sorted(v for v in samples if 0.0 <= v <= 15.0)  # drop teleport bursts
    if not a:
        return None

    def pct(p):
        return round(a[min(len(a) - 1, int(p * len(a)))], 2)
    return {"n": len(a), "median": round(statistics.median(a), 2), "p90": pct(0.9), "p99": pct(0.99)}


def main():
    DOCS.mkdir(exist_ok=True)
    stats = collections.defaultdict(lambda: {
        "instances": set(), "snapshots": 0, "states": collections.Counter(),
        "speeds": collections.defaultdict(list), "health_max": collections.Counter(),
        "enemy_type": collections.Counter(), "prefab": collections.Counter(),
        "levels": collections.Counter(),
    })
    damage = collections.defaultdict(collections.Counter)
    files = {}
    ent = TELEMETRY / "entities.jsonl"
    ev = TELEMETRY / "events.jsonl"
    if ent.exists():
        files["entities"] = {"path": str(ent), "size_mb": round(ent.stat().st_size / 1e6, 1),
                             "mtime": dt.datetime.fromtimestamp(ent.stat().st_mtime).isoformat(timespec="seconds")}
        for line in open(ent, errors="replace"):
            try:
                d = json.loads(line)
            except Exception:
                continue
            data = d.get("data") or {}
            lvl = (data.get("run") or {}).get("level_name") or "?"
            for e in data.get("enemies") or []:
                nm = e.get("enemy_name") or e.get("prefab_name") or "?"
                st = stats[nm]
                st["instances"].add(e.get("instance_id"))
                st["states"][e.get("state") or "?"] += 1
                st["health_max"][e.get("health_max")] += 1
                st["enemy_type"][e.get("enemy_type")] += 1
                st["prefab"][e.get("prefab_name") or "?"] += 1
                st["levels"][lvl] += 1
                if (e.get("state") or "") != "Despawn":
                    st["snapshots"] += 1
                    sp = e.get("speed")
                    if isinstance(sp, (int, float)):
                        st["speeds"][e.get("state") or "?"].append(float(sp))
    if ev.exists():
        files["events"] = {"path": str(ev), "size_mb": round(ev.stat().st_size / 1e6, 1),
                           "mtime": dt.datetime.fromtimestamp(ev.stat().st_mtime).isoformat(timespec="seconds")}
        for line in open(ev, errors="replace"):
            try:
                d = json.loads(line)
            except Exception:
                continue
            if d.get("type") == "player_damaged":
                x = d.get("data") or {}
                nm = x.get("enemy_name") or x.get("enemy_prefab")
                if nm:
                    damage[nm][x.get("damage")] += 1

    map_counts = collections.Counter()
    maps_dir = BOT_DIR / "maps"
    map_files = sorted(maps_dir.glob("*.json")) if maps_dir.exists() else []
    for f in map_files:
        try:
            d = json.loads(f.read_text())
        except Exception:
            continue
        for e in d.get("enemies_at_dump") or []:
            map_counts[e.get("name") or "?"] += 1

    bot_decisions = collections.Counter()
    be = BOT_DIR / "bot_events.jsonl"
    if be.exists():
        files["bot_events"] = {"path": str(be), "size_mb": round(be.stat().st_size / 1e6, 1)}
        for line in open(be, errors="replace"):
            try:
                d = json.loads(line)
            except Exception:
                continue
            if d.get("type") == "bot_decision":
                bot_decisions[(d.get("data") or {}).get("enemy") or "?"] += 1

    enemies = []
    for nm, st in sorted(stats.items(), key=lambda kv: (-len(kv[1]["instances"]), -kv[1]["snapshots"])):
        key = S.enemy_key(nm)
        by_state = {}
        for state, arr in sorted(st["speeds"].items(), key=lambda kv: -len(kv[1])):
            if len(arr) >= 5:
                by_state[state] = robust_speeds(arr)
        enemies.append({
            "enemy_name": nm,
            "mapped_key": key,
            "port_status": SM_KEYS.get(key, "generic conservative profile" if key in S.ENEMIES else "UNMAPPED"),
            "state_machine": key in SM_KEYS,
            "instances": len(st["instances"]),
            "snapshots_non_despawn": st["snapshots"],
            "map_dump_presence": int(map_counts.get(nm, 0)),
            "bot_decisions": int(bot_decisions.get(nm, 0)),
            "health_max": {str(k): v for k, v in st["health_max"].most_common(3)},
            "enemy_type": {str(k): v for k, v in st["enemy_type"].most_common(3)},
            "prefab": {str(k): v for k, v in st["prefab"].most_common(2)},
            "levels": {str(k): v for k, v in st["levels"].most_common(6)},
            "states": {str(k): v for k, v in st["states"].most_common(8)},
            "speed_by_state": by_state,
            "damage_events": {str(k): v for k, v in collections.Counter(damage.get(nm, {})).most_common()},
        })

    # Roster names present in map dumps but not in telemetry samples.
    seen_names = set(stats)
    for nm, c in map_counts.most_common():
        if nm not in seen_names:
            key = S.enemy_key(nm)
            enemies.append({
                "enemy_name": nm, "mapped_key": key,
                "port_status": SM_KEYS.get(key, "generic conservative profile" if key in S.ENEMIES else "UNMAPPED"),
                "state_machine": key in SM_KEYS, "instances": 0, "snapshots_non_despawn": 0,
                "map_dump_presence": int(c), "bot_decisions": int(bot_decisions.get(nm, 0)),
                "health_max": {}, "enemy_type": {}, "prefab": {}, "levels": {}, "states": {},
                "speed_by_state": {}, "damage_events": {},
            })

    total_inst = sum(e["instances"] for e in enemies)
    sm_inst = sum(e["instances"] for e in enemies if e["state_machine"])
    total_maps = sum(e["map_dump_presence"] for e in enemies)
    sm_maps = sum(e["map_dump_presence"] for e in enemies if e["state_machine"])
    # Human movement calibration from actions.jsonl (local-only raw telemetry).
    human = {}
    act = TELEMETRY / "actions.jsonl"
    if act.exists():
        buckets = collections.defaultdict(list)
        seen = 0
        for line in open(act, errors="replace"):
            seen += 1
            if seen > 250000:
                break
            try:
                d = json.loads(line)
            except Exception:
                continue
            x = d.get("data") or {}
            if not x.get("is_local"):
                continue
            sp = x.get("speed") or 0.0
            if not (0.0 < sp <= 10.0):
                continue
            key = ("crouch" if x.get("crouching") else
                   ("sprint" if x.get("sprinting") else
                    ("carry" if x.get("grabbing") else "walk")))
            buckets[key].append(float(sp))
        for k, arr in buckets.items():
            if len(arr) >= 100:
                arr.sort()
                human[k] = {"n": len(arr), "median": round(statistics.median(arr), 2),
                            "p90": round(arr[int(0.9 * (len(arr) - 1))], 2)}
    summary = {
        "schema": "repo.enemy_calibration.v1",
        "human_movement": human,
        "generated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "telemetry_files": files,
        "map_dumps": len(map_files),
        "enemy_names_observed": len(enemies),
        "state_machine_coverage_by_instances": round(sm_inst / max(1, total_inst), 3),
        "state_machine_coverage_by_map_presence": round(sm_maps / max(1, total_maps), 3),
        "mapped_enemy_keys": sorted(S.ENEMIES),
        "enemies": enemies,
    }
    (DOCS / "enemy_calibration.json").write_text(json.dumps(summary, indent=2) + "\n")

    lines = [
        "# Enemy calibration from real telemetry and map dumps", "",
        f"Generated: {summary['generated_at']} (read-only local telemetry, not shipped).", "",
        f"- Map dumps scanned: {len(map_files)}",
        f"- Enemy names observed: {len(enemies)}",
        f"- State-machine port coverage: **{summary['state_machine_coverage_by_instances']:.1%}** of telemetry enemy instances, "
        f"**{summary['state_machine_coverage_by_map_presence']:.1%}** of map-dump enemy presence",
        "- Constants in sim: script literals 1:1; prefab serialized values remain APPROX, using these observed ranges where available.", "",
        "| Enemy | key | port | inst | snaps | maps | HP max | top states | observed speed med/p90 (m/s) | damage events |",
        "|---|---|---|---:|---:|---:|---|---|---|---|",
    ]
    for e in enemies:
        states = ", ".join(f"{k}:{v}" for k, v in list(e["states"].items())[:3])
        sp = []
        for state, d in list(e["speed_by_state"].items())[:2]:
            sp.append(f"{state} {d['median']}/{d['p90']}")
        dmg = ", ".join(f"{k}x{v}" for k, v in list(e["damage_events"].items())[:4])
        port = "SM" if e["state_machine"] else ("generic" if e["mapped_key"] in S.ENEMIES else "UNMAPPED")
        lines.append(
            f"| {e['enemy_name']} | `{e['mapped_key']}` | {port} | {e['instances']} | {e['snapshots_non_despawn']} | "
            f"{e['map_dump_presence']} | {next(iter(e['health_max']), '?')} | {states} | {'; '.join(sp)} | {dmg} |")
    lines += [
        "", "## Notes", "",
        "- Speed stats exclude >15 m/s teleport/spawn spikes and Despawn state.",
        "- `player_damaged` events usually lack `enemy_name` (only 18/75 include it in the current telemetry); those with names are listed.",
        "- Human movement samples (local actions.jsonl, first 250k lines, speed 0-10 m/s): " +
        ", ".join(f"{k} median {v['median']} / p90 {v['p90']} m/s (n={v['n']})" for k, v in human.items()) + ".",
        "- Map dumps (`maps/*.json`) are all Desert; telemetry covers Arctic/Manor/Museum/Wizard sessions, hence different rosters.",
        "- Remaining roster entries without a dedicated state machine still map to a conservative armed/cover-class profile; unknown names map to `unknown`, never `headman`.",
        "",
    ]
    (DOCS / "enemy_calibration.md").write_text("\n".join(lines))
    print(f"wrote {DOCS/'enemy_calibration.json'} + .md; names={len(enemies)} sm_instance_cov={summary['state_machine_coverage_by_instances']:.1%}")


if __name__ == "__main__":
    main()
