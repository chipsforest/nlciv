"""States = the 12 Dutch provinces: the same economic profile as a city (CBS regional key figures), ranks, and a
label anchor. The schema keeps the upstream key name "states"; the app labels them provinces.

Also land-cover shares over the province's hexes and, when resources.json has been built, the MW of the power
plants mapped there (only the sites above each type's threshold, so not the province's total capacity). resources.json
is optional: without it `energy` is null.

Figures come from cbs_regional through profile.py: population, growth, Food (agricultural land) and the average home
value are real; the other yields, income, jobs and GDP need tables that are not loaded and stay null (never 0).

Ranks are among the 12 provinces (1 = largest). The label anchor is the province's
"pole of inaccessibility" on the hex map (the hex farthest from the border, by hex
steps, or one nearly as deep that fits a bigger name), turned along the province's long axis
when that helps, and sized to fit the run of the province's own hexes through the anchor.
`size` assumes ~0.6 em per character; for a small province the minimum (0.56 hex radii)
can exceed the province, so the frontend should still clamp or hide those labels.
"""

from __future__ import annotations

import json
import math
from collections import deque

from ..core.hexgrid import HexGrid
from ..core.paths import INTERIM, WEB_DATA
from ..core.store import load_interim, write_web
from .profile import YIELD_KEYS, Regional

# resources.json is optional (rebuild states after resources to populate energy).
# cbs_economy is included in REQUIRES when present so GDP and jobs stay fresh.
CBS_ECONOMY = "cbs_economy"
REQUIRES = ["_world", "pdok_boundaries", "cbs_regional"] + (
    [CBS_ECONOMY] if (INTERIM / f"{CBS_ECONOMY}.json").exists() else []
)
PRODUCES = ["states.json"]

# Suggested font height range as multiples of the hex radius (the US version used 14 and 110 km on 25 km hexes).
MIN_LABEL_HEX, MAX_LABEL_HEX = 0.56, 4.4


def label_anchor(grid: HexGrid, owner: list[int], s: int, name: str) -> dict | None:
    """{x, y, angle, size} for state index `s`, or None if it owns no hex (e.g. DC).

    angle: degrees, clockwise on screen (y down), in (-90, 90]. size: suggested font height in map km.
    """
    cells = [i for i, o in enumerate(owner) if o == s]
    if not cells:
        return None
    # Multi-source BFS from the border hexes inward.
    dist = {}
    queue = deque()
    for c in cells:
        nb = grid.neighbours(c)
        if len(nb) < 6 or any(owner[n] != s for n in nb):
            dist[c] = 0
            queue.append(c)
    while queue:
        c = queue.popleft()
        for n in grid.neighbours(c):
            if owner[n] == s and n not in dist:
                dist[n] = dist[c] + 1
                queue.append(n)
    pts = {c: grid.center(*grid.col_row(c)) for c in cells}
    mx = sum(p[0] for p in pts.values()) / len(cells)
    my = sum(p[1] for p in pts.values()) / len(cells)

    # Principal axis of the hex centres. Labels stay horizontal unless tilting them
    # along a clearly elongated state (at most 45°) allows a much bigger name.
    sxx = sum((p[0] - mx) ** 2 for p in pts.values())
    syy = sum((p[1] - my) ** 2 for p in pts.values())
    sxy = sum((p[0] - mx) * (p[1] - my) for p in pts.values())
    theta = 0.5 * math.atan2(2 * sxy, sxx - syy)  # (-90°, 90°], clockwise on screen
    angles = [0.0] + ([theta] if 1 <= abs(math.degrees(theta)) <= 45 else [])
    step = grid.radius / 4

    def reach(x: float, y: float, ux: float, uy: float) -> float:
        """Distance (km) from (x, y) along (ux, uy) before leaving the state's hexes."""
        t = 0.0
        while True:
            c = grid.cell_at(x + (t + step) * ux, y + (t + step) * uy)
            if c < 0 or owner[c] != s:
                return t + step / 2
            t += step

    def fit(c: int, t: float) -> float:
        """Font height (km) for a label centred on hex c at angle t: ~0.6 em per character
        over 90% of the local run through c, and no taller than 80% of the local breadth.
        The run is then re-measured along the label's top and bottom edges (twice), so the
        whole box, not just its centre line, stays inside the state."""
        (x, y), ux, uy = pts[c], math.cos(t), math.sin(t)
        across = 2 * min(reach(x, y, -uy, ux), reach(x, y, uy, -ux))
        h, offsets = 0.8 * across, [0.0]
        for _ in range(3):
            along = min(
                2 * min(reach(x - o * uy, y + o * ux, ux, uy), reach(x - o * uy, y + o * ux, -ux, -uy))
                for o in offsets
            )
            h = min(h, 0.9 * along / (0.6 * max(len(name), 4)))
            offsets = [0.0, h / 2, -h / 2]
        return h

    # Candidates: the pole of inaccessibility and hexes nearly as deep; pick the one (and angle)
    # that fits the biggest label, a tilted label only if it is 25% bigger than a flat one.
    far = max(dist.values())
    best = None
    for c in cells:
        if dist[c] < far - 1:
            continue
        for t in angles:
            size = fit(c, t) / (1.25 if t else 1.0)
            score = (round(size), -math.hypot(pts[c][0] - mx, pts[c][1] - my))
            if best is None or score > best[0]:
                best = (score, c, t, size * (1.25 if t else 1.0))
    _, pole, angle, size = best
    px, py = pts[pole]
    return {
        "x": round(px, 1),
        "y": round(py, 1),
        "angle": round(math.degrees(angle), 1),
        "size": round(max(MIN_LABEL_HEX * grid.radius, min(MAX_LABEL_HEX * grid.radius, size)), 1),
    }


