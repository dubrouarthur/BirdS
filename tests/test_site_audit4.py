"""Corporate site, audit 4 (3 December 2026): touch targets of at least 44 px on touch screens, and frugality cards
that stack below 420 px instead of squeezing the text into a ~190 px column.

Measured before / after in docs/measures/site-audit4-2026-12-03.md.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
CSS = re.sub(r"/\*.*?\*/", "", (SITE / "assets" / "site.css").read_text(encoding="utf-8"), flags=re.S)


def media_block(query: str) -> str:
    """Body of every `@media <query> { ... }` block, concatenated (braces balanced)."""
    out = []
    for m in re.finditer(r"@media\s*" + re.escape(query) + r"\s*\{", CSS):
        depth, i = 1, m.end()
        while depth:
            depth += {"{": 1, "}": -1}.get(CSS[i], 0)
            i += 1
        out.append(CSS[m.end() : i - 1])
    assert out, query
    return "\n".join(out)


def rule(block: str, selector: str) -> str:
    """Declarations of every rule in `block` whose selector list contains `selector`, concatenated."""
    found = [m.group(2) for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", block)
             if selector in [s.strip() for s in m.group(1).split(",")]]  # fmt: skip
    assert found, selector
    return "\n".join(found)


def test_touch_screens_get_44px_targets_without_growing_the_text():
    coarse = media_block("(pointer: coarse)")
    for sel in (".btn", ".btn-sm", ".theme-btn", ".footer-nav a", ".toc a"):
        assert "min-height: 44px" in rule(coarse, sel), sel
    for sel in (".toc a", ".footer-nav a", ".site-footer .langs a"):
        assert "min-width: 44px" in rule(coarse, sel), sel
    assert "font-size" not in coarse


def test_replay_button_keeps_its_size_but_its_hit_area_grows():
    coarse = media_block("(pointer: coarse)")
    after = rule(coarse, ".scene-replay::after")
    assert 'content: ""' in after and "position: absolute" in after
    # 30 px tall button + 2 × 7 px = 44 px; the static variant becomes the containing block of its hit area.
    assert re.search(r"inset:\s*-7px", after)
    assert "position: relative" in rule(coarse, ".scene-replay-low")


def test_press_downloads_grow_their_hit_area_without_moving_the_rows():
    decl = rule(media_block("(pointer: coarse)"), ".press-files a")
    pad = re.search(r"padding-block:\s*(\d+)px", decl)
    neg = re.search(r"margin-block:\s*-(\d+)px", decl)
    assert pad and neg and pad.group(1) == neg.group(1) and int(pad.group(1)) >= 12
    assert "inline-block" in decl


def test_frugality_cards_stack_on_narrow_phones():
    narrow = media_block("(max-width: 419px)")
    assert "grid-template-columns: minmax(0, 1fr)" in rule(narrow, ".rse-card")
    assert "grid-row: auto" in rule(narrow, ".rse-card > .rse-ill")


def test_frugality_cards_never_start_a_line_with_a_colon():
    html = (SITE / "index.html").read_text(encoding="utf-8")
    cards = re.findall(r'<article class="rse-card[^"]*">(.*?)</article>', html, re.S)
    assert len(cards) == 3
    for card in cards:
        body = re.sub(r"<svg.*?</svg>", "", card, flags=re.S)
        assert " :" not in body, body


FOOTER_WEIGHTS = {  # page -> label in the README's « Valeurs actuelles » line
    "index.html": "accueil FR", "en/index.html": "accueil EN", "entrainer.html": "Entraîner Bird",
    "en/training.html": "Train Bird", "demarche.html": "Notre démarche", "en/approach.html": "Our approach",
    "empreinte.html": "Sobriété", "en/footprint.html": "Frugality", "energie.html": "Énergie", "en/energy.html": "Energy",
    "recherche.html": "Recherche", "en/research.html": "Research", "securite.html": "Sécurité", "en/safety.html": "Safety",
    "documents.html": "Bird Documents", "en/documents.html": "Bird Documents EN", "presse.html": "Presse",
    "en/press.html": "Press", "confidentialite.html": "Politique de confidentialité", "en/privacy.html": "Privacy policy",
    "conditions.html": "Conditions d'utilisation", "en/terms.html": "Terms of use",
}


def test_footer_weights_match_the_readme_measurement():
    """Each page shows the weight and request count last measured with the README method (no stale figure)."""
    readme = (SITE / "README.md").read_text(encoding="utf-8")
    line = next(x for x in readme.splitlines() if "Valeurs actuelles" in x)
    for page, label in FOOTER_WEIGHTS.items():
        html = (SITE / page).read_text(encoding="utf-8")
        w = re.search(r'class="weight-num">(\d+)&nbsp;(Ko|KB)<', html)
        n = re.search(r"(\d+) (?:requêtes|requests)\.", html)
        assert w and n, page
        assert re.search(rf"(?:^|; |: ){re.escape(label)} \**{w.group(1)} {w.group(2)}\** \({n.group(1)}[ )]", line), page
