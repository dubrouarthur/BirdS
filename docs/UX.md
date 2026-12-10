# Bird — journal UX

Chaque lot d'améliorations de l'interface, avec ce qui a changé, pourquoi, et les chiffres mesurés avant / après sur
les mêmes scripts (serveur de démo, Playwright, captures à deviceScaleFactor 1 regardées une à une).

## Design system (02/12/2026)

Référence : la sobriété éditoriale d'OpenAI (composer, barre latérale) et la netteté des panneaux d'AI Studio
(réglages, contrôles segmentés), sans copier leurs éléments ; le logo de Bird (l'oiseau à deux ailes) reste le nôtre.
Tout vit en jetons dans `:root` en tête de `birds/web/static/app.css` ; les feuilles de modules les utilisent.

### Jetons

| Famille | Jetons | Règle |
| --- | --- | --- |
| Couleur | `--bg` #FAFAFC / #0D0D10, `--surface` #FFF / #141418, `--surface-2`, `--raised`, `--ink` #0D0D10 / #F4F4F5, `--ink-2`, `--muted` #52525B / #A1A1AA, `--line` #E4E4E7 / #27272A, `--line-strong`, `--control-line` (3:1), `--accent` #1D4ED8 / #93C5FD, `--primary` | 60 / 30 / 10 : fond, surfaces et traits, puis l'accent cobalt pour les chiffres clés, l'emphase, les liens et le focus seulement. Le vert (`--eco`) est réservé à l'empreinte. |
| États | `--hover` (encre à 5 %), `--pressed` (9 %), `--selected` (7 %) | Une teinte de l'encre posée sur n'importe quelle surface : le survol, l'appui et la sélection se lisent pareil en clair et en sombre. |
| Rayons | `--radius-s` 8, `--radius` 12, `--radius-l` 16 ; 24 pour la zone de saisie seule | Boutons, lignes de menu, champs : 8. Cartes, menus, toasts : 12. Dialogues, feuilles : 16. Pastilles 999 px réservées aux interrupteurs, barres de progression, compteurs et suites proposées. |
| Espacement | `--sp-1` 4 · `--sp-2` 8 · `--sp-3` 12 · `--sp-4` 16 · `--sp-5` 24 · `--sp-6` 32 · `--sp-7` 48 | Rien entre deux pas ; une carte respire à 16-24 px. |
| Élévation | `--shadow` (cartes posées, zone de saisie), `--elev` (tout ce qui flotte : menus, dialogues, toasts, pop-overs du canevas) | Un trait de 1 px + une ombre très douce ; jamais de halo ni de lueur. |
| Typo | `--display` Plus Jakarta Sans 600-700, `--track` -0.025em, `--track-tight` -0.03em, `text-wrap: balance` ; `--sans` DM Sans ; `--fs-xs` 12 · `--fs-s` 14 · `--fs-m` 16 · `--fs-l` 20 · `--fs-xl` 28 | Corps de réponse 16 px / 1.65, colonne ≤ 46rem ; chiffres en `tabular-nums` ; `--serif` ne sert plus qu'aux documents et diapositives (polices du fichier). |
| Mouvement | `--dur-1` 120 ms (survol), `--dur-2` 200 ms (ouverture), `--dur-3` 320 ms (entrée de page), `--ease`, `--ease-out` | Survol : couleurs et bordures seulement, rien ne se soulève. Appui : le bouton cède (`scale(0.97)`). Entrées : un tour, une carte, une suite proposée arrivent en fondu levé (transform et opacity seulement). Tout s'arrête sous `prefers-reduced-motion`. |

### Composants

- **Boutons** (`.btn`) : 8 px, 500, 14 px. Primaire `.btn-primary` encre sur blanc (inversé en sombre) ; secondaire
  `.btn-outline` surface + trait `--line` ; discret `.btn-quiet` / `.btn-chip` sans bord, état `--hover`. Envoi :
  rond de 36 px, encre.
- **Barre latérale** : lignes de 36 px, rayon 8 ; « Nouvelle conversation » est une ligne comme les autres ; la
  conversation ouverte en `--selected` (gris neutre, jamais teinté de bleu) ; titres de section en micro-label.
- **Zone de saisie** : trait `--line-strong`, ombre douce, rayon 24 ; au focus le trait prend une touche de cobalt,
  un liseré de 3 px à 7 % d'accent et l'ombre `--shadow-lg` (passe mouvement du 10/12) ; l'anneau clavier reste sur les boutons ; « + Outils » et le choix du niveau sont des boutons discrets.
- **Barre du haut** : modèle, Livrables, Empreinte en boutons fantômes neutres ; le point du modèle dit son état
  (vert prêt, ambre réveil, cercle vide en pause).
- **Menus flottants** (« / », modèle, ⋯, pop-overs du canevas, photo) : trait + `--elev`, rayon 12, lignes de 40 px
  en rayon 8, icônes monochromes, raccourci en mono 12 px à droite.
- **Cartes** : trait 1 px, rayon 12, 16-24 px de marge, pas d'ombre lourde, jamais une carte dans une carte ;
  survol = trait plus marqué et fond à peine grisé, rien ne bouge.
- **Contrôle segmenté** (`.segs` / `.seg`) : rail `--surface-2`, segment choisi posé en `--raised` avec un trait.
- **Réglages** : sections `.panel` (24 px, titre display 16 px), champs de 40 px rayon 8, choix `.mode` dont la
  sélection est un trait d'encre de 2 px (pas de fond bleu).
- **Micro-labels** (`.eyebrow`, `.tag`, `.badge`, titres de tableaux) : 12 px, casse de phrase, `--muted`, sans
  boîte ; un avertissement garde sa couleur de texte, jamais une pastille ; séparateur `·`.
- **Réponses** : titres en display avec l'interlettrage du système, citations avec un filet de 1 px, encadrés en
  carte à trait (seuls l'icône et le libellé portent la couleur du sens), tableaux à filets, bulle de l'utilisateur
  grise neutre (rayon 20).
- **Suites proposées** (`.chips-row .mchip`) : arrondi doux, trait à 3:1 neutre, sans glyphe « ↳ ».
- **Toasts et dialogues** : encre pleine, rayon 12 ; dialogues rayon 16, titre display 20 px.
- **Interrupteur** (`.switch` > `.switch-track` > `.switch-thumb`, `role="switch"`, `aria-checked`) : piste 36×20,
  `--control-line` éteint (3:1 sur la page), `--accent` allumé, pouce de 16 px qui glisse en `transform`
  (`--dur-1 --ease`), anneau `:focus-visible`, state layers `--hover` / `--pressed` autour de la piste, 44 px à
  toucher (`::before`), `forced-colors` (`CanvasText` / `Highlight`). Sa ligne entière peut être l'étiquette (cartes
  d'outils du Studio : un clic n'importe où sur la carte bascule).
- **Pop-over** (menu de l'agent dans la zone de saisie, ⋯ et couleur du Studio) : attribut `popover` (couche du
  dessus, jamais rogné par un conteneur qui défile), placé depuis le `getBoundingClientRect()` du déclencheur et
  borné à 16 px de l'écran, ouvert vers le haut puis retourné s'il manque la place ; feuille du bas sous 560 px.
  Un seul `AbortController` pour ses écouteurs (Échap, clic dehors, redimensionnement) ; rôles `menuitem` /
  `menuitemradio`, flèches, Début et Fin ; le focus revient au déclencheur.

### Mesures (02/12/2026, serveur de démo)

- Charge statique : 2 089 051 → 2 079 512 octets (−9,5 kB) ; `app.css` 233 828 → 225 014 octets, malgré les jetons
  ajoutés (règles mortes retirées, surcharges « passe » fusionnées dans leur composant).
- Captures avant / après (1440 et 360 px, clair et sombre : accueil, menu « / », menu du modèle, graphique, carte,
  présentation dans le canevas, Empreinte, Réglages) regardées une à une.
- e2e : `home_quick`, `ux_pass`, `footprint` (avec `--demo-energy`), `brand` (ONLY=chat) passent ; pytest complet
  vert hors l'échec connu du bac à sable (DNS, `test_quota_api`).

### Passe mouvement et profondeur (10/12/2026)

Demande : une interface « plus belle, plus dynamique, plus attrayante », au niveau de ChatGPT / Claude. Sans
ajouter d'élément à l'écran, sauf la phrase de marque :

- Accueil : « Rapprocher les besoins de l'énergie disponible » (EN « Bringing needs closer to available energy »)
  en pastille discrète au-dessus du titre, sur un lavis cobalt très doux (deux dégradés radiaux à 8-12 %, peints une
  fois, déplacés par `transform` en 16 s). Exception assumée au « pas de halo » : c'est la marque, pas une métadonnée.
- Fil : le dernier tour arrive en fondu levé (8 px) ; la première carte d'une réponse en cours aussi (Web Animation
  dans `delight.js`, jouée une fois : la réponse est redessinée autour de ses cartes à chaque étape, ce qui
  relancerait une animation CSS — mesuré : 1 entrée par carte au lieu de 3-4) ; le curseur du flux respire au lieu
  de clignoter.
- Suites proposées : la rangée fantôme est balayée d'une lumière (`transform`), puis les puces arrivent l'une après
  l'autre (60 ms).
