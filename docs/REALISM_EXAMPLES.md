# Realism audit: example episodes vs game code + telemetry

Generated: 2026-12-26T12:52:00+02:00 · maps: eval_maps/ (5 held-out Desert dumps) · policy: BC baseline (`data/decision_policy.json`).

This audit picks concrete deterministic episodes and checks them against decompiled game code and real telemetry. It is intentionally blunt: grounded mechanics are marked as such, approximations are marked APPROX, and one example shows a policy failure (not a simulator bug).

## Fixed after the audit (v11)

1. **Huntsman shotgun damage 60 → 100** (telemetry `player_damaged` Huntsman event = 100; code only references the HurtCollider prefab, not its damage).
2. **Removed invented movement noise** (v10 sprint/walk/crouch radii 8/4.5/1 m). Decompiled code has no footstep investigate calls; `SemiFunc.EnemyInvestigate` is called by extraction (20 m), impacts (3/5/10/15 m), special items/vehicles and EnemyDirector post-extraction.
3. **Extraction noise** now fires once at `ExtractionPoint.StateWarning` with radius **20 m** (`SemiFunc.EnemyInvestigate(transform.position, 20f)`), instead of an artificial 35 m per-tick convergence bias.
4. **Speeds aligned to telemetry/code**: Spewer GoToPlayer 8 m/s (OverrideAgent literal), Headman Chase/ChaseSlow ~4.2 m/s (telemetry 3.89/3.98 median, 4.29/4.28 p90), Runner roam 1.0 m/s (telemetry 0.50/0.97), BombThrower roam 1.0 / fast 2.0 (telemetry 1.0; AgentMoveFast OverrideAgent(2f)), Beamer default 0.8 (telemetry p90 1.51 with 2x fast), Hunter patrol 1.2 m/s (telemetry 1.2 p90).
5. **Tick total stolen health capped at 100** (`EnemyTickAnim.maxHealth = 100` code default; telemetry health_current grew 10→50).
6. **actual_map_roster** now spawns each dump's own `enemies_at_dump` at their recorded positions (no artificial route-ahead placement). Scenario test mixes still place enemies near the route by design — that placement is a test harness, not a realism claim.
7. **Honest eval**: rules baseline saved in status, checkpoint selection uses a per-scenario survival guard vs BC/Rules, and periodic `test_eval` runs on the 5 held-out dumps instead of training maps.

## Player / movement calibration

| Mode | Telemetry median / p90 (m/s) | Simulator (m/s) |
|---|---|---|
| walk | 1.86 / 2.36 (n=26207) | 2.0 |
| sprint | 4.96 / 7.0 (n=7092) | 4.9 |
| crouch | 0.83 / 3.29 (n=14785) | 0 (CROUCH_FREEZE stationary) |
| carry | 1.91 / 2.0 (n=18008) | 2.0 |

## Damage calibration

| Enemy | Telemetry player_damaged (named events) | Simulator | Verdict |
|---|---|---|---|
| `tick` | 10×7 | 10/suck (0.8 + hp*0.01 s) | grounded |
| `reaper` | 10×6, 1×1 | 10/hit | grounded |
| `animal` | 2×2 | 2/hit | grounded |
| `headman` | 50×1 | 50/hit | grounded |
| `gnome` | 10×1 | 10/hit | grounded |
| `huntsman` | 100×1 | 100/shot | grounded |
| `shadow` | not observed with enemy_name | 50 (EnemyThinMan HurtOther literal) | grounded |
| `peeper` | not observed with enemy_name | 2/s after 3 s wait (EnemyCeilingEye literal) | grounded |
| `trudge` | not observed with enemy_name | 100 mace / 32 look-under (APPROX from docs) | APPROX |
| `cleanup` | not observed with enemy_name | 80 explosion / 45 melee (APPROX) | APPROX |
| `bella` | not observed with enemy_name | 35 laser/melee (APPROX) | APPROX |
| `robe` | not observed with enemy_name | 35 attack / 32 look-under (APPROX) | APPROX |
| `snatcher` | not observed with enemy_name | 45 front punch (APPROX) | APPROX |
| `spewer` | not observed with enemy_name | 8 puke (APPROX; HurtCollider value not in scripts) | APPROX |
| `rugrat` | not observed with enemy_name | 15 throw / 8 melee (APPROX) | APPROX |
| `duck` | not observed with enemy_name | 15 contact (APPROX) | APPROX |
| `elsa` | not observed with enemy_name | 20 contact (APPROX, big form) | APPROX |
| `oogly` | not observed with enemy_name | 25 wrestle (APPROX) | APPROX |

