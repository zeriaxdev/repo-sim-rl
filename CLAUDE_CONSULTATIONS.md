# Claude Opus 5.6 consultations — repo-sim-rl

This file records consultations with Claude Opus 5.6 (via local `claude` CLI) about
the 2D real-map RL lab. Prompts and responses are kept for traceability; edits from
each consultation are tracked in `HANDOFF.md` and git history.

---

## Consultation #1 — 2026-12-24 03:00 EET (before v4 fixes)

### Our message to Claude
> You are advising on ~/src/repo-sim-rl (read HANDOFF.md and tools/sim_repo.py, tools/repo_enemies_extra.py, tools/train_rl_sim.py if useful). It is a 2D real-map RL lab for RepoBot. Current state: evaluation_version 3 with ported SMs (Trudge/Robe/Headman/Huntsman/Snatcher/Cleanup Crew/Clown/Gnome/ExtractionPoint + EnemyVision); fresh DollarDeploy run server_v3 improved base eval +0.672 -> best +1.317 by batch25. Latest eval: trudge surv1/deliv0, robe .8/.45, headman 1/1, huntsman 1/1, snatcher 1/1, gnomes 1/1, cleanup 1/1, mixed 1/1, hard_mix .75/0, actual_map_roster 1/1. Give me the 5 highest-impact concrete improvements (algorithm, reward, scenario/observation features, realism vs decompiled game, eval rigor) to make the 2D sim substantially more like the real R.E.P.O. and produce a policy worth shadow/canary testing in live RepoBot. Be concise, actionable, point to exact files/functions where possible. Do not edit any files.

### Claude Opus 5.6 response
> **Start with #1 and don't promote anything from `server_v3`.** The 1/1 scores aren't evidence of a good policy yet, because the 20 eval "seeds" are nearly the same episode. I read the simulator and trainer code but ran nothing and didn't check the decompiled C#.
>
> **1. Make episodes and eval vary** (`sim_repo.py`: `get_map`, `run_episode`, `new_enemy`)
> - **Problem:** `get_map(seed)` ignores the seed when a real map exists. Player spawn, extraction and enemy spawns (`spawn_pts[i % len]`) are then fixed. Each enemy's RNG is seeded from its position, so it repeats too. Only roam goals vary.
> - **Problem:** `best_policy.json` is selected on the same seeds it is reported on.
> - **Fix:** Load every MapDump, and randomize start, extraction, spawns, HP, stamina, loot value and enemy phase. Seed enemies from the episode RNG. Split into train, validation and test, with whole maps held out for test. Use 200+ test episodes per scenario and report confidence intervals.
> - **Crash to fix too:** line 595 uses an undefined `ez` (should be `ex_z`). The random-placement fallback will raise `NameError`.
>
> **2. Let the bot recover dropped loot** (`run_episode`, `veto`)
> - **Problem:** this explains Trudge 1/0 and probably hard_mix .75/0. `veto` forces FLEE for Trudge within 15 m, even when it isn't alerted. FLEE drops the loot, sets its value to 0, and nothing can pick it up again. More training can't fix that.
> - **Fix:** Keep dropped loot as a world object with position and value, and add re-grab to the CONTINUE objective. Apply this to `_drop_item` (Snatcher) too. Allow CONTINUE around an unalerted or distant Trudge, and allow fleeing while carrying. Next, use `real_valuables` for multi-item hauls with mass-based speed and break damage.
>
> **3. Fix learning credit** (`train_rl_sim.py`: `choose`, `accumulate_grads`, `main`)
> - **Problem:** every decision in an episode gets the same advantage. The gradient also treats the epsilon-mixed probabilities as the softmax, so it is biased.
> - **Fix:** Use masked PPO with a value network and GAE. Store the true behavior log-probability, and replace epsilon with entropy. Add per-step rewards for HP loss, loot value lost or recovered, and path progress to the objective. Use potential-based shaping for progress so it can't be farmed. Scale the delivery reward by value delivered.
>
> **4. Match what the live bot can perceive** (`features`, `run_episode` ctx, `VisionModel`)
> - **Problem:** the policy sees only the nearest enemy, so a gnome can mask a Huntsman aiming from farther away. `on_screen` is always `True`, and vision has no facing or view cone.
> - **Fix:** Pick the primary threat by danger, not distance. Add a second-threat slot, time since last seen, attack phase, loot distance and extraction state. Add enemy heading, a view cone, real `on_screen`, and noise events for sprinting, impacts and drops. Check Huntsman first, since I recall it hunting by sound in the real game. Randomize reaction delay, missed detections, speeds and damage timing.
> - **Compatibility:** features 7 and 27 already changed meaning from the original policy. Version the schema and have the live C# reject mismatches.
>
> **5. Calibrate against live logs, then gate promotion** (new replay check, plus `deterministic_eval`)
> - **Parity:** replay logged live encounters through the state machines. Compare notice time, attack timing, hit rate, chase duration and player speed. Run identical states through the Python and C# features and masks, and require matching actions.
> - **Shadow:** log the candidate's choice beside the live action without executing it. Review disagreements by enemy type.
> - **Canary:** begin with one enemy type, a kill switch and automatic fallback to the current policy.
> - **Suggested gate:** on held-out maps, beat both `RulesPolicy` and the BC policy on delivered value, with no scenario's survival more than 2 points worse.
>
> **Order of work**
> 1. Do #1 and #2, bump `EVAL_VERSION` to 4, and re-score the BC, rules and `server_v3` best policies. **Expect the scores to drop.**
> 2. Do #4 before #3, so you train once on the final observation schema.
> 3. Retrain, then run #5.
>
> I'd need roughly a minute to write the #1 and #2 patch, plus test and eval time I haven't measured.
>
> **Next:** reply "do 1 and 2" and I'll patch them, with one check that different seeds produce different episodes and one that dropped loot can be delivered.

