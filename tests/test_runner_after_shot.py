"""Playwright driver only. Synthetic offline pages, no service, VM, HTTP requests or model."""

import base64
import io
import json
import subprocess
import tempfile

import pytest

from birds.workshop.preview_stdio import flow_checks, flow_status
from tests.test_runner_check import CHROMIUM, NODE, PLAYWRIGHT, ROOT, body, needs_browser, page

CHECKER = ROOT / "deploy/runner/check_page.cjs"
START = {"steps": [{"do": "click", "target": "Jouer"}], "expect": {"gone": "Jouer"}}
TITLE = """<!doctype html><meta charset="utf-8"><title>Course</title>
<style>
body { background:#143260; color:white; font: bold 32px sans-serif; text-align:center; padding-top:70px }
@media(prefers-color-scheme: dark) { body { background:#111 } }
button { font: inherit; padding: 8px 20px; color:#143260; border-radius:12px }
body.started { background:#008653 }
</style>
<h1>Course</h1><button id="play">Jouer</button>
<script>
function start() {
  document.body.className="started";
  document.querySelector("h1").textContent="Piste libre";
  document.querySelector("button").remove();
}
document.querySelector("button").onclick=start;
document.addEventListener("keydown",ev=>{if(ev.key==="ArrowRight") start()});
</script>"""


def run(tmp_path, *, flow=START, html=TITLE, width=(1280,), shots=(1280,), enabled=True, fail_shot=False,
        checks=None, dark=False):
    task = body(page(html), "test", accept=checks or flow_checks(flow), clicks=False, dark=dark, shots=shots,
                widths=width, budget_s=14, images_to=".bird_images.json")
    if enabled:
        task["after_shot"] = True
    src = tmp_path / "input.json"
    src.write_text(json.dumps(task))
    env = {"LANG": "C.UTF-8", "PATH": "/usr/bin:/bin", "BIRD_CHROMIUM": CHROMIUM, "BIRD_PLAYWRIGHT": PLAYWRIGHT}
    if fail_shot:
        # A real successful click but a simulated capture failure. The original measurement
        # fallback is still allowed to report the textual change, never to return the old image.
        driver = tmp_path / "broken-shot.cjs"
        driver.write_text("""
        const {chromium}=require(process.env.REAL_PW);
        module.exports={chromium:{async launch(options){
          const browser=await chromium.launch(options);
          const context=browser.newContext.bind(browser);
          browser.newContext=async opts=>{
            const ctx=await context(opts);
            ctx.on('page',p=>{
              const take=p.screenshot.bind(p);
              p.screenshot=async opts=>{
                if(await p.evaluate(()=>document.body.classList.contains('started'))) throw Error('no frame');
                return take(opts);
              };
            });
            return ctx;
          };
          return browser;
        }}};
        """)
        env.update(BIRD_PLAYWRIGHT=str(driver), REAL_PW=PLAYWRIGHT)
    # A long pytest case name in TMPDIR can exceed Chromium's Unix socket path limit.
    with tempfile.TemporaryDirectory(prefix="bc", dir="/tmp") as profile:
        env.update(HOME=profile, TMPDIR=profile)
        process = subprocess.run([NODE, str(CHECKER), str(src)], cwd=tmp_path, env=env, check=True,
                                 text=True, capture_output=True, timeout=22)
    result = json.loads(process.stdout)
    assert result["ok"] and not result["timed_out"] and result["rendered"], result
    if not shots:
        assert not result.get("images_file") and not result["shots"] and result["errors_total"] == 0
        return result["accept"], []
    assert result["images_file"] and not result["shots"] and result["errors_total"] == 0
    images = json.loads((tmp_path / ".bird_images.json").read_text())["shots"]
    assert len(images) <= 4
    return result["accept"], images


@needs_browser
@pytest.mark.parametrize("command", ["click", "press"])
def test_post_action_shot_shows_the_measured_viewport_not_the_menu(tmp_path, command):
    from PIL import Image

    flow = START if command == "click" else {"steps": [{"do": "press", "key": "ArrowRight"}],
                                            "expect": {"changed": True}}
    desktop_only = command == "click"
    widths = (1280,) if desktop_only else (360, 1280)
    rows, images = run(tmp_path, flow=flow, width=widths, shots=widths, dark=not desktop_only)
    assert all(row["ran"] and row["pass"] for row in rows)
    assert rows[-1]["facts"]["pixels_changed"]
    mobile = [] if desktop_only else [(360, "light", None), (360, "dark", None)]
    assert [(s["width"], s["scheme"], s.get("phase")) for s in images] == [
        *mobile, (1280, "light", None), (1280, "light", "after")]
    for frame, expected in zip(images[-2:], [(20, 50, 96), (0, 134, 83)], strict=True):
        data = base64.b64decode(frame["jpeg"], validate=True)
        assert 0 < len(data) <= 160_000
        with Image.open(io.BytesIO(data)) as decoded:
            assert decoded.format == "JPEG" and decoded.size == (640, 400)
            assert all(abs(a - b) < 8 for a, b in zip(decoded.getpixel((40, 300)), expected, strict=True))