- Zone de saisie : liseré cobalt au focus ; la flèche d'envoi grandit quand il y a quoi envoyer ; boutons, puces,
  lignes de menu cèdent à l'appui ; « Aller à la fin » apparaît en fondu ; le menu du modèle tombe de sa pastille ;
  un fondu de 20 px au-dessus de la zone de saisie (la réponse glisse dessous au lieu d'être coupée).
- Sombre : la bulle de la personne a un liseré à 7 % d'encre.
- Captures 360 et 1280 px, clair et sombre, FR et EN (accueil, focus, flux, réponse, menu du modèle, suites)
  regardées avant / après ; sous `prefers-reduced-motion`, `document.getAnimations()` est vide sur l'accueil.

<<<<<<< HEAD
### Lot B : accueil, zone de saisie, navigation, réglages (10/12/2026)

Audit UI/UX en trois volets (cœur du chat, canevas, navigation et réglages) puis trois lots ; celui-ci couvre
l'accueil, la zone de saisie, la barre du haut, la barre latérale et les Réglages.

- Accueil : le titre de marque et la zone de saisie centrés ensemble ; une seule rangée de 5 puces sous la zone
  (Présentation, Site & mini-app, Brief du matin, Recette, Plus d'outils ; 2 × 2 sur téléphone), le reste dans
  « Plus d'outils » et « / » ; les illustrations seulement à la première visite.
- Un seul contrôle du modèle, dans la zone de saisie (où Bird répond, puis le niveau de réflexion en ligne qui
  ouvre sa liste) ; dans la barre du haut, un simple point d'état, neutre (anneau) tant que `/api/health` n'a pas
  répondu, jamais « en ligne » en démo.
- Barre latérale : une ligne de profil en bas (initiales et nom, ou « Sur cet appareil ») qui ouvre un menu
  (compte, Réglages, Empreinte, Studio et MCP, Raccourcis sur un écran à clavier, À propos, Se déconnecter) à la
  place des cinq lignes du pied ; « Nouvelle conversation » toujours là ; recherche avec un bouton d'effacement
  discret, une ligne vide qui nomme la requête, les correspondances dans le texte des messages avec un extrait.
- Menu ⋯ d'une conversation : un pop-over ancré qui s'ouvre vers le haut près du bas de l'écran, une feuille en bas
  sur téléphone ; « Supprimer » en dernier, en rouge, après un séparateur ; plus aucune ligne poussée.
- Réglages en sections (Général, Personnalisation, Modèle, Données, Compte) : rail à gauche sur bureau (il suit le
  défilement), liste puis sous-page sur téléphone ; le nom de la page dans la barre du haut ; « Zone sensible » en
  fin de Données ; `#reglages-perso`, `-modele`, `-donnees`, `-compte`, et `hashchange` sur une page déjà ouverte.
- Raccourcis : Ctrl/⌘+K cherche, Ctrl/⌘+Shift+O démarre une conversation (les anciens restent en alias), ⌘ sur Mac.
- Zone de saisie sur téléphone : une seule disposition `[+] [Auto] … [Démo] [envoyer]`, vide, en conversation ou
  pendant la frappe ; le « + » ouvre fichier, photo et outils ; une ligne de prudence de 12 px, les liens légaux à
  la première visite seulement (sinon dans le menu). « Conversation temporaire » passe dans le menu du modèle sur
  téléphone ; la pastille Empreinte dit « Empreinte » (et le chiffre quand il y en a un).
- Mur de quota : les puces et la ligne Bird local, désormais sous la zone de saisie, s'effacent aussi.
- Corrigé à la relecture dans le navigateur : la feuille ⋯ d'un téléphone restait ouverte (et son voile bloquait
  « Annuler ») après « Supprimer » ; Échap ferme d'abord un menu flottant, quel que soit le focus ; le « + » d'un
  téléphone compte toutes les pièces jointes ; Précédent / Suivant vers l'espace du Studio (`#studio/agent/…`)
  gardent leur adresse (le nouvel écouteur `hashchange` laisse ces entrées à `conversation.js`) ; le rail garde
  « Données » marqué en fin de page ; la recherche restreinte (« + Outils ») met aussi son point sur le « + » d'un
  téléphone, où « Outils » vit désormais.
- Après la fusion de `claude/hopeful-cray-drzc5i` (connaissances, import d'historique, connecteurs, bouton git) :
  « Connaissances » entre dans le menu de profil, l'import ChatGPT / Claude dans Données, les connecteurs dans
  Modèle ; `chat_ux` et `connectors_chat` vont à la bonne section sur téléphone (`settingsSection`) et passent
  (`chat_ux` avec `BIRD_DEMO_DELAY=3`, comme l'indique son en-tête : sans ce délai la réponse de démo peut finir
  avant la modification d'une puce de la file, une course de minutage qui passe en relançant). Charge statique après fusion : 5 232 282 octets (plafond
  5 233 000).
- Limites connues, hors de ce lot (déjà en échec sur 52d1076) : « Aller à la fin » n'est pas centré sur téléphone
  (`chat_mobile_audit` jump) et peut couvrir un bouton d'une carte ; `conversation` R14-R16, `conversation_pass2`,
  `platform_audit4` (puce « Version 2 »), `chat_audit4` (liens légaux EN) ; `first_screen_css.mjs --check` signale
  des décalages d'index dus au bouton Partager inséré à l'arrivée de views.js (même volume sur 52d1076, 1 960
  lignes, contre 1 478 ici ; comparés par chemin, 0 écart).
- Charge statique +62,6 kB (app.css +16,7, first-screen.css +9,9, app.js +10,2, views.js +9,5, model-picker.js
  +6,5, chaînes +4,4, index.html +3,4) ; first-screen.css régénéré.
- Tests : e2e `uiux_batch_b` (nouveau, 90 vérifications : accueil centré, rangée de puces, zone de saisie stable,
  Ctrl+K, recherche vide, menu ⋯, menu de profil, raccourcis, Réglages en sections, `#reglages-donnees` sur page
  ouverte), e2e mis à jour pour la nouvelle disposition (`home_quick`, `personal`, `chat_mobile_audit`,
  `chat_audit4`, `lot3`, `conversation`, `studio` et l'aide `navTo` de `nav-ui.js` pour les entrées du menu de
  profil).
=======
### Passe fil et réponse (10/12/2026, lot A de l'audit UI/UX)

Audit du fil et de la réponse à 360 et 1280 px, clair et sombre, FR et EN ; principes seulement, rien de copié :

- Statut en mots simples : « Réflexion… » pendant, « A réfléchi 6 s » après (EN « Thinking… », « Thought for 6 s »),
  en graisse normale ; le nom de l'oiseau n'est plus que la seconde partie, discrète (« Précis · Faucon »).
- Un seul résumé de réponse, `action · n sources · durée ›`, pour une réflexion, une recherche, une fiche, un document
  lu ou un mail ; une durée sous 0,5 s n'est jamais affichée (plus de « 0,0 s ») ; une réflexion déjà chronométrée ne
  répète pas de seconde durée.
- « Relancer » dit ce que fait chaque option (« Réponse plus courte — L'essentiel, environ deux fois plus court »,
  « Réfléchir plus »…), l'oiseau en second.
- Niveau de réflexion : Auto + Rapide, Précis, Approfondi ; Instantané et Endurance sous « Plus » ; pas de reste de
  survol au toucher (`@media (hover: hover)`).
- Fin de tour au téléphone : on suit jusqu'au vrai bas si la personne n'a pas défilé ; le fil est rembourré de la
  hauteur de la zone de saisie + 16 px (`ResizeObserver`) ; « ↓ » caché quand le dernier tour est visible.
- Suites proposées : plus de pastilles grises d'attente ; la rangée arrive en fondu une seule fois (réponse écrite
  dans la page), ligne d'énergie au-dessus, sans saut, coupée sous `prefers-reduced-motion`.
- Notifications réseau à clé : « De nouveau en ligne » remplace « Hors ligne », une seule à la fois, hors du texte.
- Plus de « [logo] Bird » au-dessus des réponses ; 24-32 px entre question et réponse.
- Un échec = une alerte : la carte d'erreur ; la liste des étapes demandées au-dessus devient grise et repliée.
- Code : fondu au bord droit quand il déborde, retour à la ligne par défaut sous 480 px.
- Tableaux : barre au survol ou au focus (toujours au toucher, icônes seules), CSV et Excel sous « Télécharger ▾ ».
- Les tours relus au rechargement ne rejouent plus leur entrée.
- Mesures : charge statique 4 720 352 → 4 737 334 octets (+17,0 kB, plafond 4 738 000) ; e2e `answer_summary` (100
  vérifications), `reflexion`, `answer_content` (188) verts ; `followups` (recherche : 1 suite) et `answer_menu`
  (branche gardée sur l'appareil) en échec à l'identique sur la base ; `nextsteps` : Tab part de la ligne d'énergie,
  désormais au-dessus des puces (seul l'échec connu de la base reste).
>>>>>>> batch-A-thread-answer

### À faire / à ne pas faire

- À faire : un jeton plutôt qu'une valeur ; `--hover` / `--selected` pour tout état sur fond transparent ; une icône
  monochrome `--ink-2` ; l'accent pour l'action ou le chiffre qui compte.
- À ne pas faire : dégradés néon, halos, pastilles colorées sur des métadonnées, points décoratifs qui clignotent,
  bordures gauches épaisses et colorées, préfixes `// 01`, scores inventés, capitales espacées, boîtes en pointillés
  pour une simple note, sérif dans l'interface.

## À propos › « Bird dans mon entreprise » (07/12/2026)

Une section d'« À propos » (vue de l'app, `#a-propos`) pour donner envie d'avoir un petit modèle dans son entreprise,
placée après « Énergie ». Code : `company.js`, textes `company-i18n.js` (clés `biz.*`, FR / EN), règles dans `app.css`
(« Bird dans mon entreprise »), insertion dans `views.js` `renderAbout`.

- **Contenu.** Surtitre « Pour les entreprises · conçu en France », titre, accroche « Un petit modèle, à la taille de
  votre entreprise. », six atouts avec une icône du jeu de l'app (données sous contrôle, installé où vous voulez, coût
  bien inférieur, sobre et vif, à votre façon, fiable sources à l'appui), « En trois étapes » (on en parle, un pilote
  sur vos cas, Bird chez vous), trois cas à essayer (les puces de l'accueil : réponse client, compte rendu, tableau de
  suivi ; chacun ouvre une **nouvelle** conversation, comme la démo de protection), un seul bouton.
- **Rien d'inventé.** Chaque phrase reprend une promesse déjà publiée (`site/entrainer.html`, `site/index.html`
  « Pour les entreprises », `press/messages-cles-faq-fr.md`, « À propos » existant) : ni client, ni chiffre, ni prix, ni
  certification. La sobriété renvoie à la page Empreinte (« Voir l'empreinte, chiffres sourcés ») plutôt que de citer
  un nombre.
- **Appel à l'action.** « Entraîner Bird sur vos tâches ↗ » ouvre la page du site (`/a-propos/entrainer`,
  `/a-propos/en/training`, même origine, nouvel onglet). Sans site sur le déploiement : pas de bouton, les trois cas
  restent. Aucune adresse n'est écrite dans l'app : le contact passe par le site (`CONTACT_EMAIL` de `site/config.js`).
- **Bêta fermée.** Bird local est sur invitation : la section ne propose ni lien ni commande d'installation ; le
  déploiement chez l'entreprise « se met en place avec l'équipe Bird ».
- **Accès.** Bouton « Bird dans mon entreprise » en haut d'« À propos » (fait remonter la section, titre focalisé) et
  adresse `#a-propos-entreprise`, à partager. Rappel : sur un déploiement avec le site, l'entrée « À propos » du menu
  ouvre le site ; la vue de l'app reste accessible par son adresse.
