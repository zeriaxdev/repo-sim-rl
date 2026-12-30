#!/usr/bin/env python3
"""Generate deterministic Python↔C# feature/mask/policy parity fixtures (#5).

Fixtures contain raw perception inputs (player state, primary enemy, env,
second threat), expected 44-feature schema-v2 vectors, expected mechanics mask,
and expected logits/probs/action under a chosen policy. They are intended for
the live C# adapter port: the C# side must reproduce features within 1e-4 and
100% mask/action matches on every case (multi-tick golden fixtures are added by
the live integration work).

Usage:
  python tools/feature_parity_fixtures.py --out docs/feature_parity_fixtures.json
  # Same inputs scored by a real v2 candidate, plus ranking/naming/state cases:
  python tools/feature_parity_fixtures.py --rescore data/candidates/server_v12_best_e24ec35f.json \
      --out docs/feature_parity_v12_candidate.json
"""
from __future__ import annotations

import argparse
import ast
import datetime as dt
import hashlib
import json
import math
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import sim_repo as S  # noqa: E402
import train_rl_sim as T  # noqa: E402

ENEMY_KEYS = ("type", "x", "z", "alerted", "aiming", "state", "heading",
              "unseen_t", "state_t", "closing", "investigating")
ENV_KEYS = ("threat_count", "wall_min", "ext_dist", "cover_available", "los",
            "on_screen", "loot_dist", "extraction_active", "extraction_t", "t",
            "potential")


def clean_enemy(e):
    return {k: e.get(k) for k in ENEMY_KEYS if k in e}


def clean_env(env):
    out = {k: env.get(k) for k in ENV_KEYS if k in env}
    sec = env.get("second")
    out["second"] = clean_enemy(sec) if isinstance(sec, dict) else None
    return out


def expected_case(case_id, source, state, enemy, env, policy):
    state = [float(v) for v in state]
    enemy = clean_enemy(enemy)
    env = clean_env(env)
    dist = math.hypot(enemy["x"] - state[0], enemy["z"] - state[1])
    feats = S.features(state, enemy, env)
    n = len(S.policy_options(policy.mask_version))
    mask = S.option_mask(enemy, state, env, dist, policy.mask_version)
    x = (feats.astype("float64") - policy.mean) / policy.std
    _h, logits = policy._net(x, policy.params())
    m = __import__("numpy").asarray(mask, dtype=bool)
    _h2, probs = policy._probs(x, m)
    action = int(probs.argmax())
    return {
        "id": case_id,
        "source": source,
        "enemy_type": enemy["type"],
        "input": {"player_state": state, "enemy": enemy, "env": env},
        "expected": {
            "features": [round(float(v), 8) for v in feats],
            "mask": mask[:n],
            "logits": [round(float(v), 6) for v in logits[:n]],
            "probs": [round(float(v), 8) for v in probs[:n]],
            "action": action,
            "action_name": S.OPTIONS[action],
        },
    }


def synth_case(typ, alerted=False, aiming=False, cover=False, los=True, crouch=False, second=None):
    state = [15.0, 20.0, 0.5, 80.0, 1.0, 1000.0, 1.0 if crouch else 0.0, 0.0, 3.2, 0.8]
    enemy = {
        "type": typ, "x": 17.0, "z": 21.5, "alerted": bool(alerted), "aiming": bool(aiming),
        "state": "Chase" if alerted else "Roam", "heading": 1.2,
        "unseen_t": 0.0 if los else 1.5, "state_t": 0.5, "closing": 0.2,
        "investigating": False,
    }
    env = {
        "threat_count": 2 if second else 1, "wall_min": 1.0, "ext_dist": 25.0,
        "cover_available": bool(cover), "los": bool(los), "on_screen": bool(los),
        "loot_dist": None, "extraction_active": False, "extraction_t": 0.0,
        "t": 5.0, "potential": 0.3, "second": second,
    }
    return state, enemy, env


