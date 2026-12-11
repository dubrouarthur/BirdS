# Study 3 — the session panel: reference products, and what Bird shows today

Read on 2026-12-11. Bird repo `/home/user/BirdS` at `5c14593` (read only; `birds/canvas/work.py` and
`birds/web/canvas_work.py` are being rewritten, their line numbers are a snapshot). qwen-code main clone:
`ref/qwen-code` ; v1.0.0-preview clone: `ref/qwen-code-v1` (paths below relative to
`<scratch>/`). Nothing was run against Railway, Vercel or Supabase for this study.

Legend: **READ** = read in a file or a fetched public page today. **SEEN** = looked at in a screenshot.
**DESCRIBED** = only from the owner's description of the screenshot. **KNOWN** = from my own knowledge of the product,
not re-checked today. **NOT CHECKED** = said so.

Not done: qwen-code's web shell was not started (source reading only, 2 060 files, I read the panel components, the
SDK types and the route table, not the 5 700-line `ArtifactPanel.tsx` nor the daemon implementation in
`packages/cli`). The Claude Code panel itself was not opened in a browser: block-level interactions that the docs do
not describe are marked KNOWN or DESCRIBED.

---

## A. qwen-code's web interface (main branch)

### A.1 Where it is

| Package | What it is (READ) |
|---|---|
| `packages/web-shell` | The browser UI ("daemon session terminal UI, embeddable as a React component", `README.md`). `client/` holds everything: `components/`, `daemon/`, `hooks/`, `adapters/`, i18n (en, zh-CN, zh-TW, ru, ar). |
| `packages/sdk-typescript/src/daemon` | The client SDK and the **data model**: `types.ts` (6 991 lines), `events.ts` (3 675), `acpRouteTable.ts` (URL → JSON-RPC method), `DaemonClient.ts`, transports (`RestSseTransport.ts`, `AcpHttpTransport.ts`, `AcpWsTransport.ts`, `AutoReconnectTransport.ts`). |
| `packages/serve`, `packages/acp-bridge` | "The daemon behind `qwen serve`" and the ACP bridge (event bus, permission mediator). |
| `packages/web-templates` | Not a UI: HTML export and "insight" templates bundled as strings. |
| `packages/vscode-ide-companion` | A VS Code webview (`src/webview/EmbeddedApp.tsx`), a diff manager and an IDE server; not studied further. |
| v1.0.0-preview | **No web UI** (terminal only). Useful for `cli/src/services/contextUsage/contextUsageProjection.ts` and `ToolGroupSummary.tsx`. |

### A.2 The panel that matches the owner's screenshot: `EnvironmentPanel`

`web-shell/client/components/panels/EnvironmentPanel.tsx` (966 lines) is one column of collapsible sections. Its
default content is declared in one list (`DEFAULT_ENVIRONMENT_PANEL_ITEMS`, line ~112), and a host can reorder or
remove items (`customization.tsx:230`, `WebShellEnvironmentPanelItem`):

```
'environment' | 'sources' | 'subagents' | 'backgroundTasks' | 'scheduledTasks' | 'attachments' | 'artifacts'
```

| Section (English label, `client/i18n.tsx:4629-4750`) | Rows and actions (READ in the component) |
|---|---|
| **Environment** | "Changes" row → opens the git diff (`onOpenGitDiff`), value "N changed" / "Clean" / "Unavailable"; "Workspace" row (the working directory, full path in the tooltip); "Branch" row with a branch picker popover (`BranchPickerPopover`) and the status words "detached, N staged, N unstaged, N untracked, N conflicted, N ahead, N behind, N stash"; "Commit history" (`onOpenGitLog`); worktrees. |
| **Sources** (`panels/SourcesSection.tsx`) | Files and links attached to the session (`SessionSource.kind: 'file' \| 'link'`) plus the message attachments; add button hidden behind `?addSource=1`; "registration failed · Retry". |
| **Subagents** | One row per agent: coloured dot, name, status icon; click opens the agent's transcript; a button opens the workflow view. Hidden when there is none. |
| **Background tasks** | One row per task, icon by kind (`agent` bot, `shell` terminal, `monitor` activity, `workflow`), label = the command for a shell, status icon (spinner for `running`/`pausing`, check, cross, stop, pause); click opens the task (`onOpenTask`). Hidden when there is none. |
| **Scheduled tasks** | Scope tag "Persistent / Session / Loop", "Next in 4 min" countdown, enable/disable, run now, delete (with confirm), stop for session-scoped ones, "Manage all". |
| **Artifacts** | Files the agent reported, with a file-type icon; click opens it in the right panel; skeleton while loading; "empty" sentence. |

