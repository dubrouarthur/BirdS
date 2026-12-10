"""« Voir Bird agir » for documents: the steps the page replays for a new version (canvas.js, bird-cursor.js).

Kept out of docops.py so the 4B canvas path stays byte-identical (scripts/canvas_4b_fingerprint.py hashes the module
constants of docops): nothing here reaches a model; it is built from the harness's diff of the two versions.
"""

from __future__ import annotations

from birds.canvas import docops, dsl

MAX_STEPS = 12
STEP_LABELS = {
    "added": ("ajoute la section « {name} »", "adds the section '{name}'"),
    "changed": ("modifie « {name} » (+{plus} −{minus} mots)", "edits '{name}' (+{plus} −{minus} words)"),
    "removed": ("supprime la section « {name} »", "removes the section '{name}'"),
    "moved": ("déplace « {name} »", "moves '{name}'"),
}


def _first_new_words(old: dict | None, new: dict, most: int = 4) -> str:
    """The first words the new block gained over the old one, as the reader sees them (« 12 % en 2026 »): the page
    puts its selection there. Empty when the block only lost words or was moved."""
    import difflib

    a = docops._WORD.findall(dsl.block_dsl(old, ids=False)) if old else []
    z = docops._WORD.findall(dsl.block_dsl(new, ids=False))
    if not old:
        return " ".join(z[:most])
    sm = difflib.SequenceMatcher(a=[w.lower() for w in a], b=[w.lower() for w in z], autojunk=False)
    for tag, _i0, _i1, j0, j1 in sm.get_opcodes():
        if tag in ("replace", "insert") and j1 > j0:
            return " ".join(z[j0 : min(j1, j0 + most)])
    return ""


def steps(base: dict | None, doc: dict | None, lang: str = "fr") -> list[dict]:
    """The steps the page replays for a new version of a document (canvas.js, bird-cursor.js): one per section the
    harness found changed (``diff``), its block id, the first words it gained (where the « Bird » selection goes) and a
    template label in French or English. Built from the diff of the two versions, never from the model's text."""
    en = lang == "en"
    old = {b.get("id"): b for b in (base or {}).get("blocks") or []}
    cur = {b.get("id"): b for b in (doc or {}).get("blocks") or []}
    changes = docops.diff(base, doc).changes[:MAX_STEPS]
    out = []
    for i, c in enumerate(changes):
        name = (c.title or c.id or "")[:60]
        tpl = STEP_LABELS.get(c.status, STEP_LABELS["changed"])[1 if en else 0]
        # a new section is selected whole; a changed one where its first new words are
        find = _first_new_words(old.get(c.id), cur[c.id]) if c.status == "changed" and c.id in cur else ""
        out.append({"n": i + 1, "of": len(changes), "id": c.id, "status": c.status, "find": find[:80],
                    "label": tpl.format(name=name, plus=c.plus, minus=c.minus)})  # fmt: skip
    return out
