"""Dutch seaports (85598NED), airports (37478hvv), and provincial road freight (83082NED) from CBS StatLine."""

from __future__ import annotations

import json
import urllib.parse

from ..core.source import Source, SourceInfo

BASE = "https://opendata.cbs.nl/ODataApi/odata"

# Official Dutch port and airport coordinates (WGS84 lon, lat)
SEAPORT_COORDS = {
    "A041797": ("Havengebied Rotterdam", "Port of Rotterdam", 4.18, 51.94, "coastal"),
    "A041794": ("Havengebied Amsterdam", "Port of Amsterdam", 4.82, 52.40, "coastal"),
    "A041798": ("Havengebied Zeeland", "North Sea Port (Zeeland)", 3.74, 51.39, "coastal"),
    "A041795": ("Groningen Seaports", "Groningen Seaports (Delfzijl/Eemshaven)", 6.89, 53.39, "coastal"),
}
ALL_PORTS = "T001293"  # CBS key "Totaal Nederlandse zeehavens" (all Dutch seaports, incl. the ones not listed here)
AIRPORT_COORDS = {
    "A043590": ("AMS", "Amsterdam Airport Schiphol", "Amsterdam", "L", 4.7639, 52.3086),
    "A043591": ("EIN", "Eindhoven Airport", "Eindhoven", "M", 5.3745, 51.4501),
    "A043596": ("RTM", "Rotterdam The Hague Airport", "Rotterdam", "S", 4.4372, 51.9569),
    "A043595": ("MST", "Maastricht Aachen Airport", "Maastricht", "N", 5.7701, 50.9117),
    "A043593": ("GRQ", "Groningen Airport Eelde", "Groningen", "N", 6.5794, 53.1197),
}


def _url(tid: str, entity: str, flt: str | None = None) -> str:
    q = "$format=json" + (f"&$filter={urllib.parse.quote(flt)}" if flt else "")
    return f"{BASE}/{tid}/{entity}?{q}"


def classify_flows(flows: list[dict]) -> tuple[str | None, str | None, str | None]:
    """(total, inbound, outbound) keys of the 85598NED `Vervoerstroom` dimension, matched on the Dutch titles
    "Totaal aan- en afvoer", "Aanvoer naar Nederland" and "Afvoer naar buitenland".

    The total's title also contains "afvoer", so it must be ruled out before the outbound flow is picked.
    """
    tot = inb = out = None
    for f in flows:
        key, title = f["Key"].strip(), f["Title"].strip().lower()
        if title.startswith("totaal"):
            tot = tot or key
        elif title.startswith("aanvoer"):
            inb = inb or key
        elif title.startswith("afvoer"):
            out = out or key
    return tot, inb, out


