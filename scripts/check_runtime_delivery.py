"""Read public health twice and exercise a single disposable private Runner outside the chat.

.venv/bin/python -IB scripts/check_runtime_delivery.py --production --live-one
Use --base-url https://... instead of --production to check a staging front end.
Requires BIRD_ATELIER_CHECKPOINT and BIRD_ATELIER_RAILWAY_TOKEN (or SANDBOXES).
This tests the configured checkpoint, not the account-to-VM routing of a chat.
No login, customer data, model call, deployment or pool. One VM can incur infrastructure costs.
A missing or skipped VM is not a pass. Only emit fixed diagnostics, never provider responses.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

from atelier_pilot_live import ENVIRONMENT, Disposable

from birds.canvas import pagecheck
from birds.harness import runner
from birds.harness.config import Config
from birds.web import atelier_turn
from birds.web.canvas_web import FRAME_CSP, FRAME_HTML
from birds.workshop import RUNNER_ENV, lifecycle, policy, project_env, project_shell, railway, store
from birds.workshop.preview_stdio import flow_checks, flow_status

PUBLIC = "https://www.askbird.io"


class Failed(Exception):
    """Fixed diagnostic names only."""


class PostflightFailed(Failed):
    """The VM passed and was removed, but the second public health check failed."""


def require(condition, code):
    if not condition:
        raise Failed(code)


def health(site, expected):
    data = site.get("/api/health").raise_for_status().json()
    defaults = [m for m in data["models"] if m.get("default") is True]
    require(data.get("model_state") == "ready" and len(defaults) == 1
            and defaults[0].get("available") is True, "default_unavailable")
    version, profile = data.get("version"), defaults[0].get("id")
    for value in (version, profile):
        require(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,80}", value), "invalid_health")
    require(not expected or profile == expected, "unexpected_profile")
    return version, profile


@contextmanager
def fresh_runner(http):
    token = os.getenv(railway.TOKEN_VAR) or os.getenv("SANDBOXES")
    checkpoint = os.getenv(railway.CHECKPOINT_VAR, "").strip()
    require(token and checkpoint, "missing_vm_configuration")
    with tempfile.TemporaryDirectory() as tmp, httpx.Client(timeout=60, follow_redirects=False) as api:
        driver = Disposable(token, os.getenv(railway.ENVIRONMENT_VAR) or ENVIRONMENT, client=api, checkpoint=checkpoint)
        # The probe must use the same runner transport for provisioning and the
        # interactive checks, including when this CLI runs behind an HTTPS proxy.
        def ready(url, auth):
            return runner.health(Config(workspace=Path(tmp), runner_url=url, runner_token=auth), client=http)

        manager = lifecycle.Manager(store.MemoryStore(), driver, os.urandom(32), idle_min=3, pool=0, wait_s=60,
                                    health=ready,
                                    runner_env={**RUNNER_ENV, "RUNNER_BIRD_RELAY": "1"})
        try:
            target = manager.ensure("user:" + store.new_account(), secrets.token_hex(16),
                                    policy.project_policy({policy.PROJECT_PACKAGES: False}))
            require(driver.created and target.ready and not target.packages and not target.pooled
                    and target.url and target.token, "private_vm_unavailable")
            yield Config(workspace=Path(tmp), audit_file=None, cache_salt=secrets.token_hex(16),
                         runner_url=target.url, runner_token=target.token, runner_ask=False)
        finally:
            driver.cleanup()  # existing probe verifies that the machine is gone, raising on failure


def site_files(marker, broken=False):
    html = """<!doctype html><meta name="viewport" content="width=device-width">
<link rel="stylesheet" href="style.css"><h1>Chambord</h1><button id="open">Open</button>
<button id="save" hidden>Confirm</button><output></output><script src="script.js"></script>"""
    js = """const launch = document.getElementById('open'), save = document.getElementById('save');
let audio;
launch.onclick = () => {
  audio = new AudioContext();
  const source = audio.createOscillator(), gain = audio.createGain();
  gain.gain.value = 0.001;
  source.connect(gain).connect(audio.destination);
  source.start();
  source.stop(audio.currentTime + 0.1);
  launch.hidden = true;
  save.hidden = false;
};
save.onclick = async () => {
  await audio.resume();
  if (audio.state === 'running' && getComputedStyle(document.body).getPropertyValue('--probe').trim() === 'loaded')
    document.querySelector('output').textContent = 'Visit confirmed';
};"""
    css = "body { --probe: loaded; color: #174139; }"
    if broken:
        # A stable text collision on the phone only. CSS is independent of the
        # deliberate JS failure, so one browser call exercises both detectors.
        html = html.replace("</h1>", "</h1><p>Loire</p>")
        css += """
