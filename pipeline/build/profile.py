"""The Dutch economic profile of a region, read from cbs_regional and (when present) cbs_economy.

Helper module (no build()): used by cities.py and states.py, the way the US version used yields.py.

Everything here is a lookup of a real CBS StatLine figure or a simple ratio of two of them. What cannot be computed
from the data on disk stays None (never 0):

* Yields:
  - When `cbs_economy` is loaded: Food (agriculture employee jobs, SBI A), Production (industry, mining, energy/water
    and construction employee jobs, SBI B-F), Science (information & specialist business services, SBI J + M), and
    Culture (culture, sport & recreation, SBI R) come from CBS 83582NED (employee jobs, counted where the work is done);
    Gold comes from CBS 85925NED (Gross Value Added at basic prices in EUR) directly for NL01, provinces and COROP
    regions, and for municipalities via COROP GVA disaggregated by municipal employee job shares per SBI sector.
  - Without `cbs_economy`: Food falls back to hectares of agricultural land (`AgrarischTerrein_227` from 70072ned),
    and the other yields stay None.
* `employed` is total employee jobs (`T001081`, 83582NED) when `cbs_economy` is loaded (matching the denominator of
  `jobs` shares and Location Quotients), else ILO employed residents (`WerkzameBeroepsbevolking_3`, 86271NED) if present.
* `unemployment` is the ILO unemployment rate (86271NED `Werkloosheidspercentage_13` / 100).
* `median_income` is median disposable household income in EUR (86380NED `MediaanBesteedbaarInkomen_6` * 1000).
* `home_value` is the average WOZ value of homes (70072ned `GemiddeldeWOZWaardeVanWoningen_63` * 1000).
* `median_rent` and `rent_burden` have no municipal CBS table in this dataset and stay None.

Population growth is population(end) / population(end - GROWTH_SPAN) - 1 on the same borders: a figure of an earlier
year is used only when the region's total area (`TotaleOppervlakte_217`) is unchanged to within AREA_TOLERANCE, so
a municipal merger or border change gives None, never a guess. A growth beyond MAX_GROWTH is also None.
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
# Pre-merger municipal constituent sets (through 2022) so merged cities keep exact constant-border population growth:
# GM0363 Amsterdam annexed GM0457 Weesp (March 2022, reported separately through Jan 2022);
# GM1992 Voorne aan Zee formed Jan 2023 from GM0501 Brielle + GM0530 Hellevoetsluis + GM0614 Westvoorne.
MERGER_BASELINE = {
    "GM0363": ("GM0363", "GM0457"),
    "GM1992": ("GM0501", "GM0530", "GM0614"),
}

YIELD_KEYS = ["food", "production", "gold", "science", "culture"]

# CBS SBI 2008 section codes (in 85925NED and 83582NED) -> app industry keys (matching web/js/icons.js i-*).
SBI_TOTAL = "T001081"
SBI_INDUSTRIES = [
    ("agriculture", ("301000",), "Agriculture, forestry & fishing (SBI A)"),
    ("mining", ("305700",), "Mining & quarrying (SBI B)"),
    ("manufacturing", ("307500",), "Manufacturing (SBI C)"),
    ("utilities", ("346600", "348000"), "Energy, water & waste utilities (SBI D–E)"),
    ("construction", ("350000",), "Construction (SBI F)"),
    ("retail", ("354200",), "Wholesale & retail trade (SBI G)"),
    ("transportation", ("383100",), "Transport & warehousing (SBI H)"),
    ("accommodation", ("389100",), "Accommodation & food services (SBI I)"),
    ("information", ("391600",), "Information & communication (SBI J)"),
    ("finance", ("396300",), "Financial services (SBI K)"),
    ("real_estate", ("402000",), "Real estate (SBI L)"),
    ("professional", ("403300",), "Specialist business services (SBI M)"),
    ("admin", ("410200",), "Renting & business support (SBI N)"),
    ("public_admin", ("417400",), "Public administration (SBI O)"),
    ("education", ("419000",), "Education (SBI P)"),
    ("health", ("422400",), "Health & social care (SBI Q)"),
    ("arts", ("428100",), "Culture, sport & recreation (SBI R)"),
    ("other", ("435500", "440000", "440900"), "Other services & households (SBI S–U)"),
]
INDUSTRY_LABELS = {k: label for k, _, label in SBI_INDUSTRIES}

# Fallback yields when cbs_economy is not loaded.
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

ECON_YIELDS = [
    {
        "key": "food",
        "icon": "y-food",
        "emoji": "🌾",
        "label": "Food",
        "color": "#7fbf3f",
        "unit": "workers",
        "industries": ["agriculture"],
        "description": "Employee jobs in agriculture, forestry & fishing (CBS 83582NED, SBI 2008 A), counted where the "
        "work is done (excludes self-employed farmers). Blank where CBS suppresses the municipal sector.",
    },
    {
        "key": "production",
        "icon": "y-production",
        "emoji": "⚙️",
        "label": "Production",
        "color": "#d9823b",
        "unit": "workers",
        "industries": ["manufacturing", "construction", "mining", "utilities"],
        "description": "Employee jobs in manufacturing, mining, energy/water utilities and construction (CBS 83582NED, "
        "SBI 2008 B–F), counted where the work is done. Blank where CBS suppresses a component.",
    },
    {
        "key": "gold",
        "icon": "y-gold",
        "emoji": "💰",
        "label": "Gold",
        "color": "#f2c94c",
        "unit": "usd",  # the key of a currency amount in the app; the amounts are euros
        "industries": [],
        "description": "Gross value added at basic prices per year in current euros (CBS regional accounts 85925NED, "
        "a component of GDP), counted where the work is done. Direct for the nation and provinces; for cities "
        "(municipalities), estimated by disaggregating their COROP region's GVA by SBI 2008 workplace job shares "
        "(CBS 83582NED).",
    },
    {
        "key": "science",
        "icon": "y-science",
        "emoji": "🔬",
        "label": "Science",
        "color": "#4fa3e0",
        "unit": "workers",
        "industries": ["information", "professional"],
        "description": "Employee jobs in information & communication and specialist business services (research, "
        "engineering, consultancy, IT; CBS 83582NED, SBI 2008 J + M), counted where the work is done.",
    },
    {
        "key": "culture",
        "icon": "y-culture",
        "emoji": "🎭",
        "label": "Culture",
        "color": "#b07ce0",
        "unit": "workers",
        "industries": ["arts"],
        "description": "Employee jobs in culture, sport & recreation (CBS 83582NED, SBI 2008 R), counted where the "
        "work is done.",
    },
]

YIELD_CAVEAT = (
    "Only Food is filled (agricultural land in hectares, CBS 70072ned). Production, Gold, Science and Culture are "
    "null because the CBS regional accounts and jobs-by-industry tables (source cbs_economy) are not loaded; "
    "median income, rent, employment, unemployment and GDP are null for the same reason."
)

ECON_CAVEAT = (
    "Yields count employee jobs (CBS 83582NED, excluding the self-employed) where the work is done; Gold is Gross "
    "Value Added at basic prices (CBS 85925NED), direct for provinces and estimated for cities by splitting COROP "
    "regional GVA by municipal SBI 2008 job shares (CBS 83582NED). Median rent and rent burden remain null."
)


def num(v):
    """v as a float if it is a finite number, else None (also for bools and strings)."""
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v else None


def _recover_sbi(raw: dict) -> dict[str, float]:
    """Copy SBI section values and fill exact single-missing identities from CBS sub-aggregates."""
    out = dict(raw)
    # B-E (300002) = B (305700) + C (307500) + D (346600) + E (348000)
    be = ("305700", "307500", "346600", "348000")
    if out.get("300002") is not None:
        miss = [k for k in be if out.get(k) is None]
        if len(miss) == 1:
            out[miss[0]] = max(0, out["300002"] - sum(out[k] for k in be if k != miss[0]))
    # O-Q (300012) = O (417400) + P (419000) + Q (422400)
    oq = ("417400", "419000", "422400")
    if out.get("300012") is not None:
        miss = [k for k in oq if out.get(k) is None]
        if len(miss) == 1:
            out[miss[0]] = max(0, out["300012"] - sum(out[k] for k in oq if k != miss[0]))
    return out


def _map_industries(raw: dict | None, *, is_gdp: bool = False) -> dict[str, int | float | None]:
    """Map raw CBS SBI codes -> {app_industry_key: value} (omitting suppressed/missing keys)."""
    if not raw:
        return {}
    rec = _recover_sbi(raw)
    out: dict[str, int | float | None] = {}
    for key, codes, _ in SBI_INDUSTRIES:
        if key == "utilities":
            # D + E can be recovered together from B-E - B - C even if both D and E are suppressed individually.
            if rec.get("346600") is not None and rec.get("348000") is not None:
                val = rec["346600"] + rec["348000"]
            elif rec.get("300002") is not None and rec.get("305700") is not None and rec.get("307500") is not None:
                val = max(0, rec["300002"] - rec["305700"] - rec["307500"])
            else:
                val = None
        elif key == "other":
            vals = [rec.get(c) for c in codes if rec.get(c) is not None]
            val = sum(vals) if rec.get("435500") is not None else None
        else:
            val = rec.get(codes[0])
        if val is not None:
            out[key] = round(val) if is_gdp else int(round(val))
    return out


def _disaggregate_corop_gdp(
    econ: dict, corop: str | None, raw_jobs: dict
) -> tuple[int | None, int | None, dict[str, int] | None, int | None, list[str] | None]:
    """Estimate municipal GVA from its parent COROP region's GVA scaled by municipal SBI 2008 employee job shares."""
    if not corop or not raw_jobs:
        return None, None, None, None, None
    cr_gdp_raw = (econ.get("gdp") or {}).get(corop)
    if not cr_gdp_raw or num(cr_gdp_raw.get(SBI_TOTAL)) is None:
        return None, None, None, None, None

    cr_jobs_raw = (econ.get("jobs") or {}).get(corop) or {}
    m_jobs = _map_industries(raw_jobs, is_gdp=False)
    m_tot_jobs = num(raw_jobs.get(SBI_TOTAL))
    if m_tot_jobs is None and not m_jobs:
        return None, None, None, None, None

    cr_gdp = _map_industries(cr_gdp_raw, is_gdp=True)
    cr_jobs = _map_industries(cr_jobs_raw, is_gdp=False)
    cr_tot_jobs = num(cr_jobs_raw.get(SBI_TOTAL))
    tot_share = min(1.0, m_tot_jobs / cr_tot_jobs) if (cr_tot_jobs and cr_tot_jobs > 0 and m_tot_jobs is not None) else 0.0

    gdp_ind: dict[str, int] = {}
    for key, _, _ in SBI_INDUSTRIES:
        if key not in cr_gdp:
            continue
        if key in m_jobs and cr_jobs.get(key, 0) > 0:
            share = min(1.0, m_jobs[key] / cr_jobs[key])
        elif key in m_jobs and m_jobs[key] == 0:
            share = 0.0
        else:
            share = tot_share
        gdp_ind[key] = round(cr_gdp[key] * share)

    cr_total = num(cr_gdp_raw[SBI_TOTAL])
    missing_ind = len(gdp_ind) < len(SBI_INDUSTRIES)
    cr_und = max(0.0, cr_total - sum(cr_gdp.values())) if (missing_ind and cr_total is not None) else 0.0
    gdp_und = round(cr_und * tot_share) if missing_ind and cr_und > 0 else None
    gdp = sum(gdp_ind.values()) + (gdp_und or 0)
    gdp_est = sorted(gdp_ind.keys())
    return gdp, econ.get("gdp_year"), gdp_ind, gdp_und, gdp_est


