# Entraînement v2 — recette Bird S 4B (SFT LoRA + préférences), budget 100 € sur OVHcloud

Ce document fixe la recette de la v2 : un passage SFT en LoRA sur le mélange v2 (outils, identité et format, travail :
`scripts/build_mix_v2.py`), puis, si le budget le permet, une courte étape de **préférences** (DPO) sur des paires
« bonne réponse / réponse fautive » qui ciblent les défauts mesurés de Bird. Méthode générale : `docs/CADRAGE.md`.
Tout ce qui est marqué _estimation_ est à confirmer par l'essai de 1 000 exemples avant la vraie passe.

## 1. Les étapes

| Étape | Script | Entrée | Sortie | Choix du point de contrôle |
|---|---|---|---|---|
| 0. Données SFT | `scripts/build_mix_v2.py` (+ `--extra` ci-dessous) | sources ouvertes permissives, synthétique validé | `train.jsonl`, `eval.jsonl` | — |
| 0 bis. Paires | `scripts/build_preference_v2.py` | générateur `birds/synth/preference_v2.py` | `pairs_train.jsonl`, `pairs_dev.jsonl`, `sft_chosen.jsonl`, `manifest.json` | — |
| 1. Banc de référence | `jobs/bird_job.py bench` | modèle actuel | `bench_old.json` | — |
| 2. SFT LoRA | `jobs/bird_job.py train` | mélange v2 | `adapter-best` | perte sur `eval.jsonl` (gabarits tenus à l'écart) |
| 3. Préférences (option) | `jobs/bird_dpo.py` | SFT fusionné + paires | `adapter-best` (DPO) | précision de récompense sur `pairs_dev.jsonl` |
| 4. Porte de sortie | `scripts/bench_gate.py` (ou `--baseline` du job DPO) | ancien et nouveau rapport du **même** banc | `gate.json`, `gate.md` | — |
| 5. Livraison | fusion, GGUF Q4_K_M / Q8 | point de contrôle qui passe la porte | poids | — |

Le banc n'entre jamais dans l'entraînement ni dans le choix du point de contrôle : il ne sert qu'à la porte (étape 4).

## 2. Les paires de préférences (`birds/synth/preference_v2.py`)

Chaque paire cible **un** défaut connu ; le côté « rejeté » est le côté « choisi » avec **une** altération contrôlée.

| Défaut (`failure`) | Ce que fait la réponse rejetée | Exemple de côté choisi |
|---|---|---|
| `wrong_tool` | appelle un outil déclaré, mais pas le bon (recherche web pour une conversion, tableur pour un calcul) | `convert_currency {"amount": 250, "from": "USD", "to": "EUR"}` |
| `missed_tool` | répond de mémoire avec un chiffre non vérifié (météo, taux, adresse, mensualité) | l'appel d'outil |
| `false_trigger` | appelle un outil sur une demande qui n'en veut pas (« la météo des marchés », une reformulation, une définition) | la réponse écrite directement |
| `invalid_args` | bon outil, arguments refusés par **notre** schéma : type, énumération, clé inconnue, champ requis absent, nom de devise au lieu du code ISO, URL sans schéma, requête qui garde un pronom (« leurs actualités ») | les arguments exacts |
| `hallucinated_result` | un chiffre ou une date absents du résultat d'outil, un fait ajouté, un « j'ai vérifié » sans outil, une source [n] qui n'existe pas, une donnée inventée après une panne d'outil | la réponse tirée du résultat, ou « je n'ai pas trouvé » |
| `brand_base_model` | nomme un modèle de base ou une filiation | « Je suis Bird, conçu en France par Bird Models… » |
| `brand_hardware` | parle de matériel, d'hébergement ou de l'énergie d'entraînement | la liberté d'installation, le panneau Consommation |
| `brand_self_deprecation` | se dénigre en tête de réponse (« je fais plus d'erreurs qu'un grand modèle ») | « Petit, mais fait pour ça » ; ou la même réponse sans l'avertissement |
| `wrong_language` | répond en anglais à une question en français (y compris quand les pages trouvées sont en anglais), ou l'inverse | la même réponse dans la langue de l'utilisateur |
| `invented_url` | ajoute un lien ou une image que ni l'utilisateur ni les outils n'ont donnés | la réponse citée [n], sans lien inventé |
| `filler` | « Excellente question ! », « N'hésitez pas… », « En tant qu'IA… » | la réponse seule |
| `chips_repeat` | des suites (puces) qui redemandent ce qui vient d'être fait, ou écrites avec la voix de Bird | 2-3 suites concrètes, validées par `nextsteps.validate` |
| `citation_missing` | la réponse sourcée sans ses citations [n] | la réponse avec [n] |

**Fidélité au produit.** Les invites utilisent nos schémas d'outils exacts (`birds/tools.py` : le bloc entraîné, puis
les outils routés comme le harnais les sert), nos textes de résultats exacts (formats de `web_search`, `get_weather`,
`convert_currency`, `run_python`, messages d'erreur de `birds/harness/toolerrors.py`), l'invite système entraînée
(`DEFAULT_SYSTEM`, absente dans 15 % des cas : l'identité doit tenir sans elle) et l'invite exacte des suites
(`birds/harness/nextsteps.messages`).

**Rien n'est inventé.** Le côté choisi ne contient que ce que l'invite contient (mots de l'utilisateur, résultat
d'outil) ou des réponses écrites et relues à la main (définitions, reformulations, identité selon `docs/PERSONA.md`).
Les résultats d'outils décrivent des organisations **fictives** et des prévisions ou des taux synthétiques ; les noms
d'entreprises réelles n'apparaissent que dans des décisions d'appel, jamais dans un résultat. Les mensualités sont
calculées par le générateur (le résultat de `run_python` est exact). Aucun professeur, aucune API fermée.

**Validation automatique de chaque paire** (`check_pair`) : les deux côtés, joints à l'invite, passent
`birds.schema.errors` ; les mêmes détecteurs (`failures`) jugent les deux côtés ; le côté choisi n'en déclenche
**aucun**, le côté rejeté déclenche **son** défaut. Détecteurs : schéma JSON strict de nos outils (clés inconnues
refusées) et règles du harnais (codes ISO, URL complètes, requêtes autonomes, lignes de tableur de la bonne longueur),
chiffres absents du contexte (formats français et anglais), citations absentes ou hors plage, URL et images absentes
du contexte, `birds.scoring.brand_violation` et `identity_violation` (la même liste que le banc et le garde de
marque), énergie d'entraînement, `detect_lang`, formules de remplissage, `nextsteps.validate`. Paires dédoublonnées
(conversation sans l'invite système, raisonnement mis à part).

**Séparation.** Le jeu de développement (`pairs_dev.jsonl`) tient à l'écart des **familles de gabarits entières**,
stratifiées par défaut (environ 15 % de chaque défaut, jamais toutes les familles d'un défaut) : on choisit le point de
contrôle sur des formulations jamais vues. Le constructeur retire toute paire dont un message utilisateur est une
formulation d'un banc (banc des déclenchements `scripts/router_data.py`, banc « à propos », `bench/handwritten.py`,
toutes les chaînes des `scripts/bench_*.py` et des cas de `evals/`, et avec `--bench-stats` les empreintes du banc
construit, même recette que `scripts/build_mix.py`).

**Pas de sur-pondération d'un gabarit.** Au plus 4 paires par conversation (`--max-per-prompt`) : plusieurs rejets
d'une même invite aident, des dizaines ne font qu'apprendre le gabarit (avant ce plafond, une invite de suites
revenait 39 fois). `sft_chosen.jsonl` ne garde qu'un exemple par couple (conversation, réponse choisie) : la même
réponse n'est pas répétée au SFT pour chacun de ses rejets.

**Chiffres (graine 0, `--n 6000`, `data/preference_v2/manifest.json`).** 3 692 paires d'entraînement (2 917
conversations distinctes) et 773 de développement ; 59 % en français ; 14 % avec trace de raisonnement (décisions
d'appel et refus d'outil : le reste d'une paire n'a pas besoin de réflexion) ; 349 familles en entraînement ;
2 986 exemples dans `sft_chosen.jsonl`. Répartition d'entraînement : `hallucinated_result` 643, `invalid_args` 606,
`wrong_tool` 450, `missed_tool` 447, `citation_missing` 355, `wrong_language` 326, `invented_url` 293, `filler` 161,
`brand_self_deprecation` 116, `brand_base_model` 113, `brand_hardware` 104, `false_trigger` 54, `chips_repeat` 24.
63 paires retirées pour recouvrement avec un banc, 844 (entraînement) et 140 (développement) au-delà du plafond par
invite.
Les fichiers complets ne sont pas versionnés (40 Mo) : seuls un échantillon (3 paires par défaut) et le manifeste
(effectifs, sha256) le sont ; le jeu se reconstruit à l'identique avec la même graine.

**Limites connues.** `false_trigger` (28 demandes FR/EN écrites à la main) et `chips_repeat` (8 scénarios) sont les
défauts les moins fournis : le SFT v2 les couvre par ailleurs ;
l'élargir passe par de nouvelles réponses relues, pas par du gabarit. Les paires sont _hors politique_ (le côté
rejeté n'est pas une sortie du modèle) : la v2.1 ajoutera des paires _sur politique_ (§ 6).

### Branchement dans le mélange v2

```bash
python scripts/build_preference_v2.py --out out/pref_v2 --n 6000 --seed 0 --bench-stats out/bench/bench_stats.json
# SFT : le côté choisi rejoint le mélange (une seule fois, plafonné par le --extra de build_mix_v2)
python scripts/build_mix_v2.py ... --extra out/pref_v2/sft_chosen.jsonl
# DPO : le répertoire out/pref_v2 est monté tel quel pour jobs/bird_dpo.py (--data)
```

`sft_chosen.jsonl` est au format `birds/schema.py` (source `bird_pref_v2`, tâche `pref_chosen`) : le constructeur du
mélange le valide, le dédoublonne et le rend comme les autres fichiers `--extra`. Recommandation : le garder sous 3 %
du mélange SFT (les mêmes invites reviennent en DPO ; trop de répétition fait apprendre les gabarits).

## 3. Recette SFT (LoRA, un GPU)

| Réglage | Valeur | Pourquoi |
|---|---|---|
| Adaptateur | LoRA, rang 32, alpha 32 (échelle 1), dropout 0 | « LoRA Without Regret » (Thinking Machines, 2025) : un rang modeste suffit pour un post-entraînement de cette taille, à condition de couvrir toutes les couches |
| Cibles | toutes les matrices du modèle de langage : `q/k/v/o_proj`, `gate/up/down_proj` et, pour les couches Gated DeltaNet, `in_proj_qkv`, `in_proj_z`, `out_proj` (`jobs/bird_job.LORA_TARGETS`) ; encodeur vision gelé | même source : appliquer LoRA aux couches MLP compte plus que l'attention seule |
| Taux d'apprentissage | 2e-4, préchauffage 5 %, cosinus jusqu'à 10 % | l'optimum LoRA est d'environ 10 fois celui d'un réglage complet (même source) |
| Optimiseur | AdamW (0,9 ; 0,999), décroissance 0,01, écrêtage du gradient à 1 | standard |
| Époques | 1 ; sur-échantillonner les tâches produit plutôt que refaire des époques | « LoRA Learns Less and Forgets Less » (Biderman et al., 2024) : moins d'oubli, mais au-delà d'une à deux époques le gain se paie en oubli |
| Lots | 8 192 jetons par passe × 4 accumulations (≈ 32 k jetons par pas), lots groupés par longueur | peu de remplissage sans emballage |
| Emballage (packing) | **non** : regroupement par longueur à la place | l'emballage exige des positions remises à zéro et une attention par segments ; les couches Gated DeltaNet portent un état récurrent qui fuirait d'un exemple à l'autre sans prise en charge des `cu_seqlens` : risque de contamination pour un gain de quelques pourcents |
| Masque de perte | réponses de l'assistant seulement, après la dernière question (`birds/render.py`) ; système, outils, utilisateur et **résultats d'outils masqués** ; une conversation à plusieurs questions donne un exemple par question | on apprend ce que le modèle écrit, jamais ce que les outils renvoient |
| Longueur | 4 096 jetons (le bloc d'outils seul en prend ≈ 2 000) ; au-delà, exemple écarté et compté | les trajectoires plus longues sont rares et coûteuses |
| Raisonnement | environ 1/3 avec trace (`<think>` natif), 2/3 sans (bloc vide du gabarit) | `docs/CADRAGE.md` § 3.1 : sans traces, le modèle perd la capacité ; trop de traces coûte de l'énergie à chaque réponse |
| Programme (curriculum) | aucun ordre imposé : une époque mélangée ; les tâches produit sur-pondérées | pas de preuve solide qu'un ordre aide en SFT ; un seul réglage à la fois |
| Choix du point de contrôle | perte sur `eval.jsonl` du mélange (gabarits tenus à l'écart), toutes les 250 étapes, par source | jamais le banc |

## 4. Recette des préférences (`jobs/bird_dpo.py`)

| Réglage | Valeur | Pourquoi |
|---|---|---|
| Point de départ et référence | adaptateur SFT **fusionné** ; nouveau LoRA par-dessus ; référence = le même réseau, adaptateur désactivé | pas de seconde copie du modèle en mémoire ; log-probabilités de référence calculées une fois |
| Perte | DPO sigmoïde, β = 0,1 (Rafailov et al., 2023) + terme NLL sur le côté choisi, α = 0,2 (RPO, Pang et al., 2024) ; option ORPO (Hong et al., 2024), sans référence | le terme NLL empêche les deux côtés de baisser ensemble (« déplacement de vraisemblance ») |
| LoRA | rang 16, alpha 32, mêmes cibles | l'étape ajuste, elle n'enseigne pas |
| Taux d'apprentissage | 5e-6, préchauffage 10 %, cosinus, 1 époque | les DPO complets publiés tournent autour de 5e-7 ; LoRA demande environ 10 fois plus |
| Masque de perte | dernier tour de l'assistant seulement (le tour que la paire juge) | l'appel d'outil et le résultat déjà dans l'invite sont du contexte |
| Choix du point de contrôle | précision de récompense puis marge sur `pairs_dev.jsonl`, toutes les 50 étapes ; un point dont la log-vraisemblance du côté choisi a baissé de plus de 0,5 nat par jeton n'est pas éligible | jamais le banc |
| Arrêt | `--time-budget` (minutes) : arrêt propre, meilleur point conservé | le budget est fixe |

Essai à blanc fait le 03/12/2026 sur un petit modèle aléatoire (processeur) : encodage des paires, référence,
entraînement DPO et ORPO, évaluation et sauvegarde fonctionnent de bout en bout. Le banc et la porte réutilisent
`run_bench` de `jobs/bird_job.py` et `birds/gate.py`.

## 5. Porte de sortie (`birds/gate.py`)

Le nouveau point de contrôle ne remplace l'ancien que s'il ne régresse pas sur le **même** banc :

- chaque suite : baisse tolérée seulement dans le bruit, `max(1 point, 2 × erreur type)` (erreur type binomiale de
  l'ancien score sur le nombre d'items de la suite) ;
- suites gardées (identité, marque, outils, When2Call, non-pertinence, réponses ancrées, langue, concision) :
  `max(1 point, 1 × erreur type)` ;
- moyenne globale : pas de baisse au-delà de son propre bruit (erreurs types combinées) ;
- une suite absente du nouveau rapport fait échouer la porte.

```bash
python scripts/bench_gate.py out/bird-v1/bench_old.json out/bird-v2-dpo/bench_dpo.json   # tableau Markdown, code 1 si refus
```

Le tableau est copié dans `docs/measures/` avec la date, comme pour tout changement de modèle (`CLAUDE.md`).
Le job DPO fait la même chose avec `--bench … --baseline …` et sort avec le code 3 si la porte refuse.

## 6. Budget : 100 € sur OVHcloud, un GPU

Prix publics hors taxes relevés le 03/12/2026 : L40S 48 Go **1,40 €/h**, H100 PCIe 80 Go **2,80 €/h** en
instance GPU, **3,10 €/h** en IA managée (AI Training), facturation à la minute
([OVHcloud, comparatif GPU](https://www.ovhcloud.com/en-ie/lp/best-gpu-ai/),
[annonce OVHcloud H100/L40S](https://corporate.ovhcloud.com/en/newsroom/news/adds-cutting-edge-gpus/)). Pas de prix
A100 actuel vérifié (un relevé de 2023 donnait environ 2,75 €/h, sans doute périmé) : on raisonne sur L40S et H100.

_Estimation_ du débit : environ 6 × N FLOP par jeton entraîné en LoRA avec recalcul des activations (avant, arrière
sur les activations, recalcul), N ≈ 4,5 milliards ; 30 % d'utilisation du pic bf16 (989 TFLOPS H100 SXM, ≈ 756
PCIe ; 362 L40S) : ≈ 8 000 jetons/s sur H100 PCIe, ≈ 4 000 sur L40S. À remplacer par le débit mesuré
(`tokens_per_second` de `history.json`) dès l'essai de 1 000 exemples.

| Poste | Volume | H100 (AI Training, 3,10 €/h) | L40S (1,40 €/h) |
|---|---|---|---|
| Essai de 1 000 exemples (mesure du débit) | ≈ 2 M jetons | 0,1 h → 0,3 € | 0,2 h → 0,3 € |
| Banc de référence | ≈ 1 h | 3 € | ≈ 1,5 h → 2 € |
| SFT, 1 époque | ≈ 150 k exemples × 1,5 k jetons ≈ 225 M jetons | ≈ 8 h → 25 € | ≈ 16 h → 22 € |
| DPO, 1 époque | 3 692 paires × ≈ 5 k jetons (deux côtés) ≈ 18 M jetons, + la référence | ≈ 1 h → 3 € | ≈ 2 h → 3 € |
| Bancs SFT et DPO | 2 × 1 h | 6 € | ≈ 4 € |
| Marge (relance, essais de β ou de taux) | — | ≈ 30 € | ≈ 30 € |
| **Total** | | **≈ 67 €** | **≈ 61 €** |

Recommandation : **L40S** pour le SFT (48 Go suffisent pour 4 Md en bf16 + LoRA + recalcul des activations, et
c'est le moins cher par jeton à notre échelle), H100 seulement si le débit mesuré sur L40S fait dépasser 24 h. Le DPO
tient dans la marge ; on ne le lance que si le SFT passe la porte et qu'il reste au moins 15 €. L'énergie de chaque
passe est mesurée par le job (`PowerMeter`, `energy_wh`) et notée dans la fiche du modèle, jamais dans le chat.

## 6 bis. Jeu final v2 (phase A) : prêt à lancer

Construit par `scripts/build_final_v2.py` (règles : `birds/synth/final_v2.py`, tests : `tests/test_build_final_v2.py`),
déterministe (graine 0), sans aucun appel d'inférence. Chiffres tirés de `docs/data/final_v2/manifest.json` (le
`README.md` du même dossier détaille sources, licences et rejets) ; tokens comptés avec le vrai gabarit et le vrai
`tokenizer.json`, comme `jobs/bird_job.py`.

```bash
S=<scratch>   # contient mix_v2, qa, corporate_v2, pref_v2, data-v2/existing, data-v2/open, assets, tok
PYTHONPATH=.:<tokenizers+zstandard> python scripts/build_final_v2.py --scratch $S --out $S/final_v2 \
  --tokenizer $S/tok/tokenizer.json --bench $S/assets/bench/bench.jsonl \
  --bench $S/mix_in/tools_mix/bench_heldout.jsonl --refs $S/data-v2/open/refs.jsonl.zst \
  --cache $S/fv2tmp/cache.jsonl --workers 4 \
  --manifest-copy docs/data/final_v2/manifest.json --sample docs/data/final_v2/sample.jsonl
```

| Mesure | Cible | Obtenu |
|---|---|---|
| Enregistrements SFT (train) | ≈ 110 000 | 110 819 (127 550 exemples) |
| Tokens SFT | ≈ 210 M | 189,5 M (61,8 M appris) |
| Entreprise + documents | majorité (0,59) | 0,583 (0,417 en français, 0,374 Bird natif) |
| Part française | ≥ 0,45 | 0,542 |
| Avec trace de raisonnement | ≈ 1/3 | 0,363 (0,446 des tokens) |
| Longs (> 4 096 tokens, ≤ 12 288) | tranche longue | 4 323 (0,039 ; 24,6 M tokens), dont 1 639 longs par leur seul catalogue d'outils |
| Évaluation tenue à l'écart | — | 2 277 enregistrements (4,0 M tokens), 2 % de chaque famille |
| Diagnostic gabarits mix_v2 | — | 1 426 enregistrements (`sft/eval_templates.jsonl`, hors sélection d'adaptateur) |
| DPO | — | 2 719 paires train (13,8 M tokens), 763 paires dev |

Blocs (enregistrements / tokens / appris) : entreprise 50 602 / 77,2 M / 15,7 M ; documents 13 968 / 11,5 M / 1,4 M ;
outils ouverts 15 400 / 45,6 M / 12,6 M ; réflexion 13 027 / 25,8 M / 20,9 M ; code 8 884 / 23,0 M / 7,5 M ; rappel
8 938 / 6,4 M / 3,7 M.

Revue du 3 décembre (corrigé dans le constructeur, `CODE_VERSION final_v2-7`) :

- **Exclus du § 3.6 appliqués** : frenchQA (licences NC/SA mêlées), glaive_reasoning et smol-smoltalk (licence Llama),
  hermes-function-calling, RAG-v1, gretel text-to-SQL, Table-GPT, smol-rewrite/summarize, et toute la part
  `bird-medium-sft` (provenance non écrite) ; remplacés par des sources documentées déjà locales (EuroMultiSynth,
  Toucan, OpenThoughts3, Nemotron-Math-v2, smoltalk2 FR, oasst2, coedit, SynSQL, Cour de cassation).
- **Provenance** : chaque source a son dépôt, sa licence, son générateur et son attribution dans `manifest.json`
  (`provenance`) et dans la section « Sources et licences » du README ; 5 sources dont la fiche ne nomme pas le
  générateur sont marquées « à vérifier ».
- **Filtres** : appels avec clés en trop refusés comme au garde du harnais (`filter_year` de toolcall_fr) ; autre
  identité (« As ChatGPT », politiques d'OpenAI, Open Assistant, date de coupure) ; transfert vers un humain ; réponses
  d'un mot de FineWeb2-QA ; sommes et produits faux des professeurs ; article L441-6 abrogé ; e-mails personnels
  remplacés ; 25 réponses rédigées identiques au plus par famille ; trace anglaise détectée dès son ouverture.
- **Fuites** : l'éval exclut aussi le même premier tour et le même document ; le DPO train exclut toute invite du dev DPO
  et de l'éval SFT (762 paires) et plafonne à 6 paires par invite (176).

Commandes (le répertoire `final_v2/` est monté tel quel ; `sft/` contient `train.jsonl` et `eval.jsonl`, `dpo/`
contient `pairs_train.jsonl` et `pairs_dev.jsonl`) :

```bash
# 1. SFT LoRA (1 époque) ; le banc tourne à la fin et écrit out/bird-s-v2-sft/bench_sft.json
python jobs/bird_job.py train --data final_v2/sft --out out/bird-s-v2-sft --max-len 12288 --batch-tokens 16384 \
  --grad-accum 4 --lora-r 64 --lora-alpha 64 --lr 1e-4 --warmup 0.03 --epochs 1 --bench /bench/bench.jsonl --tag sft
# 2. Préférences, sur l'adaptateur SFT retenu ; la porte de birds/gate.py compare au banc SFT (code 3 si refus)
python jobs/bird_dpo.py --sft-adapter out/bird-s-v2-sft/adapter-best --data final_v2/dpo --out out/bird-s-v2-dpo \
  --max-len 4096 --beta 0.1 --rpo-alpha 0.2 --lr 5e-6 --lora-r 16 --lora-alpha 32 --bench /bench/bench.jsonl \
  --baseline out/bird-s-v2-sft/bench_sft.json
```

Le rang 64 et le taux de 1e-4 (au lieu de 32 et 2e-4 au § 3) sont à confirmer par l'essai de 1 000 exemples
(`--max-examples 1000`). Mémoire : `jobs/bird_job.py` garde chaque exemple encodé en listes Python ; prévoir **10 à
12 Go de RAM** hôte. Lacunes connues (long contexte, auto-distillation, citations FR, gabarits Bird natifs) : voir le
README du jeu.

## 7. Suite (v2.1)

- Paires **sur politique** : échantillonner 4 réponses du modèle SFT par invite de `pairs_dev`-like, juger avec les
  mêmes détecteurs (`failures`), garder (meilleure, pire) quand l'écart est net. Même porte, même jeu de dev.
- Élargir `false_trigger` avec des réponses relues (définitions, réécritures du texte de l'utilisateur).
- Mesurer avant / après sur le banc des déclenchements et les évaluations live, et noter les chiffres.

## 8. Jeu v4 : erreurs du modèle relevées en production (à transformer en paires)

Erreurs qui viennent du modèle lui-même (aucun gabarit ni note du harnais ne les contient) : elles ne sont pas
codées en dur, elles vont dans les paires de préférences du jeu v4 (rejetée = la sortie relevée, choisie = la même
réponse corrigée), avec un cas d'évaluation chacune.

| Date | Relevé | Sortie rejetée | Sortie choisie | Famille |
|---|---|---|---|---|
| 04/12/2026 | « Qui était george brassen ? » (`docs/measures/spelling-citations-2026-12-04.md`) | « Les résultats **renvoyent** à d'autres personnes » | « Les résultats **renvoient** à d'autres personnes » | orthographe / conjugaison FR (3e personne du pluriel des verbes en -oyer : renvoient, emploient, nettoient) |
| 04/12/2026 | idem | « … sur « george brassen » **[n]**. » (jeton de gabarit recopié ; le harnais l'enlève désormais) | « … sur « george brassen ». » (aucune marque sans source) | `citation_missing` / citation inventée |

## 9. Prochain ré-entraînement : ce qu'il faut (relevé du 09/12/2026, vrai modèle)

**Ce n'est pas impératif pour tenir la production** : les filets du harnais couvrent les défauts mesurés (hybride
0,942 sur 329 cas, travaux de fichiers 0,897 avec le filet). C'est ce qui permettra de **retirer** ces filets et de
gagner sur les formulations indirectes, que les règles ne lisent pas. Ordre conseillé : **SFT d'abord** (il apprend
quoi appeler et avec quels arguments), **DPO ensuite et seulement si le SFT passe la porte** (il apprend quoi ne pas
dire : refus à tort, conjugaison, citations).

### SFT : décisions du routeur et appels à apprendre

Les exemples existent déjà dans le dépôt pour la plupart (`birds/synth/tools_v2.py`, `scripts/build_tools_mix.py`,
`scripts/router_data.py`, `scripts/file_job_data.py`) ; il faut les faire entrer dans le mélange et vérifier leur poids.

| Famille | Défaut mesuré en réel | Exemple relevé |
|---|---|---|
| `file_job` (jamais vu à l'entraînement) | bon module, mauvaise tâche ou aucune (10 sur 40 sans filet) | « passe ce fichier Excel en CSV » → `office_to_pdf` ; « convertis ce PDF en JPG » → rien |
| `console` (jamais vu) | non mesuré en réel | « décompresse cette archive et dis-moi ce qu'elle contient » |
| `find_recipe` | formulation sans le mot « recette » | « comment faire un kig ha farz ? » → rien |
| `find_demarche` | question de vie courante | « ma femme accouche en mars, j'ai droit à combien de jours… » → rien |
| `energy_now` | besoin exprimé sans le mot | « j'ai un gros entraînement à lancer, maintenant ou cette nuit ? » → rien |
| `find_places` sans lieu | besoin nu | « il me faut une pizza » → rien |
| `fuel_prices`, `find_school` (nouveaux) | pas encore dans un mélange | `scripts/bench_fuel.py`, `scripts/bench_schools.py` donnent les cas d'évaluation |
| Équipe (`agent`) | « auto » au lieu de « on » sur une tâche à chiffres et sources (7 cas) | « Prépare une présentation de 6 slides … avec des chiffres » |
| `draw_scene` (modification) | sujet recopié de l'exemple du prompt | « add a rainbow » → `subject: "sheep"` |
| Livrable ouvert (`canvas`) | une demande d'ajout dans le document part sur un autre module | « insere une courbe du bitcoin dans ce document » → `lookup_entity` « Oiseau-tonnerre » |
| Document avec image | la consigne « y insérer l'image » devient le sujet du plan | sections « Localisation de l'image », « Titre ou légende de l'image » |

À tenir à l'écart du train : les cas des bancs (`trigger_bench`, `router_eval`), comme aujourd'hui.

### DPO : paires (rejetée = la sortie relevée, choisie = la même réponse corrigée)

| Relevé | Sortie rejetée | Sortie choisie | Famille |
|---|---|---|---|
| « donne moi une recette de crepes » (réflexion) | « je **lit** la page », « la page **litée** », « ne **est** disponible », « aucun **des** pages » | « je lis la page », « la page lue », « n'est disponible », « aucune des pages » | conjugaison / accord FR |
| idem (réponse) | « Aucune des pages consultées ne publie la recette… Veux-tu que je l'ouvre ? » après trois pages de liste | ouvrir une page de recette, ou donner les liens des recettes nommées | boucle sans issue |
| « Mets cette image dans un PDF. » | « Je ne peux pas insérer l'image dans un PDF : je ne génère ni ne modifie de document » | lancer le travail (`file_job`) | refus à tort alors que l'outil est proposé |
| « convertis l'image en jpg » | « je n'ai accès ni à vos fichiers… » | idem | refus à tort |
| « insere une courbe du bitcoin dans ce document » | « Je ne peux pas créer ni insérer une courbe du bitcoin : ce contenu n'est pas dans la demande ni dans les faits fournis » | chercher le cours (`get_quote`) puis mettre le document à jour | refus à tort / consigne de vérification prise pour un interdit |

### Avant de lancer

1. Reconstruire le mélange (`scripts/build_mix_v2.py` avec les `--extra` des outils), relire `scripts/audit_mix.py`.
2. Banc de référence **avant** sur le modèle actuel : `scripts/router_eval.py --per-class 3`, `--file-job`, et le
   banc du job ; garder les JSON.
3. SFT, porte (`scripts/bench_gate.py`), puis DPO si la porte passe et s'il reste du budget.
4. Après : mêmes bancs, chiffres notés dans `docs/measures/`, puis retirer `router._keep_file_job` et les autres
   filets seulement là où la mesure le permet.
