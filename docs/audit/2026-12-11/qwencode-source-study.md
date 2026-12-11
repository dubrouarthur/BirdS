# Qwen Code, lu dans son code : comment il se sert d'une machine, et ce que Bird en reprend pour l'Atelier

*Étude du 11/12/2026, lecture seule. Demande du propriétaire, mot pour mot : « bah il faut comme le fait qwen code !
reprend qwen code ! ». Objet : que l'agent de code de Bird utilise sa machine (l'Atelier : une machine virtuelle
Railway par compte + projet, Bird Runner dedans, sortie réseau limitée aux registres de paquets ; `docs/ATELIER.md`,
`docs/ENVIRONMENTS-POLICY.md`) **exactement comme Qwen Code utilise la sienne**. Études précédentes reprises sans les
répéter : `qwen-v1-preview.md` (branche 1.0), `agents-compare.md`, `next-boucle.md`, `next-outils.md`,
`env-agent-environment.md`.*

## 0. Source, version, licence, méthode

- **Paquet étudié** : `@qwen-code/qwen-code` **0.29.9** (dernière version publiée sur npm ce jour, `npm view … version`),
  obtenu par `npm pack --ignore-scripts` dans un dossier neuf (`<scratch>/qwencode-src/`), archive
  `qwen-code-qwen-code-0.29.9.tgz` (sha256 `4b861be1407164ee…`, 1 558 fichiers, 136 Mo dépaquetés). **Aucun script du
  paquet n'a été lancé** ; il a été lu comme une donnée, avec `grep` et un petit extracteur Python lancé en `-I` hors
  du dossier du paquet.
- **Forme** : le paquet npm est un **bundle esbuild** (`cli.js` + 887 fichiers `chunks/*.js`), non minifié : noms de
  classes, de fonctions, de constantes et textes des prompts sont intacts, mais les chemins des sources TypeScript
  ne sont plus là. Les références ci-dessous sont donc **`fichier du paquet` + symbole** (exemple :
  `package/chunks/chunk-C64ROE7T.js`, `ShellTool`). Le dépôt GitHub (`gh api repos/QwenLM/qwen-code/tarball/v0.29.9`)
  n'était pas accessible depuis cette session (403 : dépôt non rattaché) ; l'étude `qwen-v1-preview.md` cite un clone
  de la même version (`ref/qwen-code` @ `95cc58ec`, v0.29.9) où les chemins d'origine se retrouvent
  (`packages/core/src/tools/shell.ts`, `…/tools/edit.ts`, etc.).
- **Licence** : Apache-2.0 (`package/LICENSE`, 170 lignes ; en-têtes « Copyright 2025 Google LLC » et « Copyright
  2025/2026 Qwen Team », `SPDX-License-Identifier: Apache-2.0`). Les citations ci-dessous sont des extraits courts
  pour étude. **Si Bird reprend du texte de prompt ou une logique quasi identique, garder la mention :
  « d'après Qwen Code (Qwen Team, Alibaba Group ; dérivé de Gemini CLI, Google LLC), Apache-2.0 » dans le fichier
  concerné et dans `NOTICE`/les crédits.**
