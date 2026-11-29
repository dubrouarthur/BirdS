# Recherche approfondie : sources hors sujet, affirmations, sections répétées — avant / après (29/11/2026)

Retour du propriétaire (point 4) : « pourquoi des vélos cargo à Paris » a lu une page de connexion bancaire, une page
d'aide « mot de passe » et un site adulte, a « vérifié » leurs lignes (10 affirmations), et a écrit un rapport à
5 sections qui répètent le même paragraphe ; sujet pollué par la demande d'édition (« ajoute section sur pourquoi
velos cargos paris ») ; requêtes web en anglais.

Jeu fixe : `scripts/bench_research_relevance.py` — la vraie recette (`birds.harness.research`, outils web,
contrôles en code) sur un modèle scripté qui se comporte comme en production : il relève une affirmation par
paragraphe de CHAQUE extrait reçu (hors sujet compris) et écrit 5 sections identiques. 3 cas : « vélos cargo à
Paris », la même demande avec les mots d'édition, « filière hydrogène vert » (non-régression). 16 pages : 9 sur le
sujet, 9 hors sujet (connexion ×2, aide mot de passe, page d'accueil de portail, site de vidéos). Même script avant
et après ; JSON bruts à côté (`research-relevance-2026-11-29-{before,after}.json`).

| Mesure (3 cas)                             | Avant (00cd8dc)                 | Après                                            |
| ------------------------------------------ | ------------------------------- | ------------------------------------------------ |
| Pages sur le sujet retenues                | 8 / 9                           | 8 / 9                                            |
| Pages hors sujet retenues                  | 7 / 9                           | 0 / 9                                            |
| Affirmations « vérifiées » sur le sujet    | 18                              | 18                                               |
| Affirmations « vérifiées » hors sujet      | 16                              | 0                                                |
| Phrases répétées entre sections du rapport | 27                              | 0                                                |
| Sections du rapport (5 identiques écrites) | 5 / 5 / 5                       | 1 / 1 / 1                                        |
| Sujet affiché, demande avec mots d'édition | « pourquoi velos cargos paris » | « vélos cargo à Paris » (celui du planificateur) |
| trigger_bench                              | 3613 / 3613                     | 3613 / 3613                                      |

(La 9e page sur le sujet, « Mobilité hydrogène », n'a qu'un paragraphe court : « peu de contenu » avant comme après.)

Ce qui décide :

- **Le modèle** : le planificateur (`plan_search`) donne désormais `topic`, le sujet en quelques mots sans les verbes
  de la demande (vérifié en code : 1 à 12 mots, pas d'URL, un mot long de la demande) ; les mots de la demande
  ne sont plus que le repli (`_subject`, mots d'édition retirés).
- **Garde-fous en code** (`birds/harness/research_relevance.py`) : une page n'est une source que si elle touche au
  moins 2 termes distincts du sujet et des requêtes planifiées ; pages de connexion / compte, aide technique, page
  d'accueil générique écartées (sauf si le sujet en parle) et affichées « écartée (hors sujet) » sur le tableau ;
  une affirmation n'est vérifiée que si elle nomme le sujet ou un acteur d'une affirmation qui le nomme ; une phrase
  déjà dite dans une section précédente (mêmes mots ou similarité ≥ 0,6) n'est pas répétée.
- **Requêtes dans la langue de la personne** : la description de `web_search` (bloc d'outils entraîné, empreinte
  mise à jour volontairement) dit « in the user's language » ; `plan_search.query` aussi ; 96 exemples
  d'entraînement + 20 d'évaluation (`build_tools_mix.search_query_records`, mots de la requête tirés de la demande).

À mesurer en direct (point d'accès du modèle indisponible ici, non exécuté) : `scripts/query_lang_eval.py --out …`
(10 demandes françaises locales + 2 anglaises, requêtes web en anglais comptées) et `scripts/agent_study_eval.py`
sur « pourquoi des vélos cargo à Paris ».

Limite connue : une page du même domaine mais d'un autre objet (chiffres Vélib' pour « vélos cargo à Paris ») touche
2 termes et reste une source ; seul le modèle peut en juger.
