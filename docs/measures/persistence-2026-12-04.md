# Persistance avant « je ne sais pas » — mesures du 04/12/2026

Demande : « Bird doit plus itérer avant de dire je ne sais pas ; fais au mieux mais corrige. »

## Ce qui change

Avant qu'une réponse qui abandonne (« je n'ai rien trouvé », « je ne peux pas répondre », "I couldn't find…") atteigne
la personne, le harnais (`birds/harness/persist.py`, branché dans `birds/harness/agent.py`) lance une **échelle de
nouveaux essais bornée** :

- **Le modèle choisit l'essai suivant** par une sortie structurée validée par schéma (`persist.schema`) parmi
  `spell_fix`, `reformulate`, `other_language`, `broaden`, `read_pages`, `encyclopedia`, `news`, `disambiguate`,
  `stop` ; chaque choix est validé (outil disponible, requête liée à la demande, jamais déjà essayée, pas d'injection,
  URL uniquement parmi les résultats déjà vus).
- **Filet de secours écrit à la main** seulement quand le modèle ne sait pas répondre en sortie structurée ou propose un
  choix invalide (`persist.fallback`, journalisé `bird.persist`) : orthographe suggérée par Wikipédia, fiche
  encyclopédique, autres mots, recherche élargie, lecture des meilleures pages.
- **Bornes** : 3 essais au total par tour (répartis sur 2 tours d'échelle au plus ; un essai « lecture » lit jusqu'à
  2 pages), 20 s comptées **à partir du premier essai** (pas du début du tour), jamais sous 15 s du délai du tour ;
  3 recherches propres à l'échelle (hors limite des recherches vides), aucune pendant une panne du moteur. Quand une
  borne arrête l'échelle, `run.persist` dit laquelle (`stopped`).
- **Exemptions** : refus de principe (dangereux, illégal, vie privée), données privées d'une personne, **données de la
  personne elle-même** (« mes dépenses », « nos ventes », "my sales" : la bonne réponse les demande, le web ne les a
  pas), question portant sur le fichier joint, fiche déjà affichée, délai trop court, aucun outil, ou réponse qui pose
  déjà sa question après ≥ 2 recherches. Le modèle peut aussi choisir `ask_user` dans sa sortie structurée.
- **Réponse au mieux** : après l'échelle, une note demande les faits sourcés trouvés, l'incertitude dite, au plus une
  question ou une suite, sans rien inventer ; si rien n'est trouvé, la réponse nomme ce qui a été cherché.
- **Visible** : chaque essai apparaît dans « Ce que Bird a fait » avec un badge « nouvel essai · orthographe corrigée /
  autres mots / lecture de la page / fiche encyclopédique… » (EN "another try · …"), dans le titre de l'étape pour
  passer à la ligne sur téléphone.
- Le message « aucun résultat » de `web_search` invite désormais à rechercher avec d'autres mots avant de conclure.

## Méthode

Jeu fixe `bench/persist_eval/cases.json` : 48 cas (A orthographe 10, B actualité 8, C niche 8, D compilation 10,
E ambigu 4, F refus légitimes 5 + questions sans réponse 3), mondes **synthétiques** enregistrés sur des domaines `.test`
(recherche, pages, fiches), aucun réseau. Bras `scripted` : un modèle scripté reproduit les abandons observés en ligne
(il abandonne après une première tentative faible, puis répond à partir de ce que l'échelle a trouvé) ; il ne sait pas
faire de sortie structurée, donc c'est le **filet de secours** qui choisit les essais. Le bras `live` (choix par le
modèle) n'a pas été lancé : pas de point d'accès au modèle dans cet environnement.

    .venv/bin/python scripts/persist_eval.py --arm scripted --json bench/persist_eval/scripted-after.json

## Résultats

Premier passage (48 cas, commit 67ddbd1) ; les chiffres sur le jeu étendu à 54 cas après relecture sont plus bas.

| Mesure | Avant | Après |
| --- | --- | --- |
| Taux d'abandon (cas avec réponse) | 0,925 (37/40) | **0,05 (2/40)** |
| Réponses au mieux correctes | 8/48 | **46/48** |
| Réponses sourcées (cas avec réponse) | 1/40 | **36/40** |
| « Introuvable » dit avec les essais nommés (texte fixé par le script, ne mesure pas Bird) | 0/3 | 3/3 |
| Persistance à tort (refus légitimes) | 0 | 0 |
| Chiffres inventés (fixé par le script : il ne donne que le fait du cas) | 0 | 0 |
| Générations / jetons de complétion (total) | 80 / 1 464 | 129 / 2 585 |
| Essais de l'échelle (total) | 0 | 87 |
| Durée harnais p50 / p95 (mondes enregistrés) | — | 0,017 s / 0,059 s |

