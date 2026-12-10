"""Documents as a tree of addressable blocks, edited by named operations, inspected before and verified after.

The document (``dsl`` model, ``kind: doc``) is a list of sections with stable ids (``b1``, ``b2``…), each holding
parts: paragraphs, sub-headings, lists, tables, figures (image / chart) with captions, callouts, quotes. The model
never writes the document again to change it; it names an operation on a block:

    insert_after      {after: id|"start"|"end", content: "# Title\\n…"}        a new section
    replace_block     {id, content}                                           a section rewritten (all of it)
    append_to_section {id, content}                                           paragraphs / list / table added at the
                                                                              end of a section, the rest untouched
    delete_block      {id}                       move_block {id, after}
    update_table_cell {id, row, col, value[, table]}                          one cell of a table (row 0 = header)
    insert_figure     {after|id, source: "chart" | "table" | "<picture.png>"}  a chart / table / picture the
                                                                              conversation holds (tool result or the
                                                                              user's own file), never one invented
    read_block        {id}                                                    inspect: the block's full text is
                                                                              returned before acting

The same operations exist in the text format the model already writes (``turn.DOC_PATCH``): ``@append b3``,
``@cell b3 2 3 = 120 000``, ``@figure after b3 photo.jpg``, ``@read b3``, next to ``@after`` / ``@replace`` /
``@delete`` / ``@move``. A JSON object ``{"ops": [...]}`` with the names above is accepted too (``from_json``).

After every edit the harness verifies (``guard``): blocks the edit did not concern are byte-identical (else put back),
a section that lost words although nobody asked to shorten is restored, a section deleted without being asked is put
back, and the model gets a diff summary (``summary``: which blocks changed, words added / removed) and, when something
was rolled back, an error that says what failed and what to write instead (``Guarded.issues``).

Backward compatibility: a ``make_document`` call in today's format (the trained tool, captured on a canvas turn) is
mapped onto these operations (``ops_from_tool_doc``): sections found by title are replaced only if they changed, new
sections are inserted where they stand, sections it left out are kept (never deleted by omission).
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field

from . import dsl, patch

# ------------------------------------------------------------------ the catalogue (for prompts, schemas, tests)

OPERATIONS = ("insert_after", "replace_block", "append_to_section", "delete_block", "move_block", "update_table_cell",
              "insert_figure", "read_block")  # fmt: skip

SCHEMA = {
    "type": "object",
    "properties": {"ops": {"type": "array", "maxItems": 12, "items": {
        "type": "object", "required": ["op"],
        "properties": {"op": {"enum": list(OPERATIONS)}, "id": {"type": "string"}, "after": {"type": "string"},
                       "content": {"type": "string"}, "row": {"type": "integer"}, "col": {"type": "integer"},
                       "value": {"type": "string"}, "table": {"type": "integer"}, "source": {"type": "string"}}}}},
    "required": ["ops"],
}  # fmt: skip

_ID = re.compile(r"^b\d{1,4}$")
_WORD = re.compile(r"[0-9A-Za-zÀ-ÖØ-öø-ÿŒœ]+(?:['’][0-9A-Za-zÀ-ÖØ-öø-ÿŒœ]+)*")


# ------------------------------------------------------------------ words, fingerprints, diff


def fingerprint(block: dict) -> str:
    """The block as bytes: two blocks are « identical » when these are equal."""
    return json.dumps(block, sort_keys=True, ensure_ascii=False)


def block_words(block: dict) -> list[str]:
    """The words a reader sees in a block (title, text, list items, table cells, captions), lower-cased."""
    return [w.lower() for w in _WORD.findall(dsl.block_dsl(block, ids=False))]


def _overlap(a: list[str], b: list[str]) -> int:
    return sum((Counter(a) & Counter(b)).values())


@dataclass
class Change:
    id: str
    title: str
    status: str  # added | removed | changed | moved
    plus: int = 0
    minus: int = 0
    before: int = 0  # words before
    after: int = 0  # words after


@dataclass
class Diff:
    changes: list[Change] = field(default_factory=list)
    same: list[str] = field(default_factory=list)  # ids identical byte for byte

    def ids(self, *status: str) -> list[str]:
        return [c.id for c in self.changes if not status or c.status in status]

    def ui(self) -> list[dict]:
        """For the version strip of the canvas (canvas.js changeStrip): one entry per section changed."""
        return [{"id": c.id, "name": c.title or c.id, "status": c.status, "plus": c.plus, "minus": c.minus}
                for c in self.changes][:12]  # fmt: skip


def diff(base: dict | None, new: dict | None) -> Diff:
    """Which blocks of ``new`` differ from ``base`` (by id), with the words each gained and lost."""
    old = {b.get("id"): b for b in (base or {}).get("blocks") or []}
    cur = {b.get("id"): b for b in (new or {}).get("blocks") or []}
    out = Diff()
    old_order = [i for i in old if i in cur]
    new_order = [i for i in cur if i in old]
    moved = _moved_set(old_order, new_order) if old_order != new_order else set()
    for b in (new or {}).get("blocks") or []:
        bid = b.get("id")
        if bid not in old:
            w = block_words(b)
            out.changes.append(Change(bid, b.get("title") or "", "added", len(w), 0, 0, len(w)))
            continue
        if fingerprint(old[bid]) == fingerprint(b):
            if bid in moved:
                out.changes.append(Change(bid, b.get("title") or "", "moved"))
            else:
                out.same.append(bid)
            continue
        a, z = block_words(old[bid]), block_words(b)
        kept = _overlap(a, z)
        out.changes.append(Change(bid, b.get("title") or "", "changed", len(z) - kept, len(a) - kept, len(a), len(z)))
    for bid, b in old.items():
        if bid not in cur:
            w = block_words(b)
            out.changes.append(Change(bid, b.get("title") or "", "removed", 0, len(w), len(w), 0))
    return out


def _moved_set(old_order: list[str], new_order: list[str]) -> set[str]:
    """The fewest blocks whose moves explain the new order: those outside a longest run kept in the old order (the
    blocks between the old and the new place of a moved one only shifted)."""
    pos = [old_order.index(b) for b in new_order]
    best: list[list[int]] = []  # best[k]: an increasing run of length k + 1 ending lowest
    for k, p in enumerate(pos):
        run = max((r for r in best if pos[r[-1]] < p), key=len, default=[])
        best.append([*run, k])
    keep = max(best, key=len, default=[])
    return {new_order[k] for k in range(len(new_order)) if k not in set(keep)}


def summary(d: Diff, lang: str = "en", limit: int = 8) -> str:
    """The diff summary returned to the model after its edit (in the language of its instructions: English)."""
    if not d.changes:
        return "No block changed."
    bits = []
    for c in d.changes[:limit]:
        name = f"{c.id} “{c.title[:50]}”" if c.title else c.id
        if c.status == "added":
            bits.append(f"{name} added (+{c.plus} words)")
        elif c.status == "removed":
            bits.append(f"{name} deleted (−{c.minus} words)")
        elif c.status == "moved":
            bits.append(f"{name} moved (text identical)")
        else:
            bits.append(f"{name} changed (+{c.plus} / −{c.minus} words, {c.before} → {c.after})")
    more = f"; and {len(d.changes) - limit} more" if len(d.changes) > limit else ""
    same = f". Identical byte for byte: {len(d.same)} block(s)" if d.same else ""
    return "Changes: " + "; ".join(bits) + more + same + "."


DICTATED_MAX = 40  # words: beyond this an addition is Bird's writing, judged by the model
DICTATED_SHARE = 0.8  # of the words added, this share at least must be the user's own


def dictated_append(base: dict | None, new: dict | None, words: str) -> bool:
    """The edit is the user's own words added to one section and nothing else: one block changed, no word lost, at
    most ``DICTATED_MAX`` words gained, and at least 80 % of them written in the request. The harness has checked it
    against the request word for word: the model's edit check would add a generation and nothing more."""
    d = diff(base, new)
    if len(d.changes) != 1 or d.changes[0].status != "changed":
        return False
    c = d.changes[0]
    if c.minus or not 0 < c.plus <= DICTATED_MAX:
        return False
    old = next(b for b in (base or {}).get("blocks") or [] if b.get("id") == c.id)
    cur = next(b for b in (new or {}).get("blocks") or [] if b.get("id") == c.id)
    gained = list((Counter(block_words(cur)) - Counter(block_words(old))).elements())
    asked = Counter(w.lower() for w in _WORD.findall(words or ""))
    return bool(gained) and _overlap(gained, list(asked.elements())) >= DICTATED_SHARE * len(gained)


