# Realism audit: example episodes vs game code + telemetry

Generated: 2026-12-28T02:08:26+02:00 · maps: eval_maps/ (5 held-out Desert dumps) · policy: BC baseline (`data/decision_policy.json`).

This audit picks concrete deterministic episodes and checks them against decompiled game code and real telemetry. It is intentionally blunt: grounded mechanics are marked as such, approximations are marked APPROX, and one example shows a policy failure (not a simulator bug).

## Fixed after the audit (v11)

1. **Huntsman shotgun damage 60 → 100** (telemetry `player_damaged` Huntsman event = 100; code only references the HurtCollider prefab, not its damage).
2. **Movement noise** (v10 invented radii 8/4.5/1 m). **Correction, v13:** v11 removed footsteps completely, claiming the code has none. That was wrong: `PlayerAvatar.Footstep` calls `EnemyDirector.SetInvestigate` with 5 m sprinting and 1 m walking, and crouching is silent. v13 uses those values, times each enemy's hearing multiplier (Huntsman 5).
3. **Extraction noise** now fires once at `ExtractionPoint.StateWarning` with radius **20 m** (`SemiFunc.EnemyInvestigate(transform.position, 20f)`), instead of an artificial 35 m per-tick convergence bias.
4. **Speeds aligned to telemetry/code**: Spewer GoToPlayer 8 m/s (OverrideAgent literal), Headman Chase/ChaseSlow ~4.2 m/s (telemetry 3.89/3.98 median, 4.29/4.28 p90), Runner roam 1.0 m/s (telemetry 0.50/0.97), BombThrower roam 1.0 / fast 2.0 (telemetry 1.0; AgentMoveFast OverrideAgent(2f)), Beamer default 1.5 (prefab, v13; telemetry p90 1.51), Hunter patrol 1.2 m/s (telemetry 1.2 p90).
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

Result: alive=False, delivered=0.0, t=3.600000000000002, hp=0.0, reward=-2.0108, start_dist=29.5

Evidence: EnemyHunter.cs StateAim (0.25–1 s, 0.5 s shootFast), StateShoot (SphereCastAll range 50 m, radius 0.5–1.5 m), ShootRPC HurtCollider 0.25 s; telemetry player_damaged Huntsman damage=100.

Verdict: Realistic: 0.4 s after Aim, clear-LOS shot at 3.2 m kills 100 HP. The shot goes through the point it heard; a player away from that line is missed (2D sphere cast).

| t s | HP | option | enemy state | dist m | alert/aim | carrying | carried value | dropped loot | extraction |
|---:|---:|---|---|---:|---|---|---:|---|---|
| 1.9 | 100 | CONTINUE | Idle | 6.2 | -- | Y | 1700 |  | Idle |
| 2.0 | 100 | CONTINUE | Idle | 6.0 | -- | Y | 1700 |  | Idle |
| 2.1 | 100 | CONTINUE | Idle | 5.8 | -- | Y | 1700 |  | Idle |
| 2.2 | 100 | CONTINUE | Idle | 5.6 | -- | Y | 1700 |  | Idle |
| 2.3 | 100 | CONTINUE | Idle | 5.4 | -- | Y | 1700 |  | Idle |
| 2.4 | 100 | CONTINUE | Idle | 5.2 | -- | Y | 1700 |  | Idle |
| 2.5 | 100 | CONTINUE | Idle | 5.0 | -- | Y | 1700 |  | Idle |
| 2.6 | 100 | CONTINUE | Idle | 4.8 | -- | Y | 1700 |  | Idle |
| 2.7 | 100 | CONTINUE | Idle | 4.6 | -- | Y | 1700 |  | Idle |
| 2.8 | 100 | CONTINUE | Idle | 4.4 | -- | Y | 1700 |  | Idle |
| 2.9 | 100 | CONTINUE | Aim | 4.2 | Y- | Y | 1700 |  | Idle |
| 3.0 | 100 | CONTINUE | Aim | 4.0 | YA | Y | 1700 |  | Idle |
| 3.1 | 100 | CONTINUE | Aim | 3.8 | YA | Y | 1700 |  | Idle |
| 3.2 | 100 | MOVE_TO_COVER | Aim | 3.9 | YA | Y | 1700 |  | Idle |
| 3.3 | 100 | MOVE_TO_COVER | Aim | 4.0 | YA | Y | 1700 |  | Idle |
| 3.4 | 100 | MOVE_TO_COVER | Aim | 4.1 | YA | Y | 1700 |  | Idle |
| 3.5 | 100 | MOVE_TO_COVER | Shoot | 4.0 | YA | Y | 1700 |  | Idle |
| 3.6 | 0 | MOVE_TO_COVER | Shoot | 3.8 | YA | Y | 1700 |  | Idle |

