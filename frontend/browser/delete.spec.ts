import { expect, test } from "@playwright/test";

const description = "Build Python APIs. Fully remote anywhere in the United States. This is a permanent position.";

test("Delete removes a job from Opportunities at once, offers Undo, and asks first for a saved job", async ({ page, request }) => {
  const plain = await (await request.post("/api/jobs", { data: {
    title: "Delete Fixture Engineer", company: "Example Labs", url: "https://jobs.example.com/delete-1", description,
  } })).json();
  const saved = await (await request.post("/api/jobs", { data: {
    title: "Saved Delete Fixture", company: "Example Labs", url: "https://jobs.example.com/delete-2", description,
  } })).json();
  expect((await request.post(`/api/jobs/${saved.id}/decisions`, { data: { action: "save" } })).ok()).toBeTruthy();

  await page.goto("/#opportunities");
  // Ordinary jobs: no reason, no confirmation, gone immediately, with a brief Undo.
  let dialogs = 0;
  page.on("dialog", dialog => { dialogs += 1; void dialog.accept(); });
  const card = (title: string) => page.locator(".job-card").filter({ has: page.getByRole("button", { name: title, exact: true }) });
  await card("Delete Fixture Engineer").getByRole("button", { name: "Delete", exact: true }).click();
  await expect(page.getByRole("button", { name: "Delete Fixture Engineer", exact: true })).toHaveCount(0);
  expect(dialogs).toBe(0);
  await page.getByRole("button", { name: "Undo" }).click();
  await expect(page.getByText("Job restored.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Delete Fixture Engineer", exact: true })).toBeVisible();

  // A saved job asks before it is deleted. Its record and history stay stored.
  await card("Saved Delete Fixture").getByRole("button", { name: "Delete", exact: true }).click();
  await expect(page.getByRole("button", { name: "Saved Delete Fixture", exact: true })).toHaveCount(0);
  expect(dialogs).toBe(1);
  const dashboard = await (await request.get("/api/dashboard")).json();
  expect(dashboard.jobs.map((job: { id: string }) => job.id)).not.toContain(saved.id);
});
