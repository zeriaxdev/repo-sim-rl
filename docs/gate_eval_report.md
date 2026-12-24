# Gate evaluation report (paired held-out seeds, pilot)

Generated: 2026-12-24T11:16:17+02:00

- Candidate: `data/candidates/server_v7_best_b993e594.json` (sha256 `b993e594e6ad17f1…`)
- BC baseline: `/Users/zeriax/src/repo-sim-rl/data/decision_policy.json` · Rules baseline: RulesPolicy
- Held-out seed base: **500000+** · **100** episodes/scenario · 3000 total episodes · 44.16s

| Scenario | Cand S/D/R | BC S/D/R | Rules S/D/R | ΔReward vs BC [95% CI] | ΔReward vs Rules [95% CI] | ΔSurv vs BC [95% CI] |
|---|---|---|---|---|---|---|
| trudge | 0.88/0.76/+1.194 | 0.86/0.76/+1.155 | 0.85/0.72/+1.048 | +0.040 [-0.081, +0.165] | +0.147 [+0.004, +0.323] | +0.020 [-0.030, +0.070] |
| robe | 0.84/0.81/+1.218 | 0.75/0.75/+0.917 | 0.83/0.68/+0.920 | +0.301 [+0.125, +0.509] | +0.298 [+0.074, +0.525] | +0.090 [+0.040, +0.150] |
| headman | 0.94/0.72/+1.223 | 0.69/0.69/+0.707 | 0.68/0.68/+0.670 | +0.516 [+0.307, +0.735] | +0.552 [+0.322, +0.787] | +0.250 [+0.170, +0.340] |
| huntsman | 0.89/0.73/+1.123 | 0.65/0.62/+0.476 | 0.64/0.62/+0.455 | +0.647 [+0.383, +0.918] | +0.667 [+0.387, +0.952] | +0.240 [+0.150, +0.340] |
| snatcher | 1.00/0.67/+1.236 | 0.95/0.67/+1.141 | 0.81/0.74/+1.008 | +0.095 [-0.026, +0.220] | +0.228 [+0.048, +0.421] | +0.050 [+0.010, +0.100] |
| gnomes | 1.00/1.00/+1.902 | 1.00/1.00/+1.897 | 1.00/1.00/+1.902 | +0.006 [+0.001, +0.012] | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] |
| cleanup | 0.70/0.66/+0.610 | 0.57/0.51/+0.060 | 0.55/0.55/+0.126 | +0.550 [+0.271, +0.868] | +0.484 [+0.233, +0.762] | +0.130 [+0.050, +0.210] |
| mixed | 0.90/0.80/+1.295 | 0.75/0.75/+0.923 | 0.72/0.72/+0.816 | +0.371 [+0.158, +0.591] | +0.479 [+0.252, +0.759] | +0.150 [+0.080, +0.230] |
| hard_mix | 0.60/0.37/-0.173 | 0.52/0.36/-0.349 | 0.45/0.35/-0.500 | +0.175 [+0.021, +0.346] | +0.327 [+0.155, +0.509] | +0.080 [+0.010, +0.150] |
| actual_map_roster | 0.87/0.54/+0.695 | 0.51/0.51/-0.026 | 0.54/0.54/+0.103 | +0.722 [+0.475, +0.968] | +0.592 [+0.329, +0.871] | +0.360 [+0.260, +0.450] |

## Aggregate

- cand_minus_bc_reward: {'mean': 0.3422, 'scenarios_candidate_better': 10}
- cand_minus_bc_survival: {'mean': 0.137, 'worst_scenario': 0.0}
- cand_minus_rules_reward: {'mean': 0.3774, 'scenarios_candidate_better': 9}
- cand_minus_rules_survival: {'mean': 0.155, 'worst_scenario': 0.0}

## Gate decision

**Pass: NO**

- PASS · scenario_sets_match: 10 scenarios
- FAIL · candidate.actual_map_roster.sample_size: n=100 < required 1000
- FAIL · candidate.cleanup.sample_size: n=100 < required 1000
- FAIL · candidate.gnomes.sample_size: n=100 < required 1000
- FAIL · candidate.hard_mix.sample_size: n=100 < required 1000
- FAIL · candidate.headman.sample_size: n=100 < required 1000
- FAIL · candidate.huntsman.sample_size: n=100 < required 1000
- FAIL · candidate.mixed.sample_size: n=100 < required 1000
- FAIL · candidate.robe.sample_size: n=100 < required 1000
- FAIL · candidate.snatcher.sample_size: n=100 < required 1000
- FAIL · candidate.trudge.sample_size: n=100 < required 1000
- FAIL · bc.actual_map_roster.sample_size: n=100 < required 1000
- FAIL · bc.cleanup.sample_size: n=100 < required 1000
- FAIL · bc.gnomes.sample_size: n=100 < required 1000
- FAIL · bc.hard_mix.sample_size: n=100 < required 1000
- FAIL · bc.headman.sample_size: n=100 < required 1000
- FAIL · bc.huntsman.sample_size: n=100 < required 1000
- FAIL · bc.mixed.sample_size: n=100 < required 1000
- FAIL · bc.robe.sample_size: n=100 < required 1000
- FAIL · bc.snatcher.sample_size: n=100 < required 1000
- FAIL · bc.trudge.sample_size: n=100 < required 1000
- FAIL · rules.actual_map_roster.sample_size: n=100 < required 1000
- FAIL · rules.cleanup.sample_size: n=100 < required 1000
- FAIL · rules.gnomes.sample_size: n=100 < required 1000
- FAIL · rules.hard_mix.sample_size: n=100 < required 1000
- FAIL · rules.headman.sample_size: n=100 < required 1000
- FAIL · rules.huntsman.sample_size: n=100 < required 1000
- FAIL · rules.mixed.sample_size: n=100 < required 1000
- FAIL · rules.robe.sample_size: n=100 < required 1000
- FAIL · rules.snatcher.sample_size: n=100 < required 1000
- FAIL · rules.trudge.sample_size: n=100 < required 1000

## Notes

- Paired seeds are identical across candidate, BC and rules for every scenario.
- Gate requires 1000 paired episodes/scenario, 5+ held-out maps, live-log parity and shadow review; a pilot below that always fails closed.
- Bootstrap CIs resample per-episode paired differences (2000 resamples, fixed RNG seed).
