# Outils et fiches — passe 2 du 02/12/2026

Onze constats de l'audit des fiches (zone « outils ») traités. Rien ne touche au prompt, au routage ni au modèle :
le banc des déclenchements et les règles du routeur sont inchangés, aucun appel au modèle en ligne n'était donc à
mesurer (l'endpoint n'a pas été sollicité). Les mesures portent sur les puces, les fiches et le poids.

## Une seule rangée de puces pour toutes les fiches

Les suites d'une fiche (calendrier, école, entité, appels d'offres, articles, commune, trajet, eau, brief,
identifiant, cours, graphe de fonction) ne sont plus dessinées dans la fiche : `widgets.widgetAsks(w)` les donne à
`followups.js`, qui les place en tête de la rangée commune sous la réponse (2 quand Bird a écrit ses propres suites,
3 sinon ; jamais plus de 3). Chaque fiche finit sur sa ligne source et licence. Libellés courts et capitalisés,
séparés de la demande envoyée (« Comparer avec Ethereum » → `compare Bitcoin avec Ethereum` ; « Publiés cette
semaine » → `Appels d'offres maintenance informatique publiés cette semaine`). Nouvelles suites : entreprise
(« Comparer avec… » à compléter, « Actualités »), lieux (« Itinéraire vers le plus proche », par l'outil de trajet de
Bird), photos (« Plus de photos », « Fiche : … », d'après `picture_subject` du harnais), source indisponible
(« Chercher sur le web », la fiche garde « Réessayer »).

`node scripts/followup_chips_replay.mjs` (relecture déterministe, sans modèle) :

| Mesure | avant (f725fe8) | après |
| --- | --- | --- |
| puces de graphique qui cassent une chronologie ou ignorent les suites de la fiche (4 cas fixes) | 8 | **0** |
| bitcoin (fiche cours + clôtures quotidiennes) | En camembert · Ajoute une série · Trie par valeur | **Bitcoin sur 1 an · Comparer avec Ethereum** |
| PIB France / Japon (Banque mondiale, années) | En camembert · Ajoute une série · Trie par valeur | — (les suites de Bird seules) |
| chiffres mensuels de l'utilisateur | En camembert · Ajoute une série · Trie par valeur | Ajoute une série |
| catégories de l'utilisateur (régions) | En camembert · Ajoute une série · Trie par valeur | inchangé (voulu) |
| relecture du 28/11 : puces jugées G/W/F encore dessinées | 0 | 0 |
| relecture du 28/11 : rangées où une puce de fiche répète Bird | 0 | 0 |

Non fait, volontairement : « Autres établissements » (aucun outil ne liste les établissements : ce serait une impasse),
« Ouverts maintenant » et « Seulement les {cuisine} » (l'outil de lieux ne filtre ni l'un ni l'autre aujourd'hui).

## Graphique en courbe

- Axe des x : dates ISO, mois et années écrits dans la langue de l'interface (« juin », « juil. », « 24 nov. » pour le
  dernier point ; « janv. 2026 » quand l'axe change d'année), une étiquette par mois sur un axe quotidien long ; la
  dernière étiquette est toujours dessinée, celle d'avant s'efface si elles se touchent (`pickLabels`).
  Capture : « PIB France/Japon » à 360 px → 2010 · 2016 · **2025** (avant : 2010 · 2018).
- Même formatage dans l'infobulle et le tableau « Voir les données » (« 2 juin 2026 »). Le CSV garde l'ISO.
- Résumé (lecteurs d'écran) : dans le temps « Japon : 5 759,1 Md$ en 2010 → 4 186,4 Md$ en 2025 (plus haut
  6 333,8 Md$ en 2012) » ; pour des catégories « plus bas … , plus haut … ». Une seule précision par graphique
  (`seriesDigits`) : 4 190,0 et 6 333,8, jamais 4 190,01 à côté de 6 333,8.

## Sources et licences

| Fiche | avant | après |
| --- | --- | --- |
| Entreprise | Annuaire des entreprises | + **Licence Ouverte 2.0** (lien Etalab) ; activité NAF nommée (« Construction aéronautique et spatiale (NAF 30.30Z) », section NAF sinon) |
| Devises | BCE — taux de référence | + **réutilisation autorisée, source citée** (lien vers les conditions de la BCE) |
| Lieux | « Données © contributeurs OpenStreetMap (ODbL) » en texte | OSM et **ODbL** liés (opendatacommons.org) |
| Photos | « CC BY 2.0 » en texte | licence liée (Creative Commons, marque du domaine public), hors du lien de la photo |

`scripts/opendata_ui_smoke.js` vérifie désormais ≥ 2 liens dans la ligne source de `.widget-company`, `.widget-fx`,
`.widget-places` et de chaque photo, que la ligne source est la dernière de la fiche et qu'aucune puce n'est dans la
fiche.

## Fiches entreprise, lieux, météo

- Entreprise : les homonymes ouvrent leur fiche dans Bird (`Fiche entreprise SIREN 302609607`, enregistrement
  existant rejoué en démo) ; deux boutons au même style (Fiche officielle, Dirigeants) ; « Carte » retiré (la carte
  est au-dessus).
