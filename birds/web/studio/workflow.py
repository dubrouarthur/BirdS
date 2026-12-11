"""An agent's **déroulé** (workflow): an ordered list of short typed steps (docs/STUDIO_WORKFLOWS.md § 2).

The shape is validated here for every save, import, draft and run (``clean_workflow``); the page
(``static/studio-workflow.js``) mirrors the rules for instant feedback, never for safety. Also here, pure and shared
by the harness (``birds/harness/workflow.py``), the editor's check route and the drafts:

- the **restricted JSON Schema** of a ``json`` output (§ 2.3): ``check_schema`` validates a schema written by a person
  or a model, ``validate`` a value against it, ``coerce`` makes the small repairs a model's value may need;
- a ``table`` output's row schema (``table_schema``), a table being a list of objects with declared columns;
- **conditions** (§ 2.4), evaluated in code on a structured value an earlier step produced (``evaluate``): the
  model decides the value, the harness decides what happens next. Never a condition on free text.

A workflow is a list, so there is no cycle: a step may only use an *earlier* step, a ``goto`` only jumps *forward*.
"""

from __future__ import annotations

import re

from .spec import SpecError, _text

MAX_STEPS, MAX_INPUTS, MAX_USES, MAX_EACH, MAX_DELIVERABLE = 8, 4, 4, 10, 3
HUMAN_ADVISED = 2  # more human checks than this: a warning, not a refusal
MAX_TITLE, MAX_INSTRUCTION, MAX_LABEL, MAX_ASK = 60, 2000, 80, 200
OUTPUT_KINDS = ("text", "table", "json", "document", "deck", "sheet", "chart", "email")
# an output kind that is a tool's result brings its tool: added to the step's and the agent's tools (said in the diff)
FORCED_TOOL = {"document": "make_document", "deck": "make_slides", "sheet": "make_sheet", "chart": "make_chart",
               "email": "draft_email"}  # fmt: skip
INPUT_KINDS = ("file", "text")
FILE_TYPES = ("pdf", "docx", "xlsx", "csv", "txt", "md", "pptx", "odt")
COLUMN_TYPES = ("string", "integer", "number", "boolean", "enum")
OPS = ("eq", "ne", "in", "gt", "gte", "lt", "lte", "empty", "not_empty", "any")
NEVER = ("run_python", "file_job")  # never in a Studio agent (spec.BUILTIN), never in a step
MAX_TABLE_ROWS = 60
MAX_JSON_PROPS, MAX_ENUM, MAX_ARRAY, MAX_STRING = 20, 12, 30, 2000

STEP_ID = re.compile(r"^s[1-9][0-9]?$")
INPUT_ID = re.compile(r"^[a-z][a-z0-9_]{0,23}$")
KEY = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
BASE_ID = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
MCP_TOOL = re.compile(r"^mcp:([A-Za-z0-9_-]{6,64}):(.{1,128})$")


class WorkflowError(SpecError):
    """One or more problems: ``problems`` = [{path, code}] (the editor shows each one on its field)."""

    def __init__(self, problems: list[dict]):
        first = problems[0] if problems else {"path": "workflow", "code": "invalid"}
        super().__init__(first["code"], "workflow." + first["path"] if first["path"] else "workflow")
        self.problems = problems


class _Problems:
    def __init__(self):
        self.items: list[dict] = []

    def add(self, path: str, code: str, **extra) -> None:
        if len(self.items) < 50:
            self.items.append({"path": path, "code": code, **extra})


# ---------------------------------------------------------------- the restricted JSON Schema (§ 2.3)


