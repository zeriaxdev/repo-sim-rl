#!/usr/bin/env python3
"""Checks for consultation #5 tooling (tools/live_parity.py)."""
from __future__ import annotations

import json
import sys
import tempfile
from argparse import Namespace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import live_parity as LP  # noqa: E402
import train_rl_sim as T  # noqa: E402
import sim_repo as S  # noqa: E402
import feature_parity_fixtures as FPF  # noqa: E402
import shadow_manifest as SM  # noqa: E402
import gate_eval as GE  # noqa: E402
import canary_gate as CG  # noqa: E402
import human_track_parity as HT  # noqa: E402
import shadow_sim as SS  # noqa: E402
import subprocess, shutil  # noqa: E402


def test_human_summary_and_sim_sample():
    episodes = [
        {"enemy": "Headman", "avg_speed": 1.0, "crouch_frac": 0.5, "sprint_frac": 0.1,
         "stop_frac": 0.2, "damaged": False, "dead": False, "duration": 4.0,
         "min_dist": 5.0, "timeline": [{"state": "Roaming", "dur": 2.0}, {"state": "Chase", "dur": 2.0}]},
        {"enemy": "Headman", "avg_speed": 2.0, "crouch_frac": 0.1, "sprint_frac": 0.3,
         "stop_frac": 0.0, "damaged": True, "dead": False, "duration": 6.0,
         "min_dist": 3.0, "timeline": [{"state": "Chase", "dur": 3.0}]},
        {"enemy": "Robe", "avg_speed": 1.5, "crouch_frac": 0.0, "sprint_frac": 0.0,
         "stop_frac": 0.0, "damaged": False, "dead": False, "duration": 3.0,
         "min_dist": 8.0, "timeline": []},
    ]
    h = LP.summarize_human(episodes, "Headman")
    assert h["episodes"] == 2 and h["damaged_rate"] == 0.5 and h["avg_speed"] == 1.5
    assert LP.summarize_human(episodes, "Gnome") is None
    p = T.RLPolicy(); p.sample_mode = False
    s = LP.simulate_scenario("headman", p, episodes=1, seed_base=9100)
    assert s["episodes"] == 1 and "avg_speed" in s and "alerted_frac" in s


def test_shadow_log_analysis():
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "shadow.jsonl"
        lines = [
            json.dumps({"enemy": "Headman", "live": "FLEE", "candidate": "FLEE"}),
            json.dumps({"enemy": "Headman", "live": "FLEE", "candidate": "MOVE_TO_COVER"}),
            json.dumps({"enemy": "Robe", "live": "CONTINUE", "candidate": "CONTINUE"}),
            json.dumps({"enemy": "Robe", "live": "FLEE", "candidate": "CONTINUE"}),
            json.dumps({"enemy": "Gnome", "live": 0, "candidate": 0}),
            "not-json",
            json.dumps({"enemy": "Headman", "live": "FLEE"}),
        ]
        p.write_text("\n".join(lines))
        sh = LP.analyze_shadow_log(p)
        assert sh["available"] and sh["total"] == 5
        assert sh["agreement_rate"] == 0.6 and sh["risky_continue"] == 1 and sh["malformed"] == 2
        assert sh["by_enemy"]["Headman"]["total"] == 2 and sh["by_enemy"]["Gnome"]["total"] == 1
    assert LP.analyze_shadow_log("/nonexistent/shadow.jsonl")["available"] is False


def test_schema_gate_detects_v2_mismatch():
    with tempfile.TemporaryDirectory() as td:
        cs = Path(td) / "NeuralDecision.cs"
        cs.write_text('public const int FeatureCount = 28;\nif (schema != "repo.decision_option_policy.v1") return;')
        v1 = Path(td) / "v1.json"
        v1.write_text(json.dumps({"schema": "repo.decision_option_policy.v1", "mean": [0.0] * 28}))
        ok = LP.check_schema(v1, cs)
        assert ok["accepted_by_live_cs"] is True and ok["cs_feature_count"] == 28
        v2 = Path(td) / "v2.json"
        v2.write_text(json.dumps({"schema": "repo.decision_option_policy.v2",
                                  "feature_schema_version": 2, "feature_count": 44,
                                  "mean": [0.0] * 44}))
        bad = LP.check_schema(v2, cs)
        assert bad["accepted_by_live_cs"] is False
        assert any("feature count" in r for r in bad["reasons"])
        assert any("schema" in r for r in bad["reasons"])


