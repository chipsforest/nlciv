# nlciv: the Netherlands as a strategy game, built from real data

## Run it on your computer (localhost)

Follow these steps to see the map in your web browser. You do **not** need to download any data: the built data
(`web/data/`, under 1 MB) is included in the repository.

### What you need

| Tool | What it is for | Check that you have it |
|---|---|---|
| **Git** | downloads the project | `git --version` |
| **uv** | runs the project, and downloads a suitable Python (3.11 or newer) for you if you have none | `uv --version` |
| **A modern web browser** | Chrome, Edge, Firefox or Safari | |

You do **not** need Node.js, npm, a database or any Python packages: the project uses only Python's standard library
and plain JavaScript. The first run needs an internet connection, because uv downloads Python if you do not already
have version 3.11 or newer.

### Steps

1. **Install Git** if `git --version` gives an error.
   - Windows (PowerShell): `winget install --id Git.Git -e`
   - macOS: `xcode-select --install` (or `brew install git`)
   - Linux (Debian or Ubuntu): `sudo apt install git`
   - Or download it from <https://git-scm.com/downloads>.

2. **Install uv** if `uv --version` gives an error.
   - Windows (PowerShell):

     ```powershell
     powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
     ```

   - macOS or Linux:

     ```bash
     curl -LsSf https://astral.sh/uv/install.sh | sh
     ```

   - Other ways to install it: <https://docs.astral.sh/uv/getting-started/installation/>.
   - **Close and reopen your terminal** afterwards, so that the new `uv` command is found.

3. **Download the project** and go into its folder:

   ```bash
   git clone https://github.com/chipsforest/nlciv.git
   cd nlciv
   ```

4. **Start the app:**

   ```bash
   uv run python -m pipeline serve
   ```

   The first run takes a little longer while uv sets up Python. When it works you see this line, and the terminal
   stays busy (that is normal: it is the web server):

   ```
   serving web/ at http://127.0.0.1:8765
   ```

5. **Open <http://127.0.0.1:8765/>** in your browser. You should see the map of the Netherlands.

6. **Stop the app** by pressing `Ctrl+C` in the terminal.

### If something goes wrong

- **`git` or `uv` is "not recognized" or "command not found".** Close and reopen the terminal. If it still fails,
  repeat the install step for that tool.
- **The port is already in use.** Start on another port and open that address instead:
  `uv run python -m pipeline serve --port 8766`
- **You opened `web/index.html` by double-clicking it and see a blank page.** Browsers do not run this app from a
  file. Use steps 4 and 5.
- **The page looks old, or a panel says it "could not load", after you pulled or changed the code.** Hard-reload the
  page (`Ctrl+Shift+R`, or `Cmd+Shift+R` on macOS). The local server does not tell the browser to refresh files it has
  cached.
- **You already have Python 3.11 or newer and do not want uv.** From the project folder run
  `python -m pipeline serve` (on some systems `python3`). Any static web server also works:
  `cd web` and then `python -m http.server 8765`.

## About the project

A visualizer (not a game) that draws the **real** Netherlands like a turn-based strategy map, from public Dutch data.
Hex terrain comes from elevation and land-cover data. Cities have yield banners built from economic and employment
figures. Resources are real power plants, wind farms, solar parks and gas fields. Roads, railways, ports, airports and
wonders sit on the tiles. There are lenses, a City View with citizens and districts, and a council of Advisors for
slicing the data. Every number is meant to trace back to a public source, listed in the in-app **Almanac**.

It is a static site: plain ES modules and Canvas 2D, with no framework, no npm and no build step. The data is built by
a small Python pipeline that uses only the standard library, from public downloads that need no API keys.

