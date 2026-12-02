"""A code edit is never left half-written by the length limit (docs/measures/code-cut-2026-11-30.md): what the
model finished is applied, a file it was still rewriting when the limit fell is NOT replaced by its truncated
copy, and the harness asks once more for what remains (short SEARCH/REPLACE blocks). « La réponse a été coupée »
is never the outcome of an ordinary edit; when something is really left undone, the answer names the file."""

from __future__ import annotations

from birds.canvas import code, coderepair, turn
from birds.harness import FakeClient
from birds.web import canvas_web

CSS = "\n".join(f".rule-{i} {{ margin: {i}px; padding: {i}px; color: #23{i % 10}; }}" for i in range(140))
PAGE = ("<!doctype html><html><head><title>Vélos cargo à Paris</title><link rel=\"stylesheet\" href=\"style.css\">"
        "</head><body>\n<h1>Vélos cargo</h1>\n<footer>Paris</footer>\n</body></html>")  # fmt: skip
BASE = {"v": 1, "kind": "code", "title": "Vélos cargo à Paris", "lang": "fr",
        "code": code.make_code([{"name": "index.html", "lang": "html", "text": PAGE},
                                {"name": "style.css", "lang": "css", "text": CSS}])}  # fmt: skip
NEW_PAGE = PAGE.replace("<h1>Vélos cargo</h1>", '<header class="hero"><h1>Vélos cargo</h1></header>')
# the model rewrote index.html whole, then style.css whole — and the limit fell in the middle of style.css
CUT = f"```html index.html\n{NEW_PAGE}\n```\n```css style.css\n" + "\n".join(CSS.split("\n")[:60])
REST = ("```css style.css\n<<<<<<< SEARCH\n" + CSS.split("\n")[0] + "\n=======\n.hero { padding: 4rem 1rem }\n"
        + CSS.split("\n")[0] + "\n>>>>>>> REPLACE\n```")


class _Cut(FakeClient):
    """Scripted answers; those listed in ``cut`` end with finish_reason « length » (the max_tokens limit)."""

    def __init__(self, outputs, cut=()):
        super().__init__(outputs)
        self.cut, self.n = set(cut), 0

    def generate(self, prompt, max_tokens, stop, **kw):
        out = super().generate(prompt, max_tokens, stop, **kw)
        if self.n in self.cut:
            out["finish_reason"] = "length"
        self.n += 1
        return out


def _files(doc):
    return {f["name"]: f["text"] for f in doc["code"]["files"]}


def test_a_truncated_rewrite_is_never_merged():
    p = turn.Plan("patch", "code", "a0123456789ab", BASE, 2)
    loose = turn.compute_for(p, "améliore le design", "fr")(CUT)
    assert len(_files(loose)["style.css"].split("\n")) == 60  # as streamed: the file being written, shown as it comes
    settled = turn.compute_for(p, "améliore le design", "fr", settle=True)
    doc = settled(CUT)
    assert _files(doc)["index.html"] == NEW_PAGE and _files(doc)["style.css"] == CSS  # the whole style sheet kept
    assert settled.unfinished == "style.css"
    # complete SEARCH/REPLACE blocks of an unfinished answer are applied; the block being written is not
    half = REST[: REST.rindex(">>>>>>> REPLACE")] + ">>>>>>> REPLACE\n<<<<<<< SEARCH\n.rule-5 { margin"
    doc = settled(half)
    assert ".hero { padding: 4rem 1rem }" in _files(doc)["style.css"] and settled.unfinished == "style.css"
    assert len(_files(doc)["style.css"].split("\n")) == 141
    # nothing complete at all: no document, the base stays
    assert settled("```css style.css\n.rule-0 {") is None and settled.unfinished == "style.css"
    # an answer that ended by itself has nothing unfinished
    assert settled(CUT + "\n```") is not None and settled.unfinished == ""


