# Graphiques

Le graphique du chat (`birds/web/static/chart.js`, outil `make_chart`, modifications `edit_chart`) est décrit dans
[HARNESS.md](HARNESS.md) et mesuré dans [measures/charts-2026-12-02.md](measures/charts-2026-12-02.md). Cette page
décrit les graphiques **des présentations et des documents** : canevas (aperçu), exports .pptx / .docx, fichiers
Office de l'API Documents.

## Présentations et documents

Un graphique de deck ou de document doit être **vrai** (aucun chiffre que personne n'a donné), **logique** (une forme
qui correspond aux données) et **beau** (le thème, clair et sombre, lisible à 360 px), avec sa **source et sa
licence**, une **alternative texte** et le **même rendu** dans l'aperçu, le .pptx et le .docx.

### Qui décide quoi

- **Le modèle choisit.** Le planificateur progressif (sortie structurée validée par schéma,
  `birds/canvas/progressive.schema`) choisit pour chaque diapositive ou section `visual=chart`, d'où viennent les
  chiffres (`data` : `request`, `statistics`, `web`), l'indicateur officiel et, depuis le 02/12/2026, le **type**
  (`chart_type` : `line`, `bar`, `pie`). Le rédacteur écrit le bloc `::: chart` ; le type choisi par le planificateur
  lui est imposé dans la consigne (`write_message`). Le catalogue du routeur garde `make_chart` (graphique du chat).
- **Le harnais vérifie.** `birds/harness/chartsense.py` est le seul jeu de règles, appelé partout où un graphique
  entre dans un deck ou un document : rédacteur du canevas (`canvas_web.settle_charts`, chemins progressif et en une
  génération), séries officielles (`Composer.statistics`), puces et tableaux lus par le moteur Office
  (`office_plan.series_of`, `office_doc.table_series` via `chartsense.grounded`). Ces règles sont un **garde-fou**
  contre des faux déclenchements connus, jamais le choix lui-même.

### Vrai : d'où viennent les chiffres

- La **provenance est posée par le harnais**, jamais par le rédacteur : `origin` (`statistics`, `user`…) et `src`
  (`{label, dataset, url, licence}`). Un `source="INSEE"` écrit par le modèle est ignoré (`dsl.chart_part`) ; un
  graphique sans `origin` du harnais est vérifié valeur par valeur (`progressive.check_figures`, puis
  `figures.check` en second filet sur le chemin progressif) et devient une note « Graphique à compléter » si un
  chiffre ne se trouve dans aucune source.
- Fichiers Office (make_slides / make_document hors canevas) : un graphique du chat aux chiffres du modèle
  (`source == "model"`, « non vérifié » dans le chat) **n'entre jamais dans le fichier** (`files.file_media`) ; une
  série lue dans les puces ou un tableau Markdown n'est tracée que si chaque valeur est un chiffre du run (demande,
  fichiers, pages, séries renvoyées par les outils du run — get_statistics, cours — et fiche de sujet :
  `options["known"]`), sinon elle reste du texte ; quand toutes ses valeurs sont celles d'une série d'un outil, elle
  porte la source et la licence de cette série (`chartsense.grounded`, `options["series"]`).
- Ligne de source : « Source : Eurostat (une_rt_a) · réutilisation autorisée avec mention de la source »,
  « Source : Banque mondiale (…) · CC BY 4.0 », « Source : Insee (…) · Licence Ouverte 2.0 », « Source : vos
  chiffres », « Source : ventes.xlsx ». Les mots de provenance internes (request, model…) ne sont jamais imprimés. Même ligne sous la diapositive du canevas, sur la
  diapositive .pptx et dans la légende « Figure n » du document (.docx), avec le lien vers la page du jeu de données.

### Logique : les règles (`chartsense.sense`)

| Donnée | Type | Garde-fou |
| --- | --- | --- |
| Série temporelle (années, dates, mois consécutifs) | courbe | une courbe à travers des catégories ou des trimestres comparés devient des barres, sauf si la personne a demandé une courbe |
| Catégories | barres **triées** par valeur | — |
| Périodes comparées (T1…T4, jours) | barres dans l'ordre | — |
| Parts d'un tout (≤ 5) | anneau | plus de 5 parts, des années, une valeur négative, plusieurs séries ou pas un tout → barres (ou courbe pour des années) |
| Plusieurs séries | barres groupées / courbes | 4 séries au plus (lisibles à 360 px), jamais de double axe |
| Ligne « Total » | — | retirée quand elle est la somme des autres |
| Unités mélangées (%, €, sans unité) | tableau | jamais un graphique sur une seule échelle |
| En-tête d'années en colonnes | — | transposé : le temps sur l'axe |

