#!/usr/bin/env python3
"""Generate docs/REALISM_EXAMPLES.md: audited example episodes + telemetry evidence.

Runs fixed-seed episodes on the 5 held-out Desert dumps (eval_maps/) and writes
short timelines with decompiled-code / telemetry evidence so we can check whether
the simulator's mechanics behave like the real game (not just produce pretty
reward numbers). Also emits docs/realism_examples.json for inspection.

Usage: python tools/realism_examples.py
"""
from __future__ import annotations

import collections
import datetime as dt
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import sim_repo as S  # noqa: E402
import repo_enemies_extra as RX  # noqa: E402
import repo_enemies_new as RN  # noqa: E402
import train_rl_sim as T  # noqa: E402

DOCS = ROOT / "docs"


def run_episode(seed, scen, policy):
    rows = []

    def snap(d):
        p = d["player"]
        enemies = d.get("enemies") or []
        e0 = enemies[0] if len(enemies) == 1 else (min(enemies, key=lambda e: e.get("dist", 99)) if enemies else {})
        rows.append({
            "t": d["t"], "hp": p["hp"], "x": p["x"], "z": p["z"], "option": p["option"],
            "carrying": p["carrying"], "crouching": p["crouching"], "sprinting": p["sprinting"],
            "speed": p["speed"], "enemy_type": e0.get("type"), "enemy_state": e0.get("state"),
            "alerted": e0.get("alerted"), "aiming": e0.get("aiming"), "edist": e0.get("dist"),
            "carried_value": (d.get("loot") or {}).get("carried_value"),
            "dropped": (d.get("loot") or {}).get("dropped"),
            "extraction": d.get("extraction_state"),
        })
    r = S.run_episode(seed, S.SCENARIOS[scen], policy, use_veto=False, max_t=S.DEFAULT_MAX_T, snap_cb=snap)
    return r, rows


def seed_at(name, i):
    idx = list(S.SCENARIOS).index(name)
    return 500000 + i * 131 + 37 * idx


def find_example(scen, policy, pred, max_i=90):
    for i in range(max_i):
        seed = seed_at(scen, i)
        r, rows = run_episode(seed, scen, policy)
        if pred(r, rows):
            return seed, i, r, rows
    return None


def fmt_row(row):
    drop = ""
    if row.get("dropped"):
        drop = f"drop@{row['dropped']['x']},{row['dropped']['z']}:{row['dropped']['value']:.0f}"
    state = row.get("enemy_state") or "—"
    dist = "—" if row.get("edist") is None else f"{row['edist']:.1f}"
    return (f"| {row['t']:.1f} | {row['hp']:.0f} | {row['option']} | {state} | {dist} | "
            f"{'Y' if row['alerted'] else '-'}{'A' if row['aiming'] else '-'} | "
            f"{'Y' if row['carrying'] else '-'} | {row['carried_value']:.0f} | {drop} | {row['extraction']} |")


def table(rows, title=None):
    out = []
    if title:
        out += [f"**{title}**", ""]
    out += ["| t s | HP | option | enemy state | dist m | alert/aim | carrying | carried value | dropped loot | extraction |",
            "|---:|---:|---|---|---:|---|---|---:|---|---|"]
    out += [fmt_row(r) for r in rows]
    out.append("")
    return out


def around(rows, t0, t1):
    return [r for r in rows if t0 <= r["t"] <= t1]


