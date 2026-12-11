# Bird chat vs Qwen Chat (Qwen Studio): gap analysis and plan — 11/12/2026

Inputs: `qwenchat.md` (Qwen study), `bird-chat.md` (Bird study, 206 screenshots in `bird-shots/`), `CLAUDE.md`,
`docs/ROADMAP.md`, and a read-only look at the code to name files. Nothing was changed in `/home/user/BirdS`.

## 0. How far this comparison can be trusted

- **(révisé passe 3)** Third pass, 11/12: with the `*.alicdn.com` hosts allowed, Qwen Chat's home now renders with its
  styles at 1440 and 390, light and dark, and every menu a visitor can open was opened and measured
  (`qwen-shots3/`, 79 screenshots; `qwenchat.md`, section "VU avec styles le 11/12"). In the matrix and packages
  this is first-hand: **SAW-Q** (seen and measured in the real page). Still not seen: a conversation. A visitor's
  Enter opens a sign-in wall and no chat request leaves the browser, because the guest session is asked of
  `auth.qwen.ai`, which the proxy refuses. So streaming, the thinking pill in motion, stop / regenerate / edit and
  the preview pane are known only from Qwen's served CSS and strings (**CSS-Q**, exact values, not watched working)
  and from older marketing illustrations. Zero prompts were sent.
- **(révisé après vue)** Second pass, 11/12: `qwen.ai` and `chat.qwen.ai` now answer, but the app's JS and CSS come from
  `assets.alicdn.com` / `g.alicdn.com`, still refused. Result: `qwen.ai/qwenchat` and `qwen.ai/home` are blank; of
  `chat.qwen.ai` only the server-rendered home skeleton shows, unstyled (`qwen-shots/01-chat-1440-light`,
  `01-chat-390-light`, `02-chat-*-dark`). No menu opens, no prompt could be sent. What is new and solid is what
  Qwen's own server sends a visitor: the home DOM, the model list, and `/api/config` (modes, limits, rights). In
  the matrix this is marked **V** (served by Qwen, read 11/12). The look, the streaming, the thinking display, the
  preview pane, sources and deep research are still unseen. Details: `qwenchat.md`, section "VU le 11/12".
- **Nobody saw Qwen Chat working.** At the first pass the session proxy refused `qwen.ai` and `chat.qwen.ai`. Every Qwen entry below is
  **P** (official QwenLM README, read in full) or **S** (a search-result summary of a page that could not be opened,
  unverified) or **?** (no source). There is no Qwen screenshot. The owner asked to "look closely at how it works":
  that part is not done and cannot be done from this session until the hosts are allowed (see "Owner list").
- Bird entries are **SAW** (in the browser, screenshot named) or **CODE** (read, not exercised). Bird was run without
  account, sharing store, Runner or reachable web search, so several Bird features are "exists, not seen working".
- Consequence: the defects of Bird (section 2) are solid; the matrix (section 1) is solid on Bird's side and soft on
  Qwen's. The plan is ordered so that the first packages do not depend on any Qwen detail.

## 1. Feature matrix

Verdict: **gap** = Qwen has it, Bird does not or not working; **parity**; **ahead** = Bird has more; **unknown** =
Bird has it, Qwen side not found.

