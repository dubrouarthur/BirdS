# Classeur : le tableur de Bird

Quelqu'un joint son fichier Excel (`.xlsx`, `.xlsm`) ou un CSV : Bird l'interroge, le vérifie, corrige ses formules,
l'améliore et le rend en nouvelle version téléchargeable — son propre classeur, avec tout ce qu'il contient.

## Ce que fait le module

| Demande | Ce que fait Bird | Où |
|---|---|---|
| « corrige les formules », « Tout corriger » | l'audit trouve les points, chaque correction est calculée par le harnais puis appliquée en **version N+1** | `audit.py`, `ops.py` |
| « mets la colonne CA en euros », « fige l'en-tête », « mets l'en-tête en gras », « ajuste les colonnes » | patch de mise en forme | `ops.py` |
| « convertis en tableau Excel », « supprime les doublons » (avec accord), « trie par CA » | patch de structure ; les références suivent | `ops.py` |
| « remplace les RECHERCHEV par des RECHERCHEX » | même résultat vérifié cellule par cellule, sinon refus | `ops.op_replace_lookup` |
| « fais un tableau croisé CA par région et produit dans une nouvelle feuille », « ajoute un total de CA par région » | feuille « Synthèse » en formules SOMME.SI.ENS (vérifiées par le moteur) ou en valeurs | `query.write_result` |
| « explique la formule de G5 » | la formule en noms français, sa valeur, ses antécédents ; le modèle explique, ses chiffres sont vérifiés | `hooks.explain` |
| « quel est le CA par région ? » | calcul simple : la fiche de données existante (`analysis`), décidée par le **même** appel | `analysis/hooks.py` |
| requête multi-feuilles (filtre, jointure, recherche, colonne calculée, regroupement, tableau croisé) | grille de résultat avec la provenance de chaque ligne (« Ventes!lignes 4,7 ; Prix!ligne 3 ») | `query.py` |

## Principes

- **Le modèle décide, le harnais exécute.** Un seul appel structuré par tour (`workbook/planner.py`) : intention
  (`query | edit | audit | explain | formula_help | none`), patch, requête ou plage à expliquer, contraints par un
  schéma construit sur le classeur (feuilles, régions, en-têtes, constats `F1…Fn` en énumérations). La réponse est
  validée pour de vrai (`ops.validate`, `query.run_query`), réparée une fois, sinon les règles (`rule_plan`) prennent
  le relais — indices et filet de secours seulement. Pour un calcul simple, le même appel porte la spécification de
  l'analyse (`analysis`) : jamais deux appels.
- **Rien n'est inventé.** La carte vient des résultats du harnais : résumé des changements écrit à partir des faits
  des opérations appliquées (`summary.py`), diff des cellules (avant → après), constats, grille de requête. Les
  chiffres de la réponse du modèle sont vérifiés (`verify.check_numbers`) ; sinon la phrase du harnais la remplace.
- **Portail de formule.** Toute formule écrite par Bird ou tapée dans la grille : analysée, feuilles et noms connus,
  évaluée sans erreur sur chaque cellule cible (sauf si elle gère l'erreur, SIERREUR…), pas de fonction matricielle
  dynamique. Refus explicite : « Formule refusée : #DIV/0! en I4 ». Les valeurs ne peuvent jamais commencer par
  `= + - @` (injection). Les données qui ressemblent à une formule (une cellule CSV « =HYPERLINK(…) », un texte « =… »
  d'Excel) restent du texte partout (`values.Text`, `values.put`) : jamais calculées, jamais réécrites en formule ; à
  l'export CSV elles sont préfixées « ' ».
- **Moteur de formules maison** (`formula.py`, `functions.py`) : `formulas` (EUPL) et `pycel` (GPL-3) refusés pour
  leur licence. Analyseur Pratt sur le tokenizer MIT d'openpyxl, ~95 fonctions (agrégats, conditionnels, logique,
  recherches, texte, dates, rangs), références multi-feuilles, noms définis, références structurées `TPrix[Tarif]`,
  colonnes entières, cycles, budget (200 000 cellules, 2 s). Une fonction inconnue rend la cellule « non vérifiable
  par Bird » : la formule est gardée, Excel la calcule à l'ouverture, sa valeur n'est jamais devinée.
- **Français d'abord.** Formules affichées avec les noms français et « ; » (RECHERCHEV, SOMME.SI.ENS, SIERREUR) ;
  le fichier les stocke en anglais avec « , » et les préfixes `_xlfn.`. Bascule « Noms anglais » dans la grille.
- **Sans état côté serveur.** Le navigateur garde le fichier d'origine (IndexedDB, sur cet appareil) et le journal
  des patchs avec la pièce jointe ; chaque tour et chaque appel `/api/workbook/*` les renvoie, le serveur rejoue le
  journal dans un dossier temporaire puis l'efface. Annuler = retirer le dernier patch ; version N = les N−1 premiers.
- **Conservation dite, jamais silencieuse.** Inventaire des parties du fichier à l'ouverture (formes, segments,
  chronologies, sparklines, contrôles, règles x14, fils de commentaires, styles de graphique, XML personnalisé,
  macros, tableaux croisés, liaisons externes) ; à l'export, comparaison avant / après partie par partie. Les macros
  `.xlsm` sont gardées telles quelles (jamais exécutées), les tableaux croisés sont actualisés à l'ouverture.

