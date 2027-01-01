# RepoSim → RepoBot promotion gate (#5)

No candidate is ever promoted automatically. The simulator produces **candidates only**; live `decision_policy.json` stays untouched unless a human reviews and copies a policy after every gate below passes.

## Current blockers (2026-12-27)

| Requirement | Status |
|---|---|
| v18 simulator | **Training, not gated.** Throwing is off and weak loot breaks. It keeps v17's 44 inputs and 14 options. The live C# bot knows five options, so `tools/shadow_manifest.py` rejects v18 candidates until the C# copy is updated. |
| v17 simulator | **Superseded by v18, never gated.** It plays whole rounds instead of one walk to extraction and keeps v16's 14 options. The live C# bot knows five options, so `tools/shadow_manifest.py` rejects v17 candidates until the C# copy is updated. |
| v16 simulator | **Superseded by v17, never gated.** It added three fighting options (14 in total), enemy health and weapons. The live C# bot knows five options, so `tools/shadow_manifest.py` rejects v16 candidates until the C# copy is updated. |
| v15 simulator | **Superseded by v16, never gated.** Every enemy runs its own game code (12 were stand-ins), enemies can knock the player over, and 14 scenarios were added. It keeps v14's 11 options, which the live C# bot does not have, so `tools/shadow_manifest.py` rejects v15 candidates until the C# copy is updated. |
| v14 simulator | **Superseded by v15, never gated.** It added the six movement options and real stamina. |
| v13 simulator | **Superseded, never gated.** v13 corrects enemy senses, speeds and damage (`docs/PREFAB_VALUES.md`), so the v12 gate passes below were earned in a less accurate simulator and do not carry over. A v13 candidate needs its own 1000-episode gate and the v13 mask in C#. |
| Live C# feature parity | **Offline parity done, live input unverified** — `RepoSimPolicyV2.cs` in the bot matches the v12 candidate on 936 decisions (`docs/feature_parity_v12_candidate.json`) and both frozen fixture sets. No row from a running game exists yet, so `live_log_parity_ok` stays false. |
| Live-log parity replay | **Tooling added** — `tools/live_parity.py` (human_enemy_episodes summaries; only Headman ≥20 encounters, others `INSUFFICIENT`) and **`tools/human_track_parity.py`** (`docs/human_track_parity.md/.json`): aligns real metalport actions + 2 Hz entity snapshots over the last 200 MB window. Near-enemy frames: gnome 379, robe 130, huntsman 97, snatcher 89, cleanup 22 (insufficient); calibration gaps: human speed lower (1.14–2.06 vs sim 1.72–3.20 m/s) and human crouch much higher (0.37–0.92 vs sim ~0.0–0.26). Levels differ from Desert, so calibration only; full engine parity still needs exact 10 Hz position/LOS tracks. |
| Stale speed bug | **Fixed in v7** — simulator now sets `speed = displacement / dt` each tick (previously CROUCH_FREEZE/loot-recovery kept stale speed, corrupting feature 19 and enemy `player_speed`). v7 re-evaluates the task; v6 scores are not comparable. |
| Shadow logger | **Built, never run in the game** — `ShadowPolicy.cs`, off by default (`AI/EnableShadowPolicy`), logging only. `shadow_reviewed` stays false. |
| Canary control | **Not built on purpose** — the bot has no code path from the candidate to the controls. Port `tools/canary_gate.py` only after the shadow review. |
| Held-out map evaluation | **Partial / FAILED numeric check** — added `eval_maps/desert_dump_20261223T160229Z.json` (alternate real Desert session dump: different nav/door snapshot, extraction (5,-12.5), 26 loot starts) and `gate_eval.py --map-dir`. 50 paired seeds/scenario (1500 eps, 46.8s) in `docs/gate_eval_heldout_dump_report.md`: candidate aggregate Δreward **-0.024 vs BC** (6/10 scenarios better), +0.016 vs rules; Δsurvival +0.040 vs BC (worst scenario -4 pts) / +0.062 vs rules. Candidate does **not** beat BC on the alternate dump; needs multi-dump/map training before promotion. Still same Desert level — no distinct held-out level yet. |
| Training generalization | **v10** — 27 dumps audited; 4 partial dumps rejected (<95% extraction-reachable navmesh); 18 training dumps in `maps_train/`, 5 held-out dumps in `eval_maps/` (still same Desert level, no distinct held-out level). v10 adds 10 ported enemy state machines (17 total, ~94% telemetry instance coverage / ~97% map-dump presence), fail-safe unknown mapping, noise/extraction/loot mechanics, and human-calibrated player speeds. v10 gate pilots (1000 paired episodes/scenario, 5 held-out dumps, 8 scenarios):
  - v8 best candidate (`docs/gate_eval_v10_heldout_report.md`): **FAIL** — loses to BC (Δreward -0.055, 0/8 scenarios better).
  - v10 candidate `4e80960a` (`docs/gate_eval_v10_candidate_report.md`, 149.6s): **FAIL closed but close** — beats BC/Rules on delivered (0.583 vs 0.541 / 0.487) and reward (0.272 vs 0.121 / -0.053), 7/8 vs Rules, big gains on Rugrat (+0.51), Tick (+0.59), actual_map_roster (+0.17); fails only the survival-drop check (worst -5.7 pts on Huntsman, -4.6 on Snatcher vs BC; limit 2 pts), plus parity/shadow still open.
  - **v11** — realism fixes (Huntsman 100 dmg, no invented walking noise, extraction 20 m noise, calibrated speeds, real dump roster positions) + honest eval (Rules baseline, survival guard, held-out-dump test eval). v11 latest candidate at 119,744 eps: val +0.4445 vs base +0.3861, heldout test +0.4594, but guard initially rejected it on Snatcher survival (FLEE 74% of alerted ticks vs BC crouch/cover).
  - **v12 numeric gate PASS** (`docs/gate_eval_v12_init_report.md`, candidate `data/candidates/server_v12_init.json` sha256 `0960f64f…` = v11 latest weights + Snatcher FLEE→cover mask): **all 21 scenarios × 1000 paired episodes × 5 held-out dumps (63,000 eps, 341s)**. PASS delivered 0.671 vs BC 0.652 / rules 0.562; PASS reward **+0.584 vs BC +0.512 / rules +0.217**; PASS survival drop worst **2.0 pts** (limit 2; borderline on Oogly 0.61 vs BC 0.63, reward -0.094 vs BC; 16/21 scenarios better reward vs BC, 20/21 vs Rules); PASS held-out maps. **Only `live_log_parity_ok` and `shadow_reviewed` fail** — numeric gate passes, live C# v2 adapter + shadow/canary remain the promotion blocker. Live `server_v12` warm-starts from this candidate (base BC +0.390, rules +0.129, start +0.492 under new mask) and continues training.
  - **v12 best gate PASS (stronger margin)** (`docs/gate_eval_v12_best_report.md`, candidate `data/candidates/server_v12_best_e24ec35f.json`, 291,200 eps, val +0.5271): 21 scenarios × 1000 × 5 held-out dumps (63,000 eps, 287s). PASS delivered **0.672** vs BC 0.652 / rules 0.562; PASS reward **+0.597** vs BC **+0.512** / rules +0.217 (Δ+0.085 vs BC; 15/21 better reward, 19/21 vs Rules); PASS worst survival drop **1.1 pts** (limit 2; vs BC and rules; earlier Oogly borderline is gone); PASS held-out 5/5. Gains vs BC: Rugrat +0.588/+27.9 pts survival, Tick +0.596/+16.8, Apex +0.196/+5.4, Elsa +0.169/+5.3, Peeper +0.068/+4.3, Headman +0.047/+1.4, Gnomes +0.038/+2.2, Shadow +0.031, Snatcher +0.013/+1.1. Only negatives: Oogly reward -0.052 (survival -1.1 pts), hard_mix_v10 -0.010, hard_mix -0.002. Still FAIL only `live_log_parity_ok` and `shadow_reviewed`. |