def test_gate_decision_thresholds():
    def row(surv, deliv, rew=1.0, n=1000):
        return {"survival": surv, "delivered": deliv, "reward": rew, "n": n}
    cand = {"a": row(0.9, 0.85, 1.7), "b": row(0.8, 0.75, 1.5)}
    bc = {"a": row(0.92, 0.6, 1.1), "b": row(0.78, 0.55, 1.0)}
    rules = {"a": row(0.8, 0.5, 0.9), "b": row(0.7, 0.5, 0.8)}
    g = LP.gate_decision(cand, bc, rules, held_out_maps=True, parity_ok=True, shadow_reviewed=True)
    assert g["pass"] is True, g["reasons"]
    worst = json.loads(json.dumps(cand)); worst["b"]["survival"] = 0.70
    g2 = LP.gate_decision(worst, bc, rules, held_out_maps=True, parity_ok=True, shadow_reviewed=True)
    assert g2["pass"] is False and any("survival" in r for r in g2["reasons"])
    g3 = LP.gate_decision(cand, bc, rules, held_out_maps=False, parity_ok=True, shadow_reviewed=True)
    assert g3["pass"] is False and any("held_out_maps" in r for r in g3["reasons"])
    weak = {"a": row(0.95, 0.5, 1.5), "b": row(0.9, 0.5, 1.4)}
    g4 = LP.gate_decision(weak, bc, rules, held_out_maps=True, parity_ok=True, shadow_reviewed=True)
    assert g4["pass"] is False and any("delivered" in r for r in g4["reasons"])
    # missing scenario must fail closed
    g5 = LP.gate_decision({"a": row(0.9, 0.85)}, bc, rules, held_out_maps=True, parity_ok=True, shadow_reviewed=True)
    assert g5["pass"] is False and any("scenario_sets_match" in r for r in g5["reasons"])
    # too-few episodes must fail closed
    small = {"a": row(0.9, 0.85, n=20), "b": row(0.8, 0.75, n=20)}
    g6 = LP.gate_decision(small, bc, rules, held_out_maps=True, parity_ok=True, shadow_reviewed=True)
    assert g6["pass"] is False and any("sample_size" in r for r in g6["reasons"])


def test_feature_parity_fixtures_cover_schema_and_mask():
    doc = FPF.build_fixtures(ROOT / "data" / "decision_policy.json", max_cases=160)
    assert doc["schema"] == "repo.feature_parity_fixtures.v1"
    assert doc["feature_schema_version"] == S.FEATURE_SCHEMA_VERSION and doc["feature_count"] == 44
    assert len(doc["feature_names"]) == 44 and len(doc["cases"]) >= 20
    types = {c["enemy_type"] for c in doc["cases"]}
    assert types == set(S.ENEMIES), sorted(types)
    pol = T.RLPolicy(path=ROOT / "data" / "decision_policy.json"); pol.sample_mode = False
    c = doc["cases"][0]
    inp = c["input"]
    f = S.features(inp["player_state"], inp["enemy"], inp["env"])
    assert len(c["expected"]["features"]) == 44
    assert max(abs(float(a) - float(b)) for a, b in zip(f, c["expected"]["features"])) < 1e-5
    assert len(c["expected"]["mask"]) == 5 and all(isinstance(v, bool) for v in c["expected"]["mask"])
    assert c["expected"]["action_name"] in S.OPTIONS
    assert not any(c["expected"]["mask"]) is False  # at least one allowed action normally
    seqs = doc.get("sequences") or []
    assert len(seqs) >= 2 and any(len(sq["steps"]) >= 2 for sq in seqs)
    step = seqs[0]["steps"][0]
    f2 = S.features(step["input"]["player_state"], step["input"]["enemy"], step["input"]["env"])
    assert max(abs(float(a) - float(b)) for a, b in zip(f2, step["expected"]["features"])) < 1e-5


