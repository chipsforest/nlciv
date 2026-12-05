"""Tile resources: Dutch power plants, onshore/offshore wind, potential solar areas, and oil & gas fields.

Reads:
- `rvo_energy`: RIVM wind turbines (4,259 turbines), RIVM/Greenspread agricultural ground-mounted solar potential parcels,
  and major thermal, nuclear and North Sea offshore wind power plants (offshore wind snaps to nearest Dutch coastal hex).
- `nlog_subsurface`: NLOG onshore hydrocarbon fields (producing gas/oil fields plus the Groningen gas field and
  Schoonebeek oil field), thinned to a regular 1-in-4 hex lattice so large fields show without crowding the map.

Each item is tagged with its province (`state`) and (`cbsa`) city id when its hex centre falls inside a city municipality,
and `summary` totals the mapped sites per type, nationally and per province. `cbs_renewables` (CBS 85004NED installed solar
and onshore wind by province) is carried in `cbs_renewables` for the Energy advisor alongside `summary`.
"""

from __future__ import annotations

import json
import math
from collections import defaultdict

from ..core.geo import MapProjection, Shape
from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, load_interim_payload, write_web

REQUIRES = ["_world", "rvo_energy", "nlog_subsurface", "pdok_boundaries", "cities.json"]
PRODUCES = ["resources.json"]

WIND_HEX_MIN = 50       # MW summed per hex for onshore wind turbine clusters
SOLAR_HEX_MIN = 1350    # MW technical potential per hex (RIVM/Greenspread ground-mounted agricultural parcels)
LATTICE = 2             # NLOG hydrocarbon fields: 1-in-4 hex lattice (q, r multiples of LATTICE)

NOT_ADDITIVE = {"oil", "gas"}  # each item carries its whole field area: a sum would count a field many times
SUMMARY_NOTE = (
    "Totals of mapped sites above each type's threshold only (not total installed provincial capacity; see CBS 85004NED "
    "for provincial wind & solar totals). Hydrocarbon values are field polygon areas and are not additive."
)


def _t(id: str, name: str, category: str, emoji: str, color: str, unit: str, description: str, source: str) -> dict:
    return {"id": id, "name": name, "category": category, "emoji": emoji, "icon": f"r-{id}", "color": color,
            "unit": unit, "description": description, "source": source}


TYPES = [
    _t("nuclear", "Nuclear plant", "energy", "☢️", "#e8d44d", "MW",
       "Active nuclear power station in the Netherlands (Borssele, 485 MW). Value is net electrical capacity.",
       "rvo_energy"),
    _t("coal_plant", "Coal power plant", "energy", "🏭", "#5a5a5a", "MW",
       "Coal-fired power stations (Eemshaven, Maasvlakte 3, Rotterdam; note: subject to Dutch coal phase-out schedules).",
       "rvo_energy"),
    _t("gas_plant", "Gas power plant", "energy", "⚡", "#f08a24", "MW",
       "Major utility-scale gas-fired power stations (≥ 140 MW). Value is station capacity in MW.",
       "rvo_energy"),
    _t("wind", "Wind farms", "energy", "🌬️", "#9fd8cb", "MW",
       f"Onshore wind turbine clusters totalling ≥ {WIND_HEX_MIN} MW per hex (RIVM/RVO turbine registry), plus North Sea "
       "offshore wind parks placed on their nearest Dutch coastal hex.",
       "rvo_energy"),
    _t("solar", "Solar potential", "energy", "☀️", "#ffc93c", "MW potential",
       f"Agricultural ground-mounted solar potential parcels totalling ≥ {SOLAR_HEX_MIN:,} MW per hex (RIVM/Greenspread). "
       "Measures technical land potential rather than built parks; see CBS 85004NED for installed solar MW.",
       "rvo_energy"),
    _t("gas", "Natural gas field", "energy", "🔥", "#8fb3c9", "km² field area",
       "Producing onshore NLOG natural gas fields plus the closed Groningen gas field (largest European gas reservoir), "
       "thinned on a 1-in-4 hex lattice. Polygon outline area in km² (non-additive).",
       "nlog_subsurface"),
    _t("oil", "Oil field", "energy", "🛢️", "#3a2f2a", "km² field area",
       "Producing onshore NLOG oil fields plus the Schoonebeek oil field, thinned on a 1-in-4 hex lattice. Polygon "
       "outline area in km² (non-additive).",
       "nlog_subsurface"),
]
RANK = {t["id"]: i for i, t in enumerate(TYPES)}


