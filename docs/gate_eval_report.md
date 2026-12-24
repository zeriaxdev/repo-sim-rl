# Gate evaluation report (paired held-out seeds, pilot)

Generated: 2026-12-24T09:15:44+02:00

- Candidate: `data/candidates/server_v7_best_b993e594.json` (sha256 `b993e594e6ad17f1…`)
- BC baseline: `/Users/zeriax/src/repo-sim-rl/data/decision_policy.json` · Rules baseline: RulesPolicy
- Held-out seed base: **500000+** · **50** episodes/scenario · 1500 total episodes · 22.05s

| Scenario | Cand S/D/R | BC S/D/R | Rules S/D/R | ΔReward vs BC [95% CI] | ΔReward vs Rules [95% CI] | ΔSurv vs BC [95% CI] |
|---|---|---|---|---|---|---|
| trudge | 0.92/0.80/+1.354 | 0.84/0.78/+1.156 | 0.86/0.76/+1.152 | +0.198 [-0.003, +0.404] | +0.202 [+0.002, +0.483] | +0.080 [+0.020, +0.160] |
| robe | 0.90/0.88/+1.482 | 0.80/0.80/+1.111 | 0.86/0.70/+1.021 | +0.371 [+0.100, +0.718] | +0.461 [+0.103, +0.832] | +0.100 [+0.020, +0.180] |
| headman | 0.94/0.76/+1.309 | 0.70/0.70/+0.751 | 0.68/0.68/+0.674 | +0.558 [+0.215, +0.922] | +0.634 [+0.279, +1.018] | +0.240 [+0.120, +0.360] |
| huntsman | 0.88/0.74/+1.123 | 0.66/0.60/+0.441 | 0.64/0.60/+0.401 | +0.683 [+0.303, +1.109] | +0.723 [+0.332, +1.161] | +0.220 [+0.080, +0.360] |
| snatcher | 1.00/0.68/+1.256 | 0.96/0.70/+1.223 | 0.82/0.70/+0.925 | +0.033 [-0.089, +0.185] | +0.332 [+0.107, +0.556] | +0.040 [+0.000, +0.100] |
| gnomes | 1.00/1.00/+1.903 | 1.00/1.00/+1.902 | 1.00/1.00/+1.903 | +0.001 [+0.000, +0.003] | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] |
| cleanup | 0.74/0.72/+0.800 | 0.60/0.56/+0.226 | 0.62/0.62/+0.411 | +0.575 [+0.141, +1.004] | +0.390 [+0.030, +0.800] | +0.140 [+0.040, +0.260] |
| mixed | 0.86/0.76/+1.143 | 0.68/0.68/+0.648 | 0.64/0.64/+0.504 | +0.496 [+0.197, +0.832] | +0.639 [+0.309, +1.027] | +0.180 [+0.080, +0.300] |
| hard_mix | 0.56/0.32/-0.362 | 0.46/0.28/-0.628 | 0.36/0.28/-0.808 | +0.266 [+0.059, +0.526] | +0.446 [+0.209, +0.710] | +0.100 [+0.000, +0.200] |
| actual_map_roster | 0.84/0.54/+0.643 | 0.48/0.48/-0.150 | 0.48/0.48/-0.134 | +0.793 [+0.409, +1.173] | +0.777 [+0.341, +1.203] | +0.360 [+0.220, +0.500] |

## Aggregate

- cand_minus_bc_reward: {'mean': 0.3974, 'scenarios_candidate_better': 10}
- cand_minus_bc_survival: {'mean': 0.146, 'worst_scenario': 0.0}
- cand_minus_rules_reward: {'mean': 0.4603, 'scenarios_candidate_better': 9}
- cand_minus_rules_survival: {'mean': 0.168, 'worst_scenario': 0.0}

## Gate decision

**Pass: NO**

- PASS · scenario_sets_match: 10 scenarios
- FAIL · candidate.actual_map_roster.sample_size: n=50 < required 1000
- FAIL · candidate.cleanup.sample_size: n=50 < required 1000
- FAIL · candidate.gnomes.sample_size: n=50 < required 1000
- FAIL · candidate.hard_mix.sample_size: n=50 < required 1000
- FAIL · candidate.headman.sample_size: n=50 < required 1000
- FAIL · candidate.huntsman.sample_size: n=50 < required 1000
- FAIL · candidate.mixed.sample_size: n=50 < required 1000
- FAIL · candidate.robe.sample_size: n=50 < required 1000
- FAIL · candidate.snatcher.sample_size: n=50 < required 1000
- FAIL · candidate.trudge.sample_size: n=50 < required 1000
- FAIL · bc.actual_map_roster.sample_size: n=50 < required 1000
- FAIL · bc.cleanup.sample_size: n=50 < required 1000
- FAIL · bc.gnomes.sample_size: n=50 < required 1000
- FAIL · bc.hard_mix.sample_size: n=50 < required 1000
- FAIL · bc.headman.sample_size: n=50 < required 1000
- FAIL · bc.huntsman.sample_size: n=50 < required 1000
- FAIL · bc.mixed.sample_size: n=50 < required 1000
- FAIL · bc.robe.sample_size: n=50 < required 1000
- FAIL · bc.snatcher.sample_size: n=50 < required 1000
- FAIL · bc.trudge.sample_size: n=50 < required 1000
- FAIL · rules.actual_map_roster.sample_size: n=50 < required 1000
- FAIL · rules.cleanup.sample_size: n=50 < required 1000
- FAIL · rules.gnomes.sample_size: n=50 < required 1000
- FAIL · rules.hard_mix.sample_size: n=50 < required 1000
- FAIL · rules.headman.sample_size: n=50 < required 1000
- FAIL · rules.huntsman.sample_size: n=50 < required 1000
- FAIL · rules.mixed.sample_size: n=50 < required 1000
- FAIL · rules.robe.sample_size: n=50 < required 1000
- FAIL · rules.snatcher.sample_size: n=50 < required 1000
- FAIL · rules.trudge.sample_size: n=50 < required 1000

## Notes

- Paired seeds are identical across candidate, BC and rules for every scenario.
- Gate requires 1000 paired episodes/scenario, 5+ held-out maps, live-log parity and shadow review; a pilot below that always fails closed.
- Bootstrap CIs resample per-episode paired differences (2000 resamples, fixed RNG seed).
