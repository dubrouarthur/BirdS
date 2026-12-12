"""Bird Academy pages (birds/web/academy.py, docs/ACADEMY.md): the French and English addresses, the same strict CSP
as the chat, a readable <noscript> copy, nothing fetched from a third party, 404 for what does not exist, certificate
pages kept out of search engines."""

from __future__ import annotations

import io
import re
import zipfile

import pytest
from fastapi.testclient import TestClient

from birds.web.academy_content import content
from birds.web.server import create_app
from tests.test_web import settings

PAGES_FR = ["/academie", "/academie/", "/academie/decouvrir", "/academie/decouvrir/une-idee",
            "/academie/decouvrir/ia-faible-forte", "/academie/examen", "/academie/certificat", "/academie/glossaire",
            "/academie/langage"]  # fmt: skip
PAGES_EN = ["/en/academy", "/en/academy/decouvrir", "/en/academy/decouvrir/histoire", "/en/academy/exam",
            "/en/academy/certificate", "/en/academy/glossary"]  # fmt: skip


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app(settings())) as c:
        yield c


@pytest.mark.parametrize("url", PAGES_FR + PAGES_EN)
def test_pages_answer_with_the_shell_in_their_language(client, url):
    r = client.get(url)
    assert r.status_code == 200, url
    assert r.headers["content-type"].startswith("text/html")
    lang = "en" if url.startswith("/en/") else "fr"
    assert f'<html lang="{lang}"' in r.text
    assert r.headers.get("content-language") == lang
    assert '<script type="module" src="/static/v/' in r.text and "/academy/js/app.js" in r.text
    assert "<noscript>" in r.text and "__" not in re.sub(r"<noscript>.*</noscript>", "", r.text, flags=re.S)


def test_offline_code_exercise_contains_the_photos_and_credits(client):
    response = client.get("/static/academy/exemples/chateaux-de-la-loire.zip")
    assert response.status_code == 200 and "zip" in response.headers["content-type"]
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        page = archive.read("index.html").decode()
        names = {f"images/{name}.jpg" for name in ("chambord", "amboise", "blois", "chenonceau", "azay-le-rideau")}
        assert set(archive.namelist()) == names | {"index.html", "style.css", "script.js"}
        assert archive.testzip() is None
        assert all(name in page and archive.read(name).startswith(b"\xff\xd8") for name in names)
        assert page.count("commons.wikimedia.org/wiki/File:") == page.count("creativecommons.org/licenses/") == 5
        assert not re.search(r'\bsrc=["\'](?:https?:)?//', page)


def test_same_strict_csp_and_headers_as_the_chat(client):
    chat = client.get("/")
    for url in ("/academie", "/en/academy/decouvrir/histoire", "/academie/certificat/abcdefgh.ijklmnop"):
        r = client.get(url)
        assert r.headers["content-security-policy"] == chat.headers["content-security-policy"], url
        assert "'unsafe-inline'" not in r.headers["content-security-policy"]
        for h in ("x-content-type-options", "referrer-policy", "x-frame-options"):
            if h in chat.headers:
                assert r.headers.get(h) == chat.headers[h], (url, h)


def test_shell_loads_nothing_from_a_third_party(client):
    html = client.get("/academie").text
    for attr in re.findall(r'(?:src|href)="([^"]+)"', html):
        assert not re.match(r"(?i)(https?:)?//", attr), attr
    assert "style=" not in re.sub(r"<noscript>.*</noscript>", "", html, flags=re.S)  # the CSP refuses inline styles


def test_head_and_unknown_pages(client):
    assert client.head("/academie").status_code == 200
    assert client.head("/en/academy/decouvrir").status_code == 200
    for url in ("/academie/inconnu", "/academie/decouvrir/inconnue", "/en/academy/nope", "/academie/Decouvrir",
                "/academie/decouvrir/une-idee/plus", "/academie/certificat/<script>"):  # fmt: skip
        assert client.get(url).status_code == 404, url


@pytest.mark.parametrize(("base", "name"), [("/academie", "certificat"), ("/en/academy", "certificate")])
def test_certificate_bookmarks_and_old_printed_links(client, base, name):
    correct = f"{base}/{name}"
    for path in (correct + "s", base + "/attestation"):
        r = client.get(path, follow_redirects=True)
        assert r.status_code == 200 and r.url.path == correct
        assert r.headers["content-type"].startswith("text/html")
    for route in (correct, base + "/attestation"):
        for short in ("eyJhYmNkZWZnaA…abcd1234", "eyJhYmN...abcd1234", "BA-ABCD1234"):
            r = client.get(f"{route}/{short}", follow_redirects=True)
            assert r.status_code == 200 and r.url.path == correct
            assert r.url.params["link"] == "incomplete"
            assert short not in r.text and short not in str(r.url)
        assert not client.get(route + "/abcdefgh.ijklmnop").history


