"""Use the same isolated stdio process as Qwen, with a temporary local project and no remote traffic."""

import base64
import io
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from birds.canvas import pagecheck
from birds.web.canvas_web import FRAME_CSP, FRAME_HTML
from birds.workshop import preview_stdio as preview

CHECKER = Path(__file__).resolve().parents[1] / "deploy/runner/check_page.cjs"
NODE = shutil.which("node")
PW = os.getenv("BIRD_PLAYWRIGHT")
SOURCE = Path(preview.__file__).read_text()


def _call(**args):
    return {"method": "tools/call", "params": {"name": "check_page", "arguments": args}}


def _run(project, requests, *, source=SOURCE, vision=False, site=None):
    config = {"frame": {"html": FRAME_HTML, "csp": FRAME_CSP}, "bundler": pagecheck.bundler(), "vision": vision}
    if site:
        config["site"] = site
    lines = []
    for i, req in enumerate(requests):
        body = {"jsonrpc": "2.0", **req}
        if not req["method"].startswith("notifications/"):
            body["id"] = i
        lines.append(json.dumps(body))
    result = subprocess.run(
        [sys.executable, "-I", "-c", source, json.dumps(config)], cwd=project, check=True, timeout=40 if site else 30,
        input="\n".join(lines) + "\n", capture_output=True, text=True,
        env={"PATH": "/usr/bin:/bin", "HTTPS_PROXY": "must-not-reach-checker", "BIRD_MODEL_KEY": "hidden"},
    )
    assert not result.stderr
    replies = [json.loads(line) for line in result.stdout.splitlines()]
    assert all(r["jsonrpc"] == "2.0" for r in replies)
    return replies


def _replace(source, node, checker):
    return source.replace(preview.NODE, str(node)).replace(preview.CHECKER, str(checker))


@pytest.mark.skipif(not NODE or not PW or not Path("/usr/bin/chromium").is_file(),
                    reason="set BIRD_PLAYWRIGHT and install Chromium and Node for this integration check")
def test_real_chromium_reports_undefined_colour_and_clears_it_after_the_fix(tmp_path):
    source = _replace(SOURCE, NODE, CHECKER).replace('env = {"PATH":', 'env = {"BIRD_PLAYWRIGHT": ' + repr(PW) + ', "PATH":')
    (tmp_path / "index.html").write_text('<body><h1>Preview</h1><script src="logic.js"></script></body>')
    script = tmp_path / "logic.js"
    script.write_text("// first line\ndocument.body.style.color = white;")
    report = json.loads(_run(tmp_path, [_call()], source=source)[0]["result"]["content"][0]["text"])
    assert report["errors_total"] and report["js_diagnostics"]
    finding = report["js_diagnostics"][0]
    assert finding["kind"] == "ReferenceError" and finding["possible_css_colour"] == "white"
    assert finding["source"] == "linked script 1" and finding["line"] == 2 and finding["phase"] == "load"
    assert "logic.js" not in str(report)
    script.write_text("// first line\ndocument.body.style.color = 'white';")
    fixed = json.loads(_run(tmp_path, [_call()], source=source)[0]["result"]["content"][0]["text"])
    assert fixed["errors_total"] == 0 and "js_diagnostics" not in fixed


def test_browser_diagnostics_use_fixed_terms_and_validated_locations_only():
    doc = {"code": {"files": [{"name": "index.html", "text": "<script>test()</script>"}]}}
    data = {"ok": True, "clicks": {"errors": 1}, "widths": {}, "errors_total": 7, "errors": [
        {"text": "Uncaught ReferenceError: private_value is not defined", "file": "index.html",
         "line": 1, "width": 360, "phase": "click"},
        {"text": "Uncaught ReferenceError: private_value is not defined", "file": "/private/index.html",
         "line": True, "width": "private", "phase": "private"},
        "private", None, {"text": []}, {"text": "private: white is not defined"},
        {"text": "TypeError: Cannot read properties of null (reading 'private')", "file": "index.html", "line": 10},
        {"text": "SyntaxError: private"},
    ]}
    report = json.loads(preview._observations(data, False, 0, 1, progress=({}, doc, {}, [], set()))[0]["text"])
    assert report["js_diagnostics"] == [
        {"kind": "ReferenceError", "cause": "undefined identifier", "source": "entry", "line": 1,
         "phase": "click", "width": 360},
        {"kind": "ReferenceError", "cause": "undefined identifier"},
        {"kind": "TypeError", "cause": "null or undefined property access"},
    ]
    assert "private" not in str(report) and "index.html" not in str(report)
    data.update(errors_total=0, clicks={})
    assert "js_diagnostics" not in preview._observations(data, False, 0, 1)[0]["text"]