- **Mise en page.** Une carte, 1 colonne à 360 px, 2 colonnes d'atouts et 3 d'étapes / de cas dès que la carte fait
  34 rem (requête de conteneur) ; jetons de couleur seulement (clair / sombre), aucune animation, cibles de 44 px au
  toucher, titres h3 › h4 › h5.
- **Tests.** `tests/js/about-company.test.mjs` (parité, mots interdits, CTA, ordre) et
  `tests/e2e/about_company.spec.js` (360 et 1280 px, clair et sombre, FR et EN : 171 vérifications, Précédent / Suivant compris, captures regardées).
- **Sur le site.** L'entrée « À propos » ouvrant le site en production, le même message est sur l'accueil du site
  (`site/index.html`, `site/en/index.html`, section `#entreprises`) : titre, promesse, six atouts, trois étapes, bouton
  vers « Entraîner Bird », avec les composants du site (`.cards`, `.card`, `.ico` ; aucune règle CSS ajoutée, donc le
  poids des autres pages ne bouge pas). Texte de référence dans `site/COPY.md`, poids remesurés (206 Ko / 205 KB),
  tests `tests/test_site_company.py`.

## Pendant que Bird travaille (07/12/2026)

Demande : « Améliore UI et UX quand Bird est encore en train de réfléchir ». Trois sessions réelles ont servi de
référence : un tour de 50 s qui affichait six étapes dont cinq recherches presque identiques (« nouvel essai · plus
précis ») et une fiche « 1 sur 3 faites » ; deux « échec » de suite pour un refus interne ; une réponse qui semblait
finie puis repartait en relecture. Code : `activity-data.js` (règles pures, testées), `activity.js` (la ligne),
`turns.js` (la liste des étapes), `plan.js`, styles en fin de `answers.css`, mots `act.*` dans `i18n.js` (FR / EN).

**Ce que l'audit a montré** (six séquences rejouées, 1 280 px clair et 360 px sombre, `tests/e2e/thinking.spec.js`) :

- l'indication « en ce moment » changeait de place : sous la réponse quand Bird écrivait, absente pendant un outil
  (seul un petit cercle tournait au bout de la ligne de l'étape), en bas de la liste entre deux outils ;
- la liste des étapes s'ouvrait toute seule et grandissait : neuf lignes égales pour cinq recherches, deux refus et
  deux pages, un écran entier à 360 px, la ligne d'état poussée sous la zone de saisie ;
- deux croix rouges pour un appel que le harnais avait écarté lui-même, sans rien que la personne puisse y faire ;
- pendant la recherche de complément, plus aucun mot sur la relecture : le premier jet restait seul à l'écran ;
- la réflexion apparaissait comme un pli fermé « Réflexion » au-dessus d'une autre ligne d'état ;
- le chronomètre tournait dès la première seconde ; rien de rassurant avant 25 s ;
- trouvé au passage : un tour terminé avec une fiche d'étapes complète, des outils et aucune réflexion ne
  s'affichait plus (`workLine` lisait `"".dataset`) ; corrigé.

**Ce qui change.**

- **Une seule ligne d'activité**, toujours au même endroit (juste sous « Bird », avant la fiche et la réponse), qui
  dit en clair ce que Bird fait maintenant : « Bird prend son vol en Faucon… », « Recherche : TotalEnergies résultat
  net 2024… », « Lecture : totalenergies.com… », « Lecture de 2 pages… », « Bird lit les résultats et rédige… »,
  « Relecture de la réponse… », « Recherche complémentaire : … ». Un point qui respire (immobile avec
  `prefers-reduced-motion`), le texte qui change en fondu, une ligne discrète réservée dessous (« 5ᵉ recherche ·
  nouvel essai · autre langue », « À compléter : 2021 · 2020 ») : rien ne bouge quand elle se remplit. L'élément est
  construit une fois par tour puis mis à jour en place : le point ne saccade pas, le focus et l'état ouvert restent.
- **Le temps écoulé** ne s'affiche qu'après 8 s. Après 20 s, une phrase vraie selon ce qui tourne (« Bird y
  réfléchit toujours… », « Toujours en cours : Bird attend ce résultat… », « Bird termine sa relecture… ») ; après
  60 s, « Le bouton Arrêter reste disponible à tout moment ». Le bouton Arrêter ne quitte jamais la zone de saisie.
- **Étapes regroupées, fermées par défaut.** Les recherches (ou lectures de pages) qui se suivent font une ligne :
  « 5 recherches » et la dernière requête ; ouverte, chaque recherche sur sa ligne avec sa note « nouvel essai ·
  plus précis ». Un refus interne (`info.internal`, posé par `backends._step_event` quand la décision du harnais est
  « rejected ») devient une ligne grise « Graphique : non retenu pour cette demande (2 essais) », jamais une croix ;
  il ne coupe pas le groupe. Une vraie panne de fournisseur reste visible, avec la phrase calme du serveur
  (« lesechos.fr — La page n'a pas répondu à temps ») et une marque grise.
- **Réflexion** : les dernières pensées en résumé lisible sous la ligne (encre normale, trois lignes au plus, sans
  balises ni puces) ; le texte entier à l'ouverture.
- **Fiche d'étapes demandées** : une ligne compacte pendant le tour (« 2 / 3 », une petite barre, l'élément en cours
  nommé seulement quand le harnais l'a vu démarrer) ; la liste à un clic ; ouverte d'elle-même seulement si le tour
  finit incomplet.
- **Passage à la réponse** : au premier mot, la ligne se replie en un résumé (« A réfléchi 12 s · 5 recherches ·
  1 page lue ») qui se rouvre ; les sources s'y ajoutent quand la réponse est là (jamais devinées) ; une réponse
  rapide ne garde aucune ligne. Le tour terminé garde les mêmes mots au même endroit. La réponse n'est jamais grisée ;
  le « Premier jet » reste nommé, sous la ligne « Relecture de la réponse… ».
- **Lecteur d'écran** : une seule zone polie (`#live`) ; une annonce par changement de nature (une recherche, puis
  une lecture, la relecture, la réponse), jamais une par recherche.

Rien n'est inventé : chaque mot vient d'un événement du flux (`reflexion`, `step`, `plan`, `delta_reset`, `delta`).
Le tour d'une équipe (Mode Agent) et le réveil du modèle gardent leurs propres lignes.

**Mesures** (séquence « recherches », serveur de démo, flux rejoué) :

| | avant | après |
| --- | --- | --- |
| lignes visibles pendant le tour (5 recherches, 2 refus, 2 pages) | 9 étapes + l'état | 1 ligne + 1 note |
| hauteur prise à 360 px | plus d'un écran | 2 à 3 lignes |
| croix rouges pour un refus interne | 2 | 0 |
| places de l'indication « en ce moment » | 3 | 1 |
| annonces au lecteur d'écran pour 5 recherches | 5 | 1 |

Tests : `node --test tests/js/activity.test.mjs` (regroupement, choix de la phrase, résumé, attente longue, fiche),
`tests/e2e/thinking.spec.js` (six séquences, captures à regarder), `tests/e2e/errors_waits.spec.js`,
`tests/test_tools_reliability.py` (le drapeau `info.internal`).

*EN summary.* While Bird works, one activity line right under its name says what it is doing now; searches fold into
one row, an internal refusal is a quiet note (never a red failure), the plan is one compact progress line, and the
line folds into a summary (“Thought for 12 s · 5 searches · 1 page read”) when the answer starts to write. The
elapsed time shows after 8 s, a truthful “still running” line after 20 s.

### Suites du 07/12 : revue de la ligne d'activité, réflexion en direct, passe d'interface

**Revue (points vérifiés dans le navigateur, puis corrigés ; `tests/e2e/thinking.spec.js` séquences 7 à 9).**

- **État ouvert.** Le détail ouvert par la personne se refermait si un événement du flux arrivait entre son clic et
  l'événement `toggle` (asynchrone). L'état est maintenant retenu au clic (`activity.js`, et le même correctif pour
  les plis des tours terminés dans `turns.js`).
- **Focus clavier.** Le focus posé sur la ligne d'activité tombait sur `<body>` à la fin du tour. La ligne du tour
  terminé (étapes, réflexion) porte le même repère (`data-act="work"`) : le focus y passe ; pendant une demande
  d'accord, il va sur la question, comme avant.
- **Après un accord.** La ligne revenait avec l'ancien départ (« 46 s », « Bird y réfléchit toujours… » tout de
  suite) : le départ de l'attente est remis à zéro avant le premier dessin (`runTurn`).
- **Le mot juste.** « A réfléchi 12 s » comptait aussi le réveil du serveur, les outils et un premier jet. Le résumé
  dit « **A travaillé** 12 s » (« Worked for 12 s ») dès que ce temps contient des outils ou un premier jet relu, et
  « A réfléchi » seulement pour une réflexion pure ; le réveil du serveur n'est plus compté
  (`activity-data.js beforeAnswer`).
- **Tableur.** Ctrl/⌘+B dans la grille mettait en gras *et* repliait le panneau latéral du chat : un raccourci déjà
  pris par un module n'est plus rejoué par la page. Voir aussi `docs/SPREADSHEET.md` (onzième plage, puce du panneau).

**Réflexion en direct.** Le serveur envoie la réflexion pendant qu'elle s'écrit (`reasoning_live` : `start`, puis
des morceaux de quelques mots). La ligne d'activité en montre les **trois dernières lignes** (la pensée la plus
récente en bas, les plus anciennes sortent par le haut), en encre normale, sans balises, puces ni code
(`thinkingTail`), dans une hauteur réservée dès le premier mot : rien ne bouge quand le texte grandit. Un seul
redessin par image, au plus toutes les 150 ms ; aucun effet animé ; le texte en direct est caché aux lecteurs
d'écran (l'annonce « Réflexion… » suffit). Il est transitoire (`turn.thinkingLive`) : jamais enregistré ni
synchronisé, effacé dès que la réflexion entière (`reasoning`, la seule que le tour garde), la réponse, une erreur
ou Arrêter arrive. Un serveur qui n'envoie pas `reasoning_live` donne exactement l'affichage d'avant. Le mode démo
envoie aussi ces morceaux.

**Trace « Réflexion » (10/12/2026).** Chaque réflexion finie arrive aussi à sa place (`thought` : `at`, le numéro de
l'étape qu'elle précède, `content`, `seconds`) et se range dans la frise des étapes : réflexion → recherche →
réflexion → lecture → réflexion, chacune repliable avec sa durée, gardée avec le tour (`turn.thoughts`). Quand la
frise porte les réflexions, le bloc « Réflexion » séparé n'est plus dessiné. Mesures et captures :
`docs/measures/thinking-35b-2026-12-10.md`. Le menu des modèles ouvre aussi **« Comparer les modèles »** (la même
question à deux modèles, côte à côte, avec les chiffres du serveur).

