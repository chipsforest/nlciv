// Energy & Resources advisor: waiting for data. resources.json (wind turbines, solar parks, power plants, oil and gas
// fields) is not built for the Netherlands yet, so this view draws no charts. It says what it will show and which
// sources feed it. When the file exists the dashboard still has to be rebuilt for the Dutch resource types
// (the US version had coal and metal mines, hydro and shale plays; see docs/PORTING_TODO.md).
import { emptyState } from "../core/view.js";

export function mount(ctx) {
  const { app, data, el } = ctx;
  const built = !!app.data.resources;
  emptyState(el, data, {
    lead: built
      ? "A resources file is present, but this dashboard has not been rebuilt for the Dutch resource types yet, so nothing is drawn."
      : "No energy or resource sites are loaded in this build, so nothing is drawn here.",
    shows: [
      "Wind turbines, solar parks and major power plants as circles sized by capacity",
      "Oil and gas fields, including the Groningen gas field",
      "The mix of mapped capacity by type, and the capacity per province",
      "A site list that flies the map to the site you pick",
    ],
    needs: [
      { id: "rvo_energy", note: "Wind turbines, solar parks, regional renewable capacity (table 85004NED) and major power plants. Not fetched yet." },
      { id: "nlog_subsurface", note: "Outlines and production status of onshore and offshore oil and gas fields. Not fetched yet." },
    ],
  });
  return {};
}
