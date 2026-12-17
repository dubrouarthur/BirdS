# Audit UI/UX de Bird — 17/12/2026

Audit global de la production (www.askbird.io, version 6d729cbb) et de la démo locale, en deux parties (A : première visite, chat, modules, canevas, vocabulaire ; B : navigation et Réglages, accessibilité, téléphone, robustesse). Chaque constat a été reproduit par un second vérificateur indépendant : **168 constats retenus** (dont 34 majeurs), 2 réfutés et écartés.

Le détail de chaque constat (étapes, observé, attendu, fichiers, piste de correction, note du vérificateur) est dans `ui-ux-findings.json`, rangé par lot de correction. Priorité « must » = majeur, ou mineur d'effort S.

Garde-fous pour les corrections : ne pas changer les crédits offerts, leur décompte, les offres ni les fournisseurs de connexion sans décision du propriétaire (A1-01, A1-03 : partie interface seulement).

## Première visite, compte, connexion — 27 constats

| Id | Gravité | Effort | Priorité | Constat |
|---|---|---|---|---|
| A1-01 | majeur | M | must | The visitor allowance runs out after one tool request, with no notice before |
| A1-02 | majeur | S | must | The sign-up card shows a literal « null » when the visitor's credits run out |
| A1-03 | majeur | S | must | Sign-in and sign-up offer Google only: no way in without a Google account, and nothing says so |
| b1-02 | majeur | S | must | Account dialog loses keyboard focus while open, and on close returns it to the message box instead of the opener |
| b1-05 | majeur | S | must | Desktop profile menu: with a long e-mail, the content spills about 36 px outside its card |
| A1-05 | mineur | S | must | The free account's main benefit (monthly credits) is never listed |
| A1-06 | mineur | S | must | A Git button sits on every visitor's first screen, and « Connecter GitHub » leaves for GitHub with full repository access, without an account or explanation |
| A1-07 | mineur | S | must | Three « Se connecter » on the desktop first screen; the sidebar one opens a menu whose first item is « Se connecter » again |
| A1-08 | mineur | S | must | The brand line and « conçu en France » are not visible on the first screens |
| A1-09 | mineur | S | must | Plan names disagree: « compte Free » in the sign-in dialog, « Découverte » in the plans |
| A1-10 | mineur | S | must | Visible label missing from the accessible name: welcome FR/EN buttons and the site's T1/S1 buttons |
| A1-11 | mineur | S | must | Touch targets under 44 px at 360: profile menu rows 38 px, its legal links 24 px, account panel buttons 40 px |
| b1-18 | mineur | S | must | Phone profile menu: rows are 38 px tall and the legal links 24 px (under 44 px) |
| b3-phone-10 | mineur | S | must | Profile menu entries are 38 px tall and the legal links 24 px on phones |
| A1-12 | mineur | S | must | The legal links under the composer open in the same tab and lose the visitor's draft |
| b2-07 | mineur | S | must | Closing the sign-in dialog sends focus to the composer instead of back to « Se connecter » |
| b1-10 | mineur | S | must | Réglages › Compte shows no plan or credits, and « Ouvrir la console API » is the section's only primary button |
| b1-12 | mineur | S | must | Dialogs and pages opened from the profile menu don't give focus back |
| b1-13 | mineur | S | must | Account dialog shows an empty box for 2–3.5 s, then jumps; badge and dialog round the reading differently |
| A2C-16 | mineur | S | must | Quota reached on a phone: the Bird mark is cut under the top bar, and Bird local is offered twice |
| a5-08 | mineur | S | must | Plural agreement errors: « pour ces 1 réponse », « for these 1 answer », « 0 jetons » |
| A2C-24 | finition | S | should | The brand line « Rapprocher les besoins de l'énergie disponible » is missing from the chat welcome |
| a5-12 | finition | S | should | The brand line « Rapprocher les besoins de l'énergie disponible » and « conçu en France » are missing from the welcome card and home |
| A1-14 | finition | S | should | Spaces nearly vanish in display text: « créezun compte », « ≈ 21875 » |
| A1-16 | finition | S | should | Guided tour step 3 names tools that are not on the screen |
| A1-17 | finition | S | should | « Souscrire » and « Mettre à niveau » buttons lead to an « À venir » message |
| a5-10 | finition | S | should | Credits have several names: crédits, solde, consommation, limite, offre |

