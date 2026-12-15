"""Bird's drawings (draw_scene): the primitives, the scene checks, the whitelisted SVG (fuzzed with hostile text), the
alt text, the edits and versions, the tool with a scripted composer, the router's veto and grounding."""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET  # noqa: N817
from pathlib import Path
from types import SimpleNamespace

import pytest

from birds.harness import Config, Context
from birds.harness import draw as D
from birds.harness import draw_build as B
from birds.harness import draw_intents as DI
from birds.harness import draw_lib as L
from birds.harness import router as R
from birds.harness.guard import ToolError
from birds.harness.tools import TOOLS

HOSTILE = ['</text><script>alert(1)</script>', '"><svg onload=alert(1)>', "&amp; &lt; &#x3C;", "javascript:alert(1)",
           "url(https://evil.example/x.png)", "<image href='http://x'/>", "a\x00b\nc\td", "é" * 100]  # fmt: skip


def scene(*items, bg="day", ground="grass", **kw):
    s, _ = D.normalize({"title": "Test", "background": bg, "ground": ground, "items": list(items), **kw})
    return s


def all_text(node) -> list[str]:
    if isinstance(node, str):
        return [node]
    return [t for c in node[2:] for t in all_text(c)]


# ---------------------------------------------------------------- primitives and rendering


def test_every_primitive_renders_inside_the_whitelist():
    for k, p in L.PRIMS.items():
        it = {"kind": k, "x": 50, "y": 60, "size": 30, **({"text": "Bird"} if k == "text" else {})}
        s = scene(it, bg="white", ground="none")
        assert s is not None, k
        nodes = D.render(s, title=k, alt="x")
        assert D.check_nodes(nodes), k
        svg = D.to_svg(nodes)
        assert "http" not in svg and "href" not in svg and "script" not in svg and "style=" not in svg, k
        assert p.hidden or (p.fr and p.en), k  # a pose or a variant (« cat@stand ») is named by its kind


def test_the_standalone_file_carries_its_light_colours_and_no_outside_reference():
    s = D.compose_rules("dessine une maison, un arbre et un soleil")
    svg = D.to_svg(D.render(s, title=s["title"], alt=D.describe(s)), standalone=True)
    assert svg.startswith("<svg xmlns=\"http://www.w3.org/2000/svg\"") and "<style>" in svg
    assert svg.count("http") == 1  # the SVG namespace only
    # the only reference: the styles' own filters, inside the file (« url(#dr-fx-crayon) »)
    assert "url(" not in re.sub(r"url\(#dr-fx-[a-z]+\)", "", svg) and "href" not in svg and "<script" not in svg and "<image" not in svg
    assert ".dr-c-yellow .dr-f-m{fill:#f2c230}" in svg


@pytest.mark.parametrize("bad", HOSTILE)
def test_hostile_labels_titles_and_texts_are_escaped_or_dropped(bad):
    s = scene({"kind": "sign", "x": 50, "y": 66, "size": 30, "text": bad, "label": bad},
              {"kind": "text", "x": 50, "y": 20, "size": 8, "text": bad}, title=bad)
    nodes = D.render(s, title=s["title"], alt=D.describe(s))
    assert D.check_nodes(nodes)
    svg = D.to_svg(nodes, standalone=True)
    # the words stay text: parsed back, the file holds only whitelisted elements and attributes, no link
    root = ET.fromstring(svg)
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        assert tag in D.TAGS or tag == "style", tag
        for k, v in el.attrib.items():
            assert k in D.ATTRS or k in ("width", "height"), k
            assert "http" not in v and "url(" not in v and not k.startswith("on")
    for t in all_text(nodes):
        assert "<" not in t and ">" not in t and "\x00" not in t
        assert len(t) <= 400


def test_the_node_check_refuses_links_scripts_handlers_and_urls():
    ok = ["svg", {"viewBox": "0 0 800 600"}, ["circle", {"cx": "1", "cy": "1", "r": "2", "class": "dr-f-m"}]]
    assert D.check_nodes(ok)
    for bad in (["svg", {}, ["script", {}, "alert(1)"]], ["svg", {}, ["image", {"href": "http://x"}]],
                ["svg", {}, ["circle", {"onclick": "x()"}]], ["svg", {}, ["rect", {"class": "url(#x)"}]],
                ["svg", {}, ["g", {"style": "fill:red"}]], ["svg", {}, ["foreignObject", {}]],
                ["svg", {}, ["path", {"d": "M0 0\"/><script>"}]]):  # fmt: skip
        assert not D.check_nodes(bad), bad


def test_the_size_limits_hold_with_24_of_the_largest_primitive():
    items = [{"kind": "cow", "x": 4 * i, "y": 60 + (i % 10), "size": 20} for i in range(30)]
    s = scene(*items)
    assert len(s["items"]) == D.MAX_ITEMS
    w = D.widget(s, history=[s] * 19)
    assert len(D.to_svg(w["nodes"], standalone=True).encode()) <= D.MAX_SVG_BYTES
    assert len(json.dumps(w, ensure_ascii=False, separators=(",", ":"))) <= D.MAX_DRAW_BYTES
    assert 12 <= len(w["scene"]["items"]) <= D.MAX_ITEMS and len(w["history"]) < 19  # trimmed to fit, oldest first


