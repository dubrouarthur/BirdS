export const meta = {
  name: 'bird-plugin-library',
  description: 'Grow Bird connector (MCP plugin) library from 9 to hundreds of verified remote MCP servers with real local icons, scalable UI, tests, screenshots, review',
  phases: [{ title: 'Collect' }, { title: 'Icons and UI' }, { title: 'Check' }, { title: 'Review' }],
}
const CTX = `Repo /home/user/BirdS (Bird, French AI chat; branch claude/practical-planck-npk5ip). Follow CLAUDE.md (gold quality: light/dark, 360px + desktop, accessible, source and licence shown, tests, screenshot looked at; FR first with EN parity; strict CSP: the browser contacts NO third party, so icons must be local files served by Bird, never hotlinked; security: catalogue data from registries/web is untrusted — validate, never render as HTML). The connector library today: birds/web/studio/connectors.json (only 9 entries, monograms instead of icons), its validator birds/web/studio/connectors.py, page logic birds/web/static/studio-connectors-data.js, UI studio-connectors.js/.css, i18n studio-connectors-i18n.js, chat-side connectors birds/web/static/connectors*.js and birds/web/studio/chat_connectors.py, docs/MCP.md, tests tests/test_studio*.py, tests/js/studio-connectors.test.mjs, tests/js/connectors.test.mjs. Another agent may be reviewing studio files in parallel: touch only connector-library files. Never run git write commands; the orchestrator commits. Python .venv/bin/python -I ; pytest -q ; node --test tests/js/*.mjs ; ruff check birds tests scripts ; set -o pipefail when piping.`

phase('Collect')
const collect = await agent(`${CTX}

The owner (French): « la bibliothèque de plugins, ça fait plein de fois que je te le dis mais elle est trop petite : Claude en a des centaines en MCP, nous on a rien, et en plus il faut les icônes ». Target: several HUNDRED real, usable remote MCP servers (streamable HTTP or SSE, https), each with an accurate entry.

1. Read the current schema/validator and the 9 entries to know every field (status available/soon, auth kinds none/bearer/header/oauth, sends, registry, docs_url, verified date, tools counts...).
2. Collect candidates from authoritative sources, programmatically, with a script you write in scripts/ (e.g. scripts/connectors_harvest.py, rerunnable): the official MCP registry https://registry.modelcontextprotocol.io/v0/servers (paginate with cursor; keep servers with "remotes" of type streamable-http/sse on https; record registry name, version, remote URL, headers declared, repository, website), plus well-known official vendor remote MCP servers (e.g. Notion, Linear, Atlassian, GitHub, Sentry, Stripe, PayPal, Square, Asana, HubSpot, Intercom, Canva, Figma, Webflow, Wix, Cloudflare (many), Vercel, Supabase, Neon, Netlify, Zapier, Monday, Box, Dropbox?, Airtable?, Hugging Face, Context7, DeepWiki, Exa, Tavily, Apify, Firecrawl, Browserbase, Jam, Plaid, Mercado Pago, Shopify, Make, n8n, GitLab, Grafana, Datadog?, PagerDuty?, Semgrep, Sonar?, Postman, Buildkite?, Railway, Render, Fly, Prisma, MongoDB?, Pinecone?, Weaviate?, ElevenLabs?, data.gouv.fr / French public data servers ...) — only include one after confirming its official endpoint from the vendor's own docs or the registry (WebFetch/WebSearch allowed); never guess URLs.
3. VERIFY each candidate with a real MCP handshake from this machine (POST initialize with protocolVersion, then tools/list if no auth; for oauth/bearer servers an HTTP 401 with WWW-Authenticate or an OAuth protected-resource metadata document counts as "reachable, needs sign-in"). Record: reachable yes/no, auth kind detected, tool count and read-only hints when listable, verified date 2026-12-11. Respect rate limits; timeouts short; run concurrently but politely. Note hosts refused by this session's proxy separately (do not mark them dead: mark them unverified and keep status 'soon' unless the vendor docs are unambiguous).
4. Write entries: our own short FR + EN descriptions (never paste registry text raw; sanitize; ≤ the validator's limits), name, publisher, category (extend categories sensibly: e.g. développement, données publiques, documentation, productivité, gestion de projet, CRM & ventes, marketing, paiements & finance, design, cloud & infra, bases de données, observabilité, sécurité, recherche web, IA, communication, e-commerce, juridique/RH if any, France — FR/EN labels), auth, status, docs_url, registry name, verified fields. Drop duplicates, test/demo/personal servers, anything malicious-looking or with non-https or IP hosts, and servers that need a local install (stdio only).
5. Update connectors.json (keep the 9 existing, now enriched) and the validator if limits (max entries, new categories, new fields like 'icon' and 'website') must change; keep validation strict. Save a harvest report docs/measures/connectors-harvest-2026-12-11.md (counts per source, verified/available/soon, refused hosts, dropped and why).
Return: counts (candidates, verified available, soon, dropped), categories, the script path, and the list of publishers for which an icon is needed (with their website domain).`, { label: 'plugins:collect', phase: 'Collect' })

