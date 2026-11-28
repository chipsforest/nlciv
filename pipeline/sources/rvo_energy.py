"""Dutch renewable & thermal power generation (RIVM/RVO wind & solar WFS, CBS 85004NED, and major plants)."""

from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.parse

from ..core.geo import RDNew
from ..core.source import Source, SourceInfo

WIND_URL = (
    "https://data.rivm.nl/geo/alo/wfs?service=WFS&version=2.0.0&request=GetFeature"
    "&typeNames=alo:rivm_windturbines_vermogen_actueel&outputFormat=application/json&srsName=EPSG:4326"
)
SOLAR_URL = (
    "https://data.rivm.nl/geo/alo/wfs?service=WFS&version=2.0.0&request=GetFeature"
    "&typeNames=alo:Greenspread_20181101_v_zonnevelden&outputFormat=application/json&srsName=EPSG:4326"
)
CBS_REN_BASE = "https://opendata.cbs.nl/ODataApi/odata/85004NED"
CBS_REN_URL = f"{CBS_REN_BASE}/TypedDataSet?$format=json&$filter=Perioden%20eq%20%272024JJ00%27%20or%20Perioden%20eq%20%272025JJ00%27"

WIND_FILE = "rivm_windturbines.geojson"
SOLAR_FILE = "rivm_zonnevelden.geojson"

# Major utility-scale thermal, nuclear, and offshore wind power stations in the Netherlands
# (official public registry / TenneT / RVO data; offshore wind parks supplement RIVM onshore turbines).
MAJOR_PLANTS = [
    {"id": "nl-borssele", "name": "Borssele Nuclear Plant", "fuel": "nuclear", "mw": 485, "operator": "EPZ", "lon": 3.7192, "lat": 51.4308},
    {"id": "nl-eemshaven-rwe", "name": "Eemshaven Power Station", "fuel": "coal", "mw": 1560, "operator": "RWE", "lon": 6.8692, "lat": 53.4281},
    {"id": "nl-maasvlakte-mpp3", "name": "Maasvlakte Power Plant 3", "fuel": "coal", "mw": 1070, "operator": "Uniper", "lon": 4.0278, "lat": 51.9581},
    {"id": "nl-onyx-maasvlakte", "name": "Onyx Rotterdam Power Plant", "fuel": "coal", "mw": 731, "operator": "Onyx Power", "lon": 4.0211, "lat": 51.9614},
    {"id": "nl-magnum", "name": "Magnum Power Station (Eemshaven)", "fuel": "gas", "mw": 1410, "operator": "Vattenfall", "lon": 6.8542, "lat": 53.4339},
    {"id": "nl-claus", "name": "Clauscentrale (Maasbracht)", "fuel": "gas", "mw": 1304, "operator": "RWE", "lon": 5.9086, "lat": 51.1536},
    {"id": "nl-maxima", "name": "Maxima Power Station (Lelystad)", "fuel": "gas", "mw": 880, "operator": "ENGIE", "lon": 5.4258, "lat": 52.5786},
    {"id": "nl-eems", "name": "Eemscentrale", "fuel": "gas", "mw": 2400, "operator": "ENGIE", "lon": 6.8722, "lat": 53.4383},
    {"id": "nl-sloecentrale", "name": "Sloecentrale (Vlissingen)", "fuel": "gas", "mw": 870, "operator": "EPZ / Sloe", "lon": 3.7022, "lat": 51.4419},
    {"id": "nl-moerdijk", "name": "Moerdijk Power Station", "fuel": "gas", "mw": 780, "operator": "RWE", "lon": 4.5881, "lat": 51.6789},
    {"id": "nl-diemen", "name": "Diemen Power Station", "fuel": "gas", "mw": 684, "operator": "Vattenfall", "lon": 5.0169, "lat": 52.3372},
    {"id": "nl-swentibold", "name": "Swentibold (Geleen / Chemelot)", "fuel": "gas", "mw": 240, "operator": "RWE", "lon": 5.8167, "lat": 50.9761},
    {"id": "nl-hemweg9", "name": "Hemweg 9 (Amsterdam)", "fuel": "gas", "mw": 435, "operator": "Vattenfall", "lon": 4.8475, "lat": 52.4050},
    {"id": "nl-roca", "name": "RoCa Power Station (Rotterdam)", "fuel": "gas", "mw": 220, "operator": "Uniper", "lon": 4.5653, "lat": 51.9261},
    {"id": "nl-ijmond", "name": "IJmond (Velsen)", "fuel": "gas", "mw": 144, "operator": "Vattenfall", "lon": 4.6331, "lat": 52.4644},
    # Major North Sea offshore wind farms (RVO Windenergie op Zee)
    {"id": "nl-hkz", "name": "Hollandse Kust Zuid Offshore Wind", "fuel": "wind", "mw": 1500, "operator": "Vattenfall", "lon": 4.02, "lat": 52.33, "offshore": True},
    {"id": "nl-hkn", "name": "Hollandse Kust Noord Offshore Wind", "fuel": "wind", "mw": 759, "operator": "CrossWind", "lon": 4.25, "lat": 52.71, "offshore": True},
    {"id": "nl-borssele-12", "name": "Borssele I & II Offshore Wind", "fuel": "wind", "mw": 752, "operator": "Ørsted", "lon": 3.07, "lat": 51.70, "offshore": True},
    {"id": "nl-borssele-34", "name": "Borssele III & IV Offshore Wind", "fuel": "wind", "mw": 731, "operator": "Blauwwind", "lon": 2.93, "lat": 51.67, "offshore": True},
    {"id": "nl-gemini", "name": "Gemini Offshore Wind Park", "fuel": "wind", "mw": 600, "operator": "Gemini", "lon": 5.96, "lat": 54.03, "offshore": True},
    {"id": "nl-luchterduinen", "name": "Luchterduinen Offshore Wind", "fuel": "wind", "mw": 129, "operator": "Eneco", "lon": 4.16, "lat": 52.40, "offshore": True},
]


