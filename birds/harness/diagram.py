"""Bird's diagrams (make_diagram): Mermaid code read, checked and drawn by the harness.

The model writes Mermaid (the syntax every assistant and wiki knows); nothing it writes reaches the page as code.
``parse`` reads a closed subset into a plain model (flowchart / graph, sequenceDiagram, gantt, mindmap; an org chart
is a top-down flowchart), drops what could act (``click`` links, ``%%{init}%%`` directives, styles, HTML in labels),
and bounds every size. ``to_code`` writes the model back as canonical Mermaid (what the card copies and the next edit
starts from), ``render`` lays it out as a tree of whitelisted SVG nodes themed by CSS classes (light and dark in the
page, light colours inside the downloaded file only), ``outline`` describes it for screen readers. No library, no
network: the browser never runs Mermaid (the CSP keeps ``style-src 'self'``).

Pure functions, no I/O.
"""

from __future__ import annotations

import json
import math
import re
import unicodedata
from datetime import date, timedelta

KINDS = ("flowchart", "sequence", "gantt", "mindmap")
SHOWN_KINDS = ("flowchart", "orgchart", "sequence", "gantt", "mindmap")  # what the router names (orgchart: TD tree)
MAX_CODE = 6000
MAX_LINES = 220
MAX_LABEL = 80
MAX_NODES = 60
MAX_EDGES = 120
MAX_PARTICIPANTS = 10
MAX_EVENTS = 70
MAX_TASKS = 40
MAX_MIND = 60
MAX_DEPTH = 6
MAX_VERSIONS = 12
MAX_BYTES = 39_500  # the card, earlier versions included (birds/web/widgets.py MAX_DIAGRAM_BYTES)

SOURCE = {
    "fr": {"label": "Schéma dessiné par Bird (syntaxe Mermaid)", "license": "Libre réutilisation",
           "syntax": "Syntaxe Mermaid — licence MIT (mermaid.js.org)"},
    "en": {"label": "Diagram drawn by Bird (Mermaid syntax)", "license": "Free to reuse",
           "syntax": "Mermaid syntax — MIT licence (mermaid.js.org)"},
}  # fmt: skip

KIND_NAMES = {
    "fr": {"flowchart": "Logigramme", "orgchart": "Organigramme", "sequence": "Diagramme de séquence",
           "gantt": "Diagramme de Gantt", "mindmap": "Carte mentale"},
    "en": {"flowchart": "Flowchart", "orgchart": "Org chart", "sequence": "Sequence diagram",
           "gantt": "Gantt chart", "mindmap": "Mind map"},
}  # fmt: skip


class DiagramError(ValueError):
    """Code that is not a diagram this reader draws; ``str(e)`` says why in plain words (English, for the model)."""


def fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or "").replace("’", "'"))
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


# ---------------------------------------------------------------- labels: plain text only

_TAG = re.compile(r"<[^>]{0,200}>")
_ENT = {"&quot;": '"', "&amp;": "&", "&lt;": "<", "&gt;": ">", "&#39;": "'", "&nbsp;": " "}
_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f​-‏‪-‮⁦-⁩]")


def clean_label(text: str, limit: int = MAX_LABEL) -> str:
    """Plain text of a Mermaid label: quotes around it, <br> as a space, any other markup and entity out."""
    s = str(text or "")
    s = re.sub(r"<br\s*/?>", " ", s, flags=re.I)
    s = _TAG.sub("", s)
    for k, v in _ENT.items():
        s = s.replace(k, v)
    s = re.sub(r"&#?\w{1,8};", "", s)
    s = _CTRL.sub("", s)
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'`":
        s = s[1:-1]
    s = s.replace("`", "")
    s = " ".join(s.split())
    return s[:limit].rstrip()


def _safe_id(raw: str) -> str:
    s = re.sub(r"[^\w.-]", "", raw, flags=re.UNICODE)[:40]
    return s


# ---------------------------------------------------------------- reading the code

_FENCE = re.compile(r"```\s*(?:mermaid|mmd)?\s*\n(.*?)```", re.S | re.I)
_HEADERS = re.compile(r"^\s*(flowchart|graph|sequenceDiagram|gantt|mindmap)\b", re.I | re.M)


def extract_code(text: str) -> str:
    """Mermaid code the user pasted in the message (a ```mermaid fence, or a message that starts with a header);
    '' when there is none."""
    t = str(text or "")
    m = _FENCE.search(t)
    if m and _HEADERS.search(m.group(1)):
        return m.group(1).strip()
    m = _HEADERS.search(t)
    if m and len(t[m.start():].splitlines()) >= 2:
        return t[m.start():].strip()
    return ""


def _lines(code: str) -> list[str]:
    code = str(code or "")
    if len(code) > MAX_CODE:
        raise DiagramError(f"the code is longer than {MAX_CODE} characters")
    code = re.sub(r"%%\{.*?\}%%", "", code, flags=re.S)  # init directives: themes, security levels: never read
    out = []
    for raw in code.replace("\r", "").split("\n"):
        s = raw.rstrip()
        if not s.strip() or s.strip().startswith("%%"):
            continue
        out.append(s)
    if len(out) > MAX_LINES:
        raise DiagramError(f"more than {MAX_LINES} lines")
    if not out:
        raise DiagramError("empty code")
    return out


def parse(code: str) -> tuple[dict, list[str]]:
    """(model, notes) for Mermaid ``code``; raises DiagramError when it is not a diagram drawn here. Notes name what
    was left out (links, styles) in short English words the card translates."""
    lines = _lines(code)
    head = lines[0].strip()
    title = ""
    if head.startswith("---"):  # a front-matter block: only its title is kept
        end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
        if end is None:
            raise DiagramError("an unclosed front-matter block")
        for ln in lines[1:end]:
            m = re.match(r"\s*title\s*:\s*(.+)$", ln)
            if m:
                title = clean_label(m.group(1))
        lines = lines[end + 1:]
        if not lines:
            raise DiagramError("no diagram after the front matter")
        head = lines[0].strip()
    word = head.split()[0].lower() if head.split() else ""
    if word in ("flowchart", "graph"):
        model, notes = _parse_flow(lines)
    elif word == "sequencediagram":
        model, notes = _parse_sequence(lines)
    elif word == "gantt":
        model, notes = _parse_gantt(lines)
    elif word == "mindmap":
        model, notes = _parse_mindmap(lines)
    else:
        raise DiagramError("the first line must be flowchart, graph, sequenceDiagram, gantt or mindmap "
                           f"(got « {head[:30]} »)")  # fmt: skip
    if title and not model.get("title"):
        model["title"] = title
    return model, notes


# ---- flowchart

_SHAPES = (
    ("(((", ")))", "circle"),
    ("((", "))", "circle"),
    ("([", "])", "stadium"),
    ("[[", "]]", "subroutine"),
    ("[(", ")]", "db"),
    ("{{", "}}", "hexagon"),
    ("[/", "/]", "para"),
    ("[\\", "\\]", "para"),
    ("[/", "\\]", "trap"),
    ("[", "]", "rect"),
    ("(", ")", "round"),
    ("{", "}", "diamond"),
    (">", "]", "flag"),
)
SHAPE_OPEN = {s: (o, c) for o, c, s in reversed(_SHAPES)}
SHAPE_OPEN["circle"] = ("((", "))")
SHAPE_OPEN["para"] = ("[/", "/]")
_ID = r"[A-Za-z0-9_À-ɏ][\w.À-ɏ-]{0,39}"
# an edge: -->, ---, -.->, -.-, ==>, ===, --o, --x, <-->, with a label as |text| or « -- text --> »
_EDGE = re.compile(
    r"\s*(?P<op2><?(?:--|==|-\.)\s(?P<l2>[^-=.>|]{1,120}?)\s(?:-{2,}|={2,}|\.-+)(?:>|o|x)?)\s*(?:\|(?P<l3>[^|]{0,120})\|)?\s*"
    r"|\s*(?P<op><?(?:-{2,}|={2,}|-\.+-?)(?:>|o|x)?)\s*(?:\|(?P<l1>[^|]{0,120})\|)?\s*"
)  # fmt: skip
_DIRS = {"TD": "TD", "TB": "TD", "BT": "BT", "LR": "LR", "RL": "RL"}


def _node_token(s: str, pos: int) -> tuple[dict | None, int]:
    """One node at s[pos:]: ``A``, ``A[Texte]``, ``B{Question ?}``, ``C(("Rond"))``. (node, end) or (None, pos)."""
    m = re.compile(_ID).match(s, pos)
    if not m:
        return None, pos
    nid = _safe_id(m.group(0))
    i = m.end()
    for o, c, shape in _SHAPES:
        if s.startswith(o, i):
            j = s.find(c, i + len(o)) if o not in ("[/", "[\\") else -1
            if o in ("[/", "[\\"):
                for cc in ("/]", "\\]"):
                    k = s.find(cc, i + len(o))
                    if k != -1 and (j == -1 or k < j):
                        j, c = k, cc
                shape = "para" if (o, c) in (("[/", "/]"), ("[\\", "\\]")) else "trap"
            if o in ("(((", "((") and j != -1:
                pass
            if j == -1:
                return None, pos
            # a label in quotes may hold the closing characters: read to the closing quote first
            inner_start = i + len(o)
            if s.startswith('"', inner_start):
                q = s.find('"', inner_start + 1)
                if q != -1:
                    j2 = s.find(c, q + 1)
                    if j2 != -1:
                        j = j2
            label = clean_label(s[inner_start:j])
            return {"id": nid, "label": label or nid, "shape": shape}, j + len(c)
    return {"id": nid, "label": None, "shape": None}, i


