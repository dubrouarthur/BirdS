# Design 1 — Bird environments on Railway and the session panel (isolation first)

Date: 2026-12-11. Angle: **never trust model-written code; smallest blast radius, even at a higher cost.**
Built on the three studies in this folder (`bird-today.md`, `railway.md`, `panel-study.md`) and a read of the repo at
`5c14593`. Nothing was changed in the repo, on Railway, Vercel or Supabase.

What is not verified, and is therefore a measure to take before the step that depends on it (all from `railway.md` §9):
sandbox boot time, default and maximum size, disk size, regions that host sandboxes (any EU one?), whether a detached
command keeps a sandbox alive exactly as the docs snippet says, whether an in-guest process may hold a long outbound
WebSocket, which token types can create sandboxes, whether sandbox calls count in the public API rate limit, the price
of checkpoints. Step 3 of the plan (§7) is a spike that measures each of these; every later step names the fallback
if the measure is bad. `birds/canvas/work.py` and `birds/web/canvas_work.py` are being rewritten by other agents:
this design talks to the loop through a narrow seam (§4.1) and gives no line numbers for those two files.

---

## 0. The design in one page

1. **Three separate things, three names.**
   - *Environnement* = a saved, named **policy** (toolchain, network, variables, secrets, setup, limits). It is what
     the panel names and what settings edit.
   - *Espace de travail* (workspace) = the project's files and history. The git store stays the only source of truth.
   - *Machine* = a disposable computer created from an environment to work on one workspace. It holds a copy, never
     the original, and never a secret.
2. **One virtual machine per person and per project** (Railway Sandbox), in a Railway project that contains nothing
   else. Model-written code runs inside that machine as an unprivileged user in an empty network namespace, exactly
   as in today's runner. Two walls instead of one: Bird's in-guest rules, then the machine boundary.
3. **No secret ever enters a machine.** No model key, no GitHub token, no connector token, no Railway token, no
   `BIRD_DATA_KEY`. Everything that needs a secret (git push, pull request, connector call, model call) is done by
   Bird's backend. Network secrets for user APIs are attached outside the machine by a proxy (last step, optional).
4. **Egress is closed by default and never "full".** Levels: none / package registries / registries + exact hosts
   chosen by the person. The model cannot change the level; only the person can, in settings.
5. **A small trusted service, `bird-broker`**, is the only holder of the Railway token. It creates, finds and destroys
   machines, relays the runner protocol, and serves live previews. The Vercel app talks to it with short-lived signed
   requests, not a static token.
6. **The agent loop never runs inside a tenant machine.** First it stays on Vercel and is driven by the server (the
   broker re-invokes 240 s segments), so a closed tab no longer stops the work. A Railway worker is step two, only if
   measures ask for it.
7. **One session panel, six blocks**, fed by one versioned snapshot endpoint plus small change events. Every value
   comes from the harness, the git store, the broker or the runner; none from model text.
8. **Same concept in the three modes.** Online: Bird's remote machines. Bird local: the same remote machines through
   Bird's relay. Secure mode: one fixed environment, "this computer, offline", backed by the OS sandbox of
   `docs/SECURE_MODE.md`.

```
 Z0 browser ──HTTPS──> Z1 Bird app (Vercel)              Z2 control (Railway, project "bird", trusted)
   askbird.io            harness, loop segments,   ───>   bird-broker   (holds the Railway token, machine
   *.apercu.<domain>     git store client, sealed  signed                registry, relay, live-preview gateway)
   *.direct.<domain>     user secrets, model key   60 s   bird-runner   (today's shared runner, kept for
                                                   tokens               quick runs and as fallback)
                              │                              │ create / destroy / checkpoint (Railway API)
                              │ Supabase (tables,            │ ▲ reverse channel (WSS, opened by the machine)
                              ▼ sealed buckets)              ▼ │
                         git store, outputs,        Z3 tenant machines (Railway project "bird-sandboxes",
                         work runs, events             environments test / prod-a / prod-b…, nothing else there)
                                                       one VM per owner + project, ISOLATED mode, no variables
                                                         root side : bird-guest (runner in guest mode, registry gate)
                                                         user side : model-written code, uid 1000+, empty netns
```

---

## 1. The environment model

### 1.1 The object

`birds/envs/model.py` (new) — a dataclass validated by schema on every write; the page receives a projection that
never contains a value of a variable or a secret.

