"""Compare the installed browser driver and a local candidate on ONE fresh Railway VM.

    .venv/bin/python -IB scripts/atelier_pilot_live.py --live-one [--try-candidate]

Set BIRD_ATELIER_CHECKPOINT and BIRD_ATELIER_RAILWAY_TOKEN in the environment. No account,
database, warm pool, live model or user files. Only the fresh machine may be modified. No
checkpoint capture or rollout. The original image's verdict is reported separately.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
import re
import secrets
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import httpx
from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Inches

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

from atelier_golden import BROWSER_FILES, ENVIRONMENT, run, upload

from birds.canvas import pagecheck
from birds.harness import agentfirst, runner, toolresult
from birds.harness.config import Config, Context
from birds.harness.tools import files
from birds.web.canvas_web import FRAME_CSP, FRAME_HTML
from birds.workshop import RUNNER_ENV, lifecycle, policy, railway, store
from birds.workshop.preview_stdio import flow_checks, flow_failure, flow_status

PILOT = ("/opt/bird-runner/check_page.cjs", "/opt/bird-runner/page_probe.cjs")


def report(**fields):
    print(json.dumps(fields), flush=True)


class Disposable(railway.RailwayDriver):
    created = None

    def create(self, spec):
        if self.created or spec.packages:
            raise ValueError
        info = super().create(spec)
        self.created = info.id
        return info

    def cleanup(self):
        if not self.created:
            return
        for attempt in range(10):
            try:
                if attempt in (0, 5):
                    self.destroy(self.created)
                if self.status(self.created).status == lifecycle.GONE:
                    report(gone=True)
                    return
            except lifecycle.DriverError:
                pass
            time.sleep(1)
        report(gone=False)
        raise RuntimeError


def hashes(driver):
    data = run(driver, driver.created, "sha256sum " + " ".join(PILOT))
    rows = [line.split()[0] for line in data["stdout"].splitlines()]
    if len(rows) != len(PILOT) or not all(re.fullmatch("[0-9a-f]{64}", s) for s in rows):
        raise ValueError
    return rows


def candidate(driver, expected):
    # Runner loads a new process per check. Stage both files before changing either.
    for name in PILOT:
        upload(driver, driver.created, name + ".trial.cjs", BROWSER_FILES[name])
        run(driver, driver.created, f"/usr/bin/node --check {name}.trial.cjs")
    for name in PILOT:
        run(driver, driver.created, f"mv {name}.trial.cjs {name}")
    if hashes(driver) != expected:
        raise ValueError


def browser(cfg, http, stage):
    steps = [{"do": "click", "target": "Open"}, {"do": "click", "target": "Confirm"}]
    checks = flow_checks({"steps": steps, "appears": "Saved"})
    passed = True
    # A mouse replay in a narrower viewport cannot satisfy both the positive and negative control.
    cases = {"working": ("passed", None), "early": ("failed", "last_step"), "touch_fault": ("failed", "mobile")}
    for case, expected in cases.items():
        on_open = "done()" if case == "early" else ""
        on_save = "" if case == "early" else "if (event.pointerType === 'mouse') done()"
        if case == "working":
            on_save = "if (event.pointerType === 'mouse' || (event.pointerType === 'touch' && innerWidth === 360)) done()"
        html = f"""<!doctype html><meta name="viewport" content="width=device-width">
        <button onclick="this.hidden=true; document.querySelector('section').hidden=false; {on_open}">Open</button>
        <section hidden><button onclick="{on_save}">Confirm</button><output></output></section>
        <script>function done() {{document.querySelector('output').textContent='Saved'}}</script>"""
        doc = {"code": {"files": [{"name": "index.html", "text": html}]}}
        body = pagecheck.request_body(doc, (FRAME_HTML, FRAME_CSP), runner.session_of(cfg), shot=0, timeout=15)
        result = http.post(cfg.runner_url + "/v1/check-page", json={**body, "clicks": False, "accept": checks},
                           headers={"Authorization": "Bearer " + cfg.runner_token}, timeout=30).raise_for_status().json()
        rows = result.get("accept")
        state = flow_status(rows, checks)
        cause = flow_failure(rows, checks, state)
        valid = bool(result.get("ok") and result.get("rendered") and not result.get("timed_out")
                     and not result.get("errors_total") and (state, cause) == expected)
        facts = rows[1].get("facts", {}) if isinstance(rows, list) and len(rows) == 2 else {}
        flags = {k: facts[k] for k in ("last_step", "mobile") if isinstance(facts.get(k), bool)}
        report(stage=stage, case=case, state=state, cause=cause, valid=valid, ms=result.get("duration_ms"), **flags)
        passed &= valid
    return passed


def slides(cfg):
    deck = Presentation()
    source = cfg.workspace / "sample.pptx"
    colors = [(255, 255, 255), (177, 53, 14), (30, 154, 110)]
    for n, color in enumerate(colors, 1):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        fill = slide.background.fill
        fill.solid()
        fill.fore_color.rgb = RGBColor(*color)
        slide.shapes.add_textbox(Inches(.5), Inches(.4), Inches(8), Inches(1)).text = f"Sample {n}"
    deck.save(source)
    original = source.read_bytes()
    ctx = Context(config=cfg, http=None, lang="fr")
    ctx.agent_first = ctx.vision = True
    ctx.office = agentfirst.office_on(ctx, cfg)
    ctx.slide_deadline = time.monotonic() + 90
    valid = True
    for n in (3, 2):
        start = time.monotonic()
        args = agentfirst.take_extra("read_file", {"path": source.name, "slide": n}, ctx)
        result = files.read_file(args, ctx)
        shots = toolresult.images_of(result)
        ok = False
        if len(shots) == 1:
            with Image.open(io.BytesIO(base64.b64decode(shots[0].split(",")[1], validate=True))) as im:
                rgb = im.convert("RGB").getpixel((im.width // 2, im.height // 2))
                ok = (im.size == (960, 720) and f"Sample {n}" in result
                      and all(abs(x - y) <= 15 for x, y in zip(rgb, colors[n - 1], strict=True)))
        report(slide=n, images=len(shots), valid=ok, ms=round((time.monotonic() - start) * 1000))
        valid &= ok
    renders = getattr(ctx, "_slide_renders", 0)
    report(renders=renders, source_unchanged=source.read_bytes() == original)
    return valid and renders == 1 and source.read_bytes() == original and not ctx.files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live-one", required=True, action="store_true", help="Create one disposable VM")
    parser.add_argument("--try-candidate", action="store_true", help="Try the local driver in this VM if it differs")
    args = parser.parse_args()
    token = os.environ.get(railway.TOKEN_VAR) or os.environ.get("SANDBOXES")
    checkpoint = os.environ.get(railway.CHECKPOINT_VAR, "").strip()
    if not token or not checkpoint:
        parser.error("Missing Railway project token or checkpoint")
    expected = [hashlib.sha256(BROWSER_FILES[name].read_bytes()).hexdigest() for name in PILOT]
    start = time.monotonic()
    with tempfile.TemporaryDirectory() as tmp, httpx.Client(timeout=60) as api, httpx.Client(timeout=60) as http, \
            patch.object(runner, "_HTTP", http):
        drv = Disposable(token, ENVIRONMENT, client=api, checkpoint=checkpoint)
        manager = lifecycle.Manager(store.MemoryStore(), drv, os.urandom(32), idle_min=3, pool=0, wait_s=60,
                                    runner_env={**RUNNER_ENV, "RUNNER_BIRD_RELAY": "1"})
        try:
            target = manager.ensure("user:" + store.new_account(), secrets.token_hex(16),
                                    policy.project_policy({policy.PROJECT_PACKAGES: False}))
            if not (target.ready and drv.created and not target.packages and not target.pooled):
                report(ready=False, reason=target.reason)
                return 1
            cfg = Config(workspace=Path(tmp), audit_file=None, cache_salt=secrets.token_hex(16),
                         runner_url=target.url, runner_token=target.token, runner_ask=False)
            report(ready=True, ready_ms=round((time.monotonic() - start) * 1000))
            tools = runner.execute(cfg, """import json, pathlib, shutil
