# Roadmap

Written 2026-12-30. Dates are estimates. They assume about one day of training per version (v13 found its best policy after 25 hours and v12 after 291,200 episodes) and someone able to play a test session when one is needed. If a check fails, everything below it moves.

| Version | What it adds | Built | Trained |
|---|---|---|---|
| v14 | Sneak, sprint, slide, jump, tumble, hide under furniture | 30 Dec | replaced after a few hours |
| v15 | Every enemy runs its own game code; enemies can knock over, throw and carry the player | 30 Dec | replaced after a few hours |
| v16 | Hands and fighting: throw loot, slam stunned enemies, 8 weapons, enemy health | 30 Dec | replaced after an hour |
| v17 | Whole rounds: start at the truck, fetch loot, meet the quota, real enemy counts, orbs, smooth movement | 30 Dec | 31 Dec, stopped improving at 48-50% on Level 5 |
| v18 | Throwing off until real aim is measured, orbs and weak loot break, robot retrained without throwing | 1 Jan | 2-3 Jan |
| v18, not used | Walking round enemies, knowing which one it is, backing off early. Tied with the old rules on unseen maps (Level 5 42% and 42%), so left out; kept on the local branch `v18-walk-around-experiment` | tested 31 Dec | - |
| v18 in the bot | C# copy of the new options and enemy states, logging only | 1-2 Jan | one play session, about 3 Jan |
| v18b | Rest of the items: carts, healing, grenades, picking things up, petting Elsa | 2-4 Jan | 5-6 Jan |
| v19 | Height: floors, stairs, drops, sight over objects; maps other than Desert | 6-9 Jan | 10-11 Jan |
| v20 | Upgrades, vehicles, teammates and reviving | 11-14 Jan | 15-16 Jan |
| v21 | Full 3D physics, only if live tests show v19 is not enough | after 16 Jan | open |

(The enemy work and whole rounds were not in the first plan, and v18 came out of measuring v17, so height, upgrades and 3D each moved three version numbers up. The dates did not move.)

## The three bars

**Better than the current RepoBot.** In the simulator v13 already is: its best policy scored reward +0.783 on held-out maps (120 episodes per scenario), the bot's policy type +0.634 (100 per scenario, separate run). In the game it is unproven, because no simulator policy has been logged there yet. Earliest live answer: 5-10 January (the comparison in step 4 below is about 5 hours of play), and only if the shadow session and `docs/PROMOTION_GATE.md` pass.

**Combined with RepoBot.** This is the design, not a separate project. RepoBot keeps walking routes, looting, doors and extraction; the simulator policy takes over the decisions near enemies. It goes live one enemy type at a time behind the canary gate. A strong combined player needs v16 (fighting) and v16b (carts): about mid-January.

**Better than real players.** The bar, from our own logs:

| Who | Time per death | Data |
|---|---|---|
| Current RepoBot, solo, Desert | 6.5 min | 45 deaths in 293 min (55 trials) |
| Human groups | 23 min per player | 45 deaths in 1,053 player-minutes (3 sessions, 4-5 players) |

The two rows are not a fair match: the human sessions had teammates and revives, other levels, and include shop time. Still, the bot has to die about four times less often. Earliest realistic date for solo Desert: end of January, after v19 has run live. For all levels in a team there is no honest date yet.

## How each step is judged

1. Simulator: 1,000 held-out episodes per scenario, against the bot's policy and the rules baseline.
2. Game, logging only: the policy's choices are recorded while RepoBot plays as before.
3. Game, canary: one enemy type, with a kill switch and an expiry date.
4. Game, comparison: at least 30 solo rounds with the old policy and 30 with the new one, on the same level; time per death and value delivered decide.
