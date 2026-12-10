# Un projet neuf construit en boucle : avant / après (10/12/2026)

Demande d'origine : « l'agent a tendance à tout coder dans le index.html comme s'il n'avait pas conscience de son repo
et qu'il doit créer un vrai projet ; il se limite souvent à des petits projets très minimes ; regarde bien comment
Kimi Code marche et améliore ».

- **Modèle** : Bird 35B Fast (`bird-35b-fast`), une requête à la fois.
- **Bird Runner** : local (`deploy/runner/runner.py`, jeton aléatoire, Chromium pour `check_page`).
- **Script** : `scripts/project_create_eval.py`, cas fixes `evals/project_create/cases.json`, résultats bruts
  `project-create-2026-12-10.json`.
- **Bras « page » (avant)** : `BIRD_WORK_LOOP=0`, la page écrite d'un coup puis vérifiée.
- **Bras « projet » (après)** : la décision du modèle `scope: "project"`, puis la boucle de travail depuis le premier
  fichier.

Les lignes comptées sont celles écrites par le modèle (`wc -l`). Le `kit.css` partagé (770 lignes), que le bras page
ajoute à deux pages, n'est pas compté. Une fonctionnalité est comptée quand une expression du cas la trouve dans le
code. « Tests » veut dire `node --test` relancé ici sur les fichiers livrés.

| Demande | Bras | Fichiers | Lignes | Plus gros fichier | Fonctions | Pages HTML | Tests | `check_page` | Erreurs JS | Secondes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Kanban | page | 1 (index.html) | 590 | 590 | 6/6 | 1 | aucun | ok | 0 | 47,8 |
| Kanban | **projet** | 11 | 695 | 166 | 6/6 | 1 | 7/7 | ok | 0 | 72,0 |
| Budget | page | 3 (+ kit.css) | 331 | 126 | 7/7 | 1 | aucun | ok | 0 | 34,7 |
| Budget | **projet** | 12 | 769 | 117 | 7/7 | 1 | 6/6 | ok | 0 | 64,9 |
| Portfolio | page | 3 (+ kit.css) | 368 | 234 | 6/7 | 1 | aucun | ok | 0 | 25,7 |
| Portfolio | **projet** | 14 | 429 | 92 | 7/7 | 4 | 7/7 | ok | 0 | 100,2 |

À quoi ressemble un projet (kanban) :

- `index.html`, sans code en ligne ;
- `css/theme.css`, `css/layout.css` et `css/components.css` (thème clair et sombre) ;
- `js/donnees.js`, `js/logique.js`, `js/rendu.js` et `js/app.js` ;
- `tests/logique.test.js`, `package.json` et `README.md`.

Pour le kanban : 15 générations, 8 281 jetons produits, un `check_page`, `npm test` lancé trois fois.

Le portfolio devient un vrai site de 4 pages (accueil, projets filtrables, à propos, contact validé). La page écrite
d'un coup n'en faisait qu'une seule, avec des ancres.

## Corrigé pendant la mesure

- **Délai de la décision.** Au premier appel (cache froid), la décision « page ou projet » dépassait les 3 s du kit et
  retombait sur les règles, donc sur une page. La décision a maintenant 8 s quand la question projet est posée
  (`codekit.PROJECT_BUDGET_S`).
- **`package.json` refusé.** Un `package.json` écrit d'un bloc arrivait à l'outil comme objet JSON et était refusé
  (« pas une chaîne »). Une valeur JSON est désormais gardée comme son texte (`harness/coerce.py`).
- **Dans le vrai chat.**
  - `ChatRequest` n'a pas de client HTTP. Le propriétaire du projet est maintenant demandé à la requête HTTP
    (`server._code_owner`).
  - Une page de 9 fichiers web perdait `js/app.js` (plafond de 8 fichiers dans le canevas) et l'aperçu disait
    « Fichier absent ». Le plafond passe à 16, les fichiers liés par l'entrée passent en premier, et la consigne
    demande au plus 12 fichiers.
  - La réponse ne nommait que 6 fichiers. Elle dit maintenant « Projet créé : 10 fichiers, 405 lignes (…) ».
  - Pendant la construction, l'aperçu montre chaque version enregistrée au lieu de « Bird code… ».

Captures (chat réel, Bird 35B Fast, Bird Runner local) : `docs/screenshots/project-new/`. Elles montrent l'aperçu, le
code et l'onglet Projet, en clair et en sombre, à 1280 et 360 px, plus la demande d'accord pour `npm test`.

## Limites

- **Ce que le chat ouvre dans le canevas.** Le planificateur du canevas décide toujours seul ce qui est une page de
  code : « Crée une application **web** de … » y va, mais « Crée une application de suivi de … » est répondu dans le
  chat (la page écrite dans la réponse est ensuite adoptée dans le canevas). Laisser le routeur du modèle ouvrir une
  page de code demande un changement du routeur, à mesurer sur le banc : c'est la suite.
- **Pas de modules ES.** Les fichiers locaux se chargent par `<script defer>` et un espace de noms `window.App`.
  L'aperçu intègre chaque fichier ; un `import` entre fichiers ne s'y résout pas.
- **Hors boucle.** Les demandes avec images ou avec un sujet à rechercher gardent la page écrite d'un coup, comme
  Bird S 4B et les modèles sans boucle (empreinte 4B inchangée).
- **Le temps.** Il passe de 26–48 s à 65–100 s : c'est le prix des tests et de la vérification.
