# Live C# adapter spec (44-feature schema v2 + mechanics mask)

Handoff for porting the v7 candidate into the live RepoBot `NeuralDecision` layer (repo-telemetry, **not edited by this repo**). The Python reference is `tools/sim_repo.py` (`FEATURE_NAMES`, `ENEMIES`, `CLASS_COVER`, `CLASS_LOOKUNDER`, `rank_threats`, `danger_score`, `is_chasing`, `features`, `veto`) and `tools/train_rl_sim.py` (`RLPolicy._mask_for`, `_probs`, `choose`). Acceptance fixtures: `docs/feature_parity_fixtures.json` (39 single-state cases + 4 multi-decision sequences).

## 1. Policy file loading

Schema: `repo.decision_option_policy.v2`, `feature_schema_version: 2`, `feature_count: 44`, `options`: `["CONTINUE","CROUCH_FREEZE","MOVE_TO_COVER","FLEE","GRAB_THROW"]`, `features`: ordered names below, `hidden: 32`, `activation: "tanh"`, `mean[44]`, `std[44]`, `weights.W1[44][32]`, `b1[32]`, `W2[32][5]`, `b2[5]`.

- Reject any other schema, `feature_schema_version`, `feature_count`, options list, or feature name/order mismatch. Keep the existing v1 (28-feature) path **separate** — features 7 and 27 changed meaning between v1 and v2.
- Validate all weights/mean/std lengths and finite values at load; fail closed (live policy) on malformed JSON.
- Normalize: `x[i] = (f[i] - mean[i]) / (std[i] < 1e-4 ? 1.0 : std[i])`; `h = tanh(x @ W1 + b1)`; `logits = h @ W2 + b2`.
- Mask: `z[k] = mask[k] ? logits[k] : -1e9`; `probs = softmax(z)`; if no option allowed → action `0` (CONTINUE). Choose masked argmax for deterministic/shadow/canary inference.

## 2. Threat ranking (primary/secondary threat)

`is_chasing(e)` = `e.alerted && !(state contains "investigat"|"sneak" || startswith "leave")`.

`danger_score(e, dist)` starts at `dist`:
- if `is_chasing(e)` → `-100`; **else if** `e.aiming` → `-70`
- if state contains `"investigat"` or `"sneak"` → `-8`
- explosive enemy (`cleanup`) → `-15`
- cover-class enemy → `-4`

`rank_threats` filters to `dist <= 15.0 m` (PERCEIVE_RADIUS) and drops `!is_chasing && !aiming && dist > 3.0 && !LOS`; sorts by `(danger_score, enemy_index)` ascending. Primary = first, secondary = second (if any). Note `threat_count` counts perceived threats with `dist <= 12.0` (not all `<=15`).

Enemy aliases/classes:
- `ENEMY_ALIASES` in `sim_repo.py` (e.g. Snatcher/Pony, Trudge/Slow Walker, etc.).
- `CLASS_COVER = {headman, huntsman, snatcher, cleanup, bella}`
- `CLASS_LOOKUNDER = {trudge, robe}`
- `ENEMIES` spec fields (explosive/ranged/notice/rng/lookunder/drop/cover/slow) are the lab approximations from `docs/ENEMIES.md`; mark prefab-unknown constants APPROX as in Python.

## 3. Ordered 44 features (exact formulas)

Inputs: player `state = (x, z, heading, hp, carrying, value, crouch, sprint, speed, stamina)`; primary enemy fields `x,z,alerted,aiming,state,heading,unseen_t,state_t,closing,investigating`; `env` fields `threat_count, wall_min, ext_dist, cover_available, los, on_screen, loot_dist, extraction_active, extraction_t, second`.
`dx = enemy.x - x`, `dz = enemy.z - z`, `dist = max(0.05, hypot(dx,dz))`, `ang = wrap(atan2(dx,dz) - heading)`, `spec = ENEMIES[type]`.

