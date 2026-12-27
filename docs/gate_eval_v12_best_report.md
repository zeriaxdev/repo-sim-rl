# Gate evaluation report (paired held-out seeds, pilot)

Generated: 2026-12-27T16:45:49+02:00

- Candidate: `data/candidates/server_v12_best_e24ec35f.json` (sha256 `e24ec35f0da7fe22…`)
- BC baseline: `/Users/zeriax/src/repo-sim-rl/data/decision_policy.json` · Rules baseline: RulesPolicy
- Map dump: `heldout:5 dumps` · level `Level - Desert` · held-out dumps 5 · loot starts 62
- Held-out seed base: **500000+** · **1000** episodes/scenario · 63000 total episodes · 286.59s

| Scenario | Cand S/D/R | BC S/D/R | Rules S/D/R | ΔReward vs BC [95% CI] | ΔReward vs Rules [95% CI] | ΔSurv vs BC [95% CI] |
|---|---|---|---|---|---|---|
| trudge | 0.61/0.49/+0.013 | 0.61/0.49/+0.013 | 0.59/0.41/-0.220 | +0.000 [+0.000, +0.000] | +0.232 [+0.139, +0.327] | +0.000 [+0.000, +0.000] |
| robe | 0.50/0.50/-0.081 | 0.50/0.50/-0.081 | 0.42/0.37/-0.556 | +0.000 [+0.000, +0.000] | +0.474 [+0.363, +0.585] | +0.000 [+0.000, +0.000] |
| headman | 0.52/0.52/+0.008 | 0.50/0.50/-0.039 | 0.47/0.47/-0.194 | +0.047 [+0.020, +0.078] | +0.201 [+0.151, +0.260] | +0.014 [+0.007, +0.022] |
| huntsman | 0.39/0.38/-0.495 | 0.39/0.38/-0.498 | 0.39/0.39/-0.481 | +0.003 [-0.039, +0.046] | -0.014 [-0.053, +0.028] | -0.003 [-0.014, +0.008] |
| snatcher | 0.68/0.52/+0.198 | 0.67/0.52/+0.185 | 0.65/0.52/+0.174 | +0.013 [+0.003, +0.023] | +0.023 [-0.002, +0.048] | +0.011 [+0.001, +0.021] |
| gnomes | 0.99/0.96/+1.706 | 0.97/0.97/+1.668 | 1.00/1.00/+1.824 | +0.038 [-0.013, +0.088] | -0.118 [-0.155, -0.083] | +0.022 [+0.010, +0.034] |
| cleanup | 0.51/0.49/-0.122 | 0.49/0.48/-0.165 | 0.45/0.41/-0.400 | +0.042 [-0.001, +0.089] | +0.278 [+0.179, +0.370] | +0.018 [+0.004, +0.032] |
| mixed | 0.54/0.53/+0.023 | 0.53/0.53/+0.004 | 0.51/0.51/-0.029 | +0.020 [-0.011, +0.052] | +0.053 [+0.010, +0.098] | +0.008 [-0.001, +0.018] |
| hard_mix | 0.21/0.17/-1.328 | 0.21/0.17/-1.326 | 0.19/0.16/-1.377 | -0.002 [-0.035, +0.030] | +0.050 [-0.010, +0.106] | +0.000 [-0.011, +0.012] |
| animal | 1.00/1.00/+1.687 | 1.00/1.00/+1.657 | 0.86/0.64/+0.538 | +0.029 [+0.026, +0.033] | +1.149 [+1.058, +1.238] | +0.000 [+0.000, +0.000] |
| reaper | 1.00/0.82/+1.423 | 1.00/0.82/+1.423 | 1.00/0.51/+0.619 | -0.000 [-0.007, +0.007] | +0.804 [+0.716, +0.896] | +0.000 [+0.000, +0.000] |
| rugrat | 0.93/0.78/+0.803 | 0.65/0.63/+0.214 | 0.58/0.57/+0.022 | +0.588 [+0.493, +0.683] | +0.780 [+0.686, +0.874] | +0.279 [+0.246, +0.311] |
| spewer | 1.00/1.00/+1.894 | 1.00/1.00/+1.893 | 1.00/0.97/+1.796 | +0.001 [+0.001, +0.001] | +0.098 [+0.075, +0.125] | +0.000 [+0.000, +0.000] |
| apex | 0.56/0.56/+0.199 | 0.51/0.51/+0.002 | 0.45/0.45/-0.298 | +0.196 [+0.147, +0.249] | +0.497 [+0.424, +0.575] | +0.054 [+0.038, +0.070] |
| tick | 1.00/1.00/+1.816 | 0.83/0.83/+1.220 | 1.00/0.94/+1.754 | +0.596 [+0.511, +0.678] | +0.062 [+0.026, +0.101] | +0.168 [+0.144, +0.192] |
| shadow_child | 1.00/1.00/+1.721 | 1.00/1.00/+1.689 | 1.00/0.95/+1.558 | +0.031 [+0.026, +0.037] | +0.162 [+0.130, +0.196] | +0.000 [+0.000, +0.000] |
| peeper | 0.99/0.92/+1.675 | 0.95/0.91/+1.607 | 0.95/0.82/+1.358 | +0.068 [-0.009, +0.148] | +0.317 [+0.231, +0.408] | +0.043 [+0.029, +0.058] |
| elsa | 0.56/0.56/+0.136 | 0.50/0.50/-0.033 | 0.46/0.46/-0.260 | +0.169 [+0.124, +0.217] | +0.396 [+0.323, +0.469] | +0.053 [+0.040, +0.067] |
| oogly | 0.62/0.62/+0.255 | 0.63/0.63/+0.307 | 0.10/0.09/-1.784 | -0.052 [-0.128, +0.027] | +2.039 [+1.926, +2.160] | -0.011 [-0.033, +0.012] |
| hard_mix_v10 | 0.38/0.29/-0.873 | 0.32/0.30/-0.863 | 0.25/0.16/-1.349 | -0.010 [-0.080, +0.060] | +0.475 [+0.394, +0.569] | +0.058 [+0.034, +0.083] |
| actual_map_roster | 1.00/1.00/+1.891 | 1.00/1.00/+1.877 | 1.00/1.00/+1.864 | +0.015 [+0.011, +0.018] | +0.028 [+0.019, +0.038] | +0.000 [+0.000, +0.000] |

