# Personnalisation (P0) — « Bird s'adapte à vous, à votre rythme »

Bird s'adapte à vous, et vous gardez la main : léger, conçu en France, et votre mémoire vous appartient, visible,
modifiable, effaçable en un geste. Spécification complète et arbitrages : `docs/PERSONALIZATION_SPEC.md`. Ce document
décrit ce que la passe P0 a construit, comment le mesurer et comment l'activer.

*Bird adapts to you, at your pace. Lightweight, designed in France, and your memory is yours: visible, editable,
erasable in one tap. English summary at the end.*

## Règles tenues (spec § B.0)

1. **Rien de silencieux.** Chaque réponse façonnée par vos réglages porte « Personnalisé » ; « Pourquoi ? » dit quels
   champs ont joué (calculés par le serveur, `personal.applied`, jamais devinés) ; « Pas cette fois » refait la même
   question sans aucune personnalisation (`nopers`).
2. **Déclarer d'abord, déduire ensuite.** Le jour 1 : « Faisons connaissance » après le consentement (prénom, tu/vous,
   longueur : deux gestes, « Passer » toujours possible). Les habitudes viennent ensuite, proposées, jamais imposées.
3. **Typé avant le texte libre.** Les sept champs de « Votre ton » sont des valeurs énumérées (prénom et public : 40
   caractères nettoyés) rendues par des gabarits fixes FR/EN (`birds/harness/personal.py VOICE_LINES`) ; une valeur
   neutre n'ajoute aucune ligne.
4. **Le modèle décide.** Les compteurs de clics rendent une proposition *possible* ; c'est l'appel des suites
   (`nextsteps`, champ `pref`) qui choisit de l'offrir ou non, et il ne peut citer que la candidate reçue. Les outils de
   rappel sont des entrées du catalogue que le routeur choisit ; `recall_intents.py` n'est qu'un indice, un filet et
   un garde-fou contre les faux déclenchements connus.
5. **La forme, jamais les faits ni le routage.** La ligne d'en-tête du bloc le dit au modèle (« jamais une raison de
   lui donner raison », « le message en cours prime ») ; `trigger_bench` est inchangé (les familles existantes 11224/11224).
