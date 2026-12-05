"""disasters.json – Dutch earthquakes (M ≥ 1.0 since 2000) from KNMI's seismic catalog (`knmi_hazards`).

Maps KNMI domestic earthquakes (`foreign is None`: induced Groningen/northern gas & salt extraction earthquakes and
tectonic southern Roer Valley Graben earthquakes) onto Dutch municipalities (`pdok_boundaries`) and provinces, with
annual timelines, strongest events and most recent events.
"""

from __future__ import annotations

import json
from pathlib import Path

from ..core.geo import MapProjection, Shape, ShapeIndex
from ..core.hexgrid import HexGrid
from ..core.store import load_interim, load_interim_payload, write_web

REQUIRES = ["_world", "pdok_boundaries", "knmi_hazards"]
PRODUCES = ["disasters.json"]

QUAKE_TYPES = [
    {"id": "induced", "name": "Induced (gas & subsurface extraction)"},
    {"id": "tectonic", "name": "Tectonic (natural fault slip)"},
]
RECENT_COUNT = 30
STRONGEST_COUNT = 15

RULE_TEXT = (
    "Earthquakes in the Netherlands of local magnitude ≥ 1.0 since 2000 (KNMI FDSNWS seismic catalog, foreign events "
    "excluded). Assigned to municipalities by epicentre polygon containment (`pdok_boundaries`). Zero means no recorded "
    "event M ≥ 1.0 within the municipality since 2000."
)


def locate_quakes(world: dict, bounds: dict, quakes: list[dict]) -> list[dict]:
    """Attach municipality geoid/name, province abbr, map x/y and hex cell to each Dutch earthquake."""
    proj = MapProjection(**world["projection"])
    grid = HexGrid(**world["grid"])
    munis = sorted(bounds["municipalities"], key=lambda m: m["geoid"])
    shapes = [Shape([[proj(lon, lat) for lon, lat in r] for r in m["rings"]]) for m in munis]
    idx = ShapeIndex(shapes, cell_km=10)

    out = []
    for q in quakes:
        if q.get("foreign") is not None:
            continue
        x, y = proj(q["lon"], q["lat"])
        cell = grid.cell_at(x, y)
        k = idx.locate(x, y)
        m = munis[k] if k >= 0 else None
        out.append({
            **q,
            "municipality": m["geoid"] if m else None,
            "municipality_name": m["name"] if m else None,
            "province": m["state_abbr"] if m else None,
            "x": round(x, 1),
            "y": round(y, 1),
            "cell": cell if 0 <= cell < grid.size else None,
        })
    return out


