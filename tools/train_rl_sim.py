#!/usr/bin/env python3
"""Reinforcement-learning loop for RepoBot's option policy in the 2D lab.

- Starts from data/decision_policy.json (behaviour-cloning MLP 28->32->5).
- Samples options from the masked softmax (only options that pass the lab's
  mechanics safety mask), runs real-map episodes, and updates the MLP with
  masked PPO + GAE + a value net + entropy bonus + anchor to the start policy.
- Saves resumable checkpoints and periodic evaluation to data/rl_runs/<run>/.
- NEVER overwrites the live decision_policy.json; candidate policy + report are
  written separately so it can be reviewed and promoted only after validation.

Run:
  .venv/bin/python tools/train_rl_sim.py --run-dir data/rl_runs/run1 --forever
  .venv/bin/python tools/train_rl_sim.py --run-dir data/rl_runs/run1 --batches 50
"""
from __future__ import annotations
import argparse, datetime as dt, json, math, multiprocessing as mp, os, random, sys, time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import sim_repo as S

INIT_POLICY = ROOT / "data" / "decision_policy.json"
OPTIONS = S.OPTIONS
EVAL_VERSION = 18  # v18: no throwing, orbs and weak loot break; warm-start from v17 retrained without throwing


def scenario_weights():
    """Training sample weights: focus compute on the hard/real-map rosters."""
    w = {}
    for name in S.SCENARIOS:
        if name == "level_5":
            w[name] = 4.0  # the real thing: three random enemies
        elif name in ("hard_mix", "hard_mix_v10", "hard_mix_v15", "actual_map_roster"):
            w[name] = 2.2
        elif name in ("cleanup", "snatcher", "gnomes", "reaper", "tick", "rugrat"):
            w[name] = 1.6
        elif name == "mixed":
            w[name] = 1.5
        elif name in ("animal", "spewer", "peeper", "virus", "hidden", "bella", "chef", "birthday"):
            w[name] = 0.8
        else:
            w[name] = 1.0
    return w


_EVAL_JOB = None
EVAL_WORKERS = int(os.environ.get("RL_EVAL_WORKERS", "3"))


def _eval_scenario(idx):
    policy, episodes, seed_base = _EVAL_JOB
    scen = list(S.SCENARIOS.values())[idx]
    return [S.run_episode(seed_base + i * 131 + 37 * idx, scen, policy, use_veto=False, max_t=S.DEFAULT_MAX_T) for i in range(episodes)]


def _rollout(job):
    """One training round in a helper process: its PPO rows and its reward."""
    policy, seed0 = _EVAL_JOB; sc, seed = job
    policy.rng = np.random.default_rng((seed0, seed)); policy.ep_steps = []
    reward = float(S.run_episode(seed, S.SCENARIOS[sc], policy, use_veto=False, max_t=S.DEFAULT_MAX_T)["reward"])
    return policy.finish_episode(reward), reward


def collect(policy, jobs, seed0):
    """Play the rounds (scenario, seed) in forked helpers. Every round draws from its own random
    stream, so the result does not depend on how many helpers there are."""
    global _EVAL_JOB
    _EVAL_JOB = (policy, seed0)
    for m in S.MULTI_MAPS:  # work the maps out once here, not again in every helper
        m.extract_dist(0.0, 0.0); m.flat_walls()
    with mp.get_context("fork").Pool(EVAL_WORKERS, os.nice, (10,)) as pool:
        played = pool.map(_rollout, jobs, chunksize=2)
    return [row for rows, _r in played for row in rows], [r for _rows, r in played]


