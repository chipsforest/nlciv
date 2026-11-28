"""Dutch cities, provinces and nation: the selection rule, the CBS profile (nulls, never 0, border-change guards),
banner placement and the builder check. Tiny synthetic inputs; no data files needed."""

import json
import tempfile
import unittest
from pathlib import Path

from pipeline.build import cities, profile, states
from pipeline.core.hexgrid import HexGrid


def rec(pop, area=10.0, **kw):
    return {"TotaleBevolking_1": pop, "TotaleOppervlakte_217": area, **kw}


def regional():
    return profile.Regional({
        "year": 2026,
        "pop_years": [2022, 2023, 2024, 2025, 2026],
        "regio": {
            "NL01": {"2022": rec(1000.0, 100.0, AgrarischTerrein_227=500.0), "2026": rec(1040.0, 100.0, GemiddeldeWOZWaardeVanWoningen_63=400)},
            "GM0001": {"2022": rec(100.0), "2026": rec(110.0, GemiddeldeWOZWaardeVanWoningen_63=439)},
            "GM0002": {"2022": rec(100.0, 5.0), "2026": rec(110.0)},  # merger: area changed
            "GM0003": {"2026": rec(110.0)},  # formed since the baseline year
            "GM0004": {"2022": rec(100.0), "2026": rec(200.0)},  # +100%: implausible, so no rate
        },
    })


class SelectionTest(unittest.TestCase):
    pops = {"GM1": 900_000, "GM2": 75_000, "GM3": 74_999, "GM4": 50_000, "GM5": 56_000, "GM6": None}
    province_of = {"GM1": "PV1", "GM2": "PV1", "GM3": "PV2", "GM4": "PV3", "GM5": "PV3", "GM6": "PV4"}

    def test_threshold_is_inclusive(self):
        chosen = cities.select_cities(self.pops, self.province_of, ["PV1", "PV2", "PV3"])
        self.assertIn("GM2", chosen)
        self.assertNotIn("GM4", chosen)

    def test_province_without_a_city_gets_its_largest(self):
        chosen = cities.select_cities(self.pops, self.province_of, ["PV1", "PV2", "PV3"])
        self.assertEqual(set(chosen), {"GM1", "GM2", "GM3", "GM5"})
        self.assertTrue(chosen["GM3"].startswith("largest"))
        self.assertTrue(chosen["GM5"].startswith("largest"))  # 56,000 beats 50,000 in PV3
        self.assertTrue(chosen["GM1"].startswith("population >="))

    def test_province_without_population_data_gets_none(self):
        chosen = cities.select_cities(self.pops, self.province_of, ["PV4"])
        self.assertNotIn("GM6", chosen)

    def test_display_names(self):
        self.assertEqual(cities.display_name("'s-Gravenhage"), "Den Haag")
        self.assertEqual(cities.display_name("Hengelo (O.)"), "Hengelo")
        self.assertEqual(cities.display_name("Rijswijk (ZH.)"), "Rijswijk")
        self.assertEqual(cities.display_name("Amsterdam"), "Amsterdam")


class ProfileTest(unittest.TestCase):
    def test_growth_on_same_borders(self):
        self.assertEqual(regional().growth("GM0001"), (0.1, None))
        self.assertEqual(regional().growth("NL01"), (0.04, None))

    def test_growth_is_null_with_a_reason(self):
        reg = regional()
        g, why = reg.growth("GM0002")
        self.assertIsNone(g)
        self.assertIn("borders changed", why)
        self.assertIn("formed since", reg.growth("GM0003")[1])
        self.assertIn("growth", reg.growth("GM0004")[1])
        self.assertIsNone(reg.growth("GM9999")[0])

    def test_window(self):
        e = regional().economy("NL01")
        self.assertEqual(e["growth_years"], [2022, 2026])

    def test_no_baseline_year_means_no_window(self):
        reg = profile.Regional({"year": 2026, "pop_years": [2025, 2026], "regio": {"NL01": {"2026": rec(1.0)}}})
        self.assertIsNone(reg.economy("NL01")["growth_years"])
        self.assertIsNone(reg.economy("NL01")["growth"])

    def test_unavailable_figures_are_null_never_zero(self):
        e = regional().economy("GM0001")
        for k in ("production", "gold", "science", "culture"):
            self.assertIsNone(e["yields"][k])
        for k in ("employed", "median_income", "median_rent", "unemployment", "rent_burden", "gdp", "gdp_year", "gdp_by_industry"):
            self.assertIsNone(e[k], k)
        self.assertEqual(e["jobs"], {})
        self.assertEqual(set(e["yields"]), set(profile.YIELD_KEYS))

    def test_home_value_is_thousands_of_euros(self):
        self.assertEqual(regional().economy("GM0001")["home_value"], 439000)
        self.assertIsNone(regional().economy("GM0003")["home_value"])

    def test_food_is_latest_farmland_on_the_same_borders(self):
        self.assertEqual(regional().farmland("NL01"), (500, 2022))
        self.assertEqual(regional().farmland("GM0001"), (None, None))

    def test_food_dropped_after_a_border_change(self):
        reg = profile.Regional({"year": 2026, "pop_years": [2022, 2026], "regio": {
            "GM1": {"2022": rec(1.0, 5.0, AgrarischTerrein_227=300.0), "2026": rec(2.0, 10.0)}}})
        self.assertEqual(reg.farmland("GM1"), (None, None))

    def test_series_on_todays_borders(self):
        reg = regional()
        self.assertEqual(reg.pop_series("GM0002"), {"2022": None, "2026": 110})
        self.assertEqual(reg.pop_series("GM0001"), {"2022": 100, "2026": 110})

    def test_yield_definitions_are_declared(self):
        self.assertEqual([y["key"] for y in profile.YIELDS], profile.YIELD_KEYS)
        self.assertEqual({y["key"] for y in cities.yield_definitions()}, set(profile.YIELD_KEYS))
        self.assertTrue(all("industries" not in y and y["description"] for y in cities.yield_definitions()))


