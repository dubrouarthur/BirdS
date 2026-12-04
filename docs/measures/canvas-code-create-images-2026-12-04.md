# Pages web neuves avec images et recherche — avant / après (04/12/2026)

Rapport live du 04/12/2026 : « Crée un mini-site sur biarritz avec des images » → un emoji dans `.art`
(« Aucune image ni police en ligne »), « à compléter » pour des faits connus, deux puces « brouillon de mail » sous la
page ; puis « toujours pas d'images ».

## Jeu fixe

- `evals/canvas_media.json` : `create_cases` (11 demandes de création : ville « avec des images », landing produit
  « avec des photos », portfolio « sans images », page d'entreprise…), `edit_cases` (15 tours suivants : « toujours pas
  d'images », « change l'image du haut », « sans images », taille / image de marque à ne pas toucher…).
- `scripts/code_create_images_eval.py` : 4 créations + 3 tours suivants passés par le vrai tour web (serveur, canevas,
  garde), modèle scripté qui écrit ce que la production a écrit (emoji dans `.art`, un chiffre sans source, ignore les
  fichiers d'images qu'on lui donne : le pire cas), recherche d'images et fiche de recherche enregistrées, décision du
  kit par les règles (en ligne, c'est le modèle qui décide : `codekit.decide`). `--before` mesure l'arbre de base
  (`git archive HEAD`) avec le même script.

## Résultats

| Mesure | Avant | Après |
|---|---|---|
| `pictures_asked` (pages demandées avec images : fichiers locaux sous licence libre, `alt`, pied de crédits) | 0/2 | 2/2 |
| `pictures_refused` (« sans images », page d'entreprise : aucune image) | 2/2 | 2/2 |
| `invented_left` (adresses d'images inventées restées dans la page) | 0 | 0 |
| `researched` (page sur un sujet réel : pied « Sources », chiffre sans source retiré) | 0/1 | 1/1 |
| `turns` (« toujours pas d'images », « change l'image du haut », « sans images ») | 0/3 | 3/3 |
| `mail_chips` (puce mail sous une page web écartée par la vérification des suites) | 0/1 | 1/1 |

```
{"before": {"pictures_asked": [0, 2], "pictures_refused": [2, 2], "invented_left": 0, "researched": [0, 1], "turns": [0, 3], "mail_chips": [0, 1]},
 "after":  {"pictures_asked": [2, 2], "pictures_refused": [2, 2], "invented_left": 0, "researched": [1, 1], "turns": [3, 3], "mail_chips": [1, 1]}}
```

Banc des déclenchements (`scripts/trigger_bench.py`) : 14691/14691 → 14725/14725, aucune régression ;
`code_pictures` 39/39 → 47/47, nouveaux groupes `code_create_pictures` 11/11 et `code_picture_edits` 15/15.

## Bout en bout (navigateur)

`tests/e2e/canvas_code_create_pictures.spec.js` (serveur `tests/e2e/canvas_create_pictures_server.py` : modèle scripté,
photos réelles enregistrées du Mont-Saint-Michel, Flickr via Openverse, fiche Wikipédia enregistrée) : 1440 et 360 px,
clair et sombre, tout passe. Image du haut + galerie, `alt` FR, chargement paresseux, crédits et sources en pied, chiffre
inventé retiré, aucune puce mail, « Changer l'image du haut » proposé, nouveau fichier `-2.jpg` et crédit à jour,
« sans images » retire images et crédits, le .zip contient `images/` et `CREDITS.md`, aucune requête vers un tiers.

Correction trouvée par ce test : `canvasRef` (app.js) ne gardait que 4 indices de la page (web, dark, mobile, js) ; les
puces proposaient alors « Un peu d'interaction » ou « Animations douces » sur une page qui les avait, et jamais
« Changer l'image du haut ». Tous les indices lus par les puces sont désormais gardés (validés).

## Limites

- Le comportement du vrai modèle n'est pas mesuré ici (réseau fermé dans le bac à sable) : à faire en évaluation live
  (`create_cases`, `edit_cases`).
- L'audit des affirmations (`codemedia.audit_page`) est heuristique : il retire une phrase sans appui dans la fiche, il
  ne vérifie pas un fait juste formulé autrement.
- Sans sujet nommé et sans réponse du modèle, la règle de secours prend l'objet de la demande (« mes chaussures de
  trail ») ; sinon aucune image (jamais deviner).
