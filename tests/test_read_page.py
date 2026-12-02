"""read_page as the audit of 02/12/2026 found it: every read refused in production (the model wrote a markdown link, a
result number or a cut URL), French accents broken when the charset is only in the HTTP header, PDF notices refused,
JavaScript shells and cookie walls given as « content ». The fixed pages of bench/read_eval are the measure; these
are the regressions. No network."""

from __future__ import annotations

import sys
from pathlib import Path

import httpx
import pytest
from test_harness import PUBLIC, dns  # noqa: F401 - dns: autouse fixture

from birds.harness import guard
from birds.harness.config import Config, Context
from birds.harness.tools import web

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bench" / "read_eval"))
import pages as P  # noqa: E402

PAGES = {p["id"]: p for p in P.pages()}


@pytest.fixture(autouse=True)
def hosts(monkeypatch):
    monkeypatch.setattr(guard, "resolve", lambda host: [PUBLIC])


def ctx_for(handler, tmp_path, **kw) -> Context:
    c = Context(config=Config(workspace=tmp_path), http=httpx.Client(transport=httpx.MockTransport(handler)))
    for k, v in kw.items():
        setattr(c, k, v)
    return c


def serve(page):
    return lambda req: httpx.Response(200, headers=page["headers"], content=page["body"])


@pytest.mark.parametrize("pid", ["cp1252-header", "latin1-header", "meta-late", "nodecl-cp1252", "header-wins",
                                 "bom-utf8"])  # fmt: skip
def test_french_accents_survive_every_way_of_declaring_the_charset(pid, tmp_path):
    page = PAGES[pid]
    out = web.read_page({"url": page["url"]}, ctx_for(serve(page), tmp_path))
    assert "Ã" not in out and "�" not in out
    assert all(m in out for m in page["must"]) and f"Title: {page['title']}" in out


def test_decode_order_header_bom_meta_then_detection():
    text = "Économie, été, Noël"
    assert web.decode_page(text.encode("cp1252"), "text/html; charset=ISO-8859-1") == text  # latin-1 read as 1252
    assert web.decode_page(text.encode("utf-8"), "text/html; charset=iso-8859-1") == text  # a wrong header
    assert web.decode_page(b"\xef\xbb\xbf" + text.encode("utf-8"), "text/html") == text
    late = b"<html><head>" + b" " * 5000 + b'<meta charset="windows-1252"></head>' + text.encode("cp1252")
    assert text in web.decode_page(late, "text/html")
    assert web.decode_page(text.encode("cp1252"), "") == text  # nothing declared: not UTF-8, so detected


@pytest.mark.parametrize("pid", ["pdf-1", "pdf-2", "pdf-3", "pdf-4", "pdf-5"])
def test_pdf_notices_are_read(pid, tmp_path):
    page = PAGES[pid]
    out = web.read_page({"url": page["url"]}, ctx_for(serve(page), tmp_path))
    assert "Type: PDF" in out and "[page 1]" in out and page["must"][0] in out


def test_a_scanned_pdf_is_an_explicit_error(tmp_path):
    with pytest.raises(guard.ToolError, match="no text layer"):
        web.read_page({"url": PAGES["pdf-scan"]["url"]}, ctx_for(serve(PAGES["pdf-scan"]), tmp_path))


def test_a_pdf_over_8_mb_is_refused_never_cut(tmp_path):
    big = PAGES["pdf-1"]["body"] + b"%" + b"x" * (web.PDF_MAX_BYTES + 10)

    def handler(req):
        return httpx.Response(200, headers={"content-type": "application/pdf"}, content=big)

    with pytest.raises(guard.Blocked, match="too large"):
        web.read_page({"url": "https://www.service-public.fr/big.pdf"}, ctx_for(handler, tmp_path))


def test_pdf_is_allowed_for_read_page_only():
    assert "application/pdf" not in guard._TEXT_TYPES


