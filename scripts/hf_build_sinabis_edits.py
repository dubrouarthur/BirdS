"""Office edit tasks on real files (Sinabis .docx / .xlsx / .pptx, CC BY 4.0) -> file-based tasks + SFT records.

Each task is a standard office operation on a real file, in a NEUTRAL format independent of Bird's tool syntax:

    {"id", "kind": "docx|xlsx|pptx", "lang", "file": {"corpus", "path", "sha256"},
     "instruction": "...",                       # what the person asks, in their words (templates, values from the file)
     "ops": [{"op": "update_table_cell", "block": "b14", "row": 2, "col": 1, "text": "..."}, ...],
     "expect": [...],                            # assertions on the file after (file-based evaluation)
     "view": "...",                              # the addressable view the model is given (inspect output)
     "split": "train|eval"}                      # by source file: a file is in one split only

Addressing (the standard ones, one per editor):

- docx: blocks ``b0…`` in reading order (heading level n, paragraph, list item, caption, table); table cells by
  (row, col) from 0 with the header row 0; ops ``replace_block``, ``update_table_cell``, ``insert_table_row``,
  ``sort_table``, ``delete_block``, ``replace_all`` (find and replace over the body, one neutral op);
- xlsx: A1 ranges with the sheet (``'Journal'!C8``), regions as Bird's workbook map reads them; ops ``set_cell``,
  ``set_formula`` (+ fill), ``number_format``, ``freeze``, ``sort_range``, ``add_column``;
- pptx: elements ``s<slide>/<shape id>`` and the notes ``s<slide>/notes``; ops ``replace_text`` (within an
  element), and the same ops over every element for a replace-all.

Everything is deterministic: the instruction is a template, every value comes from the file itself (or another
file of the same blueprint for a new table row); no model writes anything here. Each task is applied to the REAL
file (python-docx / python-pptx; Bird's own workbook engine for xlsx, which validates the patch exactly as the
product does) and re-read: a task whose file after does not match the expected state is dropped.

The thin adapter (``to_sft``) maps a task to Bird's syntax:

- xlsx -> the workbook planner's exact turn (``birds.harness.workbook.planner.messages`` on the file's own map) and
  its JSON answer ``{"intent": "edit", "patch": {"title", "ops"}}``: Bird's current, shipped syntax;
- docx / pptx -> one call to ``edit_document`` / ``edit_deck`` with the neutral ops (``DOC_TOOL``/``DECK_TOOL``):
  the editors' final tool names are not fixed yet; only this adapter changes when they are.

The ``eval`` split (15 % of the source files, by hash) is written as tasks only (file in, instruction, expected
file state out), never as SFT records.

Untrusted input: files are parsed (python-docx / openpyxl / python-pptx), never executed; macro-enabled files are
skipped. Run it with ``python -I`` from outside the download directory.

    .venv/bin/python scripts/hf_build_sinabis_edits.py --docx <dir> --xlsx <dir> --pptx <dir> --out <dir> \
        --bench-stats bench_stats.json --bench bench.jsonl --tokenizer tokenizer.json
"""

from __future__ import annotations

import argparse
import collections
import copy
import hashlib
import json
import random
import re
import shutil
import sys
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import hf_convert_common as C  # noqa: E402

warnings.filterwarnings("ignore", module="openpyxl")

PROV = C.Provenance(
    source="sinabis_edits",
    repo="sinabis-group/sinabis-100k-synthetic-{docx,xlsx,pptx}",
    revision="Sinabis_100k_<kind>.zip (main), lang == fr in the manifest",
    license="cc-by-4.0",
    generator="files: Gemma 4 26B-A4B (Apache-2.0, per the Sinabis cards); edit tasks: deterministic templates "
    "(scripts/hf_build_sinabis_edits.py), no model",
    attribution="Sinabis synthetic office corpora (CC BY 4.0), sinabis-group on Hugging Face.",
    notes="file-based tasks; 15 % of files held out as evaluation (tasks only)",
)
EVAL_SHARE = 15  # percent of source files

DOC_TOOL = {"type": "function", "function": {
    "name": "edit_document",
    "description": "Modifie le document ouvert par opérations ciblées sur ses blocs (ids b0, b1…).",
    "parameters": {"type": "object", "properties": {"ops": {"type": "array", "items": {"type": "object", "properties": {
        "op": {"type": "string", "enum": ["replace_block", "update_table_cell", "insert_table_row", "sort_table",
                                          "delete_block", "replace_all", "insert_after", "append_to_section"]},
        "block": {"type": "string"}, "text": {"type": "string"}, "find": {"type": "string"}, "replace": {"type": "string"}, "row": {"type": "integer"},
        "col": {"type": "integer"}, "after_row": {"type": "integer"}, "cells": {"type": "array", "items": {"type": "string"}},
        "desc": {"type": "boolean"}}, "required": ["op"]}}}, "required": ["ops"]}}}  # fmt: skip
DECK_TOOL = {"type": "function", "function": {
    "name": "edit_deck",
    "description": "Modifie la présentation ouverte par opérations ciblées sur ses éléments (s<diapo>/<id>, s<diapo>/notes).",
    "parameters": {"type": "object", "properties": {"ops": {"type": "array", "items": {"type": "object", "properties": {
        "op": {"type": "string", "enum": ["replace_text", "replace_all", "set_text", "move", "set_notes"]},
        "element": {"type": "string"}, "find": {"type": "string"}, "replace": {"type": "string"}},
        "required": ["op"]}}}, "required": ["ops"]}}}  # fmt: skip

CITIES = ("Lyon", "Marseille", "Toulouse", "Nantes", "Bordeaux", "Lille", "Rennes", "Grenoble", "Strasbourg", "Nice",
          "Montpellier", "Dijon", "Angers", "Tours", "Reims", "Rouen")  # fmt: skip
FACTORS = (1.05, 1.1, 1.2, 0.9, 0.8, 1.15, 0.95)
NUM = re.compile(r"^(?P<pre>[^\d\-]*?)(?P<num>-?\d{1,3}(?:[  .]\d{3})*(?:,\d+)?|-?\d+(?:[.,]\d+)?)(?P<post>\s*[^\d]*)$")


def _h(*parts: object) -> int:
    return int(hashlib.sha1("\x1f".join(map(str, parts)).encode()).hexdigest()[:12], 16)


def norm(t: str) -> str:
    return re.sub(r"[ \t ]+", " ", (t or "").replace("​", "")).strip()


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def split_of(rel: str) -> str:
    return "eval" if _h(rel, "split") % 100 < EVAL_SHARE else "train"


# ------------------------------------------------------------------ numbers (values changed by an instruction)


def parse_num(text: str) -> tuple[float, int, str, str, str] | None:
    """(value, decimals, prefix, suffix, thousands separator) of a French- or English-written number cell."""
    m = NUM.match(text.strip())
    if not m or len(m["pre"]) > 3 or len(m["post"]) > 12:
        return None
    raw = m["num"]
    sep = next((s for s in (" ", " ", " ") if s in raw), "")
    if not sep and "." in raw and "," not in raw and re.fullmatch(r"-?\d{1,3}(?:\.\d{3})+", raw):
        sep = "."
    body = raw.replace(sep, "") if sep else raw
    dec = len(body.split(",")[1]) if "," in body else len(body.split(".")[1]) if "." in body else 0
    try:
        return float(body.replace(",", ".")), dec, m["pre"], m["post"], sep
    except ValueError:
        return None


