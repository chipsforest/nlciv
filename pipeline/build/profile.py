"""The Dutch economic profile of a region, read from the cbs_regional interim.

Helper module (no build()): used by cities.py and states.py, the way the US version used yields.py.

Everything here is a lookup of a real CBS StatLine figure (table 70072ned, "Regionale kerncijfers Nederland") or a
simple ratio of two of them. What cannot be computed from the data on disk stays None (never 0):

* The five yields. The US version builds Food, Production, Science and Culture from jobs by industry and Gold from
  GDP. Those inputs come from `cbs_economy`, which is not loaded, so only Food has a real Dutch stand-in
  (hectares of agricultural land, `AgrarischTerrein_227`). Production, Gold, Science and Culture are None.
* employed, median_income, median_rent, unemployment, rent_burden, gdp, jobs: None (income, jobs and GDP tables
  are not loaded; `Werkloosheid_128` is a count whose definition is not confirmed, and there is no labour-force base
  to turn it into a rate).
* home_value is the average WOZ value of homes (a municipal tax valuation, x 1 000 euro in the table), not a median
  sale price.

Population growth is population(end) / population(end - GROWTH_SPAN) - 1 on the same borders: a figure of an earlier
year is used only when the region's total area (`TotaleOppervlakte_217`) is unchanged to within AREA_TOLERANCE, so
a municipal merger or border change (Amsterdam and Weesp, Purmerend and Beemster, Tilburg) gives None, never a
guess. A growth beyond MAX_GROWTH is also None.
"""

from __future__ import annotations

POP = "TotaleBevolking_1"  # inhabitants on 1 January
AREA = "TotaleOppervlakte_217"  # total area incl. water, km2: constant unless the borders change
FARM = "AgrarischTerrein_227"  # agricultural land, hectares (published for some years only)
WOZ = "GemiddeldeWOZWaardeVanWoningen_63"  # average WOZ value of homes, x 1 000 euro
NATION = "NL01"

GROWTH_SPAN = 4  # years, like the ~4-year window of the US version
MAX_GROWTH = 0.25  # |growth| beyond this is not a plausible 4-year change: treated as a border change -> None
AREA_TOLERANCE = 0.005  # a region's area may differ by 0.5% between years (rounding, re-measuring) on the same borders

YIELD_KEYS = ["food", "production", "gold", "science", "culture"]

# Real: food. Everything else is declared here with the reason, so the UI and the Almanac say what is missing.
YIELDS = [
    {
        "key": "food",
        "icon": "y-food",
        "emoji": "🌾",
        "label": "Food",
        "color": "#7fbf3f",
        "unit": "ha",
        "industries": [],
        "description": "Agricultural land in hectares (CBS land use, table 70072ned 'Agrarisch terrein'), the latest "
        "year published. Stands in for farm workers, which are not loaded yet. Blank where the municipality's "
        "borders changed since that year.",
    },
    {
        "key": "production",
        "icon": "y-production",
        "emoji": "⚙️",
        "label": "Production",
        "color": "#d9823b",
        "unit": "workers",
        "industries": [],
        "description": "Not available yet: needs jobs by industry (CBS SBI 2008, source cbs_economy), which is not loaded.",
    },
    {
        "key": "gold",
        "icon": "y-gold",
        "emoji": "💰",
        "label": "Gold",
        "color": "#f2c94c",
        "unit": "usd",  # the key of a currency amount in the app; the amounts are euros
        "industries": [],
        "description": "Not available yet: needs regional GDP in euros (CBS regional accounts, source cbs_economy), "
        "which is not loaded.",
    },
    {
        "key": "science",
        "icon": "y-science",
        "emoji": "🔬",
        "label": "Science",
        "color": "#4fa3e0",
        "unit": "workers",
        "industries": [],
        "description": "Not available yet: needs jobs by industry (CBS SBI 2008, source cbs_economy), which is not loaded.",
    },
    {
        "key": "culture",
        "icon": "y-culture",
        "emoji": "🎭",
        "label": "Culture",
        "color": "#b07ce0",
        "unit": "workers",
        "industries": [],
        "description": "Not available yet: needs jobs by industry (CBS SBI 2008, source cbs_economy), which is not loaded.",
    },
]

