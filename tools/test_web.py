#!/usr/bin/env python3
"""Sanity checks for the RepoSim web refactor and experiment data generator.

Run with: ~/src/repo-telemetry/.venv/bin/python tools/test_web.py
No training worker is started; the HTTP handler is exercised directly.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import make_progress_page as G  # noqa: E402


def test_live_log_missing_and_parsing():
    missing = G.parse_live_bot_log(Path("/nonexistent/improve_log.md"))
    assert missing["available"] is False and "not found" in missing["reason"]
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "improve_log.md"
        p.write_text(
            "- map=Level - Desert duration=100.0s reason=death dead=True delivered=2 value=2000.0 lost=500.0 haul=2000/8500 extraction=False completed=False\n"
            "- map=Level - Desert duration=90.0s reason=timeout dead=False delivered=0 value=0.0 lost=0.0 haul=0/8500 extraction=False completed=False\n"
            "- map=Level - Desert duration=200.0s reason=extract dead=False delivered=3 value=5000.0 lost=0.0 haul=5000/8500 extraction=True completed=True\n"
        )
        lb = G.parse_live_bot_log(p)
        assert lb["available"] is True and lb["rounds"] == 3
        assert lb["completed"] == 1 and lb["extraction_reached"] == 1
        assert lb["zero"] == 1 and lb["best"] == 5000.0
        assert lb["reasons"]["death"] == 1 and lb["reasons"]["timeout"] == 1
        counts = {b["label"]: b["count"] for b in lb["buckets"]}
        assert counts["$0"] == 1 and counts["$1k–4.9k"] == 1 and counts["$5k–9.9k"] == 1


def test_history_append_and_protocols():
    st = {"eval_version": 5, "run": "/app/repo-sim-rl/data/rl_runs/server_v5",
          "base_eval_mean": 1.5, "best_eval_mean": 1.8, "last_eval_mean": 1.7,
          "test_eval_mean": 1.75, "episodes": 1000, "batches": 10,
          "eval_episodes": 20, "eval_seed_base": 9100, "test_seed_base": 500000}
    hist = []
    hist = G.append_history(hist, st, "2026-12-24T04:00:00+02:00")
    assert len(hist) == 1
    assert hist[0]["version"] == "v5" and hist[0]["val_seed_base"] == 9100
    assert "Not comparable" not in hist[0]["protocol"] and "eval_version 5" in hist[0]["protocol"]
    hist = G.append_history(hist, st, "2026-12-24T05:00:00+02:00")
    assert len(hist) == 1, "identical snapshot should not duplicate history"
    st2 = dict(st, episodes=2000, best_eval_mean=1.9)
    hist = G.append_history(hist, st2, "2026-12-24T06:00:00+02:00")
    assert len(hist) == 2 and hist[-1]["best"] == 1.9
    assert "Not comparable" in G.protocol_for("v2")


def test_build_data_cached_and_missing():
    hist = [{"ts": "t", "version": "v5", "best": 1.8}]
    d = G.build_data(None, False, None, "HTTP 503", hist, {"available": False, "reason": "no log"}, None, "now")
    assert d["status_ok"] is False and d["status"] is None
    assert d["status_error"] == "HTTP 503"
    assert d["live_bot"]["available"] is False
    assert d["environment"] and d["limitations"]
    cached = G.build_data({"run_dir": "/app/x/server_v5"}, False, "earlier", "fetch failed (using cached status)", hist, {"available": True}, [], "now")
    assert cached["status"] and cached["status_ok"] is False and cached["status_fetched_at"] == "earlier"


def test_http_endpoints_and_control():
    import server  # noqa: WPS433
    with tempfile.TemporaryDirectory() as td:
        orig_control = server.CONTROL_PATH
        server.CONTROL_PATH = Path(td) / "sim_control.json"
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        port = httpd.server_address[1]
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        base = f"http://127.0.0.1:{port}"
        try:
            expectations = {
                "/": ("text/html", "RepoSim"),
                "/index.html": ("text/html", "telemetryRow"),
                "/experiments": ("text/html", "experiments.js"),
                "/evaluation": ("text/html", "experiments.js"),
                "/progress": ("text/html", "experiments.js"),
                "/styles.css": ("text/css", "--accent:"),
                "/api.js": ("javascript", "fetchSim"),
                "/map-renderer.js": ("javascript", "computeUniformTransform"),
                "/simulation.js": ("javascript", "MapRenderer"),
                "/experiments.js": ("javascript", "wilson"),
                "/api/experiments_data": ("application/json", "history"),
                "/api/map_info": ("application/json", "loaded"),
                "/api/scenarios": ("application/json", "scenarios"),
                "/api/control": ("application/json", "policy"),
            }
            for path, (ctype, marker) in expectations.items():
                with urllib.request.urlopen(base + path, timeout=5) as r:
                    ct = r.headers.get("Content-Type", "")
                    body = r.read().decode("utf-8", "replace")
                    assert r.status == 200, (path, r.status)
                    assert ctype in ct, (path, ct)
                    assert marker in body, (path, marker)
            # simulation page has the minimal 3-item nav, on-demand inspector and telemetry row
            with urllib.request.urlopen(base + "/", timeout=5) as r:
                html = r.read().decode("utf-8")
            assert html.count('class="nav"') == 1
            assert html.count("<a href=") >= 3
            assert "Evaluation</a>" not in html
            assert "inspectorPop" in html and "telemetryRow" in html and "tglGrid" in html
            assert "map-legend" in html and "agent-strip" in html and "selPolicy" in html and "enemyList" in html and "eventFeed" in html
            # 404 explicit json, no silent empty page
            try:
                urllib.request.urlopen(base + "/missing-file.js", timeout=5)
                raise AssertionError("expected 404")
            except urllib.error.HTTPError as e:
                assert e.code == 404
            try:
                urllib.request.urlopen(base + "/api/best_policy", timeout=5)
                # if a local run file exists that's fine; otherwise expect 404 JSON
            except urllib.error.HTTPError as e:
                assert e.code == 404 and "best_policy" in e.read().decode()
            # control roundtrip
            def post(patch):
                req = urllib.request.Request(
                    base + "/api/control", data=json.dumps(patch).encode(),
                    headers={"Content-Type": "application/json"}, method="POST")
                with urllib.request.urlopen(req, timeout=5) as r:
                    return json.loads(r.read().decode())
            c = post({"paused": True, "speed": 12, "scenario": "huntsman", "policy": "rules"})
            assert c["paused"] is True and c["speed"] == 12 and c["scenario"] == "huntsman" and c["policy"] == "rules"
            c = post({"scenario": "bogus", "policy": "bogus", "reset": True})
            assert c["scenario"] is None and c["policy"] == "rl_latest" and c["reset"] >= 1
            c = post({"step": True})
            assert c["step"] >= 1
            # static path traversal rejected
            try:
                urllib.request.urlopen(base + "/../server.py", timeout=5)
                raise AssertionError("expected 404 for traversal")
            except urllib.error.HTTPError as e:
                assert e.code in (400, 404)
        finally:
            httpd.shutdown()
            server.CONTROL_PATH = orig_control


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in tests:
        fn()
        print("ok", fn.__name__)
    print(f"{len(tests)}/{len(tests)} web checks passed")


if __name__ == "__main__":
    main()
