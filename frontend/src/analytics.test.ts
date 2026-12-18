import { describe, expect, it } from "vitest";
import { hoursText, rateText } from "./analytics";

describe("analytics presentation", () => {
  it("always shows numerator, denominator and pending cases", () => {
    expect(rateText({ numerator: 1, denominator: 2, pending: 1, percent: 50 })).toBe("1 of 2 (50%) · 1 pending");
    expect(rateText({ numerator: 0, denominator: 0, pending: 0, percent: null })).toBe("No submitted applications in this period");
  });
  it("formats estimated time", () => {
    expect(hoursText(30)).toBe("30 minutes");
    expect(hoursText(120)).toBe("2 hours");
    expect(hoursText(90)).toBe("1.5 hours");
  });
});
