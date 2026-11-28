"""RIVM / GGD / CBS Health Monitor (Gezondheidsmonitor; regio, 2024 — table 86137NED)."""

from __future__ import annotations

import json
import urllib.parse

from ..core.source import Source, SourceInfo

URL = (
    "https://opendata.cbs.nl/ODataApi/odata/86137NED/TypedDataSet?$format=json&$filter="
    + urllib.parse.quote("Leeftijd eq '10000' and Marges eq 'MW00000'")
)


PROPS_URL = "https://opendata.cbs.nl/ODataApi/odata/86137NED/DataProperties?$format=json"


class RivmHealth(Source):
    info = SourceInfo(
        id="rivm_health",
        title="Health Monitor by Municipality (Gezondheidsmonitor 2024)",
        publisher="RIVM, GGDs & Statistics Netherlands (CBS)",
        homepage="https://opendata.cbs.nl/#/CBS/nl/dataset/86137NED/table",
        license="CC BY 4.0",
        description="Gezondheidsmonitor Volwassenen en Ouderen 2024 (adults 18+): perceived good health, anxiety or depression "
        "feelings (MHI-5 <= 76), physical activity guideline, weight, smoking, drinking and informal care, per municipality, "
        "province and the Netherlands. Does not contain loneliness.",
        used_for=["Wellbeing lens", "Mental distress (MHI-5) and activity columns"],
    )

    def fetch(self, force=False):
        self.download_odata_pages(URL, "health", force=force)
        self.download(PROPS_URL, "health_props.json", force=force, headers={"Accept": "application/json"})

    # output key -> CBS topic key (all are percentages of adults 18+ unless noted)
    FIELDS = {
        "good_health": "ErvarenGezondheidGoedZeerGoed_1",
        "mhlth": "AngstOfDepressiegevoelensMHI576_2",  # MHI-5 <= 76: anxiety or depression feelings, last 4 weeks
        "long_term_conditions": "EenOfMeerLangdurigeAandoeningen_3",
        "exercise": "VoldoetAanBeweegrichtlijnen_13",
        "weekly_sports": "WekelijkseSporters_14",
        "overweight": "Overgewicht_10",  # BMI >= 25
        "obesity": "ErnstigOvergewichtObesitas_12",  # BMI >= 30
        "smokers": "Rokers_18",
        "alcohol_ok": "VoldoetAanRichtlijnAlcoholgebruik_19",
        "excess_drinkers": "OvermatigeDrinkersOnderBevolking_20",
        "caregivers": "Mantelzorger_15",
    }

    def process(self):
        files = sorted(p for p in self.raw_dir.glob("health_*.json") if p.stem.split("_")[-1].isdigit())
        rows = []
        for p in files:
            rows.extend(json.loads(p.read_text(encoding="utf-8")).get("value", []))
        return {
            "vintage": "RIVM / GGD / CBS Health Monitor 2024 (adults 18+)",
            "_files": [p.name for p in files],
            "year": 2024,
            "unit": "percent of persons aged 18+ (the table's total age group)",
            "municipalities": regional_rows(rows, self.FIELDS, "GM"),
            "provinces": regional_rows(rows, self.FIELDS, "PV"),
            "national": next(iter(regional_rows(rows, self.FIELDS, "NL").values()), None),
        }


def regional_rows(rows: list[dict], fields: dict[str, str], prefix: str) -> dict[str, dict]:
    """{region code: {output key: value}} for the rows whose RegioS code starts with `prefix`.

    Codes are stripped (CBS pads them to 6 characters). Values stay None when CBS suppresses them.
    """
    out: dict[str, dict] = {}
    for r in rows:
        code = (r.get("RegioS") or "").strip()
        if code.startswith(prefix):
            out[code] = {k: r.get(src) for k, src in fields.items()}
    return out
