"""Trade & Provincial Freight: Dutch provincial road freight volumes (CBS 83082NED via `cbs_transport`)
plus province anchors cleanly aligned with the road/rail map.

Unlike US FAF5 bilateral origin-destination pairs, CBS 83082NED publishes road freight loaded and unloaded per
province (intra-provincial, domestic outbound/inbound, and international export/import) without province-to-province
flow matrices. `zones` holds the 12 Dutch provinces anchored on their largest city (or central land hex when no city
>= 75k lies inside the province), `routes` is left empty (no invented bilateral links), and `provincial` carries the
published CBS 83082NED tonnes by flow direction.
"""

from __future__ import annotations

import heapq
import json
import math
from pathlib import Path

from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, load_interim_payload, write_web

REQUIRES = ["_world", "pdok_boundaries", "cbs_transport", "cities.json", "infrastructure.json"]
PRODUCES = ["trade.json"]

STEP_COST = {"interstate": 1.0, "major": 1.4, "rail": 1.8, "land": 4.0, "water": 10.0}
MODES = [{"id": "truck", "name": "Road haulage (CBS 83082NED)"}]

RULE = (
    "Road freight in thousands of metric tonnes loaded and unloaded by province (CBS StatLine table 83082NED). "
    "Covers goods carried by Dutch-registered heavy goods vehicles: intra-provincial trips (within), domestic "
    "shipments to/from other provinces (outbound and inbound), and cross-border freight (export and import). "
    "CBS publishes totals per province rather than province-to-province flows, so no bilateral route arcs are drawn."
)


# ------------------------------------------------------------------ graph helpers (kept for path utilities & tests)


def road_graph(infra: dict) -> dict[int, list[tuple[int, float]]]:
    """Undirected hex graph {cell: [(neighbour, cost)]} with cheapest link class on each edge."""
    cls_id = [c["id"] for c in infra.get("road_classes", [])]
    best: dict[tuple[int, int], float] = {}
    for a, b, ci, _ in infra.get("roads", []):
        name = cls_id[ci] if ci < len(cls_id) else "major"
        w = STEP_COST.get(name, STEP_COST["major"])
        e = (a, b) if a < b else (b, a)
        if w < best.get(e, math.inf):
            best[e] = w
    for a, b, *_ in infra.get("rail", []):
        e = (a, b) if a < b else (b, a)
        if STEP_COST["rail"] < best.get(e, math.inf):
            best[e] = STEP_COST["rail"]
    adj: dict[int, list[tuple[int, float]]] = {}
    for (a, b), w in best.items():
        adj.setdefault(a, []).append((b, w))
        adj.setdefault(b, []).append((a, w))
    return adj


def shortest_path(grid: HexGrid, owner: list[int], adj: dict, start: int, goal: int) -> list[int]:
    if start == goal:
        return [start]
    gcx, gcy = grid.center(*grid.col_row(goal))
    step = grid.radius * math.sqrt(3)
    h = lambda c: math.hypot(grid.center(*grid.col_row(c))[0] - gcx, grid.center(*grid.col_row(c))[1] - gcy) / step  # noqa: E731
    dist = {start: 0.0}
    prev = {start: -1}
    heap = [(h(start), 0.0, start)]
    while heap:
        _, g, u = heapq.heappop(heap)
        if u == goal:
            out = []
            while u != -1:
                out.append(u)
                u = prev[u]
            return out[::-1]
        if g > dist.get(u, math.inf):
            continue
        used = set()
        for v, w in adj.get(u, ()):
            used.add(v)
            ng = g + w
            if ng < dist.get(v, math.inf):
                dist[v] = ng
                prev[v] = u
                heapq.heappush(heap, (ng + h(v), ng, v))
        for v in grid.neighbours(u):
            if v in used:
                continue
            w = STEP_COST["land"] if owner[v] >= 0 else STEP_COST["water"]
            ng = g + w
            if ng < dist.get(v, math.inf):
                dist[v] = ng
                prev[v] = u
                heapq.heappush(heap, (ng + h(v), ng, v))
    return [start, goal]


# ------------------------------------------------------------------ build


def build_zones(world: dict, provinces: list[dict], cities: list[dict], freight: dict) -> list[dict]:
    """One zone per Dutch province, anchored on its biggest city or central land cell."""
    grid = HexGrid(**world["grid"])
    owner = world["owner"]
    state_fips = world["states"]
    fips_idx = {f: i for i, f in enumerate(state_fips)}
    by_state: dict[str, list[dict]] = {}
    for c in cities:
        st = c.get("state")
        if st:
            by_state.setdefault(st, []).append(c)

    zones = []
    for p in provinces:
        fips, abbr = p["fips"], p["abbr"]
        si = fips_idx.get(fips, -1)
        members = sorted(by_state.get(abbr, []), key=lambda c: -(c.get("population") or 0))
        anchor = None
        if members:
            lead = members[0]
            anchor = {"cell": lead["cell"], "x": lead["x"], "y": lead["y"], "city": lead["id"]}
        else:
            cells = [i for i, o in enumerate(owner) if o == si]
            if cells:
                pts = [(i, grid.center(*grid.col_row(i))) for i in cells]
                mx = sum(xy[0] for _, xy in pts) / len(pts)
                my = sum(xy[1] for _, xy in pts) / len(pts)
                mid, (cx, cy) = min(pts, key=lambda item: (item[1][0] - mx) ** 2 + (item[1][1] - my) ** 2)
                anchor = {"cell": mid, "x": round(cx, 1), "y": round(cy, 1), "city": None}
        f = freight.get(fips) or {}
        zones.append({
            "id": fips,
            "faf": [fips],
            "name": p["name"],
            "short": p["abbr"],
            "kind": "province",
            "states": [abbr],
            "cities": [c["id"] for c in members],
            "anchor": anchor,
            "freight": {k: f.get(k) for k in ("within_kt", "outbound_kt", "inbound_kt", "export_kt", "import_kt", "loaded_kt", "unloaded_kt")},
        })
    return zones


