# Reprise des projets, console et documents

## Observations sur www.askbird.io le 15 décembre 2026

Les deux conversations temporaires utilisent le compte de contrôle Premium, Bird35B et des données synthétiques. Le site servait la révision `5aa34b0a`. Le catalogue public et la sélection connectée confirment un seul modèle de chat disponible. La publication du catalogue a conservé les prix des modèles et les forfaits.

| Parcours | Résultat observé | Critère de validation |
| --- | --- | --- |
| [Mission 4, budget hors ligne](COMPARAISON-AGENTS.md) | La VM privée passe de la préparation à l’état prêt. Au bout de 209,5 s, le navigateur de test envoie le point de reprise automatique. La deuxième réponse HTTP 200 dit le projet inaccessible. Le dépôt appartient toujours au compte, version 10, archive de 19 005 octets présente. | Échec de la reprise. La présence de l’archive ne suffit pas à déterminer si sa lecture, le contrôle du propriétaire ou une autre opération a échoué. |
| [Mission 1, ventes](COMPARAISON-AGENTS.md) | VM privée prête. En 54 s, un classeur de deux feuilles avec 19 formules et une présentation de trois pages avec deux séries de données natives. Le résultat mis en cache et les formules donnent 380 de ventes, 240 de coûts, 140 de bénéfice et 36,84 % de marge. La diapositive 3 affiche 120 et 31,58 %. | Deux fichiers lisibles, échec sur les chiffres. Le contrôle ajouté retrouve l’écart dans le fichier produit. Modifier le seul bénéfice ne suffit pas. Modifier aussi le taux lève l’alerte. |
| Runner partagé | Le service configuré répond à `/healthz` en version 10, navigateur disponible, sessions séparées et réseau isolé. | Contrôle d’état. Aucune commande du compte Premium n’est attribuée au service partagé sur cette seule base. |
| VM jetable du contrôle de publication | Deux vérifications de santé du site encadrent la création et la destruction d’une VM. Démarrage exécuté une seule fois, session reprise, interaction réussie à 360 et 1 280 px, erreur JavaScript témoin détectée. Accès aux paquets désactivé sur cette VM. | Test indépendant de la sélection du serveur par le chat. La seconde VM dédiée au test de couverture a conservé la bonne photo et ses crédits, avec trois pages rendues avant puis après édition de la page 2. Les deux VM ont été supprimées. |

## Changements et limites

- **Console** — Un refus réseau persiste dans le résumé et la console même lorsque le dernier maillon d’un pipeline renvoie zéro. Le type de machine est celui confirmé pour l’étape. Sans confirmation, le nom Bird Runner reste générique. Une commande bloquée ne propose plus la même relance. La politique réseau reste en place.
- **Adresses** — L’exemple utilise la Géoplateforme de l’IGN. L’appel d’essai public sur Cergy retrouve le code postal 95000. Un refus réseau du shell signale au modèle l’outil autorisé `find_commune`, sous réserve de disponibilité et d’autorisation. Aucun nouvel accès réseau n’est accordé à la console.
- **Projet** — Une erreur transitoire de lecture ou un objet remplacé provoque au plus une relecture des métadonnées et de l’archive. La reprise vérifie les droits du propriétaire. La trace d’échec indique une étape et un motif bornés, sans jeton, texte de conversation ni identifiant de client. Le test à deux instances simulées conserve neuf écritures et la même révision après cinq compactages en 209 s simulées.
- **Coupures** — Une reprise signée reçue avant la fin d’un segment reste utilisable. Le chat refuse un cycle de reprises. Sur une page neuve enregistrée, une coupure ambiguë peut déclencher un inventaire en lecture seule suivi d’une réparation limitée aux ressources locales manquantes. La requête initiale et les commandes ne sont pas rejouées. Le test du site incomplet de 97 lignes conserve un débit du quota Bird et refuse le rejeu du jeton. Le coût réel de l’appel interrompu chez le fournisseur n’est pas connu.
- **Calculs** — Une contradiction arithmétique nette entre cartes de la même diapositive demande une correction. Des périodes ou unités différentes, les arrondis et les séries ambiguës ne justifient pas de recalcul automatique. Une demande de deux fichiers ne se termine plus sur un seul fichier au seul motif que la consigne interdit de supposer une devise.
- **PDF** — Une relance en deux langues choisit le PDF original si le contexte est sans ambiguïté. Les deux résultats sont contrôlés séparément. Essai local sur une brochure de huit pages avec des traductions préparées, avec puis sans la première copie anglaise dans le contexte. Dans les deux cas, quatre lots par langue, 131 blocs retrouvés sur 131 en allemand et en chinois simplifié. La recomposition conserve le texte modifiable de la source sous forme de texte PDF, laisse les images en l’état et désactive les liens. Le sous-ensemble de Noto Sans SC sous licence OFL couvre 6 763 idéogrammes GB2312. Un glyphe inconnu peut empêcher le rendu.
- **Historique** — Les PDF produits partagent avec les autres fichiers le plafond de 3 000 000 octets de la conversation sérialisée. Un avertissement accompagne chaque fichier volumineux effectivement omis. Les pièces jointes d’entrée ne sont pas ajoutées à l’historique par ce changement.
- **Connexion et Studio** — Le retour du fournisseur d’identité doit finir avant que le chat se déclare prêt. Le test ralentit volontairement le chargement du module. Sur le service avec comptes, l’import de Studio passe par les réglages et n’importe pas la conversation visiteur. Six scénarios de ce mode et deux simulations du client historique sont couverts.
- **Données publiques** — Les outils de [fréquentation des gares et de niveau des nappes](OPENDATA.md) ont effectué des lectures réelles depuis l’atelier. La SNCF indique 47 278 206 montées et descentes à Lyon Part-Dieu en 2025 avec changement de méthode. À Lille, le relevé provisoire du 12 décembre est à 15,65 m NGF et 7,35 m sous le repère de la station. Les appels de contrôle passent par le proxy de test. L’épinglage DNS n’a été désactivé que dans le contexte de l’essai SNCF.

