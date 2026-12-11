"""Bird Runner v9's look at a site (deploy/runner/runner.py ``POST /v1/look-site``, look_site.cjs): a public page Bird's
server fetched and made inert (birds/harness/tools/site.py) drawn by headless Chromium inside the session's sandbox,
at 360 and 1280 px, with its design measured. Started for real on a local port with this machine's Chromium and
playwright-core, like tests/test_runner_check.py; skipped when neither is here. What they hold: the browser has no
network at all (not even the address the page names, nor this machine), the page's scripts never run, the facts and
screenshots come back measured, the input is checked and the looks are counted with the page checks."""

from __future__ import annotations

import base64
import io
import time

import httpx
import pytest

from birds.harness.tools import site
from tests.test_runner_check import CHROMIUM, NODE, PLAYWRIGHT, TOKEN, _host_ip, _Listener, start, stop


@pytest.fixture(scope="module")
def service():
    if not (CHROMIUM and PLAYWRIGHT and NODE):
        pytest.skip("no Chromium / playwright-core here")
    p, url, work = start()
    if not httpx.get(url + "/healthz", timeout=5).json().get("look"):
        stop(p, work)
        pytest.skip("the runner found no browser here")
    yield url, work
    stop(p, work)


def look(url, b, token=TOKEN) -> httpx.Response:
    return httpx.post(url + "/v1/look-site", json=b, headers={"Authorization": f"Bearer {token}"}, timeout=40)


SITE = """<!doctype html><html lang=fr><head><title>Atelier Nord</title><meta name=viewport content="width=device-width">
<style>
:root{--ink:#0a2540;--accent:#635bff}
body{margin:0;background:#ffffff;color:var(--ink);font:16px/1.6 Georgia, serif}
header{position:sticky;top:0;display:flex;justify-content:space-between;padding:16px 32px;background:#ffffff}
nav a{margin-left:24px;color:var(--ink)}
.hero{padding:96px 32px;background:#f6f9fc}
h1{font:700 56px/1.1 Helvetica, Arial, sans-serif;margin:0 0 24px}
h2{font:700 32px/1.2 Helvetica, Arial, sans-serif}
.btn{display:inline-block;padding:12px 24px;border-radius:999px;background:var(--accent);color:#fff}
.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:24px;max-width:1080px;margin:0 auto;padding:48px 32px}
.card{padding:24px;border-radius:8px;border:1px solid #e3e8ee;box-shadow:0 2px 8px rgba(0,0,0,.08)}
footer{padding:32px;background:#0a2540;color:#fff}
@media (max-width:600px){.grid{grid-template-columns:1fr}}
</style></head><body>
<header><strong>Atelier Nord</strong><nav><a href="/a">Offres</a><a href="/b">Studio</a><a href="/c">Contact</a></nav></header>
<section class="hero"><h1>Des meubles pensés pour durer</h1><a class="btn" href="/go">Découvrir</a></section>
<section class="grid"><div class="card"><h2>Bois</h2><p>Chêne français.</p></div><div class="card"><h2>Lin</h2>
<p>Tissé en Normandie.</p></div><div class="card"><h2>Acier</h2><p>Recyclé.</p></div></section>
<footer>© Atelier Nord</footer></body></html>"""


def test_health_offers_the_look(service):
    url, _ = service
    h = httpx.get(url + "/healthz", timeout=5).json()
    assert h["version"] >= 9 and h["look"] is True


def test_token_and_input_are_checked(service):
    url, _ = service
    good = {"session": "tok", "html": SITE}
    assert look(url, good, token="nope").status_code == 401
    for bad in ({"html": ""}, {"html": 3}, {"widths": [999]}, {"html": "x" * 3_600_000}, {"quality": "max"}):
        assert look(url, {**good, **bad}).status_code in (400, 413), bad


