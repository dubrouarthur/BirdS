# Documents : de vraies images — avant / après (30/11/2026)

Retour du propriétaire (point 6) : « Bird a toujours autant de mal à trouver des images pour les documents ».
Trois causes constatées dans le code, corrigées, mesurées sur des jeux fixes (`scripts/image_eval.py`).

1. **Un document fait par l'outil entraîné (`make_document`) n'était jamais illustré** : adopté dans le canevas sans
   passer par la recherche d'images.
2. **Un document n'avait pas d'image d'en-tête** (seuls les decks avaient une couverture).
3. **La langue n'arrivait pas jusqu'à la recherche** dans le chat (`images.finder` → `search_web` sans `lang`) :
   une requête française n'avait pas son dernier repli (« chaton heureux » → « chaton »).

## Ce qui change

- `birds/canvas/pictures.py` : un document qui arrive sans image (moins de deux) reçoit une image d'en-tête et jusqu'à
  trois figures, là où le sujet se montre. **Le modèle décide** (un appel court à sortie structurée : ce que montre
  chaque photo, sa légende ; schéma validé, requêtes nettoyées, jamais de « photo » d'un graphique ou d'une
  statistique) ; les titres ne sont que le filet (sujet du document d'abord, jamais « Introduction », « Budget »,
  « Chiffres clés »…, jamais pour une note de cadrage, une proposition ou une procédure). Une lettre ou un compte
  rendu n'en reçoivent pas.
- Le harnais cherche, vérifie et crédite (`images.resolve` : licences libres seulement, auteur, licence et lien
  source gardés ; avec le modèle, chaque candidate est regardée). Une recherche sans résultat ne laisse aucun cadre
  vide ; une même photo trouvée deux fois n'est montrée qu'une fois.
- Affichage : bandeau au-dessus du titre (page de garde ou en-tête compact), crédit sur l'image, « Une autre image » /
  « Sans image » ; figures numérotées avec légende, source et licence ; le .docx porte l'en-tête et les figures.
- `adopt_files` illustre le document adopté (12 s au plus avant l'envoi de la réponse) ; `images.finder` transmet la
  langue.

## Mesure 1 — images par document (14 documents fixes façon `make_document`, FR/EN, recherche réelle)

`scripts/image_eval.py --docs before|after` : le chemin de production (`convert.from_tool`, `finish_doc`, puis le
plan d'images et `images.finder`), **sans modèle** ici : c'est le filet des titres qui est mesuré, pas le choix du
modèle ni son regard sur les candidates. JSON bruts : `doc-pictures-2026-11-30-{before,after}.json`.

| Mesure (10 documents à illustrer + 4 documents de travail) | Avant | Après |
| ---------------------------------------------------------- | ----- | ----- |
| Documents avec au moins une image                          | 0/10  | 10/10 |
| Documents avec une image d'en-tête                         | 0/10  | 10/10 |
| Images par document                                        | 0     | 2,5   |
| Licence libre, auteur et lien source affichés              | —     | 25/25 |
| Sur le sujet (un mot du sujet dans le titre de la photo)   | —     | 23/25 |
| Documents de travail laissés sans image                    | 4/4   | 4/4   |
| Temps de recherche médian / max par document               | 0 s   | 7,4 s / 22 s (20 s au plus par tour, 12 s pour un document adopté) |

Premier passage du filet (requête = titre de section seul) : 34 images dont 25 sur le sujet (74 %), avec des hors
sujet nets (« Restoration works » → un comptoir japonais, « The arena » → un stade américain). Le sujet du document
placé en tête de la requête : 25 images dont 23 sur le sujet (92 %) — moins d'images, plus justes. Limite connue du
filet, à lire dans le JSON : un mot du sujet dans le titre ne suffit pas toujours (« Le loup en France » → la commune
de Saint-Loup-sur-Thouet). En production le modèle regarde chaque candidate (`vision_judge`) : **à mesurer en live**
(choix du modèle, taux de refus du regard) dès qu'un point d'accès modèle est disponible ; non mesuré ici.

## Mesure 2 — la langue transmise à la recherche (40 requêtes fixes, recherche réelle)

`scripts/image_eval.py --local --no-lang` (le chat avant) puis `--local` ; JSON :
`image-eval-2026-11-30-finder-{before,after}.json`.

| Mesure                                    | Avant | Après |
| ----------------------------------------- | ----- | ----- |
| Photos trouvées (37 requêtes à photo)     | 34    | 36    |
| Trouvées, libres et sur le sujet          | 33    | 35    |
| Requêtes françaises trouvées (23)         | 20    | 22    |
| Médiane / p90                             | 0,83 s / 5,48 s | 0,87 s / 5,52 s |

Retrouvées : « Albatros en vol sur l'océan », « équipe en réunion ». Reste manquée : « tramway à Bordeaux ».

## Tests

`tests/test_doc_pictures.py` (11 cas : plan, validation du choix du modèle, repli, adoption, rien d'inventé, .docx),
`tests/e2e/canvas_doc_pictures.spec.js` (bureau et 360 px, clair et sombre : bandeau, crédit, figures légendées,
retirer / remettre, .docx à 3 images). trigger_bench 3613/3613.
