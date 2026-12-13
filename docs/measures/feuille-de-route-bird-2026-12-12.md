# Bird · Feuille de route du 12 décembre 2026

[Mise à jour du 13 décembre · audit des blocages, tests de rendu et priorités](audit-documents-2026-12-13.md)

[Studio en blocs, comparaison des captures et essai réel du modèle Full](atelier-vision-studio-2026-12-12.md) · [Prochaines vérifications du Studio et de l’Atelier](#suite-de-laudit-du-studio-et-de-latelier)

[Vérifications des éditeurs et résultats de performance](editeurs-et-reprise-2026-12-12.md) · [Avancement des cinq chantiers et résultats des vérifications](validation-cinq-axes-2026-12-12.md)

[Galerie des thèmes natifs](themes-bird-2026-12-12.md) · [Avancées de l’agent et essais à mener](agent-cli-2026-12-12.md)

[Contrôle des sandboxes](atelier-controle-2026-12-12.md) · [Documents et résultats chiffrés](lecture-ciblee-2026-12-12.md) · [Quatre essais Gemini CLI et Qwen Code 1](agent-prochains-essais-2026-12-12.md)

## Décisions et prochaines actions

La première mesure de qualité est la réussite de la demande vérifiée côté utilisateur. Un commit ou une réponse rapide ne suffisent pas. Les lignes ci-dessous distinguent ce qui a été observé des essais à réaliser.

| Priorité | Chantier | État vérifié le 12 décembre | Prochaine preuve attendue |
|---|---|---|---|
| P0 | Atelier | Le CLI reconnaît un test corrigé même si son délai change. Les écritures non résolues restent visibles. | Identifier les causes des trois tours partiels relevés dans l’échantillon initial. Vérifier les états Railway au-delà du délai d’inactivité. |
| P0 | Bird Image | Collage et import corrigés. Un essai synthétique de retouche chez le fournisseur a pris 79 s. | Recharger le chat, corriger la dernière image et reprendre l’original. Confirmer l’image de référence et une seule consommation par opération réussie. |
| P0 | Documents et versions | Word et PowerPoint conservent les révisions d’un même échange ouvert dans deux onglets. Un conflit de numérotation laisse le choix de conserver une autre version. | Vérifier sur deux appareils la réconciliation des modifications et les limites de stockage des fichiers volumineux. |
| P0 | Présentations | Les comparaisons utilisent des textes et tableaux natifs. Sur le cas des sapins, le contrôle repère les deux en-têtes anglais et les puces copiées. | Évaluer dix premiers jets du modèle sur des sujets variés. Mesurer les faux positifs et le résultat après correction. |
| P0 | Classeur | Après une panne, la barre de formule conserve la saisie de chaque cellule tant que le fichier reste en mémoire. Les grands classeurs livrés sont conservés localement dans les limites du navigateur. | Gérer les modifications Excel concurrentes et récupérer un brouillon après fermeture de la page, avec accord de la personne. |
| P1 | Chat et éditeurs | Un rapport de 20 pages et un classeur de 50 000 lignes ont été modifiés, exportés et relus via les API locales. | Tester les mêmes fichiers dans une conversation longue. Grouper puis répartir les objets. |
| P1 | Mobile | Sur un écran de 320 px simulé, un texte de diapositive passe de 5,6 à 17 px pendant la saisie. Sa taille native est intacte après l’export. | Valider le clavier, la dictée et la rotation sur iOS et Android physiques. |
| P1 | Microsoft 365 | Commandes Windows et Mac contrôlées par empreinte. Complément testé avec hôtes simulés. | Installer sur deux postes réels, créer le budget familial, changer la sélection pendant l’attente et contrôler les formules dans Excel. |
| P1 | Latence et 429 | Les lectures ciblées ont réduit de 86 % et 92 % le texte de deux réponses d’outil. | Mesurer le temps réel par phase, médiane et 95e centile. Suspendre les appels facultatifs uniquement pour la ressource saturée. |
| P0 | Agent | Le contrôle après la réponse de Qwen Code 0.29.9 signale les livraisons manquantes et les défauts de rendu connus. Les essais inspirés de Gemini CLI et Qwen Code 1 restent à mesurer. | Vérifier les livraisons en plusieurs langues. Réduire les anciennes sorties relisibles, préserver les décisions, poser une question sans interrompre une tâche et restaurer uniquement les fichiers choisis. |
| P1 | GitHub | Le chat, le choix du dépôt et la publication utilisent la même connexion OAuth. Refus et changement de compte testés en simulation. | Vérifier le cycle complet sur un dépôt privé de test, y compris la révocation. Étudier le partage volontaire avec un agent Studio. |
| P1 | Catalogue | 14 ajouts, soit 74 services. Inventaire de 17 outils publics supplémentaires et découverte OAuth sur 11 services. | Tester une lecture autorisée puis la déconnexion pour chaque service privé. Afficher les droits réellement accordés. |
| P2 | Environnements | La politique web est accessible dans le projet. | Tester un accès éphémère limité à un domaine, sa révocation et l’absence de secret dans les journaux. |
| P2 | Academy, site et bureau | Parcours et certificats existent. Compagnon de bureau à l’étude après Microsoft 365. | Vérifier les QR imprimés et l’accès invité avec logo partenaire. Mesurer le chargement du site mobile et délimiter le contrôle d’une application. |

## Boucle d’amélioration proposée

1. **À chaque incident**, consigner le résultat attendu, le symptôme et la première étape défaillante. Produire un exemple synthétique et ajouter un test qui échoue avant correction.
2. **Avant chaque publication**, rejouer les cas concernés et les parcours du chat. Rouvrir les fichiers produits. Traiter toute perte de saisie, mauvais destinataire, double écriture ou mauvaise version comme bloquante.
3. **Après publication**, vérifier les domaines et les parcours accessibles. Comparer les résultats à périmètre et charge similaires. Séparer modèle, outils, stockage, rendu et attente. Afficher l’effectif et les échecs avec chaque mesure.
4. **Lors de la revue suivante**, classer les problèmes par fréquence, gravité et coût de résolution. Donner priorité aux pertes de travail, puis aux tâches inachevées, puis au délai. Remplacer chaque incident corrigé par son contrôle de non-régression. Cette cadence reste une proposition, sans lancement automatique de GPU ou de machines.

## Dernière passe sur l’expérience utilisateur

| Écran | Comportement vérifié | Contrôle à poursuivre |
|---|---|---|
| Chat et projets | La bienvenue différée laisse les réglages accessibles. Le sélecteur conserve le nom complet des projets longs. Sur petit écran, le bouton du projet laisse la place au modèle. | Refaire le parcours sur Safari iOS et Chrome Android avec clavier physique et virtuel. |
| Bird Image | Le second téléchargement disparaît quand l’image est décodée et téléchargeable. Une image illisible conserve le fichier de secours. | Valider une retouche avec le fournisseur réel après rechargement. |
| Studio | Le refus temporaire conserve la demande et indique le délai de réessai. Un clic de l’utilisateur reste nécessaire. | Mesurer le délai et la réussite du réessai à charge réelle. |
| Classeur | Deux graphiques issus du même tableau occupent des emplacements distincts, même après un autre bloc. Le pied imprimé dispose de son propre espace. | Vérifier les ancrages après déplacement et changement d’échelle dans Excel. |

[Projet sur mobile](documents-2026-12-12/projet-mobile.png) · [Réessai dans le Studio](documents-2026-12-12/studio-attente.png) · [Présentation sur mobile](documents-2026-12-12/editeur-mobile.png)

Les éléments de la colonne « État observé » sont dans le dépôt ou ont fait l’objet de la mesure indiquée. La colonne de droite précise le prochain résultat à démontrer. Un essai avec un fournisseur simulé ne valide pas ses accès de production.

## Éditeurs et Microsoft 365 en priorité

[Captures et résultats des essais](editeurs-libres-2026-12-12.md) · [Installation dans Office](https://www.askbird.io/?office=1) · [Guide du complément](../../microsoft365/README.md) · [Licences EigenPal](eigenpal-licences.md)

| Chantier | État observé | Prochain résultat à démontrer |
|---|---|---|
| Chat et versions | Une carte ouvre le fichier Office dans un seul panneau. Le bandeau indique la version. Le chat reprend le fichier enregistré. | Comparer deux versions, retrouver précisément les zones modifiées par Bird et rétablir un seul changement. |
| Word | Barre de sélection, six polices, quatre interlignes, styles, listes, tableaux et conservation de sauts de page explicites. Bird peut cibler l’occurrence sélectionnée dans la version enregistrée. Le texte peut se redistribuer. | Prendre en charge les commentaires et comparer le rendu à Word sur 20 pages avec images flottantes. |
| PowerPoint | Miniatures actualisées pendant l’édition, texte, tableaux, repères d’alignement, déplacement, duplication, ordre et présentation dans le panneau. [Exemple sur mobile](documents-2026-12-12/eiffel-mobile.png). | La sélection multiple et six alignements sont disponibles. Vérifier les groupes, les ombres et les graphiques dans PowerPoint. |
| Excel | Somme, moyenne et erreurs de sélection dans la grille. Menu de téléchargement utilisable quand les boutons reviennent à la ligne. Déplacement des graphiques au clavier, à la souris ou au doigt. | Refaire l’essai sur 50 000 lignes en isolant le coût du défilement. Tester un filtre, une modification, un recalcul et le déplacement du graphique sous zoom. |
| PDF et sources | La révision désigne une page. Les possibilités de modification dépendent de la présence du fichier source. | Identifier le texte, les images ou le scan. Préserver les annotations et contrôler la page reconstruite par rapport à l’original. |
| Code et images du document | L’agent peut réviser une version enregistrée. Un contrôle signale les livraisons vides ou incomplètes pendant son travail. | Modifier une illustration dans le chat puis remplacer uniquement son emplacement dans les trois formats, avec source et texte de remplacement. |
| Microsoft 365 | Commandes Windows et Mac vérifiées par empreintes SHA-256, archives et diagnostic. Conversation, sélection explicite, historique, aperçu et confirmation des écritures. Hôtes Office simulés. | Essai sur un tenant Microsoft 365, d’abord Excel, puis Word et PowerPoint. Vérifier la connexion, les restrictions d’organisation, les erreurs partielles et les modifications simultanées. |
| Agent | Le volet appelle Qwen Code 0.29.9. La [mesure du Full](endpoint-full-latence-2026-12-12.md) décrit le correctif de contexte et les tests avec le modèle réel. | Après reprise du Full, établir les taux de réussite par application sur des consignes inédites. Publier le temps jusqu’à la première proposition valide et jusqu’à sa relecture. |

### Nouveaux scénarios à intégrer aux contrôles de publication

| Ordre | Cas | Critère de réussite |
|---|---|---|
| 1 | Deux onglets et une proposition en attente | Modifier le titre dans un autre onglet. La proposition ancienne ne doit pas écraser le titre. Proposer de la recalculer sur la dernière version. |
| 2 | Coupure au milieu d’un lot Office | Après deux actions sur quatre, couper le réseau. Relire le document et distinguer les actions effectuées, absentes et incertaines avant toute reprise. |
| 3 | Sélection longue et clavier mobile | Sur une sélection en bas de page, ouvrir le clavier puis changer l’orientation. Garder la sélection visible, le document sur sa feuille et les commandes accessibles. |
| 4 | Chiffres communs à trois livrables | Modifier un prix et renommer une feuille. Vérifier les valeurs, unités et dates du classeur, du tableau Word et de la présentation, sans toucher aux autres passages. |
| 5 | Contrôle visuel avant livraison | Détecter titres coupés, textes hors cadre, visuels manquants, tableaux débordants et contrastes insuffisants. Présenter à l’agent la page ou la zone à corriger. |
| 6 | Accessibilité de l’éditeur | Parcourir la barre contextuelle, annoncer la sélection et retrouver le point d’insertion au clavier, au lecteur d’écran et avec un zoom de 200 %. |

### Incidents à suivre après le déploiement

| Priorité | Contrôle | Critère |
|---|---|---|
| P0 | Budget de sortie Office | Détecter un plafond de réponse réduit à un jeton et enregistrer uniquement le plafond et le motif d’arrêt. |
| P0 | Somme sur les montants affichés | Résultat de 166,50 € sans écriture obtenu sur le Full et l’API locale. Rejouer la sélection dans Excel avec des lignes masquées et des cellules vides. |
| P1 | Correction du budget | Modifier un montant dans Excel, joindre les valeurs à nouveau, puis demander un ajustement. Préserver la saisie manuelle et la formule. |
| P1 | Navigation PowerPoint | Mesurer le temps de navigation sur 50 diapositives avec des photos et graphiques. Comparer les miniatures après modification avec les pages exportées. |
| P1 | Installation en entreprise | Signer et valider les programmes Windows et Mac, puis tester le déploiement par un administrateur de tenant. |

## Décision de production

**Mise à jour à 20 h 51 UTC.** Après le dernier essai de présentation, le Full a été remis en pause. Le GGUF est resté en pause. Les deux endpoints affichent zéro réplique prête. Le Full reste le modèle sélectionné pour la prochaine reprise. Aucune génération hébergée n’est disponible pendant la pause.

Le 12 décembre, Bird 35B Full est devenu le seul modèle hébergé actif sur askbird.io. L’API de santé l’a confirmé avant la pause. Deux conversations temporaires sans choix explicite de modèle ont renvoyé `bird-35b` dans les données d’usage. Le GGUF Q8 est en pause, sans réplique active. Le [relevé d’inférence](inference-full-gguf-2026-12-12.md) détaille les essais et la configuration.

## Priorité à la continuité du document

**Fil conducteur.** Ouvrir le fichier joint ou livré, le modifier à la main et l’enregistrer. L’agent doit repartir de ces octets, conserver les objets non concernés et rendre une nouvelle version vérifiable dans l’application d’origine. La correction d’un nombre doit rester possible sans lancer le modèle.

| Priorité | Travail identifié pendant les essais | Critère de validation |
|---|---|---|
| P0 | Fiabilité du rendu | Sur un jeu commun de DOCX, PPTX et XLSX, comparer les vues avant et après sauvegarde. Vérifier la pagination, les tableaux fusionnés, les polices, les objets masqués, les formules et les données de chaque graphique. Lire le résultat dans les applications cibles. |
| P0 | Versions concurrentes | Enregistrer dans deux onglets puis faire écrire l’agent sur la version antérieure. Prévenir toute perte, présenter les deux versions et permettre d’en conserver une copie. Aujourd’hui l’empreinte vérifie le fichier transmis et le panneau bloque l’envoi d’un brouillon non enregistré. |
| P0 | Reprise après coupure | Simuler une coupure, la fermeture de l’onglet et une déconnexion au milieu d’une sauvegarde. Restaurer le brouillon uniquement pour le bon compte. Un fichier conservé sur cet appareil est soumis aux plafonds locaux et à l’expiration, jusqu’à 30 jours pour les gros fichiers. |
| P0 | Réviser un document composé | L’insertion de tableau Word et la réorganisation de diapositives simples sont vérifiées. Étendre aux cellules fusionnées, images, références, animations et notes. Vérifier chaque révision dans Office. |
| P1 | Word et révision | Déplacer des tableaux entiers, gérer les sauts, l’habillage, les en-têtes et les commentaires. Vérifier les changements suivis et les champs de sommaire sur un rapport long. |
| P1 | PowerPoint et composition | Répartir et grouper la sélection multiple. Valider les masques, la superposition, le recadrage des images et le rendu sur projecteur. |
| P1 | Excel et restitution | Vérifier les références entre feuilles et l’ancrage des graphiques. Changer un prix, contrôler le total recalculé dans Excel, puis retrouver la bonne valeur dans le tableau Word et le graphique PowerPoint. |
| P1 | Coût et délai utiles | Mesurer le temps jusqu’au premier résultat vérifié puis jusqu’au fichier ouvert et relu. Séparer temps de l’Atelier, appels du modèle, rendu, reprises et attente de l’utilisateur. |

**Preuves et limites.** Le [cas Word](../../tests/e2e/documents_docx.spec.js) remplace 240 par 260 élèves en conservant la mise en forme, douze cellules, une image et un lien. La [coédition](../../tests/e2e/native_coedit.spec.js) contrôle les octets transmis au tour suivant. Le [cas Excel](../../tests/e2e/workbook_delivered_edit.spec.js) couvre la formule, la sélection, la réouverture et la restauration. Le chat est simulé dans ces parcours. Le CLI réel a aussi été testé avec des réponses programmées. Les [essais avec le Full](qwen-completion-2026-12-12.md) sont distincts.

La gestion des [reprises de Gemini CLI](https://github.com/google-gemini/gemini-cli/blob/2ecf9dce45c43d3277b417a482ec70965cc66203/packages/core/src/utils/retry.ts#L525-L545) a inspiré un nouvel essai borné du relais sur les refus temporaires avant toute sortie. Le contrôle de fin reste à Qwen Code.

## Priorité immédiate

| Chantier | État observé | Prochain résultat à démontrer |
|---|---|---|
| [Bird 35B Full](inference-full-gguf-2026-12-12.md) | Une A100 de 80 Go, 65 536 jetons. Lecture de facture, appel d’outil et réutilisation du résultat vérifiés après correction de vLLM. | Évaluer deux séquences simultanées en conservant la vision et la fenêtre actuelle. Mesurer attente, coût et taux de réussite. |
| [Fast et Q8](inference-full-gguf-2026-12-12.md) | Partie 2 restaurée depuis OVH, les dix parties sont sur le Hub. Q8 chargé et testé à 160 000 jetons avec deux emplacements. Endpoint en pause. | Conserver la solution de repli. Lors d’un essai autorisé, comparer la qualité des livrables sur les mêmes briefs que le Full. |
| Modèle réellement utilisé | Le chat de production a répondu avec le Full avant la pause. Le relais, sa sonde et les deux parcours Qwen Code utilisent le même profil. Le relais refuse une session dont le profil ne correspond pas au modèle choisi. | Vérifier sur compte de test que le modèle sélectionné, le modèle appelé et la consommation affichée concordent même en cas d’incident. |
| Disponibilité du chat | Le Full est le choix de production. Full et Fast sont en pause. Le chat garde le brouillon en cas d’indisponibilité et propose « Vérifier ». [Preuves de reprise](reprise-chat-2026-12-12.md). | Alerter en cas de perte du modèle actif et suivre le délai de reprise sans réveiller une autre machine. |
| Capacité des Ateliers | 30 places partagées à la demande, deux par compte. Admission concurrente vérifiée sur PostgreSQL local. | Mesurer sur Railway le démarrage, le taux de succès et le coût pour 1, 5, 15 puis 30 comptes. Contrôler le rangement dans les deux services. |
| Attente et erreurs 429 | Le relais de l’Atelier distingue la saturation du modèle et les quotas par minute, heure ou jour. Le panneau Session explique les deux plafonds de machines lorsqu’un projet passe à l’agent classique. | Répartir les tours entre comptes et éviter qu’une longue série d’appels d’un projet monopolise le modèle. Montrer quand une attente est réelle et quand il faut réessayer. |
| Performance du modèle | Sur une nouvelle entrée de 5 863 jetons, premier jeton en 0,54 s sur le Full et 1,88 s sur Q8. Le rejeu immédiat favorise Q8. | Mesurer le délai jusqu’à la première réponse utile du chat, médiane et 95e centile, en distinguant le démarrage de l’Atelier, l’inférence et les outils. |
| Agent et Qwen Code | Le CLI 0.29.9 décide de la fin de son tour. Les comptes connectés, gratuits compris, sont éligibles au code, à la création Word et PowerPoint et aux reprises sans ambiguïté. [Les lectures répétitives](atelier-lectures-2026-12-12.md) déclenchent un conseil. | Valider le parcours connecté complet avec le vrai chat, une VM neuve, la bonne branche Git, deux versions de document, une question et une reprise après fermeture. Vérifier les demandes mixtes. |
| Tâches longues | La reprise retrouve certains résultats et préserve une question en attente. Un reçu ne maintient pas à lui seul un processus en vie. | Continuer le travail après fermeture du navigateur et redémarrage du serveur, reprendre sans dupliquer une commande, permettre l’annulation depuis une autre session. |
| Word et PowerPoint | Production par script natif et aperçu du fichier livré. Après la fin décidée par Qwen Code, Bird vérifie chaque fichier attendu et indique les livraisons partielles. Un essai avec le vrai modèle a produit un graphique modifiable, une note et un tableau cohérent. Des répétitions de titres subsistaient. | Tester dix briefs variés et leurs corrections, dont la tour Eiffel. Contrôler les sources, les chiffres, les photos, le contraste, les chevauchements et les conclusions utiles. Distinguer une version simplifiée. |
| Éditeur et PDF | Les fichiers Office pris en charge s’ouvrent dans le panneau du chat, agrandissable sur ordinateur. La page rendue sert de référence. La vue de travail Word est simplifiée et certains objets restent en lecture seule. | Étendre le scénario CSRD testé sur deux écrans à un rapport avec sections et notes de bas de page. Comparer aperçu, fichier téléchargé et version rouverte, modifier une seule page puis annuler. Pour un PDF, distinguer la révision de la page et la modification éventuelle de sa source. |
| Excel et données | Grille sur XLSX, reprise du fichier édité, historique, déplacement des graphiques et saisie de plages ou de noms de feuille. Les anciens formats peuvent nécessiter une copie des valeurs. | Rejouer le cas des loyers avec cellules vides, dates et formules. Vérifier les calculs entre feuilles, les graphiques et les grands classeurs. Refuser toute somme partielle sur des lignes absentes de la grille. |
| Code et Git | L’Atelier peut produire et relier HTML, CSS et JavaScript. Le contrôle Chromium détecte des liens manquants, erreurs et débordements. | Rejouer le site des châteaux de la Loire, intégrer de vraies images créditées, comparer aperçu et ZIP hors ligne, vérifier les interactions à 360 et 1 440 px et deux reprises Git. |

## Expérience et usages

| Chantier | État observé | Prochain résultat à démontrer |
|---|---|---|
| [Bird Desktop](../prototypes/bird-desktop.md) | Étude d’un compagnon signé pour agir directement dans une application Windows ou macOS. | Tester une opération sur une sélection explicite, l’arrêt local immédiat, la vérification et l’annulation sans modifier les autres fenêtres. |
| [Coédition de documents](editeurs-libres-2026-12-12.md) | La sauvegarde native est relue de façon indépendante. Les moteurs libres ont été évalués sur des fichiers de test. | Comparer la version effectivement reçue par le modèle, celle enregistrée et celle affichée après réouverture dans Microsoft 365. |
| [Bird dans Excel, PowerPoint et Word](../../microsoft365/README.md) | Volet Office.js, manifeste, connexion et API de proposition intégrés. | Vérifier les trois applications Microsoft 365 réelles et leur mode de distribution avant de généraliser. |
| [Navigateur et poste](../prototypes/README.md) | La maquette montre un accord limité à un onglet. | Essayer une extension sur un formulaire fictif, arrêter au changement de cible et exclure les champs sensibles. Étudier ensuite les applications locales une par une. |
| Bird local | L’installateur vérifie les parties attendues du modèle choisi et son projecteur avant de lancer le serveur. | Vérifier aussi les tailles exactes et les empreintes des fichiers. Tester la reprise après coupure et le fonctionnement hors ligne. |
| Mesures de l’empreinte | Les estimations historiques dépendent du GPU et de la charge du serveur. | Recalibrer séparément Full et Fast après stabilisation du matériel et de la quantification. Afficher la portée et l’incertitude de la mesure. |
| Clarté de l’interface en continu | [Suites locales](../../scripts/check_chat_ux.py) couvrent les menus, l’accueil, la reprise et la révision de fichiers. | Revoir les captures de chaque parcours modifié avant publication. Compléter les tests avec clavier virtuel, texte agrandi et appareils physiques. |
| Sélecteur de modèles | Le modèle et son état apparaissent en premier. Un curseur illustré par des oiseaux permet de choisir la réflexion au clavier ou au doigt. Les détails et les modèles en réserve sont repliés. | Valider la transition entre deux modèles réellement disponibles. Préserver le brouillon et les pièces jointes compatibles. |
| Accès GitHub | « Connecter GitHub » et « Nouveau projet » précèdent les récents. Le menu montre le dépôt et la branche choisis. | Valider avec un dépôt de test privé et une autorisation réelle la connexion, la publication après confirmation et la révocation. |
| [Environnement du projet](../atelier-environnement-projet.md) | Le menu du projet ouvre la rubrique Environnement dans Session. La machine, la branche, le réseau du terminal, les réglages Web et les connecteurs sont réunis. | Ajouter les variables de configuration, les paquets et la préparation reproductible de la machine, avec validation et retour à la version précédente. |
| Réseau et recherche | Les pages publiques de l’Atelier peuvent être désactivées, limitées à huit domaines exacts ou lues sur demande dans le chat. Le terminal conserve ses propres limites. | Ajouter une demande d’accord explicite pour un domaine, limitée à une tâche ou au projet. Vérifier la révocation pendant une tâche et les redirections. |
| Coffre de secrets | Les connexions aux services passent par Bird. Le gestionnaire de secrets personnalisés reste à construire. | Chiffrement par compte et projet, destination et usage limités, remplacement et révocation. Vérifier qu’aucune valeur ne traverse le chat, Git, les journaux et la machine partagée. |
| Chat et mobile | Séparation des pièces jointes entre conversations et reprise après refus vérifiées sur Chromium avec des tailles d’écran de téléphone et d’ordinateur. | Vérifier sur appareils physiques la barre du navigateur, le clavier, la rotation et les grandes polices. Garder le fil défilable et les actions accessibles à une main. |
| Studio et connecteurs | Le catalogue contient 74 entrées dans 12 catégories. Les outils sont repérables par usage, avec des logos et un accès depuis les menus. | Vérifier les services les plus demandés avec un vrai compte autorisé, de la connexion à la révocation. Afficher droits effectifs, dernière vérification et indication claire des accès à renouveler. Simplifier la création d’un agent Studio. |
| Bird Image | Création et retouche partagent le plafond d’une image quotidienne hors administration. L’insertion dans Office dispose de contrôles dédiés. | Enchaîner import, retouche, traduction et insertion. Vérifier la conservation de l’original, la bonne image au tour suivant et l’absence de double débit en cas de coupure. |
| Bird Academy | Les huit parcours enseignent l’IA générale. Progression invitée ou liée au compte du chat, certificat par parcours et certificat d’ensemble après les huit réussites. | Tester la synchronisation entre appareils, le scan des QR imprimés et les liens anciens. Ajouter des exercices adaptés aux métiers avec correction expliquée. |
| Academy pour les entreprises | Le créateur peut composer un parcours sans compte et le partager par lien. Les contacts et configurations relèvent de l’administration. | Vérifier le parcours complet avec logo et certificat personnalisé, expiration et révocation du lien, contrôle de la marque, accès invité et confidentialité du contact. |
| À propos et communication | Page bilingue, illustrations en laine et contact. [Post LinkedIn](../marketing/linkedin/bird-academy.md) et [illustration](../marketing/linkedin/bird-academy.png) préparés. | Film des petits robots intégré à la fenêtre et à la page À propos, chargé à la demande. Vérifier la lisibilité des sous-titres sur iPhone et Android. |

## Suite de l’audit du Studio et de l’Atelier

| Priorité | Chantier | État et prochain contrôle |
|---|---|---|
| P0 | Vision dans la boucle Qwen Code | Le CLI reçoit les captures Playwright avant et après correction. Vérifier sur une machine Railway du parc que la version du vérificateur et les capacités du modèle correspondent à celles du banc local. |
| P0 | Confiance dans les résultats | Les captures du chat sont celles de la version enregistrée. Tester également une page lente, une révision concurrente et un refus du modèle. Ne jamais présenter une vue non analysée comme vue. |
| P0 | Sauvegarde Office | Le bouton d’ajout est bloqué pendant l’écriture. Étendre le scénario de coupure et de réessai à un classeur volumineux avec formules et graphiques. |
| P0 | Actions en double | Le moteur relit la décision sous verrou. Simuler une coupure après réception par le service tiers et avant enregistrement de sa réponse. Prévoir une clé d’idempotence chez le fournisseur quand elle existe. |
| P1 | Studio visuel | Le parcours linéaire se modifie dans les consignes. Comparer deux versions sur la même entrée et montrer les outils effectivement appelés et les sources jointes. |
| P1 | Scénarios dans le navigateur | Tester des parcours en plusieurs actions, par exemple ouvrir un menu, filtrer puis valider un formulaire local. Conserver la capture de l’étape qui échoue, liée à sa révision. |
| P1 | Coût et vitesse | Mesurer séparément l’ouverture de Chromium, la capture et la lecture par le modèle. Réutiliser une analyse uniquement à contenu, thème et largeur identiques. |
| P1 | Session | Vérifier les sources, les noms de fichiers accentués, la fermeture au clavier et le partage sur téléphone avec des conversations longues. |
| P2 | Branches dans le Studio | Concevoir une condition typée avec deux sorties et un contrôle de boucle. Prévisualiser les permissions requises avant tout appel à un connecteur. |

## Prochaines vérifications après la fenêtre de pause

| Priorité | Chantier | Critère de réussite |
|---|---|---|
| 1 | Contacts et prospects | Vérifier le retrait du consentement, la purge après un an et le traitement des rappels en attente. Éviter les doublons lors des saisies simultanées. |
| 1 | Newsletter | Préparer la confirmation par e-mail et le lien de désinscription avant toute campagne. Ne jamais utiliser les rappels seuls pour une campagne. |
| 1 | Agent et Atelier | Rejouer les échecs multi-tours et mesurer la latence du premier résultat utile, le taux de réussite et la durée d’attente d’une machine. |
| 1 | Éditeurs | Reprendre un document complexe après modifications humaines, vérifier le fichier Office natif et la conservation des modifications après coupure. |
| 2 | Chat mobile | Sur appareils physiques, tester la rotation, le clavier, les grandes polices et la lecture du film. |
| 2 | Connecteurs | Vérifier les autorisations GitHub, la révocation et une reconnexion sans saisie d’un deuxième jeton. |

## Six chantiers ajoutés après la bascule

| Ordre | Chantier | Premier critère de réussite |
|---|---|---|
| 1 | Repérer les détours de l’agent | Une multiplication et un pourcentage simples donnent la bonne valeur en un seul appel à la calculatrice, sans démarrer Python. Le test du chat a montré jusqu’à deux échecs masqués par une bonne réponse finale. Compter séparément les reprises, leur coût et les erreurs finales. |
| 2 | Vérifier le modèle de bout en bout | Après chaque livraison, vérifier automatiquement la concordance entre le modèle annoncé, la fenêtre d’inférence, l’usage du chat, la session de l’Atelier et le profil du relais. Alerter en cas d’écart, y compris si un modèle en réserve reçoit une requête. |
| 3 | Réduire le temps avant la première réponse utile | Sur un jeu constant de conversations courtes et longues, mesurer le poids du message système, des outils, de l’historique et des suggestions. Tester un catalogue chargé à la demande. Écarter le changement si le choix des outils ou la qualité baisse. |
| 4 | Tester la cohérence entre livrables | Modifier une donnée dans un classeur puis retrouver la bonne valeur dans le graphique PowerPoint et le tableau Word. Une version antérieure reste consultable et les cellules non concernées ne changent pas. |
| 5 | Reprendre sans doublons | Couper la connexion pendant un export, une retouche ou une action de connecteur. La reprise retrouve le livrable avec son identifiant et évite un second débit ou une seconde action externe. |
| 6 | Donner un diagnostic simple des connecteurs | Depuis le catalogue, afficher les droits demandés et proposer un test de lecture sans écriture. Si l’autorisation a expiré, proposer la reconnexion puis reprendre la demande originale après accord. |

Les points 2 à 6 sont proposés. Pour le premier point, les opérations simples sont prises en charge par la calculatrice et couvertes par des tests. La mesure agrégée des reprises reste à construire.

## Renforcer l’agent

| Priorité | Chantier supplémentaire | Scénario de validation |
|---|---|---|
| P0 | Conserver la bonne image | Joindre un portrait, demander « ameliore le met le dans un avion », puis « garde le pilote, au coucher du soleil ». Vérifier la référence utilisée à chaque tour, tester le retour à l’original, changer de conversation et confirmer qu’aucune photo ne traverse cette limite. |
| P0 | Détecter les répétitions inutiles | Simuler deux échecs identiques. Proposer au modèle le motif précis et les autres outils disponibles. Qwen Code décide de la suite et de la fin de la tâche dans le budget restant. |
| P0 | Vérifier les fichiers avant de promettre une livraison | Rouvrir le fichier livré, vérifier les pages, les données attendues et les images. Pour un site, lancer son point d’entrée et tester une interaction. Présenter ce qui manque si un contrôle échoue. |
| P0 | Distinguer une source bloquée d’une absence de résultat | Rejouer le cas de la tour Eiffel. Après un refus d’accès, tenter les sources autorisées, vérifier l’image et sa licence, conserver le crédit dans le fichier hors ligne. |
| P1 | Préserver les consignes dans les tâches longues | Au bout de vingt tours, reprendre après fermeture. Vérifier la bonne version, les corrections demandées, la langue et les contraintes initiales malgré la réduction de l’historique. |
| P1 | Diagnostiquer les pannes de l’Atelier | Distinguer manque de place, démarrage lent, modèle occupé et outil indisponible. Sur un compte standard, vérifier la machine, le CLI, deux versions Git puis la libération de la place. |
| P1 | Rendre la validation plus simple | Laisser les lectures autorisées se dérouler. Regrouper les demandes d’accord par action externe, préciser la destination et le contenu avant envoi et vérifier qu’un refus n’arrête pas le reste du travail. |
| P1 | Évaluer les régressions à chaque nouvelle version | Même série de demandes anonymes pour chaque moteur. Vérifier résultats, qualité des fichiers, durée totale, appels évitables et coût par tâche réussie. Publier aussi les cas ignorés. |

## Capacité et attente

Le réglage vérifié dans Vercel est `BIRD_ATELIER_FLEET_CAP=30`, `BIRD_ATELIER_CAP=2`, `BIRD_ATELIER_POOL=0` et `BIRD_ATELIER_IDLE_MIN=15`. Le [plafond Railway Hobby](https://docs.railway.com/sandboxes#sandboxes-per-environment) est de 50 par environnement. La facturation dépend des ressources consommées. Une machine active ou en préparation occupe une place. Un même compte qui utilise deux projets peut en occuper deux. L’Atelier documentaire dispose de son propre projet.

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

[Flux HTTP](flux-http-2026-12-12.md) · [Reprise du chat et remise des fichiers](reprise-chat-2026-12-12.md) · [Contrôles du sélecteur](../../tests/e2e/model_picker.spec.js) · [Parcours GitHub et environnement](../../tests/e2e/repo_picker.spec.js)

[Contrôle de fin et essais Hugging Face](qwen-completion-2026-12-12.md) · [Architecture et inférence](audit-architecture-inference-2026-12-12.md) · [Documents natifs](native-office-2026-12-12.md) · [Projets web](atelier-web-2026-12-12.md) · [Reprise du plan](atelier-plan-2026-12-12.md)
