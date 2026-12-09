// Lightweight animated NS (Nederlandse Spoorwegen) passenger trains gliding along tier-0 rail links.
// Evaluates exact hex-to-hex curve geometry matching improvements.js without rebuilding the static map cache.

const H = Math.sqrt(3) / 2;
const DIR_COS = [0, 1, 2, 3, 4, 5].map((d) => Math.cos((d * Math.PI) / 3));
const DIR_SIN = [0, 1, 2, 3, 4, 5].map((d) => Math.sin((d * Math.PI) / 3));
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

export const TRAIN_MIN_RPX = 10; // matches ROAD_MIN_RPX in improvements.js (passenger rail visibility)

function dirTo(grid, a, b) {
  for (let d = 0; d < 6; d++) if (grid.neighbour(a, d) === b) return d;
  return -1;
}

/** Build passenger-rail adjacency and edge midpoint anchors matching prepareNetwork(). */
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
    if (cls !== 0) continue; // passenger / mixed-use lines only
    const d = dirTo(grid, a, b);
    if (d < 0) continue;
    const off = roadLinks.has(a < b ? `${a},${b}` : `${b},${a}`) ? 0.2 * R : 0;
    let px = -DIR_SIN[d], py = DIR_COS[d];
    if (py + 0.3 * px < 0) { px = -px; py = -py; }
    addEdge(a, b, d, off * px, off * py);
    addEdge(b, a, (d + 3) % 6, off * px, off * py);
  }
  if (!adj.size) return null;

  // Per-cell control center (same mean shift rule as improvements.js buildPieces).
  const centerOf = new Map();
  for (const [cell, list] of adj) {
    let hx = 0, hy = 0;
    for (const e of list) { hx += e.vx; hy += e.vy; }
    centerOf.set(cell, [grid.cx(cell) + hx / list.length, grid.cy(cell) + hy / list.length]);
  }

  // Deterministic PRNG for spreading trains evenly across major cities and trunk corridors.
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
      u: rnd(),
      speed: kind === "ic" ? 2.25 + rnd() * 0.45 : 1.75 + rnd() * 0.35, // calm map km/s
      kind,
    });
    usedStarts.add(cell);
    return true;
  };

  // Seed Intercity trains near major rail hubs first, then fill up to 22 trains across the country.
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
  if (!list || list.length <= 1) return prev; // dead-end station: reverse cleanly
  const options = list.filter((e) => e.next !== prev);
  if (options.length === 1) return options[0].next;
  // Prefer continuing roughly straight ahead through junctions.
  const [px, py] = [sim.grid.cx(prev), sim.grid.cy(prev)];
  const [cx, cy] = [sim.grid.cx(cur), sim.grid.cy(cur)];
  const inx = cx - px, iny = cy - py;
  const best = options.slice().sort((a, b) => {
    const ad = (sim.grid.cx(a.next) - cx) * inx + (sim.grid.cy(a.next) - cy) * iny;
    const bd = (sim.grid.cx(b.next) - cx) * inx + (sim.grid.cy(b.next) - cy) * iny;
    return bd - ad;
  });
  return Math.random() < 0.72 ? best[0].next : best[Math.floor(Math.random() * best.length)].next;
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
      const oldCur = t.cur;
      t.cur = t.next;
      t.prev = oldCur;
      t.next = chooseNext(sim, t.prev, t.cur);
    }
  }
}

