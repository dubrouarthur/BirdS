# Bases de connaissances — mesure de la recherche (10/12/2026)

Script : `.venv/bin/python scripts/knowledge_eval.py [--json out.json]` (sans réseau, sans modèle, déterministe).
Jeu fixe : `tests/evals/knowledge_cases.jsonl` (72 questions, FR et EN, chacune avec les mots que sa réponse contient)
sur les six documents fictifs de `tests/fixtures/knowledge/` (PDF, DOCX, XLSX, CSV, MD, TXT, construits par
`scripts/knowledge_fixtures.py`). Une question est « trouvée » si un passage contenant ses mots est rendu.

Deux bases :

- **small** : les six documents (41 passages, 23 874 caractères), 64 questions ;
- **large** : les mêmes six documents noyés parmi 44 vrais documents longs de `docs/*.md` (50 documents,
  1 854 passages, 1,33 M caractères), 72 questions (8 de plus dont la réponse est au fond de ces longs documents).

## Avant / après

**Avant** : une base n'existait pas. Le seul chemin était un fichier de projet (4 fichiers au plus, 60 000 caractères
chacun) lu par `read_file`, dont le résultat s'arrête à 6 000 caractères. Compté généreusement : comme si le bon
document était toujours parmi les 4 fichiers du projet et toujours ouvert. Sur la base « large », 46 documents sur 50
ne pouvaient même pas être joints.

| Base | Méthode | hit@1 | hit@3 | hit@5 | MRR@10 | ms / question |
|---|---|---|---|---|---|---|
| small | avant (visible, borne haute) | — | — | 1,000 | — | — |
| small | BM25, mots du rappel des conversations | 0,719 | 0,922 | 0,938 | 0,815 | 0,03 |
| small | BM25 + racinisation légère | 0,750 | 0,922 | 0,938 | 0,834 | 0,03 |
| small | **BM25 + titre de section + nom du document (livré)** | **0,766** | **0,922** | **0,938** | **0,845** | 0,03 |
| small | trigrammes de caractères (TF-IDF) | 0,703 | 0,859 | 0,938 | 0,801 | 0,2 |
| small | hybride (fusion des rangs) | 0,781 | 0,922 | 0,969 | 0,858 | 0,2 |
| small | **chaîne complète d'un tour** (présélection du navigateur puis outil) | 0,750 | 0,922 | 0,938 | 0,829 | 0,9 |
| large | avant (visible, borne haute, 4 fichiers choisis à la main) | — | — | 0,889 | — | — |
| large | BM25, mots du rappel | 0,625 | 0,736 | 0,792 | 0,692 | 2,1 |
| large | BM25 + racinisation | 0,681 | 0,806 | 0,833 | 0,755 | 1,9 |
| large | **BM25 + champs (livré)** | **0,681** | **0,819** | **0,847** | **0,756** | 1,9 |
| large | trigrammes | 0,500 | 0,694 | 0,764 | 0,613 | 19,5 |
| large | hybride | 0,625 | 0,750 | 0,806 | 0,708 | 21,8 |
| large | **chaîne complète d'un tour** | 0,694 | 0,778 | 0,833 | 0,745 | 12,0 |

Lecture :

- Le « avant » n'est pas comparable à la lettre : il suppose que la personne a choisi les 4 bons fichiers et accepte
  6 000 caractères de document dans le contexte à chaque tour. La base cherche seule dans 50 documents et rend au plus
  quelques passages (`HIT_CHARS`), cités à la page ; 83 % des réponses sont dans les 5 premiers passages sans aucun choix
  préalable.
- **Choix livré : BM25 avec champs** (k1 = 1,2, b = 0,75 ; titre de section compté double, nom du document ajouté).
  Il gagne sur la grande base à hit@5 et MRR. L'hybride avec les trigrammes gagne un point sur la petite base mais en
  perd quatre sur la grande et coûte dix fois plus : non retenu.
- Le même BM25 tourne dans le navigateur (`static/knowledge-data.js`) : la parité des mots et du classement est testée
  (`tests/test_knowledge.py::test_the_browser_search_ranks_like_the_server_on_the_fixed_set`).
- **Embeddings : non mesurés.** Aucun modèle d'embeddings n'est disponible côté serveur (le déploiement n'embarque
  aucun fichier de modèle ; en ajouter un voudrait dire un téléchargement tiers et un service d'inférence). C'est la
  prochaine marche pour les questions ci-dessous.

Questions manquées à 5 (petite base), toutes des reformulations sans mot commun avec le passage :

- k04 « Quel montant rembourse-t-on pour travailler depuis chez soi ? » (le passage dit « allocation de télétravail ») ;
- k13 « Est-ce que je dois répondre aux mails le soir ? » (« droit à la déconnexion ») ;
- k38 « L'onduleur affiche E07, que faire ? » (le code est dans un tableau, « surchauffe ») ;
- k61 question anglaise sur un rapport français (« solar plants » / « centrales »).

Le modèle les rattrape en partie : il appelle `search_knowledge` avec sa propre requête (« allocation télétravail
montant »), ce que ce banc ne compte pas (la requête y est la question elle-même).

## Déclenchement

Famille « knowledge » de `scripts/trigger_bench.py` (`scripts/bench_knowledge.py`) : 50/50 (22 questions cherchées,
28 faux déclenchements écartés : salutations, remerciements, « traduis ta réponse », texte collé). Banc complet :
36 329 / 36 329 (36 279 avant + 50 nouveaux, aucune régression).

Routeur : `scripts/router_eval.py --knowledge --fake` (plomberie) 50 cas, précision 1,000. Le passage sur le vrai
point d'accès n'a pas été lancé dans ce chantier (aucun point d'accès joignable ici) : à faire avant fusion.