YIELD_CAVEAT = (
    "Only Food is filled (agricultural land in hectares, CBS 70072ned). Production, Gold, Science and Culture are "
    "null because the CBS regional accounts and jobs-by-industry tables (source cbs_economy) are not loaded; "
    "median income, rent, employment, unemployment and GDP are null for the same reason."
)


def num(v):
    """v as a float if it is a finite number, else None (also for bools and strings)."""
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v else None


class Regional:
    """Lookups into the cbs_regional interim: `Regional(load_interim("cbs_regional"))`."""

    def __init__(self, interim: dict, span: int = GROWTH_SPAN):
        self.regio = interim["regio"]
        self.end = int(interim["year"])
        years = {int(y) for y in interim.get("pop_years") or []}
        self.base = self.end - span if self.end - span in years else None

    # --- raw access
    def value(self, code: str, year: int, col: str):
        return num((self.regio.get(code, {}).get(str(year)) or {}).get(col))

    def same_borders(self, code: str, year: int) -> bool:
        """True when the region's total area in `year` equals its area in the end year (to AREA_TOLERANCE)."""
        a, b = self.value(code, year, AREA), self.value(code, self.end, AREA)
        return a is not None and b is not None and b > 0 and abs(a / b - 1) <= AREA_TOLERANCE

    # --- figures
    def population(self, code: str, year: int | None = None):
        v = self.value(code, self.end if year is None else year, POP)
        return int(round(v)) if v else None

    def growth(self, code: str) -> tuple[float | None, str | None]:
        """(growth or None, reason when None) over [base, end]."""
        if self.base is None:
            return None, "no population estimate for the baseline year"
        end, base = self.population(code), self.population(code, self.base)
        if not end:
            return None, "no population in the end year"
        if not base:
            return None, f"not a municipality in {self.base} (formed since)"
        if not self.same_borders(code, self.base):
            return None, f"borders changed since {self.base}"
        g = end / base - 1
        if abs(g) > MAX_GROWTH:
            return None, f"|growth| > {MAX_GROWTH:.0%}"
        return round(g, 4), None

    def pop_series(self, code: str) -> dict | None:
        """{"2020": inhabitants, ...} on today's borders: a year with no figure, or from before a border change, is
        None. The whole series is None when no year has a figure."""
        years = sorted(int(y) for y in self.regio.get(code, {}))
        out = {}
        for y in years:
            p = self.population(code, y)
            out[str(y)] = p if p and (y == self.end or self.same_borders(code, y)) else None
        return out if any(v is not None for v in out.values()) else None

    def farmland(self, code: str):
        """(hectares, year): the latest year <= end with a figure on today's borders, else (None, None)."""
        for y in range(self.end, self.end - 12, -1):
            v = self.value(code, y, FARM)
            if v is not None and v > 0 and (y == self.end or self.same_borders(code, y)):
                return int(round(v)), y
        return None, None

    def home_value(self, code: str):
        """Average WOZ value of homes in euros (the table gives thousands of euros)."""
        v = self.value(code, self.end, WOZ)
        return int(round(v * 1000)) if v else None

    def land_km2(self, code: str):
        return self.value(code, self.end, "Land_218")

    def economy(self, code: str) -> dict:
        """The economic shape shared by a city, a state and nation.json "nation" (see DATA_CONTRACTS.md)."""
        farm, _ = self.farmland(code)
        g, _ = self.growth(code)
        return {
            "population": self.population(code),
            "yields": {"food": farm, "production": None, "gold": None, "science": None, "culture": None},
            "jobs": {},
            "employed": None,
            "median_income": None,
            "median_rent": None,
            "home_value": self.home_value(code),
            "unemployment": None,
            "rent_burden": None,
            "gdp": None,
            "gdp_year": None,
            "gdp_by_industry": None,
            "gdp_undisclosed": None,
            "gdp_estimated": None,
            "growth": g,
            "growth_years": [self.base, self.end] if self.base is not None else None,
        }
