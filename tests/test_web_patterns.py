"""One catalogue, optional examples in the picker and in an actual new project prompt."""

from types import SimpleNamespace

import pytest

from birds.canvas import codekit, turn
from birds.canvas.codekit import web_patterns
from birds.engine import skills
from birds.harness import models
from birds.web import atelier_turn, canvas_web, canvas_work, codegit_web
from birds.workshop import engine


@pytest.mark.parametrize(
    ("lang", "prompt", "title"),
    [
        ("fr", "Un site de 5 pages avec une ouverture de magazine et un sommaire", "Au fil du fleuve"),
        ("en", "A multi-page website with an editorial opening and a table of contents", "Along the river"),
    ],
)
def test_optional_patterns_are_bilingual_and_loaded_on_demand(lang, prompt, title):
    assert codekit.hint(prompt)["patterns"] == ["page-nav", "editorial", "chapter-map"]
    assert set(web_patterns.WEB_PATTERNS) <= set(codekit.schema()["properties"]["patterns"]["items"]["enum"])
    names = skills.for_turn("atelier", engine.MACHINE_TOOLS)
    assert "bird-web-patterns" in names and "bird-web-patterns" not in skills.for_turn("chat")
    guide = skills.render("bird-web-patterns", lang)
    project = skills.render("bird-code-project", lang)
    assert "bird-web-patterns" in project and title not in project and title in guide
    assert len(guide) < 4200
    base = codekit.context({"template": "none", "free": True}, lang)
    selected = codekit.context({"template": "none", "free": True, "patterns": codekit.hint(prompt)["patterns"]}, lang)
    assert 0 < len(selected) - len(base) < 3000
    assert not any(term in guide for term in ("https:", "http:", "<script", "@import", "fetch("))
    catalogue = codekit.catalogue_text(lang, free=True, project=True)
    for name, item in web_patterns.WEB_PATTERNS.items():
        sample = web_patterns.snippet(item, lang)
        assert sample in guide and sample not in catalogue and name in catalogue
        assert sample in codekit.context({"template": "none", "patterns": [name], "free": True}, lang)
        assert sample not in codekit.context({"template": "none", "free": True}, lang)
        assert len(sample) < 1000


@pytest.mark.parametrize(
    "source,attached,expected",
    [
        ("model", False, True),
        ("hint", False, False),
        ("fallback", False, False),
        ("model", True, False),
    ],
)
def test_run_new_passes_only_one_explicit_example_to_a_new_project(monkeypatch, tmp_path, source, attached, expected):
    store = codegit_web.Store(tmp_path / "projects", b"test" * 8)
    monkeypatch.setattr(codegit_web, "STORE", store)
    agent = SimpleNamespace(llm=SimpleNamespace(model_spec=models.BIRD_35B), tok=None, cfg=SimpleNamespace())
    picked = codekit.Picked(template="none", patterns=["editorial", "page-nav"], source=source)
    monkeypatch.setattr(codekit, "resolve_mode", lambda *a, **k: ("model", "structured_outputs"))
    monkeypatch.setattr(codekit, "decide", lambda *a, **k: picked)
    prompt = "Make an editorial website"
    kit = canvas_web.pick_kit(agent, prompt, "en")
    assert kit["free"] and kit["patterns"] == (picked.patterns if source == "model" else [])
    plan = turn.Plan(mode="create", kind="code", aid="a0123456789ab", kit=kit)
    token = store.new("Existing", {"kind": "bird"}, owner="user:42")[0] if attached else None
    request = SimpleNamespace(code_owner=lambda: "user:42", repo={"id": token} if attached else None)
    inspected = []

    def attempt(_agent, _request, _ctx, extra, body, *_):
        assert not store.open(extra["token"]).ref()
        inspected.append(body)
        return "observed"

    monkeypatch.setattr(atelier_turn, "attempt", attempt)
    result = canvas_work.run_new(
        agent, plan, request, None, user_sent=prompt, words=prompt, system="", history=[], lang="en"
    )
    assert result == "observed"
    assert ("Along the river" in inspected[0]) is expected
    assert ("article h2" in inspected[0]) is (not expected and not attached)
    assert 'class="routes"' not in inspected[0]
    assert len(inspected[0]) < 1200
