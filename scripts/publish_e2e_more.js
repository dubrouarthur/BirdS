// Lot 2 of the « Publier » walk (scripts/publish_e2e.js loads this when present): a new version, « Gérer », a
// rollback through the signed card, « Retirer du web » behind its confirmation.
module.exports = async function more({ p, w, scheme, seed, shot, check }) {
  const reopen = async () => {
    await p.evaluate(async (project) => {
      const base = [...document.querySelectorAll("script[type=module]")].map((s) => s.src).find((s) => s.includes("/static/")).replace(/[^/]+$/, "");
      const st = await (await fetch("/api/code/project/state", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ project }) })).json();
      const lazy = await import(base + "lazy.js");
      // the canvas records a project's new head when a version is made (canvas-git.js): the same here
      const { state } = await import(base + "core.js");
      for (const a of Object.values(state.conv?.canvas?.list || {})) if (a.project?.id === project) a.project.head = st.head;
      await lazy.mods.canvas.openRepo(st, () => true);
    }, seed.project);
  };
  const publishCard = async () => {
    await p.locator(".pb-card").waitFor();
    await p.locator('[data-k="pub-go"]').click();
    await p.locator('[data-k="pub-open"]').waitFor({ timeout: 30000 });
  };
  // --- Bird moves ahead: the chip says so, one click goes to the card of the new version
  await p.evaluate(async (project) => (await fetch("/__fake/commit?project=" + project)).json(), seed.project);
  await reopen();
  const chip = p.locator('[data-k="publish"].is-behind');
  await chip.waitFor({ timeout: 8000 });
  check(/1 version/.test(await chip.getAttribute("aria-label")), "the chip counts what is not online");
  const narrow = await chip.evaluate((b) => getComputedStyle(b.querySelector(".cv-pubchip-n")).display !== "none");
  if (w <= 640) check(narrow, "a narrow row shows the glyph and the count, not a bare ring");
  check(await chip.evaluate((b) => !!b.querySelector("svg") && (b.querySelector(".cv-pubchip-n").textContent === "1")), "the chip carries an icon and the count");
  check(await p.locator(".cv-tabs").evaluate((r) => r.scrollWidth <= r.clientWidth + 1 && [...r.children].every((c) => c.getBoundingClientRect().height < 48)), "the tab row neither overflows nor wraps");
  await shot(p, "f5-puce-en-retard", w, scheme);
  // the « En ligne » card that follows the app's card in the chat (canvas.js canvasCard → publishStrip). This demo
  // has no model turn, so the real strip is attached to a stand-in card placed in the conversation column.
  await p.locator('[data-k="pub-close"]').click().catch(() => {});
  await p.evaluate(async (project) => {
    const base = [...document.querySelectorAll("script[type=module]")].map((s) => s.src).find((s) => s.includes("/static/")).replace(/[^/]+$/, "");
    const { state } = await import(base + "core.js");
    const a = Object.values(state.conv?.canvas?.list || {}).find((x) => x.project?.id === project);
    const m = await import(base + "canvas-publish-chip.js");
    const card = Object.assign(document.createElement("div"), { className: "cv-card cv-card-code", textContent: a.project.name });
    const host = Object.assign(document.createElement("div"), { id: "e2e-strip" });
    host.style.cssText = "position:fixed;left:16px;bottom:16px;z-index:9999;padding:12px;background:var(--bg, Canvas);inline-size:min(560px,calc(100vw - 32px));";
    host.append(card);
    document.body.append(host);
    m.publishStrip(a, () => ({}), card);
  }, seed.project);
  const strip = p.locator("#e2e-strip .cv-pubstrip");
  await strip.locator('[data-k="pubcard-new"]').waitFor({ timeout: 8000 });
  check(/invites-ines\.vercel\.app/.test(await strip.innerText()), "the chat card shows the address");
  check((await strip.locator("button, a.btn").count()) === 3, "three next steps: publish the new version, open, manage");
  await shot(p, "f5-carte-chat", w, scheme);
  await strip.locator('[data-k="pubcard-new"]').dispatchEvent("click");
  await p.locator(".pb-card").waitFor();
  await p.locator('[data-k="pub-close"]').click();
  await p.evaluate(() => document.getElementById("e2e-strip").remove());
  await chip.click();
  await p.locator(".pb-card").waitFor();
  check(/Version 2/.test(await p.locator(".pb-card").innerText()), "the card is for version 2");
  check((await p.locator(".pb-card").innerText()).includes("ines-martin"), "the card of a new version names the Vercel team");
  await shot(p, "f5-carte-nouvelle-version", w, scheme);
  // the dialog is closed while it publishes: the outcome is still said on the page, and the chip follows
  await p.locator('[data-k="pub-go"]').click();
  await p.locator('[data-k="pub-close"]').click();
  const toast = p.locator("#toasts");
  await toast.getByText(/invites-ines\.vercel\.app/).first().waitFor({ timeout: 30000 });
  await shot(p, "f5-fermee-pendant", w, scheme);
  const liveChip = p.locator('[data-k="publish"].is-live');
  await liveChip.waitFor({ timeout: 8000 });
  // --- « Gérer »: versions
  await liveChip.click();
  await p.locator(".pb-vers").waitFor();
  check((await p.locator(".pb-ver").count()) === 2, "two versions listed");
  check((await p.locator(".pb-ver.pb-now").getAttribute("data-n")) === "2", "version 2 is the one online");
  check(await p.evaluate(() => document.activeElement?.getAttribute("role") === "tab"), "focus lands on the tabs");
  await shot(p, "f7-gerer-versions", w, scheme);
  // --- back to version 1, through the same signed card
  await p.locator('[data-k="pub-m-back"]').click();
  await p.locator(".pb-card").waitFor();
  await shot(p, "f7-carte-retour", w, scheme);
  await publishCard();
  await p.locator('[data-k="pub-manage"]').click();
  await p.locator(".pb-vers").waitFor();
  check((await p.locator(".pb-ver").count()) === 3, "the rollback is a third publication");
  // --- Réglages: « Retirer du web » behind a confirmation
  await p.locator('[data-k="pub-tab-versions"]').press("ArrowRight");
  await p.locator('[data-k="pub-m-off-ask"]').waitFor();
  await shot(p, "f7-gerer-reglages", w, scheme);
  await p.locator('[data-k="pub-m-off-ask"]').click();
  check(await p.evaluate(() => document.activeElement?.dataset.k === "pub-m-off-no"), "the confirmation focuses « Annuler »");
  await shot(p, "f7-retirer", w, scheme);
  await p.locator('[data-k="pub-m-off-yes"]').click();
  await p.locator('[data-k="pub-m-again"]').waitFor({ timeout: 15000 });
  check(/Retirée|offline/i.test(await p.locator('[data-k="pub-m-state"]').innerText()), "the sheet says it is offline");
  check(await p.evaluate(() => document.activeElement?.dataset.k === "pub-m-again"), "after « Retirer », the focus is on « Remettre en ligne »");
  await shot(p, "f7-retiree", w, scheme);
  // --- « Déconnecter Vercel » from « Gérer »: the way back is offered right there
  await p.locator('[data-k="pub-tab-settings"]').click();
  await p.locator('[data-k="pub-m-dis-ask"]').click();
  await p.locator('[data-k="pub-m-dis-yes"]').click();
  await p.locator('[data-k="pub-m-reconnect"]').waitFor({ timeout: 15000 });
  check(await p.evaluate(() => document.activeElement?.dataset.k === "pub-m-reconnect"), "after « Déconnecter », the focus is on « Reconnecter Vercel »");
  check(!/depuis « Publier »|from “Publish”/.test(await p.locator(".pb-panel").innerText()), "no pointer to a button that is not there");
  await shot(p, "f7-deconnecte", w, scheme);
  await p.locator('[data-k="pub-m-reconnect"]').click();
  await p.locator('[data-k="pub-vercel"]').waitFor({ timeout: 8000 });
  await p.locator('[data-k="pub-close"]').click();
  await p.locator('[data-k="publish"].is-publish').waitFor({ timeout: 8000 });
  const back = await p.waitForFunction(() => document.activeElement?.dataset.k === "publish", null, { timeout: 3000 }).then(() => true, () => false);
  check(back, "closing the dialog gives the focus back to the chip");
};
