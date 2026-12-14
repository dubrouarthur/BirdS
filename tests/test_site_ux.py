"""Corporate site UX pass (2 December 2026): every class drawn, share previews on every page, the menu shows where you
are and the other language, a short home page led by the brand, a footer without duplicates, the API reference.

Measured before / after in docs/measures/site-ux-2026-12-02.md.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
PAGES = sorted(SITE.glob("*.html")) + sorted((SITE / "en").glob("*.html"))
ORIGIN = "https://www.askbird.io/a-propos/"


def text(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def ids(p: Path) -> str:
    return str(p.relative_to(SITE))


# ------------------------------------------------------------------ every class the pages use is drawn

# Hooks: a page or section name, a grid modifier or a script target, never meant to carry a rule of its own.
HOOKS = {
    "p-approach", "p-docs", "p-energy", "p-footprint", "p-home", "p-safety", "p-train", "biz", "brief-home", "contact",
    "docs-teaser", "where", "section-alt", "eyebrow-leaf", "has-scene", "b-2", "b-3", "bt-text",
    "brand-name", "header-cta", "rse-h", "rse-more", "rse-receipt", "rse-small", "weight-lead",
    "weight-note",
}  # fmt: skip


def test_every_class_in_the_pages_has_a_rule():
    """The scenes' window bar lost its rules with the screenshots (f2203f9) while the hero still drew it: never again."""
    css = " ".join(text(f) for f in sorted((SITE / "assets").glob("*.css")))
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    drawn = set(re.findall(r"\.([A-Za-z0-9_-]+)", " ".join(re.findall(r"([^{}]+)\{", css))))
    used = {c for p in PAGES for cl in re.findall(r'class="([^"]+)"', text(p)) for c in cl.split()}
    assert not sorted(used - drawn - HOOKS)
    assert {"shot-bar"} <= drawn and "sc-composer {\n    margin-right" not in css  # no room kept for a gone phone


# ------------------------------------------------------------------ link previews

@pytest.mark.parametrize("page", PAGES, ids=ids)
def test_every_page_has_an_absolute_share_preview(page):
    s = text(page)
    en = page.parent.name == "en"
    path = ("en/" if en else "") + ("" if page.stem == "index" else page.stem)
    url = ORIGIN + path
    assert f'<meta property="og:url" content="{url}">' in s
    assert f'<link rel="canonical" href="{url}">' in s
    img = re.search(r'<meta property="og:image" content="([^"]+)">', s).group(1)
    assert img.startswith(ORIGIN), img  # absolute: scrapers drop a relative og:image, the /a-propos/ rewrite skips it
    assert (SITE / img[len(ORIGIN) :]).is_file(), img
    if not page.name == "presse.html":
        assert img.endswith("bird-og-en.png" if en else "bird-og-fr.png"), img
    assert f'<meta property="og:locale" content="{"en_GB" if en else "fr_FR"}">' in s
    assert '<meta name="twitter:card" content="summary_large_image">' in s
    assert s.count('property="og:image"') == 1 and '<meta property="og:image:alt" content="' in s


def test_share_images_are_1200_by_630():
    from PIL import Image

    for lang in ("fr", "en"):
        with Image.open(SITE / "assets" / "og" / f"bird-og-{lang}.png") as im:
            assert im.size == (1200, 630)
        assert (SITE / "assets" / "og" / f"bird-og-{lang}.png").stat().st_size < 150_000


# ------------------------------------------------------------------ header: where you are, the other language

@pytest.mark.parametrize("page", PAGES, ids=ids)
def test_header_language_link_is_always_visible_and_the_press_room_is_in_the_menu(page):
    s = text(page)
    en = page.parent.name == "en"
    other = "fr" if en else "en"
    header = re.search(r'<header class="site-header">.*?</header>', s, re.S).group(0)
    nav = re.search(r'<nav class="nav".*?</nav>', header, re.S).group(0)
    alt = re.search(rf'<link rel="alternate" hreflang="{other}" href="([^"]+)"', s).group(1)
    lang = re.search(r'<div class="header-end"><a class="lang-link" href="([^"]+)" hreflang="(\w+)" lang="(\w+)" '
                     r'aria-label="([^"]+)">(\w\w)</a><a class="btn btn-sm header-cta"', header)  # fmt: skip
    assert lang and lang.group(1) == alt and lang.group(2) == lang.group(3) == other
    # the accessible name starts with the visible « EN » / « FR » (WCAG 2.5.3, label in name: « click EN » works)
    assert lang.group(5) == other.upper() and lang.group(4) == ("FR, version française" if en else "EN, English version")
    assert "English</a>" not in nav and "Français</a>" not in nav  # one language switch, outside the menu
    press = "/en/press" if en else "/presse"
    current = page.name in ("presse.html", "press.html")
    mark = ' aria-current="page"' if current else ""
    item = f'<li class="nav-extra"><a href="{press}"{mark}>'
    assert item + ("Press" if en else "Presse") + "</a></li>" in nav
    academy, label = ("en/academy", "Academy") if en else ("academie", "Académie")
    link = f'<li><a href="https://www.askbird.io/{academy}" rel="noopener" data-academy>{label}</a></li>'
    assert link in nav and nav.count("data-academy") == 1
    assert len(re.findall(r"<li><a href=", nav)) <= 7
    assert nav.count('aria-current="page"') <= 1