# ---------------------------------------------------------------- the scene: aliases, clamps, layout rules


def test_normalize_aliases_clamps_snaps_and_reports_unknown_kinds():
    s, dropped = D.normalize({"title": "x" * 200, "background": "nope", "ground": "??", "items": [
        {"kind": "Mouton", "x": 500, "y": -4, "size": 900, "color": "Bleu"},
        {"kind": "kangourou", "x": 10, "y": 10, "size": 10},
        {"kind": "sun", "x": 80, "y": 70, "size": 18},
        {"kind": "sun", "x": 80, "y": 70, "size": 18},
        {"kind": "road", "x": 0, "y": 0, "size": 5},
        "not an item"]})  # fmt: skip
    assert dropped == ["kangourou"]
    kinds = [i["kind"] for i in s["items"]]
    assert kinds.count("sun") == 1 and "sheep" in kinds
    sheep = next(i for i in s["items"] if i["kind"] == "sheep")
    sun = next(i for i in s["items"] if i["kind"] == "sun")
    assert 50 < sheep["x"] < 100 and sheep["y"] >= D.HORIZON and sheep["size"] == 80 and sheep["color"] == "blue"
    assert sun["y"] < D.HORIZON  # the sun never sets under the grass
    assert s["ground"] == "road" and s["background"] in D.BACKGROUNDS and len(s["title"]) <= D.MAX_TITLE
    assert s["items"][0]["kind"] == "sun"  # back to front: the sky first


def test_nothing_drawable_is_no_scene():
    assert D.normalize({"items": [{"kind": "kangourou"}]})[0] is None
    assert D.normalize("x")[0] is None and D.normalize({"items": "x"})[0] is None
    assert D.compose_rules("dessine-moi un kangourou") is None


@pytest.mark.parametrize("ask,kinds", [
    ("dessine-moi un mouton", {"sheep"}), ("dessine trois ballons rouges", {"balloon"}),
    ("draw a red car on a road", {"car"}), ("un dessin pour l'anniversaire de ma fille : un gâteau et des ballons",
                                            {"cake", "balloon", "gift"}),
])  # fmt: skip
def test_the_rules_composer_draws_what_the_words_name(ask, kinds):
    s = D.compose_rules(ask, lang="en" if ask.startswith("draw") else "fr")
    have = {i["kind"] for i in s["items"]}
    assert kinds <= have
    if "trois" in ask:
        balloons = [i for i in s["items"] if i["kind"] == "balloon"]
        assert len(balloons) == 3 and all(b.get("color") == "red" for b in balloons)
    if "road" in ask:
        assert s["ground"] == "road" and next(i for i in s["items"] if i["kind"] == "car")["color"] == "red"
    assert "child" not in have  # « ma fille » is who it is for, not a thing to draw


def test_words_that_are_not_things_are_not_drawn():
    assert D.named("un chat en train de dormir") == [{"kind": "cat", "count": 1, "color": None, "word": "chat"}]
    assert [w["kind"] for w in D.named("une voiture rouge")] == ["car"]  # « rouge » is a colour, not a goldfish
    assert D.named("esquisse un logo avec le nom « Atelier Lune »") == []  # the name's words are its text
    assert D.text_in("esquisse un logo avec le nom « Atelier Lune »") == "Atelier Lune"


def test_the_anchoring_guard_adds_what_the_request_names_and_nothing_else():
    s = scene({"kind": "house", "x": 50, "y": 66, "size": 30})
    got, added = D.anchor(s, "dessine une maison, un arbre et un soleil")
    assert set(added) == {"tree", "sun"} and {"house", "tree", "sun"} <= {i["kind"] for i in got["items"]}
    same, none = D.anchor(got, "dessine une maison, un arbre et un soleil")
    assert none == [] and same == got


def test_the_alt_text_comes_from_the_scene_in_both_languages():
    s = scene({"kind": "sheep", "x": 50, "y": 68, "size": 30}, {"kind": "sun", "x": 82, "y": 14, "size": 18},
              {"kind": "cloud", "x": 20, "y": 12, "size": 12}, {"kind": "cloud", "x": 40, "y": 10, "size": 12})
    fr = D.describe(s, "fr")
    assert fr.startswith("Dessin : un mouton blanc au centre sur l'herbe") and "deux nuages blancs" in fr
    assert "un soleil jaune en haut à droite" in fr and fr.endswith("un ciel de jour.")
    en = D.describe(s, "en")
    assert en.startswith("Drawing: a white sheep in the centre on the grass") and "two white clouds" in en
    assert len(D.items_list(s)) == 4


# ---------------------------------------------------------------- edits, versions, asks


