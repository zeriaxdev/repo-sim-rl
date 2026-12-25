#!/usr/bin/env python3
"""Audit real Desert map dumps and create an honest train / held-out split.

- Loads each dump through sim_repo's real map loader (0.5 m NavMesh raster).
- Rejects partial dumps whose extraction flood-fill does not reach >=95% of the
  walkable grid (disconnected navmesh islands / missing rooms produce broken
  starts and paths).
- Writes maps_train/ (training dumps) and eval_maps/ (5 held-out dumps), and
  docs/MAP_AUDIT.md with per-dump geometry metrics.

Usage: python tools/make_map_split.py [--source <dir>]
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import glob
import json
import os
import shutil
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import sim_repo as S  # noqa: E402

DEFAULT_SOURCE = Path.home() / "Library" / "Application Support" / "metalport" / "repo-bot" / "maps"
HELDOUT_SUFFIXES = ("20261223T160229Z", "20261223T143920Z", "20261223T151523Z",
                    "20261223T152745Z", "20261223T160710Z")
MIN_REACH_FRAC = 0.95


def audit(path):
    m, meta = S.load_latest_real_map(force=True, map_file=path)
    if m is None:
        return None
    field = getattr(m, "_ext_field", None)
    if field is None:
        m.extract_dist(m.extract[0] * S.CELL, m.extract[1] * S.CELL)
        field = m._ext_field
    reach = np.isfinite(field)
    walk = int((~m.walls).sum())
    reach_n = int(reach.sum())
    loot = getattr(m, "real_loot_starts", []) or []
    bad_loot = sum(1 for st in loot
                   if not reach[int(round(st["z"] / S.CELL)), int(round(st["x"] / S.CELL))])
    d = json.loads(Path(path).read_text())
    return {
        "file": os.path.basename(path),
        "walk": walk,
        "reach": reach_n,
        "reach_frac": round(reach_n / max(1, walk), 3),
        "loot_starts": len(loot),
        "bad_loot": bad_loot,
        "loot_min": loot[0]["path_m"] if loot else None,
        "loot_max": loot[-1]["path_m"] if loot else None,
        "valuables": len(d.get("valuables") or []),
        "enemies": [e.get("name") for e in d.get("enemies_at_dump") or []],
        "spawn_ok": bool(reach[m.spawn[1], m.spawn[0]]),
        "valid": bool(reach_n / max(1, walk) >= MIN_REACH_FRAC and len(loot) >= 5 and bad_loot == 0),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default=str(DEFAULT_SOURCE))
    args = ap.parse_args()
    src = Path(args.source)
    files = sorted(src.glob("*.json"))
    if not files:
        print(f"no dumps found in {src}", file=sys.stderr)
        sys.exit(2)
    rows = []
    for f in files:
        r = audit(f)
        if r is not None:
            rows.append(r)
    train, heldout = [], []
    for r in rows:
        is_ho = any(r["file"].endswith(s + ".json") for s in HELDOUT_SUFFIXES)
        if not r["valid"]:
            r["split"] = "rejected"
        elif is_ho:
            r["split"] = "heldout"
            heldout.append(r["file"])
        else:
            r["split"] = "train"
            train.append(r["file"])
    # Keep only dumps that are on disk.
    all_files = {f.name: f for f in files}
    for out_dir, names in ((ROOT / "maps_train", train), (ROOT / "eval_maps", heldout)):
        out_dir.mkdir(exist_ok=True)
        for old in out_dir.glob("*.json"):
            if old.name not in names:
                old.unlink()
        for name in names:
            shutil.copy2(all_files[name], out_dir / name)

    lines = [
        "# Real Desert map dump audit + split", "",
        f"Generated: {dt.datetime.now().astimezone().isoformat(timespec='seconds')} · source `{src}`", "",
        f"- Dumps scanned: {len(rows)} · valid: {sum(1 for r in rows if r['valid'])} · rejected: {sum(1 for r in rows if not r['valid'])}",
        f"- Training (`maps_train/`): **{len(train)}** dumps · held-out (`eval_maps/`): **{len(heldout)}** dumps",
        f"- Validity: extraction flood-fill reaches >= {MIN_REACH_FRAC:.0%} of walkable cells and all loot starts reachable.", "",
        "| Dump | DNA split | Walk cells | Reach % | Loot starts | Loot dist m | Enemies at dump |",
        "|---|---|---:|---:|---:|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r['file']} | {r['split']} | {r['walk']} | {r['reach_frac']:.0%} | {r['loot_starts']} | "
            f"{r['loot_min']}–{r['loot_max']} | {', '.join(str(x) for x in r['enemies'])} |")
    lines += ["", "## Notes", "",
              "- Rejected dumps are partial snapshots: large disconnected navmesh islands (open doors/rooms not captured); "
              "they remain in the raw home maps dir but are excluded from train/eval.",
              "- `maps_multi/` keeps the older 8-dump v8/v9 training subset for reproducibility of those runs.",
              "- Held-out dumps are never loaded during training; gate evaluation rotates seeds across them.", ""]
    (ROOT / "docs" / "MAP_AUDIT.md").write_text("\n".join(lines))
    (ROOT / "docs" / "map_split.json").write_text(json.dumps({
        "schema": "repo.map_split.v1",
        "generated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "source": str(src), "min_reach_frac": MIN_REACH_FRAC,
        "train": train, "heldout": heldout,
        "rejected": [r["file"] for r in rows if not r["valid"]],
        "audit": rows,
    }, indent=2) + "\n")
    print(f"wrote maps_train/ ({len(train)}), eval_maps/ ({len(heldout)}), docs/MAP_AUDIT.md; rejected={len(rows)-len(train)-len(heldout)}")
    for r in rows:
        if not r["valid"]:
            print(f"  rejected {r['file']} reach={r['reach_frac']:.0%} loot={r['loot_starts']}")


if __name__ == "__main__":
    main()