## Canevas : document, diapositives, Classeur, code — 20 constats

| Id | Gravité | Effort | Priorité | Constat |
|---|---|---|---|---|
| CV-A4-02 | majeur | M | must | Classeur window title is the raw timestamped file name, cut to « bu… »; the version select eats the header |
| CV-A4-05 | majeur | S | must | Viewing an older version relabels the newest document card and makes its .docx/PDF export download that old version |
| CV-A4-06 | majeur | S | must | The workbook's chart opens half cut by the docked window's right edge |
| CV-A4-07 | majeur | S | must | Code canvas tab bar: role=tablist contains non-tab controls (axe critical) |
| CV-A4-08 | majeur | S | must | Classeur grid: role=grid contains the floating « Demander à Bird » button (axe critical) |
| CV-A4-09 | majeur | S | must | Document section numbers and thumbnail kicker fail text contrast (3.74:1) in the default « Moderne » theme |
| b3-phone-03 | majeur | M | must | Workbook viewer on a landscape phone shows a single row of the sheet |
| CV-A4-11 | mineur | S | must | English UI: the auto-opened Classeur window is entirely in French |
| CV-A4-13 | mineur | S | must | Canvas chat text: double parentheses after an edit, mouse wording on touch, straight quotes in English |
| CV-A4-14 | mineur | S | must | Escape in the compare view closes the whole canvas; leaving compare jumps back to the cover |
| CV-A4-17 | mineur | S | must | Phone canvas sheets: misaligned row, faint disabled row, 40 px block tools, ragged slide tools panel |
| CV-A4-18 | mineur | S | must | Dark mode Classeur: data rows turn dim grey while the file's banded rows stay bright white |
| b3-phone-04 | mineur | S | must | Workbook viewer on a phone: the column menu is 22×22 px (below the WCAG 2.2 minimum of 24 px) and most toolbar controls are 34–37 px tall |
| b3-phone-05 | mineur | S | must | Landscape safe areas: the canvas, the Session popover and the workbook viewer run under the notch side and the home indicator |
| CV-A4-10 | mineur | M | should | Classeur on phone: touch targets well under 44 px, two under WCAG 2.2's 24 px minimum |
| CV-A4-19 | finition | S | should | Presenter mode shows edit hover rings, a hard-to-find quit button, and the panel does not follow the last slide shown |
| CV-A4-21 | finition | S | should | Opening a document lands with the running header cut; « Agrandir » leaves a large blank area |
| CV-A4-23 | finition | S | should | Image credit: French spacing in English captions and a 24 px « Crédit photo » button on phone |
| b3-phone-17 | finition | S | should | Canvas phone ⋯ button has no aria-haspopup or aria-expanded, and one row of its sheet is centred |
| b2-13 | finition | S | should | Phone canvas header: × is shown first but reached last in focus order |

## Continuité : suites cliquables, versions — 13 constats