def _dist2(a: tuple[float, float], b: tuple[float, float]) -> float:
    return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2


def _poly_area_km2(proj: MapProjection, rings: list) -> float:
    """Projected area in km² (outer ring minus holes via Shoelace formula)."""
    def ring_area(r):
        pts = [proj(lon, lat) for lon, lat in r]
        if len(pts) < 3:
            return 0.0
        s = sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts)))
        return abs(s) * 0.5
    if not rings:
        return 0.0
    return max(0.0, ring_area(rings[0]) - sum(ring_area(h) for h in rings[1:]))


class Placer:
    """lon/lat → (x, y, Dutch land hex cell)."""

    def __init__(self, world: dict):
        self.proj = MapProjection(**world["projection"])
        self.grid = HexGrid(**world["grid"])
        self.owner = world["owner"]
        self.land_cells = [i for i, o in enumerate(self.owner) if o >= 0]
        self.land_xy = [(i, self.grid.center(*self.grid.col_row(i))) for i in self.land_cells]

    def land_cell(self, x: float, y: float, max_rings: int = 2) -> int:
        cell = self.grid.cell_at(x, y)
        if cell >= 0 and self.owner[cell] >= 0:
            return cell
        if cell >= 0:
            seen, frontier = {cell}, [cell]
            for _ in range(max_rings):
                ring = []
                for c in frontier:
                    for n in self.grid.neighbours(c):
                        if n not in seen:
                            seen.add(n)
                            ring.append(n)
                land = [n for n in ring if self.owner[n] >= 0]
                if land:
                    return min(land, key=lambda n: _dist2(self.grid.center(*self.grid.col_row(n)), (x, y)))
                frontier = ring
        # Far offshore (e.g. Gemini / Borssele III & IV North Sea parks): nearest Dutch coastal hex
        if not self.land_xy:
            return -1
        return min(self.land_xy, key=lambda pair: _dist2(pair[1], (x, y)))[0]

    def __call__(self, lon: float, lat: float, snap_any: bool = False) -> tuple[float, float, int]:
        x, y = self.proj(lon, lat)
        cell = self.grid.cell_at(x, y)
        if cell >= 0 and self.owner[cell] >= 0:
            return x, y, cell
        if snap_any:
            return x, y, self.land_cell(x, y, max_rings=16)
        if cell >= 0:
            return x, y, self.land_cell(x, y, max_rings=2)
        return x, y, -1


def _item(type_id: str, name: str, x: float, y: float, cell: int, value, detail: str, state: str | None = None) -> dict:
    return {"type": type_id, "name": name, "x": x, "y": y, "cell": cell, "value": value, "detail": detail,
            "_state": state}