Design points worth copying: every section header is a `<button aria-expanded>`; sections with nothing in them are
not drawn (subagents, tasks); the header's activity dot uses the same predicate as the panel's spinner
(`isTaskInProgress`), "so the dot cannot promise a row the panel shows settled".

### A.3 The other surfaces around it

| Surface | File | What it shows |
|---|---|---|
| Chat header items | `customization.tsx:200-207` | `title, environment, rightPanel, scheduledTasks, artifacts, tokenUsage, contextUsage` — each a toggle the host can remove. |
| Right panel tabs | `customization.tsx:216-223` | `files` (workspace file browser, `artifacts/WorkspaceFileBrowser.tsx`), `review`, `sideTask` (`/btw`-like side question, `SideTaskPanel.tsx`), `terminal` (`terminal/TerminalPanel.tsx`), `webPreview`, `trajectory` (waterfall of model/tool calls), `changeOverview`. |
| **Change overview** | `artifacts/ChangeOverviewPanel.tsx`, `change-overview.ts` | A list of *units* on the left, files of the selected unit on the right. A unit is `uncommitted` \| `pr` (number, title, url, state) \| `commit` (sha, subject); each carries `files[{path, additions, deletions, isBinary}]`, totals, `hiddenCount`. Buttons: refresh, "Open PR". States: not a git repository / load failed / loading / empty. |
| Per-turn outputs | `artifacts/TurnOutputs.tsx` | Under each answer: "N files edited · View changes ↗", "Review", the turn's artifacts with Open / Download, "show N more". |
| Session PR badge | `SessionPrBadge.tsx` (841 lines), `sdk/daemon/session-pr.ts` | PR number on the session row with attention states: approved / changes requested / review required / conflict / CI failed (names of failing checks, max 5) / CI pending / unresolved threads / ready to merge / behind base / new comment; an "autofix" watcher (watching / fixing / retrying / needs human). |
| Git branch chip + mode | `GitBranchIndicator.tsx`, `GitModePopover.tsx` | Branch with a tooltip of the status words; at session start, a choice "current branch / new branch / worktree" with name validation. |
| Context ring | `ContextUsagePopover.tsx`, `artifacts/ContextUsagePanel.tsx` | Ring in the composer; popover: percentage, used / window / remaining tokens, a "compress" action (disabled with a reason when unavailable), "View details" → panel with the per-category breakdown. |
| Todo strip | `panels/TodoPanel.tsx` | One line above the composer: "Step 3 of 7" + the task in progress (first `in_progress`, else first `pending`), expandable. |
| Task chips | `ComposerTaskChips.tsx` | Pills above the composer for running background tasks and scheduled tasks, "waiting for input" tag. |
| Tool cards | `messages/ToolGroup.tsx` | Consecutive tool calls folded to one summary line (`formatToolGroupSummary`), each card collapsed by default, failures open. |
| Approvals | `messages/ToolApproval.tsx`, `dialogs/ApprovalModeDialog.tsx` | Inline card: "Run <tool>?" / "Apply this change?" with old/new line counts, options allow once / reject once / scopes; plan review; goal approval. |
| Queue | `QueuedPromptDisplay.tsx` | Messages sent while the agent works. |
| MCP | `mcp/McpManagerPage.tsx`, `McpDetails.tsx` | Servers with state, tools, resources; add / remove / restart / authenticate; per-tool enable. |
| Sidebar | `sidebar/WebShellSidebar.tsx` and ~40 helpers | Workspaces → sessions (pin, archive, colour groups, search in content, PR marker), activity view. |
| Session overview | `SessionOverviewPanel.tsx` (2 721 lines) | NOT READ. |

### A.4 Data model (READ in `sdk-typescript/src/daemon/types.ts`)

- **Git status** `DaemonWorkspaceGitStatus` (`:341`): `{v, workspaceCwd, branch, detached, hasHead, staged, unstaged,
  untracked, conflicted, hasUpstream, ahead, behind, stashCount, operation, computedAt, worktreeSupported}`.
- **Artifact** `DaemonSessionArtifact` (`:2607`): `{id, kind: file|link|html|image|video|audio|pdf|notebook|document|
  other, storage: workspace|external_url|managed|published, source: tool|hook|client, status: available|missing|
  changed, title, workspacePath, url, mimeType, sizeBytes, retention: ephemeral|restorable, restoreState, toolCallId,
  toolName, createdAt, updatedAt}`. Changes arrive as `{action: created|updated|removed, artifactId, artifact,
  reason: eviction|explicit|…}`.
