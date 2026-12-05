"""Districts: real Dutch industry specialisation (CBS 83582NED SBI 2008 employee jobs) as districts per city and
municipality.

Reads:
- `cbs_economy` (CBS table 83582NED, 2025 employee jobs by SBI 2008 section A–U per municipality & NL01).
  Where CBS suppresses a confidential municipality-section cell, disclosed siblings are summed and `suppressed` counts
  the withheld sections (`lower_bound` flags it); an all-withheld district is null (never 0). Single missing sections
  in aggregate groups (`B-E`, `O-Q`) are recovered identically to `profile.py` when all sibling sections are known.
- `nl_wonders`: 14 research universities (DUO WO study year 2025), used only when CBS suppresses a university city's
  Education (`P`) jobs so qualifying cities (`>= COLLEGE_SHARE` of residents enrolled) still earn `College town`.
"""

from __future__ import annotations

import json
from pathlib import Path

from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, load_interim_payload, write_web

REQUIRES = ["cbs_economy", "nl_wonders", "_world", "cities.json", "world.json"]
PRODUCES = ["districts.json"]

MIN_LQ = 1.25
MIN_JOBS = 500
MIN_SHARE = 0.01
SPECIALTY_LQ = 2.0
SPECIALTY_JOBS = 1000
SPECIALTY_SHARE = 0.005
MAX_PER_CITY = 5
TOP_INDUSTRIES = 8
ALL_OWN = [0]
BADGE_LQ = 3.0
BADGE_SHARE = 0.03
COLLEGE_SHARE = 0.15

SBI_TITLES = {
    "A": "Agriculture, forestry & fishing",
    "B": "Mining & quarrying",
    "C": "Manufacturing",
    "D": "Electricity & gas supply",
    "E": "Water supply & waste management",
    "F": "Construction",
    "G": "Wholesale & retail trade",
    "H": "Transportation & storage",
    "I": "Accommodation & food services",
    "J": "Information & communication",
    "K": "Financial & insurance activities",
    "L": "Real estate activities",
    "M": "Specialist business services & R&D",
    "N": "Renting & other business support",
    "O": "Public administration & government",
    "P": "Education",
    "Q": "Human health & social work",
    "R": "Culture, sports & recreation",
    "S": "Other service activities",
}

SECTIONS_GROUP_SUMS = [
    ("300002", ("B", "C", "D", "E")),
    ("300012", ("O", "P", "Q")),
]

# Seat of government / provincial capitals in the Netherlands (names matching cities.json)
PROVINCIAL_CAPITALS = {
    ("Amsterdam", "NH"), ("Den Haag", "ZH"), ("Utrecht", "UT"), ("Groningen", "GR"),
    ("Arnhem", "GE"), ("Haarlem", "NH"), ("'s-Hertogenbosch", "NB"), ("Zwolle", "OV"),
    ("Leeuwarden", "FR"), ("Maastricht", "LI"), ("Lelystad", "FL"), ("Middelburg", "ZE"), ("Assen", "DR"),
}

RULE_TEXT = (
    f"A district appears when the jobs in its SBI 2008 industries have a location quotient (the city's share of jobs in "
    f"them divided by the national share) of at least {MIN_LQ:g} and number at least {MIN_JOBS:,} or "
    f"{MIN_SHARE:.0%} of the city's employee jobs, or when one of its sections has an LQ of at least {SPECIALTY_LQ:g} "
    f"with at least {SPECIALTY_JOBS:,} jobs or {SPECIALTY_SHARE:.1%} of jobs (and at least {MIN_JOBS:,}). Districts are "
    f"ranked by excess jobs above the national norm (jobs − jobs ÷ LQ), up to {MAX_PER_CITY} per city. Harbor also "
    f"requires a city hex on or next to water or a mapped river. Cells withheld by CBS for confidentiality are left out "
    f"(making multi-sector sums lower bounds). The city type is named after the strongest district (or an extreme one at "
    f"LQ ≥ {BADGE_LQ:g} and ≥ {BADGE_SHARE:.0%}), with 'Capital city' for Amsterdam and 'Seat of government' for The "
    f"Hague and provincial capitals. When Education jobs are withheld and DUO university enrollment reaches "
    f"{COLLEGE_SHARE:.0%} of residents, the city type is 'College town'."
)