def _parse_flow(lines: list[str]) -> tuple[dict, list[str]]:
    head = lines[0].split()
    direction = _DIRS.get(head[1].upper(), "TD") if len(head) > 1 else "TD"
    nodes: dict[str, dict] = {}
    order: list[str] = []
    edges: list[dict] = []
    groups: list[dict] = []
    notes: list[str] = []
    stack: list[dict] = []

    def add(n: dict) -> str:
        nid = n["id"]
        if nid not in nodes:
            if len(nodes) >= MAX_NODES:
                raise DiagramError(f"more than {MAX_NODES} boxes")
            nodes[nid] = {"id": nid, "label": n["label"] or nid, "shape": n["shape"] or "rect"}
            order.append(nid)
            if stack:
                stack[-1]["nodes"].append(nid)
        elif n["label"] is not None:
            nodes[nid]["label"], nodes[nid]["shape"] = n["label"], n["shape"] or nodes[nid]["shape"]
        return nid

    for raw in lines[1:]:
        s = raw.strip().rstrip(";")
        low = s.lower()
        if re.match(r"(?:click|href|callback)\b", low):
            notes.append("links")
            continue
        if re.match(r"(?:style|classdef|class|linkstyle)\b", low) or ":::" in s:
            if not re.match(r"(?:style|classdef|class|linkstyle)\b", low):
                s = re.sub(r":::[\w-]+", "", s)
            else:
                notes.append("styles")
                continue
        if re.match(r"direction\s+\w+$", low):
            continue
        m = re.match(r"subgraph\s+(.+)$", s, re.I)
        if m:
            if len(stack) >= 1 or len(groups) >= 8:
                notes.append("groups")
                stack.append({"skip": True, "nodes": stack[-1]["nodes"] if stack else []})
                continue
            body = m.group(1).strip()
            g = re.match(r"(" + _ID + r")\s*\[(.+)\]$", body)
            label = clean_label(g.group(2)) if g else clean_label(body)
            grp = {"label": label, "nodes": []}
            groups.append(grp)
            stack.append(grp)
            continue
        if low == "end":
            if stack:
                stack.pop()
            continue
        # « A --> B; B --> C »: a « ; » ends a statement, never inside a label (« "Gras &amp; net" »)
        for stmt in re.split(r';(?=(?:[^"]*"[^"]*")*[^"]*$)(?![^\[\]{}()]*[\]})])', s):
            _flow_statement(stmt.strip(), add, edges, notes)
    if not nodes:
        raise DiagramError("no box found (write e.g. A[Début] --> B[Fin])")
    out_groups = [{"label": g["label"], "nodes": [n for n in g["nodes"] if n in nodes]}
                  for g in groups if not g.get("skip") and g["nodes"]]  # fmt: skip
    return {"kind": "flowchart", "dir": direction, "nodes": [nodes[i] for i in order], "edges": edges,
            "groups": out_groups}, sorted(set(notes))  # fmt: skip


def _flow_statement(s: str, add, edges: list, notes: list) -> None:
    if not s:
        return
    pos = 0
    left: list[str] = []
    while True:  # « A & B »
        n, end = _node_token(s, pos)
        if n is None:
            if not left:
                raise DiagramError(f"cannot read « {s[:40]} »")
            break
        left.append(add(n))
        pos = end
        m = re.compile(r"\s*&\s*").match(s, pos)
        if m:
            pos = m.end()
            continue
        break
    while pos < len(s):
        m = _EDGE.match(s, pos)
        if not m or m.end() == pos:
            rest = s[pos:].strip()
            if rest.startswith(":::"):
                return
            raise DiagramError(f"cannot read « {s[pos:pos + 40].strip()} »")
        op = m.group("op") or m.group("op2") or ""
        label = clean_label(m.group("l1") or m.group("l2") or m.group("l3") or "")
        style = "thick" if "=" in op else "dotted" if "." in op else "solid"
        arrow = op.rstrip().endswith((">", "o", "x"))
        both = op.lstrip().startswith("<")
        pos = m.end()
        right: list[str] = []
        while True:
            n, end = _node_token(s, pos)
            if n is None:
                raise DiagramError(f"an arrow without a box after it in « {s[:40]} »")
            right.append(add(n))
            pos = end
            m2 = re.compile(r"\s*&\s*").match(s, pos)
            if m2:
                pos = m2.end()
                continue
            break
        for a in left:
            for b in right:
                if len(edges) >= MAX_EDGES:
                    raise DiagramError(f"more than {MAX_EDGES} arrows")
                e = {"a": a, "b": b, "label": label, "style": style, "arrow": arrow}
                if both:
                    e["both"] = True
                edges.append(e)
        left = right


# ---- sequence

_MSG = re.compile(
    r"^(?P<a>[^-+<>:]{1,60}?)\s*(?P<op>-{1,2}>>|-{1,2}>|-{1,2}x|-{1,2}\))\s*(?P<act>[+-]?)\s*(?P<b>[^:]{1,60}?)\s*:\s*(?P<t>.*)$"
)
_BLOCKS = ("loop", "alt", "opt", "par", "critical", "break", "rect")


def _parse_sequence(lines: list[str]) -> tuple[dict, list[str]]:
    parts: dict[str, dict] = {}
    order: list[str] = []
    events: list[dict] = []
    notes: list[str] = []
    depth = 0
    title = ""

    def part(name: str, label: str = "", actor: bool = False) -> str:
        pid = _safe_id(name.strip())
        if not pid:
            raise DiagramError(f"a participant without a name in « {name[:30]} »")
        if pid not in parts:
            if len(parts) >= MAX_PARTICIPANTS:
                raise DiagramError(f"more than {MAX_PARTICIPANTS} participants")
            parts[pid] = {"id": pid, "label": clean_label(label) or clean_label(name) or pid, "actor": actor}
            order.append(pid)
        elif label:
            parts[pid]["label"] = clean_label(label)
        return pid

    for raw in lines[1:]:
        s = raw.strip().rstrip(";")
        low = s.lower()
        if len(events) >= MAX_EVENTS:
            raise DiagramError(f"more than {MAX_EVENTS} messages")
        m = re.match(r"(participant|actor)\s+(.+?)(?:\s+as\s+(.+))?$", s, re.I)
        if m:
            part(m.group(2), m.group(3) or "", m.group(1).lower() == "actor")
            continue
        m = re.match(r"title\s*:?\s*(.+)$", s, re.I)
        if m:
            title = clean_label(m.group(1))
            continue
        if re.match(r"(?:autonumber|activate|deactivate|create|destroy|box|link|links|properties|details)\b", low):
            if low.startswith(("link", "properties", "details")):
                notes.append("links")
            continue
        m = re.match(r"note\s+(left of|right of|over)\s+([^:]+):\s*(.*)$", s, re.I)
        if m:
            who = [part(x) for x in m.group(2).split(",")[:2] if x.strip()]
            events.append({"t": "note", "pos": m.group(1).lower().split()[0], "over": who,
                           "text": clean_label(m.group(3), 120)})  # fmt: skip
            continue
        m = re.match(r"(" + "|".join(_BLOCKS) + r")\b\s*(.*)$", s, re.I)
        if m:
            depth += 1
            if depth > 4:
                raise DiagramError("blocks nested more than 4 deep")
            label = "" if m.group(1).lower() == "rect" else clean_label(m.group(2), 60)
            events.append({"t": "block", "op": m.group(1).lower(), "label": label})
            continue
        m = re.match(r"(else|and|option)\b\s*(.*)$", s, re.I)
        if m:
            if depth:
                events.append({"t": "else", "label": clean_label(m.group(2), 60)})
            continue
        if low == "end":
            if depth:
                depth -= 1
                events.append({"t": "end"})
            continue
        m = _MSG.match(s)
        if m:
            op = m.group("op")
            a, b = part(m.group("a")), part(m.group("b"))
            events.append({"t": "msg", "a": a, "b": b, "text": clean_label(m.group("t"), 100),
                           "style": "dotted" if op.startswith("--") else "solid",
                           "head": "cross" if op.endswith("x") else "async" if op.endswith(")") else
                           "arrow" if op.endswith(">>") else "open"})  # fmt: skip
            continue
        raise DiagramError(f"cannot read « {s[:40]} »")
    while depth:
        events.append({"t": "end"})
        depth -= 1
    if not order or not any(e["t"] == "msg" for e in events):
        raise DiagramError("no message found (write e.g. Client->>Serveur: Demande)")
    return {"kind": "sequence", "title": title, "participants": [parts[p] for p in order], "events": events}, notes


# ---- gantt

_DUR = re.compile(r"^(\d{1,3}(?:\.\d)?)\s*(d|w|h|j|s)$", re.I)


def _date(s: str) -> date | None:
    try:
        return date.fromisoformat(s.strip())
    except ValueError:
        return None


