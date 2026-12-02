# Chat on phones: speed and accessibility (02/12/2026)

Audit of the chat on phones (iPhone 13, Pixel 7, 360 × 640), on a desktop (1440 × 900), light and dark, on the
scripted demo (`scripts/serve.py --demo`; no model runs, so no figure here is a live result). Every number below was
measured on the same fixed set before and after the change, with the same scripts:

- Pixel 7 emulation, CPU slowed 4×, Chromium (Playwright);
- « long chat »: one stored conversation of 160 turns (80 pairs: charts, code, sources, weather card, a document and
  a sheet in the canvas, a 15-row table and 50 lines of code);
- streaming: `BIRD_DEMO_DELAY=1` (43 deltas), the prompt « Écris une fonction Python qui calcule la médiane d'une
  liste »;
- « 4G »: 150 ms RTT, 1.6 Mb/s down, cache disabled.

## Numbers

| Measure | Before | After |
|---|---|---|
| Long tasks during one streamed reply, 160-turn chat (total) | 4 129 ms | 1 238 – 2 483 ms (3 runs) |
| Longest task in that reply (send / done) | 841 / 1 165 ms | 301 – 488 ms |
| DOM nodes after that reply (old tree detached and rebuilt) | 75 654 | ≈ 37 000 |
| Same reply in an empty chat (total long tasks) | 273 ms | 283 ms (unchanged) |
| Full redraws of the 160 turns after the first one, on opening | 2 | 0 |
| CLS on opening the long chat | 0.251 | 0.000 – 0.005 |
| Opening the long chat on 4G: total blocking time | 4 647 ms | 2 523 – 2 622 ms |
| … main thread busy until | 9 132 ms | 7 952 – 7 964 ms |
| … turns on screen (before: incomplete, drawn again twice until 9.1 s) | 5 222 ms | 6 180 – 6 245 ms (final) |
| Empty chat, cold, 4G: FCP / LCP | 1 880 / 2 536 ms | 1 928 / 2 552 ms |
| Empty chat: requests / bytes | 104 / 859 343 | 104 / 866 064 |
| Empty chat: composer ready / TBT | 3 921 / 164 ms | 3 936 / 111 ms |
| Dock height once a chat started, iPhone 13 | 134 px of 664 | 58 px |
| Dock height once a chat started, 360 × 640 | 153 px of 640 | 58 px |
| « Aller à la fin » | 32 × 32 px, end edge, on the brief's Copy | 36 px drawn, 44 px hit, centred |

Profile of the long-chat reply after the change: `scrollToEnd` 445 ms self (was 732), `overflowMark` 126 ms (was
365 ms, every code block of the chat measured on each token), `fillAssistant` for all 80 answers gone from the send
and done paths. What is left per token is style recalculation (≈ 20 – 35 ms a frame at 4×) over a 37 000-node page.

## What changed (perf)

- `turns.js renderConversation` keeps each turn's article while the data it was drawn from, its place and what it read
  (busy state, lazy modules) are unchanged; the DOM is reconciled, not replaced (a focused control stays focused).
  The busy state no longer forces a redraw: « Modifier » on a question is hidden by `#conversation.is-busy`.
- The lazy modules arriving redraw only the turns drawn without them.
- Boot waits up to 1.2 s for the lazy modules when the stored chat has cards, charts or a deliverable (local data):
  no second and third drawing, no 0.25 layout shift.
- Past turns: `content-visibility: auto` (the last two stay in layout); the question's place is measured once per
  answer, the scroll follow runs at about 10 Hz; code-block overflow hints are measured in the touched turns only.

## Tried and dropped

- Preloading the two brand faces (`<link rel=preload as=font>`): FCP 1 880 → 2 108 ms and LCP 2 536 → 3 936 ms on
  the same 4G profile (they compete with the style sheet and the first modules; the headline then waits for the
  strings). Not shipped; `tests/test_chat_mobile_audit.py` keeps it off.
- Splitting the 350 KB first-screen CSS and moving agents/research/footprint/… behind `import()`: not done in this
  pass (large, cross-cutting); done in the next one (« The empty chat loads like ChatGPT », below).

## Accessibility and phone fixes (checked in tests/e2e/chat_mobile_audit.spec.js)

Closing the canvas gives the focus back to the card's Open button (Enter, Escape, close button); body text in `rem`
(text-only zoom reaches the message box and the questions); a 300 – 400 % zoom keeps the header (the header gives
way only while the soft keyboard is open, `html.kb-open`); the empty chat's h1 says « Nouvelle conversation » for
screen readers; the tab names Réglages / Empreinte / Studio; canvas block tools quieter in colour (4.5:1), not in
opacity; keyboard ring on the message box (`html.kb-nav`); Stop keeps Send's circle; the window can no longer scroll
(`html` hidden, `body` clip, the sr-only « Vous » inside its turn); landscape insets (`--safe-l`, `--safe-t`); 44 px
targets for « + Outils » rows, card source links and the canvas block tools on touch screens; the welcome sheet
opens without a ring and holds at 360 × 640; the deck card counts the cover like the sheet and the .pptx (« 7
diapositives », « 2 / 7 »); the Research starter offers a recorded request in the demo
(`tests/test_demo_starters.py` runs every starter on DemoBackend).

## The empty chat loads like ChatGPT (findings 11 and 12, 02/12/2026)