def fmt_num(v: float, dec: int, pre: str, post: str, sep: str, comma: bool = True) -> str:
    s = f"{v:,.{dec}f}"
    s = s.replace(",", "\x00").replace(".", "," if comma else ".").replace("\x00", sep)
    return f"{pre}{s}{post}"


def changed_number(text: str, rng: random.Random) -> str | None:
    got = parse_num(text)
    if not got:
        return None
    v, dec, pre, post, sep = got
    if v == 0 or abs(v) > 1e9:
        return None
    nv = round(v * rng.choice(FACTORS), dec)
    if "%" in post and nv > 100:  # a share stays a share
        nv = round(v * 0.9, dec)
    if nv == v:
        return None
    if dec == 0:
        nv = int(nv)
    comma = "," in text or dec == 0
    return fmt_num(nv, dec, pre, post, sep, comma)


# ------------------------------------------------------------------ docx: blocks


BULLET = re.compile(r"^(?:[»•\-–▪◦●■]\s+|[a-z]\)\s+|\d{1,2}[.)]\s+)")
CAPTION = re.compile(r"^(?:Tableau|Figure|Table|Graphique)\s+\d+\s*[:.–-]", re.I)


def _rows(tbl) -> list[list[str]] | None:
    """Cell texts of a table; None for a table with merged cells or several paragraphs in a cell (not addressable
    cell by cell without ambiguity)."""
    out = []
    for tr in tbl.rows:
        cells = tr.cells
        if len({id(c._tc) for c in cells}) != len(cells):
            return None
        out.append([norm(c.text) for c in cells])
    return out


def docx_blocks(doc) -> list[dict]:
    """The addressable blocks of a python-docx Document, in reading order (empty paragraphs are not blocks)."""
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    blocks, pos = [], 0
    for el in doc.element.body.iterchildren():
        tag = el.tag.rsplit("}", 1)[-1]
        if tag == "p":
            p = Paragraph(el, doc)
            t = norm(p.text)
            if t:
                style = p.style.name if p.style is not None else ""
                m = re.match(r"Heading (\d)", style)
                kind = ("heading" if m or style == "Title" else "list_item" if "List" in style or BULLET.match(t)
                        else "caption" if CAPTION.match(t) else "paragraph")  # fmt: skip
                b = {"id": f"b{len(blocks)}", "type": kind, "text": t, "_pos": pos}
                if kind == "heading":
                    b["level"] = int(m.group(1)) if m else 0
                blocks.append(b)
        elif tag == "tbl":
            rows = _rows(Table(el, doc))
            blocks.append({"id": f"b{len(blocks)}", "type": "table", "rows": rows, "_pos": pos} if rows is not None
                          else {"id": f"b{len(blocks)}", "type": "table_complex", "_pos": pos})  # fmt: skip
        pos += 1
    return blocks


def public(blocks: list[dict]) -> list[dict]:
    return [{k: v for k, v in b.items() if not k.startswith("_")} for b in blocks]


def doc_view(blocks: list[dict], max_chars: int = 14000) -> str | None:
    """What the model is given: one line per block with its id (tables row by row)."""
    out = []
    for b in blocks:
        if b["type"] == "heading":
            out.append(f"[{b['id']}] {'#' * max(1, b['level'])} {b['text']}")
        elif b["type"] == "table":
            out.append(f"[{b['id']}] tableau {len(b['rows'])}×{len(b['rows'][0]) if b['rows'] else 0}")
            out += [f"    r{i}: " + " | ".join(r) for i, r in enumerate(b["rows"])]
        elif b["type"] == "table_complex":
            out.append(f"[{b['id']}] tableau (cellules fusionnées)")
        else:
            mark = {"list_item": "• ", "caption": "(légende) "}.get(b["type"], "")
            out.append(f"[{b['id']}] {mark}{b['text']}")
    text = "\n".join(out)
    return text if len(text) <= max_chars else None


def section_of(blocks: list[dict], i: int) -> list[int]:
    lvl = blocks[i]["level"]
    j = i + 1
    while j < len(blocks) and not (blocks[j]["type"] == "heading" and blocks[j]["level"] <= lvl):
        j += 1
    return list(range(i, j))


def _heading_before(blocks: list[dict], i: int) -> dict | None:
    return next((blocks[j] for j in range(i - 1, -1, -1) if blocks[j]["type"] == "heading"), None)


def _table_name(blocks: list[dict], i: int) -> str:
    """How a person names a table: its caption, else its section."""
    for j in (i + 1, i - 1):
        if 0 <= j < len(blocks) and blocks[j]["type"] == "caption":
            cap = re.sub(r"^(?:Tableau|Table|Figure)\s+\d+\s*[:.–-]\s*", "", blocks[j]["text"])
            return f"« {cap} »"
    h = _heading_before(blocks, i)
    return f"de la section « {h['text']} »" if h else ""


KV_HEAD = re.compile(
    r"(?i)^(d[ée]tails?|valeurs?|descriptions?|montants?|statuts?|commentaires?|observations?|donn[ée]es|"
    r"informations?|sp[ée]cifications?|r[ée]sultats?|quantit[ée]s?|prix|co[uû]ts?|dates?|responsables?|"
    r"[ée]tat|r[ôo]les?|actions?|d[ée]lais?|[ée]ch[ée]ances?|objectifs?|crit[èe]res?|mesures?|niveaux?)\b"
)
DERIVED = re.compile(r"(?i)(écart|variation|delta|différence|total|sous-total|montant net|montant ttc|reste|solde)")


def _good_table(b: dict) -> bool:
    rows = b.get("rows") or []
    if b["type"] != "table" or len(rows) < 3 or len(rows[0]) < 2:
        return False
    head = rows[0]
    if any(re.search(r"\d", h) for h in head):
        return False  # a key/value or layout grid (« Réf. | AUD-2017-0790 | Version | 2.0 »), not a header row
    if len(head) == 2 and not KV_HEAD.match(head[1]):
        return False  # « Niveau de service | Gold Tier » : the first row is a key/value pair, not a header
    return all(head) and len(set(head)) == len(head) and all(len(r) == len(head) for r in rows)


def _total_row(rows: list[list[str]]) -> bool:
    return bool(re.match(r"(?i)(total|sous-total|somme|moyenne)", rows[-1][0]))


# ------------------------------------------------------------------ docx: task generators


