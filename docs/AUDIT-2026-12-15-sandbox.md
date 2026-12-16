# Sandbox, conversations et présentations

## Vérifications du 15 décembre 2026

Les tests de conversation utilisent des fichiers synthétiques sur www.askbird.io. Le compte de contrôle reste Premium, sans dérogation individuelle. Les essais ne changent aucun prix ni aucun forfait. La version précédente était [199630eb](https://github.com/dubrouarthur/BirdS/commit/199630eb1b387caf41ec25e94c81300b3f826a2b).

### Machines et accès

- **Incident observé** — Le calcul visiteur sur le ZIP de trois villes a retrouvé le bénéfice de 712 et trois villes. Le flux ne contenait aucune preuve du service pour ces commandes. Un indicateur de VM prêt peut décrire une autre opération du même tour, par exemple un aperçu.
- **Correction** — Chaque résultat de commande porte le type de service déterminé par le serveur. La console distingue « Sandbox publique » et « Sandbox privée ». Ni le texte du modèle ni un champ renvoyé par le programme utilisateur ne choisissent le libellé. Les historiques sans preuve restent « Sandbox non confirmée ». Session sépare la machine disponible de celle de la dernière commande.
- **Réglages** — Dans Paramètres → Sandbox, la liste des projets du compte complète les projets connus de l’onglet. Les raccourcis ouvrent les réglages Web, les clés d’API ou le démarrage du projet choisi. Les autres réglages incluent les paquets, les ports et les variables. Un changement de compte ferme la fenêtre et efface les champs. Un onglet muni d’une empreinte de compte périmée ne peut pas modifier la politique du compte suivant.
- **Portée du réseau** — Les outils Web de Bird et le terminal ont des accès distincts. Pour les lectures autorisées, une clé HTTP est associée à une URL HTTPS exacte. Bird peut l’ajouter côté serveur à une requête GET sur demande. Le réglage ne donne aucun droit de sortie supplémentaire au terminal. Un domaine exclu de la liste provoque un avertissement sans modification implicite. Les clés SSH et l’accès Internet général depuis le terminal ne font pas partie de cette fonction.
- **VM réelle** — Avant publication, le contrôle dédié a repris une session, lancé son installation une seule fois, testé une page à 360 et 1 280 px et détecté une erreur JavaScript témoin. Une seconde VM a produit trois images de diapositives avant et après édition de la page 2. La photo de couverture retenue et son crédit sont restés identiques. Les deux VM ont été supprimées. Ces tests exercent directement les outils, séparément des conversations.
- **Reproduction** — Le lancement manuel de `scripts/bird_qa_login.py --sandbox` exige une connexion normale au compte QA Premium autorisé. Il crée un dépôt jetable, vérifie les réglages avec une clé fictive, la révocation et les conflits de versions, puis supprime uniquement ce dépôt et contrôle sa disparition. Aucune requête authentifiée n’est adressée à une API externe.

### Fiabilité des livraisons

- **Changement de conversation** — Le clic sur un historique distant pouvait laisser la saisie attachée au fil précédent. Pendant la lecture du fil choisi, le champ passe en lecture seule et l’envoi est bloqué. Annuler ou recevoir une erreur préserve le brouillon. Une saisie en cours au rechargement initial conserve la priorité. Tests avec réponses retardées et inversées, au clavier et au tactile.
- **Contrôle de page** — Deux requêtes consécutives pour le même parcours explicite, sur la même révision et dans la même session, peuvent partager un succès complet. Le compte rendu signale la réutilisation. Une modification, une nouvelle consigne, une mesure manquante ou une exécution demandée à nouveau impose un nouveau contrôle. Les dix contrôles d’un essai précédent sur treize versions ne peuvent pas tous être qualifiés de doublons.
- **Chiffres** — Une présentation de l’essai précédent affichait 135 et 35,55 % au lieu de 140 et 36,84 %. Rejeu local avec les fichiers produits par Bird. La première version déclenche maintenant une demande de correction, la seconde est acceptée. Le rapprochement se limite à un seul classeur généré au même tour avec périodes, données, unités et formules compatibles. Il n’atteste pas tous les chiffres d’un rapport arbitraire.
- **Versions** — Sans vignette, les fichiers de même présentation portant un suffixe numérique pouvaient produire deux cartes. La comparaison de la couverture et du plan intégrés complète l’index. Un test retarde volontairement cet index lors du rechargement. Une seule carte reste visible avec un choix de version et les deux téléchargements intacts. Des documents sans correspondance suffisante restent séparés.

### Contrôles locaux

La suite de publication inclut désormais les réglages de projet, le choix du Runner, le lancement et l’arrêt de tâches, les attestations de commande, ainsi que les tests qui empêchent la réutilisation d’un contrôle obsolète. La sélection des 99 parcours du chat inclut désormais `workspace_live`. Pour rejouer une sélection sur les mêmes serveurs de démonstration, utiliser par exemple `.venv/bin/python -I scripts/check_chat_ux.py --shots /tmp/bird-ux --only workspace_live cloud_center session_web`.

Les deux premières tentatives de publication locale ont échoué sur un seul rendu LibreOffice. L’atelier partage le quota de processus du compte de test entre le Runner local et les navigateurs lancés en parallèle. Le second rapport indique une erreur de création de processus. Le cas isolé a réussi en 7,08 s après fermeture des navigateurs, puis le contrôle global a réussi à limites identiques. Programmer les contrôles de rendu et les campagnes Chromium séparément sur les machines peu disponibles. Aucun assouplissement de l’isolation en production.

Les 99 parcours ont réussi en local. Les 98 parcours d’origine ont été répartis entre quatre processus utilisant les démos de `check_chat_ux.run`. Le nouveau parcours de changement de machine a été exécuté séparément. Un premier échec de `pagecheck` à 1 366 px a été suivi d’une réussite au deuxième passage. Lors de la fermeture du zoom, un rappel tardif pouvait reprendre le focus alors qu’il était déjà sur le bouton suivant. Un test dédié déplace le focus avant le rappel. Après correction les quatre variantes passent à 320, 360, 1 280 et 1 366 px. Les 99 noms ne représentent pas 99 conversations payantes. Les tests de démonstration emploient des serveurs locaux et des réponses contrôlées.

### Publication et contrôle en ligne

[Révision 4858155e](https://github.com/dubrouarthur/BirdS/commit/4858155ed39494d0e966d7a54f903ee93af9b83e), servie par www.askbird.io sous la version `298bd9949cca`. Les treize modules JavaScript téléchargés correspondent octet pour octet à ceux du dépôt. Bird35B est le seul modèle de chat disponible. La publication a été précédée de 1 619 tests JavaScript, 1 488 tests Python réussis, 32 ignorés et 409 cas hors ligne réussis sur 409. Après la correction de focus, la vérification des quatre formats et le contrôle de poids des fichiers ont été rejoués.

| Parcours réel | Résultat et limites |
| --- | --- |
| Visiteur, ZIP de trois villes | Le résultat de commande et la réponse finale portent la mention interne `shared`. La réponse indique 712 de bénéfice et trois villes, résultat vérifié indépendamment. |
| Premium, même ZIP | La VM privée passe de la préparation à l’état prêt. Les deux résultats de commande et la réponse finale portent la mention `private`. Mêmes résultats, 712 et trois villes. La réponse mentionne une commande Python. Deux appels de terminal ont été observés. Le relevé ne conserve pas les lignes de commande, il ne permet donc pas de dénombrer les interpréteurs lancés. |
| Réglages Premium | Projet retrouvé dans le compte. Liste de domaines, désactivation des paquets, clé HTTP fictive, variable, port et consigne de démarrage relus. La valeur de la clé ne revient pas dans la réponse. Révision périmée rejetée avec HTTP 409, réglages inchangés. Clé révoquée, Web désactivé puis suppression du dépôt confirmée. Aucun envoi de clé à un service tiers. |
| Contrôle isolé après déploiement | Nouvelle VM sans paquets, session reprise, une installation, page interactive à 360 et 1 280 px en 6,435 s. Erreur JavaScript témoin détectée en 3,318 s. Suppression de la VM confirmée. |
| ZIP de ventes trimestrielles | Après 40,8 s, une présentation de trois pages avec deux séries natives et un classeur de deux feuilles avec 14 formules. Après réouverture, les ventes de 380, l’objectif de 370, le bénéfice de 140 et la marge de 36,84 % concordent. La page 2 ajoute un écart erroné de +10,81 %. Le titre de la page 3 parle d’un seul trimestre alors que les chiffres en couvrent trois. Ce premier essai échoue au contrôle de qualité. |
| Modification du budget hors ligne | Reprise en ligne du projet de test à sept fichiers après contrôle de tous les octets de l’export. La seconde consigne demande un filtre par catégorie. En 38,5 s, Bird reconnaît avoir cherché un extrait du stockage dans la page HTML. La réponse n’ajoute aucun filtre. Le nouvel export confirme que les sept fichiers sont inchangés. La trace établit la répétition de lectures, sans permettre de reconstituer chaque argument. |

### Deux corrections après ces essais

- **Chiffres du graphique** — Le contrôle relit le texte du fichier produit et les points du graphique modifiable. Sur la deuxième diapositive de cet essai, il signale un écart de (380 − 370) ÷ 370, soit +2,70 %. Le taux d’atteinte est de 102,70 %. Une copie corrigée en mémoire passe ce contrôle. Il cible les comparaisons explicites en français et anglais sur deux à quatre trimestres concordants, avec unités compatibles. Une comparaison ambiguë ne suffit pas pour bloquer un fichier. Le contrôle ne valide pas toute la prose.
- **Édition du code** — Si un extrait absent a une seule occurrence exacte dans un autre fichier public déjà lu, toujours à la même version, Bird reçoit son chemin et sa ligne. Il doit demander une nouvelle modification explicite. Une relecture est évitée seulement pour des lignes encore intégralement visibles de la même révision. Une zone tronquée, un contexte compacté et une nouvelle révision restent consultables. Les 13 nouveaux cas automatisés exercent notamment les fichiers masqués, les doublons, les modifications groupées et la reprise.

### Second déploiement

[Révision b33966f5](https://github.com/dubrouarthur/BirdS/commit/b33966f53312c9f5ed43fd0d5b8099ba51a5f1c8). Avant publication, Ruff a réussi, de même que 1 619 tests JavaScript, 1 552 tests Python et 409 scénarios hors ligne sur 409. La suite Python a ignoré 32 tests. Les scénarios réutilisent des tests de cette suite. Il ne faut donc pas additionner ces résultats. Les 99 parcours visuels concernent la première révision. La seconde modifie le serveur et les tests.

Après le déploiement, les treize fichiers téléchargés sont identiques à ceux du dépôt. Le contrôle direct sur une nouvelle VM a confirmé la reprise, l’installation unique, la page à 360 et 1 280 px en 5,793 s et la détection d’une erreur JavaScript témoin en 3,101 s. La VM de test a été supprimée.

La session éphémère réservée aux tests n’était plus active sur cette version. La vérification du forfait a arrêté le scénario avant l’envoi du ZIP. Lors de la demande d’un nouveau code, le service de messagerie de l’authentification a signalé sa limite d’envoi (HTTP 429). Cette restriction concerne la connexion par e-mail de la boîte de contrôle.

### Utilisation des clés d’API

Dans **Paramètres → Sandbox**, sélectionner ou créer un projet, puis régler **Accès Web**. Pour une clé enregistrée dans **Clés d’API**, **Copier la demande** prépare une demande de lecture de son URL. Elle se colle ensuite dans le chat du projet. Voici un exemple avec un domaine fictif.

> Lis https://api.example.org/v1 avec la clé d’API du projet

Le clic ne transmet aucune requête, ne copie aucune valeur de clé et n’accorde aucune permission. Le bouton se désactive si le Web est coupé ou si le domaine est exclu. L’ancienne formulation avec « secret HTTP du projet » reste comprise. Les nouvelles formulations exigent une demande de lecture directe et une seule adresse. Les exemples cités, les négations et les consignes multiples sont écartés. Le serveur vérifie à nouveau le projet, le propriétaire et les permissions au moment de la lecture.

- Les tests locaux avec transport HTTP simulé vérifient les deux types d’en-tête, la révocation et l’absence de la valeur dans la réponse, dans la session et dans les étapes, même si le serveur la renvoie. Les trois suites Python concernées comptent 114 tests réussis.
- Le test visuel du changement de politique a révélé un résumé « Désactivé » alors que l’accès était à nouveau actif. Le résumé lit maintenant le nouvel état de l’interrupteur. Le contrôle du retour au bouton d’origine attend la fermeture effective du dialogue.
- Les trois parcours ciblés `session_web`, `cloud_center` et `workspace_live` ont réussi après ces corrections, au clavier et au tactile, en français et anglais. Les captures de la commande de copie ont été relues à 360 et 1 440 px.

[Révision 988cf8da](https://github.com/dubrouarthur/BirdS/commit/988cf8dacafc120e21e4ea8108a33dd51aff4ffb). Le premier contrôle a refusé les 17 086 octets de l’interface de configuration. Après mise en commun de l’aide et de la formulation copiée, elle pèse 15 920 octets, pour une limite inchangée de 16 000. Le module auxiliaire des accès pèse 4 811 octets sur 5 000. La suite finale a validé 1 619 tests JavaScript, 1 650 tests Python (32 ignorés) et 409 scénarios hors ligne sur 409.

### État en production et limites

- **Site** — La révision `988cf8da` est servie par www.askbird.io, version des fichiers statiques `3ada9ad22e85`. Les 15 fichiers téléchargés sont identiques à ceux du dépôt. Le serveur annonce Bird35B disponible. Le catalogue contient ce seul modèle de chat et cinq forfaits.
- **Sandbox privée** — Sur cette même version, une VM de contrôle sans accès aux gestionnaires de paquets a repris sa session avec une seule installation. La page interactive a réussi à 360 et 1 280 px en 5,834 s. Une seconde page contenant une erreur JavaScript volontaire a été correctement signalée en 3,019 s. La VM a été supprimée, puis sa disparition confirmée.
- **Conversation Premium** — Plus de seize minutes après le premier refus, un nouvel essai de connexion du compte de test a reçu le même HTTP 429 à l’envoi du code. Aucun autre envoi demandé. Aucun quota changé. Le compte reste Premium sans dérogation. Les conversations de contrôle « ZIP de ventes trimestrielles » et « Ajoute un filtre par catégorie sans perdre mes données » ont donc été testées en ligne **avant** leurs correctifs. Il reste à les rejouer en ligne après correction. Les résultats des tests déterministes et de la VM ne remplacent pas ces deux essais.
- **Application déjà livrée** — Deux exécutions Chromium locales des fichiers réellement exportés, au tactile à 360 px et au clavier à 1 280 px. Après deux rechargements, les quatre opérations de mars et avril sont présentes. Les soldes sont respectivement de 50 et −10, sans erreur JavaScript, tentative d’accès externe ou débordement horizontal. Ces vérifications portent sur la version sans filtre.
- **Comparaison** — Deux des [huit missions proposées](COMPARAISON-AGENTS.md) ont servi de base aux essais de cette passe. Pour le second tour du budget, le client a transmis le dernier canevas, la référence du projet et le début de la réponse antérieure. Il ne s’agissait pas d’une reprise via l’interface d’historique. Aucun classement comparatif n’est établi. Il manque des exécutions répétées à conditions égales et une évaluation indépendante des livrables des autres agents.

### Parcours vérifiés par nom

**Chat, compte et sandbox**

`repo_picker`, `session_web`, `chat_recovery`, `chat_resume`, `chat_image_edit`, `pagecheck`, `pagecheck_steps`, `project_recovery`, `chat_file_batch`, `chat_storage_failure`, `chat_quota`, `chat_pptx_preview`, `code_refresh`, `atelier_game_touch`, `canvas_three_zip`, `chat_slice_resume`, `chat_plan`, `chat_duplicate_files`, `chat_entity_cards`, `cloud_center`, `account_history_tabs`, `chat_reload`, `atelier_resume`, `atelier_completion`, `repo_manager`, `chat_compaction`, `workspace_live`

**Documents, images et KPI**

`native_office_review`, `native_coedit`, `native_upload`, `native_table`, `native_size`, `office_keep`, `native_structure`, `native_chart`, `native_image`, `attachment_slides`, `native_recovery`, `workbook_single`, `workbook_delivered_edit`, `workbook_retry`, `workbook_address`, `workbook_resume`, `image_progress`, `office_install`, `workbook_chart_move`, `native_reading`, `workbook_add_sheet`, `native_target`, `native_guides`, `workbook_selection`, `ms365_pair`, `ms365`, `native_filmstrip`, `native_alignment`, `office_tabs`, `native_mobile_text`, `workbook_draft`, `kpi`, `kpi_trend`, `kpi_compare`, `native_covers`, `native_find`, `native_layers`, `native_themes`, `native_arrange`, `workbook_entry`

**Administration**

`admin_contacts`, `admin_access`, `admin_model_controls`, `admin_accounts`, `admin_subscriptions`, `admin_quality`, `admin_overview`, `admin_factory`, `admin_model_profiles`, `admin_image_name`, `admin_cloud_pricing`, `admin_plan_models`

**Autres parcours**

`home_stability`, `model_picker`, `model_oss`, `cloud_arena`, `studio_cloud`, `reflexion_slider`, `model_capabilities`, `home_quick`, `composer_split`, `github_connector`, `studio_draft_recovery`, `studio_conflicts`, `consumption`, `monthly_badge`, `upgrade`, `cloud_pricing`, `sso`, `factory_notice`, `workspace_studio`, `footprint`

## Corrections du 16 décembre 2026

Vérifiées avec le fournisseur de machines simulé des tests (`FakeDriver`), le Bird Runner local et un Postgres 16
local jetable. Aucune machine réelle, aucun service Railway et aucune ressource de production n'ont été touchés.

### Sandbox privée dans le chat

- Une sandbox privée encore en démarrage est redemandée à l'appel d'outil suivant (trois ouvertures au plus par
  requête) au lieu de renvoyer la même attente jusqu'à la fin du tour ; le fil d'activité affiche « Démarrage de la
  sandbox privée encore en cours ». Un refus de plafond n'est pas redemandé.
- Une machine qui ne répond plus est sondée, puis remplacée une seule fois ; la commande qui a échoué n'est jamais
  rejouée par le harnais.
- Une réponse perdue après l'envoi d'une commande donne la fiche « Réponse perdue : la commande a peut-être été
  exécutée », et le modèle est invité à inspecter le dossier avant de relancer quoi que ce soit.

### Ce que disent les fiches Exécution

- Temps de calcul de l'heure épuisé : état distinct du dépassement de temps (« Arrêté : temps de calcul de l'heure
  épuisé »), établi par le harnais : le Runner a arrêté le programme bien avant la limite demandée alors que son
  propre plafond (`/healthz`) l'autorisait. Le Runner lui-même n'est pas modifié (sa révision reste celle épinglée).
- `curl`, `wget` ou `git` distant dans une sandbox sans réseau : « Accès réseau refusé », même si la ligne sort à zéro ;
  le modèle lit que la commande a bien été exécutée et que rien n'a été téléchargé.
- Le résultat de la première exécution d'une requête dit au modèle où elle a tourné (sandbox privée du compte ou
  sandbox publique), d'après le bail du harnais, jamais d'après son texte ; la fiche et la ligne d'étape l'affichaient
  déjà.
- `read_file` lit aussi les résultats de l'exécution de la requête et un fichier texte resté dans le dossier de la
  console ; sinon l'erreur dit où chercher (`cat` dans la console).
- Une commande arrêtée à la limite (60 s pour le modèle par défaut) le dit, rappelle qu'aucune saisie au clavier n'est
  possible et déconseille de relancer la même ligne.

### Cycle de vie des machines

- Une ligne rangée ou en échec n'est plus ranimée par la requête qui créait sa machine ; la machine créée entre-temps
  est détruite (trois essais). Une suppression ne retire que la ligne observée (jeton `nonce`).
  Migration `20261216120000_environment_machine_races.sql` : testée en local, **à appliquer en production**.
- Suppression de compte : les machines du compte sont détruites avant l'effacement des données.
- Réserve chaude coupée par défaut ; passe planifiée fournie (`scripts/atelier_reap.py`), **non planifiée**.

### Reste à faire par le propriétaire

- `deploy/atelier/toolbox` n'a jamais été versé au dépôt (absent de tout l'historique) alors que
  `scripts/atelier_golden.py` et trois tests le lisent : ces trois tests échouent avec une raison explicite tant que
  le dossier n'est pas ajouté ; les autres tests du fichier n'en dépendent plus.
- Planifier `scripts/atelier_reap.py` et appliquer la migration ci-dessus.