### What we implemented from Consultation #1 (v4)
- **#1 (partial/lean):** fixed `ez` NameError; per-episode enemy RNG seeded from episode RNG rather than spawn position; real-map enemy spawn selection now shuffles/draws from real navmesh candidate points instead of fixed `spawn_pts[i % n]`; separate held-out test eval seeds (`500000+`, reported only, never used for best selection); validation eval remains `9100+`. We did NOT randomize player start/extraction/valuables because those are fixed by the real map dump; no invented geometry.
- **#2:** dropped loot is now kept as a world object `{x,z,value}`; FLEE and Snatcher grab drop it; CONTINUE/GRAB_THROW walks back and re-grabs it when safe; `veto()` only forces FLEE for look-under enemies when alerted or within swing range (`max(4.0, rng+2.0)`), allowing delivery past unaware Trudge/Robe. Extraction clears dropped loot.
- Bumped **`EVAL_VERSION = 4`**, fresh **`server_v4`** on DollarDeploy.
- **Still pending from the consultation:** #4 perception/observation schema upgrade (danger-prioritized primary threat, second-threat features, view cone/on_screen/noise, feature-schema versioning), #3 PPO/value-net/GAE + dense potential-based shaping, #5 live-log parity replay + shadow/canary promotion gate; 200+ test episodes/CI.
- **v5 follow-up:** #4 and #3 implemented; details, results and gaps are in `HANDOFF.md` (v5 section). #5 is still pending.


---

## Consultation #2 — 2026-12-24 03:10 EET (Claude Opus 5.6 as engineer: v5 implementation)

