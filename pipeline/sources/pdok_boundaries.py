"""Official Dutch administrative boundaries from CBS / PDOK Gebiedsindelingen (OGC API Features)."""

from __future__ import annotations

import json

from ..core.geo import Shape, ShapeIndex, geojson_rings
from ..core.source import Source, SourceInfo

BASE = "https://api.pdok.nl/cbs/gebiedsindelingen/ogc/v1/collections"
BAG_WPL_URL = "https://api.pdok.nl/kadaster/bag/ogc/v2/collections/woonplaats/items?f=json&limit=1000"
YEAR = 2025  # latest full-year CBS delineation matching StatLine tables

PROVINCE_META = {
    "PV20": ("GR", "Groningen"),
    "PV21": ("FR", "Friesland"),
    "PV22": ("DR", "Drenthe"),
    "PV23": ("OV", "Overijssel"),
    "PV24": ("FL", "Flevoland"),
    "PV25": ("GE", "Gelderland"),
    "PV26": ("UT", "Utrecht"),
    "PV27": ("NH", "North Holland"),
    "PV28": ("ZH", "South Holland"),
    "PV29": ("ZE", "Zeeland"),
    "PV30": ("NB", "North Brabant"),
    "PV31": ("LI", "Limburg"),
}


def _centroid(rings: list[list[tuple[float, float]]]) -> tuple[float, float]:
    pts = [p for r in rings for p in r]
    if not pts:
        return 0.0, 0.0
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return round((min(xs) + max(xs)) / 2, 5), round((min(ys) + max(ys)) / 2, 5)


def _ring_area_km2(rings: list[list[tuple[float, float]]]) -> float:
    """Rough geodesic area in km² from lon/lat polygon rings (used only for tie-breaking)."""
    import math
    cos_lat = math.cos(math.radians(52.15))
    area = 0.0
    for r in rings:
        if len(r) < 3:
            continue
        s = 0.0
        for (x0, y0), (x1, y1) in zip(r, r[1:] + [r[0]]):
            s += (x0 * 111.32 * cos_lat) * (y1 * 111.13) - (x1 * 111.32 * cos_lat) * (y0 * 111.13)
        area += abs(s) / 2.0
    return area


