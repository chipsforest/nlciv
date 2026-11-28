"""Dutch lenses (pipeline/build/lenses.py): the municipal figures from CBS 70072ned (shares, years, border guards,
nulls instead of 0), the spreading of municipalities over hexes (people counted once, area weights, unsampled
municipalities), the lens metadata contract and the builder check. Tiny synthetic inputs; no data files needed.
Adapted from the ideas of tests/legacy_us/test_county_lenses.py (null never 0, county values spread to hexes, check())."""

import contextlib
import io
import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline.build import lenses
from pipeline.build.profile import Regional
from pipeline.core.geo import RDNew
from pipeline.core.hexgrid import HexGrid

YEARS = [2022, 2023, 2024, 2025, 2026]


def rec(pop, area=10.0, land=9.0, **kw):
    return {"TotaleBevolking_1": pop, "TotaleOppervlakte_217": area, "Land_218": land, **kw}


def full(pop, young, old1, old2, nl, eu, out, woz=400, **kw):
    """A 2026-style record: age bands, origin split, WOZ value (thousands of euros)."""
    return rec(pop, k_0Tot15Jaar_4=young, k_65Tot80Jaar_8=old1, k_80JaarOfOuder_9=old2, Nederland_14=nl,
               EuropaExclusiefNederland_15=eu, BuitenEuropa_16=out, GemiddeldeWOZWaardeVanWoningen_63=woz, **kw)


def regional():
    return Regional({
        "year": 2026,
        "pop_years": YEARS,
        "regio": {
            "GM0001": {
                "2022": rec(1250.0, AgrarischTerrein_227=450.0),
                "2025": rec(950.0, Koopwoningen_64=60.0, HuurwoningenTotaal_65=40.0, InBezitWoningcorporatie_66=25.0),
                "2026": full(1000.0, 150.0, 120.0, 80.0, 700.0, 100.0, 200.0, woz=439),
            },
            "GM0002": {  # merger since 2022: area differs, so no growth and no agricultural share
                "2022": rec(1500.0, 5.0, 4.5, AgrarischTerrein_227=0.0),
                "2025": rec(1900.0, Koopwoningen_64=50.0, HuurwoningenTotaal_65=50.0, InBezitWoningcorporatie_66=10.0),
                "2026": full(2000.0, 300.0, 200.0, 100.0, 1500.0, 300.0, 200.0, woz=300),
            },
            "GM0003": {  # CBS has no origin split, no WOZ and no tenure figure; the age bands do not add up to a share
                "2022": rec(450.0),
                "2026": rec(500.0, k_0Tot15Jaar_4=900.0, k_65Tot80Jaar_8=10.0, k_80JaarOfOuder_9=None),
            },
        },
    })


CODES = ["GM0001", "GM0002", "GM0003"]