### Our message to Claude
> You are the engineer for ~/src/repo-sim-rl (2D real-map RL lab for RepoBot), running on the user's Claude subscription. Read HANDOFF.md and CLAUDE_CONSULTATIONS.md first. v4 is already committed/pushed/deployed (run server_v4). Implement consultation #4 (perception/observation schema upgrade) now, lean and working; if time remains also implement #3 (masked PPO/value net/GAE + dense potential shaping + true behavior logprobs). #4 priority and must be tested.
> 
> Rules:
> - Edit ONLY files inside /Users/zeriax/src/repo-sim-rl. Do NOT touch repo-telemetry/live bot/game, do NOT git push/deploy, do NOT kill/start local services. No invented game mechanics: use /private/tmp/repodecomp_all (EnemyVision.cs, EnemyState*.cs, enemy SMs) and docs/ENEMIES.md; mark prefab-unknown constants APPROX with source comments. Keep lean.
> - #4 requirements: danger-prioritized primary threat (chasing/attacking prioritized like live NearestThreat, not merely nearest), second-threat features, time-since-seen, attack phase/aiming, extraction/loot state, cover_available/los_blocked (already features 7/27), real on_screen/view-cone approximation if feasible from EnemyVision (VisionDistance 10m, close 3.5/2 crouch, dot thresholds standing .4/crouch .6/crawl .9, triggers 4/10/20). Feature schema versioning: add FEATURE_SCHEMA_VERSION and feature count; keep old data/decision_policy.json loadable by padding old weights with zeros for new features (update RLPolicy loading/export), and document live-C# schema mismatch in HANDOFF.md. Ensure deterministic test/validation seeds/rollback still work.
> - #3 if done: masked PPO with value net+GAE, store true behavior log-probs, potential-based shaping for progress/HP/loot, delivery reward scaled by value; keep resumable checkpoints, eval/test/rollback/status fields and server compatibility. If you change eval/features incompatibly, update HANDOFF and tell us to bump EVAL_VERSION when deploying.
> - Add/extend local sanity tests using ~/src/repo-telemetry/.venv/bin/python: py_compile, short train smoke run (--run-dir /tmp/rl_claude_smoke --batches 5 --batch-episodes 32 --eval-every 5 --eval-episodes 4), verify seeds produce different episodes, dropped loot recovery still works. Do not run long training.
> - Update HANDOFF.md (what changed, tests, risks, deploy guidance). Return concise report: files changed, what implemented, test results, unfinished parts.

### Claude Opus 5.6 response / report
> **#4 (perception) and #3 (PPO) both work and are tested locally.** Nothing is committed, pushed or deployed.
> 
> ## Results
> PPO's best policy beats the starting BC policy on both maps. This is a short check: 80 batches with one training seed, scored on 100 unseen seeds per scenario.
> 
> | Map | BC | PPO |
> |---|---|---|
> | `maps/desert.json` (the only map in the repo) | +1.509 | **+1.814** |
> | Home map dump (harder) | +0.131 | **+0.644** |
> 
> Don't compare these with v4 scores. The simulator changed too, and the same BC policy scores higher in v5 (+1.317 → +1.573 on desert).
> 
> ## What changed
> 1. **Perception (`sim_repo.py`, `repo_enemies.py`, `repo_enemies_extra.py`):**
>    - The policy now gets 44 features and focuses on the most dangerous enemy, not the closest.
>    - Enemies have view cones.
>    - The old 28-feature policy still loads through zero-padding.
> 2. **Training (`train_rl_sim.py`):** it now uses masked PPO with a value net, GAE, true log-probs and progress/HP/loot shaping. Resume, eval, held-out test, rollback and status still work.
> 3. **Two bugs fixed:**
>    - The policy could see outdated player state.
>    - Any new game map dump silently changed the local eval map.
> 4. **Run settings and docs:** `EVAL_VERSION` is 5 and the default run is `server_v5` (`server.py`, `sim_live.py`). `HANDOFF.md` and `CLAUDE_CONSULTATIONS.md` are updated.
> 
> **Tests:** py_compile, all 11 checks in the new `tools/test_sim.py` and the 5-batch smoke run pass. Dropped loot was recovered and delivered in 60 of 60 episodes.
> 
> ## Unfinished or risky
> - **Live bot:** it rejects the new 44-feature policies until the C# side is ported. Never promote `server_v4` or older candidates: C# would accept them, but two features mean something different there.
> - **Hard scenarios:** on the home map, `hard_mix` survival is still only 3%, and `actual_map_roster` delivers 30%.
> - **Little variety:** 12 `hard_mix` seeds on desert gave only 4 distinct outcomes. Each policy was also tested on the map it trained on, so generalization is unproven.
> - **Delivery reward:** it scales with loot value, but loot never loses value in the sim yet, so this has no effect for now.
> - **Not started:** consultation #5 (live-log replay, shadow and canary testing).
> 
> **Next:** check whether `RL_RUN_NAME` is set on DollarDeploy. If it is, change it to `server_v5` before deploying.

### Status after review
- All 11 checks in `tools/test_sim.py` passed locally (28→44 feature zero-padding, feature schema rejection, danger priority, view cone, seed variation, dropped loot recovery, logprobs, temperature, shaping telescoping, PPO gradient vs finite difference, checkpoint resume).
- Reviewed diff and deployed v5 (`EVAL_VERSION=5`, run dir `server_v5`); live C# still rejects 44-feature policy until ported — no promotion.


---

