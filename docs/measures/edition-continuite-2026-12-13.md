# Bird · Continuer un travail après une modification ou une interruption

Ce contrôle complète [les choix de bibliothèques et de formats](edition-agent-2026-12-13.md) et [l’audit des blocages](audit-documents-2026-12-13.md). Les exemples emploient des documents et des comptes fictifs.

## Ce qui doit rester modifiable

Le fichier Office de la dernière révision enregistrée reste la référence. Une page HTML peut servir à présenter une interaction ou une démonstration web. Pour continuer un travail dans Office, on vérifie les objets du fichier natif, son rendu et la version transmise au tour suivant.

| Cas rejoué | Résultat observé | Test |
| --- | --- | --- |
| Déplacer des cellules sources, puis faire modifier le budget par Bird | À la quatrième révision, le total vaut 106. Le graphique de Bilan lit les cellules E3 à E5 de Ventes. Sa série contient 30, 28 et 48. Les références externes et les noms définis sont préservés. | [Classeur](../../tests/test_workbook_chart_links.py) |
| Saisir du texte juste avant ou après un lien, deux fois | Le nouveau texte reste ordinaire. Le lien conserve sa destination, y compris dans un tableau. Les liens qui traversent un saut de page gardent leur traitement antérieur. | [Word](../../tests/test_native_word_link_edges.py) · [Rendu](../screenshots/continuite-2026-12-13/liens.png) |
| Ajouter une photo après avoir modifié le titre | Bird trouve l’espace disponible entre les groupes et garde les notes, le lien et la première illustration. L’image ajoutée reste un objet distinct. | [PowerPoint](../../tests/test_pptx_photo_slot.py) · [Deux versions FR et EN](../screenshots/continuite-2026-12-13/placement.png) |
| Poser une légende sur un panneau foncé | Le contraste mesuré sur l’exemple en français passe de 1 à 17,31 pour 1. La couleur explicite, les photos, les fonds partagés et les dégradés restent sous le contrôle du créateur. | [Contraste](../../tests/test_deck_panel_contrast.py) |

| Avant | Après |
| --- | --- |
| ![Les légendes disparaissaient sur le fond bleu nuit](../screenshots/continuite-2026-12-13/ppt-avant.png) | ![Les deux légendes sont lisibles sur le panneau](../screenshots/continuite-2026-12-13/ppt-apres.png) |

Les rendus ont été examinés avec LibreOffice. Les formules, plages et caches des graphiques ont été relus dans les fichiers XLSX. Un test de rendu Office sur Windows ou macOS reste nécessaire pour contrôler les différences de polices et de mise en page.

## Quand une action s’interrompt

- Le [volet Excel](../../tests/e2e/ms365.spec.js) vérifie la feuille sélectionnée au départ avant d’afficher une proposition. Un [changement de feuille](../screenshots/continuite-2026-12-13/feuille.png) conserve le brouillon. [Arrêter](../screenshots/continuite-2026-12-13/arret.png) libère la saisie pendant la lecture. Le retour tardif d’Office ne peut plus réactiver l’ancienne demande. Une écriture engagée mérite toujours une vérification.
- Le [chat](../../tests/e2e/chat_resume.spec.js) signale une [réception incertaine](../screenshots/continuite-2026-12-13/reception.png) et attend le choix de l’utilisateur. Le navigateur reprend la lecture par identifiant quand il en possède un. Une réponse tardive de l’API de santé laisse le [focus clavier](../screenshots/continuite-2026-12-13/clavier.png) sur la question choisie.
- Côté serveur, l’attente du prochain événement ne dépasse plus le temps restant avant fermeture. La limite tient compte du temps de préparation sur Vercel. Voir [Reprise du chat](../RESUME.md) et [déploiement](../DEPLOY_VERCEL.md).
- Le [relais de Qwen Code](../../tests/test_engine_relay.py) borne le temps total quand l’amont continue d’envoyer uniquement des signaux de connexion. Il rend le créneau du modèle et écarte les appels d’outils incomplets. Le [contrôle de démarrage](../../tests/test_atelier_relay_gate.py) accepte les deux révisions attendues du moteur de l’Atelier et rejette une modification inconnue.
- La mesure sépare désormais le premier fragment, le premier texte et le premier appel d’outil. Aucun contenu supplémentaire n’est journalisé. Prochaine mesure utile sur le [Full](endpoint-full-latence-2026-12-12.md) à charge comparable, avec des demandes courtes et longues en concurrence. Aucun gain de vitesse du modèle n’est déduit des tests locaux.

## Vérifier l’aperçu d’un site après trois tours

Le [test de révision du site](../../tests/e2e/code_refresh.spec.js) rejoue un flux d’agent simulé. Le premier site possède un bandeau noir. L’ajout de la variable orange ne change que le filet au bas de la page. À la troisième demande, le bandeau utilise aussi cette couleur. Chromium mesure le fond visible de l’en-tête et la bordure, contrôle les liens vers deux autres pages et compare les fichiers du ZIP. Il est donc possible de repérer une variable présente dans le code sans effet sur la zone demandée.

