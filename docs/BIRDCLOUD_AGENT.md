# Bird 35, Bird 4 et leurs usages

Bird fournit deux modèles adaptables aux exemples d’une entreprise. **Bird 35** peut comparer plusieurs devis, justifier les écarts et préparer une synthèse. **Bird 4** est le modèle compact pour des tâches ciblées comme extraire un montant ou réécrire un courriel.

**Bird Agent** utilise un modèle pour agir sur les documents et le code. **BirdCloud** héberge cet agent et gère ses accès. L’agent installé utilise le même moteur avec un choix d’outils plus restreint. Il peut aussi utiliser d’autres modèles compatibles.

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

Une instance dédiée et un affinage des modèles Bird sont possibles sur devis. Bird Factory est une route hébergée distincte du modèle Bird 35 affiné. Le mode installé ne bascule pas automatiquement vers BirdCloud. Les extraits de documents envoyés au serveur de modèle restent soumis à sa politique de traitement.

### Contrat commun

Un changement de mode d’hébergement doit conserver les règles de révision, de correction et de validation des résultats. Les tests de parité appliquent deux corrections successives au même Word sur les profils hébergé et compact. Ils contrôlent le titre, le tableau et l’original, puis vérifient que le résumé exclut un graphique inventé par le modèle simulé. La commande compacte travaille sur les fichiers explicitement fournis. Le dépôt contient aussi le serveur web de Bird.

Pour le code, la vérification d’un rendu et la réussite d’un parcours sont deux observations distinctes. Les résultats d’un test de clic échoué restent visibles avec les captures. Un délai dépassé ne justifie pas à lui seul de modifier le code.

## Architecture cible

**L’abonnement choisit qui finance l’inférence. Le projet choisit où s’exécutent les outils.** Le même moteur BirdAgent doit fonctionner dans les deux cas. Un utilisateur peut donc confier le calcul à BirdCloud et garder le classeur, ses versions et ses accès sur son poste.

| Parcours | Agent et outils | Modèle | État vérifié |
|---|---|---|---|
| BirdCloud | Agent hébergé. Atelier isolé quand le relais et le modèle l’autorisent. | Modèle autorisé par le compte. | Routage et solde simulés en local. La machine Max a été testée avec un fournisseur simulé. |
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

**Point du 14 décembre 2026.** Les essais couvrent un formulaire dont le dernier bouton est inactif, une présentation dont seules 30 diapositives sur 31 ont été rendues et une commande qui échoue pour une nouvelle raison. Bird doit distinguer ces trois situations pour décider de corriger, de poursuivre les contrôles ou de signaler ce qui manque.

**Trois validations prioritaires**

1. Rejouer le même formulaire sur le service partagé et dans un Atelier privé, à 1 280 et 360 px. Garder la mention « à vérifier » si le navigateur ne renvoie pas la preuve du dernier geste.
2. Modifier deux fois le montant source dans Excel. Vérifier le total recalculé, le graphique, la note Word et la diapositive après réouverture. Confirmer que le chat livre une seule copie de chaque document demandé.
3. Vérifier le choix du serveur et des fichiers sans connexion avec `bird-agent run --dry-run`, puis tester l’appairage et la révocation dès que le relais BirdCloud sera disponible.

Les résultats ci-dessous concernent la branche de travail. « Testé » précise le périmètre des essais. « À valider » désigne un essai à mener avant de s’engager commercialement.

### P0 · Fiabilité du travail livré

| Travail | Preuve ou suite |
|---|---|
| 01 · Reprendre après l’échec du modèle | Testé en CLI. Un fichier Office validé avant une erreur de synthèse reste disponible. |
| 02 · Distinguer une modification refusée | Testé sur lots Office. Renvoyer l’échec résiduel et préserver les autres fichiers. |
| 03 · Vérifier chaque action dans Chromium | Testé dans Chromium. Sur un formulaire à plusieurs étapes, comparer le résultat juste avant et après le dernier clic. Rejouer les saisies et clics admissibles sur écran tactile à 360 px. Un contrôle absent reste à vérifier. |
| 04 · Corriger puis retester | Testé avec Qwen Code et Chromium, modèle simulé. Conserver les échecs si l’agent affaiblit l’assertion. |
| 05 · Afficher la bonne révision du site | Régression de référence sur un changement CSS seul. Vérifier la réouverture, les suppressions volontaires et la version réellement livrée. |
| 06 · Éviter les sauts de page | Testé en ralentissant le chargement du compte et des raccourcis. Contrôler les largeurs intermédiaires. |
| 07 · Préserver la saisie | Testé sur changement de tarif. Aucune retransmission automatique vers une autre route. |
| 08 · Relier chaque preuve au fichier | Testé pour les aperçus Office. Vérifier ensemble le fichier, l’action, les contrôles et les pages dans leur ordre. Retirer un aperçu périmé tout en laissant le fichier valide accessible. |
| 09 · Refuser les faux succès | Testé sur un rendu partiel et des pages altérées. Vérifier séparément le recalcul Excel et les graphiques dans leur application native. |
| 10 · Réduire les boucles | Testé. Distinguer commande, répertoire, test en échec et expiration du délai. Réinitialiser le compteur après succès et prendre en compte une nouvelle consigne. Étendre cette méthode aux outils hors terminal. |

