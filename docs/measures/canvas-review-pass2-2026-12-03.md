# Revue du canevas, 2e passe : mesures du 3 décembre 2026

Sept retours de revue et quatre points différés de l'audit UX (#21, #32, #37, #38). Chaque changement de lecture des
consignes est mesuré avant / après sur un jeu fixe ; les règles restent des indices et des garde-fous : avec un modèle,
le routeur décide (`router.decide(artifact=…)`), les règles servent la démo et le filet de secours.

## 1-4. Consignes numérotées d'une présentation ouverte

Jeu fixe : `scripts/bench_slide_numbers.py` (aussi une famille de `trigger_bench.py`), étendu de 12 consignes
(déplacement « en 2 », « to 2 », « en 3e position », garde « en 2 colonnes », photo de couverture, image ajoutée)
et de 4 insertions écrites par le modèle (placées par `patch.parse_patch`).

| Mesure | Avant (e9ef199) | Après |
|---|---|---|
| Cible : l'opération touche la diapo dite | 47 / 55 | **55 / 55** |
| Phrase : la réponse dit ce numéro, ce qui se passe | 44 / 55 | **55 / 55** |
| Phrases, comptes et insertions | 6 / 9 | **9 / 9** |

Détail ligne par ligne : `slide-numbers-2026-12-03-pass2-before.json`, `slide-numbers-2026-12-03-pass2-after.json`.

1. **« Déplace la 7 en 2 »** : aucun plan avant (ni règle, ni modification). `patch._POSITION` lit aussi une place
   qui clôt la consigne (« en 2 », « to 2 », « en 3e position ») ; `intents.edit_ask` reconnaît un déplacement par
   numéros nus avec cette place. « Mets la diapo 3 en 2 colonnes » reste une mise en page.
2. **« Ajoute une diapo … à la fin »** : la diapo allait avant la diapo de clôture (« Prochaines étapes ») et la
   réponse disait « diapositive 7 » sur 8. Choix retenu : **« à la fin » veut dire la dernière place**, c'est ce
   qu'attend une personne qui le dit (elle voit la clôture et choisit quand même la fin ; elle peut la déplacer en
   un mot). Sans place dite, une nouvelle diapo va toujours avant la clôture. La démo ne met plus « à la fin » dans
   le titre (« Les coûts », plus « Les coûts à la fin »).
3. **« Remplace l'image de la diapo 1 »** : opération directe `cover_image` (nouvelle recherche, la photo affichée
   exclue ; remise si elle avait été retirée), réponse « Je cherche une autre photo de couverture. », le panneau
   revient sur la couverture (`changedBlock` → « cover »). Avant : envoyé au modèle, qui ne place pas d'image, et
   la démo répondait « rien à changer » (`same_doc` ignorait la photo de couverture).
4. **« Ajoute une image à la diapositive 4 »** sur une diapo sans image : « Je cherche une image pour la diapositive
   4. » (version « Image ajoutée ») ; « une autre image » seulement quand il y en avait une.

## 5. Téléphone : une modification après une réponse sans carte

Le panneau est une feuille plein écran qu'on ferme pour lire et écrire : après une réponse sans carte, le navigateur
n'envoyait plus qu'une référence et la modification suivante répondait « J'ai rouvert la présentation… redemandez ».
Sur téléphone (`isModal`), le livrable en main part entier (`open: false`, plafonné à 300 000 caractères) : la
modification nommée s'applique et la nouvelle version s'affiche dans la carte, avec ses puces. Un ordinateur dont on
a fermé le panneau à la main garde la référence. Test : `tests/js/canvas-ref.test.mjs`, `test_canvas_review_pass2`.

## 6. Titre tiré d'une demande en anglais

`convert.subject` recollait le nom du livrable à un sujet d'un mot (« Write a report about cycling » → « Report
cycling ») : le sujet annoncé par « about / on / sur » est gardé tel quel ; « me », « up », « give me », « I need »,
« Word », « brief », « detailed »… et le public dit en premier (« for the board ») ne sont plus le sujet.

