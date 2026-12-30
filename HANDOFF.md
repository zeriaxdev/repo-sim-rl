# repo-sim-rl — handoff / Claude continuation notes (2026-12-23)

## Update 2026-12-24 (v5) — consultation #4 + #3 (NOT committed or deployed yet)

### Deploy guidance
1. Bump is already in code: `EVAL_VERSION = 7`, default run `server_v7` (`server.py`, `tools/sim_live.py`). If `RL_RUN_NAME` is set on the server, change it to `server_v7` or remove it.
2. v4 checkpoints are refused and training restarts from BC. v4 scores are not comparable with v5.
3. After deploy, check `/api/status`: `eval_version: 7`, run `server_v7`, and `real_map` ending in `maps/desert.json`.

### Perception schema v2 (44 features; `S.FEATURE_NAMES`)
- 0-27 keep their v4 meaning. 28-43 add: time since seen, attack phase, on_screen, enemy facing, second threat (8), dropped loot (2), extraction state (2).
- Primary threat = most dangerous within 15 m (`rank_threats`, weights from live `NearestThreat`), not the closest.
- Enemies have a heading and use the `EnemyVision.cs` view dots. Trudge and Gnome now use `VisionModel` too. Headman uses the on-screen/culled branch.
- `state` is rebuilt every tick; before, features and mask could see stale player state.
- APPROX (prefab data unknown): enemy turn smoothing 0.3/tick, camera half-FOV 45 degrees.
- `load_policy_arrays` zero-pads v1/28 docs and raises on any other unknown schema.

### Live C# mismatch — do not copy a v2 candidate into the live bot
- `NeuralDecision.cs` needs schema `repo.decision_option_policy.v1` and 28 inputs. v2 docs fail both checks and the net stays not Ready. A live test first needs a C# port of features 28-43.
- **Risk:** candidates exported by `server_v4` or older are labelled v1 with 28 inputs, so C# would accept them, although features 7 and 27 mean something different there. Never promote those.

### PPO (`train_rl_sim.py`)
- Masked PPO (clip 0.2, 4 epochs, KL stop), GAE (0.99/0.95), numpy value net (critic only, not exported), true behavior log-probs.
- `--epsilon` is gone. `--temperature 3` divides the BC output weights instead: same greedy actions, but every allowed option gets sampled.
- `S.potential`: path progress + HP + loot in hand, potential-based. Used in training only.
- Delivery reward = 2.0 * delivered / starting value. Loot value never changes in the sim yet, so this is still 0 or 2.0.
- Critic and Adam state are in the checkpoint; resume, rollback, eval, test and status fields are kept.

### Map selection fix
`load_latest_real_map` pooled all map folders and took the newest file, so a new game dump silently changed local eval. It now uses the first folder that has maps: `REPO_SIM_MAP_DIR`, repo `maps/`, home. Pass `REPO_SIM_MAP_DIR` to train on another dump.

### Results (local, mean eval reward)
Same unchanged BC policy, 40 episodes/scenario:

| Map | v4 sim | v5 sim | v5 RulesPolicy |
|---|---|---|---|
| `maps/desert.json` | +1.317 | +1.573 | +1.685 |
| home dump 20261223T161446Z | -0.919 | +0.108 | +0.204 |

These gains are the simulator changing, not a better policy. View cones make many episodes easier.

PPO, 80 batches x 64 episodes, one training seed per setting. Best policy scored on 100 unseen seeds/scenario (`seed_base=700000`):

| Map | BC | PPO lr 1e-3 (default) | PPO lr 3e-3 |
|---|---|---|---|
| `maps/desert.json` | +1.509 | +1.814 | +1.838 |
| home dump | +0.131 | +0.644 | +0.794 |

lr 3e-3 triggered 3 rollbacks on the home dump; 1e-3 triggered none.

### Tests
`~/src/repo-telemetry/.venv/bin/python tools/test_sim.py` (padding, bad schema, threat priority, view cone, seed variation, eval determinism, loot recovery, log-probs, shaping, PPO gradient, resume). All pass, as does the 5-batch smoke run.

### Known gaps
- hard_mix is unsolved on the home dump (2-3% survival, 1% delivered). actual_map_roster delivers 30% there.
- `maps/desert.json` is easy and episodes repeat: 12 hard_mix seeds gave 4 distinct (time, HP) outcomes. Policies were trained and tested on the same map, so there is no evidence yet that they generalize. Adding the harder dump to training is the obvious next step.
- MOVE_TO_COVER may never settle, because `nearest_cover` skips the player's own cell (seen in 2 headman deaths; cause not confirmed).
- The thrown Cleanup Crew head is not in the features.
- Not started: consultation #5 (live-log replay, shadow, canary).

## Update 2026-12-24 (v4) — Claude consultation #1 fixes
- See `CLAUDE_CONSULTATIONS.md` for full prompt/response history (Claude Opus 5.6).
- Fixed undefined `ez` NameError in random spawn fallback.
- Per-episode enemy RNG now seeded from episode RNG (not spawn position) so enemy gains/roam/attacks vary per seed.
- Real-map enemy placement now shuffles real NavMesh candidate spawn points (6-20 m from player, >3 m from extraction) instead of always `spawn_pts[i % n]`.
- Dropped loot is recoverable: FLEE/Snatcher drop creates `{x,z,value}` world object; CONTINUE/GRAB_THROW walks back and re-grabs it; extraction clears it.
- `veto` look-under FLEE only when alerted or within `max(4.0, rng+2.0)` — lets Trudge/Robe deliveries happen after hiding/fleeing.
- Held-out test eval seeds (`500000+`, reported `test_eval_mean/test_eval` every 5 evals, never used for best selection); validation remains `9100+`.
- EVAL_VERSION=4, fresh `server_v4` run; base eval dropped sharply as expected (older eval was too deterministic). Local quick run: base −0.896, still learning slowly; next work is #4 perception schema + #3 PPO/GAE + #5 live-log parity/shadow/canary.

## Update 2026-12-24 — remaining enemies ported (eval_version 3, run server_v3)
- Added `tools/repo_enemies_extra.py` with ported state machines + `VisionModel`:
  - `RobeSM` from `EnemyRobe.cs` (Spawn/Idle/Roam/Investigate/TargetPlayer/Attack/SeekPlayer/LookUnder*/Leave; timers 2-5, 5, 2+2+5+2+2, 20; idle-break 45-90 s)
  - `HunterSM` (Huntsman) from `EnemyHunter.cs` (Spawn 1/Idle 2-8/Roam/Investigate/InvestigateWalk/Aim 0.5 fast or 0.25-1 s/Shoot 2 s 50 m ray/ShootEnd 2 s/shots max 4/LeaveStart 3 s/Leave 5 s; damage 60)
  - `BombThrowerSM` (Cleanup Crew) from `EnemyBombThrower.cs` + `EnemyBombThrowerHead.cs` (Spawn 2/Idle/Roam/Investigate/Notice 2/GotoPlayer 5/BackAwayPlayer 1/BackAwayHead 3/Attack 2/Melee/Leave; thrown head Spawn 2 s -> Active 5 s chase -> Explode 1 s, radius 5, dmg 80; melee dmg 45)
  - `BeamerSM` (Clown) from `EnemyBeamer.cs` (AttackStart 1.5 s -> Attack sweep 1.0 + 0.5 s laser 10 m dmg 35 -> AttackEnd 2 s; laser cooldown 3 s; MeleeStart 0.5/Melee 3 s; Seek 20 s at 2x speed)
  - `HeadmanSM` from shared `EnemyStateChaseBegin/Chase/ChaseSlow/Sneak/LookUnder` + `EnemyHeadController` (far>=7 m -> Chase else ChaseBegin; vision memory/lost -> ChaseSlow -> Roam; melee 50 dmg, cd 2.5)
  - `SnatcherSM` from `EnemySnatcher.cs` core states (Notice 1 s, Chase vision memory 1 s, Search 8 s, LookUnder, FrontPunch tell 0.3 / punch 0.8 / recover 0.4 / cd 3 / dmg 15, BackKick charge 0.65 / kick 0.3 / recover 0.6 / cd 4 / dmg 30, TongueAttackTell 1 s -> grab/throw dmg 55 + drops held item, cooldown 12 s)
  - `VisionModel` from `EnemyVision.cs`: 0.25 s sight ticks; 4 standing / 10 crouch sightings; close-range instant (3.5 standing / 2 m crouch); held-loot vision 10 m; crouch reduces effective vision distance.
