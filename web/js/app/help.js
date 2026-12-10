// Keyboard & mouse cheat-sheet.
import { icon } from "../ui/icon.js";
import { t, isNl, onLangChange } from "../ui/i18n.js";

const isMac = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent || "");
const MOD = isMac ? "⌘" : "Ctrl";

const ROWS_EN = [
  ["Move", [
    [["Drag", "←↑→↓", "WASD"], "Pan the map"],
    [["Scroll", "+", "–"], "Zoom in and out"],
    [["Double-click"], "Zoom in on a spot"],
    [["Two fingers"], "Pinch to zoom, drag to pan (touch)"],
    [["Minimap"], "Click or drag to jump"],
  ]],
  ["Explore", [
    [["Click city"], "Open the city screen"],
    [["Click dorp"], "Open municipality or city statistics"],
    [["Click land"], "Open that province"],
    [["/", `${MOD} K`], "Search cities, dorpen, landmarks & provinces"],
    [["L", "Shift L"], "Next / previous lens"],
    [["Legend"], "Hover or drag the scale to show only that range"],
    [["R"], "Show or hide resources"],
  ]],
  ["Panels", [
    [["?"], "This help"],
    [["Esc"], "Close help, search, Almanac, then the panel"],
  ]],
];

const ROWS_NL = [
  ["Bewegen", [
    [["Slepen", "←↑→↓", "WASD"], "Kaart verschuiven"],
    [["Scroll", "+", "–"], "In- en uitzoomen"],
    [["Dubbelklik"], "Inzoomen op een punt"],
    [["Twee vingers"], "Knijpen om te zoomen, slepen om te pannen"],
    [["Minimap"], "Klik of sleep om te springen"],
  ]],
  ["Verkennen", [
    [["Klik stad"], "Open stadsvenster"],
    [["Klik dorp"], "Open gemeente- of stadsgegevens"],
    [["Klik provincie"], "Open provincieoverzicht"],
    [["/", `${MOD} K`], "Zoek steden, dorpen, iconen & provincies"],
    [["L", "Shift L"], "Volgende / vorige lens"],
    [["Legenda"], "Beweeg of sleep om één bereik te tonen"],
    [["R"], "Toon of verberg grondstoffen"],
  ]],
  ["Vensters", [
    [["?"], "Dit helpvenster"],
    [["Esc"], "Sluit help, zoeken, Almanak of paneel"],
  ]],
];

export function initHelp({ onStartTour } = {}) {
  const modal = document.getElementById("help");
  if (!modal) return { open() {}, close() {}, get isOpen() { return false; } };
  const card = modal.querySelector(".help-card");
  let restore = null;
  function renderCard() {
    const nl = isNl();
    const rows = nl ? ROWS_NL : ROWS_EN;
    card.innerHTML = `
    <button class="icon-btn help-close" data-close aria-label="Close help">${icon("close", "✕", { size: 13 })}</button>
    <h2 id="help-title">${icon("help", "?", { size: 22 })}<span>${t("controls")}</span></h2>
    <div class="help-cols">${rows.map(([title, items]) => `
      <section><h3>${title}</h3>${items.map(([keys, what]) => `
        <div class="help-row"><span class="keys">${keys.map((k) => `<kbd>${k}</kbd>`).join("")}</span><span>${what}</span></div>`).join("")}
      </section>`).join("")}</div>
    <p class="help-foot">${nl ? "Alle cijfers komen uit Nederlandse open data: bekijk de <b>Almanak</b> voor bronnen." : "Every number traces back to public data: open the <b>Almanac</b> for sources. The link in the address bar always reopens this exact view."}
      ${nl
        ? 'Gegenereerd met <b>Antigravity</b> (AI-ondersteund gebouwd — niet volledig met de hand door een mens geprogrammeerd), onder leiding van <b>Gustavo Carrera</b>'
        : 'Generated with <b>Antigravity</b> (AI-built — not fully hand-coded by a human), directed for the Netherlands by <b>Gustavo Carrera</b>'}
      (<a href="https://www.linkedin.com/in/gustavo-carrera/" target="_blank" rel="noopener">LinkedIn</a>) ·
      <a href="about.html">About</a> · <a href="contact.html">Contact</a> · <a href="terms.html">Terms</a> ·
      <a href="mailto:info@nlciv.com">info@nlciv.com</a> ·
      Source code: <a href="https://github.com/chipsforest/nlciv" target="_blank" rel="noopener">github.com/chipsforest/nlciv</a>
      (MIT; a fork of <a href="https://karpathy.ai/usaciv" target="_blank" rel="noopener">usaciv</a> by Andrej Karpathy; run it with uv, see its README).</p>
    ${onStartTour ? `<div class="help-actions"><button type="button" class="btn help-tour-btn" data-tour-start>${t("takeTour")}</button></div>` : ""}`;
  }
  renderCard();
  onLangChange(renderCard);

  const close = () => {
    if (modal.hidden) return;
    modal.hidden = true;
    if (restore && document.contains(restore)) restore.focus();
    restore = null;
  };
  modal.addEventListener("click", (e) => {
    if (e.target.closest("[data-tour-start]")) { close(); onStartTour?.(); return; }
    if (e.target === modal || e.target.closest("[data-close]")) close();
  });
  modal.addEventListener("keydown", (e) => {
    if (e.key !== "Tab") return;
    const focusables = [...card.querySelectorAll("button, a[href]")].filter((el) => el.offsetParent !== null);
    if (!focusables.length) return;
    const i = focusables.indexOf(document.activeElement);
    e.preventDefault();
    focusables[(i + (e.shiftKey ? -1 : 1) + focusables.length) % focusables.length].focus();
  });

  return {
    open() {
      if (!modal.hidden) return;
      restore = document.activeElement;
      modal.hidden = false;
      card.querySelector("[data-close]").focus();
    },
    close,
    toggle() { modal.hidden ? this.open() : close(); },
    get isOpen() { return !modal.hidden; },
  };
}
