import { describe, expect, it } from "vitest";
import { creditLine, discoveryLabel, runSummary, scheduleLabel, type DiscoveryOverview, type DiscoverySettings } from "./discovery";

const settings: DiscoverySettings = {
  roles: ["AI Engineer"], secondary_roles: [], search_terms: [], avoid_titles: [], priority_work: [], lower_work: [], preferences_confirmed_at: null, theirstack: false, theirstack_schedule: "daily" as const,
  monthly_credit_cap: 350, credits_per_run: 10, free_check_hours: 2 as const, auto_boards: true,
  feeds: [], paid_search: false, keep_for_writing_cents: 20, keep_for_afternoon_cents: 22,
  automatic: { frequency: "weekly", weekdays: [5], times: ["08:30"] }, expire_unsaved_days: 3,
};

describe("discovery summaries", () => {
  it("distinguishes failures, missing sources and zero new openings", () => {
    expect(runSummary(null)).toBe("Discovery has not run yet.");
    expect(runSummary({ status: "disabled", notices: [] })).toContain("Set up discovery in Settings");
    expect(runSummary({ id: 2, trigger: "hourly", status: "complete", checked: 0, added: 0, notices: [] })).toContain("Free check finished");
    const base = { id: 1, trigger: "morning", started_at: "2026-12-18T14:30:00+00:00", finished_at: "2026-12-18T14:31:00+00:00", notices: [] };
    expect(runSummary({ ...base, status: "complete", checked: 4, added: 0 })).toMatch(/^Morning run finished .* · 4 checked · 0 new jobs\.$/);
    expect(runSummary({ ...base, status: "partial", checked: 3, added: 1 })).toContain("finished with problems");
    expect(runSummary({ ...base, status: "interrupted" })).toContain("stopped before finishing");
  });

  it("reports exclusive dispositions and never replaces unknown usage with zero", () => {
    const details = {
      review: 0, excluded: 0, outdated: 11, duplicates: 2, outdated_duplicates: 4, sources: [], reasons: {}, errors: [],
      theirstack: { status: "cooldown" as const, credits_used: 0, credits_remaining: 310, returned: null },
    };
    const run = { status: "complete", trigger: "manual", checked: 17, added: 0, notices: [], details };
    expect(runSummary(run)).toContain(
      "17 checked · 0 new jobs · 11 outdated · 2 duplicates · 4 outdated and duplicate · TheirStack on cooldown · 0 credits used",
    );
    expect(runSummary({ ...run, details: { ...details, errors: ["Board unavailable"],
      theirstack: { ...details.theirstack, status: "error", credits_used: null } } }))
      .toMatch(/finished with problems.*TheirStack error · credits used unavailable/);
  });

  it("labels configured sources", () => {
    const overview = (feeds: number, paid: boolean): DiscoveryOverview => ({
      settings: { ...settings, paid_search: paid, feeds: Array.from({ length: feeds }, () => ({ provider: "Greenhouse", board: "x" })) },
      last_run: null, review: [], search_max_cents: 22, next_run_at: null,
    });
    expect(discoveryLabel(overview(0, false))).toBe("Discovery not set up");
    expect(scheduleLabel(overview(0, false))).toBe("Once weekly · Saturday · 8:30 AM Central");
    expect(discoveryLabel(overview(2, true))).toBe("Discovery · 2 boards + web search");
    expect(discoveryLabel({ ...overview(0, false), settings: { ...settings, theirstack: true }, auto_boards: 3 }))
      .toBe("Discovery · TheirStack + 3 boards");
    expect(creditLine({ used_this_month: 40, monthly_cap: 350, projected_month: 120, provider_remaining: 310, last_checked: null }))
      .toBe("40 of 350 credits used this month · 310 left on the account · about 120 at this pace");
  });
});
