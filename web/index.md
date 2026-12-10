---
title: "nlciv — The Netherlands as an Interactive Strategy Map"
url: "https://nlciv.com/"
canonical: "https://nlciv.com/"
license: "MIT"
author: "chipsforest (generated with Antigravity AI)"
contact: "mailto:info@nlciv.com"
languages: ["en", "nl"]
---

# nlciv — The Netherlands as an Interactive Strategy Map

**nlciv** is an interactive 4X strategy-style hex atlas of the real Netherlands powered entirely by official Dutch open datasets across **1,553 land hexes**, **12 provinces**, **342 municipalities**, **56 main cities**, **2,447 *dorpen* (towns & villages)**, **24 data map lenses**, and **55 wonders & landmarks**.

> **Transparency note:** This project was generated with **Antigravity** (AI-assisted software engineering — not fully hand-coded by a human), published at [`github.com/chipsforest/nlciv`](https://github.com/chipsforest/nlciv), and adapted from Andrej Karpathy's [`usaciv`](https://karpathy.ai/usaciv) (MIT License).

---

## Live Features & Navigation

- **URL Permalinks (`#` hash parameters):**
  - City view: `https://nlciv.com/#city=GM0363` (Amsterdam), `https://nlciv.com/#city=GM0599` (Rotterdam)
  - Province view: `https://nlciv.com/#state=PV27` (North Holland) or `#state=Utrecht`
  - Village / *dorp* municipality card: `https://nlciv.com/#village=Abcoude|GM0736`
  - Lens overlay: `https://nlciv.com/#lens=income` (`density`, `growth`, `home`, `degrees`, `tech_occ`, `disasters`, etc.)
- **Bilingual UI (`EN / NL`):** Instant top-bar toggle switching interface text, panels, tooltips, Help, and the guided walkthrough between English and Dutch.
- **Global Search (`/` or `Ctrl+K` / `Cmd+K`):** Indexes all 56 cities, 2,447 *dorpen*, 12 provinces, 55 wonders & landmarks, seaports, and airports.

## Datasets & Public Open Data Sources

| Dataset / Endpoint | Publisher | Coverage |
| --- | --- | --- |
| [`/data/nation.json`](https://nlciv.com/data/nation.json) | CBS StatLine | National totals, yields, industry breakdowns |
| [`/data/cities.json`](https://nlciv.com/data/cities.json) | CBS 70072ned, 83582NED, 85925NED | 56 cities (>=75k pop or provincial largest), 2022–2026 growth, GVA |
| [`/data/counties.json`](https://nlciv.com/data/counties.json) | CBS StatLine / Kerncijfers Wijken & Buurten | 342 municipalities × 33 metrics |
| [`/data/states.json`](https://nlciv.com/data/states.json) | CBS StatLine | 12 provinces (`PV20`–`PV31`) |
| [`/data/lenses.json`](https://nlciv.com/data/lenses.json) | CBS, PDOK, KNMI | 24 hex choropleth lenses across 1,553 land hexes |
| [`/data/wonders.json`](https://nlciv.com/data/wonders.json) | PDOK, RVO, DUO | 22 National Parks, 6 Ramsar wetlands, 14 universities, 13 Dutch icons |
| [`/data/villages.json`](https://nlciv.com/data/villages.json) | Kadaster BAG & CBS | 2,447 *dorpen* with municipality links |
| [`/data/military.json`](https://nlciv.com/data/military.json) | Netherlands Ministry of Defence / PDOK | 16 active installations & 5 training ranges |

## Key Pages & Machine-Readable Discovery

- About: <https://nlciv.com/about.html>
- Contact: <https://nlciv.com/contact.html> · `mailto:info@nlciv.com`
- Terms & Data Attribution: <https://nlciv.com/terms.html>
- `llms.txt`: <https://nlciv.com/llms.txt>
- MCP Server Card (SEP-1649): <https://nlciv.com/.well-known/mcp/server-card.json>
- GitHub Source Code (MIT): <https://github.com/chipsforest/nlciv>
