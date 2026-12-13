"""Continuity of a table (owner's report, 11/12/2026, production, Bird 35B Fast).

« je voudrais apprendre le piano trouve moi des app » gave a table of 5 rows, opened in Bird's spreadsheet
(« Apprendre-le-piano », « v1 — Fichier d'origine », « 1 document en contexte »); « ajoute une ligne » then made
ANOTHER element, a canvas « Tableau » at v1 with 6 rows, the spreadsheet still showing 5. An edit keeps the element's
kind, its identity and its version history: the agent loop now changes the workbook itself (``edit_workbook``,
birds/harness/workbook/agenttool.py) and a second table is only made when the model insists.

A scripted model plays Bird 35B."""

from __future__ import annotations

import json

import pytest

from birds.harness import agentfirst, guard
from birds.harness.agent import Agent, Hooks
from birds.harness.config import Config, Context
from birds.harness.workbook import agenttool
from birds.harness.workbook import hooks as wb_hooks

NAME = "Apprendre-le-piano.csv"
CSV = ("Application;Point fort;Prix indicatif\nSimply Piano;Parcours guidé pour débutants;~15 €/mois\n"
       "Flowkey;Grand catalogue de morceaux;~14 €/mois\nYousician;Retour en temps réel;~15 €/mois\n"
       "Skoove;Cours interactifs;~13 €/mois\nPiano Marvel;Méthode structurée;~16 €/mois\n")  # fmt: skip
ROW = ["Pianote", "Cours vidéo avec professeurs", "~20 €/mois"]


def call(tool: str, **args) -> str:
    params = "".join(f"<parameter={k}>\n{v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)}\n</parameter>\n"
                     for k, v in args.items())  # fmt: skip
    return f"<tool_call>\n<function={tool}>\n{params}</function>\n</tool_call>"


class Scripted:
    def __init__(self, texts):
        self.texts, self.prompts = list(texts), []

    def generate(self, prompt, max_tokens, stop=None, **kw):
        self.prompts.append(prompt)
        text = self.texts.pop(0) if self.texts else "Fini."
        return {"text": text, "completion_tokens": 20, "prompt_tokens": 100, "finish_reason": "stop"}


class Tok:
    def apply_chat_template(self, msgs, tools=None, add_generation_prompt=True, tokenize=False, **kw):
        return json.dumps({"tools": [t["function"]["name"] for t in tools or []],
                           "messages": [{"role": m["role"], "content": m.get("content")} for m in msgs]},
                          ensure_ascii=False)  # fmt: skip


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for k in ("BIRD_AGENT_FIRST", "BIRD_AGENT_DEFER", "BIRD_WORKBOOK_HANDOVER", "BIRD_WORKBOOK_PLAN_S"):
        monkeypatch.delenv(k, raising=False)


def opened(tmp_path, patches=None):
    """The table of the first answer, opened in the spreadsheet: the CSV travels with the conversation and the
    workbook module saw the turn (rules mode here: no planner model, « ajoute une ligne » is not a rule's edit)."""
    (tmp_path / NAME).write_text(CSV, encoding="utf-8")
    return wb_hooks.prepare(tmp_path, [NAME], "ajoute une ligne", "fr", fresh=[], patches=patches or {})


def agent_for(texts, tmp_path):
    cfg = Config(workspace=tmp_path, audit_file=None, agent_first=True)
    llm = Scripted(texts)
    agent = Agent(llm, Tok(), cfg, confirm=lambda tool, args: True, search=object(), hooks=Hooks())
    agent._canvas_ok = True
    return agent, llm


def ctx_for(tmp_path) -> Context:
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, lang="fr")
    ctx.agent_first = True
    return ctx


class RunStub:
    lang, flagged = "fr", False


def test_the_workbook_module_leaves_the_turn_and_notes_the_workbook_for_the_agent(tmp_path):
    got = opened(tmp_path)
    assert not isinstance(got, wb_hooks.WbPrep)  # the production path of the report: the turn is the agent loop's
    assert agenttool.on(ctx_for(tmp_path)) == {"name": NAME}
    # no table file, no tool: a turn without a workbook keeps its catalogue
    other = tmp_path / "vide"
    other.mkdir()
    assert agenttool.on(ctx_for(other)) is None and agentfirst.office_on(ctx_for(other), Config(workspace=other)) is None


