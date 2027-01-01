#!/usr/bin/env python3
"""Build the experiment data used by RepoSim's Experiments/Evaluation pages.

The frontend lives in ``web/`` (vanilla HTML/CSS/JS modules). This generator
updates ``docs/experiments_data.json`` from the live status endpoint, the local
live-game trial log, recorded history, and recent git commits. The legacy
``docs/showcase.html`` file is no longer generated.

Usage:
  python tools/make_progress_page.py --fetch   # fetch status + append history snapshot
  python tools/make_progress_page.py           # reuse last cached status, refresh other inputs
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import re
import statistics
import subprocess
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
HIST = DOCS / "progress_history.json"
DATA_OUT = DOCS / "experiments_data.json"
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
    {"ts": "2026-12-24T01:31:07", "version": "v5", "label": "v5 live", "base": 1.5271, "best": 1.7629, "test": None, "episodes": 7680},
]

PROTOCOLS = {
    "v2": "Approx enemy sim, fixed spawns; no held-out test split. Not comparable with later versions.",
    "v3": "Ported enemy state machines, fixed spawns; no held-out test split. Not comparable with later versions.",
    "v4": "Randomized real-NavMesh spawns, per-episode RNG, dropped-loot recovery, held-out test seeds 500000+ (eval_version 4).",
    "v5": "44-feature perception schema v2, view cones, masked PPO + value net + GAE, randomized spawns, held-out test seeds 500000+ (eval_version 5).",
    "v6": "v6 map-traversal task: start at a real valuable location (18-75 m walking route to real extraction), carry that valuable's value, real loot values; masked PPO + GAE, held-out test seeds 500000+ (eval_version 6).",
    "v7": "v7: v6 map-traversal task (real valuable starts, real loot values) + actual per-tick movement speed in features/enemy context (stale-speed fix); masked PPO + GAE, held-out test seeds 500000+ (eval_version 7).",
    "v8": "v8 multi-dump training: deterministic per-seed rotation across 8 real Desert map dumps (different nav/doors/extraction/loot layouts) + v7 traversal task/speed fixes; held-out eval dump kept separate; masked PPO + GAE, test seeds 500000+ (eval_version 8).",
    "v9": "v9: v8 multi-dump rotation + loop fixes (cover-target commitment/hysteresis, passive far-enemy only CONTINUE mask, explicit timeout -0.5 reward); masked PPO + GAE, test seeds 500000+ (eval_version 9).",
    "v10": "v10: 17 ported enemy SMs (added Animal, Reaper, Rugrat, Spewer, Apex Predator/Duck, Tick, Shadow Child, Peeper, Elsa big form, Oogly), unknown enemies fail safe, human-calibrated movement speeds, sound/noise + extraction convergence + loot steal/throw/explosion mechanics, 23 valid dumps split 18 train / 5 held-out; masked PPO + GAE, test seeds 500000+ (eval_version 10).",
    "v11": "v11 realism + honest eval: Huntsman shot 100 (telemetry), removed invented walking noise (real extraction 20 m / impact investigate events), telemetry-calibrated enemy speeds + player speeds (walk 2.0/carry 2.0/sprint 4.9), Tick stolen-health cap 100, actual_map_roster spawns each dump's recorded enemies at recorded positions, rules baseline + survival-guarded best selection + held-out-dump test eval; masked PPO + GAE, test seeds 500000+ (eval_version 11).",
    "v12": "v12: Snatcher safety mask (FLEE becomes MOVE_TO_COVER when cover is reachable; open-field FLEE only without cover), warm-start from v11 latest candidate (119,744 eps, val +0.445), 1.5 SE survival guard, rules baseline + held-out-dump test eval; masked PPO + GAE (eval_version 12).",
    "v13": "v13: values read from the game itself (docs/PREFAB_VALUES.md): Huntsman is blind and hunts by sound (sprint heard at 25 m, walking at 5 m), footsteps make noise (sprint 5 m, walk 1 m, crouch silent), Trudge/Headman/Snatcher/Gnome hear noise, real sight/speed/damage per enemy (Robe 100, Oogly 4, Elsa 5), Robe speeds up while watched, Trudge/Robe no longer force FLEE; warm-start from v12 best; masked PPO + GAE (eval_version 13).",
    "v14": "v14: movement options SNEAK, SPRINT, SLIDE, JUMP, TUMBLE and HIDE (crawl under furniture) from PlayerController, PlayerTumble and the player prefab; real stamina (4 s sprint, 20 s recharge); crawl/hop spots from each map's collider boxes; look-under enemies only look under for a crawling player; Cleanup Crew bomb corrected (3 m blast, no proximity fuse) and walking on near it allowed; warm-start from v13 best; masked PPO + GAE (eval_version 14).",
    "v15": "v15: every enemy now runs its own game code. Added Gambit, Heart Hugger, Mentalist, Birthday Boy, Bowtie, Bangers, Hidden, Upscream, Virus, Chef, Headgrab, Loom and the real Bella (before, she used the Clown's code); Elsa and Oogly are full ports. Enemies can knock the player over, throw, drag and carry; hits of 25 or less cannot kill a player who has 6 to 20 health; older enemies roam as far as in the game (10-25 m, was 3-9 m); 14 scenarios plus a hard mix added; warm-start from v14 best; masked PPO + GAE (eval_version 15).",
    "v16": "v16: hands and fighting. New options THROW_LOOT (throw what you carry at an enemy), SLAM (grab a stunned enemy and slam it) and WEAPON (use the weapon in the inventory); every enemy has its real health and can be killed; half of the episodes start with one of 8 weapons. Robe's look-under attack corrected to 50 damage and a 2 s knock-down (was 100). Warm-start from v15 best; masked PPO + GAE (eval_version 16).",
    "v17": "v17: a whole round instead of one walk. The player starts at the truck with empty hands, fetches loot and brings it to extraction until the quota is met (28% of the map value, as on level 1); enemies killed drop their orb; the level_5 scenario rolls three enemies with the game's own curves and counts four times. Straight paths, the player's real speed build-up and the live bot's rule for where to run replace grid steps and running into corners. Warm-start from v16 best; masked PPO + GAE (eval_version 17).",
    "v18": "v18: throwing loot is switched off and weak loot breaks. Simulated throws hit 92% of the time and made about half of all kills, while none of 117 enemy injuries in 87 minutes of recorded play came from thrown loot; throwing returns once real aim has been measured. Orbs, diamonds and other weak loot now break completely in a hard knock, as in the game (before, an orb lost about 20%). The start policy is the v17 robot retrained without throwing: on maps it never trained on, it survives 41% of Level 5 rounds against 31% before (400 rounds each, same seeds). Masked PPO + GAE (eval_version 18).",
}

ENVIRONMENT = [
    {"system": "Whole round", "source": "RoundDirector.StartRound, LevelGenerator", "fidelity": "Truck start, loot of each dump, quota 28% of the map value as logged on level 1 (v17); one item at a time, which item comes next is the simulator's own rule, 300 s limit APPROX"},
    {"system": "Enemy spawns", "source": "EnemyDirector + level prefab curves, EnemyParent", "fidelity": "Counts per difficulty tier, 2-3 min standing still until a player is within 20 m, orbs worth $2000-7500 by tier (v17)"},
    {"system": "Hands and fighting", "source": "PhysGrabber, PhysGrabObjectImpactDetector, EnemyHealth, HurtCollider", "fidelity": "Enemy health, slam and throw damage, stuns and loot loss from code and prefabs (v16); aim, throw speed and slide after a hit APPROX"},
    {"system": "Weapons", "source": "ItemMelee, ItemGun + item prefabs", "fidelity": "Damage, stun, range, ammo and noise of 8 weapons from the prefabs (v16); melee reach and how often the player has one (half of the episodes) APPROX"},
    {"system": "Trudge", "source": "EnemySlowWalker + EnemyState*", "fidelity": "State/timer literals 1:1; prefab sight/speed/damage read from the game (v13)"},
    {"system": "Gnome", "source": "EnemyGnome", "fidelity": "State/timer literals 1:1; prefab sight/speed/damage read from the game (v13)"},
    {"system": "Robe", "source": "EnemyRobe", "fidelity": "State/timer literals 1:1; prefab sight/speed/damage read from the game (v13)"},
    {"system": "Headman", "source": "EnemyState* + EnemyHeadController", "fidelity": "Transitions/timers 1:1; prefab sight/speed/damage read from the game (v13)"},
    {"system": "Huntsman", "source": "EnemyHunter", "fidelity": "Aim/shoot/leave timings from code; speeds APPROX"},
    {"system": "Snatcher", "source": "EnemySnatcher", "fidelity": "Core states + punch/kick/tongue timings; prefab sight/speed/damage read from the game (v13)"},
    {"system": "Cleanup Crew", "source": "EnemyBombThrower + exploding head", "fidelity": "Throw/hop/explode timings from code; blast radius 3 m from the prefab (v14); bomb bounces and uranium cloud not modeled"},
    {"system": "Clown / Beamer", "source": "EnemyBeamer", "fidelity": "Laser tell/sweep/recover timings from code; prefab sight/speed/damage read from the game (v13); roaming fixed (v15), now 1.5 m/s as logged"},
    {"system": "Extraction", "source": "ExtractionPoint", "fidelity": "Warning 3 s -> extract 5 s (code literals)"},
    {"system": "Animal", "source": "EnemyAnimal", "fidelity": "State/timers 1:1 (Spawn/Idle/Roam/Investigate/Notice 0.5 s/GoToPlayer/WreakHavoc/Leave); damage 2 from telemetry"},
    {"system": "Reaper", "source": "EnemyRunner", "fidelity": "State/timers 1:1 (Notice 0.9 s, AttackPlayer 2 s, speed 3, LookUnder states); damage 10 from telemetry"},
    {"system": "Rugrat", "source": "EnemyValuableThrower", "fidelity": "States/timers 1:1 (GetValuable 10 m, GoToTarget/PickUp/TargetPlayer/Throw 3 s/Leave); steals and throws loot; damage APPROX"},
    {"system": "Spewer", "source": "EnemySlowMouth", "fidelity": "States/timers 1:1 (Notice 1 s, attach < 1.8 m, Attached/Puke/Detach); puke damage APPROX"},
    {"system": "Apex Predator", "source": "EnemyDuck", "fidelity": "States/timers 1:1 (Notice 1 s, AttackStart 0.5 s, Transform 1.4 s, ChaseNavmesh 10 m/s / ChaseTowards 5 m/s); damage APPROX"},
    {"system": "Tick", "source": "EnemyTick", "fidelity": "Notice/Tumble/Bite/TumbleEnd states; 10 health per 0.8+health*0.01 s suck (code), detaches when grab beam ends (dropped loot)"},
    {"system": "Shadow Child", "source": "EnemyThinMan", "fidelity": "On-screen trigger, Attack 1 s, Tentacle 0.1 s, Damage 50 + forced drop (code literals), teleport roam"},
    {"system": "Peeper", "source": "EnemyCeilingEye", "fidelity": "Spawn 5 s, 3 s gaze wait, 2 dmg/s while visible <= 20 m, TargetLost 3 s (code literals)"},
    {"system": "Elsa", "source": "EnemyElsa", "fidelity": "Small harmless form, 15 s of chasing, 4.1 s transform, 10 s big form, look-under: timers 1:1; petting is not modeled"},
    {"system": "Oogly", "source": "EnemyOogly", "fidelity": "Ceiling roam, 0.6 s spot, dive, 4-6 s wrestle (4 per 0.5 s), relocation: timers 1:1; dive acceleration APPROX"},
    {"system": "Bella", "source": "EnemyTricycle", "fidelity": "Rides at 3.5 m/s, three bells when blocked, then a 3 or 5 s attack: timers 1:1; attack speed APPROX"},
    {"system": "Loom", "source": "EnemyShadow", "fidelity": "Always knows where you are; slap 100 plus shock wave; timers 1:1; shock wave reach APPROX"},
    {"system": "Mentalist", "source": "EnemyFloater + FloaterAttackLogic", "fidelity": "4 m lift through walls, 10 s later a 50 damage slam; escape past 4.8 m"},
    {"system": "Heart Hugger", "source": "EnemyHeartHugger", "fidelity": "Regrows elsewhere, gas pull of about 7 s, 4-6 bites of 30; gas ball flight simplified"},
    {"system": "Birthday Boy", "source": "EnemyBirthdayBoy", "fidelity": "Balloons, 4 m/s hunt, seek and look around; only the player's touch pops a balloon"},
    {"system": "Gambit", "source": "EnemySpinny", "fidelity": "Pull-in and wheel with the real colour shares; the $5000 money bag is skipped"},
    {"system": "Bangers", "source": "EnemyBang + EnemyBangDirector", "fidelity": "Group of 3, 15 s fuse, 1.5 m blast of 30, chain explosions"},
    {"system": "Bowtie, Upscream, Hidden, Virus, Chef, Headgrab", "source": "EnemyBowtie, EnemyUpscream, EnemyHidden, EnemyVirus, EnemyTumbler, EnemyHeadGrabber", "fidelity": "States and timers 1:1; Virus pop-ups and Headgrab's collecting of dead players' heads have no effect in the sim"},
    {"system": "Knock-downs", "source": "PlayerTumble, HurtCollider", "fidelity": "Forces, times and impact damage from the prefabs; slide length from 119 recorded tumbles; when a landing counts as a hard impact is APPROX"},
    {"system": "Shared vision / noise", "source": "EnemyVision + SemiFunc.EnemyInvestigate callers", "fidelity": "0.25 s ticks, 4/10/20 sightings, facing cone; v11 removed invented walking noise — real noise events only: extraction activation 20 m, loot drop 3 m, throw impact 5 m, explosion 10 m"},
    {"system": "Map / v11 split + roster", "source": "27 Desert dumps audited -> 23 valid: 18 train (maps_train/) + 5 held-out (eval_maps/); 4 partial dumps rejected; actual_map_roster uses each dump's recorded enemies_at_dump", "fidelity": "0.5 m grid from real geometry per dump; loot starts restricted to extraction-reachable cells; doors passable; scenario mixes place enemies near route as a test harness"},
    {"system": "Loot / extraction mechanics", "source": "EnemyValuableThrower, EnemyBombThrower explosion, ExtractionPoint.StateWarning", "fidelity": "Dropped-loot steal/throw damages value; explosions damage nearby loot; extraction activation triggers 20 m investigate noise (code literal), no artificial convergence bias"},
    {"system": "Realism audit", "source": "docs/REALISM_EXAMPLES.md (8 deterministic example traces vs decompiled code + telemetry)", "fidelity": "Damage grounded for Tick/Reaper/Animal/Headman/Gnome/Huntsman/Shadow/Peeper; other damage/value-loss APPROX; known deviations listed (2D grid, no verticality/props/upgrades/projectiles/head-scan)"},
    {"system": "Player movement", "source": "Human telemetry (actions.jsonl, 250k sample)", "fidelity": "Walk 2.0 m/s, carry 2.0 m/s, sprint 4.9 m/s, crouch stationary; human medians 1.86/1.91/4.96 m/s"},
    {"system": "Player movement", "source": "PlayerController, PlayerAvatar, PlayerTumble + player prefab", "fidelity": "Speeds, stamina, slide, jump and tumble values from the game (v14); tumble reach and slide path APPROX; crawl/hop spots from collider boxes"},
    {"system": "Upgrades", "source": "ItemUpgradePlayer* (not modeled in sim)", "fidelity": "Pending; Dec 23 human telemetry includes pickup data"},
]

LIMITATIONS = [
    "Sim-only: candidate policies are not promoted to the live bot. The bot has a 44-feature adapter for shadow logging only (off by default, not yet run in the game). It cannot control the bot.",
    "Prefab-serialized values (speeds, vision distances, damage, hit frames) are APPROX; only script literals are 1:1. Constants are marked APPROX in source comments.",
    "Validation and held-out test use small fixed seed sets (reported with each policy version). Confidence intervals are wide and a 200-episode-per-scenario gate has not been run.",
    "The repository map is the Desert NavMesh dump. Local home-map dumps are harder and produce different eval scores; the evaluation map must be recorded with results.",
    "Upgrades (health, energy, sprint speed, grab strength, tumble wings, extra jump, tumble launch, crouch rest) are not modeled in the simulator. Dec 23 human telemetry records real pickups for future calibration.",
    "Live-game trial values come from the old live policy under different conditions and are not comparable with simulator rewards.",
    "v11 fixes realism issues found by audit: Huntsman shot 100 damage (telemetry), removed invented walking noise in favour of real extraction/impact investigate events, telemetry-calibrated speeds, Tick 100 health cap, actual_map_roster at recorded dump positions. Still the same Desert level (no distinct held-out level) and 2D grid approximation; v11 scores are not comparable with v10 or earlier.",
    "v12 changes the safety mask (Snatcher FLEE -> MOVE_TO_COVER when cover is reachable, grounded in Snatcher punch/kick ranges and cover counter-play), warm-starts from the v11 latest candidate, and relaxes the checkpoint survival guard from 1.0 to 1.5 SE (the 1000-episode held-out gate remains the honest promotion check). v12 scores are not comparable with v11.",
    "v13 replaces guessed enemy values with values read from the installed game and corrects v11, which wrongly removed footstep noise (PlayerAvatar.Footstep: sprint 5 m, walk 1 m). It also lets the policy choose against Trudge and Robe instead of always fleeing. v13 scores are not comparable with v12.",
    "v14 adds six movement options and real stamina, so a policy now chooses between 11 actions. The live C# bot knows only the first five: a v14 policy cannot even be shadow-logged until its C# copy is updated. Jumping and crawling use map collider boxes on a flat grid, not real height. v14 scores are not comparable with v13.",
    "v15 replaces the last 12 stand-in enemies, Bella, Elsa and Oogly with ports of the game code, and lets enemies throw or carry the player. Enemies that despawn do not come back during an episode. v15 scores are not comparable with v14.",
    "v16 adds three fighting options, enemy health and weapons. Carts, healing, grenades and picking weapons up from the floor are not modeled yet; awake enemies cannot be lifted, which matches a player without strength upgrades. The live C# bot has none of these options. v16 scores are not comparable with v15.",
    "v17 changes the task from one walk to a whole round, and changes how the player and the enemies walk. Where the robot runs to follows the live bot (BotController.PickFleeGoal), not a player. v17 scores are not comparable with v16.",
    "v18 switches THROW_LOOT off until real throwing aim has been measured; the option stays in the policy but is never offered. An orb cannot break in its first 5 s in the game; the simulator leaves that out. v18 scores are not comparable with v17.",
    "Honest evaluation: v11 saves Rules baseline alongside BC, best-checkpoint selection has a per-scenario survival guard vs BC/Rules, and periodic test_eval runs on the 5 held-out dumps (not training maps). Validation/test episodes default to 30/scenario on the server; 1000-episode held-out gate pilots remain the promotion criterion.",
    "Enemy coverage: all 31 enemies in the current game build have their own state machine. Unknown names (a future game update) use a careful stand-in. Petting Elsa is not modeled; values marked APPROX in the code are still estimates.",
    "Real-data use: enemy frequency/speeds/health/damage calibrated from local telemetry + 27 dumps (docs/enemy_calibration.md, docs/MAP_AUDIT.md). No live bot policy changes are promoted automatically; the v2 C# adapter is shadow-only and has not been run in the game.",
    "No persistent episode replay store and no per-action probability telemetry are exposed yet; the simulation page shows only the current showcase snapshot.",
    "Browser verification covers desktop and narrow mobile viewports via local preview; physical-device and long soak testing remain pending.",
]


def load_history() -> list:
    if HIST.exists():
        try:
            h = json.loads(HIST.read_text())
            if isinstance(h, list) and h:
                return h
        except Exception:
            pass
    return [dict(x) for x in SEED_HISTORY]


def protocol_for(version: str) -> str:
    return PROTOCOLS.get(str(version), "Evaluation protocol not recorded for this version.")


def fetch_status() -> dict:
    req = urllib.request.Request(API, headers={"User-Agent": "repo-sim-experiments/2.0"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode())


def parse_live_bot_log(path: Path | None = None) -> dict:
    path = path or LIVE_BOT_LOG
    if not path.exists():
        return {"available": False, "reason": f"live-game log not found at {path.name}"}
    rows = []
    pat = re.compile(
        r"map=(.*?) duration=([\d.]+)s reason=(\w+) dead=(\w+) delivered=(\d+) "
        r"value=([\d.]+) lost=([\d.]+).*?extraction=(\w+) completed=(\w+)"
    )
    try:
        text = path.read_text(errors="replace")
    except Exception as exc:
        return {"available": False, "reason": f"could not read live-game log: {exc}"}
    for line in text.splitlines():
        m = pat.search(line)
        if not m:
            continue
        g = m.groups()
        rows.append({
            "duration": float(g[1]), "reason": g[2], "dead": g[3] == "True",
            "delivered": int(g[4]), "value": float(g[5]), "lost": float(g[6]),
            "extraction": g[7] == "True", "completed": g[8] == "True",
        })
    if not rows:
        return {"available": False, "reason": "no round records matched in live-game log"}
    values = [r["value"] for r in rows]
    reasons = collections.Counter(r["reason"] for r in rows)
    last20 = values[-20:]
    buckets = [
        ("$0", sum(1 for v in values if v == 0)),
        ("$1–999", sum(1 for v in values if 0 < v < 1000)),
        ("$1k–4.9k", sum(1 for v in values if 1000 <= v < 5000)),
        ("$5k–9.9k", sum(1 for v in values if 5000 <= v < 10000)),
        ("$10k+", sum(1 for v in values if v >= 10000)),
    ]
    return {
        "available": True,
        "source": path.name,
        "rounds": len(rows),
        "completed": sum(1 for r in rows if r["completed"]),
        "completion_rate": round(sum(1 for r in rows if r["completed"]) / len(rows), 4),
        "extraction_reached": sum(1 for r in rows if r["extraction"]),
        "best": max(values),
        "mean": round(statistics.mean(values), 1),
        "median": round(statistics.median(values), 1),
        "zero": sum(1 for v in values if v == 0),
        "zero_rate": round(sum(1 for v in values if v == 0) / len(values), 4),
        "reasons": {
            "death": reasons.get("death", 0),
            "timeout": reasons.get("timeout", 0),
            "death_rate": round(reasons.get("death", 0) / len(rows), 4),
            "timeout_rate": round(reasons.get("timeout", 0) / len(rows), 4),
        },
        "last20": {
            "mean": round(statistics.mean(last20), 1),
            "median": round(statistics.median(last20), 1),
            "zero": sum(1 for v in last20 if v == 0),
        },
        "buckets": [{"label": k, "count": c} for k, c in buckets],
        "note": "Live-bot rounds from the local improve_log.md; separate conditions from the simulator and not directly comparable.",
    }


def append_history(hist: list, st: dict, fetched_at: str) -> list:
    ver = f"v{st.get('eval_version', '?')}"
    run = str(st.get("run") or "").split("/")[-1] or "unknown"
    entry = {
        "ts": st.get("updated") or fetched_at,
        "fetched_at": fetched_at,
        "version": ver,
        "label": f"{run} snapshot",
        "run": run,
        "protocol": protocol_for(ver),
        "base": st.get("base_eval_mean"),
        "best": st.get("best_eval_mean"),
        "last": st.get("last_eval_mean"),
        "test": st.get("test_eval_mean"),
        "episodes": st.get("episodes"),
        "batches": st.get("batches"),
        "eval_episodes": st.get("eval_episodes"),
        "val_seed_base": st.get("eval_seed_base"),
        "test_seed_base": st.get("test_seed_base"),
    }
    last = hist[-1] if hist else {}
    same = all(entry.get(k) == last.get(k) for k in ("version", "best", "test", "episodes", "last"))
    if not same:
        hist.append(entry)
    return hist[-200:]


def recent_commits(limit: int = 8):
    try:
        out = subprocess.check_output(
            ["git", "-C", str(ROOT), "log", f"-{limit}", "--date=iso-strict", "--format=%h|%ad|%s"],
            text=True, stderr=subprocess.DEVNULL, timeout=5,
        )
        rows = []
        for line in out.splitlines():
            if not line.strip():
                continue
            h, d, s = (line.split("|", 2) + ["", ""])[:3]
            rows.append({"hash": h, "date": d, "subject": s})
        return rows
    except Exception:
        return None


def build_data(status, status_ok, status_fetched_at, status_error, history, live_bot, commits, generated_at):
    return {
        "generated_at": generated_at,
        "status_ok": bool(status_ok),
        "status_fetched_at": status_fetched_at,
        "status_error": status_error,
        "status": status,
        "history": history,
        "live_bot": live_bot,
        "recent_commits": commits,
        "environment": ENVIRONMENT,
        "limitations": LIMITATIONS,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true", help="fetch DollarDeploy /api/status and append a history snapshot")
    ap.add_argument("--live-log", default=str(LIVE_BOT_LOG), help="path to live-game improve_log.md")
    args = ap.parse_args()

    DOCS.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    history = load_history()

    previous = {}
    if DATA_OUT.exists():
        try:
            prev = json.loads(DATA_OUT.read_text())
            if isinstance(prev, dict):
                previous = prev
        except Exception:
            previous = {}

    status = None
    status_ok = False
    status_error = None
    status_fetched_at = previous.get("status_fetched_at")

    if args.fetch:
        try:
            status = fetch_status()
            status_ok = True
            status_fetched_at = now
            st = status.get("status") or {}
            if st:
                history = append_history(history, st, now)
        except Exception as exc:
            status_error = f"{type(exc).__name__}: {exc}"
            cached = previous.get("status")
            if isinstance(cached, dict):
                status = cached
                status_fetched_at = previous.get("status_fetched_at") or previous.get("generated_at")
                status_error = status_error + " (using cached status)"
    else:
        cached = previous.get("status")
        if isinstance(cached, dict):
            status = cached
            status_ok = bool(previous.get("status_ok", False))
            status_fetched_at = previous.get("status_fetched_at") or previous.get("generated_at")
            status_error = "not fetched in this run; cached status reused"

    live_bot = parse_live_bot_log(Path(args.live_log).expanduser())
    commits = recent_commits()
    data = build_data(status, status_ok, status_fetched_at, status_error, history, live_bot, commits, now)
    HIST.write_text(json.dumps(history, indent=2))
    DATA_OUT.write_text(json.dumps(data, indent=2))
    st = (status or {}).get("status") or {}
    print(f"wrote {DATA_OUT} status_ok={status_ok} history={len(history)}")
    if st:
        print(f"run={(status or {}).get('run_dir')} eval_version={st.get('eval_version')} "
              f"best={st.get('best_eval_mean')} test={st.get('test_eval_mean')} episodes={st.get('episodes')}")
    print(f"live_bot_available={live_bot.get('available')} rounds={live_bot.get('rounds')} commits={len(commits) if commits else 'unavailable'}")


if __name__ == "__main__":
    main()
