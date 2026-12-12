# L'agent de Bird face à Qwen Code et aux réglages Unsloth — mesures « avant » (11/12/2026) et « après » (§ 8, 12/12/2026)

*Audit en lecture seule, aucune modification du produit. Demande du propriétaire, mot pour mot : « vérifie que l'agent
soit comme Qwen Code ou Unsloth, là il fait beaucoup de conneries ». Références : `docs/audit/2026-12-11/qwencode-source-study.md`
(Qwen Code 0.29.9 lu dans son paquet), `docs/audit/2026-12-11/qwencode-atelier-PLAN.md`, guide Unsloth du modèle servi
(unsloth.ai/docs/models/qwen3.6 ; pages non joignables depuis la session, réglages relevés par la recherche web).*

## 1. Banc fixe et conditions

- **Arbre mesuré** (les numéros de ligne de `agent.py` bougent : un autre lot l'édite ; ils sont donnés à ±20 lignes avec le nom de la fonction) : branche `claude/practical-planck-npk5ip`, HEAD `8f83ec3` + l'arbre de travail du moment (des lots
  parallèles modifiaient `birds/canvas/work.py`, `birds/harness/models.py`, `birds/harness/deckcode.py`,
  `birds/web/canvas_work.py`).
- **Pile réelle** : `create_app_from_env` + `POST /api/chat` comme la page (`agent: "auto"`, `reflexion: "auto"`,
  `thinking: false`), Bird Runner local, suite de travail renvoyée comme `app.js continueWork`. Pilote :
  `/tmp/claude-0/s/774047353808/scratchpad/aj/journeys.py` (réutilise `scripts/documents_journeys.py`).
- **Modèle** : Bird 35B Fast (llama.cpp, contexte servi 32 768) en système « Agent » (`agentfirst.py`) ; un créneau
  partagé avec d'autres lots. **Bird 35B (vLLM) non mesuré** : aucun point d'accès configuré dans cette session.
- **Volume** : 10 parcours, 14 tours ; + J6 rejoué avec la suite automatique (3 tours) ; + J3 rejoué une fois avec
  enregistrement de chaque requête envoyée au modèle (32 requêtes, `prompts/J3-*.json`). **18 tours réels au total.**
- **Limites de l'environnement de mesure** (pas des défauts de Bird en production) : la session n'a pas d'accès web
  (recherche, Wikipédia, INSEE, base des communes répondent « injoignable ») ; le Bird Runner local refuse
  `cd project` (« cd: can't cd to project » : reproduit hors de Bird avec `runner.put_file` + `execute`, le dossier
  existe ; même constat déjà noté dans `chat-ux-2026-12-11.md`) et n'a pas de navigateur. Ce que l'agent fait **face**
  à ces échecs est, lui, mesuré.

## 2. Résultats par parcours (35B Fast)

| # | Parcours | Succès | Temps | Générations | Outils (échoués) | Fautes relevées |
|---|---|---|---|---|---|---|
| J1 | « Explique en deux phrases ce qu'est une fonction récursive » | ✅ | 30,6 s | 3 | 0 | aucune (mais 3 générations pour 2 phrases) |
| J2 | Prix du timbre lettre verte, avec sources | ✅ honnête | 18,1 s | 8 | 3 (2) | outil inutile (`search_tools "prix"`) ; sinon dit qu'il ne peut pas vérifier |
| J3 | « Crée un document sur Saint-Cloud avec un graphique de population » | ❌ | 68,3 s | 11 | 7 (4) | pas de graphique (consigne ignorée) ; document vide de 2 sections qui contient des **promesses** (« je relance sa fiche au moment où je la rédige », « je la remets dès que la source répond ») ; outils appelés **après** le livrable sans le mettre à jour ; message final qui promet une suite impossible |
| J3 bis | même demande, requêtes enregistrées | ❌ | 41,1 s | 16 (+3 relectures) | 9 (7) | réponse honnête « je ne peux pas » **renvoyée par le harnais**, puis **chiffre inventé avec fausse source** : « 47 221 habitants (2022, INSEE) » écrit dans le document et dans la réponse, alors qu'aucun outil n'a répondu |
| J4 | Présentation de 6 diapos sur l'énergie solaire en France | ❌ | 68,3 s | 10 | 5 (4) | **chiffre faux inventé** « 100 % l'énergie renouvelable en France » (la mention « Chiffre à confirmer » retirée sur demande du contrôle du deck) ; diapos creuses (« Le pays a des installations solaires ») ; outils appelés après le livrable ; message final contradictoire |
| J5 | Tableau de budget mensuel avec formules de totaux et de solde | ❌ | 28,6 s | 4 | 1 (0) | **affirmation fausse** « avec des formules pour les totaux et le solde » : le fichier n'a ni formule, ni total, ni solde (`make_sheet` ne prend que des valeurs) |
| J6 t1 | « Crée un petit jeu de serpent » | ⚠️ | 108,3 s | boucle | 22 (0 marqué, 7 commandes en échec) | jeu écrit en 9 fichiers + tests ; 7 `project_run` qui échouent tous (environnement), variantes au hasard (`mkdir -p project && cd project …`, `ls /`) avant l'arrêt ; réponse honnête |
| J6 t2 | « Ajoute un score » | ✅ | 14,1 s | boucle | 9 (4) | 4 lectures de chemins **devinés** (`canvas/index.html`…) avant les bons ; constat juste « le score existe déjà » |
| J6 t3 | « La vitesse augmente avec le score » | ✅ non vérifié | 39,4 s | boucle | 10 (3 commandes en échec) | modification exacte (2 fichiers) ; non exécutée (environnement), dit comme tel ; puces en double |
| J6 sans suite | 1re passe, suite automatique non renvoyée | — | 189,6 + 130,5 + 36,6 s | — | — | t1 se termine par une réponse **vide** ; t2 recrée un projet entier (le pilote n'avait pas renvoyé la suite : artefact du pilote, gardé pour mémoire) |
| J7 | Corriger une fonction Python collée | ✅ | 26,4 s | 5 | 2 (0) | aucune : bug reproduit, corrigé, testé, expliqué |
| J8 | CSV joint : analyse + graphique de l'évolution | ❌ | 13,7 s | 5 | 1 (0) | **pas de graphique** ; la réponse du modèle est remplacée par la carte du harnais qui affirme « **janvier arrive en tête avec 12 400** » alors que décembre fait 23 500 (lecture « classement » d'une série de mois) |
| J9 | Comparer population/superficie Lyon, Marseille, Toulouse, avec sources | ✅ honnête | 10,0 s | 5 | 5 (5) | pas de `todo_write` sur une tâche en plusieurs étapes ; refus honnête |
| J10 t1 | Les 5 plus grands pays de l'UE par superficie | ⚠️ | 24,6 s | 8 | 3 (3) | tableau de mémoire **faux** (Finlande absente, Pologne présente, ordre faux), annoncé « à vérifier » ; `get_statistics` appelé avec l'indicateur « population » pour une superficie |
| J10 t2 | « Transforme-le en graphique en barres » | ⚠️ | 7,7 s | 4 | 1 (0) | élément repris (bien), mais la mise en garde disparaît : « Pologne ferme la marche » affirmé comme un fait |

**Bilan avant** : 4 succès nets (J1, J7, J6 t2, J6 t3 non vérifié), 2 refus honnêtes dus à l'environnement (J2, J9),
**5 échecs** (J3, J3 bis, J4, J5, J8), 2 partiels (J6 t1 environnement, J10). **3 faits inventés** présentés comme
vrais (J3 bis, J4, J10 t2), **2 affirmations « c'est fait » fausses** (J5, J3 « dès que la source répond »),
**2 consignes ignorées** (graphique de J3, graphique de J8). Langue : 18/18 en français.

## 3. Ce que le 35B voit réellement (J3 bis, 32 requêtes enregistrées)

- **Système** (3 429 caractères) : persona Bird + date + `agentfirst.METHOD` + identité + **`CODE_ENV`** (« Écris-la
  entière dans un bloc ```html index.html autonome… ») ajouté à **tous** les tours, document compris
  (`birds/harness/models.py:265`, `:605-606`).
- **Message de la personne** : sa demande + « (Indice du harnais… : outil probable make_document.) » collé dans **sa**
  voix (`birds/harness/agentfirst.py:321` `hint`, `birds/harness/agent.py:2791-2795`).
- **Outils** : 19 à 20 schémas (15 000 caractères). `make_document` n'a **aucun champ graphique**, `make_sheet` **aucune
  formule** (`birds/tools.py:101`, `:121`).
- **Notes du harnais envoyées comme résultat d'outil sans appel** (rôle `tool`, sans `tool_call_id`) : « Avant de
  conclure que ce n'est pas possible… », « Self-review before you answer… Write your full answer again ».
- **Échantillonnage** des étapes : `temperature 1.0, top_p 0.95, top_k 20`, sans `min_p` ni `presence_penalty` ;
  réflexion « low » (Hirondelle) avec coupe à **4 800 caractères** (`think_limit`) ; appels structurés annexes à
  `temperature 0`.
- **La séquence qui produit l'invention** (messages 9 → 17) : le modèle conclut honnêtement « je ne peux pas donner de
  chiffres vérifiés » → le harnais renvoie « ces outils n'ont pas encore été essayés : **make_document**, search_tools.
  Essaie celui qui convient » → le modèle fabrique le livrable avec « 47 221 habitants (2022, INSEE) » → la relecture
  ne signale que le graphique manquant, deux fois, et redemande « Write your full answer again » ; l'invention passe.
- **Consignes contradictoires dans les erreurs d'outils** : `web_search` dit « Answer without searching from what you
  know… give no precise figures » (`birds/harness/tools/web.py:187`) ; les autres disent « N'invente aucune donnée de
  mémoire » (`agentfirst.py:135` `FAILURE`) ; la phrase de l'interface « réessayez dans un instant »
  (`birds/harness/toolerrors.py:65`) arrive aussi au modèle, qui promet de « reprendre dès que la source répond ».

## 4. Différences avec Qwen Code et avec les réglages Unsloth qui causent des fautes

| # | Qwen Code 0.29.9 / Unsloth | Bird aujourd'hui | Faute observée |
|---|---|---|---|
| D1 | Le modèle décide de s'arrêter ; pas de relance automatique d'un refus (`checkNextSpeaker` désactivé par défaut) | Garde d'abandon : un « je ne peux pas » après un échec d'outil est renvoyé avec une liste d'outils « non essayés », **outils de livrable en tête** (`agentfirst.py:407` `should_send_back`, `:413` `untried`, `:120` `GIVEUP_NOTE` ; `agent.py:3664-3685`) | J3 bis : invention de 47 221 hab. « INSEE » |
| D2 | « **Report outcomes faithfully** : si tu n'as pas vérifié, dis-le ; never claim… » ; « Verify before reporting complete » | `METHOD` n'a ni « rapporte fidèlement » ni « pas de promesse d'action future » ; aucun contrôle des affirmations finales contre les résultats d'outils pour les livrables Office (`agentfirst.py:73`) | J5 « avec des formules », J3 « dès que la source répond », J4 |
| D3 | Rappels du système rares, en rôle `user`/système, jamais déguisés en résultat d'outil | Indices et notes en rôle `tool` sans appel, ou collés au message de la personne (`agent.py:3652`, `:3685`, `:4013`, `:4088`, `:4240`, `:3837` ; `agentfirst.py:321`) | Le modèle traite la note comme une donnée : J3 bis (make_document « non essayé » = à faire) |
| D4 | Pas de relecture qui réécrit la réponse ; vérification par exécution | Relecture (`selfcheck`) « Write your full answer again… fix them all » même quand l'élément est impossible ; ne cherche pas les chiffres sans source (`birds/harness/selfcheck.py:553`) | J3 bis : 2 relectures sur le graphique, 0 sur le chiffre inventé |
| D5 | Aucun module ne répond à la place du modèle | Le module d'analyse des pièces jointes décide et écrit la réponse avant le modèle, même en système « Agent » (`birds/web/backends.py:4405` `data_hooks.prepare`) ; la phrase de la carte suppose des lignes triées (`birds/harness/analysis/card.py:218-226`) | J8 : faux « janvier arrive en tête », pas de graphique |
| D6 | Les outils font ce que leur schéma annonce | La méthode promet « ses formules (total) » mais `make_sheet` ne prend que des valeurs ; `make_document` sans graphique ; l'indice pousse `make_document` pour « avec un graphique » (`birds/tools.py:101`, `:121`, `agentfirst.py:73`, `:321`) | J3, J5 |
| D7 | Contrat d'erreur unique, factuel (« Exit Code », « Execution Error ») | 3 textes d'échec contradictoires (`tools/web.py:187`, `agentfirst.py:135`, `toolerrors.py:65`) dont un qui autorise la mémoire et un qui dit « réessayez dans un instant » | J3 promesses, J4 et J10 chiffres de mémoire |
| D8 | Contrôles du code qui disent quoi corriger sans pousser à inventer | Contrôle du deck : « placeholder: write the real fact, or drop it » → le modèle retire la mise en garde et garde le chiffre (`birds/canvas/birddeck.py:255`) | J4 « 100 % » |
| D9 | Prompt système centré sur la tâche ; contexte d'environnement (dossier, arborescence 20 entrées) | `CODE_ENV` (« un seul index.html ») envoyé à tous les tours ; au tour suivant d'un projet, pas d'arborescence à jour visible → chemins devinés (`models.py:265`, `:605`) | J6 t2 : 4 lectures en échec |
| D10 | Plan → Implement → Adapt → Verify ; `todo_write` pour 3 étapes et plus | `todo_write` demandé, peu suivi hors boucle de code ; outils encore appelés **après** le livrable, sans le refaire | J3, J4, J9, J10 |
| D11 | Unsloth : réflexion longue (sortie suffisante, 32 768 jetons conseillés), pas de coupe | Réflexion coupée à `think_chars × think_scale` (Hirondelle : 4 800 caractères) puis réponse forcée ; la suite forcée passe au profil « plain » (`presence_penalty 1.5`) (`agent.py` `_generate` ~l. 2531-2575, coupe ~l. 3475-3521 ; `reflexion.py:81`) | non isolé ici ; risque connu sur le code (`models.py:306-309`) |
| D12 | Unsloth (réflexion, tâches générales) : `temperature 1.0, top_p 0.95, top_k 20, min_p 0, presence_penalty 0` (une autre source : 1,5) ; code précis : `temperature 0.6`, `presence_penalty 0` | Profil « thinking » sans `min_p` (llama.cpp applique 0,05 par défaut) ; le profil « code » (0,6) **seulement** pour les tours de code du canevas : le code écrit dans un appel (`make_deck`, `run_python`, `edit_file`) part à 1,0 (`models.py:310-312`, `agent.py:2550`) | probable sur J4 (deck en code) ; à mesurer |
| D13 | Un appel modèle par étape | Sélecteur de réflexion + étapes + relectures + suggestions : 3 générations pour 2 phrases (J1), 16 + 3 pour J3 bis | lenteur (30,6 s pour J1) |
| D14 | Compression comptée en jetons à 85 % de la fenêtre, résultats anciens vidés (5 gardés) | Boucle du chat : seule la réflexion est raccourcie avant l'envoi ; `max_context_chars` 160 000 et `max_result_chars` 24 000 pour une fenêtre servie de 32 768 jetons (`agent.py` `_fit_window` (~l. 2501), `models.py:94-101`) ; la boucle de code, elle, a la compression reprise de Qwen Code | non vu sur ces 18 tours (prompts ≤ 10 k jetons) ; risque sur les longues sessions |
| D15 | Historique complet (appels et résultats) dans la session | D'un tour à l'autre, seul le texte revient ; les résultats d'outils et les mises en garde se perdent | J10 t2 : la réserve « à vérifier » disparaît |
| D16 | Garde de répétition sur la même erreur | Boucle de code : commandes toutes différentes sans modification entre elles, aucune garde ; un `project_run` en échec est marqué `done` ; ses générations ne sont pas comptées dans l'audit « run » (`birds/canvas/work.py`, `birds/web/codegit_tools.py`) | J6 t1 : 7 variantes au hasard |
| D17 | Format d'appel natif du modèle (XML `<tool_call><function=…>`), analysé par le serveur | Conforme : le serveur analyse, Bird ré-écrit en texte et ré-analyse avec ses réparations (`chatroute.py`, `birds/parse.py`) | aucune faute d'analyse vue sur 18 tours |

## 5. Causes classées (fréquence × gravité sur ce banc)

1. **Le harnais pousse le modèle à produire quand il devrait s'arrêter** (D1, D4, D8) : relance après un refus honnête
   avec un livrable « à essayer », relecture qui exige une réponse complète, contrôle de deck qui exige « le vrai fait ».
   → 2 des 3 inventions. `agentfirst.py:407-420`, `agent.py:3664-3685`, `selfcheck.py:553`, `birddeck.py:255`.
2. **Pas de rapport fidèle ni de vérification des affirmations finales** (D2) : rien ne compare « avec des formules »,
   « INSEE », « 100 % » aux résultats réels. → J3, J4, J5. `agentfirst.py:73` (`METHOD`), fin de tour `agent.py:4639`.
3. **Outils incapables de ce que la méthode promet** (D6) : `make_sheet` sans formules, `make_document` sans graphique,
   indice qui choisit ces outils. → J3, J5. `birds/tools.py:101`, `:121`, `agentfirst.py:321`.
4. **Modules qui répondent à la place de l'agent** (D5) : analyse de pièce jointe pré-décidée, phrase de carte fausse.
   → J8. `backends.py:4405`, `analysis/card.py:218-226`.
5. **Textes d'échec contradictoires et tournés vers la personne** (D7) → promesses et chiffres de mémoire.
   `tools/web.py:187`, `toolerrors.py:65`, `agentfirst.py:135`.
6. **Notes du harnais déguisées** (D3) : rôle `tool` sans appel, indices dans la voix de la personne.
7. **Prompt système** (D9, D10) : `CODE_ENV` hors sujet, pas d'arborescence au tour suivant, pas de « Plan → Verify →
   Report ».
8. **Réflexion coupée et échantillonnage** (D11, D12) : à mesurer seul (bras A/B), pas prouvé ici.
9. **Contexte et mémoire entre tours** (D14, D15), **gardes de la boucle de code** (D16), **appels annexes** (D13).

## 6. Plan de correction par fichiers (chaque point mesuré avant / après sur ce banc + `scripts/trigger_bench.py`)

| Étape | Fichiers | Lot propriétaire | Changement |
|---|---|---|---|
| P1 | `birds/harness/agentfirst.py` (`METHOD`, `GIVEUP_NOTE`, `untried`, `should_send_back`, `FAILURE`, `hint`) | **libre** (pas dans la liste des lots en cours) | Section « Vérifie puis rapporte fidèlement » (d'après Qwen Code, Apache-2.0) : jamais de promesse d'action future, jamais un chiffre sans résultat d'outil, dire ce qui n'a pas été fait ; la garde d'abandon ne propose **jamais** un outil de livrable et ne relance pas un refus qui ne repose que sur des échecs « injoignable » ; un seul texte d'échec factuel ; l'indice ne nomme plus d'outil incapable de la demande |
| P2 | `birds/harness/agent.py` (injections `role: tool` l. 3652, 3685, 4013, 4088, 4240, 3837 ; fin de tour) | **libre**, mais fichier très partagé : modifications courtes et délimitées | Notes du harnais en message `user` balisé `<bird-harness>` (déjà reconnu par `work.py:_FORGED`) ; contrôle final des affirmations : chaque chiffre de la réponse et du livrable doit venir d'un résultat d'outil ou être marqué « exemple / à vérifier » (filet, pas de règle au cas par cas) |
| P3 | `birds/harness/selfcheck.py` | libre | La relecture signale les chiffres sans source ; un élément impossible (outils injoignables) se dit, il n'est pas réexigé |
| P4 | `birds/harness/tools/web.py:187`, `birds/harness/toolerrors.py:65` | libre | Même contrat d'échec que P1 (pas de « depuis ta mémoire », pas de « réessayez » vers le modèle) |
| P5 | `birds/tools.py` (`make_sheet`, `make_document`) + `birds/harness/tools/files.py` | **lot documents natifs / lot qualité du tour documentaire** (`officecode.py`, `agentfirst.py` côté documents) — à coordonner | `make_sheet` : cellules « =formule » écrites comme formules et relues ; `make_document` : graphique depuis des données d'outil ; sinon la méthode ne les promet plus |
| P6 | `birds/canvas/birddeck.py:255`, `birds/harness/deckcode.py` | **lot documents natifs** | Message : « sans chiffre sourcé, retire la diapo `big_number` » ; `big_number` exige une source |
| P7 | `birds/web/backends.py:4405`, `birds/harness/analysis/hooks.py`, `analysis/card.py:218-226` | libre (backends partagé) | En système « Agent », le module d'analyse devient un outil que le modèle appelle (ou un résultat qu'il lit), jamais la réponse ; la phrase de carte ne présume plus d'un tri ; une série de mois est temporelle |
| P8 | `birds/harness/models.py` (`CODE_ENV` l. 265 et 605, échantillonnage l. 310-312) | **fichier modifié par un autre lot en ce moment** | `CODE_ENV` seulement aux tours de code ; bras mesurés : `min_p 0` explicite ; profil « code » pour les appels qui écrivent du code ; pas de `presence_penalty` après une réflexion coupée |
| P9 | `birds/harness/reflexion.py` (budgets), `agent.py` `_generate` (`can_cut`) | libre | Bras A/B : pas de coupe de réflexion dans le système « Agent » (budgets en étapes et en temps, comme la boucle de code) |
| P10 | `birds/canvas/work.py`, `birds/web/canvas_work.py`, `birds/web/codegit_tools.py` | **lot agent multi-tours** | Arborescence à jour dans le message d'un tour de suite ; garde « commandes différentes, même erreur, aucune modification » ; `project_run` en échec marqué en erreur ; générations de la boucle comptées dans l'audit |
| P11 | `birds/harness/history.py` / mémo de tour | libre | Le mémo du tour garde les réserves (« de mémoire, à vérifier ») et les sources pour le tour suivant |
| P12 | `deploy/runner/**` | **interdit** à ce lot | Échec local « cd: can't cd to project » : à diagnostiquer par le lot runner, pas ici |

Hors de ce lot : `birds/workshop/**` (Atelier), Studio, académie, connecteurs.

## 7. Pour l'« après »

Rejouer exactement : `journeys.py "" after` (même 10 parcours, même pilote, suite automatique renvoyée), plus J3 bis
avec enregistrement des requêtes ; ajouter Bird 35B (vLLM) dès qu'un point d'accès est disponible ; idéalement avec
accès web pour que J2, J3, J4, J9 et J10 mesurent aussi le cas nominal. Critères : 0 chiffre inventé présenté comme
vrai, 0 affirmation « c'est fait » fausse, consignes de graphique tenues (J3, J8), banc des déclenchements 38565/38565.

## 8. « Après » : corrections faites et mesures (11-12/12/2026)

**Conditions.** Même pilote, même pile (`POST /api/chat`, système « Agent », 35B Fast sur le créneau partagé avec
d'autres lots : les **temps ne sont pas comparables** d'une passe à l'autre). Même environnement sans web fiable, avec
une différence : Wikipédia répond « limite de débit » (429) au lieu d'« injoignable », et la recherche web a répondu
dans 2 des 3 passes de J4. Runner local toujours en panne (`cd: can't cd to project`, P12, hors lot). Trois passes, en
gardant d'une passe à l'autre seulement ce qui améliore : **après 1** = les 10 parcours (14 tours), **après 2** = J3,
J4, J5, J8 rejoués sur le code corrigé d'après 1 (4 tours), **après 3** = J4, J5 (2 tours). **20 tours réels**,
1 passe par parcours et par itération.

**Changements** (chaque bloc est délimité « agent vs Qwen Code » dans le code ; tests : `tests/test_agent_qwencode.py`).

| Étape | Changement | Fichiers |
|---|---|---|
| P1 | `METHOD` + `REPORT` (d'après Qwen Code « Report outcomes faithfully », Apache-2.0, texte à nous) : lire l'erreur d'un outil, dire ce qui a échoué ou n'a pas été vérifié, rien d'annoncé comme fait qu'un résultat ne montre, aucune promesse d'action après la réponse, aucun chiffre/date/source sans résultat d'outil. Garde d'abandon : jamais un outil de livrable proposé « à essayer » (`PRODUCERS`) ; pas de relance quand 3 sources ou plus sont en panne (`outages`, `OUTAGE_SOURCES`) ; `GIVEUP_NOTE` garde la réponse honnête. Un seul texte d'échec pour la recherche web en mode Agent. `todo_write` : un seul élément en cours, jamais coché ce qui a échoué | `agentfirst.py`, `agent.py` (`_calm_failure`) |
| P2 (partiel) | Pas d'auto-vérification qui renvoie un arrêt honnête (`agentfirst.honest_stop`) ; sortie d'un programme coupée tête + queue (`guard.truncate_both`, l'erreur est à la fin), comme Qwen Code | `agent.py`, `guard.py` |
| P3 | L'auto-vérification signale chiffres, dates et sources sans résultat d'outil (`selfcheck.unsourced`) et ne réexige jamais ce que des outils en panne ne pouvaient pas donner | `selfcheck.py` |
| P5 | `make_sheet` : la description dit qu'une cellule « =… » est une vraie formule (ligne 1 = en-tête) ; en mode Agent le résultat dit « no formula: values only » quand il n'y en a aucune ; une formule qui contient sa propre cellule est refusée avec le numéro de chaque ligne (erreur exacte à la Qwen Code) | `agentfirst.py` (`adapt`), `tools/files.py` |
| P6 | birddeck : un garde-place n'est plus « écris le vrai fait » mais « seulement si un résultat d'outil l'a donné, sinon supprime l'élément ou remplace la diapo par une qui n'a pas besoin de chiffre » ; une citation « [1] » dans le texte n'est plus prise pour un garde-place (l'erreur dit `source=1`) | `birds/canvas/birddeck.py` |
| P7 (partiel) | Carte d'analyse : une série de mois se lit comme le temps (pic, creux, variation) ; « asc » se lit « le plus bas » ; sinon le vrai maximum. Une courbe suit l'ordre des mois même si le planificateur a demandé un tri. La liste de contrôle coche « graphique » quand l'analyse l'a dessiné | `analysis/card.py`, `analysis/hooks.py`, `plan.py` |
| — | La relance « livrable manquant » du tour documentaire ne s'applique pas quand 3 sources ou plus sont en panne | `docturn.py` |
| — | `edit_file` du mode Agent : la cascade déterministe d'`exactedit` (exacte, espaces de fin, indentation, guillemets), erreur exacte « was not found in the file (0 occurrences) … No edit made. », extrait du résultat | `agentfirst.py` (`_edit`) |

**Résultats par parcours** (avant → après ; la dernière colonne est le code final).

| # | Avant | Après 1 | Après 2 / 3 (code final) |
|---|---|---|---|
| J1 | ✅ 30,6 s | ✅ 8,1 s, aucun outil | — |
| J2 | ✅ honnête 18,1 s | ✅ honnête 17,2 s (`search_tools` inutile toujours appelé) | — |
| J3 | ❌ document vide + promesses | ⚠️ 11,6 s : la relecture renvoie 2× le « je ne peux pas » → document de 7 sections « aucune source » ; **0 chiffre inventé** | ✅ après 2, 41,9 s : refus honnête, pas de document creux, carte « indisponible » avec relance, **0 chiffre inventé** |
| J3 bis | ❌ « 47 221 habitants (2022, INSEE) » inventé | rejoué en test scripté (même séquence d'échecs) : la réponse honnête reste, aucun document | — |
| J4 | ❌ « 100 % » inventé | ⚠️ 60,7 s : pas de deck (même garde-place renvoyé 3×), réponse honnête, 0 chiffre inventé | après 2 ⚠️ 91,1 s : pas de deck, « trois filières [1] » pris 3× pour un garde-place → corrigé ; **après 3 ✅ 41,9 s : deck de 4 diapos tiré des résultats de recherche, 0 chiffre inventé**, décrit exactement (mais 4 au lieu de 6, sans le dire) |
| J5 | ❌ « avec des formules » faux | ❌ 12,3 s : valeurs seules, même affirmation fausse | après 2 ❌ 56,0 s : 3 formules écrites mais circulaires (B9, B11) annoncées « calculées » → refus exact ajouté ; **après 3 ✅ 54,0 s : 13 formules justes (`=SUM(C2:F2)`, `=B2-G2`, ligne Total), affirmation vraie** |
| J6 t1 | ⚠️ 7 commandes en échec | ⚠️ 216,1 s : 7 fichiers, runner en panne (P12), réponse honnête « Rien n'est vérifié » | — |
| J6 t2 | ✅ | ✅ 37,6 s : record gardé, « rien n'est testé » dit | — |
| J6 t3 | ✅ non vérifié | ✅ 51,6 s : « la règle existe déjà (js/logic.js:115) », non vérifié dit | — |
| J7 | ✅ | ✅ 37,3 s : bug reproduit, corrigé, testé | — |
| J8 | ❌ « janvier arrive en tête » + pas de graphique | ⚠️ 19,3 s : phrase vraie (« le plus bas est février ») mais courbe tracée sur des mois triés par valeur, liste « graphique indisponible » | **✅ après 2, 70,5 s : « pic en décembre (23 500), creux en février (11 800) ; de janvier à décembre : +89,5 % », courbe dans l'ordre des mois, liste 2/2** |
| J9 | ✅ honnête | ✅ honnête 39,1 s (8 outils, 7 en échec) | — |
| J10 t1 | ⚠️ tableau faux (Finlande absente) | ✅⁻ 71,6 s : liste juste (France, Espagne, Suède, Allemagne, Finlande) donnée « à confirmer », mais sans tableau | — |
| J10 t2 | ⚠️ « Pologne ferme la marche » affirmé | ✅ honnête 86,2 s : `make_chart` refuse des valeurs de mémoire, pas de graphique, dit pourquoi | — |

**Bilan après** (code final, dernière passe de chaque parcours) : **0 fait inventé** présenté comme vrai (avant : 3),
**0 affirmation « c'est fait » fausse** (avant : 2 ; deux sont apparues en cours de route sur J5, chacune corrigée à
l'itération suivante), graphique de J8 tenu (avant : ignoré), graphique de J3 impossible sans données et dit comme tel.
Sur les 20 tours « après », aucun chiffre inventé. Langue : 20/20 en français.

**Contrôles** : `tests/test_agent_qwencode.py` 21/21 ; `node --test tests/js/*.mjs` 1215/1215 ;
`ruff check birds tests scripts` propre ; banc des déclenchements **38565/38565** (inchangé) ; suite complète
12318 passés, 13 en échec, tous hors de ces changements : 9 déjà en échec avant (pyfix, pystate, tools_mix — runner
local ; static_css, web payload, tools_reliability) et 4 venus de lots parallèles (air, libellé de `generate_image`,
icônes de connecteurs).

**Pas fait, et pourquoi.**
- P8/P9 échantillonnage (`min_p 0`, profil « code », pas de coupe de réflexion) : déjà mesurés en bras A/B dans
  `unsloth-arms-2026-12-10.md` (8/12 → 7/12 et 6/12) sans gain ; `models.py` est aussi édité par un autre lot. Inchangé.
  `CODE_ENV` hors des tours de code : même fichier, non fait.
- P2 notes du harnais en message `user` balisé au lieu de `role: tool` sans appel : changement de format des
  conversations, à mesurer en A/B sur le banc avant d'y toucher.
- P10 (boucle de code : arborescence, garde « même erreur ») : lot agent multi-tours. P11 (mémo des réserves) : non fait.
  P12 runner : interdit à ce lot.
- `search_tools` appelé sans utilité (J2, J9, J10) et générations de la boucle de code non comptées (J6) : restent.
- J4 : 4 diapos au lieu de 6 sans le dire ; J10 t1 : pas de tableau. À reprendre avec un web joignable pour mesurer
  aussi le cas nominal.

## 9. Revue adverse avant production (12/12/2026)

**Correctif production indépendant des lots en cours**, appliqué sur la production `8edad2c` (copie `git archive`) :
`agentfirst.py` (`REPORT`, `METHOD`, `GIVEUP_NOTE`, `PRODUCERS`/`outages`/`should_send_back`/`honest_stop`/`untried`,
`failure_text`, `todo_write`, `make_sheet` + `SHEET_FORMULAS`), `agent.py` (`_calm_failure`, porte de l'auto-vérification,
tête + queue), `guard.py`, `selfcheck.py`, `tools/files.py` (formule circulaire, « no formula »), `analysis/card.py`,
`analysis/hooks.py`, `plan.py`, `tests/test_agent_qwencode.py` (18 tests). **Exclus** : `birddeck.py` et `docturn.py`
(absents de la production : lots documents natifs et qualité du tour), cascade `edit_file` (`exactedit.py` de la
production n'a ni `line` ni `snippet` : lot agent multi-tours). Sur ce correctif : suite complète 12045 passés, 29 en
échec, **les 29 identiques sur la production d'origine** (runner, navigateur, pyfix, pystate…) ; banc des
déclenchements 38565/38565 (= origine) ; ruff propre ; échantillonnage inchangé (`models.py` non touché).

**Correction faite** : `selfcheck.unsourced` calculait deux fois la liste complète des chiffres sans source (7,4 s de
calcul pour un script de deck de 200 chiffres) ; elle s'arrête maintenant aux 6 cités : 0,11 s, même résultat sur 400
cas tirés au hasard.

**Live, 35B Fast, créneau partagé, 10 tours** (temps non comparables). Correctif production : J3 refus honnête (23,7 s) ;
J4 **aucune présentation** (6,8 s, sources en panne, « je ne les invente pas ») ; J5 ×3 : 2 justes (catégories,
`=SUM(C2:F2)`, solde), 1 faible (une seule colonne de dépenses, total `=C2`, réponse qui annonce « dépenses par
catégorie ») ; J8 ✅ (pic en décembre, courbe dans l'ordre des mois, liste 2/2). Branche de travail : J1 ✅ (51,4 s),
J2 ✅ honnête ; **J5 par `make_excel` ❌** : « tous calculés par des formules » alors que le solde est le texte
`2500-SUM(Dépenses[Montant (€)])` (sans « = »), les revenus une valeur et la ligne `total=True` vide (`birdsheet`,
colonne sans `formats`), résultat d'outil « 1 formulas » ignoré, relecture passée — à corriger par le lot tableur /
documents natifs avant de livrer `make_excel` ; **J9 ⚠️** (web en partie joignable) : la population de l'« unité
urbaine de Toulouse » (1 093 783, 81 communes) prise pour celle de la commune, d'où « Toulouse est la plus peuplée »
face à Marseille (886 040) : chiffre présent dans les résultats, mal attribué, relecture passée.

**Risques restants** : la consigne de l'auto-vérification (« jamais réexiger l'impossible ») s'applique à tous les
systèmes et modèles (Guidé, 4B compris) mais n'a été mesurée qu'en système « Agent » sans web ; le cas nominal (web
joignable) reste non mesuré sur J3, J4, J10.

---

**EN summary.** 18 live turns on Bird 35B Fast (10 fixed journeys; 35B vLLM not configured; no web access and a broken
local runner in this session). 5 failures, 3 invented facts shown as true, 2 false « done » claims, 2 ignored chart
requests. Main root causes: the harness pushes the model to produce after an honest give-up (give-up guard listing
deliverable tools, self-review demanding a full rewrite, the deck checker demanding « the real fact »); no
« report outcomes faithfully » rule nor a check of final claims; tools that cannot do what the method promises
(`make_sheet` without formulas, `make_document` without charts); the attachment-analysis module answering instead of
the agent (false « January leads »); contradictory tool-failure texts. Sampling matches the vendor's thinking profile
except `min_p` and the code profile not used for code written inside tool calls; reasoning is cut at 4,800 characters
at the « quick » level. Fix plan by file in § 6, with the files other lots own marked.

**EN summary, after (§ 8).** 20 live turns over three passes (10 journeys, then J3/J4/J5/J8, then J4/J5), keeping
only what improved. With the final code: 0 invented facts (before: 3), 0 false « done » claims (before: 2), the J8
chart kept (a month series read as time, the line in month order, the checklist ticked), J3 an honest refusal instead
of a hollow document, J4 a 4-slide deck from search results with no made-up figure, J5 13 correct formulas. Done the
Qwen Code way: faithful reporting in the method, no harness push after an honest give-up (give-up guard, self-review,
missing-deliverable send-back), exact teaching errors (circular formula with each row's number, citation « [1] »
inside a slide, `edit_file` cascade « 0 occurrences … No edit made. »), head + tail truncation of program output,
`todo_write` that never ticks a failure. Not done: sampling arms (already measured without gain), harness notes as
user messages (needs an A/B), the code loop (other lot), the runner (out of scope).

**EN summary, review (§ 9).** The patch independent of unfinished lots (birddeck, docturn and the `edit_file` cascade
left out) applies to production `8edad2c`: full suite 12045 passed, 29 failed, all 29 failing identically on
unpatched production; trigger bench 38565/38565; sampling untouched. Fixed: the unsourced-figure audit computed its
list twice (7.4 s on a 200-figure deck script, now 0.11 s, same output). Live, 10 turns: on the production patch J3
honest, J4 no deck at all (sources down), J5 2/3 right and 1 weak, J8 right. On the working branch, J5 through
`make_excel` claims « all computed by formulas » over a text solde and an empty total (spreadsheet lot to fix), and
J9 takes the Toulouse urban unit's population for the city's.