def check_schema(raw, path: str = "schema", depth: int = 0, probs: _Problems | None = None) -> dict | None:
    """A ``json`` output's schema, cleaned: ``type: object`` at the root, 1-20 properties, ``string`` (≤ 2 000),
    ``number``, ``integer``, ``boolean``, an ``enum`` of ≤ 12 strings, an ``array`` of strings or of flat objects
    (≤ 30 items), depth 2 at most, ``required`` explicit. Returns None (and records why) when it is not usable."""
    probs = probs if probs is not None else _Problems()
    if not isinstance(raw, dict) or raw.get("type") != "object":
        probs.add(path, "schema_root")
        return None
    props = raw.get("properties")
    if not isinstance(props, dict) or not 1 <= len(props) <= MAX_JSON_PROPS:
        probs.add(path, "schema_properties")
        return None
    out_props: dict = {}
    for key, sub in props.items():
        if not isinstance(key, str) or not KEY.match(key):
            probs.add(f"{path}.{key}", "schema_key")
            continue
        got = _check_prop(sub, f"{path}.{key}", depth, probs)
        if got is not None:
            out_props[key] = got
    req = raw.get("required")
    if req is None:
        req = list(out_props)
    if not isinstance(req, list) or not all(isinstance(r, str) and r in out_props for r in req):
        probs.add(path + ".required", "schema_required")
        req = [r for r in req if isinstance(r, str) and r in out_props] if isinstance(req, list) else []
    if not out_props:
        return None
    return {"type": "object", "properties": out_props, "required": list(dict.fromkeys(req)),
            "additionalProperties": False}  # fmt: skip


def _check_prop(sub, path: str, depth: int, probs: _Problems) -> dict | None:
    if not isinstance(sub, dict):
        probs.add(path, "schema_type")
        return None
    desc = sub.get("description")
    extra = {"description": " ".join(desc.split())[:200]} if isinstance(desc, str) and desc.strip() else {}
    if "enum" in sub:
        values = sub.get("enum")
        if (not isinstance(values, list) or not 1 <= len(values) <= MAX_ENUM
                or not all(isinstance(v, str) and 0 < len(v) <= 60 for v in values)):  # fmt: skip
            probs.add(path, "schema_enum")
            return None
        return {"type": "string", "enum": list(dict.fromkeys(values)), **extra}
    kind = sub.get("type")
    if kind == "string":
        return {"type": "string", "maxLength": MAX_STRING, **extra}
    if kind in ("number", "integer", "boolean"):
        return {"type": kind, **extra}
    if kind == "array":
        items = sub.get("items")
        if isinstance(items, dict) and items.get("type") == "string":
            item = {"type": "string", "maxLength": MAX_STRING}
        elif isinstance(items, dict) and "enum" in items:
            item = _check_prop(items, path + "[]", depth + 1, probs)
            if item is None:
                return None
        elif isinstance(items, dict) and items.get("type") == "object" and depth < 1:
            item = check_schema(items, path + "[]", depth + 1, probs)
            if item is None:
                return None
            if any(p.get("type") in ("array", "object") for p in item["properties"].values()):
                probs.add(path, "schema_depth")
                return None
        else:
            probs.add(path, "schema_array")
            return None
        return {"type": "array", "items": item, "maxItems": MAX_ARRAY, **extra}
    probs.add(path, "schema_type")
    return None


def table_schema(columns: list[dict]) -> dict:
    """A table's value: {"rows": [{column: value}]} (≤ 60 rows), as the restricted schema the model is held to."""
    props = {}
    for c in columns:
        props[c["key"]] = (
            {"type": "string", "enum": list(c["values"])} if c["type"] == "enum"
            else {"type": c["type"]} if c["type"] in ("integer", "number", "boolean")
            else {"type": "string", "maxLength": MAX_STRING}
        )  # fmt: skip
    row = {"type": "object", "properties": props, "required": [c["key"] for c in columns], "additionalProperties": False}
    return {"type": "object", "properties": {"rows": {"type": "array", "items": row, "maxItems": MAX_TABLE_ROWS}},
            "required": ["rows"], "additionalProperties": False}  # fmt: skip


def output_schema(output: dict) -> dict | None:
    """The schema a step's output is held to (table, json), or None (text, tools' results)."""
    if output["kind"] == "table":
        return table_schema(output["columns"])
    if output["kind"] == "json":
        return output["schema"]
    return None


def _type_ok(value, sch: dict) -> bool:
    kind = sch.get("type")
    if "enum" in sch:
        return isinstance(value, str) and value in sch["enum"]
    if kind == "string":
        return isinstance(value, str) and len(value) <= sch.get("maxLength", MAX_STRING)
    if kind == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if kind == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if kind == "boolean":
        return isinstance(value, bool)
    return False


