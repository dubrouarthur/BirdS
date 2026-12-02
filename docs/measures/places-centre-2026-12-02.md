# « il me faut une pizza » — langue, lieux sans centre, routage (02/12/2026)

Rapport du propriétaire (production) : conversation en français (« super », « ca va ? », « plutot bien », puis « il
me faut une pizza »). Bird appelle « Lieux (OpenStreetMap) » avec « pizza », sans lieu, et répond en anglais :
« Here is the same answer, now entirely in English: Some pizzerias near you are: Pizza — village — Uvu Uda ; PIZZA —
cemetery — San Juan de Pastocalle ».

## Causes

1. **Langue.** La langue du tour suivait l'**interface** (anglaise) : l'app épinglait `conv_lang` sur la langue de
   l'interface et `run_lang` ne bascule qu'à 3 marqueurs ; « il me faut une pizza » n'en a qu'un (« une »). Le tour
   était donc `en` : le résultat de l'outil était écrit en anglais, le modèle a d'abord répondu en français, et la
   consigne de langue (« write your whole answer again now, entirely in English ») l'a fait réécrire en anglais,
   avec une ligne de commentaire en tête. Le serveur actuel (`decided_lang`, lang.py, commit f0afc84) décide déjà
   `fr` pour cette conversation, quelle que soit l'interface : la production était antérieure. Ajouts ici, en
   défense : la consigne de langue n'est **jamais** envoyée vers une langue que les mots de la personne contredisent
   (`lang.guess(demande) ∈ {None, langue du tour}`), son libellé demande de commencer directement par la réponse, et
   une première ligne qui ne parle que de la réécriture (« Here is the same answer, now entirely in English: »,
   « Voici la même réponse, entièrement en français : ») est retirée (`agent.strip_rewrite_lead`).
2. **Lieux sans centre.** `find_places({"query": "pizza"})` sans `near` passait en mode « where » : une recherche
   Nominatim **par nom** dans le monde entier (un village nommé Pizza au Nigeria, un cimetière en Équateur), et
   « near you » écrit par le modèle sans aucune position. Désormais (`places.needs_centre`, `home_centre`) : un type
   de lieu sans centre prend la position partagée (« Utiliser ma position », arrondie à ≈ 1 km, ce seul message,
   hors cache partagé) ou « Ma ville » ; sinon **rien n'est cherché** et Bird pose une question courte avec la carte
   « Où chercher ? » (champ ville / adresse, « Utiliser ma position »). Les résultats d'un type ne gardent que des
   lieux de ce type (`is_poi` : jamais un village, un cimetière, une route, une zone nommés comme la demande ;
   `TYPES["pizza"]`). Le modèle n'a le droit d'écrire « près de vous » que si le centre est la position partagée.
3. **Routage.** « il me faut une pizza » est bien une demande de lieu : le routeur choisit `find_places` avec le type,
   **sans** `near` (jamais un lieu inventé) ; le harnais pose la question. Les faux amis (« recette de pizza »,
   « histoire de la pizza », « calories dans une pizza », « sondage pizza ou burger ») ne lancent rien : veto
   `the food itself, not a place` (router.veto_reason, `intents.FOOD_TOPIC`), un garde-fou contre un faux
   déclenchement connu, pas une décision.

## Mesures (avant → après)

| Jeu fixe | Avant | Après |
| --- | --- | --- |
| Lieux hors ligne (`scripts/bench_places_centre.py`, 15 cas, faux Nominatim) | 2/15 justes, 13 lieux hors contexte affichés, 11 recherches mondiales d'un type, 0 question | **15/15**, 0, 0, 7 questions |
| Langue de réponse (`scripts/bench_reply_lang.py`, + 2 conversations `owner_pizza`, ×2 interfaces) | 182/330 (owner_pizza 9/14) | **328/330** (owner_pizza 14/14) ; anciens cas inchangés (314/316) |
| Banc des déclenchements (`scripts/trigger_bench.py`) | 12463/12463 | **12476/12476** (+13 : famille `maps_food`, 3 « près de moi » + 10 faux amis) |
| Routeur, famille `places_nocentre` (21 cas : 8 sans centre, 3 avec ville, 10 faux amis), parseurs seuls | acc 0,524 (rappel 0,091) | inchangé (le modèle décide) |
| idem, routeur scripté parfait | — | 1,0 |
| idem, routeur scripté bruité (1 réponse sur 4 cassée ou fausse) | acc 0,714, précision 0,778 | acc **0,81**, précision **1,0** (veto des faux amis) |

