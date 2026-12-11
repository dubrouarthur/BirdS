# Jeux de données candidats — 2026-12-10

Recherche de jeux publics qui rendent Bird meilleur au travail de bureau : documents d'abord (édition guidée par
une instruction, réécriture et synthèse de documents longs, génération structurée, vrais fichiers .docx / .pptx /
.xlsx), puis tableurs et présentations, puis outils, français, citations et traces d'agent.

Tout ce qui est ici a été lu (cartes, licences, générateurs, échantillons) ; les chiffres viennent des manifestes
des fichiers convertis. Déjà traités ailleurs et non refaits : TableQAKit / Reasoning-Table `no_reason_sft_data`,
Spreadsheet-RL, SlidesBench, et les sources de production de `docs/data/final_v2/README.md`.

## Règles appliquées

Une source n'entre à l'entraînement que si **toutes** les règles tiennent :

1. **Licence** compatible avec l'entraînement d'un modèle commercial : Apache-2.0, MIT, BSD, CC0, CC-BY (ODC-By,
   CDLA-Permissive pour les seules métadonnées ou la mise en page). Jamais de licence non commerciale.
2. **Pas de partage à l'identique (décision du propriétaire).** Jamais de CC-BY-SA, d'ODbL ni d'aucune licence
   « share-alike », **ni sur le jeu lui-même, ni sur une source amont dont il est construit** (Wikipédia, Stack
   Exchange, SpreadsheetBench, DiscoFuse, WikiLarge…). Une telle source peut au mieux servir d'évaluation, quand ses
   conditions le permettent.
3. **Générateur nommé** pour toute partie écrite par un modèle, avec une licence qui permet cet usage. Pas de sorties
   Llama, ni de modèles fermés OpenAI, Anthropic ou Google. Générateur non nommé ⇒ évaluation seulement.
4. **Les bancs d'essai vont dans la liste d'évaluation**, jamais à l'entraînement ; les splits validation / test
   des jeux retenus aussi.
5. **Qualité lue** : 30 éléments tirés au hasard et lus pour de vrai, taux d'erreur noté (tableau ci-dessous).

Chaque fichier converti passe ensuite la passe commune (`scripts/hf_convert_common.py`) : schéma `birds/schema.py`,
qualité `open_more_v2.quality` (refus, vendeurs, PII), déduplication, rejet des tours utilisateur identiques à ceux
de la production (`--against`), et l'audit de fuite (empreinte des invites du banc → 13-grammes du banc →
`contam_gate`). Les quatre audits finaux sont à **0 fuite / 0 identifiant en double / 0 erreur de schéma**.

Classes d'usage : **(a)** données d'entraînement maintenant ; **(b)** matière première pour des tâches d'édition par
blocs ; **(c)** corpus de fidélité ou d'évaluation.

## Liste classée

