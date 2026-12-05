// Energy & Resources advisor: power plants, onshore/offshore wind, NLOG oil & gas fields, agricultural solar potential
// zones (resources.json), plus provincial installed wind and solar capacity from CBS 85004NED.
import { esc, fin } from "../core/util.js";
import { int, count3, mw } from "../core/fmt.js";
import { barList, stackedBars, swatchLegend, sizeLegend } from "../core/charts.js";
import { createTable } from "../core/table.js";
import { section, tiles, chips, segmented, sourcesHtml } from "../core/view.js";
import { focusPoint } from "../core/frame.js";
import { icon } from "../../../ui/icon.js";

export function mount(ctx) {
  const { app, data, el, link } = ctx;
  const res = app.data.resources;
  const { states } = data.levels;

  if (!res || !res.items?.length) {
    el.innerHTML = `<p class="adv-empty pad">resources.json is not built, so no energy or subsurface sites can be shown.</p>`;
    return {};
  }

  const types = res.types || [];
  const typeById = new Map(types.map((t) => [t.id, t]));
  const items = res.items.map((it, idx) => ({ ...it, key: `r-${idx}` }));
  const renYears = res.cbs_renewables?.years || {};
  const renYear = Object.keys(renYears).sort().pop();
  const renNl = renYear ? renYears[renYear]?.NL01 : null;

  const powerTotal = items
    .filter((it) => typeById.get(it.type)?.unit === "MW" && fin(it.value))
    .reduce((a, it) => a + it.value, 0);

  el.insertAdjacentHTML("beforeend", tiles([
    { label: "Mapped power plants & wind", value: mw(powerTotal), sub: "thermal, nuclear & ≥50 MW wind hexes" },
    ...(renNl ? [
      { label: `Installed solar (${renYear})`, value: mw(renNl.solar_total?.mw), sub: `${count3(renNl.solar_total?.gwh)} GWh/yr (CBS 85004NED)` },
      { label: `Installed onshore wind`, value: mw(renNl.wind_onshore?.mw), sub: `${count3(renNl.wind_onshore?.gwh)} GWh/yr (CBS 85004NED)` },
    ] : []),
    { label: "Subsurface fields", value: int(items.filter((it) => it.type === "gas" || it.type === "oil").length), sub: "NLOG onshore oil & gas lattice" },
  ]));

  // --- map bubbles & filter chips -------------------------------------------------------------------------------
  const mapSec = section(el, {
    title: "Sites on the map",
    note: "Toggle resource types below; click a circle or row to fly the map there. Solar potential zones mark suitable farmland (not built solar MW).",
  });
  let onTypes = new Set(types.map((t) => t.id));
  const counts = new Map();
  for (const it of items) counts.set(it.type, (counts.get(it.type) || 0) + 1);
  chips(mapSec, {
    label: "Resource types",
    items: types.map((t) => ({
      key: t.id, label: t.name, color: t.color, on: true,
      count: counts.get(t.id) || 0,
      icon: icon(t.icon, t.emoji, { size: 13 }),
    })),
    onChange: (set) => { onTypes = set; syncBubbles(); drawTable(); },
  });
  const legHost = document.createElement("div");
  mapSec.appendChild(legHost);

  const flyTo = (it) => {
    if (!it) return;
    focusPoint(app, it.x, it.y, Math.min(app.cam.maxScale, Math.max(app.cam.scale, (app.cam.fitScale || 1) * 3)));
  };

  let table = null;
  const siteBubbles = ctx.bubbles("sites", {
    rMax: 18, alpha: 0.6,
    tip: (b) => {
      const it = b.it;
      const t = typeById.get(it.type);
      const val = fin(it.value) ? (t?.unit === "MW" ? mw(it.value) : `${int(it.value)} ${esc(t?.unit || "")}`) : "";
      return `<b>${esc(it.name)}</b>${it.state ? ` (${esc(it.state)})` : ""}<br>${esc(t?.name || it.type)}${val ? ` · <b>${val}</b>` : ""}<br><span class="sub">${esc(it.detail || "")}</span>`;
    },
    onHover: (b) => {
      table?.setHot(b ? b.key : null, false);
      link.hover(b ? { cells: new Set([b.it.cell]), label: b.it.name } : null);
    },
    onClick: (b) => flyTo(b.it),
  });

  function syncBubbles() {
    const vis = items.filter((it) => onTypes.has(it.type));
    const vMax = Math.max(1, ...vis.map((it) => it.value || 100));
    siteBubbles.set(vis.map((it) => ({
      key: it.key, x: it.x, y: it.y,
      value: fin(it.value) ? it.value : 200,
      color: typeById.get(it.type)?.color || "#999",
      it,
    })), { vMax });
    legHost.innerHTML = sizeLegend([100, 1000], (x) => 18 * Math.sqrt(x / vMax), (x) => `${int(x)}`, "Circle size scales with MW / field area");
  }
  syncBubbles();

  // --- CBS 85004NED installed renewables by province ------------------------------------------------------------
  let renBars = null;
  if (renYear && renYears[renYear]) {
    const rBody = section(el, {
      title: `Installed wind & solar by province (${renYear})`,
      kicker: "CBS 85004NED",
      note: "Official provincial installed capacity (MW) or annual generation (GWh): separates large-scale solar, small/rooftop solar, and onshore wind.",
    });
    let rUnit = "mw";
    segmented(rBody, {
      label: "Metric", value: rUnit,
      options: [{ value: "mw", label: "Capacity (MW)" }, { value: "gwh", label: "Generation (GWh)" }],
      onChange: (v) => { rUnit = v; drawRen(); },
    });
    const renHost = document.createElement("div");
    rBody.appendChild(renHost);
    const RK = [
      { key: "solar_large", label: "Large solar (≥15 kW)", color: "#ffc93c" },
      { key: "solar_small", label: "Small / rooftop solar", color: "#f08a24" },
      { key: "wind_onshore", label: "Onshore wind", color: "#5cb8a8" },
    ];
    const provRows = states.rows.map((sr) => {
      const fips = (app.data.states || []).find((s) => s.abbr === sr.key)?.fips;
      const d = fips ? renYears[renYear][fips] : null;
      return { sr, fips, d };
    }).filter((x) => x.d);

    function drawRen() {
      renHost.innerHTML = "";
      const rows = provRows.map(({ sr, d }) => {
        const sl = d.solar_large?.[rUnit] || 0;
        const ss = d.solar_small?.[rUnit] || 0;
        const wi = d.wind_onshore?.[rUnit] || 0;
        const tot = sl + ss + wi;
        return {
          key: sr.key, label: sr.name, sub: sr.key, row: sr,
          parts: { solar_large: sl, solar_small: ss, wind_onshore: wi },
          total: tot, text: rUnit === "mw" ? mw(tot) : `${int(tot)} GWh`,
        };
      }).sort((a, b) => b.total - a.total);
      renBars = stackedBars(renHost, {
        rows, keys: RK, fmt: (x) => (rUnit === "mw" ? mw(x) : `${int(x)} GWh`),
        ariaLabel: "Provincial installed solar and onshore wind",
        onHover: (x) => link.hover(x?.row ? rowsHighlight(states, [x.row.row]) : null),
        onClick: (x) => states.focus(x.row.row),
      });
      renHost.insertAdjacentHTML("beforeend", swatchLegend(RK));
    }
    drawRen();
  }

  // --- mapped sites table ---------------------------------------------------------------------------------------
  const tSec = section(el, { title: "Mapped sites", note: "Click a site to fly the map directly to it." });
  const tHost = document.createElement("div");
  tSec.appendChild(tHost);
  function drawTable() {
    table?.destroy();
    tHost.innerHTML = "";
    const vis = items.filter((it) => onTypes.has(it.type));
    table = createTable(tHost, {
      caption: "Energy and subsurface sites", rank: true, maxHeight: 300,
      rows: vis, search: "Search sites",
      searchText: (it) => `${it.name} ${it.state || ""} ${typeById.get(it.type)?.name || ""}`,
      columns: [
        { key: "name", label: "Site", align: "l", value: (it) => it.name, html: (it) => `${esc(it.name)}${it.state ? ` <span class="sub">${esc(it.state)}</span>` : ""}`, tip: (it) => it.detail },
        { key: "type", label: "Type", align: "l", value: (it) => typeById.get(it.type)?.name || it.type, text: (it) => typeById.get(it.type)?.name || it.type, hideBelow: 360 },
        { key: "val", label: "Size", value: (it) => it.value, text: (it) => (fin(it.value) ? (typeById.get(it.type)?.unit === "MW" ? mw(it.value) : `${int(it.value)} ${typeById.get(it.type)?.unit || ""}`) : "–") },
      ],
      sort: { key: "val", dir: "desc" },
      onHover: (it) => {
        siteBubbles.setHot(it ? it.key : null);
        link.hover(it ? { cells: new Set([it.cell]), label: it.name } : null);
      },
      onClick: (it) => flyTo(it),
    });
  }
  drawTable();
  ctx.cleanup(() => table?.destroy());

  el.insertAdjacentHTML("beforeend", sourcesHtml(data, ["rvo_energy", "nlog_subsurface"], [
    res.major_plants_note || "Major thermal, nuclear and offshore wind plants reflect published project capacities.",
    "RIVM Greenspread solar zones reflect technical suitability on agricultural parcels rather than installed parks; installed capacity comes from CBS 85004NED.",
  ]));

  return {
    onMapHover(h) {
      const sr = h.cell >= 0 ? states.rowAtCell(h.cell) : null;
      renBars?.setHot(sr?.key ?? null);
    },
    onEscape() { return false; },
  };
}
