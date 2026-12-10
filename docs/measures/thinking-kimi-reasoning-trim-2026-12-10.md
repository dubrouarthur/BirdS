# La réflexion part en premier près de la fenêtre (10/12/2026)

Changements n° 1, 6 et 7 de l'étude « La réflexion chez Kimi Code / Kimi CLI » (idées seulement : aucun code ni texte
de Kimi CLI, Apache-2.0, ni de Kimi Code, MIT, n'est repris ; la source de l'idée est citée dans l'en-tête de
`agent.trim_reasoning`).

## Ce qui change

1. **Réflexion des étapes plus anciennes, avant toute autre coupe** (`birds/harness/agent.py`).
   - `trim_reasoning(messages, turn_at)` : dans le tour en cours, la `reasoning_content` des étapes d'outils autres
     que les **2 dernières** est réduite à ses 600 derniers caractères (marque `[…] `), la plus ancienne d'abord, puis
     vidée (une chaîne vide : « a raisonné », pas « n'a pas raisonné »). Les résultats d'outils et le texte de la
     personne ne sont jamais touchés à ce stade.
   - **Avant chaque génération** (`Agent._fit_window`) : invite estimée (caractères ÷ caractères par jeton mesurés par
     l'endpoint, 3 au départ, comme `llm.py`) contre la fenêtre (celle de l'engin : sondée par Bird local ou apprise
     d'un refus ; sinon `Config.context_tokens`, du profil du modèle : 8 192 pour Bird S 4B). Déclenchement à 85 % de
     la fenêtre, ou quand la place de sortie de l'étape (budget de réponse + de réflexion, au plus 35 % de la fenêtre)
     ne tient plus ; on coupe jusqu'à 70 % (marge : le préfixe en cache ne bouge qu'au franchissement, pas à chaque
     étape). Loin de la fenêtre, l'invite est identique à l'octet près. `Run.think_trimmed` compte les coupes.
   - **Après un refus** (`shrink_messages`) : même palier d'abord (tout le palier d'un coup), puis les résultats
     d'outils et les tours précédents comme avant.
   - Comme Kimi CLI (compactage avant l'appel, à 0,85 de la fenêtre ; la réflexion part en premier ; les 2 derniers
     messages restent entiers).
2. **Réseau** (`birds/harness/llm.py`) : une connexion coupée ou un 5xx avant tout texte affiché est redemandé **deux**
   fois au plus (avant : une), attente exponentielle avec jitter (1-1,5 s puis 2-3 s). Le **429 reste exclu, exprès** :
   sur un endpoint partagé à une requête à la fois (`--parallel 1`), un 429 dit que la carte est occupée ou limitée ;
   redemander tout de suite allonge sa file. `status()` le lit déjà « prêt » et le tour le dit calmement.
3. **`preserve_thinking` sans effet d'un tour à l'autre dans le chat**, documenté (`docs/MODELS.md`) et fixé par un
   test : `history.window` ne transmet que le texte des tours précédents.

## Mesures

Banc : `scripts/think_trim_bench.py`, 12 demandes fixes FR/EN, chacune 3 à 6 appels d'outils de connecteur en lecture
seule aux résultats fixes (CRM, commandes, stock, documents, agenda, notes ; 1 500-3 000 caractères), niveau
**Faucon**, passées par le vrai `Agent`. « Avant » = `dce5a44` (même script, autre arbre de travail). Données :
`docs/measures/thinking-kimi-reasoning-trim-2026-12-10.json`.

### Hors ligne : Bird S 4B tel que servi (gabarit vendu, 8 192 jetons, `max_tokens` 1 536)

Modèle scripté derrière un endpoint à la vLLM (`httpx.MockTransport`) : refuse invite + `max_tokens` > 8 192 avec le
message de vLLM, coupe la sortie à `max_tokens` (« length »), ~4 200 caractères de réflexion par étape (Faucon),
3,4 caractères par jeton. Un client neuf par tour (le premier refus apprend la fenêtre, comme au premier tour d'un
serveur).

| | avant | après |
|---|---|---|
| réponses finales utiles (le bon chiffre) | **5 / 12** | **12 / 12** |
| tours finis en erreur `context_full` (carte « ouvrez une nouvelle conversation ») | 7 / 12 | 0 / 12 |
| étapes d'outils faites / prévues | 15 / 49 | 49 / 49 |
| refus de contexte de l'endpoint | 29 | 12 (1 par tour : la fenêtre apprise) |
| `Run.shrunk` (coupe après refus) | 2 | 0 |
| `Run.think_trimmed` (coupes avant génération) | — | 57 |
| tours avec fermeture de réflexion (budget) | 5 | 8 |
| sorties coupées par « length » | 39 | 39 |
| générations | 94 | 112 |
| jetons d'invite par génération, moyenne / max | 4 794 / 8 099 | 4 468 / 7 591 |

