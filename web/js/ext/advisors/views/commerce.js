// Commerce advisor ("Master of Trade"): freight routes between zones (trade.json, optional), the seaports and airports
// (CBS statistics, infrastructure.json: ports in metric tonnes, airports in passengers and air freight in metric tonnes)
// and the road and rail network (infrastructure.json). While the CBS transport tables are not fetched, `ports` and
// `airports` are empty arrays: the sections then say "data not fetched yet" instead of drawing blanks.
import { esc, fin, el as mk, withAlpha } from "../core/util.js";
import { int, pct, money, count3, signedPct } from "../core/fmt.js";
import { barList, shareBar, stackedBars, swatchLegend, sizeLegend } from "../core/charts.js";
import { createTable } from "../core/table.js";
import { section, tiles, segmented, sourcesHtml } from "../core/view.js";
import { frameBox, focusPoint } from "../core/frame.js";

// Route colours by freight mode (original palette: ochre road, iron rail, blue water, lilac air, sea-green mixed,
// dark copper pipeline drawn dashed).
const MODE_COLOR = { truck: "#d9a457", rail: "#a3acb8", water: "#4f9ad6", air: "#c9a0e0", multiple: "#8fcbb8", pipeline: "#b0703e", other: "#9a9aa8" };
const PORT_COLOR = "#4f9ad6", AIR_COLOR = "#e6cf86";
const MUSD = 1e6; // trade.json values are million dollars

