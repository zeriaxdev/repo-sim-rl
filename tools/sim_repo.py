#!/usr/bin/env python3
"""Fast headless SCENARIO LAB for RepoBot threat decisions.

This is a deliberately simple 2D grid simulator built from mechanics constants
in docs/ENEMIES.md + /tmp/repodecomp_all. It is NOT the real game and NOT a
physics replica: use it to iterate on option policies and safety masks in
milliseconds, then validate in R.E.P.O. live rounds. Real map dumps / enemy
state machines can be plugged in later without changing the policy interface.

Compares:
  neural : data/decision_policy.json (28 zero-padded to N_FEATURES -> H tanh -> 5 options softmax) + C#
           mechanics vetoes (same rules as BotController)
  rules  : old hand-coded threat rule (flee on chase/danger, hide if cover,
           crouch for human-crouch enemies)
  random : uniform random option (sanity floor)

Usage:
  .venv/bin/python tools/sim_repo.py --episodes 120 --policy neural
  .venv/bin/python tools/sim_repo.py --episodes 120 --policy rules
  .venv/bin/python tools/sim_repo.py --episodes 120 --policy compare
"""
from __future__ import annotations
import argparse, collections, glob, json, math, os, random
import repo_enemies as RE
import repo_enemies_extra as RX
import repo_enemies_new as RN
import repo_enemies_v15 as RV
import repo_fight as F
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
POLICY_JSON = ROOT / "data" / "decision_policy.json"
# Options 0-4 keep their meaning and order: older policies and the live C# bot only
# know those. v14 appended the movement options, v16 the fighting ones.
OPTIONS = ["CONTINUE", "CROUCH_FREEZE", "MOVE_TO_COVER", "FLEE", "GRAB_THROW",
           "SNEAK", "SPRINT", "SLIDE", "JUMP", "TUMBLE", "HIDE",
           "THROW_LOOT", "SLAM", "WEAPON"]
N_BASE_OPTIONS = 5
N_V14_OPTIONS = 11
SNEAK, SPRINT, SLIDE, JUMP, TUMBLE, HIDE, THROW_LOOT, SLAM, WEAPON = range(N_BASE_OPTIONS, len(OPTIONS))
FIGHT = (THROW_LOOT, SLAM, WEAPON)

# Mechanics constants from docs/ENEMIES.md (approx, for scenario lab only).
# speed m/s, notice m, attack_range m, damage, cooldown s, lookunder, drop_loot,
# crouch_vulnerable, cover_class, slow_chaser, explosive, ranged, aim_time
ENEMIES = {
    # --- original 8 ported enemies (constants unchanged since v3) ---
    "trudge":   dict(speed=0.8, notice=7.0,  rng=5.2, dmg=100, cd=5.0, lookunder=True,  drop=True,  crouch_hit=True,  cover=True,  slow=True,  explosive=False, ranged=False, aim=0.0, kind="lookunder"),
    "robe":     dict(speed=0.8, notice=5.0,  rng=2.4, dmg=100,  cd=2.0, lookunder=True,  drop=False, crouch_hit=True,  cover=True,  slow=True,  explosive=False, ranged=False, aim=0.0, kind="lookunder"),
    "headman":  dict(speed=3.0, notice=8.0,  rng=2.2, dmg=50,  cd=2.5, lookunder=False, drop=True,  crouch_hit=False, cover=True,  slow=False, explosive=False, ranged=False, aim=0.0, kind="headman"),
    "huntsman": dict(speed=2.2, notice=14.0, rng=25.0, dmg=100, cd=3.0, lookunder=False, drop=True,  crouch_hit=False, cover=True,  slow=False, explosive=False, ranged=True,  aim=0.8, kind="huntsman"),
    "snatcher": dict(speed=4.7, notice=9.0,  rng=2.8, dmg=45,  cd=1.8, lookunder=False, drop=True,  crouch_hit=True,  cover=True,  slow=False, explosive=False, ranged=False, aim=0.0, kind="snatcher"),
    "gnome":    dict(speed=1.6, notice=8.0,  rng=1.7, dmg=10,  cd=0.4, lookunder=False, drop=False, crouch_hit=True,  cover=False, slow=False, explosive=False, ranged=False, aim=0.0, kind="gnome"),
    "cleanup":  dict(speed=3.2, notice=11.0, rng=5.0, dmg=75,  cd=2.4, lookunder=False, drop=True,  crouch_hit=False, cover=True,  slow=False, explosive=True,  ranged=True,  aim=0.5, kind="explosive"),
    "clown":    dict(speed=1.5, notice=8.0,  rng=2.2, dmg=30,  cd=2.0, lookunder=False, drop=True,  crouch_hit=False, cover=True,  slow=False, explosive=False, ranged=False, aim=0.0, kind="headman"),
    "bella":    dict(speed=3.5, notice=8.0,  rng=2.2, dmg=5,   cd=0.25, lookunder=False, drop=True,  crouch_hit=False, cover=True,  slow=False, explosive=False, ranged=False, aim=0.0, kind="headman"),
    # --- v10 ported enemies (state machines in repo_enemies_new.py) ---
    # Speeds/timers are script literals where noted; prefab values APPROX and
    # calibrated against telemetry (docs/enemy_calibration.md).
    "animal":   dict(speed=5.0, notice=8.0,  rng=2.2, dmg=2,   cd=1.0, lookunder=False, drop=False, crouch_hit=False, cover=False, slow=False, explosive=False, ranged=False, aim=0.0, kind="chaser", avoid_hide=False),
    "reaper":   dict(speed=3.0, notice=8.0,  rng=2.0, dmg=10,  cd=1.0, lookunder=True,  drop=True,  crouch_hit=True,  cover=False, slow=False, explosive=False, ranged=False, aim=0.0, kind="chaser", avoid_hide=True),
    "rugrat":   dict(speed=2.8, notice=9.0,  rng=5.0, dmg=15,  cd=2.0, lookunder=False, drop=True,  crouch_hit=False, cover=True,  slow=False, explosive=False, ranged=True,  aim=0.5, kind="chaser", avoid_hide=False, steals=True),
    "spewer":   dict(speed=8.0, notice=8.0,  rng=1.8, dmg=10,   cd=1.0, lookunder=False, drop=True,  crouch_hit=True,  cover=False, slow=False, explosive=False, ranged=False, aim=0.0, kind="chaser", avoid_hide=False),
    "duck":     dict(speed=5.0, notice=9.0,  rng=1.8, dmg=10,  cd=1.0, lookunder=False, drop=True,  crouch_hit=False, cover=False, slow=False, explosive=False, ranged=False, aim=0.0, kind="chaser", avoid_hide=True),
    "tick":     dict(speed=4.0, notice=7.0,  rng=2.0, dmg=10,  cd=0.9, lookunder=False, drop=True,  crouch_hit=False, cover=False, slow=False, explosive=False, ranged=False, aim=0.0, kind="chaser", avoid_hide=False),
    "shadow":   dict(speed=0.0, notice=20.0, rng=2.2, dmg=50,  cd=1.0, lookunder=False, drop=True,  crouch_hit=False, cover=False, slow=False, explosive=False, ranged=True,  aim=1.0, kind="shadow", avoid_hide=True),
    "peeper":   dict(speed=0.0, notice=20.0, rng=20.0, dmg=2,  cd=1.0, lookunder=False, drop=False, crouch_hit=False, cover=True,  slow=False, explosive=False, ranged=True,  aim=3.0, kind="ranged", avoid_hide=False),
    "elsa":     dict(speed=4.0, notice=9.0,  rng=2.2, dmg=5,  cd=0.5, lookunder=False, drop=True,  crouch_hit=False, cover=False, slow=False, explosive=False, ranged=False, aim=0.0, kind="chaser", avoid_hide=True),
    "oogly":    dict(speed=2.1, notice=20.0, rng=1.8, dmg=4,  cd=0.5, lookunder=False, drop=True,  crouch_hit=False, cover=False, slow=False, explosive=False, ranged=False, aim=0.0, kind="chaser", avoid_hide=True),
    # --- v15 roster (state machines in repo_enemies_v15.py). speed = its chase speed.
    # notice, rng, cover and avoid_hide only shape the option mask, not the enemy. ---
    "gambit":   dict(speed=4.0, notice=3.0,  rng=2.0, dmg=50,  cd=3.8, lookunder=False, drop=True,  crouch_hit=False, cover=False, slow=False, explosive=False, ranged=False, aim=0.0, kind="gambit", avoid_hide=False),
    "heart":    dict(speed=0.0, notice=10.0, rng=6.0, dmg=30,  cd=0.5, lookunder=False, drop=True,  crouch_hit=False, cover=True,  slow=False, explosive=False, ranged=True,  aim=0.4, kind="ranged", avoid_hide=False),
    "mentalist":dict(speed=2.0, notice=11.0, rng=9.0, dmg=50,  cd=12.0, lookunder=False, drop=True,  crouch_hit=False, cover=True,  slow=False, explosive=False, ranged=True,  aim=0.6, kind="ranged", avoid_hide=False),
    "banger":   dict(speed=3.0, notice=7.0,  rng=4.5, dmg=30,  cd=15.0, lookunder=False, drop=True,  crouch_hit=False, cover=False, slow=False, explosive=True,  ranged=False, aim=0.5, kind="explosive", avoid_hide=True),
    "birthday": dict(speed=4.0, notice=8.0,  rng=2.2, dmg=10,  cd=0.25, lookunder=False, drop=True,  crouch_hit=False, cover=True,  slow=False, explosive=False, ranged=False, aim=0.0, kind="chaser", avoid_hide=False),
    "bowtie":   dict(speed=0.75, notice=8.0,  rng=2.0, dmg=5,  cd=1.0, lookunder=False, drop=True,  crouch_hit=False, cover=True,  slow=False, explosive=False, ranged=False, aim=0.0, kind="chaser", avoid_hide=False),
    "hidden":   dict(speed=5.0, notice=7.0,  rng=2.0, dmg=0,  cd=1.5, lookunder=False, drop=True,  crouch_hit=False, cover=False, slow=False, explosive=False, ranged=False, aim=0.0, kind="chaser", avoid_hide=False),
    "upscream": dict(speed=5.0, notice=7.0,  rng=1.5, dmg=12,  cd=1.5, lookunder=False, drop=True,  crouch_hit=False, cover=False, slow=False, explosive=False, ranged=False, aim=0.0, kind="chaser", avoid_hide=False),
    "virus":    dict(speed=2.0, notice=6.0,  rng=1.8, dmg=0,  cd=1.5, lookunder=False, drop=True,  crouch_hit=False, cover=False, slow=False, explosive=False, ranged=False, aim=0.0, kind="chaser", avoid_hide=False),
    "tumbler":  dict(speed=1.6, notice=8.0,  rng=2.2, dmg=10,  cd=0.25, lookunder=False, drop=True,  crouch_hit=False, cover=False, slow=False, explosive=False, ranged=False, aim=0.0, kind="chaser", avoid_hide=True),
    "headgrab": dict(speed=6.0, notice=8.0,  rng=2.2, dmg=5,  cd=1.0, lookunder=False, drop=True,  crouch_hit=False, cover=True,  slow=False, explosive=False, ranged=False, aim=0.0, kind="headman", avoid_hide=False),
    "loom":     dict(speed=1.2, notice=4.0,  rng=2.5, dmg=100,  cd=2.0, lookunder=False, drop=True,  crouch_hit=False, cover=False, slow=True,  explosive=False, ranged=False, aim=0.0, kind="headman", avoid_hide=True),
    # Unknown/unmapped names fail safe: conservative armed/cover-class profile
    # (never silently treated as headman).
    "unknown":  dict(speed=3.0, notice=10.0, rng=6.0, dmg=25,  cd=1.5, lookunder=False, drop=True,  crouch_hit=False, cover=True,  slow=False, explosive=False, ranged=True,  aim=0.5, kind="ranged", avoid_hide=True),
}
CLASS_COVER = {"headman", "huntsman", "snatcher", "cleanup", "clown", "bella", "rugrat", "peeper",
               "heart", "mentalist", "birthday", "headgrab"}
# SemiFunc.LevelPointGet range of each StateRoam; 10-25 m unless listed. The Headman's
# EnemyStateRoaming takes any path point of the level.
ROAM_RANGE = {"robe": (5, 15), "animal": (5, 15), "rugrat": (5, 15), "headman": (0, 60)}
CLASS_LOOKUNDER = {"trudge", "robe", "reaper"}
LEVEL_KEY = "__level_roster__"
ACTUAL_ROSTER_KEY = "__actual_roster__"  # spawn each dump's recorded enemies at recorded positions
WALK_SPEED = 2.0        # telemetry human walk median 1.86 m/s (actions.jsonl)
CARRY_SPEED = 2.0       # telemetry human carry median ~1.98 m/s
COVER_SPEED = 2.4
COVER_CARRY_SPEED = 2.1
SPRINT_SPEED = 4.9      # telemetry human sprint median 4.96 m/s
# Player movement (PlayerController.cs; numbers are the "Controller" prefab in level0).
CROUCH_SPEED = 1.0      # CrouchSpeed; telemetry crouch median 0.98 m/s, loot in hand or not
# Energy as a fraction of EnergyStart 40: sprint drains 10/s, then after 1 s it
# recharges 2/s, plus 1/s crouched and still or 0.5/s crouched and moving
# (PlayerAvatar.cs:474-510). Longest human sprint in telemetry: 3.1 s.
SPRINT_DRAIN, ENERGY_RECHARGE, ENERGY_DELAY = 10 / 40, 2 / 40, 1.0
CROUCH_REST_STILL, CROUCH_REST_MOVING = 1 / 40, 0.5 / 40
SLIDE_ENERGY, SLIDE_TIME = 5 / 40, 0.5   # crouch within 0.5 s of sprinting (PlayerController.cs:875)
JUMP_TIME = 0.69        # JumpForce 17 / mass 2, gravity 9.81 + 30/2
JUMP_NOISE = 10.0       # PlayerAvatar.Land: heard 10 m away (falls faster than 4 m/s)
TUMBLE_TIME = 1.0       # PlayerTumble input cooldown before getting up again
TUMBLE_HIT_SPEED = 4.0  # PlayerTumble: hurts enemies only while faster than this
TUMBLE_HIT_DAMAGE, TUMBLE_SELF_DAMAGE, TUMBLE_STUN = 15.0, 5.0, 2.0
THROW_MAX = 10.0        # APPROX cap on the speed an enemy can throw the player
TUMBLE_REACH = 0.8      # APPROX: 0.3 m hurt box plus both bodies
# Enemies a tumble stuns (Enemy.Type <= Medium). Peeper hangs on the ceiling, out of reach.
TUMBLE_TYPES = {k for k, b in F.BODY.items() if b[0] <= F.MEDIUM and k != "peeper"}
DEFAULT_MAX_T = 300.0
QUOTA_SHARE = 0.28  # RoundDirector.StartRound: 0.7 x haulGoalCurve1; level 1 logged as 8456 of 30200
MOVE_FRICTION = 10.0  # prefab: PlayerController.MoveFriction
SPAWN_IDLE_WAKE = 20.0  # EnemyParent.PlayerCloseCheck: a player this near ends the quiet start

CELL = 0.5
PERCEIVE_RADIUS = 15.0            # live BotController detectRadius
CAMERA_HALF_FOV = math.radians(45)  # APPROX: camera FOV is prefab data, not in EnemyOnScreen.cs
ON_SCREEN_MAX = 20.0              # EnemyOnScreen.maxDistance

