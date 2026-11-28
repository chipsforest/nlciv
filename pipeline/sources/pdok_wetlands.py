"""Official Dutch Ramsar / RVO Wetlands from PDOK OGC API Features."""

from __future__ import annotations

import json

from ..core.geo import geojson_rings
from ..core.source import Source, SourceInfo

URL = "https://api.pdok.nl/rvo/wetlands/ogc/v1/collections/wetlands/items?f=json&limit=1000"


class PdokWetlands(Source):
    info = SourceInfo(
        id="pdok_wetlands",
        title="RVO / PDOK Wetlands (Ramsar sites)",
        publisher="Netherlands Enterprise Agency (RVO) & PDOK",
        homepage="https://www.pdok.nl/",
        license="CC0 1.0",
        description="Official boundaries of designated wetlands in the Netherlands (including the Wadden Sea, IJsselmeer, "
        "Biesbosch, Oosterschelde, and peat marshes), one polygon per part.",
        used_for=["Wetland land cover"],
    )

    def fetch(self, force=False):
        self.download_ogc_pages(URL, "wetlands", force=force)

    def process(self):
        files = sorted(self.raw_dir.glob("wetlands_*.json"))
        sites = []
        for p in files:
            for f in json.loads(p.read_text(encoding="utf-8")).get("features", []):
                rings = geojson_rings(f["geometry"])
                if rings:
                    sites.append({
                        "name": f["properties"].get("naam"),
                        "sitecode": f["properties"].get("sitecode"),  # Ramsar site number (several parts share one)
                        "designated": f["properties"].get("besluitdat"),
                        "area_km2": round((f["properties"].get("shape_area") or 0) / 1e6, 2),  # shape_area is m2
                        "rings": rings,  # lon/lat (OGC API default CRS84)
                    })
        by_name: dict[str, float] = {}
        for st in sites:
            by_name[st["name"]] = round(by_name.get(st["name"], 0) + st["area_km2"], 2)
        return {
            "vintage": "RVO / PDOK Wetlands",
            "_files": [p.name for p in files],
            "sites": sites,  # one entry per polygon part: a named wetland is usually split over several parts
            "area_km2_by_name": by_name,
        }
