# Échanges parfaits — zone « puces de suite » (02/12/2026)

Huit défauts confirmés des puces sous les réponses (followups.js, nextsteps.py, followup.py), corrigés avant / après.
Le bac à sable n'atteint pas le modèle en ligne. Les mesures ci-dessous sont donc déterministes : le banc des
déclenchements, la relecture d'une exécution en ligne enregistrée, les tests unitaires et le parcours e2e en démo.
L'effet de la ligne « Élément affiché » sur les puces écrites par le modèle reste à mesurer en ligne (commande en fin
de note).

## Chiffres

| Mesure | Avant | Après |
|---|---|---|
| Banc des déclenchements (`scripts/trigger_bench.py`), total | 6988/6988 | 7000/7000 |
| — famille `followups` | 427/427 | 439/439 (12 cas ajoutés : les prompts exacts des puces de graphique et des modifications tapées) |
| — les 12 nouveaux cas avec le code d'avant | 2/12 (seuls les deux retypes FR) | 12/12 |
| Relecture de `followups-2026-11-28-verify.json` (`node scripts/followup_chips_replay.mjs`) : puces de widget jugées G/W/F encore affichées | 3 | 0 |
| — lignes où une puce de widget répète une puce de Bird | 2 (v_wx_mrs, v_thanks_en) | 0 |
| — puces de widget affichées | 6 | 5 |
| Même exécution : tours sans appel de suites (pas de rangée fantôme) | 0/20 | 1/20 (v_hello), aucune puce jugée « o » perdue |
| Graphique de 24 lignes, « Trie par valeur » (FakeClient) | aucun graphique dessiné par le harnais | 24 lignes triées, source « request » conservée |
| e2e `tests/e2e/followups.spec.js` en démo (desk-light, m360-dark) | — | ok : au moins 2 puces par élément, pas de requête tierce, pas de débordement |

Un premier filtre anti-fantôme (réponse courte sans élément) aurait supprimé les deux puces « o » de v_translate. La
version gardée ne s'applique qu'aux salutations et remerciements de quelques mots.

## Par défaut

1. **Puces de graphique sans chemin harnais.** L'app renvoie le graphique affiché avec sa réponse (`chart`, retiré de
   l'invite). `followup.chart_edit` repère tri, top N, titre et série ajoutée, et `apply_chart_edit` les applique sur
   les lignes structurées. Un retype utilise le graphique entier et garde son titre. La source d'origine est
   conservée. Un mémo tronqué ne produit jamais de demi-graphique. La puce anglaise « Show this chart as a pie
   chart. » est maintenant reconnue comme un retype. L'indice du routeur inclut make_chart pour ces formulations.
2. **Suites aveugles à l'élément.** `nextsteps.element_line` construit côté serveur une ligne « Élément affiché » :
   objet et début du mail, document du canevas (`turn.describe`), titre et colonnes du graphique, lieu et jour de la
   météo, recherche de la carte, fichiers produits. S'y ajoute la « Demande précédente ». Le guide et un exemple par
   langue les lisent.
3. **« Itinéraire » supprimé.** La carte garde son propre lien d'itinéraire.
4. **Doublons Bird / widget.** `chipItems` écarte une puce de widget quand une puce de Bird couvre la même étape :
   mots d'intention, sujet exigé (météo), et les comparaisons sont exclues. Le contrôle `_near_twin` est porté en JS.
5. **Remplissages génériques.** Un mail reçoit une seule puce lue dans le mail : « Plus court » s'il est long, sinon
   la traduction vers l'autre langue que celle du mail. Le web perd « Compare avec une autre source » et « Fais-en une
   note ». « Approfondis « X » » n'apparaît que s'il y a une liste numérotée.
6. **« Ce week-end ».** La puce n'apparaît que pour une carte du lundi au jeudi : jamais sur le jour même, ni quand le
   lendemain est déjà samedi.
7. **« La météo là-bas ».** Le prompt nomme le lieu : le centre de la recherche, le lieu unique ou l'arrivée d'un
   trajet. La puce n'est pas proposée pour une liste.
8. **Rangée fantôme.** `nextsteps.wanted` : ni appel ni `pending` après une salutation ou un remerciement qui
   n'affiche rien.

## À mesurer en ligne

```
BIRD_BASE_URL=… BIRD_API_KEY=… .venv/bin/python scripts/followups_eval.py --record docs/measures/followups-2026-12-02.json --max-gens 60
.venv/bin/python scripts/followups_eval.py --score docs/measures/followups-2026-12-02.json
```
Attendu : v_mail_pot et v_thanks_en ne sont plus jugés W, car les puces nomment le mail.
