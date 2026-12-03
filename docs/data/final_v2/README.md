# Bird S 4B — jeu d'entraînement final v2 (phase A)

Construit le 2026-12-03 par `scripts/build_final_v2.py` (graine 0), sans aucune génération : uniquement des données déjà produites, filtrées et vérifiées. Tous les chiffres ci-dessous sont lus dans `manifest.json`.

## En bref

- **SFT** : 110 819 conversations, 127 550 exemples (un par tour de la personne), **189,5 M tokens** par époque, dont 61,8 M appris (réponses de Bird).
- Français : **54 %** des conversations ; réflexion : 36 % des conversations (45 % des tokens) ; tranche longue (> 4 096 tokens, ≤ 12 288) : 4 323 conversations (4 %), dont 1 639 longues surtout par leur catalogue d'outils (moins de 5 % de tokens appris).
- Entreprise et documents : **58 %** des conversations (42 % en français, 37 % Bird natif) ; couche Bird native (familles procédurales, corporate, professeurs, côtés choisis) : 42 %.
- Éval tenue à l'écart (`sft/eval.jsonl`) : 2 277 conversations (4,0 M tokens), 2 % de chaque famille, jamais vues en train (même formulation, même premier tour ou même document exclus). Diagnostic à part (`sft/eval_templates.jsonl`) : 1 426 conversations des familles de gabarits tenues à l'écart de mix_v2 (surtout le routeur).
- **DPO** : 2 719 paires d'entraînement et 763 de développement (13,8 M tokens, deux côtés) ; aucune invite du dev DPO ni de l'éval SFT dans le train, 6 paires au plus par invite.

