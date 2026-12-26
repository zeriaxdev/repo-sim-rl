# Gate evaluation report (paired held-out seeds, pilot)

Generated: 2026-12-26T12:40:54+02:00

- Candidate: `data/candidates/server_v10_best_4e80960a.json` (sha256 `4e80960a8d48b308…`)
- BC baseline: `/Users/zeriax/src/repo-sim-rl/data/decision_policy.json` · Rules baseline: RulesPolicy
- Map dump: `heldout:5 dumps` · level `Level - Desert` · held-out dumps 5 · loot starts 62
- Held-out seed base: **500000+** · **1000** episodes/scenario · 24000 total episodes · 149.56s

| Scenario | Cand S/D/R | BC S/D/R | Rules S/D/R | ΔReward vs BC [95% CI] | ΔReward vs Rules [95% CI] | ΔSurv vs BC [95% CI] |
|---|---|---|---|---|---|---|
| trudge | 0.61/0.49/+0.029 | 0.61/0.49/+0.029 | 0.60/0.41/-0.220 | +0.000 [+0.000, +0.000] | +0.249 [+0.149, +0.346] | +0.000 [+0.000, +0.000] |
| headman | 0.54/0.54/+0.107 | 0.53/0.53/+0.046 | 0.49/0.49/-0.088 | +0.060 [+0.031, +0.093] | +0.194 [+0.143, +0.252] | +0.017 [+0.009, +0.026] |
| huntsman | 0.45/0.43/-0.325 | 0.51/0.42/-0.288 | 0.46/0.41/-0.348 | -0.037 [-0.095, +0.019] | +0.023 [-0.031, +0.080] | -0.057 [-0.079, -0.036] |
| snatcher | 0.60/0.49/+0.028 | 0.64/0.50/+0.083 | 0.64/0.50/+0.090 | -0.055 [-0.080, -0.033] | -0.062 [-0.094, -0.031] | -0.046 [-0.063, -0.029] |
| rugrat | 0.86/0.77/+0.731 | 0.65/0.62/+0.223 | 0.59/0.58/+0.075 | +0.509 [+0.427, +0.600] | +0.656 [+0.566, +0.745] | +0.215 [+0.186, +0.246] |
| tick | 1.00/1.00/+1.819 | 0.83/0.83/+1.232 | 1.00/0.92/+1.678 | +0.587 [+0.505, +0.672] | +0.141 [+0.099, +0.184] | +0.165 [+0.143, +0.188] |
| hard_mix_v10 | 0.32/0.27/-0.960 | 0.30/0.29/-0.929 | 0.19/0.13/-1.515 | -0.031 [-0.087, +0.023] | +0.555 [+0.471, +0.646] | +0.021 [+0.000, +0.041] |
| actual_map_roster | 0.84/0.67/+0.747 | 0.76/0.64/+0.575 | 0.58/0.47/-0.096 | +0.172 [+0.119, +0.226] | +0.843 [+0.749, +0.934] | +0.086 [+0.060, +0.111] |

## Aggregate

- cand_minus_bc_reward: {'mean': 0.1507, 'scenarios_candidate_better': 4}
- cand_minus_bc_survival: {'mean': 0.0501, 'worst_scenario': -0.057}
- cand_minus_rules_reward: {'mean': 0.3248, 'scenarios_candidate_better': 7}
- cand_minus_rules_survival: {'mean': 0.0848, 'worst_scenario': -0.041}

## Gate decision

**Pass: NO**

- PASS · scenario_sets_match: 8 scenarios
- PASS · delivered_rate_beats_bc_and_rules: candidate 0.583 vs BC 0.541 vs rules 0.487
- PASS · reward_beats_bc_and_rules: candidate 0.272 vs BC 0.121 vs rules -0.053
- FAIL · no_scenario_survival_more_than_2pts_worse: worst survival drop vs BC/rules 5.7 pts (limit 2); min n=1000
- PASS · held_out_maps_available: requires held-out map evaluation, not only held-out seeds
- FAIL · live_log_parity_ok: parity replay thresholds must pass and C# schema must match
- FAIL · shadow_reviewed: shadow-mode disagreements reviewed by enemy type

## Notes

- Paired seeds are identical across candidate, BC and rules for every scenario.
- Gate requires 1000 paired episodes/scenario, 5+ held-out maps, live-log parity and shadow review; a pilot below that always fails closed.
- Bootstrap CIs resample per-episode paired differences (2000 resamples, fixed RNG seed).