def test_shadow_recompute_flags_mismatches():
    import numpy as np
    pol = T.RLPolicy(); pol.sample_mode = False
    f = np.zeros(S.N_FEATURES, dtype=np.float32); mask = [True] * 5
    x = (f.astype("float64") - pol.mean) / pol.std
    _h, logits = pol._net(x, pol.params())
    probs = pol._probs(x[None, :], np.asarray([mask]))[1][0]
    action = int(probs.argmax())
    wrong = (action + 1) % 5
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "shadow.jsonl"
        rows = [
            {"enemy": "Headman", "live": 0, "candidate": action, "candidate_raw": action,
             "features": [float(v) for v in f], "mask": mask, "logits": [float(v) for v in logits]},
            {"enemy": "Headman", "live": 0, "candidate": wrong, "candidate_raw": wrong,
             "features": [float(v) for v in f], "mask": mask, "logits": [float(v) for v in logits]},
        ]
        p.write_text("\n".join(json.dumps(r) for r in rows))
        sh = LP.analyze_shadow_log(p, policy=pol)
        rc = sh["recompute"]
        assert rc["checked"] == 2 and rc["matched"] == 1 and rc["mismatched"] == 1
        assert rc["max_logit_err"] < 1e-5


def test_shadow_input_replay_and_canary_counts():
    doc = json.loads((ROOT / "docs" / "feature_parity_v12_candidate.json").read_text())
    path = ROOT / doc["policy"]["path"]
    pol = T.RLPolicy(path=path); pol.sample_mode = False
    pol.mask_version = S.policy_mask_version(path)
    assert pol.mask_version == 12  # the bot's C# mask; v13 candidates save 13
    rows = []
    for i, c in enumerate(doc["cases"][:60]):
        w = c["expected"]
        rows.append({"enemy": "trudge", "session": "s", "round": i % 10, "map": f"m{i % 3}", "encounter_id": i,
                     "policy_sha256": doc["policy"]["sha256"], "input": c["input"], "features": w["features"],
                     "mask": w["mask"], "logits": w["logits"], "candidate_masked": w["action"], "live_final": w["action"],
                     "state_known": i != 0, "error": None})
    with tempfile.TemporaryDirectory() as td:
        log = Path(td) / "shadow.jsonl"

        def run(rs):
            log.write_text("\n".join(json.dumps(r) for r in rs))
            return LP.analyze_shadow_log(log, pol, doc["policy"]["sha256"])
        a = run(rows + [{"error": "boom"}])
        assert a["input_replay"]["checked"] == 60 and a["input_replay"]["mismatched"] == 0, a["input_replay"]
        assert a["recompute"]["matched"] == 60 and a["error_rows"] == 1 and a["malformed"] == 0
        e = a["by_enemy"]["trudge"]
        assert (e["encounters"], e["rounds"], e["maps"], e["unknown_state"]) == (60, 10, 3, 1) and e["enough_for_canary_review"]
        assert run(rows[:40])["by_enemy"]["trudge"]["enough_for_canary_review"] is False
        bad = json.loads(json.dumps(rows[:3]))
        bad[0]["features"][0] += 0.01                     # wrong feature
        bad[1]["mask"][0] = not bad[1]["mask"][0]         # wrong mask
        bad[2]["policy_sha256"] = "0" * 64                # another policy's row is not compared
        a = run(bad)
        assert a["input_replay"]["mismatched"] == 2 and a["recompute"]["other_policy"] == 1 and a["recompute"]["checked"] == 2


def test_live_bot_adapter_matches_candidate():
    """The bot's own RepoSimPolicyV2.cs against the candidate, where the bot source and game are present."""
    proj = LP.DEFAULT_CS.parent.parent / "tests" / "RepoBot.Tests"
    game = Path("/Applications/R.E.P.O.app/Contents/Resources/Data/Managed/Assembly-CSharp.dll")
    if not (shutil.which("dotnet") and proj.exists() and game.exists()):
        print("   bot source, game or dotnet unavailable: skipping live adapter parity")
        return
    out = subprocess.run(["dotnet", "run", "--project", str(proj), "-c", "Release", "--", str(ROOT), str(game)],
                         capture_output=True, text=True, timeout=180)
    assert out.returncode == 0 and "failures=0" in out.stdout, out.stdout[-1500:] + out.stderr[-1000:]
    assert LP.check_schema(LP.DEFAULT_POLICY)["accepted_by_live_cs"]