def test_desktop_bar_shows_the_current_extra_page_but_never_home():
    css = text(SITE / "assets" / "site.css")
    block = css[css.index("@media (min-width: 901px)") :]
    block = block[: block.index("\n}\n")]
    assert '.nav .nav-extra:not(:has(> a[aria-current="page"]))' in block and ".nav .nav-home" in block
    for page in PAGES:
        nav = re.search(r'<nav class="nav".*?</nav>', text(page), re.S).group(0)
        assert nav.count('class="nav-extra nav-home"') == 1


# ------------------------------------------------------------------ the home page: the brand first, nine sections


@pytest.mark.parametrize(("page", "install"), [("index.html", "installer"), ("en/index.html", "install")])
def test_home_is_short_and_led_by_the_brand(page, install):
    s = text(SITE / page)
    fr = page == "index.html"
    hero = s[s.index('class="hero"') : s.index("</section>", s.index('class="hero"'))]
    eyebrow = re.search(r'<p class="hero-pillars">([^<]*)<', hero).group(1)
    assert eyebrow == ("Conçus en France" if fr else "Designed in France")
    h1 = re.sub(r"<[^>]+>", "", re.search(r'<h1 class="display" id="hero-h">(.*?)</h1>', hero).group(1))
    assert h1 == ("Bird35B et Bird 4B" if fr else "Bird35B and Bird 4B")
    assert s.count("<h1") == 1
    assert hero.index('<div class="cta-row">') < hero.index('<details class="model-facts">') < hero.index('<dl class="model-guide">')
    cta = re.findall(r'<div class="cta-row">.*?</div>', hero, re.S)[0]
    assert len(cta.split("</a>")) - 1 == 2 and "data-try" not in cta
    assert s[:s.index("</header>")].count("data-try") == 1
    assert 'class="brand-play"' in cta and "une-journee-avec-bird-v1.mp4" in cta
    assert ('href="#tarifs"' if fr else 'href="#pricing"') in re.search(r'<nav class="about-links".*?</nav>', s[:s.index("</header>")], re.S).group(0)
    assert ('href="/energie"' if fr else 'href="/en/energy"') in hero
    assert "#webinaire" not in hero and 'class="hero-text"' not in hero
    sections = re.findall(r'<section class="[^"]*"(?: id="([a-z]+)")?', s)
    content = [x for x in sections if x not in ("notes", "contact")]  # the footnote and the hidden contact block
    energy = "energie" if fr else "energy"  # the energy drawing keeps its old anchor
    demo = "apercu" if fr else "preview"  # the replayed exchange, right after the hero
    assert len(content) <= 9 and content[:4] == [energy, demo, install, "rse"], content
    for gone in ("engagements", "vision", "objectifs", "rapide"):  # carried by Sobriété, Démarche, Recherche
        assert f'id="{gone}"' not in s
    assert ('href="/empreinte#engagements"' if fr else 'href="/en/footprint#engagements"') in s
    assert "Made in France" not in s


def test_the_features_are_a_carousel_on_a_phone():
    css = text(SITE / "assets" / "site.css")
    block = css[css.index("@media (max-width: 639px) {\n  .bento") :]
    block = block[: block.index("\n}\n")]
    assert "grid-auto-flow: column" in block and "overflow-x: auto" in block and "scroll-snap-type: x" in block


# ------------------------------------------------------------------ footer

@pytest.mark.parametrize("page", PAGES, ids=ids)
def test_footer_has_one_link_per_page_and_no_chat_credits(page):
    s = text(page)
    en = page.parent.name == "en"
    footer = s[s.index('<footer class="site-footer">') :]
    hrefs = re.findall(r'<li(?: data-contact-only hidden)?><a href="([^"]+)"', footer)
    assert len(hrefs) == len(set(hrefs)), hrefs
    assert "footer-oss" not in footer and "../static/" not in s and "Made in France" not in s
    pillars = ("Frugal and efficient · Designed in France · Sovereign and sustainable" if en
               else "Sobre et efficace · Conçu en France · Souverain et durable")  # fmt: skip
    assert f'<p class="footer-pillars">{pillars}</p>' in footer


