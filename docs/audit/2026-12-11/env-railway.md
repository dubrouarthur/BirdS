# STUDY 2 — Agent environments for Bird on Railway

Date: 2026-12-11. Read-only study. Nothing was changed on Railway, Vercel, Supabase or in the repo.

## 0. How this was sourced (read first)

- Source = Railway's own documentation, through the Railway MCP `search-docs` tool (about 70 queries), plus the
  descriptions of the Railway MCP tools themselves (`fork-*`, `create-function`, `create-bucket`, `create-volume`,
  `update-service`, `generate-domain`, `create-tcp-proxy`), plus `search-templates`.
- `fetch-docs` did **not** work in this session: every URL, including the ones `search-docs` had just returned,
  answered "No page exists". `docs.railway.com` is not reachable from the session either (proxy 403, host not in
  the allowed list). So **no page was read in full**: every fact below comes from a search snippet (one section of a
  page) and is quoted with its page and anchor. Tables (plan limits, sandbox sizes, volume sizes) did not come
  through the snippets; those numbers are listed in section 9 as not verified.
- Bird's current state was read in `/home/user/BirdS/docs/RUNNER.md`, `/home/user/BirdS/docs/CODE_PROJECTS.md`,
  `/home/user/BirdS/deploy/runner/railway.json`.
- Railway account as seen by the MCP (read-only list calls): one personal workspace, one project
  (`prolific-happiness`), which holds the `bird-runner` service. The workspace's plan was not checked.

## 1. The headline finding: Railway has a first-class "Sandboxes" product

This changes the question. The task assumed services/environments only; Railway's docs have a product built for
exactly "run agent-written code in a disposable machine".