def power_and_renewables(place: Placer, rvo: dict) -> list[dict]:
    items = []
    # 1. Major utility-scale thermal, nuclear & offshore wind plants
    for p in rvo.get("major_plants") or []:
        fuel = p.get("fuel")
        tid = {"coal": "coal_plant", "gas": "gas_plant"}.get(fuel, fuel)
        if tid not in RANK:
            continue
        is_off = bool(p.get("offshore"))
        x, y, cell = place(p["lon"], p["lat"], snap_any=is_off)
        if cell < 0:
            continue
        detail = f"{p.get('operator', 'Utility')} · {'Offshore North Sea wind park (snapped to nearest coast)' if is_off else fuel + ' station'}"
        items.append(_item(tid, p["name"], x, y, cell, round(p["mw"]), detail))

    # 2. Onshore wind turbine clusters (excluding offshore turbines so offshore parks aren't double-counted)
    wind_clusters = defaultdict(list)  # cell -> [(x, y, mw, name)]
    for t in rvo.get("turbines") or []:
        if t.get("offshore"):
            continue
        x, y, cell = place(t["lon"], t["lat"])
        if cell < 0:
            continue
        wind_clusters[cell].append((x, y, t["mw"], t.get("name") or "Wind turbine"))

    for cell, grp in wind_clusters.items():
        total_mw = sum(g[2] for g in grp)
        if total_mw < WIND_HEX_MIN:
            continue
        mx = sum(g[0] * g[2] for g in grp) / total_mw
        my = sum(g[1] * g[2] for g in grp) / total_mw
        names = [g[3] for g in grp if g[3] != "Wind turbine"]
        lead = max(set(names), key=names.count) if names else f"Wind cluster ({len(grp)} turbines)"
        if len(lead) > 42:
            lead = lead[:41] + "…"
        detail = f"{len(grp)} onshore turbines in hex · RIVM wind registry"
        items.append(_item("wind", lead, mx, my, cell, round(total_mw), detail))

    # 3. Ground-mounted solar potential hex clusters (RIVM/Greenspread agricultural parcels)
    solar_clusters = defaultdict(list)  # cell -> [(x, y, mw)]
    for s in rvo.get("solar_parks") or []:
        x, y, cell = place(s["lon"], s["lat"])
        if cell < 0:
            continue
        solar_clusters[cell].append((x, y, s["mw"]))

    for cell, grp in solar_clusters.items():
        total_mw = sum(g[2] for g in grp)
        if total_mw < SOLAR_HEX_MIN:
            continue
        mx = sum(g[0] * g[2] for g in grp) / total_mw
        my = sum(g[1] * g[2] for g in grp) / total_mw
        detail = f"{len(grp)} suitable agricultural parcels · technical solar potential (not built MW)"
        items.append(_item("solar", "Solar potential zone", mx, my, cell, round(total_mw), detail))

    return items


def _on_lattice(grid: HexGrid, cell: int) -> bool:
    col, row = grid.col_row(cell)
    q = col - (row - (row & 1)) // 2
    return q % LATTICE == 0 and row % LATTICE == 0


def subsurface_fields(place: Placer, nlog: dict) -> list[dict]:
    """Onshore producing hydrocarbon fields plus Groningen (gas) and Schoonebeek Olie (oil)."""
    grid, proj = place.grid, place.proj
    notable = {"Groningen", "Schoonebeek Olie"}
    fields = []
    for f in nlog.get("fields") or []:
        if f.get("landsea") != "Land":
            continue
        if not f.get("producing") and f.get("name") not in notable:
            continue
        kind = "oil" if f.get("kind") == "oil" else "gas"
        shape = Shape([[proj(lon, lat) for lon, lat in r] for r in f.get("rings") or []])
        area_km2 = _poly_area_km2(proj, f.get("rings") or [])
        # Put producing and notable fields first; within those, largest fields win
        prio = (0 if f.get("name") in notable else 1, -area_km2)
        fields.append((prio, kind, f, shape, area_km2))
    fields.sort(key=lambda t: t[0])

    in_cell = defaultdict(list)
    for k, (_, _, _, shape, _) in enumerate(fields):
        x0, y0, x1, y1 = shape.bbox
        for row in range(max(0, int(y0 / (1.5 * grid.radius))), min(grid.rows, int(y1 / (1.5 * grid.radius)) + 2)):
            for col in range(grid.cols):
                cx, cy = grid.center(col, row)
                c = grid.index(col, row)
                if 0 <= c < grid.size and x0 <= cx <= x1 and place.owner[c] >= 0 and shape.contains(cx, cy):
                    in_cell[c].append(k)

    cells_of = defaultdict(list)
    for c, ks in in_cell.items():
        cells_of[ks[0]].append(c)

    keep = {c for c in in_cell if _on_lattice(grid, c)}
    for k, cells in sorted(cells_of.items()):
        if keep.intersection(cells):
            continue
        free = [c for c in cells if not keep.intersection(grid.neighbours(c))]
        if not free and any(k in in_cell[c] for c in keep):
            continue
        pts = [grid.center(*grid.col_row(c)) for c in cells]
        mid = (sum(x for x, _ in pts) / len(pts), sum(y for _, y in pts) / len(pts))
        keep.add(min(free or cells, key=lambda c: _dist2(grid.center(*grid.col_row(c)), mid)))

    items = []
    for cell in sorted(keep):
        ks = in_cell[cell]
        _, kind, f, _, area_km2 = fields[ks[0]]
        also = list(dict.fromkeys(fields[k][2]["name"] for k in ks[1:] if fields[k][2]["name"] != f["name"]))
        x, y = grid.center(*grid.col_row(cell))
        op = f.get("operator") or "NLOG"
        status = f.get("status") or "Field"
        disc = f", discovered {f['discovery_year']}" if f.get("discovery_year") else ""
        detail = f"{status}{disc} · {op}" + (f"; also {', '.join(also[:3])}" if also else "")
        items.append(_item(kind, f"{f['name']} field", x, y, cell, round(area_km2) or None, detail))
    return items


