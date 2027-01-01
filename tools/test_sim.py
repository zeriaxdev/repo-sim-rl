#!/usr/bin/env python3
"""Sanity checks for the lab. Run: python tools/test_sim.py"""
import collections, json, math, random, subprocess, sys, tempfile
from pathlib import Path

import numpy as np

import sim_repo as S
import train_rl_sim as T
from repo_enemies_extra import VisionModel

V1 = S.ROOT / "data" / "decision_policy.json"


def enemy(typ, x, z, alerted=False, aiming=False):
    return {"type": typ, "x": x, "z": z, "alerted": alerted, "aiming": aiming, "state": "", "heading": 0.0}


def rollouts(seeds, scenario, policy):
    return [S.run_episode(s, S.SCENARIOS[scenario], policy, use_veto=False, max_t=60.0) for s in seeds]


def test_v1_policy_is_zero_padded():
    d = json.loads(V1.read_text()); w = d["weights"]
    p = T.RLPolicy()
    f = np.random.default_rng(0).normal(size=S.N_FEATURES)
    x = (f[:28] - np.array(d["mean"])) / np.array(d["std"])
    old = np.tanh(x @ np.array(w["W1"]) + np.array(w["b1"])) @ np.array(w["W2"]) + np.array(w["b2"])
    assert np.allclose(old, p._net((f - p.mean) / p.std, p.params())[1][:5], atol=1e-5)


def test_export_roundtrip_and_bad_schema():
    p = T.RLPolicy(); p.W1 += 0.01
    with tempfile.TemporaryDirectory() as td:
        f = Path(td) / "p.json"; doc = p.to_doc()
        f.write_text(json.dumps(doc))
        assert np.allclose(T.RLPolicy(path=f).W1, p.W1)
        doc["feature_schema_version"] = 99
        f.write_text(json.dumps(doc))
        try:
            T.RLPolicy(path=f)
        except ValueError:
            return
        raise AssertionError("unknown feature schema was accepted")


def test_dangerous_enemy_outranks_close_gnome():
    gnome, hunter = enemy("gnome", 1.0, 0.0), enemy("huntsman", 8.0, 0.0, True, True)
    ranked = S.rank_threats([gnome, hunter], 0.0, 0.0, lambda *a: True)
    assert [e["type"] for e, _d in ranked] == ["huntsman", "gnome"]


def test_vision_cone():
    def sees(facing):
        v = VisionModel()
        return any([v.update(0.1, True, 6.0, False, facing=facing) for _ in range(40)])
    assert sees(1.0) and not sees(-1.0)


def test_seeds_vary_and_eval_is_deterministic():
    p = T.RLPolicy(); p.sample_mode = False
    a, b = rollouts(range(9100, 9112), "hard_mix", p), rollouts(range(9100, 9112), "hard_mix", p)
    assert a == b
    distinct = len({(round(r["t"], 1), round(r["hp"], 1)) for r in a})
    print(f"   {distinct}/12 distinct hard_mix outcomes")
    assert distinct >= 4


def test_dropped_loot_is_recovered_and_delivered():
    class DropOnce:
        dropped = False

        def choose(self, f, e, state, env, dist):
            if not self.dropped and state[4]:
                self.dropped = True
                return 3, "drop"
            return 0, "go"
    ok = survived = 0
    for seed in range(60):
        p = DropOnce()
        r = S.run_episode(seed, S.SCENARIOS["trudge"], p, use_veto=False)
        survived += p.dropped and r["alive"]
        ok += p.dropped and r["alive"] and r["delivered"] >= r["quota"]
    print(f"   {ok}/{survived} survivors recovered dropped loot and met the quota")
    assert survived >= 5 and ok >= 0.9 * survived


def test_v7_speed_is_not_stale_while_crouching():
    class Hold:
        def choose(self, f, e, state, env, dist):
            return 1, "hold"
    found = False
    for seed in range(25):
        p = Hold()
        crouch_speeds = []; held = [0]
        def snap(d):
            pl = d.get("player") or {}
            held[0] = held[0] + 1 if pl.get("option") == "CROUCH_FREEZE" else 0
            if held[0] > 8:  # v17: the player glides to a stop (MoveFriction 10) in under a second
                crouch_speeds.append(float(pl.get("speed") or 0.0))
        S.run_episode(seed, S.SCENARIOS["trudge"], p, use_veto=False, max_t=30.0, snap_cb=snap)
        if crouch_speeds:
            found = True
            assert max(crouch_speeds) < 1e-6, max(crouch_speeds)
            break
    assert found, "no crouching ticks observed to verify speed reset"


def test_round_starts_at_the_truck_and_brings_the_quota():
    """v17: empty hands at the truck, items picked up and delivered until 28% of the map's value is in."""
    class Go:
        def choose(self, f, e, state, env, dist):
            return 0, "go"
    m = S.get_map(9100)
    assert m.quota == int(0.28 * sum(v["value"] for v in m.real_valuables))
    won = 0
    for seed in range(9100, 9112):
        snaps = []
        r = S.run_episode(seed, S.SCENARIOS["actual_map_roster"], Go(), use_veto=False, snap_cb=snaps.append)
        m = S.get_map(seed)
        assert r["start"] == [round(m.spawn[0] * S.CELL, 2), round(m.spawn[1] * S.CELL, 2)]
        assert not snaps[0]["player"]["carrying"] and snaps[0]["haul"] == 0
        seen = {(x["t"], x["kind"], x["v"]) for q in snaps for x in q["events"] if x["kind"] in ("pickup", "deliver")}
        given = sum(v for _t, k, v in seen if k == "deliver")
        assert abs(given - r["haul"]) <= r["items"] + 1, (given, r["haul"])  # events carry whole dollars
        if r["delivered"]:
            won += 1
            assert r["delivered"] >= r["quota"] and r["items"] >= 1
            assert len(snaps[-1]["floor_loot"]) < len(snaps[0]["floor_loot"])
    print(f"   {won}/12 rounds met the quota by just walking")
    assert won >= 4


def test_level_roster_follows_the_game_curves():
    import repo_fight as F
    kinds = [k for tier in F.TIERS.values() for k in tier]
    assert sorted(kinds) == sorted(k for k in S.ENEMIES if k != "unknown"), set(kinds) ^ set(S.ENEMIES)
    tier = lambda k: next(t for t, ks in F.TIERS.items() if k in ks)
    for level, want in ((1, {3: 1, 1: 1}), (5, {3: 1, 2: 1, 1: 1}), (10, {3: 3, 2: 3, 1: 2})):
        got = {}
        for k in set(F.level_roster(random.Random(level), level)): got[tier(k)] = got.get(tier(k), 0) + 1
        assert got == want, (level, got)
    assert F.orb("tick", random.Random(1)) == 0 and 5500 <= F.orb("robe", random.Random(1)) <= 7500