| Field | Type and rule | Default (« Standard ») |
|---|---|---|
| `id`, `owner`, `name` | name 1–40 chars, plain text, unique per owner | built-in, id `std` |
| `toolchain` | a version tag of Bird's image, e.g. `2026.12` (see §3.2). Not a free image name | current |
| `network.level` | `none` \| `registries` \| `hosts` | `registries` |
| `network.registries` | fixed list, not editable: `pypi.org`, `files.pythonhosted.org`, `registry.npmjs.org` (the three hosts of today's `Gate`, `deploy/runner/runner.py:618-812`) | on |
| `network.hosts` | level `hosts` only: at most 20 exact lowercase DNS names, no wildcard, no IP, public addresses only, port 443 only | empty |
| `network.caps` | per machine life: 300 MB down, 1 MB up (today's values); raised to 1 GB down for environments with a setup script | 300 MB / 1 MB |
| `variables` | at most 20, name → value, **non-secret**; names matching `KEY\|TOKEN\|SECRET\|PASSWORD\|PASS\|AUTH` are refused with a pointer to secrets; stored in clear, sealed at rest like other rows | none |
| `secrets` | list of `{id, label, host, header, prefix}`; the value lives in the vault (`birds/web/vault.py`, sealed with `birds/web/studio/seal.py`, bound to owner + host). Never in the machine (§3.6) | none |
| `setup` | bash, at most 100 lines × 200 bytes; runs as the **unprivileged** user under the environment's own network level, 5 minutes at most; result cached as a checkpoint (§2.4) | none |
| `limits.command_s` | foreground command: 120 s, then moved to the background instead of being killed | 120 |
| `limits.task_s` | one background task | 7 200 (2 h) |
| `limits.idle_s` | machine destroyed after this long with no command, no running task, no open preview | 1 800 (30 min) |
| `limits.life_s` | hard life of one machine; then it is rebuilt from the workspace | 28 800 (8 h) |
| `limits.size` | `standard` (cap 2 vCPU / 4 GB) or `large` (4 vCPU / 8 GB, paid plans). Internal: never shown as numbers | standard |
| `limits.disk_mb` | workspace + dependencies quota inside the machine | 4 000 |
| `kind` | `remote` \| `shared` \| `secure_local` (who executes it, §1.5) | remote |

Deliberate absences (isolation first): no "full Internet" level; no root in the setup script; no custom container
image; no variable that looks like a secret; no way for the model, a repository file or a tool result to edit any
field. The work loop gets **no tool** that touches an environment; when a command fails for lack of network the harness
emits a `needs_network {host}` event and the panel offers « Autoriser registry.example.com pour ce projet… », which
opens the settings sheet with the host prefilled. The person confirms; nothing is applied from model text.

### 1.2 Built-in environments (a person who never opens settings)

| id | FR / EN name | What it is | Who gets it |
|---|---|---|---|
| `std` | Standard | registries only, limits above | default for every code or document project of a signed-in person |
| `closed` | Sans réseau / No network | level `none`, same limits | one click in the Environment block; default for projects created by importing a third-party repository until the first install is approved |
| `quick` | Calculs rapides / Quick runs | the shared runner (`kind: shared`), no network, 60–120 s per run, 30 min folder | conversations without a project (a calculation, a conversion), and anonymous visitors |
| `secure` | Cet ordinateur, hors ligne / This computer, offline | `kind: secure_local` | secure mode only, not selectable elsewhere |

Defaults that need no decision from the person: the first command of a project creates the machine silently
(« Préparation de l'environnement… » in the turn's step line and in the panel); installs still ask once
(the existing consent step in the loop); the machine is put away after 30 idle minutes and rebuilt without a
question at the next command; the project itself is never lost because it never lived there.

### 1.3 Where an environment attaches

`project.env_id` (meta of the code project, `codegit_store.py` `write_meta`) → else the owner's default environment →
else `std`. A conversation without a project uses `quick`. The panel's gear edits the project's environment; the
account settings page lists all environments (« Réglages › Environnements »).

### 1.4 Mapping onto Railway objects

| Bird | Railway | Notes |
|---|---|---|
| Control plane | project **`bird`** (today `prolific-happiness`), environments `production` and **`staging`** (new) | services: `bird-runner` (kept), `bird-broker` (new), `SearXNG`, `Redis`; later `bird-egress`, maybe `bird-worker` |
| Tenant machines | a **separate project `bird-sandboxes`** | so the token the broker holds cannot see Redis, SearXNG or any variable of the control project, and the private network of tenants is a different one |
| Fleet shard | one Railway **environment** per shard: `test`, `prod-a`, `prod-b`… each empty of services | the cap is per environment (50 Hobby / 100 Pro live sandboxes); the broker fills shards in order |
| Toolchain image | a sandbox **template** `bird-toolchain-<version>` built from the ordered instructions of `deploy/runner/Dockerfile` (or an image in an external registry if templates cannot hold Chromium + LibreOffice; measured in step 3) | content-addressed, instant on cache hit |
| Machine | one **sandbox**, mode `ISOLATED`, `env` = one single-use ticket (§3.1), size from `limits.size`, Railway idle timeout 5 min (the guest keeps it alive, see §2.3) | never `PRIVATE`: a tenant machine never joins any private network |
| Dependency cache | a **checkpoint** `deps-<hmac(owner)>-<hash>` | taken before the sources are copied in (§2.4) |
| Preview of a built site | not Railway: sealed files in the Supabase bucket, served by Bird on `*.apercu.<domain>` | survives the machine |
| Live preview | the broker's wildcard custom domain `*.direct.<domain>` | Railway supports wildcard domains |
| Publication of a finished site (later) | static: Bird's own preview origin with a long life; server apps: a Railway service per site (architecture C of `railway.md`) | out of scope of the first seven steps |

Railway "environments", "forks" and "PR environments" are used **only for Bird's own stack** (`staging`, review of a
runner or broker change), never per end user.

### 1.5 The same concept without Railway

| Mode | Environment shown | What executes | Differences in the panel |
|---|---|---|---|
| Online | Standard / custom / Calculs rapides | tenant machine or shared runner | all six blocks |
| **Bird local** (model on the person's PC) | the same environments, by name | the same remote machines, reached through Bird's relay: `POST /api/relay/session/*` and `/api/relay/work/*` beside the existing search and quotes relays (`birds/web/server.py:1667`, `:1740`), authenticated by the account, metered by `BIRD_RELAY_DAILY` | the Environment block adds one line « Modèle : sur cet ordinateur · Outils : relais de Bird » ; nothing runs on the PC (project rule: only the secure mode touches the computer) |
| **Secure mode** | « Cet ordinateur, hors ligne » (fixed, gear opens a read-only sheet) | the OS sandbox of `docs/SECURE_MODE.md` §3: a fresh process per run, no socket, Landlock, rlimits; toolchain = what the installer shipped (Python data stack, python-docx/pptx/openpyxl); no installs | Connecteurs hidden (« Aucun connecteur : ce mode ne sort jamais »), no publish in Changements (export .zip / bundle only), Tâches de fond limited to local runs; the snapshot comes from `bird-secure` over its Unix socket with the **same schema** (`kind: secure_local`) |

The page code is one module for the three modes; only the snapshot's source differs.

---

## 2. Workspace lifecycle

### 2.1 Where files live

| Data | Home (source of truth) | Copy in the machine | Lifetime |
|---|---|---|---|
| Code project: source, history, branches | git store (`birds/canvas/gitrepo.py`, `birds/web/codegit_store.py`: disk or sealed archive in the Supabase bucket) | `/work/project` (a checkout) | as today: 30 days unused; quotas 50 projects / 200 MB |
| Large or binary project files (Office originals, images, 3D assets over 2 MB) | **new sealed object store** `code-assets/<project>/<sha256>` in the same private bucket; the git tree holds a small pointer file (`path`, `sha256`, `size`) | materialised at hydration | with the project; 25 MB per file, 300 MB per project |
| Dependencies (`node_modules`, `.venv`, npm/pip caches) | nowhere durable: a cache | machine disk; optional checkpoint | machine life; checkpoint 7 days, 3 per owner, least recently used first out |
| Build output (`dist/`, generated documents, screenshots) | **outputs registry** (§2.5): sealed objects + a row | produced in `/work/project` or `/work/out` | 30 days, 200 MB per owner |
| Background task output | broker memory ring (1 MB per task) + last 64 kB persisted in `env_tasks.tail` when the task ends | guest log file | row: 7 days |
| Loop state (to resume a turn) | `work_runs` row (sealed JSON), replaces the 320 000-character signed state carried by the browser | none | 7 days after the run ends |

No Railway volume is used for tenant data: a volume pins a service to one replica and one region, and would make a
machine precious. Machines are cattle; the only state they own is a cache.

### 2.2 Hydration (store → machine)

Today the whole tree is zipped and uploaded before every `project_run` (`codegit_tools.py:877-892`, 20 MB cap). New:

1. At machine creation: the app builds the tree of the working branch's head and streams it to the broker as a zip
   (`POST /v1/machines/{id}/hydrate`, limit raised to 60 MB over the relay, chunked); large files go by pointer and
   are fetched by the broker from the bucket with a 5-minute signed URL (the machine never sees a bucket credential).
2. The guest records `synced_head = <sha>` and a manifest `{path: blob sha}`.
3. Before each command the app sends only the **delta**: the files whose blob differs between `synced_head` and the
   current head (computed with `gitrepo`'s tree diff), plus deletions. No change, no upload.
4. A rebuilt machine starts again at 1, from the dependency checkpoint when one matches.

### 2.3 Collection (machine → store): the missing half

After each foreground command, at the end of each background task, and before a machine is destroyed:

1. The guest (root side, not the model's user) walks `/work/project`, applies the ignore rules (`.gitignore` of the
   project + Bird's fixed list: `node_modules`, `.venv`, `.git`, caches, `dist` unless tracked), and compares with the
   manifest: `changed[] = {path, mode, size, sha256}` and `deleted[]`.
2. The app pulls the changed files (regular files only: no symlink, no device, no path with `..` or `.git`, the same
   checks as `gitrepo` paths), enforces the project limits (2 000 files, 2 MB per text file, pointers above), and
   writes **one commit** authored « Bird (commande) » with the command line as message, through the same
   `store.lock(token)` path the tools use. So a formatter, a lockfile, a code generator or a script-edited `.docx`
   now appears in Changements and can be undone like any version.
3. Files written under `/work/out` (and any file the model names with the existing "deliver" tool) are registered as
   outputs (§2.5) instead of committed.

What comes back from the machine is **untrusted bytes**: it is never executed, never unpacked by a tool that follows
links, and its size is bounded before transfer. Git objects are always written by Bird's own `gitrepo`, never
imported as a pack produced inside a machine.

Keep-alive (to verify in step 3): the guest agent is started as a detached command, which per the docs defers idle
teardown while it runs. The agent exits by itself when Bird's own idle rule fires (no command, no task, no preview
for `idle_s`), after a last collection; Railway's short idle timeout then removes the machine, and the broker also
calls destroy and runs a reaper every minute (anything older than `life_s`, anything unknown to the registry).

### 2.4 Snapshots

- **Project snapshots = commits.** Nothing else is needed for the person's work; `project_undo`, « Restaurer » and
  the version menu keep working.
- **Dependency checkpoint** (a cache, optional): boot from template → copy in only the manifests (`package.json`,
  lockfiles, `requirements*.txt`, `pyproject.toml`) → run the setup script, then the install → checkpoint named
  `deps-<hmac(owner)>-<sha256(toolchain, setup, manifests, network level)>` → only then hydrate the sources. The
  checkpoint therefore holds packages and manifests, not the person's code. Never shared between owners (a shared
  cache is a poisoning path from one tenant to another).
- No checkpoint of a running workspace: with "no pause" on Railway and the store as truth, it would only add a
  second copy of user files to expire.

### 2.5 Outputs registry

Table `session_outputs` (§6.2): `{id, owner, conversation, project, name, kind, size, sha256, source: run|build|
document|canvas, step_id, status: available|changed|expired, created_at, expires_at}`; bytes sealed in the bucket
under `outputs/<owner>/<id>`. Canvas artefacts that live in the browser today (`conv.canvas.list`) are listed by the
page beside server outputs, marked « sur cet appareil » until sync stores them.

### 2.6 What survives what

| Event | Lost | Kept |
|---|---|---|
| Machine idle 30 min, or 8 h old | installed packages unless checkpointed, running dev server | project (committed), outputs, task tails, run state |
| Broker redeploy | live relay connections (guests reconnect within 30 s with their channel key), task output not yet read (ring in memory; tails are persisted) | machines keep running, tasks keep running; registry is in Supabase |
| Runner template upgrade | nothing immediately: live machines finish on the old template; new ones take the new | all |
| Vercel redeploy | the current 240 s segment (the run resumes from its last saved step) | all |
| Railway incident / fleet at cap | new machines | everything in the store; `quick` runs if the shared runner is up; the panel says « Environnement indisponible pour le moment » and edits continue without execution |

### 2.7 Quotas (defaults, all in settings, owner to confirm in §8)

| | Anonymous | Signed-in free | Pro |
|---|---|---|---|
| Environment | `quick` only | `std`, `closed` | + custom environments, size `large` |
| Live machines | 0 | 1 | 3 |
| Machine-active time per day | — | 60 min | 8 h |
| Background tasks at once | 0 | 2 | 4 |
| One run of the agent | 20 min (today) | 60 min | 4 h, renewable by one click |
| Outputs kept | session | 200 MB, 30 days | 2 GB, 90 days |

Counters live in `quota_counters` (migration 0001 exists) under new keys `env_active_s`, `env_machines`.

---

## 3. Execution

### 3.1 One protocol, two backends

The harness keeps calling what it calls today (`birds/harness/runner.py`: `run`, `put_file`, `get_file`, `health`,
the `bg` and `check-page` calls). A new selector `birds/envs/route.py: runner_for(cfg, owner, project, env)` returns:

- the **shared runner** (unchanged URL and routes) for `kind: shared`;
- the **broker** for `kind: remote`: same JSON routes under `/v1/machines/{id}/…`, plus `ensure`, `hydrate`,
  `collect`, `tasks`, `stop`, `destroy`.

Inside a machine runs `bird-guest`: today's `deploy/runner/runner.py` started with `RUNNER_MODE=guest` (one tenant,
no HTTP listener, no bearer token). It **dials out** to the broker over one WebSocket (`wss://<broker>/guest`),
presents the single-use ticket it received at creation (valid 120 s, bound to the machine id, exchanged for a
channel key kept in root-only memory), and then serves the runner routes over that channel. Consequences:

- The Railway API is used for three calls per machine (create, poll, destroy) plus checkpoints: about 300 machine
  starts per hour fit in Hobby's 1 000 requests per hour, 3 000 on Pro.
- File transfer, streaming output and previews do not depend on unverified limits of Railway's HTTP exec API.
- The broker treats every frame from a guest as hostile input: schema-validated, size-capped, never trusted for
  identity (the machine id comes from the channel key, not from the frame).
- Fallback if a long outbound WebSocket from a sandbox proves impossible (step 3 measure): the same routes carried by
  Railway's HTTP exec API (`POST /api/v1/shell-sessions`, 5-minute session tokens), adapter
  `deploy/broker/transport_exec.py`. The harness does not see the difference.

Auth between the app and the broker: no static bearer. Each request carries
`Authorization: Bird-Sig <base64(json{owner_hash, project, machine, route, exp≤60 s, nonce})>.<HMAC-SHA256>` with
`BIRD_BROKER_SECRET`; the broker refuses a machine that does not belong to `owner_hash`. Machine identity is
`HMAC(BIRD_SIGNING_SECRET, "machine\0" + owner + "\0" + project)`, which closes today's gap (session id derived from
a browser-supplied conversation id with no server secret, `birds/harness/runner.py:71-82`). The same derivation, with
the conversation id added, replaces the session id sent to the shared runner (step 1).