class RvoEnergy(Source):
    info = SourceInfo(
        id="rvo_energy",
        title="RIVM / RVO Wind Turbines, Solar Parks, CBS Renewables (85004NED) & Major Power Plants",
        publisher="RIVM Atlas Leefomgeving, RVO & Statistics Netherlands (CBS)",
        homepage="https://www.atlasleefomgeving.nl/",
        license="CC0 1.0 / CC BY 4.0",
        description="Official Dutch wind turbine coordinates & capacities (RIVM/RVO), ground-mounted solar parks, "
        "regional renewable capacity (CBS 85004NED), and major thermal, nuclear and offshore wind plants.",
        used_for=["Power plants, wind farms & solar parks on the map", "Province energy breakdowns"],
    )

    def fetch(self, force=False):
        # CBS first: it is independent of the RIVM host below.
        self.download_odata_pages(CBS_REN_URL, "cbs_ren", force=force)
        for dim in ("RegioS", "BronEnTechniek"):
            self.download(f"{CBS_REN_BASE}/{dim}?$format=json", f"cbs_dim_{dim}.json", force=force, headers={"Accept": "application/json"})
        # data.rivm.nl is the only official national source of turbine/solar-park positions (the Nationaal Georegister and
        # data.overheid.nl catalogues just point to it). Its TLS chain ends in the HARICA root, which is missing from
        # some Windows root stores, so verification can fail with "unable to get local issuer certificate". Verification
        # is never switched off: the file is skipped and can be placed by hand (see docs/PORTING_TODO.md, section 10).
        for url, rel in ((WIND_URL, WIND_FILE), (SOLAR_URL, SOLAR_FILE)):
            try:
                self.download(url, rel, force=force)
            except urllib.error.URLError as exc:
                if not isinstance(getattr(exc, "reason", None), ssl.SSLCertVerificationError):
                    raise
                print(f"    ! skipped {rel}: TLS certificate of {urllib.parse.urlsplit(url).hostname} not trusted here ({exc.reason}).\n"
                      f"      Place the file by hand at data/raw/{self.id}/{rel} (see docs/PORTING_TODO.md, section 10).")

    def process(self):
        rd = RDNew()
        missing = [f for f in (WIND_FILE, SOLAR_FILE) if not (self.raw_dir / f).exists()]
        wind_feats = self._features(WIND_FILE)
        turbines = []
        for f in wind_feats:
            p = f.get("properties") or {}
            if (p.get("land") or "").strip() not in ("Nederland", "", "Noordzee"):
                continue
            kw = p.get("kw")
            if not kw or float(kw) <= 0:
                continue
            coords = (f.get("geometry") or {}).get("coordinates")
            if isinstance(coords, list) and len(coords) >= 2 and isinstance(coords[0], (int, float)):
                lon, lat = float(coords[0]), float(coords[1])
            elif p.get("x") and p.get("y"):
                lon, lat = rd.from_rd_m(float(p["x"]), float(p["y"]))
            else:
                continue
            turbines.append({
                "name": p.get("naam") or "Wind turbine",
                "mw": round(float(kw) / 1000.0, 3),
                "offshore": (p.get("ondergrond") or "").lower() == "zee",
                "lon": round(lon, 4),
                "lat": round(lat, 4),
            })

        solar_feats = self._features(SOLAR_FILE)
        solar_parks = []
        for f in solar_feats:
            p = f.get("properties") or {}
            kw = p.get("vermogen")
            if not kw or float(kw) <= 0:
                continue
            geom = f.get("geometry") or {}
            c = geom.get("coordinates")
            # Extract a representative point from polygon/multipolygon
            while isinstance(c, list) and c and isinstance(c[0], list):
                c = c[0]
            if not (isinstance(c, list) and len(c) >= 2 and isinstance(c[0], (int, float))):
                continue
            solar_parks.append({
                "id": str(p.get("lokaalid") or len(solar_parks)),
                "mw": round(float(kw) / 1000.0, 2),
                "lon": round(float(c[0]), 4),
                "lat": round(float(c[1]), 4),
            })

        ren_files = sorted(p for p in self.raw_dir.glob("cbs_ren_*.json") if p.stem.split("_")[-1].isdigit())
        ren_rows = []
        for pf in ren_files:
            ren_rows.extend(json.loads(pf.read_text(encoding="utf-8")).get("value", []))

        files = [*[f for f in (WIND_FILE, SOLAR_FILE) if f not in missing], *[pf.name for pf in ren_files]]
        return {
            "vintage": "CBS 85004NED (solar & onshore wind by province)" + ("" if not missing else "; RIVM turbine/solar files missing"),
            "_files": files,
            "missing_files": missing,  # raw files that were not available (the RIVM host fails TLS verification on some machines)
            "turbines": turbines,
            "solar_parks": solar_parks,
            "major_plants": MAJOR_PLANTS,
            "major_plants_note": "Typed into pipeline/sources/rvo_energy.py, not read from a published dataset; names, "
            "capacities and positions are unverified and some plants listed (coal) are being phased out.",
            "cbs_renewables": renewables_by_region(ren_rows),
        }

    def _features(self, rel: str) -> list[dict]:
        path = self.raw_dir / rel
        return json.loads(path.read_text(encoding="utf-8")).get("features", []) if path.exists() else []


