import { expect, test } from "@playwright/test";

// The Live HUD against the real core (scripted test model): build a creation by typing, then research and present.
test("live HUD builds a creation and presents a report", async ({ page }) => {
  test.setTimeout(90_000);
  await page.goto("/");
  await page.getByTestId("enter-live").click();
  await expect(page.getByTestId("live")).toBeVisible();
  await expect(page.getByTestId("reactor")).toBeVisible();
  await expect(page.getByText("SYSTEM // TELEMETRY")).toBeVisible();
  await expect(page.getByTestId("hands-free")).toBeDisabled(); // no Groq key in the test core

  // Subtitles start off; Atlas shows what it is doing instead. Turning them on is remembered.
  await expect(page.getByTestId("toggle-subtitles")).toHaveAttribute("aria-pressed", "false");
  await page.getByTestId("toggle-subtitles").click();
  await expect(page.getByTestId("toggle-subtitles")).toHaveAttribute("aria-pressed", "true");

  await page.getByRole("button", { name: "TEXT" }).click();
  const input = page.getByTestId("live-input");
  await input.fill("make me a snake game");
  await input.press("Enter");
  await expect(page.getByTestId("creation")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Test creation" })).toBeVisible();
  const frame = page.frameLocator('[data-testid="creation-frame"]');
  await expect(frame.locator("#t")).toHaveText("TEST PROVIDER CREATION");
  await expect(frame.locator("#t")).toHaveAttribute("data-ok", "1"); // its script ran inside the sandbox

  await page.getByRole("button", { name: "CLEAR VIEW" }).click();
  await input.fill("research the state of vr");
  await input.press("Enter");
  await expect(page.getByText(/blocks, \d+ sources/)).toBeVisible({ timeout: 20_000 });
  await input.fill("present it");
  await input.press("Enter");
  await expect(page.getByTestId("report")).toBeVisible();
  await expect(page.getByTestId("report-block")).toHaveCount(3);
  await page.getByRole("button", { name: "WALK THROUGH" }).click();
  await expect(page.locator(".block.focused")).toHaveCount(1);

  // Calls go through Phone Link (SIMULATED in this test core: ATLAS_PHONE_SIM=1). An unknown number is checked and shown first.
  await input.fill("call 868 555 1234 and book a table for two");
  await input.press("Enter");
  const card = page.getByTestId("call-card");
  await expect(card).toBeVisible();
  await expect(card.getByTestId("call-number")).toHaveText("+1 868 555 1234");
  await expect(card.getByTestId("call-who")).toHaveText("Not in your contacts");
  await expect(card).toContainText("I can't talk on a Phone Link call");
  await expect(card).toContainText("SIMULATED PHONE LINK");
  await card.getByRole("button", { name: "CANCEL" }).click();

  // "call Mom": save her, recognise her, show the number, dial only on the press, follow the call, end it, repeat
  const saved = await page.request.post("/api/contacts", { data: { name: "Mom", number: "868 555 1234" }, headers: { "x-atlas-client": "1" } });
  expect((await saved.json()).number).toBe("+18685551234");
  await input.fill("call Mom");
  await input.press("Enter");
  await expect(card.getByTestId("call-who")).toHaveText("Mom");
  await expect(card.getByTestId("call-number")).toHaveText("+1 868 555 1234");
  for (let round = 0; round < 2; round++) {
    await card.getByTestId("place-call").click();
    await expect(card.getByTestId("call-state")).toContainText("Connected", { timeout: 10_000 });
    await card.getByTestId("end-call").click();
    await expect(card.getByTestId("call-state")).toContainText("You ended the call");
    if (round === 0) {
      await card.getByTestId("call-again").click();
      await expect(card.getByTestId("place-call")).toBeVisible();
    }
  }
  await page.screenshot({ path: "test-results/phone-call-ended.png" });
  const st = await (await page.request.get("/api/phone/status")).json();
  expect(st.simulated).toBe(true);
  expect(st.history.filter((h: { state: string }) => h.state === "ended")).toHaveLength(2);
  await card.getByRole("button", { name: "CLOSE" }).click();

  // Call assistant on the practice line: a spam caller gets screened out, then an urgent call is put through
  await page.getByTestId("open-callassist").click();
  await expect(page.getByTestId("callassist")).toBeVisible();
  await expect(page.getByTestId("call-costs")).toContainText("No phone number");
  await page.getByTestId("run-call-tests").click();
  await expect(page.getByTestId("call-tests-score")).toContainText("/20 PASSED", { timeout: 20_000 });
  await page.getByTestId("scenario-spam").click();
  await expect(page.getByTestId("caller-says")).toBeVisible({ timeout: 8000 }); // answered after a couple of rings
  await page.getByTestId("caller-says").fill("Hello, this is about your car's extended warranty");
  await page.getByTestId("caller-says").press("Enter");
  await expect(page.getByTestId("call-summary")).toContainText("Screened out a spam call", { timeout: 25_000 }); // hangs up once the goodbye was said
  await page.getByTestId("another-call").click();
  await page.getByTestId("scenario-urgent").click();
  await expect(page.getByTestId("caller-says")).toBeVisible({ timeout: 8000 });
  await page.getByTestId("caller-says").fill("It's Dana, grandma fell and she's at the hospital");
  await page.getByTestId("caller-says").press("Enter");
  await expect(page.getByTestId("call-urgency")).toHaveText("EMERGENCY");
  await page.getByTestId("toggle-call-transcript").click();
  await expect(page.getByTestId("call-transcript")).toContainText("grandma fell");
  await page.getByTestId("put-through").click();
  await expect(page.getByTestId("call-summary")).toContainText("URGENT");
  await page.keyboard.press("Escape");

  await page.reload();
  await expect(page.getByTestId("toggle-subtitles")).toHaveAttribute("aria-pressed", "true");
  await page.getByTestId("toggle-subtitles").click();
  await input.fill("what time is it");
  await input.press("Enter");
  await expect(page.getByTestId("voice-activity")).toBeVisible();

  await page.getByTestId("exit-live").click();
  await expect(page.getByTestId("enter-live")).toBeVisible();
});

// The NOW card: start and end a focus session from the screen, and run a saved routine with one press.
test("now card shows focus and routines live", async ({ page, request }) => {
  const H = { "x-atlas-client": "1" };
  await request.post("/api/routines", { headers: H, data: { name: "Good morning", steps: ["weather", "my plan for today"], at: "07:30" } });
  await page.goto("/");
  await page.getByTestId("enter-live").click();
  const card = page.getByTestId("now-card");
  await expect(card).toBeVisible();
  await card.getByTestId("focus-25").click();
  await expect(card.getByTestId("focus-live")).toContainText(/Focus.*do not disturb.*2[45]:\d\d/);
  expect((await (await request.get("/api/focus")).json()).focus.label).toBe("Focus");
  await card.getByRole("button", { name: "END" }).click();
  await expect(card.getByTestId("focus-25")).toBeVisible();
  expect((await (await request.get("/api/focus")).json()).focus).toBeNull();

  const runsBefore = (await (await request.get("/api/runs")).json()).length;
  await card.getByRole("button", { name: /GOOD MORNING · 07:30/ }).click();
  await expect.poll(async () => (await (await request.get("/api/runs")).json()).length).toBe(runsBefore + 1);
  const runs = await (await request.get("/api/runs")).json();
  expect(runs[0].objective).toContain('"Good morning" routine');
  await request.delete("/api/routines/Good%20morning", { headers: H });
});

// A real call ringing in Phone Link shows on the HUD; Atlas presses Answer only when you do.
test("incoming phone call card answers only on press", async ({ page }) => {
  let answered = 0;
  const ringing = { available: true, ringing: true, caller: "Mom", known: true, since: 1, log: [], error: "", call: null };
  await page.route("**/api/calls/incoming", (r) => r.fulfill({ json: answered ? { ...ringing, ringing: false, caller: "" } : ringing }));
  await page.route("**/api/calls/incoming/answer", (r) => {
    answered++;
    return r.fulfill({ json: { ...ringing, ringing: false, caller: "Mom", ok: true } });
  });
  await page.goto("/");
  await page.getByTestId("enter-live").click();
  const card = page.getByTestId("incoming-call");
  await expect(card).toContainText("Mom is calling");
  expect(answered).toBe(0);
  await card.getByRole("button", { name: "Answer" }).click();
  await expect.poll(() => answered).toBe(1);
  await expect(card).toBeHidden();
});

// Asked in the chat, the AI uses its phone_call tool: it only prepares the card, and the HUD shows it; nothing is dialled.
test("the AI opens the call card instead of saying it can't call", async ({ page, request }) => {
  test.setTimeout(60_000);
  await request.post("/api/contacts", { data: { name: "Auntie Bee", number: "868 555 4321" }, headers: { "x-atlas-client": "1" } });
  let dialled = 0;
  page.on("request", (r) => { if (/\/api\/(phone|calls)\/(dial|place|call)\b/.test(r.url())) dialled++; });
  await page.goto("/");
  const ask = page.getByPlaceholder("Ask me anything…");
  await ask.fill("ring Auntie Bee about Sunday lunch");
  await ask.press("Enter");
  const ready = page.getByTestId("call-ready");
  await expect(ready).toContainText("Auntie Bee", { timeout: 20_000 });
  await ready.getByRole("button", { name: "Open call card" }).click();
  const card = page.getByTestId("call-card");
  await expect(card).toBeVisible();
  await expect(card.getByTestId("call-who")).toHaveText("Auntie Bee");
  await expect(card.getByTestId("call-number")).toHaveText("+1 868 555 4321");
  expect(dialled).toBe(0);
});