def test_quiet_start_until_a_player_is_near():
    """EnemyDirector.spawnIdlePauseTimer: real rosters stand still while the player is over 20 m away."""
    class Stay:
        def choose(self, f, e, state, env, dist):
            return 1, "stay"
    checked = 0
    for seed in range(9100, 9130):
        snaps = []
        S.run_episode(seed, S.SCENARIOS["actual_map_roster"], Stay(), use_veto=False, max_t=4.0, snap_cb=snaps.append)
        if all(e["dist"] > 21 for q in snaps for e in q["enemies"]):
            checked += 1
            assert [(e["x"], e["z"]) for e in snaps[0]["enemies"]] == [(e["x"], e["z"]) for e in snaps[-1]["enemies"]]
    assert checked >= 3, checked


def test_passive_far_enemy_only_allows_continue():
    state = [10.0, 10.0, 0.0, 100.0, 1.0, 1000.0, 0.0, 0.0, 3.2, 1.0]
    e = {"type": "headman", "x": 22.0, "z": 10.0, "alerted": False, "aiming": False,
         "state": "Idle", "heading": 0.0, "unseen_t": 5.0, "state_t": 0.0,
         "closing": 0.0, "investigating": False}
    env = {"cover_available": True, "los": True, "threat_count": 1, "wall_min": 1.0,
           "ext_dist": 20.0, "on_screen": True, "loot_dist": None,
           "extraction_active": False, "extraction_t": 0.0, "second": None}
    mask = [S.veto(o, e, state, env, 12.0)[0] == o for o in range(5)]
    assert mask == [True, False, False, False, False], mask
    e["alerted"] = True
    mask2 = [S.veto(o, e, state, env, 12.0)[0] == o for o in range(5)]
    assert mask2[0] and mask2[2], mask2


def test_timeout_no_delivery_is_penalized():
    class Go:
        def choose(self, f, e, state, env, dist):
            return 0, "go"
    r = S.run_episode(9100, S.SCENARIOS["trudge"], Go(), use_veto=False, max_t=1.0)
    assert r["alive"] and r["delivered"] == 0 and r["t"] >= 1.0 - 1e-6
    assert r["reward"] < -0.45, r["reward"]


def turns_back(snaps):
    """Changes of direction over 120 degrees while walking."""
    xy = [(q["player"]["x"], q["player"]["z"]) for q in snaps if q["player"]["option"] != "KNOCKED"]
    v = [(b[0] - a[0], b[1] - a[1]) for a, b in zip(xy, xy[1:])]
    return sum(math.hypot(*a) > 0.05 and math.hypot(*b) > 0.05 and
               abs(math.atan2(a[0] * b[1] - a[1] * b[0], a[0] * b[0] + a[1] * b[1])) > 2.1 for a, b in zip(v, v[1:]))


def test_cover_chatter_regression_snatcher():
    p = T.RLPolicy(); p.sample_mode = False
    snaps = []; back = 0
    for seed in range(704000, 704006):
        snaps.clear()
        S.run_episode(seed, S.SCENARIOS["snatcher"], p, use_veto=False, max_t=75.0, snap_cb=snaps.append)
        back += turns_back(snaps) * 60.0 / max(10.0, snaps[-1]["t"])
    assert back / 6 < 20.0, f"{back / 6:.0f} reversals a minute"


def test_walks_smoothly_and_never_jams():
    """v17: on every training map the robot reaches its loot and the extraction without standing still."""
    class Go:
        def choose(self, f, e, state, env, dist):
            return 0, "go"
    old = (S.MULTI_MAPS, S.REAL_MAP, S.REAL_META, S.REAL_MAP_LOADED, S._MULTI_MAPS_INIT)
    try:
        S.set_multi_maps_dir(str(S.ROOT / "maps_train"))
        for seed in range(18):
            snaps = []
            r = S.run_episode(seed, ["peeper"], Go(), use_veto=False, snap_cb=snaps.append)
            still = sum(math.hypot(a["player"]["x"] - b["player"]["x"], a["player"]["z"] - b["player"]["z"]) < 0.5
                        for a, b in zip(snaps, snaps[20:]) if b["extraction_state"] == "Idle") / 10
            assert still < 3.0, (seed, still)
            assert not r["alive"] or r["delivered"], (seed, r["t"], r["items"])
        snaps = []  # with momentum the robot once circled a narrow corner here for 215 s
        p = T.RLPolicy(path=S.ROOT / "data" / "candidates" / "server_v15_best_053846dc.json"); p.sample_mode = False
        S.run_episode(188, S.SCENARIOS["trudge"], p, use_veto=False, snap_cb=snaps.append)
        spots = collections.Counter((round(q["player"]["x"]), round(q["player"]["z"])) for q in snaps if q["player"]["option"] == "CONTINUE" and q["extraction_state"] == "Idle")
        assert spots.most_common(1)[0][1] < 150, spots.most_common(1)
    finally:
        S.MULTI_MAPS, S.REAL_MAP, S.REAL_META, S.REAL_MAP_LOADED, S._MULTI_MAPS_INIT = old


def test_logprobs_match_sampling_distribution():
    p = T.RLPolicy(seed=1, temperature=3.0)
    for seed in range(12):
        p.ep_steps = []
        rollouts([seed], "hard_mix", p)
        if len(p.ep_steps) > 5:
            break
    assert len(p.ep_steps) > 5
    for x, _cx, mask, a, logp, _v, _phi in p.ep_steps:
        assert mask[a] and math.isclose(logp, math.log(p._probs(x, mask)[1][a]), abs_tol=1e-9)


def test_temperature_keeps_greedy_actions():
    assert T.RLPolicy().deterministic_eval(1) == T.RLPolicy(temperature=3.0).deterministic_eval(1)


def test_shaping_telescopes():
    p = T.RLPolicy(gamma=1.0, lam=1.0)
    x = np.zeros(S.N_FEATURES); m = np.ones(len(S.OPTIONS), bool)
    p.ep_steps = [(x, x, m, 0, 0.0, 0.0, phi) for phi in (0.5, 1.3, 0.9)]
    assert np.allclose([row[6] for row in p.finish_episode(2.0)], [1.1, 0.7, 1.5])


