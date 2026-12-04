"""The harness's net under a deck or a document the model wrote: what was left of the format's examples, and what a
reader must never see printed raw.

A small model copies the slots of the format it was shown (« ::: compare / <option A> | <option B> »): live, a CSRD
deck had columns titled « <option A> » and « <option B> », cards whose text was « <Elles couvrent les entreprises
cotées ou non> » (initial « < »), cards holding nothing but « [1] », the same fact twice on one slide, and « [1] »
after bullets when the deck had no source (askbird.io, 04/12/2026; docs/measures/progressive-2026-11-28-after.json
has « <étape> » x13). ``clean`` runs after the model wrote, on every deck and document (turn.finish_doc, an edit):

- a field that is a slot of the format (« <option A> », « <point B> », « <…> », « <étape> », « </étape> ») is
  dropped; real words wrapped in chevrons (« <Elles couvrent …> ») are kept without them;
- a comparison whose column titles were slots becomes a list of its points (no title is invented); a column left
  with nothing is dropped, and a comparison of fewer than two columns becomes a list;
- a card or a step with no words (nothing, or only « [1] ») is dropped; a point said twice on one slide is kept once;
- a citation « [n] » / « [^n] » that no listed source answers is removed (the reader would see a number pointing
  nowhere); the ones a source answers stay and are drawn as the source's mark by the preview, the .pptx, the .docx.

Generic: no subject, no phrase is named here; the slots are recognised by their shape and by the format's own
vocabulary (``slots``), read from the prompts themselves. In place; returns the list of repairs made.
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

WRAPPED = re.compile(r"^\s*<\s*(/?)\s*([^<>]{0,300}?)\s*>\s*$", re.S)
CITE = re.compile(r"\s?\[(\^?)([\w-]{1,8})\]")
_TRAIL_CITES = re.compile(r"(?:\s?\[\^?[\w-]{1,8}\])+\s*$")
_WORDY = re.compile(r"[^\W_]", re.U)
# the shape of a slot: a generic noun of the format, optionally lettered or numbered (« option A », « point 2 »)
_GENERIC = re.compile(
    r"^(?:\.{2,}|…+|-+|_+|x+|"
    r"(?:option|point|item|élément|element|colonne|column|ligne|row|valeur|value|libellé|label|nom|name|titre|title|"
    r"texte|text|chiffre|figure|nombre|number|date|étape|step|description|catégorie|category|source|auteur|author|"
    r"exemple|example|choix|choice|critère|criterion|idée|idea|fait|fact|thème|theme|sujet|topic)"
    r"(?:\s+[a-z0-9]{1,2})?)$",
    re.I,
)
# the slots the format showed before its examples became concrete (04/12/2026): a model trained on them still
# writes them
FORMER = ("<option A> <option B> <point A> <point B> <étape> <ce qu'on y fait> <nom> <description courte> <date> "
          "<step> <what happens> <name> <short description>")
SOURCES_TITLES = ("sources", "références", "references", "bibliographie", "bibliography")


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or "").lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).strip()


@lru_cache(maxsize=1)
def slots() -> frozenset[str]:
    """Every « <…> » slot the format prompts show the model (folded), read from the prompts themselves."""
    texts: list[str] = []
    try:
        from . import turn

        for v in turn.SPEC.values():
            texts += [str(x) for x in v.values()]
    except Exception:  # noqa: BLE001 - the shape rule still applies without the vocabulary
        pass
    try:
        from . import progressive

        for v in progressive.VISUAL_HINT.values():
            texts += [str(x) for x in v.values()]
    except Exception:  # noqa: BLE001
        pass
    texts.append(FORMER)
    return frozenset(_fold(m) for t in texts for m in re.findall(r"<([^<>\n]{1,80})>", t))


def is_slot(inner: str, closing: bool = False) -> bool:
    """True when the words between chevrons are a slot of the format, not content."""
    s = _fold(inner)
    if closing or not _WORDY.search(s):
        return True  # « </étape> », « <> », « <…> »
    if s in slots() or _GENERIC.match(s):
        return True
    # a one-word lowercase noun (« <nom> », « <unité> ») is a slot; a name (« <Bird> ») or a sentence is content
    return bool(re.fullmatch(r"[a-zà-öø-ÿ'-]{1,14}", inner.strip()))


def unwrap(text: object) -> tuple[str, str]:
    """(text, what) — what is "" (left as is), "slot" (dropped: returns "") or "unwrapped" (the chevrons removed).
    Citations after the chevrons (« <Elles couvrent …> [1] ») are kept with the words."""
    s = str(text or "")
    tail = _TRAIL_CITES.search(s)
    cites = tail.group(0).strip() if tail else ""
    core = s[: tail.start()] if tail else s
    m = WRAPPED.match(core)
    if not m:
        return s, ""
    if is_slot(m.group(2), bool(m.group(1))):
        return "", "slot"
    return (m.group(2).strip() + (" " + cites if cites else "")).strip(), "unwrapped"


def wordless(text: object) -> bool:
    """Nothing a reader can read once the citations are set aside (« [1] », « - », « ? »)."""
    return not _WORDY.search(CITE.sub("", str(text or "")))


def _key(text: str) -> str:
    """Two points are the same point when their words are (citations, case, accents and punctuation aside)."""
    return re.sub(r"[^\w]+", " ", _fold(CITE.sub("", text))).strip()


def known_marks(doc: dict) -> tuple[set[str], set[str]]:
    """The numbers a « [n] » may point to (the deck's listed sources), the keys a « [^n] » may (the footnotes)."""
    plain = {str(s.get("n")) for s in doc.get("sources") or [] if isinstance(s, dict)}
    for b in doc.get("blocks") or []:
        if _fold(b.get("title") or "") in SOURCES_TITLES:
            for p in b.get("parts") or []:
                for it in p.get("items") or []:
                    m = re.match(r"\s*\[(\d{1,3})\]", str(it))
                    if m:
                        plain.add(m.group(1))
    notes = {str(x.get("n")) for x in doc.get("footnotes") or [] if isinstance(x, dict)}
    if doc.get("kind") == "doc":
        notes |= plain
    return plain, notes


class _Run:
    def __init__(self, doc: dict, repairs: list[str]):
        self.doc, self.repairs = doc, repairs
        self.plain, self.notes = known_marks(doc)
        self.counts: dict[str, int] = {}

    def note(self, what: str, n: int = 1) -> None:
        if n:
            self.counts[what] = self.counts.get(what, 0) + n

    def marks(self, text: str) -> str:
        def sub(m: re.Match) -> str:
            ok = m.group(2) in (self.notes if m.group(1) else self.plain)
            if not ok:
                self.note("citation without a source removed")
            return m.group(0) if ok else ""

        return CITE.sub(sub, text)

    def field(self, text: object) -> str:
        """One field (a point, a title, a cell): its slot dropped, its chevrons removed, its dead citations too."""
        s, what = unwrap(text)
        if what == "slot":
            self.note("format slot dropped")
        elif what == "unwrapped":
            self.note("chevrons removed")
        return self.marks(s).strip() if s else ""


def _pair(item: dict, a: str, b: str) -> None:
    """« <Entreprises : elles couvrent …> » read as a card: the chevron opened in the title, closed in the text."""
    x, y = str(item.get(a) or ""), str(item.get(b) or "")
    if x.lstrip().startswith("<") and ">" not in x and y.rstrip().endswith(">") and "<" not in y:
        item[a], item[b] = x.lstrip()[1:].strip(), y.rstrip()[:-1].strip()


def _heading(text: str) -> bool:
    """Short enough to title a column, and not a sentence."""
    s = CITE.sub("", text).strip()
    return 0 < len(s) <= 40 and not s.endswith((".", "!", "?", ";", ":"))


def _list_part(items: list[str]) -> dict:
    return {"t": "list", "items": items, "ordered": False}


def _part(run: _Run, p: dict, seen: set[str]) -> list[dict]:
    """The part cleaned: [] when nothing is left of it, or the part(s) that replace it."""
    t = p.get("t")
    if t == "code":
        return [p]

    def fresh(text: str) -> bool:
        k = _key(text)
        if not k:
            return False
        if k in seen:
            run.note("repeated point removed")
            return False
        seen.add(k)
        return True

    if t in ("text", "heading", "callout"):
        p["text"] = run.field(p.get("text"))
        return [p] if not wordless(p["text"]) else []
    if t == "list":
        items = []
        for it in p.get("items") or []:
            indent = re.match(r"\s*", str(it)).group(0)
            s = run.field(it)
            if not wordless(s) and fresh(s):
                items.append(indent + s)
        p["items"] = items
        return [p] if items else []
    if t == "quote":
        p["text"], p["by"] = run.field(p.get("text")), run.field(p.get("by"))
        return [p] if not wordless(p["text"]) else []
    if t == "kpi":
        keep = []
        for k in p.get("items") or []:
            if not isinstance(k, dict):
                continue
            for f in ("value", "label", "delta"):
                k[f] = run.field(k.get(f))
            if not wordless(k["value"]):
                keep.append(k)
        p["items"] = keep
        return [p] if keep else []
    if t == "timeline":
        keep = []
        for x in p.get("items") or []:
            if not isinstance(x, dict):
                continue
            x["when"], x["what"] = run.field(x.get("when")), run.field(x.get("what"))
            if not wordless(x["what"]) or not wordless(x["when"]):
                keep.append(x)
        p["items"] = keep
        return [p] if keep else []
    if t in ("steps", "cards"):
        keep = []
        for x in p.get("items") or []:
            if not isinstance(x, dict):
                continue
            _pair(x, "title", "text")
            x["title"], x["text"] = run.field(x.get("title")), run.field(x.get("text"))
            if wordless(x["title"]) and not wordless(x["text"]):
                # a card titled by a citation alone: its words carry it, the citation stays with them
                x["text"] = " ".join([x["text"], *(m.group(0).strip() for m in CITE.finditer(x["title"]))]).strip()
                x["title"] = ""
            if wordless(x["title"]) and wordless(x["text"]):
                run.note("empty card removed")
                continue
            if not fresh(x["title"] + " " + x["text"]):
                continue
            keep.append(x)
        p["items"] = keep
        return [p] if keep else []
    if t == "compare":
        cols = [c for c in p.get("columns") or [] if isinstance(c, dict)]
        heads = [unwrap(c.get("title"))[1] for c in cols]
        out_cols = []
        for c in cols:
            c["title"] = run.field(c.get("title"))
            c["items"] = [s for s in (run.field(x) for x in c.get("items") or []) if not wordless(s)]
            if c["items"] or not wordless(c["title"]):
                out_cols.append(c)
        if "slot" in heads and len(out_cols) >= 2 and all(len(c["items"]) >= 2 and _heading(c["items"][0])
                                                          for c in out_cols):
            # the format's header row copied above the model's own (« <option A> | <option B> » then « Orient-Express
            # | Trains de nuit modernes »): its first row is the titles it meant
            for c in out_cols:
                c["title"] = c["items"].pop(0)
            heads = []
            run.note("comparison titles taken from its first row")
        if "slot" in heads or len(out_cols) < 2 or any(wordless(c["title"]) for c in out_cols):
            # titles the model never wrote: its points as a list, nothing invented
            run.note("comparison without real column titles shown as a list")
            items = [s for c in out_cols for s in c["items"] if fresh(s)]
            if not items and out_cols:
                items = [c["title"] for c in out_cols if not wordless(c["title"]) and fresh(c["title"])]
            return [_list_part(items)] if items else []
        for c in out_cols:  # the same point twice in the comparison: kept where it came first
            c["items"] = [s for s in c["items"] if fresh(s)]
        p["columns"] = out_cols
        return [p]
    if t == "table":
        p["rows"] = [[run.field(c) for c in r] for r in p.get("rows") or [] if isinstance(r, list)]
        p["rows"] = [r for r in p["rows"] if any(not wordless(c) for c in r)]
        return [p] if p["rows"] else []
    if t == "image":
        if p.get("media"):
            return [p]
        q, what = unwrap(p.get("query"))
        if what == "slot" or (not q.strip() and not p.get("missing")):
            run.note("picture of a format slot dropped")
            return []
        p["query"] = q
        for f in ("alt", "caption"):
            if isinstance(p.get(f), str):
                p[f] = run.field(p[f])
        return [p]
    if t == "chart":
        for f in ("unit", "title", "source"):
            if isinstance(p.get(f), str):
                p[f] = run.field(p[f])
        return [p]
    return [p]


def clean(doc: dict, repairs: list[str] | None = None) -> list[str]:
    """Drop the format's slots, empty cards, repeated points and dead citations of a deck or a document (in place).
    Returns the repairs made (also appended to ``repairs``)."""
    repairs = repairs if repairs is not None else []
    if not isinstance(doc, dict) or doc.get("kind") not in ("deck", "doc"):
        return []
    run = _Run(doc, repairs)
    for key in ("title", "subtitle"):
        if isinstance(doc.get(key), str):
            doc[key] = run.field(doc[key])
    cover = doc.get("cover")
    if isinstance(cover, dict) and not cover.get("media") and unwrap(cover.get("query"))[1] == "slot":
        doc.pop("cover", None)
        run.note("picture of a format slot dropped")
    for b in doc.get("blocks") or []:
        if not isinstance(b, dict):
            continue
        if _fold(b.get("title") or "") in SOURCES_TITLES:
            continue  # the list of sources: « [1] Title — url » is its definition, never a call
        b["title"] = run.field(b.get("title"))
        seen: set[str] = set()
        parts = []
        for p in b.get("parts") or []:
            if isinstance(p, dict):
                parts += _part(run, p, seen)
        b["parts"] = parts
    out = [f"{what} ({n})" for what, n in run.counts.items()]
    repairs += out
    return out


def leaks(doc: dict) -> int:
    """How many fields of ``doc`` a reader would see wrong: a slot or chevrons, a wordless card. For the measures."""
    n = 0

    def look(s: object) -> None:
        nonlocal n
        if unwrap(s)[1]:
            n += 1

    for key in ("title", "subtitle"):
        look(doc.get(key))
    for b in doc.get("blocks") or []:
        look(b.get("title"))
        for p in b.get("parts") or []:
            for f in ("text", "by"):
                if p.get(f):
                    look(p[f])
            for it in p.get("items") or []:
                if isinstance(it, dict):
                    for v in it.values():
                        look(v)
                    if p.get("t") in ("cards", "steps") and wordless(it.get("title")) and wordless(it.get("text")):
                        n += 1
                else:
                    look(it)
            for c in p.get("columns") or [] if p.get("t") == "compare" else []:
                look(c.get("title"))
                for it in c.get("items") or []:
                    look(it)
            for r in p.get("rows") or []:
                if p.get("t") == "table":
                    for c in r:
                        look(c)
    return n