- `sim_repo.py` now creates the ported SM for every scenario enemy; old simplified block remains fallback only.
- Safety mask updated for ported vision: crouching only hides when LOS is broken (not once alerted in the open).
- `EVAL_VERSION=3`, fresh `server_v3` (old `server_v2` preserved). Base eval on new ported sim: **−0.072**; local seed-7 test reached **+0.425 by batch 20** (huntsman 40% survival, snatcher/cleanup/most 100%, remaining hard_mix/actual_map_roster/cleanup details still hard). Rollback now restores best-eval status after reverting.

## What this is
2D real-map (Desert NavMesh) RL lab for RepoBot's 5-option threat policy.
Deployed as DollarDeploy app `https://reposim.s8u5a990.dollardeploy.app/` (app id `cmy06q1cr0629eq0wwryjyr0g`, repo `zeriaxdev/repo-sim-rl` branch `master`).
The RL best/latest candidates here are **sim-only**; never auto-promote to the live bot's `decision_policy.json`.

## Major fixes made 2026-12-23
1. **Why nothing improved before**: the safety `veto()` mask forced FLEE for every alerted cover-class enemy and CONTINUE for gnomes while carrying, making Snatcher / Cleanup Crew / hard_mix / gnome scenarios unwinnable (0% survival → no RL signal). Mask now:
   - gnome: throw if empty-handed within 2.35 m; otherwise allow CONTINUE/FLEE (FLEE doesn't drop loot for gnomes)
   - cleanup (explosive): allow MOVE_TO_COVER when cover exists; allow CROUCH_FREEZE only when LOS already blocked; else FLEE
   - snatcher: react when within notice range; cover/crouch-if-hidden/flee only; never CONTINUE casually
   - cover-class: allow MOVE_TO_COVER when available; never freeze in the open
   - alert + close hard-chase veto: disallow CONTINUE
2. **Feature fixes** (same 28-dim vector so old BC weights still load):
   - feature 7 (`stunned`, constant 0 in BC) is now `cover_available`
   - feature 27 (`slow_chaser` duplicate) is now `los_blocked`
   - features() can only see env; `los` now passed in env.
3. **Reward shaping** in `sim_repo.run_episode`: extracted alive +2.0; reached extraction pad +0.6; survived no progress +0.05; died −1.5 (+0.4 if extraction active); minus hp loss *0.5 and 0.003*t. Same scale for training and eval.
4. **RL training** `train_rl_sim.py`:
   - epsilon-uniform exploration (default 0.15) over masked allowed actions — BC policy was saturated with p≈0 on cover, so RL could never sample MOVE_TO_COVER
   - hard-scenario weighted sampling (hard_mix/actual_map_roster 2.2x; cleanup/snatcher/gnomes 1.8x; mixed 1.5x)
   - robust held-out eval: 20 episodes/scenario fixed seeds (was 3, noisy); eval version 2; new checkpoint field; fresh run dir `server_v2` so old checkpoint doesn't poison best_eval
   - rollback to best held-out checkpoint when eval drops by >0.12 (`--rollback-delta`), resetting Adam state
   - optimizer state saved in checkpoint; last_eval persisted in status between saves (fixed dashboard showing null)
5. **Dashboard/server**: worker defaults batch 64, eval every 40 batches, 20 eval episodes/scenario; showcase now loads `data/rl_runs/server_v2/best_policy.json` when present (label "RL CANDIDATE") and reloads on mtime change, falling back to pure neural.

## Local test evidence (before deploy)
Seed 7, batch 64, eval 10 eps/scenario:
- BC base eval mean **+0.328** → RL best **+0.518** after 40 batches (~30 s locally; ~105 eps/s idle local, deployed ~10x slower).
- Per scenario (best): trudge surv 1.0; robe 1.0/deliv 1.0; headman 1.0/1.0; huntsman 1.0/0; snatcher 1.0/0; gnomes 1.0/1.0; cleanup 1.0/0; mixed 1.0/1.0; hard_mix 0; actual_map_roster 1.0/0.
- Note: survivors on snatcher/cleanup often hide until timeout (reward −0.13), not yet delivering; hard_mix still unsolved. Next improvements: encourage re-engaging extraction after alert drops, multi-enemy handling, more enemy state machines.

## Next steps if continuing
- Improve multi-enemy/hard_mix handling (nearest-enemy feature only right now; add second-nearest enemy features or multi-threat encoding; careful with 28-dim shape or update BC policy too).
- Add extraction-progress feature; after enemy loses interest, policy should resume delivery.
- Port remaining enemy SMs from `/private/tmp/repodecomp_all` (Huntsman, Cleanup Crew, Snatcher) instead of simplified approximations.
- Consider behavior-cloning from a stronger scripted teacher for multi-enemy states, then RL fine-tune (tried single-enemy teacher: cleanup 1.0 but huntsman/snatcher OOD failures; not committed).
- Keep best policy selection on robust eval only; verify deployed `/api/status` shows `eval_version: 2`, run `server_v2`, `best_eval_mean` improving over ~days before any shadow/canary live test.

## Commands
```bash
cd ~/src/repo-sim-rl
~/src/repo-telemetry/.venv/bin/python tools/train_rl_sim.py --run-dir /tmp/rl --batches 80 --batch-episodes 64 --eval-every 20 --eval-episodes 10 --seed 7
# deployed worker (server.py):
#   tools/train_rl_sim.py --run-dir data/rl_runs/server_v2 --forever --resume --batch-episodes 64 --eval-every 40 --eval-episodes 20 --save-every 10 --seed 7
```
Endpoint checks: `/api/status` (worker + eval), `/api/sim` (showcase snapshot), `/api/map_info`.

## Paste-ready prompt for another Claude session
> Read `~/src/repo-sim-rl/HANDOFF.md`, `server.py`, `tools/sim_repo.py`, `tools/train_rl_sim.py`, `tools/sim_live.py` and `docs/HANDOFF_2026-12-23.md` (in `~/src/repo-telemetry`). The 2D real-map RL lab is deployed on DollarDeploy (`https://reposim.s8u5a990.dollardeploy.app/`, repo `zeriaxdev/repo-sim-rl`) and should keep training overnight with the new `server_v3` run (eval_version 3, ported enemy SMs, epsilon exploration, robust 20-episode eval, rollback to best checkpoint). Continue improving the simulation and training so the RL candidate substantially improves on hard scenarios (hard_mix, actual_map_roster, cleanup, snatcher) without breaking the live RepoBot policy; test locally first, push to master only when `/api/status` shows a real gain over base eval, and never auto-promote the candidate into `data/decision_policy.json` of the live game repo.


## Update 2026-12-24 — frontend refactor (branch `frontend-refactor`, not merged/deployed) + benchmark finding
- Frontend extracted from `server.py` into `web/`: `index.html`, `experiments.html`, `styles.css`, `api.js`, `map-renderer.js`, `simulation.js`, `experiments.js`. `server.py` serves `web/` static files and `/api/experiments_data`; `/progress`, `/evaluation`, `/showcase` alias to `/experiments`.
- `tools/make_progress_page.py` rewritten: writes `docs/experiments_data.json` + `docs/progress_history.json`; no longer generates `docs/showcase.html` (deleted). Experiments page shows current run, validation vs held-out test chart from `eval_history` (current version only), history table with protocols (no cross-version curve), Wilson 95% CI scenario tables, live-game trials distribution/failure rates (missing log shown as unavailable, not zero), methodology (PPO/REINFORCE reconciliation), environment coverage, limitations, diagnostics logs, recent commits.
- Backend additions kept on branch: `POST /api/control` + `data/sim_control.json`; `tools/sim_live.py` supports real pause/step/reset/speed/scenario/policy changes; snapshot enemy entries include `heading`; `train_rl_sim.py` status adds `eval_history`, `eval_seed_base=9100`, `test_seed_base=500000` (status only; no algorithm change). UI controls call these endpoints and show errors; no fake controls.
- Simulation page design: centered 1280px shell, three nav items, map dominant at 66vh, cropped to walkable NavMesh bounds, rotated 90° by default for vertically elongated maps (toggle preserves x/z world coordinates), high-contrast walkable floor with wall-edge strips, strong entity colours/shapes, metric scale bar, optional grid (off by default), Layers popover, pan/zoom/fit/follow/rotate, one playback toolbar, one compact telemetry row (agent state + inline run/val/test + link), on-demand inspector opened by clicking an entity or telemetry row.
- Tests: `tools/test_web.py` (4/4 endpoints/control/generator/live-log checks), `tools/test_web_js.mjs` (uniform scale + cropped walkable bounds), `tools/test_sim.py` passes; desktop 1440x900 and mobile 390px previews verified via local mock preview (not deployed).
- Branch status: merged into `master` and deployed to DollarDeploy (2026-12-24 ~04:05 EET) at user request. New `/api/control`, `/api/experiments_data`, enemy `heading` in snapshots and `eval_history`/seed fields in status are live. Existing `/progress` route now serves Experiments. Final polish pass: pixel-snapped raster floor/wall runs + boundary outline, neutral palette, compact map legend, 4-metric agent strip + training footer, icon controls with grouped zoom, custom policy select display, header typography/level/Online labels.
- **Critical benchmark finding (user observed bot barely moves):** `maps/desert.json` was dumped near extraction: `player_start` (13.0, 19.5) and extraction (17.0, 23.0) are only 5.3 m apart on an 87.5 m map. Episodes deliver in ~9.7 s (walk ~2 s + extraction warning/extract 8 s), so showcase rounds are ~10 s and the bot appears to stay near spawn/extraction. Most single-enemy scenarios saturate at 100% because enemies spawn 6–20 m away and cannot reach the 8 s extraction channel; improvements from v4→v5 are mostly Huntsman (60→80%) and hard_mix (40→65%). These scores are self-defined benchmark results, not evidence of human-level or live-game skill. Next benchmark (v6) should use real valuable positions (23 valuables spread across map), real start/far start and extraction, multi-item/route tasks, and evaluate full traversal before claiming real improvement. Also add the benchmark task limitation to methodology/limitations (done in generator).


## Update 2026-12-24 — v6 map-traversal task (fixes "bot barely moves")
- Root cause: the Desert dump was captured near extraction (`player_start` 13.0,19.5 vs extraction 17.0,23.0 = 5.3 m apart), so v5 episodes ended in ~9.7 s and most single-enemy scenarios saturated at 100%.
- v6 task: `sim_repo._load` now builds `m.real_loot_starts` from the dump's 23 real valuables -> 13 unique reachable spots (deduped by location, highest value kept) whose walking route to the real extraction is 18-75 m (actual 20.5-75.0 m). Each episode deterministically picks one start from episode RNG, starts there carrying that valuable's real value (500-5900), and must traverse the map to the real extraction (3 s Warning -> 5 s Extracting). Enemy spawns remain real-NavMesh randomized 6-20 m from the player; dropped loot/re-grab and all ported SMs unchanged.
- Reward/potential: reward on extraction = 2 * delivered / episode loot value (still max 2.0); potential uses `route_norm = max(60, start_route)` so progress shaping spans long routes; `run_episode` returns `loot_value`, `loot_name`, `start`, `start_dist` for diagnostics/tests.
- `train_rl_sim.py`: `EVAL_VERSION = 6`; training/eval `max_t=75.0`. New fresh run `server_v6` (server.py default, sim_live showcase path). v5 and earlier scores are NOT comparable.
- Validation: `tools/test_sim.py` passes including new `test_v6_starts_at_real_valuables_far_from_extraction` (13 starts; 10 distinct starts/5 values in 15 seeds), deterministic seeds, dropped-loot recovery (`22/60` with threat-triggered drop; test now uses max_t=120 and loot_value), PPO/shaping/checkpoint resume. Local smoke: base BC eval **+0.7424**, best **+0.850** after 5 batches (32 eps each, eval 4 eps/scenario), 1.5 s/batch; trudge trace shows agent moving from z=61 to extraction over ~23 s instead of ~10 s.
- Docs/protocols: generator/experiments add v6 protocol, update limitations and environment table; README run path `server_v6`; history v5 preserved.
- Deployed live on DollarDeploy with fresh `server_v6`; `/progress` alias still Experiments.


## Update 2026-12-24 04:15 EET — hourly check-in: v7 speed fix + #5 live parity/gate tooling
- Live check (04:15 EET): `server_v6`, eval_version 6, worker online 0 restarts, showcase online; episodes 4032 / batches 63 / elapsed 490s; base +0.6539, batch 25 +0.7310, batch 50 **best +0.8709** (last +0.8709), held-out test pending (first due eval round 5 / batch 200); train reward EMA +0.6548. Showcase ep 100 actual_map_roster t=13.8s pos (12.95,57.15), ext_dist 34.4m, MOVE_TO_COVER, carrying, hp100, 2 enemies roaming — full-map movement confirmed.
- Conversation #5 implemented (`tools/live_parity.py`, `tools/test_parity.py`, `docs/PROMOTION_GATE.md`, generated `docs/parity_report.md/.json`):
  - replays real human episodes vs simulator samples (speed/posture/damage/min-dist), reports `INSUFFICIENT` for enemies with <20 human encounters (only Headman has 29; 6 other matched enemies 1-11),
  - analyzes candidate-vs-live shadow NDJSON (None-safe action 0 handling, agreement/by-enemy/risky CONTINUE),
  - checks live C# schema/feature-count gate (v6/v7 44-feature schema v2 blocked by live 28-feature v1 C#),
  - `gate_decision()` fails closed on scenario-set mismatch, missing metrics, n<1000, survival vs both BC and rules, delivered rate + reward, plus held-out-map/parity/shadow flags.
- Claude Opus 5.6 #5 review (subscription; prompt/response verbatim in CLAUDE_CONSULTATIONS.md Consultation #3) flagged: stale player speed after CROUCH_FREEZE/loot recovery; shadow parser dropping numeric action 0; gate using delivered fraction and silently intersecting scenarios; canary lacking enable file/stop rules; C# must port exact mask/veto/hold semantics. Fixed stale speed + parser + gate in this run.
- **v7 speed fix:** `sim_repo.run_episode` now sets `speed = hypot(dx,dz)/dt` after player movement/extraction each tick (instead of leaving stale speed on crouch/freeze/loot recovery). This changes features/enemy context ⇒ bumped `EVAL_VERSION=7`, fresh `server_v7`; `test_v7_speed_is_not_stale_while_crouching` added. All `test_sim.py` checks pass (incl. 13 real valuable starts, 22/60 dropped-loot recovery, PPO/shaping/checkpoint resume). Local smoke seed7/eval2: base +0.886 (v7 definition; not comparable with v6). `test_parity.py` 5/5, `test_web.py` 4/4, `test_web_js.mjs` pass.
- Deployed v7 (`server_v7`, eval_version 7) + refreshed parity report/experiments data. Next: watch v7 validation/held-out test; need live C# 44-feature adapter + shadow logger (outside repo, not done) and held-out map before any shadow/canary; parity report needs richer 10 Hz position tracks for true replay.


## Update 2026-12-24 05:15 EET — hourly check-in #2: v7 progress + #5 shadow replay/fixtures
- Live check (05:15 EET): `server_v7`, eval_version 7, worker + showcase online, 0 restarts; status updated 03:14:47 UTC; episodes **24,960** / batches **390** / elapsed 3218.5s; base **+0.6983**; best **+0.9721** (batch 75); last validation **+0.8925**; **held-out test +0.9280** (batch 375; earlier test +0.9175 @125, +0.9130 @250); train reward EMA +0.6903.
- Validation trajectory: batch 25 .6992 → 50 .8840 → **75 .9721 (best)** → 100 .9256 → 125 .9169 (test .9175) → 150 .9506 → 175 .8846 → 200 .9098 → 225 .9212 → 250 .9005 (test .9130) → 275 .8620 → 300 .8550 → 325 .8543 → 350 .8423 → 375 .8925 (test .9280). Plateau/oscillation after batch 75; test slightly above last val at batch 375; 20 eps/scenario is noisy.
- Showcase: ep 562 robe t=22.3s pos (12.0,1.29) ext_dist 22.3m, hp100, carrying, FLEE speed 3.0 m/s; robe TargetPlayer alerted 4.8m. Full-map traversal healthy.
- #5 progress: added `tools/feature_parity_fixtures.py` + generated `docs/feature_parity_fixtures.json` (39 deterministic cases across all 8 enemy types; raw state/enemy/env/second-threat inputs; expected 44 features, mechanics mask, logits/probs/action under `decision_policy.json`; C# adapter must match features within 1e-4 and 100% mask/action).
- `tools/live_parity.py` shadow analysis now recomputes logits/probs/action in Python from logged `features`+`mask` when present and reports checked/matched/mismatched/max-logit-error (shadow log still absent live). Report now lists golden fixtures.
- `tools/test_parity.py` 7/7 (new fixture coverage and shadow recompute mismatch tests); `test_web.py` 4/4; `test_web_js.mjs` and `test_sim.py` pass. No EVAL_VERSION change (tooling/docs only; live stays server_v7).
- Deployed live; details in `docs/HOURLY_LOG.md`.


## Update 2026-12-24 06:15 EET — hourly check-in #3: v7 plateau + #5 multi-tick fixtures/manifest
- Live check (06:15 EET): `server_v7`, eval_version 7, worker + showcase online, 0 restarts; status updated 04:14:53 UTC; episodes **52,096** / batches **814** (resumed through deploy), base **+0.6983**, best **+0.9721** (still batch 75), last validation **+0.9224**, held-out test **+0.9204** (batch 750; earlier .928 @375, .921 @625), train EMA **+0.7584**.
- Recent val (625-800): .8703 (test .921) → .8549 → .9261 → .8881 → .9241 → .9342 (test .9204) → .9372 → .9224. Plateau ~.84–.94 after batch 75; best .9721 likely optimistic on 20 validation seeds; test stable ~.92, below best val peak. 20 eps/scenario still noisy — larger held-out check needed before trusting peak.
- Showcase ep 573 headman t=13.0s pos (12.5,37.24) ext_dist 14.9m, hp100, carrying, CONTINUE 3.2 m/s; headman Idle 47.6m.
- #5 progress: `feature_parity_fixtures.py` now also exports 4 multi-decision sequences (20 steps each; hard_mix/mixed/cleanup/huntsman, with t/dt and raw inputs/expected outputs) in `docs/feature_parity_fixtures.json` (39 single cases + 4 sequences). Added `tools/shadow_manifest.py` (SHA256, schema/features/options validation, live-C# gate, default-off canary enable template; never promotes; `--require-ready` exits 1 until C# matches). `test_parity.py` 8/8. No EVAL change; live stays server_v7.


## Update 2026-12-24 07:15 EET — hourly check-in #4: v7 new best + live-candidate paired gate pilot
- Live check (07:15 EET): `server_v7`, eval_version 7, worker+showcase online, 0 restarts; status updated 05:14:57 UTC; episodes **79,680** / batches **1,245**; train EMA **+0.8851**; base **+0.6983**; **best validation +1.0178** (batch 1150; prior best .9721); last validation **+0.9279**; **held-out test +1.0507** (batch 1125; earlier test .8825 @1000, .9204 @750); eval range still noisy (20 eps/scenario).
- Showcase ep 579 hard_mix t=16.4s pos (12.5,31.78) ext_dist 9.9m, hp100, carrying, CONTINUE 3.2 m/s; 5 enemies roaming/idle 43–55m away.
- Added read-only `/api/best_policy` (serves current RUN_DIR best_policy.json; useful for local parity/gate analysis; no promotion). Downloaded live v7 best policy to `data/candidates/server_v7_best_33c5f6bb.json` (sha256 33c5f6bb…, schema v2, 44 features, saved from eval_mean 1.0178 @73,600 eps).
- Added `tools/gate_eval.py`: paired held-out seeds (default 500000+), candidate vs BC vs RulesPolicy, per-scenario paired bootstrap 95% CIs, aggregate, and `gate_decision()` fail-closed check. Pilot with 20 paired seeds/scenario (600 episodes, 10.4s): candidate beats BC and rules on **9/10** scenarios (gnomes ties at max), aggregate Δreward **+0.398** vs BC / **+0.470** vs rules, Δsurvival **+0.145** / **+0.165**, worst-scenario survival drop **0.0**; notable gains headman +0.552, huntsman +0.896, actual_map_roster +0.743 vs BC; hard_mix still negative reward (-0.520) but better than BC (-0.887)/rules (-1.153). CIs wide; gate **fails closed** on n=20<1000 plus held-out-maps/parity/shadow flags. Report: `docs/gate_eval_report.md/.json`.
- `tools/shadow_manifest.py` run on live candidate → `docs/shadow_candidate_manifest.json`: eligible_for_shadow **false** (v2/44 vs live C# v1/28), canary template default off. `live_parity` report updated with live candidate (schema gate blocked; Headman still only sufficient human sample). `test_parity.py` **9/9** (new gate_eval test), `test_web.py` 4/4.
- No EVAL_VERSION change; live remains server_v7. Deployed; docs/hourly log updated.


## Update 2026-12-24 08:15 EET — hourly check-in #5: v7 best 1.026, canary gate reference + 50-pair gate pilot
- Live check (08:15 EET): `server_v7`, eval_version 7, worker+showcase online, 0 restarts; status updated 06:15:03 UTC; episodes **106,240** / batches **1,660**; train EMA **+0.8695**; base **+0.6983**; **best validation +1.0260** (batch 1500; prior 1.0178); last validation **+0.9964**; **held-out test +1.0491** (batch 1625; also 1.0491 @1500, prior 1.0507 @1125); recent validation range .81–1.03, still 20 eps/scenario noise.
- Showcase ep 571 trudge t=18.1s pos (13.49,26.78) ext_dist 5.2m hp100 carrying CONTINUE 3.2; trudge Roaming 50.8m.
- Added `tools/canary_gate.py`: reference default-off enable-file/kill-file/SHA/enemy/expiry gate, warm live fallback, per-decision threat-count/feature-age(<=200ms)/latency(<=5ms)/finite/schema checks, latch-off on exception/NaN/schema error until manual reset; `CanaryMonitor` randomized arms + stop rules (2 candidate deaths in first 10, >=20% value drop after 20/arm). 10/10 parity tests pass. Documented in PROMOTION_GATE.
- Refreshed live candidate via `/api/best_policy`: sha `5edfc5d3…`, eval_mean 1.026 @96,000 eps → `data/candidates/server_v7_best_5edfc5d3.json`; old candidate removed; regenerated `docs/shadow_candidate_manifest.json` (eligible false: v2/44 vs C# v1/28), `docs/parity_report.*`, and `docs/gate_eval_report.*`.
- **50 paired held-out seeds/scenario pilot** (1500 episodes, 22.4s): candidate vs BC vs Rules — aggregate Δreward **+0.3695** vs BC / **+0.4324** vs rules, 9/10 scenarios better (gnomes reward -0.030 [-.054,-.011] but survival/delivery equal 1.0); Δsurvival **+0.14 / +0.162**, worst-scenario drop 0.0; notable headman +.630, huntsman +.688, actual_map_roster +.827, mixed +.482, cleanup +.467 vs BC; hard_mix still negative (-.480) but better than BC (-.628)/rules (-.808). CIs narrower; gate fails closed on n=50<1000 + held-out maps/parity/shadow flags.


## Update 2026-12-24 09:15 EET — hourly check-in #6: v7 best 1.069, human telemetry track calibration, refreshed candidate gate pilot
- Live check (09:15 EET): `server_v7`, eval_version 7, worker+showcase online, 0 restarts; status updated 07:14:56 UTC; episodes **132,800** / batches **2,075**; train EMA **+0.7968**; base **+0.6983**; **best validation +1.0690** (batch 2025; prior 1.026); last validation **+0.9886**; **held-out test +0.9713** (batch 2000; earlier .9682 @1875; down from 1.0491 @1625); validation still oscillates ~.89–1.07.
- Showcase ep 581 trudge t=26.7s at extraction (Extracting, ext_dist 2.0m, carrying false, hp100, CONTINUE); trudge Roaming 54.2m.
- Added `tools/human_track_parity.py` + generated `docs/human_track_parity.md/.json`: aligns real metalport actions with 2Hz entities over last 200MB; near-enemy human samples: gnome 379, robe 130, huntsman 97, snatcher 89 (sufficient >=50), cleanup 22 insufficient. Calibration gaps: human speed lower (1.14–2.06 vs sim 1.72–3.20 m/s) and human crouch much higher (0.37–0.92 vs sim ~0.0–0.26); levels differ from Desert (Manor/Arctic/Suburb), so calibration only, not engine parity.
- Refreshed live candidate via `/api/best_policy`: sha `b993e594…`, eval_mean 1.069 @129,600 eps → `data/candidates/server_v7_best_b993e594.json` (old removed); updated manifest/parity/gate reports. **50 paired held-out seeds/scenario pilot** (1,500 eps, 22.1s): better than BC on 10/10 scenarios, rules on 9/10 (gnomes ties); aggregate Δreward **+0.397** vs BC / **+0.460** vs rules; Δsurvival **+0.146 / +0.168**, worst drop 0.0; hard_mix still negative (-.362) but better than BC (-.628)/rules (-.808). Gate fails closed on n=50<1000 + held-out maps/parity/shadow.
- Tests: `test_parity.py` **11/11** (new human track fixture extraction), `test_web.py` 4/4, `test_web_js.mjs`, `test_sim.py` pass. No EVAL change; live remains server_v7.


## Update 2026-12-24 10:15 EET — hourly check-in #7: v7 plateau ~.99, simulator shadow replay pipeline validated
- Live check (10:15 EET): `server_v7`, eval_version 7, worker+showcase online, 0 restarts; status updated 08:15:27 UTC; episodes **159,872** / batches **2,498**; train EMA **+0.7874**; base **+0.6983**; best **+1.0690** (batch 2025, unchanged); last validation **+0.9939**; **held-out test +1.0178** (batch 2375; prior .9713 @2000, .9525 @2250); validation oscillating .91–1.06.
- Showcase ep 584 huntsman **completed**: episode_done true, alive, delivered 1900, reward +1.917, t=27.8s, hp100, extraction Extracting ext_dist 2.6m; huntsman Roaming 59.1m.
- Added `tools/shadow_sim.py` + generated `docs/shadow_sim_report.md/.json` + `docs/shadow_sim_sample.jsonl`: runs live BC+veto baseline while evaluating candidate in shadow on same features, emits the live shadow-log schema (features/mask/logits/probs/candidate_masked/live_final/veto_reason/hashes), analyzes via `live_parity.py` including Python recompute. Actual run (seeds 500000+, 1 ep/scenario = 9 episodes, 188 decisions, 0.11s): candidate sha b993e594 vs BC+veto agreement **83.5%**, risky candidate CONTINUE **0**, recompute **188/188 matched**, max logit err **2.7e-6**; by enemy: snatcher 99.3% (136), huntsman 37.5% (48; live MOVE_TO_COVER -> candidate FLEE mostly), robe/trudge 100% (2 each). Heuristic canary suggestion **snatcher** (not promotion). Fixed live_parity recompute to compare masked candidate action rather than raw argmax.
- `test_parity.py` **12/12** (new shadow_sim end-to-end test), `test_web.py` 4/4, `test_web_js.mjs`, `test_sim.py` pass. No EVAL change; live remains server_v7.


## Update 2026-12-24 11:15 EET — hourly check-in #8: plateau ~.99/1.04, C# adapter spec, 100-pair gate pilot
- Live check (11:15 EET): `server_v7`, eval_version 7, worker+showcase online, 0 restarts; status updated 09:15:05 UTC; episodes **186,432** / batches **2,913**; train EMA **+0.7880**; base **+0.6983**; best **+1.0690** (unchanged); last validation **+0.9911**; held-out test **+1.0395** (batch 2875; earlier 1.0669 @2625, 1.0395 @2750); validation plateau ~.90–.99, test ~1.04–1.07.
- Showcase ep 581 trudge t=21.0s pos (14.0,24.73) ext_dist 3.5m hp100 carrying CONTINUE 3.2; trudge Idle 52m.
- Added `docs/CSHARP_ADAPTER_SPEC.md`: exact v2 loader rules, threat ranking/danger_score, all 44 feature formulas, full veto mask order, 0.35s hold/option execution, and acceptance checklist against `docs/feature_parity_fixtures.json`; test in `test_parity.py` asserts every feature/option is documented. `test_parity.py` **13/13**.
- Expanded paired gate pilot to **100 paired held-out seeds/scenario** (3,000 eps, 44.2s) for candidate sha b993e594: 10/10 scenarios better than BC, 9/10 better than rules; Δreward **+0.342** vs BC / **+0.377** vs rules; Δsurvival **+0.137 / +0.155**, worst drop 0.0; hard_mix -0.173 (better than BC -0.349/rules -0.500); trudge-vs-BC CI crosses 0. Gate fails closed on n=100<1000 + held-out maps/parity/shadow. Reports refreshed (`docs/gate_eval_report.md/.json`, `docs/parity_report.*`).
- No EVAL change; live remains server_v7.


## Update 2026-12-24 12:15 EET — hourly check-in #9: held-out alternate dump exposes generalization gap
- Live check (12:15 EET): `server_v7`, eval_version 7, worker+showcase online, 0 restarts; status updated 10:15:01 UTC; episodes **213,120** / batches **3,330**; train EMA **+0.8468**; base **+0.6983**; best **+1.0690** (unchanged); last validation **+1.0118**; held-out test **+1.0239** (batch 3250); validation ~.86–1.01 oscillating, test ~1.02–1.04.
- Showcase ep 581 trudge t=12.0s pos (12.5,52.9) ext_dist 30.2m hp100 carrying CONTINUE 3.2; trudge Roaming 27.4m.
- Added `eval_maps/desert_dump_20261223T160229Z.json` (alternate real Desert dump from local bot maps: different nav/door snapshot, extraction (5,-12.5), 26 loot starts 21–72.5m) and `load_latest_real_map(map_dir, force)` + `gate_eval.py --map-dir/--out-prefix`.
- **Critical result:** 50 paired seeds/scenario on alternate dump (1500 eps, 46.8s; `docs/gate_eval_heldout_dump_report.md/.json`): candidate aggregate Δreward **-0.024 vs BC** (only 6/10 scenarios better; headman -0.350, actual_map_roster -0.334), +0.016 vs rules; Δsurvival +0.040 vs BC (worst scenario -4 pts) / +0.062 vs rules. Candidate does **not** beat BC on this alternate dump — clear overfit to the training dump/extraction layout; gate fails both numerically and on sample size/held-out level. Next simulation work should train/augment across multiple dumps or maps.
- Tests: `test_parity.py` **14/14** (held-out dump loader test), `test_web.py` 4/4, `test_web_js.mjs`, `test_sim.py` pass. No EVAL change; live remains server_v7.


## Update 2026-12-25 21:00 EET — v8 multi-dump training intervention (while user plays)
- Live v7 unattended state at 20:55 EET: worker+showcase online, 0 restarts, **1,089,600 episodes / 17,025 batches** (~32h process elapsed), base +0.6983, **best +1.1065 (unchanged, plateaued)**, last +1.0569, **held-out test +1.0040**, train EMA +0.7366; hard_mix still weakest (val .70/.40 +.072; test .50/.25 -.635). Hourly automation ended after 12:15 EET Dec24; no commits since `bbc8459`.
- Root issue from Dec24 audit: v7 overfits the single training dump (on alternate eval_maps dump: Δreward -0.024 vs BC, only 6/10 better). Started **v8 multi-dump training**:
  - Added `maps_multi/` with **8 real Desert dumps** (`desert_01..08`), excluding held-out `eval_maps/desert_dump_20261223T160229Z.json` and using varied nav/doors/extraction/loot snapshots (loot starts 8–21 per dump, grid 126–185 cells).
  - `sim_repo.set_multi_maps_dir(dir)` + lazy `REPO_SIM_MULTI_MAPS_DIR`: `get_map(seed)` deterministically rotates `seed % len(maps)`; `load_latest_real_map()` still returns primary default map for metadata/UI; snapshots include `map_source`, `map_label`; map-renderer geometry cache keys include `map_source`.
  - `server.py`: default RUN_DIR **`server_v8`**, passes `REPO_SIM_MULTI_MAPS_DIR=maps_multi` to RL worker and showcase subprocesses; `sim_live.py` best_policy path `server_v8`.
  - `train_rl_sim.py`: **`EVAL_VERSION=8`**, status adds `multi_maps`; gate_eval handles multi maps (`multi:N dumps`) and disables multi for held-out dump (`--map-dir`).
  - Generator/experiments: v8 protocol/methodology/limitations updated; README path server_v8; **v8 scores not comparable with v7 or earlier**.
- Tests: `test_parity.py` **15/15** (multi-map rotation/isolation), `test_sim.py`, `test_web.py` 4/4, `test_web_js.mjs` pass. Local v8 smoke (3 batches × 24 eps, eval 2 eps/scenario): base **+0.4941**, best +0.4993, `multi_maps: 8`.
- Deployed `server_v8` to DollarDeploy while user plays locally; no game/RepoBot/stream processes touched.


## Update 2026-12-25 22:15 EET — v9 loop fixes after individual-run audit (cover/flee chattering)
- Audit of 30 live-candidate episodes across 8 dumps found 6/30 timeouts alive with ~240m paths in 2–5m areas: MOVE_TO_COVER↔CONTINUE flip every 0.35s while cover target 1–3m away; some FLEE↔CONTINUE flips against passive/unaware far enemies; timeout reward only ~-0.18.
- Fixes in `sim_repo.py`:
  - **Cover commitment/hysteresis:** once MOVE_TO_COVER chosen, commit to target up to 4s until within 0.4m; 0.8s crouch dwell after reaching; current cover cell allowed in `nearest_cover` (no adjacent-cell bounce).
  - **Passive far-enemy mask:** unaware, non-aiming, non-investigating enemies >3m only allow CONTINUE (no cover/freeze/flee chattering); lookunder close-range rule still runs first; gnome rules unchanged.
  - **Timeout penalty:** alive timeout with no delivery and no extraction active now reward **-0.5** (was 0.05) minus time/hp costs.
- Regression tests added (`test_passive_far_enemy_only_allows_continue`, `test_timeout_no_delivery_is_penalized`, `test_cover_chatter_regression_snatcher`); `test_sim.py` all pass, `test_parity.py` 15/15, `test_web.py` 4/4, JS pass.
- Re-tested 30 flagged-distribution episodes with old v8 candidate: delivered **13→18/30**, timeouts **6→1/30**, avg reward **+0.023→+0.361**; snatcher/huntsman previously 75s loops now deliver (e.g. snatcher 704000 t=13.9s deliver, huntsman 703262 deliver).
- **EVAL_VERSION=9**, fresh **`server_v9`**, sim_live path server_v9, README/generator/experiments protocol and limitations updated. Local v9 smoke (multi 8): base +0.4723. Deployed while user not playing.


## Update 2026-12-25 22:30 EET — validated C# reference adapter for schema v2/v9 mask
- Added `cs/RepoSimParity/` (.NET console reference): implements 44-feature schema v2 feature extraction, v9 mechanisms mask (incl. passive far-enemy CONTINUE-only rule), v1→v2/v2 policy loader (tanh MLP, masked softmax/argmax) and fixture runner.
- Regenerated `docs/feature_parity_fixtures.json` for v9 mask (38 cases across 8 enemy types + 4 sequences = 75 steps). `dotnet run --project cs/RepoSimParity -c Release -- docs/feature_parity_fixtures.json` -> **failures=0** (features ≤1e-4, 100% mask, logits/probs/action match).
- Added `test_csharp_reference_adapter_matches_fixtures` to `test_parity.py` (16/16). Still to wire into live `repo-telemetry/bot/RepoBot/BotController.cs` feature extraction + NeuralDecision runtime loader (live game not running; C# core now proven against Python fixtures).


## Update 2026-12-25 22:35 EET — v10: enemy coverage, mechanics, real-data calibration, map split
- **Enemy coverage**: added `tools/repo_enemies_new.py` with 10 more ported state machines: AnimalSM (`EnemyAnimal`), RunnerSM/Reaper (`EnemyRunner`), ValuableThrowerSM/Rugrat (`EnemyValuableThrower`), SlowMouthSM/Spewer (`EnemySlowMouth`), DuckSM/Apex Predator (`EnemyDuck`), TickSM (`EnemyTick`), ThinManSM/Shadow Child (`EnemyThinMan`), CeilingEyeSM/Peeper (`EnemyCeilingEye`), ElsaSM big-form (`EnemyElsa`), OoglySM (`EnemyOogly`, simplified). `tools/enemy_calibration.py` generated `docs/enemy_calibration.{json,md}` from real local telemetry + 27 dumps: **94.1%** of telemetry enemy instances and **96.6%** of map-dump enemy presence now have a dedicated SM; remaining roster (Gambit, Heart Hugger, Birthday Boy, etc.) maps to conservative profiles; unknown names map to `unknown` (never silently `headman`). Damage/health/speeds calibrated from telemetry where available (e.g. Tick/Reaper 10, Headman 50, Gnome 10, Huntsman 100, Animal 2; human walk/carry/sprint medians 1.86/1.98/4.95 -> sim 2.1/2.0/4.7 m/s).
- **Mechanics**: noise/sound investigate (sprint 8 m, walk 4.5 m, crouch 1 m; SMs `hear_noise`); extraction-phase enemy convergence via EnemyDirector-style `random_goal` bias + investigate calls; Rugrat steals held/dropped loot and throws it back at 75–90% value; explosions damage nearby loot (50% dropped / 30% carried); Tick latches while carrying and detaches when loot dropped (grab beam ends); Shadow Child 50 dmg + forced drop; Peeper 3 s wait then 2 dmg/s until LOS break; unknown-enemy fail-safe; fixed look-under/passive mask deadlock (no empty mask for unaware Trudge/Robe inside danger radius).
- **Map audit/split**: `tools/make_map_split.py` -> `docs/MAP_AUDIT.md` + `docs/map_split.json`. 27 Desert dumps audited: **4 partial dumps rejected** (<95% extraction-reachable navmesh: 135514 82%, 141641 80%, 142817 48%, 152315 82%). **18 train dumps** (`maps_train/`) + **5 held-out dumps** (`eval_maps/`: 143920, 151523, 152745, 160229, 160710). Loader now only accepts loot starts/spawn candidates reachable from extraction.
- **Eval/tooling**: `gate_eval.py` now supports multi-held-out dump rotation (`--map-dir eval_maps` -> 5 held-out maps), scenario subsets (`--scenarios`) and parallel workers (`--workers`); `--map-dir` held-out check passes when >=5 dumps. C# reference parity updated: **127 cases across 31 enemy types + 6 sequences (118 steps), failures=0**. Tests: `test_sim.py` all pass (new SM/unknown/noise/tick/peeper/rugrat tests), `test_parity.py` 17/17, `test_web.py` 4/4, JS pass.
- **v10 live**: `EVAL_VERSION=10`, fresh `server_v10`, `maps_train/` 18 dumps, 21 scenarios. Local smoke base +0.169; deployed commit `d12d814`; live worker+showcase online 0 restarts, eval_version 10, multi_maps 18, enemy_types 31, base eval **+0.1766**. v10 scores are not comparable with v9 or earlier.
- **Still open**: live C# v2 adapter/shadow/canary (needs repo-telemetry wiring); exact prefab constants for generic enemies (Gambit/Heart Hugger/Birthday Boy), small Elsa/petting, exact sound model; distinct held-out level; 1000 paired episode gate expectations (v10 gate pilot run/report pending).


## Update 2026-12-26 13:00 EET — v11 realism audit + honest evaluation
- Wrote `tools/realism_examples.py` -> `docs/REALISM_EXAMPLES.md/.json`: 8 deterministic example episodes on the 5 held-out dumps audited against decompiled code + telemetry (Huntsman 100-dmg shot + cover survivor, Rugrat steal/throw loot value loss, Tick latch drain, Shadow Child 50 + forced drop, Peeper 3 s/2 dps gaze, extraction noise investigate, actual_map_roster recorded positions) plus calibration tables and explicit known-deviation list.
- **Realism fixes**:
  - Huntsman shot damage **60 → 100** (telemetry `player_damaged` Huntsman event = 100; code only references HurtCollider prefab).
  - **Removed invented walking/sprint noise** (v10 8/4.5/1 m had no decompiled source). Replaced with real `SemiFunc.EnemyInvestigate` events: extraction activation **20 m** (`ExtractionPoint.StateWarning`), loot drop 3 m, thrown-loot impact 5 m, explosion 10 m; added `hear_noise` to Robe/BombThrower/Beamer SMs and kept set `noise_pos` in Investigate.
  - Speeds aligned: Spewer GoToPlayer **8 m/s** (`OverrideAgent(8f,8f)` literal), Headman Chase/ChaseSlow **4.2 m/s** / Roam 1.0 (telemetry 3.89/3.98 med, 4.29/4.28 p90), Runner roam 1.0, BombThrower roam 1.0 / fast 2.0 (`OverrideAgent(2f,15f)`), Beamer default 0.8 (telemetry p90 1.51 with 2x fast), Hunter patrol 1.2, player walk/carry/sprint **2.0/2.0/4.9** (human medians 1.86/1.91/4.96).
  - Tick total stolen health capped at **100** (`EnemyTickAnim.maxHealth=100` code default).
  - `actual_map_roster` now spawns each dump's own recorded `enemies_at_dump` at recorded positions instead of a default-map roster placed ahead of the player.
  - Removed artificial extraction-phase random-goal bias / 35 m investigate convergence (replaced by real 20 m extraction noise).
- **Honest evaluation**: `train_rl_sim.py` now saves Rules baseline (`rules_eval_mean`/`rules_eval`), guards best-checkpoint selection with a per-scenario survival floor vs BC/Rules (1 SE guard, logs `GUARD ... skipped`), runs periodic `test_eval` on the **5 held-out dumps** (`eval_maps/`) instead of training maps (restoring sim_repo map globals), writes status at startup, and server defaults to 30 eval episodes/scenario / eval every 50 batches.
- Tests: `test_sim.py` all pass (new calibrated constants/noise handlers/actual-roster positions/tick 100 cap), `test_parity.py` 17/17, C# reference **127 cases across 31 types + 6 sequences / 105 steps, failures=0**, `test_web.py` 4/4, JS pass. Local v11 smoke: base +0.243, rules +0.086, heldout test +0.359 (3 eps/sc, noisy).
- **EVAL_VERSION=11**, fresh **`server_v11`**, sim_live path server_v11; docs/generator/web/README/PROMOTION_GATE/CSHARP spec updated. gate pilots from v10 remain archived; v11 fresh training must re-gate.


## Update 2026-12-26 20:35 EET — v12 Snatcher safety mask + warm-start from v11 candidate
- Diagnosed v11 best-checkpoint blockage using latest live policy (`/api/latest_policy`, new endpoint): at 119,744 eps, val +0.4445 vs base +0.3861, heldout-dump test +0.4594, but guard rejected due to **Snatcher survival 0.50 vs BC 0.70** (reward -0.17 vs +0.05). Local 100-seed trace: candidate used FLEE 74% of alerted ticks vs BC CROUCH_FREEZE 72% / MOVE_TO_COVER 27%; deaths mostly FLEE in the open.
- Fix: **Snatcher safety-mask rule** (`veto`): if `nm=="snatcher" && alerted && cover_avail && opt==3` → 2 (MOVE_TO_COVER); without cover FLEE stays allowed. Grounded in Snatcher front punch ~5 m / back kick ~2.2 m and docs counter-play (break LOS/cover). C# parity updated/validated (127 cases/31 types + 6 seq/97 steps, failures=0). On 100 held-out-equivalent Snatcher seeds candidate survival **58→70/100** (BC 72), reward **+0.21→+0.349** (BC +0.368), actions now nearly identical to BC (CROUCH 69%, COVER 30%).
- **v12**: EVAL_VERSION 12, fresh `server_v12`, warm-start from `data/candidates/server_v12_init.json` (v11 latest candidate, 119,744 eps) while BC baseline stays `data/decision_policy.json`; survival guard relaxed from 1.0→1.5 SE (30 eps/scenario → 0.137) to avoid rejecting noise-level dips like Huntsman 0.30 vs 0.37; the 1000-episode held-out gate remains the promotion judge. Added `--init-policy`; server passes env/default init candidate.
- Local v12 smoke: base BC +0.076, rules +0.049, warm start +0.173 (2 eps/sc, noisy). Docs/generator/web/README/PROMOTION_GATE/CSHARP spec updated. Full 21-scenario × 1000-ep × 5-heldout-dump gate on the v12 init candidate launched.


## Update 2026-12-26 20:33 EET — v12 numeric gate PASS (only live parity/shadow open)
- Full 21-scenario × 1000 paired eps × 5 held-out dumps (63,000 eps, 341s) on `data/candidates/server_v12_init.json` (v11 latest weights + Snatcher FLEE→cover mask): **all numeric gate checks PASS** — delivered 0.671 vs BC 0.652 / rules 0.562; reward +0.584 vs BC +0.512 / rules +0.217; worst scenario survival drop 2.0 pts (limit 2; Oogly borderline -2.0 pts, reward -0.094); held-out maps 5/5. 16/21 scenarios beat BC, 20/21 beat Rules. Report: `docs/gate_eval_v12_init_report.md`.
- Remaining gate failures: `live_log_parity_ok` (live C# still v1/28 schema; need v2 adapter port) and `shadow_reviewed` (no shadow logger/enable file/review yet). No automatic promotion.
- Live `server_v12` deployed and training from candidate: base BC +0.3902, Rules +0.1285, warm-start best +0.4916, guard 0.137, 0 restarts. Live latest policy endpoint `/api/latest_policy` added.


## Update 2026-12-27 16:46 EET — v12 best gate passes numeric checks with stronger margin
- v12 trained overnight to 328,384 eps / 5,131 batches, 0 restarts; base +0.3902, rules +0.1285, best val +0.5271 (291,200 eps, candidate `data/candidates/server_v12_best_e24ec35f.json`), heldout test +0.5573.
- Full 21-scenario × 1000 × 5-heldout gate (`docs/gate_eval_v12_best_report.md`): delivered 0.672 vs BC 0.652 / rules 0.562; reward +0.597 vs BC +0.512 / rules +0.217; worst survival drop 1.1 pts (limit 2); held-out 5/5. All numeric checks PASS; 15/21 scenarios better reward than BC, 19/21 vs Rules; Oogly is only notable negative (reward -0.052, survival -1.1 pts).
- Still FAIL only `live_log_parity_ok` (live C# v1/28 schema; needs v2 adapter) and `shadow_reviewed` (live shadow logger/review/canary). No live bot changes.

## Update 2026-12-27 22:20 EET — C# v2 adapter + shadow logger in RepoBot (offline only)
- repo-telemetry (not a git repo; source snapshot `bot/RepoBot-src-20261227.tar.gz`): new `RepoSimPolicyV2.cs` (44 features, v12 mask, ranking, loader), new `ShadowPolicy.cs` (logging only, `AI/EnableShadowPolicy` default false), small read-only hooks in `Plugin.cs` and `BotController.cs`, new `bot/tests/RepoBot.Tests`.
- Parity against the real v12 candidate: 936 decisions + 224 frozen fixtures + 200 rankings, failures=0. The old fixtures' logits come from a zero-padded v1 net, so they could not test v12 weights; `docs/feature_parity_v12_candidate.json` does.
- `live_parity.py` replays each shadow row from its raw input and counts encounters, rounds and maps per enemy. `shadow_manifest.py --require-ready` exits 0 (shadow only).
- **Not verified:** anything on live game input. The new DLL is built but not installed, and no shadow row exists. `live_log_parity_ok` and `shadow_reviewed` still fail. Canary control is not built.
- Finding, not changed: the game's "Bella" is `EnemyTricycle`; the simulator models that name with the Clown (`EnemyBeamer`) state machine.
- Next: install with `bot/scripts/build_and_install.sh`, set `EnableShadowPolicy = true`, play, run `python tools/live_parity.py --write`.

## Update 2026-12-28 — v13: enemy values read from the game, blind Huntsman, footsteps
- `tools/prefab_values.py` reads sight, hearing, speed and damage from the installed game (read-only) into `docs/PREFAB_VALUES.md`. Many earlier APPROX values were wrong: Robe hits 100 (was 35), Oogly 4 (25), Elsa 5 (20), Reaper look-under 10 (30), Gnome speed 2.6-3.0 (1-2) with one hit per swing.
- Huntsman has no EnemyVision: noise (range x5) and touch only. Footsteps restored (v11 removed them by mistake). Trudge, Headman, Snatcher and Gnome now hear noise. Robe accelerates while watched (EnemyRobe.MoveTowardPlayer).
- Mask v13: Trudge/Robe allow CONTINUE and MOVE_TO_COVER (before: FLEE in 100% of decisions). Reaper keeps the FLEE rule. Policies save `mask_version`; the bot's C# mask and its frozen fixtures are still v12.
- EVAL_VERSION 13, run `server_v13`, warm start `server_v12_best_e24ec35f.json`. Scores are not comparable with v12.
- Open: Headman bite 10 (prefab) vs 50 (one logged hit), kept at 50. The option set has no crouch-walk, although silent movement is the counter to the Huntsman. Generic profiles remain for Birthday Boy, Heart Hugger and Gambit. The game's Bella is EnemyTricycle; the simulator still uses the Clown for it.
- Next: 1000-episode held-out gate on the v13 best, then port the v13 mask to C#.

## Update 2026-12-30 — v14: the player can sneak, sprint, slide, jump, tumble and hide
- Options 5-10 appended (`SNEAK`, `SPRINT`, `SLIDE`, `JUMP`, `TUMBLE`, `HIDE`); 0-4 keep their meaning. Rules and possibility checks: `docs/CSHARP_ADAPTER_SPEC.md` section 4. Values come from PlayerController/PlayerAvatar/PlayerTumble and the player prefab, checked against human telemetry (crouch 0.98 m/s, slide 4.66 m/s, tumble stops after about 0.9 s, loot does not slow walking, sprinting or crouching).
- Stamina was wrong: 4 s of sprint, then 1 s delay and 20 s to refill (was 5 s and 4 s). FLEE therefore got weaker, as in the game.
- Crawling = crouching where standing is blocked. Seen after 20 sightings instead of 10 for most enemies; look-under attacks now need a crawling player (`SemiFunc.EnemyLookUnderCondition`), not just a crouched one.
- Crawl and hop spots come from the dump's static collider boxes (`_vertical_layers`); the dumps' `crawl_triggers` lists are empty.
- Cleanup Crew: no proximity fuse, 3 m blast (was 5 m), the bomb hops 2.9 m per second and stays put within 2 m, one bomb at a time. The mask no longer bans walking on near it.
- Older policies load unchanged (missing outputs are padded and never chosen). Training warm-starts from `server_v13_best_47a73f0b.json`; each new option starts as a rarer copy of its nearest old one.
- EVAL_VERSION 14, run `server_v14`. Scores are not comparable with v13. The bot's C# copy is still v12/five options, so a v14 policy cannot be shadow-logged yet.
- Not modeled: loot breaking while sprinting or tumbling, the uranium cloud, bomb bounces, sprinting with no enemy near. Plan: `docs/ROADMAP.md`.


## Update 2026-12-30 — v15: every enemy runs its own game code
- **New file `tools/repo_enemies_v15.py`**: 15 state machines from the decompiled scripts. The 12 stand-ins (Gambit, Heart Hugger, Mentalist, Birthday Boy, Bowtie, Banger, Hidden, Upscream, Virus, Chef, Headgrab, Loom), Bella (`EnemyTricycle`; before, it ran the Clown's code) and full ports of Elsa and Oogly. The type `clown` is new and keeps `BeamerSM`.
- **Player effects**: `knock`, `drag` and `hold` in `run_episode`; a knocked player keeps the loot and cannot choose an action (`option: KNOCKED` in snapshots). `hurt()` applies the game's savingGrace rule (25 or less cannot kill from 6-20 health; Tick excepted).
- **Older enemies**: roaming points now use each script's `LevelPointGet` range (10-25 m, or 5-15 m) instead of 3-9 m, and leaving goes 30-50 m away. `_BaseSM.enter` resets the stuck timer; before, the Clown stopped roaming the moment it started.
- **Not modeled**: petting Elsa, grabbing enemies, Virus pop-ups, Gambit's money bag, Headgrab collecting dead players' heads, enemies coming back after they despawn, balloons popped by anything but the player, held loot knocked out of the hand when an enemy hits the loot itself (force 5 or more; needs hands).
- **APPROX**: when a landing counts as a hard impact, Bella's attack speed, Oogly's dive acceleration, the moments inside an attack animation, gas ball flight, shock wave reach, contact distances.
- `EVAL_VERSION=15`, run `server_v15`, warm start `data/candidates/server_v14_best_f40b73e9.json` (v14 best after about 24 minutes, validation +1.028, start was +0.757). The option mask is unchanged (`MASK_VERSION` 14).
- **Next**: 1,000-episode held-out gate for the v15 best, then the C# copy of the v14 options plus the state flags in `V15_COMPONENTS`, logging only.

## Update 2026-12-30 — v16: hands and fighting, new page
- **New `tools/repo_fight.py` and `data/valuables.json`**: health, weight class and slam damage of all 31 enemies, 8 weapons, weight and fragility of 197 valuables, all from the installed game.
- **Three options** (11-13): `THROW_LOOT`, `SLAM`, `WEAPON`. `MASK_VERSION=16`; older policies still load and never get them. The 44 features are unchanged. Half the episodes start with one random weapon (APPROX), from its own random stream.
- **Corrections**: Headman's 50 is confirmed by his bite animation (the prefab's 10 is for biting loot). Robe's look-under attack does 50 and a 2 s knock-down, not 100.
- **Page**: full-height map, side panel with action, health, hands, enemies and event log; hits, shots, noise and dropped loot are drawn on the map. Names live in `web/labels.js`.
- `EVAL_VERSION=16`, run `server_v16`, warm start `data/candidates/server_v15_best_053846dc.json`. Scores are not comparable with v15.
- **Next**: carts, healing, grenades and picking up weapons (v16b); 1,000-episode held-out gate; C# copy of the options, logging only.
