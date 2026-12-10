# Vérificateur d'appels d'outils, Bird 35B Fast : mesures du 10/12/2026

Outil : `scripts/toolcall_verify.py`. Jeu gelé : `evals/toolcall/set.jsonl`. Résultats bruts et réponses HTTP
d'origine : `toolcall-verify-35b-fast-2026-12-10.json`. Tests hors ligne : `tests/test_toolcall_verify.py`,
`tests/test_tool_schemas_typed.py`.

Inspiration : [MoonshotAI/K2-Vendor-Verifier](https://github.com/MoonshotAI/K2-Vendor-Verifier). On en reprend
seulement les idées, sans aucun code : le dépôt n'a pas de fichier de licence. Le principe est le même : une
build de service (nouveau GGUF, nouvelle version de llama.cpp, changement de route) n'est acceptée que si ses appels
d'outils valent ceux de la dernière build acceptée, mesurés sur un jeu gelé.

## Ce qui est mesuré

Les mêmes demandes passent sur les deux routes du modèle, avec les **vrais** schémas de `PRODUCT_TOOLS` : les
39 outils que l'agent propose sur un tour sans session. Les 7 outils liés à une session (rappel, mémoire, base de
connaissances, console, travaux de fichiers) sont retirés, comme le fait `agent._allowed`. Les deux routes passent
par le client de production (`CompletionsClient`), sans rien réimplémenter :

- **raw**, la route de production d'un tour texte (`auto` → raw) : Bird met en forme le prompt avec le gabarit du
  modèle (`render.prompt` + `models.tokenizer_for`), puis lit les appels avec `parse.parse_output` ;
- **chat** : `/v1/chat/completions` avec les outils (`chatroute.body` → `openai_messages`). llama.cpp les analyse,
  puis Bird relit sa réponse comme l'agent (`ChatDeltas` → `parse_output`). Les `tool_calls` natifs du serveur sont
  aussi notés tels quels (colonne « natif »).

Pour chaque route : précision, rappel et F1 du déclenchement, bon outil, exactitude de schéma **avant** (Draft 2020-12,
schémas du garde, aucune clé en trop) et **après** la réparation du garde (`guard.validate_args`), valeurs pièges
gardées telles qu'écrites, sorties mal formées (`parse.dangling_call`, arguments illisibles, réponse vide, erreur
HTTP, repli de route), répartition des `finish_reason`, secondes et jetons. Chaque fichier de résultat enregistre le
nom du modèle servi, le `system_fingerprint` et les réponses HTTP brutes (fixtures pour le futur rejeu de flux
enregistré, n° 14).

## Jeu gelé

40 demandes : 20 en français, 20 en anglais. 28 doivent appeler un outil (19 outils différents du catalogue :
météo, change, graphique, trajet, recette, identifiants, QR, courbe, DPE, calendrier, lieux, entreprise, fiche
d'entité, cours de bourse, recherche web, Python, qualité de l'air, carburants, diagramme) et 12 ne doivent pas en
appeler : politesse, culture générale, hors catalogue (chauffage, pizza). Valeurs pièges : SIRET 73282932000074,
SIREN 383474814, téléphone 0612345678, IBAN, codes postaux 59100 et 44000, « 3.10 », montants décimaux 1234,56 et
99.99, dates 2026-12-15 et 2027-04. Les 12 demandes du mini-banc précédent, adaptées, forment le sous-ensemble de
stabilité.

**sha256 du jeu : `6f8a34b6d5fd4c87880a32d15cc7d67273c7644a106ae1654aa585e42f2ef0dc`**

## Protocole

