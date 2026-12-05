"""Citizens: each city's mix of people for City View's figure rows, from CBS StatLine tables (`cbs_regional`).

Five rows per city (`cities.json`, 56 municipalities >= 75k residents) and nationally (`NL01`):
- `workforce`: Employed labour force by ISCO/BRC occupation class (CBS 86277NED, 2025; municipal totals rounded to 1,000).
- `age`: Residents by age bracket on 1 January (CBS 70072ned, 2026).
- `commute`: Work-related travel trips by mode from CBS ODiN mobility survey (CBS 84710NED, 2025), published at provincial
  and national level only (`scope: "province"`; small modes suppressed by CBS in smaller provinces are pooled into `other`).
- `education`: Residents aged 15–74 by highest attained education (CBS 85525NED, 2025).
- `nativity`: Residents by CBS origin group on 1 January (`Nederland`, `Europa exclusief Nederland`, `Buiten Europa`,
  CBS 70072ned, 2026).

Icon counts (`figures`) use largest-remainder rounding (`largest_remainder`) so each row's icons sum exactly.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from ..core.paths import WEB_DATA
from ..core.store import load_interim, load_interim_payload, write_web

REQUIRES = ["cbs_regional", "pdok_boundaries", "cities.json"]
PRODUCES = ["citizens.json"]

FIGURES = {"workforce": 20, "age": 10, "commute": 10}
SPECIALIST_HIGH = 1.5
SPECIALIST_LOW = 0.67
MIN_SHARE = 0.01
MAX_HIGH, MAX_LOW = 4, 2


def _g(key: str, label: str, icon: str, lines: str) -> dict:
    return {"key": key, "label": label, "icon": icon, "lines": lines}


GROUPS = {
    "workforce": [
        _g("executive", "Managers", "c-executive", "86277NED A000209"),
        _g("engineer", "Technical & ICT", "c-engineer", "86277NED A053019"),
        _g("scholar", "Pedagogical, public admin & legal", "c-scholar", "86277NED A000161 + A000228"),
        _g("healer", "Health & care", "c-healer", "86277NED A000287"),
        _g("service", "Service workers", "c-service", "86277NED A000305"),
        _g("clerk", "Commercial, finance & admin", "c-clerk", "86277NED A000182 + A000192"),
        _g("farmer", "Creative, agricultural & other", "c-farmer", "86277NED A053020"),
        _g("maker", "Transport & logistics", "c-maker", "86277NED A000316"),
    ],
    "age": [
        _g("child", "Under 15", "c-child", "70072ned k_0Tot15Jaar_4"),
        _g("young", "Ages 15–44", "c-young", "70072ned k_15Tot25Jaar_5 + k_25Tot45Jaar_6"),
        _g("midlife", "Ages 45–64", "c-midlife", "70072ned k_45Tot65Jaar_7"),
        _g("elder", "Aged 65 and over", "c-elder", "70072ned k_65Tot80Jaar_8 + k_80JaarOfOuder_9"),
    ],
    "commute": [
        _g("car", "Car (driver)", "c-car", "84710NED A048583 (province)"),
        _g("carpool", "Car (passenger)", "c-carpool", "84710NED A048584 (province)"),
        _g("transit", "Public transit (train, bus, metro)", "c-transit", "84710NED A018981 + A018982 (province)"),
        _g("bike", "Bicycle", "c-bike", "84710NED A018984 (province)"),
        _g("walk", "Walk", "c-walk", "84710NED A018985 (province)"),
        _g("other", "Other & suppressed modes", "c-home", "84710NED residual to T001093"),
    ],
    "education": [
        _g("primary", "Primary school", "c-edu0", "85525NED k_11Basisonderwijs_5"),
        _g("vmbo_mbo1", "VMBO / MBO-1", "c-edu1", "85525NED k_12VmboHavoVwoOnderbouwMbo1_6"),
        _g("havo_vwo_mbo24", "HAVO / VWO / MBO 2–4", "c-edu2", "85525NED k_2HavoVwoMbo24_3"),
        _g("hbo_wo_ba", "HBO / University Bachelor", "c-edu3", "85525NED k_31HboWoBachelor_8"),
        _g("hbo_wo_ma", "HBO / University Master & PhD", "c-edu4", "85525NED k_32HboWoMasterDoctor_9"),
    ],
    "nativity": [
        _g("origin_nl", "Origin Netherlands", "c-local", "70072ned Nederland_14"),
        _g("origin_eu", "Origin elsewhere in Europe", "c-newcomer", "70072ned EuropaExclusiefNederland_15"),
        _g("origin_out", "Origin outside Europe", "c-immigrant", "70072ned BuitenEuropa_16"),
    ],
}

ROW_LABELS = {
    "workforce": "Employed residents by occupation class",
    "age": "Residents by age",
    "commute": "Commute trips by mode (provincial survey)",
    "education": "Residents aged 15–74 by highest attained education",
    "nativity": "Residents by CBS origin classification",
}


def largest_remainder(values: dict[str, float], n: int) -> dict[str, int]:
    """Integer counts summing exactly to n, proportional to `values` (Hamilton's method)."""
    keys = list(values)
    vals = [max(0.0, float(values[k] or 0)) for k in keys]
    total = sum(vals)
    if total <= 0 or n <= 0:
        return {k: 0 for k in keys}
    quotas = [v * n / total for v in vals]
    base = [math.floor(q) for q in quotas]
    left = n - sum(base)
    order = sorted(range(len(keys)), key=lambda i: (-(quotas[i] - base[i]), -vals[i], i))
    for i in order[:left]:
        base[i] += 1
    return dict(zip(keys, base))


def _pack(name: str, counts: dict[str, int], total: int | None = None, **extra) -> dict | None:
    s = sum(counts.values())
    tot = total if total and total > 0 else s
    if tot <= 0:
        return None
    denom = s if s > 0 else tot
    out = {
        "total": round(tot),
        "counts": counts,
        "shares": {k: round(v / denom, 3) for k, v in counts.items()},
    }
    if name in FIGURES:
        out["figures"] = largest_remainder(counts, FIGURES[name])
    out.update(extra)
    return out


def build_workforce(occ_rec: dict | None) -> dict | None:
    if not occ_rec:
        return None
    specs = {
        "executive": ("A000209",),
        "engineer": ("A053019",),
        "scholar": ("A000161", "A000228"),
        "healer": ("A000287",),
        "service": ("A000305",),
        "clerk": ("A000182", "A000192"),
        "farmer": ("A053020",),
        "maker": ("A000316",),
    }
    counts = {}
    for k, cols in specs.items():
        vals = [occ_rec.get(c) for c in cols]
        if any(v is None for v in vals):
            return None
        counts[k] = round(sum(vals))
    return _pack("workforce", counts, total=occ_rec.get("T001014"))


def build_age(reg_rec: dict | None) -> dict | None:
    if not reg_rec or not reg_rec.get("TotaleBevolking_1"):
        return None
    cols = ("k_0Tot15Jaar_4", "k_15Tot25Jaar_5", "k_25Tot45Jaar_6", "k_45Tot65Jaar_7", "k_65Tot80Jaar_8", "k_80JaarOfOuder_9")
    if any(reg_rec.get(c) is None for c in cols):
        return None
    counts = {
        "child": round(reg_rec["k_0Tot15Jaar_4"]),
        "young": round(reg_rec["k_15Tot25Jaar_5"] + reg_rec["k_25Tot45Jaar_6"]),
        "midlife": round(reg_rec["k_45Tot65Jaar_7"]),
        "elder": round(reg_rec["k_65Tot80Jaar_8"] + reg_rec["k_80JaarOfOuder_9"]),
    }
    return _pack("age", counts, total=round(reg_rec["TotaleBevolking_1"]), median=None)


def build_commute(mob_rec: dict | None, scope: str = "province") -> dict | None:
    """Trips per person per year by mode (`trips_yr`); suppressed modes go into `other` residual."""
    if not mob_rec:
        return None
    tot = (mob_rec.get("T001093") or {}).get("trips_yr")
    if not tot or tot <= 0:
        return None
    g = lambda col: (mob_rec.get(col) or {}).get("trips_yr")
    car = g("A048583") or 0
    carpool = g("A048584") or 0
    tr1, tr2 = g("A018981"), g("A018982")
    transit = (tr1 or 0) + (tr2 or 0)
    bike = g("A018984") or 0
    walk = g("A018985") or 0
    explicit = car + carpool + transit + bike + walk
    other_val = max(0, round(tot - explicit))
    counts = {
        "car": round(car),
        "carpool": round(carpool),
        "transit": round(transit),
        "bike": round(bike),
        "walk": round(walk),
        "other": other_val,
    }
    return _pack("commute", counts, total=sum(counts.values()), scope=scope)


def build_education(edu_rec: dict | None) -> dict | None:
    if not edu_rec or not edu_rec.get("Bevolking_1"):
        return None
    cols = ("k_11Basisonderwijs_5", "k_12VmboHavoVwoOnderbouwMbo1_6", "k_2HavoVwoMbo24_3",
            "k_31HboWoBachelor_8", "k_32HboWoMasterDoctor_9")
    if any(edu_rec.get(c) is None for c in cols):
        return None
    tot = round(edu_rec["Bevolking_1"])
    shares_pct = {
        "primary": edu_rec["k_11Basisonderwijs_5"],
        "vmbo_mbo1": edu_rec["k_12VmboHavoVwoOnderbouwMbo1_6"],
        "havo_vwo_mbo24": edu_rec["k_2HavoVwoMbo24_3"],
        "hbo_wo_ba": edu_rec["k_31HboWoBachelor_8"],
        "hbo_wo_ma": edu_rec["k_32HboWoMasterDoctor_9"],
    }
    counts = largest_remainder(shares_pct, tot)
    bp = round((edu_rec["k_31HboWoBachelor_8"] + edu_rec["k_32HboWoMasterDoctor_9"]) / 100, 4)
    return _pack("education", counts, total=tot, bachelors_plus=bp)


def build_nativity(reg_rec: dict | None) -> dict | None:
    if not reg_rec or not reg_rec.get("TotaleBevolking_1"):
        return None
    cols = ("Nederland_14", "EuropaExclusiefNederland_15", "BuitenEuropa_16")
    if any(reg_rec.get(c) is None for c in cols):
        return None
    counts = {
        "origin_nl": round(reg_rec["Nederland_14"]),
        "origin_eu": round(reg_rec["EuropaExclusiefNederland_15"]),
        "origin_out": round(reg_rec["BuitenEuropa_16"]),
    }
    out = _pack("nativity", counts, total=round(reg_rec["TotaleBevolking_1"]))
    if out:
        out["foreign_born"] = out["shares"]["origin_out"]
        out["born_in_state"] = out["shares"]["origin_nl"]
    return out


def specialists(r: dict, nat: dict) -> list[dict]:
    hi, lo = [], []
    for name in GROUPS:
        a, b = r.get(name), nat.get(name)
        if not a or not b:
            continue
        asum = sum(a["counts"].values()) or a["total"]
        bsum = sum(b["counts"].values()) or b["total"]
        if not asum or not bsum:
            continue
        for k, n in a["counts"].items():
            s, ns = n / asum, b["counts"][k] / bsum
            if not ns or (s < MIN_SHARE and ns < MIN_SHARE):
                continue
            ratio = s / ns
            item = {"row": name, "key": k, "share": round(s, 3), "national": round(ns, 3), "ratio": round(ratio, 2)}
            if ratio >= SPECIALIST_HIGH:
                hi.append(item)
            elif ratio <= SPECIALIST_LOW:
                lo.append(item)
    hi.sort(key=lambda x: -x["ratio"])
    lo.sort(key=lambda x: x["ratio"])
    return hi[:MAX_HIGH] + lo[:MAX_LOW]


def full_row(reg: dict, code: str, prov_code: str, nat: dict | None) -> dict | None:
    year = str(reg.get("year") or 2026)
    reg_rec = (reg.get("regio") or {}).get(code, {}).get(year)
    occ_rec = (reg.get("occ") or {}).get(code)
    edu_rec = (reg.get("edu") or {}).get(code)
    mob_rec = (reg.get("mob") or {}).get(prov_code)
    parts = {
        "workforce": build_workforce(occ_rec),
        "age": build_age(reg_rec),
        "commute": build_commute(mob_rec, scope="national" if code == "NL01" else "province"),
        "education": build_education(edu_rec),
        "nativity": build_nativity(reg_rec),
    }
    if all(v is None for v in parts.values()):
        return None
    if nat is not None:
        parts["specialists"] = specialists(parts, nat)
    parts["reliable"] = True
    return parts


def build() -> None:
    payload = load_interim_payload("cbs_regional")
    reg = payload["data"]
    bounds = load_interim("pdok_boundaries")
    muni_prov = {m["geoid"]: m["state_fips"] for m in bounds["municipalities"]}
    cities = json.loads((WEB_DATA / "cities.json").read_text())

    national = full_row(reg, "NL01", "NL01", None)
    if national is None:
        raise ValueError("cbs_regional has no national NL01 data for citizens")
    national.pop("reliable", None)
    national["specialists"] = []

    out = {c["id"]: full_row(reg, c["id"], muni_prov.get(c["id"], "NL01"), national) for c in cities}
    years = reg.get("years") or {}
    year = years.get("regio") or reg.get("year") or 2026
    doc = {
        "version": 1,
        "vintage": payload.get("vintage") or f"CBS StatLine ({year})",
        "year": year,
        "sources": ["cbs_regional"],
        "figures": dict(FIGURES),
        "rows": dict(ROW_LABELS),
        "groups": GROUPS,
        "rule": {
            "specialist_high": SPECIALIST_HIGH, "specialist_low": SPECIALIST_LOW, "min_share": MIN_SHARE,
            "max_high": MAX_HIGH, "max_low": MAX_LOW,
            "text": f"Figures use largest-remainder rounding so icon counts add up exactly. Specialists are categories "
                    f"at least {SPECIALIST_HIGH:g}× or at most {SPECIALIST_LOW:g}× the national share (categories under "
                    f"{MIN_SHARE:.0%} in both are skipped). Occupations come from CBS 86277NED (rounded to thousands), "
                    f"age and origin from CBS 70072ned ({year}), education from CBS 85525NED ({years.get('edu', 2025)}), "
                    f"and travel modes from CBS ODiN 84710NED ({years.get('mob', 2025)}, provincial survey).",
        },
        "national": national,
        "cities": out,
    }
    write_web("citizens.json", doc)
    print(f"    {len(out)} cities built ({sum(1 for v in out.values() if v)} filled)")


# ---------------------------------------------------------------------------------------------- check


def _check_row(cid: str, r: dict, bad) -> None:
    for name in GROUPS:
        if name not in r:
            bad(f"{cid}: missing row {name!r}")
            continue
        v = r[name]
        if v is None:
            continue
        keys = [g["key"] for g in GROUPS[name]]
        if list(v.get("counts", {})) != keys or list(v.get("shares", {})) != keys:
            bad(f"{cid}: {name} categories differ from groups")
            continue
        if any(x is None or x < 0 for x in v["counts"].values()):
            bad(f"{cid}: {name} has negative or null counts")
        # CBS occupation counts are individually rounded to 1,000
        tol = max(3500, 0.06 * v["total"]) if name == "workforce" else max(5, 0.002 * v["total"])
        if abs(sum(v["counts"].values()) - v["total"]) > tol:
            bad(f"{cid}: {name} counts sum {sum(v['counts'].values())} != total {v['total']}")
        if name in FIGURES:
            f = v.get("figures") or {}
            if list(f) != keys or sum(f.values()) != FIGURES[name]:
                bad(f"{cid}: {name} figures must cover every category and sum to {FIGURES[name]}")


def check(web_dir: Path) -> list[tuple[str, str]]:
    web_dir = Path(web_dir)
    p = web_dir / "citizens.json"
    if not p.exists():
        return [("NOTE", "citizens.json: missing (optional, skipped)")]
    out: list[tuple[str, str]] = []
    bad = lambda m: out.append(("FAIL", f"citizens.json: {m}"))  # noqa: E731
    try:
        doc = json.loads(p.read_text())
    except ValueError as exc:
        return [("FAIL", f"citizens.json: invalid JSON ({exc})")]
    if not isinstance(doc, dict):
        return [("FAIL", "citizens.json: top level is not an object")]
    for k in ("version", "vintage", "year", "sources", "figures", "groups", "national", "cities"):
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
            out.append(("WARN", f"citizens.json: sources missing from sources.json: {sorted(set(doc['sources']) - known)}"))
    if doc["version"] != 1:
        bad(f"version {doc['version']!r} != 1")
    if doc["figures"] != FIGURES:
        bad(f"figures {doc['figures']} != {FIGURES}")
    for name, gs in GROUPS.items():
        got = [g.get("key") for g in doc["groups"].get(name, [])]
        if got != [g["key"] for g in gs]:
            bad(f"groups.{name} keys {got} differ from the contract")
        for g in doc["groups"].get(name, []):
            if not g.get("label") or not g.get("lines"):
                bad(f"groups.{name}.{g.get('key')}: label and lines are required")
    if not isinstance(doc["national"], dict):
        bad("national row missing")
    else:
        _check_row("national", doc["national"], bad)
    cities = doc["cities"] if isinstance(doc["cities"], dict) else {}
    cp = web_dir / "cities.json"
    if cp.exists():
        try:
            ids = {c.get("id") for c in json.loads(cp.read_text()) if isinstance(c, dict)}
        except (ValueError, TypeError, AttributeError):
            ids = None
        if ids is not None:
            if ids - set(cities):
                bad(f"{len(ids - set(cities))} cities.json ids missing, e.g. {sorted(ids - set(cities))[:3]}")
            if set(cities) - ids:
                bad(f"{len(set(cities) - ids)} ids not in cities.json")
    n_null = 0
    for cid, r in cities.items():
        if r is None:
            n_null += 1
            continue
        _check_row(cid, r, bad)
        if not isinstance(r.get("reliable"), bool):
            bad(f"{cid}: reliable must be a boolean")
    if any(lv == "FAIL" for lv, _ in out[:50]):
        return out[:50]
    out.append(("PASS", f"citizens.json: {len(cities)} cities ({n_null} null)"))
    return out
