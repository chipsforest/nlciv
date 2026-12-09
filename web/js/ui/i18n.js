// Lightweight EN / NL bilingual translation layer, persisted in localStorage ("nlciv.lang").
// Translates core UI chrome, topbar, search placeholders, panels, map menus, help modal, and tour strings.

const STORAGE_KEY = "nlciv.lang";

const DICT = {
  nl: {
    brand: "Nederland",
    turn: "Beurt",
    share: "Delen",
    almanac: "Almanak",
    helpTitle: "Help (?)",
    searchPlaceholderWide: "Zoek steden, dorpen, iconen & provincies",
    searchPlaceholderNarrow: "Zoek",
    searchNoMatch: "Geen stad, dorp, icoon of provincie gevonden voor",
    city: "Stad",
    province: "Provincie",
    municipality: "Gemeente",
    viewProvince: "Bekijk provincie",
    viewCity: "Bekijk gemeente",
    yieldsCityTitle: "Opbrengsten · rang onder Nederlandse steden",
    yieldsStateTitle: "Opbrengsten · rang onder provincies",
    amenitiesTitle: "Voorzieningen &amp; Wonen",
    householdTitle: "Inkomen &amp; Woningmarkt",
    peopleEduTitle: "Bevolking &amp; Onderwijs",
    provMetroTitle: "Provincie &amp; Stedelijke regio",
    industriesTitle: "Belangrijkste sectoren · arbeidsplaatsen",
    peersTitle: "Vergelijkbare steden · naaste buren",
    biggestCitiesTitle: "Grootste steden",
    dataMissingTitle: "Gegevens",
    gdp: "BBP",
    perPerson: "per inwoner",
    people: "inwoners",
    employed: "banen",
    since: "sinds",
    unemployment: "Werkloosheid",
    medianIncome: "Besteedbaar inkomen",
    homeValue: "Gem. WOZ-waarde",
    ownerOccupied: "Koopwoningen",
    rentalShare: "Huurwoningen",
    medianRent: "Maandhuur",
    rentBurden: "Huurquote",
    density: "Bevolkingsdichtheid",
    degrees: "Hbo / wo-opgeleid",
    techOcc: "Techniek & ICT",
    amenities: "Nabijheid voorzieningen",
    landArea: "Landoppervlak",
    villageOf: "Dorp / woonplaats in",
    inhabitants: "inwoners",
    terrain: "Terrein",
    allLenses: "Alle",
    resources: "Grondstoffen",
    legendHint: "Beweeg of sleep over de schaal om een bereik uit te lichten",
    mapMenu: "Kaart",
    roads: "Wegen",
    rail: "Spoorwegen",
    hubs: "Havens & vliegvelden",
    military: "Defensie",
    wonders: "Wereldwonderen",
    villages: "Dorpen",
    borders: "Provinciegrenzen",
    controls: "Besturing",
    takeTour: "Start interactieve rondleiding",
    next: "Volgende",
    back: "Vorige",
    finish: "Klaar",
    skipTour: "Rondleiding overslaan",
    mapReady: "Overzichtskaart",
  },
  en: {
    brand: "Netherlands",
    turn: "Turn",
    share: "Share",
    almanac: "Almanac",
    helpTitle: "Help (?)",
    searchPlaceholderWide: "Search cities, dorpen, landmarks & provinces",
    searchPlaceholderNarrow: "Search",
    searchNoMatch: "No city, dorp, landmark or province matches",
    city: "City",
    province: "Province",
    municipality: "Municipality",
    viewProvince: "View province",
    viewCity: "Open city profile",
    yieldsCityTitle: "Yields · rank among Dutch cities",
    yieldsStateTitle: "Yields · rank among provinces",
    amenitiesTitle: "Amenities &amp; Housing",
    householdTitle: "Household &amp; Housing",
    peopleEduTitle: "People &amp; Education",
    provMetroTitle: "Province &amp; Metro",
    industriesTitle: "Top industries · where people work",
    peersTitle: "Closest peers · most alike",
    biggestCitiesTitle: "Biggest cities",
    dataMissingTitle: "Data",
    gdp: "GDP",
    perPerson: "per person",
    people: "people",
    employed: "employed",
    since: "since",
    unemployment: "Unemployment",
    medianIncome: "Median household income",
    homeValue: "Median home value",
    ownerOccupied: "Owner-occupied",
    rentalShare: "Rental share",
    medianRent: "Median gross rent / mo",
    rentBurden: "Rent ÷ income",
    density: "Population density",
    degrees: "HBO / WO degrees",
    techOcc: "Tech & ICT jobs",
    amenities: "Amenities access",
    landArea: "Land area",
    villageOf: "Dorp / locality in",
    inhabitants: "residents",
    terrain: "Terrain",
    allLenses: "All",
    resources: "Resources",
    legendHint: "Hover or drag the scale to show only that range",
    mapMenu: "Map",
    roads: "Roads",
    rail: "Railways",
    hubs: "Ports & airports",
    military: "Military bases",
    wonders: "Wonders",
    villages: "Dorpen",
    borders: "Borders",
    controls: "Controls",
    takeTour: "Take interactive tour",
    next: "Next",
    back: "Back",
    finish: "Finish",
    skipTour: "Skip tour",
    mapReady: "Loading map…",
  },
};