def test_the_agent_is_told_about_the_open_table_and_offered_its_tool(tmp_path):
    opened(tmp_path)
    agent, llm = agent_for(["D'accord."], tmp_path)
    agent.run("ajoute une ligne")
    first = json.loads(llm.prompts[0])
    assert "edit_workbook" in first["tools"] and "edit_office_file" not in first["tools"]
    user = first["messages"][-1]["content"]
    assert "Apprendre-le-piano.csv" in user and "edit_workbook" in user and "A1:C6" in user and "Prix indicatif" in user


def test_adding_a_row_is_version_2_of_the_same_table(tmp_path):
    opened(tmp_path)
    agent, llm = agent_for([call("edit_workbook", title="Une application de plus",
                                 operations=[{"op": "add_rows", "rows": [ROW]}]),
                            "J'ai ajouté Pianote au tableau."], tmp_path)  # fmt: skip
    run = agent.run("ajoute une ligne")
    assert [s.tool for s in run.steps] == ["edit_workbook"] and not run.steps[0].error
    assert not getattr(run, "canvas_ask", None) and not run.files  # no second element, no other file
    (card,) = [w for w in run.widgets if w["type"] == "workbook"]
    # the same element (its name), its next version, its history, and next steps to click
    assert card["name"] == NAME and card["version"] == 2 and card["kind"] == "csv"
    assert [v["n"] for v in card["versions"]] == [1, 2] and card["versions"][0]["title"] == "Fichier d'origine"
    assert card["patch"]["applied"] and card["patch"]["id"] and card["regions"][0]["n"] == 6
    assert card["patch"]["ops"]["ops"] == [{"op": "set_values", "range": "'Apprendre-le-piano'!A7:C7", "values": [ROW]}]
    assert isinstance(card["next"], list)
    # the page appends exactly this patch to the file's log: replayed, the workbook holds the six rows
    st, err = wb_hooks.load(tmp_path / NAME, NAME, [{**card["patch"]["ops"], "id": card["patch"]["id"]}], "fr")
    assert not err and st.version == 2 and st.map.main_region().n == 6
    # what the model read back: the harness's facts
    assert "version 2" in llm.prompts[1] and "A1:C7" in llm.prompts[1]


def test_the_card_passes_the_widget_builder(tmp_path):
    from birds.web import widgets

    opened(tmp_path)
    ctx = ctx_for(tmp_path)
    agenttool.run(None, {"operations": [{"op": "add_rows", "rows": [ROW]}]}, RunStub(), ctx)
    from datetime import datetime

    out = widgets.build_widgets([], "ajoute une ligne", "fr", datetime(2026, 12, 11, 10, 0), "s", extra=ctx.widgets)
    assert [w["type"] for w in out] == ["workbook"] and out[0]["patch"]["applied"]


def test_a_later_turn_starts_from_the_version_the_person_sees(tmp_path):
    opened(tmp_path)
    ctx = ctx_for(tmp_path)
    agenttool.run(None, {"operations": [{"op": "add_rows", "rows": [ROW]}]}, RunStub(), ctx)
    p = ctx.widgets[0]["patch"]
    # next message: the browser sends the file's patch log back (workbook_patches), the workbook is at version 2
    opened(tmp_path, patches={NAME: [{**p["ops"], "id": p["id"]}]})
    ctx2 = ctx_for(tmp_path)
    assert "version 2" in agenttool.context_line(ctx2, "fr") and "A1:C7" in agenttool.context_line(ctx2, "fr")
    out = agenttool.run(None, {"operations": [{"op": "add_column", "region": "A1:C7", "header": "Note",
                                               "values": ["4,7", "4,6", "4,5", "4,4", "4,3", "4,2"]}]}, RunStub(), ctx2)
    assert "version 3" in out and ctx2.widgets[0]["version"] == 3
    # two changes in the same turn: the second is made on top of the first
    out = agenttool.run(None, {"operations": [{"op": "add_rows", "rows": [["Synthesia", "Mode cascade"]]}]}, RunStub(), ctx2)
    assert "version 4" in out and "A1:D8" in out


def test_a_refused_patch_comes_back_with_the_reason_and_the_map(tmp_path):
    opened(tmp_path)
    ctx = ctx_for(tmp_path)
    with pytest.raises(guard.ToolError) as e:
        agenttool.run(None, {"operations": [{"op": "set_formula", "range": "Feuil9!D2", "formula": "=A2"}]}, RunStub(), ctx)
    assert "Nothing changed" in str(e.value) and "A1:C6" in str(e.value) and not ctx.widgets
    with pytest.raises(guard.ToolError) as e:
        agenttool.run(None, {"operations": [{"op": "add_rows", "rows": [["a", "b", "c", "d"]]}]}, RunStub(), ctx)
    assert "3 columns" in str(e.value)


