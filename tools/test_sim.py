#!/usr/bin/env python3
"""Sanity checks for the lab. Run: python tools/test_sim.py"""
import json, math, random, subprocess, sys, tempfile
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
        dropped = regrabbed = False

        def choose(self, f, e, state, env, dist):
            self.regrabbed |= self.dropped and env["loot_dist"] is None and state[4]
            if not self.dropped:
                self.dropped = True
                return 3, "drop"
            return 0, "go"
    ok = 0
    for seed in range(60):
        p = DropOnce()
        r = S.run_episode(seed, S.SCENARIOS["trudge"], p, use_veto=False, max_t=120.0)
        ok += p.regrabbed and r["delivered"] == r["loot_value"]
    print(f"   {ok}/60 episodes recovered and delivered dropped loot")
    assert ok >= 8


def test_v7_speed_is_not_stale_while_crouching():
    class Hold:
        def choose(self, f, e, state, env, dist):
            return 1, "hold"
    found = False
    for seed in range(25):
        p = Hold()
        crouch_speeds = []
        def snap(d):
            pl = d.get("player") or {}
            if pl.get("crouching"):
                crouch_speeds.append(float(pl.get("speed") or 0.0))
        S.run_episode(seed, S.SCENARIOS["trudge"], p, use_veto=False, max_t=30.0, snap_cb=snap)
        if crouch_speeds:
            found = True
            assert max(crouch_speeds) < 1e-6, max(crouch_speeds)
            break
    assert found, "no crouching ticks observed to verify speed reset"


def test_v6_starts_at_real_valuables_far_from_extraction():
    m, _meta = S.load_latest_real_map()
    starts = getattr(m, "real_loot_starts", [])
    if not starts:
        print("   synthetic map (no real valuables): skipping v6 start-location check")
        return
    assert len(starts) >= 10, len(starts)
    assert all(18.0 <= st["path_m"] <= 75.0 for st in starts)
    p = T.RLPolicy(); p.sample_mode = False
    seen_starts, seen_values = set(), set()
    for seed in range(15):
        r = S.run_episode(seed, S.SCENARIOS["trudge"], p, use_veto=False, max_t=75.0)
        assert r["start_dist"] >= 18.0
        assert r["loot_value"] >= 500.0
        seen_starts.add(tuple(r["start"]))
        seen_values.add(r["loot_value"])
    print(f"   {len(starts)} real valuable starts; {len(seen_starts)} distinct starts / {len(seen_values)} values in 15 seeds")
    assert len(seen_starts) >= 3 and len(seen_values) >= 3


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


def test_cover_chatter_regression_snatcher():
    p = T.RLPolicy(); p.sample_mode = False
    snaps = []
    def snap(d):
        pl = d["player"]; snaps.append((pl["x"], pl["z"], pl["option"]))
    r = S.run_episode(704000, S.SCENARIOS["snatcher"], p, use_veto=False, max_t=75.0, snap_cb=snap)
    path = sum(math.hypot(snaps[j][0] - snaps[j - 1][0], snaps[j][1] - snaps[j - 1][1]) for j in range(1, len(snaps)))
    assert r["delivered"] > 0 and r["alive"], (r["t"], r["reward"])
    assert path < 100.0, f"oscillation path {path:.1f}m"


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
                 "shadow_child", "peeper", "elsa", "oogly"):
        engaged = False
        for seed in range(4):
            r = S.run_episode(seed * 97 + 11, S.SCENARIOS[scen], Go(), use_veto=False, max_t=90.0)
            if (not r["alive"]) or r["hp"] < 100.0 or r["delivered"] < r["loot_value"]:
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
    for seed in range(8):
        r = S.run_episode(seed * 97 + 11, S.SCENARIOS["rugrat"], Go(), use_veto=False, max_t=90.0)
        if r["alive"] and 0 < r["delivered"] < r["loot_value"] - 1.0:
            damaged = True
            break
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
        S.run_episode(5, ["trudge"], Always(0), use_veto=False, max_t=5.0)
        walk = len(heard); heard.clear()
        S.run_episode(5, ["trudge"], Always(1), use_veto=False, max_t=5.0)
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
    sneak = [p for p, _ in play("headman", S.SNEAK, 0) if p["option"] == "SNEAK" and not p["sprinting"]]  # runs off the extraction pad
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
    old = T.RLPolicy(path=path); new = T.RLPolicy(path=path); new.seed_new_options()
    e = {"type": "headman", "x": 13.0, "z": 10.0, "alerted": True, "aiming": False, "investigating": False}
    state = [10.0, 10.0, 0.0, 100.0, 1.0, 1000.0, 0.0, 0.0, 1.0, 1.0]
    env = {"cover_available": True, "los": True, "can": set(range(5, 11))}
    assert not any(S.option_mask(e, state, env, 3.0, 13)[5:])
    mask = np.ones(len(S.OPTIONS), bool)
    for x in np.random.default_rng(0).normal(size=(200, S.N_FEATURES)):
        a, b = old._probs(x, mask)[1], new._probs(x, mask)[1]
        assert a.argmax() == b.argmax() and a[5:].max() == 0.0 and b[5:].min() > 0.0


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)
