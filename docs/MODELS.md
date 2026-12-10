# Les modèles de Bird : Bird S 4B et Bird 35B (10/12/2026)

Bird propose deux modèles, au choix dans le sélecteur du chat :

| | **Bird S 4B** (par défaut) | **Bird 35B** |
|---|---|---|
| Ligne du sélecteur | « Rapide et léger, disponible aussi en local » | « Notre modèle le plus puissant, pour les tâches de bureau exigeantes » |
| Identifiant (`model` de `/api/chat`) | `bird-s-4b` | `bird-35b` |
| Bird local | oui | non (« En ligne uniquement ») |
| Mode sécurisé | oui (c'est le modèle de Bird local) | non |

Code : `birds/harness/models.py` (le registre : **une** entrée par modèle, toutes les différences y sont des
données), `birds/web/models_web.py` (côté serveur du sélecteur), `birds/web/static/model-picker*.js` (le sélecteur) ·
tests : `tests/test_models.py`, `tests/js/model-picker.test.mjs`.

Sans endpoint 35B configuré, Bird se comporte exactement comme avant : le sélecteur montre Bird 35B grisé
« Bientôt disponible », aucune requête ne part vers un autre modèle, et chaque valeur de Bird S 4B est celle d'avant
le registre (vérifié par `tests/test_models.py::test_4b_autonomy_is_exactly_the_harness_defaults`).

## 1. Brancher Bird 35B

Trois variables d'environnement, comme pour Bird S 4B (`BIRD_BASE_URL`, `BIRD_MODEL`, `BIRD_API_KEY`) :

| Variable | Rôle |
|---|---|
| `BIRD_MODEL_35B_BASE_URL` | Adresse du serveur compatible OpenAI, terminée par `/v1`. Sans elle, le 35B reste « Bientôt disponible ». |
| `BIRD_MODEL_35B` | Nom servi (`--served-model-name`) ; par défaut `bird-35b`. |
| `BIRD_MODEL_35B_API_KEY` | Clé du serveur. **Environnement uniquement**, jamais dans un fichier ; n'apparaît ni dans `repr(Settings)`, ni dans `/api/health`. |
| `BIRD_MODEL_EVAL` | **Évaluations seulement** : `bird-35b` fait répondre le 35B (avec tout son profil) aux requêtes qui ne nomment aucun modèle, pour lancer les évaluations existantes sans les modifier (§ 6). À ne jamais poser en production. |

L'adresse est déclarée au garde d'egress comme les autres endpoints de modèle (`outbound.register(..., "model")`) ;
le navigateur ne la voit jamais (CSP stricte inchangée).

**Disponibilité** = configuré **et** joignable : `GET /v1/models` de l'endpoint, lu en arrière-plan et gardé
60 s (`models.Status`) ; `/api/health` n'attend jamais plus de 1,5 s. Raisons affichées : « Bientôt disponible »
(pas configuré), « Momentanément indisponible » (endpoint en panne), « En ligne uniquement » (Bird local).

**Gabarit de conversation.** Le gabarit ChatML vendu dans `birds/harness/template.py` est celui du 4B ; il accepte
`enable_thinking` et ignore `reasoning_effort` et `preserve_thinking`. Avant de servir le 35B, vendre son gabarit (même
vocabulaire BPE, même ChatML) et le brancher dans `models.tokenizer_for` ; les arguments sont déjà envoyés.

## 2. Ce qui change d'un modèle à l'autre (le registre)

Chaque champ de `ModelSpec` :

| Champ | Bird S 4B | Bird 35B |
|---|---|---|
| `context_tokens` | 8 192 (ce que servent les déploiements ; un refus du moteur corrige encore la valeur) | 1 000 000 |
| `max_tokens` (par génération) | 1 536 | 8 192 |
| `history_tokens` / `history_msg_tokens` | 6 000 / 3 168 | 48 000 / 16 000 |
| Réflexion coupée | `{"enable_thinking": false}` | `{"enable_thinking": false, "reasoning_effort": "off"}` |
| Réflexion active | `{"enable_thinking": true}` | `{"enable_thinking": true, "reasoning_effort": "high", "preserve_thinking": true}` |
| Effort par niveau du Mode Réflexion | — | Hirondelle `low`, Faucon `high`, Chouette `high`, Albatros `xhigh` |
| Échantillonnage, réponse | celui du client (température 0, comme toujours) | température 0,7, top_p 0,8, top_k 20, presence_penalty 1,5 |
| Échantillonnage, réflexion | celui du client | température 1,0, top_p 0,95, top_k 20 |
| Énergie (panneau Consommation) | chiffres sourcés de `birds/web/settings.py` | « Estimation à venir » : aucun chiffre sourcé, donc aucun chiffre |
| Autonomie | profil d'aujourd'hui | profil `LOOSE` (§ 3) |

L'échantillonnage du 35B ne s'applique qu'aux générations de réponse (`agent._generate`) ; les appels structurés
(routeur, plans, extractions validées par schéma) restent à température 0 sur les deux modèles.

**Réflexion.** Quand elle s'allume, c'est la même décision pour les deux modèles (Mode Réflexion : Auto ou le niveau
choisi) ; le 35B y reçoit un niveau d'effort et un budget de réflexion doublé (`think_scale` 2,0). Dans un tour, le
gabarit garde la réflexion des étapes d'outils qui suivent la dernière question (les deux modèles) ; d'un tour à
l'autre elle n'est jamais renvoyée. L'interface la montre repliée sous « Réflexion », jamais comme texte de réponse.

## 3. Les réglages d'autonomie (un interrupteur par comportement)

Les valeurs de Bird S 4B sont celles d'avant le registre ; Bird 35B part du profil `LOOSE`, **à mesurer avant de le
garder** (§ 6). Chaque champ de `models.Autonomy` devient un champ de `Config` :

| Interrupteur | Bird S 4B | Bird 35B | Effet |
|---|---|---|---|
| `router` | `auto` (hybride sur un endpoint distant ; `BIRD_ROUTER` s'applique) | `model` | Le 35B décide seul des modules ; les règles écrites restent des indices dans son prompt et le **veto** documenté contre les faux déclenchements connus (`router.validate`, jamais relâché). `Config.router` passe avant `BIRD_ROUTER`. |
| `router_budget_s` | 3 s | 6 s | Budget de l'appel routeur avant que les parseurs décident (`BIRD_ROUTER_BUDGET_S` passe avant). |
| `parser_nets` | oui | non | Filets « en attendant le fine-tuning » : le job de fichier des parseurs préféré à celui du modèle (`_keep_file_job`), la liste de lieux des parseurs préférée à l'épingle unique du modèle (`_keep_list`), l'appel d'un parseur substitué à un module mal argumenté. |
| `route_tools` | oui | non | `agent.route` cache les outils web pour un simple « fais-moi un fichier » ; coupé, tout le catalogue est proposé et le modèle choisit. |
| `prefill_chart` | oui | non | Le harnais trace lui-même le graphique des chiffres tapés par la personne ; coupé, le modèle appelle `make_chart`. |
| `scaffold` | oui | non | Faucon et au-delà : la réflexion s'ouvre sur une méthode imposée (`reflexion.SCAFFOLD`) ; coupé, réflexion libre. |
| `max_steps` | 10 | 16 | Générations par tour. |
| `max_calls_per_step` | 3 | 6 | Appels d'outils lancés d'une génération (les indépendants en parallèle). |
| `max_result_chars` | 6 000 | 24 000 | Un résultat d'outil rendu au modèle. |
| `max_context_chars` | 24 000 | 160 000 | Tous les résultats d'outils d'un tour (documents entiers). |
| `max_side_effects` | 5 | 10 | Brouillons, fichiers et exécutions par tour. |
| `max_console_commands` | 12 | 30 | Commandes de console du runner par tour. |
| `runner_out_chars` / `runner_err_chars` | 4 000 / 1 500 | 16 000 / 6 000 | Sortie et erreurs du runner rendues au modèle (boucles de correction). |
| `runner_files` | 8 | 16 | Fichiers envoyés au runner et rapportés (travail sur plusieurs fichiers). |
| `think_scale` | 1,0 | 2,0 | Multiplie le budget de réflexion de chaque niveau. |

**Jamais un interrupteur, pour aucun modèle** : la validation par schéma de chaque sortie structurée et de chaque
argument d'outil ; la sécurité (texte non fiable, injection, garde d'egress, CSP, bac à sable et jeton du runner,
durée et mémoire d'une exécution) ; la confidentialité ; le garde de marque (`brandguard`) ; « les widgets viennent
des résultats d'outils ou des données de la personne, jamais du texte du modèle ». La règle « le runner n'est pas
utilisé quand un outil dédié existe » vaut pour les deux modèles.

Gardés pour les deux modèles (ce sont des contrôles de justesse, pas des béquilles) : réparation et coercition des
appels d'outils, calculs refaits par le harnais, ancrage des faits, plans de tâche et relecture finale, gardes de
boucle de génération (`find_loop`, `find_soft_loop`).

## 4. Un tour avec le modèle choisi

- La page envoie `model` (mode serveur seulement) ; le serveur le valide : inconnu, malformé ou indisponible →
  Bird S 4B répond et la page reçoit un événement `notice` (« Bird 35B n'est pas disponible pour le moment :
  Bird S 4B vous répond. »), jamais une erreur à l'envoi.
- Tous les appels au modèle du tour (routeur, appels structurés, réponse, outils qui appellent le modèle) passent
  par le client du modèle choisi (`models.TurnClient`).
- **Repli en cours de tour** : si le 35B échoue (injoignable, en panne, refus) **avant** qu'un mot soit affiché, le
  reste du tour passe sur Bird S 4B, une seule fois et sans retour, la page est prévenue (`notice` `model_fallback`)
  et le reçu nomme le modèle qui a réellement répondu (`model_id`, `model_switched`). Après le premier mot, pas de
  repli : l'erreur suit le chemin habituel.
- Une confirmation, un plan ou une suite de tâche longue est terminé par le modèle qui l'a émis (jeton signé lié au
  modèle).
- Le reçu de chaque réponse mentionne discrètement le modèle quand ce n'est pas Bird S 4B.
- Le garde de marque nomme le modèle qui a répondu dans sa phrase d'identité (`models.label_of`) ; le catalogue
  d'outils et les prompts que le modèle lit ne nomment aucun modèle (texte identique pour les deux, comme les
  données d'entraînement).

## 5. Bird local et mode sécurisé

Bird local fait tourner Bird S 4B sur l'ordinateur de la personne : Bird 35B y est listé, grisé « En ligne
uniquement », et son endpoint n'est jamais contacté (`Hosted.why_not` teste le mode local avant la disponibilité).
Le mode sécurisé (`docs/SECURE_MODE.md`) fonctionne dans Bird local : il n'est pas modifié.

## 6. Mesurer avant de garder

Chaque interrupteur du profil `LOOSE` se mesure avant / après sur les jeux fixes, chiffres notés dans
`docs/measures/`. Une fois le 35B servi :

```sh
# le banc des déclenchements (hors ligne, ne doit jamais régresser ; les deux modèles partagent les parseurs)
.venv/bin/python -I scripts/trigger_bench.py

# le routeur, sur l'endpoint du 35B (--mode model = le profil LOOSE ; --mode hybrid = celui du 4B)
.venv/bin/python -I scripts/router_eval.py --base-url "$BIRD_MODEL_35B_BASE_URL" --model "${BIRD_MODEL_35B:-bird-35b}" --mode model

# les évaluations de bout en bout (canvas_eval, refusal_eval, …) passent par l'application : BIRD_MODEL_EVAL fait
# répondre le 35B avec tout son profil (interrupteurs, réflexion, échantillonnage), BIRD_BASE_URL garde le 4B en repli
BIRD_MODEL_EVAL=bird-35b .venv/bin/python -I scripts/canvas_eval.py --out out/canvas_eval_35b.json

# un interrupteur à la fois : modifier sa valeur dans models.LOOSE, relancer, comparer
```

Les scripts qui prennent `--base-url` / `--model` (`harness_eval.py`, `reflexion_eval.py`, `brand_eval.py`) visent
l'endpoint donné avec la configuration par défaut : pointés sur le 35B, ils mesurent le modèle avec le profil du 4B
(le bras « avant » d'une comparaison d'interrupteurs).

## 7. Ajouter un modèle

Une entrée `ModelSpec` dans `REGISTRY` (libellé, nom servi, trois variables d'environnement, budgets, réflexion,
échantillonnage, ligne FR/EN, local ou non, énergie sourcée ou `None`, profil d'autonomie), sa lecture dans
`settings._model_endpoints` (automatique pour toute clé du registre), des tests dans `tests/test_models.py`, et des
cas d'évaluation. Aucun autre code ne teste le nom d'un modèle. Les textes produit ne disent jamais le matériel, le
modèle de base ni où le modèle tourne (`tests/test_models.py::test_product_words_never_name_hardware_base_model_or_hosting`).
