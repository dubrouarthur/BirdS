# Design 3 — Environments and the session panel, product first

Date: 2026-12-11. Angle: start from what the person sees and controls (panel, previews, running tasks, publish),
then derive the backend. Inputs: `bird-today.md`, `railway.md`, `panel-study.md` in this folder, plus direct reads of
the repo at `5c14593` (read only). I did not read `design-1.md` / `design-2.md` (written in parallel, other angles).

Status of the facts used here:

- Bird facts: read in the repo (file names given). `birds/canvas/work.py` and `birds/web/canvas_work.py` are being
  rewritten by other agents: this design names the contract the loop must expose, not line numbers in those files.
- Railway facts: from `railway.md`, which is built on documentation search snippets only. Nothing about Railway
  Sandboxes was run. Every Railway behaviour this design depends on is listed in § 7 step 3 as a spike to measure
  **before** code is written on top of it. Where a fallback exists, it is named.
- Nothing in this design was built or tested. Numbers for limits are proposals; costs are estimates from
  `railway.md` § 4 rates.

---

## 0. The experience in one page

What a person sees, in the order they meet it:

1. **Plain chat: nothing new on screen.** No panel, no chip. A calculation or a file conversion still runs on the
   shared isolated computer, as today.
2. **The conversation gets a project** (code, a site, a game, or Office files to edit). One chip appears in the top
   bar: `● Atelier · prêt`. It replaces today's status dot and « Livrables N ». Clicking it opens the **Session**
   panel: six sections, only those that have content.
3. **Bird works.** The chip becomes `● Atelier · 2 tâches · +212 −14`. The panel shows the environment (name,
   repository, branch, network policy in words), what is in context, connectors, files produced, changes, and tasks
   with elapsed time and a stop button each. The canvas shows the preview; the agent's own browser checks at
   360 / 768 / 1280 px appear as screenshots.
4. **The person closes the laptop.** The work goes on, inside a time budget the person chose (30 min by default,
   « Continuer » to extend). On return, the conversation shows everything that happened; an in-app mark, and an
   email if the person asked, says « Bird a terminé ».
5. **The person comes back two days later.** The environment was put away after 30 idle minutes; the panel says
   « Rangé · se rouvre en quelques secondes ». The first command rebuilds it from the project's history. Nothing
   was lost: source, versions, outputs.
6. **Publish.** In « Modifications »: `Non publié +40 −2 · Publier`, then a line per pull request with its state
   and « Marquer prête ». Same signed confirmation card as today.
7. **Settings, only for those who want them.** The gear opens the environment: network (none / packages / listed
   sites), variables, secrets, setup script, time limits. A person who never opens it gets safe defaults.

Three rules run through the whole design:

- **Every line of the panel is a fact from the harness** (broker, git store, usage counters, connector registry),
  never model text (CLAUDE.md: "les widgets viennent des résultats d'outils").
- **The panel names the policy, never the machine**: « ordinateur dédié à ce projet, paquets npm et PyPI, rangé
  après 30 min » — no provider, no size, no region name in user-facing text.
- **Git stays the source of truth.** An environment can disappear at any time without loss. This is forced by
  Railway (no pause for sandboxes) and is also the simplest thing to explain.

---

## 1. The environment model

### 1.1 Two objects, not one

