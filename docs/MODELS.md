# Les modèles de Bird

Le chat hébergé donne la priorité à **Bird 35B Fast**, puis à **Bird 35B** et à **Bird S 4B**.
**Bird35 Factory** intervient en dernier recours, en mode externe (§ 1 bis).
Les modèles externes à la demande nécessitent un choix explicite (§ 1 ter).
Bird local propose les deux modèles ci-dessous.

| | **Bird S 4B** (par défaut) | **Bird 35B** |
|---|---|---|
| Ligne du sélecteur | « Rapide et léger, disponible aussi en local » | « Notre modèle le plus puissant, pour les tâches de bureau exigeantes » |
| Identifiant (`model` de `/api/chat`) | `bird-s-4b` | `bird-35b` |
| Capacités (sélecteur) | « Lit les images · Réflexion · Outils · Contexte 8 k » | « Voit les images · Réflexion approfondie · Outils · Contexte 1 M » |
| Bird local | oui | oui, sur les machines de 48 Go de mémoire ou plus (§ 5) |
| Mode sécurisé | oui (c'est le modèle de Bird local) | oui, quand Bird local sert Bird 35B |

Code : `birds/harness/models.py` (le registre : **une** entrée par modèle, toutes les différences y sont des
données), `birds/web/models_web.py` (côté serveur du sélecteur), `birds/web/static/model-picker*.js` (le sélecteur) ·
tests : `tests/test_models.py`, `tests/js/model-picker.test.mjs`.

Avec Bird S 4B seul configuré, le sélecteur montre Bird 35B grisé « Bientôt disponible ».
Les réglages historiques de Bird S 4B sont vérifiés par
`tests/test_models.py::test_4b_autonomy_is_exactly_the_harness_defaults`.

## 1. Brancher Bird 35B

Trois variables d'environnement, comme pour Bird S 4B (`BIRD_BASE_URL`, `BIRD_MODEL`, `BIRD_API_KEY`) :

| Variable | Rôle |
|---|---|
| `BIRD_MODEL_35B_BASE_URL` | Adresse du serveur compatible OpenAI, terminée par `/v1`. Sans elle, le 35B reste « Bientôt disponible ». |
| `BIRD_MODEL_35B` | Nom servi (`--served-model-name`) ; par défaut `bird-35b`. |
| `BIRD_MODEL_35B_API_KEY` | Clé du serveur. **Environnement uniquement**, jamais dans un fichier ; n'apparaît ni dans `repr(Settings)`, ni dans `/api/health`. |
| `BIRD_MODEL_35B_ROUTE` | `auto` (défaut) : `/v1/completions` avec le prompt rendu par Bird, `/v1/chat/completions` (outils natifs, images en `image_url`) quand le tour porte des images ; `chat` : toujours la route chat ; `raw` : jamais. Un refus de la route chat (400/404/405) repasse en `raw` et s'en souvient. |
| `BIRD_MODEL_35B_CONTEXT` | Le contexte que le serveur sert vraiment (`--max-model-len`, `-c`), en jetons ; le budget du tour et la ligne « Contexte » du sélecteur en tiennent compte. Sans elle : 1 048 576. |
| `BIRD_MODEL_EVAL` | **Évaluations seulement** : `bird-35b` fait répondre le 35B (avec tout son profil) aux requêtes qui ne nomment aucun modèle, pour lancer les évaluations existantes sans les modifier (§ 6). À ne jamais poser en production. |

L'adresse est déclarée au garde d'egress comme les autres endpoints de modèle (`outbound.register(..., "model")`) ;
le navigateur ne la voit jamais (CSP stricte inchangée).

**Disponibilité** = configuré **et** joignable : `GET /v1/models` de l'endpoint, lu en arrière-plan et gardé
60 s (`models.Status`) ; `/api/health` n'attend jamais plus de 1,5 s. Raisons affichées : « Bientôt disponible »
(pas configuré), « Momentanément indisponible » (endpoint en panne), « En ligne uniquement » (Bird local).

**Gabarit de conversation.** Chaque modèle est rendu avec **son** gabarit : celui du 4B dans
`birds/harness/template.py`, celui du 35B vendu tel quel dans `birds/harness/chat_template_35b.jinja` (celui de son
entraînement ; somme SHA-256 vérifiée par `tests/test_bird35b.py`). Le 35B y reçoit une ligne d'effort
(« Reasoning effort is set to high. »), ses outils dans un tour système à part, les résultats d'outils en tour `tool`,
et un prompt de génération qui finit par `<think>` (réflexion) ou `<think></think>` (sans). `models.ModelTemplate`
choisit le gabarit à chaque tour : après un repli sur Bird S 4B, c'est le gabarit du 4B, sans identité ni images.
Le format des appels d'outils (`<tool_call><function=…><parameter=…>`) est le même pour les deux : un seul parseur.

**Route chat (outils natifs).** Sur `/v1/chat/completions` (vLLM, serveur llama.cpp, TGI), Bird envoie `messages`,
`tools` (`tool_choice: auto`) et `chat_template_kwargs`, et `birds/harness/chatroute.py` reconvertit le flux
(`reasoning_content` / `reasoning`, `content`, `tool_calls` par index, ou un message entier) dans le texte que le
parseur lit déjà : même boucle d'agent, même streaming. Une réflexion coupée par `length` reste ouverte ; un contenu
sans séparation de la réflexion est retenu jusqu'à `</think>`. Transcriptions enregistrées : `tests/data/chat_route/`.

**Identité.** Le prompt système du 35B porte toujours son identité (« Ton modèle est Bird 35B : 35 milliards de
paramètres, conçu en France par Bird Models… », FR ou EN selon le prompt, une seule fois) ; cas d'évaluation :
`tests/data/identity_35b_eval.jsonl` (`scripts/model_bench.py --suites identity`).

**Vision.** Le 35B lit les images : photos, captures, pages de PDF scannés et graphiques joints partent au modèle en
parties `image_url` (data URL seulement, jamais une adresse distante), en plus de la transcription que le 4B reçoit
déjà. `birds/harness/vision.py` les borne : 8 images par tour, 1 568 px de côté, 5 Mo chacune (réencodées en JPEG
au besoin, 50 Mpx au plus à l'ouverture). Le 4B ne reçoit jamais d'image. Les widgets viennent toujours des résultats
d'outils. Cas d'évaluation : `evals/vision/cases.jsonl` (facture, graphique, tableau, scan).

**Capacités dans `/api/health`.** Chaque entrée de `models[]` porte `capabilities` : `images` (`native` / `read` /
`null`), `thinking`, `effort`, `tools`, `context_tokens` (le plus petit de ce qui est servi et du modèle),
`max_output_tokens`, `local_memory_gb`. Le sélecteur en tire ses indices ; le bouton Réflexion n'apparaît que pour un
modèle qui réfléchit, et une image jointe à un modèle qui ne lit pas les images est refusée avec une phrase claire.

## 1 bis. Bird35 Factory en mode externe

`bird-35b-factory` est le quatrième profil du chat hébergé. Lorsqu’il est configuré et activé, il peut
prendre un nouveau tour si aucun des trois modèles prioritaires ne peut répondre. Une conversation en
cours de génération ne bascule pas vers Factory. Bird local et la démo ne le proposent pas.

**Destination des données.** Un tour confié à Factory envoie les messages nécessaires à la réponse,
l’historique retenu, les descriptions des outils et les résultats inclus dans le contexte à un service
externe via Hugging Face Inference Providers. Bird utilise exclusivement `Qwen/Qwen4-35B-A3B` sur
`https://router.huggingface.co/v1/chat/completions`. L’adresse, le modèle et la route sont fixes.

Le nom du modèle est visible dans la barre de saisie. La rubrique « Destinataires » de la politique
de confidentialité détaille les données communiquées. Le client indique le modèle affiché lors de
l’envoi. Si le serveur doit utiliser Factory alors que le navigateur affichait un autre modèle,
il interrompt l’envoi avant tout transfert au fournisseur. Le brouillon et les pièces jointes
restent disponibles. La personne peut vérifier le modèle, modifier son message ou le renvoyer.

**Configuration serveur.** Bird lit la première valeur non vide parmi `BIRD_MODEL_35B_FACTORY_API_KEY`,
`HF_TOKEN` et `HF`, dans cet ordre. Une clé installée pour Bird Image dans `HF_TOKEN` peut donc aussi
configurer Factory. La clé générique `BIRD_API_KEY` reste exclue. Sans clé compatible, le profil est
absent de la liste publique. Pour le désactiver indépendamment de Bird Image, utiliser la console
des modèles (§ 4 bis). Le navigateur ne reçoit aucune clé.

**Disponibilité et limites.** L’état tient compte des échecs des appels réels. Le contrôle de disponibilité
ne lance aucune génération et ne consulte pas le catalogue `/models` du routeur. Un profil prêt signifie
que Bird peut tenter la requête. Seul l’appel réel confirme la prise en charge du modèle et les droits
du compte. Le fournisseur applique son gabarit de conversation. Bird conserve les outils, sans paramètres
vLLM ni réglage d’effort, et utilise les transcriptions des images. Le budget de Bird est de 32 768 jetons
de contexte et 8 192 en sortie. L’estimation énergétique reste en attente de mesures propres au service.
Les tests hors ligne sont dans `tests/test_factory_spec.py`.

## 1 ter. Modèles externes à la demande

Pour proposer un profil dans le chat BirdCloud, préparer les migrations, les droits et la grille
comme décrit dans [le plan BirdCloud](BIRDCLOUD_AGENT.md). Activer `BIRD_MODEL_CHOICE=1` et
`BIRD_CLOUD_METERING=1` en recette pour le suivi simulé, puis définir sa clé dédiée
sur le serveur. Les clés des autres profils, `HF` et `HF_TOKEN` ne l’activent jamais. Si une liste de
modèles a déjà été enregistrée, activer également le profil dans la console. L’administrateur peut
désactiver chaque modèle indépendamment de Bird35 Factory.

| Identifiant | Clé serveur | Route fixe chez Hugging Face | Contexte en jetons | Images |
|---|---|---|---:|---|
| `gpt-oss-120b` | `BIRD_MODEL_GPT_OSS_120B_API_KEY` | `openai/gpt-oss-120b:deepinfra` | 131 072 | Non |
| `deepseek-v41-flash` | `BIRD_MODEL_DEEPSEEK_FLASH_API_KEY` | `deepseek-ai/DeepSeek-V4.1-Flash-1214:cloudflare` | 1 048 576 | Oui |
| `deepseek-v4-pro` | `BIRD_MODEL_DEEPSEEK_PRO_API_KEY` | `deepseek-ai/DeepSeek-V4-Pro-0813:deepinfra` | 1 048 576 | Non |
| `qwen3-coder` | `BIRD_MODEL_QWEN_CODER_API_KEY` | `Qwen/Qwen3-Coder-480B-A35B-Instruct:deepinfra` | 262 144 | Non |
| `qwen3-vl` | `BIRD_MODEL_QWEN_VL_API_KEY` | `Qwen/Qwen3-VL-235B-A22B-Instruct:deepinfra` | 262 144 | Oui |
| `mimo-v26-pro` | `BIRD_MODEL_MIMO_PRO_API_KEY` | `XiaomiMiMo/MiMo-V2.6-Pro-RL:deepinfra` | 1 048 576 | Non |

Chaque envoi doit désigner le même profil dans `model` et `X-Bird-Displayed-Model`. Bird conserve
ses priorités habituelles pour les autres envois. Aucun de ces profils ne devient un modèle par défaut
ou de secours. Si le profil choisi est indisponible, la demande échoue sans changer de fournisseur.

Le routeur de Hugging Face (`https://router.huggingface.co/v1/chat/completions`) transmet à DeepInfra
ou à Cloudflare le contexte utile au tour, y compris les messages, les extraits de documents, les
descriptions d’outils et leurs résultats. Pour les deux modèles visuels, cela peut inclure des images
jointes, des scans et des captures. Les images doivent être intégrées aux messages, avec une limite de
huit par appel, 1 568 pixels de côté et 5 Mo chacune. Bird refuse les adresses distantes.

Le sélecteur n’envoie aucune requête de test. Seul un appel réel confirme les droits et la disponibilité
du fournisseur. Ces six modèles prennent en charge le texte, les outils et les sorties structurées.
Bird borne chaque génération à 16 384 jetons. Du niveau Colibri au niveau Albatros, GPT-OSS utilise
`low`, `low`, `medium`, `high`, `high` et DeepSeek utilise `none`, `low`, `high`, `high`, `max`.
Les profils Qwen3 et MiMo ne reçoivent aucun paramètre de raisonnement.
Les tests hors ligne figurent dans `tests/test_gpt_oss.py`.

## 2. Ce qui change d'un modèle à l'autre (le registre)

Chaque champ de `ModelSpec` :

| Champ | Bird S 4B | Bird 35B |
|---|---|---|
| `context_tokens` | 8 192 (ce que servent les déploiements ; un refus du moteur corrige encore la valeur) | 1 048 576 (`max_position_embeddings` de sa configuration ; `BIRD_MODEL_35B_CONTEXT` pour ce qui est servi) |
| Paramètres / actifs par jeton | 4 milliards | 35 milliards, environ 3 milliards actifs (mélange d'experts) |
| Gabarit / route | ChatML de `template.py` / `raw` | `chat_template_35b.jinja` / `auto` |
| Vision | lecture par transcription | images envoyées au modèle (8, 1 568 px, 5 Mo) |
| `max_tokens` (par génération) | 1 536 | 8 192 |
| `history_tokens` / `history_msg_tokens` | 6 000 / 3 168 | 48 000 / 16 000 |
| Réflexion coupée | `{"enable_thinking": false}` | `{"enable_thinking": false, "reasoning_effort": "off"}` |
| Réflexion active | `{"enable_thinking": true}` | `{"enable_thinking": true, "reasoning_effort": "high", "preserve_thinking": true}` |
| Effort par niveau du Mode Réflexion | — | Hirondelle `low`, Faucon `high`, Chouette `xhigh`, Albatros `xhigh` |
| Échantillonnage, réponse | celui du client (température 0, comme toujours) | température 0,7, top_p 0,8, top_k 20, presence_penalty 1,5 |
| Échantillonnage, réflexion | celui du client | température 1,0, top_p 0,95, top_k 20 |
| Échantillonnage, code (Canevas code : réflexion, réponse et suite) | celui du client | température 0,6, top_p 0,95, top_k 20, presence_penalty 0 (`sampling["code"]`, `Config.sampling_task`) |
| Énergie (panneau Consommation) | chiffres sourcés de `birds/web/settings.py` (0,091 / 0,0055 Wh pour 1 000 jetons écrits / lus) | **mesurés** sur son serveur le 10/12/2026 (`ENERGY_35B`, `docs/measures/energy-35b-2026-12-10.md`) : 0,28 / 0,0058 Wh ; Bird 35B Fast a les siens (`ENERGY_35B_FAST`, `docs/measures/energy-35b-fast-2026-12-10.md`) : 0,46 / 0,023 Wh ; jamais les chiffres du 4B (`models.energy_config`) |
| Autonomie | profil d'aujourd'hui | profil `LOOSE` (§ 3) |

L'échantillonnage du 35B ne s'applique qu'aux générations de réponse (`agent._generate`) ; les appels structurés
(routeur, plans, extractions validées par schéma) restent à température 0 sur les deux modèles.

**Réflexion.** Quand elle s'allume, c'est la même décision pour les deux modèles (Mode Réflexion : Auto ou le niveau
choisi) ; le 35B y reçoit un niveau d'effort et un budget de réflexion doublé (`think_scale` 2,0). Dans un tour, le
gabarit garde la réflexion des étapes d'outils qui suivent la dernière question (les deux modèles) ; d'un tour à
l'autre elle n'est pas renvoyée, sauf sous le bras mesuré « keepthink » des tours de code du 35B (§ 6, « Bras des
tours de code »). L'interface la montre repliée sous « Réflexion », jamais comme texte de réponse.

**`preserve_thinking` n'a aucun effet d'un tour à l'autre dans le chat.** Le 35B le reçoit à `true` (tableau
ci-dessus), mais `history.window` / `history._render` ne transmettent que le texte dit (`content`) des tours
précédents : il n'y a aucune réflexion passée à préserver. Dans le tour en cours, le gabarit 35B rejoue la réflexion
des étapes qui suivent la dernière question, `preserve_thinking` ou pas (`chat_template_35b.jinja`). C'est voulu :
Kimi CLI / Kimi Code laissent aussi la réflexion des tours passés éteinte par défaut (`thinking.keep`, opt-in, coûteux
en jetons d'entrée). Ne pas « activer » ce réglage en croyant changer le chat ; une mesure éventuelle passe par le bras
keepthink des tours de code. Test : `tests/test_reasoning_trim.py::test_preserve_thinking_changes_nothing_across_chat_turns`.

**Près de la fenêtre, la réflexion part en premier.** Avant chaque génération, l'agent estime l'invite (caractères ÷
caractères par jeton mesurés par l'endpoint, 3 au départ) contre la fenêtre du modèle (celle que l'engin sert, sinon
`context_tokens` du profil : 8 192 pour Bird S 4B). À 85 % de la fenêtre, ou quand la place de sortie de l'étape
(au plus 35 % de la fenêtre) ne tient plus, la réflexion des étapes d'outils plus anciennes du tour est réduite à sa
fin (600 caractères), puis retirée, jusqu'à 70 % ; les 2 dernières étapes gardent la leur entière ; résultats
d'outils et texte de la personne ne sont jamais touchés à ce stade (`agent.trim_reasoning`, `Agent._fit_window`).
Après un refus de contexte, `shrink_messages` suit le même ordre avant de couper les résultats d'outils. Mesures :
`docs/measures/thinking-kimi-reasoning-trim-2026-12-10.md`.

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
| `code_tokens` / `code_patch_tokens` | 3 200 / 6 000 | 16 384 / 16 384 | Réponse d'une nouvelle page du Canevas code et d'une modification (une page de 600 à 1 200 lignes en un tour ; une modification voit jusqu'à ~52 000 caractères de fichiers). |
| `free_code` | non | oui | Création libre (`docs/CANVAS.md` § 20) : le modèle peut répondre « none » au choix du kit et écrire une page entièrement la sienne, et une page qui apporte son propre design est exécutée telle quelle même quand un modèle de page était proposé (`codekit.own_design`). |

Hors `Autonomy`, `ModelSpec.code_env` (Bird 35B seulement) ajoute au message système de ses réponses principales — jamais
d'un appel routeur ou structuré — une phrase sur l'environnement de code : où une page s'exécute (aperçu isolé, sans
réseau), sous quelle forme l'écrire, ce que Bird fournit hors ligne (three.js, lil-gui). Bird S 4B garde ses prompts
octet pour octet.

**Jamais un interrupteur, pour aucun modèle** : la validation par schéma de chaque sortie structurée et de chaque
argument d'outil ; la sécurité (texte non fiable, injection, garde d'egress, CSP, bac à sable et jeton du runner,
durée et mémoire d'une exécution) ; la confidentialité ; le garde de marque (`brandguard`) ; « les widgets viennent
des résultats d'outils ou des données de la personne, jamais du texte du modèle ». La règle « le runner n'est pas
utilisé quand un outil dédié existe » vaut pour les deux modèles.

Gardés pour les deux modèles (ce sont des contrôles de justesse, pas des béquilles) : réparation et coercition des
appels d'outils, calculs refaits par le harnais, ancrage des faits, plans de tâche et relecture finale, gardes de
boucle de génération (`find_loop`, `find_soft_loop`).

## 3 bis. Le système d'agent de chaque modèle (11/12/2026)

Demande du propriétaire : « dans l'admin, laisse-nous choisir le système d'agent utilisé pour chaque modèle pour
éviter les confusions ». Le code a **trois** systèmes ; un modèle en fait tourner un seul. Ils sont nommés et décrits
à un seul endroit, `birds/harness/agentsystem.py` (`SYSTEMS`), qui dit aussi les interrupteurs que chacun règle :
rien d'autre dans le code ne connaît ces détails.

| Système | Nom | Ce qui se passe | Code | Demande au modèle | Interrupteurs réglés |
|---|---|---|---|---|---|
| **Guidé** | `guided` | Le harnais décide du tour avant le modèle : routeur de modules, règles en indices et filets, modules pré-appelés, planificateur du canevas, appels structurés validés par schéma. Une page du canevas s'écrit ou se modifie en **une** génération. | `Agent.run` (`birds/harness/agent.py`), `router.py`, `canvas_web.plan_for` | Tout modèle. | `agent_first = non`, `work_loop = non` |
| **Agent** | `agent` | Une boucle d'agent par tour de chat : le modèle reçoit le catalogue d'outils, choisit ses outils (appels natifs), tient sa liste de tâches (`todo_write`) et ouvre lui-même un livrable dans le canevas (`create_in_canvas`). Le canevas écrit encore la page en une génération. | `birds/harness/agentfirst.py` | Appels d'outils natifs en boucle (`ModelSpec.tool_loop`), contexte entraîné de 32 768 jetons ou plus. | `agent_first = oui`, `work_loop = non` |
| **Agent + boucle de travail** | `agent_loop` | Comme « Agent », et le travail sur un projet de code du canevas se fait en plusieurs étapes vérifiées : lire, modifier (un commit par changement), exécuter, lire l'erreur, corriger, contrôle final refait par le harnais. | `birds/canvas/work.py`, `birds/web/canvas_work.py` | Comme « Agent ». | `agent_first = oui`, `work_loop = oui` |

Un système ne règle **que** ces deux interrupteurs. Les budgets, le mode du routeur, l'échantillonnage et la route
restent ceux du profil du modèle : « Guidé » sur Bird 35B, c'est le harnais d'avant le 10/12/2026 avec les budgets du
35B (routeur `model`), pas le profil du 4B.

**Par défaut aujourd'hui** (ce que dit `Autonomy` dans le registre) :

| Modèle | Système par défaut | Systèmes possibles | Variable d'environnement |
|---|---|---|---|
| Bird 35B Fast | `agent_loop` | `guided`, `agent`, `agent_loop` | `BIRD_MODEL_35B_FAST_AGENT_SYSTEM` |
| Bird 35B | `agent_loop` | `guided`, `agent`, `agent_loop` | `BIRD_MODEL_35B_AGENT_SYSTEM` |
| Bird S 4B | `guided` | `guided` seulement : il n'est pas entraîné à enchaîner seul des appels d'outils et garde ses prompts d'entraînement octet pour octet (`tool_loop = non`, contexte de 8 192 jetons) | `BIRD_AGENT_SYSTEM` |
| Bird35 Factory | `agent_loop` | `guided`, `agent`, `agent_loop` | `BIRD_MODEL_35B_FACTORY_AGENT_SYSTEM` |
| GPT-OSS 120B | `agent_loop` | `guided`, `agent`, `agent_loop` | `BIRD_MODEL_GPT_OSS_120B_AGENT_SYSTEM` |
| DeepSeek V4.1 Flash | `agent_loop` | `guided`, `agent`, `agent_loop` | `BIRD_MODEL_DEEPSEEK_FLASH_AGENT_SYSTEM` |
| DeepSeek V4 Pro | `agent_loop` | `guided`, `agent`, `agent_loop` | `BIRD_MODEL_DEEPSEEK_PRO_AGENT_SYSTEM` |
| Qwen3 Coder | `agent_loop` | `guided`, `agent`, `agent_loop` | `BIRD_MODEL_QWEN_CODER_AGENT_SYSTEM` |
| Qwen3 VL | `agent_loop` | `guided`, `agent`, `agent_loop` | `BIRD_MODEL_QWEN_VL_AGENT_SYSTEM` |
| MiMo V2.6 Pro | `agent_loop` | `guided`, `agent`, `agent_loop` | `BIRD_MODEL_MIMO_PRO_AGENT_SYSTEM` |

**Qui décide** (`agentsystem.resolve`, un seul résolveur) : le choix enregistré dans la console (`/admin` → Modèles →
« Système d'agent par modèle ») > la variable d'environnement du modèle (`guided`, `agent` ou `agent_loop`) > le
réglage par défaut du registre. Un système que le modèle ne peut pas faire tourner n'est jamais appliqué : la console
le refuse (`422 incompatible`), et s'il se trouvait quand même dans la base ou dans la variable, le résolveur le saute
et la source suivante décide (la console l'affiche).

- **Où c'est appliqué.** Le registre construit les réglages d'un modèle avec sa variable
  (`ModelSpec.config()` → `agentsystem.autonomy(self, live=False)`) ; le choix de la console est appliqué **à chaque
  tour** (`HarnessBackend._config` → `agentsystem.apply`), donc sans redémarrage, et un choix repris ne laisse rien
  derrière lui. Rien de choisi : l'objet `Autonomy` du registre est rendu tel quel et la configuration du tour n'est
  pas touchée (Bird S 4B octet pour octet, `tests/test_agent_system.py`, `tests/test_models.py`).
- **Où vit le choix.** La base de Bird : `public.bird_agent_systems(op, model_key, choice)` sur `bird.app_settings`
  (clé `agent_systems`, `deploy/supabase/migrations/0020_agent_systems.sql` : RLS, rien pour `anon` /
  `authenticated`, fonction `security definer` pour `service_role` seulement). Chaque instance relit au plus toutes
  les 30 s (`birds/web/agent_choice.py`) ; une lecture qui échoue garde la dernière valeur vue. Sans base : le choix
  de la console ne vaut que pour l'instance, la variable du modèle est le réglage durable (Bird local, scripts).
- **Les réglages de test passent après.** `BIRD_AGENT_FIRST=0` (coupe la boucle d'agent, `agentfirst.enabled`) et
  `BIRD_WORK_LOOP=0|1` (force la boucle de travail, `canvas_work.enabled`) restent des bras A/B lus là où les boucles
  démarrent ; la ligne « État actuel » de la console en tient compte et les nomme. Un appel de l'API, un agent de
  Bird AI Studio et un tour de données gardent le chemin guidé quel que soit le système (`backends.py`).
- **État actuel** (lecture seule, par modèle) : la route (`chat`, `raw` ou `auto`), le contexte utilisé (celui que le
  moteur sert quand le déploiement le dit, sinon celui du profil), boucle d'agent et boucle de travail actives ou
  coupées, mode du routeur.
- Écriture : `POST /api/admin/agent-systems {"model": "<clé>", "system": "guided" | "agent" | "agent_loop" | null}`
  (`null` : revenir au réglage par défaut ; session de la console, même origine, en-tête `X-Bird-Admin`), une ligne
  d'audit `{"action": "agent_system", "model": "<clé>", "system": "<nom>" | "default", "ok"}`.
- Ajouter un système : une entrée `System` dans `agentsystem.SYSTEMS` (libellés FR/EN, exigences, interrupteurs), des
  cas dans `tests/test_agent_system.py`, puis la mesure avant / après sur les jeux fixes (§ 6).
- Captures : `scripts/agent_systems_demo.py` + `scripts/agent_systems_shot.js`
  (`docs/screenshots/agent-systems-*.png`).

## 4. Un tour avec le modèle choisi

- La page envoie `model` en mode serveur. Si un modèle Bird est inconnu ou indisponible, le serveur peut
  proposer un autre modèle actif et la page reçoit un événement `notice`. Le serveur refuse l’envoi si
  le modèle externe affiché ne correspond pas à la destination prévue (§ 1 bis et § 1 ter).
- Tous les appels au modèle du tour (routeur, appels structurés, réponse, outils qui appellent le modèle) passent
  par le client du modèle choisi (`models.TurnClient`).
- **Repli en cours de tour** : si le 35B échoue (injoignable, en panne, refus) **avant** qu'un mot soit affiché, le
  reste du tour passe sur Bird S 4B, une seule fois et sans retour, la page est prévenue (`notice` `model_fallback`)
  et les métadonnées conservent le modèle qui a réellement répondu (`model_id`, `model_switched`). Après le premier mot, pas de
  repli : l'erreur suit le chemin habituel.
- Un jeton signé rattache une confirmation, un plan ou la suite d’une tâche longue à son modèle d’origine.
  Pour reprendre sur un modèle à la demande, le client doit aussi le désigner et l’afficher lors du nouvel envoi.
- Le reçu de consommation et son export Markdown omettent les identifiants de routage, y compris pour les tours
  enregistrés. Pour Factory, le détail du reçu indique uniquement « Bird 35 factory », selon le modèle qui a
  répondu à ce tour. Le sélecteur conserve le nom du modèle proposé pour le prochain envoi.
- Le garde de marque nomme le modèle qui a répondu dans sa phrase d'identité (`models.label_of`) ; le catalogue
  d'outils et les prompts que le modèle lit ne nomment aucun modèle (texte identique pour les deux, comme les
  données d'entraînement).

### 4 bis. Activer les modèles (console, 10/12/2026)

Le propriétaire choisit dans `/admin`, onglet **Modèles**, les modèles hébergés que Bird utilise (un interrupteur par
modèle, dans l'ordre de priorité `models.PRIORITY`). Demande du propriétaire : « mets en admin le modèle à activer ou
les modèles à activer pour que je puisse les gérer » (Bird disait encore démarrer le 4B pendant le redémarrage du 35B).

- **Un modèle en pause** (`birds/web/model_switch.py`, `Hosted.on`) n'est jamais choisi, jamais sondé (une sonde
  réveille une machine en veille), jamais pris en relais (`next_after` rend `None` quand le 4B est en pause : le tour
  garde l'erreur calme du modèle choisi), jamais lié à une confirmation, jamais suivi par les fonctions annexes
  (`Hosted.current`). `extra_ready` / `extra_starting` / `ranked` ne voient que les modèles activés.
- La page le liste « En réserve » / « On standby » (raison `disabled`), comme les modèles que le système de priorité
  garde de côté. Quand le seul modèle activé se réveille, `/api/health` dit `model_state: "waking"` d'après **son**
  état (`Hosted.lead_state`, `waking_since` de son `Status`) : la page affiche « Bird 35B se réveille », jamais un
  passage sur un autre modèle.
- **Tous en pause** (autorisé ; la console demande confirmation avant d'éteindre le dernier) : `/api/health` dit
  `models_off: true`, `model_state: "off"`, chaque modèle `available: false, reason: "disabled"` ; `/api/chat` refuse
  avant tout décompte avec `503 models_disabled` ; `/api/endpoint/test` répond `status: "models_disabled"`. La page
  ouvre une seule fenêtre pour le chat hébergé. Un arrêt volontaire de tous les modèles ou une pause explicitement
  confirmée pour chaque modèle actif donne `models_paused: true`. Une panne confirmée de tout le catalogue ouvre
  la même fenêtre avec une explication neutre. Un modèle en cours de démarrage, une réponse isolée en échec ou un
  modèle de secours disponible ne suffisent pas. L’utilisateur peut fermer la fenêtre, préparer son message,
  vérifier la disponibilité et rouvrir la fenêtre avec « Contact et Académie ». « Nous contacter » ouvre un
  formulaire distinct du chat. « Visiter l’Académie » ouvre les cours dans la langue du chat.
  Le film « Une journée avec Bird » (1 min 44, 16/9, sans son, texte en français) est lu sur demande.
  Il est hébergé par Bird et partagé avec la page À propos.
- **Où vit le choix** : la base de Bird, `public.bird_models_enabled(op, keys)` sur `bird.app_settings`
  (`deploy/supabase/migrations/0016_models_enabled.sql` : RLS, rien pour `anon` / `authenticated`, fonction
  `security definer` exécutable par `service_role` seulement). Chaque instance relit au plus toutes les 30 s ; une
  lecture qui échoue garde la dernière valeur vue (jamais « tout allumé » par surprise). Sans base :
  `BIRD_MODELS_ENABLED` (liste séparée par des virgules, `none` pour aucun), et le choix de la console ne vaut que
  pour l'instance. Rien de choisi nulle part : tous les modèles configurés.
- Écriture : `POST /api/admin/models {"enabled": [...]}` (session de la console, même origine, en-tête
  `X-Bird-Admin`), une ligne d'audit `{"action": "models", "on": n, "<clé>": true|false}`. Bird local n'est pas
  concerné (il sert le modèle installé).
- Captures : `scripts/models_switch_demo.py` + `scripts/models_switch_shot.js` (`docs/screenshots/models-*.png`).

## 5. Bird local et mode sécurisé

Bird local fait tourner sur l'ordinateur de la personne le modèle qu'elle a installé : Bird S 4B par défaut, ou
Bird 35B avec `BIRD_SERVED_MODEL=bird-35b` (`install.sh` : version GGUF en morceaux et sa vision
`mmproj-bird-35b-v3-f16.gguf`, llama.cpp ; 48 Go de mémoire ou plus en Q4_K_M, 72 Go en Q8_0 ; `docs/LOCAL.md`).
`Settings.served_model` dit au serveur quel profil sert son propre backend (gabarit, réflexion, images, budgets).
L'autre modèle est listé grisé : Bird 35B « À installer : 48 Go de mémoire ou plus » sur une installation 4B ; aucun
endpoint en ligne n'est jamais contacté (`Hosted.why_not` teste le mode local avant la disponibilité).
Le mode sécurisé (`docs/SECURE_MODE.md`) fonctionne dans Bird local : il n'est pas modifié.

## 6. Mesurer avant de garder

Chaque interrupteur du profil `LOOSE` se mesure avant / après sur les jeux fixes, chiffres notés dans
`docs/measures/`. Une fois le 35B servi :

```sh
# 4B contre 35B sur les mêmes jeux fixes (banc, identité, vision), n'importe quel endpoint compatible OpenAI :
# --dry-run rend les prompts sans rien appeler ; --compare met deux résultats côte à côte
.venv/bin/python -I scripts/model_bench.py --profile bird-35b --base-url "$BIRD_MODEL_35B_BASE_URL" --bench bench.jsonl --out out/bench_35b.json
.venv/bin/python -I scripts/model_bench.py --profile bird-s-4b --base-url "$BIRD_BASE_URL" --bench bench.jsonl --out out/bench_4b.json
.venv/bin/python -I scripts/model_bench.py --compare out/bench_4b.json out/bench_35b.json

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

### Bras des tours de code (étude Unsloth, 10/12/2026)

Cinq leçons de l'étude, chacune un bras qu'on allume seul pour la mesurer, lues à un seul endroit
(`birds/harness/codearms.py`, variable `BIRD_CODE_ARMS`, noms séparés par des virgules, `all` pour tous). Sans la
variable : le comportement d'aujourd'hui. Elles ne touchent qu'un tour de code (canevas de type code) d'un modèle qui
code librement (Bird 35B, 35B Fast) ; Bird S 4B n'en reçoit aucune (`scripts/canvas_4b_fingerprint.py --check`).

| Bras | Ce qui change | Où |
|---|---|---|
| `nocut` | Pas de coupure de réflexion par budget : la fenêtre (place laissée par le prompt et une page de 12 000 jetons) et le temps du tour la bornent ; la coupure de boucle reste. Si la fenêtre coupe quand même, la page est demandée une fois avec la fin de la réflexion (12 000 caractères). Délai dépassé : l'arrêt honnête du tour (`giveup`), pas de segments de continuation aujourd'hui. Fenêtre connue par `llm.context_limit` ou `BIRD_MODEL_35B_FAST_CONTEXT` (32 768 sur 35B Fast, lu dans `/props`). | `agent._generate`, `agent.run` (coupure `length`) |
| `sampling` | Le code est écrit avec l'échantillonnage du mode, y compris après une réflexion fermée par le harnais ; pas de `presence_penalty` 1,5 sur du code ; `min_p` 0 et `repetition_penalty` 1,0 envoyés sur les deux routes. llama-server du 35B Fast a `min_p` 0,05 par défaut (`/props`, 10/12/2026). | `agent._generate` |
| `caps` | Plafond de sortie à 32 768 jetons pour la réponse du 35B, une nouvelle page et une page réécrite ; le client le borne à la fenêtre servie. | `ModelSpec.config` |
| `keepthink` | La réflexion des deux dernières réponses qui ont écrit une page de code repart avec elles (`reasoning_content`, rendue par le gabarit avec `preserve_thinking`), dans 12 000 jetons et dans la place que les tours laissent au budget d'historique ; la plus ancienne part la première, jamais un tour. | `app.js apiMessages`, `server.Message.reasoning`, `history.window`, `backends.prepare_turn` |
| `lean` | Prompt sobre : outils en une phrase sans prose par paramètre (les schémas complets valident toujours les appels), identité et environnement de code avant la ligne de date (préfixe stable d'un jour à l'autre), consigne de création libre sans la référence du kit. | `models.ModelTemplate.with_lean`, `codekit.context` |

Taille du prompt de la réponse d'un tour de code 35B Fast (« Crée un mini-jeu en three.js : un vaisseau qui évite des
astéroïdes, avec un score », Chouette, route raw), comptée par le `/tokenize` de llama-server le 10/12/2026
(`scripts/code_prompt_size.py`, `docs/measures/code-prompt-35b-fast-2026-12-10-*.json`) :

| | Total | Bloc d'outils | Système (persona, identité, code) | Message du tour |
|---|---|---|---|---|
| Aujourd'hui | 1 648 jetons (6 305 caractères) | 364 | 368 | 817 |
| `lean` | 1 011 jetons (3 818 caractères) | 209 | 368 | 335 |

Le prompt d'une création est donc court : la place de la fenêtre de 32 768 jetons va à la réflexion et à la page.

Effet sur la qualité, mesuré le 10/12/2026 sur 35B Fast (`scripts/code_arms_eval.py`, six demandes × 2 tirages et trois
conversations de trois tours, `docs/measures/unsloth-arms-2026-12-10.md`) : aucun bras n'est clairement pas pire que
le comportement d'aujourd'hui (pages qui passent tout : 8/12 sans bras, 6 à 7/12 avec ; `keepthink` : 7 pages sur 9
tours contre 9/9, prompt presque doublé). **Aucun bras n'est allumé par défaut.**

```sh
BIRD_CODE_ARMS=sampling BIRD_MODEL_EVAL=bird-35b-fast .venv/bin/python scripts/creative_eval.py --frame http://127.0.0.1:9251/   # un bras
BIRD_CODE_ARMS=lean .venv/bin/python scripts/code_prompt_size.py --tokenize "$LLAMA_SERVER_URL"     # sa taille
BIRD_CODE_ARMS=lean .venv/bin/python scripts/code_arms_eval.py --frame http://127.0.0.1:9391/ --label lean --out out/arms/single.jsonl --draws 2
```

## 7. Ajouter un modèle

Une entrée `ModelSpec` dans `REGISTRY` (libellé, nom servi, trois variables d'environnement, budgets, réflexion,
échantillonnage, ligne FR/EN, local ou non, énergie sourcée ou `None`, profil d'autonomie), sa lecture dans
`settings._model_endpoints` (automatique pour toute clé du registre), son système d'agent (`tool_loop`, `env_system`,
§ 3 bis), des tests dans `tests/test_models.py`, et des
cas d'évaluation. Aucun autre code ne teste le nom d'un modèle. Les textes produit ne disent jamais le matériel, le
modèle de base ni où le modèle tourne (`tests/test_models.py::test_product_words_never_name_hardware_base_model_or_hosting`).
