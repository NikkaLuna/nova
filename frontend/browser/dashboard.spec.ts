import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test } from "./fixtures";

test("dashboard matches the reference structure and respects reduced motion", async ({ page }, info) => {
  const errors: string[] = [];
  const nonlocal: string[] = [];
  page.on("pageerror", error => errors.push(error.message));
  page.on("request", request => {
    if (!request.url().startsWith("http://127.0.0.1:8876/")) nonlocal.push(request.url());
  });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.clock.setFixedTime(new Date("2026-12-18T20:00:00Z"));
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Good afternoon, Andrea" })).toBeVisible();
  await expect(page.getByText("Offline demo · Sample jobs")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Today’s shortlist" })).toBeVisible();
  await expect(page.getByText("5Strong matches")).toBeVisible();
  await expect(page.getByRole("button", { name: "Run now" })).toBeEnabled();
  await expect(page.getByText("Discovery has not run yet.")).toBeVisible();
  await expect(page.locator(".ask").getByText("Read-only")).toBeVisible();
  await expect(page.getByRole("button", { name: "Add job" })).toHaveCSS("transition-duration", "0s");
  await expect(page.locator(".shimmer")).toHaveCSS("animation-name", "none");
  await expect(page.locator(".twinkle").first()).toHaveCSS("animation-name", "none");
  await page.screenshot({ path: info.outputPath("dashboard.png"), fullPage: true });
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await expect(page.locator(".shimmer")).toHaveCSS("animation-name", "shimmer");
  await expect(page.locator(".twinkle").first()).toHaveCSS("animation-name", "twinkle");
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.getByRole("heading", { name: "Good afternoon, Andrea" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
  expect(errors).toEqual([]);
  expect(nonlocal).toEqual([]);
});

test("inspect, save, dismiss and restore jobs through the interface", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Inspect job" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText("Clears the Phase 1 screening rules", { exact: false })).toBeVisible();
  await dialog.getByRole("button", { name: "Save job" }).click();
  await expect(dialog.getByText("Job saved.")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await page.getByRole("button", { name: "Python Backend Engineer", exact: true }).click();
  await dialog.getByRole("button", { name: "Dismiss job" }).click();
  await dialog.getByLabel("Dismissal reason (optional)").fill("Testing a synthetic dismissal");
  await dialog.getByRole("button", { name: "Confirm dismissal" }).click();
  await expect(dialog.getByText("Job dismissed.")).toBeVisible();
  await page.reload();
  await expect(page.getByRole("button", { name: "Python Backend Engineer", exact: true })).toHaveCount(0);
  await page.getByRole("navigation").getByRole("link", { name: "Saved" }).click();
  await expect(page.getByRole("button", { name: "Applied AI Engineer", exact: true })).toBeVisible();
  await page.getByRole("navigation").getByRole("link", { name: "Opportunities" }).click();
  await page.getByLabel("Status filter").selectOption("dismissed");
  await page.getByRole("button", { name: "Python Backend Engineer", exact: true }).click();
  await expect(dialog.getByText("Testing a synthetic dismissal")).toBeVisible();
  await dialog.getByRole("button", { name: "Close dialog" }).click();
  await page.getByLabel("Status filter").selectOption("all");
  const excluded = page.getByRole("button", { name: "Platform Engineer", exact: true });
  const toggle = page.getByLabel("Show excluded jobs");
  await expect(toggle).not.toBeChecked();
  await expect(excluded).toHaveCount(0);
  await toggle.check();
  await expect(excluded).toBeVisible();
  await page.reload();
  await expect(toggle).toBeChecked();  // The choice is remembered.
  await expect(excluded).toBeVisible();
  await toggle.uncheck();
  await expect(excluded).toHaveCount(0);
  await page.getByLabel("Status filter").selectOption("excluded");
  await page.getByLabel("Search jobs").fill("Post Oak Systems");
  await page.getByRole("button", { name: "Platform Engineer", exact: true }).click();
  await expect(dialog.getByText("Exclusion · Remote only")).toBeVisible();
  await dialog.getByRole("button", { name: "Restore for review" }).click();
  await expect(dialog.getByText("Job restored for review.")).toBeVisible();
  await expect(dialog.getByText("Exclusion · Remote only")).toBeVisible();
  await dialog.getByRole("button", { name: "Close dialog" }).click();
  await page.getByLabel("Status filter").selectOption("review");
  await expect(page.getByRole("button", { name: "Platform Engineer", exact: true })).toBeVisible();
});

test("an offline URL can be completed with pasted evidence", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Add job" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByText("Enter manually", { exact: true }).click();
  await dialog.getByLabel("Posting URL", { exact: true }).fill("https://example.invalid/job");
  await dialog.getByRole("button", { name: "Add to Opportunities" }).click();
  await expect(dialog.getByText("Review · Incomplete posting")).toBeVisible();
  await expect(dialog.getByRole("link", { name: "Original posting" })).toHaveAttribute("target", "_blank");
  await dialog.getByRole("button", { name: "Edit posting" }).click();
  await dialog.getByLabel("Job title").fill("Synthetic API Engineer");
  await dialog.getByLabel("Company").fill("Fixture Studio");
  await dialog.getByLabel("Posting description").fill("Build Python APIs for document processing.");
  await dialog.getByRole("combobox", { name: "Workplace", exact: true }).selectOption("remote");
  await dialog.getByRole("combobox", { name: "Texas eligibility", exact: true }).selectOption("allowed");
  await dialog.getByRole("combobox", { name: "Employment", exact: true }).selectOption("permanent");
  await dialog.getByLabel("Annual salary minimum (USD)").fill("125000");
  await dialog.getByRole("button", { name: "Update posting" }).click();
  await expect(dialog.getByText("Clears the Phase 1 screening rules", { exact: false })).toBeVisible();
  await expect(dialog.getByText("Unscored", { exact: true })).toBeVisible();
  await dialog.getByRole("button", { name: "Close dialog" }).click();
  await page.getByLabel("Status filter").selectOption("manual");
  await expect(page.getByRole("button", { name: "Synthetic API Engineer", exact: true })).toBeVisible();
});

test("analyze a URL, review compatibility, and save the editable preview", async ({ page }) => {
  await page.route("**/api/jobs/analyze", route => route.fulfill({ json: {
    provider: "Greenhouse public API",
    warnings: [],
    job: {
      id: "preview", url: "https://job-boards.greenhouse.io/fixture/jobs/42",
      title: "Fixture Analysis Engineer", company: "Example Employer", description: "Build Python APIs.",
      workplace: "remote", texas: "allowed", employment: "permanent",
      salary_min: 12000000, salary_max: 14000000, posted_at: "2026-08-01",
      screening: { status: "pass", findings: [] },
    },
    evaluation: null,
  } }));
  await page.goto("/");
  await page.getByRole("button", { name: "Add job" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Job posting URL").fill("https://job-boards.greenhouse.io/fixture/jobs/42");
  await dialog.getByRole("button", { name: "Analyze job" }).click();
  await expect(dialog.getByRole("heading", { name: "Compatibility preview" })).toBeVisible();
  await expect(dialog.getByLabel("Job title")).toHaveValue("Fixture Analysis Engineer");
  await dialog.getByLabel("Company").fill("Edited Employer");
  await expect(dialog.getByText("Fields changed.", { exact: false })).toBeVisible();
  await dialog.getByRole("button", { name: "Update compatibility" }).click();
  await expect(dialog.getByText("Fields changed.", { exact: false })).toBeHidden();
  await dialog.getByRole("button", { name: "Add to Opportunities" }).click();
  await expect(dialog.getByRole("heading", { name: "Fixture Analysis Engineer" })).toBeVisible();
  await expect(dialog.getByText("Edited Employer", { exact: false })).toBeVisible();
});

test("evaluate using unreviewed sample inventory and reuse the result", async ({ page }) => {
  await page.goto("/#experience");
  await expect(page.getByRole("heading", { name: "Professional Experience" })).toBeVisible();
  await page.getByRole("button", { name: "Load sample inventory" }).click();
  const python = page.getByRole("article").filter({ hasText: "Built and maintained Python APIs" });
  await expect(python.getByText("pending", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Personal inventory" }).click();
  await expect(page.getByText("Sample facts added for review.")).toHaveCount(0);
  await expect(page.getByText("No personal experience has been imported here yet.", { exact: false })).toBeVisible();
  await page.getByRole("button", { name: "Sample inventory" }).click();
  await expect(python.getByText("pending", { exact: true })).toBeVisible();
  await page.getByRole("navigation").getByRole("link", { name: "Opportunities" }).click();
  await page.getByRole("button", { name: "Python Backend Engineer", exact: true }).click();
  const dialog = page.getByRole("dialog");
  if (await dialog.getByRole("button", { name: "Restore for review" }).isVisible()) {
    await dialog.getByRole("button", { name: "Restore for review" }).click();
  }
  await dialog.getByRole("button", { name: "Evaluate match" }).click();
  await expect(dialog.getByText("Evaluation saved.")).toBeVisible();
  await expect(dialog.getByText("76% evidence coverage", { exact: false })).toBeVisible();
  await expect(dialog.getByText("This match uses unreviewed inventory evidence.")).toBeVisible();
  await dialog.getByText("Posting excerpts and inventory evidence").click();
  await expect(dialog.getByText("Built and maintained Python APIs", { exact: false }).first()).toBeVisible();
  await dialog.getByRole("button", { name: "Evaluate match" }).click();
  await expect(dialog.getByText("Reused the existing evaluation.")).toBeVisible();
  await expect(dialog.getByText("$0.99 today", { exact: false })).toBeVisible();
});

test("a single inventory import automatically evaluates an existing manual posting", async ({ page, request }) => {
  const saved = await request.post("/api/jobs", { data: {
    title: "Inventory Import Engineer", company: "Synthetic Fixture",
    description: "Build Python APIs.", workplace: "remote", texas: "allowed",
    employment: "permanent", salary_min: 12_500_000,
  } });
  expect(saved.ok()).toBe(true);
  await page.goto("/#experience");
  await page.getByRole("button", { name: "Personal inventory" }).click();
  await page.getByRole("button", { name: "Import inventory" }).click();
  const fixture = [
    "# Sample owner | Nova master experience inventory",
    "## Fixture project",
    "### TEST-001 · API service",
    "Implemented · pending review · S01",
    "",
    "Built Python APIs.",
  ].join("\n");
  await page.getByLabel("Inventory file").setInputFiles({
    name: "fixture-inventory.md", mimeType: "text/markdown", buffer: Buffer.from(fixture),
  });
  await page.getByRole("button", { name: "Import and match" }).click();
  await expect(page.getByText("Imported 1 new entry.", { exact: false })).toBeVisible();
  await page.getByRole("navigation").getByRole("link", { name: "Opportunities" }).click();
  await page.getByRole("button", { name: "Inventory Import Engineer", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText("This match uses unreviewed inventory evidence.")).toBeVisible();
});

test("create and verify a local backup from Settings without any restore control", async ({ page }) => {
  await page.goto("/#settings");
  const panel = page.locator("section", { has: page.getByRole("heading", { name: "Backups" }) });
  await expect(panel.getByText("Backup-Nova.ps1 -Action Restore")).toBeVisible();
  await panel.getByRole("button", { name: "Back up now" }).click();
  await expect(panel.getByRole("status")).toContainText("Backup created and verified");
  await expect(panel.getByText("Manual backup").first()).toBeVisible();
  await panel.getByRole("button", { name: "Verify" }).first().click();
  await expect(panel.getByRole("status")).toContainText("Checksums, integrity and records match");
  await expect(page.getByRole("button", { name: /restore/i })).toHaveCount(0);
  // The OneDrive copy is off until the owner connects the Nova account and turns it on; reading it calls nothing.
  const onedrive = panel.getByRole("group", { name: "Second copy in the Nova OneDrive" });
  await expect(onedrive.getByText("Off. Backups stay only on this computer.")).toBeVisible();
  await expect(onedrive.getByText("Not connected")).toBeVisible();
  await expect(onedrive.getByLabel("Copy each verified scheduled backup to OneDrive")).not.toBeChecked();
});

test("generate a finished résumé in one click after a one-time setup", async ({ page, request }) => {
  const root = resolve(import.meta.dirname, "..", "..");
  const python = resolve(root, ".venv", "Scripts", "python.exe");
  const fixture = (code: string) => execFileSync(python, ["-c", code], { cwd: root, maxBuffer: 20_000_000 });
  const template = fixture("import sys; from tests.word_fixtures import template_bytes; sys.stdout.buffer.write(template_bytes())");
  const facts = JSON.parse(fixture("import json; from tests.word_fixtures import facts; print(json.dumps([f.model_dump(mode='json') for f in facts()]))").toString());
  expect((await request.post("/api/inventory/import", { data: { schema_version: "2.1", facts } })).ok()).toBe(true);
  const job = await (await request.post("/api/jobs", { data: {
    title: "Tailoring Fixture Engineer", company: "Synthetic Health", workplace: "remote", texas: "allowed",
    employment: "permanent", salary_min: 12_500_000,
    description: "Build Python APIs and LangChain workflows. Requirements: Python, SQL and monitoring.",
  } })).json();

  // Find the job, save it, and click Generate résumé.
  await page.goto("/#opportunities");
  await page.getByRole("button", { name: "Tailoring Fixture Engineer", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Save job" }).click();
  await expect(dialog.locator(".badge").getByText("Saved", { exact: true })).toBeVisible();
  await dialog.getByRole("link", { name: "Generate résumé" }).click();

  // First time only: choose the template, then one confirmation covers the profile and the trusted inventory.
  await expect(page.getByRole("heading", { name: "One-time setup" })).toBeVisible();
  await page.getByLabel("Résumé template (.docx)").setInputFiles({ name: "synthetic-template.docx",
    mimeType: "application/vnd.openxmlformats-officedocument.wordprocessingml.document", buffer: template });
  await expect(page.getByText("synthetic-template.docx · 3 roles")).toBeVisible();
  await expect(page.getByText("TAYLOR SAMPLE")).toBeVisible();
  await expect(page.getByLabel(/Use my master inventory \(\d+ entries in \d+ sections\)/)).toBeChecked();
  await page.getByRole("button", { name: "Confirm and generate résumé" }).click();

  // The finished résumé: preview, status and three actions. No fact or bullet approvals.
  await expect(page.getByText("Ready", { exact: true })).toBeVisible({ timeout: 30_000 });
  const preview = page.getByRole("article", { name: "Résumé preview" });
  await expect(preview).toContainText("TAYLOR SAMPLE");
  await expect(preview).toContainText("fictional warehouses");
  await expect(page.getByText(/posting keywords shown · Drafted locally/)).toBeVisible();
  await expect(page.getByText(/Microsoft Word is unavailable/).first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Regenerate" })).toBeVisible();

  await page.getByRole("button", { name: "Edit" }).click();
  const summary = page.getByRole("textbox", { name: "Summary" });
  await summary.fill(`${await summary.inputValue()} Focused on dependable delivery.`);
  await page.getByRole("button", { name: "Save and finish" }).click();
  await expect(page.getByText("Saved. Nova rechecked it and updated the Word file.")).toBeVisible();
  await expect(preview).toContainText("Focused on dependable delivery.");

  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "Download DOCX" }).click();
  const file = await (await download).path();
  expect(readFileSync(file).subarray(0, 2).toString()).toBe("PK");

  // Setup is remembered: the cover letter takes one click.
  await page.goto(`/#documents/${job.id}/cover_letter`);
  await expect(page.getByRole("article", { name: "Cover letter preview" })).toContainText("Synthetic Health", { timeout: 30_000 });
  await expect(page.getByText("Ready", { exact: true })).toBeVisible();
  await expect(page.getByRole("article", { name: "Cover letter preview" })).toContainText(/Sincerely,\s*Taylor Sample$/);
  await expect(page.getByRole("article", { name: "Cover letter preview" }).getByText(/^As a consultant supporting Harbor Demo, I /)).toBeVisible();

  // Both files for the same job download from the Documents list.
  await page.goto("/#documents");
  for (const label of ["Download Résumé DOCX", "Download Cover letter DOCX"]) {
    const saved = page.waitForEvent("download");
    await page.getByRole("link", { name: label }).first().click();
    expect(readFileSync(await (await saved).path()).subarray(0, 2).toString()).toBe("PK");
  }

  // A résumé left unfinished by the earlier step-by-step flow finishes when opened.
  const second = await (await request.post("/api/jobs", { data: {
    title: "Legacy Draft Engineer", company: "Synthetic Clinic", workplace: "remote", texas: "allowed",
    employment: "permanent", salary_min: 12_500_000, description: "Build Python APIs. Requirements: Python and SQL.",
  } })).json();
  expect((await request.post(`/api/jobs/${second.id}/documents`, { data: { kind: "resume" } })).ok()).toBe(true);
  await page.reload();
  await page.getByRole("button", { name: "Finish and download" }).click();
  await expect(page.getByText("Ready", { exact: true })).toBeVisible({ timeout: 30_000 });
  await expect(page.getByRole("link", { name: "Download DOCX" })).toBeVisible();

  await page.goto("/#settings");
  await expect(page.getByLabel("Use OpenAI to tailor wording and choose the strongest accomplishments")).not.toBeChecked();
  await expect(page.getByLabel(/Trust my master inventory/)).toBeChecked();
});

test("Run now explains missing sources and discovery settings save without running", async ({ page }) => {
  const nonlocal: string[] = [];
  page.on("request", request => {
    if (!request.url().startsWith("http://127.0.0.1:8876/")) nonlocal.push(request.url());
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Run now" }).click();
  await expect(page.locator(".notice")).toContainText("Set up discovery in Settings");
  await page.goto("/#settings");
  const panel = page.locator(".discovery-settings");
  await expect(panel.getByRole("heading", { name: "Discovery" })).toBeVisible();
  await expect(panel.getByLabel("Use TheirStack")).not.toBeChecked();
  await expect(panel.getByText("One-time setup: create a free account")).toBeVisible();
  await panel.getByLabel("Target roles").fill("AI Engineer\nData Engineer");
  await panel.getByRole("button", { name: "Confirm search preferences" }).click();
  await expect(panel.getByText("Search preferences confirmed.")).toBeVisible();
  await panel.getByText("Advanced: add employer boards by hand").click();
  await panel.getByRole("button", { name: "Add employer board" }).click();
  await panel.getByLabel("Board name").fill("synthetic-board");
  await panel.getByRole("button", { name: "Save discovery settings" }).click();
  await expect(panel.getByText("Discovery settings saved.")).toBeVisible();
  await expect(page.locator(".mode span")).toHaveText("Discovery · 1 board");
  await expect(panel.getByText("No unverified links.")).toBeVisible();
  await panel.getByRole("button", { name: "Remove" }).click();
  await panel.getByRole("button", { name: "Save discovery settings" }).click();
  await expect(page.locator(".mode span")).toHaveText("Discovery not set up");
  expect(nonlocal).toEqual([]);
});

test("track an application from the job dialog, follow up, prepare and ask Nova", async ({ page }) => {
  await page.goto("/");
  const ask = page.locator(".ask");
  await ask.getByRole("button", { name: "Which job should I look at first?" }).click();
  await expect(ask.locator(".citations button").first()).toBeVisible();
  const created = await page.request.post("/api/jobs", { data: {
    title: "Tracked Fixture Engineer", company: "Fixture Tracking Co", url: "https://example.invalid/tracked",
    description: "Build Python APIs. On-call one week a quarter.", workplace: "remote", texas: "allowed",
    employment: "permanent", salary_min: 12000000, salary_max: 14000000,
  } });
  const jobId = (await created.json()).id;
  await page.goto("/#opportunities");
  await page.reload();
  await page.getByRole("button", { name: "Tracked Fixture Engineer" }).click();
  const jobDialog = page.getByRole("dialog");
  await expect(jobDialog.getByRole("heading", { name: "Track application" })).toBeVisible();
  await jobDialog.getByLabel("Status").selectOption("applied");
  await jobDialog.getByRole("button", { name: "Start tracking" }).click();
  await expect(jobDialog.getByText("Applied · submitted", { exact: false })).toBeVisible();
  await jobDialog.getByRole("link", { name: "Open in Applications" }).click();
  const card = page.locator(".application").filter({ hasText: "Tracked Fixture Engineer" });
  await card.locator("summary").click();
  await expect(card.getByText("Follow up if you have not heard back")).toBeVisible();
  await card.getByLabel("Status").selectOption("phone_screening");
  await card.getByRole("button", { name: "Add status" }).click();
  await expect(card.locator(".stage-chip")).toHaveText("Phone screening");
  await card.getByLabel("Contacts").fill("Sam, recruiter");
  await card.getByRole("button", { name: "Save notes" }).click();
  await expect(card.getByText("Notes saved.")).toBeVisible();
  await page.goto("/#interviews");
  await page.getByRole("button", { name: "Prepare" }).click();
  await page.getByText("Preparation sheet").click();
  await expect(page.getByText("no verified research", { exact: false })).toBeVisible();
  await expect(page.getByText("on-call work", { exact: false })).toBeVisible();
  await page.goto("/");
  await expect(page.getByText("1Interviews")).toBeVisible();
  await page.locator(".ask").getByRole("button", { name: "How are my applications going?" }).click();
  await expect(page.locator(".ask").getByText("submitted 1 application", { exact: false })).toBeVisible();
  expect(jobId).toBeTruthy();
});

test("analytics shows rates with their counts, a table view and editable baselines", async ({ page, request }, info) => {
  // Its own data: one posting with pay and one submitted application.
  const job = await (await request.post("/api/jobs", { data: {
    title: "Analytics Fixture Engineer", company: "Fixture Analytics Co", url: "https://example.invalid/analytics",
    description: "Build Python APIs.", workplace: "remote", texas: "allowed",
    employment: "permanent", salary_min: 12000000, salary_max: 14000000,
  } })).json();
  const today = new Date().toLocaleDateString("en-CA", { timeZone: "America/Chicago" });
  expect((await request.post(`/api/jobs/${job.id}/application`, { data: { stage: "applied", occurred_on: today, note: "" } })).ok()).toBe(true);
  await page.goto("/#analytics");
  await expect(page.getByRole("heading", { name: "Analytics" })).toBeVisible();
  const submitted = page.locator(".stat").filter({ has: page.getByText("Submitted", { exact: true }) });
  await expect(submitted).toBeVisible();
  await expect(submitted.locator("strong")).toHaveText("1");
  await expect(page.getByText("Pay not posted")).toBeVisible();
  const salary = page.locator(".chart").filter({ hasText: "Posted salary" });
  await salary.getByRole("button", { name: "Show table" }).click();
  await expect(salary.getByRole("columnheader", { name: "Annual pay, midpoint" })).toBeVisible();
  await page.getByLabel("Score band").selectOption("");
  await page.getByLabel("Tailoring a résumé", { exact: false }).fill("90");
  await page.getByRole("button", { name: "Save baselines" }).click();
  await expect(page.getByText("Baselines saved.")).toBeVisible();
  await page.screenshot({ path: info.outputPath("analytics.png"), fullPage: true });
});
