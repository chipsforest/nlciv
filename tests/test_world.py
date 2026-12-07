"""pipeline/build/world.py: the pure helpers and a small synthetic end-to-end build."""

import math
import random
import unittest
from collections import Counter
from unittest import mock

from pipeline.build import world as W
from pipeline.core.geo import MapProjection, RDNew, Shape, ring_contains
from pipeline.core.hexgrid import HexGrid


class ReliefTest(unittest.TestCase):
    def test_thresholds(self):
        self.assertEqual(W.classify_relief(0.0, 0.0), W.FLAT)
        self.assertEqual(W.classify_relief(-4.0, W.HILLS_STD_M - 0.01), W.FLAT)  # a polder is flat
        self.assertEqual(W.classify_relief(-4.0, W.HILLS_STD_M), W.HILLS)
        self.assertEqual(W.classify_relief(60.0, W.HIGH_HILLS_STD_M - 0.01), W.HILLS)
        self.assertEqual(W.classify_relief(150.0, W.HIGH_HILLS_STD_M), W.MOUNTAINS)

    def test_mean_height_alone_never_makes_hills(self):
        self.assertEqual(W.classify_relief(300.0, 1.0), W.FLAT)

    def test_table_ids_and_rules(self):
        self.assertEqual([t["id"] for t in W.RELIEF_TABLE], [0, 1, 2, 3])
        self.assertIn(f"{W.HILLS_STD_M:g} m", W.RELIEF_TABLE[W.HILLS]["rule"])
        self.assertIn(f"{W.HIGH_HILLS_STD_M:g} m", W.RELIEF_TABLE[W.MOUNTAINS]["rule"])

    def test_ahn_usable(self):
        self.assertFalse(W.ahn_usable({"alt": [0.0] * 2000}))  # the undecoded predictor: all zeros
        self.assertFalse(W.ahn_usable({"alt": [1.0] * 10}))  # too few samples
        self.assertTrue(W.ahn_usable({"alt": [0.0] * 400 + [1.5 + k for k in range(1000)]}))


class CoverTest(unittest.TestCase):
    def test_table_matches_fixed_ids_and_keys(self):
        keys = ["none", "forest_deciduous", "forest_evergreen", "forest_mixed", "scrub", "grassland",
                "pasture", "cropland", "wetland", "urban", "barren", "ice"]
        for cid, key, name, color, rule in W.COVER:
            self.assertEqual(keys[cid], key)
            self.assertRegex(color, r"^#[0-9a-f]{6}$")
            self.assertTrue(name and rule)
        self.assertEqual(set(W.PCT_OF.values()) | {"pasture", "grass"}, set(W.PCT_KEYS))

    def test_empty_hex_has_no_cover(self):
        self.assertEqual(W.dominant_cover(Counter(), 0), 0)
        self.assertEqual(W.cover_shares(Counter(), 0), {k: 0 for k in W.PCT_KEYS})

    def test_dominant_group(self):
        self.assertEqual(W.dominant_cover(Counter(forest=20, open=15, sand=5), 40), 3)
        self.assertEqual(W.dominant_cover(Counter(forest=5, open=30, sand=5), 40), 7)
        self.assertEqual(W.dominant_cover(Counter(sand=30, open=10), 40), 4)
        self.assertEqual(W.dominant_cover(Counter(other=30, open=10), 40), 8)

    def test_tie_goes_to_first_group(self):
        self.assertEqual(W.dominant_cover(Counter(forest=10, open=10), 20), W.GROUP_ID["forest"])

    def test_urban_threshold_uses_rounded_share(self):
        n = 40
        built = math.ceil(n * W.URBAN_MIN_PCT / 100) - 1  # one point short of the threshold
        self.assertNotEqual(W.dominant_cover(Counter(built=built, open=n - built), n), W.URBAN_ID)
        self.assertEqual(W.dominant_cover(Counter(built=built + 1, open=n - built - 1), n), W.URBAN_ID)
        # urban wins whatever else is there
        self.assertEqual(W.dominant_cover(Counter(built=12, forest=28), 40), W.URBAN_ID)

    def test_shares_sum_to_about_100(self):
        c = Counter(forest=13, open=20, sand=4, built=3)
        s = W.cover_shares(c, 40)
        self.assertEqual((s["forest"], s["crop"], s["shrub"], s["developed"]), (32, 50, 10, 8))
        self.assertEqual((s["pasture"], s["grass"], s["wetland"]), (0, 0, 0))