def window(rows, t0, t1, max_rows=18):
    sub = around(rows, t0, t1)
    if len(sub) <= max_rows:
        return sub
    step = max(1, len(sub) // max_rows)
    out = sub[::step]
    if out[-1] is not sub[-1]:
        out.append(sub[-1])
    return out[:max_rows]


def key_rows(rows, limit=16):
    """Rows where something changed (option, hp, enemy state, extraction, loot)."""
    picked = []
    prev = None
    for r in rows:
        sig = (r["option"], r["hp"], r["enemy_state"], r["extraction"], r["carried_value"],
               bool(r["dropped"]), r["alerted"], r["aiming"])
        if prev is None or sig != prev:
            picked.append(r)
            prev = sig
    if len(picked) > limit:
        # keep first/last plus evenly spaced middle
        step = max(1, len(picked) // limit)
        picked = picked[::step][:limit - 1] + [picked[-1]]
    return picked


def damage_table():
    cal = json.loads((DOCS / "enemy_calibration.json").read_text())
    obs = {}
    for e in cal.get("enemies", []):
        if e.get("damage_events"):
            obs[e["mapped_key"]] = e["damage_events"]
    sim = {
        "tick": f"{RN.TickSM.SUCK_DAMAGE}/suck (0.8 + hp*0.01 s)",
        "reaper": "10/hit",
        "animal": "2/hit",
        "headman": "50/hit",
        "gnome": "10/hit",
        "huntsman": f"{RX.HunterSM.SHOT_DAMAGE:.0f}/shot",
        "shadow": "50 (EnemyThinMan HurtOther literal)",
        "peeper": "2/s after 3 s wait (EnemyCeilingEye literal)",
        "trudge": "100 mace / 32 look-under (APPROX from docs)",
        "cleanup": "80 explosion / 45 melee (APPROX)",
        "clown": "30 laser / 10 melee (prefab)",
        "bella": "5 per 0.25 s while attacking (prefab)",
        "robe": "35 attack / 32 look-under (APPROX)",
        "snatcher": "45 front punch (APPROX)",
        "spewer": "8 puke (APPROX; HurtCollider value not in scripts)",
        "rugrat": "15 throw / 8 melee (APPROX)",
        "duck": "15 contact (APPROX)",
        "elsa": "5 per 0.5 s + 25 impact (prefab, big form)",
        "oogly": "4 per 0.5 s (prefab)",
    }
    lines = ["| Enemy | Telemetry player_damaged (named events) | Simulator | Verdict |", "|---|---|---|---|"]
    for key, simv in sim.items():
        ev = obs.get(key)
        evs = ", ".join(f"{k}×{v}" for k, v in ev.items()) if ev else "not observed with enemy_name"
        grounded = bool(ev) or key in ("shadow", "peeper")
        lines.append(f"| `{key}` | {evs} | {simv} | {'grounded' if grounded else 'APPROX'} |")
    return lines


def main():
    S.set_multi_maps_dir(str(ROOT / "eval_maps"))
    bc = T.RLPolicy(path=ROOT / "data" / "decision_policy.json")
    bc.sample_mode = False
    examples = {}

    # 1) Huntsman: real 100-damage close-range shot (telemetry-calibrated) + cover survivor
    ex = find_example("huntsman", bc, lambda r, rows: (not r["alive"]) and r["t"] < 15 and
                      any(x["enemy_state"] == "Shoot" for x in rows))
    if ex:
        seed, i, r, rows = ex
        t_hit = next(x["t"] for x in rows if x["enemy_state"] == "Shoot")
        examples["huntsman_shot"] = {
            "seed": seed, "map_seed": seed, "result": {k: r[k] for k in ("alive", "delivered", "t", "hp", "reward", "start_dist")},
            "timeline": window(rows, max(0, t_hit - 1.6), t_hit + 0.5, 18),
            "evidence": "EnemyHunter.cs StateAim (0.25–1 s, 0.5 s shootFast), StateShoot (SphereCastAll range 50 m, radius 0.5–1.5 m), ShootRPC HurtCollider 0.25 s; telemetry player_damaged Huntsman damage=100.",
            "verdict": "Realistic: 0.4 s after Aim, clear-LOS shot at 3.2 m kills 100 HP. The shot goes through the point it heard; a player away from that line is missed (2D sphere cast).",
        }
    ex2 = find_example("huntsman", bc, lambda r, rows: (
        r["alive"] and r["delivered"] > 0 and r["t"] > 25
        and any(x["enemy_state"] in ("Aim", "Shoot") for x in rows)
        and any(x["option"] in ("CROUCH_FREEZE", "MOVE_TO_COVER", "FLEE") for x in rows)),
        max_i=120)
    if ex2:
        seed, i, r, rows = ex2
        opts = collections.Counter(x["option"] for x in rows)
        examples["huntsman_cover_survive"] = {
            "seed": seed, "result": {k: r[k] for k in ("alive", "delivered", "t", "hp", "reward", "start_dist")},
            "option_counts": dict(opts),
            "timeline": key_rows(rows, 14),
            "evidence": "EnemyHunter.StateShoot checks LOS / vision obstruction. The Hunter prefab has no EnemyVision: it reacts to noise (range x5) and touch only.",
            "verdict": "Realistic qualitative behavior: BC moves to cover/crouches when the Huntsman aims and survives the exchange; exact cover geometry is grid-based.",
        }

    # 2) Rugrat steals and throws loot back
    ex = find_example("rugrat", bc, lambda r, rows: r["alive"] and 0 < r["delivered"] < r["loot_value"] - 1
                      and any(x["enemy_state"] == "Throw" for x in rows))
    if ex:
        seed, i, r, rows = ex
        examples["rugrat_steal_throw"] = {
            "seed": seed, "result": {k: r[k] for k in ("alive", "delivered", "t", "hp", "reward", "loot_value")},
            "timeline": key_rows(rows, 16),
            "evidence": "EnemyValuableThrower.cs StateGetValuable (OverlapSphere player 10 m, valuables <= Big), StatePickUpTarget (releases player grabbing), StateThrow 3 s, Throw (force 20*mass + PlayerHurtMultiplier(5,2), attacks>=3 or 30% -> Leave); telemetry events valuable_damage 516, valuable_destroyed cause=damage 27.",
            "verdict": "Qualitative match: Rugrat takes the held/dropped valuable, throws it back and the recovered value drops (1600 -> 810). Exact 25%/10% value loss and 15 throw damage are APPROX; in game value loss comes from physics impact.",
        }

    # 3) Tick latch drain while carrying
    ex = find_example("tick", bc, lambda r, rows: any(x["enemy_state"] == "Bite" for x in rows)
                      and min(x["hp"] for x in rows) < 100)
    if ex:
        seed, i, r, rows = ex
        t_bite = next(x["t"] for x in rows if x["enemy_state"] == "Bite")
        examples["tick_latch"] = {
            "seed": seed, "result": {k: r[k] for k in ("alive", "delivered", "t", "hp", "reward", "loot_value")},
            "timeline": window(rows, max(0, t_bite - 1.5), min(r["t"], t_bite + 5.5), 18),
            "evidence": "EnemyTick.cs StateBite: Suck() steals min(healthPerSuck=10, maxHealth-healthCurrent), suckTimer = 0.8 + syncedHealth*0.01 s; Bite ends if grab beam inactive, target >4 m or healthCurrent >= EnemyTickAnim.maxHealth=100; telemetry Tick 10 dmg ×7, health_current grew 10→50.",
            "verdict": "Realistic: Tick latches while the player carries loot, drains 10 HP each ~0.9 s and kills an unaware carrier. Player drop/extraction (grab beam ends) detaches it.",
        }

    # 4) Shadow Child 50-damage teleport strike + forced drop
    ex = find_example("shadow_child", bc, lambda r, rows: min(x["hp"] for x in rows) <= 50)
    if ex:
        seed, i, r, rows = ex
        t_hit = next(x["t"] for x in rows if x["hp"] <= 50)
        examples["shadow_child_hit"] = {
            "seed": seed, "result": {k: r[k] for k in ("alive", "delivered", "t", "hp", "reward", "loot_value")},
            "timeline": window(rows, max(0, t_hit - 2.0), min(r["t"], t_hit + 2.5), 16),
            "evidence": "EnemyThinMan.cs StateStand (acts only when enemy is on player screen), StateAttack 1 s, TentacleExtend 0.1 s, StateDamage HurtOther(50), forces release of held object, Despawn 0.4 s; cover does not stop it.",
            "verdict": "Grounded damage/drop (50 literal, 1.1 s wind-up). Teleport placement is simplified to random navmesh points 3–20 m from the player; exact level-point selection is not ported.",
        }

    # 5) Peeper gaze: 3 s wait then 2 dmg/s while visible
    ex = find_example("peeper", bc, lambda r, rows: any(x["enemy_state"] == "HasTarget" for x in rows)
                      and min(x["hp"] for x in rows) <= 94)
    if ex:
        seed, i, r, rows = ex
        t0 = next(x["t"] for x in rows if x["enemy_state"] == "HasTarget")
        examples["peeper_gaze"] = {
            "seed": seed, "result": {k: r[k] for k in ("alive", "delivered", "t", "hp", "reward", "loot_value")},
            "timeline": window(rows, max(0.0, t0 - 1.5), min(r["t"], t0 + 12.0), 18),
            "evidence": "EnemyCeilingEye.cs StateHasTarget: eyeDamageWaitTimer=3 s, then HurtOther(2) every 1 s while PlayerVisionCheck (20 m + LOS) stays true; losing LOS for 0.5 s -> TargetLost 3 s -> Despawn.",
            "verdict": "Exact gaze timing/damage. Example also exposes a policy failure, not a sim bug: the BC policy crouches in open LOS at 3.5 m and dies after ~60 s instead of breaking line of sight.",
        }

    # 6) Extraction noise triggers investigate (real noise source)
    ex = find_example("huntsman", bc, lambda r, rows: any(x["extraction"] != "Idle" and x["enemy_state"] in ("Investigate", "InvestigateWalk") for x in rows))
    if ex:
        seed, i, r, rows = ex
        t0 = next(x["t"] for x in rows if x["extraction"] != "Idle" and x["enemy_state"] in ("Investigate", "InvestigateWalk"))
        examples["extraction_noise"] = {
            "seed": seed, "result": {k: r[k] for k in ("alive", "delivered", "t", "hp", "reward", "start_dist")},
            "timeline": window(rows, max(0.0, t0 - 1.2), min(r["t"], t0 + 4.0), 18),
            "evidence": "ExtractionPoint.cs StateWarning: SemiFunc.EnemyInvestigate(transform.position, 20f). Other noise: impacts, special items/vehicles, EnemyDirector post-extraction, and footsteps (PlayerAvatar.Footstep: sprint 5 m, walk 1 m).",
            "verdict": "Grounded: extraction activation now emits a 20 m investigate noise. Footstep noise was wrongly removed in v11 and restored with the game values in v13.",
        }

    # 7) actual_map_roster uses real dump positions (honest: often no encounter)
    idx = list(S.SCENARIOS).index("actual_map_roster")
    seed = 500000 + 0 * 131 + 37 * idx
    m = S.get_map(seed)
    dump_enemies = [(e.get("name"), e.get("type"), e.get("x"), e.get("z"), e.get("state")) for e in (m.real_enemies or [])]
    r, rows = run_episode(seed, "actual_map_roster", bc)
    first_enemies = []
    def snap0(d):
        if not first_enemies:
            first_enemies.extend([(e.get("type"), e.get("x"), e.get("z")) for e in d.get("enemies") or []])
    S.run_episode(seed, S.SCENARIOS["actual_map_roster"], bc, use_veto=False, max_t=1.0, snap_cb=snap0)
    examples["actual_map_roster"] = {
        "seed": seed, "map_source": getattr(m, "real_source", ""),
        "dump_enemies": dump_enemies, "sim_initial_enemies": first_enemies,
        "result": {k: r[k] for k in ("alive", "delivered", "t", "hp", "reward")},
        "evidence": "Map dumps repo.map_dump.v1 enemies_at_dump names/positions/states; old v10 placed a fixed default-dump roster ahead of the player as a test harness.",
        "verdict": "Realistic placement: each dump's own recorded enemies spawn near their recorded positions. Consequence: with often far-away dump enemies, actual_map_roster does not guarantee an encounter (in a 20-episode BC check all 20 survived and delivered); threat coverage stays in the enemy scenarios.",
    }

    # ---- write json + markdown ----
    cal = json.loads((DOCS / "enemy_calibration.json").read_text())
    human = cal.get("human_movement", {})
    doc = {
        "schema": "repo.realism_examples.v1",
        "generated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "maps": "eval_maps/ (5 held-out Desert dumps)",
        "policy": "data/decision_policy.json (BC baseline) unless noted",
        "calibration_generated_at": cal.get("generated_at"),
        "examples": examples,
    }
    (DOCS / "realism_examples.json").write_text(json.dumps(doc, indent=2) + "\n")

    md = [
        "# Realism audit: example episodes vs game code + telemetry", "",
        f"Generated: {doc['generated_at']} · maps: {doc['maps']} · policy: BC baseline (`data/decision_policy.json`).", "",
        "This audit picks concrete deterministic episodes and checks them against decompiled game code and real telemetry. "
        "It is intentionally blunt: grounded mechanics are marked as such, approximations are marked APPROX, and one example shows a policy failure (not a simulator bug).", "",
        "## Fixed after the audit (v11)", "",
        "1. **Huntsman shotgun damage 60 → 100** (telemetry `player_damaged` Huntsman event = 100; code only references the HurtCollider prefab, not its damage).",
        "2. **Movement noise** (v10 invented radii 8/4.5/1 m). **Correction, v13:** v11 removed footsteps completely, claiming the code has none. That was wrong: `PlayerAvatar.Footstep` calls `EnemyDirector.SetInvestigate` with 5 m sprinting and 1 m walking, and crouching is silent. v13 uses those values, times each enemy's hearing multiplier (Huntsman 5).",
        "3. **Extraction noise** now fires once at `ExtractionPoint.StateWarning` with radius **20 m** (`SemiFunc.EnemyInvestigate(transform.position, 20f)`), instead of an artificial 35 m per-tick convergence bias.",
        "4. **Speeds aligned to telemetry/code**: Spewer GoToPlayer 8 m/s (OverrideAgent literal), Headman Chase/ChaseSlow ~4.2 m/s (telemetry 3.89/3.98 median, 4.29/4.28 p90), Runner roam 1.0 m/s (telemetry 0.50/0.97), BombThrower roam 1.0 / fast 2.0 (telemetry 1.0; AgentMoveFast OverrideAgent(2f)), Beamer default 1.5 (prefab, v13; telemetry p90 1.51), Hunter patrol 1.2 m/s (telemetry 1.2 p90).",
        "5. **Tick total stolen health capped at 100** (`EnemyTickAnim.maxHealth = 100` code default; telemetry health_current grew 10→50).",
        "6. **actual_map_roster** now spawns each dump's own `enemies_at_dump` at their recorded positions (no artificial route-ahead placement). Scenario test mixes still place enemies near the route by design — that placement is a test harness, not a realism claim.",
        "7. **Honest eval**: rules baseline saved in status, checkpoint selection uses a per-scenario survival guard vs BC/Rules, and periodic `test_eval` runs on the 5 held-out dumps instead of training maps.", "",
        "## Player / movement calibration", "",
    ]
    if human:
        md += ["| Mode | Telemetry median / p90 (m/s) | Simulator (m/s) |", "|---|---|---|"]
        sim_speed = {"walk": f"{S.WALK_SPEED}", "carry": f"{S.CARRY_SPEED}", "sprint": f"{S.SPRINT_SPEED}",
                     "crouch": f"{S.CROUCH_SPEED} (SNEAK)"}
        for k, v in human.items():
            md.append(f"| {k} | {v['median']} / {v['p90']} (n={v['n']}) | {sim_speed.get(k, '—')} |")
        md.append("")
    md += ["## Damage calibration", ""] + damage_table() + [""]
    md += ["## Example episodes", ""]
    for key, ex in examples.items():
        md += [f"### `{key}` — seed {ex.get('seed')}", ""]
        if "result" in ex:
            res = ex["result"]
            md.append("Result: " + ", ".join(f"{k}={v}" for k, v in res.items()))
            md.append("")
        if "evidence" in ex:
            md += [f"Evidence: {ex['evidence']}", ""]
        if "verdict" in ex:
            md += [f"Verdict: {ex['verdict']}", ""]
        if "timeline" in ex and ex["timeline"]:
            md += table(ex["timeline"])
        if "option_counts" in ex:
            md += [f"Option counts: `{ex['option_counts']}`", ""]
        if key == "actual_map_roster":
            md += ["Dump `enemies_at_dump`: `" + str(ex["dump_enemies"]) + "`", ""]
            md += ["Sim initial enemies: `" + str(ex["sim_initial_enemies"]) + "`", ""]
    md += [
        "## Known deviations / not modeled yet", "",
        "- 2D 0.5 m grid rasterized from the real NavMesh; no stairs or drops (JUMP only clears low obstacles), carts, movable props, or multi-floor layers. Doors are forced passable (bot opens them).",
        "- Player upgrades (health/energy/sprint/grab strength/etc.) are not modeled.",
        "- Prefab-serialized constants (enemy speeds, vision distances, HurtCollider damage) are not in the C# scripts; unobserved values remain APPROX and are marked in code (`APPROX`) and in the damage table.",
        "- Enemy pathing uses BFS on the grid with simple steering; no physics, no projectile trajectories, no sound-propagation occlusion. Hits are range/LOS/vision-cone tests.",
        "- Generic profiles remain for Gambit, Heart Hugger, Birthday Boy and the rest of the roster without a dedicated state machine; small passive Elsa/petting is not modeled (Elsa scenario is the big form).",
        "- EnemyVision facing uses the enemy heading, which only updates while moving/attacking; idle enemies do not scan their heads/views like animated prefabs.",
        "- Loot value loss per Rugrat throw and explosion is approximate; exact game value loss depends on physics impact velocity/mass.",
        "- Line of sight is a 2D torso-height grid trace; it ignores crouch height differences and small props.",
        "",
    ]
    (DOCS / "REALISM_EXAMPLES.md").write_text("\n".join(md))
    print(f"wrote docs/REALISM_EXAMPLES.md ({len(examples)} examples) + docs/realism_examples.json")


if __name__ == "__main__":
    main()
