# La fiche dès le premier tour — 02/12/2026

Rapport du propriétaire (production, 02/12/2026, conversation en français) :

1. « cest quoi un maine coon » → aucun outil, réponse de mémoire avec un remplissage inventé (« Attention au piège :
   le Maine Coon n'est pas un animal sauvage… comme le chat de gouttière ou le chat de bureau »).
2. « Trouve des photos de Maine Coon sur internet. » → photos libres : bien, mais le texte redéfinit le sujet et ajoute
   « contrairement à ce que raconte une légende » (inventé).
3. « C'est quoi Maine Coon ? » → la fiche encyclopédique (Wikipédia / Wikidata, 0,3 s) : parfaite. Suites proposées :
   « Montre-moi des photos de Maine Coon » (déjà fait), « Actualités récentes sur Maine Coon », « Retrouve l'échange
   sur les chats » (l'échange affiché à l'écran).

## Causes

**A. Pas de fiche au tour 1.** Trois verrous empilés, aucun ne venait du modèle seul :

- Les parseurs (`opendata_intents._RX_WHAT`) n'acceptaient que « c'est quoi » avec apostrophe, et `_proper` refusait
  tout nom en minuscules ou précédé de « un / une ». « C'est quoi Maine Coon ? » passait, « cest quoi un maine coon »
  non.
- Le **veto** du routeur (`opendata_route.veto_reason`) supprimait la fiche **même quand le modèle la choisissait** :
  « un|une|a|an + premier mot du nom » dans le message → « not a proper name ». Mesuré ci-dessous : 14 des 30 questions
  « oui » perdaient la fiche décidée par le modèle (toutes les formes « un Maine Coon », « un axolotl », « what is a
  … »).
- Le catalogue décrivait la fiche comme « personne, organisation, ville ou lieu » : ni espèce ni race ; et aucun
  exemple d'entraînement ne montrait « c'est quoi un X » pour une entrée d'encyclopédie (les labels que le veto aurait
  refusés n'étaient jamais enseignés : `build_tools_mix.check`).

**B. Le remplissage inventé.** La catégorie « false_premise » du persona (`scripts/gen_persona.py`,
`birds/synth/specs.py` : 9 à 14 % des exemples persona) apprend à corriger poliment une prémisse fausse ; le réflexe
revenait sur des questions simples **sans prémisse**, avec une prémisse inventée à corriger (« n'est pas un animal
sauvage ») et du remplissage. Sous les photos, la note de Bird demandait « Décris brièvement {sujet} » : le modèle
réexpliquait le sujet de mémoire.

**C. Les suites.** Les puces de la fiche (`opendata.js` `entityAsks`) et celles du modèle (`nextsteps.validate`) ne
regardaient que le tour courant ; rien n'empêchait de reproposer ce qu'un tour précédent venait de faire, ni de
« retrouver » l'échange affiché.

## Corrections

- **Le modèle décide** : ligne du catalogue `lookup_entity` étendue (« espèce ou race … pas un terme à définir »),
  exemples (`cest quoi un maine coon` → `Maine Coon`), quatre exemples guidés du routeur (FR / EN, oui et non :
  « c'est quoi un KPI ? » → aucun module), 121 exemples d'entraînement (`build_tools_mix.entity_define` : races,
  espèces, monuments en minuscules / sans apostrophe / après « un » ; termes à définir et questions sur la conversation
  en négatifs), disjoints du jeu d'évaluation.
- **Le veto ne garde que les faux amis connus** : possessifs, démonstratifs, « le problème », « la suite », « ce
  bruit » (`opendata_intents.FALSE_FRIEND`), un acronyme seul après « un » (« un KPI », « un CDI »), un nom laissé en
  minuscules par le modèle. « Un Maine Coon » / « un axolotl » sont désormais le choix du modèle, plus un refus du
  harnais. Ancrage : un nom tapé en un mot (« mainecoon ») est reconnu.
- **Parseurs (indices et filet de secours)** : « cest / c koi / ckoi / qu est ce que / kesako / whats », le nom en
  tête (« Le Maine Coon, c'est quoi ? »), « un Maine Coon » quand l'utilisateur a lui-même mis les majuscules, "what
  is the Eiffel Tower" (un « the » suivi d'une majuscule).
- **Remplissage** : `turnchecks.drop_invented_caveats` retire un paragraphe « Attention au piège : … » ou une phrase
  « contrairement à ce que raconte une légende / à une idée reçue » **seulement** après une question ou une recherche
  simple qui n'affirme rien (`plain_lookup`) ; une croyance que l'utilisateur énonce ou interroge (« c'est vrai
  que… », « on dit que… », "is it true…") garde sa correction. Générateur persona : la prémisse doit être dans le
  message de l'utilisateur, et le réflexe est rejeté (`invented_caveat`). Note des photos : une ou deux phrases sur
  les photos, sans réexpliquer le sujet déjà traité ni légende, anecdote ou mise en garde de mémoire.
- **Suites** : `nextsteps.validate(earlier=…)` écarte une suite déjà faite dans la conversation (même acte — photos,
  actualités, fiche — sur le même sujet, ou la même demande) (`done`) et un rappel « Retrouve l'échange sur X » quand X
  est la conversation affichée (`on_screen`) ; le serveur passe les 12 dernières demandes. Côté page,
  `followups.chipItems(answer, played, earlier)` applique la même règle aux puces des fiches, en lisant les tours
  précédents (demandes, photos montrées, fiches affichées).

## Mesures (avant = f221175, après = cette branche ; hors ligne)

### Jeu fixe de 49 questions (`scripts/bench_entity_define.py`)

30 « oui » (14 variantes à majuscules que les parseurs doivent saisir, 16 races / espèces / monuments en minuscules ou
après « un / a ») et 19 « non » (« ton nom », « la suite », « ce bruit », « le problème », « un KPI », « un CDI », « un
glossaire », « une hypothèque », bavardage, calcul, EN).

| Chemin | Avant | Après |
| --- | --- | --- |
| Parseurs seuls (routeur éteint ou en échec) : fiche sur les « oui » | 3/30 | **15/30** |
| Parseurs seuls : rien sur les « non » | 19/19 | 19/19 |
| Routeur qui décide juste, à travers validation + ancrage + veto + fusion hybride : fiche sur les « oui » | 16/30 | **30/30** |
| Idem : rien sur les « non » | 19/19 | 19/19 |
| Garde-fou face à un modèle qui se tromperait sur chaque « non » : bloqués | 8/19 | **15/19** |

Avant, le garde-fou laissait passer « ton nom », « la suite », « ce bruit », « le problème », « what's your name? »,
"what's next?" (11) mais bloquait la bonne fiche « un Maine Coon ». Après, il laisse passer 4 cas, laissés au modèle
par principe (« un glossaire », « une hypothèque », « une frise chronologique » : mots courants que seuls des exemples
distinguent d'une race ou d'une espèce ; « salut, ça va ? » nommé « Va »). La mesure du **modèle réel** (Bird S 4B)
reste à faire quand l'endpoint est relancé : `router_eval.py --families entity_define entity_variants`.

### Banc des déclenchements (`scripts/trigger_bench.py`)

| | Avant | Après |
| --- | --- | --- |
| Total | 12 463 / 12 463 | **12 496 / 12 496** |
| `entity_variants` (nouvelle famille : 14 oui, 19 non) | — | 33/33 |

Aucune famille existante ne bouge (diff vide hors la nouvelle ligne).

### Évaluation du routeur, doublure scriptée (`router_eval.py --fake`)

Les 41 familles existantes : chiffres identiques ligne pour ligne (2 076 items). Nouvelles familles :
`entity_define` (35 items) routeur 0,914 / hybride 0,914 / parseurs 0,571 ; `entity_variants` (14) routeur 0,786
(erreurs volontaires de la doublure) / hybride 1,000 / parseurs 1,000. Total 2 125 items : routeur 0,961, hybride
0,989, parseurs 0,962.

### Suites et remplissage, rejoués sur les enregistrements (docs/measures)

- Garde des suites (`done`, `on_screen`) rejouée sur 60 tours enregistrés (followups-2026-11-28*, live-2026-12-02-*,
  conversation-pass-2026-12-02) : **0** des 128 puces gardées n'est retirée. Une première version comparait aussi par
  « quasi-jumeau » et retirait 6 bonnes puces (« Calcule la mensualité sur 15 ans » après « … sur 20 ans ») : retirée.
- `drop_invented_caveats` rejoué sur 328 paires demande / réponse enregistrées (dont 32 questions simples) : **0**
  réponse modifiée.
- Cas du rapport : tour 1 → le paragraphe « Attention au piège » disparaît ; tour 2 → la phrase « contrairement à ce
  que raconte une légende » disparaît ; tour 3 → « Montre-moi des photos de Maine Coon » (`done`) et « Retrouve
  l'échange sur les chats » (`on_screen`) écartés, « Actualités récentes sur Maine Coon » gardé
  (`tests/test_entity_define.py`, `tests/js/card-chips.test.mjs`).

## Reste à faire

- Mesure live du routeur et du texte (endpoint en pause) : `router_eval.py` sur `entity_define` / `entity_variants`,
  et la conversation du rapport rejouée de bout en bout, capture regardée.
- Réentraînement : les 121 exemples `entity_define` et le filtre `invented_caveat` du persona n'agissent qu'au
  prochain fine-tuning ; d'ici là, le catalogue, les exemples guidés et le veto assoupli portent la correction.
- Le rappel « Retrouve l'échange sur X » n'est gardé que si X n'est pas la conversation affichée ; vérifier qu'un
  échange correspondant existe vraiment dans une **autre** conversation demanderait une recherche dans le rappel
  personnel au moment des suites (non fait).

## Revue indépendante (02/12/2026)

Reproduction : sur f221175, « cest quoi un maine coon » n'a aucune fiche par les parseurs et le veto retire celle du
modèle ; sur la branche, la fiche passe (modèle) et le remplissage du rapport est retiré. Trois défauts trouvés et
corrigés :

1. **Les parseurs décidaient sur une majuscule d'habitude.** `_titled` (« un » + mots en majuscules) et le nom en tête
   (`_RX_WHAT_AFTER`) prenaient la majuscule du premier mot du message ou d'un Title Case pour un nom propre : « Bon,
   c'est quoi ? » → fiche « Bon », « Merci, c'est quoi ? » → « Merci », « C'est Quoi Un Chat ? » → « Chat », « c'est
   quoi un Kpi / une Hypothèque ? », "what is a Business Plan?" → fiche. En mode hybride, une fiche des parseurs est
   ajoutée même quand le modèle n'en veut pas (`router.merge`) : c'était la regex qui décidait. `_titled` est retiré
   (après « un / a », c'est toujours le modèle) ; le nom en tête n'est pris que si sa forme le dit (article devant,
   acronyme, majuscule après le premier mot) ; "what is the Matter / the deal / the catch" rejoint les faux amis.
   « c'est quoi un Maine Coon ? » et "what is a Maine Coon?" passent dans les cas du routeur.
2. **Exemples du prompt = cas d'évaluation.** L'exemple du catalogue et l'exemple guidé « cest quoi un maine coon »,
   "whats an axolotl", « c'est quoi un KPI ? », "what is a KPI?" et l'exemple « c'est quoi Airbus ? » (contre « c'est
   quoi airbus ») étaient mot pour mot dans le jeu d'évaluation : une mesure live aurait mesuré le prompt. Exemples
   remplacés (« cest quoi un shiba inu », "whats a quokka", « un ETP », "an SLA"), cas « airbus » remplacé par
   « michelin », et un test garde les exemples hors du jeu.
3. **Rappel « on_screen » lu dans les mots seuls.** « Retrouve des photos de chats » étiqueté `images` dans une
   conversation sur les chiens était écarté comme rappel de l'échange affiché (« retrouve » + « chats »). L'étiquette
   du modèle décide désormais ; les mots ne comptent que pour une suite sans module.

Jeu fixe élargi à 60 questions (30 oui, 30 non : + 11 faux amis de majuscules) :

| Chemin | f221175 | c500696 (constructeur) | revue |
| --- | --- | --- | --- |
| Parseurs seuls : fiche sur les « oui » | 3/30 | 15/30 | 12/30 (les 2 « un Maine Coon » majuscules laissés au modèle) |
| Parseurs seuls : rien sur les « non » | 30/30 | **20/30** | 30/30 |
| Routeur qui décide juste, à travers le harnais : fiche sur les « oui » | 16/30 | 30/30 | 30/30 |
| Idem : rien sur les « non » | 30/30 | **20/30** | 30/30 |
| Garde-fou face à un modèle faux sur chaque « non » | 17/30 | 16/30 | 20/30 |

Banc des déclenchements : 12 496/12 496 → **12 505/12 505** (`entity_variants` 42/42 : 12 oui, 30 non ; aucune autre
famille ne bouge). `router_eval --fake` (doublure scriptée, sans valeur de modèle) : `entity_define` 48 items 0,938,
`entity_variants` 12 items hybride 1,000.
