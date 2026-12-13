"""« Crée un document sur … avec des graphiques »: the agent's document, as a real document (agent-first, Bird 35B).

Owner's production report, 11/12/2026 (« oulah n'importe quoi »): « crée un document sur la ville de Saint-Cloud et
mets-y des graphiques de l'évolution de la population » gave a 93-word document with a table of contents, its
sources written as one line, and the Insee chart left in the chat. Measured before:
docs/measures/doc-turn-quality-2026-12-11.md (13/60 on five requests). What this module gives the agent, the model
deciding everything:

- ``make_document`` as the agent sees it (``adapt_tool``): what a document about a real subject is (its material
  gathered first, 5 to 8 sections of facts from the tools' results), an optional ``chart`` per section (the id of a
  chart made this turn: the harness places the real series there, canvas_web._adopt → canvas/fromtools.py) and
  optional ``next_steps`` (2 or 3 follow-ups the model proposes, validated here, shown as chips);
- ``lookup_entity`` takes ``article``: the whole Wikipedia article by sections (tools/opendata/article.py);
- ``take``: these arguments taken out before the trained schemas read the call (agentfirst.take_extra);
- ``missing``: a document the request names and no tool of the turn made — the answer is sent back once with that
  fact (agent.py); the model decides how to make it, or says in one sentence why it cannot.

The 4B never sees any of it (its schemas and texts stay the trained ones).
"""

from __future__ import annotations

import re

DOC_NEW = (
    " A document about a real subject (a town, a region, a person, a company, a period, a technology) is a real "
    "document: first gather its material with your tools — the encyclopedia entry with its whole article "
    "(lookup_entity with article: true), the official series (get_statistics), the pages you read. Adapt the "
    "length, voice and order to the reader. For an in-depth report with enough evidence, write 5 to "
    "8 sections specific to this subject, each of 2 to 4 paragraphs of concrete facts (names, "
    "dates, figures) taken from those results only, never from memory, each fact followed by its source number "
    "[n]. A section about a series (a population, a rate…) analyses it from every value the tool gave, in 2 "
    "paragraphs: the trend period by period, the lowest and the highest point with their years, the change between "
    "the first and the last value — never only its first and last value. When a source failed (rate limit, "
    "unreachable), write what the other results support, shorter, never filled from memory. Do not write a "
    "« Sources » section: Bird lists the sources the tools gave. A chart made this turn "
    "(get_statistics or make_chart: ids c1, c2…) goes INTO the document: give its id in the `chart` field of the "
    "section that discusses it, and Bird places the real chart there with its caption and source. `next_steps`: 2 "
    "or 3 concrete follow-ups for this document, as short requests the person could send. A short note, minutes or "
    "a letter written from the conversation stays short."
)
CHART_FIELD = {
    "type": "string",
    "pattern": "^c[0-9]{1,2}$",
    "description": "Id of a chart made this turn (c1, c2…) to place in this section, the real series with its source.",
}
NEXT_FIELD = {
    "type": "array",
    "maxItems": 3,
    "items": {"type": "string", "minLength": 3, "maxLength": 90},
    "description": "2 or 3 concrete follow-ups for this document, as short requests in the person's language: a "
    "part it still lacks, a comparison, another format — never something it already has.",
}
ARTICLE_FIELD = {
    "type": "boolean",
    "description": "true when the entry is material for a document, a report or slides: its whole Wikipedia "
    "article comes too, by sections (history, geography, economy, heritage…).",
}
ADAPTED = ("make_document", "lookup_entity")