class FiguresTest(unittest.TestCase):
    def setUp(self):
        self.f = lenses.Figures(regional(), CODES)

    def test_years_are_the_latest_with_figures(self):
        self.assertEqual(self.f.year["pop"], 2026)
        self.assertEqual(self.f.year["origin"], 2026)
        self.assertEqual(self.f.year["tenure"], 2025)  # nothing published for 2026
        self.assertEqual(self.f.year["agri"], 2022)

    def test_year_needs_enough_municipalities(self):
        reg = Regional({"year": 2026, "pop_years": YEARS, "regio": {
            "A": {"2026": rec(1.0), "2025": rec(1.0, Koopwoningen_64=50.0)},
            "B": {"2026": rec(1.0), "2025": rec(1.0, Koopwoningen_64=40.0)},
            "C": {"2026": rec(1.0, Koopwoningen_64=30.0), "2025": rec(1.0)},
        }})
        self.assertEqual(lenses.latest_year(reg, ["A", "B", "C"], "Koopwoningen_64"), 2025)  # 2026 has 1 of 3, 2025 has 2 of 3
        self.assertIsNone(lenses.latest_year(reg, ["A", "B", "C"], "Koopwoningen_64", share=0.9))
        self.assertIsNone(lenses.latest_year(reg, [], "Koopwoningen_64"))

    def test_age_shares(self):
        self.assertAlmostEqual(self.f.age_young("GM0001"), 0.15)
        self.assertAlmostEqual(self.f.age_old("GM0001"), 0.2)  # 65-80 and 80+ together
        self.assertAlmostEqual(self.f.age_old("GM0002"), 0.15)

    def test_missing_term_or_impossible_share_is_null(self):
        self.assertIsNone(self.f.age_old("GM0003"))  # the 80+ band is missing: not summed as 0
        self.assertIsNone(self.f.age_young("GM0003"))  # 900 of 500 is not a share: dropped, not clamped
        self.assertIsNone(self.f.age_old("GM9999"))

    def test_origin_shares_partition_the_population(self):
        for code in ("GM0001", "GM0002"):
            parts = [self.f.origin_nl(code), self.f.origin_eu(code), self.f.origin_out(code)]
            self.assertAlmostEqual(sum(parts), 1.0)
        self.assertAlmostEqual(self.f.origin_out("GM0001"), 0.2)
        self.assertIsNone(self.f.origin_out("GM0003"))  # no figure is null, never 0

    def test_home_value_is_thousands_of_euros(self):
        self.assertEqual(self.f.home_value("GM0001"), 439000)
        self.assertIsNone(self.f.home_value("GM0003"))

    def test_tenure_is_a_percentage_of_the_latest_year(self):
        self.assertAlmostEqual(self.f.owner("GM0001"), 0.6)
        self.assertAlmostEqual(self.f.rent("GM0001"), 0.4)
        self.assertAlmostEqual(self.f.corporation("GM0001"), 0.25)
        self.assertIsNone(self.f.owner("GM0003"))
        reg = Regional({"year": 2026, "pop_years": YEARS, "regio": {"A": {"2026": rec(1.0, Koopwoningen_64=120.0)}}})
        self.assertIsNone(lenses.Figures(reg, ["A"]).owner("A"))  # 120% is impossible

    def test_agricultural_share_uses_land_area_of_its_year(self):
        self.assertAlmostEqual(self.f.agri_share("GM0001"), 450 / 900)  # 450 ha of 9 km² of land

    def test_agricultural_share_needs_the_same_borders_and_keeps_a_real_zero(self):
        self.assertIsNone(self.f.agri_share("GM0002"))  # area 5 km² in 2022, 10 km² now
        reg = Regional({"year": 2026, "pop_years": YEARS, "regio": {
            "Z": {"2022": rec(10.0, AgrarischTerrein_227=0.0), "2026": rec(10.0)}}})
        self.assertEqual(lenses.Figures(reg, ["Z"]).agri_share("Z"), 0.0)  # CBS published 0 ha: a real 0
        self.assertIsNone(self.f.agri_share("GM0003"))  # no figure at all

    def test_growth_has_the_border_guard(self):
        self.assertAlmostEqual(self.f.growth("GM0001"), -0.2)  # 1250 -> 1000: shrinking is a real, negative figure
        self.assertIsNone(self.f.growth("GM0002"))
        self.assertAlmostEqual(self.f.growth("GM0003"), 500 / 450 - 1, places=4)

    def test_density_is_people_per_km2_of_land(self):
        self.assertAlmostEqual(self.f.density("GM0001"), 1000 / 9)
        self.assertIsNone(self.f.density("GM9999"))


class HelpersTest(unittest.TestCase):
    def test_ratio_is_null_when_a_term_or_the_base_is_missing(self):
        self.assertAlmostEqual(lenses.ratio({"a": 1, "b": 3, "n": 8}, ["a", "b"], "n"), 0.5)
        self.assertIsNone(lenses.ratio({"a": 1, "b": None, "n": 8}, ["a", "b"], "n"))
        self.assertIsNone(lenses.ratio({"a": 1, "n": 0}, ["a"], "n"))

    def test_nice_rounds_outward_to_two_digits(self):
        self.assertEqual(lenses.nice(1234, True), 1300)
        self.assertEqual(lenses.nice(1234, False), 1200)
        self.assertEqual(lenses.nice(0, True), 0)

    def test_percentile_domain(self):
        self.assertIsNone(lenses.percentile_domain([None, None], False))
        d = lenses.percentile_domain([None] + list(range(1, 101)), False)
        self.assertEqual(d, [2, 98])
        self.assertEqual(lenses.percentile_domain([0, 0, 5, 10], True), [5, 10])  # a log scale skips non-positive values
        flat = lenses.percentile_domain([3, 3, 3], False)  # every value equal: still a scale with lo < hi
        self.assertEqual(flat[0], 3)
        self.assertGreater(flat[1], 3)

    def test_symmetric_domain_is_centred_on_zero(self):
        d = lenses.symmetric_domain([-1.0, 0.5, 2.0, None, 8.0])
        self.assertEqual(d[0], -d[1])
        self.assertGreater(d[1], 0)
        self.assertEqual(lenses.symmetric_domain([0.0, 0.0]), [-1.0, 1.0])  # no change anywhere: still a drawable scale
        self.assertIsNone(lenses.symmetric_domain([None]))
        self.assertEqual(lenses.symmetric_domain([-3.0, 1.0])[0], -3.0)