Page "Sandboxes" (https://docs.railway.com/sandboxes), "Run Sandbox Commands over HTTP"
(https://docs.railway.com/sandboxes/http-api), "railway sandbox" CLI (https://docs.railway.com/cli/sandbox),
"Create your first sandbox" (https://docs.railway.com/sandboxes/quickstart), "Pricing Plans > VM pricing"
(https://docs.railway.com/pricing/plans#vm-pricing).

| Topic | What the docs say (quoted or closely paraphrased) | Anchor |
|---|---|---|
| What it is | "Each sandbox is a programmatically controllable, fully isolated virtual machine. You create one, run commands against it with exec, and destroy it when you're done." | sandboxes#how-it-works |
| Image | Standard image: Ubuntu with Docker (buildx, compose), Node.js, Python, Git, GitHub CLI, several coding agents; other toolchains through mise. Can "boot from your own container image in an external registry"; the image's filesystem becomes the disk. Images on Railway's own registry cannot boot a sandbox. Private images: `registryCredentials`, encrypted, kept out of logs. | #how-it-works, #boot-from-a-container-image, #limitations, #pull-a-private-image |
| Boot sources | Standard image, own image, **template** (built from an ordered list of shell instructions, content-addressed, kept in the environment with no expiry, identical rebuild = instant cache hit), **checkpoint** (named snapshot of a running sandbox's disk, stored server-side in the environment), or **fork** of a running sandbox. | cli/sandbox#templates, #checkpoints, sandboxes#forking |
| Fork semantics | "The fork gets a copy of the filesystem and boots fresh, without the source's running processes or memory." Same environment and region. A fork inherits **none** of: idle timeout, size, network mode, domains, env. | quickstart#3-create-fork-and-verify, sandboxes#forking |
| Checkpoint semantics | "boots fresh from a copy of the checkpointed disk, so files are preserved but running processes are not"; the source can be destroyed and the checkpoint still used. | cli/sandbox#create-a-sandbox-from-a-checkpoint |
| Lifetime | Idle timeout: default 30 min, settable 1–120 min on Hobby and Pro; default 5 min, 1–5 on Trial/Free. `0` disables idle destruction on Hobby/Pro (the sandbox then bills until destroyed). | sandboxes#idle-timeout, #disable-the-idle-timeout |
| What "idle" means | Timer resets on commands or heartbeats; teardown is deferred "while an exec command is running, including a detached command". "A background process outside an active session doesn't keep the sandbox alive on its own." **"There is no pause: the disk and its files are deleted with the sandbox, so checkpoint a sandbox first if you need its data later."** | sandboxes#idle-timeout |
| Long commands | "A command started with exec runs on the sandbox independently of the client that started it. The handle exposes a durable sessionName, so you can stop streaming a command and reattach to it later, even from a different process." SDK commands have no timeout unless `timeoutSec` is set. | sandboxes#long-running-commands, #timeouts-and-output |
| Control planes | TypeScript SDK (WebSocket, fastest per command), CLI, GraphQL (`sandboxCreate` returns while `CREATING`; poll `sandbox(environmentId, id)` until `RUNNING` or `FAILED`), and a plain **HTTP API**: `POST /api/v1/shell-sessions` returns a session token (valid 5 minutes, any number of requests, one sandbox) and a gateway URL. GraphQL `sandboxExec` is deprecated in favour of the HTTP API. HTTP exec is not a login shell (no `~/.profile`). | sandboxes/http-api#how-it-works, #get-a-session-token, sandboxes#create-from-the-api, #running-a-command-without-a-websocket |
| Background over HTTP | "A command counts as exited once every process writing to its stdout and stderr has exited"; to leave a server running, redirect its output (`npm start > server.log 2>&1 &`). Session names: 1–64 chars; "Anyone with access to the sandbox can use any session name in it". | http-api#run-a-command-in-the-background, #retry-safely |
| Files | SDK: `sandbox.files.write / read (string or bytes) / list`. | sandboxes#files |
| Variables | `env` at create "available to every command ... including secrets"; can reference Railway variables (`${{shared.X}}`), resolved at creation. Per-command `env` also exists. | sandboxes#configuration, #running-commands |
| Network | **"Every sandbox has outbound internet access through a NAT gateway."** Two modes, set at create/fork: `ISOLATED` (default: internet yes, environment's private network no) and `PRIVATE` (joins the environment's private network, both directions). | sandboxes#networking, cli/sandbox#private-networking |
| Preview URL | `domains` (prefix + port) publish HTTP servers "on Railway-provided HTTPS domains"; **requires `PRIVATE` mode**. SSH port-forward works in either mode. | sandboxes#public-domains, cli/sandbox#public-domains |
| Size | VM size set at creation (`resources: {cpu, memoryGB}`, fractional vCPU allowed), default and maximum per plan. "The size is the ceiling a sandbox can use, not what you're billed for." | sandboxes#sandbox-size |
| Caps | Per **environment** (not per project or workspace): 10 sandboxes / 1,000 checkpoints on Trial and Free; **50 / 5,000 on Hobby; 100 / 10,000 on Pro**. FAILED sandboxes and template-build sandboxes count until destroyed. | pricing/plans#vm-pricing, sandboxes#sandboxes-per-environment |
| Region | Workspace's preferred region "when that region can host sandboxes, and in US West (us-west2) otherwise". Forks/checkpoints/templates boot where their data lives. | sandboxes#configuration |
| Price | "VM rates, metered per minute, for active CPU, memory in use, and outbound traffic. There is no charge for the size of the VM." **$0.000926 per vCPU-minute of active use ($40 per vCPU-month)**, **$0.000463 per GB-minute in use ($20 per GB-month)**. Memory includes OS and file cache. Docs' own example: a 20-minute agent task at 1 GB and 30% of a vCPU ≈ 1.5 cents; 50 tasks ≈ 75 cents, egress excluded. | sandboxes#pricing |

Consequences for Bird:

1. Tenant isolation by virtual machine exists on Railway without building anything. This is the "une machine par
   conversation" line that `docs/RUNNER.md` § 4 left open because the docs were unreachable on 09/12.
2. **No documented egress control.** A sandbox always has internet. Bird's rule (network cut by default, registries
   only through a gateway with byte caps) has to be enforced **inside** the VM, by Bird's own code. The existing
   runner already does this (empty network namespace, Unix-socket gateway) and can run inside the VM.
3. **No pause.** A sandbox is cattle. Durable state must live elsewhere: Bird's git store (already the design of
   `codegit_store.py`: sealed archive in a private bucket) plus, optionally, a checkpoint as a cache of installed
   dependencies.
4. Bird's server is Python; the SDK is TypeScript. Bird would use GraphQL for create/destroy and the HTTP API for
   commands.

## 2. Environment forks (`fork-create`, `fork-exec`, `fork-push`, `fork-status`, `release-fork`)

Source: the MCP tool descriptions (no docs page for forks surfaced in search; the only docs mentions are "forks count
toward" the cloud-agent creation limit, https://docs.railway.com/cloud-agents#specs-and-limits, and IaC notes).

- A fork is a **new environment in the same project** whose volumes are copy-on-write forks of the source
  environment's volumes: databases start with the source's data, writes never touch the source; each database gets a
  new password.
- Services with a repo deploy trigger deploy from a branch (`branch`, or a new `fork/<key>` branch created in each
  repo).
- It also starts a **working sandbox** on the fork's private network, with a public preview URL for `previewPort`
  (default 3000) and each repo cloned under `/workspace/<repo>`.
- `fork-exec`: one shell command, default timeout 120 s, **capped at 600 s**; `background: <name>` starts it detached
  with logs in `/var/log/<name>.log`; `database` injects the fork database's connection variables.
- `fork-push`: commit and push the sandbox checkout to the fork's own branch, which redeploys the fork.
- TTL: default 4 h, 5 min to 30 days, or "off"; `release-fork` deletes the environment, its forked volumes and the
  `fork/<key>` branch.

What it is for: an agent trying a change against a faithful copy of **the operator's own** stack (Bird's own Railway
project) before merging. It is not a per-end-user environment: a fork duplicates every service of the source
environment, and forks draw on a per-workspace rolling 24 h allowance shared with cloud agents. Useful for Bird's own
development; not the mechanism for customers' projects. It does show the product pattern the owner's screenshot
describes (environment + repo + branch + preview URL + background task with a log).

PR environments (https://docs.railway.com/environments#pr-environments-1): ephemeral environments created per pull
request as "a mirror copy of your workload(s) based on the environment it forks from (production by default)", billed
like any workload (https://docs.railway.com/pricing/faqs#why-is-my-resource-usage-higher-than-expected). Same
verdict: for Bird's own repo, not for users.

## 3. The rest of the platform, fact by fact

| Topic | Fact | Page |
|---|---|---|
| Private networking | "Private networks are isolated at the project and environment level"; services in different environments cannot talk over it; WireGuard-encrypted; names `<label>.railway.internal`. | networking/private-networking/how-it-works#network-isolation, enterprise/security#encryption-at-rest-and-in-transit |
| Egress control for services | Nothing found that restricts a service's outbound traffic. What exists: static outbound IPs (Pro), outbound IPv6 on/off, a WAF that is inbound only, "Automated firewall rules on private networking" listed under Enterprise. Docs advise an external firewall for inbound rules. Outbound bandwidth may be throttled above 100 GB/month. | networking/outbound-networking, networking/waf, enterprise#zero-trust-networking, platform/use-cases#networking |
| Serverless (ex "App Sleeping") | A service with no outbound packets for 5 minutes is inactive; sampling makes it 5–10 minutes in practice; "The first request made to a slept service wakes it" with a "cold boot time" (no figure given). Any outbound packet (NTP, DB keepalive) prevents sleep. | deployments/serverless#inactive-service-detection, #waking-a-service-up |
| Replicas | Up to 200 replicas per region in the settings schema (plan caps not seen); traffic "distributed across all replicas in the closest region using a random load balancing algorithm"; **"Railway does not support sticky sessions"**. | deployments/optimize-performance#load-balancing-between-replicas, networking/tcp-proxy#load-balancing, MCP `update-service` |
| Volumes | "Each service can only have a single volume"; **"Replicas cannot be used with volumes"**; a service with a volume runs in one region; grow live, never shrink; Free/Trial 0.5 GB; a per-plan cap on volumes per project exists; billed per GB-minute. | volumes/reference#caveats, #size-limits, #volume-limits-per-project, #pricing |
| Volume backups | Manual backups limited to 50% of the volume's size; billed for incremental size at volume rates; wiping a volume deletes its backups. | volumes/backups#volume-backup-limits, #pricing, #caveats |
| Ephemeral disk | 1 GB per deployment on Free, 100 GB on paid plans; exceeding it can force a stop and redeploy. | deployments/reference#ephemeral-storage |
| Buckets | S3-compatible; $0.015 per GB-month; "All S3 API operations are unlimited and free. Egress is also unlimited and free", presigned URLs included; regions sjc, iad, ams, sin. | storage-buckets/billing, MCP `create-bucket` |
| Public HTTP | HTTP/1.1, HTTP/2, WebSockets; a request can run up to **15 minutes if data keeps flowing**, closed after 5 minutes of silence; WebSockets exempt, can stay open indefinitely. | networking/public-networking/specs-and-limits#technical-specifications |
| Domains | `*.up.railway.app` per service; custom domains, **wildcard domains supported** (two CNAMEs + one TXT), no overlap between a wildcard and a subdomain owned by another service. | networking/domains/working-with-domains, specs-and-limits |
| TCP proxy | One per service, raw TCP to one application port. | MCP `create-tcp-proxy`, networking/tcp-proxy |
| Cron | A service can carry a cron schedule; minimum interval 5 minutes; the process must run to completion and exit. | cron-jobs, MCP `update-service` |
| Functions | One TypeScript file on Bun, no repo or build; "The function filesystem is not durable". HTTP or script, can be scheduled. Not a place to run user code. | MCP `create-function` |
| Public API | GraphQL. Tokens: account, workspace, project (`Project-Access-Token` header), OAuth. **Rate limit: 100 requests/hour Free, 1,000 Hobby, 10,000 Pro**, custom for Enterprise. | integrations/api#rate-limits, #using-a-project-token |
| Pricing of services | Per-minute metering of what is used: **$20 per vCPU-month, $10 per GB of memory per month** (half the VM rates); egress $0.05/GB; Hobby is $5/month with $5 of usage included and "up to 50 services per project". | platform/compare-to-northflank#railway-2, pricing/free-plan#does-bandwidth-count-against-the-5, pricing/free-plan#free-vs-trial |
| Isolation of services | The security page has a section "Isolation of environments and builds" whose text did not come through. No statement found that a service runs in its own VM. Treat services as containers on shared hosts. | enterprise/security#isolation-of-environments-and-builds |
| Templates marketplace | Nothing Railway-verified for multi-tenant code execution (judge0 and n8n task runners, community, unverified). Not a shortcut. | `search-templates` |

## 4. Cost, order of magnitude

Rates used: sandbox $0.000926/vCPU-min active + $0.000463/GB-min in use; service $0.000463/vCPU-min +
$0.000231/GB-min (derived from $20 and $10 per month). Egress and checkpoint storage excluded (rates for the latter
not found). The usage profiles are my assumptions, not measurements.

| Scenario | Assumption | Cost |
|---|---|---|
| One sandbox, working | 1 GB in use, 20% of a vCPU | about $0.039 per hour |
| One sandbox, waiting on the model or the person | 0.5 GB, 2% vCPU | about $0.015 per hour |
| One work session | 30 min working + 30 min idle before teardown | about 3 cents |
| 1,000 sessions a month | as above | about $30 |
| 10 sandboxes busy 8 h a day, 22 days | working profile | about $70 a month |
| 100 sandboxes busy around the clock (Pro cap of one environment) | working profile | about $2,800 a month |
| Shared runner service, always on (today's design) | 2 GB and half a vCPU on average | about $30 a month, whatever the number of users it can hold |
| One always-on service per project | 0.3 GB idle each | about $3 per project per month; near zero when asleep |

Reading: sandbox compute is cheap per session; what costs is leaving them alive. The idle timeout is the main cost
dial, and memory (not CPU) dominates while the agent waits on the model.

## 5. The three architectures asked for, plus the one the docs suggest

### A. One shared multi-tenant runner service (today's Bird Runner, v8)

- Isolation: Bird's own, inside one container: per-session Unix user, mount/PID/user namespaces, empty network
  namespace, rlimits, quotas, registry gateway (`docs/RUNNER.md`, security table). One shared kernel: a kernel bug or
  a namespace escape crosses tenants. Depends on the host allowing unprivileged namespaces; `/healthz` reports it.
- Cold start: none while the service is up; with Serverless on, a wake-up of unspecified length after 5–10 minutes of
  silence, and everything in memory or on the ephemeral disk is gone (background-task output lives in service memory).
- Cost: flat, about $30 a month at small scale.
- Complexity: lowest; it exists and is tested.
- Limits hit: one volume per service and no replicas with a volume, so it scales **up, not out**; the per-process
  limits do not bound the sum, so a few heavy builds can exhaust the service; session folders die after 30 minutes.
- Previews: no public port per session. Static output comes back as files and is shown in Bird's own viewers; a dev
  server is only reachable from inside the run (loopback of the task, `join`), checked by the runner's browser.
- Long tasks: `/v1/bg` (900 s each, 3 per session). The work loop itself still lives in a Vercel function (300 s).
- Background jobs: yes, bounded, lost on redeploy or sleep.

### B. Pool of runner replicas + session router, workspaces hydrated per session, scale to zero

- Isolation: same as A (shared kernel inside each replica), with fewer tenants per kernel.
- Cold start: hydration of the workspace from git or object storage on every (re)assignment, plus wake-up.
- Cost: N times A's floor unless replicas sleep; sleeping needs total silence for 5–10 minutes.
- Complexity: high, and Railway works against it: **no sticky sessions and random balancing**, so a session cannot be
  pinned to a replica through Railway's edge. The pool has to be N separately named services behind a router Bird
  writes, each without a shared volume (no replicas with volumes). Bird would be rebuilding a scheduler.
- Limits hit: router, placement, draining on deploy, hydration time for large `node_modules`.
- Previews / long tasks / background: as A, with the extra failure mode of a session moving replicas mid-task.
- Verdict: the worst ratio. It adds the complexity of a fleet without adding a real isolation boundary.

### C. One Railway service (or environment) per user project, created on demand through the API

- Isolation: container per project (VM-level isolation not documented for services); private networks isolate per
  project and environment, so each user project would need its **own environment or project** to be cut off from the
  others on the private network. No platform egress control.
- Cold start: creating a service means an image pull or a build and a deployment, then a healthcheck. Expect tens of
  seconds at best with a prebuilt image (not measured, no figure in the docs). Sleeping services wake on first request.
- Cost: about $3 per always-on project per month, near zero asleep; a public domain per project comes for free.
- Complexity: high. Lifecycle through GraphQL (create service, variables, domain, deploy, poll, delete), garbage
  collection, and a Railway token powerful enough to create and delete services sitting in Bird's backend.
- Limits hit: API rate limit (1,000 requests/hour on Hobby: roughly 100–200 project wake-ups an hour at 5–10 calls
  each), 50 services per project on Hobby, per-plan volume count, canvas clutter, deploy queue.
- Previews: the best of the three: a real `*.up.railway.app` domain or a wildcard custom domain per project.
- Long tasks and background jobs: natural, the service is a long-lived process; no 300 s limit there.
- Verdict: right shape for **publishing** a finished site (a long-lived thing with a URL), wrong shape for the
  agent's scratch work (slow to create, rate-limited, weak boundary).

### C-bis (recommended). One Railway **Sandbox** per active project session

Same intent as C, with the product Railway built for it.

- Isolation: one virtual machine per project session (docs: "fully isolated virtual machine"). Inside it, Bird's
  runner keeps its in-guest rules (unprivileged user, empty network namespace, registry gateway, quotas) because the
  platform does not restrict egress. Tenants no longer share a kernel; a break-out of the in-guest rules only reaches
  that same tenant's VM, which holds no secret.
- Cold start: create from a template or checkpoint of Bird's toolchain image, then hydrate the project from the git
  store. Boot time is not stated in the docs: to be measured before any promise in the interface.
- Cost: section 4: about 3 cents per session, about $30 per 1,000 sessions; pay only while alive.
- Complexity: medium. A small "environment broker" (create, find, heartbeat, destroy, list) and an adapter behind
  the runner's existing routes (`/v1/exec`, `/v1/files`, `/v1/bg`), which is what `docs/RUNNER.md` § 4 planned.
- Limits hit: 50 (Hobby) or 100 (Pro) live sandboxes **per environment** (shard over several environments if needed,
  the cap is per environment); idle timeout at most 120 minutes unless disabled; no pause, so every turn must leave
  the project committed in the git store; session token to renew every 5 minutes; default region US West unless the
  preferred region hosts sandboxes (matters for a French product and its privacy promise); own image must come from
  an external registry.
- Previews: `domains` gives an HTTPS URL per port, but only in `PRIVATE` mode, which puts the sandbox on the
  environment's private network. So preview sandboxes must live in a **dedicated environment that contains nothing
  else** (never next to `bird-runner` or a database). And a `*.up.railway.app` URL is a third party for Bird's strict
  CSP: either keep previews as today (built files shown in Bird's sandboxed viewer, screenshots from the runner's
  browser), or put one small gateway service with a wildcard domain owned by Bird (`*.preview.<bird domain>`) in that
  environment, which checks a signed, expiring link and proxies to the sandbox over the private network.
  Whether sandbox domains can require authentication was not found: assume public to anyone holding the URL.
- Long tasks: exec commands outlive the client and can be reattached by session name; idle teardown waits for running
  exec commands, detached ones included. A 40-minute build is fine. This removes the 900 s ceiling of `/v1/bg`.
- Background jobs: named detached sessions (dev server, watcher, test run): exactly the "Background tasks" list of the
  owner's screenshot (name, elapsed time, stop).

### Side by side

| | A shared runner | B replica pool | C service per project | C-bis sandbox per session |
|---|---|---|---|---|
| Boundary between tenants | namespaces, one kernel | namespaces, fewer per kernel | container | virtual machine |
| Platform egress control | none (in-container netns) | none | none | none (in-guest netns) |
| Cold start | none / wake-up | hydrate + wake-up | deploy | boot + hydrate (to measure) |
| Cost floor | about $30/month flat | N × A | about $3/project/month awake | zero when nobody works |
| New code to write | none | router, scheduler | lifecycle + GC | broker + adapter |
| Live preview URL | no | no | yes | yes (dedicated environment) |
| Task longer than 15 min | no (900 s) | no | yes | yes |
| Hard ceiling | one container's RAM/CPU | Bird's router | API rate, 50 services/project | 50/100 per environment |

## 6. Recommendation

1. **Keep A as the default environment** for chat-level work (a calculation, a file conversion, a quick script): no
   cold start, flat cost, already hardened and tested. Do not put it to sleep while background tasks keep their
   output in memory.
2. **Add C-bis for projects**: when a conversation is attached to a code project or a document project and the
   35B work loop runs, give it a dedicated sandbox, created at the first command, destroyed after 30 idle minutes,
   rebuilt from the git store. Git stays the source of truth (it already is, with history and versions); a checkpoint
   per project is an optional cache for installed dependencies, with least-recently-used cleanup under the cap.
3. **Skip B.** Skip C for scratch work; keep C in mind only for "publish this site" (a lasting URL), and prefer a
   static publish path where the output is static.
4. **Move the loop off the 300 s limit separately.** The sandbox fixes long *commands*, not the long *agent loop*,
   which still runs in a Vercel function. Two honest options: the loop saves its state each step and the browser
   re-invokes it (works today, no new infrastructure), or the loop moves to an always-on Railway service reached
   under a Bird-owned domain (Railway allows 15-minute streamed requests and unlimited WebSockets). The first is the
   smaller change and fits what the other agents are rebuilding; decide there.

Secrets and network policy, whichever environment:

- No secret ever enters an environment that runs model-written code: no Railway token, no GitHub token, no Supabase
  key, no `BIRD_DATA_KEY`. Git push and pull-request creation stay in Bird's backend, which pulls the changed files
  out of the environment and commits them itself (today's flow).
- The Railway API token that can create sandboxes must not sit in the Vercel app next to user traffic if avoidable:
  hold it in the broker service on Railway, scoped as narrowly as Railway allows (project token if it can create
  sandboxes: not verified), and let Vercel talk to the broker with the existing runner token pattern.
- Network off by default inside every environment; registries only through the gateway with its byte caps; any wider
  opening is a per-project decision shown in the panel ("Réseau : coupé / registres / ouvert").
- Preview sandboxes live in an environment with no other service; non-preview sandboxes stay `ISOLATED`.

## 7. What this gives the "Environment" panel the owner wants to reproduce

Each line of the screenshot has a real backing value, never model text:

| Panel line | Source of truth |
|---|---|
| Environment (name, gear) | the environment kind and its state from the broker: shared computer / dedicated computer for this project / Bird local / secure mode; network state; time left before it is put away |
| Repository and branch | the git-backed project (`codegit_*`): project name, connected repo if any, working branch |
| Context | what the harness actually put in the prompt this turn (files, attachments, instructions) |
| Connectors | the tools enabled for the conversation (existing "Outils disponibles" list) |
| Outputs | files the runner returned (`bird_out/runner/`, `made.py`) |
| Changes | git diff against the last published version: +/− counts, versions, "publish" or "open a pull request" |
| Background tasks | `/v1/bg` list today; named sandbox sessions tomorrow: name, elapsed time, stop |

Wording must stay within the project rules: "ordinateur distant isolé", never the host's name, machine size or
location in user-facing text.

## 8. Risks to settle before building C-bis

- Region: if sandboxes cannot run in an EU region for this workspace, user project files would be processed in US
  West. That is a privacy statement to check and to disclose, or a reason to wait.
- Boot time and hydration time: unmeasured. A dedicated environment that takes 20 seconds to appear needs a clear
  "preparing the environment" state in the panel; A can serve the first commands meanwhile.
- Plan: caps and sizes depend on the workspace plan (not checked). Hobby gives 50 live sandboxes per environment and
  1,000 API requests an hour, enough for a first release.
- The Sandboxes product looks recent (CLI 5.75.0 mentioned for a flag, GraphQL exec already deprecated for the HTTP
  API): pin behaviour with tests against the real service, keep A as the fallback behind the same two routes.

## 9. Not verified (say so wherever these are reused)

- Any full page: `fetch-docs` failed for all URLs; `docs.railway.com` is blocked for this session. To finish the
  job, allow `docs.railway.com` in the session's network settings or read these pages by hand:
  /sandboxes, /sandboxes/http-api, /cli/sandbox, /pricing/plans, /volumes/reference, /deployments/serverless,
  /enterprise/security, /integrations/api.
- Sandbox default and maximum size per plan (table not returned). Cloud-agents page mentions "32 vCPU and 32 GB" for
  Pro workspaces on older limits; the sandbox table itself was not seen.
- Per-service vCPU/RAM limits per plan, volume size for Hobby and Pro, number of volumes per project, replica caps
  per plan, Pro subscription price, service count per project on Pro.
- Sandbox: boot time; disk size; the virtualisation technology behind "fully isolated virtual machine"; limits on
  public domains (count, whether they can be protected, custom domains); which regions host sandboxes (any EU one?);
  whether checkpoints and templates are billed as storage; file transfer over the HTTP API (only the SDK's
  `files` API was seen); the HTTP API's own limits (body size, output size) and exact endpoints beyond
  `POST /api/v1/shell-sessions`; which token types the HTTP API accepts (section title seen, content not);
  whether sandbox calls count toward the 100/1,000/10,000 requests-per-hour limit; whether two `PRIVATE` sandboxes
  in one environment can reach each other (assumed yes).
- Services: the isolation technology (section "Isolation of environments and builds" had no text in results);
  cold boot time of a slept service; whether the ephemeral disk survives sleep; build time and build limits;
  whether a platform-level outbound allowlist exists outside Enterprise (none found).
- Forks: no documentation page surfaced; everything in section 2 comes from the MCP tool descriptions.
- Whether the deployed `bird-runner` reports `network: isolated` on Railway today (stated as expected in
  `docs/RUNNER.md`; `/healthz` was not called, outbound hosts are restricted in this session).
- All costs in section 4 use my usage assumptions; only the rates and the 1.5-cent example are Railway's.