| Area | Qwen Chat / Studio | Bird today | Verdict |
| --- | --- | --- | --- |
| Answer streamed as written | ? (assumed standard; no source) | Thinking levels above Rapide: draft flashes in "Réflexion…", 20–40 s of a timer, answer lands whole (SAW `72-live-regen-t20s`) | **gap** (against any current chat) |
| Answer correctness after thinking | ? | Right draft 13 h 32, published 13 h 52 (SAW `107-live-thinking-open-1440-light`) | **gap**, worst defect |
| Thinking control | "Auto" selector in the desktop composer with **3 choices: Auto, Thinking, Fast** (SAW-Q `10-light-1440-auto-open`; **révisé passe 3**: the served attribute `data-modes="7"` does not match what the menu offers a visitor), on phone a "Thinking · Auto" row inside the "+" sheet, not in the composer (SAW-Q); model decides by default (`auto_thinking`) (V); thinking shown as a **summary** and **skippable** (`thinking_format: summary`, `think_skip`) (V) | Auto + 5 levels in composer and settings, reasoning kept in history (SAW `06-thinking-menu`) | parity on control; **gap**: no "skip thinking", and Bird's pane shows the draft, not a summary **(révisé après vue)** |
| Composer entry point | Exactly four things: "+" (modes and files), field "Ask Qwen", "Auto", "Voice mode"; no paperclip, no mic, no chips, no send button while empty; home = one sentence + composer; model name in the header next to "New chat" (V, `01-chat-1440-light`) **(révisé après vue)** | Desktop: paperclip, "+ Outils", repo, level, model, plus a duplicate "Plus d'outils" chip; phone: one "+" sheet (SAW `02-home-1440-light`, `03-tools-menu-390-light`) | **gap** on desktop simplicity |
| Tools chosen by the model | `auto_search` and `auto_thinking` true on both models; built-in tools image-generation, code-interpreter, amap, fire-crawl (V) **(révisé après vue)** | Model chose search live (SAW `75-live-search`); router + function calling (CODE) | parity in design |
| Web search with sources | Domain chips, optional audit drawer (S) | Keyless default = Wikipedia only; live run ended in the outage card; no real result list seen | **gap** until a real provider is set and seen |
| Deep research | Clarify → research → report in side pane → "Create" web page or two-host podcast (S) | `research.py`, `research.js` (board, claims, report) (CODE); demo shows a body of "…" (SAW `47-demo-deep-done`) | **gap** (not proven end to end) |
| Web Dev / artifacts | Prompt → HTML/JS/React, preview beside code (S); versions/share/deploy ? | Canvas: Aperçu / Code / Projet, versions, device widths, console, .zip, GitHub publish, slides + .pptx, docs, sheets (SAW `74-live-code-clicked`, `50-demo-slides-canvas`) | **ahead** on surface; **gap** on wait (30 s of a status line) and wording |
| Code interpreter | Docker interpreter, model-chosen (P for Qwen-Agent, S for chat) | Off without a Runner (SAW Réglages › Outils) | **gap** on this deployment |
| Image generation / editing | In chat, aspect ratio, editing (P) | None. Free-licence photo search with credits, SVG drawing, charts, maps (SAW `48-demo-images`) | **gap** |
| Video generation | ~5 s clips (S) | None | gap, **not recommended to copy** (section 4) |
| Voice | Dictation, real-time voice/video call (P) | Read-aloud with an on-device voice only; no mic | **gap** |
| Attachments | 5 images × 20 MB, 5 documents × 20 MB, 1 video (2 GB, 1 h), 1 audio (2 GB, 3 h); whole screen is a drop zone; accepted types depend on the mode (V, `/api/config`) | 3 images, 2 MB per PDF/Office file, no audio/video; clear chips and refusals (SAW `31-demo-attach-chip`, `110-demo-image-chip`) | **gap, now measured**: 10× on document size, 5 vs 3 images **(révisé après vue)** |
| Stop / regenerate / edit / branch | ? | Stop + Continuer, regenerate with pager, 5 redo intents, inline edit, branch, queue (SAW `71`, `25`, `26`, `90`, `29`) | unknown; Bird is complete here |
| History | Synced across devices (S); temporary chat (strings served, not seen; **révisé passe 3**: the phone header icon is "New Chat", not temporary chat); share links `/s/…` (V); search/pin ? **(révisé après vue)** | Search, rename, pin, archive, export, projects, import from ChatGPT/Claude, temporary chat (SAW); sync and share need an account/store (CODE) | unknown; Bird complete locally |
| Memory | Chat Memory, user-controlled (S) | `recall` tools off without `BIRD_PERSONALIZE` + account; no screen listing memories | **gap** on this configuration |
| Projects / knowledge | Projects on, capped at 10 projects and 5 files each (V) **(révisé après vue)** | Projects (instructions + files), knowledge bases, custom instructions, Studio agents/skills (SAW `115`, `116`) | **ahead** |
| MCP | Web chat has an `mcp` mode with four built-in tools (V); user-added servers on the web ? | `connect_mcp` in chat, Studio MCP servers (CODE; add + call not seen) | ahead on paper (user servers), unproven **(révisé après vue)** |
| Model choice | Header menu, **two** models for a visitor, each with a one-line description (V) | List shown, rows disabled (SAW `05-model-picker`) | **gap** (a list one cannot use) **(révisé après vue)** |
| Use without an account | Guest chat enabled, both models open to visitors; heavier modes (deep research, slides, video, mcp, agent) on another tier, meaning unverified (V) | Chat usable without account (SAW) | parity **(révisé après vue)** |
| Modes offered | 13 chat types: text, search, deep research, web dev, artifacts, slides, image, image edit, video, **learn**, **translate**, **travel**, visual Q&A; plus an agent mode; one mode at a time, thinking on top (V) | Search, deep research, page, slides, document, sheet, code, maps, charts (SAW) | **gap**: no "learn" (guided study) mode, no image/video; translate and travel to check against Bird's modules **(révisé après vue)** |
| Read aloud / edit message | `tts` and `edit` rights on (V) | Both present (SAW) | parity **(révisé après vue)** |
| Phone layout | A separate tree: model sheet, new-chat icon, "Log in"; composer pinned at the bottom with "+", field, one action button; "+" and model open as bottom sheets (SAW-Q `40-light-390-home`, `40-light-390-plus`, `40-light-390-model`; **révisé passe 3**) | One "+" sheet; top bar truncates "≈…" (SAW `80-live-restored-390-dark`) | **gap** on phone chrome (WP3) **(révisé après vue)** |
| Third parties called by the browser | 5 hosts at first load (CDN, two trackers, captcha) (V) | None (strict CSP) | **ahead** **(révisé après vue)** |
| Apps | Web, iOS, Android, macOS, Windows (S) | Web + PWA manifest, Bird local, secure mode | gap on native apps, out of scope here |
| Transparency | Sources reported empty in one test (S) | Per-answer energy receipt, verification card, "rien n'a été inventé" outage card (SAW) | **ahead** |
| Error states | ? | Error card, retry, switch to Bird local (SAW `92-err-msg1`) | unknown; Bird good, 8.7 s too slow to appear |

**(révisé après vue)** What the served data adds to the summary: Qwen's first screen is four controls and one sentence; its
attachment limits are 10× Bird's; its thinking is a skippable summary; it has a "learn" mode Bird lacks. None of
this changes the first finding below.

Summary: Bird already has more chat surface than what the sources attribute to Qwen. What keeps it below "Qwen
level" is not missing menus. It is (a) the answer path: slow to appear, not streamed, sometimes wrong; (b) four
capabilities that are off or absent on the deployment: real web search, code execution, image generation, voice;
(c) clutter and small visible bugs.

## 2. Defects seen in Bird's chat, ranked by harm to the person

