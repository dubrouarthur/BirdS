# DECISION — Bird environments on Railway and the session panel

Date: 2026-12-11. Author: the deciding architect. Inputs: `bird-today.md`, `railway.md`, `panel-study.md`,
`design-1.md` (isolation first), `design-2.md` (simplicity first), `design-3.md` (product first), all in this folder;
the repo `/home/user/BirdS` at `be519af` (read only); Railway docs through the MCP `search-docs` (snippets) and
read-only Railway calls (`list-projects`, `list-services`, `get-bill`). Nothing was changed in the repo, on Railway,
Vercel or Supabase. Nothing in this document was built or run.

Marks used: **[V]** verified today (repo file or Railway docs snippet or Railway read call) · **[U]** unverified
assumption (a measure is named for it) · **[O]** needs the owner.

---

## 0. The decision in one page

**Name: "un runner privé par projet, même contrat".**

1. **Environment = a saved policy, not a machine** (network level, non-secret variables, setup script, limits).
   It lives in the project's sealed metadata (`meta["env"]`), changes only through a signed confirmation card, never
   from model text. Workspace = a disposable cache. **Git store = the only source of truth.** (All three designs
   agree; kept.)
2. **Two built-in environments online.** « Calcul »: today's shared `bird-runner`, no network, for runs without a
   project and for visitors. « Atelier »: **one Railway Sandbox (a VM) per account + project**, in which the *same*
   runner (v11) runs and is reached **over the same HTTP contract** (`/v1/exec`, `/v1/files`, `/v1/file`, `/v1/bg`,
   `/v1/check-page`, `/healthz`) on the sandbox's own Railway HTTPS domain, with a per-sandbox bearer token.
   **No broker, no reverse tunnel, no second copy of the harness.** The harness changes one thing: the base URL and
   token come from `birds/envs/route.py` instead of two settings.
3. **A hard security gate**: the package gate (npm / PyPI) and tasks that outlive a turn are opened to all accounts
   **only on Atelier (VM per tenant)**. On a shared kernel they stay behind the `owner` flag (test and the owner's
   own use). This is Design 1's principle on Design 2's path.
4. **Two-way sync as a library**: delta upload + harvest of what commands changed (one commit « Commande : … »),
   written in a new module so the files being rewritten only call it.
5. **Long work**: the loop stays on Vercel in 240 s segments. Its paused state and event journal move to the server
   (sealed, 72 h); a ~150-line **driver** service on Railway re-posts the continuation when no page does. The loop
   is **not** moved to Railway now.
6. **Previews**: level 1 as today (bundle in Bird's sandboxed frame); **level 2 = the real build (`dist/`) shown in
   the same frame through an in-memory file system**, no network, CSP unchanged in reach; server apps get
   screenshots from the runner's browser. **Live URLs (level 3) are deferred** until the owner provides a separate
   domain; nothing from `*.up.railway.app` ever reaches the browser.
7. **One Session panel, six blocks**, one chip in the top bar, absent in a plain chat; server blocks from one
   stateless snapshot route + small `session` events, page-held blocks (context, canvas artefacts) merged by one
   pure function. Ships first, on today's data.
8. **Three modes**: online as above; Bird local = the same environments through Bird's relay (nothing runs on the
   PC); secure mode = « Hors ligne », fixed, read-only panel, no execution until `docs/SECURE_MODE.md` § 3 exists.

Order of delivery: ground (owner) → panel on today's data → sync library, run store + driver, sandbox spike (three
parallel tracks that touch no file under rewrite) → runner v11 and the loop seam (after the rebuild lands) → built
previews, pull-request tracking, settings sheet → relay for Bird local → live previews (optional).

---

## 1. Facts checked today (and what they changed)

| Fact | Source | Effect on the decision |
|---|---|---|
| Workspace plan is `trial`, period ends 2026-12-11 23:59:59 UTC, credit 3.98 USD, usage 0.84 USD, no hard limit set | **[V]** `get-bill` today | WP-E0 comes before any code |
| "After 30 days pass or the $5 is spent, the trial ends and your services stop. Switch to the Free plan … or upgrade to Hobby, then redeploy." | **[V]** docs `pricing/free-plan#trial` | the runner and SearXNG may stop tonight; a redeploy is needed after the plan change |
| Trial: "limited to 1 GB of RAM and shared vCPU … 5 services per project" | **[V]** docs `pricing/free-plan` | explains the 1 GB limit of `bird-runner`; only **one** more service fits in `prolific-happiness` (4 exist **[V]** `list-services`) until the plan changes |
| One project, one environment (`production`), services `bird-runner`, `SearXNG`, `SearXNG-copy`, `Redis` | **[V]** `list-services` | no staging exists; test resources are new |
| Sandboxes "available on every plan"; idle timeout 1–120 min on Hobby/Pro (default 30), 1–5 on Trial/Free; `0` disables it on Hobby/Pro | **[V]** docs `sandboxes#idle-timeout`, `quickstart` | Atelier needs a paid plan to be usable |
| Idle timer "resets when you run commands or send keepalive heartbeats"; teardown deferred "while an exec command is running, including a detached command"; destroyed = deleted, no pause | **[V]** docs | the runner daemon must be started with redirected output so it does **not** pin the VM; the app sends a keep-alive while it uses the domain (§ 3.3) |
| Caps per environment: 10 sandboxes Trial/Free, 50 Hobby, 100 Pro; checkpoints 1 000 / 5 000 / 10 000 | **[V]** docs `pricing/plans#vm-pricing` | 100 concurrent users = Pro, or two environments on Hobby |
| Public domains for a sandbox port require the private-network mode | **[V]** docs `cli/sandbox#options-for-create` ("Requires --private-network") | sandboxes live in an environment that contains **nothing else** |
| "A project token is scoped to one environment, so it's the only credential the SDK needs"; HTTP API tokens need `workspace:member` or `project:member` scope | **[V]** docs `sandboxes/quickstart`, `http-api#tokens` | the token Bird holds can be limited to the empty sandbox environment: no broker is needed to contain it |
| `region` can be chosen for a fresh sandbox; default = workspace's preferred region "when that region can host sandboxes, and in US West (us-west2) otherwise"; a checkpoint/template boots where it was captured | **[V]** docs `sandboxes#configuration` | **which regions host sandboxes, and whether one is in the EU, is still [U]** (the region table did not come through); measured in WP-E5 |
| A sandbox can boot from an OCI image in an external registry; "its configuration sets the environment commands run in"; Railway's own registry cannot be used; the CLI cannot boot from an image | **[V]** docs `sandboxes#boot-from-a-container-image` | nothing says the image's entrypoint runs **[U]**: the runner is started by one exec after creation; first choice is a golden **checkpoint**, which needs no registry account |
| Public API: 100 / 1 000 / 10 000 requests per hour (Free / Hobby / Pro) | **[V]** docs `integrations/api#rate-limits` | per-command traffic must not go through Railway's API: it goes to the sandbox's own domain |
| Sandbox billing: active CPU, memory in use, outbound traffic; "no charge for the size of the VM" | **[V]** docs `sandboxes#pricing` | idle timeout is the cost dial |
| `fetch-docs` answers "No page exists" for every URL, again today | **[V]** tried 3 forms | no full page was read: every table (sizes per plan, regions, per-service limits) stays **[U]** |
| Model server: Bird 35B serves **one request at a time**, 32 768-token window | **[V]** `docs/measures/work-loop-qwen-2026-12-11.md` | the model, not the environments, bounds concurrency (§ 2.4, § 4.3) |
| Next free migration number is `0020` (last: `0019_chat_connectors.sql`) | **[V]** `deploy/supabase/migrations/` | Design 1's numbering (0019…) is off by one |
| App CSP `frame-src 'self'` (`birds/web/server.py:93`); frame CSP constant `FRAME_CSP` (`birds/web/canvas_web.py:3186`) | **[V]** | level-2 preview changes only `FRAME_CSP` (no network source) |
| Rollout flags use `"0" / "owner" / "1"` (`settings.py:167`, `_rollout`) | **[V]** | all new switches follow it |
| Static JS is a **static import graph** from `app.js` (`birds/web/assets.py:27`, `:90`) | **[V]** | later front-end packages need stub files created by the panel package (§ 6) |
| Session id of the runner = `sha256("bird-session:" + browser-supplied salt)` (`birds/harness/runner.py:71-82`) | **[V]** | replaced by a server-keyed HMAC in WP-E1 / E7 |
| The repo has moved since the studies (`be519af`; uncommitted work on `officetools.py`, `widgets.py`, `officeedit.*`) | **[V]** `git status` | line numbers quoted from the studies are snapshots |

---

## 2. Where each design breaks

### 2.1 Design 1 (isolation first: VM per project, `bird-broker`, reverse WebSocket, guest mode, two preview domains, egress proxy)

- **Too much new machinery for a small team.** A broker that multiplexes a WebSocket per machine, a guest mode, a
  Railway GraphQL client, a reaper, checkpoints per owner, a driver, two wildcard domains, five migrations, an
  egress TLS-terminating proxy. Four of those sit on **[U]** facts (long outbound WebSocket from a sandbox, custom
  image entrypoint, checkpoint price, token scope).
