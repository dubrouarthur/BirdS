# Bird · Éditeurs, versions et reprise du travail

[Feuille de route](feuille-de-route-bird-2026-12-12.md) · [Contrôles précédents](validation-cinq-axes-2026-12-12.md)

## Comparer deux options dans une présentation

Le même texte a été rendu dans LibreOffice avec deux versions de la bibliothèque PowerPoint de Bird. Les courts arguments sont alignés et les titres sont plus grands. Le moteur conserve la disposition plus dense si les phrases ne tiennent pas. L’agent choisit la composition. Les anciennes présentations avec leur code source gardent la mise en page de leur version lors des reprises.

| Avant | Après |
|---|---|
| ![Comparaison en deux listes](documents-2026-12-12/sapins-colonnes-avant.png) | ![Comparaison de deux options avec lignes alignées](documents-2026-12-12/sapins-colonnes-apres.png) |

![Trois critères dans un tableau natif PowerPoint](documents-2026-12-12/sapins-tableau.png)

Ces exemples utilisent des textes d’essai écrits pour tester la mise en page. Les titres, les paragraphes et les cellules restent modifiables. Les tests rouvrent les fichiers et contrôlent ces objets sur les douze palettes. La conversion PDF a retrouvé les mêmes 225 occurrences de mots et de nombres avant et après modification.

Le contrôle de qualité a signalé deux en-têtes en anglais et deux puces copiées dans la présentation française sur les sapins. Un essai local avec un script corrigé a produit un fichier de six diapositives et six aperçus. Les dix paires synthétiques de documents corrects et dégradés ont toutes été distinguées. Le vocabulaire contrôlé est limité au français et à l’anglais. Il faut deux correspondances visibles et les demandes bilingues sont exclues.

## Modifier et retrouver son travail

| Scénario | Vérification |
|---|---|
| Deux onglets, un même échange | Avant correction, l’enregistrement PowerPoint faisait disparaître le fichier Word modifié. Les deux fichiers persistent désormais dans cet essai. |
| Deux modifications Word parties du même fichier | Au refus, le texte en cours reste éditable. Après accord, la seconde révision reçoit un autre numéro. Un envoi depuis l’ancien onglet et un rechargement ont conservé les six fichiers, relus avec python-docx et python-pptx. |
| Stockage saturé | L’éditeur invite à télécharger la nouvelle version. Le fichier enregistré précédemment reste intact dans le test. |
| Classeur volumineux | Un classeur dépassant les 400 000 caractères base64 retrouve sa source locale, ses valeurs, sa formule et son graphique déplacé. Les limites de conservation du navigateur s’appliquent toujours. |
| Coupure pendant la saisie Excel | La valeur en attente reste associée à la cellule et au fichier. Entrée réessaie, Échap annule. Le brouillon reste en mémoire pendant la session. Un rechargement complet le perd. |
| Word sur 20 pages | Un changement de cellule sur la dixième page et un nouveau titre sur la dernière ont été retrouvés dans le DOCX et dans le PDF. Les 20 tableaux, l’en-tête et le pied de page sont préservés. Seules les deux lignes demandées diffèrent dans le texte extrait des PDF. |

Sur téléphone, la zone de texte sélectionnée s’agrandit dans l’éditeur de présentation. Le contrôle à 320 pixels mesure 5,6 pixels avant la sélection et 17 pixels pendant la saisie. Les tailles et couleurs d’origine sont conservées dans le PPTX. Le test utilise Chromium avec une fenêtre réduite pour simuler le clavier.

<img src="documents-2026-12-12/saisie-mobile-pptx.png" alt="Titre sélectionné dans la diapositive et éditable à taille de lecture" width="320">

Les contrôles entre onglets portent sur les versions ajoutées à un même échange dans un navigateur. Ils ne couvrent pas deux modifications Excel simultanées. La détection des conflits de synchronisation de fichiers inclus dans le chat est testée en JavaScript. Le parcours de deux appareils connectés au même compte reste à vérifier.

## Réouverture Excel

Le classeur synthétique contient 50 000 lignes de données, trois colonnes et un total calculé. Le [banc d’essai](../../scripts/bench_workbook_history.py) applique quatre modifications dans les deux modes en alternant leur ordre. Le témoin calcule le détail des différences pour chaque modification passée. La nouvelle lecture conserve les validations, les formules et l’historique, et réserve ce détail aux nouvelles modifications.

| Mode | Temps CPU des trois essais locaux en secondes | Médiane |
|---|---|---|
| Avec les différences intermédiaires | 7,653 · 7,263 · 7,157 | 7,263 s |
| Sans les différences intermédiaires | 5,702 · 5,589 · 5,705 | 5,702 s |

La réduction de 21,5 % concerne le temps CPU de ce scénario isolé. Elle ne prédit ni le délai réseau ni la vitesse du modèle. Une autre passe sous charge a donné 28,7 %. Un second fichier de 50 000 lignes est passé par les API locales d’ouverture, de défilement en fin de feuille, de modification puis d’export. La relecture a vérifié les 150 000 valeurs.

## Agent et vérifications

- Avec Qwen Code 0.29.9, le même test au premier plan a réussi après correction et changement de délai. Bird reconnaît le succès. Une autre commande ou une tâche de fond laisse l’erreur ouverte. Modèle et relais Railway simulés. Aucune conclusion sur la cause des incidents précédents en production.
- 1 381 tests JavaScript, 402 tests du classeur, 159 tests Atelier et 33 parcours du chat en plusieurs lots. Les groupes Python se recoupent avec les contrôles complémentaires. Le clavier physique mobile et les applications Microsoft de bureau restent à vérifier.
- La feuille de style initiale passe de 78 107 à 72 783 octets. L’économie compressée est de 178 octets en gzip et 40 en Brotli. Les 38 cas de rendu sont validés, dont un rejoué après affichage du bandeau de mise à jour.