let currentLang = "en";
try {
  const saved = localStorage.getItem(STORAGE_KEY);
  if (saved === "nl" || saved === "en") currentLang = saved;
} catch { /* ignore storage restrictions */ }

const listeners = new Set();

export function getLang() {
  return currentLang;
}

export function isNl() {
  return currentLang === "nl";
}

export function t(key) {
  return DICT[currentLang]?.[key] ?? DICT.en[key] ?? key;
}

export function onLangChange(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

export function setLang(lang) {
  if (lang !== "en" && lang !== "nl") return;
  if (lang === currentLang) return;
  currentLang = lang;
  try { localStorage.setItem(STORAGE_KEY, lang); } catch { /* ignore */ }
  document.documentElement.lang = lang;
  syncLangUI();
  for (const fn of listeners) fn(lang);
}

export function toggleLang() {
  setLang(currentLang === "en" ? "nl" : "en");
}

/** Synchronize static topbar and toggle DOM strings with the active language. */
export function syncLangUI() {
  const nl = currentLang === "nl";
  const brand = document.querySelector("#topbar .brand-text");
  if (brand) brand.textContent = t("brand");
  const shareLbl = document.querySelector("#btn-share .lbl");
  if (shareLbl) shareLbl.textContent = t("share");
  const pediaLbl = document.querySelector("#btn-pedia .lbl");
  if (pediaLbl) pediaLbl.textContent = t("almanac");
  const helpBtn = document.getElementById("btn-help");
  if (helpBtn) helpBtn.title = t("helpTitle");
  const langBtn = document.getElementById("btn-lang");
  if (langBtn) {
    langBtn.dataset.lang = currentLang;
    langBtn.innerHTML = `<span class="${nl ? "" : "active-lang"}">EN</span><span class="sep">/</span><span class="${nl ? "active-lang" : ""}">NL</span>`;
    langBtn.setAttribute("aria-label", nl ? "Schakel taal naar Engels (Switch language to English)" : "Switch language to Dutch (Schakel naar Nederlands)");
    langBtn.title = nl ? "English / Nederlands (klik om te wisselen)" : "English / Nederlands (click to switch)";
  }
  // Translate Map dropdown toggles if present
  const toggleMap = {
    roads: "roads", rail: "rail", hubs: "hubs", military: "military", wonders: "wonders",
    villages: "villages", borders: "borders",
  };
  for (const [id, key] of Object.entries(toggleMap)) {
    const lbl = document.querySelector(`.map-toggle[data-toggle="${id}"] .mt-lbl`);
    if (lbl) lbl.textContent = t(key);
  }
}