def _parse_gantt(lines: list[str]) -> tuple[dict, list[str]]:
    title = ""
    sections: list[dict] = []
    by_id: dict[str, dict] = {}
    notes: list[str] = []
    prev_end: date | None = None
    count = 0
    for raw in lines[1:]:
        s = raw.strip()
        low = s.lower()
        m = re.match(r"title\s+(.+)$", s, re.I)
        if m:
            title = clean_label(m.group(1))
            continue
        m = re.match(r"dateformat\s+(\S+)", s, re.I)
        if m:
            if m.group(1).upper() != "YYYY-MM-DD":
                raise DiagramError("only dateFormat YYYY-MM-DD is read")
            continue
        if re.match(r"(?:axisformat|tickinterval|excludes|includes|todaymarker|weekday|displaymode|inclusiveenddates|"
                    r"topaxis)\b", low):  # fmt: skip
            continue
        if re.match(r"click\b", low):
            notes.append("links")
            continue
        m = re.match(r"section\s+(.+)$", s, re.I)
        if m:
            sections.append({"name": clean_label(m.group(1), 50), "tasks": []})
            continue
        m = re.match(r"(.+?)\s*:\s*(.*)$", s)
        if not m:
            raise DiagramError(f"cannot read « {s[:40]} »")
        count += 1
        if count > MAX_TASKS:
            raise DiagramError(f"more than {MAX_TASKS} tasks")
        name = clean_label(m.group(1), 60)
        bits = [b.strip() for b in m.group(2).split(",") if b.strip()]
        status, tid, start, end = [], "", None, None
        dur: float | None = None
        for b in bits:
            bl = b.lower()
            if bl in ("done", "active", "crit", "milestone"):
                status.append(bl)
            elif bl.startswith("after "):
                refs = [by_id.get(_safe_id(r)) for r in b[6:].split()]
                ends = [date.fromisoformat(r["end"]) for r in refs if r]
                if not ends:
                    raise DiagramError(f"« {b} » names no task written before it")
                start = max(ends)
            elif bl.startswith("until "):
                ref = by_id.get(_safe_id(b[6:].strip()))
                if not ref:
                    raise DiagramError(f"« {b} » names no task written before it")
                end = date.fromisoformat(ref["start"])
            elif _date(b):
                if start is None:
                    start = _date(b)
                else:
                    end = _date(b)
            elif _DUR.match(b):
                n, unit = _DUR.match(b).groups()
                n = float(n)
                dur = n * 7 if unit.lower() in ("w", "s") else n / 24 if unit.lower() == "h" else n
            elif re.fullmatch(r"[A-Za-z_][\w-]{0,30}", b):
                tid = b
            else:
                raise DiagramError(f"cannot read « {b[:30]} » in a task")
        if start is None:
            start = prev_end
        if start is None:
            raise DiagramError(f"the first task « {name} » needs a start date (YYYY-MM-DD)")
        milestone = "milestone" in status
        if end is None:
            days = 0 if milestone and dur is None else (dur if dur is not None else 1)
            if days > 3660:
                raise DiagramError("a task longer than ten years")
            end = start + timedelta(days=math.ceil(days))
        if end < start:
            raise DiagramError(f"the task « {name} » ends before it starts")
        if (end - start).days > 3660:
            raise DiagramError("a task longer than ten years")
        task = {"id": tid, "name": name or tid or "?", "start": start.isoformat(), "end": end.isoformat(),
                "status": [x for x in status if x != "milestone"], "milestone": milestone}  # fmt: skip
        if tid:
            by_id[tid] = task
        if not sections:
            sections.append({"name": "", "tasks": []})
        sections[-1]["tasks"].append(task)
        prev_end = end
    sections = [sec for sec in sections if sec["tasks"]]
    if not sections:
        raise DiagramError("no task found (write e.g. Cadrage :a1, 2027-01-04, 5d)")
    first = min(date.fromisoformat(t["start"]) for sec in sections for t in sec["tasks"])
    last = max(date.fromisoformat(t["end"]) for sec in sections for t in sec["tasks"])
    if (last - first).days > 3660:
        raise DiagramError("a plan longer than ten years")
    return {"kind": "gantt", "title": title, "sections": sections}, notes


# ---- mind map

_MIND_SHAPES = (("((", "))", "circle"), ("))", "((", "bang"), (")", "(", "cloud"), ("{{", "}}", "hexagon"),
                ("(", ")", "round"), ("[", "]", "rect"))  # fmt: skip


def _mind_label(s: str) -> tuple[str, str]:
    s = re.sub(r"::icon\([^)]*\)", "", s).strip()
    s = re.sub(r":::[\w -]+$", "", s).strip()
    m = re.match(r"(" + _ID + r")?\s*(.*)$", s)
    rest = (m.group(2) if m else s).strip()
    for o, c, shape in _MIND_SHAPES:
        if rest.startswith(o) and rest.endswith(c) and len(rest) >= len(o) + len(c):
            return clean_label(rest[len(o):len(rest) - len(c)], 60), shape
    return clean_label(s, 60), "plain"


def _parse_mindmap(lines: list[str]) -> tuple[dict, list[str]]:
    rows = []
    for raw in lines[1:]:
        if re.match(r"\s*::icon\(", raw):
            continue
        indent = len(raw.replace("\t", "    ")) - len(raw.replace("\t", "    ").lstrip())
        label, shape = _mind_label(raw.strip())
        if label:
            rows.append((indent, label, shape))
    if not rows:
        raise DiagramError("no idea found under mindmap")
    if len(rows) > MAX_MIND:
        raise DiagramError(f"more than {MAX_MIND} ideas")
    root = {"label": rows[0][1], "shape": rows[0][2], "children": []}
    stack = [(rows[0][0], root)]
    for indent, label, shape in rows[1:]:
        while len(stack) > 1 and indent <= stack[-1][0]:
            stack.pop()
        if indent <= stack[0][0]:
            indent = stack[0][0] + 1  # a second root: under the first one
        if len(stack) > MAX_DEPTH:
            raise DiagramError(f"ideas nested more than {MAX_DEPTH} deep")
        node = {"label": label, "shape": shape, "children": []}
        stack[-1][1]["children"].append(node)
        stack.append((indent, node))
    return {"kind": "mindmap", "root": root}, []


# ---------------------------------------------------------------- the code written back

def _q(label: str) -> str:
    return '"' + label.replace('"', "'") + '"'


def to_code(model: dict) -> str:
    """Canonical Mermaid of a model (what the card copies and the next edit starts from)."""
    k = model["kind"]
    out: list[str] = []
    if k == "flowchart":
        out.append(f"flowchart {model.get('dir') or 'TD'}")
        in_group = {n for g in model.get("groups", []) for n in g["nodes"]}
        nodes = {n["id"]: n for n in model["nodes"]}

        def decl(n: dict) -> str:
            o, c = SHAPE_OPEN.get(n["shape"], ("[", "]"))
            return f"{n['id']}{o}{_q(n['label'])}{c}"

        for g in model.get("groups", []):
            out.append(f"  subgraph {_q(g['label'])}")
            out += [f"    {decl(nodes[n])}" for n in g["nodes"] if n in nodes]
            out.append("  end")
        out += [f"  {decl(n)}" for n in model["nodes"] if n["id"] not in in_group]
        for e in model["edges"]:
            op = {"solid": "--", "dotted": "-.-", "thick": "=="}[e["style"]]
            if e["arrow"]:
                op = {"solid": "-->", "dotted": "-.->", "thick": "==>"}[e["style"]]
            elif e["style"] == "solid":
                op = "---"
            elif e["style"] == "thick":
                op = "==="
            if e.get("both"):
                op = "<" + op
            lab = f"|{_q(e['label'])}|" if e.get("label") else ""
            out.append(f"  {e['a']} {op}{lab} {e['b']}")
    elif k == "sequence":
        out.append("sequenceDiagram")
        if model.get("title"):
            out.append(f"  title {model['title']}")
        for p in model["participants"]:
            out.append(f"  {'actor' if p['actor'] else 'participant'} {p['id']} as {p['label']}")
        ind = 1
        for e in model["events"]:
            if e["t"] == "msg":
                op = {"arrow": ">>", "open": ">", "cross": "x", "async": ")"}[e["head"]]
                op = ("--" if e["style"] == "dotted" else "-") + op
                out.append("  " * ind + f"{e['a']}{op}{e['b']}: {e['text']}")
            elif e["t"] == "note":
                pos = {"left": "left of", "right": "right of", "over": "over"}[e["pos"]]
                out.append("  " * ind + f"Note {pos} {','.join(e['over'])}: {e['text']}")
            elif e["t"] == "block":
                out.append("  " * ind + f"{e['op']} {e['label']}".rstrip())
                ind += 1
            elif e["t"] == "else":
                out.append("  " * (ind - 1) + f"else {e['label']}".rstrip())
            elif e["t"] == "end":
                ind = max(1, ind - 1)
                out.append("  " * ind + "end")
    elif k == "gantt":
        out += ["gantt", "  dateFormat YYYY-MM-DD"]
        if model.get("title"):
            out.insert(1, f"  title {model['title']}")
        for sec in model["sections"]:
            if sec["name"]:
                out.append(f"  section {sec['name']}")
            for t in sec["tasks"]:
                bits = list(t["status"]) + (["milestone"] if t["milestone"] else [])
                if t["id"]:
                    bits.append(t["id"])
                bits.append(t["start"])
                bits.append(t["end"] if not t["milestone"] else "0d")
                out.append(f"    {t['name'].replace(':', ' ')} :{', '.join(bits)}")
    elif k == "mindmap":
        out.append("mindmap")

        def walk(n: dict, depth: int) -> None:
            o, c = {"circle": ("((", "))"), "round": ("(", ")"), "rect": ("[", "]"), "hexagon": ("{{", "}}"),
                    "cloud": (")", "("), "bang": ("))", "((")}.get(n["shape"], ("", ""))  # fmt: skip
            label = n["label"].replace("(", "").replace(")", "").replace("[", "").replace("]", "") if o else n["label"]
            if depth == 0 and not o:
                o, c = "((", "))"
            out.append("  " * (depth + 1) + (f"root{o}{label}{c}" if depth == 0 else f"{o}{label}{c}"))
            for ch in n["children"]:
                walk(ch, depth + 1)

        walk(model["root"], 0)
    return "\n".join(out)


# ---------------------------------------------------------------- layout and SVG nodes

FONT = 13
CHAR_W = 7.0  # average width of a character at 13 px (Inter / system UI): labels are measured with it
LINE_H = 17


def wrap(text: str, width: int = 22, max_lines: int = 4) -> list[str]:
    words = str(text or "").split()
    lines: list[str] = []
    cur = ""
    for w in words:
        while len(w) > width:  # a very long word is cut
            if cur:
                lines.append(cur)
                cur = ""
            lines.append(w[:width])
            w = w[width:]
        if not cur:
            cur = w
        elif len(cur) + 1 + len(w) <= width:
            cur += " " + w
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1][: max(1, width - 1)].rstrip() + "…"
    return lines or [""]


def _n(x: float) -> str:
    return f"{x:.1f}".rstrip("0").rstrip(".")


def _text(lines: list[str], cx: float, cy: float, cls: str = "dg-t", anchor: str = "middle") -> list:
    top = cy - (len(lines) - 1) * LINE_H / 2 + FONT * 0.35
    return [["text", {"class": cls, "x": _n(cx), "y": _n(top + i * LINE_H), "text-anchor": anchor}, ln]
            for i, ln in enumerate(lines)]  # fmt: skip


def _arrow_head(x1: float, y1: float, x2: float, y2: float, cls: str = "dg-arrow", size: float = 9.0) -> list:
    ang = math.atan2(y2 - y1, x2 - x1)
    a1, a2 = ang + math.pi - 0.42, ang + math.pi + 0.42
    pts = [(x2, y2), (x2 + size * math.cos(a1), y2 + size * math.sin(a1)), (x2 + size * math.cos(a2),
                                                                             y2 + size * math.sin(a2))]
    return ["polygon", {"class": cls, "points": " ".join(f"{_n(a)},{_n(b)}" for a, b in pts)}]