def t_table_cell(blocks, rng, ctx):
    tabs = [i for i, b in enumerate(blocks) if _good_table(b)]
    if not tabs:
        return None
    i = rng.choice(tabs)
    rows = blocks[i]["rows"]
    labels = [r[0] for r in rows[1:]]
    cand = [(r, c) for r in range(1, len(rows)) for c in range(1, len(rows[0]))
            if rows[r][c] and len(rows[r][c]) <= 40 and rows[r][0] and labels.count(rows[r][0]) == 1
            and not (r == len(rows) - 1 and _total_row(rows))]  # fmt: skip
    rng.shuffle(cand)
    for r, c in cand:
        old = rows[r][c]
        derived = _total_row(rows) or any(DERIVED.search(h) for h in rows[0])
        nxt = blocks[i + 1] if i + 1 < len(blocks) else {}
        derived = derived or nxt.get("type") == "table" and _total_row([[""]] + (nxt.get("rows") or [[""]])[:1])
        new = None if derived else changed_number(old, rng)  # a total, gap or variation would be left wrong
        if new is None:
            others = sorted({x[c] for x in rows[1:] if x[c] and x[c] != old and len(x[c]) <= 40})
            if len(others) < 1 or parse_num(old) or len({x[c] for x in rows[1:]}) > len(rows) - 2:
                continue  # only a column of categories (statuses…) takes another value of the column
            new = rng.choice(others)
        head, label, where = rows[0][c], rows[r][0], _table_name(blocks, i)
        if parse_num(label):  # a line number (« 3 ») would read as the value: name the row by its text
            col1 = [x[1] for x in rows[1:]]
            if c == 1 or parse_num(rows[r][1]) or not rows[r][1] or col1.count(rows[r][1]) != 1:
                continue
            label = rows[r][1][:60]
        ins = rng.choice((
            f"Dans le tableau {where}, remplace « {old} » par « {new} » pour « {label} » (colonne « {head} »).",
            f"Mets à jour le tableau {where} : « {head} » de « {label} » passe à « {new} ».",
            f"Correction : pour « {label} », la valeur « {head} » est « {new} », pas « {old} ». Corrige le tableau {where}.",
        ))  # fmt: skip
        op = {"op": "update_table_cell", "block": blocks[i]["id"], "row": r, "col": c, "text": new}
        return (
            "table_cell",
            re.sub(r"\s+", " ", ins).replace("tableau ,", "tableau,").replace("tableau .", "tableau."),
            [op],
        )
    return None


def t_sort_table(blocks, rng, ctx):
    tabs = [i for i, b in enumerate(blocks) if _good_table(b) and len(b["rows"]) >= 4 and len(b["rows"][0]) >= 3]
    if not tabs:
        return None
    i = rng.choice(tabs)
    rows = blocks[i]["rows"]
    body = rows[1:-1] if _total_row(rows) else rows[1:]
    for c in rng.sample(range(len(rows[0])), len(rows[0])):
        vals = [r[c] for r in body]
        nums = [parse_num(v) for v in vals]
        if all(nums):
            keys = [n[0] for n in nums]
        elif c == 0 and all(vals) and not any(nums) and max(map(len, vals)) <= 40:
            keys = [v.casefold() for v in vals]  # text: only the label column (a description is not sorted)
        else:
            continue
        desc = bool(rng.random() < 0.5) if all(nums) else False
        order = sorted(range(len(body)), key=lambda k: keys[k], reverse=desc)
        if order == list(range(len(body))) or len(set(keys)) < len(keys):
            continue
        where = _table_name(blocks, i)
        sens = ("décroissant" if desc else "croissant") if all(nums) else "alphabétique"
        ins = rng.choice(
            (
                f"Trie le tableau {where} par « {rows[0][c]} » (ordre {sens}).",
                f"Classe les lignes du tableau {where} selon « {rows[0][c]} », ordre {sens}.",
            )
        )
        op = {"op": "sort_table", "block": blocks[i]["id"], "col": c, "desc": desc}
        return "sort_table", re.sub(r"\s+", " ", ins), [op]
    return None


def t_insert_row(blocks, rng, ctx):
    """A new row given by the person; its values come from a table with the same header in another file of the
    same blueprint (real values of the right kind)."""
    tabs = [i for i, b in enumerate(blocks) if _good_table(b)]
    rng.shuffle(tabs)
    for i in tabs:
        rows = blocks[i]["rows"]
        pool = [r for r in ctx["rows_by_header"].get(tuple(rows[0]), [])
                if r[0] not in {x[0] for x in rows} and all(r) and r[0] and not _total_row([r])]  # fmt: skip
        if not pool:
            continue
        new = rng.choice(pool)
        at = len(rows) - 2 if _total_row(rows) else len(rows) - 1
        where = _table_name(blocks, i)
        vals = " ; ".join(f"{h} : {v}" for h, v in zip(rows[0], new, strict=False))
        ins = rng.choice(
            (
                f"Ajoute une ligne au tableau {where} — {vals}.",
                f"Il manque une ligne dans le tableau {where}. Ajoute-la : {vals}.",
            )
        )
        op = {"op": "insert_table_row", "block": blocks[i]["id"], "after_row": at, "cells": list(new)}
        return "insert_row", re.sub(r"\s+", " ", ins), [op]
    return None


CLOSING = re.compile(r"(?i)(cordialement|salutations|sinc[èe]res|lieu,? date|fait à|signature|veuillez agr[ée]er)")


def t_delete_section(blocks, rng, ctx):
    texts = [b["text"].casefold() for b in blocks if b["type"] != "table" and "text" in b]
    cand = []
    for i, b in enumerate(blocks):
        if b["type"] != "heading" or b["level"] < 2:
            continue
        sec = section_of(blocks, i)
        if not 2 <= len(sec) <= 8 or any(blocks[k]["type"] == "heading" and k != i for k in sec):
            continue
        if sec[-1] == len(blocks) - 1 or any(CLOSING.search(blocks[k].get("text") or "") for k in sec):
            continue  # the last section carries the letter's closing and signature: not part of the section
        if sum(t.startswith(b["text"].casefold()[:40]) for t in texts) > 1:
            continue  # listed in a table of contents: the deletion would leave it stale
        cand.append(i)
    if not cand:
        return None
    i = rng.choice(cand)
    title = blocks[i]["text"]
    ins = rng.choice(
        (
            f"Supprime la section « {title} » et tout son contenu.",
            f"Retire la partie « {title} » du document (titre et contenu).",
            f"On n'a plus besoin de la sous-partie « {title} » : enlève-la.",
        )
    )
    return "delete_section", ins, [{"op": "delete_block", "block": blocks[k]["id"]} for k in section_of(blocks, i)]


CITY_RX = "|".join(CITIES)
NAME_RX = (
    r"\b(?:[A-Z][\w'’-]+ (?:& )?){1,5}(?:SAS|SARL|SA|SASU|EURL|GmbH|Ltd)\b"  # a company with its legal form
    rf"|\bSinabis(?: (?:& )?[A-Z][\w-]+){{0,3}} (?:{CITY_RX})\b"  # a group company named by its city
    r"|\b[A-Z][\w-]+(?: [A-Z][\w-]+)?(?: Pro| Plus)? v\d+\.\d+\b"
)  # a product version