phase('Icons and UI')
const ui = await agent(`${CTX}

The library now has many entries (collect summary below). Your job: ICONS + a UI that scales to hundreds.
1. Icons: every entry gets a real logo served locally by Bird. Primary source: the simple-icons package (CC0, npm registry reachable: npm pack simple-icons into the scratchpad, extract to its own empty directory, treat as data) — map each publisher to its slug, copy the needed SVGs (only those used) into birds/web/static/connector-icons/ (or one SVG sprite), sanitized (strip scripts/attributes except path/viewBox/title; write a sanitizer + test), with the brand hex colour kept as data for a tinted tile that works in light and dark (ensure contrast; e.g. tinted background + icon in brand colour or white). For publishers not in simple-icons: fetch the vendor's own favicon/logo from its official site ONLY server-side here at build time via a script (scripts/connector_icons.py, rerunnable), convert/keep as small PNG/SVG local file, record source URL; if nothing clean, keep a well-designed monogram fallback. Add a licence/credit line (simple-icons CC0; trademarks belong to their owners) in the library footer and docs/MCP.md. Add an 'icon' field to the schema/validator (local path pattern only).
2. UI for hundreds: search (already), category chips with counts, a "Populaires" / featured row, sort, status filter (disponibles / bientôt), lazy rendering or pagination (« Voir plus »), keyboard accessible, a nice card with icon tile, name, publisher, short description, badges; card detail unchanged in behaviour (connecting is still the pasted-URL flow with the same rules). Same treatment in the chat-side connector picker if it lists the catalogue. Keep the static payload budget test passing (the catalogue should be fetched as JSON from the server, not bundled; icons loaded lazily).
3. Tests: validator tests (icon path, new categories, count), sanitizer tests, node tests for filters/sort/pagination, the static budget test. Run them plus existing studio/connectors tests and ruff; fix what you broke. Return files changed, icon coverage (x/y real logos, fallbacks), test counts.

Collect summary:
${collect}`, { label: 'plugins:icons-ui', phase: 'Icons and UI' })

phase('Check')
const check = await agent(`${CTX}

Run the app locally and LOOK at the new connector library (Studio library and chat connector picker): screenshots at deviceScaleFactor 1, light and dark, 360px and 1280px: the full library, a search, a category, a card detail, the 'voir plus' state, icons rendering (no broken images, readable tiles in dark mode). Check console errors and CSP violations. Fix defects in the connector-library files, reshoot, save the final set in docs/screenshots/connectors-library-2026-12-11/. Rerun the tests. Return defects fixed, screenshot paths, test counts.

UI summary:
${ui}`, { label: 'plugins:check', phase: 'Check' })

phase('Review')
const review = await agent(`${CTX}

Adversarial review of the connector-library change (git diff for connectors.json, validator, harvest/icon scripts, static files, tests, screenshots in docs/screenshots/connectors-library-2026-12-11/). Sample at least 40 entries and re-verify endpoint URL vs vendor docs/registry and the handshake claim; check descriptions are accurate and ours; no raw untrusted text rendered as HTML; SVG sanitizer robust (script, foreignObject, event handlers, external href); icons licence/credit shown; CSP still strict (no third-party fetch from the browser); payload budget OK; accessibility. Fix every confirmed problem directly, rerun tests (real counts). Return verdict OK / NOT OK, problems found and fixed, remaining risks, final counts.

Check summary:
${check}`, { label: 'plugins:review', phase: 'Review' })
return { collect, ui, check, review }