def test_another_table_is_sent_back_once_then_the_models_call_stands(tmp_path):
    opened(tmp_path)
    ctx = ctx_for(tmp_path)
    with pytest.raises(guard.ToolError) as e:
        agenttool.no_new_table(ctx, "create_in_canvas")
    assert "edit_workbook" in str(e.value) and "Apprendre-le-piano.csv" in str(e.value)
    agenttool.no_new_table(ctx, "create_in_canvas")  # the person did ask for a new table: the second call passes
    # after a change of the workbook in this turn, an export or a new sheet is the model's free choice
    ctx = ctx_for(tmp_path)
    agenttool.run(None, {"operations": [{"op": "add_rows", "rows": [ROW]}]}, RunStub(), ctx)
    agenttool.no_new_table(ctx, "make_sheet")


def test_in_the_loop_a_new_canvas_sheet_for_a_change_is_sent_back_to_the_workbook(tmp_path):
    opened(tmp_path)
    agent, llm = agent_for([call("create_in_canvas", kind="sheet", request="le tableau des applications avec Pianote"),
                            call("edit_workbook", operations=[{"op": "add_rows", "rows": [ROW]}]),
                            "Pianote est ajouté."], tmp_path)  # fmt: skip
    run = agent.run("ajoute une ligne")
    assert [s.tool for s in run.steps] == ["create_in_canvas", "edit_workbook"]
    assert run.steps[0].error and not run.steps[1].error and not getattr(run, "canvas_ask", None)
    assert [w["type"] for w in run.widgets] == ["workbook"] and run.widgets[0]["version"] == 2


# ---------------------------------------------------------------- a deck is checked before it is built
# Owner's report, 11/12/2026: « Fais une présentation sur la tour Eiffel » gave a cover with a « … » subtitle and two
# thin slides. The agent's make_slides call is now reviewed (tools/deckcheck.py) and its defects go back to the model.

THIN = {"title": "La tour Eiffel", "subtitle": "…", "slides": [
    {"title": "Présentation", "bullets": ["Monument parisien"]},
    {"title": "Histoire", "bullets": []}]}  # fmt: skip


def full_deck(n=7):
    return {"title": "La tour Eiffel", "subtitle": "Trois siècles de fer, de science et de lumière", "slides": [
        {"title": f"Partie {i}", "bullets": [f"Construite de 1887 à 1889 pour l'Exposition universelle, point {i}",
                                             "330 mètres de haut depuis 2022 avec son antenne",
                                             "Environ 7 millions de visiteurs par an"]} for i in range(1, n + 1)]}  # fmt: skip


def test_the_defects_of_a_thin_deck_are_named_slide_by_slide():
    from birds.harness.tools import deckcheck

    found = deckcheck.defects(THIN)
    text = "\n".join(found)
    assert "subtitle is an empty placeholder" in text and "slide 2 (« Histoire ») has only a title" in text
    assert "slide 1 (« Présentation ») is thin" in text and "2 content slides" in text and "`total`" in text
    assert deckcheck.defects(full_deck()) == []
    # the number the person asked for is the model's `total`: a short deck is then what was asked
    assert deckcheck.defects(full_deck(3), total=4) == []
    assert any("same title" in d for d in deckcheck.defects({"title": "T", "slides": [*full_deck()["slides"],
                                                                                    full_deck()["slides"][0]]}))  # fmt: skip
    assert deckcheck.holder("…") and deckcheck.holder("...") and deckcheck.holder("[à compléter]") and deckcheck.holder("")
    assert not deckcheck.holder("1889") and not deckcheck.holder("Un monument, une histoire")


def test_a_thin_deck_goes_back_to_the_model_and_the_fixed_one_is_built(tmp_path):
    pytest.importorskip("pptx")
    from pptx import Presentation

    agent, llm = agent_for([call("make_slides", **THIN), call("make_slides", **full_deck()),
                            "Voici la présentation."], tmp_path)  # fmt: skip
    run = agent.run("Fais une présentation sur la tour Eiffel")
    assert [s.tool for s in run.steps] == ["make_slides", "make_slides"]
    assert "not ready" in run.steps[0].error and "only a title" in run.steps[0].error and not run.steps[1].error
    assert "only a title" in llm.prompts[1]  # the model read the defects
    (pptx,) = [f for f in run.files if f.endswith(".pptx")]
    prs = Presentation(str(tmp_path / pptx))
    texts = [" ".join(sh.text_frame.text for sh in s.shapes if sh.has_text_frame) for s in prs.slides]
    assert len(prs.slides) >= 8 and not any(t.strip() in ("…", "...") for t in texts)


