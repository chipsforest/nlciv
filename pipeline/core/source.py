"""The contract every data source implements.

A source does two things:

* ``fetch``   – download raw files (cached; see core.fetch)
* ``process`` – turn raw files into a tidy JSON-able dict, saved as
                data/interim/<id>.json

Sources know nothing about hexes, cities or the UI. Combining sources into
what the map shows is the job of the builders in pipeline/build/.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import quote

from . import fetch
from .paths import RAW

# --- CBS OData helpers (pure functions; used by the cbs_* sources and unit-tested in tests/test_cbs_sources.py) ---
#
# What the CBS OData v3 API (opendata.cbs.nl/ODataApi/odata) really does, found by probing it:
# * A $filter is only applied to the *dimension* columns of a table (RegioS, Perioden, Populatie, WijkenEnBuurten ...).
#   A filter on a topic/measure column (e.g. SoortRegio_2, Codering_3) is silently ignored, the query then covers the
#   whole table and fails with "HTTP 500 ... returns less than 10000 records".
# * That 10,000 limit counts the records the filter *matches* (nulls included), not the ones returned. A page that
#   would hold more is refused outright, so a big table has to be fetched as several narrower queries.
# * Dimension keys are stored padded with spaces ('NL01  ', 'GM0014    '), and eq with the unpadded key does NOT match
#   them (it returns no rows, without an error): select a key with odata_key() (startswith), not odata_eq(). Perioden
#   keys ('2025JJ00') are not padded, so eq is fine there. $count and $inlinecount ignore the filter, so they cannot
#   be used to size a query.


def odata_quote(value: str) -> str:
    """A string as an OData literal: single quotes doubled, wrapped in single quotes."""
    return "'" + str(value).replace("'", "''") + "'"


def odata_eq(col: str, value: str) -> str:
    return f"{col} eq {odata_quote(value)}"


def odata_startswith(col: str, prefix: str) -> str:
    return f"startswith({col},{odata_quote(prefix)})"


def odata_key(col: str, key: str) -> str:
    """Select one dimension key whatever its space padding (startswith: 'NL01' matches 'NL01  ').
    Only correct while no other key of that dimension starts with `key`; check the dimension's key list."""
    return odata_startswith(col, key)


def odata_any(parts: list[str]) -> str:
    """`(a or b or c)`; a single part is returned as is. At least one part is required."""
    if not parts:
        raise ValueError("odata_any() needs at least one clause")
    return parts[0] if len(parts) == 1 else "(" + " or ".join(parts) + ")"


def odata_all(parts: list[str]) -> str:
    """`a and b and c` (clauses that are `or` groups must already be parenthesised, see odata_any)."""
    if not parts:
        raise ValueError("odata_all() needs at least one clause")
    return " and ".join(parts)


def odata_in(col: str, values: list[str]) -> str:
    """`(col eq 'a' or col eq 'b')`."""
    return odata_any([odata_eq(col, v) for v in values])


def odata_periods(years: list[int]) -> str:
    """The Perioden clause for whole-year periods ('2025JJ00')."""
    return odata_in("Perioden", [f"{y}JJ00" for y in years])


def odata_url(base: str, table: str, entity: str, flt: str | None = None, select: list[str] | None = None) -> str:
    """{base}/{table}/{entity}?$format=json[&$filter=...][&$select=...] with the filter percent-encoded."""
    params = ["$format=json"]
    if flt:
        params.append("$filter=" + quote(flt))
    if select:
        params.append("$select=" + ",".join(select))
    return f"{base}/{table}/{entity}?" + "&".join(params)


