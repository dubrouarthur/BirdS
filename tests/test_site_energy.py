"""The energy page of the site (site/energie.html, site/en/energy.html), its links from every page and from the home
page, and the « Énergie » section of the chat's « À propos » (owner's request, 3 December 2026).

Bird's philosophy: bring needs close to the available energy; a technology meant to change the world must fit its
resources; scaling AI without following energy is nonsense given carbon targets; the ambition (never a done deal) to
invest above all in energy infrastructure producing renewable energy for data centres. Every figure is sourced.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
STATIC = ROOT / "birds" / "web" / "static"
PAGES = sorted(SITE.glob("*.html")) + sorted((SITE / "en").glob("*.html"))
ENERGY = {"fr": SITE / "energie.html", "en": SITE / "en" / "energy.html"}
IEA = "https://www.iea.org/reports/energy-and-ai/executive-summary"


def text(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def words(html: str) -> str:
    html = re.sub(r"</?(?:em|a|span|strong|b)\b[^>]*>", "", html)  # inline tags join their words
    return " ".join(re.sub(r"<[^>]+>", " ", html).replace("&nbsp;", " ").replace(" ", " ").split())


@pytest.mark.parametrize("page", PAGES, ids=lambda p: str(p.relative_to(SITE)))
def test_every_page_links_the_energy_page_in_its_menu_and_footer(page):
    s = text(page)
    en = page.parent.name == "en"
    href, label = ("/en/energy", "Energy") if en else ("/energie", "Énergie")
    nav = re.search(r'<nav class="nav".*?</nav>', s, re.S).group(0)
    current = page in ENERGY.values()
    mark = ' aria-current="page"' if current else ""
    # a primary page of the bar (owner's request: « la page /energie devrait être plus en avant »), right after
    # « Entraîner Bird » / « Train Bird », never hidden among the menu's extra pages
    assert f'<li><a href="{href}"{mark}>{label}</a></li>' in nav
    assert f'<li class="nav-extra"><a href="{href}"' not in nav
    train = "/en/training" if en else "/entrainer"
    items = re.findall(r'<li(?: class="[^"]*")?(?: data-contact-only hidden)?><a href="([^"]+)"', nav)
    assert items.index(href) == items.index(train) + 1
    footer = s[s.index('<footer class="site-footer">') :]
    assert f'<li><a href="{href}">{label}</a></li>' in footer


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_the_energy_pages_pair_their_languages(lang):
    s = text(ENERGY[lang])
    me, twin = ("/energie", "/en/energy") if lang == "fr" else ("/en/energy", "/energie")
    assert '<link rel="alternate" hreflang="fr" href="/energie">' in s
    assert '<link rel="alternate" hreflang="en" href="/en/energy">' in s
    assert f'<a class="lang-link" href="{twin}"' in s
    langs = re.search(r'<p class="langs">.*?</p>', s, re.S).group(0)
    assert f'href="{me}"' in langs and f'href="{twin}"' in langs
    assert '<body class="p-energy">' in s


@pytest.mark.parametrize(
    ("lang", "musts"),
    [
        ("fr", ["Rapprocher les besoins de l’énergie disponible", "philosophie tournée autour de l’énergie",
                "se doit d’être adaptée aux ressources", "non-sens", "objectifs carbone", "utile à tous", "pragmatique",
                "nouvelle source de consommation d’énergie", "l’ambition d’investir", "infrastructure énergétique",
                "Pas seulement décarbonée : renouvelable", "Conçu en France", "sources d’énergie variées"]),
        ("en", ["Bringing needs closer to available energy", "philosophy built around energy", "must fit its resources",
                "no sense", "carbon targets", "useful to everyone", "pragmatic", "new source of energy demand",
                "ambition to invest", "energy infrastructure", "Not only low-carbon: renewable", "Designed in France",
                "varied energy sources"]),
    ],
)  # fmt: skip
def test_the_energy_page_says_the_owners_philosophy(lang, musts):
    w = words(re.search(r"<main\b.*?</main>", text(ENERGY[lang]), re.S).group(0))
    for m in musts:
        assert m in w, m


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_the_ambition_is_an_ambition_and_nothing_is_invented(lang):
    main = re.search(r"<main\b.*?</main>", text(ENERGY[lang]), re.S).group(0)
    w = words(re.sub(r'<section class="section contact".*?</section>', "", main, flags=re.S))  # the shared contact block
    # never an investment already made, a power capacity, a site, a partner, the hardware or where the model runs
    assert not re.search(r"\ba investi\b|\bavons investi\b|\bhave invested\b|\binvested in\b|\b\d+\s*[MG]W\b", w)
    assert not re.search(r"partenaire|partner|GPU|carte graphique|graphics card|qwen", w, re.I)


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_every_figure_carries_its_source(lang):
    s = text(ENERGY[lang])
    main = re.search(r"<main\b.*?</main>", s, re.S).group(0)
    figs = re.search(r'<ul class="rse-figs".*?</ul>', main, re.S).group(0)
    assert figs.count('href="#note-1"') == figs.count('class="rse-fig reveal"') == 3
    note = re.search(r'<li id="note-1">(.*?)</li>', main, re.S).group(1)
    assert f'<a href="{IEA}" rel="noopener noreferrer">Energy and AI</a>' in note
    assert "415&nbsp;TWh" in note and "945&nbsp;TWh" in note and "2025" in note
    # the only figures on the page are the IEA's, in the figures and their note
    rest = main.replace(figs, "").replace(note, "")
    assert not re.search(r"\d+(?:&nbsp;|\s)*TWh", rest)


def test_the_site_serves_the_energy_pages_under_a_propos():
    from fastapi.testclient import TestClient

    from birds.web.server import create_app

    c = TestClient(create_app())
    for path in ("/a-propos/energie", "/a-propos/en/energy"):
        r = c.get(path)
        assert r.status_code == 200, path
        assert 'href="/a-propos/energie"' in r.text or 'href="/a-propos/en/energy"' in r.text


@pytest.mark.parametrize(
    ("page", "href", "anchor", "lang"),
    [("index.html", "/energie", "energie", "fr"), ("en/index.html", "/en/energy", "energy", "en")],
)
def test_home_puts_the_energy_philosophy_right_after_the_hero(page, href, anchor, lang):
    """« Rapprocher les besoins de l’énergie disponible », with the drawing of the energy page, high on the home page."""
    s = text(SITE / page)
    main = re.search(r"<main\b.*?</main>", s, re.S).group(0)
    sections = re.findall(r"<section\b[^>]*>", main)
    assert 'class="hero"' in sections[0]
    assert sections[1] == f'<section class="section energy-home" id="{anchor}" aria-labelledby="energy-h">'
    block = re.search(rf'<section class="section energy-home" id="{anchor}".*?</section>', main, re.S).group(0)
    title = ("Rapprocher les besoins de l’énergie disponible" if lang == "fr"
             else "Bringing needs closer to available energy")  # fmt: skip
    assert title in words(re.search(r'<h2 class="h2" id="energy-h">.*?</h2>', block, re.S).group(0))
    # the same drawing as the energy page, with its own accessible name (ids stay unique on the home page)
    svg = re.search(r'<svg class="en-ill"[^>]*>', block).group(0)
    assert 'role="img"' in svg and 'aria-labelledby="home-en-ill-t"' in svg
    assert '<title id="home-en-ill-t">' in block and s.count('id="home-en-ill-t"') == 1
    page_svg = re.search(r'<svg class="en-ill".*?</svg>', text(ENERGY[lang]), re.S).group(0)
    home_svg = re.search(r'<svg class="en-ill".*?</svg>', block, re.S).group(0)
    assert home_svg.replace("home-en-ill-t", "en-ill-t") == page_svg
    assert "<figcaption>" in block
    assert f'<a class="btn btn-lg" href="{href}">' in block  # a clear way to the whole page
    # the energy page's own words, nothing invented: no figure on the home section
    assert not re.search(r"\d", words(block.replace(home_svg, "")))
    # said once: the frugality section no longer repeats it
    rse = re.search(r'<section class="rse on-dark" id="rse".*?</section>', s, re.S).group(0)
    assert "rse-energy" not in rse and f'href="{href}"' not in rse


def test_the_energy_drawing_styles_are_shared_by_the_home_page():
    css = text(SITE / "assets" / "site.css")
    for sel in (".en-ill {", ".en-src {", ".rse-link {", ".rse-dot {", ".rse-t {", ".rse-t-k {", ".rse-t-bird {"):
        assert sel in css, sel
    assert ".rse-energy" not in css  # the former one-line block is gone


def test_the_chat_about_view_has_an_energy_section_in_both_languages():
    i18n = text(STATIC / "i18n.js")
    for key in ("about.energy", "about.energy.lead", "about.energy.scale", "about.energy.ambition", "about.energy.more"):
        assert i18n.count(f'"{key}":') == 2, key
    views = text(STATIC / "views.js")
    about = views[views.index("export function renderAbout") : views.index("// The bird mark")]
    assert "energyBlock()," in about and 'id: "about-energy"' in about
