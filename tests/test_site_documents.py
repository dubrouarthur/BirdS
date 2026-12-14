"""The « Bird Documents » site page: FR and EN, strict CSP, only allowed figures, no price, linked everywhere.

The code sample is the API contract (docs/API.md, POST /api/v1/documents/extract): the response shown is the test
fixture, word for word, and that fixture is the API's recorded output on the test invoice of tests/api_helpers.py. When
the API is in the tree, the page's own request is replayed through the real harness and compared, so the page cannot
drift from what the API returns.
"""

from __future__ import annotations

import html as h
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
FIXTURE = ROOT / "tests" / "fixtures" / "documents_extract_facture.json"
DOCS = {"fr": SITE / "documents.html", "en": SITE / "en" / "documents.html"}
PAGES = sorted(SITE.glob("*.html")) + sorted((SITE / "en").glob("*.html"))


def text(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def words(page: str) -> str:
    """Visible text, code samples left out (they hold test data, not claims)."""
    body = page[page.index("<body") :]
    body = re.sub(r"<pre\b.*?</pre>", " ", body, flags=re.S)
    body = re.sub(r'<figure class="docs-card.*?</figure>', " ", body, flags=re.S)
    body = re.sub(r"<svg\b.*?</svg>", " ", body, flags=re.S)
    return h.unescape(re.sub(r"<[^>]+>", " ", body))


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_page_exists_with_its_outline(lang):
    page = text(DOCS[lang])
    assert f'<html lang="{lang}">' in page
    assert re.search(r'<h1 class="display" id="page-h">Bird Documents</h1>', page)
    eyebrow = "Accès anticipé · sur invitation" if lang == "fr" else "Early access · by invitation"
    assert eyebrow in page
    assert ("Conçu en France." if lang == "fr" else "Designed in France.") in page
    for anchor in (["api", "honnete", "harnais", "exemple", "acces"] if lang == "fr"
                   else ["api", "honest", "harness", "example", "access"]):  # fmt: skip
        assert f'id="{anchor}"' in page, anchor
    assert page.count('data-app="#api"') == 3  # hero, access section, final call: the app's API console
    assert 'hreflang="fr" href="/documents"' in page and 'hreflang="en" href="/en/documents"' in page


def test_both_languages_share_the_same_structure():
    def shape(p):
        return re.findall(r"<(section|article|figure|pre|h[1-3]|li)\b", text(p))

    assert shape(DOCS["fr"]) == shape(DOCS["en"])


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_code_sample_is_the_api_contract(lang):
    page = text(DOCS[lang])
    pres = re.findall(r"<pre [^>]*><code>(.*?)</code></pre>", page, re.S)
    assert len(pres) == 2
    req, res = (h.unescape(p) for p in pres)
    assert req.startswith("curl https://www.askbird.io/api/v1/documents/extract \\")  # the real address (02/12)
    assert '-H "Authorization: Bearer $BIRD_API_KEY"' in req and '"Content-Type: application/json"' in req
    body = re.search(r"-d '(.*)'$", req, re.S).group(1)
    body = body.replace("'\"$(base64 < facture.pdf | tr -d '\\n')\"'", "B64")
    sent = json.loads(body)
    assert sent["files"] == [{"name": "facture.pdf", "data": "B64"}]
    assert sent["schema"]["required"] == ["numero", "total_ttc", "date_echeance"]
    shown = json.loads(res)
    assert shown == json.loads(text(FIXTURE))
    assert shown["object"] == "document.extract" and shown["documents"][0]["coverage"] == "complete"
    assert set(shown["data"]) == set(sent["schema"]["properties"])
    for pointer, cites in shown["citations"].items():  # every citation has its page; a kept value is verified
        key = pointer.lstrip("/")
        assert key in shown["data"] and all(c["page"] for c in cites)
        verified = all(c["verified"] for c in cites)
        assert verified == (pointer not in shown["unverified"])
        assert (shown["data"][key] is None) == (not verified)  # strict: an unverified value is set aside
    for pointer in shown["missing"]:  # a required value not found stays null, never invented
        assert shown["data"][pointer.lstrip("/")] is None and pointer not in shown["citations"]
    assert shown["unverified"] and shown["missing"]  # the sample shows both, not only the happy path


def _page_request(lang: str = "fr") -> dict:
    req = h.unescape(re.findall(r"<pre [^>]*><code>(.*?)</code></pre>", text(DOCS[lang]), re.S)[0])
    body = re.search(r"-d '(.*)'$", req, re.S).group(1)
    return json.loads(body.replace("'\"$(base64 < facture.pdf | tr -d '\\n')\"'", "B64"))


def test_sample_is_the_recorded_api_output_on_the_test_invoice():
    """One source of truth: the page's request, sent to the real API (HarnessBackend, scripted model, no network) on the
    test invoice of tests/api_helpers.py, returns the fixture shown on the page. Skipped while the API is not in the
    tree (this site branch alone)."""
    pytest.importorskip("fastapi")
    helpers = pytest.importorskip("api_helpers", reason="Bird API not in this tree")
    from fastapi.testclient import TestClient

    from birds.harness.llm import FakeClient
    from birds.web.backends import HarnessBackend

    class _Tok:
        def apply_chat_template(self, messages, tools=None, **_):
            return json.dumps({"tools": [t["function"]["name"] for t in tools or []], "messages": messages})

    sent = _page_request()
    for lang in ("fr", "en"):
        assert _page_request(lang) == sent
    # The model's turn, scripted: read the file, then answer with three citations (the IBAN quote is not on page 3).
    read = "<tool_call>\n<function=read_file>\n<parameter=path>\nfacture.pdf\n</parameter>\n</function>\n</tool_call>"
    answer = json.dumps(
        {
            "data": {"numero": "F-2026-042", "total_ttc": 1240.0, "iban": "FR76 9999 0000", "date_echeance": None},
            "citations": {
                "/numero": [{"file": "facture.pdf", "page": 1, "quote": "FACTURE F-2026-042"}],
                "/total_ttc": [{"file": "facture.pdf", "page": 2, "quote": "Total TTC 1 240,00 EUR"}],
                "/iban": [{"file": "facture.pdf", "page": 3, "quote": "IBAN FR76 9999 0000"}],
            },
        }
    )
    app, key = helpers.make_app(HarnessBackend(FakeClient([read, answer]), _Tok()))
    body = {**sent, "reasoning": "colibri"}
    body["files"] = [{"name": "facture.pdf", "data": helpers.b64(helpers.text_pdf(helpers.INVOICE))}]
    with TestClient(app) as c:
        r = c.post("/api/v1/documents/extract", json=body, headers=helpers.auth(key))
    assert r.status_code == 200, r.text
    out = r.json()
    assert out.pop("id").startswith("ext_")
    for k in ("reasoning", "usage", "credits"):  # left out of the page: no token or credit figures
        out.pop(k, None)
    expected = json.loads(text(FIXTURE))
    expected.pop("id")
    assert out == expected


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_only_allowed_figures_no_price_no_forbidden_words(lang):
    w = words(text(DOCS[lang]))
    allowed = {"4", "2", "1", "0"}  # « Bird S 4B », the API's address (/api/v1), page weight below
    w = re.sub(r"Cette page pèse.*?cookie\.|This page weighs.*?cookies\.", " ", w, flags=re.S)
    w = w.replace("$BIRD_API_KEY", " ")  # the reference block's header, not a price
    for n in re.findall(r"\d+(?:[.,]\d+)?", w):
        assert n in allowed, n
    assert not re.search(r"€|\$|\beuros?\b|\bEUR\b|\bprix\b|\bprices?\b|gratuit|\bfree\b|/ ?mois|per month", w, re.I)
    assert not re.search(r"\bGPU\b|carte graphique|graphics card|qwen|modèle de base|base model|héberg|hosted|"
                         r"datacenter|centre de données|data cent", w, re.I)  # fmt: skip
    assert not re.search(r"plus rapide|faster|benchmark|précision de|accuracy", w, re.I)
    assert "tarif bêta" in w.lower() or "beta rate" in w.lower()


@pytest.mark.parametrize("page", PAGES, ids=lambda p: str(p.relative_to(SITE)))
def test_linked_from_every_footer_and_menu_and_the_bar_has_api(page):
    s = text(page)
    en = page.parent.name == "en"
    href = "/en/documents" if en else "/documents"
    nav = re.search(r'<nav class="nav".*?</nav>', s, re.S).group(0)
    # one entry per destination: « API » replaces the menu's « Bird Documents » (same page, never listed twice)
    assert len(re.findall(rf'<a href="{href}"', nav)) == 1
    # All six destinations stay accessible. The home bar keeps three primary links beside the Academy.
    links = re.findall(r'<li><a href="(/[^"]+)"', nav)
    if page.name == "index.html":
        assert links == (["/en/training", "/en/energy", href] if en else ["/entrainer", "/energie", href])
        extra = (["/en/approach", "/en/research", "/en/footprint"] if en else ["/demarche", "/recherche", "/empreinte"])
        for path in extra:
            assert f'<li class="nav-extra"><a href="{path}">' in nav
            assert f'<li><a href="{path}">' in s[s.index('<footer class="site-footer">') :]
    else:
        assert len(links) == 6
    assert nav.count("data-academy") == 1
    assert re.search(rf'<li><a href="{href}"( aria-current="page")?>API</a></li>', nav)
    footer = s[s.index('<footer class="site-footer">') :]
    assert f'<a href="{href}">Bird Documents (API)</a>' in footer
    current = re.findall(r'<a href="([^"]+)" aria-current="page"', nav)
    assert (current == [href]) == (page.name == "documents.html")


@pytest.mark.parametrize(("page", "href"), [("index.html", "/documents"), ("en/index.html", "/en/documents")])
def test_home_has_a_short_section_right_after_the_features(page, href):
    s = text(SITE / page)
    sec = re.search(r'<section class="section docs-teaser" id="documents".*?</section>', s, re.S)
    assert sec and s.index('id="fonctions"') < sec.start() < s.index('id="entreprises"')
    assert f'href="{href}"' in sec.group(0)
    body = sec.group(0)
    assert ("Bird API · Bird Documents · Accès anticipé" if page == "index.html"
            else "Bird API · Bird Documents · Early access") in body  # fmt: skip
    # the API put forward (02/12/2026): a drawing (never a screenshot), the promises, a call, the two ways in
    assert '<svg class="api-ill"' in body and 'role="img"' in body and "<img" not in body
    assert body.count("<li>") == 6 and '<pre class="code api-code"' in body and "$BIRD_API_KEY" in body
    assert 'data-app="#api"' in body and f'href="{href}#acc' in body
    assert ("Conçu en France" if page == "index.html" else "Designed in France") in body
    # (the recorded-output card of the home gave way to the drawing and a real call; the page keeps its example)


def test_site_script_deep_links_to_the_api_keys_panel_only_when_the_api_is_open():
    js = text(SITE / "assets" / "site.js")
    block = js[js.index("[data-app") : js.index("// Adresse de contact")]
    assert 'cfg.API_OPEN === true && url.charAt(0) !== "#"' in block and "^#[a-z0-9-]+$" in block
    # On since 02/12/2026 (BIRD_API_ENABLED, pepper and migration 0006 in prod): « Demander l'accès » opens the panel
    assert re.search(r"API_OPEN:\s*true\b", text(SITE / "config.js"))


@pytest.mark.parametrize(("api_open", "try_url", "expected"), [
    (False, "/", "#acces"), (True, "/", "/#reglages-api"), (True, "#essayer", "#acces"),
    (True, "https://app.example.com/?x=1#top", "https://app.example.com/?x=1#reglages-api"),
])  # fmt: skip
def test_request_access_link_in_a_real_script_run(tmp_path, api_open, try_url, expected):
    """site.js run under Node against a tiny DOM stub: the hero link's href for each configuration."""
    import shutil
    import subprocess

    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    harness = tmp_path / "run.js"
    harness.write_text(
        """
const fs = require("fs");
const link = { attrs: { href: "#acces", "data-app": "#reglages-api" },
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; },
  setAttribute(k, v) { this.attrs[k] = String(v); }, removeAttribute(k) { delete this.attrs[k]; } };
const noop = () => {};
const el = new Proxy({}, { get: (t, k) => (k === "classList" ? { add: noop, remove: noop, toggle: noop, contains: () => false }
  : k === "style" ? {} : k === "dataset" ? {} : noop) });
global.window = { BIRD_CONFIG: JSON.parse(process.argv[2]), addEventListener: noop, matchMedia: () => ({ matches: false,
  addEventListener: noop }), scrollY: 0, innerHeight: 800 };
global.localStorage = { getItem: () => null, setItem: noop };
global.matchMedia = window.matchMedia;
global.document = { documentElement: { classList: el.classList, getAttribute: () => null, setAttribute: noop,
  removeAttribute: noop, style: {} }, readyState: "complete",
  querySelectorAll: (sel) => (sel === "[data-app]" ? [link] : []), querySelector: () => null,
  getElementById: () => null, addEventListener: noop, body: el };
try { eval(fs.readFileSync(process.argv[3], "utf8")); } catch (e) { console.error(String(e)); }
setTimeout(() => console.log(link.attrs.href), 0);
""",
        encoding="utf-8",
    )
    cfg = json.dumps({"TRY_URL": try_url, "CONTACT_EMAIL": "", "API_OPEN": api_open})
    out = subprocess.run([node, str(harness), cfg, str(SITE / "assets" / "site.js")], capture_output=True, text=True,
                         timeout=20, check=True)  # fmt: skip
    assert out.stdout.strip().splitlines()[-1] == expected, out.stderr


def test_served_by_the_app_under_a_propos():
    from fastapi.testclient import TestClient

    from birds.web.server import create_app

    c = TestClient(create_app())
    for path in ("/a-propos/documents", "/a-propos/en/documents"):
        r = c.get(path)
        assert r.status_code == 200, path
        assert re.search(r'href="/a-propos/assets/site\.css(\?v=[0-9a-f]+)?"', r.text) and 'href="/assets/' not in r.text