- **The broker is a single always-on point** that every command crosses; its redeploy cuts every live stream.
- **Its main reason is gone**: the broker exists to keep the Railway token away from Vercel and to avoid `PRIVATE`
  mode. A project token is scoped to one environment **[V]**; with the sandboxes alone in that environment the token
  opens nothing but tenant machines, which is the exposure `BIRD_RUNNER_TOKEN` already has today.
- **Vercel 300 s**: correct answer (server-driven segments). Kept.
- **100 concurrent users**: fine on compute (≈ 3.9 USD/h working), but the design is silent on the single-slot model.
- Kept from it: the three names (environment / workspace / machine), no secret in a machine, no "full Internet"
  level, HMAC identities, never-shared dependency caches, the taint rule, « needs_network » → person confirms,
  server-driven segments, tasks owned by the machine, the outputs' honest states.

### 2.2 Design 2 (simplicity first: two shared runner services, environment as a record, harvest, driver)

- **Breaks at scale**: one container for everybody. Railway has no sticky sessions and no replicas with a volume
  **[V]** (`railway.md` § 3), and session folders are local, so it scales up only. Its own table says 6 commands at
  once. At 100 concurrent users with Vite builds (0.5–1 GB each) plus Chromium (1 GB cap per process) one container
  cannot hold it, whatever the plan's per-service ceiling is **[U]**; an out-of-memory kill or a redeploy stops
  every user's tasks at once.
- **Breaks on security the day installs are open to everyone**: package gate open + long-lived tasks + Chromium
  `--no-sandbox` + many strangers on **one kernel**. Its watchdog and two tokens reduce accidents, not escapes.
- **npm lifecycle scripts stay off** on a shared kernel (rightly), so a share of real projects will not install.
- **No live preview, weak built preview** ("hands the files to the same frame and bundler" is not a design for
  assets, workers and wasm).
- Kept from it: almost all the mechanics — environment record in project metadata, signed card, HMAC session,
  delta + harvest with exit code 97 for a base mismatch, moved-to-background, `keep`, state on the server with a
  compare-and-swap segment, the driver and its one-segment ticket, POST snapshot with the capability in the body,
  no new durable storage on Railway, steps that ship without new services first.

### 2.3 Design 3 (product first: sandbox per project, broker + tunnel, `bird-agent` worker, bucket, three preview levels)

- **The most to operate**: three new always-on services, an external image registry, a Railway bucket holding user
  outputs (a second home for user data beside Supabase), an egress gateway with a shared package cache.
- **Moves the loop to Railway while that loop is being rewritten**, and splits secrets across two hosts through
  `/api/internal/tool`. The gain (no segment seam) does not exist while the model serves one request at a time:
  a worker cannot run more work than the slot allows.
- **« Cet ordinateur » in Bird local** runs code on the person's PC: against the project rule that only the secure
  mode touches the computer. Rejected.
- Kept from it: the product behaviour (chip absent in a plain chat, state words, « Rangé », one opening by itself),
  the names « Calcul » / « Atelier » / « Hors ligne », the **virtual file system preview (level 2)**, lifecycle
  scripts allowed inside a one-tenant VM, runs with a visible budget, `nftables` drop rule in the VM, the rule that
  every tool whose description changes gets a catalogue entry + training examples + evaluation cases.

### 2.4 What all three missed or under-weighted

- **The single-slot model server.** 100 people cannot have 100 agent runs generating at once. Environments must be
  cheap while waiting (a VM waiting on the model still bills its memory), runs need a **queue state the person
  sees**, and a background run must yield to a person who is present. Otherwise "continue when the tab is closed"
  makes the product slower for everyone awake.
- **Railway can do the garbage collection.** The idle timeout destroys an unused sandbox by itself **[V]**. With the
  harvest after every command there is nothing to save at teardown, so no reaper service and no in-guest idle agent.
- **A sandbox can simply be a private `bird-runner`.** Publishing its port on a Railway HTTPS domain (server to
  server only, never the browser) keeps today's contract, streaming and 20 MB transfers, and costs **zero Railway
  API calls per command**.
- **Statelessness of Vercel**: a global `rev` counter per conversation has no home (conversations live in the
  browser). The snapshot uses a short hash per block instead.

---

## 3. The chosen architecture

```
browser ── same origin only ──> Bird app (Vercel, 300 s functions)
                                  │  harness + loop segments, git store client, sealed secrets, model key
                                  │  birds/envs/route.py  → which runner serves this call
                                  ├── HTTPS + static token ─────> bird-runner            « Calcul » (shared, no network)
                                  ├── HTTPS + per-sandbox token ─> <sandbox domain>:8080  « Atelier » (runner v11 in a VM,
                                  │        (create / keep-alive / destroy: Railway API,     one per account + project,
                                  │         project token of the sandbox environment only)   environment with nothing else)
                                  ├── Supabase: git store (exists), work_runs + journal, workspaces registry
                                  └── HTTPS + ticket ───────────> bird-driver  (re-posts /api/work/continue when no page does)
```

### 3.1 Environment model

`birds/envs/model.py` (new). Validated on every write; the page receives a projection.

```
Environment {
  id        "calcul" | "atelier" | "secure" | "env_<16 hex>"      (custom: later, WP-E9)
  name      built-in label key, or 1–40 chars plain text
  kind      shared | dedicated | secure          # who executes; never a provider, a size or a place
  network   { level: none | packages | hosts,  hosts: [≤ 10 exact lowercase DNS names, 443 only, public only] }
  variables { NAME: value }   ≤ 20, names [A-Z_][A-Z0-9_]*, values ≤ 500 chars, non-secret;
                              names matching KEY|TOKEN|SECRET|PASSWORD|PASS|AUTH are refused
  secrets   []                always empty in this decision (see 3.6)
  setup     { script ≤ 4 000 chars, hash, last: {ok, at, seconds, tail} }
  limits    { command_s 180, task_s 7200, run_min (tier), idle_min 30, disk_mb }   # from the tier, not editable
}
Workspace { state: none|preparing|ready|busy|stored|rebuilt|queued|unavailable, step, head, since, idle_at }
```

- Storage: built-ins in code; per-project choices under `meta["env"]` in the project's sealed metadata
  (`codegit_store.py` `meta` / `write_meta` **[V]** exist) — **not** a file of the tree, which the agent can write.
- Who changes it: the person, `POST /api/env/prepare` → signed card → `POST /api/env/save` (the publish-card
  pattern). The model has **no tool** that edits an environment. The first install asks once; accepting sets
  `network.level = "packages"` on the project through that same card.
- Selection is a harness fact, not a keyword: no project → Calcul; project + signed-in + Atelier enabled → Atelier;
  secure mode → Hors ligne. If Atelier is unavailable (cap, incident), project work falls back to Calcul **without
  packages** and the panel says so.
- Deliberately absent: "full Internet", a free image name, root in the setup script on a shared kernel, secrets.

| Built-in | FR / EN | Runs on | Network default | Lifetime |
|---|---|---|---|---|
| `calcul` | Calcul / Compute | shared `bird-runner` | none | folder 30 min idle (today) |
| `atelier` | Atelier / Workshop | one sandbox per account + project | none, then packages after the first accepted install | put away after 30 idle min, rebuilt from history |
| `secure` | Hors ligne / Offline | nothing (until the local sandbox exists) | none, by the OS | — |

### 3.2 Mapping onto Railway