### P0 · Accès, consommation et confidentialité

| Travail | Preuve ou suite |
|---|---|
| 11 · Un compte, une consommation mensuelle | Simulation. Les modèles partagent un budget par compte. L’utilisateur voit un pourcentage. |
| 12 · Vérifier les droits à chaque envoi | Testé sur changement de forfait, solde épuisé, modèle désactivé et ancienne grille. |
| 13 · Garder le tarif de départ | Testé en PostgreSQL. Une hausse ne réévalue pas une requête en cours. |
| 14 · Éviter les doubles décomptes | Testé sur six écritures concurrentes, reconnexion à un flux et reçus cumulatifs. |
| 15 · Compter les images | Estimation sur sorties validées. Les images lues passent déjà dans l’entrée du modèle. |
| 16 · Distinguer estimations et relevés | Testé sur compteurs absents ou invalides. Rapprocher les sorties inconnues des relevés des fournisseurs. |
| 17 · Évaluer les coûts de l’Atelier | À mesurer. Durée, mémoire, stockage, trafic, attente, reprise et coût d’une tâche ratée par profil. |
| 18 · Réserver avant une opération | À construire avant vente. Sérialiser les réservations concurrentes, plafonner la consommation et solder ou libérer les réservations abandonnées. |
| 19 · Tester la clôture du mois | Frontière UTC testée. Valider prorata, changement de forfait, avoir, renouvellement et annulation. |
| 20 · Préparer la mise en service | À valider. Comptes pilotes, politique de conservation et suppression des reçus, change réel, taxes, rapprochement et procédure de retour arrière. |

### P0 · Poste de travail et entreprise

| Travail | Preuve ou suite |
|---|---|
| 21 · Limiter les clés au serveur choisi | Testé sur le client. Vérifier le refus des redirections, les variables sans destination et le mode local strict. |
| 22 · Isoler deux projets et deux comptes | Testé sur des projets homonymes et la reprise. Étendre aux connecteurs et serveurs MCP. |
| 23 · Lier un appareil | À construire. Défi unique, approbation du compte, accès limité, révocation et test sur deux appareils. |
| 24 · Relayer les modèles BirdCloud | À construire. Catalogue filtré et requête sortante authentifiée, quotas et journal communs au web. |
| 25 · Installer l’Atelier local | À construire. Même contrat de fichiers, exécution et vérification. Mesurer les écarts sur Linux, Windows et macOS. |
| 26 · Protéger les documents | Testé sur la commande installée. Afficher hors ligne la destination, les noms et les tailles avant envoi. Détecter un fichier modifié pendant la copie. Le filtrage du contenu sensible reste à construire. |
| 27 · Partager un projet sans secrets | À construire. Les autorisations sont propres au compte, limitées au projet et révocables. |
| 28 · Piloter les équipes | À qualifier. Connexion unique, groupes, politiques de modèles, résidence des données, rétention et export des preuves. |
| 29 · Planifier les missions | À construire. Budget, délai, annulation et verrous de fichier partagés entre les tâches d’un même dossier. |
| 30 · Prévenir les actions irréversibles | Étendre les validations à la modification des fichiers originaux, aux envois et aux publications. Tester le refus et la révocation pendant une mission. |

### P0 · Bureau et parcours utilisateur

| Travail | Preuve ou suite |
|---|---|
| 31 · Propager une correction | Banc logistique disponible. Corriger le même chiffre deux fois et rouvrir le classeur, la note Word, les diapositives et le courriel en brouillon. Aucun envoi. |
| 32 · Traduire sans redessiner | Tester tableaux, images, graphiques et notes. Comparer les rendus et signaler les éléments non modifiables. |
| 33 · Rendre le classeur calculable | Modifier une cellule source et contrôler la propagation aux formules et au graphique. Comparer les résultats dans Excel et LibreOffice avec plages nommées, tableaux croisés et feuilles masquées. |
| 34 · Livrer une présentation éditable | Préserver le masque et les objets natifs. Relire chaque page à l’échelle réelle et contrôler les contrastes et débordements. |
| 35 · Réviser un PDF | Distinguer pages OCR, texte, champs de formulaire et images. Rouvrir le PDF et vérifier les champs ciblés. |
| 36 · Valider une application | Dernier clic et parcours tactiles ciblés testés localement. Étendre aux contrôles de jeu après le démarrage, à la persistance et à une interruption réseau. |