@pytest.mark.parametrize("words,check", [
    ("ajoute un soleil", lambda o, n: any(i["kind"] == "sun" for i in n["items"])),
    ("plus grand", lambda o, n: n["items"][D.main_index(n)]["size"] > o["items"][D.main_index(o)]["size"]),
    ("mets-le en bleu", lambda o, n: n["items"][D.main_index(n)].get("color") == "blue"),
    ("enlève les nuages", lambda o, n: not any(i["kind"] == "cloud" for i in n["items"])),
    ("fais-en une scène de nuit", lambda o, n: n["background"] == "night" and any(i["kind"] == "moon" for i in n["items"])),
    ("retourne le mouton", lambda o, n: next(i for i in n["items"] if i["kind"] == "sheep").get("flip") is True),
    ("ajoute un arbre à gauche", lambda o, n: next(i for i in n["items"] if i["kind"] == "tree")["x"] < 34),
    ("make it bigger", lambda o, n: n["items"][D.main_index(n)]["size"] > o["items"][D.main_index(o)]["size"]),
    ("add a rainbow", lambda o, n: any(i["kind"] == "rainbow" for i in n["items"])),
    ("mets-le en rouge et ajoute deux nuages", lambda o, n: n["items"][D.main_index(n)].get("color") == "red"
     and sum(i["kind"] == "cloud" for i in n["items"]) == 3),
])  # fmt: skip
def test_edits_are_read_and_applied(words, check):
    old = D.compose_rules("dessine-moi un mouton")
    ops = D.parse_edit(words, old)
    assert ops, words
    new, _ = D.apply_ops(old, ops)
    assert new is not None and check(old, new), (words, ops)


@pytest.mark.parametrize("words", ["Pourquoi le ciel est bleu ?", "merci !", "ok", "c'est joli", "trace sin(x)",
                                   "écris un poème sur ce mouton", "météo à Lyon demain", "what is the capital of Peru?"])
def test_an_ordinary_reply_after_a_drawing_is_no_edit(words):
    assert D.parse_edit(words, D.compose_rules("dessine-moi un mouton")) is None


def test_ops_written_by_a_model_are_checked():
    old = D.compose_rules("dessine-moi un mouton")
    new, notes = D.apply_ops(old, [{"op": "add", "kind": "kangourou"}, {"op": "set", "target": "sheep", "color": "pink",
                                    "scale": 99}, {"op": "background", "value": "space"}, "junk", {"op": "nope"}])  # fmt: skip
    assert notes == ["kangourou"] and new["background"] == "space" and new["ground"] == "none"
    sheep = next(i for i in new["items"] if i["kind"] == "sheep")
    assert sheep["color"] == "pink" and sheep["size"] <= 80
    assert D.apply_ops(old, [{"op": "remove", "kind": "castle"}]) == (None, [])


def test_asks_are_whole_requests_the_edit_parser_reads_again():
    s = D.compose_rules("dessine-moi un mouton")
    asks = D.asks(s)
    assert 2 <= len(asks) <= 3 and asks[0] == "Une autre version"
    for a in asks:
        assert D.parse_edit(a, s) is not None, a
    assert all(D.parse_edit(a, s) for a in D.asks(D.compose_rules("draw me a sheep", lang="en"), "en"))


def test_previous_drawing_reads_the_app_echo_and_checks_it_again():
    s = D.compose_rules("dessine-moi un mouton")
    hist = [{"role": "user", "content": "dessine-moi un mouton"},
            {"role": "assistant", "content": "Voici.", "drawing": {"scene": s, "version": 3, "history": [s, {"x": 1}]}}]
    got = D.previous_drawing(hist)
    assert got["version"] == 3 and got["scene"] == s and got["history"] == [s]
    hist[1]["drawing"] = {"scene": {"items": [{"kind": "<script>"}]}}
    assert D.previous_drawing(hist) is None
    assert D.previous_drawing([{"role": "assistant", "content": "x"}]) is None


# ---------------------------------------------------------------- the tool


def ctx(request: str, lang: str = "fr", **kw) -> Context:
    c = Context(config=Config(workspace=Path(".")), http=None, lang=lang, request=request)
    for k, v in kw.items():
        setattr(c, k, v)
    return c


class FakeLLM:
    def __init__(self, *answers):
        self.answers, self.prompts, self.extras = list(answers), [], []

    def generate(self, prompt, max_tokens, stop, deadline=None, extra=None):
        self.prompts.append(prompt)
        self.extras.append(extra)
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return {"text": a, "completion_tokens": 50}


class Tok:
    def apply_chat_template(self, messages, **kw):
        return "\n".join(m["content"] for m in messages) + "\n"


def test_the_tool_draws_a_new_drawing_from_the_words_without_a_model():
    c = ctx("dessine-moi un mouton")
    out = TOOLS["draw_scene"]({"subject": "un mouton"}, c)
    w = c.step_info["widget"]
    assert w["type"] == "draw" and w["version"] == 1 and w["origin"] == "rules"
    assert any(i["kind"] == "sheep" for i in w["scene"]["items"]) and D.check_nodes(w["nodes"])
    assert "Dessin affiché" in out and "ASCII" in out and w["source"]["license"].startswith("Libre")