| Object | What it is | Lifetime | Who sees it |
|---|---|---|---|
| **Environment** (« environnement ») | A saved **policy**: name, tool image, network rule, variables, secrets, setup script, limits, idle rule. No files, no machine. | Until deleted. Three are built in. | Named in the panel; edited behind the gear. |
| **Workspace** (« espace de travail », shown only as the environment's *state*) | One running machine created **from** an environment **for** one project: working copy, installed packages, running tasks, previews. | Minutes to hours. Rebuilt on demand from the git store. | Shown as a state word: prêt / en préparation / rangé / recréé. |

This is the vocabulary of the reference product (`panel-study.md` B.2) and it removes gap 1 of `bird-today.md`
("no environment as an object").

### 1.2 Fields of an environment

```
Environment {
  id            "env_" + 16 hex            (built-ins: "env_calcul", "env_atelier", "env_local", "env_secure")
  owner         account id | null          (null = built-in)
  name          "Atelier"                  1–40 chars, plain text
  kind          shared | dedicated | local | secure
  image         "bird-workspace:<n>"       chosen from a closed list; never free text
  network {
    mode        none | packages | hosts
    hosts       ["api.example.com", …]     exact lowercase DNS names, max 20, no wildcard, no IP
    packages    true | false               npm + PyPI through the gateway
    ask_install first | always | never     consent rule for installs
  }
  variables     { NAME: value }            non-secret, max 20, 4 kB total; names matching *KEY*, *TOKEN*, *SECRET*,
                                           *PASSWORD* are refused with a pointer to "Secrets"
  secrets       [ {name, host, header} ]   value sealed server-side, never returned (see § 3.6); max 10
  setup         "bash script"              max 100 lines × 200 bytes; runs once, result cached (§ 2.4)
  limits {
    run_budget_s        1800               active work per run before Bird pauses and asks
    command_fg_s        600                a foreground command longer than this moves to the background
    task_max_s          7200               one background task
    idle_s              1800               workspace put away after this long with nothing running
    disk_mb             5000
    tasks_max           4
  }
  rev, created_at, updated_at
}
```

What reaches the browser: everything except secret values (presence, host and name only — qwen's `DaemonEnvCell`
rule) and the image tag (shown as a label: « Outils web, Python, bureautique »).

### 1.3 Defaults for a person who never opens settings

| Built-in | When it is used (decided by harness facts, not by text rules) | Network | Lifetime | Railway object |
|---|---|---|---|---|
| **Calcul** (EN "Compute") | A run in a conversation with no project: `run_python`, `run_command`, `file_job` | none | folder kept 30 min | today's `bird-runner` service (shared) |
| **Atelier** (EN "Workshop") | The conversation has a git-backed project and the work loop runs a command, a build, a check or a document script | packages (npm, PyPI) through the gateway; first install asks, then remembered for the project | put away after 30 idle min; rebuilt from history | one Railway **Sandbox** per active project |
| **Cet ordinateur** (EN "This computer") | Bird local, when the person turns on local execution | the person's choice; default none | while Bird local runs | none |
| **Hors ligne** (EN "Offline") | Secure mode, always | none, guaranteed by the OS | while the secure session lives | none |

The model does not choose the environment and no keyword does. The harness picks it from state: *is there a
project in this conversation* and *which mode is the conversation in*. The model's tools are the same in every
environment; the capability list the harness reads from the environment decides which tools are offered (as
`/healthz` does today, `birds/harness/runner.py:229-243`).

A person can create a custom environment by duplicating Atelier (« Dupliquer et modifier »), and attach it to a
project. A project remembers its environment (`environment_id` in the project record, § 6.2).

### 1.4 Mapping onto Railway

A **new Railway project**, separate from `prolific-happiness` (which keeps SearXNG, Redis and the current runner
untouched until the end of the migration):

```
Railway project "bird-agent"
├─ environment "test"                       everything below, small, owner-only flag in Bird
└─ environment "production"
   ├─ service  bird-broker      always on. Holds the Railway token. Creates/destroys sandboxes, terminates the
   │                            workspace tunnels, serves previews on the wildcard domain, runs the egress proxy.
   ├─ service  bird-agent       always on (step 5). Runs the work loop; no Railway token.
   ├─ service  bird-runner      the shared runner (environment "Calcul"), moved here at the end.
   ├─ bucket   bird-ws          dependency caches, setup snapshots, outputs (sealed objects).
   └─ sandboxes                 one per active Atelier workspace, mode ISOLATED, created by bird-broker.
```

| Bird concept | Railway object | Note |
|---|---|---|
| Environment (policy) | none — a row in Bird's database | Railway "environments" are deployment stages (test / production), not user environments. |
| Image | a container image in an external registry (GHCR), built from `deploy/workspace/Dockerfile` | `railway.md`: images on Railway's own registry cannot boot a sandbox. Fallback: a Railway sandbox *template* built from shell instructions. |
| Workspace | one Sandbox (VM) | `ISOLATED` mode: internet through NAT, **no** private network, so two tenants never share a network. |
| Setup result / dependency cache | sealed tarball in bucket `bird-ws`; Railway *checkpoint* if the spike shows it is faster and its storage price is known | Checkpoint billing was not found in the docs. |
| Idle rule | Railway idle timeout (1–120 min on Hobby/Pro) set to the environment's `idle_s`, plus the broker's own reaper | No pause exists: put away = destroyed. |
| Tasks | named exec sessions inside the VM | They outlive the client by design. |
| Preview | broker service with a Bird-owned wildcard domain, proxied through the workspace tunnel | Not Railway's per-sandbox public domains: those need `PRIVATE` mode, which would put all tenants on one private network. |
| Cap | 50 live sandboxes per Railway environment on Hobby, 100 on Pro | Admission queue in the broker; a second Railway environment doubles the cap. |

**How Bird talks to a workspace — the tunnel.** Each workspace runs a small daemon, `birdd` (the current
`deploy/runner/runner.py`, same routes, running inside the VM). At boot it dials **out** to the broker over one
WebSocket (`wss://broker…/v1/tunnel`) with a one-time enrolment token given at creation. Commands, file transfer,
task output, preview requests and egress all travel on that tunnel. Reasons:

- no inbound port on any sandbox, no `PRIVATE` mode, no public sandbox domain;
- no dependence on Railway's HTTP exec API for each command (5-minute tokens, limits not documented);
- streaming is native, and the broker can redeploy without killing workspaces (the daemon reconnects).

Railway's own exec is then used twice per workspace: to start `birdd`, and to destroy. **Not verified**: whether a
custom image's entrypoint runs in a sandbox, and whether a detached process plus heartbeats keeps it alive as the
docs suggest. Fallback if the tunnel cannot be made reliable: drive commands through Railway's HTTP exec API from
the broker, and serve only *built* previews (§ 3.4 level 1). The panel and the API do not change in either case.

### 1.5 The same concept without Railway

| | Online | Bird local | Secure mode |
|---|---|---|---|
| Default environment | Calcul, then Atelier when a project exists | the same two, **through Bird's relay** (CLAUDE.md: Bird local keeps every online function, relay included) | **Hors ligne**, the only one |
| Optional | custom environments | **Cet ordinateur**: `birdd` on the person's PC in a rootless container (Podman or Docker if present; bubblewrap on Linux; WSL2 on Windows), files under `~/.bird/workspaces/<project>` | none |
| Network | per environment, enforced in the VM and at the broker | relay: same as online. Cet ordinateur: none by default; « paquets » uses the same gateway code locally | none: seccomp refuses `socket`/`connect` (`docs/SECURE_MODE.md` § 3.2). No install; a wheel and npm cache shipped with the installer is the only package source |
| Who runs the loop | `bird-agent` (step 5) | Bird local's own process (no 300 s limit there) | `bird-secure` |
| Preview | Bird's frame; live preview on the preview domain | the same frame; live preview on the exact loopback origin already allowed by `csp_for(local_port)` in `birds/web/server.py:85` (add it to `frame-src` in local mode only) | Bird's frame only (built files); no live server origin |
| Connectors block | as today | as today | one line: « Aucun connecteur en mode sécurisé » |
| Publish | GitHub | GitHub through the relay | export a bundle to a granted folder; no outbound path exists |
| Panel | six blocks | six blocks; Environment says « Cet ordinateur » or « Atelier (via Bird) » | six blocks; Environment says « Hors ligne · rien ne sort de cet ordinateur » |

The interface between harness and execution is one Python protocol, `birds/envs/backend.py`:
`prepare / exec / task_start / task_read / task_stop / task_list / put / get / sync_down / preview / health`, with
four implementations: `SharedRunner` (today's HTTP client, `birds/harness/runner.py`), `BrokerWorkspace`,
`LocalWorkspace`, `SecureWorkspace`. Closing gap 13 of `bird-today.md` ("three modes rule not met for execution")
is then one implementation per mode, not a redesign.

---

## 2. Workspace lifecycle

### 2.1 Where things live

| Thing | Home | Why |
|---|---|---|
| Source, history, branches, versions | Bird's git store (`birds/web/codegit_store.py`: disk or sealed archive in Supabase, Paris) | Already there, already sealed, already feeds diff / restore / publish. |
| Working copy, `node_modules`, `.venv`, build output | the workspace's disk | Fast, disposable. |
| Dependency cache per project | bucket `bird-ws`, key `cache/<project>/<lockfile-hash>-<image>.tar.zst`, sealed by the broker, 1 GB max, deleted 7 days after last use | Makes "rangé → prêt" short without trusting a platform snapshot. |
| Setup-script result | bucket `bird-ws`, key `setup/<env id>/<script+hosts hash>-<image>.tar.zst`, 2 days | Same rule as the reference product: rebuilt when script or hosts change. |
| Outputs (files the person should get) | bucket `bird-ws`, key `out/<project>/<id>`, sealed, 30 days (same TTL as the git store) + a row in `bird.ws_outputs` | Survives the workspace; listed in the panel with its state. |
| Public packages | cache inside the registry gateway on the broker (content-addressed tarballs and wheels, shared by all, 20 GB LRU) | Public content, no tenant data; cuts install time and bytes. |
| Run state and step events | Supabase (`bird.work_runs`, `bird.work_events`), sealed | Survives a redeploy of `bird-agent`; stays in Paris with the rest of the person's data. |

No Railway volume for user data: one volume per service and no replicas with volumes (`railway.md` § 3) make it a
single point of loss, and a sandbox has no volume at all.

### 2.2 Hydration (git store → workspace) and return (workspace → git store)

Today the whole tree is zipped and re-uploaded before every command, capped at 20 MB, and nothing comes back
(`birds/web/codegit_tools.py:877-892`, `bird-today.md` § 2). Replace with a two-way sync on git itself:

- **Down.** `Backend.prepare(project, head)`: Bird sends a git bundle of what the workspace lacks (full bundle at
  first, `known_head..head` afterwards; typical size: a few kB per turn). `birdd` fetches it into
  `/workspace/<project>` and checks out `head`. User code never runs git against a remote; there is none.
- **Up.** After every foreground command, at each task end, and before the workspace is put away:
  `Backend.sync_down()` returns the **delta** = files that differ from `head` under the project's ignore rules,
  as a bundle of one commit made by `birdd` with a fixed author. Bird verifies it (size, file count, paths, no
  symlink out of the tree — the checks of `birds/canvas/gitrepo.py:32-34`) and adds it to the store as a commit
  marked `origin: "command"`, message « Commande : npm run format ».
- **Ignore rules for the return**: `.gitignore` if present, plus a built-in list (`node_modules/`, `.venv/`,
  `__pycache__/`, `.cache/`, `.npm/`, `dist/` and `build/` unless tracked). Files above the per-file limit are not
  committed; they are listed in Outputs as « trop volumineux pour l'historique » with a download.
- **Limits to raise** (project rule: measure before/after): per version 25 → 100 MB, per file 2 → 20 MB for binary
  Office and asset files, import 3 MB zip → 50 MB. The Supabase archive limit (50 MB) then needs chunked archives or
  the bucket for large projects: a decision in § 8.

Result for the panel: a formatter's edits, a lockfile, a generated `.docx` all show in « Modifications ». The
reference product's docs admit that "changes made by commands" are missing from its diff before a push; Bird
would show them.

### 2.3 States of a workspace (what the Environment block says)

| State | FR | EN | Meaning |
|---|---|---|---|
| `none` | — | — | Never needed yet. Nothing shown. |
| `preparing` | En préparation… (étape : outils / projet / paquets) | Preparing… (step: tools / project / packages) | Sandbox creating, daemon enrolling, hydration, cache restore, setup script. Live step name, elapsed seconds. |
| `ready` | Prêt | Ready | Tunnel up, idle timer running. |
| `busy` | Au travail | Working | A command or task runs. Idle timer stopped. |
| `stored` | Rangé · se rouvre à la prochaine commande | Put away · reopens on the next command | Destroyed after idle. Everything is in history. |
| `rebuilt` | Recréé · les tâches en cours ont été arrêtées | Rebuilt · running tasks were stopped | Lost unexpectedly (platform, memory). One line, and the agent is told which tasks stopped. |
| `queued` | En attente d'une place (≈ n min) | Waiting for a slot (≈ n min) | Cap reached. Simple commands fall back to Calcul meanwhile. |
| `failed` | Indisponible · Réessayer | Unavailable · Retry | Creation failed three times. |

Before a workspace is put away with a task still running past `task_max_s`, the task is stopped, its output tail
saved to `bird.ws_tasks`, and the return sync runs. Five minutes before idle teardown, an open panel shows
« Rangement dans 5 min · Garder ouvert 30 min de plus » (one extension, bounded by the plan).

### 2.4 Setup script and snapshots

Order at creation: image → setup snapshot (if the environment has a script and a valid snapshot) → project →
dependency cache → ready. If no snapshot: run the script as root with the environment's network policy, 5-minute
limit, output streamed to the panel (« Préparation : script d'installation, 42 s »), then snapshot `/usr/local`,
`/opt`, `/root` deltas to the bucket. A failing script leaves the workspace usable without it and shows
« Le script d'installation a échoué (code 1) · Voir la sortie ». Secrets are never present during the script.

### 2.5 What survives what

| Event | Lost | Kept |
|---|---|---|
| Idle put-away | running dev server, in-memory state | source and every command's changes (git), outputs, dependency cache, task output tails |
| Sandbox killed by the platform | the same, plus uncommitted changes of the command in flight | everything up to the last return sync |
| `bird-broker` redeploy | open preview connections (reload works after reconnect) | workspaces keep running; daemons reconnect; tasks continue |
| `bird-agent` redeploy | the generation in flight | the run resumes from its last saved step (§ 4.3) |
| Vercel redeploy | open SSE readers (they reconnect) | everything |
| Image update | nothing at once: new workspaces use the new image; caches are keyed by image | |

### 2.6 Quotas (proposed; the plan table is the owner's decision)

| | Without account | Account | Paid |
|---|---|---|---|
| Environment | Calcul only | Atelier | Atelier + custom environments |
| Live dedicated workspaces | 0 | 1 | 3 |
| Active work per day | 15 min (as today's 900 s/h) | 2 h | 8 h |
| Run budget, max | — | 1 h | 8 h |
| Workspace disk | 500 MB | 5 GB | 10 GB |
| Background tasks | 3 × 15 min | 4 × 2 h | 8 × 8 h |
| Project history | 25 MB | 100 MB | 500 MB |

Counters live in Supabase next to the existing ones (`0001_quota_counters.sql`), not in a process's memory, so a
redeploy no longer resets them (`bird-today.md` § 4).

---

## 3. Execution

### 3.1 Commands

- One tool for the model, `project_run`, with `background: false | true`. A foreground command that reaches
  `command_fg_s` (10 min) is **moved to the background** and the model gets its task id, instead of being killed.
- Output streams as today (`step_output`), is kept on the workspace disk (not in memory) and paged
  (`task_read after=`). The tail (64 kB) is copied to `bird.ws_tasks` at the end.
- Consent stays in the harness (`birds/canvas/work.py`, the allow rule per command prefix): unchanged in principle;
  the environment adds `ask_install`. With the tab closed, a run that needs consent **waits** (§ 4.4).
- Inside the VM, user commands still run as an unprivileged user in the runner's namespaces with an empty
  environment plus the environment's non-secret variables. The VM is the wall between tenants; the namespaces are
  the wall between user code and `birdd` (which holds the tunnel).

### 3.2 Installs

- `network.mode = packages`: npm and PyPI through the gateway (the `Gate` class of `deploy/runner/runner.py`, today
  switched off). In a dedicated VM the gateway runs on the **broker** side of the tunnel and caches tarballs, so
  quotas and logs are central and a second install of the same lockfile is mostly cache.
- npm lifecycle scripts: **on** in Atelier (the VM holds one tenant and no secret; many real packages need them),
  **off** on the shared runner (as today).
- Allowed registries: `registry.npmjs.org`, `pypi.org`, `files.pythonhosted.org`. Nothing else in `packages`
  mode: no GitHub tarballs, no CDN. A project that needs one gets an explicit host in a custom environment.
- Quotas per workspace per day: 2 GB down, 5 MB up. Exceeding stops the gateway for that workspace and shows it.
- The image grows to what "complex sites and 3D games" need without any install: vite, esbuild, typescript,
  react + react-dom, three, vitest, eslint, prettier, playwright-core (already), pnpm; plus the Python and Office
  stack already in `deploy/runner/Dockerfile`. Go / Rust / Java come as optional images later, not in v1.

### 3.3 Tests

`project_run "npm test"` / `pytest -q` are ordinary commands. The harness parses nothing by regex to decide
success: exit code and output go back to the model, and the panel shows the task with its exit state. A structured
summary (passed / failed counts) is shown only when the runner's JSON reporter was used (`vitest --reporter=json`,
`pytest --json-report` if installed) — a tool result, not a guess.

### 3.4 Previews under the strict CSP — three levels

The app's CSP is `frame-src 'self'` and the server refuses every framed path but `/canvas/frame`
(`birds/web/server.py:85-97`, `birds/web/canvas_web.py:3186-3200`, `:3405`).

**Level 1 — source preview (exists).** Files bundled in the browser, shown in the sandboxed frame. Stays the
default for single-page and small multi-file work. No server needed, works in all three modes.

**Level 2 — built preview (new, covers complex sites and 3D games).** The agent runs the real build
(`vite build`) in the workspace. The output folder returns as an *artefact tree* (a zip, 50 MB max, served by
`GET /api/session/{cid}/preview/{build}` from the same origin). The page unpacks it and hands it to the existing
frame through `postMessage`, and the frame gets a **virtual file system**: its `fetch`, `XMLHttpRequest`, `Image`,
`Audio`, `<script src>`, `<link href>` and worker URLs for project-relative paths are answered from that in-memory
map (blob URLs), so three.js loaders (`GLTFLoader`, textures, audio, wasm) work. The frame CSP stays
`connect-src 'none'`: nothing touches the network. Two additions to `FRAME_CSP`, both without network reach:
`worker-src blob:` and `'wasm-unsafe-eval'` in `script-src` (physics engines). Multi-page sites navigate inside the
map (links intercepted, history shim). This is a static site's full fidelity with the current security model, and it
works in secure mode.

**Level 3 — live preview (new, for what needs a server: an API, SSR, a multiplayer game server, hot reload).**
A task that listens on a port can be opened by the person: « Ouvrir l'aperçu en direct ».

```
browser frame  ──https──>  w-<random>.<preview domain>  (bird-broker, wildcard domain owned by Bird)
                               │ checks a signed link (workspace, port, expiry 30 min, bound to the account)
                               │ then a __Host- cookie scoped to that one host
                               └──tunnel──> birdd ──> 127.0.0.1:<port> inside the task's network namespace
```

- The preview domain is **Bird's own, on a separate registrable domain** from `askbird.io` (as browsers treat
  user content domains), so a previewed page can never read or set Bird's cookies. The app CSP gains exactly one
  source: `frame-src 'self' https://*.<preview domain>`. The browser still contacts no third party: the host is
  operated by Bird. This is a deliberate, documented exception like the loopback one for Bird local.
- The gateway adds its own response CSP: `connect-src 'self'` (the page may call its own server, HTTP and
  WebSocket, nothing else), `img-src 'self' data: blob:`, `frame-ancestors https://askbird.io`, and
  `Referrer-Policy: no-referrer`. A previewed page that tries to load a font from a CDN fails visibly, with the
  same in-frame message as today. It never makes the person's browser call a third party.
- The link is private: random host, signed, expiring, account-bound; « Copier un lien de partage » is not offered
  in v1. The frame label says « Aperçu en direct · servi depuis l'environnement · privé ».
- A workspace that is put away shows « Aperçu arrêté · Relancer » (restarts the task that served it).

For the owner's stated goal (complex sites and 3D games turn by turn), level 2 is enough and ships first; level 3
is for servers and comes after.

### 3.5 Document scripts on real Office files

A document project is a git project whose files are the person's `.docx` / `.xlsx` / `.pptx` (binary, hence the
raised limits of § 2.2). One turn:

1. The model writes a script (`scripts/edit_003.py`, python-docx / openpyxl / python-pptx, all in the image) —
   a tracked file, so the edit is reproducible and reviewable.
2. `project_run "python scripts/edit_003.py"` in the workspace. No network.
3. `birdd` runs the standard check (not the model's): the file reopens with its library, LibreOffice converts it
   to PDF headless, pages are rendered to PNG at screen width. A failure is reported as a failed step.
4. The return sync commits the new binary and the script. The page images come back as an artefact.
5. The canvas shows the pages (before / after toggle from the previous version's render); « Modifications » shows
   the text diff (`static/canvas-docdiff.js`, fed by a server-side text extraction of both versions) and
   `rapport.docx v3 → v4`; « Livrables » lists the file with download.

Continuity rule of CLAUDE.md holds: each turn shows the updated document and proposes two or three next steps;
the version history is the git history.

### 3.6 Browser checks

`check_page` and `look_site` run in the workspace's own Chromium (same `check_page.cjs`, `page_probe.cjs`),
against the level-2 build or against a live port. Budgets rise in a dedicated VM: 60 s per check (15 s today),
which a 3D scene on software GL needs. Screenshots at 360 / 768 / 1280 px come back as artefacts and are shown in
the turn and linked from Outputs. `--no-sandbox` stops being a cross-tenant concern: the VM holds one tenant.

### 3.7 Isolation, egress, secrets, injection

| Boundary | Online, Atelier | Online, Calcul (today) |
|---|---|---|
| Between two people | a virtual machine each (Railway Sandbox, "fully isolated virtual machine" per its docs; the technology behind it is not verified) | namespaces in one container, one kernel |
| Between user code and Bird's daemon | unprivileged uid, mount/pid/net namespaces, empty env, 0700 folder | the same |
| Between a workspace and Bird's services | no private network (`ISOLATED`); the only link is the tunnel, authenticated, and everything arriving on it is treated as untrusted data | no private name listed for the runner |
| Session identity | `HMAC(server secret, account id ‖ project id)`; the broker issues per-call capabilities, not a shared static token | sha256 of a browser-supplied id (`birds/harness/runner.py:71-82`) — to fix in step 0 with the same HMAC |

**Egress.** Railway gives every sandbox internet through NAT with no platform control (`railway.md`). So the rule
is enforced twice inside the VM and observed once outside:

1. user code runs in a network namespace with no route; its only way out is a Unix socket to `birdd`'s proxy;
2. the proxy forwards only to the broker's egress gateway over the tunnel; the gateway applies the environment's
   policy (registries, or the listed exact hosts; public addresses only; CONNECT on 443 only; byte quotas);
3. a root-level `nftables` rule in the VM drops every packet that is not `birdd`'s tunnel;
4. the broker reads each sandbox's outbound traffic from Railway's metrics; traffic that did not go through the
   tunnel means the in-VM rules were broken: the workspace is destroyed and the event logged.

An escape to root inside the VM therefore reaches the open internet from a machine that contains one person's own
project and **no secret** — abuse (scan, spam) is the residual risk, bounded by step 4 and by lifetime.

**Secrets.** Never inside a workspace: no Railway token, no GitHub token, no Supabase key, no `BIRD_DATA_KEY`,
no connector token. Two cases:

- *GitHub*: clone, push and pull requests stay in Bird's backend (`birds/web/codegit_github.py`), as today.
- *A person's API key for a site their project calls* ("network secret"): stored sealed (AES-256-GCM, bound to
  owner + environment + host, the pattern of `birds/web/studio/seal.py`), attached by the broker's egress gateway
  **after** the request left the VM. This needs the gateway to terminate TLS for that one host with a
  per-workspace certificate authority installed in the VM. It is the last step of the plan (step 7); until then
  the Environment settings show « Secrets : bientôt » and variables refuse secret-looking names.

**Injection.** What a command prints, what a fetched page or a repository file says, is data
(`birds/harness/guard.py`). Specific rules for environments:

- the environment's policy can only be changed by the person in the settings sheet, through a signed
  confirmation card (the pattern of the publish card, `birds/web/codegit_web.py:883-900`); no tool lets the model
  change network, hosts, variables or the setup script;
- a setup script is never proposed from text found in a repository; the model may *suggest* one in its answer,
  the person pastes or accepts it in the sheet, where it is shown verbatim;
- after a file "looked like orders", every command asks again (existing rule), and with the tab closed the run
  waits;
- adding a host shows what it opens: « Le code de ce projet pourra envoyer des données à api.example.com ».

---

## 4. Long-running and background work beyond 300 s

### 4.1 What the person should get

- A piece of work is a **run** with a visible budget (« 12 min sur 30 »), not a hidden cap of 40 generations.
- Closing the tab, losing the network or switching device does not stop a run. « Arrêter » does.
- A dev server or a long build keeps running **between** turns, listed with elapsed time and a stop button.
- On return, the conversation replays what happened and the panel is current.

### 4.2 Who drives the loop — decision

| | Vercel segments re-posted by the browser (today) | Worker on Railway next to the workspaces (`bird-agent`) |
|---|---|---|
| Tab closed | work stops at the next 240 s boundary | work continues |
| State between segments | signed blob carried by the page, 320 000 chars, « LOST » beyond (`bird-today.md` § 4) | in the worker, saved per step in the database |
| Second device | sees nothing until the first finishes | reads the same event log |
| Latency to the workspace | Vercel → broker → VM on every call | same platform, one hop |
| New infrastructure | none | one always-on service (≈ 15–25 USD a month), the model endpoint's credentials on a second host |
| Risk | none new | a second place where the harness runs: version drift, more to secure |

**Recommendation: both, in order.** Steps 1–4 of the plan keep the Vercel segments (nothing new to operate, and
the panel, the workspaces and the previews already improve the product). Step 5 moves **work runs** to
`bird-agent`. Ordinary chat answers stay on Vercel for good. The loop the other agents are rebuilding must
therefore keep one property: *its whole state between two steps is a serialisable value* (messages, to-do list,
read map, counters). With that, the same loop function runs in a Vercel segment today and in the worker tomorrow.

`bird-agent` is the same Python package (`birds/`) with another entry point (`birds/agent/main.py`), deployed
from the same commit as the Vercel app (one branch for both: this also ends the three-branch drift of
`bird-today.md` § 1). It gets: the model endpoint settings, the broker capability key, and a Supabase key limited
to the `bird_runs` entry point. It does **not** get `BIRD_DATA_KEY`, connector tokens or GitHub tokens: a tool
call that needs them (a connector, a publish) is executed by the Vercel app through one signed internal route
(`POST /api/internal/tool`), so the sealed secrets keep a single home.

### 4.3 Run life cycle

```
queued → preparing (environment) → working ⇄ waiting_consent
                                     │  ⇄ paused_budget (« Continuer 30 min »)
                                     │  ⇄ waiting_user (the agent asked a question)
                                     └→ done | stopped | failed
```

- **Start.** `POST /api/chat` on Vercel recognises a work turn (project + work loop, as today), creates the run
  (`bird.work_runs`), hands it to `bird-agent` and immediately streams its events back. The response carries
  `X-Bird-Run`.
- **Stream.** The page reads `GET /api/work/stream?run=…&after=n` on **the same origin** (Vercel proxies the
  worker's stream; no CSP change). Each connection lasts at most 270 s and ends with a `reconnect` frame; the
  page reconnects with `after=n`. This is `docs/RESUME.md`'s mechanism with the frames kept by the worker instead
  of one Vercel instance's memory — which also removes `turn_gone` for work runs.
- **Event log.** Token deltas stay in the worker's memory for live readers. Step-level frames (tool start, tool
  result, text coalesced per second, panel change events) are appended sealed to `bird.work_events`, kept 7 days.
  A late reader or a second device replays from the log.
- **Checkpoint.** After each tool result the run's state is saved sealed in `bird.work_runs.state` with a lease
  (`lease_until`, renewed every 20 s). After a worker restart, runs whose lease expired are claimed and continue.
  A tool call that was in flight is not replayed: the model receives « résultat inconnu : l'exécution a été
  interrompue » and checks the state itself (`git status`, the task list).
- **Budget.** Replaces the per-turn caps of `birds/canvas/work.py:362-368` for work runs: active minutes
  (generation + commands; waiting on a person does not count), output tokens, and a stall rule (three steps with
  no new write, command or passing check → the run pauses and asks). At the budget: `paused_budget` with
  « Continuer 30 min » / « Terminer ici »; nothing is lost either way.
- **Stop.** `POST /api/work/{run}/stop`: generation cancelled, foreground command killed, return sync run, state
  `stopped`. Background tasks keep running unless the person chooses « Tout arrêter » (they are in the panel).
- **Energy rule.** `docs/RESUME.md` stops a turn nobody reads after 45 s. That stays true for chat answers. A
  work run is different by explicit choice: the first time a run would outlive its reader, Bird asks once
  « Continuer quand la page est fermée ? » (remembered per account; default yes for signed-in people, no without
  account, where nobody could be notified).

### 4.4 Consent and questions while the person is away

A run that needs consent (an install with `ask_install: always`, a command after a suspicious file, a publish)
goes to `waiting_consent`, stops spending, and notifies. It waits 24 h, then ends as `stopped` with the reason.
The consent card is the same one, rendered when the person opens the conversation. Nothing is auto-approved
because nobody is there.

### 4.5 Notifications

| Channel | When | Note |
|---|---|---|
| In the app | always: a dot on the conversation in the sidebar, the top-bar chip state, the tab title « (1) Bird » | from the session snapshot, no new permission |
| Email | opt-in per account (« M'écrire quand un travail de fond se termine ou m'attend ») | title of the conversation and state only; no content of the work in the mail |
| Web Push | later, owner's decision | a push travels through the browser vendor's service; payload encrypted, still a disclosure to document |

### 4.6 Background tasks across turns

Tasks belong to the **workspace**, not to the turn. `bg_end` ("none outlives its turn",
`birds/web/codegit_tools.py:1148-1182`) is replaced by: tasks the model started for a check are stopped by the
model or at `task_max_s`; tasks the person pinned (« Garder ») or that serve an open preview live until the
workspace is put away. Each task has a row in `bird.ws_tasks`: `{id, name, command, kind: command | server |
watch | check, status, started_at, ended_at, exit_code, port, tail}`. `name` is given by the tool call
(`project_run … name="serveur de dev"`), validated as plain text; the command itself is always shown beside it.

---

## 5. The session panel

### 5.1 Where it sits, without clutter

- **One entry point**: a chip in the top bar (`<header class="top">`, `birds/web/static/index.html:83`), at the
  place of today's status dot and « Livrables N » (both removed; this also fixes the truncated « Livr… 1 »).
- **The chip is absent in a plain chat** (no project, no output, no task, no connector used). The interface of a
  simple question stays as bare as today.
- **Chip content**, most important first, shortened from the right: state dot + environment name, running tasks,
  unpublished changes. `● Atelier · 2 tâches · +212 −14`. At 360 px: `● 2 · +212` with the full text as
  accessible name.
- **Desktop ≥ 1280 px**: the panel is a right rail, 320 px, pushing the chat (not covering it). With the canvas
  open and less than 1600 px available, the rail overlays the canvas's right edge instead of adding a fourth
  column; Escape or the chip closes it. It is not modal: the chat stays usable.
- **900–1279 px**: a right drawer over the content, 340 px.
- **< 640 px** (the code base's main breakpoint): a bottom sheet, 92 % of the height, drag handle, sections as an
  accordion with one open at a time, 44 px targets, safe-area padding. The sheet is modal there (focus trap,
  `aria-modal`), as the screen has no room for two things.
- **It opens by itself once**: the first time Bird starts working on a project in a conversation, on desktop only.
  If the person closes it, it never reopens by itself (preference stored with the account).
- Empty sections are **not drawn**. Each section header is a `<button aria-expanded aria-controls>` with a
  one-line summary visible when collapsed, so the collapsed panel is itself a useful summary.
- Changes are announced politely (`aria-live="polite"` on the chip's accessible name only, not on every row).
  Colour never carries a state alone: each state has a word and an icon. Light and dark from the existing tokens.

```
Desktop rail (320 px)                         360 px sheet (collapsed sections)
┌────────────────────────────────┐            ┌──────────────────────────────┐
│ Session                    ✕   │            │ ▁▁▁                           │
├────────────────────────────────┤            │ Session                    ✕ │
│ ▾ Environnement             ⚙ │            ├──────────────────────────────┤
│   ● Atelier · Prêt             │            │ ▸ Environnement  Atelier·Prêt │
│   ⌂ mon-cafe            ＋     │            │ ▸ Contexte            38 %    │
│   ⑂ bird/menu-du-jour    ⌄     │            │ ▸ Connecteurs    3 connectés  │
│   Réseau : paquets npm et PyPI │            │ ▸ Livrables       4 fichiers  │
│   Rangé après 30 min sans      │            │ ▾ Modifications   +212 −14    │
│   activité                     │            │   Non publié  +40 −2          │
│ ▸ Contexte               38 %  │            │   [ Publier ⌄ ]               │
│ ▸ Connecteurs     3 connectés  │            │   PR #12 Menu du jour         │
│ ▾ Livrables                    │            │   Brouillon · +172 −12        │
│   index.html        à l'instant│            │   [ Marquer prête ]           │
│   capture-360.png     il y a 2m│            │ ▸ Tâches de fond   2 en cours │
│   Afficher les précédents (6)  │            └──────────────────────────────┘
│ ▾ Modifications                │
│   PR #12 Menu du jour          │
│   Brouillon · +172 −12         │
│              [ Marquer prête ] │
│   Non publié  +40 −2           │
│              [ Publier ⌄ ]     │
│ ▾ Tâches de fond               │
│   ◌ serveur de dev   12:04  ■  │
│   ◌ npm test          0:41  ■  │
│   Travail en cours 12/30 min   │
└────────────────────────────────┘
```

### 5.2 Block 1 — Environnement / Environment

| Row | Content | Interaction |
|---|---|---|
| Name + state | `● Atelier · Prêt` (states of § 2.3; during preparation the live step and seconds) | Gear → settings sheet (§ 5.8). In a mode with a fixed environment the gear shows the policy read-only. |
| Mode line (only when not plain online) | « Bird local · exécution via Bird » / « Cet ordinateur » / « Mode sécurisé · rien ne sort de cet ordinateur » | — |
| Repository | project name; if attached to GitHub: `owner/repo` and a small link icon (opens GitHub in a new tab: a navigation by the person, not a request by the page) | Click → today's repository picker (`static/repo-picker.js`, `listView`), moved here from the composer. `＋` → attach a second project, read-only reference under `/workspace/<name>` (step 7; hidden before). |
| Branch | current branch, `⌄` | Picker with « Nouvelle branche » (today's `canvas-git.js` `bar`, same data). Words when relevant: « 2 versions non publiées », « en retard de 3 sur main ». |
| Network | « Sans réseau » / « Paquets npm et PyPI » / « Paquets + 2 sites autorisés » | Click → the list of hosts and today's counters (« 14 téléchargements, 38 Mo »). |
| Lifetime | « Rangé après 30 min sans activité » ; when under 5 min: « Rangement dans 4 min · Garder ouvert » | Button extends once. |
| Setup (only if a script exists) | « Script d'installation : réussi il y a 2 h » / « échoué · Voir » | Opens the script's output. |

Empty state (project exists, nothing ran yet): `Atelier · se prépare à la première commande`.
Without a project: the block shows one row, `Calcul · sans réseau · fichiers gardés 30 min`, and only if a run
happened in this conversation.

EN labels: Environment · Ready / Preparing… / Working / Put away · reopens on the next command / Rebuilt ·
running tasks were stopped / Waiting for a slot / Unavailable · Retry · Repository · Branch · New branch ·
Network: none / npm and PyPI packages / packages + 2 allowed sites · Put away after 30 min without activity ·
Keep open · Setup script: succeeded 2 h ago / failed · View.

### 5.3 Block 2 — Contexte / Context

Collapsed summary: a small ring + `38 %` (share of the model's window in use). Expanded:

| Row | Content | Source |
|---|---|---|
| Bar by category | Consignes et outils · Connecteurs · Fichiers du projet lus · Résultats de commandes · Conversation · Libre — percentages only | the loop's usage projection (`usage_event` in `birds/web/backends.py`, plus per-category estimates the loop computes when it assembles the prompt) |
| Consignes en vigueur | « Consignes du projet », « Vos consignes », skills loaded, knowledge base — names, each opening its editor | project and personal settings |
| Documents | « 3 documents en contexte » with names (today's composer pill moves here; the pill stays in the composer while attaching) | `static/conversation-data.js` data |
| Fichiers lus par Bird | path, « lignes 1–120 », « lu 3 fois » when repeated; folded after 8 | the loop's read map (`mem["reads"]` today) |
| Résumé | « Le début de la conversation est résumé » + « Voir le résumé » when history was compacted | `usage.history.summary` |
| Action | « Résumer maintenant » (disabled with its reason while a run is working); shown from 50 % | new `POST /api/session/{cid}/compact` |

Never any content of the context here — names, counts and percentages. The composer's ring stays, from 60 %, and
now opens this block. Empty state: block hidden under 5 % with no file and no document.

EN: Context · Instructions and tools · Connectors · Project files read · Command results · Conversation · Free ·
Instructions in force · 3 documents in context · Files Bird has read · read 3 times · The start of the
conversation is summarised · View summary · Summarise now.

### 5.4 Block 3 — Connecteurs / Connectors

Collapsed: « 3 connectés » (or « 2 connectés · 1 à reconnecter »). Expanded, one row per connector available to
this conversation, **GitHub included as a row like the others**:

| Element | Content |
|---|---|
| Name + state | « Connecté » / « À reconnecter » (button opens today's sheet from `static/connectors.js`) / « Indisponible » |
| Use | « utilisé 4 fois dans cette conversation » — counted from tool results, not from text |
| Switch | on/off **for this conversation** (`role="switch"`); off removes the connector's tools from the next step's tool list |
| Footer | « Ajouter un connecteur » → Réglages › Connecteurs |

Connector calls never go through a workspace's network: they are made by Bird's server (as today), so the
environment's network policy and the connectors are independent, and the block says so in one line at the bottom:
« Les connecteurs passent par Bird, pas par l'environnement. » Empty state: block hidden when the person has no
connector; in secure mode a single line (§ 1.5). The literal `false` of `connectors.js:345` is fixed with this
work.

EN: Connectors · 3 connected · Reconnect · Unavailable · used 4 times in this conversation · Add a connector ·
Connectors go through Bird, not through the environment.

### 5.5 Block 4 — Livrables / Outputs

Collapsed: « 4 fichiers ». Expanded: newest first, five rows, then « Afficher les précédents (6) ».

| Element | Content |
|---|---|
| Icon + name | by kind (page, document, sheet, deck, image, archive, capture) |
| Second line | « v4 · il y a 2 min · 48 ko » and a state when not plain: « modifié depuis » (a newer version exists) · « expire dans 3 j » · « expiré » (greyed, offers « Régénérer » when the project still has the script or source) · « trop volumineux pour l'historique » |
| Click | opens it in the canvas (page, doc, sheet, deck, image) |
| Row menu | Télécharger · Voir l'échange (scrolls to the turn that produced it) · Voir les versions |
| Footer | « Tout télécharger (.zip) » |

What counts as an output — decided by the harness: (1) canvas artefacts (as in `allDeliverables`,
`static/app.js:5016`); (2) files a command wrote under `bird_out/`; (3) Office / PDF files changed by a document
script; (4) the agent's check screenshots (folded under one row « Captures de vérification (6) »); (5) build
previews. Each has a row in `bird.ws_outputs` when the person has an account, so a second device lists them.
The « Livrables » dialog (`openDeliverables`) is retired; its list code feeds this block.

EN: Outputs · 4 files · Show earlier files (6) · changed since · expires in 3 days · expired · Regenerate · too
large for the history · Download · Go to the exchange · View versions · Download all (.zip).

### 5.6 Block 5 — Modifications / Changes

Collapsed: `+212 −14` (all changes of this conversation). Expanded, a list of **units** (qwen's model):

| Unit | Line | Actions |
|---|---|---|
| Pull request (one per PR opened from this project) | « PR #12 · Menu du jour » · state word (Brouillon / Ouverte / Fusionnée / Fermée) · `+172 −12` · when known: « Vérifications : 2 réussies, 1 en échec » | « Marquer prête » on a draft · « Mettre à jour » when unpublished changes exist on its branch · « Voir sur GitHub » · on failing checks: « Demander à Bird de corriger » (puts a prepared message in the composer; the person sends it) |
| Unpublished | « Non publié » · `+40 −2` · « 2 versions » | « Publier ⌄ »: Publier sur la branche · Ouvrir une pull request (brouillon par défaut) · Exporter (.zip, bundle). Each goes through today's signed confirmation card. |
| Versions | « 7 versions dans cette conversation » | opens the canvas's Projet › Historique (`static/canvas-git.js`) |
| By origin (only when commands changed files) | « dont 3 fichiers modifiés par des commandes » | filters the diff |

Clicking any `+N −M` opens the diff in the canvas (today's « Modifications » view), with two additions: « Comparer
avec » (another branch or version) and **line comments**: select a line, write a note, « Ajouter au prochain
message » — notes gather in a chip above the composer and are sent as structured data with the next message.

For documents the units are versions (« rapport.docx · v3 → v4 · 2 paragraphes modifiés »), with « Publier »
hidden until a document destination exists (a connector that can write; outside this design).

Server additions: totals per conversation and since last publish computed from the git store; the PR record
`{number, url, title, state, draft, branch, checks}` kept in the project after `create_pull_request`
(`birds/web/codegit_github.py:181`), refreshed when the block opens and at most once a minute while open (server
side, through the egress guard; the browser never calls GitHub).

Empty state: block hidden until the first version. EN: Changes · Draft / Open / Merged / Closed · Mark ready ·
Update · View on GitHub · Checks: 2 passed, 1 failed · Ask Bird to fix · Unpublished · Publish · Push to the
branch · Open a pull request (draft by default) · Export · 7 versions in this conversation · of which 3 files
changed by commands · Compare with · Add to the next message.

### 5.7 Block 6 — Tâches de fond / Background tasks

Collapsed: « 2 en cours ». Expanded:

| Row | Content | Interaction |
|---|---|---|
| The run itself (when one is working) | « Travail en cours · étape 7 · 12 min sur 30 » with a thin progress bar on the budget; the to-do's current item under it | « Arrêter » · « +30 min » · click → scrolls to the live turn |
| One row per task | icon by kind (commande / serveur / surveillance / vérification) · name · the command in small monospace, one line · elapsed time `12:04` ticking · state word when not running (Terminée · code 0 / Échec · code 1 / Arrêtée / Interrompue) | `■` stop (confirm only for a task serving an open preview) · click → opens the output in the console card (`static/terminal.js`), live · for a server: « Ouvrir l'aperçu » · « Garder » pin |
| Waiting | « Bird attend votre accord » / « Bird vous a posé une question » | click → the card in the conversation |
| Queue | messages waiting, as today (`static/chatux.js`), with ✕ to take one back | fixes the literal `null` of `chatux.js:165` |
| Finished, last hour | folded: « 3 terminées » | open output tail |

The elapsed time is computed in the page from `started_at` (no polling to tick a clock). The chip's dot and the
rows' spinners use one predicate (`isRunning(task)`), so the chip can never announce a task the panel shows as
finished. Empty state: block hidden. EN: Background tasks · 2 running · Work in progress · step 7 · 12 of
30 min · Stop · +30 min · Done · exit 0 / Failed · exit 1 / Stopped / Interrupted · Open preview · Keep · Bird is
waiting for your approval · Bird asked you a question · 3 finished.

### 5.8 The environment settings sheet (behind the gear)

One sheet, five short groups, each with a sentence that says what it does. Saved through a confirmation card that
lists the change in words (« Autoriser api.example.com pour l'environnement Atelier-API, utilisé par 2 projets »).

1. **Nom** and « Dupliquer » (built-ins are read-only; « Dupliquer et modifier » creates a custom one).
2. **Réseau**: three radio choices — Aucun · Paquets (npm, PyPI) · Paquets et sites autorisés (a list editor,
   exact names, 20 max). There is no « tout Internet » choice.
3. **Variables** (non secrètes): name/value rows. **Secrets**: name, site, header; the value field is write-only
   and shows « défini le 11/12 · •••• » afterwards (the display rule of `birds/web/vault.py`).
4. **Script d'installation**: a plain text area, the 100-line limit shown, last result and « Relancer ».
5. **Durées**: budget of a run (30 min · 1 h · 3 h · jusqu'à 8 h, by plan), rangement (15 · 30 · 60 · 120 min).

At 360 px the sheet is full screen with the same groups as an accordion.

### 5.9 Server endpoints and events the panel needs

**Snapshot, one read rebuilds the whole panel** (reload, second device, late open):

```
GET /api/session/{cid}                 → 200, ETag = rev
{
  "v": 1, "rev": 412, "generated_at": "…",
  "environment": { "id", "name", "kind", "mode": "online|local|secure", "state", "step", "since",
                   "network": {"mode", "hosts": n, "packages": bool, "used": {"requests", "bytes"}},
                   "idle_s", "stores_at", "setup": {"present", "last": "ok|failed|none", "at"},
                   "repository": {"project", "name", "github": "owner/repo"|null}, "branch", "behind", "editable" },
  "context":     { "used_pct", "categories": [{"type","pct"}], "instructions": [{"kind","name"}],
                   "documents": [{"name"}], "reads": [{"path","ranges","count"}], "summarised": bool,
                   "can_compact": bool, "estimated": bool },
  "connectors":  [ {"id","name","state":"connected|signin|away","enabled":bool,"calls":n} ],
  "outputs":     { "total": n, "items": [{"id","kind","name","version","size","at","state","turn"}] },
  "changes":     { "total": {"add","del"}, "units": [ {"kind":"pr","number","title","state","draft","add","del",
                   "checks":{…},"url"}, {"kind":"unpublished","add","del","versions":n} ], "by_command": n },
  "tasks":       { "run": {"id","state","step","spent_s","budget_s","todo"}|null,
                   "items": [{"id","name","kind","command","status","started_at","ended_at","exit_code","port",
                              "pinned"}], "waiting": "consent|question"|null }
}
```

**Change events**, small, on the stream the page already reads (`/api/chat` SSE, then `/api/work/stream`):
`{"type":"session","part":"tasks|changes|outputs|environment|context|connectors","rev":413}`. On an event the
page re-reads the snapshot with `If-None-Match` (cheap, and it cannot drift). When no stream is open and the panel
is open with something running, the page polls the snapshot every 5 s; otherwise never. `rev` going backwards or a
gap after a reconnect triggers a full read (qwen's `state_resync_required`).

**Actions**:

| Route | Does |
|---|---|
| `POST /api/session/{cid}/tasks/{id}/stop` · `/pin` | stop or pin one task |
| `GET /api/session/{cid}/tasks/{id}/output?after=` | paged output for the console card |
| `POST /api/session/{cid}/environment/keep` | extend the idle timer once |
| `POST /api/session/{cid}/connectors/{id}` `{enabled}` | per-conversation switch |
| `POST /api/session/{cid}/compact` | summarise now |
| `POST /api/session/{cid}/preview` `{task|build}` → `{url, expires}` | signed preview link (level 2 path or level 3 host) |
| `GET /api/session/{cid}/outputs/{id}` | download (sealed object opened server-side) |
| `POST /api/code/github/pr/{n}/ready` · `/refresh` | mark ready; refresh state |
| `GET /api/code/project/changes?scope=conversation|unpublished` | totals and file list |

Access follows the project's rule today (possession of the project token, `state(store, token, repo)` in
`birds/web/codegit_web.py:207`), plus the account when signed in. Every route sits behind `guard_request`,
`check_access` and `rate_allow` like the routes registered in `codegit_web.register`.

**Front-end files** (the repo's four-file pattern): `static/session-panel.js` (rendering), `session-panel-data.js`
(pure functions: chip text, section summaries, `isRunning`, elapsed format — unit-tested), `session-panel-i18n.js`
(FR and EN strings side by side), `session-panel.css`; `static/env-settings.js` + `-data` + `-i18n` + `.css` for
the sheet. Existing pieces are reused, not copied: repository and branch pickers, the diff view, the console
card, the connector sheet.
