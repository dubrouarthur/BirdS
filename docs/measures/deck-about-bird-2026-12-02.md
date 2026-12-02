# Une présentation sur Bird lui-même — mesures du 02/12/2026

Bug en production (capture du propriétaire, 02/12/2026) : « Prépare une présentation sur bird models » a donné un deck
de 12 diapositives « Bird Models » dont la recherche n'utilisait pas les faits officiels de Bird (la fiche
`about_bird`, `birds/harness/tools/opendata/about.py`) et dont la couverture était un oiseau de dessin animé trouvé par
la recherche d'images.

## Cause

1. Le routeur nommait bien le sujet (Bird S 4B en réel : `office.subject = "bird models"`, `research = "entity"`).
   `grounding.build` appelait `lookup_entity`, qui sert bien la fiche officielle pour les noms de Bird… mais la fiche
   n'a pas de `qid` Wikidata : elle était écartée comme « pas une vraie fiche », puis **une recherche web sur
   « Bird Models »** prenait le relais (trottinettes de Miami, l'oiseau, le film de 1988).
2. Chaque diapositive refaisait une recherche web « {titre} Bird Models » : mêmes autres Bird.
3. Routeur coupé : « bird models » en minuscules n'était pas un indice (pas de majuscule) ; « présentation de Bird pour
   un investisseur » n'avait pas de « sur … » : aucune recherche du tout.
4. Images : la couverture et les images « Bird Models logo », « founder portrait » partaient dans Openverse / Commons.

## Correction (générale, le modèle décide)

- Catalogue : `catalog.RESEARCH_SOURCES` (`own` → `about_bird`) et deux exemples d'entraînement du module `office`
  (sujet « Bird Models », « Arthur Dubrou » ; le prompt du routeur, qui ne montre que le premier exemple, est inchangé).
- `about_intents.research_subject(subject, words)` : le sujet nommé par le modèle est-il Bird (nom entier de Bird,
  nom de produit, ou « Bird » seul à côté de mots de son monde : IA, investisseur, assistant, startup) ? Garde-fou :
  jamais quand la demande nomme un autre Bird (film, Eastwood, Charlie Parker, oiseau(x), Twitter, trottinettes,
  migration…). `research_hint(words)` : le filet du routeur coupé (noms entiers de Bird dans les mots).
- `grounding.decide` → `Choice.own` ; `grounding.build` appelle `about_bird` (local), garde toute la table « Repères »
  (12 lignes, 1 500 caractères au plus), la source est la page Presse (licence « texte officiel de Bird Models »), et
  **aucune recherche web** ; `grounding.note` : « Faits officiels de Bird Models (dossier de presse) », seuls faits sur
  Bird, aucun autre chiffre, un résultat web sur « Bird » parle d'un autre Bird. L'audit des chiffres tourne sur le
  corpus du dossier de presse : « a levé 12 millions d'euros », « fondée à Miami en 2017 » sont retirés (test).
- Pipeline progressif : une recherche web de diapositive qui nomme Bird n'est pas lancée (la fiche suffit) ; un
  résultat qui nomme « Bird » est écarté ; une diapositive sur un autre sujet (« petits modèles de langage énergie »)
  est cherchée comme d'habitude.
- Édition d'un deck sur Bird : `grounding.subject_of` reconnaît la page Presse citée et reprend la fiche officielle.
- Images : `birds/canvas/brand.py` — couverture et images dont la requête parle de Bird (nom, logo, marque, équipe,
  fondateur, siège…) : les visuels de Bird (`birds/canvas/brand/`, faits depuis les logos officiels par
  `press/src/deck_visuals.py` : l'oiseau sur obsidienne, la figure « à l'échelle » FR / EN, le logo, l'oiseau sur fond
  clair), chacun une fois, réservés sous verrou (les recherches sont parallèles), crédit « Visuel officiel de Bird
  Models », licence « © Bird Models », source la page Presse ; envoyés avec le deck (aucun tiers contacté). Les autres
  images restent cherchées normalement ; une image de banque qui montre un oiseau est refusée (espace réservé). Même
  règle sur le chemin `images.resolve` (deck qui cite la page Presse).

## Banc de bout en bout (`scripts/bench_deck_about_bird.py`, outils enregistrés)

Pipeline progressif réel (niveau Faucon), décision du routeur telle que Bird S 4B l'a écrite le 02/12/2026, outils
enregistrés (fiche `about_bird` réelle ; recherche web : les autres Bird ; images : un « oiseau de dessin animé » pour
toute requête qui dit « bird »), rédacteur scripté qui recopie les faits reçus. 8 demandes « oui » (FR/EN, deck et
document : Bird Models, bird models, Arthur Dubrou, « Bird pour un investisseur », Bird S 4B), 7 « non » (oiseaux,
film Charlie Parker, Twitter l'oiseau bleu, Bird de Clint Eastwood, trottinettes Bird, Arthur Rimbaud, bird migration).

| Mesure | avant (8cfcd8e) | après |
| --- | --- | --- |
| « oui » : faits officiels dans le plan + page Presse citée | 0/8 | **8/8** |
| « oui » : faits d'un autre Bird dans le deck (Miami, VanderZanden, Forest Whitaker…) | 6/8 | **0/8** |
| « oui » (decks) : couverture = visuel de Bird | 0/6 | **6/6** |
| « oui » : images d'oiseau de banque placées | 18 | **0** |
| « non » : fiche de Bird ou page Presse | 0/7 | **0/7** |
| « non » : visuels de Bird | 0 | **0** |
| routeur coupé, « oui » avec faits officiels | 0/8 | **8/8** |
| appels de recherche par deck « oui » | 11 à 19 (`lookup_entity`, `web_search`, `read_page`) | **1** (`about_bird`) |

Fichiers : `deck-about-bird-2026-12-02-before.json`, `-after.json`.

## En réel (Bird S 4B, endpoint de production)

- Routeur réel sur les 15 demandes (`--live`) : sujets nommés comme enregistrés ; mêmes scores après (8/8, 0/8, 6/6,
  0, 0/7, 0) — `deck-about-bird-2026-12-02-after-live-router.json`.
- Routeur **et** rédaction réels (`--live --live-writer`, outils enregistrés) : 8/8 faits officiels, 0/8 faits d'un
  autre Bird, 6/6 couvertures de Bird, 0 oiseau de banque ; 0/7 fiche ou visuel de Bird sur les « non » —
  `deck-about-bird-2026-12-02-after-live-writer.json`.
- Bout en bout dans l'application (serveur local sur l'endpoint réel, `scripts/deck_about_bird_shots.js`, web
  injoignable depuis ce bac à sable) : « Prépare une présentation sur Bird Models » ×4 (1440 / 360 px, clair / sombre),
  « slides about Bird Models » ×2, « fais un document sur Arthur Dubrou », « présentation sur les oiseaux » : fiche de
  recherche « Bird Models » / « Arthur Dubrou » marquée officielle, 7 à 12 diapositives, contenu tiré de la fiche
  (équipe française, Paris, Arthur Dubrou, Bird S 4B, 4 milliards de paramètres, environ 100 fois plus petit,
  installation, askbird.io), diapositive Sources « [1] Bird Models · dossier de presse — askbird.io/a-propos/presse
  (texte officiel de Bird Models) », couverture et 1 à 2 images = visuels de Bird ; **aucune requête vers un tiers,
  aucune erreur de page**. « Présentation sur les oiseaux » : pas de fiche ni de visuel de Bird.
- Captures regardées : couverture et diapositive de contenu, 1440 et 360 px, clair et sombre (couverture : l'oiseau
  sur obsidienne, titre lisible ; figure « à l'échelle » entière dans la moitié image ; logo entier).

## Bancs et tests

- `scripts/trigger_bench.py` : 11 142/11 142 → **11 168/11 168** ; nouvelle famille `grounding_own` (12 « oui » :
  fiche officielle routeur actif **et** coupé ; 14 « non ») : avant 14/26 (12/12 manqués), après **26/26** ; familles
  `about`, `about_cross`, `grounding`, `grounding_review` inchangées (97/97, 1 126/1 126, 41/41, 43/43).
- `tests/test_deck_about_bird.py` (55 tests) ; `ruff check birds tests scripts` propre ; `node --test tests/js/*.mjs`
  359/359 ; `pytest -n 8 --ignore=tests/test_core.py` : 5 830 réussis, 1 échec préexistant (il échoue aussi à 8cfcd8e
  sans ce changement : `test_quota_api::test_never_on_the_endpoint_of_the_user`) ; `test_crew::
  test_deck_runs_in_parallel_within_the_limits` échoue parfois au minutage sous charge, à 8cfcd8e aussi.

## Restes

- Un document (`kind = doc`) sur Arthur Dubrou n'a pas d'image d'en-tête dans le pipeline progressif quand le plan n'en
  demande pas : rien n'est ajouté (jamais la photo d'un homonyme).
- Vu pendant les captures, hors de ce changement : une diapositive dont la liste déborde est coupée en deux diapositives
  au même titre ; en anglais, la date de couverture (« 2 décembre 2026 ») et une puce « Une autre image, diapo 1 »
  restent en français.

## Revue indépendante (02/12/2026)

- **Faux déclenchement corrigé** : `about_intents._BIRD_WORLD` lisait « ai » dans le « j'ai » français. « j'ai adoré
  Bird, fais-en une présentation » (le film), « présentation sur Bird de Sylvia Plath, j'ai cours demain » recevaient la
  fiche de Bird. « ai » ne compte plus après une apostrophe. `grounding_own` : 26/29 → **29/29** (3 « non » ajoutés,
  0/17 faux) ; `trigger_bench` 11 171/11 171.
- **Règles de marque mesurées** : le banc mesure désormais les mots interdits dans le deck (matériel, modèle de base,
  où il tourne : regex + `birds.scoring.brand_violation`), les nombres absents du dossier de presse et de la demande,
  et le « 100 fois » sans « environ ». Écriture par le modèle réel, 2 passages avant : 0/8 et 0/8 règles enfreintes,
  0/8 et 1/8 nombres hors dossier (numéros d'étapes), mais **6/8 et 7/8 decks avec « 100 fois » sans « environ »**
  (surtout en KPI et en titre) — `deck-about-bird-2026-12-02-review-before-{1,2}.json`.
- **Correction** : `brand.approx` (deck ou document sur Bird seulement) remet « environ » / « about » devant « 100 fois »
  dans les points, textes, KPI, titres et notes (jamais dans une requête d'image). Après : 1/8 et 2/8 (titres pas
  encore couverts), puis titres couverts : **0/8** ; règles 0/8, nombres hors dossier 0/8, faits officiels 8/8,
  couvertures 6/6, 0/7 sur les « non » — `deck-about-bird-2026-12-02-review-live.json`.
- `pytest -n 8 --ignore=tests/test_core.py` : 5 842 réussis, 1 échec préexistant (`test_quota_api`) ; ruff propre ;
  `bench_grounding` inchangé.
- Restes notés : routeur coupé, « make slides about Bird the AI assistant » cherche « Bird the AI assistant » sur
  Wikipédia (indice seul, gardé seulement sur une vraie fiche) au lieu de la fiche de Bird ; « Bird Model » (déjà un nom
  de la fiche avant ce changement) prend la fiche même dans « le Bird Model de Lotka ».
