# Bird Runner

The remote computer Bird's harness sends code to. One file, standard library only: `runner.py`.
Design, security model and deployment steps (Railway, Docker): `docs/RUNNER.md`.

```bash
docker build -f deploy/runner/Dockerfile deploy/runner -t bird-runner
docker run --rm -e RUNNER_TOKEN="$(openssl rand -hex 32)" -p 8080:8080 bird-runner
curl -s localhost:8080/healthz
```

Then, in the Bird application: `BIRD_RUNNER_URL` (https) and `BIRD_RUNNER_TOKEN`.
