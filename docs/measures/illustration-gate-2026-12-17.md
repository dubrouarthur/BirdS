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
