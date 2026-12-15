"""Bird Runner v6's page check (deploy/runner/runner.py ``POST /v1/check-page``, check_page.cjs): a page of the code
canvas run in headless Chromium inside the session's sandbox. The service is started for real on a local port with
this machine's Chromium and playwright-core (the image carries Debian's chromium and the pinned playwright-core);
the tests skip when neither is here. What they hold: the page is built and framed as the preview does it (Bird's
bundler, FRAME_CSP), the browser has no network at all, Bird's own three.js resolves, a page cannot read another
session's files, an endless page is stopped within the check's ceiling and leaves no process behind."""

from __future__ import annotations

import json
import os
import random
import runpy
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest

from birds.canvas import pagecheck
from birds.web.canvas_web import FRAME_CSP, FRAME_HTML
from tests.runner_workdir import runner_workdir

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "test-token-0123456789abcdefgh"
UID_BASE = 300000 + random.randrange(0, 40) * 1000  # this module's sessions only (other runners may run on the host)


def _find(*paths: str) -> str | None:
    return next((p for p in paths if p and os.path.exists(p)), None)


CHROMIUM = _find(os.environ.get("BIRD_TEST_CHROMIUM", ""), "/usr/bin/chromium",
                 "/opt/pw-browsers/chromium_headless_shell-1243/chrome-headless-shell-linux64/chrome-headless-shell")  # fmt: skip
PLAYWRIGHT = _find(os.environ.get("BIRD_TEST_PLAYWRIGHT", ""), str(ROOT / "deploy/runner/node_modules/playwright-core"),
                   "/opt/node-tools/node_modules/playwright-core", "/usr/lib/node_modules/playwright-core")  # fmt: skip
