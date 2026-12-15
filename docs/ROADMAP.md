# Feuille de route

## Suivi du 15 décembre 2026

Le [plan de référence des 40 actions BirdAgent et BirdCloud](BIRDCLOUD_AGENT.md#plan-daction) rassemble les preuves, l’état de chaque action et le protocole de comparaison avec Hermes Agent et les autres agents. Conserver ses numéros lors des mises à jour. Pour chaque changement, consigner le périmètre du test, le résultat et ce qui reste à éprouver.

Sur **40 actions**, 18 ont un test ciblé réussi, 13 restent partielles et 9 sont à engager. Le lot hors ligne comprend 409 scénarios réussis, soit 923 variantes avec modèles simulés. Le comparatif en aveugle avec Hermes Agent reste à faire.

### État des contrôles

- **Production, 14 décembre au soir** · Le chat a livré un graphique interactif et un PPTX de trois diapositives en réponse à la demande sur les loyers. Dix observations fictives, aucun jeton affiché, 0,3 s côté Bird. Le navigateur a téléchargé le fichier puis rechargé le chat sans renvoi. La [fiche de contrôle](measures/fiabilite-bird-2026-12-14.md) détaille les essais en ligne et leurs limites.
- **Nouvelle vérification en production, 15 décembre** · Le test mobile du classeur de loyers a produit trois diapositives en affichant 0,1 s et zéro jeton. Les trois pages rendues par LibreOffice correspondent aux pages de référence. Deux retouches du titre ont préservé les données et le graphique du second classeur. La saisie dans les cellules vides et les deux changements de couverture passent sur le site.
- **Essai invité** · La [vérification de la réservation](../tests/test_kpi_turn.py) couvre le succès et les données incompatibles. Sur le site public, le navigateur mobile a retrouvé deux essais sur deux après génération d’un tableau de bord sans modèle, téléchargement et rechargement. L’admission doit rester disponible au départ. Les appels au modèle restent soumis à la limite des visiteurs.
- **Tableurs et présentations** · Le nom de la feuille, la colonne et les unités des cellules aident à reconnaître un prix au m², y compris en présence d’une colonne de variation. En cas de séries incompatibles, Bird demande une correction des données. Deux tableaux de cinq lignes présentent les dix observations et mettent en évidence les écarts entre relevés, y compris au changement de page.
- **Contrôles locaux du 15 décembre** · 79 parcours navigateur exécutés sur des serveurs de démonstration. Les [tests du chat KPI](../tests/e2e/kpi_trend.spec.js) couvrent le clavier, le tactile, le français et l’anglais. Les 119 tests KPI et les 1 576 tests JavaScript ont réussi. Ces campagnes se recoupent avec le lot hors ligne.
- **Priorités suivantes** · Vérifier la reprise après remplacement de VM avec un abonnement réel. Éprouver les tableaux à plusieurs séries et les rapports récurrents. Comparer les présentations après deux retouches dans les applications de bureau, puis exécuter le comparatif en aveugle.

### Audit des livrables et des sessions

- **Loyers sur dix ans** · [Reproduction dans le chat](../tests/e2e/kpi_trend.spec.js) sur un classeur fictif proche du signalement. Les demandes simples produisent un tableau de bord et des diapositives modifiables. Pour un loyer au m², Bird calcule la variation entre les deux dates extrêmes. Une année en double ou une unité ambiguë déclenche une explication. La demande ne part plus en recherche à cause des préférences web.
- **Deux retouches successives** · [Contrôle de livraison](../scripts/check_office_delivery.py) sur des fichiers synthétiques. Les cellules vides préformatées restent modifiables. Les couvertures générées par Bird utilisent les mêmes polices de secours sur le serveur et en VM. Les modifications manuelles restent protégées.
- **Sessions et crédits** · [Reprise de la VM](../tests/test_project_runner.py) après deux indisponibilités et [décompte des images](../tests/test_monthly_images.py) après relecture de la même étape. Prochain contrôle en charge avec changement de VM, vérification du fichier de travail et du solde après reprise.

### Parcours à maintenir

- **Tableau de bord KPI** · [Écrire dans le chat](https://www.askbird.io/#kpi), joindre un CSV, un TSV ou un XLSX, puis demander « Fais des KPI à partir de ça ». Un tableau collé sous la demande fonctionne aussi. Pour une demande simple, Bird calcule les indicateurs et crée une présentation modifiable sans appel au modèle. Les consignes spécifiques restent confiées à l’agent. [Parcours navigateur](../tests/e2e/kpi.spec.js) en français et anglais. Le graphique contient une copie des valeurs. Il faut générer un nouveau rapport après une modification des données.
  - En production, le parcours mobile avec un CSV fictif a restitué 50 de ventes, 42 % de marge et 104,2 % de l’objectif. Les trois diapositives et les valeurs du graphique ont été relues après téléchargement. Le rechargement n’a pas renvoyé la demande. L’export direct a aussi été vérifié avec un classeur à deux feuilles.
- **Présentations** · [Une carte par présentation dans une même réponse](../tests/e2e/chat_duplicate_files.spec.js), avec sélection et téléchargement de chaque version. La [commande Couverture](../tests/test_native_covers.py) propose quatre compositions sur les couvertures Bird reconnues en 16:9. Elle préserve les photos et les ajouts manuels en restant indisponible dans ces cas. La [frise chronologique](../tests/test_birddeck_timeline_message.py) accepte une conclusion modifiable, y compris sur plusieurs pages.
- **Reprise des tâches** · [Une seconde tentative après certains délais du modèle](../tests/test_loop_recovery.py) si le temps restant le permet. [Reconnexion au flux](../tests/e2e/chat_resume.spec.js) après un premier retour 404, sans renvoyer la demande. Reste à vérifier la continuité sur de longues sessions avec les fournisseurs et les machines virtuelles en charge.
- **Projets web** · Le [test du mini-site des châteaux de la Loire](../tests/test_html_write_integrity.py) couvre le remplacement de la page d’entrée, le rejet d’un fragment JavaScript à la place du HTML et la protection contre la boucle de suppressions. Cette protection concerne les nouvelles écritures. Elle ne restaure pas les fichiers déjà supprimés.
- **Prochaines fonctions pour les entreprises** · En préparation. Mémoriser les colonnes choisies pour actualiser le rapport chaque mois, comparer au budget et à l’exercice précédent, puis ouvrir les lignes qui expliquent un écart. Contrôler les doublons de factures et les dates d’échéance. Dans un dossier de comité, rattacher les chiffres aux pièces sources et recueillir une validation avant toute diffusion.
- **Fidélité documentaire** · [Tableaux de présentation](../tests/test_birddeck_pagination.py) vérifiés sur montants longs et retours de ligne. [Axes hiérarchiques des tableurs](../tests/test_workbook_hierarchy.py) conservés après modification et réouverture. Le rendu simplifié du navigateur reste à étendre aux axes sur plusieurs niveaux.
- **Chat et catalogue** · Le tableau de bord KPI rejoint les autres actions dans **Outils → Documents et code**. Le raccourci de la barre latérale a été retiré. La commande `/kpi`, le raccourci sur une pièce jointe compatible et le lien direct restent disponibles. La [galerie](https://www.askbird.io/a-propos/#apercu) propose 20 exemples de présentations et six de tableurs. Les essais de la [grille](../tests/e2e/cloud_pricing.spec.js) confrontent les ateliers, les modèles et la facturation annuelle aux droits publiés.
- **Machines privées et code** · [Essais du 14 décembre](measures/fiabilite-bird-2026-12-14.md#machines-privées-et-reprise). Le relais reste disponible quand les registres sont fermés. Dans les deux configurations, le jeu 3D a passé les contrôles du score, de la morsure et de la caméra en VM privée. Le profil de création propose 15 directions graphiques. La diversité des résultats sur les modèles hébergés reste à mesurer.
- **PowerPoint et fichiers importés** · Le clic sur un fond conserve les objets placés devant lui. Le sélecteur de couleurs des fichiers Bird crée une nouvelle version. Sur 20 présentations de cinq diapositives chacune, le rendu LibreOffice retrouve tous les textes et cellules. [Contrôles et limites](measures/fiabilite-bird-2026-12-14.md#éditeur-et-réglages-de-projet).
- **Coût et marge** · Le [calcul par abonnement](BIRDCLOUD_AGENT.md#tarification-proposée) utilise une seule enveloppe pour les images et les jetons. L’objectif de 60 % de marge brute HT sert de recommandation. Les tarifs restent libres.
- **Corrections successives** · [Résultats et limites](measures/birdcloud-2026-12-14.md#corrections-sur-plusieurs-tours). Le chat garde les scénarios web en échec au tour suivant. Les outils de l’agent signalent les styles PowerPoint manquants avant la fin du tour. Excel respecte la portée des taux de chaque feuille. Les formulaires PDF et les éléments PowerPoint restés dans la langue source sont signalés.
- **Documents** · Les [essais sur trois tours](../tests/test_office_bench_turns.py) rouvrent Excel, Word et PowerPoint après deux corrections et contrôlent le brouillon de courriel. La note Word de décision tient sur une page, les grands tableaux conservent leurs lignes. Les titres et tableaux PowerPoint s’ajustent au contenu. [Exemples dans LibreOffice](measures/birdcloud-2026-12-14.md#graphiques-à-petites-valeurs) avec les pourcentages PowerPoint et les totaux Excel corrigés.
- **Chat et applications** · La [dernière révision](../tests/e2e/code_refresh.spec.js) s’ouvre aussi après rechargement et le ZIP téléchargé est testé dans un autre navigateur. Un clic réussi sur l’accueil ne valide plus une page secondaire en erreur. Le contrôle de jeu doit distinguer un changement visible d’un dessin masqué.
- **BirdCloud** · Cinq forfaits et deux modèles externes configurés. Le [suivi mensuel](BIRDCLOUD_AGENT.md#lire-le-suivi-mensuel) distingue le budget de chaque offre, le solde par compte et les coûts par modèle. Seuls les visiteurs restent limités à deux messages par jour dans BirdCloud. Le chat montre un pourcentage unique, images comprises. Une interruption après confirmation ne bloque plus le décompte final.

**Ordre des audits** · Le [plan de fiabilité](measures/fiabilite-bird-2026-12-14.md) traite d’abord la reprise et la séparation des VM (01, 09, 22), puis la fidélité des documents sur plusieurs tours (31–35), le contrôle du débit (14, 18), les applications en navigateur (03–05, 36) et le comparatif en aveugle avec Hermes Agent et Qwen Code (39, 40). Les tests du chat, l’Académie, les connecteurs et le Studio restent suivis dans le programme transversal ci-dessous.

Le [schéma BirdRunner](BIRD_RUNNER.md) distingue calcul partagé et Atelier privé. Le [client installé](BIRD_AGENT.md) sait préparer des fichiers et utiliser un fournisseur explicite. La liaison avec un abonnement BirdCloud sur le poste reste à construire.

## Suivi du 13 décembre 2026

### Prochaines validations du chat et de l’agent

Le [bilan des retouches successives](measures/edition-reprise-2026-12-13.md) couvre les versions retardées dans l’onglet Projet, le ZIP téléchargé, la conservation des identifiants dans Excel et les compteurs d’utilisation. Le cas de deux onglets écrivant au même instant reste à vérifier.

Le [bilan des contrôles et de l’inférence](measures/agent-controles-et-inference-2026-12-13.md) détaille les essais du 13 décembre sur le Full et les rejeux dans Qwen Code. Le contrôle tactile a été testé en local. La correction de graphique a été vérifiée sur des fichiers PowerPoint rouverts et rendus avec LibreOffice.

La [boucle de correction de l’Atelier](measures/agent-boucle-2026-12-13.md) est vérifiée avec Qwen Code, Chromium et des réponses simulées. Les [300 scénarios hors ligne](measures/bird-benchmark.md) donnent une base reproductible. Voir les [preuves de reprise et de contrôle des livrables](measures/fiabilite-reprise-2026-12-13.md).

1. Rejouer la correction de l’herbier en direct de bout en bout avec Bird 35B. Ajouter le cas d’une partie jamais lancée et un échec persistant. Comparer les contrôles du brouillon et de la version enregistrée.
2. Comparer les résultats de la vue locale **Modèles → Qualité de l’agent** avec un échantillon agrégé de production. Compléter le temps d’assemblage des appels par la durée réelle d’exécution des outils. Distinguer corrections publiées et résultats acceptés par l’utilisateur.
3. Ouvrir les fichiers dans Microsoft 365 et comparer le texte, les images, la mise en page et les éléments éditables après plusieurs modifications dans le chat.
4. Ajouter au navigateur distant un parcours tactile à 360 px qui mesure le score ou le déplacement après le lancement. Comparer ses résultats au canevas mobile local.
5. Rejouer les interruptions de publication sur un dépôt de test autorisé et réconcilier les débits incertains grâce à une référence unique. Préserver la version locale et éviter les doubles écritures.
6. Vérifier les objectifs composés sur plusieurs tours, y compris après réduction du contexte. Tester les choix de styles dans une présentation dense et dans un site à plusieurs pages, puis contrôler le dernier aperçu et le fichier exporté.
7. Mesurer la réutilisation des préfixes des requêtes successives, avec texte, images et appels d’outils. Comparer le premier contenu, le premier outil et la durée du parcours complet avant de changer la configuration vLLM.

Les bilans [présentations et quotas](measures/abonnements-agent-2026-12-13.md) et [interactions et corrections](measures/agent-interactions-2026-12-13.md) distinguent les vérifications locales des essais du modèle.

| Priorité | Risque | Test à réussir |
| --- | --- | --- |
| P0 | Un menu qui disparaît peut masquer un jeu bloqué | Après le démarrage, jouer une commande réelle, mesurer son effet et vérifier la scène à 360 px au tactile. Distinguer chargement, démarrage et jouabilité. Sur une liste, ajouter puis recharger pour contrôler la persistance. |
| P0 | Deux onglets modifient le même projet | Comparer les révisions du fichier sauvegardé, du contrôle Playwright, de l’aperçu et du ZIP. Tester aussi la lecture de l’onglet Projet pendant un enregistrement et conserver tout brouillon concurrent. |
| P0 | Le débit a réussi mais son reçu a été perdu | Tester une clé d’opération unique par tour et par type de débit, partagée entre reprise et annulation. Couper le flux avant et après l’écriture. Rapprocher compteurs, messages et livrables. |
| P0 | Une présentation omet une consigne ou invente une conclusion | Rejouer un dossier bilingue, une traduction et une édition de formes libres. Vérifier les sources, les réserves et les données natives, puis ouvrir le PPTX dans PowerPoint. Évaluer les causalités inférées de simples comparaisons avant/après. |
| P1 | Des droits différents selon le point d’entrée | Changer l’offre pendant un échange, puis essayer le chat, le Studio, les connecteurs et le complément Office. Contrôler le niveau Auto et le solde de chaque profil. |
| P1 | Régression de vitesse ou de qualité sous charge | Comparer les réglages vLLM sur des conversations longues avec outils et fichiers. Suivre le délai avant le premier jeton, le temps jusqu’au livrable conforme, les erreurs, les reprises et le coût par résultat. |
| P1 | La réponse comporte le bon nombre de fichiers mais le mauvais contenu | Tester deux documents homonymes, un enrichissement avec photos et un export corrigé. Comparer le contenu de chaque version et garder les variantes réellement différentes. |

### Priorité agent

Le [bilan de fiabilité](measures/agent-fiabilite-2026-12-13.md) réunit les contrôles de demandes composées, les essais du navigateur et les réglages Web par projet. Les prochaines validations sont classées par risque.

| Priorité | Prochaine tâche | Validation attendue |
| --- | --- | --- |
| P0 | Rejouer les corrections avec le modèle actif | Le modèle relève le défaut mobile, corrige la bonne page, relance Playwright puis ouvre le résultat contrôlé. En cas d’échec il nomme ce qui reste à faire. |
| P0 | Reprendre après coupure à chaque frontière d’écriture | Une perte de connexion après une écriture et avant sa confirmation laisse une seule version. Un changement manuel entre-temps reste intact. |
| P0 | Rattacher chaque résultat à sa demande | Comparer les versions et relire le contenu produit. Une image présente avant la demande ne prouve pas qu’une nouvelle photo du bon article a été ajoutée. |
| P1 | Affiner l’accès réseau du projet | Dissocier les registres de paquets du relais Qwen, vérifier la révocation en cours de tâche, puis afficher seulement les commandes réellement disponibles. |
| P1 | Rendre le diagnostic reproductible | Mesurer sur un jeu bilingue la part de demandes complètes, les faux succès, les relances sans progrès et le délai jusqu’au livrable vérifié. |

### Programme transversal

Le [bilan avec captures](measures/agent-office-academie-2026-12-13.md) détaille les contrôles de l’Atelier, des fichiers Office, des 55 leçons et de la connexion du complément. Les priorités suivantes sont des propositions. La colonne de droite décrit le test à réussir avant de clore chaque chantier.

| Priorité | Chantier | Critère de réussite |
| --- | --- | --- |
| P0 | Étendre les contrôles de site | Le cas de cinq pages est couvert en local. Pour les sites plus longs, répartir les pages restantes entre plusieurs vérifications et afficher les pages encore à contrôler. |
| P0 | Reprendre après une coupure | Interrompre un tour avant et après l’enregistrement puis rouvrir le chat. Repartir du dernier état confirmé sans perdre la saisie, dupliquer un fichier ou rejouer une action externe. Demander une vérification si le résultat est inconnu. |
| P0 | Prévisualiser les changements documentaires | Afficher les paragraphes, diapositives et cellules modifiés dans l’éditeur. Permettre d’accepter ou de refuser un groupe de changements et d’annuler. Une édition manuelle concomitante doit déclencher une comparaison avec la version la plus récente. |
| P0 | Valider le complément dans Microsoft 365 | Sur Excel, Word et PowerPoint, tester une session ouverte et une connexion neuve, l’expiration, l’annulation, le changement de sélection et la relecture du résultat. Commencer sur le Web puis sur ordinateur avec des comptes de test. |
| P1 | Mesurer les promesses de l’agent | Rejouer les demandes complexes en français et anglais sur le modèle réel. Compter les objectifs confirmés, les réussites annoncées à tort, les blocages, la durée et les appels d’outils. Ajouter les régressions à la suite automatique. |
| P1 | Contrôler la fidélité des exports | Comparer les rendus et la structure de documents bilingues après traduction et deux révisions. Signaler texte tronqué, image perdue, changement de pagination, formule cassée ou élément devenu non modifiable. Inclure PDF et PowerPoint dans les deux sens. |
| P1 | Garder les références d’images | Enchaîner collage, import, retouche puis réouverture. Afficher la source active et permettre d’en choisir une autre. Tester le changement de fil sans transfert de photo entre conversations. |
| P1 | Rendre l’Académie plus utile en cas d’erreur | Après une erreur, proposer un indice lié au choix et une variante à résoudre. Vérifier la reprise au clavier et au tactile sans attribuer de point ni modifier le certificat. |
| P2 | Fiabiliser les connecteurs et le Studio | Montrer avant l’exécution la portée des données et les actions prévues. Tester le refus, la perte d’autorisation et la reprise d’une étape sans répéter les écritures précédentes. |

## Suivi du 12 décembre 2026

Le [tableau des chantiers](measures/feuille-de-route-bird-2026-12-12.md) suit les travaux sur le chat, les documents, les Ateliers, les connecteurs et l’Academy. Les prochaines étapes du [gestionnaire d’environnement](atelier-environnement-projet.md) portent sur les autorisations Web et le coffre de secrets. Les [contrôles d’interface](../scripts/check_chat_ux.py) réunissent les parcours critiques sur ordinateur et mobile.

Priorités fixées par le propriétaire du produit, dans l'ordre : harnais agentique, contenu enrichi, édition de documents.
Objectif : le niveau d'OpenAI dans les usages de bureau, porté par un petit modèle et beaucoup de modules soignés.

## Vague 1 (en cours)

- Canevas : documents, diapos, code et mini-tableur construits en direct dans un design préconçu, modifiés par patchs ciblés.
- Fiabilité du harnais entre les actions : plan de la demande suivi étape par étape, vérification avant réponse, réparation des arguments.
- Recherche approfondie et graphe relationnel, petits modules (matrice de comparaison, avantages / inconvénients, frise,
  chiffres clés, liste de tâches, calculatrice, cartes de sources, glossaire), suggestions de suite, transformations en un clic.
  **Fusionné dans le déploiement le 28/11/2026** (`w1-modules`, docs/HARNESS.md, section 14) : petits modules = module
  `card` du catalogue, choisi par le routeur ; reste : évaluation routeur en réel de la famille `cards` (endpoint en pause).
- Menu des réponses (niveau ChatGPT / Claude) : « Mes demandes » (☆ sous une question, `/commande`, zones {champ} /
  [champ] remplies par un petit formulaire, Réglages, synchro et export, « Transformer en agent »), « Refaire
  autrement » (Réessayer, Plus court, Plus détaillé, Avec recherche web, Avec réflexion, Plus sobre : une version
  ‹ n/m › mesurée, jamais un nouveau tour), « Citer un passage » (bulle sur la sélection, Alt+Maj+C, citation
  délimitée envoyée comme contenu de la personne), « Ramifier ici » (nouvelle conversation, liens dans les deux sens,
  0 Wh). **Fait sur `feat/answer-menu` le 04/12/2026** (docs/UX.md, § Menu des réponses) ; reste : mesurer en réel
  l'effet des consignes Plus court / Plus détaillé (cible de mots tenue ou non) quand l'endpoint répond, ramifier
  depuis une question.

## Vague 2 (dès la vague 1 fusionnée)

1. Mode Agent : plan affiché et modifiable avant lancement, « Ajouter une consigne » en cours de route,
   carte « Vérifications faites », agents qui agissent sur le Canevas, tâches longues en arrière-plan.
   Fait sur la branche `agents-w2` (docs/HARNESS.md, section 11 bis) ; reste : brancher l'adaptateur Canevas une fois
   `w1-canvas` fusionnée, mesurer sur plusieurs passages.
1 bis. Mode Réflexion : réflexion adaptative (le modèle décide s'il réfléchit et combien, budget selon la tâche),
   résumé lisible de la réflexion, auto-vérification avant réponse (chiffres, demandes couvertes), reprise propre
   quand la réflexion tourne en rond ; mesuré avant / après sur un jeu fixe.
   **Fusionné le 28/11/2026** (`reflexion`, docs/HARNESS.md, section 16) ; reste : relancer `reflexion_eval` en réel
   (pourcentages, demandes à plusieurs questions) quand l'endpoint reprend.
   **06/12/2026** : Bird se relit avant de répondre (auto-vérification par le modèle dès Hirondelle, recherche
   relancée au lieu d'un abandon, réponses coupées continuées, trame de raisonnement, relecture des présentations,
   modifications jugées, plus de second document) : docs/HARNESS.md § 26, 29 scénarios fixes 8/29 → 29/29 hors ligne ;
   reste : la mesure en réel (latence de la relecture, faux `revise`) et le fine-tuning de la tâche `selfcheck`.
   Niveaux de réflexion illustrés par des oiseaux (icônes SVG maison, petite animation de vol, clair/sombre) :
   - **Colibri** · Instantané : pas de réflexion, réponse immédiate (questions simples, reformulations) ;
   - **Hirondelle** · Rapide : réflexion courte (mails, résumés, la plupart des tâches) ;
   - **Faucon** · Précis : réflexion standard avec vérification (calculs, comparaisons, code) ;
   - **Chouette** · Approfondi : longue réflexion, auto-vérification et relecture (analyses, problèmes difficiles) ;
   - **Albatros** · Endurance : tâches longues en Mode Agent et recherche approfondie (vole des heures sans se poser).
   « Auto » laisse Bird choisir l'oiseau selon la demande ; le choix s'affiche dans la réponse (« Bird a pris son vol en
   Faucon »).
1 ter. Harnais : décisions par le modèle (routeur à sortie structurée, puis fine-tuning des outils), plan et
   vérification d'achèvement, mémoire des résultats, réparation des appels.
2. Recherche approfondie, affichage dynamique et complet :
   - tableau de bord en direct (sous-questions ouvertes / résolues, requêtes, sources lues qui arrivent au fil de l'eau,
     affirmations recoupées, contradictions) ;
   - graphe relationnel qui grandit pendant la recherche ;
   - rapport final plein écran : sommaire, citations [n] avec bulle, panneau de sources (citées / consultées),
     frise, matrice de comparaison, chiffres clés, niveau de confiance par affirmation, export Word / PDF / diapos.
   Fusionné le 28/11/2026 (`w1-modules`, docs/HARNESS.md, section 14) ; reste : une course complète en réel (recherche web
   indisponible le jour de la mesure).
3. Sources et citations façon ChatGPT / Perplexity : [n] cliquables, bulle, « N sources », panneau latéral.
4. Modules du catalogue (`docs/research/rich-catalogue-2026-11.json`), 3 lots : structure de réponse, données, documents métier.
   Données ouvertes : **fusionné le 28/11/2026** (`open-apis`, `docs/OPENDATA.md`, 12 sources sans clé, 6 fiches
   choisies par le routeur ; catalogue du routeur 985 jetons) ; reste : mesure du routeur en réel ; prochain lot : Hub'Eau, qualité de l'air, catalogue data.gouv.fr.
   Vos droits et démarches (Service-Public.gouv.fr, DILA, `find_demarche`) : fait le 04/12/2026 (`docs/OPENDATA.md`),
   reste le premier import réel (hôte lecomarquage.service-public.fr à autoriser, import hebdomadaire à planifier), le
   jeu CERFA séparé et la mesure du routeur en réel.
   Eau du robinet (Hub'Eau, `water_quality`) : fait le 02/12/2026 (`docs/OPENDATA.md`), reste l'enregistrement réel
   de la démo et la mesure du routeur en réel ; qualité de l'air : aucune source sans clé à licence compatible (voir
   « Écartées ») ; reste : catalogue data.gouv.fr, hauteurs des rivières.
   L'heure verte, lot 1 (RTE éCO2mix, `energy_now`, fiche « Énergie maintenant » et section du brief) : fait le
   04/12/2026 (`docs/OPENDATA.md`) ; reste l'appel réel et l'enregistrement de la démo ; lot 2 (programmer une tâche
   au créneau plus vert) à venir.
   Marchés (`finance-api`, `docs/FINANCE.md`) : fiche de cours et historique (cryptoactifs CoinGecko, devises BCE
   sans clé ; actions et indices via Twelve Data dès que `BIRD_TWELVEDATA_API_KEY` d'une offre avec droit d'affichage
   est fournie) ; reste : la clé, et revérifier en réel « dois-je acheter … ».
5. Canevas avancé, objectif « exceptionnel » (dès la vérification du Canevas terminée) :
   - diapos : ~20 mises en page (couverture plein cadre, chiffre clé géant, comparaison, frise, grille d'images, citation,
     graphique + message clé, clôture), thèmes marqués, mise en page choisie d'après le contenu ; images Openverse +
     Wikimedia (licences vérifiées, crédits), « Remplacer » / « Sans image » par diapositive ;
     Fait sur la branche `canvas-decks` (docs/CANVAS.md § 9) : 21 mises en page + couverture, 4 thèmes avec masques
     .pptx, aperçu = fichier (règle commune testée), Openverse + Commons, menu « Mise en page », glisser-déposer,
     restauration de version, carte avec couverture et suites ; mesure live 3,5 → 6,2 mises en page par deck, 2 → 5
     decks sur 6 au canevas ; reste : images en production (limites de débit des API), ouverture dans PowerPoint ;
   - documents type Word au même niveau : page de garde, sommaire, styles de titres, encadrés, tableaux, figures légendées,
     images, notes, sources ; édition en place, sections déplaçables, export .docx fidèle à l'aperçu ;
     **Fait sur la branche `canvas-docs`** (docs/CANVAS.md, section 9 : six modèles choisis par le modèle, pages A4,
     ✦ à deux variantes, historique avec restauration, une seule carte, .docx vérifié contre l'aperçu) ; reste : la
     mesure en réel « après » sur les 6 demandes fixes (l'avant est noté).
   - code avec Web preview façon ChatGPT : aperçu HTML/CSS/JS en direct (iframe isolée), plusieurs fichiers, console,
     responsive (mobile / tablette / bureau), « Corriger avec Bird », itérations versionnées, export / copie ;
   - ✦ par bloc, retouche d'une sélection avec variantes, versions + restauration, le document modifié fait foi ;
   - contrôle : directeur artistique en taille réelle, aperçu = fichier exporté, mesure live.
   Détails initiaux : retouche d'une sélection avec variantes, versions et restauration, ✦ par diapositive, thèmes,
   mises en page suggérées par le contenu, panneau « Livrables », « Transformer en… », tableau interactif sur CSV/XLSX.
   Analyse de données (fiche du fichier, tableau interactif, analyse choisie par le modèle et calculée par le moteur,
   graphiques versionnés avec suites) : **fusionné le 28/11/2026** (`data-analysis`, docs/HARNESS.md, section 15) ;
   reste : grain du trimestre et « par produit » d'une comparaison au prochain affinage.

6. Marque dans le modèle : réécrire les fiches d'identité d'entraînement pour que Bird se présente par la légèreté,
   la liberté d'installer nos modèles où l'on veut (sources d'énergie variées) et « conçu en France », sans
   auto-dénigrement ni modèle de base ; l'invite seule ne suffit pas (mesure : `docs/measures/brand-2026-11-28.md`,
   banc `scripts/brand_eval.py`).
   Site corporate et accueil du chat au message de marque : **fusionné le 28/11/2026** (`brand-site`, `site/COPY.md`) ;
   reste : la phrase finale d'Entraîner (« Parlez-nous de vos tâches ») tant que l'adresse de contact n'est pas
   décidée, et la réponse par défaut de la démo qui cite un nombre de paramètres.

## Outils à développer (audit du 28/11)

Classés par valeur et faisabilité ; chaque outil suit la règle « gold » (entrée de catalogue `birds/harness/catalog.py`,
exemples `scripts/build_tools_mix.py`, cas `scripts/router_data.py`, fiche soignée, tests, captures, egress côté serveur).
Format : nom — pourquoi — source — effort.

- **Fait (29/11)** : `plot_function`, grapheur scientifique (fonctions, courbes paramétriques et polaires, axes log,
  racines, extremums, intersections et dérivée calculés par le harnais, sans `eval` ni réseau ; fiche « Graphique
  scientifique » avec export PNG et SVG) — docs/HARNESS.md, section 21.

1. **Fait (30/11)** `route_travel` : itinéraire, durée et distance (voiture, à pied ; vélo en estimation dite comme telle), tracé sur la carte, principaux axes, lien OpenStreetMap — Itinéraire IGN Géoplateforme `data.geopf.fr/navigation/itineraire` (bdtopo-osrm, sans clé, Licence Ouverte 2.0 ; démo OSRM écartée, usage interdit en service). France et DROM ; hors réseau : distance à vol d'oiseau seule. Mesures : `docs/measures/tools-2026-11-30.md`. Reste : itinéraire cyclable mesuré (service à trouver sous licence compatible), étranger.
2. **Fait (30/11)** Vacances scolaires (zones A, B, C, Corse, outre-mer, académie ou ville) dans `work_calendar` (argument `school`) : périodes, reprise des cours, jours ouvrés à poser, grille du mois, export `.ics` des vacances comme des jours fériés — data.education.gouv.fr, `fr-en-calendrier-scolaire` (sans clé, Licence Ouverte 2.0) et calendrier.api.gouv.fr. Mesures : `docs/measures/tools-2026-11-30.md`. **Fait (30/11)** aussi : jours ouvrés entre deux dates (argument `until`, bornes comprises, fériés retirés, deux grilles de mois). Créneau de réunion entre fuseaux (module `clock`) : jour demandé pris en compte, export `.ics` du créneau, week-end dit.
3. **Fait (30/11)** `check_identifier` : IBAN (pays, longueur, mod 97, code banque et clé RIB en France, banque nommée seulement si le code est dans la courte liste hors ligne), SIREN / SIRET (clé de Luhn, règle de La Poste, puis Annuaire des entreprises, n° de TVA calculé), TVA intracommunautaire (format par État membre, clé française, puis VIES de la Commission ; VIES indisponible : « format correct, non confirmé »). Aucun identifiant journalisé, réponse VIES jamais mise en cache, un IBAN ne quitte pas le serveur. Mesures : `docs/measures/tools-2026-11-30.md`.
4. **Fait (10/12), autrement que prévu** Environnement de code : exécution isolée **côté serveur** (Bird Runner) plutôt que Pyodide dans le navigateur. Le harnais ne peut vérifier que ce que son propre ordinateur a exécuté, la boucle d'agent tourne côté serveur, l'image du runner a toute la pile scientifique, LibreOffice et Tesseract, et un paquet Pyodide pèserait sur le budget des fichiers statiques. Boucle exécuter → observer → corriger bornée à 3 échecs, erreur localisée avec un conseil de correction, fiche « Exécution » avec historique des corrections, suites cliquables, module `run_code`, données `python_fix`, banc `python_verify`. Détail et mesures : docs/RUNNER.md, « Environnement de code ». Canevas code (10/12) : création libre pour Bird 35B (pages entières, three.js servi par Bird hors ligne, kit jamais imposé à une page qui a son propre design, budgets 16 384 jetons), jeu fixe de 10 demandes vérifiées dans le vrai aperçu : 3/10 → 5/10 en ligne (docs/CANVAS.md § 20). Reste : le taux de réparation mesuré en ligne, le relais de Bird local, la décision de canevas par le modèle pour une création, l'aperçu en direct d'une page écrite dans le chat.
5. Simulateur salaire brut/net, coût employeur, impôt sur le revenu — question RH fréquente où le modèle se trompe — OpenFisca France (API sans clé, moteur AGPL-3.0 à auto-héberger ; avertissement « simulation ») — M.
6. Annonces BODACC dans `find_company` — savoir si un fournisseur est en redressement — bodacc-datadila.opendatasoft.com, `annonces-commerciales` (DILA, Licence Ouverte 2.0 ; RGPD : personnes morales) — S.
7. Agenda .ics : lire un fichier joint, plusieurs événements, créneaux libres — la fiche event ne fait qu'écrire — calcul local RFC 5545 (icalendar BSD, dateutil.rrule) — S.
8. Prix des carburants autour d'un lieu — question française courante — data.economie.gouv.fr, `prix-des-carburants-en-france-flux-instantane-v2` (Licence Ouverte) — S.
9. Traduction de documents avec mise en page conservée (.docx, .pptx, .xlsx, PDF texte) — DeepL, Copilot, Le Chat le font — calcul local (python-docx, python-pptx, openpyxl) + modèle Bird par segment, banc de qualité fixe — M.
10. Vigilance et alertes météo dans `get_weather` — attente de sécurité pour les déplacements — MeteoAlarm Atom CAP France (sans clé, conditions à valider ; Météo-France demande une clé) — S.
11. **Fait (10/12/2026)** `make_diagram` : logigramme, organigramme, séquence, Gantt, carte mentale ; code Mermaid écrit par un appel structuré, relu et mis en page par le harnais (`birds/harness/diagram.py`, nœuds SVG en liste blanche, aucune bibliothèque dans le navigateur), SVG, PNG, code .mmd, versions et 2-3 suites ; collé par la personne, il est dessiné tel quel. Mesures : banc des déclenchements 33 150 / 33 150 → 36 279 / 36 279 (familles diagram 74, diagram_edit 17, diagram_cross 1 485) ; `tests/test_diagram.py` (48) ; captures `docs/screenshots/tools-2026-12-10/` ; docs/HARNESS.md § 33. Demande initiale : (Livré à côté, 02/12/2026 : les dessins simples `draw_scene`, docs/DRAW.md.) `diagram` : module Mermaid (organigramme, séquence, Gantt, carte mentale) — rendu en ligne chez les concurrents — mermaid (MIT) déjà servi par Bird, code validé par le harnais comme résultat d'outil, SVG + PNG — S.
12. Extraction de tableaux PDF et OCR des scans — point faible pour factures et relevés — pdfplumber (MIT), pypdfium2, tesseract fra (Apache-2.0) sur l'hôte du modèle, sortie vers `analyze_table` — M.
13. Annuaire de l'administration (mairies, préfectures, CAF) — « horaires de la mairie de Cergy » — api-lannuaire.service-public.fr (DILA, Licence Ouverte, cache et réessai) — S.
14. Trains SNCF : horaires, départs, retards — besoin quotidien des déplacements — transport.data.gouv.fr GTFS + GTFS-RT (ODbL), gares data.sncf.com ; index local à construire — L.
15. Textes juridiques : codes, lois, JORF, droit de l'UE — demande quotidienne des juristes et RH — Légifrance API PISTE (clé gratuite) ou dumps DILA LEGI ; Cellar SPARQL et EUR-Lex pour l'UE — L.
16. Risques d'une commune (Géorisques) — immobilier, implantation — georisques.gouv.fr/api/v1/gaspar/risques (sans clé, Licence Ouverte) — S.
17. Convertisseur d'inflation — calcul exact et sourcé — Insee IPC via Melodi ou HICP BCE (Licence Ouverte, mention BCE) — S.
18. **Fait (10/12/2026)** `make_qr` : lien, texte, Wi-Fi, carte de contact, virement SEPA (EPC069-12, IBAN vérifié mod 97) calculés sur le serveur avec segno (BSD), valeurs lues dans les mots de la personne seulement, mot de passe et IBAN masqués dans la fiche et jamais journalisés ni mis en cache ; SVG et PNG (dont impression). Mesures : familles qr 49, qr_fields 8, qr_cross 1 501 du banc ; `tests/test_qr.py` (34) ; docs/HARNESS.md § 34. Demande initiale : Génération de QR code (URL, vCard, Wi-Fi, IBAN EPC) — petit outil de bureau local — segno (BSD), SVG ou PNG — S.
19. Calculs de dates (écart, âge, semaine ISO, date + N mois) — à confirmer dans `calc.py`, ajouter si absent — dateutil — S.
20. Actualité : dépêches récentes avec sources — vue « actualités » chez Perplexity, Copilot, Gemini — catégorie news de SearXNG (titre, extrait court, lien ; droits voisins) — M.
21. Dictée vocale et lecture à voix haute — la voix est partout chez les concurrents ; Web Speech interdit (CSP) — faster-whisper et Piper (MIT) côté serveur Bird, rien conservé — M.
22. Nutrition et recettes (Nutri-Score) — usage grand public secondaire — Open Food Facts v2 (ODbL), table Ciqual (Licence Ouverte) — M.
23. Prix de l'immobilier (DVF) — question française fréquente — fichiers geo-dvf d'Etalab indexés en local (agrégés) — M.
24. Rappels de produits (RappelConso) — utile et officiel — data.economie.gouv.fr, `rappelconso-v2-gtin-espaces` (Licence Ouverte) — S.
25. Connecteurs mail et agenda (Microsoft 365, Gmail) — écart majeur face à Copilot et Gemini — Graph et Gmail API (OAuth), `docs/research/connectors-design-2026-11.md` ; sécurité d'abord (voir « Plus tard ») — L.
26. Qualité de l'eau potable (Hub'Eau) — fait le 02/12/2026 (`water_quality`, `docs/OPENDATA.md`) ; reste l'appel réel — hubeau.eaufrance.fr (Licence Ouverte) — S.
27. Génération d'images — offerte par les concurrents — FLUX.1-schnell (Apache-2.0) sur l'hôte du modèle ; sécurité des contenus et transparence AI Act — L.
28. Dictionnaire et synonymes (Wiktionnaire) — plus mineur, le modèle couvre l'essentiel — fr.wiktionary.org REST (CC BY-SA, quotas) — S.
29. Scores et calendriers sportifs — peu de valeur pour le bureau — OpenLigaDB ou TheSportsDB (licences restrictives) — M.
30. **Classeur (tableur)** — fait le 03/12/2026 (`birds/harness/workbook`, `docs/SPREADSHEET.md`) : le fichier Excel
    de la personne interrogé, audité, corrigé et amélioré par patchs validés, rendu en .xlsx versionné. 10/12/2026 :
    opérations typées, calcul sur la plage, sélection transmise du chat et du panneau, lecture avant d'agir
    (`workbook/look.py`), collage / recopie / largeur / lignes et colonnes / Ctrl+Y dans la grille. Reste : la
    mesure en ligne du planificateur (`scripts/workbook_eval.py --cases live8`, cas `m_look_*`) et du banc externe
    (`scripts/spreadsheet_rl_eval.py`), l'écriture OOXML chirurgicale pour garder formes et segments, 20 Mo avec
    Bird local, filtres en vue seule dans la grille, recopie en série — M.
31. **Mes comptes en 2 minutes (FEC)** — fait le 04/12/2026 (`birds/harness/analysis/ledger_*.py`, `docs/LEDGER.md`) :
    le FEC de la personne lu en flux (tabulation ou barre verticale, UTF-8 ou Windows-1252, jusqu'à 200 000 lignes),
    SIG par une table PCG → SIG versionnée, trésorerie du 512 mois par mois, DSO / DPO, top 10 clients et
    fournisseurs, débit = crédit par journal ; « Carte comptes », export .xlsx avec formules, commentaire réconcilié
    chiffre par chiffre avec le moteur (par unité : €, %, jours, mois). Revue du 04/12/2026 traitée : un FEC joint plus
    tôt ne prend plus la main sur un autre fichier, lignes illisibles et écritures de clôture signalées, carte tenue à
    360 px, lecture mise en cache. Reste : la mesure en ligne du planificateur (`scripts/ledger_eval.py`),
    les ratios sectoriels (ESANE, Insee) et l'écriture cliquable jusqu'à la ligne du FEC — M.

## Affinage ciblé du modèle (recommandé le 02/12/2026, à lancer quand le propriétaire le demande)

Décision du propriétaire : « on verra plus tard » ; dès qu'il le demande, dérouler ce plan sans le re-discuter.
Un affinage court du modèle actuel, pas un nouvel entraînement complet.

1. **Avant** : mesurer le modèle en ligne sur les bancs fixes (accès : « Endpoint URL » Hugging Face + jeton par le
   formulaire sécurisé, jamais dans la conversation) : `scripts/trigger_bench.py`, `scripts/router_eval.py`,
   `scripts/brand_eval.py`, `scripts/followups_eval.py`, citations (`docs/measures/exchanges-grounding-citations-*`).
2. **Jeu d'affinage**, quatre familles, à partir de l'existant (`scripts/build_tools_mix.py`, `scripts/router_data.py`,
   `chart_edit_records`) et d'exemples à compléter :
   - choix des outils par le modèle (appels natifs), outils arrivés depuis le dernier entraînement (`edit_chart`,
     brief du matin, Studio) ;
   - marque : légèreté, liberté d'installer, « conçu en France », jamais d'auto-dénigrement ni de modèle de base ;
   - format des réponses : citer [n] les pages lues, « en une phrase » respecté, jamais le mail recopié en
     « À : / Objet : », pas d'anglicismes en français ;
   - recherche : chercher quand la question porte sur le présent, dater ce qui est affirmé.
3. **Un affinage léger**, puis **après** sur les mêmes bancs ; déployer seulement sans régression, chiffres notés dans
   `docs/measures/`. Les filets écrits à la main restent comme garde-fous, allégés seulement après mesure.

## Bases de connaissances et « Bird sur mesure » (10/12/2026)

**Fait** (docs/KNOWLEDGE.md) : bases nommées (PDF, Word, Excel, CSV, Markdown, texte) gardées sur l'appareil, `#` dans
la zone de saisie ou base de projet, `search_knowledge` décidé par le modèle, réponses citées au passage avec
visionneuse ; « Bird sur mesure » : exemples proposés et vérifiés, export JSONL + manifeste. Mesures :
`docs/measures/knowledge-2026-12-10.md` (hit@5 0,847 sur 50 documents ; banc 36 329 / 36 329). **Reste** :
synchronisation scellée des bases, quotas des propositions, embeddings, passage du routeur sur le vrai point d'accès,
OCR des PDF scannés. **Entraînement personnalisé** : plan et coût (< 10 € HT par personnalisation) dans
docs/PERSONALIZATION_TRAINING.md, **à lancer seulement avec l'accord du propriétaire sur le coût**.

## Connecteurs MCP dans le chat (10/12/2026)

**Fait** (docs/MCP.md) : « ajoute le connecteur Notion » ou une adresse https → carte Connecteur (liste vérifiée de
Bird + registre officiel MCP), « Connecter » signé, jeton scellé ou OAuth (DCR + PKCE), outils utilisés dans les tours
ordinaires (6 par tour au plus, écritures confirmées, résultats en cartes, injection neutralisée), « retire … »,
« mes connecteurs », Réglages · Connecteurs ; outil `connect_mcp` du catalogue + exemples + cas d'évaluation + famille
du banc. **Reste** : essayer OAuth contre de vrais services, révocation à la suppression, appliquer la migration
`0015` en production, Bird local par le relais.

## Plus tard

- **Bird local « sur mon ordinateur »** (demande du propriétaire, 29/11 ; esprit agent de bureau local) : Bird
  travaille directement sur les fichiers de la personne, sans que rien ne quitte sa machine.
  - Accès : la personne choisit des **dossiers autorisés** (lecture seule par défaut), visibles en puces dans le chat
    et révocables ; rien hors de ces dossiers, jamais les dossiers système ni les secrets (.ssh, mots de passe).
  - Outils, par ordre : chercher des fichiers (nom, type, date, contenu ; index local), lire et résumer PDF/Word/Excel/
    PowerPoint (déjà su par `read_file`), comparer deux versions, trouver doublons et gros fichiers ; puis écrire dans
    un dossier « Bird » (rapports, diapos, tableaux) ; puis ranger/renommer/déplacer.
  - Garde-fous : toute action qui modifie montre son plan (liste avant/après) et attend « Valider » ; corbeille au lieu
    de supprimer ; journal et « Annuler » ; contenu des fichiers traité comme des données (le garde d'injection
    existant) ; pas de commande système sans accord explicite et bac à sable.
  - Interface : carte « Fichiers trouvés » (aperçu, « Ouvrir », « Afficher dans le dossier »), progression visible,
    panneau « Mon ordinateur » dans les Réglages.
  - Règle du projet : chaque outil = une entrée de catalogue + des exemples d'entraînement + des cas d'évaluation
    (le petit modèle doit choisir l'outil lui-même), mesurés avant/après ; d'abord sur une vraie machine de test.
  - Fait (29/11, étape 1) : **dossiers autorisés** — `~/.bird/folders.json` (0600), `--folder`, API locale
    `/api/local/folders` derrière la garde, refus des racines, du dossier personnel, des dossiers système et des
    secrets (WSL : chemins Windows traduits), suggestion Documents sans accord implicite, panneau Réglages « Mon
    ordinateur · bêta » et puce « 2 dossiers » (Bird local seulement ; rien côté hébergé). Aucun outil n'est encore
    annoncé au modèle : banc des déclenchements inchangé, 2794/2794 avant et après. Suite : chercher des fichiers.
  - Décidé (29/11, propriétaire) : ce mode s'appelle **« mode sécurisé »**. C'est le **seul** mode qui accède au PC,
    et ses conversations **ne sortent jamais** du mode sécurisé (aucun transfert vers Bird local ni vers le mode en
    ligne ; on peut y entrer avec une conversation, jamais en ressortir avec). Étude en cours : OpenClaw et autres
    agents locaux, isolation (lecteur de fichiers séparé, sans réseau, sandboxé par OS).
  - Décidé (29/11, propriétaire) après l'audit de sécurité (`secaudit`, 14 failles confirmées) : **« Mon ordinateur »
    en mode tout en local**, une option cliquable depuis le chat qui ouvre la page servie par Bird local (127.0.0.1,
    avec le secret d'appairage) ; la page hébergée n'accède jamais aux dossiers ni aux fichiers. Une conversation qui
    a lu un fichier est **hors ligne par défaut** : aucune recherche, page, image ou e-mail ne sort sans une carte
    « Autoriser une fois / Refuser » montrant l'adresse et le texte exacts. Lecture par descripteur (safefs), jamais
    de secrets, jamais d'écriture dans les dossiers de la personne. Prérequis : lots 0-5 du durcissement, puis
    `find_files` (carte « Fichiers trouvés ») + catalogue, exemples, évaluations, red team.
- **Bird local au plus près du mode en ligne** (propriétaire, 29/11) : ce qui dépend des clés serveur (photos Pexels,
  Twelve Data, Brave, Wikimedia Enterprise) passe par des **relais** de askbird.io, comme la recherche web
  (`/api/search/relay`) : la clé reste sur Vercel, Bird local n'envoie que la requête ; limites par adresse et par
  jour contre l'abus (puis par compte avec les abonnements), réponse filtrée côté serveur, source marquée « via Bird ».
  En « Mon ordinateur », un relais est une sortie comme une autre : carte d'accord une fois un fichier lu.
- **Wikipédia sans dépendance** : Wikimedia Enterprise (compte gratuit, 50 000 requêtes/mois) en **dernier recours**
  après l'Action API et l'API REST, signalé « via Wikimedia Enterprise » dans la source ; plus tard, copie Kiwix
  auto-hébergée (Railway, ZIM français sans images ≈ 12 Go, volume ≥ 15 Go, `BIRD_KIWIX_URL`).

- **Comptes, quotas et abonnements** (demande du propriétaire, 29/11).
  - **Fait (02/12) : comptes gratuits par code e-mail et mur d'inscription doux** (`docs/QUOTAS.md` § 15) :
    10 messages par jour sans compte, puis « Continuez avec un compte gratuit » (100 messages et 10 missions par
    jour) ; paliers `free` / `pro` dans `bird.profiles` ; `current_user` / `require_user` pour les modules à venir
    (Bird AI Studio). Connexion Google / Microsoft sans e-mail (`docs/SSO.md`, 02/12/2026). Reste : SMTP personnalisé (pour le code par e-mail), synchronisation des conversations (non promise), abonnement.
  - **Fait (30/11) : quota quotidien sans compte** (`docs/QUOTAS.md`). Sur le modèle hébergé, un visiteur sans compte a
    un nombre de messages et de missions du Mode Agent par jour (`BIRD_ANON_DAILY_MESSAGES`, 10 depuis le 02/12 ;
    `BIRD_ANON_DAILY_AGENT`, 2 ; 0 = désactivé ; chiffres proposés, au propriétaire de trancher). Compteur sans base :
    un cookie signé, strictement technique, effacé à minuit. Une régénération compte, un tour refusé ou en panne côté
    serveur ne compte pas. `429 quota_reached` avec `Retry-After` et `RateLimit-*` ; `/api/health` expose la politique
    et le restant. Interface : rien loin de la limite, « Encore 5 messages aujourd'hui. » à l'approche, une carte calme
    à la limite (heure de retour, « Passer sur Bird local · bêta », message conservé dans la zone de saisie). Jamais en
    démo, en Bird local, en mode sécurisé ni sur l'endpoint de l'utilisateur. Le relais de recherche des Bird locaux a
    son plafond quotidien par adresse (`BIRD_RELAY_DAILY`, 300). Mesures : `docs/measures/quota-2026-11-30.md`.
  - **Prêt, à brancher** : le compteur partagé (Upstash Redis par son API REST, variables `UPSTASH_REDIS_REST_*` ou
    `KV_REST_API_*`) qui compte par empreinte quotidienne de l'adresse, pour que vider ses cookies ne suffise pas.
    Codé et testé contre une implémentation simulée ; jamais appelé sur un vrai magasin. À faire : créer la base (région
    UE), poser les variables, vérifier un tour réel, l'inscrire au registre des traitements.
  - **À décider par le propriétaire** : les chiffres ; `BIRD_SIGNING_SECRET` en production (sans lui, chaque
    déploiement remet les compteurs à zéro) ; la lecture RGPD du cookie (§ 11 de `docs/QUOTAS.md`).
  - **Attend les comptes** : les paliers « compte gratuit » et « abonné » (la même mécanique, `Policy.tier`, avec
    l'identifiant du compte à la place de l'identifiant aléatoire et un suivi durable côté serveur) ; « Me prévenir
    quand les comptes arrivent » (absent tant qu'aucune liste d'attente consentie n'existe) ; la pondération des
    tours coûteux par niveau de Réflexion après mesure du coût réel (`quota.COSTS`) ; puis les comptes eux-mêmes
    (connexion simple, données minimales, RGPD) et les abonnements (paiement par un prestataire conforme).
- SearXNG installé avec Bird local sur l'ordinateur (recherche 100 % locale, sans passer par le chat web) : à
  écrire et tester sur une vraie machine ; aujourd'hui Bird local passe par la recherche du chat web (relais).

- Ultra recherche (bêta, comptes autorisés) : des centaines d'itérations par tranches reprises, journal forensique,
  garde-fous RGPD (pas de profilage de personnes privées).
- Connecteurs (`docs/research/connectors-design-2026-11.md`) : correctifs de sécurité d'abord, puis Microsoft 365 en lecture.
- **Versions compressées de Bird S 4B pour les PC (Bird local uniquement ; la production garde le modèle complet).**
  Après les chantiers en cours. Pourquoi : sur une carte de 8 Go, vLLM quantifie aujourd'hui au chargement et lit
  d'abord les 8,5 Go de poids en mémoire vive (102 s de chargement constatés sous WSL avec 1 Go libre).
  - **Fait (28/11)** : `adubrou/Bird-S-4B-FP8` (5,5 Go, FP8 natif de vLLM par blocs 128×128, vision et petites couches
    inchangées ; `scripts/quantize_fp8.py`), dépôt **privé** comme le modèle complet. Qualité face au modèle complet :
    99,3 % du même mot suivant, KL 0,0055 (`docs/measures/fp8-quality-2026-11-28.json`). L'installateur le prend sur
    les cartes de 8 à 11 Go si l'accès est accordé. Reste : test réel sous vLLM sur une carte (fait par le premier
    utilisateur), et décision public / privé.
  - **Fait (29/11)** : `adubrou/Bird-S-4B-GGUF` (privé) — Q4_K_M 2,7 Go et Q5_K_M 3,1 Go avec matrice d'importance,
    Q8_0 4,5 Go, projecteur vision. Face à la pleine précision (texte français fixe) : même mot suivant 88,7 % /
    93,5 % / 97,6 %, KL 0,029 / 0,012 / 0,0013 (`docs/measures/gguf-*`). Vérifié avec llama-server : français,
    JSON au schéma, appel d'outil. Reste : la route « petite carte » de l'installateur (llama.cpp natif sous Windows).
  - W4A16 (GPTQ/AWQ, cartes de 6 Go) : calibration nécessaire, coût et durée à chiffrer avant de lancer.
  - Conversion sur CPU (sans coût) ; qualité mesurée avant/après sur un jeu fixe (perplexité sur un texte français,
    échantillon du banc Bird : JSON, appels d'outils, langue) ; chiffres notés avant toute publication.
  - À décider par le propriétaire : dépôts publics (installation sans compte Hugging Face, recommandé pour les PC)
    ou privés ; publication seulement après son accord.
  - Puis `install.sh` / `install.ps1` choisissent la version selon la carte détectée : ≥ 12 Go → modèle complet ;
    8-11 Go → FP8 ; sans NVIDIA → GGUF ; fiche Hugging Face au ton de Bird (légèreté, liberté d'installer, conçu en
    France ; LICENSE Apache-2.0 d'origine conservé).
- Fiche Hugging Face de `adubrou/Bird-S-4B` (publique) à réécrire au ton de Bird avant toute communication : elle
  donne aujourd'hui le matériel, l'énergie d'entraînement et des formules d'auto-dénigrement (« Bird sait qu'il est
  petit »), contraires aux règles du projet. Avec l'accord du propriétaire.

- Recherche web (02/12/2026, `docs/SEARCH.md`, `docs/measures/search-2026-12-02.md`) : fait — deux instances SearXNG
  « hedged », budget de 9 s, disjoncteurs, fusion RRF des réponses faibles, fraîcheur décidée par le modèle, PDF et
  encodages dans `read_page`. Reste : redéployer SearXNG et sa porte (étapes dans `docs/SEARCH.md`), enregistrer les
  cassettes réelles (`scripts/search_record.py`), régler `BIRD_SEARXNG_HEDGE_S` sur le p75 mesuré, mesurer `recency`
  sur le modèle après le prochain entraînement. Revue du 02/12 corrigée : parts du budget (pool 65 %, relais
  ≤ budget du client, Enterprise), délais coupés par le budget neutres pour les disjoncteurs, `alt_query` bonus
  (niveaux gratuits seulement), garde de `read_page` à l'URL enregistrée exacte, PDF bornés.
- **Recherche sous licence** (risque CGU accepté provisoirement, responsable : l'exploitant de la recherche,
  échéance fin T1 2027) : aujourd'hui SearXNG scrape Bing et Yahoo, contraire à leurs CGU. Faire d'une API sous
  licence le niveau principal — Staan (index européen Qwant/Ecosia, moteur français) ou l'API Brave (attribution
  exigée) selon le banc et le coût par requête — et garder SearXNG en complément ; mesurer avant / après sur
  `scripts/search_eval.py` (scénario `recorded`).

Références : `docs/research/competitors-2026-11.md`.
