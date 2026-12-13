# Documents Bird · Audit des blocages du 13 décembre 2026

Le moteur confondait une préférence de mise en page et une erreur de fichier. Une phrase de quinze mots pouvait épuiser les essais de l’agent avant le premier rendu. Un autre contrôle pouvait ensuite rejeter le fichier pour la longueur d’une lettre ou pour trois diapositives consécutives de même type.

Les essais ci-dessous utilisent des données de démonstration. La capture de la présentation investisseurs montre la demande et la réponse. Le PDF original n’était pas joint à cet audit.

## Création et livraison

| Parcours | Défaut reproduit | Changement et preuve |
|---|---|---|
| PowerPoint | Les listes bloquaient à cinq éléments, certaines phrases à quatorze mots. | Le moteur mesure le texte. Il répartit listes, tableaux, comparaisons, étapes, chronologies, indicateurs et conclusions sur plusieurs diapositives selon la place disponible. LibreOffice a rendu sept présentations, 27 diapositives et 79 entrées retrouvées une fois chacune. |
| Vérification du diaporama | La diversité des compositions pouvait épuiser un essai. | La longueur, la répétition d’une mise en page et la suggestion de photo sont des conseils. Les contrôles des chiffres, du nombre de diapositives demandé, des recouvrements et des zones vides restent actifs. Le parcours historique distingue aussi une liste courte d’une diapositive vide. |
| Word | Plafonds arbitraires sur les listes, les frises, les champs et les lignes de tableau. Une lettre de deux pages ou un rapport court pouvait repartir en génération. | Le rendu de cinq pages garde 25 points longs, 46 étapes, six indicateurs, 24 mois et deux sources. Une autre annexe de 90 lignes tient sur trois pages avec en-têtes répétés et total de 31 500. Un rapport court est remis dès le premier appel. [Page du test](audit-documents/word.png) |
| Excel | La synthèse et les douze mois d’un exercice dépassaient huit feuilles et quatre indicateurs. | Treize onglets ouverts par le lecteur du chat. Douze indicateurs répartis sur trois rangées. LibreOffice a recalculé 108 formules sans erreur. Le tableau de 600 lignes garde son total. [Synthèse](audit-documents/excel.png) |
| Chat | Après une conversion valide, le plan de travail réclamait encore une présentation. | La demande de conversion seule se termine avec le fichier produit. Les deux sens ont été testés avec le serveur de chat, un modèle simulé et un lanceur local exécutant LibreOffice. |

## Traduire une copie de l’original

La voie dédiée traite une demande complète et claire vers le français ou l’anglais sur une seule pièce jointe DOCX, PDF ou PPTX du chat 35B. Elle peut aussi reprendre un document antérieur non ambigu. Le modèle reçoit des fragments de texte et des identifiants. Le serveur applique les changements à une copie du fichier source après validation de la réponse. Les renvois de page, les demandes portant sur un extrait et les refontes explicites restent du ressort de l’agent.

- **Fidélité de Word**. Le [cycle de 5 h 30](cycle-2026-12-13-0530.md) ajoute la traduction du corps, des tableaux, des en-têtes, des pieds de page et des notes référencées. Les champs automatiques, commentaires, images, liens et styles restent en place. Le texte peut changer de longueur et décaler les sauts de page. Sur les quatre pages témoins, les rendus correspondent aux références dans la langue cible. Le modèle était simulé.

- **Essai du modèle Full**. Il a traduit quatorze fragments vers le français et trois vers l’anglais. Sept phrases françaises dépassent quatorze mots. Les quatorze fragments du scénario financier sont présents dans le rendu final. Les deux cadres qui débordaient ont été ajustés sans déplacement. [Avant](audit-documents/avant.jpg) · [Après](audit-documents/apres.jpg)
- **Fidélité du PowerPoint**. L’outil modifie le texte des diapositives, notes et libellés littéraux compatibles. Il préserve les médias, relations, modèles et données de graphique. L’ajustement de taille couvre certains cadres simples en Arial ou Liberation Sans. Les styles complexes peuvent encore nécessiter une inspection. Les images de texte, SmartArt et étiquettes liées aux données ne sont pas automatiquement traduits.
- **Fidélité du PDF**. Le remplacement exige un texte natif accessible, une police réutilisable et de la place. Le contrôle relit et rend les blocs modifiés, sans calque superposé. Une ligne peut s’allonger dans le blanc disponible. Une collision avec le logo ou une autre ligne interrompt la remise. Un scan, une page annotée ou tournée, un fichier signé ou chiffré et certaines polices restent incompatibles. Une erreur laisse l’original intact. Le contrôle ne garantit pas la justesse linguistique.
- **Contrôle du chat**. Les tests intégrés simulent les réponses du modèle. Sur une présentation de 35 diapositives, deux lots de 32 et 3 blocs sont réunis. Une réponse incomplète au second lot ne produit aucun téléchargement partiel. Le test réel du Full porte sur la traduction des fragments, sans exécution de toute la chaîne en production.

