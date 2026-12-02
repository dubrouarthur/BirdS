# Bird Documents — mesures (`scripts/doc_bench.py`)

Jeu fixe : `evals/documents/cases.jsonl` (5 cas : facture extraite, facture avec valeurs inventées, sortie
réparée, contrat de 14 pages interrogé sur sa page 13, résumé avec un point clé sans page lue). Les sorties du
modèle sont **scénarisées** dans chaque cas : le banc mesure le harnais (lecture par pages, couverture, vérification
des citations, réparation, crédits), pas la qualité du modèle. Les chiffres du modèle réel viendront de
`--live`, hors bac à sable, et seront ajoutés ici avant toute promotion d'`extract`.

## 02/12/2026 — profil `documents` (avant / après)

Changement mesuré : `birds/harness/config.py` `DOCUMENTS_PROFILE`, `max_result_chars` 6 000 → 12 000 et
`max_context_chars` 24 000 → 32 000 pour les seules routes documents de l'API (`/api/chat` inchangé).

| Mesure | Avant (6 000 / 24 000) | Après (12 000 / 32 000) |
|---|---|---|
| Cas répondus | 5 / 5 | 5 / 5 |
| Correspondance exacte des champs (extract) | 0,833 | 0,833 |
| Sorties valides du premier coup / réparées | 2 / 1 | 2 / 1 |
| Couverture moyenne des pages | 0,943 | **1,000** |
| Contrat 14 pages : couverture | 0,714 (pages 11-14 coupées) | **1,000** |
| Contrat 14 pages : réponse trouvée et citée | non (`found: false`, page 13 non lue) | **oui**, citation vérifiée |
| Crédits (5 cas, niveau Colibri) | 10 | 10 |

Lecture : avec le budget du chat, le résultat de `read_file` du contrat est tronqué ; la page 13 n'est pas lue, la
citation du modèle ne peut pas être vérifiée et l'API répond honnêtement `found: false` avec une couverture
partielle. Avec le profil `documents`, la fenêtre tient entière. La correspondance exacte de 0,833 vient des cas
« inventé » et « réparé » : l'IBAN inventé est remis à `null` (non vérifié), c'est le comportement voulu.

Fichiers bruts : `api-documents-2026-12-02-before.json`, `api-documents-2026-12-02-after.json`.

Reste à mesurer en réel (`--live`) : taux de sorties JSON valides du modèle 4B sans décodage contraint, part des
citations vérifiées, usage et crédits par tâche et niveau ; les constantes de `birds/web/api_pricing.py` seront
recalées sur ces chiffres (avant / après notés ici).
