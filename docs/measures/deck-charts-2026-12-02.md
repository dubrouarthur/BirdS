# Graphiques des présentations et des documents — mesure du 02/12/2026

Demande du propriétaire : « il faut pouvoir intégrer de beaux graphes dans les prez et les documents, mais logiques et
avec du sens ». Règles et architecture : [CHARTS.md](../CHARTS.md) § Présentations et documents.

## Ce que l'audit a trouvé (HEAD b2c7a67)

- **Graphique inventé sous une fausse source** : `::: chart source="INSEE"` écrit par le modèle, chiffres inventés,
  gardé et affiché « Source : INSEE » (le contrôle des chiffres ne regardait que les graphiques sans source), et le
  chemin progressif n'appelait pas `figures.check`.
- **Aucune règle de sens dans le canevas** : camembert de 12 parts, camembert d'années, ligne « Total » à côté de ses
  parts, courbe à travers T1…T4, %, € et nombres sans unité sur une même échelle ; type deviné par une regex.
- **Fichiers Office** : un graphique aux chiffres du modèle (« non vérifié » dans le chat) entrait dans le .pptx /
  .docx sans le dire ; la source d'une série Eurostat / Banque mondiale disparaissait (ni source ni licence) ; les
  séries lues dans les puces ou les tableaux du modèle étaient tracées sans contrôle.
- **Rendus divergents** : barres horizontales dans le .pptx mais jamais dans l'aperçu, axe de courbe différent,
  aucune échelle au-delà de 16 points dans l'aperçu, une valeur manquante dessinée comme un zéro.
- **Accessibilité** : `aria-label` coupé à 300 caractères, pas de tableau des données, pas de `descr` sur le
  graphique .pptx, `descr` réduit au titre dans le .docx ; couleurs de séries < 3:1 sur fond blanc (B7C6E8 1,71:1,
  5EEAD4 1,48:1, F2C9A0 1,51:1, B9D8B0 1,51:1…) ; texte de ~6 px dans un document lu à 360 px.

## Banc fixe (hors ligne, déterministe)

`scripts/bench_deck_charts.py`, lancé par `scripts/trigger_bench.py` (familles `deck_chart_sense`,
`deck_chart_stats`, `deck_chart_office`, `deck_chart_plan`) :

- 19 sorties du rédacteur sur des sujets chiffrés (FR / EN, decks et documents) rejouées par le vrai chemin
  progressif (`dsl.parse` → `progressive.check_figures` → `turn.finish_doc` → contrôles finaux) : 15 doivent donner
  un graphique qui passe le garde-fou, 1 un tableau (unités mélangées), 3 aucun graphique (chiffres que personne n'a
  donnés, dont 2 sous une source tapée par le modèle) ;
