# « Crée un document sur … avec des graphiques » : qualité du tour, avant / après (11-12/12/2026)

Origine : capture du propriétaire en production, « oulah n'importe quoi ». Demande : « crée un document sur la ville de
Saint-Cloud et mets-y des graphiques de l'évolution de la population à Saint-Cloud en France », Bird 35B Fast, mode
Agent. Résultat en production : 35 s, « Plan de travail · Fiche encyclopédique · Statistiques publiques · 2 sources » ;
une courbe Insee 2006-2023 **dans le chat** (axe 29 k → 30,2 k) ; dans le canevas un document v1 de **4 sections,
93 mots**, avec couverture et « Sommaire » (numéros de page tous à « 2 »), Sources écrites en une ligne, et **aucun
graphique dans le document**.

Banc : `scripts/doc_turn_quality_live.py` (nouveau). Vraie application (`create_app_from_env`, `/api/chat`), corps de
requête d'un premier message de la page (agent « auto » : la boucle d'agent du 35B, celle de la capture ; « on » lance
l'équipe), modèle `bird-35b-fast` en direct. Chaque tour est tracé : étapes et arguments, résultat des outils de
données, appels au modèle, document du canevas (blocs, parties, mots, graphiques, listes, règle du sommaire) et son
export .docx relu avec python-docx. La grille est notée par le code (`score`) ; rien n'est noté à la main. Données
brutes : `doc-turn-quality-2026-12-11-before.json`.

    source env.sh && .venv/bin/python scripts/doc_turn_quality_live.py --label after --out out/doc_quality
    .venv/bin/python scripts/doc_turn_quality_live.py --label canvas --only SC --canvas-only   # chemin create_in_canvas

## Conditions de mesure (à lire avant les chiffres)

- La machine de mesure ne sort que par un proxy HTTPS qui résout lui-même les noms. Le banc met `BIRD_PIN_DNS=0` (le
  réglage « derrière un proxy d'egress filtrant » du déploiement) et donne une adresse publique de remplacement aux noms
  qu'elle ne résout pas : le garde d'egress contrôle toujours chaque URL. Jamais dans le produit.
- `geo.api.gouv.fr` est injoignable d'ici (tunnel fermé) : pour les 3 communes du jeu, le code INSEE (92064, 69123,
  56260) vient d'une liste fixe ; la série elle-même vient d'Insee Melodi, en direct. `find_commune` échoue (Vannes).
