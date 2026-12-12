// Shared helper of the browser tests: leaving a page (Réglages, Empreinte, À propos, the folders) for the chat.
// On a phone, or a large screen with the sidebar closed, the top bar's back arrow does it. On a large screen with the
// sidebar open the arrow is hidden by design (app.css: « the back arrow only shows while it is closed », 3f96df9): the
// way out there is the browser's Back, which closes the page's layer (conversation.js), as a person would use it.

/** Back to the chat from the page on screen; resolves once the chat is shown again. */
async function backToChat(page) {
  if (await page.locator("#btn-back").isVisible()) await page.click("#btn-back");
  else await page.goBack();
  await page.waitForFunction(() => document.getElementById("view-chat")?.hidden === false, null, { timeout: 10000 });
}

/** An entry of the sidebar's profile menu (#nav-settings, #nav-footprint, #nav-about, #nav-account…):
 *  since UI/UX batch B they live in the menu the profile row opens, at the bottom of the sidebar (on a phone, in the
 *  drawer). Opens what is closed, as a person would, then clicks the entry. */
async function navTo(page, sel) {
  const item = page.locator(sel);
  if (!(await item.isVisible())) {
    if (!(await page.locator("#side-profile").isVisible()) && (await page.locator("#btn-menu").isVisible()))
      await page.click("#btn-menu");
    await page.locator("#side-profile").waitFor({ state: "visible", timeout: 5000 });
    if (!(await item.isVisible()) && await page.locator("#side-menu").isHidden()) await page.click("#side-profile");
  }
  await item.click();
}

/** Réglages is in sections (UI/UX batch B): on a phone the list of sections comes first, then one section as its own
 *  page. Opens the section that holds `sel` (a panel such as #settings-voice) when it is not on screen. */
async function settingsSection(page, sel) {
  await page.waitForSelector(".set-layout", { timeout: 10000 });
  const group = await page.evaluate((s) => {
    const el = document.querySelector(s);
    const sec = el?.closest("[data-set-group]");
    return sec && sec.hidden ? sec.dataset.setGroup : null;
  }, sel);
  if (!group) return;
  // on another section's page: « Toutes les sections » first, then the section
  if (await page.locator(".set-layout.is-sub").count()) await page.locator(".set-sec:not([hidden]) .set-back").click();
  await page.click(`.set-rail-item[data-set-section="${group}"]`);
}

module.exports = { backToChat, navTo, settingsSection };
