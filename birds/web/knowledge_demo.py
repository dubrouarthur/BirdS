"""The demo's knowledge-base turn (docs/KNOWLEDGE.md): the real tool (birds/harness/tools/knowledge.py) on the bases
the page sent, and an answer made only of the documents' own sentences, each one cited. No model, nothing invented:
the demo shows the module exactly as it works, with the passages of the person's own files."""

from __future__ import annotations

import re
from types import SimpleNamespace

from birds.harness import knowledge as K

_SENT = re.compile(r"(?<=[.!?…])\s+")


def match(request, words: str) -> bool:
    """A turn that carries a base, with words that may be answered by the documents (knowledge_intents)."""
    from birds.harness import knowledge_intents

    return getattr(request, "knowledge", None) is not None and knowledge_intents.wants(words)


def best_sentences(text: str, query: str, n: int = 2, least: int = 1) -> list[str]:
    """The passage's sentences that share most words with the question (``least`` of them at least), in the
    document's order."""
    want = set(K.words(query))
    sents = [s.strip() for s in _SENT.split(" ".join(text.split())) if len(s.strip()) > 20]
    scored = sorted(range(len(sents)), key=lambda i: -len(want & set(K.words(sents[i]))))[:n]
    return [sents[i] for i in sorted(scored) if len(want & set(K.words(sents[i]))) >= least]


def run(r, words: str) -> None:
    """``r``: the demo's run (backends._DemoRun)."""
    from birds.harness.knowledge_intents import query_of

    from .widgets import build_widgets, enrich_sources

    lib = r.req.knowledge
    query = query_of(words)
    index = r.steps
    r.steps += 1
    from birds.harness import Config, Context
    from birds.harness.tools.knowledge import search_knowledge

    from .backends import step_event

    r.ctx.emit(step_event(index, "search_knowledge", {"query": query}, "running", info={"auto": True}))
    r.pause(0.6)
    import tempfile
    from pathlib import Path

    ctx = Context(config=Config(workspace=Path(tempfile.gettempdir()), audit_file=None), http=None, lang=r.lang)
    ctx.knowledge = lib
    text = search_knowledge({"query": query}, ctx)
    info = {**(ctx.step_info or {}), "auto": True}
    r.ctx.emit(step_event(index, "search_knowledge", {"query": query}, "done",
                          r.t(f"{info.get('found', 0)} passage(s) trouvé(s)", f"{info.get('found', 0)} passage(s) found"),
                          0.6, preview=" ".join(text.split())[:200], info=info))  # fmt: skip
    step = SimpleNamespace(tool="search_knowledge", info=info, error=None, arguments={"query": query})
    from datetime import UTC, datetime

    widgets = build_widgets([step], words, r.lang, datetime.now(UTC), r.ctx.secret or b"demo", geo_on=False)
    if widgets:
        r.ctx.emit({"type": "widget", "index": index, "widgets": widgets})
    passages = info.get("passages") or []
    sources = enrich_sources(
        [{"n": n, "title": p["title"], "url": p["url"]} for n, p in enumerate(passages, 1)], [step],
        r.ctx.secret or b"demo", icons=False,
    )  # fmt: skip
    lines = []
    # the best passage's sentences, then another passage's only when it shares as many of the question's words
    # (half of them at least): never a sentence that merely shares « semaine »
    need = max(1, (len(set(K.words(query))) + 1) // 2)
    for n, p in enumerate(passages[:3], 1):
        for s in best_sentences(p["text"], query, 1 if lines else 2, need if lines else 1):
            lines.append(f"{s} [{n}]")
    if not lines:
        names = ", ".join(f"« {b} »" for b in lib.names())
        content = r.t(
            f"Je n'ai trouvé aucun passage qui réponde à cette question dans {names}. Essayez avec d'autres mots, "
            "ou ajoutez le document qui en parle à la base.",
            f"I found no passage answering this question in {names}. Try other words, or add the document that "
            "covers it to the base.",
        )
        return r.finish(content, widgets=widgets)
    head = r.t("D'après vos documents :", "According to your documents:")
    r.finish(head + "\n\n" + "\n\n".join(lines), sources=sources, widgets=widgets)
