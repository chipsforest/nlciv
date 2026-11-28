"""Tile improvements: motorways, main roads and railways rasterised onto hex links, plus ports and airports.

Lines are never shipped as polylines. Each TOP250NL line is sampled every SAMPLE_KM along its length, each sample is
mapped to its hex, repeats in a row are dropped, a cell whose neighbours on the line already touch is dropped (the
line only clipped its corner; this keeps a road along a row boundary from zigzagging), and every step between two
cells becomes a link between neighbouring cells (a step that skips cells is filled with a hex line walk). The browser
draws a link as a road or rail segment from hex centre to hex centre.

Filtering keeps the map readable (the hexes are 3 km in radius, about 5 km across, so only the national network
fits): roads are TOP250NL sections typed `autosnelweg` (class 0, motorways) or `hoofdweg` (class 1, main roads, mostly
N-roads); regional and local roads, ferries and runways are left out. Rail is every `trein` section, tier 0 when it
carries passengers (`personenvervoer` or `gemengd gebruik`), tier 1 when it is freight only (`goederenvervoer`). A
main-road link that already carries a motorway is dropped.

A link needs at least one end on Dutch land and no end on foreign land (owner -2). The exception is a causeway: a
group of water hexes that lines cross and that touches Dutch land hexes in at least two places (the Afsluitdijk, the
Houtribdijk, the Delta Works, bridges over the large lakes) keeps its water-to-water links, so the line is not cut. A
group that touches fewer, a stub into the sea, loses them. A causeway is judged over all the sections of a layer
together, because TOP250NL cuts a dike into several sections.

Ports and airports come from `cbs_transport` (CBS seaports 85598NED and airports 37478hvv). That interim is read when
it exists but is not a hard requirement: until `fetch cbs_transport` and `process cbs_transport` have been run, both
lists are empty and `notes` says why. When the interim appears, REQUIRES picks it up (see below) and the next
`build infrastructure` fills them. A site's `cell` is the Dutch land cell at its point, or the nearest one up to
SITE_RINGS hexes away (port areas on water); x/y stay the true position.
"""

from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from pathlib import Path

from ..core.geo import MapProjection
from ..core.hexgrid import HexGrid
from ..core.paths import INTERIM, WEB_DATA
from ..core.store import load_interim, load_interim_payload, write_web

# cbs_transport is optional: it joins REQUIRES only once its interim exists, so that its arrival makes this builder
# stale (a REQUIRES name that never exists would make it stale for ever). Read once, at import.
CBS_TRANSPORT = "cbs_transport"
REQUIRES = ["_world", "pdok_top250", "cities.json", "states.json"] + (
    [CBS_TRANSPORT] if (INTERIM / f"{CBS_TRANSPORT}.json").exists() else [])
PRODUCES = ["infrastructure.json"]

SAMPLE_KM = 1.5  # hexes are 3 km in radius: sampling every half radius keeps a road from skipping a cell
SITE_RINGS = 2
# The class ids stay "interstate" and "major": trade.py prices path steps by these ids (STEP_COST). The names are Dutch.
ROAD_CLASSES = [{"id": "interstate", "name": "Motorway (snelweg)"}, {"id": "major", "name": "Main road (hoofdweg)"}]
ROAD_KIND_CLASS = {"autosnelweg": 0, "hoofdweg": 1}  # TOP250NL typeWeg → road class
RAIL_TIERS = [{"id": "passenger", "name": "Passenger or mixed-use line"}, {"id": "freight", "name": "Freight-only line"}]
RAIL_KINDS = {"trein"}  # TOP250NL typeSpoorbaan (tram or metro would not be national rail)
RAIL_USAGE_TIER = {"personenvervoer": 0, "gemengd gebruik": 0, "goederenvervoer": 1}  # vervoerfunctie → rail tier
# Hub classes are assigned per airport in pipeline/sources/cbs_transport.py (AIRPORT_COORDS), not by CBS.
HUBS = {"L": "Large airport", "M": "Medium airport", "S": "Small airport", "N": "Regional airport"}
NOTE_NO_CBS = ("Not built yet: the CBS transport tables (source cbs_transport) have not been fetched. Run "
               "`fetch cbs_transport`, `process cbs_transport` and `build infrastructure` to fill this in.")

