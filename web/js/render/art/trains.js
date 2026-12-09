// Lightweight animated NS (Nederlandse Spoorwegen) passenger trains gliding along tier-0 rail links.
// Evaluates exact hex-to-hex curve and hub-spoke geometry matching improvements.js without rebuilding the static map cache.

const H = Math.sqrt(3) / 2;
const DIR_COS = [0, 1, 2, 3, 4, 5].map((d) => Math.cos((d * Math.PI) / 3));
const DIR_SIN = [0, 1, 2, 3, 4, 5].map((d) => Math.sin((d * Math.PI) / 3));
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

export const TRAIN_MIN_RPX = 10; // matches ROAD_MIN_RPX in improvements.js (passenger rail visibility)

function dirTo(grid, a, b) {
  for (let d = 0; d < 6; d++) if (grid.neighbour(a, d) === b) return d;
  return -1;
}

/** Build passenger-rail adjacency and edge midpoint anchors matching prepareNetwork() + buildPieces(). */
export function createTrainSim(w, infra, cities = []) {
  const rail = Array.isArray(infra?.rail) ? infra.rail : [];
  const roads = Array.isArray(infra?.roads) ? infra.roads : [];
  const { grid } = w;
  const R = grid.R;

  const roadLinks = new Set();
  for (const [a, b] of roads) roadLinks.add(a < b ? `${a},${b}` : `${b},${a}`);

  const adj = new Map(); // cell → [{next, d, ex, ey, vx, vy}]
  const addEdge = (a, b, d, vx, vy) => {
    const cx = grid.cx(a), cy = grid.cy(a);
    const ex = cx + R * H * DIR_COS[d] + vx;
    const ey = cy + R * H * DIR_SIN[d] + vy;
    let list = adj.get(a);
    if (!list) adj.set(a, (list = []));
    if (!list.some((it) => it.next === b)) list.push({ next: b, d, ex, ey, vx, vy });
  };

  for (const [a, b, cls] of rail) {
    if (cls !== 0) continue; // passenger / mixed-use lines only (tier 0)
    const d = dirTo(grid, a, b);
    if (d < 0) continue;
    const off = roadLinks.has(a < b ? `${a},${b}` : `${b},${a}`) ? 0.2 * R : 0;
    let px = -DIR_SIN[d], py = DIR_COS[d];
    if (py + 0.3 * px < 0) { px = -px; py = -py; }
    addEdge(a, b, d, off * px, off * py);
    addEdge(b, a, (d + 3) % 6, off * px, off * py);
  }
  if (!adj.size) return null;

  // Per-cell control center (exact mean shift rule as improvements.js buildPieces).
  const centerOf = new Map();
  for (const [cell, list] of adj) {
    let hx = 0, hy = 0;
    for (const e of list) { hx += e.vx; hy += e.vy; }
    centerOf.set(cell, [grid.cx(cell) + hx / list.length, grid.cy(cell) + hy / list.length]);
  }

  let seed = 13379;
  const rnd = () => { seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0; return seed / 4294967296; };

  const trains = [];
  const usedStarts = new Set();
  const trySpawn = (cell, kind) => {
    const list = adj.get(cell);
    if (!list?.length) return false;
    const prev = list[Math.floor(rnd() * list.length)].next;
    const nxtList = list.filter((e) => e.next !== prev);
    const next = nxtList.length ? nxtList[Math.floor(rnd() * nxtList.length)].next : prev;
    trains.push({
      prev, cur: cell, next,
      trail: null, // previous {prev, cur, next} segment so rear coach hugs the exact previous curve
      u: rnd(),
      // Leisurely map scale speeds (0.55–0.92 km/s: ~3x slower than before)
      speed: kind === "ic" ? 0.72 + rnd() * 0.20 : 0.56 + rnd() * 0.16,
      kind,
    });
    usedStarts.add(cell);
    return true;
  };

  for (const c of cities) {
    if (trains.length >= 16) break;
    if (adj.has(c.cell) && !usedStarts.has(c.cell)) trySpawn(c.cell, "ic");
  }
  const allCells = [...adj.keys()];
  const stepPick = Math.max(1, Math.floor(allCells.length / 18));
  for (let k = 0; k < allCells.length && trains.length < 22; k += stepPick) {
    const cell = allCells[k];
    if (!usedStarts.has(cell)) trySpawn(cell, k % 2 ? "spr" : "ic");
  }

  return { grid, R, adj, centerOf, trains, lastMs: 0 };
}