def test_ppo_gradient_matches_finite_difference():
    rng = np.random.default_rng(0)
    p = T.RLPolicy(temperature=3.0, entropy=0.05, clip=1e9)
    X = rng.normal(size=(6, S.N_FEATURES)); a = np.array([0, 1, 2, 3, 0, 2])
    mask = np.ones((6, len(S.OPTIONS)), bool); mask[:, 4:] = False
    adv = np.abs(rng.normal(size=6)); logp0 = np.full(6, -1.2)

    def objective():
        q = p._probs(X, mask)[1]
        ent = -(q * np.log(np.maximum(q, 1e-300))).sum(1)
        return (np.exp(np.log(q[np.arange(6), a]) - logp0) * adv + 0.05 * ent).mean()
    grads, _ = p.ppo_grads(X, mask, a, logp0, adv)
    for param, g in zip(p.params(), grads):
        i = tuple(int(k) for k in np.unravel_index(np.abs(g).argmax(), g.shape)); old = param[i]
        param[i] = old + 1e-5; up = objective()
        param[i] = old - 1e-5; down = objective()
        param[i] = old
        assert math.isclose(g[i], (up - down) / 2e-5, rel_tol=1e-4)


def test_checkpoint_resume():
    with tempfile.TemporaryDirectory() as td:
        cmd = [sys.executable, str(S.ROOT / "tools" / "train_rl_sim.py"), "--run-dir", td, "--batch-episodes", "4",
               "--eval-every", "1", "--eval-episodes", "1", "--test-every", "1", "--resume"]
        subprocess.run(cmd + ["--batches", "1"], check=True, capture_output=True)
        z1 = dict(np.load(Path(td) / "checkpoint.npz"))
        out = subprocess.run(cmd + ["--batches", "1"], check=True, capture_output=True, text=True).stdout
        assert "resumed checkpoint: episodes=4 batches=1" in out, out
        z2 = dict(np.load(Path(td) / "checkpoint.npz"))
        assert z1.keys() == z2.keys() and all(np.array_equal(z1[k], z2[k]) for k in z1)
        subprocess.run(cmd + ["--batches", "2"], check=True, capture_output=True)
        st = json.loads((Path(td) / "status.json").read_text())
        assert st["batches"] == 2 and st["eval_version"] == T.EVAL_VERSION and st["test_eval_mean"] is not None


def test_unknown_enemy_fails_safe_not_headman():
    assert S.enemy_key("Mystery Blob 3000") == "unknown"
    assert S.enemy_key("Enemy - Unknown Prefab") == "unknown"
    assert "unknown" in S.ENEMIES and S.ENEMIES["unknown"]["ranged"]
    # unknown profile is conservative (cover class), not the old headman alias
    assert S.enemy_key("Headman") == "headman"
    assert S.enemy_key("Head Grabber") == "headgrab"
    assert S.enemy_key("Apex Predator") == "duck"
    assert S.enemy_key("Enemy - Slow Mouth") == "spewer"
    assert S.enemy_key("Shadow Child") == "shadow"
    assert S.enemy_key("Enemy - Shadow") == "loom"


def test_new_enemy_sms_engage_in_scenarios():
    class Go:
        def choose(self, f, e, state, env, dist):
            return 0, "go"
    for scen in ("animal", "reaper", "rugrat", "spewer", "apex", "tick",
                 "shadow_child", "peeper", "elsa", "oogly", "heart", "gambit", "mentalist",
                 "bangers", "bowtie", "upscream", "chef", "headgrab", "loom", "clown"):
        engaged = False
        for seed in range(4):
            snaps = []
            r = S.run_episode(seed * 97 + 11, S.SCENARIOS[scen], Go(), use_veto=False, snap_cb=snaps.append)
            if r["hp"] < 100.0 or any(e["alerted"] or e["aiming"] for q in snaps for e in q["enemies"]):
                engaged = True
                break
        assert engaged, f"{scen} never engaged the player in 4 episodes"


def test_shadow_child_hits_50_and_forces_drop():
    class Go:
        def choose(self, f, e, state, env, dist):
            return 0, "go"
    hps = []
    for seed in (11, 108, 205):
        r = S.run_episode(seed, S.SCENARIOS["shadow_child"], Go(), use_veto=False, max_t=90.0)
        hps.append(r["hp"])
    assert min(hps) <= 50.0 + 1e-6, hps


def test_peeper_gaze_deals_2_dps_after_3s_wait():
    import repo_enemies_new as RN
    sm = RN.CeilingEyeSM(random.Random(1))
    ctx = {"px": 0.0, "pz": 0.0, "pos": (8.0, 0.0), "dist": 8.0,
           "player_visible": True, "player_crouch": False, "carrying": False,
           "facing": 1.0, "on_screen": True}
    dmg = 0.0
    for _ in range(120):  # 12 s at 0.1 s (5 s spawn + 3 s wait + gaze)
        dmg += sm.update(0.1, ctx)
    assert dmg >= 6.0 and dmg % 2 == 0, dmg
    # LOS break -> target lost -> despawn
    ctx["player_visible"] = False
    for _ in range(50):
        sm.update(0.1, ctx)
    assert sm.done, sm.state


def test_tick_latches_and_detaches_when_loot_dropped():
    import repo_enemies_new as RN
    sm = RN.TickSM(random.Random(1))
    ctx = {"px": 0.0, "pz": 0.0, "pos": (0.5, 0.0), "dist": 0.5,
           "player_visible": True, "player_crouch": False, "carrying": True,
           "facing": 1.0, "on_screen": True, "move_to": lambda tx, tz, sp, dt: None,
           "teleport": lambda tx, tz: None, "dist_to": lambda p: 0.5}
    sm.enter("Notice")
    dmg = 0.0
    for _ in range(60):
        dmg += sm.update(0.1, ctx)
    assert dmg >= 20.0, dmg  # 10 per ~0.9 s while latched
    assert sm.state == "Bite", sm.state
    ctx["carrying"] = False
    sm.update(0.1, ctx)
    assert sm.state == "TumbleEnd", sm.state


def test_noise_triggers_investigate():
    import repo_enemies_new as RN
    sm = RN.RunnerSM(random.Random(1))
    sm.enter("Roam")
    sm.hear_noise(3.0, 4.0)
    assert sm.state == "Investigate" and sm.agent_destination == (3.0, 4.0)
    from repo_enemies_extra import HunterSM
    h = HunterSM(random.Random(1)); h.enter("Roam")
    h.hear_noise(5.0, 6.0)
    assert h.state == "Investigate" and h.investigate_point == (5.0, 6.0)