@pytest.mark.parametrize("page", ["conditions.html", "en/terms.html"])
def test_terms_page_carries_the_open_source_licences(page):
    s = text(SITE / page)
    lic = re.search(r'<p class="prose" id="licences">(.*?)</p>', s).group(1)
    for name in ("KaTeX", "Carlito", "Plus Jakarta Sans", "DM Sans"):
        assert f">{name}</a>" in lic, name
    assert 'href="https://www.askbird.io/static/vendor/katex/LICENSE.txt" rel="noopener"' in lic
    for f in ("OFL-PlusJakartaSans.txt", "OFL-DMSans.txt"):
        assert f'href="/assets/fonts/{f}"' in lic and (SITE / "assets" / "fonts" / f).is_file()
    assert (ROOT / "birds/web/static/vendor/katex/LICENSE.txt").is_file()
    assert (ROOT / "birds/web/static/fonts/OFL.txt").is_file()


# ------------------------------------------------------------------ the API page: a real address, the spec linked

@pytest.mark.parametrize("page", ["documents.html", "en/documents.html", "index.html", "en/index.html"])
def test_api_samples_use_the_real_address(page):
    s = text(SITE / page)
    assert "&lt;app&gt;" not in s and "curl https://www.askbird.io/api/v1/documents/extract" in s


@pytest.mark.parametrize("page", ["documents.html", "en/documents.html"])
def test_api_reference_block_links_the_openapi_spec(page):
    import json

    s = text(SITE / page)
    ref = re.search(r'<dl class="defs api-ref">(.*?)</dl>', s, re.S).group(1)
    spec = json.loads(text(SITE / "assets" / "bird-api-openapi.json"))
    for path in re.findall(r"<code>(?:POST|GET) (/[a-z/_]+)</code>", ref) + re.findall(r"<code>(/documents/\w+)</code>",
                                                                                       ref):  # fmt: skip
        assert "/api/v1" + path in spec["paths"], path
    assert "https://www.askbird.io/api/v1" in ref and "Authorization: Bearer $BIRD_API_KEY" in ref
    assert '"request_id", "retryable"' in ref
    assert '<a class="link-arrow" href="/assets/bird-api-openapi.json" type="application/json">' in s


def test_the_spec_and_the_font_licences_are_served_and_config_files_are_not():
    from fastapi.testclient import TestClient

    from birds.web.server import create_app

    c = TestClient(create_app())
    r = c.get("/a-propos/assets/bird-api-openapi.json")
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/json")
    assert r.json()["openapi"].startswith("3.1")
    assert c.get("/a-propos/assets/fonts/OFL-DMSans.txt").status_code == 200
    assert c.get("/a-propos/assets/og/bird-og-fr.png").headers["content-type"] == "image/png"
    for private in ("/a-propos/vercel.json", "/a-propos/COPY.md", "/a-propos/README.md"):
        assert c.get(private).status_code == 404, private
    page = c.get("/a-propos/documents").text
    assert 'href="/a-propos/assets/bird-api-openapi.json"' in page
    assert f'content="{ORIGIN}assets/og/bird-og-fr.png"' in page  # absolute URLs are left as they are


# ------------------------------------------------------------------ theme and contact, script side (tests/js/site.test.mjs)


def test_site_script_shares_the_theme_with_the_app_and_checks_contact_availability():
    js = text(SITE / "assets" / "site.js")
    assert '"bird.prefs"' in js and "saveTheme(localStorage, next)" in js
    assert 'fetch("/api/contact"' in js and "data.open !== true" in js and "/api/webinar" not in js
    assert "/api/health" not in js  # the site never announces the opening date (tests/test_launch.py)


@pytest.mark.parametrize("page", [SITE / "index.html", SITE / "en" / "index.html"], ids=ids)
def test_about_has_one_contact_form_and_shortcuts_with_valid_targets(page):
    s = text(page)
    assert "très bientôt" not in s and "very soon" not in s
    assert s.count('id="contact"') == 1
    links = re.search(r'<nav class="about-links".*?</nav>', s, re.S).group(0)
    targets = re.findall(r'href="#([^"]+)"', links)
    assert targets == (["energy", "preview", "pricing"] if page.parent.name == "en" else ["energie", "apercu", "tarifs"])
    assert "BirdAgent" in links and "BirdCloud" in links
    assert s.count('class="about-links"') == 1
    assert '<li data-contact-only hidden><a href="#contact">Contact</a></li>' in s[:s.index("</header>")]
    assert all(s.count(f'id="{target}"') == 1 for target in targets)
    form = re.search(r'<form class="message-form".*?</form>', s, re.S).group(0)
    assert 'method="post"' in form and 'role="status"' in form and 'name="website"' in form
    assert 'name="message" rows="5" required minlength="10" maxlength="4000"' in form
    assert form.count("required") == 1 and 'name="name"' in form and 'name="email"' in form
    privacy = "en/privacy" if page.parent.name == "en" else "confidentialite"
    assert f'href="/{privacy}#d-contact"' in form
    assert 'id="d-contact"' in text(SITE / f"{privacy}.html")
