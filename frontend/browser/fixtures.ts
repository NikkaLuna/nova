import { expect, test as base } from "@playwright/test";

/** Every browser test starts on its own fresh Nova database (see tests/browser_app.py), so tests run alone or in any order. */
export const test = base.extend<{ freshNova: void }>({
  freshNova: [async ({ request }, use) => {
    const reset = await request.post("/__test__/reset");
    expect(reset.status(), "the isolated test server resets Nova before each test").toBe(204);
    await use();
  }, { auto: true }],
});

export { expect };