## Aggregate

- cand_minus_bc_reward: {'mean': 0.0854, 'scenarios_candidate_better': 15}
- cand_minus_bc_survival: {'mean': 0.034, 'worst_scenario': -0.011}
- cand_minus_rules_reward: {'mean': 0.3804, 'scenarios_candidate_better': 19}
- cand_minus_rules_survival: {'mean': 0.078, 'worst_scenario': -0.009}

## Gate decision

**Pass: NO**

- PASS · scenario_sets_match: 21 scenarios
- PASS · delivered_rate_beats_bc_and_rules: candidate 0.672 vs BC 0.652 vs rules 0.562
- PASS · reward_beats_bc_and_rules: candidate 0.597 vs BC 0.512 vs rules 0.217
- PASS · no_scenario_survival_more_than_2pts_worse: worst survival drop vs BC/rules 1.1 pts (limit 2); min n=1000
- PASS · held_out_maps_available: requires held-out map evaluation, not only held-out seeds
- FAIL · live_log_parity_ok: parity replay thresholds must pass and C# schema must match
- FAIL · shadow_reviewed: shadow-mode disagreements reviewed by enemy type

## Notes

- Paired seeds are identical across candidate, BC and rules for every scenario.
- Gate requires 1000 paired episodes/scenario, 5+ held-out maps, live-log parity and shadow review; a pilot below that always fails closed.
- Bootstrap CIs resample per-episode paired differences (2000 resamples, fixed RNG seed).