# Bump whenever the meaning, order or count of FEATURE_NAMES changes.
# v1 = the 28 features of the live C# bot (7 and 27 are repurposed in this lab).
START_VALUE = 1000.0
FEATURE_SCHEMA_VERSION = 2
V1_FEATURES = 28
FEATURE_NAMES = [
    "dist", "inv_dist", "closing", "sin_ang", "cos_ang", "chasing", "attacking",
    "cover_available", "look_under_state", "is_gnome", "cover_class", "look_under_class",
    "explosive", "threat_count", "hp", "carrying", "value", "crouching", "sprinting",
    "speed", "low_stamina", "wall_min", "ext_dist", "facing_away", "investigating",
    "very_close", "low_hp", "los_blocked",
    # v2: primary threat
    "time_since_seen", "attack_phase", "on_screen", "threat_facing_me",
    # v2: second threat (all 0 when absent)
    "t2_inv_dist", "t2_sin", "t2_cos", "t2_chasing", "t2_attacking",
    "t2_cover_class", "t2_look_under_class", "t2_explosive",
    # v2: loot / extraction
    "loot_dropped", "loot_dist", "extraction_active", "extraction_timer",
]
N_FEATURES = len(FEATURE_NAMES)


def load_policy_arrays(path, dtype):
    """Return (mean, std, W1, b1, W2, b2), zero-padding v1 policies to v2.

    Padded inputs have zero weights, so a v1 policy acts exactly as before.
    Policies from before v14 have 5 outputs, before v16 11; the mask keeps them to those.
    """
    doc = json.loads(Path(path).read_text())
    n = len(doc["mean"]); ver = doc.get("feature_schema_version", 1)
    if (ver, n) not in ((1, V1_FEATURES), (FEATURE_SCHEMA_VERSION, N_FEATURES)):
        raise ValueError(f"{path}: unsupported feature schema v{ver} with {n} features")
    w = doc["weights"]; pad = N_FEATURES - n
    mean = np.pad(np.array(doc["mean"], dtype=dtype), (0, pad))
    std = np.pad(np.array(doc["std"], dtype=dtype), (0, pad), constant_values=1.0)
    std[std < 1e-4] = 1.0
    W1 = np.pad(np.array(w["W1"], dtype=dtype), ((0, pad), (0, 0)))
    b1, W2, b2 = (np.array(w[k], dtype=dtype) for k in ("b1", "W2", "b2"))
    if len(b2) not in (N_BASE_OPTIONS, N_V14_OPTIONS, len(OPTIONS)):
        raise ValueError(f"{path}: unsupported option count {len(b2)}")
    extra = len(OPTIONS) - len(b2)
    return (mean, std, W1, b1, np.pad(W2, ((0, 0), (0, extra))),
            np.pad(b2, (0, extra), constant_values=-1e3))


_MAP_CACHE = {}
ROOT_DIR = Path(__file__).resolve().parent.parent
REAL_MAP_DIR = Path.home() / "Library" / "Application Support" / "metalport" / "repo-bot" / "maps"
REAL_MAP = None
REAL_META = {}
REAL_MAP_LOADED = False
MULTI_MAPS = []
_MULTI_MAPS_INIT = False

ENEMY_ALIASES = {
    # old 8 (unchanged mappings)
    "snatcher": "snatcher", "pony": "snatcher", "gnome": "gnome",
    "trudge": "trudge", "slow walker": "trudge", "slowwalker": "trudge",
    "robe": "robe", "headman": "headman",
    "huntsman": "huntsman", "hunter": "huntsman",
    "cleanup crew": "cleanup", "bomb thrower": "cleanup", "bombthrower": "cleanup",
    "clown": "clown", "beamer": "clown", "bella": "bella", "tricycle": "bella",
    # v10 roster (HUD names + prefab/class names)
    "animal": "animal",
    "reaper": "reaper", "runner": "reaper",
    "rugrat": "rugrat", "valuable thrower": "rugrat", "valuablethrower": "rugrat",
    "spewer": "spewer", "slow mouth": "spewer", "slowmouth": "spewer",
    "apex predator": "duck", "enemy - duck": "duck", "duck": "duck",
    "tick": "tick",
    "shadow child": "shadow", "thin man": "shadow", "thinman": "shadow", "enemy - thin man": "shadow",
    "peeper": "peeper", "ceiling eye": "peeper", "ceilingeye": "peeper",
    "elsa": "elsa",
    "oogly": "oogly",
    "gambit": "gambit", "spinny": "gambit",
    "heart hugger": "heart",
    "mentalist": "mentalist", "floater": "mentalist",
    "banger": "banger", "enemy - bang": "banger",
    "birthday boy": "birthday",
    "bowtie": "bowtie",
    "hidden": "hidden",
    "upscream": "upscream",
    "virus": "virus",
    "tumbler": "tumbler", "chef": "tumbler",
    "head grabber": "headgrab", "headgrabber": "headgrab", "head grab": "headgrab", "headgrab": "headgrab",
    "loom": "loom", "enemy - shadow": "loom",
    "enemy - head": "headman",
}
_ALIAS_ITEMS = sorted(ENEMY_ALIASES.items(), key=lambda kv: -len(kv[0]))


def enemy_key(name):
    """Map HUD/prefab enemy name to an ENEMIES key; unknown fails safe."""
    n = str(name or "").lower()
    for k, v in _ALIAS_ITEMS:
        if k in n:
            return v
    return "unknown"


def _in_tri(px, pz, ax, az, bx, bz, cx, cz):
    d1 = (px - bx) * (az - bz) - (ax - bx) * (pz - bz)
    d2 = (px - cx) * (bz - cz) - (bx - cx) * (pz - cz)
    d3 = (px - ax) * (cz - az) - (cx - ax) * (pz - az)
    has_neg = (d1 < 0) or (d2 < 0) or (d3 < 0)
    has_pos = (d1 > 0) or (d2 > 0) or (d3 > 0)
    return not (has_neg and has_pos)


def _nearest_walkable(walls, cx, cz, max_r=10):
    n = walls.shape[0]
    cx = max(0, min(n - 1, int(round(cx)))); cz = max(0, min(n - 1, int(round(cz))))
    if not walls[cz, cx]:
        return cx, cz
    best = None; bd = 1e9
    for r in range(1, max_r + 1):
        for dz in range(-r, r + 1):
            for dx in range(-r, r + 1):
                if max(abs(dx), abs(dz)) != r: continue
                x, z = cx + dx, cz + dz
                if 0 <= x < n and 0 <= z < n and not walls[z, x]:
                    d = dx * dx + dz * dz
                    if d < bd: bd = d; best = (x, z)
        if best is not None:
            return best
    return cx, cz


def _vertical_layers(walls, floor, colliders, minx, minz, cell):
    """(crawl, hop) grids from the dump's static collider boxes.

    crawl: a crouched player fits (1.7 m capsule x 0.25 scale, prefab) and a
    standing one does not, i.e. under furniture. Enemies follow the NavMesh.
    hop: blocked by something a jump clears. Jump apex 1.46 m = (17/2)^2 / (2*24.8)
    from JumpForce 17, mass 2, gravity 9.81 + CustomGravity 30/mass.
    ponytail: axis-aligned bounds, so rotated or hollow meshes count as solid
    (too few spots, never invented ones); use real meshes with v16 heights.
    """
    f = floor.copy()
    for _ in range(4):  # carry the floor height into the furniture next to it
        for ax, sh in ((0, 1), (0, -1), (1, 1), (1, -1)):
            f = np.where(np.isnan(f), np.roll(f, sh, axis=ax), f)
    n = len(walls); r = 0.2  # capsule radius
    low = np.zeros((n, n), bool); mid = low.copy(); high = low.copy()
    for c in colliders:
        if c.get("kind") != "static": continue
        x0 = max(0, math.ceil((c["x"] - c["sx"] / 2 - r - minx) / cell)); x1 = min(n - 1, math.floor((c["x"] + c["sx"] / 2 + r - minx) / cell))
        z0 = max(0, math.ceil((c["z"] - c["sz"] / 2 - r - minz) / cell)); z1 = min(n - 1, math.floor((c["z"] + c["sz"] / 2 + r - minz) / cell))
        if x1 < x0 or z1 < z0: continue
        s = np.s_[z0:z1 + 1, x0:x1 + 1]
        b, t = c["y"] - c["sy"] / 2 - f[s], c["y"] + c["sy"] / 2 - f[s]  # NaN compares False
        low[s] |= (b < 0.45) & (t > 0.15)
        mid[s] |= (b < 1.7) & (t > 0.45)
        high[s] |= (b < 2.2) & (t > 1.3)
    known = ~np.isnan(f)
    return known & ~low & mid, known & walls & (low | mid) & ~high


