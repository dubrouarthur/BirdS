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
- **Lire avant d'agir, corriger une fois** (10/12/2026, `workbook/look.py`). Quand la réponse dépend de cellules que
  la carte du classeur ne montre pas (un « Objectif annuel » à côté du tableau, le titre en A1, la formule d'une
  cellule), le modèle répond `look {find: [textes], read: [plages]}` au lieu d'un plan : Bird cherche les textes
  (casse, accents et fautes proches tolérés, 8 cellules par texte), lit les plages (valeurs **et** formules, 120
  cellules au plus, en disant où il s'est arrêté), lui montre ce qu'il a lu (« Lu par Bird : … », 3 200 caractères au
  plus) et redemande le plan, sans `look` cette fois. Un plan que le classeur refuse (plage inconnue, formule refusée)
  revient au modèle **une** fois avec la raison. Trois appels au plus par tour (`MAX_ROUNDS`) ; un plan qui n'a besoin
  ni de lire ni d'être corrigé reste un seul appel, et les plans d'aujourd'hui (sans `look`) restent valides tels
  quels. Rien n'est écrit pendant la lecture. L'idée vient de Spreadsheet-RL (Chi et al., 2026, arXiv:2605.22642,
  CC-BY-SA-4.0) : des outils de lecture propres au tableur ; aucun code ni donnée de leur dépôt n'est repris.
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

## Contrat d'interaction : la sélection, les opérations, le calcul (10/12/2026)

Ce que la page envoie, ce que le modèle voit, ce que le harnais exécute. Chaque étape a son test.

| Étape | Contenu | Test |
|---|---|---|
| Page → requête | `attachments[].selection = {sheet, range, ranges?, soft?}`. `range` : la plage active (A1) ; `ranges` : toutes les plages d'une sélection Ctrl + clic (10 au plus, l'active en dernier) ; `soft: true` quand aucune puce ne dit que la demande porte sur la sélection (zone de message du chat avec la feuille ouverte à côté, panneau sur « Tout le classeur »). | `tests/js/workbook-app.test.mjs` (`selectionOf`, `openSelection`) |
| Requête → serveur | `WbSelection` (pydantic) : plages A1 seulement, 10 au plus, sinon 422 avant toute exécution. | `tests/test_workbook_api.py` |
| Serveur → harnais | `hooks.prepare(selection=…)` : une sélection `soft` n'est retenue que si les mots la désignent (« la sélection », « ces cellules », « ici », « ça », « cette colonne ») ; une sélection portée par la puce du panneau est la plage par défaut de la demande. | `tests/test_workbook_api.py`, `tests/test_workbook_planner.py` |
| Harnais → modèle | Ligne « Sélection : Ventes!E4:E15 (E Prix) ; 12 cellules, 12 nombres : somme …, moyenne …, min …, max … ; valeurs : … » (≤ 600 caractères, 8 valeurs au plus) : le modèle voit ce que la personne a sous les yeux. | `tests/test_workbook_planner.py` |
| Modèle → harnais | Une sortie structurée : chaque opération est un objet typé avec **ses** arguments (`sort_range {region, by}`, `style {range, bold, fill…}`, `set_formula {range, formula}`, `cond_format {range, rule, value, fill}`…), construit à partir de `ops._KEYS` ; `calc {fn, range}` pour un chiffre d'une plage (`sum, mean, median, min, max, count`). | `tests/test_workbook_planner.py` (schéma = `ops._KEYS`) |
| Modèle ⇄ harnais | `look {find, read}` : Bird lit et renvoie « Lu par Bird : Trouvé « Taux de remise » : Prix!D1 … », puis le plan ; un plan refusé revient une fois avec « Bird n'a pas pu exécuter ce plan : … ». `meta.rounds`, `meta.look`, `meta.refused` dans le reçu du planificateur. | `tests/test_workbook_planner.py` (lecture, refus, plans au format d'aujourd'hui) |
| Exécution | Les opérations passent `ops.validate` puis `ops.apply` : une nouvelle version, annulable. `calc` est calculé par `workbook/calc.py` : un chiffre, jamais une version. Une plage tapée dans la demande (« moyenne de E4:E7 », « somme de E4:E5, E12:E13 ») vaut sélection. | `tests/test_workbook_planner.py`, `tests/test_workbook_api.py` |
| Carte | `card.calc = {fn, label, range, value, text, unit, cells, filled, numbers, headers}` : le chiffre en grand, la plage, les colonnes lues, « Calculé par Bird sur N nombres (N cellules) », puis deux autres chiffres de la même plage en suites cliquables. | captures `calc-*` (10/12) |