def adapt_tool(t: dict, ctx) -> dict:
    """``make_document`` / ``lookup_entity`` as the agent sees them (copies: the trained schemas stay untouched)."""
    n = t["function"]["name"]
    f = dict(t["function"])
    params = dict(f.get("parameters") or {})
    props = dict(params.get("properties") or {})
    if n == "make_document":
        f["description"] = str(f.get("description") or "") + DOC_NEW
        sec = dict(props.get("sections") or {})
        items = dict(sec.get("items") or {})
        items["properties"] = {**(items.get("properties") or {}), "chart": CHART_FIELD}
        sec["items"] = items
        props["sections"] = sec
        props["next_steps"] = NEXT_FIELD
    elif n == "lookup_entity":
        f["description"] = str(f.get("description") or "") + (
            " For document research, qualify ambiguous names with the exact entity or article title. "
            "Check the description against the requested topic before using facts or photos.")
        props["article"] = ARTICLE_FIELD
    params["properties"] = props
    f["parameters"] = params
    return {**t, "function": f}


def take(name: str, raw_args, ctx):
    """The agent's own arguments taken out before the trained schema reads the call: lookup_entity's ``article``
    (kept on ``ctx.entity_article``), make_document's ``next_steps`` (validated, kept on ``ctx.doc_next``). A
    section's ``chart`` stays in the section (a nested key the schema accepts): the canvas reads it there."""
    if not isinstance(raw_args, dict):
        return raw_args
    if name == "lookup_entity" and "article" in raw_args:
        args = dict(raw_args)
        v = args.pop("article")
        ctx.entity_article = v is True or str(v).strip().lower() in ("true", "1", "yes", "oui")
        return args
    if name == "lookup_entity" and asks_document(ctx):
        # the model left ``article`` out on a turn that asks for a document: its material comes by default (live
        # bench 11/12/2026: 2 lookups out of 4 without it gave 53- and 59-word documents); « false » stays false
        ctx.entity_article = True
        return raw_args
    if name == "make_document" and "next_steps" in raw_args:
        args = dict(raw_args)
        ctx.doc_next = next_steps(args.pop("next_steps"))
        return args
    return raw_args


def asks_document(ctx) -> bool:
    """The turn's request names a document to make (the task plan's reading, the same as ``missing``), read once."""
    got = getattr(ctx, "doc_asked", None)
    if got is None:
        got = missing(str(getattr(ctx, "request", "") or ""), [], False, getattr(ctx, "lang", "fr") or "fr")
        ctx.doc_asked = got
    return bool(got)


_JUNK = re.compile(r"https?://|[<>{}\[\]]|\bc\d{1,2}\b")


def next_steps(raw) -> list[dict]:
    """The model's follow-ups as chips ({label, prompt}): strings of 3 to 90 characters, no link, no markup, no
    duplicate, three at most. Anything else is dropped, never guessed."""
    out: list[dict] = []
    for x in raw if isinstance(raw, list) else []:
        s = " ".join(str(x).split()) if isinstance(x, str) else ""
        if not 3 <= len(s) <= 90 or _JUNK.search(s):
            continue
        if any(o["prompt"].casefold() == s.casefold() for o in out):
            continue
        label = s if len(s) <= 60 else s[:59].rsplit(" ", 1)[0] + "…"
        out.append({"label": label, "prompt": s})
        if len(out) == 3:
            break
    return out


# ------------------------------------------------------------------ the deliverable asked, not made

# the tools that make or change a deliverable: one of them in the turn and the document is not missing
MAKERS = frozenset({"make_document", "make_slides", "make_deck", "make_sheet", "make_word", "make_excel",
                    "create_in_canvas", "write_file",
                    "edit_file", "edit_office_file", "run_office_script", "edit_workbook", "draft_email"})  # fmt: skip
