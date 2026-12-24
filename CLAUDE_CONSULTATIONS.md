# Claude Opus 5.6 consultations — repo-sim-rl

This file records consultations with Claude Opus 5.6 (via local `claude` CLI) about
the 2D real-map RL lab. Prompts and responses are kept for traceability; edits from
each consultation are tracked in `HANDOFF.md` and git history.

---

## Consultation #1 — 2026-12-24 03:00 EET (before v4 fixes)

### Our message to Claude
> You are advising on ~/src/repo-sim-rl (read HANDOFF.md and tools/sim_repo.py, tools/repo_enemies_extra.py, tools/train_rl_sim.py if useful). It is a 2D real-map RL lab for RepoBot. Current state: evaluation_version 3 with ported SMs (Trudge/Robe/Headman/Huntsman/Snatcher/Cleanup Crew/Clown/Gnome/ExtractionPoint + EnemyVision); fresh DollarDeploy run server_v3 improved base eval +0.672 -> best +1.317 by batch25. Latest eval: trudge surv1/deliv0, robe .8/.45, headman 1/1, huntsman 1/1, snatcher 1/1, gnomes 1/1, cleanup 1/1, mixed 1/1, hard_mix .75/0, actual_map_roster 1/1. Give me the 5 highest-impact concrete improvements (algorithm, reward, scenario/observation features, realism vs decompiled game, eval rigor) to make the 2D sim substantially more like the real R.E.P.O. and produce a policy worth shadow/canary testing in live RepoBot. Be concise, actionable, point to exact files/functions where possible. Do not edit any files.

### Claude Opus 5.6 response
> **Start with #1 and don't promote anything from `server_v3`.** The 1/1 scores aren't evidence of a good policy yet, because the 20 eval "seeds" are nearly the same episode. I read the simulator and trainer code but ran nothing and didn't check the decompiled C#.
>
> **1. Make episodes and eval vary** (`sim_repo.py`: `get_map`, `run_episode`, `new_enemy`)
> - **Problem:** `get_map(seed)` ignores the seed when a real map exists. Player spawn, extraction and enemy spawns (`spawn_pts[i % len]`) are then fixed. Each enemy's RNG is seeded from its position, so it repeats too. Only roam goals vary.
> - **Problem:** `best_policy.json` is selected on the same seeds it is reported on.
> - **Fix:** Load every MapDump, and randomize start, extraction, spawns, HP, stamina, loot value and enemy phase. Seed enemies from the episode RNG. Split into train, validation and test, with whole maps held out for test. Use 200+ test episodes per scenario and report confidence intervals.
> - **Crash to fix too:** line 595 uses an undefined `ez` (should be `ex_z`). The random-placement fallback will raise `NameError`.
>
> **2. Let the bot recover dropped loot** (`run_episode`, `veto`)
> - **Problem:** this explains Trudge 1/0 and probably hard_mix .75/0. `veto` forces FLEE for Trudge within 15 m, even when it isn't alerted. FLEE drops the loot, sets its value to 0, and nothing can pick it up again. More training can't fix that.
> - **Fix:** Keep dropped loot as a world object with position and value, and add re-grab to the CONTINUE objective. Apply this to `_drop_item` (Snatcher) too. Allow CONTINUE around an unalerted or distant Trudge, and allow fleeing while carrying. Next, use `real_valuables` for multi-item hauls with mass-based speed and break damage.
>
> **3. Fix learning credit** (`train_rl_sim.py`: `choose`, `accumulate_grads`, `main`)
> - **Problem:** every decision in an episode gets the same advantage. The gradient also treats the epsilon-mixed probabilities as the softmax, so it is biased.
> - **Fix:** Use masked PPO with a value network and GAE. Store the true behavior log-probability, and replace epsilon with entropy. Add per-step rewards for HP loss, loot value lost or recovered, and path progress to the objective. Use potential-based shaping for progress so it can't be farmed. Scale the delivery reward by value delivered.
>
> **4. Match what the live bot can perceive** (`features`, `run_episode` ctx, `VisionModel`)
> - **Problem:** the policy sees only the nearest enemy, so a gnome can mask a Huntsman aiming from farther away. `on_screen` is always `True`, and vision has no facing or view cone.
> - **Fix:** Pick the primary threat by danger, not distance. Add a second-threat slot, time since last seen, attack phase, loot distance and extraction state. Add enemy heading, a view cone, real `on_screen`, and noise events for sprinting, impacts and drops. Check Huntsman first, since I recall it hunting by sound in the real game. Randomize reaction delay, missed detections, speeds and damage timing.
> - **Compatibility:** features 7 and 27 already changed meaning from the original policy. Version the schema and have the live C# reject mismatches.
>
> **5. Calibrate against live logs, then gate promotion** (new replay check, plus `deterministic_eval`)
> - **Parity:** replay logged live encounters through the state machines. Compare notice time, attack timing, hit rate, chase duration and player speed. Run identical states through the Python and C# features and masks, and require matching actions.
> - **Shadow:** log the candidate's choice beside the live action without executing it. Review disagreements by enemy type.
> - **Canary:** begin with one enemy type, a kill switch and automatic fallback to the current policy.
> - **Suggested gate:** on held-out maps, beat both `RulesPolicy` and the BC policy on delivered value, with no scenario's survival more than 2 points worse.
>
> **Order of work**
> 1. Do #1 and #2, bump `EVAL_VERSION` to 4, and re-score the BC, rules and `server_v3` best policies. **Expect the scores to drop.**
> 2. Do #4 before #3, so you train once on the final observation schema.
> 3. Retrain, then run #5.
>
> I'd need roughly a minute to write the #1 and #2 patch, plus test and eval time I haven't measured.
>
> **Next:** reply "do 1 and 2" and I'll patch them, with one check that different seeds produce different episodes and one that dropped loot can be delivered.

### What we implemented from Consultation #1 (v4)
- **#1 (partial/lean):** fixed `ez` NameError; per-episode enemy RNG seeded from episode RNG rather than spawn position; real-map enemy spawn selection now shuffles/draws from real navmesh candidate points instead of fixed `spawn_pts[i % n]`; separate held-out test eval seeds (`500000+`, reported only, never used for best selection); validation eval remains `9100+`. We did NOT randomize player start/extraction/valuables because those are fixed by the real map dump; no invented geometry.
- **#2:** dropped loot is now kept as a world object `{x,z,value}`; FLEE and Snatcher grab drop it; CONTINUE/GRAB_THROW walks back and re-grabs it when safe; `veto()` only forces FLEE for look-under enemies when alerted or within swing range (`max(4.0, rng+2.0)`), allowing delivery past unaware Trudge/Robe. Extraction clears dropped loot.
- Bumped **`EVAL_VERSION = 4`**, fresh **`server_v4`** on DollarDeploy.
- **Still pending from the consultation:** #4 perception/observation schema upgrade (danger-prioritized primary threat, second-threat features, view cone/on_screen/noise, feature-schema versioning), #3 PPO/value-net/GAE + dense potential-based shaping, #5 live-log parity replay + shadow/canary promotion gate; 200+ test episodes/CI.
