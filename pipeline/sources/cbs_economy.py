"""CBS StatLine Regional Economic Accounts (GVA 85925NED) & Employee Jobs by SBI 2008 (83582NED).

Facts read from the tables' own metadata (DataProperties / TableInfos, cached as *_props.json / *_info.json):

* 85925NED "Productieproces; bedrijfstak en regio, nationale rekeningen": BrutoToegevoegdeWaardeBasisprijzen_3 is the
  gross value added at basic prices in current prices, unit "mln euro". It is value added, not GDP (the table calls
  it a component of the bbp). Regions: NL01, 5 landsdelen (LD), 12 provinces (PV), 40 COROP (CR), 19 CP; no
  municipalities. Years 1995-2023 (2024 is due December 2026).
* 83582NED "Banen van werknemers in december; SBI2008, regio": BanenVanWerknemersInDecember_1, unit "x 1 000" with
  1 decimal. The average number of employee jobs in December of employees of companies and institutions, on the
  municipal division of the chosen year, counted where the work is done (see the table's description). Regions: NL, PV,
  CR, AM and ~465 municipality codes (GM; those of earlier years have no value in a later year). Years 2010-2025.

How the CBS OData API limits queries (see the helpers in pipeline/core/source.py): a $filter is applied to dimension
columns only and a query that matches 10,000 records or more is refused. The jobs table is 28 SBI rows x 566 regions per
year (15,848 records), so each year is fetched as four queries: NL + provinces + COROP, and three blocks of municipality
codes (GM00-GM03, GM04-GM07, GM08-GM09 + GM1), each well below the limit.
"""

from __future__ import annotations

import json
import re

from ..core.source import (
    Source,
    SourceInfo,
    odata_all,
    odata_any,
    odata_check_columns,
    odata_periods,
    odata_startswith,
    odata_unit_factor,
    odata_url,
)

BASE = "https://opendata.cbs.nl/ODataApi/odata"

GDP_TABLE = "85925NED"
JOBS_TABLE = "83582NED"
GDP_COL = "BrutoToegevoegdeWaardeBasisprijzen_3"
JOBS_COL = "BanenVanWerknemersInDecember_1"
GDP_YEARS = (2022, 2023)
JOBS_YEARS = (2024, 2025)

# The key of the all-activities total in both tables, and the regions that are kept.
SBI_TOTAL = "T001081"
NATION = "NL01"

# Jobs, per year: the regions of each query. Each is far below CBS's 10,000-record limit
# (28 SBI rows x regions; the biggest block, GM00-GM03, is about 4,700 records).
JOBS_BLOCKS: dict[str, list[str]] = {
    "nlpvcr": ["NL01", "PV", "CR"],  # the nation, every province, every COROP
    "gm_a": ["GM00", "GM01", "GM02", "GM03"],
    "gm_b": ["GM04", "GM05", "GM06", "GM07"],
    "gm_c": ["GM08", "GM09", "GM1"],
}


def jobs_region_filter(prefixes: list[str]) -> str:
    """The RegioS clause of one jobs query: every entry is a code prefix (RegioS keys are space padded, so 'NL01'
    must be matched with startswith, not eq)."""
    return odata_any([odata_startswith("RegioS", p) for p in prefixes])


def jobs_filter(year: int, prefixes: list[str]) -> str:
    return odata_all([odata_periods([year]), jobs_region_filter(prefixes)])


def sbi_sections(titles: dict[str, str]) -> dict[str, str]:
    """SBI 2008 single-letter sections ('A Landbouw ...' -> {key: 'A'}). The other rows are aggregates ('B-E', 'G-I',
    'A-U' = all activities) that double count the sections, so sums must use these rows only."""
    out = {}
    for key, title in titles.items():
        m = re.match(r"^([A-U]) ", title)
        if m:
            out[key] = m.group(1)
    return out


def _year(period: str) -> int:
    """'2025JJ00' -> 2025."""
    return int(period[:4])