# ------------------------------------------------------------------ verify: rollback of damaged or unasked changes

_ADD = re.compile(r"\b(?:ajoute[rz]?|rajoute[rz]?|ins[èe]re[rz]?|compl[eè]te[rz]?|pr[ée]cise[rz]?|mentionne[rz]?|"
                  r"indique[rz]?|signale[rz]?|note[rz]?|add|insert|append|mention|note|include)\b", re.I)  # fmt: skip
_REWRITE = re.compile(r"\b(?:r[ée][ée]cri[st]|r[ée][ée]crire|reformule[rz]?|remplace[rz]?|refais|refaire|"
                      r"retravaille[rz]?|traduis|tradui[st]|translate|rewrite|rephrase|replace|redo|restructure[rz]?|"
                      r"r[ée]organise[rz]?|change[rz]?|modifie[rz]?|corrige[rz]?|fix|correct)\b", re.I)  # fmt: skip
MIN_WORDS = 15  # a section shorter than this is not judged on its length
SHRINK = 0.8  # a section kept under 80 % of its words without a shortening ask is damaged
KEEP = 0.6  # on a pure addition, at least 60 % of a changed section's words must remain


@dataclass
class Guarded:
    doc: dict
    diff: Diff
    issues: list[str] = field(default_factory=list)  # for the model: what failed, what to write instead
    rolled: list[str] = field(default_factory=list)  # ids put back as they were
    repaired: list[str] = field(default_factory=list)  # small repairs made in place (no retry needed)


def _restore(out: dict, base: dict, bid: str) -> None:
    old = next(b for b in base["blocks"] if b.get("id") == bid)
    blocks = out["blocks"]
    i = next((k for k, b in enumerate(blocks) if b.get("id") == bid), -1)
    if i >= 0:
        blocks[i] = dsl.clone(old)
        return
    # deleted: put back after the nearest earlier block that survived (else first)
    order = [b.get("id") for b in base["blocks"]]
    at = 0
    for prev in reversed(order[: order.index(bid)]):
        j = next((k for k, b in enumerate(blocks) if b.get("id") == prev), -1)
        if j >= 0:
            at = j + 1
            break
    blocks.insert(at, dsl.clone(old))


