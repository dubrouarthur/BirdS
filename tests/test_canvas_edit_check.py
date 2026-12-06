"""An edit of the open deliverable is re-read by the model against the request before it is shown
(selfcheck.judge_edit, canvas_web.edit_issues): what it really changed, computed by the harness, goes to one short
structured call; an edit that does something else or only part of the ask goes back once, told why."""

from __future__ import annotations

import json
import threading

from fastapi.testclient import TestClient

from birds.canvas import dsl, images
from birds.harness import FakeClient
from birds.harness import reflexion as R
from birds.harness import selfcheck as SC

OK = '{"verdict":"ok","issues":[],"action":"rewrite"}'
THIN = "je lis la demande.</think>@after b4\n# Risques\n- Divers points\n"
FULL = ("je lis la demande.</think>@after b4\n# Risques\n- Perte de productivité pendant la transition\n- Isolement des équipes à distance\n"
        "- Vulnérabilité numérique des postes personnels\n")


def revise(*issues):
    return json.dumps({"verdict": "revise", "issues": list(issues), "action": "rewrite"}, ensure_ascii=False)


class Probe(FakeClient):
    """A probeable endpoint: the short structured calls are answered by what they ask, the turn's generations come
    from ``outputs`` in order."""

    router_structured = "structured_outputs"
    url = "https://m.test/v1/completions"

    def __init__(self, outputs, edit=()):
        super().__init__(outputs)
        self.edit, self.seen, self.lock = list(edit), [], threading.Lock()

    def generate(self, prompt, max_tokens, stop, **kw):
        with self.lock:
            if "combien Bird réfléchit" in prompt:
                return {"text": R.decision_json("hirondelle"), "prompt_tokens": 300, "completion_tokens": 6}
            if "Tu vérifies une modification" in prompt:
                self.seen.append(prompt)
                return {"text": self.edit.pop(0) if self.edit else OK, "prompt_tokens": 600, "completion_tokens": 30}
            if "Tu relis le brouillon" in prompt:
                return {"text": OK, "prompt_tokens": 500, "completion_tokens": 12}
            if max_tokens <= 320:  # the router and the other short deciders: nothing usable, their fallbacks decide
                return {"text": "", "prompt_tokens": 100, "completion_tokens": 0}
        return super().generate(prompt, max_tokens, stop, **kw)


def _turn(monkeypatch, llm, text="ajoute une slide sur les risques"):
    from birds.web.backends import HarnessBackend
    from birds.web.server import create_app
    from scripts.canvas_eval import BASE_DECK
    from tests.test_web import _Tok, post_chat, settings

    monkeypatch.setattr(images, "search_commons", lambda *a, **k: None)
    base = dsl.parse(BASE_DECK, "deck", "fr")
    app = create_app(settings(), server_backend=HarnessBackend(llm, _Tok(), kind="completions", model="bird-test"))
    with TestClient(app) as client:
        events = post_chat(client, {"messages": [{"role": "user", "content": text}], "reflexion": "auto",
                                    "canvas": {"aid": "a0123456789ab", "version": 2, "doc": base}})  # fmt: skip
    final = [e for e in events if e["type"] == "canvas" and e["phase"] == "final"]
    return base, (final[-1]["doc"] if final else None), events


def test_an_edit_that_does_only_part_of_the_ask_goes_back_once(monkeypatch):
    llm = Probe([THIN, FULL], edit=[revise("La diapositive ajoutée ne contient aucun risque : écris trois risques.")])
    base, doc, _ = _turn(monkeypatch, llm)
    assert doc is not None and len(doc["blocks"]) == len(base["blocks"]) + 1
    added = next(b for b in doc["blocks"] if b["title"] == "Risques")
    assert "Isolement des équipes à distance" in json.dumps(added, ensure_ascii=False)
    assert len(llm.seen) == 1  # one check, one retry: the second version is not judged again
    seen = llm.seen[0]
    assert "ajoute une slide sur les risques" in seen and "Divers points" in seen  # the request, and what was written
    retry = llm.prompts[-1]
    assert "it is not right yet: La diapositive ajoutée ne contient aucun risque" in retry
    assert retry.endswith(R.scaffold(R.LEVELS["faucon"]))  # the second try reasons on the method too


