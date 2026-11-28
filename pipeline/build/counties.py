"""Counties: one row per municipality (gemeente) on the map for the Explorer table (column-oriented).

The data schema keeps the US name: `counties.json` holds the 342 Dutch municipalities, in world.json `counties` order.
The columns are the municipal figures behind the lenses (`lenses.Figures`: CBS table 70072ned, the same formulas, so a
table cell and the lens of a one-municipality hex agree), plus land area and density, the land-cover shares of `_world`
averaged over the municipality's hex samples, the cities.json id of the municipality if it is a city, and a
representative hex.

Only columns that can be filled from data on disk are written. Income, education, jobs, GDP, religion, health and
hazards are not loaded, so they have no column (nothing is written as 0 or as an empty stand-in). A figure CBS does
not publish for a municipality is null.
"""

from __future__ import annotations

import json
from collections import Counter

from ..core.geo import MapProjection
from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, load_interim_payload, write_web
from .cities import DISPLAY_NAME, nearest_land
from .lenses import Figures
from .profile import Regional

REQUIRES = ["_world", "pdok_boundaries", "cbs_regional", "cities.json"]
PRODUCES = ["counties.json"]

LAND = {  # output key → (world pct key, label, description)
    "forest": ("forest", "Forest", "Share of the municipality's land in a Kadaster TOP250NL forest ('bos') polygon"),
    "crop": ("crop", "Farmland & grass", "Share of the municipality's land that is neither forest, sand nor 'other terrain' in TOP250NL and is not in a "
             "built-up square: the leftover, mostly farmland and grassland but also anything else the map data does not show"),
    "shrub": ("shrub", "Sand & dunes", "Share of the municipality's land in a TOP250NL sand ('zand') polygon (beaches, dunes, drift sands)"),
    "developed": ("developed", "Built-up (proxy)", "Share of the municipality's land in 1 km squares with at least 2.5 km of TOP250NL road and "
                  "railway per km²: a proxy for built-up land, not a land-use map"),
}
LAND_NOTE = (", averaged over the hex samples that fall in the municipality (each hex's share counted once per sample). "
             "Null for a municipality that no sample hits.")


def _field(key, label, fmt, unit, higher_is, source, description):
    return {"key": key, "label": label, "format": fmt, "unit": unit, "higher_is": higher_is,
            "source": source, "description": description}


def fields(figs: Figures) -> list[dict]:
    """The column definitions, in column order. Descriptions name the CBS year of each figure."""
    y, reg = figs.year, figs.reg
    jan = lambda year: f"1 January {year}"  # noqa: E731
    cbs = "cbs_regional"
    origin = ("CBS publishes three origin groups ('Nederland', 'Europa (exclusief Nederland)', 'Buiten Europa') that add up to the "
              "total population; the grouping rule is CBS's. Not nationality or citizenship. Only published from 2022.")
    tenure = f"CBS year {y['tenure']} (the latest with a figure), % of homes."
    out = [
        _field("geoid", "Code", "text", None, "neutral", "pdok_boundaries", "CBS municipality code (GMxxxx)."),
        _field("name", "Municipality", "text", None, "neutral", "pdok_boundaries", "Municipality name as published by CBS / PDOK (2025 borders)."),
        _field("state", "Province", "text", None, "neutral", "pdok_boundaries", "Two-letter province abbreviation (as in states.json)."),
        _field("population", "Population", "int", "people", "neutral", cbs, f"Residents on {jan(y['pop'])} (CBS 70072ned, total population)."),
        _field("land_km2", "Land area", "km2", "km²", "neutral", cbs, f"Land area in km² (CBS 70072ned 'Land', {y['pop']})."),
        _field("density", "Density", "float", "people / km²", "neutral", cbs, "Residents per km² of land: population ÷ land area."),
    ]
    if reg.base is not None:
        out.append(_field("growth", "Population change", "float", "% change", "neutral", cbs,
                          f"Change in residents from {jan(reg.base)} to {jan(reg.end)}, in percent. Null where the municipality's "
                          f"borders changed or it was formed since {reg.base}."))
    out += [
        _field("age_old", "Aged 65 and over", "pct", "share of residents", "neutral", cbs,
               f"Residents aged 65 or older ('65 tot 80 jaar' and '80 jaar of ouder') ÷ all residents, {jan(y['pop'])}."),
        _field("age_young", "Under 15", "pct", "share of residents", "neutral", cbs,
               f"Residents aged 0 to under 15 ÷ all residents, {jan(y['pop'])}."),
    ]
    if y["origin"] is not None:
        out += [
            _field("origin_out", "Origin outside Europe", "pct", "share of residents", "neutral", cbs,
                   f"Residents in the CBS origin group 'Buiten Europa' ÷ all residents, {jan(y['origin'])}. " + origin),
            _field("origin_eu", "Origin elsewhere in Europe", "pct", "share of residents", "neutral", cbs,
                   f"Residents in the CBS origin group 'Europa (exclusief Nederland)' ÷ all residents, {jan(y['origin'])}. " + origin),
            _field("origin_nl", "Origin Netherlands", "pct", "share of residents", "neutral", cbs,
                   f"Residents in the CBS origin group 'Nederland' ÷ all residents, {jan(y['origin'])}. " + origin),
        ]
    if y["home"] is not None:
        out.append(_field("home_value", "Home value", "usd", "average WOZ value of homes, €", "neutral", cbs,
                          f"Average WOZ value of homes (CBS year {y['home']}; the table gives thousands of euros). A municipal tax "
                          "valuation, not a sale price."))
    if y["tenure"] is not None:
        out += [
            _field("homeownership", "Owner-occupied", "pct", "share of homes", "neutral", cbs, "Homes CBS counts as owner-occupied ('Koopwoningen'). " + tenure),
            _field("rental", "Rented homes", "pct", "share of homes", "neutral", cbs, "Homes CBS counts as rented ('Huurwoningen totaal'), "
                   "including homes owned by housing corporations. " + tenure),
            _field("corporation", "Housing-corporation homes", "pct", "share of homes", "neutral", cbs,
                   "Homes owned by a housing corporation ('In bezit woningcorporatie'), a part of the rented homes. " + tenure),
        ]
    if y["agri"] is not None:
        out.append(_field("agri", "Agricultural land", "pct", "share of land", "neutral", cbs,
                          f"Agricultural land ('Agrarisch terrein', ha, CBS land use {y['agri']}) ÷ land area. Null where the "
                          f"municipality's borders changed since {y['agri']}."))
    for key, (_, label, desc) in LAND.items():
        out.append(_field(key, label, "pct", "share of land", "neutral", "pdok_top250", desc + LAND_NOTE))
    out.append(_field("cbsa", "City", "text", None, "neutral", "cities.json",
                      "cities.json id of the city this municipality is (a city is a whole municipality chosen by a population "
                      "rule); null if it is not one."))
    out.append(_field("cell", "Map hex", "int", None, "neutral", "pdok_boundaries",
                      "A representative land hex: the one nearest the municipality's centre point (in its own province where "
                      "possible). Lets a municipality smaller than a hex still be found on the map."))
    return out


