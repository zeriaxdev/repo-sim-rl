// Draws the live map. World coordinates are metres on the real NavMesh dump; X and Z
// share one scale. The feed carries every simulation step, and the renderer plays them
// back about 0.3 s late at an even pace, so motion stays smooth at any speed.
import { labelType } from "./labels.js";

const C = {
  void: "#1b1613", wall: "#5d4737", floor: "#cba873", shade: "rgba(74,44,20,0.32)",
  ink: "#2a1f18", cream: "#f7ecd9", loot: "#ffd23f", bad: "#d8402c", badSoft: "#ff8a75",
  stun: "#4f6fd0", stunSoft: "#a9bdff", good: "#8be28b", enemy: "#4a3a33",
};
const FONT = "Barlow, -apple-system, sans-serif";
const DISPLAY = "Teko, Barlow, sans-serif";
const FX_MS = 1500;      // wall clock, so a hit stays readable at 16x speed
const LAG = 0.3;         // seconds of buffer
const BLIND = new Set(["huntsman"]);  // no EnemyVision in the prefab: hears only

// Exported for unit tests: one scale factor is used for both axes.
export function computeUniformTransform(bounds, cw, ch, pad = 14) {
  const w = Math.max(0.01, bounds.xmax - bounds.xmin);
  const h = Math.max(0.01, bounds.zmax - bounds.zmin);
  const scale = Math.max(0.01, Math.min((cw - pad * 2) / w, (ch - pad * 2) / h));
  const ox = pad + ((cw - pad * 2) - w * scale) / 2 - bounds.xmin * scale;
  const oz = pad + ((ch - pad * 2) - h * scale) / 2 - bounds.zmin * scale;
  return { scale, ox, oz };
}

// Rasterize blocked cells from wall rectangles and merge free cells into
// horizontal runs. Bounds are the walkable footprint, not the whole grid.
export function computeWalkableGeometry(walls, size, cell) {
  const n = Math.max(0, Math.round(Number(size) || 0));
  const c = Number(cell) || 0.5;
  if (!n) return { n: 0, cell: c, freeCount: 0, bounds: null, runs: [], blocked: null };
  const blocked = new Uint8Array(n * n);
  if (Array.isArray(walls)) {
    for (const w of walls) {
      const cx0 = Math.max(0, Math.min(n - 1, Math.round(Number(w[0]) / c)));
      const cx1 = Math.max(cx0 + 1, Math.min(n, Math.round(Number(w[2]) / c)));
      const cz0 = Math.max(0, Math.min(n - 1, Math.round(Number(w[1]) / c)));
      const cz1 = Math.max(cz0 + 1, Math.min(n, Math.round(Number(w[3]) / c)));
      for (let z = cz0; z < cz1; z++) {
        const row = z * n;
        for (let x = cx0; x < cx1; x++) blocked[row + x] = 1;
      }
    }
  }
  let minx = n, maxx = -1, minz = n, maxz = -1, freeCount = 0;
  const runs = [];
  for (let z = 0; z < n; z++) {
    let x = 0;
    const row = z * n;
    while (x < n) {
      if (blocked[row + x]) { x++; continue; }
      const start = x;
      while (x < n && !blocked[row + x]) x++;
      const end = x;
      runs.push([start * c, z * c, end * c, (z + 1) * c]);
      freeCount += end - start;
      if (start < minx) minx = start;
      if (end - 1 > maxx) maxx = end - 1;
      if (z < minz) minz = z;
      if (z > maxz) maxz = z;
    }
  }
  if (!freeCount) {
    return {
      n, cell: c, freeCount: 0, wallRuns: [], boundarySegments: [],
      bounds: { xmin: 0, zmin: 0, xmax: n * c, zmax: n * c },
      runs: [[0, 0, n * c, n * c]], blocked,
    };
  }
  // Wall strips: blocked cells touching a free cell (4-neighbour). Interior void
  // stays background so the navigable footprint is the visible shape.
  const wallRuns = [];
  const freeAt = (x, z) => x >= 0 && z >= 0 && x < n && z < n && !blocked[z * n + x];
  for (let z = 0; z < n; z++) {
    let x = 0;
    while (x < n) {
      const isWall = blocked[z * n + x] && (
        freeAt(x - 1, z) || freeAt(x + 1, z) || freeAt(x, z - 1) || freeAt(x, z + 1)
      );
      if (!isWall) { x++; continue; }
      const start = x;
      while (x < n) {
        const w = blocked[z * n + x] && (
          freeAt(x - 1, z) || freeAt(x + 1, z) || freeAt(x, z - 1) || freeAt(x, z + 1)
        );
        if (!w) break;
        x++;
      }
      wallRuns.push([start * c, z * c, x * c, (z + 1) * c]);
    }
  }
  // Boundary edges between free and blocked/outside cells (world coordinates).
  const boundarySegments = [];
  for (let z = 0; z < n; z++) {
    for (let x = 0; x < n; x++) {
      if (blocked[z * n + x]) continue;
      const x0 = x * c, x1 = (x + 1) * c, z0 = z * c, z1 = (z + 1) * c;
      if (!freeAt(x, z - 1)) boundarySegments.push([x0, z0, x1, z0]);
      if (!freeAt(x, z + 1)) boundarySegments.push([x0, z1, x1, z1]);
      if (!freeAt(x - 1, z)) boundarySegments.push([x0, z0, x0, z1]);
      if (!freeAt(x + 1, z)) boundarySegments.push([x1, z0, x1, z1]);
    }
  }
  return {
    n, cell: c, freeCount, blocked, runs, wallRuns, boundarySegments,
    bounds: { xmin: minx * c, zmin: minz * c, xmax: (maxx + 1) * c, zmax: (maxz + 1) * c },
  };
}