def test_an_edit_that_is_right_costs_one_short_call_and_no_generation(monkeypatch):
    llm = Probe([FULL])
    _, doc, _ = _turn(monkeypatch, llm)
    assert doc is not None and len(llm.seen) == 1 and len(llm.prompts) == 1


def test_a_retry_that_gives_nothing_keeps_the_first_edit(monkeypatch):
    llm = Probe([FULL, "hm.</think>Je ne sais pas."], edit=[revise("Ajoute aussi un risque juridique sur la diapositive.")])
    base, doc, events = _turn(monkeypatch, llm)
    assert doc is not None and any(b["title"] == "Risques" for b in doc["blocks"])
    assert "Je ne sais pas" not in next(e for e in events if e["type"] == "answer")["content"]


def test_the_edit_guide_is_static_and_the_change_is_delimited():
    a = SC.edit_messages("ajoute les risques", "b1 Intro", "Diapositive 5 ajoutée", "# Risques\n- x", ["insert: full"])
    b = SC.edit_messages("autre", "autre", "autre", "autre")
    assert a[0] == b[0] and "<<<\n# Risques\n- x\n>>>" in a[1]["content"] and "- insert: full" in a[1]["content"]
    assert SC.judge_edit(FakeClient([]), None, "q", "b", "c", "a").source == "skipped"


# ---------------------------------------------------------------- never a second document for an edit


def _open_report():
    text = ("# Plan marketing 2027\n\n## Contexte\nLe marché progresse de 4 % par an.\n\n## Objectifs\n"
            "- Gagner dix clients\n\n## Budget\nLe budget reste à arbitrer.\n")
    return {"aid": "a0123456789ab", "version": 3, "doc": dsl.parse(text, "doc", "fr")}


def _made(args, router=None):
    from types import SimpleNamespace

    return SimpleNamespace(steps=[SimpleNamespace(tool="make_document", error=None, arguments=args)], canvas=None,
                           answer="C'est fait.", files=["conclusion.docx"], router=router)  # fmt: skip


def test_a_part_written_by_the_file_tool_joins_the_open_document():
    from birds.web import canvas_web

    run = _made({"title": "Conclusion", "sections": [{"heading": "Conclusion", "content": "Trois priorités : a, b, c."}]},
                router={"canvas": "none"})  # fmt: skip
    canvas_web.adopt_files(run, None, "fr", "rédige une conclusion", _open_report())
    got = run.canvas
    assert (got["aid"], got["version"], got["base"]) == ("a0123456789ab", 4, 3)  # the open report's next version
    titles = [b["title"] for b in got["doc"]["blocks"]]
    assert titles == ["Contexte", "Objectifs", "Budget", "Conclusion"] and got["doc"]["title"] == "Plan marketing 2027"


def test_the_whole_document_written_again_is_its_rewrite():
    from birds.web import canvas_web

    args = {"title": "Plan marketing 2027", "sections": [
        {"heading": "Contexte", "content": "Le marché affiche une progression annuelle de 4 %."},
        {"heading": "Objectifs", "content": "- Conquérir dix clients"},
        {"heading": "Budget", "content": "L'enveloppe budgétaire demeure à arbitrer."}]}
    open_c = _open_report()
    run = _made({**args, "title": "Plan marketing 2027 (version formelle)"})
    canvas_web.adopt_files(run, None, "fr", "rends le ton plus formel", open_c)
    assert run.canvas["aid"] == "a0123456789ab" and run.canvas["version"] == 4
    assert [b["id"] for b in run.canvas["doc"]["blocks"]] == [b["id"] for b in open_c["doc"]["blocks"]]  # ids kept
    assert "progression annuelle" in json.dumps(run.canvas["doc"], ensure_ascii=False)


def test_a_new_document_stays_new_when_the_router_said_so_or_the_kind_differs():
    from types import SimpleNamespace

    from birds.web import canvas_web

    args = {"title": "Lettre de relance", "sections": [{"heading": "Objet", "content": "Relance de la facture 12."}]}
    run = _made(args, router={"canvas": "new"})
    canvas_web.adopt_files(run, None, "fr", "", _open_report())
    assert run.canvas["aid"] != "a0123456789ab" and run.canvas["version"] == 1
    deck = SimpleNamespace(steps=[SimpleNamespace(tool="make_slides", error=None, arguments={
        "title": "T", "slides": [{"title": "A", "bullets": ["x"]}, {"title": "B", "bullets": ["y"]}]})],
        canvas=None, answer="Prêt.", files=["t.pptx"], router=None)  # fmt: skip
    canvas_web.adopt_files(deck, None, "fr", "", _open_report())
    assert deck.canvas["aid"] != "a0123456789ab" and deck.canvas["doc"]["kind"] == "deck"


