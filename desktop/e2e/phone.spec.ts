import { devices, expect, test } from "@playwright/test";

// Phone link: turn it on, pair with the QR code's link from a phone-sized browser, use Atlas there; settings stay on the PC.
test("pair a phone and use Atlas from it", async ({ page, browser, request }) => {
  await page.goto("/");
  await page.getByRole("button", { name: /Settings/ }).click();
  const p = page.getByTestId("settings-phone");
  await expect(p.getByLabel("Turn on the phone link")).toBeEnabled();
  await p.getByLabel("Turn on the phone link").click();
  await expect(p.getByText(/Phone link is on/)).toBeVisible();
  await p.getByRole("button", { name: "Pair a phone" }).click();
  await expect(p.getByAltText("QR code to pair a phone")).toBeVisible();
  const url = (await p.locator(".pair-url").textContent())!.trim();
  expect(url).toMatch(/^http:\/\/[\d.]+:8798\/pair\?code=/);

  const phoneCtx = await browser.newContext({ ...devices["Pixel 7"] });
  const phone = await phoneCtx.newPage();
  const base = url.split("/pair")[0];
  await phone.goto(base + "/");
  await expect(phone.getByText(/not paired with this phone yet/)).toBeVisible();
  await phone.goto(url);
  await expect(phone.getByTestId("assistant-name")).toBeVisible();
  await expect(phone.getByRole("button", { name: /Tasks/ })).toBeVisible();
  await expect(phone.getByRole("button", { name: /Settings/ })).toHaveCount(0);
  await phone.screenshot({ path: "test-results/phone-home.png" });
  // the same link cannot pair a second phone
  const other = await (await browser.newContext()).newPage();
  await other.goto(url);
  await expect(other.getByText(/expired or was already used/)).toBeVisible();

  await page.reload();
  await page.getByRole("button", { name: /Settings/ }).click();
  await expect(page.getByTestId("settings-phone").getByText(/Android phone|Phone or tablet/)).toBeVisible();
  await page.getByTestId("settings-phone").getByRole("button", { name: "Unpair" }).click();
  await expect(page.getByTestId("settings-phone").getByRole("button", { name: "Unpair" })).toHaveCount(0); // the unpair has landed
  await phone.reload();
  await expect(phone.getByText(/not paired with this phone yet/)).toBeVisible();
  await request.post("/api/phone", { headers: { "x-atlas-client": "1" }, data: { enabled: false } });
  await phoneCtx.close();
});
