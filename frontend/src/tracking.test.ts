import { describe, expect, it } from "vitest";
import { shortlistEligible, type Job } from "./jobs";
import { addDays, centralToday } from "./tracking";

const job = { id: "a", freshness: undefined, application: undefined } as unknown as Job;

describe("application tracking", () => {
  it("keeps submitted applications out of fresh results but not drafts", () => {
    expect(shortlistEligible(job)).toBe(true);
    expect(shortlistEligible({ ...job, application: { id: "x", stage: "resume_prepared", label: "Résumé prepared", submitted_on: null } })).toBe(true);
    expect(shortlistEligible({ ...job, application: { id: "x", stage: "applied", label: "Applied", submitted_on: "2026-12-18" } })).toBe(false);
  });
  it("uses Central dates for due dates", () => {
    expect(centralToday(new Date("2026-12-19T03:00:00Z"))).toBe("2026-12-18");
    expect(addDays("2026-12-30", 7)).toBe("2027-01-06");
  });
});