### `huntsman_cover_survive` — seed 514652

Result: alive=True, delivered=2900.0, t=59.500000000000576, hp=100.0, reward=1.8214999999999983, start_dist=58.5

Evidence: EnemyHunter.StateShoot checks LOS / vision obstruction. The Hunter prefab has no EnemyVision: it reacts to noise (range x5) and touch only.

Verdict: Realistic qualitative behavior: BC moves to cover/crouches when the Huntsman aims and survives the exchange; exact cover geometry is grid-based.

| t s | HP | option | enemy state | dist m | alert/aim | carrying | carried value | dropped loot | extraction |
|---:|---:|---|---|---:|---|---|---:|---|---|
| 0.0 | 100 | CONTINUE | Spawn | 8.7 | -- | Y | 2900 |  | Idle |
| 17.4 | 100 | CONTINUE | InvestigateWalk | 5.0 | Y- | Y | 2900 |  | Idle |
| 21.4 | 100 | CROUCH_FREEZE | ShootEnd | 4.3 | Y- | Y | 2900 |  | Idle |
| 23.8 | 100 | MOVE_TO_COVER | Aim | 4.7 | YA | Y | 2900 |  | Idle |
| 26.3 | 100 | CONTINUE | InvestigateWalk | 4.4 | Y- | Y | 2900 |  | Idle |
| 28.3 | 100 | CROUCH_FREEZE | Shoot | 3.3 | YA | Y | 2900 |  | Idle |
| 32.5 | 100 | CONTINUE | Idle | 3.4 | -- | Y | 2900 |  | Idle |
| 33.2 | 100 | MOVE_TO_COVER | Aim | 4.0 | YA | Y | 2900 |  | Idle |
| 37.5 | 100 | CROUCH_FREEZE | LeaveStart | 3.2 | Y- | Y | 2900 |  | Idle |
| 38.0 | 100 | CONTINUE | LeaveStart | 3.4 | Y- | Y | 2900 |  | Idle |
| 38.5 | 100 | MOVE_TO_COVER | LeaveStart | 3.2 | Y- | Y | 2900 |  | Idle |
| 39.0 | 100 | CONTINUE | LeaveStart | 3.3 | Y- | Y | 2900 |  | Idle |
| 40.9 | 100 | CONTINUE | Leave | 3.8 | Y- | Y | 2900 |  | Idle |
| 59.4 | 100 | CROUCH_FREEZE | InvestigateWalk | 5.7 | Y- | - | 2900 |  | Extracting |

Option counts: `{'CONTINUE': 365, 'MOVE_TO_COVER': 101, 'CROUCH_FREEZE': 128, 'FLEE': 1}`

### `rugrat_steal_throw` — seed 500407

Result: alive=True, delivered=729.0, t=39.20000000000029, hp=76.0, reward=1.220399999999999, loot_value=1000.0

Evidence: EnemyValuableThrower.cs StateGetValuable (OverlapSphere player 10 m, valuables <= Big), StatePickUpTarget (releases player grabbing), StateThrow 3 s, Throw (force 20*mass + PlayerHurtMultiplier(5,2), attacks>=3 or 30% -> Leave); telemetry events valuable_damage 516, valuable_destroyed cause=damage 27.

Verdict: Qualitative match: Rugrat takes the held/dropped valuable, throws it back and the recovered value drops (1600 -> 810). Exact 25%/10% value loss and 15 throw damage are APPROX; in game value loss comes from physics impact.

