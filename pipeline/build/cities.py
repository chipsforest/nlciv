"""Cities = Dutch municipalities chosen by a published population rule, placed on their own hex.

The rule (CITY_RULE, also written into nation.json "cities"): every municipality with at least MIN_POPULATION
inhabitants on 1 January of the latest CBS year, plus, for any province that has none, its most populous
municipality. Nothing is picked by opinion. The unit is the municipality (gemeente) as CBS publishes it, so
"Amsterdam" means the whole municipality, not the urban region.

Each city keeps the position of its municipality's CBS/PDOK label point (x, y) and gets one land hex for its banner:
the hex under that point, or the nearest free land hex of the same province (and municipality when possible).
For the City view it also gets a hex footprint (cells where most of the 7 municipality samples of `_world` are the
municipality), its yearly population series, ranks among all cities and its 5 nearest peers by population (see
docs/DATA_CONTRACTS.md).

All figures come from cbs_regional (see profile.py). Yields, income, jobs and GDP that need tables which are not
loaded stay null. This module also writes nation.json (the top-bar totals: the national row of the same CBS table).
"""

from __future__ import annotations

import math
import re
from pathlib import Path

from ..core.geo import MapProjection
from ..core.hexgrid import HexGrid
from ..core.paths import INTERIM
from ..core.store import load_interim, load_interim_payload, write_web
from .profile import ECON_CAVEAT, ECON_YIELDS, INDUSTRY_LABELS, NATION, YIELD_CAVEAT, YIELD_KEYS, YIELDS, Regional

CBS_ECONOMY = "cbs_economy"
REQUIRES = ["_world", "pdok_boundaries", "cbs_regional"] + (
    [CBS_ECONOMY] if (INTERIM / f"{CBS_ECONOMY}.json").exists() else []
)
PRODUCES = ["cities.json", "nation.json"]

MIN_POPULATION = 75_000
CAPITAL = "GM0363"  # Amsterdam: the capital by the Dutch constitution (the government sits in The Hague)
DISPLAY_NAME = {"'s-Gravenhage": "Den Haag"}  # the municipality's own name for itself; CBS lists the official form
QUALIFIER = re.compile(r"\s*\([^)]*\)$")  # CBS disambiguators: "Hengelo (O.)", "Middelburg (Z.)", "Rijswijk (ZH.)"

CITY_RULE = (
    f"A city is a municipality (gemeente) with at least {MIN_POPULATION:,} inhabitants on 1 January of the latest CBS "
    "year (table 70072ned), plus the most populous municipality of any province that would otherwise have none. "
    "The city is the whole municipality, not the urban region. Yields, income, jobs and GDP that need CBS tables "
    "which are not loaded (regional accounts, jobs by industry, income) are null, not 0."
)

FOOTPRINT_MAJORITY = 4  # of a cell's 7 municipality samples
PEERS = 5
RANK_KEYS = ["population", "gdp", "gdp_per_capita", "growth"] + YIELD_KEYS


def display_name(official: str) -> str:
    name = QUALIFIER.sub("", official)
    return DISPLAY_NAME.get(name, name)