| Id | Gravité | Effort | Priorité | Constat |
|---|---|---|---|---|
| a3-02 | majeur | M | must | Word, Excel, PowerPoint and translation answers end without clickable next steps, and Bird's own next steps never arrive in production |
| CV-A4-01 | majeur | M | must | Production: no clickable next steps after a document or spreadsheet is created or edited; the model writes them as prose |
| CV-A4-04 | majeur | M | must | A spreadsheet edit breaks the continuity pattern: cell-reference text three times, two undos, no chips, inconsistent cards |
| CV-A4-12 | mineur | S | must | Code canvas chips are website add-ons that make no sense for an app (and lead to a dead end in the demo) |
| A2C-17 | mineur | S | must | Chip grammar: « Ajouter un total de objectif par mois » |
| A2C-13 | mineur | M | should | The answer area shows only « Réflexion… » for 44 s while Bird writes a Word document |
| a3-03 | mineur | M | should | One Word request delivers two identical file cards, and the answer describes internal tool failures |
| CV-A4-15 | mineur | M | should | Production Livrables lists v1 and v2 of an edited document as two identical rows without versions |
| A2C-12 | finition | S | should | An answer with a table gets one next-step chip, where the continuity rule asks for 2-3 |
| a3-09 | finition | S | should | A « Vérifications faites » card follows every module answer, and figure chips replace the module's own next steps |
| a3-07 | finition | S | should | Answers say the chart or map is « ci-dessus » while the card is drawn below the text |
| CV-A4-22 | finition | S | should | Chip and rework labels mix styles and lose context |
| CV-A4-20 | finition | S | should | Deck v2 card shows the cover, not the slide that was just added |

## Reportés (décision ou chantier à part) — 2 constats

| Id | Gravité | Effort | Priorité | Constat |
|---|---|---|---|---|
| a3-01 | mineur | M | should | The administrative procedure module is off in production, so a passport question gets web text with wrong official fees |
| b4-12 | finition | L | should | Cold first visit weighs about 190-200 requests and 1.6 MB (4.3 MB decoded), with long tasks in the first seconds |

## Modules dans les réponses — 17 constats

| Id | Gravité | Effort | Priorité | Constat |
|---|---|---|---|---|
| a3-06 | majeur | S | must | The map card shows raw OpenStreetMap opening hours and an English category in the French interface |
| b3-phone-02 | majeur | M | must | Relation-map card captures vertical swipes on phones (touch-action: none) and its labels render at 6–8 px |
| a5-03 | majeur | M | must | Expanded steps and the checks card show internals: raw tool ids, English text meant for the model, « caractères rendus au modèle » |
| a5-04 | mineur | S | must | Three tools show no real name: two « Outil » and the raw id « birdimage » |
| A2C-14 | mineur | S | must | The answer summary shows internal plumbing: « Recherche d'outils » |
| A2C-04 | mineur | S | must | « Vérifications faites » counts dates and numbers copied from the question, and shows the harness's English line « Today's date: … Results: » as its proof |
| a3-10 | mineur | S | must | The translated-file answer is bare: generic « Outil » activity label, no languages, no preview |
| a3-11 | mineur | S | must | On a phone, attaching a document hides the home title under the message box |
| a3-12 | mineur | S | must | Touch targets are under 44 px on module cards and in the receipt at 360 px |
| a3-13 | mineur | S | must | Weather day tiles and canvas card buttons fail label-in-name, and the tiles send a message without saying so |
| b3-phone-11 | mineur | S | must | Weather card day tiles are 40 px wide at 360 px, and each one sends a new message |
| a3-15 | mineur | S | must | The démarche card and its lead leak French into English and use « (s) » plurals |
| a5-06 | mineur | S | must | French spacing missing in server-provided strings: lines start with « : » in tool descriptions and step previews |
| a5-05 | mineur | S | must | Internal jargon on visible pages: « harnais » (Bird API) and « SearXNG » (search tool) |
| a3-14 | mineur | M | should | The same file card exists in four different designs |
| a3-16 | finition | S | should | Chart card details: legend under the source line, irregular last tick, export buttons stacked on phones |
| b3-phone-21 | finition | S | should | Image cards: credit links 15 px tall, and tapping an image opens the source page instead of a viewer |

## Téléphone et Réglages — 31 constats