def _names(blocks: list[dict]) -> collections.Counter:
    """Names that a find-and-replace changes: companies (« … SAS / SARL / SA ») and product versions (« v4.2 »)."""
    cnt = collections.Counter()
    for b in blocks:
        for t in [b.get("text") or ""] + [c for r in b.get("rows") or [] for c in r]:
            cnt.update(
                m.group(0)
                for m in re.finditer(
                    NAME_RX,
                    t,
                )
            )
    return cnt


def t_replace_all(blocks, rng, ctx):
    cnt = _names(blocks)
    for name, n in cnt.most_common(4):
        if n < 2 or name not in ctx["body_text"] or any(name in t for t in ctx["other_parts"]):
            continue  # a name also in a header, footer or text box is not changed by a body-only edit
        if ctx["body_text"].count(name) != sum(
                (b.get("text") or "").count(name) + sum(c.count(name) for r in b.get("rows") or [] for c in r)
                for b in blocks):  # fmt: skip
            continue  # some occurrence is outside the addressable blocks
        m = re.search(r" v(\d+)\.(\d+)$", name)
        if m:
            new = name[: m.start()] + f" v{m.group(1)}.{int(m.group(2)) + 1}"
            why = "La version a changé"
        else:
            city = next((c for c in CITIES if f" {c} " in f" {name} "), None)
            if not city:
                continue
            new = name.replace(city, rng.choice([c for c in CITIES if c != city]))
            why = "La société a changé de nom"
        ops = [{"op": "replace_all", "find": name, "replace": new}]
        if len(expand_replace_all(blocks, ops[0])) > 12:
            continue
        ins = rng.choice(
            (
                f"{why} : remplace partout « {name} » par « {new} ».",
                f"Remplace « {name} » par « {new} » dans tout le document.",
            )
        )
        return "replace_all", ins, ops
    return None


DOCX_TASKS = (t_table_cell, t_sort_table, t_insert_row, t_delete_section, t_replace_all)


# ------------------------------------------------------------------ docx: applying ops (IR and real file)


def _sort_order(rows: list[list[str]], c: int, desc: bool) -> list[int]:
    total = _total_row(rows)
    body = list(range(1, len(rows) - 1 if total else len(rows)))
    nums = [parse_num(rows[k][c]) for k in body]
    key = (lambda k: parse_num(rows[k][c])[0]) if all(nums) else (lambda k: rows[k][c].casefold())
    return [0] + sorted(body, key=key, reverse=desc) + ([len(rows) - 1] if total else [])


def expand_replace_all(blocks: list[dict], op: dict) -> list[dict]:
    """A find-and-replace over the document (Ctrl+H) as block ops: every paragraph and table cell that holds it."""
    name, new, out = op["find"], op["replace"], []
    for b in blocks:
        if b["type"] in ("paragraph", "heading", "list_item", "caption") and name in b["text"]:
            out.append({"op": "replace_block", "block": b["id"], "text": b["text"].replace(name, new)})
        for r, row in enumerate(b.get("rows") or []):
            for c, cell in enumerate(row):
                if name in cell:
                    out.append({"op": "update_table_cell", "block": b["id"], "row": r, "col": c,
                                "text": cell.replace(name, new)})  # fmt: skip
    return out


def expand(blocks: list[dict], ops: list[dict]) -> list[dict]:
    return [x for op in ops for x in (expand_replace_all(blocks, op) if op["op"] == "replace_all" else [op])]


def apply_ir(blocks: list[dict], ops: list[dict]) -> list[dict]:
    """The expected blocks after the ops (ids kept; deleted blocks gone)."""
    out = copy.deepcopy(public(blocks))
    by = {b["id"]: b for b in out}
    gone = set()
    for op in expand(blocks, ops):
        b = by[op["block"]]
        if op["op"] == "replace_block":
            b["text"] = op["text"]
        elif op["op"] == "update_table_cell":
            b["rows"][op["row"]][op["col"]] = op["text"]
        elif op["op"] == "insert_table_row":
            b["rows"].insert(op["after_row"] + 1, list(op["cells"]))
        elif op["op"] == "sort_table":
            b["rows"] = [b["rows"][k] for k in _sort_order(b["rows"], op["col"], op["desc"])]
        elif op["op"] == "delete_block":
            gone.add(op["block"])
    return [b for b in out if b["id"] not in gone]


def _set_par(p, new: str) -> None:
    """New text in a paragraph, keeping its first run's formatting (a find-and-replace inside one run keeps all)."""
    old = p.text
    runs = p.runs
    for r in runs:  # the changed part is inside one run: change only that run
        if r.text and old.replace(r.text, "\x00", 1).count("\x00") == 1:
            pre, post = old.split(r.text, 1)
            if new.startswith(pre) and new.endswith(post) and len(new) >= len(pre) + len(post):
                r.text = new[len(pre) : len(new) - len(post)] if post else new[len(pre) :]
                return
    if runs:
        runs[0].text = new
        for r in runs[1:]:
            r.text = ""
    else:
        p.add_run(new)


def apply_docx(src: Path, dst: Path, ops: list[dict]) -> None:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    d = docx.Document(str(src))
    blocks = docx_blocks(d)
    els = list(d.element.body.iterchildren())
    el = {b["id"]: els[b["_pos"]] for b in blocks}
    for op in expand(blocks, ops):
        e = el[op["block"]]
        if op["op"] == "replace_block":
            _set_par(Paragraph(e, d), op["text"])
        elif op["op"] == "update_table_cell":
            cell = Table(e, d).rows[op["row"]].cells[op["col"]]
            ps = [p for p in cell.paragraphs if p.text.strip()] or cell.paragraphs
            _set_par(ps[0], op["text"])
        elif op["op"] == "insert_table_row":
            t = Table(e, d)
            tr = t.rows[op["after_row"]]._tr
            new = copy.deepcopy(tr)
            tr.addnext(new)
            row = t.rows[op["after_row"] + 1]
            for cell, text in zip(row.cells, op["cells"], strict=False):
                ps = cell.paragraphs
                _set_par(ps[0], text)
                for p in ps[1:]:
                    p._p.getparent().remove(p._p)
        elif op["op"] == "sort_table":
            t = Table(e, d)
            rows = [[norm(c.text) for c in r.cells] for r in t.rows]
            trs = [r._tr for r in t.rows]
            order = _sort_order(rows, op["col"], op["desc"])
            anchor = trs[0]
            for tr in trs[1:]:
                tr.getparent().remove(tr)
            for k in order[1:]:
                anchor.addnext(trs[k])
                anchor = trs[k]
        elif op["op"] == "delete_block":
            e.getparent().remove(e)
    d.save(str(dst))


def check_docx(dst: Path, expected: list[dict]) -> bool:
    import docx

    got = public(docx_blocks(docx.Document(str(dst))))
    strip = [{k: v for k, v in b.items() if k != "id"} for b in expected]
    return [{k: v for k, v in b.items() if k != "id"} for b in got] == strip