def test_shadow_manifest_is_default_off_and_gate_checked():
    with tempfile.TemporaryDirectory() as td:
        pol = T.RLPolicy(); pol.sample_mode = False
        pp = Path(td) / "candidate.json"; pp.write_text(json.dumps(pol.to_doc()))
        m = SM.build_manifest(pp, canary_enemy="trudge", expires_at="2026-12-25T00:00:00+02:00")
        assert m["policy_sha256"] and m["feature_count"] == S.N_FEATURES
        assert m["policy_schema"] == "repo.decision_option_policy.v2"
        assert m["canary_template"]["enabled"] is False
        assert m["promotion"]["automatic"] is False
        old = Path(td) / "NeuralDecision.cs"
        old.write_text('const int FeatureCount = 28; // "repo.decision_option_policy.v1"')
        m = SM.build_manifest(pp, cs_file=old)
        assert m["eligible_for_shadow"] is False and m["reasons"]
        # the shadow adapter next to it makes a v2 candidate eligible for shadow, never for control
        adapter = Path(td) / LP.V2_ADAPTER
        adapter.write_text('const string PolicySchema = "repo.decision_option_policy.v2"; const int SchemaVersion = 2; const int FeatureCount = 44;')
        m = SM.build_manifest(pp, cs_file=old)
        assert m["eligible_for_shadow"] is False and "options" in m["reasons"][0]  # the bot has no v14 moves yet
        pp = ROOT / "data" / "candidates" / "server_v12_best_e24ec35f.json"
        m = SM.build_manifest(pp, cs_file=old)
        assert m["eligible_for_shadow"] is True and m["live_cs_gate"]["accepted_for"] == "shadow", m["reasons"]
        assert m["canary_template"]["enabled"] is False and m["promotion"]["automatic"] is False
        adapter.write_text(adapter.read_text().replace("44", "43"))
        assert SM.build_manifest(pp, cs_file=old)["eligible_for_shadow"] is False
        try:
            SM.build_manifest(Path(td) / "missing.json")
            raise AssertionError("missing candidate should fail")
        except FileNotFoundError:
            pass


def test_gate_eval_pilot_fails_closed_but_reports_paired_ci():
    rep = GE.run_paired_eval(ROOT / "data" / "decision_policy.json", episodes=1, seed_base=500000)
    assert rep["episodes_per_scenario"] == 1 and len(rep["per_scenario"]) == len(S.SCENARIOS)
    first = next(iter(rep["per_scenario"].values()))
    ci = first["cand_minus_bc_reward"]
    assert ci["lo"] <= ci["mean"] <= ci["hi"]
    assert rep["gate"]["pass"] is False
    assert any("sample_size" in r for r in rep["gate"]["reasons"])
    md = GE.report_markdown(rep)
    assert "Gate evaluation report" in md and "Gate decision" in md


def test_canary_gate_safety_and_monitor_stops():
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        enable = td / "enable.json"; kill = td / "kill"
        sha = "a" * 64
        exp = "2099-01-01T00:00:00+00:00"
        enable.write_text(json.dumps({"enabled": True, "candidate_sha256": sha, "enemy": "trudge", "expires_at": exp}))
        now = lambda: 1800000000.0
        g = CG.CanaryGate(enable, kill, now_fn=now)
        kw = dict(live_action="FLEE", candidate_action="MOVE_TO_COVER", candidate_sha256=sha,
                  enemy="trudge", threat_count=1, feature_age_ms=10, inference_ms=1)
        d = g.decide(**kw)
        assert d["source"] == "candidate" and d["action"] == "MOVE_TO_COVER"
        assert g.decide(**{**kw, "candidate_sha256": "b" * 64})["source"] == "live"
        assert g.decide(**{**kw, "enemy": "robe"})["source"] == "live"
        assert g.decide(**{**kw, "threat_count": 2})["source"] == "live"
        assert g.decide(**{**kw, "feature_age_ms": 201})["source"] == "live"
        assert g.decide(**{**kw, "inference_ms": 6})["source"] == "live"
        # kill file / disabled / expired default off
        kill.write_text("1")
        assert g.decide(**kw)["source"] == "live" and g.decide(**kw)["reason"] == "kill_file_present"
        kill.unlink()
        enable.write_text(json.dumps({"enabled": False, "candidate_sha256": sha, "enemy": "trudge", "expires_at": exp}))
        assert g.decide(**kw)["reason"] == "disabled"
        enable.write_text(json.dumps({"enabled": True, "candidate_sha256": sha, "enemy": "trudge", "expires_at": "2000-01-01T00:00:00Z"}))
        assert g.decide(**kw)["reason"] == "expired"
        enable.write_text(json.dumps({"enabled": True, "candidate_sha256": sha, "enemy": "trudge", "expires_at": exp}))
        # exception / NaN / schema error latch off permanently until manual reset
        g2 = CG.CanaryGate(enable, kill, now_fn=now)
        assert g2.decide(**{**kw, "exception": "boom"})["source"] == "live" and g2.latched_off
        assert g2.decide(**kw)["source"] == "live"
        g2.reset_latch()
        assert g2.decide(**{**kw, "features_finite": False})["source"] == "live" and g2.latched_off
        g2.reset_latch()
        assert g2.decide(**{**kw, "schema_ok": False})["source"] == "live" and g2.latched_off
        # monitor stop rules
        mon = CG.CanaryMonitor(seed=1)
        for _ in range(2):
            mon.record_round("candidate", 1000, died=True)
        assert mon.paused and "2 candidate-controlled deaths" in mon.pause_reason
        mon2 = CG.CanaryMonitor(seed=2)
        for _ in range(20):
            mon2.record_round("candidate", 500, died=False)
            mon2.record_round("live", 1000, died=False)
        assert mon2.paused and "20% lower" in mon2.pause_reason


