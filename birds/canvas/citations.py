"""Numbered sources of a deck or a document: the one place where citations become « [n] » / « [^n] » and a
« Sources » slide or the document's notes.

A writer (the progressive turn today, any research step tomorrow) puts « [k] » after a fact, k being the number of
the page it read in ``sources`` ({"n", "url", "title", "domain"}). ``attach`` then numbers the sources by first
citation (1, 2, 3 in reading order), drops a citation to a number nobody read, and gives the reader the list:

- a deck: « [1] » in the text and a last slide « Sources » (« [1] Title — https://… »), the same in the .pptx;
- a document: « [^1] » footnote calls and ``footnotes`` (« Title, domain — https://… »), numbered under the page in
  the preview and in the .docx.

``doc["sources"]`` keeps the cited ones, renumbered. Nothing is invented: a source never cited is not listed.
"""

from __future__ import annotations

import re

from . import dsl

CITE = re.compile(r"\[\^?(\d{1,2})\]")


def part_texts(p: dict) -> list[str]:
    out = [str(p.get(k) or "") for k in ("text", "by")]
    for it in p.get("items") or []:
        out += [str(v) for v in (it.values() if isinstance(it, dict) else [it])]
    for col in p.get("columns") or []:  # a comparison's points cite too (they were renumbered, never counted)
        out += [str(x) for x in (col.get("items") or [] if isinstance(col, dict) else [])]
    return out


def attach(doc: dict, sources: list[dict], kind: str | None = None) -> list[dict]:
    """Number the citations of ``doc`` by first appearance, drop unknown ones, list the cited sources (a « Sources »
    slide for a deck, footnotes for a document). Returns the cited sources, renumbered. In place."""
    kind = kind or doc.get("kind") or "doc"
    order: list[int] = []
    known = {s["n"] for s in sources}
    for b in doc.get("blocks") or []:
        for p in b.get("parts") or []:
            for t in part_texts(p) + [str(p.get("source") or "")]:
                for m in CITE.finditer(t):
                    k = int(m.group(1))
                    if k in known and k not in order:
                        order.append(k)
    remap = {old: new for new, old in enumerate(order, 1)}

    def renum(text: str) -> str:
        def sub(m):
            k = int(m.group(1))
            if k not in remap:
                return ""
            return f"[^{remap[k]}]" if kind == "doc" else f"[{remap[k]}]"

        return re.sub(r"\s?\[\^?(\d{1,2})\]", lambda m: (" " if kind == "deck" else "") + sub(m) if sub(m) else "",
                      text)  # fmt: skip

    for b in doc.get("blocks") or []:
        for p in b.get("parts") or []:
            for key in ("text", "by", "source", "caption"):
                if isinstance(p.get(key), str):
                    p[key] = renum(p[key]).strip()
            if isinstance(p.get("items"), list):
                p["items"] = [renum(x).strip() if isinstance(x, str) else
                              {k: renum(v).strip() if isinstance(v, str) else v for k, v in x.items()}
                              for x in p["items"]]  # fmt: skip
            for col in p.get("columns") or []:
                if isinstance(col, dict):
                    col["items"] = [renum(x).strip() for x in col.get("items") or []]
            if p.get("t") == "table":
                p["rows"] = [[renum(c).strip() for c in r] for r in p.get("rows") or []]
    by_n = {s["n"]: s for s in sources}
    cited = [{**by_n[old], "n": new} for old, new in remap.items()]
    doc["sources"] = cited
    if cited and kind == "deck":
        items = [f"[{s['n']}] {s['title']} — {s['url']}" + (f" ({s['licence']})" if s.get("licence") else "")
                 for s in cited]  # fmt: skip
        doc.setdefault("blocks", []).append({"id": f"b{len(doc['blocks']) + 1}", "title": "Sources", "notes": "",
                                             "parts": [{"t": "list", "items": items[: dsl.MAX_ITEMS],
                                                        "ordered": False}]})  # fmt: skip
    elif cited:
        doc["footnotes"] = [{"n": str(s["n"]), "text": f"{s['title']}, {s['domain']} — {s['url']}" + (
            f" ({s['licence']})" if s.get("licence") else "")} for s in cited]  # fmt: skip
    return cited
