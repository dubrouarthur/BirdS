"""A change to the palette alone cannot stand in for an edit of a site."""

from copy import deepcopy
from types import SimpleNamespace as Obj

import pytest

from birds.canvas import code, codekit, codemedia, intent, turn
from birds.web import canvas_web, canvas_work, codegit_web

MIXED = ("je veux de la couleur orange sur mon site car c'est Hermès. Et prends des photos d'article "
         "pour compléter le site et les explicatinos")
WHOLE = "je veux que tout le site soit de couleur orange"
RETRY = "non ce n'est pas orange"


def page(*, kit=False, stale=False):
    if kit:
        files = codekit.apply_kit([dict(f) for f in codekit.template_files("landing")])
    else:
        html = '<head><link rel="stylesheet" href="style.css"></head><body><h1>Boutique</h1></body>'
        files = [{"name": "index.html", "lang": "html", "text": html},
                 {"name": "style.css", "lang": "css", "text": ":root{--ink:#123}h1{color:var(--ink)}"}]
    doc = {"v": 1, "kind": "code", "title": "B", "lang": "fr", "blocks": [], "media": {}, "code": code.make_code(files)}
    if stale:
        doc["tokens"] = {"accent": "#E8590C"}
        doc["code"] = intent.site_restyle(doc, doc["tokens"])
    return {"doc": doc, "open": True, "aid": "a1", "version": 7}


def style_only(*_):
    return intent.Decided({"action": "restyle", "style": {"accent": "#E8590C"}}, source="model")


def assert_edit(p, canvas, words, lang):
    assert p is not None and p.mode == "patch" and p.kind == "code" and not p.ops
    assert (p.aid, p.version, p.base) == ("a1", 7, canvas["doc"])
    assert p.design["site_restyle"] and "tokens.css" in p.hint
    assert "360" in p.hint and "1280" in p.hint
    msg = turn.turn_message(p, words, lang)
    assert words in msg and p.hint in msg and "index.html" in msg


@pytest.mark.parametrize(("words", "lang"), [
    (MIXED, "fr"), (WHOLE, "fr"), (RETRY, "fr"),
    ("Mets tout le site en orange", "fr"),
    ("Passe le site en vert et complète les descriptions des articles", "fr"),
    ("Change les couleurs et ajoute des photos", "fr"),
    ("Make the whole website orange", "en"),
    ("It still isn't orange", "en"),
    ("Use green and add product pictures and captions", "en"),
])
@pytest.mark.parametrize("kit", [False, True])
def test_whole_request_goes_to_the_project_even_if_classifier_only_sees_colour(words, lang, kit):
    canvas = page(kit=kit)
    saved = deepcopy(canvas)
    for decider in (None, style_only):
        p = turn.plan(words, canvas, lang, decide=decider)
        assert_edit(p, canvas, words, lang)
        assert saved == canvas


@pytest.mark.parametrize("stale", [False, True])
def test_free_css_is_not_rewritten_by_installing_an_unused_tokens_file(stale):
    canvas = page(stale=stale)
    ask = "Passe le site en orange"
    for plan in (turn.plan(ask, canvas, "fr"), turn.design_plan(ask, canvas["doc"], "code", "a1", 7, None, "fr", style_only)):
        assert_edit(plan, canvas, ask, "fr")


def test_a_project_edit_cannot_escape_the_project_by_mutating_a_snapshot(monkeypatch):
    canvas = dict(page(kit=True), project={"id": "local-test"})
    ask = "Passe le site en vert"
    request = Obj(canvas=canvas)
    p = turn.plan(ask, canvas, "fr")
    assert_edit(p, canvas, ask, "fr")
    monkeypatch.setattr(codegit_web, "STORE", Obj(open=lambda token: token))
    monkeypatch.setenv("BIRD_WORK_LOOP", "1")
    assert canvas_work.wanted(Obj(cfg=Obj()), p, request)


def test_combined_request_enters_picture_planning_and_preserves_every_word():
    assert codemedia.edit_hint(MIXED) == "add"
    canvas = page(stale=True)
    p = canvas_web.plan_for(Obj(canvas=canvas, messages=[]), MIXED, "fr")
    assert_edit(p, canvas, MIXED, "fr")
    assert not codemedia.edit_hint("Prends des photos avec mon téléphone")
    assert codemedia.edit_hint("Ne prends pas de photos pour le site") != "add"


def test_simple_kit_chip_stays_direct_but_not_when_the_kit_is_disconnected_or_overridden():
    canvas = page(kit=True)
    ask = "Passe la couleur principale de la page en vert."
    assert turn.plan(ask, canvas, "fr").mode == "direct"
    for filename, change in (
        ("index.html", lambda s: s.replace("kit.css", "previous.css")),
        ("style.css", lambda s: s + "\n:root {--accent:red} .btn{background:blue}"),
    ):
        custom = deepcopy(canvas)
        target = next(f for f in custom["doc"]["code"]["files"] if f["name"] == filename)
        target["text"] = change(target["text"])
        assert_edit(turn.plan(ask, custom, "fr"), custom, ask, "fr")


def test_unrelated_or_hidden_feedback_does_not_dispatch_a_project():
    assert turn.plan(RETRY, dict(page(), open=False), "fr") is None
    for words in ("Pourquoi mon site n’est pas orange ?", "Je veux une présentation sur Orange.",
                  "Je veux un nouveau site de couleur orange", "I want a website about colors",
                  "Non ce n'est pas Orange qui gère le site", "Je veux un jus d’orange"):
        p = turn.plan(words, page(), "fr")
        assert not p or not (p.design or {}).get("site_restyle")


def test_project_receives_the_compound_edit_even_if_no_photo_is_available(tmp_path, monkeypatch):
    """Local Git project, synthetic unavailability and an Atelier hand-off spy. No service is contacted."""
    from tests.test_work_loop import Ctx, Req
    from tests.test_work_new_project import agent_for

    store = codegit_web.Store(tmp_path / "store", b"x" * 32)
    monkeypatch.setattr(codegit_web, "STORE", store)
    token, repo = store.new("Boutique", {"kind": "bird"})
    request = Req(token)
    request.canvas.update(page(stale=True))
    repo.commit({f["name"]: f["text"].encode() for f in code.files_of(request.canvas["doc"])}, "v7")
    head = repo.ref()
    ctx = Ctx()
    ctx.seconds_left = lambda: 170
    p = turn.plan(MIXED, request.canvas, "fr")
    missing = "Aucun visuel vérifié disponible."
    monkeypatch.setattr(canvas_web, "plan_code_pictures", lambda *a, **k: canvas_web.CodePictures(asked=True, note=missing))
    seen = []

    class ReachedAtelier(Exception):
        pass

    def observe(**kw):
        seen.append(kw)
        raise ReachedAtelier

    request.atelier_turn = observe
    with pytest.raises(ReachedAtelier):
        canvas_work.run_work(agent_for(tmp_path, []), p, request, ctx, user_sent=MIXED,
                             words=MIXED, system="Bird", history=[], lang="fr", mode="demo")
    assert len(seen) == 1 and seen[0]["token"] == token
    assert all(part in seen[0]["prompt"] for part in (MIXED, missing, "style.css", p.hint))
    assert repo.ref() == head and not ctx.events