class SpreadTest(unittest.TestCase):
    # municipality 0: 7 points in cell 0 and 3 in cell 1; municipality 1: 3 in cell 1, 7 in cell 2; cell 3 is water
    samples = [[0] * 7, [0, 0, 0, 1, 1, 1, -1], [1] * 7, []]

    def test_people_are_counted_exactly_once(self):
        parts, area = lenses.distribute(self.samples, [1000, 2000], {})
        self.assertEqual(parts[0], [(0, 700.0)])
        self.assertEqual(sorted(parts[1]), [(0, 300.0), (1, 600.0)])
        self.assertEqual(parts[3], [])
        self.assertAlmostEqual(sum(p for ps in parts for _, p in ps), 3000)
        self.assertEqual(sorted(area[1]), [(0, 3), (1, 3)])  # sample points, for the area-weighted lenses

    def test_unknown_population_is_skipped_not_spread_as_zero(self):
        parts, area = lenses.distribute(self.samples, [1000, None], {})
        self.assertEqual(parts[2], [])
        self.assertAlmostEqual(sum(p for ps in parts for _, p in ps), 1000)

    def test_an_unsampled_municipality_goes_whole_to_one_cell_without_area_weight(self):
        samples = [[0] * 7, [0] * 7]
        parts, area = lenses.distribute(samples, [100, 40], {1: [1]})
        self.assertEqual(parts[1], [(0, 50.0), (1, 40)])  # municipality 0 has 14 points: half its people per cell
        self.assertEqual(area[1], [(0, 7)])

    def test_weighted_mean_ignores_nulls_and_never_returns_zero_for_nothing(self):
        parts = [(0, 100.0), (1, 300.0), (2, 600.0)]
        self.assertAlmostEqual(lenses.wmean(parts, [10.0, 20.0, None], 4), 17.5)
        self.assertIsNone(lenses.wmean(parts, [None, None, None], 4))
        self.assertIsNone(lenses.wmean([], [], 4))

    def test_hex_growth_is_the_change_of_the_summed_populations(self):
        # 110 residents now (was 100) and 300 now (was 200): (410) / (300) - 1; the third has no figure and is left out
        g = lenses.hex_growth([(0, 110.0), (1, 300.0), (2, 999.0)], [0.1, 0.5, None])
        self.assertAlmostEqual(g, 410 / 300 - 1)
        self.assertIsNone(lenses.hex_growth([(0, 5.0)], [None]))
        self.assertIsNone(lenses.hex_growth([], []))


class PlaceUnsampledTest(unittest.TestCase):
    grid = HexGrid(3.0, 4, 3)

    def test_centre_on_water_moves_to_land_of_its_own_province(self):
        n = self.grid.size
        owner = [-1] * n
        owner[self.grid.index(1, 0)] = 0
        owner[self.grid.index(2, 1)] = 1  # as near as the first, but another province
        samples = [[] for _ in range(n)]
        for c in (self.grid.index(1, 0), self.grid.index(2, 1)):
            samples[c] = [0] * 7
        x, y = self.grid.center(1, 1)  # the centre point lies on water
        by_cell, moved, lost = lenses.place_unsampled(self.grid, owner, samples, set(), {5: (x, y, 0)})
        self.assertEqual(by_cell, {self.grid.index(1, 0): [5]})
        self.assertEqual((moved, lost), ([5], []))

    def test_hit_municipalities_stay_where_they_are_and_unreachable_ones_are_lost(self):
        n = self.grid.size
        x, y = self.grid.center(1, 1)
        by_cell, moved, lost = lenses.place_unsampled(self.grid, [-1] * n, [[] for _ in range(n)], {3}, {3: (x, y, 0), 4: (x, y, 0)})
        self.assertEqual((by_cell, moved, lost), ({}, [], [4]))


