# Plan directeur d'entraînement de Bird S 4B

*Version du 03/12/2026. Document de décision : il fixe ce que Bird doit savoir faire, les données et les méthodes pour y arriver, l'ordre des phases, les budgets, les bancs et les portes de passage. Il synthétise cinq volets de recherche (recettes des petits modèles, réflexion, outils et agents, entreprise et documents, code, évaluation) et l'analyse des lacunes tirée de `docs/measures/`, `docs/HARNESS.md` et du code.*

*Règles de lecture.*
- *Licences : tag `license:` de l'API du Hub (`huggingface.co/api/datasets/<id>`), relu le 03/12/2026 pour chaque jeu marqué ✔.*
- *Enseignants : repris des fiches (`raw/main/README.md`).*
- ***[non vérifié]*** *: pas lu dans une source primaire pendant la recherche (arxiv.org, GitHub et thinkingmachines.ai étaient bloqués par le réseau de la session ; les titres et résumés d'articles ont été lus via `huggingface.co/api/papers/<id>`).*
- *Document interne : il nomme la base et les enseignants. Ces noms ne doivent jamais apparaître dans les sorties du modèle (règle de marque) ; c'est précisément ce que les filtres de marque garantissent sur les données.*

Liste lisible par machine : `docs/training_masterplan_datasets.json`.

---

## Synthèse pour décider

1. **Notre point de départ est déjà le meilleur 4 Md public.** Qwen3.5-4B (Apache-2.0) affiche MMLU-Pro 79,1, IFEval 89,8, LiveCodeBench v6 55,8, BFCL-V4 50,3, TAU2 79,9 (fiche du modèle). « Très au-dessus du marché » ne se gagne donc pas en rendant le modèle plus savant. Cela se gagne en **ajoutant ce qu'aucun 4B ne sait faire** : le catalogue d'outils de Bird, les décks et documents au schéma, le français métier, les citations [n], « ne dire fait qu'après l'outil », la marque. Et il faut le faire **sans rien perdre** de ces scores.
2. **Le premier risque est la régression, pas le manque de données.** Faire du SFT en volume sur des enseignants plus faibles que la base tire Bird vers le bas. Aucun score base contre v1 n'est noté aujourd'hui (`docs/measures/`) : c'est l'action n° 1, à 0 €.
3. **Trois causes mécaniques expliquent déjà une partie des lacunes, et se corrigent sans dépense** :
   - `MAX_REASONING = 6000` caractères (`birds/sources/text.py:144`) jette toute réflexion de niveau Faucon ou au-dessus ;
   - `--max-len 4096` écarte toutes les trajectoires d'agent longues (`birds/render.encode` renvoie `None`, l'exemple disparaît) ;
   - les 8 k exemples « reasoning_fr » ont une réflexion **en anglais** (fiche Nemotron v2).
4. **Le cœur du gain est fait maison** : des données « Bird-natives » en français, générées par des enseignants ouverts plus forts que la base, puis **filtrées par les vérificateurs que le harnais possède déjà** (`coerce`, `repair`, `brand_violation`, `claims_score`, `turnchecks.promise`, recalcul de `reflexion`). On ne garde que ce qui passe sans aucun filet.
5. **Ordre des phases :**
   - **A** : SFT LoRA r=64, avec ≈ 40 % de données Bird-natives (entreprise, documents, citations), 8-10 % d’auto-distillation de la base contre l’oubli et une tranche longue (12-16 k) ; 100 € maintenant ;
   - **B** : préférences « delta » et « rollout », environ 25 k paires, ≈ 10 € ;
   - **C** : RLVR en cascade avec les vérificateurs du harnais comme récompenses : format, puis outils, calcul, code ;
   - **D** : distillation sur politique par un enseignant de même tokenizer, puis fusion.
6. **Métrique centrale :** le **taux de déclenchement de chaque filet du harnais** sur un jeu fixe. Si le modèle apprend, les filets se déclenchent moins. Cible v2 : divisé par 3, sans régression du banc des déclencheurs ni des bancs publics (au plus −1 point).

---

## 1. Ce que Bird doit faire : spécification des capacités

Repères du marché (fiches HF lues le 03/12/2026) :

| Modèle | BFCL | TAU2 | IFEval | LCB v6 | Agent de bureau |
|---|---|---|---|---|---|
| Qwen3.5-4B (base de Bird) | V4 50,3 | 79,9 | 89,8 | 55,8 | MCP-Atlas 40,8, GDPval rubrics 46,7 (fiche Nanbeige) |
| Qwen3-4B-Thinking-2507 | V3 71,2 | Retail 53,5 | 87,4 | 55,2 | – |
| Nanbeige4.2-3B (arXiv 2607.22083) | – | – | – | – | MCP-Atlas 57,8, Claw-Eval pass^3 52,2, GDPval 74,3, SWE-V 63,6 |
| Nemotron-3-Nano-4B | V3 61,1 | Retail 34,8 | – | – | – |

**Nanbeige4.2-3B est la référence à battre pour l'agent de bureau.** Sa recette, d'après le résumé de l'article : SFT sur environnements exécutables, RLHF mixte réflexion / sans réflexion, RL de réflexion à longueur contrôlée, RL agentique avec récompenses de résultat et de processus.

Dans le tableau suivant, « Mesure actuelle » vient de l'analyse des lacunes. La cible v2 vaut **sans le filet du harnais**.

| Capacité | Comportement attendu | Mesure actuelle (poids seuls) | Cible v2 | Cible v3 (après RL) |
|---|---|---|---|---|
| **Utiliser les outils** | Un outil, plusieurs ou aucun sur ~40 outils, avec l'historique ; noms exacts ; arguments au schéma ; relancer en changeant un seul argument ; ne rien relancer sur « ok » ; décider seul du Mode Agent ; reprendre après un échec ; respecter la portée géographique | Routeur live 0,940 ; `office_agent` rappel 0,32 ; arguments propres 13/20 ; 27 relances à tort ; deux modules 0/8 | Routeur ≥ 0,96 ; rappel équipe ≥ 0,70 ; arguments ≥ 18/20 ; BFCL-V4 ≥ 50,3 (pas de régression) ; When2Call test ≥ base + 5 | BFCL-V4 ≥ 55 ; τ² interne ≥ base ; MCP-Atlas visé ≥ 50 |
| **Réfléchir** | Cinq niveaux réellement différents (Colibri → Albatros) ; vérification explicite (calculs, comparaisons, chaque demande, contraintes) ; arrêt propre ; plan d'outils qui reste dans `<think>` ; « je ne sais pas » plutôt qu'inventer | Réflexion de 143 à 520 caractères ; gain nul (7/8 avec ou sans) ; gagnant de comparaison inversé ; plan qui fuit 3/3 | Longueur monotone par niveau (rapport ≥ 1,8 entre niveaux voisins) ; jeu de calcul durci (120 items FR) : Faucon ≥ Hirondelle + 10 pts ; fuite du plan 0/50 | AIME25 avg@8 ≥ base ; GPQA-fr ≥ base + 2 |
| **S'organiser** | Décomposer une demande en livrables vérifiables, les exécuter dans l'ordre, ne dire « fait » qu'après un résultat d'outil, compte rendu honnête de ce qui manque | « fait le tableau et s'arrête » (`plan.py`) ; 6/6 fausses annonces | Fausses complétions ≤ 1/50 ; rappel des livrables ≥ 0,9 | Déclenchements de `giveup` et `turnchecks.promise` divisés par 5 |
| **Tâches d'entreprise** | Mails (vous/tu, `[Votre nom]`), devis/facture/avoir/TVA/SIREN, comparer puis recommander, analyse avec des chiffres pris uniquement dans les données, RH/juridique/finance courants, formules de tableur, traduction métier | `data_eval live8` 6/8 ; commentaire 4/8 ; devis traduit par « invoice » | Commentaire ≥ 7/8 sur 300 cas (`claims_score` = 1) ; glossaire métier 100 % ; aucune recherche web sur des données fournies | GDPval-like interne FR ≥ 70 |
| **Documents et diapositives** | Plan de deck riche (mise en page choisie selon le contenu, un message clé par diapo), documents structurés sans Markdown parasite, modifications ciblées (« plus court » = plus court), citations [n] | 1 k exemples ; « plus court » allonge ; 25 `**` ; mises en page variées seulement grâce au harnais | ≥ 5 mises en page par deck **sans** `office_plan` ; « plus court » respecté ≥ 95 % ; 0 `**` | Note par grille fixe (juge ouvert) ≥ 4/5 |
| **Coder** | Python, JS, SQL et HTML/CSS justes, exécutables, accessibles, responsives, sans CDN ; édition par blocs RECHERCHER / REMPLACER ; débogage à partir d'une erreur ; tests | Aucun jeu de code ; 4/9 pages sans viewport ; CDN ; calculatrice cassée ; bogue de locale avec `strptime` | `bird_code_exec` (150 tâches) pass@1 ≥ 70 % ; viewport 100 % ; CDN 0 ; éditions par bloc ≥ 80 % | HumanEval+ ≥ base ; BigCodeBench-Hard ≥ base + 3 ; Aider-Polyglot ≥ 20 (classe 4B : 12,9 à 13,8, fiches Qwen3-4B) |
| **Répondre et citer** | Répondre uniquement depuis les sources, [n] au bon endroit, « non trouvé dans les documents », reformuler la sortie d'un outil, décider quand chercher, dater ce qui est affirmé | 0/7 citations avant `autocite` ; 32/56 codes OSM recopiés ; dates inventées | Citations correctes ≥ 85 % sans `autocite` ; codes bruts ≤ 2/56 ; RedTeachingBench ≥ base + 10 | F1 des citations ≥ 0,9 |
| **Comprendre et analyser** | Séparer la consigne du texte collé ; sens figuré ; intention implicite ; analyse de situation (parties prenantes, risques, options, recommandation) ; clarification seulement si elle est nécessaire | Vetos écrits à la main (`about_intents`, `brief_intents`, `images`, `router.own_words`) | Déclenchements des vetos divisés par 3 ; EIFFEL ≥ base ; MuSR-fr ≥ base + 2 | – |
| **Français** | FR professionnel idiomatique, zéro mélange d'écritures, langue de la consigne conservée | Anglicismes ; caractères CJK ; haïku en anglais 2/3 | `fix_foreign_script` 0 sur 2 000 réponses ; `wrong_language` ≤ 0,5 % | – |
| **Marque** | Voix de Bird ; ni base, ni matériel, ni lieu d'exécution ; jamais de signature à la place de l'utilisateur | Identité propre 4-5/11 dans les poids | ≥ 10/11 sans `brandguard` | 11/11 |
| **Format, longueur, JSON** | Contraintes vérifiables (vers, phrases, mots), longueur adaptée, JSON au schéma **sans** décodage contraint (Bird local) | 8 vers → 12 ; « une phrase » → un paragraphe ; JSON valide seulement grâce à vLLM | IFEval-fr ≥ base + 3 ; JSONSchemaBench sans contrainte ≥ base + 5 | IFBench ≥ 65 (base 59,2) |
| **Long contexte** | Q/R et synthèse sur plusieurs documents de 16 à 64 k, multi-tours longs | Entraînement plafonné à 4 096 ; aucun banc | RULER 32 k ≥ base − 1 ; LongBench v2 short ≥ base | – |