@pytest.mark.parametrize("words,style", [
    ("dessine un chat", "crayon"), ("dessine un chat à main levée", "crayon"),
    ("draw a cat, hand drawn", "crayon"), ("dessine un chat au crayon gris", "pencil"),
    ("dessine un chat en aplats", "flat"), ("dessine un chat à l’aquarelle", "watercolor"),
    ("dessine un chat à colorier", "line"),
])
def test_new_drawings_use_stable_strokes_unless_a_style_is_requested(words, style):
    c = ctx(words)
    TOOLS["draw_scene"]({"subject": "un chat"}, c)
    w = c.step_info["widget"]
    assert w["scene"].get("style", "flat") == style
    svg = D.to_svg(w["nodes"], standalone=True)
    if style in ("crayon", "pencil"):
        assert svg.count("<feDisplacementMap") == 2 and "<feComposite" in svg
        assert D.to_svg(D.render(w["scene"]), standalone=True) == D.to_svg(D.render(w["scene"]), standalone=True)
    elif style in ("line", "flat"):
        assert "<filter" not in svg


@pytest.mark.parametrize("words,expected", [
    ("Dessine un renard dans la forêt.", "crayon"),
    ("Dessine un renard en aplats.", "flat"),
    ("Dessine un renard à l’aquarelle.", "watercolor"),
])
def test_router_and_composer_defaults_do_not_override_the_users_style(words, expected):
    result = json.dumps({"title": "Renard", "subject": {"kind": "fox"}, "style": "flat"})
    c = ctx(words, drawer={"llm": FakeLLM(result), "tok": Tok(), "structured": ""})
    TOOLS["draw_scene"]({"subject": "renard", "style": "flat"}, c)
    w = c.step_info["widget"]
    assert w["origin"] == "model"
    assert w["scene"].get("style", "flat") == expected
    assert f"dr-style-{expected}" in w["nodes"][1]["class"]


def test_the_composer_scene_is_checked_and_anchored():
    scene_json = json.dumps({"title": "Un mouton", "background": "day", "ground": "grass", "items": [
        {"kind": "cloud", "x": 20, "y": 12, "size": 14}, {"kind": "kangourou", "x": 30, "y": 60, "size": 20}]})
    llm = FakeLLM(scene_json)
    c = ctx("dessine-moi un mouton et un kangourou", drawer={"llm": llm, "tok": Tok(), "structured": "structured_outputs"})
    out = TOOLS["draw_scene"]({"subject": "un mouton et un kangourou"}, c)
    w = c.step_info["widget"]
    assert w["origin"] == "model" and w["dropped"] == ["kangourou"] and "kangourou" in out
    assert any(i["kind"] == "sheep" for i in w["scene"]["items"])  # the guard added the sheep the model forgot
    assert c.step_info["composer"]["anchored"] == ["sheep"]
    extra = llm.extras[0]
    assert extra["temperature"] == 0 and extra["structured_outputs"]["json"] == B.SPEC_SCHEMA


@pytest.mark.parametrize("answer", ["not json at all", '{"items": [{"kind": "kangourou"}]}', TimeoutError("slow")])
def test_an_unusable_composer_answer_falls_back_to_the_rules(answer):
    c = ctx("dessine un chat", drawer={"llm": FakeLLM(answer), "tok": Tok(), "structured": ""})
    TOOLS["draw_scene"]({"subject": "un chat"}, c)
    w = c.step_info["widget"]
    assert w["origin"] == "rules" and any(i["kind"] == "cat" for i in w["scene"]["items"])


def test_an_edit_makes_the_next_version_and_keeps_the_history():
    first = D.compose_rules("dessine-moi un mouton")
    prev = {"scene": first, "version": 1, "history": []}
    c = ctx("ajoute un soleil", prev_drawing=prev)
    out = TOOLS["draw_scene"]({"subject": "un soleil", "edit": "change"}, c)
    w = c.step_info["widget"]
    assert w["version"] == 2 and w["history"] == [first] and "version 2" in out
    assert any(i["kind"] == "sun" for i in w["scene"]["items"])
    c2 = ctx("reviens à la version 1", prev_drawing={"scene": w["scene"], "version": 2, "history": [first]})
    TOOLS["draw_scene"]({"subject": "version 1", "edit": "change"}, c2)
    w2 = c2.step_info["widget"]
    assert w2["version"] == 3 and w2["scene"] == first and w2["origin"] == "restore"


def test_an_edit_the_parser_cannot_read_goes_to_the_composer_as_operations():
    first = D.compose_rules("dessine-moi un mouton")
    llm = FakeLLM(json.dumps({"ops": [{"op": "set", "target": "main", "color": "purple"}]}))
    c = ctx("donne-lui une jolie teinte violine", prev_drawing={"scene": first, "version": 1, "history": []},
            drawer={"llm": llm, "tok": Tok(), "structured": "structured_outputs"})
    TOOLS["draw_scene"]({"subject": "teinte violine", "edit": "change"}, c)
    w = c.step_info["widget"]
    assert w["version"] == 2 and w["origin"] == "model" and llm.extras[0]["structured_outputs"]["json"] == D.OP_SCHEMA
    assert w["scene"]["items"][D.main_index(w["scene"])]["color"] == "purple"


