# Recettes : la fiche recette (`find_recipe`)

« Recette de la blanquette de veau », « comment faire des crêpes ? », "a recipe for banana bread" : Bird cherche la
recette sur le web, ouvre les meilleures pages et affiche une **fiche recette** construite à partir des données que
la page publie elle-même. Rien n'est écrit par le modèle, rien n'est deviné dans le texte d'une page.

## Ce que fait l'outil

`find_recipe(query, servings?)` (`birds/harness/tools/opendata/recipe.py`) :

1. cherche « recette … » / "… recipe" avec la recherche de Bird (la même chaîne que `web_search`) ;
2. ouvre au plus 3 pages de résultats par la lecture gardée de `read_page` (`web._fetch` : garde d'egress, règle de
   contamination, mémo des sites, 2 Mo au plus) ; aucun autre client HTTP ;
   les résultats qui ressemblent à une seule recette passent avant ceux qui ressemblent à une liste (« 1184 recettes
   de crêpes », une catégorie, une recherche interne) ; une page qui liste des recettes sans en publier est suivie une
   fois (`recipes.listing_links` : même hôte, pas de paramètres, le lien dont le texte ou l'adresse nomme tout le
   plat, 2 pages suivies au plus par demande, aucune une fois le tour contaminé) ;
3. lit l'objet `schema.org/Recipe` de la page (`birds/harness/recipes.py`) : JSON-LD (objet, tableau, `@graph`,
   références `@id`), sinon microdonnées ;
4. garde la première recette dont le titre nomme le plat demandé (tous les mots d'un plat d'un ou deux mots, les deux
   tiers au-delà : une « blanquette végétarienne » n'est jamais servie par une blanquette de veau) ;
5. renvoie la fiche (`step_info["widget"]`, type `recipe`) et, pour le modèle, les lignes de la recette avec une
   consigne courte : présenter le plat, citer la source, ne rien ajouter.

**Quand aucune page ne donne de recette** (09/12/2026, demande du propriétaire) : (a) les recherches internes de
sites de recettes sont essayées en dernier (`recipes.SITE_SEARCH`, une ligne par site ; l'adresse est construite à
partir des seuls mots du plat, jamais une fois le tour contaminé) et la page de recette qu'elles listent est lue ;
(b) sinon **Bird rédige lui-même la recette** en un appel structuré (`recipe.write`, schéma `WRITE_SCHEMA`, validée
comme une page : texte simple, listes bornées, au moins 3 ingrédients et 2 étapes). La fiche porte `written: true` :
elle affiche « Recette rédigée par Bird », aucune source, et une note invitant à ajuster les cuissons ; le modèle
doit le dire dans sa réponse. Limite connue et mesurée à l'œil sur le vrai modèle (pizza, crêpes, bœuf bourguignon,
gratin dauphinois) : les recettes sont plausibles mais imparfaites (quantités parfois absentes, proportions
discutables, quelques mots faux) ; la vraie recette d'une page reste toujours préférée. Sans modèle disponible :

**Pas d'objet Recipe : pas de fiche.** L'outil le dit simplement et rend les résultats de recherche ; les outils web
restent proposés (`keep_web`), le modèle répond alors comme après une recherche.

Champs lus : `name`, `image`, `recipeYield`, `prepTime` / `cookTime` / `totalTime` (durées ISO-8601), `recipeIngredient`,
`recipeInstructions` (chaînes, `HowToStep`, `HowToSection`, `ItemList`), `author`, `publisher`, `aggregateRating`,
`nutrition`. Un champ absent ou illisible n'est pas affiché ; un temps total n'est jamais calculé.

## La fiche

`birds/web/static/recipe.js` + `recipe.css` (chargée à la demande) : titre, « Recette de <site> » avec le lien vers
la page, temps, réglage du nombre de personnes (− / +), ingrédients à cocher, étapes numérotées (par section quand la
recette en a), note et valeurs nutritionnelles quand la page les donne, « Copier les ingrédients », « Ouvrir la page
de la recette », et la ligne de source : le texte de la recette appartient à son éditeur.

