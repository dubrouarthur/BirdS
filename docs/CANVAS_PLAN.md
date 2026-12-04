# Bird au niveau d'un canevas : architecture retenue et plan de livraison

Point de départ vérifié en lecture seule : HEAD b2b0693 sur claude/loving-keller-wv69g2. La carte indiquait 97a517b, qui est périmé.

**Branches réellement en avance sur HEAD :**
- feat/decks-docs-quality +2
- feat/sheet-chat +2
- fix/ux-canvas +1
- fix/agentic-gather +2
- fix/agentic-gather-r2 +2
- feat/code-canvas-images +1

merge/decks-docs, merge/sheet-chat, fix/deck-placeholders et feat/persist sont déjà dans HEAD.

**Squelette retenu :**
- **La boucle d'inspection** (conception « inspect-first ») : le harnais mesure, le modèle choisit, le harnais compile, applique et revérifie.
- **Un langage d'opérations typé**, repris de la conception « ops-first » mais réduit et aplati.
- **Un vocabulaire de design par variantes nommées**, repris de la conception « design-system-first » mais livré par tranches.

**Écarté :**
- les ids écrits dans le texte que le modèle lit ou écrit ;
- un second exécuteur côté navigateur (canvas-ops.js) ;
- deux moteurs de diagrammes ;
- l'unification du moteur de formules de canvas-sheet.js ;
- les constats de pagination A4 en v1 (WIDOW_HEADING, PAGE_GAP) ;
- un score en somme pondérée ;
- la refonte de deck_pptx d'un seul coup.

---

## 1) La vision en 5 lignes

1. Bird travaille ses diapos, documents et tableurs comme du code : de courts scripts d'opérations JSON typées, validées par schéma et exécutées par le harnais. Jamais de JS, de Python ou de CSS libre.
2. Après chaque version, Bird fait le constat de ce qu'il a produit. Le harnais mesure (débordement, densité, rythme, visuels, chiffres sourcés). Le modèle relit un rendu texte compact de son résultat et choisit les corrections.
3. Chaque correction donne une nouvelle version visible et annulable, en 2 passes au plus. Elle est inscrite dans « Ce que Bird a fait » et comptée dans le panneau Consommation : itérer, mais sobrement.
4. Le design gagne en richesse par des options nommées conçues par un designer : variantes de composants, grilles 1 à 4 colonnes, fonds par diapo, icônes sous licence, graphiques étendus, encadré latéral. Le modèle choisit, le harnais garantit le contraste, l'ajustement et l'export identique en .pptx, .docx et PDF.
5. La personne travaille comme dans un canevas. Elle sélectionne un élément, le modifie ou demande à Bird, prévisualise, applique et revient en arrière. Tout passe par le même exécuteur serveur que le modèle.

---

## 2) Le langage d'opérations « Bird Ops » (diapos, documents, tableurs)

### 2.1 Adressage (apprenable par un 4B)

- **Bloc** : `b\d+`, comme aujourd'hui.
- **Part** : nouveau champ `pid` (`p\d+`), unique dans son bloc. L'adresse complète est `b4.p2`.
  - Il est attribué et conservé **par le harnais** (`dsl.validate` / `dsl.normalize`, de façon idempotente).
  - Il n'apparaît **jamais** dans le Markdown que le modèle écrit ou lit en génération.
  - La copie d'un bloc reçoit de nouveaux pid.
- **Élément d'une part** (puce, tuile, carte, étape, ligne) : il n'a pas d'id hiérarchique. On utilise un champ plat `item` (entier de 1 à 14), validé contre le nombre réel d'éléments.
- **Sélecteurs spéciaux** : `@cover`, `@all`, `@new` (dernier élément créé par le script).
- **Périmètre** : `sel` est une énumération construite pour le tour (même logique que `intent.schema`, l.44).
  - Si la personne a sélectionné un élément ou que la boucle traite un constat : seulement les cibles concernées.
  - Sinon : les ids de blocs (40 au plus) ; les parts ne sont énumérées que pour 3 blocs au plus dans le périmètre.
  - Décodage en deux temps si besoin : le bloc d'abord, puis les parts de ce bloc.
- **Résolution séquentielle** : chaque op est validée sur l'état produit par la précédente.

### 2.2 Forme unique et règles d'exécution

