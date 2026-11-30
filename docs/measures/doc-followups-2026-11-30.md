# Suivis sur un document : courbe, tableau, section nommée — avant / après (30/11/2026)

Retour du propriétaire : « insère cette courbe dans le document », « améliore la section 2 », « ajoute un tableau »
marchent mal — « le contexte est flou et Bird switch sur les mauvais outils ».

Ce que le code faisait (constaté) :

- **La courbe du tour d'avant n'arrivait au modèle que par une ligne de mémo de 400 caractères** (`history.chart_line`) :
  une série longue était coupée (« … »). « Insère cette courbe » demandait donc au modèle de recopier les chiffres
  à la main dans un bloc `::: chart`, et le contrôle de provenance (`figures.check`) retirait ensuite ce qui ne
  correspondait pas : « Le graphique attend vos chiffres ».
- **« La section 2 » était laissée au modèle** : il recevait tout le document avec des repères `[b1]`, `[b2]`… et
  devait choisir le bon `@replace` ; rien ne reliait « section 2 » ou « la partie sur le marché » à un bloc.
- **« Ajoute une courbe de l'évolution du chômage en France »** sur un document ouvert n'était pas une édition
  (« courbe » n'était pas un nom de partie) : graphique dans le chat, document inchangé. Même chose pour
  « transforme ce tableau en graphique » et « étoffe la section sur les prix ».

Ce qui change :

- `birds/canvas/inserts.py` : le graphique (ou le tableau) que la conversation contient déjà est **placé par le
  harnais**, à l'identique — lignes, unité, source —, là où la demande le dit (« à la fin », « après la section 2 »,
  « dans la section 3 », sinon avant la conclusion). Le navigateur envoie avec le document ouvert les deux derniers
  graphiques montrés (validés comme tout graphique de document) ; le dernier tableau est lu dans les deux dernières
  réponses. Seulement pour une demande qui ne dit rien d'autre (« ce graphique », « le tableau », pas « un graphique
  de… », pas « et commente-le ») : le reste est écrit par le modèle, qui reçoit alors le bloc exact à copier.
- `patch.named_target` : une édition qui nomme un bloc (« la section 2 », « la deuxième partie », « la partie sur
  le marché », « l'introduction ») est visée sur ce bloc : le modèle ne voit que lui et le réécrit (comme
  « Demander à Bird » sur un bloc). Jamais pour un ajout de section ni un placement relatif (« après la section 2 »).
- Une courbe, un graphe, un histogramme sont des parties du document ; « étoffe », « transforme » sont des verbes
  d'édition.
- Le descriptif du livrable donné au routeur (`turn.describe`) dit ce que la conversation contient (« dernier
  graphique de la conversation : « … » », « un tableau vient d'être écrit »).

Jeu fixe : `scripts/bench_doc_followups.py` — 32 suivis FR / EN sur un document (4 sections, un tableau) ou une
présentation ouverts, avec ou sans graphique / tableau dans la conversation ; famille `doc_followups` du banc. Point
d'entrée mesuré : `canvas_web.plan_for` côté serveur, sans modèle (le plan des règles, qui est aussi l'indice et le
filet du routeur) ; un plan direct est appliqué pour vérifier ce qu'il met dans le document. Même script avant et
après ; JSON : `doc-followups-2026-11-30-{before,after}.json`.

| Mesure                                                              | Avant (182ba2a) | Après   |
| ------------------------------------------------------------------- | --------------- | ------- |
| Suivis traités comme attendu                                        | 11 / 32         | 32 / 32 |
| — graphique de la conversation inséré à l'identique par le harnais  | 0 / 8           | 8 / 8   |
| — tableau de la conversation inséré à l'identique                   | 0 / 3           | 3 / 3   |
| — édition visée sur la section nommée                               | 0 / 8           | 8 / 8   |
| — nouvelle courbe / nouveau tableau : édition du document ouvert    | 7 / 9           | 9 / 9   |
| — tours ordinaires laissés tranquilles (« explique ce graphique »…) | 4 / 4           | 4 / 4   |
| Générations du modèle pour insérer la courbe                        | 1 (chiffres recopiés) | 0 |
| trigger_bench                                                       | 3613 / 3613     | 3645 / 3645 (famille `doc_followups` ajoutée) |
| Suivis du 29/11 (`canvas_followups`, 62 cas)                        | 62 / 62         | 62 / 62 |

Tests : `tests/test_canvas_inserts.py` (39 : les 32 cas + insertion ligne à ligne, validation de ce que le
navigateur envoie, tableau lu tel qu'écrit, cible, pile web sans génération), `tests/e2e/canvas_insert_chart.spec.js`
(démo, bureau et 360 px, clair et sombre : graphique dans le chat, document, « insère ce graphique dans le
document » → une section de plus, figure numérotée, aucune erreur).

À mesurer en direct (point d'accès du modèle indisponible ici, non exécuté) : `scripts/router_eval.py --canvas`
(les 32 cas y sont ajoutés avec le descriptif enrichi : le champ `canvas` du routeur doit dire « edit ») et un
passage `scripts/canvas_eval.py` sur les éditions visées (qualité de la réécriture d'une section).
