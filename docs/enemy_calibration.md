# Enemy calibration from real telemetry and map dumps

Generated: 2026-12-26T12:51:08+02:00 (read-only local telemetry, not shipped).

- Map dumps scanned: 27
- Enemy names observed: 22
- State-machine port coverage: **94.1%** of telemetry enemy instances, **96.6%** of map-dump enemy presence
- Constants in sim: script literals 1:1; prefab serialized values remain APPROX, using these observed ranges where available.

| Enemy | key | port | inst | snaps | maps | HP max | top states | observed speed med/p90 (m/s) | damage events |
|---|---|---|---:|---:|---:|---|---|---|---|
| Gnome | `gnome` | SM | 8 | 2417 | 8 | 20 | Despawn:13151, Roaming:2214, Spawn:153 | Roaming 2.12/3.5; Spawn 0.08/2.65 | 10x1 |
| Headman | `headman` | SM | 3 | 1687 | 4 | 250 | Roaming:1347, Chase:120, Investigate:87 | Roaming 0.41/1.08; Chase 3.89/4.29 | 50x1 |
| Shadow Child | `shadow` | SM | 3 | 1012 | 1 | 150 | Roaming:1000, Despawn:20, Spawn:12 | Roaming 0.0/0.0; Spawn 0.0/9.85 |  |
| Reaper | `reaper` | SM | 2 | 2024 | 1 | 250 | Roaming:2004, Despawn:883, Spawn:20 | Roaming 0.5/0.97; Spawn 0.0/0.46 | 10x6, 1x1 |
| Animal | `animal` | SM | 2 | 1541 | 0 | 150 | Despawn:2351, Roaming:1491, Stunned:30 | Roaming 2.26/4.51; Stunned 1.26/2.92 | 2x2 |
| Snatcher | `snatcher` | SM | 2 | 1292 | 4 | 400 | Despawn:1778, Roaming:1270, Spawn:16 | Roaming 0.02/3.28; Spawn 0.1/0.23 |  |
| Bella | `bella` | SM | 2 | 1089 | 3 | 200 | Roaming:1073, Despawn:649, Spawn:16 | Roaming 0.57/3.51; Spawn 0.0/4.4 |  |
| Gambit | `gambit` | generic | 1 | 1388 | 0 | 150 | Roaming:1376, Despawn:877, Spawn:12 | Roaming 1.29/1.39; Spawn 0.6/1.29 |  |
| Heart Hugger | `heart` | generic | 1 | 1360 | 0 | 300 | Roaming:1344, Despawn:905, Spawn:16 | Roaming 0.0/0.0; Spawn 0.0/6.44 |  |
| Oogly | `oogly` | SM | 1 | 1204 | 0 | 200 | Roaming:1191, Despawn:1061, Spawn:12 | Roaming 2.07/2.37; Spawn 0.0/2.09 |  |
| Spewer | `spewer` | SM | 1 | 1034 | 8 | 65 | Despawn:1646, Roaming:1018, Spawn:12 | Roaming 1.21/3.4; Spawn 0.54/0.65 |  |
| Apex Predator | `duck` | SM | 1 | 829 | 5 | 150 | Despawn:1436, Roaming:813, Spawn:16 | Roaming 1.71/3.01; Spawn 0.0/10.39 |  |
| Robe | `robe` | SM | 1 | 757 | 4 | 250 | Roaming:749, Despawn:455, Spawn:8 | Roaming 1.2/2.99; Spawn 0.0/0.02 |  |
| Elsa | `elsa` | SM | 1 | 745 | 1 | 600 | Despawn:1520, Roaming:726, Spawn:12 | Roaming 1.0/1.03; Spawn 0.0/11.28 |  |
| Huntsman | `huntsman` | SM | 1 | 701 | 3 | 250 | Despawn:1979, Roaming:658, Stunned:31 | Roaming 0.61/1.2; Stunned 1.06/2.67 | 100x1 |
| Rugrat | `rugrat` | SM | 1 | 700 | 0 | 150 | Despawn:1980, Roaming:674, Stunned:14 | Roaming 1.82/1.98; Stunned 1.15/3.13 |  |
| Cleanup Crew | `cleanup` | SM | 1 | 689 | 0 | 350 | Despawn:1576, Roaming:671, Spawn:12 | Roaming 1.0/1.02; Spawn 0.0/0.02 |  |
| Clown | `bella` | SM | 1 | 658 | 6 | 250 | Roaming:650, Despawn:385, Spawn:8 | Roaming 0.01/1.51; Spawn 0.0/0.0 |  |
| Tick | `tick` | SM | 1 | 345 | 3 | 10 | Despawn:698, Roaming:337, Spawn:8 | Roaming 0.0/1.33; Spawn 0.0/0.19 | 10x7 |
| Trudge | `trudge` | SM | 0 | 0 | 4 | ? |  |  |  |
| Peeper | `peeper` | SM | 0 | 0 | 2 | ? |  |  |  |
| Birthday Boy | `birthday` | generic | 0 | 0 | 2 | ? |  |  |  |

## Notes

- Speed stats exclude >15 m/s teleport/spawn spikes and Despawn state.
- `player_damaged` events usually lack `enemy_name` (only 18/75 include it in the current telemetry); those with names are listed.
- Human movement samples (local actions.jsonl, first 250k lines, speed 0-10 m/s): walk median 1.86 / p90 2.36 m/s (n=26207), sprint median 4.96 / p90 7.0 m/s (n=7092), crouch median 0.83 / p90 3.29 m/s (n=14785), carry median 1.91 / p90 2.0 m/s (n=18008).
- Map dumps (`maps/*.json`) are all Desert; telemetry covers Arctic/Manor/Museum/Wizard sessions, hence different rosters.
- Remaining roster entries without a dedicated state machine still map to a conservative armed/cover-class profile; unknown names map to `unknown`, never `headman`.