- Lieux : par lieu, un seul bouton « Itinéraire » (la fiche trajet de Bird, à pied jusqu'à 2,5 km, en voiture
  au-delà ; « au Train Bleu », jamais « à Le ») et un menu « ⋯ » (copier, itinéraire OSM, OSM, site, appeler,
  Wikipédia). À 360 px tactile : 3 boutons visibles pour 3 lieux au lieu d'environ 12 pastilles.
- Météo : les jours de la semaine sont des boutons (« Météo à Lyon mercredi 25 novembre » → nouvelle fiche, vérifié :
  2 fiches après le clic), nom accessible « lundi 23 : 9° / 5°, pluie 1,2 mm » ; la courbe horaire annonce ses valeurs
  (« 0 h 5°, 3 h 4°, … ; pluie : 0,2 mm à 19 h, … »).

## Texte

- Citations : espace insécable avant l'exposant et gluon (U+2060) après : plus de « ¹. » ni de « . » en début de ligne.
- Démo : « au taux de référence de la BCE du 20 novembre 2026 » (avant : `2026-11-20`) ; « Jours fériés du mois :
  **samedi 1er mai**, **Ascension** (jeudi 6 mai), **samedi 8 mai**, **Lundi de Pentecôte** (lundi 17 mai) » (avant :
  « 1er mai (1 mai 2027) … »).
- Démo, données non enregistrées : un trajet propose des trajets enregistrés (« Paris → Lyon en voiture », « Nantes →
  Saint-Nazaire à vélo ») ; l'eau du robinet propose la commune enregistrée (Roubaix). La démo lieux dit
  « boulangeries », plus « bakery ».
- **Bloqué** : `water.json` (eau du robinet en démo) n'a pas pu être enregistré : hubeau.eaufrance.fr est injoignable
  depuis cet environnement (proxy). `recorded_asks` proposera « Eau du robinet à Roubaix » dès que le fichier existera
  (`scripts/opendata_live.py --demo --record`) ; aucune donnée n'a été fabriquée à la main.

## Tests et poids

- `node --test tests/js/*.mjs` : 358/358 (nouveaux : `chart-axis.test.mjs`, `card-chips.test.mjs`, citation dans
  `rich.test.mjs`).
- `pytest -n 8 --ignore=tests/test_core.py` : tout passe sauf `test_quota_api.py::test_never_on_the_endpoint_of_the_user`
  (400 sur l'endpoint de l'utilisateur, sans lien avec cette passe : rien de ce chemin n'a été modifié). Nouveau :
  `tests/test_tools_pass2.py` (11 tests).
- `scripts/trigger_bench.py` : 11 052/11 052 avant et après.
- Navigateur, serveur démo de cette branche : `opendata_ui_smoke.js` (toutes les fiches + company, fx, places,
  images ; 360 et 1440, clair et sombre) OK ; `finance_ui_smoke.js` (bitcoin, compare, english) OK ;
  `plot_ui_smoke.js` OK ; `tests/e2e/route.spec.js` (12 fiches, puces) OK après l'ajout du clic sur la fiche
  d'accueil ; `identifier.spec.js` (36) OK ; `brief.spec.js` (23) OK.
- Poids statique : 2 617 905 → 2 639 878 octets (+22,0 ko bruts), plafond porté à 2 643 378.

## Revue indépendante (02/12/2026)

- **Camembert / tri sous une série temporelle** : le correctif ne couvrait que les puces de secours du client. Les
  prochaines étapes de Bird (modèle, ou script de démo `nextsteps.DEMO["chart"]`) passaient encore : sous « PIB de la
  France et du Japon depuis 2010 », la démo affichait « En camembert » et « Trie par valeur ». Garde-fou ajouté
  (`followups.breaksTimeline`, appliqué aux étapes de Bird dans `chipItems`) ; avant 2 puces fautives, après 0.
- **Mois** : `timeLike` acceptait tout mot commençant comme un mois (« Marseille », « Mayotte », « Decathlon ») ; la
  liste est désormais celle des noms et abréviations réels.
- **Menu « ⋯ » des lieux** : il ne se fermait ni par Échap ni par un clic à côté ni après une action ; il se ferme
  maintenant dans les trois cas (focus rendu à « ⋯ » sur Échap). Vérifié dans `opendata_ui_smoke.js places`.
- **« Trajet à pied de Le Havre »** : le départ suit la même contraction que l'arrivée (« du Havre », « des Halles »).
- Tests : `node --test tests/js/*.mjs` 359/359 ; `followup_chips_replay` 0 violation ; `opendata_ui_smoke`
  places / worldbank / company / fx / images aux 4 tailles et thèmes, tout passe.
- Reste ouvert : sous un graphique de source publique, la démo n'offre plus aucune puce (le modèle en écrit en
  ligne) ; `water.json` toujours à enregistrer ; URL des conditions BCE à vérifier hors bac à sable.