- **Tasks** (`:3958-4310`): a union by `kind`. Shell: `{id, label, description, status: running|completed|failed|
  cancelled, startTime, endTime, runtimeMs, command, cwd, pid, exitCode, error, outputFile, toolUseId}`; agent adds
  `paused`, `stats{totalTokens, toolUses, durationMs}`, `recentActivities[]`, `parentAgentId`, `depth`; monitor adds
  `eventCount, lastEventTime, droppedLines`. Envelope `DaemonSessionTasksStatus {v, sessionId, now, tasks,
  subSessions, scheduledTasks}`. A separate runtime read for a shell task: `{memoryBytes, outputBytes, outputTail,
  outputTailTruncated}`.
- **Context usage** `DaemonSessionContextUsage` (`:3851`): `{modelName, totalTokens, contextWindowSize, breakdown,
  builtinTools[], mcpTools[], instructionFiles[], memoryFiles[], skills[], isEstimated}` with
  `breakdown = {systemPrompt, builtinTools, mcpTools, instructionFiles, memoryFiles, skills, startupContext, messages,
  unattributed, cachedTokens, freeSpace}` (`:3801`).
  v1-preview's projection for SDK clients (`contextUsageProjection.ts`, 93 lines) is smaller and is the better
  model for Bird: `{model, contextWindow.usedPercentage, categories[{type, percentage}], autoCompact{enabled,
  thresholdPercentage}, skills{count, percentageOfContext, items}}` plus `duplicateFileReads[{path, count}]`
  (per `qwen-v1-preview.md` §9) — percentages only, no raw text.
- **PR** `DaemonSessionPrInfo` (`:1636`): `{number, url, state: open|merged|closed, activity, source: create|worktree|
  review, issues[]}`.
- **Workspace env** `DaemonWorkspaceEnvStatus` (`:3717`): cells `{kind, name, present, value}` where the value is
  "ALWAYS omitted for kind='env_var'" — presence only, never the secret. Preflight cells by kind: `node_version,
  cli_entry, workspace_dir, ripgrep, git, npm, auth, mcp_discovery, skills, providers, tool_registry, egress`.

### A.5 Server protocol (READ in `acpRouteTable.ts`, `events.ts`, `DaemonClient.ts`)

- Transport: REST + SSE, or ACP JSON-RPC over HTTP or WebSocket, negotiated (`negotiateTransport.ts`); one route
  table maps REST URLs to JSON-RPC methods for both. Reconnect wrapper; ETag cache for polled reads.
- **Pull** (snapshot) methods used by the panel: `_qwen/session/artifacts` (+ `/add`, `/remove`),
  `_qwen/session/attachments`, `_qwen/session/tasks` (+ `/cancel`, `/workflow_action`), `_qwen/session/agents`,
  `_qwen/session/context`, `_qwen/session/context_usage`, `_qwen/session/shell`, `_qwen/session/btw`,
  `_qwen/workspace/env`, `_qwen/workspace/preflight`, `_qwen/workspace/mcp` (+ `tools`, `resources`, `servers/add`,
  `servers/remove`, `restart_mcp_server`, `set_tool_enabled`), `_qwen/file/{read, read_bytes, stat, list, glob,
  write, edit}`; REST git: `GET /workspace/git`, `/git/diff`, `/git/diff/file?path=`, `/git/log`,
  `/git/log/commit?sha=`, `/git/branches`, `POST /git/checkout`, `/git/branch`, `/git/push`, `/git/pull`;
  `PATCH /session/:id/metadata` (bind a PR), `POST /session/:id/prs/:n/refresh`.
- **Push** events (`DAEMON_KNOWN_EVENT_TYPE_VALUES`, `events.ts:40`): `session_update` (the transcript stream),
  `permission_request / _resolved / _already_resolved / _partial_vote / _forbidden`, `turn_complete`, `turn_error`,
  `prompt_cancelled`, `artifact_changed`, `source_changed`, `sub_session_task_changed`, `git_branch_changed`,
  `git_status_changed`, `session_metadata_updated`, `mcp_server_added / _removed / _changed / _restarted`,
  `tool_toggled`, `approval_mode_changed`, `model_switched`, `followup_suggestion`, `user_shell_command / _result`,
  `session_rewound`, `session_branched`, `session_snapshot`, `state_resync_required`, `history_truncated`,
  `replay_complete`, `session_died`, `session_closed`, `slow_client_warning`, `stream_error`.
- The pattern: **small "something changed" events + a versioned snapshot read** (`v: 1`, `revision`, `generatedAt`),
  with `state_resync_required` when the client fell behind. The panel never rebuilds its state from the
  transcript.

### A.6 What Bird should take from qwen-code