def urban_core_choice(
    muni_name: str,
    wpls: list[dict],
    wijken: list[dict],
    wijk_pop: dict[str, int],
    fallback: tuple[float, float],
) -> tuple[str | None, tuple[float, float]]:
    """(primary_woonplaats, (lon, lat)) of the municipality's primary urban core (`woonplaats`), weighted by populated CBS `wijken`.

    Matches `woonplaats` sharing the municipality name first (else the most populous `woonplaats`), then takes the
    population-weighted centroid of its assigned `wijken` so merged or coastal municipalities anchor on their true
    urban core rather than Annexed rural wings or water.
    """
    if not wpls or not wijken or not wijk_pop:
        return None, fallback
    by_wpl: dict[str, list[tuple[int, float, float]]] = {w["name"]: [] for w in wpls}
    cos_lat = math.cos(math.radians(fallback[1]))
    for wk in wijken:
        pop = wijk_pop.get(wk["code"], 0)
        if pop <= 0:
            continue
        wname = wk["name"].lower()
        matches = [w["name"] for w in wpls if w["name"].lower() in wname]
        if len(matches) == 1:
            tgt = matches[0]
        else:
            lo, la = wk["lon"], wk["lat"]
            tgt = min(wpls, key=lambda w: ((w["lon"] - lo) * cos_lat) ** 2 + (w["lat"] - la) ** 2)["name"]
        by_wpl[tgt].append((pop, wk["lon"], wk["lat"]))

    dname = display_name(muni_name).lower()
    raw_name = QUALIFIER.sub("", muni_name).lower()
    aliases = {dname, raw_name}
    if dname == "den haag":
        aliases.add("'s-gravenhage")
    chosen = next((w["name"] for w in wpls if w["name"].lower() in aliases and by_wpl[w["name"]]), None)
    if chosen is None:
        populated = [wn for wn, pts in by_wpl.items() if pts]
        if not populated:
            return None, fallback
        chosen = max(populated, key=lambda wn: sum(p for p, _, _ in by_wpl[wn]))

    pts = by_wpl[chosen]
    tot = sum(p for p, _, _ in pts)
    return chosen, (round(sum(p * lo for p, lo, _ in pts) / tot, 5), round(sum(p * la for p, _, la in pts) / tot, 5))


def urban_core_coords(
    muni_name: str,
    wpls: list[dict],
    wijken: list[dict],
    wijk_pop: dict[str, int],
    fallback: tuple[float, float],
) -> tuple[float, float]:
    """(lon, lat) of the municipality's primary urban core (`woonplaats`), weighted by populated CBS `wijken`."""
    return urban_core_choice(muni_name, wpls, wijken, wijk_pop, fallback)[1]


def select_cities(pops: dict[str, int], province_of: dict[str, str], provinces: list[str]) -> dict[str, str]:
    """geoid → why it is a city, for the municipalities in `pops` (geoid → inhabitants).

    Rule 1: at least MIN_POPULATION. Rule 2: a province with no such municipality gets its most populous one.
    """
    chosen = {g: f"population >= {MIN_POPULATION:,}" for g, p in pops.items() if p and p >= MIN_POPULATION}
    have = {province_of[g] for g in chosen}
    for prov in provinces:
        if prov in have:
            continue
        top = max((g for g in pops if province_of.get(g) == prov and pops[g]), key=lambda g: (pops[g], g), default=None)
        if top:
            chosen[top] = "largest municipality of a province with none above the threshold"
    return chosen


def ring_search(grid: HexGrid, start: int, max_rings: int):
    """Yield (ring, cell) for every cell within `max_rings` steps of `start`, nearest rings first."""
    seen = {start}
    frontier = [start]
    yield 0, start
    for ring in range(1, max_rings + 1):
        nxt = []
        for c in frontier:
            for n in grid.neighbours(c):
                if n not in seen:
                    seen.add(n)
                    nxt.append(n)
                    yield ring, n
        frontier = nxt


def nearest_land(grid: HexGrid, owner: list[int], cell: int, x: float, y: float, state: int, max_rings=8):
    """Nearest land cell (owner >= 0) to (x, y), preferring `state`: the first ring with land, plus one more.
    Shared with counties.py and lenses.py, which place their own points on the map."""
    found_ring = None
    best = None
    for ring, c in ring_search(grid, cell, max_rings):
        if found_ring is not None and ring > found_ring + 1:
            break
        if owner[c] < 0:
            continue
        found_ring = ring if found_ring is None else found_ring
        cx, cy = grid.center(*grid.col_row(c))
        score = (owner[c] != state, math.hypot(cx - x, cy - y))
        if best is None or score < best[0]:
            best = (score, c)
    return best[1] if best else -1