def test_rugrat_steals_loot_value():
    class Go:
        def choose(self, f, e, state, env, dist):
            return 0, "go"
    damaged = False
    for seed in range(11, 23):
        snaps = []
        S.run_episode(seed * 97, S.SCENARIOS["rugrat"], Go(), use_veto=False, snap_cb=snaps.append)
        full = {round(v["value"]) for v in S.get_map(seed * 97).real_loot}
        damaged |= any(x["kind"] == "deliver" and x["v"] not in full for q in snaps for x in q["events"])
    assert damaged, "Rugrat never reduced delivered loot value"


def test_snatcher_flee_becomes_cover_when_available():
    state = [10.0, 10.0, 0.0, 100.0, 1.0, 1000.0, 0.0, 0.0, 1.0, 1.0]
    e = {"type": "snatcher", "x": 13.0, "z": 10.0, "alerted": True, "aiming": False,
         "state": "Chase", "heading": 0.0, "unseen_t": 0.0, "state_t": 0.2,
         "closing": 0.0, "investigating": False}
    env = {"cover_available": True, "los": True, "threat_count": 1, "wall_min": 1.0,
           "ext_dist": 20.0, "on_screen": True, "loot_dist": None,
           "extraction_active": False, "extraction_t": 0.0, "second": None}
    assert S.veto(3, e, state, env, 3.0) == (2, "veto_snatcher_flee_cover")
    env["cover_available"] = False
    assert S.veto(3, e, state, env, 3.0)[0] == 3


def test_realism_calibrated_constants():
    import repo_enemies_extra as RX
    import repo_enemies_new as RN
    assert RX.HunterSM.SHOT_DAMAGE == 100.0  # telemetry player_damaged event
    assert S.ENEMIES["huntsman"]["dmg"] == 100
    assert RN.SlowMouthSM.SPEED_GOTO == 8.0  # EnemySlowMouth OverrideAgent(8f)
    assert S.ENEMIES["spewer"]["speed"] == 8.0
    assert RX.BombThrowerSM.SPEED == 1.0 and RX.BombThrowerSM.SPEED_FAST == 2.0
    assert RX.HeadmanSM.SPEED_CHASE == 4.2
    assert RN.RunnerSM.SPEED == 3.0  # EnemyRunner agentSpeed literal
    assert S.SCENARIOS["actual_map_roster"] == [S.ACTUAL_ROSTER_KEY]


def test_noise_investigate_handlers_on_ported_sms():
    import random
    import repo_enemies_extra as RX
    for cls in (RX.RobeSM, RX.BombThrowerSM, RX.BeamerSM):
        sm = cls(random.Random(1))
        sm.enter("Roam")
        sm.hear_noise(7.0, 8.0)
        assert sm.state == "Investigate" and sm.noise_pos == (7.0, 8.0), cls.__name__


def test_actual_map_roster_spawns_recorded_enemy_positions():
    maps = S.set_multi_maps_dir(S.ROOT / "maps_train")
    try:
        seed = 11
        m = S.get_map(seed)
        real = [(e["type"], e["x"], e["z"]) for e in (m.real_enemies or [])
                if e.get("type") and e.get("type") != "unknown"]
        assert real, "dump has recorded enemies"
        seen = {}
        def snap(d):
            if not seen:
                for e in d.get("enemies") or []:
                    seen[e["type"]] = (e["x"], e["z"])
        S.run_episode(seed, S.SCENARIOS["actual_map_roster"], S.RulesPolicy(), use_veto=False,
                      max_t=5.0, snap_cb=snap)
        assert set(seen) == {r[0] for r in real}, (seen, real)
        for typ, x, z in real:
            ex, ez = seen[typ]
            assert min(math.hypot(ex - x, ez - z) for t, x, z in real if t == typ) < 3.0
    finally:
        S.set_multi_maps_dir(S.ROOT / "maps_train")


def test_tick_total_stolen_health_caps_at_100():
    import repo_enemies_new as RN
    sm = RN.TickSM(random.Random(1))
    ctx = {"px": 0.0, "pz": 0.0, "pos": (0.5, 0.0), "dist": 0.5,
           "player_visible": True, "player_crouch": False, "carrying": True,
           "facing": 1.0, "on_screen": True, "move_to": lambda tx, tz, sp, dt: None,
           "teleport": lambda tx, tz: None, "dist_to": lambda p: 0.5,
           "far_goal": lambda: (5.0, 0.0)}
    sm.enter("Notice")
    dmg = 0.0
    for _ in range(200):
        dmg += sm.update(0.1, ctx)
    assert dmg == 100.0, dmg
    assert sm.state != "Bite"


def _enemy_ctx(ex=0.0, ez=0.0, px=6.0, pz=0.0, **kw):
    moves = []
    ctx = {"px": px, "pz": pz, "pos": (ex, ez), "dist": math.hypot(px - ex, pz - ez),
           "player_visible": True, "player_crouch": False, "carrying": True, "facing": 1.0,
           "on_screen": False, "culled": False, "line_clear": lambda *a: True,
           "move_to": lambda tx, tz, sp, dt: moves.append((tx, tz, sp)),
           "dist_to": lambda p: math.hypot(p[0] - ex, p[1] - ez),
           "random_goal": lambda: (20.0, 0.0), "far_goal": lambda: (30.0, 0.0),
           "random_goal_near_player": lambda: (px, pz)}
    ctx.update(kw)
    return ctx, moves


def test_huntsman_is_blind_but_hears_and_feels():
    import repo_enemies_extra as RX
    h = RX.HunterSM(random.Random(1)); h.enter("Idle")
    ctx, _ = _enemy_ctx()
    assert sum(h.update(0.1, ctx) for _ in range(300)) == 0  # stares at a visible player for 30 s
    assert h.state in ("Idle", "Roam") and not hasattr(h, "vision")
    h.enter("Idle"); h.hear_noise(6.0, 0.0)  # noise at the player: aims, tracks, shoots
    assert sum(h.update(0.1, ctx) for _ in range(30)) == 100.0
    h = RX.HunterSM(random.Random(1)); h.enter("Idle"); h.hear_noise(0.0, 8.0)  # noise elsewhere: misses
    assert sum(h.update(0.1, ctx) for _ in range(30)) == 0
    h = RX.HunterSM(random.Random(1)); h.enter("Roam")
    h.update(0.1, _enemy_ctx(px=0.5)[0])
    assert h.state == "Aim" and h.shoot_fast  # touched