class GeometryTest(unittest.TestCase):
    def test_simplify_keeps_ends(self):
        pts = [(0.0, 0.0), (0.1, 0.0), (0.2, 0.0), (1.5, 0.0), (1.6, 0.0)]
        self.assertEqual(W.simplify(pts, 1.0), [(0.0, 0.0), (1.5, 0.0), (1.6, 0.0)])

    def test_clip_segment(self):
        self.assertIsNone(W.clip_segment((-5, -5), (-1, -1), 10, 10))
        self.assertEqual(W.clip_segment((-5, 5), (15, 5), 10, 10), ((0.0, 5.0), (10.0, 5.0)))
        self.assertEqual(W.clip_segment((1, 1), (2, 2), 10, 10), ((1.0, 1.0), (2.0, 2.0)))

    def test_clip_polyline_splits_where_it_leaves_the_map(self):
        pieces = W.clip_polyline([(1, 1), (5, 1), (5, 20), (8, 20), (8, 2)], 10, 10)
        self.assertEqual(len(pieces), 2)
        self.assertEqual(pieces[0][-1], (5.0, 10.0))
        self.assertEqual(pieces[1][0], (8.0, 10.0))

    def test_land_runs(self):
        runs = W.land_runs([(0, 0), (10, 0)], lambda p: not 4 <= p[0] <= 6, step=1.0)
        self.assertEqual(len(runs), 2)
        self.assertLess(runs[0][-1][0], 4)
        self.assertGreater(runs[1][0][0], 6)

    def test_join_lines_reverses_pieces(self):
        joined = W.join_lines([[(0, 0), (1, 0)], [(2, 0), (1, 0.1)], [(5, 5), (6, 6)]], tol=0.5)
        self.assertEqual(len(joined), 2)
        long = max(joined, key=len)
        self.assertEqual(len(long), 3)
        self.assertEqual({long[0], long[-1]}, {(0, 0), (2, 0)})

    def test_hex_lattice_stays_inside_the_hex(self):
        r, step = 3.0, 0.75
        pts = W.hex_lattice(r, step)
        area = 3 * math.sqrt(3) / 2 * r * r
        self.assertAlmostEqual(len(pts) * step * step, area, delta=area * 0.12)
        g = HexGrid(r, 5, 5)
        cx, cy = g.center(2, 2)
        i = g.index(2, 2)
        self.assertTrue(all(g.cell_at(cx + x, cy + y) == i for x, y in pts))

    def test_majority(self):
        self.assertEqual(W.majority([1, 2, 2, 3], 1), 2)
        self.assertEqual(W.majority([1, 2], 2), 2)  # a tie goes to the centre
        self.assertEqual(W.majority([4, 5], 9), 4)  # ... else the first seen

    def test_road_length_cells(self):
        out = W.road_length_cells([[(0.0, 0.5), (3.0, 0.5)]], 1.0)
        self.assertEqual(sorted(out), [(0, 0), (1, 0), (2, 0)])
        self.assertAlmostEqual(sum(out.values()), 3.0)

    def test_shape_band_index_matches_even_odd_rule(self):
        rnd = random.Random(7)
        outer = [(rnd.uniform(0, 100), rnd.uniform(0, 100)) for _ in range(30)]
        # a star-ish polygon from sorted angles, plus a hole
        c = (50, 50)
        outer = sorted(outer, key=lambda p: math.atan2(p[1] - c[1], p[0] - c[0]))
        hole = [(45, 45), (55, 45), (55, 55), (45, 55)]
        shape = Shape([outer, hole])
        for _ in range(3000):
            x, y = rnd.uniform(-5, 105), rnd.uniform(-5, 105)
            expect = ring_contains(outer, x, y) != ring_contains(hole, x, y)
            self.assertEqual(shape.contains(x, y), expect, (x, y))

    def test_rd_new_known_points(self):
        rd = RDNew()
        x, y = rd(5.38720621, 52.15517440)  # the Amersfoort origin of the projection
        self.assertAlmostEqual(x, 155.0, places=2)
        self.assertAlmostEqual(y, 463.0, places=2)
        lon, lat = rd.inverse(*rd(4.9, 52.37))
        self.assertAlmostEqual(lon, 4.9, places=5)
        self.assertAlmostEqual(lat, 52.37, places=5)

    def test_map_projection_roundtrip(self):
        p = MapProjection(13.0, 620.0, 25.0)
        x, y = p(6.0, 52.0)
        lon, lat = p.inverse(x, y)
        self.assertAlmostEqual(lon, 6.0, places=5)
        self.assertAlmostEqual(lat, 52.0, places=5)
        self.assertEqual(p.to_dict(), {"min_x": 13.0, "max_y": 620.0, "margin": 25.0})