Méthode de comptage : tokens réels : chaque exemple (un par tour de la personne, birds.render.expand) rendu avec le gabarit de conversation de la base (birds/harness/chat_template.jinja) et encodé avec son tokenizer.json (birds.render.encode, le calcul de jobs/bird_job.py) ; tokens = somme des longueurs des exemples, label_tokens = tokens appris (réponses de l'assistant).

## Blocs du plan directeur (passe à 100 €)

| bloc | conversations | cible | tokens | cible | appris | réflexion | FR |
|---|---:|---:|---:|---:|---:|---:|---:|
| Entreprise Bird-native FR | 50 602 | 45 000 | 77,2 M | 72,0 M | 15,7 M | 34 % | 73 % |
| Documents, decks, citations | 13 968 | 20 000 | 11,5 M | 44,0 M | 1,4 M | 6 % | 68 % |
| Outils ouverts | 15 400 | 15 000 | 45,6 M | 45,0 M | 12,6 M | 43 % | 0 % |
| Réflexion | 13 027 | 14 000 | 25,8 M | 28,0 M | 20,9 M | 100 % | 38 % |
| Code | 8 884 | 8 000 | 23,0 M | 12,0 M | 7,5 M | 30 % | 28 % |
| Rappel anti-oubli | 8 938 | 8 000 | 6,4 M | 8,0 M | 3,7 M | 0 % | 73 % |
| **Total** | **110 819** | 110 000 | **189,5 M** | 210,0 M | 61,8 M | 36 % | 54 % |

## Familles

| famille | bloc | conversations | tokens | appris | FR | réflexion | longues |
|---|---|---:|---:|---:|---:|---:|---:|
| `om:nemotron_agentic_v1` | outils_ouverts | 4 000 | 15,9 M | 5,3 M | 0 % | 76 % | 91 |
| `teacher_corp` | entreprise | 8 787 | 11,5 M | 9,1 M | 100 % | 100 % | 1 |
| `om:nemotron_pt_v1_tool` | outils_ouverts | 2 500 | 11,1 M | 2,9 M | 0 % | 31 % | 105 |
| `teacher_think` | reflexion | 4 931 | 10,7 M | 9,0 M | 100 % | 100 % | 41 |
| `mix:router` | entreprise | 2 995 | 6,8 M | 0,1 M | 83 % | 0 % | 0 |
| `om:openthoughts_agent` | code | 1 600 | 6,7 M | 2,2 M | 0 % | 87 % | 959 |
| `om:nemotron_math_v2` | reflexion | 4 000 | 6,5 M | 6,1 M | 0 % | 100 % | 0 |
| `mix:tools_v2:call` | entreprise | 3 200 | 6,5 M | 0,2 M | 65 % | 31 % | 0 |
| `mix:work_v2:tool_loop` | entreprise | 900 | 5,3 M | 0,1 M | 60 % | 34 % | 900 |
| `pref_chosen` | entreprise | 1 999 | 5,1 M | 0,2 M | 54 % | 16 % | 0 |
| `mix:tools_v2:loop` | entreprise | 2 345 | 5,1 M | 0,2 M | 65 % | 28 % | 0 |
| `ex:toucan_oss` | outils_ouverts | 1 100 | 4,8 M | 1,6 M | 0 % | 100 % | 0 |
| `ex:toucan_kimi` | outils_ouverts | 1 400 | 4,3 M | 0,9 M | 0 % | 0 % | 0 |
| `om:swe_hero` | code | 700 | 4,2 M | 0,6 M | 0 % | 0 % | 664 |
| `om:nemotron_if_chat:think` | reflexion | 1 600 | 4,2 M | 2,5 M | 0 % | 100 % | 62 |
| `om:swe_rebench` | code | 700 | 4,0 M | 0,4 M | 0 % | 0 % | 700 |
| `om:euromultisynth_fr:work_office` | entreprise | 6 000 | 4,0 M | 2,5 M | 100 % | 0 % | 0 |
| `mix:tools_v2:followup` | entreprise | 1 795 | 3,9 M | 0,1 M | 63 % | 31 % | 0 |
| `om:fineweb2_hq_qa_fr` | documents | 3 612 | 3,4 M | 0,1 M | 100 % | 0 % | 0 |
| `ex:toucan_qwen3` | outils_ouverts | 1 200 | 3,4 M | 0,8 M | 0 % | 4 % | 0 |
| `mix:work_v2:tool_call_extra` | entreprise | 600 | 3,3 M | 0,0 M | 68 % | 32 % | 600 |
| `mix:tools_v2:parallel` | entreprise | 1 456 | 3,1 M | 0,2 M | 64 % | 30 % | 0 |
| `om:jupyter_agent` | code | 1 100 | 3,0 M | 1,6 M | 0 % | 0 % | 93 |
| `mix:tools_v2:nocall` | entreprise | 1 466 | 2,8 M | 0,0 M | 64 % | 31 % | 0 |
| `om:ccass_sommaires` | documents | 3 886 | 2,3 M | 0,4 M | 100 % | 0 % | 0 |
| `om:nemotron_if_chat:plain` | rappel | 1 000 | 2,3 M | 0,7 M | 0 % | 0 % | 47 |
| `ex:openthoughts` | reflexion | 1 150 | 2,2 M | 2,0 M | 0 % | 100 % | 0 |
| `mix:tools_v2:unavailable` | entreprise | 1 060 | 2,1 M | 0,0 M | 57 % | 32 % | 0 |
| `om:nemotron_multilingual_fr:code_fr:plain` | code | 1 400 | 2,0 M | 1,5 M | 100 % | 0 % | 0 |
| `om:smoltalk2_table_think` | reflexion | 1 000 | 1,9 M | 1,0 M | 0 % | 100 % | 59 |
| `corp:corporate_mail` | entreprise | 1 311 | 1,8 M | 0,2 M | 60 % | 18 % | 0 |
| `corp:corporate_chart` | entreprise | 866 | 1,8 M | 0,2 M | 62 % | 53 % | 0 |
| `ex:s1_deepresearch` | outils_ouverts | 800 | 1,8 M | 0,7 M | 0 % | 100 % | 0 |
| `om:synsql` | code | 1 300 | 1,7 M | 0,9 M | 0 % | 100 % | 0 |
| `mix:work_v2:router` | entreprise | 696 | 1,6 M | 0,0 M | 53 % | 0 % | 0 |
| `ex:grounded_qa` | documents | 1 245 | 1,6 M | 0,0 M | 9 % | 0 % | 0 |
| `ex:hermes_agent_traces_kimi` | outils_ouverts | 600 | 1,5 M | 0,2 M | 0 % | 100 % | 0 |
| `corp:corporate_minutes` | documents | 859 | 1,4 M | 0,2 M | 59 % | 34 % | 0 |
| `mix:guardrails` | entreprise | 820 | 1,4 M | 0,1 M | 53 % | 31 % | 0 |
| `om:nemotron_safety` | entreprise | 2 000 | 1,4 M | 1,1 M | 0 % | 99 % | 1 |
| `mix:tools_v2:sequential` | entreprise | 583 | 1,4 M | 0,1 M | 69 % | 27 % | 0 |
| `mix:work_v2:workbook_plan` | entreprise | 900 | 1,2 M | 0,0 M | 55 % | 0 % | 0 |
| `ex:structured_extraction` | documents | 1 021 | 1,2 M | 0,2 M | 7 % | 0 % | 0 |
| `ex:when2call` | outils_ouverts | 2 000 | 1,1 M | 0,1 M | 0 % | 0 % | 0 |
| `om:euromultisynth_fr:work_translation` | entreprise | 1 998 | 1,1 M | 0,7 M | 100 % | 0 % | 0 |
| `ex:smoltalk2_fr` | rappel | 2 000 | 1,0 M | 0,8 M | 100 % | 0 % | 0 |
| `mix:work_v2:data_plan` | entreprise | 900 | 0,9 M | 0,0 M | 57 % | 0 % | 0 |
| `mix:work_v2:draw_compose` | entreprise | 600 | 0,9 M | 0,0 M | 58 % | 0 % | 0 |
| `ex:toolcall_fr` | entreprise | 333 | 0,8 M | 0,0 M | 100 % | 0 % | 0 |
| `ex:hermes_agent_traces_glm` | outils_ouverts | 300 | 0,8 M | 0,1 M | 0 % | 100 % | 0 |
| `corp:corporate_sheet` | entreprise | 443 | 0,8 M | 0,1 M | 56 % | 40 % | 0 |
| `om:oasst2` | rappel | 1 500 | 0,8 M | 0,5 M | 11 % | 0 % | 0 |
| `mix:work_v2:canvas_patch` | documents | 1 370 | 0,7 M | 0,1 M | 57 % | 32 % | 0 |
| `om:euromultisynth_fr:work_general` | rappel | 900 | 0,7 M | 0,5 M | 100 % | 0 % | 0 |
| `om:xlam_60k` | outils_ouverts | 1 000 | 0,7 M | 0,1 M | 0 % | 0 % | 0 |
| `ex:slides_officesmith` | documents | 819 | 0,6 M | 0,3 M | 48 % | 0 % | 0 |
| `mix:work_v2:codekit` | code | 490 | 0,6 M | 0,0 M | 98 % | 0 % | 0 |
| `om:nemotron_multilingual_fr:code_fr:think` | code | 549 | 0,5 M | 0,3 M | 100 % | 0 % | 0 |
| `mix:work_v2:memory_extract` | entreprise | 700 | 0,5 M | 0,1 M | 53 % | 0 % | 0 |
| `mix:work_v2:edit_intent` | entreprise | 1 000 | 0,5 M | 0,0 M | 61 % | 0 % | 0 |
| `corp:corporate_translate` | entreprise | 541 | 0,4 M | 0,1 M | 62 % | 0 % | 0 |
| `om:nemotron_multilingual_fr:math_fr:plain` | rappel | 300 | 0,4 M | 0,3 M | 100 % | 0 % | 0 |
| `om:sqale2_text_to_sql` | code | 1 000 | 0,4 M | 0,1 M | 0 % | 0 % | 0 |
| `ex:multilingual_thinking` | reflexion | 346 | 0,3 M | 0,3 M | 0 % | 100 % | 0 |
| `om:nemotron_multilingual_fr:stem_fr:plain` | rappel | 600 | 0,3 M | 0,1 M | 100 % | 0 % | 0 |
| `ex:nemotron_fr` | reflexion | 800 | 0,3 M | 0,2 M | 100 % | 0 % | 0 |
| `ex:xlam_irrelevance` | outils_ouverts | 500 | 0,3 M | 0,0 M | 0 % | 0 % | 0 |
| `corp:corporate_deck` | documents | 156 | 0,3 M | 0,0 M | 53 % | 53 % | 0 |
| `corp:corporate_bird` | entreprise | 127 | 0,3 M | 0,0 M | 56 % | 31 % | 0 |
| `corp:corporate_clarify` | entreprise | 162 | 0,2 M | 0,0 M | 55 % | 43 % | 0 |
| `mix:work_v2:draw_edit` | entreprise | 400 | 0,2 M | 0,0 M | 53 % | 0 % | 0 |
| `om:smoltalk2_aya_fr` | rappel | 416 | 0,2 M | 0,2 M | 86 % | 0 % | 0 |
| `om:nemotron_multilingual_fr:stem_fr:think` | reflexion | 600 | 0,2 M | 0,1 M | 100 % | 0 % | 0 |
| `ex:emails_fr_en` | entreprise | 1 200 | 0,2 M | 0,0 M | 54 % | 0 % | 0 |
| `mix:identity` | entreprise | 2 198 | 0,2 M | 0,1 M | 58 % | 26 % | 0 |
| `ex:synth_fr` | rappel | 300 | 0,1 M | 0,1 M | 100 % | 0 % | 0 |
| `ex:aya_fr` | rappel | 500 | 0,1 M | 0,1 M | 100 % | 0 % | 0 |
| `ex:coedit` | documents | 1 000 | 0,1 M | 0,0 M | 0 % | 0 % | 0 |
| `mix:work_v2:places_ask` | entreprise | 221 | 0,0 M | 0,0 M | 55 % | 0 % | 0 |
| `om:nemotron_multilingual_fr:math_fr:think` | reflexion | 22 | 0,0 M | 0,0 M | 100 % | 0 % | 0 |
| `mix:work_v2:code_pictures` | code | 45 | 0,0 M | 0,0 M | 64 % | 0 % | 0 |

## Règles appliquées à chaque conversation

1. Un seul format (`birds/schema.py`), chaque appel d'outil valide contre le schéma offert, clés en trop refusées comme le fait le garde du harnais (`birds/harness/guard.validate_args`).
2. Identité et marque : aucune autre identité de modèle (« As ChatGPT », politiques d'OpenAI prises à son compte, « Open Assistant », date de coupure annoncée…), aucun nom du modèle de base que la personne n'a pas écrit, règles de marque de Bird sur ses propres réponses ; un exemple français réfléchit en français (sinon la trace est retirée, ou l'exemple écarté s'il est Bird natif).
3. Contamination nulle : porte `contam_gate` (82 fichiers d'éval et de banc, 12 660 chaînes, plus `bench.jsonl`, `bench_heldout.jsonl`) et 13-grammes contre les références d'éval des jeux ouverts (`refs.jsonl.zst`).
4. Encodable : chaque exemple passe `birds.render.encode` avec le vrai tokenizer dans 12 288 tokens ; `jobs/bird_job.py` n'écarte donc rien.
5. Dédoublonnage sur toutes les sources (premier tour normalisé + empreinte de la réponse) ; une formulation 3 fois au plus ; une même réponse rédigée 25 fois au plus par famille (`ex:grounded_qa` : 300).
6. Qualité : calculs recalculés (sommes et produits entiers faux écartés), articles de loi abrogés (L441-6 pour les retards de paiement), transfert vers un humain que Bird ne sait pas faire, réponses d'un ou deux mots de FineWeb2-QA, langue de la réponse, adresses e-mail personnelles remplacées par `personneN@example.com` (197 dans le train).
7. Familles plafonnées (`birds/synth/final_v2.py`, `PLAN`), tirées avec la graine 0 ; 2 % de chaque famille forment l'éval.

## Rejets

| motif | nombre |
|---|---:|
| contamination_ngram8 | 2 854 |
| reponse_identique | 2 305 |
| reponse_courte | 1 604 |
| contamination_refs | 1 016 |
| appel_invalide | 577 |
| invite_du_dev_dpo | 572 |
| formulation_x3 | 468 |
| indices_de_tentatives | 251 |
| invite_en_eval | 186 |
| transfert_humain | 150 |
| langue_incoherente | 143 |
| contamination_exact | 100 |
| contamination_near | 58 |
| doublon | 48 |
| contamination_contains | 39 |
| autre_identite | 30 |
| invite_en_eval_apres_coup | 24 |
| calcul_faux | 10 |
| article_abroge | 4 |
| nom_modele_base | 4 |
| marque_hardware | 2 |
| trop_long | 1 |

## Sources et licences

Chaque ligne porte sa licence (`license`) et sa source (`source`). Attribution due aux auteurs ci-dessous (CC BY 4.0 et ODC-By l'exigent). « Générateur » : modèle qui a écrit les réponses, selon la fiche du jeu ; « à vérifier » quand la fiche ne le nomme pas.

| source | conversations | dépôt | licence | générateur | attribution |
|---|---:|---|---|---|---|
| `aya_fr` | 500 | `CohereLabs/aya_dataset` | apache-2.0 | humain (annotateurs Aya) | — |
| `bird_corporate_v2` | 4 465 | `adubrou/birds-sft-v2 (corporate_v2/)` | apache-2.0 | procédural (birds/synth/corporate_v2*.py), sans modèle | — |
| `bird_guardrails` | 820 | `adubrou/birds-sft-v2 (mix/)` | apache-2.0 | procédural (scripts/build_mix_v2.py), sans modèle | — |
| `bird_identity` | 2 198 | `adubrou/birds-sft-v2 (identity/)` | apache-2.0 | procédural (birds/synth/identity_facts.py), sans modèle | — |
| `bird_pref_v2` | 1 999 | `adubrou/birds-sft-v2 (preference_v2/)` | apache-2.0 | procédural (birds/synth/preference_v2.py), sans modèle | — |
| `bird_tools` | 2 995 | `adubrou/birds-sft-v2 (mix/)` | apache-2.0 | procédural (birds/synth, scripts/build_mix_v2.py), sans modèle | — |
| `bird_tools_v2` | 11 905 | `adubrou/birds-sft-v2 (tools_v2/)` | apache-2.0 | procédural (birds/synth/tools_v2.py), sans modèle | — |
| `bird_work_v2` | 8 822 | `adubrou/birds-sft-v2 (work_v2/)` | apache-2.0 | procédural (birds/synth/work_v2*.py), sans modèle | — |
| `ccass_sommaires` | 3 886 | `Cour-de-cassation/alpaca_ccass_motivations_sommaires_titres` | apache-2.0 | human (Cour de cassation documentation service) | Cour de cassation (SDER), sommaires et titrages, source Judilibre (Licence Ouverte), jeu publié en Apache-2.0. |
| `coedit` | 1 000 | `grammarly/coedit` | apache-2.0 | annotations humaines (jeux d'édition existants, fiche : expert-generated) | — |
| `emails_fr_en` | 1 200 | `sinabis-group/sinabis-100k-synthetic-emails` | cc-by-4.0 | Qwen3.6-35B-A3B et DeepSeek V4 (poids ouverts, fiche) | sinabis-group, sinabis-100k-synthetic-emails (CC BY 4.0) |
| `euromultisynth_fr` | 8 898 | `openeurollm/EuroMultiSynth-Instruct` | apache-2.0 | google/gemma-4-31B-it (judge Qwen3.6-27B, scores only) | OpenEuroLLM, EuroMultiSynth-Instruct (Apache-2.0); text generated with Gemma 4 (google/gemma-4-31B-it, Apache-2.0). |
| `fineweb2_hq_qa_fr` | 3 612 | `epfml/FineWeb2-HQ-QA` | odc-by | Qwen/Qwen3-30B-A3B (Apache-2.0) | EPFL MLO, FineWeb2-HQ-QA (ODC-By; FineWeb2 terms and CommonCrawl terms of use apply). |
| `grounded_qa` | 1 245 | `LiquidAI/grounded-qa` | apache-2.0 | non nommé dans la fiche (**à vérifier**) | — |
| `hermes_agent_traces_glm` | 300 | `lambda/hermes-agent-reasoning-traces (glm-5.1)` | apache-2.0 | ZhipuAI GLM-5.1 (fiche) | — |
| `hermes_agent_traces_kimi` | 600 | `lambda/hermes-agent-reasoning-traces (kimi)` | apache-2.0 | Moonshot AI Kimi-K2.5 (fiche) | — |
| `jupyter_agent` | 1 100 | `jupyter-agent/jupyter-agent-dataset` | apache-2.0 | Qwen3-Coder-480B-A35B-Instruct, Qwen3-32B | Hugging Face, jupyter-agent-dataset (Apache-2.0); Kaggle notebooks not redistributed. |
| `multilingual_thinking` | 346 | `HuggingFaceH4/Multilingual-Thinking` | apache-2.0 | SmolTalk2 systemchats (Qwen3-32B), traces traduites par un modèle non nommé dans la fiche (**à vérifier**) | — |
| `nemotron_agentic_v1` | 4 000 | `nvidia/Nemotron-Agentic-v1` | cc-by-4.0 | Qwen3-235B-A22B-Thinking/Instruct-2507, Qwen3-32B, gpt-oss-120b | NVIDIA (CC BY 4.0), Nemotron-Agentic-v1 (glaive-function-calling-v2 seeds Apache-2.0). |
| `nemotron_fr` | 800 | `nvidia/Nemotron-Post-Training-Dataset-v2 (multilingual_fr)` | cc-by-4.0 | DeepSeek-R1-0528, Qwen2.5-14B-Instruct, Qwen3-30B-A3B (fiche) | NVIDIA, Nemotron-Post-Training-Dataset-v2 (CC BY 4.0) |
| `nemotron_if_chat` | 2 600 | `nvidia/Nemotron-Instruction-Following-Chat-v1` | cc-by-4.0 | gpt-oss-120b, Qwen3-235B-A22B-Thinking/Instruct-2507 | NVIDIA (CC BY 4.0), Nemotron-Instruction-Following-Chat-v1 (chat subset ODC-BY-1.0, structured outputs CC BY 4.0). |
| `nemotron_math_v2` | 4 000 | `nvidia/Nemotron-Math-v2` | cc-by-4.0 | gpt-oss-120b (Apache-2.0) | NVIDIA (CC BY 4.0), Nemotron-Math-v2 (AoPS subset). |
| `nemotron_multilingual_fr` | 3 471 | `nvidia/Nemotron-SFT-Multilingual-v1` | cc-by-4.0 | Qwen2.5-14B-Instruct / Qwen3-4B-Thinking-2507 (translation); seeds from open teachers | NVIDIA (CC BY 4.0), Nemotron-SFT-Multilingual-v1; translated with Qwen2.5-14B-Instruct. |
| `nemotron_pt_v1_tool` | 2 500 | `nvidia/Nemotron-Post-Training-Dataset-v1` | cc-by-4.0 | Qwen3-235B-A22B (DeepSeek-R1-0528 in other splits) | NVIDIA (CC BY 4.0), Nemotron-Post-Training-Dataset-v1 (tool_calling split). |
| `nemotron_safety` | 2 000 | `nvidia/Nemotron-SFT-Safety-v1` | cc-by-4.0 | NVIDIA regenerated responses (open models; generator to confirm in the Nemotron 3 report) (**à vérifier**) | NVIDIA (CC BY 4.0), Nemotron-SFT-Safety-v1 (prompts from Aegis 2.0, Gretel safety v1, JailbreakV/RedTeam-2K). |
| `oasst2` | 1 500 | `OpenAssistant/oasst2` | apache-2.0 | human | LAION / OpenAssistant, oasst2 (Apache-2.0), human-written. |
| `openthoughts` | 1 150 | `open-thoughts/OpenThoughts3-1.2M` | apache-2.0 | QwQ-32B (fiche : « Annotations are done with QwQ-32B ») | — |
| `openthoughts_agent` | 1 600 | `open-thoughts/OpenThoughts-Agent-SFT-100K` | apache-2.0 | GLM-4.7 (MIT) | OpenThoughts, OpenThoughts-Agent-SFT-100K (Apache-2.0). |
| `s1_deepresearch` | 800 | `ScienceOne-AI/S1-DeepResearch-15k` | apache-2.0 | non nommé dans la fiche (**à vérifier**) | — |
| `slides_officesmith` | 819 | `adubrou/bird-m-sft (open/slides_officesmith.jsonl)` | apache-2.0 | Benitoow/OfficeSmith-PPTX-IR (Qwen3.5-397B, § 3.6) | — |
| `smoltalk2_aya_fr` | 416 | `HuggingFaceTB/smoltalk2` | apache-2.0 | Qwen/Qwen3-32B | Hugging Face, smoltalk2 (Apache-2.0); prompts from CohereLabs aya_dataset (Apache-2.0), answers Qwen3-32B. |
| `smoltalk2_fr` | 2 000 | `HuggingFaceTB/smoltalk2 (smoltalk_multilingual_8languages)` | apache-2.0 | Qwen3-32B (fiche) | — |
| `smoltalk2_table_think` | 1 000 | `HuggingFaceTB/smoltalk2` | apache-2.0 | Qwen/Qwen3-32B | Hugging Face, smoltalk2 (Apache-2.0); prompts from Table-GPT (MIT), answers Qwen3-32B. |
| `sqale2_text_to_sql` | 1 000 | `trl-lab/SQaLe-2-text-to-SQL-Queries` | mit | Qwen/Qwen3.5-9B, Qwen/Qwen3.6-35B-A3B | TRL lab, SQaLe-2 (MIT); schemas from SchemaPile (permissive subset). |
| `structured_extraction` | 1 021 | `LiquidAI/structured-extraction` | apache-2.0 | non nommé dans la fiche (**à vérifier**) | — |
| `swe_hero` | 700 | `nvidia/SWE-Hero-openhands-trajectories` | cc-by-4.0 | Qwen3-Coder-480B-A35B-Instruct | NVIDIA (CC BY 4.0), SWE-Hero-openhands-trajectories; repository code under its own licence. |
| `swe_rebench` | 700 | `nebius/SWE-rebench-openhands-trajectories` | cc-by-4.0 | Qwen3-Coder-480B-A35B-Instruct | Nebius, SWE-rebench-openhands-trajectories (CC BY 4.0). |
| `synsql` | 1 300 | `seeklhy/SynSQL-2.5M` | apache-2.0 | open-source LLMs (Qwen2.5 / Qwen2.5-Coder family per the paper) | OmniSQL authors, SynSQL-2.5M (Apache-2.0). Built with Qwen. |
| `synth_fr` | 300 | `PleIAs/SYNTH` | cc-by-4.0 | modèles ouverts permettant la réutilisation (fiche) ; graines Wikipédia CC BY-SA | PleIAs, SYNTH (CC BY 4.0) |
| `teacher_corp` | 8 787 | `adubrou/birds-sft-v2 (teacher/)` | apache-2.0 / mit (par professeur) | gpt-oss-120b, Qwen3.5-397B-A17B, Qwen3.8-27B (Apache-2.0), DeepSeek-V4.1-Flash (MIT) : poids ouverts | — |
| `teacher_think` | 4 931 | `adubrou/birds-sft-v2 (teacher/)` | apache-2.0 / mit (par professeur) | gpt-oss-120b, Qwen3.5-397B-A17B, Qwen3.8-27B (Apache-2.0), DeepSeek-V4.1-Flash (MIT) : poids ouverts | — |
| `toolcall_fr` | 333 | `CATIE-AQ/smoltalk2_smolagents_toolcalling_french` | apache-2.0 | smoltalk2 smolagents (Qwen3-32B), question et réponse traduites en français par CATIE-AQ | — |
| `toucan_kimi` | 1 400 | `Agent-Ark/Toucan-1.5M (Kimi-K2)` | apache-2.0 | Kimi-K2 (poids ouverts, fiche) | — |
| `toucan_oss` | 1 100 | `Agent-Ark/Toucan-1.5M (OSS)` | apache-2.0 | gpt-oss-120b (fiche) | — |
| `toucan_qwen3` | 1 200 | `Agent-Ark/Toucan-1.5M (Qwen3)` | apache-2.0 | Qwen3-32B (fiche) | — |
| `when2call` | 2 000 | `nvidia/When2Call (train_sft)` | cc-by-4.0 | pipeline synthétique NVIDIA publié (github.com/NVIDIA/When2Call) | NVIDIA, When2Call (CC BY 4.0) |
| `xlam_60k` | 1 000 | `Salesforce/xlam-function-calling-60k` | cc-by-4.0 | DeepSeek-V2-Chat, Mixtral-8x22B-Instruct | Salesforce, xLAM function-calling 60k (CC BY 4.0); cite APIGen (arXiv 2406.18518). |
| `xlam_irrelevance` | 500 | `MadeAgents/xlam-irrelevance-7.5k` | cc-by-4.0 | tiré de Salesforce/xlam-function-calling-60k (DeepSeek-V2-Chat, Mixtral-8x22B) ; réponse d'abstention écrite par gabarit | MadeAgents, xlam-irrelevance-7.5k (CC BY 4.0), d'après Salesforce xlam-function-calling-60k |

Licences des lignes du train : apache-2.0 79 645, cc-by-4.0 25 771, odc-by 3 612, mit 1 791.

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
- `ex:frenchqa` (5 476 lignes) : § 3.6 : CATIE-AQ/frenchQA mêle FQuAD (CC BY-NC-SA), newsquadfr et SQuAD traduit (CC BY-SA) ; l'origine des lignes n'est pas conservée, on ne peut pas les trier : retiré
- `ex:glaive_reasoning` (4 500 lignes) : § 3.6 : généré par DeepSeek-R1-Distill-Llama-70B (obligations de la licence Llama, mention « Llama » contraire à la marque), traces non vérifiées selon la fiche : retiré
- `ex:hermes_fc` (878 lignes) : § 3.6 : NousResearch/hermes-function-calling-v1, générateur non documenté : retiré
- `ex:hermes_fc_glaive` (2 021 lignes) : § 3.6 : NousResearch/hermes-function-calling-v1, générateur non documenté : retiré
- `ex:hermes_json_single` (1 219 lignes) : § 3.6 : NousResearch/hermes-function-calling-v1, générateur non documenté : retiré
- `ex:hermes_json_agentic` (1 176 lignes) : § 3.6 : NousResearch/hermes-function-calling-v1, générateur non documenté : retiré
- `ex:rag_glaive` (5 999 lignes) : § 3.6 : glaiveai/RAG-v1, générateur non documenté : retiré
- `ex:text_to_sql` (2 499 lignes) : § 3.6 : gretelai/synthetic_text_to_sql, modèles « Navigator » non documentés : remplacé par SynSQL
- `ex:table_gpt` (3 996 lignes) : § 3.6 : LipengCS/Table-GPT, une partie augmentée par GPT (part non vérifiée) : retiré
- `ex:smol_rewrite` (4 973 lignes) : § 3.6 : HuggingFaceTB/smoltalk sans tag de licence au niveau du dépôt, enseignants Qwen2.5-72B et Llama-3.1-405B ; aucun audit fait : ramené à 0
- `ex:smol_summarize` (4 894 lignes) : § 3.6 : HuggingFaceTB/smoltalk sans tag de licence au niveau du dépôt, enseignants Qwen2.5-72B et Llama-3.1-405B ; aucun audit fait : ramené à 0
- `ex:smol_smoltalk` (4 952 lignes) : § 3.6 : HuggingFaceTB/smol-smoltalk, Magpie-Ultra généré par Llama-3.1-405B (licence Llama) : ramené à 0
- `ex:bird_medium:emails` (2 985 lignes) : § 3.6 : adubrou/bird-medium-sft, provenance non écrite (pas de fiche) : bloqué
- `ex:bird_medium:finance` (2 343 lignes) : § 3.6 : adubrou/bird-medium-sft, provenance non écrite (pas de fiche) : bloqué
- `ex:bird_medium:tables` (480 lignes) : § 3.6 : adubrou/bird-medium-sft, provenance non écrite (pas de fiche) : bloqué
- `ex:bird_medium:slides` (415 lignes) : § 3.6 : adubrou/bird-medium-sft, provenance non écrite (pas de fiche) : bloqué ; la part OfficeSmith documentée reste (ex:slides_officesmith)
- `ex:bird_medium:reasoning` (1 159 lignes) : § 3.6 : adubrou/bird-medium-sft, provenance non écrite (pas de fiche) : bloqué
- `ex:bird_medium:chat` (3 789 lignes) : § 3.6 : adubrou/bird-medium-sft, provenance non écrite (pas de fiche) : bloqué
- `ex:bird_medium:identity` (0 lignes) : § 3.6 : adubrou/bird-medium-sft, provenance non écrite (pas de fiche) : bloqué

## Lacunes connues (à combler en phase B, avec génération)

- Tokens : 189,5 M pour une cible de 210,0 M ; les documents restent loin de leur cible (sources locales courtes ; Luciole_RAG, AgentPublic et les docx/pptx sinabis ne sont pas convertis), aucune citation [n] dans les documents français.
- Tranche longue : pas de long contexte documentaire, pas de traces natives longues, pas d'auto-distillation (il faut de l'inférence) ; la plupart des conversations longues le sont par leur catalogue d'outils.
- Couche Bird native : familles procédurales encore très gabaritées (decks à 4 diapositives, routeur dont la réponse reprend souvent l'indice du harnais) ; varier les gabarits et ajouter des indices faux à corriger demande de régénérer ces familles.
- Outils ouverts presque tous en anglais ; catalogue Bird déséquilibré (météo et change très présents, mémoire et wikipedia rares).
- Qualité du français de certaines sources ouvertes (FineWeb2-QA, aya, smoltalk2 aya) non jugée : le juge quality_v3 demande de l'inférence ; seuls des filtres mécaniques sont appliqués.
- Contamination : contrôlée contre les bancs présents localement ; persona et les suites finance / skills de bird-bench ne le sont pas. `mix_v2/eval.jsonl` et `data-v2/existing/eval.jsonl` ne sont plus des éval propres pour ce jeu (leurs lignes reviennent par data-v2/existing).
- En mode réflexion, le tour appris qui suit un résultat d'outil a souvent une trace vide (`corp:corporate_mail/chart/sheet`, garde-fous) : le modèle apprend à répondre sans réfléchir après un outil ; à confirmer contre le comportement du harnais (sinon retirer ces tours de la perte).

## Entraîner

Mémoire hôte : `jobs/bird_job.py` charge `train.jsonl` puis garde chaque exemple encodé en listes Python ; prévoir **10 à 12 Go de RAM** sur la machine d'entraînement. Le rang 64 et le taux 1e-4 sont à confirmer d'abord par un essai de 1 000 exemples (`--max-examples 1000`).

```bash
# 1. SFT LoRA, 1 époque ; le banc tourne à la fin et écrit out/bird-s-v2-sft/bench_sft.json
python jobs/bird_job.py train --data final_v2/sft --out out/bird-s-v2-sft --max-len 12288 --batch-tokens 16384 --grad-accum 4 --lora-r 64 --lora-alpha 64 --lr 0.0001 --warmup 0.03 --epochs 1 --bench /bench/bench.jsonl --tag sft
# 2. DPO sur l'adaptateur SFT retenu ; la porte (birds/gate.py) compare au banc SFT, code 3 si elle refuse
python jobs/bird_dpo.py --sft-adapter out/bird-s-v2-sft/adapter-best --data final_v2/dpo --out out/bird-s-v2-dpo --max-len 4096 --beta 0.1 --rpo-alpha 0.2 --lr 5e-06 --lora-r 16 --lora-alpha 32 --bench /bench/bench.jsonl --baseline out/bird-s-v2-sft/bench_sft.json
```

## Fichiers

| fichier | lignes | octets | SHA-256 |
|---|---:|---:|---|
| `sft/train.jsonl` | 110 819 | 649 056 565 | `9dfea13dc99b44e98dfdaee79cef354f9c0cee7561491d1c8729c2cb8a132d48` |
| `sft/eval.jsonl` | 2 277 | 13 562 280 | `051404d24aeb7a053b37a8ae860b574b464bf40939cb3190276bfe8c22eddbc1` |
| `sft/eval_templates.jsonl` | 1 426 | 11 093 110 | `edcadb85d5ffea74ec43e32bb3c79b443cd41933f15c27f4a8aa56802bf406d4` |
| `dpo/pairs_train.jsonl` | 2 719 | 25 026 779 | `61c0606e85f28a938aa1a6defbd456ae131a68befe4a33c3581533bc4b1df9b9` |
| `dpo/pairs_dev.jsonl` | 763 | 7 039 277 | `e3db0d1cbb6f712f1c1470b10cd95144f463c73e0e1cfbaae9794b96a24789ff` |