def _d(id: str, name: str, color: str, naics: list[str], own: list[int], sub: dict, badge: tuple, labels: dict,
       description: str, caveat: str | None = None) -> dict:
    return {
        "id": id, "name": name, "icon": "d-" + id.replace("_", "-"), "color": color, "naics": naics, "own": own,
        "sub": sub, "badge": {"id": badge[0], "label": badge[1], "labels": labels},
        "description": description, "caveat": caveat,
    }


CATALOG = [
    _d("campus", "Campus", "#4a7bd0", ["J", "M", "P"], ALL_OWN,
       {"J": "Information & ICT", "M": "Specialist business & R&D", "P": "Education"},
       ("scientific", "Knowledge city"),
       {"J": "Tech city", "M": "Research city", "P": "College town"},
       "Knowledge and technology: information & ICT, specialist R&D and consultancy, and education."),
    _d("commercial_hub", "Commercial hub", "#d0a23a", ["K", "L", "N"], ALL_OWN,
       {"K": "Finance & insurance", "L": "Real estate", "N": "Business support"},
       ("commercial", "Finance city"),
       {"K": "Finance capital", "L": "Property hub", "N": "Business hub"},
       "Finance, real estate and corporate support services."),
    _d("industrial_zone", "Industrial zone", "#c2643a", ["C", "B", "F"], ALL_OWN,
       {"C": "Manufacturing", "B": "Mining & quarrying", "F": "Construction"},
       ("industrial", "Factory town"),
       {"C": "Factory town", "B": "Resource town", "F": "Builder town"},
       "Industry and construction: manufacturing, mining & energy extraction, and building trades."),
    _d("harbor", "Harbor", "#2f8fb0", ["H"], ALL_OWN,
       {"H": "Transport & logistics"},
       ("maritime", "Port city"),
       {"H": "Port & logistics"},
       "Transportation, shipping and storage (SBI section H: ports, inland barging, logistics and warehousing).",
       "Only for cities with a hex on or next to water or a mapped river."),
    _d("theater_square", "Theater square", "#a15bc4", ["R"], ALL_OWN,
       {"R": "Culture, sports & recreation"},
       ("cultural", "Arts city"),
       {"R": "Arts city"},
       "Culture, performing arts, museums, sports clubs and recreation."),
    _d("entertainment_complex", "Entertainment complex", "#d0508a", ["I"], ALL_OWN,
       {"I": "Accommodation & food"},
       ("entertainment", "Resort city"),
       {"I": "Hospitality city"},
       "Hospitality: hotels, restaurants, cafés and visitor accommodation."),
    _d("government_plaza", "Government plaza", "#8a9a5b", ["O"], ALL_OWN,
       {"O": "Public administration"},
       ("governmental", "Government town"),
       {"O": "Government town"},
       "Public administration, ministries, courts and municipal civil service (SBI section O).",
       "National security uniformed personnel are grouped under SBI O."),
    _d("aqueduct", "Aqueduct & grid", "#3aa0a0", ["D", "E"], ALL_OWN,
       {"D": "Electricity & gas", "E": "Water & waste"},
       ("utility", "Utility town"),
       {"D": "Power town", "E": "Waterworks town"},
       "Utilities: electricity and gas supply, water works and waste management."),
]
BY_ID = {d["id"]: d for d in CATALOG}
IDS = [d["id"] for d in CATALOG]


def _extract_sbi_matrix(econ: dict) -> dict[str, dict[str, float | None]]:
    """Convert raw CBS 83582NED topic codes in econ['jobs'] into {region: {'TOTAL': n, 'A': n, ...}} in exact jobs."""
    raw = econ.get("jobs") or {}
    code_to_sec = econ.get("jobs_sbi_sections") or {}
    sec_to_code = {sec: code for code, sec in code_to_sec.items()}
    total_key = econ.get("sbi_total_key") or "T001081"
    out = {}
    for region, rec in raw.items():
        if not isinstance(rec, dict):
            continue
        row = {"TOTAL": rec.get(total_key)}
        for sec, code in sec_to_code.items():
            row[sec] = rec.get(code)
        for agg_key, members in SECTIONS_GROUP_SUMS:
            agg = rec.get(agg_key)
            if agg is None:
                continue
            missing = [m for m in members if row.get(m) is None]
            if len(missing) == 1:
                known = sum(row[m] or 0 for m in members if m != missing[0])
                row[missing[0]] = max(0, round(agg - known))
        out[region] = row
    return out