def eval_fixed_policy(policy, episodes=20, seed_base=9100, map_dir=None):
    """Deterministic fixed-seed eval, optionally on a map-dump directory.

    Restores sim_repo's map globals exactly so a held-out-map test eval never
    leaks into training map selection.
    """
    old_multi = S.MULTI_MAPS
    old_primary = (S.REAL_MAP, S.REAL_META, S.REAL_MAP_LOADED)
    old_init = S._MULTI_MAPS_INIT
    if map_dir is not None:
        S.set_multi_maps_dir(str(map_dir))
    out = {}
    try:
        global _EVAL_JOB
        _EVAL_JOB = (policy, max(1, episodes), seed_base)
        # Forked helpers inherit the policy and the map set above; low priority, the server hosts other sites.
        with mp.get_context("fork").Pool(EVAL_WORKERS, os.nice, (10,)) as pool:
            rounds = pool.map(_eval_scenario, range(len(S.SCENARIOS)), chunksize=1)
        for name, rs in zip(S.SCENARIOS, rounds):
            out[name] = {
                "survival": round(sum(1 for r in rs if r["alive"]) / len(rs), 3),
                "delivered": round(sum(1 for r in rs if r["delivered"] > 0) / len(rs), 3),
                "reward": round(sum(float(r["reward"]) for r in rs) / len(rs), 3),
                "avg_hp": round(sum(float(r.get("hp", 0)) for r in rs) / len(rs), 1),
                "n": len(rs),
            }
    finally:
        if map_dir is not None:
            S.MULTI_MAPS = old_multi
            S.REAL_MAP, S.REAL_META, S.REAL_MAP_LOADED = old_primary
            S._MULTI_MAPS_INIT = old_init
    mean = sum(v["reward"] for v in out.values()) / max(1, len(out))
    return mean, out