def guard(base: dict | None, new: dict | None, words: str = "", target: str | None = None) -> Guarded:
    """``new`` checked against ``base`` for a document edit asked by ``words``: damaged sections and deletions nobody
    asked for are rolled back (the rest of the edit is kept), with an actionable error for each."""
    if not isinstance(base, dict) or not isinstance(new, dict) or base.get("kind") != "doc" or \
            new.get("kind") != "doc":  # fmt: skip
        return Guarded(new, diff(base, new))
    w = words or ""
    shorten = bool(patch._SHORT_ASK.search(w))
    delete_ok = bool(patch._DELETE.search(w))
    pure_add = bool(_ADD.search(w)) and not _REWRITE.search(w) and not shorten
    d = diff(base, new)
    out = dsl.clone(new)
    issues, rolled = [], []
    for c in d.changes:
        name = f"{c.id} « {c.title[:60]} »" if c.title else c.id
        if c.status == "removed" and not delete_ok:
            _restore(out, base, c.id)
            rolled.append(c.id)
            issues.append(f"Section {name} was deleted although the request does not ask to delete anything: it was "
                          f"put back. Never delete a section to change another; write only the operations asked.")
            continue
        if c.status != "changed" or c.before < MIN_WORDS:
            continue
        shrunk = not shorten and not delete_ok and c.after < SHRINK * c.before
        lost = pure_add and (c.before - c.minus) < KEEP * c.before and c.id != target
        if shrunk or lost:
            _restore(out, base, c.id)
            rolled.append(c.id)
            why = (f"lost {c.before - c.after} of its {c.before} words although the request does not ask to shorten"
                   if shrunk else f"kept only {c.before - c.minus} of its {c.before} words on a request that only adds")
            issues.append(f"Section {name} {why}: it was restored as it was. To add a sentence or a paragraph to it, "
                          f"write « @append {c.id} » followed by the new text only; to change it, write "
                          f"« @replace {c.id} » followed by the WHOLE section, every sentence kept and the change "
                          f"made.")
    repaired: list[str] = []
    for c in d.changes:
        if c.status in ("changed", "added") and c.id not in rolled:
            repaired += _tidy(out, base, c.id)
    # « ajoute que le budget évoluera… » adds ONE fact to the section it belongs to; new sections for it are taken
    # back when such a section exists and no section was asked (live 10/12/2026: « Échéances » and « Moyens » added
    # next to « Budget et calendrier »)
    added = [c for c in d.changes if c.status == "added"]
    if added and _ONE_FACT.search(w) and not _SECTION_ASK.search(w):
        home = next((bid for bid in relevant(base, w) if any(b.get("id") == bid for b in out["blocks"])), None)
        if home:
            title = next((b.get("title") or "" for b in base["blocks"] if b.get("id") == home), "")
            out["blocks"] = [b for b in out["blocks"] if b.get("id") not in {c.id for c in added}]
            rolled += [c.id for c in added]
            names = ", ".join(f"« {c.title[:40]} »" for c in added)
            issues.append(f"The request adds one fact, and it belongs in section {home} « {title[:60]} »; the new "
                          f"section(s) {names} were taken back. Write « @append {home} » followed by the sentence "
                          f"only; never create a section for a fact.")
    # a whole-document restyle (« passe tout le document dans un ton plus formel ») asks no new section: sections it
    # added are sub-parts written as sections, put back under the section before them, nothing lost (live
    # 10/12/2026, Bird 35B Fast, s1-t3: the sub-headings of four sections came out as 16 new sections, 21 in all)
    added = [c for c in d.changes if c.status == "added" and c.id not in rolled]
    if added and not _ADD.search(w) and not _SECTION_ASK.search(w):
        repaired += dedupe_headings(out)  # a section written twice goes first: one copy is put back, not two
        demoted = _demote(out, {c.id for c in added})
        if demoted:  # repaired in place, nothing lost: no second generation for it
            repaired.append(f"{demoted} section(s) nobody asked for put back as sub-parts")
    twice = dedupe_headings(out)
    repaired += twice
    if rolled or repaired:
        d = diff(base, out)
    return Guarded(out, d, issues, rolled, repaired)


def _demote(doc: dict, ids: set[str]) -> int:
    """The blocks ``ids`` made sub-parts of the block before each (a level-3 heading, then their parts). Returns how
    many were moved; a first block has nothing before it and stays."""
    out: list[dict] = []
    moved = 0
    for b in doc.get("blocks") or []:
        head = [{"t": "heading", "text": str(b.get("title") or ""), "level": 3}] if b.get("title") else []
        room = out and len(out[-1].get("parts") or []) + len(head) + len(b.get("parts") or []) <= dsl.MAX_PARTS
        if b.get("id") in ids and room:  # never past what a section may hold (dsl.validate refuses it)
            out[-1]["parts"] = list(out[-1].get("parts") or []) + head + list(b.get("parts") or [])
            moved += 1
            continue
        out.append(b)
    doc["blocks"] = out
    return moved


def _title_key(text: object) -> str:
    """A heading compared with another: numbering, accents, case and punctuation left out."""
    return patch._fold(re.sub(r"^\s*(?:\d+(?:\.\d+)*[.)]?|[IVX]+[.)])\s+", "", str(text or "")))


def _words_of(parts: list[dict]) -> set[str]:
    return set(re.findall(r"[a-z0-9]{3,}", patch._fold(" ".join(dsl.block_dsl({"title": "", "parts": parts}, ids=False)
                                                                 .splitlines()))))  # fmt: skip