export async function mount(ctx) {
  const { app, el, link, data } = ctx;
  const [trade, infra] = await Promise.all([app.loadData("trade"), app.loadData("infrastructure")]);
  if (!trade && !infra) {
    el.innerHTML = `<p class="adv-empty pad">infrastructure.json is not built, so the Master of Trade has nothing to report. (trade.json is optional.)</p>`;
    return {};
  }
  const grid = app.w.grid;
  const metros = data.levels.metros;
  const api = { hotRoute: null };
  let zoneOfCity = null;

  // --- headline -------------------------------------------------------------------------------------------------
  const nkt = trade?.national_kt || {};
  const topPort = infra?.ports?.[0], topAir = infra?.airports?.[0];
  const notFetched = "data not fetched yet";
  el.insertAdjacentHTML("beforeend", tiles([
    ...(fin(nkt.domestic_kt) ? [{ label: "Domestic road freight", value: `${count3(nkt.domestic_kt * 1000)} t`, sub: `CBS 83082NED ${trade.year ?? ""} · NL` }] : []),
    ...(fin(nkt.export_kt) ? [{ label: "Road exports + imports", value: `${count3((nkt.export_kt + (nkt.import_kt || 0)) * 1000)} t`, sub: `export ${count3(nkt.export_kt * 1000)} t · import ${count3((nkt.import_kt || 0) * 1000)} t` }] : []),
    { label: "Busiest port", value: topPort && fin(topPort.tons) ? `${count3(topPort.tons)} t` : "–", sub: topPort ? topPort.name : notFetched },
    { label: "Busiest airport", value: topAir && fin(topAir.enplanements) ? count3(topAir.enplanements) : "–", sub: topAir ? `${topAir.id} passengers ${topAir.year ?? ""}` : notFetched },
  ]));

  // --- provincial road freight (CBS 83082NED) -------------------------------------------------------------------
  let zTable = null;
  if (trade && (trade.provincial || []).length) {
    const provs = trade.provincial;
    const stateRow = new Map((data.levels.states?.rows || []).map((r) => [r.key, r]));
    const fBody = section(el, {
      title: "Provincial road freight",
      kicker: esc(trade.vintage || ""),
      note: `${esc(trade.rule || "")}`,
    });
    const FK = [
      { key: "within_kt", label: "Within province", color: "#8fcbb8" },
      { key: "outbound_kt", label: "Domestic out", color: "#4f9ad6" },
      { key: "inbound_kt", label: "Domestic in", color: "#7cc29a" },
      { key: "export_kt", label: "Export", color: "#d9a457" },
      { key: "import_kt", label: "Import", color: "#b0703e" },
    ];
    const provHover = (p) => {
      const sr = p ? stateRow.get(p.abbr) : null;
      link.hover(sr ? { states: new Set([sr.ref]), label: p.name } : null);
    };
    const fBars = stackedBars(fBody, {
      rows: provs.map((p) => ({
        key: p.abbr, label: p.name, sub: p.abbr,
        parts: { within_kt: p.within_kt, outbound_kt: p.outbound_kt, inbound_kt: p.inbound_kt, export_kt: p.export_kt, import_kt: p.import_kt },
        total: p.total_kt, text: `${count3((p.total_kt || 0) * 1000)} t`,
      })),
      keys: FK, fmt: (x) => `${count3(x * 1000)} t`, ariaLabel: "Road freight by province (tonnes)",
      onHover: (x) => { provHover(x ? provs.find((p) => p.abbr === x.row.key) : null); zTable?.setHot(x?.row?.key ?? null, false); },
      onClick: (x) => { const sr = stateRow.get(x.row.key); if (sr) data.levels.states.focus(sr); },
    });
    fBody.insertAdjacentHTML("beforeend", swatchLegend(FK));

    const zBody = section(el, { title: "Freight balance by province", open: false });
    zTable = createTable(zBody, {
      caption: "Provincial road freight (tonnes)", rank: true, maxHeight: 280,
      rows: provs.map((p) => ({ ...p, key: p.abbr })),
      columns: [
        { key: "name", label: "Province", align: "l", value: (p) => p.name, html: (p) => `${esc(p.name)} <span class="sub">${esc(p.abbr)}</span>` },
        { key: "loaded", label: "Loaded", value: (p) => p.loaded_kt, text: (p) => `${count3((p.loaded_kt || 0) * 1000)} t` },
        { key: "unloaded", label: "Unloaded", value: (p) => p.unloaded_kt, text: (p) => `${count3((p.unloaded_kt || 0) * 1000)} t` },
        { key: "export", label: "Export", value: (p) => p.export_kt, text: (p) => `${count3((p.export_kt || 0) * 1000)} t` },
        { key: "import", label: "Import", value: (p) => p.import_kt, text: (p) => `${count3((p.import_kt || 0) * 1000)} t`, hideBelow: 380 },
      ],
      sort: { key: "loaded", dir: "desc" },
      onHover: (p) => { provHover(p); fBars?.setHot(p?.abbr ?? null); },
      onClick: (p) => { const sr = stateRow.get(p.abbr); if (sr) data.levels.states.focus(sr); },
    });
    ctx.cleanup(() => zTable?.destroy());
  }

  // --- ports and airports -----------------------------------------------------------------------------------------
  let portBars = null, airBars = null, portBubbles = null, airBubbles = null;
  if (infra) {
    const v = infra.vintage || {};
    const ports = (infra.ports || []).map((p) => ({ ...p, key: `p${p.id}` }));
    const airports = (infra.airports || []).map((a) => ({ ...a, key: `a${a.id}` }));
    const tUnit = infra.units?.tons || "metric tonnes";
    const pBody = section(el, { title: "Ports", kicker: esc(v.ports || ""), note: ports.length ? `${esc(infra.rules?.ports || "")} Bars split each port's cargo (${esc(tUnit)}) into the parts the statistics give.` : "" });
    // Only the parts that some port has a figure for (CBS gives imports and exports, but no domestic/foreign split).
    const PK = [{ key: "domestic", label: "Domestic", color: "#8fcbb8" }, { key: "imports", label: "Imports", color: "#4f9ad6" }, { key: "exports", label: "Exports", color: "#d9a457" }]
      .filter((k) => ports.some((p) => fin(p[k.key])));
    const portHover = (p) => {
      link.hover(p ? { cells: new Set(p.cell != null ? [p.cell] : []), label: p.name } : null);
      portBubbles?.setHot(p ? p.key : null);
    };
    if (ports.length) {
      portBars = stackedBars(pBody, {
        rows: ports.slice(0, 15).map((p) => ({ key: p.key, label: p.name, sub: p.state, parts: { domestic: p.domestic, imports: p.imports, exports: p.exports }, total: p.tons, text: fin(p.tons) ? `${count3(p.tons)} t` : "–" })),
        keys: PK, fmt: (x) => `${count3(x)} t`, ariaLabel: "Busiest ports by cargo handled",
        onHover: (x) => portHover(x ? ports.find((p) => p.key === x.row.key) : null),
        onClick: (x) => flyTo(ports.find((p) => p.key === x.row.key)),
      });
      pBody.insertAdjacentHTML("beforeend", swatchLegend(PK) + `<p class="adv-note">Top ${Math.min(15, ports.length)} of ${int(ports.length)} seaports in the CBS statistics (${esc(tUnit)}).</p>`);
    } else {
      pBody.insertAdjacentHTML("beforeend", `<p class="adv-empty">Seaport data is not fetched yet: the CBS seaport statistics (source cbs_transport) have not been loaded into this build, so there are no ports to show.</p>`);
    }

    const aBody = section(el, { title: "Airports", kicker: esc(v.airports || ""), note: airports.length ? esc(infra.rules?.airports || "") : "" });
    let aMode = "pax";
    const aHost = mk("div");
    if (airports.length) segmented(aBody, { label: "Rank by", value: aMode, options: [{ value: "pax", label: "Passengers" }, { value: "cargo", label: "Air freight" }], onChange: (x) => { aMode = x; drawAir(); } });
    aBody.appendChild(aHost);
    const airHover = (a) => {
      link.hover(a ? { cells: new Set(a.cell != null ? [a.cell] : []), label: `${a.id} · ${a.name}` } : null);
      airBubbles?.setHot(a ? a.key : null);
    };
    function drawAir() {
      aHost.innerHTML = "";
      if (!airports.length) {
        aHost.innerHTML = `<p class="adv-empty">Airport data is not fetched yet: the CBS aviation statistics (source cbs_transport) have not been loaded into this build, so there are no airports to show.</p>`;
        return;
      }
      const k = aMode === "pax" ? "enplanements" : "cargo_tonnes"; // enplanements holds CBS total passengers
      const list = airports.filter((a) => fin(a[k])).sort((a, b) => b[k] - a[k]).slice(0, 15);
      airBars = barList(aHost, {
        rank: true, ariaLabel: aMode === "pax" ? "Busiest airports by passengers" : "Airports by air freight",
        rows: list.map((a) => {
          const ch = aMode === "pax" && fin(a.enplanements_prev) && a.enplanements_prev > 0 ? a.enplanements / a.enplanements_prev - 1 : null;
          return {
            key: a.key, label: `${a.id} ${a.city || a.name}`, full: a.name, value: a[k],
            text: aMode === "pax" ? count3(a[k]) : `${count3(a[k])} t`,
            sub: aMode === "pax" ? (fin(ch) ? `${signedPct(ch)} on ${a.year - 1}` : "") : `${a.state ?? ""}`,
            tone: fin(ch) ? (ch >= 0 ? "good" : "bad") : undefined, color: AIR_COLOR,
          };
        }),
        onHover: (r) => airHover(r ? airports.find((a) => a.key === r.key) : null),
        onClick: (r) => flyTo(airports.find((a) => a.key === r.key)),
      });
      aHost.insertAdjacentHTML("beforeend", `<p class="adv-note">${aMode === "pax" ? "Total passengers in the year as CBS publishes them; change on the year before where CBS has it." : `Air freight in ${esc(infra.units?.cargo_tonnes || "metric tonnes")}; airports without a CBS figure are left out of this ranking.`}</p>`);
    }
    drawAir();

    // On the map: circles for ports (tons) and airports (boardings or cargo).
    const mBody = section(el, { title: "On the map" });
    let show = "both";
    if (!ports.length && !airports.length) mBody.insertAdjacentHTML("beforeend", `<p class="adv-empty">No ports or airports to draw: data not fetched yet (CBS transport tables, source cbs_transport).</p>`);
    else segmented(mBody, {
      label: "Show", value: show,
      options: [{ value: "both", label: "Ports & airports" }, { value: "ports", label: "Ports" }, { value: "air", label: "Airports" }, { value: "none", label: "Routes only" }],
      onChange: (x) => { show = x; drawSites(); },
    });
    const sizeBox = mk("div");
    mBody.appendChild(sizeBox);
    // The domestic / imports / exports line of a port tip: only the parts that have a figure (CBS has no domestic split).
    const portSplit = (p) => {
      const parts = [["domestic", p.domestic], ["imports", p.imports], ["exports", p.exports]].filter(([, x]) => fin(x)).map(([k, x]) => `${k} ${count3(x)}`);
      return parts.length ? `<br><span class="sub">${parts.join(" · ")}</span>` : "";
    };
    portBubbles = ctx.bubbles("ports", {
      rMax: 20, alpha: 0.5,
      tip: (b) => `<b>${esc(b.it.name)}</b><br>Port · <b>${count3(b.it.tons)} t</b> (${b.it.year}) · rank ${b.it.rank}${portSplit(b.it)}`,
      onHover: (b) => portBars?.setHot(b ? b.key : null),
      onClick: (b) => { portBars?.setHot(b.key); flyTo(b.it); },
    });
    airBubbles = ctx.bubbles("airports", {
      rMax: 16, alpha: 0.5,
      tip: (b) => `<b>${esc(b.it.id)} · ${esc(b.it.name)}</b><br>${esc(infra.hubs?.[b.it.hub] || "Airport")} · <b>${count3(b.it.enplanements)}</b> passengers${fin(b.it.cargo_tonnes) ? `<br><span class="sub">air freight ${count3(b.it.cargo_tonnes)} t</span>` : ""}`,
      onHover: (b) => airBars?.setHot(b ? b.key : null),
      onClick: (b) => { airBars?.setHot(b.key); flyTo(b.it); },
    });
    function drawSites() {
      const pMax = Math.max(1, ...ports.map((p) => p.tons || 0)), aMax = Math.max(1, ...airports.map((a) => a.enplanements || 0));
      portBubbles.set(show === "both" || show === "ports" ? ports.filter((p) => fin(p.tons)).map((p) => ({ key: p.key, x: p.x, y: p.y, value: p.tons, color: PORT_COLOR, it: p })) : [], { vMax: pMax });
      airBubbles.set(show === "both" || show === "air" ? airports.filter((a) => fin(a.enplanements)).map((a) => ({ key: a.key, x: a.x, y: a.y, value: a.enplanements, color: AIR_COLOR, it: a })) : [], { vMax: aMax });
      sizeBox.innerHTML = (ports.length && (show === "both" || show === "ports") ? sizeLegend([10e6, 100e6], (x) => 20 * Math.sqrt(x / pMax), (x) => `${count3(x)} t`, "Ports (blue): cargo handled") : "")
        + (airports.length && (show === "both" || show === "air") ? sizeLegend([1e6, 20e6], (x) => 16 * Math.sqrt(x / aMax), (x) => count3(x), "Airports (gold): passengers") : "");
    }
    drawSites();

    // Roads and rail: the counts and rules (the map-art layers draw them; switches live in the Map menu).
    const nBody = section(el, { title: "Roads and rails", open: false });
    const nRoad = [0, 0], nRail = [0, 0];
    for (const r of infra.roads || []) nRoad[r[2]] = (nRoad[r[2]] || 0) + 1;
    for (const r of infra.rail || []) nRail[r[2]] = (nRail[r[2]] || 0) + 1;
    const toggles = (() => { try { return app.ui.mapToggles?.() || []; } catch { return []; } })();
    nBody.innerHTML = `<p class="adv-note">${(infra.road_classes || []).map((c, i) => `<b>${esc(c.name)}</b>: ${int(nRoad[i] || 0)} hex links`).join(" · ")}<br>${(infra.rail_tiers || []).map((c, i) => `<b>${esc(c.name)}</b>: ${int(nRail[i] || 0)} hex links`).join(" · ")}</p>
      <p class="adv-note">${esc(infra.rules?.roads || "")}</p><p class="adv-note">${esc(infra.rules?.rail || "")}</p>
      ${toggles.length ? `<p class="adv-note">Switch the road, rail and site art on or off from the <b>Map</b> menu beside Resources.</p>` : ""}`;
  }
  function flyTo(p) {
    if (!p) return;
    focusPoint(app, p.x, p.y, Math.min(app.cam.maxScale, Math.max(app.cam.scale, (app.cam.fitScale || 1) * 3)));
  }

  const caveats = [];
  if (trade) {
    caveats.push(
      `Road freight volumes are CBS 83082NED totals (${esc(trade.vintage || "trade.json")}) in metric tonnes loaded/unloaded per province. CBS does not publish a province-to-province flow matrix, so no interprovincial route lines are drawn.`,
    );
  }
  if (infra) {
    const v = infra.vintage || {};
    if (infra.ports?.length || infra.airports?.length) {
      caveats.push(`Port cargo is in ${esc(infra.units?.tons || "metric tonnes")} and airport figures are CBS totals (${esc([v.ports, v.airports].filter(Boolean).join("; ") || "CBS")}). Port positions are approximate area centres.`);
    } else {
      caveats.push("Ports and airports are not shown: the CBS transport tables (source cbs_transport) have not been fetched yet.");
    }
    caveats.push("Roads and rails are map art from Kadaster BRT TOP250NL, not traffic counts.");
  }
  el.insertAdjacentHTML("beforeend", sourcesHtml(data, [...(trade?.sources || []), ...(infra?.sources || [])], caveats));

  return {
    onMapHover(h) {
      if (h.item?.kind === "port") portBars?.setHot(`p${h.item.data?.id}`);
      if (h.item?.kind === "airport") airBars?.setHot(`a${h.item.data?.id}`);
      const sr = h.cell >= 0 ? data.levels.states?.rowAtCell(h.cell) : null;
      zTable?.setHot(sr?.key ?? null, false);
    },
    onMapClick(ev) {
      if (ev.item?.kind === "port" || ev.item?.kind === "airport") { flyTo(ev.item.data); return true; }
      return false;
    },
    onEscape() { return false; },
  };
}