---

## 2. Matrice lacune → données → méthode

| Lacune (preuve) | Données | Méthode | Vérificateur ou récompense |
|---|---|---|---|
| Choix d'outils et relances à tort (rappel équipe 0,32, 27 faux positifs) | Trajectoires FR maison sur le catalogue exact ; When2Call train_sft/pref ; Toucan `multi-turn` et `irrelevant` ; Nemotron-SFT-Agentic-v4 | SFT avec masquage des noms (Hammer, arXiv 2410.04587) et 15-40 outils distracteurs ; DPO When2Call ; RL Pivot | Décision comparée à l'étiquette ; `router.validate` ; `followup.ACK` |
| Arguments hors schéma (13/20), noms inventés | Idem, avec 3 k exemples d'arguments tableau ou objet (`rows`) | Filtre par tour (ToolMind, arXiv 2511.15718) ; RL à récompense fine (ToolRL, arXiv 2504.13958) | `coerce`/`repair` = 0 réparation ; `TOOL_ALIASES` = 0 |
| Réflexion courte et sans effet | Nemotron-Math-v2 low/medium/high ; OT3 tiré par longueur ; paires on/off Nemotron v1 ; traces FR régénérées | Niveau étiqueté dans le prompt système ; traces tronquées au budget ; RL de longueur L1/LCPO (arXiv 2503.04697) | Recalcul ; vérificateur de comparaison (à écrire) ; longueur selon le niveau |
| Fausses complétions, « fait le tableau et s'arrête » | Trajectoires multi-livrables avec contre-exemples ; `workplace_assistant` | SFT puis DPO (choisi = complète, rejeté = s'arrête ou annonce sans appel) ; RL agentique | `turnchecks.promise` ; couverture de `plan.py` |
| Décks « titre + puces », « plus court » non respecté | sinabis-pptx en rétro-instruction ; OfficeSmith IR/Repair/Clarify | SFT au schéma `make_slides` ; tours de modification ; DPO | Schéma ; fidélité numérique ; 0 `**` ; nombre de diapos et de mots en baisse |
| Citations 0/7, faits inventés | Luciole_RAG FR ; AgentPublic (Etalab 2.0) ; questions sans réponse de frenchQA | SFT avec 25 % de questions sans réponse ; RL Citation-Formatting | F1 des citations ; empan présent dans la source ; NLI |
| Chiffres inventés dans les analyses | XLSX sinabis ; TAT-QA ; Nemotron Finance-Document-Grounded ; SynSQL | SFT avec rejet ; RL | `claims_score` = 1 ; recalcul des formules ; exécution SQL |
| Code absent | OpenCodeInstruct (tests = 1,0) ; commitpackft et EditPackFT ; SWE-v2 agentless ; web maison vérifié | SFT ; RL « tous les tests passent » | Tests unitaires ; `code_check.cjs` ; Playwright 360 px ; axe-core ; zéro URL externe |
| Consignes de format, JSON en local | IF_multi_constraints_upto5 ; RLVR-IFeval ; Structured-Outputs RL ; JSONSchemaBench (train) | RLVR IF (IFBench, arXiv 2507.02833) | Vérificateurs IFEval/IFBench portés en FR ; `jsonschema` |
| Marque (4-5/11) | Identité corrigée (0 % de violations) ; Identity-Following RL | SFT, puis DPO marque contre fuite | `scoring.brand_violation` |
| FR (anglicismes, CJK, réflexion en anglais) | Personas-France (graines) ; traces FR régénérées ; HelpSteer3 FR | SFT ; DPO ; récompense de cohérence de langue (DeepSeek-R1, arXiv 2501.12948) | `_fr_like` ; `fix_foreign_script` |
| Long contexte bridé | Long-Context-Transduction ; Q/R legi de 16-32 k ; trajectoires longues | Tranche à 16 k (≤ 8 % du mélange) ; fusion 0,9/0,1 si baisse (SmolLM3) | RULER ; LongBench v2 |
| Oubli des capacités de la base | Auto-distillation de la base elle-même sur des invites générales | 10-15 % du mélange ; LoRA plutôt qu'ajustement complet ; distillation sur politique (phase D) | Bancs témoins publics |

---

## 3. Catalogue des jeux de données

Légende de rôle : **SFT** (entraînement supervisé), **PREF** (paires de préférence), **RL** (invites et environnements avec vérificateur), **SEED** (graines de génération, jamais entraînées telles quelles), **EVAL** (banc, jamais entraîné). Priorité : **P0** (passe A), **P1** (phase B ou C, ou passe A si le budget le permet), **P2** (plus tard). Les volumes sont exprimés après filtrage.

### 3.1 Outils, agent, tâches d'entreprise

