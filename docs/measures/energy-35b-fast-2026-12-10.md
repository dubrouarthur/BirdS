# Énergie de Bird 35B Fast, mesurée sur son serveur — 10/12/2026

Demande du propriétaire (10/12/2026) : « corrige l'énergie […] sur le fast ». Avant : aucun chiffre pour Bird 35B Fast
(« Estimation à venir », `energy_method: null` sous chaque réponse). Données brutes :
`docs/measures/energy-35b-fast-2026-12-10.json` (les `timings` de llama.cpp de 6 requêtes, sans cache).

## En bref (FR)

- **Bird 35B Fast a ses propres chiffres** : ≈ **0,46 Wh pour 1 000 jetons écrits** (fourchette 0,27 à 1,7) et
  ≈ **0,023 Wh pour 1 000 jetons lus** non cachés (0,022 à 0,66), service complet (carte × 1,43 machine hôte × PUE 1,15),
  le même périmètre que Bird 35B et Bird S 4B.
- **Temps carte mesuré** (horloges de llama.cpp, réseau exclu) : 5,37 ms par jeton écrit (5,34 à 5,63) ;
  0,113 ms par jeton lu sur un prompt de 5 900 jetons (un tour de chat en lit 4 000 à 6 000) ; 1,9 à 2,2 ms sur un
  prompt de 34 à 42 jetons (coût fixe : la borne haute).
- **Puissance** : pas de mesure publiée du décodage sur cette carte (NVIDIA RTX PRO 6000 Blackwell Server Edition,
  600 W max). On reprend la part du TDP mesurée en décodage sur H200 (137 à 300 W sur 700 W, 31 % au centre) : 189 W au
  centre, 117 W en bas, les 600 W entiers en haut. Pré-remplissage : 75 % du TDP (450 W), 600 W en haut.
- **Plus cher par jeton que Bird 35B (0,28)** : Fast sert une requête à la fois (`--parallel 1`) ; la carte entière
  travaille pour un seul tour, sans lot à partager. En contrepartie, il répond vite (premier jeton ≈ 0,2 à 0,4 s,
  ≈ 186 jetons/s).

## Summary (EN)

Bird 35B Fast now has its own figures: ≈ 0.46 Wh per 1,000 tokens written (0.27–1.7) and ≈ 0.023 Wh per 1,000 uncached
tokens read (0.022–0.66), whole service. Measured GPU time with llama.cpp's own clocks (network excluded): 5.37 ms per
output token, 0.113 ms per input token on a 5,900-token prompt. Power: the H200's measured decode share of TDP applied to
this card's 600 W (189 W central), full TDP for the high bound; prefill 75 % of TDP. Higher per token than Bird 35B
because it serves one request at a time.

## Calcul

| | temps carte / 1 000 jetons | puissance | hôte × PUE | Wh / 1 000 |
|---|---|---|---|---|
| écrits, centre | 5,37 s | 189 W | 1,43 × 1,15 | 0,46 |
| écrits, bas | 5,34 s | 117 W | 1,43 × 1,09 | 0,27 |
| écrits, haut | 5,63 s | 600 W | 1,43 × 1,25 | 1,68 |
| lus, centre | 0,113 s | 450 W | 1,43 × 1,15 | 0,023 |
| lus, bas | 0,113 s | 450 W | 1,43 × 1,09 | 0,022 |
| lus, haut | 2,2 s | 600 W | 1,43 × 1,25 | 0,66 |

## Sources

- NVIDIA RTX PRO 6000 Blackwell Server Edition (600 W max) :
  https://www.nvidia.com/en-us/data-center/rtx-pro-6000-blackwell-server-edition/
- Power capping in LLM decode, H200 (2026) : https://arxiv.org/abs/2605.11999
- The xPU-athalon, prefill power (2026) : https://arxiv.org/abs/2604.10852
- Google, AI inference at scale (2025) : https://arxiv.org/abs/2508.15734
- AWS, data-centre PUE (2024) : https://aws.amazon.com/sustainability/data-centers/