| Id | Gravité | Effort | Priorité | Constat |
|---|---|---|---|---|
| b1-01 | majeur | S | must | Phone conversation header: the usage meter sits on top of the title, and tapping the title opens the account dialog |
| b1-03 | majeur | M | must | Phone Réglages: the header ← and system Back leave Settings instead of returning to the section list |
| b3-phone-01 | majeur | S | must | Phone answer menus « Plus d'actions » and « Refaire autrement » have no scrim: the tap that closes them also presses what is under the finger |
| A2C-07 | mineur | S | must | Phone top bar: the « Ce mois » meter squeezes the title to about 10 characters, and the bar changes layout three times per turn |
| b3-phone-09 | mineur | S | must | Top-bar tap targets under 44 px on touch: « Ce mois » meter (40 px tall, every signed-in user), status dot and temporary-conversation button (36×36 in landscape) |
| b3-phone-08 | mineur | S | must | Réglages on a phone: ← and the system back leave Settings instead of returning to the section list |
| b2-10 | mineur | S | must | On a phone, a Réglages section has two different « back » controls |
| b1-04 | mineur | S | must | Réglages: changing Langue or Thème drops keyboard focus to the page body |
| b2-02 | mineur | S | must | Pressing Escape on Réglages, Studio or Empreinte drops keyboard focus to <body> |
| b3-phone-06 | mineur | S | must | The « / » menu is sized on the layout viewport (52vh): with an iPhone-style keyboard it pushes the composer under the keyboard |
| b3-phone-07 | mineur | S | must | Réflexion popover is clipped at the top and covers the top bar on a landscape phone |
| A2C-11 | mineur | S | must | Wide table on a 360 px phone in dark mode: the third column is cut and nothing shows that the table scrolls |
| b1-11 | mineur | S | must | Réglages › Personnalisation: a second panel titled « Personnalisation » overlaps « Votre ton » |
| b1-14 | mineur | S | must | « ✓ Historique enregistré » looks like a navigation item and puts focus on the save-history switch |
| a5-17 | mineur | S | must | Knowledge base limits give a number with no unit: « 3 000 000 de texte par base » |
| b1-08 | mineur | M | should | Phone drawer shows only 5 conversations because permanent rows take most of the height |
| b3-phone-12 | mineur | M | should | Session sheet shows a drag handle, but dragging it does nothing |
| b1-09 | mineur | M | should | Réglages › Données: two near-identical export buttons, and destructive actions scattered outside « Zone sensible » |
| b3-phone-14 | finition | S | should | Conversation title squeezed in the phone top bar (« Quel tem… ») |
| b2-15 | finition | S | should | On a phone the « Ce mois » usage meter is a 40 px-tall touch target, below the project's 44 px rule |
| b3-phone-13 | finition | S | should | Landscape phone: the composer keeps two rows, leaving 204 px of reading height |
| b3-phone-15 | finition | S | should | Welcome dialog in landscape: « Démarrer » opens half cut |
| b3-phone-16 | finition | S | should | Other tap targets under 44 px on secondary phone screens |
| b3-phone-18 | finition | S | should | Phone clutter: desktop-only offers and duplicated controls |
| b3-phone-19 | finition | S | should | « Aller à la fin » ↓ covers card values and buttons on phones |
| b3-phone-20 | finition | S | should | Toast « Présentation prête · Ouvrir » covers the first line of the answer on a landscape phone |
| A2C-25 | finition | S | should | On a phone, the actions under each sent message (copy, keep) are always visible |
| b4-09 | finition | S | should | Phone: tapping an account conversation leaves the drawer open with no feedback while it loads |
| b1-20 | finition | S | should | Desktop Réglages rail keeps « Données » selected at the end of the page while « Compte » is on screen |
| b1-21 | finition | S | should | Réglages › Modèle: a radio group with one option, and deployment jargon |
| a5-16 | finition | S | should | Inaccurate or redundant copy in Réglages and chart sources |

## Robustesse du chat — 9 constats

