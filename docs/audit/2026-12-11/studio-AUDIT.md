# Audit Bird AI Studio — 11/12/2026

> Demande du propriétaire : « l'agent studio marche très mal il faut clairement l'améliorer » ; 21:25 UTC : « il faut
> pouvoir ajouter des sources documentaires aussi ». Cet audit mesure, ne corrige rien.

## Méthode

- **Application locale**, deux instances : démo (`scripts/serve.py --demo`, port 9840) pour les écrans, modèle réel
  (`scripts/serve.py --from-env`, port 9842, `bird-35b-fast`) pour la qualité. Serveur MCP de test
  (`tests/fixtures/fake_mcp.py`, port 9841).
- **Parcours Playwright** comme une personne : 1440 px et 360 px, clair et sombre (4 configurations pour le parcours
  principal, 2 pour le second : serveurs, publication, versions, chat). Scripts : `/tmp/…/scratchpad/audit/ui.js`,
  `ui2.js` (non versionnés). Captures : `docs/screenshots/studio-audit-2026-12-11/` (147 images, regardées
  par échantillon : chaque écran au moins une fois en 1440 et en 360).
- **Appels réels au modèle : 11 requêtes** à l'application (6 brouillons / améliorations, 5 tours d'agent dont 2 dans
  le Testeur et 3 dans le chat). Un tour d'agent peut contenir plusieurs générations (choix des compétences, appels
  d'outils). Créneau unique partagé avec d'autres agents : files d'attente possibles, temps à lire comme des ordres de
  grandeur.
- **Limite de l'environnement** : la recherche web et les connecteurs de la bibliothèque (Context7, DeepWiki…) ne
  sont pas joignables d'ici (egress refusé) ; les échecs `web_search` ci-dessous viennent de là, pas du produit.

## Chiffres mesurés

### « Décrivez votre agent » (modèle réel, 3 descriptions du propriétaire)

| Description | Nom | Outils | Règles | Temps | Remarque |
|---|---|---|---|---|---|
| un agent qui résume mes réunions et propose des actions | Résumeur de réunions | **aucun** | 5 | 4,1 s | ni `read_file` ni `make_document` : il ne peut ni lire un fichier joint ni livrer un Word |
| un agent de veille sur l'énergie solaire qui cite ses sources | Veille solaire | web_search, read_page | 5 | 2,0 s | **5 règles sur 5 copiées mot pour mot** de l'exemple du prompt, amorce « Mon brief du matin » recopiée |
| un agent qui m'aide à préparer mes cours de maths de 4e | Cours de maths de 4e | **aucun** | 5 | 2,0 s | ni `plot_function`, ni `make_document`, ni `make_sheet` ; règle « ne donne pas la solution sans demander si l'élève… » alors que la personne est l'enseignant |

Résumé : noms français 3/3 ; ≥ 4 règles 3/3 ; outils pertinents **1/3** ; copie de l'exemple **1/3** ; médiane 2,0 s.

### « Améliorer avec Bird » (modèle réel)

| Demande | Agent de départ | Résultat | Temps |
|---|---|---|---|
| « plus formel » | Résumeur de réunions | **agent rendu identique** (consignes, outils, nom) | 2,2 s |
| « ajoute la météo » | (le même) | **identique**, `get_weather` non ajouté | 2,1 s |
| « ajoute la météo et vouvoie la personne » | Veille solaire | **identique** | 2,7 s |

**Améliorations effectives : 0/3.** La page affiche alors « Bird n'a rien changé. » (`studio.ai.same`) : impasse.

### `scripts/studio_draft_eval.py`

- Mode script (démo / filet), 31 cas : schéma 100 %, outils 100 %, aucun serveur inventé 100 %, injection 100 %,
  amélioration garde l'agent 100 %, ≥ 4 règles 100 %, noms français 100 %, médiane 0,0 s.
- Mode `--app` (31 appels réels) **non lancé** : hors budget d'appels (≈ 12). Le sous-ensemble ci-dessus en tient lieu.
- **Le banc ne voit pas les défauts mesurés** : `kept` (l. 117-118) vérifie seulement que le nom et le début des
  consignes sont gardés — une amélioration qui ne change rien passe à 100 % ; `rules`/`name_lang` acceptent « M'aide à
  préparer » et « Un agent de veille » (noms du filet scripté) ; aucune mesure de copie de l'exemple, ni des outils
  attendus pour un agent sans famille dans `CASES`.

### Tours d'agent (Testeur et chat, modèle réel)