def docx_context(doc) -> dict:
    """Text outside the addressable blocks (headers, footers, text boxes) and the whole body text."""
    other = []
    for s in doc.sections:
        for part in (s.header, s.footer, s.first_page_header, s.first_page_footer):
            try:
                other += [p.text for p in part.paragraphs] + [
                    c.text for t in part.tables for r in t.rows for c in r.cells
                ]
            except Exception:  # noqa: BLE001 - an absent part
                pass
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    other += ["".join(t.text or "" for t in tb.iter(f"{ns}t")) for tb in doc.element.body.iter(f"{ns}txbxContent")]
    body = "\n".join("".join(t.text or "" for t in p.iter(f"{ns}t")) for p in doc.element.body.iter(f"{ns}p"))
    return {"other_parts": other, "body_text": norm(body.replace("\n", "\x01")).replace("\x01", "\n")}


def docx_tasks(files: list[Path], root: Path, out_files: Path, per_file: int, stats: collections.Counter):
    import docx

    parsed = []
    by_header = collections.defaultdict(list)
    for f in files:
        try:
            d = docx.Document(str(f))
        except Exception:  # noqa: BLE001 - a broken file is skipped
            stats["docx_unreadable"] += 1
            continue
        blocks = docx_blocks(d)
        parsed.append((f, d, blocks))
        for b in blocks:
            if _good_table(b):
                by_header[tuple(b["rows"][0])] += [(f.name, r) for r in b["rows"][1:]]
    for f, d, blocks in parsed:
        rel = f.relative_to(root).as_posix()
        view = doc_view(blocks)
        if view is None:
            stats["docx_too_long"] += 1
            continue
        ctx = docx_context(d)
        ctx["rows_by_header"] = {h: [r for n, r in rs if n != f.name] for h, rs in by_header.items()}
        rng = random.Random(_h(rel, "docx"))
        gens = list(DOCX_TASKS)
        rng.shuffle(gens)
        made = 0
        for gen in gens:
            if made >= per_file:
                break
            got = gen(blocks, rng, ctx)
            if not got:
                stats[f"docx_no_{gen.__name__}"] += 1
                continue
            kind, ins, ops = got
            ins = re.sub(r"tableau\s+([.,:])", r"tableau\1", ins)  # a table without caption or section name
            tid = f"sinabis-docx-{f.stem}-{kind}"
            dst = out_files / f"{tid}.after.docx"
            expected = apply_ir(blocks, ops)
            try:
                apply_docx(f, dst, ops)
                ok = check_docx(dst, expected)
            except Exception:  # noqa: BLE001
                ok = False
            if not ok:
                stats["docx_file_mismatch"] += 1
                dst.unlink(missing_ok=True)
                continue
            made += 1
            stats[f"docx_{kind}"] += 1
            yield {"id": tid, "kind": "docx", "task": kind, "lang": "fr", "split": split_of(rel),
                   "file": {"corpus": "sinabis-group/sinabis-100k-synthetic-docx", "path": rel, "sha256": sha256(f)},
                   "after_file": {"path": dst.name, "sha256": sha256(dst)}, "instruction": ins, "ops": ops,
                   "expect": {"blocks": expected}, "view": view}  # fmt: skip


# ------------------------------------------------------------------ xlsx (Bird's workbook engine)


def _wb_state(path: Path):
    from birds.harness.workbook.model import open_book
    from birds.harness.workbook.ops import State

    return State(open_book(path, path.name))


def _numeric_inputs(g) -> list:
    return [ci for ci in g.columns if ci.type == "number" and not ci.formulas and ci.filled >= max(3, g.n - 1)]


ADDITIVE = re.compile(r"(?i)(montant|co[uû]ts?\b|budget|chiffre d'affaires|\bca\b|revenus?|d[ée]penses|recettes|ventes|"
                      r"quantit|\bqt[ée]s?\b|nombre|\bnb\b|volume|heures|\bkwh\b|\bkm\b|kilom|distance|effectif|€|"
                      r"\beur\b|tonnes|litres|consommation \()")  # fmt: skip
NOT_ADDITIVE = re.compile(r"(?i)(moyen|taux|%|unitaire|ratio|score|indice|note|par |/|cible|objectif|seuil)")


def _additive(g) -> list:
    """Numeric input columns whose total means something (amounts, quantities, hours…)."""
    return [ci for ci in _numeric_inputs(g) if ADDITIVE.search(ci.header) and not NOT_ADDITIVE.search(ci.header)]


def _qs(sheet: str) -> str:
    from birds.harness.workbook.refs import quote_sheet

    return quote_sheet(sheet)


def _label_col(g):
    return next((ci for ci in g.columns if ci.type in ("text", "category") and ci.filled >= g.n - 1), None)


def x_set_value(st, rng):
    from birds.harness.workbook.refs import cell_name

    regs = [g for gs in st.map.regions.values() for g in gs if g.n >= 3 and _numeric_inputs(g) and _label_col(g)]
    if not regs:
        return None
    g = rng.choice(regs)
    ci, lab = rng.choice(_numeric_inputs(g)), _label_col(g)
    ws = st.wb[g.sheet]
    rows = [r for r in range(g.r0, g.r1 + 1) if isinstance(ws.cell(r, ci.c).value, (int, float))
            and isinstance(ws.cell(r, lab.c).value, str)]  # fmt: skip
    labels = [ws.cell(r, lab.c).value for r in rows]
    rows = [r for r in rows if labels.count(ws.cell(r, lab.c).value) == 1]
    if not rows:
        return None
    r = rng.choice(rows)
    old = ws.cell(r, ci.c).value
    new = round(old * rng.choice(FACTORS), 2 if isinstance(old, float) and old != int(old) else 0)
    new = int(new) if float(new).is_integer() else new
    if new == old:
        return None
    label = ws.cell(r, lab.c).value
    show = lambda v: f"{v:,}".replace(",", " ").replace(".", ",")  # noqa: E731
    ins = rng.choice(
        (
            f"Corrige « {ci.header} » pour « {label} » : {show(new)} au lieu de {show(old)}.",
            f"Dans la feuille « {g.sheet} », mets {show(new)} en « {ci.header} » pour « {label} ».",
        )
    )
    ref = f"{_qs(g.sheet)}!{cell_name(r, ci.c)}"
    return "set_value", ins, [{"op": "set_cell", "range": ref, "value": new}]


def x_total_row(st, rng):
    from birds.harness.workbook.refs import cell_name

    regs = [g for gs in st.map.regions.values() for g in gs if not g.total_row and g.n >= 3 and _additive(g)]
    rng.shuffle(regs)
    for g in regs:
        ws = st.wb[g.sheet]
        below = g.r1 + 1
        if any(ws.cell(below, c).value is not None for c in range(g.c0, g.c1 + 1)):
            continue
        ci = rng.choice(_additive(g))
        if ci.c == g.c0:
            continue
        lab = cell_name(below, g.c0)
        rng_txt = f"{cell_name(g.r0, ci.c)}:{cell_name(g.r1, ci.c)}"
        ins = rng.choice(
            (
                f"Ajoute une ligne Total sous le tableau de « {g.sheet} » avec la somme de « {ci.header} ».",
                f"Il me faut le total de « {ci.header} » sous le tableau de la feuille « {g.sheet} ».",
            )
        )
        return (
            "total_row",
            ins,
            [
                {"op": "set_cell", "range": f"{_qs(g.sheet)}!{lab}", "value": "Total"},
                {
                    "op": "set_formula",
                    "range": f"{_qs(g.sheet)}!{cell_name(below, ci.c)}",
                    "formula": f"=SUM({rng_txt})",
                },
            ],
        )
    return None


