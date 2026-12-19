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

## Private machine tools

The source tree includes the screenshot and document conversion commands used by the workspace adapter.
Use the isolated worker environment for both. The command tests exercise local fixtures only.

Building the complete golden image additionally requires its original installer, manifest generator
and in-session checks. Restore and review them before creating a new checkpoint. The two commands
alone do not establish that the full runtime, dependencies or network policy have been rebuilt.
The builder checks required files before allocating a machine for either toolbox or engine mode.
