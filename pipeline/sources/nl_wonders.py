"""Dutch National Parks (PDOK WFS) & Research Universities (DUO Open Onderwijsdata)."""

from __future__ import annotations

import csv
import json
import re

from ..core.geo import geojson_rings
from ..core.source import Source, SourceInfo

PARKS_URL = (
    "https://service.pdok.nl/rvo/nationale-parken/wfs/v2_0"
    "?service=WFS&version=2.0.0&request=GetFeature"
    "&typeNames=nationaleparken:nationaleparken&outputFormat=application/json&srsName=EPSG:4326"
)
PARKS_FILE = "nationale_parken.geojson"

# DUO CKAN datasets for Research Universities (WO): institution addresses & enrollment
DUO_INST_URL = (
    "https://onderwijsdata.duo.nl/dataset/37051cda-b681-43eb-a385-efa18e99cdd2"
    "/resource/bf1da9c6-c688-4873-91b1-b12c9ac2c132/download/instellingenho.csv"
)
DUO_ENROL_URL = (
    "https://onderwijsdata.duo.nl/dataset/978f900e-088e-4d27-804f-2d897c161c70"
    "/resource/b88721ef-9787-4299-afc7-5d74380d29ba/download/ingeschrevenengeslwo.csv"
)
DUO_INST_FILE = "duo_instellingenho.csv"
DUO_ENROL_FILE = "duo_ingeschrevenen_wo.csv"

# The 14 Dutch research universities, keyed by their DUO institution code (BRIN), as listed in DUO's
# instellingenho.csv (SOORT HO = wo). The names are DUO's; the (lon, lat) campus coordinates (WGS84) are
# approximate reference points typed in here, they are NOT part of the DUO data.
WO_COORDS = {
    "21PB": ("Leiden Univ.", "Leiden University", 4.4820, 52.1572),
    "21PC": ("Univ. of Groningen", "University of Groningen", 6.5631, 53.2194),
    "21PD": ("Utrecht Univ.", "Utrecht University", 5.1757, 52.0856),
    "21PE": ("Erasmus Rotterdam", "Erasmus University Rotterdam", 4.5259, 51.9175),
    "21PF": ("TU Delft", "Delft University of Technology", 4.3736, 51.9989),
    "21PG": ("TU Eindhoven", "Eindhoven University of Technology", 5.4902, 51.4486),
    "21PH": ("Univ. of Twente", "University of Twente", 6.8529, 52.2392),
    "21PI": ("Wageningen Univ.", "Wageningen University & Research", 5.6625, 51.9852),
    "21PJ": ("Maastricht Univ.", "Maastricht University", 5.6873, 50.8469),
    "21PK": ("UvA Amsterdam", "University of Amsterdam", 4.8904, 52.3680),
    "21PL": ("VU Amsterdam", "Vrije Universiteit Amsterdam", 4.8657, 52.3338),
    "21PM": ("Radboud Nijmegen", "Radboud University Nijmegen", 5.8652, 51.8195),
    "21PN": ("Tilburg Univ.", "Tilburg University", 5.0419, 51.5629),
    "22NC": ("Open Univ.", "Open University of the Netherlands", 5.9597, 50.8788),
}


def _read_csv_auto(path) -> list[dict]:
    txt = path.read_text(encoding="utf-8-sig", errors="replace")
    delim = ";" if txt.splitlines()[0].count(";") > txt.splitlines()[0].count(",") else ","
    return list(csv.DictReader(txt.splitlines(), delimiter=delim))


def wo_enrolment(rows: list[dict]) -> dict[str, dict[int, int]]:
    """{institution code: {study year: enrolled students}} from DUO's long-format WO enrolment rows
    (STUDIEJAAR, INSTELLINGSCODE_ACTUEEL, AANTAL_INGESCHREVENEN; one row per programme, location and sex)."""
    out: dict[str, dict[int, int]] = {}
    for r in rows:
        brin = (r.get("INSTELLINGSCODE_ACTUEEL") or "").strip()
        yr = (r.get("STUDIEJAAR") or "").strip()
        n = (r.get("AANTAL_INGESCHREVENEN") or "").strip()
        if not (brin and yr.isdigit() and n.lstrip("-").isdigit()):
            continue
        per = out.setdefault(brin, {})
        per[int(yr)] = per.get(int(yr), 0) + int(n)
    return out


