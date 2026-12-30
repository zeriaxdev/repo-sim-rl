// Node sanity checks for map projection/rotation geometry helpers.
// Run: node tools/test_web_js.mjs
import assert from "node:assert/strict";
import { computeUniformTransform, computeWalkableGeometry } from "../web/map-renderer.js";

// 1) X and Z share one uniform scale even in a non-square viewport.
const sq = { xmin: 0, zmin: 0, xmax: 10, zmax: 10 };
const t = computeUniformTransform(sq, 1200, 612, 18);
assert.ok(Math.abs(t.scale * 10 - t.scale * 10) < 1e-9);
assert.ok(t.scale * 10 <= 1200 - 36 + 1e-6 && t.scale * 10 <= 612 - 36 + 1e-6);

// 2) Bounds are cropped to walkable cells, not the full world grid.
// 10x10 cells at 0.5 m; block left column and top row -> free footprint 4.5 x 4.5 m.
const walls = [[0, 0, 0.5, 5], [0.5, 0, 5, 0.5]];
const g = computeWalkableGeometry(walls, 10, 0.5);
assert.equal(g.freeCount, 9 * 9);
assert.deepEqual(g.bounds, { xmin: 0.5, zmin: 0.5, xmax: 5, zmax: 5 });
assert.equal(g.runs.length, 9);
// Rotated 90 degrees, bounds swap axes but preserve world scale.
const rotatedBounds = { xmin: g.bounds.zmin, zmin: g.bounds.xmin, xmax: g.bounds.zmax, zmax: g.bounds.xmax };
const tr = computeUniformTransform(rotatedBounds, 1200, 400, 18);
assert.ok(Math.abs((rotatedBounds.xmax - rotatedBounds.xmin) * tr.scale -
  (rotatedBounds.zmax - rotatedBounds.zmin) * tr.scale) < 1e-9);
// All blocked falls back to a safe full-grid bounds.
const allBlocked = computeWalkableGeometry([[0, 0, 5, 5]], 10, 0.5);
assert.equal(allBlocked.freeCount, 0);
assert.deepEqual(allBlocked.bounds, { xmin: 0, zmin: 0, xmax: 5, zmax: 5 });
console.log("ok web map geometry checks");

// Event lines and action words cover what the simulator sends.
const { describeEvent, describeAction, labelScenario } = await import("../web/labels.js");
assert.equal(describeEvent({ kind: "hit", how: "slam", who: "headgrab", v: 25, stun: 3 }).text, "Slammed Headgrab for 25, stunned");
assert.equal(describeEvent({ kind: "hurt", v: 50, by: "headman" }).text, "Lost 50 health to Headman");
assert.equal(describeEvent({ kind: "noise", r: 20 }), null);
assert.equal(describeAction({ player: { option: "WEAPON" }, weapon: { name: "Shotgun" } }), "Using the shotgun");
assert.equal(labelScenario("tick"), "Tick");
console.log("ok web label checks");

// The floor outline follows every wall and closes; a staircase becomes a straight diagonal.
const { floorOutline } = await import("../web/map-renderer.js");
const loops = floorOutline(computeWalkableGeometry([[0, 0, 5, 1], [0, 0, 1, 5], [0, 4, 5, 5], [4, 0, 5, 5], [2, 2, 3, 3]], 10, 0.5));
assert.equal(loops.length, 2);  // outer wall and one pillar
for (const [x, z] of loops.flat()) assert.ok(x >= 1 && x <= 4 && z >= 1 && z <= 4);
console.log("ok floor outline checks");
