#!/usr/bin/env python3
"""Reinforcement-learning loop for RepoBot's option policy in the 2D lab.

- Starts from data/decision_policy.json (behaviour-cloning MLP 28->32->5).
- Samples options from the masked softmax (only options that pass the same
  mechanics safety mask as the live bot), runs real-map episodes, and updates
  the MLP with REINFORCE + entropy bonus + anchor to the starting policy.
- Saves resumable checkpoints and periodic evaluation to data/rl_runs/<run>/.
- NEVER overwrites the live decision_policy.json; candidate policy + report are
  written separately so it can be reviewed and promoted only after validation.

Run:
  .venv/bin/python tools/train_rl_sim.py --run-dir data/rl_runs/run1 --forever
  .venv/bin/python tools/train_rl_sim.py --run-dir data/rl_runs/run1 --batches 50
"""
from __future__ import annotations
import argparse, datetime as dt, json, math, os, random, sys, time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import sim_repo as S

INIT_POLICY = ROOT / "data" / "decision_policy.json"
OPTIONS = ["CONTINUE", "CROUCH_FREEZE", "MOVE_TO_COVER", "FLEE", "GRAB_THROW"]
EVAL_VERSION = 4  # v4: randomized real-map enemy spawns/episode RNG + loot recovery


def scenario_weights():
    """Training sample weights: focus compute on the hard/real-map rosters."""
    w = {}
    for name in S.SCENARIOS:
        if name in ("hard_mix", "actual_map_roster"):
            w[name] = 2.2
        elif name in ("cleanup", "snatcher", "gnomes"):
            w[name] = 1.8
        elif name == "mixed":
            w[name] = 1.5
        else:
            w[name] = 1.0
    return w