## Example episodes

### `huntsman_shot` — seed 500111

Result: alive=False, delivered=0.0, t=4.100000000000001, hp=0.0, reward=-2.0122999999999998, start_dist=29.5

Evidence: EnemyHunter.cs StateAim (0.25–1 s, 0.5 s shootFast), StateShoot (SphereCastAll range 50 m, radius 0.5–1.5 m), ShootRPC HurtCollider 0.25 s; telemetry player_damaged Huntsman damage=100.

Verdict: Realistic: 0.4 s after Aim, clear-LOS shot at 3.2 m kills 100 HP. Sim hit test is analytic LOS+range (not spherecast geometry), so hit geometry is approximate.

| t s | HP | option | enemy state | dist m | alert/aim | carrying | carried value | dropped loot | extraction |
|---:|---:|---|---|---:|---|---|---:|---|---|
| 2.4 | 100 | CONTINUE | Idle | 5.2 | -- | Y | 1700 |  | Idle |
| 2.5 | 100 | CONTINUE | Idle | 5.0 | -- | Y | 1700 |  | Idle |
| 2.6 | 100 | CONTINUE | Idle | 4.8 | -- | Y | 1700 |  | Idle |
| 2.7 | 100 | CONTINUE | Idle | 4.6 | -- | Y | 1700 |  | Idle |
| 2.8 | 100 | CONTINUE | Idle | 4.4 | -- | Y | 1700 |  | Idle |
| 2.9 | 100 | CONTINUE | Idle | 4.2 | -- | Y | 1700 |  | Idle |
| 3.0 | 100 | CONTINUE | Idle | 4.0 | -- | Y | 1700 |  | Idle |
| 3.1 | 100 | CONTINUE | Idle | 3.8 | -- | Y | 1700 |  | Idle |
| 3.2 | 100 | CONTINUE | Idle | 3.6 | -- | Y | 1700 |  | Idle |
| 3.3 | 100 | CONTINUE | Idle | 3.4 | -- | Y | 1700 |  | Idle |
| 3.4 | 100 | CONTINUE | Aim | 3.3 | Y- | Y | 1700 |  | Idle |
| 3.5 | 100 | CONTINUE | Aim | 3.2 | YA | Y | 1700 |  | Idle |
| 3.6 | 100 | MOVE_TO_COVER | Aim | 3.2 | YA | Y | 1700 |  | Idle |
| 3.7 | 100 | MOVE_TO_COVER | Aim | 3.2 | YA | Y | 1700 |  | Idle |
| 3.8 | 100 | MOVE_TO_COVER | Aim | 3.1 | YA | Y | 1700 |  | Idle |
| 3.9 | 100 | MOVE_TO_COVER | Aim | 3.2 | YA | Y | 1700 |  | Idle |
| 4.0 | 100 | MOVE_TO_COVER | Shoot | 3.2 | YA | Y | 1700 |  | Idle |
| 4.1 | 0 | MOVE_TO_COVER | Shoot | 3.1 | YA | Y | 1700 |  | Idle |

### `huntsman_cover_survive` — seed 505613

Result: alive=True, delivered=600.0, t=33.70000000000021, hp=100.0, reward=1.8988999999999994, start_dist=43.0