- **Quantités recalculées dans le navigateur** : nombre en tête de ligne, fractions (`1/2`, `½`, `1 1/2`), plages
  (`2-3`, `2 à 3`), virgule décimale. Une ligne sans quantité lisible reste telle quelle. La fiche dit quand les
  quantités ne sont plus celles de la recette et propose d'y revenir. Le modèle ne recalcule jamais rien.
- **Image** : seulement une image `https` qui n'est ni un logo ni un site adulte, servie par le proxy signé de Bird
  (`/api/img`), jamais par l'hôte de l'éditeur ; sinon pas d'image.
- **Suites** (puces) : « Pour N personnes » (la fiche réaffichée, réglée), « Version végétarienne » (nouvelle
  recherche), « Liste de courses » (les lignes d'ingrédients de la recette, telles quelles).
- FR d'abord, parité EN ; clair / sombre ; 360 px et bureau.

## Sécurité

Le contenu des pages est non fiable. Chaque champ passe par `recipes.text` : entités décodées une fois, balises et
caractères invisibles retirés, longueur bornée ; la fiche n'écrit que des nœuds texte. Les liens sont validés
(`http(s)` seulement, pas d'identifiants, pas de `javascript:`). La page est bornée (1,5 M de caractères lus, 24 blocs
JSON-LD, 300 k par bloc, 40 ingrédients, 30 étapes) et la fiche tient en 15 ko. Le texte rendu au modèle suit le
traitement des outils web (`guard.EXTERNAL_TOOLS`) : marqueurs neutralisés, secrets masqués, détection d'injection,
enveloppe « contenu non fiable ».

## Routage : le modèle décide

Entrée de catalogue `find_recipe` (famille `recipes`), exemples d'entraînement (`birds/synth/tools_v2.py`
`g_recipe` / `fu_recipe`, `scripts/build_tools_mix.py` famille `recipes`) et cas d'évaluation
(`scripts/bench_recipes.py`). `birds/harness/recipe_intents.py` ne donne que des indices, un ancrage (le plat et le
nombre de personnes doivent être dans les mots de la personne) et un garde-fou contre les faux amis connus :
« recette fiscale », « les recettes de l'État », « taux de recette », « cahier de recette », « la recette du succès »,
écrire au sujet d'une recette, la recette de la personne elle-même.

Sans recherche web configurée, le module n'est pas proposé.

## Mesures (07/12/2026)

|                                                         | Avant               | Après               |
| ------------------------------------------------------- | ------------------- | ------------------- |
| Banc des déclenchements (`scripts/trigger_bench.py`)    | 18710/18710         | 20343/20343         |
| dont `recipes` (34 oui, 56 non)                         |                     | 90/90               |
| dont `recipes_veto`                                     |                     | 94/94               |
| dont `recipes_cross` (les demandes des autres familles) |                     | 1449/1449           |
| Catalogue du routeur (caractères)                       | 5 962 FR / 5 815 EN | 6 145 FR / 6 003 EN |

Les autres familles du banc sont inchangées. Le coût du catalogue en tokens est estimé (environ +50), à mesurer avec
le tokenizer.

## Vérifier

```
.venv/bin/python -m pytest -q tests/test_recipes.py
node --test tests/js/recipe.test.mjs
BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9617 &
BIRD_URL=http://127.0.0.1:9617/ NODE_PATH=$(npm root -g) node tests/e2e/recipe.spec.js
```

La démo utilise deux pages de recette écrites par Bird (`birds/web/static/demo/`), lues par le vrai outil. Les tests
utilisent des pages d'essai (`tests/fixtures/recipes/`) qui reproduisent les formes de balisage des sites de recettes,
sans copier la recette d'aucun éditeur.

**À faire en ligne** : la chaîne recherche + lecture des pages n'a été vérifiée que sur ces pages d'essai ; à la mise
en service, passer une vingtaine de plats sur de vrais sites (taux de fiches, pages sans objet Recipe, images) et
noter les chiffres ici.
