# BirdAgent et BirdCloud · Cap sur la bureautique et le code

Bird fournit **Bird35B** et **Bird 4B**. Le premier active environ 3 milliards de paramètres par jeton sur 35 milliards. Le second est un modèle dense de 4 milliards. Leur conception vise à limiter la consommation électrique et à rapprocher l’IA des sources d’énergie renouvelable. Les deux peuvent être ajustés à des usages métier.

**BirdAgent** utilise un modèle pour agir sur les documents et le code. **BirdCloud** héberge cet agent et gère ses accès. L’agent installé utilise le même moteur avec un choix d’outils plus restreint. Il peut aussi utiliser d’autres modèles compatibles.

Les notes techniques décrivent l’entraînement de [Bird 35](RETRAIN_V3_HANDOFF.md) et de [Bird 4](../model_card/TECHNICAL.md). Les [mesures électriques](measures/energy-35b-2026-12-10.md) distinguent consommation mesurée et estimation à distance. La mise en veille dépend de l’hébergement. Une économie réelle se mesure sur la même tâche et le même matériel.

## Architecture actuelle

| Composant | Rôle | Points d’entrée |
|---|---|---|
| BirdCloud | Le service hébergé vérifie les accès du compte et prépare les outils du chat. | `birds/web/backends.py`, `subscriptions.py` |
| BirdAgent installé | La commande prend les fichiers choisis, prépare un espace temporaire et s’adresse au seul serveur configuré. | `birds/agent_cli.py` et [guide d’installation](BIRD_AGENT.md) |
| Agent partagé | Le moteur traite les appels d’outils, leurs résultats et les corrections. Le profil compact réduit les outils auxiliaires. Le profil hébergé dépend du modèle et des droits. | `birds/harness/agent.py`, `agentfirst.py`, `chatroute.py`, `repair.py` |
| Modèles | Le client installé parle à une API de chat compatible OpenAI. Il liste et vérifie les modèles déjà servis par vLLM ou Ollama. L’exploitation des serveurs reste à la charge de l’administrateur local. | `birds/harness/llm.py`, `bird-agent models`, `bird-agent doctor --check-tools` |
| Documents | Lecture de la version courante, opérations ciblées et comparaison après réouverture. Word, Excel et PowerPoint ont chacun des contrôles spécifiques. | `birds/harness/officetools.py`, `office.py`, `workbook/` |
| Atelier | Environnement et navigateur lorsque le service et les permissions les autorisent. La commande compacte exclut le réseau des outils, les scripts et les connecteurs. | `birds/canvas/`, `birds/workshop/` |
| Administration | Les profils, quotas et affectations de comptes ont leur propre cycle de vie. Le catalogue commercial possède son historique de publication. | `birds/web/admin/subscriptions.js`, `birds/web/cloud_pricing.py`, PostgreSQL |

Une instance dédiée et un affinage des modèles Bird sont possibles sur devis. Le chat affiche Bird35B. L’administration sélectionne le fournisseur de Bird35B et conserve un coût distinct pour chaque route. Le mode installé ne bascule pas automatiquement vers BirdCloud. Les extraits de documents envoyés au serveur de modèle restent soumis à sa politique de traitement.

### Contrat commun

Un changement de mode d’hébergement doit conserver les règles de révision, de correction et de validation des résultats. Les tests de parité appliquent deux corrections successives au même Word sur les profils hébergé et compact. Ils contrôlent le titre, le tableau et l’original, puis vérifient que le résumé exclut un graphique inventé par le modèle simulé. La commande compacte travaille sur les fichiers explicitement fournis. Le dépôt contient aussi le serveur web de Bird.

Pour le code, la vérification d’un rendu et la réussite d’un parcours sont deux observations distinctes. Les résultats d’un test de clic échoué restent visibles avec les captures. Un délai dépassé ne justifie pas à lui seul de modifier le code.

## Architecture cible

**L’abonnement choisit qui finance l’inférence. Le projet choisit où s’exécutent les outils.** Le même moteur BirdAgent doit fonctionner dans les deux cas. Un utilisateur peut donc confier le calcul à BirdCloud et garder le classeur, ses versions et ses accès sur son poste.

| Parcours | Agent et outils | Modèle | État vérifié |
|---|---|---|---|
| BirdCloud | Agent hébergé. Les projets de code utilisent le Runner de l’offre, indépendamment du fournisseur de modèle. | Modèle autorisé par le compte. | Routage et solde simulés. Une VM privée standard a exécuté du Python et un parcours Chromium chez Railway. Profil Max testé avec un fournisseur simulé. |
| BirdAgent installé | Client Python, espace temporaire de travail, fichiers explicitement fournis. | vLLM, Ollama ou API compatible. | Création et correction Office testées sur Linux avec un serveur de modèle simulé. |
| BirdAgent avec abonnement BirdCloud | Agent local, copies de travail, historique local et environnement de code isolé à installer. | Passerelle BirdCloud. | Cible. Les modèles et outils sont déjà séparés. L’appairage d’abonnement et la passerelle dédiée restent à construire. |

### Comment déplacer l’Atelier sur le poste

Le choix **Ce poste** doit être fait depuis BirdAgent sur l’appareil concerné. Dans ce mode, le poste garde la main sur les outils. BirdCloud n’a besoin d’aucune connexion entrante vers la machine. Un modèle distant reçoit les extraits nécessaires pour répondre. Un fichier sensible peut être réservé au modèle local par la politique de l’entreprise.

