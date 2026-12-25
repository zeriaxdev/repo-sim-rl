# RepoBot 2D Simulation RL Lab

Real-map (Desert NavMesh dump) 2D simulator and masked PPO training lab for the RepoBot option policy.

- `tools/sim_repo.py` — real-map loader, grid pathfinding, scenarios, 44-feature perception schema
- `tools/repo_enemies.py`, `tools/repo_enemies_extra.py` — ported R.E.P.O. enemy state machines and `VisionModel` from decompiled game code
- `tools/train_rl_sim.py` — masked PPO + value net + GAE, resumable checkpoints, validation/held-out test, rollback
- `maps/desert.json` — real Desert map dump (NavMesh/colliders/doors/extraction/valuables/enemies)
- `data/decision_policy.json` — starting behaviour-cloning MLP (live policy untouched)
- `server.py` — native Python HTTP server + background RL worker and showcase worker
- `web/` — vanilla HTML/CSS/JS frontend (`index.html` simulation workspace, `experiments.html` experiment results, `styles.css`, `api.js`, `map-renderer.js`, `simulation.js`, `experiments.js`)
- `tools/make_progress_page.py` — writes `docs/experiments_data.json` and `docs/progress_history.json` for the Experiments page
- `tools/test_sim.py`, `tools/test_web.py`, `tools/test_web_js.mjs` — sanity checks

Endpoints: `/` simulation, `/experiments` experiment results, `/api/status`, `/api/sim`, `/api/control` (GET/POST), `/api/scenarios`, `/api/map_info`, `/api/experiments_data`, `/api/health`.

The RL candidate is saved under `data/rl_runs/server_v9/best_policy.json`; it never overwrites the live bot policy automatically. Trainer terminology: masked PPO with value network and GAE since eval_version 5; older notes mentioning REINFORCE refer to pre-v5 iterations. eval_version 6 introduced real-valuable starts (18-75 m walking route to the real extraction) carrying real value; eval_version 7 fixed stale per-tick player speed; eval_version 8 trains across 8 real Desert dumps (per-seed rotation) to improve generalization; eval_version 9 fixes cover/flee decision chattering and timeout reward. v6/v7/v8/v9 scores are not comparable with earlier versions.
