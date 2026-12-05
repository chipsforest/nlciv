"""Lenses = per-hex map overlays built from CBS municipal figures (and land cover).

Each Dutch hex is sampled at 7 points (see world.py). A municipality's population is spread over the hexes in
proportion to how many of all its sample points fall in each hex, so every municipality's people are counted exactly
once. A municipality that no sample point hits (Urk and Enkhuizen at the time of writing) is added in full to the hex
holding its centre, or to the nearest land hex if that centre lies on water. Density = people ÷ the hex's land
area; every other resident-based lens is the mean of the municipalities in the hex, weighted by those people (the
growth lens is the exact change of the summed populations). The agricultural land share is a share of land area, so it
is weighted by area (sample points) instead.

Only figures that are on disk are used: the CBS regional key figures (table 70072ned, interim `cbs_regional`) and the
land-cover shares of `_world`. Income, education, jobs, GDP, religion, health and hazards need tables that are not
loaded, so they have no lens: nothing here stands in for them. A figure CBS does not publish is None (null), never 0.

`Figures` holds the municipal formulas; counties.py (the Explorer table) uses the same ones, so a table cell and the
lens value of a one-municipality hex agree.
"""

from __future__ import annotations

import math
from collections import Counter
from pathlib import Path

from ..core.geo import MapProjection, Shape, ShapeIndex
from ..core.hexgrid import HexGrid
from ..core.paths import INTERIM
from ..core.store import load_interim, load_interim_payload, write_web
from .cities import nearest_land
from .profile import AREA, POP, WOZ, Regional

OPT_INTERIMS = ("rivm_health", "cbs_religion", "knmi_hazards")
REQUIRES = ["_world", "pdok_boundaries", "cbs_regional"] + [
    n for n in OPT_INTERIMS if (INTERIM / f"{n}.json").exists()
]
PRODUCES = ["lenses.json"]

GROUPS = [
    {"id": "people", "name": "People"},
    {"id": "prosperity", "name": "Prosperity"},
    {"id": "knowledge", "name": "Knowledge"},
    {"id": "life", "name": "Housing & Health"},
    {"id": "faith", "name": "Faith"},
    {"id": "hazards", "name": "Hazards"},
    {"id": "land", "name": "Land"},
]

# CBS 70072ned column names used here (see the cbs_regional source for the list that is fetched).
AGE_YOUNG = ["k_0Tot15Jaar_4"]
AGE_OLD = ["k_65Tot80Jaar_8", "k_80JaarOfOuder_9"]
ORIGIN_NL, ORIGIN_EU, ORIGIN_OUT = "Nederland_14", "EuropaExclusiefNederland_15", "BuitenEuropa_16"
OWNER, RENT, CORP = "Koopwoningen_64", "HuurwoningenTotaal_65", "InBezitWoningcorporatie_66"
AGRI = "AgrarischTerrein_227"
LAND = "Land_218"
MIN_COVERAGE = 0.5  # a CBS year counts as "the latest" when at least this share of the municipalities has the column


# ---------------------------------------------------------------- small numeric helpers


def ratio(rec: dict, num: list[str], den: str) -> float | None:
    """sum(rec[num]) / rec[den], or None if anything is missing or the denominator is 0."""
    d = rec.get(den)
    vals = [rec.get(k) for k in num]
    if not d or any(v is None for v in vals):
        return None
    return sum(vals) / d


def nice(v: float, up: bool) -> float:
    """v rounded outward (up or down) to 2 significant digits."""
    if v == 0:
        return 0
    mag = 10 ** (math.floor(math.log10(abs(v))) - 1)
    return round((math.ceil if up else math.floor)(v / mag) * mag, 10)


def percentile_domain(values: list, log: bool) -> list[float] | None:
    """[2nd, 98th] percentile of the non-null hex values, rounded outward; positive values only on a log scale."""
    vals = sorted(v for v in values if v is not None and (v > 0 or not log))
    if not vals:
        return None
    lo, hi = vals[int(0.02 * (len(vals) - 1))], vals[int(0.98 * (len(vals) - 1))]
    lo, hi = nice(lo, False), nice(hi, True)
    if hi <= lo:
        hi = nice(vals[-1], True)
    if hi <= lo:  # every value is the same: a zero-width scale would divide by zero in the browser
        hi = nice(lo + (abs(lo) * 0.1 or 1), True)
    return [lo, hi]


def symmetric_domain(values: list) -> list[float] | None:
    """[-m, m] where m covers the 2nd..98th percentile of the non-null values (a diverging scale centred on 0)."""
    d = percentile_domain(values, False)
    if d is None:
        return None
    m = max(abs(d[0]), abs(d[1]))
    return [-m, m]


DOMAIN_NOTE = " Colours span the 2nd–98th percentile of hexes; values beyond are drawn at the end colours."


def latest_year(reg: Regional, codes: list[str], col: str, share: float = MIN_COVERAGE) -> int | None:
    """The latest CBS year (<= the end year) in which at least `share` of `codes` have a number in `col`."""
    for y in range(reg.end, reg.end - 12, -1):
        have = sum(1 for c in codes if reg.value(c, y, col) is not None)
        if codes and have / len(codes) >= share:
            return y
    return None


def fmt_pct(v: float | None) -> float | None:
    return None if v is None else round(v, 4)


# ---------------------------------------------------------------- the municipal figures