def place(grid: HexGrid, owner, county, taken: set, cell: int, x: float, y: float, state: int, muni: int, max_rings=6):
    """The banner cell for a city at (x, y): a free land cell, the first ring that has one plus one more ring,
    preferring the city's province, then its own municipality, then the nearest centre. None if there is none."""
    found = None
    best = None
    for ring, c in ring_search(grid, max(cell, 0), max_rings):
        if found is not None and ring > found + 1:
            break
        if owner[c] < 0 or c in taken:
            continue
        found = ring if found is None else found
        cx, cy = grid.center(*grid.col_row(c))
        score = (owner[c] != state, county[c] != muni, math.hypot(cx - x, cy - y))
        if best is None or score < best[0]:
            best = (score, c)
    return best[1] if best else None


def footprints(world: dict, members: dict[str, list[str]]) -> dict[str, set[int]]:
    """City id → land cells where at least FOOTPRINT_MAJORITY of the 7 municipality samples are member municipalities."""
    id_of = {g: code for code, geoids in members.items() for g in geoids}
    by_index = [id_of.get(g) for g in world["counties"]]
    out: dict[str, set[int]] = {}
    for cell, s in enumerate(world["county_samples"]):
        if not s or world["owner"][cell] < 0:
            continue
        votes: dict[str, int] = {}
        for k in s:
            code = by_index[k] if k >= 0 else None
            if code:
                votes[code] = votes.get(code, 0) + 1
        for code, n in votes.items():
            if n >= FOOTPRINT_MAJORITY:
                out.setdefault(code, set()).add(cell)
    return out


def add_ranks(cities: list[dict]) -> None:
    """ranks: 1 = highest among all cities, null where the value is null (cities are sorted by population,
    so ties keep population order). peers: the PEERS cities closest in population (by ratio)."""
    def value(c, key):
        if key == "gdp_per_capita":
            return c["gdp"] / c["population"] if c.get("gdp") is not None and c.get("population") else None
        if key in ("population", "gdp", "growth"):
            return c.get(key)
        return c["yields"].get(key)

    for c in cities:
        c["ranks"] = {}
    for key in RANK_KEYS:
        have = [c for c in cities if value(c, key) is not None]
        have.sort(key=lambda c: -value(c, key))  # stable: ties stay in population order
        for r, c in enumerate(have, 1):
            c["ranks"][key] = r
        for c in cities:
            c["ranks"].setdefault(key, None)
    for i, c in enumerate(cities):
        lp = math.log(c["population"])
        near = sorted((abs(math.log(o["population"]) - lp), j) for j, o in enumerate(cities) if j != i)
        c["peers"] = [cities[j]["id"] for _, j in near[:PEERS]]


def yield_definitions(has_econ: bool = False) -> list[dict]:
    """YIELDS as written to nation.json."""
    if has_econ:
        return [dict(y) for y in ECON_YIELDS]
    return [{k: v for k, v in y.items() if k != "industries"} for y in YIELDS]


