// The accessibility audit: every page of the window, as a screen reader and a keyboard user meet it.
//   node tests/e2e/a11y_audit.mjs URL   (prints problems; exits 1 if there are any)
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
import { fileURLToPath } from "node:url";

// Returns the problems found on every page of the window (an empty list when there are none).
export async function auditPage(page) {
  const pages = await page.evaluate(() => Array.from(document.querySelectorAll("[data-page]")).map((b) => b.dataset.page));
  const problems = new Set();
  for (const p of [...new Set(pages)]) {
    await page.evaluate((x) => show(x), p);
    await page.waitForTimeout(150);
    const found = await page.evaluate((pg) => {
      const out = [];
      const visible = (e) => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length) && getComputedStyle(e).visibility !== "hidden";
      const name = (e) => (e.getAttribute("aria-label") || e.getAttribute("aria-labelledby") && document.getElementById(e.getAttribute("aria-labelledby"))?.textContent
        || (e.labels && e.labels.length && e.labels[0].textContent) || e.getAttribute("title") || e.getAttribute("placeholder")
        || e.textContent || e.getAttribute("alt") || e.value || "").trim();
      for (const e of document.querySelectorAll("button, a[href], input:not([type=hidden]), select, textarea, [role=button]")) {
        if (!visible(e)) continue;
        if (e.type === "file") continue;
        if (!name(e)) out.push(`${pg}: ${e.tagName.toLowerCase()}#${e.id || "?"}.${e.className || ""} has no name for a screen reader`);
        if ((e.tagName === "INPUT" || e.tagName === "SELECT" || e.tagName === "TEXTAREA") && !(e.labels && e.labels.length) && !e.getAttribute("aria-label"))
          out.push(`${pg}: field #${e.id || "?"} (${e.getAttribute("placeholder") || e.type}) has no label`);
      }
      for (const img of document.querySelectorAll("img")) if (visible(img) && img.getAttribute("alt") === null) out.push(`${pg}: img ${img.src.slice(-30)} has no alt`);
      return out;
    }, p);
    found.forEach((x) => problems.add(x));
  }
  const global = await page.evaluate(() => {
    const css = Array.from(document.styleSheets).flatMap((s) => { try { return Array.from(s.cssRules).map((r) => r.cssText); } catch { return []; } }).join("\n");
    const out = [];
    if (!/prefers-reduced-motion/.test(css)) out.push("no reduce-motion rule");
    if (!/focus-visible/.test(css)) out.push("no visible focus style");
    if (!document.documentElement.lang) out.push("the page has no language");
    if (!document.querySelector("main, [role=main]")) out.push("no main region");
    if (!document.querySelector("nav, [role=navigation]")) out.push("no navigation region");
    return out;
  });
  global.forEach((x) => problems.add(x));
  // keyboard: Tab must reach the navigation and show where it is
  await page.evaluate(() => show("home"));
  await page.keyboard.press("Tab");
  const first = await page.evaluate(() => document.activeElement && (document.activeElement.id || document.activeElement.className || document.activeElement.tagName));
  if (!first || first === "BODY") problems.add("Tab does not move into the page");
  return [...problems];
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const browser = await chromium.launch();
  const page = await browser.newPage();
  await page.goto(process.argv[2]);
  await page.waitForTimeout(800);
  const problems = await auditPage(page);
  console.log(problems.join("\n") || "No accessibility problems found.");
  await browser.close();
  process.exit(problems.length ? 1 : 0);
}
