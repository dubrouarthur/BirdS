# Audit 4 — plateforme : mesures avant / après (03/12/2026)

Base « avant » : copie de l'arbre au début du lot (commit `71699d1`). « Après » : la branche du lot.

## Banc des déclenchements (`scripts/trigger_bench.py`)

| | avant | après |
|---|---|---|
| total | 14467/14467 | 14467/14467 |
| recall | 58/58 | 58/58 |
| recall_veto | 26/26 | 26/26 |
| recall_cross | 1126/1126 | 1126/1126 |

Aucune régression.

## Routage touché par le lot

- **`_WEB` (birds/canvas/intents.py)** : « site pour / sur … » juste après un verbe de création.
  Le jeu mesuré compte 18 phrases : toutes celles des corpus du dépôt qui contiennent « site(s) pour / sur », plus six
  phrases témoins.
  - Avant : 13 phrases → create/code. Après : 18 → create/code.
  - Les cinq nouvelles : « Crée un site pour mon café » (le texte d'exemple du composeur), « Fais un site pour mon
    salon de coiffure », « Fais un site pour mon jeu de morpion », « Fais un site sur le jardinage », « Un site pour
    mon tableau de bord des ventes ».
  - Toujours `None` : « Trouve un site pour réserver un hôtel », « Quel est le meilleur site pour apprendre ? » et
    « Un bon site sur l'histoire de Rome ? ».
- **Météo, jour de semaine + date (birds/harness/followup.py)** : les puces de la carte météo, du type « et le mardi
  24 novembre à Lyon ? ».
  - Avant : 0/3 lues comme la même ville un autre jour (FR et EN, avec le jour de la semaine).
  - Après : 3/3 (`day` = « le 24 novembre », « le 1er décembre », « 24 November »).
  - Les quatre formes déjà lues (demain, après-demain, ce week-end, le 24 novembre) n'ont pas changé.

## Démo : jeu fixe d'échanges

Script : `demo_measure.py` (bloc-notes du lot). Le jeu compte 10 débuts de conversation : mail FR/EN, recherche hors
enregistrement FR/EN, graphique du PIB FR/EN, carte FR/EN, site FR, météo FR. Pour chacun, on suit **chaque** puce
proposée par le serveur une fois.

Une impasse est une réponse qui dit « pas dans l'enregistrement », « En mode démo, je sais… », l'accueil « Je suis
Bird », ou « pas de prévision enregistrée ».

| | avant | après |
|---|---|---|
| puces du serveur | 14 | 16 |
| puces suivies | 15 | 17 |
| **impasses** | **4** | **0** |
| débuts où l'on donne le texte d'accueil au lieu de l'élément demandé | 1 (site) | 0 |

Détail :

- **Mail.**
  - Avant : 2 puces ; la réponse revenait au brouillon « Camille ».
  - Après : 3 puces ; le brouillon parle bien de « lundi → mardi ». Chaque puce donne « Version N » et un brouillon
    différent ; aucune puce n'est reproposée une fois appliquée.
- **Recherche hors enregistrement.**
  - Avant : la réponse montrait la recherche enregistrée d'un autre sujet. « Approfondis le point 1 » était une impasse
    en FR et en EN, « Turn it into a note » aussi en EN.
  - Après : la réponse dit qu'elle est hors enregistrement. Elle propose 2 puces qui mènent toutes deux à des
    réponses enregistrées dans la langue de la personne.
- **Graphique du PIB.**
  - Avant : « En camembert / Trie par valeur ». La page les écartait pour une série temporelle, si bien qu'aucune suite
    ne restait. La version modifiée perdait sa source (« Chiffres fournis par Bird, non vérifiés »).
  - Après : « En barres / Japon en vert ». La version 2 garde la Banque mondiale, sa licence et sa source citée (2/2).
- **Carte « restaurants près de la gare de Lyon ».**
  - Avant : 0 puce du serveur. Les puces de la carte, « Itinéraire vers le plus proche » et « La météo là-bas »,
    menaient à « pas dans l'enregistrement ».
  - Après (FR) : 2 puces d'itinéraires enregistrés (à pied et à vélo jusqu'au Louvre). Les deux dessinent leur carte.
  - Après (EN) : aucune puce. Les itinéraires n'ont été enregistrés qu'en français, et le proxy de sortie de cet
    environnement refuse data.geopf.fr, ce qui empêche d'en enregistrer d'autres.
- **Site (texte d'exemple du composeur).**
  - Avant : l'accueil générique.
  - Après : la page s'ouvre dans le canevas. Ses puces viennent de la page (followups.js) ; à 360 et 1280 px :
    « Accessible au clavier · Animations douces ».
- **Puces d'un mini-site.** Avant, il y avait 2 puces, puis 1, puis 0. Après, quand les puces habituelles sont
  épuisées, Bird propose une frise, l'équipe, une FAQ ou une autre couleur. Sur la chaîne des châteaux de la Loire,
  chacune produit une nouvelle version (FR/EN, test `test_a_mini_site_keeps_getting_next_steps…`).
- **Météo, puce « Et le mardi 24 ? ».** Avant : l'accueil générique. Après : la carte enregistrée du 24 à Lyon.

## Écrans de la plateforme (e2e `tests/e2e/platform_audit4.spec.js`)

4 configurations : 360 px et 1280 px, en clair et en sombre. Aucune requête vers un tiers, aucune erreur CSP ou script,
aucun défilement horizontal.

- `HEAD /` et `HEAD /api/health` : 405 avant, 200 après.
- Console d'administration sans base : avant, une bande de chiffres vide marquée « chargement ». Après, une ligne
  « Les chiffres sont indisponibles… ».

## Contre-revue (même jour)

- **« site pour / sur » : faux déclenchements.** La règle valait aussi en tête de phrase et après « propose ».
  - Jeu fixe de 9 demandes d'adresse (« Un site pour apprendre l'anglais », « un site sur la cuisine japonaise »,
    « Site pour apprendre Python », « Propose un site pour réserver un hôtel », « Propose-moi un site pour… »,
    « Crée un compte sur le site pour moi », « Trouve un site pour… », « Quel est le meilleur site… »,
    « Un site pour regarder des films gratuits ? ») : avant, 5/9 ouvraient une page dans le canevas ; après, 0/9.
  - Demandes de création (« Crée un site pour mon café », « Fais un site sur le jardinage », « Crée-moi un petit site
    pour mon association », « Prépare un petit site pour le mariage », « Génère un site sur mon CV ») : 5/5 avant et
    après.
  - Banc des déclenchements : 14467/14467 avant et après.
- **Autres mails en démo.** Tout mail hors des deux enregistrés recevait la réponse à Camille sur son offre.
  - Jeu fixe de 4 demandes (« mail de remerciement à mon équipe », « mail pour annuler la réunion de demain »,
    « mail pour décaler la réunion à jeudi », « thank-you email to my team ») : avant, 4/4 brouillons à Camille ;
    après, 0/4. La réunion décalée à jeudi donne son brouillon (« décaler notre réunion à jeudi ») ; les trois autres
    disent qu'ils sont hors de l'enregistrement, avec 2 puces vers les brouillons enregistrés, dans la langue de la
    personne.