root = pathlib.Path("/opt/bird-runner")
print(int(bool(shutil.which("pdftoppm"))))
try: print((root / "chromium-version.txt").read_text().strip())
except OSError: print("unknown")
try: print(json.loads((root / "node_modules/playwright-core/package.json").read_text())["version"])
except (OSError, ValueError, KeyError): print("unknown")""")
            versions = tools["stdout"].splitlines()
            if tools["exit_code"] or len(versions) != 3 or versions[0] not in ("0", "1"):
                raise RuntimeError
            report(pdftoppm=versions[0] == "1", chromium=re.findall(r"\d+(?:\.\d+)+", versions[1]),
                   playwright=re.findall(r"\d+(?:\.\d+)+", versions[2]))
            installed = hashes(drv)
            report(installed=installed, expected=expected, matches=installed == expected)
            office = slides(cfg)
            browser_ok = browser(cfg, http, "installed")
            if installed != expected and args.try_candidate:
                candidate(drv, expected)
                report(trial_hashes_verified=True)
                browser_ok = browser(cfg, http, "trial")
            return int(not (office and browser_ok and (installed == expected or args.try_candidate)))
        finally:
            drv.cleanup()
            report(total_ms=round((time.monotonic() - start) * 1000))


if __name__ == "__main__":
    try:
        result = main()
    except (Exception, SystemExit) as exc:
        # Don't print provider errors, machine addresses, command output or authentication headers.
        if isinstance(exc, SystemExit) and exc.code in (0, 2):
            raise
        report(error=type(exc).__name__)
        result = 2
    sys.exit(result)
