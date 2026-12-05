"""districts builder: CBS SBI 2008 matrix extraction, suppression, LQ, the district rule, badges and check()."""

import json
import tempfile
import unittest
from pathlib import Path

from pipeline.build import districts as D


def sbi_matrix():
    """Nation of 1,000,000 jobs; GM0001 (Campus/Manufacturing/Harbor), GM0002 (missing B, recovered via B-E)."""
    nat = {
        "TOTAL": 1_000_000,
        "A": 10000, "B": 1000, "C": 80000, "D": 4000, "E": 4000, "F": 40000,
        "G": 150000, "H": 50000, "I": 50000, "J": 40000, "K": 30000, "L": 10000,
        "M": 80000, "N": 100000, "O": 70000, "P": 70000, "Q": 170000, "R": 20000, "S": 20000,
    }
    gm1 = dict(nat, TOTAL=100000, C=20000, F=4000, B=None, J=8000, M=15000, P=10000, H=15000, D=400, E=400,
               K=2000, L=500, N=5000, I=3000, O=5000, R=1000)
    gm2 = dict(nat, TOTAL=50000, C=4000, B=500, F=1000, J=3500, M=2000, P=5000, H=6000, D=200, E=200,
               K=1000, L=400, N=2000, I=2000, O=1000, R=500)
    return {"NL01": nat, "GM0001": gm1, "GM0002": gm2, "GM0003": {"TOTAL": None, "C": None}}


class MetricsTest(unittest.TestCase):
    def setUp(self):
        self.m = D.Metrics(sbi_matrix(), "NL01")

    def test_extract_sbi_recovers_single_missing(self):
        econ = {
            "sbi_total_key": "T001081",
            "jobs_sbi_sections": {"305700": "B", "307500": "C", "346600": "D", "348000": "E"},
            "jobs": {"GM0001": {"T001081": 10000, "300002": 1000, "305700": None, "307500": 800, "346600": 100, "348000": 50}},
        }
        mat = D._extract_sbi_matrix(econ)
        self.assertEqual(mat["GM0001"]["B"], 50)

    def test_suppressed_sections_counted_and_all_suppressed_is_null(self):
        v = self.m.industry(["C", "B", "F"], D.ALL_OWN, ["GM0001"])
        self.assertEqual(v["emp"], 24000)
        self.assertEqual(v["suppressed"], 1)
        self.assertIsNone(self.m.industry(["C"], D.ALL_OWN, ["GM0003"])["emp"])

    def test_totals_skip_null(self):
        self.assertEqual(self.m.total(["GM0001", "GM0003"]), {"emp": 100000, "known": 1})
        self.assertIsNone(self.m.total(["GM0003"])["emp"])

    def test_lq_and_excess(self):
        self.assertAlmostEqual(D.lq(20000, 100000, 80000, 1_000_000), 2.5)
        self.assertIsNone(D.lq(None, 100000, 80000, 1_000_000))
        self.assertIsNone(D.lq(5, 0, 80000, 1_000_000))
        self.assertEqual(D.excess(1000, 0.8), 0)
        self.assertAlmostEqual(D.excess(1000, 4), 750)