class Figures:
    """Municipal figures of the lenses and of counties.json, from a `Regional` (profile.py).

    Every method returns a number or None. A share is None when a term or the denominator is missing, and also when
    it falls outside 0..1 (a data oddity is dropped, never clamped).
    """

    def __init__(self, reg: Regional, codes: list[str]):
        self.reg, self.codes = reg, list(codes)
        self.end = reg.end
        c = self.codes
        self.year = {
            "pop": reg.end,
            "origin": latest_year(reg, c, ORIGIN_OUT),
            "home": latest_year(reg, c, WOZ),
            "tenure": latest_year(reg, c, OWNER),
            "agri": latest_year(reg, c, AGRI),
            "income": reg.years.get("income") if reg.income else None,
            "poverty": reg.years.get("kwb_prev") if reg.kwb_prev else None,
            "labour": reg.years.get("labour") if reg.labour else None,
            "edu": reg.years.get("edu") if reg.edu else None,
            "occ": reg.years.get("occ") if reg.occ else None,
        }

    # --- helpers
    def _share(self, code: str, cols: list[str], year: int | None, den: str = POP) -> float | None:
        if year is None:
            return None
        vals = [self.reg.value(code, year, col) for col in cols]
        d = self.reg.value(code, year, den)
        if not d or any(v is None for v in vals):
            return None
        s = sum(vals) / d
        return s if -1e-9 <= s <= 1 + 1e-9 else None

    def _percent(self, code: str, col: str) -> float | None:
        """A CBS column that is a percentage (0..100) of the tenure year, as a 0..1 fraction."""
        y = self.year["tenure"]
        v = self.reg.value(code, y, col) if y is not None else None
        return v / 100 if v is not None and 0 <= v <= 100 else None

    # --- figures (the key of each is also a lens id or a counties.json column)
    def population(self, code):
        return self.reg.population(code)

    def land_km2(self, code):
        v = self.reg.land_km2(code)
        return v if v and v > 0 else None

    def density(self, code):
        p, a = self.population(code), self.land_km2(code)
        return p / a if p and a else None

    def growth(self, code):
        """Population change over [base, end] on the same borders as a fraction (None with a reason in Regional)."""
        return self.reg.growth(code)[0]

    def age_young(self, code):
        return self._share(code, AGE_YOUNG, self.year["pop"])

    def age_old(self, code):
        return self._share(code, AGE_OLD, self.year["pop"])

    def origin_out(self, code):
        return self._share(code, [ORIGIN_OUT], self.year["origin"])

    def origin_eu(self, code):
        return self._share(code, [ORIGIN_EU], self.year["origin"])

    def origin_nl(self, code):
        return self._share(code, [ORIGIN_NL], self.year["origin"])

    def home_value(self, code):
        y = self.year["home"]
        v = self.reg.value(code, y, WOZ) if y is not None else None
        return int(round(v * 1000)) if v else None

    def owner(self, code):
        return self._percent(code, OWNER)

    def rent(self, code):
        return self._percent(code, RENT)

    def corporation(self, code):
        return self._percent(code, CORP)

    def agri_share(self, code):
        """Agricultural land (hectares) ÷ land area, in the latest year with a figure, if the municipality's total area
        in that year equals today's (same borders). A published 0 ha is a real 0; a missing figure is None."""
        y = self.year["agri"]
        if y is None or not (y == self.end or self.reg.same_borders(code, y)):
            return None
        ha, land = self.reg.value(code, y, AGRI), self.reg.value(code, y, LAND)
        if ha is None or not land or land <= 0:
            return None
        s = ha / (land * 100)
        return s if -1e-9 <= s <= 1 + 1e-9 else None

    def median_income(self, code):
        return self.reg.median_income(code) if self.year["income"] is not None else None

    def poverty(self, code):
        return self.reg.poverty(code) if self.year["poverty"] is not None else None

    def unemployment(self, code):
        return self.reg.unemployment(code) if self.year["labour"] is not None else None

    def edu_high(self, code):
        return self.reg.edu_high(code) if self.year["edu"] is not None else None

    def tech_occ(self, code):
        return self.reg.tech_occ(code) if self.year["occ"] is not None else None


# ---------------------------------------------------------------- spreading municipalities over hexes


def place_unsampled(grid: HexGrid, owner: list[int], samples: list[list[int]], hit: set[int],
                    points: dict[int, tuple[float, float, int]]) -> tuple[dict[int, list[int]], list[int], list[int]]:
    """Put each municipality that no sample point hits on one land hex: the hex under its centre point, or the nearest
    land hex (its own province first). `points` is municipality index → (x, y in map km, province index or -1).
    Returns (cell → [municipality indices], indices moved onto land from a water or empty cell, indices that could not be placed)."""
    by_cell: dict[int, list[int]] = {}
    moved, lost = [], []
    for k, (x, y, prov) in points.items():
        if k in hit:
            continue
        cell = grid.cell_at(x, y)
        if cell < 0 or not samples[cell]:
            cell = nearest_land(grid, owner, max(cell, 0), x, y, prov)
            if cell >= 0:
                moved.append(k)
        if cell < 0:
            lost.append(k)
            continue
        by_cell.setdefault(cell, []).append(k)
    return by_cell, moved, lost


def distribute(samples: list[list[int]], pops: list, small_by_cell: dict[int, list[int]]):
    """Spread municipal populations over hexes. `pops[k]` is municipality k's population (None = unknown, skipped).

    Returns (parts, area): parts[cell] = [(k, residents of k in the cell)] and area[cell] = [(k, sample points of k in
    the cell)]. A municipality's people are split in proportion to its sample points, so each counts exactly once;
    an unsampled municipality (`small_by_cell`) goes whole to one cell and has no area weight."""
    total_hits = Counter(k for s in samples for k in s if k >= 0)
    parts: list[list[tuple[int, float]]] = [[] for _ in samples]
    area: list[list[tuple[int, int]]] = [[] for _ in samples]
    for i, s in enumerate(samples):
        if not s:
            continue
        hits = Counter(x for x in s if x >= 0)
        parts[i] = [(k, pops[k] * n / total_hits[k]) for k, n in hits.items() if pops[k]]
        area[i] = [(k, n) for k, n in hits.items()]
        parts[i] += [(k, pops[k]) for k in small_by_cell.get(i, []) if pops[k]]
    return parts, area