RULES = {
    "roads": f"Kadaster BRT TOP250NL road sections, sampled every {SAMPLE_KM:g} km and snapped to hex-centre links. "
             "Class 0: every section typed autosnelweg (motorways, A-roads, including those that also carry a "
             "European E-number). Class 1: sections typed hoofdweg (main roads, mostly N-roads), where no motorway "
             "already joins the same two hexes. Regional and local roads, ferries and runways are left out.",
    "rail": f"Kadaster BRT TOP250NL railway sections, sampled every {SAMPLE_KM:g} km and snapped to hex-centre links. "
            "Tier 0: lines used for passenger or mixed traffic (personenvervoer, gemengd gebruik). Tier 1: freight-only "
            "lines (goederenvervoer). The data says how a line is used, not how busy it is.",
    "ports": "Seaports in the CBS seaport statistics (table 85598NED), total cargo handled, placed at the port area's "
             "approximate centre.",
    "airports": "Airports in the CBS aviation statistics (table 37478hvv), passengers and air freight, placed by "
                "airport coordinates. The size class (large, medium, small, regional) is assigned by this project's "
                "source list, not by CBS.",
}


# ------------------------------------------------------------------ hex helpers


def _axial(grid: HexGrid, cell: int) -> tuple[int, int]:
    col, row = grid.col_row(cell)
    return col - (row - (row & 1)) // 2, row


def _from_axial(grid: HexGrid, q: int, r: int) -> int:
    col = q + (r - (r & 1)) // 2
    if 0 <= col < grid.cols and 0 <= r < grid.rows:
        return grid.index(col, r)
    return -1


def hex_distance(grid: HexGrid, a: int, b: int) -> int:
    (q1, r1), (q2, r2) = _axial(grid, a), _axial(grid, b)
    return (abs(q1 - q2) + abs(r1 - r2) + abs((q1 + r1) - (q2 + r2))) // 2


def hex_walk(grid: HexGrid, a: int, b: int) -> list[int]:
    """Cells on the hex line from a to b, both included (cube lerp with a tiny nudge to break ties)."""
    n = hex_distance(grid, a, b)
    if n <= 1:
        return [a, b] if a != b else [a]
    (q1, r1), (q2, r2) = _axial(grid, a), _axial(grid, b)
    out = []
    for i in range(n + 1):
        t = i / n
        x = q1 + (q2 - q1) * t + 1e-6
        z = r1 + (r2 - r1) * t + 1e-6
        y = -x - z
        rx, ry, rz = round(x), round(y), round(z)
        dx, dy, dz = abs(rx - x), abs(ry - y), abs(rz - z)
        if dx > dy and dx > dz:
            rx = -ry - rz
        elif dy <= dz:
            rz = -rx - ry
        c = _from_axial(grid, rx, rz)
        if c >= 0 and (not out or out[-1] != c):
            out.append(c)
    return out


def sample_cells(grid: HexGrid, pts: list[tuple[float, float]], keep=None) -> list[list[int]]:
    """Runs of distinct consecutive cells along a projected line, sampled every SAMPLE_KM. `keep(x, y)` False
    breaks the run (the sample is dropped)."""
    runs, run = [], []

    def add(x, y):
        nonlocal run
        if keep is not None and not keep(x, y):
            if len(run) > 1:
                runs.append(run)
            run = []
            return
        c = grid.cell_at(x, y)
        if c < 0:
            return
        if not run or run[-1] != c:
            run.append(c)

    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        steps = max(1, math.ceil(math.hypot(x1 - x0, y1 - y0) / SAMPLE_KM))
        for i in range(steps):
            t = i / steps
            add(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)
    if pts:
        add(*pts[-1])
    if len(run) > 1:
        runs.append(run)
    return runs


def straighten(grid: HexGrid, run: list[int]) -> list[int]:
    """Drop detour cells: where the cells before and after a cell are neighbours themselves, the line only clipped
    that cell's corner. Without this, a road running along a row boundary zigzags between two rows."""
    out = []
    for c in run:
        while len(out) >= 2 and c in grid.neighbours(out[-2]):
            out.pop()
        if not out or out[-1] != c:
            out.append(c)
    return out


def chain_of(grid: HexGrid, run: list[int]) -> list[int]:
    """The run as one chain of neighbouring cells (gaps filled by hex line walks, corner clips dropped)."""
    return straighten(grid, [c for path in ([run[0]], *(hex_walk(grid, a, b)[1:] for a, b in zip(run, run[1:])))
                             for c in path])


