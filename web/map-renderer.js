// Map renderer for RepoSim. World coordinates are metres on the real NavMesh
// dump; X and Z always share one uniform scale so geometry is not distorted.
// Inaccessible space is background; walkable NavMesh cells form the floor
// footprint. Camera can rotate 90 degrees while preserving world coordinates.

import { labelType } from "./labels.js";

export const COLORS = {
  bg: "#0f131a", panel: "#161b24", floor: "#2a3343", obstacle: "#1a212c",
  text: "#edf0f4", muted: "#a0abba", agent: "#5fd6a0", loot: "#f2c14e",
  enemy: "#b7c0cd", bad: "#ff7466", stun: "#86b6ff",
};
const FONT = "Geist, -apple-system, sans-serif";
const FX_MS = 1500;  // wall clock, so a hit stays readable at 16x speed

function enemyColor(e) {
  return e.stun > 0 ? COLORS.stun : e.alerted ? COLORS.bad : COLORS.enemy;
}

function hexToRgb(hex) {
  return [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16)).join(",");
}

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

function niceStep(minPx, scale) {
  const steps = [0.5, 1, 2, 5, 10, 20, 50, 100];
  for (const s of steps) if (s * scale >= minPx) return s;
  return steps[steps.length - 1];
}

function polygon(ctx, x, y, r, n, rot = 0) {
  ctx.beginPath();
  for (let i = 0; i < n; i++) {
    const a = rot + (i * Math.PI * 2) / n;
    const px = x + Math.cos(a) * r;
    const py = y + Math.sin(a) * r;
    if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
  }
  ctx.closePath();
}

function drawEnemyShape(ctx, type, x, y, r) {
  switch (type) {
    case "gnome": ctx.beginPath(); ctx.arc(x, y, r * 0.72, 0, Math.PI * 2); break;
    case "robe": polygon(ctx, x, y, r * 1.08, 4, Math.PI / 4); break;
    case "headman": polygon(ctx, x, y, r * 0.95, 4, 0); break;
    case "huntsman": polygon(ctx, x, y, r * 1.15, 3, -Math.PI / 2); break;
    case "snatcher": polygon(ctx, x, y, r * 1.08, 6, 0); break;
    case "cleanup": polygon(ctx, x, y, r * 1.15, 3, Math.PI / 2); break;
    case "bella": polygon(ctx, x, y, r * 1.1, 4, 0); break;
    default: polygon(ctx, x, y, r, 8, Math.PI / 8);
  }
}

