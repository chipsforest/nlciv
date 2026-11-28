"""infrastructure builder: hex rasterisation of lines, TOP250NL road and rail classes, causeways, CBS site placement
and its check()."""

import json
import tempfile
import unittest
from pathlib import Path

from pipeline.build import infrastructure as infra
from pipeline.core.geo import MapProjection
from pipeline.core.hexgrid import HexGrid
from pipeline.core.paths import INTERIM

GRID = HexGrid(10.0, 12, 10)


class IdentityProj:
    """lon/lat are already map km in these tests."""

    def __call__(self, lon, lat):
        return lon, lat


def centre(cell):
    return GRID.center(*GRID.col_row(cell))


def row_y(row):
    return centre(GRID.index(0, row))[1]


def road(kind, routes, row, x0=1.0, x1=190.0):
    """A TOP250NL-shaped road section running along a hex row."""
    return {"kind": kind, "routes": routes, "lines": [[(x0, row_y(row)), (x1, row_y(row))]]}


def rail(usage, row, x0=1.0, x1=190.0, kind="trein"):
    return {"kind": kind, "usage": usage, "lines": [[(x0, row_y(row)), (x1, row_y(row))]]}


def links_in_row(links, row):
    return [l for l in links if GRID.col_row(l[0])[1] == row and GRID.col_row(l[1])[1] == row]


class HexLineTest(unittest.TestCase):
    def test_walk_steps_are_neighbours_and_ends_are_kept(self):
        for a, b in [(0, GRID.size - 1), (13, 58), (5, 5), (40, 41), (GRID.index(11, 0), GRID.index(0, 9))]:
            path = infra.hex_walk(GRID, a, b)
            self.assertEqual(path[0], a)
            self.assertEqual(path[-1], b)
            self.assertEqual(len(path), infra.hex_distance(GRID, a, b) + 1)
            for u, v in zip(path, path[1:]):
                self.assertIn(v, GRID.neighbours(u))

    def test_straighten_drops_corner_clips(self):
        # Row 2 → row 3 → row 2 along a row boundary: the row-3 cell only clips a corner.
        a, b, c = GRID.index(2, 2), GRID.index(2, 3), GRID.index(3, 2)
        self.assertIn(c, GRID.neighbours(a))
        self.assertEqual(infra.straighten(GRID, [a, b, c]), [a, c])

    def test_horizontal_line_along_row_boundary_does_not_zigzag(self):
        # y halfway between rows 2 and 3: plain sampling alternates between the two rows.
        y = (centre(GRID.index(0, 2))[1] + centre(GRID.index(0, 3))[1]) / 2
        runs = infra.sample_cells(GRID, [(1.0, y), (180.0, y)])
        links = {l for run in runs for l in infra.links_of(GRID, run)}
        cells = {c for l in links for c in l}
        rows = [GRID.col_row(c)[1] for c in cells]
        self.assertGreater(len(links), 5)
        # Each column is crossed once: no up-down sawtooth.
        self.assertLessEqual(len(links), len(cells) - 1)
        self.assertTrue(set(rows) <= {2, 3})

    def test_keep_breaks_runs(self):
        y = centre(GRID.index(0, 4))[1]
        runs = infra.sample_cells(GRID, [(1.0, y), (180.0, y)], keep=lambda x, _: not 80 < x < 110)
        self.assertEqual(len(runs), 2)

    def test_sampling_is_fine_enough_for_the_hex_size(self):
        # Hexes are 3 km in radius on the real map: sampling must not step over a whole hex (5.2 km across).
        self.assertLess(infra.SAMPLE_KM, 3.0 * 3 ** 0.5)


class RouteNameTest(unittest.TestCase):
    def test_a_road_before_n_road_before_e_road_then_lowest_number(self):
        self.assertEqual(infra._route_name(["E312", "A58"]), "A58")
        self.assertEqual(infra._route_name(["E25", "N201"]), "N201")
        self.assertEqual(infra._route_name(["A12", "A2"]), "A2")
        self.assertEqual(infra._route_name(["N9", "N201", "N35"]), "N9")
        self.assertEqual(min(["A12", "A2", "A100"], key=infra._route_key), "A2")

    def test_no_route_is_null(self):
        self.assertIsNone(infra._route_name([]))
        self.assertIsNone(infra._route_name(None))
        self.assertIsNone(infra._route_name(["", "  "]))


