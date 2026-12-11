# Design 2 — Environments and the session panel, simplicity first

Date: 2026-12-11. Repo read at `8124a3c` (read only; nothing changed in the repo, on Railway, Vercel or Supabase).
Inputs: `bird-today.md`, `railway.md`, `panel-study.md` (same folder), plus the files named below.
Angle: the smallest change from what is deployed today that still gives long work on a real code base, at the
lowest running cost. Every number marked *(to measure)* or *(not verified)* is exactly that.

Railway facts added by four documentation searches today (snippets only, as in study 2):
- "After 30 days pass or the $5 is spent, the trial ends and your services stop" (pricing/free-plan#trial). The
  workspace is on `trial`, period ending 2026-12-11 23:59 UTC (study 1). **This comes before everything else.**
- Trial and Hobby can deploy services in US, Europe and Southeast Asia regions (platform/railway-metal#why).
- Volumes are billed per GB per minute; the rate did not come through. Deployment teardown has an "overlap" and a
  "draining" setting; their values did not come through.

---

## 0. The design in one page

The owner's word « environnements » covers two different things. This design keeps them apart:

| | What it is | Who sees it |
|---|---|---|
| **Railway environments** | `production` and a new `staging`: two copies of Bird's own services | the owner, never a user |
| **Bird environments** | a named, saved policy (network, variables, setup, limits) under which the agent's commands run for one project | the person, in the panel |

Seven decisions:

1. **Keep one runner code base and its HTTP contract** (`deploy/runner/runner.py`, routes `/v1/exec`, `/v1/files`,
   `/v1/file`, `/v1/bg`, `/v1/check-page`). Deploy the same image as **two services**: `bird-runner` (chat-level
   runs, as today, no network) and `bird-work` (project work: package gate on, longer limits, more memory). No
   Railway Sandboxes, no service per project, no replica pool in this design. Sandboxes stay the documented exit
   (section 8.3) behind the same contract.
2. **An environment is a record in Bird, not a machine.** The harness turns it into the parameters of each runner
   call. A person who never opens settings gets one built-in environment, « Standard ».
3. **Git stays the only source of truth.** The runner's working copy is a cache. Three changes to
   `birds/web/codegit_tools.py` fix today's gaps without any new storage: a session id bound to the owner and the
   project, a delta upload, and a **harvest** that brings generated files back as a commit.
4. **No volume at first.** Paid plans give 100 GB of ephemeral disk per deployment (study 2). A redeploy loses
   `node_modules` and running tasks, never work. A volume is added only if the measured reinstall time hurts.
5. **The agent loop stays on Vercel, in chained segments** (what exists: 240 s segments, `work_continue`). Two
   additions: the paused state is kept on the server (sealed, short-lived) instead of travelling through the
   browser, and a 150-line **driver** service on Railway re-posts the continuation when the tab is closed.
   The loop is not moved to Railway.
6. **Previews stay inside Bird's own sandboxed frame.** A built site (`dist/`) comes back through the harvest and
   is shown by the existing viewer. Nothing is served from a Railway domain to the browser, so the CSP is unchanged.
7. **One panel, six blocks**, opened from one chip in the top bar that replaces « Livrables N ». It is filled from
   one snapshot endpoint and from what the page already holds; never from model text.

What this design does **not** give, said plainly: a VM boundary between users (still one shared kernel), a live
URL for a server-side app, WebSocket previews, per-environment secrets inside the machine. Each has a stated
reason and a later path.

---

## 1. The environment model

### 1.1 The object

```
Environment {
  id            "std" | "env_<16 hex>"
  name          "Standard" | the person's name for it (≤ 40 chars)
  mode          "online" | "local" | "secure"          # where Bird itself runs
  place         "shared" | "own_container" | "none"    # where commands run (never a provider or machine name)
  network       "none" | "packages" | "hosts"
  hosts[]       exact host names, 443 only (used when network = "hosts"; ≤ 10)
  variables{}   non-secret NAME=value pairs (≤ 20, names [A-Z_][A-Z0-9_]*, values ≤ 500 chars)
  secrets       []   # always empty in this design: see 1.5
  setup         {script (≤ 4 000 chars), hash, last: {ok, at, seconds, tail}}
  limits        {command_s, task_s, run_minutes, disk_mb, idle_minutes}   # from the tier, not editable by the person
  toolchain     {id: "bird-work-10", summary: ["Node", "Python", "LibreOffice", "Chromium"…]}   # from /healthz
}
Workspace {            # the working copy on the runner: a cache, shown as a state, never promised
  state         "absent" | "preparing" | "ready" | "reset"
  head          commit the working copy matches
  used_mb, idle_expires_at, setup_done
}
```

The record never holds: a token, a host of Bird's infrastructure, a machine size, a location. The panel text is
built from `network`, `limits` and `state` only (project rule: no hardware, no "where it runs").

### 1.2 Defaults for a person who never opens settings

- Environment « Standard »: `network: "none"`, no variable, no setup, idle 30 minutes for a chat, 24 hours for a
  project.
- The first time the agent wants `npm install` or `pip install`, the existing consent step (`WorkPolicy.confirm`,
  `birds/canvas/work.py:396-408`, installs always ask) shows one card: « Bird veut installer des paquets (npm,
  PyPI). Autoriser pour ce projet ? ». Accepting sets `network: "packages"` **on the project's environment** and is
  remembered. That is the only setting most people will ever touch, and they touch it from the chat.
- Visitors without an account stay on `bird-runner` with `network: "none"`: no package gate, no long runs, no
  background continuation. Project work on `bird-work` needs an account (fewer strangers on the shared kernel,
  and an owner to bind quotas to).

### 1.3 Where the record lives

- Built-in « Standard »: code only (`birds/web/environments.py`, new), no row.
- Per-project choices (network level, hosts, variables, setup): in the project's metadata in the git store, next
  to `{"kind": "canvas"}` (`store.new`, `codegit_store.py:487`; `store.meta` / `store.write_meta`, `:510-528`: the
  project's `bird.json`, packed and sealed with the repository), under `meta["env"]`. **Not a file in the tree**: the agent can write any project file, so the
  policy must sit where only a person's signed action can change it.
- Reusable named environments (« Mon environnement React ») come at step 6 with a small table (section 6.2).
  Until then a project has its own settings and that is all.

Who may change an environment: the person, through `POST /api/env/save` with the same signed-card pattern as the
GitHub publish (`codegit_web.py:883-900`): the server prepares a card stating the exact change, the person
confirms, the server verifies the signature and digest. The model can *propose* a change (a tool result that
renders the card); it can never apply one. Text found in a repository, a web page or a tool result is never a
reason to propose one (same rule as `birds/harness/guard.py:558-597`).

### 1.4 Mapping onto Railway objects

| Bird | Railway | Notes |
|---|---|---|
| Railway environment `production` | services `bird-runner`, `bird-work`, `bird-driver` (+ SearXNG, Redis as today) | all built from `main`, watch `deploy/runner/**` / `deploy/driver/**` |
| Railway environment `staging` | the same three services, built from the branch under test, serverless sleep on | Vercel **Preview** deployments point here through Preview-scoped variables |
| Bird environment « Standard », chat | `bird-runner`, one folder per conversation | unchanged |
| Bird environment of a project | `bird-work`, one folder per (owner, project) | policy enforced by the runner's own namespaces and gate, per call |
| `network: "packages"` | `RUNNER_PACKAGES=pypi,npm` on `bird-work` + a per-call `"net": "packages"` flag | the gate (`runner.py:618-812`) opens only when the call asks and the service allows |
| `network: "hosts"` | the same gate with a per-call host list | step 6; needs the `Gate` to take hosts from the signed call |
| variables | `"env": {...}` in the call body, merged into `_env()` (`runner.py:837`) | never Railway variables: those are Bird's, not the user's |
| setup script | one background task (`/v1/bg`) run once per fresh working copy | marker file holds the script's hash |
| limits | the service's `RUNNER_*` variables = ceiling; the call's `timeout` = what the tier asks | |

Railway's own objects that this design leaves alone: Sandboxes, forks, PR environments, buckets, volumes,
functions, cron. Forks and PR environments are useful later **for Bird's own development** (a faithful copy of
Bird's stack per pull request), not for users (study 2 § 2).

### 1.5 Secrets: none inside an environment, on purpose

The machine runs model-written code next to files that may carry injected instructions. The package gate is a
TLS tunnel: it cannot attach a key to a request without decrypting it, and a key placed in the process
environment can be read and sent out through any allowed host. So in this design:

- `secrets` is always empty and the panel says so in one line: « Aucune clé dans l'environnement : vos accès
  restent chez Bird. »
- What needs a key goes through Bird's server, as today: GitHub clone, push and pull request (`codegit_github.py`),
  connectors (`studio/seal.py`, sealed AES-256-GCM), search.
- A real vault per environment (a key attached outside the sandbox, per host, as Claude Code's "network secrets")
  needs a decrypting proxy with a per-session certificate. It is a decision for the owner (section 8.4), not a
  default.

### 1.6 The same concept without Railway

| Mode | `mode` / `place` | Where commands run | Panel line |
|---|---|---|---|
| Online | `online` / `shared` | `bird-runner` or `bird-work` | « Ordinateur distant isolé · sans réseau » |
| Bird local, default | `local` / `shared` | the same services through **Bird's relay**: new `POST /api/runner/relay/{exec,files,file,bg,check-page}` beside `/api/search/relay` (`server.py:1667`), authenticated by the local-beta account; the server derives the session from account + project, the local app never holds a runner token | « Ordinateur distant isolé (via Bird) » |
| Bird local, own container | `local` / `own_container` | the same image started on the PC (`docker run`), `BIRD_RUNNER_URL=http://127.0.0.1:8080` (loopback http is already accepted, `settings.py:194-199`) | « Conteneur sur cet ordinateur » |
| Secure mode | `secure` / `none` today; the local sandbox of `docs/SECURE_MODE.md` § 3 when built | nothing leaves; no relay, no Railway, ever | « Mode sécurisé · hors ligne » + « Exécution indisponible dans ce mode » until the sandbox exists |

The harness sees one interface (`birds/harness/runner.py`); only `cfg.runner_url` and the transport differ. The
panel renders the same six blocks in the three modes; in secure mode Connecteurs says « Aucun (hors ligne) ».

---

## 2. Workspace lifecycle

### 2.1 Where things live

| Thing | Place | Lifetime | Survives a runner redeploy |
|---|---|---|---|
| Source, history, branches | git store (`codegit_store.py`: disk or sealed archive in Supabase) | 30 days unused (today) | yes |
| Environment settings, publish/PR state | project metadata in the same store | with the project | yes |
| Built site for preview (`dist/`) | one sealed object per project, replaced at each build (`builds/<project>/<head8>.bin`, same private bucket and sealing as the archive; a file on a disk store) | 7 days or next build | yes |
| Other generated files worth keeping (a `.docx`, a report) | committed by the harvest, or offered as « Livrables » | with the project | yes |
| Working copy, `node_modules`, pip packages | runner folder `/work/<session>` on the service's ephemeral disk | 24 h after last use, least-recently-used eviction above a disk budget | **no** (rebuilt) |
| Package download cache | `/work/.cache/<owner hash>/{npm,pip}`, mounted only into that owner's runs | 7 days unused | no |
| Background tasks and their output | runner process | until done, stopped, or 2 h | no (the panel says « interrompue ») |
| Paused loop state and its events | sealed objects, section 4.2 | until collected, 72 h at most | yes |

Nothing new is durable on Railway. Railway holds caches; Supabase (or the disk store) holds what matters.

### 2.2 Session identity (fixes study 1 § 2, point 8)

Today: `sha256("bird-session:" + cache_salt)`, the salt coming from a browser-supplied id
(`birds/harness/runner.py:71-82`). New, for project work:

```
session = HMAC-SHA256(key = HKDF(BIRD_DATA_KEY, "runner-session-v1"), msg = owner + "\0" + project_id)[:40 hex]
```

set by `work_tools` (`codegit_tools.py:889`) in place of `runner.session_of(cfg) + "p"`. Effects: a project has
one working copy across conversations and devices; an id cannot be computed from anything a browser knows; two
accounts can never land in the same folder. Chat-level runs keep the conversation-based id, with the same HMAC
key added so the browser's id alone no longer names a folder.

### 2.3 Hydration: full once, then deltas (fixes § 2, point 9)

`upload()` (`codegit_tools.py:877-892`) zips the whole tree before every command. Replace with:

1. The turn state keeps `st["synced"]` = the commit the runner holds.
2. If `st["synced"]` is set, zip only the paths that differ between `synced` and `head` (`Repo.changes(a, b)`,
   `birds/canvas/gitrepo.py:473`, already used for the diff views), plus a member `.bird_delta.json` = `{"base": synced, "head": head, "removed": […]}`.
3. `SYNC` (`codegit_tools.py:310-320`) reads the working copy's `.bird_manifest`; when its recorded head is not
   `base`, it exits with code 97 and the harness sends the full tree once. No new runner route.
4. A working copy that was evicted or lost in a redeploy is simply the "base mismatch" case: full upload, then the
   setup script runs again if the environment has one.

The 20 MB transfer cap then bounds one *change*, not the project.

### 2.4 Harvest: generated files come back (fixes § 2, point 10)

After each `project_run` that exits (foreground or background), one more command in the same session:

1. list files under `project/` whose size or hash differs from the manifest;
2. drop what the project's `.gitignore` excludes, plus a built-in list (`node_modules/`, `.git/`, `.cache/`,
   `__pycache__/`, `.venv/`, `*.log`) and anything over the store's per-file limit;
3. zip the rest to `changes.zip` at the top of the session folder; the harness reads it with `runner.get_file`
   (already there, plain name, 20 MB);
4. the harness commits them through the existing `commit()` helper (`codegit_tools.py:681`) with the message
   « Commande : `npm run format` » and the author « Bird · commande », and updates the manifest.

So a formatter's edits, a lockfile, a generated migration or a `.docx` rewritten by a script appear in
« Modifications » with their `+N −M`, and « Annuler » restores them like any commit. Claude Code's documentation
admits its Changes card misses exactly these (study 3, B.1); Bird would not.

Build output is treated apart: when `dist/`, `build/` or `out/` changed and is ignored by `.gitignore`, it is
zipped to `build.zip` and stored as the project's **preview bundle** (2.1), not committed.

Limits for binary files: Office files up to 10 MB each (today 2 MB per file, `gitrepo.py:32-34`); the 25 MB per
version stays. Beyond that the file is an output (« Livrables ») with a state, not a project file.

### 2.5 Setup script

- Runs once per fresh working copy and again when its hash changes: a background task named « Préparation »,
  10 minutes at most, under the environment's own network level, output kept.
- Writes `.bird_setup` = hash on success. Failure does not block the agent; the panel shows « Préparation :
  échec » with the last lines, and the agent is told in a harness note.
- Proposed by the agent or typed by the person; applied only through the signed card (1.3).
- `npm` lifecycle scripts stay off in the gate (`docs/RUNNER.md` § Paquets); a project that needs them asks, per
  project, on the same card.

### 2.6 Quotas

| Quota | Value proposed | Where enforced |
|---|---|---|
| Working copy | 1 500 MB (today 500) | `RUNNER_SESSION_MB` on `bird-work` |
| All working copies | 60 GB, least recently used evicted first | new `RUNNER_WORK_MB` + the existing sweeper (`runner.py:1508-1522`) |
| Package downloads | 600 MB per project per day | `RUNNER_PACKAGE_MB` |
| Computing time | 60 min per project per hour window, **4 h per account per day** | `RUNNER_SESSION_RUN_S`; the daily figure in `birds/web/quota.py` |
| Memory | 1 536 MB per process, and a **per-session total** | `RUNNER_MEM_MB`; new watchdog, 3.6 |
| Projects, archive sizes | unchanged (50 projects, 200 MB, 45 MB per archive) | `codegit_store.py:604-605` |

---

## 3. Execution

### 3.1 Commands, installs, tests

- **Foreground command**: up to 180 s inside a segment (the segment is 240 s); `RUNNER_MAX_TIMEOUT_S=600` on
  `bird-work` is the service ceiling. A command that reaches its limit is **moved to the background** instead of
  being killed (new: `/v1/exec` answers `{"moved": "b…"}`; the harness tells the model to follow it with
  `project_output`). This is what makes `npm install`, a long test suite or a build safe under a 300 s function.
- **Installs**: `network: "packages"` → the gate, three exact registry hosts, public addresses only, byte quotas,
  wheels only, npm scripts off (all existing). The owner cache (2.1) makes the second install of a person's
  project fast and keeps downloads inside the quota.
- **Tests**: `npm test`, `pytest`, `tsc --noEmit` are plain commands. `pytest` is in the image; JavaScript test
  runners come from the project's own `package.json` through the gate. No test runner is added to the image:
  one image for both services stays the rule.
- **Not possible, said in the tool description so the model does not try**: `git clone` from a run (repositories
  enter through Bird's guarded import), Docker, a database server other than SQLite.

### 3.2 Background tasks and dev servers

- A task may now **outlive its turn** when the model starts it with `keep: true` (a dev server, a watcher) or
  when it was moved from the foreground. `bg_end` (`codegit_tools.py:1174-1190`) stops only tasks without `keep`.
- Ceiling 2 h per task (`RUNNER_BG_MAX_S=7200` on `bird-work`), 3 running per project. Each keeps: id, command,
  start time, state, exit code, last 1 MB of output (existing).
- The person can stop any task from the panel (5.6). A kept task is listed in the next turn's first message to
  the model (`_background_notes`, `work.py:1481`) so it is not started twice.
- A redeploy stops every task. The harness sees "not running" at the next read, marks the task « interrompue
  (environnement réinitialisé) », and tells the model once.

### 3.3 Previews under the strict CSP

Three cases, by what the project is:

| Project | How the person sees it | New work |
|---|---|---|
| Static pages, a three.js game without a build step | as today: files bundled in the page, Bird's sandboxed frame, three.js served by Bird | none |
| A project with a build (Vite, React, TypeScript, a bundled game) | the agent runs the build; the harvest stores `dist/` as the preview bundle; the page fetches `POST /api/code/project/build` (same origin) and hands the files to **the same frame and bundler** | the endpoint, and a « Aperçu (version construite) » label with the commit it was built from; « Reconstruire » when the head has moved |
| An app with a server (Flask API, Next with server rendering, a WebSocket game server) | **screenshots and scenario results**, not a live page: `/v1/check-page` gains `{"join": task, "url": "http://127.0.0.1:<port>/…"}` (runner v11) and returns the same shots at 360 / 768 / 1280 and the acceptance steps | runner v11; a card « Aperçu vérifié · 3 captures » in the canvas |

Why no live URL for the third case in this design: the only ways are a Railway domain in the browser (a third
party for the CSP) or a relay through Vercel (HTTP only, no WebSocket, 300 s). The relay is a possible step 7
(`GET /api/env/preview/<signed, expiring token>/<path>` → runner `/v1/proxy`, served into a sandboxed frame,
ideally from a separate Bird-owned host name so its origin is not Bird's). It is listed, not planned: decide
after measuring how often people ask for a server-side app.

3D games turn by turn are case 1 or 2: the game runs in the person's browser with real WebGL, and the runner's
Chromium (software rendering) checks it starts and plays the acceptance steps.

### 3.4 Document scripts on real Office files

The image already has LibreOffice, python-docx, python-pptx, openpyxl, pandoc (study 1 § 7). The path:

1. The file is in the project (a "document project" is the same git-backed project with binary files) or
   attached to the conversation (`/v1/files`, existing).
2. The agent writes a script, runs it as a command, the script edits the file in place.
3. The harvest brings the edited file back as a commit (2.4): a new version, with « Annuler ».
4. One more command renders it (`soffice --convert-to pdf`, then page images) and the result is shown by Bird's
   document viewer; the diff uses the existing `canvas-docdiff.js` on the extracted text.
5. Each turn re-displays the updated document and offers 2-3 follow-ups (project rule « continuité »).

### 3.5 Browser checks

Unchanged in nature: `/v1/check-page`, 15 s, three widths, acceptance steps (v10). Two operational fixes: deploy
v10 (production runs v9, study 1 § 1), and give a page check its own memory budget in the watchdog (3.6) so a
check and a build together cannot take the service down.

### 3.6 Isolation, egress, injection

What stays: one folder, one Unix user, user/mount/pid/net namespaces and a private `/tmp` per session; an empty
child environment; strict mode; empty network namespace by default (`runner.py:223-262`, `:836-846`).

What changes, all small:

1. **Two services, two tokens.** A heavy build on `bird-work` cannot starve or kill chat runs on `bird-runner`,
   and a leaked chat token does not open project folders.
2. **Server-keyed session ids** (2.2).
3. **Memory watchdog** in the runner: every 2 s, sum the resident memory of each session's processes; above the
   session budget (2.5 GB) kill that session's group, not the container. With `RUNNER_CONCURRENCY=6` and an 8 GB
   service (plan permitting, *not verified*), the sum stays under the container limit. Today nothing bounds the
   sum (study 1 § 5).
4. **Egress per call**, never per service: the call states `net: none | packages | hosts[…]`; the service
   variable only says what may be asked at all. `bird-runner` allows nothing.
5. **Accounts only on `bird-work`**.
6. **Injection**: unchanged rules, extended to the new surfaces. Command output and file contents are data
   (`guard.py`); a command needs consent once per prefix per turn, always for an install, always after a file
   "looked like orders" (`work.py:396-408`); in a background run with no one watching (4.3), a command that would
   need a new consent **pauses the run** and notifies, it is never auto-approved. Environment changes and
   publishing need the signed card. Harvested files are committed as data; a harvested `.github/workflows/*` or
   a changed `package.json` script is flagged on the commit card.

What remains weaker than a machine per user: one kernel, Chromium without its own sandbox inside the namespaces
(`page_probe.cjs:64`), and the live `/healthz` has still to be read to confirm `network: isolated` on Railway.
Section 8.3 gives the thresholds at which to move project work to a VM per project.

---

## 4. Long work beyond 300 s

### 4.1 Who drives the loop

**Vercel keeps running the loop, in segments; the browser drives when it is there, a small driver on Railway
when it is not.** The alternative (the whole agent loop in a worker on Railway, next to the workspace) needs a
second deployment of the full application with every server secret, a Bird-owned domain on Railway for the
stream, and a second place where harness versions can drift. It is the right move if segments prove too costly
or too fragile; the measures of step 4 decide. The pieces below (server-side state, event journal, run record)
are the same ones a worker would need, so nothing is thrown away.

### 4.2 Paused state on the server

Today the paused state travels through the browser, signed, with the project's text files up to 320 000
characters, and ends in `LOST` beyond (`birds/web/canvas_work.py:830-914`). New:

- At each pause the segment writes `state` (messages, memory, policy counters: what `Work.state()` returns,
  `work.py:794`) as one sealed object, and its SSE frames as one sealed object per segment
  (`runs/<run>/seg-0007.bin`). Sealing as for code projects: AES-256-GCM, `BIRD_DATA_KEY`, associated data =
  owner + run + segment.
- A row in `bird.work_runs` carries: run id, owner, project, `segment` (compare-and-swap), status
  (`running | paused | waiting_person | done | stopped | failed`), deadline, `stop_requested`, `notify`.
- `work_continue` becomes `{run, segment}` plus the run's capability (128 random bits held by the page, as
  `X-Bird-Turn` today). The page no longer carries the state.
- Privacy: only for work runs of signed-in people, never for a temporary chat; objects are deleted when the page
  has collected the end of the run, and after 72 h in any case; the panel says « Travail gardé 72 h au plus ».
  On a disk store (`BIRD_CODE_DIR`, Bird local, self-hosted) the same objects are files.

This alone removes `LOST`, makes a reload or a second device able to pick the run up, and lets the caps rise.

### 4.3 The driver (tab closed)

`deploy/driver/driver.py`: standard library only, same style as the runner, about 150 lines. It holds no user
data, no model key, no database key.

1. When a segment pauses and the run allows background work, Vercel calls the driver:
   `POST /v1/watch {run, segment, after_s: 20, ticket}`. The ticket is an HMAC made by Vercel over
   `(run, segment, expiry)`: it can continue that one segment and nothing else.
2. If the page continues the run within 20 s (the normal case), the driver's own attempt gets `409 already`
   (compare-and-swap on `segment`) and it drops the watch.
3. Otherwise the driver calls `POST /api/work/continue` with the ticket and holds the streamed response open for
   the segment (Railway to Vercel; a request may last 15 minutes while data flows, study 2 § 3). The segment
   writes its frames to the journal as in 4.2. At the next pause Vercel calls the driver again.
4. On start the driver asks `GET /api/work/pending` (driver token) for paused background runs, so a driver
   restart loses nothing.
5. `LiveTurn`'s rule "no reader for 45 s → stop" (`live_turns.py`, `GRACE_S`) stays for chat; for a work run with
   background allowed the segment instead runs to its next pause and saves.

Background continuation is on for signed-in people on a project, off for visitors, and bounded by the run budget
below. A switch in the panel (« Continuer si je ferme la page ») lets the person turn it off for a run.

### 4.4 Budgets

Today: 1 200 s, 40 generations, 150 tool calls, 25 runs per turn (`work.py:362-368`). Proposed tiers, read by
`WorkPolicy.for_cfg` (`work.py:383`) from the environment's `limits`:

| | Visitor | Signed in | Signed in, background allowed |
|---|---|---|---|
| Wall time of one run | 20 min | 60 min | 3 h |
| Generations | 40 | 150 | 400 |
| Commands | 25 | 120 | 300 |

A run that reaches a budget stops with a summary and a « Continuer » chip, as today's wrap-up does. "As long as
needed" then means: no technical ceiling in the way, a budget the owner sets, and a daily computing quota per
account. The numbers are the owner's to choose (8.4); the loop's inner mechanics belong to the agents rebuilding
`work.py` and are not specified here. What this design needs from that rebuild is three things only: a
serialisable state, a pause hook before the deadline, and frames that can be replayed.

### 4.5 Resume, stop, notifications

- **Resume**: on load the page asks `GET /api/session` (5.8). If a run is `running` or `paused`, it reads
  `GET /api/work/events?run=…&after=n`, replays the frames through the handlers `app.js` already has, then
  attaches to the live segment or continues it. The answer builds up on screen exactly as if the tab had stayed.
- **Stop**: « Arrêter » calls `POST /api/work/stop`. It sets `stop_requested`; the running segment checks it
  between steps (and the existing `/api/chat/cancel` path stops the instance that holds it); kept background
  tasks are stopped unless the person ticks « Laisser les tâches tourner ».
- **Waiting for the person**: a consent needed during background work sets `waiting_person`; nothing runs, nothing
  is spent, until the person answers.
- **Notifications**, no third party contacted by the browser: the conversation's row in the sidebar gets a dot
  and « Terminé » / « Attend votre accord »; the tab title changes; if the person allowed it, a system
  notification through the page's own `Notification` API while a Bird tab is open. Optional, server side and
  opt-in per run: an e-mail « Votre travail est terminé » through the mail path `birds/web/contact.py` already
  uses, behind the egress guard. No web-push subscription (it would register the browser with a vendor's push
  service).

---

## 5. The session panel

### 5.1 Where it sits

- **One chip in the top bar**, in the place of `#btn-deliverables` (`birds/web/static/index.html:94`): a state
  dot, the word « Session », and at most one live fact, chosen in this order: tasks running (« 2 tâches »), an
  unpublished change (« +40 −2 »), outputs (« 3 livrables »). Hidden on a conversation with nothing to show
  (plain chat, no file, no tool): a simple question keeps a bare screen.
- **Desktop (≥ 1024 px)**: the chip opens a 340 px rail on the right edge. With the canvas open, the rail slides
  over the canvas's right part and closes on Escape or outside click; with the canvas closed it can be pinned.
  It is not a modal: focus moves into it, the chat stays usable.
- **360 px**: a bottom sheet, 88 % of the height, with a handle; one block open at a time; block headers 48 px
  high; the chip shows the dot and a count only, which fixes the truncated « Livr… 1 » (study 3, defect 8).
- « Empreinte » keeps its own chip (brand message). The status dot of `#btn-model` stays; the Environment block
  repeats the model location in words.
- Each block header is a `<button aria-expanded aria-controls>` with a name and a one-line summary; a block with
  nothing in it is not drawn (qwen-code's rule, study 3 A.2); the region has `aria-label="Session"`; live changes
  go to one polite live region (« Tâche terminée : npm test »), never one announcement per event. Light and dark
  from the existing tokens; no new colour.
- Code: `static/session-panel.js` (view), `static/session-data.js` (pure functions from snapshot + page state to
  rows, unit-tested like `terminal-data.js`), strings in the existing i18n tables.

### 5.2 Environnement / Environment

| Row | Content | Action |
|---|---|---|
| Name | « Standard » or the project environment's name; gear | gear → settings sheet (below) |
| Where | « Ordinateur distant isolé » / « Conteneur sur cet ordinateur » / « Mode sécurisé · hors ligne » | none |
| Network | « Sans réseau » / « Paquets npm et PyPI » / « 3 sites autorisés » | opens settings |
| State | « Prêt » / « Préparation… 0:42 » / « Réinitialisé : les dépendances seront réinstallées » / « Mis de côté après 24 h sans activité » | « Préparer maintenant » when absent |
| Project | project name; connected repository `owner/repo` when there is one; « + » | « + » → the existing picker (`repo-picker.js:229`) |
| Branch | current branch | the existing branch view (`repo-picker.js:452`) |

Settings sheet (gear): name; network (three radio choices, the third with a list of hosts); variables (name and
value, with the sentence « Pas de mot de passe ici : ces valeurs sont lisibles par le code exécuté »); setup
script (a text area and its last result); limits shown, not editable. « Enregistrer » → the signed card.

Empty state (no project, runner present): the first two rows only. No runner at all: « Exécution indisponible
sur ce déploiement » and nothing else.

### 5.3 Contexte / Context

- A ring and one line, always visible in the block: « 38 % de la fenêtre utilisée ».
- Breakdown in percentages (v1 projection of qwen-code, study 3 A.4): Consignes · Outils · Connecteurs ·
  Fichiers du projet lus · Sorties de commandes · Conversation · Libre. Percentages only, never text.
- « Fichiers lus (7) »: paths from the loop's read memory (`mem["reads"]`, `work.py:843`), with « lu 3 fois » when
  repeated. « Documents joints (2) »: the existing pill's list. « Consignes en vigueur »: project instructions,
  personal instructions, skills, by name.
- Action: « Résumer maintenant » (the loop's compaction on demand), disabled with its reason when nothing can be
  gained. The composer's ring above 60 % stays (`context-note-data.js:79`).
- Source: the `usage` event (`backends.py:556-610`) extended with `breakdown`, kept by the page; nothing on the
  server between turns, since conversations live in the browser.
- Empty state: block hidden until the first answer.

### 5.4 Connecteurs / Connectors

- Header: « 3 connectés ». Rows: name, state (« Connecté » / « Connexion requise » / « Injoignable »), a switch
  « Utiliser dans cette conversation », and « utilisé 2 fois » when called in this conversation.
- GitHub appears here as a row like the others (its own flow behind it: `repo-picker.js:389`).
- « Ajouter un connecteur » → the existing settings panel (`connectors.js:319`).
- Source: `GET /api/connectors` + the per-turn `connectors` event; the per-conversation switch is sent with each
  request as a list of disabled connector ids and applied when the tool list is built. The literal `false`
  (`connectors.js:345`) is fixed with this block.
- Secure mode: « Aucun (hors ligne) ». Empty: « Aucun connecteur. » and the add link.

### 5.5 Livrables / Outputs

- Rows, newest first: icon by kind, name, « v3 » when versioned, size, and a state: « Disponible » / « Modifié
  depuis » / « Expiré » (a file that lived only on the runner and whose working copy is gone). Actions: Ouvrir,
  Télécharger, « Voir l'échange ».
- Five rows, then « Afficher les fichiers précédents ».
- Sources: what `allDeliverables` (`static/app.js:5016-5051`) gathers today, plus the project's preview bundle
  and harvested files not committed. A file fetched from the runner is copied to the conversation at once (as
  the chat path does, `actions.py:421`) so that « Expiré » stays rare.
- Empty: block hidden.

### 5.6 Modifications / Changes

(« Modifications » is the word the canvas already uses, `canvas-i18n.js:41`; « Changements » would be a second
word for the same thing.)

- Line 1, when published with a pull request: title, `#12`, `+3 976 −362`, state (« Brouillon » / « Ouverte » /
  « Fusionnée »), button « Marquer prête » on a draft; click → the pull request on GitHub (a normal link, opened
  by the person).
- Line 2, what is not yet published: « Non publié · +164 −40 · 5 fichiers » and « Publier » with a menu:
  « Publier sur GitHub », « Ouvrir une pull request (brouillon) », « Mettre à jour la pull request #12 »,
  « Télécharger (.zip) ». All of them go through the existing signed publish card (`canvas-git.js:701-890`).
- Line 3: « 4 versions dans cette conversation » → the Projet tab's history. Clicking any `+N −M` opens the diff
  in the canvas (« Modifications » view).
- Commits made by the harvest carry the label « commande ».
- For a document or a deck without a project: « 3 versions » and the existing compare view; no publish line.
- Server: totals computed from the git store between two commits (first commit of the conversation, last
  published head, head); pull request `{number, url, title, state, draft}` kept in project metadata after
  `create_pull_request` (`codegit_github.py:181`), refreshed when the panel opens (one GitHub call, server side).
- Empty: block hidden.

### 5.7 Tâches en arrière-plan / Background tasks

- The run itself first, when one is going: « Bird travaille · étape 7 · 12:04 », the current to-do item
  (`todo_write`'s list), « Arrêter », and the switch « Continuer si je ferme la page ».
- Then one row per task: name (the command, shortened), elapsed time ticking, state (« en cours » / « terminée ·
  code 0 » / « arrêtée » / « interrompue »), a stop button per task, and click → the task's output in the
  existing console card (`terminal.js`), paged.
- Finished tasks stay listed until the next turn, then fold under « Terminées (3) ».
- Source: the run record + the runner's `/v1/bg list` for the project's session, through Bird's server.
- Empty: block hidden. The literal `null` in the queue (`chatux.js:165`) is fixed with this block.

### 5.8 Endpoints and events for the panel

```
POST /api/session                         {project?: "cp_…", run?: "…"}
  → {v: 1, rev, generated_at,
     environment: {…1.1…, workspace: {…}},
     changes: {unpublished: {add, del, files}, conversation: {versions}, pr: {number, url, title, state, draft} | null},
     tasks: {run: {id, status, step, started_at, todo} | null, items: [{id, name, status, started_at, ms, exit_code, keep}]},
     outputs: {build: {head, at, bytes} | null, files: [{name, bytes, state}]},
     connectors: {items: [{id, name, state}]}}
POST /api/session/task/stop               {project, id}
POST /api/session/task/output             {project, id, offset}
POST /api/env/prepare                     {project, change}        → signed card
POST /api/env/save                        {project, card}          → environment
POST /api/env/setup                       {project}                → starts « Préparation »
POST /api/code/project/build              {project}                → the preview bundle's files
POST /api/code/github/ready               {project}                → pull request out of draft (signed card)
POST /api/work/continue | /stop           {run, segment} | {run}
GET  /api/work/events                     ?run=…&after=n
GET  /api/work/pending                    (driver token only)
POST /api/runner/relay/{exec,files,file,bg,check-page}             (Bird local)
```

Events on the existing stream: one new type, `session`, `{rev, block: "tasks" | "changes" | "environment" |
"outputs", data}`: the changed block whole, small. The page replaces that block; after a reconnect it calls
`/api/session` once (snapshot + change events, qwen-code's pattern, study 3 A.5). Context and most of Livrables
are computed in the page from events it already receives. `/api/session` uses POST like the other project routes
because the project capability must not sit in a URL.

### 5.9 Labels

| French | English |
|---|---|
| Session | Session |
| Environnement | Environment |
| Ordinateur distant isolé | Isolated remote computer |
| Sans réseau · Paquets npm et PyPI · Sites autorisés | No network · npm and PyPI packages · Allowed sites |
| Prêt · Préparation… · Réinitialisé · Mis de côté | Ready · Preparing… · Reset · Put away |
| Aucune clé dans l'environnement : vos accès restent chez Bird. | No key in the environment: your access stays with Bird. |
| Contexte · Résumer maintenant · Fichiers lus | Context · Summarise now · Files read |
| Connecteurs · 3 connectés · Connexion requise | Connectors · 3 connected · Sign-in needed |
| Livrables · Afficher les fichiers précédents · Expiré | Outputs · Show earlier files · Expired |
| Modifications · Non publié · Publier · Marquer prête · Brouillon | Changes · Not published · Publish · Mark ready · Draft |
| Tâches en arrière-plan · Arrêter · interrompue | Background tasks · Stop · interrupted |
| Continuer si je ferme la page | Keep going if I close the page |
| Bird travaille · étape 7 | Bird is working · step 7 |

---

## 6. API and data

### 6.1 Code map

| File | Change |
|---|---|
| `birds/web/environments.py` (new) | the `Environment` record, built-in « Standard », tiers, `resolve(cfg, project, who)` → runner URL, token, call parameters; card prepare/verify |
| `birds/web/session_web.py` (new) | `/api/session*`, `/api/env/*` |
| `birds/web/work_runs.py` (new) | run record, sealed state and journal, compare-and-swap, purge; `/api/work/*` |
| `birds/web/codegit_tools.py` | `upload()` delta; `harvest()`; session id; `keep` on background tasks; "moved to background" |
| `birds/web/codegit_web.py` | `meta["env"]`, `meta["publish"]`; totals for Changes; `/api/code/project/build`; `/api/code/github/ready` |
| `birds/web/codegit_github.py` | draft pull request, mark ready, read state |
| `birds/web/canvas_work.py` | pause writes to `work_runs` instead of the signed browser state; `LOST` path removed once measured |
| `birds/harness/runner.py` | per-call `net`, `env`; second runner (`cfg.work_runner_url`); relay transport |
| `birds/web/server.py` | `/api/runner/relay/*`; `/api/health` gains `environment` |
| `birds/web/settings.py` | the variables of 6.3 |
| `deploy/runner/runner.py` (v11) | per-call `net` / `env` / `hosts`; memory watchdog; owner cache mount; disk budget eviction; `moved`; check of a joined URL |
| `deploy/driver/` (new) | `driver.py`, `Dockerfile`, `railway.json` |
| `static/session-panel.js`, `session-data.js` (new), `index.html`, `app.js`, i18n | the panel and its chip |
| `docs/ENVIRONMENTS.md` (new), `docs/RUNNER.md`, `docs/CODE_PROJECTS.md` | the model, the two services, the measures |

### 6.2 Migrations (next free number after `0019_chat_connectors.sql`)

`0020_work_runs.sql` — conventions of 0015/0018 (private schema `bird`, row level security on, no policy, one
security-definer function `public.bird_work(op, args)` for `service_role` only, idempotent, never applied by the
code):

```
bird.work_runs(
  id text primary key,                 -- 32 hex: HMAC of the page's capability, never the capability
  owner text not null, user_id uuid references auth.users on delete set null,
  project text,                        -- code project id (40 hex) or null
  status text not null,                -- running | paused | waiting_person | done | stopped | failed
  segment int not null default 0,      -- compare-and-swap
  background boolean not null default false, stop_requested boolean not null default false,
  notify text,                         -- null | 'mail'
  state_path text, key_id text, bytes bigint not null default 0,
  started timestamptz, updated timestamptz, deadline timestamptz, collected timestamptz)
ops: open, claim {id, segment}, pause, finish, stop, pending, collect, expired {hours}
```

Private bucket `work-runs` with the same restrictive policy as `code-projects`.

`0021_environments.sql` (step 6 only, reusable named environments): `bird.environments(id, owner, user_id, name,
version, key_id, blob bytea, updated, used)`, the blob sealed (network, hosts, variables, setup); ops `list`,
`get`, `put` (compare-and-swap), `delete`. Per-project settings need no migration: they ride in the project's
sealed metadata.

Both are added to `docs/MIGRATIONS_PENDING.md`; the owner applies them.

### 6.3 Variables

| Where | Name | Meaning |
|---|---|---|
| Vercel | `BIRD_RUNNER_URL`, `BIRD_RUNNER_TOKEN` | chat runner (existing) |
| Vercel | `BIRD_WORK_RUNNER_URL`, `BIRD_WORK_RUNNER_TOKEN` | project runner; absent → projects use the chat runner as today |
| Vercel | `BIRD_ENVIRONMENTS` = `off` / `owner` / `1` | the panel and environment settings, same three values as the flags at `settings.py:317-325` |
| Vercel | `BIRD_WORK_BACKGROUND` = `off` / `owner` / `1` | server-side state and driver |
| Vercel | `BIRD_DRIVER_URL`, `BIRD_DRIVER_TOKEN` | the driver |
| Vercel | `BIRD_WORK_MAX_MIN`, `BIRD_WORK_DAY_MIN` | budgets of 4.4 and 2.6 |
| Vercel, Preview scope | the same names pointing at `staging` | previews never touch production runners |
| Railway `bird-work` | `RUNNER_TOKEN`, `RUNNER_PACKAGES=pypi,npm`, `RUNNER_MAX_TIMEOUT_S=600`, `RUNNER_SESSION_TTL_S=86400`, `RUNNER_SESSION_MB=1500`, `RUNNER_SESSION_RUN_S=3600`, `RUNNER_BG_MAX_S=7200`, `RUNNER_CONCURRENCY=6`, `RUNNER_MEM_MB=1536`, `RUNNER_PACKAGE_MB=600` | existing names, new values |
| Railway `bird-work` | `RUNNER_WORK_MB=60000`, `RUNNER_SESSION_RSS_MB=2560`, `RUNNER_OWNER_CACHE=1` | new in v11 |
| Railway `bird-runner` | unchanged, plus `RUNNER_SESSION_RSS_MB` | |
| Railway `bird-driver` | `DRIVER_TOKEN`, `BIRD_APP_URL`, `PORT` | nothing else |

No session key variable: it is derived from `BIRD_DATA_KEY` (2.2).

---

## 7. Migration plan

Rule for every step: built and measured on Railway `staging` + a Vercel Preview; production untouched until the
step's measure is written in `docs/measures/`; `pytest -q`, `ruff check birds tests scripts` and
`scripts/trigger_bench.py` green and not regressed; a screenshot looked at for anything visible (360 and 1440,
light and dark, French and English).

| Step | What ships | Tests | Live measure | Railway resources |
|---|---|---|---|---|
| **0. Ground** (owner + half a day) | paid plan before the trial stops the services; `staging` environment; all services built from `main`; runner v10 live; service memory limit raised; region decided | `/healthz` read on both environments: version 10, `network: isolated`, `sessions: separated` | the acceptance checks answer in production (today « not played ») | new environment `staging` with a copy of `bird-runner`; nothing else |
| **1. The panel, read only** | `environments.py` (built-in only), `/api/session`, the chip and six blocks from data that exists; Changes totals; the two literal-value bugs | unit tests of `session-data.js`; route tests; axe pass; snapshot never contains a host, token or size | panel opens under 150 ms from a warm snapshot; 0 console error over the 10 fixed journeys | none |
| **2. A working copy that tells the truth** | server-keyed session, delta upload, harvest, outputs with a state, « Préparer maintenant » | `tests/test_codegit_sync.py`: delta = full for 50 random edit sequences; mismatch → full; harvest respects `.gitignore`; a harvested file restores with « Annuler » | bytes uploaded per command and seconds per `project_run`, before / after, on 5 fixed projects (1, 5, 15, 25 MB, one with assets); formatter change visible in the diff | `staging` runner only |
| **3. The project runner** | service `bird-work` (v11: per-call network and variables, watchdog, owner cache, disk budget, moved-to-background); install consent sets `network: "packages"`; setup script; accounts only | runner tests for the watchdog (a 3 GB allocation kills its session only), per-call net (a call without `net` has no gate), cache not shared across owners; gate tests unchanged | a Vite + React + Tailwind project and a TypeScript three.js game: install and build succeed (0 of 2 today); cold vs warm install time; peak memory with 4 builds at once, 0 container kill | `bird-work` in `staging`, then in `production`; `bird-runner` untouched |
| **4a. State on the server** | `0020_work_runs`, sealed state and journal, `continue {run, segment}`, resume after reload or on another device, raised budgets for signed-in people, tasks that outlive the turn | state round-trip, compare-and-swap under two concurrent continues, purge at 72 h, nothing written for a temporary chat | 20 runs of a scripted 30-minute task with a reload every 5 minutes: all complete, 0 `LOST`; seconds lost per segment boundary | Supabase migration (owner); no Railway change |
| **4b. The driver** | `deploy/driver`, background continuation, stop, « Attend votre accord », notifications | ticket valid for one segment only; replayed ticket refused; driver restart recovers pending runs | a 45-minute task with the tab closed at minute 3 completes, 10 times of 10; the person returning sees the whole trace | `bird-driver` in `staging`, then `production` |
| **5. Built previews and server-app checks** | preview bundle, « Aperçu (version construite) », check of a joined URL with shots | bundle size limits; stale bundle labelled; shots at three widths | the two projects of step 3 visible in the canvas; a Flask page checked with 3 captures | runner v11 already there |
| **6. Finish the blocks** | Context breakdown and « Résumer maintenant »; per-conversation connectors; draft pull request, « Marquer prête », state refresh; named environments (`0021`); allowed hosts | route tests; GitHub calls mocked; host list validated (public, 443, ≤ 10) | fixed journey « publier puis corriger » ends with one updated pull request | none |
| **7. The three modes** | `/api/runner/relay/*` for Bird local; own-container documentation and check; secure mode renders the panel with its own lines | relay refuses without a local-beta account, derives the session itself; no runner token in the local app | the 10 fixed journeys pass from Bird local through the relay | none |

Steps 1 and 2 need no new Railway service and already change what the person sees. Step 3 is the first that
costs money. Steps 4a and 4b can swap places with 3 if long runs matter more than builds.

Rollback at every step: the new behaviour sits behind `BIRD_ENVIRONMENTS` / `BIRD_WORK_RUNNER_URL` /
`BIRD_WORK_BACKGROUND`; unset, Bird behaves as today.

---

## 8. Costs, risks, decisions

### 8.1 Costs (Railway's rates from study 2; the usage figures are assumptions)

| Item | Assumption | Per month |
|---|---|---|
| Plan | Hobby, with 5 USD of usage included | 5 USD |
| `bird-runner` | 0.5 GB, almost no CPU | about 5 USD |
| `bird-work` | 2 GB and 0.5 vCPU on average | about 30 USD; about 60 USD if it averages 4 GB and 1 vCPU |
| `bird-driver` | 0.1 GB | about 1 USD |
| `staging` (three services asleep most of the time) | | 1 to 5 USD |
| Volume | none in this design | 0 |
| Supabase, Vercel | a few MB of sealed objects; more function time for long runs | *(to measure at step 4a)* |

Order of magnitude: **40 to 75 USD a month, flat**, whatever the number of sessions the service can hold
(6 commands at once). The Sandbox design costs nothing when nobody works and about 30 USD per 1 000 sessions
(study 2 § 4): it becomes the cheaper one only at low use, and the dearer one never by much. Cost is not the
reason to choose between them; isolation and simplicity are.

### 8.2 Risks

| Risk | Effect | Answer in this design |
|---|---|---|
| Trial ends tonight | services stop (Railway docs) | step 0, before any code |
| One kernel for all projects | a kernel or namespace escape crosses users | accounts only on `bird-work`, no secret in any run, server-keyed sessions, two services; exit in 8.3 |
| Redeploy of `bird-work` | every running task stops, dependencies reinstalled | redeploys happen only when `deploy/runner/**` changes; a script checks `/healthz` shows no task before a deploy; the panel says what happened; a volume can be added later (one per service, no replicas, likely a short stop at each deploy) |
| One service, 6 commands at once | the seventh waits 5 s then « occupé » | measured at step 3; raise memory and slots first; beyond one service's size, 8.3 |
| Chained segments | a few seconds lost per boundary, state written each time, more function invocations | measured at 4a; if over about 10 % of run time, move the loop to a worker (same state, journal and run record) |
| Loop state kept on the server | conversations were only in the browser until now | sealed, signed-in only, never temporary chats, deleted when collected, 72 h at most, said in the panel |
| Driver token leaked | someone could ask the driver to watch a run | the ticket, not the token, authorises a continuation; one segment, short expiry |
| Package gate open | data sent out inside requests to a registry | existing 1 MB upload quota per session, exact hosts, consent per project, no secret to steal |
| Harvest commits something unwanted | noise or a large file in history | `.gitignore` + built-in list + size limit; each harvest is one commit that « Annuler » removes |
| Other agents are rewriting `work.py` now | line numbers and hooks move | this design touches the loop through three contracts only (4.4) |
| Sandboxes product not adopted | no VM boundary yet | deliberate; adapter planned behind the same routes |

### 8.3 When to leave this design for a machine per project

Any one of: project work opened to visitors without an account; a security review that refuses a shared kernel;
more than 6 builds at once regularly (three « occupé » a day); a need for per-environment secrets or free
network access; a need for live server previews. The move is then an adapter in `birds/harness/runner.py` that
speaks to a Railway Sandbox per project instead of `bird-work`, with Bird's runner running *inside* the VM so
the network rules stay Bird's own (Railway documents no egress control). The environment record, the git store,
the harvest, the run record, the driver and the panel do not change. Before that, study 2's open points must be
settled by reading the pages in full: boot time, sizes per plan, whether a European region hosts sandboxes.

### 8.4 What the owner must decide or provide

1. **Today**: move the Railway workspace to a paid plan (the trial's services stop at the end of the period).
2. **Region** of the runner services: Europe is available to Trial and Hobby for services; `bird-runner` is in US
   East today. A French, privacy-first product processing people's files argues for a European region; latency to
   Vercel's region should be measured.
3. **One deploy branch** (`main`) for Vercel and every Railway service, and permission to create the `staging`
   environment and the two new services.
4. **Budgets**: run length per tier (4.4), computing per account per day (2.6), and whether visitors keep any
   execution at all.
5. **Background work when the tab is closed**: on for every signed-in person, or the owner's accounts first
   (`BIRD_WORK_BACKGROUND=owner`).
6. **Loop state on the server for 72 h**: accept this change to "conversations stay in the browser", and its
   wording in the privacy text.
7. **E-mail at the end of a run**: yes or no; if yes, a sending domain for the provider `contact.py` uses.
8. **Secrets in environments**: keep "none" (this design), or fund a decrypting proxy later.
9. **Two Supabase migrations** to apply (`0020`, later `0021`), and the service memory limit on Railway.
10. **Wording**: « Modifications » (existing) rather than « Changements »; « Livrables » kept; « Session » for
    the chip.

### 8.5 Not verified

- The live `/healthz` of the deployed runner (isolation state on Railway's kernel).
- Railway: per-service memory and CPU ceilings on Hobby, volume price and sizes, behaviour of a volume at
  redeploy, draining time, whether the ephemeral disk survives a restart after a crash.
- Whether production has the Supabase code store on (Vercel variables were not read).
- The cost of `Repo.changes` on a 2 000-file tree (the function exists; its time was not measured).
- Segment overhead, install times, memory peaks: all *(to measure)* in the steps above.
- The state of `work.py` after the ongoing rewrite: references are to `5c14593` / `8124a3c`.
