"""The harness's net under a deck or a document the model wrote: what was left of the format's examples, and what a
reader must never see printed raw.

A small model copies the slots of the format it was shown (« ::: compare / <option A> | <option B> »): live, a CSRD
deck had columns titled « <option A> » and « <option B> », cards whose text was « <Elles couvrent les entreprises
cotées ou non> » (initial « < »), cards holding nothing but « [1] », the same fact twice on one slide, and « [1] »
after bullets when the deck had no source (askbird.io, 04/12/2026; docs/measures/progressive-2026-11-28-after.json
has « <étape> » x13). ``clean`` runs after the model wrote, on every deck and document (turn.finish_doc, an edit):

- a field that is a slot of the format (« <option A> », « <point B> », « <…> », « <étape> », « </étape> », a short
  lowercase phrase « <nom de la rue> ») is dropped; real words wrapped in chevrons (« <Elles couvrent …> ») are kept
  without them; an HTML element (« <header> », « </div> ») or a variable (« <x> ») is content, left as written;
- a comparison whose column titles were slots becomes a list of its points (no title is invented), unless its first
  row names the columns; a kept comparison is read row by row: a cell keeps its place, only a whole row said twice
  or empty is dropped (« Oui | Oui » is a row, never a repeat);
- a card or a step with no words (nothing, or only « [1] ») is dropped; a point said twice on one slide is kept once;
- a citation « [1] » / « [^n] » that no listed source answers is removed (the reader would see a number pointing
  nowhere); the ones a source answers stay and are drawn as the source's mark by the preview, the .pptx, the .docx.
  « [sic] », « [x] », a link's « [label](url) », « M[2] » and anything in `code` are not citations.
- a title that was only a slot falls back on the request's subject (the document) or the deck's title (a slide).

Generic: no subject, no phrase is named here; the slots are recognised by their shape and by the format's own
vocabulary (``slots``), read from the prompts themselves. In place; returns the list of repairs made.
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

WRAPPED = re.compile(r"^\s*<\s*(/?)\s*([^<>]{0,300}?)\s*>\s*$", re.S)
# a call: « [1] » (a number, a listed source) or « [^note] » (a footnote); never « [sic] », « [x] », « [A] », a link's
# label « [ici](https://…) », nor inside `code` (``_outside_code``)
CITE = re.compile(r"\s?\[(\^[\w-]{1,8}|\d{1,3})\](?!\()")
_TRAIL_CITES = re.compile(r"(?:\s?\[(?:\^[\w-]{1,8}|\d{1,3})\](?!\())+\s*$")
_CODE = re.compile(r"(`[^`\n]+`)")
_WORDY = re.compile(r"[^\W_]", re.U)
# the shape of a slot: a generic noun of the format, optionally lettered or numbered (« option A », « point 2 »)
_NOUNS = (r"(?:option|point|item|élément|element|colonne|column|ligne|row|valeur|value|libellé|label|nom|name|titre|"
          r"title|texte|text|chiffre|figure|nombre|number|date|étape|step|description|catégorie|category|source|"
          r"auteur|author|exemple|example|choix|choice|critère|criterion|idée|idea|fait|fact|thème|theme|sujet|topic)")
_GENERIC = re.compile(rf"^(?:\.{{2,}}|…+|-+|_+|x{{2,}}|{_NOUNS}(?:\s+[a-z0-9]{{1,2}})?)$", re.I)
# a slot said in words: one of those nouns qualified (« <nom de la rue> », « <titre court> »), or what a field holds
# (« <ce qu'il coûte> », « <what it measures> »); « <pollinisation naturelle> » is words of the subject, kept
_PHRASE = re.compile(rf"^(?:{_NOUNS}s?\b|ce qu|ce qui|what |how |who |which )", re.I)
# the slots the format showed before its examples became concrete (04/12/2026): a model trained on them still
# writes them
FORMER = ("<option A> <option B> <point A> <point B> <étape> <ce qu'on y fait> <nom> <description courte> <date> "
          "<step> <what happens> <name> <short description>")
SOURCES_TITLES = ("sources", "références", "references", "bibliographie", "bibliography")
# « Sources (suite) », « Sources (cont.) »: the next slides of the list (citations.sources_blocks)
_MORE_SOURCES = re.compile(r"^(?:sources?|references?|bibliograph(?:ie|y))\s*\((?:suite|cont(?:inued|\.)?)\)$")


def is_sources(b: dict) -> bool:
    """The list of sources (its role, set by citations.attach, or its title, « Sources (suite) » included): « [1]
    Titre — url » is its definition, never a call, and its rows are a record the harness wrote, never touched here."""
    if b.get("role") == "sources":
        return True
    t = _fold(b.get("title") or "")
    return t in SOURCES_TITLES or bool(_MORE_SOURCES.match(t))
# the elements of HTML: « <header> », « </div> », « <a href=…> » in a deck about the web are content, never a slot
HTML_TAGS = frozenset(
    "a abbr address article aside audio b base blockquote body br button canvas caption cite code col dd details "
    "dialog div dl dt em embed fieldset figcaption footer form h1 h2 h3 h4 h5 h6 head header hr html i iframe img "
    "input ins kbd legend li link main mark meta meter nav noscript object ol optgroup option output p picture pre "
    "progress q s samp script section select slot small span strong style sub summary sup svg table tbody td "
    "template textarea tfoot th thead time tr u ul var video wbr".split()
)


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


def literal(inner: str) -> bool:
    """« header », « div class="x" », « br/ », « a href=… » (an HTML element), « x » (a variable): written as such,
    chevrons included."""
    t = inner.strip()
    if re.fullmatch(r"[a-z]", t):
        return True
    m = re.fullmatch(r"([a-zA-Z][a-zA-Z0-9]{0,9})\s*/?|([a-zA-Z][a-zA-Z0-9]{0,9})\s+[^<>]*=[^<>]*", t)
    return bool(m) and (m.group(1) or m.group(2)).lower() in HTML_TAGS


def is_slot(inner: str, closing: bool = False) -> bool:
    """True when the words between chevrons are a slot of the format, not content."""
    s = _fold(inner)
    if not _WORDY.search(s):
        return True  # « <> », « <…> »
    if s in slots():
        return True  # the format's own words win (« <label> », « <title> » were shown as slots)
    if literal(inner):
        return False  # « <header> », « </div> », a variable « <x> »: content
    if closing or _GENERIC.match(s):
        return True  # « </étape> », « <option C> », « <point 3> »
    # a one-word lowercase noun (« <nom> », « <unité> ») or a slot said in words (« <nom de la rue> ») is a slot; a
    # name (« <Bird> »), a figure, words of the subject or a sentence are content
    t = inner.strip()
    if not re.fullmatch(r"[a-zà-öø-ÿ'’ -]{2,40}", t) or len(t.split()) > 5:
        return False
    return " " not in t or bool(_PHRASE.match(t.lower()))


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
    if literal(m.group(2)) and not is_slot(m.group(2), bool(m.group(1))):
        return s, ""  # « <header> », « <div class="x"> », « <x> »: written as it is
    if is_slot(m.group(2), bool(m.group(1))):
        return "", "slot"
    return (m.group(2).strip() + (" " + cites if cites else "")).strip(), "unwrapped"


_INNER = re.compile(r"<(/?)([^<>\n]{1,80})>")
_SENTENCES = re.compile(r"(?<=[.!?;])\s+")


def _slot_here(m: re.Match) -> bool:
    """The chevrons of ``m`` hold a slot of the format. Symbols alone are content (« <=> », « <-> », « <|> »: the
    operators of a maths, logic or programming course), except the format's own « <…> », « <...> », « <___> »."""
    inner = m.group(2)
    if not _WORDY.search(inner) and not re.fullmatch(r"\s*(?:\.{2,}|…+|_{2,})\s*", inner):
        return False
    return is_slot(inner, bool(m.group(1))) and not literal(inner)


