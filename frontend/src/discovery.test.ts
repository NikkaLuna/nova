import { describe, expect, it } from "vitest";
import { discoveryLabel, runSummary, type DiscoveryOverview } from "./discovery";

const settings = { feeds: [], paid_search: false, keep_for_writing_cents: 20, keep_for_afternoon_cents: 22 };

describe("discovery summaries", () => {
  it("distinguishes failures, missing sources and zero new openings", () => {
    expect(runSummary(null)).toBe("Discovery has not run yet.");
    expect(runSummary({ status: "disabled", notices: [] })).toContain("Add an employer feed");
    const base = { id: 1, trigger: "morning", started_at: "2026-12-18T14:30:00+00:00", finished_at: "2026-12-18T14:31:00+00:00", notices: [] };
    expect(runSummary({ ...base, status: "complete", checked: 4, added: 0 })).toMatch(/^Morning run finished .* · 4 checked · no new jobs\.$/);
    expect(runSummary({ ...base, status: "partial", checked: 3, added: 1 })).toContain("finished with problems");
    expect(runSummary({ ...base, status: "interrupted" })).toContain("stopped before finishing");
  });

  it("labels configured sources", () => {
    const overview = (feeds: number, paid: boolean): DiscoveryOverview => ({
      settings: { ...settings, paid_search: paid, feeds: Array.from({ length: feeds }, () => ({ provider: "Greenhouse", board: "x" })) },
      last_run: null, review: [], search_max_cents: 22,
    });
    expect(discoveryLabel(overview(0, false))).toBe("Discovery not set up");
    expect(discoveryLabel(overview(2, true))).toBe("Discovery · 2 boards + web search");
  });
});
