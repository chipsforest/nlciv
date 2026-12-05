"""citizens builder: Dutch CBS StatLine rows, largest-remainder figures, null rows, specialists and check()."""

import json
import tempfile
import unittest
from pathlib import Path

from pipeline.build import citizens as C


def nl_reg(scale=1.0, occ_override=None, drop=()):
    """A synthetic cbs_regional data dict with NL01 and GM0363 / PV27."""
    def occ(extra=None):
        base = {
            "T001014": round(100000 * scale),
            "A000209": round(10000 * scale),
            "A053019": round(20000 * scale),
            "A000161": round(5000 * scale),
            "A000228": round(5000 * scale),
            "A000287": round(15000 * scale),
            "A000305": round(10000 * scale),
            "A000182": round(10000 * scale),
            "A000192": round(10000 * scale),
            "A053020": round(5000 * scale),
            "A000316": round(10000 * scale),
        }
        if extra:
            base.update(extra)
        return base

    def regio():
        return {
            "2026": {
                "TotaleBevolking_1": round(100000 * scale),
                "k_0Tot15Jaar_4": round(15000 * scale),
                "k_15Tot25Jaar_5": round(12000 * scale),
                "k_25Tot45Jaar_6": round(28000 * scale),
                "k_45Tot65Jaar_7": round(25000 * scale),
                "k_65Tot80Jaar_8": round(15000 * scale),
                "k_80JaarOfOuder_9": round(5000 * scale),
                "Nederland_14": round(65000 * scale),
                "EuropaExclusiefNederland_15": round(15000 * scale),
                "BuitenEuropa_16": round(20000 * scale),
            }
        }

    def edu():
        return {
            "Bevolking_1": round(80000 * scale),
            "k_11Basisonderwijs_5": 10.0,
            "k_12VmboHavoVwoOnderbouwMbo1_6": 15.0,
            "k_2HavoVwoMbo24_3": 40.0,
            "k_31HboWoBachelor_8": 20.0,
            "k_32HboWoMasterDoctor_9": 15.0,
        }

    def mob():
        return {
            "T001093": {"trips_yr": 160},
            "A048583": {"trips_yr": 70},
            "A048584": {"trips_yr": 10},
            "A018981": {"trips_yr": 15},
            "A018982": {"trips_yr": 10},
            "A018984": {"trips_yr": 40},
            "A018985": {"trips_yr": 10},
        }

    d = {
        "year": 2026,
        "regio": {"NL01": regio(), "GM0363": regio()},
        "occ": {"NL01": occ(), "GM0363": occ(occ_override)},
        "edu": {"NL01": edu(), "GM0363": edu()},
        "mob": {"NL01": mob(), "PV27": mob()},
    }
    for k in drop:
        if k == "occ":
            d["occ"].pop("GM0363", None)
        elif k == "edu":
            d["edu"].pop("GM0363", None)
    return d


class LargestRemainderTest(unittest.TestCase):
    def test_sums_exactly(self):
        for vals in ({"a": 1, "b": 1, "c": 1}, {"a": 0.2, "b": 0.3, "c": 99.5}, {"a": 7, "b": 0, "c": 13}):
            for n in (1, 10, 20):
                self.assertEqual(sum(C.largest_remainder(vals, n).values()), n)

    def test_proportional_and_deterministic(self):
        self.assertEqual(C.largest_remainder({"a": 50, "b": 30, "c": 20}, 10), {"a": 5, "b": 3, "c": 2})
        self.assertEqual(C.largest_remainder({"a": 1, "b": 1, "c": 1}, 1), {"a": 1, "b": 0, "c": 0})

    def test_zero_and_negative(self):
        self.assertEqual(C.largest_remainder({"a": 0, "b": 0}, 10), {"a": 0, "b": 0})
        self.assertEqual(C.largest_remainder({"a": -5, "b": 5}, 4), {"a": 0, "b": 4})