export class MapRenderer {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.dpr = 1;
    this.cw = 1;
    this.ch = 1;
    this.zoom = 1;
    this.panX = 0;
    this.panY = 0;
    this.follow = false;
    this.rotate90 = false;
    this.base = { scale: 1, ox: 0, oz: 0 };
    this.boundsKey = "";
    this.geomKey = "";
    this.geom = null;
    this.transform = { scale: 1, ox: 0, oz: 0 };
    this.fx = [];
    this.shown = new Map();
    this.lastDraw = 0;
    this.calm = !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  }

  addFx(e) {
    this.fx.push({ ...e, born: performance.now() });
    if (this.fx.length > 60) this.fx.shift();
  }

  /** The feed arrives about nine times a second; glide between frames. */
  smooth(sim, episode) {
    const now = performance.now();
    const k = 1 - Math.exp(-Math.min(200, now - this.lastDraw) / 80);
    this.lastDraw = now;
    if (episode !== this.shownEpisode) { this.shown.clear(); this.shownEpisode = episode; }
    const glide = (key, p) => {
      const s = this.shown.get(key);
      const jump = !s || this.calm || Math.hypot(p.x - s.x, p.z - s.z) > 4;
      const at = jump ? { x: p.x, z: p.z } : { x: s.x + (p.x - s.x) * k, z: s.z + (p.z - s.z) * k };
      this.shown.set(key, at);
      return { ...p, ...at };
    };
    return {
      ...sim, player: glide("player", sim.player),
      enemies: (sim.enemies || []).map((e, i) => glide(`${i}${e.type}`, e)),
    };
  }

  resize() {
    const rect = this.canvas.getBoundingClientRect();
    this.dpr = Math.min(2, window.devicePixelRatio || 1);
    this.cw = Math.max(1, Math.round(rect.width));
    this.ch = Math.max(1, Math.round(rect.height));
    const pw = Math.round(this.cw * this.dpr), ph = Math.round(this.ch * this.dpr);
    if (this.canvas.width !== pw || this.canvas.height !== ph) {
      this.canvas.width = pw;
      this.canvas.height = ph;
    }
  }

  geometry(sim, mapInfo) {
    const cell = (sim && sim.cell) || (mapInfo && mapInfo.cell) || 0.5;
    const size = (sim && sim.size) || (mapInfo && mapInfo.size) || 0;
    const walls = (sim && sim.walls) || (mapInfo && mapInfo.walls) || [];
    const first = walls.length ? walls[0].join(",") : "";
    const last = walls.length ? walls[walls.length - 1].join(",") : "";
    const key = [size, cell, walls.length, first, last,
      (sim && sim.map_source) || (mapInfo && mapInfo.source) || ""].join("|");
    if (key !== this.geomKey || !this.geom) {
      this.geomKey = key;
      this.geom = computeWalkableGeometry(walls, size, cell);
      this.boundsKey = "";
    }
    return this.geom;
  }

  bounds(sim, mapInfo) {
    const geom = this.geometry(sim, mapInfo);
    const b = geom.bounds || { xmin: 0, zmin: 0, xmax: 10, zmax: 10 };
    const m = 1.1;
    return { xmin: b.xmin - m, zmin: b.zmin - m, xmax: b.xmax + m, zmax: b.zmax + m };
  }

  viewPoint(x, z) {
    return this.rotate90 ? { u: z, v: x } : { u: x, v: z };
  }

  fromView(u, v) {
    return this.rotate90 ? { x: v, z: u } : { x: u, z: v };
  }

  viewBounds(b) {
    return this.rotate90
      ? { xmin: b.zmin, zmin: b.xmin, xmax: b.zmax, zmax: b.xmax }
      : b;
  }

  layout(sim, mapInfo) {
    const b = this.bounds(sim, mapInfo);
    const vb = this.viewBounds(b);
    const key = [b.xmin, b.zmin, b.xmax, b.zmax, this.rotate90 ? 1 : 0, this.cw, this.ch].join("|");
    if (key !== this.boundsKey) {
      this.boundsKey = key;
      this.base = computeUniformTransform(vb, this.cw, this.ch, this.cw > 700 ? 44 : 22);
    }
    const scale = this.base.scale * this.zoom;
    let ox = this.base.ox + this.panX;
    let oz = this.base.oz + this.panY;
    if (this.follow && sim && sim.player) {
      const pv = this.viewPoint(sim.player.x, sim.player.z);
      ox = this.cw / 2 - pv.u * scale;
      oz = this.ch / 2 - pv.v * scale;
    }
    this.transform = {
      scale, ox, oz,
      bounds: b, viewBounds: vb,
      geom: this.geometry(sim, mapInfo),
    };
    return this.transform;
  }

  toScreen(x, z) {
    const t = this.transform;
    const p = this.viewPoint(x, z);
    return [t.ox + p.u * t.scale, t.oz + p.v * t.scale];
  }

  screenToWorld(sx, sy) {
    const t = this.transform;
    if (!t.scale) return null;
    const u = (sx - t.ox) / t.scale;
    const v = (sy - t.oz) / t.scale;
    return this.fromView(u, v);
  }

  screenRect(x0, z0, x1, z1) {
    const [ax, ay] = this.toScreen(x0, z0);
    const [bx, by] = this.toScreen(x1, z1);
    return {
      x: Math.min(ax, bx), y: Math.min(ay, by),
      w: Math.abs(bx - ax), h: Math.abs(by - ay),
    };
  }

  snapPx(v) {
    return Math.round(v * this.dpr) / this.dpr;
  }

  fillRectSnapped(x, y, w, h) {
    const x0 = this.snapPx(x), y0 = this.snapPx(y);
    const x1 = this.snapPx(x + w), y1 = this.snapPx(y + h);
    if (x1 > x0 && y1 > y0) this.ctx.fillRect(x0, y0, x1 - x0, y1 - y0);
  }

  fit() {
    this.zoom = 1;
    this.panX = 0;
    this.panY = 0;
    this.follow = false;
  }

  setFollow(on) {
    this.follow = !!on;
    if (this.follow) this.zoom = Math.max(this.zoom, 2.0);
  }

  setRotation(on) {
    this.rotate90 = !!on;
    this.panX = 0;
    this.panY = 0;
    this.boundsKey = "";
  }

  zoomAt(sx, sy, factor) {
    const nextZoom = clamp(this.zoom * factor, 0.5, 16);
    if (this.follow) {
      this.zoom = nextZoom;
      return;
    }
    const w = this.screenToWorld(sx, sy);
    if (!w) return;
    const p = this.viewPoint(w.x, w.z);
    const nextScale = this.base.scale * nextZoom;
    this.zoom = nextZoom;
    this.panX = sx - p.u * nextScale - this.base.ox;
    this.panY = sy - p.v * nextScale - this.base.oz;
  }

  panBy(dx, dy) {
    if (this.follow) return;
    this.panX += dx;
    this.panY += dy;
  }

  pick(sx, sy, sim, mapInfo) {
    if (!sim) return null;
    let best = null;
    let bestD = 16;
    const consider = (dist, sel) => {
      if (dist < bestD) { bestD = dist; best = sel; }
    };
    const enemies = Array.isArray(sim.enemies) ? sim.enemies : [];
    enemies.forEach((e, i) => {
      const [x, y] = this.toScreen(e.x, e.z);
      consider(Math.hypot(x - sx, y - sy), { kind: "enemy", idx: i });
    });
    if (sim.player) {
      const [x, y] = this.toScreen(sim.player.x, sim.player.z);
      consider(Math.hypot(x - sx, y - sy) - 1, { kind: "agent" });
    }
    const ext = sim.extraction || (mapInfo && mapInfo.extraction);
    if (ext) {
      const [x, y] = this.toScreen(ext[0], ext[1]);
      consider(Math.hypot(x - sx, y - sy), { kind: "extraction" });
    }
    return best;
  }

  draw(sim, mapInfo, opts, selected) {
    if (sim && sim.player) sim = this.smooth(sim, sim.episode);
    this.resize();
    const ctx = this.ctx;
    const { cw, ch, dpr } = this;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.imageSmoothingEnabled = false;
    ctx.fillStyle = COLORS.bg;
    ctx.fillRect(0, 0, cw, ch);

    this.layout(sim, mapInfo);
    const t = this.transform;
    const geom = t.geom;
    const scale = t.scale;

    // Walkable NavMesh footprint (merged horizontal runs of free cells).
    if (geom && geom.runs.length) {
      ctx.fillStyle = COLORS.floor;
      for (const r of geom.runs) {
        const sr = this.screenRect(r[0], r[1], r[2], r[3]);
        this.fillRectSnapped(sr.x, sr.y, sr.w, sr.h);
      }
      if (opts.navmesh && geom.n) {
        const vb = this.viewBounds(geom.bounds);
        ctx.save();
        ctx.beginPath();
        for (const r of geom.runs) {
          const sr = this.screenRect(r[0], r[1], r[2], r[3]);
          const x0 = this.snapPx(sr.x), y0 = this.snapPx(sr.y);
          const x1 = this.snapPx(sr.x + sr.w), y1 = this.snapPx(sr.y + sr.h);
          if (x1 > x0 && y1 > y0) ctx.rect(x0, y0, x1 - x0, y1 - y0);
        }
        ctx.clip();
        ctx.strokeStyle = "rgba(200,215,225,0.18)";
        ctx.lineWidth = 1;
        ctx.beginPath();
        for (let u = vb.xmin; u <= vb.xmax + 1e-6; u += geom.cell) {
          const px = Math.round(t.ox + u * scale) + 0.5;
          const y0 = t.oz + vb.zmin * scale;
          const y1 = t.oz + vb.zmax * scale;
          ctx.moveTo(px, y0); ctx.lineTo(px, y1);
        }
        for (let v = vb.zmin; v <= vb.zmax + 1e-6; v += geom.cell) {
          const py = Math.round(t.oz + v * scale) + 0.5;
          const x0 = t.ox + vb.xmin * scale;
          const x1 = t.ox + vb.xmax * scale;
          ctx.moveTo(x0, py); ctx.lineTo(x1, py);
        }
        ctx.stroke();
        ctx.restore();
      }
      // Wall strips along the navigable footprint edge.
      if (opts.walls && geom.wallRuns && geom.wallRuns.length) {
        ctx.fillStyle = COLORS.obstacle;
        for (const w of geom.wallRuns) {
          const sr = this.screenRect(w[0], w[1], w[2], w[3]);
          this.fillRectSnapped(sr.x, sr.y, sr.w, sr.h);
        }
      }
      // Thin navigable-boundary outline (actual free-cell edges).
      if (geom.boundarySegments && geom.boundarySegments.length) {
        ctx.strokeStyle = "rgba(160,176,200,0.42)";
        ctx.lineWidth = 1;
        ctx.beginPath();
        for (const seg of geom.boundarySegments) {
          const [x1, y1] = this.toScreen(seg[0], seg[1]);
          const [x2, y2] = this.toScreen(seg[2], seg[3]);
          ctx.moveTo(this.snapPx(x1), this.snapPx(y1));
          ctx.lineTo(this.snapPx(x2), this.snapPx(y2));
        }
        ctx.stroke();
      }
    }

    // Optional subtle world grid, aligned to view coordinates.
    if (opts.grid) {
      const step = niceStep(34, scale);
      const vu0 = (0 - t.ox) / scale, vu1 = (cw - t.ox) / scale;
      const vv0 = (0 - t.oz) / scale, vv1 = (ch - t.oz) / scale;
      ctx.strokeStyle = "rgba(223,227,230,0.035)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      for (let u = Math.floor(vu0 / step) * step; u <= vu1; u += step) {
        const px = Math.round(t.ox + u * scale) + 0.5;
        ctx.moveTo(px, 0); ctx.lineTo(px, ch);
      }
      for (let v = Math.floor(vv0 / step) * step; v <= vv1; v += step) {
        const py = Math.round(t.oz + v * scale) + 0.5;
        ctx.moveTo(0, py); ctx.lineTo(cw, py);
      }
      ctx.stroke();
    }

    const enemies = (sim && Array.isArray(sim.enemies)) ? sim.enemies : [];
    const markers = [];
    let extLabel = null;

    // Vision cones: EnemyVision distance ~10 m, facing dot 0.4 / 0.6 crouch.
    if (opts.cones && sim && sim.player) {
      const dotThr = sim.player.crouching ? 0.6 : 0.4;
      const half = Math.acos(clamp(dotThr, -1, 1));
      const radius = 10.0 * scale;
      for (let i = 0; i < enemies.length; i++) {
        const e = enemies[i];
        if (e.stun > 0) continue;
        const [ex, ey] = this.toScreen(e.x, e.z);
        const heading = Number.isFinite(e.heading) ? e.heading : 0;
        const dx = Math.sin(heading), dz = Math.cos(heading);
        const du = this.rotate90 ? dz : dx;
        const dv = this.rotate90 ? dx : dz;
        const center = Math.atan2(dv, du);
        const isSel = selected && selected.kind === "enemy" && selected.idx === i;
        const rgb = hexToRgb(enemyColor(e));
        ctx.beginPath();
        ctx.moveTo(ex, ey);
        ctx.arc(ex, ey, radius, center - half, center + half);
        ctx.closePath();
        ctx.fillStyle = `rgba(${rgb},${isSel ? 0.15 : 0.055})`;
        ctx.fill();
        ctx.strokeStyle = `rgba(${rgb},${isSel ? 0.6 : 0.26})`;
        ctx.lineWidth = 1;
        ctx.stroke();
      }
    }

    // Trail
    if (opts.trail && sim && Array.isArray(sim.trail) && sim.trail.length > 1) {
      ctx.beginPath();
      sim.trail.forEach((p, i) => {
        const [x, y] = this.toScreen(p[0], p[1]);
        if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      });
      ctx.strokeStyle = "rgba(95,214,160,0.45)";
      ctx.lineWidth = 1.6;
      ctx.setLineDash([4, 3]);
      ctx.stroke();
      ctx.setLineDash([]);
    }

    // Extraction point
    const ext = sim && sim.extraction ? sim.extraction : (mapInfo && mapInfo.extraction);
    if (opts.extraction && ext) {
      const [x, y] = this.toScreen(ext[0], ext[1]);
      const sel = selected && selected.kind === "extraction";
      const active = sim && sim.extraction_state && !/idle/i.test(String(sim.extraction_state));
      const s = active ? 11 : 9;
      ctx.save();
      ctx.translate(x, y);
      ctx.rotate(Math.PI / 4);
      ctx.fillStyle = active ? "rgba(242,193,78,0.55)" : "rgba(242,193,78,0.3)";
      ctx.strokeStyle = sel ? "#fff0e0" : COLORS.loot;
      ctx.lineWidth = sel ? 2 : 1.5;
      ctx.fillRect(-s / 2, -s / 2, s, s);
      ctx.strokeRect(-s / 2, -s / 2, s, s);
      ctx.restore();
      extLabel = {
        x, y,
        text: active
          ? `Extraction · ${sim.extraction_state} ${Number(sim.extraction_t || 0).toFixed(1)}s`
          : "Extraction",
        selected: sel,
      };
      markers.push({ x0: x - 12, x1: x + 12, y0: y - 12, y1: y + 12 });
    }

    const selectedIdx = selected && selected.kind === "enemy" ? selected.idx : -1;

    // Enemy shapes
    for (let i = 0; i < enemies.length; i++) {
      const e = enemies[i];
      const [x, y] = this.toScreen(e.x, e.z);
      const isSel = i === selectedIdx;
      const col = enemyColor(e);
      const rad = clamp(0.55 * scale, 7, 13);
      const heading = Number.isFinite(e.heading) ? e.heading : 0;
      const dx = Math.sin(heading), dz = Math.cos(heading);
      const tip = this.toScreen(e.x + dx * ((rad + 5) / scale), e.z + dz * ((rad + 5) / scale));
      ctx.strokeStyle = col;
      ctx.globalAlpha = 0.85;
      ctx.lineWidth = 1.4;
      ctx.beginPath();
      ctx.moveTo(x, y);
      ctx.lineTo(tip[0], tip[1]);
      ctx.stroke();
      ctx.globalAlpha = 1;
      drawEnemyShape(ctx, e.type, x, y, rad);
      ctx.fillStyle = e.alerted ? col : COLORS.panel;
      ctx.fill();
      ctx.strokeStyle = col;
      ctx.lineWidth = e.alerted ? 2.2 : 1.5;
      ctx.stroke();
      if (e.alerted) {
        ctx.beginPath();
        ctx.arc(x, y, rad + 3.5, 0, Math.PI * 2);
        ctx.strokeStyle = "rgba(255,116,102,0.55)";
        ctx.lineWidth = 1;
        ctx.stroke();
      }
      if (e.aiming) {
        ctx.fillStyle = COLORS.loot;
        ctx.fillRect(x - 1.5, y - rad - 8, 3, 3);
      }
      if (e.stun > 0) {
        ctx.beginPath();
        ctx.arc(x, y, rad + 4, 0, Math.PI * 2);
        ctx.setLineDash([4, 4]);
        ctx.stroke();
        ctx.setLineDash([]);
      }
      if (e.max_hp && e.hp < e.max_hp) {
        const w = 30, by = y + rad + 6;
        ctx.fillStyle = COLORS.bg;
        ctx.fillRect(x - w / 2 - 1, by - 1, w + 2, 6);
        ctx.fillStyle = col;
        ctx.fillRect(x - w / 2, by, w * clamp(e.hp / e.max_hp, 0, 1), 4);
      }
      if (isSel) {
        ctx.beginPath();
        ctx.arc(x, y, rad + 7, 0, Math.PI * 2);
        ctx.strokeStyle = COLORS.text;
        ctx.lineWidth = 1.25;
        ctx.stroke();
      }
      markers.push({ x0: x - rad - 4, x1: x + rad + 4, y0: y - rad - 4, y1: y + rad + 4 });
    }

    // Loot on the floor
    const dropped = sim && sim.loot && sim.loot.dropped;
    if (dropped) {
      const [x, y] = this.toScreen(dropped.x, dropped.z);
      ctx.fillStyle = COLORS.loot;
      ctx.strokeStyle = COLORS.bg;
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.roundRect(x - 6, y - 6, 12, 12, 3);
      ctx.fill();
      ctx.stroke();
      markers.push({ x0: x - 8, x1: x + 8, y0: y - 8, y1: y + 8 });
    }

    // Agent
    if (sim && sim.player) {
      const p = sim.player;
      const [x, y] = this.toScreen(p.x, p.z);
      const sel = selected && selected.kind === "agent";
      const rad = clamp(0.45 * scale, 7, 10);
      ctx.beginPath();
      ctx.arc(x, y, rad, 0, Math.PI * 2);
      ctx.fillStyle = COLORS.agent;
      ctx.fill();
      ctx.strokeStyle = COLORS.text;
      ctx.lineWidth = 1.5;
      ctx.stroke();
      if (p.carrying) {
        ctx.beginPath();
        ctx.arc(x, y, rad + 3.5, 0, Math.PI * 2);
        ctx.strokeStyle = "rgba(242,193,78,0.95)";
        ctx.lineWidth = 1;
        ctx.stroke();
      }
      if (sel) {
        ctx.beginPath();
        ctx.arc(x, y, rad + 6.5, 0, Math.PI * 2);
        ctx.strokeStyle = COLORS.text;
        ctx.lineWidth = 1;
        ctx.stroke();
      }
      markers.push({ x0: x - rad - 4, x1: x + rad + 4, y0: y - rad - 4, y1: y + rad + 4 });
    }

    // Labels avoid all entity markers first, then each other.
    const placed = markers.slice();
    if (opts.extraction && extLabel) {
      this.placeLabel(ctx, extLabel.text, extLabel.x, extLabel.y, 13, placed, true, COLORS.loot, extLabel.selected);
    }
    if (opts.labels || selected || (sim && sim.player)) {
      const order = [];
      if (selectedIdx >= 0 && enemies[selectedIdx]) order.push(selectedIdx);
      for (let i = 0; i < enemies.length; i++) if (i !== selectedIdx) order.push(i);
      for (const i of order) {
        if (!opts.labels && i !== selectedIdx) continue;
        const e = enemies[i];
        const [x, y] = this.toScreen(e.x, e.z);
        const rad = clamp(0.55 * scale, 7, 13);
        const isSel = i === selectedIdx;
        this.placeLabel(ctx, labelType(e.type), x, y, rad + 9, placed, isSel, enemyColor(e), isSel);
      }
      if (sim && sim.player) {
        const p = sim.player;
        const [x, y] = this.toScreen(p.x, p.z);
        const sel = selected && selected.kind === "agent";
        const rad = clamp(0.45 * scale, 7, 10);
        this.placeLabel(ctx, "Robot", x, y, rad + 9, placed, true, COLORS.agent, sel);
      }
    }

    if (dropped && opts.labels) {
      const [x, y] = this.toScreen(dropped.x, dropped.z);
      this.placeLabel(ctx, `Dropped loot $${Math.round(dropped.value).toLocaleString("en-US")}`, x, y, 14, placed, false, COLORS.loot);
    }
    if (opts.fx) this.drawFx(ctx, scale);

    // Metric scale bar (bottom-left).
    const choices = [0.5, 1, 2, 5, 10, 20, 50, 100];
    let barDist = choices[0], bestErr = Infinity;
    for (const d of choices) {
      const err = Math.abs(d * scale - 78);
      if (err < bestErr) { bestErr = err; barDist = d; }
    }
    const barPx = barDist * scale;
    const bx = 16, by = ch - 16;
    ctx.strokeStyle = COLORS.muted;
    ctx.lineWidth = 1.25;
    ctx.beginPath();
    ctx.moveTo(bx, by - 4); ctx.lineTo(bx, by + 4);
    ctx.moveTo(bx, by); ctx.lineTo(bx + barPx, by);
    ctx.moveTo(bx + barPx, by - 4); ctx.lineTo(bx + barPx, by + 4);
    ctx.stroke();
    ctx.font = `500 12px ${FONT}`;
    ctx.textAlign = "left";
    const barLabel = `${barDist} m`;
    const btw = ctx.measureText(barLabel).width;
    ctx.fillStyle = "rgba(15,19,26,0.8)";
    ctx.fillRect(bx - 3, by - 22, btw + 6, 13);
    ctx.fillStyle = COLORS.muted;
    ctx.fillText(barLabel, bx, by - 12);
  }

  /** Short-lived marks: shot lines, noise rings, damage numbers. */
  drawFx(ctx, scale) {
    const now = performance.now();
    this.fx = this.fx.filter((f) => now - f.born < FX_MS);
    for (const f of this.fx) {
      const age = (now - f.born) / FX_MS;
      const [x, y] = this.toScreen(f.x, f.z);
      ctx.globalAlpha = 1 - age * age;
      if (f.kind === "noise") {
        ctx.beginPath();
        ctx.arc(x, y, f.r * scale * (this.calm ? 1 : Math.min(1, 0.2 + age * 2)), 0, Math.PI * 2);
        ctx.strokeStyle = "rgba(237,240,244,0.35)";
        ctx.lineWidth = 1.5;
        ctx.stroke();
      } else if (f.fx !== undefined) {
        const [x0, y0] = this.toScreen(f.fx, f.fz);
        ctx.beginPath();
        ctx.moveTo(x0, y0);
        ctx.lineTo(x, y);
        ctx.strokeStyle = COLORS.loot;
        ctx.lineWidth = f.kind === "shot" ? 2.5 : 2;
        ctx.setLineDash(f.kind === "throw" ? [2, 6] : []);
        ctx.stroke();
        ctx.setLineDash([]);
      } else {
        const text = { hurt: `-${f.v}`, heal: `+${f.v}`, hit: `${f.v}`, kill: "Dead", knocked: "Knocked over" }[f.kind];
        if (text && f.v !== 0) {
          ctx.font = `700 ${f.kind === "knocked" ? 13 : 18}px ${FONT}`;
          ctx.textAlign = "center";
          const ty = y - 24 - (f.kind === "kill" ? 20 : 0) - (this.calm ? 0 : age * 22);
          ctx.lineWidth = 4;
          ctx.strokeStyle = COLORS.bg;
          ctx.strokeText(text, x, ty);
          ctx.fillStyle = f.kind === "hurt" || f.kind === "knocked" ? COLORS.bad : f.kind === "heal" ? COLORS.agent : COLORS.loot;
          ctx.fillText(text, x, ty);
        }
      }
    }
    ctx.globalAlpha = 1;
    ctx.textAlign = "left";
  }

  placeLabel(ctx, text, anchorX, anchorY, offset, placed, force, color, highlight) {
    ctx.font = `500 12px ${FONT}`;
    ctx.textAlign = "left";
    const tw = ctx.measureText(text).width;
    const candidates = [
      [anchorX - tw / 2, anchorY - offset - 6],
      [anchorX - tw / 2, anchorY + offset + 12],
      [anchorX + offset + 6, anchorY + 4],
      [anchorX - offset - tw - 6, anchorY + 4],
      [anchorX + offset * 0.6, anchorY - offset - 18],
      [anchorX - offset * 0.6 - tw, anchorY - offset - 18],
    ];
    let fallback = null;
    for (const [x, y] of candidates) {
      const box = { x0: x - 6, x1: x + tw + 6, y0: y - 12, y1: y + 5 };
      const overlaps = placed.some((b) => !(box.x1 < b.x0 || box.x0 > b.x1 || box.y1 < b.y0 || box.y0 > b.y1));
      if (overlaps) {
        if (!fallback) fallback = { x, y, box };
        continue;
      }
      placed.push(box);
      this.drawPlate(ctx, text, x, y, tw, color, highlight);
      return;
    }
    if (!force || !fallback) return;
    placed.push(fallback.box);
    this.drawPlate(ctx, text, fallback.x, fallback.y, tw, color, highlight);
  }

  drawPlate(ctx, text, x, y, tw, color, highlight) {
    ctx.fillStyle = "rgba(15,19,26,0.82)";
    ctx.beginPath();
    ctx.roundRect(x - 5, y - 12, tw + 10, 17, 5);
    ctx.fill();
    if (highlight) {
      ctx.strokeStyle = "rgba(223,227,230,0.28)";
      ctx.lineWidth = 1;
      ctx.stroke();
    }
    ctx.fillStyle = color || COLORS.text;
    ctx.fillText(text, x, y);
  }
}
