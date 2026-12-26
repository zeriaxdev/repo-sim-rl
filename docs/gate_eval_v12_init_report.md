# Gate evaluation report (paired held-out seeds, pilot)

Generated: 2026-12-26T20:32:54+02:00

- Candidate: `data/candidates/server_v12_init.json` (sha256 `0960f64fd73c66fc…`)
- BC baseline: `/Users/zeriax/src/repo-sim-rl/data/decision_policy.json` · Rules baseline: RulesPolicy
- Map dump: `heldout:5 dumps` · level `Level - Desert` · held-out dumps 5 · loot starts 62
- Held-out seed base: **500000+** · **1000** episodes/scenario · 63000 total episodes · 340.93s

| Scenario | Cand S/D/R | BC S/D/R | Rules S/D/R | ΔReward vs BC [95% CI] | ΔReward vs Rules [95% CI] | ΔSurv vs BC [95% CI] |
|---|---|---|---|---|---|---|
| trudge | 0.61/0.49/+0.013 | 0.61/0.49/+0.013 | 0.59/0.41/-0.220 | +0.000 [+0.000, +0.000] | +0.232 [+0.139, +0.327] | +0.000 [+0.000, +0.000] |
| robe | 0.50/0.50/-0.081 | 0.50/0.50/-0.081 | 0.42/0.37/-0.556 | +0.000 [+0.000, +0.000] | +0.474 [+0.363, +0.585] | +0.000 [+0.000, +0.000] |
| headman | 0.51/0.51/-0.027 | 0.50/0.50/-0.039 | 0.47/0.47/-0.194 | +0.012 [-0.004, +0.032] | +0.167 [+0.122, +0.218] | +0.004 [+0.000, +0.009] |
| huntsman | 0.40/0.39/-0.459 | 0.39/0.38/-0.498 | 0.39/0.39/-0.481 | +0.039 [+0.010, +0.069] | +0.022 [-0.003, +0.051] | +0.008 [+0.000, +0.016] |
| snatcher | 0.68/0.52/+0.198 | 0.67/0.52/+0.185 | 0.65/0.52/+0.174 | +0.013 [+0.003, +0.023] | +0.023 [-0.002, +0.048] | +0.011 [+0.001, +0.021] |
| gnomes | 1.00/1.00/+1.821 | 0.97/0.97/+1.668 | 1.00/1.00/+1.824 | +0.153 [+0.117, +0.191] | -0.004 [-0.011, +0.000] | +0.030 [+0.019, +0.042] |
| cleanup | 0.50/0.49/-0.124 | 0.49/0.48/-0.165 | 0.45/0.41/-0.400 | +0.041 [-0.003, +0.086] | +0.277 [+0.179, +0.372] | +0.016 [+0.003, +0.030] |
| mixed | 0.53/0.53/+0.015 | 0.53/0.53/+0.004 | 0.51/0.51/-0.029 | +0.012 [-0.011, +0.034] | +0.045 [+0.011, +0.085] | +0.000 [-0.007, +0.007] |
| hard_mix | 0.21/0.18/-1.316 | 0.21/0.17/-1.326 | 0.19/0.16/-1.377 | +0.010 [-0.013, +0.034] | +0.061 [+0.009, +0.114] | +0.002 [-0.007, +0.011] |
| animal | 1.00/1.00/+1.680 | 1.00/1.00/+1.657 | 0.86/0.64/+0.538 | +0.023 [+0.020, +0.027] | +1.142 [+1.052, +1.231] | +0.000 [+0.000, +0.000] |
| reaper | 1.00/0.82/+1.425 | 1.00/0.82/+1.423 | 1.00/0.51/+0.619 | +0.003 [+0.000, +0.007] | +0.806 [+0.718, +0.898] | +0.000 [+0.000, +0.000] |
| rugrat | 0.80/0.73/+0.527 | 0.65/0.63/+0.214 | 0.58/0.57/+0.022 | +0.313 [+0.218, +0.406] | +0.505 [+0.413, +0.601] | +0.147 [+0.116, +0.178] |
| spewer | 1.00/1.00/+1.893 | 1.00/1.00/+1.893 | 1.00/0.97/+1.796 | +0.001 [+0.000, +0.001] | +0.098 [+0.075, +0.124] | +0.000 [+0.000, +0.000] |
| apex | 0.55/0.55/+0.133 | 0.51/0.51/+0.002 | 0.45/0.45/-0.298 | +0.131 [+0.083, +0.178] | +0.432 [+0.363, +0.503] | +0.036 [+0.021, +0.051] |
| tick | 0.99/0.99/+1.781 | 0.83/0.83/+1.220 | 1.00/0.94/+1.754 | +0.561 [+0.476, +0.643] | +0.027 [-0.016, +0.069] | +0.158 [+0.135, +0.181] |
| shadow_child | 1.00/1.00/+1.688 | 1.00/1.00/+1.689 | 1.00/0.95/+1.558 | -0.001 [-0.002, -0.000] | +0.130 [+0.097, +0.164] | +0.000 [+0.000, +0.000] |
| peeper | 0.97/0.95/+1.734 | 0.95/0.91/+1.607 | 0.95/0.82/+1.358 | +0.128 [+0.091, +0.171] | +0.376 [+0.317, +0.437] | +0.017 [+0.010, +0.026] |
| elsa | 0.53/0.53/+0.040 | 0.50/0.50/-0.033 | 0.46/0.46/-0.260 | +0.074 [+0.043, +0.105] | +0.300 [+0.238, +0.361] | +0.024 [+0.015, +0.034] |
| oogly | 0.61/0.61/+0.213 | 0.63/0.63/+0.307 | 0.10/0.09/-1.784 | -0.094 [-0.167, -0.020] | +1.996 [+1.886, +2.113] | -0.020 [-0.040, +0.001] |
| hard_mix_v10 | 0.39/0.32/-0.772 | 0.32/0.30/-0.863 | 0.25/0.16/-1.349 | +0.090 [+0.030, +0.146] | +0.576 [+0.491, +0.668] | +0.070 [+0.049, +0.093] |
| actual_map_roster | 1.00/1.00/+1.876 | 1.00/1.00/+1.877 | 1.00/1.00/+1.864 | -0.001 [-0.001, -0.000] | +0.013 [+0.005, +0.023] | +0.000 [+0.000, +0.000] |