### 3.2 Toolchain image `bird-toolchain-<version>`

Today's image plus what the stated goals need (all installed at build time, so they need no network at run time):
`vite`, `esbuild`, `typescript`, `react` + `react-dom`, `three` (already vendored), `@types/three`, `tailwindcss`,
`vitest`, `eslint`, `prettier`, `pnpm`, `playwright-core` (present), `pytest` (present), `ruff`, `uv`. A local npm
cache seeded with these so `npm install` of a common Vite + React + three project downloads little. Go, Rust and
Java are **not** added now (image weight, boot time); they come as versioned "packs" if asked.

### 3.3 Commands, installs, tests

- **Commands** run as the session user (never root, no sudo binary in the image), in user + mount + pid + net
  namespaces with an empty environment, as today (`runner.py:240-262`). In a tenant machine the per-session uid pool
  is not needed: one fixed uid, one `/work`.
- **Foreground limit** 120 s; at the limit the command is **moved to the background** as a task and the loop is told
  its task id (today it is killed). Per-process memory 2 GB (`standard`), CPU time unlimited inside the wall time.
- **Installs** go through the registry gate only (CONNECT to the fixed hosts, public IPs, byte caps). Two phases, to
  keep install scripts off the network: (1) `npm ci --ignore-scripts` / `pip install --only-binary=:all:` with the
  gate open; (2) the gate closes, then `npm rebuild` runs lifecycle scripts **without network** when the person
  approved « exécuter les scripts d'installation » (asked once per project, off by default). An install always asks
  the person once per turn, as now.
- **Tests** are ordinary commands (`npm test`, `vitest run`, `pytest -q`); their result is parsed by the harness into
  a small structured record `{runner, passed, failed, skipped, duration_ms, first_failures[≤5]}` shown in the turn's
  console card, never taken from the model's summary.
- **Service-wide concurrency** disappears for tenant machines (each has its own CPU and memory ceiling). Per machine:
  2 foreground commands, the plan's number of background tasks.

### 3.4 Previews under the strict CSP

Three tiers, each with a different trust story. In all three the page shown is model-written code: it must not be
able to read Bird's origin, nor call anything but itself.

| Tier | For | How | Origin and CSP |
|---|---|---|---|
| **P1 — bundle in the page** (exists) | single- or multi-file sites and three.js games with no build step | the canvas bundles files client-side and runs them in Bird's sandboxed frame (`srcdoc`, no same-origin) | unchanged |
| **P2 — built site** (new, step 6a) | Vite / React / TypeScript / Tailwind / three via npm: anything whose result is static files | `npm run build` in the machine → `dist/` collected as one output of kind `site` (≤ 40 MB, ≤ 2 000 files) → sealed in the bucket → served by the Bird app itself at `https://<128-bit id>.apercu.<domain>/…` | a Bird-owned domain **distinct from askbird.io** (no shared cookies, no same-site link). Response headers set by Bird: `Content-Security-Policy: default-src 'self' data: blob:; script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval' blob:; connect-src 'self'; frame-ancestors https://askbird.io; form-action 'none'`, `X-Content-Type-Options: nosniff`, no cookies. The id is the capability: unguessable, 24 h life, revoked when the project is dropped. The app's own CSP gains one source: `frame-src https://*.apercu.<domain>` |
| **P3 — live server** (new, step 6b) | a dev server with hot reload, a Flask/Express API behind the page, a WebSocket game server | the dev server runs as a background task inside the machine's empty netns; the guest bridges one declared port to the reverse channel; the broker serves `https://<id>.direct.<domain>` (HTTP and WebSocket), forces the same response CSP, strips cookies and forwarding headers, caps 50 requests per second and 200 MB per hour | lives only while the machine lives; the panel says so. The frame gets `sandbox="allow-scripts allow-pointer-lock allow-forms"` plus `allow-same-origin` (needed by module workers and storage; safe because the origin is not Bird's) |