def _box_edge(cx: float, cy: float, w: float, h: float, tx: float, ty: float, shape: str = "rect") -> tuple:
    """The point where the segment from the box's centre toward (tx, ty) leaves the box."""
    dx, dy = tx - cx, ty - cy
    if dx == 0 and dy == 0:
        return cx, cy
    if shape == "diamond":
        t = 1 / (abs(dx) / (w / 2) + abs(dy) / (h / 2))
    elif shape == "circle":
        r = max(w, h) / 2
        t = r / math.hypot(dx, dy)
    else:
        t = min((w / 2) / abs(dx) if dx else math.inf, (h / 2) / abs(dy) if dy else math.inf)
    return cx + dx * t, cy + dy * t


def _shape(shape: str, x: float, y: float, w: float, h: float, cls: str) -> list:
    cx, cy = x + w / 2, y + h / 2
    if shape == "diamond":
        return ["polygon", {"class": cls, "points": f"{_n(cx)},{_n(y)} {_n(x + w)},{_n(cy)} {_n(cx)},{_n(y + h)} "
                                                     f"{_n(x)},{_n(cy)}"}]  # fmt: skip
    if shape == "circle":
        return ["circle", {"class": cls, "cx": _n(cx), "cy": _n(cy), "r": _n(max(w, h) / 2)}]
    if shape == "hexagon":
        d = min(16, w / 4)
        return ["polygon", {"class": cls, "points": f"{_n(x + d)},{_n(y)} {_n(x + w - d)},{_n(y)} {_n(x + w)},{_n(cy)} "
                                                     f"{_n(x + w - d)},{_n(y + h)} {_n(x + d)},{_n(y + h)} {_n(x)},{_n(cy)}"}]  # fmt: skip
    if shape in ("para", "trap"):
        d = min(14, w / 5)
        pts = (f"{_n(x + d)},{_n(y)} {_n(x + w)},{_n(y)} {_n(x + w - d)},{_n(y + h)} {_n(x)},{_n(y + h)}"
               if shape == "para" else
               f"{_n(x + d)},{_n(y)} {_n(x + w - d)},{_n(y)} {_n(x + w)},{_n(y + h)} {_n(x)},{_n(y + h)}")  # fmt: skip
        return ["polygon", {"class": cls, "points": pts}]
    if shape == "flag":
        d = min(14, w / 5)
        return ["polygon", {"class": cls, "points": f"{_n(x)},{_n(y)} {_n(x + w)},{_n(y)} {_n(x + w)},{_n(y + h)} "
                                                     f"{_n(x)},{_n(y + h)} {_n(x + d)},{_n(cy)}"}]  # fmt: skip
    if shape == "db":
        ry = 7
        d = (f"M{_n(x)},{_n(y + ry)} A{_n(w / 2)},{ry} 0 0 1 {_n(x + w)},{_n(y + ry)} V{_n(y + h - ry)} "
             f"A{_n(w / 2)},{ry} 0 0 1 {_n(x)},{_n(y + h - ry)} Z M{_n(x)},{_n(y + ry)} "
             f"A{_n(w / 2)},{ry} 0 0 0 {_n(x + w)},{_n(y + ry)}")
        return ["path", {"class": cls, "d": d}]
    rx = {"round": 12, "stadium": h / 2}.get(shape, 6)
    node = ["rect", {"class": cls, "x": _n(x), "y": _n(y), "width": _n(w), "height": _n(h), "rx": _n(rx)}]
    if shape == "subroutine":
        return ["g", {}, node, ["line", {"class": "dg-sub", "x1": _n(x + 8), "y1": _n(y), "x2": _n(x + 8),
                                         "y2": _n(y + h)}],
                ["line", {"class": "dg-sub", "x1": _n(x + w - 8), "y1": _n(y), "x2": _n(x + w - 8), "y2": _n(y + h)}]]
    return node


def _svg(width: float, height: float, title: str, alt: str, kind: str, body: list) -> list:
    return ["svg", {"xmlns": "http://www.w3.org/2000/svg", "viewBox": f"0 0 {_n(width)} {_n(height)}",
                    "class": f"dg dg-{kind}", "role": "img", "width": _n(width), "height": _n(height)},
            ["title", {}, title[:120]], ["desc", {}, alt[:600]], *body]  # fmt: skip


def _ranks(ids: list[str], edges: list[dict]) -> tuple[dict, set]:
    """Rank of every node (longest path from a source once the back edges are set aside) and the back edges."""
    out: dict[str, list[str]] = {i: [] for i in ids}
    for k, e in enumerate(edges):
        if e["a"] != e["b"]:
            out[e["a"]].append((e["b"], k))
    state: dict[str, int] = {}
    back: set[int] = set()

    def dfs(u: str) -> None:
        stack = [(u, iter(out[u]))]
        state[u] = 1
        while stack:
            node, it = stack[-1]
            nxt = next(it, None)
            if nxt is None:
                state[node] = 2
                stack.pop()
                continue
            v, k = nxt
            if state.get(v) == 1:
                back.add(k)
            elif v not in state:
                state[v] = 1
                stack.append((v, iter(out[v])))

    for i in ids:
        if i not in state:
            dfs(i)
    rank = {i: 0 for i in ids}
    fwd = [(e["a"], e["b"]) for k, e in enumerate(edges) if k not in back and e["a"] != e["b"]]
    for _ in range(len(ids)):
        changed = False
        for a, b in fwd:
            if rank[b] < rank[a] + 1:
                rank[b] = rank[a] + 1
                changed = True
        if not changed:
            break
    # a node with no parent sits just above its first child, not on row 0 (a lone input next to the end)
    preds = {i: [a for a, b in fwd if b == i] for i in ids}
    for i in ids:
        if not preds[i]:
            kids = [rank[b] for a, b in fwd if a == i]
            if kids:
                rank[i] = max(0, min(kids) - 1)
    return rank, back


