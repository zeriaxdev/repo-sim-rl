# Gate evaluation report (paired held-out seeds, pilot)

Generated: 2026-12-24T07:16:36+02:00

- Candidate: `data/candidates/server_v7_best_33c5f6bb.json` (sha256 `33c5f6bb048bf93b…`)
- BC baseline: `/Users/zeriax/src/repo-sim-rl/data/decision_policy.json` · Rules baseline: RulesPolicy
- Held-out seed base: **500000+** · **20** episodes/scenario · 600 total episodes · 10.37s

| Scenario | Cand S/D/R | BC S/D/R | Rules S/D/R | ΔReward vs BC [95% CI] | ΔReward vs Rules [95% CI] | ΔSurv vs BC [95% CI] |
|---|---|---|---|---|---|---|
| trudge | 0.95/0.70/+1.198 | 0.85/0.75/+1.105 | 0.90/0.70/+1.096 | +0.094 [-0.315, +0.502] | +0.102 [-0.299, +0.608] | +0.100 [+0.000, +0.250] |
| robe | 0.90/0.90/+1.516 | 0.85/0.85/+1.294 | 0.85/0.70/+0.998 | +0.222 [-0.002, +0.645] | +0.518 [+0.106, +1.032] | +0.050 [+0.000, +0.150] |
| headman | 0.95/0.75/+1.292 | 0.70/0.70/+0.740 | 0.70/0.70/+0.743 | +0.552 [+0.094, +1.046] | +0.549 [+0.093, +1.033] | +0.250 [+0.050, +0.450] |
| huntsman | 1.00/0.85/+1.573 | 0.75/0.65/+0.677 | 0.65/0.60/+0.417 | +0.896 [+0.384, +1.531] | +1.156 [+0.532, +1.903] | +0.250 [+0.050, +0.450] |
| snatcher | 1.00/0.70/+1.300 | 0.95/0.70/+1.206 | 0.85/0.70/+0.963 | +0.094 [+0.000, +0.283] | +0.337 [+0.076, +0.652] | +0.050 [+0.000, +0.150] |
| gnomes | 1.00/1.00/+1.885 | 1.00/1.00/+1.885 | 1.00/1.00/+1.885 | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] |
| cleanup | 0.75/0.75/+0.951 | 0.65/0.60/+0.395 | 0.70/0.70/+0.733 | +0.556 [-0.239, +1.410] | +0.218 [-0.405, +1.006] | +0.100 [-0.100, +0.300] |
| mixed | 0.75/0.70/+0.804 | 0.60/0.60/+0.350 | 0.60/0.60/+0.354 | +0.455 [-0.024, +1.052] | +0.450 [-0.024, +1.030] | +0.150 [+0.000, +0.300] |
| hard_mix | 0.55/0.25/-0.520 | 0.35/0.25/-0.887 | 0.25/0.20/-1.153 | +0.367 [+0.067, +0.745] | +0.633 [+0.219, +1.109] | +0.200 [+0.050, +0.400] |
| actual_map_roster | 0.75/0.55/+0.473 | 0.45/0.45/-0.270 | 0.45/0.45/-0.259 | +0.743 [+0.242, +1.335] | +0.732 [+0.246, +1.322] | +0.300 [+0.100, +0.500] |

## Aggregate

- cand_minus_bc_reward: {'mean': 0.3979, 'scenarios_candidate_better': 9}
- cand_minus_bc_survival: {'mean': 0.145, 'worst_scenario': 0.0}
- cand_minus_rules_reward: {'mean': 0.4695, 'scenarios_candidate_better': 9}
- cand_minus_rules_survival: {'mean': 0.165, 'worst_scenario': 0.0}

## Gate decision

**Pass: NO**

- PASS · scenario_sets_match: 10 scenarios
- FAIL · candidate.actual_map_roster.sample_size: n=20 < required 1000
- FAIL · candidate.cleanup.sample_size: n=20 < required 1000
- FAIL · candidate.gnomes.sample_size: n=20 < required 1000
- FAIL · candidate.hard_mix.sample_size: n=20 < required 1000
- FAIL · candidate.headman.sample_size: n=20 < required 1000
- FAIL · candidate.huntsman.sample_size: n=20 < required 1000
- FAIL · candidate.mixed.sample_size: n=20 < required 1000
- FAIL · candidate.robe.sample_size: n=20 < required 1000
- FAIL · candidate.snatcher.sample_size: n=20 < required 1000
- FAIL · candidate.trudge.sample_size: n=20 < required 1000
- FAIL · bc.actual_map_roster.sample_size: n=20 < required 1000
- FAIL · bc.cleanup.sample_size: n=20 < required 1000
- FAIL · bc.gnomes.sample_size: n=20 < required 1000
- FAIL · bc.hard_mix.sample_size: n=20 < required 1000
- FAIL · bc.headman.sample_size: n=20 < required 1000
- FAIL · bc.huntsman.sample_size: n=20 < required 1000
- FAIL · bc.mixed.sample_size: n=20 < required 1000
- FAIL · bc.robe.sample_size: n=20 < required 1000
- FAIL · bc.snatcher.sample_size: n=20 < required 1000
- FAIL · bc.trudge.sample_size: n=20 < required 1000
- FAIL · rules.actual_map_roster.sample_size: n=20 < required 1000
- FAIL · rules.cleanup.sample_size: n=20 < required 1000
- FAIL · rules.gnomes.sample_size: n=20 < required 1000
- FAIL · rules.hard_mix.sample_size: n=20 < required 1000
- FAIL · rules.headman.sample_size: n=20 < required 1000
- FAIL · rules.huntsman.sample_size: n=20 < required 1000
- FAIL · rules.mixed.sample_size: n=20 < required 1000
- FAIL · rules.robe.sample_size: n=20 < required 1000
- FAIL · rules.snatcher.sample_size: n=20 < required 1000
- FAIL · rules.trudge.sample_size: n=20 < required 1000

## Notes

- Paired seeds are identical across candidate, BC and rules for every scenario.
- Gate requires 1000 paired episodes/scenario, 5+ held-out maps, live-log parity and shadow review; a pilot below that always fails closed.
- Bootstrap CIs resample per-episode paired differences (2000 resamples, fixed RNG seed).