class CbsEconomy(Source):
    info = SourceInfo(
        id="cbs_economy",
        title="CBS Regional Accounts (Gross Value Added) & Jobs by SBI 2008 Industry",
        publisher="Statistics Netherlands (CBS)",
        homepage="https://opendata.cbs.nl/",
        license="CC BY 4.0",
        description="Official regional Gross Value Added at basic prices (million EUR, table 85925NED, a component of GDP) "
        "by SBI 2008 industry for provinces and COROP regions, plus employee jobs by SBI 2008 sector and "
        "municipality/COROP/province (83582NED).",
        used_for=["Gold yield (regional GDP in EUR)", "GDP by industry", "Yields & Districts (SBI 2008 jobs)"],
    )

    def fetch(self, force=False):
        # Table metadata first (units, definitions, and a check that the columns used still exist).
        for tid, prefix, cols in ((GDP_TABLE, "gdp", [GDP_COL]), (JOBS_TABLE, "jobs", [JOBS_COL])):
            self.download(odata_url(BASE, tid, "TableInfos"), f"{prefix}_info.json", force=force)
            props = self.download(odata_url(BASE, tid, "DataProperties"), f"{prefix}_props.json", force=force)
            odata_check_columns(json.loads(props.read_text(encoding="utf-8")).get("value", []), cols, tid)

        # 85925NED: the latest years. 2 years x 27 SBI x 77 regions is ~4,000 records: one query.
        self.download(odata_url(BASE, GDP_TABLE, "BedrijfstakkenBranchesSBI2008"), "gdp_sbi.json", force=force)
        self.download(odata_url(BASE, GDP_TABLE, "RegioS"), "gdp_regios.json", force=force)
        self.download_odata_pages(
            odata_url(BASE, GDP_TABLE, "TypedDataSet", odata_periods(list(GDP_YEARS))), "gdp", force=force
        )

        # 83582NED: one query per year and block of regions (jobs_y2025_gm_a_000.json ...); see the module docstring.
        self.download(odata_url(BASE, JOBS_TABLE, "BedrijfstakkenBranchesSBI2008"), "jobs_sbi.json", force=force)
        self.download(odata_url(BASE, JOBS_TABLE, "RegioS"), "jobs_regios.json", force=force)
        for year in JOBS_YEARS:
            for block, prefixes in JOBS_BLOCKS.items():
                self.download_odata_pages(
                    odata_url(BASE, JOBS_TABLE, "TypedDataSet", jobs_filter(year, prefixes)),
                    f"jobs_y{year}_{block}",
                    force=force,
                )

    def _rows(self, prefix: str) -> tuple[list[dict], list[str]]:
        files = sorted(self.raw_dir.glob(f"{prefix}_*.json"))
        # Data pages end in _<number>.json; dimension / metadata files (_sbi, _regios, _props, _info) do not.
        data_files = [p for p in files if p.stem.split("_")[-1].isdigit()]
        rows = []
        for p in data_files:
            rows.extend(json.loads(p.read_text(encoding="utf-8")).get("value", []))
        return rows, [p.name for p in data_files]

    def _json(self, name: str, used: list[str]) -> list[dict]:
        used.append(name)
        return json.loads((self.raw_dir / name).read_text(encoding="utf-8")).get("value", [])

    @staticmethod
    def _column(props: list[dict], key: str) -> dict:
        return next(p for p in props if (p.get("Key") or "").strip() == key)

    def process(self):
        gdp_rows, gdp_fs = self._rows("gdp")
        jobs_rows, jobs_fs = self._rows("jobs")
        used = [*gdp_fs, *jobs_fs]

        gdp_sbi = {x["Key"].strip(): x["Title"].strip() for x in self._json("gdp_sbi.json", used)}
        jobs_sbi = {x["Key"].strip(): x["Title"].strip() for x in self._json("jobs_sbi.json", used)}
        gdp_regions = {x["Key"].strip(): x["Title"].strip() for x in self._json("gdp_regios.json", used)}
        jobs_regions = {x["Key"].strip(): x["Title"].strip() for x in self._json("jobs_regios.json", used)}
        gdp_props = self._json("gdp_props.json", used)
        jobs_props = self._json("jobs_props.json", used)
        gdp_info = self._json("gdp_info.json", used)[0]
        jobs_info = self._json("jobs_info.json", used)[0]

        # The scale comes from the table's own metadata, never assumed (85925NED: "mln euro", 83582NED: "x 1 000").
        gdp_col, jobs_col = self._column(gdp_props, GDP_COL), self._column(jobs_props, JOBS_COL)
        gdp_scale, jobs_scale = odata_unit_factor(gdp_col["Unit"]), odata_unit_factor(jobs_col["Unit"])

        # Newest year with a value for the nation
        gdp_years = sorted({_year(r["Perioden"]) for r in gdp_rows if r.get(GDP_COL) is not None})
        gdp_year = gdp_years[-1] if gdp_years else GDP_YEARS[-1]
        gdp_data: dict[str, dict[str, float]] = {}
        for r in gdp_rows:
            if _year(r["Perioden"]) != gdp_year:
                continue
            code = (r.get("RegioS") or "").strip()
            if not (code == NATION or code.startswith(("LD", "PV", "CR"))):
                continue
            val = r.get(GDP_COL)
            if val is not None:
                gdp_data.setdefault(code, {})[(r.get("BedrijfstakkenBranchesSBI2008") or "").strip()] = float(val) * gdp_scale

        jobs_years = sorted({_year(r["Perioden"]) for r in jobs_rows if r.get(JOBS_COL) is not None})
        jobs_year = jobs_years[-1] if jobs_years else JOBS_YEARS[-1]
        jobs_data: dict[str, dict[str, int]] = {}
        for r in jobs_rows:
            if _year(r["Perioden"]) != jobs_year:
                continue
            code = (r.get("RegioS") or "").strip()
            if not (code == NATION or code.startswith(("PV", "CR", "GM"))):
                continue
            val = r.get(JOBS_COL)
            if val is not None:
                jobs_data.setdefault(code, {})[(r.get("BedrijfstakkenBranchesSBI2008") or "").strip()] = round(float(val) * jobs_scale)

        gdp_secs, jobs_secs = sbi_sections(gdp_sbi), sbi_sections(jobs_sbi)
        checks = {
            "gdp": _consistency(gdp_data, gdp_secs, SBI_TOTAL, gdp_regions, 0.5 * gdp_scale),
            "jobs": _consistency(jobs_data, jobs_secs, SBI_TOTAL, jobs_regions, 0.05 * jobs_scale),
        }
        for name, c in checks.items():
            for problem in c["problems"]:
                print(f"    ! cbs_economy {name}: {problem}")

        return {
            "vintage": f"CBS Regional Accounts {gdp_year} & SBI Jobs {jobs_year}",
            "_files": used,
            "gdp_year": gdp_year,
            "jobs_year": jobs_year,
            "gdp_years_available": gdp_years,
            "jobs_years_available": jobs_years,
            # what the numbers are, from the table metadata
            "gdp_measure": {
                "table": GDP_TABLE,
                "column": GDP_COL,
                "title": gdp_col["Title"],
                "unit_in_table": gdp_col["Unit"],
                "unit_in_data": "EUR (the table's million euro x 1e6), current prices",
                "description": gdp_col.get("Description", "").replace("\r\n", " ").strip(),
                "table_title": gdp_info["Title"],
                "modified": gdp_info["Modified"],
            },
            "jobs_measure": {
                "table": JOBS_TABLE,
                "column": JOBS_COL,
                "title": jobs_col["Title"],
                "unit_in_table": jobs_col["Unit"],
                "unit_in_data": "jobs (the table's x 1 000 times 1000, rounded)",
                "description": jobs_col.get("Description", "").replace("\r\n", " ").strip(),
                "table_title": jobs_info["Title"],
                "modified": jobs_info["Modified"],
            },
            "sbi_total_key": SBI_TOTAL,
            "gdp_sbi": gdp_sbi,
            "jobs_sbi": jobs_sbi,
            "gdp_sbi_sections": gdp_secs,  # {key: letter}: the non-overlapping SBI sections A..U
            "jobs_sbi_sections": jobs_secs,
            "gdp_regions": gdp_regions,
            "jobs_regions": jobs_regions,
            "gdp": gdp_data,
            "jobs": jobs_data,
            "checks": checks,
        }


