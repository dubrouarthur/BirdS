// The diagram card (make_diagram) and the QR code card (make_qr) on a server. The demo runs the real tools (no model:
// a diagram comes from the user's steps or pasted Mermaid, laid out by the harness; a QR code is computed with segno):
// card shown with its title, the SVG built from the whitelisted nodes (role img, title, description), SVG and PNG
// downloads, source and licence, 2-3 asks; a diagram's direction change re-draws version 2 (continuity, earlier
// versions listed); a Wi-Fi password and an IBAN masked until revealed. 360 px and 1280 px, light and dark, no
// horizontal scroll, no third-party request, no CSP error. The near misses show no card.
//
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9484 &
//   BIRD_URL=http://127.0.0.1:9484/ SHOTS=/tmp/dgshots node scripts/diagram_qr_ui_smoke.js [case ...]
//
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const pw = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9484/";
const SHOTS = process.env.SHOTS || path.join(process.cwd(), "diagram-shots");
const TIMEOUT = Number(process.env.TURN_TIMEOUT || 60000);
const failures = [];

const FLOW = `Fais ce schéma :
\`\`\`mermaid
flowchart TD
  A[Candidature reçue] --> B{CV retenu ?}
  B -- oui --> C[Entretien RH]
  B -- non --> R[Réponse négative]
  C --> D[Entretien manager]
  D --> E{Avis favorable ?}
  E -- oui --> F[Offre envoyée]
  E -- non --> R
  F --> G([Intégration])
\`\`\``;
const SEQ = `Dessine ce diagramme de séquence :
\`\`\`mermaid
sequenceDiagram
  actor C as Client
  participant A as Application
  participant P as Paiement
  C->>A: Valide le panier
  A->>P: Demande d'autorisation
  alt Carte acceptée
    P-->>A: Autorisation
    A-->>C: Confirmation de commande
  else Refus
    P-->>A: Refus
    A-->>C: Proposer un autre moyen
  end
  Note over A,P: 3-D Secure si besoin
\`\`\``;
const GANTT = `Fais ce Gantt :
\`\`\`mermaid
gantt
  title Lancement du site
  dateFormat YYYY-MM-DD
  section Conception
    Cadrage           :done, a1, 2027-01-04, 5d
    Maquettes         :active, a2, after a1, 10d
  section Réalisation
    Développement     :crit, b1, after a2, 15d
    Recette           :b2, after b1, 5d
  section Lancement
    Mise en ligne     :milestone, after b2, 0d
\`\`\``;

const CASES = {
  flow: { ask: FLOW, card: "diagram", title: /schéma|logigramme|Candidature/i, next: /gauche à droite|horizontale/i },
  org: { ask: "fais l'organigramme : Direction -> Marketing, Direction -> Technique, Direction -> Finances", card: "diagram", title: /organigramme|Direction/i },
  seq: { ask: SEQ, card: "diagram", title: /séquence/i },
  gantt: { ask: GANTT, card: "diagram", title: /Lancement/i, next: /semaine/i },
  mind: { ask: "carte mentale du déménagement : cartons, adresse, électricité, internet, école", card: "diagram", title: /déménagement/i },
  "steps-en": { ask: "make a flowchart of the steps: order received, payment checked, parcel packed, parcel shipped", card: "diagram", title: /flowchart|order/i, lang: "en" },
  "qr-url": { ask: "crée un QR code vers https://bird.fr/menu", card: "qr", title: /bird\.fr/i },
  "qr-wifi": { ask: "fais un QR code wifi pour le réseau « Maison-5G », mot de passe Soleil2027!", card: "qr", title: /Maison-5G/i, secret: "Soleil2027!" },
  "qr-epc": { ask: "QR code de paiement de 120,50 € à Atelier Lune, IBAN FR76 3000 6000 0112 3456 7890 189, référence Facture 42", card: "qr", title: /Atelier Lune/i, secret: "FR76", next: /sans montant/i },
  "qr-vcard": { ask: "make a contact card QR code: Marie Curie, +33 6 12 34 56 78, marie@example.org", card: "qr", title: /Marie/i, lang: "en" },
  // near misses: how to make one in Word, a chart from figures, reading a QR code: no card of these kinds
  "no-howto": { ask: "comment faire un organigramme dans Word ?", none: "diagram" },
  "no-chart": { ask: "fais un diagramme en barres des ventes : janvier 120, février 135, mars 160", none: "diagram" },
  "no-read": { ask: "comment scanner un QR code avec mon téléphone ?", none: "qr" },
};

function check(cond, what) {
  if (cond) return console.log(`  ok    ${what}`);
  console.log(`  FAIL  ${what}`);
  failures.push(what);
}