def odata_unit_factor(unit: str) -> float:
    """The multiplier that turns a CBS `Unit` string into a base unit (persons, jobs, euros).

    'x 1 000' -> 1000, '1 000 euro' -> 1000, 'mln euro' -> 1e6, 'aantal' / 'euro' / '%' ... -> 1. Raises ValueError
    for a unit it does not recognise, so a scale is never guessed (read the unit from the table's DataProperties).
    """
    u = " ".join((unit or "").lower().split())
    if u in ("x 1 000", "x 1000", "1 000 euro", "1000 euro", "1 000 arbeidsjaren"):
        return 1000.0
    if u in ("mln euro", "x 1 000 000", "mln"):
        return 1e6
    if u in ("aantal", "euro", "%", "percentage", "minuten", "uren", "reizigerskilometers", "ha", "code"):
        return 1.0
    raise ValueError(f"unrecognised CBS unit {unit!r}")


def odata_check_columns(props: list[dict], columns: list[str], table: str) -> None:
    """Raise RuntimeError naming the `columns` that are not a Key in a table's DataProperties (CBS renumbers
    the _N suffix of a column when a table is republished; fail with a clear message instead of an empty column)."""
    keys = {(p.get("Key") or "").strip() for p in props}
    missing = [c for c in columns if c not in keys]
    if missing:
        raise RuntimeError(f"CBS table {table} has no column(s) {', '.join(missing)}: check its DataProperties")


@dataclass(frozen=True)
class SourceInfo:
    id: str
    title: str
    publisher: str
    homepage: str
    license: str
    description: str
    used_for: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


class Source:
    info: SourceInfo

    @property
    def id(self) -> str:
        return self.info.id

    @property
    def raw_dir(self) -> Path:
        return RAW / self.id

    @property
    def offline(self) -> bool:
        """True under --offline: use cached files only and skip discovery requests."""
        return fetch.OFFLINE

    def download(
        self, url: str, rel_path: str, *, force: bool = False, headers: dict | None = None, expect_binary: bool = False
    ) -> Path:
        return fetch.download(self.id, url, rel_path, force=force, headers=headers, expect_binary=expect_binary)

    def download_prefix(self, url: str, rel_path: str, prefix: str, *, header_start: str = "", force: bool = False) -> Path:
        """Header + the block of lines starting with `prefix` only (see fetch.download_prefix)."""
        return fetch.download_prefix(self.id, url, rel_path, prefix, header_start=header_start, force=force)

    def download_ogc_pages(self, start_url: str, prefix: str, *, force: bool = False) -> list[Path]:
        """Fetch an OGC API Features collection across all `next` links, caching each page."""
        pages: list[Path] = []
        idx = 0
        url: str | None = start_url
        while url:
            rel = f"{prefix}_{idx:03d}.json"
            p = self.download(url, rel, force=force, headers={"Accept": "application/geo+json, application/json"})
            pages.append(p)
            doc = json.loads(p.read_text(encoding="utf-8"))
            url = next((lk["href"] for lk in doc.get("links", []) if lk.get("rel") == "next"), None)
            idx += 1
        return pages

    def download_odata_pages(self, start_url: str, prefix: str, *, force: bool = False) -> list[Path]:
        """Fetch a CBS OData table across all `odata.nextLink` pages, caching each page."""
        pages: list[Path] = []
        idx = 0
        url: str | None = start_url
        while url:
            rel = f"{prefix}_{idx:03d}.json"
            p = self.download(url, rel, force=force, headers={"Accept": "application/json"})
            pages.append(p)
            doc = json.loads(p.read_text(encoding="utf-8"))
            url = doc.get("odata.nextLink") or doc.get("@odata.nextLink")
            idx += 1
        return pages

    def discard(self, rel_path: str) -> None:
        """Forget a bad cached file (and its manifest entry) so the next fetch retries it."""
        fetch.discard(self.id, rel_path)

    def fetch(self, force: bool = False) -> None:
        raise NotImplementedError

    def process(self) -> dict:
        """Return processed data.

        May include "vintage" (e.g. "CBS StatLine 2025") and "_files" (raw files actually
        used, relative to data/raw/<id>/; the Almanac cites only those).
        """
        raise NotImplementedError