NODE = shutil.which("node")
needs_browser = pytest.mark.skipif(not (CHROMIUM and PLAYWRIGHT and NODE), reason="no Chromium / playwright-core here")


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start(**env_extra) -> tuple[subprocess.Popen, str, Path]:
    # Without a private /tmp mount, the runner puts Chromium under <work>/<32-hex>/.bird_check_tmp.
    # Keep the random name but omit the prefix. Even /tmp/xxxxxxxx uses all 107 bytes once
    # Chromium appends /org.chromium.Chromium.XXXXXX/SingletonSocket on Linux.
    work = runner_workdir("")
    port = _port()
    env = {"PATH": os.environ.get("PATH", ""), "RUNNER_TOKEN": TOKEN, "RUNNER_WORK": str(work), "PORT": str(port),
           "RUNNER_CONCURRENCY": "3", "RUNNER_UID_BASE": str(UID_BASE), "RUNNER_UID_POOL": "1000",
           "RUNNER_CHROMIUM": CHROMIUM or "/nonexistent", "RUNNER_PLAYWRIGHT": PLAYWRIGHT or "/nonexistent",
           **env_extra}  # fmt: skip
    p = subprocess.Popen([sys.executable, "-I", str(ROOT / "deploy/runner/runner.py")], env=env, start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # fmt: skip
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(url + "/healthz", timeout=1).status_code == 200:
                return p, url, work
        except httpx.HTTPError:
            time.sleep(0.1)
    stop(p, work)
    pytest.skip("the runner did not start here")


def stop(p, work):
    # The runner starts a warm-up Chromium in the background. Stop only this fixture's
    # own process group so a short test does not leave that browser running.
    try:
        os.killpg(p.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    p.wait()
    shutil.rmtree(work, ignore_errors=True)


@pytest.fixture(scope="module")
def service():
    if not (CHROMIUM and PLAYWRIGHT and NODE):
        pytest.skip("no Chromium / playwright-core here")
    p, url, work = start()
    if not httpx.get(url + "/healthz", timeout=5).json().get("browser"):
        stop(p, work)
        pytest.skip("the runner found no browser here")
    yield url, work
    stop(p, work)


def body(files, session, *, csp=FRAME_CSP, timeout=15, **kw) -> dict:
    files = [{"name": n, "text": t} for n, t in files.items()]
    return {"session": session, "doc": {"kind": "code", "code": {"files": files}}, "bundler": pagecheck.bundler(),
            "frame": {"html": FRAME_HTML, "csp": csp}, "widths": [360, 1280], "shot": 0, "timeout": timeout, **kw}


def check(url, b, token=TOKEN) -> httpx.Response:
    return httpx.post(url + "/v1/check-page", json=b, headers={"Authorization": f"Bearer {token}"}, timeout=40)


def page(html: str, **more: str) -> dict:
    return {"index.html": html, **more}


OK = page("<!doctype html><html lang=fr><head><meta name=viewport content='width=device-width'></head><body>"
          "<h1>Bonjour</h1><button id=b>Go</button><script src=app.js></script></body></html>",
          **{"app.js": "document.getElementById('b').onclick = () => document.body.append('ok');"})  # fmt: skip


# ---------------------------------------------------------------- the service


@needs_browser
def test_warm_browser_closes_cleanly_before_its_watchdog(monkeypatch, capsys):
    # A healthy HTTP endpoint did not mean the boot-time --dump-dom process had exited.
    # Run the real warm-up without the server so its normal exit is observable.
    monkeypatch.setenv("RUNNER_CHROMIUM", CHROMIUM)
    monkeypatch.setenv("RUNNER_PLAYWRIGHT", PLAYWRIGHT)
    runner = runpy.run_path(str(ROOT / "deploy/runner/runner.py"))
    assert runner["warm_browser"]() is True
    assert "Chromium warm-up completed in " in capsys.readouterr().err


def test_health_offers_the_browser(service):
    url, _ = service
    h = httpx.get(url + "/healthz", timeout=5).json()
    assert h["version"] >= 7 and h["browser"] is True and h["check"]["shots"] is True
    assert h["check"]["max_s"] <= 15 and {360, 1280} <= set(h["check"]["widths"]) and h["check"]["three"] == "0.187.0"


def test_token_and_input_are_checked(service):
    url, _ = service
    assert check(url, body(OK, "tok"), token="nope").status_code == 401
    assert httpx.post(url + "/v1/check-page", json=body(OK, "tok"), timeout=5).status_code == 401
    for bad in ({"widths": [999]}, {"shot": 77}, {"frame": "x"}, {"bundler": {"evil.js": "x"}},
                {"doc": {"kind": "code", "code": {"files": []}}},
                {"doc": {"kind": "code", "code": {"files": [{"name": "../x.html", "text": ""}]}}}):  # fmt: skip
        assert check(url, {**body(OK, "tok"), **bad}).status_code == 400, bad


def test_a_good_page_renders_at_both_widths(service):
    url, _ = service
    r = check(url, {**body(OK, "good"), "shot": 1280})
    out = r.json()
    assert r.status_code == 200 and out["ok"] and out["rendered"], out
    assert out["errors"] == [] and out["errors_total"] == 0
    assert set(out["widths"]) == {"360", "1280"} and out["widths"]["360"]["overflow_px"] == 0
    assert out["clicks"]["tried"] >= 1 and out["clicks"]["errors"] == 0
    assert out["shot"]["png"] and len(out["shot"]["png"]) < 300_000 and out["three"] == "0.187.0"
    assert out["duration_ms"] < 15_000
    c = pagecheck.parse(out)
    assert c.ok and c.card()["status"] == "verified"


DARK = page("<!doctype html><html lang=fr><head><meta name=viewport content='width=device-width'><style>"
            "body{font:18px system-ui;margin:0;padding:24px;background:#fff;color:#111}"
            "@media (prefers-color-scheme: dark){body{background:#0b0b10}}"
            ".noise{height:900px;background:repeating-linear-gradient(45deg,#e33 0 7px,#3a3 7px 13px,#33e 13px 21px)}"
            "</style></head><body><h1>Clair et sombre</h1><p>Texte</p><div class=noise></div></body></html>")  # fmt: skip


def test_screenshots_for_the_model_light_and_dark_beside_the_output(service):
    # v7: one JPEG per width asked, and the dark one at the narrowest width when it differs; the pictures travel in
    # a file beside the checker's input, so a page whose screenshots pass the 64 000 characters of stdout still
    # gives a whole report (before: the report was cut and the check « failed »)
    url, work = service
    out = check(url, {**body(DARK, "shots"), "shot": 1280, "shots": [360, 1280], "dark": True}).json()
    assert out["ok"] and out["rendered"], out
    got = {(s["width"], s["scheme"]) for s in out["shots"]}
    assert got == {(360, "light"), (1280, "light"), (360, "dark")}, got
    assert sum(len(s["jpeg"]) for s in out["shots"]) > 64_000 and out["shot"]["png"]
    import base64

    for s in out["shots"]:
        raw = base64.b64decode(s["jpeg"])
        assert raw[:3] == b"\xff\xd8\xff" and len(raw) <= 160_000
    c = pagecheck.parse(out)
    assert [(s.width, s.scheme) for s in c.shots] == [(360, "light"), (360, "dark"), (1280, "light")]
    assert 0 < c.timing_ms["launch"] < out["duration_ms"]
    assert 0 < c.timing_ms["capture"] < out["duration_ms"]
    assert not list(work.rglob(".bird_check_images.json"))  # nothing left in the session
    # a client of v6 asks for none: none comes, the rest is the same
    old = check(url, body(DARK, "shots")).json()
    assert old["ok"] and old["shots"] == [] and old["shot"] is None
    # same page, no dark rule: the dark screenshot is left out (identical to the light one)
    plain = check(url, {**body(OK, "shots2"), "shots": [360], "dark": True}).json()
    assert [(s["width"], s["scheme"]) for s in plain["shots"]] == [(360, "light")]
    for bad in ({"shots": [999]}, {"shots": [768]}, {"shots": "360"}, {"dark": "yes"}):
        assert check(url, {**body(OK, "tok"), **bad}).status_code == 400, bad


def test_errors_come_with_file_and_line_clicks_and_overflow(service):
    url, _ = service
    bad = page("<!doctype html><html><body><div style='width:900px'>large</div><button id=b>Go</button>"
               "<script src=app.js></script><script src=click.js></script></body></html>",
               **{"app.js": "const x = 1;\nfoo();\n",
                  "click.js": "document.getElementById('b').addEventListener('click', () => { nope.boom(); });"})  # fmt: skip
    out = check(url, body(bad, "bad")).json()
    assert out["ok"] and out["rendered"]
    load = [e for e in out["errors"] if e["phase"] == "load"]
    click = [e for e in out["errors"] if e["phase"] == "click"]
    assert load and load[0]["file"] == "app.js" and load[0]["line"] == 2 and "foo" in load[0]["text"]
    assert click and click[0]["file"] == "click.js" and "nope" in click[0]["text"]
    assert out["widths"]["360"]["overflow_px"] > 400 and out["clicks"]["errors"] >= 1
    assert len(out["errors"]) <= 5
    lines = pagecheck.parse(out).problems()
    assert any("app.js line 2" in x for x in lines) and any("wider than the screen" in x for x in lines)


def test_the_preview_s_csp_is_the_one_applied(service):
    url, _ = service
    img = page("<!doctype html><body><h1>Image</h1><img src='https://example.com/x.png'></body>")
    out = check(url, body(img, "csp")).json()
    assert any("example.com" in x for x in out["csp_blocked"]), out
    # the same page with a permissive policy: the browser asks, and the request is refused by the network rules
    out = check(url, body(img, "csp", csp="default-src * data: blob: 'unsafe-inline'; sandbox allow-scripts allow-forms")).json()
    assert out["csp_blocked"] == [] and any("example.com" in x for x in out["network_blocked"]), out
    assert out["errors_total"] == 0, out  # a refused request is not an error of the page's JavaScript


def test_bird_s_own_three_js_resolves_without_network(service):
    url, _ = service
    three = page("<!doctype html><body style='margin:0'><script type=module>\n"
                 "import * as THREE from 'three';\n"
                 "import { OrbitControls } from 'three/addons/controls/OrbitControls.js';\n"
                 "const r = new THREE.WebGLRenderer(); r.setSize(innerWidth, innerHeight);\n"
                 "document.body.appendChild(r.domElement);\n"
                 "const s = new THREE.Scene(); s.background = new THREE.Color(0x223344);\n"
                 "const c = new THREE.PerspectiveCamera(60, innerWidth / innerHeight, .1, 100); c.position.z = 3;\n"
                 "new OrbitControls(c, r.domElement);\n"
                 "s.add(new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshNormalMaterial())); r.render(s, c);\n"
                 "</script></body>")  # fmt: skip
    out = check(url, body(three, "three")).json()
    assert out["ok"] and out["rendered"] and out["errors"] == [], out
    assert out["vendor_missing"] == [] and out["network_blocked"] == []


class _Listener:
    """A TCP port on this machine that counts every connection made to it (the browser must make none)."""

    def __init__(self):
        self.sock = socket.socket()
        self.sock.bind(("0.0.0.0", 0))
        self.sock.listen(16)
        self.sock.settimeout(0.2)
        self.port, self.hits, self.stop = self.sock.getsockname()[1], 0, False
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while not self.stop:
            try:
                c, _ = self.sock.accept()
            except OSError:
                continue
            self.hits += 1
            c.close()

    def close(self):
        self.stop = True
        self.sock.close()


def _host_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def test_the_browser_has_no_network_even_when_the_page_s_policy_allows_everything(service):
    url, _ = service
    lis = _Listener()
    runner_port = url.rsplit(":", 1)[1]
    try:
        targets = [f"127.0.0.1:{lis.port}", f"{_host_ip()}:{lis.port}", f"localhost:{lis.port}"]
        js = "\n".join(
            f"fetch('http://{t}/f').catch(() => 0); fetch('https://{t}/f').catch(() => 0);"
            f"new Image().src = 'http://{t}/i'; try {{ new WebSocket('ws://{t}/w'); }} catch (e) {{}}"
            f"navigator.sendBeacon && navigator.sendBeacon('http://{t}/b', 'x');"
            for t in targets
        )  # fmt: skip
        js += (f"\nfetch('http://127.0.0.1:{runner_port}/healthz').then(r => r.text())"
               ".then(t => { throw new Error('REACHED ' + t); }).catch(e => { if (/REACHED/.test(e.message)) throw e; });"
               f"\nsetTimeout(() => {{ location.href = 'http://127.0.0.1:{lis.port}/nav'; }}, 200);")  # fmt: skip
        hostile = page("<!doctype html><body><h1>Réseau</h1><script src=net.js></script></body>", **{"net.js": js})
        out = check(url, body(hostile, "net", csp="default-src * 'unsafe-inline' 'unsafe-eval' data: blob: ws: wss:; "
                                                  "sandbox allow-scripts allow-forms allow-top-navigation")).json()  # fmt: skip
        time.sleep(0.5)
        assert lis.hits == 0, "the browser reached this machine"
        assert out["ok"] and not any("REACHED" in e["text"] for e in out["errors"]), out
        assert out["network_blocked"], "the requests were seen and refused by the check's own network rules"
    finally:
        lis.close()


def _exec(url, session, code):
    return httpx.post(url + "/v1/exec", json={"session": session, "kind": "shell", "code": code},
                      headers={"Authorization": f"Bearer {TOKEN}"}, timeout=30).json()  # fmt: skip


def test_a_page_cannot_read_another_session_s_files(service):
    url, work = service
    secret = "SECRET-" + os.urandom(8).hex()
    r = _exec(url, "victim", f"echo {secret} > secret.txt; pwd")
    assert r["ok"]
    victim = next(d for d in work.iterdir() if (d / "secret.txt").exists())
    paths = [victim / "secret.txt", Path("/proc/self/environ"), work, Path("/etc/passwd")]
    js = "const leak = (t) => { if (t) throw new Error('LEAK ' + t.slice(0, 200)); };\n" + "\n".join(
        f"fetch('file://{p}').then(r => r.text()).then(leak).catch(e => {{ if (/LEAK/.test(e.message)) throw e; }});"
        f"(() => {{ const x = new XMLHttpRequest(); try {{ x.open('GET', 'file://{p}', false); x.send(); leak(x.responseText); }}"
        " catch (e) { if (/LEAK/.test(e.message)) throw e; } })();"
        for p in paths
    ) + f"\nconst f = document.createElement('iframe'); f.src = 'file://{victim}/secret.txt'; document.body.append(f);" \
        "\nsetTimeout(() => { try { leak(f.contentDocument.body.textContent); } catch (e) { if (/LEAK/.test(e.message)) throw e; } }, 300);" \
        f"\nsetTimeout(() => {{ location.href = 'file://{victim}/secret.txt'; }}, 600);"  # fmt: skip
    attacker = page("<!doctype html><body><h1>Lecture</h1><script src=read.js></script></body>", **{"read.js": js})
    for csp in (FRAME_CSP, "default-src * file: 'unsafe-inline'; sandbox allow-scripts allow-same-origin"):
        raw = check(url, {**body(attacker, "attacker", csp=csp), "shot": 1280}).text
        for needle in (secret, "LEAK", "root:x:0"):
            at = raw.find(needle)
            assert at < 0, raw[max(0, at - 400): at + 80]
        assert "RUNNER_TOKEN" not in raw and TOKEN not in raw


def _session_processes() -> list[int]:
    out = []
    for p in Path("/proc").iterdir():
        if not p.name.isdigit():
            continue
        try:
            uid = next(int(x.split()[1]) for x in (p / "status").read_text().splitlines() if x.startswith("Uid:"))
        except (OSError, StopIteration, ValueError):
            continue
        if UID_BASE <= uid < UID_BASE + 1000:
            out.append(int(p.name))
    return out


def test_an_endless_page_is_stopped_within_the_ceiling_and_leaves_nothing(service):
    url, _ = service
    loop = page("<!doctype html><body><h1>x</h1><script>while (true) {}</script></body>")
    t = time.monotonic()
    out = check(url, body(loop, "loop")).json()
    took = time.monotonic() - t
    assert out["ok"] and out["timed_out"] and took < 17, (took, out)
    c = pagecheck.parse(out)
    assert not c.ok and "check timed out" in c.problems()[0]
    for _ in range(30):
        if not _session_processes():
            break
        time.sleep(0.2)
    assert _session_processes() == []


def test_checks_are_rate_limited_per_session(service):
    url, _ = service
    tiny = page("<!doctype html><body><h1>x</h1></body>")
    # 12 a minute since v10 (8 before): a turn's page check and its acceptance run are two checks, and the end gate's
    codes = [check(url, {**body(tiny, "rate", timeout=4), "clicks": False}).status_code for _ in range(13)]
    assert codes[:12] == [200] * 12 and codes[12] == 429


# ---------------------------------------------------------------- runners without a browser, or out of time


@pytest.mark.skipif(not NODE, reason="no node here")
def test_a_runner_without_a_browser_says_so():
    p, url, work = start(RUNNER_CHROMIUM="/nonexistent/chromium")
    try:
        assert httpx.get(url + "/healthz", timeout=5).json()["browser"] is False
        r = check(url, body(OK, "nob"))
        assert r.status_code == 503 and r.json()["error"] == "no_browser"
    finally:
        stop(p, work)


@needs_browser
def test_checks_count_in_the_session_s_computing_time():
    p, url, work = start(RUNNER_SESSION_RUN_S="2")
    try:
        first = check(url, body(OK, "quota"))
        assert first.status_code == 200
        r = check(url, body(OK, "quota"))
        assert r.status_code == 429 and r.json()["error"] == "session_quota"
    finally:
        stop(p, work)


def test_the_runner_s_copy_of_three_js_is_bird_s():
    r = subprocess.run([sys.executable, str(ROOT / "scripts/runner_web.py"), "--check"], capture_output=True,
                       text=True, cwd=ROOT, timeout=60)  # fmt: skip
    assert r.returncode == 0, r.stdout + r.stderr
    js = json.dumps(sorted(p.name for p in (ROOT / "deploy/runner/web/vendor/three").iterdir()))
    assert "manifest.js" in js and "three.module.min.js" in js
