# Bird 35B v3 et les appels d’outils · 13 décembre 2026

**Décision recommandée.** Conserver les exemples métier Bird, renouveler ceux qui apprennent les anciennes commandes Office et ajouter en priorité des parcours en français où l’agent doit découvrir les outils, clarifier une demande ou corriger un échec. La diversité des fonctions est déjà grande. Le déséquilibre le plus marqué concerne la langue et les enchaînements d’actions.

Cet audit porte sur l’adaptation de `Qwen/Qwen4-35B-A3B` effectuée le 10 décembre avec `mix_d` (Bird 35B v3, puis Full). Bird35 Factory utilise directement le modèle de base chez le fournisseur. Les mesures qui suivent ne décrivent ni le préentraînement de Qwen ni les requêtes des utilisateurs.

## Provenance du mélange final

Sur **126 938 conversations préparées**, **59 166 (46,6 %) sont issues de jeux tiers** en comptant la provenance des exemples avant adaptation. Les autres sont les sources `bird_*` (54 054) et les deux séries de réponses produites pour Bird par des modèles enseignants (13 718). Ce classement distingue la provenance d’un jeu et le modèle qui a rédigé une réponse. Il ne préjuge pas du régime de licence.

| Origine tierce documentée | Conversations retenues |
|---|---:|
| 31 sources du parent rattachées à un dépôt extérieur dans le [catalogue](../data/final_v2/README.md#L155-L203) | 52 547 |
| OfficeSmith, repris par l’intermédiaire du dépôt Bird M | 819 |
| [TAT-QA et MultiHiertt](../data/mix_v3d/manifest.json#L258-L309), ajoutés en v3 pour l’analyse de tableaux | 5 800 |

Parmi les 52 547, les neuf sources « outils ouverts » comptent 6 497 conversations Nemotron, 3 677 Toucan, 1 500 xLAM (dont 500 cas d’abstention de MadeAgents) et 897 traces Hermes. Les autres jeux tiers couvrent notamment le français, le raisonnement, le code et SQL. La colonne des effectifs du catalogue décrit un mélange antérieur. Les chiffres ci-dessus utilisent le nombre de conversations conservées dans le manifeste final.

## 1. Ce que montrent les conversations

Relecture en flux du fichier parent `adubrou/birds-sft-v2/final_v3/sft/train.jsonl`. Sur 108 684 lignes, 95 447 restent après application des filtres du mélange final. Les effectifs retenus correspondent **source par source** au manifeste. Les 31 491 ajouts propres à v3 sont étudiés séparément. Les données conservées pour ce bilan sont des agrégats.

| Sources du parent filtré | Conversations | Avec appel | Appels | Noms appelés distincts | Avec appels à plusieurs étapes | Avec appel et étiquette FR |
|---|---:|---:|---:|---:|---:|---:|
| Préfixe `bird_` | 28 363 | 15 431 | 17 508 | 32 | 621 | 9 588 |
| Neuf sources classées « outils ouverts » | 12 571 | 11 677 | 26 289 | 6 000 | 5 877 | 2 |
| Autres sources, dont code et `toolcall_fr` | 54 513 | 4 432 | 17 609 | 6 | 4 187 | 333 |
| **Ensemble du parent filtré** | **95 447** | **31 540** | **61 406** | **6 029** | **10 685** | **9 923** |

- **Français.** Sur 9 923 conversations étiquetées `fr` avec appel, 9 588 viennent de sources Bird, soit **96,6 %**. Les 333 de `toolcall_fr` utilisent un seul nom de fonction. Les étiquettes sont celles du corpus, sans réidentification linguistique.
- **Enchaînements.** Parmi les conversations avec appel, 4,0 % des exemples Bird contiennent au moins deux messages d’assistant appelant un outil, contre 50,3 % dans les neuf sources ouvertes. Deux appels parallèles au sein du même message comptent pour une étape. Plusieurs étapes ne prouvent ni une correction ni un échange avec plusieurs demandes utilisateur.
- **Concentration.** Sur les 17 508 appels dans les sources Bird, 8 731 concernent la météo, la création de graphiques et la conversion de devises. Six noms sont aussi employés dans les neuf sources ouvertes. Ils représentent 8 834 appels côté Bird. Un nom commun ne garantit pas des paramètres identiques et un nom distinct ne prouve pas une compétence exclusive.
- **Formats.** Les fonctions et leurs paramètres sont décrits par `tools` et les réponses structurées par `tool_calls`. Le rendu passe par le gabarit du modèle. La spécialisation peut porter sur le choix des actions et leurs arguments, même lorsque ce format est standard.

**Méthode.** Les neuf sources ouvertes couvrent les deux séries d’outils Nemotron, les trois variantes Toucan, les deux séries Hermes et les deux xLAM du [catalogue](../data/final_v2/README.md). Rejouer [les filtres du parent](../../scripts/build_mix_v3.py#L368-L396) avec les sources exclues du [manifeste](../data/mix_v3d/manifest.json), `stale`, la transformation d’identité 35B et l’exclusion finale de tout `coedit`. Aucun retrait par empreinte de benchmark sur le parent. Pour chaque ligne retenue, compter les éléments de `tool_calls` des seuls messages `assistant`, regrouper par source et dédupliquer les noms par groupe. Les 5 089 conversations avec catalogue mais sans appel restent hors de la colonne « Avec appel ». Les noms distincts ne s’additionnent pas entre groupes.

## 2. Ce que changent les ajouts v3

Le [manifeste](../data/mix_v3d/manifest.json#L975-L1049) conserve une ventilation par source antérieure au retrait des 531 conversations `coedit`. Après ce retrait, 126 938 conversations sont disponibles, dont 54 054 étiquetées `bird_*` (42,6 %). Cette convention regroupe aussi l’identité, les préférences et la personnalisation. Ce pourcentage ne mesure ni la part de code propriétaire, ni la licence, ni le poids des appels d’outils.

Les deux sources `bird_tools_v2` et `bird_tools (v3)` totalisent 24 616 conversations, contre 12 571 pour les neuf sources ouvertes. Le rapport brut de deux pour un exagère le poids des appels directs. Le bloc de 12 711 exemples `bird_tools (v3)` comporte notamment 7 169 décisions de routage et 3 427 exemples `tool_call_extra`. Le routage choisit une stratégie avant l’appel. Un rejeu du générateur historique au commit `b551588d` retrouve 33 fonctions dans le bloc d’appels directs, à raison d’un seul appel par conversation sans résultat d’exécution. Le rejeu comprend un exemple supplémentaire faute d’une empreinte du banc, ce qui empêche un décompte exact par outil.

**Décalage Office.** Sur le parent filtré, les sources Bird contiennent 569 appels à `make_sheet`, 338 à `make_document` et 156 à `make_slides`. Les [213 nouveaux exemples Office](../../scripts/office_v3.py#L41-L60) se terminent aussi par [un premier appel](../../scripts/office_v3.py#L207-L217) (75 documents, 66 présentations, 32 courriels, 26 tableurs, 14 graphiques). Ils ne montrent pas la réouverture et la correction du même fichier. En mode agent avec documents natifs, [le chat refuse maintenant `make_sheet`](../../birds/harness/tools/files.py#L907-L911) et demande `make_excel`. C’est un décalage vérifiable avec le produit actuel. Il ne suffit pas à expliquer chaque échec observé.

**Exposition réelle.** Le [rapport du travail](run-35b-v3-2026-12-10-report.json) indique 0,773 époque et une longueur maximale de 8 192 jetons. [Le planificateur](../../jobs/bird_job.py#L369-L400) avance les lots à majorité stricte issue de trois sources prioritaires, soit 22 828 conversations candidates au total. [Le rendu](../../birds/render.py#L14-L77) peut séparer les demandes et limiter les réponses supervisées. Le comptage ci-dessus porte sur les appels présents dans les conversations, y compris le contexte. Les lots effectivement traités et les jetons supervisés par source restent inconnus. Le fichier final complet n’était pas disponible pour refaire ce comptage sur les 31 491 ajouts.

## 3. Ce que mesure le banc existant

Relecture des [240 résultats sauvegardés](bench-35b-v3-2026-12-10.json) et des [critères de score](../../birds/scoring.py). Aucune nouvelle inférence.

| Cas | Réussites | Portée |
|---|---:|---|
| Outils Bird | 10/10 et 10/11 avec réflexion | 17 demandes distinctes. Deux réussites attribuées à l’ancienne commande `make_sheet` pour la même demande. |
| BFCL, choix et arguments | 34/36 et 10/14 avec réflexion | Deux sous-ensembles différents. Aucune conclusion sur l’effet de la réflexion. |
| BFCL, outil non pertinent | 14/19 | Cinq appels proposés à tort. |
| When2Call | 11/28 | 7/7 appels attendus, 0/10 clarifications, 4/11 refus. Un appel a été proposé dans 15 des 21 cas qui n’en demandaient pas. |

Ces 97 cas tiers sont en anglais, sur un tour, sans exécution des outils. La notation de la clarification est rudimentaire. Les 2 000 exemples d’entraînement When2Call ont été exclus pour une question de traçabilité du générateur. Le banc interne ne valide ni `make_excel`, ni `make_word`, ni `make_deck`. Il n’y a pas de comparaison appariée avec Qwen de base.

## 4. Avant de réentraîner

1. Comparer Bird Full et la base avec le même gabarit, les mêmes budgets et les mêmes scénarios bilingues. Varier les noms et l’ordre des outils, puis réserver des familles entières inconnues à l’évaluation.
2. Tester séparément les demandes complètes, ambiguës, impossibles et les outils indisponibles. Mesurer les appels injustifiés, les clarifications utiles, les arguments valides et les relances identiques.
3. Vérifier le fichier final après une correction. Pour Excel, ajouter une colonne de variation au classeur existant et contrôler les feuilles, formules et styles. Pour PowerPoint, modifier la diapositive ciblée et vérifier que le nombre de diapositives reste stable. Pour un projet web, tester l’action demandée dans la dernière version rendue.
4. Si cet essai confirme le défaut, remplacer les exemples d’outils obsolètes et enrichir les parcours français avec résultats, échecs et corrections vérifiés. Journaliser les compteurs par source et les jetons supervisés réellement traités, sans conserver les demandes.
