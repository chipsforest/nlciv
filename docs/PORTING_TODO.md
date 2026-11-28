# Porting TODO: US-specific references still in the code

The text pass changed the README, `web/index.html`, the share image, the help and Almanac intro, the trailer
captions and the plain geography labels ("States" to "Provinces", "Counties" to "Municipalities" in generic UI).
Everything below was **not** changed. Either the wording depends on data a builder has yet to produce, or the file
belongs to another workstream. Line numbers are from the moment this list was written and will drift: grep for the
quoted text.

Naming rule used in the UI: the data schema keeps the keys `states` and `counties`. The Dutch provinces are the
`states` and the municipalities (gemeenten) are the `counties`. Only labels were changed.

How to use this list: tick an item when the builder that feeds it is ported and the wording matches the real Dutch
source. Source names must come from the `SourceInfo` of the matching module in `pipeline/sources/`.

## 1. Files outside the text workstream (need an owner)

- [x] `web/js/format.js:12` `dollars = ... "$" + ... "en-US"`. Done: `CURRENCY = "€"` is exported from `web/js/format.js`
  and `money`, `dollars`, `advisors/core/fmt.js` (re-exported), `cityView/fmt.js`, `cityView/screen.js` and
  `ui/lenses.js` use it. The unit key `"usd"` stays (it only means "currency amount"). Other `$` places: section 6.
- [x] `web/js/format.js:12-13` `toLocaleString("en-US")` (also `web/js/ext/advisors/core/scatter.js:59`,
  `core/table.js:71`, `web/dev/trailer/storyboard.js:36`). Decided: numbers stay in English format (the UI is in English).
- [x] `web/js/main.js` `#state=`: now accepts a province code (`PV22`, any case) or a province name (English or the
  Dutch spelling, accents ignored). US FIPS and postal codes in old links match nothing and are ignored (no selection).
  The app writes the `fips` field (`PVxx`) into the URL. Other main.js leftovers done: the px-per-km zoom literals are
  derived from the grid radius (`CITY_HEX_PX`, `PROVINCE_HEX_PX`), the PNG file name starts with `netherlands-`, and the
  recent-lens storage key is `nlciv.recentLenses` (the old `civusa.recentLenses` is not read: no stored value means the
  default row).
- [x] `web/js/ui/statePanel.js:39` the sub-line shows `code PV22`: reads fine as a province code. No change.
- [x] `web/js/ui/yieldReport.js` `stateScope()`: DC, Alaska and Hawaii logic removed. The note now says "Ranks the N
  provinces on the map; X residents are in the national total but not ranked" only when the CBS national total exceeds
  the sum of the provinces. Also reworded: "Most workers" is "Most jobs", the ACS descriptions are CBS, "Metros" tab and
  titles say "Cities", "states" say "provinces", "current dollars" says "current prices (euros)".
- [ ] `web/js/render/map.js:530` comment "dimmed US cells"; `web/js/render/map.js:591` comment "Small states (DE, RI, CT,
  NJ, MD, DC...)": the province name labels are drawn from `states[].abbr`. Check the Dutch abbreviations (for example
  `GR`, `FR`, `DR`, `OV`, `FL`, `GE`, `UT`, `NH`, `ZH`, `ZE`, `NB`, `LI`) fit.
- [ ] `web/js/render/art/terrain.js:373` "Albers equal-area conic of the pipeline (pipeline/core/geo.py Albers +
  MapProjection); keep in sync": the projection may change for the Netherlands. Keep the JS and Python in sync.
- [ ] `web/js/render/art/terrain.js:452` "Township-and-range country: fields squared to the meridians. Rotating north by
  the Albers convergence...": a US land-survey look for farmland. Dutch farmland is polder parcels, so the field art
  needs a Dutch look (and the rotation needs the new projection).
