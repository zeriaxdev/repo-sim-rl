# Gate evaluation report (paired held-out seeds, pilot)

Generated: 2026-12-25T22:37:57+02:00

- Candidate: `/tmp/v8_best.json` (sha256 `18c57b9e91a2ee30…`)
- BC baseline: `/Users/zeriax/src/repo-sim-rl/data/decision_policy.json` · Rules baseline: RulesPolicy
- Map dump: `heldout:5 dumps` · level `Level - Desert` · held-out dumps 5 · loot starts 62
- Held-out seed base: **500000+** · **1000** episodes/scenario · 24000 total episodes · 138.49s

| Scenario | Cand S/D/R | BC S/D/R | Rules S/D/R | ΔReward vs BC [95% CI] | ΔReward vs Rules [95% CI] | ΔSurv vs BC [95% CI] |
|---|---|---|---|---|---|---|
| trudge | 0.61/0.49/+0.029 | 0.61/0.49/+0.029 | 0.60/0.41/-0.220 | +0.000 [+0.000, +0.000] | +0.249 [+0.149, +0.346] | +0.000 [+0.000, +0.000] |
| headman | 0.52/0.51/+0.004 | 0.53/0.53/+0.046 | 0.49/0.49/-0.088 | -0.042 [-0.074, -0.015] | +0.091 [+0.057, +0.130] | -0.010 [-0.018, -0.003] |
| huntsman | 0.48/0.42/-0.326 | 0.51/0.42/-0.288 | 0.46/0.41/-0.348 | -0.038 [-0.081, +0.003] | +0.022 [-0.014, +0.058] | -0.030 [-0.050, -0.011] |
| snatcher | 0.63/0.50/+0.067 | 0.64/0.50/+0.083 | 0.64/0.50/+0.090 | -0.016 [-0.036, +0.004] | -0.023 [-0.051, +0.005] | -0.015 [-0.028, -0.003] |
| rugrat | 0.63/0.60/+0.173 | 0.65/0.62/+0.223 | 0.59/0.58/+0.075 | -0.050 [-0.105, +0.010] | +0.098 [+0.034, +0.165] | -0.019 [-0.039, +0.002] |
| tick | 0.83/0.83/+1.224 | 0.83/0.83/+1.232 | 1.00/0.92/+1.678 | -0.008 [-0.024, +0.008] | -0.454 [-0.542, -0.366] | -0.002 [-0.006, +0.002] |
| hard_mix_v10 | 0.29/0.27/-0.980 | 0.30/0.29/-0.929 | 0.19/0.13/-1.515 | -0.051 [-0.094, -0.007] | +0.535 [+0.451, +0.625] | -0.015 [-0.029, -0.001] |
| actual_map_roster | 0.66/0.59/+0.341 | 0.76/0.64/+0.575 | 0.58/0.47/-0.096 | -0.234 [-0.292, -0.181] | +0.437 [+0.359, +0.509] | -0.095 [-0.116, -0.074] |

## Aggregate

- cand_minus_bc_reward: {'mean': -0.0548, 'scenarios_candidate_better': 0}
- cand_minus_bc_survival: {'mean': -0.0232, 'worst_scenario': -0.095}
- cand_minus_rules_reward: {'mean': 0.1193, 'scenarios_candidate_better': 6}
- cand_minus_rules_survival: {'mean': 0.0114, 'worst_scenario': -0.167}

## Gate decision

**Pass: NO**

- PASS · scenario_sets_match: 8 scenarios
- FAIL · delivered_rate_beats_bc_and_rules: candidate 0.528 vs BC 0.541 vs rules 0.487
- FAIL · reward_beats_bc_and_rules: candidate 0.066 vs BC 0.121 vs rules -0.053
- FAIL · no_scenario_survival_more_than_2pts_worse: worst survival drop vs BC/rules 16.7 pts (limit 2); min n=1000
- PASS · held_out_maps_available: requires held-out map evaluation, not only held-out seeds
- FAIL · live_log_parity_ok: parity replay thresholds must pass and C# schema must match
- FAIL · shadow_reviewed: shadow-mode disagreements reviewed by enemy type

## Notes

- Paired seeds are identical across candidate, BC and rules for every scenario.
- Gate requires 1000 paired episodes/scenario, 5+ held-out maps, live-log parity and shadow review; a pilot below that always fails closed.
- Bootstrap CIs resample per-episode paired differences (2000 resamples, fixed RNG seed).