class PlacementTest(unittest.TestCase):
    grid = HexGrid(3.0, 4, 4)

    def test_prefers_land_of_the_province_then_the_municipality(self):
        n = self.grid.size
        owner = [0] * n
        county = [1] * n
        start = self.grid.index(1, 1)
        x, y = self.grid.center(1, 1)
        self.assertEqual(cities.place(self.grid, owner, county, set(), start, x, y, 0, 1), start)
        # the start cell belongs to another municipality: a neighbour of the right one wins
        county[start] = 2
        alt = cities.place(self.grid, owner, county, set(), start, x, y, 0, 1)
        self.assertNotEqual(alt, start)
        self.assertIn(alt, self.grid.neighbours(start))

    def test_water_is_skipped_and_taken_cells_are_avoided(self):
        n = self.grid.size
        owner = [-1] * n
        land = self.grid.index(2, 1)
        owner[land] = 0
        county = [0] * n
        start = self.grid.index(1, 1)
        x, y = self.grid.center(1, 1)
        self.assertEqual(cities.place(self.grid, owner, county, set(), start, x, y, 0, 0), land)
        self.assertIsNone(cities.place(self.grid, owner, county, {land}, start, x, y, 0, 0))

    def test_province_beats_distance(self):
        n = self.grid.size
        owner = [1] * n
        start = self.grid.index(1, 1)
        east = self.grid.index(2, 1)
        owner[east] = 0
        county = [0] * n
        x, y = self.grid.center(1, 1)  # the start cell is in province 1 but a neighbour is in province 0
        self.assertEqual(cities.place(self.grid, owner, county, set(), start, x, y, 0, 0), east)


class BuilderCheckTest(unittest.TestCase):
    def web(self, cs, with_world=True):
        d = Path(tempfile.mkdtemp())
        (d / "cities.json").write_text(json.dumps(cs))
        (d / "nation.json").write_text(json.dumps({"cities": {"rule": "r", "min_population": 75000}}))
        if with_world:
            (d / "world.json").write_text(json.dumps({"states": [{"abbr": "NH"}, {"abbr": "ZE"}]}))
        return d

    def city(self, id, pop, abbr, by="population >= 75,000", food=5):
        return {"id": id, "name": id, "population": pop, "states": [abbr], "selected_by": by, "yields": {"food": food, "gold": None}}

    def levels(self, lines):
        return [lv for lv, _ in lines]

    def test_missing_file_is_a_note(self):
        self.assertEqual(self.levels(cities.check(Path(tempfile.mkdtemp()))), ["NOTE"])

    def test_non_dutch_data_is_skipped(self):
        d = self.web([{"id": "35620", "population": 1, "states": ["NY"], "yields": {}}])
        self.assertEqual(self.levels(cities.check(d)), ["NOTE"])

    def test_valid_dutch_data_passes(self):
        d = self.web([self.city("GM0363", 900000, "NH"), self.city("GM0715", 55000, "ZE", "largest municipality of a province with none above the threshold")])
        self.assertNotIn("FAIL", self.levels(cities.check(d)))
        self.assertNotIn("WARN", self.levels(cities.check(d)))

    def test_missing_province_and_small_city_fail(self):
        d = self.web([self.city("GM0363", 900000, "NH"), self.city("GM0001", 1000, "NH")])
        msgs = " ".join(m for lv, m in cities.check(d) if lv == "FAIL")
        self.assertIn("without a city", msgs)
        self.assertIn("below 75000", msgs)

    def test_zero_yield_warns(self):
        d = self.web([self.city("GM0363", 900000, "NH", food=0), self.city("GM0715", 55000, "ZE", "largest municipality of a province with none above the threshold")])
        self.assertIn("WARN", self.levels(cities.check(d)))


class StatesTest(unittest.TestCase):
    def test_label_size_scales_with_the_hex_radius(self):
        grid = HexGrid(3.0, 12, 12)
        owner = [0] * grid.size
        lbl = states.label_anchor(grid, owner, 0, "Drenthe")
        self.assertGreaterEqual(lbl["size"], states.MIN_LABEL_HEX * 3.0)
        self.assertLessEqual(lbl["size"], states.MAX_LABEL_HEX * 3.0)

    def test_province_without_hexes_has_no_label(self):
        self.assertIsNone(states.label_anchor(HexGrid(3.0, 3, 3), [-1] * 9, 0, "X"))


if __name__ == "__main__":
    unittest.main()