def load_latest_real_map(map_dir=None, force=False, map_file=None):
    """Load the newest real map dump written by RepoBot MapDump.cs, if any.

    map_dir overrides the map source (used by held-out-dump evaluation);
    map_file loads a specific dump; force clears the module cache so a
    different dump can be loaded in-process.
    """
    global REAL_MAP, REAL_META, REAL_MAP_LOADED
    if force:
        REAL_MAP_LOADED = False
    if REAL_MAP_LOADED:
        return REAL_MAP, REAL_META
    REAL_MAP_LOADED = True
    try:
        # Map dumps: explicit file, explicit map_dir, env override, repo-local
        # maps/ (server deployment), then local home maps/.
        files = []
        if map_file:
            files = [str(map_file)]
        else:
            dirs = []
            if map_dir:
                dirs.append(str(map_dir))
            for d in (os.environ.get("REPO_SIM_MAP_DIR"), str(ROOT_DIR / "maps"), str(REAL_MAP_DIR)):
                if d and d not in dirs:
                    dirs.append(d)
            for d in dirs:
                files = glob.glob(os.path.join(d, "*.json"))
                if files: break  # never pool dirs: a new game dump would silently change eval
        if not files:
            return None, {}
        files = sorted(files, key=os.path.getmtime)
        path = files[-1]
        d = json.loads(Path(path).read_text())
        if d.get("schema") != "repo.map_dump.v1":
            return None, {}
        verts = d.get("nav_vertices") or []
        tris = d.get("nav_triangles") or []
        if len(verts) < 3 or len(tris) < 3:
            return None, {}
        # Work in shifted coordinates (origin at min nav x/z - 2m) so the renderer
        # and existing grid code can keep non-negative world coordinates.
        minx = min(v[0] for v in verts) - 2.0
        minz = min(v[2] for v in verts) - 2.0
        maxx = max(v[0] for v in verts) + 2.0
        maxz = max(v[2] for v in verts) + 2.0
        cell = 0.5
        n = int(math.ceil(max(maxx - minx, maxz - minz) / cell)) + 1
        walls = np.ones((n, n), dtype=bool)
        floor = np.full((n, n), np.nan)  # walkable height, for crawl/hop spots
        # Rasterize the game's actual NavMesh triangles at 0.5 m cells.
        vg = [((v[0] - minx) / cell, (v[2] - minz) / cell) for v in verts]
        for ti in range(0, len(tris) - 2, 3):
            ia, ib, ic = tris[ti], tris[ti + 1], tris[ti + 2]
            if max(ia, ib, ic) >= len(vg): continue
            ax, az = vg[ia]; bx, bz = vg[ib]; cx, cz = vg[ic]
            x0 = max(0, int(math.floor(min(ax, bx, cx)))); x1 = min(n - 1, int(math.ceil(max(ax, bx, cx))))
            z0 = max(0, int(math.floor(min(az, bz, cz)))); z1 = min(n - 1, int(math.ceil(max(az, bz, cz))))
            tri_y = (verts[ia][1] + verts[ib][1] + verts[ic][1]) / 3.0
            for gz in range(z0, z1 + 1):
                pz = gz + 0.5
                for gx in range(x0, x1 + 1):
                    if walls[gz, gx] and _in_tri(gx + 0.5, pz, ax, az, bx, bz, cx, cz):
                        walls[gz, gx] = False; floor[gz, gx] = tri_y
        # Real levels have closed-door navmesh cuts: make door footprints passable
        # (the bot opens doors) and dilate walkable cells by 0.5 m once (player
        # capsule clearance) so the whole level is connected in the top-down grid.
        for c in (d.get("colliders") or []):
            if c.get("kind") != "door" or not (-2.0 <= c.get("y", 99) <= 3.5): continue
            x0 = (c["x"] - c["sx"] / 2.0 - minx) / cell
            x1 = (c["x"] + c["sx"] / 2.0 - minx) / cell
            z0 = (c["z"] - c["sz"] / 2.0 - minz) / cell
            z1 = (c["z"] + c["sz"] / 2.0 - minz) / cell
            for gz in range(max(0, int(math.floor(z0)) - 1), min(n - 1, int(math.ceil(z1)) + 1) + 1):
                for gx in range(max(0, int(math.floor(x0)) - 1), min(n - 1, int(math.ceil(x1)) + 1) + 1):
                    if walls[gz, gx]:
                        walls[gz, gx] = False
        open_cells = ~walls
        dil = open_cells.copy()
        dil[1:, :] |= open_cells[:-1, :]
        dil[:-1, :] |= open_cells[1:, :]
        dil[:, 1:] |= open_cells[:, :-1]
        dil[:, :-1] |= open_cells[:, 1:]
        walls = ~dil
        m = Map2D.__new__(Map2D)
        m.rng = random.Random(0)
        m.n = n
        m.walls = walls
        m.crawl, m.hop = _vertical_layers(walls, floor, d.get("colliders") or [], minx, minz, cell)
        ps = d.get("player_start") or [0, 0, 0]
        scx = (ps[0] - minx) / cell; scz = (ps[2] - minz) / cell
        m.spawn = _nearest_walkable(walls, scx, scz)
        ep = d.get("extraction") or {}
        if ep:
            m.extract = _nearest_walkable(walls, (ep.get("x", ps[0]) - minx) / cell, (ep.get("z", ps[2]) - minz) / cell)
        else:
            m.extract = m.spawn
        # same cover-cell precomputation as the synthetic map
        m.cover_cells = []
        for cz in range(1, n - 1):
            for cx in range(1, n - 1):
                if walls[cz, cx]: continue
                if walls[cz + 1, cx] or walls[cz - 1, cx] or walls[cz, cx + 1] or walls[cz, cx - 1]:
                    m.cover_cells.append((cx * cell, cz * cell))
        m.cover_grid = {}
        for px, pz in m.cover_cells:
            m.cover_grid.setdefault((int(px / 2.0), int(pz / 2.0)), []).append((px, pz))
        m.cover_cache = {}
        m.real = True
        m.real_level = d.get("level") or "?"
        m.real_session = d.get("session") or "?"
        m.real_source = path
        m.real_origin = (minx, minz)
        # Reachability field from extraction (flood fill on walkable cells).
        # Loot starts / spawn candidates on disconnected navmesh islands are
        # rejected: partial dumps (open doors/rooms not captured) otherwise
        # produced unreachable "starts" with straight-line distance fallbacks.
        m.extract_dist(m.extract[0] * cell, m.extract[1] * cell)
        reach = np.isfinite(m._ext_field)
        if not reach[m.spawn[1], m.spawn[0]]:
            best = None; bd = 1e9
            zz, xx = np.nonzero(reach)
            for z2, x2 in zip(zz.tolist(), xx.tolist()):
                d = (x2 - m.spawn[0]) ** 2 + (z2 - m.spawn[1]) ** 2
                if d < bd: bd = d; best = (x2, z2)
            if best is not None:
                m.spawn = best
        vals = []
        for v in (d.get("valuables") or []):
            vals.append({"name": v.get("name"), "value": v.get("value"), "mass": v.get("mass"),
                         "volume": v.get("volume"), "x": round((v["x"] - minx), 2), "z": round((v["z"] - minz), 2)})
        ens = []
        for e in (d.get("enemies_at_dump") or []):
            ens.append({"name": e.get("name"), "type": enemy_key(e.get("name")), "state": e.get("state"),
                        "x": round((e["x"] - minx), 2), "z": round((e["z"] - minz), 2)})
        m.real_valuables = vals
        # v6 task starts: real valuable locations at a real walking distance from
        # extraction (18-75 m) so episodes require traversing the actual map.
        # v10: only walkable cells reachable from extraction on this dump.
        loot_by_spot = {}
        for v in vals:
            gx, gz = _nearest_walkable(walls, v["x"] / cell, v["z"] / cell, 20)
            if not reach[gz, gx]:
                continue
            wx, wz = gx * cell, gz * cell
            walk_d = float(m._ext_field[gz, gx])
            if not (18.0 <= walk_d <= 75.0):
                continue
            spot = (round(wx, 1), round(wz, 1))
            val = float(v.get("value") or START_VALUE)
            prev = loot_by_spot.get(spot)
            if prev is None or val > prev["value"]:
                loot_by_spot[spot] = {"name": v.get("name"), "value": val, "x": wx, "z": wz,
                                      "path_m": round(float(walk_d), 1)}
        # v17: everything the robot can walk to, and the level-1 quota over the whole map.
        m.real_loot = []
        for v in vals:
            gx, gz = _nearest_walkable(walls, v["x"] / cell, v["z"] / cell, 20)
            if reach[gz, gx]:
                m.real_loot.append({"name": v["name"], "value": float(v["value"] or START_VALUE), "x": gx * cell, "z": gz * cell})
        m.quota = int(QUOTA_SHARE * sum(float(v["value"] or 0) for v in vals))
        m.real_loot_starts = sorted(loot_by_spot.values(), key=lambda q: (q["path_m"], q["x"], q["z"]))
        m.real_enemies = ens
        spawn_pts = []
        for e in ens:
            gx, gz = int(round(e["x"] / cell)), int(round(e["z"] / cell))
            gx, gz = _nearest_walkable(walls, gx, gz, 25)
            if reach[gz, gx]:
                spawn_pts.append((gx * cell, gz * cell))
        # plus a few reachable navmesh points so scenario enemies can always be placed
        if len(spawn_pts) < 12:
            step = max(4, n // 8)
            for gz in range(2, n - 2, step):
                for gx in range(2, n - 2, step):
                    if (not walls[gz, gx]) and reach[gz, gx]:
                        spawn_pts.append((gx * cell, gz * cell))
        m.enemy_spawns = spawn_pts
        REAL_MAP = m
        REAL_META = {"source": path, "level": m.real_level, "session": m.real_session,
                     "valuables": len(vals), "enemies": ens, "nav_cells": int((~walls).sum()),
                     "grid": n, "cell": cell, "origin": [minx, minz], "shifted_extraction":
                     [m.extract[0] * cell, m.extract[1] * cell],
                     "shifted_spawn": [m.spawn[0] * cell, m.spawn[1] * cell],
                     "loot_starts": len(m.real_loot_starts),
                     "loot_start_dist_m": [m.real_loot_starts[0]["path_m"], m.real_loot_starts[-1]["path_m"]] if m.real_loot_starts else []}
        return REAL_MAP, REAL_META
    except Exception as ex:
        REAL_META = {"error": str(ex)}
        return None, REAL_META


def set_multi_maps_dir(map_dir=None):
    """Load real map dumps from a directory for per-seed multi-dump sampling.

    Passing None disables multi-map mode. Primary load_latest_real_map() is
    restored to the default single dump afterwards so metadata/UI stay stable.
    """
    global MULTI_MAPS, _MULTI_MAPS_INIT
    _MULTI_MAPS_INIT = True
    if not map_dir:
        MULTI_MAPS = []
        return []
    paths = sorted(glob.glob(os.path.join(str(map_dir), "*.json")))
    maps = []
    for path in paths:
        m, _meta = load_latest_real_map(force=True, map_file=path)
        if m is None:
            continue
        if not getattr(m, "real_loot_starts", None):
            continue
        m.real_dump_id = os.path.basename(path)
        maps.append(m)
    MULTI_MAPS = maps
    load_latest_real_map(force=True)  # restore primary single map for metadata
    return maps


def get_map(seed, size=64):
    """Real game map when a MapDump is available; otherwise synthetic fallback.

    When REPO_SIM_MULTI_MAPS_DIR is set (or set_multi_maps_dir was called), a
    deterministic per-seed dump is chosen from the multi-dump collection.
    """
    global _MULTI_MAPS_INIT
    if not _MULTI_MAPS_INIT and os.environ.get("REPO_SIM_MULTI_MAPS_DIR"):
        set_multi_maps_dir(os.environ["REPO_SIM_MULTI_MAPS_DIR"])
    if MULTI_MAPS:
        return MULTI_MAPS[int(seed) % len(MULTI_MAPS)]
    real, _meta = load_latest_real_map()
    if real is not None:
        return real
    key = (seed, size)
    if key not in _MAP_CACHE:
        _MAP_CACHE[key] = Map2D(seed, size)
    return _MAP_CACHE[key]


class Map2D:
    def __init__(self, seed=0, size=64):
        self.rng = random.Random(seed)
        self.n = size
        self.walls = np.zeros((size, size), dtype=bool)
        self.walls[0, :] = self.walls[-1, :] = True
        self.walls[:, 0] = self.walls[:, -1] = True
        # scattered interior clutter: shelves/tables/crates (rectangles)
        for _ in range(int(size * 0.9)):
            w = self.rng.randint(1, 4); h = self.rng.randint(1, 4)
            x = self.rng.randint(2, size - w - 2); y = self.rng.randint(2, size - h - 2)
            # keep spawn (left-middle) and extraction (right-middle) areas clear
            if x < 10 and abs(y - size // 2) < 6: continue
            if x + w > size - 10 and abs(y - size // 2) < 6: continue
            self.walls[y:y + h, x:x + w] = True
        # a few room walls with door gaps
        for x in range(size // 3, size, size // 3):
            if x >= size - 1: continue
            for y in range(1, size - 1):
                if abs(y - size // 2) < 3 or abs(y - size // 4) < 2 or abs(y - 3 * size // 4) < 2: continue
                if self.rng.random() < 0.72:
                    self.walls[y, x] = True
        self.spawn = self.free_near((5, size // 2))
        self.extract = self.free_near((size - 6, size // 2))
        # precompute cover candidates: walkable cells with an adjacent wall/clutter
        self.cover_cells = []
        for cz in range(1, self.n - 1):
            for cx in range(1, self.n - 1):
                if self.walls[cz, cx]: continue
                if (self.walls[cz + 1, cx] or self.walls[cz - 1, cx]
                        or self.walls[cz, cx + 1] or self.walls[cz, cx - 1]):
                    self.cover_cells.append((cx * CELL, cz * CELL))
        self.cover_grid = {}
        for px, pz in self.cover_cells:
            self.cover_grid.setdefault((int(px / 2.0), int(pz / 2.0)), []).append((px, pz))
        self.cover_cache = {}

    def free_near(self, cell):
        x, y = cell
        best = cell; bd = 1e9
        for yy in range(self.n):
            for xx in range(self.n):
                if not self.walls[yy, xx]:
                    d = (xx - x) ** 2 + (yy - y) ** 2
                    if d < bd: bd = d; best = (xx, yy)
        return best

    crawl = hop = None  # synthetic maps have no heights

    def nearest_crawl(self, x, z, max_dist=7.0):
        """((spot), (entry)) of the closest reachable space under furniture, or None."""
        if self.crawl is None: return None
        cx, cz = int(round(x / CELL)), int(round(z / CELL))
        if not hasattr(self, "crawl_cache"): self.crawl_cache = {}
        if (cx, cz) in self.crawl_cache: return self.crawl_cache[cx, cz]
        k = int(max_dist / CELL); best = None; bd = max_dist
        z0, x0 = max(1, cz - k), max(1, cx - k)
        for dz, dx in np.argwhere(self.crawl[z0:min(self.n - 1, cz + k + 1), x0:min(self.n - 1, cx + k + 1)]):
            sz, sx = int(z0 + dz), int(x0 + dx); d = math.hypot(sx - cx, sz - cz) * CELL
            if d >= bd: continue
            for ez, ex in ((sz, sx), (sz + 1, sx), (sz - 1, sx), (sz, sx + 1), (sz, sx - 1)):
                if not self.walls[ez, ex] and self.los(cx * CELL, cz * CELL, ex * CELL, ez * CELL):
                    bd = d; best = ((sx * CELL, sz * CELL), (ex * CELL, ez * CELL)); break
        self.crawl_cache[cx, cz] = best
        return best

    def hop_target(self, x, z, ex, ez, reach):
        """Landing spot behind a low obstacle, farthest from the threat, or None."""
        if self.hop is None: return None
        cx, cz = int(round(x / CELL)), int(round(z / CELL)); best = None; bs = -1e9
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            for k in range(1, int(reach / (CELL * math.hypot(dx, dz))) + 1):
                gx, gz = cx + dx * k, cz + dz * k
                if not (0 <= gx < self.n and 0 <= gz < self.n): break
                if not self.walls[gz, gx]:
                    if k > 1:
                        lx, lz = gx * CELL, gz * CELL
                        s = math.hypot(lx - ex, lz - ez) - 0.3 * self.extract_dist(lx, lz)
                        if s > bs: bs = s; best = (lx, lz)
                    break
                if not self.hop[gz, gx]: break
        return best

    def walkable(self, x, z):
        cx, cz = int(round(x / CELL)), int(round(z / CELL))
        return 0 <= cx < self.n and 0 <= cz < self.n and not self.walls[cz, cx]

    def los(self, ax, az, bx, bz, low=False):
        """Grid line-of-sight at torso height (obstacles block).

        low: one end lies under furniture, so furniture with space under it does
        not hide them. APPROX, and the harsher choice for the player.
        """
        ax /= CELL; az /= CELL; bx /= CELL; bz /= CELL
        d = math.hypot(bx - ax, bz - az)
        steps = max(1, int(d * 2.0))
        for i in range(1, steps):
            x = ax + (bx - ax) * i / steps; z = az + (bz - az) * i / steps
            cx, cz = int(round(x)), int(round(z))
            if 0 <= cx < self.n and 0 <= cz < self.n and self.walls[cz, cx] \
                    and not (low and self.crawl is not None and self.crawl[cz, cx]): return False
        return True

    def flat_walls(self):
        """Walls as one bytes string: plain lookups are several times faster than numpy's."""
        if getattr(self, "_flat", None) is None: self._flat = np.asarray(self.walls, bool).tobytes()
        return self._flat

    def clear(self, ax, az, bx, bz, r=0.0):
        """A body can walk this straight line with r metres to spare on both sides."""
        dx, dz = bx - ax, bz - az; d = math.hypot(dx, dz)
        k = max(1, int(d / 0.12)); w, n = self.flat_walls(), self.n
        ox, oz = (-dz / d * r / CELL, dx / d * r / CELL) if r and d > 1e-6 else (0.0, 0.0)
        x = ax / CELL + 0.5; z = az / CELL + 0.5; dx /= CELL * k; dz /= CELL * k
        for _ in range(k):
            x += dx; z += dz
            cx, cz = int(x + ox), int(z + oz)
            if not (0 <= cx < n and 0 <= cz < n) or w[cz * n + cx]: return False
            if r:
                cx, cz = int(x - ox), int(z - oz)
                if not (0 <= cx < n and 0 <= cz < n) or w[cz * n + cx]: return False
        return True

    def bfs_path(self, sx, sz, tx, tz, max_expand=9000):
        """Shortest walk on the grid, pulled tight into the straight lines a NavMeshAgent walks."""
        n = self.n; w = self.flat_walls()
        sc = (max(0, min(n - 1, int(round(sx / CELL)))), max(0, min(n - 1, int(round(sz / CELL)))))
        tc = (max(0, min(n - 1, int(round(tx / CELL)))), max(0, min(n - 1, int(round(tz / CELL)))))
        if w[sc[1] * n + sc[0]]: sc = _nearest_walkable(self.walls, sc[0], sc[1], 8)
        if w[tc[1] * n + tc[0]]: tc = _nearest_walkable(self.walls, tc[0], tc[1], 8)
        if sc == tc: return [(tx, tz)]
        start, goal = sc[1] * n + sc[0], tc[1] * n + tc[0]
        prev = {start: -1}; queue = [start]
        for cur in queue:  # grows while it is walked through
            if cur == goal or len(queue) > max_expand + 200: break
            cx = cur % n
            c = cur + 1
            if cx + 1 < n and not w[c] and c not in prev: prev[c] = cur; queue.append(c)
            c = cur - 1
            if cx and not w[c] and c not in prev: prev[c] = cur; queue.append(c)
            c = cur + n
            if c < n * n and not w[c] and c not in prev: prev[c] = cur; queue.append(c)
            c = cur - n
            if c >= 0 and not w[c] and c not in prev: prev[c] = cur; queue.append(c)
        if goal not in prev: return [(tx, tz)]
        path = []; cur = goal
        while cur != -1: path.append((cur % n * CELL, cur // n * CELL)); cur = prev[cur]
        path.reverse()
        tight = [path[0]]; i = 0; last = len(path) - 1
        while i < last:
            j = i + 1; step = 1  # reach further in doubling steps, then halve back
            while step:
                if j + step <= last and self.clear(*path[i], *path[j + step], 0.2): j += step; step *= 2
                else: step //= 2
            tight.append(path[j]); i = j
        tight[-1] = (tx, tz)  # the exact target instead of its cell's middle
        return tight

    def steer(self, x, z, tx, tz, step):
        """Simple grid-steered movement toward target, with slide fallback."""
        dx, dz = tx - x, tz - z
        dist = math.hypot(dx, dz)
        if dist < 1e-6: return x, z
        dx /= dist; dz /= dist
        for ang in (0, 0.5, -0.5, 1.0, -1.0, 1.57, -1.57, 2.2, -2.2):
            ca, sa = math.cos(ang), math.sin(ang)
            nx = x + (dx * ca - dz * sa) * step
            nz = z + (dx * sa + dz * ca) * step
            if self.walkable(nx, nz):
                return nx, nz
        return x, z

    def away_step(self, x, z, ex, ez, step):
        """Move away from enemy; prefer open space (small BFS-ish local probe)."""
        dx, dz = x - ex, z - ez
        d = math.hypot(dx, dz)
        if d < 1e-6: dx, dz, d = 1.0, 0.0, 1.0
        dx /= d; dz /= d
        best = None; bs = -1e9
        for k in range(-6, 7):
            ang = k * 0.28
            ca, sa = math.cos(ang), math.sin(ang)
            vx = dx * ca - dz * sa; vz = dx * sa + dz * ca
            nx, nz = x + vx * step, z + vz * step
            if not self.walkable(nx, nz): continue
            # prefer directions that increase distance from enemy and stay away from walls
            openness = 0
            for lx, lz in ((1.2, 0), (-1.2, 0), (0, 1.2), (0, -1.2)):
                if self.walkable(nx + lx, nz + lz): openness += 1
            nd = math.hypot(nx - ex, nz - ez)
            sc = nd + openness * 0.35 - abs(k) * 0.03
            if sc > bs: bs = sc; best = (nx, nz)
        return best if best else (x, z)

    def flee_path(self, rng, x, z, threats):
        """Where to run, as the live bot picks it (BotController.PickFleeGoal): out of 28 points
        6-18 m away, one far from the threat, with several exits, better still behind a wall.
        threats: (x, z) of everything dangerous nearby, worst first. None = nowhere good to go."""
        n = self.n; ex, ez = threats[0]
        sc = _nearest_walkable(self.walls, x / CELL, z / CELL, 8)
        start = (sc[0], sc[1]); prev = {start: None}; steps = {start: 0}
        q = collections.deque([start]); room = min(1.5, math.hypot(ex - x, ez - z) * 0.7)
        while q:  # flood fill around the threat, so the way out never runs through it
            cur = q.popleft()
            if steps[cur] * CELL >= 30.0: break
            for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                c = (cur[0] + dx, cur[1] + dz)
                if (c in prev or not (0 <= c[0] < n and 0 <= c[1] < n) or self.walls[c[1], c[0]]
                        or math.hypot(c[0] * CELL - ex, c[1] * CELL - ez) < room): continue
                prev[c] = cur; steps[c] = steps[cur] + 1; q.append(c)
        now = math.hypot(x - ex, z - ez); best = None; bs = -1e9
        for _ in range(28):
            a = rng.uniform(0, 2 * math.pi); far = rng.uniform(6.0, 18.0)
            c = _nearest_walkable(self.walls, (x + math.cos(a) * far) / CELL, (z + math.sin(a) * far) / CELL, 7)
            if c not in prev: continue
            gx, gz = c[0] * CELL, c[1] * CELL
            threat, own, walk = math.hypot(gx - ex, gz - ez), math.hypot(gx - x, gz - z), steps[c] * CELL
            if own < 2.5 or threat < now + 2.0 or walk > own * 2.1 + 3.0: continue
            exits = sum(self.los(gx, gz, gx + 3.2 * math.cos(k * math.pi / 4), gz + 3.2 * math.sin(k * math.pi / 4)) for k in range(8))
            score = threat * 1.8 + 0.35 * own + exits * 1.6 - walk * 0.25 + (0.0 if self.los(ex, ez, gx, gz) else 10.0)
            others = [math.hypot(gx - ox, gz - oz) for ox, oz in threats[1:]]
            if others and min(others) < 3.2: continue
            score -= sum((6.0 - d) * 4.5 for d in others if d < 6.0)
            if score > bs: bs = score; best = c
        if best is None: return None
        path = []
        while best is not None: path.append((best[0] * CELL, best[1] * CELL)); best = prev[best]
        return path[::-1]

    def extract_dist(self, x, z):
        """Walking distance (m) to extraction, from a flood fill cached per map."""
        if getattr(self, "_ext_field", None) is None:
            field = np.full((self.n, self.n), np.inf)
            start = (int(self.extract[1]), int(self.extract[0]))
            field[start] = 0.0
            q = collections.deque([start])
            while q:
                cz, cx = q.popleft()
                for nz, nx in ((cz + 1, cx), (cz - 1, cx), (cz, cx + 1), (cz, cx - 1)):
                    if 0 <= nz < self.n and 0 <= nx < self.n and not self.walls[nz, nx] and field[nz, nx] == np.inf:
                        field[nz, nx] = field[cz, cx] + CELL
                        q.append((nz, nx))
            self._ext_field = field
        cx, cz = int(round(x / CELL)), int(round(z / CELL))
        d = self._ext_field[cz, cx] if 0 <= cx < self.n and 0 <= cz < self.n else np.inf
        return float(d) if np.isfinite(d) else math.hypot(x - self.extract[0] * CELL, z - self.extract[1] * CELL)

    def nearest_cover(self, x, z, ex, ez, max_dist=7.0):
        """Nearest walkable cover cell that breaks LOS from enemy."""
        pc = tuple(int(round(v / CELL)) for v in (x, z, ex, ez))
        if pc in self.cover_cache:
            return self.cover_cache[pc]
        # Search from the cell centre so a cached result never depends on call order.
        x, z, ex, ez = (c * CELL for c in pc)
        r = int(max_dist / 2.0) + 1
        bx, bz = int(x / 2.0), int(z / 2.0)
        best = None; bs = 1e9
        for gx in range(bx - r, bx + r + 1):
            for gz in range(bz - r, bz + r + 1):
                for px, pz in self.cover_grid.get((gx, gz), ()):
                    d = math.hypot(px - x, pz - z)
                    if d > max_dist: continue
                    # Allow the player's current cover cell (d ~ 0): skipping it
                    # caused MOVE_TO_COVER to pick an adjacent cover cell every
                    # tick and oscillate forever instead of settling.
                    if self.los(px, pz, ex, ez): continue
                    th = math.hypot(px - ex, pz - ez)
                    sc = d * 0.7 + th * 0.3
                    if sc < bs: bs = sc; best = (px, pz)
        if len(self.cover_cache) > 200000:
            self.cover_cache.clear()
        self.cover_cache[pc] = best
        return best

    def wall_min(self, x, z):
        cx, cz = int(round(x / CELL)), int(round(z / CELL))
        m = 3.0
        for ox, oz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            for k in range(1, 7):
                xx, zz = cx + ox * k, cz + oz * k
                if not (0 <= xx < self.n and 0 <= zz < self.n) or self.walls[zz, xx]:
                    m = min(m, k * CELL); break
        return max(0.0, min(1.0, m / 3.0))

    def exits(self, x, z):
        n = 0
        for k in range(8):
            a = k * math.pi / 4
            if self.walkable(x + math.cos(a) * 2.0, z + math.sin(a) * 2.0): n += 1
        return n


class NeuralPolicy:
    def __init__(self, path=POLICY_JSON):
        self.mean, self.std, self.W1, self.b1, self.W2, self.b2 = load_policy_arrays(path, np.float32)

    def probs(self, f):
        x = (np.asarray(f, dtype=np.float32) - self.mean) / self.std
        h = np.tanh(x @ self.W1 + self.b1)
        z = h @ self.W2 + self.b2
        z -= z.max(); e = np.exp(z)
        return e / e.sum()


def _wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def is_chasing(e):
    st = e["state"].lower()
    return bool(e["alerted"]) and not ("investigat" in st or "sneak" in st or st.startswith("leave"))


def danger_score(e, dist):
    """Lowest wins; same weights as live GameRefs.NearestThreat."""
    st = e["state"].lower(); score = dist
    if is_chasing(e): score -= 100.0
    elif e["aiming"]: score -= 70.0
    if "investigat" in st or "sneak" in st: score -= 8.0
    if ENEMIES[e["type"]]["explosive"]: score -= 15.0
    if e["type"] in CLASS_COVER: score -= 4.0
    return score


def rank_threats(enemies, px, pz, los):
    """Perceived enemies, most dangerous first (live NearestThreat perception rule)."""
    out = []
    for i, e in enumerate(enemies):
        d = math.hypot(e["x"] - px, e["z"] - pz)
        if d > PERCEIVE_RADIUS: continue
        if not is_chasing(e) and not e["aiming"] and d > 3.0 and not los(px, pz, e["x"], e["z"]): continue
        out.append((danger_score(e, d), i, e, d))
    out.sort(key=lambda r: r[:2])
    return [(e, d) for _s, _i, e, d in out]


def features(state, enemy, env):
    x, z, heading, hp, carrying, value, crouch, sprint, speed, stamina = state
    ex, ez = enemy["x"], enemy["z"]; spec = ENEMIES[enemy["type"]]
    dx, dz = ex - x, ez - z
    dist = max(0.05, math.hypot(dx, dz))
    ang = math.atan2(dx, dz) - heading
    while ang > math.pi: ang -= 2 * math.pi
    while ang < -math.pi: ang += 2 * math.pi
    closing = enemy.get("closing", 0.0)
    nm = enemy["type"]
    chasing = 1.0 if enemy.get("alerted") else 0.0
    attacking = 1.0 if enemy.get("aiming", False) else 0.0
    look_state = 1.0 if spec["lookunder"] and enemy.get("alerted") else 0.0
    look_class = 1.0 if nm in CLASS_LOOKUNDER else 0.0
    cover_class = 1.0 if nm in CLASS_COVER else 0.0
    hunting = 1.0 if enemy.get("investigating", False) else 0.0
    # velocity away from enemy (player movement heading only approximated)
    away = 1.0 if math.cos(ang) < -0.3 else 0.0
    t2 = [0.0] * 8
    second = env.get("second")
    if second is not None:
        dx2, dz2 = second["x"] - x, second["z"] - z
        a2 = math.atan2(dx2, dz2) - heading; n2 = second["type"]
        t2 = [1.0 / (1.0 + math.hypot(dx2, dz2)), math.sin(a2), math.cos(a2),
              float(is_chasing(second)), float(second["aiming"]), float(n2 in CLASS_COVER),
              float(n2 in CLASS_LOOKUNDER), float(ENEMIES[n2]["explosive"])]
    loot_dist = env.get("loot_dist")
    return np.array([
        min(1.5, dist / 12.0), 1.0 / (1.0 + dist), closing,
        math.sin(ang), math.cos(ang), chasing, attacking,
        1.0 if env.get("cover_available", False) else 0.0, look_state,
        1.0 if nm == "gnome" else 0.0, cover_class, look_class,
        1.0 if spec["explosive"] else 0.0, env["threat_count"] / 4.0,
        max(0.0, min(1.0, hp / 100.0)), 1.0 if carrying else 0.0,
        math.log1p(max(0.0, value)) / 10.0, 1.0 if crouch else 0.0,
        1.0 if sprint else 0.0, min(1.5, speed / 5.0), 1.0 if stamina < 0.35 else 0.0,
        env["wall_min"], min(1.5, env["ext_dist"] / 20.0), away, hunting,
        1.0 if dist <= 2.5 else 0.0, 1.0 if hp < 40 else 0.0,
        1.0 if not env.get("los", True) else 0.0,
        min(5.0, enemy.get("unseen_t", 0.0)) / 5.0,
        min(1.5, enemy.get("state_t", 0.0) / 2.0) if attacking else 0.0,
        1.0 if env.get("on_screen", True) else 0.0,
        math.cos(enemy.get("heading", 0.0) - math.atan2(-dx, -dz)),
        *t2,
        0.0 if loot_dist is None else 1.0,
        0.0 if loot_dist is None else min(1.5, loot_dist / 20.0),
        1.0 if env.get("extraction_active", False) else 0.0,
        env.get("extraction_t", 0.0) / 5.0,
    ], dtype=np.float32)


MASK_VERSION = 16  # saved with every policy; 12 = Trudge/Robe locked to FLEE (the bot's C# copy)


def policy_mask_version(path):
    """Mask a saved policy was built for (files before v13 do not record it)."""
    return int(json.loads(Path(path).read_text()).get("mask_version", 12))


def policy_options(mask_version):
    """Options a policy with this mask version may use."""
    return OPTIONS if mask_version >= 16 else OPTIONS[:N_V14_OPTIONS if mask_version >= 14 else N_BASE_OPTIONS]


def option_mask(enemy, state, env, dist, mask_version=MASK_VERSION):
    """An option is allowed only if veto(option) would leave it unchanged."""
    n = len(policy_options(mask_version))
    return [i < n and veto(i, enemy, state, env, dist, mask_version)[0] == i for i in range(len(OPTIONS))]


def _veto_move(opt, enemy, env, threat_dist):
    """Movement (v14) and fighting (v16): physically possible now, and not plainly suicidal."""
    nm = enemy["type"]; spec = ENEMIES[nm]
    if opt not in env.get("can", ()):
        return 0, "not_possible"
    alerted = bool(enemy.get("alerted")); los = bool(env.get("los", True))
    if opt == SNEAK and alerted and los and threat_dist <= max(4.0, spec["rng"] + 1.5):
        return 0, "veto_sneak_close"
    if opt == HIDE and (nm == "gnome" or spec["explosive"] or (nm in CLASS_LOOKUNDER and alerted)):
        return 0, "veto_hide"
    passive = not alerted and not enemy.get("aiming") and not enemy.get("investigating") and threat_dist > 3.0
    if passive and opt not in (SNEAK, SPRINT, SLAM, WEAPON):
        return 0, "passive_threat"
    return opt, "net_move"


def veto(opt, enemy, state, env, threat_dist, mask_version=MASK_VERSION):
    """Mechanics safety mask for the 2D lab.

    Earlier revisions hard-forced FLEE for every alerted cover-class enemy and
    CONTINUE for gnomes while carrying, which made Snatcher / Cleanup Crew /
    gnome scenarios effectively unwinnable (hence 0% survival and no RL signal).
    The mask now keeps only real safety constraints and lets the policy choose
    MOVE_TO_COVER / CROUCH_FREEZE when cover is available.
    """
    if opt >= N_BASE_OPTIONS:
        return _veto_move(opt, enemy, env, threat_dist)
    nm = enemy["type"]; spec = ENEMIES[nm]
    x, z, heading, hp, carrying, value, crouch, sprint, speed, stamina = state
    look = nm in CLASS_LOOKUNDER
    cover_avail = bool(env.get("cover_available", False))
    hard_explosive = spec["explosive"] and threat_dist <= 7.5
    alerted = bool(enemy.get("alerted"))
    los_now = bool(env.get("los", True))
    if nm == "gnome":
        # In range while empty-handed: grab & throw (option 4). Otherwise allow
        # CONTINUE or FLEE (even while carrying: FLEE doesn't drop the item for
        # gnomes, and gnomes are slower than a carrying player).
        if (not carrying) and threat_dist <= 2.35:
            return (4 if opt == 4 else 0), "gnome_rule"
        return (opt if opt in (0, 3) else 0), "gnome_rule"
    # Look-under enemies, alerted or close enough to swing: never crouch (they
    # look under things). v13: Trudge/Robe may also walk on or break line of
    # sight; forcing FLEE here left the policy no choice at all, and held-out
    # tests showed walking on / cover beats fleeing. Reaper keeps the FLEE rule.
    if look and (alerted or threat_dist <= max(4.0, spec["rng"] + 2.0)):
        if mask_version >= 13 and nm != "reaper" and (opt == 0 or (opt == 2 and cover_avail)):
            return opt, "net_lookunder"
        return 3, "net" if opt == 3 else "veto_lookunder"
    # An unaware, non-attacking, non-investigating enemy far away is not a
    # reason to stop or take cover (prevents idle cover/freeze chattering).
    # Exception: a look-under enemy inside its danger radius is still handled
    # by the look-under FLEE rule above (keep one consistent fixed point).
    look_zone = look and threat_dist <= max(4.0, spec["rng"] + 2.0)
    if (not alerted) and (not enemy.get("aiming")) and (not enemy.get("investigating")) \
            and threat_dist > 3.0 and not look_zone:
        # Passive-unaware far enemy: only CONTINUE is needed (no cover/freeze/
        # flee chattering against an enemy that has not noticed the player).
        return 0, "passive_threat"
    # Snatcher: cover / breaking LOS is the documented counter-play; fleeing in
    # the open gets you punched/kicked (front punch ~5 m, back kick ~2.2 m).
    # When a cover cell is reachable, turn FLEE into MOVE_TO_COVER instead of
    # letting the policy sprint away in the open.
    if nm == "snatcher" and alerted and cover_avail and opt == 3:
        return 2, "veto_snatcher_flee_cover"
    if hard_explosive:
        # Cover is the counter-play; never allow freezing in the open.
        if opt == 3: return 3, "net"
        if opt == 2 and cover_avail: return 2, "net_cover"
        # v14: the bomb has no proximity trigger and a 3 m blast, so walking on is a
        # real choice (the 5 m radius and early fuse behind this rule were wrong).
        if opt == 0 and mask_version >= 14: return 0, "net"
        if opt == 1 and not los_now: return 1, "net_covered"
        return 3, "veto_explosive"
    # EnemyVision: crouching only slows sight; once an enemy is alerted and has
    # LOS, freezing in the open still gets you shot. Crouch is safe only when
    # LOS is already broken (behind cover) or before the enemy has noticed you.
    avoid_hide = bool(spec.get("avoid_hide")) and alerted
    crouch_safe = (not look) and (not spec["explosive"]) and (not alerted or not los_now) and not avoid_hide
    if opt in (1, 2) and not crouch_safe:
        # Cover-capable enemies: allow reaching cover, or crouching only when
        # line of sight is already broken (crouch in the open is a death trap).
        if nm in CLASS_COVER and not avoid_hide:
            if opt == 2 and cover_avail:
                return 2, "net_cover"
            if opt == 1 and not los_now:
                return 1, "net_covered"
        return 3, "veto_crouch_unsafe"
    if opt == 4: return (1 if crouch_safe else 3), "veto_throw_non_gnome"
    # Hard-chase safety veto (mirrors live hardChase): when an alerted cover-class
    # enemy is close, CONTINUE is not allowed; react with cover/crouch/flee.
    snatcher_near = (nm == "snatcher" and threat_dist <= spec["notice"])
    if opt == 0 and ((alerted and nm in CLASS_COVER and threat_dist <= max(4.0, spec["rng"] + 1.5)) or snatcher_near):
        if cover_avail and not avoid_hide:
            return 2, "veto_continue_close"
        return 3, "veto_continue_close"
    return opt, "net"


class RulesPolicy:
    def act(self, state, enemy, env):
        nm = enemy["type"]; spec = ENEMIES[nm]; dist = math.hypot(enemy["x"] - state[0], enemy["z"] - state[1])
        if nm == "gnome":
            return (4 if (not state[4] and dist <= 2.35) else 0)
        if nm in CLASS_LOOKUNDER or (spec["explosive"] and dist <= 7.5):
            return 3
        alerted = enemy.get("alerted")
        if alerted and nm in CLASS_COVER and not spec.get("avoid_hide") and dist < max(8.0, spec["rng"] + 1.5):
            return 2 if env["cover_available"] else 3
        if alerted and dist < spec["rng"] + 1.5:
            return 2 if (env["cover_available"] and nm in CLASS_COVER and not spec.get("avoid_hide")) else 3
        if alerted and nm in CLASS_COVER:
            return 2 if (env["cover_available"] and not spec.get("avoid_hide")) else 3
        return 0


class RandomPolicy:
    def __init__(self, seed=0): self.rng = random.Random(seed)
    def act(self, state, enemy, env): return self.rng.randrange(5)


def _toward(x, z, tx, tz, step):
    """Straight step that ignores the grid (crawling into or out of furniture)."""
    d = math.hypot(tx - x, tz - z)
    return (tx, tz) if d <= step else (x + (tx - x) / d * step, z + (tz - z) / d * step)


def potential(m, px, pz, hp, value, target, haul, quota):
    """Phi(s) for potential-based shaping: share of the quota brought back + HP.

    The item in hand (value) or being fetched (target) counts by how much of its round
    trip is done. Only the trainer uses it, and it telescopes away, so it cannot be farmed.
    """
    share = haul / quota
    if value or target:
        left = m.extract_dist(px, pz)
        trip = 60.0
        if not value:
            left = math.hypot(target["x"] - px, target["z"] - pz) + m.extract_dist(target["x"], target["z"])
        share += (value or target["value"]) / quota * (1.0 - min(1.0, left / trip))
    return min(1.0, share) + 0.5 * max(0.0, hp) / 100.0


SM_CLASSES = {
    "trudge": RE.TrudgeSM, "gnome": RE.GnomeSM, "robe": RX.RobeSM, "huntsman": RX.HunterSM,
    "cleanup": RX.BombThrowerSM, "clown": RX.BeamerSM, "headman": RX.HeadmanSM, "snatcher": RX.SnatcherSM,
    "animal": RN.AnimalSM, "reaper": RN.RunnerSM, "rugrat": RN.ValuableThrowerSM, "spewer": RN.SlowMouthSM,
    "duck": RN.DuckSM, "tick": RN.TickSM, "shadow": RN.ThinManSM, "peeper": RN.CeilingEyeSM, **RV.SMS,
}


def run_episode(map_seed, scenario, policy, max_t=DEFAULT_MAX_T, use_veto=True, snap_cb=None):
    m = get_map(map_seed)
    rng = random.Random(map_seed * 131 + 7)
    ex_x, ex_z = m.extract[0] * CELL, m.extract[1] * CELL
    # v17: a whole round. Start at the truck with empty hands, bring loot to the extraction
    # point until the quota is met, then extract.
    px, pz = m.spawn[0] * CELL, m.spawn[1] * CELL
    floor_loot = [dict(v) for v in getattr(m, "real_loot", [])] or [{"name": "default", "value": START_VALUE, "x": px, "z": pz}]
    quota = min(getattr(m, "quota", 0) or START_VALUE, sum(v["value"] for v in floor_loot))
    haul = 0.0; items = 0
    loot_name = ""
    start_px, start_pz = px, pz
    heading = math.atan2(ex_x - px, ex_z - pz)
    hp = 100.0; stamina = 1.0; carrying = False; value = 0.0
    dropped = None  # the item to fetch: one still lying around, or one the robot had to let go
    crouch = False; sprint = False; speed = 0.0
    enemies = []
    # Own random stream, so fights leave the older parts of an episode's seed alone.
    fight_rng = random.Random(map_seed * 977 + 13)
    weapon = fight_rng.choice(sorted(F.WEAPONS)) if fight_rng.random() < F.WEAPON_CHANCE else None
    ammo = F.WEAPONS[weapon][6] if weapon else 0
    loot_mass, loot_frag, loot_dur = F.loot_body(loot_name)
    # EnemyDirector.Start: enemies stand still for the first 2-3 minutes (one round in five much
    # shorter), until a player is within 20 m. Scenario rounds begin after that.
    quiet = 0.0
    armed_until = -1.0; foe = None; act_t = 0.0; kills = []; events = []

    def event(kind, x, z, **more):
        """Something the page shows; training runs without snapshots skip it."""
        if snap_cb is not None:
            events.append({"t": round(t, 2), "kind": kind, "x": round(x, 2), "z": round(z, 2), **more})
            del events[:-40]

    def new_enemy(typ, x, z, d):
        # Per-episode deterministic RNG (was position-seeded => identical every episode).
        era = random.Random(rng.randrange(1 << 30))
        sm = SM_CLASSES[typ](era) if typ in SM_CLASSES else None
        return {"type": typ, "x": x, "z": z, "hp": float(F.BODY.get(typ, F.UNKNOWN)[1]), "alerted": False, "aiming": False,
                "aim_t": 0.0, "cd": 0.0, "closing": 0.0, "last_d": d,
                "heading": era.uniform(-math.pi, math.pi), "unseen_t": 5.0, "state_t": 0.0,
                "investigating": False, "los_lost": 0.0, "sm": sm, "state": sm.state if sm else ""}

    scenario = list(scenario)
    real_positions = None
    if scenario and scenario[0] == LEVEL_KEY:
        scenario = F.level_roster(rng)
    if scenario and scenario[0] == ACTUAL_ROSTER_KEY:
        quiet = 60.0 * rng.uniform(2.0, 3.0) * (rng.uniform(0.1, 0.25) if rng.random() < 0.2 else 1.0)
        roster = [(e.get("type"), float(e.get("x", 0.0)), float(e.get("z", 0.0)))
                  for e in (getattr(m, "real_enemies", []) or [])
                  if e.get("type") and e.get("type") != "unknown"]
        if roster:
            scenario = [r[0] for r in roster]
            real_positions = [(r[1], r[2]) for r in roster]
        else:
            scenario = ["trudge"]
    spawn_pts = list(getattr(m, "enemy_spawns", []) or [])
    if getattr(m, "real", False) and spawn_pts and real_positions is None:
        # Scenario test placement: 3-10 m from loot the robot will want, away from the truck.
        worth = sorted(floor_loot, key=lambda v: -v["value"] / (15.0 + m.extract_dist(v["x"], v["z"])))[:4]
        near_pts = []
        for _ in range(400):
            v = rng.choice(worth); a = rng.uniform(0, 2 * math.pi); r = rng.uniform(3.0, 10.0)
            x, z = round((v["x"] + math.cos(a) * r) / CELL) * CELL, round((v["z"] + math.sin(a) * r) / CELL) * CELL
            if m.walkable(x, z) and math.hypot(x - px, z - pz) > 8.0 and np.isfinite(m._ext_field[int(round(z / CELL)), int(round(x / CELL))]):
                near_pts.append((x, z))
            if len(near_pts) >= 24: break
        spawn_pts = near_pts or spawn_pts
    used_spawn = []
    for i, typ in enumerate(scenario):
        placed = False
        if real_positions is not None and i < len(real_positions):
            # actual_map_roster: real enemies_at_dump positions from THIS dump.
            rx, rz = real_positions[i]
            gx, gz = _nearest_walkable(m.walls, rx / CELL, rz / CELL, 20)
            x, z = gx * CELL, gz * CELL
            if m.walkable(x, z):
                enemies.append(new_enemy(typ, x, z, math.hypot(x - px, z - pz)))
                used_spawn.append((x, z))
                placed = True
        if placed:
            continue
        if getattr(m, "real", False) and spawn_pts:
            cands = [q for q in spawn_pts if all(math.hypot(q[0] - u[0], q[1] - u[1]) > 2.5 for u in used_spawn)]
            rng.shuffle(cands)
            for (x, z) in cands:
                if m.walkable(x, z) and math.hypot(x - px, z - pz) > 3.0:
                    enemies.append(new_enemy(typ, x, z, math.hypot(x - px, z - pz)))
                    used_spawn.append((x, z))
                    placed = True
                    break
        if placed:
            continue
        for _ in range(40):
            ang = rng.uniform(0, 2 * math.pi); r = rng.uniform(7, 16)
            x = px + math.cos(ang) * r; z = pz + math.sin(ang) * r
            if m.walkable(x, z) and math.hypot(x - ex_x, z - ex_z) > 5:
                enemies.append(new_enemy(typ, x, z, r))
                break
    if not enemies:
        return {"alive": False, "delivered": 0.0, "reward": -1.0, "t": 0.0,
                "hp": 0.0, "loot_value": quota, "haul": 0.0, "quota": quota, "items": 0, "kills": [],
                "start": [round(start_px, 2), round(start_pz, 2)]}
    def emit_noise(nx, nz, radius, show=True):
        """SemiFunc.EnemyInvestigate(position, range): only real game noise events."""
        if show: event("noise", nx, nz, r=radius)
        for e in list(enemies):
            sm = e.get("sm")
            if sm is not None and hasattr(sm, "hear_noise"):
                if math.hypot(e["x"] - nx, e["z"] - nz) < radius * getattr(sm, "HEAR_MULT", 1.0):
                    e["awake"] = True
                    sm.hear_noise(nx, nz)

    busy_opt = 0; busy_until = 0.0  # a slide, jump or tumble cannot be interrupted
    since_sprint = 99.0; move_dir = (0.0, 0.0); act_dir = (0.0, 0.0); tumble_hits = set()
    hide_spot = None; under = False  # under: crawling below furniture
    knock_until = 0.0; throw = (0.0, 0.0); throw_t = -9.0; impact = 0.0; impact_t = -9.0  # knocked over by an enemy
    can_move = getattr(policy, "mask_version", 0) >= 14
    can_fight = getattr(policy, "mask_version", 0) >= 16
    hold_opt = 0; hold_until = 0.0; cover_target = None; cover_until = 0.0
    cover_dwell_until = 0.0
    dt = 0.1; t = 0.0; delivered = 0.0; last_opt_log = []; trail = [(px, pz)]
    last_snap = -1.0
    path_cache = {}
    extraction_sm = RE.ExtractionPointSM()
    extraction_active = False
    stride = 0.0
    push = vel = (0.0, 0.0); ease = 1.0 - math.exp(-MOVE_FRICTION * 0.1)
    flee_to = None; flee_until = -1.0; flee_t = -9.0; flee_rng = random.Random(map_seed * 613 + 29)

    def hurt(dmg, grace=True, by=""):
        """PlayerHealth.Hurt; a negative amount heals."""
        nonlocal hp
        event("hurt" if dmg > 0 else "heal", px, pz, v=round(abs(dmg)), by=by)
        saved = grace and dmg <= 25 and 5 < hp <= 20
        hp = min(100.0, hp - dmg)
        if saved and hp <= 0: hp = float(rng.randrange(1, 5))

    def knock(sec, fx=0.0, fz=0.0, hit_dmg=0.0):
        """PlayerTumble forced by an enemy: loot stays in hand. Force / 2 kg = speed;
        the slide decays like the 119 recorded player tumbles."""
        nonlocal busy_opt, busy_until, knock_until, throw, throw_t, impact, px, pz
        if t > knock_until + 0.15: event("knocked", px, pz, v=round(sec, 1))  # once, not every step an enemy holds on
        busy_opt = 1; busy_until = knock_until = max(knock_until, t + sec)
        if not under and not m.walkable(px, pz):  # caught in the middle of a jump
            gx, gz = _nearest_walkable(m.walls, px / CELL, pz / CELL, 4)
            px, pz = gx * CELL, gz * CELL
        if fx or fz:
            left = min(1.0, max(0.0, 1.0 - (t - throw_t - 0.3) / 0.6))
            vx, vz = throw[0] * left + fx / 2, throw[1] * left + fz / 2
            k = min(1.0, THROW_MAX / math.hypot(vx, vz))
            throw = (vx * k, vz * k); throw_t = t; impact = hit_dmg

    def body(e):
        """repo_fight.BODY row; an enraged Elsa or Birthday Boy counts as Heavy."""
        b = F.BODY.get(e["type"], F.UNKNOWN)
        return (max(b[0], F.HEAVY), *b[1:]) if getattr(e["sm"], "heavy", False) else b

    def hit_enemy(e, dmg, stun=0.0, max_type=F.VERY_HEAVY, launch=0.0, how=""):
        """HurtCollider.EnemyHurt + EnemyHealth: damage, stun up to a weight class, and a
        stunned enemy that is flung (over 0.5 m/s) takes its impact damage when it lands."""
        nonlocal dropped
        b = body(e)
        if stun and b[0] <= max_type:
            e["stun_t"] = max(e.get("stun_t", 0.0), stun)
        if e.get("stun_t", 0.0) > 0 and launch > 0.5:
            dmg += b[2]
            d = max(0.05, math.hypot(e["x"] - px, e["z"] - pz)); step = min(10.0, launch) * 0.3 / 4  # APPROX slide
            ux, uz = (e["x"] - px) / d * step, (e["z"] - pz) / d * step
            for _ in range(4):
                if not m.walkable(e["x"] + ux, e["z"] + uz): break
                e["x"] += ux; e["z"] += uz
            e["path"] = None; e["path_key"] = None
        e["hp"] -= dmg
        event("hit", e["x"], e["z"], v=round(dmg), who=e["type"], how=how, stun=round(e.get("stun_t", 0.0), 1))
        if hasattr(e["sm"], "on_hurt"): e["sm"].on_hurt()
        if e["hp"] <= 0 and e in enemies:
            enemies.remove(e); kills.append(e["type"])
            event("kill", e["x"], e["z"], who=e["type"], how=how)
            worth = F.orb(e["type"], fight_rng)
            if worth and math.hypot(e["x"] - px, e["z"] - pz) <= 20.0:  # valuableSpawnTimer: a player was close
                gx, gz = _nearest_walkable(m.walls, e["x"] / CELL, e["z"] / CELL, 8)
                floor_loot.append({"name": F.orb_name(worth), "value": float(worth), "x": gx * CELL, "z": gz * CELL})
                if not carrying and any(dropped is v for v in floor_loot): dropped = None  # think again what to fetch

    def land():
        """PlayerTumble.ImpactHurtSet: a hard hit after a throw costs health once."""
        nonlocal impact, impact_t
        if impact and math.hypot(*throw) > TUMBLE_HIT_SPEED and t - impact_t >= 1.0:
            hurt(impact); impact_t = t
        impact = 0.0

    def drop_current_loot():
        nonlocal carrying, value, dropped
        if not carrying:
            return
        dropped = {"name": loot_name, "x": px, "z": pz, "value": value}
        carrying = False
        value = 0.0
        # PhysGrabObjectImpactDetector: light impact noise radius 3 m.
        emit_noise(px, pz, 3.0)

    def put_down(item, lost):
        """The item lies there with what is left of it, or is gone."""
        nonlocal dropped
        item["value"] *= 1.0 - lost
        dropped = item if item["value"] > 0 else None
        if dropped is None:
            floor_loot[:] = [v for v in floor_loot if v is not item]
            event("broken", item["x"], item["z"], what=item["name"])

    def damage_loot(frac):
        """`frac` is what a durable item would lose; orbs and other weak ones break completely."""
        nonlocal value, carrying, dropped
        if carrying:
            value *= 1.0 - F.break_loss(loot_dur, frac)
            if value <= 0: carrying = False; event("broken", px, pz, what=loot_name)
            return True
        if dropped is not None:
            put_down(dropped, F.break_loss(F.loot_body(dropped["name"])[2], frac))
            return True
        return False

    def loot_near(radius):
        if carrying and radius >= 1.0:
            return True
        return bool(dropped is not None and math.hypot(dropped["x"] - px, dropped["z"] - pz) <= radius)

    def loot_available():
        if carrying:
            return True
        return bool(dropped is not None and math.hypot(dropped["x"] - px, dropped["z"] - pz) <= 10.0)

    def loot_pos():
        if carrying:
            return (px, pz)
        if dropped is not None and math.hypot(dropped["x"] - px, dropped["z"] - pz) <= 10.0:
            return (dropped["x"], dropped["z"])
        return None

    def pickup_loot():
        nonlocal carrying, value, dropped, loot_name
        if carrying:
            v = value
            carrying = False; value = 0.0; dropped = None
            return v
        if dropped is not None and math.hypot(dropped["x"] - px, dropped["z"] - pz) <= 10.0:
            v = dropped["value"]; loot_name = dropped["name"]
            floor_loot[:] = [o for o in floor_loot if o is not dropped]; dropped = None
            return v
        return 0.0

    def throw_loot(v, hit):
        if not v or v <= 0:
            return
        ang = rng.uniform(0, 2 * math.pi)
        r = 0.8 if hit else rng.uniform(2.0, 4.0)
        gx, gz = _nearest_walkable(m.walls, (px + math.cos(ang) * r) / CELL, (pz + math.sin(ang) * r) / CELL, 8)
        wx, wz = gx * CELL, gz * CELL
        put_down({"name": loot_name, "x": wx, "z": wz, "value": v}, F.break_loss(F.loot_body(loot_name)[2], 0.25 if hit else 0.1))
        emit_noise(wx, wz, 5.0)  # valuable impact (BreakMedium radius 5 m)

    def explosion_at(ex, ez):
        # Explosions damage valuables (docs: cleanup crew / banger can destroy
        # or damage valuables) — APPROX 50% dropped within 4m, 30% carried.
        if carrying and math.hypot(px - ex, pz - ez) <= 4.0:
            damage_loot(0.3)
        elif dropped is not None and math.hypot(dropped["x"] - ex, dropped["z"] - ez) <= 4.0:
            damage_loot(0.5)
        emit_noise(ex, ez, 10.0)  # BreakHeavy / explosion impact noise

    def passed(x, z, here, ahead):
        """Time for the next corner. The wide 0.3 m matters: momentum circles a tighter mark forever."""
        d = math.hypot(here[0] - x, here[1] - z)
        return d < 0.12 or m.clear(x, z, *ahead, 0.0 if d < 0.3 else 0.2)

    def follow_path(key, x, z, tx, tz, speed, step_dt):
        ent = path_cache.get(key)
        if ent is None or abs(ent[0][0] - tx) > 0.6 or abs(ent[0][1] - tz) > 0.6 or ent[2] >= len(ent[1]):
            path = m.bfs_path(x, z, tx, tz)
            if not path:
                path = [(tx, tz)]
            ent = [(tx, tz), path, 0]
            path_cache[key] = ent
        target, path, idx = ent
        while idx < len(path) - 1 and passed(x, z, path[idx], path[idx + 1]):
            idx += 1
        if idx < len(path) and idx > 0 and not m.clear(x, z, *path[idx]):  # pushed off: the new path starts at this cell's middle
            path = m.bfs_path(x, z, tx, tz) or [(tx, tz)]
            idx = 0
        ent[1] = path; ent[2] = idx
        wp = path[idx] if idx < len(path) else (tx, tz)
        return m.steer(x, z, wp[0], wp[1], min(speed * step_dt, max(0.05, math.hypot(wp[0] - x, wp[1] - z))))

    def enemy_follow(e, x, z, tx, tz, speed, step_dt, now_t):
        key = (int(round(tx / CELL)), int(round(tz / CELL)))
        if not e.get("path") or now_t - e.get("path_t", -99) > 0.8 or e.get("path_key") != key:
            e["path"] = m.bfs_path(x, z, tx, tz, 6000) or [(tx, tz)]
            e["path_t"] = now_t; e["path_key"] = key; e["path_i"] = 0
        path = e["path"]; idx = e.get("path_i", 0)
        while idx < len(path) - 1 and passed(x, z, path[idx], path[idx + 1]):
            idx += 1
        if idx < len(path) and idx > 0 and not m.clear(x, z, *path[idx]):
            path = m.bfs_path(x, z, tx, tz, 6000) or [(tx, tz)]
            idx = 0
            e["path"] = path
        e["path_i"] = idx
        wp = path[idx] if idx < len(path) else (tx, tz)
        return m.steer(x, z, wp[0], wp[1], min(speed * step_dt, max(0.05, math.hypot(wp[0] - x, wp[1] - z))))

    def turn(e, dx, dz):
        # APPROX smoothing: rotation springs / NavMeshAgent angular speed are prefab data.
        if dx or dz:
            e["heading"] = _wrap(e["heading"] + 0.3 * _wrap(math.atan2(dx, dz) - e["heading"]))

    def sm_move(e, tx, tz, sp, step_dt, now_t):
        nx, nz = e["x"], e["z"]
        if not m.walkable(nx, nz):  # crawled under furniture: straight back out
            gx, gz = _nearest_walkable(m.walls, nx / CELL, nz / CELL, 8)
            nx, nz = _toward(nx, nz, gx * CELL, gz * CELL, sp * step_dt)
        else:
            k = max(1, math.ceil(sp * step_dt / 0.4))  # small steps, or fast enemies jump past corners
            for _ in range(k): nx, nz = enemy_follow(e, nx, nz, tx, tz, sp, step_dt / k, now_t)
        turn(e, nx - e["x"], nz - e["z"])
        e["x"], e["z"] = nx, nz

    def sm_away(e, tx, tz, sp, step_dt, now_t):
        turn(e, tx - e["x"], tz - e["z"])  # APPROX: backs away while facing the player
        e["x"], e["z"] = m.away_step(e["x"], e["z"], tx, tz, sp * step_dt)

    def crawl_to(e, tx, tz, sp, step_dt):
        if m.los(e["x"], e["z"], tx, tz, low=True):
            turn(e, tx - e["x"], tz - e["z"])
            e["x"], e["z"] = _toward(e["x"], e["z"], tx, tz, sp * step_dt)

    def glide(e, vx, vz, step_dt):
        turn(e, vx, vz)
        e["x"], e["z"] = m.steer(e["x"], e["z"], e["x"] + vx, e["z"] + vz, math.hypot(vx, vz) * step_dt)

    def ring(cx, cz, r0, r1):
        """SemiFunc.LevelPointGet: a random free point r0-r1 m away, or None."""
        for _ in range(24):
            a = rng.uniform(0, 6.283); r = rng.uniform(r0, r1)
            gx, gz = cx + math.cos(a) * r, cz + math.sin(a) * r
            if m.walkable(gx, gz): return (gx, gz)
        return None

    def leave_goal(e):
        """LevelPointGetPlayerDistance 30-50 m from the player, else the furthest one found."""
        far = [g for g in (ring(e["x"], e["z"], 5, 25) for _ in range(6)) if g]
        return ring(px, pz, 30, 50) or max(far, key=lambda g: math.hypot(g[0] - px, g[1] - pz), default=None)

    def drag(tx, tz, sp, step_dt):
        nonlocal px, pz
        px, pz = m.steer(px, pz, tx, tz, min(sp * step_dt, math.hypot(tx - px, tz - pz)))

    def hold(x, z):
        nonlocal px, pz, knock_until, busy_until, busy_opt
        px, pz = x, z
        busy_opt = 1; busy_until = knock_until = max(knock_until, t + 0.3)

    def camera(x, z, d, los):
        """(on_screen, culled) per EnemyOnScreen: culled ignores LOS."""
        ang = abs(_wrap(math.atan2(x - px, z - pz) - heading))
        culled = d > ON_SCREEN_MAX or ang > CAMERA_HALF_FOV
        return bool(los) and not culled, culled

    # accumulators for option durations / metrics
    opt_time = collections.Counter()
    while t < max_t:
        tick_px, tick_pz = px, pz
        if dropped is not None and dropped["value"] < 1.0:  # smashed
            floor_loot[:] = [v for v in floor_loot if v is not dropped]; dropped = None
        if carrying and value < 1.0: carrying = False
        if not carrying and dropped is None and not extraction_active and not floor_loot:
            break  # nothing left to bring and the quota is not met: the round is lost
        if not carrying and dropped is None and not extraction_active:
            # Next item: most dollars per metre of the trip there and back.
            dropped = max(floor_loot, key=lambda v: v["value"] / (
                5.0 + math.hypot(v["x"] - px, v["z"] - pz) + m.extract_dist(v["x"], v["z"])))
        state = [px, pz, heading, hp, carrying, value, crouch, sprint, speed, stamina]
        threats = rank_threats(enemies, px, pz, m.los)
        nearest, dist = threats[0] if threats else (None, 99.0)  # most dangerous, not closest
        threat_count = sum(1 for _e, d in threats if d <= 12.0)
        cover_spot = m.nearest_cover(px, pz, nearest["x"], nearest["z"], 7.0) if nearest else None
        los_now = m.los(nearest["x"], nearest["z"], px, pz) if nearest else True
        env = {"threat_count": threat_count, "wall_min": m.wall_min(px, pz),
               "ext_dist": math.hypot(ex_x - px, ex_z - pz), "cover_available": cover_spot is not None,
               "los": bool(los_now), "second": threats[1][0] if len(threats) > 1 else None,
               "on_screen": camera(nearest["x"], nearest["z"], dist, los_now)[0] if nearest else False,
               "loot_dist": math.hypot(dropped["x"] - px, dropped["z"] - pz) if dropped else None,
               "extraction_active": extraction_active, "extraction_t": extraction_sm.timer, "t": t}
        opt = 0
        if nearest is None:
            cover_target = None; cover_until = 0.0; cover_dwell_until = 0.0
        if t < busy_until:
            opt = busy_opt
        elif nearest is not None and cover_target is not None and t < cover_until:
            opt = 2
            cover_spot = cover_target
        elif nearest is not None and t < cover_dwell_until:
            opt = 1
        elif nearest is not None and t >= hold_until:
            if hasattr(policy, "choose"):
                if can_move:
                    can = {SNEAK}
                    if stamina > 0.05: can.add(SPRINT)
                    if since_sprint <= 0.5 and stamina >= SLIDE_ENERGY and not crouch: can.add(SLIDE)
                    hop_to = m.hop_target(px, pz, nearest["x"], nearest["z"],
                                          JUMP_TIME * (SPRINT_SPEED if stamina > 0.05 else WALK_SPEED))
                    if hop_to and not under: can.add(JUMP)
                    if since_sprint <= 0.5 and los_now and dist <= 4.0 and nearest["type"] in TUMBLE_TYPES: can.add(TUMBLE)
                    if hide_spot is None or not under: hide_spot = m.nearest_crawl(px, pz)
                    if hide_spot: can.add(HIDE)
                    if can_fight and los_now and not under and m.walkable(px, pz):
                        b = body(nearest); stunned = nearest.get("stun_t", 0.0) > 0.2; up_high = nearest["type"] == "peeper"
                        if F.THROWING and carrying and dist <= F.THROW_REACH and b[3]: can.add(THROW_LOOT)
                        if stunned and dist <= F.GRAB_RANGE and not up_high: can.add(SLAM)
                        if ammo > 0:
                            w = F.WEAPONS[weapon]; gun = w[4] > 10
                            # A melee hit that can neither stun nor finish the enemy off only angers it.
                            if (dist <= (min(w[4], PERCEIVE_RADIUS) if gun else w[4] + 1.5) and (gun or not up_high)
                                    and (gun or b[0] <= w[2] or stunned or nearest["hp"] <= w[0])): can.add(WEAPON)
                    env["can"] = can
                env["potential"] = potential(m, px, pz, hp, value, dropped, haul, quota)
                f = features(state, nearest, env)
                opt, why = policy.choose(f, nearest, state, env, dist)
                last_opt_log.append((nearest["type"], opt, opt, why))
            elif isinstance(policy, NeuralPolicy):
                f = features(state, nearest, env)
                p = policy.probs(f)
                raw = int(np.argmax(p))
                if use_veto:
                    opt, why = veto(raw, nearest, state, env, dist)
                else:
                    opt, why = raw, "pure_net"
                last_opt_log.append((nearest["type"], raw, opt, why))
            else:
                opt = policy.act(state, nearest, env)
                if nearest["type"] == "gnome" and opt != 4: opt = 0
                elif nearest["type"] in CLASS_LOOKUNDER and opt != 3: opt = 3
            hold_opt = opt; hold_until = t + 0.35
            if opt in FIGHT:
                busy_opt = opt; busy_from = t; foe = nearest
                if opt == THROW_LOOT:
                    act_t = busy_until = t + F.THROW_TIME
                else:  # needs an empty hand: put the loot down first
                    drop_current_loot()
                    if opt == SLAM:
                        act_t = busy_until = t + F.SLAM_TIME
                    else:
                        act_t = t + F.SWING_TIME + (0.0 if t < armed_until else F.EQUIP_TIME)
                        busy_until = act_t + F.WEAPONS[weapon][5]; armed_until = busy_until + 2.0
            if opt in (SLIDE, JUMP, TUMBLE):
                busy_opt = opt; busy_until = t + {SLIDE: SLIDE_TIME, JUMP: JUMP_TIME, TUMBLE: TUMBLE_TIME}[opt]
                busy_from = t; act_dir = move_dir; tumble_hits = set()
                if opt == SLIDE:
                    stamina = max(0.0, stamina - SLIDE_ENERGY)
                elif opt == JUMP:
                    act_dir = ((hop_to[0] - px) / JUMP_TIME, (hop_to[1] - pz) / JUMP_TIME)
                else:  # dive at the threat
                    act_dir = ((nearest["x"] - px) / max(dist, 1e-6), (nearest["z"] - pz) / max(dist, 1e-6))
        elif nearest is not None:
            opt = hold_opt
        opt_time[OPTIONS[opt]] += dt
        # --- execute option ---
        crouch = False; sprint = False; moving_target = None
        blocked = not m.walkable(px, pz)  # inside furniture: crawl out before anything else
        if opt == 2 and nearest is not None:
            # Commit to the cover target until reached/invalid instead of
            # re-deciding every 0.35s and chattering between cover and CONTINUE.
            if cover_spot is not None:
                cover_target = cover_spot
                cover_until = t + 4.0
            else:
                cover_target = None; cover_until = 0.0
        elif opt != 1 or t >= cover_dwell_until:
            # clear cover commitment on non-cover decisions (unless dwelling)
            if not (opt == 1 and t < cover_dwell_until):
                cover_target = None; cover_until = 0.0
        if nearest is not None and opt == 4 and nearest["type"] == "gnome" and not carrying and dist <= 2.35:
            enemies.remove(nearest)  # thrown away
            hold_until = t + 0.4
            opt = 0
        elif nearest is not None and opt == 1:
            crouch = True
            # stay put
        elif nearest is not None and opt == 2:
            if cover_spot is None or not env["cover_available"]:
                cover_target = None; cover_until = 0.0
                if nearest["type"] in ("headman", "huntsman") and not ENEMIES[nearest["type"]]["lookunder"]:
                    crouch = True
                else:
                    opt = 3
            else:
                moving_target = cover_spot
        if opt == 3:
            if carrying and nearest is not None and ENEMIES[nearest["type"]]["drop"]:
                drop_current_loot()
            sprint = stamina > 0.05
        # damage / movement for threats handled below; if moving target:
        knocked = t < knock_until
        if knocked:
            crouch = True; sprint = False
            v = min(1.0, max(0.0, 1.0 - (t - throw_t - 0.3) / 0.6))
            for _ in range(3) if v > 0 else ():
                nx, nz = px + throw[0] * v * dt / 3, pz + throw[1] * v * dt / 3
                if not m.walkable(nx, nz):
                    land(); throw = (0.0, 0.0)
                    break
                px, pz = nx, nz
            if impact and t - throw_t >= 0.3: land()
        elif blocked and hide_spot and opt not in (1, HIDE, JUMP):
            crouch = True; sprint = False
            px, pz = _toward(px, pz, *hide_spot[1], CROUCH_SPEED * dt)
        elif opt == HIDE:
            (sx, sz), (gx, gz) = hide_spot
            at_entry = under or blocked or math.hypot(gx - px, gz - pz) < 0.3
            if at_entry:
                crouch = True
                px, pz = _toward(px, pz, sx, sz, CROUCH_SPEED * dt)
            else:
                px, pz = follow_path("hide", px, pz, gx, gz, WALK_SPEED, dt)
                heading = math.atan2(gx - px, gz - pz)
        elif opt == SLIDE:
            # Keeps the sprint direction, 5 -> 2.5 m/s plus crouch speed; telemetry median 4.66 m/s.
            crouch = True
            v = SPRINT_SPEED * (1.0 - 0.5 * (t - busy_from) / SLIDE_TIME) + CROUCH_SPEED
            px, pz = m.steer(px, pz, px + act_dir[0], pz + act_dir[1], v * dt)
        elif opt == JUMP:
            step = min(dt, max(0.0, busy_until - t))
            px += act_dir[0] * step; pz += act_dir[1] * step
            if t + dt >= busy_until:
                gx, gz = _nearest_walkable(m.walls, px / CELL, pz / CELL, 4)
                px, pz = gx * CELL, gz * CELL
                emit_noise(px, pz, JUMP_NOISE)
        elif opt == TUMBLE:
            # Telemetry (119 tumbles): full speed for 0.3 s, stopped after 0.9 s.
            crouch = True
            v = SPRINT_SPEED * min(1.0, max(0.0, 1.0 - (t - busy_from - 0.3) / 0.6))
            px, pz = m.steer(px, pz, px + act_dir[0], pz + act_dir[1], v * dt) if v > 0 else (px, pz)
            for e in list(enemies) if v > TUMBLE_HIT_SPEED else ():
                if id(e) in tumble_hits or math.hypot(e["x"] - px, e["z"] - pz) > TUMBLE_REACH:
                    continue
                tumble_hits.add(id(e))
                hurt(TUMBLE_SELF_DAMAGE)
                if e["type"] in TUMBLE_TYPES:
                    hit_enemy(e, TUMBLE_HIT_DAMAGE, TUMBLE_STUN, F.MEDIUM, how="tumble")
        elif opt in FIGHT:
            if foe not in enemies:
                busy_until = t; foe = None
            else:
                fx, fz = foe["x"] - px, foe["z"] - pz; fd = max(0.05, math.hypot(fx, fz))
                heading = math.atan2(fx, fz)
                now = act_t is not None and t + dt >= act_t
                if opt == SLAM:
                    if foe.get("stun_t", 0.0) <= 0:  # woke up: too strong to hold alone
                        busy_until = t
                    else:
                        # The beam pulls it in front of the player, then into the floor or a wall.
                        step = min(5.0 * dt, max(0.0, fd - F.HOLD_DIST))
                        nx, nz = foe["x"] - fx / fd * step, foe["z"] - fz / fd * step
                        if m.walkable(nx, nz): foe["x"], foe["z"] = nx, nz
                        if now: hit_enemy(foe, body(foe)[2], how="slam")
                elif opt == THROW_LOOT:
                    if now and carrying:
                        v = value; carrying = False; value = 0.0
                        b = body(foe)
                        # APPROX aim: sure up to 1 m, 55% at 4 m.
                        landed = m.los(px, pz, foe["x"], foe["z"]) and fight_rng.random() < 1.0 - 0.15 * max(0.0, fd - 1.0)
                        lost = F.break_loss(loot_dur)  # floor or enemy, either is a hard knock
                        if landed: lost = max(lost, F.throw_loss(loot_mass) + fight_rng.uniform(-0.05, 0.05))
                        gx, gz = _nearest_walkable(m.walls, foe["x"] / CELL, foe["z"] / CELL, 8)
                        put_down({"name": loot_name, "x": gx * CELL, "z": gz * CELL, "value": v}, lost)
                        emit_noise(foe["x"], foe["z"], 10.0 if landed else 5.0)
                        event("throw", foe["x"], foe["z"], fx=round(px, 2), fz=round(pz, 2), hit=bool(landed))
                        if landed:
                            hit_enemy(foe, F.throw_damage(loot_mass, loot_frag, b[3]),
                                      F.THROW_STUN if b[4] and F.throw_stuns(loot_mass, b[0]) else 0.0, how="loot")
                else:
                    dmg, stun, max_type, launch, reach, _cd, _uses, noise, pellets = F.WEAPONS[weapon]
                    if reach < 10 and fd > 1.2:  # step into melee reach
                        px, pz = m.steer(px, pz, foe["x"], foe["z"], min(WALK_SPEED * dt, fd - 1.2))
                    if now:
                        act_t = None
                        landed = fd <= reach and m.los(px, pz, foe["x"], foe["z"])
                        if noise or landed: ammo -= 1  # a missed swing costs no durability, a shot does
                        if noise: emit_noise(px, pz, noise)
                        event("shot" if noise else "swing", foe["x"], foe["z"], fx=round(px, 2), fz=round(pz, 2), hit=bool(landed), how=weapon)
                        if landed:
                            # Shotgun: six 50s inside a 40 degree cone, APPROX share that hits a 0.8 m wide body.
                            n = max(1, round(pellets * min(1.0, math.atan(0.4 / fd) / math.radians(20))))
                            hit_enemy(foe, dmg * n, stun, max_type, launch, how=weapon)
        elif moving_target:
            speed = COVER_CARRY_SPEED if carrying else COVER_SPEED
            nx, nz = follow_path("cover", px, pz, moving_target[0], moving_target[1], speed, dt)
            px, pz = nx, nz
            heading = math.atan2(moving_target[0] - px, moving_target[1] - pz)
            if math.hypot(px - moving_target[0], pz - moving_target[1]) < 0.4:
                crouch = True; moving_target = None
                cover_target = None; cover_until = 0.0
                cover_dwell_until = t + 0.8
        elif opt == 3 and nearest is not None:
            speed = SPRINT_SPEED if sprint else WALK_SPEED  # with loot too (telemetry median 4.9 m/s)
            if t >= flee_until or t - flee_t > 1.0 or (flee_to and math.hypot(px - flee_to[0], pz - flee_to[1]) < 0.8):
                way = m.flee_path(flee_rng, px, pz, [(e["x"], e["z"]) for e, d in threats if d < 20.0] or [(nearest["x"], nearest["z"])])
                flee_until = t + (4.5 if way else 0.8)  # BotController: hold a goal 4.5 s, try again after 0.8 s
                flee_to = way[-1] if way else None
                path_cache["flee"] = [flee_to, way, 0]
            flee_t = t
            if flee_to:
                nx, nz = follow_path("flee", px, pz, *flee_to, speed, dt)
                heading = math.atan2(nx - px, nz - pz) if (nx, nz) != (px, pz) else heading
                px, pz = nx, nz
            else:  # cornered: whatever step gains the most distance
                px, pz = m.away_step(px, pz, nearest["x"], nearest["z"], speed * dt)
                heading = math.atan2(px - nearest["x"], pz - nearest["z"])
        elif opt in (0, 4, SNEAK, SPRINT):
            crouch = opt == SNEAK
            sprint = opt == SPRINT and stamina > 0
            pace = CROUCH_SPEED if crouch else SPRINT_SPEED if sprint else WALK_SPEED
            if (not carrying) and dropped is not None and not extraction_active:
                # Recover loot dropped to escape: walk back and re-grab it.
                dd = math.hypot(dropped["x"] - px, dropped["z"] - pz)
                if dd <= 1.0:
                    carrying = True; value = dropped["value"]; loot_name = dropped["name"]
                    loot_mass, loot_frag, loot_dur = F.loot_body(loot_name)
                    event("pickup", px, pz, v=round(value), what=loot_name)
                    floor_loot[:] = [v for v in floor_loot if v is not dropped]; dropped = None
                else:
                    px, pz = follow_path("loot_recover", px, pz, dropped["x"], dropped["z"], pace, dt)
                    heading = math.atan2(dropped["x"] - px, dropped["z"] - pz)
            # keep objective: walk to extraction (also when no enemy is currently nearby)
            elif math.hypot(ex_x - px, ex_z - pz) > 1.2:
                speed = CARRY_SPEED if carrying and pace == WALK_SPEED else pace  # telemetry: loot does not slow sprint or crouch
                target_c = path_cache.get("extract")
                if target_c is not None and (abs(target_c[0][0] - ex_x) > 0.6 or abs(target_c[0][1] - ex_z) > 0.6):
                    path_cache.pop("extract", None)
                px, pz = follow_path("extract", px, pz, ex_x, ex_z, speed, dt)
                heading = math.atan2(ex_x - px, ex_z - pz)
        # ExtractionPoint (ported state machine): drop item on platform, activate
        # 3 s Warning -> 5 s Extracting; must leave before hurt colliders (solo).
        if not extraction_active and carrying and math.hypot(ex_x - px, ex_z - pz) <= 1.3:
            haul += value; items += 1
            event("deliver", px, pz, v=round(value), what=loot_name)
            carrying = False; value = 0.0; dropped = None
            if haul >= quota:  # ExtractionPoint.StateActive: goes on by itself once the goal is met
                extraction_active = True
                extraction_sm.activate()
                # ExtractionPoint.StateWarning: SemiFunc.EnemyInvestigate(transform.position, 20f)
                emit_noise(ex_x, ex_z, 20.0)
        if extraction_active:
            d_ep = math.hypot(ex_x - px, ex_z - pz)
            if d_ep < 4.8 and not blocked and t >= busy_until:
                sprint = stamina > 0.05; crouch = False
                speed = SPRINT_SPEED if sprint else WALK_SPEED
                dx_ep = px - ex_x; dz_ep = pz - ex_z
                dl = math.hypot(dx_ep, dz_ep) or 1.0
                tx = ex_x + dx_ep / dl * 6.0; tz = ex_z + dz_ep / dl * 6.0
                px, pz = follow_path("extract_clear", px, pz, tx, tz, speed, dt)
            in_zone = math.hypot(px - ex_x, pz - ex_z) <= 1.7
            hp -= extraction_sm.update(dt, in_zone)
            if extraction_sm.completed:
                delivered = haul
                break
        # PlayerController.cs:944-954: speed eases toward the input in two steps instead of jumping to it.
        if knocked or opt in (HIDE, SLIDE, JUMP, TUMBLE) or under or blocked:
            push = vel = ((px - tick_px) / dt, (pz - tick_pz) / dt)
        else:
            push = tuple(a + (w - a) * ease for a, w in zip(push, ((px - tick_px) / dt, (pz - tick_pz) / dt)))
            vel = tuple(a + (w - a) * ease for a, w in zip(vel, push))
            v = math.hypot(*vel)
            px, pz = m.steer(tick_px, tick_pz, tick_px + vel[0], tick_pz + vel[1], v * dt) if v > 0.1 else (tick_px, tick_pz)
        # Actual movement speed this tick (fixes stale speed after CROUCH_FREEZE,
        # loot recovery, or blocked movement; used by features and enemy SM ctx).
        speed = math.hypot(px - tick_px, pz - tick_pz) / max(dt, 1e-6)
        if speed > 0.3: move_dir = ((px - tick_px) / (speed * dt), (pz - tick_pz) / (speed * dt))
        sprint = sprint and speed > 0.3
        if sprint:
            since_sprint = 0.0; stamina = max(0.0, stamina - SPRINT_DRAIN * dt)
        else:
            since_sprint += dt
            if since_sprint > ENERGY_DELAY: stamina += ENERGY_RECHARGE * dt
            if crouch and not knocked and opt not in (SLIDE, TUMBLE):
                stamina += (CROUCH_REST_MOVING if speed > 0.3 else CROUCH_REST_STILL) * dt
            stamina = min(1.0, stamina)
        cx, cz = int(round(px / CELL)), int(round(pz / CELL))
        under = bool(crouch and opt not in (SLIDE, TUMBLE) and m.crawl is not None and m.crawl[cz, cx])
        # Footsteps (CameraBob.cs:129-144 -> PlayerAvatar.Footstep): heard at 5 m
        # sprinting, 1 m walking, silent crouched. Prefab bobUpLerpSpeed = 2 steps/s,
        # x1.5 when sprinting.
        if speed > 0.3 and not crouch and opt != JUMP:
            running = sprint or speed > 3.0
            stride += dt * (3.0 if running else 2.0)
            if stride >= 1.0:
                stride = 0.0
                emit_noise(px, pz, 5.0 if running else 1.0, show=False)  # every step: too many rings to draw
        # --- enemy update ---
        if quiet > 0:
            quiet -= dt
            if any(math.hypot(e["x"] - px, e["z"] - pz) <= SPAWN_IDLE_WAKE for e in enemies): quiet = 0.0
        for e in list(enemies):
            if quiet > 0 and not e.get("awake"): continue
            spec = ENEMIES[e["type"]]
            dx, dz = px - e["x"], pz - e["z"]
            d = max(0.05, math.hypot(dx, dz))
            e["closing"] = max(-1.0, min(1.0, (e["last_d"] - d) / dt / 4.0)); e["last_d"] = d
            if e.get("stun_t", 0.0) > 0:
                # EnemyStateStunned: does nothing, then goes back to roaming.
                e["stun_t"] -= dt; e["alerted"] = e["aiming"] = e["investigating"] = False; e["state"] = "Stun"
                if e["stun_t"] <= 0 and e["sm"] is not None:
                    if hasattr(e["sm"], "after_stun"): e["sm"].after_stun()
                    else: e["sm"].enter("Stand" if e["type"] == "shadow" else "Idle")
                    if getattr(e["sm"], "vision", None): e["sm"].vision.reset()
                continue
            los = m.los(e["x"], e["z"], px, pz, low=under)
            e["unseen_t"] = 0.0 if los else e["unseen_t"] + dt
            sm = e.get("sm")
            if sm is not None:
                on_screen, culled = camera(e["x"], e["z"], d, los)
                old_pos = (e["x"], e["z"])
                def _rand_goal(_e=e):
                    r0, r1 = ROAM_RANGE.get(_e["type"], (10, 25))
                    return ring(_e["x"], _e["z"], r0, r1) or ring(_e["x"], _e["z"], 0, r1)
                def _rand_goal_near_player():
                    for _ in range(12):
                        a = rng.uniform(0, 6.283); r = rng.uniform(1.2, 3.5)
                        gx, gz = px + math.cos(a) * r, pz + math.sin(a) * r
                        if m.walkable(gx, gz): return (gx, gz)
                    return (px, pz)
                def _rand_far_goal(_e=e):
                    return leave_goal(_e) or _rand_goal_near_player()
                def _drop_item():
                    drop_current_loot()
                def _teleport(tx, tz, _e=e):
                    _e["x"] = float(tx); _e["z"] = float(tz)
                    _e["path"] = None; _e["path_key"] = None
                ctx = {"px": px, "pz": pz, "pos": (e["x"], e["z"]), "player_crouch": 2 if under else int(crouch), "player_crawl": under,
                       "player_visible": bool(los), "dist": d, "on_screen": on_screen, "culled": culled,
                       "facing": math.cos(e["heading"] - math.atan2(dx, dz)),
                       "carrying": bool(carrying), "player_speed": speed, "player_sprinting": bool(sprint),
                       "extraction_active": extraction_active,
                       "move_to": (lambda tx, tz, sp, step_dt, _e=e, _t=t: sm_move(_e, tx, tz, sp, step_dt, _t)),
                       "move_away": (lambda sp, step_dt, _e=e, _t=t: sm_away(_e, px, pz, sp, step_dt, _t)),
                       "random_goal": _rand_goal,
                       "random_goal_near_player": _rand_goal_near_player,
                       "far_goal": _rand_far_goal,
                       "line_clear": (lambda x1, z1, x2, z2: bool(m.los(x1, z1, x2, z2))),
                       "drop_item": _drop_item,
                       "dist_to": (lambda p, _e=e: math.hypot(_e["x"] - p[0], _e["z"] - p[1])),
                       "loot_available": loot_available, "loot_pos": loot_pos,
                       "pickup_loot": pickup_loot, "throw_loot": throw_loot,
                       "damage_loot": damage_loot, "loot_near": loot_near,
                       "teleport": _teleport, "explosion": explosion_at, "knock": knock}
                if hasattr(sm, "after_stun"):  # v15 enemies
                    ctx.update(hp=hp, drag=drag, hold=hold,
                               goal=lambda r0, r1, _e=e: ring(_e["x"], _e["z"], r0, r1),
                               goal_near_player=lambda r0, r1: ring(px, pz, r0, r1),
                               leave_goal=lambda _e=e: leave_goal(_e),
                               here=lambda _e=e: (_e["x"], _e["z"]),
                               peers=lambda _e=e: [o["sm"] for o in enemies if o["type"] == _e["type"]],
                               crawl_to=lambda tx, tz, sp, step_dt, _e=e: crawl_to(_e, tx, tz, sp, step_dt),
                               glide=lambda vx, vz, step_dt, _e=e: glide(_e, vx, vz, step_dt))
                dmg_sm = sm.update(dt, ctx)
                if dmg_sm:
                    hurt(dmg_sm, grace=e["type"] != "tick", by=e["type"])  # Tick's bites are logged without it
                    e["cd"] = 1.0
                e["alerted"] = bool(getattr(sm, "alerted", False))
                e["aiming"] = bool(getattr(sm, "aiming", False))
                e["state_t"] = e["state_t"] + dt if sm.state == e["state"] else 0.0
                e["state"] = sm.state
                if getattr(sm, "yaw", None) is not None: e["heading"] = sm.yaw
                elif e["alerted"] and los and (e["x"], e["z"]) == old_pos:
                    turn(e, px - e["x"], pz - e["z"])
                e["investigating"] = bool(getattr(sm, "investigating", False))
                if getattr(sm, "done", False):
                    try: enemies.remove(e)
                    except ValueError: pass
                continue
            hidden = crouch and (not los or (spec["kind"] in ("headman", "huntsman") and opt in (1, 2)))
            # detection
            notice = spec["notice"] * (0.55 if crouch else 1.0)
            if (d <= notice and los or d <= 2.0) and not hidden:
                e["alerted"] = True
            elif e["alerted"] and not los and d > 4:
                e["los_lost"] += dt
                if e["los_lost"] > 4.0:
                    e["alerted"] = False; e["los_lost"] = 0.0; e["aiming"] = False
            else:
                e["los_lost"] = 0.0
            e["cd"] = max(0.0, e["cd"] - dt)
            if not e["alerted"]:
                # drift toward player slowly until notice range
                if d > notice * 0.7:
                    e["x"], e["z"] = enemy_follow(e, e["x"], e["z"], px, pz, spec["speed"] * 0.35, dt, t)
                continue
            # Move: fast enemies path straight, lose speed without LOS (except Headman tracks)
            move_speed = spec["speed"] * (1.0 if (los or spec["kind"] in ("snatcher", "headman")) else 0.6)
            if d > spec["rng"] * 0.85:
                e["x"], e["z"] = enemy_follow(e, e["x"], e["z"], px, pz, move_speed, dt, t)
            # Attacks
            if spec["ranged"]:
                if los and not hidden and d <= spec["rng"]:
                    if e["cd"] <= 0:
                        e["aiming"] = True; e["aim_t"] += dt
                        if e["aim_t"] >= spec["aim"]:
                            hp -= spec["dmg"]; e["aim_t"] = 0.0; e["aiming"] = False; e["cd"] = spec["cd"]
                else:
                    e["aiming"] = False; e["aim_t"] = 0.0
            else:
                if d <= spec["rng"] and e["cd"] <= 0:
                    # LookUnder enemies hit crouched/hidden; Headman/Huntsman miss a
                    # stationary crouch (human data) unless touching; snatcher corners.
                    if spec["lookunder"] and (crouch or hidden):
                        hp -= spec["dmg"]; e["cd"] = spec["cd"]
                    elif spec["kind"] == "headman" and crouch and not los and d > 1.5:
                        pass
                    elif spec["kind"] == "snatcher":
                        # fast corner trap: if player is in a dead end/not hidden, hits hard;
                        # hiding behind cover breaks the line and keeps it from connecting.
                        if hidden or (crouch and not los):
                            e["alerted"] = False; e["los_lost"] = 0.0; e["cd"] = 1.0
                        else:
                            hp -= spec["dmg"]; e["cd"] = spec["cd"]
                    elif spec["kind"] == "gnome":
                        hp -= spec["dmg"]; e["cd"] = spec["cd"]
                    else:
                        if not (crouch and hidden):
                            hp -= spec["dmg"]; e["cd"] = spec["cd"]
        if snap_cb is not None:
            trail.append((round(px, 2), round(pz, 2)))
            if len(trail) > 400: trail = trail[10:]
            snap_cb({
                "t": round(t, 2), "map_seed": map_seed, "scenario": scenario,
                "player": {"x": round(px, 2), "z": round(pz, 2), "hp": round(max(0.0, hp), 1),
                           "carrying": bool(carrying), "crouching": bool(crouch), "sprinting": bool(sprint), "crawling": under,
                           "stamina": round(stamina, 2), "option": "KNOCKED" if knocked else OPTIONS[opt], "speed": round(speed, 2)},
                "loot": {"name": loot_name, "mass": loot_mass, "carried_value": round(value, 1),
                         "dropped": ({"name": dropped["name"], "x": round(dropped["x"], 2), "z": round(dropped["z"], 2),
                                      "value": round(dropped["value"], 1)} if dropped else None)},
                "haul": round(haul), "quota": round(quota), "items": items,
                "floor_loot": [[round(v["x"], 1), round(v["z"], 1), round(v["value"])] for v in floor_loot],
                "weapon": {"name": weapon, "uses": ammo, "max": F.WEAPONS[weapon][6], "in_hand": t < armed_until} if weapon else None,
                "kills": list(kills), "events": [x for x in events if t - x["t"] <= 4.0],
                "enemies": [{"id": id(e) % 10**9, "type": e["type"], "hp": round(e["hp"]), "max_hp": F.BODY.get(e["type"], F.UNKNOWN)[1],
                             "stun": round(max(0.0, e.get("stun_t", 0.0)), 1), "x": round(e["x"], 2), "z": round(e["z"], 2),
                             "heading": round(float(e.get("heading", 0.0)), 3),
                             "alerted": bool(e["alerted"]), "aiming": bool(e["aiming"]),
                             "state": e.get("state", ""),
                             "dist": round(math.hypot(e["x"] - px, e["z"] - pz), 1)} for e in enemies],
                "extraction_state": extraction_sm.state, "extraction_t": round(extraction_sm.timer, 1),
                "extraction": [ex_x, ex_z], "trail": list(trail), "map_seed": map_seed,
                "cell": CELL, "size": m.n,
                "map_source": getattr(m, "real_source", ""),
                "map_label": (getattr(m, "real_level", "?") + " / " + getattr(m, "real_session", "?")) if getattr(m, "real", False) else "synthetic grid",
            })
        if hp <= 0:
            break
        if not enemies:
            # all gnomes thrown: continue to extraction
            pass
        t += dt
    alive = hp > 0
    hp_loss = max(0.0, (100.0 - max(0.0, hp)) / 100.0)
    # Shaped outcome reward (single scale used by RL training and eval):
    #   quota met, extracted, alive: +2.0
    #   out of time                : -0.5 + the share of the quota brought back
    #   died                       : -1.5 + half that share
    # minus hp damage and a small time cost.
    share = min(1.0, haul / quota)
    reward = -1.5 + 0.5 * share if not alive else 2.0 if delivered > 0 else -0.5 + share
    reward -= hp_loss * 0.5 + 0.001 * t
    return {"alive": alive, "delivered": delivered, "reward": reward, "t": t,
            "hp": max(0.0, hp), "carrying": carrying, "extraction_active": bool(extraction_active),
            "extraction_state": extraction_sm.state, "opt_time": dict(opt_time),
            "loot_value": quota, "haul": haul, "quota": quota, "items": items, "weapon": weapon, "kills": kills,
            "start": [round(start_px, 2), round(start_pz, 2)]}


SCENARIOS = {
    "trudge": ["trudge"],
    "robe": ["robe"],
    "headman": ["headman"],
    "huntsman": ["huntsman"],
    "snatcher": ["snatcher"],
    "gnomes": ["gnome"] * 4,  # one spawn is four gnomes
    "cleanup": ["cleanup"],
    "mixed": ["headman", "gnome", "gnome"],
    "hard_mix": ["trudge", "huntsman", "snatcher", "gnome", "gnome"],
    # v10: newly ported enemies (top real-game frequency / Desert dump roster)
    "animal": ["animal"],
    "reaper": ["reaper"],
    "rugrat": ["rugrat"],
    "spewer": ["spewer"],
    "apex": ["duck"],
    "tick": ["tick"],
    "shadow_child": ["shadow"],
    "peeper": ["peeper"],
    "elsa": ["elsa"],
    "oogly": ["oogly"],
    "hard_mix_v10": ["reaper", "spewer", "rugrat", "tick", "duck", "gnome"],
    # v15: the rest of the roster (Banger spawns in threes)
    "birthday": ["birthday"], "heart": ["heart"], "gambit": ["gambit"], "mentalist": ["mentalist"],
    "bangers": ["banger"] * 3, "bowtie": ["bowtie"], "hidden": ["hidden"], "upscream": ["upscream"],
    "virus": ["virus"], "chef": ["tumbler"], "headgrab": ["headgrab"], "loom": ["loom"],
    "bella": ["bella"], "clown": ["clown"],
    "hard_mix_v15": ["loom", "mentalist", "birthday", "bowtie", "bella"],
    "actual_map_roster": [ACTUAL_ROSTER_KEY],
    "level_5": [LEVEL_KEY],  # v17: three random enemies, picked the way the game picks them
}
_REAL, _REAL_META = load_latest_real_map()


def evaluate(policy_name, episodes, seed=1, out=None):
    if policy_name == "neural": policy = NeuralPolicy()
    elif policy_name == "rules": policy = RulesPolicy()
    else: policy = RandomPolicy(seed)
    per = {}
    rows = []
    for name, scen in SCENARIOS.items():
        res = []
        for i in range(episodes):
            r = run_episode(seed * 1000 + i + 17 * list(SCENARIOS).index(name), scen, policy)
            res.append(r)
        alive = sum(1 for r in res if r["alive"]) / len(res)
        delivered = sum(1 for r in res if r["delivered"] > 0) / len(res)
        death = 1.0 - alive
        avg_reward = sum(r["reward"] for r in res) / len(res)
        avg_hp = sum(r.get("hp", 0) for r in res) / len(res)
        avg_t = sum(r["t"] for r in res) / len(res)
        per[name] = dict(survival=round(alive, 3), delivered=round(delivered, 3),
                         death=round(death, 3), reward=round(avg_reward, 3),
                         avg_hp=round(avg_hp, 1), avg_t=round(avg_t, 1))
        rows.append((name, per[name]))
    out = out or (ROOT / "data" / "sim_report.md")
    lines = [f"# RepoBot scenario-lab simulation — policy: `{policy_name}`\n",
             f"- episodes per scenario: {episodes}; seed: {seed}",
             "- **Synthetic 2D mechanics lab, not R.E.P.O. truth.** Use for policy iteration only; validate live.",
             "", "| scenario | survival | delivered | death | avg reward | avg hp | avg time |", "|---|---|---|---|---|---|---|"]
    for name, m in rows:
        lines.append(f"| {name} | {m['survival']:.0%} | {m['delivered']:.0%} | {m['death']:.0%} | {m['reward']:+.2f} | {m['avg_hp']:.1f} | {m['avg_t']:.1f}s |")
    allr = [per[n]["reward"] for n in per]
    lines += ["", f"**Mean reward across scenarios: {sum(allr)/len(allr):+.3f}**"]
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return per, out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--episodes", type=int, default=120)
    ap.add_argument("--policy", default="compare", choices=["neural", "rules", "random", "compare"])
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args()
    pols = ["neural", "rules", "random"] if args.policy == "compare" else [args.policy]
    all_per = {}
    for p in pols:
        per, out = evaluate(p, args.episodes, args.seed, ROOT / "data" / f"sim_report_{p}.md")
        all_per[p] = per
        mean = sum(v["reward"] for v in per.values()) / len(per)
        print(f"{p:6s} mean_reward={mean:+.3f}  " + "  ".join(f"{k}:{v['survival']:.0%}/{v['delivered']:.0%}" for k, v in per.items()))
    if len(pols) > 1:
        lines = ["# RepoBot scenario-lab comparison\n",
                 "- **Synthetic 2D mechanics lab, not R.E.P.O. truth.**", "",
                 "| scenario | " + " | ".join(f"{p} survival / delivered / reward" for p in pols) + " |",
                 "|---|" + "---|" * len(pols)]
        for name in SCENARIOS:
            cells = []
            for p in pols:
                v = all_per[p][name]
                cells.append(f"{v['survival']:.0%} / {v['delivered']:.0%} / {v['reward']:+.2f}")
            lines.append(f"| {name} | " + " | ".join(cells) + " |")
        lines += ["", "| policy | mean reward |", "|---|---|"]
        for p in pols:
            mean = sum(v["reward"] for v in all_per[p].values()) / len(all_per[p])
            lines.append(f"| {p} | {mean:+.3f} |")
        out = ROOT / "data" / "sim_report.md"
        out.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print("wrote", out)


if __name__ == "__main__":
    main()
