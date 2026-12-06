"""CBS StatLine regional demographics, housing, income, education, labour, occupations and mobility.

Tables (ids, dimensions and definitions were read from each table's own OData metadata: TableInfos / DataProperties,
which fetch() caches as <prefix>_info.json / <prefix>_props.json and process() copies into the interim's "meta"):

* regio  70072ned  Regionale kerncijfers Nederland, 1995-2026; NL, LD, PV, CR, GM. Population, land use, WOZ, and
                   `Werkloosheid_128` = the number of people receiving a WW (unemployment insurance) benefit on the
                   last day of the period: not the ILO unemployment rate.
* kwb    86165NED  Kerncijfers wijken en buurten 2025. Dimension WijkenEnBuurten; we keep the nation (NL00) and the
                   municipalities (GM). Its income, poverty, education and labour columns are still empty (null) for 2025:
                   CBS publishes them late (see the table's description), so
* kwb_prev 85984NED Kerncijfers wijken en buurten 2024: the same columns of the previous edition, which has them. Use it
                   for municipal poverty (PersonenInArmoede_81), income per inhabitant and income-recipient figures.
* income 86380NED  Inkomen van huishoudens; huishoudenskenmerken, regio (indeling 2026). Dimensions Populatie,
                   KenmerkenVanHuishoudens, RegioS (NL, LD, PV, CR, GM, AM), Perioden 2011-2025 (2025 preliminary).
* edu    85525NED  Bevolking; hoogstbehaald onderwijsniveau en regio. People of 15 to 75 on 1 October.
* occ    86277NED  Werkzame beroepsbevolking; beroep en regio's (indeling 2025): employed labour force by occupation
                   class, unit "x 1 000" (rounded to thousands).
* mob    84710NED  Mobiliteit; per persoon, vervoerwijzen, motieven, regio's: average per person per day / year from
                   the ODiN survey, for NL, 4 landsdelen, 12 provinces and 5 urbanisation classes (no municipalities).
* labour 86271NED  Arbeidsdeelname; regionale indeling 2025 (EBB survey): the ILO labour-force figures including the
                   official unemployment rate (Werkloosheidspercentage_13) for NL, LD, PV, CR, GM and AM.

How the CBS OData API limits queries (see the helpers in pipeline/core/source.py): a $filter is applied to the
dimension columns only (a filter on SoortRegio_2 / Codering_3 is silently ignored, which is why the old KWB query hit
the 10,000-record error), and a query that matches 10,000 records or more is refused. Every query below therefore
filters on dimension keys (WijkenEnBuurten, Populatie, Perioden ...).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from ..core.source import (
    Source,
    SourceInfo,
    odata_all,
    odata_any,
    odata_check_columns,
    odata_key,
    odata_periods,
    odata_startswith,
    odata_unit_factor,
    odata_url,
)

BASE = "https://opendata.cbs.nl/ODataApi/odata"

TABLES = {
    "regio": "70072ned",
    "kwb": "86165NED",
    "kwb_prev": "85984NED",
    "income": "86380NED",
    "edu": "85525NED",
    "occ": "86277NED",
    "mob": "84710NED",
    "labour": "86271NED",
}

# Years fetched (the newest one with a national value is used by process()).
YEARS = (2024, 2025)
REGIO_YEARS = tuple(range(2020, 2027))

# Dimension keys used in the filters (the key lists are in the tables' dimension endpoints).
INCOME_ALL_HOUSEHOLDS = "1050010"  # KenmerkenVanHuishoudens: Particuliere huishoudens (the total)
INCOME_POP_INCL_STUDENTS = "1050010"  # Populatie: Particuliere huishoudens incl. studenten
INCOME_POP_EXCL_STUDENTS = "3000870"  # Populatie: Particuliere huishoudens excl. studenten
EDU_ALL_SEXES = "T001038"
EDU_AGE_15_75 = "52052"
OCC_TOTAL = "T001014"
MOB_COMMUTE = "2030170"  # Reismotieven: Van en naar het werk (2820740 is 'Zakelijk, beroepsmatig', business trips)
MOB_ALL_MOTIVES = "T001080"
MOB_POP_6PLUS = "A048710"
MOB_VALUE = "MW00000"  # Marges: the value itself (not the 95% interval bounds)
LABOUR_ALL_PERSONS = "T009002"

REGIO_COLS = [
    "RegioS", "Perioden", "TotaleBevolking_1", "k_0Tot15Jaar_4", "k_15Tot25Jaar_5",
    "k_25Tot45Jaar_6", "k_45Tot65Jaar_7", "k_65Tot80Jaar_8", "k_80JaarOfOuder_9",
    "Nederland_14", "EuropaExclusiefNederland_15", "BuitenEuropa_16",
    "Bevolkingsdichtheid_27", "GemiddeldeWOZWaardeVanWoningen_63",
    "Koopwoningen_64", "HuurwoningenTotaal_65", "InBezitWoningcorporatie_66",
    "Werkloosheid_128",
    "Akkerbouw_158", "TuinbouwOpenGrond_159", "TuinbouwOnderGlas_160",
    "BlijvendGrasland_161", "NatuurlijkGrasland_162", "TijdelijkGrasland_163",
    "TotaleOppervlakte_217", "Land_218", "BebouwdTerrein_224",
    "Verkeersterrein_223", "SemiBebouwdTerrein_225", "RecreatiefTerrein_226",
    "AgrarischTerrein_227", "NatuurlijkTerrein_228",
]

KWB_WIJK_COLS = ["WijkenEnBuurten", "Codering_3", "AantalInwoners_5"]
KWB_WIJK_BLOCKS = {
    "a": ["WK00", "WK01", "WK02", "WK03"],
    "b": ["WK04", "WK05", "WK06", "WK07"],
    "c": ["WK08", "WK09", "WK1"],
}

KWB_COLS = [
    "WijkenEnBuurten", "Gemeentenaam_1", "SoortRegio_2", "Codering_3", "AantalInwoners_5",
    "k_0Tot15Jaar_8", "k_15Tot25Jaar_9", "k_25Tot45Jaar_10", "k_45Tot65Jaar_11", "k_65JaarOfOuder_12",
    "Nederland_17", "EuropaExclusiefNederland_18", "BuitenEuropa_19",
    "HuishoudensTotaal_29", "GemiddeldeHuishoudensgrootte_33",
    "Bevolkingsdichtheid_34", "Woningvoorraad_35", "GemiddeldeWOZWaardeVanWoningen_39",
    "Koopwoningen_47", "HuurwoningenTotaal_48", "InBezitWoningcorporatie_49",
    "WoningenMetZonnestroom_59", "BasisonderwijsVmboMbo1_67", "HavoVwoMbo24_68", "HboWo_69",
    "WerkzameBeroepsbevolking_70", "Nettoarbeidsparticipatie_71",
    "AantalInkomensontvangers_76", "GemiddeldInkomenPerInkomensontvanger_77", "GemiddeldInkomenPerInwoner_78",
    "k_40PersonenMetLaagsteInkomen_79", "k_20PersonenMetHoogsteInkomen_80",
    "PersonenInArmoede_81", "GemGestandaardiseerdInkomen_83", "MediaanVermogenVanParticuliereHuish_86",
    "PersonenPerSoortUitkeringWW_89", "OppervlakteLand_116", "MateVanStedelijkheid_120",
]


def pages(raw_dir: Path, prefix: str) -> list[Path]:
    """The cached data pages of a prefix: <prefix>_000.json, or <prefix>_y2025_000.json for per-year queries.
    Dimension and metadata files (<prefix>_props.json, <prefix>_dim.json ...) are not data pages."""
    pat = re.compile(rf"^{re.escape(prefix)}(_y\d{{4}})?_\d+\.json$")
    return sorted(p for p in raw_dir.glob(f"{prefix}_*.json") if pat.match(p.name))


def odata_period_of(row: dict) -> int:
    """'2025JJ00' -> 2025."""
    return int(str(row["Perioden"])[:4])


def strip_row(row: dict) -> dict:
    """The row with its string values stripped (CBS pads dimension keys and text with spaces)."""
    return {k: (v.strip() if isinstance(v, str) else v) for k, v in row.items()}


def latest_year(rows: list[dict], col: str, anchor: str = "NL01") -> int | None:
    """The newest year in which `col` has a value for the nation `anchor` (so a year that is only filled for a few
    regions does not win); falls back to the newest year with any value, None if no row has one."""
    anchored = {odata_period_of(r) for r in rows if (r.get("RegioS") or "").strip() == anchor and r.get(col) is not None}
    if anchored:
        return max(anchored)
    anyyear = {odata_period_of(r) for r in rows if r.get(col) is not None}
    return max(anyyear) if anyyear else None


def rows_of_year(rows: list[dict], year: int | None, col: str, **where) -> dict[str, dict]:
    """{region code: stripped row} of one year (rows without a value in `col` left out). `where` keeps only rows
    whose (stripped) fields equal the given values, e.g. Populatie='1050010'."""
    out: dict[str, dict] = {}
    if year is None:
        return out
    for r in rows:
        if odata_period_of(r) != year or r.get(col) is None:
            continue
        s = strip_row(r)
        if any(s.get(k) != v for k, v in where.items()):
            continue
        s["year"] = year
        out[s["RegioS"]] = s
    return out


def column_meta(props: list[dict], keys) -> dict[str, dict]:
    """{column key: {title, unit, description}} of the topic columns `keys`, from a table's DataProperties."""
    keys = set(keys)
    out = {}
    for p in props:
        k = (p.get("Key") or "").strip()
        if k in keys and p.get("Type") == "Topic":
            out[k] = {
                "title": (p.get("Title") or "").strip(),
                "unit": (p.get("Unit") or "").strip(),
                "description": " ".join((p.get("Description") or "").split()),
            }
    return out


