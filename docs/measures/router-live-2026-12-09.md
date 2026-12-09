# Routeur : mesures avec le vrai modèle (09/12/2026)

Endpoint de production (Bird S 4B, sorties structurées), `scripts/router_eval.py`. Le modèle n'est pas encore
entraîné sur les travaux de fichiers ni sur la console.

## Travaux sur fichiers (`--file-job`)

| Lot | Cas | Routeur (exactitude) | Mauvais arguments | Analyseurs seuls | p50 / p95 |
| --- | --- | --- | --- | --- | --- |
| Avant, 40 premiers cas, sans les fichiers en indice | 40 | 0,700 | 10 | 0,000 | 0,73 s / 2,01 s |
| Après, jeu entier, fichiers en indice comme en production + filet `_keep_file_job` | 117 | 0,897 | 5 | 0,838 (rappel 0,683) | 0,68 s / 0,89 s |

Les deux lignes ne portent pas sur le même lot : la première a servi à trouver le défaut, la seconde est la
référence à reprendre. Défaut trouvé : le module est bien choisi (aucun faux départ), mais la tâche est souvent
fausse (« passe ce fichier Excel en CSV » → `office_to_pdf`, « passe ces photos en webp » → `images_to_pdf`) ou
absente (« convertis ce PDF en JPG » → aucun module). Vu aussi en production : « Mets cette image dans un PDF »
refusé. Filet posé : la tâche lue contre les fichiers présents tient quand le routeur en nomme une autre ou aucune
(`router._keep_file_job`), à retirer quand le modèle sera entraîné sur les tâches et que la mesure le permettra.

## Banc général, 3 cas par classe (`--per-class 3`)

311 cas : routeur 0,910, hybride 0,923, analyseurs seuls 0,781 ; p50 0,67 s, p95 1,03 s ; JSON invalide 0 %,
repli 0 %. Le routeur seul a raison 53 fois où les analyseurs se trompent, l'inverse 13 fois.

## Hybride : l'équipe lue par les analyseurs tient quand le modèle répond « auto » (soir du 09/12)

7 des 24 erreurs de l'hybride étaient des tâches d'équipe (« Prépare une présentation de 6 slides … avec des
chiffres ») où le modèle rend `agent: "auto"` et les analyseurs `"on"` ; `router.merge` garde maintenant ce « on ».
Nouveau passage `--per-class 3`, catalogue avec les carburants et les écoles : 329 cas, routeur 0,924, hybride 0,942,
analyseurs seuls 0,775, p50 0,68 s, p95 0,98 s. Le tirage par classe a bougé avec les nouvelles familles : seuls 237
cas sont communs aux deux passages (hybride 224 → 225 justes, aucune régression) ; ce n'est donc pas un avant / après
strict sur le même lot.