def test_every_hearing_enemy_reacts_to_noise():
    import repo_enemies as RB
    import repo_enemies_extra as RX
    for cls in (RB.TrudgeSM, RX.HeadmanSM, RX.SnatcherSM):
        sm = cls(random.Random(1)); sm.enter("Idle"); sm.hear_noise(9.0, 0.0)
        ctx, moves = _enemy_ctx(player_visible=False)
        sm.update(0.1, ctx)
        assert sm.state == "Investigate" and sm.investigating and moves[-1][:2] == (9.0, 0.0), cls.__name__
    g = RB.GnomeSM(random.Random(1)); g.enter("Idle"); g.hear_noise(9.0, 0.0)
    ctx, moves = _enemy_ctx(player_visible=False); g.update(0.1, ctx)
    assert moves[-1][:2] == (9.0, 0.0) and 2.6 <= g.speed <= 3.0


def test_robe_speeds_up_while_watched():
    import repo_enemies_extra as RX
    r = RX.RobeSM(random.Random(1)); r.enter("TargetPlayer")
    ctx, moves = _enemy_ctx(px=9.0, on_screen=True)
    for _ in range(11): r.timer = 2.0; r.update(0.1, ctx)
    assert moves[-1][2] > 6.0 > moves[0][2]
    ctx["on_screen"] = False; r.timer = 2.0; r.update(0.1, ctx)
    assert moves[-1][2] == r.SPEED_ROAM


def test_footsteps_make_noise():
    import repo_enemies as RB
    heard = []
    orig = RB.TrudgeSM.hear_noise
    class Always:
        def __init__(self, o): self.o = o
        def choose(self, f, e, state, env, dist): return self.o, "x"
    RB.TrudgeSM.hear_noise = lambda self, x, z: heard.append((x, z))
    RB.TrudgeSM.HEAR_MULT = 100.0
    try:
        for sd in range(5): S.run_episode(sd, ["trudge"], Always(0), use_veto=False, max_t=40.0)
        walk = len(heard); heard.clear()
        for sd in range(5): S.run_episode(sd, ["trudge"], Always(1), use_veto=False, max_t=40.0)
        assert walk >= 5 and len(heard) < walk, (walk, len(heard))
    finally:
        RB.TrudgeSM.hear_noise = orig; del RB.TrudgeSM.HEAR_MULT


def test_trudge_and_robe_leave_the_policy_a_choice():
    state = [10.0, 10.0, 0.0, 100.0, 1.0, 1000.0, 0.0, 0.0, 1.0, 1.0]
    for nm, cover, want in (("trudge", True, [0, 2, 3]), ("robe", False, [0, 3]), ("reaper", True, [3])):
        e = {"type": nm, "x": 13.0, "z": 10.0, "alerted": True, "aiming": False, "investigating": False}
        env = {"cover_available": cover, "los": True}
        assert [o for o in range(5) if S.veto(o, e, state, env, 3.0)[0] == o] == want, nm


def test_prefab_vision_values():
    from repo_enemies_extra import RobeSM, BombThrowerSM
    r = RobeSM(random.Random(1)).vision
    # Robe cannot sense held loot and its close range is 2 m, not 3.5 m
    assert not any(r.update(0.25, True, 3.0, False, carrying=True, facing=-1.0) for _ in range(8))
    b = BombThrowerSM(random.Random(1)).vision  # sees behind itself
    assert any(b.update(0.25, True, 9.0, False, facing=-1.0) for _ in range(8))


class Prefer:
    """Test player: takes the first allowed option from a list."""
    mask_version = 14
    def __init__(self, *order): self.order = order
    def choose(self, f, e, state, env, dist):
        m = S.option_mask(e, state, env, dist)
        return next((o for o in self.order if m[o]), m.index(True)), "test"


def play(scenario, *order, seeds=range(6)):
    snaps = []
    for s in seeds:
        S.run_episode(s, S.SCENARIOS[scenario], Prefer(*order), use_veto=False, snap_cb=snaps.append)
    return [(q["player"], q["enemies"]) for q in snaps]


def test_v14_moves_have_the_game_speeds_and_costs():
    seen = [p for p, _ in play("headman", S.SNEAK, 0)]
    sneak = [w[-1] for w in zip(*(seen[i:] for i in range(9)))  # slowed down to sneaking pace by now
             if all(p["option"] == "SNEAK" and not p["sprinting"] for p in w)]  # runs off the extraction pad
    assert sneak and all(p["crouching"] and p["speed"] <= 1.05 for p in sneak)
    run = [p for p, _ in play("headman", S.SPRINT, 0) if p["option"] == "SPRINT" and p["sprinting"]]
    assert run and max(p["speed"] for p in run) > 4.5 and min(p["stamina"] for p in run) < 0.3
    slide = [p for p, _ in play("rugrat", S.SLIDE, S.SPRINT, 0) if p["option"] == "SLIDE"]
    assert slide and all(p["crouching"] and not p["sprinting"] for p in slide)
    assert any(p["crawling"] for p, _ in play("snatcher", S.HIDE, 0))


def test_v14_tumble_stuns_light_enemies_only():
    assert any(e["state"] == "Stun" for _, es in play("rugrat", S.TUMBLE, S.SPRINT, 0) for e in es)
    assert not any(p["option"] == "TUMBLE" for p, _ in play("robe", S.TUMBLE, S.SPRINT, 0))


def test_v14_crawl_and_hop_spots():
    walls = np.zeros((20, 20), bool); walls[5, 5] = walls[5, 10] = walls[5, 15] = True
    floor = np.where(walls, np.nan, 0.0)
    box = lambda gx, y0, y1: {"kind": "static", "x": gx * 0.5, "z": 2.5, "y": (y0 + y1) / 2, "sx": 0.2, "sz": 0.2, "sy": y1 - y0}
    crawl, hop = S._vertical_layers(walls, floor, [box(5, 0.6, 0.9), box(10, 0.0, 0.8), box(15, 0.0, 3.0)], 0.0, 0.0, 0.5)
    assert crawl[5, 5] and not crawl[5, 10] and not crawl[5, 15]  # table, crate, wall
    assert hop[5, 5] and hop[5, 10] and not hop[5, 15]