@pytest.mark.parametrize("ask", ["dessine le logo de Nike", "dessine un portrait d'Emmanuel Macron",
                                 "dessine une femme nue"])
def test_brands_real_people_and_unsafe_content_are_never_drawn(ask):
    with pytest.raises(ToolError):
        TOOLS["draw_scene"]({"subject": ask}, ctx(ask))


def test_no_shape_for_the_subject_is_said_with_a_way_out():
    with pytest.raises(ToolError, match="image search"):
        TOOLS["draw_scene"]({"subject": "un kangourou"}, ctx("dessine-moi un kangourou"))


# ---------------------------------------------------------------- the router: catalogue, grounding, veto


def test_the_catalogue_entry_is_valid_and_grounded():
    args, why = R.catalog.check_args("draw_scene", {"subject": "un mouton", "edit": "bogus", "style": "x"})
    assert args == {"subject": "un mouton"} and not why
    assert R.ground(R.Call("draw_scene", {"subject": "un mouton"}), "dessine-moi un mouton", "") == ""
    assert R.ground(R.Call("draw_scene", {"subject": "une girafe"}), "dessine-moi un mouton", "")


@pytest.mark.parametrize("ask", ["dessine la courbe de x²", "dessine un graphique des ventes : janvier 120, février 135",
                                 "draw a flowchart of the onboarding process", "fais un logo svg pour Bird",
                                 "comment dessiner un chat ?", "dessine-moi les grandes lignes du projet",
                                 "génère une photo réaliste d'un chat", "draw conclusions from this report"])
def test_the_look_alikes_are_vetoed_even_when_the_model_picks_the_drawing(ask):
    assert R.veto_reason(R.Call("draw_scene", {"subject": ask[:80]}), ask)
    assert DI.draw(ask) is None


def test_a_change_after_a_drawing_is_not_vetoed_and_the_hint_reads_it():
    s = D.compose_rules("dessine-moi un mouton")
    hist = [{"role": "user", "content": "dessine-moi un mouton"},
            {"role": "assistant", "content": "Voici.", "drawing": {"scene": s, "version": 1}}]
    ctx_line = R.previous_summary(hist)
    assert "draw_scene" in ctx_line
    assert R.veto_reason(R.Call("draw_scene", {"subject": "un soleil", "edit": "change"}), "ajoute un soleil",
                         context=ctx_line) == ""
    d = R.regex_decision("ajoute un soleil", history=hist)
    assert d.tools() == ["draw_scene"] and d.get("draw_scene").args["edit"] == "change"
    assert R.regex_decision("Pourquoi le ciel est bleu ?", history=hist).tools() == []


def test_the_agent_prefills_the_drawing_and_shows_the_card(tmp_path, monkeypatch):
    from birds.harness import Agent

    monkeypatch.setenv("BIRD_ROUTER", "regex")
    class Scripted:
        def __init__(self):
            self.prompts = []

        def generate(self, prompt, max_tokens, stop, **kw):
            self.prompts.append(prompt)
            return {"text": "Voici ton mouton !", "completion_tokens": 5}

    tok = SimpleNamespace(apply_chat_template=lambda m, **k: json.dumps(m, ensure_ascii=False))
    a = Agent(Scripted(), tok, Config(workspace=tmp_path))
    run = a.run("dessine-moi un mouton")
    steps = [s for s in run.steps if s.tool == "draw_scene"]
    assert steps and steps[0].info.get("widget", {}).get("type") == "draw"
    assert re.search(r"Dessin affiché", " ".join(str(m) for m in a.llm.prompts))


def test_ops_naming_the_shape_in_value_are_read_as_the_live_model_writes_them():
    old = D.compose_rules("dessine-moi un mouton")
    ops = [{"op": "add", "target": "items", "x": 10.0, "y": 59.0, "size": 28.5, "color": "green", "value": "tree"},
           {"op": "set", "target": "items", "color": "red", "value": "sheep"}]  # live 02/12/2026, verbatim shape
    new, _ = D.apply_ops(old, ops)
    assert any(i["kind"] == "tree" and i["x"] < 34 for i in new["items"])
    assert next(i for i in new["items"] if i["kind"] == "sheep")["color"] == "red"


# ---------------------------------------------------------------- review 02/12/2026: costs, honest subjects, look-alikes


@pytest.mark.parametrize("words", ["A" * 24_000, "ab " + "1" * 24_000 + "x", "é1," * 8_000,
                                   "dessine un mouton rouge et " * 900, "ajoute " * 3_400])
def test_the_word_readers_stay_linear_on_the_longest_message(words):
    """24 000 characters (settings.max_message_chars) read in well under a second: the veto and the edit reader run
    on every turn after a drawing (agent._draw_edit), the noun reader on every request (anchoring guard)."""
    import time

    scene = D.compose_rules("dessine-moi un mouton")
    t0 = time.monotonic()
    DI.veto(words)
    DI.edit(words, scene)
    D.named(words)
    D.anchor(scene, words)
    assert time.monotonic() - t0 < 3.0  # was about 12 s for the veto alone