## Interface

- **Carte dans le chat** (`workbook.js`, chargé à la première carte) : fichier et statistiques, puce de version
  « v3 », résumé des changements, diff (formules en chasse fixe, anciennes valeurs barrées, 12 lignes puis
  « + N autres »), « Annuler » / « Rétablir », « Voir dans le classeur », audit avec « Tout corriger », grille de
  requête et graphique avec citation, avis de conservation, 2-3 suites cliquables, ligne de confidentialité.
  Continuité : chaque tour qui modifie le classeur réaffiche la carte avec la nouvelle version.
- **Grille à côté du chat (plein écran au choix)** : sur ordinateur (> 1 000 px), « Ouvrir » / « Voir dans le
  classeur » / « Ouvrir comme classeur » l'affichent dans le panneau du canevas, à droite du chat (`canvas.js` `host()` :
  séparateur redimensionnable, Échap, focus rendu à la carte, barre latérale repliée). « Plein écran » la passe en
  fenêtre modale et « Afficher à côté du chat » la ramène, même cellule, même défilement ; le choix est retenu dans ce
  navigateur (« bird.wb.full »). Téléphone et tablette : plein écran comme avant. Panneau étroit (requêtes de
  conteneur `wbpane`) : boutons en icônes (avec infobulle) sous 900 px, versions, Annuler, Demander à Bird et Télécharger derrière
  « ⋯ » sous 560 px, onglets en liste sous 480 px ; la grille se redessine quand le panneau change de largeur
  (`ResizeObserver`, seulement si les lignes, colonnes ou volets visibles changent). « Demander à Bird » garde la
  grille ouverte à côté du chat. Continuité : quand un tour (ou « Annuler » / « Rétablir » d'une carte) crée une
  nouvelle version, la grille ouverte à côté du chat se recharge aussitôt, cellules modifiées en teinte, annoncée
  (« Classeur à jour : version N ») ; son « Annuler » n'agit donc jamais sur une version que la personne n'a pas vue.
  La même conversation rechargée (synchronisation) garde la grille ouverte ; une autre conversation la ferme.
  `role="grid"`, lignes et colonnes virtualisées (50 000 lignes ≈ 1 000 nœuds), en-têtes figés, volets figés du fichier
  (lignes **et colonnes**, gardées tant qu'elles laissent 40 % du panneau au défilement), titres fusionnés, onglets de feuilles (liste déroulante sous 640 px), barre de
  formule, somme / moyenne / nombre de la sélection, clavier (flèches, Tab, Origine/Fin, Ctrl+flèches, Pages,
  Maj+flèches, F2/Entrée, Échap, Suppr, Ctrl+C en TSV, Ctrl+Z), menu de colonne (tri, largeur, formats), versions,
  téléchargement `.xlsx` (nom `classeur-bird-vN.xlsx`) ou CSV de la feuille. Cellules modifiées : teinte + coin
  marqué ; erreurs : icône + texte rouge.
- **Accueil** : « Tableur » dans « Commencer par » et « / » ; la demande attend dans la zone de saisie et le
  sélecteur de fichier s'ouvre. Les fiches de données d'un Excel ou CSV offrent « Ouvrir comme classeur ».

## Limites (v1)

Écriture par openpyxl : formes, segments, sparklines, règles x14 et fils de commentaires sont perdus à
l'enregistrement — dit à l'ouverture et à l'export. Pas de fonctions matricielles dynamiques, LAMBDA, LET, ni de vrai
tableau croisé (pivotCache) : une feuille de synthèse en SOMME.SI.ENS à la place. Fichiers de 2 Mo en ligne. Le tri
et le filtre de la grille s'appliquent au fichier (patch annulable) : pas de vue filtrée seule. Voir
`docs/ROADMAP.md` (item 30).

## Mesures

`docs/measures/spreadsheet-2026-12-03.md` ; commandes : `scripts/workbook_eval.py --rules --ops`,
`scripts/trigger_bench.py` (famille `workbook`), `tests/e2e/workbook.spec.js`.

---

## Summary (EN)

**Workbook** lets a user attach their own Excel (`.xlsx`, `.xlsm`) or CSV and have Bird query it, audit it, fix its
formulas, improve its formatting and structure, and give it back as a new downloadable version. One structured
planner call per turn decides (schema built from the workbook's sheets, regions, headers and audit findings); the
harness validates and applies typed patches, with a formula gate (parse, known names, no error on target cells, no
regression when replacing lookups) and no formula injection. Our own bounded formula engine (~95 functions; the
`formulas`/`pycel` licences were refused) checks every value; unknown functions are labelled, never guessed. Cards
are built from harness results only: change summary, cell diff, undo, audit, query grid with provenance, preservation
notice, 2-3 next steps. The server is stateless: the browser keeps the file and the patch log, the server replays it
per request. Parts openpyxl drops on save are reported, never silently lost; macros are kept, never run.
