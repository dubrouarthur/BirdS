---
license: apache-2.0
language: [fr, en]
pipeline_tag: image-text-to-text
tags: [bird, small-language-model, frugal, gguf, llama.cpp, ollama, lm-studio, french, enterprise]
---

<p align="center"><img src="assets/bird-icon.png" width="112" alt="Bird"></p>

<h1 align="center">Bird S 4B · GGUF</h1>
<p align="center"><b>Des petits modèles pour de vrais usages.</b></p>

**Bird S 4B**, conçu en France par **Bird Models**, au format GGUF : pour faire tourner Bird sur un ordinateur
personnel, avec une petite carte graphique ou sans carte du tout (Windows, Mac, Linux ; NVIDIA, AMD, Intel, puces
Apple ou simple processeur). Mails, présentations, documents, recherches, appels d'outils, sorties JSON ; images en
entrée avec le fichier de vision.

| Fichier | Taille | Pour qui |
|---|---|---|
| `Bird-S-4B-Q4_K_M.gguf` | 2,7 Go | le choix recommandé : cartes de 4 à 8 Go, portables, Mac |
| `Bird-S-4B-Q5_K_M.gguf` | 3,1 Go | un cran plus fidèle, si la carte a un peu de marge |
| `Bird-S-4B-Q8_0.gguf` | 4,5 Go | au plus près du modèle complet, si la place le permet |
| `mmproj-bird-s-4b-f16.gguf` | 0,7 Go | la vision (images en entrée), avec l'un des deux |

## En une commande

```bash
# llama.cpp : une API compatible OpenAI sur http://127.0.0.1:8080/v1
llama-server -hf adubrou/Bird-S-4B-GGUF:Q4_K_M --jinja -ngl 99 -c 8192

# Ollama
ollama run hf.co/adubrou/Bird-S-4B-GGUF:Q4_K_M
```

LM Studio : cherchez `adubrou/Bird-S-4B-GGUF`, téléchargez `Q4_K_M`, puis « Load ». Bird local
(`irm https://bird-s.vercel.app/install.ps1 | iex` sous Windows) se branche dessus tout seul.

## Qualité

Mesuré face au modèle en pleine précision, même moteur (llama.cpp), sur 24 blocs d'un texte français fixe ; Q4_K_M et
Q5_K_M quantifiés avec une matrice d'importance calculée sur un autre texte français :

| Fichier | Taille | Même mot suivant | Divergence (KL) | Perplexité |
|---|---|---|---|---|
| Q8_0 | 4,5 Go | **97,6 %** | 0,0013 | +0,08 % |
| Q5_K_M | 3,1 Go | 93,5 % | 0,012 | +0,8 % |
| Q4_K_M | 2,7 Go | 88,7 % | 0,029 | +1,4 % |

Vérifié avec `llama-server` (Q4_K_M) : mail en français, extraction JSON conforme au schéma, appel d'outil correct.

## Licence

Apache 2.0. Version compressée de Bird S 4B ; Bird S 4B est construit à partir d'un modèle ouvert publié sous la
même licence, dont la notice figure dans le fichier `LICENSE`.

---

**English.** Bird S 4B (designed in France by Bird Models) in GGUF, for personal computers with a small graphics card
or none: `llama-server -hf adubrou/Bird-S-4B-GGUF:Q4_K_M --jinja`, `ollama run hf.co/adubrou/Bird-S-4B-GGUF:Q4_K_M`,
or LM Studio. Q4_K_M (2.7 GB) is the recommended file; Q8_0 (4.5 GB) is closest to the full model.