class RLPolicy:
    def __init__(self, path=INIT_POLICY, seed=0, lr=3e-3, anchor=2e-3, entropy=0.01, epsilon=0.15):
        doc = json.loads(Path(path).read_text())
        self.feature_names = doc["features"]
        self.mean = np.array(doc["mean"], dtype=np.float64)
        self.std = np.array(doc["std"], dtype=np.float64); self.std[self.std < 1e-4] = 1.0
        w = doc["weights"]
        self.W1 = np.array(w["W1"], dtype=np.float64)
        self.b1 = np.array(w["b1"], dtype=np.float64)
        self.W2 = np.array(w["W2"], dtype=np.float64)
        self.b2 = np.array(w["b2"], dtype=np.float64)
        self.init = (self.W1.copy(), self.b1.copy(), self.W2.copy(), self.b2.copy())
        self.lr = lr; self.anchor = anchor; self.entropy = entropy; self.epsilon = epsilon
        # Feature 7 and 27 were constant/duplicated in the original BC data; the
        # 2D lab repurposes them for cover availability / LOS blocked.
        if len(self.feature_names) >= 28:
            self.feature_names = list(self.feature_names)
            self.feature_names[7] = "cover_available"
            self.feature_names[27] = "los_blocked"
        self.rng = np.random.default_rng(seed)
        self.ep_steps = []          # trajectory of decision steps for current episode
        self.sample_mode = True

    # ---- forward / sampling ----
    def _forward(self, f, mask=None):
        x = (np.asarray(f, dtype=np.float64) - self.mean) / self.std
        z1 = x @ self.W1 + self.b1
        h = np.tanh(z1)
        logits = h @ self.W2 + self.b2
        if mask is not None:
            logits = np.where(mask, logits, -1e9)
        z = logits - logits.max()
        p = np.exp(z); p = p / max(1e-12, p.sum())
        return x, h, p

    def _mask_for(self, enemy, state, env, dist):
        nm = enemy["type"]
        # exact same safety mask as sim veto(): an option is allowed only if
        # veto(option) would leave it unchanged.
        allowed = []
        for o in range(5):
            mapped, _why = S.veto(o, enemy, state, env, dist)
            allowed.append(mapped == o)
        return np.array(allowed, dtype=bool)

    def choose(self, f, enemy, state, env, dist):
        mask = self._mask_for(enemy, state, env, dist)
        x, h, p = self._forward(f, mask)
        allowed_idx = np.where(mask)[0]
        if len(allowed_idx) == 0:
            return 0, "rl_none"
        if self.sample_mode and len(allowed_idx) > 1:
            # Epsilon-uniform exploration over allowed actions. The BC policy is
            # saturated (some allowed options have p ~ 0), so without this the
            # RL sampler can never discover MOVE_TO_COVER for snatcher/cleanup.
            p = p.copy()
            if self.epsilon > 0.0:
                uni = mask.astype(np.float64) / max(1, int(mask.sum()))
                p = (1.0 - self.epsilon) * p + self.epsilon * uni
                p = p / max(1e-12, p.sum())
            a = int(self.rng.choice(len(p), p=p))
            self.ep_steps.append((x.copy(), h.copy(), p.copy(), a, mask.copy(), self._entropy(p)))
        else:
            a = int(np.argmax(p))
        return a, "rl_policy"

    @staticmethod
    def _entropy(p):
        q = p[p > 1e-12]
        return float(-(q * np.log(q)).sum())

    # ---- gradients ----
    def accumulate_grads(self, grads, adv):
        gW1, gb1, gW2, gb2 = grads
        for x, h, p, a, mask, ent in self.ep_steps:
            g_logits = -p * adv
            g_logits[a] += adv
            if self.entropy > 0:
                logp = np.where(p > 1e-12, np.log(np.maximum(p, 1e-12)), 0.0)
                g_logits += self.entropy * (-p * (logp + ent))
            # disallowed probs are zero anyway; ensure zero gradient on them
            g_logits = np.where(mask, g_logits, 0.0)
            gW2 += h[:, None] @ g_logits[None, :]
            gb2 += g_logits
            gh = g_logits @ self.W2.T
            gz = gh * (1.0 - h * h)
            gW1 += x[:, None] @ gz[None, :]
            gb1 += gz
        self.ep_steps = []

    def apply_grads(self, grads, n_steps, state):
        gW1, gb1, gW2, gb2 = grads
        norm = max(1, n_steps)
        params = (self.W1, self.b1, self.W2, self.b2)
        gs = (gW1 / norm, gb1 / norm, gW2 / norm, gb2 / norm)
        if "m" not in state:
            state["m"] = [np.zeros_like(p) for p in params]
            state["v"] = [np.zeros_like(p) for p in params]
            state["t"] = 0
        state["t"] += 1
        b1a, b2a, eps = 0.9, 0.999, 1e-8
        for i, (param, init, g) in enumerate(zip(params, self.init, gs)):
            # anchor toward initial BC weights (ascent direction init-param)
            g = g + self.anchor * (init - param)
            m = state["m"][i]; v = state["v"][i]
            m[:] = b1a * m + (1 - b1a) * g
            v[:] = b2a * v + (1 - b2a) * (g * g)
            mh = m / (1 - b1a ** state["t"]); vh = v / (1 - b2a ** state["t"])
            param += self.lr * mh / (np.sqrt(vh) + eps)
        # keep W2/b2 finite and not absurd
        np.clip(self.W1, -8, 8, out=self.W1); np.clip(self.W2, -8, 8, out=self.W2)
        np.clip(self.b1, -8, 8, out=self.b1); np.clip(self.b2, -8, 8, out=self.b2)

    def deterministic_eval(self, episodes=20, seed_base=9100):
        """Robust held-out deterministic eval (fixed seeds, same for base/RL)."""
        self.sample_mode = False
        out = {}
        try:
            for idx, (name, scen) in enumerate(S.SCENARIOS.items()):
                rs = []
                for i in range(max(1, episodes)):
                    r = S.run_episode(seed_base + i * 131 + 37 * idx, scen, self, use_veto=False, max_t=60.0)
                    rs.append(r)
                out[name] = {
                    "survival": round(sum(1 for r in rs if r["alive"]) / len(rs), 3),
                    "delivered": round(sum(1 for r in rs if r["delivered"] > 0) / len(rs), 3),
                    "reward": round(sum(float(r["reward"]) for r in rs) / len(rs), 3),
                    "avg_hp": round(sum(float(r.get("hp", 0)) for r in rs) / len(rs), 1),
                }
        finally:
            self.sample_mode = True
        mean = sum(v["reward"] for v in out.values()) / max(1, len(out))
        return mean, out

    def to_doc(self, extra_metrics=None):
        return {
            "schema": "repo.decision_option_policy.v1",
            "created": dt.datetime.now().isoformat(timespec="seconds"),
            "options": OPTIONS,
            "features": self.feature_names,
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


def task_reward(r):
    # Reward shaping now lives in sim_repo.run_episode (same scale for eval).
    return float(r["reward"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", default=str(ROOT / "data" / "rl_runs" / "run1"))
    ap.add_argument("--batches", type=int, default=0, help="0 = unlimited")
    ap.add_argument("--forever", action="store_true")
    ap.add_argument("--batch-episodes", type=int, default=32)
    ap.add_argument("--lr", type=float, default=3e-3)
    ap.add_argument("--anchor", type=float, default=2e-3)
    ap.add_argument("--entropy", type=float, default=0.01)
    ap.add_argument("--epsilon", type=float, default=0.15)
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
    policy = RLPolicy(seed=args.seed, lr=args.lr, anchor=args.anchor, entropy=args.entropy, epsilon=args.epsilon)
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
                if "m0" in z:
                    opt_state = {"m": [z[f"m{i}"] for i in range(4)],
                                 "v": [z[f"v{i}"] for i in range(4)], "t": int(z["opt_t"][0])}
                elif "m" in z:
                    opt_state = {"m": [z["m"][0], z["m"][1], z["m"][2], z["m"][3]],
                                 "v": [z["v"][0], z["v"][1], z["v"][2], z["v"][3]], "t": int(z["t"])}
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
    rng = random.Random(args.seed + 17)
    baselines = {sc: 0.0 for sc in scenarios}
    started = time.time()
    last_status = 0.0
    last_eval_mean = None
    last_eval = None
    last_test_eval_mean = None
    last_test_eval = None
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
        if "m" in opt_state:
            for i in range(4):
                zargs[f"m{i}"] = opt_state["m"][i]
                zargs[f"v{i}"] = opt_state["v"][i]
            zargs["opt_t"] = np.array([opt_state.get("t", 0)])
        np.savez(ckpt, **zargs)
        status = {"updated": dt.datetime.now().isoformat(timespec="seconds"), "run": str(run),
                  "episodes": episodes_done, "batches": batch_idx,
                  "elapsed_s": round(time.time() - started, 1),
                  "eval_version": EVAL_VERSION, "eval_episodes": args.eval_episodes,
                  "base_eval_mean": round(base_mean, 4),
                  "rl_start_eval_mean": round(init_eval_mean, 4),
                  "best_eval_mean": round(best_eval, 4),
                  "last_eval_mean": round(last_eval_mean, 4) if last_eval_mean is not None else None,
                  "eval": last_eval,
                  "test_eval_mean": round(last_test_eval_mean, 4) if last_test_eval_mean is not None else None,
                  "test_eval": last_test_eval,
                  "train_reward_ema": round(train_reward_ema, 4),
                  "scenario_weights": weights,
                  "base_eval": base_eval,
                  "real_map": meta.get("source") if real is not None else "synthetic",
                  "scenarios": scenarios}
        (run / "status.json").write_text(json.dumps(status, indent=2))
        (ROOT / "data" / "rl_status.json").write_text(json.dumps(status, indent=2))

    print(f"RL run {run} real_map={meta.get('level', 'synthetic')} base_eval={base_mean:+.3f} start_eval={init_eval_mean:+.3f}", flush=True)
    deadline = started + args.max_minutes * 60.0 if args.max_minutes > 0 else None
    while True:
        if args.batches and batch_idx >= args.batches: break
        if deadline and time.time() >= deadline: break
        grads = [np.zeros_like(policy.W1), np.zeros_like(policy.b1),
                 np.zeros_like(policy.W2), np.zeros_like(policy.b2)]
        advs = []
        batch_rewards = []
        step_count = 0
        for ei in range(args.batch_episodes):
            sc = rng.choices(scenarios, weights=weight_vals, k=1)[0]
            seed = args.seed * 1000000 + episodes_done * 31 + ei
            policy.ep_steps = []
            r = S.run_episode(seed, S.SCENARIOS[sc], policy, use_veto=False, max_t=60.0)
            rew = task_reward(r)
            base = baselines[sc]
            adv = rew - base
            baselines[sc] = base + 0.10 * (rew - base)
            adv = max(-4.0, min(4.0, adv / 0.75))
            if policy.ep_steps:
                step_count += len(policy.ep_steps)
                policy.accumulate_grads(grads, adv)
            advs.append(adv); batch_rewards.append(rew)
            episodes_done += 1
            policy.ep_steps = []
        if step_count > 0:
            policy.apply_grads(grads, step_count, opt_state)
        train_reward_ema = 0.9 * train_reward_ema + 0.1 * float(np.mean(batch_rewards))
        batch_idx += 1
        if batch_idx % 5 == 0 or batch_idx == 1:
            print(f"batch {batch_idx} eps {episodes_done} mean_r={np.mean(batch_rewards):+.3f} steps={step_count} elapsed={time.time()-started:.1f}s", flush=True)
        if batch_idx % args.eval_every == 0:
            ev_mean, ev = policy.deterministic_eval(args.eval_episodes)
            last_eval_mean, last_eval = ev_mean, ev
            if ev_mean > best_eval:
                best_eval = ev_mean
                best_eval_obj = ev
                best_params = (policy.W1.copy(), policy.b1.copy(), policy.W2.copy(), policy.b2.copy())
                doc = policy.to_doc({"episodes": episodes_done, "eval_mean": round(ev_mean, 4),
                                     "base_eval_mean": round(base_mean, 4), "eval_version": EVAL_VERSION,
                                     "eval_episodes": args.eval_episodes, "eval": ev})
                (run / "best_policy.json").write_text(json.dumps(doc))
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
            if args.test_every > 0 and (batch_idx // max(1, args.eval_every)) % args.test_every == 0:
                tmean, tev = policy.deterministic_eval(args.eval_episodes, seed_base=500000)
                last_test_eval_mean, last_test_eval = tmean, tev
                print(f"TEST batch {batch_idx} mean={tmean:+.3f} (held-out seeds; not used for selection)", flush=True)
            save()
        elif batch_idx % args.save_every == 0:
            save()
        if args.forever or args.batches == 0:
            # persist status even between evals
            if time.time() - last_status > 30:
                last_status = time.time(); save()
    ev_mean, ev = policy.deterministic_eval(args.eval_episodes)
    last_eval_mean, last_eval = ev_mean, ev
    if ev_mean > best_eval:
        best_eval = ev_mean
        (run / "best_policy.json").write_text(json.dumps(policy.to_doc({"episodes": episodes_done, "eval_mean": round(ev_mean, 4), "base_eval_mean": round(base_mean, 4), "eval_version": EVAL_VERSION, "eval_episodes": args.eval_episodes, "eval": ev})))
    save()
    print(f"DONE batches={batch_idx} episodes={episodes_done} eval={ev_mean:+.3f} base={base_mean:+.3f}", flush=True)


if __name__ == "__main__":
    main()