def build() -> None:
    world = load_interim("_world")
    bounds = load_interim("pdok_boundaries")
    payload = load_interim_payload("cbs_regional")
    econ_path = INTERIM / f"{CBS_ECONOMY}.json"
    econ_payload = load_interim_payload(CBS_ECONOMY) if econ_path.exists() else None
    econ_data = econ_payload["data"] if econ_payload else None
    proj = MapProjection(**world["projection"])
    grid = HexGrid(**world["grid"])
    owner, county = world["owner"], world["county"]

    state_index = {fips: i for i, fips in enumerate(world["states"])}
    muni_index = {g: i for i, g in enumerate(world["counties"])}
    munis = {m["geoid"]: m for m in bounds["municipalities"] if m["geoid"] in muni_index}
    provinces = {p["fips"]: p for p in bounds["provinces"]}
    wpls_by_gm = bounds.get("woonplaatsen") or {}
    wijken_by_gm = bounds.get("wijken") or {}
    wijk_pop = payload["data"].get("wijk_pop") or {}
    province_of = {g: m["state_fips"] for g, m in munis.items()}
    corop_of = {g: m["corop"] for g, m in munis.items() if m.get("corop")}
    reg = Regional(payload["data"], econ=econ_data, corop_of=corop_of)
    pops = {g: reg.population(g) for g in munis}
    chosen = select_cities(pops, province_of, list(world["states"]))

    cities = []
    no_growth: dict[str, list[str]] = {}
    for geoid, why in chosen.items():
        m = munis[geoid]
        prov = provinces[m["state_fips"]]
        lon, lat = urban_core_coords(
            m["name"], wpls_by_gm.get(geoid) or [], wijken_by_gm.get(geoid) or [], wijk_pop, (m["lon"], m["lat"])
        )
        x, y = proj(lon, lat)
        g, reason = reg.growth(geoid)
        name = display_name(m["name"])
        if reason:
            no_growth.setdefault(reason, []).append(name)
        cities.append(
            {
                "id": geoid,
                "name": name,
                "full": f"{m['name']}, {prov['name']}",
                "states": [prov["abbr"]],
                "province": prov["fips"],
                "metro": True,
                "capital": geoid == CAPITAL,
                "selected_by": why,
                "x": round(x, 1),
                "y": round(y, 1),
                "cell": grid.cell_at(x, y),
                **reg.economy(geoid),
                "counties": [geoid],
                "pop_series": reg.pop_series(geoid),
            }
        )
    cities.sort(key=lambda c: (-c["population"], c["name"]))

    # Banner cells: on land, one city per cell where possible (bigger cities choose first).
    taken: set[int] = set()
    snapped, moved, shared = [], [], []
    for c in cities:
        state, muni = state_index[c["province"]], muni_index[c["id"]]
        start = c["cell"]
        cell = place(grid, owner, county, taken, start, c["x"], c["y"], state, muni)
        if cell is None:  # every land cell within reach is taken: share the nearest one
            cell = place(grid, owner, county, set(), start, c["x"], c["y"], state, muni)
            shared.append(c["name"])
        if start < 0 or owner[start] < 0:
            snapped.append(c["name"])
        elif cell != start:
            moved.append(c["name"])
        taken.add(cell)
        c["cell"] = cell

    feet = footprints(world, {c["id"]: c["counties"] for c in cities})
    own_only = []
    for c in cities:
        cells = feet.get(c["id"], set())
        if c["cell"] not in cells:
            if not cells:
                own_only.append(c["name"])
            cells = cells | {c["cell"]}
        c["footprint"] = sorted(cells)
    add_ranks(cities)

    print(f"    {len(cities)} cities of {len(munis)} municipalities ({MIN_POPULATION:,}+ inhabitants, plus the "
          f"largest of each province without one)")
    for label, items in (
        ("snapped from water/foreign cells onto land", snapped),
        ("moved to a neighbouring cell", moved),
        ("still sharing a cell", shared),
        ("with a one-hex footprint (no cell with a municipality-sample majority)", own_only),
        *((f"without growth: {why}", names) for why, names in sorted(no_growth.items())),
    ):
        if items:
            print(f"    {len(items)} {label}: {', '.join(items[:8])}{' …' if len(items) > 8 else ''}")

    nation = reg.economy(NATION)
    by_rule: dict[str, int] = {}
    for c in cities:
        by_rule[c["selected_by"]] = by_rule.get(c["selected_by"], 0) + 1
    has_econ = econ_data is not None
    write_web("cities.json", cities)
    write_web(
        "nation.json",
        {
            "vintage": payload.get("vintage") or f"CBS StatLine ({reg.end})",
            "year": reg.end,
            "gdp_vintage": econ_payload.get("vintage") if econ_payload else None,
            "nation": nation,
            "yields": yield_definitions(has_econ=has_econ),
            "industries": dict(INDUSTRY_LABELS) if has_econ else {},
            "gdp_industries": dict(INDUSTRY_LABELS) if has_econ else {},
            "cities": {
                "rule": CITY_RULE,
                "min_population": MIN_POPULATION,
                "population_year": reg.end,
                "count": len(cities),
                "by_rule": by_rule,
                "capital": CAPITAL,
            },
            "caveats": [ECON_CAVEAT if has_econ else YIELD_CAVEAT],
        },
    )