- [ ] `web/js/render/art/improvements.js:19,483,531-532` FAF mode palette and comments; `:29,97,135,163` "Interstate"
  road class naming (class 0 is the motorway, 1 the major road; only the comments say Interstate); `:258` "100M+ short
  tons" port tonnage tiers; `:369` "no FAA hub class". The tier thresholds are tuned to US tonnage. Rank Dutch ports (CBS
  85598NED) and choose the tiers.
- [x] `web/js/render/art/people.js:304` label "US citizen born abroad" is now "Citizen born abroad", and the two other
  nativity labels say "province". The slot keys (`native_abroad`, ...) are the schema's. Still open: the CBS origin split
  is Netherlands, Europe excluding the Netherlands, outside Europe (`cbs_regional`), which does not map onto these four
  figures; decide with the citizens builder. See section 3.
- [ ] `pipeline/__main__.py:12-13` help text still says "build usaciv.zip ... usaciv-source.zip" while
  `pipeline/package.py` builds `nlciv.zip` and `nlciv-source.zip`.
- [ ] `docs/DATA_CONTRACTS.md` still describes US shapes (FIPS, counties as US counties, `county_samples` per US cell,
  owner `-2` for Canada and Mexico, ACS interims, `tables.cover` NLCD ids). It was out of scope for the text pass.
- [ ] `web/og-image.png` is the upstream 1200x630 render of the US map. The social-card tags that referenced it were
  removed from `web/index.html`. Delete the file or replace it with a Dutch render once a live site exists, then re-add
  `og:image` and `twitter:image` (and `twitter:card` as `summary_large_image`) with an absolute URL.
- [ ] `docs/images/*.jpg` are the upstream US screenshots. They are no longer used in the README. Remove them or move
  them under an `upstream/` folder.
- [ ] `web/index.html` favicon (an inline SVG with a five-point star on a blue disc) and the `★` in `.brand-emblem`
  are generic, but a Dutch emblem would be nicer. The `theme-color` is unchanged.
- [ ] `pipeline/package.py` ships `nlciv-source.zip` in the site, but the in-app help now links to the GitHub
  repository instead (`web/js/app/help.js`). Either keep both or drop the zip.

## 2. Almanac and help text (web/js/ui/pedia.js)

- [x] `pedia.js` "About this map": the cities paragraph now states the municipality rule (from `nation.json` `cities`,
  75,000 inhabitants plus the largest municipality of a province with none) and the projection is named (Amersfoort /
  RD New, EPSG:28992, as in `pipeline/core/geo.py`).
- [x] `pedia.js` "Yields" page, "Amenities & housing": now says home value is the average WOZ value (CBS) and that
  income, rent, employment and unemployment tables are not loaded yet (they show as "–"). Rewrite again when the CBS
  income and labour tables are loaded.