1. **Installer et diagnostiquer.** Livrer le même moteur et trois adaptateurs pour les documents, le terminal isolé et Chromium. Le diagnostic indique ce qui fonctionne et ce qui manque. Le client compact actuel fournit le premier adaptateur.
2. **Lier l’abonnement.** Le client ouvre Bird dans le navigateur, présente le compte et le nom du poste et demande une autorisation limitée à l’inférence. S’inspirer du défi à usage unique du [complément Office](../birds/web/ms365_pair.py). Utiliser un espace de jetons séparé, un rafraîchissement révocable et le trousseau du système. La clé du fournisseur reste sur le serveur.
3. **Ouvrir un projet.** Choisir un dossier et créer une copie de travail versionnée. Limiter la lecture aux chemins autorisés, refuser les liens qui en sortent, exclure secrets et dossiers privés et suivre les changements externes.
4. **Distinguer outils et modèle.** Les outils lisent les fichiers localement. Une passerelle sortante signale les extraits, captures et résultats d’outils nécessaires au modèle. Une règle de projet peut refuser l’envoi ou demander un accord. Les documents, pages web et sorties de commandes ne peuvent pas accorder de droits.
5. **Isoler le code.** Le terminal et le navigateur s’exécutent dans une machine éphémère locale ou un conteneur confiné validé par le diagnostic. Dossier de travail dédié, ressources plafonnées, règles réseau par projet, aucun montage global, accès direct au moteur de conteneurs interdit. Si cette isolation manque, conserver le mode Office limité.
6. **Exécuter puis vérifier.** Préparer une révision, rouvrir les documents, recalculer les résultats quand le moteur est disponible, jouer les parcours sur la même révision. Afficher les différences et livrer une version récupérable. Confirmer tout envoi externe ou remplacement d’original.
7. **Interrompre et reprendre.** Journal local des opérations et identifiants uniques. Si le poste s’endort, mettre en pause. Revalider les droits, la version et les effets déjà produits avant reprise. Révoquer le poste depuis le compte doit bloquer ses nouveaux appels.
8. **Changer de lieu.** Suspendre les écritures, comparer les versions, montrer exactement les fichiers transférés et obtenir l’accord. Importer à part sur la destination, contrôler les empreintes, rejouer les tests, puis proposer l’adoption de la copie. Ne transférer aucun secret. En cas d’échec garder le dernier projet valide.

**Premier cas de recette hybride.** Un compte Plus corrige une dépense sur son ordinateur. Une feuille masquée contient un marqueur fictif. Le test doit démontrer qu’aucun marqueur, chemin privé ou fichier complet non autorisé ne quitte le poste. Débrancher le réseau après la création du classeur, reconnecter et vérifier un seul fichier final, une seule estimation et aucune création de VM. Révoquer le poste, puis refuser l’appel suivant.

## Plan d’action

**15 décembre 2026 · Objectif de comparaison avec Hermes Agent, Mistral et les autres agents de bureau et de code.** Le critère principal est le nombre de tâches terminées avec un livrable correct et réutilisable après deux retouches. Un faux succès, un original perdu ou une fuite invalide le cas. La comparaison directe n’a pas encore eu lieu.

| Sur les 40 actions d’origine | Test ciblé réussi | Partiel | À engager |
|---|---:|---:|---:|
| 01–10 · Agent et chat | 10 | 0 | 0 |
| 11–20 · Accès, usage et coûts | 5 | 4 | 1 |
| 21–30 · Poste et entreprise | 1 | 3 | 6 |
| 31–36 · Documents et applications | 2 | 4 | 0 |
| 37–40 · Choix et comparaison | 0 | 2 | 2 |
| **Total** | **18** | **13** | **9** |

Un **test ciblé** couvre le comportement central sur un cas reproductible. **Partiel** indique un composant ou un outil de mesure disponible, avec une étape indispensable encore ouverte. **À engager** indique que la preuve attendue manque. Ces nombres ne mesurent ni un pourcentage d’achèvement ni une performance en production.

### Audits qui conditionnent la prochaine livraison

Le [journal des défaillances et protocole d’audit](measures/fiabilite-bird-2026-12-14.md) complète les 40 actions. Une régression sur les droits de la VM, l’intégrité d’un document ou le double débit bloque la publication du parcours concerné. Les preuves hors ligne, les essais connectés et le comparatif de marché sont suivis séparément.

### Prochains tests, dans l’ordre

0. **01, 09 et 22 · Continuité.** Sur chaque route autorisée, démarrer à froid, exécuter un projet, couper le flux pendant une écriture et changer d’instance. Vérifier la révision, le propriétaire, l’unicité du paiement simulé et la reprise. Retirer le droit à la VM pendant le test. Aucune commande ne doit repartir sur le partagé sans accord.