class PdokBoundaries(Source):
    info = SourceInfo(
        id="pdok_boundaries",
        title=f"CBS / PDOK Gebiedsindelingen ({YEAR})",
        publisher="Statistics Netherlands (CBS) & PDOK",
        homepage="https://www.pdok.nl/introductie/-/article/cbs-gebiedsindelingen",
        license="CC BY 4.0",
        description="Official boundaries of the 12 Dutch provinces, 40 COROP regions, and municipalities (gemeenten).",
        used_for=["Land vs. water and province borders", "COROP region lookup", "Municipality lookup"],
    )

    COLLECTIONS = [
        ("provincie_gegeneraliseerd", "provinces"),
        ("coropgebied_gegeneraliseerd", "corop"),
        ("gemeente_gegeneraliseerd", "municipalities"),
        ("gemeente_labelpoint", "municipality_pts"),
        ("wijk_labelpoint", "wijk_pts"),
    ]

    def fetch(self, force=False):
        for col, prefix in self.COLLECTIONS:
            url = f"{BASE}/{col}/items?f=json&jaarcode={YEAR}&limit=1000"
            self.download_ogc_pages(url, prefix, force=force)
        self.download_ogc_pages(BAG_WPL_URL, "bag_woonplaatsen", force=force)

    def _load_pages(self, prefix: str) -> tuple[list[dict], list[str]]:
        files = sorted(self.raw_dir.glob(f"{prefix}_*.json"))
        feats = []
        for p in files:
            feats.extend(json.loads(p.read_text(encoding="utf-8")).get("features", []))
        return feats, [p.name for p in files]

    def process(self):
        used: list[str] = []
        prov_feats, fs = self._load_pages("provinces")
        used += fs
        corop_feats, fs = self._load_pages("corop")
        used += fs
        gem_feats, fs = self._load_pages("municipalities")
        used += fs
        pt_feats, fs = self._load_pages("municipality_pts")
        used += fs
        wijk_feats, fs = self._load_pages("wijk_pts")
        used += fs
        wpl_feats, fs = self._load_pages("bag_woonplaatsen")
        used += fs

        pt_by_code: dict[str, tuple[float, float]] = {}
        for f in pt_feats:
            code = f["properties"].get("statcode")
            coords = (f.get("geometry") or {}).get("coordinates")
            if code and isinstance(coords, list) and len(coords) >= 2:
                pt_by_code[code] = (round(float(coords[0]), 5), round(float(coords[1]), 5))

        provinces = []
        for f in prov_feats:
            p = f["properties"]
            code = p["statcode"]
            abbr, en_name = PROVINCE_META.get(code, (code, p["statnaam"]))
            rings = geojson_rings(f["geometry"])
            provinces.append({
                "fips": code,
                "abbr": abbr,
                "name": en_name,
                "name_nl": p["statnaam"],
                "rings": rings,
            })
        provinces.sort(key=lambda s: s["name"])

        corops = []
        for f in corop_feats:
            p = f["properties"]
            rings = geojson_rings(f["geometry"])
            lon, lat = _centroid(rings)
            corops.append({
                "code": p["statcode"],
                "name": p["statnaam"],
                "lon": lon,
                "lat": lat,
                "rings": rings,
            })
        corops.sort(key=lambda c: c["code"])

        prov_shapes = ShapeIndex([Shape(s["rings"]) for s in provinces], cell_km=0.5)
        corop_shapes = ShapeIndex([Shape(c["rings"]) for c in corops], cell_km=0.5)

        municipalities = []
        for f in gem_feats:
            p = f["properties"]
            code = p["statcode"]
            rings = geojson_rings(f["geometry"])
            lon, lat = pt_by_code.get(code) or _centroid(rings)
            pi = prov_shapes.locate(lon, lat)
            if pi < 0:
                # Fallback to ring centroid if label point fell outside generalized border
                cx, cy = _centroid(rings)
                pi = prov_shapes.locate(cx, cy)
            ci = corop_shapes.locate(lon, lat)
            if ci < 0:
                cx, cy = _centroid(rings)
                ci = corop_shapes.locate(cx, cy)
            prov = provinces[pi] if pi >= 0 else None
            corop = corops[ci] if ci >= 0 else None
            municipalities.append({
                "geoid": code,
                "name": p["statnaam"],
                "state_fips": prov["fips"] if prov else None,
                "state_abbr": prov["abbr"] if prov else None,
                "corop": corop["code"] if corop else None,
                "lon": lon,
                "lat": lat,
                "area_km2": round(_ring_area_km2(rings), 2),
                "rings": rings,
            })
        municipalities.sort(key=lambda m: m["geoid"])

        wijken: dict[str, list[dict]] = {}
        for f in wijk_feats:
            p = f.get("properties") or {}
            coords = (f.get("geometry") or {}).get("coordinates")
            gm = p.get("gm_code")
            if gm and p.get("statcode") and isinstance(coords, list) and len(coords) >= 2:
                wijken.setdefault(gm, []).append({
                    "code": p["statcode"],
                    "name": p.get("statnaam") or p["statcode"],
                    "lon": round(float(coords[0]), 5),
                    "lat": round(float(coords[1]), 5),
                })

        woonplaatsen: dict[str, list[dict]] = {}
        for f in wpl_feats:
            p = f.get("properties") or {}
            if p.get("status") == "Woonplaats ingetrokken":
                continue
            bh = str(p.get("bronhouder_identificatie") or "").strip()
            name = (p.get("woonplaats") or "").strip()
            geom = f.get("geometry")
            if not (bh.isdigit() and name and geom):
                continue
            lo, la = _centroid(geojson_rings(geom))
            woonplaatsen.setdefault(f"GM{bh.zfill(4)}", []).append({
                "name": name,
                "lon": lo,
                "lat": la,
            })

        return {
            "vintage": f"CBS / PDOK Gebiedsindelingen {YEAR}",
            "_files": used,
            "year": YEAR,
            "provinces": provinces,
            "corops": corops,
            "municipalities": municipalities,
            "wijken": wijken,
            "woonplaatsen": woonplaatsen,
        }