def _turn(monkeypatch, outputs, cut, words="améliore le design du site"):
    from fastapi.testclient import TestClient

    from birds.harness import FakeClient as _F  # noqa: F401
    from birds.web.backends import HarnessBackend
    from birds.web.server import create_app
    from tests.test_web import _Tok, post_chat, settings

    monkeypatch.setattr(canvas_web, "pick_kit", lambda *a, **k: None)
    llm = _Cut(outputs, cut)
    app = create_app(settings(), server_backend=HarnessBackend(llm, _Tok(), kind="completions", model="bird-test"))
    with TestClient(app) as client:
        events = post_chat(client, {"messages": [{"role": "user", "content": words}], "lang": "fr",
                                    "canvas": {"aid": "a0123456789ab", "version": 2, "doc": BASE, "open": True}})  # fmt: skip
    return events, llm


def test_a_cut_edit_is_finished_by_the_harness(monkeypatch):
    events, llm = _turn(monkeypatch, [CUT, REST], cut={0})
    final = [e for e in events if e["type"] == "canvas" and e["phase"] == "final"]
    assert len(final) == 1 and final[0]["base"] == 2
    files = _files(final[0]["doc"])
    # the rewritten page, made whole by the harness (lang, charset, viewport: coderepair)
    assert files["index.html"] == coderepair.tidy_html(NEW_PAGE)[0]
    assert ".hero { padding: 4rem 1rem }" in files["style.css"] and len(files["style.css"].split("\n")) == 141
    assert {c["name"]: (c["plus"], c["minus"]) for c in final[0]["changes"]} == {"index.html": (4, 2),
                                                                                "style.css": (1, 0)}  # fmt: skip
    answer = next(e for e in events if e["type"] == "answer")["content"]
    assert answer.startswith("Nouvelle version du code") and "coupée" not in answer and "manquer" not in answer
    # the second generation was asked for the rest only, on the files as they now are
    assert len(llm.prompts) == 2
    assert "style.css" in llm.prompts[1] and "SEARCH" in llm.prompts[1] and 'class=\\"hero\\"' in llm.prompts[1]
    # one answer, its tokens counted for both generations
    usage = next(e for e in events if e["type"] == "answer").get("usage") or {}
    assert not usage or usage.get("completion_tokens", 0) >= (len(CUT) + len(REST)) // 4 - 2


def test_still_unfinished_the_answer_names_the_file_and_nothing_is_broken(monkeypatch):
    again = "```css style.css\n" + "\n".join(CSS.split("\n")[:40])  # a whole rewrite again, cut again
    events, _ = _turn(monkeypatch, [CUT, again], cut={0, 1})
    final = [e for e in events if e["type"] == "canvas" and e["phase"] == "final"]
    files = _files(final[0]["doc"])
    assert files["index.html"] == coderepair.tidy_html(NEW_PAGE)[0] and files["style.css"] == CSS  # never cut
    answer = next(e for e in events if e["type"] == "answer")["content"]
    assert "style.css" in answer and "continue" in answer.lower()
    assert "la fin peut manquer" not in answer


def test_an_edit_within_its_budget_is_one_generation(monkeypatch):
    events, llm = _turn(monkeypatch, [REST], cut=())
    assert len(llm.prompts) == 1
    answer = next(e for e in events if e["type"] == "answer")["content"]
    assert answer.startswith("Nouvelle version du code") and "coupée" not in answer


def test_nothing_complete_the_files_stay_and_the_cut_text_is_not_shown(monkeypatch):
    half = "```css style.css\n" + "\n".join(CSS.split("\n")[:40])
    events, _ = _turn(monkeypatch, [half, half], cut={0, 1})
    assert not [e for e in events if e["type"] == "canvas" and e["phase"] == "final"]
    answer = next(e for e in events if e["type"] == "answer")["content"]
    assert "style.css" in answer and "resté tel quel" in answer and ".rule-3" not in answer
