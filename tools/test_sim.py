#!/usr/bin/env python3
"""Sanity checks for the lab. Run: python tools/test_sim.py"""
import json, math, subprocess, sys, tempfile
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
    assert np.allclose(old, p._net((f - p.mean) / p.std, p.params())[1], atol=1e-5)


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
    x = np.zeros(S.N_FEATURES); m = np.ones(5, bool)
    p.ep_steps = [(x, x, m, 0, 0.0, 0.0, phi) for phi in (0.5, 1.3, 0.9)]
    assert np.allclose([row[6] for row in p.finish_episode(2.0)], [1.1, 0.7, 1.5])


def test_ppo_gradient_matches_finite_difference():
    rng = np.random.default_rng(0)
    p = T.RLPolicy(temperature=3.0, entropy=0.05, clip=1e9)
    X = rng.normal(size=(6, S.N_FEATURES)); a = np.array([0, 1, 2, 3, 0, 2])
    mask = np.ones((6, 5), bool); mask[:, 4] = False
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


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)
