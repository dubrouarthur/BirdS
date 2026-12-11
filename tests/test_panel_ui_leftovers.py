"""Leftovers of the 11/12/2026 production: the Session panel never covers the canvas, the canvas header on a phone,
the working zone keeps one height, the shots script does not read the storage from the sandboxed preview frame.
The geometry itself is measured in Chromium (scripts/session_panel_shots.cjs, docs/measures/session-panel-2026-12-11.md)."""

from __future__ import annotations

import re
from pathlib import Path

from birds.web.assets import STATIC_DIR

ROOT = Path(__file__).resolve().parents[1]


def _rule(css: str, selector: str) -> str:
    """The declarations of the first rule whose selector list is exactly ``selector`` (whitespace folded)."""
    for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", re.sub(r"/\*.*?\*/", "", css, flags=re.S)):
        if " ".join(sel.split()) == selector:
            return " ".join(body.split())
    raise AssertionError(f"no rule {selector!r}")


def test_three_columns_in_one_order_and_a_drawer_that_stops_at_the_canvas():
    panel = (STATIC_DIR / "session-panel.css").read_text()
    canvas = (STATIC_DIR / "canvas.css").read_text()
    assert "order: 2" in _rule(canvas, ".cv, .cv-resizer")
    assert "order: 3" in _rule(panel, '.sp[data-mode="rail"]')
    beside = _rule(panel, '.sp[data-mode="drawer"][data-cv]')
    # a column of no width between the chat and the canvas: over the chat, never over the preview
    assert "order: 1" in beside and "position: relative" in beside
    assert "inline-size: 340px" in beside and "margin-inline-start: -340px" in beside
    assert "display: none" in _rule(panel, ".sp-rail-cv .sp-chip-fact")  # the narrow chat's bar keeps its buttons
    assert "clip-path: inset(50%)" in _rule(panel, ".sp-rail-cv #btn-tools > span")  # … and its composer its send button


def test_the_panel_script_follows_the_canvas_without_inline_style():
    src = (STATIC_DIR / "session-panel.js").read_text()
    assert "D.panelMode(" in src and "D.opensByItself(" in src and "D.closesForCanvas(" in src
    assert 'toggleAttribute("data-cv"' in src and '"sp-rail-cv"' in src
    assert ".style." not in src  # CSP: placement is the sheet's work


def test_the_canvas_header_on_a_phone_clears_the_top_edge_and_keeps_its_tag():
    css = re.sub(r"/\*.*?\*/", "", (STATIC_DIR / "canvas.css").read_text(), flags=re.S)
    phone = css[css.rindex("@media (max-width: 640px)"):]
    assert "padding-block: calc(10px + var(--safe-t, 0px)) 8px" in " ".join(phone.split())
    assert re.search(r"\.cv-tabs > \.cv-gitchip \{\s*flex: 0 1 auto;", phone)  # the project chip gives way first
    assert re.search(r"\.cv-lang \{\s*flex: none;", phone)


def test_the_working_zone_reserves_the_reasoning_slot():
    css = (STATIC_DIR / "work-view.css").read_text()
    js = (STATIC_DIR / "activity.js").read_text()
    assert 'classList.toggle("wk-reserve", !writing && (!!turn.thinking || live || !!peek))' in js
    for name in ("wk-sub", "wk-sub-ctx", "wk-sub-slow", "wk-peek"):
        assert re.search(rf'class: "[^"]*\b{name}\b', js), name
    assert "block-size: 3em" in _rule(css, ".wk-reserve .wk-peek")
    assert "block-size: 20px" in _rule(css, ".wk-reserve .wk-sub:not([hidden])")
    # the three states add up to the same height: 6 px + 3 em (0.9 rem) under the activity line
    assert "calc(3em - 22px)" in _rule(css, ".wk-reserve:has(.wk-sub-ctx:not(:empty), .wk-sub-slow:not([hidden])) .wk-peek")
    assert "calc(2.7rem - 16px)" in _rule(css, ".wk-reserve:not(:has(.wk-peek:not([hidden])))::after")


def test_the_shots_script_leaves_the_sandboxed_preview_frame_alone():
    src = (ROOT / "scripts" / "session_panel_shots.cjs").read_text()
    init = src[src.index("addInitScript"):]
    assert init.index("if (window.top !== window) return;") < init.index("localStorage.setItem")
