# Réentraîner et servir Bird S 4B sur OVHcloud

Tout se passe chez OVHcloud, à Gravelines (région GRA) : génération des données par un professeur open-weight
(AI Endpoints), entraînement LoRA (AI Training), fusion et banc de contrôle dans le même job, service vLLM
(AI Deploy). Hugging Face reste le registre : les jeux de données y vont en dépôts privés (`adubrou/birds-sft-v2`),
les versions du modèle dans `adubrou/Bird-S-4B`. Le jeton Hugging Face ne part jamais chez OVH : le job lit tout
dans l'Object Storage du projet et y écrit ses résultats, qu'on rapatrie ici puis qu'on publie sur Hugging Face.

Outils :

| outil | rôle |
|---|---|
| `scripts/build_mix_v2.py` | assemble le mélange v2 (familles, déduplication, porte de contamination, rapport) |
| `scripts/ovh_pipeline.py` | `auth-check`, `prices`, `s3-creds`, `hf-pull`, `upload-data`, `smoke`, `train`, `teacher`, `status`, `logs`, `sync`, `stop`, `list`, `fetch`, `push-hf`, `ledger` |
| `scripts/ovh_train.py`, `scripts/ovh_teacher.py` | raccourcis de `ovh_pipeline.py train` et `teacher` |
| `scripts/ovh_deploy.py` | application AI Deploy (vLLM) : `create` (`--run` ou `--model-prefix`), `token`, `env`, `status`, `wait`, `smoke`, `logs`, `stop`, `start`, `delete` |
| `jobs/ovh_job.py` | dans le job : entraînement → banc ancien / nouvel adaptateur (feu vert de déploiement) → fusion → GGUF (option) |
| `birds/ovh.py` | client OVH (OAuth2, signature classique, jeton IA), S3 SigV4, prix du catalogue, garde budgétaire |

## 1. Ce que fournit le propriétaire

1. **Quota GPU AI Training.** Le projet `2d4d1472afc3479f9e61066174832f9e` affiche aujourd'hui un quota
   `{"CPU": 20, "GPU": 0}` (lu le 03/12/2026 par `auth-check`). Sans GPU, `smoke` et `train` resteront en file
   d'attente. Ouvrir un ticket au support OVHcloud : « AI Training, région GRA, 1 GPU H100 (`h100-1-gpu`) pour le
   projet 2d4d1472afc3479f9e61066174832f9e ». Un projet en crédit d'essai peut demander de passer en projet payant
   (moyen de paiement enregistré) pour débloquer les GPU ; le crédit de 200 € reste consommé en premier.
2. **Authentification.** Un compte de service OAuth2 (déjà en place dans la session : le proxy injecte l'identifiant
   et le secret, `OVH_AUTH=oauth2`). Hors session : `OVH_CLIENT_ID` / `OVH_CLIENT_SECRET`, ou les clés classiques
   `OVH_APPLICATION_KEY` / `OVH_APPLICATION_SECRET` / `OVH_CONSUMER_KEY` (`OVH_AUTH=classic`, signature calculée
   localement). Si aucune ne peut être injectée, créer un **jeton IA** : Public Cloud › AI & Machine Learning ›
   AI Dashboard › onglet Tokens › « Create a token », rôle *AI Training Operator*, région GRA, label `project=birds`
   (ou `ovhai token create bird --role ai_training_operator --label-selector project=birds`), puis `OVH_AI_TOKEN`
   et `OVH_AUTH=token` : il suffit pour les jobs et les applications, pas pour `s3-creds` ni `auth-check`.
3. **Clé AI Endpoints** (professeur) : Public Cloud › AI & Machine Learning › AI Endpoints › « Create a new API
   key ». La passer en `OVH_AI_ENDPOINTS_TOKEN` au moment de lancer `teacher` ; elle part dans les variables du job
   CPU (seul secret transmis à OVH, propre à OVH, à révoquer après la génération).
4. **À relire avant la génération à grande échelle** : les « AI Endpoints Conditions » v1.1 (usage des sorties
   pour entraîner un modèle). Les professeurs retenus sont sous Apache 2.0 (gpt-oss-120b, Mistral-Small-3.2) ;
   jamais Llama (licence qui imposerait son nom), jamais une API fermée.

Déjà fait dans la session du 03/12/2026 : utilisateur Object Storage `bird-s3` (rôle `objectstore_operator`),
clés S3 rangées en 0600 hors dépôt, datastore `BIRDS3` (type S3) enregistré pour les montages des jobs, buckets
`bird-data` et `bird-out` créés en GRA ; adaptateur v1 et banc rapatriés de Hugging Face ; données du mix v2,
banc, adaptateur v1 et archive du code envoyés dans `bird-data/v2/` (`upload-data`) ; jeu `adubrou/birds-sft-v2`
(privé) publié sur Hugging Face.