## Aggregate

- cand_minus_bc_reward: {'mean': 0.0717, 'scenarios_candidate_better': 16}
- cand_minus_bc_survival: {'mean': 0.024, 'worst_scenario': -0.02}
- cand_minus_rules_reward: {'mean': 0.3666, 'scenarios_candidate_better': 20}
- cand_minus_rules_survival: {'mean': 0.068, 'worst_scenario': -0.011}

## Gate decision

**Pass: NO**

- PASS · scenario_sets_match: 21 scenarios
- PASS · delivered_rate_beats_bc_and_rules: candidate 0.671 vs BC 0.652 vs rules 0.562
- PASS · reward_beats_bc_and_rules: candidate 0.584 vs BC 0.512 vs rules 0.217
- PASS · no_scenario_survival_more_than_2pts_worse: worst survival drop vs BC/rules 2.0 pts (limit 2); min n=1000
- PASS · held_out_maps_available: requires held-out map evaluation, not only held-out seeds
- FAIL · live_log_parity_ok: parity replay thresholds must pass and C# schema must match
- FAIL · shadow_reviewed: shadow-mode disagreements reviewed by enemy type

## Notes

- Paired seeds are identical across candidate, BC and rules for every scenario.
- Gate requires 1000 paired episodes/scenario, 5+ held-out maps, live-log parity and shadow review; a pilot below that always fails closed.
- Bootstrap CIs resample per-episode paired differences (2000 resamples, fixed RNG seed).