h1, p { margin: 0; font: 20px/30px sans-serif; }
@media (max-width: 500px) { p { position: absolute; top: 10px; left: 12px; } }"""
        js = f"throw new Error('{marker}');"
    files = {"index.html": html, "style.css": css, "script.js": js}
    return {"kind": "code", "code": {"entry": "index.html",
            "files": [{"name": k, "text": v} for k, v in files.items()]}}


def exercise(cfg, http):
    status = runner.health(cfg, client=http)
    issue = atelier_turn.runner_issue(status)
    require(not issue, "private_runner_" + issue)
    require(status.get("browser") is True, "browser_unavailable")
    require(status.get("packages") == [], "package_policy_unconfirmed")
    session = runner.session_of(cfg)
    marker = "BirdRuntime" + secrets.token_hex(8)
    probe = "from pathlib import Path\np = Path('runtime.txt')\n"
    for code in (f"p.write_text('{marker}'); print(p.read_text())", "print(p.read_text())"):
        result = runner.execute(cfg, probe + code, session=session, client=http)
        require(result.get("exit_code") == 0 and not result.get("timed_out") and not result.get("truncated")
                and result.get("stdout", "").strip() == marker, "session_continuity")
    # Two distinct commands, the same private session. A duplicated install,
    # missing variable or stale port leaves a different receipt.
    runtime = project_env.runtime({project_env.KEY: project_env.updated(
        {}, variables={"ATELIER_REGION": "centre"}, ports=[5300],
        setup='echo "$PORT-$ATELIER_REGION" >> starts.txt')})
    for n in (1, 2):
        command = project_shell.command(runtime, f'cat starts.txt && echo {n}')
        result = runner.execute(cfg, "mkdir -p essai && cd essai && " + command,
                                kind="shell", session=session, client=http)
        require(result.get("exit_code") == 0 and not result.get("timed_out") and not result.get("truncated")
                and result.get("stdout", "").strip().splitlines() == ["5300-centre", str(n)], "project_startup")
    checks = flow_checks({"steps": [{"do": "click", "target": "Open"}, {"do": "click", "target": "Confirm"}],
                          "appears": "Visit confirmed"})
    frame = (FRAME_HTML, FRAME_CSP)
    live = pagecheck.check(cfg, site_files(marker), frame, session=session, shot=0, shots=True, checks=checks, client=http)
    require(live.ok and not live.csp_blocked, "site_not_verified")
    flow = flow_status(live.outcomes, checks)
    require(flow == "passed", "interaction_" + flow)
    require(any(shot.after for shot in live.shots), "after_screenshot_missing")
    fault = pagecheck.check(cfg, site_files(marker, broken=True), frame, session=session, shot=0, shots=True, client=http)
    require(fault.complete and fault.rendered and not fault.csp_blocked, "control_incomplete")
    require(not fault.ok and fault.errors_total > 0
            and any(marker in error.text for error in fault.errors), "javascript_control_missing")
    require([(r["width"], r["kind"], r["tag"], r.get("other")) for r in fault.layout]
            == [(360, "overlap", "h1", "p")], "layout_control_missing")
    # Decode both images through the same bounded preview path as the chat.
    captures = sorted(p["width"] for p in fault.preview_card().get("previews", ())
                      if p["scheme"] == "light" and not p.get("phase"))
    require(captures == [360, 1280], "screenshot_control_missing")
    return {"session": "resumed", "setup": "once", "widths": sorted(live.overflow), "mobile": True, "javascript_control": "detected",
            "layout_control": "mobile_overlap_detected", "capture_widths": captures, "after_capture": True,
            "network": "isolated", "packages": False, "site_ms": round(1000 * live.seconds),
            "control_ms": round(1000 * fault.seconds)}


def check(site, http, expected=None):
    version, profile = health(site, expected)
    with fresh_runner(http) as cfg:
        result = exercise(cfg, http)
    # Do not rerun an already successful billable VM to diagnose the health endpoint.
    # No success flag until both reads agree. No partial result before verified cleanup.
    try:
        require(health(site, expected) == (version, profile), "release_changed")
    except Exception as exc:
        raise PostflightFailed(str(exc) if isinstance(exc, Failed) else type(exc).__name__) from exc
    return {"version": version, "profile": profile, "private_vm": "tested_and_removed", **result}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--production", action="store_true")
    target.add_argument("--base-url")
    parser.add_argument("--expected-profile")
    parser.add_argument("--live-one", action="store_true", required=True, help="Create and destroy one private VM")
    args = parser.parse_args(argv)
    try:
        origin = PUBLIC if args.production else args.base_url
        url = urlsplit(origin)
        require(url.scheme == "https" and url.hostname and not url.username and not url.password
                and url.path in ("", "/") and not url.query and not url.fragment, "invalid_origin")
        with httpx.Client(base_url=origin, timeout=20, follow_redirects=False) as site, \
                httpx.Client(timeout=60, follow_redirects=False) as http:
            result = check(site, http, args.expected_profile)
    except Exception as exc:  # do not log tokens, addresses, program output or unexpected provider errors
        report = {"ok": False, "reason": str(exc) if isinstance(exc, Failed) else type(exc).__name__}
        if isinstance(exc, PostflightFailed):
            report.update(stage="health_after", private_vm="tested_and_removed")
        print(json.dumps(report))
        return 1
    print(json.dumps({"ok": True, **result}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