# ---------------------------------------------------------------- builder check (run by `pipeline check`)


def check(web_dir: Path) -> list[tuple[str, str]]:
    """Dutch-specific checks of cities.json: ids, the selection rule, one city per province, nulls instead of 0."""
    import json

    out: list[tuple[str, str]] = []
    cp, wp, np_ = Path(web_dir) / "cities.json", Path(web_dir) / "world.json", Path(web_dir) / "nation.json"
    if not cp.exists():
        return [("NOTE", "cities.json missing: not checked")]
    cities = json.loads(cp.read_text())
    if not isinstance(cities, list) or not cities:
        return [("FAIL", "cities.json: expected a non-empty list")]
    if not any(isinstance(c, dict) and re.fullmatch(r"GM\d{4}", str(c.get("id"))) for c in cities):
        return [("NOTE", "cities.json does not hold Dutch municipalities: Dutch city checks skipped")]
    nation = json.loads(np_.read_text()) if np_.exists() else {}
    bad = [c.get("id") for c in cities if not (isinstance(c.get("id"), str) and re.fullmatch(r"GM\d{4}", c["id"]))]
    out.append(("FAIL", f"ids are not GMxxxx municipality codes: {bad[:5]}") if bad else ("PASS", "all city ids are GMxxxx municipality codes"))
    rule = nation.get("cities") if isinstance(nation, dict) else None
    if not isinstance(rule, dict) or not isinstance(rule.get("rule"), str):
        out.append(("FAIL", "nation.json cities: the selection rule is missing"))
    else:
        threshold = rule.get("min_population")
        small = [c["name"] for c in cities if c["population"] < threshold and not c.get("selected_by", "").startswith("largest")]
        out.append(("FAIL", f"cities below {threshold} without a province exception: {small[:5]}") if small
                   else ("PASS", f"every city is >= {threshold:,} inhabitants or the largest of its province"))
        extra = [c["name"] for c in cities if c.get("selected_by", "").startswith("largest") and c["population"] >= threshold]
        if extra:
            out.append(("FAIL", f"province exception used for a city above the threshold: {extra[:5]}"))
    if wp.exists():
        provs = [s["abbr"] for s in json.loads(wp.read_text()).get("states", [])]
        missing = [p for p in provs if not any(p in c.get("states", []) for c in cities)]
        out.append(("FAIL", f"provinces without a city: {missing}") if missing else ("PASS", f"every one of the {len(provs)} provinces has a city"))
    zero = _zero_yields(cities)
    food_unit = next((y.get("unit") for y in (nation.get("yields") or []) if y.get("key") == "food"), None) if isinstance(nation, dict) else None
    if zero and not (food_unit == "workers" and set(zero) == {"food"}):
        out.append(("WARN", f"yields exactly 0 (a stand-in for unknown?): {zero}"))
    elif zero:
        out.append(("NOTE", f"cities with 0 published employee jobs in agriculture (< 50 jobs rounded to 0): {zero['food']}"))
    filled = {k: sum(1 for c in cities if c["yields"].get(k) is not None) for k in YIELD_KEYS}
    out.append(("NOTE", f"cities with a yield value (of {len(cities)}): {filled}"))
    return out


def _zero_yields(rows: list[dict]) -> dict[str, int]:
    out: dict[str, int] = {}
    for r in rows:
        for k, v in (r.get("yields") or {}).items():
            if v == 0:
                out[k] = out.get(k, 0) + 1
    return out
