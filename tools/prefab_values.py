#!/usr/bin/env python3
"""Read enemy sight / hearing / speed / damage values from the installed game.

These numbers live in Unity prefabs, not in the C# scripts, so the decompiled
code cannot show them. Read-only: parses resources.assets and level0 and writes
docs/PREFAB_VALUES.md. Field offsets follow the public field order of
EnemyVision, EnemyStateInvestigate, HurtCollider and Unity's NavMeshAgent; if a
game update changes that order, `check()` fails instead of writing nonsense.
"""
from __future__ import annotations
import collections
import mmap
import os
import struct
import sys
import zlib
from pathlib import Path

DATA = Path(os.environ.get("REPO_GAME_DATA", "/Applications/R.E.P.O.app/Contents/Resources/Data"))
OUT = Path(__file__).resolve().parent.parent / "docs" / "PREFAB_VALUES.md"


class SerializedFile:
    """Minimal reader for Unity SerializedFile v22+ without type trees."""
    cache = {}

    @classmethod
    def open(cls, name):
        if name not in cls.cache:
            cls.cache[name] = cls(name)
        return cls.cache[name]

    def __init__(self, name):
        with open(DATA / name, "rb") as f:
            self.b = b = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        assert struct.unpack_from(">I", b, 8)[0] >= 22, "unsupported SerializedFile version"
        data_off = struct.unpack_from(">q", b, 32)[0]
        p = b.find(b"\0", 48) + 1
        _platform, has_tree, n = struct.unpack_from("<iBi", b, p); p += 9
        assert not has_tree, "type trees not supported"
        types = []
        for _ in range(n):
            cls_id, _stripped, script = struct.unpack_from("<iBh", b, p)
            p += 7 + (32 if cls_id == 114 else 16)
            types.append((cls_id, script))
        n = self.i(p); p += 4; self.obj = {}
        for _ in range(n):
            p = (p + 3) & ~3
            pid, start, size, ti = struct.unpack_from("<qqIi", b, p); p += 24
            self.obj[pid] = (data_off + start, size, *types[ti])
        n = self.i(p); p += 4; self.scripts = []
        for _ in range(n):
            fi = self.i(p); p = (p + 7) & ~3
            self.scripts.append((fi, struct.unpack_from("<q", b, p)[0])); p += 8
        n = self.i(p); p += 4; self.ext = []
        for _ in range(n):
            p = b.find(b"\0", p) + 21; e = b.find(b"\0", p)
            self.ext.append(os.path.basename(b[p:e].decode())); p = e + 1

    def i(self, p): return struct.unpack_from("<i", self.b, p)[0]
    def f(self, p): return round(struct.unpack_from("<f", self.b, p)[0], 3)
    def ptr(self, p): return struct.unpack_from("<q", self.b, p + 4)[0]

    def text(self, p):
        n = self.i(p)
        return self.b[p + 4:p + 4 + n].decode("utf8", "replace"), (p + 4 + n + 3) & ~3

    def script_name(self, idx):
        fi, pid = self.scripts[idx]
        g = self if fi == 0 else SerializedFile.open(self.ext[fi - 1])
        return g.text(g.obj[pid][0])[0]


def extract():
    s = SerializedFile.open("resources.assets")
    names = [s.script_name(k) for k in range(len(s.scripts))]
    by = collections.defaultdict(list); tr = {}; tgo = {}
    for pid, (o, _sz, cls_id, si) in s.obj.items():
        if cls_id == 114: by[names[si]].append(pid)
        elif cls_id == 195: by["NavMeshAgent"].append(pid)
        elif cls_id in (4, 224):
            go = s.ptr(o); n = s.i(o + 52)
            tr[pid] = (go, s.ptr(o + 56 + 12 * n)); tgo[go] = pid

    def fields(pid):  # (GameObject, offset of the first script field)
        o = s.obj[pid][0]
        return s.ptr(o), s.text(o + 28)[1]

    def go_name(go):
        o = s.obj[go][0]
        return s.text(o + 8 + 12 * s.i(o))[0]
    parents = {fields(p)[0] for p in by["EnemyParent"]}

    def enemy(go):
        t = tgo.get(go)
        while t in tr:
            if tr[t][0] in parents: return go_name(tr[t][0]).replace("Enemy - ", "")
            t = tr[t][1]
        return None
    out = collections.defaultdict(lambda: {"hits": []})
    for p in by["EnemyVision"]:
        go, q = fields(p); q += 12
        out[enemy(go)]["vision"] = dict(
            distance=s.f(q), close=s.f(q + 4), close_crouch=s.f(q + 8), dot=s.f(q + 12), dot_crouch=s.f(q + 16), dot_crawl=s.f(q + 20),
            sees_held_loot=bool(s.i(q + 24)), triggers=s.i(q + 36), triggers_crouch=s.i(q + 40), triggers_crawl=s.i(q + 44))
    for p in by["EnemyStateInvestigate"]:
        go, q = fields(p); out[enemy(go)]["hearing"] = s.f(q)
    for p in by["NavMeshAgent"]:
        o = s.obj[p][0]; e = enemy(s.ptr(o))
        if e: out[e]["speed"] = s.f(o + 24)
    for p in by["HurtCollider"]:
        go, q = fields(p); e = enemy(go)
        if e: out[e]["hits"].append((go_name(go), "kill" if s.i(q + 4) else s.i(q + 8), s.f(q + 12)))
    out.pop(None, None)
    return dict(out)