def _layout_flow(model: dict) -> tuple[list, float, float]:
    nodes = model["nodes"]
    edges = model["edges"]
    ids = [n["id"] for n in nodes]
    by = {n["id"]: n for n in nodes}
    horizontal = model.get("dir") in ("LR", "RL")
    rank, back = _ranks(ids, edges)
    size: dict[str, tuple[float, float, list[str]]] = {}
    for n in nodes:
        width = 16 if n["shape"] in ("diamond", "circle") else 22
        lines = wrap(n["label"], width)
        w = max(len(ln) for ln in lines) * CHAR_W + 28
        h = len(lines) * LINE_H + 18
        w = max(w, 80)
        if n["shape"] == "diamond":
            w, h = w * 1.35 + 10, h * 1.5 + 6
        elif n["shape"] == "circle":
            w = h = max(w, h)
        size[n["id"]] = (w, h, lines)
    layers: dict[int, list[str]] = {}
    for i in ids:
        layers.setdefault(rank[i], []).append(i)
    nr = max(layers) + 1
    fwd = [(e["a"], e["b"]) for k, e in enumerate(edges) if k not in back and e["a"] != e["b"]]
    pos = {i: float(k) for r in layers for k, i in enumerate(layers[r])}
    for sweep in range(6):  # barycentre ordering, down then up
        rng = range(1, nr) if sweep % 2 == 0 else range(nr - 2, -1, -1)
        for r in rng:
            if r not in layers:
                continue
            nb = {i: [pos[a] for a, b in fwd if b == i and rank[a] < r] if sweep % 2 == 0 else
                  [pos[b] for a, b in fwd if a == i and rank[b] > r] for i in layers[r]}  # fmt: skip
            layers[r].sort(key=lambda i: (sum(nb[i]) / len(nb[i])) if nb[i] else pos[i])
            for k, i in enumerate(layers[r]):
                pos[i] = float(k)
    gap_main, gap_cross = (70, 28) if not horizontal else (80, 26)
    main_sizes = [max((size[i][1] if not horizontal else size[i][0]) for i in layers.get(r, [ids[0]])) for r in range(nr)]
    coord: dict[str, tuple[float, float]] = {}  # centre of each node
    cross_len = []
    for r in range(nr):
        row = layers.get(r, [])
        cross_len.append(sum((size[i][0] if not horizontal else size[i][1]) for i in row) + gap_cross * max(0, len(row) - 1))
    span = max(cross_len) if cross_len else 0
    m_at = 0.0
    for r in range(nr):
        row = layers.get(r, [])
        c = (span - cross_len[r]) / 2
        for i in row:
            w, h, _ = size[i]
            ext = w if not horizontal else h
            cc = c + ext / 2
            mm = m_at + main_sizes[r] / 2
            coord[i] = (cc, mm) if not horizontal else (mm, cc)
            c += ext + gap_cross
        m_at += main_sizes[r] + gap_main
    # centre a lone parent over its children (an org chart's manager above the team)
    if not horizontal:
        for r in range(nr - 2, -1, -1):
            for i in layers.get(r, []):
                kids = [b for a, b in fwd if a == i and rank[b] == r + 1]
                if kids and len(layers.get(r, [])) == 1:
                    xs = [coord[k][0] for k in kids]
                    coord[i] = ((min(xs) + max(xs)) / 2, coord[i][1])
    if model.get("dir") == "BT":
        mx = m_at - gap_main
        coord = {i: (x, mx - y) for i, (x, y) in coord.items()}
    elif model.get("dir") == "RL":
        mx = m_at - gap_main
        coord = {i: (mx - x, y) for i, (x, y) in coord.items()}
    pad = 24
    xs = [coord[i][0] - size[i][0] / 2 for i in ids] + [coord[i][0] + size[i][0] / 2 for i in ids]
    ys = [coord[i][1] - size[i][1] / 2 for i in ids] + [coord[i][1] + size[i][1] / 2 for i in ids]
    groups = model.get("groups", [])
    gpad = 14
    gtop = 22 if groups else 0
    ox, oy = pad - min(xs) + (gpad if groups else 0), pad - min(ys) + (gtop + gpad if groups else 0)
    coord = {i: (x + ox, y + oy) for i, (x, y) in coord.items()}
    width = max(xs) - min(xs) + 2 * pad + (2 * gpad if groups else 0)
    height = max(ys) - min(ys) + 2 * pad + (gtop + 2 * gpad if groups else 0)
    body: list = []
    for g in groups:
        mem = [i for i in g["nodes"] if i in coord]
        if not mem:
            continue
        x0 = min(coord[i][0] - size[i][0] / 2 for i in mem) - gpad
        x1 = max(coord[i][0] + size[i][0] / 2 for i in mem) + gpad
        y0 = min(coord[i][1] - size[i][1] / 2 for i in mem) - gpad - gtop
        y1 = max(coord[i][1] + size[i][1] / 2 for i in mem) + gpad
        body.append(["g", {"class": "dg-group"},
                     ["rect", {"class": "dg-group-box", "x": _n(x0), "y": _n(y0), "width": _n(x1 - x0),
                               "height": _n(y1 - y0), "rx": "10"}],
                     ["text", {"class": "dg-group-t", "x": _n(x0 + 10), "y": _n(y0 + 16)}, g["label"][:40]]])  # fmt: skip
    edge_nodes, label_nodes = [], []
    shift_left = 0.0
    for k, e in enumerate(edges):
        a, b = e["a"], e["b"]
        (ax, ay), (bx, by_) = coord[a], coord[b]
        wa, ha, _ = size[a]
        wb, hb, _ = size[b]
        cls = f"dg-edge dg-{e['style']}"
        if a == b:  # a loop on itself
            x0, y0 = ax + wa / 2, ay
            d = f"M{_n(x0)},{_n(y0 - 8)} C{_n(x0 + 40)},{_n(y0 - 30)} {_n(x0 + 40)},{_n(y0 + 30)} {_n(x0)},{_n(y0 + 8)}"
            edge_nodes.append(["path", {"class": cls, "d": d}])
            if e["arrow"]:
                edge_nodes.append(_arrow_head(x0 + 20, y0 + 20, x0, y0 + 8))
            lx, ly = x0 + 36, y0
        elif k in back or (not horizontal and abs(rank[b] - rank[a]) > 1) or (horizontal and abs(rank[b] - rank[a]) > 1):
            # a return or a long jump: a curve on the side, never through the boxes between
            if not horizontal:
                # around the outside of the diagram, on the side the boxes are on (never across the boxes between)
                allx = [coord[i][0] - size[i][0] / 2 for i in ids] + [coord[i][0] + size[i][0] / 2 for i in ids]
                left = (ax + bx) / 2 < (min(allx) + max(allx)) / 2
                sgn = -1 if left else 1
                side = (min(allx) - 30 - (k % 3) * 10) if left else (max(allx) + 30 + (k % 3) * 10)
                sx, sy = ax + sgn * wa / 2, ay
                ex, ey = bx + sgn * wb / 2, by_
                d = f"M{_n(sx)},{_n(sy)} C{_n(side)},{_n(sy)} {_n(side)},{_n(ey)} {_n(ex)},{_n(ey)}"
                room = pad + (len(e.get("label") or "") * 3.4 + 8 if e.get("label") else 0)
                if left and side < room:
                    shift_left = max(shift_left, room - side)
                width = max(width, side + pad)
                lx, ly = side, (sy + ey) / 2
                hx, hy = (side + ex) / 2, ey
            else:
                side = max(ay + ha / 2, by_ + hb / 2) + 36 + (k % 3) * 10
                sx, sy = ax, ay + ha / 2
                ex, ey = bx, by_ + hb / 2
                d = f"M{_n(sx)},{_n(sy)} C{_n(sx)},{_n(side)} {_n(ex)},{_n(side)} {_n(ex)},{_n(ey)}"
                height = max(height, side + pad)
                lx, ly = (sx + ex) / 2, side - 8
                hx, hy = ex, (side + ey) / 2
            edge_nodes.append(["path", {"class": cls, "d": d}])
            if e["arrow"]:
                edge_nodes.append(_arrow_head(hx, hy, ex, ey))
        else:
            # an elbow between two rows (org charts, processes): out of the bottom, across, into the top
            if not horizontal:
                down = by_ >= ay
                sx, sy = ax, ay + (ha / 2 if down else -ha / 2)
                ex, ey = bx, by_ - (hb / 2 if down else -hb / 2)
                if by.get(a, {}).get("shape") == "diamond" and abs(ex - sx) > 1:
                    sx, sy = (ax + (wa / 2 if ex > ax else -wa / 2)), ay  # a decision's branch leaves from its side
                    d = f"M{_n(sx)},{_n(sy)} H{_n(ex)} V{_n(ey)}"
                    lx, ly = ex, (sy + ey) / 2
                else:
                    my = sy + (gap_main / 2 if down else -gap_main / 2)
                    d = f"M{_n(sx)},{_n(sy)} V{_n(my)} H{_n(ex)} V{_n(ey)}" if abs(ex - sx) > 1 else \
                        f"M{_n(sx)},{_n(sy)} V{_n(ey)}"  # fmt: skip
                    lx, ly = ex, (my + ey) / 2 if abs(ex - sx) > 1 else (sy + ey) / 2
                hx, hy = ex, ey - (10 if down else -10)
            else:
                right = bx >= ax
                sx, sy = ax + (wa / 2 if right else -wa / 2), ay
                ex, ey = bx - (wb / 2 if right else -wb / 2), by_
                mx = sx + (gap_main / 2 if right else -gap_main / 2)
                d = f"M{_n(sx)},{_n(sy)} H{_n(mx)} V{_n(ey)} H{_n(ex)}" if abs(ey - sy) > 1 else \
                    f"M{_n(sx)},{_n(sy)} H{_n(ex)}"  # fmt: skip
                lx, ly = (mx + ex) / 2 if abs(ey - sy) > 1 else (sx + ex) / 2, ey - 9
                hx, hy = ex - (10 if right else -10), ey
            edge_nodes.append(["path", {"class": cls, "d": d}])
            if e["arrow"]:
                edge_nodes.append(_arrow_head(hx, hy, ex, ey))
            if e.get("both"):
                edge_nodes.append(_arrow_head(sx + (hx - ex), sy + (hy - ey), sx, sy) if False else
                                  _arrow_head(sx - (hx - ex), sy - (hy - ey), sx, sy))  # fmt: skip
        if e.get("label"):
            lines = wrap(e["label"], 18, 2)
            lw = max(len(ln) for ln in lines) * 6.4 + 12
            lh = len(lines) * 15 + 6
            label_nodes.append(["g", {"class": "dg-elabel"},
                                ["rect", {"class": "dg-elabel-bg", "x": _n(lx - lw / 2), "y": _n(ly - lh / 2),
                                          "width": _n(lw), "height": _n(lh), "rx": "4"}],
                                *[["text", {"class": "dg-et", "x": _n(lx), "y": _n(ly - (len(lines) - 1) * 7.5 + 4 + j * 15),
                                            "text-anchor": "middle"}, ln] for j, ln in enumerate(lines)]])  # fmt: skip
    body += edge_nodes
    for i in ids:
        n = by[i]
        w, h, lines = size[i]
        cx, cy = coord[i]
        cls = "dg-node" + (" dg-decision" if n["shape"] == "diamond" else "")
        body.append(["g", {"class": cls}, _shape(n["shape"], cx - w / 2, cy - h / 2, w, h, "dg-box"),
                     *_text(lines, cx, cy)])  # fmt: skip
    body += label_nodes
    if shift_left:
        body = [["g", {"transform": f"translate({_n(shift_left)},0)"}, *body]]
        width += shift_left
    return body, width, height


