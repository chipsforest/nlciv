"""Unit tests for village (dorp) population estimation and data validation."""

import json
import tempfile
import unittest
from pathlib import Path

from pipeline.build import cities, villages


class VillagePopulationTest(unittest.TestCase):
    def test_word_boundary_prevents_short_substring_match(self):
        wpls = [
            {"name": "Ee", "lon": 6.1, "lat": 53.3},
            {"name": "Heerenveen", "lon": 5.9, "lat": 52.96},
        ]
        wijken = [{"code": "WK1", "name": "Wijk 01 Heerenveen", "lon": 5.91, "lat": 52.96}]
        pops = villages.estimate_wpl_populations(wpls, wijken, {"WK1": 28_000}, lat_ref=53.1)
        self.assertEqual(pops["Heerenveen"], 28_000)
        self.assertEqual(pops["Ee"], 0)

    def test_unmatched_city_wijk_goes_to_primary_core_not_sibling_dorp(self):
        wpls = [
            {"name": "Amsterdam", "lon": 4.90, "lat": 52.37},
            {"name": "Weesp", "lon": 5.04, "lat": 52.31},
        ]
        wijken = [
            {"code": "WK_Z", "name": "Bijlmer Oost", "lon": 4.98, "lat": 52.32},  # geometrically closer to Weesp
            {"code": "WK_W", "name": "Wijk Weesp", "lon": 5.04, "lat": 52.31},
        ]
        pops = villages.estimate_wpl_populations(
            wpls, wijken, {"WK_Z": 85_000, "WK_W": 13_700}, lat_ref=52.35, primary_core="Amsterdam"
        )
        self.assertEqual(pops["Amsterdam"], 85_000)
        self.assertEqual(pops["Weesp"], 13_700)

    def test_non_city_unmatched_wijk_snaps_to_nearest_woonplaats(self):
        wpls = [
            {"name": "Mijdrecht", "lon": 4.86, "lat": 52.21},
            {"name": "Abcoude", "lon": 4.97, "lat": 52.27},
        ]
        wijken = [{"code": "WK_A", "name": "Buitengebied Oost", "lon": 4.96, "lat": 52.26}]
        pops = villages.estimate_wpl_populations(wpls, wijken, {"WK_A": 8_200}, lat_ref=52.24)
        self.assertEqual(pops["Abcoude"], 8_200)
        self.assertEqual(pops["Mijdrecht"], 0)

    def test_urban_core_choice_returns_primary_name_and_coords(self):
        wpls = [
            {"name": "Hoofddorp", "lon": 4.69, "lat": 52.30},
            {"name": "Nieuw-Vennep", "lon": 4.63, "lat": 52.26},
        ]
        wijken = [
            {"code": "WK_H", "name": "Wijk 01 Hoofddorp", "lon": 4.695, "lat": 52.305},
            {"code": "WK_N", "name": "Wijk 02 Nieuw-Vennep", "lon": 4.63, "lat": 52.26},
        ]
        core, (lon, lat) = cities.urban_core_choice(
            "Haarlemmermeer", wpls, wijken, {"WK_H": 75_000, "WK_N": 32_000}, (4.65, 52.28)
        )
        self.assertEqual(core, "Hoofddorp")
        self.assertAlmostEqual(lon, 4.695, places=3)
        self.assertAlmostEqual(lat, 52.305, places=3)


class VillageCheckTest(unittest.TestCase):
    def test_check_missing_and_duplicate_core_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            self.assertEqual(villages.check(d)[0][0], "NOTE")

            (d / "cities.json").write_text(json.dumps([{"id": "GM0479", "name": "Zaanstad"}]), encoding="utf-8")
            items = [
                {
                    "name": f"Dorp {i}",
                    "muni": "Test",
                    "gm": "GM0001",
                    "state": 0,
                    "x": 100.0,
                    "y": 100.0,
                    "cell": i,
                    "pop": 100,
                    "city": None,
                }
                for i in range(2000)
            ]
            (d / "villages.json").write_text(json.dumps({"villages": items, "excluded_cores": 56}), encoding="utf-8")
            self.assertEqual(villages.check(d)[0][0], "PASS")

            items[0].update({"name": "Zaanstad", "city": "GM0479"})
            (d / "villages.json").write_text(json.dumps({"villages": items, "excluded_cores": 56}), encoding="utf-8")
            self.assertEqual(villages.check(d)[0][0], "FAIL")