- **Attention, 0.29.9 n'est plus le Qwen Code des tutoriels** : l'outil `task` est devenu `agent`, `replace` /
  `expected_replacements` sont devenus `edit` / `replace_all`, `read_many_files` n'existe plus, `save_memory` a
  été rejoint par `manage_memory` / `search_memory`, un outil `monitor` et `task_stop` gèrent les tâches de fond. La
  liste complète des 70 noms d'outils est dans `package/chunks/chunk-SBZFGYYS.js` (`ToolNames={EXEC:"exec",
  EDIT:"edit",WRITE_FILE:"write_file",READ_FILE:"read_file",…,SHELL:"run_shell_command",TODO_WRITE:"todo_write",
  MEMORY:"save_memory",…,AGENT:"agent",…,LS:"list_directory",…,TASK_STOP:"task_stop",…,MONITOR:"monitor",…}`).

## 1. Le point d'architecture qui répond à la demande : les outils s'exécutent *dans* l'environnement

Qwen Code a une abstraction **`ExecutionEnvironment`** : quand elle est active, **ce ne sont pas seulement les
commandes, ce sont les appels d'outils entiers** (lire, écrire, modifier, chercher, lister, shell) qui partent dans
la machine distante. Trois implémentations dans le paquet :

| Environnement | Fichier | Ce qui part dans la machine |
|---|---|---|
| `LocalExecutionEnvironment` | `chunks/chunk-UA67H3RO.js` | rien (machine locale) |
| `ContainerExecutionEnvironment` | `chunks/container-execution-environment-FQPWHISJ.js` | l'invocation complète de chaque outil, par un « worker » Node dans le conteneur (`/opt/qwen-executor/execution-worker.js`) |
| `SshExecutionEnvironment` | `chunks/chunk-C64ROE7T.js` | `SSH_EXECUTION_TOOL_NAMES=new Set([READ_FILE, WRITE_FILE, EDIT, GLOB, GREP, LS, SHELL])` |

Le protocole est le même pour les trois : `prepare(request)` → `permission(id)` → `confirmation(id)` →
`confirm(id, outcome, payload)` → `execute(id, signal, update)` → `release(id)`. Le modèle ne voit **aucune
différence de schéma d'outil** : `read_file`, `edit`, `run_shell_command` gardent leurs paramètres ; seuls les
chemins sont ramenés dans l'espace de travail distant (`SshExecutionEnvironment.remotePath` : « Path is outside the
SSH workspace. » si on en sort).

Le conteneur, lui, est construit ainsi (`workerContainerArguments`) : `--cap-drop ALL`, `--security-opt
no-new-privileges`, l'espace de travail monté au même chemin, `.git` masqué en lecture seule (`--volume
${gitMask}:${workspace}/.git:ro`), un `$HOME` en tmpfs, et **`--network none` sauf pour une installation de
paquets** :

```js
function isPackageInstallation(command){ if(/[\n\r$`]/.test(command)) return false; …
  return program==="npm"&&(action==="install"||action==="ci")||program==="pnpm"&&action==="install"
       ||program==="yarn"&&action==="install" }
…
if(request.toolName===ToolNames.SHELL && isPackageInstallation(request.params["command"])){
  if(request.params["is_background"]) throw new Error("Network-enabled package installations must run in the foreground.");
  worker=new ContainerWorker(this.options); … await worker.start(…, /*network*/ true, signal) }
```

Le contexte d'environnement envoyé au modèle change aussi : au lieu de l'OS, du shell et de l'arborescence locale,
`getDirectoryContextString` (`chunks/chunk-UPUO554T.js`) écrit **« Project files and commands use an isolated
execution environment. Use workspace tools to inspect its working directory and operating system. »**

**Conséquence pour Bird** : « faire comme Qwen Code » ne veut pas dire ajouter un outil `project_run` de plus. Cela
veut dire que **l'espace de travail du modèle est le disque de l'Atelier**, et que `read_file`, `write_file`, `edit`,
`glob`, `grep_search`, `list_directory`, `run_shell_command` (premier plan et fond), `task_stop` s'y exécutent, avec
les mêmes schémas que Qwen Code. Aujourd'hui `project_run` envoie à chaque appel un `.zip` du dépôt stocké côté
serveur et le décompresse (`birds/web/codegit_tools.py`, `run_command` et `SYNC`) : c'est l'inverse du modèle Qwen
(la machine est une copie jetable, la vérité est ailleurs). Proposition détaillée au § 6.

## 2. Les outils, un par un

### 2.1 `run_shell_command` — `chunks/chunk-C64ROE7T.js`, `ShellTool` / `ShellToolInvocation` / `getShellToolDescription`

**Schéma exact** :

| Paramètre | Type | Description (citée) |
|---|---|---|
| `command` (requis) | string | « Exact bash command to execute as `bash -c <command>` » |
| `is_background` | boolean | « Optional: Whether to run the command in background. If not specified, defaults to false (foreground execution). Explicitly set to true for long-running processes like development servers, watchers, or daemons that should continue running without blocking further commands. » |
| `timeout` | integer, `minimum:1`, `maximum:6e5` | « Optional timeout in milliseconds (max 600000) » |
| `description` | string | « Brief description of the command for the user. Be specific and concise. Ideally a single sentence. Can be up to 3 sentences for clarity. No line breaks. » |
| `directory` | string | « (OPTIONAL) The absolute path of the directory to run the command in. If not provided, the project root directory is used. Must already exist. A directory outside the workspace requires approval. » |

**Description de l'outil (extraits)** :

> « IMPORTANT: This tool is for terminal operations like git, npm, docker, etc. DO NOT use it for file operations
> (reading, writing, editing, searching, finding files) - use the specialized tools for this instead. »
>
> « You can specify an optional timeout in milliseconds (up to 600000ms / 10 minutes). If not specified, commands
> will timeout after 120000ms (2 minutes). For longer commands, use `is_background: true` and observe the managed
> task instead of passing a larger timeout. »
>
> « Try to maintain your current working directory throughout the session by using absolute paths and avoiding
> usage of `cd`. »
>
> « **Background vs Foreground Execution:** - Run servers, watchers, and other persistent commands with
> `is_background: true`. - Command is executed as a subprocess that leads its own process group. Command process
> group can be terminated as `kill -- -PGID` […] - To stop a background command started by this tool, use
> `task_stop` when a task id is available. Do not use broad process-name kills such as `kill $(pgrep node)`,
> `pkill node`, or `killall node` […] - Use foreground execution (the default) for commands that finish on their own,
> such as builds, installs, git operations, and test runs. »

**Validation avant exécution** (`validateToolParamValues`) — refus rendus au modèle comme données :
- `'Background shell commands must not end with a bare "&". Remove the trailing "&" and rely on is_background: true instead.'`
- `"Timeout cannot exceed 600000ms (10 minutes)."`, `"Directory must be an absolute path."`
- **`sleep` bloquant** (`detectBlockedSleepPatternDetails`, à partir de 2 s) au premier plan : `Blocked: <motif>. Run
  blocking commands in the background with is_background: true. For streaming events (watching logs, polling
  APIs), use the Monitor tool.` + une échappatoire explicite (`# intentional-sleep: <raison>`, 10 min max).
- `detectSelfKillCommand` : refuse une commande qui tuerait l'agent lui-même.

**Délais et constantes** : `DEFAULT_FOREGROUND_TIMEOUT_MS=12e4` (2 min) ; plafond `6e5` (10 min) ;
`DEFAULT_SHELL_HEARTBEAT_INTERVAL_MS=1e4` (un « shell_progress » à l'interface toutes les 10 s de silence : temps
écoulé, âge de la dernière sortie, lignes, octets) ; `OUTPUT_UPDATE_INTERVAL_MS=1e3` (rafraîchissement de la sortie
en direct) ; `FOREGROUND_TIMEOUT_WARNING_LEAD_MS=15e3` (avertir 15 s avant le délai, en interactif).

**Résultat au premier plan** (texte exact rendu au modèle) :

```
Directory: ${directory||"(root)"}
Output (stdout and stderr combined): ${output||"(empty)"}
Execution Error: ${error||"(none)"}
Exit Code: ${exitCode??"(none)"}
Signal: ${signal??"(none)"}
Process Group PGID: ${pid??"(none)"}
```

Délai dépassé : `Command timed out after ${effectiveTimeout}ms before it could complete. Below is the output before
it timed out:\n…` (erreur typée `execution_timeout`). Annulé : `Command was cancelled by user before it could
complete.` Une commande terminée qui a duré plus de `max(1 s, timeout/2)` reçoit en plus
(`buildLongRunningForegroundHint`) :

> « Note: this foreground command ran for ${seconds}s. Next time you run a similar long-running process (build
> watchers, dev servers, soak tests, polling loops), pass `is_background: true` so the agent isn't blocked while the
> command runs. (This is forward-looking guidance for FUTURE invocations — do NOT re-run the command that just
> completed; for stateful operations like deploys, migrations, or git push, that would cause double side effects.) »

**Troncature de la sortie** : `DEFAULT_SHELL_OUTPUT_THRESHOLD=3e4` (30 000 caractères), via `truncateToolOutput`
(`chunks/chunk-5G3PA3RN.js`) avec `keep:"both"`, aperçu `previewChars=min(4000, budget)`. `truncateAndSaveToFile`
garde **1/5 de tête et 4/5 de queue**, insère `\n\n---\n... [CONTENT TRUNCATED] ...\n---\n\n`, **écrit la sortie
complète dans un fichier** `<projectTemp>/run_shell_command_<hex>.output` et dit au modèle :
`Page in with read_file using the absolute file_path above, offset (zero-based line) and limit (line count).` Le
préfixe `"Tool output was too large and has been truncated"` empêche de tronquer deux fois. Seuil global des autres
outils : `DEFAULT_TRUNCATE_TOOL_OUTPUT_THRESHOLD=25e3` caractères, `DEFAULT_TRUNCATE_TOOL_OUTPUT_LINES=1e3`.

**Promotion en tâche de fond** : un premier plan peut être « promu » sans être interrompu (`handlePromotedForeground`,
message « moved to the background as ${shellId}, without being interrupted, so that a message from the user could
reach you »).

### 2.2 Tâches de fond : fichier de sortie, fichier d'état, notification

`executeBackground` (même fichier) :
1. refuse `git commit` en fond ; retire un `&` final ;
2. crée `<projectTemp>/background-shells/<sessionId>/shell-bg_<8 hex>.output` et y **écrit la sortie au fil de l'eau**
   (ANSI retiré) ; lance le processus dans son propre groupe ;
3. l'enregistre dans `BackgroundShellRegistry` (statuts `running|completed|failed|cancelled`, 32 terminées gardées :
   `MAX_RETAINED_TERMINAL_SHELLS=32`) qui tient un **fichier d'état JSON** à côté (`id, status, command, cwd,
   startTime, updatedAt, pid, endTime, exitCode, error`) ;
4. répond aussitôt :

```
Background shell started.
id: bg_1a2b3c4d
pid: 12345
output file: /…/shell-bg_1a2b3c4d.output
status file: /…/shell-bg_1a2b3c4d.status
To check whether this process is still running, Read the status file (status: running|completed|failed|cancelled).
Do NOT infer liveness from the output file: programs often block-buffer stdout when not attached to a TTY, so an
empty output file is normal while the process is alive (for live output, re-run with e.g. `python -u` or
`stdbuf -oL`).
```

5. **à la fin du processus**, une notification est injectée dans la conversation au tour suivant
   (`emitNotification`) :

```xml
<task-notification>
<task-id>bg_1a2b3c4d</task-id>
<kind>shell</kind>
<status>completed</status>
<summary>Shell command "npm run dev" completed.</summary>
<command>npm run dev</command>
<cwd>/home/me/app</cwd>
<pid>12345</pid>
<exit-code>0</exit-code>
<output-tail truncated="true">…les 8 192 derniers octets…</output-tail>
<output-file>/…/shell-bg_1a2b3c4d.output</output-file>
</task-notification>
```

   (`MAX_NOTIFICATION_OUTPUT_TAIL_BYTES=8192`). Une notification non livrée est rejouée quand l'écouteur revient.

**Lire la sortie plus tard** : il n'y a **pas d'outil dédié** ; le modèle lit le fichier de sortie avec `read_file`
(offset/limit) et l'état avec `read_file` sur le fichier d'état. **Arrêter** : `task_stop` (`chunks/chunk-DZXDIRVC.js`,
schéma `{task_id: string}` requis, « Stop a background task by its ID. Running agents and shells are cancelled;
paused recovered agents are abandoned without resuming them. ») qui répond `Cancellation requested for background
shell "<id>". […] captured output remains at <outputPath>.` Erreurs typées : `task_stop_not_found`,
`task_stop_not_running`.

**Suivre en flux** : `monitor` (`MonitorTool`, même fichier que `ShellTool`) — « Runs a command and pushes each output
line to you as an event (logs, watch builds, polling loops) » ; paramètres `command` (requis), `description`,
`max_events` (défaut 1000, max 10000), `idle_timeout_ms` (défaut 300000, max 600000), `directory`. Chaque ligne
arrive comme un `<task-notification>` de `<kind>monitor</kind>` ; « Do NOT use this tool for: One-shot commands
(use run_shell_command instead) […] Commands with no output (use run_shell_command with is_background: true
instead) ».

### 2.3 `read_file` — `chunks/chunk-5G3PA3RN.js` (`ReadFileTool`, `buildReadFileDescription`) et `chunks/chunk-F6CTV6TB.js`

Paramètres : `file_path` (requis, absolu), `offset` (« the 0-based line number to start reading from. Requires 'limit'
to be set »), `limit` (« maximum number of lines to read »), `pages` (PDF, « Max 20 pages per request »). Description :
« Reads and returns the content of a specified file. The file_path argument MUST be an absolute path. […] If the
file is large, the content will be truncated. For text files, the tool's response will clearly indicate if
truncation has occurred and will provide details on how to read more of the file using the 'offset' and 'limit'
parameters. […] Handles text, images (PNG, JPG, GIF, WEBP, SVG, BMP), PDF files, and Jupyter notebooks (.ipynb). »

- Lignes par défaut : `config.getTruncateToolOutputLines()` = **1 000** ; plafond de caractères **25 000** (une ligne
  coupée finit par `... [truncated]`).
- Tronqué : le résultat commence par `Showing lines ${start}-${end} of ${total} total lines.\n\n---\n\n` et rend
  `nextOffset` (pour le mode code).
- Binaire : `Cannot display content of binary file: <chemin>`. Images : rendues comme média au modèle (si la modalité
  est permise), plafonds d'octets par média. PDF : texte par `pdftotext`, `PDF_MAX_PAGES_PER_READ=20`.
- **Relecture inutile** : si le fichier n'a pas changé depuis la dernière lecture de la même plage :
  « Wasted call — file ${path} unchanged since it was last read in this conversation. Refer to that earlier content
  instead. If you cannot retrieve it (e.g. after context compaction) […] re-read with a different offset/limit. »

### 2.4 `write_file` — `chunks/chunk-FIQEK4IV.js` (`WriteFileTool`)

Paramètres : `file_path` (requis, absolu), `content` (requis), `record_as_artifact`. Description :
« Writes content to a specified file in the local filesystem. A request to create or generate a file does not
establish that the target path is new. Unless the target's absence or current text contents have already been
established in this session, you MUST use the read_file tool first; if the file does not exist, then create it.
With prior-read enforcement enabled, blind overwrites are rejected. » Garde-fou contre la réécriture d'un gros
fichier en un seul appel incomplet : `INCOMPLETE_ARGS_RETRY_LOOP_DIRECTIVE` (« RETRY LOOP DETECTED: The same
incomplete file write has been rejected multiple times. STOP resending the entire content in a single call. Write a
skeleton first and fill in the rest with incremental edit calls […] »).

### 2.5 `edit` — `chunks/chunk-3J5LKB73.js` (`EditTool`, `normalizeEditStrings`, `findMatchedSlice`)

Paramètres : `file_path` (requis, « Must start with '/' »), `old_string` (requis : « The exact literal text to replace,
preferably unescaped. For single replacements (default), include enough context to uniquely identify the target,
matching whitespace and indentation precisely. »), `new_string` (requis), `replace_all` (« Replace all occurrences of
old_string (default false). »). Description : « Replaces exact text in a file. Read the file's current contents with
read_file before replacing text. […] By default, include enough context for one exact match. No match is an error.
Multiple matches are an error unless `replace_all` is true. » `old_string` vide + fichier absent = création.

**Auto-correction quand `old_string` n'est pas trouvé : plus d'appel au modèle dans 0.29.9.** L'ancien
`ensureCorrectEdit` (un LLM qui réécrit `old_string`, hérité de Gemini CLI) n'existe plus dans le paquet. À la place,
une **cascade déterministe** :
1. correspondance littérale ;
2. normalisation de caractères (`UNICODE_EQUIVALENT_MAP` : tirets typographiques → `-`, guillemets courbes → `'`/`"`,
   espaces insécables/fines → espace) ;
3. **correspondance par lignes** (`findLineBasedMatch`) : passes successives « telle quelle », `trimEnd()` de chaque
   ligne, puis normalisation + `trimEnd()` — la tranche réellement présente dans le fichier remplace `old_string` ;
4. décodage des `\uXXXX` que le modèle aurait échappés (`findUnicodeEscapeMatch`, ≤ 256 unités) ;
5. suppression : si `new_string` est vide, la fin de ligne suivante est emportée (`maybeAugmentOldStringForDeletion`) ;
6. **reprise après lecture périmée** (`recoveredFromStale`) : si le fichier a changé depuis la lecture mais que
   `old_string` y est encore exactement une fois, l'édition passe.

Messages d'échec exacts (rendus au modèle) :
- 0 occurrence : « Failed to edit, 0 occurrences found for old_string in ${file}. No edits made. The exact text in
  old_string was not found. Ensure you're not escaping content incorrectly and check whitespace, indentation, and
  context. Use read_file tool to verify. » (`edit_no_occurrence_found`)
- plusieurs : « Failed to edit. Found ${n} occurrences for old_string in ${file} but replace_all was not enabled. »
- identique : « No changes to apply. The old_string and new_string are identical in file: ${file} »
- **lecture préalable obligatoire** (`checkPriorRead`, `chunks/chunk-C64ROE7T.js`) : « read_file required before
  editing. », « file disappeared after last read; re-run read_file first. », « cannot verify prior read of ${file};
  re-run read_file before editing. »

### 2.6 `glob`, `grep_search`, `list_directory`

- `glob` (`chunks/chunk-XDBXFRNV.js`) : `pattern` (requis), `path` (« IMPORTANT: Omit this field to use the default
  directory. DO NOT enter "undefined" or "null" »). « Fast file pattern matching tool that works with any codebase
  size […] Returns matching file paths sorted by modification time ».
- `grep_search` (`chunks/chunk-LXMRLFWV.js`, `RipGrepTool`) : `pattern` (requis, regex ripgrep), `glob`, `path`,
  `limit` (entier ≥ 1). « ALWAYS use Grep for search tasks. NEVER invoke `grep` or `rg` as a Bash command. […]
  Pattern syntax: Uses ripgrep (not grep) - special regex characters need escaping (use `interface\{\}` to find
  `interface{}` in Go code) ». Sortie plafonnée à 20 000 caractères (`maxOutputChars`).
- `list_directory` (`chunks/chunk-ODY4FIOU.js`, `LSTool`) : `path` (requis, absolu), `ignore` (tableau de globs),
  `file_filtering_options.{respect_git_ignore, respect_qwen_ignore}` (défaut `true`).
- `read_many_files` : **absent** de 0.29.9 (ni nom ni classe dans le paquet). La lecture en parallèle passe par
  plusieurs `read_file` dans le même tour (« Parallel Tool Calls: Call independent tools in parallel »).

### 2.7 `todo_write` — `chunks/chunk-7TKKCV5T.js`

Schéma : `todos[]` de `{id (≤500), content (minLength 1), status ∈ pending|in_progress|completed, blockedBy[]}`.
Description : « Use this tool for work that is complex, ambiguous, or multi-phase […] Do not use it for simple or
single-step work […] Keep the list short and outcome-oriented […] Keep at most one task in_progress. […] Do not mark
incomplete or blocked work completed. » Le prompt système ajoute : « When work completes together, update multiple
statuses in one tool call rather than making bookkeeping-only calls. » et « Do not repeat the full todo list in prose
after calling the tool ». La liste est gardée sur disque (`<runtime>/todos/<sessionId>.json`).

### 2.8 `agent` (ex-`task`) — `chunks/chunk-C64ROE7T.js` (`AgentTool`, `BuiltinAgentRegistry`)

Paramètres : `description` (« A short (3-5 word) description of the task », requis), `prompt` (requis),
`subagent_type` (nom d'agent ou `"fork"`), `fork_turns`, `fork_tools`, `fork_profile`, `run_in_background`,
`isolation: "worktree"`, `working_dir`, `todo_id`. Première ligne : « Delegate complex, independent work to
specialized agents for explicit parallel requests or broad codebase research that clearly needs more than 3
searches. » Sortie rendue au parent plafonnée à 32 000 caractères (`AGENT_TOOL_MAX_OUTPUT_CHARS`, queue gardée).
Agents intégrés : `general-purpose` (« Inspect the relevant code and existing state before making changes. Preserve
unrelated user changes. […] Verify factual claims before reporting. When making changes, run the smallest relevant
checks. »), `Explore` (lecture seule stricte : « === CRITICAL: READ-ONLY MODE - NO FILE MODIFICATIONS === »),
`statusline-setup`, et des ponts vers `claude-code` / `codex`. Fork : 200 tours max (`FORK_DEFAULT_MAX_TURNS`).

### 2.9 `web_fetch`, `web_search`, mémoire, `exit_plan_mode`

- `web_fetch` (`chunks/chunk-5VSASYMV.js`) : « Fetches content from a specified URL and processes it using an AI
  model » ; HTML → markdown, http public → https, **redirection vers un autre hôte non suivie** (l'URL est rendue au
  modèle), binaires enregistrés en fichier à lire avec `read_file`, cache 15 min. C'est le seul endroit où Qwen Code
  **résume une sortie d'outil par un second appel au modèle** (`summarizeToolOutput` de Gemini CLI n'existe plus).
- `web_search` (`chunks/chunk-YLIBSMYR.js`) : `query` (≥ 2 caractères) ; délai 120 s, 200 recherches par session,
  100 000 caractères de résultat.
- `save_memory` reste dans `ToolNames` ; en 0.29.9 l'outil visible est `manage_memory`
  (`chunks/manage-memory-4ZSYCYSJ.js`) : « Use only when the user asks to remember, update, or forget something.
  Never save information merely learned while doing another task. »
- `exit_plan_mode` : `plan` (requis, « Must contain your actual plan content — empty strings will be rejected. »),
  `originalRequest`, `researchSummary` ; approuvé, il rend un texte qui commence par « User approved. ».

## 3. La boucle

### 3.1 Prompt système — `chunks/chunk-E6HQUJLW.js` (`getCoreSystemPrompt`, `buildDefaultBasePrompt`)

Identité : « You are Qwen Code, ${role} developed by Alibaba Group, specializing in software engineering tasks. »
Sections, dans l'ordre : *Core Mandates*, *Task Management* (si `todo_write`), *Primary Workflows / Software
Engineering Tasks*, *Operational Guidelines* (communication, ton, sécurité, outils, détails d'interaction), bloc
**Sandbox** selon l'environnement, *Executing actions with care*, exemples d'appels, *Final Reminder*.

Passages clés, cités :

- **Conventions** : « Never assume file contents. Read relevant code, imports, tests, and configuration before making
  changes. Follow the project's formatting, naming, typing, structure, and architectural patterns. »
- **Bibliothèques** : « Verify a dependency's availability and established usage in project manifests, imports, or
  neighboring code before using it. »
- **Travail existant** : « Treat existing or unexpected changes as user-owned. Do not modify, stage, commit, or revert
  unrelated changes. »
- **Flux Plan → Implement → Adapt → Verify → Report** (`getSoftwareEngineeringTasksSection`) :
  - « **Implement:** […] Do not add features, refactor code, or make "improvements" beyond what was asked. […] Three
    similar lines of code is better than a premature abstraction. »
  - « **Adapt:** […] If an approach fails, diagnose why before switching tactics—read the error, check your
    assumptions, and try a focused fix. Don't retry blindly, but don't abandon a viable approach after a single
    failure. »
  - « **Verify:** Before reporting a code or system change complete, verify the requested behavior with checks
    appropriate to the change and complete the project's required checks. Identify commands from 'README' files,
    build/package configuration (e.g., 'package.json'), or existing execution patterns. NEVER assume standard
    commands. »
  - « **Report outcomes faithfully:** If a check fails, say so with the relevant output; if you did not run a
    verification step […] say that rather than implying it succeeded. Never claim "all tests pass" when output shows
    failures […] »
- **Outils** (`getToolGuidanceSection`, mode direct) : « Prefer Dedicated Tools », « Tool Fallback: […] Never give up
  after a single tool failure. », « Parallel Tool Calls », « File Paths: Always use absolute paths », « **Background
  Processes:** Use background execution with `is_background: true` for commands that are unlikely to stop on their
  own, e.g. `node server.js`. Do not append a trailing `&` […] », « **Monitor Processes:** Use the 'monitor' tool
  with `command: "tail -f log.txt"` when a long-running command's output should stream back to you as events […] »,
  « **Interactive Commands:** […] Use non-interactive versions of commands (e.g. `npm init -y` instead of `npm
  init`) », « Respect Tool Decisions ».
- **Sandbox** : selon `SANDBOX` (`bwrap`, `sandbox-exec`, générique, Landlock) un paragraphe dit au modèle où il peut
  écrire et quoi faire d'un refus : « When a write fails with EROFS, report it to the user and name the refused path.
  Do NOT work around a refusal by writing somewhere else, escalating privileges, or retrying the same write. »
- **Exemple canonique** : « user: start the server implemented in server.js / model: [tool_call: run_shell_command for
  'node server.js' with is_background: true because it must run in the background] », puis l'exemple « Refactor the
  auth logic… » qui lit tests, `requirements.txt`, source, édite, et lance `ruff check src/auth.py && pytest`.
  Pour les modèles `qwen*-coder`, les exemples sont écrits dans le format XML natif
  (`<tool_call><function=run_shell_command><parameter=command>…`) (`getToolCallExamples`).
- **Fin** : « Keep going until the user's query is completely resolved, or report the specific blocker that prevents
  completion. »

### 3.2 Contexte d'environnement injecté au début — `chunks/chunk-UPUO554T.js` (`getEnvironmentContext`)

```
Today's date is ${today}.
Qwen Code version: ${version}
My operating system is: ${process.platform}
Shell commands run under: ${shell}
I'm currently working in the directory: ${dir}
Here is the folder structure of the current working directories:

${folderStructure}
```

Arborescence : `getFolderStructure`, `MAX_ITEMS=20` éléments, `node_modules`, `.git`, `dist` ignorés, `...` quand
c'est coupé. **Avec un environnement d'exécution isolé, OS/shell/arborescence sont remplacés par la phrase du § 1** :
le modèle explore lui-même la machine avec ses outils.

### 3.3 Détection de boucles et limites de tours

- Le `LoopDetectionService` de Gemini CLI (même appel d'outil répété, « chanting » de contenu, vérification par LLM)
  **n'est plus dans le paquet 0.29.9** : seule une clé de réglage héritée `skipLoopDetection` est encore migrée. Il
  reste :
  - `maxToolCallsPerTurn` (réglage, **aucun plafond par défaut**) : « The turn stops on the first tool call past the
    cap. » ; événement `turn_tool_call_cap`, message `LOOP_DETECTED_CONTEXT_MESSAGE` = « System: this turn was
    terminated because the model exceeded tool-call safety limits. Try a different approach on the next turn. » ;
  - le garde des écritures incomplètes répétées (§ 2.4) et `VALIDATION_RETRY_LOOP_THRESHOLD=3` ;
  - `MAX_TURNS3=100` : continuations automatiques d'un même message ; `maxSessionTurns` (défaut `-1`, illimité).
- **Vérification « qui parle ensuite »** (`checkNextSpeaker`, `CHECK_PROMPT`) : présente mais **désactivée par défaut**
  (`skipNextSpeakerCheck` défaut `true`). Quand elle tourne : un résultat d'outil en dernier → le modèle continue ;
  sinon un appel structuré (`{reasoning, next_speaker: "user"|"model"}`) applique trois règles (« Model Continues »
  si la réponse annonce une action ou est coupée ; « Question to User » ; sinon « Waiting for User ») et relance avec
  « Please continue. »

### 3.4 Compression du contexte — `chunks/chunk-C64ROE7T.js` (`ChatCompressionService`, `computeThresholds`) et `chunks/chunk-E6HQUJLW.js` (`getCompressionPrompt`)

- **Quand** : seuil automatique = `min(0,85 × fenêtre, fenêtre − 20 000 − 13 000)` (`DEFAULT_PCT=.85`,
  `SUMMARY_RESERVE=COMPACT_MAX_OUTPUT_TOKENS=2e4`, `AUTOCOMPACT_BUFFER=13e3`) ; avertissement 20 000 jetons avant
  (`WARN_BUFFER`) ; fenêtre par défaut 200 000 (`DEFAULT_TOKEN_LIMIT`). Aussi sur dépassement de charge ou trop
  d'images. Trois échecs de suite (`MAX_CONSECUTIVE_FAILURES=3`) arrêtent les tentatives automatiques.
- **Avant** : « microcompaction » (`microcompactHistory`) qui vide les vieux résultats d'outils compactables
  (`read_file, run_shell_command, grep_search, glob, web_fetch, web_search, read_mcp_resource, edit, write_file,
  skill, search_memory`) en gardant les **5 plus récents** (`toolResultsNumToKeep` défaut 5), remplacés par
  `[Old tool result content cleared]`.
- **Comment** : un appel au modèle avec ce prompt (extrait) : « You are the component that summarizes a conversation
  when its context window is about to overflow. The summary you produce will become the agent's ONLY memory of
  everything that happened before this point. […] First, wrap your reasoning in an <analysis> block. […] Then
  produce the final summary as the EXACT XML structure below. » — sections `<state_snapshot>` :
  `primary_request_and_intent`, `key_technical_concepts`, `files_and_code_sections`, `errors_and_fixes`,
  `problem_solving`, `all_user_messages` (« Include short messages like "ok" or "continue" — they are signal. »),
  `pending_tasks`, `current_work`, `next_step` (« MUST be DIRECTLY in line with the user's most recent explicit
  request […] do NOT start tangential or older work without confirming with the user first »).
- **Après** : la dernière réponse est gardée telle quelle si elle tient, puis jusqu'à 5 fichiers lus récemment
  (`POST_COMPACT_MAX_FILES_TO_RESTORE=5`, 5 000 jetons chacun, 50 000 au total) et 3 images sont **relus depuis le
  disque**, pas depuis le résumé.

### 3.5 Modes d'approbation

`APPROVAL_MODES=["plan","default","auto-edit","auto","yolo"]` (libellés de `locales/en.js`) :
`plan` « Analyze only, do not modify files or execute commands » · `default` « Require approval for file edits or
shell commands » · `auto-edit` « Automatically approve file edits » · `auto` « Use classifier to automatically
approve safe tool calls » (chaque outil fournit `toAutoClassifierInput`, ex. `{command, cwd}` pour le shell) · `yolo`
« Automatically approve all tools ». Même en `default`, une commande **lecture seule** (analyse AST,
`isShellCommandReadOnlyASTInDirectory`) est autorisée sans demande ; toute substitution `$(…)` ou dossier hors
espace de travail demande confirmation. Dans un bac à sable d'exécution, tout passe par « ask » sauf réglage.

## 4. Serveur de développement, installations, tests : le parcours réel

1. **Installer** : au premier plan, `npm install` (délai 2 min par défaut, `timeout` jusqu'à 10 min). Dans le
   conteneur Qwen, c'est la **seule** commande qui ouvre le réseau, et seulement au premier plan. Le prompt ne dit
   jamais « installe » : il dit « Verify a dependency's availability […] in project manifests » et « NEVER assume
   standard commands » — le modèle lit `package.json` avant.
2. **Démarrer le serveur** : `run_shell_command {command: "npm run dev", is_background: true, description: …}` →
   réponse immédiate avec `id`, `pid`, fichier de sortie, fichier d'état. Le modèle continue à travailler.
3. **Vérifier qu'il répond** : une commande au premier plan sur la même machine (`curl -s localhost:5173`) ; lire ce
   que le serveur a écrit avec `read_file` sur le fichier de sortie ; l'état avec le fichier d'état — pas de `sleep`
   (refusé), éventuellement `monitor` pour suivre les lignes.
4. **Tests** : au premier plan (« Use foreground execution […] for builds, installs, git operations, and test
   runs »), sortie > 30 000 caractères coupée tête/queue avec le chemin du fichier complet.
5. **Fin du serveur** : `task_stop {task_id}` (jamais `pkill node`) ; s'il s'arrête seul, la `<task-notification>`
   arrive au tour suivant avec les 8 Kio de fin de sortie et le code de sortie.

## 5. Bird aujourd'hui face à ce modèle

Ce que Bird a **déjà** repris (cité dans son code) : lecture avant écriture (`codegit_tools.py` : « qwen-code
priorReadEnforcement »), erreurs d'outil rendues comme données avec un exemple valide (`EXAMPLES`, « qwen-code
coreToolScheduler »), `todo_write`, pages de sortie (`project_output`), tâches de fond par `/v1/bg` (start / read /
stop / list, « join » pour atteindre le serveur lancé), microcompaction, budget d'étapes annoncé.

Écarts qui comptent pour « utiliser la machine comme Qwen Code » :

| Qwen Code 0.29.9 | Bird (`birds/web/codegit_tools.py`, `deploy/runner/runner.py`) | Écart |
|---|---|---|
| Espace de travail = disque de la machine ; tous les outils fichiers s'y exécutent | Dépôt git côté serveur ; lecture/édition dans ce dépôt ; la machine reçoit un `.zip` à chaque `project_run` (`SYNC`) | **Principal** : deux vérités ; ce que produit une commande (fichier généré, `npm install` qui écrit `package-lock.json`, formatteur) ne revient pas dans le projet |
| `run_shell_command` : `command`, `is_background`, `timeout` (ms, ≤ 600 000, défaut 120 000), `description`, `directory` | `project_run` / `project_run_bg` : `command`, `timeout_s`, `background` | Noms et unités différents de ce que le modèle a appris ; plafond runner `RUNNER_MAX_TIMEOUT_S=120` |
| `edit` : `old_string` / `new_string` / `replace_all` + cascade de normalisation | `project_edit` : `edits[{old,new}]` + `message` de commit | Format propre à Bird ; un commit par édition |
| Fond : fichier de sortie + fichier d'état + `<task-notification>` automatique | `/v1/bg` read par pages ; le modèle doit penser à relire | Pas de notification de fin au tour suivant |
| Sortie > 30 000 car. : 1/5 tête + 4/5 queue + fichier complet relisible par `read_file` | `MAX_OUT=64_000` côté runner ; queue seule (`[-6000:]` stdout, `[-3000:]` stderr) dans l'ancien `project_run` ; pages par id `r…` dans la boucle | Proche dans la boucle ; à aligner sur tête+queue |
| Réseau ouvert seulement pour `npm|pnpm|yarn install` au premier plan | Atelier : passerelle vers `pypi.org`, `files.pythonhosted.org`, `registry.npmjs.org` pour toute commande | Bird est plus permissif en commande, aussi strict en destinations ; règle « install au premier plan » à reprendre |
| Contexte d'entrée : date, OS, shell, dossier, arborescence 20 éléments ; ou « isolated execution environment » | Les fichiers du projet listés depuis le dépôt git | À brancher sur l'Atelier (`/healthz` + `ls`) |

## 6. Proposition : « l'Atelier comme machine de Qwen Code »

*Chaque point est un changement de boucle / d'outils : il se mesure avant / après sur le banc des déclenchements et
les évaluations live de la boucle de code (règle du projet), et il entre au catalogue avec exemples d'entraînement et
cas d'évaluation.*

1. **Un `AtelierExecutionEnvironment` côté serveur (M)**, sur le patron `prepare/permission/execute/release` de Qwen
   Code : il traduit les outils au format Qwen vers le contrat du runner déjà en place, sans nouvelle route :
   - `run_shell_command` premier plan → `POST /v1/exec {"kind":"shell","stream":true,"timeout":…}` (le flux alimente
     la carte en direct) ; `directory` → `cd` dans le dossier de la session, refus si hors projet ;
   - `run_shell_command` `is_background:true` → `/v1/bg start` ; `task_stop` → `/v1/bg stop` ; sortie lue avec
     `read_file` sur un **fichier de sortie exposé** (ou `/v1/bg read`, présenté au modèle comme un fichier) ;
   - `read_file` / `list_directory` / `glob` / `grep_search` → `/v1/exec` de commandes en lecture seule bornées
     (`sed -n`, `rg --json`, `find`), ou `/v1/file` pour un fichier entier ;
   - `write_file` / `edit` → la cascade de correspondance de Qwen **exécutée côté serveur Bird** sur le contenu lu par
     `/v1/file`, puis `/v1/files` ; empreinte de la lecture gardée pour la règle « lecture avant écriture ».
2. **La vérité du projet passe dans la machine, git restant la mémoire (M)** : à l'ouverture d'une session de travail,
   le dépôt est déposé une fois (déjà fait : `project.zip` + manifeste `SYNC`) **et un vrai `.git`** ; ensuite plus de
   `.zip` à chaque commande. En fin de tour (ou à chaque étape « enregistrer »), Bird relit `git status --porcelain`
   / `git diff` par `/v1/exec`, rapatrie les fichiers changés par `/v1/file` et fait le commit côté serveur, comme
   aujourd'hui (versions, carte de diff, `project_undo` intacts). Les fichiers produits par une commande (lockfile,
   code généré, formatage) entrent alors dans la version suivante — ce que Qwen Code obtient « gratuitement ».
3. **Schémas d'outils identiques à Qwen Code (S)** pour ce que le modèle a appris : noms `run_shell_command`,
   `read_file` (`offset` base 0 + `limit`), `edit` (`old_string`, `new_string`, `replace_all`), `write_file`,
   `glob`, `grep_search`, `list_directory`, `task_stop`, `todo_write` ; `timeout` en millisecondes. L'adaptateur
   accepte encore les anciens noms `project_*` le temps de la migration (réparation d'arguments existante).
4. **Notification de fin de tâche de fond (S)** : quand `/v1/bg` passe à `done|stopped|timed_out`, injecter au tour
   suivant le bloc `<task-notification>` de Qwen (statut, code de sortie, 8 Kio de fin, id) ; le fichier d'état
   devient le champ `status` de `/v1/bg read`.
5. **Les gardes du shell de Qwen, rendus comme données (S)** : refus du `&` final avec `is_background`, refus de
   `sleep N` au premier plan (avec l'échappatoire commentée), « long-run hint » après une commande qui a pris plus de
   la moitié de son délai, `pkill node` refusé au profit de `task_stop`, installations de paquets **au premier plan
   seulement** (même règle que le conteneur Qwen ; la passerelle des registres de l'Atelier reste la barrière réseau).
   Ce sont des garde-fous à faux déclenchements connus, pas un routage : le modèle choisit toujours ses outils.
6. **Délais alignés (S, runner)** : défaut 120 s au premier plan, plafond 600 s pour une installation ou une suite de
   tests (`RUNNER_MAX_TIMEOUT_S` du profil Atelier à 600, dans le budget de calcul par heure de la session).
7. **Troncature tête + queue (S)** : 1/5 de tête, 4/5 de queue, marqueur `... [CONTENT TRUNCATED] ...`, sortie
   complète gardée dans un fichier de la session relisible par `read_file` avec `offset`/`limit`.
8. **Contexte d'environnement (S)** : au début de la boucle, une ligne venue de `/healthz` (version du runner, réseau
   « registres seulement », navigateur disponible) + l'arborescence du projet dans l'Atelier (20 éléments,
   `node_modules`/`.git`/`dist` ignorés), et la phrase « Project files and commands use an isolated execution
   environment… » traduite.
9. **Prompt (S, mesuré)** : reprendre la section *Software Engineering Tasks* (Plan / Implement / Adapt / Verify /
   Report outcomes faithfully), « NEVER assume standard commands », « Verify a dependency's availability… », et
   l'exemple « start the server … is_background: true », en français et en anglais, avec attribution Apache-2.0.

**Ce qu'on ne reprend pas** : l'attribution git `Co-authored-by` et les notes de commit IA, le compagnon d'IDE
(`IdeContextStore`), le mode « yolo » (Bird garde les confirmations côté interface pour ce qui sort de l'Atelier),
`web_fetch` résumé par un second appel au modèle (Bird passe par son garde d'egress et ses propres fiches),
la vérification « next speaker » (désactivée par défaut chez Qwen même).

## 7. Limites de cette étude

- Lu dans un bundle : les chemins TypeScript d'origine ne sont pas vérifiés ici (dépôt GitHub non rattaché à la
  session) ; les symboles et textes cités sont exacts au caractère près dans les fichiers du paquet indiqués.
- Rien n'a été exécuté : les comportements décrits (notification, promotion, classificateur du mode `auto`) sont
  lus dans le code, pas observés.
- Les valeurs par défaut citées sont celles du code ; un `settings.json` utilisateur peut les changer
  (`maxToolCallsPerTurn`, `toolResultsNumToKeep`, `skipNextSpeakerCheck`, seuils de troncature).