Evidence: EnemyHunter.StateShoot checks LOS / vision obstruction; EnemyVision close range 3.5 m standing / 2.0 m crouched.

Verdict: Realistic qualitative behavior: BC moves to cover/crouches when the Huntsman aims and survives the exchange; exact cover geometry is grid-based.

| t s | HP | option | enemy state | dist m | alert/aim | carrying | carried value | dropped loot | extraction |
|---:|---:|---|---|---:|---|---|---:|---|---|
| 0.0 | 100 | CONTINUE | Spawn | 11.9 | -- | Y | 600 |  | Idle |
| 1.0 | 100 | CONTINUE | Idle | 9.9 | -- | Y | 600 |  | Idle |
| 2.9 | 100 | CONTINUE | Aim | 6.2 | Y- | Y | 600 |  | Idle |
| 3.0 | 100 | CONTINUE | Aim | 6.0 | YA | Y | 600 |  | Idle |
| 3.1 | 100 | MOVE_TO_COVER | Aim | 5.8 | YA | Y | 600 |  | Idle |
| 3.9 | 100 | MOVE_TO_COVER | Shoot | 4.6 | YA | Y | 600 |  | Idle |
| 4.0 | 100 | CROUCH_FREEZE | Shoot | 4.6 | YA | Y | 600 |  | Idle |
| 5.9 | 100 | CROUCH_FREEZE | ShootEnd | 4.6 | YA | Y | 600 |  | Idle |
| 6.0 | 100 | CROUCH_FREEZE | ShootEnd | 4.6 | Y- | Y | 600 |  | Idle |
| 7.9 | 100 | CROUCH_FREEZE | Idle | 4.6 | Y- | Y | 600 |  | Idle |
| 8.0 | 100 | CROUCH_FREEZE | Idle | 4.6 | -- | Y | 600 |  | Idle |
| 8.1 | 100 | CONTINUE | Idle | 4.8 | -- | Y | 600 |  | Idle |
| 8.3 | 100 | CROUCH_FREEZE | Idle | 4.9 | -- | Y | 600 |  | Idle |
| 28.6 | 100 | CONTINUE | Roam | 16.1 | -- | - | 600 |  | Extracting |

Option counts: `{'CONTINUE': 286, 'MOVE_TO_COVER': 9, 'CROUCH_FREEZE': 42}`

### `rugrat_steal_throw` — seed 500669

Result: alive=True, delivered=810.0, t=61.600000000000605, hp=54.0, reward=0.5976999999999981, loot_value=1600.0

Evidence: EnemyValuableThrower.cs StateGetValuable (OverlapSphere player 10 m, valuables <= Big), StatePickUpTarget (releases player grabbing), StateThrow 3 s, Throw (force 20*mass + PlayerHurtMultiplier(5,2), attacks>=3 or 30% -> Leave); telemetry events valuable_damage 516, valuable_destroyed cause=damage 27.

Verdict: Qualitative match: Rugrat takes the held/dropped valuable, throws it back and the recovered value drops (1600 -> 810). Exact 25%/10% value loss and 15 throw damage are APPROX; in game value loss comes from physics impact.

