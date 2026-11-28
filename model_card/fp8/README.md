---
license: apache-2.0
language: [fr, en]
pipeline_tag: image-text-to-text
library_name: transformers
tags: [bird, small-language-model, frugal, fp8, vllm, tool-calling, french, enterprise]
---

<p align="center"><img src="assets/bird-icon.png" width="112" alt="Bird"></p>

<h1 align="center">Bird S 4B · FP8</h1>
<p align="center"><b>Des petits modèles pour de vrais usages.</b></p>

La version compacte de **Bird S 4B**, conçue en France par **Bird Models**, pour faire tourner Bird sur votre propre
ordinateur. Mêmes capacités (mails, présentations, documents, recherche, appels d'outils, sorties JSON, images en
entrée), poids divisés par près de deux : **5,5 Go** au lieu de 9 Go.

## En une commande

```bash
curl -fsSL https://bird-s.vercel.app/install.sh | sh          # Linux, macOS
irm https://bird-s.vercel.app/install.ps1 | iex               # Windows (PowerShell)
```

L'installateur détecte votre carte graphique et choisit cette version quand elle est la plus adaptée.

## Avec vLLM

```bash
pip install vllm
vllm serve adubrou/Bird-S-4B-FP8 --max-model-len 8192 --max-num-seqs 8
```

Puis une API compatible OpenAI sur `http://127.0.0.1:8000/v1` :

```bash
curl http://127.0.0.1:8000/v1/chat/completions -H "Content-Type: application/json" \
  -d '{"model": "adubrou/Bird-S-4B-FP8", "messages": [{"role": "user", "content": "Rédige un mail de trois lignes pour décaler la réunion à vendredi 10 h."}]}'
```

Pour qui : une carte NVIDIA de 8 à 11 Go (séries RTX 30, 40 et suivantes). Au-delà, le modèle complet
[`adubrou/Bird-S-4B`](https://huggingface.co/adubrou/Bird-S-4B) ; c'est aussi lui qui sert le chat en ligne.

## Ce qui change

- Poids des grandes couches du modèle de langue en **FP8** (e4m3), par blocs de 128 × 128, activations quantifiées à
  la volée : le format FP8 natif de vLLM (`quant_method: fp8`).
- Vision, embeddings, normalisations et petits paramètres d'attention linéaire **inchangés** (bf16).
- Écart mesuré face au modèle complet : voir « Qualité » ci-dessous.

## Qualité

Mesuré face au modèle complet, sur les mêmes questions (6 demandes fixes en français et en anglais : mail, résumé,
extraction JSON, question factuelle, conseils, explication), poids **et** activations en FP8 comme vLLM les exécute :

| | Bird S 4B · FP8 |
|---|---|
| Même mot suivant que le modèle complet | **99.3 %** (277 jetons) |
| Divergence moyenne (KL) | 0.0055 |
| Réponses mot pour mot identiques | 3 sur 6 (les autres, aussi justes, varient de quelques mots) |
| Taille | 5,5 Go (modèle complet : 9 Go) |

Extraction JSON et réponse factuelle identiques ; écart moyen des poids : 2,6 %.

## Licence

Apache 2.0. Version compressée de Bird S 4B ; Bird S 4B est construit à partir d'un modèle ouvert publié sous la
même licence, dont la notice figure dans le fichier `LICENSE`.

---

**English.** Bird S 4B · FP8 is the compact version of Bird S 4B (designed in France by Bird Models) for running
Bird on your own computer: 5.5 GB instead of 9 GB, same skills. `vllm serve adubrou/Bird-S-4B-FP8`.
For NVIDIA cards with 8 to 11 GB; larger cards use the full model.