| # | Defect | Harm | Evidence | Package |
| --- | --- | --- | --- | --- |
| D1 | Published answer wrong (13 h 52) although the draft in the thinking pane is right (13 h 32) | The person acts on a wrong figure | `107-live-thinking-open-1440-light` | WP1, WP2 |
| D2 | Verification card flags the wrong figure "non vérifié" and nothing is recomputed | Bird knows and lets it through | `108-live-verif-open-1440-light` | WP2 |
| D3 | Answer not streamed: 20–40 s of "Réflexion…" then the whole text; 30 s of a status line for a 31-line page | The product feels stalled; people leave | `72-live-regen-t20s`, `74-live-code-t20s` | WP1, WP9 |
| D4 | Web search unusable by default (Wikipedia only; unreachable here) | No fresh facts, answers from memory | `75-live-search-done-1440-light` | WP6 |
| D5 | 8 000–17 800 tokens read for a one-line question | Latency and energy on every turn | receipts in `bird-chat.md` | WP5 |
| D6 | Thinking pane shows the draft answer glued to the reasoning ("13 h 32.Il arrive") | Misleading, looks broken | `107-…` | WP1, WP4 |
| D7 | Code turn answer reads like a log ("Outil · Outil", "Projet créé : 1 fichier, 30 lignes…", "Non vérifié… Bird Runner n'est pas configuré") | Internal vocabulary, self-deprecating | `74-live-code-clicked-1440-light` | WP4, WP9 |
| D8 | Number-check card + 3 chips under plain arithmetic | Noise, doubt cast on a correct sum | `70-live-think-open-1440-light` | WP2 |
| D9 | Literal `null` above the queue; literal `false` in Réglages › Modèle | Visible bugs | `29-demo-queue-1440-light`, `16-settings-modele-1440-light` | WP3 |
| D10 | Model list not selectable | A menu that does nothing | `05-model-picker-1440-light` | WP12 |
| D11 | Top bar truncates with sidebar + canvas ("Livr… 1", "Empr…"); "≈…" on phone | Unreadable chrome | `58-demo-conv-menu-1440-light`, `80-live-restored-390-dark` | WP3 |
| D12 | Canvas stays open over Studio and other pages | Wrong panel on the wrong page | `65-demo-page-studio-1440-light` | WP3 |
| D13 | Error card only after 8.7 s; message accepted while the banner says maintenance | Wasted wait | `92-err-msg1-1440-light` | WP3 |
| D14 | Mobile: canvas header against the top edge, "HTML" tag cut, jump-to-end over the actions row, third photo cut | Rough on phone | `sheet-m3`, `sheet-m4` | WP3 |
| D15 | Deep-research demo body is "…" | The demo of a headline feature is empty | `47-demo-deep-done-1440-light` | WP8 |
| D16 | Home: title and composer 300 px apart, duplicate "Plus d'outils" chip, fifth chip changes between loads, tools menu covers the title | Less clear than it should be | `02-home-1440-light`, `03-tools-menu-1440-light` | WP7 |
| D17 | Ctrl+B did not fold the sidebar (one test, focus in the message area); refused-file toast stayed across steps | Minor | `109-…`, `115-…` | WP3 |
| D18 | "#" and "@" open nothing | Dead affordance (only if advertised) | `103-live-trigger-*` | WP13 |

Likely single cause of D1, D3 and D6 (to verify first, it is cheap): Bird 35B is on `route="auto"`
(`birds/harness/models.py:312`), which means `/v1/completions` for a turn without images. Commit `5410cf7` (today)
measured on Bird 35B Fast that on this route the server does not print `</think>`, so the whole generation, answer
included, is read as reasoning and thrown away for a second, weaker generation; it moved only **35B Fast** to
`route="chat"`. The live study ran on **Bird 35B** and shows exactly that signature: the answer glued to the reasoning
with no separator, then a long silence, then a different (wrong) answer. `BIRD_MODEL_35B_ROUTE=chat` can test it
without a code change. This is a hypothesis until measured.

## 3. Work packages, by value

Rules for all packages (from `CLAUDE.md`): tests `pytest -q`, `ruff check birds tests scripts`,
`scripts/trigger_bench.py` must not regress; every prompt, routing or model change measured before/after on a fixed
set with the numbers written in the matching `docs/*.md`; screenshots at 1440 and 390 px, light and dark, looked at
before delivery; FR first with EN parity (`*-i18n.js`); nothing loaded from a third party by the browser.

**Hub files.** `static/app.js`, `static/turns.js`, `static/app.css`, `static/index.html`, `web/backends.py`,
`web/server.py`, `harness/agent.py` are touched by almost everything. Each has ONE owning package below. Any other
package puts its code in its own module and gives the owner a hook of a few lines, or waits for the owner to merge.
**Busy now** (modified in the working tree by other agents): `birds/canvas/work.py`, `birds/harness/coerce.py`,
`birds/web/canvas_web.py`, `birds/web/canvas_work.py`, `birds/web/codegit_tools.py`, `deploy/runner/*`,
`tests/test_code_turns.py`, `tests/test_work_*.py`. WP9 and WP10 start only after that work lands.

