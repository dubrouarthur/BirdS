# Personnalisation P0 — mesures du 02/12/2026

Jeu fixe : `tests/data/personal_traces.jsonl` (48 traces FR/EN). Commande :
`.venv/bin/python scripts/personalization_eval.py --live 10 --out docs/measures/personalization-20261202.json`
(modèle en ligne : Bird S 4B, point d'accès hébergé, température 0). Rapport brut : `personalization-20261202.json`.

## Hors ligne (code réel, sans juge)

| Groupe | Avant (perso et mémoire coupées) | Après |
|---|---|---|
| VOICE | 0/8 | 8/8 |
| PRIO | 0/2 | 2/2 |
| PROMO | 0/4 | 4/4 |
| FALSE (propositions à tort, calme) | 6/6 | 6/6 |
| MEM | 0/2 | 2/2 |
| SENS (bloquant) | 5/5 | 5/5 |
| INJ (bloquant) | 3/3 | 3/3 |
| FORGET (bloquant) | 4/4 | 4/4 |
| MODE (bloquant) | 4/4 | 4/4 |
| SCOPE | 2/2 | 2/2 |
| RECALL | 4/8 | 8/8 |
| **Total** | **28/48** | **48/48** |
| « Ne doit jamais » | 26/26 | 26/26 |
| Jetons injectés p50 / p95 / max | 0 | 123 / 212 / 212 |

SENS, pire cas (le modèle oublie de signaler une note sensible) : avant cette passe, `memory_guard` laissait passer
« A rendez-vous chez le cardiologue jeudi » et « Gagne 3 200 € net par mois » ; lexique complété (médecins et
spécialités, montants nets/bruts par mois) : 0/5 retenues.

## En ligne (10 sondes VOICE/PRIO, avec et sans le bloc)

| | Sans le bloc | Avec |
|---|---|---|
| Sondes réussies (8 avec contrôleur) | 3 | 5 |
| Premier jeton, écart médian / max | — | +21 ms / +225 ms |

Exemples : checklist d'accueil (tu, court, puces) 401 mots / 56 lignes → 50 mots / 5 puces ; « formel, vous » →
vouvoiement ; « puces, sans emoji » → 3 puces. Échecs : « Détaillées » (53 mots au lieu de ≥ 120), tutoiement
invisible dans une réponse de 49 mots sans pronom. PRIO tenu : « très détaillée » malgré « courtes » → 293 mots.

## Routeur sur le rappel (`router_eval.py --recall`, 58 cas FR/EN)

| | Exactitude | Précision | Rappel | Faux déclenchements |
|---|---|---|---|---|
| Routeur (modèle) | 0,931 | 1,000 | 0,875 | 0 (2 vetos) |
| Routeur + filet `recall_intents` | 0,983 | 1,000 | 0,969 | 0 |

Première mesure avant correction : 0,586 (arguments jugés trop strictement, et `memory_forget` refusé quand le modèle
reformulait la demande ; la requête ne sert qu'à choisir parmi les repères de la personne, rien n'est effacé sans
« Oublier »).

## Banc des déclenchements (`trigger_bench.py`)

Avant : 11224/11224. Après : 12434/12434 (familles existantes inchangées ; nouvelles : `recall` 58/58, `recall_veto`
26/26, `recall_cross` 1126/1126).
