import { expect, test } from "@playwright/test";

test("Outlook has its own disabled-by-default settings and saves a custom schedule", async ({ page }) => {
  await page.goto("/#settings");
  const outlook = page.locator(".outlook-settings");
  await expect(outlook.getByRole("heading", { name: "Outlook job alerts" })).toBeVisible();
  await expect(outlook.getByLabel("Enable automatic Outlook discovery")).not.toBeChecked();
  await expect(outlook.getByLabel("Initial email lookback in hours")).toHaveValue("48");
  await expect(outlook.getByLabel("Outlook frequency")).toHaveValue("daily");
  await expect(outlook.getByRole("button", { name: "Check job alerts now" })).toBeDisabled();
  await outlook.getByLabel("Mailbox email address").fill("alert-fixture@example.test");
  await outlook.getByLabel("Microsoft application (client) ID").fill("12345678-1234-4000-8000-123456789abc");
  await outlook.getByLabel("Outlook frequency").selectOption("custom");
  await outlook.getByLabel("Times in Central (HH:MM, separated by commas)").fill("08:30, 12:00, 17:15");
  await outlook.getByRole("button", { name: "Save Outlook settings" }).click();
  await expect(outlook.getByText("Outlook settings saved.")).toBeVisible();
  await page.reload();
  await expect(outlook.getByLabel("Times in Central (HH:MM, separated by commas)")).toHaveValue("08:30, 12:00, 17:15");
});