class RoadsTest(unittest.TestCase):
    def test_classes_names_and_land_rules(self):
        owner = [0] * GRID.size
        foreign = GRID.index(9, 5)
        owner[foreign] = -2
        top = {"roads": [
            road("autosnelweg", ["A2", "E25"], 5),
            road("hoofdweg", ["N201"], 5, x1=60.0),                  # shares row-5 links with the motorway
            road("hoofdweg", ["N35", "E30"], 7, x1=100.0),
            road("hoofdweg", [], 8, x1=60.0),                         # unnumbered main road: kept, no name
            road("regionale weg", ["N305"], 1, x1=150.0),             # regional road: left out
            road("lokale weg", [], 2, x1=150.0),
            road("veerverbinding", [], 3, x1=150.0),
            road("startbaan, landingsbaan", [], 4, x1=150.0),
        ]}
        roads = infra.build_roads(GRID, IdentityProj(), owner, top)
        pairs = [(a, b) for a, b, *_ in roads]
        self.assertEqual(len(pairs), len(set(pairs)))
        for a, b, cls, name in roads:
            self.assertLess(a, b)
            self.assertIn(b, GRID.neighbours(a))
            self.assertNotIn(foreign, (a, b), "no link ends on foreign land")
            self.assertIn(cls, (0, 1))
        row5 = links_in_row(roads, 5)
        self.assertTrue(row5 and all(r[2] == 0 and r[3] == "A2" for r in row5),
                        "the motorway wins over the N-road on shared links and is named by its A-number")
        self.assertEqual({r[3] for r in links_in_row(roads, 7)}, {"N35"})
        self.assertTrue(all(r[2] == 1 for r in links_in_row(roads, 7)))
        row8 = links_in_row(roads, 8)
        self.assertTrue(row8 and all(r[2] == 1 and r[3] is None for r in row8))
        for row in (1, 2, 3, 4):
            self.assertFalse(any(GRID.col_row(r[0])[1] == row for r in roads), f"row {row}: minor roads are left out")

    def test_links_with_no_dutch_land_end_are_dropped(self):
        owner = [-1] * GRID.size       # all sea ...
        for col in range(0, 4):
            owner[GRID.index(col, 5)] = 0  # ... except four land hexes at the start of row 5
        roads = infra.build_roads(GRID, IdentityProj(), owner, {"roads": [road("autosnelweg", ["A7"], 5)]})
        cells = {c for l in roads for c in l[:2]}
        self.assertTrue(roads)
        self.assertTrue(all(owner[a] >= 0 or owner[b] >= 0 for a, b, *_ in roads))
        self.assertFalse(any(owner[a] < 0 and owner[b] < 0 for a, b, *_ in roads))
        self.assertTrue(cells <= {GRID.index(c, 5) for c in range(0, 5)})

    def test_causeway_across_water_is_kept_when_it_reaches_land_on_both_sides(self):
        # Land at cols 0-2 and 8-11, water between (a dike). The dike is cut into two sections, like TOP250NL does.
        owner = [0] * GRID.size
        for col in range(3, 8):
            owner[GRID.index(col, 5)] = -1
        top = {"roads": [road("autosnelweg", ["A7"], 5, x1=60.0), road("autosnelweg", ["A7"], 5, x0=60.0, x1=190.0)]}
        roads = infra.build_roads(GRID, IdentityProj(), owner, top)
        wet = [r for r in roads if owner[r[0]] < 0 and owner[r[1]] < 0]
        self.assertGreaterEqual(len(wet), 3)
        crossed = {c for r in roads for c in r[:2]}
        self.assertTrue(all(GRID.index(col, 5) in crossed for col in range(1, 11)), "the road is not cut at the water")

    def test_stub_into_the_sea_is_dropped(self):
        # The road runs from land out over water and ends there: it touches land once, so it is no causeway.
        owner = [-1] * GRID.size
        for col in range(0, 3):
            owner[GRID.index(col, 5)] = 0
        roads = infra.build_roads(GRID, IdentityProj(), owner, {"roads": [road("autosnelweg", ["A9"], 5)]})
        self.assertTrue(roads)
        self.assertFalse(any(owner[a] < 0 and owner[b] < 0 for a, b, *_ in roads))

    def test_foreign_land_cuts_the_line(self):
        owner = [0] * GRID.size
        for col in range(5, 12):
            owner[GRID.index(col, 5)] = -2
        roads = infra.build_roads(GRID, IdentityProj(), owner, {"roads": [road("autosnelweg", ["A67"], 5)]})
        self.assertTrue(roads)
        self.assertFalse(any(owner[c] == -2 for r in roads for c in r[:2]))


