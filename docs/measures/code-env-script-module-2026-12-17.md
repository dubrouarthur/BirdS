# Environnement de code : dire comment `script.js` charge three.js, avant / après (17/12/2026)

Changement : une phrase dans `CODE_ENV` (`birds/harness/models.py`, FR et EN) : dans `script.js`,
`import * as THREE from "three"`, chargé par `<script type="module" src="script.js"></script>` ; tout le JavaScript
dans `script.js`, sans import entre fichiers locaux. Test : `tests/test_code_turns.py`.

- **Modèle** : Bird35B, mode Agent, Bird local branché sur la route de production, limite locale de 260 s par tour.
- **Demande** (jeu fixe, 2 lancers par bras) : « Crée un mini jeu : Secret santa, ou les personnages sont des
  bonhommes 3d et santa leur tire dessus ».
- **Taille du prompt** (partie système du tour de code) : 4 020 → 4 169 caractères (≈ 1 340 → 1 390 jetons).

| | Page HTML en entrée | Script livré | Jeu qui tourne sans erreur de console | Requêtes vers un tiers |
| --- | --- | --- | --- | --- |
| Avant (2 lancers) | 2/2 | 0/2 | 0/2 | 0 |
| Après (2 lancers) | 1/2 | 1/2 | 1/2 | 0 |

Avant : un lancer s'arrête sur une génération sans réponse (2 fichiers, pas de script), l'autre atteint la limite de
260 s pendant l'écriture du script ; dans ce lancer, un `index.html` envoyé avec du JavaScript est refusé par le
harnais (`not_html`) et la page est réécrite correctement. Après : un lancer livre 3 fichiers et 1 116 lignes en
2 min 23 (page avec `<script type="module" src="script.js">`, scène affichée, 2 avertissements three.js, aucune
erreur) ; l'autre part par l'outil de fichiers du chat, envoie un bloc vide et s'arrête.

Deux lancers par bras ne permettent pas d'attribuer l'écart à la phrase : la variance du modèle et la durée des
générations dominent. À refaire sur 10 lancers par bras avant de conclure.
