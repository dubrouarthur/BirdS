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
  pass (large, cross-cutting); the numbers above are unchanged for the empty chat. Next step: measure the split
  with the same `cold.js` profile.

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