@pytest.mark.skipif(not NODE or not PW or not Path("/usr/bin/chromium").is_file(),
                    reason="set BIRD_PLAYWRIGHT and install Chromium and Node for this integration check")
def test_real_chromium_gives_the_agent_width_specific_advice_before_finalizing(tmp_path):
    from birds.web import atelier_visual

    spec = {"hue": 28, "goals": {"colour": "all", "image": "any"}}
    site = json.loads(atelier_visual.server(False, site=spec)["args"][-1])["site"]
    source = _replace(SOURCE, NODE, CHECKER).replace(
        'env = {"PATH":', 'env = {"BIRD_TEST_RUNNER_DIR": ' + repr(str(CHECKER.parent))
        + ', "BIRD_PLAYWRIGHT": ' + repr(PW) + ', "PATH":')
    (tmp_path / "index.html").write_text(
        '<style>body{margin:0}main{min-height:100vh;background:#f37021}'
        '@media(max-width:600px){main{background:#161616}}</style><main>Private test page</main>')
    reply, = _run(tmp_path, [_call()], source=source, site=site)
    item, = reply["result"]["content"]
    assert "Private test page" not in item["text"]
    feedback = json.loads(item["text"])["site"]
    assert feedback["widths"]["360"]["colour"] == "unconfirmed"
    assert feedback["widths"]["1280"]["colour"] == "detected", item["text"]
    assert all(row["image"] == "unconfirmed" for row in feedback["widths"].values())
    assert any("retest" in line for line in feedback["advice"])


