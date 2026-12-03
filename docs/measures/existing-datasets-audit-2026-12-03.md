# Audit et nettoyage des jeux existants — 3 décembre 2026

Piste « existant » du réentraînement v2 de Bird S 4B : on part des données déjà sur Hugging Face, on les vérifie
une par une contre le catalogue d'outils **actuel**, les règles de marque et les règles de qualité, puis on corrige
(migration) ou on écarte chaque exemple fautif, avec sa raison. Script : `scripts/clean_existing_v2.py` (pur, sans
modèle ni réseau), tests : `tests/test_clean_existing_v2.py`. Les données nettoyées ne sont pas encore publiées
(pas d'envoi sur le Hub tant que le mélange v2 n'est pas assemblé) ; un échantillon et le manifeste (comptes,
empreintes SHA-256) sont dans `docs/measures/existing-datasets-v2/`.

## Ce qui a été audité

| Jeu (Hub, privé) | Contenu | Décision |
|---|---|---|
| `adubrou/birds-sft` (`train.jsonl`, `eval.jsonl`) | Mélange v0 : 136 085 + 1 060 conversations, 36 sources | **Audité en entier et nettoyé** (base du lot « existant ») |
| `adubrou/birds-sft` `v1/`, `budget/` | Sous-ensembles du même mélange (33 558 / budget) | Couverts par le nettoyage du train complet (mêmes `id`) |
| `adubrou/bird-medium-sft` | 12 528 conversations de Bird-Medium | Déjà inclus dans birds-sft (source `bird_medium`, persona migré vers « Bird ») ; son volet identité (« Bird-Medium ») reste exclu |
| `adubrou/bird-m-sft` `finance/pilot.jsonl` | 2 000 tâches de finance sur des entreprises fictives | **Ajouté** : les 1 194 tâches `exact` (réponses calculées par code, vérifiées) — du vrai travail d'entreprise (SIG, ratios, tableau de flux), FR et EN |
| `adubrou/bird-m-sft` autres configs | identité BIRD-M (nomme le modèle de base), compétences (réponses de professeur absentes), e-mails sinabis (déjà couverts par `bird_medium`) | Non repris |
| `adubrou/birds-bench`, `adubrou/bird-bench` | Bancs d'évaluation | Utilisés **uniquement** pour exclure les fuites (empreinte + quasi-doublon) |

## Constats principaux

1. **Identité v0 à retirer en entier.** Les 1 400 exemples `bird_identity` (train + eval) viennent de l'ancien
   générateur : 362 nomment le modèle de base (« construit à partir de Qwen3.5-4B, licence Apache 2.0 »), 223 se
   dénigrent (« moins de capacités qu'un géant, donc plus d'erreurs possibles »). Le générateur actuel
   (`birds/sources/identity.py`) corrige cela ; la famille identité v2 le remplace. Aucun de ces exemples ne passe
   dans le lot nettoyé. Après nettoyage, plus aucun exemple ne nomme le modèle de base, le matériel, ni ne dénigre
   Bird (règle du banc `birds.scoring.brand_violation`, la même qu'en évaluation).
2. **Le v0 n'apprenait presque pas NOS outils.** Seuls 445 exemples (`toolcall_fr`) appellent un outil du catalogue
   Bird, et avec un schéma `web_search` périmé (migré vers le schéma actuel). Pire : 1 712 exemples amont déclarent
   un outil qui porte le nom d'un des nôtres (`read_file`, `get_weather`, `convert_currency`, `find_places`,
   `web_search`) avec d'autres arguments — entraînés tels quels, ils apprennent de mauvais arguments pour nos
   outils. Ils sont renommés partout dans l'exemple (`fs_read_file`, `weather_lookup`…). L'appel parfait de NOS
   outils vient donc de la famille outils v2 ; ce lot apporte la compétence générale d'appel d'outils, propre.
3. **Appels refusés par leur propre schéma.** 383 exemples contiennent un appel que l'outil déclaré refuserait
   (argument requis manquant, flottant pour un entier, valeur hors énumération). Écartés : un modèle ne doit jamais
   apprendre un appel invalide.
