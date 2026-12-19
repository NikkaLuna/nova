import { expect, test } from "@playwright/test";

test("professional positioning can be imported and persists across reload", async ({ page }) => {
  await page.goto("/#settings");
  const panel = page.locator("section").filter({ has: page.getByRole("heading", { name: "Professional positioning" }) });
  await panel.getByLabel("Import and save positioning JSON").setInputFiles({
    name: "positioning.json", mimeType: "application/json", buffer: Buffer.from(JSON.stringify({
      enabled: true, tracks: ["applied_ai", "backend"], target: { low: 113000, high: 137000 }, preferred: 127000,
      role_targets: { "Fixture AI Engineer": { low: 118000, high: 143000 } },
    })),
  });
  await expect(panel.getByText("Positioning saved.")).toBeVisible();
  await page.reload();
  await expect(panel.getByRole("checkbox", { name: "Use professional positioning" })).toBeChecked();
  await expect(panel.getByLabel("Preferred base ($)")).toHaveValue("127000");
  await panel.getByText("Role-specific salary targets").click();
  await expect(panel.getByText("Fixture AI Engineer", { exact: false })).toBeVisible();
});
