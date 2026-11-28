"""Kadaster BRT TOP250NL (topographic land cover, motorways, highways, rail, rivers, military grounds)."""

from __future__ import annotations

import zipfile
import xml.etree.ElementTree as ET

from ..core.geo import RDNew
from ..core.source import Source, SourceInfo

URL = "https://api.pdok.nl/brt/top250nl/download/v1_0/full/predefined/top250nl-gml-nl-nohist.zip"
FILE = "top250nl-gml-nl-nohist.zip"


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _parse_poslist(txt: str, rd: RDNew, precision: int = 4) -> list[tuple[float, float]]:
    nums = txt.split()
    out = []
    for i in range(0, len(nums) - 1, 2):
        lo, la = rd.from_rd_m(float(nums[i]), float(nums[i + 1]))
        out.append((round(lo, precision), round(la, precision)))
    return out


def _rings_of(el: ET.Element, rd: RDNew) -> list[list[tuple[float, float]]]:
    rings = []
    for pl in el.iter():
        if _local(pl.tag) == "posList" and pl.text:
            pts = _parse_poslist(pl.text, rd, 4)
            if len(pts) >= 3:
                rings.append(pts)
    return rings


def _lines_of(el: ET.Element, rd: RDNew) -> list[list[tuple[float, float]]]:
    lines = []
    for pl in el.iter():
        if _local(pl.tag) == "posList" and pl.text:
            pts = _parse_poslist(pl.text, rd, 4)
            if len(pts) >= 2:
                lines.append(pts)
    return lines


def _text(el: ET.Element, field: str) -> str | None:
    for c in el.iter():
        if _local(c.tag) == field and c.text:
            return c.text.strip()
    return None


def _texts(el: ET.Element, field: str) -> list[str]:
    return [c.text.strip() for c in el.iter() if _local(c.tag) == field and c.text and c.text.strip()]


class PdokTop250(Source):
    info = SourceInfo(
        id="pdok_top250",
        title="Kadaster BRT TOP250NL",
        publisher="Kadaster / PDOK",
        homepage="https://www.pdok.nl/introductie/-/article/basisregistratie-topografie-brt-topnl",
        license="CC BY 4.0",
        description="Official national 1:250,000 topographic dataset of the Netherlands: land cover, motorways (A-roads) "
        "and N-roads, rail lines, major rivers & canals, and military training grounds.",
        used_for=["Land cover", "Motorways & major roads", "Railways", "Dutch rivers & canals", "Military ranges"],
    )

    def fetch(self, force=False):
        self.download(URL, FILE, force=force, expect_binary=True)

    def process(self):
        rd = RDNew()
        terrein, urban, roads, rail, rivers, sites = [], [], [], [], [], []
        with zipfile.ZipFile(self.raw_dir / FILE) as zf:
            names = zf.namelist()
            for name in names:
                low = name.lower()
                if not low.endswith(".gml"):
                    continue
                with zf.open(name) as f:
                    for _, el in ET.iterparse(f, events=("end",)):
                        tag = _local(el.tag)
                        if tag == "Terrein":
                            lu = _text(el, "typeLandgebruik")
                            rings = _rings_of(el, rd)
                            if lu and rings:
                                terrein.append({"type": lu, "rings": rings})
                            el.clear()
                        elif tag == "Plaats":
                            rings = _rings_of(el, rd)
                            if rings:
                                urban.append({"name": _text(el, "naamNL"), "rings": rings})
                            el.clear()
                        elif tag == "Wegdeel":
                            kind = _text(el, "typeWeg")
                            routes = _texts(el, "aWegnummer") + _texts(el, "nWegnummer") + _texts(el, "eWegnummer")
                            lines = _lines_of(el, rd)
                            if lines and kind:
                                roads.append({"kind": kind, "routes": routes, "lines": lines})
                            el.clear()
                        elif tag == "Spoorbaandeel":
                            kind = _text(el, "typeSpoorbaan")
                            usage = _text(el, "vervoerfunctie")
                            lines = _lines_of(el, rd)
                            if lines:
                                rail.append({"kind": kind, "usage": usage, "lines": lines})
                            el.clear()
                        elif tag == "Waterdeel":
                            kind = _text(el, "typeWater")
                            wname = _text(el, "naamNL")
                            lines = _lines_of(el, rd)
                            if lines and (wname or kind in ("rivier", "kanaal")):
                                rivers.append({"name": wname, "kind": kind, "lines": lines})
                            el.clear()
                        elif tag == "FunctioneelGebied":
                            fg = _text(el, "typeFunctioneelGebied")
                            fg_name = _text(el, "naamNL")
                            rings = _rings_of(el, rd)
                            if fg and rings:
                                sites.append({"type": fg, "name": fg_name, "rings": rings})
                            el.clear()

        return {
            "vintage": "Kadaster BRT TOP250NL",
            "_files": [FILE],
            "terrein": terrein,
            "urban": urban,
            "roads": roads,
            "rail": rail,
            "rivers": rivers,
            "sites": sites,
        }
