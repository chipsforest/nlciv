"""The map itself: hex grid, land/water, relief, land cover, provinces, municipalities, rivers.

The Netherlands in RD New (EPSG:28992), cut into pointy-top hexes of HEX_RADIUS_KM. "states" in the output are the
12 provinces and "counties" the 342 municipalities: the names are kept from the US version so every downstream
builder and the browser keep working.

Also saves interim "_world" (grid + projection + per-cell province/municipality/water/cover) so the other builders
can drop their data onto the same hexes.
"""

from __future__ import annotations

import math
from collections import Counter

from ..core.geo import MapProjection, RDNew, Shape, ShapeIndex
from ..core.hexgrid import SQRT3, HexGrid
from ..core.store import load_interim, save_interim, write_web

REQUIRES = ["pdok_boundaries", "natural_earth", "pdok_ahn", "pdok_top250"]
PRODUCES = ["_world", "world.json"]

# A country about 265 × 313 km: 3 km hexes (≈ 23 km² each) give ~5,000 cells of which ~1,700 are land, enough for
# the Wadden islands, the Zeeland delta and the IJsselmeer to read as such.
HEX_RADIUS_KM = 3.0
MARGIN_KM = 25.0  # sea and foreign land kept around the provinces' bounding box

# Cell owner codes (besides province index >= 0)
WATER, FOREIGN = -1, -2

# --- tables (written to world.json so the frontend and Almanac read one definition) ---------

LAND, OCEAN, COAST, LAKE = range(4)
COAST_DEPTH_M = -30  # sea shallower than this (ETOPO1 mean) is "coast" even away from land
LAND_MIN_SHARE = 0.35  # share of a hex's sample points on land from which it is a land hex
WATER_TABLE = [
    {"id": LAND, "name": "Land", "rule": f"At least {round(LAND_MIN_SHARE * 100)}% of the hex's ~40 sample points fall on a province or a neighbouring country's outline (so islands narrower than a hex survive)."},
    {"id": OCEAN, "name": "Sea", "color": "#1b4266", "rule": "North Sea or Wadden Sea deeper than 30 m (ETOPO1 mean) and not next to land."},
    {"id": COAST, "name": "Coast", "color": "#2d6d97", "rule": "Sea next to a land hex, or shallower than 30 m (ETOPO1 mean)."},
    {"id": LAKE, "name": "Lake", "color": "#3a80b0", "rule": "A water hex whose sample points mostly fall in the Natural Earth IJsselmeer outline (which also covers the Markermeer)."},
]

WATER_NOTE = (
    "Land is decided by the 12 PDOK province outlines (2025) for the Netherlands and the Natural Earth 1:50m country "
    "outlines for Belgium, Germany and the other neighbours; the IJsselmeer (with the Markermeer) is the Natural Earth "
    "lake outline. The map exaggerates narrow land: a hex is land when over a third of its sample points are, so the "
    "Wadden islands and the delta's islands show as one or two hexes. Lakes, canals and rivers inside the provinces "
    "(the Frisian meres, the Randmeren, the big rivers) are narrower than a hex and stay land; the rivers are drawn "
    "over them. A sea hex's elevation is the mean of its ETOPO1 samples below sea level (its water depth)."
)

FLAT, HILLS, MOUNTAINS, PEAKS = range(4)
LAND_MIN_ALT_M = 0  # ETOPO samples below this inside a land hex are treated as sea floor (Dutch land below 0 m comes from AHN)
HILLS_STD_M = 3.0  # standard deviation of the heights inside the hex at which flat becomes hills
HIGH_HILLS_STD_M = 20.0  # ... and hills become high hills
RELIEF_TABLE = [
    {"id": FLAT, "name": "Flat", "rule": f"Elevation standard deviation inside the hex under {HILLS_STD_M:g} m: polders, river clay, peat and the sand plains."},
    {"id": HILLS, "name": "Hills", "rule": f"Elevation standard deviation of {HILLS_STD_M:g} m up to {HIGH_HILLS_STD_M:g} m: dunes, the ice-age ridges (Veluwe, Utrechtse Heuvelrug, Salland) and the lower slopes of Zuid-Limburg."},
    {"id": MOUNTAINS, "name": "High hills", "rule": f"Elevation standard deviation of {HIGH_HILLS_STD_M:g} m or more: the steepest ground, in practice Zuid-Limburg and the highest ridge hexes. (Drawn with the map's mountain symbol; nothing in the Netherlands is a real mountain.)"},
    {"id": PEAKS, "name": "Peaks", "rule": "Not used in the Netherlands."},
]
RELIEF_NOTE = (
    "From the AHN terrain model (heights in m NAP on a 500 m lattice, about 90 samples per hex). Land samples below "
    "sea level are real (polders), so a hex can have a negative elevation. Where AHN has no samples (foreign land, tiny "
    "islands and tidal edges) the coarser ETOPO1 samples with altitude ≥ 0 m are used with the same thresholds. Water hexes are always flat."
)

