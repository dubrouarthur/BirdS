# Bird chat today — what exists, what I saw working, what is rough (11/12/2026)

Method. The real app from `/home/user/BirdS` (read-only, nothing written in the repo), started by
`serve_bird.py` in this folder: **live** = `create_app_from_env()` on the Bird 35B endpoint (port 9611), **demo** =
scripted backend, no model (port 9612), **err** = `serve_err.py`, same app on a dead endpoint (port 9613). Driven with
Playwright (Chromium, deviceScaleFactor 1) at 1440×900 and 390×844, light and dark. Scripts: `s1_home.js` …
`s8_think.js`, `lib.js`. Screenshots: `bird-shots/` (206 files; names below without `.png`; suffix = `<width>-<theme>`).
Live budget used: **6 turns**, sequential (think, stop, restart, attachment, code page, web search). Everything else
was seen on the demo backend (scripted answers) or without sending a message.
"SAW" = observed in the browser. "CODE" = read in the source, not exercised.

Environment limits that shape what I saw: no account/SSO (`accounts: false`), no sharing store (`share: false`), no
Bird Runner (`run_python: off`), web search = Wikipedia provider and the sandbox proxy refused `fr.wikipedia.org`, so
live search ended in its error state. Stored state is per browser (localStorage).

## Measured numbers (live, Bird 35B, 1440 px)

| Turn | Level shown | First visible change | First answer text | Total | Receipt shown |
| --- | --- | --- | --- | --- | --- |
| Train arithmetic, 2 sentences (`70-live-think-*`) | Précis · Faucon (picked by hand) | 0.36 s ("Réflexion…") | 6.1 s | 7.7 s | 8 116 tokens, 6.0 s, 56 tok/s, ≈0.078 Wh |
| "Explique en dix lignes… pompe à chaleur" (`71-live-stop-*`) | Précis | 0.33 s | > 39 s (answer appeared only after ~40 s of "Réflexion…"), then stopped by me | 49.9 s | — |
| Restart of that answer (`72-live-regen-*`) | Précis | 0.32 s | 22.1 s | 25.0 s | 6 140 tokens, 23.4 s, 28 tok/s, ≈0.19 Wh |
| Question on an attached .txt (`73-live-attach-*`) | Rapide · Hirondelle (auto) | 0.39 s | 4.3 s | 5.6 s | 17 830 tokens, 4.0 s, ≈0.095 Wh |
| "petite page HTML avec un bouton qui compte les clics" (`74-live-code-*`) | Rapide (auto) | 0.37 s | 29.5 s (nothing but a status line before) | 30.8 s | 15 713 tokens, 29.3 s, 40 tok/s, ≈0.24 Wh |
| Web search, Eiffel tower height (`75-live-search-*`) | Précis (auto) | 0.33 s | 7.8 s | 9.1 s | 17 814 tokens, 7.6 s |

Other timings: reload to usable composer 250–440 ms locally; reopening a stored conversation 260 ms; demo turns
1.4–8 s; error card on a dead endpoint 8.7 s after send. Home page: **194 requests**, 4.45 MB decoded
(`all.css` 105 kB, ~190 separate JS modules), DOMContentLoaded 65 ms and network idle 0.76 s on localhost (cache warm).

## Cross-cutting defects found (all SAW)

1. **Wrong final answer after a right draft.** Train question: the thinking pane holds "… + 1 h 38 = 13 h 32. Il
   arrive à 13 h 32" (correct), the published answer says "Il arrive à **13 h 52**" (wrong). The "Vérifications
   faites" card marks 13 h 52 as "non vérifié" but nothing recomputes it. `107-live-thinking-open-1440-light`,
   `108-live-verif-open-1440-light`.
2. **The answer is not streamed as it is written.** On Précis the draft answer scrolls for ~2 s inside the
   "Réflexion…" block, then the screen shows only "Réflexion… 19 s" and "Bird y réfléchit toujours…" for 20–40 s,
   then the whole answer lands. `72-live-regen-t2s`, `72-live-regen-t20s`, `74-live-code-t20s`.
3. **The thinking pane shows the draft answer, not reasoning**, with a missing space at the join ("13 h 32.Il arrive").
4. **Literal `null` above the queue** when a message is queued during a running answer: `chatux.js:165`
   (`box.replaceChildren(sent, …)` with `sent === null`). `29-demo-queue-1440-light`.