| t s | HP | option | enemy state | dist m | alert/aim | carrying | carried value | dropped loot | extraction |
|---:|---:|---|---|---:|---|---|---:|---|---|
| 0.0 | 100 | CONTINUE | Spawn | 6.7 | -- | Y | 1000 |  | Idle |
| 4.9 | 100 | CONTINUE | PlayerNotice | 3.5 | YA | Y | 1000 |  | Idle |
| 5.4 | 100 | MOVE_TO_COVER | GetValuable | 3.2 | YA | Y | 1000 |  | Idle |
| 5.6 | 100 | MOVE_TO_COVER | GoToTarget | 2.9 | Y- | Y | 1000 |  | Idle |
| 6.2 | 100 | CROUCH_FREEZE | PickUpTarget | 1.0 | Y- | Y | 1000 |  | Idle |
| 6.4 | 92 | CROUCH_FREEZE | TargetPlayer | 0.9 | YA | - | 0 |  | Idle |
| 7.3 | 92 | CROUCH_FREEZE | TargetPlayer | 1.8 | YA | - | 0 |  | Idle |
| 8.1 | 84 | MOVE_TO_COVER | TargetPlayer | 1.9 | YA | - | 0 |  | Idle |
| 8.5 | 84 | CROUCH_FREEZE | Throw | 1.9 | YA | - | 0 |  | Idle |
| 11.5 | 84 | CROUCH_FREEZE | GetValuable | 1.9 | YA | - | 0 | drop@57.0,27.5:900 | Idle |
| 11.7 | 84 | CROUCH_FREEZE | GoToTarget | 1.9 | Y- | - | 0 | drop@57.0,27.5:900 | Idle |
| 11.9 | 84 | CROUCH_FREEZE | TargetPlayer | 2.2 | Y- | - | 0 |  | Idle |
| 14.1 | 84 | CROUCH_FREEZE | Throw | 2.2 | YA | - | 0 |  | Idle |
| 17.1 | 84 | CROUCH_FREEZE | Leave | 2.2 | YA | - | 0 | drop@55.0,28.5:810 | Idle |
| 17.9 | 84 | CROUCH_FREEZE | PlayerNotice | 1.0 | YA | - | 0 | drop@55.0,28.5:810 | Idle |
| 34.1 | 76 | CONTINUE | Leave | 24.2 | -- | - | 729 |  | Extracting |

### `tick_latch` — seed 500649

Result: alive=False, delivered=0.0, t=15.79999999999996, hp=0.0, reward=-2.0473999999999997, loot_value=1300.0

Evidence: EnemyTick.cs StateBite: Suck() steals min(healthPerSuck=10, maxHealth-healthCurrent), suckTimer = 0.8 + syncedHealth*0.01 s; Bite ends if grab beam inactive, target >4 m or healthCurrent >= EnemyTickAnim.maxHealth=100; telemetry Tick 10 dmg ×7, health_current grew 10→50.

Verdict: Realistic: Tick latches while the player carries loot, drains 10 HP each ~0.9 s and kills an unaware carrier. Player drop/extraction (grab beam ends) detaches it.

| t s | HP | option | enemy state | dist m | alert/aim | carrying | carried value | dropped loot | extraction |
|---:|---:|---|---|---:|---|---|---:|---|---|
| 4.3 | 100 | CONTINUE | Idle | 3.7 | -- | Y | 1300 |  | Idle |
| 4.6 | 100 | CONTINUE | Roam | 3.5 | -- | Y | 1300 |  | Idle |
| 4.9 | 100 | CONTINUE | Notice | 3.0 | YA | Y | 1300 |  | Idle |
| 5.2 | 100 | CONTINUE | Notice | 2.6 | YA | Y | 1300 |  | Idle |
| 5.5 | 100 | CONTINUE | Notice | 2.2 | YA | Y | 1300 |  | Idle |
| 5.8 | 100 | CONTINUE | Bite | 1.6 | YA | Y | 1300 |  | Idle |
| 6.1 | 90 | CONTINUE | Bite | 0.0 | Y- | Y | 1300 |  | Idle |
| 6.4 | 90 | CONTINUE | Bite | 0.0 | Y- | Y | 1300 |  | Idle |
| 6.7 | 90 | CONTINUE | Bite | 0.0 | Y- | Y | 1300 |  | Idle |
| 7.0 | 80 | CONTINUE | Bite | 0.0 | Y- | Y | 1300 |  | Idle |
| 7.3 | 80 | CONTINUE | Bite | 0.0 | Y- | Y | 1300 |  | Idle |
| 7.6 | 80 | CONTINUE | Bite | 0.0 | Y- | Y | 1300 |  | Idle |
| 7.9 | 80 | CONTINUE | Bite | 0.0 | Y- | Y | 1300 |  | Idle |
| 8.2 | 70 | CONTINUE | Bite | 0.0 | Y- | Y | 1300 |  | Idle |
| 8.5 | 70 | CONTINUE | Bite | 0.0 | Y- | Y | 1300 |  | Idle |
| 8.8 | 70 | CONTINUE | Bite | 0.0 | Y- | Y | 1300 |  | Idle |
| 9.1 | 70 | CONTINUE | Bite | 0.0 | Y- | Y | 1300 |  | Idle |
| 9.4 | 60 | CONTINUE | Bite | 0.0 | Y- | Y | 1300 |  | Idle |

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

