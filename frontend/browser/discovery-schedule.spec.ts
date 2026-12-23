import { expect, test } from "./fixtures";

test("discovery schedule and cleanup are independently saved", async ({ page }) => {
  await page.goto("/#settings");
  const settings = page.getByRole("group", { name: "Schedule and unsaved job cleanup" });
  await expect(settings.getByText(/Once weekly · Saturday · 8:30 AM Central/)).toBeVisible();
  await settings.getByLabel("Automatic discovery").selectOption("twice_daily");
  await settings.getByLabel("Second time (Central)").fill("17:15");
  await settings.getByLabel("Maximum time an unsaved discovery stays in Nova").selectOption("7");
  await settings.getByRole("button", { name: "Save schedule and cleanup" }).click();
  await expect(page.getByText("Schedule and cleanup saved.")).toBeVisible();
  await page.reload();
  await expect(settings.getByLabel("Second time (Central)")).toHaveValue("17:15");
  await expect(settings.getByLabel("Maximum time an unsaved discovery stays in Nova")).toHaveValue("7");
  await settings.getByLabel("Automatic discovery").selectOption("disabled");
  await settings.getByRole("button", { name: "Save schedule and cleanup" }).click();
  await expect(settings.getByText(/Disabled\. Run now remains available\./)).toBeVisible();
  await expect(settings.getByLabel("Maximum time an unsaved discovery stays in Nova")).toHaveValue("7");
  await page.getByRole("link", { name: "Nova home" }).click();
  await expect(page.getByRole("button", { name: /^Run now$/i })).toBeEnabled();
});
