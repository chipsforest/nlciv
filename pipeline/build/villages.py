"""Villages (dorpen): Kadaster BAG woonplaatsen outside the 56 city banner cores.

Reads the already-fetched Kadaster BAG woonplaatsen and CBS wijken from `pdok_boundaries`, plus CBS wijk
populations (`wijk_pop` in `cbs_regional`) and the 56 bannered cities in `cities.json`. For each of the 56 city
municipalities, its primary urban core woonplaats (chosen by `cities.urban_core_choice`) is excluded so a city is
never double-labelled as both a banner and a village dot; all sibling woonplaatsen in city municipalities (e.g.
Weesp, Wormerveer, Nieuw-Vennep, Hoek van Holland) and all woonplaatsen in non-city municipalities (e.g. Baarn,
Abcoude, Volendam, Giethoorn) are kept.

Each village receives an estimated priority population from CBS wijken matched by word-boundary name match (or
nearest centroid within non-city municipalities; unmatched wijken in a city municipality stay attributed to the
city's primary core so metropoles do not spill population onto neighbouring dorpen like Amsterdam Zuidoost -> Weesp).
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

from ..core.geo import MapProjection
from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, load_interim_payload, write_web
from .cities import QUALIFIER, display_name, nearest_land, urban_core_choice

REQUIRES = ["_world", "pdok_boundaries", "cbs_regional", "cities.json"]
PRODUCES = ["villages.json"]


def _name_pattern(name: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![a-z0-9]){re.escape(name.lower())}(?![a-z0-9])")


def allocate_wpl_stats(
    wpls: list[dict],
    wijken: list[dict],
    wijk_pop: dict[str, int],
    lat_ref: float,
    primary_core: str | None = None,
) -> tuple[dict[str, int], dict[str, tuple[float, float]]]:
    """Allocate CBS wijk populations and compute matched-wijk land centroids per woonplaats."""
    totals: dict[str, int] = {w["name"]: 0 for w in wpls}
    pts: dict[str, list[tuple[int, float, float]]] = {w["name"]: [] for w in wpls}
    if not wpls or not wijken or not wijk_pop:
        return totals, {}

    patterns = [(w["name"], _name_pattern(w["name"])) for w in wpls]
    cos_lat = math.cos(math.radians(lat_ref))
    single_wpl = len(wpls) == 1

    for wk in wijken:
        pop = int(wijk_pop.get(wk["code"], 0) or 0)
        if pop <= 0:
            continue
        wname = wk["name"].lower()
        matches = [name for name, pat in patterns if pat.search(wname)]
        explicit = False
        if len(matches) == 1:
            tgt = matches[0]
            explicit = True
        elif matches:
            # More specific (longer) woonplaats name wins when two overlap, e.g. "Koog aan de Zaan".
            tgt = max(matches, key=len)
            explicit = True
        elif primary_core and primary_core in totals:
            tgt = primary_core
        else:
            lo, la = wk["lon"], wk["lat"]
            tgt = min(wpls, key=lambda w: ((w["lon"] - lo) * cos_lat) ** 2 + (w["lat"] - la) ** 2)["name"]
            explicit = single_wpl
        totals[tgt] += pop
        if explicit:
            pts[tgt].append((pop, wk["lon"], wk["lat"]))

    centroids: dict[str, tuple[float, float]] = {}
    for name, lst in pts.items():
        if not lst:
            continue
        tot = sum(p for p, _, _ in lst)
        if tot > 0:
            centroids[name] = (sum(p * lo for p, lo, _ in lst) / tot, sum(p * la for p, _, la in lst) / tot)
    return totals, centroids


def estimate_wpl_populations(
    wpls: list[dict],
    wijken: list[dict],
    wijk_pop: dict[str, int],
    lat_ref: float,
    primary_core: str | None = None,
) -> dict[str, int]:
    """Allocate CBS wijk populations to a municipality's woonplaatsen without leaking city core districts."""
    return allocate_wpl_stats(wpls, wijken, wijk_pop, lat_ref, primary_core=primary_core)[0]


def _nearest_muni_land(
    grid: HexGrid, owner: list[int], county: list[int], start: int, x: float, y: float, state: int, muni_idx: int, max_rings: int = 4
) -> int:
    """Snap an offshore point to the nearest land hex, preferring its own municipality first."""
    land = nearest_land(grid, owner, max(start, 0), x, y, state, max_rings=max_rings)
    if land >= 0 and county[land] == muni_idx:
        return land
    # Check neighbours within 3 rings if any belongs to the exact municipality
    seen = {max(start, 0)}
    frontier = [max(start, 0)]
    for _ in range(max_rings):
        nxt = [n for c in frontier for n in grid.neighbours(c) if n not in seen]
        seen.update(nxt)
        hits = [n for n in nxt if owner[n] >= 0 and county[n] == muni_idx]
        if hits:
            return min(hits, key=lambda n: math.hypot(grid.center(*grid.col_row(n))[0] - x, grid.center(*grid.col_row(n))[1] - y))
        frontier = nxt
    return land


def _pull_onto_land(grid: HexGrid, x: float, y: float, land_cell: int) -> tuple[float, float]:
    """Ensure a snapped village's plotted (x, y) sits inside its assigned land hex rather than out in sea."""
    cx, cy = grid.center(*grid.col_row(land_cell))
    for t in (0.65, 0.85, 1.0):
        px = x + (cx - x) * t
        py = y + (cy - y) * t
        if grid.cell_at(px, py) == land_cell:
            return px, py
    return cx, cy


