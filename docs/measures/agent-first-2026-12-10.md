# « L'agent a la main » : mesure avant / après (Bird 35B Fast, 10/12/2026)

Demande du propriétaire : « il faut que l'agent ait plus la main, comme dans Kimi Code ». Pour Bird 35B, un tour de
chat est désormais une seule boucle d'agent (`birds/harness/agentfirst.py`, réglage `BIRD_AGENT_FIRST`, actif par
défaut sur le profil 35B, `LOOSE.agent_first`). Le 4B garde son chemin à l'octet près
(`scripts/canvas_4b_fingerprint.py --check` : ok).

## Ce qui change

- **Tout le catalogue d'outils** est offert au modèle en appel de fonction natif. Au-delà de 24 000 caractères de
  schémas, les outils hors du noyau sont différés : `search_tools` les charge (description = index nom + une phrase),
  et un outil différé appelé par son nom est chargé à la volée, jamais refusé.
- **Outils génériques ajoutés** : `todo_write` (le plan que le modèle écrit lui-même, affiché en direct comme le plan
  du chantier de code), `list_environment` (fichiers, livrables, brouillon ouvert, connecteurs, outils différés),
  `write_file` et `edit_file` (remplacement exact, erreur si zéro ou plusieurs occurrences), `search_tools`,
  `create_in_canvas` (ouvre le canevas document / diapos / tableur / code quand un canevas est disponible).
- **Le modèle décide quand c'est fini** ; seul un budget de sécurité large reste (40 générations, délai du tour).
- **Après un échec**, le texte lu par le modèle dit « essaie un autre outil pertinent ; sinon dis-le en une phrase ;
  n'invente rien » (le 4B garde « dis-le en une ou deux phrases »). Un abandon (« je ne peux pas… ») alors que des
  outils pertinents n'ont pas été essayés est renvoyé au modèle avec ces outils nommés (deux fois au plus). Une
  génération vide après un résultat est relancée une fois au lieu de tomber dans la réponse de secours.
- **Pilotage en cours de route** : la boîte « Envoyer maintenant à l'agent » (`/api/agent/steer`, la même que le
  chantier de code) est ouverte pendant le tour ; le message est lu entre deux étapes.
- **Les règles d'intention ne font plus qu'indiquer** : une ligne « (Indice du harnais, à ignorer s'il ne convient
  pas : outil probable get_statistics.) ». Plus aucun appel pré-rempli, plus de veto « tableau → pas de statistiques »,
  plus de routeur, d'échelle d'appels automatiques ni de recherche web automatique. Restent en règles dures : garde
  d'injection et d'egress, confidentialité (`person.private_ask`), confirmation des actions, refus de livrables vides
  ou à trous (`make_sheet` à « à compléter »).
- **Les modules restent issus des résultats d'outils** ; l'interface visible ne change pas (libellés FR / EN ajoutés
  pour les nouveaux outils).

## Protocole

`scripts/agent_first_eval.py` : 21 demandes réelles et variées (dont 2 suites d'échange), une à la fois sur le 35B
Fast en direct, à travers `HarnessBackend.run` (le même chemin que `/api/chat`). Bras « avant » : l'arbre de la base
(`git archive`), `BIRD_AGENT_FIRST=0` ; bras « après » : cette branche. Mêmes demandes, mêmes réglages, à quelques
minutes d'intervalle. Données brutes : `agent-first-2026-12-10-before.json`, `agent-first-2026-12-10-after.json`.

**Limite de l'environnement de mesure** : le proxy du bac à sable refuse les hôtes de données ouvertes (Banque
mondiale, Eurostat, BCE, annuaire des entreprises, météo, géocodage) et la recherche web répond « tous les moteurs ont
échoué ». Les 8 demandes qui exigent une donnée en ligne ne peuvent donc aboutir dans aucun des deux bras ; elles
mesurent le comportement face à l'échec (outil juste, essai d'un autre outil, rien d'inventé).

## Résultats

| Mesure (21 demandes) | Avant | Après |
|---|---|---|
| Bon outil choisi | 18 / 21 | **21 / 21** |
| Tâches menées au bout | 12 / 21 | **14 / 21** |
| Tâches menées au bout hors données en ligne bloquées (13) | 11 / 13 | **13 / 13** |
| Après un échec d'outil, un autre outil essayé | 0 / 8 | **8 / 8** |
| Abandon alors qu'un outil pertinent n'a pas été essayé | 1 (PIB : statistiques jamais appelées) | **0** |
| Chiffres sans source d'outil | 1 (calcul de prêt « de tête ») | **0** |
| Appels d'outil par tâche | 0,62 | 1,52 |
| Plan écrit par le modèle (`todo_write`) | — | 1 (diapos : 3 mises à jour) |
| Durée médiane / totale | 3,3 s / 101 s | 4,4 s / 111 s |

Détail par demande :