def dedupe_headings(doc: dict, new: bool = False) -> list[str]:
    """The same heading written twice in a document, removed where it repeats (measured live on Bird 35B Fast,
    10/12/2026: 4 to 6 duplicate headings over 14 turns). Two cases, both structural, never the words of a request:
    a section whose first sub-heading is its own title again (« 6. Sources » then « Sources »), and a sub-part of one
    section copied as a section of its own (« Conséquences pour le lecteur » under « Perspectives » and again as
    section 5, the same text): the section stays, the copy inside the other one goes. A sub-heading that only shares
    the name of a section (different text) is kept, except in a ``new`` document, where it only loses its heading.
    Returns the repairs made."""
    if not isinstance(doc, dict) or doc.get("kind") != "doc":
        return []
    blocks = [b for b in doc.get("blocks") or [] if isinstance(b, dict)]
    out: list[str] = []
    for b in blocks:
        parts = b.get("parts") or []
        own = _title_key(b.get("title"))
        if own and parts and parts[0].get("t") == "heading" and _title_key(parts[0].get("text")) == own:
            b["parts"] = parts[1:]
            out.append(f"{b.get('id')}: its own title repeated as its first sub-heading, removed")
    # a section written twice (the same title, the same text): the first one stays
    kept: list[dict] = []
    for b in blocks:
        twin = next((x for x in kept if _title_key(x.get("title")) and _title_key(x.get("title")) ==
                     _title_key(b.get("title"))), None)  # fmt: skip
        mine = _words_of(b.get("parts") or [])
        if twin is not None and len(mine & _words_of(twin.get("parts") or [])) >= 0.8 * max(1, len(mine)):
            out.append(f"{b.get('id')}: a second copy of section {twin.get('id')}, removed")
            continue
        kept.append(b)
    if len(kept) < len(blocks):
        doc["blocks"] = blocks = kept
    by_title = {_title_key(b.get("title")): b for b in blocks if _title_key(b.get("title"))}
    for b in blocks:
        parts = b.get("parts") or []
        k = 0
        while k < len(parts):
            p = parts[k]
            other = by_title.get(_title_key(p.get("text"))) if p.get("t") == "heading" else None
            if other is None or other is b:
                k += 1
                continue
            end = next((j for j in range(k + 1, len(parts)) if parts[j].get("t") == "heading"
                        and int(parts[j].get("level") or 3) <= int(p.get("level") or 3)), len(parts))  # fmt: skip
            mine, theirs = _words_of(parts[k + 1:end]), _words_of(other.get("parts") or [])
            if mine and theirs and len(mine & theirs) >= 0.8 * len(mine) and (k > 0 or end < len(parts)):
                del parts[k:end]
                out.append(f"{b.get('id')}: sub-part « {str(p.get('text'))[:40]} » copied as section {other.get('id')},"
                           " removed here")  # fmt: skip
                continue
            if new:
                # a new document whose section holds a sub-heading named like another section (« Conclusion » inside
                # the introduction, « Enjeux économiques » inside « Perspectives »): its text stays where it was
                # written, the heading that read as a second section goes (live 10/12/2026, s1-t1: four such titles,
                # and the next edit read them as sections and wrote the document twice over)
                del parts[k]
                out.append(f"{b.get('id')}: sub-heading « {str(p.get('text'))[:40]} » named like section "
                           f"{other.get('id')}, removed (its text kept)")  # fmt: skip
                continue
            k += 1
        b["parts"] = parts
    # a sub-part written twice (the same sub-heading, the same text), in one section or two: the first one stays
    seen: list[tuple[str, set[str]]] = []
    for b in blocks:
        parts = b.get("parts") or []
        k = 0
        while k < len(parts):
            p = parts[k]
            if p.get("t") != "heading":
                k += 1
                continue
            end = next((j for j in range(k + 1, len(parts)) if parts[j].get("t") == "heading"), len(parts))
            key, mine = _title_key(p.get("text")), _words_of(parts[k + 1:end])
            if mine and any(key == sk and len(mine & sw) >= 0.8 * len(mine) for sk, sw in seen) and \
                    (k > 0 or end < len(parts)):  # fmt: skip
                del parts[k:end]
                out.append(f"{b.get('id')}: sub-part « {str(p.get('text'))[:40]} » written twice, removed")
                continue
            seen.append((key, mine))
            k = end
        b["parts"] = parts
    return out


_PLACEHOLDER_LABEL = re.compile(r"^\s*(?:point|élément|element|item|puce|bullet|ligne|line|entrée|entry)\s*\d*\s*[:：-]\s*",
                                re.I)  # fmt: skip


