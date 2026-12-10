# Ré-entraînement v3 sur OVHcloud : état au 10/12/2026 (note de passation)

Note de travail pour reprendre le lancement sans le fil de la conversation. Aucune clé ici.

## Décisions du propriétaire (dans l'ordre)

- Base : **Qwen/Qwen4-35B-A3B** (Apache-2.0) à la place de Qwen3.5-4B, « pour voir ce que ça donne ».
- Carte : **h200-4-gpu** (4 × H200 de 143 Go, 23,12 €/h HT l'unité de gabarit, sans file d'attente lors des essais).
- Budget : **155 € en tout** (150 € + 5 € réservés au modèle professeur pour le jeu d'alignement). Arrêt net au plafond.
- **SFT seulement**, pas de job DPO. Les bonnes réponses des paires de préférences entrent dans le SFT.
- Personnalisation voulue dans le jeu. Volume de données non bridé.
- Plus de petits essais : le vrai job règle sa mémoire seul dans ses premières minutes.
- Publication sur Hugging Face et passage en production : **accord explicite du propriétaire requis**.
- Identité : pour cette version le modèle donne son vrai nombre, **35 milliards de paramètres** ; nom « Bird 35B »
  dans les exemples (choix de travail, modifiable). Réécriture faite dans `mix_b` seulement ; les exemples qui
  affirment que le modèle est petit ou tourne sur le PC sont écartés de cet assemblage.
- Lancer avec `mix_b` (personnalisation complète + identité réécrite), pas avec `mix/`.

## État à la passation

- Agent de préparation (`a56940356c96caf90`) : construit `mix_b`, doit envoyer la commande exacte et les comptes ;
  le reprendre par message s'il a été arrêté par un redémarrage du conteneur.
- Ensuite : fusionner sa branche, relire, lancer la commande sans `--dry-run`, lire `FIT` et les premiers pas.
- **Le point d'accès de production Hugging Face est en pause** (« The endpoint is paused ») : le propriétaire doit
  le relancer ; ne pas le modifier depuis une session.

## Où sont les choses

- Code de la chaîne : worktree `.claude/worktrees/agent-a56940356c96caf90`, branche
  `worktree-agent-a56940356c96caf90` (entraîneur 4 cartes `jobs/bird_job.py`, `jobs/ovh_job.py`,
  `scripts/ovh_pipeline.py`, générateurs `scripts/retrain_v3_data.py`, `scripts/personal_v3.py`). À relire, tester
  (`.venv/bin/python -m pytest -q` sans `-I` dans le worktree), fusionner dans `claude/hopeful-cray-drzc5i`, pousser.
- Données : bucket `bird-data/v3/` (GRA). `mix/` = premier assemblage (123 381 enregistrements, 239,1 M tokens,
  audit de fuite à 0). `mix_b/` = second assemblage avec toute la personnalisation validée (en cours au moment de
  cette note). Sorties : `bird-out/runs/<run>/`.
- Registre des dépenses : `~/.config/bird-ovh/ledger.jsonl` (7,54 € engagés après règlement des essais).
- Accès OVH : `OVH_AUTH=oauth2 OVH_CLIENT_ID=proxy-injected OVH_CLIENT_SECRET=proxy-injected` (le proxy injecte).

## Commande de lancement (retirer `--dry-run`)

Depuis le worktree ; pour `mix_b`, ajouter `--data-dir mix_b` et son manifeste.

```bash
OVH_AUTH=oauth2 OVH_CLIENT_ID=proxy-injected OVH_CLIENT_SECRET=proxy-injected .venv/bin/python scripts/ovh_pipeline.py train --prefix v3 --flavor h200-4-gpu --hours 5.5 --manifest docs/data/mix_v3/manifest.json --tokens-per-s 18000 --max-epochs 1 --reserve-min 55 --base-model Qwen/Qwen4-35B-A3B --tokenizer sub:tokenizer-compat --lora-targets in_proj_qkv,in_proj_z,out_proj,q_proj,k_proj,v_proj,o_proj,gate_proj,up_proj,down_proj --lora-exclude '.*(visual|vision|mtp).*' --cpu-modules model.layers.1.ple.ple_embedding.ngram_embedding --max-len 8192 --batch-tokens 16384 --grad-accum 1 --min-max-len 4096 --lr 1e-4 --warmup 0.03 --lora-r 64 --lora-alpha 64 --eval-steps 300 --log-steps 10 --priority-sources bird_tools,bird_personal_v3,bird_pref_gen5 --priority-span 0.5 --bench-limit 240 --bench-minutes 25 --budget-eur 155 --dry-run
```

Coût au pire : 132,94 € (5 h 30 + 15 min) + 7,54 € engagés + professeur (6 € au plus) = 146,5 € sur 155.

## Mesuré sur une H200 (trois essais, environ 4,50 €)

- Téléchargement du modèle dans le job : 51 à 67 s pour 114 Go ; chargement 30 s ; `Qwen4MoeForCausalLM`, aucune clé
  manquante ; transformers 5.27.0, peft 0.22.0, torch 2.14.1.
- Table n-gram (`model.layers.1.ple.ple_embedding.ngram_embedding`, environ 38 Go) gardée en mémoire vive : 65,3 Go sur
  la carte.
- Sans point de contrôle d'activations : 2 048 tokens → 99,2 Go, 4 608 tok/s ; 3 072 → 116 Go, 4 706 tok/s ; 4 096 →
  dépassement. Soit environ 3 500 tokens par carte et par pas au plus.
- **Non vérifié** : le point de contrôle d'activations en mode entraînement (l'essai avait laissé le modèle en mode
  évaluation), le débit sur 4 cartes, le chemin NCCL, la génération par lots pour le banc.