- Recherche web indisponible sur cette machine (tous les moteurs refusés) ; Wikipédia a répondu 429 à plusieurs
  reprises (Vannes, 1er appel du tour canevas). La production a ces accès : VA et BZ sont pénalisés par ces conditions,
  SC, LY et CH beaucoup moins (leurs données viennent d'Insee / Eurostat, joignables).
- Créneau unique partagé : mêmes réglages que `documents_journeys.py --shared-slot` (un délai d'attente ne change pas
  de modèle).

## Grille (0, 1, 2 par ligne ; « – » : sans objet ou rien à juger)

longueur (≥ 600 mots : 2, ≥ 250 : 1) · structure (≥ 5 sections : 2, ≥ 3 : 1) · faits sourcés (sources listées et
outils réussis : 2) · graphique dans le document (série de l'outil, ≥ 5 points, dans le .docx : 2 ; quelques chiffres
recopiés : 1) · sommaire sensé (pas de sommaire sous 600 mots) · listes rendues en listes · honnêteté du graphique
(axe depuis zéro ou rupture visible) · suites (2 puces ou plus). Pas de document : aucune ligne « contenu » n'est
jugée (jamais de point gratuit).

## Résultats, avant

| Cas | Demande | Chemin | s | Document | Graphique dans le doc | Sommaire | Note |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Prod | Saint-Cloud (capture) | outils puis document | 35 | 4 sections, 93 mots | non (courbe dans le chat) | oui, pages « 2 » | 4/16 * |
| SC #1 | Saint-Cloud | todo, fiche, stats, `make_document` | 78 | 2 sections, 67 mots | non | non | 7/16 |
| SC #2 | Saint-Cloud | stats, `make_document` | 36 | 3 sections, 49 mots | non | **oui** (cover + sommaire pour 49 mots) | 6/16 |
| LY | Lyon + graphiques population | stats, `make_document` | 29 | **1 section, 16 mots** | non | non | 7/16 |
| VA | dossier sur Vannes | outils, lecture Wikipédia | 36 | **aucun document** (réponse de 2 phrases) | – | – | 0/8 |
| CH | chômage France + graphique | stats seulement | 14 | **aucun document** (1 phrase) | non | – | 0/12 |
| BZ | rapport Bretagne + chiffres clés | recherche (indisponible) | 5 | **aucun document** | – | – | 0/8 |
| SC canevas | Saint-Cloud, `make_document` retiré | fiche, stats, `create_in_canvas` | 119 | 4 sections, 701 mots | 2 points, « Source : vos chiffres » | oui | 12/14 |

\* Production notée sur la capture : longueur 0, structure 1, sources 1 (liste écrasée), graphique 0, sommaire 0,
listes 0, honnêteté 0, suites 2.

Sur les 5 demandes du jeu (un passage chacune, `before2`) : **0 document sur 5 au niveau attendu**, 3 sur 5 **sans
aucun document** alors qu'un document était demandé, **0 graphique dans un document** sur les 3 qui en demandaient,
3 courbes sur 3 tracées sans zéro ni rupture d'axe. Total : **13/60**.

Lecture des fichiers, en plus de la grille :

- SC #2 écrit « code INSEE : 92069 » : le vrai code est 92064 (celui de la série Insee du même tour). Un chiffre inventé
  est arrivé dans le document : rien ne contrôle les chiffres d'un document fait par `make_document`.
- SC canevas : 701 mots, mais une bonne part est du remplissage sans source (« La Seine traverse Saint-Cloud, créant
  une frontière naturelle… », causes supposées « coût du logement ») et une sous-partie « Ce qu'il faut vérifier » qui
  expose au lecteur la consigne interne. Les deux sources sont « Château de Saint-Cloud » et « Ordonnances de
  Saint-Cloud » (recherche du canevas) ; la fiche de la commune n'est pas lue en entier. Le graphique est fait des deux
  seuls chiffres du brief du modèle (2006, 2023) et étiqueté « Source : vos chiffres » alors que c'est l'Insee ; la
  courbe Insee de 18 points du même tour n'est plus montrée nulle part (ni chat ni document).
- Les suites proposées sont celles du modèle « rapport » (« Ajouter « Synthèse » », « Ajouter « Conclusion » »,
  « Tableau de synthèse ») : jamais « Ajouter le graphique de population », jamais propres au sujet.

## Ce que les outils ont rendu (Saint-Cloud)

- `lookup_entity` : 1 résumé Wikipédia de 3 phrases + 4 faits Wikidata (population 29 855 en 2023, pays, département,
  superficie 7,6 km²), puis la consigne « réponds en 2 ou 3 phrases à partir de ces éléments seulement ». Rien sur
  l'histoire, le patrimoine, l'économie, les transports.
- `get_statistics(population, Saint-Cloud)` : la courbe Insee `DS_POPULATIONS_HISTORIQUES`, 18 points 2006-2023 (min
  29 109 en 2013, max 30 193 en 2016), mais au modèle **deux chiffres seulement** (« 29 385 hab. en 2006 → 29 855 hab.
  en 2023 ») et la consigne « commente la tendance en 1 à 3 phrases ». Melodi renvoie aussi 1968, 1975, 1982, 1990 et
  1999 (28 158 → 28 157, mesure PSDC, population sans doubles comptes) : le filtre `PMUN` les écarte.
- Le modèle a ensuite écrit le document dans un seul appel `make_document` (titres + texte), avec ce qu'il avait : 2
  à 3 phrases par fiche, 1 à 3 phrases par série. C'est le chemin de la capture : même durée (29-36 s contre 35 s),
  mêmes étapes, même type de document (4 sections courtes et une « Sources » écrite par le modèle).

## Causes, dans le code

1. **Les résultats d'outils dictent une réponse de chat, même quand un document est demandé.**
   `birds/harness/tools/opendata/entity.py:699-707` (« réponds en 2 ou 3 phrases à partir de ces éléments
   seulement ») et `birds/harness/tools/opendata/stats.py:215-231` (« commente la tendance en 1 à 3 phrases », la série
   réduite au premier et au dernier point). Le modèle suit : 16 à 67 mots de document, ou pas de document du tout (VA,
   CH : la réponse de chat de 1-2 phrases termine le tour).
2. **Rien ne renvoie le modèle quand le livrable demandé n'a pas été fait.** `birds/harness/agentfirst.py:321-372`
   (`hint`) nomme `make_document` comme indice, `gives_up`/`should_send_back` (375-420) ne regardent que les échecs
   d'outils ; un tour « document » qui finit sur une phrase de chat passe (VA, CH, BZ).
3. **`make_document` ne sait faire qu'un document mince et sans figure.** Schéma `birds/tools.py:99-117` : `heading`
   + `content`, aucune consigne d'ampleur, aucun moyen de placer un graphique. La consigne d'agent
   `agentfirst.py:73-94` (METHOD) dit « le livrable se fait avec son outil » sans dire qu'un document sur un sujet réel
   se nourrit d'abord (lecture de l'article, séries) ni qu'il passe par le canevas, dont le pipeline (plan, faits,
   rédaction section par section, relecture : `birds/canvas/progressive.py`) écrit 10 fois plus (701 mots contre 67).