def build_sequences(policy_path=None, max_sequences=6, max_steps=20):
    """Golden multi-decision trajectories (raw inputs at each decision point).

    These preserve consecutive state/env inputs across decision ticks so the live
    adapter's timers/closing/hold logic can be replayed, not just single states.
    """
    policy_path = Path(policy_path or (ROOT / "data" / "decision_policy.json"))
    policy = T.RLPolicy(path=policy_path)
    policy.mask_version = S.policy_mask_version(policy_path)
    policy.sample_mode = False
    seqs = []

    class SeqRecorder:
        def __init__(self):
            self.steps = []

        def choose(self, f, enemy, state, env, dist):
            if len(self.steps) < max_steps:
                self.steps.append((float(env.get("t", 0.0)),
                                   [float(v) for v in state],
                                   clean_enemy(enemy), clean_env(env)))
            return policy.choose(f, enemy, state, env, dist)

    def capture(sc, seed):
        rec = SeqRecorder()
        try:
            S.run_episode(seed, S.SCENARIOS[sc], rec, use_veto=False, max_t=30.0)
        except Exception:
            return None
        if len(rec.steps) < 2:
            return None
        steps = []
        prev_t = None
        for t, state, enemy, env in rec.steps:
            c = expected_case("step", "episode-sequence", state, enemy, env, policy)
            steps.append({
                "t": round(t, 2),
                "dt": round(t - prev_t, 2) if prev_t is not None else 0.0,
                "input": c["input"],
                "expected": c["expected"],
            })
            prev_t = t
        return {"sequence_id": f"seq-{len(seqs):02d}-{sc}-s{seed}",
                "scenario": sc, "seed": seed, "steps": steps}

    # Prefer diversity: one sequence per scenario first, then more seeds if room.
    for sc in ("hard_mix", "mixed", "cleanup", "huntsman", "hard_mix_v10", "tick", "rugrat", "shadow_child"):
        if len(seqs) >= max_sequences:
            break
        for seed in range(4):
            seq = capture(sc, seed)
            if seq:
                seqs.append(seq)
                break
    for sc in ("hard_mix", "mixed", "cleanup", "huntsman", "hard_mix_v10", "tick", "rugrat", "shadow_child"):
        for seed in range(4):
            if len(seqs) >= max_sequences:
                break
            if any(sq["scenario"] == sc and sq["seed"] == seed for sq in seqs):
                continue
            seq = capture(sc, seed)
            if seq:
                seqs.append(seq)
    return seqs


