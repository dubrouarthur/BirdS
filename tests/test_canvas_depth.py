"""Deep documents (birds/canvas/progressive.py, ``Depth``): from Faucon on, a document is framed before its plan,
every section looks for facts on several sites, sections are developed, re-read and written again when thin; the
levels differ; decks and the fast levels keep their budgets. A scripted model: this measures the harness."""

from __future__ import annotations

import json
import re
import threading
from types import SimpleNamespace

import pytest

from birds.canvas import dsl
from birds.canvas import progressive as pg

DOC_PLAN = {
    "title": "Le marché des pompes à chaleur en France",
    "subtitle": "Note d'analyse",
    "audience": "la direction",
    "message": "Le marché se retourne après trois années de forte croissance.",
    "sections": [
        {"title": "Le marché aujourd'hui", "intent": "taille et tendance", "visual": "none", "data": "none"},
        {"title": "Les aides publiques", "intent": "ce qui soutient la demande", "visual": "none", "data": "none"},
        {"title": "Les fabricants", "intent": "qui produit", "visual": "none", "data": "none"},
        {"title": "Les freins", "intent": "ce qui bloque", "visual": "none", "data": "none"},
        {"title": "Perspectives", "intent": "la suite", "visual": "none", "data": "none"},
    ],
}

LONG = ("Le marché français repose sur des installateurs locaux qui conseillent les ménages au moment de remplacer "
        "une chaudière ancienne. ") * 8  # fmt: skip


class Tok:
    def apply_chat_template(self, messages, tools=None, tokenize=False, add_generation_prompt=True, **kw):
        return ("<THINK>" if kw.get("enable_thinking") else "") + "\n".join(m["content"] for m in messages)


class LLM:
    def __init__(self, thin: set[int] | None = None, subheads: bool = False):
        self.calls, self.tokens, self.lock = [], [], threading.Lock()
        self.thin, self.subheads, self.reviews = thin or set(), subheads, 0

    def generate(self, prompt, max_tokens, stop, deadline=None, extra=None):
        with self.lock:
            self.calls.append(prompt)
            self.tokens.append(max_tokens)
        if "[Cadrage]" in prompt and "[Plan]" not in prompt:
            return {"text": "1. Lecteur : la direction, qui décide d'investir.\n2. Questions : quelle taille, quelles "
                            "aides, quels fabricants ?\n3. À chercher : ventes annuelles, soit 350 000 unités.\n"
                            "4. À éviter : les généralités sur le climat."}  # fmt: skip
        if "[Plan]" in prompt:
            return {"text": json.dumps(DOC_PLAN)}
        if "[Relecture]" in prompt:
            self.reviews += 1
            if self.reviews == 1:
                return {"text": json.dumps({"verdict": "revise", "parts": [
                    {"n": 3, "problem": "La section ne nomme aucun fabricant alors que son titre l'annonce."}]})}
            return {"text": json.dumps({"verdict": "ok", "parts": []})}
        m = re.search(r"section (\d+) sur \d+ : « (.+?) »", prompt)
        i, title = int(m.group(1)), m.group(2)
        think = "Je vérifie les faits fournis avant d'écrire.</think>\n\n" if prompt.startswith("<THINK>") else ""
        if i in self.thin and "trop courte" not in prompt:
            return {"text": think + f"# {title}\nLe marché recule [1]."}
        if self.subheads and i == 1:
            return {"text": think + f"# {title}\n{LONG}\n\n## Le neuf\n{LONG}\n\n## La rénovation\n{LONG}\n\n"
                                    f"## Les territoires\n{LONG}"}  # fmt: skip
        return {"text": think + f"# {title}\n{LONG} Les ventes atteignent 1 400 unités par semaine selon la "
                                f"filière [1].\n\n{LONG}\n\n{LONG}"}  # fmt: skip


