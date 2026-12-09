// Lightweight animated Dutch cargo ships, inland Rhine barges (binnenvaart) and TESO ferry gliding along major
// maritime and inland shipping corridors. Drawn after water and before labels without touching the static map cache.

const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

export const SHIP_MIN_RPX = 10;

// Principal Dutch shipping corridors in map km [x, y], projected from WGS84 waypoints along Nieuwe Waterweg /
// Nieuwe Maas, Waal / Rhine, Noordzeekanaal / Het IJ, Amsterdam-Rijnkanaal, IJsselmeer, IJssel, Westerschelde & Marsdiep.
const CORRIDORS = [
  {
    id: "waterweg", kind: "container", speed: 2.2, ships: 3,
    pts: [[69.8, 197.6], [79.4, 201.1], [88.2, 207.3], [99.9, 209.2], [106.8, 208.2], [113.6, 208.2]],
  },
  {
    id: "waal", kind: "barge", speed: 1.8, ships: 4,
    pts: [[116.3, 218.3], [137.7, 217.5], [156.3, 219.1], [170.1, 211.8], [199.0, 215.1], [216.9, 214.4]],
  },
  {
    id: "het_ij", kind: "container", speed: 1.9, ships: 2,
    pts: [[100.7, 145.8], [112.3, 146.7], [127.8, 151.6], [133.3, 155.9], [137.3, 157.2]],
  },
  {
    id: "ark", kind: "barge", speed: 1.6, ships: 2,
    pts: [[137.3, 157.2], [139.4, 161.7], [142.7, 178.4], [145.4, 188.4], [163.9, 201.8]],
  },
  {
    id: "ijsselmeer", kind: "barge", speed: 1.9, ships: 2,
    pts: [[142.8, 156.2], [159.2, 140.6], [170.0, 135.1], [191.7, 131.7]],
  },
  {
    id: "ijssel", kind: "barge", speed: 1.5, ships: 2,
    pts: [[193.1, 132.8], [209.4, 141.6], [217.8, 170.4], [221.4, 182.6]],
  },
  {
    id: "schelde", kind: "container", speed: 2.1, ships: 2,
    pts: [[22.8, 256.5], [40.8, 259.2], [57.9, 270.2], [82.4, 265.7]],
  },
  {
    id: "marsdiep", kind: "ferry", speed: 1.1, ships: 1,
    pts: [[125.3, 91.2], [126.5, 87.3]],
  },
];

function buildRoute(pts) {
  const cum = [0];
  let total = 0;
  for (let i = 1; i < pts.length; i++) {
    total += Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]);
    cum.push(total);
  }
  return { pts, cum, total: Math.max(0.1, total) };
}

/** Create ship simulation for the Dutch shipping corridors. */
export function createShipSim(w) {
  // Only activate on the Netherlands map (provinces PV20..PV31).
  if (!(w?.raw?.states || []).some((f) => String(f).startsWith("PV"))) return null;
  const routes = CORRIDORS.map((c) => ({ ...c, geom: buildRoute(c.pts) }));
  const ships = [];
  for (const r of routes) {
    for (let k = 0; k < r.ships; k++) {
      const dir = k % 2 === 0 ? 1 : -1;
      const dist = ((k + 0.35) / r.ships) * r.geom.total;
      ships.push({
        route: r,
        kind: r.kind,
        dist,
        dir,
        speed: r.speed * (0.9 + (k % 3) * 0.08),
      });
    }
  }
  return { grid: w.grid, ships, lastMs: 0 };
}

/** Advance all ships along their waterways by elapsed wall-clock ms. */
export function stepShips(sim, nowMs) {
  if (!sim || !sim.ships.length) return;
  const dt = sim.lastMs ? Math.min(0.12, Math.max(0, (nowMs - sim.lastMs) / 1000)) : 0;
  sim.lastMs = nowMs;
  if (!dt) return;
  for (const s of sim.ships) {
    const total = s.route.geom.total;
    s.dist += s.dir * s.speed * dt;
    if (s.dist >= total) {
      s.dist = total - (s.dist - total);
      s.dir = -1;
    } else if (s.dist <= 0) {
      s.dist = -s.dist;
      s.dir = 1;
    }
  }
}

function shipPose(s) {
  const { pts, cum } = s.route.geom;
  const d = s.dist;
  for (let i = 1; i < pts.length; i++) {
    if (d <= cum[i] || i === pts.length - 1) {
      const segLen = Math.max(1e-4, cum[i] - cum[i - 1]);
      const u = clamp((d - cum[i - 1]) / segLen, 0, 1);
      const ax = pts[i - 1][0], ay = pts[i - 1][1];
      const bx = pts[i][0], by = pts[i][1];
      const ang = Math.atan2(by - ay, bx - ax) + (s.dir < 0 ? Math.PI : 0);
      return { x: ax + (bx - ax) * u, y: ay + (by - ay) * u, ang };
    }
  }
  return null;
}

