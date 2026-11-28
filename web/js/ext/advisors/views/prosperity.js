// Prosperity & Housing advisor: WOZ home values, owner-occupied and rented homes (CBS municipal key figures).
// Household income, rents and unemployment are not in the built data, so there is no affordability ratio or poverty chart;
// a closing "Not shown yet" block says so and names the source.
import { esc, fin, colorScale, robustDomain, RAMPS } from "../core/util.js";
import { money, pct, int, count3, fmtShort } from "../core/fmt.js";
import { barList, histogram, stackedBars, rampLegend, swatchLegend } from "../core/charts.js";
import { createTable } from "../core/table.js";
import { createScatter } from "../core/scatter.js";
import { section, tiles, segmented, mapPicker, emptyState, sourcesHtml, topBy, frameBtn } from "../core/view.js";
import { rowsHighlight } from "../core/data.js";

export function mount(ctx) {
  const { app, data, el, link } = ctx;
  const n = data.nat;
  const { states, metros, counties } = data.levels;

  if (!counties) {
    emptyState(el, data, {
      lead: "counties.json is not built, so the housing figures are missing and nothing is drawn here.",
      shows: ["WOZ home values by municipality, city and province", "Owner-occupied, rented and housing-corporation homes"],
      needs: [{ id: "cbs_regional", note: "Municipal key figures (WOZ value, housing stock by tenure)." }],
    });
    return {};
  }

  // Population-weighted mean of a municipal share: homes are not in the data, so residents stand in for them (approximate).
  const wavg = (k) => {
    let a = 0, w = 0;
    for (const r of counties.rows) if (fin(r.v[k]) && fin(r.v.population)) { a += r.v[k] * r.v.population; w += r.v.population; }
    return w ? a / w : null;
  };

  el.insertAdjacentHTML("beforeend", tiles([
    { label: "Home value", value: money(n.home_value), sub: "average WOZ value" },
    { label: "Owner-occupied ≈", value: pct(wavg("homeownership")), sub: "of homes, weighted by residents" },
    { label: "Rented ≈", value: pct(wavg("rental")), sub: "of homes, incl. housing corporations" },
  ]));

  // --- the map: home value by default --------------------------------------------------------------------------
  const mapRow = document.createElement("div");
  mapRow.className = "adv-sec adv-mapsec";
  el.appendChild(mapRow);
  const lensOpt = (value, label, id) => ({ value, label, lens: () => id });
  const picker = mapPicker(ctx, mapRow, {
    value: "home",
    options: [lensOpt("home", "Home value", "home"), lensOpt("homeownership", "Owner-occupied", "homeownership"), lensOpt("rental", "Rented", "rental"), { value: "terrain", label: "Terrain", lens: () => null }],
  });

  // --- what a home is worth -------------------------------------------------------------------------------------
  const wBody = section(el, { title: "What a home is worth", note: "Average WOZ value of homes, the municipal tax valuation (CBS): not a sale price. Hover a bar to see the place on the map; click to open it." });
  const wHost = document.createElement("div");
  let wLevel = "counties";
  segmented(wBody, { label: "Areas", value: wLevel, options: [{ value: "counties", label: "Municipalities" }, { value: "metros", label: "Cities" }, { value: "states", label: "Provinces" }], onChange: (v) => { wLevel = v; drawWorth(); } });
  wBody.appendChild(wHost);
  function drawWorth() {
    wHost.innerHTML = "";
    const lv = data.levels[wLevel];
    const high = topBy(lv.rows, (r) => r.v.home_value, { n: 8 });
    const low = topBy(lv.rows, (r) => r.v.home_value, { n: 8, asc: true });
    const max = Math.max(1, ...high.map((x) => x.v));
    const mk = (list) => list.map((x) => ({ key: x.r.key, label: x.r.name, sub: wLevel === "states" ? "" : x.r.sub, value: x.v, text: money(x.v), row: x.r }));
    const o = { max, onHover: (r) => link.hover(r ? rowsHighlight(lv, [r.row]) : null), onClick: (r) => lv.focus(r.row) };
    wHost.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">Highest</h4>`);
    barList(wHost, { ...o, rows: mk(high), ariaLabel: "Highest home values" });
    wHost.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">Lowest</h4>`);
    barList(wHost, { ...o, rows: mk(low), ariaLabel: "Lowest home values" });
  }
  drawWorth();

  const hBody = section(el, { title: "How home values are spread", note: "Municipalities by average WOZ value. Hover a bar to outline those municipalities on the map." });
  const hDom = robustDomain(counties.rows.map((r) => r.v.home_value), 0.01) || [200000, 800000];
  const hist = histogram(hBody, {
    values: counties.rows.map((r) => ({ key: r.key, v: r.v.home_value })), bins: 30, domain: hDom, height: 120,
    fmt: (v) => money(v), unitLabel: "municipalities", label: "Histogram of municipal average WOZ values",
    colorOf: (_, t) => colorScale({ type: "seq", domain: [0, 1], ramp: RAMPS.gold })(t),
    markers: fin(n.home_value) ? [{ v: n.home_value, label: `Netherlands ${money(n.home_value)}` }] : [],
    onHover: (bin) => link.hover(bin ? rowsHighlight(counties, bin.keys.map((k) => counties.byKey.get(k)), { dim: true }) : null),
  });

  // --- owning and renting ---------------------------------------------------------------------------------------
  const oBody = section(el, { title: "Owning and renting", note: "Each dot is a municipality: share of homes that are owner-occupied across, average WOZ value up, size = population, colour = density. Drag a rectangle to select municipalities; hover the map to find one here." });
  const oCtl = document.createElement("div");
  oCtl.className = "adv-row";
  oBody.appendChild(oCtl);
  oCtl.innerHTML = `<span class="adv-note">Colour the map by</span><button type="button" class="adv-mini" data-map="homeownership">owner-occupied</button><button type="button" class="adv-mini" data-map="rental">rented</button>`;
  oCtl.addEventListener("click", (e) => { const v = e.target.closest("[data-map]")?.dataset.map; if (v) picker.set(v); });
  const dDom = robustDomain(counties.rows.map((r) => r.v.density), 0.02, true) || [1, 2000];
  const dColor = colorScale({ type: "seq", domain: dDom, log: true, ramp: RAMPS.heat });
  const pts = counties.rows.filter((r) => fin(r.v.homeownership) && fin(r.v.home_value));
  const scatter = createScatter(oBody, {
    height: 310,
    points: pts.map((r) => ({ key: r.key, x: r.v.homeownership, y: r.v.home_value, s: r.v.population, c: r.v.density, label: r.name, sub: r.sub, row: r })),
    x: { label: "Owner-occupied homes", fmt: (v) => fmtShort("pct", v) },
    y: { label: "Average WOZ value", fmt: money },
    size: { label: "Population", fmt: count3, max: 14, min: 1.4 },
    color: (c) => dColor(c), colorLabel: "Density", colorFmt: (v) => `${fmtShort("float", v)} /km²`,
    labels: topBy(counties.rows, (r) => r.v.population, { n: 6 }).map((x) => x.r.key),
    onHover: (p) => { link.hover(p ? rowsHighlight(counties, [p.row]) : null); table.setHot(p ? p.key : null, false); },
    onClick: (p) => counties.focus(p.row),
    onBrush: (set) => {
      const sel = set ? counties.rows.filter((r) => set.has(r.key)) : [];
      link.base(sel.length ? rowsHighlight(counties, sel, { dim: true }) : null, { frame: sel.length > 1 });
      table.setSelected(set);
      selInfo.innerHTML = sel.length ? `<b>${int(sel.length)}</b> municipalities · ${count3(sel.reduce((a, r) => a + (r.v.population || 0), 0))} people ${frameBtn()}<button type="button" class="adv-mini" data-clear>Clear</button>` : "";
    },
  });
  oBody.insertAdjacentHTML("beforeend", rampLegend({ ramp: RAMPS.heat, domain: dDom, log: true, fmt: (v) => fmtShort("float", v), label: "People per km²" }));
  const selInfo = document.createElement("div");
  selInfo.className = "adv-brushinfo";
  oBody.appendChild(selInfo);
  const clearSel = () => { scatter.setSelected(null); table.setSelected(null); link.base(null); selInfo.innerHTML = ""; };
  selInfo.addEventListener("click", (e) => { if (e.target.closest("[data-clear]")) clearSel(); });

  // --- tenure by province ---------------------------------------------------------------------------------------
  const tBody = section(el, { title: "Who owns the homes, by province", note: "Share of homes owner-occupied, rented from a housing corporation and rented from another landlord. Municipal shares weighted by residents: close to each province's own figure, not exact. Click a province to open it." });
  const parts = [
    { key: "owner", label: "Owner-occupied", color: "#3f9c82" },
    { key: "other", label: "Rented, other landlord", color: "#d9a457" },
    { key: "corp", label: "Rented, housing corporation", color: "#4a86d6" },
  ];
  const stRows = states.rows.filter((r) => fin(r.v.homeownership)).sort((a, b) => b.v.homeownership - a.v.homeownership).map((r) => {
    const own = r.v.homeownership, rent = fin(r.v.rental) ? r.v.rental : null, corp = fin(r.v.corporation) ? Math.min(r.v.corporation, rent ?? r.v.corporation) : null;
    return { key: r.key, label: r.name, row: r, parts: { owner: own, other: rent != null && corp != null ? Math.max(0, rent - corp) : null, corp }, total: 1, text: `${pct(own, 0)} owned` };
  });
  const stacks = stackedBars(tBody, {
    rows: stRows, keys: parts, normalize: true, fmt: (v) => pct(v), ariaLabel: "Homes by tenure and province",
    onHover: (x) => link.hover(x?.row ? rowsHighlight(states, [x.row.row]) : null),
    onClick: (x) => states.focus(x.row.row),
  });
  tBody.insertAdjacentHTML("beforeend", swatchLegend(parts.map((p) => ({ label: p.label, color: p.color }))));

  // --- table ----------------------------------------------------------------------------------------------------
  const mBody = section(el, { title: "Municipalities", note: "Every municipality. Click a column to sort; hover a row to find it on the map." });
  const table = createTable(mBody, {
    caption: "Housing by municipality", rank: true, maxHeight: 280, rows: counties.rows, search: "Search municipalities",
    columns: [
      { key: "name", label: "Municipality", align: "l", value: (r) => r.name, html: (r) => `${esc(r.name)} <span class="sub">${esc(r.sub)}</span>` },
      { key: "population", label: "People", value: (r) => r.v.population, text: (r) => count3(r.v.population) },
      { key: "home", label: "Home value", value: (r) => r.v.home_value, text: (r) => money(r.v.home_value), bar: { max: hDom[1], color: "rgba(224,181,76,.35)" } },
      { key: "own", label: "Owned", value: (r) => r.v.homeownership, text: (r) => pct(r.v.homeownership, 0) },
      { key: "rent", label: "Rented", value: (r) => r.v.rental, text: (r) => pct(r.v.rental, 0) },
    ],
    sort: { key: "home", dir: "desc" },
    onHover: (r) => { link.hover(r ? rowsHighlight(counties, [r]) : null); scatter.setHot(r ? r.key : null); },
    onClick: (r) => counties.focus(r),
  });
  ctx.cleanup(() => table.destroy());

  // --- what is missing ------------------------------------------------------------------------------------------
  emptyState(el, data, {
    title: "Not shown yet",
    lead: "Household income, rents and unemployment are not in the built data, so this advisor has no affordability ratio (home value against income), rent or unemployment chart.",
    needs: [{ id: "cbs_regional", note: "Household income (table 86380NED) is named in this source but has not been fetched." }],
  });

  el.insertAdjacentHTML("beforeend", sourcesHtml(data, ["cbs_regional"], [
    `Municipality figures are ${esc(data.countyVintage)}; each column names the CBS year of its figure (WOZ values 2026, housing 2025).`,
    "WOZ is the value a municipality puts on a home for tax purposes. It is an average per municipality, not a sale price and not a median.",
    "Owner-occupied and rented are shares of homes. Province and national values marked ≈ are means of municipal shares weighted by residents.",
    ...(data.countiesOffMap ? [`${int(data.countiesOffMap)} of the smallest municipalities are smaller than one hex, so selecting them outlines nothing on the map.`] : []),
  ]));

  return {
    onMapHover(h) {
      const r = h.cell >= 0 ? counties.rowAtCell(h.cell) : null;
      scatter.setHot(r ? r.key : null);
      table.setHot(r ? r.key : null);
      hist.setHot(r ? hist.binOf?.(r.v.home_value)?.i ?? null : null);
    },
    onEscape() {
      if (scatter.selected) { clearSel(); return true; }
      return false;
    },
  };
}