def tool_for(log):
    def tool(name, args, ctx=None):
        log.append((name, dict(args)))
        step = SimpleNamespace(error=None, flags=[], info={}, decision="allow")
        if name == "web_search":
            q = args["query"]
            step.info = {"results": [
                {"url": f"https://site{k}.example/{abs(hash(q)) % 999}", "title": f"{q} — site {k}",
                 "snippet": f"{q} : le marché des pompes à chaleur recule en France selon la filière."}
                for k in (1, 2, 3)]}  # fmt: skip
            return step, "results", ctx
        if name == "read_page":
            return step, ("Title: Marché des pompes à chaleur\n\nLe marché des pompes à chaleur en France compte des "
                          "aides publiques importantes pour les ménages. Les fabricants de pompes à chaleur vendent "
                          "1 400 unités par semaine sur le marché. Les freins du marché tiennent au prix des "
                          "installations et aux perspectives incertaines. Les perspectives du marché dépendent des "
                          "aides et des fabricants présents en France aujourd'hui."), ctx  # fmt: skip
        step.error = "blocked"
        return step, "", ctx

    return tool


def env(level="faucon", kind="doc", **llm_kw):
    log: list = []
    e = pg.Env(llm=LLM(**llm_kw), tok=Tok(), lang="fr", words="rédige un rapport sur le marché des pompes à chaleur "
               "en France", kind=kind, aid="a0123456789ab", emit=lambda ev: None, finder=lambda *a: None,
               tool=tool_for(log), level=level, structured="")  # fmt: skip
    return e, log


def words_of(doc) -> int:
    return sum(len(re.findall(r"[\wÀ-ÿ'-]+", dsl.block_dsl({**b, "title": ""}, ids=False))) for b in doc["blocks"])


def test_levels_differ_and_decks_keep_their_budgets(monkeypatch):
    f, c, a = (pg.depth_profile("doc", lv) for lv in ("faucon", "chouette", "albatros"))
    assert f.deep and c.deep and a.deep
    assert f.reads < c.reads < a.reads and f.write_tokens < c.write_tokens < a.write_tokens
    assert not f.think and c.think and a.think and c.review_rounds == 2
    for kind, level in (("deck", "albatros"), ("doc", "hirondelle"), ("doc", "colibri"), ("doc", None)):
        assert pg.depth_profile(kind, level) == pg.Depth()  # the budgets of before
    monkeypatch.setenv(pg.DEPTH_FLAG, "classic")
    assert pg.depth_profile("doc", "albatros") == pg.Depth()  # the « before » arm of a measure


def test_a_deep_document_is_framed_then_planned_and_every_section_looks_for_facts():
    e, log = env()
    res = pg.Pipeline(e).run()
    calls = e.llm.calls
    assert "[Cadrage]" in calls[0] and "[Plan]" not in calls[0]  # the model thinks first…
    plan = next(c for c in calls if "[Plan]" in c)
    assert "Cadrage (tes notes de travail" in plan and "Lecteur : la direction" in plan  # … and plans from its notes
    assert "350 000" not in plan  # a figure written from memory before any research never reaches the plan
    assert res.counts["brief"] == 1
    searches = [a["query"] for n, a in log if n == "web_search"]
    assert len(searches) == 5  # no section planned a fact: each one searches on its own title and the subject
    reads = [a["url"] for n, a in log if n == "read_page"]
    assert len(reads) == 8 and len(set(reads)) == 8  # Faucon: 8 pages, two sites a section while the budget lasts
    writes = [c for c in calls if "[Canevas]" in c]
    assert all("Les autres sections traitent" in c and "au moins un exemple concret" in c for c in writes)
    assert sum(c.count("\n[") for c in writes[:1]) >= 2  # facts of more than one source handed to a section
    assert len(res.doc["blocks"]) >= 5 and words_of(res.doc) > 1500
    assert any(s["url"].startswith("https://site") for s in res.doc["sources"])


def test_the_classic_arm_is_the_pipeline_of_before(monkeypatch):
    monkeypatch.setenv(pg.DEPTH_FLAG, "classic")
    e, log = env()
    res = pg.Pipeline(e).run()
    assert not any("[Cadrage]" in c for c in e.llm.calls) and "brief" not in res.counts
    assert len([1 for n, _ in log if n == "read_page"]) <= pg.MAX_READS - 2
    assert all("Les autres sections traitent" not in c for c in e.llm.calls)
    assert max(e.llm.tokens) <= max(pg.PLAN_TOKENS, int(pg.WRITE_TOKENS["doc"] * pg.REWRITE_ROOM))


