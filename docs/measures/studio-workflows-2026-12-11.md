# Studio — déroulés : mesure W1 (« Décrire le déroulé avec Bird »), 11-12/12/2026

Banc : `scripts/studio_workflow_eval.py --app URL` sur `tests/data/studio_workflows/draft_cases.json` (11 cas qui
demandent un déroulé, FR 8 / EN 3 ; 5 négatifs où un agent simple suffit ; 3 « Améliorer » sur les modèles). Modèle
en direct, une app locale (`serve.py --base-url …`, `BIRD_STUDIO_WORKFLOWS=1`). Chaque réponse passe le contrôle du
serveur (`clean_workflow`) avant d'être comptée. W2 (exécution des 7 modèles sur le modèle) n'est pas encore mesuré.

| Indicateur (cas « déroulé », sur 11) | Run 1 (avant) | Run 2 (consigne « sortie la plus structurée ») | Run 3 (retenu) |
| --- | --- | --- | --- |
| Schéma et références valides | 5 | 3 | **9** |
| Nombre d'étapes dans la fourchette | 5 | 2 | **9** |
| Types de sortie demandés présents | 0 | 1 | 1 |
| Familles d'outils demandées | 8 | 9 | **10** |
| Validation présente quand demandée | 10 | 9 | **11** |
| Entrées présentes | 7 | 4 | **9** |
| Aucun serveur inventé | 11 | 11 | 11 |
| Négatifs : agent simple (faux déclenchements) | 3/5 (2) * | 5/5 (0) | 3/5 (2) |
| « Améliorer » change vraiment le déroulé | 3/3 | 1/3 | 3/3 |
| Médiane (s) | 15,1 | 12,7 | 11,4 |

\* Run 1 avait deux négatifs proches de l'exemple de forme du prompt (météo) : remplacés avant les runs 2 et 3 par
des cas tenus hors du prompt (horaires d'une médiathèque, de musées). Les 11 cas « déroulé » et les 3 « Améliorer »
sont identiques sur les trois runs.

Ce qui a changé entre les runs (journal des échecs du serveur : chemins et codes, jamais les mots de la personne) :

- **Run 2** : une phrase de consigne poussait vers la sortie la plus structurée. Le modèle choisit alors des tableaux
  sans colonnes (`columns : too_few`, puis `chart_source` en cascade) : **moins bien**, consigne retirée.
- **Run 3** (état livré) : budget du brouillon 25 → 60 s (3 réponses sur 19 coupées par le délai au run 2) ; une étape
  « pour chaque » fichier d'une entrée rend cette entrée multiple dans la conversion du brouillon (règle de forme,
  testée : `test_a_step_for_each_file_makes_its_input_take_several_files`).

Reste à gagner, par le modèle et non par des règles : **le type de sortie** (le modèle écrit `text` presque partout,
1/11) et les deux négatifs anglais (un déroulé d'une seule étape au lieu d'un agent). Prochaine étape : un schéma de
sortie par type (`anyOf` : un tableau exige 2 à 10 colonnes, une fiche ses champs, un graphique sa source) pour que le
décodage contraint ne puisse plus produire un tableau vide, puis des exemples d'entraînement « déroulé depuis des
mots » validés à la main (cas d'évaluation gardés hors entraînement), mesurés sur ce même banc.
