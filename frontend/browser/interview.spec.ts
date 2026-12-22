import { expect, test } from "@playwright/test";

test("saved job opens interview prep and a mock answer stays hidden until submitted", async ({ page, request }) => {
  const result = await request.post("/api/jobs", { data: {
    title: "Python Interview Fixture", company: "Example Health", description: "Build Python APIs with reliable retries.",
  } });
  expect(result.ok()).toBeTruthy();
  const job = await result.json();
  expect((await request.post(`/api/jobs/${job.id}/decisions`, { data: { action: "save" } })).ok()).toBeTruthy();
  await page.goto("/#saved");
  await page.getByRole("link", { name: "Interview Prep", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Interview Prep" })).toBeVisible();
  await page.getByRole("button", { name: "Generate Interview Preparation" }).click();
  await expect(page.getByText("Interview preparation ready.")).toBeVisible();
  const mock = page.locator("#prep-mock");
  await mock.getByLabel("Practice mode").selectOption("python");
  await expect(mock.getByText("Suggested answer and study notes")).toHaveCount(0);
  await mock.getByLabel("Your answer").fill("Use a hash set and check membership before adding the next key.");
  await mock.getByRole("button", { name: "Submit and self-review" }).click();
  await expect(mock.getByText("Suggested answer and study notes")).toBeVisible();
  await expect(mock.getByText("Practice history · 1 attempt")).toBeVisible();
  await page.getByLabel("Private preparation notes").fill("Revisit cancellation and backpressure.");
  await page.getByRole("button", { name: "Save notes" }).click();
  await expect(page.getByText("Notes saved locally.")).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("Private preparation notes")).toHaveValue("Revisit cancellation and backpressure.");
});
