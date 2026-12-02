# Bird Documents — mesures (`scripts/doc_bench.py`)

Jeu fixe : `evals/documents/cases.jsonl` (5 cas au départ, 8 depuis la revue ci-dessous : facture extraite, facture avec valeurs inventées, sortie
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

## 02/12/2026 — revue : valeurs contre leur extrait, chiffres des réponses, pages courtes (avant / après)

Trois cas ajoutés au jeu fixe : `facture-extract-valeur-contredite` (le modèle donne `F-9999-999` et `99999.0` en
citant de vrais extraits de la facture), `facture-courte-extract` (facture dont chaque page n'a qu'une ligne de texte,
20 à 32 caractères), `facture-ask-chiffre-invente` (« Le total est 5 000 EUR », `found: true`, avec une citation
réelle mais sans rapport). Mêmes sorties scénarisées des deux côtés ; avant = commit d8a2796, après = cette revue
(`ground_extract` compare la valeur à son extrait, `ground_ask` vérifie les nombres de la réponse sur les pages
citées, une page PDF courte sans image est lue comme du texte).

| Mesure (8 cas, profil `documents`) | Avant | Après |
|---|---|---|
| Cas répondus | 7 / 8 (facture courte : 422) | **8 / 8** |
| Correspondance exacte des champs (extract) | 0,750 | **0,900** |
| Valeurs contredites par leur extrait gardées comme vérifiées | 2 (`/numero`, `/total_ttc`) | **0** (remises à `null`, `unverified`) |
| Facture courte : pages lues | 0 / 3 (prises pour des scans) | **3 / 3**, 3 citations vérifiées |
| `ask` : `found` juste | 1 / 2 (le total inventé passait) | **2 / 2** (`answer_unsupported`) |
| Couverture moyenne des pages (cas répondus) | 1,000 | 1,000 |
| Crédits (niveau Colibri) | 14 (7 cas) | 16 (8 cas) |

Les 5 cas d'origine gardent leurs résultats (exactitude, couverture, citations, crédits) ; seul le cas réparé lit
26 jetons d'entrée de plus (1 370 → 1 396), le texte du tour de correction ayant changé. Fichiers bruts :
`api-documents-2026-12-02-review-before.json`, `api-documents-2026-12-02-review-after.json`.

Reste à mesurer en réel (`--live`) : taux de sorties JSON valides du modèle 4B sans décodage contraint, part des
citations vérifiées, usage et crédits par tâche et niveau ; les constantes de `birds/web/api_pricing.py` seront
recalées sur ces chiffres (avant / après notés ici).
