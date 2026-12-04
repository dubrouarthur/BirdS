# Noms mal orthographiés et marques « [n] » — mesures avant / après (4 décembre 2026)

Signalement du propriétaire (« bizarre ce n entre crochets »), en production :

> **Qui était george brassen ?** — 2 étapes : Fiche encyclopédique « George Brassen » (terminé, 0,8 s), puis
> Recherche web « "george brassen" » (SearXNG, automatique, 3,2 s).
> « Je n’ai rien trouvé de fiable sur « george brassen » [n]. Les résultats renvoyent à d’autres personnes ou à des
> pages sans ce nom [n]. Précisez l’entreprise, le domaine ou la ville concernée pour mieux chercher. »

## Causes

| # | Défaut | Cause racine |
|---|---|---|
| 1 | « [n] » affiché | Les notes du harnais écrivaient le gabarit lui-même : « réponds d'après ses résultats ci-dessous, **en citant [n]** » (`person.lookup_note`) et « … qui nomment cette personne, **en citant [n]** » (`person.web_note`), y compris quand aucun résultat ne nommait la personne. Le petit modèle a recopié le jeton. Aucune étape ne retirait une marque non numérique : `citations.reconcile` ne vérifie que `[chiffres]`, et le rendu (`markdown.js`) laissait `[n]` en texte. Aucun gabarit, jeu d'entraînement ni exemple du dépôt ne contient « [n] » dans une réponse d'assistant (recherche sur `birds/`, `data/`, `evals/`, `bench/`). |
| 2 | « george brassen » non résolu | La règle du 02/12 (« Arthur Dubrou » devenu « arthur du roi ») faisait de **tout** autre nom une puce « Vouliez-vous dire … ? », jamais la fiche, même pour la faute de frappe d'un nom célèbre. Wikipédia proposait bien « Georges Brassens » (`entity._spelled`), la fiche était écartée, puis la recherche web portait sur l'orthographe fautive entre guillemets. Si la suggestion de Wikipédia manquait, rien d'autre n'était essayé. |
| 3 | « Précisez l'entreprise, le domaine ou la ville » | Phrase unique de la note « personne » (`person.web_note`, `lookup_note`, `web_down_note`, et le texte sans web d'`entity._miss`), écrite pour un inconnu vivant (« Arthur Dubrou »), servie aussi pour « qui **était** … ? ». |
| 4 | « renvoyent » | Le modèle lui-même : le mot n'est dans aucun gabarit ni aucune note (recherche sur tout le dépôt). Rien de codé en dur ; noté pour le jeu v4 (`docs/TRAINING_V2.md` § 8). |

## Corrections (générales, côté harnais)

