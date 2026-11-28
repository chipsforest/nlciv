"""Builder helpers for the City view, Explorer and Advisors: footprints, ranks, peers, pop series,
resource summaries and state land shares / energy (pure functions on tiny inputs)."""

import unittest

from pipeline.build import cities, resources, states
from pipeline.build.profile import Regional


class FootprintTest(unittest.TestCase):
    def test_majority_of_samples(self):
        world = {
            "owner": [0, 0, 0, -1],
            "counties": ["01001", "01003", "01005"],
            # cell 0: 4 of 7 in CBSA A → A; cell 1: 3 A + 3 B + 1 none → nobody; cell 2: all B; cell 3: water
            "county_samples": [[0, 0, 1, 1, -1, 0, 0], [0, 0, 0, 2, 2, 2, -1], [2] * 7, []],
        }
        members = {"A": ["01001", "01003"], "B": ["01005"]}
        # samples in 01001 or 01003 count for A: cell 0 has 6, cell 1 has 3
        self.assertEqual(cities.footprints(world, members), {"A": {0}, "B": {2}})

    def test_water_cell_never_in_footprint(self):
        world = {"owner": [-1], "counties": ["01001"], "county_samples": [[0] * 7]}
        self.assertEqual(cities.footprints(world, {"A": ["01001"]}), {})


class RanksTest(unittest.TestCase):
    def city(self, id, pop, gdp, growth, food):
        return {"id": id, "population": pop, "gdp": gdp, "growth": growth,
                "yields": {"food": food, "production": 1, "gold": gdp, "science": None, "culture": 1}}

    def test_ranks_and_peers(self):
        cs = [self.city("A", 1000, 100.0, 0.01, 5), self.city("B", 500, 100.0, None, 9),
              self.city("C", 450, None, 0.05, 1), self.city("D", 100, 1.0, 0.02, 1)]
        cities.add_ranks(cs)
        r = {c["id"]: c["ranks"] for c in cs}
        self.assertEqual([r[i]["population"] for i in "ABCD"], [1, 2, 3, 4])
        self.assertEqual([r[i]["gdp_per_capita"] for i in "ABCD"], [2, 1, None, 3])
        self.assertEqual([r[i]["growth"] for i in "ABCD"], [3, None, 1, 2])
        self.assertEqual([r[i]["food"] for i in "ABCD"], [2, 1, 3, 4])  # tie C/D keeps population order
        self.assertIsNone(r["A"]["science"])
        self.assertEqual(set(r["A"]), set(cities.RANK_KEYS))
        self.assertEqual(cs[1]["peers"][:2], ["C", "A"])  # by ratio: 450/500 is closer than 1000/500
        self.assertTrue(all(c["id"] not in c["peers"] and len(c["peers"]) == 3 for c in cs))


class PopSeriesTest(unittest.TestCase):
    """Regional.pop_series: CBS population per year on today's borders (a changed area gives null)."""

    def reg(self):
        rec = lambda pop, area: {"TotaleBevolking_1": pop, "TotaleOppervlakte_217": area}
        return Regional({"year": 2026, "pop_years": [2022, 2026], "regio": {
            "GM0001": {"2022": rec(100.0, 10.0), "2023": rec(None, None), "2026": rec(112.4, 10.0)},
            "GM0002": {"2022": rec(100.0, 5.0), "2026": rec(300.0, 10.0)},  # borders changed
            "GM0003": {"2026": {"TotaleBevolking_1": None}},
        }})

    def test_series(self):
        self.assertEqual(self.reg().pop_series("GM0001"), {"2022": 100, "2023": None, "2026": 112})

    def test_border_change_and_missing(self):
        reg = self.reg()
        self.assertEqual(reg.pop_series("GM0002"), {"2022": None, "2026": 300})
        self.assertIsNone(reg.pop_series("GM0003"))
        self.assertIsNone(reg.pop_series("GM9999"))


class ResourceSummaryTest(unittest.TestCase):
    def test_summary(self):
        types = [{"id": "wind", "unit": "MW"}, {"id": "oil", "unit": "km² play area"}, {"id": "gold", "unit": "employees"}]
        items = [{"type": "wind", "value": 500, "state": "TX"}, {"type": "wind", "value": 700.4, "state": "TX"},
                 {"type": "wind", "value": 600, "state": "IA"}, {"type": "oil", "value": 9000, "state": "TX"},
                 {"type": "oil", "value": 9000, "state": "TX"}]
        s = resources.summarize(items, types)
        self.assertEqual(s["national"]["wind"], {"count": 3, "value": 1800, "unit": "MW"})
        self.assertEqual(s["national"]["oil"], {"count": 2, "value": None, "unit": "km² play area"})
        self.assertEqual(s["national"]["gold"], {"count": 0, "value": 0, "unit": "employees"})
        self.assertEqual(list(s["states"]), ["IA", "TX"])
        self.assertEqual(s["states"]["TX"]["wind"]["value"], 1200)
        self.assertNotIn("gold", s["states"]["TX"])
        self.assertTrue(s["note"])


class StateLandTest(unittest.TestCase):
    def test_land_shares(self):
        keys = states.PCT_KEYS
        world = {"owner": [0, 0, 0, 1], "cover": [1, 7, 0, 1],
                 "pct": {k: ([100, 50, 0, 10] if k == "forest" else [0, 50, 0, 0] if k == "crop" else [0] * 4) for k in keys}}
        land = states.land_shares(world, 0)  # cell 2 has no land-cover samples: left out
        self.assertEqual(land["forest"], 0.75)
        self.assertEqual(land["crop"], 0.25)
        self.assertIsNone(states.land_shares(world, 5))


if __name__ == "__main__":
    unittest.main()