def validate(value, sch: dict, path: str = "") -> list[str]:
    """What is wrong with ``value`` against the restricted schema (empty: valid). Paths in plain dotted form."""
    errs: list[str] = []
    if sch.get("type") == "object":
        if not isinstance(value, dict):
            return [f"{path or '$'}: object expected"]
        props = sch.get("properties") or {}
        for k in sch.get("required") or []:
            if k not in value:
                errs.append(f"{path}.{k}: missing" if path else f"{k}: missing")
        for k, v in value.items():
            if k not in props:
                errs.append(f"{path}.{k}: unknown field" if path else f"{k}: unknown field")
                continue
            errs += validate(v, props[k], f"{path}.{k}" if path else k)
        return errs[:20]
    if sch.get("type") == "array":
        if not isinstance(value, list):
            return [f"{path}: list expected"]
        if len(value) > sch.get("maxItems", MAX_ARRAY):
            errs.append(f"{path}: too many items")
        for i, item in enumerate(value[: sch.get("maxItems", MAX_ARRAY)]):
            errs += validate(item, sch["items"], f"{path}[{i}]")
        return errs[:20]
    if value is None:
        return [f"{path}: missing value"]
    return [] if _type_ok(value, sch) else [f"{path}: {'one of ' + '/'.join(sch['enum']) if 'enum' in sch else sch.get('type')} expected"]


def coerce(value, sch: dict):
    """Small repairs of a model's value before validation: numbers written as text (« 12 », « 3,5 »), « oui/non »
    for a boolean, an enum value in another case, a list cut to its maximum. Never invents a field."""
    kind = sch.get("type")
    if kind == "object" and isinstance(value, dict):
        props = sch.get("properties") or {}
        return {k: coerce(v, props[k]) if k in props else v for k, v in value.items()}
    if kind == "array" and isinstance(value, list):
        return [coerce(v, sch["items"]) for v in value[: sch.get("maxItems", MAX_ARRAY)]]
    if "enum" in sch and isinstance(value, str) and value not in sch["enum"]:
        low = {e.lower(): e for e in sch["enum"]}
        return low.get(value.strip().lower(), value)
    if kind in ("number", "integer") and isinstance(value, str):
        txt = value.strip().replace(" ", "").replace("\xa0", "").replace(" ", "").replace(",", ".").rstrip("%")
        try:
            num = float(txt)
        except ValueError:
            return value
        return int(num) if kind == "integer" and num.is_integer() else num if kind == "number" else value
    if kind == "integer" and isinstance(value, float) and value.is_integer():
        return int(value)
    if kind == "boolean" and isinstance(value, str):
        low = value.strip().lower()
        if low in ("true", "oui", "yes", "vrai", "go"):
            return True
        if low in ("false", "non", "no", "faux", "no-go", "nogo"):
            return False
    if kind == "string" and isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    return value


# ---------------------------------------------------------------- conditions (§ 2.4)


def _get(outputs: dict, ref: str):
    """``step:s3.go`` → outputs["s3"]["go"]; ``step:s2.rows`` → a table's rows; missing → None."""
    m = re.match(r"^step:(s[1-9][0-9]?)(?:\.([a-z][a-z0-9_]{0,31}))?$", ref or "")
    if not m:
        return None
    val = outputs.get(m.group(1))
    if m.group(2) is None:
        return val
    return val.get(m.group(2)) if isinstance(val, dict) else None


def _compare(left, op: str, right) -> bool:
    if op == "empty":
        return left in (None, "", [], {})
    if op == "not_empty":
        return left not in (None, "", [], {})
    if op == "eq":
        return left == right or (isinstance(left, str) and isinstance(right, str) and left.lower() == right.lower())
    if op == "ne":
        return not _compare(left, "eq", right)
    if op == "in":
        return isinstance(right, list) and any(_compare(left, "eq", r) for r in right)
    if op in ("gt", "gte", "lt", "lte"):
        if not isinstance(left, (int, float)) or isinstance(left, bool) or not isinstance(right, (int, float)):
            return False
        return {"gt": left > right, "gte": left >= right, "lt": left < right, "lte": left <= right}[op]
    return False


def evaluate(when: dict | None, outputs: dict) -> bool:
    """Whether a step runs. ``any``: one element of a list (a table's rows, a json list) checks {field, op, value}."""
    if not when:
        return True
    left = _get(outputs, when["ref"])
    if when["op"] == "any":
        sub = when["value"]
        items = left if isinstance(left, list) else []
        return any(isinstance(it, dict) and _compare(it.get(sub["field"]), sub["op"], sub.get("value")) for it in items)
    return _compare(left, when["op"], when.get("value"))