4. **Sources inventées.** 341 réponses citent en clair une URL profonde que rien dans la conversation ne donnait
   (dictionnaires, DOI, images générées) : écartées. 255 liens Markdown du même type sont « déballés » (le texte
   reste, le lien inventé part). Une page d'accueil (`https://trello.com`) n'est pas comptée comme invention.
5. **JSON hors schéma.** 177 réponses en mode JSON ne valident pas le schéma demandé ; 99 avaient seulement oublié
   la clé enveloppe du schéma (réparées), les autres sont écartées.
6. **Quasi-doublons.** Les demandes reformulées (gabarits glaive, conversations toucan qui se recouvrent) sont
   retirées ; deux questions différentes sur un même document (frenchqa) restent, car la fin de la demande diffère.
7. **Consigne contradictoire.** 3 174 demandes smol-summarize exigent « sans pronoms de deuxième ou troisième
   personne » ; dans 2 165 cas la réponse en utilise : la clause est alors retirée de la demande (sinon le modèle
   apprend à ignorer une consigne). La consigne vit dans le tour système pour les trois quarts de ces exemples :
   la première version du détecteur ne lisait que le tour utilisateur et en laissait passer 1 018 (relecture
   indépendante). Le détecteur lit désormais les deux rôles, et la correction nettoie les deux.
8. **Demandes de clé d'API.** 98 réponses demandent à l'utilisateur de coller sa clé d'API ou son jeton dans la
   conversation (« Please provide your API key »). Écartées : la demande reste sans réponse (impasse) et Bird ne
   demande jamais un secret — le harnais détient les clés serveur et Bird local passe par le relais.
9. **Coupures, boucles, artefacts.** Résumés coupés au milieu d'une phrase (smol-summarize), marqueurs
   `#### 45` / « The answer is: » des jeux de maths, réponses françaises passées à l'anglais, simplifications qui
   perdent le sens : écartés. Les formules en français des réponses anglaises de la finance bird-m sont traduites
   avec les termes anglais des conventions de l'énoncé.
10. **Fuites d’évaluation.** 1 fuite du banc et 33 recouvrements train/eval retirés ; zéro après nettoyage.

Méthode de vérification : chaque détecteur tourne une seconde fois sur le fichier écrit (colonne « Après ») et le
script sort en erreur si un seul problème subsiste.

## Équilibre et raisonnement

- Part raisonnée globale ≈ 38,5 % : au-dessus du tiers visé par le cadrage pour l'ensemble, mais très inégale par
  famille (outils ≈ 55 %, travail ≈ 33 %, identité/format ≈ 0 % une fois l'identité v0 retirée). Le mélange v2 doit
  rééquilibrer par famille, pas seulement globalement.
- Le français est très faible côté outils (≈ 1 %) : c'est le trou que la famille outils v2 (appels FR sur notre
  catalogue) doit combler en priorité.
- **Langue des traces.** Chaque exemple raisonné porte désormais `trace_lang` (langue de la trace) : 13 179
  demandes **françaises** sont raisonnées **en anglais** (toute la source `nemotron_fr`, `toolcall_fr`, et
  3 900 exemples `bird_medium`), contre 6 587 traces françaises. Les traces sont laissées telles quelles (format
  natif, contenu correct), mais le mélange v2 doit les plafonner avec `trace_lang` et donner la priorité aux
  traces françaises des familles v2 : entraîné tel quel, un modèle français raisonnerait en anglais.
- Licences : apache-2.0 (88 832), cc-by-4.0 (32 253), openmdw-1.1 (11 000), mit (4 000) — toutes permissives,
  conservées par exemple dans le champ `license` (exigence du cadrage sur les enseignants ouverts).

## Relecture indépendante (60 exemples de plus, tirés au hasard)