**Forme d'une op :** `{"op": <enum>, "sel": <enum>, "item"?: int, …clés propres à l'op}`.
- Les clés autorisées par op sont déclarées dans `_KEYS`, à la manière de `birds/harness/workbook/ops.py` (OPS l.44, _KEYS l.53).
- Le script s'écrit `{"ops":[…]}`, avec 6 ops au plus.
- Le préfixe est forcé : `{"ops":[{"op":"`.

**Sémantique d'échec : tout ou rien par script.**
- Les ops s'appliquent sur un clone (`dsl.clone`).
- Une op rejetée ou un invariant raté annule tout le script.
- Une seule réparation est permise : on renvoie la raison au modèle, comme `workbook/planner.repair`.
- Ensuite, repli sur les règles (`intent.rules`, `direct_ops`), qui ne sont qu'un filet.

**Invariants vérifiés après application :**
- `dsl.validate` ;
- `placeholders.leaks()==0` ;
- `layouts.fits` ;
- aucun nouveau chiffre hors `allowed_figures` (filtre `figures` / `crew_checks`).

**Résultat :** `{doc, applied, rejected:[{i, reason}], diff:{touched ids}, journal}`. Il produit une version par script, avec son journal d'ops.

### 2.3 Les 14 ops clés

| op | clés | exemple |
|---|---|---|
| set_text | sel, item?, text | `{"op":"set_text","sel":"b3.p1","text":"Réduire de 30 % la facture"}` |
| rewrite | sel, how ∈ shorten / expand / simplify / translate / formal / fix_lang, words? | `{"op":"rewrite","sel":"b4","how":"shorten","words":40}` |
| add_part | sel (bloc), after?, part{t,…} (validé par `_part_ok`) | `{"op":"add_part","sel":"b5","part":{"t":"callout","variant":"key","text":"À retenir : …"}}` |
| delete | sel, item? | `{"op":"delete","sel":"b2.p3"}` |
| move | sel, before / after (même type d'adresse) | `{"op":"move","sel":"b2.p3","after":"b2.p1"}` |
| convert | sel, to ∈ composants compatibles (`components.OFFERED`, `convert.enrich`) | `{"op":"convert","sel":"b6.p1","to":"steps"}` |
| variant | sel, variant ∈ énumération du type de part | `{"op":"variant","sel":"b7.p1","variant":"donut"}` |
| layout | sel (bloc), name ∈ compatibles(`fits`), cols? 1-4, ratio? | `{"op":"layout","sel":"b3","name":"columns","cols":3}` |
| style | sel, bg? ∈ none / tint / accent / ink, align? ∈ start / center, emph? ∈ none / strong / accent, density? | `{"op":"style","sel":"b1","bg":"accent","align":"center"}` |
| split / merge | sel (bloc), at? (pid) / into (bloc) | `{"op":"split","sel":"b4","at":"p3"}` |
| image | sel, query? / unset?, fit? ∈ cover / contain, focus? ∈ center / top / bottom / left / right | `{"op":"image","sel":"b8.p2","fit":"cover","focus":"top"}` |
| icon | sel, item?, name ∈ 24 candidats pré-filtrés du catalogue | `{"op":"icon","sel":"b4.p1","item":2,"name":"leaf"}` |
| theme | base?, accent? (hex, résolu AA), font?, density? | `{"op":"theme","base":"warm"}` |
| wb | patch (op de `workbook/ops`) | `{"op":"wb","patch":{"op":"number_format","range":"Feuil1!C2:C40","format":"0 %"}}` |

**Règles propres à certaines ops :**
- **`rewrite`** : c'est la seule op générative. Elle fait une génération bornée sur le seul `sel`, puis repasse par le filtre `figures`, `placeholders.clean` et les citations.
- **`wb`** : seulement pour le classeur (`birds/harness/workbook`), qui garde ses 29 ops et son `gate` de formules.
- **Mini-tableur du canevas (kind sheet)** : il reste tel quel. On n'unifie pas son moteur, ce n'est pas demandé et ce serait risqué hors ligne.

### 2.4 Pour la revue de constat : un choix, pas une grammaire

Le modèle reçoit les constats `F1…Fn`, chacun avec ses correctifs énumérés. Il répond par exemple :

`{"fix":[{"f":"F2","choice":"split"},{"f":"F5","choice":"layout:cards"}]}`

Le harnais **compile** ensuite chaque choix en Bird Ops (paramètres calculés : point de scission, mise en page compatible…).

### 2.5 Convergence vers un seul exécuteur, progressivement

`birds/canvas/ops/legacy.py` traduit vers Bird Ops les chemins existants, un par un :
1. `patch.direct_ops` ;
2. puis `intent.apply` ;
3. puis ✦ variantes ;
4. puis `@replace` (via `rewrite` et `set_text`).

Chaque bascule est mesurée avant/après (`bench_canvas_edit_pass`, `bench_design_flex`, `canvas_eval`, `test_canvas_intent`). `patch.apply` reste la primitive de bas niveau pour les blocs.

---

## 3) La boucle « produire → constater → corriger »

### 3.1 Ce que Bird voit

**a) Constat calculé par le harnais (`birds/canvas/inspect.py`, pur, moins de 300 ms).**
- La mesure de débordement des diapos utilise **la même géométrie que l'export**. `deck_pptx` est exécuté en mode mesure : un collecteur enregistre, pour chaque appel de `fit()` et de `items_list()`, `{bid, start, size, floor, over}`.
- On ne garde donc qu'une seule source de vérité, sans dérive.
- Plus tard, `geometry.py` pourra l'extraire.

**b) Retour du navigateur.**
- `fitSlides` (canvas.js:3187) envoie `measured:[{bid,k,over}]` (40 entrées au plus, booléens et entiers seulement, ids contrôlés) avec la requête suivante.
- Il compte comme preuve au tour suivant. Pendant le tour, seule la géométrie serveur fait foi.

**c) Rendu texte pour le modèle (au lot 4).**
- C'est un aperçu compact de la version n, ce qui répond à « faire le constat de ce qu'il a produit » sans capture d'écran : `b4 [bullets] « Titre » p1 list×7 remplissage 128 % police 13/24 · F2 OVERFLOW`.
- 12 lignes au plus, environ 250 tokens.

### 3.2 Critères du constat (codes, v1 puis v2)

Forme d'un constat : `{id:"F3", code, sel, sev: 3 | 2 | 1, metric, choices[]}`.

| Code | Règle | Correctifs proposés |
|---|---|---|
| OVERFLOW (sev 3) | texte au plancher et encore trop haut, ou `measured.over` | split, compact, layout:columns si `fits`, rewrite:shorten |
| SHRUNK (2) | police réduite de 4 pt ou plus | compact, split, shorten |
| WALL (2) | plus de 70 mots ou plus de 6 points sur une diapo ; paragraphe de document de plus de 160 mots | split, convert:steps / cards |
| THIN (1) | 1 point ou moins de 12 mots, hors section, statement et closing | merge_prev, layout:statement |
| NO_VISUAL (2) | 3 diapos de texte d'affilée (`progressive.has_visual`) | convert:kpi / chart (si données), image |
| RHYTHM (1) | même mise en page 3 fois de suite | layout:<pick alterné> |
| LAYOUT_REFUSED (2) | `layouts.fits` est faux | layout:<pick> (auto) |
| REPEAT (2) | Jaccard des mots-clés ≥ 0,6 avec un autre bloc | delete, merge |
| PLACEHOLDER (3) | `placeholders.leaks` | clean (auto), delete |
| UNSOURCED (3) | chiffre hors `allowed_figures` | remove_figure (auto) |
| MISSING_IMAGE (1) | `image.missing` | retry, unimage |
| KPI_NO_FIGURE (2) | tuile kpi sans nombre | convert:list |
| CHART_UNREADABLE (2) | camembert à plus de 6 parts, plus de 7 séries | variant:bar |
| SECTION_MISSING (1) | `templates.check` | add_section |
| LOW_CONTRAST (auto) | `tokens.resolve` a corrigé | auto |
| SHEET_* | délégué à `workbook/audit.py` | `fix` existant |

**Pagination A4 :** WIDOW_HEADING et PAGE_GAP sont reportés. Ils ne valent que s'ils sont étalonnés sur LibreOffice.

### 3.3 Algorithme et règle d'acceptation

```
R0 = inspect(v_n)
1. remèdes déterministes (un seul correctif évident : PLACEHOLDER, LAYOUT_REFUSED, UNSOURCED, contraste,
   puis l'échelle OVERFLOW : compact → 2 colonnes si fits → split)
   → une version « Vérification » visible, avec « Revenir »
2. s'il reste un sev ≥ 2 sur un constat à plusieurs correctifs, et du budget :
   le modèle choisit {f, choice} (sortie structurée)
   → compilation, application, inspect
3. passe gardée SSI le score diminue strictement ET aucun constat nouveau
   sur une cible touchée ; sinon rollback et arrêt
```

**Score lexicographique :** `(nb sev3, nb sev2, nb sev1)`. Ce n'est pas une somme pondérée, et cela s'interdit d'échanger un OVERFLOW contre THIN + RHYTHM.

**Arrêts :**
- plus aucun sev ≥ 2 ;
- 2 passes modèle (Faucon : 1) ;
- pas de progrès ;
- même empreinte de document deux fois ;
- budget épuisé.

**Ne jamais toucher :**
- un bloc édité à la main dans ce tour (`_touched`) ;
- un constat marqué « Ignorer ».

### 3.4 Limites d'itération et d'énergie

| Quand | Ce qui tourne |
|---|---|
| Après une création | déterministe toujours ; modèle seulement s'il reste un sev ≥ 2 |
| Après une édition | seulement sur les blocs touchés |
| Sur demande (« vérifie », « améliore ») | revue complète |

**Plafonds de la boucle :**
- 2 appels « choix » (90 tokens chacun) ;
- 2 `rewrite` bornés (300 tokens chacun) ;
- 8 s de mur au total.

Le tout est compté dans les budgets du harnais (HARNESS §1) et dans le panneau Consommation (`bench_energy`).

### 3.5 Affichage dans « Ce que Bird a fait »

Chaque passe est une étape (`canvas_web._step`), par exemple :
« Vérification : 4 constats → 3 corrigés (diapo 4 scindée, diapo 6 passée en 2 colonnes, chiffre non sourcé retiré) · 1 à revoir ».

- Le détail est dépliable, avec le score avant/après.
- La version finale est réaffichée, et l'historique (avec le journal d'ops) reste accessible.
- Les 2 ou 3 puces de suite viennent d'abord des constats restants (« Alléger la diapo 6 », « Ajouter un visuel aux diapos 5-7 »), puis de `templates.next_steps`.
- Le mémo du tour suivant reçoit `b4 OVERFLOW sev3` (`turn.memo_line`, 120 tokens au plus).