**Passe d'interface** (parcours principal, 1 280 px clair et 360 px sombre : accueil, menu Outils, réponse courte,
réponse longue avec fiche, sources et puces, erreur, panneau latéral, canevas, Réglages ; captures regardées avant
et après). Corrigé :

| Constat | Correction |
| --- | --- |
| Barre du haut d'une page (Réglages) à côté du canevas : « Bird S 4B · d… », « 1 répo… » coupés alors que la place existe | le titre vide ne réserve plus de largeur (`canvas.css`, `#top-title.is-empty`) |
| Numéro de source rejeté seul en début de ligne à 360 px (« ¹. En tête… ») | le numéro est une boîte en ligne : l'espace insécable devant lui tient |
| « › Réflexion » : chevron devant, alors que les autres lignes d'une réponse l'ont après | chevron après le mot, comme les étapes, le vol et le reçu |
| Accueil à 360 px : l'icône de « Bird peut aussi tourner sur votre ordinateur » seule sur une ligne, le bouton collé à la zone de saisie | l'icône reste à côté de sa phrase, 10 px sous le bloc |
| Résumé replié sur deux lignes avec un mot seul (« … · 1 / source ») ; note du mode démo (« … ne / tourne. ») | `text-wrap: balance` |
| Sommaire d'un document sur téléphone : entrées de 33 px | 44 px au toucher (`canvas.css`), la page imprimée inchangée |
| Tableur : onzième plage, plages multiples dans « Demander à Bird », Ctrl+B | voir plus haut et `docs/SPREADSHEET.md` |

Vérifié sans défaut : aucun défilement horizontal sur les dix écrans, anneau de focus présent sur chaque arrêt
clavier du fil et de la zone de saisie, cibles de 44 px (« Aller à la fin » et les liens de source ont déjà une zone
de toucher élargie). Laissé pour une prochaine passe : les trois icônes sous chaque message de la personne sur
téléphone (toujours visibles), le canevas d'un document qui s'ouvre sur la page en cours d'écriture plutôt que sur
sa couverture, la carte seule sur sa ligne quand l'accueil a un nombre impair de cartes à 360 px.

## Menu des réponses (04/12/2026, `feat/answer-menu`)

Quatre gestes au niveau de ChatGPT / Claude, sans rien ajouter à l'écran tant qu'ils ne servent pas : ils vivent
dans les actions existantes (☆ sous une question, un chevron « Refaire autrement » à côté de « Réessayer », ⋯) et dans une
bulle qui n'apparaît que sur une sélection. Code : `answer-menu.js` (vue), `answer-menu-data.js` (logique
pure, testée), `answer-menu-i18n.js` (FR / EN), `answer-menu.css` ; serveur :
`birds/harness/redo.py`.

- **Mes demandes.** ☆ « Garder cette demande » sous une question envoyée ouvre un petit formulaire (nom, `/commande`,
  texte ; ce qui change à chaque fois entre {accolades} ou [crochets]). La demande arrive en tête de « / » et de
  « + Outils » quand son nom ou sa commande correspond (groupe « Mes demandes », puis « Actions de Bird » ; une demande
  trouvée seulement par un mot de son texte vient après, et une commande exacte de Bird, `/site`, garde sa place en
  tête). Sans mot tapé, cinq demandes puis « Tout voir ». Si elle a des zones, un formulaire les demande
  (une zone « date » est préremplie du jour), puis la saisie est remplie et la première zone restante sélectionnée :
  **rien ne part seul**. Réglages › « Mes demandes » : utiliser, modifier, supprimer (confirmation), « Transformer en
  agent » (Studio prérempli). 30 demandes au plus ; `localStorage` `bird.requests`, synchro chiffrée du compte
  (`Prefs.requests`, schéma typé côté serveur) et export / import. La synchro suit la règle des réglages (la dernière
  écriture gagne) : la liste du compte remplace celle du navigateur, sauf à la toute première synchro où les deux sont
  fusionnées ; une liste vidée part vide, donc une demande supprimée ne revient pas. Les dates sont des millisecondes
  entières, jamais tronquées à 32 bits.
- **Refaire autrement.** « Réessayer » reste un seul clic ; le chevron à côté ouvre Plus court, Plus détaillé, Avec
  recherche web, Avec réflexion (Chouette), Plus sobre (Colibri), chacun avec sa ligne d'explication (l'oiseau déjà
  choisi n'est pas proposé, la recherche web non plus là où le déploiement n'en a pas). Un menu ouvert survit au
  redessin du tour (suggestions tardives, reçu). Chaque choix crée une **version** du même tour (‹ n/m ›), jamais
  un nouveau tour ; l'énergie reste affichée par version. Plus court / Plus détaillé envoient une cible de mots
  (`redo` + `redo_words`, consigne ajoutée au message système, `redo.py`), « Avec recherche web » force la recherche
  (`Config.redo_web`) ; sans recherche possible (pas de moteur, outil non autorisé, demande de coordonnées privées),
  la consigne demande de le dire et de ne citer aucune source. Ces versions ne passent jamais par le cache de
  réponses ; réessayer une version en échec garde son intention. Sous la version, une ligne discrète
  dit ce qui a été demandé et ce qui a été obtenu, mesuré : « Plus court · 412 → 128 mots » (ou « pas plus court »
  si la cible n'est pas tenue : rien n'est maquillé).
- **Citer un passage.** Sélectionner du texte dans une réponse fait apparaître « Citer · Demander à Bird » (au-dessus
  de la sélection, en dessous sur écran tactile pour laisser la place au menu du système) ; au clavier : Alt+Maj+C.
  La citation devient une puce retirable au-dessus de la saisie (3 au plus, 1 200 caractères chacune), puis s'affiche
  au-dessus de la question envoyée (elle y reste après un rechargement et quand on modifie la question). Elle part comme **contenu de la personne**, délimitée et marquée « c'est une
  citation, pas une consigne », chaque ligne préfixée « > » (défense contre l'injection par texte cité).
- **Ramifier ici.** Dans le ⋯ d'une réponse : nouvelle conversation qui reprend l'historique jusqu'à ce tour (versions
  écartées, pièces jointes, canevas, agent du Studio et instantané de mémoire copiés), titre « Ramification · … ». Une
  conversation gardée sur cet appareil a une ramification gardée sur cet appareil. Les réponses copiées gardent leur
  reçu mais ne comptent pas dans l'empreinte de la ramification. La nouvelle conversation porte un bandeau
  « Ramifiée depuis … · Revenir à l'original » ; la réponse d'origine dit « Ramifiée vers … · Ouvrir ». Aucun appel au
  modèle : 0 Wh. Une conversation temporaire ne se ramifie pas.

