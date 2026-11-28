"""Small, dependency-free geometry helpers.

Everything on the map lives in "map km": an Amersfoort / RD New (EPSG:28992)
projection of the Netherlands, shifted so the top-left of the map is (0, 0)
and y points *down* (like screen coordinates). Both the hex grid and the
browser use this space.
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from dataclasses import dataclass
from typing import Iterable

R_EARTH_KM = 6371.0088

# Official Kadaster / Schreutelkamp & Strang van Hees polynomial coefficients
# converting WGS84 (ETRS89) <-> Amersfoort / RD New (EPSG:28992), ~1 mm accuracy in NL.
_RD_PHI0 = 52.15517440
_RD_LAM0 = 5.38720621
_RD_X0 = 155000.0
_RD_Y0 = 463000.0

_RP = [
    (0, 1, 190094.945),
    (1, 1, -11832.228),
    (2, 1, -114.221),
    (0, 3, -32.391),
    (1, 0, -0.705),
    (3, 1, -2.340),
    (1, 3, -0.608),
    (0, 2, -0.008),
    (2, 3, 0.148),
]
_RQ = [
    (1, 0, 309056.544),
    (0, 2, 3638.893),
    (2, 0, 73.077),
    (1, 2, -157.984),
    (3, 0, 59.788),
    (0, 1, 0.433),
    (2, 2, -6.439),
    (1, 1, -0.032),
    (0, 4, 0.092),
    (1, 4, -0.054),
]
_KP = [
    (0, 1, 3235.65389),
    (2, 0, -32.58297),
    (0, 2, -0.24750),
    (2, 1, -0.84978),
    (0, 3, -0.06550),
    (2, 2, -0.01709),
    (1, 0, -0.00738),
    (4, 0, 0.00530),
    (2, 3, -0.00039),
    (4, 1, 0.00033),
    (1, 1, -0.00012),
]
_KQ = [
    (1, 0, 5260.52916),
    (1, 1, 105.94684),
    (1, 2, 2.45656),
    (3, 0, -0.81885),
    (1, 3, 0.05594),
    (3, 1, -0.05607),
    (0, 1, 0.01199),
    (3, 2, -0.00256),
    (1, 4, 0.00128),
    (0, 2, 0.00022),
    (2, 0, -0.00022),
    (5, 0, 0.00026),
]


class RDNew:
    """Amersfoort / RD New (EPSG:28992) projection in kilometres (y pointing north)."""

    def to_rd_m(self, lon: float, lat: float) -> tuple[float, float]:
        dphi = 0.36 * (lat - _RD_PHI0)
        dlam = 0.36 * (lon - _RD_LAM0)
        x = _RD_X0 + sum(c * (dphi ** p) * (dlam ** q) for p, q, c in _RP)
        y = _RD_Y0 + sum(c * (dphi ** p) * (dlam ** q) for p, q, c in _RQ)
        return x, y

    def from_rd_m(self, x_m: float, y_m: float) -> tuple[float, float]:
        dx = (x_m - _RD_X0) * 1e-5
        dy = (y_m - _RD_Y0) * 1e-5
        lat = _RD_PHI0 + sum(c * (dx ** p) * (dy ** q) for p, q, c in _KP) / 3600.0
        lon = _RD_LAM0 + sum(c * (dx ** p) * (dy ** q) for p, q, c in _KQ) / 3600.0
        return lon, lat

    def __call__(self, lon: float, lat: float) -> tuple[float, float]:
        x_m, y_m = self.to_rd_m(lon, lat)
        return x_m / 1000.0, y_m / 1000.0

    def inverse(self, x_km: float, y_km: float) -> tuple[float, float]:
        return self.from_rd_m(x_km * 1000.0, y_km * 1000.0)


@dataclass
class MapProjection:
    """lon/lat → map km (origin top-left, y down)."""

    min_x: float
    max_y: float
    margin: float

    def __post_init__(self):
        self._rd = RDNew()

    def __call__(self, lon: float, lat: float) -> tuple[float, float]:
        x, y = self._rd(lon, lat)
        return x - self.min_x + self.margin, self.max_y - y + self.margin

    def inverse(self, x: float, y: float) -> tuple[float, float]:
        """map km → (lon, lat)."""
        return self._rd.inverse(x + self.min_x - self.margin, self.max_y + self.margin - y)

    def to_dict(self) -> dict:
        return {"min_x": self.min_x, "max_y": self.max_y, "margin": self.margin}


def ring_contains(ring: list[tuple[float, float]], x: float, y: float) -> bool:
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


class Shape:
    """A (multi)polygon as a bag of rings; even-odd rule handles holes.

    Point tests only look at the edges that cross the point's horizontal band (BAND km tall), not at every vertex:
    country-sized outlines have thousands of them and the builders ask for hundreds of thousands of points.
    """

    BAND = 2.0

    def __init__(self, rings: Iterable[list[tuple[float, float]]]):
        self.rings = [r for r in rings if len(r) >= 3]
        xs = [p[0] for r in self.rings for p in r] or [0]
        ys = [p[1] for r in self.rings for p in r] or [0]
        self.bbox = (min(xs), min(ys), max(xs), max(ys))
        self._bands: dict[int, list[tuple[float, float, float, float]]] = defaultdict(list)
        band = self.BAND
        for r in self.rings:
            j = len(r) - 1
            for i in range(len(r)):
                (xj, yj), (xi, yi) = r[j], r[i]
                j = i
                if yi == yj:
                    continue  # a horizontal edge never crosses a horizontal ray
                edge = (xj, yj, xi, yi)
                for b in range(int(min(yi, yj) // band), int(max(yi, yj) // band) + 1):
                    self._bands[b].append(edge)

    def contains(self, x: float, y: float) -> bool:
        x0, y0, x1, y1 = self.bbox
        if x < x0 or x > x1 or y < y0 or y > y1:
            return False
        inside = False
        for xj, yj, xi, yi in self._bands.get(int(y // self.BAND), ()):
            if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
                inside = not inside
        return inside


class ShapeIndex:
    """Bucket shapes by coarse grid square so point lookups only test a few shapes."""

    def __init__(self, shapes: list[Shape], cell_km: float = 20.0):
        self.shapes = shapes
        self.cell = cell_km
        self.buckets: dict[tuple[int, int], list[int]] = defaultdict(list)
        for k, s in enumerate(shapes):
            x0, y0, x1, y1 = s.bbox
            for gx in range(int(x0 // cell_km), int(x1 // cell_km) + 1):
                for gy in range(int(y0 // cell_km), int(y1 // cell_km) + 1):
                    self.buckets[(gx, gy)].append(k)

    def locate(self, x: float, y: float) -> int:
        for k in self.buckets.get((int(x // self.cell), int(y // self.cell)), ()):
            if self.shapes[k].contains(x, y):
                return k
        return -1


def geojson_rings(geom: dict) -> list[list[tuple[float, float]]]:
    t, c = geom["type"], geom["coordinates"]
    polys = [c] if t == "Polygon" else c if t == "MultiPolygon" else []
    return [[(round(x, 5), round(y, 5)) for x, y, *_ in ring] for poly in polys for ring in poly]


def geojson_lines(geom: dict) -> list[list[tuple[float, float]]]:
    t, c = geom["type"], geom["coordinates"]
    lines = [c] if t == "LineString" else c if t == "MultiLineString" else []
    return [[(round(x, 5), round(y, 5)) for x, y, *_ in line] for line in lines]


def load_geojson(path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return json.load(f)["features"]


def bbox_intersects(points: Iterable[tuple[float, float]], bbox: tuple[float, float, float, float]) -> bool:
    x0, y0, x1, y1 = bbox
    return any(x0 <= x <= x1 and y0 <= y <= y1 for x, y in points)
