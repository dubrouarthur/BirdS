# Création et édition dans Bird et le volet Microsoft 365

13 décembre 2026 · Mesures locales sur des données fictives en français et en anglais.

## Fichiers produits par le moteur natif

Les comparatifs présentent à gauche l’ancien rendu, à droite le nouveau. Les fichiers sont ouverts dans LibreOffice. Les images du rapport illustrent ce contrôle et ne remplacent aucun élément des fichiers Office.

### Présentations

Sur la couverture de référence, le « n » de « Réindustrialisation » passait seul à la ligne. Le moteur vérifie maintenant la largeur des mots et réserve une marge pour les différences de police. Les couvertures sans photo peuvent laisser une partie de la diapositive au motif choisi. Pour deux ou trois idées courtes, le moteur peut séparer le titre du contenu ou aligner chaque intitulé et sa description dans deux zones modifiables. Les listes littérales et les dispositions explicites restent disponibles.

![Comparaison des couvertures et de deux listes courtes, en français et en anglais](2026-12-13/office-diapos.png)

Les quatre présentations de contrôle comportent douze diapositives en tout. Le contrôle a relu les textes, les notes et les formes. Le moteur garde la version de composition des anciens scripts. Sur une révision du fichier de trois diapositives, le [passage de « Artisans » à « Céramistes »](2026-12-13/office-revision.png) sur la troisième a laissé les deux premières identiques au pixel près.

### Tableaux Word

Dans les deux budgets de référence, quatre montants sur quatre se coupaient en français et quatre sur quatre en anglais. Les huit tiennent sur une seule ligne après ajustement des largeurs, avec le même texte dans toutes les cellules. Les largeurs indiquées par l’auteur restent prioritaires. Les anciens scripts reprennent leurs règles de mise en page.

![Budgets de travaux français et anglais avant et après correction](2026-12-13/office-tableaux.png)

## Édition dans le chat

| Fichier | Geste testé | Résultat vérifié |
|---|---|---|
| [DOCX](2026-12-13/office-recherche.png) | Rechercher par Ctrl ou Cmd + F ou avec la loupe. Remplacer une occurrence ou toutes celles du texte éditable. | Les cinq occurrences du titre, du corps et d’un tableau changent en une fois. Annuler restaure les cinq. Rétablir garde les modifications antérieures. Le fichier rouvert contient le texte attendu et le mot corrigé en gras. |
| [PPTX](2026-12-13/office-selection.png) | Sélectionner trois blocs, égaliser leurs intervalles et les déplacer ensemble. | Les deux extrémités restent fixes pendant la distribution. Le groupe se déplace au doigt, à la souris ou avec les flèches. Échap interrompt le glissement. L’annulation porte sur le groupe. Les coordonnées du fichier correspondent à celles de l’éditeur. |
| [XLSX](2026-12-13/office-plage.png) | Valider une seule cellule avec Entrée ou remplir la sélection avec Ctrl ou Cmd + Entrée ou le bouton de plage. | Les références se décalent depuis le coin supérieur gauche en respectant les signes `$`. Un brouillon voisin bloque l’écrasement. Une panne simulée conserve la formule pour une nouvelle tentative. |

Les tests utilisent Chromium et les API locales d’édition. Le flux de réponse du chat est simulé. Les contrôles relisent les fichiers réellement exportés. Pour Word et PowerPoint, ils vérifient également les octets transmis au tour suivant. Les commandes supplémentaires se chargent avec l’éditeur.

Les deux pages Word, la diapositive et le tableau recalculé ont été rendus depuis les fichiers exportés par le navigateur. Les deux DOCX, les deux PPTX et les quatre XLSX ont donné des images identiques entre tailles d’écran, à format de fichier et résolution de rendu identiques.

![Extraits de pages Word, diapositive et feuille recalculée après édition](2026-12-13/office-exports.png)

## Volet Microsoft 365

Avant d’appliquer la proposition de Bird, on peut corriger le texte et les styles de Word, une cellule du tableau ou la disposition d’une diapositive. Le volet recalcule la somme après modification d’un budget. La miniature PowerPoint reprend les coordonnées prévues pour les formes.

![Aperçus et corrections du volet dans les trois applications](2026-12-13/office-volet.png)

Après une annulation ou un conflit, le volet [garde une copie locale lisible](2026-12-13/office-reprise.png). Le tour suivant ne reçoit pas les valeurs corrigées. Les contrôles portent sur la cible d’écriture initiale, l’absence d’écriture en cas de conflit détecté avant application, la précision des montants et la distinction entre une proposition et une modification confirmée.

## Reprise par l’agent

Les 23 contrôles de `test_qwen_office_cli.py`, `test_office_turn_cli.py` et `test_office_handoff.py` couvrent le relais entre l’éditeur, le chat et les outils. Les tests qui sollicitent l’agent lancent Qwen Code 0.29.9, le serveur MCP et le Runner local avec un modèle scénarisé et une machine distante simulée.

Le parcours refuse une écriture fondée sur une ancienne révision. La CLI rouvre les versions Word et PowerPoint modifiées dans le chat et travaille sur un export Excel explicite. Quand une image manque, l’agent reçoit l’erreur et peut corriger son script. Une révision manquée ne valide pas la nouvelle version du fichier.

## Portée de la validation

Les 1 983 tests Python ciblés et les 1 442 tests JavaScript ont réussi, en plus des 23 contrôles du relais. Le lanceur de test local a reçu le chemin de LibreOffice installé dans cet environnement. Les contrôles de taille distinguent les extensions des éditeurs du chargement initial du chat.

Les 46 suites Playwright de `scripts/check_chat_ux.py` ont réussi en plusieurs passages. Le test d’accueil cible désormais le message de Bird pour éviter de lire une alerte masquée du compositeur. Après des dépassements de délai, les scénarios du sélecteur de dépôt et de la retouche d’image en anglais ont réussi à la relance. La cause de ces délais reste à confirmer.

Les tests s’exécutent en local avec des contenus fictifs. Office.js et les réponses du modèle sont simulés. Le rendu LibreOffice ne garantit pas les mêmes polices, les mêmes sauts de page ni le même comportement de sélection dans Microsoft 365.

La prochaine vérification consiste à ouvrir le complément dans Word, Excel et PowerPoint connectés. Pour chaque application, préparer une proposition sur un fichier de test, la corriger, changer de cible avant validation, puis refaire le parcours sans conflit. Relire le fichier fermé et rouvert et vérifier le comportement du volet après la reprise.
