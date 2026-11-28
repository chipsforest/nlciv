"""CBS StatLine Religious Affiliation by Region (83288NED)."""

from __future__ import annotations

import json

from ..core.source import Source, SourceInfo

URL = "https://opendata.cbs.nl/ODataApi/odata/83288NED/TypedDataSet?$format=json"


class CbsReligion(Source):
    info = SourceInfo(
        id="cbs_religion",
        title="CBS Religious Affiliation by Region (83288NED)",
        publisher="Statistics Netherlands (CBS)",
        homepage="https://opendata.cbs.nl/#/CBS/nl/dataset/83288NED/table",
        license="CC BY 4.0",
        description="Regional survey shares of religious affiliation (Roman Catholic, Protestant Church in the Netherlands, "
        "Dutch Reformed, Calvinist, Islam, Other, and Unaffiliated) for persons aged 15+ by province, landsdeel (LDxx) and the Netherlands (NL01), 2010–2015. CBS discontinued "
        "this table in 2016; there is no municipal or COROP level, and the figures are whole percentages.",
        used_for=["Faith & Largest denomination lenses"],
    )

    def fetch(self, force=False):
        self.download_odata_pages(URL, "religion", force=force)

    def process(self):
        files = sorted(self.raw_dir.glob("religion_*.json"))
        rows = []
        for p in files:
            rows.extend(json.loads(p.read_text(encoding="utf-8")).get("value", []))
        # Latest period per region
        latest: dict[str, tuple[int, dict]] = {}
        for r in rows:
            code = (r.get("RegioS") or "").strip()
            yr = int(r["Perioden"][:4])
            if not (code == "NL01" or code.startswith(("PV", "LD"))):
                continue
            prev = latest.get(code)
            if prev is None or yr > prev[0]:
                latest[code] = (yr, r)
        regions = {}
        for code, (yr, r) in latest.items():
            # Shares in CBS 83288NED are percentages (0..100)
            pkn = (r.get("ProtestantseKerkInNederland_4") or 0) + (r.get("NederlandsHervormd_5") or 0) + (r.get("Gereformeerd_6") or 0)
            regions[code] = {
                "year": yr,
                "affiliated_pct": r.get("TotaalKerkelijkeGezindte_2"),
                "unaffiliated_pct": r.get("GeenKerkelijkeGezindte_1"),
                "catholic": r.get("RoomsKatholiek_3"),
                "protestant": round(pkn, 1) if any(r.get(k) is not None for k in ("ProtestantseKerkInNederland_4", "NederlandsHervormd_5", "Gereformeerd_6")) else None,
                "islam": r.get("Islam_7"),
                "other": r.get("OverigeGezindte_8"),
            }
        return {
            "vintage": "CBS Religious Involvement by Region (2010–2015)",
            "_files": [p.name for p in files],
            "regions": regions,
        }