URBAN_MIN_PCT = 30
BUILT_CELL_KM = 2.5  # km of road + rail per km² (in a 1 km square) from which a square counts as built-up
BUILT_CELL_SIZE_KM = 1.0
COVER_STEP_KM = 0.75  # lattice spacing of the land-cover samples inside a hex (≈ 40 per hex)
# id, key, name, colour, rule. Ids and keys are fixed by docs/DATA_CONTRACTS.md and pipeline/check.py (they were
# written for the US land-cover classes); the names and rules say what each one means here. Ids 1, 2, 5, 6, 10 and
# 11 are not used in the Netherlands (the data cannot tell deciduous from conifer forest, grass from crops, and has
# no bare rock or ice), so they are absent from the table.
COVER = [
    (3, "forest_mixed", "Forest", "#3f6b3a", "TOP250NL forest (typeLandgebruik 'bos') is the largest group. The data does not say deciduous or conifer, so all forest is one class."),
    (4, "scrub", "Sand & dunes", "#d9c78f", "TOP250NL sand (typeLandgebruik 'zand': dunes, beaches, drift sand) is the largest group."),
    (7, "cropland", "Farmland & grass", "#aebc58", "None of the TOP250NL terrain polygons (forest, sand, other) and not built-up is the largest group: in practice farmland, meadow and polder. TOP250NL does not separate crops from grass."),
    (8, "wetland", "Other terrain", "#5f9072", "TOP250NL terrain type 'overig' (other) is the largest group: the nature areas the file lumps together."),
    (9, "urban", "Built-up", "#8a8378", f"A proxy: at least {URBAN_MIN_PCT}% of the hex's land samples lie in a 1 km square with {BUILT_CELL_KM:g} km or more of TOP250NL road and railway per km². The data has no built-up polygons."),
]
COVER_NOTE = (
    "From the Kadaster TOP250NL terrain polygons (forest, sand, other) sampled on a 0.75 km lattice inside each Dutch "
    "hex (about 40 points). Points outside the province outlines are ignored; shares are of the remaining land points, "
    "rounded to whole percent, and the built-up threshold is applied to the rounded share. TOP250NL as processed holds "
    "no farmland, grass or built-up polygons, so Farmland & grass is what is left over and Built-up is inferred from "
    "road and railway density. In pct: forest = forest, shrub = sand & dunes, wetland = other terrain, developed = "
    "built-up, crop = farmland & grass; pasture and grass are always 0. Foreign hexes have cover 0 (none)."
)
# TOP250NL terrein typeLandgebruik → group. Unknown types count as "other".
TERRAIN_GROUP = {"bos": "forest", "zand": "sand", "overig": "other"}
# Groups competing for the dominant cover (urban is decided by its threshold first), in tie-break order.
GROUP_ID = {"forest": 3, "sand": 4, "other": 8, "open": 7}
URBAN_ID = 9
PCT_OF = {"forest": "forest", "sand": "shrub", "other": "wetland", "built": "developed", "open": "crop"}
PCT_KEYS = ["forest", "crop", "pasture", "grass", "shrub", "wetland", "developed"]
NO_ROAD_KINDS = ("veerverbinding", "startbaan, landingsbaan")  # ferries and runways do not make a place built-up

