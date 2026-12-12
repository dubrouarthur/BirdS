# Bird · Feuille de route du 12 décembre 2026

Les éléments de la colonne « État observé » sont dans le dépôt ou ont fait l’objet de la mesure indiquée. La colonne de droite précise le prochain résultat à démontrer. Un essai avec un fournisseur simulé ne valide pas ses accès de production.

## Priorité immédiate

| Chantier | État observé | Prochain résultat à démontrer |
|---|---|---|
| Disponibilité du chat | Bird 35B Fast est en pause après les essais. Lorsqu’aucun modèle hébergé n’est disponible, le chat garde le brouillon et propose « Vérifier ». [Preuves de reprise](reprise-chat-2026-12-12.md). | Vérifier le retour du service lors du prochain essai réel et mesurer le délai de détection. Définir les plages d’ouverture du service. |
| Capacité des Ateliers | 30 places partagées à la demande, deux par compte. Admission concurrente vérifiée sur PostgreSQL local. | Mesurer sur Railway le démarrage, le taux de succès et le coût pour 1, 5, 15 puis 30 comptes. Contrôler le rangement dans les deux services. |
| Attente et erreurs 429 | Le relais de l’Atelier distingue la saturation du modèle et les quotas par minute, heure ou jour. Le panneau Session explique les deux plafonds de machines lorsqu’un projet passe à l’agent classique. | Répartir les tours entre comptes et éviter qu’une longue série d’appels d’un projet monopolise le modèle. Montrer quand une attente est réelle et quand il faut réessayer. |
| Performance du modèle | Les mesures séparent le démarrage, l’attente, la lecture du contexte et la génération. La répétition à chaud réduit fortement le temps sur un des essais Office. | Comparer les temps médians et les 5 % de requêtes les plus lentes à qualité constante. Garder la fenêtre de 160 000 jetons pendant les essais, varier le nombre de clients et la part de contexte réutilisée. |
| Agent et Qwen Code | Le CLI 0.29.9 décide de la fin d’un tour. Le contrôle de fin et la reprise de plan s’inspirent de la préversion 1.0. Les comptes connectés, gratuits compris, sont éligibles au code et aux premières créations Word et PowerPoint autonomes. | Sur compte standard, obtenir une preuve de bout en bout avec le vrai chat, une VM neuve, la bonne branche Git, deux versions, une question et une reprise après fermeture. Vérifier les demandes mixtes avant d’étendre le routage. |
| Tâches longues | La reprise retrouve certains résultats et préserve une question en attente. Un reçu ne maintient pas à lui seul un processus en vie. | Continuer le travail après fermeture du navigateur et redémarrage du serveur, reprendre sans dupliquer une commande, permettre l’annulation depuis une autre session. |
| Word et PowerPoint | Production par script natif et aperçu du fichier livré. Après la fin décidée par Qwen Code, Bird vérifie chaque fichier attendu et indique les livraisons partielles. Un essai avec le vrai modèle a produit un graphique modifiable, une note et un tableau cohérent. Des répétitions de titres subsistaient. | Tester dix briefs variés et leurs corrections, dont la tour Eiffel. Contrôler les sources, les chiffres, les photos, le contraste, les chevauchements et les conclusions utiles. Distinguer une version simplifiée. |
| Éditeur et PDF | L’éditeur Word et PowerPoint s’appuie sur le rendu natif de la version sélectionnée. Les fichiers joints et les révisions suivent encore des circuits spécialisés. | Refaire le scénario CSRD sur ordinateur et téléphone. Comparer aperçu, fichier téléchargé et version rouverte, modifier une seule page, annuler, vérifier que les autres restent intactes. Préserver le PDF lors des corrections. |
| Excel et données | La grille reconnaît les fichiers XLS et XLSX pris en charge. Les anciens formats peuvent nécessiter une copie des valeurs. | Rejouer le cas des loyers avec cellules vides, dates et formules. Ouvrir automatiquement le tableur, distinguer les valeurs absentes, recalculer puis contrôler le classeur exporté et son graphique dans PowerPoint. |
| Code et Git | L’Atelier peut produire et relier HTML, CSS et JavaScript. Le contrôle Chromium détecte des liens manquants, erreurs et débordements. | Rejouer le site des châteaux de la Loire, intégrer de vraies images créditées, comparer aperçu et ZIP hors ligne, vérifier les interactions à 360 et 1 440 px et deux reprises Git. |

## Expérience et usages