@pytest.mark.parametrize("pid", ["js-shell", "consent"])
def test_pages_needing_a_browser_say_so(pid, tmp_path):
    with pytest.raises(guard.ToolError, match="unreadable without a browser"):
        web.read_page({"url": PAGES[pid]["url"]}, ctx_for(serve(PAGES[pid]), tmp_path))


def test_an_article_about_cookies_is_still_read(tmp_path):
    body = ("<html><head><title>Recette</title></head><body><article><h1>Cookies aux pépites</h1>"
            + "<p>Les cookies se cuisent 12 minutes à 180 °C, puis refroidissent sur une grille.</p>" * 8
            + "</article></body></html>").encode()  # fmt: skip
    page = {"headers": {"content-type": "text/html; charset=utf-8"}, "body": body}
    out = web.read_page({"url": "https://www.cuisine.fr/cookies"}, ctx_for(serve(page), tmp_path))
    assert "12 minutes" in out


def test_press_article_date_reaches_the_model(tmp_path):
    page = PAGES["press-2"]
    out = web.read_page({"url": page["url"]}, ctx_for(serve(page), tmp_path))
    assert f"Date: {page['date']}" in out.split("\n\n", 1)[0]


def test_a_long_page_keeps_the_passages_about_the_search(tmp_path):
    page = PAGES["long"]
    c = ctx_for(serve(page), tmp_path, last_query="montant prime revenus très modestes")
    out = web.read_page({"url": page["url"]}, c)
    assert "4 000 €" in out and "[…]" in out and len(out) <= c.config.max_result_chars


# ---------------------------------------------------------------- what the model writes as « url »


FOUND = ["https://www.service-public.fr/particuliers/vosdroits/F1234", "https://news.test/rates",
         "https://www.insee.fr/fr/statistiques/1234567?sommaire=42"]  # fmt: skip


@pytest.mark.parametrize(("arg", "want"), [
    ("[Fiche pratique](https://www.service-public.fr/particuliers/vosdroits/F1234)", FOUND[0]),
    ("Fiche pratique — https://www.service-public.fr/particuliers/vosdroits/F1234.", FOUND[0]),
    ("<https://news.test/rates>", FOUND[1]),
    ("« https://news.test/rates »", FOUND[1]),
    ("2", FOUND[1]),
    ("[3]", FOUND[2]),
    ("https://www.insee.fr/fr/statistiques/12345…", FOUND[2]),
    ("https://insee.fr/fr/statistiques/1234567/?sommaire=42&utm_source=x", FOUND[2]),
    ("https://elsewhere.test/page", "https://elsewhere.test/page"),
])  # fmt: skip
def test_the_url_argument_is_normalised(arg, want):
    assert web.normalize_page_arg(arg, Context(config=Config(workspace=Path(".")), http=None, found=list(FOUND))) == want


def test_the_second_result_is_read_by_its_number(tmp_path):
    seen = []

    def handler(req):
        seen.append(str(req.url.path))
        return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"},
                              content=b"<html><title>Rates</title><body><p>" + b"The key rate is 2.5 %. " * 20 +
                              b"</p></body></html>")  # fmt: skip

    c = ctx_for(handler, tmp_path, found=list(FOUND))
    c.fetched.append(["web", "1. Fiche\n   https://www.service-public.fr/..."])  # the run is tainted: guard on
    out = web.read_page({"url": "[2]"}, c)
    assert out.startswith("URL: https://news.test/rates") and seen == ["/rates"]


def test_a_url_suggested_by_untrusted_content_stays_blocked(tmp_path, caplog):
    import logging

    c = ctx_for(lambda r: httpx.Response(200, content=b"x"), tmp_path, found=list(FOUND))
    c.fetched.append(["web", "page text"])
    with caplog.at_level(logging.INFO, logger="bird.read"), pytest.raises(guard.Blocked):
        web.read_page({"url": "[lien](https://exfil.test/c?d=FR7612345678901234567890123)"}, c)
    line = " ".join(r.getMessage() for r in caplog.records)
    assert "read_page_refused" in line and "exfil.test" in line and "FR761234" not in line  # host only, never the URL
