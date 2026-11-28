"""KNMI FDSNWS Seismic Catalog (Groningen induced & Limburg tectonic earthquakes) + historical Dutch hazards."""

from __future__ import annotations

from ..core.source import Source, SourceInfo

QUAKES_URL = (
    "https://rdsa.knmi.nl/fdsnws/event/1/query"
    "?format=text&starttime=2000-01-01&minlatitude=50.5&maxlatitude=53.8&minlongitude=3.0&maxlongitude=7.5&minmagnitude=1.0"
)
QUAKES_FILE = "knmi_earthquakes_2000_present.txt"


# KNMI's place names carry the country for events outside the Netherlands, e.g. "Bottrop (Duitsland)".
FOREIGN_SUFFIX = {"duitsland": "DE", "belgië": "BE", "belgie": "BE"}


def event_kind(event_type: str) -> str:
    """"induced" (gas extraction), "blast" (quarry blast) or "tectonic" (a natural earthquake), from KNMI's EventType."""
    t = event_type.strip().lower()
    if "induced" in t:
        return "induced"
    return "blast" if "blast" in t else "tectonic"


def foreign_country(place: str) -> str | None:
    """"DE" / "BE" when the place name ends in "(Duitsland)" / "(België)", else None (Dutch place names have no suffix;
    offshore or border events described as "nabij X" are not classified)."""
    p = place.strip()
    if p.endswith(")") and "(" in p:
        return FOREIGN_SUFFIX.get(p[p.rindex("(") + 1:-1].strip().lower())
    return None


class KnmiHazards(Source):
    info = SourceInfo(
        id="knmi_hazards",
        title="KNMI Seismic Catalog (Earthquakes) & Historical Dutch Hazards",
        publisher="Royal Netherlands Meteorological Institute (KNMI)",
        homepage="https://www.knmi.nl/kennis-en-datacentrum/achtergrond/aardbevingen-in-nederland",
        license="CC BY 4.0",
        description="Official KNMI catalog of induced (Groningen gas field) and tectonic (Limburg/Roer Valley) "
        "earthquakes (magnitude ≥ 1.0 since 2000) in a lon 3.0–7.5, lat 50.5–53.8 box. The box also holds many German "
        "(Ruhr mining region) and some Belgian events; each event carries a `foreign` flag.",
        used_for=["Hazards lens", "Disasters & Earthquakes dashboard"],
    )

    def fetch(self, force=False):
        self.download(QUAKES_URL, QUAKES_FILE, force=force)

    def process(self):
        events = []
        lines = (self.raw_dir / QUAKES_FILE).read_text(encoding="utf-8").splitlines()
        for ln in lines[1:]:
            if not ln or ln.startswith("#"):
                continue
            parts = ln.split("|")
            if len(parts) < 14:
                continue
            try:
                lat = float(parts[2])
                lon = float(parts[3])
                mag = float(parts[10])
            except ValueError:
                continue
            events.append({
                "id": parts[0].strip(),
                "date": parts[1].strip()[:10],
                "lat": round(lat, 4),
                "lon": round(lon, 4),
                "depth_km": round(float(parts[4]), 1) if parts[4] else None,
                "magnitude": round(mag, 2),
                "place": parts[12].strip(),
                "kind": event_kind(parts[13]),
                "foreign": foreign_country(parts[12]),
            })
        events.sort(key=lambda e: e["date"], reverse=True)
        return {
            "vintage": f"KNMI Seismic Catalog (2000–{events[0]['date'][:4] if events else '2026'})",
            "_files": [QUAKES_FILE],
            "earthquakes": events,
        }
