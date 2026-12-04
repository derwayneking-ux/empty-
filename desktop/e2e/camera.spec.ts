import { expect, test } from "@playwright/test";

// Live camera vision with the REAL on-device models (MediaPipe object detector and gesture recogniser) in a real
// browser. The only stand-in is the camera itself: Chromium plays a video file instead (CAM_Y4M), so the test needs
// one. Run with: CAM_Y4M=/path/cats_and_dogs.y4m CAM_EXPECT="cat|dog" npx playwright test camera
const file = process.env.CAM_Y4M;
test.skip(!file, "needs CAM_Y4M, a video file standing in for the camera");
test.use({
  launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", `--use-file-for-fake-video-capture=${file}`] },
});

test("camera card finds things and hand gestures with the on-device models", async ({ page }) => {
  test.setTimeout(120_000);
  page.on("console", (m) => { if (m.type() === "error" || m.type() === "warning") console.log("console:", m.text().slice(0, 300)); });
  page.on("pageerror", (e) => console.log("pageerror:", e.message.slice(0, 300)));
  await page.goto("/");
  await page.getByTestId("enter-live").click();
  const card = page.getByTestId("camera-card");
  await expect(card).toContainText("Off.");
  await card.getByRole("button", { name: "Camera on" }).click();
  await expect(card).toContainText("VISION // LIVE", { timeout: 60_000 });
  await page.waitForTimeout(4000);
  await card.screenshot({ path: "test-results/camera-card.png" });
  const want = new RegExp(process.env.CAM_EXPECT ?? "person", "i");
  await expect(card.locator("p.muted.small").first()).toContainText(want, { timeout: 30_000 });
  console.log("camera card says:", await card.locator("p.muted.small").first().textContent());
  if (process.env.CAM_GESTURE) await expect(card).toContainText(new RegExp(process.env.CAM_GESTURE, "i"), { timeout: 30_000 });
  await card.getByRole("button", { name: "Camera off" }).click();
  await expect(card).toContainText("Off.");
});