async function open(browser, { width, scheme, lang }) {
  const ctx = await browser.newContext({
    viewport: { width, height: 1400 },
    colorScheme: scheme,
    locale: lang === "en" ? "en-GB" : "fr-FR",
    deviceScaleFactor: width < 500 ? 2 : 1,
    acceptDownloads: true,
  });
  const page = await ctx.newPage();
  page.errors = [];
  page.thirdParty = [];
  page.csp = [];
  page.on("pageerror", (e) => page.errors.push(String(e)));
  page.on("console", (m) => /Content Security Policy|Refused to/.test(m.text()) && page.csp.push(m.text()));
  page.on("request", (r) => {
    const u = new globalThis.URL(r.url());
    if (!["127.0.0.1", "localhost"].includes(u.hostname) && !u.protocol.startsWith("data") && u.protocol !== "blob:")
      page.thirdParty.push(r.url());
  });
  await page.goto(URL);
  await page.locator("#welcome-start").click({ timeout: 6000 }).catch(() => {});
  if (lang === "en")
    await page
      .evaluate(() => {
        const p = JSON.parse(localStorage.getItem("bird.prefs") || "{}");
        localStorage.setItem("bird.prefs", JSON.stringify({ ...p, lang: "en" }));
      })
      .then(() => page.reload())
      .then(() => page.locator("#welcome-start").click({ timeout: 3000 }).catch(() => {}));
  await page.waitForTimeout(300);
  return { ctx, page };
}

async function waitTurn(page) {
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: TIMEOUT });
  await page.waitForTimeout(600);
}

async function ask(page, text) {
  await page.fill("#composer-input", text);
  await page.press("#composer-input", "Enter");
  await waitTurn(page);
}

async function diagram(page, card, c, label, width, scheme) {
  const text = await card.innerText();
  check(c.title.test(text), `${label}: title`);
  check((await card.locator("svg.dg-svg[role=img]").count()) === 1, `${label}: SVG drawn`);
  check((await card.locator("svg.dg-svg title").count()) === 1, `${label}: svg title`);
  check((await card.locator('[data-act="dg-svg"]').count()) === 1, `${label}: SVG download`);
  check((await card.locator('[data-act="dg-png"]').count()) === 1, `${label}: PNG download`);
  check((await card.locator('[data-act="dg-copy"]').count()) === 1, `${label}: copy the Mermaid code`);
  check(/Mermaid/.test(text) && /Bird/.test(text), `${label}: source and syntax licence shown`);
  check((await card.locator("svg [style], svg image, svg foreignObject, svg script, svg a").count()) === 0,
    `${label}: no style attribute, image, foreignObject, script or link in the SVG`); // prettier-ignore
  // a diagram wider than the card scrolls from its left edge: nothing cut off on the left (review 10/12/2026)
  const fig = await card.locator(".dg-figure").boundingBox();
  const pic = await card.locator("svg.dg-svg").boundingBox();
  check(fig && pic && pic.x >= fig.x - 1, `${label}: the diagram starts inside its frame (${Math.round(pic?.x - fig?.x)} px)`);
  const chips = page.locator(".chips-row").last().locator(".mchip");
  check((await chips.count()) >= 2, `${label}: 2-3 next asks`);
  await card.scrollIntoViewIfNeeded();
  await page.screenshot({ path: path.join(SHOTS, `${label}.png`), fullPage: false });
  await card.screenshot({ path: path.join(SHOTS, `${label}-card.png`) });
  if (width === 1280 && scheme === "light") {
    const dl = page.waitForEvent("download", { timeout: 8000 }).catch(() => null);
    await card.locator('[data-act="dg-png"]').click();
    const got = await dl;
    check(got && /\.png$/.test(got.suggestedFilename()), `${label}: PNG downloaded (${got?.suggestedFilename()})`);
  }
  if (c.next && scheme === "light") {
    const chip = page.locator(".chips-row").last().locator(".mchip", { hasText: c.next });
    check((await chip.count()) === 1, `${label}: the change is offered as an ask`);
    if (await chip.count()) {
      const before = await page.locator(".widget-diagram").count();
      const firstSvg = await card.locator("svg.dg-svg").innerHTML();
      await chip.first().click();
      await waitTurn(page);
      check((await page.locator(".widget-diagram").count()) > before, `${label}: the ask re-draws the diagram`);
      const last = page.locator(".widget-diagram").last();
      check(/Version 2/.test(await last.innerText()), `${label}: the new version is numbered`);
      check((await last.locator("svg.dg-svg").innerHTML()) !== firstSvg, `${label}: the new version looks different`);
      check((await page.locator(".chips-row").last().locator(".mchip").count()) >= 2, `${label}: asks offered again`);
      await last.scrollIntoViewIfNeeded();
      await page.screenshot({ path: path.join(SHOTS, `${label}-next.png`), fullPage: false });
    }
  }
}

