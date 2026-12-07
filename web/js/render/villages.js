// Screen-space rendering and greedy label placement for Dutch dorpen (Kadaster BAG woonplaatsen).
// Runs alongside drawBanners so village dots and labels yield collision space to city banners and each other.

const MAX_DRAWN = 28;
const GAP = 18;

/** Population floor by hex radius (150 px = max zoom): dorpen stay hidden until deep zoom into an area. */
export function villagePopFloor(Rpx) {
  if (Rpx < 36) return Infinity; // country, province, and city-level overview stay clutter-free
  if (Rpx < 52) return 20000;    // large towns only (e.g. Veenendaal, Baarn, Volendam, Nieuw-Vennep)
  if (Rpx < 72) return 7500;     // medium dorpen (e.g. Abcoude, Wormerveer, Weesp)
  if (Rpx < 95) return 2000;     // smaller dorpen (e.g. Giethoorn)
  return 0;                      // close neighborhood zoom: all hamlets & woonplaatsen
}

const overlaps = (placed, r) =>
  placed.some((p) => r.x < p.x + p.w && p.x < r.x + r.w && r.y < p.y + p.h && p.y < r.y + r.h);

/**
 * Draw progressive village dots + haloed labels in screen css px.
 * Returns hit rects: [{x, y, w, h, village}] for hover tooltip and click selection.
 */
export function drawVillages(ctx, cam, w, state, bannerHits = []) {
  const villages = state.villages;
  if (state.showVillages === false || !villages?.length) return [];

  const Rpx = w.grid.R * cam.scale;
  const minPop = villagePopFloor(Rpx);
  const sel = state.selectedVillage || null;
  const hov = state.hoverVillage || null;
  if (!Number.isFinite(minPop) && !sel && !hov) return [];

  // In focused overlay modes (e.g. City View) fade village labels gently so focus banners command attention.
  const dimmed = !!state.bannerFocus;
  const bx0 = Math.max(4, (state.bannerBounds?.x0 ?? 0) + 4);
  const bx1 = Math.min(cam.w - 4, (state.bannerBounds?.x1 ?? cam.w) - 4);
  const by0 = 46;
  const by1 = cam.h - 10;
  if (bx1 - bx0 < 60) return [];

  // Seed collision boxes with placed city banners (including room for the bottom stem).
  const placed = bannerHits.map((b) => ({
    x: b.x - 6,
    y: b.y - 6,
    w: b.w + 12,
    h: b.h + 18,
  }));

  const hits = [];
  let drawn = 0;

  ctx.save();
  ctx.lineJoin = "round";
  ctx.miterLimit = 2;

  const tryPlace = (v, pinned) => {
    if (!pinned && v.pop < minPop) return;
    if (!pinned && drawn >= MAX_DRAWN) return;

    const [sx, sy] = cam.toScreen(v.x, v.y);
    if (sx < bx0 - 10 || sx > bx1 + 10 || sy < by0 - 10 || sy > by1 + 10) return;

    const isSel = sel === v;
    const isHov = hov === v;
    const r = isSel ? 4.2 : isHov ? 3.8 : v.pop >= 15000 ? 3.2 : v.pop >= 3500 ? 2.7 : 2.3;
    const dotRect = { x: sx - r - 10, y: sy - r - 10, w: (r + 10) * 2, h: (r + 10) * 2 };
    if (!pinned && overlaps(placed, dotRect)) return;

    const bold = isSel || isHov || v.pop >= 15000;
    ctx.font = `${bold ? 600 : 500} ${bold ? 12 : 11}px Inter, system-ui, -apple-system, sans-serif`;
    const tw = Math.ceil(ctx.measureText(v.name).width);
    const th = bold ? 13 : 12;

    // Try 4 label anchors around the dot so dense clusters like Zaandam/Randstad pack cleanly.
    const candidates = [
      { lx: sx + r + 5, ly: sy + 3.5, align: "left", rx: sx + r + 4, ry: sy - th / 2 - 2 },
      { lx: sx, ly: sy - r - 5, align: "center", rx: sx - tw / 2, ry: sy - r - th - 4 },
      { lx: sx, ly: sy + r + th + 2, align: "center", rx: sx - tw / 2, ry: sy + r + 3 },
      { lx: sx - r - 5, ly: sy + 3.5, align: "right", rx: sx - r - 4 - tw, ry: sy - th / 2 - 2 },
    ];

    let chosen = null;
    for (const c of candidates) {
      const rect = { x: c.rx - GAP / 2, y: c.ry - 2, w: tw + GAP, h: th + 4 };
      if (rect.x < bx0 || rect.x + rect.w > bx1 || rect.y < by0 || rect.y + rect.h > by1) continue;
      if (overlaps(placed, rect)) continue;
      chosen = { ...c, rect };
      break;
    }

    if (!chosen && !pinned) return;

    const alpha = dimmed && !isSel ? 0.28 : v.pop >= 3500 || isSel || isHov ? 0.96 : 0.82;
    ctx.globalAlpha = alpha;

    if (isSel) {
      ctx.beginPath();
      ctx.arc(sx, sy, r + 4, 0, Math.PI * 2);
      ctx.strokeStyle = "rgba(246, 207, 112, 0.82)";
      ctx.lineWidth = 1.7;
      ctx.stroke();
    }

    ctx.beginPath();
    ctx.arc(sx, sy, r, 0, Math.PI * 2);
    ctx.fillStyle = isSel ? "#f6cf70" : isHov ? "#ffffff" : "#efe5ce";
    ctx.fill();
    ctx.lineWidth = 1.4;
    ctx.strokeStyle = "rgba(11, 18, 28, 0.92)";
    ctx.stroke();

    placed.push(dotRect);

    let hitRect = { x: sx - 8, y: sy - 8, w: 16, h: 16 };
    if (chosen) {
      ctx.textAlign = chosen.align;
      ctx.textBaseline = "alphabetic";
      ctx.lineWidth = 3.2;
      ctx.strokeStyle = "rgba(11, 18, 28, 0.9)";
      ctx.strokeText(v.name, chosen.lx, chosen.ly);
      ctx.fillStyle = isSel ? "#f8df9c" : isHov ? "#ffffff" : "rgba(244, 237, 221, 0.96)";
      ctx.fillText(v.name, chosen.lx, chosen.ly);

      placed.push(chosen.rect);
      const x0 = Math.min(sx - 7, chosen.rx - 3);
      const y0 = Math.min(sy - 7, chosen.ry - 2);
      const x1 = Math.max(sx + 7, chosen.rx + tw + 3);
      const y1 = Math.max(sy + 7, chosen.ry + th + 2);
      hitRect = { x: x0, y: y0, w: x1 - x0, h: y1 - y0 };
    }

    hits.push({ ...hitRect, village: v });
    drawn++;
  };

  if (sel) tryPlace(sel, true);
  if (hov && hov !== sel) tryPlace(hov, true);
  if (Number.isFinite(minPop)) {
    for (let i = 0; i < villages.length; i++) {
      const v = villages[i];
      if (v === sel || v === hov) continue;
      if (v.pop < minPop) break; // sorted descending by pop
      tryPlace(v, false);
      if (drawn >= MAX_DRAWN) break;
    }
  }

  ctx.restore();
  return hits;
}
