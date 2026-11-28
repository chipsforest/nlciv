// Land advisor: national land cover (Kadaster TOP250NL), where each cover dominates, the provinces' make-up and the
// agricultural land of each municipality (CBS land use).
import { esc, fin } from "../core/util.js";
import { pct, int, count3 } from "../core/fmt.js";
import { shareBar, barList, donut, smallMultiples } from "../core/charts.js";
import { createTable } from "../core/table.js";
import { section, tiles, segmented, lensButton, sourcesHtml, topBy, frameBtn } from "../core/view.js";
import { LAND_KEYS, LAND_LABEL, LAND_COLOR, rowsHighlight } from "../core/data.js";

// land key → lens id in lenses.json (wetland, "other terrain", has no lens)
const LENS_OF = { forest: "forest", crop: "farmland", shrub: "sand", developed: "developed" };

export function mount(ctx) {
  const { app, data, el, link } = ctx;
  const w = app.w;
  const P = w.raw.pct;
  const owner = w.raw.owner;
  const { states, counties } = data.levels;
  if (!P) {
    el.innerHTML = `<p class="adv-empty pad">world.json has no land-cover shares.</p>`;
    return {};
  }

  // --- national shares and dominant cover per hex ---------------------------------------------------------------
  const sums = Object.fromEntries(LAND_KEYS.map((k) => [k, 0]));
  const dominant = new Map(LAND_KEYS.map((k) => [k, []]));
  let cells = 0;
  for (let i = 0; i < w.grid.size; i++) {
    if (!(owner[i] >= 0)) continue;
    let tot = 0, best = null, bv = 0;
    for (const k of LAND_KEYS) {
      const v = P[k]?.[i] || 0;
      tot += v;
      if (v > bv) { bv = v; best = k; }
    }
    if (tot <= 0) continue; // no land-cover samples
    cells++;
    for (const k of LAND_KEYS) sums[k] += P[k]?.[i] || 0;
    dominant.get(best).push(i);
  }
  const share = Object.fromEntries(LAND_KEYS.map((k) => [k, cells ? sums[k] / (cells * 100) : 0]));
  const other = Math.max(0, 1 - LAND_KEYS.reduce((a, k) => a + share[k], 0));

  el.insertAdjacentHTML("beforeend", tiles([
    { label: "Forest", value: pct(share.forest, 0), sub: "of the land", color: LAND_COLOR.forest },
    { label: "Farmland & grass", value: pct(share.crop, 0), sub: "of the land", color: LAND_COLOR.crop },
    { label: "Built-up", value: pct(share.developed, 1), sub: "of the land (a proxy)", color: LAND_COLOR.developed },
  ]));

  // --- composition ----------------------------------------------------------------------------------------------
  const cBody = section(el, { title: "What covers the country", kicker: "Netherlands", note: "Share of the land in each cover type (Kadaster TOP250NL, averaged over every hex). Farmland & grass is what is left after forest, sand, other terrain and built-up land; built-up is a proxy from road and rail density. Hover a type to light up the hexes where it is the largest cover; click to keep them lit." });
  let pinned = null;
  const parts = [...LAND_KEYS.map((k) => ({ key: k, label: LAND_LABEL[k], value: share[k], color: LAND_COLOR[k], text: pct(share[k]) })), ...(other > 0.005 ? [{ key: "other", label: "Not classified", value: other, color: "#6c6358", text: pct(other) }] : [])].sort((a, b) => (a.key === "other") - (b.key === "other") || b.value - a.value);
  const domHighlight = (k, dim = true) => (dominant.has(k) ? { cells: new Set(dominant.get(k)), dimOthers: dim, color: LAND_COLOR[k] } : null);
  const sb = shareBar(cBody, {
    parts,
    onHover: (p) => link.hover(p && p.key !== "other" ? { ...domHighlight(p.key), color: "#fff3c4" } : null),
    onClick: (p) => pin(p.key === "other" || pinned === p.key ? null : p.key),
  });
  const pinInfo = document.createElement("div");
  pinInfo.className = "adv-brushinfo";
  cBody.appendChild(pinInfo);
  const lensRow = document.createElement("div");
  lensRow.className = "adv-row";
  for (const [id, label] of [["forest", "Forest lens"], ["farmland", "Farmland lens"], ["sand", "Sand lens"], ["developed", "Built-up lens"], ["agri", "Agricultural land lens"]]) {
    const b = lensButton(app, id, label);
    if (b) lensRow.appendChild(b);
  }
  cBody.appendChild(lensRow);
  function pin(k) {
    pinned = k;
    sb.setSelected(k);
    link.base(k ? domHighlight(k) : null, { frame: true });
    if (!k) { pinInfo.innerHTML = ""; return; }
    const n = dominant.get(k).length;
    const lens = LENS_OF[k] && app.lensById.get(LENS_OF[k]);
    pinInfo.innerHTML = `<b>${esc(LAND_LABEL[k])}</b> is the largest cover on <b>${int(n)}</b> hexes (${pct(n / cells, 0)} of the land hexes) and covers ${pct(share[k])} of all land.
      ${lens ? `<button type="button" class="adv-mini" data-lens="${lens.id}">Show the ${esc(lens.name)} lens</button>` : ""}${frameBtn()}<button type="button" class="adv-mini" data-clear>Clear</button>`;
  }
  pinInfo.addEventListener("click", (e) => {
    if (e.target.closest("[data-clear]")) pin(null);
    const l = e.target.closest("[data-lens]")?.dataset.lens;
    if (l) app.setLens(l);
  });

  // --- per province ------------------------------------------------------------------------------------------------
  const sBody = section(el, { title: "The provinces' make-up", note: "Each province's land by cover type. Sort by any cover; hover a province to outline it, click to open it." });
  const stRows = states.rows.filter((r) => LAND_KEYS.some((k) => fin(r.v[`land_${k}`])));
  const comp = (r) => `<span class="adv-minibar">${LAND_KEYS.map((k) => {
    const v = r.v[`land_${k}`];
    return fin(v) && v > 0 ? `<i style="width:${(v * 100).toFixed(2)}%;background:${LAND_COLOR[k]}" title="${esc(`${LAND_LABEL[k]} ${pct(v)}`)}"></i>` : "";
  }).join("")}</span>`;
  const domOf = (r) => LAND_KEYS.reduce((b, k) => ((r.v[`land_${k}`] ?? -1) > (r.v[`land_${b}`] ?? -1) ? k : b), LAND_KEYS[0]);
  let sortKey = "forest";
  const colsFor = (k) => [
    { key: "name", label: "Province", align: "l", width: "minmax(0,1.1fr)", value: (r) => r.name, text: (r) => r.name },
    { key: "comp", label: "Land", align: "l", width: "minmax(0,1.6fr)", value: (r) => r.v[`land_${k}`], html: comp, title: `Sort by ${LAND_LABEL[k].toLowerCase()}` },
    { key: "share", label: LAND_LABEL[k], value: (r) => r.v[`land_${k}`], html: (r) => `<span class="dot" style="background:${LAND_COLOR[k]}"></span>${pct(r.v[`land_${k}`], 0)}` },
    { key: "dom", label: "Largest", align: "l", width: "minmax(0,.9fr)", value: (r) => LAND_LABEL[domOf(r)], text: (r) => LAND_LABEL[domOf(r)] },
  ];
  const sortSeg = document.createElement("div");
  sortSeg.className = "adv-row";
  sBody.appendChild(sortSeg);
  segmented(sortSeg, {
    label: "Sort by", value: sortKey,
    options: LAND_KEYS.map((k) => ({ value: k, label: LAND_LABEL[k] })),
    onChange: (k) => { sortKey = k; table.setColumns(colsFor(k), { key: "share", dir: "desc" }); drawShape(); },
  });
  let shape = "table";
  segmented(sortSeg, { label: "Show as", value: shape, options: [{ value: "table", label: "Table" }, { value: "grid", label: "Grid" }], onChange: (v) => { shape = v; drawShape(); } });
  const tableHost = document.createElement("div");
  const gridHost = document.createElement("div");
  sBody.append(tableHost, gridHost);
  const table = createTable(tableHost, {
    caption: "Land cover by province", rank: true, maxHeight: 320, rows: stRows, columns: colsFor(sortKey), sort: { key: "share", dir: "desc" },
    onHover: (r) => link.hover(r ? rowsHighlight(states, [r]) : null),
    onClick: (r) => states.focus(r),
  });
  // Small multiples: one donut per province, sorted by the chosen cover.
  let grid = null;
  function drawShape() {
    tableHost.hidden = shape !== "table";
    gridHost.hidden = shape !== "grid";
    if (shape !== "grid") return;
    gridHost.innerHTML = "";
    const sorted = [...stRows].sort((a, b) => (b.v[`land_${sortKey}`] ?? -1) - (a.v[`land_${sortKey}`] ?? -1));
    grid = smallMultiples(gridHost, {
      min: 92,
      items: sorted.map((r) => ({ key: r.key, label: r.v.abbr || r.key, sub: pct(r.v[`land_${sortKey}`], 0), row: r })),
      render: (cell, it) => donut(cell, {
        interactive: false, size: 62, thickness: 12,
        parts: LAND_KEYS.map((k) => ({ key: k, label: LAND_LABEL[k], value: it.row.v[`land_${k}`], color: LAND_COLOR[k] })),
        center: { big: pct(it.row.v[`land_${sortKey}`], 0), small: "" },
        ariaLabel: `${it.row.name}: ${LAND_KEYS.map((k) => `${LAND_LABEL[k]} ${pct(it.row.v[`land_${k}`], 0)}`).join(", ")}`,
      }),
      onHover: (it) => link.hover(it ? rowsHighlight(states, [it.row]) : null),
      onClick: (it) => states.focus(it.row),
    });
  }
  drawShape();

  // --- agricultural land ------------------------------------------------------------------------------------------
  // CBS land use ('Agrarisch terrein', 2022) per municipality; a province adds up its municipalities' hectares. The share
  // is of the land area (CBS 'Land'), and is blank where a municipality's borders changed since 2022.
  let aHost = null, aTable = null;
  if (counties) {
    const aBody = section(el, { title: "Agricultural land", note: "Share of the land used for agriculture (CBS land use 2022, agricultural land ÷ land area). Hover a bar to find the place on the map; click to open it." });
    aHost = document.createElement("div");
    let aLevel = "counties";
    segmented(aBody, { label: "Areas", value: aLevel, options: [{ value: "counties", label: "Municipalities" }, { value: "states", label: "Provinces" }], onChange: (v) => { aLevel = v; drawAgri(); } });
    aBody.appendChild(aHost);
    const provShare = new Map();
    for (const r of counties.rows) {
      if (!fin(r.v.agri) || !fin(r.v.land_km2) || !r.v.state) continue;
      const a = provShare.get(r.v.state) || { ha: 0, land: 0 };
      a.ha += r.v.agri * r.v.land_km2 * 100; // km² → ha
      a.land += r.v.land_km2 * 100;
      provShare.set(r.v.state, a);
    }
    const drawAgri = () => {
      aHost.innerHTML = "";
      const lv = data.levels[aLevel];
      const shareOf = aLevel === "states" ? (r) => (provShare.get(r.key) ? provShare.get(r.key).ha / provShare.get(r.key).land : null) : (r) => r.v.agri;
      const hectares = aLevel === "states" ? (r) => provShare.get(r.key)?.ha : (r) => (fin(r.v.agri) && fin(r.v.land_km2) ? r.v.agri * r.v.land_km2 * 100 : null);
      const list = topBy(lv.rows, shareOf, { n: 10 });
      barList(aHost, {
        rank: true, ariaLabel: "Agricultural land by share of land",
        rows: list.map((x) => ({ key: x.r.key, label: x.r.name, sub: `${aLevel === "states" ? "" : `${x.r.sub} · `}${count3(hectares(x.r))} ha`, value: x.v, text: pct(x.v, 0), color: LAND_COLOR.crop, row: x.r })),
        onHover: (r) => link.hover(r ? rowsHighlight(lv, [r.row]) : null),
        onClick: (r) => lv.focus(r.row),
      });
      aHost.insertAdjacentHTML("beforeend", `<p class="adv-note">The ten with the largest share.</p>`);
    };
    drawAgri();

    const mBody = section(el, { title: "Municipalities", note: "Land use of every municipality: agricultural land (CBS) and the TOP250NL shares. Click a column to sort; hover a row to find it on the map." });
    aTable = createTable(mBody, {
      caption: "Land by municipality", rank: true, maxHeight: 300, rows: counties.rows, search: "Search municipalities",
      columns: [
        { key: "name", label: "Municipality", align: "l", value: (r) => r.name, html: (r) => `${esc(r.name)} <span class="sub">${esc(r.sub)}</span>` },
        { key: "agri", label: "Agricultural", short: "Agri&shy;cultural", value: (r) => r.v.agri, text: (r) => pct(r.v.agri, 0), bar: { max: 1, color: "rgba(210,196,87,.35)" } },
        { key: "forest", label: "Forest", value: (r) => r.v.forest, text: (r) => pct(r.v.forest, 0) },
        { key: "shrub", label: "Sand", value: (r) => r.v.shrub, text: (r) => pct(r.v.shrub, 0) },
        { key: "developed", label: "Built-up", value: (r) => r.v.developed, text: (r) => pct(r.v.developed, 0) },
      ],
      sort: { key: "agri", dir: "desc" },
      onHover: (r) => link.hover(r ? rowsHighlight(counties, [r]) : null),
      onClick: (r) => counties.focus(r),
    });
  }

  el.insertAdjacentHTML("beforeend", sourcesHtml(data, ["pdok_top250", "cbs_regional"], [
    "The map shares come from Kadaster TOP250NL, a 1:250,000 topographic map: it has forest, sand and other terrain polygons but no farmland or built-up polygons, so farmland & grass is the remainder and built-up is a proxy (1 km squares with 2.5 km or more of road and rail per km²). Small villages and farms are not told apart.",
    "Grass cannot be told from crops in this data, so there is no separate pasture or grassland share.",
    "Agricultural land is CBS land use for 2022 and counts all agricultural land; it can differ from the TOP250NL-based farmland share. Municipalities whose borders changed since 2022 have no figure.",
  ]));

  return {
    onMapHover(h) {
      const r = h.cell >= 0 ? states.rowAtCell(h.cell) : null;
      table.setHot(r ? r.key : null);
      const m = h.cell >= 0 && counties ? counties.rowAtCell(h.cell) : null;
      aTable?.setHot(m ? m.key : null);
      if (shape === "grid") grid?.setHot(r ? r.key : null);
      if (h.cell >= 0 && owner[h.cell] >= 0) {
        let best = null, bv = 0;
        for (const k of LAND_KEYS) { const v = P[k]?.[h.cell] || 0; if (v > bv) { bv = v; best = k; } }
        sb.setHot(best);
      } else sb.setHot(null);
    },
    onEscape() {
      if (pinned) { pin(null); return true; }
      return false;
    },
  };
}