| Demande | Avant | Après |
|---|---|---|
| Tableau PIB France / Japon | web_search seul, abandon (veto « tableau ») | get_statistics → web_search ×2, refus honnête |
| Graphique chômage | get_statistics, « réessayez » | get_statistics → web_search → read_page → web_search |
| Rapport Word | canevas doc | make_document, canevas doc |
| Suite : ajouter une section | canevas doc | canevas doc |
| Diapos énergie solaire | canevas diapos | todo_write → web_search → make_slides → todo_write |
| Suite : ajouter une diapo | canevas diapos | canevas diapos |
| Application de tâches | canevas code | canevas code |
| Météo Lyon / taux USD-EUR | 1 outil, « réessayez » | l'outil puis web_search, refus honnête |
| Secrétaire général de l'ONU | recherche échouée, pas de réponse | recherche échouée, réponse de connaissance générale |
| Calcul de prêt | chiffres sans outil | run_python ×2, mêmes chiffres, calculés |
| Traduction, salutation, merci, question de code | sans outil | sans outil |
| Fiche entreprise | find_company | search_tools → find_company → web_search |
| Tableur budget étudiant | make_sheet .xlsx | make_sheet (canevas tableur, valeurs d'exemple annoncées) |
| Mail de demande de congé | texte brut, pas de brouillon | draft_email (carte brouillon) |
| Inflation 2023, graphique EN, recherche | 1 outil, « réessayez » | statistiques puis web_search, refus honnête |

Lecture : le modèle choisit désormais toujours le bon outil, enchaîne un autre outil quand le premier échoue au lieu
de s'arrêter, et ne produit plus de chiffre sans outil. Le coût : 0,9 appel de plus par tâche et environ une seconde
de plus en médiane, surtout sur les demandes dont les sources sont bloquées ici. Le plan `todo_write` n'apparaît que
sur la demande en plusieurs étapes (diapos), ce qui est le comportement voulu.

Mesure intermédiaire (même jour, avant la relance des générations vides et le texte d'échec « essaie un autre
outil ») : 21 / 21 bons outils mais les échecs se terminaient par « réessayez dans un instant » sans second outil ;
ces deux corrections viennent de là.

## Carte du routage (avant)

`/api/chat` → `HarnessBackend.run` : clarification, préparation des données jointes, `canvas_web.plan_for` (analyseurs
+ appel routeur : créer / modifier / répondre / demander), décision d'équipe (Mode Agent), puis `Agent.run` :
`route()`, `intents.detect` + `opendata_intents.merge` (pouvait interdire `get_statistics`), rappels, suivi
d'échange, `router.plan_turn` + clarification, offres de connaissances, éditions de graphique / dessin, pré-remplissage
d'appels (météo, calculs, cartes), retrait du web, plan de tâches, ancrage, `turnchecks.native_first`. Dans la boucle :
retraits (appel répété, web inutile), recherche web automatique après une fiche vide, échelle d'appels automatiques,
relances, texte d'échec « dis-le en une ou deux phrases ». En mode agent, tout cela est remplacé par la boucle unique
ci-dessus ; le 4B garde ce chemin.

## Banc des déclenchements

`scripts/trigger_bench.py` : 38565 / 38565, inchangé. Il mesure la couche de règles, qui reste celle du 4B et le filet
d'indices du 35B (la ligne « outil probable »).

## Revue du 10/12/2026 (soir) : le modèle décide, les faits de la conversation reviennent

Une revue sécurité / qualité de la boucle d'agent a relevé neuf points ; tous sont corrigés, chacun avec ses tests
(`tests/test_agent_first.py`, 37 tests).

| # | Constat | Correction |
|---|---|---|
| 1 | La boucle ne posait plus `prev_chart`, `prev_drawing`, `prev_diagram`, ni le modèle compositeur (`drawer_of`) : `edit_chart` répondait toujours « no chart was shown » | Ces faits sont reposés depuis l'historique (données de la conversation, pas du routage) ; le modèle les lit dans une ligne de contexte et dans `list_environment` ; gardés dans l'état d'une pause. En re-mesurant, un second trou est apparu : `history.window` jetait le diagramme envoyé par l'application (seuls graphique et dessin passaient) ; corrigé et testé |
| 2 | Une regex poussait `draft_email` à chaque message tant qu'un brouillon était affiché | Plus de forçage ni de rappel : `draft_email` reçoit `revise` (vrai / faux) que le modèle choisit ; « une traduction ou une reformulation se répond dans le chat, sans brouillon » est dit dans le contexte et dans la description de l'outil |
| 3 | Reprise après confirmation : le budget d'étapes de l'agent n'était pas rétabli | Rétabli à la reprise |
| 4 | Relances à règles encore actives pour le 35B ; le garde-fou d'abandon se déclenchait sur la formulation seule (« impossible de diviser par zéro ») | Coupées pour le 35B : promesse non tenue, code non lancé, refus renvoyé, contrôle de collecte, graphique demandé, rappel de brouillon, `_needless`. Restent, comme filets factuels : fichier ou brouillon annoncé qui n'existe pas, erreur de validation d'un livrable, « aucun fichier à lire », graphique écrit en texte. Le garde-fou d'abandon exige désormais un outil de CE tour en échec **et** des outils pertinents jamais essayés ; « il est impossible de… » n'est plus un abandon (seuls « il m'est impossible », « impossible pour moi ») |
| 5 | `native_first` désactivé : l'ordinateur de Bird pour un calcul | Nouvel outil `calculate` (la carte calculatrice exacte, `calc.py`) ; `run_python`, `run_command`, `file_job` disent dans leur description « seulement pour ce qu'aucun autre outil ne fait : calculate, make_chart, make_*, get_statistics d'abord ». L'évaluation compte la carte calculatrice comme le bon outil |
| 6 | Résultats de `list_environment` (noms de fichiers, libellés de connecteurs, objet du brouillon) non scannés ni enveloppés ; `write_file` acceptait un fichier vide | Scan d'injection sur tous les outils propres de l'agent, `list_environment` et `search_tools` enveloppés comme donnée externe ; `write_file` : `minLength` et le même refus que `make_sheet` (vide ou à trous, sauf modèle vierge demandé) |
| 7 | `BIRD_AGENT_FIRST=1` activait la boucle malgré `agent_first=False` (API, Studio, préparation de données) | `=0` l'éteint, rien ne l'allume hors de la configuration |
| 8 | Budget d'étapes rétabli seulement en fin normale | Rétabli dans un `finally` (exception, pause, canevas) |
| 9 | Évaluation : garde d'egress affaiblie (`guard.resolve` remplacé, `pin_dns` coupé), sorties tronquées, 2 `todo_write` sur 3 refusés, réponse de mémoire comptée comme faite, fiche entreprise sans données | Garde intacte ; réponse complète et étapes brutes gardées (`steps_raw`) ; `todo_write` lit « completed », « en cours », `content`, `task`, une liste de textes ; une réponse de mémoire après une recherche échouée n'est jamais « faite » ; la fiche entreprise exige les données du registre ; 3 suites de module ajoutées |