def test_stdio_one_tool_handshake_notifications_and_limits(tmp_path):
    requests = [{"method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
                {"method": "notifications/initialized"}, {"method": "ping"}, {"method": "tools/list"},
                {"method": "tools/call", "params": {"name": "other"}}, {"method": "other"},
                _call(entry="../page.html"), _call(url="https://example.invalid"), _call(js="1"), _call()]
    replies = _run(tmp_path, requests)
    assert [r["id"] for r in replies] == [0, *range(2, 10)]
    assert replies[0]["result"]["protocolVersion"] == "2025-03-26" and replies[1]["result"] == {}
    tool, = replies[2]["result"]["tools"]
    assert tool["name"] == "check_page" and set(tool["inputSchema"]["properties"]) == {"entry", "files", "flow"}
    assert [r["error"]["code"] for r in replies[3:5]] == [-32602, -32601]
    assert all(r["result"]["isError"] for r in replies[5:])
    assert "limit" in replies[-1]["result"]["content"][0]["text"].lower()


def test_local_files_only_even_in_a_nested_page(tmp_path, monkeypatch):
    (tmp_path / "sub/styles").mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    Path("sub/index.html").write_text('<link href="./styles/page.css?v=1" rel="stylesheet">'
                                      '<script src="logic.js"></script><script src="missing.js"></script>')
    Path("sub/styles/page.css").write_text("body{margin:0}")
    Path("sub/logic.js").write_text("void 0")
    Path("sub/extra.js").write_text("do not include me")
    doc, missing = preview._document({"entry": "sub/index.html"})
    assert missing == 1
    assert [f["name"] for f in doc["code"]["files"]] == ["index.html", "styles/page.css", "logic.js"]
    explicit = {"entry": "sub/index.html", "files": ["sub/styles/page.css", "sub/logic.js"]}
    assert preview._document(explicit) == (doc, missing)
    with pytest.raises(ValueError):
        preview._document({**explicit, "files": ["sub/extra.js"]})


def test_no_hidden_paths_traversal_links_secrets_binary_or_oversized_input(tmp_path, monkeypatch):
    project = tmp_path / "work"
    project.mkdir()
    monkeypatch.chdir(project)
    (tmp_path / "private.js").write_text("do not show")
    Path("link.js").symlink_to(tmp_path / "private.js")
    Path("other.js").hardlink_to(tmp_path / "private.js")
    Path("dir").symlink_to(tmp_path, target_is_directory=True)
    Path("large.js").write_bytes(b"x" * (preview.FILE_BYTES + 1))
    Path("binary.js").write_bytes(b"text\x00")
    Path("keyed.js").write_text('const apiKey = "very-private"')
    os.mkfifo("pipe.js")
    for name in ("../outside.js", "/absolute.js", ".env.js", "config.js", "dir/link.js", "private/thing.js",
                 "node_modules/lib.js", ".git/head.js", "credentials.js", "secrets.js", "link.js", "other.js",
                 "binary.js", "large.js", "keyed.js", "pipe.js"):
        Path("index.html").write_text(f'<script src="{name}"></script>')
        with pytest.raises((OSError, ValueError)):
            preview._document({})
    for args in ({"entry": "https://example.invalid/index.html"}, {"entry": ".env"}, {"files": ["../outside.js"]},
                 {"files": ["https://example.invalid/file.js"]}, {"files": ["xx.js"] * 17}, {"files": "app.js"},
                 {"script": "no"}, {"frame": {}}, {"bundler": {}}, {"vision": True}, {"accept": []}):
        with pytest.raises(ValueError):
            preview._document(args)


def test_process_environment_private_input_and_redacted_output(tmp_path):
    script = tmp_path / "instrument.py"
    script.write_text("""
import json, os, stat, sys
path = sys.argv[1]
assert os.path.dirname(path) == os.getcwd() == os.environ["HOME"] == os.environ["TMPDIR"]
assert stat.S_IMODE(os.stat(path).st_mode) == 0o600 and stat.S_IMODE(os.stat(".").st_mode) == 0o700
assert not any(k.startswith("BIRD_") or "PROXY" in k for k in os.environ)
data = json.load(open(path))
assert data["clicks"] and data["widths"] == [360,1280] and not data["shots"] and not data["dark"]
assert data["doc"]["code"]["files"] == [{"name":"index.html","text":"<p>Page</p>"}]
print("private-stderr", file=sys.stderr)
print(json.dumps({"ok": True, "widths": {"360":{"overflow_px":"private-overflow"}},
  "errors": ["private-error"], "errors_total": 1, "clicks": {"tried":2,"clicked":1,"errors":"private-click"},
  "network_blocked": ["private-url"], "external": ["private-host"], "shots": [{"jpeg":"private-image"}]}))
""")
    project = tmp_path / "project"
    project.mkdir()
    (project / "index.html").write_text("<p>Page</p>")
    response, = _run(project, [_call()], source=_replace(SOURCE, sys.executable, script))
    block, = response["result"]["content"]
    metrics = json.loads(block["text"])
    assert "private" not in str(response) and metrics["errors_total"] == metrics["network_blocked"] == 1
    assert metrics["clicks"] == {"tried": 2, "clicked": 1, "errors": None}
    assert metrics["widths"]["360"]["overflow_px"] is None and metrics["screenshots"] == []
    assert list(project.iterdir()) == [project / "index.html"]


def test_bad_checker_payloads_do_not_leak_or_replace_measurements(tmp_path):
    oversized = base64.b64encode(b"\xff\xd8\xff" + b"x" * preview.JPEG_BYTES + b"\xff\xd9").decode()
    shots = [{"width": 360, "scheme": "light", "jpeg": data} for data in ("!*", oversized, "YWJj")]
    checked = {"ok": True, "widths": {}, "clicks": {}, "shots": shots, "timed_out": True}
    text, = preview._observations(checked, True, 1, 0)
    report = json.loads(text["text"])
    assert report["screenshots"] == [] and report["widths"]["360"]["overflow_px"] is None
    assert report["missing_files"] == 1 and report["timed_out"] and not report["rendered"]
    script = tmp_path / "failure.py"
    script.write_text('print("private-raw-output")')
    (tmp_path / "index.html").write_text("<p>Test</p>")
    reply, = _run(tmp_path, [_call()], source=_replace(SOURCE, sys.executable, script))
    assert reply["result"]["isError"] and "private-raw-output" not in str(reply)


@pytest.mark.skipif(not NODE or not PW or not Path("/usr/bin/chromium").is_file(),
                    reason="set BIRD_PLAYWRIGHT and install Chromium and Node for this integration check")
def test_real_chromium_renders_reports_click_overflow_and_bounded_jpegs(tmp_path):
    from PIL import Image

    # Only this local test shim points the runner at the test installation of Playwright.
    source = _replace(SOURCE, NODE, CHECKER).replace('env = {"PATH":', 'env = {"BIRD_PLAYWRIGHT": ' + repr(PW) + ', "PATH":')
    (tmp_path / "index.html").write_text(
        '<!doctype html><link rel="stylesheet" href="style.css"><body><h1>Herbier</h1>'
        '<button>Identifier</button><script src="app.js"></script></body>')
    (tmp_path / "style.css").write_text("body{min-width:720px}@media(prefers-color-scheme:dark){body{background:#121314;color:white}}")
    (tmp_path / "app.js").write_text(
        "document.querySelector('button').onclick=()=>{throw new Error('confidential-diagnostic')};"
        # Bird's frame stubs fetch before CSP. XHR exercises the actual network policy.
        "const req = new XMLHttpRequest(); req.open('GET','https://private-url.invalid/demo'); req.send();")
    reply, = _run(tmp_path, [_call()], source=source, vision=True)
    text, *images = reply["result"]["content"]
    report = json.loads(text["text"])
    assert report["rendered"] and not report["timed_out"] and report["remaining"] == 2
    assert report["widths"]["360"]["overflow_px"] > 0 and report["widths"]["1280"]["overflow_px"] == 0
    assert report["clicks"]["clicked"] == report["clicks"]["errors"] == 1 and report["errors_total"] >= 1
    assert report["csp_total"] + report["network_blocked"] > 0
    assert "confidential" not in text["text"] and "private-url" not in text["text"]
    assert [(s["width"], s["scheme"]) for s in report["screenshots"]] == [(360, "light"), (360, "dark"), (1280, "light")]
    assert len(images) == 3
    for block, width in zip(images, (360, 360, 640), strict=True):
        assert block["type"] == "image" and block["mimeType"] == "image/jpeg"
        data = base64.b64decode(block["data"], validate=True)
        assert len(data) <= preview.JPEG_BYTES
        with Image.open(io.BytesIO(data)) as img:
            assert img.format == "JPEG" and img.width == width
            img.verify()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["app.js", "index.html", "style.css"]


@pytest.mark.skipif(not PW or not NODE or not shutil.which("chromium"), reason="requires Chromium and Playwright")
@pytest.mark.parametrize("button,appears,expected", [
    ("Afficher", "Chêne", "passed"), ("Inerte", "Chêne", "failed"), ("Afficher", "Herbier", "inconclusive"),
])
def test_real_chromium_distinguishes_inert_click_from_new_and_already_present_text(tmp_path, button, appears, expected):
    source = _replace(SOURCE, NODE, CHECKER).replace('env = {"PATH":', 'env = {"BIRD_PLAYWRIGHT": ' + repr(PW) + ', "PATH":')
    (tmp_path / "index.html").write_text(
        '<h1>Herbier</h1><input id="plant"><button>Afficher</button><button>Inerte</button><output></output>'
        '<script>document.querySelector("button").onclick = () => {'
        'document.querySelector("output").textContent = document.querySelector("input").value}</script>')
    steps = [{"do": "type", "target": "#plant", "text": "Chêne"}, {"do": "click", "target": button}]
    reply, = _run(tmp_path, [_call(flow={"steps": steps, "appears": appears})], source=source)
    metrics = json.loads(reply["result"]["content"][0]["text"])
    assert metrics["flow"] == expected
    assert metrics["clicks"]["tried"] == 0 and not metrics["clicks"]["errors"]
    assert not any(word in str(reply) for word in ("#plant", "Herbier", "Chêne", "Afficher"))


@pytest.mark.parametrize("flow", [
    {}, None, {"steps": [], "appears": "X"}, {"steps": [{"do": "click", "target": "OK"}] * 5, "appears": "X"},
    {"steps": [{"do": "press", "key": "Ctrl+A"}], "appears": "X"},
    {"steps": [{"do": "click", "target": "https://private.invalid"}], "appears": "X"},
    {"steps": [{"do": "type", "target": "OK", "text": "x", "js": "void 0"}], "appears": "X"},
    {"steps": [{"do": "click", "target": 1}], "appears": "X"},
    {"steps": [{"do": "press", "key": "Enter"}], "appears": "x" * 81},
    {"steps": [{"do": "navigate", "target": "X"}], "appears": "OK"},
])
def test_flow_is_fixed_data_not_an_open_browser_protocol(flow):
    with pytest.raises(ValueError):
        preview.flow_checks(flow)


@pytest.mark.parametrize("field,value", [("ran", False), ("name", "unexpected"), ("timeout", True), ("pass", 1)])
def test_incomplete_flow_receipts_do_not_confirm_the_action(field, value):
    before = {"name": "before", "ran": True, "pass": True}
    after = {**before, "name": "after", "facts": {"text_changed": True}}
    assert preview.flow_status([before, after]) == "passed"
    assert preview.flow_status([before, {**after, field: value}]) == "unverified"
    assert preview.flow_status([after, before]) == "unverified"
    assert preview.flow_status([before, {**after, "facts": {}}]) == "inconclusive"
    assert preview.flow_status([before]) == "unverified"