| t s | HP | option | enemy state | dist m | alert/aim | carrying | carried value | dropped loot | extraction |
|---:|---:|---|---|---:|---|---|---:|---|---|
| 0.0 | 100 | CONTINUE | Spawn | 11.9 | -- | Y | 1600 |  | Idle |
| 6.2 | 100 | CONTINUE | Idle | 3.8 | -- | Y | 1600 |  | Idle |
| 7.2 | 100 | MOVE_TO_COVER | GetValuable | 2.8 | YA | Y | 1600 |  | Idle |
| 8.2 | 100 | CROUCH_FREEZE | PickUpTarget | 0.9 | Y- | Y | 1600 |  | Idle |
| 8.5 | 92 | MOVE_TO_COVER | TargetPlayer | 0.7 | YA | - | 0 |  | Idle |
| 10.5 | 84 | CROUCH_FREEZE | Throw | 0.7 | YA | - | 0 |  | Idle |
| 13.6 | 84 | CROUCH_FREEZE | Leave | 0.6 | -- | - | 0 | drop@46.5,39.0:1440 | Idle |
| 13.9 | 84 | CROUCH_FREEZE | PlayerNotice | 0.7 | YA | - | 0 | drop@46.5,39.0:1440 | Idle |
| 14.4 | 84 | CROUCH_FREEZE | GoToTarget | 0.7 | Y- | - | 0 | drop@46.5,39.0:1440 | Idle |
| 15.2 | 84 | MOVE_TO_COVER | TargetPlayer | 2.6 | Y- | - | 0 |  | Idle |
| 16.2 | 84 | MOVE_TO_COVER | Throw | 2.8 | YA | - | 0 |  | Idle |
| 19.2 | 69 | CROUCH_FREEZE | Leave | 4.0 | YA | - | 0 | drop@50.0,38.5:1080 | Idle |
| 20.2 | 69 | CONTINUE | PlayerNotice | 0.3 | YA | Y | 1080 |  | Idle |
| 20.8 | 69 | FLEE | GetValuable | 1.9 | Y- | - | 0 | drop@48.75,38.5:1080 | Idle |
| 21.1 | 69 | FLEE | TargetPlayer | 2.9 | Y- | - | 0 |  | Idle |
| 58.7 | 54 | CONTINUE | Roam | 57.0 | -- | - | 810 |  | Extracting |

### `tick_latch` — seed 500649

Result: alive=False, delivered=0.0, t=20.000000000000014, hp=0.0, reward=-2.06, loot_value=1300.0

Evidence: EnemyTick.cs StateBite: Suck() steals min(healthPerSuck=10, maxHealth-healthCurrent), suckTimer = 0.8 + syncedHealth*0.01 s; Bite ends if grab beam inactive, target >4 m or healthCurrent >= EnemyTickAnim.maxHealth=100; telemetry Tick 10 dmg ×7, health_current grew 10→50.

Verdict: Realistic: Tick latches while the player carries loot, drains 10 HP each ~0.9 s and kills an unaware carrier. Player drop/extraction (grab beam ends) detaches it.

| t s | HP | option | enemy state | dist m | alert/aim | carrying | carried value | dropped loot | extraction |
|---:|---:|---|---|---:|---|---|---:|---|---|
| 8.5 | 100 | CONTINUE | Roam | 2.8 | -- | Y | 1300 |  | Idle |
| 8.8 | 100 | CONTINUE | Roam | 2.8 | -- | Y | 1300 |  | Idle |
| 9.1 | 100 | CONTINUE | Notice | 2.2 | YA | Y | 1300 |  | Idle |
| 9.4 | 100 | CONTINUE | Notice | 1.6 | YA | Y | 1300 |  | Idle |
| 9.7 | 100 | CONTINUE | Notice | 1.0 | YA | Y | 1300 |  | Idle |
| 10.0 | 100 | CONTINUE | Bite | 0.1 | YA | Y | 1300 |  | Idle |
| 10.3 | 90 | CONTINUE | Bite | 0.0 | Y- | Y | 1300 |  | Idle |
| 10.6 | 90 | CONTINUE | Bite | 0.0 | Y- | Y | 1300 |  | Idle |
| 10.9 | 90 | CONTINUE | Bite | 0.0 | Y- | Y | 1300 |  | Idle |
| 11.2 | 80 | CONTINUE | Bite | 0.0 | Y- | Y | 1300 |  | Idle |
| 11.5 | 80 | CONTINUE | Bite | 0.0 | Y- | Y | 1300 |  | Idle |
| 11.8 | 80 | CONTINUE | Bite | 0.0 | Y- | Y | 1300 |  | Idle |
| 12.1 | 80 | CONTINUE | Bite | 0.0 | Y- | Y | 1300 |  | Idle |
| 12.4 | 70 | CONTINUE | Bite | 0.0 | Y- | Y | 1300 |  | Idle |
| 12.7 | 70 | CONTINUE | Bite | 0.0 | Y- | Y | 1300 |  | Idle |
| 13.0 | 70 | CONTINUE | Bite | 0.0 | Y- | Y | 1300 |  | Idle |
| 13.3 | 70 | CONTINUE | Bite | 0.0 | Y- | Y | 1300 |  | Idle |
| 13.6 | 60 | CONTINUE | Bite | 0.0 | Y- | Y | 1300 |  | Idle |