def wmean(parts: list[tuple[int, float]], cvals: list, digits: int):
    """Weighted mean of the municipal values cvals[k] over (k, weight) parts; None when no part has a value."""
    vals = [(cvals[k], p) for k, p in parts if cvals[k] is not None and p]
    wsum = sum(p for _, p in vals)
    return round(sum(v * p for v, p in vals) / wsum, digits) if wsum else None


def hex_growth(parts: list[tuple[int, float]], growth: list):
    """Change of the summed populations of a hex's municipalities as a fraction: end ÷ base − 1, where each part's
    base is its end population ÷ (1 + growth). Parts with no growth figure (border change) are left out of both sums."""
    use = [(p, growth[k]) for k, p in parts if growth[k] is not None and p]
    end = sum(p for p, _ in use)
    base = sum(p / (1 + g) for p, g in use)
    return end / base - 1 if end and base else None


# ---------------------------------------------------------------- lens definitions

POP_RAMP = ["#1b1035", "#4b2377", "#9a3b8a", "#e0645e", "#f9b24a", "#fff3a8"]
GROWTH_RAMP = ["#7a1f2b", "#c2463d", "#e8a07a", "#efe6d2", "#8fcbb8", "#2e9c8a", "#0f5e57"]  # shrinking ← none → growing
AGE_RAMP = ["#00224e", "#35456c", "#666970", "#948e77", "#c8b866", "#fee838"]
ORIGIN_RAMP = ["#0b0405", "#382a54", "#395d9c", "#3497a9", "#60ceac", "#def5e5"]
ORIGIN_EU_RAMP = ["#1a0a2e", "#3f1d6b", "#6a3fa0", "#9a72c9", "#c9a9e6", "#f3e8ff"]
HOME_RAMP = ["#0b2a2e", "#165a5c", "#2f8f83", "#7cc29a", "#d4ecb0", "#ffffe0"]
OWNER_RAMP = ["#1c1a05", "#45410f", "#76701d", "#a8a033", "#d4ce62", "#f8f6c4"]
RENT_RAMP = ["#06232b", "#0d4a57", "#17758a", "#3ea6b5", "#8fd3d6", "#e2f6f4"]
AGRI_RAMP = ["#141d05", "#2f4510", "#557019", "#84a02a", "#b8cf55", "#eef7b8"]
INCOME_RAMP = ["#14202b", "#1e4458", "#2d757a", "#5aa878", "#a8d870", "#f4f2a6"]
POVERTY_RAMP = ["#142428", "#2e485c", "#6c5b7b", "#c06c84", "#f67280", "#f8b195"]
DEGREE_RAMP = ["#121830", "#223b68", "#2f6b9a", "#4ea8c8", "#9ad9de", "#eaf8f6"]
HEALTH_RAMP = ["#2a1820", "#5e2c3e", "#8f525c", "#6b9272", "#9ed08c", "#e4f5be"]
MHLTH_RAMP = ["#14262e", "#2a4a5e", "#5b6288", "#9a6c9e", "#d4849a", "#f8c8be"]
FAITH_RAMP = ["#1c1712", "#473b24", "#786234", "#aa8b48", "#d9b968", "#f7e6a8"]
QUAKE_RAMP = ["#161a24", "#2f3954", "#6e4664", "#b84e4c", "#e87e3c", "#ffd166"]

FAITH_CATS = [
    {"id": "catholic", "name": "Catholic", "color": "#4f86c6"},
    {"id": "protestant", "name": "Protestant", "color": "#d99b38"},
    {"id": "islam", "name": "Islam", "color": "#3f9c6e"},
    {"id": "other", "name": "Other", "color": "#9a7bc9"},
]


def quake_counts(world: dict, bounds: dict, knmi: dict) -> dict[str, int]:
    """{geoid: Dutch earthquake count (M >= 1.0 since 2000, foreign is None)} per municipality."""
    proj = MapProjection(**world["projection"])
    munis = sorted(bounds["municipalities"], key=lambda m: m["geoid"])
    idx = ShapeIndex([Shape([[proj(lon, lat) for lon, lat in r] for r in m["rings"]]) for m in munis], cell_km=10)
    counts = {m["geoid"]: 0 for m in munis}
    for q in knmi.get("earthquakes") or []:
        if q.get("foreign") is not None:
            continue
        k = idx.locate(*proj(q["lon"], q["lat"]))
        if k >= 0:
            counts[munis[k]["geoid"]] += 1
    return counts


