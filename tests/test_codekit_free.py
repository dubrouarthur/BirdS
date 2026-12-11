"""Bird 35B codes freely (owner 10/12/2026: « il faut laisser le modèle coder »): no template, no kit.css, no
snippets imposed; the 4B keeps the kit."""

from types import SimpleNamespace

from birds.canvas import codekit
from birds.harness import models
from birds.web import canvas_web


def _agent(spec):
    llm = SimpleNamespace(model_spec=spec)
    return SimpleNamespace(llm=llm, tok=None, cfg=SimpleNamespace(cache_salt=None))


def test_the_35b_gets_no_template_and_no_kit(monkeypatch):
    monkeypatch.setattr(codekit, "resolve_mode", lambda *a, **k: ("rules", ""))
    kit = canvas_web.pick_kit(_agent(models.BIRD_35B), "crée un mini jeu sur les chats", "fr")
    assert kit["free"] is True and kit["template"] == "none" and kit["patterns"] == []
    msg = codekit.context(kit, "fr")
    assert "Création libre" in msg and "kit.css" not in msg and "[Modèle" not in msg
    assert "réseau" in msg  # the preview's security constraints stay
    assert "kit Bird" not in codekit.kit_line(kit, "fr")
    assert "Free creation" in codekit.context(kit, "en")


def test_the_4b_keeps_the_kit(monkeypatch):
    monkeypatch.setattr(codekit, "resolve_mode", lambda *a, **k: ("rules", ""))
    kit = canvas_web.pick_kit(_agent(models.BIRD_S_4B), "crée un mini jeu sur les chats", "fr")
    assert not kit.get("free") and kit["template"] == "game"
    assert "kit.css" in codekit.context(kit, "fr")


def test_a_free_page_is_not_given_kit_css():
    files = [{"name": "index.html", "lang": "html", "text": "<html><head></head><body>x</body></html>"}]
    assert codekit.has_kit(codekit.apply_kit(files))  # the kit's path, for comparison
    assert models.BIRD_35B.free_code and not models.BIRD_S_4B.free_code