class RailTest(unittest.TestCase):
    def test_tiers_follow_the_use_of_the_line(self):
        owner = [0] * GRID.size
        top = {"rail": [
            rail("personenvervoer", 2),
            rail("gemengd gebruik", 3),
            rail("goederenvervoer", 4),
            rail("goederenvervoer", 2, x1=60.0),    # freight line over a passenger line: passenger tier wins
            rail(None, 6),                           # unknown use: left out, not guessed
            rail("personenvervoer", 7, kind="tram"),  # not national rail
        ]}
        links = infra.build_rail(GRID, IdentityProj(), owner, top)
        pairs = [(a, b) for a, b, _ in links]
        self.assertEqual(len(pairs), len(set(pairs)))
        for a, b, tier in links:
            self.assertLess(a, b)
            self.assertIn(b, GRID.neighbours(a))
            self.assertIn(tier, (0, 1))
        self.assertTrue(links_in_row(links, 2) and all(l[2] == 0 for l in links_in_row(links, 2)))
        self.assertTrue(links_in_row(links, 3) and all(l[2] == 0 for l in links_in_row(links, 3)))
        self.assertTrue(links_in_row(links, 4) and all(l[2] == 1 for l in links_in_row(links, 4)))
        for row in (6, 7):
            self.assertFalse(any(GRID.col_row(l[0])[1] == row for l in links))

    def test_rail_into_foreign_land_is_cut(self):
        owner = [0] * GRID.size
        for col in range(6, 12):
            owner[GRID.index(col, 3)] = -2
        links = infra.build_rail(GRID, IdentityProj(), owner, {"rail": [rail("gemengd gebruik", 3)]})
        self.assertTrue(links)
        self.assertFalse(any(owner[c] == -2 for l in links for c in l[:2]))


def projection():
    """RD km (100, 500) is map (0, 0); the 12 x 10 test grid then lies inside the RD New region."""
    return MapProjection(min_x=100.0, max_y=500.0, margin=0.0)


def lonlat(cell, dx=0.0, dy=0.0):
    x, y = centre(cell)
    return projection().inverse(x + dx, y + dy)


def cbs_fixture(land_cell, sea_cell):
    lon, lat = lonlat(land_cell)
    slon, slat = lonlat(sea_cell)
    return {
        "port_year": 2024, "air_year": 2025,
        "ports": [
            {"id": "P2", "name": "Small port", "type": "coastal", "tons": 20_000_000, "imports": None, "exports": 5, "lon": slon, "lat": slat, "rank": 2},
            {"id": "P1", "name": "Big port", "type": "coastal", "tons": 400_000_000, "imports": 1, "exports": 2, "lon": lon, "lat": lat, "rank": 1},
        ],
        "airports": [
            {"id": "BBB", "name": "Small airport", "city": "Townsville", "hub": "N", "enplanements": 10.0, "enplanements_prev": None, "cargo_tonnes": None, "lon": lon, "lat": lat},
            {"id": "AAA", "name": "Big airport", "city": "Cityburg", "hub": "L", "enplanements": 1000.4, "enplanements_prev": 900, "cargo_tonnes": 77.0, "lon": lon, "lat": lat},
            {"id": "OFF", "name": "Off the map", "city": "?", "hub": "S", "enplanements": 1, "lon": 4.0, "lat": 60.0},
        ],
    }


def world_doc(owner=None):
    owner = owner if owner is not None else [0] * GRID.size
    county = [0 if o >= 0 else -1 for o in owner]
    return {"grid": GRID.to_dict(), "projection": projection().to_dict(), "owner": owner, "county": county,
            "counties": ["GM0001"], "states": ["PV01"]}


