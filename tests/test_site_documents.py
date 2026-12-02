"""The « Bird Documents » site page: FR and EN, strict CSP, only allowed figures, no price, linked everywhere.

The code sample is the API contract (docs/API.md, POST /api/v1/documents/extract): the response shown is the test
fixture, word for word, so the page cannot drift from what the API returns.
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
    assert page.count('data-app="#reglages-api"') == 3  # hero, access section, final call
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
    assert req.startswith("curl https://<app>/api/v1/documents/extract \\")
    assert '-H "Authorization: Bearer $BIRD_API_KEY"' in req and '"Content-Type: application/json"' in req
    body = re.search(r"-d '(.*)'$", req, re.S).group(1)
    body = body.replace("'\"$(base64 -w0 facture.pdf)\"'", "B64")
    sent = json.loads(body)
    assert sent["files"] == [{"name": "facture.pdf", "data": "B64"}]
    assert sent["schema"]["required"] == ["numero", "total_ttc"]
    shown = json.loads(res)
    assert shown == json.loads(text(FIXTURE))
    assert shown["object"] == "document.extract" and shown["documents"][0]["coverage"] == "complete"
    assert set(shown["data"]) == set(sent["schema"]["properties"])
    for pointer, cites in shown["citations"].items():  # every value cited with its page, verified
        assert pointer.lstrip("/") in shown["data"] and all(c["verified"] and c["page"] for c in cites)


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_only_allowed_figures_no_price_no_forbidden_words(lang):
    w = words(text(DOCS[lang]))
    allowed = {"4", "1.1", "2", "1", "0"}  # « Bird S 4B », footer licences (SIL OFL 1.1), page weight below
    w = re.sub(r"Cette page pèse.*?cookie\.|This page weighs.*?cookies\.", " ", w, flags=re.S)
    for n in re.findall(r"\d+(?:[.,]\d+)?", w):
        assert n in allowed, n
    assert not re.search(r"€|\$|\beuros?\b|\bEUR\b|\bprix\b|\bprices?\b|gratuit|\bfree\b|/ ?mois|per month", w, re.I)
    assert not re.search(r"\bGPU\b|carte graphique|graphics card|qwen|modèle de base|base model|héberg|hosted|"
                         r"datacenter|centre de données|data cent", w, re.I)  # fmt: skip
    assert not re.search(r"plus rapide|faster|benchmark|précision de|accuracy", w, re.I)
    assert "tarif bêta" in w.lower() or "beta rate" in w.lower()


@pytest.mark.parametrize("page", PAGES, ids=lambda p: str(p.relative_to(SITE)))
def test_linked_from_every_footer_and_menu_without_a_fifth_bar_link(page):
    s = text(page)
    en = page.parent.name == "en"
    href = "/en/documents" if en else "/documents"
    nav = re.search(r'<nav class="nav".*?</nav>', s, re.S).group(0)
    assert re.search(rf'<li class="nav-extra"><a href="{href}"[^>]*>Bird Documents</a></li>', nav)
    assert len(re.findall(r"<li><a href=", nav)) == 4  # the bar keeps its four links
    footer = s[s.index('<footer class="site-footer">') :]
    assert f'<a href="{href}">Bird Documents (API)</a>' in footer
    current = re.findall(r'<a href="([^"]+)" aria-current="page"', nav)
    assert (current == [href]) == (page.name == "documents.html")


@pytest.mark.parametrize(("page", "href"), [("index.html", "/documents"), ("en/index.html", "/en/documents")])
def test_home_has_a_short_section_right_after_the_features(page, href):
    s = text(SITE / page)
    sec = re.search(r'<section class="section docs-teaser" id="documents".*?</section>', s, re.S)
    assert sec and s.index('id="fonctions"') < sec.start() < s.index('id="rapide"')
    assert f'href="{href}"' in sec.group(0)
    assert (
        "Bird Documents · Accès anticipé" if page == "index.html" else "Bird Documents · Early access"
    ) in sec.group(0)


def test_site_script_deep_links_to_the_api_keys_panel():
    js = text(SITE / "assets" / "site.js")
    block = js[js.index("[data-app") : js.index("// Adresse de contact")]
    assert 'url.charAt(0) !== "#"' in block and "^#[a-z0-9-]+$" in block


def test_served_by_the_app_under_a_propos():
    from fastapi.testclient import TestClient

    from birds.web.server import create_app

    c = TestClient(create_app())
    for path in ("/a-propos/documents", "/a-propos/en/documents"):
        r = c.get(path)
        assert r.status_code == 200, path
        assert 'href="/a-propos/assets/site.css"' in r.text and 'href="/assets/' not in r.text