def links_of(grid: HexGrid, run: list[int]) -> list[tuple[int, int]]:
    out = []
    chain = chain_of(grid, run)
    for a, b in zip(chain, chain[1:]):
        path = hex_walk(grid, a, b)
        for u, v in zip(path, path[1:]):
            if u != v:
                out.append((u, v) if u < v else (v, u))
    return out


def map_links(grid: HexGrid, run: list[int], owner: list[int]) -> list[tuple[int, int]]:
    """The links of a run that may go on the map: no end on foreign land (owner -2). Links with no Dutch land end
    (water to water) are candidates only: `drop_stubs` keeps them when they form a causeway."""
    return [(a, b) for a, b in links_of(grid, run) if owner[a] != -2 and owner[b] != -2]


def dangling_water(links, owner: list[int]) -> list[int]:
    """Water cells that are joined to another water cell by one of `links`, in groups that touch fewer than 2 Dutch
    land cells. A causeway (the Afsluitdijk, a bridge over a lake) has land on both sides; a group with fewer is a
    stub into the sea."""
    adj = defaultdict(set)
    for l in links:
        a, b = l[:2]
        adj[a].add(b)
        adj[b].add(a)
    water = {c for c in adj if owner[c] == -1 and any(owner[o] == -1 for o in adj[c])}
    seen, bad = set(), []
    for start in sorted(water):
        if start in seen:
            continue
        group, todo, land = {start}, [start], set()
        while todo:
            c = todo.pop()
            for o in adj[c]:
                if owner[o] >= 0:
                    land.add(o)
                elif o in water and o not in group:
                    group.add(o)
                    todo.append(o)
        seen |= group
        if len(land) < 2:
            bad.extend(sorted(group))
    return bad


def drop_stubs(pairs, owner: list[int]) -> set:
    """`pairs` without the water-to-water links of groups that are not causeways (see dangling_water)."""
    bad = set(dangling_water(pairs, owner))
    return {p for p in pairs if not (p[0] in bad and p[1] in bad and owner[p[0]] < 0 and owner[p[1]] < 0)}


# ------------------------------------------------------------------ roads and rail


def _route_key(name: str) -> tuple:
    """Order of route names on a shared link: A-roads before N-roads before E-roads, then lowest number first."""
    digits = "".join(ch for ch in name if ch.isdigit())
    return ({"A": 0, "N": 1, "E": 2}.get(name[:1], 3), len(digits) or 9, int(digits) if digits else 999, name)


def _route_name(routes: list[str] | None) -> str | None:
    """The best route name of a TOP250NL road section (`routes` = its A, N and E numbers, e.g. ['A58', 'E312'])."""
    names = [r.strip() for r in routes or [] if r and r.strip()]
    return min(names, key=_route_key) if names else None


def _links_of_lines(grid, proj, owner, features, tier_of):
    """Rasterise [(class, name, lines)] features into `tier_of` {pair: best class}; returns {pair: Counter of route names}."""
    names = defaultdict(Counter)
    for cls, name, lines in features:
        for line in lines:
            pts = [proj(lon, lat) for lon, lat in line]
            for run in sample_cells(grid, pts):
                for a, b in map_links(grid, run, owner):
                    if cls < tier_of.get((a, b), 9):
                        tier_of[(a, b)] = cls
                        names[(a, b)].clear()
                    if cls == tier_of[(a, b)] and name:
                        names[(a, b)][name] += 1
    for pair in set(tier_of) - drop_stubs(set(tier_of), owner):
        del tier_of[pair]
        names.pop(pair, None)
    return names


def build_roads(grid, proj, owner, top):
    """Road links [a, b, class, route name or null] from TOP250NL `roads` ({kind, routes, lines})."""
    cls_of = {}
    feats = [(ROAD_KIND_CLASS[f["kind"]], _route_name(f.get("routes")), f["lines"])
             for f in top["roads"] if f.get("kind") in ROAD_KIND_CLASS]
    names = _links_of_lines(grid, proj, owner, feats, cls_of)
    return [[a, b, cls, min(names[(a, b)], key=_route_key) if names[(a, b)] else None]
            for (a, b), cls in sorted(cls_of.items())]


def build_rail(grid, proj, owner, top):
    """Rail links [a, b, tier] from TOP250NL `rail` ({kind, usage, lines}). A section whose use is unknown is left out."""
    tier_of = {}
    feats = [(RAIL_USAGE_TIER[f["usage"]], None, f["lines"])
             for f in top["rail"] if f.get("kind") in RAIL_KINDS and f.get("usage") in RAIL_USAGE_TIER]
    _links_of_lines(grid, proj, owner, feats, tier_of)
    return [[a, b, t] for (a, b), t in sorted(tier_of.items())]


