// Municipality ("Gemeente") info panel shown when selecting a non-city Dutch dorp / woonplaats.
import { css } from "../color.js";
import { dollars, esc, int, pct } from "../format.js";
import { statRow, showPanel } from "./infoPanel.js";
import { t, isNl } from "./i18n.js";

function colMap(countiesData) {
  const m = new Map();
  (countiesData?.columns || []).forEach((k, i) => m.set(k, i));
  return m;
}

/**
 * Opens the municipality detail card for a selected Dutch dorp whose municipality is not one of the 56 metro cities.
 * village: { name, gm, muni, state, pop, x, y }
 * ctx: { w, nation, counties (counties.json data), cities, onState(idx), onCity(city), onClose, onPedia }
 */
export function openCountyPanel(village, ctx) {
  const { w, nation, counties } = ctx;
  const n = nation?.nation || {};
  const cols = colMap(counties);
  const gmIdx = cols.get("geoid");
  const row = (counties?.rows || []).find((r) => r[gmIdx] === village.gm);
  const val = (key) => {
    const idx = cols.get(key);
    return idx != null && row ? row[idx] : null;
  };

  const stateIdx = village.state >= 0 ? village.state : w.raw.owner[w.grid.cell_at(village.x, village.y)];
  const geo = stateIdx >= 0 ? w.raw.states[stateIdx] : null;
  const provName = geo?.name || "";
  const provAbbr = geo?.abbr || "";
  const muniName = val("name") || village.muni || village.name;
  const muniPop = val("population");
  const growth = val("growth"); // percentage points in counties.json (e.g. 4.03 -> +4.0%)
  const cbsa = val("cbsa");
  const linkedCity = cbsa ? (ctx.cities || []).find((c) => c.id === cbsa) : null;

  const nl = isNl();
  const growthHtml = Number.isFinite(growth)
    ? ` · <span class="growth ${growth >= 0 ? "good" : "bad"}">${growth >= 0 ? "▲" : "▼"} ${Math.abs(growth).toFixed(1)}% <span class="since">2022–2026</span></span>`
    : "";

  const headExtra = `
    <div class="cp-pop"><b>${muniPop != null ? int(muniPop) : "–"}</b> ${t("people")} ${nl ? "in gemeente" : "in municipality"}${growthHtml}</div>
    ${village.pop ? `<div class="cp-village-note">${t("villageOf")} ${esc(muniName)} · <b>${int(village.pop)}</b> ${t("inhabitants")}</div>` : ""}
  `;

  const unemp = val("unemployment");
  const income = val("median_income");
  const homeVal = val("home_value");
  const owner = val("homeownership");
  const rental = val("rental");
  const density = val("density");
  const degrees = val("degrees");
  const techOcc = val("tech_occ");
  const amenitiesIdx = val("amenities");
  const landKm2 = val("land_km2");

  const householdHtml = `
    ${statRow("unemployment", "😐", t("unemployment"), unemp, n.unemployment, (x) => pct(x), false)}
    ${statRow("l-income", "💵", t("medianIncome"), income, n.median_income, dollars, true)}
    ${statRow("l-home", "🏠", t("homeValue"), homeVal, n.home_value, dollars, null)}
    ${statRow("l-homeownership", "🔑", t("ownerOccupied"), owner, null, (x) => pct(x, 0), null)}
    ${statRow("l-homeownership", "🏢", t("rentalShare"), rental, null, (x) => pct(x, 0), null)}
  `;

  const fmtPlain = (unit, dec = 0) => (v) => (v == null || !Number.isFinite(v) ? "–" : `${int(Math.round(v * (10 ** dec)) / (10 ** dec))}${unit}`);
  const peopleHtml = `
    ${statRow("pop", "👥", t("density"), density, null, fmtPlain(" /km²"), null)}
    ${statRow("y-science", "🎓", t("degrees"), degrees, null, (x) => pct(x), true)}
    ${statRow("tech", "⚙️", t("techOcc"), techOcc, null, (x) => pct(x), true)}
    ${statRow("amenities", "🚆", t("amenities"), amenitiesIdx, null, (x) => (x == null ? "–" : `${(x * 100).toFixed(0)}/100`), true)}
    ${statRow("terrain", "🗺️", t("landArea"), landKm2, null, (x) => (x == null ? "–" : `${x.toFixed(1)} km²`), null)}
  `;

  const provSwatch = css(w.stateColor[stateIdx] || [180, 180, 180]);
  const linksHtml = `<div class="city-list">
    ${stateIdx >= 0 ? `<button class="city-row" data-jump-state="${stateIdx}">
      <span class="cr-name"><i class="sw" style="background:${provSwatch};display:inline-block;width:9px;height:9px;border-radius:2px;margin-right:6px"></i>${esc(provName)} (${esc(provAbbr)})</span>
      <span class="cr-pop">${t("province")}</span><span class="cr-go" aria-hidden="true">›</span></button>` : ""}
    ${linkedCity ? `<button class="city-row" data-jump-city="${esc(linkedCity.id)}">
      <span class="cr-name">${esc(linkedCity.name)}</span>
      <span class="cr-pop">${t("city")}</span><span class="cr-go" aria-hidden="true">›</span></button>` : ""}
  </div>`;

  showPanel({
    kind: "county",
    kindLabel: t("municipality"),
    stripe: provSwatch,
    title: village.name !== muniName ? `${village.name}` : muniName,
    sub: `${nl ? "Gemeente" : "Municipality of"} ${esc(muniName)} (${esc(village.gm)})${provAbbr ? ` · ${esc(provAbbr)}` : ""}`,
    headExtra,
    sections: [
      { title: t("householdTitle"), html: householdHtml },
      { title: t("peopleEduTitle"), html: peopleHtml },
      { title: t("provMetroTitle"), html: linksHtml },
    ],
    foot: `${nl ? "Bron" : "Source"}: ${esc(counties?.vintage || nation?.vintage || "CBS StatLine")} &amp; Kadaster BAG.`,
    onClose: ctx.onClose,
    onPedia: ctx.onPedia,
    wire(panel) {
      panel.querySelector("[data-jump-state]")?.addEventListener("click", () => {
        if (stateIdx >= 0) ctx.onState?.(stateIdx);
      });
      panel.querySelector("[data-jump-city]")?.addEventListener("click", () => {
        if (linkedCity) ctx.onCity?.(linkedCity);
      });
    },
  });
}
