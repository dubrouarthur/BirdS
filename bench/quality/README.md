# Bird · création de documents, deuxième série

Huit briefs en français et anglais, trois essais indépendants par brief et par configuration. Les 48 fichiers ont été rouverts et convertis par LibreOffice, puis contrôlés avec pdftotext. Ils passent les contrôles de pagination attendue, de repères textuels et de limites de page. Ces mesures ne garantissent ni l’esthétique ni la compatibilité avec Microsoft Office. Les erreurs des fichiers natifs sont comptées même quand le PDF semble correct.

| Configuration | PowerPoint | Word | Réussite | USD par essai | Indice relatif 70/30 |
|---|---:|---:|---:|---:|---:|
| Standard | 8/12 | 6/12 | 14/24 (58,3 %) | 0,002398 | 100,00 |
| Vérification indépendante | 8/12 | 5/12 | 13/24 (54,2 %) | 0,002895 | 89,85 |

L’objectif du second profil était de comparer le fichier final à un contrôle indépendant, en demandant à l’agent de chercher un contre-exemple et de conserver sa meilleure version valide. L’écart de réussite vaut −4,2 points. L’intervalle à 95 % par rééchantillonnage apparié des tâches va de −20,8 à +12,5 points. Aucun gain démontré. Seules huit demandes différentes ont été testées.

![Résultats des 48 essais de création de documents](quality.svg)

## Ce que le premier barème a mal évalué

Le tableau conserve les résultats bruts. La [seconde lecture](review.py), effectuée après observation des fichiers, accepte trois formulations ou représentations équivalentes. Elle reconnaît le montant avec le code EUR avant les chiffres, une formulation française équivalente du nombre de présents et un rectangle éditable qui couvre exactement le fond. Les mêmes fichiers obtiennent alors 21/24 et 20/24. Ce changement mesure la sensibilité au barème. Il n’indique aucun progrès du modèle. La nouvelle grille devra être figée avant une autre série.

Les points à vérifier concernent la position exacte des étiquettes du graphique, les données du classeur embarqué, la différence entre un titre Word et le paragraphe qui le suit et la recommandation d’achat. Les étiquettes placées en haut au lieu du réglage explicite en bout de colonne sont lisibles dans les deux exports concernés. Le premier barème exige la propriété XML précise. Les contrôles de texte et de géométrie restent des approximations.

## Protocole reproductible

* [Huit demandes](tasks.json), six originales et deux utilisant des contrôles adaptés de [OSWorld](https://github.com/xlang-ai/OSWorld/tree/824274da89357f35f0be3d2dcb5c1f568c0ebf80/desktop_env/evaluators/metrics) sous [Apache 2.0](LICENSE-OSWorld). Les tâches de création et les scores sont propres à Bird. [OfficeRL](officerl.md) fournit en plus quatre entrées d’édition séparées, hors score.
* Qwen4‑35B‑A3B via Pearl Research, effort élevé, environnement Docker local isolé, sans réseau. Python avec python-pptx, python-docx, openpyxl et xlsxwriter. Maximum 16 étapes, 8 192 jetons par génération et 420 secondes par essai. Les deux lots ont été exécutés successivement. Aucune augmentation du plafond de commandes à ce nombre d’étapes.
* Même version expérimentale pour les deux lots. La consigne supplémentaire est donnée dans [settings.json](settings.json). L’agent n’a pas accès aux vérificateurs. Les critères natifs sont déterministes, binaires et tous obligatoires. Les barèmes ont été finalisés pendant la préparation de la campagne, avant la notation. Les résultats restent exploratoires.
* [Contrôles fichier par fichier et empreintes](checks.jsonl) · [Mesures](trials.jsonl) · [Rapport](report.json). Le score relatif normalise la réussite par le meilleur taux puis le coût par le prix minimal par essai, avec des poids de 70 % et 30 %. Il est propre à ce lot et ne se compare pas directement au classement de code. Les contrôles des PDF et la seconde lecture sont hors indice.

## Relancer les contrôles

Dans un environnement isolé avec Python 3.12, python-docx, python-pptx, pytest et Poppler, depuis ce répertoire, exécuter les commandes ci-dessous. Utiliser uniquement des fichiers de test de confiance. Produire le PDF depuis le fichier mesuré dans un convertisseur isolé et à jour.

```sh
python -m pytest -q
python panel.py slides-repairs repairs.pptx --pdf repairs.pdf
python panel.py word-policy continuite.docx --pdf continuite.pdf
python ../documents/document_score.py --manifest manifest.json --input trials.jsonl
```