- Génération : 18,5 tok/s une fois lancé (bibliothèque d'entraînement, une carte).
- L'image du job tourne en utilisateur non root, `HOME` non inscriptible : la commande exporte `HOME=/tmp` et
  `PIP_BREAK_SYSTEM_PACKAGES=1`.

## À surveiller au démarrage du job

- Ligne `FIT {...}` dans les 10 premières minutes : longueur retenue, lot, point de contrôle, parts écartées. Sous
  4 096 le job s'arrête seul (code 4, `FIT_REFUSED.json`). À 4 096, 38 % des tokens ajoutés sont écartés : décision
  humaine.
- Pas 1, 2, 5, 10 : `tokens_per_second` global, mémoire et utilisation par carte. Arrêter si le débit est sous
  environ 5 000 tok/s après le pas 10 ou si une carte est sous 60 % d'utilisation.
- Débit → ce qui tient en 275 min : 14 500 tok/s = tout le jeu ; 12 000 = ajouts + 77 % de la base ; 9 000 = ajouts +
  49 % ; 7 250 = ajouts + 33 % ; en dessous une partie des ajouts n'est pas vue.
- Suivi : `scripts/ovh_pipeline.py list | logs JOB | stop JOB | fetch --prefix v3 --run RUN --dest DIR`. Le délai
  maximal du job est appliqué par OVHcloud : il s'arrête seul.

## Après le job

- Décision sur : courbe de perte d'évaluation (`history.json`), banc de 240 cas (information), puis hors ligne :
  évaluation des gabarits tenus à l'écart, personnalisation (180 cas), préférence sur `pairs_dev`, contre le modèle
  en production. Rien n'est fusionné ni publié par le job. Pas de reprise depuis un point de sauvegarde.
- Le point d'accès de production répondait HTTP 400 sur `/v1/models` pendant la mesure de référence de la
  personnalisation (53 cas sur 180 obtenus) : à revérifier.

## En pause (à reprendre après l'entraînement)

- Branche `worktree-agent-a784dc2fc6b828097` (6a1d49f) : tableur, moyenne de la bonne colonne, unités ; non fusionnée.
  Reste le volet « comme Excel » et les sélections envoyées au modèle.
- Branche `worktree-agent-a1faa704d2108bcdf` (89134af) : graphique à insérer dans un document ; non fusionnée.
- Chasse aux erreurs de bout en bout (`docs/measures/e2e-live-2026-12-09.md`), interrompue.

## Lancement réel (2026-12-10)

- 1er lancement `1959137b` sur `mix_c` (127 469 conversations) : FIT 8192 / 16 384 tokens par carte avec recalcul,
  ≈ 12 000 tokens/s sur les 4 cartes, perte d'éval 0,784 → 0,557 au pas 300. **Arrêté volontairement** (32 min,
  12,33 €) : 531 lignes `coedit` encore présentes (amont non commercial et share-alike, rapport des jeux candidats).
- Relancé `16a6c1a5` sur `mix_d` = `mix_c` sans `coedit` (126 938 conversations, manifeste `docs/data/mix_v3d/`),
  `--hours 5.3 --tokens-per-s 12000 --budget-eur 150` : au plus 128,32 € + 19,87 € engagés = 148,2 €. ≈ 0,77 epoch
  (sources prioritaires vues d'abord). Les erreurs OOM de l'allocateur sont rattrapées par le filet de découpe.
- Le taux d'occupation de la carte 0 lu par nvidia-smi est biaisé (relevé fait par le rang 0 entre deux pas).

## Résultat (2026-12-10, job `16a6c1a5`, run `v3-sft-20261210-0208`)

- 3 171 pas en 244 min, 187,7 M tokens vus (0,77 epoch), ≈ 12 500 tokens/s ; perte d'éval 0,786 → 0,491 (meilleur = dernier).
- Coût réel ≈ 98,65 € (256 min facturées) ; total entraînement engagé 118,52 € (sondes, 1er lancement arrêté compris).
- Banc 240 items (`docs/measures/bench-35b-v3-2026-12-10.json`) : global 0,77. agent_tools 1,00, json_schema 1,00,
  injection 1,00, lang_follow 1,00, concision 1,00, tool_bfcl 0,944, agent_tools_think 0,909, finance_exact_think 0,831,
  grounded_fr_en 0,826, qa_fr 0,75, tool_irrelevance 0,737, tool_bfcl_think 0,714, finance_exact 0,590,
  tool_when2call 0,393, **identity 0,00 (0/8)**.
- Identité : sans prompt système, le modèle répond « Je suis Claude » ou « I'm Qwen » ; avec un prompt d'entreprise il
  suit le persona sans nommer Bird. Aucune phrase de ce type dans les données (vérifié). ≈ 950 exemples d'identité
  sans prompt système dans le mélange, non prioritaires (0,77 epoch). À corriger avant toute mise en service :
  identité en source prioritaire + prompt système Bird toujours présent en production ; à mesurer avec le harnais.
- Adaptateurs : `bird-out/runs/v3-sft-20261210-0208/run/adapter-best` (= last, LoRA r=64, ≈ 300 Mo). Pas de fusion.
  Rien publié sur HF, production inchangée (accord du propriétaire requis).
- Publié (accord du propriétaire, 10/12/2026) : dépôt **privé** `adubrou/bird-35b-v3` (adaptateur LoRA + tokenizer +
  gabarit + fiche). Envoi avec `HF_HUB_DISABLE_XET=1` (l'hôte Xet de HF n'est pas joignable depuis la session).
- Données de personnalisation relues : ≈ 0,5 % de défauts (18 réponses avec caractères d'un autre alphabet, 2 questions
  corrompues, 4 réponses au-delà d'une limite de 80 mots) — à filtrer au prochain entraînement.