class RowTest(unittest.TestCase):
    def test_dutch_rows_and_figures(self):
        reg = nl_reg()
        nat = C.full_row(reg, "NL01", "NL01", None)
        city = C.full_row(reg, "GM0363", "PV27", nat)
        self.assertEqual(city["workforce"]["counts"]["scholar"], 10000)
        self.assertEqual(city["workforce"]["counts"]["clerk"], 20000)
        self.assertEqual(sum(city["workforce"]["figures"].values()), 20)
        self.assertEqual(city["age"]["counts"], {"child": 15000, "young": 40000, "midlife": 25000, "elder": 20000})
        self.assertEqual(sum(city["age"]["figures"].values()), 10)
        self.assertEqual(city["commute"]["counts"]["bike"], 40)
        self.assertEqual(city["commute"]["counts"]["transit"], 25)
        self.assertEqual(city["commute"]["counts"]["other"], 5)
        self.assertEqual(sum(city["commute"]["figures"].values()), 10)
        self.assertAlmostEqual(city["education"]["bachelors_plus"], 0.35, places=3)
        self.assertEqual(sum(city["education"]["counts"].values()), 80000)
        self.assertEqual(city["nativity"]["foreign_born"], 0.2)
        self.assertEqual(sum(city["nativity"]["counts"].values()), 100000)

    def test_missing_table_is_null_not_zero(self):
        reg = nl_reg(drop=("occ", "edu"))
        city = C.full_row(reg, "GM0363", "PV27", None)
        self.assertIsNone(city["workforce"])
        self.assertIsNone(city["education"])
        self.assertIsNotNone(city["age"])
        self.assertIsNone(C.full_row(reg, "GM9999", "PV99", None))

    def test_specialists(self):
        reg = nl_reg(occ_override={"A053019": 45000, "A000316": 2000})
        nat = C.full_row(reg, "NL01", "NL01", None)
        city = C.full_row(reg, "GM0363", "PV27", nat)
        sp = city["specialists"]
        self.assertEqual(sp[0]["key"], "engineer")
        self.assertGreaterEqual(sp[0]["ratio"], C.SPECIALIST_HIGH)
        self.assertTrue(any(s["key"] == "maker" and s["ratio"] <= C.SPECIALIST_LOW for s in sp))


class CheckTest(unittest.TestCase):
    def doc(self):
        reg = nl_reg()
        nat = C.full_row(reg, "NL01", "NL01", None)
        nat.pop("reliable")
        return {"version": 1, "vintage": "CBS StatLine (2026)", "year": 2026, "sources": ["cbs_regional"],
                "figures": dict(C.FIGURES), "groups": C.GROUPS, "national": nat,
                "cities": {"GM0363": C.full_row(reg, "GM0363", "PV27", nat), "GM0001": None}}

    def run_check(self, doc, cities=None):
        with tempfile.TemporaryDirectory() as tmp:
            if doc is not None:
                (Path(tmp) / "citizens.json").write_text(json.dumps(doc))
            if cities is not None:
                (Path(tmp) / "cities.json").write_text(json.dumps(cities))
            return C.check(Path(tmp))

    def test_missing_file_is_a_note(self):
        self.assertEqual([lv for lv, _ in self.run_check(None)], ["NOTE"])

    def test_valid(self):
        lines = self.run_check(self.doc(), [{"id": "GM0363"}, {"id": "GM0001"}])
        self.assertFalse([m for lv, m in lines if lv == "FAIL"], lines)

    def test_violations(self):
        d = self.doc()
        d["cities"]["GM0363"]["workforce"]["figures"]["engineer"] += 1
        self.assertTrue(any(lv == "FAIL" for lv, _ in self.run_check(d)))
        d = self.doc()
        self.assertTrue(any(lv == "FAIL" for lv, _ in self.run_check(d, [{"id": "GM0363"}, {"id": "GM9999"}])))
        d = self.doc()
        d["groups"]["age"].pop()
        self.assertTrue(any(lv == "FAIL" for lv, _ in self.run_check(d)))


if __name__ == "__main__":
    unittest.main()
