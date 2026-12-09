// First-visit interactive guided walkthrough (and replayable anytime from Help -> Controls).
import { esc } from "../format.js";
import { icon } from "./icon.js";
import { t, isNl, onLangChange } from "./i18n.js";

const STORAGE_KEY = "nlciv.tour.v1";

function seenBefore() {
  try { return localStorage.getItem(STORAGE_KEY) === "1"; } catch { return false; }
}

function markSeen() {
  try { localStorage.setItem(STORAGE_KEY, "1"); } catch { /* private browsing */ }
}

function hasDeepLink() {
  const raw = String(location.hash || "").replace(/^#/, "");
  if (!raw) return false;
  const p = new URLSearchParams(raw);
  return ["city", "state", "village", "lens", "advisor", "at"].some((k) => p.has(k));
}

/** Build the interactive tour overlay. Call `maybeAutoStart()` once extensions have installed. */
export function initTour({ app, help } = {}) {
  let card = null;
  let scrim = null;
  let connSvg = null;
  let step = 0;
  let active = false;
  let ringedEl = null;
  let connTimer = 0;

  const steps = [
    {
      title: "Welcome to Netherlands",
      body: "Every hex, city, waterway, and figure on this map comes straight from Dutch open data (CBS, PDOK, Kadaster, KNMI, RVO). Pan by dragging, scroll to zoom, or take this quick 5-step tour.",
      pos: "bottom-center",
      target: null,
      enter() {
        app.setMode(null);
        app.clearSelection();
        app.setLens(null);
        app.home();
      },
    },
    {
      title: "Cities, Landmarks & Het IJ",
      body: "Each of the 56 Dutch cities sits at its urban core with bespoke skyline art—here in Amsterdam and Zaanstad, connected by Het IJ / Noordzeekanaal to the North Sea. Open the panel to inspect estimated GDP (≈), jobs, and districts.",
      pos: "bottom-left",
      target: "#city-panel",
      enter() {
        app.setMode(null);
        app.setLens(null);
        const ams = app.cityById.get("GM0363");
        if (ams) {
          app.selectCity(ams, { fly: false });
          app.flyTo(ams.x - 2, ams.y - 3, Math.max(app.cam.scale, 1.35), 650);
        }
      },
    },
    {
      title: "24 Data Map Lenses",
      body: "Switch lenses along the bottom bar to recolour the Netherlands by household income, population density, HBO/WO degrees, housing, mental health, or earthquakes. Drag across the legend scale to isolate specific ranges.",
      pos: "bottom-center",
      target: "#lens-dock",
      enter() {
        app.setMode(null);
        app.clearSelection();
        app.home();
        app.setLens("income");
      },
    },
    {
      title: "Yields & Advisors Council",
      body: "Click any stat in the top bar for provincial and city rankings, or open Advisors to explore interactive dashboards for Economy, Energy, People, Prosperity, Knowledge, Commerce, Culture, Land, and Explorer.",
      pos: "top-right",
      target: "#btn-advisors",
      enter() {
        app.setLens(null);
        app.clearSelection();
        if (app.hasMode("advisor")) app.setMode("advisor", { id: "economy" });
      },
    },
    {
      title: "Search, Share & Almanac",
      body: "Press / to search cities, dorpen & provinces, R to show power & subsurface sites, Almanac for methodology, and ? anytime to replay this tour or view shortcuts.",
      pos: "top-right",
      target: "#btn-help",
      enter() {
        app.setMode(null);
        app.clearSelection();
        app.setLens(null);
        app.home();
      },
    },
  ];

  function clearRing() {
    if (ringedEl) ringedEl.classList.remove("tour-ring");
    ringedEl = null;
  }

  function applyRing(selector) {
    clearRing();
    if (!selector) return;
    const el = document.querySelector(selector);
    if (el) {
      el.classList.add("tour-ring");
      ringedEl = el;
    }
  }

  function ensureOverlayDom() {
    if (!scrim) {
      scrim = document.createElement("div");
      scrim.className = "tour-scrim";
      scrim.hidden = true;
      document.body.appendChild(scrim);
    }
    if (!connSvg) {
      connSvg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      connSvg.setAttribute("class", "tour-connector");
      connSvg.setAttribute("aria-hidden", "true");
      connSvg.style.display = "none";
      document.body.appendChild(connSvg);
    }
  }

  function drawConnector() {
    if (!connSvg) return;
    if (!active || !card || card.hidden || !ringedEl) {
      connSvg.style.display = "none";
      connSvg.innerHTML = "";
      return;
    }
    const cr = card.getBoundingClientRect();
    const tr = ringedEl.getBoundingClientRect();
    if (!cr.width || !tr.width) {
      connSvg.style.display = "none";
      return;
    }
    // Nearest anchor point on card border to the center of the highlighted target element
    const tx = Math.max(tr.left, Math.min(tr.right, cr.left + cr.width / 2));
    const ty = Math.max(tr.top, Math.min(tr.bottom, cr.top + cr.height / 2));
    const cx = Math.max(cr.left, Math.min(cr.right, tr.left + tr.width / 2));
    const cy = Math.max(cr.top, Math.min(cr.bottom, tr.top + tr.height / 2));
    if (Math.hypot(tx - cx, ty - cy) < 12) {
      connSvg.style.display = "none";
      return;
    }
    connSvg.style.display = "block";
    connSvg.innerHTML = `
      <defs>
        <marker id="tour-arrow" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
          <path d="M 0 1 L 9 5 L 0 9 z" fill="#f6d56b"/>
        </marker>
      </defs>
      <line x1="${cx}" y1="${cy}" x2="${tx}" y2="${ty}" stroke="#f6d56b" stroke-width="2.2" stroke-dasharray="5 4" marker-end="url(#tour-arrow)"/>
      <circle cx="${cx}" cy="${cy}" r="4" fill="#f6d56b"/>`;
  }

  function ensureCard() {
    ensureOverlayDom();
    if (card) return card;
    card = document.createElement("aside");
    card.id = "tour-card";
    card.className = "tour-card panel";
    card.setAttribute("role", "dialog");
    card.setAttribute("aria-modal", "false");
    card.setAttribute("aria-labelledby", "tour-title");
    card.hidden = true;
    card.addEventListener("click", (e) => {
      const btn = e.target.closest("button[data-tour]");
      if (!btn) return;
      const act = btn.dataset.tour;
      if (act === "skip" || act === "finish") close({ reset: true });
      else if (act === "prev") show(step - 1);
      else if (act === "next") show(step + 1);
    });
    window.addEventListener("resize", () => active && drawConnector());
    document.body.appendChild(card);
    return card;
  }

  function show(idx) {
    step = Math.max(0, Math.min(steps.length - 1, idx));
    const s = steps[step];
    const el = ensureCard();
    el.dataset.pos = s.pos || "bottom-center";
    el.hidden = false;
    if (scrim) scrim.hidden = false;
    active = true;
    try { s.enter?.(); } catch { /* ignore */ }
    applyRing(s.target);

    const nl = isNl();
    const titlesNl = [
      "Welkom in Nederland",
      "Steden, Iconen & Het IJ",
      "24 Interactieve Kaartlenzen",
      "Opbrengsten & Adviesraad",
      "Zoeken, Delen & Almanak",
    ];
    const bodiesNl = [
      "Elke hex, stad, vaarweg en elk cijfer komt rechtstreeks uit Nederlandse open data (CBS, PDOK, Kadaster, KNMI, RVO). Sleep om te pannen, scroll om te zoomen of volg deze korte rondleiding.",
      "Elke van de 56 steden heeft eigen skyline-kunst — zoals Amsterdam en Zaanstad langs Het IJ en het Noordzeekanaal. Open het paneel voor geschat BBP (≈), banen en sectoren.",
      "Kies onderin lenzen om Nederland te kleuren op inkomen, dichtheid, hbo/wo-opleiding, woningmarkt, mentale gezondheid of aardbevingen. Sleep over de legenda om een bereik te isoleren.",
      "Klik bovenin op elk kengetal voor provinciale en stedelijke ranglijsten, of open de Adviseurs voor diepgaande dashboards voor Economie, Energie, Bevolking, Cultuur en meer.",
      "Druk op / om steden, dorpen, iconen & provincies te zoeken, R voor energie- en grondstofbronnen, Almanak voor bronvermelding en ? om deze rondleiding opnieuw te starten.",
    ];
    const last = step === steps.length - 1;
    el.innerHTML = `
      <div class="tour-head">
        <span class="tour-step">${icon("pedia", "🧭", { size: 13 })} ${nl ? "Rondleiding" : "Tour"} · ${step + 1} / ${steps.length}</span>
        <button type="button" class="icon-btn tour-close" data-tour="skip" aria-label="Close tour">${icon("close", "✕", { size: 12 })}</button>
      </div>
      <h3 id="tour-title">${esc(nl ? (titlesNl[step] || s.title) : s.title)}</h3>
      <p class="tour-body">${esc(nl ? (bodiesNl[step] || s.body) : s.body)}</p>
      <div class="tour-dots" aria-hidden="true">${steps.map((_, i) => `<i${i === step ? ' class="on"' : ""}></i>`).join("")}</div>
      <div class="tour-actions">
        <button type="button" class="tour-skip" data-tour="skip">${t("skipTour")}</button>
        <div class="tour-nav">
          ${step > 0 ? `<button type="button" class="tour-btn" data-tour="prev">${t("back")}</button>` : ""}
          <button type="button" class="tour-btn primary" data-tour="${last ? "finish" : "next"}">${last ? (nl ? "Begin met verkennen" : "Start exploring") : `${t("next")} ›`}</button>
        </div>
      </div>`;

    // Flash bright highlight pulse so the eye tracks the card even when it repositions.
    el.classList.remove("tour-pop");
    void el.offsetWidth;
    el.classList.add("tour-pop");

    clearTimeout(connTimer);
    requestAnimationFrame(drawConnector);
    connTimer = setTimeout(drawConnector, 260);
  }

  function start() {
    help?.close?.();
    show(0);
  }

  function close({ reset = false } = {}) {
    if (!active) return;
    active = false;
    markSeen();
    clearRing();
    clearTimeout(connTimer);
    if (card) card.hidden = true;
    if (scrim) scrim.hidden = true;
    if (connSvg) { connSvg.style.display = "none"; connSvg.innerHTML = ""; }
    if (reset) {
      app.setMode(null);
      app.clearSelection();
      app.setLens(null);
      app.home();
    }
  }

  function maybeAutoStart() {
    if (!seenBefore() && !hasDeepLink()) start();
  }

  onLangChange(() => { if (active) show(step); });

  return {
    start,
    close: () => close({ reset: true }),
    maybeAutoStart,
    get isOpen() { return active; },
  };
}