**Export :** `export.validated` signale un sev 3 ouvert et demande « Exporter quand même ? ». `fit()` ne réduit plus la police en silence.

---

## 4) Design des documents et interactions de canevas

### 4.1 Vocabulaire (tout en énumérations, conçu par un designer, garanti par le harnais)

- **Variantes par type de part**, 3 à 5 chacune, sans doublons :

| Type | Variantes |
|---|---|
| list | bullets, checks, numbered, icons |
| kpi | tiles, big, band (remplace stat_band) |
| callout | info, warn, key, aside (encadré latéral de document) |
| cards | plain, icon, numbered |
| timeline | horizontal, vertical |
| steps | chevrons, numbered, cycle |
| quote | pull, testimonial |
| table | plain, zebra, highlight-col |
| chart | bar, bar-h, stacked, line, area, pie, donut (la jauge n'est qu'en kpi `ring`, une seule fois) |

- **Grille de bloc** : `cols` de 1 à 4 ; `ratio` ∈ 1:1, 2:1, 1:2, 1:1:1, 2:1:1, 1:1:1:1.
- **Style de bloc** : `bg` ∈ none, tint, accent, ink (scrim automatique sur image) ; `align` ; `density`. Uniquement des rôles de jetons, jamais de couleur libre : on passe toujours par `tokens.resolve` (contraste AA).
- **Mise en avant dans le texte** : `**gras**` et `==surligné==`.
- **Images** : `fit` et `focus` (recadrage .pptx via crop) ; `shape` ∈ rect, rounded, circle au lot 3.
- **Icônes** : sous-ensemble Lucide (ISC) d'environ 40 icônes, puis 160.
  - Sprite SVG auto-hébergé (`birds/web/static/icons/`, NOTICE), licence affichée dans le panneau Composants.
  - PNG pré-rastérisés au build pour .pptx et .docx.
  - `icons.candidates(texte)` propose 24 candidats ; une icône hors catalogue devient `dot` avec un constat ICON_UNKNOWN.