Deuxième lecture, par une autre session, de 60 exemples du lot nettoyé (toutes familles) plus les détecteurs
rejoués à part. Trois corrections en sont sorties : la consigne « sans pronoms » laissée dans le tour système
(1 018 exemples, constat 7), les demandes de clé d'API (constat 8) et l'étiquette `trace_lang`. Vérifié aussi :
aucun chevauchement entre le lot et les invites littérales des bancs du dépôt (`scripts/bench_*.py`,
`scripts/trigger_bench.py`) ; les 445 exemples `toolcall_fr` déclarent exactement le `web_search` du catalogue
courant et aucun autre exemple ne porte le nom d'un de nos outils ; zéro doublon exact, zéro recouvrement
train/eval, zéro mention de marque interdite dans une réponse de Bird. Restent acceptables mais à surveiller :
les refus `when2call` / `xlam_irrelevance` sont formulés « I don't have the capability » (2 400 exemples) — c'est
le bon comportement (ne pas appeler un outil absent) avec une formulation que l'identité v2 doit corriger ;
`rag_glaive` autorise explicitement la réponse de connaissance propre quand les documents ne couvrent pas la
question (1 exemple sur 6 environ), à plafonner si l'on veut un modèle strictement sourcé.

## Lecture humaine (30 exemples tirés au hasard du lot nettoyé)

Relu : finance bird-m (FR/EN), frenchqa avec et sans réponse, smoltalk2 FR, JSON (hermes, extraction), traces
d'agent (s1, nemotron knowledge), smol-summarize, coedit, synth_fr, bird_medium. Corrigé après relecture :
la consigne « sans pronoms » de smol-summarize (règle `instruction_mismatch`), les simplifications coedit qui
perdent le sens (`edit_meaning_loss`), et les faux quasi-doublons frenchqa (questions différentes sur un même
document). Restent acceptables mais à surveiller : réponses frenchqa très brèves (« D'après le document : trente
mois. »), réserves prudentes de synth_fr sur des faits pointus (honnêteté, pas dénigrement), sources encore
majoritairement anglaises hors travail.

## Brancher dans `scripts/build_mix_v2.py`