Demandes couvertes sur la sélection : somme, moyenne, médiane, min, max, nombre ; tri de la colonne ; gras, italique,
souligné, alignement, couleur de fond ou de texte ; effacer ; graphique ; explication de la cellule. Sur le tableau :
ligne de total, format conditionnel (« mets en rouge les montants supérieurs à 1000 »), formule écrite dans une
cellule (« écris en J1 la somme des montants »), colonne calculée dite en mots (« 20 % du montant »).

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
  conteneur `wbpane`) : boutons en icônes (avec infobulle) sous 900 px, versions, Annuler et Télécharger derrière
  « ⋯ » sous 560 px (« Demander à Bird » reste dans la barre, en icône), onglets en liste sous 480 px ; la grille se
  redessine quand le panneau change de largeur (`ResizeObserver`, seulement si les lignes, colonnes ou volets visibles
  changent). « Demander à Bird » garde la grille ouverte, à côté du chat comme en plein écran. Continuité : quand un tour (ou « Annuler » / « Rétablir » d'une carte) crée une
  nouvelle version, la grille ouverte à côté du chat se recharge aussitôt, cellules modifiées en teinte, annoncée
  (« Classeur à jour : version N ») ; son « Annuler » n'agit donc jamais sur une version que la personne n'a pas vue.
  La même conversation rechargée (synchronisation) garde la grille ouverte ; une autre conversation la ferme.
  `role="grid"`, lignes et colonnes virtualisées (50 000 lignes ≈ 1 000 nœuds), en-têtes figés, volets figés du fichier
  (lignes **et colonnes**, gardées tant qu'elles laissent 40 % du panneau au défilement), titres fusionnés, onglets de feuilles (liste déroulante sous 640 px), barre de
  formule, somme / moyenne / nombre de la sélection, clavier (flèches, Tab, Origine/Fin, Ctrl+flèches, Pages,
  Maj+flèches, F2/Entrée, Échap, Suppr, Ctrl+C en TSV, Ctrl+Z, Ctrl+Y), menu de colonne (tri, largeur, insérer ou
  supprimer la colonne, formats), versions,
  téléchargement `.xlsx` (nom `classeur-bird-vN.xlsx`) ou CSV de la feuille. Cellules modifiées : teinte + coin
  marqué ; erreurs : icône + texte rouge.
- **Éditer comme dans Excel** (10/12/2026, `workbook-core.js` `parseTsv`, `pasteOps`, `fillOps`, `fillTarget`,
  `lineOp`, `widthChars`). Chaque geste est **un** patch validé, une version, annulable :
  - **Coller** une plage copiée d'Excel, de LibreOffice ou de Google Sheets (Ctrl+V sur la grille) à la cellule
    active : tabulations, guillemets, retours à la ligne dans une cellule, CRLF ; une cellule « =… » est collée
    comme formule (portail de formule), le reste comme valeurs (jamais réinterprétées) ; 200 lignes × 50 colonnes
    au plus (dit) ; la plage collée devient la sélection. Ce que Bird copie (Ctrl+C), Bird le recolle à l'identique.
  - **Recopier** : Ctrl+D (vers le bas) et Ctrl+R (vers la droite) recopient la première ligne / colonne de la
    sélection ; une formule est recopiée en références relatives (`fill: down|right`, traduite cellule par cellule
    par le serveur), une valeur est répétée. À la souris, la **poignée de recopie** au coin de la sélection
    s'étire vers le bas ou la droite (aucun texte n'est sélectionné en route, même au-dessus d'un graphique).
  - **Largeur de colonne** : glisser le bord droit d'un en-tête (l'en-tête suit le pointeur, la largeur Excel est
    écrite au relâchement, 4 à 80 caractères) ; double-clic sur le bord = largeur automatique.
  - **Lignes et colonnes** : clic droit (appui long sur téléphone, touche Menu ou Maj+F10 au clavier) sur un numéro
    de ligne → « Insérer une ligne au-dessus / en dessous », « Supprimer la ligne » (autant de lignes que la
    sélection en couvre, comme Excel) ; le menu de colonne offre les mêmes pour les colonnes. Une suppression
    demande l'accord avant d'être appliquée.
  - **Rétablir** : Ctrl+Y ou Ctrl+Maj+Z rend la version que Ctrl+Z vient de retirer (« Version N rétablie. »), tant
    que rien d'autre n'a changé le classeur (un tour du chat entre les deux : plus rien à rétablir).
- **Bloc « Mise en forme »** (07/12/2026, `workbook.js` `formatBar`) : au-dessus de la barre de formule, un groupe
  d'icônes avec infobulle et nom accessible : gras, italique, souligné, couleur du texte et remplissage (8 teintes
  chacune, « Automatique » / « Aucun remplissage »), alignement gauche / centre / droite, renvoi à la ligne, format
  de nombre (Standard, Nombre, Milliers, Euro, Pourcentage, Date, plus « Personnalisé » quand le fichier en porte un
  autre), une décimale de moins / de plus, « Effacer la mise en forme ». Il s'applique à toute la sélection (plages
  disjointes comprises) par le même patch validé et le même journal que le reste : opérations `style` et
  `number_format`, une nouvelle version, « Annuler » / « Rétablir », gardé dans le `.xlsx`. `style` accepte désormais
  `italic`, `underline`, `color` (hex ou `auto`), `fill` (nommé ou hex), `align`, `wrap`, `clear` (`ops._check_style` :
  toute valeur hors schéma est refusée avant d'appliquer quoi que ce soit). La grille montre ces formats : la fenêtre
  de lignes porte `styles` (`workbook_api.styles` : gras, italique, souligné, couleurs RVB, alignement, renvoi), les
  boutons reflètent la cellule active. Une mise en forme ne teinte pas les cellules « modifiées » et ne déplace pas le
  défilement. Panneau étroit (< 540 px, requête de conteneur) : le bloc se replie derrière un bouton « Mise en
  forme » (popover, Échap le ferme). Clavier : Ctrl/⌘+B gras, Ctrl/⌘+U souligné ; **Ctrl/⌘+I reste « Demander à
  Bird »** (l'italique n'a donc pas de raccourci : bouton seulement) ; flèches entre les boutons du bloc.
- **Sélection multiple, comme dans Excel** : glisser, Maj+clic (étendre), Ctrl/⌘+clic ou Ctrl/⌘+glisser (plages
  disjointes, 10 au plus), clic sur un en-tête de colonne ou de ligne (avec Maj ou Ctrl/⌘ aussi), coin en haut à
  gauche ou Ctrl/⌘+A (tout), Maj+Espace (ligne), Ctrl+Espace (colonne). Chaque plage a son contour et sa teinte, les
  en-têtes concernés sont marqués ; la barre d'état additionne toutes les plages (somme, moyenne, nombre) ; la zone
  de nom lit « B4:C8 +1 ». Copier garde une seule plage (plusieurs : message « copiez une plage à la fois ») ; Suppr
  vide toutes les plages. Tactile : toucher une cellule ou un en-tête, puis tirer la poignée ronde au coin de la
  sélection. Pendant un glissement seules les classes des cellules déjà dessinées changent (`paintSel`) : aucun
  nœud n'est reconstruit.
- **« Demander à Bird » : deux portées.** Le bouton de la barre (en haut à droite, Ctrl/⌘+I) porte sur **tout le
  classeur** : le panneau s'ouvre avec « Tout le classeur », sans puce de sélection (« Utiliser la sélection » la
  ramène). Le bouton Bird au coin de la sélection (« Demander à Bird sur B2:D14 », Alt+I au clavier) ouvre le
  panneau **avec** la puce de la plage. Ce bouton se place hors de la plage (jamais sur le texte sélectionné), suit
  le défilement, reste dans la vue quand la plage dépasse le panneau, disparaît pendant la saisie, un aperçu, ou
  pour une cellule vide seule.
