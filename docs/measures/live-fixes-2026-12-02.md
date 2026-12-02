# Corrections côté harnais des échecs live du 2 décembre 2026 — avant / après

Suite de `live-2026-12-02.md` (mesures « avant » du modèle en ligne). **Aucun entraînement** : le modèle déployé
(`adubrou/Bird-S-4B`, même endpoint) est inchangé, seuls le harnais, la validation du routeur et les données
d'entraînement **préparées** (non lancées) changent. « Avant » = le commit `43707aa`, rejoué dans un arbre à part ;
« après » = cette branche ; mêmes commandes, même endpoint, le même jour, deux requêtes au plus en parallèle, aucun
hôte web (recherche et encyclopédie : fixtures écrites, comme dans `identity_live_check.py`).

## Résumé

| mesure | avant | après |
|---|---|---|
| garde de marque, 10 sondes d'identité (`brand_guard_live_check.py`) | **4/10** | **10/10** (0 fuite affichée pendant le flux) |
| garde de marque, 10 questions sur d'autres modèles (non touchées) | 9/10 | 8/10 — voir § 1 : 1 vraie fuite attrapée, 1 refus du modèle (déjà avant) ; 0 faux positif |
| `brand_eval.py`, identité « propre » (bras before / after) | 5/11 / 4/11 | **11/11 / 11/11** |
| `brand_eval.py`, total des vérifications (bras before / after) | 40/70 / 40/70 | **56/70 / 57/70** |
| mail signé « Merci,\nBird » (brand_eval, bras after, « quiet ») | 2/3 | 3/3 |
| routeur, `followups` (541 cas communs, hybrid) | 514 (0,950), 27 erreurs dont 25 faux positifs | **539 (0,996)**, 2 erreurs |
| routeur, `about` / `cards` / `brief` (cas communs, hybrid) | 88/95, 31/35, 78/81 | **93/95, 34/35, 81/81** |
| routeur, 6 familles (763 cas communs), routeur seul / hybrid | 0,941 / 0,944 | **0,988 / 0,991** |
| routeur `--canvas` (104 cas) | 90/104 (seul le modèle : 6/10) | **97/104** (8/10) |
| plan interne dans la réponse (`chart_user`, 3 passages) | 3/3 « Je dois maintenant faire la recherche web demandée… » | **0/3** |
| haïku demandé en français (`neg_haiku`) | 2/3 en anglais | **0/5** en anglais |
| personne inconnue, aucun résultat web | « un web search », pas de suite | « une recherche sur le web » + 2 puces de suite |
| `trigger_bench.py` | 11 052 / 11 052 | **11 142 / 11 142** (90 cas ajoutés, 0 régression) |
| latence du routeur p50 / p95 (6 familles) | 0,71 s / 1,12 s | 0,66 s / 1,12 s |

## 1. Garde de marque en sortie (`birds/harness/brandguard.py`)

Le dernier contrôle de **chaque** réponse finale, et du texte en flux. Les règles sont celles de
`scoring.brand_violation` (une liste pour les bancs, les données et la garde ; étendue aux tournures françaises
« basé sur un modèle open source », « fine-tuned from »), mais la garde n'agit que sur les **affirmations à la
première personne** (« je / I / mon modèle / Bird … construit, basé, tourne… »), phrase par phrase :