def municipal_lenses(figs: Figures) -> list[dict]:
    """The lenses computed from municipal figures. Each entry holds the lens metadata plus `fn(code)` (the municipal
    value, None where unknown), `weight` ("people": resident-weighted mean; "area": sample-point weighted; "growth":
    summed populations) and `digits` (rounding of the hex value). Descriptions name the CBS year of each figure."""
    y, reg = figs.year, figs.reg
    end, base = reg.end, reg.base
    span = f"{base}–{end}" if base is not None else None
    jan = lambda year: f"1 January {year}"  # noqa: E731
    src = "cbs_regional"
    tenure_note = (f"Share of homes (CBS 70072ned; the owner-occupied and rented shares add up to 94–101% in the table, "
                   f"the rest is not classified). {y['tenure']} is the latest year with a figure.")
    out = [
        {
            "id": "growth", "group": "people", "name": "Population change", "icon": "l-people", "emoji": "📈",
            "unit": "% change", "format": "float", "scale": "linear", "higher_is": "neutral", "ramp": GROWTH_RAMP,
            "source": src, "year": span, "fn": figs.growth, "weight": "growth", "digits": 2,
            "note": f"Population on {jan(base)} to {jan(end)} (CBS 70072ned). Blank where a municipality's borders changed "
            f"or it was formed since {base}: no guess is made." if span else None,
            "description": f"Change in the number of residents between {jan(base)} and {jan(end)}, in percent (CBS 70072ned, "
            f"total population). A hex shows its municipalities' summed {end} residents ÷ their summed {base} residents − 1. "
            f"A municipality whose total area differs by more than 0.5% from {base} (merger, border change) or that did not "
            f"exist in {base} has no figure and is left out, so the lens is blank there rather than wrong."
            if span else "Not available: the CBS table has no baseline year.",
        },
        {
            "id": "age_old", "group": "people", "name": "Aged 65 and over", "icon": "l-age", "emoji": "🎂",
            "unit": "share of residents", "format": "pct", "scale": "linear", "higher_is": "neutral", "ramp": AGE_RAMP,
            "source": src, "year": str(y["pop"]), "fn": figs.age_old, "weight": "people", "digits": 4,
            "note": f"Residents on {jan(y['pop'])}. A hex mixing several municipalities shows the resident-weighted mean of their shares.",
            "description": "Residents aged 65 or older (CBS age groups '65 tot 80 jaar' and '80 jaar of ouder') as a share of "
            f"all residents on {jan(y['pop'])} (CBS 70072ned).",
        },
        {
            "id": "age_young", "group": "people", "name": "Under 15", "icon": "l-age-young", "emoji": "🧒",
            "unit": "share of residents", "format": "pct", "scale": "linear", "higher_is": "neutral", "ramp": AGE_RAMP,
            "source": src, "year": str(y["pop"]), "fn": figs.age_young, "weight": "people", "digits": 4,
            "note": f"Residents on {jan(y['pop'])}. A hex mixing several municipalities shows the resident-weighted mean of their shares.",
            "description": "Residents aged 0 to under 15 (CBS age group '0 tot 15 jaar') as a share of all residents on "
            f"{jan(y['pop'])} (CBS 70072ned).",
        },
        {
            "id": "origin_out", "group": "people", "name": "Origin outside Europe", "icon": "l-foreign-born", "emoji": "🌍",
            "unit": "share of residents", "format": "pct", "scale": "linear", "higher_is": "neutral", "ramp": ORIGIN_RAMP,
            "source": src, "year": str(y["origin"]), "fn": figs.origin_out, "weight": "people", "digits": 4,
            "note": "CBS origin group as published ('Buiten Europa'). Not nationality or citizenship; the grouping rule is CBS's. "
            "Only published from 2022.",
            "description": "Residents in the CBS origin group 'Buiten Europa' (outside Europe) as a share of all residents on "
            f"{jan(y['origin'])} (CBS 70072ned). CBS publishes three origin groups: 'Nederland', 'Europa (exclusief Nederland)' "
            "and 'Buiten Europa'; they add up to the total population in every municipality. This lens shows the published "
            "counts. It says nothing about nationality, citizenship or how long people have lived in the Netherlands.",
        },
        {
            "id": "origin_eu", "group": "people", "name": "Origin elsewhere in Europe", "icon": "l-foreign-born", "emoji": "🇪🇺",
            "unit": "share of residents", "format": "pct", "scale": "linear", "higher_is": "neutral", "ramp": ORIGIN_EU_RAMP,
            "source": src, "year": str(y["origin"]), "fn": figs.origin_eu, "weight": "people", "digits": 4,
            "note": "CBS origin group as published ('Europa exclusief Nederland'). Not nationality or citizenship; the grouping rule is CBS's. "
            "Only published from 2022.",
            "description": "Residents in the CBS origin group 'Europa (exclusief Nederland)' (Europe except the Netherlands) as a "
            f"share of all residents on {jan(y['origin'])} (CBS 70072ned). The three CBS origin groups add up to the total "
            "population in every municipality. This lens says nothing about nationality, citizenship or how long people have "
            "lived in the Netherlands.",
        },
        {
            "id": "density", "group": "people", "name": "Population", "icon": "l-people", "emoji": "👥",
            "unit": "people / km²", "format": "int", "scale": "log", "higher_is": "neutral", "ramp": POP_RAMP,
            "source": src, "year": str(y["pop"]), "fn": figs.density, "weight": "density", "digits": 2,
            "note": f"Residents on {jan(y['pop'])}, spread evenly over a municipality's hexes: a dense town inside a large "
            "municipality looks thinner than it is.",
            "description": f"Residents per km² of land on {jan(y['pop'])}. Each municipality's population (CBS 70072ned) is spread "
            "over its hexes in proportion to how much of the municipality each hex covers; a hex's density is its residents ÷ its land area.",
        },
        {
            "id": "home", "group": "prosperity", "name": "Home value", "icon": "l-home", "emoji": "🏠",
            "unit": "average WOZ value of homes, €", "format": "usd", "scale": "linear", "higher_is": "neutral", "ramp": HOME_RAMP,
            "source": src, "year": str(y["home"]), "fn": figs.home_value, "weight": "people", "digits": 0,
            "note": "WOZ value is a municipal tax valuation, not a sale price. A hex shows the resident-weighted mean of its municipalities' averages.",
            "description": "Average WOZ value of homes in the municipality (CBS 70072ned 'Gemiddelde WOZ-waarde van woningen'; "
            f"the table gives thousands of euros), CBS year {y['home']}. The WOZ value is the value assessed by the municipality for "
            "property tax, not the price a home sells for. Weighted by residents, not by homes.",
        },
        *([{
            "id": "income", "group": "prosperity", "name": "Household income", "icon": "l-income", "emoji": "💵",
            "unit": "median disposable income, €", "format": "usd", "scale": "linear", "higher_is": "neutral", "ramp": INCOME_RAMP,
            "source": src, "year": str(y["income"]), "fn": figs.median_income, "weight": "people", "digits": 0,
            "note": f"Median disposable household income (CBS 86380NED, {y['income']}), private households incl. students. Resident-weighted over a hex's municipalities.",
            "description": f"Median disposable income of private households (CBS 86380NED 'Mediaan besteedbaar inkomen', year {y['income']}). "
            "Blank for Schiermonnikoog, Vlieland and Rozendaal where CBS suppresses the figure.",
        }] if y["income"] is not None else []),
        *([{
            "id": "poverty", "group": "prosperity", "name": "Low-income share", "icon": "l-poverty", "emoji": "📉",
            "unit": "share of residents", "format": "pct", "scale": "linear", "higher_is": "neutral", "ramp": POVERTY_RAMP,
            "source": src, "year": str(y["poverty"]), "fn": figs.poverty, "weight": "people", "digits": 4,
            "note": f"Residents in households below the CBS/SCP/Nibud poverty threshold (CBS KWB 85984NED, {y['poverty']}). Resident-weighted over a hex's municipalities.",
            "description": f"Share of residents living in a household in poverty ('Personen in armoede', CBS Kerncijfers wijken en buurten {y['poverty']}, table 85984NED).",
        }] if y["poverty"] is not None else []),
        *([{
            "id": "unemployment", "group": "prosperity", "name": "Unemployment", "icon": "unemployment", "emoji": "😐",
            "unit": "unemployed ÷ labour force", "format": "pct", "scale": "linear", "higher_is": "neutral", "ramp": POVERTY_RAMP,
            "source": src, "year": str(y["labour"]), "fn": figs.unemployment, "weight": "people", "digits": 4,
            "note": f"ILO unemployment rate among residents aged 15–75 (CBS EBB 86271NED, {y['labour']}). Resident-weighted over a hex's municipalities.",
            "description": f"Unemployed labour force as a share of the labour force aged 15–75 (CBS Arbeidsdeelname 86271NED, {y['labour']}).",
        }] if y["labour"] is not None else []),
        *([{
            "id": "degrees", "group": "knowledge", "name": "Higher education", "icon": "l-degrees", "emoji": "🎓",
            "unit": "share of 15–75", "format": "pct", "scale": "linear", "higher_is": "neutral", "ramp": DEGREE_RAMP,
            "source": src, "year": str(y["edu"]), "fn": figs.edu_high, "weight": "people", "digits": 4,
            "note": f"Residents aged 15–75 with an HBO or university (WO) degree (CBS 85525NED, {y['edu']}). Resident-weighted over a hex's municipalities.",
            "description": f"Share of residents aged 15–75 whose highest attained education is HBO or university (CBS 85525NED, {y['edu']}).",
        }] if y["edu"] is not None else []),
        *([{
            "id": "tech_occ", "group": "knowledge", "name": "Tech & ICT workforce", "icon": "l-bachelors", "emoji": "🔬",
            "unit": "share of employed", "format": "pct", "scale": "linear", "higher_is": "neutral", "ramp": DEGREE_RAMP,
            "source": src, "year": str(y["occ"]), "fn": figs.tech_occ, "weight": "people", "digits": 4,
            "note": f"Employed residents in technical & ICT occupations (CBS 86277NED, {y['occ']}). Resident-weighted over a hex's municipalities.",
            "description": f"Share of the employed labour force working in technical & ICT occupations ('Technische & ICT beroepen', CBS 86277NED, {y['occ']}).",
        }] if y["occ"] is not None else []),
        {
            "id": "homeownership", "group": "life", "name": "Owner-occupied", "icon": "l-homeownership", "emoji": "🔑",
            "unit": "share of homes", "format": "pct", "scale": "linear", "higher_is": "neutral", "ramp": OWNER_RAMP,
            "source": src, "year": str(y["tenure"]), "fn": figs.owner, "weight": "people", "digits": 4,
            "note": tenure_note,
            "description": f"Share of homes that CBS counts as owner-occupied ('Koopwoningen', % of homes), CBS year {y['tenure']} "
            "(CBS 70072ned). Resident-weighted over a hex's municipalities.",
        },
        {
            "id": "rental", "group": "life", "name": "Rented homes", "icon": "l-homeownership", "emoji": "🏢",
            "unit": "share of homes", "format": "pct", "scale": "linear", "higher_is": "neutral", "ramp": RENT_RAMP,
            "source": src, "year": str(y["tenure"]), "fn": figs.rent, "weight": "people", "digits": 4,
            "note": tenure_note,
            "description": f"Share of homes that CBS counts as rented ('Huurwoningen totaal', % of homes), CBS year {y['tenure']} "
            "(CBS 70072ned). It includes homes owned by housing corporations. Resident-weighted over a hex's municipalities.",
        },
        {
            "id": "agri", "group": "land", "name": "Agricultural land (CBS)", "icon": "l-farmland", "emoji": "🌾",
            "unit": "share of land", "format": "pct", "scale": "linear", "higher_is": "neutral", "ramp": AGRI_RAMP,
            "source": src, "year": str(y["agri"]), "fn": figs.agri_share, "weight": "area", "digits": 4,
            "note": f"CBS land use {y['agri']}, the latest year in the data. Blank where the municipality's borders changed since then. "
            "Spread evenly over a municipality's hexes.",
            "description": f"Agricultural land ('Agrarisch terrein', hectares, CBS land use {y['agri']}) as a share of the "
            "municipality's land area (CBS 70072ned 'Land', km²). The CBS land-use classes add up to the land area. Each hex takes "
            "the mean of its municipalities weighted by area, not by residents. For a map-based estimate see the Farmland & grass lens.",
        },
    ]
    return [l for l in out if l["note"] is not None]


