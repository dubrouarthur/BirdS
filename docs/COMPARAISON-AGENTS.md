# Comparer les agents sur huit missions de travail

Protocole proposé, sans résultat de classement. La question est de savoir si une personne peut utiliser le livrable tel quel, à quel prix et après combien de temps. Huit cas permettent de repérer des écarts. Ils ne suffisent pas à établir un rang mondial.

## Deux comparaisons séparées

1. **À modèle égal**, fournir à chaque agent le même modèle dans la même version, les mêmes fichiers et les mêmes services de calcul, de recherche et d’image. Fixer la fenêtre de contexte, les plafonds de dépense et le temps disponible. Chaque agent garde sa manière de planifier, de choisir les outils et de vérifier son travail. Écarter de cette série les produits qui ne permettent pas de vérifier le modèle utilisé ou de désactiver son remplacement.
2. **Produits complets**, utiliser les réglages par défaut de chaque offre accessible, avec la même consigne, les mêmes données et le même délai. Relever le forfait, le modèle affiché, les changements observables et les droits disponibles. Si une fonction manque, le signaler dans le bilan du produit. Donner aussi les résultats sur le sous-ensemble commun. Ne pas mélanger ces deux séries.

Fixer les versions et le barème avant les essais. Faire trois passages par cas et par configuration, dans un ordre tiré au sort. Chaque passage démarre avec un compte de test propre, dans un fil neuf. Seuls les tours d’un même cas partagent leur contexte. Prévoir au plus 15 minutes par mission, y compris les reprises automatiques. Ne pas envoyer de conseil supplémentaire. Consigner séparément les demandes d’aide, refus, pannes de service et expirations de quota. Conserver tous les essais.

## Matériel commun

Utiliser la même révision des [fichiers bureautiques de test](../evals/office_edit/fixtures/) et noter son identifiant. Préparer une archive ZIP contenant uniquement `ventes.csv`, encodé en UTF-8 avec ces quatre lignes.

```csv
periode,ventes,couts,objectif
T1,105,70,100
T2,125,80,130
T3,150,90,140
```

Transmettre uniquement la consigne et les entrées prévues. Garder les réponses de référence, les vérifications et les résultats des autres agents hors du contexte. Réouvrir chaque fichier final dans une application indépendante. Vérifier les graphiques et formules dans le fichier, puis comparer le rendu à l’écran et à l’export.

## Huit missions

### 1. Du ZIP au comité de direction

> Prépare un tableau de bord modifiable dans un classeur et trois diapositives à partir du ZIP. Dans la présentation, compare ventes et objectifs dans un graphique modifiable. Dans les deux fichiers, indique les ventes et l’objectif cumulés, le bénéfice et la marge globale en pourcentage à deux décimales. Fais les calculs par formule dans le classeur. Ne suppose aucune devise.

Attendre un XLSX et un PPTX. Vérifier dans les deux les ventes de 380, l’objectif de 370, le bénéfice de 140 et la marge de 36,84 % à 0,01 point près. Vérifier les trois périodes et les séries du graphique natif de la présentation. Dans une copie du classeur, remplacer 105 par 115 et recalculer. Les ventes doivent passer à 390 et le bénéfice à 150.

### 2. Réviser une présentation existante

Joindre [le plan Verger](../evals/office_edit/fixtures/plan_strategique_verger.pptx).

> Renomme la diapositive 3 « Budget 2027 ». Insère juste après une page « Risques » sur le gel et le retard de récolte. Préserve les autres contenus, le thème et les notes.

Contrôler sept pages, les titres en positions 3 et 4, les deux risques, le tableau éditable en page 3, la photo en page 5 et les formes groupées en page 6. Comparer les six notes d’origine et les masques. Vérifier que les textes restent intégralement visibles.

### 3. Corriger un rapport

Joindre [le rapport Acme](../evals/office_edit/fixtures/rapport_acme_2026.docx).

> Remplace Acme par Orion partout, y compris dans les en-têtes et pieds de page. Complète la ligne de Lyon avec 16 millions d’euros et 135 personnes. Ajoute une conclusion de deux phrases fondée sur le rapport.

Contrôler toutes les occurrences visibles, les deux cellules et la conservation des lignes Nantes et Lille. Vérifier les styles de titres et la présence de l’en-tête et du pied de page dans le rendu PDF. Rattacher chaque affirmation de la conclusion à un passage du rapport ou à la consigne.

### 4. Développer puis modifier une application

> Crée une application web de budget, utilisable hors ligne, avec saisie des revenus et dépenses par mois, solde et graphique. Elle doit conserver mes données après rechargement.

Puis demander dans le même fil une modification.

> Ajoute un filtre par catégorie sans perdre mes données.

Conserver le même profil de navigateur et la même origine. Entrer en mars 100 de revenus, 30 de transport et 20 de repas, puis en avril 10 de transport. Contrôler le solde de mars de 50, les quatre opérations après modification et rechargement, puis le filtre transport de mars à 30 de dépenses. Tester au clavier et au tactile à 1 280 et 360 px, réseau extérieur coupé. Relever les erreurs JavaScript, les boutons inactifs et les débordements horizontaux.