« Avant » lieux : `git show b2c7a67:birds/harness/tools/places.py > old.py` puis
`.venv/bin/python scripts/bench_places_centre.py --module old.py`. Le point d'accès live du modèle n'a pas été
sollicité (il peut être en pause) : l'évaluation live du routeur sur `places_nocentre`
(`scripts/router_eval.py --base-url …`) reste à faire.

Entraînement : famille `places_nocentre` dans `scripts/build_tools_mix.py` (42 exemples gabarits FR/EN, tous valides
au `check`, formulés à part des cas d'évaluation `bench_maps.PLACES_NOCENTRE_ROUTER` / `PLACES_TOWN_ROUTER` /
`PLACES_FOOD_NO`), part 0,01.

## Interface

Carte « Où chercher ? » (tooldown.js `renderAskPlace`, app.css `.askp`) : question nommant le type, champ étiqueté,
« Chercher », « Utiliser ma position » (seulement si le navigateur sait géolocaliser) avec sa ligne de confidentialité ;
le champ envoie « Pizzerias à Lyon », la position « Pizzerias autour de ma position ». Captures 360 et 1440 px, clair
et sombre, FR et EN (`scripts/ask_place_ui_smoke.js` contre la démo) : pas de défilement horizontal, aucun tiers,
aucune erreur CSP.

Repéré au passage, hors de ce correctif : `app.js` `syncConvFootprint` appelle `totals(...)` sans l'importer
(« ReferenceError: totals is not defined » à chaque tour en démo).

## Revue indépendante (02/12/2026)

- **Diagnostic de langue à nuancer.** La conversation rapportée montre une interface **française** (« Vous »,
  « Instantané », « 1 étape », « terminé »). Le chemin « interface anglaise » est reproduit (jeu `owner_pizza`, 9/14
  avant), mais avec l'interface française, l'ancienne app comme le serveur actuel donnent `fr` à ce tour : la source
  exacte du `en` en production n'est pas reproduite hors ligne. Le garde (jamais de consigne de langue vers une langue
  que les mots de la personne contredisent) et le retrait de la ligne « Here is the same answer… » valent quelle que
  soit la source.
- **Trou corrigé : le mot du type avec un article, un pluriel ou en anglais.** `places.category` ne reconnaissait que
  la clé nue ou les mots de `intents.KINDS` : `find_places({"query": "une pizza"})`, `"pizzas"`, `"a pizza"` ou
  `"pizza places"` sans `near` repartaient en recherche mondiale par nom (le village Pizza). Désormais la clé avec un
  article ou un pluriel est le même type (règle générale, toutes les clés), et « pizza place(s) / shop(s) / joint(s)
  / restaurant(s) » rejoint `pizza` dans `KINDS` (parité anglaise). Jeu hors ligne porté à 17 cas (+2 :
  `pizzas_plural_no_centre_fr`, `pizza_places_no_centre_en`) :

  | Version de `places.py` | justes | hors contexte | recherches mondiales | questions |
  | --- | --- | --- | --- | --- |
  | b2c7a67 (base) | 2/17 | 15 | 13 | 0 |
  | af5cbf1 (correctif) | 15/17 | 2 | 2 | 7 |
  | revue | **17/17** | **0** | **0** | 9 |

  Banc des déclenchements : 2 cas ajoutés à `maps_food` (« a pizza place near me », « pizza places in Lyon ») ;
  avec l'ancien `intents.KINDS` 12476/12478, après **12478/12478**. Évaluation du routeur : 1 cas
  `places_nocentre` (« I'm looking for a good pizza place »), entraînement : 1 gabarit `nce3` (43/43 au `check`).
- **Reste ouvert.** Un nom de plat hors catalogue (« sushi », « kebab », « burger ») sans centre passe encore en mode
  « where » (recherche par nom) : il faudrait un type OSM `cuisine=*` au catalogue, pas une règle au cas par cas.
