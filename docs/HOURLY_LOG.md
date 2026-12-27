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


## 2026-12-24 05:15 EET (second hourly entry)

### Live metrics at 05:15 EET
- Status updated `2026-12-24T03:14:47` UTC · run `/app/repo-sim-rl/data/rl_runs/server_v7` · **eval_version 7** · worker online, showcase online, **0 restarts** (both)
- Episodes **24,960** · batches **390** · elapsed 3,218.5s · train reward EMA **+0.6903**
- Base BC **+0.6983** → best validation **+0.9721** (batch 75) · last validation **+0.8925** · held-out test **+0.9280** (batch 375)
- Eval trajectory: 25 .6992 · 50 .8840 · **75 .9721** · 100 .9256 · 125 .9169 (test .9175) · 150 .9506 · 175 .8846 · 200 .9098 · 225 .9212 · 250 .9005 (test .9130) · 275 .8620 · 300 .8550 · 325 .8543 · 350 .8423 · 375 .8925 (test .9280)
- Validation per scenario (survival / delivery / reward / avg HP):
  - trudge 0.80 / 0.75 / +1.013 / 80.0 · robe 0.65 / 0.65 / +0.514 / 65.0 · headman 0.80 / 0.55 / +0.619 / 80.0
  - huntsman 0.90 / 0.70 / +1.068 / 84.0 · snatcher 1.00 / 0.75 / +1.413 / 100.0 · gnomes 1.00 / 1.00 / +1.882 / 89.0
  - cleanup 0.70 / 0.65 / +0.588 / 62.0 · mixed 0.80 / 0.55 / +0.559 / 72.0 · hard_mix 0.75 / 0.40 / +0.172 / 72.5
  - actual_map_roster 0.90 / 0.70 / +1.097 / 90.0
- Held-out test per scenario (batch 375): trudge .95/.75/1.297; robe .85/.85/1.314; headman .90/.70/1.103; huntsman .90/.60/0.892; snatcher 1.0/.70/1.300; gnomes 1.0/1.0/1.886; cleanup .85/.80/1.185; mixed .75/.60/0.601; hard_mix .40/.25/-0.767; actual_map_roster .80/.50/0.469.
- Showcase: ep 562, scenario robe, t=22.3s, pos (12.0, 1.29), extraction distance 22.3m, hp100, carrying, option FLEE, speed 3.0; 1 enemy robe TargetPlayer alerted 4.8m.

### Comparison vs previous hourly entry (04:15 EET)
- Previous entry was v6 (different eval_version, not comparable). Compare v7 within-task: base +0.6983 → best **+0.9721** (+0.274) by batch 75; last validation +0.8925; held-out test now available **+0.9280** (and .9175/.9130 earlier) — generalizes better than latest validation but below best validation peak.
- Plateau/oscillation after batch 75 (val range .842–.951, last .8925); train EMA +0.6548 (v6) → +0.6903 (v7) but different task. Best-checkpoint selection is validation-only at batch 75; test was never used for selection.
- Worker/showcase healthy with 0 restarts; no supervisor errors.

### What changed
- #5 golden fixtures: `tools/feature_parity_fixtures.py` + `docs/feature_parity_fixtures.json` (39 cases, all 8 enemy types, raw inputs + expected 44 features/mask/logits/probs/action under `decision_policy.json`). C# adapter must match within 1e-4 and 100% mask/action.
- Shadow log analysis in `tools/live_parity.py` recomputes logits/probs/action from logged `features`+`mask` when present (checked/matched/mismatched/max-logit-error); report lists fixtures. Shadow log still not collected in live bot.
- Tests: `test_parity.py` 7/7 (new fixtures + shadow recompute mismatch), `test_web.py` 4/4, `test_web_js.mjs`, `test_sim.py` all pass.
- Docs: `docs/PROMOTION_GATE.md` includes fixture command and shadow recompute; `HANDOFF.md` updated. No EVAL_VERSION change (tooling/docs only; live remains server_v7).

### Deploy
- Commit `ba0a60b` pushed to `master`; DollarDeploy rebuild/deploy triggered; live verification: `/`, `/progress` 200, worker online 0 restarts, run `server_v7`, eval_version 7, experiments data refreshed (history 16, v7 snapshot).

### Next action
- Watch v7 validation/test stability (best checkpoint still batch 75; eval noisiness — 20 eps/scenario — supports running a larger held-out check before trusting the +0.972 peak).
- #5 remaining (outside repo-sim-rl/live bot untouched): port 44-feature schema v2 + exact veto mask + 0.35s hold + option execution to C# and validate against `feature_parity_fixtures.json`; add live shadow logger; capture 10Hz position tracks for replay; add held-out map(s) for the gate.

## 2026-12-24 06:15 EET (third hourly entry)

### Live metrics at 06:15 EET
- Status updated `2026-12-24T04:14:53` UTC · run `/app/repo-sim-rl/data/rl_runs/server_v7` · **eval_version 7** · worker online, showcase online, **0 restarts** (both)
- Episodes **52,096** · batches **814** · elapsed 3,435.7s (process resumed across 03:17 deploy) · train reward EMA **+0.7584**
- Base BC **+0.6983** · best validation **+0.9721** (batch 75, unchanged) · last validation **+0.9224** · held-out test **+0.9204** (batch 750)
- Recent eval trajectory: 625 .8703 (test .9210) · 650 .8549 · 675 .9261 · 700 .8881 · 725 .9241 · 750 .9342 (test .9204) · 775 .9372 · 800 .9224
- Validation per scenario (batch 800): trudge .80/.75/+1.013; robe .70/.70/+0.709; headman .85/.60/+0.783; huntsman .80/.75/+1.003; snatcher 1.0/.75/+1.413; gnomes 1.0/1.0/+1.864; cleanup .80/.70/+0.851; mixed .85/.55/+0.638; hard_mix .70/.35/-0.049; actual_map_roster .85/.70/+0.999
- Held-out test per scenario (batch 750): trudge .90/.70/1.133; robe .85/.85/1.314; headman .95/.70/1.190; huntsman .85/.60/0.769; snatcher 1.0/.70/1.300; gnomes 1.0/1.0/1.886; cleanup .80/.80/1.091; mixed .80/.65/0.779; hard_mix .45/.25/-0.710; actual_map_roster .80/.50/0.452
- Showcase: ep 573, headman, t=13.0s, pos (12.5, 37.24), extraction distance 14.9m, hp100, carrying, CONTINUE 3.2 m/s; headman Idle 47.6m away.