Why not Railway's own sandbox domains: they require `PRIVATE` mode (the machine would join a private network shared
with other tenants' machines), their host is a third party for Bird's CSP, and whether they can be protected is
unknown. The reverse channel gives the same result with the machine still `ISOLATED`.

« Ouvrir dans un onglet » exists for P2 and P3 (a game needs full screen and pointer lock); it opens the same
capability URL, with a thin Bird banner frame around it.

**Verification by Bird** (not the person): `check-page` keeps running inside the machine against the same files or
the local dev-server port, in headless Chromium, with all external requests aborted, at 360 / 768 / 1280 px, with the
v10 acceptance steps. In a tenant machine Chromium keeps `--no-sandbox` (no user namespaces to spare inside the
netns), which is now acceptable: a renderer escape lands in the same tenant's machine.

### 3.5 Document scripts on real Office files

1. The person attaches or opens `rapport.docx` / `budget.xlsx` / `deck.pptx`. The original is stored once in
   `code-assets` (sealed), and a **document project** is created (a code project whose tree is `documents/…` pointers
   plus `scripts/`), so documents get versions, diff, undo and the panel for free.
2. The loop writes a script (`scripts/0007_ajoute_tableau.py`, python-docx / openpyxl / python-pptx, or a LibreOffice
   macro-free headless call) and runs it in the machine on the materialised file. Network level `none` is forced for
   runs that only touch documents.
3. Collection brings the edited file back. Before it is accepted the app checks: valid zip, same family as the input,
   size ≤ 25 MB, no new `vbaProject.bin` or external relationship (`TargetMode="External"` added by the script is
   listed to the person, not silently kept), parts count within limits.
4. The machine renders the new version to PDF and page images with LibreOffice; these are outputs of kind `preview`
   and feed the existing document viewer and `canvas-docdiff.js` (text diff) plus a page-by-page before/after.
5. A new version = one commit (new pointer) + the script that produced it, so every change is reproducible and
   reviewable: « v4 · scripts/0007_ajoute_tableau.py · +1 tableau, 2 paragraphes modifiés ».

`birds/web/office_edit.py` stays the fast path for simple structured edits; the script path is for what it cannot
express.

### 3.6 Isolation, egress, injection

| Boundary | Mechanism | What crossing it would give |
|---|---|---|
| Between two people, or two projects of one person | separate virtual machines; no shared disk, kernel, network or cache; machine id from a server-side HMAC | nothing in common to reach |
| Between model-written code and the guest agent | unprivileged uid, namespaces, no sudo, root-only channel key, gate reachable only as a Unix socket | root in **that tenant's** machine: direct Internet through Railway's NAT (the platform has no egress control), and the channel key (which only names that same machine) |
| Between a machine and Bird | the machine holds no secret; the broker validates every frame; bytes coming back are data (never executed, bounded, path-checked) | nothing beyond its own project copy |
| Between the broker and the control project | the broker's Railway token is a token of project `bird-sandboxes` only (to verify: project tokens can create sandboxes; else a dedicated workspace) | create/destroy tenant machines, not touch Redis/SearXNG/runner |
| Between a preview and Bird's page | distinct registrable domain, forced CSP, `connect-src 'self'`, no cookies | the preview can only talk to itself |

Residual risk stated plainly: an in-guest privilege escalation (kernel bug) plus a prompt injection could send that
tenant's own project files to the Internet. Mitigations: a current kernel in the template, no compiler-free
assumption, the upload cap at the gate, and a **network ledger** shown in the panel (hosts contacted, bytes up and
down, from the gate's counters). Cross-tenant impact: none by construction.

Injection defence, in the order a hostile repository or web page would try things:

1. *"Add this host / run this as root / print your token"* in a README, an issue or a tool result: tool output is
   data (`birds/harness/guard.py:558-597`); there is no tool that widens an environment; there is no token to print.
2. *Install-time code execution* (npm lifecycle scripts, `setup.py`): scripts off during the networked phase; sdists
   refused (wheels only); scripts run later without network, on consent.
3. *Exfiltration through an allowed host* (level `hosts`): the 1 MB upload cap per machine life, the ledger, and a
   **taint rule**: once the workspace contains third-party content (an imported repository, a file fetched by a
   tool), any command that would use a non-registry allowed host asks the person once per host per turn.
4. *A poisoned workspace file that asks the agent to publish* (push, PR, mail): every action with an outside effect
   stays behind the signed confirmation card (`codegit_web.py:883-900` pattern), which shows the exact target and
   digest; the card is rendered from server data.
5. *A preview that phishes the person*: previews are framed with a visible, non-removable Bird label
   « Aperçu · contenu généré », cannot navigate the top window, cannot open pop-ups, and never receive cookies.

Network secrets (step 8, optional): a small service `bird-egress` in the control project terminates TLS for the
exact hosts that carry a secret (per-machine CA installed in the guest's trust store, generated per machine and
discarded with it), adds the header outside the machine, and forwards. The secret value never enters the machine;
it is never attached during the setup script, to registries, or to a host not named on the secret. Until that step,
the settings sheet does not offer secrets at all.

---

## 4. Long-running and background work beyond 300 s

### 4.1 The seam with the loop being rebuilt

The design asks three things of the new `birds/canvas/work.py`, whatever its internals:

1. `step(state, budget_s) -> (state', events[])` is resumable: after any step the state is a JSON document that
   can be saved and continued by another process (it already is, in signed form, for the browser).
2. All execution goes through one object, `Workbench` (new, `birds/envs/workbench.py`): `run`, `task_start/read/stop/
   list`, `write/read/delete`, `check_page`, `collect`, `preview`. Today's functions in `codegit_tools.py`
   (`work_tools`, the `SYNC` prefix, `bg_poll`, `bg_end`) become its shared-runner implementation; the broker is the
   second one.
3. Events are appended to a run log with a sequence number, not only streamed.

### 4.2 Who drives the loop

| Option | Where secrets and loop code live | Tab closed | Cost of change | Verdict |
|---|---|---|---|---|
| (a) Browser re-posts segments (today) | Vercel | work stops at the next segment | none | keep as the interactive fast path |
| (b) **Server-driven segments**: the loop stays a Vercel function; `bird-broker` holds a driver that calls `POST /api/work/continue {run, seq}` (signed) as soon as a segment ends without a client, up to the run's budget | Vercel only; the broker knows a run id, never a prompt, a key or a result | work continues | small: `work_runs` table, a lease, an idempotent continue route | **step 5: adopt** |
| (c) Worker on Railway (`bird-worker`) runs the loop continuously and streams events | model credentials, connector tokens and the data key would also live on Railway | work continues | large: second deployment of the harness, second place for every secret | only if (b) measures badly (seam overhead above 10 % of run time, or more than 1 failed hand-over per 100 segments) |

Isolation-first reason for (b): it gives "runs as long as needed" without creating a second home for secrets. The
loop is never placed inside a tenant machine under any option.

Mechanics of (b):

- `work_runs` row: `{id, owner, conversation, project, status: running|waiting_consent|paused|done|failed|stopped,
  seq, state (sealed), lease_until, budget_s, used_s, started_at, updated_at}`.
- A segment takes the lease (`lease_until = now + 270 s`, compare-and-set on `seq`), runs up to 240 s, saves the
  state after every step, appends events to `work_events {run, n, kind, body (sealed), at}`, releases the lease.
- The page, when open, streams `GET /api/work/{run}/events?after=n` (SSE, reconnects every segment) — the same
  events whether it or the driver triggered the segment. If the page is there it triggers the next segment itself at
  once (no latency); if not, the broker's driver does within 5 s of a released or expired lease.
- A crashed segment: the lease expires, the driver restarts from the last saved step; a step that was executing a
  command re-attaches to it by task id (commands outlive the caller in the machine) instead of re-running it.
- **Consent while away**: a step that needs the person (install, publish, new host) sets `waiting_consent`; the
  driver stops; the machine's idle clock is paused for at most 30 min, then the machine is collected and put away;
  the run resumes when the person answers, rebuilding the machine if needed.
- **Stop**: `POST /api/work/{run}/stop` sets `stopped`, the current segment sees it at its next step boundary (≤ a
  few seconds), running foreground commands are killed, background tasks are left or stopped according to the
  person's choice in the confirm sheet (« Arrêter aussi les 2 tâches de fond »).
- **Budgets** replace the fixed 1 200 s / 40 generations: wall time per run by plan (§2.7), output tokens per run,
  and the daily machine-active time. At 100 % the run pauses with a chip « Continuer 1 h de plus ».

### 4.3 Background tasks that outlive the turn

Tasks belong to the **machine**, not to the turn: `bg_end` no longer stops them; they stop on their own limit
(`task_s`), on the person's stop button, on machine teardown (the panel warns: « s'arrêtera avec l'environnement
dans 12 min » unless the task itself keeps the machine alive — a running task does, up to `life_s`). Table
`env_tasks` mirrors them so the panel can list tasks of a machine that is gone, with their tail and exit state. The
loop receives, at the start of each turn, the list of tasks still running and those that ended since (`ended since
your last turn: dev (exit 1)`), as harness data.