## Consultation #3 — 2026-12-24 04:17 EET (Claude Opus 5.6 read-only review of #5 live-log parity + shadow/canary gate)

Auth verified before invocation: `~/.claude.json` billingType `stripe_subscription`; `ANTHROPIC_API_KEY` not set; no `--max-budget-usd`. CWD was `~/src/repo-sim-rl` and `--permission-mode acceptEdits` (read-only task; no edits made). (A first attempt from `~/src/repo-telemetry` was blocked by directory scope and returned no review; rerun from the repo succeeded.)

### Our message to Claude
> Read ~/src/repo-sim-rl/docs/PROMOTION_GATE.md, ~/src/repo-sim-rl/tools/live_parity.py, ~/src/repo-sim-rl/docs/parity_report.md, and ~/src/repo-sim-rl/tools/test_parity.py. This is consultation #5 (live-log parity replay + shadow/canary gate) for RepoSim, currently v6 (44-feature schema v2, map-traversal task, server_v6 live). Do not edit files. Give the 5 highest-impact concrete correctness/design gaps in this #5 implementation and exact fixes, focusing on: parity replay validity given human episodes are ~4s snippets, shadow-log schema, canary kill-switch/fallback safety, numeric promotion thresholds, and what must be ported on the live C# side before any shadow/canary. Be concise and actionable.

