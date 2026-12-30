#!/usr/bin/env python3
"""Build a shadow/canary manifest for a candidate policy (#5).

This NEVER promotes or copies anything into the live bot. It validates a
candidate against the simulator schema/features/options and the live C# gate,
hashes it, and emits a manifest + disabled canary-enable template for human
review. Use --require-ready in CI to fail until the live C# adapter matches.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import live_parity as LP  # noqa: E402
import sim_repo as S  # noqa: E402

DEFAULT_POLICY = LP.DEFAULT_POLICY
DEFAULT_OUT = ROOT / "docs" / "shadow_candidate_manifest.json"


def build_manifest(policy_path, canary_enemy=None, expires_at=None, cs_file=LP.DEFAULT_CS):
    policy_path = Path(policy_path).expanduser()
    if not policy_path.exists():
        raise FileNotFoundError(f"candidate policy not found: {policy_path}")
    raw = policy_path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    doc = json.loads(raw.decode("utf-8"))
    reasons = []
    schema_ok = doc.get("schema") == "repo.decision_option_policy.v2"
    if not schema_ok:
        reasons.append(f"policy schema {doc.get('schema')} != repo.decision_option_policy.v2")
    feat_count = doc.get("feature_count") or len(doc.get("mean") or [])
    if feat_count != S.N_FEATURES:
        reasons.append(f"feature_count {feat_count} != simulator {S.N_FEATURES}")
    if doc.get("feature_schema_version") != S.FEATURE_SCHEMA_VERSION:
        reasons.append(f"feature_schema_version {doc.get('feature_schema_version')} != {S.FEATURE_SCHEMA_VERSION}")
    feats = doc.get("features") or []
    if feats and list(feats) != list(S.FEATURE_NAMES):
        reasons.append("feature names/order differ from sim_repo.FEATURE_NAMES")
    opts = doc.get("options") or []
    if list(opts) != list(S.policy_options(int(doc.get("mask_version", 12)))):
        reasons.append("options differ from sim_repo.OPTIONS")
    elif len(opts) != S.N_BASE_OPTIONS:
        reasons.append(f"live C# bot knows {S.N_BASE_OPTIONS} options, candidate has {len(opts)}")
    cs = LP.check_schema(policy_path, cs_file)
    if not cs.get("accepted_by_live_cs"):
        reasons.extend(cs.get("reasons") or ["live C# schema gate rejected candidate"])
    eligible = not reasons
    return {
        "schema": "repo.shadow_candidate_manifest.v1",
        "created_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "policy_path": str(policy_path),
        "policy_sha256": sha,
        "policy_schema": doc.get("schema"),
        "feature_schema_version": doc.get("feature_schema_version"),
        "feature_count": feat_count,
        "options": list(opts) if opts else list(S.OPTIONS),
        "live_cs_gate": cs,
        "eligible_for_shadow": eligible,
        "reasons": reasons,
        "promotion": {
            "automatic": False,
            "requires_human_review": True,
            "note": "Manifest only; never copy into live decision_policy.json automatically.",
        },
        "shadow": {
            "log_path": "~/src/repo-telemetry/data/bot_shadow_decisions.jsonl",
            "log_schema_doc": "docs/PROMOTION_GATE.md#2-shadow-mode-no-control",
            "fixture_file": "docs/feature_parity_v12_candidate.json",
        },
        "canary_template": {
            "enabled": False,
            "candidate_sha256": sha,
            "enemy": canary_enemy,
            "expires_at": expires_at,
            "kill_file": "~/Library/Application Support/metalport/repo-bot/shadow_canary_disable",
            "note": "Default off. Enable file must match SHA/enemy/expiry; lapse or error falls back to live action.",
        },
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--policy", default=str(DEFAULT_POLICY))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--canary-enemy", default=None)
    ap.add_argument("--expires-at", default=None)
    ap.add_argument("--cs-file", default=str(LP.DEFAULT_CS))
    ap.add_argument("--require-ready", action="store_true", help="exit 1 unless shadow-eligible")
    args = ap.parse_args()
    try:
        manifest = build_manifest(args.policy, args.canary_enemy, args.expires_at, args.cs_file)
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(2)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, indent=2))
    print(f"wrote {out}")
    print(f"candidate sha256={manifest['policy_sha256'][:16]}… eligible_for_shadow={manifest['eligible_for_shadow']}")
    if manifest["reasons"]:
        print("reasons: " + "; ".join(manifest["reasons"]))
    if args.require_ready and not manifest["eligible_for_shadow"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
