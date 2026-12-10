# Documents en plusieurs tours : corrections du 10/12/2026

Base de référence : `docs/measures/docs-sessions-live-2026-12-10-baseline.json` (Bird 35B en direct, 9 sessions,
29 tours, 187 appels au modèle) : 12 tours réussis, 49 / 81 vérifications, 17 tours restés dans le chat,
5 livrables écrits dans le chat, 8 titres dupliqués, 8 tours avec emplacements du format, 6 / 6 questions gardées.

## Mesure en direct « après » : non faite

Le point d'accès de Bird 35B était en pause pendant la mesure (« The endpoint is paused, ask a maintainer to restart
it » sur `/v1/models` et `/v1/chat/completions`, 10/12/2026 12:49). La relance prévue, avec le même jeu fixe :

    BIRD_BASE_URL=…/v1 BIRD_MODEL=bird-35b BIRD_SERVED_MODEL=bird-35b BIRD_API_KEY=… \
        .venv/bin/python scripts/docs_session_eval.py --label after --only s7-cours,s8-cv-lettre,s1-rapport,s3-budget \
        --json out/docs_after.json --out out/docs_after/

(s7 et s8 : 27 appels dans la base ; s1 et s3 : 60 ; à répartir sur deux passes pour rester sous ~60 générations par
passe). Cibles : chemins « chat » 17 → ≤ 6 (les questions), `written_in_chat` 5 → 0, s1-t3 sans titre dupliqué,
s1-t4 avec un fichier .docx, s3-t3 sans « sécurité » dans la réponse.

## Ce qui est mesuré sans le modèle

**Rejeu des décisions du routeur enregistrées** (`run.log`, `run2.log` de la base) dans le nouveau plan du canevas :

| tour | décision enregistrée | avant | après |
|---|---|---|---|
| s7-t1 « Rédige un cours complet … » | `office` (document) | chat | canevas document (`router_create`) |
| s7-t3 « Ajoute un sommaire au début du document » | `office` | chat | canevas, fait depuis la demande précédente (`prior`) |
| s8-t1 « Fais-moi un CV … » | aucun module | chat | chat : le catalogue apprend désormais le CV ; à remesurer |
| s1-t4 « Exporte-le en .docx. » | `canvas: edit` | patch sans changement, pas de fichier | `deliver` existe et est appris (2 exemples) ; à remesurer |
| s3-t3 « Mets en rouge les écarts … » | `canvas: edit` | read_page bloqué → « accès bloqué par la sécurité » | outils web retirés sur une modification sans recherche ; une non-adresse n'est plus un refus de sécurité |
| s6-t2, s4-* (fichier joint) | — | chat | inchangé (le fichier joint garde son propre chemin) |

**Gardes, sur les sorties enregistrées** (tests unitaires sans réseau) :

- s1-t3 : une section réécrite sous son titre (`@after` + « ## Introduction ») devient le remplacement de cette
  section, un sous-titre réécrit en section est refusé : 7 → 7 sections au lieu de 7 → 9
  (`tests/test_canvas_patch_scope.py`).
- s1-t1 / s2-t1 : « Capacité installée: <nombre> » et « chez <entreprise>. » : la phrase entière tombe, 0 fuite
  (`placeholders.leaks`), plus de « chez . » ; pas d'indice de graphique sans chiffre
  (`tests/test_canvas_placeholders_inner.py`).
- s1-t2 : « 480 MW », « 1,7 TWh » sans source → « à compléter » (4 cellules), années et noms gardés
  (`tests/test_canvas_figures_units.py`).
- s3-t2 : la réponse de Bird 35B à la grille Excel (`=C2/B2-1 … =C4/B4-1`, `=SUM(B2:B3)`) est relue en formules
  dans la convention du panneau (`=C1/B1-1`, `=SUM(B1:B2)`) (`tests/test_canvas_sheet_grid.py`).
- s3-t1 : « Prévu (€) » → format `#,##0 "€"`, total compris (`tests/test_xlsx_currency.py`).
- s2-t4 : `@notes` ne change que les notes, la diapositive est identique octet pour octet
  (`tests/test_canvas_patch_scope.py`).

## Non-régression

- `scripts/trigger_bench.py` : 36397 / 36397 avant et après.
- `scripts/canvas_4b_fingerprint.py --check` : ok (Bird S 4B inchangé à l'octet près).
- Captures « deliver » (démo, flux du second tour remplacé par l'événement et la phrase du serveur) : 1280 et
  360 px, clair et sombre ; le panneau s'ouvre sur la version affichée, le .docx est téléchargé (106 425 octets,
  6 titres relus par python-docx), 3 suites, pas de défilement horizontal, aucune erreur de page.