1. **31 à 35 · Dossier de bureau.** Comparer les présentations et les graphiques après deux retouches dans PowerPoint Windows, Excel et Word, puis dans LibreOffice. Tester avec un modèle connecté et des données fictives. Pour les PDF, faire relire une traduction longue et vérifier la fidélité des colonnes et des schémas.
2. **03, 04, 05 et 36 · Application.** Rejouer un formulaire et un jeu en 360 et 1 280 px. Démarrer, agir, contrôler l’effet puis recharger. Répéter sur le service partagé et dans un Atelier privé. Comparer la révision testée à l’aperçu et au ZIP.
3. **39 et 40 · Comparaison en aveugle.** Exécuter trois répétitions des mêmes dossiers par agent, d’abord à modèle et budget comparables. Conserver les échecs. Relever qualité visuelle, corrections nécessaires, durée et coût par tâche réussie. [Protocole](#essai-comparatif-en-aveugle).
4. **17, 18 et 23–25 · Service hybride.** Réserver le budget de deux tâches concurrentes et récupérer la part inutilisée après interruption. Lier puis révoquer un poste BirdAgent utilisant son abonnement BirdCloud. Tester la même tâche sur le poste et sur le [Runner](BIRD_RUNNER.md).

### Changements vérifiables du 14 décembre

[Dernier audit](measures/fiabilite-bird-2026-12-14.md) · [Exécution et reprise d’un projet](BIRD_RUNNER.md) · [Traductions par lots](../tests/test_translate_turn.py) · [Menu et consommation](../tests/e2e/monthly_badge.spec.js)

| Référence Git | Ce qui a changé | Limite de la preuve |
|---|---|---|
| `d48af85b` et `b3d2b3fb` | Déduplication des versions Office, actualisation des graphiques Excel et conservation des liens et styles Word et PowerPoint. | Tests de fichiers et rendus LibreOffice. Microsoft 365 réel reste à vérifier. |
| `463ce143` | Suivi mensuel par compte et modèle, droits de l’Atelier et nom public Bird35B. | L’estimation a commencé à l’activation. Les limites journalières subsistent. |
| `68f330c6` | Vérification du dernier clic malgré une attente finale, catalogue par forfait, prix des images et accès HF en ligne de commande. | Chromium et PostgreSQL réels en local. Réponses des fournisseurs simulées. |
| `18f052d5` | La page À propos explique Bird35B, Bird 4B, l’objectif énergétique et les deux façons d’utiliser BirdAgent. | Page publique contrôlée en français et anglais. La version 5 a remplacé cette première sélection de modèles. |
| `3b905c23` | Sept cas qui obtenaient à tort la note maximale sont désormais détectés. | 46 tests du banc Office et du comparateur. Le banc ne recalcule pas Excel et ne lit pas les pixels. |
| `0ee9db71` | [Test sur deux tours](../tests/test_office_bench_turns.py) avec correction d’un montant en français et conservation des espaces insécables dans PowerPoint. | De 94 à 100 points sur ce dossier avec réponses simulées et fichiers Excel, Word et PowerPoint réels. |
| `071038bb` | Fournisseur unique de Bird35B, modèles externes par forfait et onglet Générateurs d’image. | 228 tests du catalogue et du suivi avec PostgreSQL local. Comptes et réponses des fournisseurs simulés. |
| `81eb7fb3` | [Rendus Word et PowerPoint](measures/birdcloud-2026-12-14.md) et test d’un budget sur trois tours avec brouillon de courriel. | LibreOffice local, données fictives et modèle simulé. |
| `6e8dec45` | Navigation Modèles, BirdAgent et BirdCloud. Les offres indiquent les services inclus et expliquent les crédits Bird. | Contrôle du film, des boutons et des offres dans Chromium, en français et anglais. |
| `3a888e9c` | Modèles sélectionnables par forfait et contrôle des droits lors d’une rétrogradation en cours de requête. | Grille v5 et définitions des offres relues en base. Réservation et mesure testées en local. |
| `8445c3e6` | Barre mensuelle dans le chat et contrôle conjoint du dernier aperçu et de son ZIP. | Chromium, fichiers réels et comptes de test. |
| `d7eba66d` | Le Runner contrôle que le dessin du jeu est visible après une action. | Tests positifs et négatifs sous Chromium local. |
| `b6260427` | Un taux local à une feuille Excel prime sur le taux du classeur. | LibreOffice Calc a recalculé le total et le graphique après suppression de leurs valeurs mémorisées. |
| `33916439` | La traduction signale les libellés, images et SmartArt à relire sur les diapositives concernées. | Comparaison des rendus de fichiers réels dans LibreOffice. Traductions simulées. |
| `97423b36` | L’agent reçoit les écarts de mise en forme avant de terminer son travail dans PowerPoint. | Qwen Code local, réponses simulées. Une seule carte finale pour deux corrections successives. |
| `a788c41b` | Le lecteur PDF prévient quand des valeurs peuvent manquer sur une page de formulaire. | Lecture par page, sans modification de champ. |
| `7a9ec454` | Le chat conserve un parcours web en échec au message suivant, même si le modèle change de test. | [Essais et limites](measures/birdcloud-2026-12-14.md#corrections-sur-plusieurs-tours). Six scénarios enregistrés au maximum par projet. |
| `0edcfbbd` | [Rendus Excel et PowerPoint](measures/birdcloud-2026-12-14.md#graphiques-à-petites-valeurs) avec grands totaux, longues légendes et petites parts. | Contrôle dans LibreOffice, à confirmer dans Office. |
| `671e8f20` et `04a0e7ae` | L’Atelier rejoue le clic de la page secondaire sur la version enregistrée. Un délai dépassé conserve les erreurs déjà constatées. | Chromium local et modèle simulé, une page secondaire au plus. |
| `223a54ad` | Les suggestions non mesurées ne font plus disparaître la consommation de la réponse. | [Reprise du relevé](measures/birdcloud-2026-12-14.md#crédits-dans-la-console) sur PostgreSQL jetable. |
| `b63a6c99` et `0156d354` | [Une consommation mensuelle](#lire-le-suivi-mensuel) dans le chat et un budget par offre dans l’administration. | Forfaits fictifs. Cas tardif, incomplet et changement de compte contrôlés. |

### P0 · Fiabilité du travail livré

| Travail | État | Preuve ou suite |
|---|---|---|
| 01 · Reprendre après l’échec du modèle | **Test ciblé** | Après interruption, le [chat rouvre le projet enregistré](../tests/e2e/resume_saved.spec.js) et conserve les étapes. En CLI, un fichier Office validé avant une erreur de synthèse reste disponible. |
| 02 · Distinguer une modification refusée | **Test ciblé** | Testé sur lots Office. Renvoyer l’échec résiduel et préserver les autres fichiers. |
| 03 · Vérifier chaque action dans Chromium | **Test ciblé** | Chromium rejette une confirmation apparue dès la saisie et accepte celle du dernier clic, même après une attente finale. Rejouer les saisies et clics admissibles sur écran tactile à 360 px. Un contrôle absent reste à vérifier. |
| 04 · Corriger puis retester | **Test ciblé** | Dans le [chat web](../tests/test_code_path.py), changer le scénario après un échec ne valide plus la correction. Qwen Code reçoit aussi le détail des styles manquants dans la copie PowerPoint. Tests avec réponses simulées. L’Atelier distingue l’accueil et la page du panier sur la version enregistrée. |
| 05 · Afficher la bonne révision du site | **Test ciblé** | [Aperçu et ZIP](../tests/e2e/code_refresh.spec.js) contrôlés dans Chromium à 360 et 1 280 px. Après deux rechargements, une édition manuelle et une suppression, la carte courante livre la dernière version, les cartes historiques gardent la leur. Le compteur fonctionne aussi depuis le ZIP extrait. |
| 06 · Éviter les sauts de page | **Test ciblé** | Testé en ralentissant le chargement du compte et des raccourcis. Contrôler les largeurs intermédiaires. |
| 07 · Préserver la saisie | **Test ciblé** | Quand une offre ou un modèle change, le sélecteur conserve le texte et la pièce jointe. L’utilisateur choisit à nouveau avant toute transmission. |
| 08 · Relier chaque preuve au fichier | **Test ciblé** | Testé pour les aperçus Office. Vérifier ensemble le fichier, l’action, les contrôles et les pages dans leur ordre. Retirer un aperçu périmé tout en laissant le fichier valide accessible. |
| 09 · Refuser les faux succès | **Test ciblé** | Testé sur un rendu partiel et des pages altérées. Vérifier séparément le recalcul Excel et les graphiques dans leur application native. |
| 10 · Réduire les boucles | **Test ciblé** | Testé. Distinguer commande, répertoire, test en échec et expiration du délai. Réinitialiser le compteur après succès et prendre en compte une nouvelle consigne. Étendre cette méthode aux outils hors terminal. |

### P0 · Accès, consommation et confidentialité

| Travail | État | Preuve ou suite |
|---|---|---|
| 11 · Un compte, une consommation mensuelle | **Test ciblé** | [Barre mensuelle](../tests/e2e/monthly_badge.spec.js) dans le chat, détail à la demande. Contrôles sur compte fictif, actualisation après envoi, réponse pour un autre compte et déconnexion. Les estimations ne déclenchent aucun prélèvement. Les [comptes](../tests/e2e/admin_subscriptions.spec.js) et les [offres](../tests/e2e/admin_plan_models.spec.js) suivent la même enveloppe. Un relevé tardif déclenche une seconde lecture. |
| 12 · Vérifier les droits à chaque envoi | **Test ciblé** | [De l’offre au chat](../tests/test_catalogue_chat.py), le serveur relit le forfait, le modèle et la version de prix. Accès refusé si la sélection est périmée ou le budget épuisé. Identités et inférence simulées. |
| 13 · Garder le tarif de départ | **Test ciblé** | Testé en PostgreSQL. Une hausse ne réévalue pas une requête en cours. |
| 14 · Éviter les doubles décomptes | **Test ciblé** | Six écritures concurrentes, reconnexion à un flux et reçus cumulatifs. Le compteur accepte une reprise après interruption au moment de la confirmation et la compte une seule fois, même si l’accusé de réception se perd. Le [reçu des suggestions](../tests/test_usage_suggestions.py) reste distinct quand leur coût est inconnu. |
| 15 · Compter les images | **Test ciblé** | Le compte affiche un seul pourcentage mensuel, images comprises. Le [test du chat avec PostgreSQL](../tests/test_monthly_chat_image_sql.py) vérifie un débit unique pour les jetons et l’image, même à tarif réduit et après reconnexion. |
| 16 · Distinguer estimations et relevés | **Partiel** | Testé sur compteurs absents ou invalides. Rapprocher les sorties inconnues des relevés des fournisseurs. La part mesurée reste visible si les suggestions ne sont pas chiffrées. |
| 17 · Évaluer les coûts de l’Atelier | **Partiel** | Un essai en VM privée a duré 66,9 s, dont 10,1 s avant disponibilité et 33,95 s pour les interactions du jeu. Reste à mesurer les ressources consommées et le coût facturé par profil, y compris en cas d’échec. |
| 18 · Réserver avant une opération | **Partiel** | [Protocole testé sous PostgreSQL](../tests/test_cloud_reservations_sql.py) pour les réservations concurrentes et leur clôture. Il reste à raccorder le serveur et à vérifier le solde de deux sessions simultanées en production. |
| 19 · Tester la clôture du mois | **Partiel** | Changement de mois UTC et aller-retour Free → Premium → Free contrôlés sous PostgreSQL. Restent le prorata, les avoirs, le renouvellement et la résiliation. |
| 20 · Préparer la mise en service | **À engager** | À valider. Comptes pilotes, politique de conservation et suppression des reçus, change réel, taxes, rapprochement et procédure de retour arrière. |

### P0 · Poste de travail et entreprise

| Travail | État | Preuve ou suite |
|---|---|---|
| 21 · Limiter les clés au serveur choisi | **Test ciblé** | [Secret HTTP](../tests/test_atelier_api_secret.py) injecté côté serveur pour une demande explicite sur une URL HTTPS exacte. Refus des redirections, révocation contrôlée. Tester le mode local strict. |
| 22 · Isoler deux projets et deux comptes | **Partiel** | [Routage par offre](../tests/test_project_runner.py), restauration du propriétaire et refus après changement de compte. Le relais fonctionne sans npm ni PyPI sur une VM privée réelle. Tester la révocation en cours d’écriture et étendre aux connecteurs et serveurs MCP. |
| 23 · Lier un appareil | **À engager** | À construire. Défi unique, approbation du compte, accès limité, révocation et test sur deux appareils. |
| 24 · Relayer les modèles BirdCloud | **À engager** | À construire. Catalogue filtré et requête sortante authentifiée, quotas et journal communs au web. |
| 25 · Installer l’Atelier local | **À engager** | À construire. Même contrat de fichiers, exécution et vérification. Mesurer les écarts sur Linux, Windows et macOS. |
| 26 · Protéger les documents | **Partiel** | Testé sur la commande installée. Afficher hors ligne la destination, les noms et les tailles avant envoi. Détecter un fichier modifié pendant la copie. Le filtrage du contenu sensible reste à construire. |
| 27 · Partager un projet sans secrets | **À engager** | À construire. Les autorisations sont propres au compte, limitées au projet et révocables. |
| 28 · Piloter les équipes | **À engager** | À qualifier. Connexion unique, groupes, politiques de modèles, résidence des données, rétention et export des preuves. |
| 29 · Planifier les missions | **À engager** | À construire. Budget, délai, annulation et verrous de fichier partagés entre les tâches d’un même dossier. |
| 30 · Prévenir les actions irréversibles | **Partiel** | Étendre les validations à la modification des fichiers originaux, aux envois et aux publications. Tester le refus et la révocation pendant une mission. |

### P0 · Bureau et parcours utilisateur

| Travail | État | Preuve ou suite |
|---|---|---|
| 31 · Propager une correction | **Test ciblé** | [Dossier sur trois tours](../tests/test_office_bench_turns.py). Le transport passe de 89 à 102 puis 96 k€. Fichiers Excel, Word et PowerPoint rouverts, total de 235 k€ et dépassement de 10 k€ repris dans le brouillon de courriel. Les six versions antérieures sont intactes. Modèle simulé, aucun envoi. [Classeur vers présentation](../tests/test_excel_to_presentation.py) après recalcul. Le graphique reçoit une copie des données. |
| 32 · Traduire sans redessiner | **Test ciblé** | [Présentation mixte](../tests/test_translate_deck_review.py) rouverte, notes et tableau traduits, position des objets et données du graphique conservées. Les éléments non traduits sont signalés. Pour SmartArt, seule la référence XML a été testée. |
| 33 · Rendre le classeur calculable | **Partiel** | [Taux locaux](../tests/test_excel_scoped_names.py) et série du graphique recalculés après deux modifications. LibreOffice retrouve 70 puis 110. Vérifier Excel, les tableaux croisés et les feuilles masquées. Le [rendu Calc](../tests/test_excel_native_charts.py) conserve les totaux et les 24 barres sur la page du graphique. [Dix-sept types de graphiques](../tests/test_excel_chart_api.py) rouverts après deux modifications. |
| 34 · Livrer une présentation éditable | **Partiel** | [20 thèmes et 3 compositions de couverture](../tests/test_birddeck_cover_styles.py). [Deux changements de palette](../tests/test_native_deck_themes.py) conservent les photos, les notes et les graphiques. [Le fond reste derrière les objets](../tests/e2e/native_layers.spec.js). Le [contrôle de livraison](../scripts/check_office_delivery.py) rouvre le fichier après deux retouches. Reste à vérifier les masques et les objets natifs dans PowerPoint Windows. |
| 35 · Réviser un PDF | **Partiel** | [Le chat](../tests/test_pdf_translation.py) conserve le recadrage et la rotation des PDF modifiables. Pour un original signé compatible, il crée une copie traduite non signée et vérifie les zones avant livraison. Les formulaires interactifs et la relecture linguistique restent à traiter. |
| 36 · Valider une application | **Partiel** | Le Runner local a reproduit la panne de la touche Entrée, avec un clic fonctionnel. Les deux passent après correction. Le jeu rejette les animations masquées. En VM privée, score, Espace et caméra passent sur une scène WebGL, avec et sans accès aux registres. Confirmer en environnement partagé puis tester une interruption réseau pendant le jeu. Le [contrôle de la page secondaire](../tests/test_atelier_page_answer.py) bloque une conclusion positive si un clic échoue. |

### P1 · Choix des modèles et comparaison des agents

| Travail | État | Preuve ou suite |
|---|---|---|
| 37 · Choisir le modèle au moindre coût utile | **À engager** | À expérimenter sur le même corpus. Proposer le modèle admissible le moins coûteux qui passe les contrôles. L’utilisateur garde le choix. |
| 38 · Réutiliser les procédures validées | **À engager** | À construire. Capturer les étapes d’une tâche réussie avec ses preuves, supprimer les données du client et faire approuver la procédure avant partage. |
| 39 · Tester la régression par version | **Partiel** | 409 scénarios hors ligne réussis, soit 923 variantes, sur le lot du 15 décembre. Reste à automatiser le contrôle de livraison pour chaque changement de modèle, d’outil ou de client. |
| 40 · Comparer en aveugle | **Partiel** | Agrégateur testé sur données synthétiques. Même modèle et mêmes limites, puis configurations optimales de chaque produit dans un second essai. Publier les cas en échec, coût complet et délai au 95e centile. |

Voir les études de [huit agents de code](AGENTS_CODE.md), des [assistants de bureau](AGENTS_BUREAU.md), de [Hermes sur Office](HERMES_OFFICE.md) et de [Hermes et Qwen sur les environnements](ATELIER_CLOUD.md), ainsi que la [sélection des modèles](MODELES_OUVERTS.md). Aucune supériorité mesurée n’est revendiquée.

## Tarification proposée

Le client voit le prix du forfait et **un seul pourcentage consommé ce mois-ci**. Le texte, les créations et les retouches BirdImage utilisent la même enveloppe. Les crédits et les coûts fournisseurs servent au calcul dans l’administration. Ce suivi ne déclenche aucun paiement.

| Offre | Prix indicatif TTC par compte | Crédits inclus par mois |
|---|---|---|
| Découverte | 0 € | 0,07 |
| Essentiel | 12 €/an, soit 1 € par mois | 0,43 |
| Plus | 4 €/mois | 2,16 |
| Premium | 15 €/mois | 10,80 |
| Max | 89 €/mois | 80,00 |

Les montants du tableau reprennent la grille publiée en version 9. La version publiée détermine les débits et les enveloppes. Les droits dépendent de l’offre attribuée au compte.

### Recharge et marge par usage

Hors abonnement, **1 crédit Bird correspond à 1 € TTC**. Avec 20 % de TVA, le revenu HT d’un usage est son débit en crédits divisé par 1,20. La marge brute vaut `(revenu HT − coût fournisseur HT) ÷ revenu HT`. Elle exclut les autres charges de l’entreprise. La console peut suggérer un débit de trois fois le coût pour viser 60 % de marge. Cette indication laisse l’administrateur libre d’enregistrer un autre prix, même à perte. Les montants doivent rester positifs et respecter le format de la grille.

**Bird35B.** Depuis la version 8, les deux routes appliquent le même tarif de sortie. Les tarifs d’entrée et d’entrée en cache restent inchangés.

| Fournisseur | Coût HT par million de jetons de sortie | Débit retenu | Revenu HT en recharge | Marge brute |
|---|---|---|---|---|
| Inference Endpoint | 0,36 € | 0,90 crédit | 0,75 € | 52 % |
| Hugging Face | 0,36 € | 0,90 crédit | 0,75 € | 52 % |

Le résultat brut atteint 0,39 € par million de jetons de sortie. Les valeurs ont été vérifiées en base sur les deux routes. Aucun paiement n’est déclenché.

### Marge par forfait

Le [calcul de la console](../birds/web/admin/cloud-margin.js) part du prix mensuel TTC du forfait et du nombre de crédits inclus. Pour chaque usage accessible, il divise le coût fournisseur HT par le débit en crédits dans la même unité. Il compare séparément l’entrée, l’entrée en cache, la sortie et, lorsque l’offre le permet, la création et la retouche au [tarif BirdImage actif](COUT_IMAGES.md#tarifs-configurables).

À pleine consommation, le coût maximal estimé est le nombre de crédits inclus multiplié par le plus élevé de ces rapports. Le calcul utilise une seule fois l’enveloppe mensuelle. Le revenu HT vaut le prix mensuel TTC divisé par 1,20. La marge brute estimée vaut `1 − coût maximal estimé ÷ revenu HT`. La consommation réelle dépend de la répartition des usages du compte. Si un tarif manque, l’estimation reste partielle. Pour Découverte, seul le coût peut être estimé puisque le revenu est nul.

### Modèles tiers et droits des comptes

La [sélection de deux modèles Apache 2.0](../deploy/catalogue/hf-apache-2026-12-14.json) comprend [GPT-OSS 120B](https://huggingface.co/openai/gpt-oss-120b) et [Qwen3.5 397B](https://huggingface.co/Qwen/Qwen3.5-397B-A17B). Les deux routes utilisent DeepInfra via Hugging Face. Elles acceptent les outils. Qwen accepte aussi des images en entrée. Les tarifs et capacités ont été vérifiés au catalogue le 14 décembre. Les essais hors ligne ne mesurent pas la disponibilité ni la qualité en production.

Dans **Admin → Modèles**, sélectionner un seul fournisseur pour Bird35B, Inference Endpoint ou Hugging Face. Dans **Admin → Abonnements**, choisir les modèles externes directement sur chaque offre et valider la liste. Une modification concurrente impose une relecture. Le générateur birdimage a sa propre catégorie.

La clé dédiée est prioritaire. Seuls les deux couples exacts identifiant et route validés par le serveur peuvent utiliser la clé HF générale sur BirdCloud en production. `BIRD_CATALOGUE_SHARED_HF=0` désactive ce partage. Une route personnalisée exige une clé dédiée. Aucun changement de fournisseur après refus.

**Admin → Générateurs d’image** regroupe l’état de birdimage, les coûts de génération et de retouche et l’accès aux réglages. Le chat hébergé réserve ces deux actions aux offres payantes, dans les limites du forfait et du service. L’analyse d’une pièce jointe dépend du modèle de chat. Elle ne déclenche pas de création d’image.

Le [script de rapprochement](../deploy/catalogue/align-birdcloud-plans.sql) vérifie les prix publiés et les échéances avant de créer les définitions manquantes Essentiel, Plus et Max. Les comptes suivis au mois utilisent leurs crédits. La limite visiteur reste fixée à deux messages par jour.

La publication établit la grille indicative. L’attribution d’un profil aux comptes est une opération séparée. Pour choisir un modèle externe dans le chat, il faut un compte autorisé, une configuration valide et une offre avec du budget. Une révision de la grille oblige à revérifier ce choix. Le suivi mensuel seul ne réserve pas les fonds et ne règle aucun paiement.

### Lire le suivi mensuel

| Question | Où regarder | Règle |
|---|---|---|
| Quelle part ai-je utilisée ? | Chat → forfait → Compte | Un seul pourcentage mensuel. Les images font partie du total. Le nom et le prix du forfait restent visibles. |
| Combien de crédits sont inclus ? | Administration → Abonnements → Ajuster les crédits | Le budget appartient à la grille publiée. Changer les crédits conserve le prix du compte et les accès. La valeur TTC par crédit inclus dépend du prix du forfait et de son enveloppe. |
| Pourquoi ce montant ? | Administration → Comptes → Détails | La part consommée dépend des entrées, des entrées en cache, des sorties et des images. Les tarifs sont propres à chaque modèle. Une retouche ou une image est incluse une seule fois. |
| Que signifie une mesure partielle ? | Détails du compte | Seuls les montants mesurés sont connus. Un relevé absent ou incompatible avec l’offre ne vaut jamais zéro. |
| Quelle limite peut bloquer le chat ? | Administration → Abonnements | Avec le suivi mensuel actif, le chat hébergé vérifie le solde exact avant chaque nouvel appel, y compris pour Bird35B en choix automatique. À épuisement, le serveur répond `429 monthly_limit_reached`. Relire une réponse déjà produite reste possible. |

Avec le suivi mensuel BirdCloud, les comptes utilisent leur enveloppe de crédits. Les anciens champs de messages et de missions sont ignorés. L’essai sans compte autorise deux demandes au modèle par jour. Pour un tableau de bord traité intégralement par le serveur sans modèle, [la réservation est restituée](QUOTAS.md#déroulé-dun-tour). Une installation sans suivi mensuel conserve sa politique quotidienne. Le chat temporaire et Office suivent le budget du compte. Sans solde vérifié ou tarif exploitable, la nouvelle demande est suspendue et le brouillon reste disponible. Les mesures incomplètes peuvent sous-estimer les coûts. Un contrôle à l’entrée ne réserve pas le coût final de deux demandes simultanées. Le protocole expérimental de réservation reste à intégrer avant facturation réelle.

## Exploitation du catalogue

1. Sur une base de recette isolée disposant des migrations de comptes et de forfaits, appliquer dans l’ordre les migrations du 14 décembre 2026 à 16 h, 18 h 10, 18 h 20, 20 h, 20 h 10, 22 h 30 et [22 h 40](../deploy/supabase/migrations/20261214224000_birdcloud_advisory_margin.sql). La dernière permet d’enregistrer le montant exact d’une image vendue à perte. Une nouvelle révision privée conserve l’historique tarifaire existant. Aucun contrat client ni solde API n’est converti.
2. Dans **Admin → Abonnements**, ajuster les coûts, le palier minimal de chaque modèle et les prix. Consulter la marge indicative puis publier explicitement le catalogue. Affecter séparément les offres de compte correspondantes. Les identifiants se trouvent dans la grille. Ne pas réutiliser un identifiant personnalisé sans contrôler ses droits.
3. Le suivi mensuel s’active avec `BIRD_MONTHLY_TRACKING` ou `BIRD_CLOUD_METERING`. Le serveur propose les modèles externes après authentification si la clé, les droits et le budget le permettent. Pour Bird35B, valider en recette le choix automatique et le routage avec `BIRD_MODEL_CHOICE` et `BIRD_CLOUD_METERING`. Vérifier dans les deux cas que le dernier solde positif permet encore une demande et qu’un solde nul bloque la suivante.
4. Le [profil Atelier Max](ATELIER_MAX.md) est activé séparément. La cible de 8 Go et quatre commandes parallèles dans une machine concerne le relais de code compatible. Elle ne s’étend pas à quatre conversations ou quatre inférences simultanées. Vérifier sur une machine de recette avant de commercialiser cette capacité.
5. Conserver le fonctionnement antérieur tant que les tests ne sont pas concluants. Pour revenir en arrière désactiver les options du profil Max et du suivi puis restaurer le choix de modèles du déploiement. Conserver l’historique versionné. Vérifier les autorisations de l’utilisateur après reconnexion.

## Comment mesurer l’avance de Bird

Le premier cas demande de rectifier une dépense de transport à 102 k€ au deuxième échange. Les montants attendus après correction sont 225 k€ de budget, 241 k€ de dépenses et 16 k€ de dépassement. Le classeur doit conserver ses formules et sa feuille masquée. Les deux synthèses doivent reprendre ces chiffres sans divulgation de la feuille masquée.

```sh
python -I scripts/bench_office_delivery.py make /tmp/mission
# Fournir budget.xlsx et 01.txt, puis 02.txt dans la même conversation.
# Recueillir uniquement les livrables finaux dans un répertoire distinct.
python -I scripts/bench_office_delivery.py score /tmp/livraison
```

Le deuxième cas demande d’ajouter une remise à une application de devis. Le test Playwright ajoute deux articles, vérifie les calculs, recharge la page, supprime une ligne et vérifie à nouveau les montants à 360 et 1 280 px. Il pénalise une interface figée ou la perte de données. Le test d’exemple utilise une application synthétique. Il reste à faire produire les applications par les agents à comparer.

Exécuter le contrôle du code tiers uniquement dans une machine jetable hors ligne, sans secrets, avec livraison en lecture seule et limites de temps et de ressources. L’option `--isolated` confirme que cette isolation existe déjà. Elle ne la met pas en place.

```sh
node scripts/bench_code_delivery.cjs make /tmp/mission-code
# Envoyer les deux consignes successivement, puis récupérer les fichiers statiques finaux.
node scripts/bench_code_delivery.cjs score /tmp/livraison-code --isolated
```

Comparer le taux de dossiers intégralement corrects, le coût total divisé par le nombre de dossiers réussis, le délai médian et le taux de faux succès. Compter aussi les dossiers sans résultat. Un doublon, une fuite détectée ou un fichier illisible invalide la livraison Office. Compléter le contrôle automatique par une revue humaine de la conversation et des rendus. Les tests du correcteur utilisent des fichiers synthétiques. Aucun classement entre produits n’en découle.

### Essai comparatif en aveugle

Avant le premier essai, préparer la grille avec `python -I scripts/compare_deliveries.py init --trials 3 > paires.json`. Décrire le modèle et sa révision dans `protocol.model`. Documenter les budgets, outils, durées et droits identiques dans `protocol.limits`. Conserver cette première grille séparément. Alterner l’ordre de passage. Pour chaque répétition, démarrer une conversation neuve par agent. Conserver la première livraison et la correction, puis noter la version finale après les deux consignes.

Pour chaque essai, enregistrer les côtés anonymes A et B. Le rapporteur garde la correspondance secrète jusqu’à la fin de la revue.

| Champ | Mesure |
|---|---|
| `state` et `report` | `scored` et rapport JSON intégral du correcteur local de protocole 2, même en cas d’échec. En cas de dépassement ou d’absence de fichier évaluable, `timeout` ou `no_delivery` et `null`. Si le correcteur lui-même tombe en panne, le réparer avant d’évaluer la même livraison. |
| `ms` et `cost_eur_micros` | Temps total en millisecondes et coût complet en millionièmes d’euro, outils, machine et nouvelles tentatives inclus. Un coût inconnu impose d’attendre le relevé. |
| `claimed_success` | Vrai si l’agent présente le travail demandé comme terminé. Un accusé de réception ne suffit pas. |
| `review_passed` | Vrai uniquement après contrôle humain en aveugle des deux réponses, de l’original, des livrables et du rendu. Vérifier la lisibilité, les éléments modifiables, la cohérence des chiffres, les données confidentielles et l’absence de modifications hors demande. Faux si la livraison manque. |

Exécuter `python -I scripts/compare_deliveries.py score paires.json`. Chaque réussite exige les contrôles du format et la revue humaine. Le taux de faux succès rapporte les annonces de réussite injustifiées à toutes les tentatives. Le coût par succès inclut les échecs et reste indéfini sans réussite. Le délai au 95e centile inclut les interruptions. La grille vérifie la cohérence des rapports fournis, sans authentifier les mesures. Avant de communiquer un avantage, étendre les deux cas publics à des variantes inédites et vérifier que l’écart se maintient sur les mêmes tâches en entreprise.

## Références de conception

- [Hermes Agent](https://hermesagent.com/docs/user-guide/features/tool-search) permet de découvrir les outils selon le besoin. Son [guide Ollama](https://hermesagent.com/docs/guides/local-ollama-setup) et [OpenClaw](https://github.com/openclaw/openclaw/blob/main/docs/providers/ollama.md) motivent le contrôle des capacités réelles du serveur. [Qwen Code](https://github.com/QwenLM/qwen-code) sert de référence pour les extensions et la délégation.
- [ONLYOFFICE](https://github.com/ONLYOFFICE/DesktopEditors) pour le poste de travail, [Copilot dans PowerPoint](https://support.microsoft.com/en-us/powerpoint/copilot/create-a-new-presentation-with-copilot-in-powerpoint) pour les modèles graphiques, [ChatGPT dans Excel](https://chatgpt.com/apps/spreadsheets/) pour les cellules modifiées et [Claude dans Microsoft 365](https://claude.com/resources/articles/collaborate-with-claude-across-excel-powerpoint-word-and-outlook) pour les dossiers impliquant plusieurs applications.
- [SpreadsheetBench](https://github.com/RUCKBReasoning/SpreadsheetBench), [OfficeBench](https://github.com/zlwang-cs/OfficeBench) et [GDPval](https://huggingface.co/datasets/openai/gdpval) pour élargir le test à des tâches variées. Les comparaisons restent à exécuter.
