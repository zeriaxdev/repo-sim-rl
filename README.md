# RepoBot 2D Simulation RL Lab

Real-map (Desert NavMesh dump) 2D simulator + REINFORCE training loop for the RepoBot option policy.

- `tools/sim_repo.py` — map loader, grid pathfinding, scenario episodes
- `tools/repo_enemies.py` — ported Trudge/Gnome/ExtractionPoint state machines from decompiled game code
- `tools/train_rl_sim.py` — masked REINFORCE fine-tuning, resumable checkpoints
- `maps/desert.json` — real Desert map dump (NavMesh/colliders/doors/extraction/enemies)
- `data/decision_policy.json` — starting behaviour-cloning MLP
- `server.py` — dashboard + background RL worker (DollarDeploy native Python app)

Endpoints: `/` dashboard, `/api/status`, `/api/health`, `/health`.

The RL candidate is saved under `data/rl_runs/server/best_policy.json`; it never overwrites the live bot policy automatically.
