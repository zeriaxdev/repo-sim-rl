# Live C# adapter spec (44-feature schema v2 + mechanics mask)

**Status 2026-12-27: ported, shadow only** — `repo-telemetry/bot/RepoBot/RepoSimPolicyV2.cs` (features, mask, ranking, loader) and `ShadowPolicy.cs` (live inputs + logger). No v2 control path exists. The v1 `NeuralDecision` path is unchanged and separate. The Python reference is `tools/sim_repo.py` (`FEATURE_NAMES`, `ENEMIES`, `CLASS_COVER`, `CLASS_LOOKUNDER`, `rank_threats`, `danger_score`, `is_chasing`, `features`, `veto`) and `tools/train_rl_sim.py` (`RLPolicy._mask_for`, `_probs`, `choose`). Acceptance fixtures: `docs/feature_parity_fixtures.json` (127 cases + 6 sequences / 97 steps) and `docs/feature_parity_v12_candidate.json`. The first file's logits come from `decision_policy.json`, a v1/28 net padded with zeros, so it never exercises v12 weights or weights on features 28-43. The second scores the real v12 candidate on the same inputs plus 712 random and threshold-boundary inputs, 200 threat rankings, enemy names and state flags.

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
- `CLASS_COVER = {headman, huntsman, snatcher, cleanup, clown, bella, rugrat, peeper, heart, mentalist, birthday, headgrab}`
- `CLASS_LOOKUNDER = {trudge, robe, reaper}`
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
`threat_dist = hypot(enemy.x-x, enemy.z-z)`. Let `nm = enemy.type`, `spec = ENEMIES[nm]`, `look = nm in CLASS_LOOKUNDER`, `cover_avail = env.cover_available`, `hard_explosive = spec.explosive && threat_dist <= 7.5`, `alerted = enemy.alerted`, `los_now = env.los`. v10 adds 31 enemy profiles (`ENEMIES`, unknown names map to `unknown`, never `headman`) and `avoid_hide` flag (Reaper, Shadow Child, Apex Predator, Elsa, Oogly, Banger, Tumbler, Loom, unknown). `CLASS_COVER = {headman, huntsman, snatcher, cleanup, clown, bella, rugrat, peeper, heart, mentalist, birthday, headgrab}`; `CLASS_LOOKUNDER = {trudge, robe, reaper}`.