### Claude Opus 5.6 response
> **Don't start shadow yet. Fix gap 1 first: the current parity numbers are not evidence either way.** I couldn't read `~/src/repo-telemetry` (no permission), so the C# points come from this repo's code and `HANDOFF.md`. I didn't run anything.
> 
> ## 1. Parity compares different things
> - **No encounter:** five of six scenarios report the same 3.58 m/s and 17.1 m minimum distance. That is beyond the 15 m `PERCEIVE_RADIUS`, so the policy probably rarely acted, and "damage 0.00" means little.
> - **Wrong comparison:** human 4 s encounters are compared with whole sim walks. Human vs policy behaviour also mixes physics gaps with choice gaps.
> - **Stale speed:** `CROUCH_FREEZE` never resets `speed` (`sim_repo.py:885`), and loot recovery doesn't set it (`:920`). This corrupts `stop_frac`, policy feature 19 and the enemies' `player_speed`.
> - **Wrong policy:** the v6 file was missing, so the report tested the BC fallback.
> 
> **Fix:**
> 1. Set `speed` from actual displacement / `dt` each tick, then re-evaluate v6, since its inputs change.
> 2. Cut sim encounters using the human extractor's start/end rule. Match on enemy, starting distance, state and duration.
> 3. Replay recorded human movement through the sim and compare enemy state, distance and damage. If the logs lack position tracks, record them at 10 Hz first.
> 4. Report `INSUFFICIENT` below 20 human encounters per enemy. Today only Headman (29) qualifies.
> 5. Exit nonzero if the requested candidate is missing.
> 
> ## 2. The shadow log can't prove parity, and its parser drops data
> - **Parser bug:** `rec.get("live") or ...` (`live_parity.py:172`) treats numeric action `0` (`CONTINUE`) as missing. This can hide the risky cases. Use explicit `is not None` checks.
> - **Hashes don't help:** tiny C#/Python float differences change a hash and don't show which feature differs.
> - **Sample too small:** at one decision per 0.35 s, 100 decisions is about 35 s of play.
> 
> **Fix:** log these fields per decision:
> 
> | Group | Fields |
> |---|---|
> | Identity | `log_version, session, round, map, encounter_id, decision_id, t_mono, game_version` |
> | Policy | `policy_sha256, feature_schema_version, live_policy_sha256` |
> | Inputs | `features[44], mask[5], primary_id, second_id, feature_age_ms` |
> | Outputs | `logits[5], candidate_raw, candidate_masked, live_raw, live_final, veto_reason` |
> | Health | `latency_us, error, dropped_records` |
> 
> Recompute mask, logits and action in Python from each row. Count **encounters**, not decisions.
> 
> ## 3. `gate_decision()` can pass a bad candidate
> - `delivered` is the fraction of episodes with a delivery (`train_rl_sim.py:172`), not delivered **value**.
> - Scenarios missing from any input are silently skipped, and missing metrics become 0.
> - There is no sample size or CI check, and the documented survival check against rules is absent.
> - Parity, shadow and map results are caller-supplied booleans.
> - 200 episodes can't resolve a 2-point drop: at 90% survival, the standard error of the difference is about 3 points.
> 
> **Fix:** require identical scenario sets, raw per-episode rows and these proposed starting thresholds:
> 
> | Gate | Pass condition |
> |---|---|
> | Sim sample | 5+ held-out maps, 1,000 paired seeds per scenario |
> | Encounter validity | Policy acts in 80%+ of episodes |
> | Survival | Lower 95% bound of the paired difference ≥ -2 points vs BC **and** rules, per scenario |
> | Delivered value | Lower 95% bound of the paired difference > 0 vs both, bootstrapped by map |
> | C#/Python fixtures | Features within 1e-4; 100% mask and action match |
> | Shadow | 50+ encounters for the canary enemy, across 10+ rounds and 3+ maps |
> | Shadow safety | 0 invalid actions; 0 unexplained `CONTINUE` during chase/attack when live defends |
> 
> Size the final run from a pilot: 1,000 pairs suits roughly 5% discordant outcomes, and more discordance needs more pairs.
> 
> ## 4. The canary has no safe default or testable stop rule
> "Materially below" and "death rate increases" aren't executable, and 20 rounds is too noisy to show safety.
> 
> **Fix:**
> - **Default off:** require an enable file containing the candidate SHA, enemy and expiry. Missing, unreadable or expired means off.
> - **Warm fallback:** compute the live action first on every decision. The candidate may only replace it after all checks pass.
> - **Per-decision checks:** finite values, exact schema/SHA, legal action, feature age ≤ 200 ms, inference ≤ 5 ms, and exactly one perceived threat.
> - **Latch off:** any exception, NaN or schema error disables the candidate until manually re-enabled. Clear its held action immediately, including on a threat change.
> - **Outcome stops:** randomize candidate/live by round. Pause for review after 2 candidate-controlled deaths in the first 10 rounds, or if value is 20%+ lower after 20 per arm.
> - **Widening:** require 100+ rounds per arm and human review. The 20-round rule is only an alarm.
> 
> ## 5. Porting 44 features is not enough
> The report says "no mechanics veto", but `RLPolicy.choose` always applies the `veto()` mask before argmax. Without that mask, C# runs a different policy.
> 
> **Port before shadow:**
> 1. **Loader:** v2 schema, exact ordered feature and option names, matrix shapes, finite weights, `std` floor. Keep the v1 path separate, because features 7 and 27 changed meaning.
> 2. **Threat selection:** `rank_threats`, `danger_score`, enemy aliases and class tables.
> 3. **Feature semantics:** units, clipping, heading, `closing` time window, unseen/attack timers, and extraction timer. Feature 5 uses `alerted`, while `t2_chasing` uses `is_chasing()`.
> 4. **Decision logic:** the exact `veto()` mask, masked argmax and all-masked → 0.
> 5. **Timing:** the 0.35 s hold and its reset rules.
> 
> **Also port before canary:** matching option execution, including cover choice, `FLEE` loot drops and `CONTINUE` loot recovery.
> 
> Test both with Python-generated golden fixtures, including multi-tick sequences. Single-state fixtures can't catch timer, `closing` or hold bugs.
> 
> ## Next action
> Reply "patch it" and I'll fix the stale speed, shadow parser and `gate_decision()`, with regression tests. That's about a minute of writing for me, plus test runs; the v6 re-evaluation is separate.

### Status after review
- Fixed in this run: stale player speed (`speed = displacement/dt` each tick; v7), shadow parser numeric action 0 handling, `gate_decision()` fail-closed scenario sets/metrics/n>=1000/survival vs BC+rules/reward+delivered checks, `INSUFFICIENT` human sample marking, nonzero exit on missing requested policy (with explicit `--allow-fallback` for BC report).
- Documented in `docs/PROMOTION_GATE.md`: shadow field schema with features/mask/logits/hashes, encounter-based thresholds, enable-file/SHA/expiry, warm fallback, per-decision checks, latch-off, randomized rounds, stop rules, 100+ rounds/arm, exact C# port list incl. veto mask, 0.35s hold, option execution and golden multi-tick fixtures.
- Not done (live C# side / repo-telemetry not touched): 44-feature adapter, shadow logger, 10 Hz position-track parity replay, held-out maps.