| Bird | Railway object | Notes |
|---|---|---|
| Bird's own stack | project `prolific-happiness`: environment `production` (exists) + **`test`** (new, WP-E0) | Railway "environments", forks and PR environments are for Bird's own services only, never per user |
| « Calcul » | service `bird-runner` (exists, v9 live vs v10 in the repo **[V]** study 1) | unchanged contract |
| « Atelier » fleet | **separate project `bird-sandboxes`**, environments `test`, later `prod-a` (+ `prod-b` when the cap is near); **no service, no database, no variable** in them | the cap is per environment **[V]**; the project token is per environment **[V]** |
| Toolchain | a **checkpoint** `bird-toolchain-<runner version>` made once per version by a script (boot the standard image, run the install steps of `deploy/runner/Dockerfile`, write the runner's files, checkpoint) | no registry account needed; boots "where it was captured" **[V]**, so the capture region is the fleet's region. Fallback: image on an external registry (needs a registry account **[O]**) |
| One Atelier workspace | one sandbox: private-network mode, one published domain on port 8080, idle timeout 30 min, size from the tier, `env` = the runner's settings and its per-sandbox token | started by one exec with redirected output: `python3 /opt/bird-runner/runner.py > /var/log/bird-runner.log 2>&1 &` |
| Driver | service `bird-driver` in `prolific-happiness` | holds no user data, no model key, no database key |
| Durable data | **none on Railway**: no volume, no bucket | Supabase (or the disk store) holds what matters |

### 3.3 Life of an Atelier workspace (every step marked)

1. `route.runner_for(cfg, owner, project, env)` looks up `bird.workspaces` (Supabase; a file under `BIRD_CODE_DIR`
   without it). Key = `HMAC(HKDF(BIRD_DATA_KEY, "workspace-v1"), owner ‖ 0 ‖ project)`.
2. None alive → `sandboxCreate` (GraphQL, checkpoint source, region, domain, idle timeout, resources, env), poll
   until `RUNNING` **[V]** shape of the API; boot time **[U]**. One exec starts the runner; the app polls
   `GET https://<domain>/healthz`. Panel: « En préparation… (outils / projet / paquets) ».
3. Every call then goes to `https://<domain>/v1/…` with `Authorization: Bearer <token>`, token =
   `HMAC(key, "runner-token" ‖ sandbox id)`: nothing secret is stored, the row holds the sandbox id and its domain.
4. **Keep-alive**: traffic on the published domain is not a "command" for Railway **[U]** (assumed not to reset the
   idle timer). While it uses a workspace the app runs one no-op exec through the sandbox HTTP API when the last
   one is older than 10 min (verified to reset the timer: "resets when you run commands" **[V]**): at most 6 token
   requests per sandbox-hour on the public API.
5. Idle 30 min → Railway destroys it **[V]**. Nothing is lost: every command was followed by a harvest. The next
   call finds the domain dead, marks the row `stored`, and goes back to step 2 (delta sync sees a base mismatch
   and uploads the full tree once).
6. Unexpected loss mid-command → state `rebuilt`, the model is told which tasks stopped (harness note).

Fallbacks, in order, if the WP-E5 spike refuses step 3: (T2) the same runner routes carried through the sandbox
HTTP exec API by a small `bird-rpc` command in the VM — no published domain, no private-network mode, Railway's
timer resets naturally, but each call costs API requests and its body/output limits are **[U]**; (T3) Design 1's
broker and reverse channel — only if T1 and T2 both fail. `birds/envs/backend.py` hides the choice.

### 3.4 Isolation, egress, injection

| Boundary | Mechanism | Crossing it gives |
|---|---|---|
| Two accounts, or two projects of one account (Atelier) | separate VMs **[V]** docs wording "fully isolated virtual machine"; technology **[U]** | nothing shared but the environment's private network |
| Private network of the sandbox environment | nothing else lives there; each runner refuses calls without its own token; model-written code has **no** network interface at all (empty namespace, today's `runner.py` rules) | an attacker who is already root in his own VM can *knock* on another tenant's runner port and is refused. Whether two sandboxes can reach each other at all is **[U]** (assumed yes) |
| Model-written code ↔ the runner in the VM | unprivileged uid, user/mount/pid/net namespaces, empty child environment (existing), plus an `nftables` rule dropping everything that is not the runner's own traffic | root in **that tenant's** VM: open Internet through Railway's NAT (no platform egress control **[V]** `railway.md`), and that VM's runner token |
| A VM ↔ Bird | the VM holds no Bird secret, no Railway token, no GitHub or connector token, no data key; what comes back is bytes: never executed, size-bounded, path-checked, committed by Bird's own `gitrepo` | its own project copy |
| Railway token on Vercel | project token of the sandbox environment only | create / destroy / exec in tenant VMs; not Redis, SearXNG, the runner or any variable of Bird's own project. Same class of exposure as `BIRD_RUNNER_TOKEN` today |
| Shared runner (Calcul, and `bird-work-test`) | namespaces on one kernel, as today | **therefore**: no package gate and no cross-turn task for the general public there |

Residual risk, stated: a kernel escape inside a tenant VM plus an injection can send that tenant's own project to
the Internet. Bounds: nothing secret is in the VM, upload cap at the gate (1 MB), short lifetime, one tenant.
Injection rules (unchanged, extended): tool output and file content are data (`birds/harness/guard.py`); installs
ask; environment changes and publishing need the signed card; with nobody present a run that needs consent
**waits**; harvested `.github/workflows/*` or changed `package.json` scripts are flagged on the commit.

### 3.5 Sync (the missing half)

New module `birds/envs/sync.py`, pure and tested alone:

- `delta(repo, synced, head) -> (zip bytes, manifest)`: only the paths that differ (`Repo.changes(a, b)` **[V]**
  exists, `gitrepo.py`), plus `.bird_delta.json = {base, head, removed}`; the in-runner unpack script exits **97**
  when the working copy's recorded head is not `base` → the harness sends the full tree once.
- `harvest_command() -> str` (the listing/zip script run in the same session after a command) and
  `accept(changes.zip, limits) -> files`: regular files only, no symlink, no `..`, no `.git`, `.gitignore` + built-in
  ignore list (`node_modules/`, `.venv/`, `__pycache__/`, `.cache/`, `.npm/`, `*.log`), per-file and per-version
  limits; result committed by the caller as « Commande : `<command>` », author « Bird · commande ».
- Build output (`dist/`, `build/`, `out/` when ignored) is zipped apart as the **preview bundle**, not committed.
- Office files: per-file limit for binary Office files raised to 10 MB (owner confirms; today 2 MB **[V]** study 1).

### 3.6 Secrets: none inside an environment

A key in the process environment can be read and sent out through any allowed host, and the gate is a TLS tunnel
that cannot attach a header. So `secrets` is always empty and the panel says « Aucune clé dans l'environnement : vos
accès restent chez Bird. » GitHub, connectors and search keep going through Bird's server. A decrypting egress proxy
("network secrets") is a later, separate owner decision; nothing here depends on it.

### 3.7 Previews under the strict CSP

| Level | For | How | CSP |
|---|---|---|---|
| 1 (exists) | pages and three.js games without a build | files bundled in the page, Bird's sandboxed frame | unchanged |
| **2 (WP-E10)** | Vite / React / TypeScript / Tailwind / three via npm, multi-page sites, games with assets | the agent runs the real build; the harvest stores `dist/` as the project's preview bundle (sealed, beside the project, replaced at each build); `POST /api/code/project/build` returns it same-origin; the page hands the files to the existing frame, which answers `fetch`, `XMLHttpRequest`, images, audio, scripts, styles and workers for project-relative paths **from memory** (blob URLs) | `FRAME_CSP` gains `worker-src blob:` and `'wasm-unsafe-eval'` in `script-src`; `connect-src 'none'` stays; the app's CSP does not change |
| server apps | Flask / Express / SSR / WebSocket server | **screenshots and scenario results** from the runner's own browser against the task's port (`/v1/check-page` with `join` + `url`, runner v11), at 360 / 768 / 1280 | none |
| 3 (WP-E12, deferred) | a live URL | needs a Bird-owned domain on a **separate registrable domain** and a gateway service; not before the owner decides | one `frame-src` source, Bird-operated |

Never: a `*.up.railway.app` URL in the browser; a preview on a sub-domain of `askbird.io`.

### 3.8 Long work beyond 300 s

- The loop runs in Vercel segments (240 s). **State on the server**: at each pause, the state (what `Work.state()`
  returns **[V]** exists at `work.py:794`, to be re-confirmed after the rebuild) is written as one sealed object,
  the segment's frames as one sealed journal object; row in `bird.work_runs` with a compare-and-swap `segment`.
  The 320 000-character signed state carried by the browser, and `LOST`, go away once measured.
- **Driver**: when a segment pauses and background work is allowed, Vercel calls `POST /v1/watch {run, segment,
  after_s: 20, ticket}`; if the page does not continue within 20 s the driver posts `/api/work/continue` with the
  ticket (valid for that one segment) and holds the stream. On start it reads `GET /api/work/pending`.
- **Commands**: foreground ≤ 180 s, then **moved to the background** (`{"moved": "b…"}`) instead of killed; tasks
  with `keep` outlive the turn (2 h ceiling), listed to the model at the start of the next turn.
- **The model's single slot** (`BIRD_WORK_SLOTS`, default 1 background run generating at a time): a run that cannot
  start is `queued` with its position shown; between two steps a background run yields when a person-present
  request is waiting. How the app learns that the model endpoint has a waiting request is **[U]** and is to be
  settled with the agents rebuilding the loop (WP-E7).
- **Budgets** replace the fixed 1 200 s / 40 generations (owner sets the numbers, § 8): wall time per run, output
  tokens, computing per account per day. At the budget: pause with « Continuer ».
- **Consent while away**: `waiting_person`, nothing runs, nothing is spent; 24 h then `stopped`.
- **Notices**: sidebar dot, tab title, optional e-mail (title and state only, opt-in). No web push.
- **Privacy**: state kept only for signed-in people on a project, never a temporary chat; deleted when collected,
  72 h at most; the panel says so. This changes "conversations stay in the browser" **[O]**.

### 3.9 The three modes

| Mode | Environment shown | Executes | Panel differences |
|---|---|---|---|
| Online | Calcul / Atelier | shared runner / sandbox | six blocks |
| Bird local | the same two, « via Bird » | the same remote runners through `POST /api/runner/relay/{exec,files,file,bg,check-page}` (beside the search relay), authenticated by the local-beta account; the server derives the session; the PC never holds a runner or Railway token | one more line: « Modèle : sur cet ordinateur · Outils : via Bird » |
| Secure | Hors ligne (fixed, gear read-only) | nothing until the OS sandbox of `docs/SECURE_MODE.md` § 3 is built | Connecteurs: « Aucun (hors ligne) »; Modifications: export only; « Exécution indisponible dans ce mode » |

---

## 4. Costs and limits (rates **[V]** from the docs snippets; usage profiles are assumptions **[U]**)

### 4.1 Per month, small scale

| Item | Assumption | USD / month |
|---|---|---|
| Hobby plan | includes 5 USD of usage | 5 |
| `bird-runner` (Calcul) | 0.5–2 GB, little CPU | 5–30 |
| `bird-driver` | 0.1 GB | ≈ 1 |
| `test` environment (runner test + driver test), mostly idle | | 1–5 |
| Atelier | 30 min of work + 30 min idle per session ≈ 3 cents | ≈ 30 per 1 000 sessions |
| Checkpoint storage | price not found **[U]** | one checkpoint per runner version |

### 4.2 At 100 people working at the same moment

| Resource | Shared work runner (Design 2) | Sandbox per project (chosen) |
|---|---|---|
| Compute | one container; cannot hold 100 builds; no scale-out | 100 VMs: ≈ 3.9 USD/h all working, ≈ 1.5 USD/h all waiting on the model |
| Platform cap | — | 100 live sandboxes = Pro's cap for one environment; Hobby = 50, so two environments or Pro |
| Railway API | none | ≈ 5 calls per workspace start + ≤ 6 keep-alives per sandbox-hour ≈ 600–1 100 requests/h: **above Hobby's 1 000, inside Pro's 10 000** (whether sandbox HTTP-API calls count is **[U]**) |
| Cold start | none | boot from checkpoint + runner start + first full sync: **[U]**, measured in WP-E5; target p50 < 20 s, else the panel's preparing state carries it |
| The model | one request at a time: the real ceiling in both columns | same |

Conclusion: Hobby is enough up to about 40 simultaneous Atelier workspaces; Pro before opening Atelier to every
account. The environments are not the bottleneck; the model slot is.

---

## 5. The session panel — specification

### 5.1 Placement and behaviour

- **One chip** in the top bar, in place of `#btn-deliverables` (`index.html:94` **[V]**) and of the unlabeled status
  dot's role: state dot + « Session » + at most one live fact, in this order: `2 tâches`, `+40 −2`, `3 livrables`.
  **Absent in a plain chat** (no project, no output, no task, no run). « Empreinte » keeps its chip.
- **≥ 1280 px, canvas closed**: right rail 320 px that pushes the chat. **Canvas open or 768–1279 px**: a 340 px
  drawer over the right edge, closes on Escape, outside click or the chip; not modal.
- **360 px (< 640 px)**: bottom sheet, 90 % of the height, drag handle, modal there (`aria-modal`, focus trapped),
  accordion with **one block open at a time**, headers and row targets ≥ 44 px, safe-area padding; the chip shows
  the dot and one number, its full text is the accessible name; long paths truncate in the middle; `+N −M` stays on
  the right of the row and never wraps.
- Opens by itself **once per conversation**, on desktop, the first time Bird works on a project; never again after
  the person closes it (per device, `localStorage`).
- Each header is a `<button aria-expanded aria-controls>` with a one-line summary; **a block with nothing in it is
  not drawn**; the region is `<section aria-label="Session">`; one polite live region for the whole panel; every
  state has a word and an icon, never colour alone; `prefers-reduced-motion` stops spinners; existing light/dark
  tokens, no new colour. The chip's dot and the rows' spinners use one predicate `isRunning(task)`.
- Every value comes from the harness, the git store, the runner or the account's connector registry. No model text.
  Never shown: provider, region, machine size, memory, processor, host names, sandbox ids, image names.

### 5.2 Endpoints (same origin; behind `guard_request`, `check_access`, `rate_allow`; the project capability
travels in the body, never in a URL)

| Route | Body → answer |
|---|---|
| `POST /api/session/state` | `{project?: "<token>", conversation?: "<id>", run?: "<id>", have?: {block: etag}}` → the snapshot of 5.3; a block whose etag equals `have[block]` is returned as `{"etag": "…", "same": true}` |
| `POST /api/session/task/stop` | `{project, id}` → `{ok, task}` |
| `POST /api/session/task/output` | `{project, id, after}` → `{text, next, done, exit_code}` (64 kB pages) |
| `POST /api/session/env/keep` | `{project}` → extends the idle limit once (bounded by the tier) |
| `POST /api/session/env/reset` | `{project, confirm: true}` → destroys the workspace; says what is kept (history, livrables) and lost (packages, running tasks) |
| `POST /api/env/prepare` · `POST /api/env/save` | `{project, change}` → signed card · `{project, card}` → the environment |
| `POST /api/env/setup` | `{project}` → starts the task « Préparation » |
| `POST /api/code/pr/state` | `{project}` → the `pr` units (one GitHub read, server side, at most once a minute) |
| `POST /api/code/pr/ready` | `{project, card}` → draft → ready (signed card) |
| `POST /api/code/project/build` | `{project}` → the preview bundle (`{head, at, files: zip}`), `404 no_build` |
| `POST /api/work/continue` | `{run, segment}` + header `X-Bird-Run: <capability>` (or the driver's ticket) → SSE of the segment; `409 already` |
| `POST /api/work/stop` | `{run, tasks: "keep" | "stop"}` → `{status}` |
| `GET /api/work/events` | `?run=<public id>&after=<n>` + `X-Bird-Run` → replay of journal frames, then live |
| `GET /api/work/pending` | driver token only → `[{run, segment, ticket}]` |
| `POST /api/runner/relay/{exec,files,file,bg,check-page}` | Bird local only |

### 5.3 Snapshot (server blocks)

```
{ "v": 1, "generated_at": "2026-12-11T15:04:05Z",
  "environment": { "etag": "9f2c…",
      "id": "atelier", "name": "Atelier", "kind": "dedicated", "mode": "online|local|secure", "editable": true,
      "state": "none|preparing|ready|busy|stored|rebuilt|queued|unavailable", "step": "tools|project|packages|setup"|null,
      "since": "…", "idle_at": "…"|null,
      "network": { "level": "none|packages|hosts", "hosts": ["api.example.com"],
                   "used": { "requests": 14, "down": 39845120, "up": 2210 } | null },
      "variables": ["NODE_ENV"], "secrets": [],
      "setup": { "present": false, "last": "ok|failed|none", "at": null, "seconds": null },
      "limits": { "command_s": 180, "task_s": 7200, "run_min": 60, "idle_min": 30 },
      "tools": ["web", "python", "office", "browser"],
      "project": { "name": "Mon café", "github": "owner/repo"|null, "branch": "bird/menu-mobile",
                   "unpublished_versions": 3 } | null },
  "changes": { "etag": "…",
      "units": [ { "kind": "pr", "number": 12, "title": "Menu du jour", "url": "https://github.com/…",
                   "state": "open|merged|closed", "draft": true, "add": 172, "del": 12,
                   "checks": { "passed": 2, "failed": 1, "pending": 0 } | null, "refreshed_at": "…" },
                 { "kind": "unpublished", "add": 40, "del": 2, "files": 3, "versions": 2, "by_command": 1 },
                 { "kind": "conversation", "add": 212, "del": 14, "versions": 7 } ],
      "documents": [ { "path": "rapport.docx", "version": 4, "summary": "2 tableaux, 5 paragraphes modifiés" } ] },
  "tasks": { "etag": "…", "now": "…",
      "run": { "id": "…", "status": "queued|running|paused|waiting_person|done|stopped|failed", "position": 2|null,
               "step": 7, "spent_s": 724, "budget_s": 3600, "todo": "Ajouter la page Menu"|null,
               "background": true } | null,
      "items": [ { "id": "b3fa91c2", "name": "serveur de dev", "kind": "command|server|tests|setup",
                   "command": "npm run dev", "status": "running|done|failed|stopped|interrupted",
                   "started_at": "…", "ended_at": null, "exit_code": null, "keep": true, "port": 5173|null } ] },
  "outputs": { "etag": "…", "total": 6,
      "items": [ { "id": "…", "name": "rapport.docx", "kind": "document|sheet|deck|page|image|archive|capture|site",
                   "size": 48211, "at": "…", "version": 4|null, "source": "command|document|build|check",
                   "state": "available|changed|expiring|expired|too_large" } ],
      "build": { "head": "c85a0fa", "at": "…", "bytes": 1840221, "stale": false } | null },
  "connectors": { "etag": "…",
      "items": [ { "id": "…", "name": "GitHub", "state": "connected|signin|away" } ] } }
```

Rules: never a variable's value; `hosts` are the person's own allowed hosts, never Bird's; the route returns only
the blocks it can know (no project → `environment` for Calcul if a run happened, `connectors`, nothing else).
Without Supabase or an account the same route works from the disk store and the project token.

**Page-held blocks** (conversations live in the browser), merged by `session-panel-data.js: view(snapshot, page)`:

```
context:    { used_pct, estimated, categories: [{type: instructions_tools|connectors|project_files|command_results|
              conversation|free, pct}], reads: [{path, count}], documents: [{name}],
              instructions: [{kind: project|personal|skill|knowledge, name}], summarised, can_compact, reason }
              ← the `usage` event extended with `breakdown` and `reads` (emitted by the loop: WP-E7)
connectors: per-conversation { disabled: [id], calls: {id: n} }   ← stored with the conversation, sent with each
              request as `disabled_connectors`, enforced server-side when the tool list is built (WP-E7)
outputs:    canvas artefacts and drafted mails (today's `allDeliverables`, `app.js:5016`), marked « sur cet appareil »
```

### 5.4 Events (on the chat SSE stream, and on `/api/work/events`)

- `{"type": "session", "block": "environment|changes|tasks|outputs", "etag": "…", "data": {…the block, whole…}}` —
  the page replaces that block. After a reconnect or a reload it calls `/api/session/state` once with `have`.
- Existing events kept for the live turn: `usage` (+ `breakdown`, `reads`), `connectors`, `bg_task`, `project`,
  `step_output`, `work_continue` (now `{run, segment}`).
- While the panel is open, something is running and no stream is open: the page polls `/api/session/state` every
  5 s; otherwise never.

### 5.5 The six blocks

| # | FR / EN | Collapsed summary | Rows | Actions | Empty |
|---|---|---|---|---|---|
| 1 | **Environnement / Environment** | `Atelier · Prêt` | name + state word; one sentence of place (« Ordinateur isolé, dédié à ce projet » / « Ordinateur partagé, sans réseau » / « Hors ligne · rien ne sort de cet ordinateur »); project or `owner/repo` with « + »; branch + « 3 versions non publiées »; network (« Sans réseau » / « Paquets npm et PyPI » / « Paquets + 2 sites autorisés »); lifetime (« Rangé après 30 min sans activité », under 5 min: « Rangement dans 4 min · Garder ouvert ») ; « Aucune clé dans l'environnement : vos accès restent chez Bird. » | gear → settings sheet (WP-E9; read-only before); « + » and branch → the existing pickers (`repo-picker.js`); « Garder ouvert »; ⋯ « Repartir à neuf » (confirm) | no project and no run: block absent with the chip. Project, nothing ran: « Atelier · se prépare à la première commande » |
| 2 | **Contexte / Context** | ring + `38 %` | stacked bar by category with a text alternative, percentages only; « Fichiers lus (7) » with « lu 3 fois »; « Documents (2) »; « Consignes en vigueur » (names) ; « Le début de la conversation est résumé » | « Résumer maintenant » (disabled with its reason); a read file opens in the canvas | hidden until the first answer |
| 3 | **Connecteurs / Connectors** | `3 connectés` | one row per connector, GitHub included: name, state (« Connecté » / « À reconnecter » / « Injoignable »), « utilisé 2 fois » ; footer sentence « Les connecteurs passent par Bird, pas par l'environnement. » | switch « Utiliser dans cette conversation » (`role="switch"`); « Se connecter » opens the existing sheet; « Ajouter un connecteur » | hidden when the person has none; secure mode: « Aucun (hors ligne) » |
| 4 | **Livrables / Outputs** | `4 fichiers` | newest first, five rows: icon, name, « v4 · il y a 2 min · 48 ko », state when not plain (« modifié depuis », « expire avec l'environnement », « expiré », « trop volumineux pour l'historique », « sur cet appareil »); captures folded in one row | open in the canvas; download; « Voir l'échange »; « Afficher les fichiers précédents (6) »; « Tout télécharger (.zip) » | hidden |
| 5 | **Modifications / Changes** | `+212 −14` | units: pull request (« PR #12 · Menu du jour », Brouillon / Ouverte / Fusionnée / Fermée, `+172 −12`, « Vérifications : 2 réussies, 1 en échec »); « Non publié · +40 −2 · 2 versions » (« dont 1 fichier modifié par une commande »); « 7 versions dans cette conversation »; documents « rapport.docx · v3 → v4 » | any `+N −M` → the diff in the canvas; « Publier ⌄ » (sur la branche · pull request brouillon · mettre à jour la PR #12 · exporter) through the existing signed card; « Marquer prête »; « Voir sur GitHub » (a link the person opens); « Demander à Bird de corriger » (prepares a message, the person sends it) | hidden until the first version |
| 6 | **Tâches en arrière-plan / Background tasks** | `2 en cours` | the run first (« Bird travaille · étape 7 · 12 min sur 60 », current to-do item, or « En file d'attente · position 2 », or « Bird attend votre accord »); one row per task: kind icon, name, command in small monospace, elapsed time ticking from `started_at`, state word (« terminée · code 0 », « échec · code 1 », « arrêtée », « interrompue ») ; « 3 terminées » folded | ■ stop per task (`aria-label` « Arrêter la tâche serveur de dev »); click → output in the console card; « Arrêter » the run (sheet: « Laisser les tâches tourner »); switch « Continuer si je ferme la page »; « Continuer » at the budget | hidden |

Word choices: « Modifications » (the canvas already says it, `canvas-i18n.js:41`), « Livrables » (existing chip),
« arrière-plan » (the console card already tags tasks so, `terminal.js`). « Session » for the chip **[O]**.

### 5.6 Labels FR / EN

| French | English |
|---|---|
| Session | Session |
| Environnement · Contexte · Connecteurs · Livrables · Modifications · Tâches en arrière-plan | Environment · Context · Connectors · Outputs · Changes · Background tasks |
| Calcul · Atelier · Hors ligne | Compute · Workshop · Offline |
| Ordinateur isolé, dédié à ce projet | Isolated computer, dedicated to this project |
| Ordinateur partagé, sans réseau | Shared computer, no network |
| Modèle : sur cet ordinateur · Outils : via Bird | Model: on this computer · Tools: through Bird |
| Prêt · En préparation… · Au travail · Rangé · se rouvre à la prochaine commande · Recréé · les tâches en cours ont été arrêtées · En attente d'une place · Indisponible · Réessayer | Ready · Preparing… · Working · Put away · reopens on the next command · Rebuilt · running tasks were stopped · Waiting for a slot · Unavailable · Retry |
| (étape : outils / projet / paquets / préparation) | (step: tools / project / packages / setup) |
| Sans réseau · Paquets npm et PyPI · Paquets + 2 sites autorisés | No network · npm and PyPI packages · Packages + 2 allowed sites |
| Rangé après 30 min sans activité · Rangement dans 4 min · Garder ouvert | Put away after 30 min without activity · Putting away in 4 min · Keep open |
| Repartir à neuf | Start afresh |
| Aucune clé dans l'environnement : vos accès restent chez Bird. | No key in the environment: your access stays with Bird. |
| 38 % de la fenêtre utilisée · Fichiers lus · lu 3 fois · Consignes en vigueur · Résumer maintenant | 38% of the window used · Files read · read 3 times · Instructions in force · Summarise now |
| 3 connectés · À reconnecter · Injoignable · Utiliser dans cette conversation · utilisé 2 fois | 3 connected · Reconnect · Unreachable · Use in this conversation · used twice |
| Les connecteurs passent par Bird, pas par l'environnement. | Connectors go through Bird, not through the environment. |
| Afficher les fichiers précédents (6) · Tout télécharger (.zip) · Voir l'échange | Show earlier files (6) · Download all (.zip) · Go to the exchange |
| modifié depuis · expire avec l'environnement · expiré · trop volumineux pour l'historique · sur cet appareil | changed since · expires with the environment · expired · too large for the history · on this device |
| Non publié · Publier · Brouillon · Ouverte · Fusionnée · Fermée · Marquer prête · Voir sur GitHub | Not published · Publish · Draft · Open · Merged · Closed · Mark ready · View on GitHub |
| Vérifications : 2 réussies, 1 en échec · Demander à Bird de corriger | Checks: 2 passed, 1 failed · Ask Bird to fix |
| dont 1 fichier modifié par une commande · 7 versions dans cette conversation | of which 1 file changed by a command · 7 versions in this conversation |
| Bird travaille · étape 7 · 12 min sur 60 · En file d'attente · position 2 · Bird attend votre accord | Bird is working · step 7 · 12 of 60 min · Queued · position 2 · Bird is waiting for your approval |
| en cours · terminée · code 0 · échec · code 1 · arrêtée · interrompue · 3 terminées | running · done · exit 0 · failed · exit 1 · stopped · interrupted · 3 finished |
| Arrêter · Laisser les tâches tourner · Continuer · Continuer si je ferme la page | Stop · Leave the tasks running · Continue · Keep going if I close the page |
| Aperçu (version construite) · Reconstruire · Aperçu vérifié · 3 captures | Preview (built version) · Rebuild · Checked preview · 3 captures |
| Travail gardé 72 h au plus | Work kept for 72 h at most |

---

## 6. Work packages

**Files under rewrite by the agent rebuild ("HOT")**: `birds/canvas/work.py`, `birds/web/canvas_work.py`,
`birds/web/canvas_web.py`, `birds/web/codegit_tools.py`, `birds/web/codegit_web.py`, `deploy/runner/*`,
`birds/harness/agentfirst.py`. Only **WP-E6** (runner), **WP-E7** (loop seam) and **WP-E10** (frame) touch them, each
a different subset, and each **starts after the rebuild has landed** (or is handed to the rebuild agents with this
section as its contract). Every other package creates new files or owns files outside that list.

Rules for every package: behind a `"0" / "owner" / "1"` switch; `pytest -q`, `ruff check birds tests scripts`,
`scripts/trigger_bench.py` not regressed; the measure written in `docs/measures/`; anything visible captured and
**looked at** in light and dark, 360 px and desktop, French and English; `set -o pipefail` before any commit;
production Railway services and Vercel production variables untouched without the owner's go; migrations are
written, smoke-tested on a throw-away Postgres, listed in `docs/MIGRATIONS_PENDING.md`, applied **by the owner**.

File ownership is exclusive: a file appears in one package only.

### WP-E0 — Ground (owner; no repo file)

- **Goal**: services stay alive; a place to test; the live runner matches the repo.
- **Files**: none.
- **Railway** (owner, or on the owner's explicit go): move the workspace to **Hobby** and set a hard usage limit;
  redeploy the four services (docs: "upgrade to Hobby, then redeploy"); raise `bird-runner`'s memory limit above
  1 GB (value allowed by the plan **[U]**); create environment **`test`** in `prolific-happiness` (empty).
- **Measure**: `GET /healthz` of the production runner read and noted: version, `network`, `sessions`, `user`
  (never confirmed live so far **[V]** study 1); `get-bill` shows a paid plan.
- **Owner**: all of it. Plus the decisions of § 8.

### WP-E1 — Environment model, routing, wiring (parallel, no HOT file)

- **Goal**: the `Environment` object, the two built-ins, server-keyed identities, one place where every later
  module plugs in.
- **Creates**: `birds/envs/__init__.py`, `birds/envs/model.py`, `birds/envs/backend.py` (protocol: `prepare, exec,
  task_start/read/stop/list, put, get, check_page, health`; `SharedRunner` wrapping today's client),
  `birds/envs/route.py` (`runner_for`, `session_for(owner, project)`, `legacy_session(cfg)`), `birds/web/envs_boot.py`
  (`register_all(app, s, **deps)`: registers each optional module that is present, from a fixed list:
  `session_web`, `env_web`, `work_runs`, `codegit_pr`, `build_web`, `runner_relay`), `tests/test_envs_model.py`,
  `tests/test_envs_route.py`, `docs/ENVIRONMENTS.md`.
- **Touches**: `birds/web/settings.py` (all variables of § 7, declared once), `birds/web/server.py` (one call to
  `envs_boot.register_all`; `/api/health` gains `environment`), `birds/harness/runner.py` (base URL and token taken
  from a resolved target; per-call `net`, `env`; function names unchanged).
- **Railway**: none.
- **Tests**: every refused host form (wildcard, IP, port, private address, upper case), secret-looking variable
  names, projection never contains a value; two accounts never derive the same session; a browser-known id alone
  derives nothing.
- **Measure**: the 10 fixed journeys behave as before with every switch at `"0"` (no diff in events).
- **Owner**: none.

### WP-E2 — Session panel on today's data (parallel, no HOT file)

- **Goal**: the chip and six blocks, from data that exists; the answer to « reprendre ça » that ships alone.
- **Creates**: `birds/web/session_state.py` (snapshot builder: environment from `route` + runner `/healthz`, changes
  totals from `codegit_store` / `gitrepo`, tasks from `/v1/bg list`, outputs from the git log), `birds/web/session_web.py`
  (`/api/session/*`), `birds/web/static/session-panel.js`, `session-panel-data.js`, `session-panel-i18n.js`,
  `session-panel.css`, stubs `birds/web/static/env-settings.js` and `canvas-vfs.js` (ten lines each, so the static
  import graph is final; ownership passes to WP-E9 and WP-E10), `tests/test_session_state.py`,
  `tests/test_session_web.py`, `tests/js/session-panel.test.mjs`, `docs/SESSION_PANEL.md`.
- **Touches**: `birds/web/static/index.html` (the chip in place of `#btn-deliverables`), `birds/web/static/app.js`
  (mount, feed `usage` / `connectors` / `bg_task` / `project` / `session` events to the panel, retire
  `openDeliverables` behind the switch), `birds/web/static/chatux.js` (literal `null`, `:165`),
  `birds/web/static/connectors.js` (literal `false`, `:345`).
- **Railway**: none.
- **Tests**: data-module unit tests (chip text, summaries, `isRunning`, elapsed format, merge of page and server
  blocks); snapshot schema test; "no host, token, size or region in any payload" test; axe pass; block absent when
  empty; 360 px sheet focus trap.
- **Measure**: panel opens < 150 ms from a held snapshot; `/api/session/state` p95 < 300 ms on a Vercel Preview;
  8 fixed conversations: every block equals the turn's events (0 mismatch); 0 console error; captures looked at
  (360 / 1440 × light / dark × FR / EN).
- **Owner**: the word « Session »; go to retire the « Livrables » dialog.

### WP-E3 — Two-way sync library (parallel, no HOT file)

- **Goal**: delta upload and harvest as pure, tested functions, ready for the loop seam.
- **Creates**: `birds/envs/sync.py`, `tests/test_envs_sync.py`.
- **Touches**: `birds/canvas/gitrepo.py` only if a binary-file limit constant must be raised (owner's number).
- **Railway**: none (runs against a local runner in tests).
- **Tests**: delta equals full tree for 50 random edit sequences (add, edit, rename, delete, binary); base mismatch
  → exit 97 → full; harvest respects `.gitignore` and the built-in list; hostile zip (symlink, `..`, `.git`,
  2 001 files, oversize) refused; a harvested commit restores with the existing undo.
- **Measure**: bytes that would be uploaded per command on 5 fixed projects (1, 5, 15, 25 MB, one with assets),
  full vs delta; `Repo.changes` time on a 2 000-file tree (never measured **[U]**).
- **Owner**: the Office per-file limit (proposal 10 MB).

### WP-E4 — Runs on the server and the driver (parallel, no HOT file)

- **Goal**: a run's state and journal live on the server; a closed tab no longer stops the work.
- **Creates**: `birds/web/work_runs.py` (record, sealed state and journal, compare-and-swap, purge, queue with
  `BIRD_WORK_SLOTS`, tickets, routes `/api/work/*`), `deploy/supabase/migrations/0020_work_runs.sql`,
  `deploy/supabase/smoke/0020_work_runs_smoke.sql`, `deploy/driver/driver.py`, `deploy/driver/Dockerfile`,
  `deploy/driver/railway.json`, `tests/test_work_runs.py`, `tests/test_driver.py`.
- **Touches**: `docs/MIGRATIONS_PENDING.md`, `docs/RESUME.md`.
- **Railway (TEST only)**: service **`bird-driver-test`**, project `prolific-happiness`, environment `test`;
  source = the repo, branch = the package's branch, root directory `/deploy/driver`, builder Dockerfile, watch
  pattern `deploy/driver/**`; 1 replica; no volume; serverless sleep **off** (it holds timers); restart on failure,
  5 retries; healthcheck `/healthz`; one generated public domain on its port; variables `PORT=8080`,
  `DRIVER_TOKEN` (≥ 32 random characters, set without being printed), `BIRD_APP_URL` = the Vercel **Preview** URL;
  memory limit 256 MB; region = the app's Vercel region's neighbour (to read in the Vercel project **[U]**).
- **Tests**: state round-trip; two concurrent continues → one `409`; ticket valid for one segment, replay refused;
  purge at 72 h; nothing written for a temporary chat or a visitor; driver restart recovers pending runs; queue
  order with one slot.
- **Measure** (after WP-E7 wires it): a scripted 30-minute task with a reload every 5 minutes, 20 runs: all
  complete, 0 `LOST`; a 45-minute task with the tab closed at minute 3: 10 of 10 complete, no duplicated command;
  seconds lost per segment boundary; Vercel function time per run.
- **Owner**: apply `0020`; accept server-side run state for 72 h and its privacy wording; go for the test service.

### WP-E5 — Atelier spike, then the sandbox backend (parallel, no HOT file)

- **Goal**: measure every **[U]** fact about Sandboxes on a real one; then implement `SandboxRunner`.
- **Creates**: `birds/envs/sandboxes.py` (GraphQL create / poll / destroy, HTTP-API token + exec for start and
  keep-alive, registry, per-sandbox token), `scripts/sandbox_spike.py` (the measures below, one JSON report),
  `scripts/sandbox_checkpoint.py` (builds `bird-toolchain-<version>`), `deploy/supabase/migrations/0021_workspaces.sql`
  + smoke file, `tests/test_envs_sandboxes.py` (fake Railway API), `docs/measures/sandbox-spike-<date>.md`.
- **Touches**: nothing else.
- **Railway (TEST only)**: new project **`bird-sandboxes`**, environment **`test`**, **no service**; one project
  token for that environment (created by the owner, stored as `BIRD_SANDBOX_TOKEN` in Vercel **Preview** scope
  only); sandboxes created by the script: private-network mode, one domain on port 8080, idle timeout 30 min
  (5 on Trial), size 2 vCPU / 4 GB if the plan allows **[U]**, region = an EU region if one hosts sandboxes.
- **Spike measures (gate before any backend code)**: S1 regions that host sandboxes, any in the EU; S2 boot p50 /
  p95 from the standard image and from the checkpoint; S3 default / maximum size and disk; S4 does the published
  domain work, how long until it answers, any limit on domains, is it reachable without Railway auth; S5 does
  domain traffic reset the idle timer; does a no-op exec; does the redirected daemon leave the timer free; S6 does
  an image entrypoint run; S7 do the runner's namespaces work in the VM (`/healthz`: `network: isolated`), does the
  `nftables` rule hold, can two sandboxes reach each other; S8 HTTP exec API: stdin, body and output limits,
  streaming; S9 do sandbox calls count in the hourly API limit; S10 checkpoint price; S11 real cost of 50 scripted
  sessions against § 4.
- **Decision gate**: T1 (published domain) if S4, S5 and S7 pass; else T2 (exec transport); else stop and report.
  No EU region → Atelier stays `owner`-only until the owner decides (§ 8).
- **Tests**: fake-API tests: double `ensure` race, creation failure three times → `unavailable`, cap reached →
  `queued` then fallback to Calcul, dead domain → `stored` → recreate, token never logged.
- **Measure**: « rangé → prêt » p50 / p95; first-command latency; zero sandbox left alive 45 min after a test run.
- **Owner**: paid plan (Trial allows 10 sandboxes and 5-minute idle only); create the project and its token; region
  and privacy statement.

### WP-E6 — Runner v11 (HOT: after the rebuild; exclusive owner of `deploy/runner/*`)

- **Goal**: one runner image for Calcul, the test work service and the VM.
- **Touches**: `deploy/runner/runner.py`, `deploy/runner/Dockerfile`, `deploy/runner/check_page.cjs`,
  `deploy/runner/README.md`, `docs/RUNNER.md`; **creates** `tests/test_runner_v11.py`.
- **Content**: per-call `net` (`none | packages | hosts[]`, bounded by the service's own setting) and `env`;
  `{"moved": "b…"}` at the foreground limit; `keep` on background tasks; memory watchdog per session (sum of
  resident memory, kill the session's group, not the container); `RUNNER_MODE=guest` (one tenant, lifecycle scripts
  allowed, `nftables` rule, bind for the published port); `check-page` of a joined URL; toolchain added at build
  time: `vite`, `esbuild`, `typescript`, `react`, `react-dom`, `tailwindcss`, `vitest`, `eslint`, `prettier`,
  `pnpm`, `ruff`, `uv`, with a seeded npm cache.
- **Railway (TEST only)**: service **`bird-work-test`**, project `prolific-happiness`, environment `test`;
  source = the repo, branch = the package's branch, root directory `/deploy/runner`, builder Dockerfile, watch
  pattern `deploy/runner/**`; 1 replica; **no volume**; serverless sleep off during measures; healthcheck
  `/healthz`; restart on failure, 5 retries; one generated public domain on 8080; memory limit 4 GB and 4 vCPU if
  the plan allows **[U]**; variables `PORT=8080`, `RUNNER_TOKEN` (new, ≥ 32 random characters, never the
  production one), `RUNNER_PACKAGES=pypi,npm`, `RUNNER_MAX_TIMEOUT_S=600`, `RUNNER_SESSION_TTL_S=86400`,
  `RUNNER_SESSION_MB=1500`, `RUNNER_SESSION_RUN_S=3600`, `RUNNER_BG_MAX_S=7200`, `RUNNER_CONCURRENCY=6`,
  `RUNNER_MEM_MB=1536`, `RUNNER_PACKAGE_MB=600`, `RUNNER_SESSION_RSS_MB=2560`. Reached only from Vercel Preview
  deployments and `owner` accounts. Production `bird-runner` is not touched.
- **Tests**: a 3 GB allocation kills its own session only; a call without `net` has no gate; a call asking more
  than the service allows is refused; moved task keeps its output; existing runner suites unchanged.
- **Measure**: a Vite + React + Tailwind site and a TypeScript three.js game install and build (0 of 2 today);
  cold vs warm install time; peak memory with 4 builds at once, 0 container kill; `/healthz` of the test service
  noted.
- **Owner**: go for the test service.

### WP-E7 — The loop seam (HOT: after the rebuild; done with the rebuild agents)

- **Goal**: the rebuilt loop uses the environment, the sync library, the run store; tasks belong to the workspace.
- **Touches**: `birds/canvas/work.py`, `birds/web/canvas_work.py`, `birds/web/codegit_tools.py`,
  `birds/web/codegit_web.py`, `birds/harness/agentfirst.py`, `birds/web/backends.py` (`usage` gains `breakdown`
  and `reads`; `disabled_connectors` applied when the tool list is built), `birds/harness/catalog.py` and the
  training / evaluation files of every tool whose description changes (`project_run` with `name`, `keep` and
  "moved"; `project_output`; `project_stop`); **creates** `tests/test_work_envs.py`.
- **Contract asked of the rebuild** (four things): (1) the whole state between two steps is one serialisable value;
  (2) a pause hook before the deadline that calls `work_runs.pause(state, frames)`; (3) every execution goes through
  `birds.envs.backend` obtained from `route.runner_for`, with `sync.delta` before and `sync.accept` + commit after
  each command; (4) `session` events and the `usage` breakdown are emitted from harness data. Plus: `bg_end` stops
  only tasks without `keep`; consent with nobody present sets `waiting_person`; between steps a background run
  yields to a waiting person-present request (mechanism to settle here **[U]**).
- **Railway**: uses `bird-work-test`, `bird-driver-test`, the sandbox `test` environment. Nothing new.
- **Tests**: formatter change appears as a « commande » commit and is undone by « Annuler »; a moved install is
  followed, not restarted; a kept dev server is listed at the next turn; state round-trip through `work_runs`;
  trigger bench unchanged.
- **Measure**: the fixed journey set (React + Vite site from zero, three.js game in 10 turns, pytest repository,
  `.docx` edited by script): builds before / after; share of command-made changes present in Modifications
  (today 0); bytes re-sent per command; share of turns that re-display the updated element (continuity rule, target
  100 %); then WP-E4's long-run measures.
- **Owner**: budgets per tier (§ 8).

### WP-E8 — Pull requests in Modifications (parallel, no HOT file)

- **Creates**: `birds/web/codegit_pr.py` (routes `/api/code/pr/state`, `/ready`; finds the pull requests of the
  project's branch by a GitHub read, so the publish route under rewrite needs no change), `tests/test_codegit_pr.py`.
- **Touches**: `birds/web/codegit_github.py` (`draft=True`, `mark_ready`, `pull_state`, checks summary).
- **Railway**: none. **Tests**: fake GitHub; signed card required for « Marquer prête »; at most one refresh a
  minute; the browser never calls GitHub. **Measure**: journey « publier puis corriger » ends with one updated
  pull request and the right state in the panel. **Owner**: a test repository.

### WP-E9 — Environment settings sheet (after E1, E2; no HOT file)

- **Creates**: `birds/web/env_web.py` (`/api/env/prepare`, `/save`, `/setup`; writes `meta["env"]`),
  `birds/web/static/env-settings-data.js`, `env-settings-i18n.js`, `env-settings.css`, `tests/test_env_web.py`,
  `tests/js/env-settings.test.mjs`; **fills** `birds/web/static/env-settings.js` (stub from E2).
- **Content**: network (three radio choices, host list), variables with « Pas de mot de passe ici : ces valeurs
  sont lisibles par le code exécuté », setup script and its last result, limits shown; signed card on save; the
  model cannot apply a change. Named reusable environments (`0022_environments.sql`) only if asked later.
- **Tests**: a README or a tool result cannot widen an environment; card digest mismatch refused; IP / wildcard
  refused. **Measure**: a project calling one allowed API end to end on Atelier; captures looked at.
- **Owner**: whether `hosts` is offered to all accounts or paid plans.

### WP-E10 — Built previews, level 2 (HOT `canvas_web.py`: after the rebuild)

- **Touches**: `birds/web/canvas_web.py` (`FRAME_CSP` + `worker-src blob:`, `'wasm-unsafe-eval'`; frame bootstrap
  loads the in-memory file system), `birds/web/static/canvas.js` (« Aperçu (version construite) », « Reconstruire »),
  `birds/web/codegit_store.py` (`put_build` / `get_build`, sealed, replaced at each build); **creates**
  `birds/web/build_web.py` (`/api/code/project/build`; added to `envs_boot`'s list by E1 in advance),
  `tests/test_build_web.py`, `tests/js/canvas-vfs.test.mjs`; **fills** `birds/web/static/canvas-vfs.js`.
- **Tests**: a build with GLB, textures, audio, a worker and wasm loads with **zero** network request (Playwright
  request log empty); CSP regression tests; bundle limits (50 MB, 2 000 files); stale bundle labelled.
- **Measure**: the Vite site and the three.js game of WP-E6 seen by the person at 360 and 1440 px; the preview
  equals the agent's screenshots at 360 / 768 / 1280.
- **Owner**: none.

### WP-E11 — Bird local relay and secure-mode panel (after E1, E2)

- **Creates**: `birds/web/runner_relay.py` (`/api/runner/relay/*`: account required, session derived server-side,
  daily meter), `tests/test_runner_relay.py`. **Touches**: `birds/web/local.py` (relay transport for the runner),
  `docs/LOCAL.md`, `docs/SECURE_MODE.md` (the panel's lines).
- **Tests**: refused without a local-beta account; no runner or Railway token in the local app; secure mode: the
  snapshot is built locally with `kind: secure`, zero outbound packet (existing offline proof).
- **Measure**: the 10 fixed journeys pass from Bird local through the relay. **Owner**: daily relay quota.

### WP-E12 — Live previews, level 3 (optional, last)

- Not specified further here on purpose. Needs: a Bird-owned domain on a separate registrable domain with wildcard
  DNS, a gateway service, one `frame-src` source. Decide after measuring how often people ask for a server app.

### Order

```
E0 (owner, today)
 ├─ E1 ─┬─ E2 ─┬─ E9
 │      │      └─ E11
 │      ├─ E3 ┐
 │      ├─ E4 ┤          (E1–E5, E8 run in parallel; none touches a HOT file)
 │      ├─ E5 ┤
 │      └─ E8 │
 └─ [agent rebuild lands] ─ E6 ─ E7 ─ E10 ─ (E12)
```

E2 is worth shipping even if nothing after it happens. E6 + E7 turn the panel's three honest weak points (files
that do not come back, tasks that die with the turn, the silent 30-minute wipe) into fixed ones.

---

## 7. Variables (declared once, by WP-E1)

| Where | Name | Meaning |
|---|---|---|
| Vercel | `BIRD_SESSION_PANEL` = `0 / owner / 1` | the panel |
| Vercel | `BIRD_ENVIRONMENTS` = `0 / owner / 1` | environment record, sync, settings sheet |
| Vercel | `BIRD_ATELIER` = `0 / owner / 1` | sandbox per project |
| Vercel | `BIRD_SANDBOX_TOKEN`, `BIRD_SANDBOX_ENVS` (ordered environment ids), `BIRD_SANDBOX_CHECKPOINT`, `BIRD_SANDBOX_REGION`, `BIRD_SANDBOX_IDLE_MIN` | the fleet; token = project token of the sandbox environment only |
| Vercel | `BIRD_WORK_RUNNER_URL`, `BIRD_WORK_RUNNER_TOKEN` | the shared work runner (test and `owner` only) |
| Vercel | `BIRD_WORK_BACKGROUND` = `0 / owner / 1`, `BIRD_WORK_SLOTS`, `BIRD_WORK_MAX_MIN`, `BIRD_WORK_DAY_MIN` | runs on the server, queue, budgets |
| Vercel | `BIRD_DRIVER_URL`, `BIRD_DRIVER_TOKEN` | the driver |
| Vercel, Preview scope | the same names pointing at the `test` resources | previews never touch production |
| Railway `bird-driver` | `DRIVER_TOKEN`, `BIRD_APP_URL`, `PORT` | nothing else |
| Sandbox `env` | the runner's `RUNNER_*` settings and its own token | no Bird secret, no Railway token |

No new key: session, workspace and token derivations use HKDF from `BIRD_DATA_KEY`.

---

## 8. What the owner must decide or provide

1. **Today**: Railway paid plan (Hobby) + a hard usage limit + redeploy. The trial period ends tonight **[V]**.
2. **Region and privacy text**: `bird-runner` is in US East today **[V]** study 1. Move runners to an EU region?
   If no EU region hosts sandboxes (WP-E5, S1): keep Atelier `owner`-only, or disclose where execution happens.
3. **One deploy branch** (`main`) for Vercel and every Railway service (three branches feed production today).
4. **Go for the test resources**: environment `test`, `bird-driver-test`, `bird-work-test`, project
   `bird-sandboxes` + its token, Vercel Preview-scope variables.
5. **Server-side run state for 72 h** and background work with the tab closed: accept, with its wording.
6. **Budgets**: run length per tier (proposal: visitor 20 min, signed-in 60 min, background allowed 3 h), computing
   per account per day (proposal 4 h), live Atelier workspaces per account (proposal 1 free, 3 paid), whether
   visitors keep any execution.
7. **Who gets Atelier**: every signed-in account (about 1 USD per daily user per month at the cap **[U]**) or paid
   plans only. And **Pro** on Railway before opening it to all (cap 100, 10 000 API requests/h).
8. **npm lifecycle scripts on inside Atelier** (recommended; off on shared runners).
9. **Office per-file limit** in projects (proposal 10 MB) and whether large projects need more than the 50 MB
   sealed archive.
10. **E-mail at the end of a long run** (opt-in, no content): yes / no.
11. **Words**: « Session », « Calcul », « Atelier », « Hors ligne »; « Modifications », « Livrables » kept.
12. **Migrations** `0020`, `0021` to apply when their package is validated.
13. Later, separately: a preview domain (WP-E12); "network secrets"; named reusable environments.

---

## 9. Rejected, and why

| Rejected | Why |
|---|---|
| A broker service with a reverse WebSocket per machine (Designs 1 and 3) | a second protocol, an always-on single point, four unverified dependencies; the project token is already limited to one environment; kept only as fallback T3 |
| The agent loop on a Railway worker now (Design 3) | second home for the harness and its secrets while the loop is being rewritten; no throughput gain with a single-slot model; the server-side state and journal are what a worker would need anyway, so the door stays open |
| Shared work runner opened to all accounts with packages (Design 2 as an end state) | one kernel for strangers with the gate open; cannot scale out on Railway; one kill stops everyone |
| A pool of runner replicas with a router | no sticky sessions, no replicas with volumes: Bird would be writing a scheduler |
| One Railway service or environment per user project | slow to create, API-rate-limited, weak boundary; right only for publishing a lasting site, which is out of scope |
| Railway forks / PR environments per user | they copy Bird's own stack; useful for Bird's development only |
| Volumes or a Railway bucket for user data | one volume per service and no replicas with it; a second home for user data beside Supabase; nothing durable is needed on Railway once the harvest exists |
| Dependency checkpoints per owner, shared package cache | a cache-poisoning path and an unknown price; revisit with the measured install times |
| Live preview on `*.up.railway.app`, or on a sub-domain of `askbird.io` | a third party for the CSP; cookies of the app within reach |
| Secrets inside an environment; a "full Internet" level | readable and exfiltrable by model-written code |
| « Cet ordinateur » execution in Bird local (Design 3), own container (Design 2) | only the secure mode may touch the person's computer (project rule) |
| A global `rev` counter and `GET /api/session/{cid}` | conversations are not stored on the server; a capability must not sit in a URL |
| Outputs table + bucket (Designs 1 and 3) | harvested files are commits; canvas artefacts stay page-held; no new store in v1 |
| Web push | registers the browser with a vendor's push service |
| Auto-fix watcher on pull requests | the panel shows checks and prepares a message; the person sends it |

---

## 10. Unverified — each is a measure in a named package

- Sandboxes: regions (any EU), boot time, sizes and disk per plan, domain behaviour and limits, whether domain
  traffic resets the idle timer, image entrypoint, reachability between two sandboxes, HTTP exec API limits and
  stdin, whether its calls count in the hourly limit, checkpoint price, the VM technology (WP-E5, S1–S11).
- Whether the runner's namespaces and an `nftables` rule work inside a sandbox VM (WP-E5, S7).
- Railway services: memory / vCPU ceiling per service on Hobby and Pro, ephemeral-disk behaviour at restart,
  draining time (WP-E0, WP-E6). No full docs page could be read (`fetch-docs` fails).
- The live production runner's `/healthz` (isolation state on Railway's kernel) (WP-E0).
- Vercel: the function region, whether production uses the Supabase code store, function time of long runs
  (WP-E4). Vercel was not read today.
- How the app can know that a person-present request is waiting for the model slot (WP-E7).
- The shape of the rebuilt loop: only the four contracts of WP-E7 are assumed; `Work.state()` was seen at
  `work.py:794` on `be519af`, before the rebuild lands.
- Every cost figure: Railway's rates are from docs snippets; the usage profiles are assumptions (WP-E5, S11).
- `Repo.changes` time on a large tree; install times; segment overhead (WP-E3, E6, E4).