class Metrics:
    """Adds up CBS municipal employee jobs by SBI section (values per municipality or city)."""

    def __init__(self, matrix: dict[str, dict[str, float | None]], nat_code: str = "NL01"):
        self.m = matrix
        self.nat = matrix.get(nat_code) or {}
        self.us_emp = self.nat.get("TOTAL") or 0

    def total(self, geoids: list[str]) -> dict:
        emp = 0
        known = 0
        for g in geoids:
            v = (self.m.get(g) or {}).get("TOTAL")
            if v is not None:
                emp += v
                known += 1
        return {"emp": round(emp) if known else None, "known": known}

    def industry(self, codes: list[str], own: list[int], geoids: list[str]) -> dict:
        emp = 0
        suppressed = 0
        disclosed = 0
        for g in geoids:
            rec = self.m.get(g) or {}
            sup = False
            for c in codes:
                v = rec.get(c)
                if v is None:
                    sup = True
                else:
                    emp += v
            if sup:
                suppressed += 1
            else:
                disclosed += 1
        if disclosed == 0 and suppressed > 0 and emp == 0:
            return {"emp": None, "suppressed": suppressed}
        return {"emp": round(emp), "suppressed": suppressed}

    def us(self, codes: list[str], own: list[int]) -> int:
        return round(sum(self.nat.get(c) or 0 for c in codes))


def _r(x, nd=3):
    return None if x is None else round(x, nd)


def lq(emp, total, us_emp, us_total):
    if emp is None or not total or not us_emp or not us_total:
        return None
    return (emp / total) / (us_emp / us_total)


def excess(emp, q) -> float:
    return emp * (1 - 1 / q) if emp and q and q > 1 else 0.0


def evaluate(m: Metrics, geoids: list[str], total: int | None, wet: bool = True) -> list[dict]:
    out = []
    if not total:
        return out
    for d in CATALOG:
        if d["id"] == "harbor" and not wet:
            continue
        v = m.industry(d["naics"], d["own"], geoids)
        if v["emp"] is None or v["emp"] <= 0:
            continue
        dlq = lq(v["emp"], total, m.us(d["naics"], d["own"]), m.us_emp)
        share = v["emp"] / total
        broad = dlq is not None and dlq >= MIN_LQ and (v["emp"] >= MIN_JOBS or share >= MIN_SHARE)
        subs = []
        for code in d["sub"]:
            s = m.industry([code], d["own"], geoids)
            if s["emp"] is None or s["emp"] < MIN_JOBS:
                continue
            slq = lq(s["emp"], total, m.us([code], d["own"]), m.us_emp)
            if slq is not None and slq > 1:
                subs.append((code, slq, s["emp"], excess(s["emp"], slq), s["suppressed"] > 0))
        special = [x for x in subs if x[1] >= SPECIALTY_LQ
                   and (x[2] >= SPECIALTY_JOBS or x[2] >= SPECIALTY_SHARE * total)]
        best_sub = max(special or subs, key=lambda x: x[3], default=None)
        specialty = bool(special)
        if not (broad or specialty):
            continue
        strength = max(excess(v["emp"], dlq) if broad else 0, best_sub[3] if specialty else 0)
        out.append({
            "id": d["id"], "lq": _r(dlq, 2), "emp": v["emp"], "share": _r(share, 4),
            "avg_pay": None,
            "sub": best_sub[0] if best_sub else None, "sub_lq": _r(best_sub[1], 2) if best_sub else None,
            "sub_emp": best_sub[2] if best_sub else None,
            "sub_lower_bound": bool(best_sub[4]) if best_sub else None,
            "via": "broad" if broad else "specialty", "strength": round(strength),
            "suppressed": v["suppressed"], "lower_bound": v["suppressed"] > 0,
        })
    out.sort(key=lambda r: -r["strength"])
    return out[:MAX_PER_CITY]