class RLPolicy:
    mask_version = S.MASK_VERSION  # replaying an older policy's log: set to S.policy_mask_version(path)

    def __init__(self, path=INIT_POLICY, seed=0, lr=1e-3, anchor=2e-3, entropy=0.01, temperature=1.0,
                 gamma=0.99, lam=0.95, clip=0.2, epochs=4, minibatch=512, target_kl=0.02):
        self.mean, self.std, self.W1, self.b1, self.W2, self.b2 = S.load_policy_arrays(path, np.float64)
        # The BC net is saturated (some allowed options have p ~ 0). Dividing its
        # logits keeps every argmax but lets PPO sample all allowed options.
        self.W2 = self.W2 / temperature; self.b2 = self.b2 / temperature
        self.init = [p.copy() for p in self.params()]
        self.lr = lr; self.anchor = anchor; self.entropy = entropy
        self.gamma = gamma; self.lam = lam; self.clip = clip
        self.epochs = epochs; self.minibatch = minibatch; self.target_kl = target_kl
        self.rng = np.random.default_rng(seed)
        nv = len(self.mean) + 2  # the critic also sees potential and episode time
        self.V = [self.rng.normal(0, 1 / math.sqrt(nv), (nv, 32)), np.zeros(32), np.zeros((32, 1)), np.zeros(1)]
        self.ep_steps = []          # (x, critic_x, mask, action, log-prob, value, potential)
        self.sample_mode = True

    def seed_new_options(self, known, offset=2.0):
        """Warm start from a policy that knows the first `known` options: each newer one
        starts as a rarer copy of its nearest old option, so sampling tries it where that
        one is used and the greedy policy still acts as before."""
        for new, old in ((S.SNEAK, 0), (S.SPRINT, 0), (S.HIDE, 2), (S.SLIDE, 3), (S.JUMP, 3), (S.TUMBLE, 3),
                         (S.THROW_LOOT, 3), (S.SLAM, 0), (S.WEAPON, 3)):
            if new >= known:
                self.W2[:, new] = self.W2[:, old]; self.b2[new] = self.b2[old] - offset
        self.init = [p.copy() for p in self.params()]

    def params(self):
        return [self.W1, self.b1, self.W2, self.b2]

    # ---- forward / sampling ----
    @staticmethod
    def _net(x, net):
        h = np.tanh(x @ net[0] + net[1])
        return h, h @ net[2] + net[3]

    @staticmethod
    def _backprop(x, h, g_out, net):
        gz = (g_out @ net[2].T) * (1.0 - h * h)
        return [x.T @ gz, gz.sum(0), h.T @ g_out, g_out.sum(0)]

    def _probs(self, x, mask):
        h, logits = self._net(x, self.params())
        short = logits.shape[-1] - np.shape(mask)[-1]  # masks logged before v16 have 5 or 11 options
        if short:
            mask = np.concatenate([mask, np.zeros((*np.shape(mask)[:-1], short), bool)], -1)
        z = np.where(mask, logits, -1e9)
        p = np.exp(z - z.max(-1, keepdims=True))
        return h, p / p.sum(-1, keepdims=True)

    def _mask_for(self, enemy, state, env, dist):
        return np.array(S.option_mask(enemy, state, env, dist, self.mask_version), dtype=bool)

    def choose(self, f, enemy, state, env, dist):
        mask = self._mask_for(enemy, state, env, dist)
        if not mask.any():
            return 0, "rl_none"
        x = (np.asarray(f, dtype=np.float64) - self.mean) / self.std
        _h, p = self._probs(x, mask)
        if not self.sample_mode:
            return int(np.argmax(p)), "rl_policy"
        a = int(self.rng.choice(len(p), p=p))
        cx = np.append(x, (env["potential"], env["t"] / 60.0))
        self.ep_steps.append((x, cx, mask, a, math.log(p[a]), float(self._net(cx, self.V)[1][0]), env["potential"]))
        return a, "rl_policy"

    # ---- PPO ----
    def finish_episode(self, final_reward):
        """Turn the recorded episode into PPO rows (GAE over shaped rewards)."""
        steps, self.ep_steps = self.ep_steps, []
        rows = []; adv = 0.0; next_v = 0.0; next_phi = 0.0; r = final_reward  # Phi(terminal) = 0
        for x, cx, mask, a, logp, v, phi in reversed(steps):
            delta = r + self.gamma * next_phi - phi + self.gamma * next_v - v
            adv = delta + self.gamma * self.lam * adv
            rows.append((x, cx, mask, a, logp, adv, adv + v))
            next_v = v; next_phi = phi; r = 0.0
        return rows

    def ppo_grads(self, X, mask, a, logp0, adv):
        """Ascent gradient of clipped surrogate + entropy, and the new log-probs."""
        n = len(a); rows = np.arange(n)
        h, p = self._probs(X, mask)
        logp = np.log(np.maximum(p[rows, a], 1e-300))
        ratio = np.exp(logp - logp0)
        clipped = ((adv > 0) & (ratio > 1 + self.clip)) | ((adv < 0) & (ratio < 1 - self.clip))
        onehot = np.zeros_like(p); onehot[rows, a] = 1.0
        g = np.where(clipped, 0.0, ratio * adv)[:, None] * (onehot - p)
        lp = np.log(np.maximum(p, 1e-300))
        g -= self.entropy * p * (lp - (p * lp).sum(1, keepdims=True))
        return self._backprop(X, h, g / n, self.params()), logp

    def update(self, rows, opt):
        X, CX, mask, a, logp0, adv, ret = (np.array(c) for c in zip(*rows))
        multi = mask.sum(1) > 1  # forced options teach only the critic
        if multi.any():
            adv = (adv - adv[multi].mean()) / (adv[multi].std() + 1e-8)
        stop_pi = False; kl = 0.0
        for _ in range(self.epochs):
            order = self.rng.permutation(len(a))
            for k in range(0, len(a), self.minibatch):
                idx = order[k:k + self.minibatch]
                h, v = self._net(CX[idx], self.V)
                self._adam(self.V, self._backprop(CX[idx], h, (ret[idx, None] - v) / len(idx), self.V), opt, "v")
                pi = idx[multi[idx]]
                if stop_pi or len(pi) == 0:
                    continue
                g, logp = self.ppo_grads(X[pi], mask[pi], a[pi], logp0[pi], adv[pi])
                lr = np.exp(logp - logp0[pi])
                kl = float((lr - 1 - np.log(lr)).mean())
                if kl > 1.5 * self.target_kl:
                    stop_pi = True
                    continue
                g = [gi + self.anchor * (i0 - p) for gi, i0, p in zip(g, self.init, self.params())]
                self._adam(self.params(), g, opt, "p")
        return kl

    def _adam(self, params, grads, opt, key):
        norm = math.sqrt(sum(float((g * g).sum()) for g in grads))
        scale = min(1.0, 0.5 / (norm + 1e-8))
        t = opt[key + "_t"] = opt.get(key + "_t", 0) + 1
        for i, (param, g) in enumerate(zip(params, grads)):
            g = g * scale
            m = opt[f"{key}_m{i}"] = 0.9 * opt.get(f"{key}_m{i}", 0.0) + 0.1 * g
            v = opt[f"{key}_v{i}"] = 0.999 * opt.get(f"{key}_v{i}", 0.0) + 0.001 * g * g
            param += self.lr * (m / (1 - 0.9 ** t)) / (np.sqrt(v / (1 - 0.999 ** t)) + 1e-8)

    def deterministic_eval(self, episodes=20, seed_base=9100, map_dir=None):
        """Robust fixed-seed eval (same seeds for base/RL; optional map dir)."""
        self.sample_mode = False
        try:
            return eval_fixed_policy(self, episodes, seed_base, map_dir=map_dir)
        finally:
            self.sample_mode = True

    def to_doc(self, extra_metrics=None):
        return {
            "schema": "repo.decision_option_policy.v2",  # live C# only accepts .v1 / 28 features
            "feature_schema_version": S.FEATURE_SCHEMA_VERSION,
            "feature_count": S.N_FEATURES,
            "mask_version": S.MASK_VERSION,
            "created": dt.datetime.now().isoformat(timespec="seconds"),
            "options": OPTIONS,
            "features": S.FEATURE_NAMES,
            "hidden": int(self.b1.shape[0]),
            "activation": "tanh",
            "mean": [float(v) for v in self.mean],
            "std": [float(v) for v in self.std],
            "weights": {
                "W1": [[float(v) for v in row] for row in self.W1],
                "b1": [float(v) for v in self.b1],
                "W2": [[float(v) for v in row] for row in self.W2],
                "b2": [float(v) for v in self.b2],
            },
            "metrics": extra_metrics or {},
            "notes": "RL fine-tune from decision_policy.json in tools/train_rl_sim.py (candidate only, do not auto-promote).",
        }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", default=str(ROOT / "data" / "rl_runs" / "run1"))
    ap.add_argument("--init-policy", default=str(INIT_POLICY), help="starting policy weights (base BC baseline stays data/decision_policy.json)")
    ap.add_argument("--batches", type=int, default=0, help="0 = unlimited")
    ap.add_argument("--forever", action="store_true")
    ap.add_argument("--batch-episodes", type=int, default=32)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--anchor", type=float, default=2e-3)
    ap.add_argument("--entropy", type=float, default=0.01)
    ap.add_argument("--temperature", type=float, default=3.0, help="softens the BC start policy; argmax is unchanged")
    ap.add_argument("--rollback-delta", type=float, default=0.12)
    ap.add_argument("--eval-every", type=int, default=40)
    ap.add_argument("--eval-episodes", type=int, default=20)
    ap.add_argument("--test-every", type=int, default=5, help="run held-out test eval every N eval rounds (0=off)")
    ap.add_argument("--save-every", type=int, default=10)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--max-minutes", type=float, default=0.0)
    args = ap.parse_args()

    run = Path(args.run_dir)
    run.mkdir(parents=True, exist_ok=True)
    ckpt = run / "checkpoint.npz"
    policy = RLPolicy(path=args.init_policy, seed=args.seed, lr=args.lr, anchor=args.anchor, entropy=args.entropy, temperature=args.temperature)
    known = len(S.policy_options(S.policy_mask_version(args.init_policy)))
    if known < len(OPTIONS):
        policy.seed_new_options(known)
    opt_state = {}
    episodes_done = 0
    batch_idx = 0
    best_eval = -1e9
    if args.resume and ckpt.exists():
        try:
            z = np.load(ckpt, allow_pickle=True)
            ver = int(z["eval_version"][0]) if "eval_version" in z else 0
            if ver != EVAL_VERSION:
                print(f"checkpoint eval_version={ver} != {EVAL_VERSION}; starting fresh from BC policy", flush=True)
            else:
                policy.W1 = z["W1"]; policy.b1 = z["b1"]; policy.W2 = z["W2"]; policy.b2 = z["b2"]
                policy.V = [z[f"V{i}"] for i in range(4)]
                opt_state = {k[4:]: int(z[k]) if k.endswith("_t") else z[k] for k in z.files if k.startswith("opt_")}
                episodes_done = int(z["episodes_done"][0]); batch_idx = int(z["batch_idx"][0])
                best_eval = float(z["best_eval"][0])
                print(f"resumed checkpoint: episodes={episodes_done} batches={batch_idx} best_eval={best_eval:+.3f}", flush=True)
        except Exception as ex:
            print("resume failed, starting fresh:", ex, flush=True)
    real, meta = S.load_latest_real_map()
    scenarios = list(S.SCENARIOS)
    weights = scenario_weights()
    weight_vals = [weights[sc] for sc in scenarios]
    # keep a working copy of the starting BC policy for comparison (same robust eval)
    try:
        base_mean, base_eval = RLPolicy(path=INIT_POLICY).deterministic_eval(args.eval_episodes)
    except Exception as ex:
        print('base eval failed:', ex, flush=True)
        base_mean, base_eval = 0.0, {}
    try:
        rules_mean, rules_eval = eval_fixed_policy(S.RulesPolicy(), args.eval_episodes)
    except Exception as ex:
        print('rules eval failed:', ex, flush=True)
        rules_mean, rules_eval = 0.0, {}
    eval_guard = max(0.05, 1.5 * math.sqrt(0.25 / max(1, args.eval_episodes)))

    def survival_guard_ok(ev):
        """Gate-aware best-checkpoint guard: no scenario survival may fall more
        than 1.5 SE (n episodes/scenario) below BC or Rules on the same seeds."""
        if not base_eval or not rules_eval:
            return True, None
        worst = 0.0; worst_sc = None
        for sc, row in ev.items():
            floor = max(base_eval.get(sc, {}).get("survival", 0.0),
                        rules_eval.get(sc, {}).get("survival", 0.0)) - eval_guard
            diff = row.get("survival", 0.0) - floor
            if diff < worst:
                worst = diff; worst_sc = sc
        return worst >= -1e-9, worst_sc
    rng = random.Random(args.seed + 17)
    started = time.time()
    last_status = 0.0
    last_eval_mean = None
    last_eval = None
    last_test_eval_mean = None
    last_test_eval = None
    eval_history = []
    try:
        _prev = json.loads((run / "status.json").read_text())
        if isinstance(_prev.get("eval_history"), list):
            eval_history = _prev["eval_history"][-30:]
    except Exception:
        eval_history = []
    train_reward_ema = 0.0
    best_params = None
    best_eval_obj = None
    init_eval_mean, init_eval = policy.deterministic_eval(args.eval_episodes)
    if best_eval < -1e8 and init_eval_mean > best_eval:
        best_eval = init_eval_mean
        best_eval_obj = init_eval
        best_params = (policy.W1.copy(), policy.b1.copy(), policy.W2.copy(), policy.b2.copy())
        (run / "best_policy.json").write_text(json.dumps(policy.to_doc({
            "episodes": episodes_done, "eval_mean": round(init_eval_mean, 4),
            "base_eval_mean": round(base_mean, 4), "eval_version": EVAL_VERSION,
            "eval_episodes": args.eval_episodes, "eval": init_eval})))
    elif best_eval > -1e8:
        try:
            bdoc = json.loads((run / "best_policy.json").read_text())
            bz = bdoc["weights"]
            best_params = (np.array(bz["W1"]), np.array(bz["b1"]), np.array(bz["W2"]), np.array(bz["b2"]))
            best_eval_obj = bdoc.get("metrics", {}).get("eval")
        except Exception:
            best_params = None

    def save():
        nonlocal best_eval
        doc = policy.to_doc({"episodes": episodes_done,
                             "eval_mean": round(last_eval_mean if last_eval_mean is not None else init_eval_mean, 4),
                             "base_eval_mean": round(base_mean, 4), "best_eval_mean": round(best_eval, 4),
                             "test_eval_mean": round(last_test_eval_mean, 4) if last_test_eval_mean is not None else None,
                             "eval_version": EVAL_VERSION, "eval_episodes": args.eval_episodes})
        (run / "latest_policy.json").write_text(json.dumps(doc))
        (run / "latest_policy.md").write_text(
            f"# RL candidate policy ({run.name})\n\n"
            f"- episodes: {episodes_done} (batches {batch_idx})\n"
            f"- eval episodes/scenario: {args.eval_episodes}\n"
            f"- base BC eval mean reward: {base_mean:+.3f}\n"
            f"- start-of-RL eval mean reward: {init_eval_mean:+.3f}\n"
            f"- last eval mean reward: {last_eval_mean:+.3f}\n" if last_eval_mean is not None else
            f"# RL candidate policy ({run.name})\n\n- episodes: {episodes_done} (batches {batch_idx})\n"
            f"- base BC eval mean reward: {base_mean:+.3f}\n- start-of-RL eval mean reward: {init_eval_mean:+.3f}\n")
        (run / "latest_policy.md").write_text((run / "latest_policy.md").read_text() +
            f"- best eval mean reward: {best_eval:+.3f}\n\n"
            f"Candidate only — live `data/decision_policy.json` is untouched.\n")
        zargs = dict(W1=policy.W1, b1=policy.b1, W2=policy.W2, b2=policy.b2,
                     episodes_done=np.array([episodes_done]), batch_idx=np.array([batch_idx]),
                     best_eval=np.array([best_eval]), eval_version=np.array([EVAL_VERSION]))
        zargs.update({f"V{i}": p for i, p in enumerate(policy.V)})
        zargs.update({f"opt_{k}": v for k, v in opt_state.items()})
        np.savez(ckpt, **zargs)
        status = {"updated": dt.datetime.now().isoformat(timespec="seconds"), "run": str(run),
                  "episodes": episodes_done, "batches": batch_idx,
                  "elapsed_s": round(time.time() - started, 1),
                  "eval_version": EVAL_VERSION, "eval_episodes": args.eval_episodes,
                  "init_policy": str(args.init_policy),
                  "base_eval_mean": round(base_mean, 4),
                  "rules_eval_mean": round(rules_mean, 4),
                  "rl_start_eval_mean": round(init_eval_mean, 4),
                  "best_eval_mean": round(best_eval, 4),
                  "last_eval_mean": round(last_eval_mean, 4) if last_eval_mean is not None else None,
                  "eval": last_eval,
                  "test_eval_mean": round(last_test_eval_mean, 4) if last_test_eval_mean is not None else None,
                  "test_eval": last_test_eval,
                  "eval_history": eval_history[-30:],
                  "eval_seed_base": 9100, "test_seed_base": 500000,
                  "test_eval_maps": "eval_maps (5 held-out dumps)" if (ROOT / "eval_maps").exists() else "held-out seeds (train maps)",
                  "eval_guard_drop": round(eval_guard, 3),
                  "train_reward_ema": round(train_reward_ema, 4),
                  "scenario_weights": weights,
                  "base_eval": base_eval,
                  "rules_eval": rules_eval,
                  "real_map": meta.get("source") if real is not None else "synthetic",
                  "multi_maps": len(S.MULTI_MAPS),
                  "enemy_types": len(S.ENEMIES),
                  "scenarios": scenarios}
        (run / "status.json").write_text(json.dumps(status, indent=2))
        (ROOT / "data" / "rl_status.json").write_text(json.dumps(status, indent=2))

    save()
    print(f"RL run {run} real_map={meta.get('level', 'synthetic')} base_eval={base_mean:+.3f} rules_eval={rules_mean:+.3f} start_eval={init_eval_mean:+.3f}", flush=True)
    deadline = started + args.max_minutes * 60.0 if args.max_minutes > 0 else None
    while True:
        if args.batches and batch_idx >= args.batches: break
        if deadline and time.time() >= deadline: break
        jobs = [(sc, args.seed * 1000000 + (episodes_done + ei) * 32) for ei, sc in
                enumerate(rng.choices(scenarios, weights=weight_vals, k=args.batch_episodes))]
        rows, batch_rewards = collect(policy, jobs, args.seed)
        episodes_done += len(jobs)
        kl = policy.update(rows, opt_state) if rows else 0.0
        train_reward_ema = 0.9 * train_reward_ema + 0.1 * float(np.mean(batch_rewards))
        batch_idx += 1
        if batch_idx % 5 == 0 or batch_idx == 1:
            print(f"batch {batch_idx} eps {episodes_done} mean_r={np.mean(batch_rewards):+.3f} steps={len(rows)} kl={kl:.4f} elapsed={time.time()-started:.1f}s", flush=True)
        if batch_idx % args.eval_every == 0:
            ev_mean, ev = policy.deterministic_eval(args.eval_episodes)
            last_eval_mean, last_eval = ev_mean, ev
            guard_ok, guard_sc = survival_guard_ok(ev)
            if ev_mean > best_eval and guard_ok:
                best_eval = ev_mean
                best_eval_obj = ev
                best_params = (policy.W1.copy(), policy.b1.copy(), policy.W2.copy(), policy.b2.copy())
                doc = policy.to_doc({"episodes": episodes_done, "eval_mean": round(ev_mean, 4),
                                     "base_eval_mean": round(base_mean, 4),
                                     "rules_eval_mean": round(rules_mean, 4),
                                     "eval_version": EVAL_VERSION,
                                     "eval_episodes": args.eval_episodes, "eval": ev})
                (run / "best_policy.json").write_text(json.dumps(doc))
            elif ev_mean > best_eval and not guard_ok:
                print(f"GUARD batch {batch_idx} eval={ev_mean:+.3f} skipped as best: scenario survival below BC/Rules floor ({guard_sc})", flush=True)
            elif best_params is not None and ev_mean < best_eval - args.rollback_delta:
                # Training noise can collapse a good policy; revert to the best
                # held-out checkpoint and keep climbing from there (overnight safety).
                policy.W1[:] = best_params[0]; policy.b1[:] = best_params[1]
                policy.W2[:] = best_params[2]; policy.b2[:] = best_params[3]
                opt_state.clear()
                # Current policy is now the best checkpoint again; keep status accurate.
                last_eval_mean = best_eval
                if best_eval_obj is not None:
                    last_eval = best_eval_obj
                print(f"ROLLBACK batch {batch_idx} eval={ev_mean:+.3f} < best {best_eval:+.3f} - {args.rollback_delta:.2f}; reverted to best", flush=True)
            print(f"EVAL batch {batch_idx} mean={ev_mean:+.3f} (base {base_mean:+.3f}, best {best_eval:+.3f}) eps={episodes_done}", flush=True)
            eval_history.append({"batch": batch_idx, "episodes": episodes_done,
                                 "ts": dt.datetime.now().isoformat(timespec="seconds"),
                                 "val": round(ev_mean, 4), "test": None})
            if args.test_every > 0 and (batch_idx // max(1, args.eval_every)) % args.test_every == 0:
                held_dir = ROOT / "eval_maps" if (ROOT / "eval_maps").exists() else None
                tmean, tev = policy.deterministic_eval(args.eval_episodes, seed_base=500000, map_dir=held_dir)
                last_test_eval_mean, last_test_eval = tmean, tev
                eval_history[-1]["test"] = round(tmean, 4)
                print(f"TEST batch {batch_idx} mean={tmean:+.3f} (held-out dumps; not used for selection)", flush=True)
            save()
        elif batch_idx % args.save_every == 0:
            save()
        if args.forever or args.batches == 0:
            # persist status even between evals
            if time.time() - last_status > 30:
                last_status = time.time(); save()
    if batch_idx > 0:
        ev_mean, ev = policy.deterministic_eval(args.eval_episodes)
    else:
        ev_mean, ev = init_eval_mean, init_eval
    last_eval_mean, last_eval = ev_mean, ev
    guard_ok, _guard_sc = survival_guard_ok(ev)
    if ev_mean > best_eval and guard_ok:
        best_eval = ev_mean
        (run / "best_policy.json").write_text(json.dumps(policy.to_doc({"episodes": episodes_done, "eval_mean": round(ev_mean, 4), "base_eval_mean": round(base_mean, 4), "rules_eval_mean": round(rules_mean, 4), "eval_version": EVAL_VERSION, "eval_episodes": args.eval_episodes, "eval": ev})))
    save()
    print(f"DONE batches={batch_idx} episodes={episodes_done} eval={ev_mean:+.3f} base={base_mean:+.3f}", flush=True)


if __name__ == "__main__":
    main()