- [x] `pedia.js` "Terrain" page: the Land cover, Relief and Water tables come from `world.json` `tables` (TOP250NL
  classes, written by the Dutch world builder). `web/js/terrain.js` `DEFAULT_TABLES` (the fallback) now holds the same
  Dutch classes instead of the NLCD ones. Still to check: the first sentence ("AHN laser altimetry on land, ETOPO1 for
  the sea") against the builder (`pdok_ahn` and `etopo` are not both in `data/interim` yet).
- [ ] `pedia.js` "Lenses" page: still describes the 7-point sampling per hex ("Each hex is sampled at 7 points...").
  That comes from `county_samples` in the US world builder. Keep or rewrite to match the new builder.
- [ ] `pedia.js` "Provinces" page says ranks are like "#3 of 12". Check that the states builder ranks the 12 provinces.
- [ ] `pedia.js` "Resources" page: now says "power plants, wind farms, solar parks and oil & gas fields". Check against
  the resources the builder produces (the US version also had coal and metal mines, and `CATEGORY` still has
  `mineral` and `agri`).

## 3. City View (web/js/ext/cityView/)

All of these wait for the cities, citizens, districts and counties builders.

- [ ] `citizens.js:1,9,130,155,196-198,203` ACS 1-year, table ids (`C24010`, `B01001`, `C08301`, `C15003`, `B05002`,
  `B01002`), "Census published none of the citizen tables...". Needs CBS wording (occupations, age, commute,
  education, origin) and CBS table ids.
- [ ] `citizens.js:57-59,71` the `nativity` categories: "was born in the state they live in", "was born in another
  U.S. state", "was born a U.S. citizen abroad or in a U.S. territory", labels "This state", "Other state", "U.S.
  citizen abroad". The CBS origin split is different (see `people.js:304` above). Rewrite the sentences and labels.
- [ ] `citizens.js:8` comment example "San Jose ... (US: 1 in 14)".
- [ ] `districts.js:1,96,113,128,162,164,184,186,204` (line 202: "railroads" removed from the "leaves out ..." sentence, the
  rest of that sentence is still the QCEW coverage) BLS QCEW, NAICS, "BLS withheld", "member counties",
  "federal and state only for the Government plaza", "leaves out the self-employed, most farm workers, railroads and
  uniformed military". The Dutch industry classification is SBI 2008 (`cbs_economy`).
- [ ] `index.js:8,66,73,220` "(ACS C24030...)", "(BLS QCEW)" in the quick panel note and the map legend line
  "districts: real specialisations (BLS QCEW)".
- [ ] `model.js:41,60,81,88,154-155` comments and the label `"Undisclosed by BEA"` (a user-facing label). CBS does not
  work the same way; check whether an "undisclosed" row is needed at all.
- [ ] `screen.js:129` "Census population estimates (July 1, today's metro borders). They differ slightly from the ACS
  count above."
- [ ] `screen.js:169` "ACS 5-year county estimates".
- [ ] `screen.js:200,206,227-229` BEA withholding texts ("BEA withholds some county figures...", "BEA GDP by county",
  "Undisclosed = GDP that BEA withholds"). The wording "NL" and "national" was applied to the comparison values only.
- [ ] `screen.js:249` "table C24030 (where residents work, by where they live)".
- [ ] `screen.js:329-330` the foot: "Census population estimates; ACS 5-year county estimates; EIA, MSHA and USGS
  sites. Ranks are among all N metro and micro areas on the map." Rebuild this from the source list.
- [ ] `screen.js:116` "county population density x hex area". The word "county" here means the municipality once the
  data is Dutch; the wording was left because it is part of a longer technical sentence.
- [ ] `charts.js:50,51,63` and `figures.js:11` comments about the "U.S." value (code is generic: the tick is the national
  value).
- [ ] Concept: a US "metro or micro area" (CBSA) is used as the unit of a city (`cities.json` `metro`, `member counties`,
  `states` list per city, "Metros" tabs). Decide the Dutch unit and then rename "Metro" / "micro" in the UI (see
  section 4).

## 4. Advisors (web/js/ext/advisors/)

Advisor pass (done): every advisor except Commerce is now honest for the Dutch data. Views whose data is not on disk
show an empty state (`emptyState()` in `core/view.js`: what the advisor will show, which source feeds it, "not fetched
yet"); People, Prosperity & Housing, Land and Explorer draw real CBS and Kadaster figures. Level labels are Provinces,
Cities and Municipalities (the ids `states`, `metros`, `counties` are unchanged).

- [x] Labels: "Metros" to "Cities" (the 56 whole-municipality cities), "State" to "Province", "County" to
  "Municipality" in `core/data.js`, `core/lenses.js`, `index.js` and all views except Commerce.
- [x] `core/data.js`: ACS/BEA/Census defaults, `$` units, `nlcd`, `census_gazetteer`, `eia_860m` source ids, "Rolled up
  from counties" texts, the Metro "Type" field, rent and rent-burden fields, the military adapter (`extendMilitary`) and
  the pasture and grass land keys are gone or reworded to CBS / Kadaster wording. `energy_mw` of a city is null, not 0,
  when there is no resources file. `shortCounty` returns the CBS name as it is.
- [x] `core/lenses.js`: "Growth by province" / "Growth by city" (CBS 70072ned); the US science-jobs lens was removed.
- [x] `index.js`: Military advisor removed from the dock and the council (no Dutch defence data exists; unknown
  `#advisor=military` falls back to the council). Advisors with an empty state carry `pending: true` and say "No data
  loaded yet." on their council card. Role "Keeper of the Census" is now "Keeper of the Register".
- [x] `views/economy.js`, `knowledge.js`, `culture.js`, `energy.js`: empty states (sources named from `sources.json`).
- [x] `views/people.js`: Dutch wording, Municipalities / Cities / Provinces growth chart (municipalities use the
  `growth` lens of `lenses.json`), no 250K metro floor.
- [x] `views/prosperity.js`: rebuilt around WOZ home values, owner-occupied / rented / housing-corporation shares (a
  value spread, a scatter, tenure by province, a municipality table), plus a "Not shown yet" block for income, rents
  and unemployment.
- [x] `views/land.js`: TOP250NL land cover text, sand lens, agricultural land (CBS land use 2022) by municipality and
  province, a municipality table. The "who works the land" chart (US farm workers) is gone.
- [x] `views/explorer.js`: Dutch presets and placeholders; saved columns and axes (`advisors.explorer.v1`) that name a
  column which no longer exists are dropped, so a US-era saved setup cannot break the view.
- [ ] `views/military.js` is orphaned (not in `ADVISORS`, never loaded) and still the whole US view. Delete it, or
  rewrite it when a Dutch defence source exists (`pdok_top250` has military training grounds, nothing else).
- [ ] `core/data.js` `extendDistricts` and `extendCitizens` still describe the US file shapes (BLS QCEW, ACS labels and
  sources). They only run when `districts.json` / `citizens.json` exist; rewrite with the Dutch builders (section 3).
  The Explorer requests both files, so the console shows two 404s when it opens until they exist.
- [ ] `core/frame.js:7` comment "km bbox of the lower 48" (a comment; the code frames the Dutch land hexes).
- [ ] Economy: once `cbs_economy` (GDP by industry, jobs by SBI 2008) is fetched and built, rebuild the dashboard (GDP
  circles per city, GDP by industry, specialisation by location quotient, growth against output). The US version of
  this view was replaced, not kept; the upstream `usaciv` still has it.
- [ ] Knowledge: needs education (85525NED) and occupations (86277NED) from `cbs_regional` and the DUO universities
  (`nl_wonders`). There is no Dutch broadband source.
- [ ] Culture: needs `nl_wonders`, `pdok_wetlands`, `cbs_religion`, `rivm_health`, `knmi_hazards`. Faith is a 2010-2015
  survey by province and COROP region only.
- [ ] Energy & Resources: needs `resources.json` from `rvo_energy` and `nlog_subsurface`; the Dutch resource types
  (wind, solar, thermal and nuclear plants, oil and gas fields) differ from the US groups.
- [ ] Prosperity & Housing: income, rents, unemployment and low-income measures are not built (the
  `cbs_regional` fetch already selects `Werkloosheid_128`; the counties builder does not carry it). WOZ growth over time is not
  built either (only the 2026 value).
- [x] `views/commerce.js`, ports, airports and roads: now reads the Dutch `infrastructure.json` (metric tonnes from
  `units.tons`, `cargo_tonnes` for air freight, "passengers" for `enplanements`, no "lower 48", USACE or FAA text, imports
  and exports shown only where a port has them, every airport drawn on the map, not only hubs). While `ports` and
  `airports` are empty (cbs_transport not fetched) the tiles, the Ports, Airports and On the map sections and the
  caveats say "data not fetched yet" instead of drawing blanks.
- [ ] `views/commerce.js` the trade-route part (`trade.json`, FAF5 zones, zone detail "counties", "rest of the state",
  MUSD = million dollars) is only shown when `trade.json` exists and still assumes the FAF shape. Rebuild around the
  Dutch trade builder (provincial freight, `cbs_transport`) when it exists.

## 5. Map layers (web/js/ext/layers/)

- [ ] `index.js:1` comment "Interstates and major highways".
- [ ] `index.js:17` Military toggle title: "DoD installations as forts, the largest ranges as restricted ground".
- [ ] `index.js:19`: the trade toggle title was shortened to "The 40 largest freight flows between provinces"; check the
  number 40 and the "between provinces" claim against the Dutch trade builder.
- [ ] `index.js:14,16`: the roads title ("Motorways and major roads (as map art)") and the hubs title ("Seaports and
  airports (CBS statistics)") were written from the SourceInfo texts; check them against the infrastructure builder.
- [ ] `tips.js:2,29,33,48,61,69,102,106` tooltips: "short tons", "USACE principal ports", "FAA CY enplanements and
  all-cargo data", "DoD MIRTA. Sized by boundary area", "30 largest DoD boundaries (MIRTA)", "FAF ... estimate", "FAF
  records where freight starts and ends".

## 6. Currency symbol `$`

Dutch figures are in EUR (`cbs_economy` says "regional GDP in EUR"). Done: the shared constant `CURRENCY` in
`web/js/format.js` is used by `format.js`, `advisors/core/fmt.js`, `cityView/fmt.js`, `cityView/screen.js`,
`ui/lenses.js`, `ui/infoPanel.js` and `ui/yieldReport.js` (through `money` and `dollars`), so Explorer and the legends show
`€575K`. Still printing `$` (other owners): `advisors/core/data.js` units ("$ per year", "$ per resident", "$ per job
per year"), `views/military.js` ("$ per resident"), `views/culture.js` ("$1B+"), `ext/layers/tips.js` (`$${...}`,
"trillion"/"billion"/"million" in the `usd` helper) and the lens units in `lenses.json` (data). The original list:
`web/js/format.js` (`dollars`), `web/js/ext/advisors/core/fmt.js:55` (`$${count3(v)}`) and the `money` and `usd` formats,
`web/js/ext/advisors/core/data.js` units ("$ per year", "$ per resident", "$ per job per year"),
`web/js/ext/cityView/fmt.js`, `web/js/ext/cityView/screen.js`, `web/js/ext/advisors/views/commerce.js`, `economy.js`,
`prosperity.js`, `military.js`, `culture.js` ("$1B+ events"), `web/js/ext/layers/tips.js` (`usd`),
`web/js/ui/infoPanel.js`, `web/js/ui/lenses.js`, `web/js/ui/yieldReport.js` (`dollars`, `money`), and the lens units in
`lenses.json` (data). The trailer storyboard was already switched to `€`.

## 7. Trailer (web/dev/trailer/)

- [ ] `storyboard.js` is still the US storyboard (see the TODO at the top of the file). It looks up the cities "New
  York", "Seattle" and "San Jose" by name (`F.city("New York")`), uses US map-km camera keys (for example the "Rockies" shot
  at `x: 1700, y: 1420`, the Puget Sound and New York moves), and the shot ids and comments (rockies, "Puget Sound",
  "Northeast corridor") are US places. It reads `data.citizens`, `data.districts`, `data.trade`, `data.military`,
  `data.wonders` and `data.nation`: check each against the Dutch builders. It would crash on the Dutch data as it is.
- [ ] `storyboard.js` captions that depend on data, now reworded generically: "Colour the map by income, education,
  density, faith...", "National parks, research universities, landmarks", "NL: N ports, N airports / Seaports and
  airports (CBS statistics)", "Between provinces ... CBS freight statistics", "Regional GDP: CBS". Check each claim
  once the builders exist.
- [ ] `storyboard.js` `SHORT` holds short names for sources (`pdok_ahn`, `pdok_top250`, `cbs_regional`, `cbs_economy`); the
  terrain shot uses `pdok_ahn` and `pdok_top250` as the elevation and land-cover sources.
- [ ] `overlays.js:514` comment "FAF flows are summed both ways" (code is generic).
- [x] `web/dev/gallery.js:566` text now says "airports by hub class" (a description of the art
  specimens; the art code itself is in `render/art`). The synthetic data in the gallery ("Alpha", "Beta", `AL`, `BE`) is
  made up and fine.
- [ ] `score.js` mentions of "DC" are audio DC offset, not Washington. No change needed.

## 8. Things that look US-specific but are fine

- The data keys `states`, `counties`, `fips`, `abbr`, `cbsa`, `metro`, `kind: "state"`, CSS classes such as `cv-counties`,
  the URL hash key `state=` and the function names `openStatePanel`, `selectState`, `loadCounties`.
  Do not rename these (the schema keeps them).
- `web/js/app/api.js`, `urlstate.js`: `state` is the app's selection state and the URL key; not a US reference.
- `app.state` in the cityView files is the application state object.

## 9. Code leftovers

- [x] `is_valley_floor` in `pipeline/build/world.py` and its `ValleyFloorTest` in `tests/test_gdp_fill.py` are removed.
- [x] `pipeline/check.py`: the density-conservation check no longer needs the ACS interim. `county_population()` reads
  the CBS population column of `counties.json`, so the check now reports "Σ density × land area = 18.1M vs CBS
  municipality total 18.1M (100.00%)" and the county-coverage check is real (it was vacuous without ACS data). The two
  fixtures in `tests/test_check.py` that built an `acs_5yr` interim now add a row to `counties.json` instead.
- [ ] `pipeline/check.py` still says "US cells" / "non-US cells" in a few messages and still has `published_city_yields`
  (reads an `acs_1yr` interim that does not exist, so it returns `{}`) and a "+ DC" label in the states growth line.
- [ ] `web/js/ui/yieldReport.js` `METRO_MIN` (250,000) and `BIG_METRO_MIN` (500,000) are US thresholds: with 56 Dutch cities
  of 75,000+ only a handful pass, so the city boards and the growth extremes are short. Pick Dutch thresholds.

## 10. Sources processed

All interims are in `data/interim/<id>.json` (`{"name", "vintage", "data": {...}, "files"}`). Coordinates are WGS84
lon/lat (like `pdok_boundaries`), never RD. Region codes match `pdok_boundaries` (`GMxxxx`, `PVxx`; checked 342/342 and 12/12).

- `cbs_religion` (CBS 83288NED): `regions{NL01, LD01-04, PV20-31}` with `year` 2015 (latest of 2010-2015; CBS discontinued the
  table), `affiliated_pct`, `unaffiliated_pct`, `catholic`, `protestant` (PKN + Hervormd + Gereformeerd), `islam`, `other`.
  Whole percentages of persons 15+. Not available: municipality or COROP level, any year after 2015.
- `cbs_transport` (CBS 85598NED, 37478hvv, 83082NED): `ports[4]` (Rotterdam, Amsterdam, Zeeland, Groningen Seaports: `tons`,
  `imports`, `exports` in tonnes, `rank`, `lon`, `lat`), `all_ports_tons`, `airports[5]` (`enplanements` = passengers, `_prev`,
  `cargo_tonnes`), `prov_freight{PVxx}` (road freight, thousand tonnes, `*_kt`). Years 2025. Port and airport positions
  and airport hub classes are typed into the module, not CBS data. Not available: other ports, rail, inland shipping.
- `etopo`: `lat[]`, `lon[]`, `alt[]` (82,669 ETOPO1 points, metres, lat 50.2-54.0, lon 2.2-8.2, 1 arc-minute). The source
  still pointed at the old US window (lat 22-56, lon -131..-60); retargeted and re-fetched. Same data as the `etopo` key of
  `pdok_ahn`, which `world.py` already reads, so this source is redundant.
- `knmi_hazards` (KNMI FDSN): `earthquakes[2935]` (`id`, `date`, `lat`, `lon`, `depth_km`, `magnitude` (local magnitude, >= 1.0),
  `place`, `kind` induced/tectonic/blast, `foreign` DE/BE/None), 2000-2026. The box lon 3.0-7.5, lat 50.5-53.8 includes
  many German (Ruhr) and Belgian events: filter on `foreign is None` for the Netherlands (1,142 events). `foreign` comes
  from the place-name suffix, so offshore "nabij ..." events are unclassified. Not available: felt reports, damage.
- `nl_wonders` (PDOK + DUO): `parks[22]` (`id` slug, `name`, `lon`, `lat` area-weighted centroid, `hectares`, `designated`, `rings`),
  `universities[14]` (DUO BRIN `id`, `short`, `name`, `name_en`, `municipality` GMxxxx, `province`, `enrollment` for `year`
  2025, `enrollment_by_year`, `lon`, `lat`), `other_wo[4]` (theology/humanistics, no coordinates, has `municipality`). The
  old BRIN codes in the module were wrong (enrolment would have been attributed to the wrong universities); fixed from the
  DUO files. University coordinates are approximate and typed in. Not available: Open Universiteit enrolment (not in DUO file).
- `nlog_subsurface` (NLOG): `fields[567]` (`code`, `name`, `kind` gas/oil/oil_gas, `mineral` (Dutch), `status`, `producing`,
  `operator`, `landsea` Land/Sea, `discovery_year`, `production_start`, `bbox`, `rings`). Latitudes reach 55.5 (offshore,
  far north of the provinces; clip to the map). Not available: reserves, production volumes.
- `pdok_wetlands` (RVO): `sites[537]` polygon parts (`name`, `sitecode`, `designated`, `area_km2`, `rings`), 43 names;
  `area_km2_by_name`. Not available: Ramsar-only flag, other wetland types.
- `rivm_health` (CBS 86137NED, Gezondheidsmonitor 2024, adults 18+): `municipalities{GM: 342}`, `provinces{PV: 12}`,
  `national`; keys `good_health`, `mhlth` (MHI-5 <= 76 anxiety/depression feelings), `long_term_conditions`, `exercise`,
  `weekly_sports`, `overweight`, `obesity`, `smokers`, `alcohol_ok`, `excess_drinkers`, `caregivers` (all %). GM0088 and GM0096 are
  empty (suppressed). Not available: loneliness (not in this table; the old `loneliness` key is gone).
- `rvo_energy`: only CBS 85004NED arrived: `cbs_renewables.years{2024, 2025}{NL01, PV20-31}{solar_total, solar_small,
  solar_large, wind_onshore}{mw, gwh, gwh_normalised}`, plus `major_plants[21]` typed into the module (unverified, coal
  plants listed are being phased out). `turbines` and `solar_parks` are empty: `data.rivm.nl` fails TLS verification
  here (`unable to get local issuer certificate`). The server does send its intermediate; the root of its chain (HARICA)
  is missing from this PC's Windows root store, and Python only reads what the store already holds. Certificate checks
  are not disabled. Options: (a) open `https://data.rivm.nl/geo/alo/wfs?request=GetCapabilities` once in Edge so
  Windows installs the root itself (Microsoft root program), then `fetch rvo_energy`; (b) download the two WFS URLs in
  `pipeline/sources/rvo_energy.py` in a browser and save them as `data/raw/rvo_energy/rivm_windturbines.geojson` and
  `rivm_zonnevelden.geojson`; (c) approve a trust change in `fetch.py` (e.g. `truststore`). The RIVM property names used
  in `process()` (`kw`, `land`, `x`, `y`, `vermogen`) are unverified against real data. data.overheid.nl lists no other
  national turbine source (only provincial ones).