### `shadow_child_hit` — seed 500555

Result: alive=True, delivered=600.0, t=20.100000000000016, hp=50.0, reward=1.6897, loot_value=600.0

Evidence: EnemyThinMan.cs StateStand (acts only when enemy is on player screen), StateAttack 1 s, TentacleExtend 0.1 s, StateDamage HurtOther(50), forces release of held object, Despawn 0.4 s; cover does not stop it.

Verdict: Grounded damage/drop (50 literal, 1.1 s wind-up). Teleport placement is simplified to random navmesh points 3–20 m from the player; exact level-point selection is not ported.

| t s | HP | option | enemy state | dist m | alert/aim | carrying | carried value | dropped loot | extraction |
|---:|---:|---|---|---:|---|---|---:|---|---|
| 1.0 | 100 | CONTINUE | Stand | 7.5 | -- | Y | 600 |  | Idle |
| 1.2 | 100 | CONTINUE | OnScreen | 7.7 | Y- | Y | 600 |  | Idle |
| 1.4 | 100 | CONTINUE | OnScreen | 7.4 | Y- | Y | 600 |  | Idle |
| 1.6 | 100 | CONTINUE | Notice | 7.1 | Y- | Y | 600 |  | Idle |
| 1.8 | 100 | CONTINUE | Attack | 6.8 | YA | Y | 600 |  | Idle |
| 2.0 | 100 | CONTINUE | Attack | 6.5 | YA | Y | 600 |  | Idle |
| 2.2 | 100 | CONTINUE | Attack | 6.3 | YA | Y | 600 |  | Idle |
| 2.4 | 100 | CONTINUE | Attack | 6.5 | YA | Y | 600 |  | Idle |
| 2.6 | 100 | CONTINUE | Attack | 6.7 | YA | Y | 600 |  | Idle |
| 2.8 | 100 | CONTINUE | TentacleExtend | 7.0 | YA | Y | 600 |  | Idle |
| 3.0 | 50 | CONTINUE | Damage | 7.3 | Y- | - | 0 | drop@13.75,33.01:600 | Idle |
| 3.2 | 50 | CONTINUE | Damage | 7.4 | Y- | Y | 600 |  | Idle |
| 3.4 | 50 | CONTINUE | Damage | 7.7 | Y- | Y | 600 |  | Idle |
| 3.6 | 50 | CONTINUE | — | — | -- | Y | 600 |  | Idle |
| 3.8 | 50 | CONTINUE | — | — | -- | Y | 600 |  | Idle |
| 4.0 | 50 | CONTINUE | — | — | -- | Y | 600 |  | Idle |

### `peeper_gaze` — seed 503736

Result: alive=False, delivered=0.0, t=62.10000000000061, hp=0.0, reward=-2.186300000000002, loot_value=2400.0

Evidence: EnemyCeilingEye.cs StateHasTarget: eyeDamageWaitTimer=3 s, then HurtOther(2) every 1 s while PlayerVisionCheck (20 m + LOS) stays true; losing LOS for 0.5 s -> TargetLost 3 s -> Despawn.

