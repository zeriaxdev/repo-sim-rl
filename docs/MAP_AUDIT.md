# Real Desert map dump audit + split

Generated: 2026-12-25T22:28:48+02:00 · source `/Users/zeriax/Library/Application Support/metalport/repo-bot/maps`

- Dumps scanned: 27 · valid: 23 · rejected: 4
- Training (`maps_train/`): **18** dumps · held-out (`eval_maps/`): **5** dumps
- Validity: extraction flood-fill reaches >= 95% of walkable cells and all loot starts reachable.

| Dump | DNA split | Walk cells | Reach % | Loot starts | Loot dist m | Enemies at dump |
|---|---|---:|---:|---:|---|---|
| Level_-_Desert_bot-20261223T131214Z.json | train | 4225 | 98% | 19 | 30.5–74.5 | Snatcher, Gnome, Gnome, Gnome, Gnome |
| Level_-_Desert_bot-20261223T131506Z.json | train | 3780 | 100% | 12 | 29.5–65.5 | Snatcher, Bella |
| Level_-_Desert_bot-20261223T132602Z.json | train | 3566 | 100% | 13 | 18.0–66.0 | Robe, Spewer |
| Level_-_Desert_bot-20261223T133651Z.json | train | 3460 | 98% | 10 | 18.5–72.0 | Huntsman, Elsa |
| Level_-_Desert_bot-20261223T134100Z.json | train | 3459 | 100% | 13 | 20.5–75.0 | Clown, Spewer |
| Level_-_Desert_bot-20261223T135154Z.json | train | 3588 | 98% | 12 | 19.0–72.5 | Huntsman, Gnome, Gnome, Gnome, Gnome |
| Level_-_Desert_bot-20261223T135514Z.json | rejected | 3793 | 82% | 13 | 25.0–74.0 | Reaper, Peeper |
| Level_-_Desert_bot-20261223T140545Z.json | train | 4296 | 99% | 18 | 24.5–60.0 | Robe, Tick |
| Level_-_Desert_bot-20261223T141641Z.json | rejected | 3201 | 80% | 9 | 18.0–64.5 | Clown, Tick |
| Level_-_Desert_bot-20261223T142148Z.json | train | 3024 | 100% | 15 | 21.5–74.0 | Headman, Apex Predator |
| Level_-_Desert_bot-20261223T142603Z.json | train | 3738 | 100% | 13 | 21.0–70.0 | Robe, Birthday Boy |
| Level_-_Desert_bot-20261223T142817Z.json | rejected | 2691 | 48% | 11 | 19.5–55.5 | Trudge, Spewer |
| Level_-_Desert_bot-20261223T143920Z.json | heldout | 2914 | 100% | 7 | 24.5–59.5 | Shadow Child |
| Level_-_Desert_bot-20261223T144425Z.json | train | 3273 | 100% | 18 | 20.0–75.0 | Clown, Tick |
| Level_-_Desert_bot-20261223T144807Z.json | train | 5336 | 100% | 17 | 22.5–67.0 | Headman, Spewer |
| Level_-_Desert_bot-20261223T145915Z.json | train | 2826 | 100% | 8 | 18.0–71.5 | Clown, Spewer |
| Level_-_Desert_bot-20261223T150702Z.json | train | 3563 | 100% | 14 | 19.0–69.0 | Headman, Bella |
| Level_-_Desert_bot-20261223T151523Z.json | heldout | 2862 | 100% | 13 | 19.0–49.5 | Snatcher, Peeper |
| Level_-_Desert_bot-20261223T152315Z.json | rejected | 3869 | 82% | 13 | 18.0–71.5 | Snatcher, Birthday Boy |
| Level_-_Desert_bot-20261223T152745Z.json | heldout | 2999 | 100% | 6 | 23.5–62.0 | Trudge, Bella |
| Level_-_Desert_bot-20261223T153842Z.json | train | 3338 | 100% | 17 | 21.5–71.5 | Trudge, Apex Predator |
| Level_-_Desert_bot-20261223T154941Z.json | train | 3579 | 100% | 12 | 24.0–55.0 | Robe, Spewer |
| Level_-_Desert_bot-20261223T155915Z.json | train | 4520 | 100% | 20 | 18.5–61.5 | Clown, Apex Predator |
| Level_-_Desert_bot-20261223T160229Z.json | heldout | 4179 | 99% | 25 | 21.0–72.5 | Clown, Spewer |
| Level_-_Desert_bot-20261223T160710Z.json | heldout | 3511 | 100% | 11 | 18.5–71.0 | Huntsman, Apex Predator |
| Level_-_Desert_bot-20261223T161048Z.json | train | 4974 | 98% | 15 | 26.0–74.0 | Trudge, Apex Predator |
| Level_-_Desert_bot-20261223T161446Z.json | train | 2954 | 100% | 11 | 31.5–69.5 | Headman, Spewer |

## Notes

- Rejected dumps are partial snapshots: large disconnected navmesh islands (open doors/rooms not captured); they remain in the raw home maps dir but are excluded from train/eval.
- `maps_multi/` keeps the older 8-dump v8/v9 training subset for reproducibility of those runs.
- Held-out dumps are never loaded during training; gate evaluation rotates seeds across them.
