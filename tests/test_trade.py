"""trade builder: provincial freight zones, anchors, shortest road-graph path and check()."""

import json
import tempfile
import unittest
from pathlib import Path

from pipeline.build import trade
from pipeline.core.hexgrid import HexGrid

GRID = HexGrid(10.0, 12, 10)


def world_fixture():
    owner = [0 if col < 6 else 1 for i in range(GRID.size) for col, _ in [GRID.col_row(i)]]
    return {"grid": GRID.to_dict(), "owner": owner, "states": ["PV20", "PV29"]}


PROVS = [
    {"fips": "PV20", "abbr": "GR", "name": "Groningen"},
    {"fips": "PV29", "abbr": "ZE", "name": "Zeeland"},
]
CITIES = [{"id": "GM0014", "name": "Groningen", "state": "GR", "population": 240000, "cell": GRID.index(2, 2), "x": 1.0, "y": 2.0}]
FREIGHT = {
    "PV20": {"within_kt": 100, "outbound_kt": 50, "inbound_kt": 60, "export_kt": 200, "import_kt": 150, "loaded_kt": 350, "unloaded_kt": 310},
    "PV29": {"within_kt": 80, "outbound_kt": 40, "inbound_kt": 30, "export_kt": 120, "import_kt": 90, "loaded_kt": 240, "unloaded_kt": 200},
}


class ZonesTest(unittest.TestCase):
    def test_province_anchors_fallback_to_center_hex_when_no_city(self):
        zones = {z["id"]: z for z in trade.build_zones(world_fixture(), PROVS, CITIES, FREIGHT)}
        self.assertEqual(zones["PV20"]["anchor"]["city"], "GM0014")
        self.assertIsNone(zones["PV29"]["anchor"]["city"])
        self.assertEqual(world_fixture()["owner"][zones["PV29"]["anchor"]["cell"]], 1)
        self.assertEqual(zones["PV20"]["freight"]["export_kt"], 200)


class PathTest(unittest.TestCase):
    def test_path_prefers_roads_and_joins_ends(self):
        owner = [0] * GRID.size
        a, b = GRID.index(1, 1), GRID.index(8, 1)
        road = trade.road_graph({"road_classes": [{"id": "interstate"}, {"id": "major"}], "rail": [],
                                 "roads": [[min(u, v), max(u, v), 0, None]
                                           for u, v in zip(range(a, b), range(a + 1, b + 1))]})
        path = trade.shortest_path(GRID, owner, road, a, b)
        self.assertEqual(path, list(range(a, b + 1)))
        far = trade.shortest_path(GRID, owner, {}, GRID.index(0, 0), GRID.index(11, 9))
        self.assertEqual((far[0], far[-1]), (GRID.index(0, 0), GRID.index(11, 9)))


class CheckTest(unittest.TestCase):
    def run_check(self, doc, world=None, cities=None):
        with tempfile.TemporaryDirectory() as tmp:
            if doc is not None:
                (Path(tmp) / "trade.json").write_text(json.dumps(doc))
            if world is not None:
                (Path(tmp) / "world.json").write_text(json.dumps(world))
            if cities is not None:
                (Path(tmp) / "cities.json").write_text(json.dumps(cities))
            return trade.check(Path(tmp))

    def test_missing_file_is_a_note(self):
        self.assertEqual([lv for lv, _ in self.run_check(None)], ["NOTE"])

    def test_valid(self):
        zones = trade.build_zones(world_fixture(), PROVS, CITIES, FREIGHT)
        doc = {
            "version": 1, "vintage": "CBS 83082NED road freight (2025)", "year": 2025,
            "sources": ["cbs_transport"], "rule": trade.RULE, "modes": trade.MODES,
            "national_kt": {"within_kt": 180, "interprovincial_kt": 90, "domestic_kt": 270, "export_kt": 320, "import_kt": 240},
            "zones": zones, "provincial": [], "routes": [],
        }
        lines = self.run_check(doc, world_fixture(), CITIES)
        self.assertFalse([m for lv, m in lines if lv == "FAIL"], lines)


if __name__ == "__main__":
    unittest.main()