Parallel set A (disjoint, can start now): WP1, WP2, WP3, WP5, WP6, WP7, WP11 **(révisé après vue)** (WP11 moved up: the gap is
now a measured 10×, and its files are its own). Set B after A: WP4 (needs WP1's event shape), WP8, WP12, WP13. Set C after the canvas agents and owner services: WP9, WP10, WP14, WP15.

### WP1 — The answer route on Bird 35B: right text, streamed (D1, D3, D6)
- Goal: one generation per turn whose answer reaches the page as it is written.
- Files (owner of `harness/agent.py`): `birds/harness/models.py`, `birds/harness/agent.py` (`AnswerStream`, :1373),
  `birds/harness/llm.py`, `tests/test_rendered_route.py`, new `tests/test_answer_stream_35b.py`,
  `scripts/think_tokens_probe.py`, `docs/MODELS.md`, `docs/HARNESS.md`.
- Behaviour: (1) probe Bird 35B on both routes with the same 10 prompts: is `</think>` printed, how many generations
  per turn, was a generation discarded. (2) If confirmed, Bird 35B goes to the chat route like 35B Fast; if the raw
  route must stay, `AnswerStream` detects the reasoning end another way and the first generation's answer is kept.
  (3) A generation whose "reasoning" contains a finished answer is never silently replaced by a second one.
  (4) First answer text within 2 s of the end of thinking; no silent gap above 3 s without a visible state.
- Tests / measures: before/after table on the 6 live turns of `bird-chat.md` (first answer text, total, tokens,
  number of generations) plus the train question 10 times (correct answers /10); unit tests on the stream with and
  without the closing tag; screenshots of the train turn at 2 s, 6 s, done (1440 light, 390 dark).
- Owner: live endpoint available for about 40 turns; say which engine serves Bird 35B.
- Not to copy: nothing from Qwen here. Do not show raw reasoning by default if it is a draft; that is WP4.

### WP2 — Checks that correct instead of flagging (D1, D2, D8)
- Goal: a figure Bird can recompute is recomputed before the answer is published; the card appears only when it
  tells the person something.
- Files: `birds/harness/selfcheck.py`, `birds/harness/figures.py`, `birds/harness/turnchecks.py`,
  `birds/web/answer_checks.py`, `birds/web/static/figures.js`, `figures-data.js`, `answers.js`, `answers-i18n.js`,
  `tests/test_figures.py`, new `tests/test_selfcheck_recompute.py`, `scripts/figures_eval.py`.
- Behaviour: figures derived from the person's own numbers (sums, durations, percentages) are checked by the harness
  calculator (`calc.py`, `datecalc.py`, read only); a mismatch triggers one revision before publication (the model
  rewrites with the computed value), never a published wrong figure with an amber card. No card and no chips when
  every figure is given by the person or recomputed. Chips "Sourcer / Recalculer / Sans eux" only when at least one
  external, unsourced figure remains.
- Tests / measures: fixed set of 30 arithmetic and date questions, before/after: wrong published figures, cards
  shown, added latency. Screenshots: train question (no card), a turn with a real unsourced figure (card).
- Owner: nothing. Depends on WP1 only for the live numbers, not for the code.
- Not to copy: Qwen's citation dressing criticised as "trust theater" (S). Bird's card must prove something or stay out.

### WP3 — Visible bugs and chrome (D9, D11, D12, D13, D14, D17)
- Goal: no stray text, a top bar that never truncates into nonsense, panels that belong to their page.
- Files (owner of `static/app.js` and `static/app.css`): `birds/web/static/chatux.js` (:162 `sent` null passed to
  `replaceChildren`), `connectors.js` (:345 `rows.length > 0 && …`), `app.js` (view switch closes the canvas,
  Ctrl+B at :5637 and the `typing` guard at :5614, refuse send while maintenance), `app.css` (top bar priorities),
  `canvas.css` (phone header, tag), `chatux.css`, `errors.js`, `tests/e2e/chat_ux.spec.js`,
  `tests/e2e/chat_mobile_audit.spec.js`, new `tests/e2e/chrome_regress.spec.js`.
- Behaviour: top bar at 1440 with sidebar + canvas: title ellipsis first, then chips collapse to icon + number
  with a tooltip, never "Livr…" or "≈…"; canvas closes (state kept) when leaving the chat view and returns with it;
  dead endpoint: error card within 3 s when the health check already failed, composer shows the maintenance state
  before send; phone: safe-area padding on the canvas header, jump-to-end above the actions row; toast leaves after 6 s.
- Tests: an e2e test that fails on any text node equal to `null`, `false`, `undefined` across home, chat, queue,
  settings, studio; screenshots of the 8 states above at both widths.
- Owner: nothing. Not to copy: nothing.

### WP4 — The turn as the person reads it (D6, D7) — after WP1
- Goal: thinking shown as a calm, growing summary; tool steps and code turns written in plain product language.
- Files (owner of `static/turns.js`): `birds/web/static/turns.js` (`reasoningSection` :2433, trace labels),
  `reflexion.css`, `conversation.css`, `trace-data.js`, `i18n.js` (trace strings), `tests/e2e/thinking.spec.js`,
  `thinking_35b.spec.js`, `tests/test_thinking_trace.py`.
- Behaviour: while thinking, one line of state with the level and elapsed time, and a growing text when opened
  (not one line replacing another); a draft answer is never displayed as reasoning; header "Outil · Outil" becomes the
  named steps ("A créé la page · 30 s"); the wording of a code turn's summary is requested from WP9 (file busy).
- **(révisé après vue)** Added from Qwen (`thinking_format: summary`, `think_skip`): the pane shows a summary of the reasoning,
  and a "Passer la réflexion" button is shown while Bird thinks; pressing it ends thinking and the answer starts.
  The stop-thinking signal is a hook asked of WP1 (owner of `harness/agent.py`); WP4 only adds the button in
  `turns.js` / `reflexion.css` and the e2e test. Measure: time from press to first answer text.
- **(révisé passe 3)** Visual spec to match, in Bird's colours (CSS-Q, not watched working at Qwen):
  - closed state = one compact pill above the answer: padding 6px 12px, radius 12, soft grey fill, 20 px icon,
    title 14/24 px weight 600, chevron at the right; nothing else on the line;
  - while thinking the title shimmers (a lighter band crossing the text, 3 s linear loop) and reads
    "Réflexion…"; when done it becomes static "Réflexion terminée · 12 s"; stopped: "Réflexion interrompue";
    honour `prefers-reduced-motion` (no shimmer, a static label);
  - open state = the reasoning summary in secondary grey 14/24 px behind a 2 px vertical rule, 16 px indent,
    growing text, never a line replacing another;
  - answer text appears in short fades (each arriving chunk fades in once, 0.6 s ease-in, no cursor glyph);
  - user message = right-aligned bubble, max 70 % wide, radius 18, padding 9px 16px, 16/26 px; answer without
    bubble, blocks 16 px apart; conversation column 800 px max with 32 px side padding;
  - the level control offers three choices only, in this order: Auto (default, the model decides), Réflexion,
    Rapide; Qwen shows exactly "Auto / Thinking / Fast" with a check on the current one. If Bird keeps more
    internal levels they are not listed in this menu.
  Not decided by Qwen's example: the "Passer la réflexion" button was not seen (only `think_skip` in the model
  list); keep it, placed at the right end of the pill.