def test_printed_links_use_canonical_host_behind_proxy(monkeypatch):
    from birds.web.academy_cert import public_url

    path = "/academie/certificat/abcdefghi.jklmnopq"
    monkeypatch.delenv("BIRD_CANONICAL_HOST", raising=False)
    monkeypatch.setenv("VERCEL_ENV", "production")
    assert public_url("http://gateway.invalid/", path) == "https://www.askbird.io" + path
    monkeypatch.setenv("VERCEL_ENV", "preview")
    assert public_url("https://test.invalid/", path) == "https://test.invalid" + path
    monkeypatch.setenv("BIRD_CANONICAL_HOST", "www.example.org")
    assert public_url("http://gateway.invalid/", path) == "https://www.example.org" + path


@pytest.mark.parametrize(("path", "alternate", "text"), [
    ("/academie/entreprises", "/en/academy/companies", "Créez un parcours personnalisé"),
    ("/en/academy/companies", "/academie/entreprises", "Create a custom learning path"),
])
def test_creator_page_is_public_and_deferred(client, path, alternate, text):
    r = client.get(path)
    assert r.status_code == 200 and text in r.text and f'href="{alternate}"' in r.text
    home = client.get(path.rsplit("/", 1)[0])
    assert "creator.js" not in home.text and "creator.css" not in home.text


def test_noscript_copy_is_readable_and_escaped(client):
    html = client.get("/academie/decouvrir/une-idee").text
    nos = re.search(r"<noscript>(.*)</noscript>", html, re.S).group(1)
    les = content().lesson("decouvrir", "une-idee")
    assert les["title"]["fr"].replace("'", "&#x27;") in nos or les["title"]["fr"] in nos
    assert "<script" not in nos.lower()
    home = client.get("/en/academy").text
    assert 'href="/en/academy/decouvrir"' in home  # written courses are linked, the others say « coming soon »


def test_alternate_language_and_robots(client):
    fr = client.get("/academie/decouvrir/histoire").text
    assert '<link rel="alternate" hreflang="en" href="/en/academy/decouvrir/histoire">' in fr
    en = client.get("/en/academy/exam").text
    assert '<link rel="alternate" hreflang="fr" href="/academie/examen">' in en
    assert 'content="index, follow"' in fr
    for url in ("/academie/certificat", "/en/academy/certificate/abcdefgh.ijklmnop"):
        assert 'content="noindex, nofollow"' in client.get(url).text, url


@pytest.mark.parametrize(
    ("path", "resource"),
    [
        ("/academie/decouvrir", "courses/decouvrir.json"),
        ("/en/academy/decouvrir/histoire", "courses/decouvrir.json"),
        ("/academie/glossaire", "glossary-fr.json"),
        ("/en/academy/glossary", "glossary-en.json"),
    ],
)
def test_only_the_open_course_or_language_glossary_is_preloaded(client, path, resource):
    page = client.get(path).text
    urls = re.findall(
        r'<link rel="preload" as="fetch" href="(/static/v/[^"]+/academy/(?:courses/|glossary-)[^"]+)" crossorigin>',
        page,
    )
    assert len(urls) == 1 and urls[0].endswith("/academy/" + resource)
    assert client.get(urls[0]).status_code == 200
    assert "__PAGE_PRELOAD__" not in page


def test_old_exam_links_still_open_review_pages_but_no_exam_api_remains(client):
    for path, label in (("/academie/examen", "Bilan des parcours"), ("/en/academy/exam", "Course review")):
        page = client.get(path)
        assert page.status_code == 200 and f"<title>{label} · Bird Academy</title>" in page.text
        assert "/academy/courses/" not in page.text and "/academy/glossary-" not in page.text
    assert client.get("/api/academy/exam").status_code == 404
    assert client.post("/api/academy/exam", json={}).status_code == 404


def test_certificate_switch_follows_signing(client):
    assert 'data-cert="on"' in client.get("/academie").text
    with TestClient(create_app(settings(signing="ephemeral"))) as c:
        assert 'data-cert="off"' in c.get("/academie").text


def test_api_is_never_cached(client):
    r = client.get("/api/academy/quiz/decouvrir")
    assert r.status_code == 200
    assert "no-store" in r.headers.get("cache-control", "")


@pytest.mark.parametrize(("base", "language"), [("/academie", "fr"), ("/en/academy", "en")])
def test_work_course_and_its_lessons_are_reachable(client, base, language):
    store = content()
    lessons = store.courses["travail"]["lessons"]
    assert len(lessons) == 7
    assert {q["lesson"] for q in store.banks["travail"]} == {lesson["id"] for lesson in lessons}
    for lesson in lessons:
        page = client.get(f"{base}/travail/{lesson['id']}")
        assert page.status_code == 200 and page.headers["content-language"] == language
        assert lesson["title"][language] in page.text
        assert store.prompts()[f"travail.{lesson['id']}"][language]


def test_chat_links_to_the_academy():
    from birds.web.assets import STATIC_DIR

    index = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    assert 'id="nav-academy"' in index and 'href="/academie"' in index
    app = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    assert "function academyFromLink()" in app and '"/en/academy"' in app