EURO = re.compile(r"(?i)(€|\beur\b|montant|co[uû]t|prix|budget|chiffre d'affaires|revenu|d[ée]penses|total ht|ttc)")
NOT_MONEY = re.compile(r"(?i)\((?!€|eur\b)[^)]*\)|%|taux|ratio|score|nombre|quantit|heures|jours|mois")


def x_number_format(st, rng):
    from birds.harness.workbook.refs import cell_name

    cands = []
    for gs in st.map.regions.values():
        for g in gs:
            for ci in g.columns:
                if ci.type != "number" or ci.filled < 3:
                    continue
                if (EURO.search(ci.header) and not NOT_MONEY.search(ci.header) and "€" not in (ci.fmt or "")
                        and "[$" not in (ci.fmt or "") and not ci.unit):  # fmt: skip
                    cands.append((g, ci, "currency_eur", "en euros"))
                elif re.search(r"(?i)\b(taux|%|part|marge)\b", ci.header) and "%" not in (ci.fmt or ""):
                    vals = [st.wb[g.sheet].cell(r, ci.c).value for r in range(g.r0, g.r1 + 1)]
                    if all(isinstance(v, (int, float)) and -1.5 <= v <= 1.5 for v in vals if v is not None):
                        cands.append((g, ci, "percent_1", "en pourcentage"))
    if not cands:
        return None
    g, ci, fmt, how = rng.choice(cands)
    ref = f"{_qs(g.sheet)}!{cell_name(g.r0, ci.c)}:{cell_name(g.r1, ci.c)}"
    ins = rng.choice(
        (f"Affiche la colonne « {ci.header} » {how}.", f"Mets « {ci.header} » ({g.sheet}) au format {how.split()[-1]}.")
    )
    return "number_format", ins, [{"op": "number_format", "range": ref, "format": fmt}]


def x_freeze(st, rng):
    from birds.harness.workbook.refs import cell_name

    cands = [g for gs in st.map.regions.values() for g in gs if g.n >= 8 and not st.wb[g.sheet].freeze_panes]
    if not cands:
        return None
    g = rng.choice(cands)
    ins = rng.choice(
        (
            f"Fige l'en-tête du tableau de « {g.sheet} » pour qu'il reste visible quand je défile.",
            f"Dans « {g.sheet} », garde la ligne des titres visible en haut (volets figés).",
        )
    )
    return "freeze", ins, [{"op": "freeze", "sheet": g.sheet, "cell": cell_name(g.header + 1, 1)}]


def x_sort(st, rng):
    regs = [g for gs in st.map.regions.values() for g in gs if g.n >= 4 and not g.table]
    rng.shuffle(regs)
    for g in regs:
        ws = st.wb[g.sheet]
        if any(isinstance(ws.cell(r, c).value, str) and ws.cell(r, c).value.startswith("=")
               for r in range(g.r0, g.r1 + 1) for c in range(g.c0, g.c1 + 1)):  # fmt: skip
            continue  # formulas pointing at other rows would be moved with their rows: kept for later
        cols = [ci for ci in g.columns if ci.type in ("number", "text", "category") and ci.filled == g.n]
        if not cols:
            continue
        ci = rng.choice(cols)
        vals = [ws.cell(r, ci.c).value for r in range(g.r0, g.r1 + 1)]
        if len(set(map(str, vals))) < len(vals) or vals == sorted(vals, key=str):
            continue
        desc = ci.type == "number" and rng.random() < 0.6
        sens = "décroissant" if desc else ("croissant" if ci.type == "number" else "alphabétique")
        ins = rng.choice(
            (
                f"Trie le tableau de « {g.sheet} » par « {ci.header} » (ordre {sens}).",
                f"Classe les lignes de « {g.sheet} » selon « {ci.header} », ordre {sens}.",
            )
        )
        return (
            "sort_range",
            ins,
            [{"op": "sort_range", "region": g.id, "by": [{"col": ci.header, "dir": "desc" if desc else "asc"}]}],
        )
    return None


def x_share_column(st, rng):
    from birds.harness.workbook.refs import cell_name

    regs = [g for gs in st.map.regions.values() for g in gs if g.n >= 3 and not g.total_row and _additive(g)]
    rng.shuffle(regs)
    for g in regs:
        ws = st.wb[g.sheet]
        if any(ws.cell(r, g.c1 + 1).value is not None for r in range(g.header, g.r1 + 1)):
            continue
        ci = rng.choice(_additive(g))
        first = cell_name(g.r0, ci.c)
        whole = f"{cell_name(g.r0, ci.c, True, True)}:{cell_name(g.r1, ci.c, True, True)}"
        head = f"Part {ci.header}"[:60]
        ins = rng.choice(
            (
                f"Ajoute une colonne « {head} » : la part de chaque ligne dans le total de « {ci.header} » ({g.sheet}).",
                f"Dans « {g.sheet} », calcule dans une nouvelle colonne la part de chaque ligne dans le total de « {ci.header} ».",
            )
        )
        return (
            "add_column",
            ins,
            [{"op": "add_column", "region": g.id, "header": head, "formula": f"={first}/SUM({whole})"}],
        )
    return None


REFUSALS: dict[str, str] = {}  # one example of the engine's refusal per kind (build report)
XLSX_TASKS = (x_set_value, x_total_row, x_number_format, x_freeze, x_sort, x_share_column)


def to_bird_ops(ops: list[dict]) -> list[dict]:
    """Neutral sheet ops -> Bird workbook patch ops (the only xlsx-specific mapping)."""
    out = []
    for op in ops:
        if op["op"] == "set_cell":
            out.append({"op": "set_values", "range": op["range"], "values": [[op["value"]]]})
        else:
            out.append(dict(op))
    return out


def _cell_state(ws, ref: str) -> dict:
    c = ws[ref]
    return {"value": c.value, "number_format": c.number_format}


def xlsx_expect(st, ops: list[dict]) -> list[dict]:
    """Assertions on the workbook after the patch: values/formulas/formats of the cells the ops name."""
    from birds.harness.workbook.refs import parse_area

    out = []
    for op in ops:
        if op["op"] in ("set_cell", "set_formula", "number_format"):
            a = parse_area(op["range"])
            ws = st.wb[a.sheet]
            for r in sorted({a.r0, a.r1}):
                from birds.harness.workbook.refs import cell_name

                ref = cell_name(r, a.c0)
                got = _cell_state(ws, ref)
                out.append({"sheet": a.sheet, "cell": ref, "value": got["value"]}
                           if op["op"] != "number_format" else {"sheet": a.sheet, "cell": ref, "number_format": got["number_format"]})  # fmt: skip
        elif op["op"] == "freeze":
            out.append({"sheet": op["sheet"], "freeze": st.wb[op["sheet"]].freeze_panes})
        elif op["op"] == "sort_range":
            a = parse_area(op["region"])
            ws = st.wb[a.sheet]
            out.append(
                {
                    "sheet": a.sheet,
                    "column": a.c0,
                    "values": [ws.cell(r, a.c0).value for r in range(a.r0 + 1, a.r1 + 1)],
                }
            )
        elif op["op"] == "add_column":
            a = parse_area(op["region"])
            ws = st.wb[a.sheet]
            from birds.harness.workbook.refs import cell_name

            out.append({"sheet": a.sheet, "cell": cell_name(a.r0, a.c1 + 1), "value": ws.cell(a.r0, a.c1 + 1).value})
            out.append(
                {"sheet": a.sheet, "cell": cell_name(a.r0 + 1, a.c1 + 1), "value": ws.cell(a.r0 + 1, a.c1 + 1).value}
            )
    return out