def _layout_sequence(model: dict) -> tuple[list, float, float]:
    parts = model["participants"]
    col = {}
    widths = []
    for p in parts:
        lines = wrap(p["label"], 20, 3)
        widths.append((max(len(ln) for ln in lines) * CHAR_W + 26, lines))
    events = model["events"]
    # the space between two columns grows with the longest message between them
    gaps = [150.0] * max(0, len(parts) - 1)
    idx = {p["id"]: k for k, p in enumerate(parts)}
    for e in events:
        if e["t"] == "msg" and e["a"] != e["b"]:
            i, j = sorted((idx[e["a"]], idx[e["b"]]))
            need = min(len(e["text"]), 60) * 6.6 + 30
            per = need / (j - i)
            for g in range(i, j):
                gaps[g] = max(gaps[g], per)
    x = 30.0 + widths[0][0] / 2
    for k, p in enumerate(parts):
        col[p["id"]] = x
        if k < len(parts) - 1:
            x += max(gaps[k], (widths[k][0] + widths[k + 1][0]) / 2 + 24)
    width = x + widths[-1][0] / 2 + 30
    head_h = max(len(w[1]) for w in widths) * LINE_H + 18
    top = 20.0
    body: list = []
    y = top + head_h + 26
    rows: list = []
    frames: list = []
    open_frames: list = []
    for e in events:
        if e["t"] == "msg":
            if e["a"] == e["b"]:
                rows.append(("self", e, y))
                y += 52
            else:
                rows.append(("msg", e, y))
                y += 42 if len(e["text"]) <= 50 else 56
        elif e["t"] == "note":
            lines = wrap(e["text"], 28, 3)
            rows.append(("note", {**e, "lines": lines}, y))
            y += len(lines) * 16 + 22
        elif e["t"] == "block":
            open_frames.append({"op": e["op"], "label": e["label"], "y0": y - 6, "parts": set(), "elses": []})
            y += 28
        elif e["t"] == "else" and open_frames:
            open_frames[-1]["elses"].append((y, e["label"]))
            y += 26
        elif e["t"] == "end" and open_frames:
            f = open_frames.pop()
            f["y1"] = y
            f["depth"] = len(open_frames)
            frames.append(f)
            if open_frames:
                open_frames[-1]["parts"] |= f["parts"]
            y += 12
        if e["t"] in ("msg", "note") and open_frames:
            for f in open_frames:
                f["parts"] |= {e["a"], e["b"]} if e["t"] == "msg" else set(e["over"])
    bottom = y + 10
    height = bottom + head_h + 20
    for p, (_w, _lines) in zip(parts, widths, strict=True):
        cx = col[p["id"]]
        body.append(["line", {"class": "dg-life", "x1": _n(cx), "y1": _n(top + head_h), "x2": _n(cx), "y2": _n(bottom)}])
    for f in sorted(frames, key=lambda f: f["depth"]):
        xs = [col[i] for i in f["parts"]] or [col[parts[0]["id"]], col[parts[-1]["id"]]]
        inset = 10 * f["depth"]
        x0 = min(xs) - 70 + inset
        x1 = max(xs) + 70 - inset
        x0, x1 = max(8.0, x0), min(width - 8, x1)
        tag = f["op"] if f["op"] != "rect" else ""
        tw = len(tag) * 7 + 16
        g = ["g", {"class": f"dg-frame dg-frame-{f['op']}"},
             ["rect", {"class": "dg-frame-box", "x": _n(x0), "y": _n(f["y0"]), "width": _n(x1 - x0),
                       "height": _n(f["y1"] - f["y0"]), "rx": "4"}]]  # fmt: skip
        if tag:
            g.append(["path", {"class": "dg-frame-tab", "d": f"M{_n(x0)},{_n(f['y0'])} h{_n(tw)} v14 l-6,6 h{_n(-(tw - 6))} Z"}])
            g.append(["text", {"class": "dg-frame-t", "x": _n(x0 + 6), "y": _n(f["y0"] + 14)}, tag])
        if f["label"]:
            g.append(["text", {"class": "dg-frame-l", "x": _n(x0 + tw + 8), "y": _n(f["y0"] + 14)}, f"[{f['label'][:50]}]"])
        for ey, el in f["elses"]:
            g.append(["line", {"class": "dg-frame-else", "x1": _n(x0), "y1": _n(ey), "x2": _n(x1), "y2": _n(ey)}])
            if el:
                g.append(["text", {"class": "dg-frame-l", "x": _n(x0 + 8), "y": _n(ey + 14)}, f"[{el[:50]}]"])
        body.append(g)
    for p, (w, lines) in zip(parts, widths, strict=True):
        cx = col[p["id"]]
        for yy in (top, bottom):
            g = ["g", {"class": "dg-node dg-part" + (" dg-actor" if p["actor"] else "")}]
            g.append(_shape("round" if p["actor"] else "rect", cx - w / 2, yy, w, head_h, "dg-box"))
            g += _text(lines, cx, yy + head_h / 2)
            body.append(g)
    for kind, e, yy in rows:
        if kind == "msg":
            x1, x2 = col[e["a"]], col[e["b"]]
            d = 1 if x2 > x1 else -1
            cls = f"dg-edge dg-{e['style']}"
            body.append(["line", {"class": cls, "x1": _n(x1), "y1": _n(yy), "x2": _n(x2 - d * 2), "y2": _n(yy)}])
            body.append(_head(e["head"], x1, yy, x2, yy))
            lines = wrap(e["text"], 50, 2)
            for j, ln in enumerate(lines):
                body.append(["text", {"class": "dg-mt", "x": _n((x1 + x2) / 2), "y": _n(yy - 7 - (len(lines) - 1 - j) * 14),
                                      "text-anchor": "middle"}, ln])  # fmt: skip
        elif kind == "self":
            x1 = col[e["a"]]
            dpath = f"M{_n(x1)},{_n(yy)} h34 v22 h-32"
            body.append(["path", {"class": f"dg-edge dg-{e['style']}", "d": dpath}])
            body.append(_head(e["head"], x1 + 34, yy + 22, x1, yy + 22))
            body.append(["text", {"class": "dg-mt", "x": _n(x1 + 40), "y": _n(yy + 15)}, e["text"][:50]])
        elif kind == "note":
            xs = [col[i] for i in e["over"]]
            lines = e["lines"]
            nw = max(max(len(ln) for ln in lines) * 6.6 + 20, 90)
            nh = len(lines) * 16 + 12
            if e["pos"] == "over":
                cx = sum(xs) / len(xs)
                nw = max(nw, (max(xs) - min(xs)) + 60)
            elif e["pos"] == "right":
                cx = max(xs) + nw / 2 + 12
            else:
                cx = min(xs) - nw / 2 - 12
            cx = min(max(cx, nw / 2 + 6), width - nw / 2 - 6)
            g = ["g", {"class": "dg-note"}, ["rect", {"class": "dg-note-box", "x": _n(cx - nw / 2), "y": _n(yy - 8),
                                                      "width": _n(nw), "height": _n(nh), "rx": "3"}]]  # fmt: skip
            for j, ln in enumerate(lines):
                g.append(["text", {"class": "dg-nt", "x": _n(cx), "y": _n(yy + 8 + j * 16), "text-anchor": "middle"}, ln])
            body.append(g)
    return body, width, height


def _head(kind: str, x1: float, y1: float, x2: float, y2: float) -> list:
    if kind == "cross":
        d = 1 if x2 >= x1 else -1
        x = x2 - d * 6
        return ["path", {"class": "dg-cross", "d": f"M{_n(x - 5)},{_n(y2 - 5)} l10,10 M{_n(x - 5)},{_n(y2 + 5)} l10,-10"}]
    if kind == "open":
        ang = math.atan2(y2 - y1, x2 - x1)
        a1, a2 = ang + math.pi - 0.45, ang + math.pi + 0.45
        return ["path", {"class": "dg-open", "d": f"M{_n(x2 + 9 * math.cos(a1))},{_n(y2 + 9 * math.sin(a1))} "
                                                  f"L{_n(x2)},{_n(y2)} L{_n(x2 + 9 * math.cos(a2))},{_n(y2 + 9 * math.sin(a2))}"}]  # fmt: skip
    return _arrow_head(x1, y1, x2, y2, "dg-arrow" if kind == "arrow" else "dg-arrow dg-async")