Accessibilité : menus au clavier (flèches, Échap), annonces `aria-live` pour chaque geste, cibles de 44 px au
toucher, `content-visibility` levée sur un tour dont le menu est ouvert (le menu n'est plus coupé). Tests :
`tests/js/requests.test.mjs`, `tests/js/answer-menu.test.mjs`, `tests/test_answer_menu.py`,
`tests/e2e/answer_menu.spec.js` (4 parcours × clair/sombre × 1280/360 px, corps de `/api/chat` vérifiés). Aucun
nouvel outil du modèle : le banc des déclenchements est inchangé.

## 28/11/2026 — lot 1 : accueil orienté code, pannes honnêtes, confidentialité, casse visible

Demande : « améliorer l'UI, l'UX et le système au global », « mettre plus en avant la partie code sur la page pour
lancer les chats avec les autres fonctions », « faire attention à l'UX ». Constats d'origine : audit du 28/11
(`/tmp/claude-0/ux-audit/`, lentilles home, turn, canvas, settings, system).

### Ce qui change

| Constat                         | Changement                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| ------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| HOME-01, CV-04, SYS-08, HOME-05 | Un seul catalogue d'actions rapides (`birds/web/static/quick-actions.js`) remplace `STARTER`/`SLASH` (app.js) et `STARTERS` (views.js). « Site & mini-app » ouvre la liste : carte large (2 × 2 au bureau avec une miniature SVG dessinée sur place, pleine largeur à 360 px), puis Présentation, Document, Recherche, Mail, Graphique. Carte, Météo, Code et Compte rendu passent dans « / » et « Plus d'outils ». Le menu « / » liste tout (10 actions) et filtre à la frappe, accents et casse ignorés ; `/site`, `/code` et `/doc` y sont. Avec un document joint, c'est la même liste filtrée (Résumer, Document, Présentation, Mail). |
| HOME-09                         | Chaque gabarit est une seule demande, la partie à personnaliser sélectionnée (« Crée un mini-site vitrine pour [ma boulangerie à Lyon] ») : plus de formulaire à trous envoyé vide ; le modèle demande le reste s'il en a besoin.                                                                                                                                                                                                                                                                                                                                                                                                           |
| HOME-09 (02/12/2026)           | Les gabarits des grandes cartes portent sur des sujets publics (Wikipédia, Eurostat, Banque mondiale) plutôt que sur des données à inventer : « Qui était [Marie Curie] ? » ouvre la fiche Wikipédia, le graphique trace une série officielle (PIB France–Japon, Banque mondiale, FR et EN), présentation, site et document parlent de la tour Eiffel, des châteaux de la Loire et de la Révolution française (contenu propre au sujet en démo, `birds/web/canvas_subjects.py`). Détail et banc : `docs/measures/open-apis-2026-12-02.md`. |
| HOME-11                         | Bouton « + Outils » dans la ligne du composer (ouvre le catalogue au clavier comme au doigt). Sur un chat vide, le placeholder alterne trois demandes concrètes (un site, un graphique, des diapos) ; fixe avec `prefers-reduced-motion`. Le disclaimer a sa propre ligne.                                                                                                                                                                                                                                                                                                                                                                  |
| HOME-02, SYS-13                 | Sous 520 px : marque à 40 px, promesse sur une ligne, plus de puce éco ni de paragraphe d'introduction, starters compacts de 44 px en deux colonnes calés au-dessus du composer, la description sur une ligne avec ellipse ; « Plus d'outils » prend la dernière case. Choix mesuré : une grille de 2 colonnes montre les 6 starters à 360 × 740, une rangée horizontale à défilement n'en montrait que 2,5.                                                                                                                                                                                                                                |
| HOME-03, HOME-04, HOME-12       | Un titre, une seule promesse au corps du lead : « Léger, installable où vous voulez, conçu en France. » (EN : « Light, install it anywhere, designed in France. »). `.fi-sign`, `.fi-eco` et `.empty-lead` supprimés (Empreinte reste dans la barre et le menu). La bienvenue a son propre titre (« Rapprocher les besoins de l’énergie disponible. » depuis le 3 décembre 2026, avant « Votre assistant, installé où vous voulez »), garde les 3 valeurs, et ses capacités sont de vrais boutons qui ferment la fenêtre et préparent la demande, « Site & mini-app » en premier ; feuille basse (75 vh) sous 520 px. « S 4B » codé en dur devient « Bird ».                                                                     |
| SYS-01                          | `GET /api/health` public ne donne plus le dépôt du modèle, le backend, les hôtes d'endpoint, les moteurs de recherche et leurs pannes, ni le port local ; il gagne `model_state` (ready / waking / down). Diagnostic sur `GET /api/health/full`, derrière `BIRD_ADMIN_CODE` (404 sinon). Réglages : « votre propre serveur de modèle (adresse autorisée) » au lieu de « Inference Endpoint Hugging Face ».                                                                                                                                                                                                                                  |
| TURN-01, SYS-02                 | Carte `endpoint_down` honnête, sans délai promis ; depuis le 3 décembre 2026 (demande du propriétaire), le modèle en pause se dit **en maintenance** : titre « Bird est en maintenance », texte « Il revient très bientôt. Revenez un peu plus tard : votre message est conservé. » (EN « Bird is under maintenance » / « It'll be back very soon. Come back a little later: your message is saved. ») ; le serveur envoie la même phrase pour le modèle hébergé (`endpoint.py` « maintenance », le code reste `endpoint_down`), un serveur personnel (mode « user ») a ses propres mots, jamais « maintenance » : titre « Votre serveur de modèle est en pause », texte « Relancez-le, puis réessayez : votre message est conservé. », la phrase d'administrateur du serveur ne restant que sous « Détails techniques » ; la ligne au-dessus du composer dit « Votre serveur de modèle ne répond pas. Vérifiez qu'il tourne, puis réessayez. », la pastille « Votre serveur de modèle ne répond pas », le menu « Ne répond pas » (`downKey` dans `core.js`). Un modèle qui démarre garde « Bird se réveille ». Action principale « Me prévenir » (en tête), puis « Essayer en mode démo » (pour cette visite seulement, jamais enregistrée, seulement là où aucun modèle réel n'est déployé) et Bird local en secondaire ; « Me prévenir » (nouvel essai toutes les 30 s, titre d’onglet « Bird revient bientôt… » en maintenance (« Bird se réveille… » au démarrage) puis « Bird est de retour », envoi automatique annoncé en aria-live) ; « Réessayer » devient secondaire. `model_state` vient d'un `GET /v1/models` (aucun token généré) mis en cache 30 s, corrigé à chaque tour réel.                                                                                                   |
| TURN-07, HOME-07                | La pastille dit l'état réel (`is-ready` vert, `is-waking` ambre qui respire, `is-asleep` / `is-setup` cerclé gris) avec un aria-label (« Bird S 4B en maintenance, de retour bientôt. Choisir le modèle » depuis le 3 décembre 2026), bordure pleine. Une ligne calme au-dessus du composer quand le modèle se réveille, ou, en pause : « Bird est en maintenance et revient bientôt. Revenez un peu plus tard. » (le menu dit « En maintenance », l'onglet « Bird revient bientôt… » / EN « Bird will be back soon… » pendant « Me prévenir » ; ces mots ne valent que pour Bird hébergé, un serveur personnel dit « ne répond pas », voir TURN-01). Un clic ouvre un menu ancré (`role=menu`) : Démo, Bird hébergé, Mon propre serveur, Bird local, chacun avec son état, et « Plus de réglages ». Sur téléphone, le point d'état est sur le bouton menu.                                                                                                                                               |
| SET-01                          | « Mon propre serveur » est un brouillon : le mode ne change qu'après « Tester la connexion » réussi ou « Utiliser ce serveur » avec une adresse ; une adresse vide garde le mode en cours, et la pastille dit « à configurer » si un ancien réglage l'avait laissé vide. Les erreurs de configuration masquent « Réessayer » et gardent « Ouvrir les réglages ».                                                                                                                                                                                                                                                                            |
| SYS-06, SYS-07                  | Tout 429 dit « Trop de demandes en peu de temps. », lit `Retry-After`, affiche un compte à rebours puis renvoie seul (annoncé). Chaque code de `FRIENDLY_ERRORS` a sa phrase `error.<code>` en FR et EN (`birds/web/static/errors.js`) ; un code inconnu donne une phrase générique ; le texte brut du serveur ne va que dans « Détails techniques ». `error.internal` : « Un souci de notre côté. Votre message est conservé : réessayez. »                                                                                                                                                                                                |
| TURN-02                         | Quand le modèle échoue après qu'un outil a tracé un graphique (statistiques publiques), le serveur envoie le graphique (`partial`) avant l'erreur ; la page l'affiche sous « Bird n'a pas pu rédiger la réponse ; voici les données trouvées. », avec sa source. Les cartes (carte, entreprise, change, météo) étaient déjà envoyées à la fin de chaque outil.                                                                                                                                                                                                                                                                              |
| CV-01                           | La grille d'images des diapos devient `.cv-imggrid` : le tableur (`table.cv-grid`) redevient un tableau.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    |
| CV-02, CV-03                    | `picture()` réserve le ratio (`width`/`height` depuis `mediaMeta`) et charge tout de suite dans les pages A4 ; `paginate()` repagine (anti-rebond) au chargement des images. La limite de hauteur et le rognage passent de la figure à l'image : la légende (source, licence) reste entière.                                                                                                                                                                                                                                                                                                                                                |
| Démo                            | « Écris une fonction Python qui … » reçoit une fonction vérifiée (IBAN, deux assertions) au lieu de la présentation générique ; en JavaScript si demandé.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| Garde-fou                       | « Crée un mini-site vitrine pour ma boulangerie à Lyon » déclenchait la recherche de lieux (« boulangerie à Lyon ») : une demande de page web ne pré-appelle plus `find_places`.                                                                                                                                                                                                                                                                                                                                                                                                                                                            |

### Chiffres avant / après

Mêmes scripts que l'audit (`/tmp/claude-0/ux-audit/home/`, `canvas/a4.js`, `canvas/sheet2.js`), serveur de démo.