1. One list of panel sections, each hidden when empty, each a disclosure button (A.2).
2. "Changes" as *units* (uncommitted / commit / PR) with `+N −M` and a file list (A.3) — it is exactly the Claude
   "Changes" block.
3. Artifacts as records with `status: available | missing | changed` and `retention` — Bird's « Livrables » has no
   state today.
4. Tasks as a typed union with `startTime` / `runtimeMs` / `exitCode` and a cancel route.
5. Context as percentages per category + repeated reads (v1 projection), never the content.
6. Env cells that show presence, never a value.
7. Change events + snapshot reads, so a reload or a second device redraws the panel without replaying the turn.

---

## B. The Claude Code web session panel

Sources: the owner's description of the screenshot (DESCRIBED); `code.claude.com/docs/en/claude-code-on-the-web`
and `/cloud-environments.md`, fetched today (READ); the product as I know it (KNOWN).

### B.1 The six blocks

| Block | Purpose | What is on it (DESCRIBED) | Interactions one expects |
|---|---|---|---|
| **Environment** | Say where the agent runs and on what code. | Environment name + a settings gear; the repository `owner/repo` with a "+" to add another; the working branch. | Gear → the environment's settings (network level, allowed domains, variables, setup script) (READ: that is what an environment holds). "+" → attach another repository to the same session (KNOWN). Branch → copy / open on GitHub (KNOWN, not in the docs page). |
| **Context** | What the model has loaded. | Expandable. | READ: `/context` "shows what's currently in the context window", `/compact` summarises (optionally with a focus), `/clear` starts fresh in the same session; memory files appear "under **Memory files**". The block's own rows: NOT CHECKED. |
| **Connectors** | Which outside tools the session may call. | "6 connected", expandable. | List of MCP connectors with their state; enable/disable per session; sign-in when a connector needs it (READ: a session "waits for you to approve an MCP connector tool call or to sign in to an MCP server"). Connectors go "through Anthropic's servers", not through the VM's network allowlist (READ). |
| **Outputs** | Files the session produced for the person. | File list, "Show earlier files". | Open a preview, download (KNOWN). Newest first, older ones folded (DESCRIBED). |
| **Changes** | The code result and its way out. | A PR line: title, #number, `+3,976 −362`, "Mark ready"; a second line with the unpushed diff `+16,493 −400` and "Create PR" with a dropdown. | READ: "the **Changes** card … shows the lines added and removed, such as `+42 -18`. Click the line counts … to open the diff view"; in the diff view "comment on lines, then send the comments to Claude with your next message"; "Compare against" another branch; the PR's "⋯" menu has **Auto-fix** (Claude reacts to CI failures and review comments). Two honest limits stated by the docs: before a push "the list has Claude's own edits, but not changes made by commands Claude ran, such as a formatter"; after a push it lacks "changes made after the last push". "Mark ready" = draft PR → ready for review (DESCRIBED + KNOWN). Dropdown beside "Create PR": draft / other options (NOT CHECKED). |
| **Background tasks** | What still runs while the conversation goes on. | Name, elapsed time, a stop button each. | Stop one task; open its output (KNOWN). READ: a foreground command that reaches its timeout is "moved to the background instead of stopping"; after the VM is reclaimed, shell commands and subagents are not restored and "Claude Code tells Claude which commands stopped". |

Around the panel (READ): it can be hidden and shown ("Activity panel" / "Show session rail"); "Changes" can be opened
as a pane; a queued message can be taken back with ✕ and its text returns to the box; sessions are shared by link,
archived, deleted with confirmation.

### B.2 What "environment" means there (READ, `cloud-environments.md`)

- "the saved configuration that controls network access, environment variables, and setup scripts". One **Default**
  environment is created at onboarding, with **Limited** network.