PCT_KEYS = ["forest", "crop", "pasture", "grass", "shrub", "wetland", "developed"]
ENERGY_NOTE = ("Only the power plants and wind/solar clusters mapped as resources, each above its type's "
               "size threshold, are counted: this is not the province's total generating capacity.")


def land_shares(world: dict, s: int) -> dict | None:
    """Mean world `pct` (0..100) over the province's cells with land-cover samples, as 0..1 fractions."""
    pct, cover, owner = world.get("pct"), world.get("cover"), world["owner"]
    if not pct or not cover:
        return None
    cells = [i for i, o in enumerate(owner) if o == s and cover[i]]
    if not cells:
        return None
    return {k: round(sum(pct[k][i] for i in cells) / len(cells) / 100, 3) for k in PCT_KEYS}


def energy_by_state() -> dict[str, dict] | None:
    """abbr → {unit, total, by_type, sites, note} summed from resources.json items of every MW type
    (states without a mapped site get zeros under "", the default row); None if resources.json is not built."""
    path = WEB_DATA / "resources.json"
    if not path.exists():
        return None
    res = json.loads(path.read_text())
    mw_types = [t["id"] for t in res["types"] if t["unit"] == "MW"]
    mw: dict[str, dict] = {}
    sites: dict[str, dict] = {}
    for it in res["items"]:
        if it["type"] in mw_types and it.get("state"):
            mw.setdefault(it["state"], dict.fromkeys(mw_types, 0))[it["type"]] += it["value"] or 0
            sites.setdefault(it["state"], dict.fromkeys(mw_types, 0))[it["type"]] += 1
    out = {}
    for abbr in ["", *mw]:
        by_type = {k: round(v) for k, v in mw.get(abbr, dict.fromkeys(mw_types, 0)).items()}
        out[abbr] = {"unit": "MW", "total": sum(by_type.values()), "by_type": by_type,
                     "sites": sites.get(abbr, dict.fromkeys(mw_types, 0)), "note": ENERGY_NOTE}
    return out


def build() -> None:
    world = load_interim("_world")
    bounds = load_interim("pdok_boundaries")
    econ_path = INTERIM / f"{CBS_ECONOMY}.json"
    econ_data = load_interim(CBS_ECONOMY) if econ_path.exists() else None
    reg = Regional(load_interim("cbs_regional"), econ=econ_data)
    grid = HexGrid(**world["grid"])
    owner = world["owner"]
    names = {p["fips"]: p for p in bounds["provinces"]}

    energy = energy_by_state()
    if energy is None:
        print("    resources.json not built yet: energy left null")
    states = []
    for i, fips in enumerate(world["states"]):
        meta = names.get(fips, {"abbr": None, "name": fips})
        econ = reg.economy(fips)
        states.append(
            {
                "fips": fips,
                "abbr": meta["abbr"],
                "name": meta["name"],
                **econ,
                "ranks": {},
                "label": label_anchor(grid, owner, i, meta["name"]),
                "land": land_shares(world, i),
                "energy": dict(energy.get(meta["abbr"]) or energy[""]) if energy is not None else None,
            }
        )
    for key in YIELD_KEYS:
        ranked = sorted((s for s in states if s["yields"][key] is not None), key=lambda s: -s["yields"][key])
        for r, s in enumerate(ranked, 1):
            s["ranks"][key] = r
        for s in states:
            s["ranks"].setdefault(key, None)
    write_web("states.json", states)
    no_label = [s["abbr"] for s in states if not s["label"]]
    no_growth = [s["abbr"] for s in states if s["growth"] is None]
    print(f"    {len(states)} provinces" + (f"; no hexes (no label anchor): {', '.join(no_label)}" if no_label else "")
          + (f"; no growth: {', '.join(no_growth)}" if no_growth else ""))