def build() -> None:
    world = load_interim("_world")
    bounds = load_interim("pdok_boundaries")
    knmi_p = load_interim_payload("knmi_hazards")
    knmi = knmi_p["data"]
    geoids = world["counties"]

    located = locate_quakes(world, bounds, knmi.get("earthquakes") or [])

    per = {g: {"total": 0, "induced": 0, "tectonic": 0, "max_mag": None, "last_date": None} for g in geoids}
    states: dict[str, dict] = {}
    by_year: dict[int, dict] = {}

    for q in located:
        kind = "induced" if q.get("kind") == "induced" else "tectonic"
        mag = q.get("magnitude")
        dt = q.get("date")
        yr = int(dt[:4]) if dt else None

        g = q.get("municipality")
        if g in per:
            rec = per[g]
            rec["total"] += 1
            rec[kind] += 1
            if mag is not None and (rec["max_mag"] is None or mag > rec["max_mag"]):
                rec["max_mag"] = round(mag, 2)
            if dt and (rec["last_date"] is None or dt > rec["last_date"]):
                rec["last_date"] = dt

        st = q.get("province")
        if st:
            s = states.setdefault(st, {"total": 0, "induced": 0, "tectonic": 0, "max_mag": None, "last_date": None})
            s["total"] += 1
            s[kind] += 1
            if mag is not None and (s["max_mag"] is None or mag > s["max_mag"]):
                s["max_mag"] = round(mag, 2)
            if dt and (s["last_date"] is None or dt > s["last_date"]):
                s["last_date"] = dt

        if yr is not None:
            yrec = by_year.setdefault(yr, {"year": yr, "total": 0, "induced": 0, "tectonic": 0, "max_mag": None})
            yrec["total"] += 1
            yrec[kind] += 1
            if mag is not None and (yrec["max_mag"] is None or mag > yrec["max_mag"]):
                yrec["max_mag"] = round(mag, 2)

    cols = ["geoid", "total", "induced", "tectonic", "max_mag", "last_date"]
    rows = [[g, *(per[g][c] for c in cols[1:])] for g in geoids]

    y0 = min(by_year) if by_year else 2000
    y1 = max(by_year) if by_year else 2026
    timeline = [
        by_year.get(y, {"year": y, "total": 0, "induced": 0, "tectonic": 0, "max_mag": None})
        for y in range(y0, y1 + 1)
    ]

    newest = sorted(located, key=lambda q: (q.get("date") or "", q.get("magnitude") or 0), reverse=True)
    strongest = sorted(located, key=lambda q: (q.get("magnitude") or 0, q.get("date") or ""), reverse=True)

    mags = [q["magnitude"] for q in located if q.get("magnitude") is not None]
    doc = {
        "version": 1,
        "vintage": knmi_p.get("vintage") or "KNMI seismic catalog (2000–2026)",
        "sources": ["knmi_hazards"],
        "rule": RULE_TEXT,
        "window": [y0, y1],
        "types": QUAKE_TYPES,
        "national": {
            "total": len(located),
            "induced": sum(1 for q in located if q.get("kind") == "induced"),
            "tectonic": sum(1 for q in located if q.get("kind") != "induced"),
            "max_mag": round(max(mags), 2) if mags else None,
            "municipalities_hit": sum(1 for r in rows if r[1] > 0),
        },
        "municipalities": {"columns": cols, "rows": rows},
        "states": dict(sorted(states.items())),
        "by_year": timeline,
        "recent": newest[:RECENT_COUNT],
        "strongest": strongest[:STRONGEST_COUNT],
    }
    write_web("disasters.json", doc)
    top = max(rows, key=lambda r: r[1])
    print(f"    {len(located)} Dutch earthquakes ({doc['national']['induced']} induced, {doc['national']['tectonic']} tectonic); "
          f"{doc['national']['municipalities_hit']} of {len(rows)} municipalities hit (most: {top[0]} with {top[1]})")


# ---------------------------------------------------------------- check


def check(web_dir) -> list[tuple[str, str]]:
    web_dir = Path(web_dir)
    path = web_dir / "disasters.json"
    if not path.exists():
        return [("NOTE", "disasters.json not built (optional)")]
    out = []
    fail = lambda m: out.append(("FAIL", f"disasters.json: {m}"))
    doc = json.loads(path.read_text())
    for k in ("version", "vintage", "sources", "types", "national", "municipalities", "states", "by_year", "recent", "strongest"):
        if k not in doc:
            fail(f"missing key {k!r}")
    if any(lv == "FAIL" for lv, _ in out):
        return out

    muni = doc["municipalities"]
    cols, rows = muni.get("columns"), muni.get("rows")
    if cols != ["geoid", "total", "induced", "tectonic", "max_mag", "last_date"]:
        fail(f"municipalities.columns {cols} unexpected")
    elif not isinstance(rows, list):
        fail("municipalities.rows missing")
    else:
        bad = [r[0] for r in rows if len(r) != len(cols) or not all(isinstance(v, int) and v >= 0 for v in r[1:4])
               or r[2] + r[3] != r[1]]
        if bad:
            fail(f"{len(bad)} municipality rows malformed (e.g. {bad[:3]})")

    nat = doc["national"]
    by_year = doc["by_year"]
    if sum(y.get("total", 0) for y in by_year) != nat.get("total"):
        fail("by_year totals do not sum to national.total")
    for st, v in (doc.get("states") or {}).items():
        if (v.get("induced", 0) + v.get("tectonic", 0)) != v.get("total"):
            fail(f"states.{st}: induced + tectonic != total")
            break
    size = path.stat().st_size
    if not out:
        out.append(("PASS", f"disasters.json: {nat['total']} Dutch earthquakes ({nat['induced']} induced, "
                            f"{nat['tectonic']} tectonic), {nat['municipalities_hit']} municipalities hit, {size / 1e3:.0f} kB"))
    return out
