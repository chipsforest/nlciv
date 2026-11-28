"""The CBS OData helpers (query building, units) and the parsing in the cbs_economy / cbs_regional sources.

Network-free: process() runs on a few synthetic cached files in a temporary raw directory.
"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import unquote

from pipeline.core import source as src
from pipeline.sources import cbs_economy as eco
from pipeline.sources import cbs_regional as reg


class ODataHelpers(unittest.TestCase):
    def test_quote_doubles_single_quotes(self):
        self.assertEqual(src.odata_quote("a'b"), "'a''b'")

    def test_clauses(self):
        self.assertEqual(src.odata_eq("Perioden", "2025JJ00"), "Perioden eq '2025JJ00'")
        self.assertEqual(src.odata_startswith("RegioS", "GM"), "startswith(RegioS,'GM')")
        self.assertEqual(src.odata_key("RegioS", "NL01"), "startswith(RegioS,'NL01')")
        self.assertEqual(src.odata_any(["a"]), "a")
        self.assertEqual(src.odata_any(["a", "b"]), "(a or b)")
        self.assertEqual(src.odata_all(["a", "(b or c)"]), "a and (b or c)")
        self.assertEqual(src.odata_periods([2024, 2025]), "(Perioden eq '2024JJ00' or Perioden eq '2025JJ00')")
        self.assertEqual(src.odata_periods([2025]), "Perioden eq '2025JJ00'")
        with self.assertRaises(ValueError):
            src.odata_any([])
        with self.assertRaises(ValueError):
            src.odata_all([])

    def test_url_encodes_filter_and_joins_select(self):
        u = src.odata_url("https://x/odata", "123NED", "TypedDataSet", "startswith(RegioS,'GM')", ["A_1", "B_2"])
        self.assertTrue(u.startswith("https://x/odata/123NED/TypedDataSet?$format=json&$filter="))
        self.assertNotIn(" ", u)
        self.assertIn("&$select=A_1,B_2", u)
        self.assertEqual(unquote(u.split("$filter=")[1].split("&")[0]), "startswith(RegioS,'GM')")
        self.assertEqual(src.odata_url("https://x", "T", "RegioS"), "https://x/T/RegioS?$format=json")

    def test_unit_factor_reads_cbs_units_and_refuses_unknown(self):
        self.assertEqual(src.odata_unit_factor("x 1 000"), 1000)
        self.assertEqual(src.odata_unit_factor(" X  1 000 "), 1000)
        self.assertEqual(src.odata_unit_factor("1 000 euro"), 1000)
        self.assertEqual(src.odata_unit_factor("mln euro"), 1e6)
        self.assertEqual(src.odata_unit_factor("aantal"), 1)
        self.assertEqual(src.odata_unit_factor("%"), 1)
        with self.assertRaises(ValueError):
            src.odata_unit_factor("miljard euro")
        with self.assertRaises(ValueError):
            src.odata_unit_factor(None)

    def test_check_columns(self):
        props = [{"Key": "A_1 "}, {"Key": "B_2"}]
        src.odata_check_columns(props, ["A_1", "B_2"], "T")
        with self.assertRaisesRegex(RuntimeError, "C_3"):
            src.odata_check_columns(props, ["A_1", "C_3"], "T")


class EconomyQueries(unittest.TestCase):
    def test_every_jobs_query_filters_on_year_and_region_prefixes(self):
        for block, prefixes in eco.JOBS_BLOCKS.items():
            flt = eco.jobs_filter(2025, prefixes)
            self.assertIn("Perioden eq '2025JJ00'", flt, block)
            for p in prefixes:
                self.assertIn(f"startswith(RegioS,'{p}')", flt)
            self.assertNotIn(" eq 'NL01'", flt)  # eq does not match CBS's space-padded keys

    def test_blocks_cover_nation_provinces_corop_and_all_municipality_codes(self):
        prefixes = [p for ps in eco.JOBS_BLOCKS.values() for p in ps]
        self.assertIn("NL01", prefixes)
        self.assertIn("PV", prefixes)
        self.assertIn("CR", prefixes)
        # every municipality code GM0000..GM1999 starts with exactly one of the GM prefixes
        gm = [p for p in prefixes if p.startswith("GM")]
        for n in range(0, 2000):
            code = f"GM{n:04d}"
            self.assertEqual(sum(code.startswith(p) for p in gm), 1, code)

    def test_sbi_sections_are_the_single_letter_rows(self):
        titles = {
            "T001081": "A-U Alle economische activiteiten",
            "301000": "A Landbouw, bosbouw en visserij",
            "300002": "B-E Nijverheid (geen bouw) en energie",
            "307500": "C Industrie",
            "435500": "S Overige dienstverlening",
        }
        self.assertEqual(eco.sbi_sections(titles), {"301000": "A", "307500": "C", "435500": "S"})

    def test_consistency_reports_unallocated_and_flags_a_gap(self):
        T = "T"
        data = {
            "NL01": {T: 100},
            "PV20": {T: 40, "a": 40},
            "PV21": {T: 55, "a": 30, "b": 25},
            "PV99": {T: 5},
        }
        titles = {"PV99": "Niet in te delen (Nederland) (PV)"}
        out = eco._consistency(data, {"a": "A", "b": "B"}, T, titles)
        self.assertEqual(out["unallocated"], {"PV99": 5})
        self.assertEqual(out["provinces_sum"], 95)  # PV99 is not a province
        self.assertEqual(out["problems"], [])  # 95 + 5 unallocated = the nation
        self.assertEqual(out["sections_compared"], 1)  # only PV21 has both sections
        self.assertEqual(out["regions_with_missing_sections"], 3)  # NL01, PV20, PV99
        data["PV21"][T] = 70
        out = eco._consistency(data, {"a": "A", "b": "B"}, T, titles)
        self.assertTrue(any("provinces" in p for p in out["problems"]))
        self.assertTrue(any("sections" in p for p in out["problems"]))

    def test_consistency_rounding_allowance(self):
        # 3 sections of 33.3 (rounded) vs a total of 100: within the rounding of the table's cells
        data = {"NL01": {"T": 100.0, "a": 33.3, "b": 33.3, "c": 33.3}}
        out = eco._consistency(data, {"a": "A", "b": "B", "c": "C"}, "T", {}, cell_rounding=0.1)
        self.assertEqual(out["worst_section_sum_vs_total"], 0.0)
        out = eco._consistency(data, {"a": "A", "b": "B", "c": "C"}, "T", {}, cell_rounding=0.0)
        self.assertGreater(out["worst_section_sum_vs_total"], 0.0)


def _write(d: Path, name: str, doc):
    (d / name).write_text(json.dumps(doc), encoding="utf-8")


def _dim(*pairs):
    return {"value": [{"Key": k, "Title": t} for k, t in pairs]}


class EconomyProcess(unittest.TestCase):
    def test_process_scales_by_the_metadata_unit(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "cbs_economy"
            raw.mkdir()
            sbi = _dim(("T001081   ", "A-U Alle economische activiteiten"), ("301000    ", "A Landbouw"), ("307500    ", "C Industrie"))
            _write(raw, "gdp_sbi.json", sbi)
            _write(raw, "jobs_sbi.json", sbi)
            _write(raw, "gdp_regios.json", _dim(("NL01  ", "Nederland"), ("PV20  ", "Groningen (PV)")))
            _write(raw, "jobs_regios.json", _dim(("NL01  ", "Nederland"), ("PV20  ", "Groningen (PV)"), ("GM0014    ", "Groningen")))
            for pre, col, unit in (("gdp", eco.GDP_COL, "mln euro"), ("jobs", eco.JOBS_COL, "x 1 000")):
                _write(raw, f"{pre}_props.json", {"value": [{"Key": col, "Type": "Topic", "Title": "t", "Unit": unit, "Description": "d"}]})
                _write(raw, f"{pre}_info.json", {"value": [{"Title": "T", "Modified": "2026-01-01"}]})

            def row(sbi_key, region, year, col, val):
                return {"BedrijfstakkenBranchesSBI2008": sbi_key, "RegioS": region, "Perioden": f"{year}JJ00", col: val}

            _write(raw, "gdp_000.json", {"value": [
                row("T001081   ", "NL01  ", 2023, eco.GDP_COL, 100), row("T001081   ", "PV20  ", 2023, eco.GDP_COL, 100),
                row("301000    ", "PV20  ", 2023, eco.GDP_COL, 60), row("307500    ", "PV20  ", 2023, eco.GDP_COL, 40),
                row("T001081   ", "PV20  ", 2022, eco.GDP_COL, 90),
            ]})
            _write(raw, "jobs_y2025_nlpvcr_000.json", {"value": [
                row("T001081   ", "NL01  ", 2025, eco.JOBS_COL, 12.3), row("T001081   ", "PV20  ", 2025, eco.JOBS_COL, 12.3),
            ]})
            _write(raw, "jobs_y2025_gm_a_000.json", {"value": [
                row("T001081   ", "GM0014    ", 2025, eco.JOBS_COL, 12.3), row("301000    ", "GM0014    ", 2025, eco.JOBS_COL, None),
            ]})
            _write(raw, "jobs_y2024_nlpvcr_000.json", {"value": [row("T001081   ", "NL01  ", 2024, eco.JOBS_COL, 11.0)]})
            with mock.patch("pipeline.core.source.RAW", Path(tmp)):
                out = eco.CbsEconomy().process()
            self.assertEqual(out["gdp_year"], 2023)
            self.assertEqual(out["jobs_year"], 2025)
            self.assertEqual(out["gdp"]["NL01"]["T001081"], 100e6)  # mln euro -> euro
            self.assertEqual(out["gdp"]["PV20"]["301000"], 60e6)
            self.assertEqual(out["jobs"]["NL01"]["T001081"], 12300)  # x 1 000 -> jobs
            self.assertEqual(out["jobs"]["GM0014"], {"T001081": 12300})  # a null cell is left out
            self.assertEqual(out["jobs_sbi_sections"], {"301000": "A", "307500": "C"})
            self.assertEqual(out["gdp_measure"]["unit_in_table"], "mln euro")
            self.assertIn("jobs_y2024_nlpvcr_000.json", out["_files"])
            self.assertEqual(out["checks"]["gdp"]["problems"], [])


class RegionalHelpers(unittest.TestCase):
    def test_pages_only_matches_data_pages(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            for n in ["occ_y2024_000.json", "occ_y2025_000.json", "occ_y2025_001.json", "occ_dim.json", "occ_props.json",
                      "kwb_000.json", "kwb_prev_000.json", "income_info.json", "income_000.json"]:
                (d / n).write_text("{}")
            self.assertEqual([p.name for p in reg.pages(d, "occ")], ["occ_y2024_000.json", "occ_y2025_000.json", "occ_y2025_001.json"])
            self.assertEqual([p.name for p in reg.pages(d, "kwb")], ["kwb_000.json"])
            self.assertEqual([p.name for p in reg.pages(d, "kwb_prev")], ["kwb_prev_000.json"])
            self.assertEqual([p.name for p in reg.pages(d, "income")], ["income_000.json"])

    def test_latest_year_needs_the_nation(self):
        col = "V"
        rows = [
            {"RegioS": "NL01  ", "Perioden": "2024JJ00", "V": 1},
            {"RegioS": "NL01  ", "Perioden": "2025JJ00", "V": None},
            {"RegioS": "GM0014", "Perioden": "2025JJ00", "V": 5},  # a year only a municipality has
        ]
        self.assertEqual(reg.latest_year(rows, col), 2024)
        self.assertEqual(reg.latest_year(rows[2:], col), 2025)  # no nation row at all: any region
        self.assertIsNone(reg.latest_year([], col))

    def test_rows_of_year_strips_filters_and_adds_year(self):
        rows = [
            {"RegioS": "NL01  ", "Perioden": "2025JJ00", "Populatie": "1050010", "V": 1},
            {"RegioS": "NL01  ", "Perioden": "2025JJ00", "Populatie": "3000870", "V": 2},
            {"RegioS": "GM0014    ", "Perioden": "2025JJ00", "Populatie": "1050010", "V": None},
            {"RegioS": "GM0014    ", "Perioden": "2024JJ00", "Populatie": "1050010", "V": 9},
        ]
        got = reg.rows_of_year(rows, 2025, "V", Populatie="1050010")
        self.assertEqual(list(got), ["NL01"])
        self.assertEqual(got["NL01"]["V"], 1)
        self.assertEqual(got["NL01"]["year"], 2025)
        self.assertEqual(reg.rows_of_year(rows, None, "V"), {})

    def test_column_meta_reads_unit_and_definition(self):
        props = [
            {"Key": "A_1", "Type": "Topic", "Title": "A", "Unit": "x 1 000", "Description": "line one\r\n  line two"},
            {"Key": "B_2", "Type": "Topic", "Title": "B", "Unit": "%", "Description": ""},
            {"Key": "RegioS", "Type": "GeoDimension", "Title": "Regio's"},
        ]
        m = reg.column_meta(props, ["A_1", "RegioS"])
        self.assertEqual(m, {"A_1": {"title": "A", "unit": "x 1 000", "description": "line one line two"}})

    def test_the_commute_motive_is_work_not_business_trips(self):
        self.assertEqual(reg.MOB_COMMUTE, "2030170")  # 'Van en naar het werk'

    def test_every_kwb_and_regio_column_is_unique(self):
        self.assertEqual(len(reg.KWB_COLS), len(set(reg.KWB_COLS)))
        self.assertEqual(len(reg.REGIO_COLS), len(set(reg.REGIO_COLS)))


class RegionalProcess(unittest.TestCase):
    """cbs_regional.process() on tiny cached pages; the keys the profile Regional class reads must survive."""

    def _raw(self, tmp: str) -> Path:
        raw = Path(tmp) / "cbs_regional"
        raw.mkdir()

        def page(name, rows):
            _write(raw, name, {"value": rows})

        page("regio_000.json", [
            {"RegioS": "NL01  ", "Perioden": "2025JJ00", "TotaleBevolking_1": 100, "TotaleOppervlakte_217": 5},
            {"RegioS": "PV20  ", "Perioden": "2025JJ00", "TotaleBevolking_1": 100, "TotaleOppervlakte_217": 5},
            {"RegioS": "GM0014    ", "Perioden": "2025JJ00", "TotaleBevolking_1": 100, "TotaleOppervlakte_217": 5},
            {"RegioS": "NL01  ", "Perioden": "2024JJ00", "TotaleBevolking_1": 90},
        ])
        page("kwb_000.json", [{"Codering_3": "GM0014    ", "SoortRegio_2": "Gemeente  ", "AantalInwoners_5": 100},
                              {"Codering_3": "NL00      ", "SoortRegio_2": "Land      ", "AantalInwoners_5": 100}])
        page("kwb_prev_000.json", [{"Codering_3": "GM0014    ", "SoortRegio_2": "Gemeente  ", "AantalInwoners_5": 99,
                                    "PersonenInArmoede_81": 6.7}])
        page("income_000.json", [
            {"Populatie": "1050010", "KenmerkenVanHuishoudens": "1050010", "RegioS": "NL01  ", "Perioden": "2025JJ00", "MediaanBesteedbaarInkomen_6": 49.5},
            {"Populatie": "3000870", "KenmerkenVanHuishoudens": "1050010", "RegioS": "NL01  ", "Perioden": "2025JJ00", "MediaanBesteedbaarInkomen_6": 50.0},
        ])
        page("edu_000.json", [{"RegioS": "NL01  ", "Perioden": "2025JJ00", "Bevolking_1": 1000, "k_3HboWo_4": 32.9}])
        page("labour_000.json", [{"RegioS": "NL01  ", "Perioden": "2025JJ00", "Werkloosheidspercentage_13": 3.9,
                                  "WerkzameBeroepsbevolking_3": 9833}])
        page("occ_y2025_000.json", [
            {"Beroepsklasse": "T001014  ", "RegioS": "NL01  ", "Perioden": "2025JJ00", "WerkzameBeroepsbevolking_1": 9833},
            {"Beroepsklasse": "T001014  ", "RegioS": "PV20  ", "Perioden": "2025JJ00", "WerkzameBeroepsbevolking_1": 9833},
        ])
        _write(raw, "occ_props.json", {"value": [{"Key": "WerkzameBeroepsbevolking_1", "Type": "Topic", "Title": "w", "Unit": "x 1 000", "Description": ""}]})
        _write(raw, "occ_info.json", {"value": [{"Title": "occ", "Period": "2013 - 2025", "Modified": "x"}]})
        _write(raw, "occ_dim.json", _dim(("T001014  ", "Totaal")))
        page("mob_000.json", [
            {"Reismotieven": "2030170", "Populatie": "A048710", "Vervoerwijzen": "A018984 ", "Marges": "MW00000", "RegioS": "NL01  ",
             "Perioden": "2025JJ00", "Verplaatsingen_1": 0.13, "Afstand_2": 0.63, "Reisduur_3": 2.51},
            {"Reismotieven": "T001080", "Populatie": "A048710", "Vervoerwijzen": "A018984 ", "Marges": "MW00000", "RegioS": "NL01  ",
             "Perioden": "2025JJ00", "Verplaatsingen_1": 0.9, "Afstand_2": 1.0, "Reisduur_3": 5.0},
            {"Reismotieven": "2030170", "Populatie": "A048710", "Vervoerwijzen": "A018984 ", "Marges": "MOG0095", "RegioS": "NL01  ",
             "Perioden": "2025JJ00", "Verplaatsingen_1": 0.01, "Afstand_2": 0.01, "Reisduur_3": 0.01},
        ])
        return raw

    def test_process_keeps_the_keys_profile_reads_and_adds_the_new_tables(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._raw(tmp)
            with mock.patch("pipeline.core.source.RAW", Path(tmp)):
                out = reg.CbsRegional().process()
        # keys of the Regional class (pipeline/build/profile.py) and the earlier interim
        for k in ("regio", "year", "pop_years", "kwb", "income", "edu", "occ", "occ_labels", "mob", "missing_tables", "_files", "vintage"):
            self.assertIn(k, out)
        self.assertEqual(out["year"], 2025)
        self.assertEqual(out["pop_years"], [2024, 2025])
        self.assertEqual(out["regio"]["GM0014"][2025]["TotaleBevolking_1"], 100)
        self.assertEqual(sorted(out["kwb"]), ["GM0014", "NL00"])
        self.assertEqual(out["kwb"]["GM0014"]["SoortRegio_2"], "Gemeente")
        self.assertEqual(out["kwb_prev"]["GM0014"]["PersonenInArmoede_81"], 6.7)
        self.assertEqual(out["income"]["NL01"]["MediaanBesteedbaarInkomen_6"], 49.5)  # incl. students
        self.assertEqual(out["income_excl_students"]["NL01"]["MediaanBesteedbaarInkomen_6"], 50.0)
        self.assertEqual(out["income"]["NL01"]["year"], 2025)
        self.assertEqual(out["edu"]["NL01"]["k_3HboWo_4"], 32.9)
        self.assertEqual(out["labour"]["NL01"]["Werkloosheidspercentage_13"], 3.9)
        self.assertEqual(out["occ"]["NL01"]["T001014"], 9833000)  # x 1 000 -> persons
        self.assertEqual(out["occ_labels"], {"T001014": "Totaal"})
        self.assertEqual(out["mob"]["NL01"]["A018984"]["dur"], 2.51)  # commute motive, the value (not a bound)
        self.assertEqual(out["mob_all"]["NL01"]["A018984"]["dur"], 5.0)
        self.assertEqual(out["years"]["income"], 2025)
        self.assertEqual(out["checks"]["problems"], [])
        self.assertEqual(out["meta"]["occ"]["columns"]["WerkzameBeroepsbevolking_1"]["unit"], "x 1 000")
        # the interim must be JSON-able (regio years are int keys)
        json.dumps(out)

    def test_profile_regional_reads_the_new_interim(self):
        from pipeline.build.profile import Regional

        with tempfile.TemporaryDirectory() as tmp:
            self._raw(tmp)
            with mock.patch("pipeline.core.source.RAW", Path(tmp)):
                out = reg.CbsRegional().process()
        r = Regional(json.loads(json.dumps(out)))
        self.assertEqual(r.population("GM0014"), 100)


if __name__ == "__main__":
    unittest.main()
