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

## Revue adverse (fichiers réels désordonnés, injection, valeurs Excel, faux déclenchements)

Reproduit puis corrigé, chaque point avec un test (`tests/test_workbook_review.py`, 26 cas : 18 échouaient avant) :

| Constat | Avant | Après |
|---|---|---|
| En-tête de groupe fusionné (« Période / Montants ») au-dessus du vrai en-tête | région A2:C5, « Date, Région… » pris pour des valeurs, colonnes D-F perdues | région A3:F9, 6 colonnes typées, total ligne 9 |
| Une ligne vide dans les données | le tableau coupé en deux, total non vu | une seule région (deux tableaux séparés par une ligne vide restent deux) |
| Cellule CSV `=HYPERLINK("http://…")`, `=1+1` | devenue **formule active** dans le .xlsx exporté | gardée en texte (`Text`, `data_type="s"`), jamais calculée |
| Texte « =… » saisi en texte dans Excel | calculé par Bird, réécrit en formule au tri | texte, conservé au tri, au remplissage, à l'éclatement |
| Résultat de requête écrit (`-x`, `+33 6 12`) | apostrophe visible ajoutée (« '-x ») | valeur exacte, en texte |
| Export CSV d'une cellule « =… » | injection CSV à l'ouverture dans un tableur | préfixée « ' » (OWASP), les nombres négatifs intacts |
| CSV : colonne de dates avec « Total » en bas | dates laissées en texte (4/5 < 90 %) | dates typées sur les lignes de données, total en nombre |
| `=0.1+0.2=0.3` | FAUX | VRAI (comparaison sur 15 chiffres, comme Excel) |
| `=1E+300*1E+300` | `inf` | `#NOMBRE!` |
| `=TEXTE(1234,5;"# ##0,00")` (format saisi en français) | « 1234 , » | « 1 234,50 » |
| Tri `by: [{col, order: "desc"}]` (clé inconnue) | ignorée : tri croissant silencieux | refusé (`PatchError`) |
| Règles, fichier joint : « corrige la formule chimique de l'eau », « explique la formule E=mc2 », « convertis 3 euros en dollars », « supprime les doublons de cette liste : … », « fige ce moment dans un poème », « corrige les erreurs de mon texte », « fix the errors in my email » | 5 déclenchaient le classeur | 0 (garde-fou des règles ; le modèle décide toujours) |

Banc des déclenchements : 14215/14215 → **14228/14228** (famille `workbook` 44 → 57 cas, 30 OUI / 27 NON, 0 manqué,
0 faux ; « tableau de bord », « table de multiplication », « tableau de Monet » ajoutés en garde, avec et sans
fichier). `workbook_eval --rules --ops` inchangé (42/42 dans le périmètre des règles, 29/29 patchs exacts, audit
12/12 précision 1,0). pytest (`-n 6`, sans `test_core.py`) : 7005 réussis, 1 échec connu du bac à sable
(`test_quota_api::test_never_on_the_endpoint_of_the_user`). ruff propre. node --test 477/477.
e2e `workbook.spec.js` 4/4 fonctionnel ; 50 000 lignes : ouverture 12,1-12,6 s, 1 022 nœuds ; desk-light a vu 1 à 5
tâches longues pendant le défilement sur deux passages (0 en desk-dark) — la lecture openpyxl du serveur tourne sur
la même machine pendant ce temps : à surveiller, non corrigé. Captures regardées : carte 360 sombre, grille 360 clair.
Accessibilité : la flèche avant → après du diff est annoncée (`role="img"` + libellé).
