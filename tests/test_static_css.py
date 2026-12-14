"""Static stylesheets: every brace closes, and no module reuses another module's class names."""

from __future__ import annotations

import re

import pytest

from birds.web.server import STATIC_DIR

# first-screen.css is a generated copy of the other sheets' first-screen rules (scripts/first_screen_css.mjs)
CSS = sorted(p for p in STATIC_DIR.glob("*.css") if p.name != "first-screen.css")


def _strip(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'", '""', text)


@pytest.mark.parametrize("path", CSS, ids=lambda p: p.name)
def test_braces_balance(path):
    depth = 0
    for n, line in enumerate(_strip(path.read_text(encoding="utf-8")).splitlines(), 1):
        depth += line.count("{") - line.count("}")
        assert depth >= 0, f"{path.name}:{n} closes a brace that was never opened"
    assert depth == 0, f"{path.name} leaves {depth} brace(s) open: the rules after it are ignored"


def _classes(path) -> set[str]:
    """Class names a stylesheet defines rules for (in its selectors, not in its declarations)."""
    text = _strip(path.read_text(encoding="utf-8"))
    out: set[str] = set()
    for sel in re.findall(r"([^{};]+)\{", text):
        if sel.strip().startswith("@"):
            continue
        out |= set(re.findall(r"\.(-?[_a-zA-Z][\w-]*)", sel))
    return out


# shared on purpose: generic utilities and states every module styles in its own scope
SHARED = {
    "icon", "btn", "is-on", "is-done", "is-full", "is-open", "is-active", "is-failed", "is-todo", "is-unavailable",
    "is-busy", "is-error", "is-hidden", "is-current", "is-selected", "is-new", "sr-only", "visually-hidden",
    "is-part", "is-bad", "is-ok", "is-low", "is-running",
    "is-drop", "is-missing",  # states: a drop zone being hovered (app.css, studio.css « Sources »), a source absent here
    # components restyled in another module's own scope: the knowledge card inside a Studio test message
    # (.sd-msg-cards .kb-card), the legal line of the sign-in slot inside the image card (.image-signin .acct-legal)
    "kb-card", "acct-legal",
    # the steps, the plan card and the reasoning fold (app.css), restyled inside the one activity line that
    # answers.css owns (docs/UX.md « Pendant que Bird travaille ») : same scope, loaded after app.css
    "chev", "reasoning-body", "spinner", "step", "steps", "steps-count", "tplan", "tplan-count", "tplan-item",
    "tplan-title", "tplan-wrap",
    "sources", "cite",  # the answer's sources and [n] marks, that answers.css extends (pill, tap area, open state)
    "rf-badge", "rf-bird", "rf-body", "timeline",  # parts of the flight and the steps, set in the one work line (R25)
    # app components that agents.css / canvas.css extend on purpose (the composer, the modal, buttons)
    "agent-pill", "btn-stop", "composer-row", "modal", "switch-label", "btn-label",
    # UI/UX batch A (docs/UX.md « Passe fil et réponse »): the one answer summary restyles the reasoning fold and the
    # failed plan (answers.css, rf-full in its flight line), the thread's code fade and the table bar under
    # « Télécharger ▾ » (modules.css) — the same app components, in the same scope, loaded after app.css
    "reasoning", "tplan-head-icon", "tplan-partial", "rf-full",
    "code-btn-t", "code-lang", "table-wrap", "tbl-actions", "tbl-btn", "tbl-head",
    # « Voir Bird agir » (bird-cursor.js): one state set on the cells (workbook.css, under .wb-c) and on the blocks of a
    # document (canvas.css, under .cv-doc), each sheet styling it in its own scope
    "is-bird-pending", "is-bird-now",
    # the composer and the reflexion menu's option icon, that repo-picker.css scopes its git button and menu under
    "composer", "rf-opt-icon",
    # Existing app components used inside the scoped .ss-head quick-actions menu (chatux.css).
    "chip-icon", "eyebrow", "slash-group", "slash-name", "slash-title",
    # One local logo across two catalogues, one Studio tile in the chat and editor, agent and service cards.
    "is-data-gouv", "sd-tile", "sd-card-name", "sd-card-top",
}


def _component_classes(a: str, b: str) -> set[str]:
    """Only related sheets may restyle a shared component. Its name stays protected everywhere else."""
    pair = {a.removesuffix(".css"), b.removesuffix(".css")}
    native = {"doc-review", "native-alignment", "native-arrange", "native-find", "native-context", "native-filmstrip", "native-guides",
              "native-layout", "native-ribbon", "native-structure", "native-target", "native-word"}
    shared: set[str] = set()
    if pair == {"native-alignment", "native-arrange"}:
        shared.update("na-selecting na-align na-hit nd-tools".split())
    if pair <= native:
        shared.update("""dr dr-side dr-stage dr-title nc-deck nc-dock nc-floating nc-format nc-quick nc-show nc-text
                      ne-actions ne-active ne-add ne-align ne-alignments ne-arrange ne-block ne-editing ne-grid ne-info
                      ne-insert-group ne-italic ne-mode ne-move ne-object ne-paint ne-paper ne-paragraph ne-ready
                      ne-resize ne-review ne-save ne-slide ne-status ne-structure ne-text ne-tools ne-top nf-strip
                      nr-history nr-inserting nt-selection""".split())
    if pair <= native | {"office-frame", "workbook"}:
        shared.update("wb-vtop wb-vtitle wb-ver wb-fsep wb-badge wb-btn".split())
    if pair <= native | {"delivery", "app"}:
        shared.update(("btn-icon", "btn-small", "btn-primary"))
    for left, right, classes in [
        # The meter reflows its host sidebar/header when present. Cloud options
        # are mounted inside the existing web-access form on small screens.
        ("app", "monthly-badge", "side-foot side-avatar side-profile-caret side-open top is-page is-empty is-page-name"),
        ("env-cloud", "env-settings", "sp-web-project sp-web-error"),
        ("app", "delivery", "file-card file-slides card-head card-preview card-title card-meta card-icon card-name"),
        ("app", "canvas", "cv-open"),
        ("app", "workbook", "c2-head"),
        ("app", "reflexion", "btn-tools btn-tools-label composer-count"),
        ("personal", "reflexion", "cm-pct"),
        ("repo-picker", "reflexion", "rp-pill-name"),
        ("studio-chip", "reflexion", "sd-pick sd-pick-name"),
        ("studio", "studio-flow", "sd-hint"),
    ]:
        if pair == {left, right}:
            shared.update(classes.split())
    return shared


def test_component_names_stay_private_outside_their_views():
    for name, owner in [("wb-vtop", "workbook"), ("ne-slide", "doc-review"), ("file-card", "app")]:
        assert name not in _component_classes(owner + ".css", "studio.css")


def test_no_class_is_defined_by_two_modules():
    """A class styled in two module stylesheets collides (« 0. DIAPOSITIVES »): one module renames its own."""
    sheets = {p.name: _classes(p) for p in CSS}
    names = sorted(sheets)
    clashes = []
    for i, a in enumerate(names):
        for b in names[i + 1 :]:
            both = (sheets[a] & sheets[b]) - SHARED
            if both:
                clashes += [f"{c} ({a}, {b})" for c in sorted(both - _component_classes(a, b))]
    assert not clashes, "classes defined in two stylesheets: " + ", ".join(clashes)
