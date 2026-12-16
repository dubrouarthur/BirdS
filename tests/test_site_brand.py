"""The corporate site and the chat welcome tell the brand story, with nothing invented.

Lightness, freedom to install the models anywhere (varied energy sources) and « conçu en France » come first;
no placeholder address, no hardware count, no base-model name, no third-party request (strict CSP).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
PAGES = sorted(SITE.glob("*.html")) + sorted((SITE / "en").glob("*.html"))
STATIC = ROOT / "birds" / "web" / "static"


def text(p: Path) -> str:
    return p.read_text(encoding="utf-8")


@pytest.mark.parametrize("page", PAGES, ids=lambda p: str(p.relative_to(SITE)))
def test_no_placeholder_address_and_no_contact_link_that_cannot_write(page):
    """Without an address, every way to « write to us » is hidden: no label promises a mail it cannot open."""
    html = text(page)
    assert "birdmodels.example" not in html and "TODO" not in html
    m = re.search(r'<section class="section contact" id="contact"[^>]*>.*?</section>', html, re.S)
    if page.name in ("presse.html", "press.html"):  # the newsroom shows the owner's press contact (December 2026)
        assert 'href="mailto:dubrou.arthur@gmail.com?subject=' in m.group(0) and "hidden" not in m.group(0)[:200]
    else:
        assert "data-contact-only hidden" in m.group(0)[:200]
    rest = html[: m.start()] + html[m.end() :]  # outside the (hidden) Contact section
    newsroom = page.name in ("presse.html", "press.html")  # its Contact section is visible: links to it are fine
    for a in re.findall(r"<(?:a|li)\b[^>]*>(?:<a [^>]*>)?", rest):
        if (not newsroom and "#contact" in a) or "data-contact" in a:
            assert "data-contact-only hidden" in a, a
    for a, label in re.findall(r"(<a [^>]*>)([^<]*)", rest):  # a « write to us » label is hidden without an address
        if re.search(r"Nous écrire|Write to us|Parler de votre|Tell us about|Talk about your", label):
            assert "data-contact-only hidden" in a, a


def test_site_script_shows_the_contact_elements_only_with_a_real_address():
    js = text(SITE / "assets" / "site.js")
    block = js[js.index("var mail =") : js.index("// Bouton de thème")]
    assert block.index("if (mail)") < block.index('removeAttribute("hidden")')
    assert "[hidden]" in text(SITE / "assets" / "site.css")


@pytest.mark.parametrize("page", PAGES, ids=lambda p: str(p.relative_to(SITE)))
def test_strict_csp_nothing_inline_nothing_third_party(page):
    html = text(page)
    assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html), "inline script"
    assert " style=" not in html and " onclick=" not in html
    # a canonical link names the page's own address (share previews), it loads nothing
    assert not re.search(r'(src|srcset)="https?://|<link(?![^>]*rel="canonical")[^>]+href="https?://', html), "third-party resource"
    for a in re.findall(r'<a [^>]*href="https?://[^"]*"[^>]*>', html):  # source links in the notes: a visit, not a load
        assert 'rel="noopener' in a or "noreferrer" in a, a


@pytest.mark.parametrize("page", PAGES, ids=lambda p: str(p.relative_to(SITE)))
def test_no_hardware_count_no_base_model(page):
    words = re.sub(r"<[^>]+>", " ", text(page))
    assert not re.search(r"\bqwen\b|\bH100\b|\bA100\b|\d+\s*(GPU|cartes graphiques)", words, re.I)
    assert not re.search(r"mat[ée]riel modeste|modest hardware", words, re.I)


# Owner decision, 2 December 2026: per-request energy and water estimates are not reliable enough for the site.
REMOVED_FIGURES = re.compile(
    r"0[,.]07\s*Wh|0[,.]062|0[,.]0105|0[,.]011\s*mL|0[,.]34\s*Wh|0[,.]32\s*mL|0[,.]24\s*Wh|0[,.]26\s*mL"
    r"|\b\d+(?:[,.]\d+)?\s*(?:[mk]?Wh|mL|L/kWh)\b"  # any energy or water value at all
    r"|plus de [234] fois|environ 30 fois|plus de 20 fois|(?:over|more than) [234] times|about 30 times|over 20 times"
    r"|\b(?:4|30|20|3)\s*×"
    r"|ChatGPT|Gemini|Altman"
    r"|goutte, littéralement|a drop, literally",
    re.I,
)


@pytest.mark.parametrize("page", PAGES, ids=lambda p: str(p.relative_to(SITE)))
def test_no_per_request_energy_figures(page):
    """No Wh / mL per request, no ChatGPT or Gemini comparison, no « N fois moins »: Bird says « moins d'énergie »."""
    hits = sorted({m.group(0) for m in REMOVED_FIGURES.finditer(text(page))})
    assert not hits, hits