def test_after_the_fix_rounds_the_deck_is_built_without_what_must_not_ship(tmp_path):
    pytest.importorskip("pptx")
    from birds.harness.tools import deckcheck

    ctx = ctx_for(tmp_path)
    for i in range(deckcheck.ROUNDS):  # each round a different (still thin) deck: an unchanged one is built at once
        with pytest.raises(guard.ToolError):
            deckcheck.review({**THIN, "title": f"{THIN['title']} {i}"}, ctx)
    fixed, note = deckcheck.review(THIN, ctx)
    assert "subtitle" not in fixed and [s["title"] for s in fixed["slides"]] == ["Présentation"]
    assert "Removed before building" in note and "placeholder subtitle" in note


def test_the_deck_check_is_the_agents_only(tmp_path):
    pytest.importorskip("pptx")
    from birds.harness.tools import files as files_tool

    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, lang="fr")
    ctx.request = "Fais une présentation sur la tour Eiffel"
    out = files_tool.make_slides({"title": "La tour Eiffel", "slides": [{"title": "Histoire", "bullets": ["1889"]}]}, ctx)
    assert "title slide + 1 slides" in out  # the trained path of the other profiles is byte for byte what it was


def test_the_training_examples_of_the_workbook_tool_are_executed_by_the_harness():
    import random

    from birds.schema import errors
    from birds.synth import office_edit

    recs = [r for r in (office_edit.workbook_record(random.Random(i), lg) for i in range(6) for lg in ("fr", "en")) if r]
    assert len(recs) >= 10 and not any(errors(r) for r in recs)
    for r in recs:
        calls = [m for m in r["messages"] if m.get("tool_calls")]
        assert [c["tool_calls"][0]["function"]["name"] for c in calls] == ["edit_workbook"]
        assert "version 2" in r["messages"][-2]["content"] and "version 2" in r["messages"][-1]["content"]
    # never the evaluation's own words (evals/office_edit/cases.json)
    asks = {t["ask"].lower() for c in json.loads(open("evals/office_edit/cases.json", encoding="utf-8").read())
            for t in c["turns"]}  # fmt: skip
    assert not any(m["content"].split("\n\n")[0].lower() in asks for r in recs for m in r["messages"] if m["role"] == "user")


def test_the_fixed_cases_hold_the_two_reports_of_the_owner():
    cases = {c["id"]: c for c in json.loads(open("evals/office_edit/cases.json", encoding="utf-8").read())}
    assert [t["ask"] for t in cases["P"]["turns"]] == ["je voudrais apprendre le piano trouve moi des app", "ajoute une ligne avec le prix moyen"]
    assert cases["P"]["turns"][1]["open_table"] and "no_new_canvas" in cases["P"]["turns"][1]["checks"]
    assert cases["F"]["turns"][0]["ask"] == "Fais une présentation sur la tour Eiffel"
    assert set(cases) == set("ABCDEPFGH")


def test_a_deck_sent_back_and_resubmitted_unchanged_is_built_not_refused_again():
    """Production, 11/12/2026: the same 5-slide deck three times, the third call stopped by the repetition guard,
    no presentation for the person."""
    from types import SimpleNamespace

    import pytest

    from birds.harness.guard import ToolError
    from birds.harness.tools import deckcheck

    args = {"title": "La tour Eiffel", "slides": [
        {"title": f"Partie {i}", "bullets": ["Un fait précis et complet sur la tour Eiffel à Paris",
                                              "Un second fait précis et complet sur sa construction"]}
        for i in range(1, 6)]}
    ctx = SimpleNamespace()
    # A short but complete presentation should ship on the first attempt.
    built, note = deckcheck.review(dict(args), ctx)
    assert len(built["slides"]) == 5 and "Optional design feedback" in note and not deckcheck.pending(ctx)
    # Actual placeholders still require a correction, without looping on the same input.
    args["subtitle"] = "…"
    with pytest.raises(ToolError):
        deckcheck.review(dict(args), ctx)
    built, note = deckcheck.review(dict(args), ctx)
    assert len(built["slides"]) == 5 and "subtitle" not in built and "Removed before building" in note