## 2. Budget (plafond 100 € pour l'entraînement, 100 € gardés pour l'inférence)

Prix lus dans le catalogue public OVHcloud (`/order/catalog/public/cloud?ovhSubsidiary=FR`, euros HT, facturation
à la minute entamée), le 03/12/2026 : AI Training H100 3,10 €/h, L40S 1,55 €/h, A100 3,00 €/h, L4 0,83 €/h,
vCPU 0,033 €/h ; AI Endpoints gpt-oss-120b 0,08 € / 0,40 € par million de tokens (entrée / sortie),
Mistral-Small-3.2 0,09 € / 0,28 €. Les lanceurs relisent ces prix au moment du lancement.

| étape | réglage | pire cas facturé |
|---|---|---:|
| Smoke (mesure du débit) | H100, timeout 45 min | 3,10 € |
| Professeur `identity` (4 000 gardés) | gpt-oss-120b, job 4 vCPU, timeout 6 h | ≈ 4 € |
| Professeur `general` (8 000 gardés) | idem | ≈ 7 € |
| Professeur `work` (4 300 gardés) | idem | ≈ 6 € |
| Entraînement + banc + fusion | H100, timeout 24 h | 75,20 € |
| **Total engagé au pire** | | **≈ 95 €** |

Le pire cas d'un job = prix × (timeout + 15 min de file et de synchronisation). La garde (`ledger.jsonl` dans
`BIRD_OVH_STATE`) additionne le pire cas de tout ce qui a été lancé depuis ce poste et refuse un lancement qui
dépasserait `--budget-eur` (100 € par défaut, professeur et entraînement confondus). Un job s'arrête de lui-même
au timeout ; l'entraînement s'arrête proprement 75 min avant (`--time-budget`) pour laisser le banc et la fusion.
L'inférence (AI Deploy) a sa propre garde (`ledger_deploy.jsonl`, 100 €) : une application n'a pas de timeout,
elle tourne jusqu'à `stop`.

## 3. Commandes, dans l'ordre

Variables communes (session Claude) :

```bash
export OVH_AUTH=oauth2 BIRD_OVH_STATE=~/.config/bird-ovh   # dans la session : le dossier ovh du scratchpad
```

1. Vérifier l'accès et le quota (lecture seule) :
   `.venv/bin/python scripts/ovh_pipeline.py auth-check`
2. Construire les familles puis le mélange (≈ 15 min, disque ≈ 2 Go) :
   ```bash
   IN=/chemin/mix_in
   .venv/bin/python scripts/build_tools_v2.py --out $IN/tools_v2
   .venv/bin/python scripts/build_work_v2.py --out $IN/work_v2
   .venv/bin/python scripts/build_tools_mix.py --out $IN/tools_mix
   .venv/bin/python scripts/gen_identity.py --out $IN/identity/identity.jsonl --n-fr 1800 --n-en 1200
   .venv/bin/python scripts/gen_guardrails.py --out $IN/identity/guard.jsonl --n 2000
   # v1 (rappel générique) : https://huggingface.co/datasets/adubrou/birds-sft/resolve/main/train.jsonl → $IN/v1/
   .venv/bin/python scripts/ovh_pipeline.py hf-pull --dest /chemin/assets   # banc du feu + adaptateur v1
   .venv/bin/python scripts/build_mix_v2.py --inputs $IN --out /chemin/mix_v2 --tokenizer tokenizer.json \
       --bench /chemin/assets/bench/bench.jsonl \
       --report docs/measures/mix-v2-2026-12-03.md --manifest-copy docs/data/mix_v2/manifest.json
   ```
3. Envoyer code, mélange, banc et ancien adaptateur dans `bird-data/v2/` :
   `.venv/bin/python scripts/ovh_pipeline.py upload-data --mix /chemin/mix_v2 --assets /chemin/assets`
   (`hf-pull --dest /chemin/assets` rapatrie d'abord l'adaptateur v1 et `bench.jsonl`). `upload-data` refuse un
   banc contre lequel le mélange n'a pas été filtré (`--bench` ci-dessus) : sinon le feu de déploiement mesurerait
   des items vus à l'entraînement.
4. Smoke (≈ 3 €, après ouverture du quota GPU) : 30 pas sur 3 000 exemples, banc de 40 items, sans fusion.
   ```bash
   .venv/bin/python scripts/ovh_pipeline.py smoke --dry-run      # relire la requête
   .venv/bin/python scripts/ovh_pipeline.py smoke
   .venv/bin/python scripts/ovh_pipeline.py logs <JOB_ID> --follow
   .venv/bin/python scripts/ovh_pipeline.py fetch --run <RUN> --dest /chemin/smoke
   ```
   Lire `run/history.json` : `tokens_per_second` est le débit réel à reporter dans `train`.