class Regional:
    """Lookups into the cbs_regional interim (and optional cbs_economy interim)."""

    def __init__(self, interim: dict, span: int = GROWTH_SPAN, econ: dict | None = None, corop_of: dict[str, str] | None = None):
        self.regio = interim["regio"]
        self.income = interim.get("income") or {}
        self.labour = interim.get("labour") or {}
        self.edu = interim.get("edu") or {}
        self.occ = interim.get("occ") or {}
        self.occ_total_key = interim.get("occ_total_key") or "T001014"
        self.kwb_prev = interim.get("kwb_prev") or {}
        self.years = interim.get("years") or {}
        self.econ = econ
        self.corop_of = corop_of or {}
        self.end = int(interim["year"])
        years = {int(y) for y in interim.get("pop_years") or []}
        self.base = self.end - span if self.end - span in years else None

    # --- raw access
    def value(self, code: str, year: int, col: str):
        return num((self.regio.get(code, {}).get(str(year)) or {}).get(col))

    def _constituents(self, code: str, year: int) -> tuple[str, ...] | None:
        """Constituent pre-merger codes when `code` did not yet reflect the merger in `year`."""
        parts = MERGER_BASELINE.get(code)
        if not parts:
            return None
        # Only aggregate pre-merger records when `year` differs from end year and at least one absorbed
        # predecessor has its own area record for `year`.
        if year != self.end and any(self.value(p, year, AREA) is not None for p in parts if p != code):
            if all(self.value(p, year, AREA) is not None and self.value(p, year, POP) is not None for p in parts):
                return parts
        return None

    def same_borders(self, code: str, year: int) -> bool:
        """True when the region's total area in `year` equals its area in the end year (to AREA_TOLERANCE)."""
        parts = self._constituents(code, year)
        a = sum(self.value(p, year, AREA) for p in parts) if parts else self.value(code, year, AREA)
        b = self.value(code, self.end, AREA)
        return a is not None and b is not None and b > 0 and abs(a / b - 1) <= AREA_TOLERANCE

    # --- figures
    def population(self, code: str, year: int | None = None):
        y = self.end if year is None else year
        parts = self._constituents(code, y)
        if parts:
            v = sum(self.value(p, y, POP) for p in parts)
        else:
            v = self.value(code, y, POP)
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

    def median_income(self, code: str) -> int | None:
        """Median disposable household income in euros (86380NED gives thousands of euros)."""
        v = num((self.income.get(code) or {}).get("MediaanBesteedbaarInkomen_6"))
        return int(round(v * 1000)) if v is not None and v > 0 else None

    def unemployment(self, code: str) -> float | None:
        """ILO unemployment rate as a 0..1 fraction (86271NED gives percent)."""
        v = num((self.labour.get(code) or {}).get("Werkloosheidspercentage_13"))
        return round(v / 100, 4) if v is not None and 0 <= v <= 100 else None

    def employed_residents(self, code: str) -> int | None:
        """ILO employed residents 15–75 (86271NED gives thousands)."""
        v = num((self.labour.get(code) or {}).get("WerkzameBeroepsbevolking_3"))
        return int(round(v * 1000)) if v is not None and v >= 0 else None

    def poverty(self, code: str) -> float | None:
        """Share of persons in poverty (CBS KWB 85984NED PersonenInArmoede_81, % -> 0..1)."""
        v = num((self.kwb_prev.get(code) or {}).get("PersonenInArmoede_81"))
        return round(v / 100, 4) if v is not None and 0 <= v <= 100 else None

    def edu_high(self, code: str) -> float | None:
        """Share of residents 15–75 with HBO or WO degree (CBS 85525NED k_3HboWo_4, % -> 0..1)."""
        v = num((self.edu.get(code) or {}).get("k_3HboWo_4"))
        return round(v / 100, 4) if v is not None and 0 <= v <= 100 else None

    def tech_occ(self, code: str) -> float | None:
        """Share of employed labour force in Technical & ICT occupations (CBS 86277NED A053019 / T001014)."""
        rec = self.occ.get(code) or {}
        tot = num(rec.get(self.occ_total_key))
        tech = num(rec.get("A053019"))
        if tot and tot > 0 and tech is not None and 0 <= tech <= tot:
            return round(tech / tot, 4)
        return None

    def economy(self, code: str) -> dict:
        """The economic shape shared by a city, a state and nation.json "nation" (see DATA_CONTRACTS.md)."""
        g, _ = self.growth(code)
        median_inc = self.median_income(code)
        unemp = self.unemployment(code)

        if self.econ is None:
            farm, _ = self.farmland(code)
            return {
                "population": self.population(code),
                "yields": {"food": farm, "production": None, "gold": None, "science": None, "culture": None},
                "jobs": {},
                "employed": self.employed_residents(code),
                "median_income": median_inc,
                "median_rent": None,
                "home_value": self.home_value(code),
                "unemployment": unemp,
                "rent_burden": None,
                "gdp": None,
                "gdp_year": None,
                "gdp_by_industry": None,
                "gdp_undisclosed": None,
                "gdp_estimated": None,
                "growth": g,
                "growth_years": [self.base, self.end] if self.base is not None else None,
            }

        raw_jobs = (self.econ.get("jobs") or {}).get(code) or {}
        jobs = _map_industries(raw_jobs, is_gdp=False)
        emp_tot = num(raw_jobs.get(SBI_TOTAL))
        employed = int(round(emp_tot)) if emp_tot is not None else self.employed_residents(code)

        raw_gdp = (self.econ.get("gdp") or {}).get(code)
        if raw_gdp and num(raw_gdp.get(SBI_TOTAL)) is not None:
            gdp = round(float(raw_gdp[SBI_TOTAL]))
            gdp_year = self.econ.get("gdp_year")
            gdp_ind = _map_industries(raw_gdp, is_gdp=True)
            missing_ind = len(gdp_ind) < len(SBI_INDUSTRIES)
            gdp_und = max(0, round(gdp - sum(gdp_ind.values()))) if missing_ind else None
            gdp_est = None
        else:
            gdp, gdp_year, gdp_ind, gdp_und, gdp_est = _disaggregate_corop_gdp(
                self.econ, self.corop_of.get(code), raw_jobs
            )

        bf = num(raw_jobs.get("300003"))
        if bf is not None:
            prod = int(round(bf))
        elif all(k in jobs for k in ("manufacturing", "construction", "mining", "utilities")):
            prod = sum(jobs[k] for k in ("manufacturing", "construction", "mining", "utilities"))
        else:
            prod = None

        sci = (jobs["information"] + jobs["professional"]) if "information" in jobs and "professional" in jobs else None
        yields = {
            "food": jobs.get("agriculture"),
            "production": prod,
            "gold": gdp,
            "science": sci,
            "culture": jobs.get("arts"),
        }
        return {
            "population": self.population(code),
            "yields": yields,
            "jobs": jobs,
            "employed": employed,
            "median_income": median_inc,
            "median_rent": None,
            "home_value": self.home_value(code),
            "unemployment": unemp,
            "rent_burden": None,
            "gdp": gdp,
            "gdp_year": gdp_year,
            "gdp_by_industry": gdp_ind,
            "gdp_undisclosed": gdp_und,
            "gdp_estimated": gdp_est,
            "growth": g,
            "growth_years": [self.base, self.end] if self.base is not None else None,
        }