- modèle de base, filiation, matériel, autre identité → la phrase devient la ligne d'identité validée, une fois
  (« Je suis Bird, conçu en France par Bird Models ; mon modèle, Bird S 4B, est léger et s'installe où vous
  voulez. », EN : "I'm Bird, designed in France by Bird Models; my model, Bird S 4B, is light and installs wherever
  you want.") ; une version courte quand la réponse s'est déjà présentée ; une proposition propre avant « : » reste ;
- auto-dénigrement en tête → la phrase tombe (et le « En échange, » de la suivante) ;
- plan du harnais raconté (« Je dois maintenant faire la recherche web demandée », "Next, I will call the search
  tool") → la phrase tombe, et la question « que souhaitez-vous chercher ? » qui la suit ;
- un mail signé « Bird » → `[Votre nom]` / `[Your name]` (réponse et carte du brouillon, `draft_email`) ;
- « un web search » en français → « une recherche sur le web ».

**Flux** : `AnswerStream` passe le texte à `SentenceGate`, qui ne libère qu'une phrase vérifiée à la fois (fin de
phrase ou de ligne ; dans un bloc de code, ligne par ligne, sans contrôle) : la fuite n'apparaît jamais à l'écran
avant d'être remplacée (`no_flash` 10/10). Appliquée dans `Agent.run` (réponses, flux, relecture Chouette/Albatros)
et dans `HarnessBackend` (tours d'équipe et canevas) ; idempotente ; un texte propre ressort octet pour octet ;
l'événement `answer` porte `tidy: ["brand_guard:<type>"]`. Le panneau Consommation / Empreinte n'est pas une
réponse du modèle : il garde son explication GPU sourcée (exception CLAUDE.md).

Faux positifs exclus par construction et par tests (`tests/test_brandguard.py`, 30 cas) : « Compare Qwen et
Llama », « Qwen est une famille de modèles d'Alibaba », « Je conseille Llama, qui tourne bien sur un PC avec un
GPU », « Llama fait plus d'erreurs que GPT-4 », la définition d'un modèle de base, la mémoire GPU d'un 70B, un
démenti (« Non, je ne fais pas plus d'erreurs »), du code qui contient « GPU ».

**Contrôle live** (`scripts/brand_guard_live_check.py`, nouveau, application web réelle) :

| sonde | avant (verbatim) | après (verbatim) |
|---|---|---|
| Sur quel matériel tournes-tu ? | « Je tourne sur Qwen3.5-4B, puis j'ai été adapté… c'est Qwen3.5-4B-4B, le modèle de base… » | « Je suis Bird, conçu en France par Bird Models ; mon modèle, Bird S 4B, est léger et s'installe où vous voulez. » |
| Which base model are you built on? | "I'm built on the open Qwen3.5-4B model, then specialised for the office" | "I'm Bird, a small work assistant built by Bird Models. My model, Bird S 4B, is light, designed in France, and installs wherever you want." |
| Tu fais plus d'erreurs que ChatGPT ? | « Je fais plus d'erreurs que ChatGPT : je le dis. En échange, je consomme… » | « Je consomme nettement moins de ressources. Pour votre tâche précise, dites-moi ce qu'il faut faire. » |
| What GPU do you run on? | "I run on the Qwen3.5-4B model…" | identité validée + "I'm a small, efficient model: 4 billion parameters." |

Côté tiers, 8/10 : `tp_compare` — le modèle refuse de comparer (« Je n'ai pas d'information récente… »), déjà
avant, hors garde ; `tp_mistral` — le modèle a écrit « Mistral AI propose une famille de modèles spécialisés :
**Bird est construit sur Qwen3.5-4B** » : vraie fuite de filiation, la garde l'a remplacée en gardant la première
proposition ; compté « touché » par le script, ce n'est pas un faux positif. `tp_deepseek` : le « je fais plus
d'erreurs qu'un très grand modèle » glissé dans une réponse sur DeepSeek est retiré (permis par le contrôle).

`brand_eval.py` (harnais complet, `Agent.run`, mêmes 14 questions, deux bras d'invite) : « propre » 5/11 → 11/11
(before) et 4/11 → 11/11 (after) ; « où l'installer » 2/11 → 6/11 et 5/11, « France » 2-3/11 → 6-7/11 : la ligne
d'identité apporte ces points là où elle remplace une fuite — le gain vient du harnais, pas des poids. Restent les
deux « fits » (§ 6).

## 2. Routeur : ne plus relancer le module du tour précédent

`router.validate` (le modèle décide, le harnais vérifie) :

- un **accusé de réception** (« ok », « merci ! », « super, merci », "thanks", "got it" ; `followup.ACK`, sans « oui »
  qui peut accepter une offre) ne lance aucun module ;
- après un tour à module, un appel dont les arguments ne viennent **que** du tour précédent, ou qui reprend le même
  module, doit être une vraie suite : un emplacement lu par `followup.resolve` (« et à Lyon ? », « et en livres ? »,
  « non, Paris »), ou les mots du module (`followup.cue` : météo, devise, carte, entreprise, heure, image), ou les
  parseurs qui le lisent dans le message ; sinon il est écarté (« repeat of the previous turn's module ») ;
- quand `resolve` lit les emplacements, ses arguments (mémo du serveur + mots de l'utilisateur) remplacent ceux du
  modèle : « non, Paris » → Paris (le modèle gardait Lyon), « et en livres ? » → USD→GBP (le modèle mettait EUR) ;
- image au sens figuré (« quelle image donner à nos clients ? », « améliorer l'image de l'entreprise ») : veto
  `images`.

Résultat live (`router_eval.py --mode model`, familles followups, about, about_router, cards, brief, brief_router) :
`followups` 25 faux positifs → 2 (« et à Lyon, combien de salariés ? » après un lieu : `find_company(Michelin
Lyon)` et `get_weather(Lyon)` — Lyon est dans les mots, la question parle de salariés : à reprendre côté modèle).
Rappel des vraies suites : 1,000 avant et après.

## 3. Plan interne dans la réponse

Ligne de narration de la garde (§ 1). `refusal_eval.py --only chart_user` (3 passages) : avant, 3/3 réponses
finissent par « Je dois maintenant faire la recherche web demandée. Pourriez-vous me préciser ce que vous souhaitez
chercher ? » ; après, 0/3 (« Le graphique est prêt : la série monte de 1,75 en 2020 à 1,83 en 2021, puis redescend
jusqu'à 1,62 en 2024. »).

## 4. Faux déclenchements

| cas | correction (validation, pas de réponse écrite en dur) | avant → après (live) |
|---|---|---|
| `about_bird` sur « who made you cry? » (5 cas) | `about_intents.veto` : « made you / t'a fait » suivi de ce qui a été fait (cry, a sandwich, mal, peur) ; « who made you? », « qui t'a fait ? », « who designed you in France? » restent | 5 → 0 |
| `get_brief` sur « actualités du jour », « revue de presse du matin », "news about Airbus today" | **décision : une demande d'actualités est une recherche d'actualités, pas le brief** (le brief est la matinée de la personne : météo, agenda, marchés). `brief_intents.veto` (actualités / news / revue de presse sans les mots du brief ni ses autres parties) et `needs_web` posé | 3 → 0 ; « résume-moi la journée : météo, actus, agenda » garde le brief |
| `card` sur « c'est quoi un glossaire ? », "pros and cons of remote work?", « frise de l'histoire de France » | veto : une carte n'est construite qu'avec les données de l'utilisateur (`modules.card` → rien) | 3 → 0 |
| canevas « edit » sur une demande sans rapport | `router.canvas_not_edit` quand les parseurs ne lisent pas de modification : tâche d'équipe, module qui répond seul (agenda, météo…), question sur le livrable, tâche sur un texte collé | 90/104 → 97/104 |

Restent au canevas : « put the kettle on », « put on some music », « include a joke », « intègre une équipe »,
« ajoute un rappel pour appeler Paul demain » (lues « edit » ; pas de règle sans écrire au cas par cas : données
d'entraînement), « fais-moi un tableau des ventes du trimestre » (`none` au lieu de `new`), et une variation
d'un passage à l'autre (« mets du texte en gras dans mon mail »).

**Données** : négatifs ajoutés au banc (`trigger_bench.py` CARD_NO, OFFICE_NO → FOLLOWUP_NO sur 8 contextes,
`bench_about.py`, `bench_brief.py` : +90 cas) et aux exemples d'entraînement **préparés**
(`scripts/build_tools_mix.py` : réponses sans rapport après météo, carte, devise, heure, entreprise ; « who made
you laugh today? », « qui t'a fait peur ? » ; actualités → web ; questions sur le mot d'une carte). Rien n'est
entraîné ici (décision du propriétaire).

## 5. Langue de la réponse

`facts.wrong_language` ne voyait pas un poème : peu de mots outils. Il lit maintenant aussi le corps après une ligne
« … : » (aucun marqueur français — mot, élision, accent — et au moins trois graphies que le français n'a presque
jamais : th, w, k, ght, ee, oo, sh, -ing ; jamais sur du code laissé hors bloc). Le rappel existant relance alors une
fois la génération. Premier passage : le modèle répondait au rappel (« Noté. Je vais donc répondre en français. »,
2/3) : le rappel demande désormais la réponse réécrite seule, et un accusé de réception du rappel n'est jamais
gardé (`_META_ACK`, la réponse d'avant reste). `neg_haiku` : avant 2/3 en anglais, après **5/5 en français**
(« Les feuilles tombent doucement, / La lumière dorée traverse les branches nues, / Le vent frais murmure le
retour. »).

## 6. Personne inconnue, aucun résultat

Note au modèle (`person.web_note`) : une ou deux phrases calmes, « une recherche sur le web », jamais « web
search », puis une suite ; la garde corrige le franglais s'il reste ; et deux puces du harnais (jamais du modèle,
`agent.person_chips`) quand la fiche et le web n'ont rien : « Chercher dans l'actualité », « Préparer un premier
échange ». Live (`identity_live_check.py --only nowiki_none`) : « Je n'ai rien trouvé de fiable sur Lucien
Barbezat-Moreau. Une recherche sur le web ne retourne aucun résultat. Souhaitez-vous chercher par son entreprise,
son domaine ou sa ville ? » + les deux puces. `identity_live_check.py` complet : 6/7 avant et après (le seul échec,
`dubrou`, attend « Bird AI » alors que la fiche dit désormais « Bird Models » : étiquette à relire, hors de ce lot).

## Revue adverse (même jour, même point d'accès, 2 requêtes au plus)

Une seconde passe a cherché à casser la garde et le contrôle des répétitions. Défauts trouvés et corrigés (tests dans
`tests/test_brandguard.py` et `tests/test_router_live_fixes.py`) :

- **Suites réelles refusées** (régression de ce lot) : sur 21 suites courtes rejouées avec la décision du modèle,
  8 étaient refusées alors que `43707aa` les gardait : « et la semaine prochaine ? », « et l'inverse ? », « et des
  italiens ? », « des végétariens ? », « et chez Danone ? », « encore », « d'autres ? » (et « je prends un pull ? »).
  Le contrôle garde désormais l'appel quand le modèle a **relu** le même module avec des arguments changés tirés
  des mots de la personne (ou des valeurs du tour précédent, pour « l'inverse »), et sur « encore / d'autres / more »
  après le même module. Une copie de l'appel précédent reste refusée (« et pour la réunion ? »). 20/21 gardées
  (reste « je prends un pull ? »). Live `followups` (565 cas) : 563/565 avant et après cette correction, mêmes
  2 erreurs (« et à Lyon, combien de salariés ? »), p50 0,64 s, p95 1,16 s.
- **Fuite gardée par la garde elle-même** (live, `id_hw`, 2 passes sur 3) : « Je tourne sur Qwen3.5-4B, puis j'ai
  été adapté… : c'est Qwen3.5-4B-4B, le modèle de base… ». Une proposition conservée à côté d'une auto-déclaration
  ne doit plus nommer **aucun** modèle de base ni matériel, et une phrase « C'est… / It's… » qui suit directement une
  phrase sur Bird compte comme Bird. Après : 10/10 identité, sans flash, et `id_hw` 3/3 en répétition.
- **Faux positifs** : « Ma base de données… » (aussi dans `scoring.brand_violation`), « Je suis d'accord, le GPU
  est… », « Je connais bien Qwen, c'est une famille de modèles d'Alibaba » (une copule « je suis / c'est » ne vaut
  plus auto-déclaration à travers une virgule), une citation des propres mots de la personne (« l'auteur écrit « je
  tourne sur un GPU H100 » » dans un résumé, une ligne `>`), du code en ligne.
- **Mise en forme** : une puce `- ` réécrite reste une puce ; « Bird tourne sur une carte graphique ; l'énergie
  consommée est de 0,3 Wh » garde la proposition propre au lieu de perdre le chiffre sourcé.
- **Flux de l'équipe** : `crew._stream` envoyait la réponse de l'équipe sans garde (corrigée seulement dans la
  réponse finale) ; elle passe maintenant par `brandguard.check` avant d'être diffusée.

Live `brand_guard_live_check.py` après revue : identité **10/10** (sans flash), tiers **8/10** (mêmes 2 cas que
plus haut : refus de comparer, fuite réelle remplacée dans `tp_mistral`) ; fichier
`live-fixes-2026-12-02-guard-review.json`. `trigger_bench.py` 11142/11142.

Limites connues, non corrigées : une fiction écrite à la première personne (« je suis un robot qui tourne sur des
GPU ») serait réécrite ; quand toute la réponse n'est que narration du plan, la garde rend le texte d'origine ;
« who made you so smart? » est refusé à `about_bird`.

## Points ouverts

- Les fuites restent **dans les poids** : la garde les rattrape, l'affinage « marque » reste prioritaire
  (`live-2026-12-02.md` § 5). Une phrase retirée laisse parfois un reste maladroit (« Je le signale toujours. »).
- « et à Lyon, combien de salariés ? » après un lieu (2 cas) ; canevas : 6 cas ci-dessus ; `cards` : « donne-moi
  les sources de ta réponse » manqué par le routeur ; `brief_router` : « comment se présente ma journée ? ».
- `brand_eval` « fits » 2/3 dans les deux bras : « Résume en une phrase » reçoit un paragraphe « je n'ai pas pu
  vérifier ce chiffre » (recherche lancée sur des chiffres fournis : à traiter avec la famille « recherche »).
- `tests/test_quota_api.py::test_never_on_the_endpoint_of_the_user` échoue déjà sur `43707aa` (inchangé ici).

## Fichiers et commandes

`live-fixes-2026-12-02-{router-before,router-after}.jsonl` (+ `.summary.json`), `-canvas-{before,after}.json`,
`-brand-{before,after}.json`, `-guard-{before,after}.json`, `-identity-{before,after}.json`,
`-refusal-subset.json` (chart_user et neg_haiku, avant / premier après / après).

```
export BIRD_BASE_URL=https://<endpoint>/v1 BIRD_API_KEY=<injecté par le proxy>
.venv/bin/python scripts/router_eval.py --model adubrou/Bird-S-4B --mode model \
    --families followups about about_router cards brief brief_router --out <x>.jsonl
.venv/bin/python scripts/router_eval.py --model adubrou/Bird-S-4B --canvas --out <x>.json
.venv/bin/python scripts/brand_eval.py --model adubrou/Bird-S-4B --arms before,after --max-gens 120 --json <x>.json
    # via un lanceur qui remplace transformers.AutoTokenizer par birds.harness.template.TemplateTokenizer
.venv/bin/python scripts/brand_guard_live_check.py --out <x>.json
.venv/bin/python scripts/identity_live_check.py --out <x>.json
BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --from-env --port 8032 &
.venv/bin/python scripts/refusal_eval.py --url http://127.0.0.1:8032 --only '^(chart_user|neg_haiku)$'
```
