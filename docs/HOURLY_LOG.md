# Hourly RepoSim check-in log

## 2026-12-24 04:15 EET (first hourly entry)

### Live metrics at 04:15 EET
- Status updated: `2026-12-24T02:14:57` UTC · run `/app/repo-sim-rl/data/rl_runs/server_v6` · **eval_version 6** · worker online, showcase online, **0 restarts**
- Episodes **4,032** · batches **63** · elapsed 490.5s · train reward EMA **+0.6548**
- Base BC eval **+0.6539** → batch 25 **+0.7310** → batch 50 **+0.8709** (best/last **+0.8709**). Held-out test pending (first due eval round 5, batch ~200).
- Validation per scenario (survival / delivery / reward / avg HP):
  - trudge 0.80 / 0.70 / +0.916 / 80.0
  - robe 0.65 / 0.65 / +0.515 / 65.0
  - headman 0.90 / 0.75 / +1.213 / 87.5
  - huntsman 0.75 / 0.75 / +0.910 / 72.0
  - snatcher 1.00 / 0.75 / +1.413 / 100.0
  - gnomes 1.00 / 1.00 / +1.864 / 85.5
  - cleanup 0.65 / 0.60 / +0.398 / 61.0
  - mixed 0.70 / 0.55 / +0.372 / 58.5
  - hard_mix 0.70 / 0.40 / +0.084 / 67.5
  - actual_map_roster 0.80 / 0.75 / +1.024 / 80.0
- Held-out test: pending (`test_eval_mean: null`).
- Showcase: episode 100, scenario actual_map_roster, t=13.8s, pos (12.95, 57.15), extraction distance 34.4m, hp 100, carrying, option MOVE_TO_COVER; 2 enemies (bella, headman) roaming. Bot is visibly traversing the map on the v6 task.

### Comparison vs previous entry
- No previous hourly entry exists (first check-in). Compared with the v6 deploy baseline (base +0.6539, 64 eps/1 batch): **+0.217** validation reward over 63 batches. v5 scores (+1.7795 best) are **not comparable** — v6 changed the task to real-valuable starts with 18–75m routes. No regression in worker/showcase health.

### Worker health
- Worker and showcase both running, 0 restarts, no supervisor errors.

### Roadmap progress — consultation #5 (live-log parity + shadow/canary gate)
- Added `tools/live_parity.py`, `tools/test_parity.py`, `docs/PROMOTION_GATE.md`, generated `docs/parity_report.md` + `.json`.
- Parity replay compares real human encounter episodes from `repo-telemetry/data/human_enemy_episodes.json` against deterministic simulator samples: speed, crouch/sprint/stop fractions, damaged rate, min distance. Only Headman has ≥20 human encounters (29); Robe/Huntsman/Trudge/Cleanup/Gnome are marked `INSUFFICIENT` (1–11 each). Current Headman gap: human speed 0.79 vs sim 2.09 m/s, human crouch 0.86 vs sim 0.00, min dist 6.1 vs 17.1m — diagnostic only (human snippets average ~4s vs full v7 route episodes; needs 10Hz position-track replay).
- Shadow analyzer parses candidate-vs-live NDJSON (None-safe numeric action 0, agreement by enemy, risky candidate CONTINUE); log not yet collected live (`bot_shadow_decisions.jsonl` absent).
- Schema gate: live C# `NeuralDecision.cs` accepts only `repo.decision_option_policy.v1` with `FeatureCount=28`; v6/v7 candidates are schema v2 with 44 features — promotion blocked until a matched C# adapter is ported.
- `gate_decision()` fails closed on scenario-set mismatch, missing/non-numeric metrics, n<1000 episodes/scenario, survival drop >2pts vs BC or rules, delivered rate/reward not beating both, plus held-out-map/parity/shadow flags.
- Claude Opus 5.6 read-only review (subscription, no budget flag; prompt/response verbatim in `CLAUDE_CONSULTATIONS.md` Consultation #3). It flagged stale player speed, shadow action-0 parsing, weak gate checks, missing canary enable/stop rules, and C# port requirements. Fixed stale speed + parser + gate in this run; expanded `docs/PROMOTION_GATE.md` with shadow schema, 1000 paired seeds / 5+ held-out maps, enable-file SHA/expiry kill switch, warm fallback, latch-off, randomized rounds and stop rules.

### v7 speed fix + deploy
- Fixed `tools/sim_repo.py`: per-tick `speed = displacement/dt` after player movement (previously stale after CROUCH_FREEZE/loot recovery, corrupting feature 19 and enemy `player_speed`). Added `test_v7_speed_is_not_stale_while_crouching`.
- Bumped `EVAL_VERSION=7`, fresh `server_v7` (server.py default, sim_live path), v7 protocol in generator/experiments library; v6 history preserved.
- Tests: `test_sim.py` all pass (13 real valuable starts; 22/60 dropped-loot recovery; PPO/shaping/checkpoint resume), `test_parity.py` 5/5, `test_web.py` 4/4, `test_web_js.mjs` pass, v7 smoke base +0.886.
- Commit **`29d96c6`** pushed to `master`; DollarDeploy build+deploy completed.
- Live verification: worker true / showcase true / 0 restarts; run `server_v7`, eval_version **7**, base eval **+0.6983**, 64 episodes/1 batch at first status; showcase ep 9 hard_mix t=24.1s at extraction 2.0m (full-map run). Experiments data refreshed for v7 and second build deployed.

### Next action
- Let v7 train; watch validation curve and first held-out test (eval round 5) — compare against v7 base +0.698, not v6/v5.
- Next #5 work (outside this repo, do not touch live bot blindly): port 44-feature schema v2 + exact `veto()` mask/0.35s hold/option execution to C# with golden multi-tick fixtures; add shadow logger in repo-telemetry; collect 10Hz position tracks for real parity replay and a second held-out map for the gate. No candidate promotion until gates pass.