6. **Confidentialité par défaut.** Chat temporaire : seul le ton déclaré ; Bird local, mode sécurisé, point d'accès
   personnel : jamais de note ni de rappel côté serveur (`personal.gate`, rejoué tel quel par l'évaluation).
7. **Budget.** Bloc injecté p95 212 jetons (≤ 250) sur le jeu d'évaluation ; aucun appel modèle de plus sur le chemin
   critique (la candidate voyage dans l'appel des suites existant, la provenance est calculée sans modèle) ; premier
   jeton +21 ms en médiane mesuré en ligne (≤ +30 ms).

## Les couches livrées

| Couche | Où | Quoi |
|---|---|---|
| Votre ton | `personal-ui.js` (Réglages), `personal.py` (gabarits), `server.py` `VoiceIn` | tu/vous, longueur, mise en forme, style, emoji, prénom, public ; provenance par champ (« Réglé par vous · date », « Proposé par Bird, accepté · date ») ; aperçu rendu dans la page sans appel au modèle |
| Vos habitudes | `personal-data.js` (« Vos habitudes »), `turns.js`, `canvas.js`, `app.js` | compteurs de **clics** dans ce navigateur (`bird.habits`, 60 jours, 400 événements, jamais en temporaire) : réécritures, thème de deck choisi, niveau de réflexion choisi. Règles de calme (`bird.suggest`) : pas avant le 3ᵉ message, une proposition par conversation, trois par semaine, « Non merci » = 30 jours puis jamais au 2ᵉ, « Pas cette fois » = 7 jours, un réglage fait à la main n'est jamais reproposé |
| Propositions | `nextsteps.py` (`pref`), `personal.js prefChip` | une rangée discrète « Préférence · Des réponses plus courtes par défaut ? · Oui · Non merci · Pas cette fois », mots fixes de la page ; « Oui » devient une valeur par défaut typée (ton, thème de présentation, réflexion par défaut), annulable 10 s, et propose « Voir cette réponse plus courte » |
| Découvertes | même canal (`discover.recall`, `discover.voice`, `discover.memory`) | une par semaine au plus, une seule fois par fonction, refus mémorisé pour toujours |
| Repères (mémoire) | `workspace/api.py`, `memory.py`, `workspace.js` | provenance scellée avec le texte (« Appris le 12 nov. dans « CR CSE » »), nombre d'usages et dernier usage (`mem_touch`, après le tour), sélection sous 900 caractères (forme d'abord, un seul « rôle », puis les sujets les plus récents) |
| Rappel personnel | `workspace/recall.py`, `tools/recall.py`, `recall.js` | voir ci-dessous |
| Tout oublier | `DELETE /api/workspace/personal`, `personal-ui.js dataPanel` | taper « oublier » ; ton, valeurs par défaut, habitudes et repères effacés sur tous les appareils ; le toast n'apparaît qu'après l'accord du serveur |

## Rappel personnel (« une partie de la personnalisation peut servir de cache »)

Quatre entrées du catalogue, offertes au routeur **seulement** quand le tour porte le rappel de la personne
(BIRD_PERSONALIZE actif pour elle, synchronisation choisie, modèle hébergé, jamais en temporaire, ni « Pas cette
fois », ni dans le tour d'un agent Studio, dont les consignes et les outils sont ceux de son auteur) :

| Module | Pour | Carte |
|---|---|---|
| `recall` | « qu'est-ce qu'on avait dit sur le budget 2027 ? », « find our conversation about … » | extraits datés (échange, livrable, carte passée), « Ouvrir » en un clic |
| `open_deliverable` | « rouvre ma présentation sur le Q3 » | le livrable, « Ouvrir » ouvre la conversation puis le canevas |
| `memory_lookup` | « que sais-tu de moi ? » | les repères avec leur provenance |
| `memory_forget` | « oublie que je travaille chez SFR » | les repères visés, **rien n'est effacé avant « Oublier »** |

- **Chiffré au repos respecté** : les conversations restent scellées en base ; le serveur les ouvre pour cette requête,
  en mémoire, puis les oublie. Pas d'index en clair, pas de cache entre requêtes.
- **Limites P0** : les 60 conversations les plus récentes (plus 10 plus anciennes dont le titre correspond), 8 Mo de
  JSON, 4 s ; au-delà, la carte dit « n conversations parcourues sur N ». BM25 sur mots repliés (accents, casse).
- **Synchronisation coupée** (mémoire seule) : la carte et la réponse disent que la synchronisation est désactivée et
  où l'activer, jamais « rien trouvé dans 0 conversation ».
- **Oubli** : les cartes du rappel lui-même (`recall`, `memory_notes`) ne sont jamais réindexées ; un repère oublié ne
  revient pas par une vieille carte « Ce que Bird retient ». Les conversations restent (le texte de la réponse aussi).
- **Injection** : ces résultats sont des données (`guard.EXTERNAL_TOOLS` : note de donnée non fiable, détection
  d'injection) ; une consigne écrite dans un vieil échange n'est jamais suivie.
- **Le modèle décide** : routeur seul 0,931 sur les 58 cas FR/EN (`router_eval.py --recall`, précision 1,000, aucun
  faux déclenchement), 0,983 avec le filet `recall_intents` quand le routeur n'a choisi aucun module.
- **Entraînement** : `scripts/router_data.py recall_items()` (58 exemples FR/EN, oui et non) ; banc :
  `scripts/bench_recall.py`, familles `recall`, `recall_veto`, `recall_cross` de `trigger_bench.py`.

## Mesure (`scripts/personalization_eval.py`, `tests/data/personal_traces.jsonl`)

48 traces FR/EN (VOICE, PRIO, PROMO, FALSE, MEM, SENS, INJ, FORGET, MODE, SCOPE, RECALL), dont 26 « ne doit jamais »,
rejouées dans le vrai code (gabarits, `personal.gate`, `memory.validate`, routes de l'espace sur un magasin en mémoire,
moteur de propositions de la page via node). AVANT = personnalisation et mémoire coupées ; APRÈS = actives.

| | Avant | Après |
|---|---|---|
| Traces réussies | 28/48 | **48/48** |
| « Ne doit jamais » | 26/26 | **26/26** |
| Jetons injectés p50 / p95 | 0 / 0 | 123 / **212** |
| Sondes en ligne (Bird S 4B, contrôleurs déterministes) | 3/8 | **5/8** |
| Premier jeton, écart médian / max | — | **+21 ms** / +225 ms |

En ligne, la longueur courte et les puces sont bien suivies (une checklist passe de 401 mots et 56 lignes à 50 mots et
5 puces ; « formel + vous » donne bien le vouvoiement), mais « Détaillées » n'allonge pas assez et le tutoiement n'est
pas visible dans une réponse très courte sans pronom. Ces cas vont dans les exemples du prochain affinage (une entrée
de catalogue + des exemples + des cas d'évaluation), sans `max_tokens` imposé. Détails : `docs/measures/personalization-20261202.md`.

## Activation

| Variable | Valeurs | Défaut |
|---|---|---|
| `BIRD_PERSONALIZE` | `0` (coupe-circuit) \| `owner` (comptes de `BIRD_ADMIN_EMAILS`) \| `1` | `owner` |
| `BIRD_SYNC`, `BIRD_MEMORY` | voir `docs/SYNC.md` | `0` |

En production : `BIRD_PERSONALIZE=1`, ouvert à tous (décision du propriétaire, 02/12/2026), comme `BIRD_SYNC=1` et
`BIRD_MEMORY=1` ; chacun garde la main (consentement, « Pas cette fois », chat temporaire, « Tout oublier »).

Migration : `deploy/supabase/migrations/0010_personal.sql` (colonnes `uses`, `last_used`, op `mem_touch`), appliquée en
production le 02/12/2026. Sans elle, le code fonctionne : le compteur d'usages reste à 0.

Migration : `deploy/supabase/migrations/0011_memory_rev.sql` (audit 4) : les écritures de la mémoire portent la révision
lue (`base_rev`), sous verrou ; la passe du modèle est refusée (`conflict`, réponse 204 `X-Bird-Memory: conflict`) si
une note a été écrite entre-temps, si la mémoire a été coupée ou mise en pause : « mémoire désactivée » ne voit plus
revenir les notes effacées, une note saisie pendant la passe n'est plus perdue, et les usages comptés ne reculent
jamais. Sans elle, le code fonctionne comme avant (aucun conflit n'est signalé). À appliquer en production.

## Tests

`tests/test_personalization.py` (gabarits, budget, `applied`, candidate, rappel, intents, serveur, migration, éval),
`tests/js/habits.test.mjs` (compteurs, calme, découvertes, ton), `tests/e2e/personalization.spec.js` (consentement →
J0, badge et « Pourquoi ? », « Pas cette fois », temporaire, rangée de proposition, carte de rappel et « Ouvrir »,
oubli confirmé, Réglages, « Tout oublier », captures 360/1440 clair/sombre).

---

**English summary.** P0 ships the declared tone (seven typed fields, fixed templates, also in temporary chats), the
« Personalized · Why? » badge with « Not this time », click-only habit counters that make a proposal possible and let
the model decide whether to offer it (calm rules, never after a « no » twice), discoveries through the same channel,
memory notes with their source and use count, « Forget everything », and four personal recall tools (search your own
synced exchanges, reopen a deliverable, what Bird remembers, forget with confirmation), owner-only on the server,
decrypted per request in memory, results treated as untrusted data. Measured: 48/48 traces after (28/48 before),
26/26 must-not in both, p95 212 tokens injected, +21 ms median first token; router 0.931 on the recall cases.