Same profile as above (Pixel 7 emulation, CPU 4×, 150 ms / 1.6 Mb/s, cache off, scripted demo, the welcome already
seen), three runs each, the same script on the code before (commit 25f25c0) and after. « Composer ready »: the
starters drawn and the message box usable. TBT: long tasks after FCP, in the first 9 s (14 s for the long chat).
Long chat: one stored conversation of 160 turns (a deck and a sheet in the canvas, a chart, a map, code, the weather
card, the morning brief, repeated), the time until its 80 answers are drawn.

| Measure | Before | After |
|---|---|---|
| Empty chat: FCP | 1 928 – 2 000 ms | 680 – 712 ms |
| Empty chat: LCP | 2 568 – 2 712 ms | 1 412 – 1 428 ms |
| Empty chat: composer ready | 3 978 – 4 071 ms | 2 714 – 2 744 ms |
| Empty chat: TBT (9 s) | 72 – 185 ms | 42 – 102 ms |
| Empty chat: CLS (the starters rising, unchanged) | 0.103 | 0.099 |
| Requests / bytes on the wire until the composer is ready | 68 / 602 539 | 49 / 361 292 |
| … of which render-blocking CSS (gzip) | 73 186 (358 KB raw) | 12 814 (58 KB raw) |
| … modules before the composer (gzip) | 63 / 396 260 | 42 / 225 559 |
| Everything after 9 s (idle loads included) | 104 / 866 643 | 105 / 882 996 |
| Long chat (160 turns): FCP | 1 940 – 2 040 ms | 732 – 768 ms |
| … 80 answers drawn | 6 056 – 6 190 ms | 5 092 – 5 137 ms |
| … TBT (14 s) / CLS | 2 372 – 2 716 ms / 0.24 | 1 473 – 1 510 ms / 0.135 |
| … what shows meanwhile | the empty chat's hero, then the turns | the header and the composer, then the turns |

What changed:

- **CSS.** The page blocks on `first-screen.css` only: the 447 rules (of 3 051) that the empty chat, its composer,
  the sidebar with conversations, the welcome and the menus (« + Outils », « / », model, photo, a row's « ⋯ »)
  use, at 360, 412, 768, 1024 and 1440 px, copied rule for rule from the sheets in their order
  (`scripts/first_screen_css.mjs`; a rule's @media is not looked at, so dark mode, landscape and the keyboard come
  with their elements). The whole sheets (`all.css`, the bundle as before) are inserted right after it once the page
  is drawn, and the first-screen sheet goes: since it is a copy of what all.css holds, in the same order, nothing
  moves. Checked: `first_screen_css.mjs --check` holds all.css, takes every computed style of every element (360,
  412, 1440 px; light and dark; empty chat, sidebar, a row's menu, « + Outils », typing), lets all.css in and
  compares: no change. `tests/js/first_screen_css.test.mjs` fails when a copied rule was edited in its sheet.
- **JS.** `turns.js`, `views.js`, `agents.js`, `plan.js`, `modules.js`, `research.js`, `followups.js`,
  `richcode.js` and `delight.js` (with Markdown, previews, footprint, answers, API keys, backup…) leave the first
  screen: app.js imports them with `import()` (`engine()`) when the page is idle, at the first touch, key or focus,
  and at once when a stored conversation, a page link (#reglages) or the welcome needs them; their whole graph is
  fetched in one go (`<meta name="bird-engine">` → modulepreload). A message sent before they are here waits for
  them and goes once; their arrival draws what is open. The canvas modules (lazy.js) now load after them, and only
  when the conversation shown has nothing for the canvas.
- **No hero before a stored conversation.** theme.js marks the page before the first paint when the stored
  conversation has turns; the empty chat's hero stays hidden until they are drawn (it showed for 4 s before).

Tried and kept off: font preload (see above). Not done: splitting `i18n.js` by language (43 kB gzip of the
225 kB left; the strings are read synchronously everywhere) and the Studio chip's data (14 kB gzip).
Checked by hand at 360 and 1440 px, light and dark (screenshots): a deck in the canvas, a chart, a map, the morning
brief, code, a sheet, the weather card, Réglages, Empreinte, Studio, the welcome, a cold #reglages, the long chat
restored; no console error, no third-party request. `tests/e2e/chat_mobile_audit.spec.js lateModules` covers the
late modules (a message sent before them goes once, no hero before stored turns, a cold #reglages is drawn).

Review of the same day (fixed, each with a check in `lateModules` that fails on the first version):

- **The hosted model's own first screens.** Before the opening (until 14/12), a paused model puts the launch card in
  the empty chat, before any touch, so before all.css: its rules were not in `first-screen.css` (the generator only
  looked at the demo), and the card showed unstyled (a 300 px bird, the countdown as a column) until all.css came.
  The generator now also looks at the paused model before the opening, paused, waking and Bird local
  (`HEALTH` in `scripts/first_screen_css.mjs`, /api/health rewritten): 481 rules, 62 kB (13.8 kB gzip), and
  `--check` compares those states too.
- **Bird local's tile** in the starters was wiped when views.js drew them after the first screen: views.js keeps it.
- **A cold `#reglages-modele`** opened at the top of Réglages: the scroll to the model's section waits for the page.
  `#reglages-api` waits for it too (its 3 s of retries could run out before views.js on a slow line).
- **A message changed before turns.js came** (Enter, then the text edited and Enter again): the first text went and
  the box, with the newer text, was emptied. The box as it reads when they come goes now, once.
- **all.css failing to load** let the conversation be drawn without its styles: it fails the late modules now (the
  « Recharger » toast; the message stays in the box).