class RuleTest(unittest.TestCase):
    def setUp(self):
        self.m = D.Metrics(sbi_matrix(), "NL01")

    def test_broad_district_with_lower_bound(self):
        ds = D.evaluate(self.m, ["GM0001"], 100000)
        iz = next(d for d in ds if d["id"] == "industrial_zone")
        self.assertEqual(iz["via"], "broad")
        self.assertTrue(iz["lower_bound"])
        self.assertEqual(iz["suppressed"], 1)

    def test_harbor_needs_water(self):
        self.assertIn("harbor", [d["id"] for d in D.evaluate(self.m, ["GM0002"], 50000, wet=True)])
        self.assertNotIn("harbor", [d["id"] for d in D.evaluate(self.m, ["GM0002"], 50000, wet=False)])

    def test_ranked_by_strength_and_capped(self):
        ds = D.evaluate(self.m, ["GM0001"], 100000)
        self.assertEqual([d["strength"] for d in ds], sorted((d["strength"] for d in ds), reverse=True))
        self.assertLessEqual(len(ds), D.MAX_PER_CITY)

    def test_badges(self):
        ds = D.evaluate(self.m, ["GM0001"], 100000)
        b = D.badge_for(ds[0])
        self.assertEqual(b["district"], ds[0]["id"])
        self.assertIsNone(D.badge_for(None))
        gov = {"id": "government_plaza", "lq": 3.9, "sub": "O", "sub_lq": 3.9, "lower_bound": False}
        self.assertEqual(D.badge_for(gov, capital=True)["label"], "Capital city")
        self.assertEqual(D.badge_for(gov, state_capital=True)["label"], "Seat of government")

    def test_one_vocabulary_of_nicknames(self):
        for d in D.CATALOG:
            label = d["badge"]["label"]
            self.assertNotRegex(label, r"(al|ic|ary)$", d["id"])
            self.assertIn(" ", label)

    def test_extreme_district_names_the_badge(self):
        ds = [{"id": "industrial_zone", "lq": 1.6, "share": 0.13, "strength": 13245},
              {"id": "government_plaza", "lq": 5.0, "share": 0.047, "strength": 11693}]
        self.assertEqual(D.badge_district(ds)["id"], "government_plaza")
        ds[1]["share"] = 0.02
        self.assertEqual(D.badge_district(ds)["id"], "industrial_zone")
        self.assertIsNone(D.badge_district([]))

    def test_college_town_when_campus_withheld(self):
        univ = [("TU Delft", 26000)]
        b = D.college_badge(univ, 100000, campus_withheld=True)
        self.assertEqual((b["label"], b["district"], b["basis"], b["withheld"]), ("College town", "campus", "duo", True))
        self.assertIsNone(D.college_badge(univ, 100000, campus_withheld=False))


class CheckTest(unittest.TestCase):
    def doc(self):
        m = D.Metrics(sbi_matrix(), "NL01")
        ds = D.evaluate(m, ["GM0001"], 100000)
        return {"version": 1, "vintage": "v", "year": 2025, "sources": ["cbs_economy"], "rule": {"text": D.RULE_TEXT},
                "catalog": D.CATALOG, "industries": {"C": {"title": "Manufacturing", "us_emp": 80000}},
                "national": {"emp": 1_000_000, "avg_pay": None},
                "cities": {"GM0001": {"emp": 100000, "avg_pay": None, "counties": [1, 1],
                                      "top": [{"naics": "C", "emp": 20000, "lq": 2.5}],
                                      "districts": ds, "badge": D.badge_for(ds[0])},
                           "GM0003": None},
                "counties": {}}

    def run_check(self, doc, cities=None):
        with tempfile.TemporaryDirectory() as tmp:
            if doc is not None:
                (Path(tmp) / "districts.json").write_text(json.dumps(doc))
            if cities is not None:
                (Path(tmp) / "cities.json").write_text(json.dumps(cities))
            return D.check(Path(tmp))

    def test_missing_file_is_a_note(self):
        self.assertEqual([lv for lv, _ in self.run_check(None)], ["NOTE"])

    def test_valid(self):
        lines = self.run_check(self.doc(), [{"id": "GM0001"}, {"id": "GM0003"}])
        self.assertFalse([m for lv, m in lines if lv == "FAIL"], lines)

    def test_violations(self):
        cases = {
            "badge": lambda d: d["cities"]["GM0001"].update(badge=None),
            "badge district": lambda d: d["cities"]["GM0001"]["badge"].update(district="spaceport"),
            "duo badge": lambda d: d["cities"]["GM0001"].update(badge={"district": "campus", "basis": "duo"}),
            "lower_bound": lambda d: d["cities"]["GM0001"]["districts"][0].update(lower_bound=False, suppressed=3),
            "unknown": lambda d: d["cities"]["GM0001"]["districts"].append({"id": "spaceport", "emp": 1}),
            "catalog": lambda d: d["catalog"].pop(),
            "top": lambda d: d["cities"]["GM0001"]["top"].append({"naics": "Z"}),
        }
        for what, change in cases.items():
            d = self.doc()
            change(d)
            with self.subTest(what=what):
                self.assertTrue(any(lv == "FAIL" for lv, _ in self.run_check(d)), what)
        self.assertTrue(any(lv == "FAIL" for lv, _ in self.run_check(self.doc(), [{"id": "GM0001"}, {"id": "GM9999"}])))


class CapitalTest(unittest.TestCase):
    def test_provincial_capital_cities_only(self):
        self.assertTrue(D.holds_state_capital({"name": "Den Haag", "state": "ZH"}))
        self.assertTrue(D.holds_state_capital({"name": "Groningen", "state": "GR"}))
        self.assertFalse(D.holds_state_capital({"name": "Rotterdam", "state": "ZH"}))


if __name__ == "__main__":
    unittest.main()
