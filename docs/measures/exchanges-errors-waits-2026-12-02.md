# Échanges parfaits — zone « erreurs et attentes » (02/12/2026)

Huit défauts confirmés par l'audit des échanges, corrigés sans changer ni le prompt, ni le routage, ni le modèle.
Le sandbox n'atteint pas le modèle hébergé : mesures sur faux clients (pytest), sur le serveur de démo avec un flux
`/api/chat` scénarisé (e2e) et sur le banc des déclenchements.

## Banc des déclenchements (garde-fou, ne doit jamais régresser)

| | avant | après |
|---|---|---|
| `scripts/trigger_bench.py` total | 6904/6904 | 6904/6904 |

Aucun changement de routage ni de prompt : le banc est identique.

## Ce qui change pour la personne

| Situation | Avant | Après |
|---|---|---|
| Budget d'étapes épuisé, appels d'outils ratés (aucun texte) | « Je n'ai pas pu aboutir … dans les limites fixées. Pouvez-vous reformuler … ? », 0 puce | « J'ai déjà avancé : 2 recherches web. Je préfère vous donner une réponse sûre et complète. Choisissez une suite ci-dessous… », 3 puces (Relancer, Réponse courte [sans recherche], Étape par étape / première partie manquante du plan) |
| Délai dépassé pendant que la réponse s'affiche | texte affiché remplacé par « Je n'ai pas eu le temps… Relancez, ou découpez la demande », 0 puce | texte conservé (`Run.partial`), rangée « La réponse s'arrête ici » + « Continuer », 3 puces |
| Délai dépassé sans texte, temps restant > 8 s (limite par appel) | phrase générique | dernière réponse sans outil (`LAST_CHANCE`), comme les autres échecs |
| Boucle du modèle sans texte | « Je me suis mis à tourner en boucle … gaspiller de calcul » | « Je repars sur une base nette… », 3 puces ; bandeau client « Réponse arrêtée pour éviter les répétitions. » |
| Coupure réseau / erreur serveur en cours de réponse | texte perdu au rechargement, seul « Réessayer » (repart de zéro) | texte gardé comme réponse `interrupted` (sauvegardé, renvoyé comme historique interrompu), « Continuer » en premier, « Réessayer » en second |
| Rechargement pendant une réponse simple | puce « Mode Agent activé » fantôme | aucune clé `crew` sur un tour sans équipe |
| Réponse renvoyée au modèle pour vérification (`delta_reset`) | texte effacé, retour à « Bird prépare sa réponse… » | brouillon gardé, atténué, sous « Bird vérifie et complète sa réponse… » jusqu'au nouveau texte (`why: check / tool / retry`) |
| Réveil du modèle (cold start), budget de 240 s | attente jusqu'à 223 s, ~17 s pour le travail → « pas eu le temps » | attente arrêtée à 133 s (60 % du budget) → carte calme « se réveille » + « Me prévenir », qui renvoie le message avec un budget neuf |
| « Réessayer l'étape » d'un fichier échoue encore | toast « Toujours impossible : <erreur brute de l'outil> » | toast calme + action « Refaire avec Bird » ; la carte propose « Refaire avec Bird » ; texte brut seulement replié, en mode « mon serveur » |
| Erreur générique / délai, modèle hébergé | « … ouvrez les réglages », « … simplifiez la demande » | « Bird reprend la main : réessayez, votre message est conservé. » / « La réponse a pris plus de temps que prévu… » ; réglages seulement en modes « mon serveur » / local |

### Attente de réveil (simulation de la boucle `generate`, attentes 3/5/8/12/15 s)

| Budget de l'appel | Attente max avant | Attente max après | Temps laissé au travail après |
|---|---|---|---|
| 240 s | 223 s | 133 s | ≥ 107 s |
| 120 s | 103 s | 58 s | ≥ 62 s |
| 60 s | 43 s | 28 s | ≥ 32 s |

## Vocabulaire interdit dans une fin d'échec

Mots contrôlés (`giveup.BANNED`, test `tests/test_errors_waits.py`) : « tourner en boucle », « gaspiller »,
« limites fixées », « cette fois », « reformul… », « délai fixé » et leurs équivalents anglais.

| | avant | après |
|---|---|---|
| Phrases d'échec du harnais (FR+EN) contenant un mot interdit | 8/8 | 0/14 (dont les 6 variantes « J'ai déjà avancé ») |
| Fins sans réponse complète avec puces de suite | 0 % | 100 % (événement `suggestions`, `source: "harness"`, avant `final`) |

## Vérifications

- `ruff check birds tests scripts` : OK.
- `pytest -q -n 8` : 4363 réussis ; échecs connus du sandbox seulement (`tests/test_core.py`,
  `test_quota_api.py::test_never_on_the_endpoint_of_the_user`) et deux tests de parallélisme instables sous `-n 8`
  (`test_canvas_media`, `test_crew::test_deck_runs_in_parallel_within_the_limits`), verts en série.
- `node --test tests/js/*.mjs` : 291/291 (nouveau `tests/js/errors-waits.test.mjs`).
- e2e `tests/e2e/errors_waits.spec.js` (serveur de démo, flux scénarisé) : 52/52 vérifications, 360 px et 1280 px,
  clair et sombre ; captures regardées (coupure serveur, vérification, réponse coupée, fin d'échec).