@needs_browser
@pytest.mark.parametrize("layer", ["display:none", "opacity:0", "position:fixed;left:-6000px", "covered", "visible"])
def test_arrow_must_change_the_visible_game_after_start(tmp_path, layer):
    """Drawing into a backing buffer is not movement on the player's screen."""
    cover = '<div style="position:absolute;inset:0;background:#234"></div>' if layer == "covered" else ""
    style = "" if layer in ("covered", "visible") else layer
    html = f"""<!doctype html><meta charset="utf-8"><h1>Course</h1>
    <button onclick="this.hidden=true;window.started=true">Jouer</button>
    <div style="position:relative"><canvas></canvas><canvas id="layer" style="{style}"></canvas>{cover}</div>
    <script>
    document.addEventListener("keydown", e => {{
      if(window.started && e.key === "ArrowRight")
        document.querySelector("#layer").getContext("2d").fillRect(5,5,50,50);
    }});
    </script>"""
    checks = flow_checks({"steps": [*START["steps"], {"do": "press", "key": "ArrowRight"}],
                          "expect": {"changed": True}})
    rows, images = run(tmp_path, checks=checks, html=html)
    visible = layer == "visible"
    assert rows[1]["facts"]["control"] == ("effect" if visible else "handled")
    assert flow_status(rows, checks) == ("passed" if visible else "inconclusive")
    assert any(image.get("phase") == "after" for image in images) is visible


@needs_browser
@pytest.mark.parametrize("case", ["legacy", "mobile", "covered", "wrong", "before", "private", "revealed",
                                  "typing", "unpaired", "missing"])
def test_no_extra_frame_for_unrequested_unsafe_or_unconfirmed_interactions(tmp_path, case):
    html = TITLE
    checks = flow_checks(START)
    if case == "covered":
        html += '<div style="position:fixed;inset:0;z-index:10"></div>'
    elif case == "wrong":
        checks[1]["expect"] = {"text": "No such result"}
    elif case == "before":
        checks[0]["expect"] = {"text": "No such initial state"}
    elif case == "private":
        html += '<input type="password" hidden>'
    elif case == "revealed":
        html = html.replace('document.body.className', 'document.body.insertAdjacentHTML("beforeend",'
                            '"<div contenteditable>Draft</div>");document.body.className')
    elif case == "typing":
        html += '<input id="name">'
        checks[1]["steps"].insert(0, {"do": "type", "target": "#name", "text": "Example"})
    elif case == "unpaired":
        checks[1]["name"] = "after-2"
    width = (360,) if case == "mobile" else (1280,)
    rows, images = run(tmp_path, checks=checks, html=html, width=width, shots=width,
                       enabled=case != "legacy", fail_shot=case == "missing")
    assert all(row["ran"] for row in rows)
    assert rows[0]["pass"] == (case != "before")
    assert rows[1]["pass"] == (case not in ("covered", "wrong"))
    assert len(images) == 1 and images[0]["width"] == width[0] and "phase" not in images[0]


@needs_browser
@pytest.mark.parametrize("event", ["oninput", "onclick"])
def test_submit_confirmation_is_caused_by_the_button_even_with_a_final_wait(tmp_path, event):
    """Use actual Runner receipts for the same form before and after the edit, with delayed observation."""
    from types import SimpleNamespace

    import httpx

    from birds.canvas import acceptance
    from birds.web.canvas_web import FRAME_CSP, FRAME_HTML

    cfg = SimpleNamespace(runner_url="https://runner.invalid", runner_token="synthetic")
    target = "client" if event == "oninput" else "send"
    html = ('<!doctype html><h1>Devis</h1><input id="client"><button id="send">Valider</button>'
            '<output id="result"></output><script>document.getElementById("' + target + '").' + event +
            ' = () => document.getElementById("result").textContent="Devis validé";</script>')
    doc = {"kind": "code", "code": {"files": [{"name": "index.html", "lang": "html", "text": html}]}}
    steps = [{"do": "type", "target": "#client", "text": "Démo"}, {"do": "click", "target": "Valider"}]
    checks = [{"name": "Validation", "steps": steps + [{"do": "wait", "ms": 100}], "expect": {"text": "Devis validé"}}]

    class Driver:
        @staticmethod
        def get(_url, **_kw):
            return httpx.Response(200, json={"browser": True, "check": {"accept": {}}})

        @staticmethod
        def post(_url, *, json, **_kw):
            rows, _ = run(tmp_path, html=html, checks=json["accept"], enabled=False, shots=(), width=(360,))
            return httpx.Response(200, json={"ok": True, "accept": rows})

    result = acceptance.run(cfg, doc, (FRAME_HTML, FRAME_CSP), checks, session="acc-" + event, client=Driver())
    assert result.ran and not result.skipped
    assert result.ok == (event == "onclick")
    assert result.outcomes[0].vacuous == (event == "oninput")