5. Professeur (optionnel mais prévu ; d'abord un essai de 50 pour mesurer le taux d'acceptation) :
   ```bash
   export OVH_AI_ENDPOINTS_TOKEN=…   # jamais dans le dépôt, jamais dans le chat
   .venv/bin/python scripts/ovh_pipeline.py teacher --family identity --n 50 --hours 1
   .venv/bin/python scripts/ovh_pipeline.py teacher --family identity --n 4000
   .venv/bin/python scripts/ovh_pipeline.py teacher --family general --n 4000   # 4 000 par spec
   .venv/bin/python scripts/ovh_pipeline.py teacher --family work
   ```
   Puis `fetch --run teacher-…`, relire un échantillon, reconstruire le mélange avec `--teacher /chemin/teacher`
   et renvoyer `upload-data`.
6. Entraînement (le gros lancement) :
   ```bash
   .venv/bin/python scripts/ovh_train.py --hours 24 --tokens-per-s <mesuré> --dry-run
   .venv/bin/python scripts/ovh_train.py --hours 24 --tokens-per-s <mesuré>
   .venv/bin/python scripts/ovh_pipeline.py logs <JOB_ID> --follow
   .venv/bin/python scripts/ovh_pipeline.py sync <JOB_ID>     # pousse les points de reprise dans bird-out en cours de route
   ```
   Le nombre d'epochs est calculé pour tenir dans le temps (2 au plus). Le job écrit dans `bird-out/runs/<RUN>/` :
   `run/adapter-best`, `run/history.json`, `bench_old.json`, `bench_new.json`, `gate.json`, `merged/` (si le feu est
   vert), `report.json`.
7. Rapatrier et publier :
   ```bash
   .venv/bin/python scripts/ovh_pipeline.py fetch --run <RUN> --dest /chemin/v2
   HF_HUB_DISABLE_XET=1 uv run --no-project --with huggingface_hub python scripts/ovh_pipeline.py push-hf \
       --src /chemin/v2/run/adapter-best --repo adubrou/Bird-S-4B --path-in-repo v2/adapter
   ```
   Le checkpoint fusionné (≈ 9 Go) reste dans `bird-out` et sert directement l'application ; `fetch --merged`
   le rapatrie quand le disque le permet.
8. Servir (budget inférence) : test de 3 h sur L40S, mise à l'échelle jusqu'à zéro.
   ```bash
   .venv/bin/python scripts/ovh_deploy.py create --run <RUN> --hours 3 --dry-run
   .venv/bin/python scripts/ovh_deploy.py create --run <RUN> --hours 3
   .venv/bin/python scripts/ovh_deploy.py token          # jeton IA limité au label app=bird-s, rangé en 0600
   .venv/bin/python scripts/ovh_deploy.py wait <APP_ID>
   .venv/bin/python scripts/ovh_deploy.py env <APP_ID>   # BIRD_BASE_URL, BIRD_MODEL, où lire BIRD_API_KEY
   .venv/bin/python scripts/ovh_deploy.py stop <APP_ID>  # à la fin du test
   ```
   Côté chat : `BIRD_BASE_URL=https://<APP_ID>.app.gra.ai.cloud.ovh.net/v1`, `BIRD_MODEL=bird`,
   `BIRD_API_KEY=<jeton IA>` (variables serveur uniquement ; le navigateur ne voit ni l'adresse ni le jeton).
   Une application en veille (STANDBY) ou en démarrage répond 503 ou une page de passerelle : le chat l'affiche
   comme « réveil » (carte calme, message renvoyé seul dès que le modèle répond), jamais comme une erreur.

## 3 bis. Déplacer le point d'inférence vers OVHcloud (modèle déjà en production)

Sans attendre le réentraînement : le checkpoint complet servi aujourd'hui est copié du registre Hugging Face vers
l'Object Storage de Gravelines, puis servi par une application AI Deploy GPU (vLLM, privée, mise à zéro quand elle
ne sert pas).

```bash
export OVH_AUTH=oauth2 BIRD_OVH_STATE=~/.config/bird-ovh
.venv/bin/python scripts/ovh_pipeline.py auth-check          # projet visible, quota GPU
.venv/bin/python scripts/ovh_pipeline.py s3-creds            # clés S3 (0600) + datastore BIRDS3, idempotent
.venv/bin/python scripts/ovh_pipeline.py hf-mirror --dry-run # fichiers retenus et taille
.venv/bin/python scripts/ovh_pipeline.py hf-mirror           # registre → bird-data/models/bird-s-4b/ (flux, reprise)
.venv/bin/python scripts/ovh_deploy.py create --model-prefix models/bird-s-4b --hours 3 --dry-run
.venv/bin/python scripts/ovh_deploy.py create --model-prefix models/bird-s-4b --hours 3
.venv/bin/python scripts/ovh_deploy.py token
.venv/bin/python scripts/ovh_deploy.py wait <APP_ID>
.venv/bin/python scripts/ovh_deploy.py smoke <APP_ID>        # une vraie complétion : 1er jeton, jetons/s
.venv/bin/python scripts/ovh_deploy.py env <APP_ID>          # BIRD_BASE_URL, BIRD_MODEL, où lire BIRD_API_KEY
```

