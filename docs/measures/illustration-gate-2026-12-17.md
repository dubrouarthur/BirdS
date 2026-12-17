# BirdImage retiré à tort : « Génère trois photos réalistes pour ma présentation » (17/12/2026)

## Ce qui s'est passé en production

Compte de test, version 70cd5412a3a0, BirdImage actif pour ce compte (`/api/health` : `image_generation.enabled = true`,
modèle `birdimage`, outil `generate_image` « on »).

- « Fais-moi trois images pour ma présentation sur Monaco : … » : Bird a fait des dessins (outil Dessin) et a dit
  honnêtement qu'ils ne correspondaient pas.
- « Génère trois photos réalistes pour ma présentation sur Monaco : … » : « aucun générateur d'images réalistes n'est
  disponible dans cet environnement », puis des liens vers des photos libres.

Cause : le garde-fou du 14/12 (`backends.py`, une illustration payante doit être demandée par la personne dans ce tour,
jamais par un document joint). Quand la demande nomme un fichier Office (« présentation », « rapport »…), BirdImage
n'est laissé que si `agentfirst.illustration_route` lit une demande explicite de génération. Sa règle voulait le verbe
**juste avant** l'image, avec au plus un article : un nombre (« trois », « 2 », « some »), un mot d'aspect
(« belles », « realistic ») ou « fais » (alors que « make » était accepté en anglais) faisaient retirer l'outil pour
tout le tour.

## Correctif

- `illustration_route` : entre le verbe et l'image, un nombre ou une quantité, puis au plus un mot d'aspect d'une
  liste fermée ; « fais / faites » comme « make ». Les refus voulus restent : « Fais un PowerPoint avec un beau
  visuel », « Fais une présentation sur Monaco avec trois images », une consigne à traduire, une explication, un texte
  entre guillemets.
- `office_made` (nouveau) : la personne demande-t-elle **un fichier Office** (« fais un diaporama », « prepare a slide
  deck »), ou des images **pour** un fichier à elle (« trois photos pour ma présentation ») ? Dans le second cas, le
  tour n'est plus traité comme « une illustration dans un document à livrer » : BirdImage est montré directement, sans
  la consigne « une seule image, puis le fichier Office », et l'outil n'est plus retiré après la première image.
  Les trois photos sont faites (carrousel).

## Mesure avant / après (jeu fixe de 24 demandes)

Le jeu : 12 demandes explicites de génération avec un fichier Office nommé, 10 demandes qui ne doivent pas
déclencher une génération payante, 2 refus explicites (« reuse »). Fichier :
`/tmp/claude-0/s/160344967841/scratchpad/img-gate/cases.json`, mêmes phrases dans `tests/test_chat_illustration.py`.

| | Bonnes décisions | Demandes explicites retirées à tort | Générations ouvertes à tort |
| --- | --- | --- | --- |
| Avant (release 6d729cbb) | 15/24 | 9 | 0 |
| Après | 24/24 | 0 | 0 |

Tests : `tests/test_chat_illustration.py` 44 réussis (dont la conversation « trois photos pour ma présentation » de
bout en bout avec un faux fournisseur d'images : 3 images faites, aucun fichier Office forcé) ; sur l'ancien code, les
7 nouvelles phrases et cette conversation échouent. Suites image, Office, diapositives et documents : 1 230 réussis.

## Suite : images demandées dès le premier message d'une présentation (17/12/2026, soir)

Signalement : « quand je les demande au début, deux fois il a choisi de dessiner sans raison » ; demandées au tour
suivant (« ajoute des images »), les images étaient bien faites par BirdImage.

Cause : le même garde-fou du 14/12. Le premier message nomme le fichier (« présentation », « prez », « diaporama ») ;
si la règle n'y lit pas une demande explicite de génération (« avec des images », « illustré », « une présentation sur
Monaco »), BirdImage est retiré pour tout le tour. Le modèle trouve alors l'outil Dessin par la recherche d'outils et
dessine. « Ajoute des images » au tour suivant ne nomme aucun fichier : le garde-fou ne s'applique pas.

Correctif :

- Une nouvelle présentation, ou un document où la personne demande des images, est « illustrée » : ses propres images
  d'abord, une photo libre créditée pour un lieu, une personne, un monument ou une œuvre réels, BirdImage pour le reste
  (4 images au plus par tour), jamais l'outil Dessin à la place d'une photo. « Des images pour chaque diapo » en fait
  plusieurs (plus de règle « une seule image »).
- L'outil Dessin est retiré des tours qui créent une présentation ou un document, sauf si la personne demande un dessin
  (« dessine », « croquis », « pictogrammes »…) ; la consigne le réserve alors aux dessins demandés.
- Inchangé : un document Word sans demande d'images ne propose pas BirdImage (une illustration payante est demandée par
  la personne) ; « sans images » non plus ; un classeur Excel garde ses outils.

Mesure : jeu fixe de 20 premiers messages (`FIRST_MESSAGES` dans `tests/test_chat_illustration.py`), chaîne complète
de `/api/chat` au runner local, faux modèle qui tente l'outil Dessin.

| | Bonnes décisions | BirdImage proposé quand une présentation ou des images sont demandées | Outil Dessin refusé dans un fichier sans dessin demandé |
| --- | --- | --- | --- |
| Avant (release 0a4e9606) | 4/20 | 1/14 | 0/16 |
| Après | 20/20 | 14/14 | 16/16 |

Les 4 décisions déjà bonnes avant : l'explication (« Explique comment ajouter des images… »), le classeur Excel et les
deux dessins demandés, qui gardent l'outil Dessin.