def _settle(items: list[dict], grid: HexGrid) -> int:
    moved = 0
    for it in items:
        x, y = round(it["x"], 1), round(it["y"], 1)
        if grid.cell_at(x, y) != it["cell"]:
            x, y = (round(v, 1) for v in grid.center(*grid.col_row(it["cell"])))
            moved += 1
        it["x"], it["y"] = x, y
    return moved


def locate(items: list[dict], world: dict) -> None:
    """Set each item's `state` (province abbr) and `cbsa` (city id if in a city municipality)."""
    bounds = load_interim("pdok_boundaries")["provinces"]
    abbr_of = {s["fips"]: s["abbr"] for s in bounds}
    abbrs = [abbr_of.get(f) for f in world["states"]]
    known = {a for a in abbrs if a}
    by_name = {s["name"]: s["abbr"] for s in bounds} | {a: a for a in known}
    city_ids = {c["id"] for c in json.loads((WEB_DATA / "cities.json").read_text())}
    owner, county, geoids = world["owner"], world["county"], world["counties"]
    for it in items:
        c = it["cell"]
        filed = by_name.get(it.pop("_state", None) or "")
        it["state"] = filed if filed in known else (abbrs[owner[c]] if owner[c] >= 0 else None)
        geoid = geoids[county[c]] if county[c] >= 0 else None
        it["cbsa"] = geoid if geoid in city_ids else None


def summarize(items: list[dict], types: list[dict]) -> dict:
    """National and per-state {type: {count, value, unit}} over the mapped items."""
    def blank(t):
        return {"count": 0, "value": None if t["id"] in NOT_ADDITIVE else 0, "unit": t["unit"]}

    by_id = {t["id"]: t for t in types}
    national = {t["id"]: blank(t) for t in types}
    states: dict[str, dict] = {}
    for it in items:
        t = by_id[it["type"]]
        rows = [national[t["id"]]]
        if it["state"]:
            rows.append(states.setdefault(it["state"], {}).setdefault(t["id"], blank(t)))
        for row in rows:
            row["count"] += 1
            if row["value"] is not None and it["value"] is not None:
                row["value"] += it["value"]
    for row in [*national.values(), *(r for st in states.values() for r in st.values())]:
        if row["value"] is not None:
            row["value"] = round(row["value"])
    return {"note": SUMMARY_NOTE, "national": national, "states": dict(sorted(states.items()))}


def build() -> None:
    world = load_interim("_world")
    rvo_p = load_interim_payload("rvo_energy")
    rvo = rvo_p["data"]
    nlog = load_interim("nlog_subsurface")
    place = Placer(world)

    items = power_and_renewables(place, rvo) + subsurface_fields(place, nlog)
    items.sort(key=lambda it: (RANK[it["type"]], -(it["value"] or 0)))
    moved = _settle(items, place.grid)
    locate(items, world)
    present = {it["type"] for it in items}
    types = [t for t in TYPES if t["id"] in present]

    doc = {
        "types": types,
        "items": items,
        "summary": summarize(items, types),
        "cbs_renewables": rvo.get("cbs_renewables"),
        "major_plants_note": rvo.get("major_plants_note"),
    }
    write_web("resources.json", doc)
    counts = defaultdict(int)
    for it in items:
        counts[it["type"]] += 1
    print("    " + ", ".join(f"{t['id']} {counts[t['id']]}" for t in types))
    print(f"    {len(items)} items; {moved} settled to hex centre")
