"""Measure actual text in Chromium, across the two viewports, without any service or model."""
import json
import subprocess
import tempfile

from tests.test_runner_check import CHROMIUM, NODE, PLAYWRIGHT, ROOT, body, needs_browser, page

CHECKER = ROOT / "deploy/runner/check_page.cjs"
BASE = """<!doctype html><meta charset=utf-8><style>
* { margin:0; font:20px/30px sans-serif; }
.narrow { width:80px; white-space:nowrap; overflow:hidden; }
</style>"""


def render(tmp_path, task):
    source = tmp_path / "input.json"
    source.write_text(json.dumps(task))
    with tempfile.TemporaryDirectory(prefix="layout", dir="/tmp") as profile:
        env = {"LANG": "C.UTF-8", "PATH": "/usr/bin:/bin", "HOME": profile, "TMPDIR": profile,
               "BIRD_CHROMIUM": CHROMIUM, "BIRD_PLAYWRIGHT": PLAYWRIGHT}
        result = subprocess.run([NODE, str(CHECKER), str(source)], cwd=tmp_path, env=env, check=True,
                                capture_output=True, timeout=22)
    report = json.loads(result.stdout)
    assert report["ok"] and not report["timed_out"] and report["rendered"], report
    return report


def measure(tmp_path, markup, widths=(360,)):
    task = body(page(BASE + markup), "layout", clicks=False, widths=widths, budget_s=14)
    report = render(tmp_path, task)
    assert not report["errors_total"]
    return report["widths"]


@needs_browser
def test_audio_clock_during_click_and_real_javascript_errors(tmp_path):
    # A headless host need not have a working audio device. Exercise the
    # oscillator, clock and JS error channel in the same browser.
    markup = BASE + '<button>Play</button><button>Broken</button><output></output><script src="app.js"></script>'
    script = """
        document.querySelector("button").onclick = async () => {
          const audio = new AudioContext();
          const oscillator = audio.createOscillator(), gain = audio.createGain();
          gain.gain.value = 0.001;
          oscillator.connect(gain).connect(audio.destination);
          oscillator.onended = () => { document.querySelector("output").textContent = "Playing" };
          await audio.resume();
          oscillator.start();
          oscillator.stop(audio.currentTime + 0.12);
        };
        document.querySelectorAll("button")[1].onclick = () => { throw new TypeError("actual error") };
    """
    checks = [{"name": label, "steps": [{"do": "click", "target": label}, {"do": "wait", "ms": 700}],
               "expect": {"text": "Playing"}} for label in ("Play", "Broken")]
    task = body(page(markup, **{"app.js": script}), "audio", clicks=False, widths=[360], budget_s=14,
                shots=[360], accept=checks)
    report = render(tmp_path, task)
    ok, failed = report["accept"]
    assert report["shots"] and ok["pass"], ok["why"]
    assert not failed["pass"] and "actual error" in failed["why"]


@needs_browser
def test_click_reveals_dom_name_collision_then_same_action_passes(tmp_path):
    from birds.canvas import pagecheck
    from birds.workshop import preview_stdio

    markup = BASE + '<button id="go">Go</button><div role="status" id="toast"></div><script src="app.js"></script>'

    def attempt(script):
        task = body(page(markup, **{"app.js": script}), "binding", clicks=True, budget_s=14)
        return task["doc"], render(tmp_path, task)

    doc, failed = attempt('document.querySelector("#go").onclick=()=>toast("Start")')
    check = pagecheck.parse(failed)
    error, hint = pagecheck.dom_call_failure(check, doc)
    assert not check.ok and error.phase == "click" and error.file == "app.js" and hint
    diagnostics = preview_stdio._js_diagnostics(failed["errors"], doc)
    assert diagnostics[0]["hint"] == hint and "toast" not in str(diagnostics)
    _, repaired = attempt('const toastEl=document.querySelector("#toast");'
                          'function showToast(msg){toastEl.textContent=msg}'
                          'document.querySelector("#go").onclick=()=>showToast("Start")')
    assert pagecheck.parse(repaired).ok and repaired["clicks"]["clicked"] == 1


@needs_browser
def test_layout_reports_only_geometry_in_affected_viewport(tmp_path):
    widths = measure(tmp_path, """
      <style>@media(max-width:500px){
        p { position:absolute; top:4px; left:12px }
        button { width:95px; white-space:nowrap; overflow:hidden }
        section { height:16px; overflow:clip }
      }</style>
      <h1><span>Confidential heading</span></h1>
      <p>Restricted paragraph</p>
      <button>Restricted action</button>
      <section><h2>Confidential</h2></section>""", (360, 1280))
    assert widths["1280"]["layout"] == []
    issues = widths["360"]["layout"]
    assert [(d["kind"], d["tag"], d.get("other")) for d in issues] == [
        ("overlap", "h1", "p"), ("clipped", "button", None), ("clipped", "h2", None)]
    for d in issues:
        assert set(d) == {"kind", "tag", "x", "y", "px"} | ({"other"} if d["kind"] == "overlap" else set())
        assert all(type(d[key]) is int for key in ("x", "y", "px"))
        assert d["px"] >= 5 and 0 <= d["x"] < 360 and 0 <= d["y"] < 740


@needs_browser
def test_mobile_contrast_uses_resolved_solid_colors_and_large_text_threshold(tmp_path):
    widths = measure(tmp_path, """
      <style>
        body {background: white}
        @media(max-width:500px) { p, h1, h2 {color:#888} }
        h1 {font-size:24px} h2 {font-weight:700}
      </style>
      <p>Private text</p>
      <h1>Large enough</h1><h2>Large and bold</h2>
      <p style="color:#eee;background:linear-gradient(black,grey)">Gradient</p>
      <p style="color:#eee;text-shadow:1px 1px black">Shadow</p>
      <p style="color:#eee;opacity:.8">Blended</p>
      <button style="color:#eee;background:white" disabled>Disabled</button>""", (360, 1280))
    assert widths["1280"]["layout"] == []
    issue, = widths["360"]["layout"]
    assert issue == dict(kind="contrast", tag="p", x=issue["x"], y=issue["y"], ratio=3.54)


@needs_browser
def test_layout_ignores_intentional_clips_hidden_text_and_decoration(tmp_path):
    widths = measure(tmp_path, """
      <h1>Title</h1>
      <div style="position:absolute;top:0">Artwork</div>
      <p style="position:absolute;top:0;opacity:0">Hidden</p>
      <p style="position:absolute;top:0;color:transparent">Transparent</p>
      <p class="narrow" style="text-overflow:ellipsis">Truncated on purpose</p>
      <div aria-roledescription="carousel"><p class="narrow">Other slides</p></div>
      <p class="narrow" style="overflow:auto">Scrollable content</p>
      <p class="narrow" style="display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:1">Clamped text</p>
      <p aria-hidden="true" class="narrow">Auxiliary label</p>
      <label style="position:relative">Choices <a style="position:absolute;left:0" href="#">Options</a></label>
      <p style="position:absolute;top:725px">Bottom of screen</p>""")
    assert widths["360"]["layout"] == []


@needs_browser
def test_layout_limits_diagnostics_and_degrades_without_range(tmp_path):
    widths = measure(tmp_path, """
      <script>if(innerWidth > 500) document.createRange = undefined</script>
      """ + '<p class="narrow">Restricted message</p>' * 150, (360, 1280))
    assert len(widths["360"]["layout"]) == 4
    assert "layout" not in widths["1280"]