def _tidy(out: dict, base: dict, bid: str) -> list[str]:
    """Repairs of a section the edit wrote, in place: a placeholder label on every bullet (« point : suivre les
    dépenses… », live 10/12/2026) taken away; a table cell rewritten to the value of another column of its row
    (« Statut » = « 120 000 euros » like « Montant prévu ») given back its value. Returns the notes for the model."""
    notes = []
    blk = next((b for b in out["blocks"] if b.get("id") == bid), None)
    old = next((b for b in base["blocks"] if b.get("id") == bid), None)
    if blk is None:
        return notes
    old_items = {str(x) for p in (old or {}).get("parts") or [] if p.get("t") == "list" for x in p.get("items") or []}
    for p in blk.get("parts") or []:
        items = p.get("items") if p.get("t") == "list" else None
        if items and len(items) >= 2 and all(_PLACEHOLDER_LABEL.match(str(x)) for x in items) and \
                not any(x in old_items for x in items):  # fmt: skip
            p["items"] = [_PLACEHOLDER_LABEL.sub("", str(x), count=1) for x in items]
            notes.append(f"Section {bid}: the bullets began with a placeholder label (« {str(items[0])[:20]}… »): it "
                         f"was taken away. Write each bullet as its text only.")
    old_tables = [p for p in (old or {}).get("parts") or [] if p.get("t") == "table"]
    new_tables = [p for p in blk.get("parts") or [] if p.get("t") == "table"]
    for ot, nt in zip(old_tables, new_tables, strict=False):  # a table added or removed: the pairs before it
        by_label = {str(r[0]): r for r in (ot.get("rows") or [])[1:] if r}
        for r in (nt.get("rows") or [])[1:]:
            was = by_label.get(str(r[0])) if r else None
            if not was or len(was) != len(r):
                continue
            for j in range(1, len(r)):
                v = str(r[j]).strip()
                if not v or v == str(was[j]).strip():
                    continue
                twin = [k for k in range(1, len(r)) if k != j and str(r[k]).strip() == v]
                # the copy is the cell outside the column of figures (the value's own column is kept)
                own = _value_column([(nt.get("rows") or [[]])[0], *[x for x in (ot.get("rows") or [])[1:]]], 0, v)
                if own is None or own == j or own not in twin:
                    continue
                if twin and all(str(was[k]).strip() != str(was[j]).strip() for k in twin):
                    head = (nt.get("rows") or [[]])[0]
                    col = str(head[j]) if j < len(head) else str(j)
                    other = str(head[twin[0]]) if twin[0] < len(head) else str(twin[0])
                    r[j] = was[j]
                    notes.append(f"Section {bid}: the cell « {r[0]} » / « {col} » was given the value of « {other} » "
                                 f"(« {v} »); it was put back. To change one cell, write « @cell {bid} {r[0]} | "
                                 f"<column> = value ».")
    return notes


_ONE_FACT = re.compile(r"\b(?:ajoute[rz]?|rajoute[rz]?|pr[ée]cise[rz]?|indique[rz]?|mentionne[rz]?|signale[rz]?|"
                       r"add|mention|state)(?:-y)?\s+(?:aussi\s+|also\s+|bien\s+)?(?:qu['’]|que\b|that\b)", re.I)  # fmt: skip
_SECTION_ASK = re.compile(r"\b(?:section|partie|chapitre|paragraphe|annexe|part|chapter|paragraph|appendix)s?\b", re.I)


# ------------------------------------------------------------------ inspect: what the model is shown

_FOCUS_LIMIT = 6000


def relevant(doc: dict, words: str, k: int = 2) -> list[str]:
    """The ids of the blocks a request is about: named ones (« la section 2 », « l'introduction »), else the blocks
    sharing the most content words with the request (« le budget évoluera… » → the « Budget » section)."""
    ids = list(dict.fromkeys(patch.refs(words or "", doc)))
    named = patch.named_target(words or "", doc)
    if named and named not in ids:
        ids.insert(0, named)
    if ids:
        return ids[:k]
    asked = {w for w in (x.lower() for x in _WORD.findall(words or "")) if len(w) >= 4}
    scored = []
    for b in doc.get("blocks") or []:
        bw = set(block_words(b))
        title = {w.lower() for w in _WORD.findall(b.get("title") or "")}
        score = len(asked & bw) + 2 * len(asked & title)
        if score:
            scored.append((score, b["id"]))
    scored.sort(key=lambda x: -x[0])
    return [bid for _, bid in scored[:k]]


def outline_for(doc: dict, words: str = "", limit: int = _FOCUS_LIMIT) -> str:
    """The open document as the model sees it on an edit: the whole text with ids when it fits; else one line per
    block (ids, titles, what each holds) and the FULL text of the blocks the request is about, so a ``@replace`` is
    never written from a one-line summary (owner report: « ajoute que le budget évoluera… » shortened section 1)."""
    full = dsl.to_dsl(doc, ids=True)
    if len(full) <= limit:
        return full
    lines = [f"title: {doc.get('title', '')}"] + [dsl.summary_line(b) for b in doc.get("blocks") or []]
    focus = relevant(doc, words)
    shown = []
    for bid in focus:
        b = next((x for x in doc.get("blocks") or [] if x.get("id") == bid), None)
        if b is not None:
            shown.append(dsl.block_dsl(b, ids=True))
    if shown:
        lines += ["", "Full text of the blocks this request is about (any other block: « @read <tag> » to see it):",
                  *shown]  # fmt: skip
    else:
        lines += ["", "To see a block's full text before changing it, answer only « @read <tag> »."]
    return "\n".join(lines)


def read_text(doc: dict, ids: list[str]) -> str:
    """The full text of the blocks the model asked to read (``@read``), for its next generation."""
    out = []
    for bid in ids[:4]:
        b = next((x for x in doc.get("blocks") or [] if x.get("id") == bid), None)
        out.append(dsl.block_dsl(b, ids=True) if b is not None else f"[{bid}] does not exist.")
    return "\n".join(out)


# ------------------------------------------------------------------ named operations (JSON) → internal operations


def _parts_of(content: str, doc: dict, repairs: list[str]) -> list[dict]:
    text = str(content or "").strip()
    if not text:
        return []
    parsed = dsl.parse("# _\n" + text if not text.lstrip().startswith("#") else text, "doc", doc.get("lang") or "fr",
                       repairs)  # fmt: skip
    parts = []
    for i, b in enumerate(parsed["blocks"]):
        if i and b.get("title"):
            parts.append({"t": "heading", "level": 2, "text": b["title"]})
        parts += list(b.get("parts") or [])
    return parts[: dsl.MAX_PARTS]