def test_a_missing_or_date_only_subtitle_is_not_sent_back():
    """The subtitle check of the Excel lot was withdrawn before production (review, 11/12/2026): only a
    placeholder (« … ») is a defect; guidance asks for a written subtitle."""
    from birds.harness.tools import deckcheck

    slides = [{"title": f"Partie {i}", "bullets": ["Un fait précis et complet sur la tour Eiffel à Paris",
                                                     "Un second fait précis et complet sur sa construction"]}
              for i in range(1, 8)]
    for sub in (None, "", "11 décembre 2026"):
        args = {"title": "La tour Eiffel", "slides": slides, **({} if sub is None else {"subtitle": sub})}
        assert not [d for d in deckcheck.defects(args) if "subtitle" in d]
    assert [d for d in deckcheck.defects({"title": "La tour Eiffel", "slides": slides, "subtitle": "…"}) if "subtitle" in d]

def _write(value):
    return {"ops": [{"op": "set_values", "range": "A2", "values": [[value]]}]}


def _broken_history():
    return [_write("Valid"), {"ops": [*_write("Partial")["ops"],
                                      {"op": "set_formula", "range": "B2", "formula": "=SUM("}]},
            _write("Later")]


@pytest.mark.parametrize("lang, message", [("fr", "historique"), ("en", "history")])
def test_broken_history_keeps_only_complete_versions_and_stops_before_planning(tmp_path, monkeypatch, lang, message):
    from birds.harness.workbook import planner

    path = tmp_path / NAME
    path.write_text(CSV, encoding="utf-8")
    patches = _broken_history()
    st, err = wb_hooks.load(path, NAME, patches, lang)
    assert err and st.version == 2 and len(st.history) == 1
    assert st.wb.active["A2"].value == "Valid"
    monkeypatch.setattr(planner, "decide", lambda *a, **kw: pytest.fail("must not plan against partial history"))
    got = wb_hooks.prepare(tmp_path, [NAME], "ajoute une ligne", lang, patches={NAME: patches})
    assert got.card["error"] and message in got.text and not got.card.get("patch")
    assert wb_hooks.act_event(got) is None
    ctx = ctx_for(tmp_path)
    run = RunStub()
    run.lang = lang
    run.answer = "Done"
    wb_hooks.finish(run, got)
    assert run.answer == got.text
    with pytest.raises(guard.ToolError, match=message):
        agenttool.run(None, {"operations": _write("New")["ops"]}, run, ctx)
    assert not ctx.widgets and not getattr(ctx, "workbook_done", None)
    assert path.read_text(encoding="utf-8") == CSV


def test_agent_stops_on_a_failed_patch_from_the_same_turn(tmp_path):
    opened(tmp_path)
    ctx = ctx_for(tmp_path)
    ctx.workbook_done = {NAME: _broken_history()}
    with pytest.raises(guard.ToolError, match="historique"):
        agenttool.run(None, {"operations": _write("New")["ops"]}, RunStub(), ctx)
    assert not ctx.widgets and ctx.workbook_done[NAME] == _broken_history()


def test_repeated_edits_keep_unique_ids_and_each_act_matches_its_card(tmp_path):
    opened(tmp_path)
    ctx = ctx_for(tmp_path)
    for value in ("A", "B", "A"):
        agenttool.run(None, {"operations": _write(value)["ops"]}, RunStub(), ctx)
    ids = [card["patch"]["id"] for card in ctx.widgets]
    assert len(set(ids)) == 3
    assert [patch["id"] for patch in ctx.workbook_done[NAME]] == ids
    for card in ctx.widgets:
        prep = wb_hooks.WbPrep(NAME, card, "", "")
        assert wb_hooks.act_event(prep)["patch"]["id"] == card["patch"]["id"]
    st, err = wb_hooks.load(tmp_path / NAME, NAME, ctx.workbook_done[NAME])
    assert not err and st.version == 4 and st.wb.active["A2"].value == "A"


def test_agent_and_planner_stop_before_the_201st_patch(tmp_path):
    opened(tmp_path)
    ctx = ctx_for(tmp_path)
    ctx.workbook_done = {NAME: [_write(i) for i in range(200)]}
    with pytest.raises(guard.ToolError, match="200"):
        agenttool.run(None, {"operations": _write("New")["ops"]}, RunStub(), ctx)
    assert not ctx.widgets and len(ctx.workbook_done[NAME]) == 200
    st, err = wb_hooks.load(tmp_path / NAME, NAME, ctx.workbook_done[NAME])
    assert not err and st.version == 201
    got = wb_hooks._do(st, {"intent": "edit", "patch": _write("New")}, [], "", "en", {})
    assert "200" in got.text and "download" in got.text.lower() and not got.card.get("patch")
    assert st.version == 201 and st.wb.active["A2"].value == 199
