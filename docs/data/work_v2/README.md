# Famille « work » du réentraînement Bird S

Les compétences de travail de Bird, dans les invites exactes du harnais et les formats de réponse qu'il lit : éditions
de design (EditIntent), patchs de deck et de document (la couverture est la diapo 1), routage du canevas, dessins et
leurs éditions, graphiques (appel, note du harnais, commentaire chiffré) et leurs éditions, plans d'analyse de données,
plans de classeur, mémoire, kit de code, images d'une page, recherche avant rédaction, demande de lieu, brief du matin
et fiches.

- Code : `birds/synth/work_v2.py` (générateurs et validation), `birds/synth/work_v2_banks.py` (banques),
  `birds/synth/work_contam.py` (porte de contamination), `birds/synth/work_v2_teacher.py` (spécifications professeur).
- Construction : `.venv/bin/python scripts/build_work_v2.py --out out/work_v2` → `train.jsonl`, `eval.jsonl`,
  `manifest.json`, au format de `jobs/bird_job.py` (`--data out/work_v2`). Déterministe pour une graine.
- Professeur (prose) : `.venv/bin/python scripts/teacher_gen.py --family work --dry-run`, puis sans `--dry-run` avec
  `OVH_AI_TOKEN` dans l'environnement, ou `--submit-job` (clés `OVH_APPLICATION_KEY` / `OVH_APPLICATION_SECRET` /
  `OVH_CONSUMER_KEY` + `OVH_PROJECT_ID`) pour un job AI Training. Modèles ouverts sous licence Apache 2.0 seulement
  (gpt-oss-120b, Mistral-Small-3.2).
- Ici, seuls `manifest.json` (comptes par sous-famille, rejets, hachages sha256 des fichiers) et `sample.jsonl`
  (échantillon stratifié) sont versionnés ; les gros fichiers se reconstruisent.

Chaque exemple est validé par les contrôles du harnais lui-même (`intent.check` + `apply`, `patch.parse_patch` +
`apply_all` + l'effet voulu, `draw.apply_ops`, l'outil `make_chart` réel, `chartedit.apply_edit`, `planner.check` +
`run_query`, le planificateur de classeur, `memory.validate`, `codekit.check`, `codemedia.check`), puis par
`work_v2.validate` (schéma, JSON, appels conformes au schéma d'outil déclaré, règles de marque, aucun caractère CJK,
aucun chiffre de commentaire absent du graphique). Les demandes sont dédupliquées et passent la porte de
contamination : aucun item d'évaluation ou de banc (`evals/`, `bench/`, `scripts/bench_*.py`, `trigger_bench.py`…),
ni une quasi-copie (8-gramme partagé, Jaccard des trigrammes ≥ 0,8), n'entre à l'entraînement.

Raisonnement : sur les tours du modèle principal (patchs, graphiques, appels natifs), environ un tiers ; jamais sur les
planificateurs structurés, qui tournent sans raisonnement à l'exécution.