def _block_of(content: str, doc: dict, repairs: list[str], title: str = "") -> dict | None:
    text = str(content or "").strip()
    if title and not text.startswith("#"):
        text = f"# {title}\n{text}"
    blocks = dsl.parse(text, "doc", doc.get("lang") or "fr", repairs)["blocks"] if text else []
    if not blocks:
        return None
    b = blocks[0]
    for extra in blocks[1:]:
        if extra.get("title"):
            b["parts"].append({"t": "heading", "level": 2, "text": extra["title"]})
        b["parts"] += extra.get("parts") or []
    b["parts"] = b["parts"][: dsl.MAX_PARTS]
    b.pop("id", None)
    return b


def figure_part(source: str, sources: dict | None) -> dict | None:
    """The part an ``insert_figure`` names, from what the conversation holds: ``chart`` (the last chart a tool
    drew), ``table`` (the last table written), or a picture's file name (the user's upload or a run's figure)."""
    from . import inserts

    s = str(source or "").strip()
    sources = sources or {}
    if s.lower() in ("chart", "graphique", "courbe") and sources.get("charts"):
        return dict(sources["charts"][-1])
    if s.lower() in ("table", "tableau") and sources.get("table"):
        try:
            return dsl._part_ok({"t": "table", "rows": sources["table"]["rows"]})
        except (dsl.Invalid, KeyError, TypeError):
            return None
    if s.lower() in ("picture", "image", "photo") and sources.get("pictures"):
        return inserts.picture_part(sources["pictures"])
    if re.search(r"\.(?:png|jpe?g|webp|gif)$", s, re.I) and sources.get("pictures"):
        return inserts.picture_part(sources["pictures"], s)
    return None


def _available(sources: dict | None) -> str:
    sources = sources or {}
    bits = []
    if sources.get("charts"):
        bits.append("chart")
    if sources.get("table"):
        bits.append("table")
    bits += [p.get("name") for p in sources.get("pictures") or [] if p.get("name")][:4]
    return ", ".join(bits) or "nothing"


def from_json(obj, doc: dict, sources: dict | None = None) -> tuple[list[dict], list[str], list[str]]:
    """(internal operations for ``patch.apply_all``, ids to read first, errors for the model) from the named
    operations. An operation that cannot be done is reported with what to write instead, never guessed."""
    ops: list[dict] = []
    reads: list[str] = []
    errors: list[str] = []
    repairs: list[str] = []
    items = obj.get("ops") if isinstance(obj, dict) else obj
    if not isinstance(items, list):
        return [], [], ["The operations must be a JSON object {\"ops\": [...]}."]
    known = {b.get("id") for b in doc.get("blocks") or []}

    def need(bid, what: str) -> str | None:
        if isinstance(bid, str) and bid in known:
            return bid
        errors.append(f"{what}: no block {bid!r}; the blocks are {', '.join(sorted(known, key=_num))[:200]}.")
        return None

    for it in items[:12]:
        if not isinstance(it, dict):
            continue
        op = str(it.get("op") or "")
        bid = it.get("id") or it.get("section") or it.get("block")
        if op == "read_block":
            if need(bid, "read_block"):
                reads.append(bid)
        elif op == "insert_after":
            after = it.get("after") or bid or "end"
            if after not in ("start", "end") and not need(after, "insert_after"):
                continue
            b = _block_of(it.get("content") or it.get("text") or "", doc, repairs, str(it.get("title") or ""))
            if b is None:
                errors.append("insert_after: no content; write the new section as « # Title » then its text.")
                continue
            ops.append({"op": "insert", "after": after, "block": b})
        elif op == "replace_block":
            if not need(bid, "replace_block"):
                continue
            b = _block_of(it.get("content") or it.get("text") or "", doc, repairs, str(it.get("title") or ""))
            if b is None:
                errors.append(f"replace_block {bid}: no content; write the WHOLE section with the change made.")
                continue
            ops.append({"op": "replace", "id": bid, "block": b})
        elif op == "append_to_section":
            if not need(bid, "append_to_section"):
                continue
            parts = _parts_of(it.get("content") or it.get("text") or "", doc, repairs)
            if not parts:
                errors.append(f"append_to_section {bid}: no content; write only the text to add.")
                continue
            ops.append({"op": "append", "id": bid, "parts": parts})
        elif op == "delete_block":
            if need(bid, "delete_block"):
                ops.append({"op": "delete", "id": bid})
        elif op == "move_block":
            after = it.get("after") or "end"
            if need(bid, "move_block") and (after in ("start", "end") or need(after, "move_block")):
                ops.append({"op": "move", "id": bid, "after": after})
        elif op == "update_table_cell":
            if not need(bid, "update_table_cell"):
                continue
            try:
                row, col = int(it.get("row")), int(it.get("col"))
            except (TypeError, ValueError):
                if isinstance(it.get("row"), str) and it["row"].strip():  # the row by its label
                    col_txt = f" | {it['col']}" if isinstance(it.get("col"), str) and it["col"].strip() else ""
                    got = cell_by_label(doc, bid, f"{it['row']}{col_txt} = {it.get('value') or ''}")
                    if isinstance(got, dict):
                        ops.append(got)
                    else:
                        errors.append(got)
                    continue
                errors.append(f"update_table_cell {bid}: give row as the row's label (or its number, 0 = header).")
                continue
            ops.append({"op": "cell", "id": bid, "row": row, "col": col, "value": str(it.get("value") or ""),
                        "table": int(it.get("table") or 0) if str(it.get("table") or "0").isdigit() else 0})
        elif op == "insert_figure":
            part = figure_part(it.get("source") or "", sources)
            if part is None:
                errors.append(f"insert_figure: the conversation holds no figure {it.get('source')!r} (available: "
                              f"{_available(sources)}). Never draw figures from memory: ask the user which one, or "
                              f"for the data.")
                continue
            into = it.get("id") if it.get("id") in known and not it.get("after") else None
            if into:
                ops.append({"op": "append", "id": into, "parts": [part]})
            else:
                after = it.get("after") or "end"
                if after not in ("start", "end") and not need(after, "insert_figure"):
                    continue
                title = str(it.get("title") or part.get("title") or part.get("alt") or "Figure")[:80]
                ops.append({"op": "insert", "after": after, "block": {"title": title, "parts": [part], "notes": ""}})
        else:
            errors.append(f"unknown operation {op!r}; use one of {', '.join(OPERATIONS)}.")
    return ops, reads, errors