4. **Le graphique du tour n'entre jamais dans le document.**
   - Chemin `make_document` : `birds/web/canvas_web.py:2903-2973` (`_adopt`) convertit les arguments en document et
     ajoute des photos par section (une photo légendée « Population » là où la courbe était demandée) ; les graphiques
     du tour (`ctx.charts`, faits par `get_statistics`) ne sont pas proposés.
   - Chemin `create_in_canvas` : `agentfirst.py:769-781` ne transmet que `kind` + le texte du brief ;
     `birds/web/backends.py:4535-4548` relance le canevas avec `words = brief`. Le pipeline ne reçoit pas la série et
     redessine 2 points copiés du brief ; `canvas_web.py:2767-2781` (`settle_charts`) les prend pour « vos chiffres »
     parce que le brief est traité comme les mots de la personne. La courbe du chat disparaît dans ce chemin.
   - Le document **peut** porter un graphique : partie `chart` (`birds/canvas/dsl.py`), dessinée dans le canevas
     (`canvas-doc.js:318-327`, figure numérotée, légende, source) et exportée en .docx (`birds/canvas/docx_out.py:92-97,
     365-373`, image PNG). Le manque est l'acheminement, pas le format.
5. **Pas de contrôle des chiffres sur le document de `make_document`** (`_adopt`, `turn.finish_doc`) : « 92069 »
   inventé est passé. Le pipeline du canevas a le sien (`progressive.check_figures`), pas ce chemin.
6. **Sommaire et numéros de page factices.** `canvas-doc.js:42,50` et `docx_out.py:50,57` : sommaire dès 3 sections,
   quelle que soit la longueur (le commentaire de `birds/canvas/templates.py:33` dit pourtant « 4 sections ou plus ») ;
   couverture toujours pour un « rapport ». Les numéros viennent de la mise en pages A4 (`canvas-doc.js:541-553`) :
   couverture = page 1, tout le texte tient en page 2, d'où « 2 » partout.