def build() -> None:
    world = load_interim("_world")
    bounds = load_interim("pdok_boundaries")
    payload = load_interim_payload("cbs_regional")
    cities_data = json.loads((WEB_DATA / "cities.json").read_text(encoding="utf-8"))

    proj = MapProjection(**world["projection"])
    grid = HexGrid(**world["grid"])
    owner, county = world["owner"], world["county"]
    state_index = {fips: i for i, fips in enumerate(world["states"])}
    muni_index = {g: i for i, g in enumerate(world["counties"])}
    munis = {m["geoid"]: m for m in bounds["municipalities"] if m["geoid"] in muni_index}

    wpls_by_gm = bounds.get("woonplaatsen") or {}
    wijken_by_gm = bounds.get("wijken") or {}
    wijk_pop = payload["data"].get("wijk_pop") or {}
    city_ids = {c["id"] for c in cities_data}

    villages: list[dict] = []
    excluded_cores = 0

    for geoid, m in munis.items():
        wpls = wpls_by_gm.get(geoid) or []
        if not wpls:
            continue
        state_idx = state_index.get(m["state_fips"], -1)
        if state_idx < 0:
            continue
        m_idx = muni_index[geoid]
        wijken = wijken_by_gm.get(geoid) or []
        is_city = geoid in city_ids

        primary_core: str | None = None
        if is_city:
            primary_core, _ = urban_core_choice(
                m["name"], wpls, wijken, wijk_pop, (m["lon"], m["lat"])
            )
            if primary_core is None and len(wpls) == 1:
                primary_core = wpls[0]["name"]

        pops, wijk_cents = allocate_wpl_stats(wpls, wijken, wijk_pop, m["lat"], primary_core=primary_core)
        muni_name = display_name(m["name"])

        for w in wpls:
            if is_city and primary_core and w["name"] == primary_core:
                excluded_cores += 1
                continue
            x, y = proj(w["lon"], w["lat"])
            cell = grid.cell_at(x, y)
            # Replace offshore/water-skewed BAG woonplaats centroids (e.g. Medemblik, Urk, Wadden) with land wijk centroids.
            wc = wijk_cents.get(w["name"])
            if (cell < 0 or owner[cell] < 0) and wc is not None:
                wx, wy = proj(*wc)
                wcell = grid.cell_at(wx, wy)
                if wcell >= 0 and owner[wcell] >= 0:
                    x, y, cell = wx, wy, wcell
            if cell < 0 or owner[cell] < 0:
                land = _nearest_muni_land(grid, owner, county, max(cell, 0), x, y, state_idx, m_idx, max_rings=4)
                if land >= 0:
                    cell = land
                    x, y = _pull_onto_land(grid, x, y, cell)
            if cell < 0 or owner[cell] < 0:
                continue
            villages.append(
                {
                    "name": w["name"],
                    "muni": muni_name,
                    "gm": geoid,
                    "state": state_idx,
                    "x": round(x, 1),
                    "y": round(y, 1),
                    "cell": cell,
                    "pop": pops.get(w["name"], 0),
                    "city": geoid if is_city else None,
                }
            )

    villages.sort(key=lambda v: (-v["pop"], v["name"]))
    out = {
        "villages": villages,
        "count": len(villages),
        "excluded_cores": excluded_cores,
    }
    write_web("villages.json", out)
    print(f"villages.json: {len(villages)} dorpen ({excluded_cores} city cores excluded)")


def check(web_dir: Path) -> list[tuple[str, str]]:
    """Validate web/data/villages.json when present."""
    path = web_dir / "villages.json"
    if not path.exists():
        return [("NOTE", "villages.json not built yet")]
    data = json.loads(path.read_text(encoding="utf-8"))
    villages = data.get("villages")
    if not isinstance(villages, list) or len(villages) < 2000:
        return [("FAIL", f"villages.json: expected >=2000 villages, got {len(villages or [])}")]

    cities_path = web_dir / "cities.json"
    city_names = set()
    if cities_path.exists():
        cities_data = json.loads(cities_path.read_text(encoding="utf-8"))
        city_names = {(c["id"], c["name"].lower()) for c in cities_data}

    dups = [
        f"{v['name']} ({v['gm']})"
        for v in villages
        if v.get("city") and (v["city"], str(v.get("name", "")).lower()) in city_names
    ]
    if dups:
        return [("FAIL", f"villages.json duplicates city core names: {', '.join(dups[:5])}")]

    bad = [
        v for v in villages
        if not v.get("name")
        or not v.get("muni")
        or not isinstance(v.get("state"), int)
        or not (0 <= v["state"] < 12)
        or not (math.isfinite(v.get("x", math.nan)) and math.isfinite(v.get("y", math.nan)))
        or not isinstance(v.get("pop"), int)
        or v["pop"] < 0
    ]
    if bad:
        return [("FAIL", f"villages.json has {len(bad)} malformed entries (first: {bad[0]})")]
    return [("PASS", f"villages.json: {len(villages)} dorpen valid ({data.get('excluded_cores')} city cores excluded)")]
