# Évaluation de Bird

Le [suivi des itérations](https://github.com/dubrouarthur/Bird-Harness/blob/main/bench/campaign/README.md) sépare les résultats de chaque candidat, les diagnostics Git et la version distribuée. Les tests locaux ne donnent aucun rang officiel.

| Mesure locale | Référence | Essai 20 | Essai 21 | Essai 22 |
|---|---:|---:|---:|---:|
| PowerPoint natif | 8/12 | 7/12 | 5/12 | 8/12 |
| Word natif | 6/12 | 6/12 | 7/12 | 6/12 |
| Export PDF avec contrôles élémentaires | 24/24 | 24/24 | 22/24 | 24/24 |

La série Office reprend les mêmes huit demandes et trois essais chacune. Le contrôle automatique de structure et la conversion PDF sont distincts de la qualité graphique. Le barème historique est conservé pendant sa réévaluation. La comparaison principale du code porte sur 18 tâches de terminal, un essai par tâche. Les cas avec vérificateur interrompu restent identifiés dans le suivi.

## Changements retenus séparément

* Le planificateur tient compte du délai déclaré par le terminal pour une commande sans délai explicite. Le terminal réserve 70 secondes au lieu de 310, marge comprise. Les exécuteurs sans durée déclarée gardent leur réservation. Quatre reproductions à horloge contrôlée passent désormais, contre aucune auparavant.
* Dans le terminal, une application appelante peut fournir un contrat de livraison Git. La vérification compare les fichiers réellement commités, sans toucher à la branche ni à l’index. Sur 17 scénarios, 17 décisions correctes avec contrat fourni et 15 sans contrat. Le texte libre ne crée pas de contrat.
* Dans le chat, une actualisation sans changement d’état garde le focus sur le bouton de reprise. Le sélecteur de modèle et la récupération après coupure sont contrôlés par des tests de navigateur avec services simulés.

Les changements expérimentaux de consignes, de répétition et de génération longue ne font pas partie de cette sélection. L’édition autonome et le site partagent la boucle de travail des projets de code. Leurs outils et leurs conditions d’exécution diffèrent.

### Retour d’édition, itération 26

Le terminal et le canevas web calculent les numéros de ligne après toutes les modifications du lot. Les suppressions indiquent la ligne d’origine. Un aperçu long est explicitement tronqué. Le terminal accepte le numéro d’origine pour lever une ambiguïté. La publication ne modifie ni la détection des demandes Git ni les limites de génération.

Sur six exemples d’édition du terminal, les six contenus finaux sont corrects avant et après. Les repères attendus passent de 2/6 à 6/6. Lors des deux refus, le texte voisin est reproduit dans deux cas avant et aucun après. Ces contrôles ne mesurent pas la résolution de tâches par le modèle. Voir les [preuves de l’édition autonome](https://github.com/dubrouarthur/Bird-Harness/tree/main/bench/campaign/edits) et l’[audit indépendant du score documentaire](https://github.com/dubrouarthur/Bird-Harness/tree/main/bench/quality/audit).

### Exécutions supervisées, itération 27

Le superviseur externe distingue une observation nouvelle d’une opération seulement proposée. Une nouvelle version effectivement écrite peut réarmer l’avertissement deux fois. Les protections contre les boucles, les refus et les plafonds de commande restent actifs. L’activation exige le profil externe, sans incidence sur le profil du chat ordinaire.

Trois tentatives sur chacune des quatre mêmes tâches de Terminal-Bench 2.1, avec Qwen4‑35B‑A3B en effort élevé.

| Mesure locale | 26 | 27 |
|---|---:|---:|
| Annulation de tâches asynchrones | 3/3 | 2/3 |
| Planning sous contraintes | 3/3 | 3/3 |
| SPARQL | 1/3 | 2/3 |
| SQLite | 2/3 | 3/3 |
| Total | 9/12 | 10/12 |
| Coût total observé en USD | 0,14005 | 0,10283 |
| Durée moyenne en secondes | 201,6 | 155,9 |
| Appels au modèle | 301 | 291 |

Le premier passage corrigé donne 2/4 puis 3/4. Le vérificateur hors ligne avait omis la copie d’un fichier de test avant l’évaluation de l’annulation asynchrone. Les 24 répertoires figés ont été vérifiés à nouveau. L’écart total est d’une réussite, avec un recul sur les tâches asynchrones. Le panel couvre quatre tâches déjà vues sur les 195 du protocole complet. [Essais individuels, graphique et limites](https://github.com/dubrouarthur/Bird-Harness/blob/main/bench/campaign/repetitions.md).

Contrôle de la version 26 en production avec le compte de recette Premium et un fichier Python synthétique. Le chat a utilisé l’outil d’édition, créé une version et modifié uniquement la deuxième de deux occurrences identiques. La comparaison après réouverture est exacte. Le flux ne confirme pas l’affichage des numéros bruts. Projet de test retiré et session fermée.

## Série 28 · Ciblage des modifications et bilan des tests

| Contrôle du moteur | Version 27 | Version 28 |
|---|---:|---:|
| Édition de texte répété sur la bonne ligne ou refus justifié | 12/30 | 30/30 |
| Interprétation du bilan de pytest, unittest et Node après un échec | 9/18 | 18/18 |
| Décisions correctes | 21/48 | 48/48 |

Ces contrôles synthétiques reproduisent deux défauts connus. Ils vérifient que Bird refuse d’écrire ailleurs si la cible est ambiguë et garde un contrôle ouvert si tous les tests sont ignorés ou si le bilan signale un échec malgré un code de sortie nul. Les 48 cas ne constituent pas des tâches indépendantes. [Graphe, code de mesure et deux CSV](https://github.com/dubrouarthur/Bird-Harness/blob/9a1083ef956e91f8cf8302f0619fcd94ed3da462/bench/campaign/guards/README.md).

Aucune inférence ni dépense HF supplémentaire dans cette série. La dernière mesure avec Qwen reste celle de la version 27 sur quatre tâches, avec 10 réussites sur 12 essais. Aucun nouveau résultat sur le modèle ni rang officiel. La présélection communautaire complète de 411 essais, estimée à 35 USD, dépasse le budget de la campagne.

## Série 29 · Vérifications dans l’Atelier et le moteur commun

Le moteur interprète les bilans de Jest, Vitest et Cargo. Dans l’Atelier, l’analyse porte sur la fin du texte avant la réduction de l’aperçu à une seule ligne. Seule la catégorie du problème sert à préparer le message. Un succès dans un autre dossier ou une commande déjà en vol ne peut pas effacer l’alerte.

| Panel fixe pour les deux versions | Version 28 | Version 29 |
|---|---:|---:|
| Moteur commun, 48 cas antérieurs | 48/48 | 48/48 |
| Moteur commun, 8 bilans Jest et Vitest enregistrés | 6/8 | 8/8 |
| Moteur commun, 10 bilans construits dont Cargo | 2/10 | 10/10 |
| Total du moteur commun | 56/66 | 66/66 |
| Adaptateur Atelier, simulations séparées | 12/36 | 36/36 |

[Graphique, sorties et protocole des contrôles communs](https://github.com/dubrouarthur/Bird-Harness/blob/b7dc6d59511a523ce47bfea648b75be8d07668b6/bench/campaign/guards/runners.md). Les contrôles Atelier combinent trois outils avec deux langues, deux longueurs de sortie et trois suites possibles après un résultat non concluant. Les 12 cas de reprise valide réussissaient déjà. Les 24 autres pouvaient annoncer à tort la réussite. Le test vérifie aussi l’absence de contenu privé dans les événements à transmettre au client.

Pour rejouer les 36 cas, utiliser le même fichier de test de la série 29 dans chaque copie, puis lancer `python -m pytest -q tests/test_atelier_turn.py -k test_atelier_zero_exit_needs`. La machine et les résultats des commandes sont simulés. Le traitement des événements est celui de l’application. Les quatre contrôles supplémentaires de concurrence et de changement de version sont exclus de ce tableau.

Aucune dépense HF dans cette série. Ces mesures portent sur les décisions du harnais. Le dernier essai du modèle reste celui de la série 27. Aucun classement officiel ne peut être déduit de ces résultats.

## Série 30 · Garder une dernière vérification après les inspections

Lorsqu’une révision enregistrée reste sans test après huit inspections, le moteur commun peut encore traiter une première demande explicite de test reconnue, dans les limites existantes. Il signale les longues séries de lectures et donne la priorité aux échecs de tests à résoudre. Le mode autonome tient aussi compte de la demande de commit après une correction vérifiée et évite de produire du bytecode Python périmé lors de réécritures rapides.

| Mesure locale | 29 | 30 |
|---|---:|---:|
| Contrôles précédents du moteur commun | 66/66 | 66/66 |
| Scénarios Git et Python du mode autonome | 8/34 | 34/34 |
| Commits demandés et réalisés | 4/24 | 24/24 |
| Commits réalisés malgré une interdiction | 0/8 | 0/8 |
| Tours simulés sur le panel Git | 236 | 260 |

[Graphique, données par cas et reproduction](https://github.com/dubrouarthur/Bird-Harness/blob/0169d01e44efd7fae1d9b83aaad2c7166b2e74e6/bench/campaign/delivery/README.md). Les commandes Git et Python sont réelles sur un petit projet local. Le modèle suit un script. Le harnais ne crée aucun commit de lui-même. La hausse de 10,2 % des tours simulés ne mesure ni les jetons ni le coût réel de Qwen.

L’adaptateur web utilise son propre historique de projet. Ses sept contrôles séparés passent avec un vrai dépôt Git local et un exécuteur simulé. Ils vérifient la dernière exécution et son refus sans écriture, avec demande de confirmation, quota atteint, politique personnalisée, vérifications finales désactivées ou version déjà testée. Pour les rejouer, utiliser `python -m pytest -q tests/test_web_final_suite.py`.

Aucune dépense HF dans cette série. La dernière mesure locale sur Qwen4‑35B‑A3B reste celle de la série 27 avec 10 réussites sur 12 contre 9 sur 12 en série 26. Le panel communautaire de 411 essais est estimé à environ 35 USD, au-delà du plafond de la campagne. Aucun rang officiel.

## Série 31 · Vérifier la révision livrée et le bon dossier

Le moteur commun suit les tests lancés après un changement de dossier simple, même si une autre commande réussit ensuite. Il distingue les projets voisins et reconnaît les alias relatifs simples dans le paramètre de répertoire. Il ne rejoue jamais une chaîne shell commençant par `cd`. Le mode autonome contrôle aussi la révision au retour du modèle et empêche qu’un test qui a modifié les fichiers se relance tout seul.

| Mesure locale | 30 | 31 |
|---|---:|---:|
| Chat web, verdicts corrects en français et anglais | 4/24 | 24/24 |
| Mode autonome, verdicts corrects | 36/66 | 66/66 |
| Mode autonome, verdicts et exécutions corrects | 21/66 | 66/66 |
| Annonces de réussite indues sur 45 cas non résolus | 30 | 0 |
| Résultats valides acceptés | 21/21 | 21/21 |
| Exécutions des suites de tests | 117 | 96 |
| Appels au processus isolé, lectures comprises | 237 | 240 |
| Tours simulés sur le panel autonome | 258 | 258 |
| Contrôles précédents du moteur et de la livraison Git | 100/100 | 100/100 |

[Graphique, CSV et protocole autonome](https://github.com/dubrouarthur/Bird-Harness/blob/1aacc14db3fcf887f36c00153e7348dd7923dd7a/bench/campaign/scope/README.md). Les 22 scripts sont rejoués avec pytest, unittest et Node.js dans des répertoires temporaires. Le gain de 21 exécutions de tests s’accompagne de 24 lectures finales supplémentaires. Le contrôle de révision repose sur les métadonnées suivies par le processus.

Le test du chat est séparé. Pour le reproduire, utiliser le fichier de cette révision dans les deux copies et lancer `python -m pytest -q tests/test_web_scoped_checks.py`. Six cas avec deux outils et deux langues sollicitent la boucle réelle, Git et le traitement de la réponse finale. Le modèle et les réponses du Runner sont simulés. Les quatre cas de correction valide restent au vert. Les vingt autres imposent de signaler la vérification manquante.

Aucune dépense HF dans cette série. Ces mesures ciblent des erreurs connues. Le dernier essai local Qwen4‑35B‑A3B reste celui de la série 27 avec 10/12 contre 9/12 en série 26. Aucun rang sur Harness Hub. Les 411 essais communautaires estimés à 35 USD dépassent le budget autorisé.

## Série 32 · Mesure expérimentale, sans changement du moteur distribué

Bird reste sur le moteur de la série 31. Le candidat expérimental 32 obtient **17/18** en local sous Qwen4‑35B‑A3B avec effort élevé, pour 0,23658 USD d’inférence. Les deux nouvelles tâches de journaux apportent 6/6. Leur ajout est séparé du suivi des quatre tâches communes.

| Quatre mêmes tâches de Terminal-Bench 2.1, trois tentatives chacune | 27 | 32 |
|---|---:|---:|
| Essais réussis | 10/12 | 11/12 |
| Coût total en USD | 0,10283 | 0,21588 |
| Appels au modèle | 291 | 576 |
| Secondes par tentative | 155,9 | 265,9 |
| Indice relatif 70 % résolution et 30 % coût, sur ces deux versions | 93,64 | 84,29 |

Le gain vient de SPARQL. L’annulation de tâches asynchrones concentre 272 appels sur 576 et reste en échec une fois sur trois. Cet échec est compté après la limite de 900 secondes. Les conditions locales diffèrent du classement officiel, auquel Bird n’a pas de rang. Le coût augmente, l’indice baisse. Le candidat est retenu pour analyse et reste hors production.

[Graphique, mesures par tentative et limites](https://github.com/dubrouarthur/Bird-Harness/blob/c801abcd5f756702fcfc1cd450194ae34cad1072/bench/campaign/six_tasks/README.md) · [Plan de doublement jusqu’à 195 tâches](https://github.com/dubrouarthur/Bird-Harness/blob/c801abcd5f756702fcfc1cd450194ae34cad1072/bench/campaign/doubling.md). Trois essais par tâche, soit 585 pour Qwen, avant toute comparaison complète. Le prochain palier de 12 tâches et 36 essais conserve les six premières. Le lot communautaire officiel de 411 essais sur trois autres modèles dépasse le budget de la campagne.

### Correctif 32p en cours de validation, non déployé

Lorsqu’une sélection de pytest omet des tests précédemment en échec, le code de sortie peut rester à zéro. Bird distingue maintenant cette omission d’un échec actuel. Le rappel reste ouvert après un autre test ciblé et après un succès dans un autre sous-projet. Une exécution complète, concluante et de même périmètre peut lever l’avis. Une sortie silencieuse peut masquer entièrement le premier avertissement.

| Mesure locale | Série 31 | Correctif 32p |
|---|---:|---:|
| Décisions sur 40 commandes réelles de pytest combinées en 36 scénarios | 8/36 | 36/36 |
| Atelier, scénarios avec exécuteur simulé | 16/68 | 68/68 |
| Anciennes vérifications du moteur, de Git et des suites | 166/166 | 166/166 |
| Commandes dans 160 séquences simulées par interface | 297 | 297 |

Dans ces 160 séquences sans les options de cache, les résultats du client autonome restent identiques. L’Atelier corrige 18 affirmations de réussite injustifiées sans autre changement de verdict. Sur cinq autres rapports de tests réels, la révision expérimentale 32 confondait deux lignes imprimées par un test avec le message de pytest. La révision 32p lève ces deux fausses alertes. Voir les [contrôles et les données de sélection](https://github.com/dubrouarthur/Bird-Harness/blob/c801abcd5f756702fcfc1cd450194ae34cad1072/bench/campaign/six_tasks/selection/README.md).

Ces contrôles ne mesurent pas la qualité du modèle. La série 32p n’a pas fait l’objet d’un essai Qwen en production.

### Après un test réussi, relire les changements Git

La version 31 redemandait parfois de vérifier un fichier après une simple lecture. La correction conserve le résultat de pytest après une suite lancée à la racine, sur la même révision, suivie de lectures reconnues comme `git status` et `git diff --stat`. Un nouveau changement, une sélection explicite, un bilan ambigu ou un test ignoré ne permettent pas cette dispense. Les contrôles finaux de la révision et les autorisations restent en place.

| Contrôles locaux avec réponses prédéfinies | Avant | Après |
|---|---:|---:|
| Rappels inutiles dans quatre cas positifs du terminal | 4 | 0 |
| Tours du terminal sur 22 cas avec Git et pytest réels | 118 | 114 |
| Commandes dans le terminal | 51 | 51 |
| Cas conformes du chat avec exécuteur simulé | 12/18 | 18/18 |
| Tours du chat | 90 | 84 |
| Commandes simulées du chat | 36 | 36 |

Les 18 contre-exemples du terminal sont inchangés. Le [protocole et les observations](https://github.com/dubrouarthur/Bird-Harness/tree/b98380cef82c80844dd3aa7a0d8fd1af3ee3eb8e/bench/campaign/git-review) portent sur le comportement du harnais. Cette correction isolée ne reprend pas les candidats expérimentaux 32 et 33.

### Itération 33 · douze tâches et trois essais chacune

**Sur 12 tâches et trois essais chacune, le candidat Bird 33 réussit 24/36 en local.** Sur les six tâches communes, le résultat passe de 17/18 à 15/18. Le coût par essai évolue de -15,0 %, le nombre d’appels de -41,0 % et la durée moyenne de -20,8 %. Les six tâches ajoutées obtiennent 9/18. Bird n’a pas de rang officiel.

Le candidat 33 reste hors production car il résout moins d’essais sur les six tâches communes. La version distribuée reprend la série 31 avec un [correctif Git indépendant](https://github.com/dubrouarthur/Bird-Harness/blob/4844e1034f24e02dd191d15e114f46e48d530a36/bench/campaign/git-review/README.md). Ce correctif n’entre pas dans les mesures du candidat 33.

| Mesure locale | 32 · communes | 33 · communes | 33 · ajouts | 33 · total |
|---|---:|---:|---:|---:|
| Essais réussis | 17/18 | 15/18 | 9/18 | 24/36 |
| Tâches réussies trois fois | 5 | 4 | 2 | 6 |
| Tâches réussies au moins une fois | 6 | 6 | 4 | 10 |
| USD au total | 0,23658 | 0,20111 | 0,57675 | 0,77786 |
| USD par essai | 0,01314 | 0,01117 | 0,03204 | 0,02161 |
| USD par réussite | 0,01392 | 0,01341 | 0,06408 | 0,03241 |
| Appels au modèle | 615 | 363 | 760 | 1 123 |
| Jetons en entrée | 7 652 528 | 3 190 680 | 9 770 128 | 12 960 808 |
| Jetons en sortie | 527 502 | 539 073 | 1 557 239 | 2 096 312 |
| Secondes par essai | 191,5 | 151,7 | 396,3 | 274,0 |
| Délais atteints | 1 | 0 | 0 | 0 |
| Arrêts pour budget | 0 | 1 | 4 | 5 |
| Indice local 70/30 | 95,50 | 91,76 | — | — |

**Fichiers à l’arrêt.** Le vérificateur de fichiers accepte 25/36 instantanés. La note principale conserve 24/36 réussites selon la règle locale fixée avant le test. Les arrêts pour budget ou délai comptent comme des échecs, y compris lorsque les fichiers passent. Cas concernés par cet écart — `sqlite-db-truncate` (essai 2). Le champ `frozen_verdict` du [relevé par tentative](https://github.com/dubrouarthur/Bird-Harness/blob/4844e1034f24e02dd191d15e114f46e48d530a36/bench/campaign/twelve/proposals.csv) permet de refaire le calcul.

Sur un scénario contrôlé, après modification du fichier, le moteur pouvait rejouer à 60 secondes un test demandé avec un délai de 3 ou de 150 secondes. Le candidat signale le contrôle à reprendre et garde son statut ouvert. L’agent peut demander explicitement un nouveau contrôle. Le moteur ne confond plus une relance au délai par défaut avec la demande initiale.

| [Contrôle des délais](https://github.com/dubrouarthur/Bird-Harness/blob/4844e1034f24e02dd191d15e114f46e48d530a36/bench/campaign/twelve/deadline_probe.py) | [Version distribuée 31](https://github.com/dubrouarthur/Bird-Harness/blob/4844e1034f24e02dd191d15e114f46e48d530a36/bench/campaign/twelve/deadlines31.csv) | [Candidat 33](https://github.com/dubrouarthur/Bird-Harness/blob/4844e1034f24e02dd191d15e114f46e48d530a36/bench/campaign/twelve/deadlines33.csv) |
|---|---:|---:|
| Décisions conformes | 16/32 | 32/32 |
| Commandes réellement exécutées | 64 | 56 |
| Tours de modèle simulés | 128 | 144 |
| Vérifications encore ouvertes à la remise | 0 | 8 |

Ces 32 scénarios fixent la réussite ou l’échec du premier test, le dossier, le délai et la réponse après rappel. Les huit contrôles ouverts correspondent à des réponses simulées sans revalidation explicite. Les fichiers et les processus Python sont réels. Aucune attente artificielle de 150 secondes ni inférence n’est nécessaire. Le changement évite huit relances et coûte seize tours simulés. Le [contrôle des sélections pytest](https://github.com/dubrouarthur/Bird-Harness/blob/4844e1034f24e02dd191d15e114f46e48d530a36/bench/campaign/six_tasks/selection/README.md) passe également de 8 à 36 décisions correctes sur 36 entre 31 et 33.

Les conditions de mesure sont locales. Le temps par tentative exclut la préparation de la sandbox. Le coût provient du routeur Hugging Face. Le proxy du classement utilise d’autres tarifs. Les 75 autres tâches de Terminal-Bench et les 108 tâches de DeepSWE restent à couvrir. Le panel de 24 prévoit 72 nouvelles tentatives et comporte douze tâches DeepSWE dont les environnements restent à valider.

[Résultats et protocole](https://github.com/dubrouarthur/Bird-Harness/blob/4844e1034f24e02dd191d15e114f46e48d530a36/bench/campaign/twelve/README.md) · [Courbes par benchmark](https://github.com/dubrouarthur/Bird-Harness/blob/4844e1034f24e02dd191d15e114f46e48d530a36/bench/campaign/trends/README.md) · [Graphique](https://github.com/dubrouarthur/Bird-Harness/blob/4844e1034f24e02dd191d15e114f46e48d530a36/bench/campaign/twelve/progress.svg) · [36 tentatives](https://github.com/dubrouarthur/Bird-Harness/blob/4844e1034f24e02dd191d15e114f46e48d530a36/bench/campaign/twelve/trials.csv) · [25 harnais publics](https://github.com/dubrouarthur/Bird-Harness/blob/4844e1034f24e02dd191d15e114f46e48d530a36/bench/campaign/twelve/references/resources.md) · [Préparation du prochain palier](https://github.com/dubrouarthur/Bird-Harness/blob/4844e1034f24e02dd191d15e114f46e48d530a36/bench/campaign/next24/README.md)