# Land lenses from the world builder's per-hex land-cover shares (TOP250NL), 0..100 → 0..1.
LAND_LENSES = {
    "forest": (
        ["forest"],
        {
            "name": "Forest", "icon": "l-forest", "emoji": "🌲", "ramp": ["#0b1f0f", "#14401c", "#1f6b2b", "#3a9443", "#7fc07a", "#d5efcd"],
            "description": "Share of the hex's land sample points that lie in a Kadaster TOP250NL forest ('bos') polygon. "
            "The data does not tell deciduous forest from conifer.",
            "note": "Map data at 1:250,000 (TOP250NL): small woods are generalised, so shares are approximate.",
        },
    ),
    "farmland": (
        ["crop"],
        {
            "name": "Farmland & grass", "icon": "l-farmland", "emoji": "🚜", "ramp": ["#141d05", "#2f4510", "#557019", "#84a02a", "#b8cf55", "#eef7b8"],
            "description": "Share of the hex's land sample points that are not forest, sand or 'other terrain' in TOP250NL and are "
            "not in a built-up square. TOP250NL has no farmland polygons, so this is the leftover: mostly farmland and grassland, "
            "but also anything else the data does not map (gardens, parks, small waters).",
            "note": "Inferred as the leftover, not mapped. The Agricultural land (CBS) lens is the published figure by municipality.",
        },
    ),
    "sand": (
        ["shrub"],
        {
            "name": "Sand & dunes", "icon": "l-sand", "emoji": "🏖️", "ramp": ["#2a2113", "#5a4524", "#9a7a3c", "#cfae62", "#ecd696", "#fbf2d3"],
            "description": "Share of the hex's land sample points that lie in a Kadaster TOP250NL sand ('zand') polygon: "
            "beaches, dunes and drift sands as the map classes them.",
            "note": "Map data at 1:250,000 (TOP250NL): small areas are generalised, so shares are approximate.",
        },
    ),
    "developed": (
        ["developed"],
        {
            "name": "Built-up (proxy)", "icon": "l-developed", "emoji": "🏙️", "ramp": ["#121218", "#2c2c3c", "#4b4b66", "#727294", "#a3a3c2", "#e2e2f0"],
            "description": "Share of the hex's land sample points in 1 km squares with at least 2.5 km of TOP250NL road and railway per "
            "km². This is a proxy for built-up land from road and rail density, not a land-use map.",
            "note": "A road-and-rail density proxy: a dense road network outside a town counts, a sparse estate may not.",
        },
    ),
}