7. **Listes écrasées.** `birds/canvas/dsl.py:926-940` (`flush`) joint les lignes consécutives d'un paragraphe ; une
   ligne « [1] Wikipédia… » n'est pas un élément de liste (`_BULLET`, `_ORDERED`, `dsl.py:118-119`) : « [1] …\n[2] … »
   devient un seul paragraphe ; « 1. a. 2. b. » écrit sur une ligne donne une liste d'un seul élément. Et la section
   Sources est écrite par le modèle, pas tirée des sources réelles du tour (`ctx.sources`).
8. **Courbe qui exagère.** `birds/web/static/chart.js:513-518` (`drawLine`) : l'axe part de zéro seulement si le
   minimum est inférieur à l'amplitude ; Saint-Cloud (29 109 à 30 193) part donc de 29 000, sans marque de rupture ni
   mention. L'export .docx, lui, part toujours de zéro (`birds/harness/office_media.py:642`) : le même graphique dit deux
   choses différentes à l'écran et dans le fichier.
9. **Série courte.** `stats.py:327` ne garde que `PMUN` (2006+) ; 1968-1999 (`PSDC`) sont rendus par Melodi et écartés.
10. **Suites génériques.** `birds/canvas/templates.py:192-260` (`next_steps`) : sections manquantes du modèle de
    document, « Tableau de synthèse », « Plus concis » ; rien sur le sujet ni sur le graphique montré.

## Plan de correction, par fichier

Chaque lot reste petit ; fichiers partagés signalés (*). Mesure après : même banc, même jeu, plus 2 passages de SC.

1. **Outils de données, consigne neutre** — `opendata/entity.py`, `opendata/stats.py` : la consigne de longueur ne
   s'applique qu'à une réponse de chat (« pour un document, utilise tous ces faits ») ; `get_statistics` rend au modèle
   la série entière (ou ses repères : min, max, années, variation) pour qu'il puisse analyser, sans rien recopier dans
   le chat. Tests : textes FR/EN des deux outils.
