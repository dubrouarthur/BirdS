"""Screen capture must leave room for the original actions, including touch replay."""
import json
import shutil
import subprocess
import tempfile

import pytest

from birds.workshop.preview_stdio import flow_checks
from tests.test_runner_check import CHROMIUM, NODE, PLAYWRIGHT, ROOT, body, needs_browser, page

CHECKER = ROOT / "deploy/runner/check_page.cjs"
FLOW = {"steps": [{"do": "click", "target": "Open"}, {"do": "click", "target": "Confirm"}], "appears": "Saved"}


@pytest.mark.skipif(not NODE, reason="no Node.js here")
def test_optional_capture_reserves_only_the_widths_and_action_batches_to_run():
    before, after = flow_checks(FLOW)
    one_step = dict(after, steps=after["steps"][:1])
    keyboard = dict(after, steps=[*one_step["steps"], {"do": "press", "key": "Enter"}])
    second = [dict(before, name="before-2"), dict(one_step, name="after-2")]
    plans = [[], [before, one_step], [before, keyboard], [before, after], [before, after, *second]]
    script = """
    const {actionPlan} = require(process.argv[1]);
    console.log(JSON.stringify(JSON.parse(process.argv[2]).map(accept => {
      const {batch, touch, reserve} = actionPlan({accept});
      return [batch, touch, reserve(0), reserve(1)];
    })));
    """
    proc = subprocess.run([NODE, "-e", script, str(CHECKER), json.dumps(plans)],
                          text=True, capture_output=True, check=True, timeout=5)
    assert json.loads(proc.stdout) == [
        [1, [], 0, 0],              # No actions, keep all current screenshot opportunities.
        [2, [], 1800, 3300],        # The baseline runs alongside the single click.
        [2, [], 1800, 3300],        # A keyboard command doesn't get a touch replay.
        [2, [1], 4000, 5500],       # One desktop batch and a touch replay.
        [2, [1], 5800, 7300],       # Two batches, only the first eligible for touch.
    ]


@needs_browser
@pytest.mark.parametrize("broken", [False, True])
def test_slow_full_page_capture_cannot_displace_a_real_click_or_hide_its_error(tmp_path, broken):
    """Only simulate time spent under contention. Chromium runs the unmodified page, actions and assertions."""
    finish = "throw Error('click fault')" if broken else "document.querySelector('output').textContent='Saved'"
    html = f"""<!doctype html><meta name="viewport" content="width=device-width">
    <style>@media(min-width:1000px){{body{{min-height:1800px}}}}</style>
    <button onclick="this.hidden=true; document.querySelector('section').hidden=false">Open</button>
    <section hidden><button onclick="{finish}">Confirm</button><output></output></section>"""
    task = body(page(html), "budget", accept=flow_checks(FLOW), clicks=False, shots=[360, 1280],
                after_shot=True, budget_s=14)
    src = tmp_path / "input.json"
    src.write_text(json.dumps(task))

    # Six seconds left after both viewport measurements. A second capture of the long desktop
    # page would consume five of them. Neither the global watchdog nor Playwright's clock changes.
    code = CHECKER.read_text().replace("Date.now()", "clock()")
    marker = "out.widths[width] = row;"
    snap = "async function snap(page, analysis, width, deadline) {"
    assert code.count(marker) == code.count(snap) == 1
    code = code.replace("const started = clock();", "let delay = 0; const clock = () => Date.now() + delay; const started = clock();")
    code = code.replace(marker, marker + "\n  if (width === 1280) delay = Math.max(0, deadline - Date.now() - 6000);")
    code = code.replace(snap, snap + "\n  if (width === 1280) delay += 5000;")
    driver = tmp_path / CHECKER.name
    driver.write_text(code)
    shutil.copyfile(CHECKER.with_name("page_probe.cjs"), tmp_path / "page_probe.cjs")
    with tempfile.TemporaryDirectory(prefix="ba", dir="/tmp") as profile:
        env = {"LANG": "C.UTF-8", "PATH": "/usr/bin:/bin", "BIRD_CHROMIUM": CHROMIUM, "BIRD_PLAYWRIGHT": PLAYWRIGHT,
               "HOME": profile, "TMPDIR": profile}
        proc = subprocess.run([NODE, str(driver), str(src)], env=env, text=True, capture_output=True, check=True, timeout=22)
    result = json.loads(proc.stdout)
    assert result["ok"] and not result["timed_out"] and result["rendered"]
    assert set(result["widths"]) == {"360", "1280"}
    before, after = result["accept"]
    assert before["ran"] and before["pass"] and after["ran"], result["accept"]
    assert after["pass"] is not broken
    if broken:
        assert "JavaScript error" in after["why"] and "click fault" in after["why"]
        assert not any(s.get("phase") for s in result["shots"])
    else:
        assert after["facts"]["last_step"] and after["facts"]["mobile"]
    assert [s["width"] for s in result["shots"] if not s.get("phase")] == [360, 1280]
