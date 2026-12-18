import { describe, expect, it } from "vitest";
import { diffWords, statusLine } from "./documents";

describe("before and after highlighting", () => {
  it("marks only changed words", () => {
    expect(diffWords("Built Python APIs for teams", "Built reliable Python APIs for teams")).toEqual([
      { text: "Built", type: "same" }, { text: "reliable", type: "add" }, { text: "Python APIs for teams", type: "same" },
    ]);
    expect(diffWords("Old summary", "")).toEqual([{ text: "Old summary", type: "del" }]);
    expect(diffWords("", "New")).toEqual([{ text: "New", type: "add" }]);
  });
});

describe("document status line", () => {
  it("summarizes the background checks in plain words", () => {
    const check = { status: "verified", pages: 2, target: 2, renderer: "Microsoft Word", checked_at: "", notes: [] };
    const ats = { keywords: ["python", "sql"], covered: ["python"], supported_not_shown: [], not_evidenced: ["sql"], warnings: [] };
    expect(statusLine({ page_check: check, ats, origin: "openai" })).toEqual(
      ["2 pages verified in Word", "1 of 2 posting keywords shown", "Tailored with OpenAI"]);
    expect(statusLine({ page_check: { ...check, status: "unverified", pages: null }, ats: null, origin: "local" })).toEqual(
      ["Page count not verified (Word unavailable)", "Drafted locally"]);
  });
});