def _num(bid: str) -> int:
    return int(bid[1:]) if isinstance(bid, str) and bid[1:].isdigit() else 0


_JSON = re.compile(r"\{[\s\S]*\"ops\"[\s\S]*\}")


def json_ops_in(text: str):
    """The ``{"ops": [...]}`` object the model wrote (fenced or not), or None."""
    m = _JSON.search(text or "")
    if not m:
        return None
    raw = m.group(0)
    for end in range(len(raw), 0, -1):  # the longest prefix that parses (prose may follow the object)
        if raw[end - 1] != "}":
            continue
        try:
            obj = json.loads(raw[:end])
        except ValueError:
            continue
        if isinstance(obj, dict) and isinstance(obj.get("ops"), list):
            return obj
    return None


# ------------------------------------------------------------------ table cells by label

_CELL_LABEL = re.compile(r"^\s*b\d{1,4}\s+(?P<row>[^=|]+?)\s*(?:\|\s*(?P<col>[^=]+?)\s*)?[:=]\s*(?P<v>.+)$")


_AMOUNT_HEAD = re.compile(r"montant|co[uû]t|budget|prix|total|valeur|nombre|quantit|effectif|€|euros?|amount|cost|"
                          r"price|value|number|count|%", re.I)  # fmt: skip
_NUMERIC = re.compile(r"^[-+−]?[\d\s  .,]+(?:\s?(?:%|€|k€|M€|\$|euros?|kWh\S*))?$", re.I)


def _value_column(rows: list[list], row: int, value: str) -> int | None:
    """The one column of a wider table a value written by row label belongs to: a figure goes to the one column of
    figures (its header or its cells say so); anything else is never guessed (live 10/12/2026: « 120 000 euros »
    written into « Statut », the last column, next to « Montant prévu »)."""
    if not _NUMERIC.match(str(value).strip()):
        return None
    width = len(rows[0])

    def numeric_col(j: int) -> bool:
        cells = [str(r[j]) for r in rows[1:] if j < len(r) and str(r[j]).strip()]
        return bool(_AMOUNT_HEAD.search(str(rows[0][j]))) or (bool(cells) and all(_NUMERIC.match(c) for c in cells))

    cols = [j for j in range(1, width) if numeric_col(j)]
    return cols[0] if len(cols) == 1 else None


def cell_by_label(doc: dict, bid: str, rest: str) -> dict | str:
    """« b4 Toiture = 15 000 » → the ``cell`` operation on the row whose first cell is « Toiture » (the column named
    after « | », else the last one); a string saying what failed and what to write when it cannot be found — a row
    number alone is never guessed (live 10/12/2026: the 4B wrote « @cell b4 2 = 15 000 » for the third row)."""
    m = _CELL_LABEL.match(rest if rest.strip().startswith(bid) else f"{bid} {rest}")
    b = next((x for x in doc.get("blocks") or [] if x.get("id") == bid), None)
    table = next((p for p in (b or {}).get("parts") or [] if p.get("t") == "table"), None)
    if b is None or table is None:
        return f"cell: block {bid} holds no table"
    rows = table.get("rows") or []
    labels = [str(r[0]) for r in rows[1:] if r]
    if not m:
        return f"cell line not understood: write « @cell {bid} <row label> = value », the rows being {', '.join(labels)[:200]}"
    want = patch._fold(m.group("row"))
    hit = [i for i, r in enumerate(rows) if i and r and patch._fold(str(r[0])) == want]
    if not hit:
        hit = [i for i, r in enumerate(rows) if i and r and want and want in patch._fold(str(r[0]))]
    if len(hit) != 1:
        return (f"cell: no single row « {m.group('row')} » in the table of {bid}; write its label as shown: "
                f"{', '.join(labels)[:200]}")
    col = len(rows[0]) - 1
    if not m.group("col") and len(rows[0]) > 2:
        col = _value_column(rows, hit[0], m.group("v"))
        if col is None:
            return (f"cell: the table of {bid} has {len(rows[0])} columns; name the one to change: « @cell {bid} "
                    f"{m.group('row').strip()} | <column> = {m.group('v').strip()} », the columns being "
                    f"{', '.join(map(str, rows[0][1:]))}")  # fmt: skip
    if m.group("col"):
        cw = patch._fold(m.group("col"))
        cols = [j for j, c in enumerate(rows[0]) if cw and cw in patch._fold(str(c))]
        if len(cols) != 1:
            return f"cell: no column « {m.group('col')} »; the columns are {', '.join(map(str, rows[0]))}"
        col = cols[0]
    return {"op": "cell", "id": bid, "row": hit[0], "col": col, "value": m.group("v").strip()}


# ------------------------------------------------------------------ sections named by their title (no model call)

