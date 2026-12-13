# Bird · Suivi de l’audit du 13 décembre 2026

Cette passe prolonge l’[audit du moteur documentaire](audit-documents-2026-12-13.md). Les tests utilisent des données de démonstration. Les séries ci-dessous se recoupent.

## Navigation et niveau de réflexion

Sur les 22 pages du site « À propos », le premier lien de la barre ouvre l’Académie. Dans le menu mobile, il suit Accueil. Le lien pointe vers `/academie` ou `/en/academy` dans le déploiement intégré. L’Académie conserve son menu initial.

[Barre sur ordinateur](2026-12-13/menu-fr-1440.png) · [Menu mobile](2026-12-13/menu-fr-360.png)

Le bouton suit le geste entre les crans. La valeur reste l’un des niveaux pris en charge par le modèle. Les autres oiseaux deviennent des points pendant le déplacement. Un clic ou une commande au clavier déplace le bouton en 180 ms. Le réglage système de réduction des animations supprime la transition.

![Glissement tactile enregistré dans le menu de réflexion en français](2026-12-13/reflexion.gif)

Capture de la démo locale sous Chromium, avec écran tactile émulé de 360 px. Les 130 vues du menu sont lues à 20 images par seconde. Cette séquence illustre le geste et ne mesure pas la cadence du navigateur.

## Défauts reproduits et vérifiés après correction

| Parcours | Défaut | Vérification |
|---|---|---|
| Présentations | En l’absence de plage numérique dans le guide, l’agent recevait « 0 à 0 diapositives ». | Les instructions FR et EN suivent le contenu, le public et le nombre demandé. En traduction, la structure d’origine prévaut. Les comparaisons ne prescrivent plus quatre pages. |
| Word et PowerPoint | Une réponse HTTP réussie pouvait contenir un fichier tronqué. | La taille et l’empreinte du contenu sont contrôlées avant de remplacer le brouillon. Sans Web Crypto, la vérification passe par une lecture du fichier sur le serveur. Réouverture des fichiers et nouvel envoi au chat. |
| Éditeurs mobiles | Les styles tardifs d’Excel modifiaient la règle de dimensionnement du titre dans PowerPoint. | L’essai à 320 px reproduisait la substitution. Le chargement des styles du classeur laisse désormais le titre et la barre inchangés. |
| Chat, Studio, comparaison | Une réponse partielle pouvait passer pour une réponse achevée. | Lecture commune des flux, caractères UTF-8 fragmentés et fins de lignes Windows. Dernier événement complet récupéré sans séparateur final. Une comparaison inachevée ne désigne aucun gagnant. |
| Atelier | L’assistant pouvait revendiquer des changements concurrents ou des actions refusées. | Contrôles avec un vrai dépôt Git local, refus simulés et décomptes de photos vérifiés. Les explications et les blocs de code restent visibles. |
| Données de l’agent | Aucun exemple de conversion visuelle PDF vers PowerPoint. Les exemples Python dépendaient de bibliothèques facultatives. | Exemples français et anglais ajoutés, distinction entre conversion, traduction et reconstruction modifiable. Vérification locale sans entraînement. |

## Contrôles

| Périmètre | Résultat |
|---|---|
| JavaScript | 1 394 réussites |
| Présentations natives, agent, consignes et rendu | 599 réussites, avec LibreOffice local et son chemin ajouté au lanceur de test |
| Site, routes et certificats de l’Académie | 403 réussites |
| Comptes, administration, connecteurs et services associés | 1 379 réussites et 7 tests ignorés |
| Office et traitements de fichiers | 1 455 réussites et 9 tests ignorés sur la première passe. L’unique échec exigeait une longueur minimale. La suite de 599 tests inclut le contrôle corrigé. |
| Agent et outils | 1 873 réussites, 40 tests ignorés et 6 échecs à la première passe. Les 6 cas passent en relance ciblée, dont deux scénarios CLI et Chromium sensibles à la charge de la machine. Les 414 derniers contrôles ont aussi été rejoués séparément. |

Le banc d’essai vérifie les schémas JSON une fois par schéma puis valide chaque décision. Sur les mêmes 20 décisions, le temps est passé de 3,17 s à 0,52 s. Ce gain concerne les tests, sans mesure de vitesse d’inférence. Les 4 203 décisions du jeu complet restent contrôlées.

Les tests de navigation utilisent Chromium, le tactile émulé et le clavier. Les réponses du modèle, les interruptions et les pannes d’enregistrement sont simulées sur ce cycle. Aucune relance GPU. Certains tests ne peuvent pas s’exécuter sans PostgreSQL de test, les bibliothèques d’entraînement ou les espaces de noms système.

## Prochaines vérifications prioritaires

1. Rejouer le contrôle visuel de l’Atelier sous charge et distinguer une page défectueuse d’une vérification incomplète. Mesurer séparément l’ouverture, le clic et les captures mobile et bureau.
2. Tester les modifications successives d’une image collée, importée ou générée après rechargement. Vérifier l’identifiant de l’image, le quota et les erreurs du fournisseur.
3. Étendre la couverture des traductions aux polices incorporées, textes longs et graphiques. Vérifier l’absence de perte après une modification manuelle et une seconde intervention de Bird.
4. Vérifier l’accessibilité des menus sous zoom, la reprise des conversations et les interactions entre connecteurs, Studio et projets. Conserver l’accès direct aux actions courantes sur petit écran.