# ---------------------------------------------------------------- build


def build() -> None:
    world = load_interim("_world")
    bounds = load_interim("pdok_boundaries")
    payload = load_interim_payload("cbs_regional")
    reg = Regional(payload["data"])
    proj = MapProjection(**world["projection"])
    grid = HexGrid(**world["grid"])
    owner = world["owner"]
    samples = world["county_samples"]
    geoids = world["counties"]
    hex_area = 1.5 * math.sqrt(3) * grid.radius**2
    state_index = {fips: i for i, fips in enumerate(world["states"])}
    munis = {m["geoid"]: m for m in bounds["municipalities"]}

    figs = Figures(reg, geoids)
    pops = [figs.population(g) for g in geoids]
    hit = {k for s in samples for k in s if k >= 0}

    points = {}
    for k, g in enumerate(geoids):
        m = munis.get(g)
        if pops[k] and m and k not in hit:
            x, y = proj(m["lon"], m["lat"])
            points[k] = (x, y, state_index.get(m["state_fips"], -1))
    small_by_cell, moved, lost = place_unsampled(grid, owner, samples, hit, points)
    parts, area = distribute(samples, pops, small_by_cell)

    people = [sum(p for _, p in ps) if ps else None for ps in parts]
    density = [None] * grid.size
    for i, s in enumerate(samples):
        if people[i]:
            land = sum(1 for x in s if x >= 0) or 1  # a hex whose samples all miss municipalities still counts its centre
            density[i] = round(people[i] / (hex_area * land / len(s)), 2)

    total_munis = sum(p for p in pops if p)
    total_hexes = sum(p for p in people if p)
    print(f"    population on hexes {total_hexes:,.0f} of {total_munis:,.0f} ({total_hexes / total_munis:.4%})")
    for label, ks in (("unsampled municipalities moved off water", moved), ("municipalities not placed", lost)):
        if ks:
            print(f"    {len(ks)} {label}: {', '.join(munis.get(geoids[k], {}).get('name', geoids[k]) for k in ks)}")

    lenses = []
    for spec in municipal_lenses(figs):
        fn, weight, digits = spec.pop("fn"), spec.pop("weight"), spec.pop("digits")
        cvals = [fn(g) if pops[k] else None for k, g in enumerate(geoids)]
        if weight == "density":
            values = density
        elif weight == "growth":
            values = [None] * grid.size
            for i, ps in enumerate(parts):
                v = hex_growth(ps, cvals)
                values[i] = round(v * 100, digits) if v is not None else None
        else:
            src = parts if weight == "people" else area
            values = [wmean(ps, cvals, digits) for ps in src]
            if digits == 0:
                values = [None if v is None else int(v) for v in values]
        values = [v if owner[i] >= 0 else None for i, v in enumerate(values)]
        none = [g for k, g in enumerate(geoids) if pops[k] and cvals[k] is None]
        if none:
            names = [munis.get(g, {}).get("name", g) for g in none]
            print(f"    {spec['id']}: no figure for {len(none)} municipalities: {', '.join(names[:6])}{' …' if len(names) > 6 else ''}")
        if spec["id"] == "growth" and none:
            spec["description"] += " No figure for: " + ", ".join(munis.get(g, {}).get("name", g) for g in none[:12]) + "."
        lenses.append({**spec, "values": values})

    def _try_interim(name: str):
        if not (INTERIM / f"{name}.json").exists():
            return None
        try:
            return load_interim(name)
        except (FileNotFoundError, KeyError):
            return None

    # Optional Dutch sources: health (RIVM/CBS), religion (CBS), earthquakes (KNMI)
    if hl := _try_interim("rivm_health"):
        hl_m = hl.get("municipalities") or {}
        hl_yr = str(hl.get("year") or 2024)
        for lid, key, name, ramp, desc, note in (
            ("amenities", "good_health", "Good health", HEALTH_RAMP,
             f"Adults aged 18+ reporting good or very good perceived health (Gezondheidsmonitor {hl_yr}, CBS 86137NED).",
             f"RIVM/GGD/CBS Gezondheidsmonitor {hl_yr} (adults 18+). Suppressed for Schiermonnikoog and Vlieland. Resident-weighted over a hex's municipalities."),
            ("mhlth", "mhlth", "Mental distress", MHLTH_RAMP,
             f"Adults aged 18+ with anxiety or depression feelings (MHI-5 ≤ 76, Gezondheidsmonitor {hl_yr}, CBS 86137NED).",
             f"RIVM/GGD/CBS Gezondheidsmonitor {hl_yr} (adults 18+). Suppressed for Schiermonnikoog and Vlieland. Resident-weighted over a hex's municipalities."),
        ):
            cvals = [hl_m.get(g, {}).get(key) / 100 if pops[k] and hl_m.get(g, {}).get(key) is not None else None for k, g in enumerate(geoids)]
            vals = [wmean(ps, cvals, 4) if owner[i] >= 0 else None for i, ps in enumerate(parts)]
            lenses.append({
                "id": lid, "group": "life", "name": name, "icon": "l-amenities", "emoji": "💚" if lid == "amenities" else "🧠",
                "unit": "share of adults 18+", "format": "pct", "scale": "linear", "higher_is": "neutral",
                "ramp": ramp, "source": "rivm_health", "year": hl_yr, "note": note, "description": desc, "values": vals,
            })

    if rel_doc := _try_interim("cbs_religion"):
        rel = rel_doc.get("regions") or {}
        st_fips = world["states"]
        aff_vals = []
        trad_vals = []
        for i, o in enumerate(owner):
            rec = rel.get(st_fips[o]) if o >= 0 else None
            if not rec or rec.get("affiliated_pct") is None:
                aff_vals.append(None)
                trad_vals.append(None)
            else:
                aff_vals.append(round(rec["affiliated_pct"] / 100, 2))
                best_k = max(range(len(FAITH_CATS)), key=lambda idx: rec.get(FAITH_CATS[idx]["id"]) or -1)
                trad_vals.append(best_k)
        lenses.append({
            "id": "faith", "group": "faith", "name": "Religious affiliation", "icon": "l-faith", "emoji": "⛪",
            "unit": "share of residents 15+", "format": "pct", "scale": "linear", "higher_is": "neutral",
            "ramp": FAITH_RAMP, "source": "cbs_religion", "year": "2015",
            "note": "Provincial survey share affiliated with a religion (CBS 83288NED, 2010–2015; discontinued). No municipal figures exist, so every hex in a province has the same value.",
            "description": "Share of residents aged 15+ affiliated with a religious denomination, by province (CBS 83288NED, 2015).",
            "values": aff_vals,
        })
        lenses.append({
            "id": "faith_tradition", "group": "faith", "name": "Largest denomination", "icon": "l-faith_tradition", "emoji": "⛪",
            "unit": "largest affiliated group", "format": "category", "scale": "linear", "higher_is": "neutral",
            "ramp": [c["color"] for c in FAITH_CATS], "categories": FAITH_CATS,
            "domain": [0, len(FAITH_CATS) - 1],
            "source": "cbs_religion", "year": "2015",
            "note": "Largest affiliated denomination in the province (CBS 83288NED, 2015). Note that in 7 of 12 provinces unaffiliated residents outnumber every denomination.",
            "description": "Largest affiliated religious group by province (Catholic vs Protestant, CBS 83288NED, 2015). Every hex in a province shares its provincial survey figure.",
            "values": trad_vals,
        })

    if knmi := _try_interim("knmi_hazards"):
        qc = quake_counts(world, bounds, knmi)
        cvals = [qc.get(g, 0) for g in geoids]
        vals = [wmean(ps, cvals, 0) if owner[i] >= 0 else None for i, ps in enumerate(area)]
        vals = [None if v is None else int(v) for v in vals]
        lenses.append({
            "id": "disasters", "group": "hazards", "name": "Earthquakes (M ≥ 1.0)", "icon": "l-disasters", "emoji": "🌋",
            "unit": "earthquakes since 2000", "format": "int", "scale": "linear", "higher_is": "neutral",
            "ramp": QUAKE_RAMP, "source": "knmi_hazards", "year": "2000–2026",
            "note": "KNMI seismic catalog (local magnitude ≥ 1.0 since 2000, Dutch territory only). Induced gas-field quakes in Groningen and tectonic quakes in Limburg; area-weighted over a hex's municipalities.",
            "description": "Recorded earthquakes of magnitude ≥ 1.0 within each municipality since 2000 (KNMI FDSNWS catalog, foreign events excluded).",
            "values": vals,
        })

    pct = world.get("pct")
    if pct:
        cover = world.get("cover") or [1] * grid.size  # cover 0 = no land-cover samples: no data, not 0%
        for lid, (keys, meta) in LAND_LENSES.items():
            values = [
                round(sum(pct[k][i] for k in keys) / 100, 2) if owner[i] >= 0 and cover[i] else None
                for i in range(grid.size)
            ]
            lenses.append(
                {
                    "id": lid, "group": "land", **meta, "unit": "share of land", "format": "pct", "scale": "linear",
                    "higher_is": "neutral", "source": "pdok_top250", "values": values,
                }
            )
    else:
        print("    _world has no land-cover shares (pct) yet: land lenses skipped")

    for lens in lenses:
        if lens["format"] == "category":
            continue
        if lens["id"] == "growth":  # diverging: the middle of the ramp is 'no change'
            lens["domain"] = symmetric_domain(lens["values"])
            if lens["domain"]:
                lens["description"] += (f" Colours are centred on no change and span ±{lens['domain'][1]:g} points; values "
                                        "beyond are drawn at the end colours.")
            continue
        lens["domain"] = percentile_domain(lens["values"], lens["scale"] == "log")
        lens["description"] += DOMAIN_NOTE
    lenses = [l for l in lenses if l.get("domain")]  # a lens with no values at all would have no scale
    order = {lid: idx for idx, lid in enumerate(LENS_ORDER)}
    lenses.sort(key=lambda l: order.get(l["id"], 999))

    groups = [g for g in GROUPS if any(l["group"] == g["id"] for l in lenses)]
    write_web("lenses.json", {"vintage": payload.get("vintage") or f"CBS StatLine ({reg.end})", "groups": groups, "lenses": lenses})


