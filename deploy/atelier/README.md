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

## Toolbox: not in the repository yet

`scripts/atelier_golden.py --toolbox` archives `deploy/atelier/toolbox/` (`bird-convert`, `bird-shot.cjs`, `check.py`,
`install.sh`, `manifest.py`…) into the golden checkpoint, and `tests/test_workshop_workspace.py` runs two of its
commands. That folder was never committed (no commit adds it, nothing ignores it), so a checkout cannot rebuild the
machine's toolbox. Until it is committed from the working copy that built the checkpoint (after checking that it
holds no secret):

- `scripts/atelier_golden.py --toolbox` and `--engine` stop at once with that reason, instead of archiving nothing;
- `test_the_toolbox_sources_are_in_the_repository` and the two tests that run `bird-shot` and `bird-convert` fail
  with that reason (three failures, on purpose: the artefact is not kept outside the repository by design);
- every other test of the machine runs without it.