# ------------------------------------------------------------------ sites


class Locator:
    def __init__(self, world, grid, proj, states=None, cities=None):
        self.grid, self.proj = grid, proj
        self.owner, self.county, self.geoids = world["owner"], world["county"], world["counties"]
        abbr_of = {s["fips"]: s.get("abbr") for s in states or []}
        self.abbrs = [abbr_of.get(f) for f in world["states"]]
        # A city is a municipality (cities.json id == its `counties` entries); a site's `cbsa` is that city's id.
        self.cbsa_of = {g: c["id"] for c in cities or [] for g in c.get("counties", [])}

    def land_cell(self, x, y, rings=SITE_RINGS) -> int:
        grid, owner = self.grid, self.owner
        cell = grid.cell_at(x, y)
        if cell < 0:
            return -1
        if owner[cell] >= 0:
            return cell
        seen, frontier = {cell}, [cell]
        for _ in range(rings):
            ring = [n for c in frontier for n in grid.neighbours(c) if n not in seen]
            ring = list(dict.fromkeys(ring))
            seen.update(ring)
            land = [n for n in ring if owner[n] >= 0]
            if land:
                return min(land, key=lambda n: math.dist(grid.center(*grid.col_row(n)), (x, y)))
            frontier = ring
        return -1

    def place(self, lon, lat) -> dict | None:
        if lon is None or lat is None:
            return None
        x, y = self.proj(lon, lat)
        cell = self.land_cell(x, y)
        if cell < 0:
            return None
        ci = self.county[cell]
        geoid = self.geoids[ci] if ci >= 0 else None
        return {"x": round(x, 1), "y": round(y, 1), "cell": cell, "county": geoid,
                "cbsa": self.cbsa_of.get(geoid) if geoid else None, "state": self.abbrs[self.owner[cell]]}


def build_ports(loc: Locator, cbs: dict) -> list[dict]:
    """Seaports from cbs_transport `ports` ({id, name, type, rank, tons (tonnes), imports, exports, lon, lat}).
    The CBS table has no domestic/foreign split, so those stay null."""
    out = []
    for p in cbs.get("ports") or []:
        at = loc.place(p.get("lon"), p.get("lat"))
        if at is None:
            continue
        out.append({"id": p["id"], "name": p["name"], "type": p.get("type"), "rank": p.get("rank"), "tons": _int(p.get("tons")),
                    "domestic": None, "foreign": None, "imports": _int(p.get("imports")), "exports": _int(p.get("exports")),
                    "year": cbs.get("port_year"), **at})
    out.sort(key=lambda p: (p["rank"] is None, p["rank"] or 0))
    return out


def build_airports(loc: Locator, cbs: dict) -> list[dict]:
    """Airports from cbs_transport `airports` ({id, name, city, hub, enplanements (passengers), cargo_tonnes, lon, lat}).
    `enplanements` keeps the contract's key but holds CBS total passengers; `cargo_tonnes` replaces `cargo_lbs`."""
    out = []
    for a in cbs.get("airports") or []:
        at = loc.place(a.get("lon"), a.get("lat"))
        if at is None:
            continue
        out.append({"id": a["id"], "name": a["name"], "city": a.get("city"), "hub": a.get("hub"),
                    "enplanements": _int(a.get("enplanements")), "enplanements_prev": _int(a.get("enplanements_prev")),
                    "cargo_tonnes": _int(a.get("cargo_tonnes")), "year": cbs.get("air_year"), **at})
    out.sort(key=lambda a: -(a["enplanements"] or 0))
    return out


def _int(v):
    return None if v is None else int(round(v))


# ------------------------------------------------------------------ build


