export const meta = {
  name: 'bird-studio-workflows-cadrage-poc',
  description: 'Bird Studio: complex use cases (multi-step workflows over documents), plus Cadrage (project framing + evaluation) and POC (shareable mini version), measured live, checked and reviewed',
  phases: [{ title: 'Design' }, { title: 'Build' }, { title: 'Measure' }, { title: 'Check' }, { title: 'Review' }],
}
const CTX = `Repo /home/user/BirdS (Bird, French AI chat; branch claude/practical-planck-npk5ip). Follow CLAUDE.md: gold quality (light/dark, 360px + desktop, accessible, tests, screenshot looked at), the model decides (structured outputs validated by schema, no case-by-case regex), every prompt/routing change measured before/after on a fixed set with numbers written down, widgets come only from tool results or user data, FR first + EN parity, strict CSP, security (prompt injection from documents, egress guard) and privacy by default, continuity (each turn re-shows the updated element + 2-3 next-step chips, version history). Bird AI Studio today: birds/web/studio/{spec,runner,draft,api,demo,connectors,chat_connectors}.py, birds/web/static/studio*.js/css, docs/STUDIO.md, docs/audit/2026-12-11/studio-AUDIT.md, docs/measures/studio-2026-12-11.md (tonight's work added documentary sources and « Améliorer »). The connector library files (connectors.json, studio-connectors*) are being reworked by another agent: do not edit them. A Studio review agent may still be finishing: re-read files before editing. Live model measures: source /tmp/claude-0/s/774047353808/scratchpad/env.sh (never print secrets); the endpoint scales to zero, first call may take a minute. Never run git write commands; the orchestrator commits. Python .venv/bin/python -I ; pytest -q ; node --test tests/js/*.mjs ; ruff check birds tests scripts ; trigger bench .venv/bin/python -I scripts/trigger_bench.py must stay 38565/38565 ; set -o pipefail when piping.`

phase('Design')
const design = await agent(`${CTX}

The owner (French): « dans le studio Bird je veux que tu l'améliores pour créer des cas d'usage plus complexes avec workflow, documents etc., et que tu proposes aussi une fonction cadrage et POC pour pouvoir évaluer le projet et partager une mini version ».

DESIGN (no product code yet). Read the Studio code and docs above, and how chat turns run tools, documents (birds/canvas, knowledge/sources), sharing (search for existing share links / public pages, e.g. shared conversations or published artifacts) and quotas. Compare with the best agent builders (OpenAI Agent Builder / AgentKit workflows, Dify, n8n AI agents, Copilot Studio, Mistral Le Chat agents, Claude projects/skills) via WebSearch for the ideas only. Then design:
A. Complex use cases = WORKFLOWS: an agent may have ordered steps (étapes) each with: an instruction, inputs (user files, the agent's documentary sources, the previous step's output, a connector tool), an output type (text, table, document Word/PDF, deck, chart, JSON validated by a schema), optional human check (« validation »), optional condition/branch, and a final deliverable. Execution in the chat by the harness (deterministic orchestration, the model does each step with tool calls; results shown as a step-list card with each output reachable and versioned). Authoring: a visual step editor in Studio (simple, list-based with drag/keyboard reorder, not a node canvas) AND creation by describing it in words (the draft model proposes the workflow as schema-validated JSON). 6-8 rich templates of complex cases (e.g. réponse à un appel d'offres from the RFP + our references → compliance matrix + memo; analyse de contrats → risk table + summary note; veille réglementaire → digest; onboarding RH pack; compte rendu de réunion → actions + email; rapport mensuel from a spreadsheet → charts + deck; due diligence fournisseur).
B. CADRAGE: a guided framing flow for a use-case project: need, users, expected value and KPIs, data and documents available (sensitivity), constraints, risks (AI Act risk level, ethics per UNESCO principles, privacy/RGPD), effort, energy/cost estimate per month using Bird's own sobriety figures, go/no-go criteria; output a beautiful « Note de cadrage » document (exportable Word/PDF via the existing document pipeline) and a score/readiness view. The model helps fill it from a free description and asks the missing questions; everything validated by schema.
C. POC: from the cadrage, generate a mini version of the agent/workflow, an EVALUATION set (test cases with expected criteria, auto-graded by the model with a rubric + human thumbs), a results dashboard (pass rate, latency, energy per run), and SHARE: a public read-only link to try the POC with a bounded quota (rate limits, no access to the owner's private sources beyond what was explicitly included, expiry date, revocable), with a clean landing page. Respect privacy and security (no secrets/connectors tokens leaked in shared POCs; documents included only if the owner ticks them).
Specify data model (spec.py extensions with versioning/migration of existing agents), API routes, Supabase tables/migrations if needed (as new numbered migration files, not applied), UI screens, harness integration, eval set for measuring (fixed cases for: workflow drafting from words, workflow execution success, cadrage completeness, POC eval grading agreement), test plan, rollout. Write it to docs/STUDIO_WORKFLOWS.md (FR + EN summary). Return a concise summary and the file plan, split into build chunk 1 (workflows: model, runner, editor, templates) and chunk 2 (cadrage + POC + share).`, { label: 'studio:design', phase: 'Design' })

