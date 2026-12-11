# Bird today: execution environments (study 1)

Read on 2026-12-11, repo `/home/user/BirdS` at `5c14593` (branch `claude/practical-planck-npk5ip`), plus read-only
calls to Railway (project `prolific-happiness`) and Vercel (project `bird-s`). Nothing was changed anywhere.
`birds/canvas/work.py` and `birds/web/canvas_work.py` are being rewritten by other agents: line numbers for those two
files are a snapshot of this commit.

Not checked: the runner's live `/healthz` (host not allowed from this session, so `network: isolated`, `sessions:
separated`, `user: per_session` are NOT confirmed on Railway's kernel), Vercel environment variable names (task said
list only), Railway logs.

---

## 1. The real deployment

### Railway, project `prolific-happiness` (one environment: `production`, no staging, no PR environments)

| Service | Source | Region | Volume | Public domain | Private name |
|---|---|---|---|---|---|
| `bird-runner` | repo branch `claude/hopeful-cray-drzc5i`, root `/deploy/runner`, Dockerfile, watch `deploy/runner/**` | `iad` (US East), 1 replica | **none** | `bird-runner-production.up.railway.app` → 8080 | none listed |
| `SearXNG` | repo branch `ccr-f7b26c02-9v78gg`, root `deploy/searxng` | `iad` | none | yes | `searxng` |
| `SearXNG-copy` | same as SearXNG | `iad` | none | yes | `searxng-copy` |
| `Redis` | image `redis:8.2.1` | `iad` | `redis-volume` 500 MB at `/data` | none | `redis` |

- `bird-runner` variables (names only): `PORT`, `RUNNER_TOKEN`. Nothing else is set, so every limit is the code's
  default: `RUNNER_PACKAGES` empty (no npm / pip install), `RUNNER_NETWORK` off, `RUNNER_MAX_TIMEOUT_S` 120,
  `RUNNER_CONCURRENCY` 4, `RUNNER_SESSION_TTL_S` 1800, `RUNNER_SESSION_RUN_S` 900, `RUNNER_BG_MAX_S` 900.
- Deploy settings: healthcheck `/healthz`, restart on failure (5 retries), no sleep setting shown, tracing off.
- **Live build = commit `bcc16e1` (2026-12-10 20:26 UTC), which is runner v9.** The repo is at v10
  (`deploy/runner/runner.py:99`): the acceptance checks (`accept`) added by `a2a98d2` and `5c14593` exist only on
  `claude/practical-planck-npk5ip`, not on the branch Railway builds. Diff since the live commit: `check_page.cjs`
  +223 lines, `runner.py` +73. Later pushes to the deployed branch show `SKIPPED` (watch pattern, nothing under
  `deploy/runner/` changed).
- Metrics, last 7 days: CPU max 0.23 vCPU, average 0.0005 (idle); **memory limit 1 GB**, max used 0.49 GB; CPU limit
  20 vCPU; disk 0; network a few kB. The runner is essentially unused in production so far.
- Billing: workspace plan is **`trial`**. Period 2026-12-03 → 2026-12-11 23:59 UTC, usage 0.84 USD (all four
  services), credit balance 3.98 USD, no usage limit set, no paid plan.
- Three branches feed production: runner from `claude/hopeful-cray-drzc5i`, SearXNG from `ccr-f7b26c02-9v78gg`,
  Vercel from `main` and `ccr-f7b26c02-9v78gg` (`vercel.json:10-16`). Harness and runner versions can drift apart; the
  harness copes by reading `/healthz` (`birds/harness/runner.py:229-243`).

### Vercel, team `DUBROU`, project `bird-s`

FastAPI, domains `askbird.io`, `www.askbird.io`, `bird-s.vercel.app`, plus a branch alias for
`claude/hopeful-cray-drzc5i`. Latest production deployment READY. `vercel.json:3-6`: fluid compute, `maxDuration` 300.
SSO protection on all deployments except custom domains.

---

## 2. How a call reaches the runner

```
browser ──> Bird app on Vercel ──HTTPS, one shared Bearer token──> bird-runner (one container, Railway iad)
```

- **Protocol**: plain JSON over HTTPS, a stdlib `ThreadingHTTPServer` (`deploy/runner/runner.py:1675`). Routes
  `POST /v1/exec`, `/v1/files`, `/v1/file`, `/v1/check-page`, `/v1/bg`, `/v1/look-site`, `GET /healthz`
  (`runner.py:1578`). `/healthz` is unauthenticated and publishes version, limits and isolation state
  (`runner.py:1561-1574`).
- **Auth**: one static token for the whole product, `Authorization: Bearer`, constant-time compare
  (`runner.py:1580-1582`); the service refuses to start under 24 characters (`runner.py:1665`). Client side:
  `BIRD_RUNNER_URL` (https only, or loopback http, `birds/web/settings.py:194-199`) and `BIRD_RUNNER_TOKEN`
  (`settings.py:537-538`). There is no per-user or per-session credential: whoever holds the token can read and write
  every session folder by name.
- **Session identity**: `sha256("bird-session:" + cache_salt)[:40]` (`birds/harness/runner.py:71-82`), where
  `cache_salt = sha256("bird-cache-salt-v1\0" + conversation_id)` and `conversation_id` is a random id the browser
  sends (`birds/web/backends.py:3649-3659`, `:3882`). No server secret and no account id enter the derivation. Project
  runs use the same id + `"p"` (`birds/web/codegit_tools.py:890`). Without a conversation id: a random folder per run.
- **Payloads and size limits**

| Call | What travels | Limit |
|---|---|---|
| `/v1/exec` | the command or Python text, `timeout`, optional `stream`, `join` | body 200 kB (`runner.py:103`), code 60 000 chars (`birds/harness/runner.py:20`), timeout ≤ 120 s (`runner.py:111`) |
| `/v1/files` | one file, base64 in JSON, plain name only (no folder) | 20 MB (`runner.py:104`, `birds/harness/runner.py:173`) |
| `/v1/file` | one file back, base64, plain name only | 20 MB |
| `/v1/check-page` | the page's files + Bird's bundler + frame HTML and CSP, on every check | body 3 MB, ≤ 60 files, 1 MB each (`runner.py:155`, `:1297-1305`) |
| `/v1/bg` | `start` / `read` / `stop` / `list` | output kept in memory, last 1 MB; 64 kB per read (`runner.py:942-943`) |

- **Are project files sent on every call? Yes.** Each `project_run` (foreground or background) zips the whole tree at
  the current commit and uploads it as `project.zip` (`codegit_tools.py:877-892`, called at `:913` and `:1048`); the
  command is prefixed with `SYNC`, which unzips over the previous copy and removes files that left the manifest
  (`codegit_tools.py:308-320`). So `node_modules` and build output survive between runs of a session, but the source
  goes up whole each time, capped by the 20 MB transfer limit (a project may be 25 MB, `birds/canvas/gitrepo.py:34`).
- **The sync is one-way.** Nothing in the project tools reads files back (`runner.get_file` is used only by the chat's
  `run_python` / `run_command` path, `birds/harness/tools/actions.py:421`). What a command generates on the runner (a
  build in `dist/`, a formatted file, a lockfile, an edited .docx inside a project) never returns to the git project.
  And `/v1/file` takes a plain name only (`runner.py:105`, `:1617-1619`): a file in a subfolder cannot be fetched
  unless the command zips it to the top level first.
- **Streaming**: `"stream": true` returns NDJSON lines while the program prints (`runner.py:1540-1559`,
  `birds/harness/runner.py:88-109`); the live console uses it.
- **Wake-up handling**: 3 retries over ~10 s on connect errors or gateway 502/503/504 (`birds/harness/runner.py:25`,
  `:130-151`).

---

## 3. Isolation

**Between users and between conversations** (all inside one container, one kernel):

- one folder per session under `/work`, name = hash, mode 0700 (`runner.py:341-349`);
- one Unix uid per session derived from the folder hash, pool of 50 000 (`runner.py:176-188`): two sessions can share
  a uid by collision;
- user + mount + pid + net namespaces per run when the kernel allows: only the session's own folder is mounted, own
  `/proc`, private `/tmp`, `/var/tmp`, `/dev/shm` of 128 MB (`runner.py:240-262`, `:312-330`);
- child environment is empty of service variables: no token, no platform variable (`runner.py:128-129`, `:836-846`).
- The file's own statement: "not a boundary between two sessions as strong as two machines. Sessions share one kernel"
  (`runner.py:71-72`).

**Network egress**: an empty network namespace, loopback only (`runner.py:223-236`). `RUNNER_STRICT=1` in the image
(`Dockerfile:39`) makes the service refuse to run (503 `not_isolated`) when it cannot isolate (`runner.py:238`,
`:1625-1627`). Optional gate to PyPI and npm only (`RUNNER_PACKAGES`, `runner.py:131-141`, class `Gate` `:618-812`):
CONNECT to three exact hosts on 443, public IPs only, 300 MB down and 1 MB up per session, wheels only, npm scripts
off. **Off in production.** No other outbound path exists: no git clone, no API call, no CDN, no fetch of a model or
dataset from inside a run.

**Limits per run / per session**

| Limit | Value | Where |
|---|---|---|
| Wall time, foreground run | 120 s ceiling; harness asks 60 s for Bird 35B, 10 s for 4B | `runner.py:111`, `birds/harness/models.py:108`, `config.py:110` |
| CPU per process | 60 s | `runner.py:112` |
| Memory per process (written) | 1 GB; address space 16 GB | `runner.py:113-116` |
| File size / session disk | 50 MB / 500 MB (folder wiped when exceeded) | `runner.py:117-118`, `:916-918` |
| Processes, open files | 256 / 256 | `runner.py:204-209` |
| Computing time per session | **900 s per hour**, background tasks included | `runner.py:122-123`, `:856-860`, `:1061` |
| Runs at once | 2 per session; **4 for the whole service**, 5 s wait then 429 | `runner.py:125`, `:127`, `:1629` |
| Background tasks | 3 running per session, 900 s each (harness: 2 running, 6 per turn, 600 s) | `runner.py:940-941`, `codegit_tools.py:570-572` |
| Page checks | 15 s each, 12 per minute per session | `runner.py:151-152` |

**What user-written code can reach**: its session folder, the image's toolchain, read-only `/opt/bird-runner`
(three.js, checker scripts), its own loopback. Not: the Internet, Railway's private network (Redis, SearXNG), other
sessions' folders or processes, the token. Chromium runs with `--no-sandbox` (`deploy/runner/page_probe.cjs:64`): the
session's namespaces are the only wall around a page under test.

**App side**: a command is a consent step, once per command prefix per turn, always for an install, always after a
file looked like orders (`birds/canvas/work.py:396-408`); tool output is treated as untrusted data
(`birds/harness/guard.py:558-597`). User secrets (GitHub token, MCP tokens) are sealed with AES-256-GCM and bound to
owner + server URL (`birds/web/studio/seal.py:1-13`); none is ever sent to the runner. The runner has no concept of a
per-project secret or environment variable at all.

---

## 4. Persistence

| What | Where it lives | Lifetime |
|---|---|---|
| Project source and history | Bird's git store: disk (`BIRD_CODE_DIR`) or Supabase (sealed tar of the bare repo in a private bucket, 50 MB max) | 30 days unused (`birds/web/codegit_store.py:52`, `:599`); quotas 50 projects, 200 MB, 45 MB per archive (`:604-605`) |
| Project limits | 2 000 files, 2 MB per file, 25 MB per version | `birds/canvas/gitrepo.py:32-34` |
| Working copy on the runner (`project/`, `node_modules`, builds, pip `.local`) | container filesystem `/work/<hash>` | **30 minutes after last use**, then deleted (`runner.py:119`, `:1508-1522`) |
| Python variables between `run_python` calls | `.bird_state/` in the session folder | same 30 minutes (`docs/RUNNER.md:590-607`) |
| Background task output | runner process memory | until the task's session expires or the process restarts |
| Per-session quotas and counters | runner process memory (`_USAGE`, `runner.py:579`) | reset on restart |

**Lost on every runner redeploy or restart** (no volume is attached): all session folders, all installed packages,
all running background tasks and their output, all quota counters. A push that touches `deploy/runner/**` on the
deployed branch triggers exactly that, for every user at once.

**Without a persistent store on Vercel** the loop works in the instance's temp folder; a paused turn carries the
project's text files in the signed state up to 320 000 characters (`birds/web/canvas_work.py:830-855`); beyond that
the continuation answers "work could not be resumed" (`LOST`, `canvas_work.py:641`). Binary files do not travel
(`docs/CODE_PROJECTS.md:234-244`). Whether production has the Supabase store on was not checked (Vercel variables).

---

## 5. Concurrency

One container, one replica, for everyone. Four POSTs are served at a time across all users, and file transfers and
background reads take a slot like a run does (`runner.py:1629`). A streamed 60 s build holds a slot for 60 s. With
five people building at once, the fifth gets "the remote computer is busy" after 5 s
(`birds/harness/runner.py:152-156`).

Memory: Railway reports a 1 GB limit for the service, while the code allows 1 GB per process, several processes per
run, and 1 GB per Chromium process (`runner.py:113`, `:153`). One heavy build plus one page check can exceed the
container limit; the kill then takes every session with it. `docs/RUNNER.md:189` already says to set the service's
memory limit; it has not been raised.

Adding replicas would not work as is: session folders, background tasks and quotas are local to one container, and
nothing routes a session to the replica that holds it.

---

## 6. Preview

- **In the person's browser**: the code canvas bundles the project's files client-side and runs them in Bird's own
  sandboxed frame under a strict CSP. Nothing is served from the runner.
- **In the runner (verification only)**: `/v1/check-page` rebuilds the same page with the same bundler and frame in
  headless Chromium, all network aborted (`deploy/runner/check_page.cjs:194-202`), at 360 / 768 / 1280 px, with
  screenshots for the model and, in v10, acceptance steps. A multi-page site names the page per check
  (`runner.py:1235`); links between pages are not followed.
- **A dev server** (`npm run dev`, `python -m http.server`) can run as a background task and be reached by the
  agent's own `curl` through `join` (`runner.py:1115-1131`, `codegit_tools.py:908-916`). It is bound to a loopback
  inside a network namespace: **no route exposes it to the person's browser**, and no proxy endpoint exists in the
  app. So anything that needs a build step or a server (Vite, Next, a Flask API, a WebSocket game server) can be built
  and curl-tested by the agent but not seen by the person.
- 3D: Bird's three.js is vendored in the image (`Dockerfile:34-36`) and Chromium uses SwiftShader software GL
  (`page_probe.cjs:69`); a 15 s check budget covers start-up, three widths and the scenarios.

---

## 7. Toolchains and packages

Image `python:3.13-slim-trixie` (`deploy/runner/Dockerfile:13-27`):

- Node.js + npm (Debian's), global TypeScript; gcc / make; git, curl, jq, ripgrep, sqlite3, zip / 7z / xz, tree.
- Python: numpy, pandas, scipy, sympy, matplotlib, seaborn, scikit-learn, statsmodels, plotly, networkx, pytest,
  jinja2, requests, beautifulsoup4, lxml, pyyaml.
- Office and PDF: **LibreOffice Writer / Impress / Calc**, python-docx, python-pptx, openpyxl, xlsxwriter, pypdf,
  pymupdf, pypdfium2, reportlab, pandoc, poppler, ghostscript, qpdf, tesseract (fra + eng), DejaVu and Liberation fonts.
- Media: ffmpeg, imagemagick, librsvg, graphviz, cairosvg, pillow.
- Browser: Debian Chromium + `playwright-core` 1.63.0 pinned (`deploy/runner/package.json`), used only by the
  service's own checker scripts.
- Not in the image: vite, esbuild, react, next, eslint, prettier, jest / vitest, pnpm / yarn / bun, Go, Rust, Java,
  .NET, PHP, Ruby, Docker, a database server other than sqlite.

**Package installation**: coded (the registry gate), **switched off in production**, and an install always asks the
person (`work.py:316`, `:404`). Packages land in the session folder (`.local`, `node_modules`, `.npm` cache) and die
with it after 30 idle minutes; there is no shared cache, so each conversation re-downloads within its 300 MB quota.
With the gate off, `npm install` fails and a modern front-end project (React, Vite, Tailwind) cannot be built at all.
`git clone` from inside a run is impossible in either case (repositories come in through the app's guarded clone,
3 MB zip / 25 MB tree).

---

## 8. Long work: what bounds it today

- One HTTP request: 300 s on Vercel; a loop segment is 240 s and pauses itself before the deadline
  (`work.py:366`, `:814-818`); the page re-posts the signed state to continue.
- One turn: **1 200 s over all segments, 40 generations, 150 tool calls, 60 writes, 25 runs, 120 000 output tokens**
  (`work.py:362-368`).
- Runner: 900 s of computing per session per hour, 120 s per foreground command, 900 s per background task.
- Background tasks are stopped when the turn ends (`work.py:1052-1056`, `codegit_tools.py:1174-1190`).
- The continuation is driven by the browser tab: if the person closes it, the turn stops at the next segment
  boundary. No server-side worker or queue carries a turn.
- Bird Local: `docs/RUNNER.md:532-534` says it should reach the runner through Bird's relay and that this is "not yet
  done". The only relay routes are search and quotes (`birds/web/server.py:1667`, `:1740`). Secure mode has no runner
  by design; its local sandbox is designed, not built (`docs/SECURE_MODE.md:94-160`).

---

## 9. Gaps and risks for "an agent that runs as long as needed on a real code base"

Ordered by how directly they block the owner's request.

1. **No environment as an object.** A session folder appears on first use and vanishes after 30 idle minutes. Nothing
   has a name, a status, a creation time, a network policy, a set of variables or a setup step, so there is nothing
   for an "Environment" panel to show beyond "Bird Runner, network off".
2. **Trial plan, 3.98 USD of credit, billing period ending tonight (2026-12-11 23:59 UTC).** What happens to the
   services when a trial's credit or period runs out was not verified here; it needs the owner's attention before
   anything is built on this project.
3. **Live runner is v9, repo is v10**, built from a different branch than the one being worked on. Acceptance checks
   answer "not played" in production until the branch Railway watches carries `deploy/runner` v10.
4. **No durable workspace.** No volume; a redeploy or an out-of-memory kill erases every user's working copy,
   packages and running tasks. A dependency install is redone after every 30-minute pause.
5. **No package installation in production** (gate off): no React / Vite / Tailwind / test-runner project can be built.
6. **Hard time ceilings far below "as long as needed"**: 20 minutes and 40 generations per turn, 15 minutes of
   computing per hour per conversation, tab must stay open.
7. **One shared container, 4 concurrent calls, 1 GB of memory.** Cannot be scaled out without session routing. One
   user's heavy build degrades or kills everyone's.
8. **One-way file sync, whole project re-uploaded per command, 20 MB cap.** Generated files never return to the
   project; real repositories with assets hit the cap (and the 3 MB import / 25 MB project limits before that).
9. **No preview of anything served.** Only static pages bundled in the browser are seen by the person.
10. **Isolation is namespaces in a shared kernel**, with Chromium unsandboxed inside it, and the live isolation state
    unverified. One static token opens every session; session ids derive from a browser-supplied id with no server
    secret or account binding.
11. **No secrets or variables per environment**, no allowlist per environment: the network is all-or-registries,
    set once for the whole service by the operator.
12. **Region `iad` (US East)** for a product presented as French and privacy-first: user files and code are processed
    in the United States. A data-residency decision for the owner.
13. **Bird Local has no runner path; secure mode has none by design.** The "three modes" rule is not met for
    execution.
14. **Nothing to feed the other panels yet**: files produced come back only through the chat path (8 to 16 files,
    3 MB each, 12 MB total, `actions.py:177-179`); background tasks exist only inside a turn; "changes" exist in the
    git store (diff, history, GitHub publish with PR) and are the most complete part.

## 10. What already exists and can be kept

- A clean, small HTTP contract with capability discovery through `/healthz`, so the harness adapts to the runner it
  finds. A per-session sandbox service can sit behind the same routes (`runner.py:72`, `docs/RUNNER.md:67-71`).
- A careful threat model with tests: empty child environment, O_NOFOLLOW, strict mode, egress gate with quotas and
  abuse kill (`docs/RUNNER.md:191-211`).
- Background tasks with paged output and `join` (start / read / stop / list): the data an in-product "Background
  tasks" list needs, minus survival across turns.
- A git store with history, diff, restore, branches, bundle export, GitHub attach / publish / pull request behind a
  signed confirmation card: the data a "Changes" panel needs.
- Page verification in a real browser with screenshots and acceptance scenarios (v10).
- A full Office / PDF toolchain already in the image for script-driven edits of real files.