## Convertir et modifier sont deux opérations distinctes

Le PDF vers PPTX en mode fidèle place une image entière par page. Il conserve les proportions et centre les formats différents sans recadrer. Il ne transforme pas les caractères du PDF en objets PowerPoint éditables. La conversion opposée passe par LibreOffice sur le Runner. Sur le document témoin, les dimensions sont identiques après aller-retour et le plus grand écart moyen par canal RVB est de 1,22 sur 255.

Le mode visuel accepte jusqu’à 60 pages et 2 400 pixels par côté. Le chat limite par défaut la pièce livrée à 3 Mo. La traduction native PDF a son propre budget de 30 pages, 12 Mo à la lecture et 2 500 blocs. Le générateur de nouvelles présentations conserve une borne de 30 diapositives de contenu. Excel accepte 40 feuilles et jusqu’à 8 000 cellules de données par tableau, dans la limite de 20 colonnes. Ces bornes ne garantissent pas que tous les fichiers de cette taille seront compatibles.

## Autres contrôles

Les séries ci-dessous se recoupent. Les additionner compterait plusieurs fois les mêmes tests.

| Série | Résultat |
|---|---|
| Web, chat, déploiement, intégration des fichiers et environnement vierge | 520 réussis |
| JavaScript | 1 391 réussis |
| Génération de présentations, compositions et consignes de l’agent | 125 réussis |
| Conversion du chat, intention et plan d’exécution | 401 réussis, un scénario sans Ghostscript ignoré sur la machine équipée de Ghostscript |
| Dernière passe PDF, PowerPoint, traduction et lecture du MP4 | 50 réussis |

Les essais du lanceur utilisent une copie temporaire avec le chemin de l’installation locale de LibreOffice. La démonstration Web est isolée des comptes et des services de production.

- Studio indique qu’un nouveau brouillon reste dans la zone de saisie si Entrée est pressée pendant la réponse. Le texte n’est jamais envoyé automatiquement. Le bouton de retour au dernier message est compact sur mobile.
- Une réponse JSON incomplète du serveur Excel signale la saisie non enregistrée. Les essais du chat conservent le brouillon.
- Les retouches de scène reprennent la version sélectionnée de Bird Image, y compris après rechargement. Essais sur JPEG avec fournisseur simulé, sans nouvel appel payant au service d’images.
- Les petits robots utilise le dernier montage communiqué, en 720 × 1 280, 24 images par seconde, 66,33 secondes. La bande son et la séquence modifiée proviennent du dernier envoi. Le MP4 de diffusion pèse 36 003 524 octets et se charge à la lecture. [Écran mobile](audit-documents/film.png)
- La construction locale du tableau Word de 60 lignes est passée de 430 à 55 ms en médiane sur cinq essais avec le même XML. Cette mesure exclut le modèle et les autres étapes.
- Sur 18 exécutions locales alternées de Chromium, 27 captures sur 27 et les neuf rapports concordent. La médiane globale passe de 5 390 à 5 043 ms. La capture seule passe de 647 à 704 ms et trois paires sur neuf sont plus lentes. Ce test ne suffit pas à promettre un gain sur Railway. Le code du lanceur requiert son propre déploiement.

## Suite du contrôle des conversations longues

Le [cycle de 6 h](cycle-2026-12-13-0600.md) couvre trois pertes distinctes.
Une série d’appels coupée pouvait produire une partie des fichiers, une relecture légitime
pouvait être refusée et un fichier livré pouvait disparaître au rechargement. Le contrôle
Word vérifie aussi les sections continues et les textes masqués après traduction puis retouche.

Le [cycle de 6 h 30](cycle-2026-12-13-0630.md) suit chaque fichier d’une commande groupée.
Le chat propose de retrouver le fichier manquant, conserve les autres et prévient si le navigateur
ne peut pas les garder. Les essais PowerPoint portent sur les liens, sauts de ligne et objets
masqués après traduction. L’Atelier vérifie que le résultat des tests correspond à la version enregistrée.

## Corps du rapport et reprise du chat