# Rivers: TOP250NL watercourses (kind 'waterloop') whose total length reaches RIVER_MIN_KM, minus canals by name.
RIVER_MIN_KM = 60.0
CANAL_WORDS = ("kanaal", "vaart", "wetering", "sloot", "gracht", "leidsche rijn")
# Major trunk canals & split estuary stretches kept alongside rivers so main shipping links reach the sea.
TRUNK_GROUPS = {
    "Het IJ": "Het IJ / Noordzeekanaal",
    "Noordzeekanaal": "Het IJ / Noordzeekanaal",
    "Nieuwe Maas": "Nieuwe Maas / Nieuwe Waterweg",
    "Het Scheur": "Nieuwe Maas / Nieuwe Waterweg",
    "Nieuwe Waterweg": "Nieuwe Maas / Nieuwe Waterweg",
}
KEEP_CANALS = {"Amsterdam-Rijnkanaal"}
# Randmeren border lakes & closed major trunk canal/estuary water polygons rendered as true water channels.
RANDMEREN_LAKES = {
    "IJmeer", "Gooimeer", "Eemmeer", "Nijkerkernauw", "Nuldernauw",
    "Wolderwijd", "Veluwemeer", "Drontermeer", "Vossemeer", "Ketelmeer", "Zwarte Meer",
}
WATERWAY_LAKES = {"Het IJ", "Noordzeekanaal", "Nieuwe Maas", "Het Scheur", "Nieuwe Waterweg"}
# Sea-mouth and IJmeer connector ribbons (map km polygons) so Het IJ/Noordzeekanaal and Rotterdam Port clearly meet the sea.
WATERWAY_CONNECTORS = [
    ("Het IJ sea reach", [(104.5, 143.6), (112.9, 146.4), (112.4, 147.6), (104.0, 144.8)]),
    ("Het IJ east link", [(137.0, 155.3), (140.5, 156.1), (140.2, 157.3), (136.8, 156.4)]),
    ("Nieuwe Waterweg sea reach", [(66.5, 195.4), (77.4, 199.3), (76.8, 200.7), (66.0, 196.8)]),
]
# Wadden island municipalities: Texel GM0448, Vlieland GM0096, Terschelling GM0093, Ameland GM0060, Schiermonnikoog GM0088.
MARSDIEP_ISLAND = "GM0448"  # Texel must stay separated by sea from mainland Den Helder (Marsdiep strait)
WADDEN_EXTEND_GEOID = {"GM0448", "GM0096"}
WADDEN_MIN_SHARE = 0.25
RIVER_RANKS = ((180.0, 2), (100.0, 3), (80.0, 4), (0.0, 5))  # (total km at least, rank); 1 is the widest
NE_RIVER_MAX_RANK = 8
SIMPLIFY_KM = 0.16 * HEX_RADIUS_KM


def classify_relief(mean: float, std: float) -> int:
    """Relief class of a land hex from the standard deviation (m) of its heights; the mean is not used (a polder
    below sea level is as flat as a plain above it)."""
    if std >= HIGH_HILLS_STD_M:
        return MOUNTAINS
    if std >= HILLS_STD_M:
        return HILLS
    return FLAT


def ahn_usable(ahn: dict) -> bool:
    """False for an AHN interim that was decoded without undoing the TIFF floating-point predictor: almost every
    sample is then exactly 0.0 m (sea, polders and the Vaalserberg alike)."""
    alts = ahn.get("alt") or []
    return len(alts) >= 1000 and sum(1 for a in alts if a == 0.0) < 0.5 * len(alts)


def cover_shares(counts: Counter, land: int) -> dict[str, int]:
    """pct per world.json key (0..100 ints) from the group counts of a hex (land = points counted)."""
    out = {k: 0 for k in PCT_KEYS}
    if land:
        for group, key in PCT_OF.items():
            out[key] = round(100 * counts[group] / land)
    return out


def dominant_cover(counts: Counter, land: int) -> int:
    """Cover id for a hex from its group counts (forest, sand, other, open, built); 0 when it has no land points."""
    if not land:
        return 0
    if round(100 * counts["built"] / land) >= URBAN_MIN_PCT:  # same rounding as pct.developed
        return URBAN_ID
    best, best_n = None, 0
    for group in GROUP_ID:  # dict order breaks ties
        if counts[group] > best_n:
            best, best_n = group, counts[group]
    return GROUP_ID[best] if best else 0


def simplify(points: list[tuple[float, float]], min_km: float) -> list[tuple[float, float]]:
    out = [points[0]]
    for p in points[1:-1]:
        if math.dist(p, out[-1]) >= min_km:
            out.append(p)
    out.append(points[-1])
    return out


def clip_segment(p, q, w, h):
    """Liang–Barsky: the part of segment p→q inside [0,w]×[0,h], or None."""
    (x0, y0), (x1, y1) = p, q
    dx, dy = x1 - x0, y1 - y0
    t0, t1 = 0.0, 1.0
    for pk, qk in ((-dx, x0), (dx, w - x0), (-dy, y0), (dy, h - y0)):
        if pk == 0:
            if qk < 0:
                return None
            continue
        t = qk / pk
        if pk < 0:
            t0 = max(t0, t)
        else:
            t1 = min(t1, t)
        if t0 > t1:
            return None
    return (x0 + t0 * dx, y0 + t0 * dy), (x0 + t1 * dx, y0 + t1 * dy)


def clip_polyline(pts, w, h) -> list[list[tuple[float, float]]]:
    """Split a polyline into the pieces that lie inside the map rectangle."""
    pieces, cur = [], []
    for p, q in zip(pts, pts[1:]):
        seg = clip_segment(p, q, w, h)
        if seg is None:
            if len(cur) >= 2:
                pieces.append(cur)
            cur = []
            continue
        a, b = seg
        if cur and math.dist(cur[-1], a) < 1e-9:
            cur.append(b)
        else:
            if len(cur) >= 2:
                pieces.append(cur)
            cur = [a, b]
        if b != q:  # left the map inside this segment
            pieces.append(cur)
            cur = []
    if len(cur) >= 2:
        pieces.append(cur)
    return pieces