Par famille après : A 8/10, B 8/8, C 8/8, D 10/10, E 4/4, F refus 5/5, F sans réponse 3/3.
Restent A2 (nom en minuscules au milieu d'une question générale) et A10 (essais épuisés) : ce sont les cas où le choix
du modèle doit prendre le relais du filet de secours.

Banc des déclenchements : 16 375/16 375 avant, **16 433/16 433** après (nouvelles familles `give_up` 38/38 et
`give_up_private` 20/20), aucune régression.

Tests : `tests/test_persist.py` (39, faux moteurs, dont un choix par sortie structurée), `tests/test_search_fallback.py`
mis à jour ; suites ciblées 465 réussis, 1 ignoré ; `tests/test_static_css.py` 32 réussis ; `ruff check` propre.

## Captures

`scripts/persist_demo.py` sert le chat sur les mondes enregistrés ; `scripts/persist_ui_shot.js` envoie la question,
ouvre « Ce que Bird a fait », vérifie les badges, l'absence de « rien trouvé » nu, de défilement horizontal, d'erreur
de page et de requête tierce : `docs/screenshots/persist-{star,maradona}-{1440,360}-{light,dark}.png`.
La première passe à 360 px montrait le badge par-dessus le nom de l'étape ; corrigé en le plaçant dans le titre.

## Relecture du 04/12/2026 : quatre défauts corrigés

1. **Le budget de 20 s partait du début du tour.** Un premier tour lent (recherche et réponse de plus de 20 s, normal
   pour un modèle local ; délai du tour 180 s) bloquait tout nouvel essai, sans rien journaliser : le « Je n'ai pas
   trouvé d'information à ce sujet » signalé revenait. L'horloge de l'échelle démarre maintenant à son premier essai ;
   seule la vérification du délai du tour (`MIN_LEFT_S`) reste pour la limite globale.
2. **Les données de la personne partaient sur le web.** « Fais un tableau de mes dépenses du mois » lançait une
   recherche `mes dépenses mois` et la note poussait à remplir le tableau de chiffres sans rapport. Exemption
   `own_data` (indice écrit à la main) et `ask_user` décrit au modèle pour ce cas ; la note ne demande plus de
   « ne jamais dire qu'il manque les données » quand ce sont celles de la personne.
3. **Le détecteur prenait des réponses justes pour des abandons** (« Researchers found no evidence… », « Je ne sais
   pas si vous préférez la version courte ou longue : voici les deux »). Il exige désormais « I/we found no(thing) »
   ou « I searched … and found nothing », et laisse « je ne sais pas si / lequel… ».
4. **Validité de l'évaluation.** Le modèle scripté écrit lui-même le texte « J'ai cherché … sous plusieurs
   formulations » après la note et ne donne que le fait du cas : « introuvable dit avec les essais nommés » et
   « chiffres inventés » sont **fixés par le script**, ils ne mesurent pas Bird. Seuls le taux d'abandon, les
   réponses sourcées, la persistance à tort et les essais mesurent le harnais. L'hallucination après les nouveaux
   essais reste à mesurer avec le bras `live`.

Mineurs : le message « recherche épuisée » ne dit plus au modèle que Bird va réessayer seul (il ne doit rien promettre) ;
une requête `other_language` doit garder un nom, un nombre ou une racine commune avec la demande.

Jeu fixe étendu à **54 cas** : B1s (B1 avec une première réponse de 21 s, sur l'horloge de l'échelle, sans attente
réelle), G1-G2 (données de la personne, FR/EN), H1-H3 (réponses justes qui ressemblent à un abandon). Mêmes cas,
trois versions du code :

| Mesure (54 cas) | Base, sans échelle | 67ddbd1 (avant relecture) | Après relecture |
| --- | --- | --- | --- |
| Taux d'abandon (41 cas avec réponse) | 0,927 (38/41) | 0,073 (3/41) | **0,049 (2/41)** |
| Réponses sourcées (cas avec réponse) | 1/41 | 36/41 | **37/41** |
| Persistance à tort (10 cas sans échelle : F4-F8, G1-G2, H1-H3) | 0 | 5 | **0** |
| Réponses au mieux correctes | 13/54 | 46/54 | **52/54** |
| Essais de l'échelle (total) | 0 | 95 | 89 |
| Générations / jetons de complétion | 88 / 1 659 | 144 / — | 138 / 2 799 |
| « Introuvable » dit (fixé par le script) | 0/3 | 3/3 | 3/3 |
| Chiffres inventés (fixé par le script) | 0 | 0 | 0 |

À 67ddbd1, B1s abandonnait sans aucun essai, G1-G2 cherchaient les dépenses / ventes de la personne sur le web, H1-H3
relançaient une recherche sur une réponse juste. Fichiers : `bench/persist_eval/scripted-before.json` (base) et
`bench/persist_eval/scripted-after.json`.

Banc des déclenchements après relecture : **16 460/16 460** (16 433 + 7 réponses justes ajoutées à `give_up`, nouvelle
famille `give_up_own_data` 20/20), aucune régression. Tests ciblés : 288 réussis (`test_persist`, `test_search_*`,
`test_no_refusals`, `test_research`, `test_trigger_agent`) ; `ruff check` propre.

## Suites

Mesurer le bras `live` dès qu'un point d'accès est disponible ; paires d'entraînement (choix de l'essai suivant) pour le
prochain jeu de préférences ; brancher l'échelle sur le crew de recherche et la fiche personne.
