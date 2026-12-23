import { describe, expect, it } from "vitest";
import { greeting, recommended, salary, selectJobs, status, visibleJobs, type Job } from "./jobs";

const sample: Job = {
  id: "first", title: "Python Backend Engineer", company: "Juniper Harbor", description: "Maintain Python APIs.",
  url: null, workplace: "remote", texas: "allowed", employment: "permanent",
  salary_min: 12_500_000, salary_max: 14_500_000, synthetic: true,
  first_seen: "2026-12-18T15:00:00Z", posted_at: null, verified_at: null, score: 91,
  state: "new", restored: false, screening: { status: "pass", findings: [] },
  rationale: null, warning: null, history: [],
};

describe("opportunity presentation", () => {
  it("keeps exclusions and dismissals out of recommendations", () => {
    expect(recommended(sample)).toBe(true);
    expect(recommended({ ...sample, state: "dismissed" })).toBe(false);
    expect(recommended({ ...sample, screening: { status: "exclude", findings: [] }, restored: true })).toBe(false);
  });
  it("finds jobs across several fields and sorts by annual pay", () => {
    const high = { ...sample, id: "high", salary_max: 18_000_000 };
    const other = { ...sample, id: "other", company: "Elsewhere" };
    expect(selectJobs([sample, high, other], "recommended", "JUNIPER python", "salary").map(job => job.id))
      .toEqual(["high", "first"]);
  });
  it("routes restored exclusions to review while preserving the original screen", () => {
    const restored: Job = { ...sample, restored: true, screening: { status: "exclude", findings: [] } };
    expect(status(restored)).toBe("Restored for review");
    expect(selectJobs([restored], "review", "", "match")).toEqual([restored]);
    expect(selectJobs([restored], "excluded", "", "match")).toEqual([]);
  });
  it("hides excluded jobs unless asked, and keeps restored ones", () => {
    const excluded: Job = { ...sample, id: "out", screening: { status: "exclude", findings: [] } };
    const restored: Job = { ...excluded, id: "back", restored: true };
    const all = [sample, excluded, restored];
    expect(visibleJobs(all, false).map(job => job.id)).toEqual(["first", "back"]);
    expect(visibleJobs(all, true)).toEqual(all);
    expect(visibleJobs([excluded], false, "excluded")).toEqual([excluded]);
  });
  it("holds jobs with an unverified work location in their own hidden category, never as matches", () => {
    const held: Job = { ...sample, id: "held", screening: { status: "review", findings: [], geography: "verify" } };
    const saved: Job = { ...held, id: "saved", state: "saved" };
    const foreign: Job = { ...sample, id: "abroad", screening: { status: "exclude", findings: [], geography: "excluded" } };
    const all = [sample, held, saved, foreign];
    expect(visibleJobs(all, false).map(job => job.id)).toEqual(["first", "saved"]);
    expect(visibleJobs(all, true).map(job => job.id)).toEqual(["first", "saved", "abroad"]);
    expect(selectJobs(all, "location", "", "match").map(job => job.id)).toEqual(["held", "saved"]);
    expect(visibleJobs(selectJobs(all, "location", "", "match"), false, "location").map(job => job.id)).toEqual(["held", "saved"]);
    expect(recommended(held)).toBe(false);
    expect(selectJobs(all, "recommended", "", "match").map(job => job.id)).toEqual(["first"]);
    expect(status(held)).toBe("Location unverified");
    expect(status(foreign)).toBe("Excluded");
  });
  it("keeps unknown and exact pay values distinct", () => {
    expect(salary(sample)).toBe("$125k–$145k");
    expect(salary({ ...sample, salary_min: null, salary_max: null })).toBe("Pay unknown");
    expect(salary({ ...sample, salary_min: null, salary_max: 10_999_900 })).toBe("Up to $109,999.00");
  });
  it("greets based on local Central time across midnight UTC", () => {
    expect(greeting(new Date("2026-12-18T14:00:00Z"))).toBe("Good morning");
    expect(greeting(new Date("2026-12-18T20:00:00Z"))).toBe("Good afternoon");
    expect(greeting(new Date("2026-12-19T01:00:00Z"))).toBe("Good evening");
  });
  it("breaks equal real evaluation scores with employer preference and a stable ID", () => {
    const evaluated = {
      score: 90, coverage: 65, band: "Priority", placement: "recommended" as const,
      provisional: false, career_priority: 1, employer_preference: 0,
    };
    const startup = { ...sample, id: "a", evaluation: { ...evaluated, employer_preference: -1 } };
    const government = { ...sample, id: "b", evaluation: evaluated };
    const unknown = { ...sample, id: "c", evaluation: evaluated };
    const established = { ...sample, id: "d", evaluation: { ...evaluated, employer_preference: 1 } };
    expect(selectJobs([unknown, startup, established, government], "recommended", "", "match").map(job => job.id))
      .toEqual(["d", "b", "c", "a"]);
  });
});
