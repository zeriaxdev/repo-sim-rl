#!/usr/bin/env python3
"""Simulator shadow-mode replay: run live baseline policy while evaluating the
candidate policy in shadow, emit shadow NDJSON in the live-log schema, and
analyze it with tools/live_parity.py (recompute + disagreement stats) (#5).

This validates the shadow logging/recompute pipeline end-to-end before the live
bot logger exists. Nothing here controls or promotes the live bot.

Usage:
  python tools/shadow_sim.py --episodes 1 --write
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import live_parity as LP  # noqa: E402
import sim_repo as S  # noqa: E402
import train_rl_sim as T  # noqa: E402

LIVE_POLICY = ROOT / "data" / "decision_policy.json"
SCRATCH = Path("/tmp")

SCENARIOS_DEFAULT = ["trudge", "robe", "headman", "huntsman", "snatcher",
                     "cleanup", "mixed", "hard_mix", "actual_map_roster"]


def latest_candidate():
    cands = sorted((ROOT / "data" / "candidates").glob("*.json"), key=lambda p: p.stat().st_mtime)
    return cands[-1] if cands else LIVE_POLICY


def sha256(path):
    p = Path(path)
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None


def run_shadow_sim(candidate_path=None, live_path=LIVE_POLICY, scenarios=None,
                   episodes=1, seed_base=500000, max_records=300, max_t=90.0):
    import numpy as np
    candidate_path = Path(candidate_path or latest_candidate())
    live_path = Path(live_path)
    candidate = T.RLPolicy(path=candidate_path)
    candidate.mask_version = S.policy_mask_version(candidate_path)
    candidate.sample_mode = False
    live = S.NeuralPolicy(path=live_path)
    cand_sha, live_sha = sha256(candidate_path), sha256(live_path)
    scenarios = list(scenarios or SCENARIOS_DEFAULT)
    records = []
    decisions = 0

    class ShadowWrapper:
        def __init__(self, scenario, seed, idx):
            self.encounter_id = f"{scenario}-{seed}-{idx}"

        def choose(self, f, enemy, state, env, dist):
            nonlocal decisions
            decisions += 1
            mask = candidate._mask_for(enemy, state, env, dist)
            x = (np.asarray(f, dtype=np.float64) - candidate.mean) / candidate.std
            _h, logits = candidate._net(x, candidate.params())
            _h2, probs = candidate._probs(x, mask)
            cand_raw = int(np.argmax(logits))
            cand = int(np.argmax(probs))
            lp = live.probs(np.asarray(f, dtype=np.float32))
            live_raw = int(np.argmax(lp))
            live_final, why = S.veto(live_raw, enemy, state, env, dist)
            if len(records) < max_records:
                sec = env.get("second")
                records.append({
                    "log_version": 1,
                    "session": "shadow-sim",
                    "round": self.encounter_id,
                    "map": "maps/desert.json",
                    "encounter_id": self.encounter_id,
                    "decision_id": decisions,
                    "t_mono": round(float(env.get("t", 0.0)), 2),
                    "game_version": "sim-v7",
                    "policy_sha256": cand_sha,
                    "feature_schema_version": S.FEATURE_SCHEMA_VERSION,
                    "live_policy_sha256": live_sha,
                    "features": [round(float(v), 6) for v in f],
                    "mask": [bool(v) for v in mask[:len(S.policy_options(candidate.mask_version))]],
                    "primary_id": enemy.get("type"),
                    "second_id": sec.get("type") if isinstance(sec, dict) else None,
                    "feature_age_ms": 0,
                    "logits": [round(float(v), 6) for v in logits],
                    "probs": [round(float(v), 8) for v in probs],
                    "candidate_raw": S.OPTIONS[cand_raw],
                    "candidate_masked": S.OPTIONS[cand],
                    "candidate": S.OPTIONS[cand],
                    "live_raw": S.OPTIONS[live_raw],
                    "live_final": S.OPTIONS[live_final],
                    "live": S.OPTIONS[live_final],
                    "veto_reason": why,
                    "latency_us": 0,
                    "error": None,
                    "enemy": enemy.get("type"),
                })
            return live_final, "shadow_live"

    t0 = time.time()
    results = []
    for idx, sc in enumerate(scenarios):
        if sc not in S.SCENARIOS:
            continue
        for i in range(max(1, episodes)):
            seed = seed_base + i * 131 + 37 * idx
            w = ShadowWrapper(sc, seed, i)
            r = S.run_episode(seed, S.SCENARIOS[sc], w, use_veto=False, max_t=max_t)
            results.append({"scenario": sc, "seed": seed, "alive": bool(r["alive"]),
                            "delivered": float(r["delivered"]), "reward": round(float(r["reward"]), 3),
                            "t": round(float(r["t"]), 1)})
    return {
        "candidate_path": str(candidate_path),
        "candidate_sha256": cand_sha,
        "live_policy_path": str(live_path),
        "live_policy_sha256": live_sha,
        "scenarios": scenarios,
        "episodes_per_scenario": episodes,
        "seed_base": seed_base,
        "total_decisions": decisions,
        "records_written": len(records),
        "elapsed_s": round(time.time() - t0, 2),
        "episode_results": results,
        "records": records,
    }


def build_report(sim_result, log_path, analysis):
    by_enemy = analysis.get("by_enemy") or {}
    rows = []
    for enemy, st in sorted(by_enemy.items(), key=lambda kv: -kv[1]["total"]):
        top = ", ".join(f"{d['pair']} x{d['count']}" for d in st["top_disagreements"]) or "none"
        rows.append((enemy, st["total"], st["agreement_rate"], top))
    # Simple canary ordering suggestion: most decisions with zero risky CONTINUE first.
    suggestions = [
        e for e, st in sorted(by_enemy.items(), key=lambda kv: (-kv[1]["total"], kv[1]["agreement_rate"]))
        if st["total"] >= 5
    ]
    rec = None
    if suggestions:
        rec = next((e for e in suggestions if by_enemy[e]["agreement_rate"] >= 0.5), suggestions[0])
    doc = {
        "schema": "repo.shadow_sim_report.v1",
        "generated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "candidate_path": sim_result["candidate_path"],
        "candidate_sha256": sim_result["candidate_sha256"],
        "live_policy_path": sim_result["live_policy_path"],
        "live_policy_sha256": sim_result["live_policy_sha256"],
        "seed_base": sim_result["seed_base"],
        "episodes_per_scenario": sim_result["episodes_per_scenario"],
        "total_decisions": sim_result["total_decisions"],
        "records_written": sim_result["records_written"],
        "elapsed_s": sim_result["elapsed_s"],
        "log_path": str(log_path),
        "analysis": analysis,
        "by_enemy": by_enemy,
        "canary_suggestion": rec,
        "episode_results": sim_result["episode_results"],
        "notes": [
            "Shadow simulation follows the live BC policy (+ veto) while evaluating the candidate on the same features; candidate actions are logged only.",
            "This validates shadow logging/recompute in simulation. The live bot shadow logger (repo-telemetry) is still required for real shadow mode.",
            "Agreement is with the current live BC policy, not a live production baseline; canary suggestion is a heuristic ordering only.",
        ],
    }
    lines = ["# Simulator shadow-mode replay report", "",
             f"Generated: {doc['generated_at']}", "",
             f"- Candidate: `{doc['candidate_path']}` (sha `{(doc['candidate_sha256'] or '')[:16]}…`)",
             f"- Live baseline simulated: `{doc['live_policy_path']}` (BC + mechanics veto; sha `{(doc['live_policy_sha256'] or '')[:16]}…`)",
             f"- Seeds {doc['seed_base']}+ · {doc['episodes_per_scenario']} episode/scenario · {len(doc['episode_results'])} episodes · {doc['total_decisions']} decisions ({doc['records_written']} logged) · {doc['elapsed_s']}s", ""]
    if analysis.get("available"):
        rc = analysis.get("recompute") or {}
        lines += [
            "## Agreement and recompute", "",
            f"- Agreement with live BC final action: **{analysis['agreement_rate'] * 100:.1f}%** ({analysis['total']} decisions)",
            f"- Risky candidate CONTINUE when live defended: **{analysis['risky_continue']}**",
            f"- Python recompute from logged features+mask: checked {rc.get('checked', 0)}, matched {rc.get('matched', 0)}, mismatched {rc.get('mismatched', 0)}, max logit err {rc.get('max_logit_err', 0)}", "",
            "| Enemy | Decisions | Agreement | Top disagreements (live -> candidate) |",
            "|---|---:|---:|---|",
        ]
        for enemy, total, agr, top in rows:
            lines.append(f"| {enemy} | {total} | {agr * 100:.1f}% | {top} |")
        lines += ["", f"Canary ordering suggestion (heuristic, not promotion): **{rec or 'none'}**.", ""]
    else:
        lines += ["## Agreement and recompute", "", f"- Unavailable: {analysis.get('reason', 'no analysis')}", ""]
    lines += ["## Notes", ""] + [f"- {n}" for n in doc["notes"]] + [""]
    return doc, "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidate", default=None)
    ap.add_argument("--live-policy", default=str(LIVE_POLICY))
    ap.add_argument("--episodes", type=int, default=1)
    ap.add_argument("--seed-base", type=int, default=500000)
    ap.add_argument("--max-records", type=int, default=300)
    ap.add_argument("--scenarios", default=",".join(SCENARIOS_DEFAULT))
    ap.add_argument("--log", default=str(SCRATCH / "shadow_sim_decisions.jsonl"))
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    scenarios = [s.strip() for s in args.scenarios.split(",") if s.strip()]
    res = run_shadow_sim(args.candidate, args.live_policy, scenarios, args.episodes,
                         args.seed_base, args.max_records)
    log_path = Path(args.log)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text("\n".join(json.dumps(r) for r in res["records"]) + ("\n" if res["records"] else ""))
    import train_rl_sim as T2
    cand_for_recompute = Path(res["candidate_path"])
    pol = T2.RLPolicy(path=cand_for_recompute) if cand_for_recompute.exists() else None
    analysis = LP.analyze_shadow_log(log_path, pol)
    doc, md = build_report(res, log_path, analysis)
    if args.write:
        docs = ROOT / "docs"
        (docs / "shadow_sim_report.md").write_text(md)
        (docs / "shadow_sim_report.json").write_text(json.dumps(doc, indent=2))
        sample = docs / "shadow_sim_sample.jsonl"
        sample.write_text("\n".join(json.dumps(r) for r in res["records"][:20]) + ("\n" if res["records"] else ""))
        print(f"wrote {docs / 'shadow_sim_report.md'}, .json and shadow_sim_sample.jsonl ({len(res['records'])} records; log {log_path})")
    print(json.dumps(doc, indent=2) if args.json else md)


if __name__ == "__main__":
    main()