def when_words(when: dict | None, lang: str = "fr") -> str:
    """The condition in words (« go = oui »), for the card's « Ignorée : … » and the editor's summary line."""
    if not when:
        return ""
    fr = lang != "en"
    sym = {"eq": "=", "ne": "≠", "gt": ">", "gte": "≥", "lt": "<", "lte": "≤", "in": "∈"}

    def show(v):
        if isinstance(v, bool):
            return ("oui" if v else "non") if fr else ("yes" if v else "no")
        if isinstance(v, list):
            return ", ".join(show(x) for x in v)
        return str(v)

    field = when["ref"].split(".", 1)[1] if "." in when["ref"] else when["ref"].split(":", 1)[-1]
    if when["op"] == "empty":
        return f"{field} {'vide' if fr else 'empty'}"
    if when["op"] == "not_empty":
        return f"{field} {'non vide' if fr else 'not empty'}"
    if when["op"] == "any":
        sub = when["value"]
        head = "au moins un" if fr else "at least one"
        return f"{head} {sub['field']} {sym.get(sub['op'], sub['op'])} {show(sub.get('value'))}"
    return f"{field} {sym.get(when['op'], when['op'])} {show(when.get('value'))}"


# ---------------------------------------------------------------- the workflow


def _list(raw, path: str, probs: _Problems, *, most: int, least: int = 0) -> list:
    if raw is None:
        raw = []
    if not isinstance(raw, list):
        probs.add(path, "type")
        return []
    if len(raw) > most:
        probs.add(path, "too_many")
        raw = raw[:most]
    if len(raw) < least:
        probs.add(path, "too_few")
    return raw


def _txt(probs: _Problems, v, limit: int, path: str, **kw) -> str:
    try:
        return _text(v, limit, path, **kw)
    except SpecError as e:
        probs.add(path, e.code)
        return ""


def _inputs(raw, probs: _Problems) -> list[dict]:
    out, seen = [], set()
    for i, item in enumerate(_list(raw, "inputs", probs, most=MAX_INPUTS)):
        p = f"inputs[{i}]"
        if not isinstance(item, dict):
            probs.add(p, "type")
            continue
        iid = item.get("id")
        if not isinstance(iid, str) or not INPUT_ID.match(iid) or iid in seen:
            probs.add(p + ".id", "bad_id" if iid not in seen else "duplicate")
            continue
        seen.add(iid)
        kind = item.get("kind") if item.get("kind") in INPUT_KINDS else None
        if kind is None:
            probs.add(p + ".kind", "bad_kind")
            continue
        rec = {"id": iid, "kind": kind, "label": _txt(probs, item.get("label"), MAX_LABEL, p + ".label", required=True),
               "required": item.get("required") is not False}  # fmt: skip
        if kind == "file":
            acc = item.get("accept") or []
            rec["accept"] = [a for a in dict.fromkeys(acc) if a in FILE_TYPES] if isinstance(acc, list) else []
            rec["multiple"] = item.get("multiple") is True
        out.append(rec)
    return out


def _columns(raw, path: str, probs: _Problems) -> list[dict]:
    out, seen = [], set()
    cols = _list(raw, path, probs, most=10, least=2)
    for i, c in enumerate(cols):
        p = f"{path}[{i}]"
        if not isinstance(c, dict) or not isinstance(c.get("key"), str) or not KEY.match(c["key"]) or c["key"] in seen:
            probs.add(p + ".key", "bad_key")
            continue
        seen.add(c["key"])
        kind = c.get("type") if c.get("type") in COLUMN_TYPES else "string"
        rec = {"key": c["key"], "label": _txt(probs, c.get("label") or c["key"], 40, p + ".label", required=True), "type": kind}
        if kind == "enum":
            vals = c.get("values")
            if (not isinstance(vals, list) or not 1 <= len(vals) <= MAX_ENUM
                    or not all(isinstance(v, str) and 0 < len(v.strip()) <= 40 for v in vals)):  # fmt: skip
                probs.add(p + ".values", "bad_enum")
                rec["type"] = "string"
            else:
                rec["values"] = list(dict.fromkeys(v.strip() for v in vals))
        out.append(rec)
    return out


