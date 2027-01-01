# RepoBot 2D Simulation RL Lab

Real-map (Desert NavMesh dump) 2D simulator and masked PPO training lab for the RepoBot option policy.

- `tools/sim_repo.py` — real-map loader, grid pathfinding, scenarios, 44-feature perception schema
- `tools/repo_enemies.py`, `tools/repo_enemies_extra.py`, `tools/repo_enemies_new.py`, `tools/repo_enemies_v15.py` — all 31 R.E.P.O. enemies as state machines + `VisionModel`, ported from decompiled game code (unknown names fail safe)
- `tools/repo_fight.py` + `data/valuables.json` — enemy health, weapons, throwing and slamming (v16), enemy counts per level and orbs (v17), read from the game files
- `tools/realism_examples.py` — generates `docs/REALISM_EXAMPLES.md/.json`: deterministic example traces audited against decompiled code + telemetry (and lists known deviations)
- `tools/enemy_calibration.py` — calibrates enemy frequency/health/speeds/damage from real local telemetry + map dumps (`docs/enemy_calibration.md`)
- `tools/make_map_split.py` — audits Desert dumps, rejects partial geometry, writes `maps_train/` (18) and `eval_maps/` (5 held-out) + `docs/MAP_AUDIT.md`
- `tools/train_rl_sim.py` — masked PPO + value net + GAE, resumable checkpoints, validation/held-out test, rollback
- `tools/gate_eval.py` — paired held-out-map gate evaluation (multi-held-out dump rotation, scenario subset, parallel workers, bootstrap CIs)
- `cs/RepoSimParity/` — validated C# reference implementation of the 44-feature schema, v12 mask and policy loader (fixture runner)
- `maps/desert.json` — real Desert map dump (NavMesh/colliders/doors/extraction/valuables/enemies); `maps_train/` + `eval_maps/` for v10
- `data/decision_policy.json` — starting behaviour-cloning MLP (live policy untouched)
- `server.py` — native Python HTTP server + background RL worker and showcase worker
- `web/` — vanilla HTML/CSS/JS frontend (`index.html` simulation workspace, `experiments.html` experiment results, `styles.css`, `api.js`, `labels.js`, `map-renderer.js`, `simulation.js`, `experiments.js`)
- `tools/make_progress_page.py` — writes `docs/experiments_data.json` and `docs/progress_history.json` for the Experiments page
- `tools/test_sim.py`, `tools/test_parity.py`, `tools/test_web.py`, `tools/test_web_js.mjs` — sanity checks

Quick checks:
```
~/src/repo-telemetry/.venv/bin/python tools/test_sim.py
~/src/repo-telemetry/.venv/bin/python tools/test_parity.py
~/src/repo-telemetry/.venv/bin/python tools/enemy_calibration.py
~/src/repo-telemetry/.venv/bin/python tools/make_map_split.py
~/src/repo-telemetry/.venv/bin/python tools/feature_parity_fixtures.py
dotnet run --project cs/RepoSimParity -c Release -- docs/feature_parity_fixtures.json
```

Endpoints: `/` simulation, `/experiments` experiment results, `/api/status`, `/api/sim`, `/api/control` (GET/POST), `/api/scenarios`, `/api/map_info`, `/api/experiments_data`, `/api/health`.

The RL candidate is saved under `data/rl_runs/server_v18/best_policy.json`; it never overwrites the live bot policy automatically. Trainer terminology: masked PPO with value network and GAE since eval_version 5; older notes mentioning REINFORCE refer to pre-v5 iterations. eval_version 6 introduced real-valuable starts (18-75 m walking route to the real extraction) carrying real value; eval_version 7 fixed stale per-tick player speed; eval_version 8 trains across 8 real Desert dumps (per-seed rotation) to improve generalization; eval_version 9 fixes cover/flee decision chattering and timeout reward; eval_version 10 adds 10 more ported enemy state machines (17 total; unknown enemies fail safe), human-calibrated player speeds, loot mechanics, and an audited 23-dump split (18 train in `maps_train/`, 5 held-out in `eval_maps/`). eval_version 11 fixes realism issues from `docs/REALISM_EXAMPLES.md` (Huntsman 100 dmg, real extraction/impact noise only, calibrated speeds, Tick 100 cap, recorded dump roster positions) and adds rules baseline + survival-guarded checkpoint selection + held-out-dump test eval. eval_version 12 adds the Snatcher FLEE→cover safety mask, warm-starts from the v11 latest candidate, and relaxes the best-checkpoint guard to 1.5 SE. eval_version 13 reads enemy values from the game (`docs/PREFAB_VALUES.md`). eval_version 14 adds the player's movement options (sneak, sprint, slide, jump, tumble, crawl under furniture) and real stamina. eval_version 15 runs every enemy on its own game code, 16 adds throwing, slamming and weapons, and 17 plays whole rounds (truck, loot, quota, extraction) with smooth movement. eval_version 18 switches throwing off (its aim was a guess and too strong) and lets orbs and other weak loot break as in the game. Scores are not comparable across versions. Plan: `docs/ROADMAP.md`.
