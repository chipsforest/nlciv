// First-visit interactive guided walkthrough (and replayable anytime from Help -> Controls).
import { esc } from "../format.js";
import { icon } from "./icon.js";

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
  return ["city", "state", "lens", "advisor", "at"].some((k) => p.has(k));
}

/** Build the interactive tour overlay. Call `maybeAutoStart()` once extensions have installed. */
export function initTour({ app, help } = {}) {
  let card = null;
  let step = 0;
  let active = false;
  let ringedEl = null;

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
      pos: "top-right",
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
      body: "Press / to search any city or province, R to show power & subsurface sites, Almanac for full methodology, and ? anytime to replay this tour or view shortcuts.",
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

  function ensureCard() {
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
    document.body.appendChild(card);
    return card;
  }

  function show(idx) {
    step = Math.max(0, Math.min(steps.length - 1, idx));
    const s = steps[step];
    const el = ensureCard();
    el.dataset.pos = s.pos || "bottom-center";
    el.hidden = false;
    active = true;
    try { s.enter?.(); } catch { /* ignore */ }
    applyRing(s.target);

    const last = step === steps.length - 1;
    el.innerHTML = `
      <div class="tour-head">
        <span class="tour-step">${icon("pedia", "🧭", { size: 13 })} Tour · ${step + 1} / ${steps.length}</span>
        <button type="button" class="icon-btn tour-close" data-tour="skip" aria-label="Close tour">${icon("close", "✕", { size: 12 })}</button>
      </div>
      <h3 id="tour-title">${esc(s.title)}</h3>
      <p class="tour-body">${esc(s.body)}</p>
      <div class="tour-dots" aria-hidden="true">${steps.map((_, i) => `<i${i === step ? ' class="on"' : ""}></i>`).join("")}</div>
      <div class="tour-actions">
        <button type="button" class="tour-skip" data-tour="skip">Skip tour</button>
        <div class="tour-nav">
          ${step > 0 ? `<button type="button" class="tour-btn" data-tour="prev">Back</button>` : ""}
          <button type="button" class="tour-btn primary" data-tour="${last ? "finish" : "next"}">${last ? "Start exploring" : "Next ›"}</button>
        </div>
      </div>`;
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
    if (card) card.hidden = true;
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

  return {
    start,
    close: () => close({ reset: true }),
    maybeAutoStart,
    get isOpen() { return active; },
  };
}
