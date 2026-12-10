"""A one-bullet append on a Word document opened in Bird: what the turn costs (its generations) and what it shows
(the change line, the next steps at once)."""

from __future__ import annotations

import json
import threading

from fastapi.testclient import TestClient

from birds.canvas import dsl, images
from birds.harness import FakeClient
from birds.harness import reflexion as R

SHA = "ab" * 32
OK = '{"verdict":"ok","issues":[],"action":"rewrite"}'


def word_doc() -> dict:
    doc = {
        "kind": "doc",
        "lang": "fr",
        "title": "Plan projet",
        "blocks": [
            {"id": "b1", "title": "", "parts": [{"t": "text", "text": "Note interne de l'équipe."}]},
            {"id": "b2", "title": "Objectifs", "parts": [
                {"t": "list", "items": ["Réduire les délais", "Former l'équipe", "Mesurer la qualité"]}]},
            {"id": "b3", "title": "Échéances", "parts": [
                {"t": "list", "items": ["Lancement en mars", "Bilan en juin"]}]},
        ],
        "source": {"kind": "docx", "name": "plan.docx", "sha": SHA, "map": {"b2": 1, "b3": 3}, "pre": "b1",
                   "keep": []},
    }
    return dsl.validate(doc)


class Probe(FakeClient):
    """Every call recorded with what it is; the turn's own generation comes from ``outputs``."""

    router_structured = "structured_outputs"
    url = "https://m.test/v1/completions"

    def __init__(self, outputs):
        super().__init__(outputs)
        self.calls, self.lock = [], threading.Lock()

    def generate(self, prompt, max_tokens, stop, **kw):
        with self.lock:
            if "combien Bird réfléchit" in prompt:
                self.calls.append("reflexion")
                return {"text": R.decision_json("hirondelle"), "prompt_tokens": 300, "completion_tokens": 6}
            if "Tu vérifies une modification" in prompt:
                self.calls.append("edit-check")
                return {"text": OK, "prompt_tokens": 600, "completion_tokens": 30}
            if max_tokens <= 320:
                self.calls.append(f"short:{max_tokens}:{prompt[:60]!r}")
                return {"text": "", "prompt_tokens": 100, "completion_tokens": 0}
            self.calls.append(f"gen:{max_tokens}")
        return super().generate(prompt, max_tokens, stop, **kw)


def _turn(monkeypatch, llm, text):
    from birds.web.backends import HarnessBackend
    from birds.web.server import create_app
    from tests.test_web import _Tok, post_chat, settings

    monkeypatch.setattr(images, "search_commons", lambda *a, **k: None)
    base = word_doc()
    app = create_app(settings(), server_backend=HarnessBackend(llm, _Tok(), kind="completions", model="bird-test"))
    with TestClient(app) as client:
        events = post_chat(client, {"messages": [{"role": "user", "content": text}], "reflexion": "auto",
                                    "canvas": {"aid": "a0123456789ab", "version": 1, "doc": base}})  # fmt: skip
    return base, events


APPEND = "je lis.</think>@append b2\n- Publier un rapport mensuel\n"
ASK = "ajoute un point aux objectifs : publier un rapport mensuel"


def _final_doc(events):
    final = [e for e in events if e["type"] == "canvas" and e["phase"] == "final"]
    return final[-1]["doc"] if final else None


def test_a_dictated_bullet_costs_one_generation_and_no_edit_check(monkeypatch):
    llm = Probe([APPEND])
    _, events = _turn(monkeypatch, llm, ASK)
    doc = _final_doc(events)
    assert doc is not None
    objectives = next(b for b in doc["blocks"] if b["title"] == "Objectifs")
    assert objectives["parts"][0]["items"][-1] == "Publier un rapport mensuel"
    assert len(objectives["parts"][0]["items"]) == 4  # appended to the list, not a section written again
    gens = [c for c in llm.calls if c.startswith("gen:")]
    assert len(gens) == 1  # one generation writes the bullet
    assert "edit-check" not in llm.calls  # the harness checked the words asked: no judge call
    assert not [c for c in llm.calls if c.startswith("short:200")]  # no next-steps call: the row is already full
    assert doc["source"]["sha"] == SHA  # still the Word file: it downloads patched


def test_the_change_line_counts_the_list_that_was_edited(monkeypatch):
    _, events = _turn(monkeypatch, Probe([APPEND]), ASK)
    answer = next(e for e in events if e["type"] == "answer")["content"]
    assert "Objectifs" in answer and "3 → 4" in answer and "5 → 6" not in answer  # not the Échéances items too


def test_the_next_steps_arrive_with_the_answer_and_fit_a_word_document(monkeypatch):
    _, events = _turn(monkeypatch, Probe([APPEND]), ASK)
    types = [e["type"] for e in events]
    sug = [e for e in events if e["type"] == "suggestions"]
    assert sug and types.index("suggestions") < types.index("final")  # sent with the answer: never a ghost row
    items = sug[0]["items"]
    assert 2 <= len(items) <= 3 and all(i["label"] and i["prompt"] for i in items)
    final = next(e for e in events if e["type"] == "final")
    assert "suggestions" not in (final.get("pending") or [])  # nothing late to wait for
    assert not any("Synthèse" in i["label"] for i in items)  # no report template's sections on someone's Word file
    assert any("orthographe" in i["prompt"] for i in items)


def test_an_addition_bird_wrote_is_still_checked_by_the_model(monkeypatch):
    llm = Probe(["je lis.</think>@append b2\n- Instaurer une revue trimestrielle des indicateurs de performance\n"])
    _turn(monkeypatch, llm, "ajoute un point aux objectifs : le suivi des indicateurs")
    assert "edit-check" in llm.calls  # the words are Bird's, not the user's: the model checks them


def test_dictated_append_is_strict():
    from birds.canvas import docops

    base = word_doc()
    new = json.loads(json.dumps(base))
    new["blocks"][1]["parts"][0]["items"].append("Publier un rapport mensuel")
    assert docops.dictated_append(base, new, ASK)
    assert not docops.dictated_append(base, new, "ajoute un objectif")  # words not the user's
    lost = json.loads(json.dumps(new))
    lost["blocks"][1]["parts"][0]["items"].pop(0)  # a word lost: the model checks it
    assert not docops.dictated_append(base, lost, ASK)
    two = json.loads(json.dumps(new))
    two["blocks"][2]["parts"][0]["items"].append("Publier un rapport mensuel")  # two sections changed
    assert not docops.dictated_append(base, two, ASK + " partout")
    assert not docops.dictated_append(base, base, ASK)  # nothing changed