Endpoint 35B Fast (llama.cpp, `--parallel 1`, partagé), nom servi `bird-35b-fast`, `system_fingerprint`
**`b13151-f7c9e791e`**, commit Bird `dce5a44`. Strictement en série, une requête à la fois : 40 × 2 routes = 80
requêtes (une route après l'autre, pour que le long préfixe d'outils reste en cache), puis 2ᵉ passe sur les 12
demandes de stabilité × 2 routes = 24 requêtes. Réflexion coupée, température 0 (la porte veut un résultat
reproductible ; `--sampling product` existe pour l'échantillonnage de production), `max_tokens` 1024.

## Résultats (passe 1, 40 demandes)

| Mesure | raw (production) | chat |
| --- | --- | --- |
| VP / FP / FN / VN | 28 / 1 / 0 / 11 | 28 / 1 / 0 / 11 |
| Précision / rappel / **F1** | 0,966 / 1,000 / **0,982** | 0,966 / 1,000 / **0,982** |
| Bon outil (sur 28) | 28 | 28 |
| Exactitude de schéma **avant** réparation (29 appels) | 0,862 (25/29) | 0,862 relu par Bird ; **1,000 natif** |
| Exactitude de schéma **après** réparation | **1,000** | **1,000** |
| Valeurs pièges gardées | 15 / 15 | 15 / 15 |
| Sorties mal formées | **0** | **0** |
| `finish_reason` | stop × 40 | tool_calls × 29, stop × 11 |
| Secondes par requête (moyenne) | 1,91 | 1,70 |
| Jetons prompt / complétion (total) | 331 623 / 1 742 | 331 623 / 1 742 |

Ce qu'on lit :

- **Les deux routes décident à l'identique** : mêmes outils, mêmes arguments sur les 40 demandes. Le prompt compte
  le même nombre de jetons sur les deux routes, donc le gabarit de Bird et celui du serveur coïncident.
- **Le seul faux déclenchement** : « Quelle est la capitale de l'Australie ? » appelle `web_search` (`capitale
  Australie`) sur les deux routes. C'est une recherche de vérification, pas une erreur d'outil ; le jeu la compte
  quand même comme faux positif.
- **Les 4 échecs de schéma avant réparation ont une seule cause** : un identifiant tout en chiffres est lu comme un
  nombre (SIRET, SIREN, codes postaux 59100 et 44000). Le modèle écrit la valeur nue dans le format XML ; le
  `_value` de `parse_output` la décode en entier, puisque `json.dumps` la réécrit à l'identique. Le garde la remet en
  chaîne **sans perte** (15 / 15 pièges gardés). Sur la route chat, llama.cpp renvoie pourtant la bonne chaîne
  (`{"value":"73282932000074"}`, exactitude native 1,000). C'est la relecture de Bird (`call_text` puis
  `parse_output`) qui perd le type, puis le garde qui le répare. Sans effet aujourd'hui ; à corriger dans un autre
  lot si un outil devait un jour accepter `string | number`.
- Les pièges que le parseur protège déjà tiennent : « 0612345678 » (zéro en tête), « 3.10 », 1234,56 → 1234.56,
  99.99, IBAN et dates sont gardés à l'identique sur les deux routes.

## Stabilité (passe 2, 12 demandes)

| | raw | chat |
| --- | --- | --- |
| F1 passe 1 → passe 2 | 1,000 → 1,000 | 1,000 → 1,000 |
| Schéma avant / après, passe 1 et 2 | 0,875 / 1,000 (les deux) | 0,875 / 1,000 (les deux) |
| Mêmes outils / mêmes arguments (24 couples) | 1,00 / 1,00 | |

`--compare` passe 1 contre passe 2 : **PORTE OK**.

## Avant / après : référence du mini-banc

| | Mini-banc (n = 12, 12 outils proposés) | Ce banc (n = 40, 39 outils) |
| --- | --- | --- |
| F1 raw / chat | 1,00 / 1,00 | 0,982 / 0,982 |
| Schéma avant réparation, raw / chat | 0,875 / 1,00 (natif) | 0,862 / 1,000 natif (0,862 relu) |
| Schéma après réparation, raw / chat | 1,00 / 1,00 | 1,000 / 1,000 |
| Mal formées | 0 | 0 |

Sur le sous-ensemble des 12 demandes du mini-banc, on retrouve exactement ses chiffres (F1 1,00 ; 0,875 avant,
1,00 après). `--compare` mini → ce banc : F1 −0,018, sous le seuil de 0,05, donc **PORTE OK**.

## La porte

`scripts/toolcall_verify.py --compare ancien.json nouveau.json` affiche les écarts par route et **sort en code 1**
dans l'un de ces cas :

1. le F1 d'une route baisse de plus de **0,05** ;
2. l'exactitude de schéma **après réparation** de la route de production (`meta.production_route`, raw pour le
   35B Fast) passe sous **1,00** ;
3. une **sortie mal formée** apparaît, sur n'importe quelle route ;
4. les deux exécutions ne portent pas sur le même jeu gelé (sha256 différents).

Référence à battre pour toute nouvelle build : `toolcall-verify-35b-fast-2026-12-10.json` (build `b13151-f7c9e791e`).

## Vérifications

- `pytest -q tests/test_toolcall_verify.py tests/test_tool_schemas_typed.py` : 21 réussis. Toute propriété de tout
  outil de `PRODUCT_TOOLS` (46 outils, objets imbriqués, `items` et `additionalProperties` compris) déclare un
  `type` : 0 manquant. Le notateur donne des chiffres connus sur des sorties enregistrées, et la logique de la
  porte est testée.
- `--rescore` sur le fichier enregistré redonne les mêmes résumés hors ligne.
- `ruff check birds tests scripts` : propre. `trigger_bench.py` : identique avant / après (36 397 / 36 397).
- Aucun fichier existant modifié ; aucun réglage d'endpoint touché.

---

## EN

**Tool-call verifier, Bird 35B Fast (10/12/2026).** The idea comes from MoonshotAI/K2-Vendor-Verifier; no code was
copied, since that repository has no licence file. The same 40 frozen asks (20 FR / 20 EN; 28 should call one of
19 catalogue tools, 12 should call none; trap values: SIRET, SIREN, a phone number with a leading 0, IBAN,
postcodes, « 3.10 », decimal amounts, dates; set sha256 `6f8a34b6…f0dc`) go through both routes with Bird's real
`PRODUCT_TOOLS` schemas (39 offered). Both routes use the production client. Raw: Bird renders the prompt and
parses it with `parse_output`. Chat: llama.cpp parses the calls, and Bird reads them back as the agent does. The
server's native calls are scored too. Requests are strictly serial: 80, then a 24-request stability pass. Served
model `bird-35b-fast`, build `b13151-f7c9e791e`.

| | raw (production) | chat |
| --- | --- | --- |
| F1 (P / R) | 0.982 (0.966 / 1.0) | 0.982 (0.966 / 1.0) |
| Right tool | 28 / 28 | 28 / 28 |
| Schema accuracy before repair | 0.862 | 0.862 read back by Bird, 1.000 native |
| Schema accuracy after repair | 1.000 | 1.000 |
| Trap values kept | 15 / 15 | 15 / 15 |
| Malformed | 0 | 0 |
| finish_reason | stop × 40 | tool_calls × 29, stop × 11 |
| Mean seconds | 1.91 | 1.70 |

Both routes made identical decisions. The single false trigger is a `web_search` for « capitale de l'Australie ».
All 4 pre-repair schema failures share one cause: all-digit identifiers (SIRET, SIREN, postcodes) are decoded as
integers by `parse_output`. llama.cpp's native calls keep them as strings; Bird's chat read-back loses the type, and
the guard restores it without loss. The stability pass (12 asks) gives the same tools and the same arguments
24 / 24, with F1 1.00 on both routes. On that subset the earlier mini-bench numbers come back exactly (F1 1.00;
schema 0.875 before, 1.00 after).

Gate (`--compare old.json new.json`, exit code 1 on failure): fail if any route's F1 drops by more than 0.05, if
post-repair schema accuracy on the production route falls below 1.00, if any malformed output appears, or if the
set sha256 differs. Mini → this run: PASS (F1 −0.018). Pass 1 → pass 2: PASS. This file is the reference that new
GGUFs, llama.cpp builds, route changes and the Unsloth arms must pass.