phase('Build')
const build1 = await agent(`${CTX}

Implement CHUNK 1 (workflows: data model, harness runner, step-list result card, Studio step editor, draft-from-words with schema validation, the templates) exactly per docs/STUDIO_WORKFLOWS.md. Existing agents without steps must keep working unchanged. Add pytest + node tests. Run the targeted tests, studio tests, node, ruff, trigger bench; fix what you broke. Return files changed and real test counts and what is left.

Design summary:
${design}`, { label: 'studio:build-workflows', phase: 'Build' })
const [build2, wfReview] = await parallel([
  () => agent(`${CTX}

Implement CHUNK 2 (Cadrage flow + Note de cadrage document + readiness score, POC generation, evaluation sets with rubric grading, results dashboard, public share link with quota/expiry/revocation and its landing page, migrations as files only) exactly per docs/STUDIO_WORKFLOWS.md, building on chunk 1 (summary below). Security: shared POC pages must never expose the owner's secrets, connector tokens or unticked sources; prompt-injection from documents contained; rate limits. Add pytest + node tests. Run targeted tests, studio tests, node, ruff, trigger bench; fix what you broke. Return files changed, real test counts, what is left.

Chunk 1 summary:
${build1}`, { label: 'studio:build-cadrage-poc', phase: 'Build' }),
  () => agent(`${CTX}

Chunk 1 (workflows) is built: ${build1}
EARLY REVIEW + LIVE CHECK of the WORKFLOWS part only (chunk 2 — cadrage, POC, evaluations, share — is being built by another agent at the same time: leave its files and hunks out). Run 3 workflow templates live with the real model (source /tmp/claude-0/s/774047353808/scratchpad/env.sh if present) end to end, check backward compatibility of existing agents without steps, schema validation, injection through documents/steps, XSS in the step-list card, FR/EN, light/dark, 360/1280 screenshots of the step editor and the run card (LOOK at them). Fix confirmed defects (small, re-read first, tested). PRODUCTION PATCH — the owner wants these lots in production quickly (« essaie de pousser rapidement les chantiers en prod »). Production is origin/claude/hopeful-cray-drzc5i (read-only git: git fetch / git archive are fine, no git writes). Build the production patch for ONLY this part's hunks: write it to /tmp/claude-0/s/774047353808/scratchpad/prod-patches/studio-workflows.patch, verify it with git apply --check on a fresh git archive of origin/claude/hopeful-cray-drzc5i extracted under /tmp/claude-0/s/774047353808/scratchpad/prod-patches/studio-workflows-copy/, run there the touched tests + node suite + ruff + .venv-equivalent trigger bench (/home/user/BirdS/.venv/bin/python scripts/trigger_bench.py, must be 38565/38565) and compare any failure with the unpatched copy. Never include deploy/runner/** or engine/. Name the shared files whose other hunks belong to other lots. Return: verdict « OK pour la production » or « PAS PRÊT » with reasons, the patch path, the real test counts on the patched copy, and any migration / environment variable needed.`, { label: 'studio:review-workflows', phase: 'Build' }),
])

phase('Measure')
const measure = await agent(`${CTX}

MEASURE live with the real model, on the fixed eval set defined in docs/STUDIO_WORKFLOWS.md (create it under evals/studio_workflows/ if missing, plus a script scripts/studio_workflows_eval.py): workflow drafting from a description (valid schema rate, steps sensible per rubric), workflow execution end-to-end on 3 templates with real sample documents (success rate, outputs present, time), cadrage completeness from a free description, POC eval grading agreement with expected labels. Iterate on prompts/schemas where it fails (each change measured before/after), never by hard-coded regex per case. Write docs/measures/studio-workflows-2026-12-11.md with the numbers. Return the numbers before/after and what changed.

Build summaries:
${build1}
---
${build2}`, { label: 'studio:measure', phase: 'Measure' })

phase('Check')
const check = await agent(`${CTX}

Run the app locally and LOOK: Studio step editor (empty, with a template, reorder by keyboard), creating a workflow from words, running a workflow in the chat (step-list card, outputs, versions, next-step chips), the Cadrage flow and the Note de cadrage document, the POC dashboard, the public share landing page; light/dark, 360px and 1280px, FR and EN. Check console errors and CSP violations. Fix defects, reshoot, save to docs/screenshots/studio-workflows-2026-12-11/. Rerun tests. Return defects fixed, screenshot paths, test counts.

Measure summary:
${measure}`, { label: 'studio:check', phase: 'Check' })

phase('Review')
const review = await agent(`${CTX}

Adversarial review of the Studio workflows + cadrage + POC change (git diff of studio files, harness, migrations, tests, docs/STUDIO_WORKFLOWS.md, measures, screenshots). Hunt: backward compatibility of existing agents, schema validation gaps, the share link (auth bypass, quota bypass, leaking owner sources/tokens/secrets, IDOR on POC ids, expiry/revocation), prompt injection through documents/steps, XSS in cards, cost/abuse bounds, accessibility, FR/EN parity, CLAUDE.md rules (no regex routing per case, widgets from tool results only, measured changes). Fix every confirmed problem, rerun tests + trigger bench (real counts). Return verdict OK / NOT OK, problems fixed, remaining risks.

Check summary:
${check}`, { label: 'studio:review', phase: 'Review' })
return { design, build1, build2, wfReview, measure, check, review }