/** Draw visible cargo ships, Rhine barges and Marsdiep ferry in screen css px. */
export function drawShips(ctx, sim, cam, w, state) {
  if (!sim || !sim.ships.length) return;
  const Rpx = w.grid.R * cam.scale;
  if (Rpx < SHIP_MIN_RPX) return;

  const alpha = state.bannerFocus ? 0.25 : state.lens ? 0.65 : 0.96;
  ctx.save();
  ctx.globalAlpha = alpha;
  for (const s of sim.ships) {
    const pose = shipPose(s);
    if (!pose) continue;
    const [sx, sy] = cam.toScreen(pose.x, pose.y);
    if (sx < -40 || sx > cam.w + 40 || sy < -40 || sy > cam.h + 40) continue;

    const len = s.kind === "container" ? clamp(Rpx * 0.56, 9, 22) : s.kind === "ferry" ? clamp(Rpx * 0.36, 7, 14) : clamp(Rpx * 0.44, 7.5, 17);
    const wid = s.kind === "container" ? clamp(Rpx * 0.2, 3.2, 7.5) : clamp(Rpx * 0.16, 2.7, 6.0);
    const hl = len * 0.5, hw = wid * 0.5;

    ctx.save();
    ctx.translate(sx, sy);
    ctx.rotate(pose.ang);

    // Subtle V-wake trailing astern
    ctx.strokeStyle = "rgba(235, 248, 255, 0.55)";
    ctx.lineWidth = Math.max(0.8, wid * 0.18);
    ctx.beginPath();
    ctx.moveTo(-hl * 0.8, -hw * 0.3);
    ctx.lineTo(-hl * 1.45, -hw * 1.15);
    ctx.moveTo(-hl * 0.8, hw * 0.3);
    ctx.lineTo(-hl * 1.45, hw * 1.15);
    ctx.stroke();

    // Pointed hull shadow
    ctx.fillStyle = "rgba(8, 18, 28, 0.36)";
    ctx.beginPath();
    ctx.moveTo(-hl + 1, -hw + 1.2);
    ctx.lineTo(hl * 0.55 + 1, -hw + 1.2);
    ctx.lineTo(hl + 1, 1.2);
    ctx.lineTo(hl * 0.55 + 1, hw + 1.2);
    ctx.lineTo(-hl + 1, hw + 1.2);
    ctx.closePath();
    ctx.fill();

    // Hull base
    ctx.beginPath();
    ctx.moveTo(-hl, -hw);
    ctx.lineTo(hl * 0.55, -hw);
    ctx.lineTo(hl, 0);
    ctx.lineTo(hl * 0.55, hw);
    ctx.lineTo(-hl, hw);
    ctx.closePath();
    ctx.fillStyle = s.kind === "container" ? "#913b2d" : s.kind === "ferry" ? "#26558f" : "#354b3e";
    ctx.fill();
    ctx.strokeStyle = "rgba(28, 20, 10, 0.88)";
    ctx.lineWidth = 0.85;
    ctx.stroke();

    if (s.kind === "ferry") {
      // Cream TESO passenger deckhouse
      ctx.fillStyle = "#f2ebda";
      ctx.fillRect(-hl * 0.55, -hw * 0.68, len * 0.65, wid * 0.68);
      ctx.fillStyle = "#31689e";
      ctx.fillRect(-hl * 0.12, -hw * 0.42, len * 0.24, wid * 0.42);
    } else {
      // Muted cargo stacks + cream bridge aft matching trade-route palette
      const boxes = s.kind === "container" ? 3 : 2;
      const colors = ["#b85b37", "#366c85", "#c9973e"];
      const bx0 = -hl * 0.32;
      const bw = (len * 0.72) / boxes;
      for (let b = 0; b < boxes; b++) {
        ctx.fillStyle = colors[b % colors.length];
        ctx.fillRect(bx0 + b * bw + 0.5, -hw * 0.68, Math.max(1.5, bw - 1), wid * 0.68);
      }
      // Cream wheelhouse at stern
      ctx.fillStyle = "#f2ebda";
      ctx.fillRect(-hl * 0.82, -hw * 0.66, len * 0.2, wid * 0.66);
    }

    ctx.restore();
  }
  ctx.restore();
}