| Jeu fixe `tests/test_canvas_subject.py` | Avant | Après |
|---|---|---|
| 44 demandes d'origine | 44 / 44 | **44 / 44** |
| 36 demandes nouvelles (EN surtout, 4 témoins inchangés) | 13 / 36 | **36 / 36** |

## Points différés de l'audit

- **#21 une seule divulgation de réflexion par tour.** Pendant qu'une réponse tourne, les étapes et la réflexion
  étaient deux dépliants côte à côte ; une réponse finie mettait un dépliant « Réflexion » dans la ligne repliée. La
  réflexion est maintenant une section (titre + texte) du seul dépliant du tour. Mesuré sur la démo (recherche web,
  Auto) : 2 dépliants pendant le tour avant, **1** après, aux 4 configurations (`tests/e2e/one_disclosure.spec.js`).
- **#32 carte d'un deck sur téléphone.** Une vignette de 88 px seule sur sa ligne ; la couverture occupe maintenant
  la largeur de la carte (298 px sur 328 à 360 px), titre lisible, un appui l'ouvre. Sur ordinateur : 112 px.
- **#37 puces d'analyse.** Jeu fixe : 7 questions sur `ventes.csv`.

  | Mesure | Avant | Après |
  |---|---|---|
  | Puces à côté de l'analyse demandée | 5 (7 / 7) | **3** (7 / 7) |
  | Questions dont une puce refait le graphique affiché | 6 / 7 | **0 / 7** |

  (`analysis.suggest.relevant` : un angle par puce, jamais celui de la question.)
- **#38 colonnes à 360 px.** Le nom du fichier passait à une lettre par ligne (écrasé par « Ouvrir comme classeur »)
  et les fiches de colonnes formaient une bande coupée au bord ; à 360 px : nom sur sa ligne, fiches en deux colonnes,
  toutes entières. Vérifié dans `tests/e2e/data_analysis.spec.js` (4 configurations).

## Autres bancs

| Banc | Avant | Après |
|---|---|---|
| `trigger_bench.py` | 14343 / 14343 | **14355 / 14355** (+12 cas de `bench_slide_numbers`) |
| `pytest` | 1 échec connu (quota, bac à sable) | 1 échec connu |
| `node --test tests/js` | 497 | **499** |
| Budget statique | 3 219 643 | 3 223 690 (plafond 3 227 190) |

E2E (démo, 1280 et 360 px, clair et sombre) : `canvas_review_pass2.spec.js` 60 / 60, `one_disclosure.spec.js`
32 / 32, `data_analysis.spec.js` et `slide_numbers.spec.js` verts. `canvas_review_pass2` a manqué 1 fois sur 4
lancements sur téléphone à l'ouverture du tout premier deck (attente de la feuille, avant toute consigne de cette passe).

## Contre-revue (même jour)

Faux déclenchements et régressions trouvés sur la 2e passe, corrigés, avec tests (`tests/test_canvas_review_pass2.py`,
`tests/test_canvas_subject.py`, e2e `canvas_review_pass2` et `data_analysis`).

| Jeu | Avant contre-revue | Après |
|---|---|---|
| Phrases ordinaires prises pour un déplacement de diapo (date « le 15 en 16 », rendez-vous, tableau Excel, liste), sheet fermé | 5/5 prises | 0/5 |
| « à la fin de la diapo 3 », « en fin de compte », « at the end of the methods part » placés en dernière diapo | 3/3 | 0/3 |
| Légende, position, taille de la photo de couverture lues comme une nouvelle recherche | 3/3 | 0/3 |
| « Mets une photo de tramway en couverture » : sujet de la recherche gardé | 0/2 | 2/2 |
| Démo : nouvelle couverture avec un id neuf (l'ancien « g1 » était repris, panneau resté sur la dernière diapo) | 0/1 | 1/1 |
| Fiches de colonnes entières (contenu hors bordure) à 360 / 1280 | 1 / 3 débordent | 0 / 0 |
| Titres : « Write a word game », « guide to Python », « présentation complète sur Rome », « on AI », « sur l'IA » | 0/5 | 5/5 |

Bancs : déclenchements 14355/14355, numéros de diapos 55/55 cible, 55/55 dit, 9/9.