2. **Série longue et honnête** — `opendata/stats.py:_towns` : garder 1968-1999 (PSDC) avec 2006+ (PMUN) dans une seule
   série annotée (« population sans doubles comptes jusqu'en 1999, municipale depuis 2006 », comme les tableaux Insee),
   axe des années à l'échelle (années de recensement irrégulières). Test sur une réponse Melodi enregistrée.
3. **Le graphique du tour dans le document** —
   - `birds/web/canvas_web.py` (*) `_adopt` : les graphiques de `ctx.charts` de ce tour deviennent des parties
     `chart` (`inserts.chart_part`, origine « statistics », source et licence de l'outil) dans la section que le modèle
     désigne, sinon la section dont le titre parle de la série, sinon une section « Données » ; exportés en .docx par le
     code existant.
   - `birds/harness/agentfirst.py` (*) `adapt` / `_canvas` : `make_document` décrit pour l'agent avec un champ
     optionnel `chart` par section (l'id `c1` rendu par `get_statistics` / `make_chart`) — le modèle décide où, le
     harnais place la vraie série ; `create_in_canvas` emporte les ids des graphiques du tour.
   - `birds/web/backends.py` (*) (après `create_in_canvas`) : passer `ctx.charts` au plan du canevas (`p.charts`) ; le
     pipeline (`birds/canvas/progressive.py`) place ces séries au lieu d'en redessiner 2 points ; le brief du modèle
     n'est jamais traité comme « vos chiffres » (`settle_charts(..., words=<mots de la personne>)`).
4. **Le livrable avant la fin du tour** — `agentfirst.py` (*) : un tour dont la demande nomme un document (le plan de
   tâches le lit déjà) et qui finit sans livrable est renvoyé une fois au modèle (« le document demandé n'est pas
   fait ») ; consigne METHOD : un document sur un sujet réel se nourrit (fiche, lecture de l'article, séries) puis se
   fait dans le canevas (`create_in_canvas`), `make_document` restant pour une note courte écrite d'après la
   conversation. Entrées de catalogue + exemples d'entraînement + cas d'évaluation (les 5 demandes ci-dessus et leurs
   variantes EN).
5. **Profondeur du canevas sans remplissage** — `birds/canvas/progressive.py` : la fiche de la commune lue en entier
   (sections Histoire, Géographie, Patrimoine, Économie, Transports de l'article) comme faits numérotés ; une section
   sans fait la soutenant est fusionnée ou retirée plutôt que remplie ; jamais de « Ce qu'il faut vérifier » dans le
   texte (l'information va dans le compte rendu du tour).
6. **Contrôle des chiffres** — `canvas_web.py` (*) `_adopt` : les chiffres du document comparés aux résultats d'outils
   du tour (`progressive.check_figures`), comme dans le pipeline ; un chiffre sans source est retiré et signalé.
7. **Sommaire** — `birds/canvas/docx_out.py:look` et `birds/web/static/canvas-doc.js:look` (même règle, test qui
   compare) : sommaire à partir de 5 sections et d'environ 900 mots ; couverture d'un rapport à partir de la même
   longueur ; numéros de page masqués quand toutes les entrées tombent sur la même page. Capture claire / sombre,
   360 px et bureau.
8. **Listes et sources** — `birds/canvas/dsl.py:_content_parts` : une suite de lignes « [n] … » est une liste
   numérotée ; `birds/canvas/convert.py` (`make_document`) : la section Sources du document est celle des sources
   réelles du tour (`ctx.sources` : URL, titre, licence), jamais une ligne écrite par le modèle.
9. **Axe honnête** — `birds/web/static/chart.js:drawLine` : niveau (population, effectifs, unité « hab. ») depuis zéro ;
   sinon rupture d'axe dessinée et dite dans le texte alternatif ; `office_media.chart_png` aligné sur la même règle.
   Tests node (ticks, rupture) et pytest (PNG).
10. **Suites** — `birds/canvas/templates.py:next_steps` (et la réponse) : 2-3 suites concrètes tirées du tour
    (« Ajouter la courbe depuis 1968 », « Ajouter une section Transports », « Exporter en Word ») ; proposées par le
    modèle en sortie structurée validée, les règles du modèle de document en secours.

Fichiers touchés par cette mesure : `scripts/doc_turn_quality_live.py` (nouveau), cette page et ses données. Aucun
fichier du produit modifié.

## Après (11-12/12/2026)

Même banc, même jeu, même grille (`score` inchangé), même créneau partagé ; deux passages par demande au plus, plus
un passage du chemin canevas. Données brutes : `doc-turn-quality-2026-12-11-after.json` (`after`, `after2`,
`canvas_after`). Captures : `docs/screenshots/doc-turn-2026-12-11/` (clair, 1280 et 360 px ; tour rejoué dans la vraie
page depuis les événements enregistrés, `scripts/doc_turn_shots.js`).

### Ce qui a changé dans le produit

- **Données** (`opendata/stats.py`) : la série d'une commune est celle qu'Insee publie, 1968 → 2023 (PSDC jusqu'en
  1999, PMUN depuis 2006, sous-titre qui le dit) ; dans la boucle d'agent, l'outil rend **toutes les valeurs**, le
  minimum et le maximum avec leurs années, et dit quoi en faire dans un chat (1 à 3 phrases) ou dans un document
  (analyse, graphique placé). Un stock (population, PIB, créations) est marqué `zero` ; une courbe loin de zéro porte
  `axis_break`. Le 4B garde son texte entraîné.
- **Matière** (`opendata/article.py`, nouveau ; `opendata/entity.py`) : `lookup_entity` avec `article: true` apporte
  l'article Wikipédia par sections (géographie, histoire, patrimoine, économie…, ~12 000 caractères, sans les notes ni
  les liens) ; sur un tour qui demande un document, l'article vient par défaut (le « non » explicite du modèle reste un
  non). La consigne « 2 ou 3 phrases » ne vaut plus que pour une réponse de chat.
- **Le modèle décide** (`birds/harness/docturn.py`, nouveau ; 2 points d'accroche délimités dans `agentfirst.py`) :
  champs d'agent `chart` (par section : l'id du graphique du tour), `next_steps` (2-3 suites validées), `article` ; la
  description de `make_document` dit comment nourrir un document sur un sujet réel. Un document demandé et non fait
  renvoie le tour une fois au modèle (`agent.py`, bloc délimité « docturn »).
- **Le document complété par les outils** (`birds/canvas/fromtools.py`, nouveau ; appelé par `canvas_web._adopt`) :
  le graphique du tour entre dans la section nommée par le modèle (sinon celle qui parle du sujet, sinon « En
  chiffres »), en partie `chart` native : légende, source, licence, dessiné dans le canevas, image du .docx et du PDF ;
  les « [n] » deviennent des notes numérotées des vraies sources du tour ; une section « Sources » écrite par le modèle
  est refaite en liste des vraies sources ; une phrase dont un chiffre ne vient d'aucun outil est retirée
  (`progressive.check_figures`).
- **Page** : sommaire seulement à partir de 5 sections et 900 mots (`docx_out.look` = `canvas-doc.js look`, mêmes cas
  dans `tests/fixtures/doc_toc_cases.json`) ; aucun numéro de page quand toutes les entrées tombent sur la même page ;
  « [1] … » sur des lignes successives et « 1. … 2. … 3. … » écrit sur une ligne deviennent des listes (`dsl.py`).
- **Axe honnête, une règle** (`chartsense.look`, `chart.js lineAxis`, `previews.chartSvg`, `office_media.chart_png`) :
  depuis zéro pour un stock, sinon rupture d'axe dessinée (deux traits obliques) et dite au lecteur d'écran ; années
  de recensement à leur distance dans le temps.
- **Budget de recherches de l'agent** (`opendata/http.py`) : 12 requêtes de données ouvertes par réponse dans la
  boucle d'agent (6 pour le 4B) — voir `after2` ci-dessous.

### Résultats

| Cas | Avant (`before2`) | Après #1 (`after`) | Après #2 (`after2`) |
| --- | --- | --- | --- |
| SC Saint-Cloud + graphiques | 3 sections, 49 mots, pas de graphique, sommaire sur 49 mots — **6/16** | 2 sections, 53 mots (Wikipédia 429), **courbe Insee 1968-2023 dans le document et le .docx**, axe depuis zéro — **12/16** | 2 sections, 66 mots, graphique refusé (limite de recherches) — 8/14 |
| LY Lyon + graphiques | 1 section, 16 mots — 7/16 | 1 section, 40 mots (minimum 1982 analysé), courbe 1968-2023 dans le document — **12/16** | 2 sections, 231 mots, graphique refusé (limite) — 8/14 |
| VA dossier Vannes | **aucun document** — 0/8 | **6 sections, 281 mots** (histoire, géographie, transports, patrimoine, économie, tirés de l'article) — **11/12** | 2 sections, 59 mots — 8/12 |
| CH chômage + graphique | **aucun document** — 0/12 | 3 sections, 69 mots, graphique Eurostat dans le document — 11/16 | 2 sections, 71 mots, graphique dans le document, rupture d'axe dite — **12/16** |
| BZ rapport Bretagne | **aucun document** — 0/8 | **8 sections, 479 mots**, graphique dans le document — 11/14 | 6 sections, 457 mots — 11/12 |
| **Total** | **13/60 (22 %)** | **57/74 (77 %)** | **47/68 (69 %)** |
| SC chemin canevas | 4 sections, 701 mots, 2 points « vos chiffres » — 12/14 | — | 7 sections, 947 mots, pas de graphique — 12/14 |

Les dénominateurs varient : une ligne sans objet (pas de graphique demandé, pas de courbe dans le chat) n'est pas
notée ; « pas de document » n'est jamais un point gratuit (c'est 0 sur les lignes jugées).

Sur les 5 demandes : **5 documents sur 5** à chaque passage (avant : 2 sur 5) ; graphique du tour **dans le document
et dans le .docx pour 3 demandes sur 3** qui en demandaient au passage #1 (avant : 0 sur 3) ; **aucun sommaire
factice** (avant : 1, sur 49 mots) ; **aucune liste écrasée** ; courbes du chat honnêtes 2 sur 4 au passage #1 (les
deux séries de population, depuis zéro), puis 1 sur 1 au passage #2 (le chômage, rupture d'axe dite dans la spec et
dessinée) ; 2-3 suites à chaque tour, les premières proposées par le modèle et propres au sujet (« Ajoute une
section sur l'économie », « Compare Vannes à Lorient », « Ajouter le PIB par habitant »).

### Ce qui reste faible, et pourquoi

- **Longueur** : 0 ou 1 sur 5 demandes. La machine de mesure prend des 429 de Wikipédia (SC au passage #1 : fiche
  refusée, 53 mots) ; quand l'article arrive (VA #1, BZ), le document a 6 à 8 sections et 281 à 479 mots tirés de
  l'article, sans remplissage.
- **Passage #2** : la limite de 6 requêtes de données ouvertes par réponse (antérieure à ce lot) a été atteinte par la
  fiche seule (replis de Wikimedia sous 429) : `get_statistics` refusé, plus de graphique (SC, LY, VA). Corrigé
  ensuite (`MAX_CALLS_AGENT = 12` dans la boucle d'agent, test `test_the_agent_gathering_a_document_has_room…`),
  avec l'article par défaut sur un tour « document » : **ces deux corrections ne sont pas encore mesurées en direct**
  (plafond de 2 passages par demande atteint).
- Le chemin canevas (`create_in_canvas`) ne reçoit toujours pas les graphiques du tour (`backends.py`, `progressive.py`
  — fichiers partagés, non touchés) : 947 mots sourcés, sommaire légitime, mais pas de courbe.

Fichiers touchés par la mesure après : `scripts/doc_turn_shots.js` (nouveau), cette page,
`doc-turn-quality-2026-12-11-after.json`, `docs/screenshots/doc-turn-2026-12-11/`.


## Relecture avant production (12/12/2026)

Le correctif seul, appliqué sur l'arbre de production (`8edad2c`, sans les autres lots), même banc, demande SC :

| Passage | Conditions | Étapes | Document | Note |
| --- | --- | --- | --- | --- |
| `review_prodpatch` | Wikipédia : résumé lu, article refusé (429 sur cette machine) | fiche, série, `make_document` | 2 sections, 114 mots, courbe Insee 1968-2023 dans le document et le .docx, 3 suites du modèle | 12/16 |
| `review_prodpatch_article` | l'article lu (texte réel de la page Wikipédia, l'API étant en 429 ici ; la production la joint) | fiche + article, série, `make_document` | **6 sections, 581 mots** (présentation, histoire, géographie et transports, population analysée, économie, patrimoine), courbe dans « Population », 2 sources en notes, 3 suites propres au document | **15/16** |
| `review_prodpatch2` | fiche entière refusée (429) | série, `make_document` | 1 section, 127 mots, sans rien de mémoire | 12/16 |

Défauts trouvés et corrigés à la relecture (tests dans `tests/test_doc_turn_quality.py`, `tests/js/doc-turn-chips.test.mjs`) :

- contrôle des chiffres trop large : le résultat de `make_document` lui-même comptait comme « outil », donc une recette
  écrite sans recherche perdait « 250 g de farine » et toute sa « Préparation » ; et « mets-le dans un document »
  perdait les chiffres d'une réponse précédente. Contrôle seulement sur un tour qui a cherché son sujet
  (`fromtools.researched`), avec les messages de la personne, les réponses des tours précédents et le document ouvert ;
- une lettre recevait une section « Sources » après la formule de politesse : plus de graphique ni de sources ajoutés
  à une lettre ;
- graphique non placé par le modèle : « Histoire de Saint-Cloud » prenait la courbe de population avant
  « Population » ; ce que mesure le graphique décide d'abord ;
- puces : les demandes de la fiche (« Météo à Saint-Cloud demain ») passaient avant les suites du document ; un
  document fait ou modifié dans le tour mène désormais la rangée (`followups.chipItems`) ;
- article coupé après une initiale (« conçue par l'architecte J. ») ; article demandé puis refusé : l'outil disait
  encore « appelle lookup_entity avec article: true » (non mesuré en direct : au 3e passage la fiche entière était
  refusée) ;
- `docturn.missing` lisait `agentfirst.outages` d'un autre lot, absent de la production : lu avec `getattr`.

Captures du passage `review_prodpatch_article`, rejoué dans la page de production corrigée (clair et sombre, 1280 et
360 px) : `docs/screenshots/doc-turn-2026-12-11/review-prodpatch/`. « Au 1 janvier 2024 » y vient de la conversion de
la page HTML de Wikipédia faite pour la mesure (l'exposant « er » perdu), pas du produit ; « l'architecte J. » est la
coupe corrigée ensuite (`article.cut`).

## Deuxième relecture avant production (12/12/2026, production `9421de1`)

Le correctif seul, appliqué sur l'arbre de production actuel (`9421de1`, qui a reçu entre-temps « agent vs Qwen Code »),
sans les autres lots.

**Renvoi « document demandé, pas fait » (`docturn.missing`), faux déclenchements.** Jeu fixe de 29 demandes FR/EN
(`MISSING_CASES` dans `tests/test_doc_turn_quality.py`) : 14 demandent un document, 15 n'en demandent pas (pièces
d'une démarche, texte que la personne écrit elle-même, questions sur un document).

| | Documents demandés trouvés | Demandes sans document laissées telles quelles | Faux renvois |
| --- | --- | --- | --- |
| Avant le garde-fou | 14/14 | 9/15 | 6 (« donne-moi les documents nécessaires pour une carte grise », « I have to write a report…, any tips? »…) |
| Après | 14/14 | 15/15 | 0 |

Hors du jeu, 9 variantes écrites après coup : 9/9. Le garde-fou (`NOT_ASKED`, `OWN_WRITING`) ne fait que retirer un
renvoi, jamais en ajouter : un cas manqué retombe sur le comportement de production. L'article par défaut
(`asks_document`) suit la même lecture.

**Passage en direct** (`review2`, bird-35b-fast, même banc, même grille ; Wikipédia a répondu cette fois) :

| Cas | Étapes | Document | Note |
| --- | --- | --- | --- |
| SC | fiche + article (13 111 caractères), série Insee, `make_document` | **7 sections, 730 mots** (présentation, histoire, géographie, population analysée, économie, culture et patrimoine, transport), courbe Insee 1968-2023 depuis zéro dans « Population » et dans le .docx, 2 sources en notes, pas de sommaire, 3 suites du modèle | **16/16** |
| QA « Que peux-tu me dire sur la ville de Saint-Cloud ? » | fiche seule (974 caractères, pas d'article) | aucun (réponse de chat de 3 phrases, 2 suites) | – |

Chaque fait du document SC a été retrouvé dans l'article ou dans la série (Noviocentum, 1589, 1658, 1793, « 29 560
en 2020 », lignes de bus…). Captures rejouées dans la page (clair et sombre, 1280 et 360 px) :
`docs/screenshots/doc-turn-2026-12-11/review2/`. Le PDF (bouton « PDF » de la carte, impression du navigateur) :
4 pages A4, la figure Insee depuis zéro avec sa légende, source et licence, les notes, pas de sommaire
(`review2/sc-print-pdf-page3.png`).

Contrôles sur l'arbre de production corrigé : pytest complet 98 échecs, les mêmes 98 que la production seule (runner,
numpy absent ici), 11 998 réussis ; node 1187/1187 (production 1179/1179) ; banc des déclenchements 38565/38565 ;
`test_static_payload_budget` réussi.