def test_a_site_is_drawn_at_both_widths_and_its_design_measured(service):
    url, _ = service
    r = look(url, {"session": "good", "html": SITE, "widths": [360, 1280], "timeout": 15})
    out = r.json()
    assert r.status_code == 200 and out["ok"], out
    assert set(out["shots"]) >= {"360", "1280"}
    from PIL import Image

    img = Image.open(io.BytesIO(base64.b64decode(out["shots"]["1280"])))
    assert img.width == 1280 and img.format == "JPEG"
    assert out["widths"]["360"]["overflow_px"] <= 1  # the grid stacks on a phone
    f = site.facts_from_runner(out["facts"])
    hexes = {p["hex"]: p["role"] for p in f["palette"]}
    assert hexes.get("#ffffff") == "background" and hexes.get("#0a2540") == "text"
    assert hexes.get("#635bff") == "accent"
    assert f["heading_font"] == "Helvetica" and f["body_font"] == "Georgia"
    assert 56 in f["scale"] and 32 in f["scale"] and f["body_size"] == 16
    assert "pill" in f["radius"] and "8" in f["radius"]
    lay = f["layout"]
    assert lay["header"] and lay["sticky"] and lay["nav"] and lay["hero"] and lay["footer"] and lay["columns"] == 3
    assert f["components"]["cards"] >= 3 and f["components"]["buttons"] >= 1
    assert f["title"] == "Atelier Nord" and f["headings"][0] == "Des meubles pensés pour durer"


def test_the_site_s_scripts_never_run_and_the_browser_has_no_network(service):
    url, _ = service
    lis = _Listener()
    runner_port = url.rsplit(":", 1)[1]
    try:
        targets = [f"127.0.0.1:{lis.port}", f"{_host_ip()}:{lis.port}", f"localhost:{lis.port}"]
        tags = "".join(f'<img src="http://{t}/i.png"><link rel=stylesheet href="http://{t}/s.css">'
                       f'<div style="background:url(http://{t}/bg.png)">x</div>' for t in targets)  # fmt: skip
        hostile = (f"<!doctype html><html><head><style>@import url('http://127.0.0.1:{lis.port}/imp.css');"
                   f"@font-face{{font-family:X;src:url(http://127.0.0.1:{lis.port}/f.woff2)}}"
                   "body{font-family:X;background:#fff;color:#111}</style></head><body><h1 id=h>Avant</h1>"
                   f"<script>document.getElementById('h').textContent='SCRIPT';"
                   f"fetch('http://127.0.0.1:{runner_port}/healthz')</script>"
                   f"<img src=x onerror=\"document.body.dataset.x='ONERROR'\">{tags}"
                   f"<meta http-equiv=refresh content='0;url=http://127.0.0.1:{lis.port}/nav'></body></html>")  # fmt: skip
        out = look(url, {"session": "net", "html": hostile}).json()
        time.sleep(0.5)
        assert lis.hits == 0, "the browser reached this machine"
        assert out["ok"], out
        assert out["facts"]["headings"][0] == "Avant", "the page's script ran"
        assert out["blocked"] >= 1, "the requests were seen and refused by the look's own network rules"
    finally:
        lis.close()


def test_looks_are_counted_with_the_page_checks(service):
    url, _ = service
    tiny = "<!doctype html><body style='background:#fff'><h1>x</h1></body>"
    codes = [look(url, {"session": "rate", "html": tiny, "widths": [360], "timeout": 4}).status_code for _ in range(13)]
    assert codes[:12] == [200] * 12 and codes[12] == 429  # 12 a minute since runner v10 (tests/test_runner_check.py)


@pytest.mark.skipif(not NODE, reason="no node here")
def test_a_runner_without_a_browser_says_so():
    p, url, work = start(RUNNER_CHROMIUM="/nonexistent/chromium")
    try:
        assert httpx.get(url + "/healthz", timeout=5).json()["look"] is False
        r = look(url, {"session": "nob", "html": SITE})
        assert r.status_code == 503 and r.json()["error"] == "no_browser"
    finally:
        stop(p, work)
