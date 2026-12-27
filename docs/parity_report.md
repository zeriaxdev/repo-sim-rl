# Live-log parity and promotion-gate report

Generated: 2026-12-27T22:16:55+02:00

- Human episodes: `/Users/zeriax/src/repo-telemetry/data/human_enemy_episodes.json`
- Policy checked: `data/candidates/server_v12_best_e24ec35f.json`

## 1. Parity replay — human encounters vs simulator

| Enemy | Scenario | Human n | Sim n | Speed H/S | Crouch H/S | Sprint H/S | Stop H/S | Damaged H/S | Min dist H/S | Flags |
|---|---|---:|---:|---|---|---|---|---|---|---|
| Headman | headman | 29 | 6 | 0.79 / 3.20 | 0.86 / 0.01 | 0.08 / 0.46 | 0.00 / 0.04 | 0.00 / 1.00 | 6.1 / 0.1 m | speed gap 0.79 vs 3.20 m/s; crouch gap 0.86 vs 0.01; sprint gap 0.08 vs 0.46; damage-rate gap 0.00 vs 1.00; min-distance gap 6.1 vs 0.1 m |
| Robe | robe | 11 | — | 2.06 / — | 0.39 / — | 0.24 / — | 0.00 / — | 0.09 / — | 6.0 / — m | INSUFFICIENT (<20 human encounters) |
| Huntsman | huntsman | 2 | — | 1.52 / — | 0.59 / — | 0.21 / — | 0.00 / — | 0.00 / — | 7.2 / — m | INSUFFICIENT (<20 human encounters) |
| Trudge | trudge | 1 | — | 0.00 / — | 1.00 / — | 0.00 / — | 0.00 / — | 1.00 / — | 1.3 / — m | INSUFFICIENT (<20 human encounters) |
| Cleanup Crew | cleanup | 1 | — | 1.85 / — | 0.00 / — | 0.00 / — | 0.00 / — | 1.00 / — | 1.1 / — m | INSUFFICIENT (<20 human encounters) |
| Gnome | gnomes | 6 | — | 1.35 / — | 0.37 / — | 0.06 / — | 0.36 / — | 0.17 / — | 2.7 / — m | INSUFFICIENT (<20 human encounters) |

## 2. Live C# schema gate

- Policy schema: `repo.decision_option_policy.v2` · feature_schema_version `2` · features `44`
- Live C# FeatureCount: `44`
- Accepted by bot source: **yes, shadow only**
- Golden Python parity fixtures: `docs/feature_parity_fixtures.json` · 127 single-state cases across 31 enemy types + 6 multi-decision sequences; C# adapter must match features within 1e-4 and 100% mask/action.

## 3. Shadow decisions

- Unavailable: shadow log not found: /Users/zeriax/src/repo-telemetry/data/bot_shadow_decisions.jsonl. Turn on `AI/EnableShadowPolicy` in the RepoBot config and play. See `docs/PROMOTION_GATE.md`.

## 4. Promotion gate status

**No automatic promotion.** bot source accepts this policy for shadow; shadow log not yet collected; held-out dumps are scored by tools/gate_eval.py, not by this report.

## 5. Method notes

- Human episodes are short telemetry snippets (mean ~4 s) from human play; sim episodes run the v6 map-traversal task (13-28+ s). Duration/state occupancy are therefore not directly comparable; speed, posture fractions, damaged rate and min-distance are the calibration signals.
- Simulator parity sample uses deterministic evaluation seeds with the selected policy and no mechanics veto, matching deterministic_eval.
- Thresholds are diagnostic flags only; they do not promote anything.
