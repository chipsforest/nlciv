"""Dutch counties.json (pipeline/build/counties.py): the column set, the municipal values (same formulas as the lenses),
nulls instead of 0, omitted columns when a CBS figure is not loaded, and the contract that pipeline.check enforces.
Tiny synthetic inputs; no data files needed."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import check
from pipeline.build import counties, lenses
from pipeline.build.profile import Regional

try:  # discovered as a top-level module (-s tests) or imported as tests.test_counties
    from test_lenses import CODES, YEARS, regional, regional_interim, rec, tiny_world
except ImportError:
    from tests.test_lenses import CODES, YEARS, regional, regional_interim, rec, tiny_world


def run_build(city_ids=("GM0001",)):
    world, bounds = tiny_world()
    out = {}
    interims = {"_world": world, "pdok_boundaries": bounds}
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "cities.json").write_text(json.dumps([{"id": c} for c in city_ids]))
        with mock.patch.object(counties, "load_interim", side_effect=lambda n: interims[n]), \
                mock.patch.object(counties, "load_interim_payload", side_effect=lambda n: {"vintage": "CBS StatLine (2026)", "data": regional_interim()}), \
                mock.patch.object(counties, "write_web", side_effect=lambda name, doc: out.update({name: doc})), \
                mock.patch.object(counties, "WEB_DATA", Path(tmp)), \
                contextlib.redirect_stdout(io.StringIO()):
            counties.build()
    return out["counties.json"], world


class FieldsTest(unittest.TestCase):
    def setUp(self):
        self.figs = lenses.Figures(regional(), CODES)
        self.fields = counties.fields(self.figs)
        self.keys = [f["key"] for f in self.fields]

    def test_columns_cover_the_real_cbs_figures(self):
        for k in ("geoid", "name", "state", "population", "land_km2", "density", "growth", "age_old", "age_young", "origin_out",
                  "origin_eu", "origin_nl", "home_value", "homeownership", "rental", "corporation", "agri",
                  "forest", "crop", "shrub", "developed", "cbsa", "cell"):
            self.assertIn(k, self.keys)
        self.assertEqual(len(self.keys), len(set(self.keys)))

    def test_no_us_columns_and_no_empty_stand_ins(self):
        for k in ("income", "bachelors", "poverty", "broadband", "commute", "foreign_born", "uninsured", "median_age", "faith",
                  "amenities", "disasters", "veterans", "armed_forces", "pasture", "mhlth"):
            self.assertNotIn(k, self.keys)

    def test_every_field_is_described(self):
        for f in self.fields:
            self.assertEqual(set(f), {"key", "label", "format", "unit", "higher_is", "source", "description"})
            self.assertTrue(f["label"] and f["description"], f["key"])
            self.assertIn(f["higher_is"], {"good", "bad", "neutral"})
            self.assertIn(f["format"], check.COUNTY_FORMATS)

    def test_only_land_shares_and_the_map_hex_talk_about_hexes(self):
        for f in self.fields:
            if "hex" in f["description"].lower():
                self.assertTrue(f["key"] in counties.LAND or f["key"] == "cell", f["key"])

    def test_columns_of_figures_that_are_not_loaded_are_omitted(self):
        reg = Regional({"year": 2026, "pop_years": YEARS, "regio": {"A": {"2026": rec(10.0)}}})
        keys = [f["key"] for f in counties.fields(lenses.Figures(reg, ["A"]))]
        for k in ("origin_out", "origin_eu", "origin_nl", "home_value", "homeownership", "rental", "corporation", "agri"):
            self.assertNotIn(k, keys)
        reg = Regional({"year": 2026, "pop_years": [2026], "regio": {"A": {"2026": rec(10.0)}}})
        self.assertNotIn("growth", [f["key"] for f in counties.fields(lenses.Figures(reg, ["A"]))])  # no baseline year
        for k in ("geoid", "name", "state", "population", "land_km2", "density", "cbsa", "cell"):
            self.assertIn(k, keys)

    def test_origin_fields_are_neutral_and_say_it_is_not_nationality(self):
        f = next(f for f in self.fields if f["key"] == "origin_out")
        self.assertEqual(f["higher_is"], "neutral")
        self.assertIn("Buiten Europa", f["description"])
        self.assertIn("Not nationality", f["description"])

    def test_the_year_of_each_figure_is_named(self):
        by = {f["key"]: f["description"] for f in self.fields}
        self.assertIn("1 January 2026", by["population"])
        self.assertIn("2025", by["homeownership"])
        self.assertIn("2022", by["agri"])
        self.assertIn("2022", by["growth"])


class BuildTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc, cls.world = run_build()
        cls.cols = cls.doc["columns"]
        cls.rows = {r[0]: dict(zip(cls.cols, r)) for r in cls.doc["rows"]}

    def test_rows_follow_the_world_counties_and_match_the_fields(self):
        self.assertEqual([r[0] for r in self.doc["rows"]], CODES)
        self.assertEqual([f["key"] for f in self.doc["fields"]], self.cols)
        self.assertTrue(all(len(r) == len(self.cols) for r in self.doc["rows"]))
        self.assertEqual(self.doc["vintage"], "CBS StatLine (2026)")

    def test_values_use_the_lens_formulas(self):
        a = self.rows["GM0001"]
        self.assertEqual((a["name"], a["state"], a["population"], a["land_km2"]), ("Alpha", "AA", 1000, 9.0))
        self.assertEqual(a["density"], round(1000 / 9, 1))
        self.assertEqual(a["growth"], -20.0)  # percent, signed
        self.assertEqual((a["age_old"], a["age_young"], a["origin_out"], a["home_value"]), (0.2, 0.15, 0.2, 439000))
        self.assertEqual((a["homeownership"], a["rental"], a["corporation"], a["agri"]), (0.6, 0.4, 0.25, 0.5))

    def test_land_shares_average_the_hex_samples(self):
        # GM0001 has 7 points in cell 0 (forest 10%) and 3 in cell 1 (20%)
        self.assertEqual(self.rows["GM0001"]["forest"], round((7 * 10 + 3 * 20) / 10 / 100, 4))
        self.assertEqual(self.rows["GM0002"]["crop"], round((3 * 20 + 7 * 30) / 10 / 100, 4))
        self.assertIsNone(self.rows["GM0003"]["forest"])  # no sample hits it: null, not 0

    def test_a_missing_figure_is_null_never_zero(self):
        b, c = self.rows["GM0002"], self.rows["GM0003"]
        self.assertIsNone(b["growth"])  # borders changed
        self.assertIsNone(b["agri"])
        for k in ("age_old", "age_young", "origin_out", "origin_eu", "origin_nl", "home_value", "homeownership", "rental", "agri"):
            self.assertIsNone(c[k], k)

    def test_official_names_with_a_display_form_use_it(self):
        self.assertEqual(self.rows["GM0002"]["name"], "Den Haag")

    def test_cbsa_is_the_cities_json_id_of_the_municipality_itself(self):
        self.assertEqual(self.rows["GM0001"]["cbsa"], "GM0001")
        self.assertIsNone(self.rows["GM0002"]["cbsa"])

    def test_representative_hex_is_a_land_cell_even_when_the_centre_is_water(self):
        for code, row in self.rows.items():
            self.assertIn(row["cell"], (0, 1, 2), code)

    def test_passes_the_contract_check(self):
        r = check.Report(quiet=True)
        check.check_counties(r, self.doc, None, {"GM0001"})
        self.assertEqual([m for lv, m in r.lines if lv == "FAIL"], [])

    def test_the_contract_check_rejects_a_bad_city_reference(self):
        bad = json.loads(json.dumps(self.doc))
        bad["rows"][0][bad["columns"].index("cbsa")] = "GM9999"
        r = check.Report(quiet=True)
        check.check_counties(r, bad, None, {"GM0001"})
        self.assertTrue(any(lv == "FAIL" for lv, _ in r.lines))

    def test_pct_columns_are_fractions(self):
        for f in self.doc["fields"]:
            if f["format"] == "pct":
                vals = [row[self.cols.index(f["key"])] for row in self.doc["rows"]]
                self.assertTrue(all(v is None or 0 <= v <= 1 for v in vals), f["key"])


if __name__ == "__main__":
    unittest.main()