- **Citations validées par le harnais.** `citations.strip_placeholders` retire tout jeton de gabarit (« [n] »,
  « [k] », « [x] », « [ ] », « [?] », « [source] », « [réf.] », « [^n] ») hors code, sans toucher aux cases de liste
  (« - [ ] »), aux liens (« [x](url) »), au JSON vide (« [] ») ni aux vraies marques ; appelé en fin de tour par l'agent (toutes surfaces,
  sauf une réponse structurée JSON, qui est une donnée) et
  en tête de `strip_footer` (chat). `markdown.js` les masque aussi pendant le flux. Une phrase qui dit seulement
  qu'on n'a rien trouvé (« Je n'ai rien trouvé de fiable sur X [1]. ») perd ses marques et n'en reçoit jamais
  (`reconcile`, `attribute`) ; une phrase qui continue sur un fait (« … mais il est né à Sète en 1921 [1] ») est
  vérifiée comme avant. Chaque `[k]` restant correspond toujours à une source du tour (inchangé : `reconcile`).
- **Les notes ne montrent plus de gabarit.** Elles donnent les vrais numéros des résultats qui nomment la personne
  (« ([1], [3]) »), ou demandent explicitement « sans aucune marque de citation » quand rien ne la nomme.
- **Résolution d'orthographe** (`birds/harness/spelling.py`, `entity._lookup`). Une fiche d'un autre nom est servie
  pour une personne seulement si les trois conditions tiennent : (a) forme de faute de frappe (`typo_of` : mêmes mots,
  chacun à 1 lettre près jusqu'à 6 lettres, 2 au-delà, 3 au plus en tout, première lettre juste sauf « h » muet, mot
  de 3 lettres ou moins exact) ; (b) nom **célèbre** : l'élément Wikidata a une page dans au moins 30 éditions de
  Wikipédia (`FAMOUS`, sitelinks, une requête de plus seulement dans ce cas) ; (c) les mots de contexte de
  l'utilisateur, s'il en donne qui décrivent quelqu'un (« plombier à Lyon »), sont sur la page. Sinon, la puce
  « Vouliez-vous dire … ? » reste (« Sophie Bernardi », « Luc Moreau », « Anne Roux », « Thomas Durand »). Quand
  Wikipédia ne suggère rien, les variantes au « s » final (« Georges Brassens ») sont demandées en une requête
  (`entity._variant`). Une correction est dite légèrement : la note demande « Georges Brassens (orthographe
  corrigée) » une seule fois, la fiche porte la ligne « Orthographe corrigée (demandé : « george brassen ») », et
  une puce « Je cherchais bien « george brassen » » relance la recherche sur l'orthographe exacte. Les entreprises
  et lieux gardent la correction sans condition de notoriété (comportement inchangé), désormais signalée de même.
- **La recherche web essaie la forme corrigée.** Après une correction, une recherche du modèle qui contient
  l'orthographe fautive reçoit la forme corrigée en requête alternative (`ctx.spelling`, `tools/web.web_search`).
- **Clarification typée** (`person.clarify`) : « qui était … ? » → « son époque ou son domaine (musique,
  littérature, politique, sciences…), ou l'orthographe exacte du nom » ; personne vivante → « son métier, son
  entreprise ou sa ville, ou l'orthographe exacte » ; entreprise, lieu, autre : leur propre question. Le registre
  des entreprises n'est proposé que pour une personne vivante.

Ce qui reste au modèle : le choix des outils (le routeur décide d'appeler la fiche), la phrase de réponse. Les
règles écrites ici sont des garde-fous sur ce que l'utilisateur voit, pas un routage.

## Mesures

Jeu fixe, hors ligne (réponses Wikipédia / Wikidata reconstituées au format des API dans
`tests/fixtures/entity/spelling.json`, le bac à sable n'atteint ni Wikipédia ni Wikidata : HTTP 403 du proxy de
sortie). « Avant » = le code de `c54dc96` (archive Git) sur les mêmes cas.

| Mesure | Avant | Après |
|---|---|---|
| `scripts/spelling_eval.py` — noms célèbres mal orthographiés résolus (george brassen ×3 formes, victor ugo, einstien, emanuel macron, marseil, airbuss, EN « who was george brassen ») | 0/9 | **9/9** |
| — négatifs gardés en question ou non « corrigés » (Sophie Bernardi, Luc Moreau, Anne Roux, Thomas Durand, « george brassen, plombier à Lyon », Marie Curie exact, redirection « Einstein ») | 7/7 | **7/7** |
| — jetons de citation retirés / textes légitimes intacts (dont JSON « [] », listes, liens, code) | 8/16 | **16/16** |
| — clarification adaptée (« qui était » → époque, domaine ; jamais entreprise, ville) | 0/4 | **4/4** |
| **Total `spelling_eval`** | **15/36** | **36/36** |
| `scripts/trigger_bench.py` | 14691/14691 | **14736/14736** (+ familles `spelling_typo` 28/28 et `citation_tokens` 17/17 ; aucune régression des 14691) |
| `node --test tests/js/*.mjs` | 529/530 | 531/532 (+2 tests) |
| `pytest -q -n 4` (machine partagée, charge ~60) | — | 7882 réussis ; 6 échecs de durée ou d'environnement, aucun lié au lot : `test_canvas_media`, `test_canvas_docs`, `test_deploy`, `test_workbook_formula` passent relancés seuls ; `test_demo_studio_turn_starts_fast` (0,93 s pour 0,35 s) et le test de performance du rendu échouent de même sur le code d'avant |
| Tests ciblés (`test_spelling`, `test_person`, `test_documents_api`, `test_answers*`, `test_grounding_citations`) | — | 354/354 |

L'échec JS restant, avant comme après, est le test de performance du rendu (« under 30 ms ») : 59 à 132 ms mesurés
ici, sur une machine partagée avec plusieurs suites de tests en parallèle ; il échoue de la même façon sur le code
d'avant.

Captures regardées (fiche corrigée, scénario local, données de la fixture, aucun tiers contacté, pas de défilement
horizontal à 360 px) : `docs/screenshots/spelling-card-1440-light.png`, `spelling-card-1440-dark.png`,
`spelling-card-360-light.png`, `spelling-card-360-dark.png`.

Vérification en conditions réelles : `scripts/identity_live_check.py` a deux cas de plus (`brassens_typo`,
`brassen_none`, contrôle `no_token`), à lancer contre le point d'accès live (`BIRD_BASE_URL`) ; non lancé ici (pas
d'accès au modèle depuis le bac à sable).

## Restes

- La notoriété se lit sur Wikidata : si Wikidata est indisponible au moment de la question, la faute de frappe
  redevient une puce (choix prudent).
- Une vraie personne peu connue dont le nom est à une lettre d'une célébrité et qui ne donne aucun contexte verra la
  fiche de la célébrité, avec « orthographe corrigée » et la puce « Je cherchais bien … » pour revenir à son nom.
- Le routeur par règles n'offre pas la fiche pour un nom tout en minuscules après « qui était » (le modèle la
  choisit en production) : volontairement inchangé, c'est au modèle de décider.

## Revue contradictoire du 4 décembre (après `f967dd1`)

La revue a montré que le retrait des jetons était trop large : il effaçait du vrai texte entre crochets (« x[n] »,
« X[k] », « [X] », « […] », « Oui [x] Non [ ] », « [no] »), y compris dans les documents du canevas et du studio,
et cassait du JSON écrit au milieu d'une phrase. Corrigé :

- **Motif resserré, identique côté serveur et navigateur.** Jetons retirés : `[n]`, `[^n]`, `[?]`, `[#]`, `[N°]`,
  `[numéro]`, `[source(s)]`, `[réf.]`, `[réf. nécessaire]`, `[citation (nécessaire)]`, `[1-n]`, sans distinction de
  casse. Seulement après un mot suivi d'une espace, juste après une ponctuation finale, ou en début de ligne, et
  seulement si une espace, une ponctuation ou une vraie marque suit. Jamais après « : », « , », « = », « ( », jamais
  sur une ligne qui ressemble à des données ou du code (`{`, `":`, ` = `). `[ ]` n'est retiré que devant une
  ponctuation ou une vraie marque. `[k]`, `[x]`, `[…]`, `[...]`, `[no]` ne sont plus des jetons. « né [n][1] » garde
  son espace (« né [1] »).
- **JSON détecté pour de vrai** (`json.loads`), dans `strip_placeholders` lui-même : une réponse qui commence par un
  lien (« [Georges Brassens](…) est né [n]. ») est nettoyée sur le chemin de l'agent.
- **Navigateur : seulement pendant le flux d'une réponse** (`citesPending`), jamais dans un canevas, le studio ou un
  document de l'utilisateur. `markdown.js` exporte `stripPlaceholders` ; `tests/js/fixtures/placeholder_pairs.json`
  (33 paires, sortie du serveur) est rejoué en JS, et un test vérifie que les deux listes de jetons sont le même texte.
- **Clarification par type en production.** `entity._miss` calcule le type (Wikidata, description de l'entrée
  proche, mots de la demande : « l'entreprise », « où se trouve ») et le range dans l'étape (`info["kind"]`) ; les
  notes `lookup_note`, `web_note`, `web_down_note` le lisent. Une personne proche décédée (date de mort Wikidata, ou
  dates du résumé si Wikidata est indisponible), sans mot de contexte, donne « son époque ou son domaine » même au
  présent (« qui est george brassen »).
- **Aucune requête de plus.** Les variantes au « s » partent dans la même requête que la recherche Wikipédia
  (l'API Action répond à `list=search` et `titles=` ensemble) ; la notoriété se lit sur la requête Wikidata de la
  fiche (tous les sitelinks, seulement quand le nom a été corrigé). Requêtes HTTP par recherche de fiche, sur le jeu
  fixe (20 cas, réponses reconstituées) :

  | | `c54dc96` | `f967dd1` | Après la revue |
  |---|---|---|---|
  | p50 / p95 / max | 5 / 5 / 5 | 6 / 6 / 7 | **5 / 5 / 5** |
  | Personne privée sans fiche (« Lucien Barbezat ») | 3 | 4 | **3** |
  | « george brassen » (suggestion) | 5 | 6 | **5** |
  | « georges brassen » (variante au « s ») | 3 (non résolu) | 7 | **5** |

  Le réseau du bac à sable n'atteint pas Wikipédia : le nombre d'allers-retours est mesuré, pas la latence réelle.
- **Une chose (pas une personne) trouvée seulement par la variante au « s »** devient une puce « Vouliez-vous
  dire … ? », sauf si un mot de contexte de l'utilisateur est sur la page (« Lydias » → puce ; « Lydias, le royaume
  antique » → fiche).
- **Requête alternative du modèle conservée** : corrigée si elle contient la faute, laissée telle quelle sinon ; la
  forme corrigée ne prend la place que s'il n'y en avait pas.
- **Puce « Je cherchais bien … »** : son texte (« … avec cette orthographe exacte ») coupe la correction pour ce tour
  (`spelling.keeps`, lu par `entity._lookup`), et une deuxième puce porte sur le sujet de la fiche (par type).
- **Risque accepté mesuré** : trois quasi-célébrités sans contexte (« Jean Gabain », « Michel Platine », EN « Tom
  Hank ») reçoivent la fiche de la célébrité, marquée « orthographe corrigée » : 3/3, compté à part
  (`accepted_risk_card_shown`), hors total.

| `scripts/spelling_eval.py` (jeu élargi, 65 cas) | `c54dc96` | `f967dd1` | Après la revue |
|---|---|---|---|
| noms mal orthographiés résolus | 0/10 | 10/10 | **10/10** |
| gardés en question / non corrigés | 7/8 | 7/8 | **8/8** |
| jetons retirés / vrai texte intact | 22/39 | 17/39 | **39/39** |
| clarification (note web) | 0/4 | 4/4 | **4/4** |
| clarification d'un échec par type (entreprise, lieu, autre) | 0/4 | 1/4 | **4/4** |
| **Total** | **29/65** | **39/65** | **65/65** |
| Banc des déclenchements | 14691/14691 | 14736/14736 | **14757/14757** (`citation_tokens` 38/38, dont 24 négatifs) |

Contrôles après la revue : `ruff check birds tests scripts` propre ; `node --test tests/js/*.mjs` 532/533 (seul
échec : le test de performance du rendu, 55 à 103 ms sous une charge de ~45, identique sur `c54dc96`) ;
`pytest -q -n 4` 7923 réussis, 8 échecs : `test_static_payload_budget` (+1 012 octets de `markdown.js`, budget
relevé à 3 297 000 avec la mesure notée, repasse), `test_deploy`, `test_draw`, `test_search_review`,
`test_web_images` (passent relancés seuls), `test_demo_studio_turn_starts_fast`, `test_rich_renderer_node_unit_tests`
(durée, comme avant) et `test_harness_time_budget_ends_with_a_clean_answer` (échoue de même sur `c54dc96` et
`f967dd1`).
