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
def test_home_keeps_the_energy_philosophy_beside_models(page, href, anchor, lang):
    """The illustrated energy explanation remains next to the models and ahead of the animated example."""
    s = text(SITE / page)
    main = re.search(r"<main\b.*?</main>", s, re.S).group(0)
    sections = re.findall(r"<section\b[^>]*>", main)
    assert sections[0] == f'<section class="hero" id="{anchor}" aria-labelledby="hero-h">'  # the old anchor still works
    hero = re.search(r'<section class="hero".*?</section>', main, re.S).group(0)
    title = ("Rapprocher les besoins de l’énergie disponible" if lang == "fr"
             else "Bringing needs closer to available energy")  # fmt: skip
    key = re.search(r'<details class="energy-key">.*?</details>', hero, re.S).group(0)
    assert title in words(re.search(r'<p class="hero-sub">.*?</p>', key, re.S).group(0))
    assert s.count("<h1") == 1 and "energy-home" not in s and 'id="energy-h"' not in s
    assert ("Conçus en France" if lang == "fr" else "Designed in France") in hero
    # the same drawing as the energy page, in the hero, with its own accessible name (ids stay unique on the page)
    svg = re.search(r'<svg class="en-ill"[^>]*>', hero).group(0)
    assert 'role="img"' in svg and 'aria-labelledby="home-en-ill-t"' in svg
    assert '<title id="home-en-ill-t">' in hero and s.count('id="home-en-ill-t"') == 1 and s.count('class="en-ill"') == 1
    page_svg = re.search(r'<svg class="en-ill".*?</svg>', text(ENERGY[lang]), re.S).group(0)
    home_svg = re.search(r'<svg class="en-ill".*?</svg>', hero, re.S).group(0)
    assert home_svg.replace("home-en-ill-t", "en-ill-t") == page_svg
    assert "<figcaption>" in hero
    cta = re.search(r'<div class="cta-row">.*?</div>', hero, re.S).group(0)
    assert ('href="#tarifs"' if lang == "fr" else 'href="#pricing"') in cta and f'<a href="{href}">' in key
    # Only the two names, total parameter counts, and the 35B active count belong here.
    assert re.findall(r"\d+B?", words(hero.replace(home_svg, ""))) == ["35B", "4B", "35B", "35", "3", "4B", "4"]
    # the replayed exchange that the hero used to hold, right after it
    demo = re.search(r"<section class=\"section demo-home\".*?</section>", main, re.S).group(0)
    assert sections[1].startswith('<section class="section demo-home"') and "data-scene" in demo
    assert 'class="scene hero-scene"' in demo and "data-scene" not in hero
    assert '<table class="budget">' in demo and "C2 · =B2/$B$5" in demo
    # said once: the frugality section does not repeat it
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


def test_the_chat_welcome_opens_on_the_energy_philosophy():
    """The opening dialog's title is the site's headline, in both languages; the compact drawing goes with it."""
    i18n = text(STATIC / "i18n.js")
    titles = re.findall(r'"welcome\.title": "([^"]*)"', i18n)
    assert titles == ["Rapprocher les besoins de l’énergie disponible.", "Bringing needs closer to available energy."]
    # the lead keeps lightness and the freedom to install (the brand), without repeating the title
    for credo in re.findall(r'"welcome\.credo": "([^"]*)"', i18n):
        assert "énergie" not in credo and "energy" not in credo
    views = text(STATIC / "views.js")
    welcome = views[views.index("export function openWelcome") :]
    welcome = welcome[: welcome.index("\n}\n")]
    assert welcome.index("svgFrom(ENERGY_ILL)") < welcome.index('t("welcome.title")')
    ill = re.search(r"const ENERGY_ILL =\s*'(<svg.*?</svg>)';", views, re.S).group(1)
    assert 'aria-hidden="true"' in ill and "style=" not in ill  # decorative (the title says it); CSP: no inline style
    # compact and centred: short converging links (no line across the dialog) to the Bird mark in its tile, no plain dot
    box = [float(v) for v in re.search(r'viewBox="([^"]+)"', ill).group(1).split()]
    assert box[2] <= 260, box
    assert "w-en-dot" not in ill and 'class="w-en-node"' in ill and 'class="w-en-mark"' in ill
    mark = re.search(r"const MARK =\s*'<svg[^>]*>(.*?)</svg>';", views, re.S).group(1)
    assert mark in ill  # the brand mark itself, not a look-alike
    links = re.search(r'class="w-en-link" d="([^"]+)"', ill).group(1)
    for sub in links.split("M")[1:]:
        nums = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", sub)]
        assert 50 <= abs(nums[-2] - nums[0]) <= 90, sub  # short links
    css = text(STATIC / "app.css")
    for sel in (".w-energy {", ".w-en-src {", ".w-en-link {", ".w-en-node {", ".w-en-mark {"):
        assert sel in css, sel
    rule = css[css.index(".w-energy {") :]
    rule = rule[: rule.index("}")]
    assert "inline-size: 210px" in rule and "margin: 0 auto" in rule  # compact (the examples follow), centred
    flow = css[css.index("@media (prefers-reduced-motion: no-preference) {\n  .w-en-link") :]
    assert "animation: w-en-flow" in flow[: flow.index("}")]  # the flow moves only when motion is welcome
    assert "infinite" not in flow[: flow.index("}")]  # WCAG 2.2.2 : le flux s'arrête de lui-même (< 5 s)
    phone = css[css.index("@media (max-width: 520px) {\n  .w-energy") :]
    assert "display: none" in phone[: phone.index("}")]  # the phone's bottom sheet stays short
