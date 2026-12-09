"""Unit tests for curated Dutch landmark wonders and Randmeren border lakes."""

import unittest

from pipeline.build import military, profile, wonders, world as W
from pipeline.core.paths import WEB_DATA
from pipeline.core.store import load_interim


class DutchLandmarksTest(unittest.TestCase):
    def test_landmark_definitions_are_unique_and_well_formed(self):
        ids = [lm["id"] for lm in wonders.DUTCH_LANDMARKS]
        self.assertEqual(len(ids), len(set(ids)))
        for expected in (
            "landmark-asml",
            "landmark-keukenhof",
            "landmark-kinderdijk",
            "landmark-zaanse-schans",
            "landmark-giethoorn",
            "landmark-maeslantkering",
            "landmark-oosterscheldekering",
            "landmark-afsluitdijk",
            "landmark-vredespaleis",
            "landmark-zandvoort",
            "landmark-estec",
            "landmark-hunebedden",
            "landmark-de-haar",
        ):
            self.assertIn(expected, ids)

    def test_wonders_check_passes_with_landmarks(self):
        results = wonders.check(WEB_DATA)
        levels = [lvl for lvl, _ in results]
        self.assertNotIn("FAIL", levels)
        self.assertNotIn("WARN", levels)

    def test_military_check_passes(self):
        results = military.check(WEB_DATA)
        levels = [lvl for lvl, _ in results]
        self.assertNotIn("FAIL", levels)
        self.assertNotIn("WARN", levels)

    def test_merger_cities_keep_constant_border_growth(self):
        reg = profile.Regional(load_interim("cbs_regional"))
        for code in ("GM0363", "GM1992"):  # Amsterdam + Weesp, Voorne aan Zee
            g, reason = reg.growth(code)
            self.assertIsNotNone(g, f"{code} growth failed: {reason}")
            self.assertGreater(g, 0.0)
            self.assertLess(g, 0.25)

    def test_randmeren_lake_set_covers_flevoland_border(self):
        self.assertTrue({"IJmeer", "Gooimeer", "Eemmeer", "Wolderwijd", "Veluwemeer", "Ketelmeer"} <= W.RANDMEREN_LAKES)