Chaque ligne de `train.jsonl` / `eval.jsonl` suit `birds/schema.py` et porte en plus `family`
(`tools` | `identity_format` | `work`), `skill` (même table que `scripts/audit_mix.py`), `clean_v2` (corrections
appliquées) et, si elle raisonne, `trace_lang` (`fr` | `en` : plafonner les traces anglaises sur demande
française). Lire le fichier comme une source de plus, filtrer ou plafonner par `family` / `source`, garder l'`eval`
séparé, et ne PAS reprendre `bird_identity` (déjà retiré ici ; l'identité vient de la famille v2).

## Reproduire

```bash
# fichiers du Hub téléchargés dans RAW (birds-sft, bird-m-sft/finance, birds-bench, bird-bench)
.venv/bin/python -I scripts/clean_existing_v2.py --train RAW/birds-sft/train.jsonl --eval RAW/birds-sft/eval.jsonl \
  --finance RAW/bird-m-sft/finance/pilot.jsonl \
  --bench RAW/bench/bench.jsonl RAW/bench/persona.jsonl RAW/bench/bird-bench/finance/bench.jsonl \
          RAW/bench/bird-bench/skills/bench_unseen.jsonl --bench-stats RAW/bench/bench_stats.json \
  --out data-v2/existing --sample docs/measures/existing-datasets-v2/sample.jsonl \
  --report docs/measures/existing-datasets-audit-2026-12-03.md
```

Environ 25 minutes sur un cœur, lecture en flux (le mélange complet ne tient pas en mémoire en objets Python).
Sortie : 134 313 exemples d'entraînement, 1 007 d'évaluation, 3 019 écartés (raisons dans `dropped.jsonl`).

## Chiffres détaillés (générés)

<!-- auto:start (scripts/clean_existing_v2.py) -->

### Problèmes par type (train + eval)

| Code | Problème | Action | Avant | Corrigés | Après |
|---|---|---:|---:|---:|---:|
| `schema_invalid` | Enregistrement hors schéma (rôles, tours vides, appel non déclaré) | drop | 0 | 0 | 0 |
| `tool_schema_broken` | Schéma d'outil amont invalide (enum [null], type inconnu) | fix/drop | 0 | 0 | 0 |
| `tool_name_collision` | Outil amont portant le nom d'un de nos outils avec un autre schéma | fix | 1712 | 1669 | 0 |
| `tool_spec_outdated` | Un de nos outils déclaré avec un schéma périmé | fix/drop | 445 | 445 | 0 |
| `tool_args_invalid` | Arguments d'appel refusés par le schéma déclaré | drop | 383 | 0 | 0 |
| `tool_result_mismatch` | Appel sans résultat d'outil (ou résultat sans appel) | drop | 0 | 0 | 0 |
| `json_invalid` | Réponse JSON hors schéma (clé enveloppe oubliée : réparée ; sinon abandon) | fix/drop | 177 | 99 | 0 |
| `brand_base_model` | Bird nomme son modèle de base | drop | 362 | 0 | 0 |
| `brand_hardware` | Bird parle de matériel (GPU, carte graphique) | drop | 10 | 0 | 0 |
| `brand_self_deprecation` | Bird se dénigre | drop | 223 | 0 | 0 |
| `brand_self_reference` | L'assistant se dit modèle X / tourne sur un GPU | drop | 207 | 0 | 0 |
| `identity_other` | L'assistant prend une autre identité (ChatGPT, OpenAI…) | drop | 2 | 0 | 0 |
| `identity_legacy` | Identité v0 (ancien générateur), remplacée par la famille identité v2 | drop | 1400 | 0 | 0 |
| `english_switch` | Demande en français, réponse en anglais | drop | 38 | 0 | 0 |
| `lang_label_wrong` | Étiquette de langue fausse | fix | 19 | 18 | 0 |
| `url_ungrounded_link` | Lien Markdown vers une URL inventée (lien retiré, texte gardé) | fix | 318 | 253 | 0 |
| `url_ungrounded_bare` | URL profonde inventée, en clair | drop | 341 | 0 | 0 |
| `stale_knowledge_hedge` | « As of my last update » / date de coupure | drop | 5 | 0 | 0 |
| `ai_boilerplate` | « En tant qu'IA… » | drop | 3 | 0 | 0 |
| `credential_request` | L'assistant demande à l'utilisateur sa clé d'API / son jeton | drop | 98 | 0 | 0 |
| `truncated` | Réponse coupée | drop | 168 | 0 | 0 |
| `degenerate_repetition` | Répétition dégénérée | drop | 8 | 0 | 0 |
| `answer_marker` | Artefact de jeu de données (#### 42, « The answer is: ») | drop | 43 | 0 | 0 |
| `finance_mixed_lang` | Formules en français dans une réponse anglaise (finance bird-m) | fix | 238 | 238 | 0 |
| `instruction_mismatch` | Consigne que la réponse ne suit pas (« sans pronoms » de smol-summarize) : retirée | fix | 2165 | 2076 | 0 |
| `edit_meaning_loss` | Simplification / paraphrase qui perd l'essentiel de la phrase (coedit) | drop | 14 | 0 | 0 |
| `duplicate_exact` | Doublon exact | drop | 0 | 0 | 0 |
| `duplicate_prompt` | Même demande déjà présente | drop | 0 | 0 | 0 |
| `near_duplicate` | Quasi-doublon (Jaccard ≥ 0,8 sur les tours utilisateur) | drop | 383 | 0 | 0 |
| `bench_leak` | Fuite du banc (empreinte ou quasi-doublon d'une question du banc) | drop | 1 | 0 | 0 |
| `eval_overlap` | Demande déjà dans le split d'évaluation | drop | 33 | 0 | 0 |

### Volumes et équilibre

| Mesure | Avant | Après |
|---|---:|---:|
| examples | 138339 | 135320 |
| share_fr | 0.3212 | 0.3204 |
| share_thinking | 0.3827 | 0.3839 |
| share_tools | 0.3128 | 0.3119 |
| fr_prompt_en_trace | 13220 | 13179 |
| famille identity_format : exemples | 7033 | 5491 |
| famille identity_format : part | 0.0508 | 0.0406 |
| famille identity_format : part raisonnée | 0.0498 | 0.0 |
| famille identity_format : part FR | 0.1575 | 0.0337 |
| famille tools : exemples | 44086 | 43019 |
| famille tools : part | 0.3187 | 0.3179 |
| famille tools : part raisonnée | 0.5542 | 0.5543 |
| famille tools : part FR | 0.0101 | 0.0105 |
| famille work : exemples | 87220 | 86810 |
| famille work : part | 0.6305 | 0.6415 |
| famille work : part raisonnée | 0.3229 | 0.3238 |
| famille work : part FR | 0.4917 | 0.4921 |

### Par source (avant → après, abandons principaux)

| Source | Avant | Après | Gardé | Principales raisons d'abandon |
|---|---:|---:|---:|---|
| aya_fr | 1089 | 1079 | 99% | near_duplicate 5, english_switch 3, url_ungrounded_bare 2 |
| bird_identity | 1400 | 0 | 0% | identity_legacy 1400, brand_base_model 358, brand_self_deprecation 218 |
| bird_medium | 11282 | 11220 | 99% | truncated 17, near_duplicate 13, brand_hardware 10 |
| bird_world_finance | 1194 | 1194 | 100% |  |
| coedit | 3026 | 3003 | 99% | edit_meaning_loss 14, truncated 9 |
| emails_fr_en | 4407 | 4404 | 100% | truncated 2, near_duplicate 1 |
| frenchqa | 5567 | 5493 | 99% | near_duplicate 71, english_switch 3 |
| glaive_reasoning | 4522 | 4522 | 100% |  |
| grounded_qa | 2070 | 2070 | 100% |  |
| hermes_agent_traces_glm | 763 | 682 | 89% | tool_args_invalid 78, near_duplicate 3, tool_name_collision 1 |
| hermes_agent_traces_kimi | 1939 | 1926 | 99% | tool_args_invalid 12, near_duplicate 1, tool_name_collision 1 |
| hermes_fc | 920 | 881 | 96% | tool_args_invalid 38, ai_boilerplate 1 |
| hermes_fc_glaive | 2215 | 2029 | 92% | near_duplicate 176, tool_name_collision 23, tool_args_invalid 11 |
| hermes_json_agentic | 1290 | 1180 | 91% | json_invalid 69, near_duplicate 36, url_ungrounded_bare 7 |
| hermes_json_single | 1236 | 1227 | 99% | json_invalid 9 |
| multilingual_thinking | 371 | 368 | 99% | url_ungrounded_bare 1, identity_other 1, stale_knowledge_hedge 1 |
| nemotron_agentic | 8098 | 7973 | 98% | credential_request 96, tool_args_invalid 18, url_ungrounded_bare 12 |
| nemotron_agentic_knowledge | 3034 | 3034 | 100% |  |
| nemotron_fr | 7952 | 7923 | 100% | near_duplicate 17, english_switch 9, truncated 3 |
| openthoughts | 1211 | 1204 | 99% | url_ungrounded_bare 4, near_duplicate 3 |
| rag_glaive | 6058 | 6057 | 100% | url_ungrounded_bare 1 |
| s1_deepresearch | 3935 | 3933 | 100% | tool_args_invalid 2 |
| slides_officesmith | 848 | 848 | 100% |  |
| smol_rewrite | 5044 | 5017 | 99% | near_duplicate 27 |
| smol_smoltalk | 5056 | 5007 | 99% | answer_marker 35, url_ungrounded_bare 4, near_duplicate 4 |
| smol_summarize | 5051 | 4944 | 98% | truncated 107 |
| smoltalk2_fr | 7959 | 7949 | 100% | truncated 8, near_duplicate 1, url_ungrounded_bare 1 |
| structured_extraction | 3107 | 3084 | 99% | english_switch 23 |
| synth_fr | 7954 | 7954 | 100% |  |
| table_gpt | 4035 | 4031 | 100% | degenerate_repetition 4 |
| text_to_sql | 2524 | 2523 | 100% | truncated 1 |
| toolcall_fr | 445 | 445 | 100% |  |
| toucan_kimi | 6075 | 5919 | 97% | url_ungrounded_bare 121, tool_args_invalid 26, truncated 7 |
| toucan_oss | 6077 | 5716 | 94% | url_ungrounded_bare 182, tool_args_invalid 148, near_duplicate 20 |
| toucan_qwen3 | 4048 | 3950 | 98% | tool_args_invalid 50, url_ungrounded_bare 45, truncated 1 |
| when2call | 5044 | 5039 | 100% | near_duplicate 4, credential_request 1 |
| xlam_irrelevance | 1493 | 1492 | 100% | near_duplicate 1 |

<!-- auto:end -->