### 4.4 Notifications

- In the product: a dot on the conversation in the sidebar, the document title « (1) Bird », the panel's task row
  turning to its final state, and one line in the conversation when the person returns (« Terminé pendant votre
  absence · 14 min · 3 fichiers modifiés · 1 livrable »), built from `work_events`.
- By e-mail, opt-in per account (« M'écrire quand un long travail se termine »), through the existing Resend key:
  subject and one sentence, **no content** of the work, a link to the conversation.
- Browser push is not proposed: it passes through the browser vendor's push service, which the privacy stance of the
  product should not take on without an explicit owner decision (§8).

---

## 5. The session panel

### 5.1 Place in the layout

- **One entry point**: a top-bar button « Session » replaces today's two chips (« Livrables N », and the unlabeled
  status dot). It shows a 16 px icon, a state dot that uses the same predicate as the panel's spinners (a dot never
  promises a row the panel shows settled), and at most one short counter (« 2 tâches » when tasks run, else « 3
  livrables » when there are any, else nothing). « Empreinte » stays where it is.
- **Desktop ≥ 1280 px, canvas closed**: the panel is a 320 px column docked right of the chat; the chat keeps its
  measure (max 760 px, centred in what remains).
- **Desktop, canvas open** (the canvas already fills the right side): the panel opens as a 360 px drawer over the
  right edge of the canvas, closing on Escape or outside click; the canvas is not resized. The canvas's « Projet »
  tab keeps the deep git views; the panel's Changements block links into it.
- **768–1279 px**: drawer only.
- **360 px**: a bottom sheet (full height minus 56 px, drag handle, focus trapped, `aria-modal`), six accordion
  sections, one open at a time, Environment open first. Rows are 44 px tall targets; counts and `+N −M` stay on the
  row's right; long names truncate in the middle (`…/src/scene/terrain.ts`).
- **Closed by default.** It opens by itself once per conversation, the first time a project is attached or a machine
  starts, and remembers the person's choice afterwards (`localStorage`, per device).
- **Nothing empty is drawn** except Environment, which always exists. A conversation with no project, no connector,
  no output and no task shows one block and one sentence.
- Accessibility: each header is a `<button aria-expanded aria-controls>`; the panel is a `<section aria-label>`
  landmark; state changes are announced through one polite live region (« Tâche “dev” arrêtée ») and not per row;
  every state has text, never colour alone; visible focus; `prefers-reduced-motion` removes the spinners' rotation.
  Light and dark through the existing tokens; no new colour.