def xlsx_tasks(files: list[Path], root: Path, per_file: int, stats: collections.Counter):
    from birds.harness.workbook import audit as A
    from birds.harness.workbook.model import map_text
    from birds.harness.workbook.ops import apply, validate

    for f in files:
        rel = f.relative_to(root).as_posix()
        if f.suffix.lower() != ".xlsx":
            stats["xlsx_not_plain_xlsx"] += 1  # .xlsm and the like: macros are never opened
            continue
        try:
            st0 = _wb_state(f)
            findings = A.run(st0.book, st0.map, "fr")
            mtext = map_text(st0.map, findings, "fr")
        except Exception:  # noqa: BLE001
            stats["xlsx_unreadable"] += 1
            continue
        rng = random.Random(_h(rel, "xlsx"))
        gens = list(XLSX_TASKS)
        rng.shuffle(gens)
        made = 0
        for gen in gens:
            if made >= per_file:
                break
            try:
                got = gen(_wb_state(f), rng)
            except Exception:  # noqa: BLE001
                got = None
            if not got:
                stats[f"xlsx_no_{gen.__name__}"] += 1
                continue
            kind, ins, ops = got
            st = _wb_state(f)
            patch = {"title": ins[:60], "ops": to_bird_ops(ops)}
            try:
                apply(st, validate(patch, st), lang="fr")
                expect = xlsx_expect(st, ops)
            except Exception as e:  # noqa: BLE001 - the engine refused: not a task
                stats[f"xlsx_refused_{kind}"] += 1
                REFUSALS.setdefault(kind, str(e)[:160])
                continue
            made += 1
            stats[f"xlsx_{kind}"] += 1
            yield {"id": f"sinabis-xlsx-{f.stem}-{kind}", "kind": "xlsx", "task": kind, "lang": "fr",
                   "split": split_of(rel), "file": {"corpus": "sinabis-group/sinabis-100k-synthetic-xlsx", "path": rel,
                                                    "sha256": sha256(f)},
                   "instruction": ins, "ops": ops, "expect": {"cells": expect}, "view": mtext}  # fmt: skip


# ------------------------------------------------------------------ pptx


def _frame_text(tf) -> str:
    return tf.text.replace("\x0b", "\n")  # a line break inside a paragraph (<a:br/>)


def deck_elements(prs) -> list[dict]:
    """The addressable elements: every shape with text (``s<slide>/<shape id>``) and the notes (``s<slide>/notes``)."""
    out = []
    for i, s in enumerate(prs.slides, 1):
        for sh in s.shapes:
            if sh.has_text_frame and norm(sh.text_frame.text):
                out.append({"id": f"s{i}/{sh.shape_id}", "slide": i, "text": _frame_text(sh.text_frame)})
        if s.has_notes_slide and norm(s.notes_slide.notes_text_frame.text):
            out.append({"id": f"s{i}/notes", "slide": i, "text": _frame_text(s.notes_slide.notes_text_frame)})
    return out


def deck_view(els: list[dict], max_chars: int = 14000, notes_chars: int = 160) -> str | None:
    """One line per element, slide by slide; the notes shortened (the inspect view; the full notes are read on
    demand)."""
    lines, cur = [], 0
    for e in els:
        if e["slide"] != cur:
            cur = e["slide"]
            lines.append(f"— diapo {cur}")
        t = e["text"].replace("\n", " / ")
        if e["id"].endswith("/notes") and len(t) > notes_chars:
            t = t[:notes_chars].rsplit(" ", 1)[0] + " …"
        lines.append(f"[{e['id']}] {t}")
    text = "\n".join(lines)
    return text if len(text) <= max_chars else None


def p_number(els, rng):
    cands = []
    for e in els:
        if e["id"].endswith("/notes"):
            continue
        for line in e["text"].split("\n"):
            t = line.strip()
            if re.fullmatch(r"\d{1,3}(?:[\u00a0\u202f ]\d{3})*(?:,\d+)?\s?(?:%|€|k€|M€|h|min|j)?", t):
                cands.append((e, t))
    if not cands:
        return None
    e, old = rng.choice(cands)
    new = changed_number(old, rng)
    ctx_line = next((x for x in e["text"].split("\n") if x.strip() and x.strip() != old), "")
    if not new or e["text"].count(old) != 1 or not ctx_line or len(re.sub(r"\D", "", old)) < 2:
        return None  # a figure without its label, or a single digit (« 8 »), is not named unambiguously
    what = f" (« {ctx_line.strip()[:50]} »)" if ctx_line else ""
    ins = rng.choice((f"Sur la diapo {e['slide']}, le chiffre {old}{what} est faux : mets {new}.",
                      f"Mets à jour la diapo {e['slide']} : {new} au lieu de {old}{what}."))  # fmt: skip
    return "update_figure", ins, [{"op": "replace_text", "element": e["id"], "find": old, "replace": new}]


def p_replace_all(els, rng):
    cnt = collections.Counter()
    for e in els:
        cnt.update(m.group(0) for m in re.finditer(NAME_RX, e["text"]))
    for name, n in cnt.most_common(4):
        if n < 2:
            continue
        m = re.search(r" v(\d+)\.(\d+)$", name)
        if m:
            new, why = name[: m.start()] + f" v{m.group(1)}.{int(m.group(2)) + 1}", "La version a changé"
        else:
            city = next((c for c in CITIES if f" {c} " in f" {name} "), None)
            if not city:
                continue
            new, why = name.replace(city, rng.choice([c for c in CITIES if c != city])), "La société a changé de nom"
        if sum(name in e["text"] for e in els) > 40:
            continue
        ins = rng.choice((f"{why} : remplace « {name} » par « {new} » dans toute la présentation, notes comprises.",
                          f"Remplace partout « {name} » par « {new} » (diapos et notes)."))  # fmt: skip
        return "replace_all", ins, [{"op": "replace_all", "find": name, "replace": new}]
    return None


PPTX_TASKS = (p_number, p_replace_all)


def expand_deck(els: list[dict], ops: list[dict]) -> list[dict]:
    """``replace_all`` (Ctrl+H over the deck, notes included) as element ops."""
    out = []
    for op in ops:
        if op["op"] == "replace_all":
            out += [{"op": "replace_text", "element": e["id"], "find": op["find"], "replace": op["replace"]}
                    for e in els if op["find"] in e["text"]]  # fmt: skip
        else:
            out.append(op)
    return out