function chooseNext(sim, prev, cur) {
  const list = sim.adj.get(cur);
  if (!list || list.length <= 1) return prev;
  const options = list.filter((e) => e.next !== prev);
  if (options.length === 1) return options[0].next;
  const [px, py] = [sim.grid.cx(prev), sim.grid.cy(prev)];
  const [cx, cy] = [sim.grid.cx(cur), sim.grid.cy(cur)];
  const inx = cx - px, iny = cy - py;
  const best = options.slice().sort((a, b) => {
    const ad = (sim.grid.cx(a.next) - cx) * inx + (sim.grid.cy(a.next) - cy) * iny;
    const bd = (sim.grid.cx(b.next) - cx) * inx + (sim.grid.cy(b.next) - cy) * iny;
    return bd - ad;
  });
  return Math.random() < 0.78 ? best[0].next : best[Math.floor(Math.random() * best.length)].next;
}

/** Advance all simulated trains by elapsed wall-clock ms. */
export function stepTrains(sim, nowMs) {
  if (!sim || !sim.trains.length) return;
  if (!sim.lastMs) { sim.lastMs = nowMs; return; }
  const dt = Math.min(0.12, Math.max(0, (nowMs - sim.lastMs) / 1000));
  sim.lastMs = nowMs;
  if (dt <= 0) return;

  const segKm = Math.max(0.5, sim.R * 1.732);
  for (const t of sim.trains) {
    t.u += (dt * t.speed) / segKm;
    let guard = 0;
    while (t.u >= 1 && guard++ < 4) {
      t.u -= 1;
      t.trail = { prev: t.prev, cur: t.cur, next: t.next };
      const oldCur = t.cur;
      t.cur = t.next;
      t.prev = oldCur;
      t.next = chooseNext(sim, t.prev, t.cur);
    }
  }
}

/** Exact position & tangent angle at parameter u in [0, 1] along one cell piece (matches buildPieces() 1:1). */
function poseOnSegment(sim, prev, cur, next, u) {
  const list = sim.adj.get(cur);
  if (!list) return null;
  const eIn = list.find((e) => e.next === prev) || list[0];
  const eOut = list.find((e) => e.next === next) || eIn;
  const [hx, hy] = sim.centerOf.get(cur);
  const x0 = eIn.ex, y0 = eIn.ey;
  const x2 = eOut.ex, y2 = eOut.ey;

  // buildPieces() uses a quadratic Bezier ONLY when the cell has exactly 2 rail links;
  // junctions (3+) and dead ends (1) draw two straight spokes meeting at (hx, hy).
  if (list.length !== 2 || prev === next) {
    if (u < 0.5) {
      const s = u * 2;
      const dx = hx - x0, dy = hy - y0;
      return { x: x0 + dx * s, y: y0 + dy * s, ang: Math.atan2(dy, dx) };
    }
    const s = (u - 0.5) * 2;
    const dx = x2 - hx, dy = y2 - hy;
    return { x: hx + dx * s, y: hy + dy * s, ang: Math.atan2(dy, dx) };
  }

  const omt = 1 - u;
  const x = omt * omt * x0 + 2 * omt * u * hx + u * u * x2;
  const y = omt * omt * y0 + 2 * omt * u * hy + u * u * y2;
  const dx = 2 * omt * (hx - x0) + 2 * u * (x2 - hx);
  const dy = 2 * omt * (hy - y0) + 2 * u * (y2 - hy);
  return { x, y, ang: Math.atan2(dy, dx) };
}

/** Evaluate car pose shifted backwards along the rail path by `backU` hex-curve units. */
function carPoseAt(sim, t, backU) {
  const u = t.u - backU;
  if (u >= 0) return poseOnSegment(sim, t.prev, t.cur, t.next, clamp(u, 0, 1));
  if (t.trail) return poseOnSegment(sim, t.trail.prev, t.trail.cur, t.trail.next, clamp(1 + u, 0, 1));
  // Before the first hex crossing, extend gently along the incoming tangent so cars align cleanly on spawn.
  const base = poseOnSegment(sim, t.prev, t.cur, t.next, 0);
  if (!base) return null;
  const backKm = -u * sim.R * 1.732;
  return { x: base.x - Math.cos(base.ang) * backKm, y: base.y - Math.sin(base.ang) * backKm, ang: base.ang };
}