def inner_slot(text: object) -> bool:
    """A format slot inside a longer field (« Capacité installée: <nombre> », « chez <entreprise>. »)."""
    return any(_slot_here(m) for m in _INNER.finditer(str(text or "")))


# what a slot may not follow once cut out: a preposition, an article, a colon (« chez . », « chez, puis »,
# « Capacité installée: », « Contact : pour toute question »)
_DANGLING = re.compile(r"(?:\b(?:chez|de|du|des|d|à|au|aux|en|par|pour|avec|sur|dans|le|la|les|l|un|une|et|ou|"
                       r"at|of|for|with|by|in|on|to|the|a|an|and|or)|[:–—-])\W*$", re.I)  # fmt: skip
# what a slot may not precede: a unit (« produit <nombre> MW par an » → « produit MW par an »)
_UNIT_NEXT = re.compile(r"^\s*(?:%|‰|€|\$|£|°C?|(?:[kMGT]?W(?:h|c)?|[kMG]?€|k?m[²³]?|km/h|kg|g|t|tonnes?|euros?|"
                        r"dollars?|ans?|years?|mois|months?|jours?|days?|heures?|hours?|h|min|habitants?|people|"
                        r"personnes?|salariés?|employees?|clients?|customers?|fois|times)\b)", re.I)  # fmt: skip
# a figure the sentence is built on (« produit <nombre> par an »): without it, the rest of the sentence says nothing
_FIGURE_SLOT = re.compile(r"^\s*(?:nombre|chiffre|montant|valeur|quantité|pourcentage|taux|prix|number|figure|"
                          r"amount|value|quantity|percentage|rate|price)\b", re.I)  # fmt: skip