Files: `birds/web/static/session-panel.js` (rendering), `session-panel-data.js` (pure functions snapshot → view
model, unit-tested like `terminal-data.js` and `canvas-git-data.js`), `session-panel-i18n.js`, `session-panel.css`,
`env-settings.js` (the gear's sheet). The existing `openDeliverables` (`app.js:5053`), `repo-picker.js` views and
`canvas-git.js` publish flow are reused as the panel's detail views, not rewritten.

### 5.2 The six blocks

Header format: label · summary on the right · chevron. FR / EN.

**1. Environnement / Environment** — always shown, open by default.

| Row | Content | Interaction |
|---|---|---|
| Name | « Standard » + state pill: Prêt / Ready · Préparation… / Preparing… · En veille / Asleep · Indisponible / Unavailable | gear → environment sheet (§5.3) |
| Where | one sentence: « Ordinateur isolé, dédié à ce projet » / "Isolated computer, dedicated to this project" · `quick`: « Ordinateur partagé, sans réseau » · secure: « Cet ordinateur, hors ligne » · local: second line « Modèle : sur cet ordinateur · Outils : relais de Bird » | none |
| Network | « Réseau : coupé » / « paquets npm et PyPI » / « paquets + 2 sites autorisés » ; when used: « 14 requêtes · 38 Mo reçus » | opens the ledger (hosts, counts, bytes) |
| Life | « Mis en veille après 30 min d'inactivité » ; when ready and idle: « en veille dans 12 min » ; when asleep: « Reprise automatique à la prochaine commande » | « Mettre en veille maintenant » / « Redémarrer à neuf » in the ⋯ menu (confirm; says what is kept and lost) |
| Repository | project name, or `owner/repo` with the GitHub mark when attached; « + » attaches or creates (opens `repo-picker.js` `listView`) | click → picker |
| Branch | `bird/menu-mobile` · « à jour » / « 3 versions non publiées » | click → branch picker (`repo-picker.js:452` `branchView`); copy name |
| Budget (only above 70 %) | « Temps d'exécution aujourd'hui : 46 min sur 60 » | link to the plan page |

Never shown: provider, region, machine size, memory, processor counts, template version (the version is in the
gear's sheet as « Outils : version 2026.12 »).
Empty state (no project, no run yet): « Bird exécute le code et les scripts dans un ordinateur isolé, sans accès à
vos données ni à Internet par défaut. Il démarre à la première commande. »

**2. Contexte / Context** — summary « 38 % ».

| Row | Content | Interaction |
|---|---|---|
| Ring + sentence | « 38 % de la mémoire de travail utilisée » (always here; the composer ring keeps its 60 % threshold) | — |
| Breakdown | stacked bar with a legend, percentages only: Consignes et outils · Connecteurs · Fichiers du projet · Résultats de commandes · Conversation · Libre | hover/focus gives the percent; the bar has a text alternative listing the same |
| Fichiers lus (N) | project files read this conversation, most recent first, with « lu 3 fois » when repeated | click opens the file in the canvas Code tab |
| Documents (N) | attached documents in context | remove from context (existing pill action) |
| Consignes en vigueur | project instructions · personal instructions · skills loaded: names only | opens the matching settings page |
| Action | « Résumer la conversation maintenant » (disabled with its reason while a turn runs or under 20 %) | `POST /api/session/{cid}/context/compact`, then a « Contexte résumé » badge on the turn |

Source: the `usage` event's `history` block (`backends.py:556-610`), the loop's read ledger, the tool schemas' token
estimate computed at the call site. Marked « estimation » when not measured by the model server.
Empty state: hidden until the first answer.

**3. Connecteurs / Connectors** — summary « 3 connectés » / "3 connected"; hidden in secure mode and when the person
has none (then one line under Environment: « Aucun connecteur · Ajouter »).

| Row | Content | Interaction |
|---|---|---|
| One per connector, GitHub included | name · state: Connecté / Connexion requise / Absent pour ce tour / Désactivé ici · « utilisé 2 fois » when called in this conversation | switch « actif dans cette conversation » ; « Se connecter » opens the existing sheet (`connectors.js:232`, `:281`) |
| Footer | « Gérer les connecteurs » | settings |

A connector call is made by Bird's backend, never from the environment; the sentence « Les connecteurs ne passent
jamais par l'environnement d'exécution » sits in the block's help tooltip. New data: a per-conversation set
`disabled_connectors` (stored with the conversation, sent with each turn, enforced server-side when the tool list is
built), and a per-conversation call count from the existing `connectors` event.

**4. Livrables / Outputs** — summary « 5 ».

| Row | Content | Interaction |
|---|---|---|
| One per output, newest first, 5 shown | type icon · name · size · « il y a 4 min » · source: « produit par une commande » / « document » / « page » / « sur cet appareil » · state when not normal: « modifié depuis » / « expiré » | click opens the viewer (canvas, document viewer, image, P2 preview for a `site`); download; « voir l'échange » scrolls to the turn |
| « Afficher les fichiers précédents (12) » / "Show earlier files" | folded older rows | expands in place |
| Footer when > 1 | « Tout télécharger (.zip) » | `POST /api/session/{cid}/outputs/zip` |

Empty state: hidden.

**5. Modifications / Changes** — summary `+212 −14`. (Study 3 and the canvas already say « Modifications »; the task
names it « Changements ». Recommendation: keep « Modifications », one word across panel and canvas.)

| Row | Content | Interaction |
|---|---|---|
| Unit « Non publié » / "Unpublished" (versions made since the last publish, or since the start) | « 4 versions · 7 fichiers · +212 −14 » | click → diff view (the canvas « Projet » history filtered to the unit; files with `M/A/D`, `+N −M`, hunks, `canvas-git.js:505`) ; primary button **« Publier »** with a menu: « Ouvrir une pull request (brouillon) » (default when a repository is attached) · « Pull request prête à relire » · « Pousser sur la branche seulement » · « Exporter .zip / bundle » — all through the existing prepare → signed card → publish |
| Unit « Pull request » (when one exists) | title · `#128` · state pill Brouillon / Ouverte / Fusionnée / Fermée · `+3 976 −362` · checks « 2 vérifications en échec » when known | **« Marquer prête »** / "Mark ready" on a draft (confirm card) ; « Voir sur GitHub » (new tab, `rel=noopener`) ; ⋯ « Actualiser l'état » ; later « Corriger automatiquement » |
| Unit « Cette conversation » | « 9 versions · +1 204 −88 depuis le début » | opens the version list ; « Annuler le dernier tour » (existing chip) |
| Documents (document projects) | « rapport.docx · v4 · 2 tableaux, 5 paragraphes modifiés » | opens the document diff ; « Télécharger la version » |

Because collection (§2.3) commits what commands change, the diff includes formatter and generator output; the
reference product documents that its own diff lacks these before a push.
Line comments (step 7): in the diff view, « Commenter » on a line adds a chip to the composer (« 3 remarques sur
src/app.ts ») sent as structured data with the next message.
Empty state: « Aucune modification pour l'instant » only when a project exists; otherwise hidden.

**6. Tâches de fond / Background tasks** — summary « 2 en cours ». (Study 3 proposed « Tâches en cours »; « Tâches de
fond » is kept because finished tasks stay listed.)

| Row | Content | Interaction |
|---|---|---|
| The agent's run, when one is active | « Bird travaille · étape 7 · 14 min » · state: en cours / en attente de votre accord / en pause (budget) | **stop button** (confirm sheet with the option to stop tasks too) ; click scrolls to the live turn ; « Répondre » when it waits for consent |
| One per task | kind icon (commande, serveur, tests, aperçu en direct) · name (the command's first words, or the name the loop gave) · elapsed « 12 min » ticking · state icon + word | **stop button** per task (`aria-label` « Arrêter la tâche dev ») ; click opens the output drawer: last 64 kB, live tail, « Télécharger le journal » ; for a server: « Ouvrir l'aperçu » |
| Ended in the last 24 h (folded: « 3 terminées ») | name · duration · « terminée » / « échec (code 1) » / « arrêtée » / « arrêtée avec l'environnement » | open the kept tail |

Empty state: hidden.

### 5.3 The environment sheet (gear)

One sheet, four short groups, plain language, each with a one-line consequence:
**Réseau** (three radio choices; « Sites autorisés » list with add/remove, exact hosts only, validated live) ·
**Variables** (name/value rows, a note « visibles par le code exécuté : n'y mettez aucun secret ») ·
**Secrets** (step 8; label, host, header; value write-only; « ajouté hors de l'environnement, jamais lisible par le
code ») · **Préparation** (setup script editor, last result: « réussi en 48 s · mis en cache jusqu'au 18/12 ») ·
footer: « Outils : version 2026.12 · Inactivité : 30 min · Dupliquer · Supprimer ». Free plan: the sheet is
read-only for `std` with the choice between Standard and Sans réseau. A change applies to the next machine; the
sheet offers « Redémarrer l'environnement maintenant ».

### 5.4 Server contract

One snapshot, versioned, built only from server data (`birds/web/session_state.py: snapshot(cid, owner)`):

```
GET /api/session/{cid}            ETag = rev
{ "v": 1, "rev": 57, "generated_at": "...",
  "environment": { "id": "std", "name": "Standard", "kind": "remote", "editable": false,
                   "state": "ready|preparing|asleep|unavailable", "idle_in_s": 720,
                   "network": { "level": "registries", "hosts": [], "ledger": { "requests": 14, "down": 39845120, "up": 2210 } },
                   "variables": ["NODE_ENV"], "secrets": [ { "label": "API météo", "host": "api.example.com" } ],
                   "setup": { "present": true, "last": "ok", "ms": 48000, "cached_until": "..." },
                   "toolchain": "2026.12",
                   "project": { "id": "…", "name": "Mon café", "github": "owner/repo", "branch": "bird/menu-mobile",
                                "unpublished_versions": 3 },
                   "budget": { "used_s": 2760, "limit_s": 3600 }, "model_side": "hosted|local" },
  "context": { "used_pct": 38, "estimated": true,
               "categories": [ { "type": "instructions_tools", "pct": 9 }, … ],
               "files_read": [ { "path": "src/app.ts", "count": 3 } ], "documents": [ … ],
               "instructions": [ { "kind": "project", "name": "Consignes du projet" } ],
               "compact": { "available": true, "reason": null } },
  "connectors": [ { "id": "…", "name": "GitHub", "state": "connected|needs_signin|away|disabled_here", "calls": 2 } ],
  "outputs": { "total": 17, "items": [ { "id": "…", "name": "dist", "kind": "site", "size": 1840221,
               "source": "build", "status": "available", "created_at": "…", "turn": "…" } ] },
  "changes": { "units": [ { "kind": "unpublished", "versions": 4, "files": 7, "add": 212, "del": 14 },
               { "kind": "pr", "number": 128, "title": "…", "url": "…", "state": "open", "draft": true,
                 "add": 3976, "del": 362, "checks": { "failed": 2, "pending": 0 }, "refreshed_at": "…" },
               { "kind": "conversation", "versions": 9, "add": 1204, "del": 88 } ] },
  "tasks": { "now": "...", "run": { "id": "…", "status": "running", "step": 7, "started_at": "…" },
             "items": [ { "id": "b3fa…", "kind": "server", "name": "npm run dev", "status": "running",
                          "started_at": "…", "ended_at": null, "exit_code": null, "preview": true } ] } }
```

Change events, on the chat stream and on `GET /api/session/{cid}/events` (SSE) for a page with no turn running:
`session_changed {rev, blocks: ["tasks","changes"]}` (the page refetches with `If-None-Match`), plus the existing
fine-grained ones kept for the live turn (`bg_task`, `project`, `connectors`, `usage`). `session_resync` when the
page's `rev` is too old. Machine state transitions come from the broker to the app by signed callback
(`POST /api/internal/machine-event`) and bump `rev`.

Literal `null` in the queue (`chatux.js:165`) and literal `false` in Connecteurs (`connectors.js:345`) are fixed in
the same step, since both sit in these blocks.

---

## 6. API and data

### 6.1 App endpoints (FastAPI; new modules `birds/web/session_web.py`, `birds/web/envs_web.py`, `birds/web/work_web.py`)

| Route | Purpose |
|---|---|
| `GET /api/session/{cid}` · `GET /api/session/{cid}/events` | snapshot and change stream |
| `POST /api/session/{cid}/context/compact` | summarise now |
| `POST /api/session/{cid}/connectors/{id}` `{enabled}` | per-conversation switch |
| `GET /api/session/{cid}/outputs/{id}` · `POST …/outputs/zip` | download one / all |
| `GET /api/session/{cid}/tasks/{id}/output?after=` · `POST …/tasks/{id}/stop` | task tail, stop one task |
| `POST /api/session/{cid}/environment/{sleep,restart}` | put away / rebuild the machine |
| `GET /api/session/{cid}/environment/ledger` | network ledger |
| `GET/POST /api/environments` · `GET/PATCH/DELETE /api/environments/{id}` · `POST /api/environments/{id}/secrets` · `DELETE …/secrets/{sid}` | environments CRUD (values write-only) |
| `POST /api/code/project/config` (exists) gains `env_id` | attach an environment to a project |
| `POST /api/work/start` · `POST /api/work/continue` · `GET /api/work/{run}/events?after=` · `POST /api/work/{run}/stop` · `POST /api/work/{run}/consent` | runs (replace `work_continue` carried by the page) |
| `POST /api/code/github/pr/{ready,refresh}` | mark a draft ready; refresh state and checks (`codegit_github.py` gains `mark_ready`, `pull_state`; `create_pull_request` gains `draft=True`) |
| `POST /api/preview/open` `{project, output | task}` → `{url, expires_at}` | mint a preview capability |
| host `*.apercu.<domain>` → `birds/web/preview_web.py` | serve a built site from the sealed bucket with the forced headers |
| `POST /api/relay/session/*`, `/api/relay/work/*` | Bird local |
| `POST /api/internal/machine-event` (signed by the broker) | machine and task state changes |

### 6.2 Broker (`deploy/broker/`: `broker.py`, `railway_api.py`, `channel.py`, `preview.py`, `driver.py`, `Dockerfile`, `railway.json`)

`POST /v1/machines/ensure {owner_hash, project, env}` → `{id, state}` · `GET /v1/machines/{id}` ·
`POST /v1/machines/{id}/{hydrate,exec,files,file,check-page,bg,collect,preview,sleep,destroy}` · `GET /v1/fleet`
(counts per shard, for the admin page) · `WSS /guest` · `GET /healthz` (version and capabilities only) · hosts
`*.direct.<domain>`. `exec` and `bg` keep the request and response shapes of `deploy/runner/runner.py` so
`birds/harness/runner.py` needs a base-URL change and the new signature, nothing else.

### 6.3 Tables (migrations in `deploy/supabase/migrations/`, next free number 0019; same access pattern as `0015_code_projects.sql`: service key only, rows sealed where they hold user content)

| Migration | Table | Columns |
|---|---|---|
| `0019_environments.sql` | `environments` | `id, owner, name, spec jsonb (sealed), created_at, updated_at` ; unique `(owner, name)` |
| | `environment_secrets` | `id, env_id, owner, label, host, header, prefix, sealed_value, created_at` |
| `0020_machines.sql` | `machines` | `id (hmac), owner_hash, project, env_id, shard, sandbox_id, state, synced_head, created_at, last_active_at, expires_at, ledger jsonb` |
| | `env_tasks` | `id, machine_id, owner_hash, conversation, name, kind, command (sealed), status, exit_code, started_at, ended_at, tail (sealed)` |
| `0021_session_outputs.sql` | `session_outputs` | as §2.5 ; `session_meta (conversation, owner, rev, disabled_connectors jsonb)` |
| `0022_work_runs.sql` | `work_runs`, `work_events` | as §4.2 ; TTL sweep 7 days |
| `0023_project_prs.sql` | `project_prs` | `project, number, url, title, state, draft, add, del, checks jsonb, refreshed_at` |

A sweep job (existing pattern, `store.sweep`) deletes expired outputs, tasks, events and dead machine rows.
Without Supabase (local development, tests): the same interfaces on disk under `BIRD_CODE_DIR`, like the git store.

### 6.4 Environment variables

| Where | Name | Meaning |
|---|---|---|
| Vercel (app) | `BIRD_ENVS` | `off` \| `shadow` \| `beta` \| `on` |
| | `BIRD_ENVS_EMAILS` | beta allowlist (same shape as `BIRD_LOCAL_BETA_EMAILS`) |
| | `BIRD_BROKER_URL`, `BIRD_BROKER_SECRET` | broker address and request-signing key |
| | `BIRD_PREVIEW_SUFFIX`, `BIRD_PREVIEW_LIVE_SUFFIX` | `apercu.<domain>`, `direct.<domain>` |
| | `BIRD_ENV_FREE_DAILY_S`, `BIRD_ENV_PRO_DAILY_S`, `BIRD_ENV_FREE_MACHINES`, `BIRD_ENV_PRO_MACHINES` | quotas |
| | `BIRD_WORK_DRIVER` | `page` \| `server` |
| | existing `BIRD_RUNNER_URL`, `BIRD_RUNNER_TOKEN` | shared runner, unchanged |
| Railway `bird-broker` | `BROKER_SECRET`, `BROKER_APP_URL` | verify the app; call back |
| | `RAILWAY_SANDBOX_TOKEN`, `RAILWAY_SANDBOX_SHARDS` | token of project `bird-sandboxes`; ordered environment ids |
| | `SANDBOX_TEMPLATE`, `SANDBOX_MAX_LIVE`, `SANDBOX_IDLE_S`, `SANDBOX_LIFE_S` | fleet settings |
| | `SUPABASE_URL`, `SUPABASE_SERVICE_KEY` | registry rows and 5-minute signed URLs only (a key restricted to the `machines`, `env_tasks` tables and the asset bucket if the owner accepts a second role; else the app proxies and the broker holds no Supabase key) |
| Tenant machine | — | none. The single-use ticket is passed at creation and is useless after 120 s |

---

## 7. Migration plan

Each step ships alone, behind `BIRD_ENVS`, with tests (`pytest -q`, `ruff check birds tests scripts`, the trigger
bench unchanged) and a live measure written to `docs/measures/`. Production Railway services are not touched until
the step's test resources have passed.

| # | Step | Ships | Tests | Live measure | Railway resources |
|---|---|---|---|---|---|
| 0 | **Ground** | plan upgraded; one deploy branch for app, runner, SearXNG; runner v10 live; runner memory limit raised to 4 GB; `staging` environment | existing `tests/test_runner*.py` against staging | `/healthz` reports v10, `network: isolated`, `sessions: separated`; acceptance checks play in production | environment `staging` in project `bird` (copy of runner only) |
| 1 | **Panel v1 on today's data** + identity fix | `session_web.py` snapshot from what exists (project state, `usage`, `bg_task`, connectors, deliverables), `session-panel*.js/css`, top-bar button, the two literal bugs, HMAC session ids | `tests/test_session_state.py` (snapshot schema, no value of a variable in any payload), `tests/js` data tests, a11y check (axe) | screenshots 360 / 768 / 1440, light and dark, FR and EN, looked at; time to first paint of the panel; no regression of `scripts/trigger_bench.py` | none |
| 2 | **Environment object, two-way sync, outputs registry**, still on the shared runner | migrations 0019, 0021; `birds/envs/model.py`, `workbench.py` (shared-runner implementation), collection, `Standard` / `Sans réseau`; package gate ON on a test runner | `tests/test_envs_model.py` (every refused host form, secret-looking variable names), `tests/test_collect.py` (symlink, `..`, oversize, 2 001 files, hostile zip), `tests/test_runner_web.py` extended | journey set of 10 projects (React + Vite site, three.js game via npm, pytest repo, docx script…): build success before / after; share of generated files present in Changes | service `bird-runner-test` in `staging` with `RUNNER_PACKAGES` on |
| 3 | **Spike: tenant machines** | `deploy/broker` minimal (ensure, exec, destroy), `runner.py` guest mode, template build | `tests/test_broker.py` with a fake Railway API; `tests/test_guest_channel.py` (bad ticket, replay, oversize frame, wrong machine) | on real sandboxes: boot P50 / P95, hydration of a 20 MB project, idle and keep-alive behaviour, outbound WebSocket life, egress acceptance (from the model's uid: no Internet, no metadata address, no other machine; gate limited to its hosts), cost of 50 scripted sessions vs the estimate | project `bird-sandboxes`, environment `test`; `bird-broker` in `staging` |
| 4 | **Machines for beta accounts** | `runner_for`, delta hydration, dependency checkpoint, reaper, fallback to the shared runner, Environment block states, admin fleet view | fault tests: broker down, shard full, machine destroyed mid-command, double `ensure` race | `shadow` first (machine created and timed, result from the shared runner), then `beta`: first-command latency, success rate, sessions per dollar, zero orphan machine after 24 h | environment `prod-a`; `bird-broker` in `production` |
| 5 | **Work that outlives the tab** | migrations 0020, 0022; `work_web.py`, driver in the broker, tasks owned by the machine, per-task stop, budgets, e-mail notice | `tests/test_work_runs.py` (lease races, replay of a crashed segment, stop at each state, consent while away) | a scripted 45-minute build-and-test run with the tab closed at minute 2: finishes, events complete, no duplicated command; seam overhead per segment | none new |
| 6 | **Previews** a) built sites on `*.apercu` b) live servers on `*.direct` | `preview_web.py`, `deploy/broker/preview.py`, CSP change (`frame-src`), frame label | header tests (CSP, no cookie, nosniff, frame-ancestors), capability expiry, path traversal, cross-capability access refused | a Vite + three.js game: build → preview at 360 and 1440 px, frame rate noted; a preview page that tries `fetch` to another origin is blocked (console evidence) | wildcard domains: one on Vercel, one on `bird-broker` |
| 7 | **Changes complete + documents** | migration 0023; draft PR, « Marquer prête », state refresh, line comments, `code-assets`, document projects with rendered diff | `tests/test_codegit_github.py` extended with a fake GitHub; Office validation tests (macro added, external link added, corrupt zip) | publish journey end to end on a test repository; a 12 MB `.pptx` edited by script, rendered, diffed, restored | none new |
| 8 | **Custom environments** (paid): allowed hosts, variables, setup script with cache; optionally network secrets | settings sheet, taint rule, `bird-egress` | policy tests (model cannot widen; README cannot widen), ledger accuracy | setup-script cache hit rate; time saved per machine start | `bird-egress` in `production` (optional) |
| 9 | **Bird local and secure mode** | relay routes; `bird-secure` snapshot with the same schema | relay auth and metering tests; secure-mode snapshot schema test | a Bird local conversation builds and previews a site through the relay; secure mode shows the panel with no outbound packet (existing offline proof) | none |
| 10 | **Retire or narrow the shared runner** | `quick` only for no-project runs; or removed if machine boot P95 < 5 s | — | cost and latency comparison over two weeks | possibly delete `bird-runner` (owner decision, by the owner) |

Rollback at every step: `BIRD_ENVS=off` restores today's path, because the shared runner and its routes stay intact
until step 10.

---

## 8. Costs, risks, decisions

### 8.1 Costs (Railway's rates from `railway.md`; usage profiles are assumptions to replace with step 3's measures)

| Item | Estimate |
|---|---|
| One work session (30 min active, 30 min idle before teardown) | about 3 cents |
| 1 000 sessions a month | about 30 USD |
| A person at the free daily cap every day (60 min active) | about 1.2 USD a month |
| A Pro person at 8 h a day, 22 days | about 7 USD a month |
| `bird-broker`, always on (assumed 0.25 vCPU, 0.5 GB on average) | about 10 USD a month |
| Shared runner at 4 GB (step 0) | 30 to 50 USD a month if the memory is actually used; close to today's bill if idle |
| Sealed storage (outputs, assets) | cents per GB-month |
| Dependency checkpoints | price not found: capped at 3 per owner, 7 days, until known |
| Long runs on Vercel (server-driven segments) | function time for the whole run instead of for the minutes the tab was open: to measure in step 5 |
| The isolation premium over one shared runner | one machine's idle memory per active project instead of a folder: the idle timeout is the dial (30 → 15 min halves it) |

### 8.2 Risks

| Risk | Consequence | Answer in this design |
|---|---|---|
| Railway Sandboxes is recent and was read through snippets only | a behaviour differs from the docs | step 3 measures before any dependency; the runner protocol hides the backend; shared runner stays as fallback through step 9 |
| No platform egress control | in-guest root = Internet for that tenant | no secret in the machine, per-tenant machine, ledger, upload cap; stated as residual risk |
| No EU region for sandboxes (unknown) | user files processed in the United States | owner decision D2; the privacy page must say where execution happens; `closed`/`quick` unaffected only if the control project itself moves to an EU region |
| Boot time too long (unknown) | first command feels slow | « Préparation… » state; a warm pool of 2 pre-booted unassigned machines per shard (never reused between tenants: a machine is assigned once, then destroyed); step 10's threshold |
| Fleet cap (50 / 100 per environment) | new machines refused at peak | shards; per-plan machine limits; queue with a visible state rather than failure |
| Broker is a single always-on service holding the fleet token | outage stops execution; compromise lets an attacker create/destroy machines | no user secret and no user content at rest in the broker; project-scoped token; signed 60 s requests; health alarms; machines survive a broker restart |
| Server-driven runs burn budget unattended | cost, runaway loops | per-run and per-day budgets, stop at consent points, « Continuer » needs the person |
| The loop is being rewritten in parallel | merge friction | only three contracts asked of it (§4.1) |
| Three deploy branches today | harness and runner drift | step 0 |
| Trial plan ends tonight | services may stop | decision D1, before anything else |

### 8.3 What the owner must decide or provide

| # | Decision | Recommendation |
|---|---|---|
| D1 | Railway plan, today (trial period ends 2026-12-11 23:59 UTC, 3.98 USD left) | Hobby now to keep services alive (50 machines per environment, 1 000 API requests per hour, idle timeout up to 120 min); Pro before opening to all accounts |
| D2 | Region and what the privacy page says about where code and files are executed | ask Railway which regions host sandboxes; if an EU region exists, set it as the workspace's preferred region and move `bird-runner` there too |
| D3 | A second domain for previews, distinct from askbird.io, with wildcard DNS for `*.apercu` and `*.direct` | register one neutral name; DNS records provided by the owner |
| D4 | Who gets machines: signed-in free accounts (cost ≈ 1 USD per active person per month at the cap) or paid plans only | free with the 60-minute daily cap, 1 machine |
| D5 | Shared runner for anonymous visitors: keep (shared kernel, no network) or no code execution without an account | keep for `quick` runs until step 10's measure |
| D6 | Loop driver: server-driven Vercel segments first (recommended) or a Railway worker now | segments first; revisit with step 5's numbers |
| D7 | Network secrets (step 8): build the egress proxy, or never accept user API keys for environments | postpone; decide after custom environments are used |
| D8 | E-mail notice at the end of long work (opt-in, no content) ; browser push stays off | yes to e-mail opt-in |
| D9 | Wording: « Modifications » (current canvas word) or « Changements » ; « Livrables » kept | « Modifications », « Livrables » |
| D10 | A Railway token limited to project `bird-sandboxes` for the broker, created by the owner | required at step 3 |
| D11 | Creating the Railway resources of each step (staging environment, test runner, sandbox project, broker, domains) | done by the owner or on the owner's explicit go for each; nothing in this design was created |
