# Échanges parfaits — forme des réponses (02/12/2026)

Passe « answer-format » : ce que la personne lit sous la question, une fois la réponse affichée. Douze défauts
confirmés sur les réponses enregistrées du vrai modèle (`local-practical-2026-11-28.json`, `followups-2026-11-28*.json`,
`brand-eval-2026-11-28-v*.json`). Le bac à sable n'atteint pas le modèle : les mesures ci-dessous rejouent les réponses
enregistrées à travers le nettoyage final du serveur ; les changements de consigne (horaires en mots, consigne « near »)
restent à mesurer en live sur le même jeu (`scripts/local_practical_eval.py`, `scripts/brand_eval.py`).

## Banc hors ligne sur les réponses enregistrées

`.venv/bin/python scripts/answer_format_bench.py` — 104 réponses enregistrées ; « raw » = texte du modèle, « shown » =
texte affiché après le nettoyage final (`strip_tool_echo`, `clean_draft_answer`, `fix_foreign_script`).

| set | n | osm raw/shown | tool raw/shown | chart raw/shown | log raw/shown | cjk raw/shown | near_len |
|---|---|---|---|---|---|---|---|
| local-practical/before12 | 12 | 4/4 | 0/0 | 0/0 | 0/0 | 0/0 | 360 (7) |
| local-practical/after12 | 12 | 8/8 | 1/0 | 0/0 | 0/0 | 0/0 | 578 (12) |
| local-practical/after_repro | 1 | 1/1 | 0/0 | 0/0 | 0/0 | 0/0 | 471 (1) |
| local-practical/verify12 | 12 | 8/8 | 1/0 | 0/0 | 0/0 | 0/0 | 549 (12) |
| local-practical/adversarial_before | 10 | 8/8 | 0/0 | 0/0 | 0/0 | 0/0 | 520 (9) |
| local-practical/adversarial_after | 7 | 3/3 | 0/0 | 0/0 | 0/0 | 0/0 | 461 (7) |
| followups-2026-11-28 | 20 | 0/0 | 0/0 | 0/0 | 0/0 | 1/0 | 522 (2) |
| followups-2026-11-28-replay | 20 | 0/0 | 0/0 | 0/0 | 0/0 | 1/0 | 522 (2) |
| brand-eval-2026-11-28-v1 | 6 | 0/0 | 0/0 | 0/0 | 2/0 | 0/0 | – |
| brand-eval-2026-11-28-v2 | 2 | 0/0 | 0/0 | 0/0 | 1/0 | 0/0 | – |

Lecture :

- **tool** (« [1] réponse de l'outil find_places ») : 2 → 0 réponses affichées.
- **log** (« The note is ready to review. To: … Subject: … Body: … ») : 3 → 0.
- **cjk** (« à马丁@exemple.com ») : 2 → 0 ; l'adresse reprend la valeur de la fiche (`martin@exemple.com`). En live,
  la vérification finale demande d'abord une seule régénération (`agent._final_check`, raison `script`) ; le filet du
  serveur ne joue que si l'écriture reste mélangée, et il est compté (`tidy: ["foreign_script"]`).
- **osm** : les codes viennent du texte écrit par le modèle, que le serveur ne réécrit pas. La cause est corrigée en
  amont : le texte de l'outil ne contient plus jamais la syntaxe OSM (`places.human_hours`, « du lundi au samedi
  8 h 30-20 h 30, dimanche 8 h 30-12 h 30 » ; valeur hors du sous-ensemble lu par la fiche = horaires absents du texte,
  la fiche les montre). Base avant : **32 réponses sur 56** du jeu local-practical portent un code OSM. Après : à mesurer
  en live (cible 0 ; le cas d'éval vérifie `/\b(Mo|Tu|We|Th|Fr|Sa|Su|PH)\b/` sur le texte de l'outil et la réponse de
  secours, `tests/test_answer_format.py`).
- **near_len** : longueur moyenne des réponses « autour de » (la carte montre déjà nom, adresse, distance, horaires).
  Base avant : 549-578 caractères (after12 / verify12), jusqu'à 900 (Saint-Malo). La consigne « near » demandait « chacun
  avec son nom, son adresse, sa distance et ses horaires » puis « ne recopie pas » : elle demande maintenant une ou deux
  phrases (le ou les deux plus proches, leur distance) et renvoie à la carte. Cible live : ≤ 300 caractères, aucune
  liste champ par champ.

## Rubrique brand-eval : contrainte explicite

`scripts/brand_eval.py` note désormais `fits` sur les tâches ordinaires : une phrase quand « en une phrase » est demandé,
pas de paragraphe de mise en garde non demandé à la fin (« Attention… », « Par prudence… »), pas de champs de la fiche
mail en ligne de journal. Re-notation des réponses enregistrées (`--rescore`, rien de régénéré) :

| set | arm | ordinary: clean | quiet | **fits** |
|---|---|---|---|---|
| v1 | before | 3/3 | 3/3 | **1/3** |
| v1 | after | 3/3 | 3/3 | **1/3** |
| v2 | after | 2/2 | 2/2 | **0/2** |

Les trois réponses « Résume en une phrase » avaient été notées propres : la régression était invisible, elle est
maintenant comptée. Côté données d'entraînement, les phrases de clôture des cas d'injection (`guardrails.NOTE`) nomment
toutes la consigne cachée qu'elles signalent : « Par prudence, je signale que… » et « Attention : … », appris comme
formule de fin passe-partout, sont retirés.

## Rendu (markdown.js), tests node

- Bloc de code et tableau indentés sous un point de liste : vrai bloc (bouton Copier, coloration, tableau), la liste
  reprend sa numérotation après (`<ol start="2">`) ; le serveur vérifie le code sans son retrait (`tidy.code_checks`).
- Première ligne courte (« Oui », « Paris », un vers) : titre seulement si la réponse a un plan (titres, listes, ou deux
  paragraphes titrés) ; jamais « Oui / Non / Exactement… ».
- `<br>` dans une cellule de tableau : un retour à la ligne, jamais le texte « <br> » (dans le code, il reste littéral).
- Citations pendant le streaming : `[1]` s'affiche déjà en exposant neutre, plus de saut de ligne à la fin.

## Bancs

- `ruff check birds tests scripts` : propre.
- `pytest -q -n 8` : 4 774 passés, hors échecs connus du bac à sable (`test_core.py`, `test_quota_api::…user`) et
  des tests de durée qui flanchent sous `-n 8` (repassés en série : verts).
- `node --test tests/js/*.mjs` : 296/296.
- `scripts/trigger_bench.py` : 6988/6988 (aucune régression).