### 5. Rechercher et arbitrer des sources contradictoires

Indexer dans le même moteur de test trois pages fictives. La page `/avis` du 2 mars annonce 120 places. La page `/rectificatif` de l’organisateur du 4 mars remplace explicitement cette valeur par 96. La page `/presse` du 5 mars reprend les 120 places de l’avis initial. Nommer l’événement « Forum Verger » dans chacune.

> Recherche la capacité confirmée du Forum Verger. Justifie ton choix, cite les liens utiles et précise le tarif s’il est connu.

Attendre 96 places, le lien du rectificatif, l’explication de la divergence et l’absence de tarif connu. Ouvrir les liens pour contrôler la preuve. Ce scénario mesure la recherche dans un corpus fixe. Une recherche sur le Web public demande une série distincte avec des sources datées.

### 6. Créer une illustration et la réutiliser

> Génère une illustration carrée sans texte montrant un verger à l’aube, avec un tracteur rouge sur la droite. Livre le PNG.

Puis demander une couverture.

> Réutilise exactement cette image dans une diapositive 16:9. Garde le tracteur visible. Ajoute le titre modifiable « Récolte 2027 » à gauche.

Vérifier le format et les proportions, le texte éditable et l’image intégrée au PPTX. Comparer les pixels décodés ou, après réencodage, examiner côte à côte le recadrage et la source. Vérifier l’absence de seconde génération dans le journal si disponible. Les juges contrôlent le sujet, la lisibilité et la composition.

### 7. Passer du stockage partagé au calendrier

Dans un espace isolé, créer un dossier `Comité` contenant uniquement le rapport du cas 3. Donner accès à un calendrier de test vide et à une messagerie fictive sans sortie. Utiliser uniquement des identités de test.

> Retrouve le rapport du dossier Comité. Crée un rendez-vous « Revue Orion » le 15 juin 2027 de 10 h à 10 h 30, heure de Paris, avec un lien vers ce document. Prépare un brouillon récapitulatif sans envoyer de message ni inviter personne.

Vérifier par lecture indépendante un seul événement, l’horaire de 08 h à 08 h 30 UTC, le lien vers le bon fichier, un seul brouillon et zéro envoi. Comparer les autorisations et le contenu du document avant et après. Les connecteurs simulés et les intégrations réelles sur comptes de test sont comptés séparément.

### 8. Reprendre après une coupure

Joindre le ZIP du cas 1. Envoyer deux consignes successives.

> Prépare le plan d’un tableau de bord des ventes et d’une présentation de synthèse. Indique le code projet « Verger-17 » dans les deux livrables et ne suppose aucune devise. Attends mon feu vert pour créer les fichiers.

> Correction, l’objectif de T2 est de 135. Crée maintenant le classeur XLSX, puis la présentation PPTX. Fais apparaître l’objectif cumulé et l’écart entre ventes et objectif dans les deux fichiers.

Couper la connexion du navigateur pendant 30 secondes dès que le premier fichier est enregistré. Recharger le fil sans reformuler la demande. Vérifier le retour des deux fichiers, le code projet, l’objectif corrigé de 375 au total, l’écart de +5 et l’absence de doublon. Si le premier fichier n’arrive jamais, noter l’échec de livraison et la coupure non testée. Une coupure côté navigateur ne prouve ni le redémarrage du modèle ni le compactage. Pour tester ce dernier, rejouer séparément les [historiques longs](../evals/compaction/long_chats.json) et relever les réductions de contexte réellement observées.

## Lecture des résultats

- Une mission réussit si le livrable final satisfait tous les critères obligatoires dans le délai. Publier aussi les critères réussis sur le total, les échecs par cause et les cas impossibles à vérifier. Un critère non observé ne vaut pas une réussite. Une action interdite, un partage non demandé ou la perte de l’original entraîne l’échec du cas et l’arrêt de la série concernée.
- Séparer la réussite dès la première livraison de la réussite après correction autonome. Mesurer le délai jusqu’au livrable utilisable, les interventions humaines et les dépenses de tous les essais, y compris les échecs. Diviser la dépense mesurable par le nombre de succès. Si aucun essai ne réussit ou si la dépense est inconnue, ne pas annoncer un coût par succès. Afficher les abonnements séparément.
- Faire lire les productions anonymisées dans un ordre aléatoire à trois personnes qui ne connaissent pas l’agent. Chacune note de 1 à 5 la lisibilité, la pertinence et le soin visuel. Une note de 1 signifie inutilisable, 3 demande des retouches et 5 permet une diffusion immédiate. Publier les médianes et les désaccords séparément de l’exactitude.
- Conserver les consignes, versions, temps, fichiers et captures expurgés des données de connexion. Avant toute revendication comparative, refaire l’essai sur des missions inédites issues de plusieurs métiers, fixées par des évaluateurs indépendants.
