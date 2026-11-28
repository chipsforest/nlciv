// Terrain tables. world.json v2 ships its own `tables` (water / relief / cover); these are the fallbacks used
// when a field is missing, and the v1 `terrain` codes, which are translated into the v2 arrays.
import { parseHex } from "./color.js";

// v1 terrain codes (pipeline/build/world.py before v2). Only used to derive water/relief from old files.
export const V1_TERRAIN = [
  { id: 0, name: "Ocean", water: 1 }, { id: 1, name: "Coast", water: 2 }, { id: 2, name: "Lake", water: 3 },
  { id: 3, name: "Lowlands" }, { id: 4, name: "Plains" }, { id: 5, name: "High plains" }, { id: 6, name: "Plateau" },
  { id: 7, name: "Hills", relief: 1 }, { id: 8, name: "Mountains", relief: 2 }, { id: 9, name: "Alpine", relief: 3 },
];

// Fallback tables: the same classes and texts the Dutch world builder ships in world.json `tables` (pipeline/build/world.py),
// so a file without its own tables still renders and the Almanac still reads right. A file's tables win, by id.
export const DEFAULT_TABLES = {
  water: [
    { id: 0, name: "Land", rule: "At least 35% of the hex's ~40 sample points fall on a province or a neighbouring country's outline (so islands narrower than a hex survive)." },
    { id: 1, name: "Sea", color: "#1b4266", rule: "North Sea or Wadden Sea deeper than 30 m (ETOPO1 mean) and not next to land." },
    { id: 2, name: "Coast", color: "#2d6d97", rule: "Sea next to a land hex, or shallower than 30 m (ETOPO1 mean)." },
    { id: 3, name: "Lake", color: "#3a80b0", rule: "A water hex whose sample points mostly fall in the Natural Earth IJsselmeer outline (which also covers the Markermeer)." },
  ],
  relief: [
    { id: 0, name: "Flat", rule: "Elevation standard deviation inside the hex under 3 m: polders, river clay, peat and the sand plains." },
    { id: 1, name: "Hills", rule: "Elevation standard deviation of 3 m up to 20 m: dunes, the ice-age ridges (Veluwe, Utrechtse Heuvelrug, Salland) and the lower slopes of Zuid-Limburg." },
    { id: 2, name: "High hills", rule: "Elevation standard deviation of 20 m or more: the steepest ground, in practice Zuid-Limburg and the highest ridge hexes. (Drawn with the map's mountain symbol; nothing in the Netherlands is a real mountain.)" },
    { id: 3, name: "Peaks", rule: "Not used in the Netherlands." },
  ],
  cover: [
    { id: 0, key: "none", name: "None", rule: "Water, foreign land, or no Dutch land samples." },
    { id: 3, key: "forest_mixed", name: "Forest", color: "#3f6b3a", rule: "TOP250NL forest (typeLandgebruik 'bos') is the largest group. The data does not say deciduous or conifer, so all forest is one class." },
    { id: 4, key: "scrub", name: "Sand & dunes", color: "#d9c78f", rule: "TOP250NL sand (typeLandgebruik 'zand': dunes, beaches, drift sand) is the largest group." },
    { id: 7, key: "cropland", name: "Farmland & grass", color: "#aebc58", rule: "None of the TOP250NL terrain polygons (forest, sand, other) and not built-up is the largest group: in practice farmland, meadow and polder. TOP250NL does not separate crops from grass." },
    { id: 8, key: "wetland", name: "Other terrain", color: "#5f9072", rule: "TOP250NL terrain type 'overig' (other) is the largest group: the nature areas the file lumps together." },
    { id: 9, key: "urban", name: "Built-up", color: "#8a8378", rule: "A proxy: at least 30% of the hex's land samples lie in a 1 km square with 2.5 km or more of TOP250NL road and railway per km². The data has no built-up polygons." },
  ],
};

// Cover ids (fixed by the data contract).
export const COVER = {
  NONE: 0, DECIDUOUS: 1, EVERGREEN: 2, MIXED: 3, SCRUB: 4, GRASS: 5, PASTURE: 6, CROP: 7, WETLAND: 8, URBAN: 9,
  BARREN: 10, ICE: 11,
};

// Merge the file's tables over the defaults (by id), so a missing colour or name never breaks rendering.
export function resolveTables(tables) {
  const out = {};
  for (const key of ["water", "relief", "cover"]) {
    const byId = new Map(DEFAULT_TABLES[key].map((t) => [t.id, { ...t }]));
    for (const t of tables?.[key] || []) byId.set(t.id, { ...(byId.get(t.id) || {}), ...t });
    out[key] = [...byId.values()].sort((a, b) => a.id - b.id);
  }
  return out;
}

// Elevation colour ramp for land without land-cover data (Canada, Mexico, v1 files).
const ELEV_STOPS = [
  [-100, "#5d8a39"], [250, "#7c9744"], [700, "#a39c58"], [1400, "#b09366"], [2200, "#9a8068"], [3000, "#8c8078"],
  [3800, "#d8dde0"],
].map(([e, c]) => [e, parseHex(c)]);

export function elevColor(elev) {
  if (elev <= ELEV_STOPS[0][0]) return ELEV_STOPS[0][1];
  for (let k = 1; k < ELEV_STOPS.length; k++) {
    const [e1, c1] = ELEV_STOPS[k];
    if (elev <= e1) {
      const [e0, c0] = ELEV_STOPS[k - 1];
      const t = (elev - e0) / (e1 - e0);
      return [c0[0] + (c1[0] - c0[0]) * t, c0[1] + (c1[1] - c0[1]) * t, c0[2] + (c1[2] - c0[2]) * t];
    }
  }
  return ELEV_STOPS[ELEV_STOPS.length - 1][1];
}

export const OCEAN_DEEP = parseHex("#0d2a47");
export const OCEAN_DEEP_CSS = "#0d2a47";