def _broken_at(m: re.Match) -> bool:
    """Cutting the slot ``m`` out of its sentence leaves it broken: it follows a preposition, an article or a colon,
    it precedes a unit, or it is a figure with more words after it."""
    before, after = m.string[: m.start()], m.string[m.end():]
    rest = _TRAIL_CITES.sub("", after).strip(" .;!?")
    return bool(_DANGLING.search(before) or _UNIT_NEXT.match(after)
                or (rest and _FIGURE_SLOT.match(_fold(m.group(2)))))  # fmt: skip


def _cut_slots(sentence: str) -> str:
    """The sentence with its slots cut out, or '' when what is left is broken (a dangling word, a lone unit, a
    sentence built on the missing figure)."""
    slots_in = [m for m in _INNER.finditer(sentence) if _slot_here(m)]
    if any(_broken_at(m) for m in slots_in):
        return ""
    left = _INNER.sub(lambda m: "" if _slot_here(m) else m.group(0), sentence)
    left = re.sub(r"\s+([.,;:!?])", r"\1", re.sub(r"\s{2,}", " ", left)).strip()
    core = _TRAIL_CITES.sub("", left).rstrip(" .;!?")
    if len(_WORDY.findall(core)) < 4 or _DANGLING.search(core) or not re.search(r"\w", core):
        return ""
    return left


def drop_inner(text: object) -> str:
    """The field without its format slots: a slot is cut out only when the sentence still stands without it
    (« à partir de 2028 <date> [2] » → « à partir de 2028 [2] »); a sentence left broken goes whole, never
    « chez . » nor « Capacité installée: ». '' when nothing stands."""
    s = str(text or "")
    if not inner_slot(s):
        return s
    out = [x if not inner_slot(x) else _cut_slots(x) for x in _SENTENCES.split(s)]
    return " ".join(x for x in out if x).strip()


def is_call(m: re.Match) -> bool:
    """A « [2] » glued to a one-character word is an index (« M[2] », « a[1] »), not a call."""
    s, i = m.string, m.start()
    if m.group(0)[:1].isspace() or i == 0 or not s[i - 1].isalnum():
        return True
    return i >= 2 and s[i - 2].isalnum()


def _outside_code(text: str, fn) -> str:
    """``fn`` applied to the text around its `code` spans, never inside them (« `arr[1]` » is code)."""
    return "".join(c if i % 2 else fn(c) for i, c in enumerate(_CODE.split(text)))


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
        if isinstance(b, dict) and is_sources(b):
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
    def __init__(self, doc: dict, repairs: list[str], calls: bool = True):
        self.doc, self.repairs, self.calls = doc, repairs, calls
        self.plain, self.notes = known_marks(doc)
        self.counts: dict[str, int] = {}

    def note(self, what: str, n: int = 1) -> None:
        if n:
            self.counts[what] = self.counts.get(what, 0) + n

    def marks(self, text: str) -> str:
        if not self.calls:
            return text  # a preview while it is written: its sources are listed at the end

        def sub(m: re.Match) -> str:
            g = m.group(1)
            if not is_call(m):
                return m.group(0)
            ok = g[1:] in self.notes if g.startswith("^") else g in self.plain
            if not ok:
                self.note("citation without a source removed")
            return m.group(0) if ok else ""

        return _outside_code(text, lambda chunk: CITE.sub(sub, chunk))

    def field(self, text: object) -> str:
        """One field (a point, a title, a cell): its slot dropped, its chevrons removed, its dead citations too."""
        s, what = unwrap(text)
        if what == "slot":
            self.note("format slot dropped")
        elif what == "unwrapped":
            self.note("chevrons removed")
        elif inner_slot(s):
            s = drop_inner(s)
            self.note("sentence with a format slot dropped")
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


def _rows(cols: list[dict]) -> list[list[str]]:
    """The comparison read row by row (a shorter column gives empty cells)."""
    n = max((len(c["items"]) for c in cols), default=0)
    return [[c["items"][i] if i < len(c["items"]) else "" for c in cols] for i in range(n)]


def _header_row(row: list[str]) -> bool:
    """A row that names the columns (« Orient-Express | Trains de nuit modernes »), not one that compares them: short,
    no figure, and its cells share no word (« Prix bas | Prix élevé » is a point compared, never two titles)."""
    if not all(_heading(x) and not re.search(r"\d", x) for x in row):
        return False
    words = [{w for w in _key(x).split() if len(w) > 2} for x in row]
    return all(not (words[i] & words[j]) for i in range(len(words)) for j in range(i + 1, len(words)))


