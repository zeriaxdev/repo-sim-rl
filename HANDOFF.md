# repo-sim-rl — handoff / Claude continuation notes (2026-12-23)

## What this is
2D real-map (Desert NavMesh) RL lab for RepoBot's 5-option threat policy.
Deployed as DollarDeploy app `https://reposim.s8u5a990.dollardeploy.app/` (app id `cmy06q1cr0629eq0wwryjyr0g`, repo `zeriaxdev/repo-sim-rl` branch `master`).
The RL best/latest candidates here are **sim-only**; never auto-promote to the live bot's `decision_policy.json`.

## Major fixes made 2026-12-23
1. **Why nothing improved before**: the safety `veto()` mask forced FLEE for every alerted cover-class enemy and CONTINUE for gnomes while carrying, making Snatcher / Cleanup Crew / hard_mix / gnome scenarios unwinnable (0% survival → no RL signal). Mask now:
   - gnome: throw if empty-handed within 2.35 m; otherwise allow CONTINUE/FLEE (FLEE doesn't drop loot for gnomes)
   - cleanup (explosive): allow MOVE_TO_COVER when cover exists; allow CROUCH_FREEZE only when LOS already blocked; else FLEE
   - snatcher: react when within notice range; cover/crouch-if-hidden/flee only; never CONTINUE casually
   - cover-class: allow MOVE_TO_COVER when available; never freeze in the open
   - alert + close hard-chase veto: disallow CONTINUE
2. **Feature fixes** (same 28-dim vector so old BC weights still load):
   - feature 7 (`stunned`, constant 0 in BC) is now `cover_available`
   - feature 27 (`slow_chaser` duplicate) is now `los_blocked`
   - features() can only see env; `los` now passed in env.
3. **Reward shaping** in `sim_repo.run_episode`: extracted alive +2.0; reached extraction pad +0.6; survived no progress +0.05; died −1.5 (+0.4 if extraction active); minus hp loss *0.5 and 0.003*t. Same scale for training and eval.
4. **RL training** `train_rl_sim.py`:
   - epsilon-uniform exploration (default 0.15) over masked allowed actions — BC policy was saturated with p≈0 on cover, so RL could never sample MOVE_TO_COVER
   - hard-scenario weighted sampling (hard_mix/actual_map_roster 2.2x; cleanup/snatcher/gnomes 1.8x; mixed 1.5x)
   - robust held-out eval: 20 episodes/scenario fixed seeds (was 3, noisy); eval version 2; new checkpoint field; fresh run dir `server_v2` so old checkpoint doesn't poison best_eval
   - rollback to best held-out checkpoint when eval drops by >0.12 (`--rollback-delta`), resetting Adam state
   - optimizer state saved in checkpoint; last_eval persisted in status between saves (fixed dashboard showing null)
5. **Dashboard/server**: worker defaults batch 64, eval every 40 batches, 20 eval episodes/scenario; showcase now loads `data/rl_runs/server_v2/best_policy.json` when present (label "RL CANDIDATE") and reloads on mtime change, falling back to pure neural.

## Local test evidence (before deploy)
Seed 7, batch 64, eval 10 eps/scenario:
- BC base eval mean **+0.328** → RL best **+0.518** after 40 batches (~30 s locally; ~105 eps/s idle local, deployed ~10x slower).
- Per scenario (best): trudge surv 1.0; robe 1.0/deliv 1.0; headman 1.0/1.0; huntsman 1.0/0; snatcher 1.0/0; gnomes 1.0/1.0; cleanup 1.0/0; mixed 1.0/1.0; hard_mix 0; actual_map_roster 1.0/0.
- Note: survivors on snatcher/cleanup often hide until timeout (reward −0.13), not yet delivering; hard_mix still unsolved. Next improvements: encourage re-engaging extraction after alert drops, multi-enemy handling, more enemy state machines.

## Next steps if continuing
- Improve multi-enemy/hard_mix handling (nearest-enemy feature only right now; add second-nearest enemy features or multi-threat encoding; careful with 28-dim shape or update BC policy too).
- Add extraction-progress feature; after enemy loses interest, policy should resume delivery.
- Port remaining enemy SMs from `/private/tmp/repodecomp_all` (Huntsman, Cleanup Crew, Snatcher) instead of simplified approximations.
- Consider behavior-cloning from a stronger scripted teacher for multi-enemy states, then RL fine-tune (tried single-enemy teacher: cleanup 1.0 but huntsman/snatcher OOD failures; not committed).
- Keep best policy selection on robust eval only; verify deployed `/api/status` shows `eval_version: 2`, run `server_v2`, `best_eval_mean` improving over ~days before any shadow/canary live test.

## Commands
```bash
cd ~/src/repo-sim-rl
~/src/repo-telemetry/.venv/bin/python tools/train_rl_sim.py --run-dir /tmp/rl --batches 80 --batch-episodes 64 --eval-every 20 --eval-episodes 10 --seed 7
# deployed worker (server.py):
#   tools/train_rl_sim.py --run-dir data/rl_runs/server_v2 --forever --resume --batch-episodes 64 --eval-every 40 --eval-episodes 20 --save-every 10 --seed 7
```
Endpoint checks: `/api/status` (worker + eval), `/api/sim` (showcase snapshot), `/api/map_info`.

## Paste-ready prompt for another Claude session
> Read `~/src/repo-sim-rl/HANDOFF.md`, `server.py`, `tools/sim_repo.py`, `tools/train_rl_sim.py`, `tools/sim_live.py` and `docs/HANDOFF_2026-12-23.md` (in `~/src/repo-telemetry`). The 2D real-map RL lab is deployed on DollarDeploy (`https://reposim.s8u5a990.dollardeploy.app/`, repo `zeriaxdev/repo-sim-rl`) and should keep training overnight with the new `server_v2` run (eval_version 2, epsilon exploration, robust 20-episode eval, rollback to best checkpoint). Continue improving the simulation and training so the RL candidate substantially improves on hard scenarios (hard_mix, actual_map_roster, cleanup, snatcher) without breaking the live RepoBot policy; test locally first, push to master only when `/api/status` shows a real gain over base eval, and never auto-promote the candidate into `data/decision_policy.json` of the live game repo.
