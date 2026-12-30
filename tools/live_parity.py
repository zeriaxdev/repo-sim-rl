#!/usr/bin/env python3
"""Live-log parity replay, shadow-log analysis and promotion-gate helpers (#5).

Reads real human encounter episodes collected from R.E.P.O. telemetry, replays a
small simulator sample for matching enemy scenarios, compares player-speed /
posture / damage / distance statistics, analyses candidate-vs-live shadow
decisions if a shadow log exists, and checks the live C# policy schema gate.

Usage:
  python tools/live_parity.py --write          # refresh docs/parity_report.{md,json}
  python tools/live_parity.py                  # print report only
  python tools/live_parity.py --shadow-log path/to/shadow.jsonl

Design + promotion gate: docs/PROMOTION_GATE.md
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import math
import os
import re
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

DEFAULT_HUMAN = Path.home() / "src" / "repo-telemetry" / "data" / "human_enemy_episodes.json"
DEFAULT_SHADOW = Path.home() / "src" / "repo-telemetry" / "data" / "bot_shadow_decisions.jsonl"
DEFAULT_CS = Path.home() / "src" / "repo-telemetry" / "bot" / "RepoBot" / "NeuralDecision.cs"
V2_ADAPTER = "RepoSimPolicyV2.cs"  # shadow-only v2 adapter, next to NeuralDecision.cs
DEFAULT_POLICY = ROOT / "data" / "candidates" / "server_v12_best_e24ec35f.json"
FALLBACK_POLICY = ROOT / "data" / "decision_policy.json"

# Human episode enemy label -> simulator scenario key (only ported enemies)
ENEMY_SCENARIOS = {
    "Headman": "headman",
    "Robe": "robe",
    "Huntsman": "huntsman",
    "Trudge": "trudge",
    "Cleanup Crew": "cleanup",
    "Gnome": "gnomes",
}
# Minimum shadow evidence for one canary enemy (docs/PROMOTION_GATE.md section 2)
MIN_ENCOUNTERS, MIN_ROUNDS, MIN_MAPS = 50, 10, 3
ACTION_OPTIONS = ["CONTINUE", "CROUCH_FREEZE", "MOVE_TO_COVER", "FLEE", "GRAB_THROW"]


def _mean(vals, default=0.0):
    vals = [v for v in vals if v is not None and math.isfinite(float(v))]
    return round(statistics.mean(vals), 3) if vals else default


def summarize_human(episodes, enemy):
    es = [e for e in episodes if e.get("enemy") == enemy]
    if not es:
        return None
    state_counts = collections.Counter()
    for e in es:
        for tl in e.get("timeline") or []:
            st = tl.get("state")
            if st:
                state_counts[str(st).lower()] += float(tl.get("dur") or 0.0)
    total_state = sum(state_counts.values()) or 1.0
    return {
        "episodes": len(es),
        "sufficient": len(es) >= 20,
        "avg_speed": _mean(e.get("avg_speed") for e in es),
        "crouch_frac": _mean(e.get("crouch_frac") for e in es),
        "sprint_frac": _mean(e.get("sprint_frac") for e in es),
        "stop_frac": _mean(e.get("stop_frac") for e in es),
        "damaged_rate": _mean(1.0 if (e.get("damaged") or e.get("dead")) else 0.0 for e in es),
        "avg_duration": _mean(e.get("duration") for e in es),
        "avg_min_dist": _mean(e.get("min_dist") for e in es),
        "states": {k: round(v / total_state, 3) for k, v in state_counts.most_common(6)},
    }


def simulate_scenario(scenario, policy, episodes=6, seed_base=9100, max_t=90.0):
    import sim_repo as S
    speeds, crouch, sprint, stop, damaged, durations, min_dists = [], [], [], [], [], [], []
    first_alert, chase_frac, state_durs = [], [], collections.Counter()
    for i in range(max(1, episodes)):
        snap_speeds, snap_crouch, snap_sprint, snap_stop = [], [], [], []
        snap_chase = []
        first_alert_t = None
        min_d = 99.0
        states = collections.Counter()

        def snap(d):
            nonlocal first_alert_t, min_d
            p = d.get("player") or {}
            sp = float(p.get("speed") or 0.0)
            snap_speeds.append(sp)
            snap_crouch.append(1.0 if p.get("crouching") else 0.0)
            snap_sprint.append(1.0 if p.get("sprinting") else 0.0)
            snap_stop.append(1.0 if sp < 0.2 else 0.0)
            en = d.get("enemies") or []
            if en:
                min_d = min(min_d, min(float(e.get("dist") or 99.0) for e in en))
            alerted = any(bool(e.get("alerted")) for e in en)
            snap_chase.append(1.0 if alerted else 0.0)
            if alerted and first_alert_t is None:
                first_alert_t = float(d.get("t") or 0.0)
            for e in en:
                st = str(e.get("state") or "").lower()
                if st:
                    states[st] += 0.1

        r = S.run_episode(seed_base + i * 131, S.SCENARIOS[scenario], policy,
                          use_veto=False, max_t=max_t, snap_cb=snap)
        speeds.append(_mean(snap_speeds))
        crouch.append(_mean(snap_crouch))
        sprint.append(_mean(snap_sprint))
        stop.append(_mean(snap_stop))
        damaged.append(1.0 if (not r.get("alive") or float(r.get("hp", 100.0)) < 99.5) else 0.0)
        durations.append(float(r.get("t") or 0.0))
        min_dists.append(min_d if min_d < 99 else None)
        chase_frac.append(_mean(snap_chase))
        if first_alert_t is not None:
            first_alert.append(first_alert_t)
        total_state = sum(states.values()) or 1.0
        for k, v in states.items():
            state_durs[k] += v / total_state / max(1, episodes)
    return {
        "episodes": episodes,
        "avg_speed": _mean(speeds),
        "crouch_frac": _mean(crouch),
        "sprint_frac": _mean(sprint),
        "stop_frac": _mean(stop),
        "damaged_rate": _mean(damaged),
        "avg_duration": _mean(durations),
        "avg_min_dist": _mean([d for d in min_dists if d is not None]),
        "avg_first_alert": _mean(first_alert) if first_alert else None,
        "alerted_frac": _mean(chase_frac),
        "states": {k: round(v, 3) for k, v in state_durs.most_common(6)},
    }


def parity_flags(human, sim):
    """Loose calibration flags — report only, not hard pass/fail."""
    flags = []
    if abs(human["avg_speed"] - sim["avg_speed"]) > 1.0:
        flags.append(f"speed gap {human['avg_speed']:.2f} vs {sim['avg_speed']:.2f} m/s")
    for key, label in (("crouch_frac", "crouch"), ("sprint_frac", "sprint"), ("stop_frac", "stop")):
        if abs(human[key] - sim[key]) > 0.35:
            flags.append(f"{label} gap {human[key]:.2f} vs {sim[key]:.2f}")
    if abs(human["damaged_rate"] - sim["damaged_rate"]) > 0.30:
        flags.append(f"damage-rate gap {human['damaged_rate']:.2f} vs {sim['damaged_rate']:.2f}")
    if abs(human["avg_min_dist"] - sim["avg_min_dist"]) > 5.0:
        flags.append(f"min-distance gap {human['avg_min_dist']:.1f} vs {sim['avg_min_dist']:.1f} m")
    return flags


def _pick(obj, keys):
    for k in keys:
        if k in obj and obj[k] is not None:
            return obj[k]
    return None


def replay_input(inp, policy):
    """Features and mask the simulator computes from a row's raw logged input."""
    import sim_repo as S
    st, en, env = inp["player_state"], inp["enemy"], inp["env"]
    f = [float(v) for v in S.features(st, en, env)]
    m = policy._mask_for(en, st, env, math.hypot(en["x"] - st[0], en["z"] - st[1]))
    return f, [bool(v) for v in m[:S.N_BASE_OPTIONS]]  # the C# bot logs the first five options