/** World position and tangent angle of a train on its current hex curve. */
function trainPose(sim, t) {
  const list = sim.adj.get(t.cur);
  if (!list) return null;
  const eIn = list.find((e) => e.next === t.prev) || list[0];
  const eOut = list.find((e) => e.next === t.next) || eIn;
  const [hx, hy] = sim.centerOf.get(t.cur);
  const x0 = eIn.ex, y0 = eIn.ey;
  const x2 = eOut.ex, y2 = eOut.ey;
  const u = t.u;
  const omt = 1 - u;

  let x, y, dx, dy;
  if (t.prev === t.next || list.length === 1) {
    // Out-and-back at a terminal station
    if (u < 0.5) {
      const s = u * 2;
      x = x0 + (hx - x0) * s; y = y0 + (hy - y0) * s;
      dx = hx - x0; dy = hy - y0;
    } else {
      const s = (u - 0.5) * 2;
      x = hx + (x0 - hx) * s; y = hy + (y0 - hy) * s;
      dx = x0 - hx; dy = y0 - hy;
    }
  } else {
    x = omt * omt * x0 + 2 * omt * u * hx + u * u * x2;
    y = omt * omt * y0 + 2 * omt * u * hy + u * u * y2;
    dx = 2 * omt * (hx - x0) + 2 * u * (x2 - hx);
    dy = 2 * omt * (hy - y0) + 2 * u * (y2 - hy);
  }
  return { x, y, ang: Math.atan2(dy, dx) };
}

/** Draw visible NS passenger trains in screen css px (ctx must be in screen transform). */
export function drawTrains(ctx, sim, cam, w, state) {
  if (!sim || !sim.trains.length) return;
  const Rpx = w.grid.R * cam.scale;
  if (Rpx < TRAIN_MIN_RPX) return;

  const carLen = clamp(Rpx * 0.34, 6.5, 16);
  const carW = clamp(Rpx * 0.135, 2.7, 5.6);
  const gap = Math.max(1.2, carLen * 0.12);
  const alpha = state.bannerFocus ? 0.25 : state.lens ? 0.65 : 0.98;

  ctx.save();
  ctx.globalAlpha = alpha;
  for (const t of sim.trains) {
    const pose = trainPose(sim, t);
    if (!pose) continue;
    const [sx, sy] = cam.toScreen(pose.x, pose.y);
    if (sx < -40 || sx > cam.w + 40 || sy < -40 || sy > cam.h + 40) continue;

    ctx.save();
    ctx.translate(sx, sy);
    ctx.rotate(pose.ang);

    // Subtle track shadow
    ctx.fillStyle = "rgba(8, 12, 18, 0.42)";
    ctx.beginPath();
    ctx.roundRect(-carLen - gap * 0.5 + 1, -carW / 2 + 1.2, carLen * 2 + gap, carW, carW * 0.35);
    ctx.fill();

    // Draw trailing car then leading car along train axis (+x is forward nose)
    for (let c = 0; c < 2; c++) {
      const x0 = c === 0 ? -carLen - gap * 0.5 : gap * 0.5;
      const bodyCol = t.kind === "ic" ? "#f4c414" : "#eef2f6";
      const bandCol = t.kind === "ic" ? "#003082" : "#f4c414";
      ctx.beginPath();
      ctx.roundRect(x0, -carW / 2, carLen, carW, carW * 0.35);
      ctx.fillStyle = bodyCol;
      ctx.fill();

      // NS stripe / window band
      ctx.fillStyle = bandCol;
      ctx.fillRect(x0 + carLen * 0.12, -carW * 0.24, carLen * 0.72, carW * 0.48);

      // Leading blue nose cap on Intercity or Sprinter front cab
      if (c === 1) {
        ctx.fillStyle = "#003082";
        ctx.beginPath();
        ctx.roundRect(x0 + carLen * 0.74, -carW * 0.42, carLen * 0.24, carW * 0.84, carW * 0.25);
        ctx.fill();
        // Warm front headlight dot
        ctx.fillStyle = "#fff8cf";
        ctx.beginPath();
        ctx.arc(x0 + carLen - 1.1, 0, Math.max(0.8, carW * 0.17), 0, Math.PI * 2);
        ctx.fill();
      }

      ctx.strokeStyle = "rgba(18, 24, 34, 0.88)";
      ctx.lineWidth = 0.85;
      ctx.beginPath();
      ctx.roundRect(x0, -carW / 2, carLen, carW, carW * 0.35);
      ctx.stroke();
    }
    ctx.restore();
  }
  ctx.restore();
}