def badge_district(dists: list[dict]) -> dict | None:
    if not dists:
        return None
    extreme = [d for d in dists if d["lq"] is not None and d["lq"] >= BADGE_LQ and (d["share"] or 0) >= BADGE_SHARE]
    return max(extreme, key=lambda d: d["strength"]) if extreme else dists[0]


def college_badge(univs: list[tuple[str, int]], pop, campus_withheld: bool) -> dict | None:
    if not campus_withheld or not univs or not pop:
        return None
    enrolled = sum(e for _, e in univs)
    if enrolled < COLLEGE_SHARE * pop:
        return None
    names = ", ".join(n for n, _ in sorted(univs, key=lambda t: -t[1])[:2])
    return {"id": "scientific", "label": "College town", "district": "campus", "basis": "duo", "withheld": True,
            "text": f"{names}: DUO research university enrollment equal to {enrolled / pop:.0%} of residents. "
                    f"CBS withholds part of the education jobs here."}


def holds_state_capital(city: dict) -> bool:
    name = city.get("name") or ""
    states = set(city.get("states") or ([city["state"]] if city.get("state") else []))
    return any(cap == name and abbr in states for cap, abbr in PROVINCIAL_CAPITALS)


def badge_for(best: dict | None, capital: bool = False, state_capital: bool = False) -> dict | None:
    if not best:
        return None
    d = BY_ID[best["id"]]
    sub = best["sub"]
    use_sub = sub is not None and best["sub_lq"] is not None and best["sub_lq"] >= SPECIALTY_LQ
    label = d["badge"]["labels"].get(sub, d["badge"]["label"]) if use_sub else d["badge"]["label"]
    if capital and d["id"] == "government_plaza":
        label = "Capital city"
    elif d["id"] == "government_plaza" and state_capital:
        label = "Seat of government"
    if use_sub:
        ge = "≥" if best.get("sub_lower_bound") else ""
        text = f"{d['sub'][sub]}: {ge}{best['sub_lq']:.1f}× the national share of jobs"
    else:
        ge = "≥" if best.get("lower_bound") else ""
        text = f"{d['name']}: {ge}{best['lq']:.1f}× the national share of jobs"
    return {"id": d["badge"]["id"], "label": label, "district": d["id"], "text": text, "basis": "cbs_economy"}


