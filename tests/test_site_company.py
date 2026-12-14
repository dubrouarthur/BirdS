"""« Bird dans mon entreprise » on the corporate site's home pages (section #entreprises): the message of the app's
« À propos » section, in the site's own components, French and English, with nothing invented and nothing to install."""

from __future__ import annotations

import html
import re
from pathlib import Path

import pytest

SITE = Path(__file__).resolve().parent.parent / "site"
PAGES = {
    "index.html": ("Bird dans mon entreprise · conçu en France", "Un petit modèle, à la taille de votre entreprise.",
                   "/entrainer", "En trois étapes"),
    "en/index.html": ("Bird in my company · designed in France", "A small model, sized for your company.",
                      "/en/training", "In three steps"),
}  # fmt: skip


def block(page: str) -> str:
    s = (SITE / page).read_text(encoding="utf-8")
    m = re.findall(r'<section class="section biz" id="entreprises".*?</section>', s, re.S)
    assert len(m) == 1, page
    assert '<details class="home-fold wrap"><summary>' in m[0]
    return m[0]


def words(fragment: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", fragment)).replace(" ", " ")


@pytest.mark.parametrize("page", PAGES)
def test_the_block_says_bird_in_my_company(page):
    eyebrow, headline, href, steps = PAGES[page]
    b = block(page)
    assert f'<p class="eyebrow">{eyebrow}</p>' in b
    assert words(re.search(r'<h2 class="h2" id="biz-h">(.*?)</h2>', b).group(1)) == headline
    cards = re.findall(r'<article class="card reveal"><span class="ico" aria-hidden="true"><svg ', b)
    assert len(cards) == 6  # six benefits, each with its drawing
    assert f'role="list" aria-label="{steps}"' in b and b.count('role="listitem"') == 3
    assert [n for n in re.findall(r'<span class="ico" aria-hidden="true">(\d)</span>', b)] == ["1", "2", "3"]
    # one way on: the page that explains the training; « Nous écrire » stays hidden without a contact address
    links = re.findall(r'<a [^>]*?\bhref="([^"]+)"[^>]*>', b)
    assert links == [href, "#contact"], links
    assert re.search(r'<a class="link-arrow" href="#contact" data-contact-only hidden ', b)
    assert (SITE / (href.strip("/") + ".html")).is_file()


@pytest.mark.parametrize("page", PAGES)
def test_nothing_invented_and_nothing_to_install(page):
    t = words(block(page))
    # Bird local is in closed beta, by invitation: no install, no download; no figure, price, customer or label
    assert not re.search(r"install\.sh|curl |télécharg|download|Bird local|mailto:|@|\d{2,}|€|\$|%", t), page
    assert not re.search(r"GPU|carte graphique|graphics card|qwen|souverain|sovereign|certifi|ISO|SecNumCloud|RGPD|GDPR", t, re.I)
    assert 'CONTACT_EMAIL: ""' in (SITE / "config.js").read_text(encoding="utf-8")


def test_both_languages_hold_the_same_structure():
    shape = [re.sub(r">[^<]+<", "><", re.sub(r'(href|aria-label|data-contact-href)="[^"]*"', "", block(p))) for p in PAGES]
    assert shape[0] == shape[1]


@pytest.mark.parametrize("page", PAGES)
def test_reference_copy_holds_the_block_word_for_word(page):
    copy = re.sub(r"\s+", " ", (SITE / "COPY.md").read_text(encoding="utf-8").replace("*", ""))
    b = block(page)
    for piece in re.findall(r'<h3 class="h3">(.*?)</h3>|<p class="section-sub">(.*?)</p>|</h3><p>(.*?)</p>', b):
        text = words(next(x for x in piece if x)).strip()
        assert text in copy, text