**This is a work in progress.** See [Status](#status) for what works today.

## Credit: a fork of usaciv

nlciv is a fork of **usaciv** by [Andrej Karpathy](https://karpathy.ai/usaciv) (MIT licence), which draws the
United States the same way. The renderer, the app shell, the extension API and the data pipeline all come from that
project. The upstream page is at <https://karpathy.ai/usaciv>; it shows the US map, not this one. The upstream
copyright notice stays in [LICENSE](LICENSE).

## Status

Work in progress, but the map runs (see [Run it on your computer](#run-it-on-your-computer-localhost)).

**Works, with real Dutch data**

- **The map:** 62 × 82 hexes of 3 km on the Dutch RD New projection, with the 12 provinces, 342 municipalities,
  rivers, AHN elevation and land cover.
- **Cities:** 56 of them (every municipality with at least 75,000 residents, plus the largest municipality of any
  province that has none), province panels and the national top bar with population and food.
- **Lenses and tables:** 14 lenses built from CBS columns (density, growth, age, origin, home value, housing tenure,
  farmland, land cover) and a table of the 342 municipalities in the Explorer.
- **Roads and rail:** motorways, main roads and railways from TOP250NL.
- **Advisors:** People, Prosperity & Housing, Land and the Explorer show real data.

**Downloaded, but not yet used by the app.** All sources fetch and process (see Known gaps for the exception), but the
builders that would use them are not ported yet and still read US data:

- The Production, Gold, Science and Culture yields (they show "–"), income and jobs figures, districts and citizens
  in the City View, wonders, gas and energy resources, earthquakes, ports and airports on the map, and the income and
  health lenses. The Economy, Knowledge, Culture and Energy advisors say "not loaded yet" until then.
- Trade routes are not ported. There is no Dutch equivalent of the US military data, so that advisor was removed.

**Known gaps**

- **`rvo_energy`:** the wind turbine and solar park files at `data.rivm.nl` cannot be fetched on Windows, because the
  server's certificate chain ends in a root certificate (HARICA) that Windows does not have installed. Certificate
  checks are not disabled. The CBS renewable-energy figures do download.
- **Land cover is partly inferred.** TOP250NL only provides forest, sand and "other" terrain, so farmland is the
  leftover class and built-up land is a proxy from road and rail density.
- **The coast is coarse at 3 km hexes** (the Oosterschelde, the Wadden islands).
- **Some positions are typed into the source modules and unverified:** ports, airports, universities and power
  plants.
- **Some texts still describe US sources.** They are listed in [docs/PORTING_TODO.md](docs/PORTING_TODO.md).
- **No live site and no screenshots of the Dutch map yet.** The images in `docs/images/` and `web/og-image.png` are
  the upstream US screenshots.
- **Tests:** `uv run python -m unittest discover -s tests` (271 tests pass at the time of writing).

## What's in it

These are the features of the renderer and app, inherited from usaciv. The Dutch data behind each one is still being
connected (see [Status](#status)).

- **The map.** Painted hex terrain with forests, farmland, hills, marsh and suburbs. Coasts and lakes are smoothed.
  There are rivers and province colours. Cities grow from villages into skylines across several hexes. All art is
  drawn in code.
- **Yields.** The top bar and the city banners show Food, Production, Gold, Science and Culture. Gold is gross value
  added; the others are job counts by industry. Today only Food is filled (agricultural land); the rest show "–" until
  those builders are ported. Click a yield for a report with leaderboards.
- **Tile improvements.** Motorways and major roads, railways, ports and airports. Turn them on and off from the
  **Map** menu.
- **Military.** Not available: there is no Dutch equivalent of the US data, so this feature was removed.
- **Wonders.** Planned: landmarks chosen by a published rule, such as national parks and research universities.
- **Trade routes.** Planned: the largest freight flows drawn as caravan arcs.
- **Lenses.** Colour every municipality by density, growth, age, origin, home value, tenure, farmland and land cover.
  Income, education and health lenses are planned. The legend is a histogram you can brush, and it states the
  caveats.
- **City View.** Click a city:
  - Its **citizens** appear as rows of little figures by occupation, age, commute, education and origin.
  - Its **districts** come from real industry specialisation and get a city-type badge.
  - It also shows GDP by industry, the workforce, resource sites, peer cities and the city's hexes on the map.
- **Advisors.** Docked dashboards (Energy & Resources, Economy, People, Prosperity & Housing, Knowledge, Land,
  Military, Commerce and Culture), each linked both ways with the map. The **Explorer** turns any column of provinces,
  cities or municipalities into a table and a scatter plot, and highlights your selection on the map.
- **Sharing and navigation.**
  - Every view has a link (the URL hash holds it), and share images are rendered off-screen.
  - Search with `/`; press `?` for keyboard help.
  - Works on phones.
- **Art gallery** at `/dev/art.html`: every terrain, city, water, icon, banner and map-layer specimen at four zoom
  levels, for working on the art.
- **Trailer maker** at `/dev/trailer.html`: renders a 30-second 1080p MP4 trailer of the map frame by frame, entirely
  in the browser (WebCodecs H.264 and AAC, and a small hand-written MP4 writer, with no tools to install). Its
  soundtrack is an original score synthesised in code with the Web Audio API and timed to the cuts
  (`web/dev/trailer/score.js`). The shots, captions, title and URL are in `web/dev/trailer/storyboard.js`. The
  storyboard still has the US shots and needs a Dutch version.

## Deploy and rebuild the data

The steps at the top of this page are all you need to view the app. `pipeline serve` serves `web/`, a self-contained
static site that you can upload to any static host (Netlify, S3, GitHub Pages…). The built data is included in
`web/data/`.

To make a deploy package:

```bash
uv run python -m pipeline package      # one file to upload (see pipeline/package.py)
```

If you publish your own copy, set the address printed on share images in `SITE_URL` in `web/js/app/share.js`, the
address on the trailer's end card in `web/dev/trailer/storyboard.js`, and add the social-card tags (`canonical`,
`og:image`, `twitter:image`) to `web/index.html`; they are left out while there is no live site.

To rebuild the data from the original publishers:

```bash
uv run python -m pipeline fetch        # download the raw files (cached in data/raw/, about 60 MB, not in the repository)
uv run python -m pipeline process      # raw files → data/interim/<source>.json
uv run python -m pipeline build world cities states lenses counties infrastructure catalog
uv run python -m pipeline check        # validate web/data and print a data-quality report
```

Later runs reuse the cache. Name the builders as above for now: `pipeline all` and a plain `pipeline build` also run
the builders that are not ported yet (`citizens`, `districts`, `wonders` and others), and those stop with an error
because they still need US data. This sequence is the one the pipeline's own commands imply; it has not been run end to
end in one go, so report any problem you find.

## How it works

```
pipeline/
  core/       shared plumbing: cached downloads with a provenance manifest (fetch.py), the Source base class,
              projection (geo.py), hex grid (hexgrid.py), atomic JSON IO (store.py)
  sources/    one module per data source: fetch() raw files, process() → data/interim/<id>.json
  build/      builders that put the sources onto the hex map → web/data/*.json
  check.py    validates web/data against docs/DATA_CONTRACTS.md and prints a data-quality report
tests/        unittest suite (standard library only)
web/
  js/         main.js (app shell), camera, hex grid (mirrors pipeline/core/hexgrid.py),
              render/ (map layers, banners, off-screen snapshots) and render/art/ (all the tile art),
              ui/ (panels, lenses, Almanac, minimap), app/ (app API, search, sharing, URL state),
              ext/ (extensions: City View, Advisors, map layers)
  data/       the generated JSON the browser loads
  dev/        the art gallery and the trailer maker
docs/         DATA_CONTRACTS.md: the shape of every web/data file, shared by pipeline and browser
```

The flow is always **source → interim → builder → web/data**:

- **Sources** know nothing about hexes or the UI. Each one turns a publisher's files into tidy JSON. Any `Source`
  subclass with a `SourceInfo` is discovered automatically.
- **Builders** put that data onto the shared hex grid. They declare `REQUIRES` and `PRODUCES`, run in dependency
  order and are skipped when they are up to date. A builder may define `check(web_dir)` to add its own lines to the
  data-quality report.
- **`catalog`** writes `sources.json` from the source registry and the download manifests (URL, sha256, size and
  date of every file). That is the Almanac's bibliography, so provenance stays accurate automatically.
- **`check`** is the gate: every line is PASS, NOTE, WARN or FAIL, and any FAIL exits 1.

The data schema keeps the upstream key names: in `web/data` the `states` are the Dutch provinces and the `counties`
are the municipalities (gemeenten). The labels in the app say "provinces" and "municipalities".

The browser side has a small app API (`web/js/app/api.js`, documented in `docs/DATA_CONTRACTS.md`). The City View,
the Advisors and the map layers are all **extensions** built on it, and so can anything you add:
- `registerStaticLayer` draws into the cached map.
- `registerOverlay` draws per frame.
- `registerMode` and `ui.dock` give you a docked screen.
- `addMapToggle` adds a switch to the Map menu.
- `loadData` lazy-loads a data file.
- `setHighlight` links a view to the map.

### Commands

```bash
uv run python -m pipeline list                        # sources and builders (in build order)
uv run python -m pipeline fetch [source …]            # download raw files (cached; --force re-downloads)
uv run python -m pipeline process [source …]          # raw → data/interim/<source>.json
uv run python -m pipeline build [builder …]           # interim → web/data; up-to-date builders are skipped
uv run python -m pipeline build cities --deps         # …also run the builders `cities` depends on
uv run python -m pipeline build --force               # rebuild everything
uv run python -m pipeline check                       # validate web/data + data-quality report (exit 1 on FAIL)
uv run python -m pipeline all [--offline]             # fetch + process + build + check
uv run python -m pipeline serve [--port 8765]         # serve web/
uv run python -m pipeline package                     # the site to upload, with the source inside
uv run python -m unittest discover -s tests           # tests
```

`--offline` never touches the network: it uses the newest complete cached release of each source.

### Adding a data source

1. Create `pipeline/sources/<name>.py` with a `Source` subclass. Give it a `SourceInfo` (title, publisher,
   license, description, what it's used for), a `fetch()` that calls `self.download(url, filename)`, and a
   `process()` that returns a dict.
2. Use it from a builder: extend an existing one or add a module to `pipeline/build/` with `REQUIRES`, `PRODUCES`
   and `build()`. A new lens is just another entry in `lenses.json`. Document any new file shape in
   `docs/DATA_CONTRACTS.md`.
3. Run `uv run python -m pipeline fetch <name> && uv run python -m pipeline process <name> && uv run python -m pipeline build --deps <builder> && uv run python -m pipeline check`.

## Data sources

All 15 sources are public Dutch (or open global) data and none needs an API key. The table repeats what each
source module declares in its `SourceInfo` (`pipeline/sources/*.py`). The Almanac (open it from the top bar) will list
the exact files, URLs, checksums and caveats once the data is built.

| Source | Publisher | Licence | Used for |
|---|---|---|---|
| CBS / PDOK Gebiedsindelingen (2025) | Statistics Netherlands (CBS) & PDOK | CC BY 4.0 | Land vs. water and province borders, COROP region lookup, municipality lookup |
| PDOK AHN (Actueel Hoogtebestand Nederland) + ETOPO1 Bathymetry | Rijkswaterstaat / PDOK & NOAA NCEI | CC0 1.0 (AHN) / Public domain (ETOPO1) | Elevation (m NAP, polders below sea level), relief (ridges, hills), hill-shading, sea depth |
| ETOPO1 global relief model | NOAA National Centers for Environmental Information (via ERDDAP) | Public domain (U.S. Government work) | Relief (hills, mountains), hill-shading, ocean depth |
| Kadaster BRT TOP250NL | Kadaster / PDOK | CC BY 4.0 | Land cover, motorways and major roads, railways, Dutch rivers and canals, military ranges |
| RVO / PDOK Wetlands (Ramsar sites) | Netherlands Enterprise Agency (RVO) & PDOK | CC0 1.0 | Wetland land cover |
| Natural Earth 1:50m (countries, lakes, rivers) | Natural Earth | Public domain | Foreign land (Belgium, Germany, UK, France), lakes, river context |
| CBS Regional Accounts (GDP / Value Added) & Jobs by SBI 2008 Industry | Statistics Netherlands (CBS) | CC BY 4.0 | Gold yield (regional GDP in EUR), GDP by industry, yields and districts (SBI 2008 jobs) |
| CBS StatLine Regional Key Figures, KWB, Income, Education, Occupations & Mobility | Statistics Netherlands (CBS) | CC BY 4.0 | Population, growth, density, age and origin; income, WOZ home value, poverty and housing tenure; higher education, occupations and commute modes; agricultural and urban municipal land shares |
| CBS Religious Affiliation by Region (83288NED) | Statistics Netherlands (CBS) | CC BY 4.0 | Faith and Largest denomination lenses |
| CBS Seaports (85598NED), Airports (37478hvv) & Provincial Freight (83082NED) | Statistics Netherlands (CBS) | CC BY 4.0 | Seaports and airports on the map, Trade and Commerce dashboards |
| Health Monitor by Municipality (Gezondheidsmonitor 2024) | RIVM, GGDs & Statistics Netherlands (CBS) | CC BY 4.0 | Wellbeing lens, mental distress and loneliness columns |
| RIVM / RVO Wind Turbines, Solar Parks, CBS Renewables (85004NED) & Major Power Plants | RIVM Atlas Leefomgeving, RVO & Statistics Netherlands (CBS) | CC0 1.0 / CC BY 4.0 | Power plants, wind farms and solar parks on the map, province energy breakdowns |
| NLOG Oil & Gas Fields (TNO Geological Survey of the Netherlands) | TNO – Geological Survey of the Netherlands (NLOG) | Public open data (NLOG) | Natural gas and oil field resources on the map |
| KNMI Seismic Catalog (Earthquakes) & Historical Dutch Hazards | Royal Netherlands Meteorological Institute (KNMI) | CC BY 4.0 | Hazards lens, Disasters and Earthquakes dashboard |
| PDOK National Parks & DUO Higher Education (Research Universities) | RVO / PDOK & DUO (Ministry of Education, Culture and Science) | CC0 1.0 | National park wonders and protected land, research university wonders, college-town badges |

### Reading the map honestly

The map is drawn to be fun, but the numbers are real, so it is worth knowing where the game metaphor stops:

- **Yields are names given to real figures.** Gold is gross value added (CBS publishes it by province and COROP
  region, not by municipality). Production, Science and Culture are job counts by industry, counted where the work is
  done. Food is agricultural land for now.
- **Positions are schematic.** Each hex shows the place it covers. District plaques show what a city specialises in,
  not where in the city those jobs are. Roads and rail are generalised line work.
- **Missing data stays missing:** it is null, never 0. Where a publisher suppresses a figure, the map says so or
  marks the estimate (≈).
- **Selections are rules, not opinions.** Wonders, forts and trade routes are picked by rules that are published
  inside the data files and shown in the app.
- **Every lens states its caveat.**

### Credits and terms

The code is MIT-licensed (see [LICENSE](LICENSE)); the upstream copyright, held by Andrej Karpathy, stays in it. That
licence covers the code only, not the data. Each data source has its own licence, shown in the table above as
declared in its `SourceInfo`. Check the publisher's terms before reusing the data, and credit the publishers as
their licences require (for example CC BY 4.0 asks for attribution).

The look is inspired by turn-based 4X strategy games, but every glyph, icon and texture here is original and drawn
in code. This project is not affiliated with or endorsed by any game publisher.

## Ideas

These are ideas, not plans.

- A municipality-level lens built from the CBS neighbourhood key figures.
- A "Specialisation" lens from `districts.json`.
- Water management: polders, dikes and the lowest points below sea level, from the AHN elevation data.
- A time slider: the CBS tables hold several years of population and economic figures.

Forks and experiments are welcome.
