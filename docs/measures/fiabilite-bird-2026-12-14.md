# Fiabilité de Bird · audit du 14 décembre 2026

[Plan des 40 actions](../BIRDCLOUD_AGENT.md#plan-daction) · [Architecture du Runner](../BIRD_RUNNER.md) · [Comparatif en aveugle](../BIRDCLOUD_AGENT.md#essai-comparatif-en-aveugle)

## Contrôles complémentaires du 14 décembre en UTC

- **Chat et classeur** · Une capture montrait un classeur modifié et aucune diapositive. Le fichier original était indisponible. Sur dix valeurs fictives de 2016 à 2025, la [reproduction](../../tests/e2e/kpi_trend.spec.js) passe de 20,3 à 24,8 par m², soit +4,5 et +22,2 %. Le test vérifie les dix valeurs dans le graphique du fichier téléchargé et un seul envoi après rechargement. Le [test serveur](../../tests/test_kpi_turn.py) vérifie séparément l’absence d’appel au modèle et aux outils.
- **Documents** · Le [contrôle avec fichiers témoins](../../scripts/check_office_delivery.py) a trouvé en production deux cellules de tableau non éditables et un style de couverture indisponible. Il vérifie la réouverture après deux modifications et l’export de données en présentation.
- **Service connecté** · Bird35B a produit trois diapositives sur un tramway fictif en 32 s. Relecture de la chronologie et des valeurs 2, 8 et 3 millions dans le graphique. Un seul exemple ne donne pas un taux de réussite.
- **Machine privée** · Une machine éphémère réelle a conservé le fichier après reconnexion et l’a isolé d’une autre session. Un formulaire et une scène WebGL se sont affichés à 360 et 1 280 px. La confirmation, le score, la touche Espace et la caméra ont été testés sur ordinateur. Machine supprimée après 66,9 s. Le test utilisait un compte simulé et ne valide pas les droits de chaque abonnement réel.
- **Comptabilité** · 82 tests SQL sur une base PostgreSQL jetable. Les essais incluent la réservation expérimentale de crédits. Cette campagne ne change aucun solde ni schéma de production.

## Complément du 15 décembre en UTC

Un deuxième essai avec une VM réelle et une offre Plus simulée a fait passer le même projet par deux appels de sélection de l’environnement. Une seule machine a été créée. Les deux appels ont signalé un environnement privé et le second a permis de relire le fichier index.html. Délai de démarrage de 10,9 s, durée totale de 12,4 s avant suppression. Ce scénario ne mesure pas un basculement sous charge.

En local, [l’essai de livraison](../../scripts/check_office_delivery.py) traite maintenant un classeur dont les prix au m² sont codés par le format des cellules et accompagnés d’une colonne de pourcentages. Le test rouvre trois diapositives, retrouve dix valeurs dans la courbe et contrôle le passage entre les deux tableaux de cinq lignes. Une deuxième entrée mélange euros et euros par m² et doit être refusée. Les vérifications navigateur sur ce cas ont été rejouées en complément des 79 parcours de démonstration du chat.

Le contrôle de production sur mobile a aussi montré qu’une demande locale à zéro jeton réduisait le nombre d’essais sans compte. Avant correction, l’admission réservait une unité dès l’entrée dans le chat et la conservait après livraison. La [régression](../../tests/test_kpi_turn.py) vérifie que le serveur restitue cette réservation une seule fois après le calcul local ou le diagnostic d’import. Un appel réel sans statistiques du fournisseur reste comptabilisé. Les deux tests utilisent un magasin simulé. Le navigateur a vérifié le solde après rechargement sur ordinateur et téléphone.

Le test mobile sur la version publique `a251ee9a` a retrouvé deux essais sur deux, après livraison du fichier et rechargement. Bird affichait 0,4 s et zéro jeton. Ce délai concerne le calcul, sans le temps de téléchargement. Les quatorze composants des diapositives, notes et graphiques comparés étaient identiques à ceux de la version rendue avec LibreOffice. Les essais de retouche des fichiers synthétiques sur le site ont réussi.

La suite web étendue a donné 378 réussites et un échec lié à l’installateur. Dans le conteneur de test, le processus qui recueille les processus orphelins était un interpréteur Python. Les 379 tests passent quand ce processus simule `init`. Ce test utilise un processus factice et ne couvre pas une installation réelle avec carte graphique.

## Pourquoi les contrôles précédents ont laissé passer des défauts

Un test de disponibilité du relais ne vérifie pas qu’un modèle peut lancer une commande. Un fichier que l’on peut rouvrir peut rester partiellement traduit. Une capture de l’accueil ne dit rien du bouton suivant. Ce sont ces écarts entre le contrôle et le résultat attendu qui ont motivé les changements ci-dessous.

| Risque observé | Correction et preuve | Limite de la preuve |
|---|---|---|
| Le modèle sélectionné n’utilise pas la VM | Le [routage des outils](../../birds/web/project_runner.py) est distinct de celui de l’inférence. Les [tests du projet](../../tests/test_project_runner.py) couvrent le compte, l’offre, le modèle, la capacité et la perte d’une VM. | Les modèles via fournisseur suivent cette route pour le code. Le moteur Office privé garde un profil de relais fixe. |
| Commande coupée ou répétée | Le [contrôle de progression](../../tests/test_llm_stream_progress.py) tolère une sortie lente et les fragments d’outil. Un flux qui ne fournit plus que des battements pendant 60 s après le début de la sortie est interrompu. La [reprise](../../tests/e2e/chat_slice_resume.spec.js) conserve le travail validé. | Flux de test simulés. Le délai réseau garde la main si la connexion reste totalement silencieuse. Une commande dont l’issue est inconnue ne doit pas être rejouée. |
| Changement d’instance | La [restauration du projet](../../tests/test_work_new_project.py) vérifie une preuve du propriétaire. La machine choisie détermine les consignes et les outils du navigateur. | Si l’ancien dépôt privé a disparu et que la reprise ne contient pas de preuve, Bird refuse la restauration. |
| Traduction déclarée complète alors que des passages sont recopiés | Sur un exemple de 68 segments, 32 traductions puis 36 copies passaient auparavant malgré trois lots techniquement complets. [Contrôles des traductions](../../tests/test_translate_turn.py) sur les contradictions, les noms et les variantes selon le contexte. | Aucun contrôle automatique ne garantit la fidélité sémantique de toutes les langues. Les documents complexes nécessitent une relecture. |
| PDF trop long ou redessiné | Essai sur 34 pages. Le [contrôle](../../birds/web/pdf_verify.py) vérifie les positions des lignes. Le chat peut livrer une copie non signée d’un original signé compatible. | Contrôler les formulaires interactifs et la qualité de traduction en conditions réelles. |
| Perte de contenu Office | [PowerPoint](../../tests/test_birddeck_timeline_fit.py) conserve les huit diapositives du cas dense. [Excel](../../tests/test_excel_named_charts.py) vérifie les plages nommées et données des graphiques. [Word](../../tests/test_word_design.py) évite les titres isolés. | Réouverture et rendus LibreOffice sur les cas couverts. Il reste à comparer avec les applications Microsoft. |
| Budget ignoré ou confondu avec le nombre de messages | L’admission mensuelle exige un tarif et un solde vérifiables. Les [images](../../tests/test_monthly_images.py) partagent le solde d’un même tour. La [jauge](../../tests/e2e/monthly_badge.spec.js) possède sa propre cible à côté du menu. | Le [prototype de réservation concurrente](../../tests/test_cloud_reservations_sql.py) reste hors production. Deux requêtes indépendantes peuvent encore dépasser ensemble le solde. |

## Contrôles de page et erreurs JavaScript

Le résultat de l’outil et le résultat de la page sont deux événements distincts. Le [compte rendu du chat](../../tests/e2e/pagecheck_steps.spec.js) distingue l’affichage seul, les mesures manquantes, une erreur constatée et des parcours réussis. Une réponse vide ne produit plus de score. Une action commencée dont le résultat est perdu reste non vérifiée.

Si les deux largeurs manquent après expiration, [une seconde mesure](../../tests/test_pagecheck_recovery.py) peut avoir lieu dans le délai restant, sans images ni clics génériques. Bird garde les erreurs déjà observées. Une mesure absente ne déclenche pas à elle seule une réécriture. Une correction après le dernier rappel peut encore donner lieu à un contrôle de page supplémentaire dans le budget du tour.

Sur une autre VM temporaire, la page de test avec `white` utilisé comme variable provoque une `ReferenceError`. Après avoir corrigé manuellement la valeur en chaîne dans la fixture, Chromium confirme le rendu aux deux largeurs, zéro erreur et un parcours de deux clics réussi. Les [tests du relais](../../tests/test_preview_stdio.py) vérifient que le modèle reçoit le type et l’emplacement du défaut. La capacité du modèle à le réparer sans aide reste à évaluer.

## Ce qui a été exécuté

- **VM privée réelle.** Avec le gestionnaire de Bird et le profil de démarrage de l’Atelier, une VM temporaire a répondu en 12,1 s. Deux appels ont retrouvé la même machine. Une commande Python a relu le fichier écrit par la précédente. Chromium a ouvert un écran, confirmé une action et vérifié le changement du texte. Suppression vérifiée chez l’hébergeur. Identité fictive, registre en mémoire, aucun appel de modèle. Un premier essai sans le profil de relais a été refusé.
- **Environnement partagé.** Le contrôle de santé a confirmé le navigateur, l’isolation réseau et la séparation des sessions. Une ancienne ligne « prête » ne suffit pas pour autoriser une exécution. Le test de récupération utilise le vrai gestionnaire et un fournisseur simulé.
- **Coût de contexte.** Sur une première salutation isolée, avec le même tokenizer et le même format de chat, le contexte passe de 11 779 à 152 jetons. Les 23 outils sont retirés de ce cas. Une demande de rédaction précédée de « Salut » conserve ses outils. Mesure locale du contexte, sans mesure de prix ou de latence fournisseur.
- **Affichage.** Menu, jauge, clavier, tactile, déconnexion et solde épuisé vérifiés dans Chromium à 320, 360 et 1 280 px avec compte et flux simulés. Les contrôles portent sur les zones réellement cliquables.

## Audits à rendre systématiques

Ces contrôles sont des critères de livraison. Leur automatisation complète et le comparatif de marché restent ouverts.

| Priorité et actions | Audit à réaliser | Critère d’acceptation |
|---|---|---|
| P0 · 01, 09, 22 | Croiser offres, modèles, atelier automatique, imposé ou partagé, VM froide, disparue et refusée. Couper la connexion pendant une écriture, changer d’instance puis révoquer le droit. | Zéro commande répétée, zéro transfert privé non autorisé. Une révision et un seul reçu pour la commande confirmée. Un état indisponible visible en cas de refus. |
| P0 · 31–35 | Rejouer la création, l’import et deux retouches sur un dossier de bureau. Comparer les structures Office, le texte et les montants, puis les rendus page par page sous LibreOffice et Microsoft 365. Vérifier séparément les signatures. | Original intact. Une seule version finale éditable. Aucune page oubliée, aucun calcul cassé ni texte rogné. Toute perte non résolue doit bloquer l’annonce de réussite. |
| P0 · 11–20 | Vérifier les offres et tarifs à la frontière du mois et pendant deux demandes simultanées, dont une image et une reconnexion. Tester la panne de relevé et le changement d’offre. | Aucun nouveau départ sans solde vérifié, aucune double écriture, annulation et libération testées. Mesurer le coût modèle, VM et reprises compris. |
| P1 · 03–08, 36 | Lancer le ZIP dans un autre navigateur. Tester un formulaire en plusieurs étapes, le premier mouvement d’un jeu et un rechargement sur mobile et ordinateur. Injecter une feuille de style absente. | Le test doit échouer sur la version défectueuse, réussir après correction sur la même assertion et désigner la révision livrée. |
| P1 · 21–30 | Réduire les dépendances entre choix du modèle, autorisations, exécution et conservation des fichiers. Auditer les secrets destinés aux outils, le mode local et l’association d’un poste BirdCloud. | Un accès révoqué ne peut pas être restauré par une conversation, une URL ou une commande mise en attente. Aucun secret dans les journaux ou reprises. |
| P1 · 37–40 | Rejouer chaque dossier trois fois par agent, d’abord à modèle, délai, droits et budget identiques, puis avec la configuration recommandée de chaque produit. | Revue en aveugle. Publier les tâches réussies après deux corrections, les faux succès, le coût complet, les délais médian et p95 et les échecs. Aucune comparaison chiffrée avant ces essais. |

## Pratiques examinées dans les sources

- [Hermes Agent, périmètre d’une session](https://github.com/NousResearch/hermes-agent/blob/2e63d5f963722790b3531d1160a843eeac4901a0/tools/terminal_tool.py#L472-L520). Séparer le contexte d’exécution, l’identité et les règles de persistance. Vérifier la réutilisation et la destruction d’une VM indépendamment du modèle.
- [Qwen Code, progression du flux](https://github.com/QwenLM/qwen-code/blob/24aab3c1e4a10128cc2c969cbc6b65b74762a63f/packages/core/src/core/stream-guards.ts#L346-L367) et [reprise du texte](https://github.com/QwenLM/qwen-code/blob/24aab3c1e4a10128cc2c969cbc6b65b74762a63f/packages/core/src/core/llm-chat.ts#L5056-L5083). Mesurer l’attente du fournisseur en excluant le travail local. Reste à tester le raccord d’une réponse après 200 mots sans répéter un préfixe ou un appel d’outil.
- [Codex, permissions à la reprise](https://github.com/openai/codex/blob/92892fd465cc99adbcd66cc041e9d801e4af9fad/codex-rs/app-server/tests/suite/v2/thread_resume.rs#L2188-L2246) et [commande longue](https://github.com/openai/codex/blob/92892fd465cc99adbcd66cc041e9d801e4af9fad/codex-rs/core/tests/suite/unified_exec.rs#L1830-L1944). Vérifier que la reprise ne rétablit aucun droit supérieur et qu’un sondage vide ne crée pas une deuxième activité.

## Machines privées et reprise

Le test de disponibilité était insuffisant. Avec les registres désactivés, la VM pouvait se déclarer prête sans fournir le relais de Bird. Le chemin des outils refusait alors la machine. Le [correctif au démarrage](../../birds/workshop/relay_gate.py) sépare le relais du droit de télécharger des dépendances sur les trois versions de Runner reconnues. Les [tests du relais](../../tests/test_atelier_relay_gate.py) vérifient le refus des autres destinations et l’isolation du navigateur. Les VM déjà en activité conservent leur état jusqu’au prochain démarrage.

Deux séries ont utilisé des machines de test temporaires du fournisseur, sans requête d’inférence. Le Runner a écrit un fichier puis retrouvé son contenu après reconnexion. La VM sans registres, auparavant refusée, a été prête en 11,7 s avec une liste vide, un navigateur et le relais. Les machines de test ont été supprimées à la fin de chaque essai.

| Registres annoncés par la VM | Rendu du jeu | Actions effectivement vérifiées | Temps des actions |
|---|---|---|---|
| npm et PyPI | 360 et 1 280 px, aucune erreur JavaScript | Score initial, message de morsure à distance, passage en vue haute | 3 sur 3 en 37,73 s |
| Aucun | 360 et 1 280 px, aucune erreur JavaScript | Les mêmes trois effets observables | 3 sur 3 en 35,67 s |

La [scène de contrôle](../../tests/fixtures/game3d/index.html) est un exemple écrit pour ce test. Sa dépendance Three.js provient du moteur embarqué. Dans la VM, la référence classique du script était résolue par cet alias local. Le [test Chromium hors ligne](../../tests/e2e/game3d_offline.spec.js) rejoue séparément une vraie capture, la hausse du score, la caméra et la pause. Le [test ZIP](../../tests/e2e/canvas_three_zip.spec.js) fait passer un autre projet par le chat simulé et ouvre les octets exportés sans accès extérieur. Ces contrôles ne prouvent pas qu’un modèle générera du premier coup un jeu correct.

Les [actions WebGL](../../birds/canvas/acceptance.py) sont réparties sur trois requêtes au maximum dans le temps restant. Après un délai dépassé sans accusé clair, le résultat reste indéterminé. Un tour suivant peut retrouver le projet et les fichiers enregistrés même si la synthèse a échoué. Les résultats d’un contrôle antérieur restent associés à la version testée.

### Coût du contexte

Sur 13 écritures et 14 générations simulées, avec le gabarit complet, les entrées cumulées estimées passent de 352 384 à 144 807 jetons, soit −58,9 %. Le maximum sur une génération passe de 47 902 à 13 818. Les fichiers finaux sont identiques. La [compression anticipée](../../tests/test_work_qwen.py) garde les chemins et diagnostics utiles, sans réinjecter un marqueur comme contenu. L’essai utilise un modèle simulé. Il reste à comparer les relevés des fournisseurs sur une même mission avant et après correction.

### Corrections de documents importés

- [PDF](../../tests/test_pdf_translation.py). Un recadrage et une rotation à 90, 180 ou 270 degrés sont préservés pour les objets pris en charge. La copie est retenue si un élément graphique masque le texte modifié. Le chat ne modifie jamais un original signé.
- [PowerPoint](../../tests/test_pptx_translation_tables.py). Dans LibreOffice, une traduction faisait descendre six cellules de 15,05 points. L’ajustement du seul en-tête rétablit leurs positions. Il est réservé aux cellules horizontales à paragraphe simple avec métriques connues. Un risque de débordement restant est signalé, sans supprimer la fin du texte.
- [Régression](../../tests/data/bird_benchmark.tsv). 409 scénarios et 923 variantes ont réussi hors ligne. Les tests de VM, la relecture documentaire et le calcul des prix font l’objet de vérifications distinctes. Aucun classement comparatif ne découle de ces résultats.

### Éditeur et réglages de projet

- **PowerPoint**. Le [test de sélection](../../tests/e2e/native_layers.spec.js) échouait car le clic plaçait le fond au-dessus du titre. Dans Chromium, le titre et la photo restent accessibles à 360 et 1 366 px. Après enregistrement, la relecture du fichier retrouve le fond, le titre retouché, la photo et les notes dans l’ordre prévu.
- **Création**. Vingt thèmes, trois compositions de couverture en plus du choix automatique et seize types de graphiques natifs sont disponibles. Sur 100 diapositives exportées et rendues dans LibreOffice, le contrôle retrouve le texte et les cellules, sans débordement signalé. Les 967 objets sont conservés à la réouverture. Le thème Nuit garde les graduations sur le fond sombre quand un tableau de données est présent.
- **Retouche**. Le [sélecteur natif](../../tests/e2e/native_themes.spec.js) propose les palettes claires sur les présentations Bird reconnues. Les 342 passages entre palettes claires sont reconnus sur le jeu de quatre pages. Dix-neuf conversions ont aussi été rendues dans LibreOffice. Les changements entre Nuit et une palette claire et la recoloration automatique de modèles tiers restent exclus. À vérifier dans PowerPoint Windows.
- **Bureautique**. Un [montant corrigé](../../tests/test_excel_to_presentation.py) passe de 30 à 75 dans Excel et dans un tableau PowerPoint. Un nouveau graphique reçoit les données dans un classeur incorporé indépendant. Les pièces et les notes d’origine sont conservées. Les actions sont pilotées par un test. Le modèle distant et la mise à jour automatique entre fichiers ne sont pas couverts.
- **PDF signé**. Une traduction anglaise préexistante a été injectée dans le parcours du chat pour contrôler la mise en page de 34 pages. La copie distincte et non signée conserve les deux colonnes et passe les contrôles de placement. Ce test ne mesure pas la qualité linguistique du modèle.
- **Atelier privé**. Les [réglages](../../tests/test_session_environment.py) comprennent Web, gestionnaires de paquets, ports locaux, variables et secrets HTTP liés à une URL. Les clés HTTP restent côté serveur. Les processus déjà lancés conservent leurs variables. Les ports ne sont pas publics. SSH et Internet sans restriction dans le terminal restent à étudier dans un environnement isolé.
- **Consommation**. Le [test avec PostgreSQL](../../tests/test_monthly_chat_image_sql.py) débite une seule fois les jetons et l’image, même après relecture du reçu. Le message suivant est refusé à épuisement du solde. Prochaine vérification sur deux tâches lancées ensemble.