def test_sections_get_more_room_and_reasoning_by_level():
    e, _ = env("faucon")
    pg.Pipeline(e).run()
    writes = [t for c, t in zip(e.llm.calls, e.llm.tokens, strict=True) if "[Canevas]" in c]
    assert set(writes) == {1300} and not any(c.startswith("<THINK>") for c in e.llm.calls)
    e, _ = env("chouette")
    res = pg.Pipeline(e).run()
    writes = [(c, t) for c, t in zip(e.llm.calls, e.llm.tokens, strict=True) if "[Canevas]" in c]
    assert all(c.startswith("<THINK>") and t == 1500 + 420 for c, t in writes)
    assert res.counts["thought"] >= 5
    text = json.dumps(res.doc, ensure_ascii=False)
    assert "Je vérifie les faits" not in text and "</think>" not in text  # the reasoning never enters the document
    structured = [c for c in e.llm.calls if "[Plan]" in c or "[Relecture]" in c]
    assert structured and not any(c.startswith("<THINK>") for c in structured)  # JSON from the first token


def test_a_thin_section_with_sources_is_developed_once():
    e, _ = env(thin={2, 4})
    res = pg.Pipeline(e).run()
    assert res.counts["enriched"] == 2
    redo = [c for c in e.llm.calls if "trop courte" in c]
    assert len(redo) == 2 and all("mots) alors que des faits sourcés" in c for c in redo)
    for i in (1, 3):
        assert len(dsl.block_dsl(res.doc["blocks"][i], ids=False)) > 800


def test_review_rounds_follow_the_level():
    e, _ = env("faucon")
    res = pg.Pipeline(e).run()
    assert res.counts["reviewed"] == 1 and res.counts["review_rewritten"] == 1
    e, _ = env("chouette")
    res = pg.Pipeline(e).run()
    assert res.counts["reviewed"] == 2  # a second look, which finds nothing more
    assert res.counts["review_rewritten"] == 1


def test_sub_headed_parts_of_a_section_are_all_kept():
    e, _ = env(subheads=True)
    res = pg.Pipeline(e).run()
    first = res.doc["blocks"][0]
    heads = [p["text"] for p in first["parts"] if p["t"] == "heading"]
    assert heads == ["Le neuf", "La rénovation", "Les territoires"]  # before: the third and later were dropped
    assert sum(1 for p in first["parts"] if p["t"] == "text") >= 4


def test_reasoning_that_takes_all_the_room_is_written_again_plainly():
    class Cut(LLM):
        def generate(self, prompt, max_tokens, stop, deadline=None, extra=None):
            if prompt.startswith("<THINK>") and "section 1 sur" in prompt and not getattr(self, "done", False):
                self.done = True
                with self.lock:
                    self.calls.append(prompt)
                    self.tokens.append(max_tokens)
                return {"text": "Je réfléchis encore et encore", "finish_reason": "length"}
            return super().generate(prompt, max_tokens, stop, deadline, extra)

    e, _ = env("chouette")
    e.llm = Cut()
    res = pg.Pipeline(e).run()
    assert "Je réfléchis encore" not in json.dumps(res.doc, ensure_ascii=False)
    assert len(dsl.block_dsl(res.doc["blocks"][0], ids=False)) > 800 and res.counts["rewritten"] >= 1


@pytest.mark.parametrize("raw,want", [
    ("<think>hum</think>1. Lecteur : la direction générale.\n```json\n{\"a\": 1}", "1. Lecteur : la direction générale."),
    ("# Titre\nLe marché pèse 3,2 milliards d'euros et croît de 12 % par an.", "Le marché pèse … d'euros et croît de … par an."),
    ("ok", ""),
])  # fmt: skip
def test_framing_notes_are_cleaned(raw, want):
    assert pg._brief_clean(raw) == want