| Id | Gravité | Effort | Priorité | Constat |
|---|---|---|---|---|
| b4-01 | majeur | M | must | Expired session: the page silently reloads signed out, the unsent draft is lost and no message explains why |
| A2C-02 | majeur | M | must | Summarising three attachments fails: list items 2 and 3 come back empty, then a canned spreadsheet check ignores the other files |
| b4-02 | majeur | L | must | Conversations have no address: Back leaves Bird, Forward opens an empty chat, no deep link, no « open in new tab » |
| A2C-06 | mineur | S | must | After a reload, editing a message says the attachments are kept, but the image is gone and is not sent |
| b4-08 | mineur | S | must | On-device history: opening an older conversation does not make it current, so a reload reopens another one |
| b4-03 | mineur | M | should | Slow network: the first message is lost (phone tap on Send) or waits about 5.5 s with no feedback (desktop Enter) |
| b4-07 | finition | S | should | An interrupted answer still says « Hors ligne » once the network is back, even after a reload |
| b4-13 | finition | S | should | Local demo: the API view logs a 404 console error |
| A2C-22 | finition | S | should | A 320x200 image is refused with a red card and no way forward, and the wrapped error line starts with « · » |

## Cadre du chat (bureau) : barre, panneau Session, toasts, focus, accessibilité — 35 constats

| Id | Gravité | Effort | Priorité | Constat |
|---|---|---|---|---|
| A2C-01 | majeur | S | must | The Session panel opens by itself during a plain answer, shows sandbox, VM and API-key jargon, then closes and shifts the layout |
| b1-06 | majeur | S | must | Session panel in dark theme: the green « +116 » line count fails contrast (3.82:1) |
| b2-03 | majeur | S | must | With the canvas open at 1280 px, the top-bar chips are cut to « Livr… 1 » and « Empr… ≈ 0,0… » |
| CV-A4-03 | majeur | S | must | Chat top bar collapses to half-words when a canvas is open; with « Agrandir » the title drops to 30 px (regression) |
| b2-01 | majeur | M | must | After deleting a conversation, « Annuler » cannot be reached by keyboard in time, and its toast closes even while it has focus |
| A1-13 | mineur | S | must | The Session panel opens by itself after a visitor's first tool answer |
| A2C-08 | mineur | S | must | Accessible names do not contain the visible text (« Ce mois », the profile button, FR and EN) |
| a5-11 | mineur | S | must | The visible label « Ce mois » is not in the button's accessible name, and the monthly block is labelled « Aujourd'hui » |
| b1-17 | mineur | S | must | Several accessible names don't contain the visible text (WCAG 2.5.3), and the phone Session sheet uses invalid roles |
| A2C-09 | mineur | S | must | The version pager ‹ › jumps out of view after a click, and focus lands on an off-screen button |
| A2C-15 | mineur | S | must | A workbook card that arrives late pushes the answer's actions down at the end of the turn (CLS 0.105) |
| A2C-18 | mineur | S | must | After deleting a conversation on a phone, focus goes into the search text field |
| b1-07 | mineur | S | must | After archiving or deleting a conversation, focus jumps to the search field, which raises the phone keyboard |
| A2C-19 | mineur | S | must | The « supprimée · Annuler » toast covers the bottom of the open phone drawer |
| b1-19 | mineur | S | must | Undo toasts cover the bottom of the open drawer on phone and the first message on desktop |
| CV-A4-16 | mineur | S | must | Toasts sit on top of what the user is reading (canvas status, document table, grid, first line on phone) |
| b1-15 | mineur | S | must | Sidebar search: message hits show raw Markdown, and identical titles can't be told apart |
| b1-16 | mineur | S | must | History grouping: after « 7 derniers jours », everything goes into one « Plus ancien » bucket |
| b2-04 | mineur | S | must | The « Dépôts Git » popover stays open after Tab leaves it, and Escape no longer closes it |
| b2-05 | mineur | S | must | Pressing Tab in the model menu closes it and drops focus to <body> |
| b2-08 | mineur | S | must | The sidebar save status inserts a new role=status region on every save: 11 during one exchange |
| b2-09 | mineur | S | must | Only the first verified figure in an answer is in the Tab order; the others need arrow keys, with no hint |
| b4-04 | mineur | S | must | History list jumps 60 px about 2 s after it appears (late « Nouveau projet » block): the row under the finger changes |
| b4-05 | mineur | S | must | Answer « ⋯ » menu: the « Réécrire… » submenu opens under the composer (last choices hidden) and the menu slides under the canvas |
| b4-06 | mineur | S | must | First screen (desktop): the Send arrow sits next to « + Outils » for 1-3 s, then jumps 540 px; the model pill and sidebar icons also shift |
| b2-06 | mineur | M | should | Several controls' accessible names do not contain their visible words (WCAG 2.5.3, label in name) |
| b1-22 | finition | M | should | Conversation top bar crowds the title: line-count chip, Livrables and Empreinte; with the canvas and Session rail open, only 6 letters of the title remain |
| b4-10 | finition | S | should | Offline toast covers the top of the conversation and, with the canvas open, sits over the canvas toolbar |
| b2-12 | finition | S | should | Citation superscripts are announced as « Sources 1 », « Sources 2 » |
| b2-14 | finition | S | should | The sidebar landmark, the conversation list and the menu button are all named « Conversations » |
| b4-11 | finition | S | should | Signed-in load flickers: footer « Sur cet appareil » -> « Menu du profil » -> account, top bar « Connexion au modèle… », text-only list loading |
| A2C-20 | finition | S | should | The line under every answer shows developer numbers: total tokens including the prompt, and tokens per second |
| A2C-21 | finition | M | should | The composer carries expert controls: a « Dépôts Git » button, the reasoning level twice, and six unlabeled bird icons |
| A2C-23 | finition | S | should | axe: the composer textarea has role=combobox, and heading levels skip |
| a5-13 | finition | S | should | Model names are spelled three ways: « Bird35B », « Bird 35B Fast », « Bird S 4B » / « Bird S » |