def _ref_step(ref: str) -> str | None:
    m = re.match(r"^step:(s[1-9][0-9]?)(?:\.[a-z][a-z0-9_]{0,31})?$", ref or "")
    return m.group(1) if m else None


def _list_fields(step: dict) -> set[str]:
    """The list fields of a step's output a later ``each`` or ``any`` may walk (a table's ``rows``)."""
    out = step["output"]
    if out["kind"] == "table":
        return {"rows"}
    if out["kind"] == "json" and step.get("each"):
        return {"items"}  # a json step run for each item gives {"items": [one object per item]}
    if out["kind"] == "json" and out.get("schema"):
        return {k for k, v in out["schema"]["properties"].items() if v.get("type") == "array"}
    return set()


def _fields(step: dict) -> set[str]:
    out = step["output"]
    if out["kind"] == "table":
        return {"rows"}
    if out["kind"] == "json" and step.get("each"):
        return {"items"}
    if out["kind"] == "json" and out.get("schema"):
        return set(out["schema"]["properties"])
    return set()


def _value(v):
    if isinstance(v, (bool, int, float)) or v is None:
        return v
    if isinstance(v, str):
        return " ".join(v.split())[:120]
    if isinstance(v, list) and len(v) <= 12:
        return [_value(x) for x in v if isinstance(x, (str, int, float, bool))]
    return None


def _when(raw, p: str, earlier: dict, later: list[str], probs: _Problems) -> dict | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        probs.add(p, "type")
        return None
    ref = raw.get("ref")
    sid = _ref_step(ref) if isinstance(ref, str) else None
    if sid is None or sid not in earlier:
        probs.add(p + ".ref", "ref_forward" if sid else "bad_ref")
        return None
    field = ref.split(".", 1)[1] if "." in ref else None
    if field is None or field not in _fields(earlier[sid]):
        probs.add(p + ".ref", "unknown_field")
        return None
    op = raw.get("op")
    if op not in OPS:
        probs.add(p + ".op", "bad_op")
        return None
    out = {"ref": ref, "op": op}
    if op == "any":
        sub = raw.get("value")
        if field not in _list_fields(earlier[sid]) or not isinstance(sub, dict) or sub.get("op") not in OPS[:7] \
                or not isinstance(sub.get("field"), str) or not KEY.match(sub["field"]):  # fmt: skip
            probs.add(p + ".value", "bad_any")
            return None
        out["value"] = {"field": sub["field"], "op": sub["op"], "value": _value(sub.get("value"))}
    elif op not in ("empty", "not_empty"):
        out["value"] = _value(raw.get("value"))
    other = raw.get("else") or "skip"
    if other in ("skip", "stop"):
        out["else"] = other
    elif isinstance(other, str) and other.startswith("goto:") and other[5:] in later:
        out["else"] = other
    else:
        probs.add(p + ".else", "goto_backward" if isinstance(other, str) and other.startswith("goto:") else "bad_else")
        out["else"] = "skip"
    return out