def build_fixtures(policy_path=None, max_cases=160):
    policy_path = Path(policy_path or (ROOT / "data" / "decision_policy.json"))
    doc = json.loads(policy_path.read_text())
    policy = T.RLPolicy(path=policy_path)
    policy.mask_version = S.policy_mask_version(policy_path)
    policy.sample_mode = False
    raw = []

    class Recorder:
        def choose(self, f, enemy, state, env, dist):
            if len(raw) < 400:
                raw.append((clean_state(state), clean_enemy(enemy), clean_env(env)))
            return policy.choose(f, enemy, state, env, dist)

    def clean_state(st):
        return [float(v) for v in st]

    for seed in range(2):
        for sc in ("trudge", "robe", "headman", "huntsman", "snatcher", "gnomes", "cleanup", "mixed",
                   "hard_mix", "animal", "reaper", "rugrat", "spewer", "apex", "tick",
                   "shadow_child", "peeper", "elsa", "oogly", "hard_mix_v10"):
            if len(raw) >= 260:
                break
            try:
                S.run_episode(seed, S.SCENARIOS[sc], Recorder(), use_veto=False, max_t=30.0)
            except Exception:
                continue

    # Deduplicate by coarse state signature, prioritising coverage of enemy/alert/cover/los.
    picked = []
    seen = set()
    for state, enemy, env in raw:
        sig = (enemy["type"], bool(enemy.get("alerted")), bool(enemy.get("aiming")),
               bool(env.get("cover_available")), bool(env.get("los")), bool(state[6]),
               env.get("second") is not None)
        if sig in seen:
            continue
        seen.add(sig)
        picked.append(("episode", state, enemy, env))
        if len(picked) >= max_cases:
            break

    # Ensure every enemy type appears even if no episode triggered a decision.
    present = {e["type"] for _src, _s, e, _v in picked}
    second_enemy = {"type": "gnome", "x": 12.0, "z": 18.0, "alerted": False, "aiming": False,
                    "state": "Roam", "heading": 0.2, "unseen_t": 0.5, "state_t": 0.2,
                    "closing": 0.0, "investigating": False}
    for typ in S.ENEMIES:
        if typ not in present:
            variants = [(False, False, False, True, False), (True, False, True, True, False),
                        (True, True, False, True, False), (True, True, True, False, True)]
            for alerted, aiming, cover, los, crouch in variants[:1 if len(picked) >= max_cases else 4]:
                st, en, ev = synth_case(typ, alerted, aiming, cover, los, crouch,
                                        second=second_enemy if typ == "headman" else None)
                picked.append(("synthetic-fill", st, en, ev))
                present.add(typ)
                if len(picked) >= max_cases:
                    break
    cases = []
    for i, (src, state, enemy, env) in enumerate(picked[:max_cases]):
        cases.append(expected_case(f"case-{i:03d}-{enemy['type']}", src, state, enemy, env, policy))
    # Add explicit synthetic multi-threat / cover / crouch / dropped-loot / extraction cases.
    extra = [
        ("headman", dict(alerted=True, aiming=False, cover=True, los=True, crouch=False)),
        ("huntsman", dict(alerted=True, aiming=True, cover=False, los=True, crouch=True)),
        ("cleanup", dict(alerted=True, aiming=False, cover=True, los=False, crouch=False)),
        ("robe", dict(alerted=False, aiming=False, cover=False, los=False, crouch=True)),
        ("gnome", dict(alerted=False, aiming=False, cover=False, los=True, crouch=False)),
        ("snatcher", dict(alerted=True, aiming=False, cover=False, los=True, crouch=True)),
    ]
    for typ, kw in extra:
        state, enemy, env = synth_case(typ, second=second_enemy,
                                       **{k: v for k, v in kw.items() if k != "crouch"},
                                       crouch=kw["crouch"])
        env["extraction_active"] = typ == "huntsman"
        env["extraction_t"] = 2.5 if typ == "huntsman" else 0.0
        env["loot_dist"] = 6.0 if typ == "robe" else None
        env["wall_min"] = 0.0
        state[4] = 0.0 if typ == "robe" else 1.0  # not carrying when loot dropped
        state[5] = 0.0 if typ == "robe" else 1000.0
        cases.append(expected_case(f"case-synth-{len(cases):03d}-{typ}", "synthetic-edge",
                                   state, enemy, env, policy))
    sha = hashlib.sha256(policy_path.read_bytes()).hexdigest()
    sequences = build_sequences(policy_path, max_sequences=max(1, min(6, max_cases // 8)))
    return {
        "schema": "repo.feature_parity_fixtures.v1",
        "generated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "feature_schema_version": S.FEATURE_SCHEMA_VERSION,
        "feature_count": S.N_FEATURES,
        "feature_names": list(S.FEATURE_NAMES),
        "options": list(S.policy_options(policy.mask_version)),
        "policy": {
            "path": str(policy_path),
            "sha256": sha,
            "schema": doc.get("schema"),
            "feature_count": doc.get("feature_count") or len(doc.get("mean") or []),
            "feature_schema_version": doc.get("feature_schema_version"),
        },
        "tolerances": {"features": 1e-4, "logits": 1e-4, "probs": 1e-5},
        "cases": cases,
        "sequences": sequences,
    }


# Simulator state machine -> the game component whose currentState it ports.
SM_COMPONENTS = {
    "RobeSM": "EnemyRobe", "HunterSM": "EnemyHunter", "BombThrowerSM": "EnemyBombThrower",
    "BeamerSM": "EnemyBeamer", "HeadmanSM": "Enemy", "SnatcherSM": "EnemySnatcher",
    "AnimalSM": "EnemyAnimal", "RunnerSM": "EnemyRunner", "ValuableThrowerSM": "EnemyValuableThrower",
    "SlowMouthSM": "EnemySlowMouth", "DuckSM": "EnemyDuck", "TickSM": "EnemyTick",
    "ThinManSM": "EnemyThinMan", "CeilingEyeSM": "EnemyCeilingEye",
}
V15_COMPONENTS = {
    "banger": "EnemyBang", "upscream": "EnemyUpscream", "virus": "EnemyVirus", "mentalist": "EnemyFloater",
    "hidden": "EnemyHidden", "gambit": "EnemySpinny", "headgrab": "EnemyHeadGrabber", "tumbler": "EnemyTumbler",
    "bowtie": "EnemyBowtie", "loom": "EnemyShadow", "birthday": "EnemyBirthdayBoy", "heart": "EnemyHeartHugger",
    "bella": "EnemyTricycle", "elsa": "EnemyElsa", "oogly": "EnemyOogly",
}


def state_flag_sets():
    """Read `self.<flag> = s in (...)` straight from the simulator source."""
    out = {}
    for name in ("repo_enemies_extra.py", "repo_enemies_new.py"):
        for cls in ast.parse((ROOT / "tools" / name).read_text()).body:
            if not isinstance(cls, ast.ClassDef) or cls.name not in SM_COMPONENTS:
                continue
            flags = {"alerted": [], "aiming": [], "investigating": []}
            for node in ast.walk(cls):
                if not (isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Attribute)
                        and node.targets[0].attr in flags and isinstance(node.value, ast.Compare)):
                    continue
                v = ast.literal_eval(node.value.comparators[0])
                flags[node.targets[0].attr] = sorted([v] if isinstance(v, str) else v)
            out[SM_COMPONENTS[cls.name]] = flags
    for key, comp in V15_COMPONENTS.items():
        sm = S.RV.SMS[key]
        # Elsa's small states carry a suffix in the game: Notice -> NoticeSmall
        name = lambda n: n if key != "elsa" or n.endswith(("Big", "Small")) else n + "Small"
        out[comp] = {"alerted": sorted(map(name, sm.ALERT)), "aiming": sorted(map(name, sm.AIM)),
                     "investigating": [name("Investigate")] if key not in ("banger", "loom", "heart", "oogly") else []}
    missing = set(SM_COMPONENTS.values()) - set(out)
    if missing:
        raise ValueError(f"no state flags found for {sorted(missing)}")
    return out


def ranking_cases(n=200, seed=12):
    rng = random.Random(seed)
    states = ["Roam", "Chase", "Investigate", "Sneak", "Leave", "LeaveStart", "Attack", ""]
    out = []
    for _ in range(n):
        enemies = [{"type": rng.choice(list(S.ENEMIES)), "x": rng.uniform(-14, 14), "z": rng.uniform(-14, 14),
                    "alerted": rng.random() < 0.4, "aiming": rng.random() < 0.2, "state": rng.choice(states)}
                   for _ in range(rng.randint(1, 6))]
        los = [rng.random() < 0.5 for _ in enemies]
        seen = {(e["x"], e["z"]): v for e, v in zip(enemies, los)}
        ranked = S.rank_threats(enemies, 0.0, 0.0, lambda _x, _z, ex, ez: seen[(ex, ez)])
        out.append({"enemies": enemies, "los": los,
                    "order": [next(i for i, e in enumerate(enemies) if e is r) for r, _d in ranked]})
    return out


def random_inputs(per_type=10, seed=12):
    """Mask/feature branch coverage the episode fixtures miss: random states plus
    distances just inside and outside every threshold used by S.veto."""
    rng = random.Random(seed)
    r = lambda a, b: round(rng.uniform(a, b), 3)
    flip = lambda p=0.5: rng.random() < p

    def enemy(typ, d):
        a = r(-math.pi, math.pi)
        return {"type": typ, "x": d * math.sin(a), "z": d * math.cos(a), "alerted": flip(),
                "aiming": flip(0.3), "state": rng.choice(["Roam", "Chase", "Investigate", "Sneak", "Leave"]),
                "heading": r(-math.pi, math.pi), "unseen_t": r(0, 8), "state_t": r(0, 5), "closing": r(-1, 1),
                "investigating": flip(0.3)}

    for typ, spec in S.ENEMIES.items():
        edges = {2.35, 2.5, 3.0, 7.5, max(4.0, spec["rng"] + 2.0), max(4.0, spec["rng"] + 1.5), spec["notice"]}
        dists = [e + side for e in sorted(edges) for side in (-0.02, 0.02)]
        dists += [r(0.2, 4.0 if k % 2 else 15.0) for k in range(per_type)]
        for k, d in enumerate(dists):
            active = flip(0.2)
            yield f"rand-{typ}-{k}", {
                "player_state": [0.0, 0.0, r(-math.pi, math.pi), r(1, 100), float(typ != "gnome" and flip()), r(0, 9000),
                                 float(flip(0.3)), float(flip(0.3)), r(0, 9), r(0, 1)],
                "enemy": enemy(typ, d),
                "env": {"threat_count": rng.randint(0, 5), "wall_min": r(0, 1), "ext_dist": r(0, 60),
                        "cover_available": flip(), "los": flip(), "on_screen": flip(),
                        "loot_dist": r(0, 50) if flip(0.3) else None, "extraction_active": active,
                        "extraction_t": r(0, 5) if active else 0.0,
                        "second": enemy(rng.choice(list(S.ENEMIES)), r(0.2, 15.0)) if flip() else None}}


def rescore(policy_path, base_path):
    """Expected outputs of a real v2 policy on the frozen fixture inputs."""
    policy_path = Path(policy_path)
    raw = policy_path.read_bytes()
    if json.loads(raw).get("feature_schema_version") != S.FEATURE_SCHEMA_VERSION:
        raise ValueError(f"{policy_path}: --rescore needs a schema v2 policy")
    policy = T.RLPolicy(path=policy_path)
    policy.mask_version = S.policy_mask_version(policy_path)
    policy.sample_mode = False
    base = json.loads(Path(base_path).read_text())

    def score(cid, inp):
        c = expected_case(cid, "rescore", inp["player_state"], inp["enemy"], inp["env"], policy)
        return {"id": cid, "input": inp, "expected": c["expected"]}

    cases = [score(c["id"], c["input"]) for c in base["cases"]]
    steps = [score(f"{sq['sequence_id']}@{st['t']}", st["input"]) for sq in base["sequences"] for st in sq["steps"]]
    rand = [score(cid, inp) for cid, inp in random_inputs()]
    names = list(S.ENEMY_ALIASES) + ["Bella", "Birthday Boy", "Heart Hugger", "Enemy - Head Grabber(Clone)",
                                     "Enemy - Headman", "Dinosaur", "", "SHADOW CHILD"]
    return {
        "schema": "repo.feature_parity_candidate.v1",
        "policy": {"path": str(policy_path.resolve().relative_to(ROOT)), "sha256": hashlib.sha256(raw).hexdigest()},
        "feature_names": list(S.FEATURE_NAMES), "options": list(S.policy_options(policy.mask_version)),
        "tolerances": {"features": 1e-4, "logits": 1e-4, "probs": 1e-5},
        "cases": cases, "sequence_steps": steps, "random_cases": rand,
        "enemy_keys": {n: S.enemy_key(n) for n in names},
        "rankings": ranking_cases(), "state_flags": state_flag_sets(),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rescore", help="v2 policy to score on the inputs of --base")
    ap.add_argument("--base", default=str(ROOT / "docs" / "feature_parity_fixtures.json"))
    ap.add_argument("--policy", default=str(ROOT / "data" / "decision_policy.json"))
    ap.add_argument("--out", default=str(ROOT / "docs" / "feature_parity_fixtures.json"))
    ap.add_argument("--max-cases", type=int, default=160)
    args = ap.parse_args()
    if args.rescore:
        doc = rescore(args.rescore, args.base)
        Path(args.out).write_text(json.dumps(doc, separators=(",", ":")))
        acts = [c["expected"]["action_name"] for c in doc["cases"] + doc["sequence_steps"] + doc["random_cases"]]
        print(f"wrote {args.out}: {len(doc['cases'])} cases + {len(doc['sequence_steps'])} steps + {len(doc['random_cases'])} random, "
              f"policy {doc['policy']['sha256'][:8]}, actions { {a: acts.count(a) for a in sorted(set(acts))} }")
        return
    doc = build_fixtures(args.policy, args.max_cases)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=2))
    types = sorted({c["enemy_type"] for c in doc["cases"]})
    print(f"wrote {out}: {len(doc['cases'])} cases across {len(types)} enemy types ({', '.join(types)}); {len(doc.get('sequences') or [])} multi-decision sequences")
    print(f"feature_schema_version={doc['feature_schema_version']} feature_count={doc['feature_count']} policy={doc['policy']['schema']}")


if __name__ == "__main__":
    main()
