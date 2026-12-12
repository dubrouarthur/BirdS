# Projets web générés dans l’Atelier

## Constats

Le parcours Qwen acceptait plusieurs fichiers, mais la consigne « site autonome » ne précisait
pas comment les répartir. L’aperçu pouvait charger des scripts et styles non reliés au fichier
HTML. Le site ouvert depuis le ZIP risquait donc de se comporter autrement.

Le guide proposait également une commande de navigateur absente de l’image. Le serveur
de l’Atelier ne demandait aucune mesure au navigateur du runner après une modification.

## Parcours vérifié

| Étape | Observation |
|---|---|
| Création | Le CLI écrit un seul `index.html` dans un projet vide. La première version Git contient `index.html`, `style.css` et `script.js`, avec les deux références explicites. |
| Contrôle | Chromium constate le débordement à 360 px et une exception en cliquant sur le bouton. La réponse « Terminé. » est écartée. |
| Révision | Le CLI retrouve le projet dans un nouvel espace, corrige uniquement le CSS et le JavaScript. Le HTML reste identique octet par octet. |
| Nouveau contrôle | Le navigateur confirme un affichage sans débordement ni erreur détectée à 360 et 1280 px. Les fichiers vérifiés sont ceux de la version enregistrée. |
| Stockage | Le nom du projet est défini pendant la première sauvegarde. Sur ce parcours de deux versions, les publications auprès du stockage simulé passent de trois à deux. |

La séparation automatique s’applique uniquement à un premier enregistrement composé d’un
seul `index.html` admissible. Une demande explicite de fichier unique, un exemple simple ou
un dépôt attaché conserve sa structure. Le serveur ne réorganise pas les versions existantes.

## Périmètre et reproduction

Dans un environnement avec Chromium, Node et OpenSSL, définir `BIRD_TEST_QWEN_CLI` sur
`cli-entry.js` de Qwen Code 0.29.9 et `BIRD_PLAYWRIGHT` sur le chemin du module
`playwright-core`. Exécuter `python -m pytest -q tests/test_atelier_page.py`.

Le scénario utilise le CLI, Git, le relais local, le script de rendu du runner et Chromium.
Les réponses du modèle sont prédéfinies. Le stockage Supabase et le transport HTTP
vers la machine sont simulés. Le test ne mesure ni la latence de Railway ni la qualité
des choix graphiques du modèle.

Le contrôle examine la page d’entrée statique et les ressources web textuelles de l’aperçu.
Il détecte les fichiers liés absents ou vides, les pages sans affichage, les erreurs
JavaScript et les débordements. Il ne valide pas les photos binaires, les parcours métier
complets ou les serveurs de développement. Une page en erreur reste disponible pour
correction. Dans ce premier banc, le contrôle se limitait aux mesures du navigateur.
La [vérification visuelle facultative](atelier-vision-studio-2026-12-12.md) peut depuis faire un appel supplémentaire.