## Contrôles de publication

Les 96 suites de base de `scripts/check_chat_ux.py`, Studio avec comptes et l’empreinte font 98 parcours nommés. La démo locale démarre séparément pour chaque suite. Les contrôles de connexion et Studio ont été rejoués après correction. Les cas de console utilisent des événements synthétiques, avec 32 variantes de langue, thème, largeur et format d’événement. Les captures de la console, de la récupération de projet, des PDF et de l’éditeur de présentation ont été relues.

Sur cet atelier, plusieurs milliers de processus terminés attendent leur récupération par le processus 1. Le premier essai local de rendu a échoué au lancement de LibreOffice. Le serveur de test local comptabilise séparément ces seuls processus morts, pour le même utilisateur. Les limites du Runner déployé restent inchangées. Le test de couverture a également été joué sur une vraie VM indépendante.

### Résultats par nom

Les 98 parcours ont abouti après relance des deux cas signalés plus haut. La couverture varie selon le parcours. La présence d’un nom ne signifie pas que toutes les combinaisons appareil, langue et thème ont été testées.

| Parcours réussis | Parcours réussis | Parcours réussis |
| --- | --- | --- |
| `account_history_tabs` | `admin_access` | `admin_accounts` |
| `admin_cloud_pricing` | `admin_contacts` | `admin_factory` |
| `admin_image_name` | `admin_model_controls` | `admin_model_profiles` |
| `admin_overview` | `admin_plan_models` | `admin_quality` |
| `admin_subscriptions` | `atelier_completion` | `atelier_game_touch` |
| `atelier_resume` | `attachment_slides` | `canvas_three_zip` |
| `chat_compaction` | `chat_duplicate_files` | `chat_entity_cards` |
| `chat_file_batch` | `chat_image_edit` | `chat_plan` |
| `chat_pptx_preview` | `chat_quota` | `chat_recovery` |
| `chat_reload` | `chat_resume` | `chat_slice_resume` |
| `chat_storage_failure` | `cloud_arena` | `cloud_center` |
| `cloud_pricing` | `code_refresh` | `composer_split` |
| `consumption` | `factory_notice` | `footprint` |
| `github_connector` | `home_quick` | `home_stability` |
| `image_progress` | `kpi` | `kpi_compare` |
| `kpi_trend` | `model_capabilities` | `model_oss` |
| `model_picker` | `monthly_badge` | `ms365` |
| `ms365_pair` | `native_alignment` | `native_arrange` |
| `native_chart` | `native_coedit` | `native_covers` |
| `native_filmstrip` | `native_find` | `native_guides` |
| `native_image` | `native_layers` | `native_mobile_text` |
| `native_office_review` | `native_reading` | `native_recovery` |
| `native_size` | `native_structure` | `native_table` |
| `native_target` | `native_themes` | `native_upload` |
| `office_install` | `office_keep` | `office_tabs` |
| `pagecheck` | `pagecheck_steps` | `project_recovery` |
| `reflexion_slider` | `repo_manager` | `repo_picker` |
| `session_web` | `sso` | `studio_cloud` |
| `studio_conflicts` | `studio_draft_recovery` | `upgrade` |
| `workbook_add_sheet` | `workbook_address` | `workbook_chart_move` |
| `workbook_delivered_edit` | `workbook_draft` | `workbook_entry` |
| `workbook_resume` | `workbook_retry` | `workbook_selection` |
| `workbook_single` | `workspace_studio` |  |

### Tests de régression

- 1 616 tests JavaScript réussis, aucun ignoré.
- 1 303 tests Python réussis et 32 ignorés. Une alerte de dépréciation du client de test Starlette subsiste.
- 409 scénarios du banc d’essai hors ligne réussis sur 409. Ils recouvrent des tests ci-dessus et ne se cumulent pas avec eux.

Ce banc d’essai ne mesure pas un taux de réussite des générations réelles du modèle.

