import { expect, test } from "@playwright/test";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";

const ws = () => process.env.E2E_WORKSPACE!;

test.beforeEach(async ({ page }) => {
  await page.goto("/");
  await expect(page.getByTestId("system-status")).toContainText(/Online|Emergency/);
});

test("home shows real core state and labels the test provider", async ({ page }) => {
  await expect(page.getByTestId("assistant-name")).toHaveText("Atlas");
  await expect(page.getByTestId("test-banner")).toBeVisible();
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Tester");
  const modules = page.getByTestId("modules");
  await expect(modules).toContainText("Test provider");
  await expect(modules).toContainText("Not configured"); // no voice keys in this run
  await expect(page.getByTestId("voice-mode")).toBeDisabled(); // voice needs a Groq key
  await expect(page.getByTestId("text-mode")).toHaveAttribute("aria-pressed", "true");
});

test("chat round trip persists in the conversation", async ({ page }) => {
  await page.getByLabel("Mode").selectOption("fast");
  await page.getByLabel("Message").fill("hello there");
  await page.getByLabel("Message").press("Enter");
  await expect(page.getByTestId("transcript")).toContainText("[test provider] You said: hello there");
});

test("approving a file write creates the file; the timeline records it", async ({ page }) => {
  await page.getByLabel("Message").fill("write file e2e-approved.txt with approved content");
  await page.getByLabel("Message").press("Enter");
  const card = page.getByTestId("approval-card");
  await expect(card).toContainText("fs_write");
  expect(existsSync(join(ws(), "e2e-approved.txt"))).toBe(false); // nothing happens before approval
  await card.getByRole("button", { name: "Approve" }).click();
  await expect(page.locator(".msg-assistant").last()).toContainText("Verified on disk: True");
  expect(readFileSync(join(ws(), "e2e-approved.txt"), "utf8")).toBe("approved content");

  await page.locator("nav").getByRole("button", { name: "Tasks" }).click();
  const detail = page.getByTestId("run-detail");
  await expect(detail).toContainText(/approval requested/i);
  // Short requests take the fast path: the tool checks the file on disk itself, so no extra checking call is made.
  await expect(detail).toContainText(/Verified complete|verified: True/);
});

test("denying a file write leaves the disk untouched", async ({ page }) => {
  await page.getByLabel("Mode").selectOption("fast");
  await page.getByLabel("Message").fill("write file e2e-denied.txt with nope");
  await page.getByLabel("Message").press("Enter");
  await page.getByTestId("approval-card").getByRole("button", { name: "Deny" }).click();
  await expect(page.locator(".msg-assistant").last()).toContainText("DENIED");
  expect(existsSync(join(ws(), "e2e-denied.txt"))).toBe(false);
});

test("assist mode cannot change files", async ({ page }) => {
  await page.getByLabel("Mode").selectOption("fast");
  await page.getByLabel("Autonomy").selectOption("assist");
  await page.getByLabel("Message").fill("write file e2e-assist.txt with nope");
  await page.getByLabel("Message").press("Enter");
  await expect(page.locator(".msg-assistant").last()).toContainText("Not permitted");
  expect(existsSync(join(ws(), "e2e-assist.txt"))).toBe(false);
});

test("emergency stop blocks new work until released; audit chain verifies", async ({ page }) => {
  await page.locator("nav").getByRole("button", { name: "Security" }).click();
  await page.getByRole("button", { name: "Stop everything" }).click();
  await expect(page.getByTestId("system-status")).toContainText("Emergency stop");
  await page.locator("nav").getByRole("button", { name: "Home" }).click();
  await page.getByLabel("Message").fill("anything");
  await page.getByLabel("Message").press("Enter");
  await expect(page.getByRole("alert")).toContainText("Emergency stop is engaged");
  await page.locator("nav").getByRole("button", { name: "Security" }).click();
  await page.getByRole("button", { name: "Release" }).click();
  await expect(page.getByTestId("system-status")).toContainText("Online");
  await page.getByRole("button", { name: "Verify integrity" }).click();
  await expect(page.getByTestId("audit-verify")).toContainText("Chain intact");
  await expect(page.locator("table")).toContainText("emergency.engage");
});

test("system page lists honest feature status", async ({ page }) => {
  await page.locator("nav").getByRole("button", { name: "System" }).click();
  const t = page.getByTestId("features");
  await expect(t).toContainText("not started");
  await expect(t).toContainText("Accessibility tree on Linux (AT-SPI)");
  await expect(t).toContainText("Windows adapter (UI Automation");
});

test("computer page shows real capabilities, registry and screenshots", async ({ page }) => {
  await page.goto("/");
  await page.locator("nav").getByRole("button", { name: "Computer" }).click();
  await expect(page.getByTestId("computer-caps")).toBeVisible();
  await expect(page.getByTestId("app-registry")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Browser" })).toBeVisible();
  const button = page.getByRole("button", { name: "Take screenshot" });
  if (await button.isEnabled()) {
    await button.click();
    await expect(page.getByTestId("screenshot")).toBeVisible();
    const src = await page.getByTestId("screenshot").getAttribute("src");
    const r = await page.request.get(src!);
    expect(r.headers()["content-type"]).toBe("image/png");
  } else {
    // No display in this environment: the page must say why instead of pretending.
    await expect(page.locator(".problems")).toContainText(/display/i);
  }
});

test("saying 'show me the earth' on Home opens the Earth view, which follows spoken-style commands", async ({ page }) => {
  await page.route("https://earthquake.usgs.gov/**", (r) =>
    r.fulfill({ json: { features: [{ geometry: { coordinates: [-73.9, 40.7, 5] }, properties: { mag: 2.7, place: "New York", time: 0 } }] } }),
  );
  await page.route("**/api/geo/search**", (r) =>
    r.fulfill({ json: [{ name: "New York, United States", lat: 40.71, lon: -74, bbox: [40.4, 40.9, -74.3, -73.7], kind: "city" }] }),
  );
  await page.route("https://server.arcgisonline.com/**", (r) => r.abort());
  await page.goto("/");
  await page.getByPlaceholder("Ask me anything…").fill("Hey Atlas, show me the earth");
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("earth")).toBeVisible();
  await expect(page.getByTestId("earth-say")).toHaveText("Here is the Earth.");
  await expect(page.getByText("1 earthquakes, last 24 h")).toBeVisible();
  const cmd = page.getByLabel("Earth command");
  await cmd.fill("satellite view");
  await cmd.press("Enter");
  await expect(page.getByTestId("earth-say")).toHaveText("Satellite view.");
  await expect(page.getByRole("button", { name: "Satellite" })).toHaveClass(/on/);
  await cmd.fill("show me New York");
  await cmd.press("Enter");
  await expect(page.getByTestId("earth-say")).toContainText("There have been 1 earthquakes in this area");
});

test("turn off button stops the core only when the app started it", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByTestId("quit")).toBeVisible();
  // The e2e core is started directly (not by the Atlas app), so it refuses to stop and stays up.
  await page.getByTestId("quit").click();
  await expect(page.getByTestId("system-status")).toContainText("Online");
});