def build() -> None:
    world = load_interim("_world")
    bounds = load_interim("pdok_boundaries")
    tr_p = load_interim_payload("cbs_transport")
    tr = tr_p["data"]
    cities = json.loads((WEB_DATA / "cities.json").read_text())

    freight = tr.get("prov_freight") or {}
    zones = build_zones(world, bounds["provinces"], cities, freight)
    year = tr.get("freight_year") or 2025

    provincial = []
    for z in zones:
        f = z["freight"]
        tot_kt = (f.get("loaded_kt") or 0) + (f.get("unloaded_kt") or 0)
        provincial.append({
            "fips": z["id"], "abbr": z["short"], "name": z["name"], "anchor": z["anchor"],
            **f, "total_kt": tot_kt,
        })
    provincial.sort(key=lambda r: -r["total_kt"])

    nat_within = sum(r.get("within_kt") or 0 for r in provincial)
    nat_out = sum(r.get("outbound_kt") or 0 for r in provincial)
    nat_export = sum(r.get("export_kt") or 0 for r in provincial)
    nat_import = sum(r.get("import_kt") or 0 for r in provincial)

    doc = {
        "version": 1,
        "vintage": f"CBS 83082NED road freight ({year})",
        "year": year,
        "sources": ["cbs_transport"],
        "rule": RULE,
        "modes": MODES,
        "commodities": {},
        "national_kt": {
            "within_kt": nat_within,
            "interprovincial_kt": nat_out,
            "domestic_kt": nat_within + nat_out,
            "export_kt": nat_export,
            "import_kt": nat_import,
        },
        "zones": zones,
        "provincial": provincial,
        "routes": [],
    }
    write_web("trade.json", doc)
    top = provincial[0]
    print(f"    {len(zones)} provincial freight zones ({year}); domestic {nat_within + nat_out:,} kt, "
          f"busiest {top['name']} ({top['total_kt']:,} kt loaded+unloaded)")


# ------------------------------------------------------------------ check


def check(web_dir: Path) -> list[tuple[str, str]]:
    web_dir = Path(web_dir)
    path = web_dir / "trade.json"
    if not path.exists():
        return [("NOTE", "trade.json not built (optional; run: build trade --deps)")]
    out = []
    doc = json.loads(path.read_text())
    for k in ("version", "vintage", "year", "sources", "rule", "modes", "zones", "provincial", "routes"):
        if k not in doc:
            out.append(("FAIL", f"trade.json lacks '{k}'"))
    if out:
        return out
    if doc["version"] != 1:
        out.append(("FAIL", f"trade.json version {doc['version']!r} (expected 1)"))

    wpath = web_dir / "world.json"
    world = json.loads(wpath.read_text()) if wpath.exists() else None
    grid = HexGrid(world["grid"]["radius"], world["grid"]["cols"], world["grid"]["rows"]) if world and "grid" in world else None
    owner = (world or {}).get("owner") or []
    cpath = web_dir / "cities.json"
    city_ids = {c["id"] for c in json.loads(cpath.read_text())} if cpath.exists() else None

    zones = {}
    probs = []
    for z in doc["zones"]:
        for k in ("id", "name", "short", "kind", "states", "cities", "anchor", "freight"):
            if k not in z:
                probs.append(f"zone {z.get('id')} lacks {k}")
        zones[z.get("id")] = z
        a = z.get("anchor")
        if a is not None and grid is not None:
            c = a.get("cell")
            if not isinstance(c, int) or not 0 <= c < grid.size or (owner and owner[c] < 0):
                probs.append(f"zone {z.get('id')} anchor cell {c!r} is not Dutch land")
        if city_ids is not None and any(c not in city_ids for c in z.get("cities") or []):
            probs.append(f"zone {z.get('id')} lists unknown cities")
    if len(zones) != len(doc["zones"]):
        probs.append("duplicate zone ids")
    if probs:
        out.append(("FAIL", f"trade.json zones: {len(probs)} problems, e.g. {probs[:3]}"))
    else:
        nkt = doc.get("national_kt") or {}
        out.append(("PASS", f"trade.json: {len(zones)} provinces, {nkt.get('domestic_kt', 0):,} kt domestic road freight ({doc['year']})"))
    size = path.stat().st_size
    if size > 300_000:
        out.append(("WARN", f"trade.json is {size / 1e3:.0f} kB"))
    return out
