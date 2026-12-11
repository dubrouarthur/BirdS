# Atelier machine

One private Bird Runner per account + project: the **same image and the same HTTP contract** as `deploy/runner`
(`/v1/exec`, `/v1/files`, `/v1/file`, `/v1/bg`, `/v1/check-page`, `/healthz`), started with another profile. Nothing
here is a second runner. Design, proof on Railway, costs and what is not built: `docs/ATELIER.md`.

| File | What it is |
|---|---|
| `atelier.py` | the profile (`variables()`, `settings()`, `START_COMMAND`), the machine's name, and `Fleet`: create / status / stop / remove one machine through Railway's public API. Standard library only. |
| `selftest.py` | the proof run: talks to a machine over its contract and prints one line `ATELIER-SELFTEST {json}` (token shape, 401s, isolation, work folder kept, pip and npm through the gate, everything else refused). Prints no secret. |

```bash
python3 -I deploy/atelier/atelier.py plan <workspace key>      # the calls for one machine; calls nothing
ATELIER_URL=https://<machine> RUNNER_TOKEN=… python3 -I deploy/atelier/selftest.py
```

Tests: `tests/test_atelier_service.py` (profile, fleet against a fake API, the real runner started with the profile).