@pytest.mark.parametrize("ask,word", [("dessine-moi un kangourou", "kangourou"), ("draw a koala", "koala"),
                                      ("dessine une guitare", "guitare"), ("dessine un pirate pour ma fille", "pirate")])
def test_a_subject_without_a_shape_is_never_drawn_with_other_shapes(ask, word):
    """Live 02/12/2026: asked for a dragon, the composer (kinds are an enum) answered a cloud, a sun and a bird
    titled « Un dragon »; a pizza came back as a cake. The tool says it has no shape, before any model call."""
    assert D.unknown_subject(ask) == word
    llm = FakeLLM(json.dumps({"title": "Un dragon", "background": "day", "ground": "grass",
                              "items": [{"kind": "bird", "x": 50, "y": 20, "size": 20}]}))
    c = ctx(ask, drawer={"llm": llm, "tok": Tok(), "structured": "structured_outputs"})
    with pytest.raises(ToolError, match=word):
        TOOLS["draw_scene"]({"subject": ask}, c)
    assert llm.prompts == []


@pytest.mark.parametrize("ask", ["dessine-moi un mouton", "dessine quelque chose de joli", "dessine un paysage",
                                 "fais une carte pour la fête des mères", "draw something for my mum",
                                 "dessine un logo « Nest »", "dessine-moi une licorne et un chat", "draw a cute cat"])
def test_generic_or_known_subjects_are_drawn(ask):
    assert D.unknown_subject(ask) == ""


@pytest.mark.parametrize("ask,why", [
    ("dessine le logo d'Apple", "brand"), ("dessine le logo d’Apple", "brand"),
    ("dessine un arbre généalogique", "diagram"), ("draw a family tree", "diagram"),
    ("draw a sine wave", "formula"), ("dessine une parabole", "formula"),
    ("dessine un triangle rectangle de côtés 3, 4 et 5", "measures"), ("draw a circle of radius 3", "measures"),
])
def test_more_look_alikes_are_vetoed(ask, why):
    assert why in DI.veto(ask) and DI.draw(ask) is None


@pytest.mark.parametrize("ask", ["dessine un logo d'abeille", "dessine une maison de 3 étages", "dessine 3 moutons",
                                 "dessine un arbre"])
def test_their_neighbours_are_still_drawn(ask):
    assert DI.veto(ask) == "" and DI.draw(ask) is not None


def test_restoring_counts_versions_from_the_first_one_the_card_kept():
    """Past 20 versions the card drops the oldest: at version 25 its history holds versions 6 to 24, so « reviens à la
    version 8 » is history[2], never history[7] (version 13); a version no longer kept is not restored."""
    from birds.harness.tools.draw import _restore

    hist = [{"title": f"v{k}", "background": "day", "ground": "grass", "items": []} for k in range(6, 25)]
    prev = {"scene": hist[-1], "version": 25, "history": hist}
    assert _restore("reviens à la version 8", prev)["title"] == "v8"
    assert _restore("go back to version 24", prev)["title"] == "v24"
    assert _restore("reviens à la version 3", prev) is None
    assert _restore("reviens à la version 1", {"scene": {}, "version": 3, "history": hist[:2]})["title"] == "v6"


# ---------------------------------------------------------------- drawing v2 (03/12/2026): variety, styles, honesty


def _bench():
    import importlib.util

    spec = importlib.util.spec_from_file_location("bench_draw", Path(__file__).resolve().parents[1] / "scripts" /
                                                  "bench_draw.py")  # fmt: skip
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_variety_set_draws_every_ask_with_what_it_names_and_never_the_same_layout():
    """The owner, 03/12/2026: « il fait toujours la même chose ». The fixed set (scripts/bench_draw.py DRAW_VARIETY):
    every ask drawn (the floor plan goes to the canvas diagram), its subject first, everything it names present, each
    with its own layout, the styles asked applied, no more than 40 % of days on grass."""
    b = _bench()
    sigs, day_grass = set(), 0
    for cid, q, must, style in b.DRAW_VARIETY:
        if cid == "kitchen_plan":
            assert DI.veto(q)
            continue
        s = D.compose_rules(q, lang=b._lang(q))
        assert s is not None, cid
        for group in must:
            assert any(b._token_ok(t, s) for t in group), (cid, group)
        assert (s.get("style") or "flat") == (style or "flat"), cid
        sigs.add(b._signature(s))
        day_grass += s["background"] == "day" and s["ground"] in ("grass", "meadow")
    n = len(b.DRAW_VARIETY) - 1
    assert len(sigs) == n and day_grass <= 0.4 * n


@pytest.mark.parametrize("ask", ["dessine un chat", "dessine un chien", "dessine un robot", "draw a unicorn",
                                 "dessine-moi un mouton"])