MISSING = {
    "fr": ("La personne a demandé un document : il n'est pas encore fait, ta réponse ne le remplace pas. Fais-le "
           "maintenant avec make_document (ou create_in_canvas), à partir des résultats de tes outils — cherche "
           "d'abord ce qui te manque (lookup_entity avec article: true, get_statistics, read_page). Si c'est "
           "vraiment impossible, dis pourquoi en une phrase, sans chiffre qu'un outil n'a pas donné."),
    "en": ("The person asked for a document: it is not made yet, and your answer does not replace it. Make it now "
           "with make_document (or create_in_canvas), from your tools' results — first find what you lack "
           "(lookup_entity with article: true, get_statistics, read_page). If it really cannot be done, say why in "
           "one sentence, with no figure that no tool gave."),
}  # fmt: skip
# known false triggers of the task plan's reading, a guard and never a reading of their own (review 12/12/2026, fixed
# set tests/test_doc_turn_quality.py MISSING_CASES: 6 of 15 requests that ask for no document were sent back):
# - the papers a procedure needs (« donne-moi les documents nécessaires pour une carte grise », « the documents
#   required for a visa »): an answer, never a document to make;
NOT_ASKED = re.compile(
    r"\bdocuments?\s+(?:n[ée]cessaires?|[àa]\s+(?:fournir|apporter|joindre)|"
    r"requis|obligatoires?|exig[ée]s?|demand[ée]s?)\b|\b(?:documents?|papers?|paperwork)\s+(?:needed|required|"
    r"necessary|to\s+(?:provide|bring|submit))\b",
    re.I,
)
# - the person's own text, in a question (« je dois écrire un document sur …, tu as des conseils ? », « I have to
#   write a report on …, any tips? »): advice is asked, the person writes the document
OWN_WRITING = re.compile(
    r"\b(?:je\s+dois|j['’]ai\s+[àa]|je\s+vais|il\s+faut\s+que\s+j['’]|je\s+suis\s+en\s+train\s+d['’])\s*"
    r"(?:[ée]cri\w*|r[ée]dig\w*|fai\w*|pr[ée]par\w*)|\bj['’][ée]cris\b|\bje\s+r[ée]dige\b|"
    r"\bi\s+(?:have|need|must|am\s+going|'m\s+going)\s+(?:to\s+)?(?:write|draft|prepare|make)\b|"
    r"\bi(?:'m|\s+am)\s+(?:writing|drafting|preparing)\b",
    re.I,
)


def missing(request: str, steps, attached: bool = False, lang: str = "fr") -> bool:
    """The request names a document (the task plan's reading: « crée un document / un rapport / un compte rendu
    sur … ») and no tool of this turn made or changed a deliverable. A hint read on the words, never a call: the
    caller sends the answer back once with ``MISSING`` and the model decides. Never with an attached file (its
    change is the likelier ask) nor when a deliverable tool failed (its own error already went back)."""
    text = " ".join(str(request or "").split())
    if attached or not text:
        return False
    if any(getattr(s, "tool", "") in MAKERS for s in steps or []):
        return False
    # ---- agent vs Qwen Code (docs/measures/agent-vs-qwencode-2026-12-11.md, J3 bis): when the sources were down
    # (agentfirst.OUTAGE_SOURCES of them), the honest « je ne peux pas » stands; sent back, it became a document
    # with « 47 221 habitants (2022, INSEE) » that no tool gave
    from birds.harness import agentfirst

    # read with getattr: this module also ships alone, on a production without that lot (review 12/12/2026)
    outages = getattr(agentfirst, "outages", None)
    if outages is not None and len(outages(steps)) >= getattr(agentfirst, "OUTAGE_SOURCES", 3):
        return False
    # ---- end agent vs Qwen Code
    if NOT_ASKED.search(text) or ("?" in text and OWN_WRITING.search(text)):
        return False  # known false triggers (review 12/12/2026): the papers a procedure needs, the person's own text
    try:
        from birds.harness import plan as taskplan

        # a question about documents (« qu'est-ce qu'un document de cadrage ? ») asks for none: a question counts
        # only with a verb of making (« peux-tu me faire un rapport sur … ? »)
        if text.endswith("?") and not re.search(r"\b" + taskplan._CREATE + r"\b", text, re.I):
            return False
        kinds = {i.kind for i in taskplan.extract(text, lang, "", False)}
    except Exception:  # noqa: BLE001 - a hint never breaks a turn
        return False
    return "document" in kinds


def missing_note(lang: str) -> str:
    return MISSING["en" if lang == "en" else "fr"]