def build_doc(world, top, top_vintage, cbs, cbs_vintage, states, cities) -> dict:
    """The infrastructure.json document. `cbs` None means the CBS transport interim is not there yet."""
    grid, proj, owner = HexGrid(**world["grid"]), MapProjection(**world["projection"]), world["owner"]
    roads = build_roads(grid, proj, owner, top)
    rail = build_rail(grid, proj, owner, top)
    doc = {
        "version": 1,
        "vintage": {"roads": top_vintage, "rail": top_vintage, "ports": None, "airports": None},
        "sources": ["pdok_top250"],
        "rules": dict(RULES),
        "units": {"tons": "metric tonnes", "cargo_tonnes": "metric tonnes", "enplanements": "passengers"},
        "road_classes": ROAD_CLASSES,
        "rail_tiers": RAIL_TIERS,
        "hubs": HUBS,
        "roads": roads,
        "rail": rail,
        "ports": [],
        "airports": [],
    }
    if cbs is None:
        doc["notes"] = {"ports": NOTE_NO_CBS, "airports": NOTE_NO_CBS}
        doc["rules"]["ports"] = f"{RULES['ports']} {NOTE_NO_CBS}"
        doc["rules"]["airports"] = f"{RULES['airports']} {NOTE_NO_CBS}"
    else:
        loc = Locator(world, grid, proj, states, cities)
        doc["ports"], doc["airports"] = build_ports(loc, cbs), build_airports(loc, cbs)
        doc["vintage"]["ports"] = doc["vintage"]["airports"] = cbs_vintage
        doc["sources"].append("cbs_transport")
    return doc


def build() -> None:
    world = load_interim("_world")
    top_payload = load_interim_payload("pdok_top250")
    cbs_path = INTERIM / f"{CBS_TRANSPORT}.json"
    cbs_payload = load_interim_payload(CBS_TRANSPORT) if cbs_path.exists() else None
    states = json.loads((WEB_DATA / "states.json").read_text(encoding="utf-8")) if (WEB_DATA / "states.json").exists() else []
    cities = json.loads((WEB_DATA / "cities.json").read_text(encoding="utf-8")) if (WEB_DATA / "cities.json").exists() else []
    doc = build_doc(world, top_payload["data"], top_payload["vintage"], cbs_payload["data"] if cbs_payload else None,
                    cbs_payload["vintage"] if cbs_payload else None, states, cities)
    write_web("infrastructure.json", doc)
    owner, roads, rail = world["owner"], doc["roads"], doc["rail"]
    road_cells = {c for a, b, *_ in roads for c in (a, b) if owner[c] >= 0}
    rail_cells = {c for a, b, _ in rail for c in (a, b) if owner[c] >= 0}
    land = sum(1 for o in owner if o >= 0)
    n0 = sum(1 for r in roads if r[2] == 0)
    n1 = sum(1 for r in rail if r[2] == 0)
    print(f"    roads: {n0} motorway + {len(roads) - n0} main-road links on {len(road_cells)} of {land} land hexes; "
          f"rail: {n1} passenger/mixed + {len(rail) - n1} freight-only links on {len(rail_cells)} hexes; "
          f"{len(doc['ports'])} ports, {len(doc['airports'])} airports"
          + ("" if cbs_payload else " (cbs_transport not fetched)"))


# ------------------------------------------------------------------ check


def _hex_grid(grid_doc):
    return HexGrid(grid_doc["radius"], grid_doc["cols"], grid_doc["rows"])


