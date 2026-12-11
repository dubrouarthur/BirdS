# Bird Runner

The remote computer Bird's harness sends code to. The service is one file, standard library only: `runner.py`.
v6 adds the page check (`POST /v1/check-page`): `check_page.cjs` and `page_probe.cjs` drive Debian's Chromium with
`playwright-core` (pinned in `package-lock.json`); `web/vendor/three` is Bird's three.js, kept equal to
`birds/web/static/vendor/three` by `scripts/runner_web.py` (`--check` in the tests).
v9 adds the look at a site (`POST /v1/look-site`): `look_site.cjs` draws a page Bird's server fetched, offline and
without the site's scripts, for its screenshots and design facts (`docs/LOOK_AT_SITE.md`). Same image packages.
Design, security model and deployment steps (Railway, Docker): `docs/RUNNER.md`.

```bash
docker build -f deploy/runner/Dockerfile deploy/runner -t bird-runner
docker run --rm -e RUNNER_TOKEN="$(openssl rand -hex 32)" -p 8080:8080 bird-runner
curl -s localhost:8080/healthz
```

Then, in the Bird application: `BIRD_RUNNER_URL` (https) and `BIRD_RUNNER_TOKEN`.