class RiverTest(unittest.TestCase):
    def test_rank_by_length(self):
        self.assertEqual(W.river_rank(474), 2)
        self.assertEqual(W.river_rank(130), 3)
        self.assertEqual(W.river_rank(90), 4)
        self.assertEqual(W.river_rank(60), 5)

    def test_canals_are_recognised_by_name(self):
        for name in ("Amsterdam-Rijnkanaal", "Hoge Vaart", "Overijsselsch Kanaal", "Linge Wetering"):
            self.assertTrue(W.is_canal(name), name)
        for name in ("Maas", "Waal", "IJssel", "Dommel", "Hollandsch Diep"):
            self.assertFalse(W.is_canal(name), name)

    def test_trunk_waterways_combine_and_bypass_canal_filter(self):
        self.assertEqual(W.waterway_name("Het IJ"), "Het IJ / Noordzeekanaal")
        self.assertEqual(W.waterway_name("Noordzeekanaal"), "Het IJ / Noordzeekanaal")
        self.assertEqual(W.waterway_name("Nieuwe Maas"), "Nieuwe Maas / Nieuwe Waterweg")
        self.assertEqual(W.waterway_name("Nieuwe Waterweg"), "Nieuwe Maas / Nieuwe Waterweg")
        self.assertEqual(W.waterway_name("Amsterdam-Rijnkanaal"), "Amsterdam-Rijnkanaal")
        self.assertIsNone(W.waterway_name("Overijsselsch Kanaal"))

    def test_orientation_follows_height_then_sea(self):
        piece = [(0.0, 0.0), (10.0, 0.0)]
        self.assertEqual(W.orient_downstream(piece, lambda p: 50 - p[0] * 4, lambda p: 0), piece)  # already downhill
        self.assertEqual(W.orient_downstream(piece, lambda p: p[0] * 4, lambda p: 0), piece[::-1])
        flat = lambda p: 0.2  # polders: within a metre, so the sea decides
        self.assertEqual(W.orient_downstream(piece, flat, lambda p: 10 - p[0]), piece)
        self.assertEqual(W.orient_downstream(piece, flat, lambda p: p[0]), piece[::-1])


def _lonlat_ring(rd, xs_ys):
    """RD New km corners → lon/lat ring, as the interim files store them."""
    return [rd.from_rd_m(x * 1000, y * 1000) for x, y in xs_ys]


def _box(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]


