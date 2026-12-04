# « Vos droits et démarches » (`find_demarche`, Service-Public.gouv.fr) — mesures du 04/12/2026

Module ajouté : `find_demarche` (famille `demarches`), fiche « Fiche démarche » (`birds/web/static/demarche.js`,
`demarche.css`). Source : jeux XML de la DILA « Vos droits et démarches » (Particuliers, Entreprendre ; schéma COPERIA
3.4), Licence Ouverte 2.0, importés chaque semaine dans un index local (`scripts/demarches_import.py` →
`birds/harness/demarches_index.py`). Aucune requête réseau au moment de la question : la fiche marche hors ligne
(Bird local, mode sécurisé) dès l'import fait.

## Banc des déclenchements (`scripts/trigger_bench.py`, jeu fixe)

| Jeu | avant (c54dc96) | après |
| --- | --- | --- |
| familles existantes | 14 691/14 691 | **14 691/14 691** (aucune régression, chaque famille identique) |
| `demarches` (30 « oui » FR/EN, 26 « non ») | — | **56/56** |
| `demarches_cross` (1 235 « non » et « oui » des autres familles : aucune fiche démarche) | — | **1 235/1 235** |
| total | 14 691/14 691 | **15 982/15 982** |

Une demande déjà présente ailleurs : « quel est le délai de préavis pour une démission ? » était dans `OFFICE_NO`
(« aucun contenu riche ») quand aucune fiche n'y répondait. C'est désormais exactement la question de ce module : elle
est dans `DEMARCHE_YES` et dans `bench_demarches.OTHER_FAMILIES_YES`, et `bench_opendata.touched` laisse
`find_demarche` à sa propre famille croisée (comme `get_quote` et `route_travel`). `opendata_cross` reste 464/464.

## Routeur (hors ligne)

- `scripts/router_data.py` : familles `demarches` (29 oui, 26 non) et `demarches_router` (4 demandes que l'analyseur ne
  lit pas : « ma femme accouche en mars… », « mon patron peut-il refuser que je parte… », « je viens d'avoir un bébé,
  je dois aller où pour le reconnaître… », « mon employeur ne m'a pas déclaré ma chute… »).
- `tests/test_router.py::test_whole_bench_through_the_scripted_router_holds` : passe. Premiers essais : les demandes
  longues étaient refusées (`query` > 80 caractères) ; la requête est désormais le besoin dans les mots de
  l'utilisateur, coupé sur un mot à 80 caractères (`demarches_intents.query_of`). Le veto n'exige que le vocabulaire
  large de la famille ou son sujet (`VOCAB` ou `TOPIC`).
- Mesure du routeur en réel : **non faite** (pas d'endpoint dans cet environnement).

## Choix de la fiche par le modèle

Le harnais garde les 6 meilleures fiches BM25 ; le modèle choisit `{fiche_id, situation}` par un appel structuré dont
les valeurs sont des `enum` (identifiants des candidates + « none », titres de leurs situations) : il ne peut ni
inventer une fiche ni une situation. Repli sans modèle : la première fiche BM25 au-dessus du seuil 2,5 et la situation
dont les mots recoupent ceux de la personne. Sur l'index de test : « casier judiciaire né à l'étranger » → F1420,
« congé paternité salarié » → F3156, « démission préavis CDD » → F2883, « procuration vote » → F1604, « carte grise
perdue duplicata » → F1726, « déclarer une naissance » → F961 (`tests/test_demarches.py`) ; « recette de crêpes » :
aucune fiche.

## Catalogue et entraînement

- Catalogue du routeur : 5 303 → 5 493 caractères (FR), 5 387 (EN). Jetons : environ +55 **estimés** (tokenizer
  absent de cet environnement ; borne du test portée à 1 485, à re-mesurer et resserrer).
- `scripts/build_tools_mix.py`, famille `demarches` (graine 0) : 126 exemples, tous valides, ancrés, non vetoés, aucun
  repris du banc : 30 besoins × 3 gabarits FR (90), 8 avec la situation dite (`situation`), 10 EN, 18 quasi-pièges
  négatifs (rédaction, code, avis, chiffres, autre pays, conversation). `tests/test_tools_mix.py` : 11/11.

## Fiche

- Taille : la fiche entière d'un index va jusqu'à 39 kB (F14860, ARE) ; la carte est ajustée à 15 kB au plus
  (`demarches.fit` : moins de paragraphes par section puis « Lire la suite », les autres situations par titre de
  section) ; l'historique garde 16 kB pour ce type (`widgets.py`). Les 30 fiches de test : 2,7 à 14,8 kB.
- Fragments conditionnels (`FragmentConditionne`) : repris quand ils ne font que répéter la condition du bloc où ils
  sont (situation, sous-section) ; sinon laissés à la fiche complète et la carte le dit. 4 fiches sur 30 dans ce cas.
- Navigateur (`tests/e2e/demarches.spec.js`, démo sur l'index de test) : 24 passages (6 demandes × 360/1280 px ×
  clair/sombre), aucune requête vers un tiers, aucune erreur CSP ni de script, pas de défilement horizontal ; onglets
  au clavier ; 2-3 suites ; 2 quasi-pièges sans fiche.

## En direct

`lecomarquage.service-public.fr`, `data.gouv.fr` et `echanges.dila.gouv.fr` sont refusés par le proxy de sortie de
l'environnement de développement : **aucun import réel n'a pu être fait** (`scripts/demarches_import.py` renvoie
« Blocked: cannot resolve host »). Les URL viennent des configurations publiques d'Etalab (etalab-ia/mediatech,
franceservices) ; la DILA annonce un schéma 3.5 (mai 2025) dont l'URL n'est pas vérifiée. Les tests tournent sur 31
fiches XML réelles d'une copie de février 2024 (`tests/fixtures/demarches/README.md`).