| Paired gate pilot | **Run** (`docs/gate_eval_report.md`): live v7 candidate sha b993e594 (eval_mean 1.069 @129,600 eps) vs BC vs Rules, **100 paired held-out seeds/scenario** (3000 eps, 44.2s). Better than BC on **10/10** scenarios and rules on 9/10 (gnomes tie); Δreward +0.342 vs BC / +0.377 vs rules; Δsurvival +0.137 / +0.155; worst-scenario survival drop 0.0; hard_mix still negative (-.173) but above BC (-.349)/rules (-.500); trudge vs BC CI crosses 0. Gate still fails closed on n=100<1000, held-out maps, parity, shadow. |

## Promotion stages

### 0. Feature & mask parity (code gate)

> Note: `RLPolicy.choose` always applies the Python `veto()` mask before argmax, so C# is not running the same policy without porting the exact mask. Note: v7 already fixes the stale-speed bug found in the first #5 review.

1. Port the 44-feature schema v2 (`FEATURE_NAMES` in `tools/sim_repo.py`) to the live C# adapter with exact ordered feature and option names, matrix shapes, finite weights and std floor; keep the v1 path separate because features 7 and 27 changed meaning. Include:
   - danger-prioritized primary threat (`rank_threats` / `danger_score`)
   - second-threat slot (8 features)
   - time-since-seen, attack phase, `on_screen`, view-cone facing
   - loot dropped/dist and extraction active/timer