- **Des tableaux du chat au tableur** : chaque tableau d'une réponse (barre du tableau : « Ouvrir dans le tableur »,
  « Tableur » sur téléphone) et chaque fiche de données collées complète s'ouvrent en un clic comme classeur (le
  tableau devient une pièce jointe CSV de la conversation, `tablekit.workbookFile`, événement `bird:table-workbook`),
  première ligne en en-têtes. Les nombres restent des nombres : « 1 234,5 » → 1234,5 ; « 12 % » → 12 affiché avec son
  signe (`model.book_from_csv` : une colonne dont toutes les valeurs finissent par « % » ; le nombre n'est jamais divisé, donc une saisie, une formule et l'export CSV lisent ce qui est écrit) ; « 12,50 € » → 12,5
  au format euro ; dates reconnues. La règle de continuité ne change pas : les tours suivants réaffichent la carte.
- **Panneau Bird dans le classeur** (`sheet-assist.js`, chargé au premier clic sur « Demander à Bird ») : on reste
  sur la feuille, Bird s'ouvre à côté de la grille (feuille du bas sur téléphone, repliable par sa poignée) et agit
  là. Dans les deux places du classeur : à côté du chat (le panneau s'ancre dans le volet du canevas : colonne à
  droite de la grille quand le classeur fait au moins 760 px de large, feuille du bas en dessous ; c'est la largeur du
  classeur qui décide, pas celle de la fenêtre, `fitAssist`) et en plein écran ; « Plein écran » ⇄ « Afficher à côté
  du chat » emporte le panneau, son brouillon et ses échanges. Les raccourcis sont posés sur la racine du classeur,
  quel que soit son hôte. Une version née d'un tour demandé dans le panneau ouvert est rechargée une seule fois, par
  le panneau (cellules sélectionnées, graphique montré) ; les autres (tour du chat, « Annuler » d'une carte) par la
  grille, et les cartes du panneau relisent alors « Annuler » / « Rétablir » dans le journal. Ouvert par le bouton au coin de la sélection (ou Alt+I, ou « Utiliser la sélection »), une puce de contexte « B2:D14 · Ventes » suit la sélection (amovible : la demande porte alors sur le
  classeur) ; 2 à 4 suggestions selon la sélection (expliquer une formule, trouver les erreurs, créer un graphique,
  analyser, nettoyer, ajouter une colonne calculée), simples indices : c'est le planificateur qui décide, avec une
  ligne « Sélection : Ventes!B4:D15 (B Région, C Produit, D Qté) » dans sa demande (les règles s'en servent comme
  plage par défaut). Chaque échange est un tour ordinaire de la conversation (la question y porte la plage), passe
  par le même patch validé et le même journal : version « v3 », nombre de cellules modifiées (marquées sur la
  grille, qui deviennent la sélection), « Voir », « Annuler » / « Rétablir » ; une suppression demande l'accord
  avec « Aperçu » (le patch rejoué en `dry_run`, rien n'est gardé côté serveur), « Appliquer », « Ignorer ». Une
  demande sans effet (« mets en euros » sur des euros) ne crée pas de version vide : « Rien à changer ». Une
  correction ne dépasse jamais la demande : « corrige les erreurs ici » ne touche que la sélection (aucun point
  corrigeable dedans : « Aucun point corrigeable dans B4:C10 », rien n'est modifié), « Corriger les 11 points
  restants » ou « corrige tout » portent sur le classeur (les suites proposées par Bird partent sans la plage).
  Une version annulée le reste (identifiants des patchs annulés gardés avec le fichier : la carte redessinée, un
  rechargement ou une version restaurée ne la remettent jamais ; seul « Rétablir » le fait) ; « Annuler » n'est
  offert que sur la dernière version. Un aperçu se termine dès qu'on modifie une cellule, et « Appliquer » rejoue
  le `dry_run` s'il ne suit plus le journal. Les
  graphiques du fichier et ceux ajoutés sont dessinés sur la feuille, à leur ancre, avec les valeurs lues par le
  moteur (jamais deux graphiques l'un sur l'autre) ; une formule est expliquée dans le panneau, ses antécédents
  en chasse fixe. Ligne d'énergie discrète sous chaque réponse quand le reçu en porte une, « Réessayer » en cas
  d'erreur. Clavier : Ctrl/⌘+I ouvre (sur tout le classeur) / ferme, Alt+I ouvre sur la sélection, F6 passe de la grille au panneau, Échap ferme le panneau seul ;
  le journal du panneau n'est pas une région live (la réponse est lue une fois, terminée, par `aria-live`) ; le
  focus reste sur l'action redessinée (« Annuler » après « Appliquer », « Rétablir » après « Annuler ») ; largeur
  réglable (300-560 px, clavier et souris). Téléphone : feuille du bas à 46 % de la hauteur, abaissée à 34 % après
  un aperçu ou un changement (la grille montre ce qui change), bandeau d'aperçu en haut de la grille. Un graphique
  des lignes sélectionnées s'intitule « Qté (lignes 4-15) », jamais « par Produit » (une barre par ligne, pas un
  total). Le tri place les erreurs après les valeurs, les vides en dernier, dans les deux sens (comme Excel).
- **Accueil** : « Tableur » dans « / » et « + Outils » (pas de carte sur l'accueil : la grille reste à trois grandes
  cartes et des rangées de quatre) ; la demande attend dans la zone de saisie et le sélecteur de fichier s'ouvre.
- **Sélection, suites du 07/12.** Dix plages au plus : un onzième Ctrl + clic laisse la sélection telle quelle et
  le dit (« Dix plages au plus dans une sélection : la vôtre est conservée. »), au lieu de remplacer la plage active
  sans un mot. Depuis le 10/12, une demande à Bird porte **toutes** les plages d'une sélection Ctrl + clic
  (`selection.ranges`, voir le contrat) ; la puce du panneau les compte (« D4:D5 · Ventes et 1 autre plage
  sélectionnée »). Ctrl/⌘+B met en gras
  sans replier le panneau latéral du chat. Les fiches de données d'un Excel ou CSV offrent « Ouvrir comme classeur ».

## Limites (v1)

Écriture par openpyxl : formes, segments, sparklines, règles x14 et fils de commentaires sont perdus à
l'enregistrement — dit à l'ouverture et à l'export. Pas de fonctions matricielles dynamiques, LAMBDA, LET, ni de vrai
tableau croisé (pivotCache) : une feuille de synthèse en SOMME.SI.ENS à la place. Fichiers de 2 Mo en ligne. Le tri
et le filtre de la grille s'appliquent au fichier (patch annulable) : pas de vue filtrée seule. Voir
`docs/ROADMAP.md` (item 30).

Mise en forme et sélection (07/12/2026), dit sans détour :

- Seules les couleurs RVB d'un fichier sont montrées dans la grille ; les couleurs de thème ou indexées d'Excel ne
  sont pas devinées (elles restent dans le fichier, intactes). Les formats conditionnels ne sont ni dessinés ni
  retirés par « Effacer la mise en forme ».
- Palette de 8 couleurs de texte et 8 remplissages : pas de sélecteur de couleur libre. Pas de taille ni de police,
  pas de bordures dans le bloc (l'opération `border` existe, sans bouton).
- Le renvoi à la ligne s'affiche sur deux lignes au plus dans des lignes de hauteur fixe (la grille virtualisée ne
  change pas la hauteur des lignes) ; Excel, lui, montre tout.
- 10 plages au plus par sélection ; une mise en forme de plus de 400 000 cellules (20 opérations de 20 000) est
  refusée avec un message. La barre d'état ne compte que les cellules chargées (50 000 au plus).
- Avec plusieurs plages, la puce du panneau Bird et la copie portent sur la plage active seulement.
- Le planificateur ne connaît pas encore les nouvelles clés de `style` (couleur, italique, souligné, effacer) : pas
  d'exemples d'entraînement ni de cas d'évaluation ajoutés. « Mets en rouge » demandé à Bird n'est donc pas garanti ;
  le bloc « Mise en forme », lui, les applique. À faire avec le prochain lot du planificateur.
- Édition (10/12/2026) : la poignée de recopie et le bord de colonne se tirent à la souris (sur téléphone : Ctrl+D
  n'existe pas, on passe par le panneau Bird) ; pas de recopie en série (1, 2, 3… ou janvier, février…) : une valeur
  est répétée ; un collage plein de formules dépasse vite les 20 opérations d'un patch (message « collez-les en
  plusieurs fois ») ; la confirmation d'une suppression est la boîte du navigateur ; « Rétablir » au clavier n'est
  gardé que pendant la session de la grille.
- Lecture (`look`) : une lecture par tour, 3 textes et 3 plages au plus ; pas encore mesurée en direct (pas de point
  d'accès pendant ce lot), ni l'effet des 200 exemples d'entraînement `workbook_look` (ils entrent au prochain
  mélange).
- « Ouvrir dans le tableur » : les fiches de données collées de plus de 60 lignes ne l'offrent pas (la fiche ne
  porte qu'un échantillon) ; un tableau de plus de 60 000 caractères dépasse la limite des pièces jointes texte.

## Mesures

`docs/measures/spreadsheet-2026-12-03.md`, `docs/measures/sheet-chat-2026-12-04.md` (panneau) ; commandes :
`scripts/workbook_eval.py --rules --ops` (bloc `scoped` : `router_data.WORKBOOK_SCOPED`),
`scripts/trigger_bench.py` (famille `workbook`), `tests/e2e/workbook.spec.js`, `tests/e2e/sheet_assist.spec.js`.

Mise en forme, sélection multiple, tableaux du chat (07/12/2026) : `tests/e2e/sheet_format.spec.js` (avec
`tests/e2e/sheet_tables_server.py` pour le tableau du chat) sur 4 configurations (1280 px et 360 px, clair et
sombre) : 4 / 4 ; `sheet_assist.spec.js` adapté aux deux portées : tout passe. Grille de 50 000 lignes
(`workbook.spec.js`) : 964 nœuds après défilement (plafond 2 000), inchangé. Tâches longues pendant 12 sauts de
défilement, même machine, 4 passes par chargement : avant (5bc98d9) 0 à 3 tâches de 53 à 64 ms par chargement sur
3 chargements ; après, 0 à 1 tâche de 51 à 58 ms sur 3 chargements : pas de régression mesurée (le seuil de 50 ms
du test est au niveau du bruit de cette machine, avant comme après). Routage inchangé : `trigger_bench.py` non
concerné. Poids : +48 ko pour `workbook.js`, `workbook-core.js` et `workbook.css` (chargés à l'ouverture d'un
classeur), +6 ko sur la page ; budget de `test_static_payload_budget` relevé à 3 940 000 (mesuré 3 920 251 avec le
travail en cours sur la phase de réflexion dans le même arbre).

Sélection et opérations « comme dans Excel » (10/12/2026) : `docs/measures/sheets-2026-12-10.md`
(`scripts/sheet_asks_eval.py`, 38 demandes : règles 15 → 34, Bird en direct 14 → 36, aucune réponse fausse).

Lire avant d'agir et éditer comme dans Excel (10/12/2026, même machine, avant = 5d30ee7, après = ce lot) :

| Mesure | Avant | Après |
|---|---|---|
| `workbook_eval.py --rules --ops` : intentions dans le périmètre des règles | 42/42 | 42/42 |
| idem, toutes les demandes (2 cas « lire d'abord » ajoutés, réservés au modèle) | 45/50 | 46/52 |
| idem, patchs valides / opérations attendues / cellules exactes | 30/30 | 31/31 |
| idem, depuis le panneau (`scoped`) : intentions, plage respectée | 19/19, 8/8 | 19/19, 8/8 |
| audit (12 défauts semés) : précision / rappel | 1,0 / 12/12 | 1,0 / 12/12 |
| `sheet_asks_eval.py --rules` (38 demandes) | 34 ok, 0 faux | 34 ok, 0 faux |
| `trigger_bench.py` | 33 150/33 150 | 33 150/33 150 |
| `tests/e2e/sheet_edit.spec.js` (collage, Ctrl+D, poignée, bord de colonne, Ctrl+Z / Ctrl+Y, lignes, colonnes ; 1280 et 360 px, clair et sombre) | — | 4/4 |
| `workbook.spec.js`, 50 000 lignes : nœuds après défilement | 964 | 974 (poignées) |
| idem, tâches de plus de 50 ms pendant 12 sauts (2 passes) | 12, 5 | 10, 6 (bruit de la machine) |
| poids statique (`test_static_payload_budget`) | — | +16,5 ko (`workbook.js`, `workbook-core.js`, `workbook.css`, chargés avec un classeur) |

Le mode règles ne demande jamais de lecture : ces chiffres disent que rien n'a régressé, pas ce que la lecture
apporte. Le gain se mesure en direct : `workbook_eval.py --cases live8` et les cas `m_look_*`, et le banc externe
`scripts/spreadsheet_rl_eval.py` (échantillon fixe des tâches `test_verified` de Spreadsheet-RL / SpreadsheetBench,
CC-BY-SA-4.0, **évaluation seulement**, téléchargé hors du dépôt ; verdicts `pass / wrong / none / trivial / unread`
sur les cellules de `answer_position`). Ce banc a été vérifié sur 4 tâches construites à la main (règles : 1 réussie,
2 sans édition, 1 triviale écartée) ; l'échantillon réel et les mesures en direct restent à faire quand le point
d'accès est rouvert. Entraînement : `birds/synth/work_v2.py` `workbook_look` (200 conversations lecture → plan,
FR / EN, sur des libellés posés à côté du tableau, que la carte ne montre pas ; texte de lecture produit par
`planner.look_turns`, le même qu'à l'inférence) ; 200/200 valides au générateur.
`scripts/office_edit_eval.py` mesure de même, en direct, 20 modifications de diapos et de documents (version
nouvelle, blocs non concernés intacts, bloc visé changé, suites proposées).

Voir Bird agir (E1, 10/12/2026) : chaque op appliquée devient un pas rejoué sur la grille ou la page (curseur
« Bird », sélection, ligne `aria-live`, Arrêter, carte « Annuler ce tour »), construit par le harnais à partir des
faits (`birds/harness/workbook/steps.py`, `birds/canvas/docsteps.py`), jamais du texte du modèle ; aucune op ni aucun
prompt nouveau. 250 ms par pas, 3 s au plus par lot, 24 pas au plus (12 pour un document) ; mouvement réduit : tout
d'un coup. `tests/e2e/bird_acts.spec.js` (classeur et document, 1280 et 360 px, clair et sombre, Arrêter, mouvement
réduit, aucun tiers, aucune erreur CSP) : 4/4 configurations. `trigger_bench.py` : 36 397/36 397, inchangé.
Empreinte du chemin 4B (`scripts/canvas_4b_fingerprint.py --check`) : identique. Poids : `bird-cursor.js` 17,7 ko et
`bird-cursor.css` 6,4 ko, chargés à la première action seulement (`import()`), jamais au premier écran.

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
« Ask Bird » in the workbook opens a Bird panel beside the grid (a bottom sheet on a phone or in a narrow pane)
instead of leaving the sheet, in both of the viewer's places (beside the chat, full screen; the panel moves with it): a removable « B2:D14 · Ventes » chip follows the selection, which reaches the planner as a « Selection » line;
its turns are ordinary conversation turns through the same validated patches (preview, apply, undo, versions),
charts are drawn on the sheet from engine values, formulas are explained inline (Ctrl/⌘+I, F6, Escape).
Since 07/12/2026: a **formatting bar** above the formula bar (bold, italic, underline, text and fill colour,
alignment, wrap, number formats, fewer / more decimals, clear formatting) applies to the whole selection through the
same validated patch and log (`style` now takes `italic`, `underline`, `color`, `fill` hex, `align`, `wrap`, `clear`;
the grid draws them; kept in the `.xlsx`); it folds behind a « Formatting » button under 540 px. Ctrl/⌘+B bold,
Ctrl/⌘+U underline; Ctrl/⌘+I stays « Ask Bird », so italic has no shortcut. **Excel-like selection**: drag,
Shift+click, Ctrl/⌘+click for up to 10 disjoint ranges, row / column heads, corner or Ctrl/⌘+A, Shift+Space,
Ctrl+Space, a touch grip; the status bar sums every range; copy stays single-range. **Two scopes for « Ask Bird »**:
the bar's button (Ctrl/⌘+I) asks about the whole workbook, with no selection chip; the Bird button at the
selection's corner (« Ask Bird about B2:D14 », Alt+I) opens the panel with the chip. **Chat tables** carry « Open in
the spreadsheet »: one click makes the table a workbook, header row kept, numbers kept as numbers (« 1 234,5 »,
« 12 % » as 12 shown with its sign, euros, dates). Limits: only a file's RGB colours are drawn (theme and indexed
colours are kept in the file, not guessed), wrap shows two lines at most, 8 + 8 colour palette, the planner does not
yet know the new `style` keys (toolbar only; training examples and evaluation cases still to add), pasted data cards
over 60 rows do not offer the button.
Since 10/12/2026: **read before acting** — when the answer depends on cells the workbook map does not show, the
planner answers `look {find, read}`; Bird searches the texts (case, accents, near spellings), reads the ranges
(values and formulas, bounded, says where it stopped), shows the model what it read and asks for the plan again; a
plan the workbook refuses goes back once with the reason (at most 3 calls; plans without `look` are unchanged).
Idea from Spreadsheet-RL (arXiv:2605.22642), our own code. **Editing as in Excel**: paste a range from Excel /
LibreOffice / Google Sheets (formulas through the formula gate), Ctrl+D / Ctrl+R and the fill handle (relative
references), drag a column edge (double-click: auto width), insert / delete rows from the row number's menu and
columns from the column menu (a deletion asks first), Ctrl+Y redo; each gesture is one validated patch and one
version. Measured: no regression in rules mode (42/42 in scope, 34/38 asks, trigger bench 33 150/33 150), new e2e
`sheet_edit.spec.js` 4/4 (1280 / 360 px, light / dark); the live measure of `look` and the Spreadsheet-RL sample are
still to run.