- Tests / screenshots: train turn and code turn, pane closed and open, 1440 light and 390 dark.
- Owner: nothing. Not to copy: showing full raw reasoning as a feature; Bird keeps a readable summary first.

### WP5 — Prompt weight (D5)
- Goal: a one-line question costs under 4 000 prompt tokens, with the cached prefix stable.
- Files: `birds/harness/catalog.py`, `template.py`, `cachepolicy.py`, `router.py` (tool subset offered per turn),
  `chat_template_35b.jinja`, `scripts/code_prompt_size.py`, new `scripts/prompt_size_bench.py`,
  new `tests/test_prompt_budget.py`, `docs/HARNESS.md`.
- Behaviour: measure what the 8 116 tokens are (system, catalogue, examples, history); offer the model the tools
  the router keeps for the turn plus a compact index of the rest, the model still decides; order the prompt so
  the stable part is cached by the server.
- Measures: tokens read and time to first token on the 6 live turns before/after; `trigger_bench.py` and
  `router_eval.py` unchanged or better.
- Owner: live endpoint for the measure. Not to copy: nothing.

### WP6 — Web search with sources that prove the sentence (D4)
- Goal: a real general web search by default, with source chips and a sources panel, seen working live.
- Files: `birds/harness/tools/search.py`, `search_rank.py`, `web.py`, `birds/web/citations.py`,
  `birds/web/static/figures.js` is NOT touched (WP2); new `birds/web/static/sources.js` + `sources.css`
  (one import line in `turns.js` :819 through WP4), `tests/test_search_*.py`, `tests/test_sources_*.py`,
  new `tests/e2e/sources.spec.js`, `scripts/search_record.py`, `docs/SEARCH.md`.
- Behaviour: answer with inline [n], a row of domain chips under it, a side panel "Sources" (cited / consulted)
  with title, domain, date, the quoted passage; each citation opens the passage that supports it; when the
  provider is down, the existing honest card. All fetches server-side through the egress guard; favicons served by
  Bird or replaced by an initial, never fetched by the browser.
- Tests / measures: 20 recorded queries, share of sentences whose cited passage contains the fact; screenshots of a
  3-source answer, the panel, the outage card.
- Owner: a search provider (`BIRD_SEARXNG_URL` self-hosted, or `BIRD_BRAVE_API_KEY` / `BIRD_TAVILY_API_KEY`) and
  its host allowed for egress.
- Not to copy: third-party favicon or thumbnail hosts called by the browser; citation chips that do not prove.

### WP7 — Composer and first screen as simple as Qwen's (D16)
- Goal: one "+" on desktop as on phone, effort and model as the only other controls, title and composer grouped.
- Files (owner of `static/index.html`): `birds/web/static/index.html`, `first-screen.css`, `quick-actions.js`,
  `search-scope-data.js`, `scripts/first_screen_css.mjs`, `tests/e2e/chat_audit4.spec.js`,
  new `tests/e2e/composer.spec.js`, `docs/UX.md`. Not `model-picker.js` (WP12), not `reflexion.js`.
- **(révisé après vue)** Target confirmed by Qwen's served home: the composer holds four controls only ("+", field, level,
  one action button) and the first screen is one sentence plus the composer. On phone Qwen drops the level from
  the composer: do the same (level inside the "+" sheet). The whole chat area accepts dropped files. No mic button
  is needed for parity (Qwen has none; its only audio control is the voice call, WP14). (Starters: superseded by
  the passe-3 block below.)
- **(révisé passe 3)** Concrete spec from the real page (SAW-Q, measured at 1440×900 and 390×844). Bird keeps its
  own palette, logo and brand sentence; it matches the geometry and the restraint:
  - first screen = header (48 px) + one title + the composer, nothing below it until a mode is chosen. Title
    24/40 px, weight 400; composer starts 40 px under the title; the composer's top edge sits at about 42 % of the
    viewport height. Bird's title stays the brand sentence ("Rapprocher les besoins de l'énergie disponible");
  - composer box: max width 760 px, 58 px tall on one line, padding 12, 1 px hairline border, radius 28, one soft
    shadow (0 8px 16px -4px at 5 % black). Inside, left to right: "+" round 32 px; field 16/26 px; level select as
    plain text + chevron (14 px, no border); ONE round 32 px action button in the strong colour;
  - the action button changes role instead of multiplying: voice when the field is empty (only if WP14 exists,
    otherwise a disabled send), send arrow as soon as there is text, stop while Bird answers. Never two buttons;
  - with several lines or a mode chosen the box becomes two rows: text on top across the full width, controls
    underneath ("+", mode chip … level, action); it grows downward, the title does not move; 5 lines ≈ 210 px;
  - mode chip: 32 px pill, radius 999, padding 4px 8px, brand colour text on a 5 % brand tint (12 % in dark), 14 px
    icon + 14/24 px label; one mode at a time; the placeholder changes with the mode ("Décrivez la page web…");
  - starters appear only after a mode is chosen, 24 px under the composer, in the form that suits the mode (a row
    of 4 preview cards for pages, 5 plain lines with a magnifier for search). With no mode: no starters, no chips.
    This replaces "starters stay, at most one row";
  - "+" menu: same width as the composer, 3 px below it, radius 12, padding 4, hairline border, soft shadow; rows
    36 px with 4 px between, 14/24 px, radius 8, icon left, faint grey hover; a short grey hint after the first two
    labels; one "Plus" row opening a side sub-menu; an "Outils" row with a switch at the bottom. An entry that is
    not available says why at the right of its row on hover, in words (Qwen: "Log in"), never a lock or a tooltip;
  - phone: composer pinned to the bottom, 17 px side margins, 47 px tall, radius 24, only "+", field, action;
    "+" opens a bottom sheet (top radius 20): a row of 4 square attach tiles (83 px, radius 16), then a list of
    50 px rows with the level as the first row ("Réflexion · Auto ⌄"), tools switch, then all modes flat (no
    sub-menu on phone). Model picker is a bottom sheet too. Centre of the screen: logo 32 px + two short lines;
  - colour use: neutral black / white / grey everywhere; the brand colour only on the mode chip and links. Dark:
    page darker than the chat card, composer one step lighter than the card, primary button inverted.