def test_v14_crawling_is_harder_to_see():
    from repo_enemies_extra import VisionModel
    ticks = []
    for level in (0, 1, 2):
        v = VisionModel(); n = 0
        while not v.update(0.25, True, 6.0, level): n += 1
        ticks.append(n + 1)
    assert ticks == [4, 10, 20]


def test_v14_cleanup_bomb_needs_its_timer():
    from repo_enemies_extra import BombThrowerSM
    for px, hurt in ((0.5, True), (3.5, False)):
        b = BombThrowerSM(random.Random(1))
        b.head = {"x": 0.0, "z": 0.0, "state": "Active", "timer": 0.0, "impulse": True}
        b.HEAD_HOP = 0.0
        dmg = [b._update_head({"px": px, "pz": 0.0}, 0.1, 0.0) for _ in range(60)]
        assert sum(dmg[:45]) == 0 and (sum(dmg) == 75.0) == hurt, (px, sum(dmg))


def test_v14_keeps_older_policies():
    path = S.ROOT / "data" / "candidates" / "server_v13_best_47a73f0b.json"
    old = T.RLPolicy(path=path); new = T.RLPolicy(path=path); new.seed_new_options(S.N_BASE_OPTIONS)
    e = {"type": "headman", "x": 13.0, "z": 10.0, "alerted": True, "aiming": False, "investigating": False}
    state = [10.0, 10.0, 0.0, 100.0, 1.0, 1000.0, 0.0, 0.0, 1.0, 1.0]
    env = {"cover_available": True, "los": True, "can": set(range(5, 11))}
    assert not any(S.option_mask(e, state, env, 3.0, 13)[5:])
    mask = np.ones(len(S.OPTIONS), bool)
    for x in np.random.default_rng(0).normal(size=(200, S.N_FEATURES)):
        a, b = old._probs(x, mask)[1], new._probs(x, mask)[1]
        assert a.argmax() == b.argmax() and a[5:].max() == 0.0 and b[5:].min() > 0.0


class Arena:
    """An empty floor with one enemy at the origin, looking at the player."""
    def __init__(self, key, px, pz=0.0, seed=1, **ctx):
        import repo_enemies_v15 as RV
        self.sm = RV.SMS[key](random.Random(seed)); self.at = [0.0, 0.0]; self.p = [px, pz]
        self.extra = {"player_visible": True, "on_screen": True, "player_crawl": False, "player_crouch": 0, **ctx}
        self.t = 0.0; self.dmg = []; self.knocks = []; self.states = []; self.walk = (0.0, 0.0)

    def go(self, tx, tz, sp, dt):
        d = math.hypot(tx - self.at[0], tz - self.at[1]); k = min(1.0, sp * dt / max(d, 1e-9))
        self.at = [self.at[0] + (tx - self.at[0]) * k, self.at[1] + (tz - self.at[1]) * k]

    def pull(self, tx, tz, sp, dt):
        d = math.hypot(tx - self.p[0], tz - self.p[1]); k = min(1.0, sp * dt / max(d, 1e-9))
        self.p = [self.p[0] + (tx - self.p[0]) * k, self.p[1] + (tz - self.p[1]) * k]

    def run(self, sec, dt=0.1, until=None):
        for _ in range(int(sec / dt)):
            self.p = [self.p[0] + self.walk[0] * dt, self.p[1] + self.walk[1] * dt]
            ctx = {"px": self.p[0], "pz": self.p[1], "pos": tuple(self.at), "dist": math.dist(self.p, self.at),
                   "carrying": True, "facing": 1.0, "hp": 100.0, "move_to": self.go, "crawl_to": self.go,
                   "move_away": lambda sp, dt: None, "drag": self.pull, "glide": lambda vx, vz, dt: self.go(
                       self.at[0] + vx, self.at[1] + vz, math.hypot(vx, vz), dt),
                   "hold": lambda x, z: setattr(self, "p", [x, z]), "here": lambda: tuple(self.at),
                   "goal": lambda a, b: (self.at[0] - (a + b) / 2, self.at[1]), "goal_near_player": lambda a, b: (self.p[0] + a, self.p[1]),
                   "leave_goal": lambda: (self.at[0], self.at[1] - 40.0), "dist_to": lambda g: math.dist(g, self.at),
                   "teleport": lambda x, z: setattr(self, "at", [x, z]), "peers": lambda: [self.sm],
                   "knock": lambda sec, fx=0.0, fz=0.0, hit=0.0: self.knocks.append((round(self.t, 1), sec, math.hypot(fx, fz), hit)),
                   "drop_item": lambda: setattr(self, "dropped", True), "explosion": lambda x, z: None, "loot_near": lambda r: False, "damage_loot": lambda f: None, **self.extra}
            d = self.sm.update(dt, ctx); self.t += dt
            if d: self.dmg.append((round(self.t, 1), d))
            if not self.states or self.states[-1] != self.sm.state: self.states.append(self.sm.state)
            if self.sm.done or (until and self.sm.state == until): break
        return self


def test_v15_every_enemy_has_its_own_code():
    assert set(S.ENEMIES) - set(S.SM_CLASSES) == {"unknown"}
    assert S.enemy_key("Clown") == "clown" and S.enemy_key("Bella") == "bella"
    assert S.enemy_key("Headgrab") == "headgrab" and S.enemy_key("Chef") == "tumbler"
    # every state a machine can enter exists, and the ones it reacts to are spelled right
    import re, inspect, repo_enemies_v15 as RV
    for cls in set(RV.SMS.values()):
        src = "".join(inspect.getsource(c) for c in cls.__mro__ if c.__module__ == RV.__name__ and c is not RV._SM)
        named = set(re.findall(r'enter\("(\w+)"\)', src)) | set(re.findall(r'then="(\w+)"', src)) | {cls.AFTER_STUN}
        if cls.VISION is not None and cls.on_vision is RV._SM.on_vision: named.add(cls.NOTICE)
        assert all(hasattr(cls, "s_" + n) for n in named), (cls.__name__, named)


def test_v15_banger_burns_15_s_then_explodes():
    a = Arena("banger", 3.0).run(30)
    assert a.sm.done and [d for _, d in a.dmg] == [30.0]
    assert 17.0 <= a.dmg[0][0] <= 19.0  # 2 s spawn, sighting, 0.1-1 s delay, 15 s fuse
    assert Arena("banger", 3.0, player_visible=False).run(30).dmg == []


