# Human 10Hz telemetry track calibration

Generated: 2026-12-24T09:16:15+02:00

- Telemetry window: last 200.0 MB · entities `/Users/zeriax/Library/Application Support/metalport/maunopotti3000/entities.jsonl` · actions `/Users/zeriax/Library/Application Support/metalport/maunopotti3000/actions.jsonl`
- Action samples loaded: 61862

| Enemy | Human near frames | Duration s | Speed H/S | Crouch H/S | Sprint H/S | Min dist H/S | Levels | Flags |
|---|---:|---:|---|---|---|---|---|---|
| cleanup | 22 | 13.0 | 2.06 / 3.17 | 0.59 / 0.00 | 0.09 / 0.48 | 4.5 / 3.6 m | Level - Manor | INSUFFICIENT (<50 near frames); speed 2.06 vs 3.17 m/s; crouch 0.59 vs 0.00; sprint 0.09 vs 0.48 |
| gnome | 379 | 166.4 | 1.79 / 1.72 | 0.39 / 0.00 | 0.13 / 0.01 | 0.4 / 2.0 m | Level - Manor, Level - Arctic, Level - Shop Suburb | crouch 0.39 vs 0.00 |
| huntsman | 97 | 116.9 | 1.14 / 2.99 | 0.92 / 0.04 | 0.04 / 0.14 | 3.0 / 4.1 m | Level - Arctic | speed 1.14 vs 2.99 m/s; crouch 0.92 vs 0.04 |
| robe | 130 | 80.5 | 1.81 / 2.48 | 0.37 / 0.00 | 0.12 / 0.29 | 3.2 / 3.7 m | Level - Manor | crouch 0.37 vs 0.00 |
| snatcher | 89 | 168.7 | 1.33 / 3.20 | 0.45 / 0.26 | 0.02 / 0.00 | 7.8 / 11.8 m | Level - Arctic | speed 1.33 vs 3.20 m/s |

## Notes

- Telemetry entity snapshots are ~2 Hz; player action samples are aligned to the nearest entity snapshot (±0.35 s).
- Human sessions are on live multiplayer levels/maps different from the Desert dump; this is behavioural calibration, not byte-for-byte engine parity, and does not prove live parity.
- Sim samples use the current candidate policy and deterministic held-out seeds with no mechanics veto.