- Behaviour: "+" holds Joindre (file, photo), then modes (Recherche, Recherche approfondie, Page web, Diapos,
  Document, Tableur, Code) and "Tous les outils"; a chosen mode shows as one removable chip in the composer and is
  a hint to the model, not a forced route; the paperclip and the "Plus d'outils" chip go; repository button only
  when a repository or code mode is active; starters fixed (no change between loads); composer directly under the
  title; the menu opens below the composer or as a sheet, never over the title.
- Tests: `trigger_bench.py` unchanged (a mode chip must not create false triggers); screenshots home, "+" open,
  mode chip set, at 1440 and 390, light and dark. **(révisé passe 3)** `composer.spec.js` asserts the geometry
  above (box width ≤ 760, one action button, two-row state, sheet on phone) and that nothing sits under the
  composer when no mode is set; compare side by side with `qwen-shots3/01-chat-1440-light`, `10-light-1440-plus-open`,
  `11-light-1440-mode-webdev`, `40-light-390-home`, `40-light-390-plus`.
- Owner: confirm that the repository button may leave the default composer.
- Not to copy: Qwen's image/video entries in the "+" until WP15 exists; a mode that bypasses the model's decision.

### WP8 — Deep research, proven end to end (D15)
- Goal: clarify → live board → report in the side pane → "Créer" a page, slides or document from the report.
- Files (owner of `web/backends.py`): `birds/harness/research.py`, `research_report.py`, `research_relevance.py`,
  `clarify.py`, `birds/web/backends.py` (demo scenario only), `birds/web/static/research.js`, `research.css`,
  `tests/test_research*.py`, `scripts/research_live.py`, `scripts/research_ui_smoke.js`, `docs/HARNESS.md` §14, §22.
- Behaviour: at most 2 clarifying questions (skippable), board with sub-questions and sources arriving, report
  opened in the canvas pane with contents, [n] citations and sources; a "Créer" button offering Page web, Diapos,
  Document, built by the existing canvas from the report (continuity rule: updated element shown, 2–3 next steps);
  the demo scenario shows a real plan, sources and report instead of "…".
- Tests: one full live run recorded (duration, sources read, citations that resolve); screenshots of the 4 stages.
- Owner: WP6's search provider; live endpoint for a 5–10 min run.
- Not to copy: the two-host podcast (needs a speech model Bird does not serve; revisit after WP14); pages hosted on a
  public Bird URL without the sharing store and its moderation.

### WP9 — Code turns: the page appears while it is written — after the canvas agents
- Goal: no 30 s status line; the Code tab fills live, the preview appears at the end, the answer is one sentence.
- Files: `birds/web/canvas_work.py` (summary wording :1014, :1089), `birds/web/canvas_web.py`,
  `birds/web/static/canvas-code.js`, `canvas.js`, `canvas-i18n.js`, `tests/test_code_turns.py`,
  `tests/e2e/canvas_code.spec.js`, `docs/CODE_PROJECTS.md`.
- Behaviour: the pending "Rédaction…" state streams the code into the canvas; the answer says what was made and how
  to try it; "Non vérifié dans le navigateur (Bird Runner n'est pas configuré)" is not shown to the person (when
  no check ran, say nothing or show the neutral state in the Projet tab); first code visible within 3 s.
- **(révisé passe 3)** Preview pane spec (CSS-Q + older illustration `qimg/m07.png`; not watched working at Qwen):
  the pane is a second rounded card beside the chat (same radius as the chat card, 6 px gutter), it slides open in
  0.3 s, is resized by a 2 px bar, and the chat keeps at least 440 px. Header 48 px: title left (16 px, weight
  600), a two-position pill switch "Aperçu / Code" (33 px tall, active side on a white pad), a small button group,
  close. Code view: file tree 190 px + editor; preview view: the page on white. While the page is written the
  switch sits on Code and moves to Aperçu when the page is ready. On phone the pane is full screen with a back
  control. Bird's canvas already has tabs: this package aligns their look and the open / switch timing, it does
  not add a second pane.
- Tests / screenshots: the click-counter turn at 5 s, 15 s, done; 1440 and 390.
- Owner: nothing. Not to copy: publishing or deploying to a public host in one click (keep GitHub publish, explicit).

### WP10 — Code interpreter on the deployment — after the runner agents
- Goal: "analyse ce CSV", "trace cette courbe" run real code and return the chart and the file.
- Files: `birds/harness/tools/actions.py`, `birds/harness/runner.py`, `pystate.py`, `birds/web/static/terminal.js`,
  `terminal.css`, `terminal-data.js`, `scripts/runner_agent_eval.py`, `docs/RUNNER.md`.
- Behaviour: model-chosen `run_python`; a card with code (folded), output, charts as images, files to download;
  errors repaired once; clear state when the Runner is absent (the tool is simply not offered, no apology).
- Tests: 10 fixed tasks (CSV stats, plot, file conversion), success rate and time; screenshots of the card.
- Owner: a Bird Runner deployed (`BIRD_RUNNER_URL` + token).
- Not to copy: network access from the sandbox by default.