1. **gnome:** if `!carrying && threat_dist <= 2.35`: return 4 if opt==4 else 0. Otherwise return opt if opt in {0,3} else 0.
2. **look-under (trudge/robe/reaper):** if `look && opt != 3 && (alerted || threat_dist <= max(4.0, spec.rng + 2.0))`: return 3.
   **Mask v13 (not in the C# copy yet):** for trudge/robe also allow opt 0, and opt 2 when `cover_avail`. Policies save `mask_version`; files without it are v12. Port this before shadowing a v13 candidate.
3. **passive threat:** `look_zone = look && threat_dist <= max(4.0, spec.rng + 2.0)`. If `!alerted && !enemy.aiming && !enemy.investigating && threat_dist > 3.0 && !look_zone`: return 0. (Look-under danger zone keeps its FLEE fixed point.)
4. **Snatcher cover rule (v12):** if `nm == "snatcher" && alerted && cover_avail && opt == 3`: return 2 (FLEE becomes MOVE_TO_COVER while cover is reachable; without cover FLEE remains allowed).
5. **hard_explosive:** opt3→3; opt2 && cover_avail→2; opt1 && !los_now→1; else→3.
   **Mask v14 (not in the C# copy yet):** also opt0→0. The bomb has a 3 m blast and no proximity fuse.
6. **crouch safety:** `avoid_hide = spec.avoid_hide && alerted`; `crouch_safe = !look && !spec.explosive && (!alerted || !los_now) && !avoid_hide`. If `opt in {1,2} && !crouch_safe`: if `nm in CLASS_COVER && !avoid_hide`: opt2&&cover_avail→2; opt1&&!los_now→1; then→3.
7. **throw non-gnome:** opt4 → `1 if crouch_safe else 3`.
8. **hard-chase safety:** `snatcher_near = nm=="snatcher" && threat_dist <= spec.notice`. If `opt==0 && ((alerted && nm in CLASS_COVER && threat_dist <= max(4.0, spec.rng + 1.5)) || snatcher_near)`: if `cover_avail && !avoid_hide`→2 else→3.
9. Otherwise return opt.

### Movement options (mask v14, not in the C# copy yet)

Options 5..10 are `SNEAK`, `SPRINT`, `SLIDE`, `JUMP`, `TUMBLE`, `HIDE`. They need `mask_version >= 14`; older policies only have 0..4. Each is first checked for being possible (`env.can`, filled in `run_episode`):

| Option | Possible when | Does | Also masked when |
|---|---|---|---|
| `SNEAK` | always | crouch-walk to the objective, 1 m/s, silent | alerted, in sight and `threat_dist <= max(4.0, spec.rng + 1.5)` |
| `SPRINT` | stamina > 0.05 | run to the objective, 4.9 m/s, heard at 5 m | never |
| `SLIDE` | sprinted within 0.5 s, stamina >= 5/40, not crouched | 0.5 s in the sprint direction, silent | passive threat |
| `JUMP` | a low obstacle with floor behind it within reach | 0.69 s over it, landing heard at 10 m | passive threat |
| `TUMBLE` | sprinted within 0.5 s, target in sight within 4 m and light enough to stun | 1 s dive at it: 15 damage, 2 s stun, costs 5 HP | passive threat |
| `HIDE` | space under furniture within 7 m | walk there, crawl in, stay | passive threat; gnome; explosive; alerted look-under enemy |

Options 11..13 are the v16 fighting options (`mask_version >= 16`, not in the C# copy yet; numbers in `tools/repo_fight.py`):

| Option | Possible when | Does | Also masked when |
|---|---|---|---|
| `THROW_LOOT` | carrying, threat in sight within 4 m and hurt by objects | throws the loot at it: damage by weight and fragility, 2 s stun if heavy enough; the loot loses value and lies there | passive threat |
| `SLAM` | stunned threat in sight within 4 m (not Peeper) | drops the loot, grabs the enemy, one slam per second (usually 25) | never |
| `WEAPON` | uses left, threat in range and in sight; a melee weapon must be able to stun or kill it | drops the loot, 0.4 s draw, one hit or shot | never |

Passive threat = not alerted, aiming or investigating, and farther than 3 m. SLIDE, JUMP and TUMBLE cannot be interrupted.

`RLPolicy.choose` always applies this mask before argmax/sampling; live C# must port it exactly or run a different policy. The reference implementation in `cs/RepoSimParity/Program.cs` mirrors this order exactly (validated by fixtures).

## 5. Hold / timing / option execution

- Simulator decision hold: policy is queried only when a threat exists and `t >= hold_until`; chosen option is held for **0.35 s** (`hold_until = t + 0.35`), except gnome GRAB_THROW sets `hold_until = t + 0.4`.
- When there is no perceived threat, option defaults to CONTINUE (0) and enemies with no threat in range still update each tick.
- C# layer must clear any held action on threat change / target loss / canary disable (see `docs/PROMOTION_GATE.md`).
- Option execution semantics in sim (must match live port before canary): CONTINUE/GRAB_THROW walks to extraction or re-grabs dropped loot; CROUCH_FREEZE stationary crouch; MOVE_TO_COVER moves to `nearest_cover`; FLEE drops held loot for drop-class enemies and moves away; GRAB_THROW on gnome within 2.35 m while empty-handed removes it; extraction activates at <=1.3 m carrying and runs Warning 3 s → Extracting 5 s.
- Prefab-unknown constants in `ENEMIES`/speed/vision are APPROX from `docs/ENEMIES.md`; keep same values or mark differences explicitly.

## 6. Live inputs (`ShadowPolicy.cs`)

Scan every 0.1 s, decide every 0.35 s, only while the bot is driving and a threat is ranked. Everything is read-only.

| Input | Live source | Match with the simulator |
|---|---|---|
| Enemy state flags | `currentState` of the enemy's own component (`Enemy.CurrentState` for Headman), mapped by `RepoSimV2.StateTable` | Exact for the 17 ported enemies. Any other state uses a name heuristic, **APPROX**, logged as `state_known: false` |
| LOS, `unseen_t` | Ray from `EnemyVision.VisionTransform` to `PlayerVisionTarget.VisionTransform`, the game's own mask, triggers ignored | Same rule as `EnemyVision.cs`, minus its 1 cm overlap test |
| `on_screen` | `EnemyOnScreen.OnScreenLocal` | The game's value; the simulator's 45° half-FOV is APPROX |
| `closing`, `state_t`, player `speed` | Differences between scans | Same formulas; real scan steps are 0.1 s or slightly longer |
| Distances | Horizontal x/z | Height is ignored, so another floor looks close. Review rows by `delta_y` |
| `wall_min` | `NavMesh.Raycast` along world x/z, rounded up to 0.5 m | **APPROX** |
| `cover_available` | NavMesh points within 7 m, at most 0.5 m from an edge, hidden from the enemy eye | **APPROX**: 1 m grid, 48 rays (`cover_capped`) |
| `extraction_active`, `extraction_t` | `ExtractionPoint` state `Warning` or `Extracting` and its `stateTimer` | Same meaning. The game's `Active` state is not active here |
| `ext_dist` | Straight line to that point, else to the bot's target point, else 30 m (`extraction_found`) | Same formula |
| `loot_dist` | Last valuable carried, until regrabbed, stowed, extracted or destroyed | **APPROX** |

Known gaps: since v15 the simulator has separate `clown` (`EnemyBeamer`) and `bella` (`EnemyTricycle`) types and state flags for all enemies (`V15_COMPONENTS` in `tools/feature_parity_fixtures.py`); the C# copy in the bot still maps `EnemyBeamer` to `bella` and uses heuristic flags for the 14 newer components. Stunned enemies are skipped as in the live bot; the simulator has no stun. Option execution (section 5) is not ported, because nothing executes the candidate.

`live_final` is what the bot did that frame: Hide → MOVE_TO_COVER, GnomeThrow → GRAB_THROW, Flee → FLEE, stationary crouch → CROUCH_FREEZE, anything else → CONTINUE. `live_raw`, `live_net_final` and `veto_reason` are set only on frames where the v1 net ran.

## 7. Acceptance before shadow/canary

1. **Done offline.** `cd ~/src/repo-telemetry/bot/tests/RepoBot.Tests && dotnet run -c Release -- ~/src/repo-sim-rl "/Applications/R.E.P.O.app/Contents/Resources/Data/Managed/Assembly-CSharp.dll"` compiles the bot's own `RepoSimPolicyV2.cs`. Features, logits within `1e-4`, probs within `1e-5`, mask and action 100%. It also checks that every field and state name read by reflection exists in the installed game. `tools/test_parity.py` runs it when the bot and game are present.
2. **Done offline.** `python tools/shadow_manifest.py --require-ready` exits 0. That means eligible for shadow, not control.
3. **Open.** Play with `AI/EnableShadowPolicy = true`, then run `python tools/live_parity.py --write`. Replay from raw input and from features must show 0 mismatches.
4. **Open.** Shadow review, then canary, per `docs/PROMOTION_GATE.md`; no automatic promotion.