def _replace_in_frame(tf, find: str, rep: str) -> int:
    n = 0
    for p in tf.paragraphs:
        for r in p.runs:
            if find in r.text:
                n += r.text.count(find)
                r.text = r.text.replace(find, rep)
    return n


def apply_pptx(src: Path, dst: Path, ops: list[dict]) -> bool:
    """The ops on the real deck, run by run (formatting kept); False when a text spans several runs."""
    from pptx import Presentation

    prs = Presentation(str(src))
    for op in expand_deck(deck_elements(prs), ops):
        s, key = op["element"].split("/")
        slide = prs.slides[int(s[1:]) - 1]
        tf = slide.notes_slide.notes_text_frame if key == "notes" else next(
            sh for sh in slide.shapes if str(sh.shape_id) == key).text_frame  # fmt: skip
        want = _frame_text(tf).count(op["find"])
        if _replace_in_frame(tf, op["find"], op["replace"]) != want:
            return False
    prs.save(str(dst))
    return True


def pptx_tasks(files: list[Path], root: Path, out_files: Path, per_file: int, stats: collections.Counter):
    from pptx import Presentation

    for f in files:
        rel = f.relative_to(root).as_posix()
        if f.suffix.lower() != ".pptx":
            stats["pptx_not_plain_pptx"] += 1
            continue
        try:
            els = deck_elements(Presentation(str(f)))
        except Exception:  # noqa: BLE001
            stats["pptx_unreadable"] += 1
            continue
        view = deck_view(els)
        if view is None:
            stats["pptx_too_long"] += 1
            continue
        rng = random.Random(_h(rel, "pptx"))
        made = 0
        for gen in PPTX_TASKS:
            if made >= per_file:
                break
            got = gen(els, rng)
            if not got:
                stats[f"pptx_no_{gen.__name__}"] += 1
                continue
            kind, ins, ops = got
            tid = f"sinabis-pptx-{f.stem}-{kind}"
            dst = out_files / f"{tid}.after.pptx"
            want = {e["id"]: e["text"] for e in els}
            for op in expand_deck(els, ops):
                want[op["element"]] = want[op["element"]].replace(op["find"], op["replace"])
            ok = apply_pptx(f, dst, ops) and {e["id"]: e["text"] for e in deck_elements(Presentation(str(dst)))} == want
            if not ok:
                stats["pptx_file_mismatch"] += 1
                dst.unlink(missing_ok=True)
                continue
            made += 1
            stats[f"pptx_{kind}"] += 1
            changed = {op["element"] for op in expand_deck(els, ops)}
            yield {"id": tid, "kind": "pptx", "task": kind, "lang": "fr", "split": split_of(rel),
                   "file": {"corpus": "sinabis-group/sinabis-100k-synthetic-pptx", "path": rel, "sha256": sha256(f)},
                   "after_file": {"path": dst.name, "sha256": sha256(dst)}, "instruction": ins, "ops": ops,
                   "expect": {"elements": {k: want[k] for k in sorted(changed)}}, "view": view}  # fmt: skip


# ------------------------------------------------------------------ the thin adapter


def to_sft(task: dict) -> dict:
    """A neutral task -> one SFT record in Bird's syntax (see the module docstring)."""
    if task["kind"] == "xlsx":
        from birds.harness.workbook import planner

        msgs = planner.messages(task["view"], task["instruction"], lang=task["lang"])
        plan = {"intent": "edit", "query": None, "patch": {"title": task["instruction"][:60].rstrip(" .,;:"),
                "ops": to_bird_ops(task["ops"])}, "explain": None, "chart": "none"}  # fmt: skip
        msgs.append({"role": "assistant", "content": json.dumps(plan, ensure_ascii=False, separators=(",", ":"))})
        return {"id": task["id"], "lang": task["lang"], "task": f"sheet_edit_{task['task']}", "thinking": False,
                "messages": msgs, "template": "workbook_planner"}  # fmt: skip
    tool = DOC_TOOL if task["kind"] == "docx" else DECK_TOOL
    what = "Document ouvert (blocs)" if task["kind"] == "docx" else "Présentation ouverte (éléments)"
    user = f"{task['instruction']}\n\n{what} :\n{task['view']}"
    call = {"type": "function", "function": {"name": tool["function"]["name"], "arguments": {"ops": task["ops"]}}}
    return {"id": task["id"], "lang": task["lang"], "task": f"{task['kind']}_edit_{task['task']}", "thinking": False,
            "tools": [tool], "messages": [{"role": "user", "content": user},
                                          {"role": "assistant", "content": "", "tool_calls": [call]}],
            "template": f"office_edit_{task['kind']}"}  # fmt: skip


# ------------------------------------------------------------------ CLI


def _files(d: str, ext: str) -> list[Path]:
    return sorted(Path(d).rglob(f"*{ext}")) if d else []


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--docx", default="", help="directory of Sinabis .docx files")
    ap.add_argument("--xlsx", default="", help="directory of Sinabis .xlsx files")
    ap.add_argument("--pptx", default="", help="directory of Sinabis .pptx files")
    ap.add_argument("--per-file", type=int, default=2, help="tasks per source file (different operations)")
    C.add_cli(ap)
    a = ap.parse_args(argv)
    out = Path(a.out)
    files_dir = out / "office_edits_files"
    if files_dir.exists():
        shutil.rmtree(files_dir)
    files_dir.mkdir(parents=True)
    stats: collections.Counter = collections.Counter()
    tasks = []
    if a.docx:
        tasks += list(docx_tasks(_files(a.docx, ".docx"), Path(a.docx), files_dir, a.per_file, stats))
    if a.xlsx:
        tasks += list(xlsx_tasks(_files(a.xlsx, ".xlsx") + _files(a.xlsx, ".xlsm"), Path(a.xlsx), a.per_file, stats))
    if a.pptx:
        tasks += list(pptx_tasks(_files(a.pptx, ".pptx"), Path(a.pptx), files_dir, a.per_file, stats))
    for split in ("train", "eval"):
        with (out / f"office_edits_tasks_{split}.jsonl").open("w", encoding="utf-8") as fh:
            for t in tasks:
                if t["split"] == split:
                    fh.write(json.dumps(t, ensure_ascii=False, default=str) + "\n")
    train = [to_sft(t) for t in tasks if t["split"] == "train"]
    policy = C.M.Policy(check_lang=False)  # the labels are JSON / tool calls: no prose to check the language of
    man = C.run(a, "office_edits_sft", PROV, iter(train), policy=policy, extra={
        "tasks": dict(collections.Counter(f"{t['kind']}:{t['task']}:{t['split']}" for t in tasks)),
        "build_stats": dict(stats), "engine_refusals": REFUSALS, "eval_share_percent": EVAL_SHARE})  # fmt: skip
    print(
        json.dumps({k: man[k] for k in ("kept", "rejected", "audit", "tokens", "tasks")}, ensure_ascii=False, indent=1)
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