def clean_workflow(raw, *, tools: list[str] | tuple[str, ...] = (), mcp_tools: list[str] | tuple[str, ...] = (),
                   strict: bool = True) -> tuple[dict | None, dict]:  # fmt: skip
    """(workflow, notes). ``tools``: the agent's built-in tools; ``mcp_tools``: its enabled MCP tools as
    ``mcp:<server>:<tool>``. ``notes``: {"forced_tools": tools an output kind added, "forced_checks": steps that write
    outside Bird and got a human check, "warnings": [...]}. ``strict``: raise ``WorkflowError`` on any problem (the
    save); else the problems come in ``notes["problems"]`` (the editor's check route)."""
    notes: dict = {"forced_tools": [], "forced_checks": [], "warnings": [], "problems": []}
    if raw is None:
        return None, notes
    probs = _Problems()
    if not isinstance(raw, dict):
        probs.add("", "type")
        if strict:
            raise WorkflowError(probs.items)
        notes["problems"] = probs.items
        return None, notes
    inputs = _inputs(raw.get("inputs"), probs)
    input_ids = {i["id"]: i for i in inputs}
    steps_raw = _list(raw.get("steps"), "steps", probs, most=MAX_STEPS, least=1)
    ids = [s.get("id") if isinstance(s, dict) else None for s in steps_raw]
    known_tools = set(tools) | set(mcp_tools) | {"search_knowledge"}  # kept whenever a base is there (runner.allowed)
    steps: list[dict] = []
    earlier: dict[str, dict] = {}
    humans = 0
    for i, s in enumerate(steps_raw):
        p = f"steps[{i}]"
        if not isinstance(s, dict):
            probs.add(p, "type")
            continue
        sid = s.get("id")
        if not isinstance(sid, str) or not STEP_ID.match(sid) or sid in earlier:
            probs.add(p + ".id", "duplicate" if sid in earlier else "bad_id")
            continue
        later = [x for x in ids[i + 1 :] if isinstance(x, str)]
        title = _txt(probs, s.get("title"), MAX_TITLE, p + ".title", required=True)
        instruction = _txt(probs, s.get("instruction"), MAX_INSTRUCTION, p + ".instruction", required=True, multiline=True)
        # inputs used: an input, the agent's sources, or an earlier step
        uses = []
        for j, u in enumerate(_list(s.get("uses"), p + ".uses", probs, most=MAX_USES)):
            q = f"{p}.uses[{j}]"
            if not isinstance(u, str):
                probs.add(q, "type")
            elif u.startswith("input:") and u[6:] in input_ids:
                uses.append(u)
            elif u == "sources" or (u.startswith("sources:") and BASE_ID.match(u[8:])):
                uses.append(u)
            elif u.startswith("step:") and u[5:] in earlier:
                uses.append(u)
            elif u.startswith("step:") and u[5:] in later:
                probs.add(q, "ref_forward", step=u[5:])
            else:
                probs.add(q, "bad_ref")
        # the output
        out_raw = s.get("output") if isinstance(s.get("output"), dict) else {}
        kind = out_raw.get("kind") if out_raw.get("kind") in OUTPUT_KINDS else None
        if kind is None:
            probs.add(p + ".output.kind", "bad_kind")
            kind = "text"
        output: dict = {"kind": kind}
        if kind == "table":
            output["columns"] = _columns(out_raw.get("columns"), p + ".output.columns", probs)
        elif kind == "json":
            output["schema"] = check_schema(out_raw.get("schema"), p + ".output.schema", 0, probs)
        elif kind == "chart":
            src = out_raw.get("from")
            sid_from = _ref_step(src) if isinstance(src, str) else None
            if sid_from is None or sid_from not in earlier or earlier[sid_from]["output"]["kind"] not in ("table", "json"):
                probs.add(p + ".output.from", "chart_source")
            else:
                output["from"] = f"step:{sid_from}"
                if f"step:{sid_from}" not in uses and len(uses) < MAX_USES:
                    uses.append(f"step:{sid_from}")
        elif kind == "sheet":
            src = out_raw.get("from")
            sid_from = _ref_step(src) if isinstance(src, str) else None
            if sid_from is not None and sid_from in earlier and earlier[sid_from]["output"]["kind"] == "table":
                output["from"] = f"step:{sid_from}"
        # the step's tools: a subset of the agent's; an output kind brings its own
        st_tools = []
        for t in _list(s.get("tools"), p + ".tools", probs, most=8):
            if not isinstance(t, str) or t in NEVER:
                probs.add(p + ".tools", "bad_tool")
            elif t in known_tools or t in FORCED_TOOL.values():
                st_tools.append(t)
            else:
                probs.add(p + ".tools", "tool_not_in_agent", tool=t[:80])
        forced = FORCED_TOOL.get(kind)
        if forced and forced not in st_tools:
            st_tools.append(forced)
        for t in st_tools:
            if t in FORCED_TOOL.values() and t not in tools and t not in notes["forced_tools"]:
                notes["forced_tools"].append(t)
        st_tools = list(dict.fromkeys(st_tools))
        # for each: an input of several files, or a list field of an earlier step (≤ 10 items at run time)
        each = s.get("each")
        if each is not None:
            ok = False
            if isinstance(each, str) and each.startswith("input:"):
                inp = input_ids.get(each[6:])
                ok = inp is not None and inp["kind"] == "file" and inp.get("multiple")
            elif isinstance(each, str) and each.startswith("step:") and "." in each:
                ref_sid = _ref_step(each)
                ok = ref_sid in earlier and each.split(".", 1)[1] in _list_fields(earlier[ref_sid])
            if not ok:
                probs.add(p + ".each", "bad_each")
                each = None
            elif each.startswith("input:") and each not in uses and len(uses) < MAX_USES:
                uses.append(each)
            elif each.startswith("step:") and each.split(".")[0] not in uses and len(uses) < MAX_USES:
                uses.append(each.split(".")[0])
        # the human check: forced on a step that writes outside Bird (an MCP tool), never removable
        chk = s.get("check") if isinstance(s.get("check"), dict) else {}
        human = chk.get("kind") == "human"
        writes = any(MCP_TOOL.match(t) for t in st_tools)
        if writes and not human:
            human = True
            notes["forced_checks"].append(sid)
        check = {"kind": "human", "ask": _txt(probs, chk.get("ask"), MAX_ASK, p + ".check.ask")} if human else {"kind": "none"}
        if writes:
            check["forced"] = True
        humans += human
        step = {"id": sid, "title": title, "instruction": instruction, "uses": list(dict.fromkeys(uses)),
                "tools": st_tools, "each": each, "output": output, "check": check,
                "when": _when(s.get("when"), p + ".when", earlier, later, probs)}  # fmt: skip
        steps.append(step)
        earlier[sid] = step
    deliverable = []
    for j, d in enumerate(_list(raw.get("deliverable"), "deliverable", probs, most=MAX_DELIVERABLE)):
        if isinstance(d, str) and d in earlier and d not in deliverable:
            deliverable.append(d)
        else:
            probs.add(f"deliverable[{j}]", "bad_ref")
    if steps and not deliverable:
        deliverable = [steps[-1]["id"]]
    if humans > HUMAN_ADVISED:
        notes["warnings"].append({"path": "steps", "code": "many_checks", "n": humans})
    if probs.items:
        if strict:
            raise WorkflowError(probs.items)
        notes["problems"] = probs.items
    if not steps:
        return None, notes
    return {"inputs": inputs, "steps": steps, "deliverable": deliverable}, notes


