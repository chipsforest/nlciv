# Data contracts (v2)

The pipeline (Python) and the browser (web/js) agree on these files in `web/data/`. Change a contract here first, then on
both sides. All coordinates are **map km**: Albers equal-area, origin top-left, y **down** (see `pipeline/core/geo.py`).
Per-cell arrays have length `grid.cols * grid.rows`, with index `row * cols + col` (pointy-top, odd-r layout, see
`pipeline/core/hexgrid.py` ⇄ `web/js/hex.js`). `null` always means "no data". Never write `0` as a stand-in for "unknown".

## Pipeline conventions

* **Sources** (`pipeline/sources/*.py`) are discovered automatically: any `Source` subclass with `info = SourceInfo(...)`.
  `process()` returns a dict. It may include `"vintage"` (str) and `"_files"` (list of raw-file paths relative to
  `data/raw/<id>/` that this processing actually used; the Almanac cites only those).
* **Builders** (`pipeline/build/*.py`) are discovered automatically: a module with `REQUIRES`, `PRODUCES` and `build()`.
  They run in dependency order. Interims made by builders start with `_`. Helpers without `build()` (e.g. `yields.py`) are fine.
* The **`_world` interim** (made by `world`) holds: `grid`, `projection` (`MapProjection` kwargs), `owner`, `county`,
  `county_samples` (7 county indices per US cell, `[]` for other cells; sample 0 = centre), `states` (fips list, same order as
  world.json states), `counties` (geoid list), `water`, `cover`, `pct` (same as world.json). Builders that need to know whether a
  cell is land must use `owner[cell] >= 0`.
* Python is **standard library only**. Downloads go through `Source.download()` (or `Source.download_prefix()` for the
  leading block of a big sorted file), which cache them and record provenance in `data/raw/<id>/manifest.json`;
  `Source.discard(rel_path)` forgets a cached file that turned out to be bad. All three wrap `core.fetch`.
* Under `--offline` (`core.fetch.OFFLINE`, `Source.offline`) sources skip discovery requests and use the newest complete
  cached data; a download of a file that is not cached raises `OfflineError`.
* **Builder checks.** Any module in `pipeline/build/` may define `check(web_dir: Path) -> list[(level, message)]`, level one
  of `PASS`, `NOTE`, `WARN`, `FAIL`. `pipeline check` discovers and runs them after its own checks (section "builder
  checks", each line prefixed with the module name), so a new builder never edits `pipeline/check.py`. Rules: read only
  `web_dir` (tests point it at a tiny synthetic dataset); report a **missing output as a NOTE** (never WARN/FAIL: the unit
  tests run every discovered check against a dataset without your files); a check that raises is reported as a FAIL.
  Validate your file's shape against this document (keys, types, null rules, cell ranges against world.json) and add a
  short data-quality summary (counts, coverage) as PASS/NOTE lines.
* **ACS interims.** `acs_1yr` keeps every estimate line (`<TABLE>_<line>`, e.g. `C24010_007`) of its tables for the nation
  (`geos["0100000US"]`), the states (`geos["0400000USss"]`) and every CBSA (`cbsa["<5-digit code>"]`): `b01003 c24030 b19025
  b19013 b25064 b25077 b23025` plus, for citizens, `c24010` (occupation; male lines 002-037, female = male + 36), `b01001`
  (age; male 003-025, female = male + 24), `b01002` (median age), `c08301` (commute), `c15003` (education 25+) and `b05002`
  (place of birth). Sexes are **not** summed in the interim: builders add male + female lines. Census leaves some small
  CBSAs out of a table entirely (C24010 has 520 of 536 CBSAs, C08301 525, B05002 535): the CBSA's record then simply lacks
  those keys (treat as null). `acs_5yr` (`geos["0500000USsscc"]`, counties) adds `b21001` (veterans: `B21001_001` civilian
  population 18+, `_002` veterans) and `b23025` (`B23025_001` population 16+, `_006` in the armed forces, by residence).

## world.json

```jsonc
{
  "version": 2,
  "grid": {"radius": 3.0, "cols": 62, "rows": 82},   // 3 km pointy-top hexes (5,084 cells, ~1,540 Dutch land hexes)
  "width": 314.5, "height": 362.4, "margin": 25.0,
  "projection": {"min_x": 13.565, "max_y": 619.232, "margin": 25.0},   // MapProjection(**projection): RD New km
  "owner":  [int],   // -1 water, -2 foreign land (Belgium, Germany, ...), >=0 index into states (a province)
  "county": [int],   // index into counties (a municipality), -1 if none (water, foreign land)
  "elev":   [int],   // metres NAP. Dutch land: mean of the AHN samples in the hex (can be negative: polders). Foreign land
                     // and a few island/tidal hexes: ETOPO1 samples >= 0 m. Water: mean of the hex's ETOPO1 samples below
                     // sea level (its depth, <= 0); lakes: min(mean, 0)
  "elev_max": [int], // optional: metres, the highest land sample in the hex (0 for water)
  "water":  [int],   // 0 land, 1 sea, 2 coast (next to land or shallower than 30 m), 3 lake (IJsselmeer + Markermeer)
  "relief": [int],   // 0 flat, 1 hills, 2 high hills (art: mountains), 3 unused. 0 for water. By the standard deviation of
                     // the hex's heights: < 3 m flat, 3 to < 20 m hills, >= 20 m high hills (see tables.relief)
  "cover":  [int],   // land-cover id (see tables.cover). 0 = none (water, foreign land)
  "pct": {           // share of the cell's land samples, 0..100 ints (Dutch cells; 0 elsewhere). Redefined for NL:
    "forest": [int],     // TOP250NL forest ('bos')
    "crop": [int],       // farmland & grass: land with no TOP250NL terrain polygon that is not built-up (residual)
    "pasture": [int],    // always 0 (the data cannot separate grass from crops)
    "grass": [int],      // always 0
    "shrub": [int],      // sand & dunes (TOP250NL 'zand')
    "wetland": [int],    // other terrain (TOP250NL 'overig')
    "developed": [int]   // built-up proxy: points in 1 km squares with >= 2.5 km of TOP250NL road + rail per km²
  },
  "tables": {
    "water":  [{"id": 0, "name": "Land", "rule": "..."}, {"id": 1, "name": "Sea", "color": "#1b4266", "rule": "..."}, ...],
    "relief": [{"id": 0, "name": "Flat", "rule": "..."}, {"id": 2, "name": "High hills", "rule": "..."}, ...],
    "cover":  [{"id": 3, "key": "forest_mixed", "name": "Forest", "color": "#3f6b3a", "rule": "..."}, ...],
    "notes":  {"water": "...", "relief": "...", "cover": "..."}
  },
  "states":   [{"fips": "PV22", "abbr": "DR", "name": "Drenthe", "name_nl": "Drenthe"}],   // the 12 provinces, sorted by name
  "counties": [{"geoid": "GM0014", "name": "Groningen"}],                                    // the 342 municipalities, sorted by geoid
  "rivers":   [{"name": "Maas", "rank": 2, "pts": [x0, y0, x1, y1, ...]}]   // clipped to the map, running source → mouth
}
```

"States" are provinces and "counties" are municipalities (PDOK Gebiedsindelingen 2025); the keys keep their US names so
every builder and the browser work unchanged. `states[].fips` is the province code (`PV22`), `counties[].geoid` the
municipality code (`GM0014`). `states[].name` is the English name from `pdok_boundaries`, `name_nl` the Dutch one.
The interim `_world` has the same arrays plus `county_samples` (7 municipality indices per Dutch hex: the centre and six
points 60% of the way to the corners, -1 where a point misses every municipality), `states` (province codes) and
`counties` (municipality codes), `projection` and `grid`.

Land: a hex is land when at least 35% of its ~40 sample points (0.75 km lattice) fall on a province outline (Dutch) or a
Natural Earth country outline (foreign); it belongs to the side and province with most points. This exaggerates narrow
land a little so the Wadden islands and the delta's islands survive. Lakes inside the provinces are narrower than a hex
and stay land; only the IJsselmeer/Markermeer (Natural Earth lake) is lake water. Rivers: TOP250NL `waterloop`
watercourses of 60 km or more in total whose name is not a canal (kanaal, vaart, wetering, sloot, gracht), ranked by
length (2: at least 180 km, 3: 100, 4: 80, 5: the rest), plus the Natural Earth rivers where they cross foreign land.

Cover ids and keys are the fixed v2 list, which pipeline/check.py also validates: 0 none · 1 forest_deciduous · 2
forest_evergreen · 3 forest_mixed · 4 scrub · 5 grassland · 6 pasture · 7 cropland · 8 wetland · 9 urban · 10 barren ·
11 ice. The Netherlands uses only five, so `tables.cover` lists only these (the frontend hides the other ids):

| id | key | name | rule |
|---|---|---|---|
| 3 | forest_mixed | Forest | TOP250NL 'bos' is the largest group (the data does not tell deciduous from conifer) |
| 4 | scrub | Sand & dunes | TOP250NL 'zand' is the largest group |
| 7 | cropland | Farmland & grass | the residual: none of forest/sand/other and not built-up is the largest group |
| 8 | wetland | Other terrain | TOP250NL 'overig' is the largest group |
| 9 | urban | Built-up | ≥ 30% of land samples in built-up squares (road + rail density proxy, see pct.developed) |

Dominant cover per cell = the largest group among its land samples (urban is decided first, by its threshold). The
TOP250NL interim holds only forest, sand and 'overig' polygons, so farmland and built-up are inferred, not mapped.

## cities.json

A list sorted by population, descending. A city is a **Dutch municipality (gemeente)** chosen by a published rule
(below), not a metro area. The schema keeps the upstream key names (`states` = provinces, `counties` = municipalities).

```jsonc
{
  "id": "GM0363",                 // CBS municipality code (same as the geoid in world.json counties)
  "name": "Amsterdam", "full": "Amsterdam, North Holland",   // name: CBS name without a "(O.)" qualifier; 's-Gravenhage is shown as Den Haag
  "states": ["NH"],               // the province abbr (always exactly one); "province": "PV27" is its fips
  "metro": true, "capital": true, // capital: Amsterdam, the capital by the Dutch constitution (the government sits in The Hague)
  "selected_by": "population >= 75,000",   // or "largest municipality of a province with none above the threshold"
  "x": 141.8, "y": 163.7,         // the municipality's CBS/PDOK label point (map km)
  "cell": 2321,                   // land cell (owner >= 0), unique per city where possible; banners anchor here
  "population": 941927,           // inhabitants on 1 January of nation.json "year" (CBS 70072ned)
  "yields": {"food": 2257, "production": null, "gold": null, "science": null, "culture": null},
  "jobs": {},                     // empty until jobs by industry (cbs_economy) are loaded
  "employed": null, "median_income": null, "median_rent": null, "unemployment": null, "rent_burden": null,
  "home_value": 575000,           // average WOZ value of homes in euros (not a median sale price); null if absent
  "gdp": null, "gdp_year": null, "gdp_by_industry": null, "gdp_undisclosed": null, "gdp_estimated": null,
  "growth": 0.0345, "growth_years": [2022, 2026],         // population change, see below
  "counties": ["GM0363"],         // the municipality itself (a city is one municipality)
  "footprint": [2132, 2133, "..."],                       // land cells of the municipality, sorted (see below)
  "pop_series": {"2020": null, "2023": 918117, "2026": 941927},   // CBS, on today's borders; or null
  "ranks": {"population": 1, "gdp": null, "gdp_per_capita": null, "growth": 5,
            "food": 12, "production": null, "gold": null, "science": null, "culture": null},  // 1 = top; null if value null
  "peers": ["GM0599", "GM0518", "..."]                    // ids of the 5 cities closest in population
}
```

* **Selection rule** (also in nation.json `cities.rule`): every municipality with at least 75,000 inhabitants on
  1 January of the latest CBS year, plus the most populous municipality of any province that would otherwise have none
  (today only Terneuzen, Zeeland). Nothing is picked by opinion. The city is the whole municipality, not the urban area.
* **Real vs null.** Only `population`, `growth`, `pop_series`, `home_value` and the `food` yield are filled from
  `cbs_regional`. `food` is **hectares of agricultural land** (CBS land use, latest year published, today 2022), a
  stand-in for farm workers; it is null where the municipality's borders changed since that year (Amsterdam,
  Voorne aan Zee). `production`, `gold`, `science`, `culture`, `employed`, `median_income`, `median_rent`,
  `unemployment`, `rent_burden`, `gdp*` and `jobs` need tables that are not loaded (`cbs_economy`, income, jobs) and are
  null / empty, **never 0**. They fill in when those sources are loaded and `pipeline/build/profile.py` is extended.
