# Live-log parity and promotion-gate report

Generated: 2026-12-24T07:16:36+02:00

- Human episodes: `/Users/zeriax/src/repo-telemetry/data/human_enemy_episodes.json`
- Policy checked: `data/candidates/server_v7_best_33c5f6bb.json`

## 1. Parity replay — human encounters vs simulator

| Enemy | Scenario | Human n | Sim n | Speed H/S | Crouch H/S | Sprint H/S | Stop H/S | Damaged H/S | Min dist H/S | Flags |
|---|---|---:|---:|---|---|---|---|---|---|---|
| Headman | headman | 29 | 6 | 0.79 / 2.09 | 0.86 / 0.00 | 0.08 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 6.1 / 17.1 m | speed gap 0.79 vs 2.09 m/s; crouch gap 0.86 vs 0.00; min-distance gap 6.1 vs 17.1 m |
| Robe | robe | 11 | — | 2.06 / — | 0.39 / — | 0.24 / — | 0.00 / — | 0.09 / — | 6.0 / — m | INSUFFICIENT (<20 human encounters) |
| Huntsman | huntsman | 2 | — | 1.52 / — | 0.59 / — | 0.21 / — | 0.00 / — | 0.00 / — | 7.2 / — m | INSUFFICIENT (<20 human encounters) |
| Trudge | trudge | 1 | — | 0.00 / — | 1.00 / — | 0.00 / — | 0.00 / — | 1.00 / — | 1.3 / — m | INSUFFICIENT (<20 human encounters) |
| Cleanup Crew | cleanup | 1 | — | 1.85 / — | 0.00 / — | 0.00 / — | 0.00 / — | 1.00 / — | 1.1 / — m | INSUFFICIENT (<20 human encounters) |
| Gnome | gnomes | 6 | — | 1.35 / — | 0.37 / — | 0.06 / — | 0.36 / — | 0.17 / — | 2.7 / — m | INSUFFICIENT (<20 human encounters) |

## 2. Live C# schema gate

- Policy schema: `repo.decision_option_policy.v2` · feature_schema_version `2` · features `44`
- Live C# FeatureCount: `28`
- Accepted by live C#: **NO**
- Reasons: schema repo.decision_option_policy.v2 != live repo.decision_option_policy.v1; feature count 44 != live C# FeatureCount 28; feature schema version 2 needs live C# adapter
- Golden Python parity fixtures: `docs/feature_parity_fixtures.json` · 39 single-state cases across 8 enemy types + 4 multi-decision sequences; C# adapter must match features within 1e-4 and 100% mask/action.

## 3. Shadow decisions

- Unavailable: shadow log not found: /Users/zeriax/src/repo-telemetry/data/bot_shadow_decisions.jsonl. Add a live shadow logger that writes `/Users/zeriax/src/repo-telemetry/data/bot_shadow_decisions.jsonl` (NDJSON: enemy, live, candidate, state, dist, features/mask hash). See `docs/PROMOTION_GATE.md`.

## 4. Promotion gate status

**No automatic promotion.** live C# schema mismatch: schema repo.decision_option_policy.v2 != live repo.decision_option_policy.v1; feature count 44 != live C# FeatureCount 28; feature schema version 2 needs live C# adapter; shadow log not yet collected; no held-out map eval yet (only maps/desert.json).

## 5. Method notes

- Human episodes are short telemetry snippets (mean ~4 s) from human play; sim episodes run the v6 map-traversal task (13-28+ s). Duration/state occupancy are therefore not directly comparable; speed, posture fractions, damaged rate and min-distance are the calibration signals.
- Simulator parity sample uses deterministic evaluation seeds with the selected policy and no mechanics veto, matching deterministic_eval.
- Thresholds are diagnostic flags only; they do not promote anything.
