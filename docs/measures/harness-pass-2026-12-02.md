# Harnais, passe 2 — mesures avant / après (02/12/2026)

Les contrôles du harnais ne remplacent plus une bonne réponse par une moins bonne. Onze constats de l'audit en direct
du 02/12/2026 (52 tours sur le vrai modèle). « Avant » = l'arbre `f725fe8`, « après » = cette passe. Les deux arbres
passent par les mêmes scripts avec les mêmes entrées.

## 1. A/B en direct : `scripts/harness_checks_live.py`

Le script prend le vrai modèle (endpoint Bird S 4B). Il lance une requête à la fois, deux essais par cas, avec le routeur
actif. Dans le bac à sable, la recherche web échoue : c'est le cas de « avant ». Le script compte les générations, les
remises à zéro envoyées à la page (`delta_reset`), les étapes d'outil, le délai du premier jeton visible et la durée.

| cas | avant | après |
|---|---|---|
| « j'ai besoin d'aide » | 2 générations, 1 remise à zéro ; « Je ne fais que ce que vous demandez… » | **1 génération** ; « Je suis là. Dites-moi ce qu'il faut faire et je m'en occupe. » |
| « Can you make charts? » | 2 générations ; « I don't have any figures to chart right now. » | **1** ; « Yes, I can make charts from your data… » |
| « Tu sais faire des graphiques ? » | 2 générations ; « Envoyez-moi les chiffres… » | **1** ; « Oui, je peux créer et afficher des graphiques… » |
| haïku | `web_search` en échec (carte d'erreur) | **aucune étape** ; le haïku seul |
| crêpes pour 10 | `web_search` en échec ; « Je ne peux pas me fier à un outil qui ne répond pas… » | **aucune étape** ; la recette sans avertissement |
| 10 noms de boulangerie | `web_search` en échec | **aucune étape** |
| « non, plutôt sur 25 ans » (prêt) | `web_search` en échec ; **837,52 €** (faux) | **fiche Calcul** ; **1 001,25 €**, intérêts 100 374,14 € (exact), 1 génération |
| « Tu peux lire un PDF si je te l'envoie ? » | `read_file` en échec ; « Mets le PDF dans le dossier de travail… » | **aucune étape** ; « Oui, envoie-le moi avec le trombone… » |
| « Bonjour, ça va ? » | routeur 0,36 s ; 1er jeton 0,71 s (médiane) | **pas d'appel au routeur** ; 1er jeton **0,39 s** |
| « merci ! » | routeur 0,41 s ; 1er jeton 0,73 s | pas d'appel ; **0,34 s** |
| traduction « Traduis en anglais : … » | 3 générations ; bonne traduction (+ carte brouillon) | identique : 3 générations, bonne traduction |
| « Draft an email to my manager… » | brouillon fait | brouillon fait |

Sur les 13 cas × 2 essais :

- **générations : 48 → 40** ;
- remises à zéro « check » : 8 → 2 (il ne reste que celles de la traduction) ;
- étapes d'outil en erreur : 12 → **0** ;
- appels au routeur : 26 → 22 ;
- durée moyenne : 2,57 s → 2,47 s.

Les pages du web ne sont pas joignables depuis le bac à sable : le « après » montre qu'aucune recherche inutile n'est
lancée. Il ne mesure pas une recherche utile réussie.

### Ce qui a été essayé et écarté (mesuré)

- On a donné à `web_search` inutile un résultat « Not needed… answer directly » ou « No search is needed… write the
  complete answer ». La recette de crêpes bouclait alors 2 fois sur 2 (« 10 œufs, 10 œufs, 100 g de sucre… »,
  `finish_reason=repetition`). La formulation courte `Error: no web search for this request: it needs none.` donne
  une recette correcte 2 fois sur 2. C'est celle que l'on garde.
- On a retiré `web_search` du bloc d'outils et redemandé l'étape. Résultat : « Je n'ai pas accès à un outil de
  création de poèmes », « Je n'ai pas accès à vos fichiers locaux ». Le bloc d'outils appris reste donc identique à
  l'octet près.
- Une relance après une réponse qui boucle n'a pas aidé (la recette bouclait encore) et cassait deux tests de
  boucle. Elle est retirée.
- On a retiré `draft_email` pour une traduction entre guillemets. Le modèle refusait alors 3 fois de suite
  (« I'm unable to translate text »). On a gardé l'outil : la traduction est bonne, avec une carte brouillon.

## 2. Création de présentations en direct (serveur `--from-env`, Playwright)

| demande | avant (audit) | après |
|---|---|---|
| « présentation de 3 diapos sur le compostage » (bureau 1440, clair puis sombre) | 5 → 8 diapositives (23 s) | **couverture + 3**, 16,5 s |
| « Make a short presentation (3 slides) about urban beekeeping » (360 px, sombre puis clair) | 7 diapositives (48 s), aucun texte avant la fin | **couverture + 3**, 13 s ; plan affiché à **8,1 s** (« Outline: 3 slides after the cover, “…” ») |

Les captures ont été regardées : plan visible pendant la rédaction, version finale en clair et en sombre, à 360 px et
à 1440 px. Le premier texte arrive dès que le plan est lu. Avant, rien n'arrivait avant la fin.

## 3. Banc des déclenchements (`scripts/trigger_bench.py`)

- Avant : **11052/11052**.
- Après : **11110/11110**, sans aucune régression.

Familles ajoutées :

- `check_promise` : 9/9 ;
- `check_chart_capability` : 6/6 ;
- `check_web_needless` : 19/19 ;
- `check_small_talk` : 14/14 ;
- `check_sort_order` : 6/6.

`chart_edits` passe de 38 à 42 cas. Les 4 tris « du plus grand au plus petit / from X to Y » ont été ajoutés à
`scripts/bench_charts.py`. Avant la passe, les 3 tris décroissants sur 4 échouaient (lus « croissant »).

## 4. Constats et suites

| # | constat | résultat |
|---|---|---|
| 1 | promesse sur une offre conditionnelle | corrigé (`turnchecks.promise`) |
| 2 | question de capacité → relance graphique | corrigé (`capability_question`, chiffres exigés) |
| 3 | refus d'une tâche sans outil, traduit | corrigé (`refusal.TOOL_FREE_NUDGE`, motif « I'm unable to », jamais de raison de langue sur un refus) |
| 4 | `needs_web=false` ignoré | corrigé (résultat court, aucune étape, retrait des avertissements sur le web) |
| 5 | `make_slides` mal formé, puis deck inventé | corrigé (JSON `strict=False`, une relance d'erreur de validation, « tool is unavailable » = refus, une modification sans livrable ouvert reprend le sujet précédent ou pose une question). Le passage au canevas après deux échecs n'est pas fait |
| 6 | nombre de diapositives ou de sections ignoré | corrigé (`progressive.bounds`, phrase de plan diffusée en premier). Le nombre est lu par un indice dans les mots, pas encore par le routeur |
| 7 | correction de prêt inventée | corrigé (`calc.refine`). La vérification qui refuse les chiffres de prêt hors calc n'est pas faite |
| 8 | `read_file` sans fichier | corrigé (résultat court, aucune étape) |
| 9 | brouillons de mail | corrigé : mise à jour annoncée sans brouillon, demande de détails relancée, reformulation entre guillemets jamais en mail, phrase dans la langue de la conversation. Les exemples ajoutés au routeur sont remplacés par un veto (le prompt du routeur ne change pas) |
| 10 | tri inversé | corrigé (`chartedit.ascending`) |
| 11 | routeur payé sur « bonjour » | corrigé : routeur sauté sur les échanges de politesse, 1er jeton 0,71 → 0,39 s |

## 5. Relecture indépendante (02/12/2026)

Régressions trouvées dans la passe et corrigées (tests dans `tests/test_harness_pass2.py`, banc
11110 → **11134/11134**) :

| constat | correction |
|---|---|
| Sur une demande qui contient « écris », « résume » ou « rédige », un refus d'outil recevait le rappel « aucun outil n'est nécessaire », et les outils capables étaient retirés : « fais un graphique … et écris un commentaire » → « je ne peux pas générer de graphique » ne rappelait plus `make_chart`, « cherche et résume l'actualité » ne rappelait plus `web_search` | `refusal.refuses_task` : ce rappel ne part que si la réponse refuse la tâche sans outil elle-même (« je ne peux pas traduire », « I can't do that » sur une traduction). Famille de banc `check_task_refusal` 11/11 |
| « ok », « d'accord », « parfait » juste après une offre de Bird (« Je les mets en graphique ? ») sautaient le routeur | `turnchecks.small_talk` : un accord après une question de Bird est routé ; bonjour et merci sautent toujours le routeur |
| Une recherche demandée en toutes lettres (« cherche une recette », « sur internet », « avec sources ») pouvait recevoir « no web search needed » | `turnchecks.self_contained` exclut ces mots (3 cas ajoutés à `check_web_needless`, 22/22) |
| « et à 4 % ? » après « non, plutôt sur 25 ans » : le message précédent n'est pas un prêt, rien n'était recalculé | `calc.refine_chain` remonte au dernier prêt et applique les corrections dans l'ordre. En direct (360 px, clair et sombre) : 200 000 / 25 / 4 → 1 055,67 €, fiche calc à chaque tour |
| La phrase de plan diffusée restait collée à la réponse quand les étapes échouaient et que la génération unique prenait le relais | `delta_reset` envoyé avant la génération unique |
| Traduction simple : carte brouillon contenant la phrase **non traduite** (« I'm sorry for the confusion » au-dessus) | `turnchecks.translate_only` : `draft_email` reçoit un résultat court nommant la langue cible, sans étape ni carte (l'outil reste proposé). Famille `check_translate_only` 10/10 |

A/B en direct, « Traduis en anglais : « Je serai en retard de dix minutes, désolé. » » : avant, 2/2 avec une carte
brouillon en français, 3 générations et un retrait du texte ; après, 3/3 « I will be ten minutes late, sorry. »,
2 générations, aucun retrait, aucune carte. « Traduis ce mail en anglais : … » garde sa carte brouillon (2/2).
Les 15 cas de `scripts/harness_checks_live.py` ont été rejoués une fois : aucune régression.

Traduction refusée dans l'application web (niveau « colibri », outils de fichiers seuls) : le modèle répondait
« je ne peux pas faire cela : je n'ai pas accès à web… donnez-moi le texte », et le rappel général
(`TOOL_FREE_NUDGE`) était refusé deux fois. Il était parti en dernier. `refusal.task_nudge` cite de nouveau le texte à
traduire et nomme la langue (« Text to translate: « … ». Answer now with its translation into English only. »).
Mesure par la page (Playwright, serveur local sur le modèle en direct), « Traduis en anglais : « Je serai en retard
de dix minutes, désolé. » » : avant (9de28c0) 2/2 refus ; après 3/3 traduit (« I'm sorry, I'll be ten minutes
late. »), 1 retrait du texte au lieu de 2. Deux autres phrases (avec ou sans guillemets) : traduites avant comme après.
Captures regardées : 360 px clair, 1440 px sombre.