class SyntheticBuildTest(unittest.TestCase):
    """A 40 × 40 km 'country' with one province, two municipalities, a forest, a ridge and a river."""

    @classmethod
    def setUpClass(cls):
        rd = RDNew()
        ring = lambda *b: [_lonlat_ring(rd, _box(*b))]
        province = {"fips": "PV99", "abbr": "TS", "name": "Testland", "name_nl": "Testland", "rings": ring(140, 450, 180, 490)}
        munis = [
            {"geoid": "GM0002", "name": "East", "state_fips": "PV99", "rings": ring(160, 450, 180, 490)},
            {"geoid": "GM0001", "name": "West", "state_fips": "PV99", "rings": ring(140, 450, 160, 490)},
        ]
        # AHN on a 0.5 km lattice: a flat polder at -1 m, with a ridge strip along the west edge up to 60 m.
        ahn = {"lat": [], "lon": [], "alt": []}
        for ix in range(80):
            for iy in range(80):
                x, y = 140 + (ix + 0.5) * 0.5, 450 + (iy + 0.5) * 0.5
                lon, lat = rd.from_rd_m(x * 1000, y * 1000)
                ahn["lat"].append(round(lat, 4))
                ahn["lon"].append(round(lon, 4))
                ahn["alt"].append(round(-1.0 + (61.0 * (150 - x) / 10 if x < 150 else 0.0) + (iy % 3) * 0.1, 1))
        etopo = {"lat": [], "lon": [], "alt": []}
        for ix in range(-10, 70):
            for iy in range(-10, 70):
                x, y = 130 + ix * 1.0, 440 + iy * 1.0
                lon, lat = rd.from_rd_m(x * 1000, y * 1000)
                inside = 140 <= x <= 180 and 450 <= y <= 490
                etopo["lat"].append(round(lat, 4))
                etopo["lon"].append(round(lon, 4))
                etopo["alt"].append(2.0 if inside else -15.0)
        cls.interims = {
            "pdok_boundaries": {"provinces": [province], "corops": [], "municipalities": munis},
            "natural_earth": {"countries": [], "lakes": [], "rivers": []},
            "pdok_ahn": {"ahn": ahn, "etopo": etopo},
            "pdok_top250": {
                "terrein": [{"type": "bos", "rings": ring(160, 470, 175, 485)}, {"type": "zand", "rings": ring(141, 451, 146, 456)}],
                "roads": [{"kind": "lokale weg", "routes": [], "lines": [[rd.from_rd_m(x * 1000, 470 * 1000) for x in range(141, 150)]]}],
                "rail": [],
                "rivers": [{"name": "Testrivier", "kind": "waterloop",
                            "lines": [[rd.from_rd_m(160 * 1000, y * 1000) for y in range(450, 491, 2)]]}],
            },
        }
        cls.web, cls.saved = {}, {}
        with mock.patch.object(W, "load_interim", lambda name: cls.interims[name]), \
                mock.patch.object(W, "write_web", lambda name, data: cls.web.__setitem__(name, data)), \
                mock.patch.object(W, "RIVER_MIN_KM", 10.0),                 mock.patch.object(W, "save_interim", lambda name, data, **kw: cls.saved.__setitem__(name, data)), \
                mock.patch("builtins.print"):
            W.build()
        cls.w = cls.web["world.json"]

    def cells(self, pred):
        w = self.w
        return [i for i in range(len(w["owner"])) if pred(i)]

    def test_schema_keys_and_lengths(self):
        w = self.w
        n = w["grid"]["cols"] * w["grid"]["rows"]
        for key in ("owner", "county", "elev", "elev_max", "water", "relief", "cover"):
            self.assertEqual(len(w[key]), n, key)
        for key in W.PCT_KEYS:
            self.assertEqual(len(w["pct"][key]), n, key)
        for key in ("version", "grid", "width", "height", "margin", "projection", "tables", "states", "counties", "rivers"):
            self.assertIn(key, w)
        self.assertEqual(w["grid"]["radius"], W.HEX_RADIUS_KM)
        self.assertEqual(set(w["projection"]), {"min_x", "max_y", "margin"})
        self.assertEqual([c["geoid"] for c in w["counties"]], ["GM0001", "GM0002"])  # sorted by geoid
        self.assertEqual(w["states"][0]["fips"], "PV99")

    def test_interim_matches_web(self):
        s = self.saved["_world"]
        self.assertEqual(s["owner"], self.w["owner"])
        self.assertEqual(s["states"], ["PV99"])
        self.assertEqual(s["counties"], ["GM0001", "GM0002"])
        self.assertEqual(s["projection"], self.w["projection"])
        self.assertTrue(all(len(c) in (0, 7) for c in s["county_samples"]))

    def test_land_water_and_owner_agree(self):
        w = self.w
        for i, (o, wt) in enumerate(zip(w["owner"], w["water"])):
            self.assertEqual(o >= 0, wt == W.LAND, i)  # no foreign land in this world
            if wt != W.LAND:
                self.assertEqual(o, W.WATER)
        land = self.cells(lambda i: w["water"][i] == W.LAND)
        # 1600 km² of province / ~23.4 km² per hex ≈ 68 hexes
        self.assertTrue(55 <= len(land) <= 90, len(land))
        classes = set(w["water"])
        self.assertTrue({W.LAND, W.COAST} <= classes)

    def test_municipalities_are_assigned(self):
        w = self.w
        land = self.cells(lambda i: w["owner"][i] == 0)
        self.assertTrue(all(w["county"][i] in (0, 1) for i in land))
        self.assertEqual({w["county"][i] for i in land}, {0, 1})
        self.assertTrue(all(w["county"][i] == -1 for i in self.cells(lambda i: w["owner"][i] < 0)))

    def test_elevation_and_relief(self):
        w = self.w
        proj = MapProjection(**w["projection"])
        grid = HexGrid(**w["grid"])
        rd = RDNew()

        def cell_of(x_rd, y_rd):
            lon, lat = rd.from_rd_m(x_rd * 1000, y_rd * 1000)
            return grid.cell_at(*proj(lon, lat))

        polder, ridge = cell_of(170, 470), cell_of(143, 470)
        self.assertEqual(w["relief"][polder], W.FLAT)
        self.assertLess(w["elev"][polder], 1)  # about -1 m: below sea level stays negative
        self.assertGreater(w["elev"][ridge], 15)
        self.assertIn(w["relief"][ridge], (W.HILLS, W.MOUNTAINS))
        self.assertGreater(w["elev_max"][ridge], 30)
        for i in self.cells(lambda i: w["water"][i] != W.LAND):
            self.assertEqual(w["relief"][i], W.FLAT)
            self.assertLessEqual(w["elev"][i], 0)

    def test_cover_and_pct(self):
        w = self.w
        proj = MapProjection(**w["projection"])
        grid = HexGrid(**w["grid"])
        rd = RDNew()
        lon, lat = rd.from_rd_m(167500, 477500)  # the middle of the forest
        forest = grid.cell_at(*proj(lon, lat))
        self.assertEqual(w["cover"][forest], W.GROUP_ID["forest"])
        self.assertGreaterEqual(w["pct"]["forest"][forest], 60)
        lon, lat = rd.from_rd_m(168000, 458000)
        self.assertEqual(w["cover"][grid.cell_at(*proj(lon, lat))], W.GROUP_ID["open"])
        for i in range(grid.size):
            if w["owner"][i] < 0:
                self.assertEqual(w["cover"][i], 0)
                self.assertTrue(all(w["pct"][k][i] == 0 for k in W.PCT_KEYS))
            else:
                self.assertLessEqual(sum(w["pct"][k][i] for k in W.PCT_KEYS), 100 + len(W.PCT_KEYS))
        ids = {t["id"] for t in w["tables"]["cover"]}
        self.assertTrue(set(w["cover"]) <= ids)

    def test_tables(self):
        t = self.w["tables"]
        self.assertEqual([x["id"] for x in t["water"]], [0, 1, 2, 3])
        self.assertEqual([x["id"] for x in t["relief"]], [0, 1, 2, 3])
        self.assertEqual(t["cover"][0]["key"], "none")
        self.assertTrue(all("rule" in x for x in t["cover"]))
        self.assertEqual(set(t["notes"]), {"water", "relief", "cover"})

    def test_river_is_kept_with_a_rank(self):
        rivers = self.w["rivers"]
        self.assertEqual([r["name"] for r in rivers], ["Testrivier"])
        r = rivers[0]
        self.assertEqual(r["rank"], W.river_rank(40))
        self.assertGreaterEqual(len(r["pts"]), 4)
        self.assertEqual(len(r["pts"]) % 2, 0)
        xs = r["pts"][0::2]
        self.assertTrue(all(0 <= x <= self.w["width"] for x in xs))


if __name__ == "__main__":
    unittest.main()
