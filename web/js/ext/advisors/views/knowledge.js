// Knowledge advisor: higher education (HBO/WO degrees), technical & ICT occupations, and 14 Dutch research universities.
import { esc, fin, colorScale, robustDomain, RAMPS } from "../core/util.js";
import { pct, money, int, count3, fmtShort } from "../core/fmt.js";
import { barList, histogram, rampLegend } from "../core/charts.js";
import { createTable } from "../core/table.js";
import { createScatter } from "../core/scatter.js";
import { section, tiles, mapPicker, sourcesHtml, topBy, frameBtn } from "../core/view.js";
import { rowsHighlight } from "../core/data.js";
import { focusPoint } from "../core/frame.js";

export async function mount(ctx) {
  const { app, data, el, link } = ctx;
  const { counties, states } = data.levels;
  const wonders = await app.loadData("wonders").catch(() => null);
  const unis = (wonders?.wonders || []).filter((w) => w.rule === "research_university");

  if (!counties) {
    el.innerHTML = `<p class="adv-empty pad">counties.json is not built, so education and occupation figures are unavailable.</p>`;
    return {};
  }

  const wavg = (k) => {
    let a = 0, w = 0;
    for (const r of counties.rows) if (fin(r.v[k]) && fin(r.v.population)) { a += r.v[k] * r.v.population; w += r.v.population; }
    return w ? a / w : null;
  };
  const totStudents = wonders?.national?.university_enrollment || unis.reduce((a, u) => a + (u.metrics?.enrollment || 0), 0);

  el.insertAdjacentHTML("beforeend", tiles([
    { label: "HBO / WO degree ≈", value: pct(wavg("degrees")), sub: "residents 15–74 (CBS 85525NED)" },
    { label: "Tech & ICT jobs ≈", value: pct(wavg("tech_occ")), sub: "of employed residents (CBS 86277NED)" },
    { label: "Research universities", value: int(unis.length || 14), sub: `${count3(totStudents)} WO students (DUO ${wonders?.national?.wo_year || 2025})` },
  ]));

  // --- map picker & university circles --------------------------------------------------------------------------
  const mapRow = document.createElement("div");
  mapRow.className = "adv-sec adv-mapsec";
  el.appendChild(mapRow);
  mapPicker(ctx, mapRow, {
    value: "degrees",
    options: [
      { value: "degrees", label: "Higher education", lens: () => "degrees" },
      { value: "tech_occ", label: "Tech & ICT", lens: () => "tech_occ" },
      { value: "terrain", label: "Terrain", lens: () => null },
    ],
  });

  const flyTo = (u) => focusPoint(app, u.x, u.y, Math.min(app.cam.maxScale, Math.max(app.cam.scale, (app.cam.fitScale || 1) * 3)));
  let uniBars = null;
  const uniBubbles = ctx.bubbles("unis", {
    rMax: 16, alpha: 0.65,
    tip: (b) => {
      const u = b.it;
      const enr = u.metrics?.enrollment;
      return `<b>${esc(u.name)}</b> (${esc(u.state)})<br>${enr ? `<b>${int(enr)}</b> students (DUO ${u.metrics.year})` : "Distance university (Open Universiteit)"}`;
    },
    onHover: (b) => { uniBars?.setHot(b ? b.key : null); link.hover(b ? { cells: new Set([b.it.cell]), label: b.it.short } : null); },
    onClick: (b) => flyTo(b.it),
  });
  if (unis.length) {
    const uMax = Math.max(1, ...unis.map((u) => u.metrics?.enrollment || 1000));
    uniBubbles.set(unis.map((u) => ({
      key: u.id, x: u.x, y: u.y,
      value: u.metrics?.enrollment || 3000,
      color: "#4a86d6", it: u,
    })), { vMax: uMax });
  }

  // --- universities list ----------------------------------------------------------------------------------------
  if (unis.length) {
    const uSec = section(el, {
      title: `Dutch research universities (${unis.length})`,
      kicker: `DUO ${wonders?.national?.wo_year || 2025}`,
      note: "All funded Dutch research universities ranked by regular degree enrollment. Click a university to fly there.",
    });
    uniBars = barList(uSec, {
      rank: true, ariaLabel: "Dutch research universities",
      rows: unis.map((u) => ({
        key: u.id, label: u.short, full: u.name,
        sub: `${u.metrics?.place || ""} · ${u.state}`,
        value: u.metrics?.enrollment || 0,
        text: u.metrics?.enrollment ? count3(u.metrics.enrollment) : "distance",
        color: "#4a86d6", it: u,
      })),
      onHover: (r) => {
        uniBubbles.setHot(r ? r.key : null);
        link.hover(r ? { cells: new Set([r.it.cell]), label: r.it.short } : null);
      },
      onClick: (r) => flyTo(r.it),
    });
  }

  // --- spread & scatter: degrees vs income ----------------------------------------------------------------------
  const dSec = section(el, { title: "Higher education across municipalities", note: "Share of residents aged 15–74 with an HBO or university (WO) degree (CBS 85525NED)." });
  const dDom = robustDomain(counties.rows.map((r) => r.v.degrees), 0.01) || [0.1, 0.55];
  const hist = histogram(dSec, {
    values: counties.rows.map((r) => ({ key: r.key, v: r.v.degrees })), bins: 25, domain: dDom, height: 110,
    fmt: (v) => pct(v, 0), unitLabel: "municipalities", label: "Municipalities by HBO/WO degree share",
    colorOf: (_, t) => colorScale({ type: "seq", domain: [0, 1], ramp: RAMPS.seq })(t),
    onHover: (bin) => link.hover(bin ? rowsHighlight(counties, bin.keys.map((k) => counties.byKey.get(k)), { dim: true }) : null),
  });

  const sSec = section(el, { title: "Education and income", note: "Each dot is a municipality: HBO/WO degree share across, median household income up, colour = Tech & ICT share. Drag to brush onto the map." });
  const tDom = robustDomain(counties.rows.map((r) => r.v.tech_occ), 0.02) || [0.05, 0.28];
  const tCol = colorScale({ type: "seq", domain: tDom, ramp: RAMPS.heat });
  let table = null;
  const scatter = createScatter(sSec, {
    height: 290,
    points: counties.rows
      .filter((r) => fin(r.v.degrees) && fin(r.v.median_income))
      .map((r) => ({ key: r.key, x: r.v.degrees, y: r.v.median_income, s: r.v.population, c: r.v.tech_occ ?? tDom[0], label: r.name, sub: r.sub, row: r })),
    x: { label: "HBO / WO degree", fmt: (v) => fmtShort("pct", v) },
    y: { label: "Median household income", fmt: money },
    size: { label: "Population", fmt: count3, max: 14, min: 1.5 },
    color: (c) => tCol(c), colorLabel: "Tech & ICT share", colorFmt: (v) => fmtShort("pct", v),
    labels: topBy(counties.rows, (r) => r.v.degrees, { n: 6, min: 50000 }).map((x) => x.r.key),
    onHover: (p) => { link.hover(p ? rowsHighlight(counties, [p.row]) : null); table?.setHot(p ? p.key : null, false); },
    onClick: (p) => counties.focus(p.row),
    onBrush: (set) => {
      const sel = set ? counties.rows.filter((r) => set.has(r.key)) : [];
      link.base(sel.length ? rowsHighlight(counties, sel, { dim: true }) : null, { frame: sel.length > 1 });
      table?.setSelected(set);
      bInfo.innerHTML = sel.length ? `<b>${int(sel.length)}</b> municipalities · ${count3(sel.reduce((a, r) => a + (r.v.population || 0), 0))} residents ${frameBtn()}<button type="button" class="adv-mini" data-clear>Clear</button>` : "";
    },
  });
  sSec.insertAdjacentHTML("beforeend", rampLegend({ ramp: RAMPS.heat, domain: tDom, fmt: (v) => fmtShort("pct", v), label: "Tech & ICT occupations" }));
  const bInfo = document.createElement("div");
  bInfo.className = "adv-brushinfo";
  sSec.appendChild(bInfo);
  const clearSel = () => { scatter.setSelected(null); table?.setSelected(null); link.base(null); bInfo.innerHTML = ""; };
  bInfo.addEventListener("click", (e) => { if (e.target.closest("[data-clear]")) clearSel(); });

  const mSec = section(el, { title: "Municipalities", note: "Highest and lowest educational attainment and technical employment." });
  table = createTable(mSec, {
    caption: "Education and knowledge by municipality", rank: true, maxHeight: 280, rows: counties.rows, search: "Search municipalities",
    columns: [
      { key: "name", label: "Municipality", align: "l", value: (r) => r.name, html: (r) => `${esc(r.name)} <span class="sub">${esc(r.sub)}</span>` },
      { key: "deg", label: "HBO / WO", value: (r) => r.v.degrees, text: (r) => pct(r.v.degrees, 1), bar: { max: dDom[1], color: "rgba(74,134,214,.35)" } },
      { key: "tech", label: "Tech & ICT", value: (r) => r.v.tech_occ, text: (r) => pct(r.v.tech_occ, 1) },
      { key: "inc", label: "Income", value: (r) => r.v.median_income, text: (r) => money(r.v.median_income), hideBelow: 380 },
    ],
    sort: { key: "deg", dir: "desc" },
    onHover: (r) => { link.hover(r ? rowsHighlight(counties, [r]) : null); scatter.setHot(r ? r.key : null); },
    onClick: (r) => counties.focus(r),
  });
  ctx.cleanup(() => table?.destroy());

  el.insertAdjacentHTML("beforeend", sourcesHtml(data, ["cbs_regional", "nl_wonders"], [
    "Educational attainment (CBS 85525NED, 2025) covers residents aged 15–74; suppressed for Schiermonnikoog.",
    "Open Universiteit has no regular campus enrollment count in the DUO WO table (part-time distance institution).",
  ]));

  return {
    onMapHover(h) {
      const r = h.cell >= 0 ? counties.rowAtCell(h.cell) : null;
      scatter.setHot(r ? r.key : null);
      table?.setHot(r ? r.key : null);
      hist.setHot(r ? hist.binOf?.(r.v.degrees)?.i ?? null : null);
    },
    onEscape() {
      if (scatter.selected) { clearSel(); return true; }
      return false;
    },
  };
}
