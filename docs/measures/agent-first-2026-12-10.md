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
