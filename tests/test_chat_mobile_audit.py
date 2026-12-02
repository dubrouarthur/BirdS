"""Chat on phones, performance and accessibility (mobile audit, 02/12/2026; docs/measures/
chat-mobile-perf-a11y-2026-12-02.md): the rules the browser tests (tests/e2e/chat_mobile_audit.spec.js) rely on."""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from birds.web import assets
from birds.web.server import STATIC_DIR, create_app
from tests.test_web import settings

CSS = (STATIC_DIR / "app.css").read_text(encoding="utf-8")
CANVAS_CSS = (STATIC_DIR / "canvas.css").read_text(encoding="utf-8")


def rule(css: str, selector: str) -> str:
    """The body of the first rule whose selector list is exactly `selector`."""
    m = re.search(r"(?:^|\n)\s*" + re.escape(selector) + r"\s*\{([^}]*)\}", css)
    assert m, selector
    return m.group(1)


@pytest.fixture
def client():
    with TestClient(create_app(settings())) as c:
        yield c


def test_the_brand_fonts_are_not_preloaded(client):
    # measured on 02/12/2026 (Pixel 7, 4G 1.6 Mb/s, CPU x4): preloading the two latin faces made them compete with
    # the style sheet and the first modules: FCP 1.88 -> 2.11 s and LCP 2.52 -> 3.96 s (the headline waited for the
    # strings). Kept off; the faces still come from the style sheet with font-display: swap.
    html = client.get("/").text
    assert f'v/{assets.version()}/first-screen.css' in html
    assert 'as="font"' not in html


def test_the_window_never_scrolls_and_text_zoom_reaches_every_text():
    assert "overflow: hidden" in rule(CSS, "html")
    body = rule(CSS, "body")
    assert "overflow: clip" in body and "position: relative" in body
    assert re.search(r"font:\s*1rem/1\.6", body), "the body's size follows the browser's font size"
    assert "position: relative" in rule(CSS, ".turn-user")  # its sr-only heading stays in the turn


def test_safe_areas_are_all_defined_and_the_header_clears_the_notch():
    assert "--safe-t: env(safe-area-inset-top" in CSS
    top = rule(CSS, ".top")
    assert "var(--safe-l)" in top and "var(--safe-r)" in top


def test_jump_to_the_end_is_centred_and_44_px_to_the_finger():
    jump = rule(CSS, ".btn-jump")
    assert "margin-inline: auto" in jump and "inset-inline: 0" in jump
    size = int(re.search(r"inline-size:\s*(\d+)px", jump).group(1))
    inset = int(re.search(r"inset:\s*-(\d+)px", rule(CSS, ".btn-jump::before")).group(1))
    assert size + 2 * inset >= 44


def test_a_400_percent_zoom_keeps_the_header():
    m = re.search(r"@media \(max-height: 300px\) \{(.*?)\n\}", CSS, re.S)
    assert m
    assert "html.kb-open .top" in m.group(1)
    assert not re.search(r"(?m)^\s*\.top\s*\{\s*display:\s*none", m.group(1))  # never the header for every short view


def test_canvas_block_tools_are_quieter_in_colour_not_in_opacity():
    tools = rule(CANVAS_CSS, ".cv-block-tools")
    assert "opacity: 0.55" not in tools and "color: var(--muted)" in tools


def test_the_composer_has_a_keyboard_focus_ring_and_stop_keeps_the_send_circle():
    assert ".kb-nav .composer:has(textarea:focus-visible)" in CSS
    stop = rule(CSS, ".btn-stop")
    assert "border-radius: 50%" in stop and "inline-size: 36px" in stop
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    assert '<span class="sr-only" data-i18n="composer.stop">' in html


def test_past_turns_stay_out_of_layout():
    assert "content-visibility: auto" in rule(CSS, ".conversation > .turn:not(:nth-last-child(-n + 2))")