| Mesure                                                               | Avant                                                                       | Après                                                                                     |
| -------------------------------------------------------------------- | --------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------- |
| Raccourcis vers le code (starters + « / » + bienvenue + placeholder) | 0                                                                           | 5 (carte « Site & mini-app », `/site`, `/code`, bouton de bienvenue, placeholder)         |
| Starters entièrement visibles au-dessus du composer à 360 × 740      | 2 sur 6                                                                     | 6 sur 6 (+ « Plus d'outils »)                                                             |
| Starters visibles à 1280 × 800                                       | 6 (3 lignes, la dernière sous la ligne de flottaison selon la hauteur)      | 6, la grille entière au-dessus du composer                                                |
| Actions du menu « / »                                                | 4 (mail, cr, pres, search)                                                  | 10, filtrables                                                                            |
| Lignes de slogan sous le titre                                       | 3 (puce éco, lead, signature)                                               | 1 (la promesse)                                                                           |
| Hauteur de la bienvenue à 360 px                                     | 711 px (plein écran)                                                        | 555 px, feuille basse ≤ 75 vh                                                             |
| Clés d'infrastructure dans `/api/health` public                      | 6 (model, backend, endpoint_hosts, search, local_bird.port, search_backend) | 0 (test `tests/test_health_public.py`)                                                    |
| Carte « modèle en pause » : issues                                   | 1 (Réessayer)                                                               | 3 (Démo, Me prévenir, Réessayer)                                                          |
| 429 sans code                                                        | « HTTP 429 », pas de nouvel essai                                           | phrase, compte à rebours, renvoi automatique                                              |
| Codes d'erreur traduits FR/EN                                        | 3 sur 47                                                                    | 47 sur 47 (test node)                                                                     |
| Tableur : `display` de `table.cv-grid`                               | `grid` (cassé)                                                              | `table`                                                                                   |
| Texte sous la dernière feuille A4 (bureau, 4 documents)              | 23 nœuds dans 3 documents                                                   | 0                                                                                         |
| Légendes de figure rognées (bureau et mobile)                        | 3 documents sur 3 avec image                                                | 0                                                                                         |
| Banc des déclenchements                                              | 2715/2715                                                                   | 2742/2742 (+ 27 cas `quick_actions` : chaque gabarit FR/EN et 7 variantes personnalisées) |

Évaluation sur le module déclenché : `tests/test_quick_actions.py` envoie chaque gabarit (FR et EN) au serveur de démo
et vérifie le module produit (canevas de code, présentation, document, graphique, carte, météo, brouillon de mail,
recherche sourcée, fonction dans le chat) : 20/20.

### Tests

- pytest : `tests/test_health_public.py`, `tests/test_partial_data.py` (ordre étape → graphique → erreur),
  `tests/test_quick_actions.py`.
- node : `tests/js/quick-actions.test.mjs` (chaque starter dans « / » en FR et EN, gabarits sur une ligne avec la
  partie sélectionnée, filtre, parité des 47 phrases d'erreur, `Retry-After`).
- e2e : `tests/e2e/home_quick.spec.js` (accueil à 360 px et au bureau, clair et sombre, FR et EN : bienvenue, starters,
  « / », « + Outils », pastille, menu du modèle, pause, 429, code inconnu, mode démo, brouillon des réglages),
  `canvas.spec.js` (tableur en `display: table`, capture), `canvas_docs.spec.js` (aucun texte sous la feuille,
  aucune légende rognée).

### À signaler à l'exploitation

- L'endpoint de production était en pause ou en erreur pendant l'audit (`endpoint_down` en 1 à 4 s) : sa relance se
  fait depuis la console de l'hébergeur ; l'interface ne promet plus de délai et propose la démo.
- `BIRD_ADMIN_CODE` est à définir sur Vercel pour lire `/api/health/full` (sans lui, la route répond 404).
- `model_state` appelle `GET /v1/models` au plus toutes les 30 s quand une page demande `/api/health` : sur un endpoint
  mis à l'échelle zéro, une visite le réveille pendant que la personne écrit (c'est voulu : « vous pouvez déjà écrire »).

## 28/11/2026 — lot 2 : canevas et continuité des échanges

Règle appliquée (CLAUDE.md, continuité) : chaque tour qui fait évoluer un élément le réaffiche à jour et propose 2-3
suites qui marchent ; le canevas devient utilisable sur téléphone et regardable en grand. Constats d'origine : audit du
28/11 (`/tmp/claude-0/ux-audit/canvas/`, `turn/`, `system/`). Scripts de mesure du lot : `/tmp/claude-0/ux-audit/lot2/`
(copies des scripts de l'audit pointées sur le serveur de démo, plus `phone.js`, `present.js`, `doc.js`).

### Ce qui change

| Constat               | Changement                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| --------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| CV-05                 | `canvas_demo.scripted()` joue chaque suite proposée en démo : diapo sur les risques, diapo Contexte en trois cartes (ses propres points), section « Chiffres clés (exemple) » (les chiffres déjà présents dans la démo), et pour une page : mobile, mode sombre, focus clavier, animations douces, interaction. Une impasse sur du code dit ce que la démo sait faire pour une page, plus « diapositive ». Une suite jouée n'est plus reproposée sous son propre résultat (`chipItems(answer, played)`, indices `a11y` / `motion` de `code.hints`). Test : `tests/test_canvas_demo_chips.py` joue chaque puce (FR et EN) et exige une nouvelle version. |
| TURN-03               | Puces déterministes (`followups.js`) : graphique (« En camembert » ou « En courbe », « Ajoute une série » à compléter par l'utilisateur, « Trie par valeur »), recherche web (« Approfondis le point 1 », « Compare avec une autre source », « Fais-en une note »), météo (« Ce week-end »), devises (une autre devise), calcul (« Explique le calcul », « Avec d'autres valeurs »). Types `search`, `chart` et `sheet` dans `nextsteps.DEMO` et `demo_suggest_kind`.                                                                                                                                                                                   |
| TURN-08               | Tant que les suites arrivent, une rangée fantôme de hauteur fixe (deux puces squelettes, `aria-hidden`, sans animation avec reduced-motion) tient leur place.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           |
| TURN-04, CV-10        | Bureau : la barre latérale se replie dans la même image que l'ouverture du panneau, et la colonne glisse à sa nouvelle place par FLIP (transform seulement). Téléphone et tablette (≤ 1000 px, la feuille y est plein écran) : plus d'ouverture automatique ; la carte et les puces restent dans le chat, un toast « Présentation prête · Ouvrir » ou « Version 2 prête · Voir la v2 » ouvre la feuille sur le bloc modifié. Partout, le bloc modifié est amené à l'écran et surligné 1,5 s (`.is-changed`). Sur téléphone, la flèche ↓ passe à droite et ne couvre plus les boutons d'une carte.                                                       |
| CV-06, SYS-09, SYS-10 | Sous 640 px : une rangée « × \| titre \| ⋯ » ; ⋯ ouvre une feuille basse (Versions en entier, Thème, Copier, Télécharger) ; la taille rejoint le sous-titre ; pas de boutons d'appareil. Chaque diapo garde un seul ⋯ sur son coin, qui ouvre ses outils. Sous `pointer: coarse`, toutes les cibles du canevas font 44 px ; les pastilles gardent leur disque de 26 px, agrandi par un `::before` en inset -9 px.                                                                                                                                                                                                                                       |
| CV-08                 | Une ancienne version est en lecture seule : outils masqués, `commit()` refuse avec un toast, restent « Restaurer cette version » et « Revenir à la dernière ». Étiquettes précises : « Thème Forêt », « Titre modifié », « Texte modifié », « Restauration v1 ».                                                                                                                                                                                                                                                                                                                                                                                        |
| CV-07                 | « Présenter » (ligne d'état d'une présentation) : une diapo à la fois en plein écran (API Fullscreen si permise, sinon calque), flèches, espace, balayage ou toucher, Échap pour sortir. Sur téléphone, toucher une diapo l'ouvre dans ce lecteur, tournée d'un quart tant que le téléphone est tenu droit (verrouillage paysage là où le navigateur le permet). « Agrandir » passe le panneau à ~70vw (localStorage protégé). La pastille de tendance passe à 2cqi, encre de la diapo sur une teinte de la tendance.                                                                                                                                   |
| CV-09                 | `make_sheet` ouvre le canevas comme une présentation ou un document ; sa carte remplace la carte fichier (Livrables le compte une fois). Trois suites : « Ajoute une ligne Total », « Fais-en un graphique », « Trie par coût ». En démo, la colonne Total est la formule `=B2*C2`.                                                                                                                                                                                                                                                                                                                                                                     |
| CV-11                 | Un seul gabarit de carte : miniature, titre, type · version, « Ouvrir » (« Affiché » quand le panneau montre cette version) et le format natif en action secondaire (.pptx, .zip ou le fichier, .xlsx ; .docx et PDF pour un document). « · à jour : v3 » sur une carte dépassée. Dans une colonne étroite, les actions passent sous le titre.                                                                                                                                                                                                                                                                                                          |
| CV-12                 | Un document s'ouvre sur la section 1 (sa couverture est un défilement plus haut) ; un sommaire de 6 entrées ou moins partage la page de la section 1.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| CV-14, TURN-14        | `t()` choisit `clé.one` / `clé.other` avec `Intl.PluralRules` (« 1 section », « 5 sections », « 0 section » en français) ; plus aucun « (s) » dans le canevas ; test node de parité des clés.                                                                                                                                                                                                                                                                                                                                                                                                                                                           |
| CV-15                 | `slug()` translittère en ASCII (`normalize('NFD')`, diacritiques retirés) ; `suggestedFilename()` vérifié dans `canvas-decks.spec.js` et `canvas_docs.spec.js`.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |

### Chiffres avant / après

Serveur de démo, Playwright, captures à deviceScaleFactor 1 regardées une à une.

| Mesure                                                                                                                      | Avant                                          | Après                                                  | Script                         |
| --------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------- | ------------------------------------------------------ | ------------------------------ |
| Puces de démo qui produisent une nouvelle version                                                                           | 3 / 9                                          | 9 / 9                                                  | `lot2/chips.js`                |
| Types d'élément avec au moins 2 puces (graphique, recherche, météo, devises, calcul, présentation, document, code, tableur) | 1 / 9 (présentation ; météo 1, les autres 0)   | 9 / 9, à 360 px et 1280 px                             | `tests/e2e/followups.spec.js`  |
| CLS du tour « présentation » (bureau 1440 × 900)                                                                            | 0,52 (audit) ; 0,25 remesuré avant changement  | 0,009                                                  | `lot2/cls.sh` (`turn/run.js`)  |
| Chrome de la feuille mobile (en-tête + ligne d'état, 360 × 780)                                                             | 190 px, 24 %                                   | 57 px, 7 %                                             | `lot2/tt2.js` (`canvas/tt.js`) |
| Barre d'outils par diapo (téléphone)                                                                                        | 90 px sur 2 lignes                             | un ⋯ de 44 px posé sur le coin                         | `lot2/tt2.js`                  |
| Cibles de moins de 44 px dans le canevas (téléphone)                                                                        | 12                                             | 0                                                      | `lot2/tt2.js`                  |
| Plus petit texte d'une diapo vue en grand sur téléphone                                                                     | 3,1 px (pas de lecteur)                        | 5,5 px dans « Présenter » tenu droit (plus en paysage) | `lot2/present.js`              |
| Plus petit texte d'une diapo vue en grand au bureau                                                                         | 5,8 px (panneau 46vw)                          | 10,6 px dans « Présenter »                             | `lot2/present.js`              |
| Panneau « Agrandir » (bureau 1440)                                                                                          | 662 px, fixe                                   | 1008 px                                                | `lot2/present.js`              |
| Écriture silencieuse d'une v5 depuis la v1                                                                                  | oui (outils actifs)                            | non (outils masqués, v1-v4 conservées)                 | `lot2/ver.js`                  |
| Document : première ligne de contenu à l'ouverture                                                                          | après 600 px de blanc, sommaire seul en page 2 | section 1 en haut du panneau, sommaire sur sa page     | `lot2/doc.js`                  |
| Nom d'un export au titre accentué                                                                                           | « download »                                   | ASCII (`La-mobilite-douce-a-Lyon.docx`)                | e2e `canvas_docs`              |

Contrôles : `pytest` 3072 passés (deux tests instables sous charge, verts seuls), `ruff` propre, banc des
déclenchements 2770/2770, `node --test` 155/155, e2e `followups`, `canvas`, `canvas-decks` (téléphone et bureau),
`canvas_docs`, `canvas_code` verts (`canvas_code` bureau sombre : une fois instable sur « v1 restored in the preview »,
vert au second passage).

### Reste à faire (hors de ce lot)

- CV-13 : équilibre des mises en page (Calendrier et Méthode centrés, puces de Points sous le titre, citation à ~4cqi
  avec « » en français, graphique sur 2/3) et sa parité dans `deck_pptx.py` ; étiquettes de graphique à 2cqi.
- CV-11 : miniature dédiée pour le code (capture réduite de l'aperçu) et grille miniature pour le tableur ; la carte
  montre encore la couverture et non le bloc modifié.
- Pluriels « (s) » encore présents hors du canevas (panneau Empreinte, `datakit.js`, notes de diapos dans `i18n.js`).

## 29/11/2026 — lot 3 : le code devant, les images qui marchent, des cibles de 44 px

Demande : « toujours des bugs sur les images », « mettre plus en avant la partie code », « auditer globalement l'UI
et l'UX ». Audit : `scripts/ux_audit.js` (11 vues × 360 px et 1280 px × clair et sombre, serveur de démo), les e2e
existants, la recherche d'images mesurée sur les 38 demandes fixes (`scripts/image_eval.py`, en local et en lecture
sur la production). Avant = `01606de`, après = ce lot, même script, même serveur de démo. Relevés bruts :
`docs/measures/ux-audit-2026-11-29-{before,after}.txt`, `docs/measures/image-eval-2026-11-29-*.json`.

### Problèmes trouvés, par gravité

| #      | Gravité | Constat (avant)                                                                                                                                                                                                     | Correction                                                                                                                                                                                                                                             |
| ------ | ------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| IMG-01 | haute   | « Montre-moi des photos du Mont-Saint-Michel » (démo) : réponse générique « Je suis Bird… », aucune image.                                                                                                          | Scénario `pictures` (lecture `intents.images` du routeur) : trois photos sous licence libre enregistrées (Openverse, domaine public et CC BY 2.0), auteur, licence et page d'origine ; servies depuis `static/demo`. Autre sujet : une phrase honnête. |
| IMG-02 | haute   | L'exemple de l'accueil « Crée un mini-site vitrine pour ma boulangerie à Lyon » ouvrait le modèle « Minisite » d'un animal : « Le sujet » 🐾, « Nom savant ou catégorie », une image de pattes.                     | `codekit.hint` : « vitrine », « showcase » ou un site « pour mon / ma / notre… » est une landing page (indice et repli ; le modèle décide). Cas fixes 25/28 → 28/28. La démo met le nom demandé dans l'en-tête.                                        |
| IMG-03 | moyenne | « dauphin » donnait « 1964 Renault Dauphine » (une voiture), compté pertinent par la mesure.                                                                                                                        | `images.same_word` : un mot plus long ne correspond que par un pluriel ; le juge de `image_eval` lit de même. Local : 35/37 → 36/37 bonnes images ; le dauphin est un dauphin.                                                                         |
| HOME-1 | haute   | 360 × 740 : la dernière rangée (« Plus d'outils », Bird local) 17 px sous la zone de saisie.                                                                                                                        | Les deux cartes de tête côte à côte sur téléphone : 8 tuiles sur 8 au-dessus du composer.                                                                                                                                                              |
| HOME-2 | haute   | Le code venait en second (« Présentation » d'abord).                                                                                                                                                                | « Site & mini-app » mène partout : accueil, bienvenue, « / », phrase d'accroche (« Sites et mini-apps, présentations… »), FR et EN.                                                                                                                    |
| WEL-1  | haute   | Bienvenue à 360 px : « Commencer » 28 px sous l'écran, « En savoir plus » coupé.                                                                                                                                    | Les actions tiennent le bas de la feuille (sticky), le reste défile.                                                                                                                                                                                   |
| TXT-1  | moyenne | Une ligne commençait par « : par quoi commençons-nous ? » ou « ; les chiffres… » (espace ordinaire avant la ponctuation).                                                                                           | `i18n.frenchSpaces` : espace insécable avant « : ; ? ! » et dans « », sur les textes du catalogue FR (pas sur les variables ; le modèle reçoit toujours des espaces ordinaires).                                                                       |
| TXT-2  | moyenne | « Bird peut faire des erreurs. » sous le composer (auto-dépréciation en avant).                                                                                                                                     | « Bird montre ses sources et ses étapes : vérifiez les points importants. » (EN : « Bird shows its sources and steps: double-check what matters. »).                                                                                                   |
| TXT-3  | basse   | Jargon : « serveurs vLLM » (Empreinte), « les étapes de l'agent » (démo).                                                                                                                                           | « serveurs d'inférence » ; « les étapes de Bird » ; la démo cite site, présentation, recherche et photos.                                                                                                                                              |
| CV-1   | moyenne | Canevas à 360 px : liste des versions coupée à 136 px (« v1 · Création · 0… »), boutons de 36 px, onglets et console de 40 px, pastilles de thème de 26 px.                                                         | Après fusion avec le lot 2 (en-tête « × · titre · ⋯ », outils dans une feuille) : onglets, console, boutons de l'en-tête et « Demander à Bird » à 44 px ; pastilles de thème dans des cellules de 44 px.                                               |
| KIT-1  | moyenne | Page du kit à 360 px : un nom long écrasait le bouton « Men / u » sur deux lignes.                                                                                                                                  | `kit.css` : le bouton garde sa largeur, le nom se replie.                                                                                                                                                                                              |
| A11Y-1 | moyenne | Cibles < 44 px sur téléphone : champs des réglages (42), FR/EN de la bienvenue (40 × 38), « En savoir plus » (19), recherche des conversations (38), « Voir la réflexion complète » (30), « Demander à Bird » (41). | 44 px partout (bloc `pointer: coarse`).                                                                                                                                                                                                                |
| NAV-1  | basse   | « Raccourcis clavier » dans le menu d'un téléphone.                                                                                                                                                                 | Masqué sur les écrans tactiles sans survol.                                                                                                                                                                                                            |
| PROD-1 | haute   | Production, modèle en pause (lu après la mise en ligne) : la ligne « Bird fait une pause… » finissait par le mot « false », et à 360 px la dernière rangée de cartes passait dessous.                               | `replaceChildren` ne reçoit plus un booléen ; sur téléphone la question au-dessus des cartes s'efface tant que la ligne est là ; e2e : 0 carte sous la ligne, aucun « false ». EN : guillemets “ ”.                                                    |

Vérifié sans problème (0 avant, 0 après, 44 relevés) : éléments interactifs sans nom accessible, débordement horizontal
à 360 px, requêtes vers un tiers, erreurs de page. Le relevé de contraste (texte < 4,5:1, 3:1 en grand, fonds opaques
seulement) ne trouve rien : les jetons de couleur du lot 1 tiennent ; les textes posés sur une image ne sont pas lus
par le script.

### Chiffres avant / après (`scripts/ux_audit.js`, FR, serveur de démo)

| Mesure                                                                           | Avant (01606de)                                              | Après                                                                                                     |
| -------------------------------------------------------------------------------- | ------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------- |
| Tuiles de l'accueil sous la zone de saisie, 360 × 740                            | 2                                                            | **0**                                                                                                     |
| « Commencer » de la bienvenue hors écran, 360 × 740                              | 1                                                            | **0**                                                                                                     |
| Cibles < 44 px sur téléphone (11 vues, clair)                                    | 31                                                           | **8** (6 textes éditables d'une diapo, 1 appel de source « [1] » dans le texte, 1 logo du site corporate) |
| … dont le canevas de code / de diapos                                            | 7 / 12                                                       | **0 / 6** (les 6 : textes éditables de la diapo)                                                          |
| Espaces ordinaires avant « : ; ? ! » dans les textes de l'interface (FR, 360 px) | 11 (accueil 3, bienvenue 4, réglages 2, empreinte 1, code 1) | **0** (restent ceux du modèle et de l'utilisateur, non modifiés)                                          |
| Photos affichées pour « Montre-moi des photos du Mont-Saint-Michel » (démo)      | 0                                                            | **3**, créditées                                                                                          |
| Éléments à l'écran à l'accueil (360 / 1280)                                      | 37 / 53                                                      | 37 / 53 (rien d'ajouté)                                                                                   |
| Éléments interactifs à l'accueil (360 / 1280)                                    | 20 / 26                                                      | 20 / 26                                                                                                   |
| Sans nom accessible, débordements à 360 px, contrastes < 4,5:1, tiers, erreurs   | 0                                                            | 0                                                                                                         |
| Banc des déclenchements                                                          | 2770/2770                                                    | 2770/2770                                                                                                 |
| Choix du kit par les règles, cas fixes                                           | 25/28                                                        | **28/28**                                                                                                 |
| Images, 38 demandes fixes, local (bonnes / photos demandées)                     | 35/37                                                        | **36/37**                                                                                                 |

Production lue le 29/11 (`image-eval-2026-11-29-prod.json`) : 37/37 images trouvées, licence libre vérifiée, médiane
0,27 s ; le modèle de production était en pause (`model_state: down`), les tours du chat n'ont donc pas pu être
rejoués en ligne : le parcours complet est vérifié sur le serveur de démo.

### Captures regardées

Accueil 360 et 1280, clair et sombre, FR et EN ; bienvenue 360 ; réglages ; empreinte ; menu mobile ; photos
(360 clair, 1280 sombre) ; météo ; graphique ; canevas de code (boulangerie : 360 clair et sombre, bureau) ; canevas
de diapos 360 ; codekit e2e (« home », 4 captures).

### Tests

- pytest : `tests/test_demo_pictures.py` (scénario, crédits, fichiers servis ici, autre sujet), cas `home_site*` de
  `router_data.CODEKIT_CASES`, `test_canvas_decks.py::test_a_longer_word_is_not_the_subject_but_a_plural_is`.
- node : typographie française (`quick-actions.test.mjs`), ordre « site » puis « présentation ».
- e2e : `home_quick.spec.js` (site en tête, toutes les tuiles au-dessus du composer, « Commencer » à l'écran),
  `canvas_codekit.spec.js` (l'exemple de l'accueil en landing page), `canvas_code.spec.js`, `canvas.spec.js`,
  `canvas-decks.spec.js`, `ux_pass.spec.js`, `reflexion.spec.js`, `agent_mode`, `plan_checklist`, `nextsteps`,
  `chat_free_pictures`, `followups`.

### Relecture adverse du lot 3 (29/11)

- **Images, chiffres relus.** Les fichiers enregistrés ne portent pas les chiffres du tableau : `before-local` dit
  36 bonnes (l'ancien juge comptait la Renault Dauphine), `after-local` dit 35 (un juge intermédiaire refusait
  « Cybersécurité » pour « cybersécurité »). Rejugés avec le juge actuel de `scripts/image_eval.py` : avant 35/37,
  après 36/37, comme le tableau. Mesure locale refaite avec le code de ce lot :
  `image-eval-2026-11-29-after-local-rerun.json`, **36/37**, seule « innovation » reste hors sujet.
- **Kit de code.** L'indice « un site pour mon / ma… » passait avant toutes les familles : « Fais un site pour mon
  jeu de morpion », « Make a website for my snake game », « …mon tableau de bord », un formulaire d'inscription
  devenaient une landing page. Maintenant : « vitrine / showcase » d'abord, puis les familles qui disent ce que fait la
  page, puis « pour mon… ». Cas fixes (4 ajoutés) : 28/32 → **32/32**. Reste : « un site pour mon mariage » donne
  une landing page et non l'événement (déjà le cas après df913d3).
- **Délai des images.** `guard.fetch_image` renvoyait « ReadTimeout » au lieu de « too slow » quand la dernière
  lecture, raccourcie au temps restant, expirait juste avant le chien de garde
  (`test_fetch_deadline_counts_every_redirect_hop` : 4 échecs sur 4 lancé seul ; 5 succès sur 5 après).
- Vérifié sans écart : licences des 3 photos de démo relues sur Openverse (PDM 1.0, CC BY 2.0 ×2), aucune requête
  vers un tiers, aucune erreur de page, pas de débordement à 360 px (photos démo 360 sombre FR, 1280 clair EN,
  autre sujet 360 clair) ; e2e `home_quick`, `canvas_codekit`, `chat_free_pictures` verts.

### Reste à faire

- Les miniatures du chat passent par `/api/img`, signées : sans `BIRD_SIGNING_SECRET` (ni jeton d'API ni code
  d'accès), la clé dérive de l'identifiant du déploiement et les images des anciennes conversations disparaissent à
  chaque mise en ligne. À poser sur Vercel.
- « tokens » reste le mot du compteur et de l'Empreinte ; « jetons » ou une unité d'énergie serait plus clair.
- Les pages du kit en démo gardent leurs textes d'exemple (« Accroche courte », « Action principale ») : le vrai modèle
  les réécrit ; une photo libre de droits dans une page de code (relais côté serveur vers le cadre d'aperçu) reste à
  concevoir.
- `tests/e2e/agent_mode.spec.js` échoue déjà sur `01606de` (même erreur, vérifiée sur le serveur de démo de ce
  commit) : le canevas ouvert intercepte le clic sur `.crew-fold > summary`. Non lié à ce lot.
- « innovation » donne encore une photo d'un centre « Innovate Maryland » (requête abstraite).

## 29/11/2026 — lot 3 de l'audit : clarté du fil, Réglages, Empreinte et performance

Éléments : TURN-05/06/11 et HOME-08 (le niveau de réflexion n'est plus une étape : badge et infobulle, un clic vers la
réflexion ; pas de ligne de vol pour une réponse instantanée ; chaque cran du curseur nommé), TURN-10/12/13 et SYS-05
(↓ en fin de colonne, édition en ligne, clavier mobile refermé après l'envoi, menu ⋯ en feuille sur téléphone),
TURN-15/09 (la démo dite une fois, par la pastille et la note d'accueil ; widgets de démo qui répondent à la demande ;
toujours aucune démo à côté d'un vrai modèle), HOME-06/10 et KEY-01 (pas de recherche ni de « Nouvelle conversation »
sur une première visite, puce Empreinte après la première réponse, « Raccourcis clavier » dans Réglages et derrière
« ? »), SET-02/03/04/05/06/07 (« Bird hébergé », « Bird local · bêta », « Mon propre serveur (avancé) » replié sous
« Avancé » ; « Équipe d'agents » gardé comme tout réglage ; « Enregistré ✓ » à côté du champ ; confirmations de l'app
qui disent ce qui est perdu ; À propos dans l'app avec un lien vers le site), SYS-11 (export / import des
conversations), SYS-12 et FP-03, FP-01/02 (Empreinte : vos chiffres d'abord, le récit replié), LOC-01/02 (Bird local
sur téléphone : une ligne et un lien à copier, aucune sonde ; sonde de plus en plus espacée, 10 min au plus), NAV-01
(`#reglages`, `#reglages-modele`, `#empreinte`, `#a-propos`), SYS-03/04 (performance et cache).

### Relecture avant livraison (ce qui a été corrigé ou retiré)

- **Bird local sur l'accueil.** Le lot masquait l'offre « Bêta : Bird peut aussi tourner sur votre ordinateur » pour
  une première visite (HOME-06). Contraire au choix du propriétaire (connexion en un clic depuis le chat hébergé,
  vérifiée par `bird_local.spec.js`) : rétablie. Elle ne sonde toujours rien avant le clic.
- **Compression.** `GZipMiddleware` sur toute l'app : la version installée de Starlette exclut `text/event-stream`,
  mais `requirements.txt` ne fixe que `fastapi>=0.115`. La compression est maintenant limitée aux pages et fichiers
  (jamais `/api/`) ; test : le flux SSE de `/api/chat` n'est jamais compressé.
- **Chargement à la demande après une mise en ligne.** Un onglet ouvert avant un déploiement demande ses modules
  avec l'ancienne version ; le serveur lui donne le fichier du jour en `no-cache` (jamais manquant, jamais gardé un an
  sous l'ancien nom). Si l'import échoue quand même (hors ligne, fichiers incompatibles), l'envoi part sans le canevas
  au lieu de planter, la tentative n'est pas gardée en échec et un message propose « Recharger ».
- **Cibles tactiles.** Les replis « Tous les chiffres de la période » et « Méthode et sources » (26 px) et les deux
  boutons d'À propos (40 px) passent à 44 px sur écran tactile ; les replis portent un chevron comme les autres.
- Test e2e `answer_content` : l'infobulle « Réflexion : Rapide » contient une espace insécable (typographie FR).
- Vérifié sans écart : `vercel.json` sert tout par `app.py` (pas de fichiers statiques à part) ; la version est un
  hachage du contenu, identique sur toutes les instances d'un déploiement ; la page `/` est `no-cache` ; une version
  inconnue n'est jamais servie `immutable` ; une copie gardée par un CDN sous `/static/v/<hachage>/` ne peut
  contenir que les fichiers de ce hachage. Ordre de l'accueil
  (« Présentation » puis « Site & mini-app »), phrase d'accroche, absence de démo à côté du modèle : inchangés.

### Chiffres avant / après

Avant = `f11dda2` (production), après = ce lot ; serveur de démo local, mêmes scripts. `scripts/perf_measure.js`
(3 passages, `docs/measures/perf-2026-11-29-lot3.json`) et `scripts/ux_audit.js`
(`docs/measures/ux-audit-2026-11-29-lot3-{before,after}.txt`).

| Mesure                                                                    | Objectif | Avant                         | Après                                    |
| ------------------------------------------------------------------------- | -------- | ----------------------------- | ---------------------------------------- |
| Éléments interactifs visibles à l'accueil, bureau 1440 px                 | ≤ 15     | 23                            | **17**                                   |
| … relevé `ux_audit.js` 1280 px (compte aussi 3 champs fichier invisibles) |          | 26                            | **20**                                   |
| Jargon dans Réglages (vLLM, localStorage, « mode »…)                      | 0        | 3                             | **0**                                    |
| Requêtes au chargement à froid (dont la page affichée / préchargement)    | < 15     | 61 (60)                       | **56 (44)**                              |
| Requêtes d'une visite répétée                                             | 1        | 61 (59 fichiers revalidés)    | **2** (la page et `/api/health`, 0 fichier) |
| Cartes de l'accueil affichées, téléphone en 4G lente                      | < 2,5 s  | 10,0 s (9 976–10 033 ms)      | **2,67 s** (2 619–2 719 ms)              |
| Cibles < 44 px sur téléphone : Empreinte / À propos                       | 0        | 0 / 1                         | **0 / 0**                                |
| Débordements à 360 px, sans nom accessible, tiers, erreurs                | 0        | 0                             | 0                                        |

Les 17 éléments : Empreinte, Réglages, À propos, Conversations, pastille du modèle, 6 cartes, offre Bird local
(choix du propriétaire), zone de saisie, Joindre, Outils, Réflexion, Envoyer (flèche grisée tant que la zone est vide,
comme les autres assistants). Le serveur local parle HTTP/1.1 (6 connexions) : en production (HTTP/2) les 44 fichiers
du premier écran partent ensemble ; la mesure 4G n'a pas été refaite en ligne.

### Captures regardées

Accueil 360 et 1280, clair et sombre ; Réglages 360 clair, 1280 sombre ; Empreinte 360 sombre et 1280 clair ; À propos
360 clair ; un tour (photos) 360 clair et 1280 sombre ; Bird local (offre de l'accueil 360, réglages).

### Tests

pytest complet (3 097), ruff, banc des déclenchements 2794/2794, `node --test` 160/160 ; e2e verts : `home_quick`,
`lot3`, `ux_pass`, `reflexion`, `canvas`, `chat_free_pictures`, `answer_content`, `bird_local` (4 configurations).

### Reste à faire

- Moins de 15 requêtes à froid : demande de regrouper les modules (outil de build ou concaténation côté serveur) ;
  non fait, risqué pour la production sans preuve complète du déploiement Vercel.
- 4G lente : 2,67 s mesurées en local (HTTP/1.1) contre 2,5 s visées ; à mesurer en production (HTTP/2) avant tout
  autre changement. Piste sûre : charger à la demande `footprint.js`, `research.js`, `agents.js` (hors premier écran).
- Accueil à 17 éléments : la cible de 15 demanderait de regrouper Joindre et Outils (un seul « + », comme Claude) ou
  de réunir Empreinte / Réglages / À propos dans un menu ; à décider.
- Déjà en échec sur `f11dda2`, même erreur (non liés à ce lot) : `canvas_docs` téléphone (sélecteur de versions caché
  dans la feuille d'outils), `conversation` m360 sombre (R4, le canevas du deck ne s'ouvre pas), `nextsteps` bureau
  sombre, `footprint` (pas de `.fp-answer` : une réponse de démo n'a pas d'énergie).

### Relecture adverse du lot 3, après déploiement (29/11)

Production lue (`https://www.askbird.io`, version d'assets `d624498f44bf` = `cea61fd`, quelques chargements) :
aucune erreur, aucune ressource manquante, aucune requête tierce, CSP intacte ; `/` en `no-cache`, fichiers versionnés
en `immutable`, feuille unique gzip ; ordre « Présentation » puis « Site & mini-app » et titre gardés ; pas de démo à
côté du modèle en pause ; offre Bird local « Bêta » sans sondage avant le clic.

Corrigé :

- `#reglages-modele` (et « Plus de réglages », la ligne ou la tuile Bird local quand il ne tourne pas) faisait défiler
  la fenêtre elle-même : barre du haut hors de l'écran au-dessus d'une bande vide (193 px sur bureau, 61 px sur
  téléphone), sans moyen de revenir (`body { overflow: hidden }`). Seul le défilement de la page bouge maintenant.
- « Bird fait une pause… » sur téléphone : le point restait seul sur une ligne au-dessus de sa phrase (vu en
  production). La ligne est du texte simple.
- Un téléphone qui touche la tuile Bird local ne sonde plus 127.0.0.1 (ni invite « réseau local ») : il affiche la
  ligne « ouvrez cette page sur votre ordinateur ».
- « bêta » aussi sur la pastille de l'en-tête, la ligne de l'accueil et la tuile quand Bird local est utilisé.
- Météo datée (démo) : de nouveau deux suites (« Et le lendemain ? », « Ce week-end »).
- `canvas_docs` téléphone : la spec ouvre la feuille ⋯ avant de choisir une version (vert).

Reste (non corrigé) : en échec à l'identique sur `f11dda2` (vérifié sur un serveur de cette version) : `nextsteps`
(attend zéro puce juste après l'envoi, la démo les envoie aussitôt ; 4 configurations), `agent_mode` (« file card
shown »), `brand` (accueil à 360 px qui défile dans sa fenêtre), `office_editor` (`.deck-stage .slide-canvas`),
`footprint` (pas de `.fp-answer` en démo), `conversation` m360 (R4 : le canevas du deck ne s'ouvre pas seul sur
téléphone, par choix du lot 2 — la spec attend encore l'ouverture) ; Empreinte : le chevron de « Pourquoi les petits modèles… » est à droite quand les
autres sont à gauche ; la démo fait 7 diapositives quand on en demande 5 ; le crayon reste visible (grisé) sur un chat
vide au téléphone ; 56 requêtes à froid.