* **`footprint`**: the hexes that make up the city on the map (City view). A land cell (`owner >= 0`) belongs to a city
  when at least 4 of its 7 municipality samples (`_world.county_samples`) fall in the municipality. The city's own
  `cell` is always included, even when it fails that test (a small municipality, or a banner cell nudged away), so
  `footprint` is never empty. A small municipality can therefore have a one-hex footprint.
* **`cell`**: the hex under the label point; if that is taken or not land, the nearest free land cell, preferring the
  city's province, then its own municipality.
* **`pop_series`**: `{year (string): inhabitants}` for the CBS years 2020 to the latest. A year with no figure, or a
  year before the municipality's total area changed (a merger or border change), is `null`; the whole field is `null`
  when no year has a figure.
* **`ranks`**: rank among all cities in cities.json, 1 = highest, for `population`, `gdp`, `gdp_per_capita`
  (`gdp / population`), `growth` (1 = fastest growing) and each yield key. `null` where the value is null; non-null
  ranks are a permutation of 1..N, ties broken by population.
* **`peers`**: the 5 other cities whose population is closest to this one's, by ratio (|log(p / q)|), nearest first.

**Growth** (cities, provinces and `nation.nation`): `growth = population(end) / population(end - 4) - 1`, a fraction
(0.0174 = +1.74%), over `growth_years = [end - 4, end]`, where `end` equals nation.json `year`, both from CBS table
70072ned (inhabitants on 1 January). The same `growth_years` is used in every file; it is null only when the CBS series
has no baseline year. `growth` is **null** (never a guess) when:

* the municipality did not exist in the baseline year (formed by a merger since: Voorne aan Zee);
* its total area (`TotaleOppervlakte_217`) changed by more than 0.5% since the baseline year, i.e. the borders changed
  (Amsterdam after Weesp); or
* |growth| > 25% (a sanity cap).

Provinces and the nation have fixed borders and always have a rate. `check` fails if a province or the nation has none
while `growth_years` is set, if rows disagree on `growth_years`, or if it does not end at nation.json `year`.

## states.json

The 12 provinces, in the same order as world.json `states` (the key keeps the upstream name), each with the same
economic fields as a city (`population`, `yields`, `jobs`, `home_value`, `growth`, ... with the same real/null split) plus
`fips` (CBS province code, e.g. `PV27`), `abbr` (e.g. `NH`), `name`, `growth`/`growth_years` (as above),
`ranks: {yieldKey: 1..12}` (1 = largest; null for a yield that is null everywhere), and `label: {x, y, angle, size}`
(null for a province without hexes). `label` is an optional suggested anchor for the big province name: `angle` in
degrees clockwise, `size` a suggested font height in map km, clamped to 0.56 to 4.4 hex radii (so the range follows the
hex size). The frontend may compute its own.

Also, per province:

```jsonc
"land": {"forest": 0.11, "crop": 0.80, "pasture": 0.0, "grass": 0.0, "shrub": 0.05, "wetland": 0.03,
         "developed": 0.01},   // or null (no hexes)
"energy": null                 // MW of mapped power plants, once resources.json exists (see below)
```

* **`land`**: land-cover shares as **0..1 fractions**: the mean of world.json `pct` over the province's cells
  (`owner == index`) that have land-cover samples (`cover > 0`). Keys are world.json `pct` keys, whose Dutch meaning is
  given in the world.json section (`pasture` and `grass` are always 0 there).
* **`energy`**: `{unit: "MW", total, by_type, sites, note}` summed from resources.json items of every resource type
  with unit `MW`, by their `state` abbr. It only counts the mapped sites above each type's threshold, so it is **not**
  the province's total generating capacity (`note` says so). `null` while resources.json is not built (today). The
  builder does not list resources.json in `REQUIRES` (it is optional), so rebuild `states` after `resources`.

## nation.json

```jsonc
{
  "vintage": "CBS StatLine (2026)", "year": 2026,   // year = the latest CBS year with a population figure (1 January)
  "gdp_vintage": null,                              // null until regional GDP (cbs_economy) is loaded
  "nation": { /* same economic shape as a city: the national row NL01 of CBS 70072ned */ },
  "yields": [{"key": "food", "icon": "y-food", "emoji": "🌾", "label": "Food", "color": "#7fbf3f",
              "unit": "ha", "description": "..."}],   // unit: "workers" | "usd" (a currency amount, euros here) | "ha"
  "industries": {}, "gdp_industries": {},           // industry labels: empty until jobs by industry are loaded
  "cities": {"rule": "...", "min_population": 75000, "population_year": 2026, "count": 56,
             "by_rule": {"population >= 75,000": 55, "largest municipality of a province with none above the threshold": 1},
             "capital": "GM0363"},                   // the city selection rule, stated in the data
  "caveats": ["Only Food is filled (...) ..."]       // what is null and why
}
```

* The top-bar totals are the national row: `population` and `growth` (CBS 70072ned), `home_value` (the national average
  WOZ value), `yields.food` (hectares of agricultural land, latest year published). Everything the tables on disk
  cannot give is null: the other four yields, `employed`, `median_income`, `median_rent`, `unemployment`,
  `rent_burden`, `gdp*`, `jobs` (`{}`).
* Each yield's `description` says what it is, or, for a null yield, which table is missing. The unit `usd` is the
  app's key for a currency amount; the Dutch amounts will be euros (the `$` symbol in the frontend is a separate
  porting item).

## lenses.json

Produced by `pipeline/build/lenses.py` from the CBS regional key figures (interim `cbs_regional`, table 70072ned) and the
land-cover shares of `_world`. Only figures that are on disk have a lens: the US lenses (income, degrees, poverty,
broadband, commute, uninsured, faith, wellbeing, disasters, veterans) are removed, not left empty, and nothing stands in
for them. A figure CBS does not publish is `null`, never `0`.

```jsonc
{
  "vintage": "CBS StatLine (2026)",
  "groups": [{"id": "people", "name": "People"}, {"id": "prosperity", "name": "Prosperity"}, {"id": "life", "name": "Housing"},
             {"id": "land", "name": "Land"}],   // only groups that hold a lens
  "lenses": [{
    "id": "density", "group": "people", "name": "Population", "icon": "l-people", "emoji": "👥",
    "unit": "people / km²", "format": "int|usd|pct|float|category",   // pct values are 0..1 fractions; usd amounts are euros ("usd" is the app's key for a currency amount)
    "scale": "log|linear", "domain": [84, 2600],   // 2nd-98th percentile of the hex values, computed at build time (growth: symmetric around 0)
    "ramp": ["#..", "..."], "higher_is": "good|bad|neutral",   // every Dutch lens is "neutral": no value judgement
    "source": "cbs_regional", "description": "...",
    "year": "2026",                // display text: the CBS year(s) of the figure; absent for the TOP250NL land lenses (no dated release in the data)
    "values": [number|null],       // per cell; null on water and foreign cells
    "note": "..."                  // the caveat the legend always shows; every Dutch lens has one
  }]
}
```

**Categorical lenses** (`"format": "category"`): each value is an integer index into `categories` (or null);
`"categories": [{"id": "catholic", "name": "Catholic", "color": "#…", "description"?: "…"}]` (≥ 2), `ramp` = the
categories' colours in the same order, `"scale": "linear"`, `"domain": [0, n - 1]` (so the ramp stops land exactly on the
colours). The legend shows swatches (click one to show only it) and tooltips show the category name. `check` enforces all
of this.