def slug(name: str) -> str:
    """Lower-case ascii-ish id: letters and digits joined by single hyphens."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def polygon_centroid(geom: dict) -> tuple[float, float] | None:
    """Area-weighted centroid (lon, lat) of a (Multi)Polygon: holes (every ring after a polygon's first) count
    negatively. Planar maths on degrees, fine for features a few tens of km across. None for other geometry types
    or a zero-area feature."""
    t, c = geom.get("type"), geom.get("coordinates")
    polys = [c] if t == "Polygon" else c if t == "MultiPolygon" else []
    a_tot = cx_tot = cy_tot = 0.0
    for poly in polys:
        for k, ring in enumerate(poly):
            a = cx = cy = 0.0
            for (x0, y0, *_), (x1, y1, *_) in zip(ring, ring[1:] + ring[:1]):
                cr = x0 * y1 - x1 * y0
                a += cr
                cx += (x0 + x1) * cr
                cy += (y0 + y1) * cr
            if a == 0:
                continue
            sign = 1 if k == 0 else -1
            ar = abs(a) / 2
            a_tot += sign * ar
            cx_tot += sign * ar * (cx / (3 * a))
            cy_tot += sign * ar * (cy / (3 * a))
    if a_tot <= 0:
        return None
    return cx_tot / a_tot, cy_tot / a_tot


class NlWonders(Source):
    info = SourceInfo(
        id="nl_wonders",
        title="PDOK National Parks & DUO Higher Education (Research Universities)",
        publisher="RVO / PDOK & DUO (Ministry of Education, Culture and Science)",
        homepage="https://onderwijsdata.duo.nl/",
        license="CC0 1.0",
        description="Official boundaries of the Dutch National Parks (PDOK WFS) and official university directory & "
        "student enrollment counts for Dutch research universities (DUO Open Onderwijsdata).",
        used_for=["National park wonders & protected land", "Research university wonders", "College-town badges"],
    )

    def fetch(self, force=False):
        self.download(PARKS_URL, PARKS_FILE, force=force)
        self.download(DUO_INST_URL, DUO_INST_FILE, force=force)
        self.download(DUO_ENROL_URL, DUO_ENROL_FILE, force=force)

    def process(self):
        # 1. National Parks (PDOK WFS, requested as EPSG:4326: coordinates are lon, lat)
        feats = json.loads((self.raw_dir / PARKS_FILE).read_text(encoding="utf-8")).get("features", [])
        parks = []
        for f in feats:
            p = f.get("properties") or {}
            rings = geojson_rings(f["geometry"])
            if not rings:
                continue
            lon, lat = polygon_centroid(f["geometry"]) or rings[0][0]
            parks.append({
                "id": slug(p.get("naam") or f"park-{len(parks)}"),  # PDOK's `nr` is not unique (22 appears twice)
                "name": p.get("naam") or "National Park",
                "lon": round(lon, 5),
                "lat": round(lat, 5),
                "hectares": round(p["hectares"], 1) if p.get("hectares") is not None else None,
                "designated": p.get("datum"),
                "rings": rings,
            })
        parks.sort(key=lambda x: x["name"])

        # 2. DUO WO institutions (instellingenho.csv) and enrolment (long format, one row per programme/sex)
        inst = {
            (r.get("INSTELLINGSCODE") or "").strip(): r
            for r in _read_csv_auto(self.raw_dir / DUO_INST_FILE)
            if (r.get("SOORT HO") or "").strip().lower() == "wo"
        }
        enrol = wo_enrolment(_read_csv_auto(self.raw_dir / DUO_ENROL_FILE))
        years = sorted({y for per in enrol.values() for y in per})
        latest_yr = years[-1] if years else None

        def record(brin: str, r: dict) -> dict:
            per = enrol.get(brin, {})
            gm = (r.get("GEMEENTENUMMER") or "").strip()
            return {
                "id": brin,
                "name": (r.get("INSTELLINGSNAAM") or "").strip(),
                "place": (r.get("PLAATSNAAM") or "").strip().title(),
                "municipality": f"GM{gm.zfill(4)}" if gm else None,
                "province": (r.get("PROVINCIE") or "").strip(),
                "enrollment": per.get(latest_yr) if latest_yr else None,
                "enrollment_by_year": {str(y): per[y] for y in sorted(per)},
                "year": latest_yr,
            }

        universities = []
        for brin, (short, full, lon, lat) in WO_COORDS.items():
            r = inst.get(brin)
            if r is None:
                continue  # not in this DUO release
            universities.append({**record(brin, r), "short": short, "name_en": full, "lon": lon, "lat": lat})
        other_wo = [record(b, r) for b, r in sorted(inst.items()) if b not in WO_COORDS]

        return {
            "vintage": f"PDOK National Parks & DUO Higher Education (WO study year {latest_yr})",
            "_files": [PARKS_FILE, DUO_INST_FILE, DUO_ENROL_FILE],
            "year": latest_yr,
            "parks": parks,
            "universities": universities,
            "other_wo": other_wo,
        }