def analyze_shadow_log(path, policy=None, policy_sha=None):
    path = Path(path).expanduser()
    if not path.exists():
        return {"available": False, "reason": f"shadow log not found: {path}"}
    total = agree = bad = 0
    by_enemy = collections.defaultdict(lambda: {"total": 0, "agree": 0, "risky": 0, "unknown_state": 0,
                                                "disagree": collections.Counter(), "encounters": set(),
                                                "rounds": set(), "maps": set()})
    error_rows = 0
    in_checked = in_mismatch = 0
    in_max_err = 0.0
    pairs = collections.Counter()
    risky = 0
    rec_checked = rec_matched = rec_mismatch = 0
    rec_mask_missing = rec_feat_bad = 0
    rec_max_logit_err = 0.0
    rec_policy_mismatch = 0
    for line in path.read_text(errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except Exception:
            bad += 1
            continue
        if not isinstance(rec, dict):
            bad += 1
            continue
        if rec.get("error"):
            error_rows += 1
            continue
        data = rec.get("data") if isinstance(rec.get("data"), dict) else {}
        live = _pick(rec, ("live", "final", "live_option", "live_final"))
        if live is None:
            live = _pick(data, ("final", "live", "live_option", "live_final"))
        cand = _pick(rec, ("candidate", "shadow", "candidate_option", "candidate_masked"))
        if cand is None:
            cand = _pick(data, ("candidate", "shadow", "candidate_option", "candidate_masked"))
        enemy = _pick(rec, ("enemy",)) or _pick(data, ("enemy",)) or "?"
        if live is None or cand is None:
            bad += 1
            continue
        live_n = normalize_action(live)
        cand_n = normalize_action(cand)
        if not live_n or not cand_n:
            bad += 1
            continue
        total += 1
        # Optional full replay: recompute logits/probs/action from logged features+mask.
        feats = _pick(rec, ("features",))
        if feats is None:
            feats = _pick(data, ("features",))
        mask = _pick(rec, ("mask", "veto_mask"))
        if mask is None:
            mask = _pick(data, ("mask", "veto_mask"))
        same_policy = not (policy_sha and rec.get("policy_sha256") and rec["policy_sha256"] != policy_sha)
        if not same_policy:
            rec_policy_mismatch += 1
        if policy is not None and isinstance(rec.get("input"), dict):
            in_checked += 1
            try:
                want_f, want_m = replay_input(rec["input"], policy)
                err = max(abs(a - float(b)) for a, b in zip(want_f, feats))
                in_max_err = max(in_max_err, err)
                if len(feats) != len(want_f) or not err <= 1e-4 or [bool(v) for v in mask] != want_m:
                    in_mismatch += 1
            except Exception:
                in_mismatch += 1
        if policy is not None and same_policy and isinstance(feats, list):
            if len(feats) != len(policy.mean):
                rec_feat_bad += 1
            else:
                rec_checked += 1
                if isinstance(mask, list) and len(mask) == 5 and not (isinstance(mask[0], (int, float)) and mask[0] in (0, 1)):
                    mask = None
                if not isinstance(mask, list) or len(mask) != 5:
                    rec_mask_missing += 1
                else:
                    try:
                        import numpy as np
                        x = (np.asarray(feats, dtype=np.float64) - policy.mean) / policy.std
                        _h, logits = policy._net(x, policy.params())
                        p = policy._probs(x[None, :], np.asarray([bool(v) for v in mask]))[1][0]
                        recomputed = normalize_action(int(np.argmax(p)))
                        cand_logged = _pick(rec, ("candidate_masked", "candidate_option", "shadow"))
                        if cand_logged is None:
                            cand_logged = _pick(data, ("candidate_masked", "candidate_option"))
                        cand_n_check = normalize_action(cand_logged if cand_logged is not None else cand)
                        if recomputed == cand_n_check:
                            rec_matched += 1
                        else:
                            rec_mismatch += 1
                        logged_logits = _pick(rec, ("logits",)) or _pick(data, ("logits",))
                        if isinstance(logged_logits, list) and len(logged_logits) == 5:
                            err = max(abs(float(a) - float(b)) for a, b in zip(logits, logged_logits))
                            rec_max_logit_err = max(rec_max_logit_err, float(err))
                    except Exception:
                        rec_mismatch += 1
        by = by_enemy[str(enemy)]
        by["total"] += 1
        by["unknown_state"] += rec.get("state_known") is False
        if rec.get("encounter_id") is not None:
            rnd = (rec.get("session"), rec.get("round"))
            by["encounters"].add(rnd + (rec["encounter_id"],))
            by["rounds"].add(rnd)
            by["maps"].add(rec.get("map"))
        if live_n == cand_n:
            agree += 1
            by["agree"] += 1
        else:
            pairs[(live_n, cand_n)] += 1
            by["disagree"][f"{live_n}->{cand_n}"] += 1
            # Candidate choosing CONTINUE while live chose a defensive option is risky.
            if cand_n == "CONTINUE" and live_n != "CONTINUE":
                risky += 1
                by["risky"] += 1
    if not total:
        return {"available": False, "reason": f"no usable decisions in {path}", "malformed": bad,
                "error_rows": error_rows}
    return {
        "available": True,
        "source": str(path),
        "total": total,
        "agreement_rate": round(agree / total, 4),
        "malformed": bad,
        "error_rows": error_rows,
        "risky_continue": risky,
        "input_replay": {"checked": in_checked, "mismatched": in_mismatch, "max_feature_err": round(in_max_err, 8)},
        "recompute": {
            "checked": rec_checked,
            "matched": rec_matched,
            "mismatched": rec_mismatch,
            "mask_missing": rec_mask_missing,
            "feature_length_mismatch": rec_feat_bad,
            "other_policy": rec_policy_mismatch,
            "max_logit_err": round(rec_max_logit_err, 8),
        },
        "pairs": [{"live": a, "candidate": b, "count": c} for (a, b), c in pairs.most_common(12)],
        "by_enemy": {
            k: {
                "total": v["total"],
                "agreement_rate": round(v["agree"] / max(1, v["total"]), 4),
                "risky_continue": v["risky"],
                "unknown_state": v["unknown_state"],
                "encounters": len(v["encounters"]), "rounds": len(v["rounds"]), "maps": len(v["maps"]),
                "enough_for_canary_review": (len(v["encounters"]) >= MIN_ENCOUNTERS and len(v["rounds"]) >= MIN_ROUNDS
                                             and len(v["maps"]) >= MIN_MAPS),
                "top_disagreements": [{"pair": p, "count": c} for p, c in v["disagree"].most_common(5)],
            } for k, v in sorted(by_enemy.items())
        },
    }


def normalize_action(a):
    if isinstance(a, (int, float)):
        i = int(a)
        return ACTION_OPTIONS[i] if 0 <= i < len(ACTION_OPTIONS) else None
    s = str(a).strip().upper().replace(" ", "_")
    if s in ACTION_OPTIONS:
        return s
    for opt in ACTION_OPTIONS:
        if s.startswith(opt) or opt.startswith(s) and len(s) >= 3:
            return opt
    return None


def check_schema(policy_path, cs_path=DEFAULT_CS):
    """Does the bot source accept this policy? v2 means the shadow adapter only: no v2 control path exists."""
    policy_path = Path(policy_path)
    out = {"policy_path": str(policy_path), "policy_loaded": False, "accepted_by_live_cs": False, "reasons": []}
    try:
        doc = json.loads(policy_path.read_text())
        out["policy_loaded"] = True
        out["schema"] = doc.get("schema")
        out["feature_schema_version"] = doc.get("feature_schema_version")
        out["feature_count"] = doc.get("feature_count") or len(doc.get("mean") or [])
    except Exception as exc:
        out["reasons"].append(f"policy not readable: {exc}")
        doc = {}
    cs = Path(cs_path)
    adapter = cs.with_name(V2_ADAPTER)
    v2 = out.get("schema") == "repo.decision_option_policy.v2" and adapter.exists()
    want_schema, want_version = ("repo.decision_option_policy.v2", (2,)) if v2 else ("repo.decision_option_policy.v1", (None, 1))
    out["accepted_for"] = "shadow" if v2 else "control"
    if v2:
        text = adapter.read_text(errors="replace")
        m = re.search(r"\bFeatureCount\s*=\s*(\d+)", text)
        out["cs_feature_count"] = int(m.group(1)) if m else None
        out["cs_schema_v1_only"] = False
        if want_schema not in text or not m or not re.search(r"\bSchemaVersion\s*=\s*2\b", text):
            out["reasons"].append(f"{V2_ADAPTER} does not declare schema v2")
    elif cs.exists():
        try:
            text = cs.read_text(errors="replace")
            m = re.search(r"FeatureCount\s*=\s*(\d+)", text)
            out["cs_feature_count"] = int(m.group(1)) if m else None
            out["cs_schema_v1_only"] = "repo.decision_option_policy.v1" in text
        except Exception as exc:
            out["reasons"].append(f"C# source unreadable: {exc}")
    else:
        out["cs_feature_count"] = None
        out["reasons"].append("live C# source not available in this environment")
    if out["policy_loaded"]:
        if out.get("schema") != want_schema:
            out["reasons"].append(f"schema {out.get('schema')} != live {want_schema}")
        if out.get("cs_feature_count") is not None and out.get("feature_count") != out["cs_feature_count"]:
            out["reasons"].append(f"feature count {out.get('feature_count')} != live C# FeatureCount {out['cs_feature_count']}")
        if out.get("feature_schema_version") not in want_version:
            out["reasons"].append(f"feature schema version {out.get('feature_schema_version')} needs live C# adapter")
    out["accepted_by_live_cs"] = out["policy_loaded"] and not out["reasons"]
    return out


def gate_decision(candidate, bc, rules, max_survival_drop=0.02, held_out_maps=False,
                  parity_ok=False, shadow_reviewed=False, min_episodes=1000):
    """Evaluate the consultation #5 promotion gate on per-scenario eval dicts.

    Each eval dict maps scenario -> {survival, delivered, reward, n} where
    delivered/reward are mean rates and n is episodes per scenario. Scenario sets
    must match exactly; missing metrics or insufficient sample size fail closed.
    """
    checks = []
    reasons = []

    def fail(name, detail):
        checks.append({"name": name, "pass": False, "detail": detail})

    if set(candidate) != set(bc) or set(candidate) != set(rules):
        fail("scenario_sets_match",
             f"candidate={sorted(candidate)} bc={sorted(bc)} rules={sorted(rules)}")
        return {"pass": False, "checks": checks, "reasons": [f"{c['name']}: {c['detail']}" for c in checks]}
    checks.append({"name": "scenario_sets_match", "pass": True, "detail": f"{len(candidate)} scenarios"})
    scenarios = sorted(candidate)
    valid = True
    min_n = None
    for name, ev in (("candidate", candidate), ("bc", bc), ("rules", rules)):
        for sc in scenarios:
            row = ev[sc]
            for key in ("survival", "delivered", "reward"):
                v = row.get(key)
                if not isinstance(v, (int, float)) or not math.isfinite(float(v)):
                    fail(f"{name}.{sc}.{key}_present", f"missing/non-numeric {key}")
                    valid = False
            n = row.get("n", row.get("episodes"))
            if not isinstance(n, (int, float)) or n < min_episodes:
                fail(f"{name}.{sc}.sample_size", f"n={n} < required {min_episodes}")
                valid = False
            elif min_n is None or n < min_n:
                min_n = n
    if not valid:
        return {"pass": False, "checks": checks, "reasons": [f"{c['name']}: {c['detail']}" for c in checks]}

    c_del = sum(float(candidate[s]["delivered"]) for s in scenarios) / len(scenarios)
    b_del = sum(float(bc[s]["delivered"]) for s in scenarios) / len(scenarios)
    r_del = sum(float(rules[s]["delivered"]) for s in scenarios) / len(scenarios)
    c_rew = sum(float(candidate[s]["reward"]) for s in scenarios) / len(scenarios)
    b_rew = sum(float(bc[s]["reward"]) for s in scenarios) / len(scenarios)
    r_rew = sum(float(rules[s]["reward"]) for s in scenarios) / len(scenarios)
    checks.append({"name": "delivered_rate_beats_bc_and_rules", "pass": c_del > b_del and c_del > r_del,
                   "detail": f"candidate {c_del:.3f} vs BC {b_del:.3f} vs rules {r_del:.3f}"})
    checks.append({"name": "reward_beats_bc_and_rules", "pass": c_rew > b_rew and c_rew > r_rew,
                   "detail": f"candidate {c_rew:.3f} vs BC {b_rew:.3f} vs rules {r_rew:.3f}"})
    worst_bc = max(float(bc[s]["survival"]) - float(candidate[s]["survival"]) for s in scenarios)
    worst_rules = max(float(rules[s]["survival"]) - float(candidate[s]["survival"]) for s in scenarios)
    worst_drop = max(worst_bc, worst_rules)
    checks.append({
        "name": "no_scenario_survival_more_than_2pts_worse",
        "pass": worst_drop <= max_survival_drop + 1e-9,
        "detail": f"worst survival drop vs BC/rules {worst_drop * 100:.1f} pts (limit {max_survival_drop * 100:.0f}); min n={min_n}",
    })
    checks.append({"name": "held_out_maps_available", "pass": bool(held_out_maps),
                   "detail": "requires held-out map evaluation, not only held-out seeds"})
    checks.append({"name": "live_log_parity_ok", "pass": bool(parity_ok),
                   "detail": "parity replay thresholds must pass and C# schema must match"})
    checks.append({"name": "shadow_reviewed", "pass": bool(shadow_reviewed),
                   "detail": "shadow-mode disagreements reviewed by enemy type"})
    for c in checks:
        if not c["pass"]:
            reasons.append(f"{c['name']}: {c['detail']}")
    return {"pass": all(c["pass"] for c in checks), "checks": checks, "reasons": reasons}


def build_report(args):
    human_path = Path(args.episodes).expanduser()
    episodes = []
    if human_path.exists():
        try:
            doc = json.loads(human_path.read_text())
            episodes = doc.get("episodes") or []
        except Exception as exc:
            human_error = str(exc)
            episodes = []
    else:
        human_error = f"human episode file not found: {human_path}"
    import train_rl_sim as T
    import sim_repo as S  # noqa: F401
    policy_path = Path(args.policy).expanduser()
    fallback_used = False
    if not policy_path.exists():
        if not getattr(args, "allow_fallback", False):
            raise FileNotFoundError(f"policy not found: {policy_path} (pass --allow-fallback for BC fallback)")
        policy_path = FALLBACK_POLICY
        fallback_used = True
    policy = T.RLPolicy(path=policy_path)
    policy.mask_version = S.policy_mask_version(policy_path)
    policy.sample_mode = False
    policy_doc = {"path": str(policy_path)}
    try:
        policy_doc = json.loads(policy_path.read_text())
        policy_doc["path"] = str(policy_path)
    except Exception:
        pass

    results = []
    skipped_insufficient = []
    if episodes:
        for enemy, scenario in ENEMY_SCENARIOS.items():
            h = summarize_human(episodes, enemy)
            if not h:
                continue
            if not h.get("sufficient"):
                skipped_insufficient.append({"enemy": enemy, "episodes": h["episodes"]})
                results.append({"enemy": enemy, "scenario": scenario, "human": h, "sim": None,
                                "flags": ["INSUFFICIENT (<20 human encounters)"]})
                continue
            s = simulate_scenario(scenario, policy, episodes=args.sim_episodes, seed_base=args.seed_base)
            results.append({"enemy": enemy, "scenario": scenario, "human": h, "sim": s,
                            "flags": parity_flags(h, s)})
    shadow = analyze_shadow_log(args.shadow_log, policy, hashlib.sha256(policy_path.read_bytes()).hexdigest())
    schema = check_schema(policy_path, args.cs_file)
    gate = {
        "held_out_maps_available": False,
        "parity_ok": False,
        "shadow_reviewed": False,
        "reasons": [
            (f"bot source accepts this policy for {schema['accepted_for']}" if schema["accepted_by_live_cs"]
             else "bot source rejects this policy: " + "; ".join(schema["reasons"])),
            "shadow log not yet collected" if not shadow.get("available") else "shadow log collected; manual review still required",
            "held-out dumps are scored by tools/gate_eval.py, not by this report",
        ],
    }
    fixtures_path = ROOT / "docs" / "feature_parity_fixtures.json"
    fixtures = {"available": False}
    if fixtures_path.exists():
        try:
            fd = json.loads(fixtures_path.read_text())
            fixtures = {"available": True, "cases": len(fd.get("cases") or []),
                        "sequences": len(fd.get("sequences") or []),
                        "enemy_types": sorted({c.get("enemy_type") for c in fd.get("cases") or []}),
                        "path": "docs/feature_parity_fixtures.json"}
        except Exception as exc:
            fixtures = {"available": False, "reason": str(exc)}
    report = {
        "generated_at": __import__("datetime").datetime.now().astimezone().isoformat(timespec="seconds"),
        "human_episodes_path": str(human_path),
        "policy_path": str(policy_path),
        "policy_fallback_used": fallback_used,
        "parity": results,
        "parity_insufficient": skipped_insufficient,
        "shadow": shadow,
        "schema": schema,
        "fixtures": fixtures,
        "gate": gate,
        "method_notes": [
            "Human episodes are short telemetry snippets (mean ~4 s) from human play; sim episodes run the v6 map-traversal task (13-28+ s). Duration/state occupancy are therefore not directly comparable; speed, posture fractions, damaged rate and min-distance are the calibration signals.",
            "Simulator parity sample uses deterministic evaluation seeds with the selected policy and no mechanics veto, matching deterministic_eval.",
            "Thresholds are diagnostic flags only; they do not promote anything.",
        ],
    }
    return report


def report_markdown(report):
    lines = ["# Live-log parity and promotion-gate report", "",
             f"Generated: {report['generated_at']}", "",
             f"- Human episodes: `{report['human_episodes_path']}`",
             f"- Policy checked: `{report['policy_path']}`" + (" (candidate not present locally; checked fallback BC policy)" if report.get("policy_fallback_used") else ""), "",
             "## 1. Parity replay — human encounters vs simulator", "",
             "| Enemy | Scenario | Human n | Sim n | Speed H/S | Crouch H/S | Sprint H/S | Stop H/S | Damaged H/S | Min dist H/S | Flags |",
             "|---|---|---:|---:|---|---|---|---|---|---|---|"]
    for r in report["parity"]:
        h, s = r["human"], r["sim"]
        flags = "; ".join(r["flags"]) if r["flags"] else "ok"
        if s is None:
            lines.append(
                f"| {r['enemy']} | {r['scenario']} | {h['episodes']} | — | "
                f"{h['avg_speed']:.2f} / — | {h['crouch_frac']:.2f} / — | {h['sprint_frac']:.2f} / — | "
                f"{h['stop_frac']:.2f} / — | {h['damaged_rate']:.2f} / — | {h['avg_min_dist']:.1f} / — m | {flags} |"
            )
            continue
        lines.append(
            f"| {r['enemy']} | {r['scenario']} | {h['episodes']} | {s['episodes']} | "
            f"{h['avg_speed']:.2f} / {s['avg_speed']:.2f} | {h['crouch_frac']:.2f} / {s['crouch_frac']:.2f} | "
            f"{h['sprint_frac']:.2f} / {s['sprint_frac']:.2f} | {h['stop_frac']:.2f} / {s['stop_frac']:.2f} | "
            f"{h['damaged_rate']:.2f} / {s['damaged_rate']:.2f} | {h['avg_min_dist']:.1f} / {s['avg_min_dist']:.1f} m | {flags} |"
        )
    if not report["parity"]:
        lines.append("| — | — | — | — | — | — | — | — | — | — | human episode data unavailable |")
    lines += ["", "## 2. Live C# schema gate", ""]
    sc = report["schema"]
    lines.append(f"- Policy schema: `{sc.get('schema')}` · feature_schema_version `{sc.get('feature_schema_version')}` · features `{sc.get('feature_count')}`")
    lines.append(f"- Live C# FeatureCount: `{sc.get('cs_feature_count')}`")
    lines.append(f"- Accepted by bot source: **{'yes, ' + sc['accepted_for'] + ' only' if sc['accepted_by_live_cs'] else 'NO'}**")
    if sc["reasons"]:
        lines.append("- Reasons: " + "; ".join(sc["reasons"]))
    fx = report.get("fixtures") or {}
    if fx.get("available"):
        lines.append(f"- Golden Python parity fixtures: `{fx['path']}` · {fx['cases']} single-state cases across {len(fx['enemy_types'])} enemy types + {fx.get('sequences', 0)} multi-decision sequences; C# adapter must match features within 1e-4 and 100% mask/action.")
    else:
        lines.append("- Golden Python parity fixtures: not generated (run `python tools/feature_parity_fixtures.py`).")
    lines += ["", "## 3. Shadow decisions", ""]
    sh = report["shadow"]
    if sh.get("available"):
        lines.append(f"- Total decisions: {sh['total']} · agreement **{sh['agreement_rate'] * 100:.1f}%** · risky candidate CONTINUE: {sh['risky_continue']} · malformed: {sh['malformed']} · error rows: {sh['error_rows']}")
        ir = sh["input_replay"]
        lines.append(f"- Replay from raw input: checked {ir['checked']} · feature/mask mismatches {ir['mismatched']} · max feature err {ir['max_feature_err']}")
        rc = sh.get("recompute") or {}
        if rc:
            lines.append(f"- Recompute from logged features+mask: checked {rc.get('checked', 0)} · matched {rc.get('matched', 0)} · mismatched {rc.get('mismatched', 0)} · mask missing {rc.get('mask_missing', 0)} · feature-length mismatch {rc.get('feature_length_mismatch', 0)} · max logit err {rc.get('max_logit_err', 0)}")
        for enemy, v in sh["by_enemy"].items():
            top = ", ".join(f"{d['pair']} x{d['count']}" for d in v["top_disagreements"]) or "none"
            lines.append(f"- {enemy}: n={v['total']} agreement {v['agreement_rate'] * 100:.1f}% · risky CONTINUE {v['risky_continue']} · "
                         f"unknown state {v['unknown_state']} · encounters {v['encounters']}/{MIN_ENCOUNTERS}, rounds {v['rounds']}/{MIN_ROUNDS}, "
                         f"maps {v['maps']}/{MIN_MAPS} · disagreements: {top}")
    else:
        lines.append(f"- Unavailable: {sh.get('reason', 'no shadow log')}. Turn on `AI/EnableShadowPolicy` in the RepoBot config and play. See `docs/PROMOTION_GATE.md`.")
    lines += ["", "## 4. Promotion gate status", "", "**No automatic promotion.** " + "; ".join(report["gate"]["reasons"]) + ".", "",
              "## 5. Method notes", ""]
    for n in report["method_notes"]:
        lines.append(f"- {n}")
    lines.append("")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--episodes", default=str(DEFAULT_HUMAN))
    ap.add_argument("--policy", default=str(DEFAULT_POLICY))
    ap.add_argument("--shadow-log", default=str(DEFAULT_SHADOW))
    ap.add_argument("--cs-file", default=str(DEFAULT_CS))
    ap.add_argument("--sim-episodes", type=int, default=6)
    ap.add_argument("--seed-base", type=int, default=9100)
    ap.add_argument("--write", action="store_true", help="write docs/parity_report.md and .json")
    ap.add_argument("--json", action="store_true", help="print JSON instead of markdown")
    ap.add_argument("--allow-fallback", action="store_true", help="allow BC policy fallback when candidate file is absent")
    args = ap.parse_args()
    try:
        report = build_report(args)
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(2)
    md = report_markdown(report)
    if args.write:
        docs = ROOT / "docs"
        docs.mkdir(parents=True, exist_ok=True)
        (docs / "parity_report.md").write_text(md)
        (docs / "parity_report.json").write_text(json.dumps(report, indent=2))
        print(f"wrote {docs / 'parity_report.md'} and parity_report.json")
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(md)


if __name__ == "__main__":
    main()
