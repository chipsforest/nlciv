// Culture advisor: waiting for data. The built Dutch data has no religion, wellbeing, hazard or wonder files yet, so this
// view draws no charts. It says what it will show and which sources feed it.
// The earlier US dashboard (national parks, the Religion Census, CDC PLACES, FEMA disasters) has no Dutch counterpart.
import { emptyState } from "../core/view.js";

export function mount(ctx) {
  const { data, el } = ctx;
  emptyState(el, data, {
    lead: "No culture data is loaded in this build, so nothing is drawn here: no religion, no wellbeing, no hazards, no wonders.",
    shows: [
      "Wonders of the land: national parks, protected wetlands and research universities, with the rule that picks each",
      "Faith: religious affiliation by province and COROP region (a survey of 2010 to 2015)",
      "Wellbeing by municipality: perceived health, mental distress and loneliness",
      "Hazards: the earthquakes recorded in Groningen and Limburg",
    ],
    needs: [
      { id: "nl_wonders", note: "National parks (PDOK) and research universities (DUO). Not fetched yet." },
      { id: "pdok_wetlands", note: "Designated wetlands, for protected land. Not fetched yet." },
      { id: "cbs_religion", note: "Religious affiliation by region (table 83288NED). Not fetched yet." },
      { id: "rivm_health", note: "Health Monitor 2024 estimates by municipality. Not fetched yet." },
      { id: "knmi_hazards", note: "KNMI earthquake catalogue, magnitude 1.0 and up since 2000. Not fetched yet." },
    ],
  });
  return {};
}
