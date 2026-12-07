// Hover tooltips for the map-art layers (HTML strings; every data value is escaped). Each says where the number comes
// from and the caveat that matters for it (FAF values are model estimates; bases have no published headcount; the
// trade arc is a drawing aid; curated landmarks are an editorial pick).
import { esc, compact, int, pct } from "../../format.js";
import { FORT_KINDS, fortKind, WONDER_KINDS } from "../../render/art/sites.js";
import { MODE_STYLE } from "../../render/art/improvements.js";

const muted = (s) => `<span class="muted">${s}</span>`;
const num = (n, d = 1) => (n == null || !Number.isFinite(n) ? "–" : compact(n));
const sign = (x) => (x > 0 ? "+" : x < 0 ? "−" : "±");

function eur(n) {
  if (n == null || !Number.isFinite(n)) return "–";
  const a = Math.abs(n);
  if (a >= 1e12) return `€${(n / 1e12).toFixed(2)} trillion`;
  if (a >= 1e9) return `€${(n / 1e9).toFixed(a >= 1e10 ? 1 : 2)} billion`;
  if (a >= 1e6) return `€${(n / 1e6).toFixed(1)} million`;
  return `€${int(n)}`;
}

const HUB_NAME = { L: "Large airport", M: "Medium airport", S: "Small airport", N: "Regional airport" }; // size classes of infrastructure.json `hubs`
const PORT_TYPE = { coastal: "Seaport", inland: "Inland port" };

export const tips = {
  port(p, m) {
    const yr = p.year ?? "";
    const lines = [
      `<b>${esc(p.name)}</b> ${muted([PORT_TYPE[p.type] || "Port", p.state].filter(Boolean).map((v) => esc(v)).join(", "))}`,
      `#${esc(p.rank)} by cargo handled · <b>${num(p.tons)}</b> tonnes (${esc(yr)})`,
    ];
    if (p.foreign != null || p.domestic != null) lines.push(`Foreign ${num(p.foreign)} · domestic ${num(p.domestic)}`);
    if (p.imports != null || p.exports != null) lines.push(`Imports ${num(p.imports)} · exports ${num(p.exports)}`);
    lines.push(muted("CBS seaport statistics (table 85598NED); placed at the port area's approximate centre."));
    return lines.join("<br>");
  },
  airport(a) {
    const lines = [`<b>${esc(a.id)} · ${esc(a.name)}</b> ${muted(esc([a.city, a.state].filter(Boolean).join(", ")))}`];
    lines.push(a.hub ? esc(HUB_NAME[a.hub] || a.hub) : "Airport without a size class");
    if (a.enplanements != null) {
      let ch = "";
      if (a.enplanements_prev > 0) {
        const r = a.enplanements / a.enplanements_prev - 1;
        ch = ` (${sign(r)}${Math.abs(r * 100).toFixed(1)}% on ${a.year - 1})`;
      }
      lines.push(`<b>${num(a.enplanements)}</b> passengers in ${esc(a.year)}${ch}`);
    }
    if (a.cargo_tonnes != null) lines.push(`Air freight ${num(a.cargo_tonnes)} tonnes`);
    lines.push(muted("CBS airport statistics (table 37478hvv). The size class is this project's, not CBS's."));
    return lines.join("<br>");
  },
  fort(f, m) {
    const comp = m.data.military?.components?.find((c) => c.id === f.component);
    const name = comp?.name || FORT_KINDS[fortKind(f.component)]?.name || "Defense site";
    const tier = { major: "Major installation", base: "Base", site: "Site" }[f.tier] || "";
    const status = { act: "", semi: " · semi-active", care: " · caretaker status" }[f.status] ?? "";
    const lines = [
      `<b>${esc(f.name)}</b> ${muted(esc(f.state || ""))}`,
      `${esc(name)}${f.joint ? " · joint base" : ""} · ${esc(tier)}${esc(status)}`,
    ];
    if (f.area_km2 != null) lines.push(`Boundary ${int(f.area_km2)} km²`);
    lines.push(muted("DoD MIRTA. Sized by boundary area: no per-base headcount is published."));
    return lines.join("<br>");
  },
  range(r, m) {
    const comp = m.data.military?.components?.find((c) => c.id === r.component);
    return [
      `<b>${esc(r.name)}</b> ${muted(esc(r.state || ""))}`,
      `Restricted ground · ${esc(comp?.name || "")} · ${int(r.area_km2)} km²`,
      muted("One of the 30 largest DoD boundaries (MIRTA), drawn on the hexes it covers."),
    ].join("<br>");
  },
  wonder(x, m) {
    const k = WONDER_KINDS[x.kind]?.name || "Wonder";
    const rule = m.data.wonders?.rules?.find((r) => r.id === x.rule);
    const mt = x.metrics || {};
    const lines = [`<b>${esc(x.name)}</b> ${muted(esc([x.state].filter(Boolean).join("")))}`];
    if (x.kind === "university") {
      lines.push(`${esc(k)} · #${esc(x.rank)} by enrollment`);
      if (mt.enrollment != null) lines.push(`<b>${int(mt.enrollment)}</b> students (DUO ${esc(mt.enrollment_year)})`);
      else lines.push("Distance university (Open Universiteit)");
    } else if (x.kind === "landmark") {
      lines.push(mt.subtitle ? esc(mt.subtitle) : `${esc(k)} · ${esc(mt.unit_type || "Dutch Landmark")}`);
      if (mt.fact) lines.push(esc(mt.fact));
    } else {
      const what = mt.unit_type || "Protected area";
      lines.push(`${esc(k)} · #${esc(x.rank)} by area (${esc(what)})`);
      if (mt.hectares != null) lines.push(`<b>${int(mt.hectares)}</b> ha (${mt.area_km2} km²)`);
      else if (mt.area_km2 != null) lines.push(`<b>${mt.area_km2}</b> km²`);
      if (mt.designated) lines.push(`Designated ${esc(mt.designated)}`);
    }
    if (rule?.text) lines.push(muted(esc(rule.text)));
    return lines.join("<br>");
  },
  route(rt, m) {
    const r = rt.route;
    const t = m.data.trade || {};
    const a = rt.a?.short || rt.a?.name || r.a, b = rt.b?.short || rt.b?.name || r.b;
    const modes = Object.entries(r.modes || {}).filter(([, v]) => v >= 0.05).sort((p, q) => q[1] - p[1])
      .map(([k, v]) => `${esc(MODE_STYLE[k]?.label || k)} ${Math.round(v * 100)}%`).join(" · ");
    const com = t.commodities?.[r.top_commodity];
    const lines = [
      `<b>${esc(a)} ⇄ ${esc(b)}</b> ${muted(`freight route #${esc(r.rank)}`)}`,
      `<b>${eur(r.value_musd * 1e6)}</b> of freight a year, ${num(r.tons_k * 1e3)} tonnes (${esc(t.year ?? "")})`,
    ];
    if (modes) lines.push(modes);
    if (com) lines.push(`Top commodity: ${esc(com)}`);
    lines.push(muted("Both directions summed."));
    return lines.join("<br>");
  },
};