_DEL_VERB = re.compile(r"^\W*(?:(?:ok|oui|et|alors|stp|svp|please|and)[\s,!.]+){0,2}(?:peux-tu\s+|can you\s+)?"
                       r"(?:supprime[rz]?|enl[eè]ve[rz]?|retire[rz]?|efface[rz]?|delete|remove)\s+(?P<rest>.+)$",
                       re.I)  # fmt: skip
_MOVE_VERB = re.compile(r"^\W*(?:(?:ok|oui|et|alors|stp|svp|please|and)[\s,!.]+){0,2}(?:peux-tu\s+|can you\s+)?"
                        r"(?:d[ée]place[rz]?|mets?|place[rz]?|remonte[rz]?|descends?|move|put)\s+(?P<a>.+?)\s+"
                        r"(?P<how>avant|apr[èe]s|before|after|juste avant|juste apr[èe]s|right before|right after)\s+"
                        r"(?P<b>.+)$", re.I)  # fmt: skip
_SECTION_WORDS = re.compile(r"^\s*(?:(?:la|le|les|l['’]|the|cette|this)\s*)?(?:(?:section|partie|part|chapitre|"
                            r"paragraphe)\s+(?:(?:sur|de|du|des|d['’]|about|on|of)\s+)?(?:(?:la|le|les|l['’]|the)\s*)?)?"
                            r"(?P<t>.+?)\s*[.!]?\s*$", re.I)  # fmt: skip


def section_named(text: str, doc: dict) -> str | None:
    """The id of the ONE section whose title these words are (« la section objectifs », « le calendrier »)."""
    m = _SECTION_WORDS.match(text or "")
    want = patch._fold(m.group("t")) if m else ""
    if len(want) < 3:
        return None
    hits = [b["id"] for b in doc.get("blocks") or [] if patch._fold(b.get("title") or "") == want]
    if not hits:
        hits = [b["id"] for b in doc.get("blocks") or [] if want in patch._fold(b.get("title") or "")
                and len(want) >= 0.5 * len(patch._fold(b.get("title") or ""))]  # fmt: skip
    return hits[0] if len(hits) == 1 else None


def title_ops(words: str, doc: dict) -> tuple[list[dict], str] | None:
    """« supprime la section objectifs », « déplace la section budget avant le calendrier »: a delete or a move of
    sections named by their titles, done by the harness (the model would rewrite the section it was shown — live
    09/12/2026). None when the words name no section exactly, or say more."""
    if (doc or {}).get("kind") != "doc" or not words or len(words) > 160 or "?" in words:
        return None
    m = _MOVE_VERB.match(words)
    if m:
        a, b = section_named(m.group("a"), doc), section_named(m.group("b"), doc)
        if not a or not b or a == b:
            return None
        if m.group("how").lower().split()[-1] in ("avant", "before"):
            j = patch._index(doc, b)
            after = doc["blocks"][j - 1]["id"] if j > 0 else "start"
            if after == a:
                after = doc["blocks"][j - 2]["id"] if j > 1 else "start"
        else:
            after = b
        return [{"op": "move", "id": a, "after": after}], "move"
    m = _DEL_VERB.match(words)
    if m:
        bid = section_named(m.group("rest"), doc)
        if bid and len(doc.get("blocks") or []) > 1:
            return [{"op": "delete", "id": bid}], "delete"
    return None


# ------------------------------------------------------------------ backward compatibility: today's make_document


def ops_from_tool_doc(old: dict, new: dict, words: str = "") -> list[dict]:
    """A ``make_document`` call (today's trained format, converted by ``convert.from_tool``) as operations on the
    open document: a section found by title is replaced only if it changed, a new section is inserted after the
    section before it, a section the call left out is kept unless the words ask to delete it."""
    fold = lambda x: re.sub(r"\W+", " ", str(x or "")).strip().casefold()  # noqa: E731
    by_title = {}
    for b in old.get("blocks") or []:
        by_title.setdefault(fold(b.get("title")), b)
    ops: list[dict] = []
    anchor = None
    seen = set()
    for nb in new.get("blocks") or []:
        prev = by_title.get(fold(nb.get("title"))) if fold(nb.get("title")) else None
        if prev is not None and prev["id"] not in seen:
            seen.add(prev["id"])
            mine = {"title": prev.get("title") or "", "parts": nb.get("parts") or [], "notes": nb.get("notes") or ""}
            if dsl.block_dsl({**prev, "id": ""}, ids=False) != dsl.block_dsl({**mine, "id": ""}, ids=False):
                ops.append({"op": "replace", "id": prev["id"], "block": mine})
            anchor = prev["id"]
            continue
        block = {k: v for k, v in nb.items() if k != "id"}
        if anchor is None:
            after = "start" if _first_is_new(old, new) else patch._default_after(old, words)
        else:
            after = anchor
        ops.append({"op": "insert", "after": after, "block": block})
        anchor = "__last__"
    if patch._DELETE.search(words or ""):
        for b in old.get("blocks") or []:
            if b["id"] not in seen and len(seen) >= max(1, len(old.get("blocks") or []) // 2):
                ops.append({"op": "delete", "id": b["id"]})
    return ops


def _first_is_new(old: dict, new: dict) -> bool:
    """The call's first section is new and the call holds the open document's sections after it (a new
    introduction): it goes first, not at the end."""
    fold = lambda x: re.sub(r"\W+", " ", str(x or "")).strip().casefold()  # noqa: E731
    had = {fold(b.get("title")) for b in old.get("blocks") or []}
    blocks = new.get("blocks") or []
    return len(blocks) > 1 and fold(blocks[0].get("title")) not in had and any(fold(b.get("title")) in had
                                                                                for b in blocks[1:])
