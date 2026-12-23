import { expect, test } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { writeFileSync } from "node:fs";
import { resolve } from "node:path";

// Named to run after dashboard.spec.ts, whose first tests expect an empty database. It sets up documents itself if needed.
const root = resolve(import.meta.dirname, "..", "..");
const python = resolve(root, ".venv", "Scripts", "python.exe");
const fixture = (code: string, ...args: string[]) => execFileSync(python, ["-c", code, ...args], { cwd: root, maxBuffer: 20_000_000 });

test("résumé bullets move up and down, show in the preview at once, and keep their order after saving, reopening and export",
  async ({ page, request }, info) => {
  const setup = await (await request.get("/api/documents/setup")).json();
  if (!setup.ready) {
    const facts = JSON.parse(fixture("import json; from tests.word_fixtures import facts; print(json.dumps([f.model_dump(mode='json') for f in facts()]))").toString());
    expect((await request.post("/api/inventory/import", { data: { schema_version: "2.1", facts } })).ok()).toBe(true);
    const template = fixture("import sys, base64; from tests.word_fixtures import template_bytes; sys.stdout.write(base64.b64encode(template_bytes()).decode())").toString();
    const imported = await request.post("/api/templates", { data: { filename: "synthetic-template.docx", content_base64: template } });
    const templateId = imported.ok() ? (await imported.json()).template.id : (await (await request.get("/api/templates")).json())[0].id;
    expect((await request.post("/api/documents/setup", { data: { template_id: templateId, profile: true, inventory: true } })).ok()).toBe(true);
  }
  const job = await (await request.post("/api/jobs", { data: {
    title: "Bullet Order Fixture Engineer", company: "Ordering Health", url: "https://jobs.example.com/bullet-order",
    workplace: "remote", texas: "allowed", employment: "permanent",
    description: "Build Python APIs and LangChain workflows. Fully remote anywhere in the United States. Requirements: Python, SQL and monitoring.",
  } })).json();
  expect((await request.post(`/api/jobs/${job.id}/decisions`, { data: { action: "save" } })).ok()).toBeTruthy();
  const generated = await (await request.post(`/api/jobs/${job.id}/documents/resume/generate`)).json();
  const group = generated.content.groups.find((entry: { bullets: unknown[] }) => entry.bullets.length >= 3);
  const label: string = generated.labels[group.item_id];
  const before: string[] = group.bullets.map((line: { text: string }) => line.text);

  await page.goto(`/#documents/${job.id}/resume`);
  await expect(page.getByText("Ready", { exact: true })).toBeVisible({ timeout: 30_000 });
  await page.getByRole("button", { name: "Edit" }).click();
  const section = page.locator(".document-editor > section").filter({ has: page.getByRole("heading", { name: label, exact: true }) });
  const bullet = (n: number) => section.getByRole("textbox", { name: `Bullet ${n} for ${label}`, exact: true });
  const preview = page.getByRole("article", { name: "Résumé preview" });
  const order = async (texts: string[]) => {
    const shown = await preview.locator(".preview-bullet").allTextContents();
    return texts.map(text => shown.indexOf(text));
  };

  // Visible arrows on every bullet; the first cannot move up and the last cannot move down.
  await expect(section.getByRole("button", { name: `Move Bullet 1 for ${label} up` })).toBeDisabled();
  await expect(section.getByRole("button", { name: `Move Bullet ${before.length} for ${label} down` })).toBeDisabled();
  await section.getByRole("button", { name: `Move Bullet 2 for ${label} up` }).click();
  await expect(bullet(1)).toHaveValue(before[1]);
  await expect(bullet(2)).toHaveValue(before[0]);
  const moved = await order([before[1], before[0]]);
  expect(moved[0]).toBeGreaterThanOrEqual(0);
  expect(moved[0]).toBeLessThan(moved[1]);                     // The live preview follows before saving.
  await section.getByRole("button", { name: `Move Bullet 1 for ${label} down` }).click();
  await section.getByRole("button", { name: `Move Bullet 2 for ${label} up` }).click();
  await expect(bullet(1)).toHaveValue(before[1]);

  // Remove and Add keep working with the arranged order.
  const count = before.length;
  await section.getByRole("button", { name: "Remove", exact: true }).nth(2).click();
  await expect(section.getByRole("textbox")).toHaveCount(count - 1);
  await section.getByText("Add another accomplishment").click();
  await section.locator(".candidates").getByRole("button", { name: "Add" }).first().click();
  await expect(section.getByRole("textbox")).toHaveCount(count);
  const arranged = await section.getByRole("textbox").evaluateAll(areas => areas.map(area => (area as HTMLTextAreaElement).value));
  expect(await order(arranged)).toEqual([...(await order(arranged))].sort((a, b) => a - b));

  await page.getByRole("button", { name: "Save and finish" }).click();
  await expect(page.getByText("Saved. Nova rechecked it and updated the Word file.")).toBeVisible({ timeout: 30_000 });
  const ascending = (values: number[]) => values.every((value, index) => value >= 0 && (index === 0 || value > values[index - 1]));
  expect(ascending(await order(arranged))).toBe(true);
  const saved = await (await request.get(`/api/documents/${generated.id}`)).json();
  const stored = saved.content.groups.find((entry: { item_id: string }) => entry.item_id === group.item_id);
  expect(stored.bullets.map((line: { text: string }) => line.text)).toEqual(arranged);
  expect(stored.owner_order).toBe(true);

  // Reopening keeps the order, and so does the Word file.
  await page.reload();
  await expect(page.getByText("Ready", { exact: true })).toBeVisible({ timeout: 30_000 });
  expect(ascending(await order(arranged))).toBe(true);
  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "Download DOCX" }).click();
  const docx = info.outputPath("arranged.docx");
  await (await download).saveAs(docx);
  const texts = JSON.parse(fixture("import json, sys; from backend.word_template import load; "
    + "print(json.dumps([p.text for p in load(open(sys.argv[1], 'rb').read()).paragraphs]))", docx).toString()) as string[];
  const where = arranged.map(text => texts.findIndex(paragraph => paragraph.includes(text)));
  expect(ascending(where)).toBe(true);
  writeFileSync(info.outputPath("order.json"), JSON.stringify({ arranged, where }));
});