def test_human_track_extraction_from_telemetry_fixture():
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        ent = td / "entities.jsonl"; act = td / "actions.jsonl"
        acts = []
        ents = []
        for i in range(6):
            ts = f"2026-12-24T01:00:0{i}.000Z"
            acts.append(json.dumps({"timestamp": ts, "data": {"is_local": True, "x": 10.0 + i * 0.1,
                                                                 "z": 5.0, "speed": 1.5, "crouching": i % 2 == 0,
                                                                 "sprinting": False, "dead": False}}))
            ents.append(json.dumps({"timestamp": ts, "data": {"run": {"level_name": "Level - Test"},
                                                               "enemies": [{"enemy_name": "Cleanup Crew", "state": "Roaming",
                                                                            "x": 14.0, "z": 5.0, "dead": False}]}}))
        act.write_text("\n".join(acts)); ent.write_text("\n".join(ents))
        tr = HT.extract_tracks(ent, act, max_mb=5)
        assert tr["available"] and "cleanup" in tr["types"]
        c = tr["types"]["cleanup"]
        assert c["frames"] == 6 and c["near_frames_le15m"] == 6
        assert abs(c["avg_speed_near"] - 1.5) < 1e-6 and c["sprint_frac_near"] == 0.0
        md = HT.report_markdown({"generated_at": "now", "max_mb": 5, "entities_path": str(ent),
                                 "actions_path": str(act), "action_samples": 6, "comparisons": [],
                                 "human_only": [c]})
        assert "Human 10Hz telemetry" in md and "cleanup" in md


def test_shadow_sim_pipeline_end_to_end():
    res = SS.run_shadow_sim(candidate_path=ROOT / "data" / "decision_policy.json",
                            scenarios=["hard_mix"], episodes=1, seed_base=500000, max_records=20)
    assert res["total_decisions"] > 0 and res["records_written"] > 0
    with tempfile.TemporaryDirectory() as td:
        log = Path(td) / "shadow.jsonl"
        log.write_text("\n".join(json.dumps(r) for r in res["records"]))
        pol = T.RLPolicy(path=ROOT / "data" / "decision_policy.json"); pol.sample_mode = False
        an = LP.analyze_shadow_log(log, pol)
        assert an["available"] and an["recompute"]["checked"] == an["total"]
        assert an["recompute"]["mismatched"] == 0
        doc, md = SS.build_report(res, log, an)
        assert "Simulator shadow-mode" in md and "Agreement and recompute" in md
        assert doc["candidate_sha256"]


