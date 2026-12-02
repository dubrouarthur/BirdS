# Audit des outils de Bird — mesures du 02/12/2026

Demande : « les outils marchent moyennement ». Chaque outil en ligne a été passé de bout en bout : routage, arguments
tels qu'un petit modèle les écrit, pannes des fournisseurs, fiche vide ou en erreur, réponse ancrée dans le résultat.
Tout est mesuré sur des jeux fixes, sans réseau (le proxy de cet environnement refuse les fournisseurs : HTTP 403),
avant (`d6140f4`, la base de la branche) et après.

Jeux et scripts :

- `scripts/tools_audit.py` : matrice de pannes, 15 outils en ligne × 10 pannes injectées par un transport simulé
  (délai dépassé, connexion coupée, DNS, HTTP 500 / 503 / 429 / 404, JSON vide, JSON cassé, page HTML de portail).
  Aucune réponse de fournisseur n'est imitée : le transport ne renvoie que la panne.
- `scripts/bench_tools.py` : `ARGS` (20 sorties de routeur à la façon d'un 4B), `MULTI` (8 demandes à deux modules),
  `PLACES` (6 cas du bug de production « pizzeria à Boulogne ») et le tour « classé » (web puis carte), plus la
  matrice ci-dessus en FR et en EN. Résultats : `tools-bench-2026-12-02-before.json`, `-after.json`.
- `scripts/trigger_bench.py` (ne doit jamais régresser).

Limites, dites franchement : aucune mesure du **modèle réel** n'a pu être faite ici (pas d'endpoint) ; le routeur
réel sur les nouveaux cas (`places_ranked`, `multi`) reste à mesurer avec `scripts/router_eval.py`. Les réponses
Nominatim / Overpass de la correction « Boulogne » sont un **échantillon construit à la main**, au schéma publié,
marqué comme tel (`tests/fixtures/places_boulogne_sample.json`), jamais montré comme réel.

## 1. Matrice d'audit (avant)

| Axe | Constat avant | Mesure |
| --- | --- | --- |
| Routage (banc fixe) | 5 914/5 914, toutes familles à 100 % | `trigger_bench.py` |
| Routage réel (dernière mesure, 27-28/11) | hybride 0,976 sur les familles de modules, p50 0,64 s | `docs/HARNESS.md` § 12 |
| Arguments à la façon d'un 4B | 13/20 : « 1 200 $ », « £50 », « 1,5k », « 1.200,50 » font tomber l'appel de conversion ; « yen » devient « YEN » (aucun taux) ; « XYZ » part à la BCE | `bench_tools.py ARGS` |
| Deux modules dans une demande | 0/8 : le routeur peut en décider deux, le harnais n'en faisait qu'un (8 modules faits sur 16) | `bench_tools.py MULTI` |
| Pannes : plantage | 2/150 (`read_page` sur délai dépassé et connexion coupée : exception httpx non rattrapée) | `tools_audit.py` |
| Pannes : texte brut montré | 123/150 (« HTTP 503 », « the service could not be reached (ReadTimeout) », en anglais dans un chat français) | idem |
| Pannes : réponse ancrée | 19/150 seulement disaient au modèle de ne rien inventer ; le reste : « Error: HTTP 503 » | idem |
| Pannes : DNS ou page HTML | 26/150 classées « bloqué par la politique de sécurité » (une panne, pas un refus) | idem |
| Reprises | une reprise sur délai dépassé (le budget de latence est déjà dépensé) ; aucune reprise sur 5xx pour la BCE (`convert_currency`) | idem |
| Fiche en panne | aucune : le tour finissait sur le seul texte du modèle | lecture du code (`widgets.build_widgets`) |
| Lieux d'un type autour d'une ville | 0/6 : « la meilleure pizzeria de Boulogne » lue comme un nom ; « Boulogne » = le Bois de Boulogne ; recherche par nom seulement (Nominatim) ; aucune autre commune proposée | `bench_tools.py PLACES`, bug de production |

Par outil (pannes, FR ; « reprise » : sur connexion coupée, 500 et 503 ; « délai » : requêtes faites quand le
fournisseur ne répond pas à temps, un second fournisseur compris) :

