// Shared helpers of the canvas browser tests for its header: the version history (a button opening a list, newest
// first) and the themes (a button opening labelled choices; in place in the phone's ⋯ sheet). They replaced the native
// <select> and the four bare swatches in the canvas UX pass (docs/measures/canvas-ux-2026-12-02.md).

async function openSheet(page) {
  const more = page.locator('#canvas [data-k="more"]');
  if ((await more.isVisible()) && (await more.getAttribute("aria-expanded")) !== "true") await more.click();
}

/** How many versions the history holds. */
const versionCount = (page) => page.locator("#canvas .cv-versions .cv-ver").count();

/** Shows the version at chronological ``index`` (0 = v1), as the old <select> values did. */
async function pickVersion(page, index) {
  const btn = page.locator('#canvas [data-k="versions"]');
  if (!(await btn.isVisible())) await openSheet(page);
  await btn.click();
  const items = page.locator("#canvas .cv-versions .cv-ver");
  const n = await items.count();
  await items.nth(n - 1 - index).click();
  await page.waitForTimeout(400); // a code preview reloads its frame: let the new one take over
  await closeMenus(page); // the phone's sheet stays open after a pick: close it to see (and use) the version
}

/** The label of the version shown. */
const shownVersionLabel = (page) =>
  page.locator('#canvas .cv-versions .cv-ver[aria-checked="true"] .cv-ver-label').textContent();

/** Picks a theme by its name in the code (« forest », « warm »…). */
async function pickTheme(page, name) {
  const opt = page.locator(`#canvas [data-k="theme-${name}"]`);
  if (!(await opt.isVisible())) {
    const btn = page.locator('#canvas [data-k="themes"]');
    if (!(await btn.isVisible())) await openSheet(page);
    if (!(await opt.isVisible())) await btn.click();
  }
  await opt.click();
}

/** A phone: the sheet never opens by itself over the answer. The « prête · Ouvrir » toast opens it when the card is
 * off screen; when the card is on screen there is no toast (the card has its own « Ouvrir »). Returns which was used. */
async function openReady(page) {
  if (await page.locator("#canvas:not([hidden])").count()) return "open";
  await page.waitForTimeout(800); // the toast is decided a moment after the card is drawn
  const act = page.locator("#toasts .toast-action").last();
  if (await act.count()) {
    await act.click();
    return "toast";
  }
  // only the card of the answer just given (an ordinary answer leaves the panel closed)
  const card = page.locator(".turn-bird").last().locator('[data-act^="cv-open-"]');
  if (!(await card.count())) return "none";
  await card.last().click();
  return "card";
}

/** Closes the header's menus and the phone's ⋯ sheet, as Escape does (a theme tried keeps them open on purpose). */
async function closeMenus(page) {
  for (let i = 0; i < 3; i++) {
    const open = await page
      .locator("#canvas .cv-head.is-more, #canvas .cv-head .cv-pop:not([hidden]):not(.is-inline)")
      .count();
    if (!open) return;
    await page.keyboard.press("Escape");
    await page.waitForTimeout(100);
  }
}

/** Clicks the « Télécharger » format ``fmt`` (« pptx », « zip »…): a menu on a laptop, rows in place in the phone sheet. */
async function chooseDownload(page, fmt) {
  const item = page.locator(`#canvas [data-k="dl-${fmt}"]`);
  if (await item.isVisible()) return item.click();
  const btn = page.locator('#canvas [data-k="download"]');
  if (await btn.isVisible()) await btn.click();
  else await openSheet(page);
  await item.click();
}

module.exports = { chooseDownload, closeMenus, openReady, openSheet, pickTheme, pickVersion, shownVersionLabel, versionCount };