def land_runs(pts, is_land, step: float = 1.0) -> list[list[tuple[float, float]]]:
    """Split a projected polyline (densified every `step` km) into the runs whose points satisfy is_land."""
    runs, cur = [], []
    for k, (p, q) in enumerate(zip(pts, pts[1:])):
        n = max(1, math.ceil(math.dist(p, q) / step))
        for j in range(0 if k == 0 else 1, n + 1):
            t = j / n
            pt = (p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1]))
            if is_land(pt):
                cur.append(pt)
            else:
                if len(cur) >= 2:
                    runs.append(cur)
                cur = []
    if len(cur) >= 2:
        runs.append(cur)
    return runs


def join_lines(lines: list[list[tuple[float, float]]], tol: float = 0.5) -> list[list[tuple[float, float]]]:
    """Greedily join polylines whose ends meet (within `tol` km), reversing pieces as needed."""
    lines = [list(l) for l in lines]
    joined = True
    while joined:
        joined = False
        for a in range(len(lines)):
            for b in range(len(lines)):
                if a == b or not lines[a] or not lines[b]:
                    continue
                la, lb = lines[a], lines[b]
                for la2, lb2 in ((la, lb), (la, lb[::-1]), (la[::-1], lb), (la[::-1], lb[::-1])):
                    if math.dist(la2[-1], lb2[0]) <= tol:
                        lines[a] = la2 + lb2[1:]
                        lines[b] = []
                        joined = True
                        break
        lines = [l for l in lines if l]
    return lines