5. **Literal `false` in Réglages › Modèle › Connecteurs** when there is no connector: `connectors.js:345`
   (`rows.length > 0 && h(...)` passed to `replaceChildren`). `16-settings-modele-1440-light`.
6. **Code turn answer reads like a log**: header "Outil · Outil", bullets "Projet créé : 1 fichier, 30 lignes
   (index.html) (1 version enregistrée)" and "Non vérifié dans le navigateur (Bird Runner n'est pas configuré)".
   `74-live-code-clicked-1440-light`.
7. **Number check on plain arithmetic is noise**: 3 of 7 figures "non vérifiés" plus three chips ("Sourcer ces
   chiffres", "Les recalculer", "Réponse sans eux") under a two-sentence answer. `70-live-think-open-1440-light`.
8. **Top bar collapses when sidebar + canvas are both open at 1440**: title "Crée un site pou…", chips "Livr… 1",
   "Empr… ≈ 0,0…". `58-demo-conv-menu-1440-light`. On 390 px the footprint chip is always "≈…". `80-live-restored-390-dark`.
9. **The canvas stays open over other pages** (Studio squeezed beside the code canvas). `65-demo-page-studio-1440-light`.
10. **Prompt weight**: 8 000–17 800 tokens read for one-line questions (receipts above).
11. A refused-file toast stayed on screen across several later steps (`115-demo-project-created-1440-light`).
12. Tools menu opened on the home page covers the title and leaves the logo's wing tips showing above it
    (`03-tools-menu-1440-light`).

## home/composer

- Exists: `static/index.html:126-232` (hero, composer, starters), `app.js` (init, `renderSidebar` 930),
  `quick-actions.js:132` (`startersFor`), `:231` (`slashList`), `first-screen.css`, welcome dialog `index.html:235`.
- SAW: first visit shows a welcome dialog (FR/EN switch, three cards, "Commencer") `01-first-visit-1440-light`,
  `01-first-visit-390-light`. Home = brand line "Rapprocher les besoins de l'énergie disponible", composer with
  attach, "+ Outils", repository button, thinking level, model, send; five chips (Présentation, Site & mini-app,
  Brief du matin, Mail/Recette, Plus d'outils), "Utiliser Bird local" line, caution line, legal links.
  `02-home-1440-light/dark`, `02-home-390-light/dark`. A chip fills the composer with a ready sentence
  ("Fais une présentation sur la tour Eiffel") and does not send. `11-starter-deck-*`.
- "+ Outils" / "/" opens 13 quick actions (/pres /site /brief /recette /doc /recherche /mail /graphique /code /cr
  /carte /meteo /tableur) plus a "Recherche" block (Sources: Web, Sources publiques, Académique; Rapidité: Rapide,
  Approfondi). `03-tools-menu-*`, `04-slash-*`. On phone the "+" is a bottom sheet (file, photo, image, tools)
  `03-tools-menu-390-light`, then the same list `03b-tools-menu2-390-dark`.
- Rough: the composer sits at y≈570–660 with ~300 px of empty space under the title at 1440×900 (title and
  composer are not grouped); defect 12; the dotted "Plus d'outils" chip duplicates "+ Outils"; the fifth chip
  changes between loads (Mail then Recette).

## model picker

- Exists: `model-picker.js:84-360`, registry `birds/harness/models.py`, `settings.py:215/531` (`BIRD_MODEL_CHOICE`,
  off by default), `server.py:1036/1429`, docs `MODELS.md`.
- SAW: one control in the composer ("Bird 35B"; "35B" on phone). Menu: green note "Bird utilise automatiquement le
  modèle le plus optimisé…", "Où Bird répond" (Bird hébergé · Prêt / Bird local · bêta), "Modèles" with capability
  lines (Bird S 4B "En réserve", Bird 35B checked, Bird 35B Fast "Bientôt disponible"), "Niveau de réflexion",
  "Plus de réglages"; on phone also "Conversation temporaire". `05-model-picker-1440-light`,
  `05-model-picker-390-dark`, `100-live-model-picker-bottom-1440-light`.
- Rough: the model rows are `aria-disabled` — a person cannot choose a model on this configuration, the list is
  information only. The status dot in the top bar is a bare 8 px dot with no visible label. The menu is 540 px tall
  and scrolls inside itself at 900 px height.

## thinking

- Exists: `reflexion.js:214` (picker), `turns.js:2433` (`reasoningSection`), `app.js:3364/3578` (`reasoning_live`),
  `backends.py:1357`, `birds/harness/reflexion.py`, `selfcheck.py`; HARNESS.md §16 and §26.
- SAW: level menu Auto / Rapide (effort faible) / Précis (effort élevé) / Approfondi (effort maximal) / Plus ›
  Instantané, Endurance; bird icons. `06-thinking-menu-1440-light`, `101-live-thinking-more-1440-light`, phone
  `sheet-m1`. While running: "Réflexion…" with the level and a live quoted block; after: "A réfléchi 6 s · Précis ·
  Faucon ›" opens "Réflexion · 1,9 s · 94 jetons" and the text. `70-live-think-t6s`, `107-live-thinking-open-*`.
  Same default in Réglages › Général. The reasoning is kept in the stored conversation.
- Rough: defects 1, 2, 3. In `70-live-think` "Réflexion…" stayed empty for 3.5 s before any text; the live block
  shows one or two lines that replace each other, not a growing text.

## streaming controls (stop, regenerate, edit, branch)

- Exists: `app.js:2207` (stop), `server.py:2010/2557/2572` (`/api/chat` SSE, resume, cancel), `turns.js:1750-1810`
  (actions row), `turns.js:2830` (`pagerFor`), `conversation.js` (`inlineEditor`), `app.js:2762` (`branchAt`),
  `chatux.js:56` (queue), `answer-menu.js`, `harness/redo.py`.
- SAW stop: send turns into a stop square; after stop the partial text stays with "Réponse interrompue." and
  "Continuer" (live, `71-live-stop-done-1440-light`) or "Relancer" when nothing was written (demo, `28-demo-stopped-*`).
- SAW regenerate: one click redoes the answer, a pager "‹ 2/2 ›" keeps both versions (`25-demo-regenerated-pager-*`,
  live `72-live-regen-done`). Chevron menu "Refaire autrement": plus courte, plus détaillée, chercher sur le web,
  réfléchir plus, sans réflexion (`23-demo-redo-menu-*`).
- SAW edit: pencil under the question (or ↑ in an empty composer) edits in place with Annuler / Envoyer; the main
  composer greys out with "Modification en cours, en haut" (`26-demo-edit-*`, `113-demo-arrowup-edit-*`).
- SAW branch: ⋯ › "Ramifier ici" creates "Ramification · <titre>" and a toast "…Aucun appel au modèle : 0 Wh"
  (`89-live-more-*`, `90-live-branched-1440-dark`). ⋯ also has Copier en Markdown, Exporter en Word, Télécharger
  (.md), Réécrire… (`44-demo-answer-more-*`).
- SAW queue: a message sent during an answer waits in "File d'attente · 1 — Envoyé après la réponse en cours" with
  edit and remove (`29-demo-queue-1440-light`). Copy, thumbs up/down, "Garder cette demande" (star) are present.
- Rough: defect 4; the question's own actions appear on hover only at 1440; there is no tree view of branches, a
  branch is a separate conversation; on phone the round "aller à la fin" button sits on the actions row
  (`sheet-m4`, first and second panels).

## attachments

- Exists: `attach.js` (`MAX_SIDE` 1568 px :24, 3 images :25, 2 MB per PDF/Office file :26), accept list
  `index.html:163`, `harness/tools/files.py`, `office.py`, `file_job` (off here).
- SAW: a .txt becomes a chip "TXT note-reunion.txt · Texte · 133 octets · prêt" with the line "Le document sera
  envoyé au serveur du modèle avec votre message" (`31-demo-attach-chip-*`). Live answer in 5.6 s, correct
  (120 000 €, 15 avril), "Vérifications faites 2/2", "D'après : note-reunion.txt", follow-up chip "Fais un tableau
  de suivi", and "1 document en contexte" stays in the composer (`73-live-attach-done-1440-light`). Sidebar marks the
  conversation with a paperclip. A 320×200 PNG is refused in the chip: "trop petite pour être lue : au moins 300 px
  de côté" (`110-demo-image-chip`). A `.bin` gives a toast listing accepted formats (`112-demo-bad-file`).
- CODE only: drag and drop hint (`index.html:159`), camera capture on phone (`:182`), PDF/Word/Excel/PowerPoint
  reading, HEIC.
- Rough: I did not see an image read by the live model (no turn left). Limits are small: 3 images, 2 MB a
  document, no audio, no video, no archive.

## artifacts/preview panel

- Exists: `canvas.js` (7 305 lines) and 25 `canvas-*.js` modules, `canvas_web.py`, `birds/canvas/`, docs
  `CANVAS.md` (25 sections), `CODE_PROJECTS.md`.
- SAW live: "petite page HTML…" produced after 30.8 s a card "Compteur de clics · Code · Version 1 · 31 lignes"
  (Affiché, .zip) and the panel on the right: tabs Aperçu / Code / Projet, commit chip `4b22538`, phone / tablet /
  desktop widths, reload, full screen, version menu, copy, download, close, console. The preview is a sandboxed
  iframe (`allow-scripts allow-forms`); I clicked the page's button twice and it showed 2
  (`74-live-code-clicked-1440-light`). Follow-up chips: Ajouter des images, Version mobile, Annule ce tour.
- SAW demo: multi-file site (4 files, 844 lines), Code tab with file pills and "Appliquer"/"Copier", Projet tab with
  branch select, "Publier sur GitHub", Fichiers / Historique (`36-demo-site-done`, `52-demo-canvas-code`,
  `52-demo-canvas-projet`). Slides: 7 slides, theme picker, Plan, Présenter, per-slide move/duplicate/delete/image/
  layout/"Demander à Bird", .pptx download (`50-demo-slides-canvas-1440-light`). "Livrables 1" chip in the top bar.
  Phone: card with "Ouvrir", the canvas takes the full screen (`87-live-canvas-390-light`, `88-live-canvas-code-390-dark`).
- Rough: nothing is shown in the panel while the code is written (30 s of a status line, defect 2); defect 6, 8, 9;
  on phone the panel header starts at y≈15 px, tight against the top edge, and the "HTML" tag is cut at the right
  edge (`sheet-m3`, second panel). Opening the canvas hides the conversation list.

## code interpreter

- Exists: `harness/tools/actions.py` (`run_python`), `harness/runner.py`, `deploy/runner/`, `terminal.js`,
  `pystate.py`, docs `RUNNER.md`; a `/code` quick action.
- SAW: off on this run ("Désactivé : exécuter du code demande un vrai bac à sable, absent de ce déploiement" in
  Réglages › Outils; `run_python: off`, `file_job: off`, `run_command: off` in `/api/health`). In demo, `/code`
  returns a highlighted Python block with "Syntaxe Python valide", Télécharger, Copier (`34-demo-code-done-1440-light`).
- Not seen: any code actually executed, any chart or file produced by code. It needs a Bird Runner
  (`BIRD_RUNNER_URL` + token).

## deep research

- Exists: `harness/research.py`, `research_report.py`, `research.js` (870 lines: board, claims, report),
  HARNESS.md §14 and §22; "Approfondi" speed in the tools menu; "Endurance" level.
- SAW (demo only): "✦ Mode Agent activé — recherche approfondie : plan, sources, vérification" with a folded
  "Retour au mode simple" row, then a body that is only "…" (`47-demo-deep-done-1440-light`).
- Not seen live (no turn left, and search was unreachable). The demo scenario shows no plan, no sources, no report.

## search with sources

- Exists: `harness/tools/search.py`, `web.py` (`read_page`), `search-scope-data.js`, `turns.js:819`
  (`renderSources`), `citations.py`, `figures.js`; providers by key (Brave, Tavily, SearXNG), default Wikipedia
  (`settings.py:495`); docs `SEARCH.md`.
- SAW live: the model chose to search ("Recherche : hauteur tour Eiffel… Recherche : Wikipédia"); the proxy refused
  the host, and Bird answered in 9.1 s "La recherche n'a pas pu aboutir ; je réponds de mémoire… environ 330 m",
  with a card "Source momentanément indisponible… Rien n'a été inventé à sa place · Réessayer", "0/1 chiffre
  retrouvé" and a chip "Vérifie la hauteur sur une source officielle" (`75-live-search-done-1440-light`).
- SAW demo: weather answer with a numbered citation and "A travaillé 1 s · Météo · 1 source" (`30-demo-weather`).
- Not seen: a real result list, source cards, inline citations on a web answer. The default provider without a key
  is Wikipedia only, not a general web search.

## image/video

- Exists: free-licence photo search (`backends.py:185/251`, Openverse/Wikimedia), `draw_scene` (SVG drawings,
  `harness/tools/draw.py`), charts, diagrams, QR, maps; lightbox `index.html:263`.
- SAW demo: three photos with author, licence and source under each (`48-demo-images-1440-light`); on phone the
  third is cut by the edge (`sheet-m4`).
- Absent: no image generation model, no image editing, no video generation, no video understanding.

## voice

- Exists: read aloud only, `personal.js:376-443` (`speechSynthesis`, on-device voice only, else no button).
- SAW: no speak button in headless Chromium (no local voice), no microphone anywhere in the composer.
- Absent: dictation, voice conversation, audio file input.

## MCP/tools in chat

- Exists: `connect_mcp` tool (`harness/tools/connectors.py:274`), `connectors.js` (card :190, settings :319),
  `mcp-step.js`, Studio (`studio.js`, agents, skills, MCP servers), GitHub connector, docs `MCP.md`, `STUDIO.md`.
- SAW: Réglages › Modèle › Connecteurs: "Vous n'avez encore aucun connecteur. Demandez-le dans le chat : « ajoute
  le connecteur Context7 », ou collez l'adresse d'un serveur MCP." (`16-settings-modele-1440-light`). "Outils
  disponibles" lists ~48 tools with their state. Bird AI Studio page: tabs Agents / Compétences / Serveurs MCP,
  "Créer avec Bird", templates (Comptes rendus, Veille web, Rédacteur mail) (`65-demo-page-studio-*`).
  Repository button in the composer: Aucun dépôt / Nouveau projet / Connecter GitHub (`07-repo-picker-1440-light`).
- Not seen: adding a connector and a tool call through it. Rough: defect 5; no per-conversation tool toggles in
  the composer (the tools menu inserts request templates, it does not switch tools on or off); no connector catalogue.

## projects/knowledge/memory

- Exists: `projects.js` (918 lines), `knowledge.js` (827), `knowledge_api.py`, `personal.js:97` (instructions),
  `keep.js` ("Mes demandes"), `recall.js` and `harness/tools/recall.py` (`recall`, `memory_lookup`,
  `memory_forget`, off without `BIRD_PERSONALIZE` and an account); docs `PROJECTS.md`, `KNOWLEDGE.md`,
  `PERSONALIZATION.md`.
- SAW projects: "+" beside "Projets" opens an inline name field; the project page has "Nouvelle conversation dans ce
  projet", Consignes du projet (4 000 characters), Fichiers du projet (4 files), Conversations; "Gardé dans ce
  navigateur" (`115-demo-project-created-1440-light`). "Déplacer vers un projet" in the conversation menu.
- SAW knowledge: page "Bases de connaissances" (tabs Bases / Bird sur mesure), a base "# Contrats" created, limits
  "30 documents par base, 2,5 Mo par fichier" (`116-demo-knowledge-created`, `65-demo-page-knowledge-*`).
- SAW personalization: switch "Instructions personnalisées", two 1 500-character fields, "Mes demandes"
  (`16-settings-perso-*`, `sheet-m2`).
- Rough / not seen: typing "#" in the composer opened nothing (no base holding a document), "@" does nothing
  (`103-live-trigger-*`). No memory across conversations on this configuration (`recall`, `memory_lookup`:
  off); no screen listing what Bird remembers.

## history (search, folders, pin, share)

- Exists: `app.js:930-1250` (sidebar, menu, export, delete), `personal.js:158/245` (archive, pin, temporary),
  `share.js` and `share_store.py` (needs a store; `share: false` here), `sync-data.js`, `history-import.js`
  (ChatGPT / Claude import), `backup.js`; docs `HISTORY_SPEC.md`, `SHARE.md`, `SYNC.md`.
- SAW: list grouped by day with an automatic title after the first answer ("Calcul d'heure d'arrivée"), a spinner on
  the running conversation, a paperclip mark. Search (Ctrl+K) filters as you type, with a clear button and an empty
  state naming the query (`60-demo-search-conv`, `61-demo-search-empty`). ⋯ menu: Renommer, Exporter en Markdown,
  Déplacer vers un projet, Épingler, Archiver, Supprimer (red, last) (`58-demo-conv-menu-1440-light`; bottom sheet on
  phone `58-demo-conv-menu-390-dark`). Pinned section "Épinglées" (`59-demo-pinned`). Temporary conversation from the
  clock icon: "Pas d'historique, effacée au rechargement" (`102-live-temporary`). Réglages › Données: export .json,
  import, import from ChatGPT or Claude, reset.
- Not seen: sharing (no "Partager" entry on a deployment without a store), sync across devices (no account here).
  Folders = projects only. History lives in the browser: clearing site data loses it.

## settings

- Exists: `views.js:1065` (`renderSettings`), sections with `#reglages-perso|modele|donnees|compte`
  (`views.js:1537-1690`).
- SAW: left rail Général / Personnalisation / Modèle / Données / Compte on desktop (`15-settings-1440-light`), list
  then sub-page on phone (`sheet-m1` fourth panel, `sheet-m2` first). Général: language, theme, default thinking
  level, agent team (Auto / Activé / Désactivé), shortcuts, replay the presentation. Modèle: hosted / local,
  connectors, tools. Données: export, import, reset. Compte: "Ce serveur ne propose pas de compte".
- Rough: defect 5; the page is one long scroll of 2 800 px on desktop; "À propos de Bird" in the profile menu leaves
  the chat for the corporate site (`65-demo-page-about-1440-light`).

## mobile

- Exists: 156 media queries in `app.css`, 50 in `canvas.css`; bottom sheets for menus; `manifest.webmanifest`.
- SAW at 390×844: one-row composer `[+] [dépôt] [Auto] … [35B] [envoyer]`, 2×2 chips, drawer sidebar, bottom sheets
  for "+", thinking level, repository, model, conversation menu; settings as list then sub-page; full-screen canvas
  with Aperçu / Code / Projet; error card; footprint page (`02-home-390-*`, `sheet-m1` … `sheet-m4`, `80-live-restored-390-*`).
- Rough: footprint chip reduced to "≈…"; canvas header tight to the top edge and "HTML" tag cut; third photo cut;
  "aller à la fin" button over the actions row; Enter does not send on a touch keyboard (text stays in the box,
  `29-demo-queue-390-dark`), which is expected but there is no hint.

## shortcuts

- Exists: `index.html:239` dialog, `app.js:5668` and around.
- SAW listed: Ctrl K, Ctrl Maj O, /, Entrée, Maj Entrée, Échap, ↑, Ctrl Maj ;, Alt Maj C, Ctrl B, ?
  (`14-shortcuts-1440-light`). Working in my run: Ctrl+K focuses the search, "?" opens the help, "/" focuses the
  composer, ↑ edits the last question, Ctrl+Shift+O starts a conversation, Escape closes menus.
- Rough: Ctrl+B did not fold the sidebar in my run (width stayed 280 px, `109-live-sidebar-collapsed-1440-light`);
  I tested it once, from the message area. The canvas has its own shortcut sheet (`canvas-shortcuts.js`, not opened).

## error/limit states

- Exists: `errors.js:30` (`errorText`), `turns.js:2040-2125` (error card, retry, use local, continue), `quota.js`,
  `waking.js` (cold start card and mini-game), `rescue.py`, `quota.py`; docs `QUOTAS.md`, `WAKING.md`.
- SAW dead endpoint: after 8.7 s a card "La réponse n'a pas abouti — Impossible de joindre le serveur du modèle pour
  le moment", "Détails techniques", "Passer sur Bird local · bêta", "Réessayer"; above the composer "Bird est en
  maintenance et revient bientôt"; the status dot becomes an empty ring (`92-err-msg1-1440-light`, phone `sheet-m3`).
- SAW tool failure: the search card above. SAW stop state: above. SAW refused files: above.
- Not seen: quota wall (failed turns do not count, so 3 sends with a limit of 2 never reached it), cold-start
  "waking" card, context-full state, rate limit.
- Rough: 8.7 s before the error appears with only "Réflexion…" on screen; the message is still accepted while the
  banner already says maintenance.
