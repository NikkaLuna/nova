import { expect, test } from "@playwright/test";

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
  await expect(page.getByRole("button", { name: "Run now" })).toBeDisabled();
  await expect(page.locator(".ask").getByText("Preview")).toBeVisible();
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
  await expect(dialog.getByText("65% evidence coverage", { exact: false })).toBeVisible();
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
});
