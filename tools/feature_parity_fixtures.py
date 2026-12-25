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
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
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
    mask = [S.veto(o, enemy, state, env, dist)[0] == o for o in range(5)]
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
            "mask": mask,
            "logits": [round(float(v), 6) for v in logits],
            "probs": [round(float(v), 8) for v in probs],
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
        "options": list(S.OPTIONS),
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--policy", default=str(ROOT / "data" / "decision_policy.json"))
    ap.add_argument("--out", default=str(ROOT / "docs" / "feature_parity_fixtures.json"))
    ap.add_argument("--max-cases", type=int, default=160)
    args = ap.parse_args()
    doc = build_fixtures(args.policy, args.max_cases)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=2))
    types = sorted({c["enemy_type"] for c in doc["cases"]})
    print(f"wrote {out}: {len(doc['cases'])} cases across {len(types)} enemy types ({', '.join(types)}); {len(doc.get('sequences') or [])} multi-decision sequences")
    print(f"feature_schema_version={doc['feature_schema_version']} feature_count={doc['feature_count']} policy={doc['policy']['schema']}")


if __name__ == "__main__":
    main()
