# Une seule numérotation des diapositives : mesures du 3 décembre 2026

## Le problème

Le panneau, le pied de diapo (« 3 / 8 »), la carte du chat et le .pptx exporté comptent la couverture comme diapo 1.
Le lecteur de consignes, les phrases de réponse, les comptes, les puces et les prompts du modèle numérotaient les
blocs **sans** la couverture : « Supprime la diapo 3 » retirait la diapo 4 du panneau et répondait « Diapositive 3 …
6 diapositives » sous une carte qui en annonçait 7.

## La règle retenue

La numérotation visible : dans une présentation, la couverture est la diapo 1 et le premier bloc la diapo 2 ; dans un
document, les sections partent de 1. Une seule source (`birds/canvas/patch.py` : `first_no`, `shown_no`,
`shown_count`, `index_of_no`, `cover_said`), utilisée par le lecteur de consignes, le ciblage des modifications, les
phrases, les comptes, les puces, le texte du deck lu par le modèle (`materialize`), le plan des intentions
(`intent.outline`, exemples) et les prompts de modification (ligne « Numéros vus par la personne »). Côté navigateur,
`slideNo = index + 2` était déjà juste ; `canvas-pictures.js` et la puce « une autre image » s'y alignent.

La diapo 1 d'une présentation est la couverture : la supprimer, la déplacer ou la dupliquer donne une réponse courte
(« La diapositive 1 est la couverture… ») avec les puces utiles (supprimer la diapo 2, changer le titre, retirer la
photo de couverture) ; jamais une autre diapo modifiée à sa place.

## Jeu fixe : `scripts/bench_slide_numbers.py`

36 modifications numérotées (FR/EN ; présentation de 7 diapos visibles et document de 4 sections) + 5 phrases et
comptes après changement, passées par `turn.plan` (le chemin sans modèle de la démo et du filet de secours).

| Mesure | Avant (780df1c) | Après |
|---|---|---|
| Cible : l'opération touche la diapo affichée sous ce numéro | 11 / 36 | **36 / 36** |
| Phrase : la réponse dit ce numéro et le compte de la carte | 9 / 36 | **36 / 36** |
| Phrases et comptes d'un changement du modèle (ajout, déplacement, routeur) | 1 / 5 | **5 / 5** |

Détail ligne par ligne : `slide-numbers-2026-12-03-before.json`, `slide-numbers-2026-12-03-after.json`.
Avant, « Inverse la 3 et la 4 » et « Déplace la 3 après la 5 » ne donnaient aucun plan ; « Supprime la diapo 1 »
supprimait la diapo 2 du panneau.

## Autres bancs

| Banc | Avant | Après |
|---|---|---|
| `trigger_bench.py` | 14288 / 14288 | **14326 / 14326** (+36 cas « canvas_slide_numbers », +1 déplacement, +1 plage) |
| `bench_design_flex` cible (`target_id`), code neuf avec les anciennes fixtures | n/a | 12 / 30 (les fixtures suivaient l'ancienne numérotation) |
| `bench_design_flex` cible, fixtures régénérées | 30 / 30 | **30 / 30** |
| `bench_design_flex` A / action | 79 / 79, 80 / 80 | **79 / 79, 80 / 80** |

Les fixtures de design (`tests/fixtures/design_edit_cases.json`, `design_intent_gold.json`) et les étiquettes
d'entraînement (`build_tools_mix.design_intent_records`) sont réécrites dans la numérotation visible : la diapo n
cible `b{n-1}`.

## Petits points du même audit

- Démo : « en 3 diapos » garde 3 diapositives de contenu + la couverture, et le dit (« Comme demandé : une couverture
  et 3 diapositives de contenu. »).
- « Mets-le en violet fluo à paillettes » après un graphique : refus propre au graphique (graphique conservé), plus
  l'introduction générique.
- Carte de quota : l'heure de retour n'est plus répétée sous la zone de saisie (« Votre message reste dans la zone de
  saisie. »).
- « Envoyer le lien vers un ordinateur ».

## Vérifications

`pytest` (7182 réussis ; seul échec connu : `test_quota_api::test_never_on_the_endpoint_of_the_user`), `ruff`,
`node --test tests/js/*.mjs` (497 / 497), e2e `tests/e2e/slide_numbers.spec.js` et `tests/e2e/quota.spec.js` à
1280 px et 360 px, clair et sombre : toutes les vérifications passent, captures regardées.

## Revue indépendante (même jour)

Trois trous trouvés en cherchant à casser la numérotation et les petits correctifs, corrigés avec tests :

- « l'avant-dernière diapo », « l'avant-dernière section », "the penultimate / second-to-last slide" partaient au
  modèle sans cible : lus comme la diapo d'avant la dernière, telle qu'affichée (`patch._ord`, `index_of_no(-2)`).
- La réponse à « Supprime la diapo 1 » promet « Je peux changer son titre » et sa puce écrit « Change le titre de la
  présentation en … » : la consigne allait au modèle (la démo répondait qu'elle ne savait pas). Le titre du livrable
  (« Change le titre de la présentation en Bilan », « Renomme la diapo 1 en Bilan », "Change the deck's title to …",
  « Renomme le document en … ») est maintenant une opération directe (`meta`), et un souhait (« en quelque chose de
  plus percutant ») reste au modèle.
- La règle du pronom pour un graphique (« Mets-le en violet fluo à paillettes ») attrapait aussi « Fais-le en Excel »,
  "Make it a PDF", « Fais-le en Python », « Mets-le en anglais », « Change-le pour 2023 », « Mets-le en PNG »,
  « Fais-le en PowerPoint », "Make it into an image" (0 / 8 avant le correctif d'origine, 8 / 8 faux déclenchements
  après lui) : un fichier, un format, du code, une langue ou des chiffres ne sont plus ce refus (0 / 8).
- Le texte du deck lu par le modèle (`materialize`) dit « Slide n » pour une présentation en anglais.

| Mesure | Avant la revue (7347bc3) | Après |
|---|---|---|
| `bench_slide_numbers` cible (43 cas : +3 avant-dernière, +4 titre de la couverture) | 37 / 43 | **43 / 43** |
| `bench_slide_numbers` phrase | 37 / 43 | **43 / 43** |
| Faux déclenchements « pronom » après un graphique (8 cas, `bench_charts.EDITS_NO`) | 8 / 8 | **0 / 8** |
| `trigger_bench.py` | 14326 / 14326 | **14343 / 14343** |

Détail : `slide-numbers-2026-12-03-review-before.json`, `slide-numbers-2026-12-03-review-after.json`.
e2e `slide_numbers.spec.js` (+ avant-dernière, + « Fais-le en Excel ») à 1280 et 360 px, clair et sombre : passe.