- **Thèmes** : les 5 BASES actuelles, plus `editorial` (serif) et `contrast` (accessibilité) dans un premier temps. Polices OFL auto-hébergées.
- **Documents** :
  - mise en page `sidebar` activée (callout aside dans la marge, `w:framePr` en .docx) ;
  - `brief` (une page avec bandeau de KPI) ;
  - `magazine` (chapeau, citation en exergue) au lot 5.
- **Plus tard (lot 5)** : bloc `free` borné (cadres sur une grille 12×8 en énumérations, formes et flèches de la liste blanche de `draw_scene` / DRAW.md) et diagrammes (flow, cycle, pyramide, matrice 2×2, entonnoir). Un seul moteur : calcul en Python, coordonnées envoyées au navigateur.

### 4.2 Interactions côté utilisateur

**Sélection** :
- un clic sur une part (`data-pid`), un second clic sur l'élément ;
- Échap remonte d'un niveau ; Tab et flèches au clavier ;
- fil d'Ariane « Diapo 4 › Liste › Point 2 ».

**Mini-barre contextuelle**, 4 entrées au plus (feuille du bas sous 360 px) :
- Variante (miniatures) ;
- Convertir ;
- Mise en page ;
- ✦ Demander à Bird (préremplit le chat avec la cible).

Chaque action envoie l'op au **serveur** (`dry_run` → aperçu → appliquer), avec le même exécuteur que le modèle. Il n'y a pas de canvas-ops.js.

**Pastille « Qualité »** :
- discrète, cachée quand il n'y a aucun constat ;
- liste des constats avec « Corriger » (déterministe ou modèle) et « Ignorer » (mémorisé) ;
- point sur la miniature de la diapo concernée.

**Après une modification** :
- blocs touchés surlignés pendant 2 s, `aria-live` avec les libellés FR/EN des ops ;
- « Revenir » à la version N-1 ;
- aperçu Appliquer/Ignorer obligatoire pour les scripts destructifs (patron `sheet-assist.js` de feat/sheet-chat, partagé).

**Qualité** : clair et sombre, 360 px et bureau, cibles ≥ 44 px, focus visible, FR/EN, aucun tiers (CSP).

### 4.3 Exports alignés

- `deck_pptx` : `draw_grid` générique pour cols et ratio ; fonds par diapo ; variantes ; graphiques natifs stacked, area et doughnut ; icônes PNG ; crop.
- `docx_out.outline` porte `style` et `grid`.
- PDF par impression du navigateur.
- **Test de parité** `test_ops_export_parity.py` : chaque op ou variante doit être visible dans le XML pptx et docx.

---

## 5) Entraînement et évaluation (aucun entraînement lancé ici)

### 5.1 Données (format des 265 paires `edit_intent`, filtrées par le harnais)