def check(web_dir: Path) -> list[tuple[str, str]]:
    path = Path(web_dir) / "infrastructure.json"
    if not path.exists():
        return [("NOTE", "infrastructure.json not built (optional; run: build infrastructure --deps)")]
    out = []
    doc = json.loads(path.read_text(encoding="utf-8"))
    for k in ("version", "vintage", "sources", "road_classes", "roads", "rail", "ports", "airports"):
        if k not in doc:
            out.append(("FAIL", f"infrastructure.json lacks '{k}'"))
    if any(lv == "FAIL" for lv, _ in out):
        return out
    if doc["version"] != 1:
        out.append(("FAIL", f"infrastructure.json version {doc['version']!r} (expected 1)"))
    wpath = Path(web_dir) / "world.json"
    world = json.loads(wpath.read_text(encoding="utf-8")) if wpath.exists() else None
    if not world or "grid" not in world:
        return out + [("NOTE", "infrastructure.json: world.json unavailable, cell checks skipped")]
    grid = _hex_grid(world["grid"])
    owner = world.get("owner") or []
    n = grid.size
    county_ids = {c["geoid"] for c in world.get("counties", [])}
    cpath = Path(web_dir) / "cities.json"
    city_ids = {c["id"] for c in json.loads(cpath.read_text(encoding="utf-8"))} if cpath.exists() else None
    spath = Path(web_dir) / "sources.json"
    if spath.exists():
        src = json.loads(spath.read_text(encoding="utf-8"))
        ids = {s["id"] for s in (src.get("sources", src) if isinstance(src, dict) else src) if isinstance(s, dict)}
        miss = [s for s in doc["sources"] if s not in ids]
        if ids and miss:
            out.append(("WARN", f"infrastructure.json cites sources missing from sources.json: {miss}"))

    def bad_link(link, ncls):
        if not isinstance(link, list) or len(link) < 3:
            return "shape"
        a, b, c = link[:3]
        if not all(isinstance(v, int) for v in (a, b, c)):
            return "types"
        if not (0 <= a < b < n):
            return "order/range"
        if b not in grid.neighbours(a):
            return "not neighbours"
        if len(owner) == n and (owner[a] == -2 or owner[b] == -2):
            return "foreign land end"
        if not 0 <= c < ncls:
            return "class"
        return None

    for key, ncls in (("roads", len(doc["road_classes"])), ("rail", len(doc.get("rail_tiers") or [0, 1]))):
        links = doc[key]
        bad = [(l, why) for l in links if (why := bad_link(l, ncls))]
        pairs = [tuple(l[:2]) for l in links if isinstance(l, list)]
        dup = len(pairs) - len(set(pairs))
        stubs = [] if bad or len(owner) != n else dangling_water(links, owner)
        if bad or dup or stubs:
            out.append(("FAIL", f"infrastructure.json {key}: {len(bad)} bad links (e.g. {bad[:2]}), {dup} duplicates, "
                                f"{len(stubs)} water cells of a causeway with no land on both sides"))
        else:
            cells = {c for l in links for c in l[:2]}
            out.append(("PASS", f"infrastructure.json {key}: {len(links)} neighbour links on {len(cells)} hexes"))
    if any(not (r[3] is None or isinstance(r[3], str)) for r in doc["roads"] if len(r) > 3):
        out.append(("FAIL", "infrastructure.json roads: route name must be a string or null"))

    def check_sites(key, num_keys):
        probs = []
        for s in doc[key]:
            c = s.get("cell")
            if not isinstance(c, int) or not 0 <= c < n or (len(owner) == n and owner[c] < 0):
                probs.append(f"{s.get('id')}: cell {c!r} is not Dutch land")
                continue
            if any(s.get(k) is not None and not isinstance(s.get(k), (int, float)) for k in num_keys):
                probs.append(f"{s.get('id')}: non-numeric value")
            cx, cy = grid.center(*grid.col_row(c))
            if not all(isinstance(s.get(k), (int, float)) for k in ("x", "y")) or \
                    math.dist((cx, cy), (s["x"], s["y"])) > (SITE_RINGS + 1) * world["grid"]["radius"] * 2:
                probs.append(f"{s.get('id')}: x/y far from its cell")
            if s.get("county") is not None and county_ids and s["county"] not in county_ids:
                probs.append(f"{s.get('id')}: unknown municipality {s['county']}")
            if s.get("cbsa") is not None and city_ids is not None and s["cbsa"] not in city_ids:
                probs.append(f"{s.get('id')}: unknown city {s['cbsa']}")
        ids = [s.get("id") for s in doc[key]]
        if len(ids) != len(set(ids)):
            probs.append("duplicate ids")
        return probs

    for key, nums in (("ports", ("tons", "domestic", "foreign", "imports", "exports", "rank")),
                      ("airports", ("enplanements", "enplanements_prev", "cargo_tonnes"))):
        probs = check_sites(key, nums)
        if probs:
            out.append(("FAIL", f"infrastructure.json {key}: {len(probs)} problems, e.g. {probs[:3]}"))
        elif not doc[key]:
            note = (doc.get("notes") or {}).get(key)
            out.append(("NOTE", f"infrastructure.json {key}: none" + (f" ({note})" if note else "")))
        else:
            metro = sum(1 for s in doc[key] if s.get("cbsa"))
            out.append(("PASS", f"infrastructure.json {key}: {len(doc[key])} sites, {metro} in a mapped city"))
    if doc["airports"]:
        hubs = Counter(a.get("hub") for a in doc["airports"])
        out.append(("NOTE", "infrastructure.json airports by size class: " + ", ".join(
            f"{k or 'unclassed'} {v}" for k, v in sorted(hubs.items(), key=lambda kv: str(kv[0])))))
    size = path.stat().st_size
    if size > 300_000:
        out.append(("WARN", f"infrastructure.json is {size / 1e3:.0f} kB (eager files should stay under ~300 kB)"))
    return out