class CbsRegional(Source):
    info = SourceInfo(
        id="cbs_regional",
        title="CBS StatLine Regional Key Figures, KWB, Income, Education, Labour, Occupations & Mobility",
        publisher="Statistics Netherlands (CBS)",
        homepage="https://opendata.cbs.nl/",
        license="CC BY 4.0",
        description="Official regional statistics from CBS StatLine: population & growth (70072ned), neighbourhood & "
        "municipal key figures (86165NED), household income (86380NED), educational attainment (85525NED), "
        "labour-force participation and unemployment (86271NED), occupations (86277NED), and commute travel modes "
        "(84710NED).",
        used_for=[
            "Population, growth, density, age & origin",
            "Income, WOZ home value, poverty & housing tenure",
            "Higher education, labour participation, unemployment, occupations & commute modes",
            "Agricultural & urban municipal land shares",
        ],
    )

    # ---------------------------------------------------------------- fetch
    def _meta_files(self, prefix: str, columns: list[str] | None, force: bool) -> None:
        tid = TABLES[prefix]
        self.download(odata_url(BASE, tid, "TableInfos"), f"{prefix}_info.json", force=force)
        props = self.download(odata_url(BASE, tid, "DataProperties"), f"{prefix}_props.json", force=force)
        if columns:
            odata_check_columns(json.loads(props.read_text(encoding="utf-8")).get("value", []), columns, tid)

    def fetch(self, force=False):
        # 1. 70072ned: 2020..2026 for every region (the filter is on Perioden only: ~2 000 records per year)
        self._meta_files("regio", REGIO_COLS, force)
        self.download_odata_pages(
            odata_url(BASE, TABLES["regio"], "TypedDataSet", odata_periods(list(REGIO_YEARS)), REGIO_COLS),
            "regio",
            force=force,
        )

        # 2. 86165NED (KWB 2025): the nation and the municipalities. Filtered on the WijkenEnBuurten dimension: a
        #    filter on SoortRegio_2 / Codering_3 is ignored by CBS and the query would cover all 18,000+ rows.
        self._meta_files("kwb", KWB_COLS, force)
        kwb_flt = odata_any([odata_key("WijkenEnBuurten", "NL00"), odata_startswith("WijkenEnBuurten", "GM")])
        self.download_odata_pages(odata_url(BASE, TABLES["kwb"], "TypedDataSet", kwb_flt, KWB_COLS), "kwb", force=force)

        # 2a. 86165NED wijk populations (used to locate each composite municipality's largest urban core)
        for blk, prefixes in KWB_WIJK_BLOCKS.items():
            wk_flt = odata_any([odata_startswith("WijkenEnBuurten", p) for p in prefixes])
            self.download_odata_pages(
                odata_url(BASE, TABLES["kwb"], "TypedDataSet", wk_flt, KWB_WIJK_COLS),
                f"kwb_wijk_{blk}",
                force=force,
            )

        # 2b. 85984NED (KWB 2024): the same query on the previous edition, where the income columns are filled
        self._meta_files("kwb_prev", KWB_COLS, force)
        self.download_odata_pages(
            odata_url(BASE, TABLES["kwb_prev"], "TypedDataSet", kwb_flt, KWB_COLS), "kwb_prev", force=force
        )

        # 3. 86380NED: household income, all private households, with and without student households
        self._meta_files("income", None, force)
        inc_flt = odata_all(
            [
                odata_any([odata_key("Populatie", INCOME_POP_INCL_STUDENTS), odata_key("Populatie", INCOME_POP_EXCL_STUDENTS)]),
                odata_key("KenmerkenVanHuishoudens", INCOME_ALL_HOUSEHOLDS),
                odata_periods(list(YEARS)),
            ]
        )
        self.download_odata_pages(odata_url(BASE, TABLES["income"], "TypedDataSet", inc_flt), "income", force=force)

        # 4. 85525NED: highest attained education, men and women together, 15 to 75
        self._meta_files("edu", None, force)
        edu_flt = odata_all(
            [odata_key("Geslacht", EDU_ALL_SEXES), odata_key("Leeftijd", EDU_AGE_15_75), odata_periods(list(YEARS))]
        )
        self.download_odata_pages(odata_url(BASE, TABLES["edu"], "TypedDataSet", edu_flt), "edu", force=force)

        # 5. 86277NED: employed labour force by occupation class; one query per year (394 regions x 11 classes)
        self._meta_files("occ", None, force)
        self.download(odata_url(BASE, TABLES["occ"], "Beroepsklasse"), "occ_dim.json", force=force)
        for y in YEARS:
            self.download_odata_pages(
                odata_url(BASE, TABLES["occ"], "TypedDataSet", odata_periods([y])), f"occ_y{y}", force=force
            )

        # 6. 84710NED: commute (and, for the shares, all-trip) mobility per person, value only (no intervals)
        self._meta_files("mob", None, force)
        mob_flt = odata_all(
            [
                odata_any([odata_key("Reismotieven", MOB_COMMUTE), odata_key("Reismotieven", MOB_ALL_MOTIVES)]),
                odata_key("Populatie", MOB_POP_6PLUS),
                odata_key("Marges", MOB_VALUE),
                odata_periods(list(YEARS)),
            ]
        )
        self.download_odata_pages(odata_url(BASE, TABLES["mob"], "TypedDataSet", mob_flt), "mob", force=force)
        self.download(odata_url(BASE, TABLES["mob"], "Vervoerwijzen"), "mob_modes.json", force=force)
        self.download(odata_url(BASE, TABLES["mob"], "RegioS"), "mob_regios.json", force=force)

        # 7. 86271NED: labour-force participation and the unemployment rate, all persons
        self._meta_files("labour", None, force)
        lab_flt = odata_all([odata_key("Persoonskenmerken", LABOUR_ALL_PERSONS), odata_periods(list(YEARS))])
        self.download_odata_pages(odata_url(BASE, TABLES["labour"], "TypedDataSet", lab_flt), "labour", force=force)

    # -------------------------------------------------------------- process
    def _rows(self, prefix: str) -> tuple[list[dict], list[str]]:
        files = pages(self.raw_dir, prefix)
        rows = []
        for p in files:
            rows.extend(json.loads(p.read_text(encoding="utf-8")).get("value", []))
        return rows, [p.name for p in files]

    def _dim(self, name: str, used: list[str]) -> list[dict]:
        """A cached dimension file's rows ([] if it was not downloaded; cited in `used` only when it exists)."""
        path = self.raw_dir / name
        if not path.exists():
            return []
        used.append(name)
        return json.loads(path.read_text(encoding="utf-8")).get("value", [])

    def _meta(self, prefix: str, rows: list[dict], used: list[str]) -> dict:
        """What a table's columns mean, from its own metadata: the table's title, period and status text and, for the
        columns present in the rows, title / unit / description."""
        props, info = self._dim(f"{prefix}_props.json", used), self._dim(f"{prefix}_info.json", used)
        if not rows or not props:
            return {}
        head = info[0] if info else {}
        return {
            "table": TABLES[prefix],
            "title": head.get("Title"),
            "period": head.get("Period"),
            "modified": head.get("Modified"),
            "columns": column_meta(props, rows[0].keys()),
        }

    def process(self):
        used: list[str] = []
        reg_rows, fs = self._rows("regio")
        used += fs
        kwb_rows, fs = self._rows("kwb")
        used += fs
        kwbp_rows, fs = self._rows("kwb_prev")
        used += fs
        wijk_rows: list[dict] = []
        for blk in KWB_WIJK_BLOCKS:
            rs, fs = self._rows(f"kwb_wijk_{blk}")
            wijk_rows += rs
            used += fs
        inc_rows, fs = self._rows("income")
        used += fs
        edu_rows, fs = self._rows("edu")
        used += fs
        occ_rows, fs = self._rows("occ")
        used += fs
        mob_rows, fs = self._rows("mob")
        used += fs
        lab_rows, fs = self._rows("labour")
        used += fs
        # Dimension files are only cited when they were downloaded; a table whose pages are not cached is left out
        # (see "missing_tables" in the result) instead of aborting the whole process.
        occ_dim = {x["Key"].strip(): x["Title"].strip() for x in self._dim("occ_dim.json", used)}
        mob_modes = {x["Key"].strip(): x["Title"].strip() for x in self._dim("mob_modes.json", used)}
        mob_regions = {x["Key"].strip(): x["Title"].strip() for x in self._dim("mob_regios.json", used)}

        meta = {p: m for p, rows in (("regio", reg_rows), ("kwb", kwb_rows), ("kwb_prev", kwbp_rows), ("income", inc_rows), ("edu", edu_rows),
                                     ("occ", occ_rows), ("mob", mob_rows), ("labour", lab_rows))
                if (m := self._meta(p, rows, used))}

        # Regional time series from 70072ned: code -> year -> record
        reg_by_year: dict[str, dict[int, dict]] = {}
        for r in reg_rows:
            code = (r.get("RegioS") or "").strip()
            yr = odata_period_of(r)
            if not (code == "NL01" or code.startswith(("PV", "CR", "GM"))):
                continue
            reg_by_year.setdefault(code, {})[yr] = r

        # KWB (2025 and the 2024 edition): the nation and the municipalities (strings stripped)
        def kwb_of(rows: list[dict]) -> dict[str, dict]:
            out = {}
            for r in rows:
                s = strip_row(r)
                code = s.get("Codering_3") or ""
                if code.startswith(("GM", "NL")):
                    out[code] = s
            return out

        def table_year(prefix: str) -> int | None:
            period = str((meta.get(prefix) or {}).get("period") or "").strip()
            return int(period) if period.isdigit() else None

        kwb, kwb_prev = kwb_of(kwb_rows), kwb_of(kwbp_rows)
        kwb_year, kwb_prev_year = table_year("kwb"), table_year("kwb_prev")
        wijk_pop: dict[str, int] = {}
        for r in wijk_rows:
            s = strip_row(r)
            code = s.get("Codering_3") or s.get("WijkenEnBuurten") or ""
            pop = s.get("AantalInwoners_5")
            if code.startswith("WK") and isinstance(pop, (int, float)) and pop >= 0:
                wijk_pop[code] = int(round(pop))

        # Income 86380NED: all private households, newest year in which the nation has a median disposable income
        inc_col = "MediaanBesteedbaarInkomen_6"
        inc_year = latest_year(inc_rows, inc_col)
        income = rows_of_year(inc_rows, inc_year, inc_col, Populatie=INCOME_POP_INCL_STUDENTS)
        income_excl = rows_of_year(inc_rows, inc_year, inc_col, Populatie=INCOME_POP_EXCL_STUDENTS)

        # Education 85525NED: share of the 15-75 population by highest level, newest year with a national population
        edu_year = latest_year(edu_rows, "Bevolking_1")
        edu = rows_of_year(edu_rows, edu_year, "Bevolking_1")

        # Labour 86271NED: ILO participation and unemployment (EBB survey)
        lab_year = latest_year(lab_rows, "Werkloosheidspercentage_13")
        labour = rows_of_year(lab_rows, lab_year, "Werkloosheidspercentage_13")

        # Occupations 86277NED: employed labour force by class, in persons (the table is x 1 000, rounded)
        occ_year = latest_year(occ_rows, "WerkzameBeroepsbevolking_1")
        occ_scale = 1.0
        if "occ" in meta:
            occ_scale = odata_unit_factor(meta["occ"]["columns"]["WerkzameBeroepsbevolking_1"]["unit"])
        occ: dict[str, dict[str, int]] = {}
        for r in occ_rows:
            val = r.get("WerkzameBeroepsbevolking_1")
            if odata_period_of(r) == occ_year and val is not None:
                occ.setdefault(r["RegioS"].strip(), {})[r["Beroepsklasse"].strip()] = round(float(val) * occ_scale)

        # Mobility 84710NED: region -> mode -> {motive -> per person per day / per year}
        mob_year = latest_year(mob_rows, "Verplaatsingen_1")
        mob: dict[str, dict[str, dict]] = {}
        mob_all: dict[str, dict[str, dict]] = {}
        for r in mob_rows:
            if odata_period_of(r) != mob_year:
                continue
            s = strip_row(r)
            if s.get("Populatie") != MOB_POP_6PLUS or s.get("Marges") != MOB_VALUE:
                continue
            rec = {
                "trips": s.get("Verplaatsingen_1"),  # per person per day
                "dist": s.get("Afstand_2"),  # reizigerskilometers per person per day
                "dur": s.get("Reisduur_3"),  # minutes per person per day
                "trips_yr": s.get("Verplaatsingen_4"),
                "dist_yr": s.get("Afstand_5"),
                "dur_yr": s.get("Reisduur_6"),  # hours per person per year
            }
            if all(v is None for v in rec.values()):
                continue
            target = mob if s.get("Reismotieven") == MOB_COMMUTE else mob_all if s.get("Reismotieven") == MOB_ALL_MOTIVES else None
            if target is not None:
                target.setdefault(s["RegioS"], {})[s["Vervoerwijzen"]] = rec

        # Determine latest reliable population year across 70072ned (where NL01 has TotaleBevolking_1)
        nl_years = sorted(y for y, rec in reg_by_year.get("NL01", {}).items() if rec.get("TotaleBevolking_1"))
        latest = nl_years[-1] if nl_years else 2025

        present = {"regio": reg_rows, "kwb": kwb_rows, "kwb_prev": kwbp_rows, "income": inc_rows, "edu": edu_rows, "occ": occ_rows,
                   "mob": mob_rows, "labour": lab_rows}
        missing = [k for k, rows in present.items() if not rows]
        if missing:
            print(f"    ! no cached pages for: {', '.join(missing)} (those sections stay empty; run fetch to add them)")

        checks = self._checks(reg_by_year, latest, kwb, income, edu, labour, occ)
        for problem in checks["problems"]:
            print(f"    ! cbs_regional: {problem}")

        return {
            "vintage": f"CBS StatLine ({latest})",
            "_files": used,
            "year": latest,
            "pop_years": nl_years,
            "missing_tables": missing,
            "years": {"regio": latest, "kwb": kwb_year, "kwb_prev": kwb_prev_year, "income": inc_year, "edu": edu_year, "labour": lab_year,
                      "occ": occ_year, "mob": mob_year},
            "regio": reg_by_year,
            "kwb": kwb,
            "kwb_prev": kwb_prev,  # KWB 2024: municipal income / poverty columns that the 2025 edition lacks
            "wijk_pop": wijk_pop,
            "income": income,  # households incl. students, by RegioS (NL01, LD, PV, CR, GM, AM), one row each
            "income_excl_students": income_excl,
            "edu": edu,
            "labour": labour,
            "occ": occ,  # persons by RegioS and Beroepsklasse; occ[code][occ_total_key] is the total
            "occ_total_key": OCC_TOTAL,
            "occ_labels": occ_dim,
            "mob": mob,  # commute trips ("Van en naar het werk") by region key and mode key
            "mob_all": mob_all,  # all trips (Totaal motief) in the same shape
            "mob_commute_motive": MOB_COMMUTE,
            "mob_modes": mob_modes,
            "mob_regions": mob_regions,
            "meta": meta,
            "checks": checks,
        }

    @staticmethod
    def _checks(reg_by_year, latest, kwb, income, edu, labour, occ) -> dict:
        """National figure vs the sum of its parts, reported (never corrected)."""
        problems: list[str] = []
        out: dict = {}

        def pop(code):
            return (reg_by_year.get(code, {}).get(latest) or {}).get("TotaleBevolking_1")

        nl = pop("NL01")
        out["population_nl"] = nl
        for prefix, label in (("PV", "provinces"), ("GM", "municipalities")):
            vals = [pop(c) for c in reg_by_year if c.startswith(prefix)]
            vals = [v for v in vals if v]
            if vals and nl:
                out[f"population_{label}_sum"] = sum(vals)
                out[f"population_{label}_n"] = len(vals)
                if abs(sum(vals) / nl - 1) > 0.005:
                    problems.append(f"70072ned {label} population sums to {sum(vals):,.0f} vs NL {nl:,.0f}")
        kn = (kwb.get("NL00") or {}).get("AantalInwoners_5")
        km = [r.get("AantalInwoners_5") for c, r in kwb.items() if c.startswith("GM") and r.get("AantalInwoners_5")]
        if kn and km:
            out["kwb_population_nl"], out["kwb_population_gm_sum"], out["kwb_gm_n"] = kn, sum(km), len(km)
            if abs(sum(km) / kn - 1) > 0.005:
                problems.append(f"KWB municipalities sum to {sum(km):,.0f} vs NL {kn:,.0f}")
        # occupations: the provinces' totals add up to the nation (to the table's rounding to thousands)
        tot = {c: v.get(OCC_TOTAL) for c, v in occ.items() if v.get(OCC_TOTAL) is not None}
        pv = [v for c, v in tot.items() if c.startswith("PV")]
        if tot.get("NL01") and pv:
            out["occ_total_nl"], out["occ_total_pv_sum"] = tot["NL01"], sum(pv)
            if abs(sum(pv) / tot["NL01"] - 1) > 0.005:
                problems.append("occupation totals of the provinces do not add up to the nation")
        wl = (labour.get("NL01") or {}).get("WerkzameBeroepsbevolking_3")
        if tot.get("NL01") and wl:
            # both tables are x 1 000 and rounded to thousands; the occupation table and the labour table agree
            out["labour_werkzaam_nl"] = wl * 1000
            if abs(wl * 1000 / tot["NL01"] - 1) > 0.002:
                problems.append("employed labour force differs between 86277NED and 86271NED")
        out["income_nl"] = {k: (income.get("NL01") or {}).get(k) for k in
                            ("year", "MediaanBesteedbaarInkomen_6", "GemiddeldBesteedbaarInkomen_5", "ParticuliereHuishoudens_1")}
        out["edu_nl"] = {k: (edu.get("NL01") or {}).get(k) for k in
                         ("year", "Bevolking_1", "k_1BasisonderwijsVmboMbo1_2", "k_2HavoVwoMbo24_3", "k_3HboWo_4")}
        out["labour_nl"] = {k: (labour.get("NL01") or {}).get(k) for k in
                            ("year", "Werkloosheidspercentage_13", "NettoArbeidsparticipatie_16")}
        out["problems"] = problems
        return out