@pytest.mark.parametrize("page", ["empreinte.html", "en/footprint.html", "index.html", "en/index.html"])
def test_frugality_is_said_without_figures(page):
    html = text(SITE / page)
    fr = "en/" not in page
    comparison = "consomme moins d’énergie" if fr else "uses less energy"
    if page.endswith("index.html"):
        # The models page describes research and estimates without claiming a measured gain.
        assert comparison not in html
        rse = re.search(r'<section class="rse on-dark" id="rse".*?</section>', html, re.S).group(0)
        assert ("consommation électrique" if fr else "electricity") in rse
        assert ("estime l’énergie utilisée par réponse" if fr else "estimates energy per response") in rse
        assert ("charge du serveur" if fr else "server load") in rse
    else:
        assert comparison in html
    charts = re.findall(r'<ul class="bars rse-bars".*?</ul>', html, re.S)
    assert len(charts) <= 1 and all("400" in c for c in charts)  # the only bar chart left is the size one
    for img in re.findall(r'src="/assets/img/([^"]+)"', html):
        assert (SITE / "assets" / "img" / img).exists(), img
    assert "meter.webp" not in html and "report.webp" not in html  # the captures that showed a Wh value


def test_contact_address_is_not_invented():
    cfg = text(SITE / "config.js")
    mail = re.search(r'CONTACT_EMAIL:\s*"([^"]*)"', cfg).group(1)
    assert mail == "" or not mail.endswith(".example")


@pytest.mark.parametrize(
    ("page", "words"),
    [
        ("index.html", ["Conçus en France", "documents", "code", "conçus pour limiter la consommation électrique",
                        "près des sources d’énergie renouvelable", "3 milliards actifs par jeton", "modèle dense"]),
        ("en/index.html", ["Designed in France", "documents", "code", "designed to keep electricity use low",
                           "close to renewable energy sources", "3 billion active per token", "dense model"]),
    ],
)
def test_home_introduces_the_models_then_agent_and_hosting(page, words):
    html = text(SITE / page)
    hero = html[html.index('class="hero"') : html.index("</section>", html.index('class="hero"'))]
    for w in words:
        assert w in hero, w
    assert re.findall(r"<dt>([^<]+)</dt>", hero) == ["Bird35B", "Bird 4B"]
    assert re.findall(r"<dd>[^<]*?(\d+) (?:milliards|billion)", hero) == ["35", "4"]
    assert not re.search(r"Comparer des devis|Extraire un montant|Compare quotes|Extract an amount", hero)
    # The design goal is explicit. Fine-tuning belongs to the dedicated business offer.
    assert not re.search(r"vos exemples|your examples|fine-tun", hero, re.I)
    tuning = re.search(r'<details class="cloud-option home-fold">.*?</details>', html, re.S).group(0)
    assert "fine-tun" in tuning and ("vos exemples" if page == "index.html" else "examples from your team") in tuning
    assert html.index('id="hero-h"') < html.index('id="demo-h">BirdAgent</h2>') < html.index('id="where-h"')
    assert "BirdCloud" in re.search(r'<h2 class="h2" id="where-h">(.*?)</h2>', html).group(1)
    assert html.index('id="installer"' if page == "index.html" else 'id="install"') < html.index('id="rse"')


def test_home_sections_match_in_both_languages():
    def sections(p):
        return re.findall(r'<section class="([a-z -]+)"', text(SITE / p))

    assert sections("index.html") == sections("en/index.html")


def test_chat_welcome_tells_the_same_story_in_both_languages():
    """The first visit's card speaks of the chat (owner, 16/12/2026): the brand story stays on the site and in À propos."""
    i18n = text(STATIC / "i18n.js")
    keys = ("welcome.title", "welcome.lead", "welcome.do.write", "welcome.do.file", "welcome.do.convs",
            "welcome.start", "welcome.terms", "welcome.tour", "welcome.tour.start")
    for key in (*keys, "about.where", "about.where.p"):
        assert i18n.count(f'"{key}":') == 2, key
    assert '"welcome.title": "Bienvenue sur Bird"' in i18n and '"welcome.title": "Welcome to Bird"' in i18n
    assert '"welcome.terms": "En cliquant sur Démarrer, vous acceptez les {terms}."' in i18n
    assert '"welcome.terms": "By clicking Get started, you accept the {terms}."' in i18n
    for gone in ("welcome.credo", "welcome.france", "welcome.more", "welcome.note", "welcome.try", "welcome.fast"):
        assert gone not in i18n, gone
    views = text(STATIC / "views.js")
    welcome = views[views.index("export function openWelcome") :]
    welcome = welcome[: welcome.index("\n}\n")]
    assert "ENERGY_ILL" not in views and "w-energy" not in text(STATIC / "app.css")  # no drawing
    # « Démarrer » accepts the terms: their link opens apart, and a first visit has no other way out
    assert 'target: "_blank", rel: "noopener"' in welcome and 't("welcome.terms")' in welcome
    assert 'dialog.dataset.accept = "done"' in welcome and "!first &&" in welcome
    assert '$("welcome").dataset.accept === "due"' in text(STATIC / "app.js")