## Vérité : règles de marque, sources, chiffres, titres — 11 constats

| Id | Gravité | Effort | Priorité | Constat |
|---|---|---|---|---|
| a5-01 | majeur | S | must | The chat names the base model and where it runs when asked « Quel est ton modèle de base ? » |
| A2C-03 | majeur | S | must | A web answer lists « Sources » Bird never read (an Insee URL, a Les Échos article) next to « 1 page lue » |
| A1-04 | majeur | M | must | Image request without an account: no « images with a plan » card; Bird draws a rough SVG and recommends another AI image generator |
| a5-02 | majeur | S | must | The Empreinte comparison says « Énergie économisée » in green when Bird used 5.4 times more |
| a3-04 | majeur | S | must | The Consommation panel shows two contradictory emission figures for the same answer, up to 16 times apart |
| a5-09 | mineur | S | must | The receipt shows the same emissions twice in two units, with mixed label case and jargon |
| A2C-10 | mineur | S | must | Chinese characters inside a French answer: « un instrument正确 réglé » |
| A2C-05 | mineur | M | should | Conversation titles are never summarised in production: the sidebar is a column of cut questions ending in « … » |
| a3-05 | mineur | M | should | A chart request failed on the first try: a statistics timeout became 74 s of web searches and a meaningless answer |
| a3-08 | mineur | M | should | The answer text repeats entity cards and contradicts them |
| a3-17 | finition | S | should | Demo answers contradict their own cards |

## Vocabulaire et typographie (passe finale) — 3 constats

| Id | Gravité | Effort | Priorité | Constat |
|---|---|---|---|---|
| a5-07 | mineur | M | should | The remote execution machine has seven names, and one string says Bird has none |
| a5-14 | finition | S | should | The same thing has two names depending on screen or width |
| a5-15 | finition | S | should | Apostrophes and thousands separators are mixed on the same screens |
