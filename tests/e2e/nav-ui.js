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

module.exports = { backToChat };
