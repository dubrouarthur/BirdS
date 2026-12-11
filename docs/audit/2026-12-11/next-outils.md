# Outils et usage par le modèle : écarts restants (11/12/2026, soir)

Étude en lecture seule, sans appel au modèle. Références : `agents-compare.md`, `qwen-v1-preview.md` (§ 3 à 5),
`parcours-reels.txt`, `docs/measures/code-path-2026-12-11.md`, `documents-2026-12-11.md`, `work-loop-qwen-2026-12-11.md`.
Les chiffres « hors ligne » viennent de scripts lancés ce soir sur le code courant (schémas réels, sans modèle).
Non repris : le lot en cours (bloc-notes, vérifications des jeux, Excel, panneau, image) et ce qui est fait (lecture
avant écriture, recherche regex + glob, tête + queue et lectures en parallèle dans la boucle de travail, `append`).
Mesures hors ligne de ce soir :
- Boucle de travail : 14 outils, **12 001 caractères** par génération, dont `check_page` **4 440** (37 %).
- Chat agent : 48 outils produit = 36 410 caractères ; avec le chargement différé, 18 montrés + outils propres =
  **23 859**, dont `search_tools` 2 749 et `edit_office_file` 3 126.
- `search_tools`, 30 requêtes en français (une par outil différé) : **20/30** trouvent l'outil, 6 ne renvoient rien.
- Formes d'arguments de Claude Code, qwen-code et Kimi passées à `extras.validate` sur les outils de la boucle de
  travail : **9/9 refusées**.

| # | Écart | Taille | Effet pour la personne |
| --- | --- | --- | --- |
| 1 | Boucle de travail : formes d'arguments des autres agents refusées | S | étapes perdues, vérification abandonnée |
| 2 | Outils propres du chat : ni réparation d'arguments, ni exemple dans l'erreur | S | `write_file` d'un JSON refusé |
| 3 | Chat : `read_file` / `read_page` coupés en tête, sans suite lisible | S–M | réponse sur le début du document |
| 4 | Chat : sorties du terminal gardées par la fin, sans le dire | S | en-tête ou première erreur perdus |
| 5 | `search_tools` : 20/30 en français | S | outil existant non trouvé |
| 6 | `write_file` ne renvoie pas vers `create_in_canvas` | S | site livré en téléchargement |
| 7 | `edit_file` du chat : une substitution exacte, sans cascade | S | réécritures entières |
| 8 | Refus d'appel non comptés par outil et par argument | S | corrections au cas par cas |
| 9 | `check_page` : 4 440 caractères à chaque génération | S | fenêtre de 32 768 jetons entamée |
| 10 | Chat : appels d'une génération lancés un par un | M | recherches plus lentes |
| 11 | Pas de question à la personne en cours de travail | M | choix devinés |
| 12 | Fichier de conventions (AGENTS.md) non lu | S–M | style du dépôt importé non suivi |
| 13 | Commande qui dépasse son délai : perdue | M | suite de tests longue = « échec » |
| 14 | Ni documentation web ni exploration déléguée dans la boucle de travail | M–L | jeu 3D écrit de mémoire |

## 1. Formes d'arguments refusées dans la boucle de travail (S)
- **Les meilleurs** : qwen-code coerce avant de valider (`utils/schemaValidator.ts`). Bird le fait côté chat pour
  `todo_write` (`agentfirst.py:59-71` : « 2 appels sur 3 refusés » le 10/12) et `read_file` (`repair.py:278`).
- **Bird** : rien pour les outils `project_*` (`codegit_tools.py:1349-1380`, `extras.py:182-199`). Refusés hors
  ligne : `todo_write` avec `completed`, `cancelled`, `{content, activeForm}` ; `project_edit {path, old, new}` et
  `{old_string, new_string}` ; `project_read {file_path}` et `{offset, limit}` ; `project_write {file_path}` ;
  `project_search {pattern}`. `work.py:750-757` (`KNOWN_AS`) traduit les noms d'outils, pas leurs arguments.