### Comparison vs previous hourly entry (05:15 EET)
- Episodes 24,960 → 52,096; batches 390 → 814; train reward EMA +0.6903 → **+0.7584**.
- Best validation unchanged at **+0.9721** (batch 75 peak not beaten in 725 batches). Last validation improved .8925 → **.9224**, but still oscillates ~.84–.94; plateau around .90–.92.
- Held-out test .9280 → **.9204** (within noise; test range .913–.928 across four checks) — generalizes near ~.92, below the optimistic +0.972 validation peak.
- Worker/showcase healthy, 0 restarts; no supervisor errors.

### What changed (#5)
- Golden fixtures now include **4 multi-decision sequences** (20 steps each; hard_mix, mixed, cleanup, huntsman; t/dt + raw inputs + expected 44 features/mask/logits/probs/action) alongside 39 single-state cases across all 8 enemy types: `docs/feature_parity_fixtures.json`.
- Added `tools/shadow_manifest.py`: validates candidate SHA-256, schema/feature names/options against simulator and live C# gate, emits a manifest + **default-off** canary enable template; never promotes; `--require-ready` exits 1 until live C# matches.
- Updated `docs/PROMOTION_GATE.md` and parity report output; `test_parity.py` **8/8**; `test_web.py` 4/4; `test_web_js.mjs` and `test_sim.py` pass.
- No EVAL_VERSION/mechanics change; live remains `server_v7`.

### Deploy
- Commit `9fc79e3` pushed to `master`; DollarDeploy build+deploy triggered; live verification: `/` and `/progress` 200, worker online 0 restarts, run `server_v7`, eval_version 7; experiments data refreshed (history 17, v7 snapshot, episodes 52,480).

### Next action
- v7 validation plateaued ~.90–.92 (best .9721 from batch 75 not reproduced; test ~.92); consider larger validation check or resume from best checkpoint if rollback triggers (current last .9224 within rollback window). 
- #5 remaining (outside repo-sim-rl / live bot untouched): port 44-feature schema v2 + exact veto mask + 0.35 s hold + option execution to C# using multi-tick fixtures; add live shadow logger + enable file; capture 10Hz human tracks for real parity replay; add held-out map(s).

## 2026-12-24 07:15 EET (fourth hourly entry)

### Live metrics at 07:15 EET
- Status updated `2026-12-24T05:14:57` UTC · run `/app/repo-sim-rl/data/rl_runs/server_v7` · **eval_version 7** · worker online, showcase online, **0 restarts**
- Episodes **79,680** · batches **1,245** · elapsed 3,507.2s · train reward EMA **+0.8851**
- Base BC **+0.6983** · **best validation +1.0178** (batch 1150; new best, prior .9721) · last validation **+0.9279** · **held-out test +1.0507** (batch 1125; earlier test .8825 @1000, .9204 @750)
- Recent eval trajectory: 1000 .8764 (test .8825) · 1025 .9680 · 1050 1.0146 · 1075 .8845 · 1100 .9615 · 1125 1.0117 (test 1.0507) · 1150 **1.0178** · 1175 .9941 · 1200 .9507 · 1225 .9279
- Validation per scenario (batch 1225): trudge .75/.70/+0.817; robe .70/.70/+0.714; headman .85/.60/+0.785; huntsman .90/.75/+1.188; snatcher 1.0/.75/+1.413; gnomes 1.0/1.0/+1.899; cleanup .75/.60/+0.530; mixed .80/.55/+0.589; hard_mix .75/.40/+0.151; actual_map_roster .90/.75/+1.193
- Held-out test per scenario (batch 1125): trudge .95/.75/1.299; robe .90/.90/1.509; headman .95/.75/1.304; huntsman .90/.80/1.281; snatcher 1.0/.70/1.300; gnomes 1.0/1.0/1.861; cleanup .80/.80/1.132; mixed .75/.70/0.805; hard_mix .50/.25/-0.613; actual_map_roster .85/.55/0.629
- Showcase: ep 579 hard_mix t=16.4s pos (12.5, 31.78) ext_dist 9.9m, hp100, carrying, CONTINUE 3.2 m/s; 5 enemies roaming/idle 43–55m away.
- Note: deploy during this hour restarted the worker process and resumed server_v7; last_test_eval_mean is reset in process until the next held-out test eval (history/test values above are from the pre-deploy 05:14:57 snapshot).

### Comparison vs previous hourly entry (06:15 EET)
- Episodes 52,096 → 79,680; batches 814 → 1,245; train EMA +.7584 → **+.8851**.
- Best validation .9721 → **1.0178** (+.0457); last validation .9224 → **.9279**; held-out test .9204 → **1.0507** (+.1303) — best hour of v7 so far, though 20 eps/scenario still noisy.
- Worker/showcase healthy, 0 restarts.