_MONTHS = {"fr": ("janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."),
           "en": ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")}  # fmt: skip


def _layout_gantt(model: dict, lang: str) -> tuple[list, float, float]:
    lg = "en" if lang == "en" else "fr"
    tasks = [(si, t) for si, sec in enumerate(model["sections"]) for t in sec["tasks"]]
    first = min(date.fromisoformat(t["start"]) for _, t in tasks)
    last = max(date.fromisoformat(t["end"]) for _, t in tasks)
    span = max(1, (last - first).days)
    label_w = min(220.0, max(120.0, max(len(t["name"]) for _, t in tasks) * 6.8 + 24))
    chart_w = 600.0
    px = chart_w / span
    row_h, top = 30.0, 44.0
    sec_rows = []
    rows = []
    y = top
    for si, sec in enumerate(model["sections"]):
        if sec["name"]:
            sec_rows.append((y, sec["name"], si))
            y += 24
        for t in sec["tasks"]:
            rows.append((y, t, si))
            y += row_h
    height = y + 16
    width = label_w + chart_w + 30
    x0 = label_w + 10
    body: list = []
    # the time axis: weeks for a plan under four months, months beyond, years past three years
    ticks = []
    if span <= 21:
        d = first
        while d <= last:
            ticks.append((d, f"{d.day}/{d.month}"))
            d += timedelta(days=max(1, span // 7 or 1))
    elif span <= 120:
        d = first - timedelta(days=first.weekday())
        if d < first:
            d += timedelta(days=7)
        while d <= last:
            ticks.append((d, f"{d.day} {_MONTHS[lg][d.month - 1]}" if lg == "fr" else f"{_MONTHS[lg][d.month - 1]} {d.day}"))
            d += timedelta(days=7 * max(1, span // 70 + 1))
    elif span <= 1100:
        d = date(first.year, first.month, 1)
        step = 1 if span <= 400 else 3
        while d <= last:
            if d >= first:
                ticks.append((d, f"{_MONTHS[lg][d.month - 1]} {d.year % 100:02d}" if d.month == 1 or not ticks else
                              _MONTHS[lg][d.month - 1]))  # fmt: skip
            m = d.month - 1 + step
            d = date(d.year + m // 12, m % 12 + 1, 1)
    else:
        for yv in range(first.year + 1, last.year + 1):
            ticks.append((date(yv, 1, 1), str(yv)))
    for d, lab in ticks:
        x = x0 + (d - first).days * px
        body.append(["line", {"class": "dg-grid", "x1": _n(x), "y1": _n(top - 6), "x2": _n(x), "y2": _n(height - 10)}])
        body.append(["text", {"class": "dg-axis", "x": _n(x), "y": _n(top - 12), "text-anchor": "middle"}, lab])
    for ys, name, si in sec_rows:
        body.append(["rect", {"class": f"dg-sec dg-sec{si % 2}", "x": "6", "y": _n(ys + 2), "width": _n(width - 12),
                              "height": "20", "rx": "4"}])  # fmt: skip
        body.append(["text", {"class": "dg-sec-t", "x": "14", "y": _n(ys + 16)}, name[:50]])
    for yy, t, si in rows:
        s, e = date.fromisoformat(t["start"]), date.fromisoformat(t["end"])
        lines = wrap(t["name"], int((label_w - 20) / 6.8), 1)
        body.append(["text", {"class": "dg-task-t", "x": "14", "y": _n(yy + row_h / 2 + 4)}, lines[0]])
        bx = x0 + (s - first).days * px
        cls = "dg-bar dg-b" + str(si % 6) + "".join(f" dg-{st}" for st in t["status"])
        if t["milestone"]:
            cy, r = yy + row_h / 2, 8
            body.append(["polygon", {"class": "dg-mile", "points": f"{_n(bx)},{_n(cy - r)} {_n(bx + r)},{_n(cy)} "
                                                                   f"{_n(bx)},{_n(cy + r)} {_n(bx - r)},{_n(cy)}"}])  # fmt: skip
        else:
            bw = max(3.0, (e - s).days * px)
            body.append(["rect", {"class": cls, "x": _n(bx), "y": _n(yy + 6), "width": _n(bw), "height": _n(row_h - 12),
                                  "rx": "4"}])  # fmt: skip
    return body, width, height


def _layout_mind(model: dict) -> tuple[list, float, float]:
    root = model["root"]
    kids = root["children"]
    right = kids[: (len(kids) + 1) // 2]
    left = kids[(len(kids) + 1) // 2:]
    col_w = 170.0
    slot = 38.0
    boxes: list = []
    edges: list = []

    def measure(n: dict, depth: int) -> tuple[float, float, list[str]]:
        lines = wrap(n["label"], 18 if depth else 16, 3)
        w = max(len(ln) for ln in lines) * (CHAR_W if depth else 7.6) + (22 if depth else 34)
        h = len(lines) * LINE_H + (12 if depth else 22)
        return w, h, lines

    def leaves(n: dict) -> int:
        return max(1, sum(leaves(c) for c in n["children"]))

    def place(n: dict, depth: int, x_side: int, y0: float, branch: int) -> float:
        """Lay out a subtree in the band starting at y0; returns the node's centre y."""
        w, h, lines = measure(n, depth)
        if n["children"]:
            ys = []
            y = y0
            for c in n["children"]:
                ys.append(place(c, depth + 1, x_side, y, branch))
                y += leaves(c) * slot
            cy = (ys[0] + ys[-1]) / 2
        else:
            cy = y0 + slot / 2
        cx = x_side * (depth * col_w)
        boxes.append((n, depth, cx, cy, w, h, lines, branch))
        return cy

    rh = max(leaves(c) for c in [root]) * slot
    lr = sum(leaves(c) for c in right) * slot
    ll = sum(leaves(c) for c in left) * slot
    total = max(lr, ll, slot)
    y = (total - lr) / 2
    right_c = []
    for b, c in enumerate(right):
        right_c.append((place(c, 1, 1, y, b), c))
        y += leaves(c) * slot
    y = (total - ll) / 2
    for b, c in enumerate(left, start=len(right)):
        place(c, 1, -1, y, b)
        y += leaves(c) * slot
    del rh, right_c
    rw, rhh, rlines = measure(root, 0)
    boxes.append((root, 0, 0.0, total / 2, rw, rhh, rlines, -1))
    pos = {id(n): (cx, cy, w, h, depth) for n, depth, cx, cy, w, h, _, _ in boxes}
    for n, depth, cx, cy, w, _h, _, branch in boxes:
        for c in n["children"]:
            ccx, ccy, cw, ch, _ = pos[id(c)]
            side = 1 if ccx > cx else -1
            sx = cx + side * w / 2
            ex = ccx - side * cw / 2
            mx = (sx + ex) / 2
            edges.append(["path", {"class": f"dg-medge dg-b{max(0, branch) % 6}" + (" dg-mroot" if depth == 0 else ""),
                                   "d": f"M{_n(sx)},{_n(cy)} C{_n(mx)},{_n(cy)} {_n(mx)},{_n(ccy)} {_n(ex)},{_n(ccy)}"}])  # fmt: skip
    minx = min(cx - w / 2 for _, _, cx, _, w, _, _, _ in boxes) - 24
    maxx = max(cx + w / 2 for _, _, cx, _, w, _, _, _ in boxes) + 24
    miny = min(cy - h / 2 for _, _, _, cy, _, h, _, _ in boxes) - 20
    maxy = max(cy + h / 2 for _, _, _, cy, _, h, _, _ in boxes) + 20
    tx, ty = -minx, -miny
    body: list = [["g", {"transform": f"translate({_n(tx)},{_n(ty)})"}, *edges, *[
        ["g", {"class": ("dg-node dg-mroot-n" if depth == 0 else f"dg-node dg-mnode dg-b{branch % 6} dg-d{min(depth, 3)}")},
         _shape("circle" if depth == 0 and n["shape"] == "circle" else "round" if depth <= 1 else "stadium",
                cx - w / 2, cy - h / 2, w, h, "dg-box"), *_text(lines, cx, cy)]
        for n, depth, cx, cy, w, h, lines, branch in sorted(boxes, key=lambda b: b[1])]]]  # fmt: skip
    return body, maxx - minx, maxy - miny


def render(model: dict, *, title: str, alt: str, lang: str = "fr") -> list:
    k = model["kind"]
    if k == "flowchart":
        body, w, h = _layout_flow(model)
    elif k == "sequence":
        body, w, h = _layout_sequence(model)
    elif k == "gantt":
        body, w, h = _layout_gantt(model, lang)
    else:
        body, w, h = _layout_mind(model)
    return _svg(max(w, 120), max(h, 80), title, alt, k, body)


# ---------------------------------------------------------------- whitelist (static/diagram.js holds the same)

TAGS = {"svg", "g", "path", "circle", "rect", "line", "polygon", "text", "title", "desc"}
ATTRS = {"class", "d", "cx", "cy", "r", "x", "y", "width", "height", "x1", "y1", "x2", "y2", "points", "transform",
         "text-anchor", "viewBox", "role", "xmlns", "rx"}  # fmt: skip
_BAD = re.compile(r"url\s*\(|javascript:|[<>\"]", re.I)


def check_nodes(node, depth: int = 0) -> bool:
    if isinstance(node, str):
        return len(node) <= 400
    if depth > 8 or not isinstance(node, list) or len(node) < 2 or node[0] not in TAGS:
        return False
    attrs = node[1]
    if not isinstance(attrs, dict):
        return False
    for k, v in attrs.items():
        if k not in ATTRS or not isinstance(v, str) or _BAD.search(v):
            return False
    return all(check_nodes(c, depth + 1) for c in node[2:])


def _esc(s: str) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


STANDALONE_CSS = (
    "text{font-family:Inter,'Segoe UI',Roboto,Arial,sans-serif;font-size:13px;fill:#1f2328}"
    ".dg-box{fill:#eef2ff;stroke:#4f46e5;stroke-width:1.4}.dg-decision .dg-box{fill:#fff7ed;stroke:#c2410c}"
    ".dg-edge{fill:none;stroke:#57606a;stroke-width:1.5}.dg-dotted{stroke-dasharray:5 4}.dg-thick{stroke-width:3}"
    ".dg-arrow{fill:#57606a}.dg-async{fill:none;stroke:#57606a}.dg-open,.dg-cross{fill:none;stroke:#57606a;"
    "stroke-width:1.5}.dg-elabel-bg{fill:#fff;stroke:#d0d7de}.dg-et,.dg-mt{font-size:12px;fill:#424a53}"
    ".dg-group-box{fill:#f6f8fa;stroke:#d0d7de;stroke-dasharray:4 3}.dg-group-t,.dg-frame-t,.dg-frame-l{font-size:"
    "12px;font-weight:600;fill:#57606a}.dg-sub{stroke:#4f46e5}.dg-life{stroke:#afb8c1;stroke-dasharray:4 4}"
    ".dg-frame-box{fill:none;stroke:#8c959f}.dg-frame-tab{fill:#f6f8fa;stroke:#8c959f}.dg-frame-else{stroke:#8c959f;"
    "stroke-dasharray:4 3}.dg-note-box{fill:#fff8c5;stroke:#d4a72c}.dg-nt{font-size:12px}.dg-grid{stroke:#eaeef2}"
    ".dg-axis{font-size:11px;fill:#57606a}.dg-sec0{fill:#f6f8fa}.dg-sec1{fill:#eef2ff}.dg-sec-t{font-weight:600;"
    "font-size:12px}.dg-task-t{font-size:12px}.dg-bar{fill:#6366f1}.dg-b1.dg-bar{fill:#0e7490}.dg-b2.dg-bar{fill:"
    "#15803d}.dg-b3.dg-bar{fill:#b45309}.dg-b4.dg-bar{fill:#be185d}.dg-b5.dg-bar{fill:#6d28d9}.dg-bar.dg-done{fill:#8c959f}"
    ".dg-crit{stroke:#cf222e;stroke-width:2}.dg-active{stroke:#1f2328;stroke-width:1.5}.dg-mile{fill:#cf222e}"
    ".dg-medge{fill:none;stroke-width:2.2;stroke:#6366f1}.dg-medge.dg-b1{stroke:#0e7490}.dg-medge.dg-b2{stroke:"
    "#15803d}.dg-medge.dg-b3{stroke:#b45309}.dg-medge.dg-b4{stroke:#be185d}.dg-medge.dg-b5{stroke:#6d28d9}"
    ".dg-mroot-n .dg-box{fill:#4f46e5;stroke:#4338ca}.dg-mroot-n text{fill:#fff;font-weight:600;font-size:14px}"
    ".dg-mnode .dg-box{fill:#fff;stroke:#6366f1}.dg-mnode.dg-b1 .dg-box{stroke:#0e7490}.dg-mnode.dg-b2 .dg-box{"
    "stroke:#15803d}.dg-mnode.dg-b3 .dg-box{stroke:#b45309}.dg-mnode.dg-b4 .dg-box{stroke:#be185d}.dg-mnode.dg-b5 "
    ".dg-box{stroke:#6d28d9}.dg-d1 .dg-box{stroke-width:2}"
)


def to_svg(nodes: list) -> str:
    """The standalone SVG file (tests, exports): the same nodes, the light colours in a <style> of the file."""

    def one(n) -> str:
        if isinstance(n, str):
            return _esc(n)
        attrs = "".join(f' {k}="{_esc(v)}"' for k, v in n[1].items())
        inner = "".join(one(c) for c in n[2:])
        if n[0] == "svg":
            inner = f"<style>{STANDALONE_CSS}</style>" + inner
        return f"<{n[0]}{attrs}>{inner}</{n[0]}>" if inner else f"<{n[0]}{attrs}/>"

    return '<?xml version="1.0" encoding="UTF-8"?>\n' + one(nodes)


# ---------------------------------------------------------------- the words around it

def counts(model: dict) -> dict:
    k = model["kind"]
    if k == "flowchart":
        return {"nodes": len(model["nodes"]), "edges": len(model["edges"])}
    if k == "sequence":
        return {"participants": len(model["participants"]),
                "messages": sum(1 for e in model["events"] if e["t"] == "msg")}  # fmt: skip
    if k == "gantt":
        return {"tasks": sum(len(s["tasks"]) for s in model["sections"]), "sections": len(model["sections"])}

    def size(n: dict) -> int:
        return 1 + sum(size(c) for c in n["children"])

    return {"ideas": size(model["root"])}


def is_tree(model: dict) -> bool:
    """A top-down flowchart where every box has at most one parent and there are no labels on arrows: an org chart."""
    if model["kind"] != "flowchart" or model.get("dir") not in ("TD", "TB"):
        return False
    parents: dict[str, int] = {}
    for e in model["edges"]:
        parents[e["b"]] = parents.get(e["b"], 0) + 1
    roots = [n for n in model["nodes"] if n["id"] not in parents]
    return (len(roots) == 1 and all(v == 1 for v in parents.values()) and not any(e.get("label") for e in model["edges"])
            and not any(n["shape"] == "diamond" for n in model["nodes"]))  # fmt: skip


def shown_kind(model: dict, asked: str = "") -> str:
    if model["kind"] == "flowchart" and (asked == "orgchart" or (asked != "flowchart" and is_tree(model))):
        return "orgchart"
    return model["kind"]


def outline(model: dict, lang: str = "fr") -> list[str]:
    """The diagram as sentences (screen readers, copy, the model's result): every box, link, message or task."""
    fr = lang != "en"
    k = model["kind"]
    out: list[str] = []
    if k == "flowchart":
        lab = {n["id"]: n["label"] for n in model["nodes"]}
        for e in model["edges"][:80]:
            arrow = "→" if e["arrow"] else "—"
            out.append(f"{lab[e['a']]} {arrow} {lab[e['b']]}" + (f" ({e['label']})" if e.get("label") else ""))
        linked = {e["a"] for e in model["edges"]} | {e["b"] for e in model["edges"]}
        out += [lab[n["id"]] for n in model["nodes"] if n["id"] not in linked]
    elif k == "sequence":
        lab = {p["id"]: p["label"] for p in model["participants"]}
        for e in model["events"]:
            if e["t"] == "msg":
                out.append(f"{lab[e['a']]} → {lab[e['b']]} : {e['text']}" if fr else
                           f"{lab[e['a']]} → {lab[e['b']]}: {e['text']}")  # fmt: skip
            elif e["t"] == "note":
                out.append(("Note : " if fr else "Note: ") + e["text"])
            elif e["t"] == "block" and e["label"]:
                out.append(f"[{e['op']} {e['label']}]")
    elif k == "gantt":
        for sec in model["sections"]:
            for t in sec["tasks"]:
                s = date.fromisoformat(t["start"])
                e = date.fromisoformat(t["end"])
                pre = f"{sec['name']} — " if sec["name"] else ""
                if t["milestone"]:
                    out.append(f"{pre}{t['name']} : jalon le {s.strftime('%d/%m/%Y')}" if fr else
                               f"{pre}{t['name']}: milestone on {s.isoformat()}")  # fmt: skip
                else:
                    out.append(f"{pre}{t['name']} : du {s.strftime('%d/%m/%Y')} au {e.strftime('%d/%m/%Y')} "
                               f"({(e - s).days} j)" if fr else
                               f"{pre}{t['name']}: {s.isoformat()} to {e.isoformat()} ({(e - s).days} d)")  # fmt: skip
    else:
        def walk(n: dict, depth: int) -> None:
            out.append("  " * depth + ("• " if depth else "") + n["label"])
            for c in n["children"]:
                walk(c, depth + 1)

        walk(model["root"], 0)
    return out[:90]


def describe(model: dict, kind: str, title: str, lang: str = "fr") -> str:
    fr = lang != "en"
    c = counts(model)
    name = KIND_NAMES["en" if not fr else "fr"][kind]
    if model["kind"] == "flowchart":
        what = (f"{c['nodes']} cases et {c['edges']} liens" if fr else f"{c['nodes']} boxes and {c['edges']} links")
    elif model["kind"] == "sequence":
        what = (f"{c['participants']} participants et {c['messages']} messages" if fr else
                f"{c['participants']} participants and {c['messages']} messages")  # fmt: skip
    elif model["kind"] == "gantt":
        what = f"{c['tasks']} tâches" if fr else f"{c['tasks']} tasks"
    else:
        what = f"{c['ideas']} idées" if fr else f"{c['ideas']} ideas"
    if fold(title) == fold(name):  # no « Logigramme « Logigramme » »
        return f"{name} : {what}." if fr else f"{name}: {what}."
    return f"{name} « {title} » : {what}." if fr else f"{name} “{title}”: {what}."


def asks(model: dict, kind: str, lang: str = "fr") -> list[dict]:
    """2-3 next steps, each a complete request the next turn reads (a change to this diagram)."""
    fr = lang != "en"
    out: list[tuple[str, str]] = []
    k = model["kind"]
    if k == "flowchart":
        if kind == "orgchart":
            out.append(("Ajouter un poste", "Ajoute un poste sous le premier niveau de l'organigramme") if fr else
                       ("Add a position", "Add a position under the first level of the org chart"))  # fmt: skip
        else:
            out.append(("Ajouter une étape de validation", "Ajoute une étape de validation avant la dernière étape du "
                        "schéma") if fr else ("Add an approval step", "Add an approval step before the last step"))  # fmt: skip
        horiz = model.get("dir") in ("LR", "RL")
        out.append((("Passer à la verticale", "Affiche le schéma de haut en bas") if horiz else
                    ("Passer à l'horizontale", "Affiche le schéma de gauche à droite")) if fr else
                   (("Make it vertical", "Show the diagram top to bottom") if horiz else
                    ("Make it horizontal", "Show the diagram left to right")))  # fmt: skip
        out.append(("En diagramme de séquence", "Refais ce schéma en diagramme de séquence") if fr else
                   ("As a sequence diagram", "Redo this diagram as a sequence diagram"))  # fmt: skip
    elif k == "sequence":
        out.append(("Ajouter le cas d'erreur", "Ajoute le cas d'erreur avec un bloc alt dans le diagramme de séquence")
                   if fr else ("Add the error case", "Add the error case as an alt block in the sequence diagram"))  # fmt: skip
        out.append(("Ajouter des notes", "Ajoute une note sur les étapes clés du diagramme") if fr else
                   ("Add notes", "Add a note on the key steps of the diagram"))  # fmt: skip
        out.append(("En logigramme", "Refais ce diagramme en logigramme") if fr else
                   ("As a flowchart", "Redo this diagram as a flowchart"))  # fmt: skip
    elif k == "gantt":
        out.append(("Ajouter un jalon de recette", "Ajoute un jalon de recette à la fin du planning") if fr else
                   ("Add a sign-off milestone", "Add a sign-off milestone at the end of the plan"))  # fmt: skip
        out.append(("Décaler d'une semaine", "Décale tout le planning d'une semaine") if fr else
                   ("Shift by one week", "Shift the whole plan by one week"))  # fmt: skip
        out.append(("Marquer le chemin critique", "Marque les tâches du chemin critique en crit") if fr else
                   ("Mark the critical path", "Mark the critical path tasks as crit"))  # fmt: skip
    else:
        out.append(("Développer chaque branche", "Ajoute deux idées sous chaque branche de la carte mentale") if fr else
                   ("Expand each branch", "Add two ideas under each branch of the mind map"))  # fmt: skip
        out.append(("En plan de document", "Transforme cette carte mentale en plan de document") if fr else
                   ("As a document outline", "Turn this mind map into a document outline"))  # fmt: skip
        out.append(("En logigramme", "Refais cette carte mentale en logigramme") if fr else
                   ("As a flowchart", "Redo this mind map as a flowchart"))  # fmt: skip
    return [{"label": a, "prompt": b} for a, b in out[:3]]


def default_title(model: dict, kind: str, lang: str = "fr") -> str:
    if model.get("title"):
        return model["title"]
    if model["kind"] == "mindmap":
        return model["root"]["label"][:60]
    return KIND_NAMES["en" if lang == "en" else "fr"][kind]


def widget(model: dict, *, lang: str = "fr", title: str = "", asked: str = "", version: int = 1,
           history: list | None = None, origin: str = "model", notes: list[str] | None = None) -> dict:
    """The card: the canonical code (sent back by the app for the next edit), the SVG nodes, the outline, the next
    steps, the version and the earlier versions' code (oldest dropped past MAX_BYTES)."""
    lg = "en" if lang == "en" else "fr"
    kind = shown_kind(model, asked)
    title = clean_label(title, 80) or default_title(model, kind, lg)
    code = to_code(model)
    alt = describe(model, kind, title, lg)
    nodes = render(model, title=title, alt=alt, lang=lg)
    if not check_nodes(nodes):
        raise ValueError("diagram outside the whitelist")
    w = {"type": "diagram", "v": 1, "kind": kind, "title": title, "code": code, "nodes": nodes, "css": STANDALONE_CSS,
         "alt": alt, "outline": outline(model, lg), "counts": counts(model), "asks": asks(model, kind, lg),
         "version": version, "history": [], "origin": origin, "notes": sorted(set(notes or []))[:4],
         "source": {"label": SOURCE[lg]["label"], "license": SOURCE[lg]["license"], "syntax": SOURCE[lg]["syntax"]}}  # fmt: skip
    size = len(json.dumps(w, ensure_ascii=False, separators=(",", ":")))
    if size > MAX_BYTES:
        raise ValueError("diagram too large")
    hist = [h for h in (history or []) if isinstance(h, dict) and isinstance(h.get("code"), str)][-(MAX_VERSIONS - 1):]
    while hist and size + len(json.dumps(hist, ensure_ascii=False, separators=(",", ":"))) + 1 > MAX_BYTES:
        hist = hist[1:]
    w["history"] = [{"code": h["code"], "title": str(h.get("title") or "")[:80]} for h in hist]
    return w


def previous_diagram(history: list[dict] | None) -> dict | None:
    """The diagram the LAST assistant message showed, as the app sends it back (``diagram``: the code the server
    wrote, read again here, never trusted), with its version and earlier versions. None otherwise."""
    last = next((m for m in reversed(history or []) if m.get("role") in ("assistant", "user")), None)
    if not last or last.get("role") != "assistant" or not isinstance(last.get("diagram"), dict):
        return None
    d = last["diagram"]
    try:
        model, _ = parse(str(d.get("code") or ""))
    except DiagramError:
        return None
    v = d.get("version")
    version = v if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 999 else 1
    hist = []
    for h in (d.get("history") or [])[-(MAX_VERSIONS - 1):] if isinstance(d.get("history"), list) else []:
        if isinstance(h, dict) and isinstance(h.get("code"), str) and len(h["code"]) <= MAX_CODE:
            try:
                parse(h["code"])
            except DiagramError:
                continue
            hist.append({"code": h["code"], "title": clean_label(str(h.get("title") or ""))})
    kind = str(d.get("kind") or "")
    return {"model": model, "code": to_code(model), "title": clean_label(str(d.get("title") or "")),
            "kind": kind if kind in SHOWN_KINDS else shown_kind(model), "version": version, "history": hist}  # fmt: skip
