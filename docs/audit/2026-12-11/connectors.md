# Bird connectors audit — 2026-12-11 (read-only; branch claude/practical-planck-npk5ip @ 5410cf7)

Method: read docs + code, ran `tests/test_connectors_chat.py test_studio_connectors.py test_studio_mcp_safety.py test_mcp_github.py`
(100 passed, 7.9 s), started `scripts/serve.py --demo --port 9571`, drove it with Playwright at 1280x800 and 360x740, looked
at every screenshot. Shots: `<scratch>/real/connectors-shots/` (desk-*/m360-*).
Not verified by me: any real third-party OAuth round trip (the sandbox has no accounts; the demo's "Connecter" on Context7
answered "Serveur introuvable" because DNS pinning cannot work behind this sandbox's proxy — environment, not product).
Provider facts in §3 come from the repo's own observations (docs/STUDIO.md §9-10, dated 09/12/2026) and from my memory;
everything from memory is marked "to verify". No URL below is invented: those listed were observed by the repo.

## 1. What exists today

Two generations of work, the second shipped yesterday (10/12/2026, docs/MCP.md).

### 1.1 What can be connected, and how
- **Any remote MCP server over Streamable HTTP** (JSON or SSE answers), https/443 only. Client written in-house, no SDK:
  `birds/web/studio/mcp.py` (`McpClient` l.258, protocol `2025-06-18` l.34, `Mcp-Session-Id`/`MCP-Protocol-Version` l.305-312).
  **No stdio, no legacy HTTP+SSE transport** (docs/STUDIO.md:369-371), no `resources`/`prompts`/`sampling`, images from tools
  dropped (docs/STUDIO.md:372; mcp.py:593).
- **Three auth paths**, decided at connect time by probing (`birds/web/studio/chat_connectors.py:483-553`):
  open server -> connected at once; 401 + RFC 9728 metadata -> **OAuth 2.1** (`birds/web/studio/oauth.py`: `discover` l.188,
  RFC 8414 with same issuer + S256 mandatory l.240, **dynamic client registration only** `register` l.266-288, PKCE l.293,
  `resource` RFC 8707 l.302, `exchange` l.323, `refresh` with rotation l.334); otherwise **pasted bearer token / custom
  header** typed in a password field (chat_connectors.py:535-553).
- **Curated catalogue** `birds/web/studio/connectors.json` (9 entries, validated by `connectors.py`): Context7, Cloudflare
  Docs, DeepWiki, Hugging Face (open), GitHub (PAT), Notion, Linear, Sentry, Stripe (OAuth, status `soon`). Plus live search
  of the **official MCP registry** (`birds/harness/tools/connectors.py:28`, `search_registry` l.198: active, remote,
  streamable-http, https only) and any pasted https address (`from_address` l.225).
- **GitHub special case**: `birds/harness/mcp_github.py` (GitHub's MCP server `api.githubcopilot.com/mcp/`, preferred read
  tools l.23, dedicated result `view` l.68, error `explain` l.169) and `birds/web/codegit_github.py` (publish a code project
  through that server with the person's token, secret/executable scan before push l.46). Optional GitHub OAuth app:
  `BIRD_GITHUB_CLIENT_ID/SECRET` (`birds/web/codegit_web.py:948-960, 1198-1203`, readable from env or the console vault).
- **Nothing for Google, Microsoft 365, Slack, Canva, Jira.** "connecte-moi à Google Drive" answers "Je n'ai trouvé aucun
  connecteur MCP de ce nom… Donnez-moi son adresse https" (shot desk-4-chat-google-drive.png). ROADMAP item 25 (mail and
  calendar connectors, docs/ROADMAP.md:137) and the 389-line design `docs/research/connectors-design-2026-11.md` are not built.

### 1.2 Token storage and sealing
- AES-256-GCM, `birds/web/studio/seal.py` (prefix `bsk1.`, AAD = owner + exact server URL l.59, key = `BIRD_STUDIO_KEY` or
  derived from the signing secret l.34-52 — with an ephemeral signing secret a restart loses every sealed token).
- Signed in: table `studio.chat_connectors`, RLS without policy, `public.bird_connectors(op, owner, args)` for service_role
  only, 20 connectors max (`deploy/supabase/migrations/0019_chat_connectors.sql`; `chat_store.py:22-26`). **Never applied
  in production** (docs/MCP.md §5). OAuth refresh = compare-and-replace `swap_secret` (chat_connectors.py:689-699).
- Not signed in: the browser keeps record + sealed value in `localStorage["bird.connectors"]` and sends them each turn;
  a refreshed pair comes back in the `connectors` SSE event (`ConnectorRun.event` l.198). Not migrated on sign-in (MCP.md §6).
- Operator secrets (OAuth app ids): console vault `birds/web/vault.py` (closed `CATALOG`, `BIRD_DATA_KEY`, table `bird.vault`,
  migration 0018) — already the right place for Google/Microsoft/Slack client secrets.
- OAuth state: signed token + sealed PKCE verifier in an `HttpOnly; SameSite=Lax` cookie (chat_connectors.py:556-577), `iss`
  check l.607, owner unchanged l.614. Weakness: one-use `state` is a **per-process dict** (`used`, l.579) — not shared across
  serverless instances; DCR client ids cached per process for a day (oauth.py:268-271), re-registered on every cold start.
- No revocation call on removal (MCP.md §6; `revocation_endpoint` is read at oauth.py:254 but unused), no scope step-up
  on `403 insufficient_scope`, no Client ID Metadata Document, no pre-registered client path (all designed in STUDIO.md §10
  step 2 a/c, not built: `register` raises `oauth_register` when there is no `registration_endpoint`, oauth.py:273).

### 1.3 How tools reach the model
- Catalogue entry `connect_mcp` (`birds/harness/catalog.py:423-430`, schema `birds/opendata_schemas.py:389`), tool
  `birds/harness/tools/connectors.py:274` returns a **card, never a connection**; rules are hints/veto only
  (`connector_intents.py`, `opendata_route.py:121, 425`); training mix `connectors_mix` and bench families exist
  (MCP.md §2, §5: trigger bench 38565/38565).
- Per turn (`chat_connectors.attach` l.310): every connector listed in parallel under 5 s (`LIST_DEADLINE_S` l.47, 10-min
  cache mcp.py:606), tools named `<connector>_<tool>`, schema trimmed (description 240 chars, mcp.py:43). **At most 6 tools
  per turn** (`MAX_TURN_TOOLS` l.46): all if they fit, else **the model picks** from a name+one-line index in one structured
  call with an enum (`pick` l.271-307, 3 s budget), lexical `hint` l.256 only as fallback. A tool awaiting confirmation is
  always kept (`must`). Wired at `birds/web/backends.py:4111-4125, 4205-4210`, `birds/web/server.py:2086-2087`.
- This is **pre-turn selection, not deferred tool search**: the choice is made once from the user's words; the model cannot
  ask for another tool mid-turn. Studio agents: fixed list, 8 tools max (`extras.MAX_EXTRA_TOOLS` l.32, `spec.py:29-31`).
  A Studio agent and chat connectors are mutually exclusive in a turn (server.py:2085).
- The model was **not trained on MCP tool calls** (STUDIO.md:366-368).

### 1.4 Confirmation (read vs write)
- Binary, from the server's own `readOnlyHint` (mcp.py:528): read-only -> runs; anything else -> signed pause
  (`extras.needs_confirm` l.159, `guard.PAUSE` in `extras.call` l.208-222), card "Bird demande votre accord" with the exact
  arguments (docs/screenshots/connectors-2026-12-10/chat-connectors-7-confirm-*.png). After one suspicious result every extra
  tool asks, reads included (`run.flagged`). Cap `max_side_effects*2` = 10 calls a turn.
- **No per-tool permission setting** (always allow / ask / never), no "allow for this conversation", no per-connector or
  per-conversation on/off. `destructiveHint` is parsed (mcp.py:529) but treated like any write.

### 1.5 Result rendering
- Every call is a step card `birds/web/static/mcp-step.js` (`mcpCard` l.103): server, tool, arguments sent, answer as
  kv/table/list/text built from the tool result by `extras.result_view` (l.106-134), "read-only" badge, "external service"
  line. GitHub alone has a typed view with links (`mcp_github.view`). Light/dark and 360/1280 shots exist (32 PNGs in
  docs/screenshots/connectors-2026-12-10/).
- Honest verdict against the "gold quality" rule: it is a **designed generic card**, not raw text, and it names its source —
  but there is **no card per kind of object** (file, mail, event, message, page, issue), no logo, no "open in <service>" link
  outside GitHub, no preview/diff card for writes. A Drive search would render as an anonymous table.

### 1.6 Egress and injection
- Server-side only; browser contacts no third party (asserted in tests/e2e/connectors_chat.spec.js:116, 219). `mcp.Policy`
  (mcp.py:143-150): https, 443, public addresses, DNS pinned, no redirects (`follow_redirects=False` l.276), bounded answers
  (1 MB l.37). Registry host allow-listed in `tools/opendata/http.py:75`. Results defanged, redacted, scanned, wrapped in a
  named envelope with fake end-markers removed (`extras.wrap` l.148; ENVELOPE l.137). Hostile-server tests:
  tests/test_studio_mcp_safety.py (13 tests).

### 1.7 What the UI shows (seen in the screenshots)
- Chat: no "+" entry and no connectors page. "+ Outils" lists quick actions (/pres, /site, /brief, …) and search options
  only (desk-1-tools-menu.png). Connectors are reached **by typing a sentence** ("ajoute le connecteur Notion") -> card with
  monogram, publisher, host, access, tools, "what leaves Bird", source, black "Connecter" (desk-2, m360-2: clean, readable
  at 360 px, button full-width).
- Réglages › Modèle › "Connecteurs": a list with "Retirer" only; empty state is a sentence telling the person to type in
  the chat. **Bug seen: the literal word "false" is printed under the empty state** (desk-6-settings-connectors.png;
  `birds/web/static/connectors.js:343-345`: `rows.length > 0 && h(...)` is passed to `replaceChildren`, which stringifies
  `false`).
- The only directory is **Bird AI Studio › Serveurs MCP › Bibliothèque** (profile menu -> Studio -> tab -> switch): search
  field, category chips, 3-column cards with monogram, "par <publisher>", one-line description, "sans compte"/"lecture
  seule" badges, "Vérifié le 9 décembre 2026", "Connecter" (desk-8-studio-library.png; one column at 360 px). It connects
  servers **to Studio agents, not to the chat**.
- **Inconsistency seen**: the Studio sheet for Notion says "Bird ne la propose pas encore : ce connecteur arrive bientôt"
  (desk-9-studio-sheet.png) while the chat card for the same Notion offers "Connecter" through OAuth (desk-2). Studio servers
  still refuse OAuth (`spec.AUTH_KINDS = ("none","bearer","header")`, spec.py:33).

## 2. Compared with Claude's directory (owner's screenshot)

| Claude directory | Bird today |
|---|---|
| A directory one click from the chat, grid of verified connectors | Grid exists but 3 levels deep in Studio, for agents; chat has none |
| Real logos | 1-3 letter monograms (CSP forbids remote icons; no local SVG set) |
| One-line description + publisher | Yes, both (catalogue fields) |
| "Most used" row: Drive, Calendar, Microsoft 365, Sheets, Canva, Slack | None of the six exists; catalogue is 9 developer-leaning entries, 4 of them "bientôt" |
| Search | Yes in Studio library; in chat, by sentence (catalogue + official registry) |
| Connect button -> OAuth consent | Yes for DCR-capable MCP servers (untested against real services); no Google/Microsoft/Slack |
| Per-tool permissions (always allow / needs approval / blocked) | Absent: read runs, write asks every time |
| Enable/disable per chat | Absent: every connected connector is offered every turn |
| Manage/disconnect | Remove only; no "connected as x@y", no reconnect button, no test, no revoke at the provider |

What Bird does better and should keep: nothing connects without a click on a signed card; "what leaves Bird" is stated;
verification date and registry name shown; tool results always treated as data; the registry search finds servers Claude's
curated list would not.

## 3. Gap analysis per service

Rule of thumb: an MCP server whose authorization server supports **dynamic client registration** needs nothing from the
owner (Bird's `oauth.register` works as is). A provider whose OAuth has **no DCR** (Google, Microsoft, Slack, GitHub) needs a
client the OWNER registers, whatever the transport — that is the blocker.

| Service | (a) Official remote MCP with OAuth | (b) REST Bird would wrap | Owner must create |
|---|---|---|---|
| Notion | Yes: `https://mcp.notion.com/mcp`, 401 + metadata, DCR, PKCE S256, public client (observed, STUDIO.md:456, 535) | not needed | nothing; one real test account |
| Linear | Yes: `https://mcp.linear.app/mcp`, same shape, scopes read/write (observed, STUDIO.md:457, 536) | not needed | nothing; test account |
| Jira / Confluence | Atlassian publishes a hosted remote MCP server with OAuth — URL, transport (it started as legacy SSE, which Bird's client lacks) and DCR: **to verify** | Jira Cloud REST v3 + OAuth 2.0 (3LO) | if REST: an Atlassian developer-console OAuth app |
| GitHub | Yes: `https://api.githubcopilot.com/mcp/`; AS is `github.com/login/oauth` (observed STUDIO.md:538), which has no DCR | not needed | a GitHub OAuth App or GitHub App (`BIRD_GITHUB_CLIENT_ID/SECRET` already read by codegit_web.py:1198); until then PAT only |
| Canva | Canva publishes a hosted MCP server with OAuth; URL, DCR openness and whether clients must be allow-listed: **to verify** | Canva Connect REST API (designs, autofill, export) | if REST or allow-list: a Canva developer integration (+ review for public use) |
| Slack | Slack announced an official MCP server; I believe it requires a registered Slack app (no DCR) and directory/admin approval: **to verify** | Slack Web API with user token (`search:read`, `channels:history`, `chat:write`); non-Marketplace apps are throttled to 1 req/min on history (design doc §6, Slack changelog May 2025) | a Slack app (client id/secret), then Marketplace review to lift the throttle and install in other workspaces |
| Google Drive / Docs / Sheets / Slides | An official Google-hosted Workspace MCP server usable by a third-party chat product: **to verify — assume no** | Drive v3, Docs v1, Sheets v4, Slides v1 | Google Cloud project, OAuth consent screen (external, production), brand + domain verification, OAuth web client; `drive.file` is non-sensitive but only sees files picked/created by the app; `drive.readonly` is **restricted** -> annual CASA security assessment; unverified apps capped at 100 users |
| Google Calendar | same: to verify — assume no | Calendar v3 | same project; `calendar.events.readonly`/`calendar.events` are sensitive -> Google verification, no CASA (to confirm in the console) |
| Gmail | same: to verify — assume no | Gmail v1 | same project; `gmail.readonly`, `gmail.compose`, `gmail.modify` are **restricted** -> CASA assessment (cost, weeks) |
| Microsoft 365 (Outlook mail, calendar, OneDrive/SharePoint) | Microsoft ships MCP servers tied to Copilot/tenant admin programmes; one a third-party consumer chat can connect to with user OAuth: **to verify — assume no** | Microsoft Graph v1.0 | Microsoft Entra **multi-tenant app registration** (redirect URI, delegated scopes `offline_access User.Read Mail.Read Calendars.Read Files.Read`, later `Mail.ReadWrite`, `Calendars.ReadWrite`, `Sites.Selected`), **publisher verification** (Partner Center / MPN id) or users see "unverified"; many tenants need admin consent -> an admin-consent link and a short guide |

Notes:
- The owner already runs Google and Microsoft sign-in through Supabase (docs/SSO.md). Those are Supabase's provider
  settings with `email` scope only; the connector clients need their own redirect URI (`/api/connectors/oauth/callback`),
  API scopes and consent-screen verification. Same Google Cloud project / Entra tenant can host them.
- For (b) services the right shape is **first-party connectors hosted by Bird**: a provider adapter that exposes a small,
  fixed, Bird-written tool set (e.g. `drive_search`, `drive_read`, `calendar_list`, `calendar_create`, `mail_search`,
  `mail_read`, `mail_draft`) through the same `ExtraTool` interface, the same vault, the same confirmation. Fixed schemas
  can enter the catalogue and the training mix (project rule: catalogue entry + training examples + eval cases), which an
  arbitrary third-party MCP tool list never can.
- Google Picker (needed to make `drive.file` useful) loads `apis.google.com` script + iframe: breaks the strict CSP
  (design doc §0.3). Alternatives: server-side search with `drive.readonly` (restricted) or "create/upload only" with
  `drive.file`. This is a product decision for the owner.

### Generic machinery: have / missing
| Piece | State |
|---|---|
| MCP client, Streamable HTTP, egress guard | Have (`mcp.py`). Missing: legacy HTTP+SSE, `resources`, image results |
| OAuth 2.1 + PKCE + DCR + RFC 9728/8414/8707/9207 | Have (`oauth.py`), tested only against `tests/fixtures/fake_oauth_mcp.py` |
| Pre-registered clients (client id + secret, confidential), Client ID Metadata Document | **Missing** — blocks Google, Microsoft, Slack, GitHub OAuth |
| Per-user token vault, sealed, refresh with rotation | Have (`seal.py`, `chat_store.py`, migration 0019 unapplied). Missing: shared one-use state store, revocation, scope step-up, "connected as" identity, browser->account migration |
| Tool catalogue sync | Have per turn with a 10-min cache; tool list stored at connect (`rec["tools"]`). Missing: change detection ("this connector gained 3 write tools") |
| Deferred tool loading | **Partial**: pre-turn pick of 6 by the model. Missing: a `find_tools` step callable mid-turn and a per-turn token budget instead of a fixed count |
| Permission tiers | **Missing**: only read-runs / write-asks |
| Result cards | Generic card + GitHub view. **Missing** typed cards (file, mail, event, message, page, issue, design) |
| Directory UI in the chat | **Missing** (exists only inside Studio, for agents) |
| Local mode / secure mode | Not wired (MCP.md §6): local must go through Bird's relay; secure mode must never offer connectors |

## 4. Implementation plan (ordered work packages)

Each package: what it reuses, acceptance test, and what needs the owner. "NC" = buildable and testable with **no
third-party credentials**. Every prompt/routing change is measured before/after on `scripts/trigger_bench.py`.

**WP0 — Fix and align what shipped (NC, 0.5-1 day)**
- `static/connectors.js:343-345`: stop passing `false` to `replaceChildren` (filter falsy children).
- One truth for OAuth connectors: Studio library says "bientôt" while the chat connects them. Either add `oauth` to
  `spec.AUTH_KINDS` + `runner.attach` (reuse `chat_connectors._headers_for`) or mark them "disponible dans le chat".
- Accept: JS unit test on the empty panel (no text node "false"); e2e `connectors_chat.spec.js` asserts the settings panel
  text; Studio sheet and chat card agree for the same catalogue id.

**WP1 — Connectors directory in the chat (NC, 3-4 days)**
- A "Connecteurs" page reachable from "+ Outils" ("Connecteurs…" row at the foot, next to the search block), from the
  profile menu and from Réglages (button "Parcourir"). Reuse `studio-connectors.js`/`.css` grid, search and sheet, and
  `GET /api/studio/connectors`; "Connecter" issues the same signed `card_token` (`chat_connectors.card_token` l.401) and
  posts to `/api/connectors/connect`. Sections: "Les plus utilisés" (catalogue field `featured`, curated — no usage
  telemetry invented), categories, "Mes connecteurs" on top with state (connected as, expired -> "Reconnecter").
- Local SVG logos, one per catalogue entry (`static/connectors/logos/<id>.svg`, drawn or from the vendor's brand kit, licence
  noted in `docs/THIRD_PARTY.md`; monogram stays the fallback). CSP unchanged.
- Catalogue schema v2 in `connectors.py`: `featured`, `logo`, `kind: "mcp" | "bird"` (first-party), `scopes` in plain
  French/English, `status: "available" | "soon" | "needs_operator"` (shown only when the operator configured the client).
- Accept: e2e at 360/1280, light/dark, FR/EN: open directory from "+ Outils" in two clicks, search "notion", connect the
  fixture "Carnet", see it under "Mes connecteurs"; no third-party request; no horizontal scroll; screenshots looked at.

**WP2 — Permission model (NC, 3-4 days)**
- Per tool: `ask` (default for writes), `always` (default for declared read-only), `never`; per connector: on/off; per
  conversation: on/off chip in the composer when at least one connector is connected. Destructive tools
  (`destructiveHint`, mcp.py:529) can never be set to `always`. Stored in the connector record (`rec["perms"]`, migration
  0020 adds a jsonb column; browser storage mirrors it).
- Enforce in `extras.needs_confirm` (l.159) through a policy object carried by `ExtraTool.info`; `never` tools are not
  listed to the model at all (`attach` l.352). The "tainted" rule still overrides `always`.
- Confirmation card gains "Toujours autoriser cet outil" (reads and non-destructive writes only), revocable in the
  directory sheet.
- Accept: pytest with `tests/fixtures/fake_mcp.py`: `always` write runs without pause, `never` tool absent from the tool
  block and from `pick`'s enum, tainted run asks even for `always`, destructive cannot be `always` (422). e2e: toggle in the
  sheet, effect on the next turn.

**WP3 — Deferred tool loading (NC, 3-5 days)**
- Replace the fixed 6 with a token budget (measure with the tokenizer as STUDIO.md §3 did) and add one built-in extra tool
  `find_connector_tools(query)` offered whenever more tools exist than were loaded: it returns names + one line, and the
  harness adds the chosen tools to the next generation of the same run (hook into the loop where `agent.extras` is read;
  `chat_connectors.pick` l.271 becomes its engine).
- Accept: a fixture with 3 servers x 40 tools: prompt stays under the budget (assert token count), a two-step request
  ("find the note then create a task") succeeds with the scripted client; measured before/after: tool-block tokens, pick
  latency, and a new eval family in `scripts/router_data.py`. Trigger bench unchanged.

**WP4 — Typed result cards (NC, 4-6 days)**
- A small, closed set of views produced by the harness from tool results, never from model text: `file`, `mail`,
  `event`, `message`, `page`, `issue`, `design` (+ existing kv/table/list/text). Generalise `mcp_github.view` into a
  registry `birds/harness/connector_views.py` keyed by connector id/host + tool name; first-party connectors (WP6+) return
  the view directly. Each card: logo, title, 2-3 facts, "Ouvrir dans <service>" link restricted to the connector's own
  hosts (as `mcp_github._LINK`), footer "Source : <service> · lu à HH:MM · n éléments".
- Write previews: a `draft` view (mail, event, page) shown on the confirmation card, built from the arguments.
- Continuity rule: a turn that changes an item re-shows the updated card and 2-3 follow-up chips (`nextsteps.py`).
- Accept: JS unit tests per view, e2e screenshots 360/1280 light/dark, links to foreign hosts dropped (test), Notion/Linear
  fixture payloads (recorded shapes, sanitised) render as `page`/`issue`.

**WP5 — OAuth hardening + operator clients (NC to build; owner to switch on) (3-4 days)**
- `oauth.py`: (1) pre-registered clients: `register()` first looks up `vault.setting("BIRD_OAUTH_CLIENT_<PROVIDER>_ID/_SECRET")`
  by issuer (add `Spec`s to `vault.CATALOG`), confidential-client token exchange; (2) Client ID Metadata Document served
  at `/oauth/client.json` when the AS advertises support; (3) revocation on remove (`revocation_endpoint` already parsed
  l.254); (4) scope step-up on `insufficient_scope`; (5) one-use state + DCR client ids in Supabase instead of process
  memory (chat_connectors.py:579, oauth.py:268); (6) migrate browser-kept connectors on sign-in.
- Accept: extend `tests/fixtures/fake_oauth_mcp.py` with a no-DCR mode, a confidential-client mode, a revocation endpoint
  and a 403 step-up; replayed state refused across two app instances sharing a store.
- **Owner**: apply migration 0019 (+0020) in production; set `BIRD_PUBLIC_URL`, `BIRD_STUDIO_KEY`, `BIRD_DATA_KEY`.

**WP6 — Real MCP connectors that need no operator client: Notion, Linear, Sentry (owner gives test accounts) (2-3 days)**
- Flip `soon` -> `available` one by one after a real round trip noted in docs/MCP.md (connect, list, one read, one confirmed
  write, refresh after expiry, remove). Add typed views (WP4) and eval cases.
- **Owner**: a throwaway Notion workspace, Linear workspace, Sentry org (or 15 minutes of the owner clicking "Autoriser"
  on staging). Atlassian and Canva: verify URL/transport/DCR first; add legacy SSE transport to `McpClient` only if needed.

**WP7 — First-party connector framework + Microsoft 365 read (framework NC; live needs Entra app) (8-10 days)**
- `birds/web/connectors/` : `provider.py` (authorization-code + PKCE with a confidential client from the vault, token bundle
  sealed with `oauth.seal_bundle`, refresh, identity "connecté en tant que"), `m365.py` (Graph calls through a dedicated
  authenticated fetch: fixed host list `graph.microsoft.com`/`login.microsoftonline.com`, no redirects, bounded JSON,
  `$select` minimisation), tools as `ExtraTool`s with Bird-written schemas: `mail_search`, `mail_read`, `calendar_list`,
  `files_search`, `files_read` (text extracted with the existing pdf/docx readers, capped). Catalogue entries + training
  examples (`scripts/build_tools_mix.py`) + router eval cases + bench family, because these schemas are fixed.
- Accept (NC): a fake Graph + fake Entra in `tests/fixtures/` (same pattern as `fake_oauth_mcp.py`): connect, "mes mails
  non lus de Paul" -> `mail` card, "mes réunions de demain" -> `event` card in the browser's time zone, token never in a
  response/log/confirmation token, HTML mail converted to text, injection in a mail body pauses the next write.
- **Owner**: Entra multi-tenant app registration, client secret into the console vault, publisher verification, redirect
  URI on the production domain, a test mailbox. Decide read-only first (recommended) vs drafts.

**WP8 — Google Workspace: Calendar, then Drive/Sheets/Docs/Slides, Gmail last (framework reused; all live work needs the owner) (8-12 days + Google's delays)**
- Same provider framework; `google.py` with `calendar_list/create`, `drive_search/read`, `sheets_read/update`,
  `docs_read`, `slides_read`, `mail_search/read/draft`. Incremental consent: each scope requested when first needed.
- Accept (NC): fake Google OAuth + API fixtures, typed cards, write confirmation with preview; Sheets update re-shows the
  changed range (continuity rule).
- **Owner**: Google Cloud project, consent screen, domain verification, privacy policy + homepage links, demo video for
  verification; decision on Drive scope (`drive.file` without Picker vs `drive.readonly` restricted) ; budget and calendar
  for the **CASA assessment** before Gmail and full Drive leave the 100-user cap.

**WP9 — Slack, GitHub OAuth, Canva, Jira (each 2-4 days once the owner's app exists)**
- Slack: MCP server if verified usable, else Web API adapter (`slack_search`, `slack_read_channel`, `slack_post` confirmed);
  **owner**: Slack app, then Marketplace submission. GitHub: switch the catalogue entry from PAT to OAuth when
  `BIRD_GITHUB_CLIENT_ID/SECRET` are set (flow exists in codegit_web.py:948). Canva / Jira: MCP if DCR works, else
  **owner** registers the integration.

**WP10 — Writes, drafts-first, and the other modes (NC, 3-4 days)**
- Mail and calendar writes create **drafts/events only after the preview card is confirmed**; never `Mail.Send`/`gmail.send`
  at first (design doc §5). Confirmation tokens get a one-use `jti` stored server-side.
- Bird local: connectors through Bird's relay (same routes, the model's tool calls relayed); secure mode: directory hidden,
  `connect_mcp` vetoed, stated in `docs/SECURE_MODE.md`. Audit line per call (metadata only).
- Accept: replayed confirmation refused; secure-mode e2e shows no connector entry and makes no outbound call.

### Blockers only the owner can lift (summary)
1. Production: apply migrations 0019/0020; set `BIRD_PUBLIC_URL`, `BIRD_STUDIO_KEY`, `BIRD_DATA_KEY` (vault).
2. Test accounts for the real OAuth round trips (Notion, Linear, Sentry; later Atlassian, Canva).
3. Microsoft Entra multi-tenant app + publisher verification + secret in the vault.
4. Google Cloud project + consent screen + verification; CASA assessment budget for Gmail / full Drive; Drive scope decision
   (Picker vs CSP).
5. Slack app (+ Marketplace review); GitHub OAuth App; Canva / Atlassian integrations if their MCP servers refuse DCR.
6. Product decisions: read-only first or drafts; which six sit in "Les plus utilisés"; whether a logo set may be shipped
   (trademark guidelines of each vendor).

### Suggested order
WP0 -> WP1 -> WP2 -> WP4 -> WP3 -> WP5 (all NC, about three weeks, ends with a directory, permissions, typed cards and a
hardened OAuth that the fixture servers prove) ; in parallel the owner starts items 3-5 above, which have the longest
lead times ; then WP6 (first real connectors within days), WP7, WP8, WP9, WP10.
