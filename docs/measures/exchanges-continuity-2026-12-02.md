# Échanges parfaits — continuité (02/12/2026)

Cinq défauts de continuité corrigés : l'élément qu'un échange fait évoluer (mail, graphique, recherche de lieux,
présentation) arrive intact au tour suivant. Mesures sur des jeux fixes, avant / après, dans le bac à sable (le modèle
réel n'y est pas joignable : banc des déclenchements, tests avec `FakeClient`, serveur de démonstration).

## Chiffres

| Mesure | Avant | Après |
|---|---|---|
| Banc des déclenchements, famille `followups` (529 cas, dont 12 nouveaux) | 517/529 | **529/529** |
| Banc, nouvelle famille `draft_edits` (12 retouches d'un mail : « plus court », « traduis-le », « Make this e-mail shorter. »…) | 0/12 | **12/12** |
| Banc complet `scripts/trigger_bench.py` | 7042/7054 | **7054/7054** |
| `router_eval.py --fake`, famille `followups`, parseurs (`regex_decision`) | — | 1.000 (529 cas) |
| e2e `tests/e2e/canvas_branch.spec.js` (démo, 360 px et 1280 px, clair et sombre) : blocs du deck après « Régénérer » sur « ajoute une slide sur les risques » | 9 (diapo ajoutée deux fois) | **8** (v1 + 1), v2 gardée dans l'historique |
| `pytest -q -n 8` | — | 4379 réussis ; échecs = les deux connus du bac à sable (`test_core`, `test_quota_api::test_never_on_the_endpoint_of_the_user`) + 5 tests de minutage / parallélisme qui passent en série |
| `node --test tests/js/*.mjs` | — | 290/290 |

Les 12 nouveaux cas `followups` : 3 « près de / autour de la gare X » après une recherche de pharmacies, 7 corrections
« non, … » (météo et conversion), 2 changements de type d'un graphique titré à deux séries avec unité. Le cas « et des
hôtels près de la gare du Nord ? » est une demande complète, déjà lue par `intents.detect` : il reste dans les tests
unitaires de `followup.resolve`, pas dans le banc.

`router_eval.py` contre le modèle réel n'a pas pu tourner ici (point d'accès injoignable) : les nouveaux cas entrent
automatiquement dans `scripts/router_data.py` (`followups`), à relancer en ligne pour le chiffre du routeur.

## Corrections

1. **Mail : le corps passe au tour suivant.** Le mémo du tour (`history.memo`) se termine désormais par les
   destinataires et le corps du brouillon (texte simple, 1 500 caractères au plus, en dernier pour que la limite du
   mémo ne coupe jamais une autre partie), avec l'indice « pour le modifier, rappeler draft_email ». Le texte de
   l'utilisateur dans le mémo est neutralisé (`|`, crochets, guillemets) : il ne peut pas se lire comme un contexte de
   suite ou une ligne de graphique. Test : `tests/test_draft_continuity.py` (dont « Rends ce mail plus court. » qui
   rappelle `draft_email` avec le même destinataire).
2. **« en courbe plutôt » : le même graphique, seul le type change.** `history.charts_in` relit la ligne de graphique
   écrite par le serveur (titre, unité, colonnes, chaque série, trous compris) ; `agent.retyped_chart` la redessine.
   La prose de la réponse n'est plus fouillée pour des nombres (« ventes 2025 » ne devient plus un point). Repli sur
   l'ancien chemin si le mémo ne se relit pas. Tests : `tests/test_followup.py`, `tests/test_chart.py`.
3. **« et près de la gare du Nord ? »** : ce qui suit « près de / autour de » est le lieu entier, monument compris ;
   un type de lieu n'est lu qu'avant (« et des hôtels près de la gare du Nord ? »). Après la météo ou un lieu nommé,
   sans type : pas de devinette.
4. **Corrections « non, … »** : « non, plutôt à Lyon », « non, Lyon », « non je voulais dire Lyon », « pas Paris,
   Lyon », « no, I meant London », « non, en livres plutôt », « non, 200 ». « non merci », « pas maintenant, merci »,
   « non, rédige plutôt le mail » restent des tours ordinaires (cas « non » du banc, ×8 contextes).
5. **Le canevas suit la branche de la conversation.** Chaque tour garde la version qu'il a faite
   (`turn.canvasMade = {aid, n, base}`). « Régénérer » repart de la version de départ du tour remplacé ; changer de
   version de réponse ou modifier une question remet chaque livrable sur la version où cette branche s'arrête. Toutes
   les versions restent dans l'historique ; une version faite à la main n'est jamais déplacée. Tests :
   `tests/js/canvas-branch.test.mjs`, `tests/e2e/canvas_branch.spec.js` (captures regardées : carte « Version 3 »,
   pager 2/2, aucun défilement horizontal, aucune requête tierce).

## Reste à voir

- Un graphique redessiné après « en courbe plutôt » est toujours crédité « chiffres du modèle » quand ses nombres
  venaient de l'utilisateur ou du web : la source du graphique d'origine n'est pas dans le mémo (avant comme après).
- Budget des fichiers statiques : 2 331 557 octets pour 2 331 607 autorisés (+3,4 ko pour ce lot, marge de 50 octets).
