# Édition de documents dans Bird et dans Microsoft 365

Le chat ouvre le fichier Office dans un seul panneau. Le bandeau, le repère de version et les groupes de commandes reprennent les composants de l’éditeur de classeurs. Pour les applications Microsoft, le [complément Office.js](../../microsoft365/README.md) est disponible en pilote depuis la [fenêtre d’installation](https://www.askbird.io/?office=1). Le chargement du manifeste nécessite l’accord d’Office ou de l’administrateur de l’organisation. Aucune des bibliothèques évaluées ci-dessous n’est embarquée dans Bird.

## Ce que voit la personne qui travaille sur son document

[Cas CSRD sur téléphone](documents-2026-12-12/word-mobile.png) · [Le même cas dans le chat sur ordinateur](documents-2026-12-12/word-chat.png) · [Volet Excel simulé](documents-2026-12-12/volet-excel.png)

Le test utilise un DOCX de démonstration recréé avec le générateur Bird. Il reprend le cas d’un titre blanc sur une bande bleu marine. Le fichier réel est modifié par l’API native et rouvert après sauvegarde. La réponse du chat et les pixels d’aperçu sont simulés. Les couleurs, les titres et les colonnes représentés dans la vue de travail proviennent du fichier. Cette vue continue de présenter le texte en flux, avec des dimensions adaptées à l’écran. La pagination, les polices et tous les objets flottants de Word ne sont pas reproduits à l’identique.

### Du fichier PowerPoint à l’éditeur

[Panneau du chat](documents-2026-12-12/eiffel-panneau.png) · [Vue agrandie](documents-2026-12-12/eiffel-editeur.png) · [Téléphone](documents-2026-12-12/eiffel-mobile.png) · [Rendu LibreOffice du même fichier](documents-2026-12-12/eiffel-dimensions.png)

Le test ouvre une présentation de cinq diapositives écrite avec BirdDeck. La réponse du chat est simulée. Le panneau lit les objets et le texte du PPTX sans image de référence. Le dessin de la tour est un groupe de formes PowerPoint. Le test le déplace, relit la nouvelle position et vérifie que la première diapositive reste identique. Un tracé invalide perd son aperçu sans empêcher la lecture des chiffres.

La colonne de miniatures devient un bandeau lorsque le panneau est étroit. Sur une page modifiée, les miniatures sont reconstruites à partir des objets. Les graphiques complexes et les polices peuvent différer du rendu Office.

Les nouveaux scripts peuvent illustrer des dimensions ou [comparer des montants](documents-2026-12-12/comparaison.png) à la même échelle. Les barres de cet exemple sont des formes. Modifier seulement le texte d’un montant ne redimensionne pas sa barre. Pour des chiffres qui évoluent, privilégier un graphique lié aux données. Les avertissements sur les répétitions ou l’absence de source aident l’agent à reprendre son travail. Il garde le choix de la composition.

### Pagination et impression

| Fichier de test | Avant | Après |
|---|---|---|
| Budget de rénovation de 30 lignes | [Total isolé sous l’en-tête](documents-2026-12-12/word-pagination-before.png) | [Deux lignes conservées avec le total et sa source](documents-2026-12-12/word-pagination-after.png) |
| Dépenses de formation | [Texte rogné et mots accolés](documents-2026-12-12/excel-texte-before.png) | [En-têtes et notes multilignes](documents-2026-12-12/excel-texte-after.png) |

LibreOffice a rendu sept rapports Word de 28 à 42 lignes. Chaque paire conserve ses valeurs, ses paragraphes et son nombre de pages. Un rapport au format v2 peut désormais repaginer les dernières lignes d’un tableau lors d’une révision. La v1 reste inchangée. Un catalogue de 40 sections courtes retrouve son sommaire cliquable. Une demande explicite de le supprimer reste prioritaire.

Le fichier Excel conserve la formule et le total de 802 301 €. Sur un autre scénario, la version de développement locale de LibreOffice a échoué après renommage de deux onglets. Avec LibreOffice 25.2.3 de Debian 13, le test du Runner a confirmé les liens, le graphique et les trois valeurs recalculées de 3 000 €, 2 290 € et 710 €. Le lanceur de test indique le chemin du binaire local. Les plafonds de mémoire du Runner sont restés inchangés.

### Dans le panneau du chat

| Éditeur | Ce que couvre le test |
|---|---|
| [Word sur ordinateur](documents-2026-12-12/word-selection.png) et [sur téléphone](documents-2026-12-12/word-tableau.png) | Sélection de « ciel » dans un titre en Georgia, soulignement de ce seul mot et changement du texte d’une cellule. Le fichier rouvert conserve la police Verdana, l’interligne 1,5 et les italiques du sous-titre. Le test vérifie que le tableau s’étend jusqu’au bord de la dernière colonne et que la page reste blanche jusqu’à la fin du texte. |
| [PowerPoint](documents-2026-12-12/powerpoint-chat.png) | Texte éditable, barre de sélection, déplacement et redimensionnement de tableaux et mode présentation. Les coordonnées sont relues dans le fichier. Le contrôle mobile distingue le mouvement du doigt d’un changement de hauteur de barre. |
| [Excel](documents-2026-12-12/excel-chat.png) | La création de feuille XLSX accepte un nom, conserve la saisie après un refus, prend en charge annuler et rétablir. Le fichier téléchargé est relu sans le journal de modifications. Les CSV gardent leur feuille unique. |

Les captures sont des exemples synthétiques. Le [scénario de lecture Word](../../tests/e2e/native_reading.spec.js), le [test de structure](../../tests/e2e/native_structure.spec.js) et le [test de feuille](../../tests/e2e/workbook_add_sheet.spec.js) séparent l’API native réelle du dialogue simulé.

Sur ordinateur et mobile, [le texte ciblé](documents-2026-12-12/word-cible.png) distingue deux occurrences identiques lors de la révision. Les [repères PowerPoint](documents-2026-12-12/alignement-ppt.png) disparaissent en maintenant Alt. Échap annule le déplacement. Le classeur affiche les [totaux de la sélection](documents-2026-12-12/somme-selection.png) et son [menu de téléchargement](documents-2026-12-12/menu-telecharger.png) peut dépasser le bord de la carte. Le test vérifie les téléchargements XLSX et CSV.

### Dans Microsoft 365

[Installation](documents-2026-12-12/installation.png) · [Exemple Excel](documents-2026-12-12/microsoft-actions-Excel.png) · [Exemple Word](documents-2026-12-12/microsoft-actions-Word.png) · [Exemple PowerPoint](documents-2026-12-12/microsoft-actions-PowerPoint.png)

Le [pilote](../../microsoft365/README.md) s’ouvre sur une conversation. Les actions suggérées dépendent de l’application. Le bouton crayon permet de retravailler une sélection. La conversation peut inclure les trois derniers échanges et un extrait joint explicitement. Les changements proposés restent à confirmer.

Le [cas du budget courses](documents-2026-12-12/budget-excel.png) associe une consigne française et une interface Office en anglais. Le modèle choisit les catégories. Bird crée à partir de ces données huit opérations natives, dont la formule de somme. Le volet permet de relire chaque opération avant de créer la feuille.

Excel sait créer une feuille, écrire une table, calculer une somme et appliquer des formats. Word sait ajouter un titre, du texte ou un tableau et modifier le style de la sélection. PowerPoint sait ajouter une diapositive sur une disposition vierge, insérer une zone de texte et aligner une forme.

La session Bird ou un code de liaison limité à quinze minutes identifie le compte. Le serveur passe la consigne à Qwen Code dans un environnement limité. Le volet ne reçoit aucun script à exécuter. Les actions autorisées sont vérifiées avant présentation, puis au moment de l’écriture. Une interruption peut laisser une partie du lot appliquée. Vérifier le document avant de recommencer.

Les tests automatisés utilisent le CLI Qwen Code et un calculateur réels, des réponses programmées du modèle et des hôtes Office simulés. Le [banc du Full](endpoint-full-latence-2026-12-12.md) est distinct. L’essai réel de bout en bout avec le Full et les trois applications Microsoft 365 reste ouvert. Le chargement individuel n’équivaut pas à une publication dans le catalogue Microsoft.

### Recalcul des classeurs

Sur un classeur de trois feuilles avec graphique, le test de renommage et de recalcul a échoué avec la version de développement locale de LibreOffice 26.8, qui dépasse le plafond du Runner de 1 024 Mio. La reprise isolée sur Calc Debian 25.2.3 avec le même plafond a abouti en 17,41 s. Pic de mémoire résidente mesuré à 206,4 Mio. Le total initial de 2 700 devient 3 000, les charges 2 290 et le solde 710. Les aperçus et le graphique ont été conservés. Le plafond de production reste inchangé.

## Création et révision

Le code de génération peut utiliser les bibliothèques Bird pour Word, Excel et PowerPoint, les bibliothèques Python de manipulation des fichiers et les outils de révision. La sélection, le formatage et la disposition dans le panneau s’appliquent au paquet Office concerné. Le chat reçoit les octets de la version enregistrée. Un fichier importé ou édité à la main ne doit jamais être remplacé par le résultat de la réexécution d’un vieux script.

Pour le test PowerPoint ci-dessous, le texte, la palette et le script sont identiques. Les fichiers ont été rendus dans LibreOffice. Les mesures de la seconde diapositive deviennent des éléments natifs distincts. L’essai évalue la mise en page et la conservation des chiffres. Il n’évalue ni la recherche des sources ni la réponse d’un modèle.

| Ancien rendu | Nouveau rendu |
|---|---|
| ![Trois puces uniformes](documents-2026-12-12/eiffel-avant.png) | ![Mesures alignées sur les mêmes colonnes](documents-2026-12-12/eiffel-apres.png) |

Les anciennes versions conservent le moteur de composition de leur script. Pour une nouvelle création, le modèle peut conserver les puces avec `literal=True`, utiliser la composition automatique ou préférer une autre disposition. La mise en valeur des nombres s’applique uniquement aux listes compatibles.

### Trois directions facultatives pour une série de fichiers

Le support natif propose déjà cinq palettes. Les trois combinaisons ci-dessous servent d’exemples pour une création. L’agent choisit la mise en page, les illustrations et le rythme selon la demande. La charte existante est prioritaire pour une révision.

| Direction | Base et couleur | Word | Présentation | Classeur |
|---|---|---|---|---|
| Édition | `warm` · `953D29` | Titres à empattements | Photographie créditée et citation | Chiffres commentés |
| Lagune | `modern` · `006A76` | Tendance illustrée | Courbe et repère visuel discret | Série et évolution |
| Prune | `corporate` · `713B80` | Note courte | Couverture sobre puis chiffre clé | Écarts et hypothèses |

## Essais isolés de bibliothèques libres

Tests sur des fichiers synthétiques dans Chromium, en local. Les poids sont ceux des assemblages expérimentaux compressés, avec leurs dépendances respectives. Il s’agit du cœur des paquets aux versions indiquées. Une intégration exigerait un examen des dépendances et des polices redistribuées.

| Moteur évalué | Résultat de la sauvegarde et de la seconde modification | Limite observée |
|---|---|---|
| [DOCX Editor Core 2.44.0](https://www.npmjs.com/package/@docx-editor.dev/core/v/2.44.0) · Apache 2.0 | Après 240 → 260 élèves, gras, italique, couleur, liste, tableau, lien, photo, en-tête et pied de page conservés. Une seconde modification native par Bird porte le nombre à 270. | 20 parties sur 20 présentes, 17 XML réécrits. Les polices manquantes peuvent déplacer les sauts de page. Environ 2,33 Mo de JavaScript et de styles, plus HarfBuzz si utilisé. |
| [PPTX Editor Core 0.9.1](https://www.npmjs.com/package/@pptx-editor.dev/core/v/0.9.1) · Apache 2.0 | Titre, cellule et notes modifiés. Les 49 parties restent présentes. Le code natif modifie de nouveau le titre en préservant les trois valeurs du graphique et les notes. | Un cadre gris remplace le graphique dans l’éditeur. Une zone de titre avec ajustement automatique perd un tiers de sa hauteur. Environ 3,46 Mo avec les polices de cet essai. |
| [Open XLSX Editor 0.9.4](https://www.npmjs.com/package/open-xlsx-editor/v/0.9.4) · MIT | Deux feuilles, formules, graphique, validation et références conservés. Saisie et annulation vérifiées. Bird a recalculé le total à 5 500,75 et réactualisé le graphique. Après une autre modification native, le total atteint 5 900,75. | Le graphique du fichier sauvegardé par la bibliothèque conservait 1 200,50 en cache après la saisie de 1 900,75. Environ 536 ko de JavaScript et de styles. |

Autre essai sur le cœur XLSX d’EigenPal 0.1.0-beta.2, distinct du paquet MIT ci-dessus. Dans le classeur de trois feuilles, passer B3 de 2 à 4 laissait un résultat en cache de 142 au lieu de 212. La saisie de 1 001 était acceptée malgré une validation de 1 à 100. Le rendu PowerPoint du cœur libre remplaçait un graphique par un cadre. Ces résultats justifient le maintien de la relecture native et du recalcul. Voir [le périmètre des licences](eigenpal-licences.md).

Un [essai Word facultatif](../../tests/e2e/word_engine.spec.js) charge le moteur uniquement dans le navigateur de test, à 360 et 1 280 px. Les deux formes ancrées sont préservées, 19 parties sont réécrites et le titre peut encore être modifié via l’API native. Pour le reproduire, installer `@docx-editor.dev/core@2.44.0` et `esbuild@0.28.2` dans un préfixe npm isolé, définir `BIRD_WORD_LAB` sur ce préfixe et `BIRD_URL` sur la démo locale, puis lancer `node tests/e2e/word_engine.spec.js`.

Pour ces trois secondes modifications, le moteur a appliqué des opérations précises, sans modèle. La vérification finale avec Word, Excel et PowerPoint sur un poste Microsoft 365 reste à faire. La présence d’une partie XML ne garantit ni son rendu ni tous ses comportements.

## Deux idées reprises de Qwen Code

- [Relecture de la cible avant écriture](https://github.com/QwenLM/qwen-code/blob/2949d6b9fe1f3e122b16dcdc14639a7afe2cf4df/packages/core/src/tools/edit.ts#L756-L804). Le champ facultatif `base_revision` lie la version lue à son empreinte. Un client qui le transmet reçoit un refus si le fichier a changé. Un contrôle supplémentaire intervient avant de créer la version suivante.
- [Signalement d’un obstacle à l’agent](https://github.com/QwenLM/qwen-code/blob/2949d6b9fe1f3e122b16dcdc14639a7afe2cf4df/packages/core/src/goal/goalLoopHook.ts#L41-L101). Un document vide ou une diapositive annoncée mais absente doit produire un diagnostic pendant l’appel d’outil. Le modèle garde le choix de la correction et de la fin de tâche.

Le code étudié provient de la préversion 1.0.0-preview.2. Les essais MCP de Bird utilisent encore Qwen Code 0.29.9 avec réponses scénarisées.