### P1 · Choix des modèles et comparaison des agents

| Travail | Preuve ou suite |
|---|---|
| 37 · Choisir le modèle au moindre coût utile | À expérimenter sur le même corpus. Proposer le modèle admissible le moins coûteux qui passe les contrôles. L’utilisateur garde le choix. |
| 38 · Réutiliser les procédures validées | À construire. Capturer les étapes d’une tâche réussie avec ses preuves, supprimer les données du client et faire approuver la procédure avant partage. |
| 39 · Tester la régression par version | Rejouer après chaque changement de modèle, d’outil ou de client. Rejeter toute fuite, perte d’original ou faux succès critique. |
| 40 · Comparer en aveugle | Agrégateur testé sur données synthétiques. Même modèle et mêmes limites, puis configurations optimales de chaque produit dans un second essai. Publier les cas en échec, coût complet et délai au 95e centile. |

Voir les études de [huit agents de code](AGENTS_CODE.md), des [assistants de bureau](AGENTS_BUREAU.md), de [Hermes sur Office](HERMES_OFFICE.md) et de [Hermes et Qwen sur les environnements](ATELIER_CLOUD.md), ainsi que la [sélection des modèles](MODELES_OUVERTS.md). Aucune supériorité mesurée n’est revendiquée.

## Tarification proposée

Document interne. L’utilisateur voit son tarif et sa consommation mensuelle en pourcentage. Les unités internes restent dans la console. L’accès effectif est l’intersection des droits du compte, de la marge validée, des routes configurées et de leur disponibilité.

| Formule | Prix TTC par compte | Modèles ajoutés au palier précédent | Marge directe estimée |
|---|---|---|---|
| Découverte | 0 € | Bird Factory | Coût simulé de 0,032 € |
| Essentiel | 1 €/mois payé 12 € par an | Bird Full | 74,26 % |
| Plus | 4,50 €/mois | GPT-OSS 120B et DeepSeek V4.1 Flash | 67,76 % |
| Premium | 17,90 €/mois | Qwen3 Coder et Qwen3 VL | 70,21 % |
| Max | 95 €/mois | DeepSeek V4 Pro et MiMo V2.6 Pro | 61,25 % |
| À la demande | Recharge minimale de 5 € | Selon les prix publiés | 61,36 % au minimum de recharge |

Hypothèses de simulation. TVA 20 %, un dollar pour un euro, frais de 2,2 % du TTC et 0,25 € par paiement. Le coût d’exploitation réservé vaut 10 % du HT à la demande et respectivement 0,02 €, 0,10 €, 0,50 €, 2 € et 15 € par compte et par mois sur les abonnements. Le coût de l’inférence à pleine consommation prend le rapport achat/vente le plus défavorable sur les entrées, sorties et entrées en cache. Pour 900, 60, 30, 10 et 1 comptes, la simulation donne 60,92 % de marge. Avec les mêmes plafonds d’usage et une hausse de 5 % du coût d’inférence, la marge simulée passe à 60,19 %. À +10 %, elle passe sous le seuil de 60 %. Ce résultat dépend du prix des fournisseurs et du coût effectif des machines. Les 60 % sont un seuil de publication sur hypothèses, sans garantie de marge réalisée.

Les [images générées et retouchées](COUT_IMAGES.md) utilisent les unités signalées ou la résolution produite, à raison de 0,02 $ ou 0,03 $ par mégapixel sur les routes de référence. Une image déjà incluse dans les jetons d’entrée ne reçoit aucun surcoût de génération. Le serveur applique un coefficient interne de six aux estimations de création et de retouche. Les coûts inconnus restent signalés. Il faut encore mesurer les coûts réels de Bird Full, l’infrastructure et les effets de change.

## Exploitation du catalogue

1. Sur une base de recette isolée disposant des migrations de comptes et de forfaits, appliquer dans l’ordre les migrations du 14 décembre 2026 à 16 h, 18 h 10 et 18 h 20. Une nouvelle révision privée conserve l’historique tarifaire existant. Aucun contrat client ni solde API n’est converti.
2. Dans **Admin → Abonnements**, ajuster les coûts, le palier minimal de chaque modèle et les prix. Vérifier la marge puis publier explicitement le catalogue. Affecter séparément les offres de compte correspondantes. Les identifiants se trouvent dans la grille. Ne pas réutiliser un identifiant personnalisé sans contrôler ses droits.
3. Activer les profils choisis et leurs clés dédiées sur le serveur de recette. Activer `BIRD_MODEL_CHOICE=1` et `BIRD_CLOUD_METERING=1` uniquement après validation de la grille, des comptes et des tests de bout en bout. La simulation impose les accès et limite les requêtes à solde positif. Aucun moyen de paiement n’est débité.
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
