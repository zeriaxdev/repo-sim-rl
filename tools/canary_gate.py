#!/usr/bin/env python3
"""Reference canary safety gate + stop monitor (#5).

Pure-Python reference logic for the live bot canary (C# must implement the same
checks; this repo never controls or promotes the live bot). Default off; the
live action is always computed first and used unless every check passes; any
exception/NaN/schema error latches off until manual re-enable.

Usage:
  python tools/canary_gate.py --enable /path/to/enable.json --sha <sha256> --enemy trudge
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import random
import sys
import time
from pathlib import Path

ACTIONS = {"CONTINUE", "CROUCH_FREEZE", "MOVE_TO_COVER", "FLEE", "GRAB_THROW"}


def parse_expiry(value):
    if not value or not isinstance(value, str):
        return None
    try:
        s = value.replace("Z", "+00:00")
        d = dt.datetime.fromisoformat(s)
        if d.tzinfo is None:
            d = d.replace(tzinfo=dt.timezone.utc)
        return d.timestamp()
    except Exception:
        return None


class CanaryGate:
    def __init__(self, enable_path=None, kill_path=None, max_feature_age_ms=200.0,
                 max_inference_ms=5.0, now_fn=None):
        self.enable_path = Path(enable_path).expanduser() if enable_path else None
        self.kill_path = Path(kill_path).expanduser() if kill_path else None
        self.max_feature_age_ms = float(max_feature_age_ms)
        self.max_inference_ms = float(max_inference_ms)
        self.now_fn = now_fn or time.time
        self.latched_off = False
        self.latch_reason = None
        self.last_reason = "disabled"

    def latch_off(self, reason):
        self.latched_off = True
        self.latch_reason = str(reason)

    def reset_latch(self):
        self.latched_off = False
        self.latch_reason = None

    def check_enable(self, candidate_sha256=None, enemy=None):
        """Return (ok, reason, config). Missing/invalid/expired/kill -> off."""
        if self.kill_path and self.kill_path.exists():
            return False, "kill_file_present", None
        if self.enable_path is None or not self.enable_path.exists():
            return False, "enable_file_missing", None
        try:
            cfg = json.loads(self.enable_path.read_text())
        except Exception:
            return False, "enable_file_invalid", None
        if not isinstance(cfg, dict) or cfg.get("enabled") is not True:
            return False, "disabled", None
        sha = cfg.get("candidate_sha256")
        if not isinstance(sha, str) or not sha:
            return False, "missing_candidate_sha", None
        enemy_cfg = cfg.get("enemy")
        if not isinstance(enemy_cfg, str) or not enemy_cfg:
            return False, "missing_enemy", None
        exp_ts = parse_expiry(cfg.get("expires_at"))
        if exp_ts is None:
            return False, "missing_or_invalid_expiry", None
        if self.now_fn() >= exp_ts:
            return False, "expired", None
        if candidate_sha256 is not None and sha != candidate_sha256:
            return False, "sha_mismatch", None
        if enemy is not None and enemy_cfg != enemy:
            return False, "enemy_not_enabled", None
        return True, "ok", cfg

    def decide(self, live_action, candidate_action, candidate_sha256, enemy,
               threat_count, feature_age_ms, inference_ms, features_finite=True,
               schema_ok=True, exception=None):
        """Always return a decision dict; live_action is the warm fallback."""
        if self.latched_off:
            self.last_reason = f"latched_off:{self.latch_reason}"
            return {"action": live_action, "source": "live", "reason": self.last_reason}
        if exception is not None:
            self.latch_off(f"exception:{exception}")
            self.last_reason = f"latched_off:{self.latch_reason}"
            return {"action": live_action, "source": "live", "reason": self.last_reason}
        if not schema_ok:
            self.latch_off("schema_mismatch")
            self.last_reason = f"latched_off:{self.latch_reason}"
            return {"action": live_action, "source": "live", "reason": self.last_reason}
        if not features_finite:
            self.latch_off("non_finite_features")
            self.last_reason = f"latched_off:{self.latch_reason}"
            return {"action": live_action, "source": "live", "reason": self.last_reason}
        if live_action not in ACTIONS:
            self.last_reason = "invalid_live_action"
            return {"action": "CONTINUE", "source": "live", "reason": self.last_reason}
        ok, reason, _cfg = self.check_enable(candidate_sha256, enemy)
        if not ok:
            self.last_reason = reason
            return {"action": live_action, "source": "live", "reason": reason}
        if candidate_action not in ACTIONS:
            self.last_reason = "invalid_candidate_action"
            return {"action": live_action, "source": "live", "reason": self.last_reason}
        if not isinstance(threat_count, (int, float)) or int(threat_count) != 1:
            self.last_reason = "not_exactly_one_threat"
            return {"action": live_action, "source": "live", "reason": self.last_reason}
        if not isinstance(feature_age_ms, (int, float)) or not math.isfinite(float(feature_age_ms)) or feature_age_ms > self.max_feature_age_ms:
            self.last_reason = "feature_age_exceeded"
            return {"action": live_action, "source": "live", "reason": self.last_reason}
        if not isinstance(inference_ms, (int, float)) or not math.isfinite(float(inference_ms)) or inference_ms > self.max_inference_ms:
            self.last_reason = "inference_latency_exceeded"
            return {"action": live_action, "source": "live", "reason": self.last_reason}
        self.last_reason = "ok"
        return {"action": candidate_action, "source": "candidate", "reason": "ok"}


class CanaryMonitor:
    """Randomized per-round arms + executable stop rules (alarm for human review)."""

    def __init__(self, seed=0):
        self.rng = random.Random(seed)
        self.rounds = []
        self.candidate_values = []
        self.live_values = []
        self.candidate_rounds = 0
        self.candidate_deaths = 0
        self.live_rounds = 0
        self.live_deaths = 0
        self.paused = False
        self.pause_reason = None

    def assign_arm(self):
        return "candidate" if self.rng.randrange(2) == 0 else "live"

    def record_round(self, arm, delivered_value, died, extracted=False):
        rec = {"arm": arm, "delivered_value": float(delivered_value),
               "died": bool(died), "extracted": bool(extracted)}
        self.rounds.append(rec)
        if arm == "candidate":
            self.candidate_rounds += 1
            self.candidate_values.append(rec["delivered_value"])
            self.candidate_deaths += 1 if died else 0
        elif arm == "live":
            self.live_rounds += 1
            self.live_values.append(rec["delivered_value"])
            self.live_deaths += 1 if died else 0
        paused, reason = self.check_stop()
        if paused and not self.paused:
            self.paused = True
            self.pause_reason = reason
        return self.status()

    def check_stop(self):
        if self.candidate_deaths >= 2 and self.candidate_rounds <= 10:
            return True, "2 candidate-controlled deaths in first 10 candidate rounds"
        if self.candidate_rounds >= 20 and self.live_rounds >= 20:
            cm = sum(self.candidate_values) / len(self.candidate_values)
            lm = sum(self.live_values) / len(self.live_values)
            if lm > 0 and cm < 0.8 * lm:
                return True, "candidate value >=20% lower after 20 rounds per arm"
        return False, "ok"

    def status(self):
        return {
            "paused": self.paused,
            "pause_reason": self.pause_reason,
            "candidate_rounds": self.candidate_rounds,
            "candidate_deaths": self.candidate_deaths,
            "live_rounds": self.live_rounds,
            "live_deaths": self.live_deaths,
            "candidate_mean_value": round(sum(self.candidate_values) / len(self.candidate_values), 2) if self.candidate_values else None,
            "live_mean_value": round(sum(self.live_values) / len(self.live_values), 2) if self.live_values else None,
        }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--enable", default=None, help="path to canary enable JSON")
    ap.add_argument("--sha", default=None, help="candidate policy sha256")
    ap.add_argument("--enemy", default=None, help="canary enemy type")
    ap.add_argument("--kill", default=None, help="kill switch sentinel path")
    args = ap.parse_args()
    gate = CanaryGate(args.enable, args.kill)
    ok, reason, cfg = gate.check_enable(args.sha, args.enemy)
    print(json.dumps({"enabled_for_this_decision": ok, "reason": reason,
                      "config": cfg}, indent=2))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