Verdict: Exact gaze timing/damage. Example also exposes a policy failure, not a sim bug: the BC policy crouches in open LOS at 3.5 m and dies after ~60 s instead of breaking line of sight.

| t s | HP | option | enemy state | dist m | alert/aim | carrying | carried value | dropped loot | extraction |
|---:|---:|---|---|---:|---|---|---:|---|---|
| 3.6 | 100 | CONTINUE | Spawn | 1.5 | -- | Y | 2400 |  | Idle |
| 4.3 | 100 | CONTINUE | Spawn | 2.7 | -- | Y | 2400 |  | Idle |
| 5.0 | 100 | CONTINUE | Idle | 3.9 | -- | Y | 2400 |  | Idle |
| 5.7 | 100 | MOVE_TO_COVER | HasTarget | 3.7 | YA | Y | 2400 |  | Idle |
| 6.4 | 100 | CROUCH_FREEZE | HasTarget | 3.7 | YA | Y | 2400 |  | Idle |
| 7.1 | 100 | CROUCH_FREEZE | HasTarget | 3.6 | YA | Y | 2400 |  | Idle |
| 7.8 | 100 | CROUCH_FREEZE | HasTarget | 3.5 | YA | Y | 2400 |  | Idle |
| 8.5 | 98 | CROUCH_FREEZE | HasTarget | 3.6 | YA | Y | 2400 |  | Idle |
| 9.2 | 98 | CROUCH_FREEZE | HasTarget | 3.6 | YA | Y | 2400 |  | Idle |
| 9.9 | 96 | CROUCH_FREEZE | HasTarget | 3.5 | YA | Y | 2400 |  | Idle |
| 10.6 | 94 | CROUCH_FREEZE | HasTarget | 3.6 | YA | Y | 2400 |  | Idle |
| 11.3 | 94 | CROUCH_FREEZE | HasTarget | 3.5 | YA | Y | 2400 |  | Idle |
| 12.0 | 92 | MOVE_TO_COVER | HasTarget | 3.6 | YA | Y | 2400 |  | Idle |
| 12.7 | 90 | CROUCH_FREEZE | HasTarget | 3.6 | YA | Y | 2400 |  | Idle |
| 13.4 | 90 | CROUCH_FREEZE | HasTarget | 3.5 | YA | Y | 2400 |  | Idle |
| 14.1 | 88 | CROUCH_FREEZE | HasTarget | 3.6 | YA | Y | 2400 |  | Idle |
| 14.8 | 86 | CROUCH_FREEZE | HasTarget | 3.5 | YA | Y | 2400 |  | Idle |
| 15.5 | 86 | CROUCH_FREEZE | HasTarget | 3.5 | YA | Y | 2400 |  | Idle |

### `extraction_noise` — seed 500766

Result: alive=True, delivered=1900.0, t=16.19999999999996, hp=100.0, reward=1.9514, start_dist=19.0

Evidence: ExtractionPoint.cs StateWarning: SemiFunc.EnemyInvestigate(transform.position, 20f). Decompiled code has no player-footstep noise calls; EnemyInvestigate is triggered by extraction, impacts, special items/vehicles, and EnemyDirector post-extraction.

Verdict: Grounded: extraction activation now emits a 20 m investigate noise. The earlier v10 sprint/walk/crouch movement noise was invented and removed in v11.