def test_another_version_changes_the_look_and_keeps_what_was_asked(ask):
    s = D.compose_rules(ask, lang="en" if ask.startswith("draw") else "fr")
    seen = {(s.get("composition"), s.get("setting"), s.get("time"), s["items"][D.main_index(s)].get("pose"))}
    for _ in range(3):
        s, _notes = D.apply_ops(s, [{"op": "reroll"}])
        main = s["items"][D.main_index(s)]
        assert main["kind"] in ("cat", "dog", "robot", "unicorn", "sheep")
        seen.add((s.get("composition"), s.get("setting"), s.get("time"), main.get("pose")))
    assert len(seen) >= 3, seen
    crayon = D.compose_rules("un chat qui dort sur un canapé, style crayon")
    again, _ = D.apply_ops(crayon, [{"op": "reroll"}])
    sub = next(i for i in again["items"] if i.get("role") == "subject")
    assert again["style"] == "crayon" and sub["pose"] == "sleep" and any(i["kind"] == "sofa" for i in again["items"])
    assert D.parse_edit("Une autre version", crayon) == [{"op": "reroll"}]
    assert D.asks(crayon)[0] == "Une autre version"


@pytest.mark.parametrize("style", ["crayon", "pencil", "watercolor"])
def test_a_style_carries_its_own_filter_and_stays_in_the_whitelist(style):
    s = D.compose_rules("dessine un renard dans la forêt", style=style)
    s["style"] = style
    nodes = D.render(s, title=s["title"])
    assert D.check_nodes(nodes) and f"dr-style-{style}" in nodes[1]["class"]
    defs = next(n for n in nodes[2:] if isinstance(n, list) and n[0] == "defs")
    assert defs[2][1]["id"] == f"dr-fx-{style}"
    svg = D.to_svg(nodes, standalone=True)
    assert "href" not in svg and set(re.findall(r"url\(([^)]*)\)", svg)) <= {f"#dr-fx-{k}" for k in D._FILTERS}
    bad = ["svg", {"viewBox": "0 0 800 600"}, ["defs", {}, ["filter", {"id": "evil"}]]]
    assert not D.check_nodes(bad)


def test_the_page_stylesheet_is_generated_from_the_drawing_rules():
    """birds/web/static/draw.css comes from draw.css_rules (scripts/draw_css.py): every selector of the server's rules
    is in it, the colours as tokens, a dark set."""
    css = (Path(__file__).resolve().parents[1] / "birds/web/static/draw.css").read_text()
    for rule in D.css_rules(lambda n: f"var(--dr-{n})"):
        first = rule.split("{", 1)[0].split(",")[0].strip()
        assert first in css, first
    assert ".dr-style-crayon .dr-scene" in css and ':root[data-theme="dark"] .widget-draw' in css


@pytest.mark.parametrize("ask,acc,unmet", [("un chat avec un chapeau de fête", "party_hat", []),
                                           ("draw a dog with a party hat at the beach", "party_hat", []),
                                           ("une sorcière sur un balai", None, []),
                                           ("un robot qui joue de la guitare", None, ["guitare"])])
def test_accessories_are_worn_not_a_party_and_what_is_missing_is_named(ask, acc, unmet):
    spec = B.spec_from_words(ask, lang="en" if ask.startswith("draw") else "fr")
    assert spec["unmet"] == unmet
    assert (acc in (spec["subject"].get("accessories") or [])) if acc else True
    assert not any(o["kind"] in ("cake", "balloon", "gift") for o in spec["others"])


@pytest.mark.parametrize("ask,kind", [("dessine un bonhomme de neige", "snowman"), ("dessine un dragon", "dragon"),
                                      ("dessine une licorne", "unicorn"), ("draw a robot", "robot"),
                                      ("un renard dans la forêt en automne", "fox")])
def test_the_new_kinds_are_the_subject_never_a_substitute(ask, kind):
    s = D.compose_rules(ask, lang="en" if ask.startswith("draw") else "fr")
    assert s["items"][D.main_index(s)]["kind"] == kind
    if "automne" in ask:
        assert s["season"] == "autumn"


def test_the_composer_reads_a_spec_and_bird_places_everything():
    spec = json.dumps({"title": "Un chat qui dort", "composition": "room", "setting": "room", "time": "night",
                       "style": "crayon", "subject": {"kind": "cat", "pose": "sleep", "on": "sofa"},
                       "others": [{"kind": "lamp", "where": "left"}], "unmet": ["coussin"]})
    llm = FakeLLM(spec)
    c = ctx("un chat qui dort sur le canapé la nuit, style crayon, avec un coussin",
            drawer={"llm": llm, "tok": Tok(), "structured": "structured_outputs"})
    out = TOOLS["draw_scene"]({"subject": "un chat qui dort sur le canapé"}, c)
    w = c.step_info["widget"]
    s = w["scene"]
    assert w["origin"] == "model" and s["style"] == "crayon" and s["background"] == "room"
    assert {"cat", "sofa", "lamp"} <= {i["kind"] for i in s["items"]} and "coussin" in w["dropped"]
    assert "coussin" in out and D.check_nodes(w["nodes"])


