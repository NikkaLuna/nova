import { describe, expect, it } from "vitest";
import { diffWords, livePreview, moveBullet, statusLine, type DocumentView } from "./documents";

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

describe("manual bullet order", () => {
  const line = (id: string, text: string) => ({ id, text, fact_ids: [`F-${id}`], lead_in: "", rationale: "", origin: "inventory" });
  const content = (): DocumentView["content"] => ({ kind: "resume", groups: [
    { item_id: "p1", bullets: [line("a", "Alpha"), line("b", "Bravo"), line("c", "Charlie")], candidates: ["F-x"] },
    { item_id: "p2", bullets: [line("d", "Delta")], candidates: [] },
  ] });
  const preview = [{ role: "heading", text: "EXPERIENCE" }, { role: "position", text: "Role one" },
    { role: "bullet", text: "Alpha", id: "a" }, { role: "bullet", text: "Bravo", id: "b" }, { role: "bullet", text: "Charlie", id: "c" },
    { role: "position", text: "Role two" }, { role: "bullet", text: "Delta", id: "d" }, { role: "heading", text: "EDUCATION" }];

  it("moves a bullet within its section, keeps its details and marks the section as arranged", () => {
    const draft = content();
    moveBullet(draft, 0, 2, -1);
    expect(draft.groups![0].bullets.map(entry => entry.id)).toEqual(["a", "c", "b"]);
    expect(draft.groups![0].bullets[1]).toEqual(line("c", "Charlie"));
    expect(draft.groups![0].owner_order).toBe(true);
    expect(draft.groups![1].owner_order).toBeUndefined();
    moveBullet(draft, 0, 0, -1);                       // Already first: nothing changes.
    moveBullet(draft, 1, 0, 1);                        // Already last.
    expect(draft.groups![0].bullets.map(entry => entry.id)).toEqual(["a", "c", "b"]);
    expect(draft.groups![1].owner_order).toBeUndefined();
  });

  it("shows the current order, edits, removals and additions in the live preview", () => {
    const view = { content: content(), preview };
    expect(livePreview(view, content())).toEqual(preview);
    const draft = content();
    moveBullet(draft, 0, 0, 1);
    draft.groups![0].bullets.splice(2, 1);
    draft.groups![0].bullets.push(line("e", "Echo"));
    draft.groups![1].bullets[0].text = "Delta  edited";
    expect(livePreview(view, draft).map(entry => entry.text)).toEqual(
      ["EXPERIENCE", "Role one", "Bravo", "Alpha", "Echo", "Role two", "Delta edited", "EDUCATION"]);
  });
});