STATES = [{"fips": "PV01", "abbr": "NH", "name": "Noord-Holland"}]
CITIES = [{"id": "GM0001", "counties": ["GM0001"]}]


class BuildDocTest(unittest.TestCase):
    def setUp(self):
        self.owner = [0] * GRID.size
        self.land = GRID.index(5, 5)
        self.sea = GRID.index(6, 5)
        self.owner[self.sea] = -1
        top = {"roads": [road("autosnelweg", ["A1"], 5, x0=2.0, x1=100.0)], "rail": [rail("personenvervoer", 5, x0=2.0, x1=100.0)]}
        # The line fixtures are in map km: feed them through the real projection as lon/lat.
        proj = projection()
        for key in ("roads", "rail"):
            for f in top[key]:
                f["lines"] = [[proj.inverse(x, y) for x, y in line] for line in f["lines"]]
        self.top = top

    def doc(self, cbs):
        return infra.build_doc(world_doc(self.owner), self.top, "TOP250 test", cbs, "CBS test", STATES, CITIES)

    def test_without_cbs_ports_and_airports_are_empty_with_a_note(self):
        d = self.doc(None)
        self.assertEqual(d["version"], 1)
        self.assertEqual((d["ports"], d["airports"]), ([], []))
        self.assertEqual(d["sources"], ["pdok_top250"])
        self.assertIn("cbs_transport", d["notes"]["ports"])
        self.assertIn("not been fetched", d["notes"]["airports"])
        self.assertIsNone(d["vintage"]["ports"])
        self.assertEqual(d["vintage"]["roads"], "TOP250 test")
        self.assertTrue(d["roads"] and d["rail"])
        json.dumps(d, allow_nan=False)

    def test_with_cbs_sites_are_placed_sorted_and_linked_to_cities(self):
        d = self.doc(cbs_fixture(self.land, self.sea))
        self.assertNotIn("notes", d)
        self.assertEqual(d["sources"], ["pdok_top250", "cbs_transport"])
        self.assertEqual(d["vintage"]["ports"], "CBS test")
        self.assertEqual([p["id"] for p in d["ports"]], ["P1", "P2"], "sorted by rank")
        big, small = d["ports"]
        self.assertEqual((big["cell"], big["county"], big["cbsa"], big["state"]), (self.land, "GM0001", "GM0001", "NH"))
        self.assertGreaterEqual(self.owner[small["cell"]], 0, "a port in the water is put on the nearest land hex")
        self.assertIn(small["cell"], GRID.neighbours(self.sea))
        self.assertEqual((small["year"], small["tons"], small["imports"], small["exports"]), (2024, 20_000_000, None, 5))
        self.assertIsNone(small["domestic"])
        self.assertIsNone(big["foreign"])
        self.assertEqual([a["id"] for a in d["airports"]], ["AAA", "BBB"], "off-map airport dropped, rest by passengers")
        a = d["airports"][0]
        self.assertEqual((a["enplanements"], a["enplanements_prev"], a["cargo_tonnes"], a["year"]), (1000, 900, 77, 2025))
        self.assertIsNone(d["airports"][1]["cargo_tonnes"], "missing stays null, never 0")
        self.assertNotIn("cargo_lbs", a)
        json.dumps(d, allow_nan=False)

    def test_built_document_passes_its_own_check(self):
        for cbs in (None, cbs_fixture(self.land, self.sea)):
            with tempfile.TemporaryDirectory() as tmp:
                web = Path(tmp)
                write_world(web, self.owner)
                (web / "infrastructure.json").write_text(json.dumps(self.doc(cbs)))
                lines = infra.check(web)
                self.assertNotIn("FAIL", {lv for lv, _ in lines}, lines)


class RequiresTest(unittest.TestCase):
    def test_requires_only_names_that_exist(self):
        for name in infra.REQUIRES:
            self.assertFalse(name.startswith(("usace", "faa", "natural_earth", "census", "cbsa")), name)
        self.assertEqual("cbs_transport" in infra.REQUIRES, (INTERIM / "cbs_transport.json").exists())
        self.assertIn("pdok_top250", infra.REQUIRES)
        self.assertEqual(infra.PRODUCES, ["infrastructure.json"])


