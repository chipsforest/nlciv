"""Dutch oil, gas, and geothermal fields from NLOG (TNO Geological Survey of the Netherlands)."""

from __future__ import annotations

import json

from ..core.geo import geojson_rings
from ..core.source import Source, SourceInfo

URL = (
    "https://www.gdngeoservices.nl/geoserver/nlog/ows"
    "?service=WFS&version=2.0.0&request=GetFeature"
    "&typeNames=nlog:gdw_ng_field_utm&outputFormat=application/json&srsName=EPSG:4326"
)
FILE = "nlog_fields.geojson"


MINERAL_KIND = {"gas": "gas", "olie": "oil", "olie en gas": "oil_gas"}


def to_year(v) -> int | None:
    """NLOG gives the discovery year as text ("1976"); None when it is missing or not a year."""
    s = str(v or "").strip()
    return int(s) if s.isdigit() and len(s) == 4 else None


class NlogSubsurface(Source):
    info = SourceInfo(
        id="nlog_subsurface",
        title="NLOG Oil & Gas Fields (TNO Geological Survey of the Netherlands)",
        publisher="TNO – Geological Survey of the Netherlands (NLOG)",
        homepage="https://www.nlog.nl/",
        license="Public open data (NLOG)",
        description="Official outlines (lon/lat polygons) and production status of Dutch onshore and offshore natural gas and "
        "oil fields (including the Groningen gas field and Schoonebeek oil field). No production volumes.",
        used_for=["Natural gas & oil field resources on the map"],
    )

    def fetch(self, force=False):
        self.download(URL, FILE, force=force)

    def process(self):
        feats = json.loads((self.raw_dir / FILE).read_text(encoding="utf-8")).get("features", [])
        fields = []
        for f in feats:
            p = f.get("properties") or {}
            geom = f.get("geometry")
            if not geom:
                continue
            rings = geojson_rings(geom)
            if not rings:
                continue
            mineral = (p.get("HYDROCARBON_MINERAL") or "").strip()
            status = (p.get("STATUS_DESCRIPTION") or "").strip()
            lons = [x for r in rings for x, _ in r]
            lats = [y for r in rings for _, y in r]
            fields.append({
                "code": p.get("FIELD_CODE"),
                "name": p.get("FIELD_NAME"),
                "mineral": mineral,  # NLOG's Dutch label: Gas / Olie / Olie en Gas
                "kind": MINERAL_KIND.get(mineral.lower()),  # "gas" / "oil" / "oil_gas"
                "status": status,  # NLOG English status text, e.g. Producing, Production ceased, Abandoned
                "status_code": p.get("STATUS"),
                "producing": status.lower() == "producing",
                "operator": p.get("OPERATOR"),
                "landsea": p.get("LANDSEA"),  # "Land" or "Sea"
                "discovery_year": to_year(p.get("DISCOVERY_YEAR")),
                "production_start": p.get("PRODUCTION_START"),
                "url": p.get("URL"),
                "bbox": [min(lons), min(lats), max(lons), max(lats)],  # lon/lat
                "rings": rings,
            })
        return {
            "vintage": "NLOG Hydrocarbon Fields",
            "_files": [FILE],
            "fields": fields,
        }