def values(code: str, key_fns: dict) -> dict:
    """One municipality's figure per column that comes from `Figures`, rounded as in the file (None if unknown)."""
    out = {}
    for key, (fn, digits) in key_fns.items():
        v = fn(code)
        out[key] = None if v is None else round(v, digits)
    return out


def figure_columns(figs: Figures) -> dict:
    """Column key → (Figures method, decimals). Percentages are 0..1 fractions; growth is in percent."""
    cols = {
        "land_km2": (figs.land_km2, 1), "density": (figs.density, 1),
        "age_old": (figs.age_old, 4), "age_young": (figs.age_young, 4),
        "origin_out": (figs.origin_out, 4), "origin_eu": (figs.origin_eu, 4), "origin_nl": (figs.origin_nl, 4),
        "home_value": (figs.home_value, 0),
        "homeownership": (figs.owner, 4), "rental": (figs.rent, 4), "corporation": (figs.corporation, 4),
        "agri": (figs.agri_share, 4),
    }
    cols["growth"] = (lambda c: None if figs.growth(c) is None else figs.growth(c) * 100, 2)
    return cols


def build() -> None:
    world = load_interim("_world")
    bounds = load_interim("pdok_boundaries")
    payload = load_interim_payload("cbs_regional")
    reg = Regional(payload["data"])
    geoids = world["counties"]
    figs = Figures(reg, geoids)
    munis = {m["geoid"]: m for m in bounds["municipalities"]}
    city_ids = {c["id"] for c in json.loads((WEB_DATA / "cities.json").read_text())}
    pct, cover = world.get("pct"), world.get("cover")
    proj, grid, owner = MapProjection(**world["projection"]), HexGrid(**world["grid"]), world["owner"]
    state_idx = {fips: k for k, fips in enumerate(world["states"])}

    def rep_cell(m):
        if not m or m.get("lon") is None or m.get("lat") is None:
            return None
        x, y = proj(m["lon"], m["lat"])
        c = nearest_land(grid, owner, max(grid.cell_at(x, y), 0), x, y, state_idx.get(m["state_fips"], -9))
        return c if c >= 0 else None

    # Land shares: sum each sample's hex share, per municipality.
    land_sum = [Counter() for _ in geoids]
    land_n = Counter()
    if pct and cover:
        for cell, s in enumerate(world["county_samples"]):
            if not s or not cover[cell] or owner[cell] < 0:
                continue
            for k in s:
                if k < 0:
                    continue
                land_n[k] += 1
                for key, (pk, _, _) in LAND.items():
                    land_sum[k][key] += pct[pk][cell]

    fs = fields(figs)
    columns = [f["key"] for f in fs]
    cols = figure_columns(figs)
    rows, no_pop = [], []
    for k, geoid in enumerate(geoids):
        m = munis.get(geoid)
        pop = figs.population(geoid)
        if pop is None:
            no_pop.append(geoid)
        row = {
            "geoid": geoid, "name": DISPLAY_NAME.get(m["name"], m["name"]) if m else None, "state": m["state_abbr"] if m else None,
            "population": pop,
            **values(geoid, cols),
            **{key: (round(land_sum[k][key] / land_n[k] / 100, 4) if land_n[k] else None) for key in LAND},
            "cbsa": geoid if geoid in city_ids else None,
            "cell": rep_cell(m),
        }
        rows.append([row[c] for c in columns])

    write_web("counties.json", {"vintage": payload.get("vintage") or f"CBS StatLine ({reg.end})", "fields": fs, "columns": columns, "rows": rows})
    in_city = sum(1 for r in rows if r[columns.index("cbsa")])
    no_land = sum(1 for k in range(len(rows)) if not land_n[k])
    nulls = {c: sum(1 for r in rows if r[i] is None) for i, c in enumerate(columns)}
    print(f"    {len(rows)} municipalities, {len(columns)} columns, {in_city} are cities, {no_land} without land shares"
          + (f"; no population for {', '.join(no_pop[:5])}" if no_pop else ""))
    print(f"    null cells per column: {({c: n for c, n in nulls.items() if n})}")