### WP11 — Attachments at the model's real limits
- Goal: limits follow the model, and an image read by the live model is proven.
- Files: `birds/web/static/attach.js` (`MAX_IMAGES = 3`, `MAX_BINARY = 2 MB`), `birds/harness/tools/files.py`,
  `birds/harness/vision.py`, `tests/test_attach_context.py`, `tests/test_tool_images.py`,
  `scripts/attach_context_bench.py`, `scripts/image_eval.py`.
- **(révisé après vue)** Target set by Qwen's served limits: at least 5 images and 5 documents per turn, 20 MB per document
  and per image. Rank raised (set A).
- Behaviour: image count from the model's `image_limits` (8 for Bird 35B, `models.py`), not a constant; documents
  above 2 MB sent by a chunked upload path instead of being refused (the 4.5 MB request cap is the reason for the
  limit); several documents per turn; live check of a photo, a screenshot and a scanned PDF.
- Owner: says where uploads may be stored (and for how long) if the request cap is to be lifted.
- Not to copy: audio and video upload before a model reads them.

### WP12 — Model menu that does what it shows (D10)
- Goal: either a person can choose, or the menu shows no list.
- Files: `birds/web/static/model-picker.js`, `model-picker-data.js`, `birds/web/models_web.py`, `model_switch.py`,
  `tests/e2e/model_capabilities.spec.js`, `docs/MODELS.md`.
- Behaviour: with `BIRD_MODEL_CHOICE` off: one line "Bird choisit le modèle le plus adapté" + where Bird answers
  (hosted / local), no disabled rows, menu under 400 px tall; with it on: selectable rows, choice kept per
  conversation; the status dot gets a label on hover and for screen readers.
- **(révisé après vue)** Qwen shows two models, each with one line saying what it is for. With choice on, Bird's rows get the
  same: name + one promotional line (never version lists, hardware or location), at most three rows.
- **(révisé passe 3)** Seen: Qwen's menu is a 380 px panel (radius 16, padding 8, soft shadow), a grey caption
  "Model", then per model a 14 px name and a 12 px grey one-line description; no check mark, no version list, no
  badge; on phone the same content in a bottom sheet titled "Models". Bird's menu takes this shape and size.
- Owner: decide whether Bird 35B Fast and Bird S 4B are offered to people.
- Not to copy: version-number lists; never where the model runs or on what.

### WP13 — Memory the person can see and control (D18)
- Goal: Bird remembers across conversations when asked to, and shows what it remembers.
- Files: `birds/harness/memory.py`, `memory_guard.py`, `birds/harness/tools/recall.py`, `birds/web/static/recall.js`,
  `personal.js`, `personal-ui.js`, `personal-i18n.js`, `tests/test_memory.py`, `tests/test_history_memory.py`,
  `scripts/memory_eval.py`, `docs/PERSONALIZATION.md`.
- Behaviour: "Ce que Bird retient" in Réglages › Personnalisation: list, edit, delete, switch off; a discreet
  "Retenu" note when something is saved; works per browser without an account, synced with one; "#" and "@" either
  open a picker or are not advertised.
- Owner: `BIRD_PERSONALIZE` on, account store.
- Not to copy: silent memory. Explicit and erasable only; nothing kept from temporary or secure-mode chats.

### WP17 — "Apprendre" mode (new) **(révisé après vue)**
- Why: Qwen ships a `learn` chat type (with thinking, files and images accepted); Bird has no guided-study mode.
- Goal: "explique-moi…", "fais-moi réviser…" open a guided session: short steps, a question after each, a recap
  card with what was understood; works from an attached course document.
- Files (all new, plus one catalogue entry after WP5): `birds/harness/tools/learn.py`,
  `birds/web/static/learn.js`, `learn.css`, `learn-i18n.js`, `tests/test_learn.py`, `tests/e2e/learn.spec.js`,
  training examples and eval cases, `docs/LEARN.md`; the "+" entry is a one-line hook asked of WP7.
- Rules: the model chooses the mode (catalogue entry + examples + eval cases, no hard-coded trigger); the quiz
  widget is built from the tool result, never from model text; `trigger_bench.py` must not regress.
- Owner: nothing. Set B. Not to copy: Qwen's `travel` mode (booking is another product).

### WP14 — Dictation and read-aloud served by Bird
- Goal: a mic in the composer; read-aloud on any device.
- Files: new `birds/web/static/voice.js`, `voice.css`, `voice-i18n.js`, new `birds/web/voice_api.py`, new
  `tests/test_voice_api.py`, `tests/e2e/voice.spec.js`, `docs/UX.md`; hooks via WP7 (button) and WP3 (`app.js`).
- Behaviour: record in the browser, send to Bird's server, transcript lands in the composer for review before
  sending; read-aloud falls back to a Bird-served voice when no on-device voice exists; the mic button is absent when
  no speech service is configured.
- Owner: a speech-to-text and a text-to-speech service hosted by Bird (none exists today). Blocked until then.
- Not to copy: the browser's `SpeechRecognition` (audio goes to a third party: contrary to the CSP rule);
  real-time voice/video call and screen share (needs an omni model; not now).

### WP15 — Image generation and editing as a gold module
- Goal: "génère une image de…" returns an image card with prompt, ratio, variations, download, energy receipt.
- Files: new `birds/harness/tools/image.py`, catalogue entry in `birds/harness/catalog.py` (after WP5), new
  `birds/web/static/imagegen.js`, `imagegen.css`, training examples and eval cases, `docs/` page.