2. Bump the live C# accepted schema/feature count only after parity tests pass. The C# loader must reject unknown `feature_schema_version` / `feature_count`.
3. Port `rank_threats`/`danger_score` + enemy alias/class tables, feature semantics (units, clipping, heading, `closing` time window, unseen/attack timers, extraction timer; feature 5 uses `alerted` while `t2_chasing` uses `is_chasing()`), exact `veto()` mask, masked argmax/all-masked→0, 0.35 s hold and reset rules, and option execution (cover choice, FLEE loot drops, CONTINUE loot recovery).
4. Follow `docs/CSHARP_ADAPTER_SPEC.md` (exact policy loading, threat ranking, 44 feature formulas, veto mask order, 0.35 s hold and option execution). Replay Python-generated golden fixtures through Python and C#: `docs/feature_parity_fixtures.json` (127 single-state cases across 31 enemy types + 6 multi-decision sequences / 97 steps, with `t`/`dt`, raw state/enemy/env/second-threat inputs, expected 44 features, mechanics mask, logits/probs/action under `decision_policy.json`) with features within 1e-4 and 100% mask/action match. Regenerate with `python tools/feature_parity_fixtures.py`. Multi-tick sequences include consecutive decision inputs to exercise timers/`closing`/0.35 s hold on the live adapter; the adapter must apply its own per-tick state updates between logged rows.
4. Run `python tools/live_parity.py --write` and review parity gaps. Required before shadow: schema gate accepted + no unexplained parity outlier.

### 1. Held-out simulator evaluation gate

Run candidate vs BC baseline vs `RulesPolicy` on held-out **maps** and held-out seeds (never used for selection):

- 5+ held-out maps, 1,000 paired seeds per scenario per policy (sample size sized from a pilot; 200 cannot resolve a 2-point survival difference at 90% survival); report 95% paired/bootstrap CIs and per-scenario survival/delivery/reward.
- Candidate must beat **both** BC and `RulesPolicy` on delivered value and reward (lower 95% bound of paired difference > 0, bootstrapped by map).
- Per-scenario survival: lower 95% bound of paired difference vs BC **and** rules ≥ -2 percentage points; no hiding-until-timeout credit (survival==delivery required for delivery claims).
- Policy must act in 80%+ of episodes (encounter validity).
- Deterministic rollback: candidate checkpoint must be the best validation checkpoint, and test results are read-only.
- `tools/live_parity.py` `gate_decision(candidate, bc, rules, ...)` fails closed on mismatched scenario sets, missing/non-numeric metrics, n < min_episodes (default 1000), and checks delivered rate + reward + survival vs both baselines; held-out-map/parity/shadow flags must also be true.

The current v6 task starts at real valuable locations (13 spots, 20.5–75 m walking route to real extraction) and is deliberately not comparable with v5 scores.

### 2. Shadow mode (no control)

`ShadowPolicy.cs` in the live bot writes NDJSON to `~/src/repo-telemetry/data/bot_shadow_decisions.jsonl`, one row per 0.35 s decision while the bot drives and a threat is ranked. Turn it on with `EnableShadowPolicy = true` in the `[AI]` section of the RepoBot config. Numeric action 0 (`CONTINUE`) is valid; parser uses explicit `is not None`.

| Group | Fields |
|---|---|
| Identity | `log_version, session, round, map, encounter_id, decision_id, t_mono, game_version` |
| Policy | `policy_sha256, feature_schema_version, live_policy_sha256` |
| Inputs | `features[44], mask[5], primary_id, second_id, feature_age_ms` |
| Outputs | `logits[5], candidate_raw, candidate_masked, live_raw, live_final, veto_reason` |
| Health | `latency_us, error, dropped_records` |
| Trust | `input` (raw state, enemy, env), `state_known, component, live_state, delta_y, nav_ok, extraction_found, cover_capped` |