**The Dutch lenses** (14, in picker order; the ids are a contract with the frontend: `web/js/ext/advisors/core/data.js`
`COUNTY_LENS` links the Explorer columns to them). CBS column names are those of table 70072ned. "Municipal value" means
the figure of one municipality (`pipeline/build/lenses.py` `Figures`, shared with counties.json); it is spread to hexes
as described under "As built".

| id | group | format, unit | values | note (legend caveat) |
|---|---|---|---|---|
| `density` | `people` | `int`, `people / km²`, log | `TotaleBevolking_1` on 1 January 2026, spread over the municipality's hexes in proportion to its sample points, ÷ the hex's land area. Population is conserved exactly (the build prints the ratio) | smoothed: a dense town inside a large municipality looks thinner |
| `growth` | `people` | `float`, `% change`, linear, **symmetric domain `[-m, m]`** and a diverging ramp | (population 2026 ÷ population 2022 − 1) × 100 per hex, as Σ end ÷ Σ base over the hex's municipalities that have a figure. A municipality has none when its `TotaleOppervlakte_217` differs by more than 0.5% from 2022 (merger, border change), it did not exist in 2022, or \|growth\| > 25% (`Regional.growth`); `description` names them | blank after a border change: no guess |
| `age_old` | `people` | `pct` | (`k_65Tot80Jaar_8` + `k_80JaarOfOuder_9`) ÷ `TotaleBevolking_1`, 2026 | resident-weighted mean over a hex's municipalities |
| `age_young` | `people` | `pct` | `k_0Tot15Jaar_4` ÷ `TotaleBevolking_1`, 2026 | same |
| `origin_out` | `people` | `pct` | `BuitenEuropa_16` ÷ `TotaleBevolking_1`, 2026: the CBS origin group "Buiten Europa". The three origin columns add up to the total in every municipality; they exist from 2022 | required: CBS origin group as published, not nationality or citizenship; the grouping rule is CBS's |
| `origin_eu` | `people` | `pct` | `EuropaExclusiefNederland_15` ÷ `TotaleBevolking_1`, 2026 | same |
| `home` | `prosperity` | `usd` (euros), linear | `GemiddeldeWOZWaardeVanWoningen_63` × 1000, 2026 (the table gives thousands of euros); resident-weighted mean | WOZ is a municipal tax valuation, not a sale price |
| `homeownership` | `life` | `pct` | `Koopwoningen_64` ÷ 100 (percent of homes), **2025** (the latest year with a figure; 2026 has none); null if outside 0..100 | share of homes; owner + rented add up to 94–101% in the table |
| `rental` | `life` | `pct` | `HuurwoningenTotaal_65` ÷ 100, 2025; includes homes owned by housing corporations (`InBezitWoningcorporatie_66` is a part of it and has a counties.json column only) | same |
| `agri` | `land` | `pct` | `AgrarischTerrein_227` (hectares) ÷ (`Land_218` × 100) in CBS land-use year **2022** (the latest year with a figure; only 2020 and 2022 exist), only when the municipality's area in 2022 equals its area now. A published 0 ha is a real 0. **Area-weighted** per hex (sample points), not resident-weighted | blank after a border change; spread evenly over a municipality's hexes |
| `forest` | `land` | `pct`, source `pdok_top250` | `_world.pct.forest` ÷ 100 (TOP250NL 'bos') | 1:250,000 map data: approximate |
| `farmland` | `land` | `pct`, `pdok_top250` | `_world.pct.crop` ÷ 100: the **leftover** (not forest, sand or other terrain, not built-up); mostly farmland and grass, but also what TOP250NL does not map | inferred, not mapped |
| `sand` | `land` | `pct`, `pdok_top250` | `_world.pct.shrub` ÷ 100 (TOP250NL 'zand': sand and dunes) | 1:250,000 map data: approximate |
| `developed` | `land` | `pct`, `pdok_top250` | `_world.pct.developed` ÷ 100: a **proxy** from road and rail density (≥ 2.5 km per km²), not a land-use map | proxy |

Not built, because the data is not on disk: income, education, poverty, commute, broadband, jobs, GDP, religion, health,
hazards. `_world.pct.pasture` and `.grass` are always 0 (the data cannot separate grass from crops) and `.wetland` is
"other terrain" (TOP250NL 'overig'): none of the three is a lens.

**As built** (`pipeline/build/lenses.py`; REQUIRES `_world`, `pdok_boundaries`, `cbs_regional`):

* **Spreading.** Each hex has 7 municipality samples (`_world.county_samples`). A municipality's residents are split over
  the hexes in proportion to its sample points, so each person is counted once. A municipality that no sample hits (Urk
  and Enkhuizen at the time of writing) goes whole to the hex under its PDOK label point, or to the nearest land hex (its
  own province first) if that point is on water. Resident-based lenses are the mean of the municipal values weighted by the
  residents in the hex (so a share of residents stays a share of residents); `growth` is the exact change of the summed
  populations; `agri` is weighted by sample points (a share of land, not of people) and ignores unsampled municipalities.
  A hex with no figure from any of its municipalities is `null`; a municipality with no figure is left out of the mean, never
  counted as 0.
* **Years.** Each lens uses one CBS year for all municipalities: the latest year in which at least half of them have the
  column. They differ (population, age, origin, WOZ 2026; housing 2025; agricultural land 2022) and each lens `year` and
  `description` say which. The land lenses come from `_world` and have no `year`.
* **Rounding.** pct 4 decimals, density 2, growth 2 (percent), `home` whole euros, land shares 2 decimals.
* **Domain.** Percentile domain (2nd–98th, rounded outward to 2 significant digits; a flat lens is widened so `lo < hi`);
  `growth` is symmetric around 0; the description says so.
* **Icons.** `l-people`, `l-age`, `l-foreign-born`, `l-home`, `l-homeownership`, `l-farmland`, `l-forest`, `l-developed` exist in
  `web/js/icons.js`; `l-age-young` and `l-sand` do not (the emoji is shown). `growth` reuses `l-people`, `rental` reuses
  `l-homeownership` and `origin_eu` reuses `l-foreign-born`.
* `lenses.py` defines `check(web_dir)`: it runs only when the file holds a lens with `source: cbs_regional`; it FAILs on a
  missing `note`, `year` (CBS lenses), `source`, a non-symmetric growth domain, a `pct` value above 1, or a hex value of
  exactly 0 in `density` or `home`, and prints one PASS line per lens (year, hexes, median, range).
* `pipeline/check.py` `quality_density` (population conservation against ACS county totals) has no Dutch input and reports a
  NOTE; the build itself prints "population on hexes X of Y".

## resources.json

```jsonc
{
  "types": [{"id": "nuclear", "name": "Nuclear plant", "category": "energy|mineral|agri",
             "emoji": "☢️", "icon": "r-nuclear", "color": "#e8d44d",
             "unit": "MW", "description": "...", "source": "eia_860m"}],
  "items": [{"type": "nuclear", "name": "Palo Verde", "x": 1234.5, "y": 2345.6, "cell": 4321,
             "value": 3937, "detail": "3 units, Arizona Public Service"}]
}
```