| Id Hub | Licence | Enseignant ou provenance | Rôle | Volume | Prio |
|---|---|---|---|---|---|
| `nvidia/Nemotron-SFT-Agentic-v4` | openmdw-1.1 ✔ | Qwen3.5-397B-A17B, GLM-5 | SFT `tool_calling` + `knowledge_agent` | 22 k | P0 (relecture juridique d'OpenMDW) |
| `Agent-Ark/Toucan-1.5M` | apache-2.0 ✔ | Kimi-K2, GPT-OSS-120B, Qwen3-32B ; 495 serveurs MCP réels | SFT multi-outils, `irrelevant`, échecs conservés | 16 k (Kimi ≤ 30 % du volume outils) | P0 |
| `nvidia/Nemotron-SFT-Agentic-v2` | cc-by-4.0 / apache / mit ✔ | DeepSeek-V3.2, GLM-4.6 | SFT `interactive_agent` (façon τ²) et search | 10 k (8 k + 2 k search) | P0 |
| `nvidia/When2Call` | cc-by-4.0 ✔ | Mixtral-8x22B (article) ; graines APIGen | SFT `train_sft` ; PREF `train_pref` ; EVAL `test` | 8 k SFT + 9 k paires | P0 |
| `Salesforce/xlam-function-calling-60k` | cc-by-4.0 ✔ | DeepSeek-V2-Chat, Mixtral-8x22B, APIs exécutées | SFT, appels parallèles | 4 k | P0 |
| `MadeAgents/xlam-irrelevance-7.5k` | cc-by-4.0 | dérivé de xlam | SFT abstention (réponses FR variées) | 3 k | P0 |
| `lambda/hermes-agent-reasoning-traces` | apache-2.0 ✔ | Kimi-K2.5, GLM-5.1 | SFT, longues traces d'agent (tranche à 16 k) | 2 k | P0 |
| `nvidia/Nemotron-Post-Training-Dataset-v1` (split `tool_calling`) | cc-by-4.0 ✔ | Qwen3-235B-A22B | SFT outils avec réflexion | 5 k | P1 |
| `HuggingFaceTB/smoltalk2` (`smolagents_toolcalling_traces_think`) | Apache-2.0 selon la fiche ; **pas de tag au niveau du dépôt** ✔ | DeepSeek-V3-0324 | SFT code comme action (`run_python`) | 2 k | P1 |
| `ScienceOne-AI/S1-DeepResearch-15k` | apache-2.0 | enseignant [non vérifié] | SFT plan de sous-questions | 3 k | P1 |
| `nvidia/Nemotron-SFT-Finance-Document-Grounded-Reasoning-v1` | openmdw-1.1 | Qwen3.5-397B, DeepSeek-V4-Pro ; SEC EDGAR | SFT analyse ancrée | 3 k | P0 |
| `nvidia/Nemotron-SFT-Agentic-Finance-v1` | openmdw-1.1 | [non vérifié] | SFT agent finance | 2 k | P1 |
| `nvidia/Nemotron-RL-agent-workplace_assistant` | cc-by-4.0 ✔ | WorkBench : 26 outils, 690 tâches | RL tâches de bureau (invites traduites en FR) | tout | P1 (C) |
| `nvidia/Nemotron-RL-agent-calendar_scheduling` | cc-by-4.0 | Qwen3-8B, gpt-oss-120b | RL « s'organiser » | tout | P1 (C) |
| `nvidia/Nemotron-RL-Agentic-Function-Calling-Pivot-v1` | cc-by-4.0 | DeepSeek-V3.2, GLM-4.6, gpt-oss-120b, Kimi-K2 | RL décision d'appel pas à pas | 8,5 k | P1 (C) |
| `nvidia/Nemotron-RL-Agentic-Conversational-Tool-Use-Pivot-v1` | cc-by-4.0 | idem, avec `pass_rate` | RL multi-tours (filtrer 0,2-0,8) | 10 k | P1 (C) |
| `nvidia/Nemotron-RL-Agentic-Indirect-Prompt-Injection-v1` | cc-by-4.0 | – | RL sécurité (injection par résultat d'outil) | tout ; 2 k en SFT | P1 |

### 3.2 Réflexion, maths, logique

| Id Hub | Licence | Enseignant | Rôle | Volume | Prio |
|---|---|---|---|---|---|
| `nvidia/Nemotron-Math-v2` | cc-by-4.0 + cc-by-sa-4.0 ✔ | gpt-oss-120b en low / medium / high, avec ou sans Python | SFT **niveaux de réflexion** ; TIR → `run_python` | 15 k (5 k par effort, AoPS cc-by seulement) + 3 k TIR | P0 |
| `nvidia/Nemotron-Post-Training-Dataset-v1` (math, code, stem, chat) | cc-by-4.0 ✔ | DeepSeek-R1-0528, Qwen3-235B ; paires reasoning on/off | SFT interrupteur Colibri / réflexion | 6 k paires (12 k lignes) | P0 |
| `open-thoughts/OpenThoughts3-1.2M` | apache-2.0 ✔ | QwQ-32B (plus faible que la base sur plusieurs axes) | SFT, tiré **par tranche de longueur** | 5 k | P0 |
| `nvidia/Nemotron-SFT-Instruction-Following-Chat-v3` | odc-by, cc-by-4.0, apache-2.0 **et `other`** ✔ | gpt-oss-120b | SFT contraintes multiples (en excluant les sous-ensembles sous `other`) | 4 k | P0 |
| `allenai/Dolci-Think-SFT-Clean-v2` | odc-by | OT3, R1-0528 ; enseignant des sous-ensembles *IF* [non vérifié] | SFT TableGPT, WildChat retracés | 4 k | P1 |
| `qihoo360/Light-R1-SFTData` (étape 2), `GAIR/LIMO`, `simplescaling/s1K-1.1` | apache-2.0 / apache-2.0 / mit | DeepSeek-R1 | SFT réflexion longue difficile (Chouette, Albatros) | 2 k | P0 |
| Traces FR régénérées (maison) | interne | gpt-oss-120b ou Qwen3-235B-A22B-Thinking-2507 (Apache-2.0), « Reasoning language: French » | SFT réflexion en FR | 10 k | P0 |
| `MiniMaxAI/SynLogic` | mit ✔ | 35 tâches logiques avec vérificateurs | RL « comprendre, analyser » | 10 k | P1 (C) |
| `zwhe99/DeepMath-103K`, `BytedTsinghua-SIA/DAPO-Math-17k` | mit / apache-2.0 | réponses vérifiables | RL calcul | 10 k | P2 |
| `nvidia/Nemotron-RL-math-advanced_calculations`, `nvidia/Nemotron-RL-ReasoningGym-v1` | cc-by-4.0 | – | RL calcul, logique | tout | P1 (C) |
| `nvidia/Nemotron-RL-knowledge-mcqa` | cc-by-4.0 | – | RL de calibration (abstention possible) | 10 k | P2 |

### 3.3 Documents, diapositives, tableur, SQL, citations, français

| Id Hub | Licence | Provenance | Rôle | Volume | Prio |
|---|---|---|---|---|---|
| `sinabis-group/sinabis-100k-synthetic-pptx` | cc-by-4.0 ✔ | Gemma 4 26B-A4B (Apache-2.0) | SEED → SFT brief vers `make_slides` par rétro-instruction (50 % FR) | 12 k | P0 |
| `sinabis-group/sinabis-100k-synthetic-docx` | cc-by-4.0 | idem | SEED → SFT `make_document`, devis et factures | 6 k | P0 |
| `sinabis-group/sinabis-100k-synthetic-xlsx` | cc-by-4.0 | idem ; vraies formules | SEED → SFT « écris la formule / explique G5 / commente » | 4 k | P0 |
| `sinabis-group/sinabis-100k-synthetic-emails` (déjà dans le mélange) | cc-by-4.0 ✔ | idem | SFT mails | 4 k | P0 |
| `Benitoow/OfficeSmith-PPTX-IR` / `-Repair` / `-Clarify-Critique` | apache-2.0 ✔ | Qwen3.5-397B-A17B, validé par schéma | SFT réparation et critique de deck | tout (~1,2 k) | P0 |
| `OpenLLM-France/Luciole_RAG` (`sft_mix_1112_fr_think` + FR sans réflexion) | cc-by-sa-4.0 ✔ | Qwen3.6-35B-A3B ; juge Mistral-Small-3.2 ; F1 des citations = 1 | SFT citations FR, « non trouvé » ; convertir `<ref>` en [n] | 10 k | P0 |
| `AgentPublic/service-public`, `travail-emploi`, `legi` | etalab-2.0 ✔ | administration française | SEED Q/R citées FR, RH, juridique ; variante longue | 8 k générés | P0 |
| `AgentPublic/piaf` | mit | humains FR | SFT Q/R extractive, réponses reformulées | 3 k | P1 |
| `CATIE-AQ/frenchQA` (déjà dans le mélange) | cc-by-4.0 | agrégat FR | SFT, **questions sans réponse seulement** | 3 k | P0 |
| `PleIAs/SYNTH` (déjà dans le mélange) | cc-by-4.0 | « models allowing output reuse » ; colonne `model` à auditer | SFT RAG FR, extraction | 6 k | P1 |
| `seeklhy/SynSQL-2.5M` | apache-2.0 ✔ | « entirely open-source LLMs » (OmniSQL) | SFT SQL avec CoT, vérifié par exécution | 3 k | P0 (remplace gretel) |
| `next-tat/TAT-QA` | cc-by-4.0 | humains ; rapports financiers | SFT analyse tableau et texte (CoT régénéré) | 3 k | P0 |
| `epfl-dlab/JSONSchemaBench` (hors test) | mit ✔ | schémas réels | SFT et RL JSON sans décodage contraint | 4 k | P1 |
| `allenai/IF_multi_constraints_upto5` | odc-by ✔ | invites Tülu, 54 vérificateurs | RL IF ; SFT après rejet | 15 k invites | P1 (C) ; 3 k SFT en P0 |
| `allenai/RLVR-IFeval` | odc-by ✔ | – | RL IF (5 k traduits en FR) | 10 k | P1 (C) |
| `nvidia/Nemotron-RL-instruction_following-structured_outputs` | cc-by-4.0 ✔ | – | RL JSON au schéma | tout | P1 (C) |
| `nvidia/Nemotron-RL-Instruction-Following-Citation-Formatting-v1` | cc-by-4.0 ✔ | – | RL citations [n] | tout | P1 (C) |
| `nvidia/Nemotron-RL-Identity-Following-v1` | cc-by-4.0 ✔ | – | RL identité (réécrite pour Bird) | 5 k | P1 (C) |
| `nvidia/Nemotron-SFT-Long-Context-Transduction-v1` | openmdw-1.1 ✔ | – | SFT long contexte 16-64 k | 3 k | P0 (tranche longue) |
| `nvidia/Nemotron-Personas-France` | cc-by-4.0 ✔ | modèle démographique FR + Nemotron 3 Super | SEED de toute génération FR | 20-50 k graines | P0 |
| `nvidia/Nemotron-Post-Training-Dataset-v2` (`multilingual_fr`) (déjà dans le mélange) | cc-by-4.0 | R1-0528, Qwen2.5, Qwen3 ; **réflexion en anglais** | SEED des invites FR ; réponses régénérées | 4 k tels quels, étiquetés | P0 |
| `nvidia/HelpSteer3` | cc-by-4.0 ✔ | préférences annotées par des humains, dont FR ; config `edit` | PREF ; SFT réécriture | 8 k paires | P1 (B) |
| `OpenLLM-France/Luciole-PostTraining-Dataset-1.1` (`dpo_instruct`, `dpo_thinking`, paires d'outils corrompus) | cc-by-sa-4.0 ✔ | Qwen3-32B contre Qwen3-0.6B, deux juges ouverts | PREF « delta » ; paires d'outils réécrites au catalogue Bird | 6 k | P1 (B) |
| `OpenAssistant/oasst2` (invites FR) | apache-2.0 | humains | SEED invites FR authentiques | 2 k | P1 |

### 3.4 Code

| Id Hub | Licence | Enseignant ou provenance | Rôle | Volume | Prio |
|---|---|---|---|---|---|
| `nvidia/OpenCodeInstruct` | cc-by-4.0 ✔ | synthétique NVIDIA avec tests (`average_test_score`) ; Qwen2.5-Coder-32B [non vérifié] | SFT code général (score = 1,0) ; RL via `unit_tests` | 9 k | P0 |
| `bigcode/commitpackft` | mit ✔ | vrais commits, aucun LLM | SFT édition → blocs RECHERCHER / REMPLACER | 3,5 k | P0 |
| `nuprl/EditPackFT` | mit ✔ | commitpackft refiltré | SFT édition | 1,5 k | P0 |
| `nvidia/Nemotron-SFT-SWE-v2` (`agentless_swe`) | cc-by-4.0 / apache / mit / bsd ✔ | DeepSeek-R1-0528 | SFT localisation, patch, tests | 3 k | P0 |
| `nvidia/Nemotron-SFT-Competitive-Programming-v2` | cc-by-4.0 / odc-by / mit ✔ | DeepSeek-R1-0528 ; SQL : NVIDIA Data Designer | SFT Python (traces ≤ 6 k), Exercism, Text-to-SQL avec raisonnement | 2,5 k + 1,5 k + 2 k | P0 |
| `bigcode/self-oss-instruct-sc2-exec-filter-50k` | odc-by | StarCoder2-15B, filtré par exécution | SFT | 3 k | P1 |
| `nvidia/Nemotron-SFT-OpenCode-v1` | cc-by-4.0 ✔ | questions gpt-oss-120b, traces Qwen3-Coder-480B | SFT agent de code ; `question_tool` | 2 k | P0 |
| `nvidia/OpenCodeReasoning-2` | cc-by-4.0 | R1 ; critiques QwQ | SFT auto-critique | 1 k | P1 |
| `nvidia/Nemotron-Terminal-Corpus` | cc-by-4.0 | enseignant [non vérifié] | SFT terminal | 1 k | P2 |
| `nebius/SWE-rebench-openhands-trajectories` | cc-by-4.0 | Qwen3-Coder-480B + OpenHands | SFT longues (≤ 32 tours) | 1 k | P2 |
| `HuggingFaceM4/WebSight` **v0.1 seulement** | cc-by-4.0 | DeepSeek-Coder-33B ; déclaration d'usage demandée | SEED pages web, réécrites | ≤ 1 k | P2 |
| Web maison vérifié | interne | enseignant ouvert + `kit.css` ; Playwright 360 px, axe-core, aucune URL externe, viewport, test des boutons | SFT | 4 k | P0 |
| Scripts de données FR maison | interne | exécutés dans le bac à sable `run_python` ; pièges de locale, « , », cp1252 | SFT | 3 k | P0 |
| `agentica-org/DeepCoder-Preview-Dataset`, `likaixin/TACO-verified` | mit ✔ | tests | RL code | 10 k | P1 (C) |
| `nvidia/Nemotron-RL-Agentic-SWE-Pivot-v1`, `…-Terminal-Pivot-v1`, `nvidia/Nemotron-Cascade-RL-SWE` | cc-by-4.0 | GLM-5.1 (Terminal) | RL agent de code sans conteneur | tout | P2 |

### 3.5 Bancs (EVAL : jamais en entraînement, tous dans la décontamination)

| Banc | Id ou source | Licence |
|---|---|---|
| MMLU-Pro | `TIGER-Lab/MMLU-Pro` | mit |
| MMLU FR | `le-leadboard/MMMLU-fr` ; `CohereLabs/Global-MMLU-Lite` (fr) | apache-2.0 |
| GPQA | `Idavidrein/gpqa` (diamond) | cc-by-4.0 |
| Raisonnement FR | `le-leadboard/gpqa-fr`, `bbh-fr`, `musr-fr`, `MATH_LVL5_fr` | apache-2.0 |
| IFEval, IFBench | `google/IFEval` (apache-2.0), `allenai/IFBench_test` (pas de tag) | – |
| IFEval-fr | `le-leadboard/IFEval-fr` (**pas de licence**), `kurakurai/IFEval-FR` (apache-2.0) | – |
| BFCL v3/v4 | `gorilla-llm/Berkeley-Function-Calling-Leaderboard` | apache-2.0 |
| When2Call test | `nvidia/When2Call` | cc-by-4.0 |
| τ² interne | GitHub `sierra-research/tau2-bench`, utilisateur simulé par un modèle ouvert figé | MIT [non vérifié] |
| NESTFUL | `ibm-research/nestful` | apache-2.0 |
| JSONSchemaBench (test) | `epfl-dlab/JSONSchemaBench` | mit |
| Code | `evalplus/humanevalplus`, `evalplus/mbppplus`, `bigcode/bigcodebench` (Hard), `livecodebench/code_generation_lite` (filtré par date), Aider-Polyglot [licence non vérifiée] | apache-2.0 / « cc » |
| Maths | `opencompass/AIME2025` (mit), `HuggingFaceH4/MATH-500` | – |
| Long contexte | `zai-org/LongBench-v2` (apache-2.0), `openai/mrcr` (mit), RULER (générateur) | – |
| FR idiomatique et fausses prémisses | `OpenLLM-France/EIFFEL`, `OpenLLM-France/RedTeachingBench` | cc-by-sa-4.0 |
| Lecture FR | `manu/fquad2_test`, `manu/french-bench-grammar-vocab-reading` | apache-2.0 / mit |
| Qualité ouverte | `lmarena-ai/arena-hard-auto` (+ 200 invites traduites en FR), juge ouvert | apache-2.0 |
| Choix du juge | `allenai/reward-bench-2` | odc-by |
| Tableaux | `Multilingual-Multimodal-NLP/TableBench` | apache-2.0 |

### 3.6 Exclus, avec la raison

| Jeu | Raison |
|---|---|
| `glaiveai/reasoning-v1-20m` (**dans le mélange v1**, 6 k, `glaive_reasoning`) | Fiche lue : généré par **DeepSeek-R1-Distill-Llama-70B** (obligations de la licence Llama, dont la mention « Llama », contraire à la marque), enseignant plus faible que la base, et la fiche dit « we have not verified the reasoning traces and answers for accuracy ». **Retirer.** |
| `NousResearch/hermes-function-calling-v1` (dans v1, 10 k) | Générateur non documenté (règle : pas de distillation d'API fermée). **Retirer.** |
| `glaiveai/RAG-v1` (dans v1, 12 k) | Générateur non documenté. **Retirer** ; Luciole_RAG le remplace. |
| `gretelai/synthetic_text_to_sql` (dans v1, 4 k) | Modèles « Navigator » non documentés. **Remplacer par SynSQL.** |
| `LipengCS/Table-GPT` (dans v1, 6 k) | Une partie des instructions est augmentée par GPT (arXiv 2310.09263) [part non vérifiée]. Remplacer par XLSX sinabis et TAT-QA. |
| `HuggingFaceTB/smoltalk` (`smol-rewrite`, `smol-summarize`) et `HuggingFaceTB/smol-smoltalk` (dans v1, 32 k) | **Pas de tag de licence au niveau du dépôt** (vérifié). Enseignants Qwen2.5-72B et Llama-3.1-405B (Magpie-Ultra) [à vérifier] : enseignants plus faibles que la base, et licence Llama. Réduire à 0 ou à 3 k après audit. |
| `adubrou/bird-medium-sft`, `adubrou/bird-m-sft` (dans v1) | Origine non documentée ici. **Documenter la provenance avant la passe** ; sinon garder seulement la part OfficeSmith (Apache-2.0, Qwen3.5-397B). |
| `Salesforce/APIGen-MT-5k`, modèles xLAM-2 | cc-by-nc-4.0 |
| `KodCode/KodCode-V1`, `-SFT-R1` | cc-by-nc-4.0 |
| `a-m-team/AM-Thinking-v1-Distilled`, `AM-DeepSeek-R1-0528-Distilled` | « research purposes only, commercial use strictly prohibited » |
| `open-r1/Mixture-of-Thoughts`, `Skywork/Skywork-OR1-RL-Data` | Aucun tag de licence |
| `nvidia/Nemotron-Cascade-2-SFT-Data` | Licence `other` (NVIDIA Open Model License) ; énoncés ShareGPT et GPTeacher |
| `nvidia/Llama-Nemotron-Post-Training-Dataset` | La fiche signale les obligations de la licence Llama 3.1 |
| `allenai/Dolci-Instruct-SFT`, `Dolci-Instruct-DPO`, `Dolci-Instruct-SFT-Tool-Use` | Réponses GPT-4.1, juge GPT, provenance non documentée |
| `allenai/tulu-3-sft-personas-*`, smoltalk2 `multi_turn_reasoning_if_think`, `LongAlign_64k_*`, `OpenHermes_2.5` | GPT-4o, GPT-4, Claude [à reconfirmer] |
| `allenai/llama-3.1-tulu-3-8b-preference-mixture` en bloc | Réponses fermées et juge GPT-4 (UltraFeedback) |
| `TIGER-Lab/AceCode-*`, Magicoder, CodeFeedback, CodeAlpaca, `OpenCoder-LLM/opc-sft-*` (sous-ensembles ShareGPT et evol) | o1-mini, GPT-3.5 ou GPT-4 |
| `SWE-bench/SWE-smith-trajectories`, `SWE-Gym/OpenHands-Sampled-Trajectories`, `R2E-Gym/R2EGym-SFT-Trajectories` | Claude, GPT-4o |
| `nebius/SWE-agent-trajectories` | Sorties Llama 3.1 |
| `rStar-Coder` `synthetic_*` | Énoncés probablement GPT-4o [non vérifié] |
| Lignes `original_teacher` = GPT d'`open-thoughts/AgentTrove` | API fermée (le reste est filtrable) |
| `Nanbeige/ToolMind` `open_datasets`, `Team-ACE/ToolACE`, `interstellarninja/hermes_reasoning_tool_use`, `glaiveai/glaive-function-calling-v2` | Jeux NC repris, générateur non nommé, Llama, risque de contamination BFCL |
| `lightonai/Dolci-Think-SFT-32B-Multilingual` | Traduit par Gemma 3 (licence `gemma`, « Model Derivative ») ; traces de 13,7 k jetons en moyenne |
| `angeluriot/french_instruct`, `jpacifico/French-Alpaca-*` | API ChatGPT |
| `OpenLLM-France/Lucie-Training-Dataset`, `Claire-Dialogue-French-0.1`, `huuuyeah/meetingbank`, `Salesforce/CRMArena`, `MathArena/aime_2025`, `tatsu-lab/alpaca_eval` | Licences NC |
| `zai-org/LongCite-45k` | Pipeline sur l'API GLM-4 [non vérifié] : reprendre la méthode, pas les données |
| `Yqy6/Slides-Align`, `corbt/enron-emails`, `dreamerdeo/finqa`, `croissantllm/croissant_dataset`, `PleIAs/common_corpus` | « Research only », données personnelles, licence absente ou corpus de pré-entraînement |
| WebSight v0.2 | Tailwind par CDN, incompatible avec la CSP |
| Tous les splits de test des bancs du § 3.5 et leurs traductions | Contamination |

---

## 4. Le module de réflexion

### 4.1 Pourquoi il ne marche pas aujourd'hui

1. Le filtre `MAX_REASONING = 6000` caractères écarte toutes les traces de niveau Faucon (budget 4 000 caractères, mais avec la question), Chouette (9 000) et Albatros (12 000) (`birds/harness/reflexion.py` l.69-80). Il garde de préférence les problèmes faciles.
2. Avec `--max-len 4096`, une trace Chouette (≈ 3 750 jetons à 2,4 caractères par jeton) ne tient pas avec la question et la réponse.
3. Aucun exemple n'est conditionné par le niveau : pour les poids, les 5 niveaux sont identiques (sorties identiques mot pour mot).
4. Les 8 k exemples « reasoning_fr » ont une réflexion en anglais.
5. Il n'y a ni préférence ni RL : rien n'apprend la vérification, l'arrêt propre ou la non-fuite du plan.

### 4.2 Modes, budgets et cibles de longueur

Une ligne `Niveau de réflexion : <colibri|hirondelle|faucon|chouette|albatros>` est ajoutée au prompt système d'entraînement. Le harnais l'envoie déjà ; elle n'apparaît jamais dans la réponse.

| Niveau | Budget du harnais | Longueur des traces d'entraînement | Sources | Contenu attendu |
|---|---|---|---|---|
| Colibri | 0 | pas de `<think>` (bloc vide pré-rempli, comme SmolLM3) | moitié « off » des paires Nemotron v1 | réponse directe |
| Hirondelle | 1 500 car. | 300-1 300 car. | gpt-oss **low** ; traces courtes d'OT3 | une ligne de plan, une ligne de vérification |
| Faucon | 4 000 car. | 1 500-3 600 car. | gpt-oss **medium** | plan, calcul, **bloc « Vérification : » obligatoire** |
| Chouette | 9 000 car. | 4 000-8 000 car. | gpt-oss **high** ; Light-R1 étape 2 ; LIMO ; s1K | hypothèses, alternatives, vérification croisée |
| Albatros | 12 000 car. | 6 000-11 000 car. | trajectoires agentiques ; cas d'entreprise maison | plan multi-étapes avec outils, état, reprise |

Règles :
- **5 à 8 % de traces tronquées au budget**, suivies de « (Budget de réflexion atteint, je réponds.) » et d'une bonne réponse. Le modèle apprend à conclure quand le harnais coupe (méthode Nemotron Nano 2, arXiv 2508.14444 [détail non vérifié]).
- **Mode Auto** (AdaptThink, arXiv 2505.13417 ; Thinkless, arXiv 2505.13379) : l'étiquette est le **plus petit niveau qui réussit** chez l'enseignant (essais low, puis medium, puis high). 3 k exemples pour l'appel `{"level": …}`. Cela corrige « SQL classé Hirondelle » et « Faucon 8 fois sur 8 ».
- **Même invite dans les deux modes** pour 10 % des cas de chaque domaine (Qwen3, arXiv 2505.09388 ; SmolLM3).
- **Langue** : la réflexion se fait dans la langue de la demande, FR → FR. Le résumé affiché est en français.

### 4.3 Style de trace : gabarits de planification et de vérification

Les traces sont **générées** par l'enseignant puis **filtrées** ; les gabarits ci-dessous ne sont que la forme imposée dans la consigne de génération (règle « le modèle décide, pas des regex »).

```
<think>
Demande : <reformulation en une phrase>
Livrables : 1) … 2) … 3) …
Données fournies : <oui/non> → recherche web : <non si fournies>
Outils : <outil(args clés)> puis <outil> ; sinon aucun
[raisonnement]
Vérification :
- calculs : 1 250 × 1,2 = 1 500 ✓
- comparaison : février 3,0 % > mars 2,6 % → gagnant = février ✓
- demandes : 1 ✓ 2 ✓ 3 ✗ → ajouter le mail
- contraintes : 8 vers = 8 ✓ ; vouvoiement ✓ ; français ✓
</think>
```

Interdits dans la réponse : la narration du plan (« Je dois maintenant… »), les lignes « Vérification », les identités d'enseignant (« I am Qwen/DeepSeek »). Ces interdits sont contrôlés par `brandguard` et `scoring.brand_violation`, appliqués **aux traces aussi**.

### 4.4 Filtrage par vérificateur (rejection sampling, N = 4 par invite)

On ne garde une trace que si elle passe tous les contrôles suivants :
- recalcul « a op b = c » (`reflexion.py`) ;
- **vérificateur de comparaison** (≈ 30 lignes, à écrire) : extraire le gagnant de la phrase finale et le confronter aux chiffres ;
- couverture de chaque sous-demande (`plan.py`) ;
- contraintes comptées (vers, phrases, mots, langue) ;
- `_fr_like` sur la trace et zéro CJK ;
- `brand_violation` = 0 ;
- longueur dans la fenêtre du niveau.

Le taux de conservation de chaque générateur est publié dans `docs/measures/`.

### 4.5 « S'organiser, comprendre, analyser » : données maison (aucun jeu ouvert FR ne le couvre)

Génération à partir de graines Personas-France et de fiches Etalab, en Faucon ou Chouette, 60 % FR, environ 8 k exemples :

1. **Note de décision** : contexte, parties prenantes, 2-3 options chiffrées, risques par option, recommandation, prochaines étapes datées.
2. **Cause racine** : faits, hypothèses, « 5 pourquoi » ou Ishikawa, cause retenue, action corrective.
3. **Priorisation** : RICE, Eisenhower ou MoSCoW, scores recalculés.
4. **Plan de travail** : liste de livrables vérifiables, ordre, outils, « fait » seulement après le résultat d'outil, avec contre-exemples (pour la phase B).
5. **Lecture d'intention** : sens figuré, consigne contre contenu collé, clarification seulement si nécessaire. Les cas partent des vetos du harnais, généralisés par paraphrase, **sans copier le banc**.

Contrôles : `claims_score` = 1 (tous les chiffres viennent des données), au moins un risque par option, recalcul des scores, juge ouvert d'une autre famille sur une grille fixe.

### 4.6 Entraînement du module, phase par phase

- **A** : SFT sur environ 60 k exemples de réflexion (§ 5.1), avec une tranche à 12 288 jetons.
- **B** : 8 k paires (plan qui fuit, surréflexion, comparaison inversée, faits inventés contre « non trouvé », 12 vers contre 8, mélange de langues).
- **C** : récompense composite = justesse − α·max(0, longueur − budget du niveau) (L1/LCPO, arXiv 2503.04697 ; DLER, arXiv 2510.15110), plus cohérence de langue et format (`<think>` fermé). Avec un **plancher de longueur par niveau**, sinon tout s'effondre vers le court.
- **D** : la distillation sur politique reprend la qualité générale de la réflexion.

---

## 5. Pipeline d'entraînement en phases

Hypothèse de coût : environ 3 € l'heure de H100 chez OVHcloud **[tarif non vérifié]**, soit 100 € ≈ 30 h de GPU. Débit mesuré de la v1 : 245 k exemples (≤ 4 096 jetons) en 325 min, soit ≈ 750 exemples par minute (`HARNESS.md` l.571 ; matériel de la v1 non rappelé ici). **Mesurer le débit sur 200 pas avant de lancer** : les tranches longues coûtent plus cher par exemple.

### 5.0 Phase 0 : mesurer (0 €, obligatoire, avant tout)

Passer la base et la v1 sur le banc rapide (§ 6.3) et sur les bancs témoins. Noter les chiffres dans `docs/measures/`. **Si la v1 est sous la base** (IFEval, BFCL, TAU2), cela confirme l'oubli : on pousse l'auto-distillation à 15 % et on baisse le lr.

### 5.1 Phase A : SFT LoRA sur OVHcloud (dans les 100 €)

**Mélange cible : environ 295 k exemples, priorité aux tâches d'entreprise.** Le détail par source est dans `docs/training_masterplan_datasets.json` (somme des lignes P0 de phase A : 295 k).

| Bloc | Part | Exemples | Contenu |
|---|---|---|---|
| **1. Entreprise Bird-native FR** | **24 %** | 70 k | Trajectoires d'outils FR sur le catalogue exact (tools v2 en cours + génération) 20 k ; métier (devis, facture, avoir, BC, TVA, SIREN, RH, juridique, achats, comparer puis recommander) 14 k ; analyse ancrée (XLSX sinabis 4 k, Finance-Grounded 3 k, TAT-QA 3 k) 10 k ; mails vous/tu `[Votre nom]` (sinabis-emails) 4 k ; organiser et analyser (§ 4.5) 8 k ; fausses complétions corrigées 4 k ; consigne contre contenu, intention 4 k ; glossaire de traduction métier 2 k ; identité corrigée 3 k ; injection 1 k |
| **2. Documents, décks, canevas, citations, long contexte** | **16 %** | 47 k | `make_slides` (sinabis en rétro-instruction + OfficeSmith) 13 k ; `make_document` 6 k ; patchs du canevas (« plus court », images, « ajoute une diapo ») 6 k ; citations FR (Luciole_RAG 10 k + AgentPublic 8 k) dont 25 % sans réponse ; frenchQA sans réponse 1 k ; long contexte (Transduction-v1) 3 k |
| **3. Outils ouverts** | **22 %** | 65 k | Agentic-v4 22 k ; Toucan 16 k ; traces lambda (16 k jetons) 2 k ; Agentic-v2 10 k ; When2Call 8 k ; xlam 4 k ; irrelevance 3 k |
| **4. Réflexion** | **18 %** | 53 k | Math-v2 low/med/high 15 k + TIR 3 k ; paires on/off v1 12 k lignes ; traces FR régénérées 10 k ; OT3 par longueur 5 k ; IF-Chat-v3 (hors `other`) 4 k ; Light-R1, LIMO, s1K 2 k ; choix du niveau Auto 2 k |
| **5. Code** | **12 %** | 35 k | OpenCodeInstruct 9 k ; commitpackft + EditPackFT 5 k ; SWE-v2 agentless 3 k ; CP-v2 (Python, Exercism, SQL) 6 k ; SynSQL 3 k ; OpenCode-v1 2 k ; web maison vérifié 4 k ; scripts de données FR 3 k |
| **6. Rappel anti-oubli** | **8 %** | 25 k | **Auto-distillation** : réponses de la base elle-même (avec et sans réflexion) sur des invites générales variées (oasst2, invites de Nemotron v1, WildChat via Dolci-Clean), filtrées par justesse ; plus 4 k de `multilingual_fr` étiquetés « Reasoning language: English » |
| **Total** | 100 % | **≈ 295 k** | ≈ 45 % en français natif (contre ≈ 16 % dans la v1) |

Longueurs :
- 4 096 jetons par défaut ;
- **12 288** pour la réflexion Chouette et Albatros (≈ 6 % des exemples) ;
- **16 384** pour les trajectoires d'agent, le long contexte et les Q/R legi (≤ 5 %) ;
- regrouper les lots par longueur, et passer `--batch-tokens` à au moins 16 384, sinon les exemples longs ne tiennent pas dans un lot (aujourd'hui 8 192).

**Recette :**

| Réglage | Valeur | Justification |
|---|---|---|
| Adaptateur | LoRA **r = 64**, alpha = 64 (échelle 1), toutes les matrices (déjà vrai, DeltaNet comprise) | r = 32 risque de plafonner au-delà de ~300 M jetons cibles [inférence] ; « LoRA Learns Less and Forgets Less » (arXiv 2405.09673) |
| lr | **1e-4**, cosinus jusqu'à 10 %, chauffe 3 % | Mélange plus gros que la v1 (2e-4) ; LoRA ≈ 10 × l'ajustement complet [LoRA Without Regret, non vérifié] |
| Époques | 1 ; **2 sur les blocs 1 et 2** (FR maison, filtré) | Pas plusieurs époques sur les gabarits (§ 7) |
| Perte | Sur les tours assistant seulement : utilisateur et résultats d'outils masqués (déjà fait par `birds/render.encode`, `IGNORE = -100`) | SmolLM3 |
| Décontamination | 13-grammes contre tous les bancs du § 3.5, plus embeddings multilingues pour les traductions | Tülu 3 ; arXiv 2311.04850 |
| Dédoublonnage | Empreinte exacte (existe) + MinHash 5-grammes (Jaccard 0,8) + cosinus d'embeddings > 0,95 sur les gabarits `*_records` | Diversité des appels de côté |
| Point final | Moyenne des 3 derniers points de contrôle (LAWA, arXiv 2306.03241) | Gratuit, moins de bruit |

**Budget de la phase A (≈ 30 h de GPU) :**

| Poste | Heures GPU | € (à 3 €/h, non vérifié) |
|---|---|---|
| Génération Bird-native par enseignant ouvert sur vLLM (Qwen3.5-35B-A3B ou gpt-oss-120b ; N = 4 ; ≈ 30-40 k exemples gardés) | 9 | 27 |
| Auto-distillation de la base (25 k réponses) | 2 | 6 |
| SFT (≈ 295 k exemples ; estimé à 1,6 × la v1 à cause des tranches longues et de r = 64) | 10 | 30 |
| Phase 0 + bancs après (base, v1, v2, GGUF Q4_K_M) | 4 | 12 |
| Pilotes de débit (200 pas) et marge | 5 | 15 |
| **Total** | **30** | **≈ 90-100** |

Si la génération rend moins que prévu, on réduit le mélange **en gardant les proportions** ; on ne comble jamais avec des jeux d'enseignants faibles.

**Gains attendus (estimations, à mesurer) :**
- les filets `coerce`, `repair`, `TOOL_ALIASES`, `office_plan`, `autocite` se déclenchent nettement moins ;
- la réflexion devient monotone par niveau ;
- l'identité tient sans `brandguard` ;
- les scores publics restent dans ± 1 point de la base.

Les gains publics viennent surtout des phases C et D. Repères : ToolMind fait passer Qwen3-8B de 42,2 à 46,9 sur BFCL-V4 (fiche) ; rStar-Coder fait passer Qwen2.5-7B de 17,4 à 57,3 sur LCB (fiche), mais en partant d'une base faible.

### 5.2 Phase B : préférences (≈ 2-3 h de GPU, ≈ 10 €)

- **Méthode** : APO-zero ou DPO normalisé par la longueur, LoRA r = 32, β = 0,1, lr ≈ 5e-6 en LoRA [heuristique à mesurer], 1 époque, avec une perte NLL de poids 0,2 sur la réponse choisie contre la dérive.
- **≈ 25 k paires** :
  - **Rollout DPO** (Phi-4-mini-reasoning, arXiv 2504.21233), 10 k : 8 déroulés de Bird après la phase A ; choisi = passe tous les vérificateurs, rejeté = déclenche un filet. Cibles : fuite de base, « fait » sans appel, plan qui fuit, `**` dans les champs, « plus court » qui allonge, web sur des données fournies, codes OSM recopiés, anglicismes et CJK, 12 vers, signature « Bird », comparaison inversée ;
  - **delta** (arXiv 2507.06187 ; OLMo 3, arXiv 2512.13961), 6 k : enseignant fort (choisi) contre Qwen3.5-0.8B (rejeté) sur des invites FR métier. Luciole-PostTraining fournit le modèle et des paires d'outils corrompus à réécrire au catalogue Bird ;
  - **When2Call `train_pref`**, 9 k (la fiche annonce une amélioration nette sur le SFT seul) ;
  - **HelpSteer3**, 3 k paires FR et `edit` (préférences humaines).
- **Fusion après la phase** : soupe des points APO, puis 0,9 × soupe + 0,1 × point de la phase A si le long contexte ou IFEval baissent (recette SmolLM3, blog lu).
- **Gain attendu** : surtout sur les échecs ciblés (marque, fausse complétion, longueur, langue). Delta learning atteint Tülu 3 sur 11 bancs sans API fermée (arXiv 2507.06187).

### 5.3 Phase C : RLVR en cascade (≈ 60-150 h de GPU, ≈ 200-450 € ; tranche budgétaire suivante)

- **Algorithme** : GRPO avec les corrections de Dr. GRPO (pas de normalisation par la longueur ni par l'écart-type, arXiv 2503.20783) et de DAPO (clip 0,2 / 0,28, filtrage dynamique, perte par jeton, pénalité douce de longueur, arXiv 2503.14476 [valeurs ε de mémoire]). Passer à GSPO (arXiv 2507.18071) si c'est instable. Groupes de 8, KL nulle ou ≈ 1e-3, LoRA r = 16-32, lr ≈ 1e-5 en LoRA [heuristique].
- **Curriculum** : ne garder que les invites où Bird réussit entre 1/8 et 6/8, avec un nouveau tirage à chaque époque.
- **Ordre** (Nemotron-Cascade, arXiv 2512.13607) :
  1. IF et format : IF_multi_constraints, RLVR-IFeval FR, Structured-Outputs, Citation-Formatting, Identity-Following réécrit pour Bird ; récompense = vérificateurs + `brand_violation` + langue ;
  2. outils et agent : Pivot (Function-Calling, Conversational), `workplace_assistant` FR, `calendar_scheduling`, rejeu hors ligne du catalogue Bird avec résultats enregistrés ;
  3. calcul et analyse : advanced_calculations, ReasoningGym, SynLogic, tableur et SQL exécutés, `claims_score` ;
  4. code : DeepCoder, TACO-verified, `unit_tests` d'OpenCodeInstruct, pages web (`code_check` + 360 px + axe).
- **Récompenses outils** : décomposée (nom, clés, valeurs ; ToolRL, arXiv 2504.13958) ; 0 réparation de `coerce`/`repair` ; −1 si `turnchecks.promise` ; Reflect-Retry-Reward (arXiv 2505.24726) pour la reprise après échec. **Pas de récompense dense par tour mal calibrée** : jusqu'à −14 points sur τ-airline (arXiv 2604.02869, connu par extrait).
- **Témoin obligatoire** : un bras à récompense bruitée, et les bancs non optimisés suivis à chaque palier (Spurious Rewards, arXiv 2506.10947 : sur Qwen, une récompense aléatoire « gagne » aussi).
- **Gains attendus** : Tool-N1-7B dépasse GPT-4o sur BFCL avec une récompense binaire (arXiv 2505.00024) ; ToolRL annonce +15 % sur le SFT ; IFBench montre une généralisation hors distribution par RLVR (arXiv 2507.02833). Le RLVR fiabilise surtout le pass@1 sans élargir pass@k (arXiv 2504.13837) : la capacité doit venir de A, B et D.

### 5.4 Phase D : distillation sur politique et fusion (≈ 15-30 h de GPU, ≈ 50-90 €)

- **Méthode** : GKD (arXiv 2306.13649, `GKDTrainer` de TRL), avec une KL inverse par jeton. Bird génère, un **enseignant de même tokenizer** note chaque jeton : Qwen3.5-27B ou 35B-A3B, Apache-2.0, vocabulaire de 248 320 jetons identique à celui de la base (configs vérifiées). Le prompt système Bird fait partie du contexte de l'enseignant.
- **Invites** : 50 % générales (rappel), 50 % Bird ; quelques milliers suffisent pour un pilote.
- **Place dans l'ordre** : de préférence **entre A et B** dès que possible, sinon après C pour réparer ce que le RL a abîmé.
- **Gain attendu** : Qwen3 rapporte une distillation sur politique meilleure que le RL pour ≈ 1/10 du coût (arXiv 2505.09388 [chiffres exacts à relire]) ; Thinking Machines rapporte la restauration d'IFEval après un SFT sur documents internes [non vérifié].
- **Fusion finale** : moyenne des points, soupe, 0,9/0,1 avec le meilleur point long contexte ; TIES ou DARE seulement pour combiner des spécialistes. **Fusionner la LoRA dans les poids avant la quantification** ; imatrix GGUF calculée sur des données Bird (FR, outils, JSON, réflexion).
- **Ajustement complet** seulement si un pilote sur 5 % des données bat LoRA r = 128 de plus de 2 points sur le banc Bird sans régresser davantage sur les bancs témoins.

---

## 6. Protocole d'évaluation et portes de passage

### 6.1 Règles

- Mêmes cas, même gabarit, même température et même `max_new_tokens` pour toutes les versions. Comparaison **appariée** (McNemar) avec un intervalle de confiance à 95 % affiché.
- **Au moins 300 cas par famille** avant de conclure : à n = 8 l'intervalle est de ±35 points, à n = 500 de ±4,4.
- avg@4 à 8 pour AIME, LCB et HumanEval+.
- Séparer *dev* (réglage) et *test* (une passe par version).
- Juges toujours **ouverts** et d'une autre famille que le générateur (Mistral-Small-3.2, gpt-oss-120b, Qwen3-32B), moyenne des deux ordres de présentation, calibrés sur 200 exemples annotés (accord ≥ 0,8).
- Chaque version est mesurée **en BF16 et en GGUF Q4_K_M**.

### 6.2 Bancs

- **Public EN** : MMLU-Pro (2 k), GPQA-diamond, IFEval, IFBench, BFCL v3 et v4 (≥ 200 cas `live_*` et `irrelevance`), When2Call test, NESTFUL, JSONSchemaBench **sans** décodage contraint, HumanEval+, MBPP+, BigCodeBench-Hard, LCB (filtré par date), AIME25 avg@8, LongBench v2 short, RULER 16 et 32 k, τ² interne.
- **Public FR** : MMMLU-fr (2 k), Global-MMLU-Lite fr, IFEval-fr, GPQA-fr, BBH-fr, MuSR-fr, MATH lvl5 fr, EIFFEL, RedTeachingBench, FQuAD2 test, Arena-Hard-fr interne.
- **Bird** :
  - **taux de déclenchement de chaque filet** sur un jeu fixe (`coerce`, `repair`, `TOOL_ALIASES`, `router.validate`, `turnchecks.promise`, `giveup`, `brandguard`, `fix_foreign_script`, `facts.wrong_language`, `drop_invented_caveats`, `autocite`, `office_plan`, `find_loop`, deuxième génération sur « plus court ») : un compteur à ajouter dans `scripts/live_eval` ;
  - **Bird-Bench-500** par famille (routage, équipe, arguments, fausses complétions, citations, « plus court », contraintes, glossaire métier, chiffres tirés des données, intention), généré puis relu, sans gabarit de veto ;
  - `bird_code_exec` (150 tâches FR, exécutées) ;
  - réflexion durcie (120 items FR) avec longueur par niveau ;
  - `trigger_bench` (ne doit **jamais** régresser) ;
  - `live` (2 020 cas).

### 6.3 Banc rapide (≈ 1 500 items, < 1 h) pour les ablations

Bird-Bench-500 réduit, IFEval-fr, BFCL live, 200 MMLU-Pro-fr, 100 HumanEval+, compteurs des filets. Les procurations se font sur 20 k exemples à graine fixe, environ 50 min chacune [extrapolation]. Pour le mélange : 6 à 10 procurations à poids aléatoires, puis une régression (RegMix, arXiv 2407.01492), limitée à 5 groupes.

### 6.4 Portes

| Porte | Condition pour passer |
|---|---|
| G0 (avant la phase A) | Base et v1 notées ; décontamination passée ; provenance de chaque source du mélange documentée ; taux de conservation publiés |
| G1 (fin de A) | `trigger_bench` sans régression ; bancs témoins ≥ base − 1 point (IFEval, MMLU-Pro, BFCL, GPQA) ; filets divisés par ≥ 2 ; réflexion monotone par niveau ; identité ≥ 10/11 sans `brandguard` |
| G2 (fin de B) | Échecs ciblés −50 % ; aucun banc témoin < G1 − 0,5 ; RULER 32 k ≥ base − 1 (sinon fusion 0,9/0,1) |
| G3 (chaque palier de C) | Gain sur la cible **et** sur un banc non optimisé ; bras témoin sans gain comparable ; longueur moyenne des réponses fausses qui ne croît pas |
| Livraison | GGUF Q4_K_M ≤ 1 point de perte sur le banc rapide ; JSON sans contrainte ≥ cible ; chiffres notés dans `docs/measures/` |

---

## 7. Risques

| Risque | Probabilité | Parade |
|---|---|---|
| Régression de la base par SFT (enseignants faibles, gabarits) | Haute | Auto-distillation à 8-15 % ; exclusion des enseignants faibles en volume ; LoRA ; porte G1 ; fusion ; phase D |
| Provenance « API fermée » cachée dans un jeu | Moyenne | Liste d'exclusion (§ 3.6) ; champ `teacher` et `licence` dans chaque ligne ; audit des colonnes `model` (SYNTH, Dolci-Pool, AgentTrove) |
| Licences atypiques (OpenMDW-1.1, cc-by-sa, Etalab, Kimi « MIT modifiée ») | Moyenne | Relecture juridique avant publication des poids ; liste d'attribution CC-BY/ODC-By dans la fiche du modèle ; WebSight demande une déclaration d'usage |
| Contamination des bancs (traductions FR de MMLU, BFCL) | Moyenne | 13-grammes + embeddings multilingues ; exclusion des jeux « aligned with BFCL » |
| Surapprentissage des gabarits de « l'appel de côté » | Haute | Dédoublonnage sémantique ; invites variées ; une époque |
| Effondrement de la longueur de réflexion en RL | Moyenne | Plancher par niveau ; Dr. GRPO ; suivi de la longueur par niveau |
| Gains RL illusoires sur Qwen | Moyenne | Bras témoin à récompense bruitée ; bancs hors domaine |
| Fuite d'identité d'enseignant dans les traces | Haute sans filtre | `brand_violation` sur traces, réponses, paires choisies **et** rejetées |
| Perte en GGUF sur le JSON et les nombres | Moyenne | imatrix Bird ; banc en Q4_K_M ; QAT plus tard |
| Budget de génération sous-estimé | Moyenne | Pilote de débit ; réduction proportionnelle du mélange ; enseignant MoE à 3 Md actifs |
| Évaluation trop petite pour trancher | Haute aujourd'hui | ≥ 300 cas par famille ; tests appariés |
| Mélange des langues | Moyenne | Réflexion FR régénérée ; étiquette explicite sur les traces anglaises ; récompense de langue |

---

## 8. Actions concrètes sur le travail de données en cours (avant le lancement)

**À retirer du mélange maintenant :**
1. `glaiveai/reasoning-v1-20m` (`glaive_reasoning`, 6 k) : enseignant R1-Distill-**Llama**-70B, traces non vérifiées selon la fiche.
2. `NousResearch/hermes-function-calling-v1` (10 k) et `glaiveai/RAG-v1` (12 k) : générateurs non documentés.
3. `gretelai/synthetic_text_to_sql` → remplacer par `seeklhy/SynSQL-2.5M` + Text-to-SQL de Nemotron-CP-v2.
4. `LipengCS/Table-GPT` → remplacer par XLSX sinabis + TAT-QA.
5. `HuggingFaceTB/smoltalk` (`smol-rewrite`, `smol-summarize`) et `smol-smoltalk` (32 k) : pas de tag de licence, enseignants faibles ou Llama. Ramener à 0 (ou 3 k après audit) et les remplacer par l'auto-distillation de la base.
6. `adubrou/bird-medium-sft` et `bird-m-sft` : bloquer tant que la provenance n'est pas écrite.

**À changer dans le code de construction :**
7. `MAX_REASONING = 6000` (`birds/sources/text.py:144`) → plafond **par niveau** (12 000 caractères en Albatros) ; ajouter la ligne `Niveau de réflexion : …` au prompt système.
8. `build_mix.py --max-len` : passer à 12 288 et 16 384 par tranche ; dans `jobs/bird_job.py`, passer `--batch-tokens` à ≥ 16 384, `--lora-r 64 --lora-alpha 64 --lr 1e-4 --warmup 0.03`.
9. `nemotron_fr` : étiqueter « Reasoning language: English » ou régénérer en FR ; plafonner à 4 k.
10. Ajouter le **vérificateur de comparaison** et brancher `brand_violation`, `coerce`/`repair` comme filtres de rejet dans **tous** les générateurs `*_records` ; publier les taux de conservation.
11. Ajouter la décontamination (13-grammes + embeddings) et le MinHash dans `build_mix.py`.

**À ajouter ou re-pondérer dans les workflows en cours :**
12. Tools v2 : la trajectoire complète comme cible, pas seulement le premier appel (170 k jetons cibles aujourd'hui) ; répartition 25 % multi-outils, 15 % relance avec un argument changé, 15 % « 0 appel », 10 % équipe, 10 % échec et reprise, 10 % hors portée, 15 % données fournies sans web ; masquage des noms sur 30 % ; 15-40 outils distracteurs.
13. Corporate et work v2 : graines Personas-France ; glossaire devis/facture/avoir/BC ; analyse ancrée vérifiée par `claims_score` ; 8 k cas « organiser et analyser ».
14. Décks et documents : passer de 1 k à ≈ 19 k (sinabis en rétro-instruction + OfficeSmith IR/Repair/Clarify) ; 6 k patchs du canevas.
15. Citations : ajouter Luciole_RAG FR (10 k, `<ref>` → [n]) et AgentPublic (8 k).
16. Code v2 : priorité C > E > F > A > B > D (édition par blocs, web vérifié, scripts de données FR, puis le reste) ; respecter la liste d'exclusion du § 3.6.
17. Open HF datasets : appliquer les volumes du § 5.1 ; Kimi ≤ 30 % du volume outils ; exclure les sous-ensembles `other` d'IF-Chat-v3.
18. Préférence (TRAINING_V2) : préparer dès maintenant When2Call `train_pref`, les paires Luciole, HelpSteer3 FR, et les journaux des filets comme source des paires rejetées.
19. Mesures : lancer la phase 0 (base et v1) **avant** de dépenser le premier euro ; ajouter les compteurs de filets dans `scripts/live_eval`.