def _sides(run: _Run, text: str) -> str:
    """« <ce qu'il mesure> : <chiffre> » (a key figure of the format's example turned into a point,
    dsl.settle_kpi): each side of « label : value » read as a field of its own, a slot side dropped, chevrons around
    words removed. A point with no slot on either side is returned as it is."""
    bits = text.split(" : ")
    if len(bits) != 2:
        return text
    got = [unwrap(x) for x in bits]
    if not any(what for _, what in got):
        return text
    for _, what in got:
        if what == "slot":
            run.note("format slot dropped")
        elif what == "unwrapped":
            run.note("chevrons removed")
    return " : ".join(x.strip() for x, _ in got if x.strip())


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
            s = run.field(_sides(run, str(it)))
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
        for c in cols:
            c["title"] = run.field(c.get("title"))
            # a cell keeps its place: the columns are read row by row (« Oui | Non »), so a cell emptied here stays
            # an empty cell and a cell that says what its neighbour says is not a repeat
            c["items"] = [run.field(x) for x in c.get("items") or []]
        rows = _rows(cols)
        out_cols = [c for j, c in enumerate(cols) if not wordless(c["title"]) or any(not wordless(r[j]) for r in rows)]
        keep = [j for j, c in enumerate(cols) if c in out_cols]
        rows = [[r[j] for j in keep] for r in rows]
        if "slot" in heads and len(out_cols) >= 2 and len(rows) >= 2 and _header_row(rows[0]):
            # the format's header row copied above the model's own (« <option A> | <option B> » then « Orient-Express
            # | Trains de nuit modernes »): its first row is the titles it meant
            for c, x in zip(out_cols, rows.pop(0), strict=True):
                c["title"] = x
            heads = []
            run.note("comparison titles taken from its first row")
        if "slot" in heads or len(out_cols) < 2 or any(wordless(c["title"]) for c in out_cols):
            # titles the model never wrote: its points as a list (no row to keep in line any more), nothing invented
            run.note("comparison without real column titles shown as a list")
            items = [x for j in range(len(out_cols)) for r in rows if not wordless(x := r[j]) and fresh(x)]
            if not items and out_cols:
                items = [c["title"] for c in out_cols if not wordless(c["title"]) and fresh(c["title"])]
            return [_list_part(items)] if items else []
        kept: list[list[str]] = []
        keys: set[tuple[str, ...]] = set()
        for r in rows:
            k = tuple(_key(x) for x in r)
            if not any(k):
                continue  # a row with nothing in it
            if k in keys or any(all(not x or x == y for x, y in zip(k, o, strict=True)) for o in keys):
                # the same row, or the same row with a cell left empty (« Sans audit [1] | <point B> » after
                # « Sans audit [1] | Audité [1] », the owner's CSRD slide): said twice on one slide
                run.note("repeated row removed")
                continue
            keys.add(k)
            kept.append(r)
        for j, c in enumerate(out_cols):
            items = [r[j] for r in kept]
            while items and wordless(items[-1]):
                items.pop()  # the foot of a shorter column: nothing to keep in line
            c["items"] = items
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


def clean(doc: dict, repairs: list[str] | None = None, title: str = "", calls: bool = True) -> list[str]:
    """Drop the format's slots, empty cards, repeated points and dead citations of a deck or a document (in place).
    A title that was only a slot is never left blank: the deck's or document's falls back on ``title`` (the request's
    subject, turn.finish_doc), a slide's on the deck's title. ``calls=False`` (a preview still being written, its sources
    not listed yet) leaves the citations to the final pass. Returns the repairs made (also appended to
    ``repairs``)."""
    repairs = repairs if repairs is not None else []
    if not isinstance(doc, dict) or doc.get("kind") not in ("deck", "doc"):
        return []
    run = _Run(doc, repairs, calls)
    for key in ("title", "subtitle"):
        if isinstance(doc.get(key), str):
            doc[key] = run.field(doc[key])
    if not doc.get("title") and title:
        doc["title"] = title
    cover = doc.get("cover")
    if isinstance(cover, dict) and not cover.get("media") and unwrap(cover.get("query"))[1] == "slot":
        doc.pop("cover", None)
        run.note("picture of a format slot dropped")
    for b in doc.get("blocks") or []:
        if not isinstance(b, dict):
            continue
        if is_sources(b):
            continue  # the list of sources (« Sources (suite) » too): « [1] Title — url » is its definition, never a call
        was = str(b.get("title") or "").strip()
        b["title"] = run.field(was)
        if was and not b["title"] and doc.get("kind") == "deck" and doc.get("title"):
            b["title"] = doc["title"]  # a slide's title that was a slot: the deck's, never an empty heading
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
        if unwrap(s)[1] or any(unwrap(x)[1] for x in str(s or "").split(" : ") if " : " in str(s or "")):
            n += 1  # a field, or a side of a « label : value » point, that is a slot or chevrons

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
