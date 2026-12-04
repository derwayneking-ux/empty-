import { expect, test } from "@playwright/test";

const H = { "x-atlas-client": "1" };

// Settings against the real core: rename the assistant, manage memory, see to-dos on the HUD, then hand it over.
test("settings rename, memory, today panel and reset for a new person", async ({ page, request }) => {
  await page.goto("/");
  await page.getByRole("button", { name: /Settings/ }).click();
  const names = page.getByTestId("settings-identity");
  await names.getByLabel("Assistant name").fill("Rose");
  await names.getByLabel("What it calls you").fill("boss");
  await names.getByRole("button", { name: "Save names" }).click();
  await expect(names.getByText("✓ Saved.")).toBeVisible();
  expect((await (await request.get("/api/health")).json()).assistant_name).toBe("Rose");
  await expect(page.getByRole("heading", { name: "What Rose remembers" })).toBeVisible();

  const mem = page.getByTestId("settings-memory");
  await mem.getByLabel("New memory").fill("I take my coffee black");
  await mem.getByRole("button", { name: "Remember" }).click();
  await expect(mem.getByText("I take my coffee black")).toBeVisible();
  await mem.getByLabel("Search memories").fill("coffee");
  await expect(mem.locator(".memory-list li")).toHaveCount(1);
  await mem.getByRole("button", { name: /Forget/ }).click();
  await expect(mem.getByText("Nothing matches.")).toBeVisible();

  const voice = page.getByTestId("settings-voice");
  await expect(voice.getByTestId("voice-using")).toHaveText("the computer's voice"); // no model files in the test core
  await expect(voice.getByTestId("install-voice")).toContainText("Download the free voice");

  const em = page.getByTestId("settings-emergency");
  await expect(em.getByText("Ambulance")).toBeVisible();
  await expect(em.getByText(/Ministry of Health/)).toBeVisible();
  await em.getByLabel("Emergency numbers").fill("Police=911");
  await em.getByTestId("save-emergency").click();
  await expect(em.getByText("Rose will say: call 911.", { exact: false })).toBeVisible();
  await em.getByLabel("Emergency numbers").fill("");
  await em.getByTestId("save-emergency").click();
  await expect(em.getByText(/999 for police/)).toBeVisible();

  await expect(page.getByTestId("settings-email").getByText(/Email is not set up/)).toBeVisible();
  await expect(page.getByTestId("settings-device").getByText(/No update link is set up yet/)).toBeVisible();

  // A to-do with a time that has come shows on the HUD and as a reminder card.
  const soon = new Date(Date.now() - 1000);
  const iso = `${soon.getFullYear()}-${String(soon.getMonth() + 1).padStart(2, "0")}-${String(soon.getDate()).padStart(2, "0")}T${String(soon.getHours()).padStart(2, "0")}:${String(soon.getMinutes()).padStart(2, "0")}`;
  await request.post("/api/todos", { headers: H, data: { text: "Water the plants", due: iso } });
  await page.getByRole("button", { name: /Live HUD/ }).click();
  await expect(page.getByTestId("today-card").getByText("Water the plants")).toBeVisible();
  await expect(page.getByTestId("reminders").getByText("Water the plants")).toBeVisible({ timeout: 25_000 });
  await page.getByTestId("today-card").getByLabel("Done: Water the plants").check();
  await expect(page.getByTestId("today-card").getByText("Water the plants")).toHaveCount(0);
  await page.getByTestId("exit-live").click();

  await page.getByRole("button", { name: /Settings/ }).click();
  const reset = page.getByTestId("settings-reset");
  await reset.getByRole("button", { name: "Reset for a new person…" }).click();
  await reset.getByTestId("confirm-reset").click();
  await expect(reset.getByText(/Reset done/)).toBeVisible();
  const h = await (await request.get("/api/health")).json();
  expect(h.assistant_name).toBe("Atlas");
  expect(h.user_name).toBe("");
});
