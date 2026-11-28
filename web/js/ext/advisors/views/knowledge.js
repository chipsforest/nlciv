// Knowledge advisor: waiting for data. The built Dutch data has no education, occupation or university figures yet, so
// this view draws no charts. It says what it will show and which sources feed it.
// The earlier US dashboard (degrees, broadband, science workers) came from ACS tables; there is no Dutch broadband source.
import { emptyState } from "../core/view.js";

export function mount(ctx) {
  const { data, el } = ctx;
  emptyState(el, data, {
    lead: "No education figures are loaded in this build, so nothing is drawn here: no degrees, no occupations, no universities.",
    shows: [
      "Educational attainment: the share of adults with a higher education degree, by municipality",
      "The science and technology workforce, from occupations by region",
      "Research universities and their student numbers",
      "Degrees against household income, with the places linked to the map",
    ],
    needs: [
      { id: "cbs_regional", note: "Educational attainment (table 85525NED) and occupations (table 86277NED) are named in this source but are not in the built data." },
      { id: "nl_wonders", note: "University directory and student enrolment from DUO. Not fetched yet." },
    ],
    note: "The age structure of the population (under 15, 65 and over) is real and lives in the People advisor.",
  });
  return {};
}