function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }

/** Smooth closed outlines of the floor: staircase cells become straight or curved walls. */
export function floorOutline(geom) {
  const { n, cell: c, blocked } = geom;
  const free = (x, z) => x >= 0 && z >= 0 && x < n && z < n && !blocked[z * n + x];
  const next = new Map();  // directed edges, floor always on the same side
  const add = (ax, az, bx, bz) => {
    const k = az * (n + 1) + ax;
    if (!next.has(k)) next.set(k, []);
    next.get(k).push([bx, bz]);
  };
  for (let z = 0; z < n; z++) for (let x = 0; x < n; x++) {
    if (!free(x, z)) continue;
    if (!free(x, z - 1)) add(x, z, x + 1, z);
    if (!free(x + 1, z)) add(x + 1, z, x + 1, z + 1);
    if (!free(x, z + 1)) add(x + 1, z + 1, x, z + 1);
    if (!free(x - 1, z)) add(x, z + 1, x, z);
  }
  const loops = [];
  for (const [k, outs] of next) {
    while (outs.length) {
      let x = k % (n + 1), z = Math.floor(k / (n + 1));
      let pts = [];
      for (;;) {
        const to = (next.get(z * (n + 1) + x) || []).pop();
        if (!to) break;
        pts.push([((x + to[0]) / 2) * c, ((z + to[1]) / 2) * c]);
        [x, z] = to;
      }
      for (let pass = 0; pass < (pts.length > 12 ? 2 : 0); pass++) {
        pts = pts.map((p, i) => {
          const a = pts[(i + pts.length - 1) % pts.length], b = pts[(i + 1) % pts.length];
          return [(a[0] + 2 * p[0] + b[0]) / 4, (a[1] + 2 * p[1] + b[1]) / 4];
        });
      }
      if (pts.length > 2) loops.push(pts);
    }
  }
  return loops;
}

const turn = (a, b, k) => a + Math.atan2(Math.sin(b - a), Math.cos(b - a)) * k;