def summary(wf: dict | None, lang: str = "fr") -> dict:
    """What a card says of a workflow: {steps, checks, deliverable: [kinds]} (« 4 étapes · 1 validation · Word »)."""
    if not wf:
        return {"steps": 0, "checks": 0, "deliverable": []}
    by_id = {s["id"]: s for s in wf["steps"]}
    return {"steps": len(wf["steps"]), "checks": sum(1 for s in wf["steps"] if s["check"]["kind"] == "human"),
            "deliverable": [by_id[d]["output"]["kind"] for d in wf["deliverable"] if d in by_id]}  # fmt: skip


def diff(before: dict | None, after: dict | None) -> list[dict]:
    """Step by step what changed (« +1 étape : Vérifier · validation ajoutée à l'étape 2 »): [{op, id, title,
    fields?}]. ``op``: added | removed | changed | moved."""
    b = {s["id"]: (i, s) for i, s in enumerate((before or {}).get("steps") or [])}
    a = {s["id"]: (i, s) for i, s in enumerate((after or {}).get("steps") or [])}
    out = []
    for sid, (i, s) in a.items():
        if sid not in b:
            out.append({"op": "added", "id": sid, "title": s["title"]})
            continue
        j, old = b[sid]
        fields = [k for k in ("title", "instruction", "uses", "tools", "each", "output", "check", "when") if old.get(k) != s.get(k)]
        if fields:
            out.append({"op": "changed", "id": sid, "title": s["title"], "fields": fields})
        elif i != j:
            out.append({"op": "moved", "id": sid, "title": s["title"]})
    for sid, (_, s) in b.items():
        if sid not in a:
            out.append({"op": "removed", "id": sid, "title": s["title"]})
    if (before or {}).get("inputs") != (after or {}).get("inputs"):
        out.append({"op": "changed", "id": "inputs", "title": "inputs", "fields": ["inputs"]})
    if (before or {}).get("deliverable") != (after or {}).get("deliverable"):
        out.append({"op": "changed", "id": "deliverable", "title": "deliverable", "fields": ["deliverable"]})
    return out