# ---- adversarial review (03/12/2026): wrong subject, honest title, « Une autre version » keeps what was asked


@pytest.mark.parametrize("ask, wrong, want", [("dessine un lion", "cat", "lion"), ("dessine un chat", "dog", "cat"),
                                              ("draw a hedgehog in the forest", "fox", "hedgehog")])  # fmt: skip
def test_a_composer_subject_the_words_do_not_name_is_replaced_by_the_named_one(ask, wrong, want):
    spec = json.dumps({"title": "x", "subject": {"kind": wrong}})
    c = ctx(ask, drawer={"llm": FakeLLM(spec), "tok": Tok(), "structured": "structured_outputs"})
    TOOLS["draw_scene"]({"subject": ask}, c)
    s = c.step_info["widget"]["scene"]
    subj = [i["kind"] for i in s["items"] if i.get("role") == "subject"]
    assert subj == [want] and wrong not in {i["kind"] for i in s["items"]}


def test_a_subject_the_words_bring_stays_the_composers_choice():
    spec = {"subject": {"kind": "tree", "count": 3}, "others": [{"kind": "moon"}], "time": "night", "setting": "forest"}
    norm, _ = B.normalize_spec(spec)
    req = "dessine une forêt la nuit avec la lune"
    assert B.guard_subject(norm, B.spec_from_words(req), req)["subject"]["kind"] == "tree"


def test_the_composer_title_never_names_what_is_not_drawn():
    spec = json.dumps({"title": "A dog", "subject": {"kind": "cat"}})
    c = ctx("draw a cat", drawer={"llm": FakeLLM(spec), "tok": Tok(), "structured": "structured_outputs"})
    TOOLS["draw_scene"]({"subject": "a cat"}, c)
    assert c.step_info["widget"]["title"] == "Cat"
    spec = json.dumps({"title": "Le chat qui rêve", "subject": {"kind": "cat"}})
    c = ctx("dessine un chat", drawer={"llm": FakeLLM(spec), "tok": Tok(), "structured": "structured_outputs"})
    TOOLS["draw_scene"]({"subject": "un chat"}, c)
    assert c.step_info["widget"]["title"] == "Le chat qui rêve"  # a title naming only what is drawn is kept


def _turns(first, *replies, lang="fr"):
    c = ctx(first)
    TOOLS["draw_scene"]({"subject": first}, c)
    ws = [c.step_info["widget"]]
    for r in replies:
        w = ws[-1]
        prev = D.previous_drawing([{"role": "assistant", "drawing": {"scene": w["scene"], "version": w["version"],
                                                                    "history": w["history"]}}])  # fmt: skip
        c = ctx(r)
        c.prev_drawing = prev
        TOOLS["draw_scene"]({"subject": r}, c)
        ws.append(c.step_info["widget"])
    return ws


def _kinds(w):
    return {i["kind"] for i in w["scene"]["items"]}


def test_another_version_keeps_a_duo_and_what_the_request_or_an_edit_added():
    for w in _turns("dessine un chat et un chien", *["une autre version"] * 3)[1:]:
        assert {"cat", "dog"} <= _kinds(w)
    for w in _turns("draw a house with a tree and a sun", *["another version"] * 3)[1:]:
        assert {"house", "tree", "sun"} <= _kinds(w) and w["scene"].get("time", "day") != "night"
    ws = _turns("dessine un chat", "ajoute des étoiles", *["une autre version"] * 2)
    for w in ws[2:]:
        assert "star" in _kinds(w)
        assert w["scene"]["background"] == "room" or w["scene"].get("time") == "night"  # never stars in a day sky


def test_another_version_is_deterministic_and_changes_the_place_a_snowy_winter_included():
    a = _turns("draw a house with a tree and a sun", "another version")
    b = _turns("draw a house with a tree and a sun", "another version")
    assert json.dumps(a[1]["scene"], sort_keys=True) == json.dumps(b[1]["scene"], sort_keys=True)
    ws = _turns("draw a house with a tree and a sun", *["another version"] * 3)
    assert len({w["scene"].get("setting") for w in ws}) >= 2


@pytest.mark.parametrize("ask", ["dessine un chat sous la pluie", "dessine un chat en automne", "un chat sous la neige"])
def test_weather_or_a_season_is_drawn_outside_never_in_a_room(ask):
    for w in _turns(ask, *["une autre version"] * 3):
        assert w["scene"]["background"] != "room"


@pytest.mark.parametrize("ask, title", [("un chat qui dort sur un canapé, style crayon", "Chat qui dort sur un canapé"),
                                        ("un renard dans la forêt en automne, à l'aquarelle", "Renard dans la forêt en automne"),
                                        ("a fox in the forest in watercolour", "Fox in the forest"),
                                        ("dessine un crayon", "Crayon")])  # fmt: skip
def test_the_style_named_at_the_end_is_the_look_not_the_title(ask, title):
    assert D._subject_title(ask, "fr") == title