def clip_value(s, clip, attribute):
    """First value of a constant float an AnimationClip sets on a script. Clips can
    override prefab fields: Headman's bite raises his Hurt Box from 10 to 50."""
    crc = struct.pack("<I", zlib.crc32(attribute.encode()))
    for o, size, cls, _ in s.obj.values():
        if cls != 74 or s.text(o)[0] != clip: continue
        b = s.b[o:o + size]
        hit = b.find(crc) - 4                      # GenericBinding: path, attribute, script, type, flags = 28 bytes
        start = next(p for p in range(hit, 100, -28)
                     if (hit - p) // 28 < struct.unpack_from("<i", b, p - 4)[0] < 500)
        count = struct.unpack_from("<i", b, start - 4)[0]
        width = lambda p: {2: 4}.get(struct.unpack_from("<I", b, p + 4)[0], 3) \
            if struct.unpack_from("<i", b, p + 20)[0] == 4 else 1
        after = sum(width(p) for p in range(hit, start + 28 * count, 28))
        return struct.unpack_from("<f", b, start - 20 - 8 * after)[0]


def check(v):
    """Values also known from the C# defaults or telemetry must come out right."""
    assert len(v) >= 25, len(v)
    assert v["Gnome"]["vision"]["distance"] == 10.0 and v["Gnome"]["vision"]["triggers"] == 4  # C# defaults
    assert ("Hurt Collider", 100, 2.0) in v["Hunter"]["hits"]   # logged Huntsman hit = 100
    assert v["Animal"]["hits"][0][1] == 2                        # logged Animal hits = 2
    assert "vision" not in v["Hunter"] and v["Hunter"]["hearing"] == 5.0
    res = SerializedFile.open("resources.assets")
    assert clip_value(res, "Enemy Head - Chase Bite", "playerDamage") == 50  # logged Headman hits = 50


def markdown(v):
    rows = ["# Enemy values read from the game's prefabs", "",
            "Generated by `python tools/prefab_values.py` (read-only) from the installed game's `resources.assets`.",
            "The simulator marks constants taken from here as `prefab`. No sight column = the enemy has no eyes;",
            "hearing is the range multiplier on every noise radius (blank = deaf).", "",
            "| Enemy | sight m (close / crouched) | cone dot (crouched / crawling) | sightings (crouched / crawling) | sees held loot | hearing | speed | hits: damage / cooldown s |",
            "|---|---|---|---|---|---|---|---|"]
    for k in sorted(v):
        e = v[k]; s = e.get("vision")
        sight = [f"{s['distance']:g} ({s['close']:g} / {s['close_crouch']:g})", f"{s['dot']:g} ({s['dot_crouch']:g} / {s['dot_crawl']:g})",
                 f"{s['triggers']} ({s['triggers_crouch']} / {s['triggers_crawl']})", "yes" if s["sees_held_loot"] else "no"] if s else ["none", "", "", ""]
        hits = "; ".join(f"{n}: {d} / {c:g}" for n, d, c in e["hits"])
        rows.append(f"| {k} | " + " | ".join(sight) + f" | {e.get('hearing', '')} | {e.get('speed', '')} | {hits} |")
    rows += ["", "Also read by hand on 2026-12-28 (same build):", "",
             "- Headman states: ChaseBegin 0.5 s; Chase 10 s, vision memory 1 s, agent speed 6; ChaseSlow 5 s; Sneak 3 s at 2 m/s; LookUnder wait 0.1-0.5 s, look 2-4 s; Investigate 2 m/s.",
             "- Gnome speed 2.6-3.0 m/s. Snatcher searchSpeed 6, investigateTime 5 s, reach 1 m.",
             "- Footsteps (CameraBob, level0): 2 steps/s walking, 3 steps/s sprinting (`bobUpLerpSpeed` 2, `SprintSpeedMultiplier` 1.5).",
             "", "Player, read by hand on 2026-12-30 (`Controller` in level0): walk 2, sprint 5, crouch 1 m/s; energy 40, sprint drain 10/s, slide costs 5; JumpForce 17, CustomGravity 30, mass 2; standing height 1.7 m, crouched 0.43 m.",
             "Tumble hurt box: 15 damage and 2 s stun for enemies up to Medium weight (`Enemy.Type`), 5 damage to the player. Explosion hurt sphere: 1.5 m times the explosion size (Cleanup Crew: 2).",
             "", "Open conflict: the Headman Hurt Box says 10 damage, but the only logged Headman hit (2026-12-22) was 50. The simulator keeps 50 until more hits are logged.",
             "Agent speed is a ceiling, not a measured speed: Headman Chase is 6 here but 3.9-4.3 m/s in telemetry, so the simulator keeps the measured value."]
    return "\n".join(rows) + "\n"


if __name__ == "__main__":
    if not (DATA / "resources.assets").exists():
        sys.exit(f"game data not found: {DATA}")
    vals = extract(); check(vals); OUT.write_text(markdown(vals))
    print(f"wrote {OUT} ({len(vals)} enemies)")