| Outil | plantages av./ap. | message brut av./ap. | règle « n'invente rien » av./ap. | reprise reset/5xx av./ap. (sur 3) | requêtes sur délai dépassé av./ap. |
| --- | --- | --- | --- | --- | --- |
| `get_weather` | 0 / 0 | 9/10 → 0/10 | 1/10 → 10/10 | 3 → 3 | 2 → 2 |
| `find_places` | 0 / 0 | 9/10 → 0/10 | 1/10 → 10/10 | 3 → 3 | 2 → 2 |
| `find_company` | 0 / 0 | 9/10 → 0/10 | 1/10 → 10/10 | 3 → 3 | 2 → 1 |
| `convert_currency` | 0 / 0 | 9/10 → 0/10 | 0/10 → 10/10 | 0 → 3 | 1 → 1 |
| `work_calendar` | 0 / 0 | 9/10 → 0/10 | 0/10 → 10/10 | 3 → 3 | 2 → 1 |
| `lookup_entity` | 0 / 0 | 9/10 → 0/10 | 1/10 → 10/10 | 1 → 1 | 1 → 1 |
| `get_statistics` | 0 / 0 | 9/10 → 0/10 | 0/10 → 10/10 | 3 → 3 | 2 → 1 |
| `find_tenders` | 0 / 0 | 9/10 → 0/10 | 0/10 → 10/10 | 3 → 3 | 2 → 1 |
| `find_papers` | 0 / 0 | 9/10 → 0/10 | 1/10 → 10/10 | 3 → 3 | 2 → 1 |
| `find_commune` | 0 / 0 | 9/10 → 0/10 | 1/10 → 10/10 | 3 → 3 | 2 → 1 |
| `get_quote` | 0 / 0 | 9/10 → 0/10 | 1/10 → 10/10 | 3 → 3 | 2 → 1 |
| `route_travel` | 0 / 0 | 9/10 → 0/10 | 1/10 → 10/10 | 3 → 3 | 2 → 2 |
| `check_identifier` | 0 / 0 | 0/10 → 0/10 | 10/10 → 10/10 | 0 → 0 | 1 → 1 |
| `water_quality` | 0 / 0 | 9/10 → 0/10 | 1/10 → 10/10 | 3 → 3 | 2 → 1 |
| `read_page` | 2 / 0 | 6/10 → 0/10 | 0/10 → 7/10 | 0 → 0 | 1 → 1 |

`check_identifier` était déjà exemplaire : VIES en panne, la vérification exacte locale reste donnée (« validité de
FORMAT SEULE »). `read_page` 7/10 : les 3 autres cas sont des pages lues (vides ou étranges), pas des pannes.
Météo, lieux, itinéraire : 2 requêtes sur délai dépassé = le second géocodeur (Photon), pas une reprise.

## 2. Corrections et chiffres avant / après

| Correction | Jeu | Avant | Après |
| --- | --- | --- | --- |
| Pannes en mots calmes et codées (`birds/harness/toolerrors.py`) : la trace montre une phrase FR/EN, le modèle lit « dis-le, n'invente aucune donnée » | `tools_audit.py` (150 cas, FR et EN) | brut 123, ancré 19, codé 0 | brut **0**, ancré **147**, codé **128/129** pannes |
| `read_page` ne plante plus sur délai / coupure (`guard.fetch`) | idem | 2 plantages | **0** |
| DNS ou page HTML : une panne, plus un « refus de sécurité » | idem | 26 « bloqué » | 0 montré comme refus |
| Reprise unique sur coupure ou 5xx pour les géocodeurs, l'annuaire, la BCE (`geo.get_json`) ; plus de reprise après un délai dépassé (`geo`, `opendata/http.py`) | idem | BCE 0/3 repris ; délai : 2 requêtes | BCE **3/3** ; délai : 1 requête (budget de latence tenu) |
| Fiche « Source momentanément indisponible » + « Réessayer » (renvoie les mots de la personne) | idem, fiches construites | 0 | **128** (une par panne codée) |
| Montants et devises comme un 4B les écrit (`catalog.check_args`) | `bench_tools.py ARGS` (20) | 13/20 | **20/20** |
| Deux modules décidés par le routeur : les deux faits (`router.Plan.found`, `agent`) | `bench_tools.py MULTI` (8) | 0/8 (8/16 modules) | **8/8 (16/16)** |
| Lieux d'un type : rang au singulier, ville avant bois, la plus peuplée d'abord, recherche par étiquettes OSM (Overpass) élargie 1,5 → 5 → 12 km, autres communes proposées | `bench_tools.py PLACES` (6) | 0/6 | **6/6** |
| « Meilleur / réputé / avis » : le web d'abord (cité [n]), la carte marque les lieux nommés par les pages | tour « classé » | `find_places` seul, 0 lieu | **web puis carte, 4 lieux, 2 nommés par la source** |
| Phrases de production au banc (`maps_category`) | `trigger_bench.py` | 38/41 (total 5 915/5 918) | **41/41 (5 918/5 918)** |