| # | Feature | Formula |
|---:|---|---|
| 0 | `dist` | `min(1.5, dist / 12.0)` |
| 1 | `inv_dist` | `1.0 / (1.0 + dist)` |
| 2 | `closing` | enemy `closing` (already clamped `[-1,1]` by sim; C# clamp) |
| 3 | `sin_ang` | `sin(ang)` |
| 4 | `cos_ang` | `cos(ang)` |
| 5 | `chasing` | `1.0 if enemy.alerted else 0.0` (note: uses `alerted`, not `is_chasing`) |
| 6 | `attacking` | `1.0 if enemy.aiming else 0.0` |
| 7 | `cover_available` | `1.0 if env.cover_available else 0.0` |
| 8 | `look_under_state` | `1.0 if (spec.lookunder && enemy.alerted) else 0.0` |
| 9 | `is_gnome` | `1.0 if type == "gnome" else 0.0` |
| 10 | `cover_class` | `1.0 if type in CLASS_COVER else 0.0` |
| 11 | `look_under_class` | `1.0 if type in CLASS_LOOKUNDER else 0.0` |
| 12 | `explosive` | `1.0 if spec.explosive else 0.0` |
| 13 | `threat_count` | `env.threat_count / 4.0` (count perceived threats within 12 m) |
| 14 | `hp` | `clamp(hp / 100.0, 0, 1)` |
| 15 | `carrying` | `1.0 if carrying else 0.0` |
| 16 | `value` | `log1p(max(0, value)) / 10.0` |
| 17 | `crouching` | `1.0 if crouch else 0.0` |
| 18 | `sprinting` | `1.0 if sprint else 0.0` |
| 19 | `speed` | `min(1.5, speed / 5.0)` (v7: actual per-tick movement speed) |
| 20 | `low_stamina` | `1.0 if stamina < 0.35 else 0.0` |
| 21 | `wall_min` | `env.wall_min` |
| 22 | `ext_dist` | `min(1.5, env.ext_dist / 20.0)` |
| 23 | `facing_away` | `1.0 if cos(ang) < -0.3 else 0.0` |
| 24 | `investigating` | `1.0 if enemy.investigating else 0.0` |
| 25 | `very_close` | `1.0 if dist <= 2.5 else 0.0` |
| 26 | `low_hp` | `1.0 if hp < 40.0 else 0.0` |
| 27 | `los_blocked` | `1.0 if not env.los else 0.0` |
| 28 | `time_since_seen` | `min(5.0, enemy.unseen_t) / 5.0` |
| 29 | `attack_phase` | `min(1.5, enemy.state_t / 2.0) if enemy.aiming else 0.0` |
| 30 | `on_screen` | `1.0 if env.on_screen else 0.0` |
| 31 | `threat_facing_me` | `cos(enemy.heading - atan2(-dx, -dz))` |
| 32 | `t2_inv_dist` | secondary: `1/(1+dist2)`; else `0` |
| 33 | `t2_sin` | secondary: `sin(a2)` where `a2 = wrap(atan2(dx2,dz2)-heading)`; else `0` |
| 34 | `t2_cos` | secondary: `cos(a2)`; else `0` |
| 35 | `t2_chasing` | secondary: `1.0 if is_chasing(second) else 0.0` (unlike feature 5); else `0` |
| 36 | `t2_attacking` | secondary: `1.0 if second.aiming else 0.0`; else `0` |
| 37 | `t2_cover_class` | secondary: `1.0 if second.type in CLASS_COVER else 0.0`; else `0` |
| 38 | `t2_look_under_class` | secondary: `1.0 if second.type in CLASS_LOOKUNDER else 0.0`; else `0` |
| 39 | `t2_explosive` | secondary: `1.0 if ENEMIES[second.type].explosive else 0.0`; else `0` |
| 40 | `loot_dropped` | `0.0 if env.loot_dist is None else 1.0` |
| 41 | `loot_dist` | `0.0 if env.loot_dist is None else min(1.5, env.loot_dist / 20.0)` |
| 42 | `extraction_active` | `1.0 if env.extraction_active else 0.0` |
| 43 | `extraction_timer` | `env.extraction_t / 5.0` |

Note: Python computes `features` as `np.float32`; C# `float` should match within fixture tolerance `1e-4`.

## 4. Mechanics mask (`veto`) — exact order

`mask[k] = (veto(k, enemy, state, env, threat_dist) == k)` for options 0..4.
`threat_dist = hypot(enemy.x-x, enemy.z-z)`. Let `nm = enemy.type`, `spec = ENEMIES[nm]`, `look = nm in CLASS_LOOKUNDER`, `cover_avail = env.cover_available`, `hard_explosive = spec.explosive && threat_dist <= 7.5`, `alerted = enemy.alerted`, `los_now = env.los`. v10 adds 31 enemy profiles (`ENEMIES`, unknown names map to `unknown`, never `headman`) and `avoid_hide` flag (Reaper, Shadow Child, Apex Predator, Elsa, Oogly, Banger, Tumbler, Loom, unknown). `CLASS_COVER = {headman, huntsman, snatcher, cleanup, bella, rugrat, peeper, heart, mentalist, birthday, headgrab}`; `CLASS_LOOKUNDER = {trudge, robe, reaper}`.

1. **gnome:** if `!carrying && threat_dist <= 2.35`: return 4 if opt==4 else 0. Otherwise return opt if opt in {0,3} else 0.
2. **look-under (trudge/robe/reaper):** if `look && opt != 3 && (alerted || threat_dist <= max(4.0, spec.rng + 2.0))`: return 3.
3. **passive threat:** `look_zone = look && threat_dist <= max(4.0, spec.rng + 2.0)`. If `!alerted && !enemy.aiming && !enemy.investigating && threat_dist > 3.0 && !look_zone`: return 0. (Look-under danger zone keeps its FLEE fixed point.)
4. **Snatcher cover rule (v12):** if `nm == "snatcher" && alerted && cover_avail && opt == 3`: return 2 (FLEE becomes MOVE_TO_COVER while cover is reachable; without cover FLEE remains allowed).
5. **hard_explosive:** opt3→3; opt2 && cover_avail→2; opt1 && !los_now→1; else→3.
6. **crouch safety:** `avoid_hide = spec.avoid_hide && alerted`; `crouch_safe = !look && !spec.explosive && (!alerted || !los_now) && !avoid_hide`. If `opt in {1,2} && !crouch_safe`: if `nm in CLASS_COVER && !avoid_hide`: opt2&&cover_avail→2; opt1&&!los_now→1; then→3.
7. **throw non-gnome:** opt4 → `1 if crouch_safe else 3`.
8. **hard-chase safety:** `snatcher_near = nm=="snatcher" && threat_dist <= spec.notice`. If `opt==0 && ((alerted && nm in CLASS_COVER && threat_dist <= max(4.0, spec.rng + 1.5)) || snatcher_near)`: if `cover_avail && !avoid_hide`→2 else→3.
9. Otherwise return opt.

`RLPolicy.choose` always applies this mask before argmax/sampling; live C# must port it exactly or run a different policy. The reference implementation in `cs/RepoSimParity/Program.cs` mirrors this order exactly (validated by fixtures).

## 5. Hold / timing / option execution

- Simulator decision hold: policy is queried only when a threat exists and `t >= hold_until`; chosen option is held for **0.35 s** (`hold_until = t + 0.35`), except gnome GRAB_THROW sets `hold_until = t + 0.4`.
- When there is no perceived threat, option defaults to CONTINUE (0) and enemies with no threat in range still update each tick.
- C# layer must clear any held action on threat change / target loss / canary disable (see `docs/PROMOTION_GATE.md`).
- Option execution semantics in sim (must match live port before canary): CONTINUE/GRAB_THROW walks to extraction or re-grabs dropped loot; CROUCH_FREEZE stationary crouch; MOVE_TO_COVER moves to `nearest_cover`; FLEE drops held loot for drop-class enemies and moves away; GRAB_THROW on gnome within 2.35 m while empty-handed removes it; extraction activates at <=1.3 m carrying and runs Warning 3 s → Extracting 5 s.
- Prefab-unknown constants in `ENEMIES`/speed/vision are APPROX from `docs/ENEMIES.md`; keep same values or mark differences explicitly.

## 6. Acceptance before shadow/canary

1. Load `docs/feature_parity_fixtures.json` (v12: 127 cases across 31 enemy types + 6 sequences / 97 steps); replay all:
   - features within `1e-4` on every case/step; mask 100% equal; logits within `1e-4`; probs/action match.
2. Recompute the same cases in Python via `tools/live_parity.py` and compare live C# shadow logs (checked/matched/mismatched must be 0 mismatches, max logit err < 1e-4).
3. `tools/shadow_manifest.py --require-ready` must exit 0 (currently exits 1 because C# is v1/28).
4. Then shadow mode + canary per `docs/PROMOTION_GATE.md`; no automatic promotion.