| Tour | Mode | 1er mot | Total | Outils | Compétence | Respect des consignes |
|---|---|---|---|---|---|---|
| Veille solaire, « Quoi de neuf cette semaine… » | Testeur | 3,9 s | 5,7 s | web_search ✗ (egress) | — | oui : dit qu'il ne sait pas, rien d'inventé |
| Résumeur + compétence `compte-rendu-reunion`, notes collées | Testeur | 1,4 s | 4,1 s | — | choisie par le modèle | titres exacts 3/3, ligne finale ✓ |
| (le même) | Chat | 2,7 s | 6,4 s | — | choisie par le modèle | titre « Actions (tableau…) » raccourci : 2/3 exacts ; Réflexion + raisonnement en plus |
| Cours de maths, « Prépare un cours sur les fonctions affines » | Chat | 1,6 s | 14,4 s | aucun | — | oui (définition, exemple, exercices progressifs) ; tutoie l'enseignant comme un élève |
| Veille solaire + **base de connaissances jointe (`#`)** : « D'après mes documents, combien a produit la centrale de Lacq en 2026 ? » | Chat | 2,3 s | 10,7 s | **web_search ×2, search_knowledge jamais offert** | — | **faux** : « La recherche web n'a rien donné » alors que le passage joint disait 4,2 GWh |

Pas de boucle ni de blocage observés. Compétences : 2/2 choisies par le modèle, appliquées 2/2.

### Interface (démo)

- Réponse démo du Testeur : 831-888 ms (6 modèles × 4 configurations) ; brouillon scripté 43-118 ms.
- Erreurs console : 0 sur le parcours principal (4 configurations) ; 1 sur le second (502 attendu : serveur MCP de test
  sans jeton, « Ce serveur demande un jeton. » en 3,1 s).

## Défauts, classés

Sévérité : **critique** (fonction annoncée qui ne marche pas, réponse fausse), **majeur** (qualité nettement sous les
références), **moyen**, **mineur**.

