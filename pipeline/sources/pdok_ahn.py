"""Elevation from PDOK AHN (Actueel Hoogtebestand Nederland) WCS + ETOPO1 bathymetry/neighbours."""

from __future__ import annotations

import csv
import struct
import zlib

from ..core.geo import RDNew
from ..core.source import Source, SourceInfo

# AHN DTM requested over RD New bounding box (m) at 500 m spacing (600 x 660 = 396,000 pixels).
RD_X0, RD_X1, RD_W = 0.0, 300000.0, 600
RD_Y0, RD_Y1, RD_H = 300000.0, 630000.0, 660
AHN_URL = (
    "https://service.pdok.nl/rws/ahn/wcs/v1_0?SERVICE=WCS&VERSION=2.0.1&REQUEST=GetCoverage"
    f"&COVERAGEID=dtm_05m&FORMAT=image/tiff"
    f"&SUBSET=x({int(RD_X0)},{int(RD_X1)})&SUBSET=y({int(RD_Y0)},{int(RD_Y1)})"
    f"&SCALESIZE=x({RD_W}),y({RD_H})"
)
AHN_FILE = "ahn_dtm_500m.tif"

# ETOPO1 (1 arc-minute, ~1.8 km) for North Sea bathymetry and Belgium/Germany relief outside AHN.
LAT, LON = (50.2, 54.0), (2.2, 8.2)
ETOPO_URL = (
    "https://coastwatch.pfeg.noaa.gov/erddap/griddap/etopo180.csv"
    f"?altitude%5B({LAT[0]}):1:({LAT[1]})%5D%5B({LON[0]}):1:({LON[1]})%5D"
)
ETOPO_FILE = "etopo1_nl_window.csv"


def _read_float32_deflate_tiff(path) -> tuple[int, int, list[float]]:
    """Minimal stdlib reader for single-band Float32 TIFF (uncompressed or Deflate/Adobe-Deflate)."""
    data = path.read_bytes()
    endian = "<" if data[:2] == b"II" else ">"
    ifd_off = struct.unpack_from(endian + "I", data, 4)[0]
    n_tags = struct.unpack_from(endian + "H", data, ifd_off)[0]

    def read_vals(typ: int, cnt: int, val_bytes: bytes):
        fmt_map = {3: ("H", 2), 4: ("I", 4)}
        ch, sz = fmt_map.get(typ, ("I", 4))
        total = cnt * sz
        if total <= 4:
            return [struct.unpack_from(endian + ch, val_bytes, i * sz)[0] for i in range(cnt)]
        off = struct.unpack_from(endian + "I", val_bytes, 0)[0]
        return [struct.unpack_from(endian + ch, data, off + i * sz)[0] for i in range(cnt)]

    tags = {}
    for k in range(n_tags):
        base = ifd_off + 2 + k * 12
        tag, typ, cnt = struct.unpack_from(endian + "HHI", data, base)
        tags[tag] = read_vals(typ, cnt, data[base + 8: base + 12])

    width = tags[256][0]
    height = tags[257][0]
    compression = tags.get(259, [1])[0]
    predictor = tags.get(317, [1])[0]
    offsets = tags[273]
    counts = tags[279]
    raw = bytearray()
    for off, cnt in zip(offsets, counts):
        chunk = data[off: off + cnt]
        if compression in (8, 32946):
            chunk = zlib.decompress(chunk)
        if predictor == 3:
            chunk = _undo_float_predictor(chunk, width, endian == "<")
        elif predictor != 1:
            raise ValueError(f"unsupported TIFF predictor {predictor}")
        raw.extend(chunk)
    vals = list(struct.unpack(endian + f"{width * height}f", raw[: width * height * 4]))
    return width, height, vals


def _undo_float_predictor(chunk: bytes, width: int, little_endian: bool) -> bytes:
    """TIFF predictor 3 (floating point, Adobe TN3): each row's bytes were split into 4 planes, most significant
    byte first, and then byte-differenced. Returns the rows as plain floats in the file's byte order."""
    row_bytes = width * 4
    out = bytearray()
    for start in range(0, len(chunk) - row_bytes + 1, row_bytes):
        row = bytearray(chunk[start: start + row_bytes])
        for i in range(1, row_bytes):  # undo the byte-wise differencing
            row[i] = (row[i] + row[i - 1]) & 0xFF
        flt = bytearray(row_bytes)
        for k in range(4):  # plane k holds byte k (counting from the most significant) of every float
            flt[(3 - k) if little_endian else k::4] = row[k * width: (k + 1) * width]
        out.extend(flt)
    return bytes(out)


class PdokAhn(Source):
    info = SourceInfo(
        id="pdok_ahn",
        title="PDOK AHN (Actueel Hoogtebestand Nederland) + ETOPO1 Bathymetry",
        publisher="Rijkswaterstaat / PDOK & NOAA NCEI",
        homepage="https://www.ahn.nl/",
        license="CC0 1.0 (AHN) / Public domain (ETOPO1)",
        description="Official Dutch LiDAR digital terrain model (m NAP, sampled at 500 m via PDOK WCS) combined with "
        "ETOPO1 bathymetry and relief for the North Sea and neighbouring countries.",
        used_for=["Elevation (m NAP, polders below sea level)", "Relief (ridges, hills)", "Hill-shading", "Sea depth"],
    )

    def fetch(self, force=False):
        self.download(AHN_URL, AHN_FILE, force=force, expect_binary=True)
        self.download(ETOPO_URL, ETOPO_FILE, force=force)

    def process(self):
        w, h, vals = _read_float32_deflate_tiff(self.raw_dir / AHN_FILE)
        rd = RDNew()
        dx = (RD_X1 - RD_X0) / w
        dy = (RD_Y1 - RD_Y0) / h
        ahn_lat, ahn_lon, ahn_alt = [], [], []
        for r in range(h):
            y_m = RD_Y1 - (r + 0.5) * dy
            row_off = r * w
            for c in range(w):
                v = vals[row_off + c]
                if not (-50.0 <= v <= 500.0):  # skip nodata (~3.4e38)
                    continue
                x_m = RD_X0 + (c + 0.5) * dx
                lo, la = rd.from_rd_m(x_m, y_m)
                ahn_lat.append(round(la, 4))
                ahn_lon.append(round(lo, 4))
                ahn_alt.append(round(float(v), 1))

        sea_lat, sea_lon, sea_alt = [], [], []
        with open(self.raw_dir / ETOPO_FILE, newline="", encoding="utf-8") as f:
            rows = csv.reader(f)
            next(rows)
            next(rows)
            for la, lo, al in rows:
                if al == "NaN":
                    continue
                sea_lat.append(round(float(la), 4))
                sea_lon.append(round(float(lo), 4))
                sea_alt.append(round(float(al), 1))

        return {
            "vintage": "PDOK AHN DTM (500 m grid, NAP) + ETOPO1",
            "_files": [AHN_FILE, ETOPO_FILE],
            "ahn": {"lat": ahn_lat, "lon": ahn_lon, "alt": ahn_alt},
            "etopo": {"lat": sea_lat, "lon": sea_lon, "alt": sea_alt},
        }
