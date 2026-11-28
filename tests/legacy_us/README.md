# Quarantined US-only tests

These four modules were copied from the US `usaciv` version. They import source modules that no longer
exist in this fork (the US sources were replaced by Dutch ones in `pipeline/sources/`), so they fail at import
time. They are parked here, not deleted, so the porting work can revive and adapt them.

This folder has no `__init__.py` and its names do not start a package, so
`uv run python -m unittest discover -s tests` does not descend into it. To run one while porting, copy or
move it back to `tests/` (the imports of `test_check` below only work from there).

| Module | Builder it covers | US source modules it imports (all missing now) |
|---|---|---|
| `test_county_lenses.py` | `pipeline/build/lenses.py` (Faith, Amenities, Veterans lenses) and `pipeline/build/disasters.py` (county declarations, NOAA billion-dollar events); also `ChecksTest` and `ContractTest` on `lenses.json` | `pipeline.sources.noaa_billion`, `pipeline.sources.openfema` |
| `test_growth.py` | `pipeline/build/growth.py` (`rate`, `Growth`, `MAX_GROWTH`, `BASELINE_YEAR`), plus the `--offline` fetch behaviour of two sources (`PepSourceTest`, `AcsOfflineFetchTest`) | `pipeline.sources.acs` (`AcsMetro1Yr`), `pipeline.sources.pep` (`PepPopulation`) |
| `test_military.py` | `pipeline/build/military.py` (geometry helpers, Encampment rule, tier rule, `check()` on `military.json`, rename) | `pipeline.sources.dmdc`, `pipeline.sources.mirta` |
| `test_wonders.py` | `pipeline/build/wonders.py` (park selection rules, National Mall merge, R1 university cap, curated landmarks, `check()` on `wonders.json`) | `pipeline.sources.nps` |

Note: the builders themselves (`lenses`, `disasters`, `growth`, `military`, `wonders`) still exist in
`pipeline/build/` and still import without error, but their `REQUIRES` lists name US interims (for example
`acs_5yr`, `census_boundaries`, `mirta`, `nps_boundaries`, `fema_declarations`). The Dutch counterparts are
likely `nl_wonders`, `cbs_regional`, `cbs_economy`, `knmi_hazards` and `pdok_boundaries` (check each source's
`PRODUCES` before relying on this).

## Shared helpers and fixtures they need

- `test_military.py` and `test_wonders.py` do `from test_check import dataset`. That is the 3x2 grid fixture in
  `tests/test_check.py` (US-shaped: one state, two counties, an ocean cell and a Canada cell). It needs a Dutch
  equivalent (provinces and municipalities, sea and Germany/Belgium) when the tests are revived. This import
  only works while the test file sits in `tests/` next to `test_check.py`.
- `test_wonders.py` also imports `Locator`, `_is_num`, `_load` indirectly through `pipeline.build.wonders`,
  which re-uses them from `pipeline.build.military`; porting `military.py` first affects `wonders.py`.
- `test_growth.py` defines its own `SourceTestCase` (temporary raw-data directory plus a `put()` helper that
  writes cached source files) and uses `pipeline.core.fetch` (`OFFLINE`). The CSV layouts it
  writes are US Census layouts and must be replaced with the CBS ones.
- `test_county_lenses.py` builds its own small inputs in the file; it needs no shared fixture beyond the two
  source modules above and `pipeline.build.{disasters,lenses}`.
- None of the four reads `tests/fixtures/hex_cases.json`.
