# Captures dans les résultats d'outils : la page relue en image (10/12/2026)

Port Kimi (recommandation 1) : un outil peut rendre des images au modèle **dans son résultat**
(`birds/harness/toolresult.py`, `ToolResult`) ; la route chat les envoie en parties `image_url` du message `tool`
(`chatroute.openai_messages`), sous un budget (4 images d'outil au plus, 1,5 Mo de data URL, les plus récentes d'abord,
8 images par requête avec celles du tour). Data URL PNG / JPEG / WebP seulement, octets vérifiés (signature du format,
5 Mo décodés au plus) : jamais une adresse que le serveur irait chercher, jamais un SVG. Un modèle sans vision, la route
brute, un repli et l'état sauvegardé n'en reçoivent aucune.

Application : la vérification de page (Bird Runner v7, `check_page.cjs`, compatible v6) rend des captures JPEG à 360 px,
360 px en mode sombre et 1280 px. Le 35B, qui voit, les regarde (`pagecheck.look` : un appel court, sortie validée par
schéma, avec les fichiers de la page pour comparer l'intention au rendu) et nomme les défauts visibles qu'aucune mesure
ne voit (contraste, mode sombre, chevauchements, mise en page à 360 px). Ces défauts et les captures vont au tour de
correction avec les faits mesurés. La fiche « Vérifiée » ne dit que ce que le harnais a fait (« Relue en image :
360 px, 360 px en mode sombre, 1280 px »), jamais les mots du modèle. `BIRD_PAGECHECK_LOOK=0` coupe le regard (bras A/B).

## Mesure (Bird 35B Fast, petit jeu, en série)

`scripts/visual_fix_eval.py`, jeu fixe `evals/visual_fix` (une demande d'édition identique : ajouter une ligne de
contact), jugé par `scripts/code_check.cjs` dans le vrai cadre d'aperçu. Sous-ensemble de 4 pages (3 avec un défaut
visuel, 1 propre), un passage par bras, à la demande du propriétaire (petites mesures). Données :
`kimi-tool-images-2026-12-10.json`.

| page (défaut) | avant (faits texte seuls) | après (captures regardées) |
|---|---|---|
| dark_cards_white_on_white (contraste sombre) | non corrigé, 0 tour | 1er passage : défaut vu, tour sans changement écrit ; 2e passage : **corrigé** en 2 tours (accessibilité 4 → 5) |
| light_grey_text (contraste clair) | non corrigé, 0 tour | 1er passage : l'édition demandée n'a pas été écrite (avant le regard, aléa du modèle) ; 2e passage : **corrigé** en 1 tour |
| edge_no_padding (marge) | non corrigé | non vu par le regard, page inchangée |
| clean_bakery (propre) | intacte | intacte (regard : « rien à signaler ») |

- Défauts visuels corrigés en 2 tours au plus : **avant 0/3**, après 2/3 pages sur leur meilleur passage (2 des 4
  passages faits sur ces pages) ; aucun faux déclenchement sur la page propre ; aucun critère cassé.
- Note de design moyenne inchangée (4,5 → 4,5 sur le premier passage) ; aucune régression d'un critère visuel.
- Coût : le regard prend 0,5 à 1,3 s (trois captures et les fichiers) ; un tour sans défaut compte ~5 600 jetons d’entrée au total ;
  un tour sans défaut passe de ~8 s à ~12 s, un tour corrigé de ~8 s à 18-31 s.
- Le regard trouve les défauts de contraste (clair et sombre, avec la règle CSS en cause grâce aux fichiers montrés) ;
  il ne voit pas une marge manquante au bord de l'écran : piste suivante (consigne du regard, ou un fait mesuré
  « texte à moins de 12 px du bord »).

Jeu petit, un passage : la conclusion est « pas pire, nettement mieux sur le contraste » ; à confirmer sur le jeu entier
(14 pages) quand le point d'accès est libre.

## Deux pistes parallèles comparées

La piste moonshot batch B (`wf_aaeb7110-06e-6`) a fait la même idée : une seule capture PNG de la carte v6, regard
sur un message `user`, sans changement du runner. Celle-ci est gardée (images génériques dans les résultats d'outils
de l'agent, budget d'images, captures JPEG v7 dont le mode sombre, captures rendues dans un vrai message `tool`).
Repris de l'autre : la vérification des octets (signature PNG / JPEG / WebP, taille décodée) et les fichiers de la
page montrés avec les captures.

## Tests

`tests/test_tool_images.py`, `tests/test_pagecheck.py`, `tests/test_runner_check.py` (vrai Chromium),
`tests/js/pagecheck.test.mjs` ; ruff ; `scripts/trigger_bench.py` 36397/36397 (inchangé).
