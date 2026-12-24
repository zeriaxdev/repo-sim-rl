# Simulator shadow-mode replay report

Generated: 2026-12-24T10:16:10+02:00

- Candidate: `/Users/zeriax/src/repo-sim-rl/data/candidates/server_v7_best_b993e594.json` (sha `b993e594e6ad17f1…`)
- Live baseline simulated: `/Users/zeriax/src/repo-sim-rl/data/decision_policy.json` (BC + mechanics veto; sha `610b55ff1f4b6fdc…`)
- Seeds 500000+ · 1 episode/scenario · 9 episodes · 188 decisions (188 logged) · 0.11s

## Agreement and recompute

- Agreement with live BC final action: **83.5%** (188 decisions)
- Risky candidate CONTINUE when live defended: **0**
- Python recompute from logged features+mask: checked 188, matched 188, mismatched 0, max logit err 2.72e-06

| Enemy | Decisions | Agreement | Top disagreements (live -> candidate) |
|---|---:|---:|---|
| snatcher | 136 | 99.3% | MOVE_TO_COVER->FLEE x1 |
| huntsman | 48 | 37.5% | MOVE_TO_COVER->FLEE x22, CONTINUE->MOVE_TO_COVER x8 |
| robe | 2 | 100.0% | none |
| trudge | 2 | 100.0% | none |

Canary ordering suggestion (heuristic, not promotion): **snatcher**.

## Notes

- Shadow simulation follows the live BC policy (+ veto) while evaluating the candidate on the same features; candidate actions are logged only.
- This validates shadow logging/recompute in simulation. The live bot shadow logger (repo-telemetry) is still required for real shadow mode.
- Agreement is with the current live BC policy, not a live production baseline; canary suggestion is a heuristic ordering only.