Le [cycle de 7 h 30](cycle-2026-12-13-0730.md) distingue un rapport vide d’une page de garde demandée seule.
Il protège le corps d’un document contre une suppression involontaire lors d’une retouche de couverture.
Après la récupération d’un autre rapport, le chat garde le nom du brouillon manquant et le plan incomplet.
Dans Excel pour Microsoft 365, une estimation sans montants appelle désormais une précision avant insertion.

## Livraisons partielles, budgets et titres avec lien

Le [cycle de 8 h](cycle-2026-12-13-0800.md) préserve les données à copier quand un fichier manque.
Sur 44 demandes rejouées, les 24 relances injustifiées ont disparu et les 10 fausses annonces restent détectées.
Le volet Excel conserve les tarifs fractionnaires et évite de renvoyer un budget tronqué dans la conversation.
La traduction des titres PowerPoint tient compte du texte inchangé d’un lien après une retouche manuelle.

## Enregistrement, versions et contrôles des livraisons

Le [cycle de 8 h 30](cycle-2026-12-13-0830.md) protège les conversations locales lorsque le stockage
est saturé. Un rapport récupéré après une régénération reste dans sa réponse d’origine.
Sur 88 demandes simulées, les 48 réponses exactes sont conservées et les 40 annonces de livraison
erronées sont repérées. La relecture Excel vérifie aussi le format des cellules sources.
Sur 90 diapositives de test, 30 des 60 débordements sont corrigés et les 30 autres signalés.

## Du chat au document modifiable

Le [contrôle du 13 décembre sur les livraisons et les reprises](agent-chat-documents-2026-12-13.md)
couvre les copies PDF manquantes, l’impression des tableaux longs, les grands montants dans PowerPoint,
le retour des images pendant une modification et le choix du dépôt avant le premier envoi.

## Prochaines vérifications

Le [cycle de 5 h 30](cycle-2026-12-13-0530.md) couvre la séquence édition, traduction puis nouvelle modification en Word et corrige les formules françaises dans Excel. Restent à comparer les documents complexes dans Microsoft 365 et les demandes de réécriture libre qui suivent une autre voie.

Le [cycle de 5 h](cycle-2026-12-13-0500.md) vérifie les unités physiques et les prix par unité des PDF et PPTX.
Deux présentations et deux PDF ont retrouvé les 14 valeurs altérées dans les réponses simulées. La comparaison
des six pages après traduction inverse inclut le graphique et les notes.

Le [cycle de 4 h 30](cycle-2026-12-13-0430.md) vérifie les devises des graphiques, les variations en points
de base dans les notes et la récupération d’un projet après un export trop volumineux.

Le [cycle de 4 h](cycle-2026-12-13-0400.md) complète le contrôle des titres déjà hors cadre,
des espacements de caractères et de la conservation des fichiers de l’Atelier pendant deux exécutions simultanées.

| Priorité | Travail | Critère de sortie |
|---|---|---|
| P0 | Reprise après perte de l’onglet | Tester un stockage saturé, la fermeture forcée puis la reconnexion. Distinguer clairement les données persistantes des copies en mémoire et éviter tout mélange entre comptes. |
| P0 | Titres avec champs automatiques | Comparer les numéros de diapositives et les dates après mise à jour dans PowerPoint, en préservant les champs et les liens. |
| P1 | Captures disponibles sous charge | Distinguer la page mesurée de l’image réellement reçue par le modèle pour chaque largeur et mesurer les captures manquées, sans enregistrer le contenu privé. |
| P0 | Documents investisseurs réels, polices incorporées, scans, schémas, texte vertical | Comparer textes, illustrations et positions page par page. Signaler avant traitement les blocs qui ne peuvent pas être modifiés. |
| P0 | Retirer les autres règles éditoriales bloquantes du chat et des parcours historiques | Tester les formats courts, les demandes verbatim, les pièces jointes multiples et les données à la limite des tailles prises en charge. Conserver les contrôles de sécurité et des faits. |
| P0 | Fidélité après retouches successives dans le chat et Office | Modifier à la main, traduire puis faire corriger un élément par Bird. Vérifier la version, les notes, les formules et les liens en réouvrant le fichier. |
| P1 | PDF vers PPTX avec objets modifiables | Mesurer séparément le texte réellement éditable et la fidélité visuelle. Laisser le choix du mode avant toute reconstruction. |
| P1 | Gros fichiers et délais du modèle | Relancer un lot manquant seul, conserver les blocs validés, offrir une remise sécurisée des fichiers trop volumineux pour le chat. |
| P1 | Atelier et mobile | Vérifier sur Railway les délais et les captures après mise à jour du lanceur. Contrôler les menus, le défilement et le clavier sur téléphone physique. |