- Owner: an image model endpoint hosted by Bird and its measured energy. Blocked until then.
- Not to copy: **video generation** (heavy per clip, at odds with the brand line on energy; owner's call);
  unlabelled images (keep a visible "image générée" mark and the receipt).

### WP16 — First load: 194 requests
- Files: `birds/web/assets.py`, `birds/web/static/lazy.js`, `scripts/perf_measure.js`, `scripts/studio_perf.js`.
- Behaviour: one bundle for the first screen, the rest lazy; target under 30 requests and 1.5 MB on the home page.
- Measure: `perf_measure.js` before/after on a throttled profile (localhost numbers hide the problem).

## 3bis. Ranking after the 11/12 pass **(révisé après vue)**

**(révisé passe 3)** Order unchanged. What changes is certainty: WP7 (rank 4) and WP12 (rank 11) now have measured
targets and can be built and checked against Qwen's screenshots; WP4 (rank 8) and WP9 (rank 9) have exact style
values but their motion is still unobserved, so their acceptance stays "looks calm in Bird's own screenshots", not
"same as Qwen". WP3 gains one item: Bird's first screen must be compared at 390 px with `qwen-shots3/40-light-390-home`.

1. WP1 answer route (unchanged, worst defect). 2. WP2 checks that correct. 3. WP3 visible bugs and phone chrome.
4. WP7 composer reduced to four controls (now backed by Qwen's real home). 5. WP11 attachments (raised: measured
10× gap). 6. WP6 web search with sources. 7. WP5 prompt weight. 8. WP4 thinking as a skippable summary (after
WP1). 9. WP9 code appears while written. 10. WP8 deep research proven. 11. WP12 model menu. 12. WP10 code
interpreter. 13. WP13 memory. 14. WP17 "Apprendre" mode (new). 15. WP16 first load. 16. WP14 voice, WP15 image
(blocked on owner services).

## 4. Deliberately not copied from Qwen

- **(révisé passe 3)** A sign-in wall on the first message; greyed entries whose only explanation is "Log in"; the
  brand sentence reduced to "How can I help you?" (Bird opens with its own message); icon fonts fetched from a
  CDN (Qwen's menus lose their icons when that host is unreachable: Bird's icons stay inline SVG); 13 third-party
  or tracking hosts contacted from the chat page.

- **(révisé après vue)** Five third-party hosts contacted by the browser at first load (CDN, trackers, captcha); the `travel`
  mode; credits and an "upgrade" button in the sidebar.

- Video generation and the podcast "Create" (energy, and no Bird model for them).
- Third-party speech recognition in the browser; any asset, favicon or font fetched from another host.
- One-click public hosting of generated pages on a Bird domain.
- Manual tool toggles that override the model; hard-coded per-case routing for the new modes.
- Citation decoration that does not link to a proving passage.
- Naming model versions, hardware or where the model runs in menus; any self-deprecating state text
  ("n'est pas configuré", "indisponible sur ce déploiement") shown to the person in the answer.

## 5. Owner list (what only the owner can unblock)

1. **(révisé après vue)** `qwen.ai` and `chat.qwen.ai` are now allowed; the app still cannot start. Allow exactly:
   `assets.alicdn.com`, `g.alicdn.com`, `img.alicdn.com`, `d.alicdn.com`, `o.alicdn.com` (all five were requested
   and refused on 11/12). Possibly needed next, named in the page's scripts: `aplus.qwen.ai`, `alidt.alicdn.com`,
   and the Aliyun captcha host. Until then the Qwen column is first-hand for structure, limits and modes, and
   unseen for everything visual or interactive.
   **(révisé passe 3)** Done for those five: the interface renders. To watch one real conversation (streaming,
   thinking, stop, preview pane) the proxy must also allow `auth.qwen.ai` (guest session; without it every send
   opens the sign-in wall). `at.alicdn.com` would restore the menu icons. Possibly required by Qwen before a guest
   chat, unknown until tried: `alidt.alicdn.com`, `fourier.alibaba.com`, `fourier.taobao.com`,
   `sg-wum.alibaba.com`, `*.tdum.alibaba.com` (random sub-domain, a wildcard is a Settings decision). Not needed:
   `aplus.qwen.ai`, `ss.qwen.ai`, `www.googletagmanager.com`, `app.adjust.com`, `app.adjust.world`,
   `dw-data-channel-sg.ucweb.com` (trackers). It may also be that guests cannot chat at all without an account;
   then only an account the owner creates would show it.
2. Live Bird 35B endpoint time for WP1, WP2, WP5 (about 150 turns in all); which engine serves it.
3. A web search provider and its egress host (WP6, WP8).
4. A Bird Runner (WP10). Account store, `BIRD_PERSONALIZE`, sharing store (WP13, sharing, sync).
5. Decisions: model choice offered or not (WP12); repository button out of the default composer (WP7); speech
   services (WP14); image model, and video yes/no (WP15); upload storage (WP11).

## 6. What was not verified

- **(révisé passe 3)** Qwen, now seen: home, composer, model menu, "+" menu and its sub-menu, level menu, mode chip
  and mode starters, sign-in wall, phone layout and sheets, light and dark. Still not seen: any conversation
  (streaming cadence, thinking pill in motion, stop, regenerate, edit, branches), the preview pane working,
  sources, deep research, sidebar, settings, temporary chat, guest quotas. The thinking and preview specs in WP4
  and WP9 come from served CSS and strings, not from watching.

- **(révisé après vue)** Qwen: everything interactive and everything visual. Not seen: the qwen.ai landing page, the content of
  "+", the names of the 7 thinking modes, the model menu, the sidebar, streaming, the thinking pane, the preview
  pane, sources, deep research, settings, the sign-in wall and guest quotas. The meaning of the values 1 and 5 in
  Qwen's `permissions.chat` is a guess.
- Bird: image read by the live model, deep research live, sharing, sync, quota wall, cold-start card, MCP connector
  add + call, code execution. WP6, WP8, WP10, WP11 each start with that missing live check.
- The WP1 root cause is inferred from one commit message and one screenshot, not measured on Bird 35B.
- File lists come from grep and the Bird study; an agent taking a package should confirm line numbers, the tree is
  moving (10 files modified by other agents at the time of writing).