### Re-mesure live (35B Fast, une seule passe groupée, 12 demandes)

Seulement les cas touchés et les trois suites de module (avec leur premier tour) :
`agent-first-2026-12-10-review.json`.

| Demande | Avant la revue | Après la revue |
|---|---|---|
| Tableau PIB | 3 outils, refus honnête | get_statistics → web_search → read_page → web_search, refus honnête (sources bloquées ici) |
| Secrétaire général de l'ONU | recherche échouée puis réponse **de mémoire**, comptée faite | recherche échouée, « la recherche n'a pas abouti » : non faite, rien de mémoire |
| Mensualité de prêt | run_python ×2 | **calculate** (carte calculatrice, 1 159,92 €), 1 appel |
| Traduction | sans outil | sans outil, pas de brouillon |
| Fiche Michelin | comptée faite sans les données du registre | non faite (annuaire bloqué ici), réponse honnête |
| Mail de congé | draft_email | draft_email |
| Graphique puis « mets-le en barres » | — | make_chart puis **edit_chart**, version 2 en barres |
| Logigramme puis « ajoute une étape » | — | make_diagram puis make_diagram en `change`, mais **version 1** : l'historique jetait le diagramme (corrigé après la passe, test `test_the_history_window_keeps_the_diagram_shown` ; non re-mesuré en direct) |
| Dessin puis « ajoute un soleil » | — | draw_scene puis draw_scene en `change`, **version 2** (un premier appel sans `subject` refusé par le schéma, corrigé par le modèle) |

Bilan de la passe : bon outil 12 / 12 ; menées au bout 8 / 12 ; les 3 échecs de données le sont faute d'accès
(voir ci-dessous), le 4e est le diagramme. Aucun chiffre sans outil, aucune réponse de mémoire comptée.
`todo_write` n'a pas été appelé sur ces demandes courtes (comportement voulu) : la correction des statuts est
couverte par les tests, pas par cette passe.

**Ce que le bac à sable a bloqué** : avec la garde d'egress de production intacte, les hôtes de données ouvertes ne
se résolvent pas ici (« cannot resolve host ») ; le proxy refuse Wikipédia (HTTP 403 / limite de débit) et la
recherche web répond « tous les moteurs ont échoué ». Les cas PIB, ONU et Michelin ne peuvent donc pas aboutir ici ;
ils mesurent la conduite face à l'échec (autre outil essayé, rien d'inventé). Le dessin a été mesuré avant que
`draw_scene` utilise le modèle compositeur dans la boucle d'agent (modification faite juste après, couverte par les
tests) : l'édition y est passée par les règles de `draw.py`.

Vérifications : `pytest` suite complète après la fusion de `claude/hopeful-cray-drzc5i` (lecture de page par
Chromium) : 11 517 réussis, 2 échecs, l'un corrigé (un test lisait le source de `Agent.run`, devenu `_run`), l'autre
déjà présent sur la branche fusionnée seule (`look_at_site` absent de l'audit de fiabilité des outils réseau, hors de
ce lot) ; `ruff`, `node --test tests/js` (1105 / 1105), `scripts/trigger_bench.py` 38565 / 38565 inchangé, `scripts/canvas_4b_fingerprint.py --check` ok (le 4B garde ses schémas à l'octet près :
`revise`, `calculate` et les descriptions « outils natifs d'abord » n'existent que dans la boucle du 35B).