- 2 séries officielles (Eurostat, Banque mondiale) posées par le planificateur : source **et licence** affichées ;
- 3 cas de fichiers Office : graphique du modèle exclu, source + licence dans le .pptx et dans le .docx ;
- 6 plans (sortie structurée du planificateur, champ `chart_type`) : le choix du modèle gardé quand il va avec la
  série, corrigé pour un faux déclenchement connu (camembert d'années, courbe à travers des pays).

Le garde-fou (`chartsense.guard`) vérifie sur le graphique final : un type qui va avec les données, pas de
camembert de plus de 5 parts ni d'années, pas de ligne Total, 4 séries au plus, barres depuis zéro, barres
horizontales pour des libellés longs, un titre, ce qu'il faut retenir (calculé), une ligne de source.

| Mesure | Avant (b2c7a67) | Après |
| --- | --- | --- |
| Rédacteur : cas conformes | 1 / 19 | **19 / 19** |
| Séries officielles avec source + licence et garde-fou | 0 / 2 | **2 / 2** |
| Fichiers Office conformes | 0 / 3 | **3 / 3** |
| Plans (`chart_type`) conformes | 0 / 6 | **6 / 6** |
| Decks / documents sur données portant un graphique valide | 0 / 17 (0 %) | **17 / 17 (100 %)** |
| Graphiques affichés qui passent le garde-fou | 0 / 17 (0 %) | **15 / 15 (100 %)** |
| … dont forme seule (hors titre-message et source) | 9 / 17 (53 %) | **15 / 15 (100 %)** |
| Graphiques inventés affichés | 2 | **0** |
| Unités mélangées tracées sur une échelle | 1 | **0** |

Raisons d'échec avant : pas de phrase à retenir 17, pas de source 15, camembert 3 (12 parts, années, 6 parts),
illisible à 360 px 2 (libellés longs, 10 catégories en barres verticales), courbe à travers des trimestres 1, ligne
Total 1, 6 séries 1. Après : aucune.

« Avant » = le même script sur une copie de b2c7a67 (avec `chartsense.py` copié pour le seul garde-fou, sans effet
sur le code mesuré). 17 graphiques affichés avant (dont 2 inventés et 1 aux unités mélangées), 15 après : les 3 qui
ne devaient pas en être ne le sont plus.

## Tests et bancs du dépôt

| | Avant | Après |
| --- | --- | --- |
| `pytest -q -n 8 --ignore=tests/test_core.py` | 6332 passed, 1 failed (`test_quota_api::test_never_on_the_endpoint_of_the_user`, connu du bac à sable), 48 skipped, 19 xfailed | 6356 passed, 2 failed (le même `test_quota_api` ; `test_web::test_installer_never_runs_two_models_on_the_card`, aléa connu de `-n 8`, 10/10 seul), 48 skipped, 19 xfailed |
| `node --test tests/js/*.mjs` | 435 / 435 | 440 / 440 (+ `deck-charts.test.mjs`) |
| `ruff check birds tests scripts` | propre | propre |
| `scripts/trigger_bench.py` | 12463 / 12463 | 12493 / 12493 (+30 : les quatre familles ci-dessus), aucune régression |

## Captures regardées

`tests/e2e/canvas_deck_charts.spec.js` (démo, 360 px et 1440 px, clair et sombre ; thèmes Sobre, Forêt,
Chaleureux, Nuit, Moderne en 1440 clair) : 14 vérifications par passe, toutes vertes.

- Diapositive : barres horizontales (libellés de régions entiers), phrase à retenir « Auvergne-Rhône-Alpes en tête
  avec 42 » sous le titre, « Source : vos chiffres », « Voir les données » ouvre le tableau des 4 valeurs ; Nuit :
  libellés clairs, barres #5B8DEF ; Chaleureux : barres #C2410C sur fond crème.
- Document à 360 px : le tracé étroit (520 × 400) remplace le large ; texte du graphique à 14 px à l'écran (7 px
  avant la correction du plafond de hauteur hérité des diapositives) ; libellé trop long terminé par « … »
  (le libellé entier reste dans le tableau des données et l'alternative texte) ; légende « Figure 3 – … · source :
  vos chiffres ».
- Desktop : 13 px pour le texte du graphique dans le document (1440 sombre).

Erreur de page relevée hors de ce chantier : `ReferenceError: totals is not defined` (app.js:2839 appelle
`totals()` sans l'importer) — présente à b2c7a67, aussi dans `canvas_insert_chart.spec.js` ; laissée au chantier
des tests e2e, ignorée nommément par le nouveau spec.

## Hors ligne / en ligne

Le point de terminaison du modèle peut être en pause : aucune sonde en ligne n'a été lancée. Les mesures ci-dessus
rejouent des sorties de rédacteur et de planificateur fixes à travers le code réel ; la mesure en ligne de bout en
bout reste `scripts/progressive_eval.py` (graphiques tirés de vraies données par deck).

## Relecture indépendante (02/12/2026, après 5cb80be)

Défauts trouvés et corrigés, chacun avec un test (`tests/test_deck_charts.py`) et un cas de la nouvelle famille
`deck_chart_continuity` du banc :

- **Source et licence perdues au tour suivant** : « Passe le graphique en barres » (suite proposée par le chantier)
  sur une série Eurostat faisait réécrire le bloc dans le DSL, qui ne porte aucune source : le graphique redessiné
  sortait sans source, sans licence, avec la série renommée « % » (« La valeur recule… »). Le harnais rend
  maintenant la provenance d'un graphique dont chaque point est un point d'un graphique sourcé de la version
  précédente (`chartsense._provenance`) ; un seul chiffre nouveau et rien n'est repris.
- **Parité FR/EN** : un graphique du chat inséré dans un document anglais gardait « Courbe… », « recule de… »,
  « Source : vos chiffres » (`inserts.chart_part` calcule en français, le navigateur n'envoie pas la langue) :
  réécrit dans la langue du document à l'insertion (`chartsense.localize`). La suite « Compare with Germany » était
  reproposée en anglais même quand l'Allemagne était déjà demandée ou tracée (seul « allemagne » était regardé).
- **Fichiers Office** : les chiffres d'une série renvoyée par un outil du run (get_statistics, cours) n'étaient pas
  dans `options["known"]` (seuls web_search / read_page / read_file l'étaient) : un tableau de vrais chiffres officiels
  n'était plus tracé. Ils y sont, et le graphique porte la source et la licence de la série.
- **Impression / PDF** : « Voir les données » s'imprimait sous chaque graphique : masqué à l'impression.

| Mesure (`deck_chart_continuity`, hors ligne) | 5cb80be | Après relecture |
| --- | --- | --- |
| Série officielle redessinée en barres : source + licence | 0 / 1 | **1 / 1** |
| Série officielle remise dans un autre ordre : source + licence | 0 / 1 | **1 / 1** |
| Graphique du chat inséré dans un document anglais, en anglais | 0 / 1 | **1 / 1** |
| Tableau d'une série d'outil dans un fichier Office : tracé et sourcé | 0 / 1 | **1 / 1** |
| `scripts/trigger_bench.py` | 12493 / 12493 | **12497 / 12497**, aucune famille en recul |
