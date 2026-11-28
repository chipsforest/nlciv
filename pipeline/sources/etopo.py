import csv

from ..core.source import Source, SourceInfo

# ETOPO1 (1 arc-minute) via NOAA ERDDAP, every grid point (stride 1, ~1.85 km N-S, ~1.1 km E-W at this latitude).
# The window covers the Netherlands with its North Sea margin and the neighbouring parts of Belgium and
# Germany (the same window as the `etopo` array that pdok_ahn bundles).
STRIDE = 1
LAT, LON = (50.2, 54.0), (2.2, 8.2)
URL = (
    "https://coastwatch.pfeg.noaa.gov/erddap/griddap/etopo180.csv"
    f"?altitude%5B({LAT[0]}):{STRIDE}:({LAT[1]})%5D%5B({LON[0]}):{STRIDE}:({LON[1]})%5D"
)
FILE = f"etopo_lat{LAT[0]}_{LAT[1]}_lon{LON[0]}_{LON[1]}_stride{STRIDE}.csv"


class Etopo(Source):
    info = SourceInfo(
        id="etopo",
        title="ETOPO1 global relief model",
        publisher="NOAA National Centers for Environmental Information (via ERDDAP)",
        homepage="https://www.ncei.noaa.gov/products/etopo-global-relief-model",
        license="Public domain (U.S. Government work)",
        description="Land elevation and ocean depth on the 1 arc-minute ETOPO1 grid over the Netherlands, the southern North "
        "Sea and the neighbouring parts of Belgium and Germany (lat 50.2-54.0, lon 2.2-8.2).",
        used_for=["North Sea depth", "Relief of Belgium and Germany outside the AHN coverage"],
    )

    def fetch(self, force=False):
        self.download(URL, FILE, force=force)

    def process(self):
        lat, lon, alt = [], [], []
        with open(self.raw_dir / FILE, newline="") as f:
            rows = csv.reader(f)
            next(rows), next(rows)  # header + units
            for la, lo, al in rows:
                if al == "NaN":
                    continue
                lat.append(round(float(la), 4))
                lon.append(round(float(lo), 4))
                alt.append(int(float(al)))
        return {
            "vintage": f"ETOPO1, 1 arc-minute, stride {STRIDE}",
            "_files": [FILE],
            "lat": lat,
            "lon": lon,
            "alt": alt,
        }
