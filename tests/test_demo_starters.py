"""Every starter card of the empty chat leads somewhere in the demo: its prompt (as the card fills the message box,
in French and in English) runs against DemoBackend and the answer shows a module (a widget, a chart or a canvas),
never the « not part of the demo recording » dead end (mobile audit 2026-12-02)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "birds" / "web" / "static"


def _starters() -> list[str]:
    src = (STATIC / "quick-actions.js").read_text(encoding="utf-8")
    keys: list[str] = []
    for block in re.findall(r"\{[^{}]*?\}", src):
        key = re.search(r'key:\s*"([\w.-]+)"', block)
        if key and re.search(r"\bstarter:\s*true", block):
            keys.append(key.group(1))
    return keys


def _strings() -> dict[str, dict[str, str]]:
    src = (STATIC / "i18n.js").read_text(encoding="utf-8")
    fr_at, en_at = src.index("fr: {") if "fr: {" in src else 0, src.index("en: {")
    out: dict[str, dict[str, str]] = {"fr": {}, "en": {}}
    for lang, part in (("fr", src[fr_at:en_at]), ("en", src[en_at:])):
        for k, v in re.findall(r'^\s*"([\w.-]+)":\s*"((?:[^"\\]|\\.)*)"', part, re.M):
            out[lang].setdefault(k, json.loads(f'"{v}"'))
    return out


def _prompt(strings: dict[str, str], key: str) -> str:
    """The words the card puts in the box: the demo's own prompt when the catalogue has one (app.js pickSlash)."""
    return strings.get(f"qa.{key}.tpl.demo") or strings[f"qa.{key}.tpl"]


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient

    from birds.web.backends import DemoBackend
    from birds.web.server import create_app
    from birds.web.settings import Settings

    app = create_app(Settings(rate_limit=0), demo=DemoBackend(delay=0))
    with TestClient(app) as c:
        yield c


def _events(c, words: str, lang: str) -> list[dict]:
    body = {"messages": [{"role": "user", "content": words}], "lang": lang}
    r = c.post("/api/chat", headers={"X-Bird-Mode": "demo"}, json=body)
    return [json.loads(ln[5:]) for ln in r.text.splitlines() if ln.startswith("data:") and ln[5:].strip().startswith("{")]


def test_the_catalogue_has_starters():
    keys = _starters()
    assert len(keys) >= 6 and "search" in keys, keys


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_every_starter_shows_a_module_in_the_demo(client, lang):
    strings = _strings()[lang]
    empty = []
    for key in _starters():
        if f"qa.{key}.tpl" not in strings:
            continue  # a card that opens a menu, not a prompt
        words = _prompt(strings, key)
        evs = _events(client, words, lang)
        answer = next((e for e in reversed(evs) if e.get("type") == "answer"), {})
        text = json.dumps(answer, ensure_ascii=False)
        module = any(e.get("type") in ("widget", "canvas", "chart") for e in evs) or any(
            answer.get(k) for k in ("widgets", "charts", "canvas", "draft_email", "web_images")
        )
        # a card with nothing in it is a dead end too (audit 4: the English research card said « No work found »)
        hollow = any(isinstance(w.get("items"), list) and not w["items"] for w in answer.get("widgets") or [])
        if (not module or hollow or "not part of the demo recording" in text
                or "ne fait pas partie de l'enregistrement" in text):  # fmt: skip
            empty.append((key, words))
    assert not empty, f"starters with no module in the demo ({lang}): {empty}"


def test_an_openalex_search_replays_whatever_the_word_order():
    """OpenAlex matches the words of ``search`` in any order: the English starter (« sodium-ion batteries ») replays
    the answer recorded for the French one (« batteries sodium-ion »); other providers are never folded."""
    from birds.web.demo_widgets import _opendata, _words_folded

    base = ("https://api.openalex.org/works?search={}&per_page=6&select=id%2Cdoi%2Cdisplay_name%2Cpublication_year"
            "%2Ccited_by_count%2Cauthorships%2Cprimary_location%2Copen_access%2Ctype")  # fmt: skip
    fr, en = _opendata(base.format("batteries+sodium-ion")), _opendata(base.format("sodium-ion+batteries"))
    assert fr and en == fr and en["results"]
    assert _opendata(base.format("sodium+batteries")) is None  # other words: not recorded, never invented
    assert _words_folded("https://fr.wikipedia.org/w/index.php?search=b+a") is None