# ---------------------------------------------------------------- the whole build on a tiny country


def tiny_world():
    """4 x 3 grid: land cells 0, 1, 2 (row 0); municipality GM0003 has no sample and its centre lies on water (cell 5)."""
    grid = HexGrid(3.0, 4, 3)
    cx, cy = grid.center(1, 1)
    lon, lat = 4.9, 52.37
    rx, ry = RDNew()(lon, lat)
    n = grid.size
    owner = [0, 0, 0] + [-1] * (n - 3)
    samples = [[0] * 7, [0, 0, 0, 1, 1, 1, -1], [1] * 7] + [[] for _ in range(n - 3)]
    world = {
        "grid": {"radius": 3.0, "cols": 4, "rows": 3},
        "projection": {"min_x": rx - cx, "max_y": ry + cy, "margin": 0.0},
        "owner": owner, "county": [0, 0, 1] + [-1] * (n - 3), "county_samples": samples,
        "states": ["PV01"], "counties": CODES, "water": [0] * n,
        "cover": [1, 1, 1] + [0] * (n - 3),
        "pct": {k: [10 * (i + 1) if i < 3 else 0 for i in range(n)] for k in ("forest", "crop", "pasture", "grass", "shrub", "wetland", "developed")},
    }
    bounds = {"municipalities": [
        {"geoid": "GM0001", "name": "Alpha", "state_fips": "PV01", "state_abbr": "AA", "lon": 4.0, "lat": 52.0},
        {"geoid": "GM0002", "name": "'s-Gravenhage", "state_fips": "PV01", "state_abbr": "AA", "lon": 4.1, "lat": 52.0},
        {"geoid": "GM0003", "name": "Gamma", "state_fips": "PV01", "state_abbr": "AA", "lon": lon, "lat": lat},
    ]}
    return world, bounds


def run_build():
    world, bounds = tiny_world()
    out = {}
    interims = {"_world": world, "pdok_boundaries": bounds}
    with mock.patch.object(lenses, "load_interim", side_effect=lambda n: interims[n]), \
            mock.patch.object(lenses, "load_interim_payload", side_effect=lambda n: {"vintage": "CBS StatLine (2026)", "data": regional_interim()}), \
            mock.patch.object(lenses, "write_web", side_effect=lambda name, doc: out.update({name: doc})), \
            contextlib.redirect_stdout(io.StringIO()):
        lenses.build()
    return out["lenses.json"], world


def regional_interim():
    reg = regional()
    return {"year": 2026, "pop_years": YEARS, "regio": reg.regio}


class BuildTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc, cls.world = run_build()
        cls.by = {l["id"]: l for l in cls.doc["lenses"]}

    def test_every_lens_covers_the_grid_and_is_null_off_land(self):
        n = len(self.world["owner"])
        for lid, lens in self.by.items():
            self.assertEqual(len(lens["values"]), n, lid)
            self.assertTrue(all(v is None for v in lens["values"][3:]), lid)

    def test_population_is_conserved_and_the_unsampled_municipality_is_placed(self):
        hex_area = 1.5 * math.sqrt(3) * 9.0
        dens = self.by["density"]["values"]
        people = dens[0] * hex_area + dens[1] * hex_area * 6 / 7 + dens[2] * hex_area
        self.assertAlmostEqual(people, 3500, delta=3)  # 1000 + 2000 + 500 (placed in a land hex): all counted once

    def test_a_resident_weighted_share(self):
        # cell 1 holds 300 of GM0001 (origin outside Europe 20%) and 600 of GM0002 (200 of 2000 = 10%)
        self.assertAlmostEqual(self.by["origin_out"]["values"][1], (300 * 0.2 + 600 * 0.1) / 900, places=4)
        self.assertAlmostEqual(self.by["origin_out"]["values"][0], 0.2, places=4)

    def test_growth_leaves_out_municipalities_with_a_border_change(self):
        g = self.by["growth"]["values"]
        self.assertAlmostEqual(g[0], -20.0)  # only GM0001 lives here: 1000 now, 1250 before
        # cell 1: GM0001 (300 now, -20%) and the unsampled GM0003 (500 now, +11.11%) have a figure; GM0002 (borders changed) is left out
        self.assertAlmostEqual(g[1], (800 / (300 / 0.8 + 500 / 1.1111) - 1) * 100, delta=0.01)
        self.assertIsNone(g[2])  # GM0002 alone: null, not 0

    def test_agricultural_share_is_weighted_by_area_not_people(self):
        self.assertAlmostEqual(self.by["agri"]["values"][0], 0.5)
        self.assertAlmostEqual(self.by["agri"]["values"][1], 0.5)  # GM0002 has no figure; its 3 sample points do not count
        self.assertIsNone(self.by["agri"]["values"][2])

    def test_home_value_is_whole_euros(self):
        self.assertEqual(self.by["home"]["values"][0], 439000)

    def test_land_lenses_come_from_the_world_shares(self):
        self.assertEqual(self.by["forest"]["values"][:3], [0.1, 0.2, 0.3])
        self.assertEqual(self.by["farmland"]["values"][2], 0.3)

    def test_metadata_contract(self):
        ids = [l["id"] for l in self.doc["lenses"]]
        self.assertEqual(len(ids), len(set(ids)))
        groups = {g["id"] for g in self.doc["groups"]}
        for lens in self.doc["lenses"]:
            for key in ("id", "group", "name", "icon", "emoji", "unit", "format", "scale", "domain", "ramp", "higher_is", "source", "description", "note"):
                self.assertTrue(lens.get(key) not in (None, ""), f"{lens['id']}.{key}")
            self.assertIn(lens["group"], groups)
            self.assertIn(lens["format"], {"int", "usd", "pct", "float"})
            self.assertEqual(lens["higher_is"], "neutral")
            lo, hi = lens["domain"]
            self.assertLess(lo, hi)
            self.assertGreaterEqual(len(lens["ramp"]), 2)
            nums = [v for v in lens["values"] if v is not None]
            if lens["format"] == "pct":
                self.assertTrue(all(0 <= v <= 1 for v in nums), lens["id"])
            if lens["scale"] == "log":
                self.assertGreater(lo, 0)
            if lens["source"] == "cbs_regional":
                self.assertTrue(lens["year"], lens["id"])
        self.assertEqual(self.by["growth"]["domain"][0], -self.by["growth"]["domain"][1])
        self.assertEqual(self.doc["vintage"], "CBS StatLine (2026)")

    def test_no_us_lenses_are_left_over(self):
        for lid in ("income", "bachelors", "poverty", "broadband", "faith", "amenities", "disasters", "veterans", "commute", "uninsured"):
            self.assertNotIn(lid, self.by)

    def test_the_set_matches_the_builder_check(self):
        self.assertEqual(set(self.by), set(lenses.EXPECT))


class CheckTest(unittest.TestCase):
    def run_check(self, doc=None):
        with tempfile.TemporaryDirectory() as tmp:
            if doc is not None:
                (Path(tmp) / "lenses.json").write_text(json.dumps(doc))
            return lenses.check(tmp)

    def test_missing_output_is_a_note(self):
        self.assertEqual({lv for lv, _ in self.run_check()}, {"NOTE"})

    def test_a_foreign_lenses_file_is_skipped(self):
        doc = {"vintage": "x", "groups": [], "lenses": [{"id": "density", "source": "acs_5yr", "values": [1]}]}
        self.assertEqual({lv for lv, _ in self.run_check(doc)}, {"NOTE"})

    def test_built_file_passes(self):
        doc, _ = run_build()
        lines = self.run_check(doc)
        self.assertEqual([m for lv, m in lines if lv in ("FAIL", "WARN")], [])

    def test_missing_note_year_or_a_zero_stand_in_fail(self):
        doc, _ = run_build()
        for lens in doc["lenses"]:
            if lens["id"] == "age_old":
                lens["note"] = ""
            if lens["id"] == "home":
                lens["year"] = None
                lens["values"][0] = 0
            if lens["id"] == "growth":
                lens["domain"] = [-1, 2]
            if lens["id"] == "rental":
                lens["values"][0] = 1.5
        msgs = " | ".join(m for lv, m in self.run_check(doc) if lv == "FAIL")
        for part in ("age_old: note", "home: year", "home: exactly 0", "symmetric", "rental: a pct lens"):
            self.assertIn(part, msgs)


if __name__ == "__main__":
    unittest.main()
