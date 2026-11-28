// Economy advisor: waiting for data. The built Dutch data has no GDP, jobs or income (CBS regional accounts and jobs by
// industry are not fetched yet), so this view draws no charts. It says what it will show and which source feeds it.
// The earlier US dashboard (GDP by industry, metro GDP circles, leaders, specialisation) came from BEA GDP and ACS jobs.
import { emptyState } from "../core/view.js";

export function mount(ctx) {
  const { data, el } = ctx;
  const gdpLoaded = data.levels.states.rows.some((r) => Number.isFinite(r.v.gdp));
  const jobsLoaded = Object.keys(data.nation.industries || {}).length > 0;
  emptyState(el, data, {
    lead: gdpLoaded && jobsLoaded
      ? "The economy data is present but this dashboard has not been built for it yet."
      : "No economic figures are loaded in this build, so nothing is drawn here: no GDP, no jobs by industry, no incomes.",
    shows: [
      "GDP and GDP per person for the provinces and the 56 cities, as circles on the map",
      "GDP by industry (SBI 2008) for the Netherlands, and the provinces where each industry is biggest",
      "Which cities specialise in which industry: their share of jobs against the national share",
      "Growth against output for the cities",
    ],
    needs: [
      { id: "cbs_economy", note: "Regional accounts (table 85925NED) and employee jobs by SBI 2008 sector (table 83582NED). Not fetched yet." },
      { id: "cbs_regional", note: "Household income (table 86380NED) is named in this source but is not in the built data." },
    ],
    note: "Population, growth and age are real and live in the People advisor; WOZ home values and housing are in Prosperity & Housing.",
  });
  return {};
}