| # | source | taille | langues | licence | générateur(s) | capacité de Bird | classe | verdict |
|---:|---|---|---|---|---|---|---|---|
| 1 | [sinabis-group/sinabis-{1k,10k,100k,1m}-synthetic-docx / -xlsx / -pptx](https://huggingface.co/sinabis-group) → **tâches d'édition** | 101 k fichiers par édition 100k ; FR ≈ 0,55–0,59 % (docx 582, pptx 598, xlsx 552) | 24, ≈ 81 % EN | CC-BY-4.0 | Gemma 4 26B-A4B (Apache 2.0, cartes officielles) ; tâches : gabarits déterministes | éditer un Word / Excel / PowerPoint sur instruction, au niveau bloc, cellule, élément | (b) → (a), et (c) pour l'éval fichier | **entraîner** (converti) |
| 2 | [dennlinger/eur-lex-sum](https://huggingface.co/datasets/dennlinger/eur-lex-sum) FR | 1 130 actes en train FR | 24 dont FR | CC-BY-4.0 | humains (synthèses EUR-Lex) | synthèse structurée d'un document long, en français, avec intertitres | (a) ; validation / test en (c) | **entraîner** (converti) |
| 3 | [nvidia/Nemotron-SFT-Agentic-v2](https://huggingface.co/datasets/nvidia/Nemotron-SFT-Agentic-v2), sous-ensemble `tool_calling` | 707 k lignes (≈ 15 Go) | EN | CC-BY-4.0 | DeepSeek-V3.2, GLM-4.6 (MIT), GPT-OSS-120B (Apache-2.0), contrôlés ligne à ligne | appel d'outils simple et multi-étapes, reprise après erreur | (a) | **entraîner** (converti, graines filtrées) |
| 4 | [FiscalNote/billsum](https://huggingface.co/datasets/FiscalNote/billsum) | 18 949 train, 3 269 test, 1 237 ca_test | EN | CC0 | humains (CRS) | synthèse de textes législatifs longs | (a) ; test / ca_test en (c) | **entraîner** (converti) |
| 5 | [nvidia/Nemotron-SFT-OpenCode-v1](https://huggingface.co/datasets/nvidia/Nemotron-SFT-OpenCode-v1) | voir carte | EN | CC-BY-4.0 | gpt-oss-120b (questions), Qwen3-Coder-480B-A35B (traces) | traces d'agent avec bash et exécution de code, listes de tâches, questions de clarification | (a) | **entraîner** (à convertir) |
| 6 | [Benitoow/OfficeSmith-PPTX-Repair](https://huggingface.co/datasets/Benitoow/OfficeSmith-PPTX-Repair) et [-Clarify-Critique](https://huggingface.co/datasets/Benitoow/OfficeSmith-PPTX-Clarify-Critique) | 160 + 160 | FR, EN | Apache-2.0 | Qwen3.5-397B-A17B | réparer une description de deck, demander une précision sur une demande vague | (a), petit | **entraîner** (à convertir) |
| 7 | Sinabis docx / pptx / xlsx → cibles `make_*` | idem 1 | idem | CC-BY-4.0 | Gemma 4 26B-A4B | produire un document (titre + sections), un plan de diapos, un classeur | (a) | **entraîner** (à convertir ; demande gabaritée) |
| 8 | dennlinger/eur-lex-sum EN | ≈ 1,1 k actes | EN | CC-BY-4.0 | humains | synthèse longue EN (parité) | (a) | **entraîner** (même script, `--lang en`, non lancé) |
| 9 | [superdoc-dev/docx-corpus](https://huggingface.co/datasets/superdoc-dev/docx-corpus) | 736 k .docx réels du web | multi | ODC-BY sur les **métadonnées** seulement ; textes sous droits des auteurs | étiquettes Claude + XLM-R | fidélité d'ouverture / aller-retour du Word (styles, numérotation, champs, suivi des modifications) | (c) seulement, petit échantillon | **évaluer** (fidélité) |
| 10 | [docling-project/DocLayNet-v1.2](https://huggingface.co/datasets/docling-project/DocLayNet-v1.2) | 80 k pages | EN surtout | CDLA-Permissive-1.0 | humains | mise en page, lecture de PDF | (c), priorité basse | **évaluer** |
| 11 | [mizanurr/Text2Vis](https://huggingface.co/datasets/mizanurr/Text2Vis) | ≈ 1,9 k | EN | MIT | banc | texte → graphique (`make_chart`) | (c) | **évaluer** (banc) |
| 12 | [nvidia/Nemotron-RL-agent-workplace_assistant](https://huggingface.co/datasets/nvidia/Nemotron-RL-agent-workplace_assistant) | tâches WorkBench | EN | CC-BY-4.0 | environnement, pas de traces | e-mail, agenda, CRM en plusieurs étapes | (c) | **évaluer** (environnement) |
| 13 | [microsoft/OfficeComprehensionBenchmark](https://huggingface.co/datasets/microsoft/OfficeComprehensionBenchmark), OfficeBench | bancs | EN | voir cartes | banc | compréhension et tâches Office | (c) | **évaluer** (banc) |
| 14 | [databricks/officeqa](https://huggingface.co/datasets/databricks/officeqa) | banc | EN | CC-BY-SA | — | QA sur documents de bureau | (c) | **évaluer seulement** (share-alike) |
| 15 | [zjunlp/DataMind-12K](https://huggingface.co/datasets/zjunlp/DataMind-12K) / DataMind-Analysis-SFT | 12 k | EN | voir carte | **non nommé** | analyse de données avec code | (c) | **évaluer seulement** (générateur non nommé) |
| 16 | Splits tenus à l'écart : BillSum test + ca_test, EUR-Lex validation + test (FR/EN), split `eval` des tâches Sinabis (200 tâches, 15 % des fichiers) | — | — | idem sources | — | synthèse longue, édition fichier → fichier | (c) | **évaluer** |

Sur le français : la part FR de Sinabis est faible (≈ 0,58 % par édition, ≈ 5,8 k fichiers FR attendus dans
l'édition 1m). Les 582 docx, 150 xlsx et 150 pptx FR de l'édition 100k suffisent pour ce lot ; passer à l'édition
1m multiplie par dix sans changer le script.

## Qualité lue (30 éléments)

| fichier | lecture | erreurs de contenu | défauts restants | corrections faites après lecture |
|---|---|---:|---:|---|
| `office_edits` (tâches) | 5 lectures de 30 ; dernière sur la sortie finale | 0 fichier faux (chaque fichier après est relu et comparé) | **3/30 mineurs** (un changement d'unité arbitraire dans une colonne catégorie, un tableau mi-clé/valeur trié, une valeur dérivée hors tableau laissée telle quelle) | 1ʳᵉ lecture 8/30 : format euro sur des « ms », totaux et parts de colonnes non additives, chiffres à un seul chiffre, totaux rendus faux ; 2ᵉ 2/30 ; 3ᵉ 4/30 : tableaux clé/valeur ou de mise en page triés, n° de ligne lu comme valeur ; 4ᵉ 4/30 : clôture de lettre supprimée avec la dernière section, « Reste à engager » laissé faux, « tableau . » — tout corrigé, testé |
| `eurlexsum_fr` | 4 lectures de 30 | **0/30** | ≈ 2/30 mise en forme (un intertitre resté en ligne, « 2.la » collé), plus 3 coquilles de la source (« sur l logement ») | 1ʳᵉ lecture ≈ 8/30 puis 7/30 : intertitres collés (« visaLa », « °C.Emballage »), listes « :1. », intertitres vides, tirets seuls — corrigé, testé |
| `billsum_en` | 1 lecture de 30 + vérifications ciblées | 0 détectée | ≈ 1–2/30 (coquille de la source « Actor the E-Car Act ») | phrases collées, titre court manquant, « Or HELP Act », sommaires omnibus, années absentes du texte, identifiants en double — corrigé |
| `nemotron_agentic_v2_tools` | 1 lecture de 25 (avant filtre) | — | ≈ 5/25 (20 %), tous dans l'environnement simulé : erreurs d'outil absurdes, sortie d'outil incohérente, environnement qui refuse un booléen que son propre schéma autorise, un raisonnement contredit par la réponse | filtre « deux refus de l'outil ou plus » (83 rejets) et contrôle des arguments contre le schéma ; **à relire après filtre** |

## Fichiers convertis

Tous dans `/tmp/claude-0/s/868732312159/scratchpad/datasets/converted/` (jsonl + `.manifest.json` avec licence,
générateur, attribution, compte exact de tokens au tokenizer de la base, rejets par motif, audit).

| fichier | conv. | tokens | appris | plus long | rejets principaux |
|---|---:|---:|---:|---:|---|
| `office_edits_sft.jsonl` | 1 035 | 2 277 118 | 70 583 | 4 638 | — (tâches refusées en amont : fichier après différent, moteur qui refuse) |
| `eurlexsum_fr.jsonl` | 167 | 758 383 | 128 613 | 7 139 | acte > 24 000 car. 763, plusieurs actes 47, pas de marqueur d'acte unique 142, tableau aplati 4, infidèle 2, `contam_gate` 4 |
| `billsum_en.jsonl` | 2 789 (sur 3 000 tirés) | 6 014 863 | 650 028 | 5 302 | synthèse d'une autre version du texte 115, années absentes 20, trop courte 36, omnibus 38 |
| `nemotron_agentic_v2_tools.jsonl` | 2 442 (≈ 11,9 k lignes lues en 9 tranches) | 7 101 513 | 2 773 564 | 5 595 | graine Toucan 3 477, graines refusées 1 128, rejets de la passe commune 1 560, autodépréciation 50, boucle d'erreurs 83 |

Tâches d'édition (fichier → fichier, format neutre) : `office_edits_tasks_train.jsonl` (1 035) et
`office_edits_tasks_eval.jsonl` (200), fichiers après dans `office_edits_files/` (1 057 docx / pptx ; pour le xlsx,
l'état attendu est donné par assertions, voir plus bas).

| tâche | train | éval | | tâche | train | éval |
|---|---:|---:|---|---|---:|---:|
| docx trier un tableau | 281 | 51 | | xlsx corriger une valeur | 47 | 9 |
| docx supprimer une section | 245 | 44 | | xlsx figer les volets | 43 | 10 |
| docx corriger une cellule | 175 | 39 | | xlsx trier une plage | 37 | 5 |
| docx ajouter une ligne | 38 | 7 | | xlsx format monétaire / % | 18 | 5 |
| docx rechercher-remplacer | 40 | 7 | | xlsx ligne de total, colonne de part | 2 + 2 | 0 |
| pptx rechercher-remplacer (diapos + notes) | 85 | 18 | | pptx corriger un chiffre | 22 | 5 |

## Part proposée dans le prochain mélange

| source | exemples | tokens (est. au prorata du manifeste) | appris | note |
|---|---:|---:|---:|---|
| office_edits | ≈ 900 | ≈ 1,98 M | ≈ 61 k | plafonner « trier un tableau » à ≈ 150 ; c'est le seul bloc d'édition fichier réel |
| eurlexsum_fr | 167 (tout) | 0,76 M | 129 k | synthèse longue FR à intertitres |
| billsum_en | ≈ 1 500 | ≈ 3,23 M | ≈ 350 k | parité EN ; le reste en réserve |
| nemotron_agentic_v2_tools | ≈ 2 000 | ≈ 5,82 M | ≈ 2,27 M | même famille que Nemotron-Agentic-v1 déjà présent : part modérée |
| OpenCode-v1 (à convertir) | ≈ 1 000–1 500 | à mesurer | — | traces bash / code |
| OfficeSmith Repair + Clarify (à convertir) | 320 | petit | — | FR + EN |
| **Total converti** | **≈ 4 570** | **≈ 11,8 M** | **≈ 2,8 M** | |

À mesurer avant / après sur le banc et les évaluations live (règle du projet), en particulier l'éval fichier
Sinabis (200 tâches) et les splits tenus à l'écart d'EUR-Lex et BillSum.

## Format neutre des tâches d'édition et adaptateur

Une tâche = l'instruction, le fichier avant, l'état attendu après, dans un format indépendant de la syntaxe d'outils
de Bird :

```json
{"id": "sinabis-docx-…-table_cell", "kind": "docx", "lang": "fr", "split": "train",
 "file": {"corpus": "sinabis-group/sinabis-100k-synthetic-docx", "path": "…", "sha256": "…"},
 "after_file": {"path": "….after.docx", "sha256": "…"},
 "instruction": "Correction : pour « Automate de retrait », la valeur « QUANTITÉ PAR AGENCE » est « 11 unités », pas « 12 unités ». …",
 "ops": [{"op": "update_table_cell", "block": "b14", "row": 1, "col": 2, "text": "11 unités"}],
 "expect": {"blocks": […]}, "view": "[b0] # … (la vue d'inspection donnée au modèle)"}
```

- **Adressage** — docx : blocs `b0…` dans l'ordre de lecture (titre de niveau n, paragraphe, élément de liste,
  légende, tableau), cellules par (ligne, colonne) depuis 0, l'en-tête en ligne 0. xlsx : plages A1 avec la feuille
  (`'Journal'!C8`), régions de la carte du moteur. pptx : éléments `s<diapo>/<id de forme>` et `s<diapo>/notes`.
- **Opérations neutres** — docx : `update_table_cell`, `insert_table_row`, `sort_table`, `delete_block`,
  `replace_all` (déclarées aussi : `replace_block`, `insert_after`, `append_to_section`). xlsx : `set_cell`,
  `set_formula` (+ recopie), `number_format`, `freeze`, `sort_range`, `add_column`. pptx : `replace_text` dans un
  élément, `replace_all`.
- **Vérité terrain** — chaque tâche est appliquée au **vrai fichier** (python-docx / python-pptx en gardant la mise
  en forme des runs ; pour le xlsx, le moteur de classeur de Bird, qui valide le patch comme le produit) puis relue ;
  une tâche dont le fichier après ne correspond pas est écartée. openpyxl perd graphiques et extensions à
  l'enregistrement : l'état xlsx attendu est donc donné par **assertions** (valeurs, formules, formats, volets,
  ordre de tri), pas par un fichier écrit.
- **Adaptateur unique** (`to_sft`) — xlsx : le tour exact du planificateur de classeur (`planner.messages` sur la
  carte du fichier) et sa réponse JSON `{"intent":"edit","patch":{…}}`, la syntaxe livrée aujourd'hui ; docx / pptx :
  un appel `edit_document` / `edit_deck` avec les opérations neutres. Les noms d'opérations par blocs définitifs
  (`insert_after(block_id)`, `replace_block`, `append_to_section`, `update_table_cell`, `insert_figure`…) sont fixés
  par l'autre agent : seul cet adaptateur change quand ils le seront.
- **Évaluation fichier** — le split `eval` (15 % des fichiers source, par empreinte : un fichier n'est que dans un
  split) n'existe qu'en tâches : fichier en entrée, instruction, état attendu en sortie.

## Scripts et tests

| script | source | lancement |
|---|---|---|
| `scripts/hf_convert_common.py` | passe commune (provenance, schéma, qualité, dédup, fuites, audit, tokens, manifeste) | importé |
| `scripts/hf_build_sinabis_edits.py` | Sinabis docx / xlsx / pptx → tâches neutres + SFT | `--docx <dir> --xlsx <dir> --pptx <dir> --out <dir> --bench-stats … --bench … --against … --tokenizer …` |
| `scripts/hf_convert_eurlexsum.py` | EUR-Lex-Sum, train seulement (refuse validation / test) | `--input data/fr/train.json --lang fr …` |
| `scripts/hf_convert_billsum.py` | BillSum, train seulement (refuse test / ca_test) | `--input train-*.parquet --limit 3000 …` |
| `scripts/hf_convert_nemotron_agentic_v2.py` | Nemotron-Agentic-v2 `tool_calling`, provenance ligne à ligne | `--input <tranches.jsonl> … [--toucan]` |

Les scripts qui lisent des fichiers téléchargés se lancent avec `python -I` depuis un dossier distinct du
téléchargement ; aucun fichier n'est exécuté (ni macro, ni notebook) ; les `.xlsm` et assimilés sont ignorés.

Tests : `tests/test_hf_convert.py` (22 tests, sans réseau, fichiers minuscules construits dans `tmp_path`) — passe
commune (dédup, schéma, fuite d'invite), EUR-Lex (structure Markdown, phrases et intertitres collés, actes multiples,
refus des splits d'éval), BillSum (lignes recollées, titre court, ancrage, années), Nemotron (générateur, graines,
types d'arguments), Sinabis (docx, pptx et xlsx réels édités puis relus, moteur de classeur, adaptateur valide au
schéma, tableaux clé/valeur écartés, colonnes dérivées protégées, split stable).

## Sources rejetées après examen sérieux

| source | motif |
|---|---|
| OpenLLM-France/Luciole_RAG | CC-BY-SA-4.0 (share-alike) ; HotpotQA amont issu de Wikipédia |
| grammarly/coedit | carte Apache-2.0 mais amont mêlé : GEC (NUCLE, Lang-8, FCE/W&I) non commercial ; DiscoFuse CC-BY-SA ; WikiLarge et WNC issus de Wikipédia (share-alike). Aucun sous-ensemble propre. **`ex:coedit` (1 000 lignes) est déjà en production : à retirer, décision du propriétaire** |
| Nanbeige/ToolMind | générateur non nommé |
| Simia-OfficeBench-SFT-30k | pas de licence ; simulé par des modèles OpenAI |
| openeurollm/oellm-eu-tooluse-v1 | glaive, hermes, ToolACE : générateurs non documentés ou GPT |
| dnaihao/Table-Instructs | TableGPT, TableLLM, TableBench faits avec GPT ; part TableLlama à sources share-alike |
| TableLlama (osunlp/TableInstruct) | sources Wikipédia (share-alike) |
| rmems/csv-excel-ingest-trajectories | Grok ; la carte interdit l'entraînement |
| thomasmustier/pi-for-excel-sessions, sandeshrajx/pptxgenjs-pi-traces | sessions de modèles fermés ; la seconde sans licence |
| piergiuliol/financial-excel-modeling-sft | pas de licence ; dérivé de SpreadsheetBench (CC-BY-SA) ; échantillon téléchargé et lu |
| French-Alpaca (110K, 55K, 210K) | réponses de modèles OpenAI (lignée Alpaca) |
| Synthetic-Tables-V1 | image → texte (tableaux en image) : hors du périmètre texte de cet entraînement |
| raketa314/presentation_tool_calling | générateur non vérifié (intéressant pour l'adressage `slide_no` + outil `get_slide_index`, repris dans la section harnais) |
| Nemotron-SFT-Agentic-v2 `search`, `interactive_agent` | la carte ne nomme pas le générateur de chaque partie |
| Nemotron-v2 graines `glaive`, `ultra_tools`, `api_bank`, `when2call`, `auto_tools` | générateur non nommé, GPT-4 (UltraTool), dialogues partiellement GPT (API-Bank), non vérifié |

## Harnais : ce que font les agents capables, ce que fait Bird, quoi changer

Comparaison tirée des traces lues (Nemotron-v2, OfficeSmith, presentation_tool_calling, OfficeBench / WorkBench),
des pratiques des agents bureautiques actuels, et du code de Bird (`birds/harness/workbook/planner.py`, `ops.py`,
`birds/canvas/patch.py`). **Rien n'est implémenté ici** ; liste à prendre dans l'ordre.

**Ce que Bird fait déjà bien.** Le classeur passe par un moteur qui **valide puis applique** (`ops.validate`,
`ops.apply` refusent une formule `#DIV/0!`, une feuille inconnue, une injection `=…` ; `DESTRUCTIVE` et
`CONFIRM_OVERWRITE` demandent confirmation) et rend `{facts, diff, unchecked}`. Les adresses sont des plages A1 avec
la feuille, les régions de la carte nomment les colonnes par leur en-tête (`sort_range` par nom de colonne). Les
decks et documents du canevas ont des identifiants de bloc stables (`@replace b3`, `@after`, `@delete`) et un
identifiant inconnu est signalé, jamais deviné.

**Écarts constatés.**

- Le planificateur de classeur est **à un coup** : réponse invalide → réparation syntaxique (`repair`) → sinon règles.
  Le texte de l'erreur (`invalid patch: …`) n'est **jamais montré au modèle**. Les agents capables bouclent
  inspecter → agir → vérifier, et la reprise sur une erreur précise est l'un des comportements les plus utiles des
  traces Nemotron.
- Pas d'opération **rechercher-remplacer** : renommer une société dans un document ou un deck impose aujourd'hui
  d'énumérer les blocs (jusqu'à 40 éléments dans les decks Sinabis) et d'en oublier (en-têtes, pieds, notes).
- Pas d'adressage **cellule de tableau** dans les documents (ligne, colonne, ou ligne par libellé et colonne par
  en-tête), ni de tri / ajout de ligne de tableau.
- **Valeurs dérivées périmées** : changer une quantité laisse faux « Total ligne », « Écart », « Reste à engager »,
  une ligne de total ou un tableau de sous-totaux voisin ; supprimer ou déplacer une section laisse un sommaire
  faux. Ces cas ont dû être écartés à la main des données — le harnais devrait les signaler.
- Supprimer une section « jusqu'au titre suivant » emporte la formule de politesse et la signature quand c'est la
  dernière section.
- Erreurs d'environnement incohérentes : les traces simulées montrent des outils qui refusent ce que leur propre
  schéma autorise ; un modèle entraîné là-dessus apprend des reprises absurdes.

**Changements proposés, par priorité.**

1. **Erreur rendue au modèle + une nouvelle tentative guidée** (classeur d'abord, puis documents et decks). Message
   structuré et stable : n° d'opération, champ, code, valeurs valides
   (`op 2 sort_range.region: feuille inconnue « Ventes » ; feuilles : « Journal », « Synthèse »`). Une seule reprise,
   puis les règles comme aujourd'hui. Mesurer le taux de patchs valides avant / après sur le banc.
2. **Vérifier après agir** : rendre au modèle (et à la personne) le diff de l'opération et un **contrôle de
   cohérence** — totaux, écarts, variations et sous-totaux qui dépendent d'une cellule modifiée (classeur : formules
   dépendantes déjà connues du moteur ; documents : colonnes « Total / Écart / Variation / Reste » et tableau de
   total voisin), sommaire à régénérer. Le tour réaffiche l'élément à jour et propose les suites (« Mettre à jour le
   total ? »), comme le veut la règle de continuité.
3. **`replace_all(find, replace, scope)`** pour documents et decks (corps, tableaux, en-têtes / pieds, zones de
   texte, notes), qui rend le nombre de remplacements par bloc et garde la mise en forme des runs. Une seule
   opération au lieu d'une énumération.
4. **Adressage des tableaux de document** : `update_table_cell{block,row|row_label,col|col_header,text}`,
   `insert_table_row{block,after_row,cells}`, `sort_table{block,col,desc}` (ligne de total gardée en dernier), avec
   refus explicite sur un tableau clé/valeur ou de mise en page.
5. **Opérations de section** : `delete_section(heading_id)` et `move_section` qui s'arrêtent avant la clôture d'une
   lettre et signalent le sommaire à mettre à jour ; `append_to_section(heading_id)`.
6. **Vues d'inspection compactes** et lecture à la demande : plan avec identifiants, tableaux résumés (en-tête +
   quelques lignes) avec `read_block(id)`, notes de diapo tronquées (≈ 160 car.) avec `read_notes(slide)`, carte du
   classeur par régions (déjà là). Les vues longues sont la première cause d'exemples > 8 k tokens.
7. **Adressage des diapos** : `s<n>/<id de forme>` stable + `s<n>/notes`, éléments typés (titre, corps, graphique,
   tableau, image), `replace_text` dans un élément (préserve les runs), position libre `move{element,x,y,w,h}`,
   `set_notes` ; un outil d'inspection `get_slide(n)` plutôt que des numéros devinés (cf. `get_slide_index` des
   traces presentation_tool_calling).
8. **Fidélité des fichiers** : ne jamais réécrire un .xlsx avec openpyxl seul quand il contient graphiques ou
   extensions (patch au niveau XML ou export du moteur de Bird) ; banc de fidélité aller-retour sur un petit
   échantillon de superdoc docx-corpus et sur les fichiers Sinabis (graphiques natifs, mises en forme
   conditionnelles, numérotation Word).
9. **Catalogue d'erreurs** typé et cohérent avec les schémas déclarés (jamais refuser ce que le schéma accepte) ;
   les mêmes codes dans le produit, les données d'entraînement et l'évaluation.
10. **Boucle multi-étapes bornée** pour les demandes composées (« trie puis ajoute un total puis mets en euros ») :
    jusqu'à N opérations validées une à une avec un budget, au lieu d'un seul patch.

## Non vérifié / à suivre

- Nemotron-v2 : relire 30 éléments **après** le filtre « boucle d'erreurs » (la lecture de 25 date d'avant).
- OpenCode-v1, OfficeSmith Repair / Clarify, EUR-Lex EN, cibles `make_*` Sinabis : retenus mais non convertis.
- superdoc docx-corpus : échantillon de fidélité non téléchargé.
- La lecture finale des tâches Sinabis est sur le split train ; le split eval n'a pas été lu séparément.
- Réseau : pendant les lancements qui importent le code de Bird (moteur de classeur, planificateur), le proxy a
  refusé des connexions vers 208.80.153.224:443 (adresse Wikimedia ; 7 puis 8 tentatives) et une fois vers
  `bird.example.invalid` (nom présent dans `scripts/deploy_smoke.py` ; peut-être une autre session). Aucune n'est
  nécessaire aux conversions, qui ont abouti ; l'origine n'est pas identifiée (`birds/harness/workbook` n'a pas de
  code réseau) et mérite un contrôle du garde d'egress à l'import.