| t s | HP | option | enemy state | dist m | alert/aim | carrying | carried value | dropped loot | extraction |
|---:|---:|---|---|---:|---|---|---:|---|---|
| 7.0 | 100 | CONTINUE | Idle | 15.4 | -- | Y | 1900 |  | Idle |
| 7.2 | 100 | CONTINUE | Idle | 15.8 | -- | Y | 1900 |  | Idle |
| 7.4 | 100 | CONTINUE | Idle | 16.2 | -- | Y | 1900 |  | Idle |
| 7.6 | 100 | CONTINUE | Idle | 16.6 | -- | Y | 1900 |  | Idle |
| 7.8 | 100 | CONTINUE | Idle | 17.0 | -- | Y | 1900 |  | Idle |
| 8.0 | 100 | CONTINUE | Idle | 17.4 | -- | Y | 1900 |  | Idle |
| 8.2 | 100 | CONTINUE | InvestigateWalk | 17.3 | Y- | - | 1900 |  | Warning |
| 8.4 | 100 | CONTINUE | InvestigateWalk | 16.6 | Y- | - | 1900 |  | Warning |
| 8.6 | 100 | CONTINUE | InvestigateWalk | 15.8 | Y- | - | 1900 |  | Warning |
| 8.8 | 100 | CONTINUE | InvestigateWalk | 15.0 | Y- | - | 1900 |  | Warning |
| 9.0 | 100 | CONTINUE | InvestigateWalk | 14.2 | Y- | - | 1900 |  | Warning |
| 9.2 | 100 | CONTINUE | InvestigateWalk | 13.4 | Y- | - | 1900 |  | Warning |
| 9.4 | 100 | CONTINUE | InvestigateWalk | 12.5 | Y- | - | 1900 |  | Warning |
| 9.6 | 100 | CONTINUE | InvestigateWalk | 12.7 | Y- | - | 1900 |  | Warning |
| 9.8 | 100 | CONTINUE | InvestigateWalk | 12.4 | Y- | - | 1900 |  | Warning |
| 10.0 | 100 | CONTINUE | InvestigateWalk | 12.0 | Y- | - | 1900 |  | Warning |
| 10.2 | 100 | CONTINUE | InvestigateWalk | 11.7 | Y- | - | 1900 |  | Warning |
| 10.4 | 100 | CONTINUE | InvestigateWalk | 11.4 | Y- | - | 1900 |  | Warning |

### `actual_map_roster` — seed 500740

Result: alive=True, delivered=2600.0, t=26.900000000000112, hp=50.0, reward=1.6692999999999998

Evidence: Map dumps repo.map_dump.v1 enemies_at_dump names/positions/states; old v10 placed a fixed default-dump roster ahead of the player as a test harness.

Verdict: Realistic placement: each dump's own recorded enemies spawn near their recorded positions. Consequence: with no movement noise and often far-away dump enemies, actual_map_roster does not guarantee an encounter (in a 20-episode BC check all 20 survived and delivered); threat coverage stays in the enemy scenarios.

Dump `enemies_at_dump`: `[('Shadow Child', 'shadow', 37.57, 69.29, 'Roaming')]`

Sim initial enemies: `[('shadow', 37.5, 69.5)]`

## Known deviations / not modeled yet

- 2D 0.5 m grid rasterized from the real NavMesh; no verticality, stairs/drops/jumps, carts, movable props, or multi-floor layers. Doors are forced passable (bot opens them).
- Player upgrades (health/energy/sprint/grab strength/etc.) are not modeled; crouch-move is collapsed into CROUCH_FREEZE (stationary).
- Prefab-serialized constants (enemy speeds, vision distances, HurtCollider damage) are not in the C# scripts; unobserved values remain APPROX and are marked in code (`APPROX`) and in the damage table.
- Enemy pathing uses BFS on the grid with simple steering; no physics, no projectile trajectories, no sound-propagation occlusion. Hits are range/LOS/vision-cone tests.
- Generic profiles remain for Gambit, Heart Hugger, Birthday Boy and the rest of the roster without a dedicated state machine; small passive Elsa/petting is not modeled (Elsa scenario is the big form).
- EnemyVision facing uses the enemy heading, which only updates while moving/attacking; idle enemies do not scan their heads/views like animated prefabs.
- Loot value loss per Rugrat throw and explosion is approximate; exact game value loss depends on physics impact velocity/mass.
- Line of sight is a 2D torso-height grid trace; it ignores crouch height differences and small props.