### `extraction_noise` — seed 500504

Result: alive=True, delivered=600.0, t=39.30000000000029, hp=100.0, reward=1.8820999999999992, start_dist=67.0

Evidence: ExtractionPoint.cs StateWarning: SemiFunc.EnemyInvestigate(transform.position, 20f). Other noise: impacts, special items/vehicles, EnemyDirector post-extraction, and footsteps (PlayerAvatar.Footstep: sprint 5 m, walk 1 m).

Verdict: Grounded: extraction activation now emits a 20 m investigate noise. Footstep noise was wrongly removed in v11 and restored with the game values in v13.

| t s | HP | option | enemy state | dist m | alert/aim | carrying | carried value | dropped loot | extraction |
|---:|---:|---|---|---:|---|---|---:|---|---|
| 30.1 | 100 | CONTINUE | Idle | 43.0 | -- | Y | 600 |  | Idle |
| 30.3 | 100 | CONTINUE | Idle | 42.6 | -- | Y | 600 |  | Idle |
| 30.5 | 100 | CONTINUE | Idle | 42.2 | -- | Y | 600 |  | Idle |
| 30.7 | 100 | CONTINUE | Idle | 41.8 | -- | Y | 600 |  | Idle |
| 30.9 | 100 | CONTINUE | Idle | 41.5 | -- | Y | 600 |  | Idle |
| 31.1 | 100 | CONTINUE | Idle | 41.1 | -- | Y | 600 |  | Idle |
| 31.3 | 100 | CONTINUE | InvestigateWalk | 41.5 | Y- | - | 600 |  | Warning |
| 31.5 | 100 | CONTINUE | InvestigateWalk | 41.9 | Y- | - | 600 |  | Warning |
| 31.7 | 100 | CONTINUE | InvestigateWalk | 42.2 | Y- | - | 600 |  | Warning |
| 31.9 | 100 | CONTINUE | InvestigateWalk | 42.6 | Y- | - | 600 |  | Warning |
| 32.1 | 100 | CONTINUE | InvestigateWalk | 42.9 | Y- | - | 600 |  | Warning |
| 32.3 | 100 | CONTINUE | InvestigateWalk | 43.2 | Y- | - | 600 |  | Warning |
| 32.5 | 100 | CONTINUE | InvestigateWalk | 43.5 | Y- | - | 600 |  | Warning |
| 32.7 | 100 | CONTINUE | InvestigateWalk | 43.9 | Y- | - | 600 |  | Warning |
| 32.9 | 100 | CONTINUE | InvestigateWalk | 43.7 | Y- | - | 600 |  | Warning |
| 33.1 | 100 | CONTINUE | InvestigateWalk | 43.6 | Y- | - | 600 |  | Warning |
| 33.3 | 100 | CONTINUE | InvestigateWalk | 43.4 | Y- | - | 600 |  | Warning |
| 33.5 | 100 | CONTINUE | InvestigateWalk | 43.3 | Y- | - | 600 |  | Warning |

### `actual_map_roster` — seed 500740

Result: alive=True, delivered=2600.0, t=26.900000000000112, hp=50.0, reward=1.6692999999999998

Evidence: Map dumps repo.map_dump.v1 enemies_at_dump names/positions/states; old v10 placed a fixed default-dump roster ahead of the player as a test harness.

Verdict: Realistic placement: each dump's own recorded enemies spawn near their recorded positions. Consequence: with often far-away dump enemies, actual_map_roster does not guarantee an encounter (in a 20-episode BC check all 20 survived and delivered); threat coverage stays in the enemy scenarios.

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