### What changed (#5)
- Added read-only `/api/best_policy` (serves current RUN_DIR best_policy.json; no promotion). Downloaded live v7 best to `data/candidates/server_v7_best_33c5f6bb.json` (sha256 33c5f6bb…, schema v2/44 features, eval_mean 1.0178 @73,600 eps).
- Added `tools/gate_eval.py` + generated `docs/gate_eval_report.md/.json`: paired held-out seeds 500000+, candidate vs BC vs RulesPolicy, bootstrap paired 95% CIs. **Pilot 20 paired eps/scenario (600 eps, 10.4s):** candidate better on 9/10 scenarios (gnomes tie at max); aggregate Δreward **+0.398** vs BC / **+0.470** vs rules; Δsurvival **+0.145 / +0.165**; worst-scenario survival drop **0.0**; headman +.552, huntsman +.896, actual_map_roster +.743 vs BC; hard_mix still negative (-.520) but better than BC (-.887)/rules (-1.153). CIs wide; gate fails closed on n=20<1000 + held-out maps/parity/shadow.
- `tools/shadow_manifest.py` on live candidate → `docs/shadow_candidate_manifest.json` (eligible_for_shadow false: v2/44 vs live C# v1/28; canary template default off). `live_parity` report refreshed with live candidate.
- Tests: `test_parity.py` **9/9**, `test_web.py` 4/4, `test_web_js.mjs`, `test_sim.py` pass. No EVAL_VERSION change; live remains server_v7.
- Docs: `HANDOFF.md`, `docs/PROMOTION_GATE.md` updated.

### Deploy
- Commit `e4e7b15` pushed to `master`; DollarDeploy rebuild/deploy triggered; live verification: `/`, `/progress` 200, worker online 0 restarts, run `server_v7`, eval_version 7; experiments data refreshed (history 18).

### Next action
- v7 candidate now clearly beats BC/rules in paired pilot; scale paired held-out eval toward 1000 eps/scenario (and add held-out map) before treating gate as passed.
- Blocked on live side (not touched): C# 44-feature adapter + exact veto/hold/option execution against multi-tick fixtures; shadow logger + enable-file canary; 10Hz human track parity replay.

## 2026-12-24 08:15 EET (fifth hourly entry)

### Live metrics at 08:15 EET
- Status updated `2026-12-24T06:15:03` UTC · run `/app/repo-sim-rl/data/rl_runs/server_v7` · **eval_version 7** · worker online, showcase online, **0 restarts**
- Episodes **106,240** · batches **1,660** · elapsed 3,415.8s · train reward EMA **+0.8695**
- Base BC **+0.6983** · **best validation +1.0260** (batch 1500; prior 1.0178) · last validation **+0.9964** · **held-out test +1.0491** (batch 1625; also 1.0491 @1500, prior 1.0507 @1125)
- Recent eval trajectory: 1375 .9226 (test 1.0090) · 1400 .8095 · 1425 .9908 · 1450 .8911 · 1475 .8818 · 1500 **1.0260** (test 1.0491) · 1525 .9023 · 1550 .9406 · 1575 .9708 · 1600 .9183 · 1625 .8970 (test 1.0491) · 1650 .9964
- Validation per scenario (batch 1650): trudge .85/.75/1.114; robe .70/.70/.714; headman .85/.65/.887; huntsman .90/.75/1.204; snatcher 1.0/.75/1.413; gnomes 1.0/1.0/1.852; cleanup .75/.65/.671; mixed .90/.65/.945; hard_mix .70/.40/.059; actual_map_roster .85/.75/1.105
- Held-out test per scenario (batch 1625): trudge .95/.75/1.299; robe .90/.90/1.516; headman 1.0/.75/1.386; huntsman .90/.75/1.177; snatcher 1.0/.70/1.300; gnomes 1.0/1.0/1.849; cleanup .80/.80/1.092; mixed .80/.75/1.020; hard_mix .45/.25/-.706; actual_map_roster .80/.55/.558
- Showcase: ep 571 trudge t=18.1s pos (13.49, 26.78) ext_dist 5.2m, hp100, carrying, CONTINUE 3.2 m/s; trudge Roaming 50.8m.

### Comparison vs previous hourly entry (07:15 EET)
- Episodes 79,680 → 106,240; batches 1,245 → 1,660; train EMA +.8851 → +.8695 (noise/slight dip).
- Best validation 1.0178 → **1.0260** (new best, +.0082); last validation .9279 → **.9964** (+.0685); held-out test 1.0507 → **1.0491** (flat/stable ~1.05); validation still oscillates .81–1.03 across 20 eps/scenario.
- Worker/showcase healthy, 0 restarts.

### What changed (#5)
- Added `tools/canary_gate.py` reference safety gate (default off, enable-file SHA/enemy/expiry, kill file, warm live fallback, one-threat/feature-age<=200ms/inference<=5ms/finite/schema checks, latch-off on error/NaN/schema mismatch until manual reset) and `CanaryMonitor` randomized arms + stop rules (2 candidate deaths in first 10; >=20% value drop after 20/arm). Tests in `test_parity.py` now **10/10**; documented in `docs/PROMOTION_GATE.md`.
- Pulled new live v7 best candidate via `/api/best_policy`: sha `5edfc5d3…`, eval_mean 1.026 @96,000 eps → `data/candidates/server_v7_best_5edfc5d3.json` (old candidate removed). Refreshed manifest/parity/gate reports.
- **50 paired held-out seeds/scenario gate pilot** (1,500 episodes, 22.4s; seed base 500000+): candidate beats BC/rules on **9/10** scenarios; aggregate Δreward **+0.3695** vs BC / **+0.4324** vs rules; Δsurvival **+0.140 / +0.162**; worst-scenario survival drop **0.0**; gnomes reward -0.030 [-.054,-.011] but survival/delivery equal 1.0; headman +.630, huntsman +.688, actual_map_roster +.827, mixed +.482, cleanup +.467 vs BC; hard_mix still negative (-.480) but better than BC (-.628)/rules (-.808). CIs narrower; gate **fails closed** on n=50<1000 + held-out maps/parity/shadow flags.
- `docs/shadow_candidate_manifest.json`: eligible_for_shadow **false** (v2/44 vs live C# v1/28). No EVAL_VERSION change; live remains server_v7.
- Tests: `test_parity.py` 10/10, `test_web.py` 4/4, `test_web_js.mjs`, `test_sim.py` pass.

### Deploy
- Commit `d6b6b8e` pushed to `master`; DollarDeploy rebuild/deploy triggered; live verification: `/`, `/progress` 200, worker online 0 restarts, run `server_v7`, eval_version 7; experiments data refreshed (history 19).

### Next action
- v7 best 1.026 / test ~1.05 stable; scale paired held-out eval toward 1000 eps/scenario once a held-out map is added.
- Remaining live-side blockers (not touched): C# 44-feature adapter + exact veto/hold/option execution validated against fixtures; live shadow logger + canary enable file; 10Hz human-track parity replay.

## 2026-12-24 09:15 EET (sixth hourly entry)

### Live metrics at 09:15 EET
- Status updated `2026-12-24T07:14:56` UTC · run `/app/repo-sim-rl/data/rl_runs/server_v7` · **eval_version 7** · worker online, showcase online, **0 restarts**
- Episodes **132,800** · batches **2,075** · elapsed 3,491.8s · train reward EMA **+0.7968**
- Base BC **+0.6983** · **best validation +1.0690** (batch 2025; prior 1.026) · last validation **+0.9886** · **held-out test +0.9713** (batch 2000; earlier .9682 @1875; prior 1.0491 @1625)
- Recent eval trajectory: 1800 .9390 · 1825 .9635 · 1850 .8930 · 1875 1.0471 (test .9682) · 1900 .9487 · 1925 .9089 · 1950 1.0560 · 1975 .9776 · 2000 .9099 (test .9713) · 2025 **1.0690** · 2050 .9730 · 2075 .9886
- Validation per scenario (batch 2075): trudge .80/.75/1.013; robe .55/.55/.116; headman .95/.70/1.173; huntsman .90/.80/1.286; snatcher 1.0/.75/1.413; gnomes 1.0/1.0/1.899; cleanup .70/.60/.426; mixed .95/.70/1.188; hard_mix .70/.40/.070; actual_map_roster .95/.75/1.302
- Held-out test per scenario (batch 2000): trudge .95/.75/1.299; robe .85/.85/1.309; headman .95/.75/1.304; huntsman .90/.85/1.389; snatcher 1.0/.70/1.300; gnomes .90/.90/1.482; cleanup .80/.80/1.069; mixed .75/.65/.701; hard_mix .45/.20/-.794; actual_map_roster .85/.55/.654
- Showcase: ep 581 trudge t=26.7s at extraction (Extracting, ext_dist 2.0m, carrying false, hp100, CONTINUE); trudge Roaming 54.2m.

### Comparison vs previous hourly entry (08:15 EET)
- Episodes 106,240 → 132,800; batches 1,660 → 2,075; train EMA +.8695 → +.7968 (dip).
- Best validation 1.0260 → **1.0690** (+.0430, new best); last validation .9964 → .9886 (flat); held-out test 1.0491 → **.9713** (−.0778) — test still noisy and below best val peak. Validation continues to oscillate .89–1.07 with 20 eps/scenario.
- Worker/showcase healthy, 0 restarts.

### What changed (#5)
- Added `tools/human_track_parity.py` + generated `docs/human_track_parity.md/.json`: aligns real game action samples with 2 Hz entity snapshots over last 200 MB telemetry. Human near-enemy frames (≤15m): gnome 379, robe 130, huntsman 97, snatcher 89 (sufficient), cleanup 22 (insufficient). Calibration gaps: human speed lower (1.14–2.06 vs sim 1.72–3.20 m/s) and human crouch much higher (0.37–0.92 vs sim ~0.0–0.26); levels differ (Manor/Arctic/Suburb) so calibration only.
- Refreshed live v7 candidate via `/api/best_policy`: sha `b993e594…`, eval_mean 1.069 @129,600 eps → `data/candidates/server_v7_best_b993e594.json`; regenerated manifest/parity/gate reports.
- **50 paired held-out seeds/scenario pilot** (1,500 eps, 22.1s): candidate beats BC on **10/10** scenarios and rules on 9/10 (gnomes ties); aggregate Δreward **+0.397** vs BC / **+0.460** vs rules; Δsurvival **+0.146 / +0.168**; worst-scenario survival drop 0.0; hard_mix still negative (-.362) but better than BC (-.628)/rules (-.808). CIs narrower; gate fails closed on n=50<1000 + held-out maps/parity/shadow.
- Tests: `test_parity.py` **11/11** (human track extraction fixture), `test_web.py` 4/4, `test_web_js.mjs`, `test_sim.py` pass. No EVAL_VERSION change; live remains server_v7.

### Deploy
- Commit `90f758f` pushed to `master`; DollarDeploy rebuild/deploy triggered; live verification: `/`, `/progress` 200, worker online 0 restarts, run `server_v7`, eval_version 7; experiments data refreshed (history 20).

### Next action
- v7 best 1.069 vs held-out test ~.97; validation noisy; paired pilot robustly beats BC/rules but hard_mix still negative — next sim work should target hard_mix/robe/cleanup and human crouch/speed calibration.
- Remaining live-side blockers (not touched): C# 44-feature adapter + exact veto/hold/option execution validated against fixtures; live shadow logger + enable file; exact 10Hz human position/LOS replay; held-out map + 1000-eps/scenario paired gate.

## 2026-12-24 10:15 EET (seventh hourly entry)

### Live metrics at 10:15 EET
- Status updated `2026-12-24T08:15:27` UTC · run `/app/repo-sim-rl/data/rl_runs/server_v7` · **eval_version 7** · worker online, showcase online, **0 restarts**
- Episodes **159,872** · batches **2,498** · elapsed 3,497.6s · train reward EMA **+0.7874**
- Base BC **+0.6983** · **best validation +1.0690** (batch 2025, unchanged) · last validation **+0.9939** · **held-out test +1.0178** (batch 2375; prior .9713 @2000, .9525 @2250)
- Recent eval trajectory: 2200 1.0020 · 2225 .9138 · 2250 .9929 (test .9525) · 2275 .9740 · 2300 .9192 · 2325 1.0447 · 2350 1.0411 · 2375 .9835 (test 1.0178) · 2400 1.0056 · 2425 .9763 · 2450 .9376 · 2475 .9939
- Validation per scenario (batch 2475): trudge .85/.75/1.114; robe .75/.75/.913; headman .80/.60/.699; huntsman .90/.75/1.189; snatcher 1.0/.75/1.413; gnomes 1.0/1.0/1.896; cleanup .75/.65/.691; mixed .90/.65/.985; hard_mix .70/.35/-.059; actual_map_roster .90/.70/1.098
- Held-out test per scenario (batch 2375): trudge .95/.75/1.299; robe .90/.90/1.511; headman .90/.75/1.202; huntsman .90/.70/1.073; snatcher 1.0/.70/1.300; gnomes 1.0/1.0/1.886; cleanup .85/.80/1.147; mixed .80/.70/.901; hard_mix .50/.25/-.612; actual_map_roster .75/.55/.471
- Showcase: ep 584 huntsman **completed** — episode_done true, alive, delivered 1900, reward +1.917, t=27.8s, hp100, extraction Extracting ext_dist 2.6m; huntsman Roaming 59.1m.

### Comparison vs previous hourly entry (09:15 EET)
- Episodes 132,800 → 159,872; batches 2,075 → 2,498; train EMA +.7968 → +.7874 (slight dip/noise).
- Best validation 1.0690 unchanged; last validation .9886 → .9939 (flat); held-out test .9713 → **1.0178** (+.0465) — test continues to fluctuate ~.95–1.05 while validation oscillates ~.91–1.06; plateau around ~0.99–1.07 validation.
- Worker/showcase healthy, 0 restarts.

### What changed (#5)
- Added `tools/shadow_sim.py` + generated `docs/shadow_sim_report.md/.json` + `docs/shadow_sim_sample.jsonl`: simulator shadow-mode replay (live BC+veto baseline controls episode; candidate evaluated in shadow on identical features; emits live shadow-log schema with features/mask/logits/probs/candidate_masked/live_final/veto_reason/policy hashes; analyzed with `live_parity.py` including Python recompute).
- Actual run (seeds 500000+, 1 ep/scenario = 9 episodes, 188 decisions, 0.11s): candidate sha b993e594 vs BC+veto agreement **83.5%**, risky candidate CONTINUE **0**, Python recompute **188/188 matched**, max logit err **2.7e-6**. By enemy: snatcher 99.3% (136 decisions), huntsman 37.5% (48; live MOVE_TO_COVER → candidate FLEE mostly), robe/trudge 100% (2 each). Heuristic canary ordering suggestion: **snatcher** (not promotion).
- Fixed `live_parity.py` recompute to compare masked candidate action (candidate_masked) rather than raw argmax.
- Tests: `test_parity.py` **12/12** (new shadow_sim end-to-end test), `test_web.py` 4/4, `test_web_js.mjs`, `test_sim.py` pass. No EVAL_VERSION change; live remains server_v7.
- Docs: `HANDOFF.md`, `docs/PROMOTION_GATE.md` updated.

### Deploy
- Commit `5392b22` pushed to `master`; DollarDeploy rebuild/deploy triggered; live verification: `/`, `/progress` 200, worker online 0 restarts, run `server_v7`, eval_version 7; experiments data refreshed (history 21).

### Next action
- v7 plateaued ~.99–1.07 validation, held-out test ~.97–1.05; hard_mix remains weakest (negative reward); shadow pipeline validated in sim with 0 risky decisions and canary candidate ordering snatcher first (subject to real shadow logs).
- Remaining live-side blockers (not touched): C# 44-feature adapter + exact veto/hold/option execution validated against fixtures; live shadow logger + enable file; exact 10Hz human position/LOS replay; held-out map + 1000-eps/scenario paired gate.

## 2026-12-24 11:15 EET (eighth hourly entry)

### Live metrics at 11:15 EET
- Status updated `2026-12-24T09:15:05` UTC · run `/app/repo-sim-rl/data/rl_runs/server_v7` · **eval_version 7** · worker online, showcase online, **0 restarts**
- Episodes **186,432** · batches **2,913** · elapsed 3,482.5s · train reward EMA **+0.7880**
- Base BC **+0.6983** · **best validation +1.0690** (unchanged) · last validation **+0.9911** · **held-out test +1.0395** (batch 2875; earlier 1.0669 @2625, 1.0395 @2750)
- Recent eval trajectory: 2625 .9628 (test 1.0669) · 2650 .9637 · 2675 .9353 · 2700 .9026 · 2725 .9569 · 2750 .9092 (test 1.0395) · 2775 .8775 · 2800 .9251 · 2825 .9368 · 2850 .8895 · 2875 .8955 (test 1.0395) · 2900 .9911
- Validation per scenario (batch 2900): trudge .85/.75/1.114; robe .65/.65/.517; headman .95/.65/1.099; huntsman .85/.70/1.041; snatcher 1.0/.75/1.413; gnomes 1.0/1.0/1.899; cleanup .80/.65/.724; mixed .85/.60/.817; hard_mix .70/.40/.080; actual_map_roster .90/.75/1.207
- Held-out test per scenario (batch 2875): trudge .95/.75/1.299; robe .90/.90/1.516; headman .90/.75/1.202; huntsman .90/.75/1.180; snatcher 1.0/.70/1.300; gnomes 1.0/1.0/1.886; cleanup .85/.80/1.146; mixed .80/.75/1.005; hard_mix .50/.25/-.607; actual_map_roster .75/.55/.468
- Showcase: ep 581 trudge t=21.0s pos (14.0, 24.73) ext_dist 3.5m, hp100, carrying, CONTINUE 3.2; trudge Idle 52m.

### Comparison vs previous hourly entry (10:15 EET)
- Episodes 159,872 → 186,432; batches 2,498 → 2,913; train EMA +.7874 → +.7880 (flat).
- Best validation 1.0690 unchanged; last validation .9939 → .9911 (flat); held-out test 1.0178 → **1.0395** (+.0217). Clear plateau: validation ~.90–.99, held-out test ~1.04–1.07; hard_mix remains weakest (val .70/.40/.08; test .50/.25/-.607).
- Worker/showcase healthy, 0 restarts.

### What changed (#5)
- Added `docs/CSHARP_ADAPTER_SPEC.md`: exact v2 loader rules, danger ranking, all 44 feature formulas, full veto mask order, 0.35s hold/option execution and acceptance checklist against `docs/feature_parity_fixtures.json`. `test_parity.py` checks every feature/option is documented → **13/13**.
- Expanded paired held-out gate pilot to **100 paired seeds/scenario** (3,000 episodes, 44.2s) for live candidate sha b993e594:
  - Better than BC on **10/10** scenarios, rules on 9/10 (gnomes tie).
  - Aggregate Δreward **+0.342** vs BC / **+0.377** vs rules; Δsurvival **+0.137 / +0.155**; worst-scenario survival drop **0.0**.
  - hard_mix reward -0.173 (still negative, but better than BC -0.349 / rules -0.500); trudge-vs-BC 95% CI crosses 0.
  - Gate fails closed on n=100<1000 + held-out maps/parity/shadow flags.
- Reports refreshed: `docs/gate_eval_report.md/.json`, `docs/parity_report.*`, `docs/PROMOTION_GATE.md`, `HANDOFF.md`. No EVAL change; live remains server_v7.

### Deploy
- Commit `0cc292d` pushed to `master`; DollarDeploy rebuild/deploy triggered; live verification: `/`, `/progress` 200, worker online 0 restarts, run `server_v7`, eval_version 7; experiments data refreshed (history 22).

### Next action
- v7 plateaued (~.99 val / ~1.04 test); hard_mix still weakest. Next sim improvement should target hard_mix/robe/cleanup (and human-calibrated crouch/speed behavior), or add a held-out map.
- Remaining #5 live-side blockers (not touched): port schema v2 per `docs/CSHARP_ADAPTER_SPEC.md` into C# and pass fixtures; add live shadow logger + enable-file canary; exact 10 Hz position/LOS replay; held-out map + 1000-eps/scenario paired gate.

## 2026-12-24 12:15 EET (ninth hourly entry)

### Live metrics at 12:15 EET
- Status updated `2026-12-24T10:15:01` UTC · run `/app/repo-sim-rl/data/rl_runs/server_v7` · **eval_version 7** · worker online, showcase online, **0 restarts**
- Episodes **213,120** · batches **3,330** · elapsed 3,452.0s · train reward EMA **+0.8468**
- Base BC **+0.6983** · **best validation +1.0690** (unchanged) · last validation **+1.0118** · **held-out test +1.0239** (batch 3250)
- Recent eval trajectory: 3150 1.0257 · 3175 .9114 · 3200 .9692 · 3225 .9912 · 3250 .9753 (test 1.0239) · 3275 .8645 · 3300 .9396 · 3325 1.0118
- Validation per scenario (batch 3325): trudge .85/.75/1.114; robe .80/.80/1.100; headman .90/.60/.896; huntsman .80/.70/.942; snatcher 1.0/.75/1.413; gnomes 1.0/1.0/1.869; cleanup .75/.65/.667; mixed .85/.60/.770; hard_mix .70/.40/.079; actual_map_roster 1.0/.70/1.268
- Held-out test per scenario (batch 3250): trudge .95/.80/1.405; robe .80/.80/1.114; headman .95/.75/1.292; huntsman .85/.75/1.094; snatcher 1.0/.70/1.300; gnomes 1.0/1.0/1.886; cleanup .85/.85/1.268; mixed .80/.75/1.025; hard_mix .45/.25/-.705; actual_map_roster .80/.55/.560
- Showcase: ep 581 trudge t=12.0s pos (12.5, 52.9) ext_dist 30.2m, hp100, carrying, CONTINUE 3.2; trudge Roaming 27.4m.

### Comparison vs previous hourly entry (11:15 EET)
- Episodes 186,432 → 213,120; batches 2,913 → 3,330; train EMA +.7880 → **+.8468** (up).
- Best validation 1.0690 unchanged; last validation .9911 → 1.0118; held-out test 1.0395 → 1.0239 (flat/slightly down). Plateau ~1.0 validation/test.
- Worker/showcase healthy, 0 restarts.

### What changed (#5)
- Added `eval_maps/desert_dump_20261223T160229Z.json` (alternate real Desert session dump: different nav/door snapshot, extraction (5,-12.5), 26 loot starts 21–72.5m) + `load_latest_real_map(map_dir, force)` + `gate_eval.py --map-dir/--out-prefix`.
- **Critical held-out dump pilot** (50 paired seeds/scenario = 1,500 eps, 46.8s; `docs/gate_eval_heldout_dump_report.md/.json`):
  - Candidate Δreward **-0.024 vs BC** (only 6/10 scenarios better; headman -0.350, actual_map_roster -0.334), +0.016 vs rules.
  - Δsurvival +0.040 vs BC (worst scenario -4 pts) / +0.062 vs rules.
  - **Conclusion: candidate does not beat BC on the alternate dump — overfit to training dump/extraction layout. Gate fails numerically as well as on sample size/held-out level. Multi-dump/map training needed before promotion.**
- Tests: `test_parity.py` **14/14** (held-out loader test), `test_web.py` 4/4, `test_web_js.mjs`, `test_sim.py` pass. No EVAL change; live remains server_v7.

### Deploy
- Commit `649d04f` pushed to `master`; DollarDeploy rebuild/deploy triggered; live verification: `/`, `/progress` 200, worker online 0 restarts, run `server_v7`, eval_version 7; experiments data refreshed (history 23).

### Next action
- Generalization is now the top issue: train/augment across multiple real dumps/maps (v8) or add domain randomization of extraction/loot layout; evaluate on distinct held-out dump/level before canary.
- Remaining live-side blockers unchanged (C# v2 adapter per spec, live shadow logger/enable file, exact 10Hz parity, 5+ withheld maps, 1000-ep gate).


## 2026-12-25 21:00 EET (intervention; hourly automation had ended after 12:15 Dec 24)

### Live state before change
- `server_v7` still running unattended: worker + showcase online, **0 restarts**; **1,089,600 episodes / 17,025 batches** (~32h process elapsed); base **+0.6983**, **best +1.1065** (unchanged/plateaued), last **+1.0569**, held-out test **+1.0040**, train EMA **+0.7366**. Validation/test saturated; hard_mix still negative on test (-.635). No commits since `bbc8459`; docs/progress data stale (Dec 24 12:16).

### Change: v8 multi-dump training (fix overfitting)
- Added `maps_multi/` with **8 real Desert dumps** (varied nav/doors/extraction/loot snapshots), excluding held-out `eval_maps/desert_dump_20261223T160229Z.json`.
- `sim_repo.set_multi_maps_dir` + `REPO_SIM_MULTI_MAPS_DIR`: per-seed deterministic dump rotation (`seed % len(maps)`); default primary map metadata/UI preserved; snapshots include map_source/map_label; renderer geometry cache keys on map_source.
- `server.py` default RUN_DIR **server_v8**, passes multi-map env to RL worker and showcase; `sim_live.py` path server_v8; `train_rl_sim.py` **EVAL_VERSION=8** + status `multi_maps`; gate_eval handles multi dumps and isolates `--map-dir` held-out eval.
- Generator/experiments protocols/methodology/limitations/README updated. Tests: `test_parity.py` 15/15, `test_sim.py`, `test_web.py` 4/4, `test_web_js.mjs` pass. Local smoke: base +0.4941, `multi_maps: 8`.
- Commit `4cf8722` pushed; DollarDeploy deploy completed. Live verified: worker + showcase online, 0 restarts, run **`server_v8`**, **eval_version 8**, `multi_maps: 8`, **base eval +0.5054**, batch 1 25.3s; showcase rotating dumps (currently Level Desert / bot-20261223T131214Z).
- Experiments data refreshed (history 24, v8 entry).

### Next
- Let v8 train across the 8 dumps; evaluate on held-out alternate dump (`gate_eval.py --map-dir eval_maps`) and re-check hard_mix/generalization. Still blocked on C# v2 adapter, live shadow/canary, distinct held-out level, 1000-ep gate.


## 2026-12-25 22:15 EET (intervention: v9 loop fixes after run audit)

### Live v8 state before fix (21:53 EET)
- `server_v8`, eval_version 8, multi_maps 8, worker+showcase online, 0 restarts; ~23,680 eps / 370 batches; base +0.5054 → best +0.7244, last +0.7063, test +0.6833; train EMA +0.7417. Roughly 1h in; early progress but hard_mix/cleanup/actual_map_roster weak.

### Individual-run audit (30 episodes across 8 dumps, live candidate 18c57b9e)
- **6/30 timeouts alive with no delivery**, 11/30 dead, 13/30 delivered.
- Root cause: **MOVE_TO_COVER ↔ CONTINUE flip every 0.35s** while cover target 1–3m away; position shuttled 0.3m for 75s (path ~240m over 2–5m area) against even unaware/idle enemies; plus FLEE↔CONTINUE chatter and weak timeout reward (~-0.18).

### Fixes (v9)
- **Cover commitment/hysteresis:** commit to cover target up to 4s until within 0.4m; 0.8s crouch dwell after reaching; allow current cover cell in `nearest_cover` (stop adjacent-cell bounce).
- **Passive far-enemy mask:** unaware, non-aiming, non-investigating enemies >3m only allow CONTINUE (no cover/freeze/flee chattering); lookunder close-range rule still precedes; gnome rules unchanged.
- **Timeout penalty:** alive timeout without delivery/extraction now **-0.5** (was ~0.05 base) minus time/hp costs.
- Regression tests added (passive mask, timeout penalty, snatcher cover-chatter); `test_sim.py` all pass, `test_parity.py` 15/15, `test_web.py` 4/4, JS pass.
- Re-test on same 30 episodes with old v8 candidate: **delivered 13→18/30, timeouts 6→1/30, avg reward +0.023→+0.361**; flagged snatcher/huntsman loops now deliver.
- **EVAL_VERSION=9**, fresh **`server_v9`**, sim_live path server_v9; README/generator/experiments protocols updated. Local v9 smoke (multi 8): base +0.4723.
- Commit `2a281a5` pushed; DollarDeploy deployed; live verified worker+showcase online, 0 restarts, run `server_v9`, eval_version 9, multi_maps 8, **base +0.5925**, batch 1 +0.677 in 20.1s; showcase rotating dumps and reaching extraction Warning.
- Experiments data refreshed (history 25, v9 entry); `/`, `/progress` 200.

### Next
- v9 should train without the cover/flee oscillation trap; judge generalization on held-out dump after a few thousand batches.
- Still to port for live combination: C# 44-feature adapter + exact mask/hold from `docs/CSHARP_ADAPTER_SPEC.md`, shadow logger + canary enable file, 5+ held-out maps/1000-ep gate.

## 2026-12-25 22:30 EET (C# reference port validation)
- Added `cs/RepoSimParity/` .NET reference implementing 44-feature schema v2 extraction, v9 mechanics mask, v1→v2/v2 policy loading + masked argmax; runs against `docs/feature_parity_fixtures.json`.
- Regenerated fixtures for v9 mask (38 single cases, 4 sequences = 75 steps): **failures=0** (`dotnet run --project cs/RepoSimParity -c Release -- docs/feature_parity_fixtures.json`).
- `test_parity.py` now includes C# harness test → **16/16**.
- Live `server_v9` continues training (worker+showcase online, 0 restarts); no runtime change from this commit.
- Commit `f51c62f`.


## 2026-12-25 22:35 EET (go-do intervention: v10 enemy coverage, mechanics, calibration, map split)

### Enemy coverage + calibration (real data)
- Audited local telemetry (`entities.jsonl` ~12k snapshots / 22 HUD enemy names across Arctic/Manor/Museum/Wizard) and 27 Desert map dumps (`maps/*.json`).
- Added `tools/repo_enemies_new.py` with 10 ported state machines (script state names/timers 1:1 where code literals; prefab values APPROX + calibrated):
  - **AnimalSM** (`EnemyAnimal`), **RunnerSM** Reaper (`EnemyRunner`), **ValuableThrowerSM** Rugrat (`EnemyValuableThrower`), **SlowMouthSM** Spewer (`EnemySlowMouth`), **DuckSM** Apex Predator (`EnemyDuck`), **TickSM** (`EnemyTick`), **ThinManSM** Shadow Child (`EnemyThinMan`), **CeilingEyeSM** Peeper (`EnemyCeilingEye`), **ElsaSM** big form (`EnemyElsa`), **OoglySM** (`EnemyOogly`, simplified teleport/dive).
- `tools/enemy_calibration.py` -> `docs/enemy_calibration.{json,md}`: state-machine coverage **94.1%** of telemetry enemy instances, **96.6%** of map-dump enemy presence. Real health/damage/speeds recorded (e.g. Tick 10 hp max / 10 dmg per suck, Shadow Child 150 hp / 50 dmg, Headman 250 hp / 50 dmg, Huntsman 250 hp / 100 dmg event, Reaper 10 dmg, Animal 2 dmg). Remaining roster (Gambit, Heart Hugger, Birthday Boy, etc.) uses conservative profiles; unknown names map to `unknown` (never `headman`).
- Fixed safety-mask deadlock for unaware Trudge/Robe inside look-under danger radius (look-under FLEE fixed point now survives passive-threat rule). C# reference parity updated: **127 cases across 31 enemy types + 6 sequences (118 steps), failures=0**.

### Mechanics / realism
- Human movement calibration from actions/human_takeover: walk median ~1.9 m/s, carry ~2.0, sprint ~4.9 -> sim walk 2.1 / carry 2.0 / sprint 4.7 m/s; timeout default 90 s.
- Sound/noise explores: sprint 8 m, walk 4.5 m, crouch 1 m triggers `hear_noise` investigate on SMs; extraction-phase convergence (EnemyDirector-style random-goal bias + investigate toward extraction); dropped loot steal/throw by Rugrat (75–90% value + damage), explosion loot damage (50% dropped / 30% carried), Tick latches while carrying and detaches when loot dropped (grab beam ends), Shadow Child 50 dmg + forced drop, Peeper 3 s wait then 2 dmg/s until LOS break.
- Scenario spawn bias toward route ahead of player so threats actually engage; 21 scenarios (10 new solo + `hard_mix_v10` + `actual_map_roster`).

### Map audit / split / gate tooling
- `tools/make_map_split.py` -> `docs/MAP_AUDIT.md` + `docs/map_split.json`: 27 dumps audited; **4 partial rejected** (135514 82%, 141641 80%, 142817 48%, 152315 82% extraction-reachable); **18 training** (`maps_train/`) + **5 held-out** (`eval_maps/`: 143920, 151523, 152745, 160229, 160710). Loader now rejects extraction-unreachable loot/spawn cells.
- `gate_eval.py`: multi-held-out-dump rotation, `--scenarios`, `--workers` parallel; held-out map check passes when >=5 dumps; parity/shadow still fail closed.
- Tests: `test_sim.py` all pass (new unknown-fallback/SM/noise/tick/peeper/rugrat tests), `test_parity.py` **17/17**, `test_web.py` 4/4, JS pass.

### Live v10
- `EVAL_VERSION=10`, fresh `server_v10`, 18 train dumps, 21 scenarios, 31 enemy types. Local smoke base +0.169; deployed commit `d12d814`; live verified worker+showcase online 0 restarts, `server_v10`, eval_version 10, multi_maps 18, enemy_types 31, base_eval **+0.1766** (harder calibrated mechanics/speeds, not comparable with v9). Experiments data refreshed (`history` 27).
- 1000-paired-episode gate pilot on 5 held-out dumps with v8 candidate (8 key scenarios, 24k eps, 138s, workers=8) -> `docs/gate_eval_v10_heldout_report.*`: **FAIL closed** (as expected). Candidate (old v8 policy) loses to BC: Δreward -0.055, 0/8 scenarios better; worst survival -9.5 pts on actual_map_roster. Beats RulesPolicy on 6/8 (Δreward +0.119) but RulesPolicy beats it on Tick (1.00/0.92 vs 0.83/0.83). `held_out_maps_available` now PASSES (5 held-out dumps, n=1000); parity/shadow still fail. Takeaway: old v8 candidate overfit; wait for v10-trained candidate before retrying gate; Tick/FLEE behavior needs policy work.


## 2026-12-26 12:41 EET (v10 candidate 1000-ep held-out gate pilot)

- Overnight v10: 230,592 eps / 3,603 batches, 0 restarts, base +0.1766, best +0.2956 (128k eps), last +0.1891, test +0.2208.
- v10 best candidate `4e80960a` (saved to `data/candidates/server_v10_best_4e80960a.json`) on 5 held-out dumps, 8 scenarios, 1000 paired eps/scenario, 24k eps in 149.6s -> `docs/gate_eval_v10_candidate_report.{md,json}`:
  - **FAIL closed, but close**: PASS delivered (0.583 vs BC 0.541 / rules 0.487), PASS reward (0.272 vs 0.121 / -0.053), PASS held-out maps (5), 7/8 scenarios better than Rules.
  - Gains vs BC: Rugrat +0.509 reward/+21.5 pts survival, Tick +0.587/+16.5 pts, actual_map_roster +0.172/+8.6 pts, Headman +0.060/+1.7 pts; trudge identical (mask forces same behavior).
  - Fails survival-drop rule: worst -5.7 pts on Huntsman (0.45 vs 0.51), -4.6 on Snatcher (0.60 vs 0.64); reward also -0.037 / -0.055 vs BC on those two.
  - Still open: live C# v2 adapter parity + shadow review; checkpoint selection eval still 20 eps/scenario (noisy).
- Next concrete fixes: stop candidate over-fleeing/covering on Huntsman/Snatcher (survival regression), increase eval sample for best checkpoint selection, then re-run gate; keep history/experiments data updated.


## 2026-12-26 13:00 EET (v11 realism audit + honest eval)
- Audited concrete examples (`docs/REALISM_EXAMPLES.md/.json`, 8 traces): found and fixed fake/incorrect mechanics: Huntsman 60→100 dmg (telemetry), invented sprint/walk noise removed (only real extraction 20 m / loot impact / explosion `SemiFunc.EnemyInvestigate` events), Spewer GoToPlayer 8 m/s code literal, Headman 4.2 m/s chase, Cleanup 1.0/2.0, Beamer 0.8, Runner roam 1.0, Hunter 1.2, player 2.0/2.0/4.9 m/s, Tick stolen cap 100, actual_map_roster now recorded dump positions.
- Documented known deviations honestly (2D grid, no verticality/props/upgrades/projectiles/head-scan, APPROX damage table, generic profiles).
- Honest eval: rules baseline in status, survival guard on best selection, held-out-dump periodic test eval, status saved at start, server eval 30 eps/scenario every 50 batches.
- EVAL_VERSION=11, fresh server_v11; tests 17/17 parity + C# 0 failures (127 cases + 105 steps) + sim/web/JS pass; local smoke base +0.243 / rules +0.086 / heldout test +0.359 (3 eps/sc).
- v10 candidate gate pilot archived (`gate_eval_v10_candidate_report`): close fail on survival drop; v11 must retrain fresh.


## 2026-12-26 20:35 EET (v12 Snatcher mask + warm-start)
- Latest v11 policy (119,744 eps) fetched via new `/api/latest_policy`; val +0.4445, heldout test +0.4594, but guard rejected due to Snatcher survival 0.50 vs BC 0.70 (FLEE 74% of alerted ticks vs BC crouch/cover). Added Snatcher FLEE→MOVE_TO_COVER veto when cover reachable; 100-seed Snatcher test survival 58→70 (BC 72), reward +0.21→+0.349 (BC +0.368). C# parity 0 failures (127 cases + 97 steps).
- v12 warm-starts from v11 latest candidate (`data/candidates/server_v12_init.json`), BC baseline unchanged; guard 1.5 SE; server_v12; sim_live path; `--init-policy` added; docs/web/protocol updated. Local smoke: BC +0.076, rules +0.049, warm start +0.173 (2 eps/sc). Full 21-scenario 1000-ep 5-heldout gate running on init candidate.


## 2026-12-26 20:33 EET (v12 full 21-scenario 1000-ep held-out gate: numeric PASS)
- Full gate on `data/candidates/server_v12_init.json` (v11 latest weights + Snatcher FLEE→cover mask), 21 scenarios × 1000 paired eps × 5 held-out dumps = 63,000 eps, 341s -> `docs/gate_eval_v12_init_report.{md,json}`:
  - **All numeric checks PASS**: delivered 0.671 vs BC 0.652 / Rules 0.562; reward +0.584 vs BC +0.512 / Rules +0.217; worst survival drop vs BC/Rules 2.0 pts (limit 2; borderline Oogly 0.61 vs BC 0.63, reward -0.094); 16/21 scenarios better than BC, 20/21 vs Rules; held-out maps 5/5.
  - PASS vs BC highlights: Tick +0.561 reward/+15.8 pts survival, Rugrat +0.313/+14.7, Gnomes +0.153/+3.0, Apex +0.131/+3.6, Peeper +0.128/+1.7, hard_mix_v10 +0.090/+7.0, Elsa +0.074/+2.4, Headman +0.012/+0.4, Snatcher +0.013/+1.1, Huntsman +0.039/+0.8, Cleanup +0.041/+1.6.
  - Only failures: `live_log_parity_ok` and `shadow_reviewed` (expected: live C# is still v1/28 features, no live shadow logger/enable file).
- Live `server_v12` up: base BC +0.3902, Rules +0.1285, warm start +0.4916, guard 0.137, 0 restarts; training continues from candidate.


## 2026-12-27 16:46 EET (v12 best candidate stronger numeric gate PASS)
- Live `server_v12`: 328,384 eps / 5,131 batches (~20h), 0 restarts; base +0.3902, rules +0.1285, best val **+0.5271** (saved 291,200 eps, sha `e24ec35f…`), last +0.5271 after rollback at 5125, held-out test +0.5573.
- Full 21-scenario × 1000-ep × 5-heldout gate on best candidate (`docs/gate_eval_v12_best_report.md`, 63,000 eps, 287s): all numeric checks PASS with stronger margin — delivered 0.672 vs BC 0.652 / rules 0.562; reward **+0.597** vs BC +0.512 / rules +0.217 (Δ+0.085; 15/21 better vs BC, 19/21 vs Rules); worst survival drop **1.1 pts** (limit 2; was borderline 2.0 on init candidate); held-out 5/5. Gains: Rugrat +0.588/+27.9 pts, Tick +0.596/+16.8, Apex +0.196/+5.4, Elsa +0.169/+5.3, Peeper +0.068/+4.3, Headman +0.047/+1.4. Small negatives: Oogly reward -0.052 (survival -1.1 pts), hard_mix_v10 -0.010, hard_mix -0.002.
- Remaining gate failures unchanged: `live_log_parity_ok`, `shadow_reviewed`.
