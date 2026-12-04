import { expect, test } from "@playwright/test";

// Morning briefing against the real core (scripted test model): save a time and my number, then brief me now.
test("morning briefing settings and brief me now", async ({ page, request }) => {
  await page.goto("/");
  await page.getByRole("button", { name: /Settings/ }).click();
  const b = page.getByTestId("settings-briefing");
  await expect(b.getByText(/Set up email above/)).toBeVisible(); // loaded
  await b.getByLabel("Briefing time").fill("06:00");
  await b.getByLabel("My phone number").fill("+1 868 555 1234");
  await b.getByLabel("Phone me with it").check();
  await expect(b.getByText(/Calling is not set up/)).toBeVisible();
  await b.getByRole("button", { name: "Save briefing" }).click();
  await expect(b.getByText("✓ Saved. Next briefing at 06:00.")).toBeVisible();
  const info = await (await request.get("/api/briefing")).json();
  expect(info.my_phone).toBe("+18685551234");
  expect(info.call).toBe(true);
  // No Vapi here, so there is no "by phone" button: nothing can ring.
  await expect(b.getByRole("button", { name: "Brief me now by phone" })).toHaveCount(0);
  await b.getByRole("button", { name: "Brief me now" }).click();
  await expect(b.getByTestId("briefing-latest").getByText(/\[test provider\] Test briefing/)).toBeVisible();
  // Leave it clean for other tests.
  await request.post("/api/briefing/settings", { headers: { "x-atlas-client": "1" }, data: { time: "", call: false, my_phone: "" } });
});
