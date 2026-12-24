# Gate evaluation report (paired held-out seeds, pilot)

Generated: 2026-12-24T12:16:33+02:00

- Candidate: `data/candidates/server_v7_best_b993e594.json` (sha256 `b993e594e6ad17f1…`)
- BC baseline: `/Users/zeriax/src/repo-sim-rl/data/decision_policy.json` · Rules baseline: RulesPolicy
- Map dump: `eval_maps/desert_dump_20261223T160229Z.json` · level `Level - Desert` · loot starts 26
- Held-out seed base: **500000+** · **50** episodes/scenario · 1500 total episodes · 46.83s

| Scenario | Cand S/D/R | BC S/D/R | Rules S/D/R | ΔReward vs BC [95% CI] | ΔReward vs Rules [95% CI] | ΔSurv vs BC [95% CI] |
|---|---|---|---|---|---|---|
| trudge | 0.84/0.74/+1.071 | 0.84/0.74/+1.065 | 0.82/0.70/+0.939 | +0.007 [-0.229, +0.206] | +0.132 [+0.007, +0.335] | +0.000 [-0.080, +0.080] |
| robe | 0.78/0.74/+0.955 | 0.76/0.76/+0.970 | 0.74/0.66/+0.721 | -0.015 [-0.379, +0.335] | +0.234 [+0.029, +0.515] | +0.020 [-0.080, +0.120] |
| headman | 0.74/0.60/+0.583 | 0.78/0.72/+0.933 | 0.74/0.68/+0.778 | -0.350 [-0.819, +0.090] | -0.195 [-0.616, +0.204] | -0.040 [-0.160, +0.080] |
| huntsman | 0.84/0.76/+1.113 | 0.82/0.78/+1.101 | 0.80/0.72/+0.962 | +0.013 [-0.294, +0.351] | +0.151 [-0.179, +0.503] | +0.020 [-0.040, +0.100] |
| snatcher | 0.90/0.56/+0.812 | 0.86/0.54/+0.692 | 0.82/0.72/+0.994 | +0.121 [-0.005, +0.277] | -0.181 [-0.458, +0.091] | +0.040 [+0.000, +0.100] |
| gnomes | 1.00/1.00/+1.920 | 1.00/1.00/+1.920 | 1.00/1.00/+1.920 | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] |
| cleanup | 0.74/0.66/+0.717 | 0.72/0.62/+0.591 | 0.70/0.62/+0.561 | +0.127 [-0.265, +0.561] | +0.156 [-0.160, +0.475] | +0.020 [-0.080, +0.120] |
| mixed | 0.88/0.68/+1.022 | 0.78/0.76/+1.004 | 0.78/0.76/+1.010 | +0.019 [-0.302, +0.348] | +0.013 [-0.306, +0.331] | +0.100 [+0.000, +0.200] |
| hard_mix | 0.58/0.28/-0.400 | 0.44/0.32/-0.570 | 0.46/0.42/-0.313 | +0.171 [-0.273, +0.590] | -0.087 [-0.606, +0.390] | +0.140 [-0.020, +0.300] |
| actual_map_roster | 0.78/0.30/+0.019 | 0.68/0.54/+0.353 | 0.60/0.48/+0.085 | -0.334 [-0.796, +0.090] | -0.066 [-0.496, +0.357] | +0.100 [-0.040, +0.240] |

## Aggregate

- cand_minus_bc_reward: {'mean': -0.0243, 'scenarios_candidate_better': 6}
- cand_minus_bc_survival: {'mean': 0.04, 'worst_scenario': -0.04}
- cand_minus_rules_reward: {'mean': 0.0158, 'scenarios_candidate_better': 5}
- cand_minus_rules_survival: {'mean': 0.062, 'worst_scenario': 0.0}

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