UNALLOCATED = ("niet in te delen", "extra-regio")


def _consistency(
    data: dict[str, dict], sections: dict[str, str], total_key: str, titles: dict[str, str], cell_rounding: float = 0.0
) -> dict:
    """Cross-checks of {region: {sbi key: value}}: provinces / COROP / municipalities vs the nation, and the SBI
    sections vs the all-activities total per region. Differences are reported, never corrected.

    Regions CBS titles 'Niet in te delen' (not allocable) or 'Extra-Regio' are not part of a level's sum; their
    totals are listed under "unallocated" (the nation = its regions + these). `cell_rounding` is the rounding error to
    expect per table cell (half the last published decimal, in the data's unit): a section sum may differ from the
    total by that much per section."""
    problems: list[str] = []

    def total(code):
        return (data.get(code) or {}).get(total_key)

    unalloc = {c: total(c) for c in data if any(w in titles.get(c, "").lower() for w in UNALLOCATED) and total(c) is not None}
    nl = total(NATION)

    def level_sum(prefix):
        codes = [c for c in data if c.startswith(prefix) and c not in unalloc and total(c) is not None]
        return len(codes), sum(total(c) for c in codes)

    out: dict = {"nation_total": nl, "unallocated": unalloc}
    for prefix, label in (("PV", "provinces"), ("CR", "corop"), ("GM", "municipalities")):
        n, s = level_sum(prefix)
        if n:
            out[f"{label}_n"] = n
            out[f"{label}_sum"] = s
            # the nation is its allocated regions plus (at most) the unallocated total, to rounding
            if nl and abs(s / nl - 1) > 0.002 and abs((s + sum(v for c, v in unalloc.items() if c.startswith(("LD", prefix)))) / nl - 1) > 0.002:
                problems.append(f"{label} sum differs from the nation by {s / nl - 1:+.2%}")
    # sections vs total: only for regions where every section has a value (an empty cell is a null in the table: not
    # published or not applicable; such regions are counted, not compared)
    worst, compared, suppressed = 0.0, 0, 0
    for code, by_sbi in data.items():
        tot = by_sbi.get(total_key)
        if not tot:
            continue
        if any(k not in by_sbi for k in sections):
            suppressed += 1
            continue
        compared += 1
        diff = abs(sum(by_sbi[k] for k in sections) - tot)
        if diff > cell_rounding * len(sections):
            worst = max(worst, diff / tot)
    out["sections_compared"] = compared
    out["regions_with_missing_sections"] = suppressed
    out["worst_section_sum_vs_total"] = round(worst, 4)
    if worst > 0.02:
        problems.append(f"sections add up to the total only within {worst:.1%} in the worst region")
    out["problems"] = problems
    return out