def test_v15_upscream_throws_with_10_impact():
    a = Arena("upscream", 5.0).run(8, until="Leave")
    assert a.states[:4] == ["Spawn", "Idle", "PlayerNotice", "GoToPlayer"]
    assert a.dropped  # the only one of the v15 enemies that forces the grabber open
    assert a.knocks and a.knocks[0][1:] == (1.5, 18.0, 10.0) and sum(d for _, d in a.dmg) % 2 == 0


def test_v15_virus_never_hurts():
    seen = Arena("virus", 6.0).run(40); unseen = Arena("virus", 6.0, on_screen=False).run(40)
    assert not seen.dmg and not seen.knocks and "Attack" in seen.states
    assert "Sneak" in unseen.states and "Sneak" not in seen.states


def test_v15_mentalist_slams_through_walls_but_not_past_4_8_m():
    import repo_enemies_v15 as RV
    for x, hurt in ((3.5, True), (4.4, False)):
        a = Arena("mentalist", x, player_visible=False); a.sm.enter("ChargeAttack"); a.run(11)
        assert ([d for _, d in a.dmg] == [50.0]) == hurt, (x, a.dmg)
        if hurt: assert 10.0 <= a.dmg[0][0] <= 10.3
    a = Arena("mentalist", 3.5); a.sm.enter("ChargeAttack"); a.run(8); a.p = [5.0, 0.0]; a.run(4)
    assert not a.dmg  # pulled free before the slam


def test_v15_hidden_carries_you_off_without_damage():
    a = Arena("hidden", 4.0).run(40)
    assert not a.dmg and a.sm.done and math.hypot(*a.p) > 25.0


def test_v15_gambit_wheel_shares():
    import collections
    out = collections.Counter()
    for s in range(400):
        a = Arena("gambit", 1.0, seed=s); a.sm.enter("RouletteEffect"); a.run(0.2)
        out[a.dmg[0][1] if a.dmg else 0.0] += 1
    assert 0.42 < out[50.0] / 400 < 0.58 and 0.18 < out[-25.0] / 400 < 0.32 and out[99.0] and out[-100.0]


def test_v15_headgrab_never_repeats_an_attack():
    a = Arena("headgrab", 1.0); a.sm.enter("GotoPlayer"); kinds = []
    for _ in range(300):
        a.run(0.1)
        if a.sm.state == "Attack" and a.sm.impulse is False and (not kinds or kinds[-1] != a.sm.kind): kinds.append(a.sm.kind)
    assert {0, 1, 2} <= set(kinds) and {d for _, d in a.dmg} == {5.0} and any(k[3] == 10.0 for k in a.knocks)


def test_v15_chef_flies_over_you_mid_jump():
    for x, hurt in ((4.0, False), (8.0, True)):  # lands about 8.7 m further on
        a = Arena("tumbler", x); a.sm.enter("Tumble"); a.run(4)
        assert bool(a.dmg) == hurt, (x, a.dmg)


def test_v15_bowtie_yell_only_pushes_in_front():
    a = Arena("bowtie", 6.0); a.sm.enter("Yell"); a.run(4)
    assert len(a.knocks) > 30 and a.knocks[0][1:] == (3.0, 10.0, 5.0) and not a.dmg
    b = Arena("bowtie", 6.0); b.sm.enter("Yell"); b.run(0.1); b.p = [0.0, 6.0]; n = len(b.knocks); b.run(0.8)
    assert len(b.knocks) == n  # it turns slowly, so stepping aside works


def test_v15_loom_slap_can_be_dodged():
    a = Arena("loom", 2.0); a.sm.enter("Follow"); a.run(3)
    assert 100.0 in [d for _, d in a.dmg]
    b = Arena("loom", 2.0); b.sm.enter("Follow"); b.run(3, until="Slap"); b.p[1] += 1.5; b.run(0.3)
    assert not b.dmg and b.knocks[-1][3] == 25.0  # only the shock wave


def test_v15_birthday_boy_hunts_after_a_balloon():
    a = Arena("birthday", 9.0).run(60)
    assert not a.dmg and 2 <= len(a.sm.balloons)
    a.p = list(a.sm.balloons[0]); a.run(12)
    assert a.dmg and a.dmg[0][1] == 10.0


def test_v15_heart_hugger_pull_takes_about_7_s():
    for x in (4.0, 8.0):
        a = Arena("heart", x); a.sm.enter("LureStart"); a.run(20, until="Chomp")
        assert 5.5 <= a.t <= 9.0, (x, a.t)
        a.run(1.3); assert a.dmg[0][1] == 30.0
    assert not Arena("heart", 16.0).run(4).knocks  # out of sight and out of gas range


def test_v15_bella_rings_three_times_before_attacking():
    def path(step_aside):
        a = Arena("bella", 0.0, 6.0); a.sm.enter("Investigate"); a.sm.goal = (0.0, 30.0)
        a.run(20, until="BellRing")
        if step_aside: a.p = [6.0, 0.0]
        return a.run(14)
    a = path(False); i = a.states.index("BellRing")
    assert a.states[i:i + 5] == ["BellRing", "BellRing2", "BellRing3", "AttackTell", "Attack"]
    assert a.dmg and a.dmg[0][1] == 5.0 and not path(True).dmg


def test_v15_elsa_needs_15_s_of_chasing():
    a = Arena("elsa", 5.0).run(40, until="GoToPlayerBig")
    assert not a.dmg and a.t >= 15.0 + 4.1
    a.run(1); assert a.dmg[0][1] == 5.0 and a.knocks[0][3] == 25.0 and a.sm.heavy
    a.run(12); assert not a.sm.heavy


def test_v15_oogly_dives_and_wrestles():
    a = Arena("oogly", 10.0).run(4, until="WrestlePlayer")
    assert a.states[-3:] == ["PlayerSpotted", "Dive", "WrestlePlayer"]
    a.run(7); assert 28.0 <= sum(d for _, d in a.dmg) <= 52.0


def test_v15_knocked_player_keeps_loot_and_cannot_act():
    snaps = []
    for sd in range(6): S.run_episode(sd, ["bowtie"], Prefer(0), snap_cb=snaps.append)
    k = [q for q in snaps if q["player"]["option"] == "KNOCKED"]
    assert k and all(q["player"]["crouching"] for q in k)
    pairs = [(a, b) for a, b in zip(snaps, snaps[1:]) if b["player"]["option"] == "KNOCKED" and a["player"]["carrying"] and b["t"] > a["t"]]
    assert pairs and all(b["player"]["carrying"] or b["haul"] > a["haul"] for a, b in pairs)
    assert 6.0 < max(q["player"]["speed"] for q in k) <= S.THROW_MAX + 0.1


