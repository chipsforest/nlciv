// Economy advisor: GDP by province and SBI 2008 industry, city employee jobs and district specialisation.
import { esc, fin, ratio, colorScale, robustDomain, RAMPS } from "../core/util.js";
import { money, pct, int, count3, fmtShort } from "../core/fmt.js";
import { barList, shareBar, rampLegend } from "../core/charts.js";
import { createTable } from "../core/table.js";
import { createScatter } from "../core/scatter.js";
import { section, tiles, segmented, mapPicker, sourcesHtml, topBy, frameBtn } from "../core/view.js";
import { rowsHighlight } from "../core/data.js";

const IND_COLORS = [
  "#5a8dd6", "#c2643a", "#3f9c82", "#d0a23a", "#9a7bc9", "#d98a2b",
  "#4f9ad6", "#c46a4f", "#7aa84f", "#c25b9a", "#6a8fb8", "#9a8f9e",
];

export async function mount(ctx) {
  const { app, data, el, link } = ctx;
  const distData = await app.loadData("districts").catch(() => null);
  const nat = data.nat;
  const nation = data.nation;
  const { states, metros } = data.levels;
  const statesRaw = app.data.states || [];
  const totalJobs = Object.values(nat.jobs || {}).reduce((a, v) => a + (fin(v) ? v : 0), 0);

  el.insertAdjacentHTML("beforeend", tiles([
    { label: "National GDP", value: money(nat.gdp), sub: `${nation.gdp_vintage || "CBS Regional Accounts"} · basic prices` },
    { label: "GDP per resident", value: money(ratio(nat.gdp, nat.population)), sub: `${count3(nat.population)} residents` },
    { label: "Employee jobs", value: count3(totalJobs), sub: `${nation.vintage || "CBS"} · workplace count` },
    { label: "Unemployment", value: pct(nat.unemployment), sub: "CBS labour force 15–74" },
  ]));

  // --- map picker -----------------------------------------------------------------------------------------------
  const mapRow = document.createElement("div");
  mapRow.className = "adv-sec adv-mapsec";
  el.appendChild(mapRow);
  mapPicker(ctx, mapRow, {
    value: "unemployment",
    options: [
      { value: "unemployment", label: "Unemployment", lens: () => "unemployment" },
      { value: "income", label: "Median income", lens: () => "income" },
      { value: "tech_occ", label: "Tech & ICT jobs", lens: () => "tech_occ" },
      { value: "terrain", label: "Terrain", lens: () => null },
    ],
  });

  // --- GDP by province ------------------------------------------------------------------------------------------
  const gBody = section(el, {
    title: "Gross domestic product by province",
    note: "Regional accounts (CBS 85925NED, 2023): official provincial GVA measured where the work is done. City GDP in City View and the table below is estimated from COROP GVA using municipal jobs.",
  });
  let gMode = "gdp";
  segmented(gBody, {
    label: "Metric", value: gMode,
    options: [{ value: "gdp", label: "Total GDP" }, { value: "pc", label: "GDP per person" }],
    onChange: (v) => { gMode = v; drawGdp(); },
  });
  const gHost = document.createElement("div");
  gBody.appendChild(gHost);
  let gdpBars = null;
  function drawGdp() {
    gHost.innerHTML = "";
    const rows = states.rows
      .filter((r) => fin(gMode === "gdp" ? r.v.gdp : r.v.gdp_pc))
      .sort((a, b) => (gMode === "gdp" ? b.v.gdp - a.v.gdp : b.v.gdp_pc - a.v.gdp_pc));
    gdpBars = barList(gHost, {
      rank: true, ariaLabel: "Provinces by GDP",
      rows: rows.map((r) => {
        const val = gMode === "gdp" ? r.v.gdp : r.v.gdp_pc;
        return {
          key: r.key, label: r.name, sub: gMode === "gdp" ? `${money(r.v.gdp_pc)} / person` : money(r.v.gdp),
          value: val, text: money(val), color: "#c9a43a", row: r,
        };
      }),
      onHover: (x) => link.hover(x ? rowsHighlight(states, [x.row]) : null),
      onClick: (x) => states.focus(x.row),
    });
  }
  drawGdp();

  // --- national industry mix (GDP + jobs) -----------------------------------------------------------------------
  const iBody = section(el, {
    title: "What the economy makes",
    note: "Breakdown of national gross value added (CBS 85925NED) and employee jobs (CBS 83582NED) by SBI 2008 sector group.",
  });
  let mixMode = "gdp";
  segmented(iBody, {
    label: "Measure", value: mixMode,
    options: [{ value: "gdp", label: "GDP share" }, { value: "jobs", label: "Jobs share" }],
    onChange: (v) => { mixMode = v; drawMix(); },
  });
  const mixHost = document.createElement("div");
  iBody.appendChild(mixHost);
  function drawMix() {
    mixHost.innerHTML = "";
    const meta = mixMode === "gdp" ? (nation.gdp_industries || {}) : (nation.industries || {});
    const vals = mixMode === "gdp" ? (nat.gdp_by_industry || {}) : (nat.jobs || {});
    const parts = Object.entries(meta)
      .map(([key, label], i) => ({
        key, label: String(label).replace(/\s*\([^)]*\)\s*$/, ""),
        value: vals[key] ?? 0,
        color: IND_COLORS[i % IND_COLORS.length],
        text: mixMode === "gdp" ? money(vals[key]) : count3(vals[key]),
      }))
      .filter((p) => fin(p.value) && p.value > 0)
      .sort((a, b) => b.value - a.value);
    shareBar(mixHost, { parts });
    barList(mixHost, {
      compact: true, ariaLabel: "Sectors",
      rows: parts.map((p) => ({ ...p, sub: "" })),
    });
  }
  drawMix();

  // --- cities: jobs vs population & specialisation --------------------------------------------------------------
  const cBody = section(el, {
    title: "City jobs and districts",
    note: "Municipalities of at least 75,000 inhabitants (plus Lelystad). Jobs count employees where they work (CBS 83582NED, 2025). Hover a dot to find the city on the map.",
  });
  const cityEmp = (r) => {
    const dc = distData?.cities?.[r.key];
    if (fin(dc?.emp)) return dc.emp;
    const raw = (app.data.cities || []).find((c) => c.id === r.key);
    return raw ? Object.values(raw.jobs || {}).reduce((a, v) => a + (fin(v) ? v : 0), 0) : null;
  };
  const dDom = robustDomain(metros.rows.map((r) => r.v.tech_occ), 0.02) || [0.08, 0.3];
  const sColor = colorScale({ type: "seq", domain: dDom, ramp: RAMPS.seq });
  const scatter = createScatter(cBody, {
    height: 290,
    points: metros.rows
      .filter((r) => fin(r.v.population) && fin(cityEmp(r)))
      .map((r) => ({
        key: r.key, x: r.v.population, y: cityEmp(r), s: cityEmp(r),
        c: r.v.tech_occ ?? dDom[0], label: r.name, sub: r.sub, row: r,
      })),
    x: { label: "Residents", fmt: (v) => count3(v), log: true },
    y: { label: "Employee jobs", fmt: (v) => count3(v), log: true },
    size: { label: "Jobs", fmt: count3, max: 14, min: 3 },
    color: (c) => sColor(c), colorLabel: "Technical & ICT share", colorFmt: (v) => fmtShort("pct", v),
    labels: topBy(metros.rows, (r) => cityEmp(r), { n: 8 }).map((x) => x.r.key),
    onHover: (p) => { link.hover(p ? rowsHighlight(metros, [p.row]) : null); cTable.setHot(p ? p.key : null, false); },
    onClick: (p) => metros.focus(p.row),
    onBrush: (set) => {
      const sel = set ? metros.rows.filter((r) => set.has(r.key)) : [];
      link.base(sel.length ? rowsHighlight(metros, sel, { dim: true }) : null, { frame: sel.length > 1 });
      cTable.setSelected(set);
      bInfo.innerHTML = sel.length ? `<b>${int(sel.length)}</b> cities · ${count3(sel.reduce((a, r) => a + (cityEmp(r) || 0), 0))} jobs ${frameBtn()}<button type="button" class="adv-mini" data-clear>Clear</button>` : "";
    },
  });
  cBody.insertAdjacentHTML("beforeend", rampLegend({ ramp: RAMPS.seq, domain: dDom, fmt: (v) => fmtShort("pct", v), label: "Technical & ICT occupation share" }));
  const bInfo = document.createElement("div");
  bInfo.className = "adv-brushinfo";
  cBody.appendChild(bInfo);
  const clearSel = () => { scatter.setSelected(null); cTable.setSelected(null); link.base(null); bInfo.innerHTML = ""; };
  bInfo.addEventListener("click", (e) => { if (e.target.closest("[data-clear]")) clearSel(); });

  const tBody = section(el, { title: "Cities table", note: "All 56 Dutch cities ranked by workplace jobs, estimated GDP and district specialisation." });
  const cTable = createTable(tBody, {
    caption: "Cities economy", rank: true, maxHeight: 300, rows: metros.rows, search: "Search cities",
    columns: [
      { key: "name", label: "City", align: "l", value: (r) => r.name, html: (r) => `${esc(r.name)} <span class="sub">${esc(r.sub)}</span>` },
      { key: "gdp", label: "GDP", value: (r) => r.v.gdp, text: (r) => (r.v.gdp != null ? `≈${money(r.v.gdp)}` : "–") },
      { key: "jobs", label: "Jobs", value: (r) => cityEmp(r), text: (r) => count3(cityEmp(r)), bar: { max: Math.max(...metros.rows.map((r) => cityEmp(r) || 0), 1), color: "rgba(201,164,58,.35)" } },
      { key: "type", label: "City type", align: "l", value: (r) => distData?.cities?.[r.key]?.badge?.label || "", text: (r) => distData?.cities?.[r.key]?.badge?.label || "–", hideBelow: 420 },
      { key: "pop", label: "Pop.", value: (r) => r.v.population, text: (r) => count3(r.v.population) },
      { key: "inc", label: "Income", value: (r) => r.v.median_income, text: (r) => money(r.v.median_income), hideBelow: 420 },
    ],
    sort: { key: "jobs", dir: "desc" },
    onHover: (r) => { link.hover(r ? rowsHighlight(metros, [r]) : null); scatter.setHot(r ? r.key : null); },
    onClick: (r) => metros.focus(r),
  });
  ctx.cleanup(() => cTable.destroy());

  el.insertAdjacentHTML("beforeend", sourcesHtml(data, ["cbs_economy", "cbs_regional"], [
    `Regional GDP (${esc(nation.gdp_vintage || "CBS 85925NED")}) is published per province and COROP region; city/municipality GDP figures (≈) are estimated by disaggregating parent COROP GVA across SBI 2008 sectors using municipal employee job shares.`,
    `Workplace employee jobs (CBS 83582NED, ${esc(distData?.year || "2025")}) exclude self-employed workers; confidentiality suppressions in small municipal sectors stay null or are recovered only from exact parent aggregates.`,
  ]));

  return {
    onMapHover(h) {
      const m = h.cell >= 0 ? metros.rowAtCell(h.cell) : null;
      const sr = h.cell >= 0 ? states.rowAtCell(h.cell) : null;
      scatter.setHot(m ? m.key : null);
      cTable.setHot(m ? m.key : null);
      gdpBars?.setHot(sr?.key ?? null);
    },
    onEscape() {
      if (scatter.selected) { clearSel(); return true; }
      return false;
    },
  };
}