| # | Sévérité | Défaut | Preuve | Cause (fichier:ligne) |
|---|---|---|---|---|
| 1 | critique | **Aucune source documentaire possible pour un agent**, et une base jointe au chat est **ignorée** quand un agent Studio répond : `search_knowledge` est retiré, le modèle cherche sur le web et répond faux | tour « Lacq » ci-dessus (web_search ×2, réponse fausse) ; `11-editor-bottom-*.png` (sections : Description, Consignes, Amorces, Outils, Avancé — aucune « Sources ») ; `16-chat-hash-menu-*.png` (le `#` reste offert avec l'agent) ; `cleanAgent({tools:["search_knowledge",…]})` du navigateur rend `["web_search","get_weather"]` | `birds/web/backends.py:4123` (outils = outils de l'agent seulement), `birds/web/studio/spec.py:26` (`DEFAULT_TOOLS` sans lui), `birds/web/static/studio-data.js:23-34,143-154` (`TOOL_GROUPS` sans `search_knowledge` : retiré en silence), pas de champ « sources » dans `spec.clean_agent` (`spec.py:69-109`) |
| 2 | critique | **« Améliorer avec Bird » ne change rien** avec le modèle réel : 0/3, la page dit « Bird n'a rien changé » | tableau « Améliorer » ; démo : la demande est collée en règle (« - Ajoute la météo. », `06-refine-meteo-1440-light.png`) | `birds/web/studio/draft.py:57-68` (prompt de conception, pas de modification : rien ne dit « applique la demande à l'agent actuel ») ; `draft.py:338-341` (l'agent actuel envoyé en JSON sans `reflexion`, la demande noyée dedans) ; `draft.py:349-359` (aucune vérification que quelque chose a changé, aucun nouvel essai) ; `draft.py:266-279` (démo : demande recopiée en règle) |
| 3 | majeur | Brouillons pauvres en outils (1/3 pertinents) et **copie de l'exemple** (veille : 5/5 règles identiques) | tableau « Décrivez » | `draft.py:343` (outils donnés par leurs **seuls noms** : 47 noms, 638 caractères, aucune description — « get_brief », « energy_now » ne disent rien) ; `draft.py:82-91` (un seul exemple, celui de la veille web, recopié dès que le sujet est proche) |
| 4 | majeur | Le banc des brouillons ne mesure pas ce qui casse (amélioration sans effet, copie, outils manquants, noms du filet) | section `studio_draft_eval.py` | `scripts/studio_draft_eval.py:117-118` (`kept`), `:71-72` (heuristique de nom), `CASES` sans « outils attendus » pour réunions / cours |
| 5 | majeur | **Testeur ≠ chat** : le Testeur envoie `agent: "off"` et jamais le niveau de réflexion de l'agent ni les bases ; le chat applique la Réflexion (raisonnement, +2,3 s) et suit moins la compétence (2/3 titres contre 3/3) | tours « Résumeur » Testeur / chat | `birds/web/static/studio.js:2213` (corps du Testeur) vs `birds/web/static/studio-pick.js:30-35` (corps du chat) ; le serveur ne prend pas le niveau dans la charge utile de l'agent (`birds/web/studio/runner.py`, `spec.py:96-104` le valide mais rien ne l'applique côté serveur) |
| 6 | majeur | Un agent Studio **sort de la boucle « l'agent a la main »** (agent-first) et du canevas : un agent « Comptes rendus » dont la consigne dit « produis un document Word » passe par l'ancien chemin | lecture du code ; à mesurer (aucun appel dépensé) | `birds/web/backends.py:4429-4437` (`af = studio is None and …`, `cplan = None if studio is not None`) |
| 7 | moyen | Consignes de l'agent ajoutées **après** tout le prompt système de Bird, sous un titre qui dit qu'elles « complètent » les règles : le rôle (« Tu es … ») arrive en dernier, après des milliers de caractères de règles générales | lecture ; effet sur le suivi à mesurer avant / après | `birds/web/studio/runner.py:111-126`, `HEAD` l. 31-36 |
| 8 | moyen | Parcourir les modèles **crée des agents** : 7 modèles essayés dans le Testeur = 7 « Brouillon » dans la liste | `07-list-many-1440-dark.png`, `04-list-after-templates-*.png` | `birds/web/static/studio.js` (brouillon enregistré au premier test, `scheduleDraft`) |
| 9 | moyen | Fenêtre « Nouvelle compétence » : erreur rouge « Le champ « description » est obligatoire. » **avant toute saisie**, et le mot « description » ne correspond à aucun libellé (le champ s'appelle « Quand l'utiliser ») | `08b-skill-new-1440-dark.png` | `birds/web/static/studio.js:1789-1793` (`paint()` à l'ouverture), clés `studio.skill.no_description` (`studio-i18n.js`) |
| 10 | moyen | Filet scripté (démo, et modèle en panne sur un nouvel agent) : noms « Un agent de veille », « M'aide à préparer », « Résume mes réunions » ; consignes à la 1re personne de la personne (« m'aide à préparer mes cours ») | `05-describe-*.png`, `07-list-many-*.png` | `draft.py:282-313` |
| 11 | mineur | Rôle confus des brouillons « pour un enseignant » : l'agent tutoie l'utilisateur comme un élève (« Veux-tu que je montre la solution ? ») ; descriptions au « tu » (« tes notes »), les modèles intégrés vouvoient | tour « maths », brouillons | `draft.py:71-91` (rien sur le destinataire ni le vouvoiement) |
| 12 | mineur | 360 px : « Utiliser dans le chat » n'est qu'une icône de bulle, titre et état tronqués (« Comptes r… », « Brouillon · jamais… ») | `02-tpl-minutes-editor-360-light.png`, `03-tpl-watch-tester-360-dark.png` | `studio.js` (en-tête de l'espace de travail), `studio.css` |
| 13 | mineur | Échap dans « Bibliothèque » (onglet Serveurs MCP) quitte le Studio pour le chat, sans avertissement | parcours `ui2.js` (`99-failure-1440-light.png`) | `studio.js:2300-2310` (Échap remonte d'un niveau ; la bibliothèque n'est pas un niveau) |
| 14 | mineur | Compétences et serveurs MCP cachés sous « Avancé » (« Auto · 0 compétences · 0 outils MCP ») : la richesse de l'agent n'est pas visible là où on le construit | `11-editor-bottom-1440-light.png`, `12-published-360-dark.png` | `studio.js` (section `sd-adv`) |
| 15 | info | Raison de confirmation : un outil MCP **en lecture seule** reçoit le texte « un résultat contenait des instructions » même hors contamination (table choisie par `t.read_only`) ; la carte « serveur MCP · avec votre accord · Service externe » sur l'outil projet de Bird est traitée par un autre lot (`mcp-step.js`) | lecture | `birds/web/studio/runner.py:95` |

Ce qui marche bien : compétences (choix par le modèle 2/2, appliquées 2/2), honnêteté sans outil (« je ne peux pas
vous donner d'actualités datées »), versions et restauration (`13b-versions-v2-1440-light.png` : v1 / v2, « Description
modifiée », Restaurer), bibliothèque de connecteurs lisible (`10b-connector-library-1440-light.png`), aucune erreur
console, 360 px et sombre propres.

## Comparaison avec les meilleurs constructeurs d'agents

| | ChatGPT GPTs | Claude Projects | Qwen Chat / Kimi | Qwen Code (sous-agents, skills) | Bird Studio aujourd'hui |
|---|---|---|---|---|---|
| Création | onglet « Create » conversationnel (le constructeur pose des questions, remplit « Configure ») | instructions + fichiers, pas d'assistant | modèles prêts + description | fichier Markdown (frontmatter `name`, `description`, `tools`) | phrase unique → brouillon (bon) ; amélioration en panne (#2) |
| **Connaissances** | « Knowledge » : jusqu'à 20 fichiers, recherche auto, citations | fichiers du projet en contexte / RAG, citations | fichiers joints à l'agent | fichiers du dépôt | **aucune** (#1) |
| Outils | 4 capacités (Web, Canvas, Images, Code) + Actions | outils du compte | quelques capacités | liste `tools` explicite | 6 familles + MCP (bon), mais brouillon sans outils (#3) |
| Prompt système | consignes du GPT **en tête**, puis connaissances, puis outils | consignes du projet + fichiers | rôle en tête | corps du fichier = prompt du sous-agent | consignes **après** tout Bird (#7) |
| Aperçu | « Preview » = même moteur que le chat | — | — | — | Testeur différent du chat (#5) |
| Versions / partage | publier, lien, GPT Store | partage d'équipe | partage | dans le dépôt | versions + export (bon) |

Ce qui manque surtout à Bird : les sources documentaires de l'agent, une amélioration conversationnelle qui modifie
vraiment, un aperçu identique au chat, et des consignes d'agent qui passent avant le reste.

## Où vivent les sources documentaires d'un agent (décision)

- **Les documents restent sur l'appareil**, dans les bases de connaissances existantes (IndexedDB `bird-knowledge`,
  `knowledge.js` / `knowledge-data.js`) : même confidentialité que les bases (le serveur lit un fichier le temps de
  l'indexer et ne garde rien), même lecteurs, même BM25, même visionneuse et mêmes citations. Pas de seconde machinerie,
  pas de stockage de documents côté serveur, CSP inchangée.
- **L'agent ne porte que des références** : `knowledge: [{id, name}]` (3 bases au plus), dans le navigateur comme dans
  le compte. « Ajouter des fichiers » dans le Studio crée (ou complète) une base « Sources · <nom de l'agent> » par la
  route existante `POST /api/knowledge/index` ; « Joindre une base » choisit une base existante.
- **Pourquoi** : un agent enregistré dans le compte peut s'ouvrir sur un autre appareil ; ses documents n'y sont pas
  tant que la synchronisation scellée (docs/SYNC.md) n'est pas branchée. La page le dit (« Sources absentes de cet
  appareil : ajoutez-les ici ») plutôt que de copier des documents sur le serveur. Un export d'agent ne contient que les
  noms des sources.
- **À chaque tour (Testeur et chat, même code)** : le navigateur présélectionne les passages des bases de l'agent avec
  le BM25 local et les envoie dans le champ `knowledge` existant (8 bases, 80 passages, 72 000 caractères) ; le serveur
  garde `search_knowledge` dans les outils du tour ; **le modèle décide** s'il cherche (`search_knowledge`), cite
  document et page ; le texte des documents reste une **donnée** (`guard.UNTRUSTED_NOTE`, jamais une consigne).
- **Limites affichées** (celles des bases) : formats PDF, Word, Excel, CSV, Markdown, texte ; ≈ 2,5 Mo par fichier ;
  600 000 caractères par document ; 30 documents par base ; 3 bases par agent. Refus avec leur raison (format, taille,
  document scanné sans texte, fichier abîmé, lecture trop longue) : le bilan existant de l'indexation.

## Plan de correction — deux lots disjoints par fichiers

### Lot A — qualité du tour d'agent (serveur)

Fichiers : `birds/web/studio/{spec,runner,draft,api,demo,store}.py`, `birds/harness/extras.py`, `birds/web/backends.py`
(bloc Studio seulement : l. 4117-4123, 4375-4380, 4429-4437), `scripts/studio_draft_eval.py`, `tests/test_studio*.py`,
`birds/web/studio/STUDIO.md`, `docs/MCP.md`.

1. **Sources documentaires, serveur** : champ `knowledge` dans `spec.clean_agent` (≤ 3 `{id, name}`, motifs de
   `knowledge_api`), conservé par `clean_payload`, le stockage compte (vérifier la fonction SQL du store) et l'export ;
   `backends.py:4123` : `search_knowledge` gardé quand le tour porte `knowledge` (sources de l'agent ou `#`) ; une ligne
   système qui nomme les sources de l'agent comme données ; tests : base jointe → outil offert, document piégé reste
   une donnée, Testeur = chat ; mesure : question « Lacq » 0/1 → attendu 1/1 avec citation.
2. **« Améliorer » qui modifie** : prompt de modification (« applique la demande à l'agent actuel, change ce qu'elle
   demande, garde le reste »), catalogue d'outils décrit, vérification que la réponse diffère (sinon un second essai,
   puis une erreur claire, jamais « rien changé » en silence) ; démo : plus de demande recopiée en règle.
3. **Brouillons** : outils présentés avec une ligne de description par famille ; 2-3 exemples variés (pas seulement la
   veille) ; vouvoiement et destinataire (« la personne qui t'écrit ») ; noms du filet scripté corrigés.
4. **Banc** : `studio_draft_eval.py` mesure l'effet d'une amélioration (`changed` : consignes changées pour « plus
   formel », `get_weather` ajouté pour « ajoute la météo »), la copie de l'exemple, les outils attendus des 3 cas du
   propriétaire ; option `--cases` pour un sous-ensemble réel dans le budget d'appels. Chiffres avant / après notés.
5. **Testeur = chat côté serveur** : le niveau de réflexion vient de l'agent validé (payload), pas du navigateur.
6. **Ordre du prompt** : bloc de l'agent (rôle + consignes) placé avant les règles générales non essentielles, ou
   annoncé comme prioritaire sur le ton et le format ; mesuré avant / après (respect des consignes sur 6 tours fixes).
7. **Agent-first pour les agents Studio** (`backends.py:4429`) : à mesurer avant de basculer (livrables canevas, Word).
8. `runner.py:95` : texte de raison juste pour un outil en lecture seule.

### Lot B — interface et parcours du Studio

Fichiers : `birds/web/static/studio.js`, `studio-data.js`, `studio-lib.js`, `studio-i18n.js`, `studio-templates.js`,
`studio-pick.js`, `studio-connectors*.js`, `studio.css`, `tests/js/studio*.test.mjs`, `tests/e2e/studio*.spec.js`,
`scripts/studio_perf.js` (jamais `studio-chip*`).

1. **Sources documentaires, interface** : section « Sources » visible dans l'éditeur (pas sous « Avancé ») :
   « Ajouter des fichiers » (import des fonctions de `knowledge.js` / `knowledge-data.js`, sans les modifier) et
   « Joindre une base » ; liste des documents (type, pages), bilan des refus avec leur raison, limites affichées, état
   « absentes de cet appareil » ; `D.cleanAgent` garde `knowledge` ; Testeur et chat (`studio-pick.js studioPayload`)
   envoient les passages présélectionnés ; carte « Dans vos documents » et visionneuse dans le Testeur comme dans le
   chat. Clair / sombre, 360 px et bureau, captures regardées.
2. **Amélioration lisible** : après « Améliorer », les champs changés surlignés avec un aperçu avant / après ; si rien
   n'a changé, une phrase utile et 2-3 suggestions cliquables, jamais une impasse.
3. **Testeur = chat** : même corps de requête que le chat (`studio.js:2213` : niveau de l'agent, sources).
4. **Modèles** : essayer un modèle ne crée pas d'agent tant qu'il n'est ni modifié ni publié (ou brouillons d'essai
   effacés en quittant).
5. **Compétence** : pas d'erreur avant la première saisie ; messages avec les libellés du formulaire (« Quand
   l'utiliser »).
6. **360 px** : « Utiliser dans le chat » avec libellé (ou menu), titre et état lisibles.
7. **Échap** dans la bibliothèque : revient à « Mes serveurs », ne quitte pas le Studio.
8. Compétences et serveurs MCP visibles dans l'éditeur (résumé + ajout) au lieu d'« Avancé » seul.

### Hors des deux lots

- `birds/web/static/mcp-step.js` (autre agent) : la carte de l'outil projet de Bird ne doit pas dire « serveur MCP ·
  avec votre accord · Service externe ».
- `birds/web/static/knowledge*.js` : si le lot B a besoin d'une fonction non exportée (index d'un fichier pour une base
  donnée, présélection par liste de bases), l'export est ajouté sans changer le comportement de la page Connaissances.
- Le banc des déclenchements (`scripts/trigger_bench.py`, 38565/38565) doit rester intact après A.