def wet_cities(cities: list[dict], world_i: dict, world: dict) -> set[str]:
    grid = HexGrid(**world_i["grid"])
    water = world_i["water"]
    river_cells = set()
    for r in world.get("rivers") or []:
        pts = r.get("pts") or []
        for i in range(0, len(pts) - 2, 2):
            x0, y0, x1, y1 = pts[i], pts[i + 1], pts[i + 2], pts[i + 3]
            n = max(1, int(((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5 / 4))
            for k in range(n + 1):
                c = grid.cell_at(x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n)
                if c is not None and 0 <= c < len(water):
                    river_cells.add(c)
    out = set()
    for c in cities:
        cells = c.get("footprint") or ([c["cell"]] if c.get("cell") is not None else [])
        for cell in cells:
            if cell in river_cells or any(water[n] > 0 for n in [cell, *grid.neighbours(cell)]):
                out.add(c["id"])
                break
    return out


def build() -> None:
    econ_p = load_interim_payload("cbs_economy")
    econ = econ_p["data"]
    nl_w = load_interim("nl_wonders")
    world_i = load_interim("_world")
    cities = json.loads((WEB_DATA / "cities.json").read_text())
    world = json.loads((WEB_DATA / "world.json").read_text())

    matrix = _extract_sbi_matrix(econ)
    m = Metrics(matrix, "NL01")
    wet = wet_cities(cities, world_i, world)

    r1: dict[str, list[tuple[str, int]]] = {}
    for u in nl_w.get("universities") or []:
        if u.get("municipality") and u.get("enrollment"):
            r1.setdefault(u["municipality"], []).append((u.get("short") or u["name"], u["enrollment"]))

    campus = BY_ID["campus"]
    industries = {sec: {"title": title, "us_emp": m.us([sec], ALL_OWN)} for sec, title in SBI_TITLES.items()}

    out_cities: dict[str, dict | None] = {}
    for c in cities:
        geoids = c.get("counties") or [c["id"]]
        tot = m.total(geoids)
        if tot["emp"] is None:
            out_cities[c["id"]] = None
            continue
        total = tot["emp"]
        top = []
        for sec in SBI_TITLES:
            v = m.industry([sec], ALL_OWN, geoids)
            if v["emp"] is None or v["emp"] < MIN_JOBS:
                continue
            ilq = lq(v["emp"], total, industries[sec]["us_emp"], m.us_emp)
            if ilq is None:
                continue
            top.append({
                "naics": sec, "emp": v["emp"], "lq": _r(ilq, 2),
                "avg_pay": None, "oty_pct": None,
                "suppressed": v["suppressed"], "lower_bound": v["suppressed"] > 0,
            })
        top.sort(key=lambda r: -r["lq"])
        dists = evaluate(m, geoids, total, c["id"] in wet)
        withheld = (not any(d["id"] == "campus" for d in dists)
                    and m.industry(campus["naics"], campus["own"], geoids)["suppressed"] > 0)
        badge = (college_badge(r1.get(c["id"], []), c.get("population"), withheld)
                 or badge_for(badge_district(dists), bool(c.get("capital")), holds_state_capital(c)))
        out_cities[c["id"]] = {
            "emp": total, "avg_pay": None,
            "counties": [tot["known"], len(geoids)],
            "top": top[:TOP_INDUSTRIES],
            "districts": dists,
            "badge": badge,
        }

    out_counties = {}
    for g in sorted(world_i["counties"]):
        tot = m.total([g])
        if tot["emp"] is None:
            continue
        dists = evaluate(m, [g], tot["emp"], True)
        out_counties[g] = {"emp": tot["emp"], "districts": [[d["id"], d["lq"], d["emp"]] for d in dists]}

    year = econ.get("jobs_year") or 2025
    doc = {
        "version": 1,
        "vintage": f"CBS 83582NED SBI 2008 employee jobs ({year})",
        "year": year,
        "sources": ["cbs_economy", "nl_wonders"],
        "rule": {
            "min_lq": MIN_LQ, "min_jobs": MIN_JOBS, "min_share": MIN_SHARE,
            "specialty_lq": SPECIALTY_LQ, "specialty_jobs": SPECIALTY_JOBS, "specialty_share": SPECIALTY_SHARE,
            "max_per_city": MAX_PER_CITY, "harbor_needs_water": True,
            "badge_lq": BADGE_LQ, "badge_share": BADGE_SHARE, "college_share": COLLEGE_SHARE,
            "text": RULE_TEXT,
            "county_note": "Municipal districts use the same rule without the Harbor water test.",
        },
        "catalog": CATALOG,
        "industries": industries,
        "national": {"emp": m.us_emp, "avg_pay": None},
        "cities": out_cities,
        "counties": out_counties,
    }
    write_web("districts.json", doc)
    badges = sum(1 for v in out_cities.values() if v and v.get("badge"))
    print(f"    {len(out_cities)} cities ({badges} with badge), {len(out_counties)} municipalities")


# ---------------------------------------------------------------------------------------------- check


def check(web_dir: Path) -> list[tuple[str, str]]:
    web_dir = Path(web_dir)
    p = web_dir / "districts.json"
    if not p.exists():
        return [("NOTE", "districts.json: missing (optional, skipped)")]
    out: list[tuple[str, str]] = []
    bad = lambda m: out.append(("FAIL", f"districts.json: {m}"))  # noqa: E731
    try:
        doc = json.loads(p.read_text())
    except ValueError as exc:
        return [("FAIL", f"districts.json: invalid JSON ({exc})")]
    if not isinstance(doc, dict):
        return [("FAIL", "districts.json: top level is not an object")]
    for k in ("version", "vintage", "year", "sources", "rule", "catalog", "industries", "national", "cities", "counties"):
        if k not in doc:
            bad(f"missing key {k!r}")
    if out:
        return out
    sp = web_dir / "sources.json"
    if sp.exists() and isinstance(doc["sources"], list):
        try:
            known = {x.get("id") for x in json.loads(sp.read_text()) if isinstance(x, dict)}
        except (ValueError, AttributeError):
            known = None
        if known is not None and set(doc["sources"]) - known:
            out.append(("WARN", f"districts.json: sources missing from sources.json: {sorted(set(doc['sources']) - known)}"))
    if doc["version"] != 1:
        bad(f"version {doc['version']!r} != 1")
    if not isinstance(doc["sources"], list) or not doc["sources"]:
        bad("sources must be a non-empty list")
    if not isinstance(doc["rule"], dict) or not isinstance(doc["rule"].get("text"), str):
        bad("rule.text missing")
    cat = doc["catalog"]
    ids = [d.get("id") for d in cat] if isinstance(cat, list) else []
    if ids != IDS:
        bad(f"catalog ids {ids} != {IDS}")
    for d in cat if isinstance(cat, list) else []:
        for k in ("name", "icon", "color", "naics", "own", "sub", "badge", "description"):
            if k not in d:
                bad(f"catalog {d.get('id')}: missing {k!r}")
    industries = doc["industries"] if isinstance(doc["industries"], dict) else {}
    cities_path = web_dir / "cities.json"
    city_ids = None
    if cities_path.exists():
        try:
            city_ids = {c.get("id") for c in json.loads(cities_path.read_text()) if isinstance(c, dict)}
        except (ValueError, TypeError, AttributeError):
            city_ids = None
    cities = doc["cities"] if isinstance(doc["cities"], dict) else {}
    if city_ids is not None:
        missing = city_ids - set(cities)
        extra = set(cities) - city_ids
        if missing:
            bad(f"{len(missing)} cities.json ids missing, e.g. {sorted(missing)[:3]}")
        if extra:
            bad(f"{len(extra)} ids not in cities.json, e.g. {sorted(extra)[:3]}")
    n_null = n_badge = n_lower = 0
    counts = {i: 0 for i in IDS}
    for cid, row in cities.items():
        if row is None:
            n_null += 1
            continue
        if not isinstance(row.get("emp"), (int, float)) or row["emp"] <= 0:
            bad(f"city {cid}: emp must be a positive number")
        dl = row.get("districts")
        if not isinstance(dl, list) or len(dl) > MAX_PER_CITY:
            bad(f"city {cid}: districts must be a list of at most {MAX_PER_CITY}")
            continue
        for d in dl:
            if d.get("id") not in counts:
                bad(f"city {cid}: unknown district {d.get('id')!r}")
                continue
            counts[d["id"]] += 1
            if d.get("emp") is None or d["emp"] <= 0:
                bad(f"city {cid}: district {d['id']} without jobs")
            if d.get("lower_bound") != (d.get("suppressed", 0) > 0):
                bad(f"city {cid}: district {d['id']} lower_bound disagrees with suppressed")
            if d.get("lower_bound"):
                n_lower += 1
        for t in row.get("top") or []:
            if t.get("naics") not in industries:
                bad(f"city {cid}: top industry {t.get('naics')!r} not in industries")
        b = row.get("badge")
        if b is not None:
            n_badge += 1
            if b.get("basis") in ("ipeds", "duo"):
                if b.get("withheld") is not True or b.get("district") != "campus":
                    bad(f"city {cid}: a university badge must be a withheld Campus")
            elif not dl or b.get("district") not in {d.get("id") for d in dl}:
                bad(f"city {cid}: badge does not name one of its districts")
        elif dl:
            bad(f"city {cid}: districts but no badge")
    if any(lv == "FAIL" for lv, _ in out):
        return out
    out.append(("PASS", f"districts.json: {len(cities)} cities ({n_null} without CBS jobs data), {n_badge} with a city "
                        f"type, {len(doc['counties'])} municipalities"))
    out.append(("NOTE", "districts.json: cities per district: " + ", ".join(f"{k} {v}" for k, v in counts.items())))
    return out
