"""Follow-ups on an open deliverable (owner's report, 29/11/2026): a follow-up changes THE open page, document or
deck (a new version), never starts the team or a new file unless asked; the canvas files are readable; no « je l'ai
intégré » without a change the harness saw; code patches have room (and SEARCH/REPLACE blocks) not to be cut; the
page's title is its own, not the request's echo."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from birds.canvas import code, convert, intents, turn
from birds.harness import catalog, router
from birds.web import canvas_web, crew_web

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import bench_canvas_followups as B  # noqa: E402

# ------------------------------------------------------------------ the routing (bench cases, offline)


@pytest.mark.parametrize("case", B.FOLLOWUPS, ids=lambda c: f"{c[1]}-{c[3]}-{c[0][:40]}")
def test_followup_routing(case):
    words, kind, shown, want = case
    assert B.followup_ok(case), (words, B.routed(words, kind, shown), want)


def test_the_eight_turns_of_the_report_are_one_line_of_versions_and_no_team():
    assert B.replay() == [(w, w) for _, w in B.REPLAY]


# ------------------------------------------------------------------ the model decides (router « canvas »)


def _agent():
    return SimpleNamespace(cfg=SimpleNamespace(), llm=object())


def _req(words, kind="code", shown=True):
    return B._request(words, kind, shown)


def _with_router(monkeypatch, canvas, modules=None, source="model"):
    seen = {}

    def fake(agent, req, history, **kw):
        seen["artifact"] = getattr(agent, "_open_artifact", None)
        return router.Plan(router.Decision(modules or [], "off", False, source, canvas=canvas))

    monkeypatch.setattr(router, "plan_turn", fake)
    return seen


def test_the_model_makes_an_edit_the_parsers_missed(monkeypatch):
    words = "ajoute des infos pratiques sur la livraison à domicile"  # no part named: the parsers see no edit
    assert canvas_web.plan_for(_req(words), words, "fr") is None
    seen = _with_router(monkeypatch, "edit")
    p = canvas_web.plan_for(_req(words), words, "fr", agent=_agent())
    assert p is not None and p.mode == "patch" and p.kind == "code" and p.version == 4
    desc, hint = seen["artifact"]
    assert desc.startswith("code « Vélos cargo à Paris » v4 (index.html, style.css)") and hint == "none"


def test_an_edit_of_another_object_is_vetoed_even_when_the_model_says_edit(monkeypatch):
    _with_router(monkeypatch, "edit")
    words = "Améliore le style de ce mail : Bonjour Paul, je te relance pour la facture."
    assert canvas_web.plan_for(_req(words, "doc"), words, "fr", agent=_agent()) is None
    assert intents.edit_veto(words, "doc") == "another object"


def test_the_parsers_plan_stands_when_the_model_did_not_answer(monkeypatch):
    _with_router(monkeypatch, "none", source="fallback")
    words = "ajoute une section sur pourquoi des velos cargos a paris"
    p = canvas_web.plan_for(_req(words), words, "fr", agent=_agent())
    assert p is not None and p.mode == "patch"


def test_the_model_says_none_with_a_module_on_an_unnamed_edit(monkeypatch):
    _with_router(monkeypatch, "none", modules=[router.Call("get_weather", {"place": "Lyon"})])
    words = "mets la météo"
    assert intents.edit_ask(words, "code", shown=True)  # « mets … » in four words: an edit for the parsers
    assert canvas_web.plan_for(_req(words), words, "fr", agent=_agent()) is None


def test_the_router_schema_and_prompt_name_the_open_deliverable():
    schema = catalog.decision_schema(canvas=True)
    assert schema["properties"]["canvas"]["enum"] == ["edit", "new", "none", "redo", "deliver"] and "canvas" in schema["required"]
    assert "canvas" not in catalog.decision_schema()["properties"]  # an ordinary turn: unchanged
    msgs = router.messages("ok ajoute le au site web", artifact="code « Vélos » v4 (index.html)",
                           hints=router.Decision(canvas="edit"))  # fmt: skip
    turn_text = msgs[1]["content"]
    assert "Livrable ouvert : code « Vélos » v4 (index.html)" in turn_text and "livrable : edit" in turn_text
    assert '"canvas":"edit"' in msgs[0]["content"]  # a fixed example teaches the field
    assert "Livrable" not in router.messages("météo à Lyon")[1]["content"]


def test_router_validate_reads_canvas_and_drops_an_unknown_value():
    d, _, _ = router.validate({"modules": [], "agent": "off", "needs_web": False, "canvas": "edit"}, "x")
    assert d.canvas == "edit" and d.as_dict()["canvas"] == "edit"
    d, _, _ = router.validate({"modules": [], "agent": "off", "needs_web": False, "canvas": "rewrite"}, "x")
    assert d.canvas == "" and "canvas" not in d.as_dict()


def test_router_decide_with_an_artifact_asks_the_field_and_falls_back_on_the_hint():
    class Llm:
        def __init__(self, text):
            self.text, self.extra = text, None

        def generate(self, prompt, max_tokens, stop, *, extra=None, **_):
            self.extra, self.prompt = extra, prompt
            return {"text": self.text}

    class Tok:
        def apply_chat_template(self, messages, **_):
            return json.dumps(messages, ensure_ascii=False)

    llm = Llm('{"modules":[],"agent":"off","needs_web":false,"canvas":"edit"}')
    d = router.decide(llm, Tok(), "ok ajoute le au site web", artifact="code « V » v4 (index.html)",
                      canvas_hint="none", structured="json_schema")  # fmt: skip
    assert d.canvas == "edit" and "canvas" in json.dumps(llm.extra)
    llm = Llm('{"modules":[],"agent":"off","needs_web":false}')  # left out (prompt mode): the parsers' guess
    d = router.decide(llm, Tok(), "ok ajoute le au site web", artifact="code « V » v4", canvas_hint="edit",
                      structured="json_schema")  # fmt: skip
    assert d.canvas == "edit" and d.meta.get("canvas_fallback")
    d = router.decide(llm, Tok(), "météo à Lyon", structured="json_schema")
    assert d.canvas == ""


# ------------------------------------------------------------------ the Mode Agent stays off on an edit


@pytest.mark.parametrize(
    ("words", "agent", "blocked"),
    [
        ("ajoute une section sur pourquoi des velos cargos a paris", "auto", True),
        ("code le resultat de pourquoi les velos cargos dans le code du site web", "auto", True),
        ("fais une recherche approfondie sur le marché des vélos cargo en Europe", "auto", False),
        ("ajoute une section sur pourquoi des velos cargos a paris", "on", False),  # Mode Agent set to « on »
    ],
)
def test_no_team_on_a_follow_up_edit(words, agent, blocked):
    req = _req(words)
    req.agent = agent
    assert crew_web.edit_followup(req, words, "fr") is blocked


def test_no_team_without_an_open_deliverable_is_unchanged():
    req = B._request("ajoute une section sur pourquoi des velos cargos a paris", None, True)
    assert crew_web.edit_followup(req, req.messages[-1]["content"], "fr") is False


# ------------------------------------------------------------------ the canvas files are readable


def test_read_file_reads_the_open_page(tmp_path):
    from birds.harness.tools.files import read_file

    req = _req("x")
    assert canvas_web.materialize(req.canvas, tmp_path) == ["canvas/index.html", "canvas/style.css"]
    ctx = SimpleNamespace(workspace=tmp_path, config=SimpleNamespace(max_file_bytes=1_000_000), sources=[],
                          used=set(), fetched={})  # fmt: skip
    got = read_file({"path": "index.html"}, ctx)
    assert "<h1>Vélos cargo</h1>" in got
    assert canvas_web.materialize({"doc": B.DOC, "version": 1}, tmp_path / "d") == ["canvas/document.md"]
    assert "Le marché" in (tmp_path / "d" / "canvas" / "document.md").read_text(encoding="utf-8")
    assert canvas_web.materialize(None, tmp_path / "n") == []


# ------------------------------------------------------------------ never « c'est fait » without a change


def test_a_claimed_file_change_nothing_wrote_is_replaced():
    from birds.harness.agent import unmade_claims

    said = "Voici le résultat. Je l'ai intégré dans le fichier index.html existant. Bonne journée !"
    out = unmade_claims(said, [])
    assert "Je l'ai intégré" not in out and "Je n'ai pas modifié index.html" in out and out.startswith("Voici")
    assert unmade_claims("I've updated style.css.", ["out/style.css"]) == "I've updated style.css."
    assert "I did not change style.css" in unmade_claims("I've updated style.css.", [], "en")  # the turn's language
    assert unmade_claims("Ouvrez index.html dans votre navigateur.", []) == "Ouvrez index.html dans votre navigateur."


def test_a_patch_turn_with_no_version_never_says_it_was_done():
    from fastapi.testclient import TestClient

    from tests.test_canvas import _app, _canvas_body, _chat

    claim = "Je l'ai intégré dans le fichier index.html existant, avec la nouvelle section."
    app, _ = _app([claim, claim])  # asked once more for the files: the same claim again
    with TestClient(app) as client:
        events = _chat(client, "ajoute une section sur pourquoi des velos cargos a paris",
                       canvas=_canvas_body(B.CODE, "a0123456789ab", 4))  # fmt: skip
    answer = next(e for e in events if e["type"] == "answer")["content"]
    assert "intégré" not in answer and answer.startswith("Je n'ai pas modifié le code cette fois")
    assert not [e for e in events if e["type"] == "canvas" and e.get("phase") == "final"]


def test_a_page_edit_that_wrote_no_file_is_asked_once_more_for_the_files():
    """Live 10/12/2026 (35B): « Ajoute au site un formulaire de contact » answered « Le formulaire de contact est
    ajouté. » with no file written: the harness asks once more for the files, and the second answer is the version."""
    from fastapi.testclient import TestClient

    from tests.test_canvas import _app, _canvas_body, _chat

    page = ("```html index.html\n<!doctype html><title>Vélos cargo à Paris</title><h1>Vélos cargo</h1>\n"
            "<form><label>Email <input type=email></label><button>Envoyer</button></form>\n```")
    app, _ = _app(["Le formulaire de contact est ajouté.", page])
    with TestClient(app) as client:
        events = _chat(client, "Ajoute au site un formulaire de contact pour les acheteurs.",
                       canvas=_canvas_body(B.CODE, "a0123456789ab", 4))  # fmt: skip
    final = [e for e in events if e["type"] == "canvas" and e.get("phase") == "final"]
    assert final, [e["type"] for e in events]
    files = final[-1]["doc"]["code"]["files"]
    assert "<form>" in next(f["text"] for f in files if f["name"] == "index.html")


def test_a_page_edit_offers_no_calculator():
    """A page's edit offers only the lookups a page may need, never run_python (live 10/12/2026: a « Calcul » that
    counted quotes instead of the contact form)."""
    assert "run_python" not in turn.CODE_TOOLS and "run_code" not in turn.CODE_TOOLS


def test_a_third_file_of_the_same_kind_is_not_offered():
    from birds.harness import Agent, Config, FakeClient
    from tests.test_web import _Tok

    def call(title):
        args = {"title": title, "sections": [{"heading": "A", "body": "b"}]}
        return f'<tool_call>\n{{"name": "make_document", "arguments": {json.dumps(args)}}}\n</tool_call>'

    llm = FakeClient([call("Un"), call("Deux"), call("Trois"), "Voilà."])
    import tempfile

    cfg = Config(workspace=Path(tempfile.mkdtemp()), allowed_tools=("make_document",), max_steps=6)
    agent = Agent(llm, _Tok(), cfg)
    run = agent.run("fais un document sur le vélo")
    made = [s for s in run.steps if s.tool == "make_document" and not s.error]
    assert len(made) <= 2


# ------------------------------------------------------------------ code patches are not cut


def test_search_replace_blocks_change_a_long_file():
    base = [{"name": "index.html", "lang": "html", "text": "<body>\n  <h1>Vélos</h1>\n  <footer>x</footer>\n</body>"}]
    edit = ("<<<<<<< SEARCH\n<footer>x</footer>\n=======\n  <section><h2>Pourquoi</h2></section>\n  <footer>x</footer>\n"
            ">>>>>>> REPLACE")  # fmt: skip
    found = code.parse_files(f"```html index.html\n{edit}\n```")
    out, refused = code.merge(base, found["files"], {"index.html"})
    assert not refused and "<section><h2>Pourquoi</h2></section>" in out[0]["text"]
    assert out[0]["text"].startswith("<body>\n  <h1>Vélos</h1>") and "SEARCH" not in out[0]["text"]
    bad = "<<<<<<< SEARCH\n<nav>absent</nav>\n=======\n<nav>y</nav>\n>>>>>>> REPLACE"
    out, refused = code.merge(base, [{"name": "index.html", "lang": "html", "text": bad}], {"index.html"})
    assert refused == ["index.html"] and out[0]["text"] == base[0]["text"]  # never guessed
    assert code.apply_edits("a\nb", "<<<<<<< SEARCH\nb\n=======\nc\n")[0] is None  # still being written


def test_a_code_patch_has_room_for_the_files_it_was_shown():
    big = {"kind": "code", "title": "T", "code": {"files": [
        {"name": "index.html", "lang": "html", "text": "<p>x</p>\n" * 900},
        {"name": "style.css", "lang": "css", "text": "p{}\n" * 600}]}}  # fmt: skip
    p = turn.Plan("patch", "code", "a0123456789ab", big, 2)
    assert turn.answer_tokens(p) > turn.CANVAS_MAX_TOKENS and turn.answer_tokens(p) <= turn.CODE_PATCH_MAX_TOKENS
    assert turn.answer_tokens(turn.Plan("patch", "deck", "a0123456789ab", B.DECK, 2)) == turn.CANVAS_MAX_TOKENS
    assert "SEARCH" in turn.turn_message(p, "améliore le design", "fr")


# ------------------------------------------------------------------ the page's own title


def test_the_title_is_the_pages_own_not_the_requests_echo():
    words = B.REPLAY[0][0]
    html = "<!doctype html><title>Vélos cargo à Paris</title><h1>Roulez léger</h1>"
    p = turn.Plan("create", "code", "a0123456789ab")
    doc = turn.compute_for(p, words, "fr")(f"```html index.html\n{html}\n```")
    assert doc["title"] == "Vélos cargo à Paris"
    doc = turn.compute_for(p, words, "fr")("```html index.html\n<h1>Roulez <em>léger</em></h1>\n```")
    assert doc["title"] == "Roulez léger"
    assert convert.subject(words) == "Les velo cargo"  # the last fallback: no « pour vendre … » in it


# ------------------------------------------------------------------ the eight turns through the real web stack

PAGE = ("<!doctype html><html><head><title>Vélos cargo à Paris</title><link rel=\"stylesheet\" href=\"style.css\">"
        "</head><body>\n<h1>Vélos cargo</h1>\n<footer>Paris</footer>\n</body></html>")  # fmt: skip
TURNS = [
    f"Voici :\n```html index.html\n{PAGE}\n```\n```css style.css\nh1 {{ color: #234 }}\n```",
    "```css style.css\nh1 { color: #234 }\nimg { max-width: 100% }\n```",
    "```css style.css\nh1 { color: #234 }\nimg { max-width: 100% }\nbody { background: #f6f3ee }\n```",
    "```css style.css\nh1 { color: #234 }\nimg { max-width: 100% }\nbody { background: #f6f3ee }\n"
    "@media (prefers-reduced-motion: no-preference) { h1 { transition: color .3s } }\n```",
    '```html index.html\n<<<<<<< SEARCH\n<footer>Paris</footer>\n=======\n<section id="pourquoi"><h2>Pourquoi des '
    "vélos cargo à Paris</h2></section>\n<footer>Paris</footer>\n>>>>>>> REPLACE\n```",
    "```html index.html\n<<<<<<< SEARCH\n<h2>Pourquoi des vélos cargo à Paris</h2>\n=======\n<h2>Pourquoi des vélos "
    "cargo à Paris</h2><p>Moins de voitures en ville.</p>\n>>>>>>> REPLACE\n```",
    "```html index.html\n<<<<<<< SEARCH\n<p>Moins de voitures en ville.</p>\n=======\n<p>Moins de voitures en ville."
    "</p><ul><li>Livraisons</li></ul>\n>>>>>>> REPLACE\n```",
    "```css style.css\nh1 { color: #234 }\nimg { max-width: 100% }\nbody { background: #f6f3ee }\n"
    "@media (prefers-reduced-motion: no-preference) { h1 { transition: color .3s } }\n#pourquoi { padding: 2rem }\n```",
]


def test_replay_of_the_owners_conversation_through_the_web_stack(monkeypatch):
    from fastapi.testclient import TestClient

    from tests.test_canvas import _app
    from tests.test_web import post_chat

    monkeypatch.setattr(canvas_web, "pick_kit", lambda *a, **k: None)  # the kit is another test's subject
    # Albatros reviews its answer once (a second generation of the same turn): it keeps the same text here
    app, llm = _app([t for t in TURNS for _ in (0, 1)])
    history, canvas, versions, aids = [], None, [], set()
    with TestClient(app) as client:
        for words, _ in B.REPLAY:
            history.append({"role": "user", "content": words})
            body = {"messages": list(history), "lang": "fr", "agent": "auto", "reflexion": "albatros"}
            if canvas:
                body["canvas"] = canvas
            events = post_chat(client, body)
            kinds = {e["type"] for e in events}
            assert not {k for k in kinds if k.startswith("agent")}, (words, kinds)  # never the team
            steps = [e for e in events if e["type"] == "step"]
            assert not [s for s in steps if str(s.get("tool", "")).startswith("make_")], words
            final = [e for e in events if e["type"] == "canvas" and e["phase"] == "final"]
            assert len(final) == 1, words
            f = final[0]
            aids.add(f["aid"])
            versions.append(f["base"])
            answer = next(e for e in events if e["type"] == "answer")
            history.append({"role": "assistant", "content": answer["content"]})
            canvas = {"aid": f["aid"], "version": (f["base"] or 0) + 1, "doc": f["doc"], "open": True}
            if f["base"]:
                # a section added is named (« Section « … » ajoutée à la page (index.html +1 −0). »), else the diff
                assert re.match(r"(?:Nouvelle version du code|Section « .+ » ajoutée à la page) ", answer["content"]), \
                    answer["content"]
    assert len(aids) == 1 and versions == [None, 1, 2, 3, 4, 5, 6, 7]  # v1 → v8, one artifact
    assert canvas["doc"]["title"] == "Vélos cargo à Paris"
    html = next(x["text"] for x in canvas["doc"]["code"]["files"] if x["name"] == "index.html")
    assert "<li>Livraisons</li>" in html and "SEARCH" not in html