Le **titre dit ce qu'il faut retenir** : `chartsense.headlines` calcule deux ou trois phrases vraies à partir des
chiffres du graphique (« Le chômage recule de 0,7 pt depuis 2020 », « Paris en tête avec 120 », « Salaires : 45 % du
total ») ; la première s'affiche sous le titre (`headline`), dans la légende du .docx et dans l'alternative texte.
Aucune autre source que les chiffres du graphique.

### Même rendu partout (`chartsense.look`)

Une seule décision de mise en page, stockée sur le graphique (`look`) et lue par l'aperçu (`previews.chartSvg`), le
.pptx natif (`office_deck.native_chart`) et l'image du .docx (`office_media.chart_png`) :

- barres horizontales dès qu'un libellé dépasse 14 caractères ou qu'il y a plus de 8 catégories ;
- barres depuis zéro ; une courbe sur une plage ronde, et quand l'axe ne part pas de zéro (`break`), l'axe est
  **toujours dessiné avec ses valeurs** (aperçu et .pptx) ;
- **axe honnête** (11/12/2026, capture « oulah n'importe quoi » : Saint-Cloud tracé sur 29 000 → 30 200) : un stock
  ou un effectif marqué par l'outil (`zero` : population, PIB, créations) part de zéro ; sinon une courbe loin de zéro
  garde sa plage et la **rupture d'axe est dessinée** (deux traits obliques au pied de l'axe) et dite au lecteur
  d'écran (« Axe des valeurs coupé : il commence à … »). Même règle dans la carte du chat (`chart.js lineAxis`),
  l'aperçu, l'image du .docx et l'outil de données (`axis_break` dans la spec) ; années de recensement (1968, 1975 …
  2006, 2007 …) placées à leur distance dans le temps ;
- valeurs écrites sur les marques jusqu'à 16, au-delà un axe et un quadrillage ; l'unité est le titre de l'axe quand
  les valeurs ne sont pas écrites ;
- une valeur manquante reste un trou (courbe interrompue, emplacement vide), jamais un zéro.

### Accessibilité

- Alternative texte complète (`chartsense.describe` : type, titre, nombre de points et de séries, plage avec unité,
  début → fin, ce qu'il faut retenir, source) : `aria-labelledby` du SVG du canevas (plus de coupure à 300
  caractères), `descr` du graphique natif .pptx, `descr` de l'image .docx.
- « Voir les données » / « Show the data » sous chaque graphique du canevas : un `<details>` natif (clavier, lecteur
  d'écran) qui ouvre le tableau de toutes les valeurs.
- Couleurs des séries : les cinq premières de chaque thème (corporate, modern, warm, forest, night) ont un contraste
  ≥ 3:1 sur le fond de la diapositive (WCAG 1.4.11) — vérifié par `tests/js/deck-charts.test.mjs` (canevas) et
  `tests/test_deck_charts.py` (fichiers Office). Les anciennes couleurs claires (B7C6E8, 5EEAD4, F2C9A0, B9D8B0…)
  ont été remplacées.
- Document lu sur téléphone : un second tracé plus étroit (520 × 400, texte plus grand) remplace le tracé large sous
  ~560 px de colonne (`@container`, `.cv-doc.is-narrow`). Les diapositives gardent leur 16:9.

### Continuité

Chaque tour qui modifie un deck ou un document réaffiche la nouvelle version (règle du canevas). Quand la version
montrée contient un graphique, les suites proposées parlent d'abord de lui (`nextsteps.DEMO_CHART` en démo ;
`turn.describe` nomme le graphique, son type et son nombre de points pour les puces du modèle) : « Commente le
graphique », « Passe le graphique en barres » (une courbe), « Compare avec l'Allemagne » (une série officielle).
Un graphique repris tel quel de la version précédente garde sa provenance, sa source et l'ordre choisi par la
personne (`chartsense.settle_doc` ne le retouche pas). Un graphique **redessiné** à partir des mêmes chiffres
(« passe le graphique en barres », autre ordre, moins de points) garde la provenance, la source, la licence et le
nom des séries du graphique de la version précédente dont il reprend chaque point (`chartsense._provenance`) : le
DSL du rédacteur ne transporte jamais de source, le harnais la rend. Un seul chiffre nouveau, et rien n'est repris.
Un graphique du chat inséré dans un document anglais y est réécrit en anglais (phrase à retenir, alternative texte,
« Source: your figures » : `chartsense.localize`). « Voir les données » ne s'imprime pas (PDF, impression).

### Mesures

- Banc hors ligne `scripts/bench_deck_charts.py` (familles `deck_chart_sense`, `deck_chart_stats`,
  `deck_chart_office`, `deck_chart_plan`, `deck_chart_continuity` de `scripts/trigger_bench.py`).
- Avant / après : [measures/deck-charts-2026-12-02.md](measures/deck-charts-2026-12-02.md).
