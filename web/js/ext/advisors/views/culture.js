// Culture advisor: Wonders (national parks, Ramsar wetlands, research universities), Health (RIVM/CBS 2024),
// Religious affiliation (CBS 2010–2015), and KNMI Earthquakes (2000–2026).
import { esc, fin } from "../core/util.js";
import { pct, int, count3 } from "../core/fmt.js";
import { barList, stackedBars, swatchLegend } from "../core/charts.js";
import { createTable } from "../core/table.js";
import { section, tiles, segmented, mapPicker, sourcesHtml, topBy } from "../core/view.js";
import { rowsHighlight } from "../core/data.js";
import { focusPoint } from "../core/frame.js";

const KIND_COLOR = { natural: "#6e9a3c", coastal: "#2fa4b8", university: "#4a86d6" };

export async function mount(ctx) {
  const { app, data, el, link } = ctx;
  const { counties, states } = data.levels;
  const [wondersDoc, disastersDoc] = await Promise.all([
    app.loadData("wonders").catch(() => null),
    app.loadData("disasters").catch(() => null),
  ]);
  const wonders = wondersDoc?.wonders || [];
  const quakesNat = disastersDoc?.national || {};

  const wavg = (k) => {
    if (!counties) return null;
    let a = 0, w = 0;
    for (const r of counties.rows) if (fin(r.v[k]) && fin(r.v.population)) { a += r.v[k] * r.v.population; w += r.v.population; }
    return w ? a / w : null;
  };

  const nParks = wonders.filter((w) => w.rule === "national_park").length || (wondersDoc?.national?.parks_count || 22);
  const nWet = wonders.filter((w) => w.rule === "wetland").length || 6;
  const nUni = wonders.filter((w) => w.rule === "research_university").length || 14;
  const nLm = wonders.filter((w) => w.rule === "dutch_landmark").length;
  el.insertAdjacentHTML("beforeend", tiles([
    { label: "Wonders", value: int(wonders.length || 49), sub: `${nParks} parks · ${nWet} wetlands · ${nUni} univs${nLm ? ` · ${nLm} icons` : ""}` },
    { label: "Good health ≈", value: pct(wavg("amenities")), sub: "adults 18+ (Gezondheidsmonitor 2024)" },
    { label: "Religious affiliation ≈", value: pct(wavg("faith")), sub: "15+ survey (CBS 2010–2015)" },
    { label: "Dutch earthquakes", value: int(quakesNat.total ?? 0), sub: `M ≥ 1.0 since 2000 (max M ${quakesNat.max_mag ?? "–"})` },
  ]));

  // --- map picker -----------------------------------------------------------------------------------------------
  const mapRow = document.createElement("div");
  mapRow.className = "adv-sec adv-mapsec";
  el.appendChild(mapRow);
  const picker = mapPicker(ctx, mapRow, {
    value: "amenities",
    options: [
      { value: "amenities", label: "Good health", lens: () => "amenities" },
      { value: "mhlth", label: "Mental distress", lens: () => "mhlth" },
      { value: "faith", label: "Faith %", lens: () => "faith" },
      { value: "faith_tradition", label: "Denomination", lens: () => "faith_tradition" },
      { value: "disasters", label: "Earthquakes", lens: () => "disasters" },
      { value: "terrain", label: "Terrain", lens: () => null },
    ],
  });

  const flyTo = (pt) => focusPoint(app, pt.x, pt.y, Math.min(app.cam.maxScale, Math.max(app.cam.scale, (app.cam.fitScale || 1) * 3)));

  // --- wonders list + map bubbles -------------------------------------------------------------------------------
  let wBars = null;
  const wBubbles = ctx.bubbles("wonders", {
    rMax: 13, alpha: 0.6,
    tip: (b) => {
      const w = b.it;
      const m = w.metrics || {};
      const sub = m.hectares ? `${int(m.hectares)} ha (${m.area_km2} km²)` : m.area_km2 ? `${m.area_km2} km²` : m.enrollment ? `${int(m.enrollment)} students` : "";
      return `<b>${esc(w.name)}</b> (${esc(w.state)})<br>${esc(m.unit_type || "Research university")}${sub ? ` · <b>${sub}</b>` : ""}`;
    },
    onHover: (b) => {
      wBars?.setHot(b ? b.key : null);
      link.hover(b ? { cells: new Set(b.it.cells || [b.it.cell]), label: b.it.short } : null);
    },
    onClick: (b) => flyTo(b.it),
  });

  if (wonders.length) {
    const wSec = section(el, {
      title: "Wonders of the Netherlands",
      note: "All 22 Dutch National Parks, the 6 largest separate Ramsar wetlands, 14 funded research universities, and curated Dutch icons. Click any site to outline and fly to it.",
    });
    let ruleFilter = "national_park";
    segmented(wSec, {
      label: "Category", value: ruleFilter,
      options: [
        { value: "national_park", label: `National Parks (${nParks})` },
        { value: "wetland", label: `Wetlands (${nWet})` },
        { value: "research_university", label: `Universities (${nUni})` },
        ...(nLm ? [{ value: "dutch_landmark", label: `Dutch Icons (${nLm})` }] : []),
        { value: "all", label: `All (${wonders.length})` },
      ],
      onChange: (v) => { ruleFilter = v; drawWonders(); },
    });
    const wHost = document.createElement("div");
    wSec.appendChild(wHost);
    function drawWonders() {
      wHost.innerHTML = "";
      const vis = ruleFilter === "all" ? wonders : wonders.filter((w) => w.rule === ruleFilter);
      wBubbles.set(vis.map((w) => ({
        key: w.id, x: w.x, y: w.y,
        value: w.metrics?.area_km2 || (w.metrics?.enrollment ? w.metrics.enrollment / 200 : 40),
        color: KIND_COLOR[w.kind] || "#c25b9a", it: w,
      })));
      wBars = barList(wHost, {
        rank: true, ariaLabel: "Wonders",
        rows: vis.map((w) => {
          const m = w.metrics || {};
          const v = m.hectares ?? m.area_km2 ?? m.enrollment ?? (vis.length - (w.rank || 0) + 1);
          const txt = m.hectares ? `${count3(m.hectares)} ha` : m.area_km2 ? `${int(m.area_km2)} km²` : m.enrollment ? count3(m.enrollment) : (m.unit_type || "Icon");
          return { key: w.id, label: w.short, full: w.name, sub: `${w.state} · ${m.subtitle || m.unit_type || "University"}`, value: v, text: txt, color: KIND_COLOR[w.kind] || "#c25b9a", it: w };
        }),
        onHover: (r) => {
          wBubbles.setHot(r ? r.key : null);
          link.hover(r ? { cells: new Set(r.it.cells || [r.it.cell]), label: r.it.short } : null);
        },
        onClick: (r) => flyTo(r.it),
      });
    }
    drawWonders();
  }

  // --- wellbeing (RIVM/CBS Gezondheidsmonitor 2024) --------------------------------------------------------------
  if (counties && counties.rows.some((r) => fin(r.v.amenities))) {
    const hSec = section(el, {
      title: "Perceived health and mental distress (2024)",
      kicker: "RIVM / CBS 86137NED",
      note: "Share of adults aged 18+ reporting good/very good perceived health vs anxiety/depression feelings (MHI-5 ≤ 76). Suppressed for Schiermonnikoog and Vlieland.",
    });
    let hMetric = "amenities";
    segmented(hSec, {
      label: "Metric", value: hMetric,
      options: [{ value: "amenities", label: "Good health" }, { value: "mhlth", label: "Mental distress" }],
      onChange: (v) => { hMetric = v; picker.set(v); drawHealth(); },
    });
    const hHost = document.createElement("div");
    hSec.appendChild(hHost);
    function drawHealth() {
      hHost.innerHTML = "";
      const high = topBy(counties.rows, (r) => r.v[hMetric], { n: 6 });
      const low = topBy(counties.rows, (r) => r.v[hMetric], { n: 6, asc: true });
      const color = hMetric === "amenities" ? "#6b9272" : "#9a6c9e";
      const mk = (list) => list.map((x) => ({ key: x.r.key, label: x.r.name, sub: x.r.sub, value: x.v, text: pct(x.v, 1), color, row: x.r }));
      hHost.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">Highest</h4>`);
      barList(hHost, { rows: mk(high), compact: true, onHover: (x) => link.hover(x ? rowsHighlight(counties, [x.row]) : null), onClick: (x) => counties.focus(x.row) });
      hHost.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">Lowest</h4>`);
      barList(hHost, { rows: mk(low), compact: true, onHover: (x) => link.hover(x ? rowsHighlight(counties, [x.row]) : null), onClick: (x) => counties.focus(x.row) });
    }
    drawHealth();
  }

  // --- faith by province (CBS 83288NED) -------------------------------------------------------------------------
  if (states && states.rows.some((r) => fin(r.v.faith))) {
    const fSec = section(el, {
      title: "Religious affiliation by province (2010–2015)",
      kicker: "CBS 83288NED (discontinued)",
      note: "Survey share of residents aged 15+ affiliated with a denomination. Note that unaffiliated residents outnumber every single denomination in 7 of 12 provinces.",
    });
    const sorted = states.rows.filter((r) => fin(r.v.faith)).sort((a, b) => b.v.faith - a.v.faith);
    barList(fSec, {
      rank: true, ariaLabel: "Provincial religious affiliation",
      rows: sorted.map((r) => ({ key: r.key, label: r.name, value: r.v.faith, text: pct(r.v.faith, 0), color: "#aa8b48", row: r })),
      onHover: (x) => link.hover(x ? rowsHighlight(states, [x.row]) : null),
      onClick: (x) => states.focus(x.row),
    });
  }

  // --- KNMI earthquakes -----------------------------------------------------------------------------------------
  let qTable = null;
  if (disastersDoc && (disastersDoc.by_year || []).length) {
    const qSec = section(el, {
      title: "Earthquakes (KNMI 2000–2026)",
      kicker: "KNMI FDSNWS",
      note: "Domestic earthquakes M ≥ 1.0: gas/salt-extraction induced earthquakes (north) and tectonic fault quakes (Roer Valley, south). Click a year or municipality to inspect.",
    });
    const QK = [{ key: "induced", label: "Induced", color: "#e87e3c" }, { key: "tectonic", label: "Tectonic", color: "#5a8dd6" }];
    const recentYears = disastersDoc.by_year.slice(-15).reverse();
    stackedBars(qSec, {
      rows: recentYears.map((y) => ({
        key: String(y.year), label: String(y.year),
        sub: y.max_mag != null ? `max M ${y.max_mag.toFixed(1)}` : "",
        parts: { induced: y.induced, tectonic: y.tectonic },
        total: y.total, text: int(y.total),
      })),
      keys: QK, fmt: (x) => int(x), ariaLabel: "Annual Dutch earthquakes",
    });
    qSec.insertAdjacentHTML("beforeend", swatchLegend(QK));

    const hitRows = (disastersDoc.municipalities?.rows || [])
      .filter((r) => r[1] > 0)
      .map((r) => ({ geoid: r[0], total: r[1], induced: r[2], tectonic: r[3], max_mag: r[4], last: r[5], cRow: counties?.byKey.get(r[0]) }))
      .filter((r) => r.cRow);
    const tSec = section(el, { title: "Earthquake-hit municipalities", note: "Municipalities with at least one M ≥ 1.0 epicentre since 2000." });
    qTable = createTable(tSec, {
      caption: "Municipalities hit by KNMI earthquakes", rank: true, maxHeight: 260,
      rows: hitRows.map((r) => ({ ...r, key: r.geoid, name: r.cRow.name, sub: r.cRow.sub })),
      columns: [
        { key: "name", label: "Municipality", align: "l", value: (r) => r.name, html: (r) => `${esc(r.name)} <span class="sub">${esc(r.sub)}</span>` },
        { key: "tot", label: "Quakes", value: (r) => r.total, text: (r) => int(r.total), bar: { max: Math.max(...hitRows.map((x) => x.total), 1), color: "rgba(232,126,60,.4)" } },
        { key: "mag", label: "Max M", value: (r) => r.max_mag, text: (r) => (fin(r.max_mag) ? r.max_mag.toFixed(1) : "–") },
        { key: "last", label: "Latest", value: (r) => r.last, text: (r) => r.last || "–", hideBelow: 380 },
      ],
      sort: { key: "tot", dir: "desc" },
      onHover: (r) => link.hover(r?.cRow ? rowsHighlight(counties, [r.cRow]) : null),
      onClick: (r) => { if (r?.cRow) counties.focus(r.cRow); },
    });
    ctx.cleanup(() => qTable?.destroy());
  }

  el.insertAdjacentHTML("beforeend", sourcesHtml(data, ["nl_wonders", "pdok_wetlands", "rivm_health", "cbs_religion", "knmi_hazards"], [
    "CBS religious affiliation (83288NED) is a discontinued 2010–2015 provincial survey and has no municipal breakdown.",
    "KNMI catalog excludes foreign earthquakes outside Dutch borders.",
  ]));

  return {
    onMapHover(h) {
      const r = h.cell >= 0 && counties ? counties.rowAtCell(h.cell) : null;
      qTable?.setHot(r?.key ?? null, false);
    },
    onEscape() { return false; },
  };
}