Banc des déclenchements : 5 914/5 914 avant, **5 918/5 918** après (4 phrasés ajoutés, aucune famille ne bouge).
Catalogue du routeur : inchangé (pas de nouveau module ; « au plus 2 modules » y était déjà écrit).

### Le bug de production « ou est la meilleure pizzeria de Boulogne » (02/12/2026)

Trois causes, corrigées comme une classe (`birds/harness/tools/places.py`, `geo.py`, `intents.py`) :

1. « la meilleure pizzeria de Boulogne » : le rang au singulier (« meilleure », « le meilleur », « la plus réputée »,
   « la mieux notée » après le type) n'était pas lu ; la phrase entière partait à Nominatim comme un nom.
2. « Boulogne » seul : le résultat le plus « important » est le Bois de Boulogne (un bois : rayons de 500 m à 1,5 km,
   aucune pizzeria). Pour un type de lieu, une commune passe avant un bois ou une rivière du même nom, la plus
   peuplée d'abord (Boulogne-Billancourt, 121 000 hab., avant Boulogne-sur-Mer, 40 000), et l'autre est proposée
   (« Vous pensiez à Boulogne-sur-Mer ? », sur la fiche, ou seule quand rien n'est trouvé), dans la langue du tour.
3. Nominatim cherche des **noms** : la plupart des pizzerias ne s'appellent pas « pizzeria » (« Il Forno »,
   `cuisine=pizza;italian`). Les lieux d'un type sont désormais cherchés par leurs **étiquettes OSM** via Overpass
   (25 types ; pizza : `amenity=restaurant|fast_food|…` avec `cuisine~pizza` ou `name~pizz`), élargis à 1,5, 5 puis
   12 km, puis par les noms (Nominatim) comme avant ; un échec d'Overpass garde la recherche par noms.
   `BIRD_OVERPASS_URL` (vide : coupé). Instance publique : 1 requête / 1,1 s par processus, cache d'une semaine.

« Meilleur » est un avis qu'OSM ne contient pas : le routeur décide `needs_web` sur un type de lieu (les mots de
rang en garde-fou, `places.wants_sources`), et le harnais lit d'abord le web (sources citées [n]), puis la carte, qui
marque les lieux que les pages nomment. Cet usage de `needs_web` reste **local au flux des lieux** (un autre chantier
câble `needs_web` pour les présentations et documents). Jamais de note inventée : le texte au modèle le dit.

Puces en anglais dans un chat français : les puces de suite sont validées par la langue du tour
(`nextsteps.wrong_language` rejette bien ces deux puces avec `lang="fr"`) ; la cause est en amont (langue du tour),
traitée par un autre chantier. Les nouvelles chaînes de ce lot (autres communes, fiche en panne) sont écrites par le
serveur dans la langue du tour.

## 3. Ce qui reste

- Mesurer en réel (endpoint Bird S 4B) : `router_eval.py` sur `places_ranked` et sur des demandes à deux modules ;
  enregistrer de vraies réponses Overpass pour la démo (`scripts/opendata_live.py`-like) une fois l'hôte joignable.
- La phrase finale du modèle n'est pas encore vérifiée après une panne (un garde-fou qui retirerait un chiffre de
  météo ou de cours inventé) : seule la consigne au modèle et la fiche le cadrent aujourd'hui.
- Horloge + météo dans la même demande : l'horloge (fiche calculée) cède toujours sa place à un appel préparé.

## Captures (Playwright, 1 440 et 360 px, clair et sombre, FR et EN)

- `tests/e2e/tooldown.spec.js` (démo, « /demo source indisponible : météo à Lyon demain ») : 8/8 passages, fiche
  calme, aucun texte de transport, « Réessayer » ramène la fiche météo enregistrée ; aucun tiers, aucune erreur CSP,
  pas de défilement horizontal.
- Fiche des lieux avec « Vous pensiez à une autre commune ? » et fiche « autres communes » seule : 12 captures sur un
  serveur de démo temporaire branché sur l'échantillon construit (non livré) ; aucun tiers, pas de débordement.
- `tests/e2e/maps.spec.js` (démo) : inchangé, passe.
