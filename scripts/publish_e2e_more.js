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
  check(/1 (modification|change)/.test(await chip.getAttribute("aria-label")), "the chip counts what is not online");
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
  await shot(p, "f5-carte-nouvelle-version", w, scheme);
  await publishCard();
  // --- « Gérer »: versions
  await p.locator('[data-k="pub-manage"]').click();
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
  await shot(p, "f7-retiree", w, scheme);
  await p.locator('[data-k="pub-close"]').click();
  await p.locator('[data-k="publish"].is-publish').waitFor({ timeout: 8000 });
};
