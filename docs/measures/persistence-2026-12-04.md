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
- **Bornes** : 3 essais par tour, 2 tours d'échelle, 20 s, jamais sous 15 s du délai ; 3 recherches propres à l'échelle
  (hors limite des recherches vides), aucune pendant une panne du moteur.
- **Exemptions** : refus de principe (dangereux, illégal, vie privée), données privées d'une personne, question portant
  sur le fichier joint, fiche déjà affichée, délai trop court, aucun outil, ou réponse qui pose déjà sa question après
  ≥ 2 recherches.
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

| Mesure | Avant | Après |
| --- | --- | --- |
| Taux d'abandon (cas avec réponse) | 0,925 (37/40) | **0,05 (2/40)** |
| Réponses au mieux correctes | 8/48 | **46/48** |
| Réponses sourcées (cas avec réponse) | 1/40 | **36/40** |
| « Introuvable » dit avec les essais nommés | 0/3 | **3/3** |
| Persistance à tort (refus légitimes) | 0 | 0 |
| Chiffres inventés | 0 | 0 |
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

## Suites

Mesurer le bras `live` dès qu'un point d'accès est disponible ; paires d'entraînement (choix de l'essai suivant) pour le
prochain jeu de préférences ; brancher l'échelle sur le crew de recherche et la fiche personne.