def test_being_held_counts_as_one_knock_down():
    snaps = []
    for sd in range(8): S.run_episode(sd, S.SCENARIOS["gambit"], Prefer(0), snap_cb=snaps.append)
    down = sum(q["player"]["option"] == "KNOCKED" for q in snaps)
    falls = {(e["t"], round(e["x"], 1)) for q in snaps for e in q["events"] if e["kind"] == "knocked"}
    assert down > 20 and 0 < len(falls) < down / 5, (down, len(falls))


def test_v15_small_hits_leave_a_weak_player_alive():
    """PlayerHealth.Hurt savingGrace: up to 25 damage cannot kill between 6 and 20 hp."""
    hp = [p["hp"] for p, _ in play("headgrab", 0, seeds=range(12))]
    low = [(a, b) for a, b in zip(hp, hp[1:]) if 5 < a <= 20 and b < a]
    assert low and all(b >= 1 for _, b in low)


class FightFirst:
    """Takes the first allowed option of a wish list; walks on otherwise."""
    mask_version = 16
    def __init__(self, *want): self.want = want
    def choose(self, f, enemy, state, env, dist):
        mask = S.option_mask(enemy, state, env, dist)
        return next((o for o in self.want if mask[o]), 0), "t"


def _fight(scenario, *want, seeds=range(8), **kw):
    """Every event of the episodes plus their results."""
    events, results = {}, []
    for sd in seeds:
        snaps = []
        results.append(S.run_episode(sd, S.SCENARIOS[scenario], FightFirst(*want), snap_cb=snaps.append, **kw))
        for q in snaps:
            for x in q["events"]: events[(sd, x["t"], x["kind"], x.get("how"))] = x
    return list(events.values()), results


def test_v16_every_enemy_has_a_body():
    import repo_fight as F
    assert set(F.BODY) == set(S.ENEMIES) - {"unknown"}
    assert F.BODY["gnome"][1:3] == (20, 20) and F.BODY["elsa"][1] == 600


def test_v16_thrown_loot_damage_and_stun():
    import repo_fight as F
    assert F.throw_damage(2.0, 50, 1) == 30 and F.throw_damage(2.0, 50, 0.5) == 15  # Headman takes half
    assert F.throw_stuns(2.0, F.HEAVY) and not F.throw_stuns(1.5, F.HEAVY)
    assert not any(x["kind"] == "throw" for x in _fight("headgrab", S.SLAM, S.THROW_LOOT)[0])  # off since v18
    F.THROWING = True
    try: ev, res = _fight("headgrab", S.SLAM, S.THROW_LOOT)
    finally: F.THROWING = False
    assert any(x["kind"] == "throw" and x["hit"] for x in ev)
    assert any(x["kind"] == "hit" and x["how"] == "slam" and x["v"] == 25 for x in ev)
    assert any(r["kills"] for r in res)


def test_v16_slam_needs_a_stunned_enemy():
    ev, _ = _fight("headgrab", S.SLAM)
    assert not any(x["kind"] == "hit" for x in ev)


def test_v16_weapons_use_ammo_and_kill():
    import repo_fight as F
    ev, res = _fight("bangers", S.WEAPON, seeds=range(16))
    used = {x["how"] for x in ev if x["kind"] in ("shot", "swing")}
    assert used and used <= set(F.WEAPONS)
    assert any(r["kills"] for r in res) and {r["weapon"] for r in res} >= {None}


def test_v16_older_policies_never_fight():
    env = {"can": set(range(5, len(S.OPTIONS))), "cover_available": True, "los": True}
    enemy = {"type": "headman", "alerted": True, "state": "Chase"}
    state = [0, 0, 0, 100, True, 1, False, False, 2, 1]
    assert any(S.option_mask(enemy, state, env, 3.0)[11:])
    assert not any(S.option_mask(enemy, state, env, 3.0, 14)[11:])
    assert not any(S.option_mask(enemy, state, env, 3.0, 12)[5:])


def test_v16_robe_look_under_does_50_and_knocks_over():
    sm = S.RX.RobeSM(random.Random(1)); sm.enter("LookUnderAttack"); knocks = []; dmg = 0
    ctx = {"px": 1.0, "pz": 0.0, "pos": (0.0, 0.0), "player_crouch": 2, "player_crawl": True, "player_visible": True, "dist": 1.0,
           "carrying": False, "facing": 1.0, "on_screen": True, "culled": False, "knock": lambda *a: knocks.append(a)}
    for _ in range(6): dmg += sm.update(0.1, ctx) or 0
    assert dmg == 50 and knocks[0][0] == 2.0


def test_v18_rounds_do_not_depend_on_the_number_of_helpers():
    p = T.RLPolicy(); jobs = [("trudge", 32), ("huntsman", 64), ("loom", 96)]; was = T.EVAL_WORKERS
    try:
        out = []
        for T.EVAL_WORKERS in (1, 3): out.append(T.collect(p, jobs, 7))
    finally:
        T.EVAL_WORKERS = was
    (rows1, r1), (rows3, r3) = out
    assert r1 == r3 and len(rows1) == len(rows3) > 0 and all(a[3:5] == b[3:5] for a, b in zip(rows1, rows3))


def test_v18_orbs_break():
    """A hard knock costs durable loot a tenth of its value and an orb all of it."""
    import repo_fight as F
    for tier, n in ((1, "Small"), (2, "Medium"), (3, "Big")):
        for worth in F.ORB[tier]:
            mass, frag, dur = F.loot_body(F.orb_name(worth))
            assert F.orb_name(worth) == f"{n} enemy orb" and (frag, dur) == (100, 0) and mass <= 1.0
    assert F.break_loss(0) == 1.0 and abs(F.break_loss(100) - 0.1) < 1e-9 and abs(F.break_loss(80, 0.1) - 0.28) < 1e-9
    assert all(len(v) == 3 for v in F._LOOT.values())


if __name__ == "__main__":
    import traceback
    shard, shards = map(int, (sys.argv[1] if len(sys.argv) > 1 else "0/1").split("/"))  # "1/4" runs every fourth test
    tests = [(n, f) for n, f in globals().items() if n.startswith("test_")]
    failed = 0
    for name, fn in tests[shard::shards]:
        try:
            fn(); print("ok", name)
        except Exception:
            failed += 1; traceback.print_exc(); print("FAILED", name)
    print(f"{failed} failed")
    sys.exit(bool(failed))