## Vérifications sur le site après publication

La production sert [la révision 199630eb](https://github.com/dubrouarthur/BirdS/commit/199630eb1b387caf41ec25e94c81300b3f826a2b). Le 15 décembre à partir de 18 h 02 UTC, sept modules JavaScript récupérés sur www.askbird.io sont identiques octet pour octet à ceux du dépôt. Le point de santé du site indique Bird35B disponible. Le catalogue des cinq formules contient un modèle de chat, Bird35B. Le compte de contrôle reste Premium à la demande de l’opérateur.

| Vérification | Preuve obtenue |
| --- | --- |
| Runner partagé | Le contrôle d’état après publication confirme l’isolation du réseau et la séparation des sessions. |
| VM privée de contrôle | Version du site stable avant et après. Une initialisation, reprise de session, rendu aux deux largeurs, interaction et erreur témoin détectée. Destruction de la VM confirmée. |
| Récupération du projet interrompu | Le compte de test a rouvert sa bibliothèque et exporté la version 10. Les neuf fichiers du ZIP passent le contrôle d’intégrité. Les six sources de la page sont identiques aux données reçues avant l’interruption. La VM les a rendues sans erreur JavaScript. Dans Chromium local, ajout de 1 200 de revenus et 125,50 de dépenses. Le solde de 1 074,50 est conservé après changement de mois et rechargement, à 360 et 1 280 px, sans requête externe. |
| Traductions en deux tours | PDF synthétique d’une page. Bird35B a produit une copie anglaise en 3,6 s puis deux copies en allemand et chinois en 5,8 s. Les trois PDF sont lisibles avec les textes attendus dans les trois langues et l’année 2025 inchangée. Aucun appel de console dans la relance. La brochure complète a été contrôlée séparément en local. |
| Fréquentation des gares | En 13,8 s le chat a appelé `station_traffic` et restitué les 47 278 206 montées et descentes de Lyon Part-Dieu, hors RATP. |
| Nappes | En 8,1 s le chat a appelé `groundwater_level` et restitué la station de Lille, le statut provisoire, la date et les deux mesures attendues. |
| Reprise de la mission 4 | Nouvelle génération en 427 s avec une seule réponse finale. Après 218,4 s, le client envoie le point de reprise signé et obtient un deuxième HTTP 200. La VM privée est confirmée prête dans les deux segments. Le projet évolue encore après la reprise. La version 13 récupérée dans la bibliothèque contient sept fichiers. Ses six sources Web sont identiques au dernier canevas, qui passe les contrôles de saisie, de solde, de changement de mois et de rechargement aux deux largeurs. Le client de test a suivi le protocole du chat. L’affectation exacte des deux requêtes à des instances de serveur différentes reste inconnue. |
| Console filtrée | Essai sur une adresse de service public de l’IGN avec la commune de Cergy. Le flux confirme `private` puis `ready`, accès aux paquets actif. Une seule commande `curl` en pipeline, un refus réseau, zéro octet reçu, code de sortie zéro. Bird signale le refus, appelle `find_commune` et ne relance pas le shell. Ce cas ne permet pas d’identifier la machine d’une ancienne conversation. |
| Nouveau ZIP de la mission 1 | En 51,6 s, un classeur de deux feuilles avec 15 formules et deux versions d’une présentation de trois pages. Le classeur rouvert et la dernière version donnent 380 de ventes, 240 de coûts dans le classeur, 140 de bénéfice et 36,84 % de marge. Les deux séries natives correspondent au fichier. Le premier brouillon indiquait 135 et 35,55 %. Les deux manifestes ne déclarent aucun défaut, car les coûts ne figurent pas sur la diapositive. La correction est intervenue pendant le travail du modèle. |

### Limites qui restent à traiter

- La réponse de la mission 1 contient les deux versions de la présentation. Le contrôle local de `deliveryGroups` avec leurs octets, les titres et les deux conventions de nommage possibles (`-2` et `-v2`) affiche un seul groupe avec la version corrigée choisie. Le client de mesure n’a pas conservé les noms transmis et la vue du chat de cette requête n’a pas été capturée. Pour le prochain contrôle, enregistrer les métadonnées des seuls fichiers synthétiques et vérifier la concordance avec le classeur source lorsque sa correspondance est certaine.
- Le test de 427 s comporte dix paires de début et fin de vérification de page. Comparer les révisions et les actions demandées avant de conclure à un doublon. Une réussite ne démontre ni une reprise universelle ni une absence de frais supplémentaires chez le fournisseur.
- Le contrôle des conversations à deux onglets a rencontré un délai lors d’une exécution supplémentaire au moment de rouvrir un chat, avant la saisie. La relance complète est passée. Tester de nouveau la saisie pendant le chargement d’une sélection lente.
- Aucune fenêtre de connexion de test permanente n’a été ajoutée. La session a été fermée et le forfait Premium du seul compte de contrôle a été vérifié après déconnexion.