/** Draw visible articulated NS passenger trains in warm hand-inked strategy-map art (ctx in screen transform). */
export function drawTrains(ctx, sim, cam, w, state) {
  if (!sim || !sim.trains.length) return;
  const Rpx = w.grid.R * cam.scale;
  if (Rpx < TRAIN_MIN_RPX) return;

  // Proportions hug the drawn rail sleeper trackbed rather than towering over the map.
  const carLen = clamp(Rpx * 0.22, 4.8, 10.5);
  const carW = clamp(Rpx * 0.095, 2.2, 4.3);
  const gap = Math.max(0.9, carLen * 0.14);
  const stepKm = (carLen + gap) / cam.scale;
  const du = stepKm / Math.max(0.5, sim.R * 1.732);
  const alpha = state.bannerFocus ? 0.25 : state.lens ? 0.65 : 0.96;

  ctx.save();
  ctx.globalAlpha = alpha;
  for (const t of sim.trains) {
    const lead = carPoseAt(sim, t, 0);
    const tail = carPoseAt(sim, t, du);
    if (!lead) continue;
    const [lsx, lsy] = cam.toScreen(lead.x, lead.y);
    if (lsx < -40 || lsx > cam.w + 40 || lsy < -40 || lsy > cam.h + 40) continue;

    // Warm sunlit ochre & cobalt-slate NS palette harmonized with map parchment/roads.
    const bodyCol = t.kind === "ic" ? "#dfb236" : "#eae2cb";
    const roofHighlight = t.kind === "ic" ? "#f4d778" : "#f7f2e4";
    const bandCol = t.kind === "ic" ? "#264878" : "#d8a832";
    const inkCol = "rgba(28, 20, 10, 0.90)";

    const cars = tail ? [[tail, false], [lead, true]] : [[lead, true]];
    for (const [pose, isLead] of cars) {
      const [sx, sy] = cam.toScreen(pose.x, pose.y);
      const hl = carLen * 0.5, hw = carW * 0.5;

      ctx.save();
      ctx.translate(sx, sy);
      ctx.rotate(pose.ang);

      // Soft warm ground drop-shadow aligned to the track
      ctx.fillStyle = "rgba(20, 14, 6, 0.36)";
      ctx.beginPath();
      ctx.roundRect(-hl + 0.8, -hw + 1.0, carLen, carW, hw * 0.72);
      ctx.fill();

      // Coach body (tapered rounded ends like a Koploper / VIRM streamliner)
      ctx.beginPath();
      ctx.roundRect(-hl, -hw, carLen, carW, hw * 0.78);
      ctx.fillStyle = bodyCol;
      ctx.fill();

      // Central livery stripe / window row
      ctx.fillStyle = bandCol;
      ctx.fillRect(-hl * 0.72, -hw * 0.42, carLen * 0.72, carW * 0.42);

      // Painted miniature roof highlight ridge along top edge
      ctx.fillStyle = roofHighlight;
      ctx.fillRect(-hl * 0.76, -hw * 0.82, carLen * 0.74, Math.max(0.7, carW * 0.22));

      // Streamlined front cab cap + warm brass headlight on lead unit
      if (isLead) {
        ctx.fillStyle = "#264878";
        ctx.beginPath();
        ctx.roundRect(hl * 0.32, -hw * 0.88, carLen * 0.34, carW * 0.88, [0, hw * 0.8, hw * 0.8, 0]);
        ctx.fill();
        ctx.fillStyle = "#faf1d6";
        ctx.beginPath();
        ctx.arc(hl - Math.max(0.9, carLen * 0.08), 0, Math.max(0.65, carW * 0.16), 0, Math.PI * 2);
        ctx.fill();
      }

      // Warm charcoal-ink outline matching sites.js / improvements.js
      ctx.strokeStyle = inkCol;
      ctx.lineWidth = 0.85;
      ctx.beginPath();
      ctx.roundRect(-hl, -hw, carLen, carW, hw * 0.78);
      ctx.stroke();

      ctx.restore();
    }
  }
  ctx.restore();
}