async function qr(page, card, c, label, width, scheme) {
  const text = await card.innerText();
  check(c.title.test(text), `${label}: title`);
  check((await card.locator("svg.qr-svg[role=img] path.qr-ink").count()) === 1, `${label}: the code drawn`);
  const ink = await card.locator("path.qr-ink").evaluate((p) => getComputedStyle(p).fill);
  check(/rgb\(0, 0, 0\)/.test(ink), `${label}: black modules in ${scheme} (${ink})`);
  check((await card.locator('[data-act="qr-svg"]').count()) === 1, `${label}: SVG download`);
  check((await card.locator('[data-act="qr-png"]').count()) === 1, `${label}: PNG download`);
  check(/segno/.test(text) && /BSD/.test(text), `${label}: source and licence shown`);
  if (c.secret) {
    check(!text.includes(c.secret) || c.secret === "FR76", `${label}: the secret is masked`);
    check(!/3456 7890/.test(text), `${label}: the IBAN middle is not shown`);
    const reveal = card.locator(".qr-reveal").first();
    check((await reveal.count()) === 1, `${label}: a reveal button`);
  }
  const box = await card.locator("svg.qr-svg").boundingBox();
  check(box && box.width >= 150 && Math.abs(box.width - box.height) < 1, `${label}: square code, ${Math.round(box?.width)} px`);
  check((await page.locator(".chips-row").last().locator(".mchip").count()) >= 2, `${label}: 2-3 next asks`);
  await card.scrollIntoViewIfNeeded();
  await page.screenshot({ path: path.join(SHOTS, `${label}.png`), fullPage: false });
  await card.screenshot({ path: path.join(SHOTS, `${label}-card.png`) });
  if (width === 1280 && scheme === "light") {
    const dl = page.waitForEvent("download", { timeout: 8000 }).catch(() => null);
    await card.locator('[data-act="qr-png"]').click();
    const got = await dl;
    check(got && /\.png$/.test(got.suggestedFilename()), `${label}: PNG downloaded (${got?.suggestedFilename()})`);
  }
  if (c.next && scheme === "light") {
    // the change of the code just made: the rest comes from the person's earlier message
    const chip = page.locator(".chips-row").last().locator(".mchip", { hasText: c.next });
    check((await chip.count()) === 1, `${label}: the change is offered as an ask`);
    if (await chip.count()) {
      const before = await page.locator(".widget-qr").count();
      await chip.first().click();
      await waitTurn(page);
      check((await page.locator(".widget-qr").count()) > before, `${label}: the ask makes a new code`);
      check(/laissé libre|left open/.test(await page.locator(".widget-qr").last().innerText()), `${label}: amount left open`);
      await page.locator(".widget-qr").last().scrollIntoViewIfNeeded();
      await page.screenshot({ path: path.join(SHOTS, `${label}-next.png`), fullPage: false });
    }
  }
}

async function run(browser, name, c, width, scheme) {
  const { ctx, page } = await open(browser, { width, scheme, lang: c.lang });
  const label = `${name}-${width}-${scheme}`;
  await ask(page, c.ask);
  if (c.none) {
    check((await page.locator(`.widget-${c.none}`).count()) === 0, `${label}: no ${c.none} card`);
    await page.screenshot({ path: path.join(SHOTS, `${label}.png`), fullPage: false });
  } else {
    const card = page.locator(`.widget-${c.card}`).last();
    const shown = (await card.count()) > 0 && (await card.isVisible());
    check(shown, `${label}: ${c.card} card shown`);
    if (shown) await (c.card === "qr" ? qr : diagram)(page, card, c, label, width, scheme);
    else await page.screenshot({ path: path.join(SHOTS, `${label}-missing.png`), fullPage: false });
  }
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  check(overflow <= 1, `${label}: no horizontal scroll (${overflow}px)`);
  check(page.thirdParty.length === 0, `${label}: no third-party request ${page.thirdParty.slice(0, 2).join(" ")}`);
  check(page.csp.length === 0, `${label}: no CSP error ${page.csp.slice(0, 1).join(" ")}`);
  check(page.errors.length === 0, `${label}: no page error ${page.errors.slice(0, 1).join(" ")}`);
  await ctx.close();
}

(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  const browser = await pw.chromium.launch();
  const names = process.argv.slice(2).length ? process.argv.slice(2) : Object.keys(CASES);
  const layouts = (process.env.LAYOUTS || "1280:light,360:dark,360:light,1280:dark")
    .split(",")
    .map((x) => x.split(":"))
    .map(([w, s]) => [Number(w), s]);
  for (const name of names) {
    console.log(name);
    for (const [width, scheme] of layouts) await run(browser, name, CASES[name], width, scheme);
  }
  await browser.close();
  console.log(failures.length ? `${failures.length} FAILED` : "all checks passed");
  process.exit(failures.length ? 1 : 0);
})();