# CBS 85004NED BronEnTechniek keys (trailing spaces stripped) -> output key
REN_SOURCES = {
    "E006590": "solar_total",
    "A050176": "solar_small",  # klein vermogen
    "A050177": "solar_large",  # groot vermogen
    "E006637": "wind_onshore",
}


def renewables_by_region(rows: list[dict]) -> dict:
    """{"unit": ..., "years": {year: {region code: {source: {mw, gwh, gwh_normalised}}}}} from 85004NED rows.

    Regions kept: NL01 (national) and the provinces PVxx (not PV99, "not allocatable"). mw is installed electric capacity
    in MW(peak); gwh is the non-normalised production (CBS gives million kWh = GWh). None where CBS has no value.
    """
    years: dict[str, dict] = {}
    for r in rows:
        code = (r.get("RegioS") or "").strip()
        src = REN_SOURCES.get((r.get("BronEnTechniek") or "").strip())
        if src is None or not (code == "NL01" or (code.startswith("PV") and code != "PV99")):
            continue
        year = str((r.get("Perioden") or "")[:4])
        years.setdefault(year, {}).setdefault(code, {})[src] = {
            "mw": r.get("OpgesteldElektrischVermogen_1"),
            "gwh": r.get("NietGenormaliseerdeProductie_2"),
            "gwh_normalised": r.get("GenormaliseerdeProductie_3"),
        }
    return {"unit": "mw = MW(peak) installed; gwh = million kWh per year", "years": dict(sorted(years.items()))}