# ---------------------------------------------------------------- builder check (run by `pipeline check`)

# Core 14 lenses (always built from 70072ned + TOP250NL), plus optional lenses when their tables/interims exist.
EXPECT = ["density", "growth", "age_old", "age_young", "origin_out", "origin_eu", "home", "homeownership", "rental", "agri",
          "forest", "farmland", "sand", "developed"]
LENS_ORDER = [
    "density", "growth", "age_old", "age_young", "origin_out", "origin_eu",
    "income", "poverty", "unemployment", "home",
    "degrees", "tech_occ",
    "homeownership", "rental", "amenities", "mhlth",
    "faith", "faith_tradition",
    "disasters",
    "agri", "forest", "farmland", "sand", "developed",
]
NO_ZERO = {"density", "home", "income"}  # a hex value of exactly 0 here would be a stand-in for "unknown"


def check(web_dir) -> list[tuple[str, str]]:
    """Dutch lenses: presence, the required caveat (note), year and source, nulls instead of 0, a short coverage line
    for each lens. pipeline.check validates the general shape."""
    import json

    path = Path(web_dir) / "lenses.json"
    if not path.exists():
        return [("NOTE", "lenses.json missing (pipeline.check reports it)")]
    doc = json.loads(path.read_text())
    by_id = {l.get("id"): l for l in doc.get("lenses", []) if isinstance(l, dict)}
    if not any(l.get("source") == "cbs_regional" for l in by_id.values()):
        return [("NOTE", "lenses.json does not hold the CBS lenses of lenses.py: Dutch lens checks skipped")]
    out: list[tuple[str, str]] = []
    for lid in LENS_ORDER:
        lens = by_id.get(lid)
        if lens is None:
            if lid in EXPECT:
                out.append(("NOTE", f"lens {lid} not built"))
            continue
        vals = lens.get("values") or []
        nums = sorted(v for v in vals if v is not None)
        for key in ("note", "source") if lid in LAND_LENSES else ("note", "year", "source"):  # TOP250NL has no dated release in the data
            if not lens.get(key):
                out.append(("FAIL", f"lens {lid}: {key} is required (every lens states its caveat, year and source)"))
        if lid == "growth" and lens.get("domain") and lens["domain"][0] != -lens["domain"][1]:
            out.append(("FAIL", "lens growth: the diverging domain must be symmetric around 0"))
        if lens.get("format") == "pct" and any(v > 1 for v in nums):
            out.append(("FAIL", f"lens {lid}: a pct lens holds values above 1"))
        if lid in NO_ZERO and any(v == 0 for v in nums):
            out.append(("FAIL", f"lens {lid}: exactly 0 in {sum(1 for v in nums if v == 0)} hexes (a stand-in for unknown?)"))
        if nums:
            out.append(("PASS", f"lens {lid} ({lens.get('year') or lens.get('source')}): {len(nums)} hexes, median {nums[len(nums) // 2]}, range {nums[0]}…{nums[-1]}"))
        else:
            out.append(("WARN", f"lens {lid}: no values"))
    extra = [i for i in by_id if i not in LENS_ORDER]
    if extra:
        out.append(("NOTE", f"lenses not known to lenses.py check: {extra}"))
    return out