def test_csharp_adapter_spec_covers_all_features_and_gates():
    spec = ROOT / "docs" / "CSHARP_ADAPTER_SPEC.md"
    assert spec.exists()
    txt = spec.read_text()
    for name in S.FEATURE_NAMES:
        assert f"`{name}`" in txt, f"missing feature in C# adapter spec: {name}"
    for opt in S.OPTIONS:
        assert opt in txt, f"missing option in spec: {opt}"
    for phrase in ("CLASS_COVER", "CLASS_LOOKUNDER", "CROUCH_FREEZE", "0.35 s", "feature_parity_fixtures.json"):
        assert phrase in txt, f"missing spec detail: {phrase}"


def test_multi_map_rotation_and_isolation():
    maps = S.set_multi_maps_dir(ROOT / "maps_multi")
    try:
        assert len(maps) >= 8
        assert all(getattr(m, "real_loot_starts", None) for m in maps)
        ids = {S.get_map(500000 + i).real_dump_id for i in range(len(maps))}
        assert len(ids) == len(maps)
        # held-out dump is not in the training collection
        assert not any("160229" in i for i in ids)
    finally:
        S.set_multi_maps_dir(None)
        S.load_latest_real_map(force=True)


def test_heldout_dump_loader_option():
    m, meta = S.load_latest_real_map(map_dir=ROOT / "eval_maps", force=True)
    try:
        assert m is not None and meta.get("level") == "Level - Desert"
        starts = getattr(m, "real_loot_starts", []) or []
        assert len(starts) >= 10
        assert str(meta.get("source", "")).startswith(str(ROOT / "eval_maps"))
    finally:
        S.load_latest_real_map(map_dir=ROOT / "maps", force=True)


def test_map_split_dirs_and_manifest():
    import json as _json
    manifest = _json.loads((ROOT / "docs" / "map_split.json").read_text())
    train = sorted(p.name for p in (ROOT / "maps_train").glob("*.json"))
    held = sorted(p.name for p in (ROOT / "eval_maps").glob("*.json"))
    assert len(train) >= 15 and len(held) >= 5, (len(train), len(held))
    assert not (set(train) & set(held))
    assert any("160229" in n for n in held)
    assert all(n in train for n in manifest["train"])
    assert all(n in held for n in manifest["heldout"])
    assert len(manifest["rejected"]) >= 1
    # audited dump validity: every committed train/held-out dump loads with
    # reachable loot starts (loader filters extraction-unreachable cells)
    for name in (train[:3] + held[:2]):
        m, meta = S.load_latest_real_map(map_file=ROOT / "maps_train" / name if name in train else ROOT / "eval_maps" / name, force=True)
        assert m is not None and len(getattr(m, "real_loot_starts", []) or []) >= 5, name


def test_csharp_reference_adapter_matches_fixtures():
    dotnet = shutil.which("dotnet")
    if not dotnet:
        print("   dotnet unavailable: skipping C# parity harness")
        return
    out = subprocess.run([dotnet, "run", "--project", str(ROOT / "cs" / "RepoSimParity"),
                          "-c", "Release", "--", str(ROOT / "docs" / "feature_parity_fixtures.json")],
                         cwd=str(ROOT), capture_output=True, text=True, timeout=180)
    assert out.returncode == 0, out.stdout[-1000:] + out.stderr[-1000:]
    assert "failures=0" in out.stdout, out.stdout[-500:]


def test_report_generation_sections():
    with tempfile.TemporaryDirectory() as td:
        args = Namespace(episodes=str(LP.DEFAULT_HUMAN), policy=str(Path(td) / "missing.json"),
                         shadow_log=str(Path(td) / "missing_shadow.jsonl"), cs_file=str(LP.DEFAULT_CS),
                         sim_episodes=1, seed_base=9100, allow_fallback=True)
        rep = LP.build_report(args)
        args_bad = Namespace(**vars(args)); args_bad.allow_fallback = False
        try:
            LP.build_report(args_bad)
            raise AssertionError("missing candidate should fail without --allow-fallback")
        except FileNotFoundError:
            pass
        md = LP.report_markdown(rep)
        assert "Parity replay" in md and "Live C# schema gate" in md and "Shadow decisions" in md
        assert rep["gate"]["held_out_maps_available"] is False
        assert rep["policy_fallback_used"] is True
        if LP.DEFAULT_HUMAN.exists():
            assert len(rep["parity"]) >= 1


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in tests:
        fn()
        print("ok", fn.__name__)
    print(f"{len(tests)}/{len(tests)} parity checks passed")