| Chantier | État observé | Prochain résultat à démontrer |
|---|---|---|
| Réseau et recherche | Le terminal est isolé. Des outils de Bird recherchent et lisent des sources publiques selon les droits accordés. | Expliciter ces deux accès dans Session. Proposer des autorisations par projet et par domaine avec révocation. Distinguer page non vérifiée, accès refusé et image sans licence. |
| Chat et mobile | Séparation des pièces jointes entre conversations et reprise après refus vérifiées sur Chromium avec des tailles d’écran de téléphone et d’ordinateur. | Vérifier sur appareils physiques la barre du navigateur, le clavier, la rotation et les grandes polices. Garder le fil défilable et les actions accessibles à une main. |
| Studio et connecteurs | Le catalogue contient 60 entrées dans 12 catégories. Les outils sont repérables par usage, avec des logos et un accès depuis les menus. | Vérifier les services les plus demandés avec un vrai compte autorisé, de la connexion à la révocation. Afficher droits effectifs, dernière vérification et indication claire des accès à renouveler. Simplifier la création d’un agent Studio. |
| Bird Image | Création et retouche partagent le plafond d’une image quotidienne hors administration. L’insertion dans Office dispose de contrôles dédiés. | Enchaîner import, retouche, traduction et insertion. Vérifier la conservation de l’original, la bonne image au tour suivant et l’absence de double débit en cas de coupure. |
| Bird Academy | Les huit parcours enseignent l’IA générale. Progression invitée ou liée au compte du chat, certificat par parcours et certificat d’ensemble après les huit réussites. | Tester la synchronisation entre appareils, le scan des QR imprimés et les liens anciens. Ajouter des exercices adaptés aux métiers avec correction expliquée. |
| Academy pour les entreprises | Le créateur peut composer un parcours sans compte et le partager par lien. Les contacts et configurations relèvent de l’administration. | Vérifier le parcours complet avec logo et certificat personnalisé, expiration et révocation du lien, contrôle de la marque, accès invité et confidentialité du contact. |
| À propos et communication | Page bilingue, illustrations en laine et contact. [Post LinkedIn](../marketing/linkedin/bird-academy.md) et [illustration](../marketing/linkedin/bird-academy.png) préparés. | Tester la réception du formulaire avec un contact autorisé. Intégrer le film publicitaire original quand le fichier source est disponible et contrôler le chargement à la demande sur mobile. |

## Capacité et attente

Le réglage Vercel visé est `BIRD_ATELIER_FLEET_CAP=30`, `BIRD_ATELIER_CAP=2`, `BIRD_ATELIER_POOL=0` et `BIRD_ATELIER_IDLE_MIN=15`. Le [plafond Railway Hobby](https://docs.railway.com/sandboxes#sandboxes-per-environment) est de 50 par environnement. La facturation dépend des ressources consommées. Une machine active ou en préparation occupe une place. Un même compte qui utilise deux projets peut en occuper deux. L’Atelier documentaire dispose de son propre projet.

| Essai contrôlé | Résultat et limite |
|---|---|
| [Réservations simultanées](../../tests/test_workshop_fleet.py) | 30 comptes, 30 adresses et identifiants d’accès distincts. Aucune création supplémentaire pour la demande suivante. Une seule des huit demandes concurrentes obtient la place libérée. Deux projets acceptés sur huit pour un même compte. Tests en mémoire et sur PostgreSQL local avec les migrations 22 et 23, réserve de zéro puis deux machines. Fournisseur simulé. |
| [Démarrage lent](../../tests/test_workshop.py) | Sur 12 secondes simulées après lancement du programme isolé, 4 appels de statut Railway au lieu de 13. Les 13 contrôles du programme sont conservés. Une confirmation tardive exige un nouveau contrôle de la machine. |
| [Relais saturé](../../tests/test_engine_relay.py) | Une génération bloquée, 29 clients supplémentaires jusqu’à 90 secondes simulées. Les clients sont rejoués individuellement contre la place occupée, avec des délais pseudo-aléatoires de graine 3026. Par rapport à `b8af8e7`, 5 307 échanges avec les compteurs deviennent 1 181 et 13 253 commandes d’écriture deviennent 203. Les 29 demandes finissent toujours en refus. Cette mesure évalue la charge du stockage. |

Le relais garde une génération simultanée par défaut. La disponibilité d’une machine ne garantit donc pas un démarrage immédiat de la génération. La limite du relais ne doit être relevée qu’après mesure du débit du serveur avec le chat ordinaire en parallèle. Le retour au plafond initial de deux machines passe par la variable de flotte et un redéploiement. Il ne faut pas interrompre les tâches en cours pour libérer des places.

## Quatre améliorations proposées à partir des incidents

1. **Rendre l’attente compréhensible.** Afficher la phase en cours, la durée et les actions réellement possibles. Conserver la demande en cas de refus et vérifier la reprise avant d’offrir une relance.
2. **Montrer ce qui a changé dans un fichier.** Comparer la version choisie et la version livrée dans le même éditeur. Marquer les pages, cellules ou diapositives modifiées, et restaurer en un clic.
3. **Contrôler la qualité à chaque publication.** Rejouer un jeu de demandes fixes avec résultats attendus, dont des conversations à plusieurs tours. Vérifier les fichiers ouverts, l’état de Git, la continuité après coupure et les affirmations de réussite.
4. **Suivre le coût par travail terminé.** Mesurer sans contenu privé les délais, refus, reprises, machines orphelines et minutes facturées par livrable valide. Prévenir avant saturation, puis attribuer les places aux comptes qui attendent le plus longtemps.

### Éléments de preuve

[Contrôle de fin et essais Hugging Face](qwen-completion-2026-12-12.md) · [Architecture et inférence](audit-architecture-inference-2026-12-12.md) · [Documents natifs](native-office-2026-12-12.md) · [Projets web](atelier-web-2026-12-12.md) · [Reprise du plan](atelier-plan-2026-12-12.md)