| Tâche | Entrée → sortie | Volume |
|---|---|---|
| `inspect_fix` | rendu texte + constats → `{fix:[{f, choice}]}` | ≈ 40 × 12 codes + 120 « ne rien faire » ≈ 600 |
| `bird_ops` | demande + aperçu (pid, ×n) + sélection → script | ≈ 60 × 8 ops + 150 composés + 120 négatifs (rien à faire, question, refus d'inventer un chiffre ou une URL) ≈ 750 |
| `rewrite` | bloc + how + mots → texte | ≈ 200, chiffres et citations conservés |
| `edit_intent` existant + `design_intent_gold.json` | traduits en Bird Ops par `legacy.py` | 265 + 80 |

- **Fabrication** : injecter des défauts dans des documents propres (gonfler, dupliquer, `<étape>`…). L'étiquette est le correctif qui fait **réellement** baisser le score lexicographique.
- **Filtre** : une paire n'est gardée que si le script passe `ops.run` sans rejet et ne fait pas régresser `inspect`.
- **Relecture humaine** : 10 %. Répartition des langues : 60 % FR, 40 % EN.

### 5.2 Jeux et bancs figés

- **`evals/canvas/inspect_cases.json`** : 120 documents à défauts connus et 40 documents propres. Il mesure la précision et le rappel **du code** avant tout modèle.
- **`evals/canvas_ops/real.json`** : critère d'adoption principal, sur des demandes réelles. Les 80 cas de `design_intent_gold` plus 150 vraies demandes FR/EN annotées à la main. Le synthétique (environ 300 cas) n'est qu'un indicateur secondaire.
- **Scripts** : `scripts/inspect_bench.py` et `scripts/bench_canvas_ops.py` (hors ligne avec sorties enregistrées, et live).
- **Bancs existants à ne pas faire régresser** :
  - deck_quality_bench (après fusion) ;
  - bench_design_flex, bench_canvas_whole, bench_canvas_edit_pass ;
  - doc_bench, deck_eval, progressive_eval, canvas_eval ;
  - bench_energy ;
  - trigger_bench (jamais de régression).

### 5.3 Métriques et cibles (avant/après notés dans docs/CANVAS.md)

| Métrique | Cible |
|---|---|
| Précision des constats (code) | ≥ 90 % |
| Rappel des constats (code) | ≥ 80 % |
| Faux constats sur documents propres | ≤ 5 % |
| Sortie valide au schéma | ≥ 99 % |
| Script exécuté sans rejet | ≥ 95 % |
| Justesse de la cible | ≥ 92 % |
| Équivalence sémantique (réel) | ≥ 85 % |
| Sur-édition | ≤ 3 % |
| Constats sev ≥ 2 résolus après boucle | ≥ 70 % |
| Nouveaux constats introduits | ≤ 2 % |
| « Ne rien faire » correct | ≥ 90 % |
| Passes par tour | ≤ 1,3 |
| Tokens de boucle | ≤ 600 |
| Latence p95 de boucle | ≤ 8 s |

---

## 6) Découpage en lots

### Lot 0 : socle (fusion réelle, petite)

**Fusions :**
- `feat/decks-docs-quality` (+2 : deck_quality_bench, `derived_figures`, citations) ;
- `fix/ux-canvas` (+1).

Elles touchent toutes deux canvas.js et canvas.css et passent avant tout chantier canevas. `feat/sheet-chat` (+2) est fusionnée pour réutiliser le panneau d'aperçu.

**Branches qui ne sont pas des prérequis :** fix/agentic-gather(-r2), feat/code-canvas-images, merge/next3. À décider à part.

**Fin du lot :** pytest, ruff, trigger_bench, et chiffres de référence notés (deck_quality, design_flex, canvas_whole, doc_bench).

**Risques :** conflits dans canvas.js. On contrôle sur captures.

### Lot 1 : constat et boucle bornée, SANS réentraîner (plus de valeur tout de suite)

**Contenu :**
- `inspect.py` (12 codes au niveau bloc) ;
- mode mesure de `deck_pptx` ;
- remèdes déterministes ;
- passe « choix » par le modèle actuel en sortie structurée (énumération `{f, choice}`), avec repli `rule_choice` ;
- versions visibles et « Revenir » ;
- étapes dans « Ce que Bird a fait » ;
- puces issues des constats ;
- pastille Qualité en lecture et correction ;
- `measured` du navigateur ;
- export qui avertit au lieu de réduire en silence.

**Ce qu'il n'y a pas encore :** pas de pid (constats au niveau bloc), pas de nouveau vocabulaire.

**Fichiers :** voir le brief anglais plus bas.

**Risques :**
- faux constats (bruit) : on vérifie la précision d'abord, et c'est derrière le drapeau `BIRD_INSPECT` ;
- coût du mode mesure : mesuré, avec un repli ;
- correctifs déroutants : toujours visibles et annulables.

### Lot 2 : ids de part et cœur Bird Ops (voie parallèle)

**Contenu :**
- `pid` gardé par le harnais, migration idempotente (Python et JS, fixture commune pour les versions en localStorage) ;
- `birds/canvas/ops/{schema,select,apply,legacy,labels}.py` avec 8 ops : set_text, rewrite, delete, move, convert, layout, style, split/merge ;
- tout ou rien, `dry_run` ;
- sélection d'élément et mini-barre exécutées par le serveur ;
- `legacy.py` bascule `direct_ops` puis `intent.apply`, chacun avec son banc de parité.

**Tests :** `test_canvas_ops.py` et `test_canvas_pid.py`.

**Risque :** rayon d'action dans patch.py (1 303 lignes) et canvas.js. La parade est la voie parallèle, une bascule à la fois.

### Lot 3 : vocabulaire de design réduit, avec parité d'export

**Contenu :**
- variantes (le tableau du §4.1) et `grid` cols/ratio ;
- `style` de bloc, `image` fit/focus ;
- 40 icônes, stacked/donut/area/bar-h ;
- thèmes `editorial` et `contrast` ;
- documents `sidebar` et `brief` ;
- ops `variant`, `icon`, `image` et `add_part`.

**Rendus :** canvas.js, canvas-doc.js, deck_pptx, docx_out, avec la matrice de parité et des captures en clair/sombre, 360 px et bureau.

**Risque :** nombre de chemins de rendu. La parade est le plafond de 3 à 5 variantes par type et une matrice testée.

### Lot 4 : scripts écrits par le modèle et « rendu texte »

**Contenu :**
- `opsplan.py` : schéma par document et périmètre, préfixe forcé, une réparation, repli sur les règles, derrière le drapeau `BIRD_OPS` ;
- rendu texte de la version n renvoyé au modèle pour la revue ;
- données `inspect_fix`, `bird_ops` et `rewrite` (constituées, sans entraînement lancé ici) ;
- évaluation sur `real.json` contre EditIntent. Bascule seulement si c'est meilleur.

### Lot 5 : canevas libre borné

**Contenu :**
- bloc `free` (grille 12×8, formes et flèches DRAW.md) ;
- diagrammes à moteur unique ;
- mise en page magazine ;
- refonte progressive de deck_pptx vers des recettes de grille ;
- 160 icônes.

**Hors plan :** unification du moteur de formules de canvas-sheet.js.

---

# Implementation brief — Lot 1 (for an engineer agent)

**Goal:** after any deck or doc version is produced, Bird inspects it deterministically. It applies obvious fixes as a visible, revertible version. When a finding has several possible fixes, it lets the current model pick one through a structured-output enum, with a rule fallback. It then re-inspects, keeps the pass only if the result improved, and shows each pass in « Ce que Bird a fait ». Leftover findings become the chips.

There is no retraining, no part ids and no new design vocabulary in this lot. Everything goes behind the env flag `BIRD_INSPECT` (default on in tests, off in prod until the bench numbers are recorded).

## 0. Preconditions

- Merge `feat/decks-docs-quality` and `fix/ux-canvas` into the working branch first (both touch canvas.js and canvas.css).
- `scripts/deck_quality_bench.py` and `evals/decks/quality_cases.json` come from that branch.
- Record the baseline in docs/CANVAS.md:
  - `pytest -q`;
  - `ruff check birds tests scripts`;
  - `scripts/trigger_bench.py`;
  - `deck_quality_bench.py`, `bench_design_flex.py`, `bench_canvas_whole.py`, `doc_bench.py`.
- In a worktree with a symlinked .venv, run without `-I`. Use `set -o pipefail` before piping.

## 1. Measurement hook in `birds/canvas/deck_pptx.py`

Add a module-level `contextvars.ContextVar` named `FIT_LOG` (default None).

- In `fit()` (l.147): when the log is set, append `{"bid": CURRENT_BID.get(), "start": start, "size": size, "floor": floor, "over": over}`, where `over = o._height(...) > height` at the final size.
- In `items_list()` (l.220): append the same record after its `while size > 13 and height(size) > h` loop, with floor 13 and `over = height(size) > h`.
- Set `CURRENT_BID` in the dispatch loop near l.815 (`DRAW[name](c, s, b, n)`) from `b["id"]`.

Add `measure(doc) -> dict[bid, {"shrunk_pt": int, "over": bool, "start": float, "size": float}]`:
- it runs the same build as `to_bytes(doc, [])` with `FIT_LOG` set and discards the bytes;
- per block it keeps the worst record (max `start - size`, `over` OR-ed);
- if building takes more than 400 ms or raises, it returns `{}` and inspect skips OVERFLOW/SHRUNK (it logs, never fails).

Export behaviour is unchanged (same sizes). Test: the same pptx bytes length or shape count with the log on and off.

## 2. New `birds/canvas/inspect.py` (pure, no network)

### Data and entry points

```python
@dataclass
class Finding:
    id: str        # "F1".. in priority order
    code: str
    sel: str       # block id, or "@doc"
    sev: int       # 3 | 2 | 1, or 0 for auto
    metric: dict
    choices: list[str]
    auto: str | None   # the one obvious choice
```

- `inspect(doc, *, measured=None, allowed_figures=None, lang="fr") -> Report(findings, score)`.
- `score = (n_sev3, n_sev2, n_sev1)` as a tuple, compared lexicographically.
- `MAX_FINDINGS = 12` shown, sorted by `(-sev, block index)`.
- `TEXTS` holds FR/EN for each code, as in `birds/harness/workbook/audit.py`.

### Deck codes

| Code | Sev | Rule | Choices | Auto |
|---|---|---|---|---|
| OVERFLOW | 3 | `measure[bid].over` or `measured[bid].over` | split, compact, layout:columns (only if `layouts.fits(b,"columns")`), shorten | — |
| SHRUNK | 2 | `shrunk_pt >= 4` and not over | compact, split | — |
| WALL | 2 | more than 70 words or more than 6 list items in the block (doc: one text part of more than 160 words) | split, convert:steps, convert:cards | — |
| THIN | 1 | ≤ 1 item or < 12 words, not in {section, statement, closing}, no visual | merge_prev, layout:statement | — |
| NO_VISUAL | 2 | 3 consecutive blocks without `progressive.has_visual`; sel = middle block | convert:kpi only if ≥2 numeric items via `dsl.number`, else convert:cards | — |
| RHYTHM | 1 | same `layout` 3× in a row; sel = third block | layout:`layouts.pick(b, i, n)`, only if different and fits | yes, if exactly one candidate |
| LAYOUT_REFUSED | 2 | `b.get("layout")` and not `layouts.fits(b, b["layout"])` | layout:`pick` | yes |
| REPEAT | 2 | keyword Jaccard ≥ 0.6 between block texts (reuse the `repeated` rule from deck_quality_bench: import it, do not copy) | delete, merge_prev | — |
| PLACEHOLDER | 3 | `placeholders.leaks(doc) > 0` (per-block check) | clean | yes, `placeholders.clean` |
| UNSOURCED | 3 | `progressive.check_figures` would remove something, run on a deep copy with `allowed_figures` | remove_figure | yes |
| KPI_NO_FIGURE | 2 | a kpi item whose value has no number | convert:list | — |
| CHART_UNREADABLE | 2 | pie with more than 6 rows, or more than 7 series | variant:bar (set `chart.type="bar"`) | yes |

### Doc codes (lot 1)

WALL, PLACEHOLDER, UNSOURCED, KPI_NO_FIGURE, and SECTION_MISSING (sev 1, from `templates.check(doc)["missing"]`, choice `add_section:<name>`, never auto).

No pagination codes.

### Measured feedback

`measured` is accepted only as `[{bid:str matching b\d+ and present, k:int 0..12, over:bool}]`, at most 40 entries. Anything else is dropped.

## 3. New `birds/canvas/remedies.py`

`compile(doc, finding, choice) -> list[patch op]` uses existing `patch.apply` ops where possible: layout, delete, replace, style.

New pure helpers:

- **`split_block(doc, bid)`**: cut the parts, or the list items of a single list, at the midpoint. The second half becomes a new block (`dsl.new_id`) inserted after it, titled « <titre> (suite) » / « (cont.) ». Keep `layout`; re-run `layouts.pick` if it no longer fits.
- **`merge_prev(doc, bid)`**: append the parts to the previous block, but only if the result stays ≤ MAX_PARTS and the merged block does not trigger WALL. Otherwise reject.
- **`compact(doc, bid)`**: set block-level density. If no block-level field exists yet, add `block["density"] = "compact"` to dsl `validate` as an optional enum.
  - Honour it in canvas.js (class `cv-dense`) and deck_pptx (start size −15 %).
  - This is the only schema addition in lot 1. It needs a test.
- **`convert:steps|cards|kpi|list`**: reuse `intent._convert` (l.646) or `components`.
- **`remove_figure`**: `progressive.check_figures` on the block.
- **`clean`**: `placeholders.clean`.
- **`shorten`**: one bounded generation on that block only (≤ 300 tokens, word target = 0.6 × current).
  - The output goes back through `figures`, `placeholders.clean` and citations.
  - Only allowed when `budget.calls` remains; otherwise the choice is not offered.

## 4. New `birds/canvas/iterate.py`

### Budget

```python
@dataclass
class Budget:
    passes: int = 2          # 1 for Faucon
    calls: int = 2
    tokens: int = 600
    seconds: float = 8.0
```

### Algorithm of `run(doc, *, llm, tok, lang, measured, allowed, touched: set[str], tier, hooks) -> LoopResult(doc, versions, steps, residual)`

1. `R = inspect(doc)`.
2. Apply every `auto` finding not on a `touched` block, in one batch. If anything changed, re-inspect and record a version labelled « Vérification ».
3. Loop while a pass remains, budget remains, and an open finding with sev ≥ 2 has ≥ 2 choices on a non-touched block:
   - build a schema whose findings are an enum of open F-ids (max 3 per answer) and whose `choice` enum is the union of their choices (validated per finding afterwards), in the style of `intent.schema` (l.44);
   - call the model with structured output: `MAX_TOKENS 90`, `BUDGET_S 3`, one repair carrying the rejection reason, otherwise `rule_choice` (the first choice of each of the top 3 findings);
   - compile all chosen fixes, apply them on a clone, then `dsl.validate`, `placeholders.leaks()==0` and `layouts.fits` for every touched block;
   - re-inspect. Accept iff `R'.score < R.score` and no new finding has its `sel` in the touched set. Otherwise roll back and stop;
   - also stop if the doc fingerprint (sha1 of the canonical JSON) was already seen.
4. Each step emits `canvas_web._step(hooks, i, "inspect", {...}, t0, result_line)`, for example « Vérification : 4 constats → 3 corrigés (…) · 1 à revoir ». `info` holds score before/after, tokens and seconds.
5. `residual` (open findings) → chips via `templates.next_steps`: residual findings first, max 3, using `TEXTS` labels and prompts, for example « Alléger la diapo 6 » / « Lighten slide 6 ».

The model never sees or writes ids other than the enumerated F-ids and choices.

## 5. Wiring

- **`birds/canvas/progressive.py`**: after step 4 (check_figures, scrub, balance, citations), call `iterate.run` when `BIRD_INSPECT` is set.
- **`birds/web/canvas_web.py`**: same after a patch or intent edit, restricted to the edited blocks. `touched` is the blocks the user edited inline this turn.
  - Accept `measured` in the canvas request body; validate it with a JSON schema.
  - Each accepted pass is a separate version in the response so the client can show « Revenir ».
- **`birds/canvas/turn.py` `memo_line`** (l.736): append up to 3 residual codes (`b4 OVERFLOW sev3`), max 120 tokens.
- **`birds/canvas/export.py`**: `validated()` stays strict on schema. Add `warnings(doc)`, which runs inspect, and return sev-3 findings so the client asks « Exporter quand même ? » / “Export anyway?”.

## 6. Client (`birds/web/static/canvas.js`, `canvas.css`, i18n)

- `fitSlides` (l.3187) collects `{bid, k, over}` per slide into `state.measured`, which is sent with the next canvas request.
- **Quality pill** in the canvas bar: hidden at 0, « 1 point à revoir » / “1 thing to review”. It opens a list, with a bottom sheet under 360 px. Each row has « Corriger » (sends a canvas request `{fix:{f, choice}}` that the server executes through remedies and inspect) and « Ignorer » (stored in `doc.inspect_ignored`, a list of `code:bid`, max 40).
- Revisions from the loop show as versions with a « Revenir » button. Changed blocks get a 2 s highlight and an `aria-live` announcement.
- Light/dark tokens, focus ring, targets ≥ 44 px, FR/EN strings.
- Screenshots in light, dark, 360 px and 1280 px, reviewed before delivery (`scripts/canvas_ux.js`).

## 7. Tests (new)

**`tests/test_canvas_inspect.py`**
- One positive and one negative fixture per code.
- A clean-document corpus with zero sev ≥ 2 findings.
- Measured-feedback validation (bad ids and non-bool values dropped).
- `measure()` matches the export sizes.

**`tests/test_canvas_remedies.py`**
- split, merge, compact, convert and shorten (with a fake llm), each preserving figures and citations, each producing a valid doc.

**`tests/test_canvas_iterate.py`** (fake model)
- improvement accepted;
- trade (OVERFLOW → THIN+RHYTHM) rejected;
- oscillation stop;
- budget stop;
- invalid JSON → repair → `rule_choice`;
- touched blocks untouched;
- Faucon single pass;
- steps emitted.

**Other tests**
- `tests/test_deck_pptx_measure.py`: identical export with the log on and off.
- Existing tests to pass unchanged: `test_canvas_intent.py`, `test_canvas_progressive.py`, `test_canvas_placeholders.py`, `test_canvas_edit_pass.py`, `test_canvas_whole.py`.

## 8. Benches and acceptance

**New:** `scripts/inspect_bench.py` with `evals/canvas/inspect_cases.json` (120 defect-injected docs built from existing fixtures, plus 40 clean). It reports per-code precision and recall, false findings on clean docs, score before/after the deterministic pass, and before/after the loop (with `rule_choice` and with the live model).

**Gates to enable `BIRD_INSPECT` in prod:**

| Gate | Threshold |
|---|---|
| Code precision | ≥ 90 % |
| False sev ≥ 2 findings on clean docs | ≤ 5 % |
| deck_quality_bench, bench_design_flex, bench_canvas_whole, doc_bench | no regression |
| trigger_bench | unchanged |
| Added loop latency p95 | ≤ 8 s |
| Tokens per turn | ≤ 600 |

The numbers are recorded in docs/CANVAS.md. Also update docs/HARNESS.md (loop budgets) and docs/ROADMAP.md.

## 9. Risks

| Risk | Mitigation |
|---|---|
| Noisy findings annoy users | The precision gate comes first. Sev-1 findings never call the model and never auto-apply except RHYTHM with a single candidate. |
| `measure()` cost on 40-slide decks | 400 ms cap and fallback, measured in the bench. |
| Silent changes | Every pass is its own version with « Revenir » and a step line. Blocks the user touched are excluded. |
| The `density` schema addition | Optional enum, old docs unaffected, covered by a test. |
| Merge conflicts in canvas.js | Lot 0 is done first. New UI lives in a separate `canvas-quality.js` module imported by canvas.js. |

## Files

**New**
- birds/canvas/inspect.py, birds/canvas/remedies.py, birds/canvas/iterate.py
- birds/web/static/canvas-quality.js
- scripts/inspect_bench.py, evals/canvas/inspect_cases.json
- tests/test_canvas_inspect.py, tests/test_canvas_remedies.py, tests/test_canvas_iterate.py, tests/test_deck_pptx_measure.py

**Modified**
- birds/canvas/deck_pptx.py, birds/canvas/dsl.py (density only), birds/canvas/progressive.py, birds/canvas/turn.py, birds/canvas/templates.py, birds/canvas/export.py
- birds/web/canvas_web.py
- birds/web/static/canvas.js, canvas.css, i18n strings
- docs/CANVAS.md, docs/HARNESS.md, docs/ROADMAP.md

**Code anchors verified at HEAD b2b0693**

| File | Anchors |
|---|---|
| birds/canvas/deck_pptx.py | `fit` l.147, `items_list` l.220, `DRAW` l.712, dispatch l.815, `build` l.789, `to_bytes` l.845 |
| birds/canvas/intent.py | `schema` l.44, `_convert` l.646, `MAX_TOKENS` 120 / `BUDGET_S` 4 l.33-34 |
| birds/canvas/patch.py | `apply` l.74, `direct_ops` l.666 |
| birds/canvas/layouts.py | `fits` l.118, `pick` l.158 |
| birds/canvas/placeholders.py | `clean` l.381, `leaks` l.420 |
| birds/canvas/templates.py | `check` l.164, `next_steps` l.192 |
| birds/canvas/progressive.py | `check_figures` l.575, `balance` l.694, `has_visual` l.716 |
| birds/canvas/turn.py | `memo_line` l.736 |
| birds/web/canvas_web.py | `_step` l.541 |
| birds/web/static/canvas.js | `fitSlides` l.3187 |
| birds/harness/workbook/ops.py | `validate` l.264, `apply` l.348, `replay` l.373 |

Parts use the key `"t"` for their type, not `"type"`.