Avant, la réflexion de chaque étape restait entière : dès la 3ᵉ-4ᵉ étape l'invite remplissait la fenêtre, le refus
venait, `shrink_messages` coupait des résultats d'outils et cela ne suffisait pas (la réflexion seule remplissait la
fenêtre) : 7 tours sur 12 finissaient sur une erreur. Après, les tours vont au bout. Les tours de 5-6 étapes restent
serrés (les 2 réflexions gardées + 6 résultats d'outils ≈ 7 000 jetons) : la réflexion de la dernière étape est alors
fermée par le budget (« length », puis réponse), d'où 8 tours avec fermeture au lieu de 5 (ils vont plus loin).
Latence hors ligne non significative (modèle scripté).

### En direct : Bird 35B Fast (`bird-35b-fast`, llama.cpp, son gabarit sur `/v1/completions`)

Fenêtre servie : 32 768 (`n_ctx`). Pour approcher la fenêtre, l'endpoint est servi à travers un transport qui imite
un llama.cpp lancé avec `-c 8192` puis `-c 6144` (invite comptée par `/tokenize` de l'endpoint, refusée au-delà avec
le message de llama.cpp, sortie arrêtée à la fenêtre ; le client connaît la fenêtre comme la sonde de Bird local).
Série, un tour à la fois.

| | 8 192 avant | 8 192 après | 6 144 avant | 6 144 après |
|---|---|---|---|---|
| réponses finales utiles | 10 / 12 | 11 / 12 | 10 / 12 | 10 / 12 |
| motifs d'arrêt | answer 12 | answer 12 | answer 12 | answer 12 |
| étapes faites / prévues | 43 / 49 | 43 / 49 | 44 / 49 | 45 / 49 |
| refus de contexte / `shrunk` | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| `think_trimmed` | — | 0 | — | 3 (2 tours) |
| générations | 56 | 57 | 60 | 58 |
| jetons d'invite par génération, moyenne / max | 2 650 / 4 888 | 2 716 / 4 810 | 2 677 / 4 903 | 2 814 / 4 902 |
| durée d'un tour, médiane / total | 7,3 s / 117 s | 9,1 s / 116 s | 8,6 s / 110 s | 9,4 s / 122 s |

Le 35B Fast réfléchit court (quelques centaines de caractères par étape) et groupe ses appels : ses tours plafonnent
vers 4 900 jetons. À sa fenêtre réelle (32 768) et même à 8 192, le contrôle ne se déclenche jamais : invites
identiques, écarts dus à l'échantillonnage (température 1,0 ; `docs3_fr` répond parfois sans lire, avant comme
après). À 6 144, 3 coupes dans 2 tours, sans perte. **Aucune régression en direct ; le gain est pour Bird S 4B
(8 192)** et pour tout modèle servi petit qui réfléchit long.

### Réseau (n° 7)

Non mesurable sur le banc (aucune coupure pendant les 48 tours en direct). Testé : 2 coupures puis réussite = 3
appels, attentes 1-1,5 s et 2-3 s ; 3 coupures = erreur après 2 attentes ; 429 = 1 seul appel, aucune attente.

## Tests

- `tests/test_reasoning_trim.py` (13) : palier oldest-first, 2 dernières étapes entières, résultats d'outils et texte
  de la personne intacts, tour précédent jamais touché ; `shrink_messages` coupe la réflexion avant les résultats
  d'outils ; rendu du gabarit 4B (fin gardée, bloc vide après retrait) ; tours Faucon de 3, 5 et 6 étapes sous
  8 192 (vLLM simulé) sans erreur ; invite identique à l'octet loin de la fenêtre ; fenêtre de l'engin prioritaire
  sur le profil ; réessais avec jitter, jamais sur 429 ; `preserve_thinking` sans effet entre tours.
- Banc des déclenchements : 36 397 / 36 397 après (l'arbre « avant », lancé en même temps que la suite complète, a
  donné 36 386 / 36 397 ; le routage n'est pas touché par ce changement).

## Après fusion avec `claude/hopeful-cray-drzc5i` (`ce6a3c6`)

- Hors ligne (4B, 8 192) : identique : 12 / 12 réponses utiles, 49 / 49 étapes, 0 erreur, 12 refus (1 par tour),
  `think_trimmed` 57, invite moyenne / max 4 473 / 7 591 jetons.
- En direct (35B Fast, fenêtre 6 144 simulée, 2 tours en série) : `mix4_fr` 4 / 4 étapes, réponse utile, 43,7 s ;
  `orders3_en` 6 / 6 étapes, réponse utile, 24,4 s ; 0 refus, 0 coupe (invite max 4 851).
- Banc des déclenchements : 38 565 / 38 565 (cas ajoutés par la fusion) ; ruff propre ; tests ciblés 826 réussis ;
  `node --test tests/js/*.test.mjs` 1 014 / 1 014.
