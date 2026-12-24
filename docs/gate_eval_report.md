# Gate evaluation report (paired held-out seeds, pilot)

Generated: 2026-12-24T08:15:52+02:00

- Candidate: `data/candidates/server_v7_best_5edfc5d3.json` (sha256 `5edfc5d306074891…`)
- BC baseline: `/Users/zeriax/src/repo-sim-rl/data/decision_policy.json` · Rules baseline: RulesPolicy
- Held-out seed base: **500000+** · **50** episodes/scenario · 1500 total episodes · 22.42s

| Scenario | Cand S/D/R | BC S/D/R | Rules S/D/R | ΔReward vs BC [95% CI] | ΔReward vs Rules [95% CI] | ΔSurv vs BC [95% CI] |
|---|---|---|---|---|---|---|
| trudge | 0.92/0.78/+1.312 | 0.84/0.78/+1.156 | 0.86/0.76/+1.152 | +0.157 [-0.009, +0.358] | +0.160 [+0.002, +0.393] | +0.080 [+0.020, +0.160] |
| robe | 0.88/0.86/+1.403 | 0.80/0.80/+1.111 | 0.86/0.70/+1.021 | +0.291 [+0.061, +0.606] | +0.382 [+0.023, +0.784] | +0.080 [+0.020, +0.160] |
| headman | 0.98/0.76/+1.381 | 0.70/0.70/+0.751 | 0.68/0.68/+0.674 | +0.630 [+0.284, +1.007] | +0.707 [+0.349, +1.093] | +0.280 [+0.160, +0.400] |
| huntsman | 0.86/0.76/+1.129 | 0.66/0.60/+0.441 | 0.64/0.60/+0.401 | +0.688 [+0.332, +1.077] | +0.728 [+0.348, +1.162] | +0.200 [+0.080, +0.320] |
| snatcher | 1.00/0.68/+1.256 | 0.96/0.70/+1.223 | 0.82/0.70/+0.925 | +0.033 [-0.089, +0.185] | +0.332 [+0.107, +0.556] | +0.040 [+0.000, +0.100] |
| gnomes | 1.00/1.00/+1.872 | 1.00/1.00/+1.902 | 1.00/1.00/+1.903 | -0.030 [-0.054, -0.011] | -0.031 [-0.053, -0.012] | +0.000 [+0.000, +0.000] |
| cleanup | 0.70/0.70/+0.693 | 0.60/0.56/+0.226 | 0.62/0.62/+0.411 | +0.467 [+0.068, +0.874] | +0.282 [-0.040, +0.650] | +0.100 [+0.000, +0.200] |
| mixed | 0.86/0.76/+1.130 | 0.68/0.68/+0.648 | 0.64/0.64/+0.504 | +0.482 [+0.178, +0.821] | +0.626 [+0.296, +1.011] | +0.180 [+0.080, +0.300] |
| hard_mix | 0.52/0.30/-0.480 | 0.46/0.28/-0.628 | 0.36/0.28/-0.808 | +0.148 [-0.102, +0.428] | +0.328 [+0.036, +0.623] | +0.060 [-0.040, +0.160] |
| actual_map_roster | 0.86/0.54/+0.677 | 0.48/0.48/-0.150 | 0.48/0.48/-0.134 | +0.827 [+0.444, +1.210] | +0.811 [+0.377, +1.232] | +0.380 [+0.240, +0.520] |

## Aggregate

- cand_minus_bc_reward: {'mean': 0.3695, 'scenarios_candidate_better': 9}
- cand_minus_bc_survival: {'mean': 0.14, 'worst_scenario': 0.0}
- cand_minus_rules_reward: {'mean': 0.4324, 'scenarios_candidate_better': 9}
- cand_minus_rules_survival: {'mean': 0.162, 'worst_scenario': 0.0}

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