- `auth-check` dit, quand le projet ne répond pas, quelle identité appelle et ce qu'il lui manque. Cas lu le
  09/12/2026 : le compte de service OAuth2 s'authentifie mais ne voit aucun projet Public Cloud, faute de politique
  IAM (Espace client › IAM › Politiques : identité = le compte de service, ressource = le projet Public Cloud,
  actions du produit Public Cloud). Si le projet a changé : `OVH_PROJECT_ID=<id>`.
- `hf-mirror` copie fichier par fichier, en flux (rien sur le disque, une part de 64 Mio en mémoire), et reprend où
  il s'était arrêté (même taille dans le bucket = déjà copié). Le jeton Hugging Face n'est envoyé qu'à
  `huggingface.co` : jamais à l'hôte de téléchargement vers lequel le registre redirige, jamais à OVHcloud. Un
  fichier plus court ou plus long qu'annoncé annule l'envoi : un checkpoint coupé n'a jamais l'air complet. Le dépôt
  doit contenir un checkpoint complet à sa racine (`config.json`, `.safetensors`) ; sinon la commande le dit et
  s'arrête (fusionner d'abord : `jobs/merge_job.py`, ou servir le `merged/` d'un entraînement avec `--run`).
- `smoke` envoie une vraie demande par l'accès privé de l'application, sur le gabarit du modèle, et n'affiche que
  des chiffres (codes HTTP, premier jeton, jetons par seconde), jamais le jeton ni le texte.
- Bascule du chat : les trois variables serveur de `env` (docs/DEPLOY_VERCEL.md), puis un tour réel et
  `scripts/deploy_smoke.py`. Retour arrière : § 6.

## 4. Feu vert de déploiement

Dans le job, après l'entraînement : le même banc hors ligne (`bench.jsonl`, 800 items par adaptateur) pour
l'adaptateur en production (v1) et le nouveau. Feu vert si le score global ne baisse pas de plus de 0,01 et
qu'aucune suite ne perd plus de 0,05 (`gate.json`). Sans feu vert, pas de fusion (`--merge always` la force).
Ce banc ne bloque jamais l'entraînement : il décide seulement de ce qu'on déploie.

## 5. Calendrier

| jour | étape | durée |
|---|---|---|
| J0 | ticket quota GPU ; mélange procédural construit ; données envoyées | — |
| J0 + quota | smoke | ≈ 1 h |
| même jour | professeur (3 familles, en parallèle : chaque modèle a sa propre limite de 400 requêtes/min) | 2 à 6 h |
| J+1 | mélange final + `upload-data` ; lancement de l'entraînement | 30 min |
| J+2 | fin du job (≤ 24 h), `fetch`, lecture de `gate.json`, `push-hf` | 1 h |
| J+2 | test AI Deploy 3 h, puis bascule du chat ou retour arrière | 3 h |

## 6. Retour arrière vers Hugging Face

Rien n'est supprimé côté Hugging Face : l'adaptateur v2 est publié sous `v2/`, la v1 reste à sa place. Pour
revenir à l'endpoint Hugging Face, remettre dans le chat les anciennes valeurs de `BIRD_BASE_URL`, `BIRD_API_KEY`
et `BIRD_MODEL` (docs/DEPLOY_VERCEL.md), puis `ovh_deploy.py stop <APP_ID>` (ou `delete`). Un entraînement en
cours s'arrête avec `ovh_pipeline.py stop <JOB_ID>` : la facturation cesse, le dossier `bird-out/runs/<RUN>/`
garde les points de reprise déjà synchronisés.

## 7. Sécurité

- Aucun secret dans le dépôt ni dans les journaux : tous les `--dry-run` remplacent jetons, signatures, clés S3 et
  variables sensibles par `«redacted»` (testé dans `tests/test_ovh.py`).
- Clés S3 et jeton d'application dans `BIRD_OVH_STATE` (dossier 0700, fichiers 0600).
- Le jeton Hugging Face reste sur ce poste ; l'image de base (Qwen3.5-4B, publique) est téléchargée par le job
  sans jeton.
- L'application AI Deploy est privée (`unsecureHttp: false`) ; seul le serveur du chat a son jeton.