- **Network levels**: None / Limited (default allowlist of package registries, GitHub, cloud SDKs while "Allow
  package managers" is checked, plus listed domains, `*.` wildcard) / Full. Outside the allowlist by design: GitHub
  (own proxy), MCP connectors (through the vendor's servers), hosts named on a network secret, the model API.
- **Environment variables**: `.env` format; "Anyone who uses the environment can read the values"; read when the
  session is created and when the VM is restored or rebuilt, not live.
- **Network secrets**: a key stored outside the sandbox, "attached to matching requests after those requests leave
  the session" by a proxy, per host; never attached to GitHub, the model API or public registries, nor during the
  setup script.
- **GitHub proxy**: the VM holds a scoped credential, the proxy swaps it for the real token; rejects branch
  deletions and non-branch pushes; serves only the repositories attached to the session.
- **Setup script**: runs as root on Ubuntu 24.04 before the agent starts; if it finishes in "roughly five minutes"
  the filesystem is snapshotted and reused; the cache "expires, after roughly two days" and is rebuilt when the
  script or the allowed hosts change; running processes are not in the snapshot.
- **Machine**: 4 vCPU, 16 GB RAM, 30 GB disk; preinstalled Python, Node 22/24, Ruby, PHP, Java, Go, Rust, C/C++,
  Docker, PostgreSQL 16, Redis 7, Chrome, git/gh/rg.
- **Lifetime**: "after a few minutes without activity, a session's VM pauses with its files saved"; a paused VM can
  be reclaimed; reopening provisions a fresh VM — restored: conversation history; not restored: running shell
  commands, subagents, session-scoped scheduled tasks. Foreground command: 2 min default, up to 10 min, then
  backgrounded.

What this gives Bird as a vocabulary: *environment = a named, saved policy (network + variables + secrets + setup),
separate from the machine that is created from it and that pauses, expires and is rebuilt*. The panel shows the
policy's name; the machine's state shows only through what survives.

---

## C. Bird today, block by block

Where Bird's pieces are today (SEEN in `qwenchat/bird-shots/52-demo-canvas-projet-1440-light.png`,
`journeys-code/out/s1-snake/t2-page.png`, `journeys-code/out/s7-python/t1-page.png`): the top bar holds a status dot,
« Livrables N » and « Empreinte ≈ x Wh »; the composer holds attach, « + Outils », a repository button, the thinking
level and the model; the right-hand **canvas** holds Aperçu / Code / Projet with a version menu and a commit chip;
the chat holds the step line (« Outil · Plan de travail · Outil › »), the « Console de Bird · ordinateur distant »
card, the queue. **There is no single place that gathers these six things**, and several exist only inside a turn.

### C.1 Environment

| | |
|---|---|
| Shown today | (1) Status dot in the top bar, 8 px, no visible label (SEEN, `bird-chat.md` "model picker · Rough"). (2) Model menu « Où Bird répond : Bird hébergé · Prêt / Bird local · bêta » (`static/model-picker.js:84-360`, SEEN `05-model-picker-1440-light.png`). (3) Repository button in the composer: « Dépôt de la conversation — Aucun dépôt / Nouveau projet / Connecter GitHub », then repo and branch pickers (`static/repo-picker.js:229` `listView`, `:297` `githubList`, `:452` `branchView`; SEEN `07-repo-picker-1440-light.png`). (4) Branch select + commit chip in the canvas's Projet tab (`static/canvas-git.js:272` `bar`, `static/canvas.js:5978` `chipOf`; SEEN `52-demo-canvas-projet`). (5) The console card's right-hand label « ordinateur distant » (`static/terminal.js:15`; SEEN `s7-python/t1-page.png`). (6) Under the preview: « Aperçu isolé : sans réseau, sans accès à Bird ni à vos données. » (`static/canvas-i18n.js:351`; SEEN `s1-snake/t2-page.png`). (7) Réglages › Outils: « Désactivé : exécuter du code demande un vrai bac à sable, absent de ce déploiement » when no runner (`bird-chat.md` "code interpreter"). |
| Data the server has | `/api/health` (`server.py`, fields near `:1416-1486`): `tools`, `tools_info` (state per tool: `run_python`, `run_command`, `file_job` on/off, `server.py:875-987`), `computer_files`, `model_choice`, `local_model`, `accounts`, `share`. Project state `POST /api/code/project/state` (`codegit_web.py:504`): files, log, branches, current branch, `github.url`, `persistent`. The runner's own `/healthz` (version, limits, `network`, `sessions`, `user`, read by `birds/harness/runner.py:229-243`) — the harness has it, **the page never receives it**. Session id derivation and TTLs are in `envs/bird-today.md` §2-§4. |
| Missing | A name for where the work runs and its policy: nothing says "Bird Runner, no network, 30 min, npm/pip off" in one sentence. No per-project or per-user environment object exists (one shared runner, defaults only; `bird-today.md` §1). No setup step, no variables, no secrets, no allowed-host list to show. No machine state (awake / asleep / rebuilt: the 30-minute wipe of the working copy is silent). The repository and branch are in the composer and in a canvas tab, not beside the conversation; with the canvas closed nothing shows them. The three modes (online / Bird local / secure) are not shown as *the environment of this conversation*. |

### C.2 Context

| | |
|---|---|
| Shown today | (1) « N document(s) en contexte » pill in the composer (`static/app.js:2290`, `static/conversation-data.js:178`; SEEN `73-live-attach-done-1440-light.png` per `bird-chat.md`). (2) Context ring beside send from 60 % of the history budget, with a popover « Conversation longue… » (`static/app.js:2222-2246` `syncContextMeter`, `static/context-note-data.js:79-97` `contextMeter`, `METER_FROM = 0.6`; SEEN in `docs/screenshots/context-meter-fr-1440-light-open.png`, not reopened today). (3) « Contexte résumé » badge on a turn (`context-note-data.js:5-22`, `:47-60`). (4) Per-answer receipt: tokens read / written / reasoning (`static/turns.js:1324-1410` `meterRows`; SEEN `85-live-usage-open-1440-dark.png`: "8 116 jetons · 7 955 lus · 161 écrits"). (5) Project page: « Consignes du projet », « Fichiers du projet » (`static/projects.js`; SEEN `115-demo-project-created` per `bird-chat.md`). (6) Knowledge bases, personal instructions (settings). |
| Data the server has | `usage` event (`backends.py:556-610` `usage_event`): `prompt_tokens`, `completion_tokens`, `reasoning_tokens`, `cached_tokens`, `tool_calls`, `bytes_fetched`, `history{dropped_turns, history_tokens_est, full_tokens_est, budget, summary, facts}` (`birds/harness/history.py:722-725`). Work loop: `mem["reads"]` = which project files were read and where (`birds/canvas/work.py:843`, `:1034-1037`), `run.report["work"] = {steps, calls, writes, runs, …}` (`work.py:1068`). The list of tools offered each step and their schemas is known at the call site. |
| Missing | No view of *what is in the window now*: system part, tool descriptions, connector tools, project files read, run output, conversation, free space. The ring appears only above 60 % and speaks of "conversation memory", not of the model's window. No list "files Bird has read in this project". No repeated-read count. No "compact now" action. No single list of the instructions in force (project instructions + personal instructions + skills + knowledge base) for this conversation. `bird-chat.md` defect 10 (8 000–17 800 tokens read for a one-line question) is invisible to the person except as one number in the receipt. |

### C.3 Connectors

| | |
|---|---|
| Shown today | (1) Réglages › Modèle › Connecteurs: list of the person's MCP connectors or the empty sentence (`static/connectors.js:319` `connectorsPanel`; SEEN `connectors-shots/desk-6-settings-connectors.png`, with the literal `false` of defect 5). (2) In-chat connector card on « ajoute le connecteur … »: candidate, facts, token or OAuth sheet (`connectors.js:119`, `:190`, `:232`, `:281`; shots `connectors-shots/desk-2…desk-5`, listed, not reopened). (3) Bird AI Studio › Serveurs MCP (`static/studio-connectors.js`, `studio.js`). (4) GitHub connection inside the repository picker and the publish dialog (`repo-picker.js:389` `tokenView`, `canvas-git.js:724` `connectStep`). (5) « Outils disponibles » list in settings (~48 tools with state). |
| Data the server has | `GET/POST /api/connectors`, `/api/connectors/connect`, `/api/connectors/oauth/start|callback`, `/api/connectors/{cid}` (`studio/chat_connectors.py`); Studio: `/api/studio/connectors`, `/api/studio/mcp/connect`, `/api/studio/servers/{id}`; a `connectors` event each turn: "tool labels, refreshed sealed values, who is away" (`static/app.js:3569`); a `studio` event (agent, skills loaded, tool labels) (`app.js:3572`); secrets sealed AES-256-GCM bound to owner + server URL (`birds/web/studio/seal.py`). |
| Missing | No count or list *for this conversation* ("3 connectés" with state: connected / needs sign-in / away). No per-conversation on/off (`bird-chat.md`: "no per-conversation tool toggles"). No connector catalogue. GitHub is a separate flow, not listed with the others. Nothing says which connector tools were actually called in this conversation. |

### C.4 Outputs

| | |
|---|---|
| Shown today | « Livrables N » chip in the top bar, opening a dialog: canvas artefacts (deck, doc, code, sheet, page) with kind badge and version count, drafted mails, other files, newest first, each with Open / download / « voir l'échange » (`static/index.html:94`, `:258`; `static/app.js:5016-5051` `allDeliverables`, `:5053` `openDeliverables`; agent files `static/agents.js:1439` `deliverablesOf`; SEEN the chip in `52-demo-canvas-projet` and `s7-python/t1-page.png`). Per turn: the artefact card « Mon café · Code · Version 1 · 4 fichiers, 844 lignes · Affiché · .zip » (SEEN). Files a run produced: on the console card (`static/terminal.js:389` `files`, pictures). |
| Data the server has | Canvas versions live **in the browser** (`conv.canvas.list[aid].versions`, saved by `saveConv`, `app.js:3712`); code projects on the server (git store, `codegit_store.py`); export endpoints `/api/canvas/export`, `/api/code/project/export` (zip, bundle), `/api/office`, `/api/workbook/export`; `agent_deliverable` events (`app.js:3725`); runner files fetched with `/v1/file` (plain name, 20 MB, `bird-today.md` §2). |
| Missing | It is a modal behind a chip, hidden when the count is 0 and truncated to "Livr… 1" when sidebar and canvas are both open (`bird-chat.md` defect 8). No state per output (still there / changed since / expired) — a runner file disappears with the 30-minute session and the list cannot say so. Files generated by a command inside a project never come back (one-way sync, `bird-today.md` §2), so a built `dist/` or an edited `.docx` in a project is not an output at all. No size, no "produced by which step". No "earlier files" folding. Outputs of a conversation are not on the server for a second device unless the project is a git project. |

### C.5 Changes

| | |
|---|---|
| Shown today | The strongest block. Canvas header: version menu `v3 ⌄` (`static/canvas.js:2260` `versionMenu`, `:2277`), « Modifications » toggle that shows the diff against the previous version (`canvas-i18n.js:41`, `static/canvas-compare.js:121-163` `lineDiff`, `compareFiles`; documents: `canvas-docdiff.js`), a line `v3  index.html +40 −2` (SEEN `s1-snake/t2-page.png`), commit chip `c85a0fa`. Projet tab (`static/canvas-git.js`): branch select and « Nouvelle branche » (`:272`, `:349`), « Fichiers N / Historique N » (`:222`, `:389`, `:461`), a commit's diff with `M style.css +1 −1` and hunks (`:505`; SEEN `docs/screenshots/code-git-2026-12-10/project-diff-desktop-light.png`), « Restaurer » (`:580`), export .zip / bundle, import (`:614`), and « Publier sur GitHub »: connect → target (new or existing repo, private, branch `bird/<subject>`, **« Ouvrir une pull request vers » base**) → signed confirmation card → done with « Voir la pull request » (`:701-890`, `canvas-git-data.js:118`, `:222-248`). In the chat: « Fichiers modifiés : index.html +40 −2 (1 version enregistrée) » and an « Annule ce tour » chip (SEEN). |
| Data the server has | `POST /api/code/project/{state, files, commit, diff, restore, branch, export, import, new, config}` (`codegit_web.py:479-673`), `/api/code/github/{connect, repos, branches, attach, prepare, publish, oauth/*}` (`:738-968`); publish verifies a signed card against head, target and digest (`codegit_web.py:883-900`); `codegit_github.py:158-185` `ensure_branch`, `push`, `create_pull_request` (returns the PR URL); a `project` event at the end of a work turn `{id, head}` (`canvas_work.py:1297-1304`); one commit per write, `project_undo`. |
| Missing | No **summary line outside the canvas**: "3 versions · +212 −14 depuis le début de la conversation" / "non publié: +40 −2". Totals per conversation or since the last publish are not computed (per-commit only). After publishing, the PR is a link in a dialog and a note « publié sur GitHub »: its number, title, state (draft/open/merged), CI and review state are not kept or shown; no "mark ready", no draft choice, no follow-up push to the same PR as a first-class action, no auto-fix. No comment-on-a-line-then-send-to-Bird. No "compare against another branch". Changes made by commands on the runner are not in any diff (same cause as C.4). Documents and decks have versions and a diff but no publish target (Drive, SharePoint) — "publish" exists for code only. |

### C.6 Background tasks

| | |
|---|---|
| Shown today | Inside the turn only: a console card tagged « arrière-plan » with its state (running / « Tâche arrêtée » / timed out) and the tail of its output (`static/terminal.js:381-384`, `:66`, `static/terminal-data.js:134-160` `bgOf`, `runState`); live output of a running command (`terminal.js:500`, `step_output`). The step line and its opened list (`static/turns.js:371` `stepRow`, `:2395-2406`); the to-do list of the work loop arrives as a step result (`codegit_tools.py:1198-1205`, `"work": {"kind": "todo"}`), shown in the step list as « Plan de travail ». The queue above the composer with « envoyer à l'agent maintenant » (steer) and read/waiting marks (`static/chatux.js:56-165`, `queue-data.js`; SEEN `29-demo-queue-1440-light.png`, with the literal `null` of defect 4). A spinner on the conversation in the sidebar. The global stop button. |
| Data the server has | `bg_task` event `{id: b+8 hex, status, exit_code, ms, out}` (`codegit_tools.py:1233`, handled `static/app.js:3673-3685`); tools `project_run` (background variant), `project_stop`, polling `bg_poll`, and **`bg_end`: "every task still running is stopped (none outlives its turn)"** (`codegit_tools.py:1148-1182`); runner `/v1/bg` start/read/stop/list, 3 running per session, 900 s each (`bird-today.md` §3). `work_steer_open` / `work_steer_seen` (`canvas_work.py:812-815`, `work.py:1476`), `POST /api/agent/steer` (`server.py:1541`). `work_continue {token, step, max}`: the signed state the page sends back to carry on after a 300 s request (`backends.py:4526`, `app.js:3700-3707`). `GET /api/chat/resume`, `POST /api/chat/cancel` (`server.py:2557`, `:2572`). |
| Missing | No list of what is running *now* with name, elapsed time and a stop button per task — the person can only stop the whole turn; the model alone can stop one task. A task cannot outlive its turn, so "a dev server that stays up while we talk" or "a long build I check later" do not exist. **The work itself continues only while the page is open**: `work_continue` is re-sent by the browser (`app.js:3700`: "sent back at once when the stream ends"); closing the tab ends a long job — the opposite of "the session keeps running after you close your laptop". No elapsed time on the turn's work, no "step 7 of 40" outside the folded step line, no to-do strip above the composer. No scheduled tasks in a conversation. |

---

## D. Summary table

| Block | Bird has | Server data ready | Main gap |
|---|---|---|---|
| Environment | repo/branch pickers, « ordinateur distant », « aperçu isolé », model location menu | `/api/health` tool states, project state, runner `/healthz` (not forwarded) | no named environment, no policy shown, no machine state, nothing outside composer/canvas |
| Context | documents pill, ring ≥ 60 %, « contexte résumé », token receipt | `usage.history`, `mem["reads"]`, tool list per step | no breakdown by category, no files-read list, no compact action |
| Connectors | settings list, in-chat connect card, Studio servers, GitHub flow | `/api/connectors*`, `connectors` and `studio` events | no per-conversation list/count/state/toggle; GitHub apart |
| Outputs | « Livrables » dialog, artefact cards, console files | canvas versions (browser), git store, export endpoints | modal not panel, no state/expiry, runner-generated files never return |
| Changes | versions, diff, history, restore, branches, publish to GitHub with PR | `/api/code/project/*`, `/api/code/github/*`, `project` event | no conversation-level `+N −M`, PR not tracked after creation, no line comments |
| Background tasks | bg console card, steps, queue + steer, global stop | `bg_task`, `/v1/bg`, `work_continue`, resume/cancel | no live list with per-task stop, tasks die with the turn, work needs the tab open |

## E. Consequences for the design (short; the design itself is another task)

1. **One panel, six disclosure sections**, empty ones hidden, built from data the harness already emits — never
   from model text (project rule). Working names FR/EN: Environnement / Environment · Contexte / Context ·
   Connecteurs / Connectors · Livrables / Outputs · Modifications / Changes · Tâches en cours / Running tasks.
   Desktop: a rail beside the chat that the canvas can replace; 360 px: a bottom sheet opened from one chip that
   replaces today's two top-bar chips (fixes defect 8).
2. **A session snapshot endpoint** (`GET /api/session/{conversation}` → `{v, environment, context, connectors,
   outputs, changes, tasks, generated_at}`) plus small change events on the existing SSE stream, on qwen's pattern
   (A.5). Today four of the six blocks can only be rebuilt by replaying a turn's events in the browser.
3. **Environment needs an object before it needs a UI**: `{id, name, mode: online | local | secure, runner:
   {present, version, network: none | packages | hosts[], session_ttl_s, run_limit_s}, repository, branch,
   variables: names only, secrets: host + name only, setup: present + last result}`. User-facing text names the
   policy ("sans réseau", "paquets npm et PyPI", "30 min d'inactivité"), never the hardware, the host or the
   provider (project rule). Values of variables and secrets never reach the page (qwen's `DaemonEnvCell`).
4. **Three things the panel would expose as broken, to fix on the server first**: files generated on the runner do
   not come back (Outputs, Changes); background tasks die with the turn and the loop needs the tab (Running tasks);
   the working copy disappears after 30 minutes with no notice (Environment). These are the Railway questions of
   the other studies.
5. **Changes**: compute `+N −M` per conversation and since last publish on the server from the git store; store
   the PR `{number, url, state, draft}` in project state after `create_pull_request`; draft-by-default with
   « Marquer prête » is one GitHub call more.
6. **Context**: adopt the v1 projection (percent per category, threshold, repeated reads) from `run.usage` and
   `mem["reads"]`; show the ring always inside the panel, keep the composer ring above 60 %.
7. Two visible bugs sit exactly in these blocks and should go with the work: literal `null` in the queue
   (`chatux.js:165`), literal `false` in Connecteurs (`connectors.js:345`).