Each item also has `"state": "AZ"` (the state the source files the site under, e.g. EIA's plant state; for oil/gas
play hexes, or when that state is not on the map, the state owning its `cell`; a border site such as Vogtle, GA, can sit
in a hex another state owns) and `"cbsa": "38060"` (the id of the
cities.json city whose member counties contain the county at the cell's centre, `world.county[cell]`, or `null`).

Items are the meaningful sites only (thresholds are documented in each type's `description`). The frontend draws at most
one icon per cell at low zoom (the highest-ranked type wins) and may show more when zoomed in.

```jsonc
"summary": {
  "note": "Totals of the mapped sites only (each type's threshold applies) ...",
  "national": {"nuclear": {"count": 54, "value": 96952, "unit": "MW"}, "oil": {"count": 120, "value": null, "unit": "km² play area"}},
  "states":   {"AZ": {"nuclear": {"count": 1, "value": 3937, "unit": "MW"}, "...": {}}}   // only types present
}
```

`summary.national` has every type in `types`; `summary.states` has, per state abbr with at least one item, the types
present there. `value` is the sum of the items' `value` (nulls skipped), or `null` for a type whose values are not
additive: oil and gas items each carry their whole play's area, so summing them is meaningless.

## counties.json

One row per municipality (gemeente) on the map (the 342 municipalities, world.json `counties` order), **column-oriented**.
Produced by `pipeline/build/counties.py` (REQUIRES `_world`, `pdok_boundaries`, `cbs_regional`, `cities.json`):

```jsonc
{
  "vintage": "CBS StatLine (2026)",
  "fields": [{"key": "population", "label": "Population", "format": "int", "unit": "people", "higher_is": "neutral",
              "source": "cbs_regional", "description": "..."}],    // one entry per column, in column order
  "columns": ["geoid", "name", "state", "population", "land_km2", "density", "growth", "age_old", "age_young",
              "origin_out", "origin_eu", "origin_nl", "home_value", "homeownership", "rental", "corporation", "agri",
              "forest", "crop", "shrub", "developed", "cbsa", "cell"],
  "rows": [["GM0014", "Groningen", "GR", 244427, 184.9, 1321.8, 4.03, 0.1587, 0.1137, 0.1869, 0.113, 0.7001, 346000, 0.41, 0.59, 0.31, 0.5505, 0.0058, 0.7839, 0.0, 0.1808, "GM0014", 915]]
}
```

`rows[i][j]` is column `columns[j]` of municipality i; `fields` describes each column (`fields[j].key == columns[j]`).
`format` is one of the lens formats plus `text` (geoid, name, state, cbsa) and `km2`; as in lenses, `pct` values are
**0..1 fractions**. The CBS columns are computed by `lenses.Figures`, the same formulas as the lenses, with the CBS year of
each figure named in its `description` (they differ: population, age, origin and WOZ 2026; housing 2025; agricultural land 2022):

* `geoid` is the CBS code `GMxxxx`; `name` the official CBS / PDOK name (`'s-Gravenhage` is shown as "Den Haag"; names with a
  qualifier such as "Bergen (NH.)" keep it, so names are unique); `state` is the two-letter province abbreviation of
  states.json (`GR`, `NH`, …).
* `population` (int, 1 January 2026), `land_km2` (CBS `Land_218`), `density` = population ÷ land area.
* `growth` (**float, percent**, signed, 2 decimals): population change 2022 → 2026 on the same borders (the lens `growth`).
  It is a percent, not a `pct` fraction, because `pct` columns may not be negative; the Explorer divides it by 100 and shows it
  as a signed percentage. Null after a border change or merger (Amsterdam, Voorne aan Zee at the time of writing). Written only
  when the CBS table has a baseline year.
* `age_old`, `age_young` (pct of residents); `origin_out`, `origin_eu`, `origin_nl` (pct of residents: the CBS origin groups
  "Buiten Europa", "Europa (exclusief Nederland)", "Nederland", which add up to 1; the grouping rule is CBS's, not
  nationality; written only when the table has them, from 2022).
* `home_value` (int, **euros**, average WOZ value of homes); `homeownership`, `rental`, `corporation` (pct of homes, 2025;
  `corporation` is the part of `rental` owned by housing corporations); `agri` (pct of land, 2022, null after a border change;
  a published 0 is 0).
* Land shares `forest`, `crop` (farmland & grass: the leftover, inferred), `shrub` (sand & dunes), `developed` (road and rail
  density proxy) use the groupings of world.json `pct` (`pasture`, `grass` are always 0 and have no column) and are the
  mean of the hex shares over the municipality's sample points (`_world.county_samples`: a hex counts once per sample of the
  municipality in it), `null` for a municipality that no sample hits (Urk, Enkhuizen).
* `cbsa` is the cities.json id of the city this municipality is (a city is a whole municipality, so it is the municipality's
  own code), or `null` if it is not one. `cell` (format `int`) is a representative land cell: the one nearest the
  municipality's PDOK label point, in its own province where possible, so a municipality smaller than a hex can still be
  ringed and framed.

A column is **omitted** when its CBS figure is not loaded (the builder checks the data, not a list), so `columns` is the
authority. Not present because the data is not on disk: income, education, commute, jobs, GDP, religion, health and hazards.
`null` always means no data, never 0.

The US faith, wellbeing, disaster and veteran columns are gone (no Dutch data on disk). `pipeline/check.py` `check_counties`
accepts a `geoid` of the form `GMxxxx` (or 5 digits) and a `cbsa` that is a cities.json id.

## Optional map-layer files

Every file below is **optional**: the app and `check` work without it, and each owning builder validates its own file with
a `check(web_dir)` (see Pipeline conventions). Shared rules:

* Top level always has `"version": 1`, `"vintage"` (a human string, or `{part: string}`), and `"sources": [source ids]`
  (sources.json ids, so the Almanac can cite them).
* `cell` = a world.json cell index (pointy-top odd-r, `row * cols + col`); a site's `cell` is a US land cell (`owner >= 0`)
  unless stated. `x`, `y` = map km. `county` = 5-digit GEOID from world.json `counties` (or null), `cbsa` = a cities.json
  `id` (or null), `state` = postal abbr.
* Money is **US dollars** (not thousands or millions) unless the key says otherwise (`_musd`); shares are 0..1 fractions;
  `null` = unknown, never `0`. A value that is a **lower bound** (suppressed parts left out) says so (`lower_bound: true`
  or a `suppressed` count).
* Rules that pick things (districts, wonders, routes) are published inside the file as text (`rule` / `rules`) so the UI
  and the Almanac can quote them.
* **Loading** (browser): `infrastructure`, `military`, `wonders`, `trade` load eagerly right after the first frame (keep
  each **under ~300 kB**); `citizens`, `districts`, `disasters` load on demand with `app.loadData(name)`.

### citizens.json (lazy)

Per metro, the citizen mix for the City View's person icons, from ACS 1-year (`acs_1yr`), built by
`pipeline/build/citizens.py`. Figures are computed in the pipeline with **largest-remainder rounding** (each row's
figures sum exactly to its `figures` count), so the frontend only draws icons. About 950 kB: load on demand.

```jsonc
{
  "version": 1, "vintage": "ACS 2025 1-year", "year": 2025, "sources": ["acs_1yr"],
  "figures": {"workforce": 20, "age": 10, "commute": 10},   // icons per row (education/nativity have no figures)
  "rows": {"workforce": "Employed civilians 16+ by occupation", "age": "…", "commute": "…", "education": "…", "nativity": "…"},
  "groups": {   // the categories of each row, in display order
    "workforce": [{"key": "executive", "label": "Executives & managers", "icon": "c-executive",
                   "lines": "C24010 004 (male lines; female = male + 36)"},
                  {"key": "engineer"}, {"key": "scholar"}, {"key": "healer"}, {"key": "service"}, {"key": "clerk"},
                  {"key": "farmer"}, {"key": "builder"}, {"key": "maker"}],
    "age": [{"key": "child"}, {"key": "young"}, {"key": "midlife"}, {"key": "elder"}],
    "commute": [{"key": "drove_alone"}, {"key": "carpool"}, {"key": "transit"}, {"key": "walk"}, {"key": "other"}, {"key": "home"}],
    "education": [{"key": "less_than_hs"}, {"key": "high_school"}, {"key": "some_college"}, {"key": "bachelors"}, {"key": "graduate"}],
    "nativity": [{"key": "born_in_state"}, {"key": "other_state"}, {"key": "native_abroad"}, {"key": "foreign_born"}]
  },   // every entry has "label", "lines" and a suggested "icon" id (c-*; not yet in icons.js: fall back to a person)
  "rule": {"specialist_high": 1.5, "specialist_low": 0.67, "min_share": 0.01, "max_high": 4, "max_low": 2, "text": "…"},
  "national": { /* a row for the US (geos 0100000US); "specialists": [] and no "reliable" */ },
  "cities": {"41940": { /* a row */ }}   // every cities.json id; a city absent from all five tables → null
}
// a row:
{
  "workforce": {"total": 1056000, "counts": {"executive": 211000, …}, "shares": {"executive": 0.2, …},
                "figures": {"executive": 4, …}} | null,      // null when Census left the CBSA out of C24010
  "age": {"total": …, "counts": {…}, "shares": {…}, "figures": {…}, "median": 38.4 /* B01002_001, or null */} | null,
  "commute": {"total": …, "counts": {…}, "shares": {…}, "figures": {…}} | null,   // workers 16+ (C08301_001)
  "education": {"total": …, "counts": {…}, "shares": {…}, "bachelors_plus": 0.57} | null,  // adults 25+
  "nativity": {"total": …, "counts": {…}, "shares": {…}, "foreign_born": 0.42, "born_in_state": 0.31} | null,
  "specialists": [{"row": "workforce", "key": "engineer", "share": 0.26, "national": 0.074, "ratio": 3.5}],
  "reliable": true   // false for micropolitan areas (1-year margins of error are large there; the UI greys them)
}
```

* `counts` are whole people (rounded estimates); `shares` = count ÷ `total`, 3 decimals; every category of a row is
  present (a category can be 0). A row is null when Census left the CBSA out of that table (2025: 15 cities have no
  C24010 row, 10 no C08301 row) — never zeros.
* `specialists`: categories of any row whose share is ≥ 1.5× (up to 4, strongest first) or ≤ 0.67× (up to 2,
  strongest first) the national share; categories under 1% both in the city and nationally are skipped as noise.
  Ratios are computed from unrounded shares. Use them for the up/down chevrons and the "great person" call-out.

Category → lines (C24010 male line, female = +36): executive 004; engineer 007; scholar 011; healer 016 + 020; service
019 − 020; clerk 027; farmer 031; builder 030 − 031; maker 034 (they sum to `C24010_001`). Age (B01001 male, female = +24):
child 003-006, young 007-012, midlife 013-019, elder 020-025. Commute (C08301): drove_alone 003, carpool 004, transit 008,
walk 009, other 010, home 011 (shares of workers, not of all people). Education (C15003): less_than_hs 002-009,
high_school 010-011, some_college 012-014, bachelors 015, graduate 016-018. Nativity (B05002): born_in_state 003,
other_state 004, native_abroad 002 − 003 − 004, foreign_born 013. All five sums were verified to equal each table's
total line on the national row. Labels are plain words (original names; no game's unit names).

### districts.json (lazy)

Real industry specialisation from BLS QCEW annual averages (`bls_qcew`, ~40 industry slices), as strategy-game
districts, built by `pipeline/build/districts.py`. 2025 QCEW publishes metros as totals only, so **metro values are
sums of member counties** (cities.json `counties`), and LQ = (metro jobs in the district's NAICS ÷ metro total covered
jobs) ÷ (the same US ratio). The total is QCEW industry 10, all ownerships. About 670 kB: load on demand.

```jsonc
{
  "version": 1, "vintage": "BLS QCEW 2025 annual averages", "year": 2025, "sources": ["bls_qcew", "ipeds"],
  "rule": {"min_lq": 1.25, "min_jobs": 1000, "min_share": 0.01, "specialty_lq": 3.0, "specialty_jobs": 5000, "specialty_share": 0.005, "max_per_city": 5,
           "harbor_needs_water": true, "badge_lq": 6.0, "badge_share": 0.03, "college_share": 0.15, "text": "…(quote this in the UI)…", "county_note": "…"},
  "catalog": [{
    "id": "campus", "name": "Campus", "icon": "d-campus", "color": "#4a7bd0",
    "naics": ["5417", "6113", "5415", "5132", "5182"],   // codes summed for the district's score
    "own": [1, 2, 3, 5],                                  // QCEW ownership codes summed
    "sub": {"5417": "Research labs", "6113": "Universities", "5132": "Software", …},  // the listed specialities
    "badge": {"id": "scientific", "label": "Knowledge city", "labels": {"6113": "College town", "5132": "Tech city", …}},
    "description": "…", "caveat": null        // e.g. encampment: "Civilian defense staff only; …"
  }],
  "industries": {"3344": {"title": "Semiconductor and other electronic component manufacturing", "us_emp": 380000}},
  "national": {"emp": 155732363, "avg_pay": 76000},
  "cities": {"41940": {
    "emp": 1180000, "avg_pay": 152000, "counties": [2, 2],      // [counties with a disclosed total, member counties]
    "top": [{"naics": "3344", "emp": 45000, "lq": 15.1, "avg_pay": 251000, "oty_pct": 0.021,
             "suppressed": 0, "lower_bound": false}],           // up to 8 fetched industries by LQ (≥ 1,000 jobs,
                                                                // all ownerships; the 2-digit 31_33/52/22 excluded)
    "districts": [{"id": "campus", "lq": 2.82, "emp": 157377, "share": 0.133, "avg_pay": 190000,
                   "sub": "5415", "sub_lq": 4.66, "sub_emp": 60000,  // strongest speciality (null if none ≥ 1,000 jobs, LQ > 1)
                   "sub_lower_bound": false,  // the speciality's own value is a lower bound (show ≥)
                   "via": "broad",            // "broad" (the district passes) | "specialty" (only a speciality does)
                   "strength": 101000,        // jobs above the national norm, emp − emp/LQ: the ranking key
                   "suppressed": 2, "lower_bound": true}],   // passing the rule, strongest first, ≤ 5
    "badge": {"id": "scientific", "label": "Tech city", "district": "campus", "basis": "qcew",
              "text": "Computer services: 4.7× the national share of jobs"}  // "≥4.7×" when a lower bound;
                                                    // "Seat of government"/"Capital city" only for capital metros
           | {"id": "scientific", "label": "College town", "district": "campus", "basis": "ipeds", "withheld": true,
              "text": "Pennsylvania State University: R1 research university enrolment equal to 34% …"}
           | null
  } | null},                                                    // null: no member county has QCEW data
  "counties": {"06085": {"emp": 1100000, "districts": [["campus", 2.9, 150000]]}}  // [id, lq, emp], same rule
}                                                               // (no Harbor water test), every county with a total
```

Districts (fixed ids, in this order; NAICS 2022):

| id | name | summed NAICS (own) | specialities (`sub`) | badge id |
|---|---|---|---|---|
| campus | Campus | 5417, 6113, 5415, 5132, 5182 (all) | research labs, universities, software, computer services, data hosting | scientific |
| commercial_hub | Commercial hub | 52 (all) | 5231 securities, 524 insurance | commercial |
| industrial_zone | Industrial zone | 31-33, 211, 2121 (all) | 3361 autos, 3344 chips, 3254 pharma, 3241 refining, 331 metals, 211 oil & gas, 2121 coal | industrial |
| harbor | Harbor | 483, 4883 (all) | shipping lines, port services | maritime |
| theater_square | Theater square | 711, 512, 516 (all) | arts & sports, film, broadcasting | cultural |
| entertainment_complex | Entertainment complex | 713, 721 (all) | 7132 casinos, 713 amusement, 721 hotels | entertainment |
| aerodrome | Aerodrome | 481, 4881, 3364 (all) | airlines, airport services, aerospace | aviation |
| government_plaza | Government plaza | 921-927 (federal, state) | offices, courts/police/prisons, benefits, economic agencies, 927 space | governmental |
| encampment | Encampment | 928110 (federal, state) | defense civilians | militaristic |
| aqueduct | Aqueduct & dam | 22 (all) | 2211 power, 2213 water | utility |

* **Rule** (also in `rule.text`): a district appears when its summed LQ ≥ 1.25 and it has ≥ 1,000 jobs or ≥ 1% of the
  metro's jobs (`via: "broad"`), or when one of its specialities has LQ ≥ 3 with ≥ 1,000 jobs (`via: "specialty"`, e.g.
  Houston's oil and gas inside an average-sized Industrial zone: `lq` is then below 1.25). Districts are ranked by
  `strength` (jobs above the national norm, the larger of the district's and its qualifying speciality's), so a small,
  extreme speciality does not outrank what most of a city does; up to 5. Harbor needs a footprint hex that is water or
  next to water, or that a world.json river crosses.
* **Badge** = the strongest district's `badge`, unless a listed district has LQ ≥ `badge_lq` (6) and ≥ `badge_share`
  (3%) of the metro's jobs, in which case the strongest such district (Huntsville, Alamogordo: Military town). So
  `badge.district` is one of the city's `districts`, not always the first. The label is the speciality's nickname
  (`labels[sub]`) when that speciality has LQ ≥ 3, else the district's generic nickname — one vocabulary of nicknames:
  Knowledge city, Finance city, Factory town, Port city, Arts city, Resort city, Air hub, Government town, Military
  town, Utility town. A Government plaza in the national capital (cities.json `capital`) is "Capital city".
  `basis: "ipeds"`: when no Campus district passes because BLS withheld some of a member county's Campus rows, and R1
  universities' IPEDS 12-month enrolment is ≥ `college_share` (15%) of the metro's population, the badge is
  "College town" (`district: "campus"`, `withheld: true`; the campus is *not* in `districts`; State College, Ithaca,
  Champaign, Ames …). null when no district passes and no such rule applies ("diversified").
* Suppressed county rows (`disclosure_code` N, published as 0) are left out of the sums: `suppressed` = how many member
  counties had a withheld part of that value, `lower_bound` = suppressed > 0 (the UI shows "≥"). A value with no
  disclosed county at all is null, never 0. Big single employers are often withheld (e.g. the University of Michigan in
  Ann Arbor, Penn State), so Campus undercounts some college towns.
* Encampment here is QCEW NAICS 928110 (civilian DoD staff and state Guard employees). Uniformed troops come from
  military.json `cities`: the City View shows an Encampment when either file has one, with military.json's tier label.
* QCEW leaves out the self-employed, most farm workers, railroads and uniformed military; jobs are counted where the
  employer's establishment is, not where workers live.

### infrastructure.json (eager)

Tile improvements: roads and rail rasterised onto hex links (no polylines), plus ports and airports as sites. Built by
`pipeline/build/infrastructure.py` from `pdok_top250` (Kadaster BRT TOP250NL road and railway sections) and, when its
interim exists, `cbs_transport` (CBS seaports 85598NED and airports 37478hvv). `cbs_transport` is a soft dependency:
the builder runs without it, and `REQUIRES` lists it only while `data/interim/cbs_transport.json` exists, so its
arrival makes the builder stale. About 45 kB without sites.

```jsonc
{
  "version": 1,
  "vintage": {"roads": "Kadaster BRT TOP250NL", "rail": "Kadaster BRT TOP250NL",
              "ports": null | "CBS Seaports 2024, Aviation 2025, Road Freight 2024", "airports": null | "…"},
  "sources": ["pdok_top250"],                       // + "cbs_transport" once ports and airports are built
  "rules": {"roads": "…", "rail": "…", "ports": "…", "airports": "…"},   // selection rules, quotable in the UI
  "notes": {"ports": "Not built yet: …", "airports": "Not built yet: …"},  // only while cbs_transport is missing
  "units": {"tons": "metric tonnes", "cargo_tonnes": "metric tonnes", "enplanements": "passengers"},
  "road_classes": [{"id": "interstate", "name": "Motorway (snelweg)"}, {"id": "major", "name": "Main road (hoofdweg)"}],
  "rail_tiers": [{"id": "passenger", "name": "Passenger or mixed-use line"}, {"id": "freight", "name": "Freight-only line"}],
  "hubs": {"L": "Large airport", "M": "Medium airport", "S": "Small airport", "N": "Regional airport"},
  "roads": [[2321, 2322, 0, "A2"]],     // [cell a, cell b, class index, route name or null]; a < b, neighbours, unique pair
  "rail": [[2321, 2383, 0]],            // [a, b, tier index]; a < b, neighbours, unique pair
  "ports": [{"id": "A041797", "name": "Port of Rotterdam", "type": "coastal", "rank": 1,
             "tons": …, "domestic": null, "foreign": null, "imports": …, "exports": …, "year": 2024,   // metric tonnes
             "x": …, "y": …, "cell": 2868, "county": "GM1992", "cbsa": "GM1992", "state": "ZH"}],        // sorted by rank
  "airports": [{"id": "AMS", "name": "Amsterdam Airport Schiphol", "city": "Amsterdam", "hub": "L|M|S|N|null",
                "enplanements": …, "enplanements_prev": … | null, "cargo_tonnes": … | null, "year": 2025,
                "x": …, "y": …, "cell": …, "county": …, "cbsa": …, "state": "NH"}]   // sorted by passengers, desc
}
```

* **Links** join **neighbouring** cells and have no end on foreign land (`owner == -2`). At least one end is Dutch land
  (`owner >= 0`), except in a **causeway**: a group of water hexes (`owner == -1`) that a layer's links cross and that
  touches Dutch land hexes in at least two places keeps its water-to-water links (the Afsluitdijk, the Houtribdijk,
  the Delta Works, bridges over the large lakes); a group that touches fewer is a stub into the sea and is dropped.
  Each line is sampled every 1.5 km (half a 3 km hex radius), gaps are filled by a hex line walk, and a cell the line
  only clips at a corner is dropped (so a road along a row boundary does not zigzag). A pair appears once, with its best
  class (a motorway link is never also a main-road link). A line that crosses into Belgium or Germany stops at the
  last Dutch hex (TOP250NL holds no foreign roads).
* **Road classes** (TOP250NL `typeWeg`): 0 = `autosnelweg` (motorways, A-roads); 1 = `hoofdweg` (main roads, mostly
  N-roads). Regional roads (`regionale weg`), local roads, ferries (`veerverbinding`) and runways are left out. The class
  ids `interstate` and `major` are kept from the US original because `trade.py` prices path steps by them; only the
  `name` is Dutch. Route names come from the section's `aWegnummer`, `nWegnummer` and `eWegnummer`: `A2`, `N201`, `E312`
  (an E-number only when no A or N number exists); where several routes share a link the order is A, then N, then E,
  lowest number first. A main road without a number has the name null. **Rail tiers** (TOP250NL `vervoerfunctie` of a
  `trein` section): 0 = `personenvervoer` or `gemengd gebruik` (passenger or mixed use), 1 = `goederenvervoer`
  (freight only). A section with an unknown use is left out, not guessed. TOP250NL says how a line is used, not how
  busy it is. Road and rail work is map art, not statistics.
* **Ports** (`cbs_transport`): the seaports in CBS 85598NED, `tons` = total cargo handled in metric tonnes (not short
  tons). CBS gives no domestic/foreign split, so `domestic` and `foreign` are null. **Airports**: the airports in CBS
  37478hvv. `enplanements` keeps its key but holds CBS total passengers (not boardings only); `cargo_tonnes` (metric
  tonnes of air freight) replaces the US `cargo_lbs`, and is null when CBS has no value (not zero cargo). `hub` is a
  size class assigned in `pipeline/sources/cbs_transport.py`, not by CBS. Until `cbs_transport` is fetched and processed,
  `ports` and `airports` are `[]`, `vintage.ports` and `vintage.airports` are null and `notes` says so.
* A site's `cell` is the Dutch land cell at its point, else the nearest within 2 hexes; `x`/`y` stay the true position
  (a port's may be on water). `county` is that cell's centre municipality (`GMxxxx`); `cbsa` is the id of the
  `cities.json` city whose `counties` list holds it (null when the municipality is not a city); `state` is the
  province abbreviation from `states.json`.

### trade.json (eager)

Freight "trade routes" between FAF5 zones (`faf5`), domestic flows only (`trade_type` 1), newest FAF year. Built by
`pipeline/build/trade.py` (after infrastructure, whose road links the drawn paths follow). About 70 kB.

```jsonc
{
  "version": 1, "vintage": "FAF5.7.1, 2024", "year": 2024, "sources": ["faf5"],
  "rule": "The 40 largest domestic freight flows by value between FAF zones in different states …",   // quote in the UI
  "path_note": "FAF gives a shipment's start and end zones, not its route: …",                          // quote in the UI
  "units": {"value_musd": "million current US dollars", "tons_k": "thousand short tons", "tmiles_m": "million ton-miles"},
  "modes": [{"id": "truck", "name": "Truck"}, {"id": "rail", …}, {"id": "water"}, {"id": "air"}, {"id": "multiple"},
            {"id": "pipeline"}, {"id": "other"}],                  // FAF dms_mode 1..7, in this order
  "commodities": {"43": "Mixed freight"},                          // SCTG2 code → FAF's short name (codes used below)
  "national_musd": {"domestic": 19788731.6, "import": 3134841.1, "export": 2045950.5},   // all zones incl. AK and HI
  "zones": [{"id": "092", "faf": ["092", "341", "363", "423"], "name": "New York-Newark, NY-NJ-CT-PA", "short": "New York",
             "kind": "metro|rest_of_state", "states": ["CT", "NJ", "NY", "PA"], "cities": ["35620", "…"],   // population order
             "counties": 30,                                          // member counties on the map
             "anchor": {"cell": 3845, "x": …, "y": …, "city": "35620" | null} | null,
             "partners": [["251", 61923.5, "truck"]],                // top 5 partner zones, any state: [zone, value_musd, top mode]
             "totals_musd": {"within": …, "other_zones": …, "import": …, "export": …}}],   // sorted by id
  "routes": [{"a": "092", "b": "251", "rank": 1, "value_musd": 61923.5, "tons_k": 15089.1, "tmiles_m": 3471.2,
              "modes": {"truck": 0.7268, "rail": 0.01, "...": 0}, "top_mode": "truck", "top_commodity": "43",
              "dist_km": 306, "path": [3845, 3846, "…"]}]           // rank order (value, desc)
}
```

* **Zones**: Alaska and Hawaii are dropped (115 zones remain). The parts of one CFS area split by a state line
  (same CSA/CBSA code) are **merged** into one zone: `id` = its lowest FAF code, `faf` lists the parts. Member counties
  come from the 2023 OMB delineation (CSA or CBSA code within the part's state; Knoxville's 2017 CSA 314 is today's 315);
  a rest-of-state zone holds the state's other counties. Each cities.json city joins the zone holding most of its
  member counties. `anchor` = the biggest city's banner cell, or (no city) the land cell nearest the middle of the
  zone's cells; `null` only if neither exists.
* **Routes**: only flows between FAF parts in **different states** count, the two zones may share no state, and their
  anchors must be ≥ 250 km apart; both directions are summed; the 40 largest by value are kept. `modes` are value
  shares (sum to 1). `top_commodity` is the largest SCTG2 by value among each part pair's top 5. `path` is a chain of
  neighbouring cells from `a`'s anchor to `b`'s along the cheapest road links (Interstate < major < rail < cross-country
  < water steps): a drawing aid, not data (FAF assigns no route).
* Values are FAF model estimates in **million current dollars** (`value_musd`) and **thousand short tons** (`tons_k`), as
  FAF publishes them; say so in the UI. Pipeline-dominated routes (crude, gas) are real and should get their own style.

### military.json (eager)

Built by `pipeline/build/military.py` from `mirta` (`sources/mirta.py`), `dmdc_personnel` (`sources/dmdc.py`),
`oldcc_spending` (`sources/oldcc.py`) and `acs_5yr`. About 280 kB (mostly installations).

```jsonc
{
  "version": 1,
  "vintage": {"installations": "DoD MIRTA FY2025 (layer edited …)", "personnel": "DMDC, as of September 30, 2026",
              "spending": "OLDCC FY2024", "acs": "ACS 2024 5-year"},
  "sources": ["mirta", "dmdc_personnel", "oldcc_spending", "acs_5yr"],
  "rule": "A metro gets an Encampment when …",           // the Encampment rule, quotable as is
  "rules": {"tier": "…", "ranges": "…", "encampment": "…", "installations": "…",   // every selection rule as text
            "names": "…"},                       // the 2025 Army renames applied to MIRTA names, with the source URL
  "flagships": ["Naval Station Norfolk", …],             // the curated flagship list (names as in MIRTA)
  "caveats": "…",                                         // show where installation/personnel numbers appear
  "components": [{"id": "army", "name": "Army", "codes": ["usa"]}, {"id": "navy"}, {"id": "air_force"}, {"id": "marines"},
                 {"id": "army_reserve"}, {"id": "navy_reserve"}, {"id": "air_force_reserve"}, {"id": "marine_reserve"},
                 {"id": "army_guard"}, {"id": "air_guard"}, {"id": "other"}],   // Space Force sites are filed as air_force
  "installations": [{"id": "fort-bragg-usa", "name": "Fort Bragg", "component": "army", "joint": false,
                     "name_mirta": "Fort Cavazos",          // optional: only when `name` differs (see rules.names);
                                                           // ids keep the MIRTA spelling (fort-cavazos-usa = Fort Hood)
                     "status": "act|semi|care",           // closed (clsd) and excess (excs) sites are left out
                     "tier": "major|base|site",            // rules.tier: by boundary area / component, never headcount
                     "curated": false,                     // true: a flagship base made 'major' by the published list
                     "area_km2": 628.4 | null,             // null: MIRTA has no boundary for the site (incl. folded parts)
                     "parts": ["NNSY St Helena", …],       // optional: small parcels folded into this installation
                     "components": ["air_force", "marines"],   // optional: when the folded parts span components
                     "cells": [..] | null,                 // hexes whose centre the boundary covers (boundaries >= 200 km²)
                     "x": …, "y": …, "cell": …, "county": "37051" | null, "cbsa": "22180" | null,
                     "state": "NC",                        // where the point lies (county, else hex owner)
                     "state_filed": "NC"}],                // the state MIRTA files it under (UTTR: NV)
                                                           // sorted major → base → site, then by area
  "ranges": [{"id": "nevada-test-and-training-range-usaf", "name": "Nevada Test and Training Range",
              "component": "air_force", "area_km2": 11702.8, "cells": [..],   // never empty (see rules.ranges)
              "state": "NV",                  // its installation's point state when mapped (Fort Bliss: TX), else hex_state
              "hex_state": "NV",              // the state holding most of its hexes (Fort Bliss: NM)
              "installation": "…" | null, "name_mirta": "…",   // name_mirta optional, as for installations
              "components": ["air_force", "marines"]}],   // optional; the 30 largest boundaries: restricted ground
  "states": {"NC": {                                       // postal abbr; 50 states, DC and PR (no data → null)
    "personnel": {"active": {"army": …, "navy": …, "marines": …, "air_force": …, "space_force": …, "coast_guard": …, "total": …},
                  "guard_reserve": {"army_guard": …, "army_reserve": …, "navy_reserve": …, "marine_reserve": …,
                                    "air_guard": …, "air_force_reserve": …, "coast_guard_reserve": …, "total": …},
                  "civilian": {"army": …, "navy": …, "marines": …, "air_force": …, "defense_wide": …, "total": …},
                  "total": …} | null,                     // DMDC, by duty state
    "spending": {"total": 1.2e10, "contracts": …, "grants": …, "payroll": …,          // OLDCC, US dollars
                 "payroll_parts": {"civilian": …, "active_duty": …, "guard_reserve": …},
                 "pct_gdp": 0.021, "per_resident": 1150, "personnel": …,              // OLDCC's own personnel count
                 "top_counties": [{"name": "Onslow", "county": "37133" | null, "contracts": …}],   // top 10, OLDCC names
                 "top_vendors": [{"name": "Austal", "contracts": …}]} | null}},       // top 5 contractors
  "national": {"personnel": {…same shape…}, "personnel_scope": "50 states, DC and US territories …",
               "spending": {"total": …, "contracts": …, "grants": …, "payroll": …, "pct_gdp": …, "per_resident": …,
                            "scope": "50 states and DC"},
               "veterans": 16900000, "armed_forces_resident": 1100000, "acs_scope": "…"},   // ACS 5-year, 50 states + DC
  "cities": {"22180": {"tier": "garrison|fortress", "armed_forces": 36721, "share": 0.1212, "naval": false,
                       "installations": ["fort-bragg-usa"],   // up to 8 ids, largest first
                       "installation_count": 1}}             // only cities that pass the Encampment rule
}
```

* Tiers: `major` = active-duty (or other DoD) boundary ≥ 100 km², or one of the curated `flagships` (large bases on
  small land: Naval Station Norfolk, Naval Base San Diego, Wright-Patterson …; `curated: true`). Guard and Reserve
  sites are never `major` (`base` from 10 km², else `site`). Other active-duty sites are `base` from 1 km², else `site`.
  Parcels under 1 km² sharing a hex and component with a larger installation are folded into the nearest one
  (`parts`); the two Barry M. Goldwater Range halves (Air Force, Marine Corps) are one installation and one range.
* Encampment (cities): (a) an active non-Guard installation of tier `major` or `base` in one of the metro's member
  counties, or a range covering one of its hexes, **and** (b) ACS armed forces (`B23025_006`, by residence, summed over
  member counties) ≥ 1% of the 16+ population, or ≥ 2,000 **and** ≥ 0.3%: `fortress` at ≥ 3%, else `garrison`.
  `naval` when the qualifying Navy and Marine installations outweigh the Army and Air Force ones, a `major` counting 4
  and a `base` 1 (so a cluster of small Navy parcels does not make Washington naval). New York and Detroit do not
  qualify; the smallest qualifying shares are about 0.3% (Tampa, Kansas City, Providence).
* Installation-level headcounts are not published; never invent them. Veterans and armed forces by county live in
  counties.json (`veterans`, `armed_forces`), not here.
* `top_counties[].county` is null where OLDCC's county name does not match one on the map (Connecticut: OLDCC uses the
  old counties, the map the 2022 planning regions; Alaska and Hawaii are not on the map). Contract dollars are by place
  of performance, not where bases are.
* Not on the map: sites outside the lower 48 and a few island sites with no US land hex within two rings (Key West,
  San Clemente and San Nicolas Islands).

### wonders.json (eager)

Built by `pipeline/build/wonders.py` from `nps_boundaries` (`sources/nps.py`), `nps_visits`, `ipeds`, `herd`
(`sources/nsf_herd.py`) and `nhl_landmarks` (`sources/nrhp_nhl.py`). About 20 kB, 52 wonders.

```jsonc
{
  "version": 1,
  "vintage": {"parks": "NPS recreation visits 2025", "boundaries": "…", "universities": "NSF HERD FY2025; IPEDS …",
              "landmarks": "NPS National Register GIS (NHL subset)"},
  "sources": ["nps_boundaries", "nps_visits", "ipeds", "herd", "nhl_landmarks"],
  "rules": [{"id": "national_park", "kind": "natural", "kinds": ["natural", "recreation", "coastal", "monument"],
             "year": 2025, "text": "The 15 lower-48 National Parks …"},
            {"id": "park_unit", "kind": "natural", "kinds": […same…], "year": 2025, "text": "The 5 most-visited other …"},
            {"id": "research_university", "kind": "university", "year": 2025, "text": "The 20 universities …"},
            {"id": "landmark", "kind": "landmark", "curated": true, "text": "Hand-picked by this project …"}],
  "national": {"park_visits": 323014305, "park_visits_year": 2025, "r1_universities": 187},
  "wonders": [{"id": "nps-GRSM", "name": "Great Smoky Mountains National Park", "short": "Great Smoky Mountains",
               "kind": "natural|recreation|coastal|monument|university|landmark",   // must be in its rule's `kinds`
               "rule": "national_park", "rank": 1,   // rank within its rule
               "metrics": {…},                    // see below; unknown values are null
               "x": …, "y": …, "cell": …, "cells": [..] | null,   // cells: hexes a big park covers (protected land)
               "county": "37173" | null, "cbsa": "…" | null, "state": "NC", "curated": false,
               "listed_as": "…",                  // landmarks only: the name in the NPS layer
               "state_note": "…"}]                // optional: why state/county differ from the publisher's (Statue of Liberty → NY)
}
```

* `metrics` by rule. Parks: `{visits, year, area_km2, unit_type}`; the merged National Mall (`nps-MALL`) adds
  `visits_of` (the memorial its `visits` come from), `memorials` ({code: visits}) and a `note`: never add the memorial
  counts together. Universities: `{rd_usd, federal_usd, year, enrollment, enrollment_year, r1, med_school,
  reported_as?}` (dollars; `enrollment` is IPEDS 12-month unduplicated headcount, which includes online students;
  `reported_as` names a combined HERD report matched to its lead campus, e.g. Texas A&M with its Health Science Center).
  Landmarks: NPS sites `{visits, year, unit_type}`, NHLs `{designated, nhl_ref, note?}` (`note` when a value the
  NHL layer leaves blank was filled in by hand: Wrigley Field's 2020 designation).
* Park `kind` follows the NPS unit type: National Recreation Areas → `recreation` (Golden Gate, Gateway, Lake Mead),
  seashores and lakeshores → `coastal` (Gulf Islands), memorials, historic sites and battlefields → `monument`, plus
  overrides for the National Mall and the Gateway Arch (a National Park, but a monument); everything else `natural`.
  `rule.kind` stays "natural" for old readers; `rule.kinds` lists what the rule allows. Parks of any of these kinds
  have `metrics.visits` and may have `cells` (protected land): readers should key on `rule` (national_park,
  park_unit), not `kind`, for visits and protected land.
* `rank` is 1-based within the wonder's rule; curated landmarks are ranked alphabetically (not by importance).
  Recreation visits are counted differently by unit type, so parks are ranked only within their rule (the rule text
  says so). Wonders are in rule order: national_park, park_unit, research_university, landmark.
* `state`/`county`: the publisher's filed state wins when the point lands across a border river on the 1:20M county
  outlines (Gateway Arch → St. Louis city). The curated landmarks never repeat a site a park rule already holds
  (Hoover Dam was dropped for Golden Spike because Lake Mead NRA is a park-unit wonder). Statue of Liberty: NPS files it under NJ,
  but Liberty Island is part of New York County, so `state` "NY", `county` "36061" with a `state_note`.

### disasters.json (lazy)

Built by `pipeline/build/disasters.py` from the sources `fema_declarations` (`pipeline/sources/openfema.py`) and
`noaa_billions` (`pipeline/sources/noaa_billion.py`). About 160 kB.

```jsonc
{
  "version": 1, "sources": ["fema_declarations", "noaa_billions"],
  "vintage": {"fema": "OpenFEMA declarations as of 2026-11-25", "noaa": "NOAA NCEI billion-dollar disasters 1980–2024 (final release)"},
  "fema": {
    "window": ["2000-01-01", "2026-11-25"], "as_of": "2026-11-25",     // as_of = the day the declarations were fetched
    "rule": "Distinct major-disaster (DR) declarations naming the county …",   // full text, quote it in the UI
    "types": [{"id": "hurricane", "name": "Hurricanes & tropical storms", "incident_types": ["Hurricane", "Tropical Storm", "Tropical Depression", "Typhoon"]},
              {"id": "flood", …}, {"id": "fire", …}, {"id": "severe_storm", …}, {"id": "winter", …},
              {"id": "other", "incident_types": []}],          // other = every FEMA incidentType not listed above
    "counties": {"columns": ["geoid", "total", "hurricane", "flood", "fire", "severe_storm", "winter", "other", "last_date"],
                 "rows": [["01001", 14, 3, 2, 0, 8, 1, 0, "2025-04-02"]]},   // world.json counties order; 0 = none declared; last_date null if none
    "states": {"TX": {"total": 120, "statewide": 3, "by_type": {"hurricane": 30, "...": 0}}},   // every DR disaster in the state (incl. AK, HI, territories)
    "recent_days": 365,
    "recent": [{"disaster": 4870, "type": "hurricane", "incident_type": "Hurricane", "title": "Severe Storms And Flooding",
                "date": "2026-10-02", "state": "FL", "counties": ["12086"], "statewide": false, "areas": 1}]
                // declared within recent_days of as_of, newest first; counties = map GEOIDs only (CT mapped to regions),
                // areas = FEMA's designated-county count (also counts areas off the map, e.g. Alaska or Puerto Rico)
  },
  "noaa": {
    "years": [1980, 2024], "final": true, "unit": "USD, CPI-adjusted", "rule": "…",
    "types": [{"id": "drought", "name": "Drought"}, {"id": "flooding"}, {"id": "freeze"}, {"id": "severe_storm"},
              {"id": "tropical_cyclone"}, {"id": "wildfire"}, {"id": "winter_storm"}],
    "states": {"TX": {"count": {"drought": 20, "...": 0}, "cost_usd": {"drought": 4.4e10, "...": 0}}},   // incl. AK, HI, PR, VI, GU
    "national": {"events": 403, "cost_usd": 2.92e12, "deaths": 16000,
                 "by_year": [{"year": 1980, "events": 3, "cost_usd": …}],      // from the national event list
                 "costliest": [{"name": "Hurricane Katrina (August 2005)", "type": "Tropical Cyclone", "begin": "2005-08-25",
                                "cost_usd": 2.0e11, "deaths": 1833}]}          // top 10 by CPI-adjusted cost
  }
}
```

NOAA events span many states: never add state costs together into a national figure (use `national`). The shared
helper `disasters.county_declarations(fema_interim, geoids)` gives the per-county counts used by the `disasters` lens,
the counties.json column and this file, so the three always agree.

## sources.json

A list of `{id, title, publisher, homepage, license, description, used_for, vintage, files: [{file, url, retrieved, sha256, bytes}]}`.
`files` lists only files the latest `process()` used (`_files`), or every manifest entry if the source didn't say. A file
saved by `download_prefix()` has a `partial` note in the manifest, and its `sha256`/`bytes` describe the saved part.

## Browser module boundaries (web/js)

* `world.js`: `prepareWorld(world, cities, extras) → w` with `w.grid`, `w.raw`, `w.stateColor[]`, `w.cityByCell: Map<cell, city>`;
  `applyLens(w, lens, band = null)` sets `w.colors`/`w.rgb`; exports `WATER = -1`, `FOREIGN = -2`.
* `camera.js`: `Camera` with `fit()`, `toScreen()`, `toWorld()`, `zoomAt()`, `panBy()`, `centerOn()`, `flyTo(x, y, scale, ms)`,
  `step(dt) → bool stillMoving`, `view()`.
* `render/*`: map drawing and banners. `main.js` owns input, state and wiring. `ui/*` owns DOM panels.
* The `state` object (owned by `main.js`, read by `render/*`): `cities`, `lens` (a lenses.json lens or null = terrain),
  `band` (`[t0, t1]` in normalised lens units 0..1, or null: cells outside are dimmed, see `applyLens`), `hoverCell`,
  `selectedCity` (a city object or null), `selectedState` (a state index, abbr, fips or `{index|abbr|fips}`, or null;
  resolved with `world.js` `stateIndex(w, ref)`), `showResources`.
* `render/snapshot.js`: `renderToCanvas(target, cam, w, state, nation, opts) → {cam, hits}` draws a full frame off-screen
  (share images, OG cards) without touching the on-screen cache. `target` is a canvas, OffscreenCanvas or 2D context;
  `opts`: `banners = true`, `overlay = true`, `dpr = 1`, `fit = "contain"|"cover"|"same"`, or an explicit `scale`, `x`, `y`.

## Browser extension API (window.__app; main.js "extension API", app/api.js)

Extensions live in `web/js/ext/<name>/index.js` and export `install(app)`; `ext/index.js` loads `cityView`, `advisors` and
`layers` (roads, rail, forts, ports, airports, wonders and trade routes). The API:

**Data.**
* `app.data.<name>`: the core files (`world`, `cities`, `states`, `nation`, `lenses`, `resources`, `sources`) are loaded
  before anything runs. Optional files: `undefined` until loaded, `null` when missing (404) or invalid.
* `app.loadData(name) → Promise<data | null>`: loads `data/<name>.json` once (cached promise; later calls return the same
  promise) and sets `app.data[name]`. Emits `"data"` `{name, data}` when it arrives. `infrastructure`, `military`,
  `wonders`, `trade` are requested automatically right after the first frame; `citizens`, `districts`, `disasters` (and
  `counties`) only when something calls `loadData`. `app.loadCounties()` = `app.loadData("counties")`.

**Static map layers** (art that belongs in the cached map, drawn once per cache render):

```js
const off = app.registerStaticLayer({
  id: "roads",                 // unique; registering the same id again replaces the layer
  z: 55,                       // where it draws among the built-in steps (app.layerZ / render/map.js Z)
  draw(ctx, vp, w, o) {},      // required. ctx starts in world km (saved/restored around the call)
  visible() { return on; },    // optional; false = not drawn, not hit-tested (part of the cache key)
  sig() { return "v1"; },      // optional; any string that changes when the art must re-render (cache key)
  minRpx: 6, maxRpx: Infinity, // optional zoom range in hex radius css px (drawn when minRpx <= Rpx < maxRpx)
  hit(xKm, yKm, Rpx) { return item | null; },   // optional hover / click test, pointer in world km
  tooltip(item) { return "<b>html</b>" | {text: "plain"} | null; },  // optional; a string is HTML: escape data yourself
  click(item, ev) { return true; },             // optional; true consumes the click (see below)
  warm(ctx, vp, w, o) {},      // optional; paint sprites for vp's zoom in idle time (stamps may land anywhere)
  snapshot: true,              // default true: drawn into share images too
});
off();   // or app.unregisterStaticLayer("roads" | layer)
```

* `o` = `{Rpx, s, dpr, lod, lens, selectedCity, showResources, snapshot, app, cells, range: {r0, r1, c0, c1},
  world(), screen(), toScreen(x, y) → [css px]}`. `cells` are the visible cell indices; `o.screen()` switches ctx to
  screen css px of the cache canvas (use `o.toScreen`), `o.world()` back. Use sprites (`render/art/sprites.js`
  getSprite/drawSprite) for anything richer than a few paths.
* Built-in z steps: `WATER 10`, `LAND 20` (land tiles), `GRID 30`, `GLYPHS 40` (terrain), `RIVERS_BORDERS 50`, `CITIES 60`
  (city tiles), `FOG 70` (edge mist), `RESOURCES 80` (screen-space icons), `LABELS 90` (state names). A layer with z
  between two steps draws after the lower one; equal to a step = right after it. Suggested slots: 45 terrain
  improvements, **55 roads and rail**, 58 restricted ground / protected land hatching, **65 sites** (ports, airports,
  forts, wonders, plaques), **85 trade routes** (above resources, under state names).
* The cache key includes every layer's id, `visible()` and `sig()`, so toggling or restyling re-renders the cache and
  nothing else does. Errors in `draw`/`hit`/`sig`/... are logged once per layer and the layer is skipped.
* **Performance**: nothing may animate continuously (an idle map draws no frames); keep each layer under ~3 ms per cache
  render at typical zooms (time it with `drawStatic(..., {layers: app.staticLayers(), timings: T})`: it reports
  `layer:<id>`); precompute geometry once (not per draw); cull to `vp`.
* `app.staticLayers()` lists the registered layers; `app.hitLayer(mx, my)` (screen css px) → `{layer: id, item} | null`.

**Hover and click.** The hover tooltip asks the layers (highest z first, only those drawn at the current zoom) after the
city banners: the first non-null `hit()` wins and its `tooltip(item)` is shown (the cell tooltip otherwise). The
`"hover"` event payload is `{cell, city, resource, x, y, layer, item}` (`layer` = id or null). A click builds
`ev = {cell, city, resource, state, x, y, pointerType, layer, item}`; outside a mode the layer's `click(item, ev)` goes
first (true consumes it), then the `"mapclick"` handlers, then the default (select city/state). While a mode is active
(City View, advisors) the `"mapclick"` handlers go first and the layer's `click` only after them.

**Map toggles.** `app.ui.addMapToggle({id, label, icon, get() → bool, set(on), title?, default?}) → remove()`: a switch
in the "Map" menu next to the Resources toggle in the lens dock (one button + a small menu, so it fits phones). `set` is
yours (flip the state your layer's `visible()` reads); main redraws. The hash key `layers` lists the switches that are on
(`#layers=roads,rail,military`, `layers=none`) and is written only while some switch differs from its default; switches
added after load are set from it, and ids whose extension has not loaded yet stay in the URL. `app.ui.mapToggles()` →
`[{id, label, on}]`. `app.ui.setMapToggle(id, on) → bool` switches one from code exactly as the menu would (redraw,
hash), e.g. an advisor's "show roads, rail and forts" button; false if no toggle has that id (yet).

**URL.** Core keys: `lens`, `city` (CBSA id), `state`, `at`, plus extension keys (`advisor`, `layers`, ...).
* `#state=` accepts a FIPS code (`48`, `6`), a postal code (`TX`, `tx`) or a state name; a link keeps the form it
  was opened with.
* `at=x,y,z`: `x`, `y` = the map-km point at the centre of the screen (rounded), and `z` = **log2(camera scale ÷
  home-fit scale)**, the zoom relative to the "whole country fits" view: `0` = home framing, `1` = twice as close,
  negative = zoomed out past it. It is relative so a link frames the same area on any screen size; it is *not* the
  absolute scale (css px per km) that `app.flyTo(x, y, scale)` and `camera.scale` use. Convert with
  `scale = fitScale × 2^z`. `at` is written only once the user (or an extension) has moved the camera.
* When the hash is written: during a fly-to the link names the **destination** right away (within one 350 ms debounce
  of the flight starting); after a pan or wheel zoom it catches up 350 ms after the camera settles; `app.setMode`
  writes it on the next task. Lens, selection and mode changes push a history entry (Back undoes them); camera moves
  replace the current one. `app.hash.flush()` writes immediately (Share calls it before copying).

**Optional state and debug handles** (not data contracts; don't rely on them from other extensions without asking):
* `state.cityBadges`: an optional `Map<city id, {label, color: "#rrggbb"}>` that `render/banners.js` reads to draw a
  city-type tab on banners that show their yield row. Filled by `ext/cityView` from districts.json; absent = no tabs.
* `app.cityView.model`: read-only getter on the City View's current model (debugging).
* `app.mapArt = {model, on, layers}`: added by `ext/layers` for debugging. `model` holds `installations`, `ports`,
  `airports`, `wonders`, each item `{data (the json row), cell, x, y}`. The layers' hit items have the shape
  `{kind: "fort"|"range"|"port"|"airport"|"wonder"|"route", data}` (route items: `data.route` with `a`/`b`); the
  advisors rely on that shape for map-to-dashboard links, so keep it.

**Who reads which fields.** The advisors read every counties.json column after `cell`, military.json `states`, districts.json
`cities` and `counties`, and citizens.json `cities`; the City View reads citizens.json, districts.json, military.json
`cities`, trade.json zones and infrastructure.json `cbsa`. Update `web/js/ext/advisors` and `web/js/ext/cityView`
when renaming a field in those files.

**Lenses.** Legend ticks print numbers only (plus short units: %, $, min, /km²); a longer `unit` is printed once under
the ticks, so keep `unit` a plain phrase ("adherents per 100 residents"), not part of the number. `lens.note` is shown in the legend; `format: "category"` lenses get a swatch legend (see lenses.json).