SAID = "je lis la demande.</think>La diapositive sur les risques est ajoutée."


def _answer(events):
    return next(e for e in events if e["type"] == "answer")


def test_a_sentence_saying_done_with_no_operation_is_asked_again(monkeypatch):
    llm = Probe([SAID, FULL], edit=[revise("Aucune diapositive n'a été ajoutée : ajoute celle des risques.")])
    base, doc, events = _turn(monkeypatch, llm)
    assert doc is not None and len(doc["blocks"]) == len(base["blocks"]) + 1
    assert "exactly as it was before" in llm.seen[0] and "est ajoutée" in llm.seen[0]  # what the judge was shown
    assert "est ajoutée" not in _answer(events)["content"] or _answer(events)["canvas"]


def test_done_said_twice_and_nothing_made_is_never_passed_on(monkeypatch):
    llm = Probe([SAID, SAID], edit=[revise("Aucune diapositive n'a été ajoutée.")])
    _, doc, events = _turn(monkeypatch, llm)
    answer = _answer(events)
    assert doc is None and not answer.get("canvas")
    assert "est ajoutée" not in answer["content"] and "pas modifié" in answer["content"]


def test_prose_the_model_judges_a_fair_answer_is_kept(monkeypatch):
    # an « edit » turn that was a question about the deck: the judge says ok, the sentence is the answer, no retry
    said = "je lis.</think>La diapositive 2 présente déjà les risques principaux du projet."
    llm = Probe([said], edit=[OK])
    _, doc, events = _turn(monkeypatch, llm)
    assert doc is None and "présente déjà les risques" in _answer(events)["content"]
    assert len(llm.seen) == 1


def test_the_same_text_written_back_is_asked_again_without_a_judge_call(monkeypatch):
    from scripts.canvas_eval import BASE_DECK

    base = dsl.parse(BASE_DECK, "deck", "fr")
    same = "je lis.</think>@replace b2\n" + dsl.block_dsl(base["blocks"][1]) + "\n"
    llm = Probe([same, FULL])
    _, doc, _ = _turn(monkeypatch, llm)
    assert doc is not None and any(b["title"] == "Risques" for b in doc["blocks"])
    assert llm.seen == []  # the harness sees the two versions are identical: no model call for that


def test_one_slide_written_by_the_file_tool_is_added_to_the_open_deck():
    from birds.web import canvas_web as W

    old = dsl.parse("# Offre\n\n## A\n- un\n\n## B\n- deux\n\n## C\n- trois\n", "deck", "fr")
    part = dsl.parse("# Équipe\n\n## L'équipe\n- une cheffe de projet\n", "deck", "fr")
    merged = W.merge_tool_doc(old, part)
    assert [b["title"] for b in merged["blocks"]] == ["A", "B", "C", "L'équipe"] and merged["title"] == "Offre"
    whole = dsl.parse("# Offre\n\n## A\n- un bis\n\n## B\n- deux bis\n\n## D\n- quatre\n", "deck", "fr")
    assert [b["title"] for b in W.merge_tool_doc(old, whole)["blocks"]] == ["A", "B", "D"]  # written again: its rewrite


def test_the_summary_never_shows_the_harness_openers():
    t = R.SCAFFOLD["first"]["fr"] + "le loyer et les charges. 2. Le loyer fait 800 € donc 9 600 € par an."
    assert not any("point par point" in line or "prends le temps" in line for line in R.summary(t))


def test_two_new_sections_never_replace_a_three_section_report():
    from birds.web import canvas_web as W

    old = dsl.parse("# Rapport annuel 2026\n\n## Introduction\nA.\n\n## Résultats\nB.\n\n## Analyse\nC.\n", "doc", "fr")
    part = dsl.parse("# Conclusion\n\n## Conclusion\nD.\n\n## Perspectives\nE.\n", "doc", "fr")
    merged = W.merge_tool_doc(old, part)
    assert merged["title"] == "Rapport annuel 2026"
    assert [b["title"] for b in merged["blocks"]] == ["Introduction", "Résultats", "Analyse", "Conclusion", "Perspectives"]