def write_world(web, owner=None):
    owner = owner if owner is not None else [0] * GRID.size
    (web / "world.json").write_text(json.dumps({
        "grid": GRID.to_dict(), "owner": owner, "counties": [{"geoid": "GM0001", "name": "A"}]}))
    (web / "cities.json").write_text(json.dumps([{"id": "GM0001"}]))


def good_doc():
    a = GRID.index(3, 3)
    b = GRID.neighbours(a)[0]
    x, y = centre(a)
    return {
        "version": 1, "vintage": {"roads": "v"}, "sources": ["pdok_top250"],
        "road_classes": infra.ROAD_CLASSES, "rail_tiers": infra.RAIL_TIERS,
        "roads": [[min(a, b), max(a, b), 0, "A1"]], "rail": [[min(a, b), max(a, b), 1]],
        "ports": [{"id": "1", "name": "P", "tons": 5, "domestic": None, "foreign": None, "imports": None, "exports": None,
                   "rank": 1, "x": x, "y": y, "cell": a, "county": "GM0001", "cbsa": "GM0001"}],
        "airports": [{"id": "AAA", "hub": "L", "enplanements": 10, "enplanements_prev": None, "cargo_tonnes": None,
                      "x": x + 3, "y": y, "cell": a, "county": None, "cbsa": None}],
    }


class CheckTest(unittest.TestCase):
    def run_check(self, doc, owner=None):
        with tempfile.TemporaryDirectory() as tmp:
            web = Path(tmp)
            write_world(web, owner)
            if doc is not None:
                (web / "infrastructure.json").write_text(json.dumps(doc))
            return infra.check(web)

    def levels(self, lines):
        return {lv for lv, _ in lines}

    def test_missing_file_is_a_note(self):
        lines = self.run_check(None)
        self.assertEqual(self.levels(lines), {"NOTE"})

    def test_good_file_passes(self):
        lines = self.run_check(good_doc())
        self.assertNotIn("FAIL", self.levels(lines), lines)
        self.assertIn("PASS", self.levels(lines))

    def test_empty_ports_and_airports_are_notes_not_failures(self):
        doc = good_doc()
        doc["ports"], doc["airports"] = [], []
        doc["notes"] = {"ports": "not fetched", "airports": "not fetched"}
        lines = self.run_check(doc)
        self.assertNotIn("FAIL", self.levels(lines), lines)
        self.assertTrue(any("ports: none (not fetched)" in m for lv, m in lines if lv == "NOTE"), lines)

    def test_violations_fail(self):
        def non_neighbour(d):
            d["roads"][0][1] = d["roads"][0][0] + 5

        def dup(d):
            d["rail"].append(list(d["rail"][0]))

        def water_site(d):
            d["ports"][0]["cell"] = 0

        def bad_city(d):
            d["airports"][0]["cbsa"] = "GM9999"

        def missing_key(d):
            del d["airports"]

        def foreign_end(d):
            d["roads"][0][:2] = [0, 1]  # cell 0 is foreign land in `owner` below

        def bad_class(d):
            d["rail"][0][2] = 2

        owner = [0] * GRID.size
        owner[0] = -2
        for change in (non_neighbour, dup, water_site, bad_city, missing_key, foreign_end, bad_class):
            doc = good_doc()
            change(doc)
            with self.subTest(change.__name__):
                self.assertIn("FAIL", self.levels(self.run_check(doc, owner)))

    def test_causeway_links_pass_but_a_water_stub_fails(self):
        owner = [0] * GRID.size
        wet = [GRID.index(c, 5) for c in (3, 4, 5)]
        for c in wet:
            owner[c] = -1
        row = [GRID.index(c, 5) for c in range(2, 7)]  # land 2, water 3-5, land 6
        links = [[min(a, b), max(a, b), 0, None] for a, b in zip(row, row[1:])]
        doc = good_doc()
        doc["roads"] = links
        self.assertNotIn("FAIL", self.levels(self.run_check(doc, owner)))
        doc["roads"] = links[:-2]  # ends in the water: land touched once only
        self.assertIn("FAIL", self.levels(self.run_check(doc, owner)))


if __name__ == "__main__":
    unittest.main()