![Les trois aperçus sur ordinateur et téléphone](../screenshots/continuite-2026-12-13/site.jpg)

## Comptes, Projets et Studio

- La [déconnexion](../screenshots/continuite-2026-12-13/deconnexion.png) propose le retrait des projets synchronisés même quand il n’y a aucune conversation. Une réponse HTTP valide sans confirmation explicite ne clôt pas la session à l’écran. Un [effacement partiel](../screenshots/continuite-2026-12-13/effacement.png) indique que les projets peuvent rester sur le serveur, sans lancer de nouvelle suppression.
- La synchronisation de projets nécessite l’accord de l’utilisateur. L’installation sur une base qui possède déjà une procédure de fermeture de compte plus récente ajoute uniquement le stockage manquant. Les essais PostgreSQL couvrent aussi le cas où ce stockage existe, la concurrence entre deux premières écritures, l’isolation des comptes et l’import atomique de la bibliothèque Studio.
- Le [catalogue](../MCP.md) compte 80 services dont 22 sans compte. Une recherche de guide public ne doit pas proposer la connexion d’un espace privé lorsque ce guide est masqué.

Les scénarios de navigateur utilisent le vrai code de Bird avec des données synthétiques. Le volet utilise un hôte Office.js simulé. Le scénario de l’Atelier exécute Chromium et la CLI Qwen Code avec des réponses de modèle simulées et vérifie les vues avant et après modification. Aucun de ces essais ne mesure la précision du modèle en production.

## Contrôles de livraison

| Périmètre | Contrôle du 13 décembre |
| --- | --- |
| Interface du chat | 49 parcours de `scripts/check_chat_ux.py` validés par lots. Les étapes qui ont expiré ont été rejouées séparément, sans relever leurs délais. Le test du clavier retarde volontairement la réponse de santé au rechargement. |
| Volet et navigateur | Les 248 tests JavaScript de la sélection Office, Studio et connecteurs et les 27 cas compte et conversation ont réussi. Catalogue vérifié à 320, 360, 960 et 1 280 pixels. |
| Serveur | 1 593 tests Python réussis sur la première sélection. Les deux tests optionnels ont été rejoués dans la suite de 13 contrôles de l’Atelier avec les exécutables installés. Les contrôles ciblés après les dernières corrections recouvrent une partie de cette sélection. |
| Temps de réponse | Le test de démarrage a dépassé son seuil de 10 secondes sous charge concurrente dans le banc local. Rejoué seul, il a réussi. Le coût d’un démarrage à froid en production reste à mesurer. |
| PostgreSQL isolé | 33 cas sur chaque configuration de départ, avec et sans table de projets. Le regroupement des quatre migrations en une transaction a également passé les 33 cas. |

Pour refaire les contrôles du navigateur, utiliser la démo locale de `scripts/check_chat_ux.py` puis lancer `tests/e2e/projects_sync.spec.js` avec Node. Le second scénario démarre son serveur de test. Utiliser un répertoire de captures distinct par exécution. Les tests de concurrence SQL exigent une base de test jetable.

## Vérification après publication

Le 13 décembre 2026 à 14 h 58 à Paris, [Bird](https://www.askbird.io/) sert la [révision 52b59e50](https://github.com/dubrouarthur/BirdS/commit/52b59e50ed2f799d3a29ed246871fd23321572c3). Les trois modules du complément Excel et huit fichiers du chat, du Studio, des projets et des comptes ont été comparés octet par octet à cette révision. L’API de santé confirme 260 secondes. Les trois endpoints d’inférence sont en pause.

Le [catalogue](https://www.askbird.io/api/studio/connectors) signale 23 services disponibles sur 80, dont 22 sans compte. Les 57 autres sont annoncés. Les six ajouts du jour sont classés disponibles sans compte. Ce contrôle vérifie la publication du catalogue. Il ne valide pas chaque fournisseur en situation réelle.

Les quatre migrations ont été appliquées ensemble. Les procédures Studio et Projets ont les mêmes empreintes que lors de l’essai sur PostgreSQL isolé. Seul le rôle de service parmi les trois rôles vérifiés peut les exécuter. Les accès directs des rôles anonymes et authentifiés à la table des projets sont interdits. La procédure de suppression du compte conserve son empreinte précédente. Ces contrôles se limitent aux métadonnées.

Sur mobile, [la fenêtre de pause](../screenshots/continuite-2026-12-13/indisponibilite.png) propose le contact et l’Académie. La [lecture du film](../screenshots/continuite-2026-12-13/film.png) a dépassé trois secondes. La vidéo publiée dure 104 secondes et sa définition est de 960 × 540 pixels.