class CbsTransport(Source):
    info = SourceInfo(
        id="cbs_transport",
        title="CBS Seaports (85598NED), Airports (37478hvv) & Provincial Freight (83082NED)",
        publisher="Statistics Netherlands (CBS)",
        homepage="https://opendata.cbs.nl/",
        license="CC BY 4.0",
        description="Official Dutch seaport cargo tonnage, national airport passengers and air freight, and provincial "
        "road freight volumes.",
        used_for=["Seaports & Airports on the map", "Trade & Commerce dashboards"],
    )

    def fetch(self, force=False):
        # 1. Seaports: latest complete years (2023, 2024, 2025)
        self.download(_url("85598NED", "Vervoerstroom"), "ports_flow.json", force=force)
        self.download(_url("85598NED", "SoortLading"), "ports_cargo.json", force=force)
        self.download_odata_pages(
            _url("85598NED", "TypedDataSet", "Perioden eq '2024JJ00' or Perioden eq '2025JJ00' or Perioden eq '2023JJ00'"),
            "ports",
            force=force,
        )

        # 2. Airports: annual totals (2023, 2024, 2025)
        self.download_odata_pages(
            _url("37478hvv", "TypedDataSet", "Perioden eq '2023JJ00' or Perioden eq '2024JJ00' or Perioden eq '2025JJ00'"),
            "airports",
            force=force,
        )
        self.download(_url("37478hvv", "DataProperties"), "airports_props.json", force=force)

        # 3. Provincial road freight (83082NED): total vehicles, latest years
        self.download(_url("83082NED", "NationaliteitVoertuig"), "freight_nat.json", force=force)
        self.download_odata_pages(
            _url("83082NED", "TypedDataSet", "Perioden eq '2023JJ00' or Perioden eq '2024JJ00' or Perioden eq '2025JJ00'"),
            "freight",
            force=force,
        )

    def _rows(self, prefix: str) -> tuple[list[dict], list[str]]:
        files = sorted(self.raw_dir.glob(f"{prefix}_*.json"))
        data_files = [p for p in files if p.stem.split("_")[-1].isdigit()]
        rows = []
        for p in data_files:
            rows.extend(json.loads(p.read_text(encoding="utf-8")).get("value", []))
        return rows, [p.name for p in data_files]

    def process(self):
        port_rows, port_fs = self._rows("ports")
        air_rows, air_fs = self._rows("airports")
        fr_rows, fr_fs = self._rows("freight")
        used = ["ports_flow.json", "ports_cargo.json", "airports_props.json", "freight_nat.json", *port_fs, *air_fs, *fr_fs]

        # Seaports: find Total flow + Total cargo keys
        flows = json.loads((self.raw_dir / "ports_flow.json").read_text(encoding="utf-8")).get("value", [])
        cargos = json.loads((self.raw_dir / "ports_cargo.json").read_text(encoding="utf-8")).get("value", [])
        tot_cargo = next((c["Key"].strip() for c in cargos if "totaal" in c["Title"].lower()), None)
        tot_flow, in_flow, out_flow = classify_flows(flows)

        port_years = sorted({int(r["Perioden"][:4]) for r in port_rows if r.get("BrutoplusgewichtOvergeslagenGoederen_1") is not None})
        port_year = port_years[-1] if port_years else 2024
        p_vals: dict[str, dict] = {}
        for r in port_rows:
            if int(r["Perioden"][:4]) != port_year:
                continue
            pid = (r.get("NederlandseZeehavens") or "").strip()
            if pid not in SEAPORT_COORDS:
                continue
            if tot_cargo and (r.get("SoortLading") or "").strip() != tot_cargo:
                continue
            fl = (r.get("Vervoerstroom") or "").strip()
            val = r.get("BrutoplusgewichtOvergeslagenGoederen_1")
            if val is None:
                continue
            # 85598NED reports "1 000 ton" (CBS DataProperties): always multiply by 1000 to get tonnes
            rec = p_vals.setdefault(pid, {})
            if fl == tot_flow:
                rec["total"] = round(float(val) * 1000)
            elif fl == in_flow:
                rec["imports"] = round(float(val) * 1000)
            elif fl == out_flow:
                rec["exports"] = round(float(val) * 1000)

        ports = []
        for pid, (_, disp, lon, lat, kind) in SEAPORT_COORDS.items():
            rec = p_vals.get(pid)
            if not rec or not rec.get("total"):
                continue
            ports.append({
                "id": pid,
                "name": disp,
                "type": kind,
                "tons": rec["total"],
                "imports": rec.get("imports", 0),
                "exports": rec.get("exports", 0),
                "lon": lon,
                "lat": lat,
            })
        all_ports = next((
            round(float(r["BrutoplusgewichtOvergeslagenGoederen_1"]) * 1000) for r in port_rows
            if int(r["Perioden"][:4]) == port_year and (r.get("NederlandseZeehavens") or "").strip() == ALL_PORTS
            and (r.get("Vervoerstroom") or "").strip() == tot_flow and (r.get("SoortLading") or "").strip() == tot_cargo
            and r.get("BrutoplusgewichtOvergeslagenGoederen_1") is not None
        ), None)
        ports.sort(key=lambda p: -p["tons"])
        for i, p in enumerate(ports, 1):
            p["rank"] = i

        # Airports: find passenger & cargo topic keys dynamically
        ap_props = json.loads((self.raw_dir / "airports_props.json").read_text(encoding="utf-8")).get("value", [])
        pax_key = next((p["Key"] for p in ap_props if p["Key"].startswith("TotaalAantalPassagiers_")), None)  # unit: persons
        cargo_key = next((p["Key"] for p in ap_props if p["Key"].startswith("TotaalGoederenvervoer_")), None)  # unit: tonnes

        air_years = sorted({int(r["Perioden"][:4]) for r in air_rows if pax_key and r.get(pax_key) is not None})
        air_year = air_years[-1] if air_years else 2025
        prev_year = air_year - 1
        by_ap: dict[str, dict[int, dict]] = {}
        for r in air_rows:
            aid = (r.get("Luchthavens") or "").strip()
            if aid in AIRPORT_COORDS:
                by_ap.setdefault(aid, {})[int(r["Perioden"][:4])] = r
        airports = []
        for aid, (iata, name, city, hub, lon, lat) in AIRPORT_COORDS.items():
            cur = by_ap.get(aid, {}).get(air_year, {})
            prv = by_ap.get(aid, {}).get(prev_year, {})
            pax = cur.get(pax_key) if pax_key else None
            pax_prev = prv.get(pax_key) if pax_key else None
            cargo_t = cur.get(cargo_key) if cargo_key else None
            airports.append({
                "id": iata,
                "name": name,
                "city": city,
                "hub": hub,
                "enplanements": round(float(pax)) if pax is not None else None,
                "enplanements_prev": round(float(pax_prev)) if pax_prev is not None else None,
                "cargo_tonnes": round(float(cargo_t)) if cargo_t is not None else None,
                "lon": lon,
                "lat": lat,
            })

        # Provincial road freight (83082NED): total vehicles
        nat_dims = json.loads((self.raw_dir / "freight_nat.json").read_text(encoding="utf-8")).get("value", [])
        tot_nat = next((x["Key"].strip() for x in nat_dims if "totaal" in x["Title"].lower()), None)
        fr_years = sorted({int(r["Perioden"][:4]) for r in fr_rows if r.get("TotaalGeladenGewicht_1") is not None})
        fr_year = fr_years[-1] if fr_years else 2024
        prov_freight: dict[str, dict] = {}
        for r in fr_rows:
            if int(r["Perioden"][:4]) != fr_year:
                continue
            if tot_nat and (r.get("NationaliteitVoertuig") or "").strip() != tot_nat:
                continue
            reg = (r.get("RegioS") or "").strip()
            if not reg.startswith("PV") or reg == "PV99":
                continue
            prov_freight[reg] = {
                "loaded_kt": r.get("TotaalGeladenGewicht_1"),
                "within_kt": r.get("VervoerdBinnenDezelfdeProvincie_2"),
                "outbound_kt": r.get("VervoerdNaarAndereProvincies_3"),
                "export_kt": r.get("VervoerdNaarBuitenland_4"),
                "unloaded_kt": r.get("TotaalGelostGewicht_5"),
                "inbound_kt": r.get("AfkomstigUitAndereProvincies_7"),
                "import_kt": r.get("AfkomstigUitBuitenland_8"),
            }

        return {
            "vintage": f"CBS Seaports {port_year}, Aviation {air_year}, Road Freight {fr_year}",
            "_files": used,
            "port_year": port_year,
            "air_year": air_year,
            "freight_year": fr_year,
            "ports": ports,
            "all_ports_tons": all_ports,
            "airports": airports,
            "prov_freight": prov_freight,
        }
