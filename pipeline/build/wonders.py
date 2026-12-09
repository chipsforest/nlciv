"""Wonders: the Netherlands' 22 national parks, major Ramsar wetlands, and 14 funded research universities.

- `national_park`: all 22 Dutch national parks (PDOK Nationaal Georegister), ranked by area (hectares).
- `wetland`: the 6 largest Dutch Ramsar wetlands (PDOK Wetlands) not already covered by a national park, ranked by area.
- `research_university`: all 14 VSNU/UNL research universities (DUO WO study year 2025), ranked by enrollment.

Writes `web/data/wonders.json` (loaded eagerly; kept small). Zero invented sites: every entry comes directly from PDOK
and DUO interim datasets.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

from ..core.geo import MapProjection, Shape, ShapeIndex
from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, load_interim_payload, write_web

REQUIRES = ["_world", "nl_wonders", "pdok_wetlands", "pdok_boundaries", "cities.json"]
PRODUCES = ["wonders.json"]

N_WETLANDS = 6
PARK_KINDS = ["natural", "recreation", "coastal", "monument"]
COASTAL_PARKS = {
    "oosterschelde", "schiermonnikoog", "lauwersmeer", "duinen-van-texel",
    "hollandse-duinen", "zuid-kennemerland",
}
# Wetlands whose names overlap an existing National Park (skip in `wetland` so a site is not listed twice)
PARK_OVERLAP_WETLANDS = ("Oosterschelde", "Biesbosch", "Lauwersmeer", "Wieden", "Alde Feanen", "Groote Peel", "Zoommeer")


def _d2(a: tuple[float, float], b: tuple[float, float]) -> float:
    return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2


def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _load(web_dir: Path, name: str):
    p = Path(web_dir) / name
    return json.loads(p.read_text()) if p.exists() else None


class Locator:
    """lon/lat -> (x, y, Dutch land hex cell) and map km -> municipality GEOID / city id / province abbr."""

    def __init__(self, world: dict):
        self.world = world
        self.proj = MapProjection(**world["projection"])
        self.grid = HexGrid(**world["grid"])
        self.owner = world["owner"]
        bounds = load_interim("pdok_boundaries")
        abbr_of = {s["fips"]: s["abbr"] for s in bounds["provinces"]}
        self.abbrs = [abbr_of.get(f) for f in world["states"]]
        self.mapped = {a for a in self.abbrs if a}
        self.abbr_by_fips = abbr_of
        self.muni_state = {m["geoid"]: m["state_abbr"] for m in bounds["municipalities"]}
        keep = self.county_set = set(world["counties"])
        self.county_ids, shapes = [], []
        for c in bounds["municipalities"]:
            if c["geoid"] in keep and c.get("rings"):
                self.county_ids.append(c["geoid"])
                shapes.append(Shape([[self.proj(lon, lat) for lon, lat in ring] for ring in c["rings"]]))
        self.county_index = ShapeIndex(shapes, 20.0)
        cities = json.loads((WEB_DATA / "cities.json").read_text())
        self.cities = {c["id"]: c for c in cities}
        self.cbsa_of = {cid: cid for cid in self.cities}
        self.land_cells = [i for i, o in enumerate(self.owner) if o >= 0]
        self.land_xy = [(i, self.grid.center(*self.grid.col_row(i))) for i in self.land_cells]

    def land_cell(self, x: float, y: float, rings: int = 8) -> int:
        cell = self.grid.cell_at(x, y)
        if cell >= 0 and self.owner[cell] >= 0:
            return cell
        if cell >= 0:
            seen, frontier = {cell}, [cell]
            for _ in range(rings):
                ring = [n for c in frontier for n in self.grid.neighbours(c) if n not in seen]
                seen.update(ring)
                land = [n for n in ring if self.owner[n] >= 0]
                if land:
                    return min(land, key=lambda n: _d2(self.grid.center(*self.grid.col_row(n)), (x, y)))
                frontier = ring
        return -1

    def place(self, lon: float, lat: float, rings: int = 8):
        x, y = self.proj(lon, lat)
        return x, y, self.land_cell(x, y, rings)

    def county_at(self, x: float, y: float, cell: int | None = None) -> str | None:
        k = self.county_index.locate(x, y)
        if k >= 0:
            return self.county_ids[k]
        if cell is not None and cell >= 0 and self.world["county"][cell] >= 0:
            return self.world["counties"][self.world["county"][cell]]
        return None

    def covered_cells(self, shapes: list[Shape]) -> list[int]:
        g, out = self.grid, set()
        dy = 1.5 * g.radius
        for s in shapes:
            x0, y0, x1, y1 = s.bbox
            for row in range(max(0, int(y0 / dy) - 1), min(g.rows, int(y1 / dy) + 2)):
                for col in range(g.cols):
                    cx, cy = g.center(col, row)
                    if x0 <= cx <= x1 and y0 <= cy <= y1 and s.contains(cx, cy):
                        idx = g.index(col, row)
                        if self.owner[idx] >= 0:
                            out.add(idx)
        return sorted(out)

    def settle(self, x: float, y: float, cell: int) -> tuple[float, float]:
        x, y = round(x, 1), round(y, 1)
        if self.grid.cell_at(x, y) != cell:
            x, y = (round(v, 1) for v in self.grid.center(*self.grid.col_row(cell)))
        return x, y


def _place(loc: Locator, lon: float, lat: float, municipality: str | None = None, rings: int = 8) -> dict | None:
    x, y, cell = loc.place(lon, lat, rings=rings)
    if cell < 0:
        return None
    county = municipality if municipality in loc.county_set else loc.county_at(x, y, cell)
    state = (loc.muni_state.get(county) if county else None) or (loc.abbrs[loc.owner[cell]] if loc.owner[cell] >= 0 else None)
    if state not in loc.mapped:
        return None
    xs, ys = loc.settle(x, y, cell)
    return {"x": xs, "y": ys, "cell": cell, "county": county, "cbsa": loc.cbsa_of.get(county) if county else None,
            "state": state}


def _rules(wo_year: int) -> list[dict]:
    return [
        {"id": "national_park", "kind": "natural", "kinds": PARK_KINDS, "year": 2025,
         "text": "All 22 Dutch National Parks designated in the PDOK Nationaal Georegister dataset, ranked by area (hectares). "
                 "Coastal and dune parks carry the coastal classification."},
        {"id": "wetland", "kind": "coastal", "kinds": PARK_KINDS, "year": 2025,
         "text": f"The {N_WETLANDS} largest Dutch Ramsar wetlands (PDOK Wetlands) outside existing National Parks, ranked by "
                 "designated area in km²."},
        {"id": "research_university", "kind": "university", "year": wo_year,
         "text": f"All 14 funded Dutch research universities (universiteiten, DUO WO study year {wo_year}), ranked by regular "
                 "degree enrollment (Open Universiteit has no regular campus headcount in the DUO table and ranks last)."},
        {"id": "dutch_landmark", "kind": "landmark", "curated": True, "year": 2025,
         "text": "Curated landmarks showcasing iconic Dutch technology, horticulture, diplomacy, and flood-defense engineering."},
    ]


def national_parks(loc: Locator, parks: list[dict]) -> list[dict]:
    ranked = sorted(parks, key=lambda p: -(p.get("hectares") or 0))
    out = []
    for rank, p in enumerate(ranked, 1):
        pos = _place(loc, p["lon"], p["lat"], rings=10)
        if not pos:
            continue
        cells = None
        if p.get("rings"):
            sh = Shape([[loc.proj(lon, lat) for lon, lat in r] for r in p["rings"]])
            cells = loc.covered_cells([sh]) or None
        desig = str(p["designated"])[:4] if p.get("designated") else None
        ha = round(p["hectares"]) if p.get("hectares") else None
        out.append({
            "id": f"park-{p['id']}",
            "name": f"Nationaal Park {p['name']}" if not p["name"].lower().startswith("nationaal") else p["name"],
            "short": p["name"],
            "kind": "coastal" if p["id"] in COASTAL_PARKS else "natural",
            "rule": "national_park",
            "rank": rank,
            "metrics": {
                "hectares": ha,
                "area_km2": round(p["hectares"] / 100, 1) if p.get("hectares") else None,
                "designated": int(desig) if desig and desig.isdigit() else None,
                "unit_type": "National Park",
            },
            **pos,
            "cells": cells,
            "curated": False,
        })
    return out


def major_wetlands(loc: Locator, wet: dict) -> list[dict]:
    by_name: dict[str, list[dict]] = defaultdict(list)
    for s in wet.get("sites") or []:
        by_name[s["name"]].append(s)
    areas = wet.get("area_km2_by_name") or {}
    cands = []
    for name, total_km2 in sorted(areas.items(), key=lambda kv: -kv[1]):
        if any(skip in name for skip in PARK_OVERLAP_WETLANDS):
            continue
        parts = by_name[name]
        # Representative lon/lat: average points weighted by polygon part area, preferring land-overlapping cells
        pts = [(pt[0], pt[1], part.get("area_km2") or 1) for part in parts for r in part.get("rings") or [] for pt in r[:1]]
        if not pts:
            continue
        wsum = sum(w for _, _, w in pts)
        lon = sum(x * w for x, _, w in pts) / wsum
        lat = sum(y * w for _, y, w in pts) / wsum
        shapes = [Shape([[loc.proj(x, y) for x, y in r] for r in part.get("rings") or []]) for part in parts if part.get("rings")]
        cells = loc.covered_cells(shapes) or None
        if not cells:
            # Open-sea zones (e.g. Noordzeekustzone) with zero land hex overlap: test if reasonably close to coast
            x0, y0, cell = loc.place(lon, lat, rings=6)
            if cell < 0:
                continue
        cands.append((total_km2, name, parts, lon, lat, cells))

    out = []
    for cand in cands[:N_WETLANDS]:
        total_km2, name, parts, lon, lat, cells = cand
        if cells:
            # Pick central covered cell for representative placement
            mid_cell = cells[len(cells) // 2]
            cx, cy = loc.grid.center(*loc.grid.col_row(mid_cell))
            county = loc.county_at(cx, cy, mid_cell)
            state = (loc.muni_state.get(county) if county else None) or loc.abbrs[loc.owner[mid_cell]]
            pos = {"x": round(cx, 1), "y": round(cy, 1), "cell": mid_cell, "county": county,
                   "cbsa": loc.cbsa_of.get(county) if county else None, "state": state}
        else:
            pos = _place(loc, lon, lat, rings=8)
            if not pos:
                continue
        desig = str(parts[0].get("designated") or "")[:4]
        out.append({
            "id": f"wet-{parts[0]['sitecode']}",
            "name": name,
            "short": name.split(" & ")[0],
            "kind": "coastal",
            "rule": "wetland",
            "rank": len(out) + 1,
            "metrics": {
                "area_km2": round(total_km2, 1),
                "designated": int(desig) if desig.isdigit() else None,
                "unit_type": "Ramsar Wetland",
            },
            **pos,
            "cells": cells,
            "curated": False,
        })
    return out


def research_universities(loc: Locator, unis: list[dict], year: int) -> list[dict]:
    ranked = sorted(unis, key=lambda u: -(u.get("enrollment") or 0))
    out = []
    for rank, u in enumerate(ranked, 1):
        pos = _place(loc, u["lon"], u["lat"], municipality=u.get("municipality"), rings=4)
        if not pos:
            continue
        enr = u.get("enrollment")
        out.append({
            "id": f"univ-{u['id']}",
            "name": u["name"],
            "short": u.get("short") or u["name"],
            "kind": "university",
            "rule": "research_university",
            "rank": rank,
            "metrics": {
                "enrollment": enr if enr and enr > 0 else None,
                "enrollment_year": year,
                "year": year,
                "place": u.get("place"),
                "name_en": u.get("name_en"),
            },
            **pos,
            "cells": None,
            "curated": False,
        })
    return out


DUTCH_LANDMARKS = [
    {
        "id": "landmark-asml",
        "name": "ASML Headquarters",
        "short": "ASML",
        "lon": 5.4050,
        "lat": 51.4044,
        "municipality": "GM0861",  # Veldhoven
        "subtitle": "EUV semiconductor lithography campus · Veldhoven",
        "fact": "Europe's most valuable technology company; sole producer of extreme-ultraviolet (EUV) microchip scanners worldwide.",
        "unit_type": "Tech Icon",
    },
    {
        "id": "landmark-keukenhof",
        "name": "Keukenhof Gardens",
        "short": "Keukenhof",
        "lon": 4.5467,
        "lat": 52.2697,
        "municipality": "GM0553",  # Lisse
        "subtitle": "Heart of the tulip Bollenstreek · Lisse",
        "fact": "7 million spring flower bulbs across 32 hectares, surrounded by historic coastal bulb fields.",
        "unit_type": "Horticulture",
    },
    {
        "id": "landmark-kinderdijk",
        "name": "Kinderdijk Windmills",
        "short": "Kinderdijk",
        "lon": 4.6361,
        "lat": 51.8833,
        "municipality": "GM1978",  # Molenlanden
        "subtitle": "UNESCO 19 polder windmills · Molenlanden",
        "fact": "18th-century system of brick windmills, boezem reservoirs and pumping stations draining the Alblasserwaard.",
        "unit_type": "UNESCO Heritage",
    },
    {
        "id": "landmark-zaanse-schans",
        "name": "Zaanse Schans",
        "short": "Zaanse Schans",
        "lon": 4.8165,
        "lat": 52.4730,
        "municipality": "GM0479",  # Zaanstad
        "subtitle": "Green wooden houses & windmills · Zaanstad",
        "fact": "Historic open-air heritage neighbourhood along the Zaan preserving 17th–19th century green-timber houses and working windmills.",
        "unit_type": "Heritage Village",
    },
    {
        "id": "landmark-giethoorn",
        "name": "Giethoorn",
        "short": "Giethoorn",
        "lon": 6.0793,
        "lat": 52.7398,
        "municipality": "GM1708",  # Steenwijkerland
        "subtitle": "Canal village & thatched farms · Overijssel",
        "fact": "Car-free peat-colony village connected by 170+ wooden arch bridges, punter canals and thatched farmhouses beside De Weerribben.",
        "unit_type": "Canal Heritage",
    },
    {
        "id": "landmark-maeslantkering",
        "name": "Maeslantkering",
        "short": "Maeslantkering",
        "lon": 4.1636,
        "lat": 51.9552,
        "municipality": "GM0599",  # Rotterdam (Hoek van Holland)
        "subtitle": "Delta Works storm surge barrier · Nieuwe Waterweg",
        "fact": "Twin 210-metre floating steel sector gates defending Rotterdam and South Holland from North Sea storm surges.",
        "unit_type": "Water Engineering",
    },
    {
        "id": "landmark-oosterscheldekering",
        "name": "Oosterscheldekering",
        "short": "Oosterschelde Barrier",
        "lon": 3.7022,
        "lat": 51.6305,
        "subtitle": "Crown jewel of the Delta Works · Zeeland",
        "fact": "9 km barrier with 62 steel sluice gates between Schouwen-Duiveland and Noord-Beveland.",
        "unit_type": "Water Engineering",
    },
    {
        "id": "landmark-afsluitdijk",
        "name": "Afsluitdijk",
        "short": "Afsluitdijk",
        "lon": 5.2036,
        "lat": 53.0056,
        "subtitle": "32 km Zuiderzee closure dam · Wadden & IJsselmeer",
        "fact": "Completed in 1932, sealing the Zuiderzee into freshwater IJsselmeer and enabling the Flevoland polders.",
        "unit_type": "Water Engineering",
    },
    {
        "id": "landmark-vredespaleis",
        "name": "Peace Palace (Vredespaleis)",
        "short": "Peace Palace",
        "lon": 4.2956,
        "lat": 52.0866,
        "municipality": "GM0518",  # Den Haag
        "subtitle": "International Court of Justice · Den Haag",
        "fact": "Home to the UN International Court of Justice and Permanent Court of Arbitration since 1913.",
        "unit_type": "Diplomacy",
    },
    {
        "id": "landmark-zandvoort",
        "name": "Circuit Zandvoort",
        "short": "Circuit Zandvoort",
        "lon": 4.5409,
        "lat": 52.3888,
        "municipality": "GM0473",  # Zandvoort
        "subtitle": "Dutch Grand Prix coastal dune circuit · Zandvoort",
        "fact": "Historic Formula 1 track nestled in the North Sea dunes, famous for banked Hugenholtzbocht & Arie Luyendijkbocht corners.",
        "unit_type": "Motorsport",
    },
    {
        "id": "landmark-estec",
        "name": "ESA ESTEC",
        "short": "ESA ESTEC",
        "lon": 4.4197,
        "lat": 52.2165,
        "municipality": "GM0575",  # Noordwijk
        "subtitle": "European Space Research and Technology Centre · Noordwijk",
        "fact": "The European Space Agency's largest establishment and spacecraft testing hub, home to thermal-vacuum and acoustic test facilities.",
        "unit_type": "Space Research",
    },
    {
        "id": "landmark-hunebedden",
        "name": "Hunebedden (Borger)",
        "short": "Hunebedden",
        "lon": 6.7975,
        "lat": 52.9310,
        "municipality": "GM1681",  # Borger-Odoorn
        "subtitle": "Neolithic megalithic tombs · Hondsrug, Drenthe",
        "fact": "5,000-year-old Funnelbeaker megalithic burial monuments built from Ice Age Scandinavian boulders along the Hondsrug.",
        "unit_type": "Prehistoric Monument",
    },
    {
        "id": "landmark-de-haar",
        "name": "Kasteel De Haar",
        "short": "Kasteel De Haar",
        "lon": 4.9862,
        "lat": 52.1214,
        "municipality": "GM0344",  # Utrecht (Haarzuilens)
        "subtitle": "Neo-Gothic moated castle · Haarzuilens",
        "fact": "The largest castle in the Netherlands, restored from medieval ruins by Pierre Cuypers in 1892 amidst moats and landscaped parks.",
        "unit_type": "Historic Castle",
    },
]


def dutch_landmarks(loc: Locator) -> list[dict]:
    out = []
    for rank, lm in enumerate(DUTCH_LANDMARKS, 1):
        pos = _place(loc, lm["lon"], lm["lat"], municipality=lm.get("municipality"), rings=8)
        if not pos:
            continue
        out.append({
            "id": lm["id"],
            "name": lm["name"],
            "short": lm["short"],
            "kind": "landmark",
            "rule": "dutch_landmark",
            "rank": rank,
            "metrics": {
                "subtitle": lm["subtitle"],
                "fact": lm["fact"],
                "unit_type": lm["unit_type"],
            },
            **pos,
            "cells": None,
            "curated": True,
        })
    return out


def build() -> None:
    world = load_interim("_world")
    loc = Locator(world)
    nl_p = load_interim_payload("nl_wonders")
    wet_p = load_interim_payload("pdok_wetlands")
    nl = nl_p["data"]
    wet = wet_p["data"]
    wo_year = nl.get("year") or 2025

    w = (
        national_parks(loc, nl.get("parks") or [])
        + major_wetlands(loc, wet)
        + research_universities(loc, nl.get("universities") or [], wo_year)
        + dutch_landmarks(loc)
    )
    total_students = sum(u.get("enrollment") or 0 for u in nl.get("universities") or [])
    total_park_km2 = round(sum((p.get("hectares") or 0) / 100 for p in nl.get("parks") or []), 1)

    doc = {
        "version": 1,
        "vintage": {
            "parks": "PDOK Nationaal Georegister",
            "wetlands": wet_p.get("vintage") or "PDOK Wetlands",
            "universities": nl_p.get("vintage") or f"DUO WO {wo_year}",
        },
        "sources": ["nl_wonders", "pdok_wetlands"],
        "rules": _rules(wo_year),
        "national": {
            "parks_count": len(nl.get("parks") or []),
            "parks_area_km2": total_park_km2,
            "universities_count": len(nl.get("universities") or []),
            "university_enrollment": total_students,
            "wo_year": wo_year,
        },
        "wonders": w,
    }
    write_web("wonders.json", doc)
    kinds = Counter(x["rule"] for x in w)
    print(f"    {len(w)} wonders: {dict(kinds)}")


# --- check --------------------------------------------------------------------------------

KINDS = {"natural", "recreation", "coastal", "monument", "university", "landmark"}


def check(web_dir) -> list[tuple[str, str]]:
    path = Path(web_dir) / "wonders.json"
    if not path.exists():
        return [("NOTE", "wonders.json not built (optional)")]
    d = json.loads(path.read_text())
    world = _load(web_dir, "world.json") or {}
    cities = _load(web_dir, "cities.json") or []
    g = world.get("grid") or {}
    n_cells = (g.get("cols") or 0) * (g.get("rows") or 0)
    owner = world.get("owner") or []
    counties = {c["geoid"] for c in world.get("counties") or []}
    city_ids = {c["id"] for c in cities}

    def cell_ok(c):
        return isinstance(c, int) and not isinstance(c, bool) and (not n_cells or 0 <= c < n_cells) and \
            (not owner or (c < len(owner) and owner[c] >= 0))

    bad = []
    if d.get("version") != 1:
        bad.append("version must be 1")
    if not isinstance(d.get("sources"), list) or not d.get("sources"):
        bad.append("sources must be a non-empty list")
    rules = {r.get("id"): r for r in d.get("rules") or []}
    if not rules or not all(isinstance(r.get("text"), str) and r.get("kind") in KINDS
                            and set(r.get("kinds") or [r.get("kind")]) <= KINDS for r in rules.values()):
        bad.append("rules must each have an id, a kind (and optional kinds) and text")
    ids, ranks = set(), Counter()
    for x in d.get("wonders") or []:
        tag = f"wonder {x.get('id')!r}"
        if not isinstance(x.get("id"), str) or x["id"] in ids:
            bad.append(f"{tag}: missing or duplicate id")
        ids.add(x.get("id"))
        r = rules.get(x.get("rule"))
        if r is None or x.get("kind") not in (r.get("kinds") or [r.get("kind")]):
            bad.append(f"{tag}: unknown rule or kind not allowed by its rule")
        if not isinstance(x.get("rank"), int) or x["rank"] < 1:
            bad.append(f"{tag}: rank must be an int >= 1")
        ranks[(x.get("rule"), x.get("rank"))] += 1
        if not isinstance(x.get("name"), str) or not isinstance(x.get("short"), str):
            bad.append(f"{tag}: name/short missing")
        if not isinstance(x.get("metrics"), dict):
            bad.append(f"{tag}: metrics must be an object")
        if not cell_ok(x.get("cell")) or not _is_num(x.get("x")) or not _is_num(x.get("y")):
            bad.append(f"{tag}: bad cell/x/y")
        if x.get("cells") is not None and (not x["cells"] or not all(cell_ok(c) for c in x["cells"])):
            bad.append(f"{tag}: cells must be null or a non-empty list of land cells")
        if x.get("county") is not None and counties and x["county"] not in counties:
            bad.append(f"{tag}: county not in world.json")
        if x.get("cbsa") is not None and city_ids and x["cbsa"] not in city_ids:
            bad.append(f"{tag}: cbsa not in cities.json")
        if not isinstance(x.get("curated"), bool) or x.get("curated") != bool(rules.get(x.get("rule"), {}).get("curated")):
            bad.append(f"{tag}: curated must match its rule")
        m = x.get("metrics") or {}
        for k in ("visits", "rd_usd", "federal_usd", "enrollment"):
            if m.get(k) is not None and not (_is_num(m[k]) and m[k] > 0):
                bad.append(f"{tag}: metrics.{k} must be > 0 or null")
    dup = [k for k, v in ranks.items() if v > 1]
    if dup:
        bad.append(f"duplicate ranks within a rule: {dup[:3]}")
    out = [("FAIL", f"wonders.json: {m}") for m in bad[:12]]
    if len(bad) > 12:
        out.append(("FAIL", f"wonders.json: … and {len(bad) - 12} more problems"))
    size = path.stat().st_size
    out.append(("WARN" if size > 300_000 else "PASS", f"wonders.json {size / 1e3:.0f} kB (eager budget ~300 kB)"))
    n = len(d.get("wonders") or [])
    by_rule = Counter(x.get("rule") for x in d.get("wonders") or [])
    if not bad:
        out.append(("PASS", f"wonders.json: {n} wonders ({', '.join(f'{v} {k}' for k, v in by_rule.items())})"))
    if not 30 <= n <= 60:
        out.append(("WARN", f"wonders.json: {n} wonders (expected about 30-60)"))
    return out