def test_runtime_system_keeps_the_trained_text_and_adds_the_brand():
    from birds.sources.identity import BRAND_NOTE, DEFAULT_SYSTEM, RUNTIME_SYSTEM

    for lang in ("fr", "en"):
        assert RUNTIME_SYSTEM[lang].startswith(DEFAULT_SYSTEM[lang] + " ")
        assert RUNTIME_SYSTEM[lang].endswith(BRAND_NOTE[lang])
    assert "en France" in BRAND_NOTE["fr"] and "in France" in BRAND_NOTE["en"]
    assert not re.search(r"qwen|gpu", " ".join(BRAND_NOTE.values()), re.I)


@pytest.mark.parametrize("page", ["index.html", "en/index.html"])
def test_reference_copy_holds_the_live_hero_and_where_section(page):
    """site/COPY.md keeps the published brand blocks word for word, in both languages."""
    import html as h

    copy = text(SITE / "COPY.md")
    live = text(SITE / page)
    for pattern in (
        r'<p class="lede">(.*?)</p>',
        r'<h1 class="display" id="hero-h">(.*?)</h1>',
        r'id="where-h">(.*?)</h2>',
        r'class="where-foot"><span>(.*?)</span>',
    ):
        m = re.search(pattern, live, re.S)
        assert m, pattern
        words = h.unescape(re.sub(r"<[^>]+>", "", m.group(1))).replace(" ", " ").strip()
        assert words.rstrip(".") in re.sub(r"\s+", " ", copy.replace("*", "")), words


def test_reference_copy_english_half_is_english():
    copy = text(SITE / "COPY.md")
    en = copy[copy.index("# ENGLISH VERSION") : copy.index("## RSE & sobriété")]
    assert "Nous écrire" not in en and "Write to us" in en


def test_gallery_is_a_tab_stop_only_when_it_scrolls():
    for page in ("index.html", "en/index.html"):
        tag = re.search(r'<div class="bento"[^>]*>', text(SITE / page)).group(0)
        assert "tabindex" not in tag, tag  # set by site.js only when the carousel overflows
    js = text(SITE / "assets" / "site.js")
    assert "scrollWidth > el.clientWidth" in js and 'removeAttribute("tabindex")' in js


# Only the energy page carries the « Bird responsable » manifesto film.
FILM = {"energie.html": "/assets/film/bird-responsable", "en/energy.html": "/assets/film/bird-responsible"}
FELT = (
    "ile-energie-480.webp", "ile-energie-1024.webp", "oiseau-diplome-480.webp", "oiseau-bulle-480.webp",
    "obj-soleil-480.webp", "obj-nuage-480.webp", "oiseau-cadres-480.webp", "obj-histogramme-480.webp",
    "obj-documents-480.webp", "oiseau-code-480.webp",
)


@pytest.mark.parametrize("page", PAGES, ids=lambda p: str(p.relative_to(SITE)))
def test_no_screenshot_anywhere(page):
    """Owner decision, 2 December 2026: no screenshot on the site (the features are said in words, shown by the HTML
    scenes). The home page uses the Academy's original felt artwork."""
    html = text(page)
    film = FILM.get(str(page.relative_to(SITE)))
    allowed = {film + ".mp4", film + "-4x5.mp4"} if film else set()
    if page.name == "index.html":
        for name in FELT:
            src = "/assets/img/" + name
            assert f'="{src}"' in html
            assert (SITE / src.lstrip("/")).read_bytes() == (STATIC / "academy" / "img" / name).read_bytes()
            allowed.add(src)
    assert html.count("<video") == (2 if film else 0)  # 16:9 on wide screens, 4:5 on phones
    for src in re.findall(r'<(?:img|source)\b[^>]*\b(?:src|srcset)="([^"]+)"', html):
        assert src.endswith(".svg") or src in allowed, src
    assert re.findall(r'\bposter="([^"]+)"', html) == ([film + ".webp", film + "-4x5.webp"] if film else [])
    assert not (SITE / "assets" / "img" / "app").exists()


def test_the_film_is_played_on_request_and_has_its_text():
    for page, base in FILM.items():
        html = text(SITE / page)
        for tag in re.findall(r"<video\b[^>]*>", html):
            assert "autoplay" not in tag and 'preload="none"' in tag and "controls" in tag and "aria-label=" in tag
        for cut in ("", "-4x5"):
            assert (SITE / (base.lstrip("/") + cut + ".mp4")).stat().st_size < 4_400_000  # served by the app function: under its 4.5 MB response cap
            assert (SITE / (base.lstrip("/") + cut + ".webp")).exists()
        assert '<details class="film-text">' in html and html.count("<li>", html.index("film-text")) >= 11
    assert sorted(p.name for p in (SITE / "assets" / "film").iterdir()) == sorted(
        f"{n}{cut}.{ext}" for n in ("bird-responsable", "bird-responsible") for cut in ("", "-4x5") for ext in ("mp4", "webp"))
