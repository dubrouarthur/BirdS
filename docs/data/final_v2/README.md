# Bird S 4B — jeu d'entraînement final v2 (phase A)

Construit le 2026-12-03 par `scripts/build_final_v2.py` (graine 0), sans aucune génération : uniquement des données déjà produites, filtrées et vérifiées. Tous les chiffres ci-dessous sont lus dans `manifest.json`.

## En bref

- **SFT** : 122 031 conversations, 141 414 exemples (un par tour de la personne), **194,2 M tokens** par époque, dont 60,3 M appris (réponses de Bird).
- Français : **52 %** des conversations ; réflexion : 33 % des conversations (42 % des tokens) ; tranche longue (> 4 096 tokens, ≤ 12 288) : 4 294 conversations (4 %).
- Entreprise et documents : **61 %** des conversations ; couche Bird native (familles procédurales, corporate, professeurs, côtés choisis) : 40 %.
- Éval tenue à l'écart : 2 668 conversations (4,9 M tokens), jamais vues en train (mêmes invites exclues).
- **DPO** : 3 653 paires d'entraînement et 763 de développement (18,6 M tokens, deux côtés).

Méthode de comptage : tokens réels : chaque exemple (un par tour de la personne, birds.render.expand) rendu avec le gabarit de conversation de la base (birds/harness/chat_template.jinja) et encodé avec son tokenizer.json (birds.render.encode, le calcul de jobs/bird_job.py) ; tokens = somme des longueurs des exemples, label_tokens = tokens appris (réponses de l'assistant).

## Blocs du plan directeur (passe à 100 €)

| bloc | conversations | cible | tokens | cible | réflexion | FR |
|---|---:|---:|---:|---:|---:|---:|
| Entreprise Bird-native FR | 51 166 | 45 000 | 77,9 M | 72,0 M | 36 % | 68 % |
| Documents, decks, citations | 23 542 | 20 000 | 19,4 M | 44,0 M | 5 % | 58 % |
| Outils ouverts | 15 800 | 15 000 | 41,7 M | 45,0 M | 37 % | 0 % |
| Réflexion | 12 712 | 14 000 | 24,5 M | 28,0 M | 100 % | 43 % |
| Code | 8 893 | 8 000 | 22,7 M | 12,0 M | 27 % | 28 % |
| Rappel anti-oubli | 9 918 | 8 000 | 8,0 M | 8,0 M | 0 % | 74 % |
| **Total** | **122 031** | 110 000 | **194,2 M** | 210,0 M | 33 % | 52 % |

## Familles

| famille | bloc | conversations | tokens | FR | réflexion | longues |
|---|---|---:|---:|---:|---:|---:|
| `om:nemotron_agentic_v1` | outils_ouverts | 3 000 | 12,2 M | 0 % | 74 % | 72 |
| `teacher_corp` | entreprise | 8 879 | 11,6 M | 100 % | 100 % | 1 |
| `om:nemotron_pt_v1_tool` | outils_ouverts | 2 500 | 11,1 M | 0 % | 30 % | 109 |
| `teacher_think` | reflexion | 4 991 | 10,8 M | 100 % | 100 % | 42 |
| `mix:router` | entreprise | 3 000 | 6,9 M | 83 % | 0 % | 0 |
| `om:openthoughts_agent` | code | 1 600 | 6,7 M | 0 % | 87 % | 961 |
| `mix:tools_v2:call` | entreprise | 3 200 | 6,5 M | 65 % | 31 % | 0 |
| `om:fineweb2_hq_qa_fr` | documents | 6 500 | 5,9 M | 100 % | 0 % | 0 |
| `om:nemotron_math_v2` | reflexion | 3 300 | 5,4 M | 0 % | 100 % | 0 |
| `mix:work_v2:tool_loop` | entreprise | 900 | 5,3 M | 60 % | 34 % | 900 |
| `pref_chosen` | entreprise | 2 019 | 5,2 M | 54 % | 16 % | 0 |
| `mix:tools_v2:loop` | entreprise | 2 361 | 5,1 M | 65 % | 28 % | 0 |
| `ex:toucan_oss` | outils_ouverts | 1 100 | 4,8 M | 0 % | 100 % | 0 |
| `om:swe_hero` | code | 700 | 4,2 M | 0 % | 0 % | 662 |
| `om:swe_rebench` | code | 700 | 4,0 M | 0 % | 0 % | 700 |
| `mix:tools_v2:followup` | entreprise | 1 800 | 3,9 M | 64 % | 30 % | 0 |
| `mix:work_v2:tool_call_extra` | entreprise | 600 | 3,3 M | 68 % | 32 % | 600 |
| `om:nemotron_if_chat:think` | reflexion | 1 200 | 3,2 M | 0 % | 100 % | 47 |
| `mix:tools_v2:parallel` | entreprise | 1 474 | 3,1 M | 64 % | 30 % | 0 |
| `ex:toucan_kimi` | outils_ouverts | 1 000 | 3,1 M | 0 % | 0 % | 0 |
| `om:jupyter_agent` | code | 1 100 | 3,0 M | 0 % | 0 % | 91 |
| `mix:tools_v2:nocall` | entreprise | 1 478 | 2,9 M | 64 % | 31 % | 0 |
| `corp:corporate_mail` | entreprise | 1 714 | 2,6 M | 60 % | 19 % | 0 |
| `mix:tools_v2:unavailable` | entreprise | 1 174 | 2,4 M | 61 % | 33 % | 0 |
| `om:nemotron_if_chat:plain` | rappel | 1 000 | 2,3 M | 0 % | 0 % | 48 |
| `ex:toucan_qwen3` | outils_ouverts | 800 | 2,2 M | 0 % | 3 % | 0 |
| `om:ccass_sommaires` | documents | 3 500 | 2,1 M | 100 % | 0 % | 0 |
| `om:nemotron_multilingual_fr:code_fr:plain` | code | 1 400 | 2,0 M | 100 % | 0 % | 0 |
| `ex:grounded_qa` | documents | 1 500 | 1,9 M | 6 % | 0 % | 0 |
| `om:smoltalk2_table_think` | reflexion | 1 000 | 1,9 M | 0 % | 100 % | 60 |
| `corp:corporate_chart` | entreprise | 880 | 1,9 M | 62 % | 53 % | 0 |
| `ex:s1_deepresearch` | outils_ouverts | 800 | 1,8 M | 0 % | 100 % | 0 |
| `ex:rag_glaive` | documents | 2 000 | 1,7 M | 0 % | 0 % | 0 |
| `mix:work_v2:router` | entreprise | 700 | 1,6 M | 53 % | 0 % | 0 |
| `corp:corporate_deck` | documents | 785 | 1,5 M | 60 % | 54 % | 0 |
| `ex:hermes_agent_traces_kimi` | outils_ouverts | 600 | 1,5 M | 0 % | 100 % | 0 |
| `corp:corporate_minutes` | documents | 871 | 1,4 M | 60 % | 34 % | 0 |
| `mix:guardrails` | entreprise | 828 | 1,4 M | 53 % | 31 % | 0 |
| `mix:tools_v2:sequential` | entreprise | 588 | 1,4 M | 69 % | 27 % | 0 |
| `om:nemotron_safety` | entreprise | 2 000 | 1,4 M | 0 % | 99 % | 1 |
| `om:euromultisynth_fr:work_office` | entreprise | 2 000 | 1,3 M | 100 % | 0 % | 0 |
| `om:synsql` | code | 1 000 | 1,3 M | 0 % | 100 % | 0 |
| `mix:work_v2:workbook_plan` | entreprise | 900 | 1,2 M | 55 % | 0 % | 0 |
| `ex:structured_extraction` | documents | 1 029 | 1,2 M | 7 % | 0 % | 0 |
| `ex:glaive_reasoning` | reflexion | 800 | 1,2 M | 0 % | 100 % | 0 |
| `ex:openthoughts` | reflexion | 600 | 1,1 M | 0 % | 100 % | 0 |
| `ex:toolcall_fr` | entreprise | 442 | 1,1 M | 100 % | 0 % | 0 |
| `ex:when2call` | outils_ouverts | 2 000 | 1,1 M | 0 % | 0 % | 0 |
| `ex:bird_medium:chat` | rappel | 1 000 | 1,0 M | 100 % | 0 % | 0 |
| `corp:corporate_sheet` | entreprise | 577 | 1,0 M | 60 % | 40 % | 0 |
| `ex:hermes_fc_glaive` | outils_ouverts | 800 | 1,0 M | 0 % | 0 % | 0 |
| `ex:smol_smoltalk` | rappel | 600 | 0,9 M | 0 % | 0 % | 0 |
| `mix:work_v2:data_plan` | entreprise | 900 | 0,9 M | 58 % | 0 % | 0 |
| `ex:bird_medium:finance` | entreprise | 2 288 | 0,9 M | 49 % | 49 % | 0 |
| `ex:bird_medium:reasoning` | reflexion | 1 150 | 0,9 M | 100 % | 41 % | 0 |
| `mix:work_v2:draw_compose` | entreprise | 600 | 0,9 M | 58 % | 0 % | 0 |
| `ex:table_gpt` | documents | 1 000 | 0,8 M | 0 % | 0 % | 0 |
| `ex:hermes_agent_traces_glm` | outils_ouverts | 300 | 0,8 M | 0 % | 100 % | 0 |
| `mix:work_v2:canvas_patch` | documents | 1 382 | 0,7 M | 57 % | 32 % | 0 |
| `ex:hermes_fc` | outils_ouverts | 400 | 0,7 M | 0 % | 0 % | 0 |
| `om:euromultisynth_fr:work_general` | rappel | 900 | 0,7 M | 100 % | 0 % | 0 |
| `om:xlam_60k` | outils_ouverts | 1 000 | 0,7 M | 0 % | 0 % | 0 |
| `ex:smoltalk2_fr` | rappel | 1 200 | 0,6 M | 100 % | 0 % | 0 |
| `ex:slides_officesmith` | documents | 830 | 0,6 M | 48 % | 0 % | 0 |
| `mix:work_v2:codekit` | code | 494 | 0,6 M | 98 % | 0 % | 0 |
| `ex:smol_summarize` | documents | 1 200 | 0,6 M | 0 % | 0 % | 0 |
| `corp:corporate_clarify` | entreprise | 351 | 0,5 M | 56 % | 42 % | 0 |
| `om:euromultisynth_fr:work_translation` | entreprise | 1 000 | 0,5 M | 100 % | 0 % | 0 |
| `om:nemotron_multilingual_fr:code_fr:think` | code | 554 | 0,5 M | 100 % | 0 % | 0 |
| `om:oasst2` | rappel | 1 000 | 0,5 M | 11 % | 0 % | 0 |
| `mix:work_v2:memory_extract` | entreprise | 700 | 0,5 M | 53 % | 0 % | 0 |
| `mix:work_v2:edit_intent` | entreprise | 1 000 | 0,5 M | 61 % | 0 % | 0 |
| `ex:bird_medium:emails` | entreprise | 1 500 | 0,4 M | 80 % | 0 % | 0 |
| `corp:corporate_translate` | entreprise | 547 | 0,4 M | 62 % | 0 % | 0 |
| `ex:frenchqa` | documents | 1 332 | 0,4 M | 100 % | 0 % | 0 |
| `om:nemotron_multilingual_fr:math_fr:plain` | rappel | 300 | 0,4 M | 100 % | 0 % | 0 |
| `ex:bird_medium:tables` | entreprise | 479 | 0,4 M | 0 % | 0 % | 0 |
| `om:sqale2_text_to_sql` | code | 1 000 | 0,4 M | 0 % | 0 % | 0 |
| `ex:bird_medium:slides` | documents | 413 | 0,4 M | 15 % | 0 % | 0 |
| `ex:multilingual_thinking` | reflexion | 350 | 0,3 M | 0 % | 100 % | 0 |
| `ex:hermes_json_agentic` | outils_ouverts | 500 | 0,3 M | 0 % | 0 % | 0 |
| `om:nemotron_multilingual_fr:stem_fr:plain` | rappel | 600 | 0,3 M | 100 % | 0 % | 0 |
| `ex:nemotron_fr` | reflexion | 800 | 0,3 M | 100 % | 0 % | 0 |
| `ex:xlam_irrelevance` | outils_ouverts | 500 | 0,3 M | 0 % | 0 % | 0 |
| `corp:corporate_bird` | entreprise | 130 | 0,3 M | 56 % | 32 % | 0 |
| `ex:smol_rewrite` | documents | 800 | 0,3 M | 0 % | 0 % | 0 |
| `mix:work_v2:draw_edit` | entreprise | 400 | 0,2 M | 52 % | 0 % | 0 |
| `om:smoltalk2_aya_fr` | rappel | 417 | 0,2 M | 86 % | 0 % | 0 |
| `om:nemotron_multilingual_fr:stem_fr:think` | reflexion | 600 | 0,2 M | 100 % | 0 % | 0 |
| `ex:emails_fr_en` | entreprise | 1 200 | 0,2 M | 54 % | 0 % | 0 |
| `ex:hermes_json_single` | outils_ouverts | 500 | 0,2 M | 0 % | 0 % | 0 |
| `mix:identity` | entreprise | 2 226 | 0,2 M | 58 % | 26 % | 0 |
| `ex:synth_fr` | rappel | 300 | 0,1 M | 100 % | 0 % | 0 |
| `ex:aya_fr` | rappel | 500 | 0,1 M | 100 % | 0 % | 0 |
| `ex:text_to_sql` | code | 300 | 0,1 M | 0 % | 0 % | 0 |
| `mix:work_v2:places_ask` | entreprise | 274 | 0,1 M | 59 % | 0 % | 0 |
| `mix:work_v2:memory_classify` | entreprise | 57 | 0,0 M | 49 % | 0 % | 0 |
| `ex:coedit` | documents | 400 | 0,0 M | 0 % | 0 % | 0 |
| `om:nemotron_multilingual_fr:math_fr:think` | reflexion | 22 | 0,0 M | 100 % | 0 % | 0 |
| `mix:work_v2:code_pictures` | code | 45 | 0,0 M | 64 % | 0 % | 0 |

## Règles appliquées à chaque conversation

1. Un seul format (`birds/schema.py`), chaque appel d'outil valide contre le schéma offert.
2. Identité et marque : aucune autre identité de modèle, aucun nom du modèle de base que la personne n'a pas écrit, règles de marque de Bird sur ses propres réponses ; un exemple français de professeur réfléchit en français.
3. Contamination nulle : porte `contam_gate` (82 fichiers d'éval et de banc, 12 660 chaînes, plus `bench.jsonl`, `bench_heldout.jsonl`) et 13-grammes contre les références d'éval des jeux ouverts (`refs.jsonl.zst`).
4. Encodable : chaque exemple passe `birds.render.encode` avec le vrai tokenizer dans 12 288 tokens ; `jobs/bird_job.py` n'écarte donc rien.
5. Dédoublonnage sur toutes les sources (premier tour normalisé + empreinte de la réponse ; une formulation 3 fois au plus).
6. Familles plafonnées (`birds/synth/final_v2.py`, `PLAN`), tirées avec la graine 0 ; 1 % de chaque famille et les familles de gabarits tenues à l'écart de mix_v2 forment l'éval.

## Rejets

| motif | nombre |
|---|---:|
| contamination_ngram8 | 4 130 |
| contamination_refs | 1 017 |
| invite_du_dev_dpo | 572 |
| formulation_x3 | 429 |
| appel_invalide | 300 |
| indices_de_tentatives | 247 |
| doublon | 161 |
| langue_incoherente | 132 |
| contamination_exact | 101 |
| contamination_near | 56 |
| contamination_contains | 43 |
| invite_en_eval | 42 |
| nom_modele_base | 4 |
| marque_hardware | 2 |
| autre_identite | 1 |
| trop_long | 1 |

## Sources écartées

- `mix:recall_v1` (37 920 lignes) : rappel v1 de mix_v2 : remplacé par sa version nettoyée, data-v2/existing (aucune source comptée deux fois)
- `ex:nemotron_agentic` (7 878 lignes) : licence OpenMDW-1.1 à relire (déjà écartée de mix_v2) ; Nemotron-Agentic-v1 (cc-by-4.0) la remplace via open_more
- `ex:nemotron_agentic_knowledge` (3 000 lignes) : licence OpenMDW-1.1 à relire (déjà écartée de mix_v2)
- `om:service_public` (2 000 lignes) : graines (invites seules) : il faut un professeur pour les réponses
- `om:travail_emploi` (260 lignes) : graines (invites seules) : il faut un professeur pour les réponses
- `om:personas_france` (20 000 lignes) : graines (invites seules) : il faut un professeur pour les réponses
- `om:aya_redteaming_fr` (705 lignes) : graines (invites seules) : il faut un professeur pour les réponses
- `om:rl_conversational_pivot` (5 000 lignes) : jeu RL (réponse attendue, pas de conversation complète) : phase C
- `om:rl_function_calling_pivot` (3 000 lignes) : jeu RL (réponse attendue, pas de conversation complète) : phase C
- `om:helpsteer3_pref` (6 000 lignes) : paires de préférences générales : hors SFT (les paires DPO de Bird ciblent ses défauts)

## Entraîner

```bash
python jobs/bird_job.py train --data final_v2/sft --out out/bird-s-v2-sft --max-len 12288 --batch-tokens 16384 --grad-accum 4 --lora-r 64 --lora-alpha 64 --lr 0.0001 --warmup 0.03 --epochs 1
python jobs/bird_dpo.py --sft-adapter out/bird-s-v2-sft/adapter-best --data final_v2/dpo --out out/bird-s-v2-dpo --max-len 4096
```

## Fichiers

| fichier | lignes | octets | SHA-256 |
|---|---:|---:|---|
| `sft/train.jsonl` | 122 031 | 672 732 681 | `a19d1ea39f2cc49df82940ace18863da3e07b16e4a6b4e5f8e9d3784f244fcd9` |
| `sft/eval.jsonl` | 2 668 | 18 250 198 | `2f17bb55cb0bd31a6bb99a4bfb5971a59fd00f97a143f7278ab1172b755f3cd5` |
| `dpo/pairs_train.jsonl` | 3 653 | 33 834 337 | `c50e1c6c47b239cf26718018f27af61e2064c6a472258c124156f4badeba5580` |
| `dpo/pairs_dev.jsonl` | 763 | 7 039 277 | `e3db0d1cbb6f712f1c1470b10cd95144f463c73e0e1cfbaae9794b96a24789ff` |

Licences des lignes : apache-2.0 87 723, cc-by-4.0 25 008, odc-by 6 500, mit 2 800.
