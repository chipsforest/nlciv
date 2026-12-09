"""Unit tests for curated Dutch landmark wonders and Randmeren border lakes."""

import unittest

from pipeline.build import wonders, world as W
from pipeline.core.paths import WEB_DATA


class DutchLandmarksTest(unittest.TestCase):
    def test_landmark_definitions_are_unique_and_well_formed(self):
        ids = [lm["id"] for lm in wonders.DUTCH_LANDMARKS]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn("landmark-asml", ids)
        self.assertIn("landmark-keukenhof", ids)
        self.assertIn("landmark-kinderdijk", ids)
        self.assertIn("landmark-zaanse-schans", ids)
        self.assertIn("landmark-giethoorn", ids)
        self.assertIn("landmark-maeslantkering", ids)
        self.assertIn("landmark-oosterscheldekering", ids)
        self.assertIn("landmark-afsluitdijk", ids)
        self.assertIn("landmark-vredespaleis", ids)
        self.assertIn("landmark-zandvoort", ids)

    def test_wonders_check_passes_with_landmarks(self):
        results = wonders.check(WEB_DATA)
        levels = [lvl for lvl, _ in results]
        self.assertNotIn("FAIL", levels)
        self.assertNotIn("WARN", levels)

    def test_randmeren_lake_set_covers_flevoland_border(self):
        self.assertTrue({"IJmeer", "Gooimeer", "Eemmeer", "Wolderwijd", "Veluwemeer", "Ketelmeer"} <= W.RANDMEREN_LAKES)