export class MapRenderer {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.dpr = 1; this.cw = 1; this.ch = 1;
    this.zoom = 1; this.panX = 0; this.panY = 0;
    this.follow = false; this.rotate90 = false;
    this.base = { scale: 1, ox: 0, oz: 0 };
    this.boundsKey = ""; this.geomKey = ""; this.geom = null;
    this.transform = { scale: 1, ox: 0, oz: 0 };
    this.frames = []; this.fx = [];
    this.lastT = -1; this.playT = null; this.rate = 1; this.heardAt = 0; this.drawnAt = 0;
    this.face = 0; this.walked = 0; this.camera = null;
    this.calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }

  // ---------- playback ----------
  feed(sim) {
    if (!sim || !sim.player) return;
    const now = performance.now();
    if (sim.episode !== this.episode || sim.t < this.lastT - 0.01) {
      this.episode = sim.episode; this.startedAt = now;
      this.frames = []; this.fx = []; this.lastT = -1; this.playT = null; this.camera = null;
      this.rate = Number(sim.speed) || 1;
    }
    const before = this.lastT;
    const p = sim.player;
    const steps = sim.frames || [[sim.t, p.x, p.z, sim.enemies.map((e) => [e.id, e.x, e.z, e.heading])]];
    for (const f of steps) if (f[0] > this.lastT) { this.frames.push(f); this.lastT = f[0]; }
    if (this.lastT > before) {
      const gap = (now - this.heardAt) / 1000;
      if (before >= 0 && gap < 1) this.rate += ((this.lastT - before) / gap - this.rate) * 0.15;
      this.heardAt = now;
    }
    if (this.frames.length > 900) this.frames.splice(0, 300);
  }

  addFx(e) {
    this.fx.push({ ...e, born: null });
    if (this.fx.length > 60) this.fx.shift();
  }

  /** Positions at the playback clock, between two recorded steps. */
  play(sim, dt, now) {
    const fr = this.frames;
    if (!fr.length) return sim;
    if (this.playT === null) this.playT = fr[0][0];
    const target = Math.min(this.lastT, this.lastT + this.rate * ((now - this.heardAt) / 1000 - LAG));
    let t = this.playT + this.rate * dt;
    t += (target - t) * Math.min(1, dt * 3);
    this.playT = Math.min(this.lastT, Math.max(this.playT, t));
    let i = fr.length - 1;
    while (i > 0 && fr[i][0] > this.playT) i--;
    const a = fr[i], b = fr[Math.min(i + 1, fr.length - 1)];
    const k = b[0] > a[0] ? Math.min(1, (this.playT - a[0]) / (b[0] - a[0])) : 0;
    const mix = (ax, az, bx, bz) => Math.hypot(bx - ax, bz - az) > 3 ? [ax, az] : [ax + (bx - ax) * k, az + (bz - az) * k];
    const [x, z] = mix(a[1], a[2], b[1], b[2]);
    const back = fr[Math.max(0, i - 2)];
    const dx = b[1] - back[1], dz = b[2] - back[2];
    if (Math.hypot(dx, dz) > 0.08) this.face = turn(this.face, Math.atan2(dx, dz), 1 - Math.exp(-dt * 12));
    if (this.lastPos) this.walked += Math.min(1, Math.hypot(x - this.lastPos[0], z - this.lastPos[1]));
    this.lastPos = [x, z];
    const from = new Map(a[3].map((e) => [e[0], e])), to = new Map(b[3].map((e) => [e[0], e]));
    return {
      ...sim, player: { ...sim.player, x, z },
      enemies: (sim.enemies || []).map((e) => {
        const p = from.get(e.id), q = to.get(e.id);
        if (!p || !q) return e;
        const [ex, ez] = mix(p[1], p[2], q[1], q[2]);
        return { ...e, x: ex, z: ez, heading: turn(p[3], q[3], k) };
      }),
    };
  }

  // ---------- camera ----------
  resize() {
    const rect = this.canvas.getBoundingClientRect();
    this.dpr = Math.min(2, window.devicePixelRatio || 1);
    this.cw = Math.max(1, Math.round(rect.width));
    this.ch = Math.max(1, Math.round(rect.height));
    const pw = Math.round(this.cw * this.dpr), ph = Math.round(this.ch * this.dpr);
    if (this.canvas.width !== pw || this.canvas.height !== ph) { this.canvas.width = pw; this.canvas.height = ph; }
  }

  /** Room the HUD needs on each side of the map. */
  insets() {
    return this.cw > 980 ? { l: 180, r: 316, t: 84, b: 176 } : { l: 18, r: 18, t: 22, b: 66 };
  }

  geometry(sim, mapInfo) {
    const cell = (sim && sim.cell) || (mapInfo && mapInfo.cell) || 0.5;
    const size = (sim && sim.size) || (mapInfo && mapInfo.size) || 0;
    const walls = (sim && sim.walls) || (mapInfo && mapInfo.walls) || [];
    const key = [size, cell, walls.length, String(walls[0]), String(walls[walls.length - 1]),
      (sim && sim.map_source) || (mapInfo && mapInfo.source) || ""].join("|");
    if (key !== this.geomKey || !this.geom) {
      this.geomKey = key;
      this.geom = computeWalkableGeometry(walls, size, cell);
      this.boundsKey = "";
      this.floor = new Path2D();
      if (this.geom.freeCount) {
        for (const loop of floorOutline(this.geom)) {
          const mid = (a, b) => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
          this.floor.moveTo(...mid(loop[loop.length - 1], loop[0]));
          loop.forEach((p, i) => this.floor.quadraticCurveTo(...p, ...mid(p, loop[(i + 1) % loop.length])));
          this.floor.closePath();
        }
      }
    }
    return this.geom;
  }

  viewPoint(x, z) { return this.rotate90 ? { u: z, v: x } : { u: x, v: z }; }
  fromView(u, v) { return this.rotate90 ? { x: v, z: u } : { x: u, z: v }; }

  layout(sim, mapInfo, dt = 0) {
    const geom = this.geometry(sim, mapInfo);
    const g = geom.bounds || { xmin: 0, zmin: 0, xmax: 10, zmax: 10 };
    const b = { xmin: g.xmin - 0.6, zmin: g.zmin - 0.6, xmax: g.xmax + 0.6, zmax: g.zmax + 0.6 };
    const vb = this.rotate90 ? { xmin: b.zmin, zmin: b.xmin, xmax: b.zmax, zmax: b.xmax } : b;
    const key = [b.xmin, b.zmin, b.xmax, b.zmax, this.rotate90, this.cw, this.ch].join("|");
    if (key !== this.boundsKey) {
      this.boundsKey = key;
      const m = this.insets();
      const base = computeUniformTransform(vb, Math.max(80, this.cw - m.l - m.r), Math.max(80, this.ch - m.t - m.b), 0);
      this.base = { scale: base.scale, ox: base.ox + m.l, oz: base.oz + m.t };
    }
    const scale = this.base.scale * this.zoom;
    let ox = this.base.ox + this.panX, oz = this.base.oz + this.panY;
    if (this.follow && sim && sim.player) {
      const pv = this.viewPoint(sim.player.x, sim.player.z), m = this.insets();
      const k = this.camera && !this.calm ? 1 - Math.exp(-dt * 6) : 1;
      const c = this.camera || pv;
      this.camera = { u: c.u + (pv.u - c.u) * k, v: c.v + (pv.v - c.v) * k };
      ox = (this.cw + m.l - m.r) / 2 - this.camera.u * scale;
      oz = (this.ch + m.t - m.b) / 2 - this.camera.v * scale;
    }
    this.transform = { scale, ox, oz };
  }

  toScreen(x, z) {
    const t = this.transform, p = this.viewPoint(x, z);
    return [t.ox + p.u * t.scale, t.oz + p.v * t.scale];
  }

  screenToWorld(sx, sy) {
    const t = this.transform;
    return t.scale ? this.fromView((sx - t.ox) / t.scale, (sy - t.oz) / t.scale) : null;
  }

  /** Angle on screen of a world heading (0 = +z). */
  screenAngle(h) {
    return this.rotate90 ? Math.atan2(Math.sin(h), Math.cos(h)) : Math.atan2(Math.cos(h), Math.sin(h));
  }

  fit() { this.zoom = 1; this.panX = 0; this.panY = 0; this.follow = false; }
  setFollow(on) { this.follow = !!on; this.camera = null; if (this.follow) this.zoom = Math.max(this.zoom, 2); }
  setRotation(on) { this.rotate90 = !!on; this.panX = 0; this.panY = 0; this.camera = null; this.boundsKey = ""; }

  zoomAt(sx, sy, factor) {
    const nextZoom = clamp(this.zoom * factor, 0.5, 16);
    if (this.follow) { this.zoom = nextZoom; return; }
    const w = this.screenToWorld(sx, sy);
    if (!w) return;
    const p = this.viewPoint(w.x, w.z), nextScale = this.base.scale * nextZoom;
    this.zoom = nextZoom;
    this.panX = sx - p.u * nextScale - this.base.ox;
    this.panY = sy - p.v * nextScale - this.base.oz;
  }

  panBy(dx, dy) { if (!this.follow) { this.panX += dx; this.panY += dy; } }

  pick(sx, sy) {
    const sim = this.view;
    if (!sim) return null;
    let best = null, bestD = 24;
    const consider = (p, sel) => {
      const [x, y] = this.toScreen(p.x, p.z), d = Math.hypot(x - sx, y - sy);
      if (d < bestD) { bestD = d; best = sel; }
    };
    for (const e of sim.enemies || []) consider(e, { kind: "enemy", id: e.id });
    if (sim.player) consider(sim.player, { kind: "agent" });
    if (sim.extraction) consider({ x: sim.extraction[0], z: sim.extraction[1] }, { kind: "extraction" });
    return best;
  }

  // ---------- drawing ----------
  draw(sim, mapInfo, opts, selected) {
    const now = performance.now(), dt = Math.min(0.1, (now - this.drawnAt) / 1000);
    this.drawnAt = now;
    this.resize();
    if (sim && sim.player) sim = this.play(sim, dt, now);
    this.view = sim;
    this.layout(sim, mapInfo, dt);
    const { ctx, dpr, cw, ch } = this, { scale, ox, oz } = this.transform;
    const screen = () => ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    screen();
    ctx.fillStyle = C.void;
    ctx.fillRect(0, 0, cw, ch);
    if (this.geom && this.geom.freeCount) this.drawFloor(ctx, opts, scale, ox, oz, dpr);
    screen();
    if (!sim || !sim.player) return;
    const enemies = sim.enemies || [], taken = [];
    if (opts.extraction && sim.extraction) this.drawPad(ctx, sim, scale);
    if (opts.trail) this.drawTrail(ctx, sim, scale);
    if (opts.cones) for (const e of enemies) if (!(e.stun > 0) && !BLIND.has(e.type)) this.drawCone(ctx, e, sim.player, scale);
    const dropped = sim.loot && sim.loot.dropped;
    // Everything still lying around, bigger when worth more; the one being fetched stands out.
    for (const [x, z, v] of sim.floor_loot || []) {
      const target = dropped && !sim.player.carrying && Math.hypot(dropped.x - x, dropped.z - z) < 0.2;
      if (!target) this.drawLoot(ctx, ...this.toScreen(x, z), clamp((0.1 + v / 25000) * scale, 3, 9), 0.75);
    }
    if (dropped) this.drawLoot(ctx, ...this.toScreen(dropped.x, dropped.z), clamp(0.3 * scale, 6, 14));

    for (const e of enemies) {
      const [x, y] = this.toScreen(e.x, e.z);
      const r = clamp((0.42 + 0.3 * Math.sqrt((e.max_hp || 150) / 600)) * scale, 9, 34);
      e.r = r;
      if (selected && selected.kind === "enemy" && selected.id === e.id) this.ring(ctx, x, y, r + 6);
      const mood = e.stun > 0 ? "stunned" : e.alerted ? "hunting" : "calm";
      this.drawBody(ctx, x, y, r, this.screenAngle(e.heading || 0), { stunned: C.stun, hunting: C.bad, calm: C.enemy }[mood], mood);
      if (e.hp < e.max_hp) {
        const w = Math.max(28, r * 2);
        ctx.fillStyle = C.ink;
        ctx.beginPath(); ctx.roundRect(x - w / 2 - 1.5, y + r + 5, w + 3, 7, 3.5); ctx.fill();
        ctx.fillStyle = C.cream;
        ctx.beginPath(); ctx.roundRect(x - w / 2, y + r + 6.5, Math.max(4, w * clamp(e.hp / e.max_hp, 0, 1)), 4, 2); ctx.fill();
      }
    }

    const p = sim.player, [px, py] = this.toScreen(p.x, p.z);
    const pr = clamp(0.42 * scale, 9, 26) * (p.crawling ? 0.7 : p.crouching ? 0.85 : 1);
    const a = this.screenAngle(this.face);
    if (selected && selected.kind === "agent") this.ring(ctx, px, py, pr + 6);
    const hop = this.calm || p.crawling ? 0 : Math.abs(Math.sin(this.walked * 3.2)) * pr * 0.16;
    if (sim.weapon && sim.weapon.in_hand) {
      ctx.strokeStyle = C.ink; ctx.lineWidth = Math.max(4, pr * 0.3); ctx.lineCap = "round";
      ctx.beginPath(); ctx.moveTo(px, py); ctx.lineTo(px + Math.cos(a) * pr * 2.1, py + Math.sin(a) * pr * 2.1); ctx.stroke();
    }
    this.drawBody(ctx, px, py - hop, pr, a, C.cream, p.option === "KNOCKED" ? "stunned" : "robot");
    if (p.carrying) this.drawLoot(ctx, px + Math.cos(a) * pr * 1.5, py - hop + Math.sin(a) * pr * 1.5, pr * 0.55);

    if (opts.labels) {
      taken.push([px - pr, py - pr, px + pr, py + pr]);  // names never cover the robot
      this.label(ctx, "Robot", px, py, pr + 8, C.cream, taken);
      for (const e of enemies) {
        const [x, y] = this.toScreen(e.x, e.z);
        this.label(ctx, labelType(e.type), x, y, e.r + (e.hp < e.max_hp ? 16 : 8), e.stun > 0 ? C.stunSoft : e.alerted ? C.badSoft : C.cream, taken);
      }
      if (dropped) this.label(ctx, `$${Math.round(dropped.value).toLocaleString("en-US")}`, ...this.toScreen(dropped.x, dropped.z), 14, C.loot, taken);
      if (sim.extraction) this.label(ctx, "Extraction", ...this.toScreen(...sim.extraction), 1.3 * scale + 6, C.loot, taken);
    }
    if (opts.fx) this.drawFx(ctx, scale, now);

    // A new round fades in instead of popping.
    const age = (now - this.startedAt) / 350;
    if (age < 1 && !this.calm) { ctx.globalAlpha = 1 - age; ctx.fillStyle = C.void; ctx.fillRect(0, 0, cw, ch); ctx.globalAlpha = 1; }
  }

  drawFloor(ctx, opts, scale, ox, oz, dpr) {
    const s = scale * dpr, r = this.rotate90;
    const world = (dy = 0) => ctx.setTransform(r ? 0 : s, r ? s : 0, r ? s : 0, r ? 0 : s, ox * dpr, (oz + dy) * dpr);
    ctx.lineJoin = "round";
    world();
    if (opts.walls) { ctx.strokeStyle = C.wall; ctx.lineWidth = 0.7; ctx.stroke(this.floor); }
    ctx.fillStyle = C.floor;
    ctx.fill(this.floor, "evenodd");
    ctx.save();
    ctx.clip(this.floor, "evenodd");
    world(0.22 * scale);  // walls throw a short shadow onto the floor
    ctx.strokeStyle = C.shade; ctx.lineWidth = 0.55;
    ctx.stroke(this.floor);
    world();
    const b = this.geom.bounds, step = opts.navmesh ? this.geom.cell : opts.grid ? 1 : 0;
    if (step) {
      ctx.strokeStyle = "rgba(60,38,18,0.2)"; ctx.lineWidth = 1 / scale;
      ctx.beginPath();
      for (let x = b.xmin; x <= b.xmax; x += step) { ctx.moveTo(x, b.zmin); ctx.lineTo(x, b.zmax); }
      for (let z = b.zmin; z <= b.zmax; z += step) { ctx.moveTo(b.xmin, z); ctx.lineTo(b.xmax, z); }
      ctx.stroke();
    }
    ctx.restore();
  }

  /** What an enemy can see: 10 m, cut off by walls. */
  drawCone(ctx, e, player, scale) {
    const half = Math.acos(player.crouching ? 0.6 : 0.4), { n, cell, blocked } = this.geom;
    const [x, y] = this.toScreen(e.x, e.z);
    ctx.beginPath();
    ctx.moveTo(x, y);
    for (let i = 0; i <= 64; i++) {
      const h = e.heading - half + (2 * half * i) / 64, dx = Math.sin(h), dz = Math.cos(h);
      let d = 0.25;
      while (d < 10) {
        const cx = Math.floor((e.x + dx * d) / cell), cz = Math.floor((e.z + dz * d) / cell);
        if (cx < 0 || cz < 0 || cx >= n || cz >= n || blocked[cz * n + cx]) break;
        d += 0.2;
      }
      ctx.lineTo(...this.toScreen(e.x + dx * d, e.z + dz * d));
    }
    ctx.closePath();
    const rgb = e.alerted ? "216,64,44" : "52,34,24", g = ctx.createRadialGradient(x, y, 0, x, y, 10 * scale);
    g.addColorStop(0, `rgba(${rgb},${e.alerted ? 0.55 : 0.34})`);
    g.addColorStop(1, `rgba(${rgb},0.04)`);
    ctx.fillStyle = g;
    ctx.fill();
  }

  drawTrail(ctx, sim, scale) {
    const late = Math.max(0, Math.round((sim.t - this.playT) / 0.1));
    const pts = (sim.trail || []).slice(-160 - late, late ? -late : undefined);
    ctx.lineCap = "round"; ctx.lineJoin = "round";
    ctx.lineWidth = clamp(0.16 * scale, 2, 6);
    for (let i = 0; i + 1 < pts.length; i += 16) {  // older parts fade out
      ctx.strokeStyle = `rgba(255,250,240,${(0.6 * (i + 16)) / Math.max(160, pts.length)})`;
      ctx.beginPath();
      pts.slice(i, i + 17).forEach((p, j) => { const [x, y] = this.toScreen(p[0], p[1]); if (j) ctx.lineTo(x, y); else ctx.moveTo(x, y); });
      ctx.stroke();
    }
  }

  drawPad(ctx, sim, scale) {
    const [x, y] = this.toScreen(...sim.extraction), r = 1.3 * scale;
    const total = { Warning: 3, Extracting: 5 }[sim.extraction_state];
    ctx.fillStyle = "rgba(42,31,24,0.8)";
    ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.fill();
    ctx.lineWidth = Math.max(3, 0.2 * scale);
    ctx.strokeStyle = total ? "rgba(255,210,63,0.3)" : C.loot;
    ctx.beginPath(); ctx.arc(x, y, r * 0.8, 0, Math.PI * 2); ctx.stroke();
    if (total) {
      const done = 1 - clamp(sim.extraction_t / total, 0, 1);
      ctx.strokeStyle = C.loot;
      ctx.beginPath(); ctx.arc(x, y, r * 0.8, -Math.PI / 2, -Math.PI / 2 + done * Math.PI * 2); ctx.stroke();
    }
    ctx.font = `600 ${r * 1.1}px ${DISPLAY}`; ctx.textAlign = "center"; ctx.fillStyle = C.loot;
    ctx.fillText("$", x, y + r * 0.36);
  }

  drawLoot(ctx, x, y, r, alpha = 1) {
    ctx.globalAlpha = alpha;
    ctx.fillStyle = C.loot; ctx.strokeStyle = C.ink; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.roundRect(x - r, y - r, r * 2, r * 2, r * 0.45); ctx.fill(); ctx.stroke();
    ctx.globalAlpha = 1;
  }

  ring(ctx, x, y, r) {
    ctx.strokeStyle = C.cream; ctx.lineWidth = 2.5;
    ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.stroke();
  }

  /** A round body whose eyes look where it is heading. */
  drawBody(ctx, x, y, r, a, color, mood) {
    ctx.fillStyle = "rgba(42,24,10,0.35)";
    ctx.beginPath(); ctx.ellipse(x, y + r * 0.55, r * 1.05, r * 0.7, 0, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = color; ctx.strokeStyle = C.ink; ctx.lineWidth = Math.max(2, r * 0.16);
    ctx.beginPath(); ctx.roundRect(x - r, y - r, r * 2, r * 2, mood === "robot" ? r * 0.75 : r * 0.95); ctx.fill(); ctx.stroke();
    const ex = Math.cos(a) * r * 0.34, ey = Math.sin(a) * r * 0.34, white = mood === "robot" ? "#fff" : C.cream;
    for (const side of [-1, 1]) {
      const cx = x + ex + side * r * 0.36, cy = y + ey - r * 0.08, er = r * 0.29;
      if (mood === "stunned") {
        ctx.strokeStyle = color === C.cream ? C.ink : C.cream; ctx.lineWidth = Math.max(1.5, r * 0.13); ctx.lineCap = "round";
        ctx.beginPath();
        ctx.moveTo(cx - er * 0.6, cy - er * 0.6); ctx.lineTo(cx + er * 0.6, cy + er * 0.6);
        ctx.moveTo(cx + er * 0.6, cy - er * 0.6); ctx.lineTo(cx - er * 0.6, cy + er * 0.6);
        ctx.stroke();
        continue;
      }
      ctx.fillStyle = white;
      ctx.beginPath(); ctx.arc(cx, cy, er, 0, Math.PI * 2); ctx.fill();
      if (mood === "robot") { ctx.lineWidth = Math.max(1.2, r * 0.09); ctx.strokeStyle = C.ink; ctx.stroke(); }
      ctx.fillStyle = C.ink;
      ctx.beginPath(); ctx.arc(cx + Math.cos(a) * er * 0.4, cy + Math.sin(a) * er * 0.4, er * 0.5, 0, Math.PI * 2); ctx.fill();
      if (mood === "hunting") {
        ctx.strokeStyle = C.ink; ctx.lineWidth = Math.max(2, r * 0.15); ctx.lineCap = "round";
        ctx.beginPath(); ctx.moveTo(cx - side * er, cy - er * 0.6); ctx.lineTo(cx + side * er, cy - er * 1.3); ctx.stroke();
      }
    }
  }

  /** Outlined text above the thing, or below it when the space above is taken. */
  label(ctx, text, x, y, gap, color, taken) {
    ctx.font = `600 14px ${FONT}`; ctx.textAlign = "center";
    const w = ctx.measureText(text).width / 2 + 4;
    for (const ty of [y - gap, y + gap + 11, y - gap - 16, y + gap + 27]) {
      const box = [x - w, ty - 12, x + w, ty + 4];
      if (taken.some((b) => box[0] < b[2] && box[2] > b[0] && box[1] < b[3] && box[3] > b[1])) continue;
      taken.push(box);
      this.outlined(ctx, text, x, ty, color);
      return;
    }
  }

  outlined(ctx, text, x, y, color) {
    ctx.lineJoin = "round"; ctx.lineWidth = 4; ctx.strokeStyle = C.ink; ctx.strokeText(text, x, y);
    ctx.fillStyle = color; ctx.fillText(text, x, y);
  }

  /** Short-lived marks: shots, throws, loud noises, damage numbers. */
  drawFx(ctx, scale, now) {
    this.fx = this.fx.filter((f) => f.born === null || now - f.born < FX_MS);
    for (const f of this.fx) {
      if (f.born === null) { if (f.t > this.playT + 0.05) continue; f.born = now; }
      const age = (now - f.born) / FX_MS, ease = 1 - (1 - age) ** 3, [x, y] = this.toScreen(f.x, f.z);
      ctx.globalAlpha = 1 - age * age;
      if (f.kind === "noise") {
        ctx.globalAlpha = 0.45 * (1 - age);
        ctx.strokeStyle = C.cream; ctx.lineWidth = 2;
        ctx.beginPath(); ctx.arc(x, y, f.r * scale * (this.calm ? 1 : ease), 0, Math.PI * 2); ctx.stroke();
      } else if (f.fx !== undefined) {
        const [x0, y0] = this.toScreen(f.fx, f.fz);
        ctx.strokeStyle = f.kind === "shot" ? C.cream : C.loot; ctx.lineWidth = f.kind === "shot" ? 3 : 2.5; ctx.lineCap = "round";
        ctx.setLineDash(f.kind === "throw" ? [1, 8] : []);
        ctx.beginPath(); ctx.moveTo(x0, y0); ctx.lineTo(x, y); ctx.stroke();
        ctx.setLineDash([]);
      } else if (f.v !== 0) {
        const text = { deliver: `+$${Number(f.v).toLocaleString("en-US")}`, pickup: `$${Number(f.v).toLocaleString("en-US")}`, hurt: `-${f.v}`, heal: `+${f.v}`, hit: `${f.v}`, kill: "DEAD", knocked: "KNOCKED OVER" }[f.kind];
        if (!text) continue;
        ctx.font = `600 ${f.kind === "knocked" ? 22 : 30}px ${DISPLAY}`; ctx.textAlign = "center";
        this.outlined(ctx, text, x, y - 30 - (f.kind === "kill" ? 26 : 0) - (this.calm ? 0 : ease * 26),
          { hurt: C.badSoft, knocked: C.badSoft, heal: C.good }[f.kind] || C.loot);
      }
    }
    ctx.globalAlpha = 1;
  }
}