def hex_lattice(radius: float, step: float) -> list[tuple[float, float]]:
    """Offsets of a square lattice (spacing `step`) that fall inside a pointy-top hex."""
    half_w = SQRT3 / 2 * radius
    n = int(radius // step) + 1
    out = []
    for iy in range(-n, n + 1):
        for ix in range(-n, n + 1):
            x, y = (ix + 0.5) * step, (iy + 0.5) * step
            if abs(x) <= half_w and abs(y) <= radius - abs(x) / SQRT3:
                out.append((x, y))
    return out


def majority(values: list, centre) -> object:
    """Most common value; ties go to `centre` if it is among the tied, else to the first seen."""
    counts = Counter(values)
    top = max(counts.values())
    tied = [v for v in counts if counts[v] == top]
    return centre if centre in tied else tied[0]


def river_rank(total_km: float) -> int:
    for floor, rank in RIVER_RANKS:
        if total_km >= floor:
            return rank
    return RIVER_RANKS[-1][1]


def is_canal(name: str) -> bool:
    low = name.lower()
    return any(w in low for w in CANAL_WORDS)


def waterway_name(name: str) -> str | None:
    """Canonical waterway name from a TOP250NL waterloop name, or None for filtered local canals."""
    if not name:
        return None
    if name in TRUNK_GROUPS:
        return TRUNK_GROUPS[name]
    if name in KEEP_CANALS or not is_canal(name):
        return name
    return None


def orient_downstream(piece: list[tuple[float, float]], height, sea_dist) -> list[tuple[float, float]]:
    """Reverse a river piece so it runs source → mouth: towards the lower end, or, when both ends are within a
    metre of each other (the polders), towards the end nearer the sea. `height(pt)` is metres, `sea_dist(pt)` hexes."""
    h0, h1 = height(piece[0]), height(piece[-1])
    if abs(h0 - h1) >= 1.0:
        return piece if h0 > h1 else piece[::-1]
    return piece if sea_dist(piece[0]) >= sea_dist(piece[-1]) else piece[::-1]


def road_length_cells(lines_km: list[list[tuple[float, float]]], cell: float, step: float = 0.25) -> Counter:
    """Length (km) of the given map-km polylines per `cell`-km square, keyed (ix, iy)."""
    out: Counter = Counter()
    for ln in lines_km:
        for (x0, y0), (x1, y1) in zip(ln, ln[1:]):
            length = math.hypot(x1 - x0, y1 - y0)
            n = max(1, math.ceil(length / step))
            part = length / n
            for k in range(n):
                f = (k + 0.5) / n
                out[(int((x0 + (x1 - x0) * f) // cell), int((y0 + (y1 - y0) * f) // cell))] += part
    return out


def build() -> None:
    bounds = load_interim("pdok_boundaries")
    ne = load_interim("natural_earth")
    top = load_interim("pdok_top250")
    elevation = load_interim("pdok_ahn")
    ahn, etopo = elevation["ahn"], elevation["etopo"]

    provinces = sorted(bounds["provinces"], key=lambda p: p["name"])
    munis = sorted(bounds["municipalities"], key=lambda m: m["geoid"])

    # Projection: RD New, fitted to the provinces with a margin of sea and foreign land.
    rd = RDNew()
    pts = [rd(lon, lat) for p in provinces for ring in p["rings"] for lon, lat in ring]
    min_x, max_x = min(p[0] for p in pts), max(p[0] for p in pts)
    min_y, max_y = min(p[1] for p in pts), max(p[1] for p in pts)
    proj = MapProjection(min_x, max_y, MARGIN_KM)
    width = max_x - min_x + 2 * MARGIN_KM
    height = max_y - min_y + 2 * MARGIN_KM
    grid = HexGrid.covering(width, height, HEX_RADIUS_KM)
    print(f"    grid {grid.cols}×{grid.rows} = {grid.size} hexes of {HEX_RADIUS_KM:g} km")

    def shape(rings):
        return Shape([[proj(lon, lat) for lon, lat in r] for r in rings])

    prov_idx = ShapeIndex([shape(p["rings"]) for p in provinces], cell_km=20)
    muni_idx = ShapeIndex([shape(m["rings"]) for m in munis], cell_km=10)
    foreign_idx = ShapeIndex([shape(c["rings"]) for c in ne["countries"]], cell_km=50)
    lake_idx = ShapeIndex([shape(l["rings"]) for l in ne["lakes"]], cell_km=20)

    # --- elevation statistics per hex ------------------------------------------------------------
    use_ahn = ahn_usable(ahn)
    if not use_ahn:
        print("    WARNING: pdok_ahn 'ahn' samples are almost all exactly 0 m (the interim was decoded without "
              "undoing the TIFF floating-point predictor): relief comes from ETOPO1 only. Fix the source and rerun "
              "`pipeline process pdok_ahn`.")
    n_ahn = [0] * grid.size
    stats_ahn = [[0, 0.0, 0.0] for _ in range(grid.size)]
    max_ahn = [None] * grid.size
    if use_ahn:
        for lat, lon, alt in zip(ahn["lat"], ahn["lon"], ahn["alt"]):
            i = grid.cell_at(*proj(lon, lat))
            if i < 0:
                continue
            st = stats_ahn[i]
            st[0] += 1
            st[1] += alt
            st[2] += alt * alt
            if max_ahn[i] is None or alt > max_ahn[i]:
                max_ahn[i] = alt
        n_ahn = [st[0] for st in stats_ahn]
    stats_all = [[0, 0.0, 0.0] for _ in range(grid.size)]  # every ETOPO sample
    stats_land = [[0, 0.0, 0.0] for _ in range(grid.size)]  # ETOPO samples at or above LAND_MIN_ALT_M
    max_land = [None] * grid.size
    below_sea = [0] * grid.size  # ETOPO samples below 0 m ...
    below_sum = [0.0] * grid.size  # ... and their altitude sum
    for lat, lon, alt in zip(etopo["lat"], etopo["lon"], etopo["alt"]):
        i = grid.cell_at(*proj(lon, lat))
        if i < 0:
            continue
        if alt < 0:
            below_sea[i] += 1
            below_sum[i] += alt
        for st in (stats_all[i], stats_land[i]) if alt >= LAND_MIN_ALT_M else (stats_all[i],):
            st[0] += 1
            st[1] += alt
            st[2] += alt * alt
        if alt >= LAND_MIN_ALT_M and (max_land[i] is None or alt > max_land[i]):
            max_land[i] = alt

    def mean_std(st):
        n, s1, s2 = st
        if not n:
            return None, None
        m = s1 / n
        return m, math.sqrt(max(0.0, s2 / n - m * m))

    # --- ownership: a lattice of sample points per hex ------------------------------------------
    # About 40 points (COVER_STEP_KM apart) per hex. Each is lake, a province, foreign land or sea. A hex is land
    # when at least LAND_MIN_SHARE of its points are, so the Wadden islands and the delta's islands, which are
    # narrower than a hex, stay on the map; it belongs to the province (or to the foreign side) with most points.
    lattice = hex_lattice(HEX_RADIUS_KM, COVER_STEP_KM)
    owner = [WATER] * grid.size
    water = [OCEAN] * grid.size
    kinds_of: list[list] = [[] for _ in range(grid.size)]
    for i in range(grid.size):
        cx, cy = grid.center(*grid.col_row(i))
        kinds = kinds_of[i]
        for ox, oy in lattice:
            x, y = cx + ox, cy + oy
            if (s := prov_idx.locate(x, y)) >= 0:
                kinds.append(s)
            elif lake_idx.locate(x, y) >= 0:
                kinds.append("lake")
            elif foreign_idx.locate(x, y) >= 0:
                kinds.append(FOREIGN)
            else:
                kinds.append("sea")
        land = [k for k in kinds if not isinstance(k, str)]
        if len(land) >= LAND_MIN_SHARE * len(kinds):
            nl = [k for k in land if k >= 0]
            owner[i] = majority(nl, nl[0]) if nl and len(nl) >= len(land) - len(nl) else FOREIGN
            water[i] = LAND
        else:
            water[i] = LAKE if kinds.count("lake") > kinds.count("sea") else OCEAN
    # Rescue slim outer Wadden tips (northern Texel, Vlieland NE tip) and keep Marsdiep strait open between Den Helder & Texel.
    extend_geoid_set = {m["geoid"] for m in munis} & WADDEN_EXTEND_GEOID
    if extend_geoid_set:
        muni_geoid_at = [m["geoid"] for m in munis]
        for i in range(grid.size):
            if water[i] != LAND and len([k for k in kinds_of[i] if not isinstance(k, str) and k >= 0]) >= WADDEN_MIN_SHARE * len(kinds_of[i]):
                cx, cy = grid.center(*grid.col_row(i))
                g_hit = muni_idx.locate(cx, cy)
                # Try lattice hits if hex center itself falls on sand/water
                if g_hit < 0:
                    hits = [muni_idx.locate(cx + ox, cy + oy) for ox, oy in lattice]
                    g_hit = next((h for h in hits if h >= 0), -1)
                if g_hit >= 0 and muni_geoid_at[g_hit] in extend_geoid_set:
                    nl = [k for k in kinds_of[i] if not isinstance(k, str) and k >= 0]
                    owner[i] = majority(nl, nl[0])
                    water[i] = LAND
    texel_idx = next((idx for idx, m in enumerate(munis) if m["geoid"] == MARSDIEP_ISLAND), -1)
    if texel_idx >= 0:
        texel_cells = [
            i for i in range(grid.size)
            if owner[i] >= 0 and muni_idx.locate(*grid.center(*grid.col_row(i))) == texel_idx
        ]
        # Fallback: also include hexes where most municipal samples are Texel
        texel_set = set(texel_cells)
        for i in range(grid.size):
            if owner[i] >= 0 and i not in texel_set:
                cx, cy = grid.center(*grid.col_row(i))
                if sum(1 for ox, oy in lattice if muni_idx.locate(cx + ox, cy + oy) == texel_idx) > len(lattice) * 0.15:
                    texel_set.add(i)
        for i in list(texel_set):
            if any(owner[nb] >= 0 and nb not in texel_set for nb in grid.neighbours(i)):
                owner[i] = WATER
                water[i] = OCEAN
    print(f"    {sum(1 for o in owner if o >= 0)} Dutch and {sum(1 for o in owner if o == FOREIGN)} foreign land hexes")

    # Municipalities and the area-weighted mix for lenses use 7 points: the centre and six 60% of the way to the corners.
    offsets = [(0.0, 0.0)] + [
        (0.6 * HEX_RADIUS_KM * math.cos(math.radians(60 * k - 30)), 0.6 * HEX_RADIUS_KM * math.sin(math.radians(60 * k - 30)))
        for k in range(6)
    ]

    # --- municipalities for Dutch cells ------------------------------------------------------------
    county = [-1] * grid.size
    county_samples: list[list[int]] = [[] for _ in range(grid.size)]
    for i in range(grid.size):
        if owner[i] >= 0:
            cx, cy = grid.center(*grid.col_row(i))
            county_samples[i] = [muni_idx.locate(cx + dx, cy + dy) for dx, dy in offsets]
    # Hexes whose seven points all miss the municipality polygons (e.g. reclaimed slivers) borrow the most
    # common municipality of their same-province neighbours for the centre sample.
    borrowed = 0
    for i in range(grid.size):
        smp = county_samples[i]
        if smp and max(smp) < 0:
            nb = [k for j in grid.neighbours(i) if owner[j] == owner[i] for k in county_samples[j] if k >= 0]
            if nb:
                smp[0] = Counter(nb).most_common(1)[0][0]
                borrowed += 1
    # The hex's municipality must lie in its owner province (majority ownership can differ from the centre
    # point): the centre if it does, else the most common in-province sample, else any sample. county_samples keep
    # every point, so lenses still area-weight across province lines.
    county_state = [m["state_fips"] for m in munis]
    off_state = 0
    for i, smp in enumerate(county_samples):
        valid = [k for k in smp if k >= 0]
        if not valid:
            continue
        same = [k for k in valid if county_state[k] == provinces[owner[i]]["fips"]]
        pool = same or valid
        county[i] = smp[0] if smp[0] in pool else Counter(pool).most_common(1)[0][0]
        off_state += not same
    print(f"    {borrowed} Dutch hexes borrowed a neighbour's municipality; {off_state} have none in their own province")

    # --- elevation, water depth classes and relief ---------------------------------------------------
    elev = [0] * grid.size
    relief = [FLAT] * grid.size
    elev_max = [0] * grid.size  # highest land sample (m)
    no_elev = 0
    from_etopo = 0
    for i in range(grid.size):
        if water[i] == LAND:
            if n_ahn[i] >= 3:
                m, sd = mean_std(stats_ahn[i])
                top_alt = max_ahn[i]
            else:
                m, sd = mean_std(stats_land[i])
                top_alt = max_land[i]
                if m is None:
                    m, sd = mean_std(stats_all[i])
                    m = None if m is None else max(m, 0.0)
                from_etopo += owner[i] >= 0
            if m is None:
                no_elev += 1
                continue  # elev 0, flat
            elev[i] = round(m)
            relief[i] = classify_relief(m, sd)
            if top_alt is not None:
                elev_max[i] = max(0, round(top_alt))
        else:
            m, _ = mean_std(stats_all[i])
            if m is None:
                no_elev += 1  # filled from the neighbours below
                elev[i] = None
            elif water[i] != LAKE and below_sea[i]:
                elev[i] = round(below_sum[i] / below_sea[i])  # sea: mean depth of the samples under water
            else:
                elev[i] = min(round(m), 0)
    for i in range(grid.size):  # water hexes with no ETOPO sample: the mean of their water neighbours
        if elev[i] is None:
            nb = [elev[j] for j in grid.neighbours(i) if water[j] != LAND and elev[j] is not None]
            elev[i] = round(sum(nb) / len(nb)) if nb else 0
    for i in range(grid.size):
        if water[i] == OCEAN:
            near_land = any(water[j] == LAND for j in grid.neighbours(i))
            water[i] = COAST if near_land or elev[i] > COAST_DEPTH_M else OCEAN
    print(f"    {no_elev} hexes without elevation samples; {from_etopo} Dutch land hexes on ETOPO1 instead of AHN")

    # --- land cover from TOP250NL ----------------------------------------------------------------------
    terrein = top.get("terrein") or []
    groups = [TERRAIN_GROUP.get(t["type"], "other") for t in terrein]
    unknown = sorted({t["type"] for t in terrein if t["type"] not in TERRAIN_GROUP})
    if unknown:
        print(f"    note: TOP250NL terrain types counted as 'other': {unknown}")
    order = sorted(range(len(terrein)), key=lambda k: list(GROUP_ID).index(groups[k]) if groups[k] in GROUP_ID else 9)
    terrein_idx = ShapeIndex([shape(terrein[k]["rings"]) for k in order], cell_km=5)
    terrein_group = [groups[k] for k in order]
    road_lines = []
    for r in top.get("roads") or []:
        if r["kind"] not in NO_ROAD_KINDS:
            road_lines.extend(r["lines"])
    for r in top.get("rail") or []:
        road_lines.extend(r["lines"])
    road_km = road_length_cells([[proj(lon, lat) for lon, lat in ln] for ln in road_lines], BUILT_CELL_SIZE_KM)
    built_cells = {c for c, v in road_km.items() if v / BUILT_CELL_SIZE_KM ** 2 >= BUILT_CELL_KM}

    cover = [0] * grid.size
    pct = {k: [0] * grid.size for k in PCT_KEYS}
    no_cover = 0
    for i in range(grid.size):
        if owner[i] < 0:
            continue
        cx, cy = grid.center(*grid.col_row(i))
        counts: Counter = Counter()
        for (ox, oy), kind in zip(lattice, kinds_of[i]):
            if isinstance(kind, str) or kind < 0:
                continue  # sea, lake or foreign land
            x, y = cx + ox, cy + oy
            t = terrein_idx.locate(x, y)
            if t >= 0:
                counts[terrein_group[t]] += 1
            elif (int(x // BUILT_CELL_SIZE_KM), int(y // BUILT_CELL_SIZE_KM)) in built_cells:
                counts["built"] += 1
            else:
                counts["open"] += 1
        land_pts = sum(counts.values())
        cover[i] = dominant_cover(counts, land_pts)
        if not land_pts:
            no_cover += 1
            continue
        for key, v in cover_shares(counts, land_pts).items():
            pct[key][i] = v
    print(f"    {len(lattice)} land-cover points per hex; {no_cover} Dutch hexes without land points")

    # --- rivers -----------------------------------------------------------------------------------------
    def on_foreign(pt):
        c = grid.cell_at(*pt)
        return c >= 0 and owner[c] == FOREIGN

    # Distance to the sea in hexes (for the direction of rivers in the flat polders).
    sea = [i for i in range(grid.size) if water[i] in (OCEAN, COAST)]
    dist = {i: 0 for i in sea}
    queue = list(sea)
    for i in queue:
        for j in grid.neighbours(i):
            if j not in dist:
                dist[j] = dist[i] + 1
                queue.append(j)

    def height_at(pt):
        c = grid.cell_at(*pt)
        return elev[c] if c >= 0 else 0.0

    def sea_dist(pt):
        c = grid.cell_at(*pt)
        return dist.get(c, 10 ** 6) if c >= 0 else 10 ** 6

    by_name: dict[str, list] = {}
    for r in top.get("rivers") or []:
        rname = r.get("name") or ""
        if rname in WATERWAY_LAKES:
            continue
        wname = waterway_name(rname) if r.get("kind") == "waterloop" else None
        if wname:
            by_name.setdefault(wname, []).extend(
                [proj(lon, lat) for lon, lat in ln] for ln in r["lines"]
            )
    river_parts: dict[tuple, list] = {}
    for name, lines in by_name.items():
        parts = [p for ln in lines for p in clip_polyline(ln, width, height)]
        total = sum(math.dist(a, b) for p in parts for a, b in zip(p, p[1:]))
        if total >= RIVER_MIN_KM:
            river_parts[(name, river_rank(total))] = parts
    # Natural Earth rivers only where they run over foreign land (the Rhine in Germany): TOP250NL has the rest.
    for r in ne["rivers"]:
        if r["rank"] > NE_RIVER_MAX_RANK:
            continue
        line = [proj(lon, lat) for lon, lat in r["line"]]
        parts = [run for p in clip_polyline(line, width, height) for run in land_runs(p, on_foreign)]
        river_parts.setdefault((r["name"], r["rank"]), []).extend(parts)
    rivers = []
    for (name, rank), parts in river_parts.items():
        for piece in join_lines(parts):
            if sum(math.dist(a, b) for a, b in zip(piece, piece[1:])) < 1.0:
                continue  # a corner clipped down to nothing
            pts2 = simplify(orient_downstream(piece, height_at, sea_dist), SIMPLIFY_KM)
            if len(pts2) >= 2:
                rivers.append({"name": name, "rank": rank, "pts": [round(v, 2) for p in pts2 for v in p]})

    lakes = []
    for r in top.get("rivers") or []:
        rname = r.get("name") or ""
        is_randmeer = r.get("kind") == "meer, plas" and rname in RANDMEREN_LAKES
        is_trunk_poly = rname in WATERWAY_LAKES
        if not (is_randmeer or is_trunk_poly):
            continue
        rings = []
        for ring in r.get("lines") or []:
            pts = [proj(lon, lat) for lon, lat in ring]
            if len(pts) < 4:
                continue
            pts2 = simplify(pts, SIMPLIFY_KM * 0.7)
            if len(pts2) >= 4:
                rings.append([round(v, 2) for p in pts2 for v in p])
        if rings:
            lakes.append({"name": rname, "rings": rings})
    for cname, pts in WATERWAY_CONNECTORS:
        lakes.append({"name": cname, "rings": [[round(v, 2) for p in pts for v in p]]})

    cover_table = [{"id": 0, "key": "none", "name": "None", "rule": "Water, foreign land, or no Dutch land samples."}] + [
        {"id": cid, "key": key, "name": name, "color": color, "rule": rule}
        for cid, key, name, color, rule in COVER
    ]
    tables = {
        "water": WATER_TABLE,
        "relief": RELIEF_TABLE,
        "cover": cover_table,
        "notes": {"water": WATER_NOTE, "relief": RELIEF_NOTE, "cover": COVER_NOTE},
    }
    states_out = [{"fips": p["fips"], "abbr": p["abbr"], "name": p["name"], "name_nl": p.get("name_nl") or p["name"]} for p in provinces]
    write_web(
        "world.json",
        {
            "version": 2,
            "grid": grid.to_dict(),
            "width": round(width, 1),
            "height": round(height, 1),
            "margin": MARGIN_KM,
            "projection": proj.to_dict(),
            "owner": owner,
            "county": county,
            "elev": elev,
            "elev_max": elev_max,
            "water": water,
            "relief": relief,
            "cover": cover,
            "pct": pct,
            "tables": tables,
            "states": states_out,
            "counties": [{"geoid": m["geoid"], "name": m["name"]} for m in munis],
            "rivers": rivers,
            "lakes": lakes,
        },
    )
    save_interim(
        "_world",
        {
            "grid": grid.to_dict(),
            "projection": proj.to_dict(),
            "owner": owner,
            "county": county,
            "county_samples": county_samples,
            "states": [p["fips"] for p in provinces],
            "counties": [m["geoid"] for m in munis],
            "water": water,
            "cover": cover,
            "pct": pct,
        },
    )