- Candidate is evaluated in shadow only; live action is never altered. Recompute mask, logits and action in Python from each logged row (`tools/live_parity.py` now does this when `features` + `mask` are present and reports checked/matched/mismatched/max-logit-error) to measure true C#↔Python agreement; raw feature hashes alone cannot show which feature differs.
- Count **encounters**, not decisions: require 50+ encounters for the canary enemy across 10+ rounds and 3+ maps (one decision per 0.35 s means 100 decisions is only ~35 s of play).
- Validate the schema/recompute pipeline in simulation first: `python tools/shadow_sim.py --episodes 1 --write` → `docs/shadow_sim_report.md/.json` + `docs/shadow_sim_sample.jsonl`. Latest run (candidate sha b993e594, live BC+veto, 188 decisions): agreement 83.5%, risky candidate CONTINUE 0, Python recompute matched 188/188 (max logit err 2.7e-6); snatcher 99.3% agreement (136 decisions), huntsman 37.5% (48 decisions, mostly live cover vs candidate FLEE); heuristic canary suggestion: snatcher (not promotion). 
- The analyzer also recomputes features and mask from `input`, and reports encounters, rounds, maps, risky CONTINUE and unknown states per enemy.
- Run and analyze live logs with `python tools/live_parity.py --shadow-log ~/src/repo-telemetry/data/bot_shadow_decisions.jsonl --write`.
- Shadow safety: zero invalid actions; zero unexplained candidate `CONTINUE` during chase/attack when live chose a defensive action. Review disagreements by enemy type before canary.
- Logging must fail-safe: shadow inference errors are swallowed/logged and never block live control.

### 3. Canary (single enemy type, kill switch)

- Default **off**. Enable only via an enable file containing candidate SHA-256, enemy type and expiry timestamp; missing, unreadable, wrong-SHA or expired means off.
- Start with **one** enemy type (best-covered scenario with clean parity and sufficient shadow data; do not enable hard_mix/multi-enemy first).
- **Warm fallback:** compute the existing live action first on every decision; candidate may replace it only after all checks pass.
- Per-decision checks: finite features/logits, exact schema/SHA match, legal action, feature age ≤ 200 ms, inference ≤ 5 ms, and exactly one perceived threat. Otherwise run live action.
- **Latch off:** any exception, NaN, or schema error disables the candidate until manual re-enable; clear its held action immediately, including on threat change. Never crash or stop the bot.
- Randomize candidate/live by round for a fair comparison. Pause for review after 2 candidate-controlled deaths in the first 10 rounds, or if value is ≥20% lower after 20 rounds per arm.
- Monitor per-round delivered value, retention, deaths, and extraction completion vs live baseline; existing live policy file stays unchanged and loaded as fallback.
- Widening requires 100+ rounds per arm and human review of logs; 20-round rule is only an alarm.
- Only after canary passes: human-reviewed promotion of candidate file (manual copy with backup of old policy), never automated.
- Reference implementation + tests: `tools/canary_gate.py` (`CanaryGate` default-off enable-file/kill-file/SHA/enemy/expiry checks, warm live fallback, per-decision threat-count/feature-age/latency checks, latch-off on exception/NaN/schema error; `CanaryMonitor` randomized arms, 2-deaths-in-10 stop, 20%-value-drop after 20/arm stop). C# must implement the same checks; this tool never controls the live bot.

## Commands

```bash
cd ~/src/repo-sim-rl
~/src/repo-telemetry/.venv/bin/python tools/live_parity.py --write
~/src/repo-telemetry/.venv/bin/python tools/live_parity.py --shadow-log ~/src/repo-telemetry/data/bot_shadow_decisions.jsonl --write
~/src/repo-telemetry/.venv/bin/python tools/test_parity.py
```

Shadow/canary manifest (never promotes, default-off enable template, needs the bot's v2 adapter):

```bash
python tools/shadow_manifest.py --policy data/candidates/server_v12_best_e24ec35f.json --require-ready   # exit 0 = eligible for shadow only
python tools/feature_parity_fixtures.py --rescore data/candidates/server_v12_best_e24ec35f.json --out docs/feature_parity_v12_candidate.json

# Human raw telemetry track calibration (2Hz entities + fast actions):
python tools/human_track_parity.py --max-mb 200 --write

# Paired held-out gate evaluation (candidate vs BC vs RulesPolicy, bootstrap CIs):
curl -s https://reposim.s8u5a990.dollardeploy.app/api/best_policy -o /tmp/candidate.json
python tools/gate_eval.py --candidate /tmp/candidate.json --episodes 100 --seed-base 500000 --write
python tools/gate_eval.py --candidate /tmp/candidate.json --episodes 50 --seed-base 500000 --map-dir eval_maps --out-prefix gate_eval_heldout_dump --write
# Note: pilot runs below 1000 paired episodes/scenario fail closed by design.
```

Relevant outputs: `docs/parity_report.md`, `docs/parity_report.json`, `docs/feature_parity_fixtures.json`, `docs/shadow_candidate_manifest.json` (generated only when a real local candidate exists).
