#!/usr/bin/env python3
"""Paired held-out gate evaluation: candidate vs BC vs RulesPolicy (#5).

Runs the same held-out seed schedule (default base 500000+) through candidate,
BC and hand-coded rules, computes paired differences with bootstrap 95% CIs,
and applies live_parity.gate_decision() (which fails closed below 1000 paired
episodes/scenario, missing held-out maps, parity, or shadow review).

Usage:
  python tools/gate_eval.py --candidate /tmp/candidate.json --episodes 20 --write
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import random
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import live_parity as LP  # noqa: E402
import sim_repo as S  # noqa: E402
import train_rl_sim as T  # noqa: E402

DEFAULT_BC = ROOT / "data" / "decision_policy.json"
DEFAULT_CANDIDATE = ROOT / "data" / "rl_runs" / "server_v7" / "best_policy.json"


class RulesAdapter:
    """Fresh RulesPolicy exposed through the choose() interface (use_veto=False)."""

    def __init__(self):
        self.inner = S.RulesPolicy()

    def choose(self, f, enemy, state, env, dist):
        return int(self.inner.act(state, enemy, env)), "rules"


def make_policy(spec):
    if spec == "rules":
        return lambda: RulesAdapter()
    path = Path(spec)
    pol = T.RLPolicy(path=path)
    pol.sample_mode = False
    return lambda: pol


def run_policy_episodes(spec, scenarios, episodes, seed_base, max_t=75.0):
    factory = make_policy(spec)
    out = {}
    for idx, (name, scen) in enumerate(scenarios):
        rows = []
        for i in range(max(1, episodes)):
            seed = seed_base + i * 131 + 37 * idx
            pol = factory()
            r = S.run_episode(seed, S.SCENARIOS[name], pol, use_veto=False, max_t=max_t)
            rows.append({
                "seed": seed,
                "survival": 1.0 if r.get("alive") else 0.0,
                "delivered": 1.0 if r.get("delivered", 0.0) > 0 else 0.0,
                "delivered_value": float(r.get("delivered", 0.0)),
                "reward": float(r.get("reward", -1.0)),
                "t": float(r.get("t", 0.0)),
                "hp": float(r.get("hp", 0.0)),
            })
        out[name] = rows
    return out


def paired_ci(cand, base, boot=2000, seed=12345):
    diffs = [float(a) - float(b) for a, b in zip(cand, base)]
    if not diffs:
        return {"mean": 0.0, "lo": 0.0, "hi": 0.0}
    rng = random.Random(seed)
    n = len(diffs)
    means = []
    for _ in range(boot):
        s = 0.0
        for _ in range(n):
            s += diffs[rng.randrange(n)]
        means.append(s / n)
    means.sort()
    return {
        "mean": round(statistics.mean(diffs), 4),
        "lo": round(means[int(0.025 * len(means))], 4),
        "hi": round(means[min(len(means) - 1, int(0.975 * len(means)))], 4),
    }


def summarize(rows_by_scenario):
    summary = {}
    for sc, rows in rows_by_scenario.items():
        n = max(1, len(rows))
        summary[sc] = {
            "n": len(rows),
            "survival": round(sum(r["survival"] for r in rows) / n, 4),
            "delivered": round(sum(r["delivered"] for r in rows) / n, 4),
            "delivered_value": round(sum(r["delivered_value"] for r in rows) / n, 2),
            "reward": round(sum(r["reward"] for r in rows) / n, 4),
            "avg_hp": round(sum(r["hp"] for r in rows) / n, 2),
            "avg_t": round(sum(r["t"] for r in rows) / n, 2),
        }
    return summary


def run_paired_eval(candidate, bc=DEFAULT_BC, rules="rules", episodes=20, seed_base=500000, map_dir=None):
    if map_dir:
        S.set_multi_maps_dir(None)  # held-out dump evaluation is single-map
        S.load_latest_real_map(map_dir=map_dir, force=True)
    elif S.os.environ.get("REPO_SIM_MULTI_MAPS_DIR"):
        S.get_map(0)  # initialise multi-dump collection
    _m, meta = S.load_latest_real_map()
    multi_n = len(S.MULTI_MAPS)
    scenarios = list(S.SCENARIOS.items())
    t0 = time.time()
    raw = {
        "candidate": run_policy_episodes(candidate, scenarios, episodes, seed_base),
        "bc": run_policy_episodes(bc, scenarios, episodes, seed_base),
        "rules": run_policy_episodes(rules, scenarios, episodes, seed_base),
    }
    summaries = {k: summarize(v) for k, v in raw.items()}
    per_scenario = {}
    for idx, (sc, _scen) in enumerate(scenarios):
        c_rows, b_rows, r_rows = raw["candidate"][sc], raw["bc"][sc], raw["rules"][sc]
        per_scenario[sc] = {
            "candidate": summaries["candidate"][sc],
            "bc": summaries["bc"][sc],
            "rules": summaries["rules"][sc],
            "cand_minus_bc_reward": paired_ci([r["reward"] for r in c_rows], [r["reward"] for r in b_rows], seed=1000 + idx),
            "cand_minus_rules_reward": paired_ci([r["reward"] for r in c_rows], [r["reward"] for r in r_rows], seed=2000 + idx),
            "cand_minus_bc_survival": paired_ci([r["survival"] for r in c_rows], [r["survival"] for r in b_rows], seed=3000 + idx),
            "cand_minus_rules_survival": paired_ci([r["survival"] for r in c_rows], [r["survival"] for r in r_rows], seed=4000 + idx),
            "cand_minus_bc_delivered": paired_ci([r["delivered"] for r in c_rows], [r["delivered"] for r in b_rows], seed=5000 + idx),
        }
    gate = LP.gate_decision(
        summaries["candidate"], summaries["bc"], summaries["rules"],
        held_out_maps=False, parity_ok=False, shadow_reviewed=False, min_episodes=1000,
    )
    agg = {}
    for key, base_key in (("bc", "bc"), ("rules", "rules")):
        agg[f"cand_minus_{key}_reward"] = {
            "mean": round(statistics.mean(per_scenario[s][f"cand_minus_{key}_reward"]["mean"] for s in per_scenario), 4),
            "scenarios_candidate_better": sum(1 for s in per_scenario if per_scenario[s][f"cand_minus_{key}_reward"]["mean"] > 0),
        }
        agg[f"cand_minus_{key}_survival"] = {
            "mean": round(statistics.mean(per_scenario[s][f"cand_minus_{key}_survival"]["mean"] for s in per_scenario), 4),
            "worst_scenario": round(min(per_scenario[s][f"cand_minus_{key}_survival"]["mean"] for s in per_scenario), 4),
        }

    def sha(p):
        p = Path(p)
        return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None

    return {
        "schema": "repo.gate_eval_report.v1",
        "generated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "candidate": str(candidate),
        "candidate_sha256": sha(candidate),
        "bc": str(bc),
        "bc_sha256": sha(bc),
        "rules": "RulesPolicy",
        "seed_base": seed_base,
        "map_source": f"multi:{multi_n} dumps" if multi_n > 1 and not map_dir else str(meta.get("source") or ""),
        "map_level": str(meta.get("level") or ""),
        "map_dir": str(map_dir) if map_dir else None,
        "multi_maps": multi_n if not map_dir else 0,
        "map_loot_starts": (sum(len(getattr(mm, "real_loot_starts", []) or []) for mm in S.MULTI_MAPS)
                            if multi_n > 1 and not map_dir
                            else len(getattr(S.load_latest_real_map()[0], "real_loot_starts", []) or [])),
        "episodes_per_scenario": episodes,
        "episodes_total": episodes * len(scenarios) * 3,
        "elapsed_s": round(time.time() - t0, 2),
        "per_scenario": per_scenario,
        "aggregate": agg,
        "gate": gate,
        "notes": [
            "Paired seeds are identical across candidate, BC and rules for every scenario.",
            "Gate requires 1000 paired episodes/scenario, 5+ held-out maps, live-log parity and shadow review; a pilot below that always fails closed.",
            "Bootstrap CIs resample per-episode paired differences (2000 resamples, fixed RNG seed).",
        ],
    }


def report_markdown(rep):
    lines = [
        "# Gate evaluation report (paired held-out seeds, pilot)", "",
        f"Generated: {rep['generated_at']}", "",
        f"- Candidate: `{rep['candidate']}` (sha256 `{(rep.get('candidate_sha256') or '')[:16]}…`)",
        f"- BC baseline: `{rep['bc']}` · Rules baseline: RulesPolicy",
        f"- Map dump: `{rep.get('map_source') or 'default'}` · level `{rep.get('map_level') or '?'}` · loot starts {rep.get('map_loot_starts', '?')}",
        f"- Held-out seed base: **{rep['seed_base']}+** · **{rep['episodes_per_scenario']}** episodes/scenario · {rep['episodes_total']} total episodes · {rep['elapsed_s']}s", "",
        "| Scenario | Cand S/D/R | BC S/D/R | Rules S/D/R | ΔReward vs BC [95% CI] | ΔReward vs Rules [95% CI] | ΔSurv vs BC [95% CI] |",
        "|---|---|---|---|---|---|---|",
    ]
    for sc, d in rep["per_scenario"].items():
        c, b, r = d["candidate"], d["bc"], d["rules"]
        drb, drr, dsb = d["cand_minus_bc_reward"], d["cand_minus_rules_reward"], d["cand_minus_bc_survival"]
        lines.append(
            f"| {sc} | {c['survival']:.2f}/{c['delivered']:.2f}/{c['reward']:+.3f} | "
            f"{b['survival']:.2f}/{b['delivered']:.2f}/{b['reward']:+.3f} | "
            f"{r['survival']:.2f}/{r['delivered']:.2f}/{r['reward']:+.3f} | "
            f"{drb['mean']:+.3f} [{drb['lo']:+.3f}, {drb['hi']:+.3f}] | "
            f"{drr['mean']:+.3f} [{drr['lo']:+.3f}, {drr['hi']:+.3f}] | "
            f"{dsb['mean']:+.3f} [{dsb['lo']:+.3f}, {dsb['hi']:+.3f}] |"
        )
    lines += ["", "## Aggregate", ""]
    for k, v in rep["aggregate"].items():
        lines.append(f"- {k}: {v}")
    lines += ["", "## Gate decision", "", f"**Pass: {'YES' if rep['gate']['pass'] else 'NO'}**", ""]
    for c in rep["gate"]["checks"]:
        lines.append(f"- {'PASS' if c['pass'] else 'FAIL'} · {c['name']}: {c['detail']}")
    lines += ["", "## Notes", ""] + [f"- {n}" for n in rep["notes"]] + [""]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidate", default=str(DEFAULT_CANDIDATE))
    ap.add_argument("--bc", default=str(DEFAULT_BC))
    ap.add_argument("--episodes", type=int, default=20)
    ap.add_argument("--seed-base", type=int, default=500000)
    ap.add_argument("--map-dir", default=None, help="optional map-dump directory for held-out dump evaluation")
    ap.add_argument("--out-prefix", default="gate_eval", help="output prefix under docs/ when --write")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    cand = Path(args.candidate)
    if not cand.exists():
        print(f"error: candidate not found: {cand}", file=sys.stderr)
        sys.exit(2)
    rep = run_paired_eval(cand, args.bc, "rules", args.episodes, args.seed_base, map_dir=args.map_dir)
    md = report_markdown(rep)
    if args.write:
        docs = ROOT / "docs"
        md_path = docs / f"{args.out_prefix}_report.md"
        js_path = docs / f"{args.out_prefix}_report.json"
        md_path.write_text(md)
        js_path.write_text(json.dumps(rep, indent=2))
        print(f"wrote {md_path} and {js_path}")
    print(json.dumps(rep, indent=2) if args.json else md)


if __name__ == "__main__":
    main()
