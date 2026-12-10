# Lot Moonshot A : vérificateur d'appels d'outils (10/12/2026)

Lot A du plan d'étude des dépôts MoonshotAI : une porte qui contrôle les appels d'outils par route et par build de
service. L'idée vient de K2-Vendor-Verifier. On n'en a copié aucun code, car le dépôt n'a pas de licence ; aucun code
tiers n'est donc réutilisé, et il n'y a rien à ajouter à NOTICE.

Mesures complètes (FR puis EN) : [`toolcall-verify-35b-fast-2026-12-10.md`](toolcall-verify-35b-fast-2026-12-10.md).

| | Avant (mini-banc, n = 12) | Après (banc gelé, n = 40, 39 vrais outils) |
| --- | --- | --- |
| F1 raw / chat | 1,00 / 1,00 | 0,982 / 0,982 (1 recherche web sur « capitale de l'Australie ») |
| Schéma avant réparation, raw / chat natif | 0,875 / 1,00 | 0,862 / 1,000 |
| Schéma après réparation | 1,00 / 1,00 | 1,000 / 1,000 |
| Mal formées | 0 | 0 |
| Valeurs pièges gardées | — | 15 / 15 sur chaque route |
| Stabilité (2ᵉ passe, 12 demandes) | — | mêmes outils et arguments 24 / 24 |
| Porte `--compare` | — | OK |

Ce lot ne change aucun comportement : seulement de nouveaux fichiers (script, jeu, tests, mesures). `trigger_bench.py`
reste identique.

**EN.** Batch A of the Moonshot study is a per-route, per-build tool-call gate, inspired by K2-Vendor-Verifier (ideas
only, no code, so nothing to add to NOTICE). The 35B Fast run on the frozen 40-ask set gives F1 0.982 on both
routes. Schema accuracy before repair is 0.862 raw and 1.000 for llama.cpp's native calls; after repair it is 1.000
on both routes. Malformed outputs: 0. Trap values kept: 15 / 15. The stability pass is identical (24 / 24), and the
gate passes. See the full measure linked above.

**Reprise (10/12/2026).** La mesure ne note plus l'hôte du service, seulement une empreinte courte (`endpoint_id`,
12 caractères de SHA-256) : on compare toujours deux builds sans écrire où le modèle tourne. Vérification rapide après
reprise (2 demandes × 2 routes, 35B Fast) : F1 1,00, schéma après réparation 1,00, 0 sortie mal formée sur chaque route.

**EN.** On resume the measure stores a short endpoint fingerprint instead of the host. A quick check (2 asks × 2
routes) gives F1 1.00, schema after repair 1.00 and 0 malformed outputs on each route.
