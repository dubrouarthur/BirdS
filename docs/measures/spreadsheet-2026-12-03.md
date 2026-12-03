# Classeur (tableur) — mesures avant / après, 03/12/2026

Branche du module `birds/harness/workbook` (docs/SPREADSHEET.md). Base : f221175. Point de terminaison en ligne non
sollicité (évaluations hors ligne ; la mesure en ligne du planificateur reste à faire, `--cases live8`).

## Bancs fixes

| Mesure | Avant (f221175) | Après |
|---|---|---|
| `scripts/trigger_bench.py` total | 12463/12463 | **12509/12509** (+44 famille `workbook`, +2 `quick_actions` « Tableur ») ; toutes les autres familles inchangées |
| famille `workbook` (YES 30 / NO 14) | — | 44/44 (0 manqué, 0 faux) |
| total après fusion de la branche principale (fec4228) | 14169/14169 sur fec4228 | **14215/14215** (les mêmes +46) |
| `scripts/data_eval.py --rules` | analysis_ok 16/22, chart_ok 20/22 | 16/22, 20/22 (inchangé) |

## Opérations (`scripts/workbook_eval.py --ops`)

| Mesure | Résultat |
|---|---|
| Audit sur `classeur_ventes.xlsx` (12 défauts semés) | précision **1,0**, rappel **12/12** (cible ≥ 11/12) |
| Après « Tout corriger » | il reste le seul point qui demande l'accord (ligne en double) |
| Conservation `classeur_ventes.xlsx` | rien perdu (CF, validation, volets, graphique, tableau TPrix, nom Taux gardés) |
| Conservation `classeur_macros.xlsm` | macros gardées (`xl/vbaProject.bin`), rien perdu |
| Conservation `classeur_pertes.xlsx` | perdus et **annoncés** : 1 forme, 1 sparkline, 1 segment ; aucune perte silencieuse |
| Moteur vs valeurs calculées par LibreOffice (`formules_lo.xlsx`) | 167 identiques ; 20 écarts tous documentés (LibreOffice ≠ comportement documenté d'Excel, locale, XLOOKUP absent du LibreOffice de test) |
| Table de conformité du moteur | 201 cas fonction × cas limite + 20 formats de nombre, 100 % |

## Planificateur, règles seules (`scripts/workbook_eval.py --rules`, 50 cas de `router_data.WORKBOOK_PLAN`)

| Mesure | Résultat |
|---|---|
| intention juste, tous cas | 44/50 |
| intention juste, périmètre des règles (42 cas) | **42/42** |
| les 8 cas « modèle seul » (jointure, mise en forme conditionnelle en mots, liste, formule à écrire, renommage, « pourquoi G5 ») | 2/8 par les règles (attendu : laissés au modèle) |
| patch valide | 29/29 |
| opérations attendues | 29/29 |
| cellules exactes après application | 29/29 |
| résumé des changements juste | 29/29 |

## Navigateur (`tests/e2e/workbook.spec.js`, serveur de démonstration, 360 / 1440 × clair / sombre)

4/4 configurations OK : carte v2 avec F9 dans le diff, « Annuler », 2-3 suites ; grille (2 onglets, 3 lignes figées,
clavier jusqu'à F4 et formule `=D4*E4`, somme de sélection) ; édition J4 → v3 (348) puis annulation → v2 ;
téléchargement `classeur_ventes-bird-v2.xlsx` relu par openpyxl (F9 = 330) ; audit, feuille de synthèse v3,
graphique du CA par mois ; aucun appel tiers, aucune erreur CSP ou script, pas de défilement horizontal.

Serveur lancé avec `BIRD_RATE_LIMIT=0` (une douzaine de tours et d'appels de grille par configuration : sinon 429).
Rejoué après la fusion : 4/4 OK — c'est l'e2e qui a montré que la résolution d'un conflit dans `app.js` avait retiré
l'envoi du journal des patchs (garde ajoutée : `tests/js/workbook-app.test.mjs`).

50 000 lignes (.xlsx généré, 1,4 Mo) : ouverture 8,0 à 14,6 s selon la charge de la machine (lecture serveur comprise, openpyxl), ~1 020 nœuds dans
la grille, **0 tâche longue > 50 ms** pendant le défilement jusqu'à la fin. La cible « rendu initial < 300 ms » est
tenue côté navigateur mais pas de bout en bout : la lecture du classeur par le serveur domine (voir ROADMAP item 30).

## Budget de la charge statique

3 035 529 → 3 112 367 octets avant fusion ; après fusion de fec4228 : 3 109 809 → **3 187 220** (+77,4 ko bruts :
workbook.js, workbook-core.js, workbook.css, chargés à la première carte, plus la colonne des numéros de ligne qui
s'élargit au-delà de 9 999 lignes ; le premier écran ne charge aucun nouveau module). Plafond : mesuré + 3 500.