- **Changement** : table d'alias par outil dans `coerce.py` (comme `_FLAT_ALIASES`) : `file_path → path`, `pattern →
  text`, `offset/limit → from_line/to_line`, `old/new` ou `old_string/new_string` à plat → `edits[0]` ; `run_todo`
  reprend `agentfirst.normalize_todos` ; statut `cancelled` accepté. Réparations notées dans `step.repairs`.
- **Mesure** : 9 formes en test (0 → 9) ; étapes `rejected` par tour des sept parcours. **Risque** : faible.

## 2. Outils propres du chat sans réparation ni exemple (S)
- **Les meilleurs** : qwen, « tool errors as data » (argument nommé, appel valide à copier). Bird l'a dans la boucle
  de travail (`work.py:778-790`) et pour les outils produit (`guard.py:620-638`).
- **Bird** : `agentfirst.call` (`agentfirst.py:473-486`) valide les arguments bruts : pas de `coerce_args`, « invalid
  arguments… Correct the call. » sans exemple, « unknown tool » sans proposition. Touche `write_file`, `edit_file`,
  `create_in_canvas`, `calculate`, `edit_office_file`, `run_office_script`, `edit_workbook`. Vérifié : `write_file
  {name: "package.json", content: {…}}` sort inchangé de `repair.repair_args`, puis est refusé (« not of type
  'string' ») : le défaut déjà mesuré dans la boucle de travail (4 refus le 10/12, `coerce.py:103-107` ; 3 refus de
  `project_run` puis abandon le 11/12).
- **Changement** : `coerce.coerce_args` avant la validation, `guard.explain` + un exemple par outil,
  `work.nearest_tools` pour un nom inconnu. **Mesure** : tests ; étapes `rejected` du banc agent-first. **Risque** : faible.

## 3. Lecture par pages dans le chat (S–M)
- **Les meilleurs** : Kimi Code `Read` (arguments exacts de la page suivante), Claude Code (`offset/limit`, avis de
  vue partielle), qwen (au-delà de 50 000 caractères : fichier + aperçu). Bird l'a pour le code (`project_read`).
- **Bird** : `guard.truncate` coupe en tête, « [truncated] » (`guard.py:601-602`, `agent.py:4357`, plafond 24 000
  `models.py:101`). `read_file` n'expose que `path` ; `pages` est lu (`tools/files.py:409`) mais absent du schéma,
  donc retiré comme argument inconnu (`guard.py:665-673`) ; seul un fichier Office a `start` (`agentfirst.py:797-804`).
  `read_page` rend les passages proches de la recherche (`tools/web.py:1274-1280`), sans accès au reste.
- **Effet** : PDF de 40 pages, long CSV : réponse sur les 24 000 premiers caractères, impossible d'aller plus loin.
- **Changement** : `pages` et `start` exposés par `agentfirst.adapt` ; `read_page {find}` (même page, autre
  question) ; la coupe dit « A–B sur N ; suite : read_file {path, start: B} ». **Mesure** : cas « la réponse est
  page 30 » (PDF, CSV) avant / après. **Risque** : budget de lecture du tour (`max_context_chars`) atteint plus vite.

## 4. Sorties du terminal du chat (S)
- **Les meilleurs** : Claude Code (échec : tête + queue, environ 10 000 caractères), Kimi (4 096 + 1 024 et le fichier).
- **Bird** : `tools/actions.py:545-550` et `:818` gardent la fin (`[-n_out:]`) sans mention ; la boucle de travail a
  `head_tail` (`codegit_tools.py:602`).
- **Effet** : `head`, `ls -la`, un tableau imprimé perdent leur début ; une longue trace perd sa première erreur.
- **Changement** : `head_tail` partagé, mention des caractères retirés. **Mesure** : test à 200 000 caractères. **Risque** : nul.

## 5. `search_tools` (S)
- **Les meilleurs** : qwen v1 (catalogue court + recherche), Claude Code (mots-clés ou noms exacts).
- **Bird** : `agentfirst.py:694-721` compte des sous-chaînes sur des descriptions en anglais. Manqués : `find_places`
  (« restaurants près de moi carte », l'exemple de sa propre description), `route_travel`, `make_diagram`,
  `get_quote`, `find_tenders`, `find_papers`, `work_calendar`, `plot_function`, `edit_chart`, `connect_mcp`.
- **Changement** : mots-clés fr / en par module dans `catalog.py`, accents repliés, mots entiers ; index réduit
  (2 411 caractères aujourd'hui). **Mesure** : les 30 requêtes en test (20 → 30) ; générations par tour. **Risque** : faible.

## 6 à 9
- **6. `write_file` (S)** : `agentfirst.py:219-221` ne cite que `make_*`. Mesuré le 11/12 (« site depuis un
  document », avant) : carte de téléchargement, rien à l'écran ; filet posé (`canvas_web._adopt`), description
  inchangée (`code-path-2026-12-11.md`, cause 3). Ajouter « une page, un site, une application : create_in_canvas ».
  Mesure : ce parcours 5 fois, part de `create_in_canvas`.
- **7. `edit_file` (S)** : `agentfirst.py:672-680`, `text.count(old)`, un remplacement, erreur sans lignes proches,
  alors que `birds/canvas/exactedit.py` (cascade, tout ou rien) dépasse qwen, Kimi et Claude. L'appeler, accepter
  `edits[]`. Mesure : `edit_file` refusés suivis d'un `write_file` entier (`docs-sessions`).
- **8. Compter les refus (S)** : qwen v1 `tool-parameter-diagnostics.ts` (sous-type, chemin, type attendu / reçu).
  Bird : `rejected` + texte libre ; aucun des trois JSON du 11/12 ne donne les refus par outil. Écrire
  `step.info["reject"] = {subtype, param, expected, got}` (`extras.call`, `agentfirst.call`, `guard.validate_args`) et
  la table dans les bancs ; elle choisit aussi les exemples d'entraînement.
- **9. `check_page` (S, A/B obligatoire)** : qwen v1 a une variante courte par description. Bird : `CHECK_DESC +
  acceptance.HOW` = 3 222 caractères (`canvas_work.py:411-415`, `:570`) sur 19 à 32 générations par tour (91 000 à
  220 000 jetons lus le soir). Garder la grammaire des étapes ; rendre la doctrine (jeux, modification) avec
  `NO_CHECKS` et `ON_FAILED`. Après le lot « vérifications des jeux ». Mesure : jetons lus ; snake 5/5 et todo 4/4
  doivent tenir. Risque réel : ce texte a fait passer snake de 3/5 à 5/5.

## 10 à 14
- **10. Parallèle dans le chat (M)** : Kimi « Make independent tool calls in parallel », qwen `partitionToolCalls`.
  Bird : `agent.py:4291-4330`, un `self._call` après l'autre (`work.py:1235-1255` groupe déjà ses lectures).
  Grouper `web_search`, `read_page`, données ouvertes, 4 au plus, résultats dans l'ordre. Mesure : secondes par étape
  des tours de recherche. Risque : `ctx` partagé (sources, `step_info`).
- **11. `ask_user` dans la boucle (M)** : Kimi `AskUserQuestion`, qwen v1 `AskUserDialog`. Bird ne questionne
  qu'avant la boucle (`clarify.py:1-9`, `agent.py:2951`) ; vu le soir : catégories de la todo figées sans demander.
  Outil qui réutilise `clarify` et sa carte, une fois par tour. Mesure : `scripts/bench_clarify.py`. Risque : sur-questionnement.
- **12. Conventions (S–M)** : Kimi / Claude lisent AGENTS.md comme donnée ; Bird, rien (`work.py`,
  `canvas_work.py`). Premier message, enveloppe « donnée externe ». Mesure : test d'injection + cas de style.
- **13. Délai dépassé (M)** : Claude Code passe la commande en arrière-plan ; Bird la compte en échec
  (`codegit_tools.py:1024`). Rendre un identifiant `b…` (runner v8). Mesure : `tests/test_work_background.py`.
- **14. Documentation et exploration (M–L)** : les trois références ont recherche et lecture web dans la boucle de
  code, et un sous-agent d'exploration ; `_tools` (`canvas_work.py:236-259`) n'en offre aucun. `web_search` /
  `read_page` en lecture seule ; exploration en « fork » seulement (emplacement unique, qwen § 5). Risque : un
  contenu lu marque le tour et ramène les cartes d'autorisation.

À garder : `exactedit`, `check_page` et la porte de fin, un commit par écriture, `project_output` par pages, les
descriptions `project_*` (7 561 caractères pour 13 outils, déjà courtes).
