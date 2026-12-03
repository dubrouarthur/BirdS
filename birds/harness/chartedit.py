"""Follow-up edits of the chart shown in the previous answer: a new version, never « c'est fait » in words.

Live (02/12/2026, owner): « Fais un graphique : ventes par trimestre, T1 120, … » then « Change la couleur des
barres en bleu pour T1, vert pour T2, orange pour T3 et rouge pour T4. » — the model printed the chart's internal
syntax as text (« [Chart: « Ventes par trimestre »] Type: bar Colonnes: … Lignes: T1, 120, bleu … ») and no chart
was shown. Here:

- ``previous_chart``: the chart of the previous answer, read back from the server's memo (never the model's text);
- the ``edit_chart`` tool (birds/tools.py): a structured edit the model fills ({colors, type, horizontal, sort,
  title, unit, add, remove, set, rename}), validated here against the previous chart (labels, colours, numbers);
  ``apply_edit`` makes the new version through the same checks as make_chart (``normalize_chart``);
- ``parse_edit``: the user's own words read as such an edit when every part is understood (« bleu pour T1, vert
  pour T2 », « trie par valeur », « en barres horizontales »). A hint for the router and the harness's prefill, the
  same role as ``figures_in`` for a first chart; the model fills the edit when the words are not that plain;
- ``leaked_chart``: a chart written as text in the answer (the memo syntax, « Type: bar Colonnes: … », or the tool's
  JSON) becomes the chart, and the text is never shown (as the canvas does with JSON written in the answer);

Colours: named colours (FR/EN) map to the design system's palette keys; the browser draws them with CSS classes
(strict CSP), light and dark, at least 3:1 against the card (tests/test_chartedit.py measures it). Pure, no I/O.
"""

from __future__ import annotations

import copy
import json
import re
import unicodedata

from birds.harness.guard import ToolError

# ---------------------------------------------------------------- colours

COLORS = ("blue", "orange", "green", "yellow", "pink", "purple", "grey", "red", "teal", "brown", "black")
# the source line of a public series (get_statistics: tools/opendata/stats.py), as the app sends it back
DATA_SOURCE_KEYS = ("label", "dataset", "url", "license", "license_url", "updated", "subtitle", "note")
# the hex of each key, light and dark themes (static/app.css --paint-*): the xlsx export uses the light one
HEX = {
    # the series hues of the design system, deepened where needed so that each one is at least 3:1 on the card
    "light": {"blue": "#1e5bd8", "orange": "#d4561f", "green": "#12855c", "yellow": "#a87400", "pink": "#c94a7e",
              "purple": "#6250d6", "grey": "#7a808c", "red": "#d1342f", "teal": "#0b7f91", "brown": "#9a5b2e",
              "black": "#2b2d33"},
    "dark": {"blue": "#5b8def", "orange": "#e0682f", "green": "#1fa874", "yellow": "#d19a12", "pink": "#dd5f8f",
             "purple": "#9085e9", "grey": "#8a93a5", "red": "#e5534b", "teal": "#2aa9bd", "brown": "#b97a4a",
             "black": "#d9dbe0"},
}  # fmt: skip
NAMES = {
    "fr": {"blue": "bleu", "orange": "orange", "green": "vert", "yellow": "jaune", "pink": "rose", "purple": "violet",
           "grey": "gris", "red": "rouge", "teal": "turquoise", "brown": "marron", "black": "noir"},
    "en": {k: k for k in COLORS},
}  # fmt: skip
# longest first: « bleu-vert » is teal, not blue
_COLOR_WORDS = (
    ("teal", r"bleu[- ]vert|turquoise|cyan|teal"),
    ("blue", r"bleu(?:e|s|es)?|blue|azur|navy|marine"),
    ("green", r"vert(?:e|s|es)?|green|kaki"),
    ("orange", r"orang[ée](?:e|s|es)?|oranges?"),
    ("red", r"rouges?|red|bordeaux|carmin"),
    ("yellow", r"jaunes?|yellow|dor[ée]e?s?|gold(?:en)?|ambre|amber"),
    ("purple", r"violet(?:te|s|tes)?|purple|mauve|lilas|violet"),
    ("pink", r"roses?|pink|fuchsia|magenta"),
    ("grey", r"gris(?:e|es)?|gr[ae]y|neutre|neutral"),
    ("brown", r"marrons?|brun(?:e|s|es)?|brown|chocolat"),
    ("black", r"noir(?:e|s|es)?|black"),
)
_COLOR_RX = re.compile(r"\b(?:" + "|".join(f"(?P<{k}>{rx})" for k, rx in _COLOR_WORDS) + r")\b", re.I)


def color_key(word) -> str | None:
    """« bleu », « Blue », « verte » -> a palette key; a key itself is accepted; None otherwise."""
    w = " ".join(str(word or "").split()).strip().lower()
    if w in COLORS:
        return w
    if w == "gray":
        return "grey"
    m = _COLOR_RX.fullmatch(w)
    return next((k for k, v in m.groupdict().items() if v), None) if m else None


# ---------------------------------------------------------------- labels

_ORD = r"(?:er|re|e|eme|ème|nd|rd|th|st)?"


def fold(text) -> str:
    t = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^\w%€$]+", " ", t).split())


def canon(label) -> str:
    """One key per label: case, accents, « Q1 » / « 1er trimestre » / « trimestre 1 » -> « t1 »."""
    t = fold(label)
    m = re.fullmatch(rf"(?:q|t)\s?([1-4])|([1-4]){_ORD}\s*(?:trimestre|quarter)|(?:trimestre|quarter)\s*([1-4])", t)
    if m:
        return "t" + next(g for g in m.groups() if g)
    return t


def _find_label(name, labels: list[str]) -> int | None:
    k = canon(name)
    for i, lab in enumerate(labels):
        if canon(lab) == k:
            return i
    return None


_ALL = re.compile(
    r"^(?:\*|all|every|toutes?|tous|tout|toutes les barres|all bars|les barres|barres|bars|the bars|le graphique|"
    r"graphique|chart|the chart|ensemble|everything|(?:toutes )?les autres(?: barres)?|the others?(?: bars)?|"
    r"others?|autres)$",
    re.I,
)


# ---------------------------------------------------------------- the previous chart, from the server's memo

_MEMO_CHART = re.compile(
    r"(?:graphique affiché|chart shown) : « (?P<title>[^»]*) » \((?P<type>[a-z_]+)(?:, (?P<unit>[^)]*))?\) "
    r"(?:colonnes|columns) (?P<cols>.*?)(?: \{(?P<state>[^}]*)\})? — (?P<rows>[^\n\]|]+)"
)


def _num(text: str):
    t = text.strip()
    if t in ("–", "-", ""):
        return None
    try:
        v = float(t)
    except ValueError:
        return None
    return int(v) if v.is_integer() and "." not in t and "e" not in t.lower() else v


def parse_memo_chart(text: str) -> dict | None:
    """The last chart line of a memo (birds.harness.history.chart_line) as a chart spec, or None."""
    found = list(_MEMO_CHART.finditer(str(text or "")))
    if not found:
        return None
    m = found[-1]
    cols = [c.strip() for c in m.group("cols").split(" / ")]
    if len(cols) < 2:
        return None
    rows = []
    for part in m.group("rows").rstrip(" …").split(" ; "):
        part = part.strip()
        if not part or part.endswith("…"):
            continue
        label, _, vals = part.rpartition(" ")
        if not label:
            return None
        nums = [_num(v) for v in vals.split("/")]
        if len(nums) != len(cols) - 1 or all(v is None for v in nums):
            return None
        rows.append([label, *nums])
    if not rows:
        return None
    spec = {"title": m.group("title"), "type": m.group("type"), "unit": (m.group("unit") or "").strip(),
            "columns": cols, "rows": rows, "version": 1}  # fmt: skip
    for item in (m.group("state") or "").split(" ; "):
        item = item.strip()
        if item.startswith(("couleurs ", "séries ")):
            kind = "points" if item.startswith("couleurs ") else "series"
            pairs = {}
            for pair in item.split(" ", 1)[1].split(", "):
                k, _, v = pair.rpartition("=")
                if k and v in COLORS:
                    pairs[k] = v
            spec.setdefault("colors", {})[kind] = pairs
        elif item == "horizontal":
            spec["horizontal"] = True
        elif re.fullmatch(r"v\d{1,3}", item):
            spec["version"] = int(item[1:])
        elif item.startswith("src="):
            spec["source"] = item[4:]
    return spec


def _provider_hosts() -> set[str]:
    """The hosts of the open-data providers the chart tools cite (stats.py, finance.py): the only ones a chart sent
    back by the page may name as its source (a page cannot make a figure « official » by naming a source)."""
    from urllib.parse import urlsplit

    from birds.harness.tools.opendata import finance, sources

    hosts: set[str] = set()

    def walk(v):
        if isinstance(v, str) and v.startswith("https://"):
            hosts.add(urlsplit(v).hostname or "")
        elif isinstance(v, dict):
            for x in v.values():
                walk(x)

    for mod in (sources, finance):
        for name, v in vars(mod).items():
            if name.isupper():
                walk(v)
    hosts.discard("")
    return hosts


def data_source(raw) -> dict | None:
    """The data_source of a chart sent back by the page, kept only when it names one of the providers' own pages
    (https, a known host) with a label: the edited version then keeps its source line and licence (audit 4: the
    World Bank series became « Chiffres fournis par Bird, non vérifiés » after « Passe en barres »)."""
    from urllib.parse import urlsplit

    if not isinstance(raw, dict) or not isinstance(raw.get("label"), str) or not raw["label"].strip():
        return None
    url = str(raw.get("url") or "")
    if not url.startswith("https://") or (urlsplit(url).hostname or "") not in _provider_hosts():
        return None
    out = {k: str(raw[k])[:300] for k in DATA_SOURCE_KEYS if isinstance(raw.get(k), str) and raw[k].strip()}
    lic = out.get("license_url", "")
    if lic and not lic.startswith("https://"):
        out.pop("license_url")
    return out


def previous_chart(history: list[dict] | None) -> dict | None:
    """The chart the previous answer showed, with where its numbers came from; None otherwise. Its rows are the
    structured chart the app sends back with that answer (birds.harness.followup.previous_chart: every row, never
    the memo line capped at history.CHART_CAP); the memo line is read only for an app that does not send it."""
    from birds.harness import followup
    from birds.harness.tools.chart import _numbers_in

    msgs = [m for m in history or [] if m.get("role") in ("user", "assistant")]
    if not msgs or msgs[-1].get("role") != "assistant":
        return None
    last = msgs[-1]
    memo = parse_memo_chart(str(last.get("content") or "") + "\n" + str(last.get("memo") or ""))
    sent = followup.previous_chart(history)
    if sent is not None:
        spec = {"version": 1, **sent, "unit": sent.get("unit") or ""}
        raw = last["chart"]
        if raw.get("source") in ("request", "file", "web", "data", "example", "answer", "model"):
            spec["source"] = raw["source"]
        if spec.get("source") == "data" and (ds := data_source(raw.get("data_source"))):
            spec["data_source"] = ds  # its provider, licence and dataset: the next version keeps its source line
        # the state the app sends with it (app.js m.chart), checked: palette keys on labels and series it has
        colors = raw.get("colors") if isinstance(raw.get("colors"), dict) else {}
        for kind, names in (("points", {str(r[0]) for r in spec["rows"]}), ("series", set(spec["columns"][1:]))):
            got = colors.get(kind)
            keep = {k: v for k, v in got.items() if k in names and v in COLORS} if isinstance(got, dict) else {}
            if keep:
                spec.setdefault("colors", {})[kind] = keep
        if raw.get("horizontal") is True and spec["type"] == "bar":
            spec["horizontal"] = True
        v = raw.get("version")
        if isinstance(v, int) and not isinstance(v, bool) and 1 < v < 1000:
            spec["version"] = v
        if memo is not None and canon(memo.get("title")) == canon(spec.get("title")):
            # an app that sends the rows only: the state the memo kept (colours, horizontal, version)
            for k in ("colors", "horizontal", "version", "source"):
                if k in memo and (k not in spec or (k == "version" and spec[k] == 1)):
                    spec[k] = memo[k]
    elif memo is not None:
        spec = memo
    else:
        return None
    if not spec.get("source"):
        # the numbers of a plain first chart: the user's own when every one is in the request that asked for it
        ask = next((str(m.get("content") or "") for m in reversed(msgs) if m.get("role") == "user"), "")
        seen = _numbers_in(ask)
        values = [float(v) for r in spec["rows"] for v in r[1:] if v is not None]
        spec["source"] = "request" if values and all(v in seen for v in values) else "model"
    return spec


# ---------------------------------------------------------------- the edit

EDIT_KEYS = ("colors", "type", "horizontal", "sort", "title", "unit", "add", "remove", "set", "rename", "reset_colors")
TYPES = ("bar", "line", "pie")
_TYPE_ALIASES = {"barres": "bar", "bars": "bar", "histogramme": "bar", "column": "bar", "courbe": "line",
                 "ligne": "line", "lines": "line", "camembert": "pie", "secteurs": "pie", "donut": "pie",
                 "hbar": "bar", "horizontal": "bar"}  # fmt: skip


def _err(msg: str, spec: dict | None = None) -> ToolError:
    labels = ", ".join(str(r[0]) for r in (spec or {}).get("rows", [])[:12])
    hint = f" The chart's labels are: {labels}." if labels else ""
    return ToolError(
        f"invalid arguments for edit_chart: {msg}.{hint} Call edit_chart again with corrected arguments, for example "
        '{"colors": {"T1": "blue", "T2": "green"}} or {"sort": "desc"} or {"type": "line"}'
    )


def _row_values(raw, n: int, lang: str, spec: dict) -> list:
    from birds.harness.tools.chart import NotANumber, chart_number

    vals = raw if isinstance(raw, list) else [raw]
    out = []
    for v in vals[:n]:
        try:
            out.append(chart_number(v, lang)[0])
        except NotANumber:
            raise _err(f"{str(v)[:30]!r} is not a number", spec) from None
    if not out or all(v is None for v in out):
        raise _err("a value is missing", spec)
    return out + [None] * (n - len(out))


def _pairs(value) -> list[tuple]:
    """{"T5": 230} or [["T5", 230]] or [{"label": "T5", "value": 230}] -> [("T5", [230])]."""
    out = []
    if isinstance(value, dict):
        return [(k, v) for k, v in value.items()]
    for item in value if isinstance(value, list) else []:
        if isinstance(item, list | tuple) and len(item) >= 2:
            out.append((item[0], list(item[1:]) if len(item) > 2 else item[1]))
        elif isinstance(item, dict) and ("label" in item or "name" in item):
            out.append((item.get("label", item.get("name")), item.get("value", item.get("values"))))
    return out


def apply_edit(prev: dict, edit: dict, lang: str = "fr", request: str = "") -> tuple[dict, list[str]]:
    """(the new chart spec, the change codes). The previous chart is never changed in place. Raises ToolError
    naming the labels and colours when the edit does not fit the chart."""
    from birds.harness.tools.chart import _numbers_in, normalize_chart

    if not isinstance(edit, dict) or not any(edit.get(k) not in (None, "", [], {}) for k in EDIT_KEYS):
        raise _err("give at least one change: colors, type, horizontal, sort, title, unit, add, remove, set or rename",
                   prev)  # fmt: skip
    rows = copy.deepcopy(prev["rows"])
    columns = list(prev["columns"])
    n = len(columns) - 1
    labels = lambda: [str(r[0]) for r in rows]  # noqa: E731
    changes: list[str] = []
    colors = copy.deepcopy(prev.get("colors") or {})
    points, series = dict(colors.get("points") or {}), dict(colors.get("series") or {})
    added_values: list[float] = []
    for old, new in _pairs(edit.get("rename")):
        i = _find_label(old, labels())
        if i is None:
            raise _err(f"no label {str(old)[:30]!r} to rename", prev)
        new = " ".join(str(new).split())[:60]
        if not new:
            raise _err("a new label is empty", prev)
        for d in (points,):
            if rows[i][0] in d:
                d[new] = d.pop(rows[i][0])
        rows[i][0] = new
        changes.append("labels")
    for label, vals in _pairs(edit.get("set")):
        i = _find_label(label, labels())
        if i is None:
            raise _err(f"no label {str(label)[:30]!r} to change (use add for a new one)", prev)
        new_vals = _row_values(vals, n, lang, prev)
        rows[i] = [rows[i][0], *[nv if nv is not None else ov for nv, ov in zip(new_vals, rows[i][1:], strict=False)]]
        added_values += [float(v) for v in new_vals if v is not None]
        changes.append("values")
    for label, vals in _pairs(edit.get("add")):
        label = " ".join(str(label).split())[:60]
        if not label:
            raise _err("a new label is empty", prev)
        new_vals = _row_values(vals, n, lang, prev)
        i = _find_label(label, labels())
        if i is not None:
            rows[i] = [rows[i][0], *new_vals]
        else:
            rows.append([label, *new_vals])
        added_values += [float(v) for v in new_vals if v is not None]
        changes.append("values")
    remove = edit.get("remove")
    for label in remove if isinstance(remove, list) else [remove] if remove else []:
        i = _find_label(label, labels())
        if i is None:
            raise _err(f"no label {str(label)[:30]!r} to remove", prev)
        points.pop(rows[i][0], None)
        rows.pop(i)
        changes.append("values")
    if not rows:
        raise _err("a chart needs at least one row", prev)
    if added_values:
        # nothing invented: a number added or changed is one the user wrote in this request
        seen = _numbers_in(request)
        made_up = [v for v in added_values if v not in seen]
        if made_up:
            raise _err(f"{made_up[0]:g} is not in the user's message: only add or change numbers the user gave", prev)
    sort = str(edit.get("sort") or "").strip().lower()
    if sort:
        if sort not in ("desc", "asc", "label"):
            raise _err("sort is desc, asc or label", prev)
        if sort == "label":
            rows.sort(key=lambda r: canon(r[0]))
        elif len(rows) > 1:
            # by value: the same order as the chips' « Trie par valeur » (followup.apply_chart_edit)
            from birds.harness import followup

            got = followup.apply_chart_edit({"title": "", "type": "bar", "columns": columns, "rows": rows},
                                            {"op": "sort", "desc": sort == "desc"})  # fmt: skip
            rows = got["rows"] if got else rows
        changes.append("sort")
    kind = prev.get("type") if prev.get("type") in TYPES else "bar"
    want = edit.get("type")
    if want:
        w = str(want).strip().lower()
        w = _TYPE_ALIASES.get(w, w)
        if w not in TYPES:
            raise _err("type is bar, line or pie", prev)
        if str(want).strip().lower() in ("hbar", "horizontal") and edit.get("horizontal") is None:
            edit = {**edit, "horizontal": True}
        if w != kind:
            kind = w
            changes.append("type")
    horizontal = bool(prev.get("horizontal"))
    if edit.get("horizontal") is not None:
        h = edit.get("horizontal")
        h = h if isinstance(h, bool) else str(h).strip().lower() in ("true", "yes", "oui", "1", "horizontal")
        if h != horizontal or (h and kind != prev.get("type")):
            changes.append("horizontal")
        horizontal = h
        if h and kind != "bar":
            kind = "bar"
            if "type" not in changes:
                changes.append("type")
    title = " ".join(str(edit.get("title") or "").split())[:120]
    if title and title != prev.get("title"):
        changes.append("title")
    unit = edit.get("unit")
    if unit is not None and " ".join(str(unit).split())[:12] != (prev.get("unit") or ""):
        changes.append("unit")
    if edit.get("reset_colors"):
        points, series = {}, {}
        changes.append("colors")
    asked = edit.get("colors")
    if asked not in (None, "", {}, []):
        if not isinstance(asked, dict):
            if isinstance(asked, list):
                asked = {str(x.get("label") or x.get("target") or ""): x.get("color") for x in asked if isinstance(x, dict)}
            else:
                asked = {"all": asked}
        # « T4 en orange et les autres barres en gris »: every bar first, then the ones named
        for target, word in sorted(asked.items(), key=lambda kv: not _ALL.match(fold(kv[0]))):
            key = color_key(word)
            if key is None:
                raise _err(f"{str(word)[:20]!r} is not a colour; use one of {', '.join(COLORS)}", prev)
            i = _find_label(target, labels())
            j = next((j for j, c in enumerate(columns[1:]) if canon(c) == canon(target)), None)
            if i is not None:
                points[rows[i][0]] = key
            elif j is not None and n > 1:
                series[columns[j + 1]] = key
            elif _ALL.match(fold(target)) or (j is not None and n == 1):
                if n > 1 and kind != "pie":
                    series = {c: key for c in columns[1:]}
                else:
                    points = {str(r[0]): key for r in rows}
            else:
                raise _err(f"no label or series {str(target)[:30]!r} to colour", prev)
        changes.append("colors")
    if not changes:
        raise _err("this edit changes nothing on the chart", prev)
    args = {"title": title or prev.get("title") or "", "type": kind, "columns": columns, "rows": rows,
            "unit": prev.get("unit") if unit is None else unit}  # fmt: skip
    spec, _ = normalize_chart(args, lang, request, explicit=True)
    keep = {str(r[0]) for r in spec["rows"]}
    colors = {}
    if points := {k: v for k, v in points.items() if k in keep}:
        colors["points"] = points
    if series := {k: v for k, v in series.items() if k in spec["columns"][1:]}:
        colors["series"] = series
    if colors:
        spec["colors"] = colors
    if horizontal and spec["type"] == "bar":
        spec["horizontal"] = True
    spec["version"] = int(prev.get("version") or 1) + 1
    spec["edits"] = list(dict.fromkeys(changes))
    spec["source"] = prev.get("source") or "model"
    if added_values and spec["source"] == "data":
        spec["source"] = "request"  # an official series with the user's own numbers in it: no longer the source's
    if prev.get("data_source") and spec["source"] == "data":
        spec["data_source"] = prev["data_source"]
    return spec, spec["edits"]


def edit_chart(args: dict, ctx) -> str:
    """The tool: a new version of the chart of the previous answer, shown in the chat."""
    from birds.harness.tools.chart import MAX_CHARTS

    prev = getattr(ctx, "prev_chart", None)
    if not prev:
        raise ToolError("no chart was shown in the previous answer: call make_chart with the figures instead")
    if len(ctx.charts) >= MAX_CHARTS:
        raise ToolError(f"at most {MAX_CHARTS} charts per request: answer the user now")
    spec, changes = apply_edit(prev, args, ctx.lang, ctx.request)
    spec = {"id": f"c{len(ctx.charts) + 1}", **spec}
    ctx.charts.append(spec)
    if (spec.get("data_source") or {}).get("url"):  # an official series: the answer cites its provider again
        from birds.harness.tools.opendata import http

        http.cite(ctx, spec["data_source"]["url"])
    ctx.step_info = {"chart": spec["id"], "values": len(spec["rows"]), "series": len(spec["columns"]) - 1,
                     "type": spec["type"], "version": spec["version"], "edits": changes}  # fmt: skip
    return (
        f"Chart updated and displayed to the user as version {spec['version']} (do not quote this note): "
        f"{', '.join(changes)} changed. Do not draw it again, list its figures or describe its syntax: say in one "
        "short sentence what changed."
    )


_DESCRIBE = {
    "fr": {"head": "Voici la version {n} du graphique", "colors": "{what}", "sort": "barres triées par valeur",
           "type": "en {kind}", "horizontal": "barres horizontales", "title": "titre « {title} »",
           "values": "valeurs mises à jour", "labels": "libellés renommés", "unit": "unité {unit}",
           "kinds": {"bar": "barres", "line": "courbe", "pie": "camembert"}, "pair": "{k} en {c}"},
    "en": {"head": "Here is version {n} of the chart", "colors": "{what}", "sort": "bars sorted by value",
           "type": "as a {kind}", "horizontal": "horizontal bars", "title": "title « {title} »",
           "values": "values updated", "labels": "labels renamed", "unit": "unit {unit}",
           "kinds": {"bar": "bar chart", "line": "line chart", "pie": "pie chart"}, "pair": "{k} {c}"},
}  # fmt: skip


def describe(spec: dict, lang: str = "fr") -> str:
    """One sentence on what the new version changed, from the spec itself (« Voici la version 2 du graphique : T1
    en bleu, T2 en vert… »): the harness's words when the model wrote none of its own."""
    lg = "en" if lang == "en" else "fr"
    d = _DESCRIBE[lg]
    parts = []
    for e in spec.get("edits") or []:
        if e == "colors":
            pts = (spec.get("colors") or {}).get("points") or (spec.get("colors") or {}).get("series") or {}
            if pts:
                parts.append(", ".join(d["pair"].format(k=k, c=NAMES[lg].get(v, v)) for k, v in list(pts.items())[:8]))
        elif e == "type":
            parts.append(d["type"].format(kind=d["kinds"].get(spec.get("type"), spec.get("type"))))
        elif e in ("sort", "horizontal", "values", "labels"):
            parts.append(d[e])
        elif e == "title":
            parts.append(d["title"].format(title=spec.get("title")))
        elif e == "unit":
            parts.append(d["unit"].format(unit=spec.get("unit") or "—"))
    head = d["head"].format(n=int(spec.get("version") or 2))
    return head + (" : " if lg == "fr" else ": ") + " ; ".join(parts) + "." if parts else head + "."


# ---------------------------------------------------------------- the user's words read as an edit (a hint)

_VERB = re.compile(
    r"\b(?:change\w*|modifi\w*|mets|mettez|met|passe\w*|colore\w*|colorie\w*|peins|repeins|utilise|applique\w*|"
    r"remplace\w*|fais|faites|refais|affiche\w*|montre\w*|trie\w*|tri|classe\w*|ordonne\w*|range\w*|renomme\w*|"
    r"ajoute\w*|rajoute\w*|retire\w*|supprime\w*|enl[eè]ve\w*|corrige\w*|inverse\w*|bascule\w*|transforme\w*|"
    r"make|change|set|color|colour|paint|use|turn|switch|sort|order|rank|rename|add|remove|delete|drop|fix|show|"
    r"put|flip)\b",
    re.I,
)
_CHART_WORD = re.compile(
    r"\b(?:graphiques?|graphes?|courbes?|camemberts?|histogrammes?|diagrammes?|barres?|b[âa]tons|secteurs|"
    r"couleurs?|colou?rs?|charts?|graphs?|bars?|slices?|parts?|titre|title|l[ée]gendes?|legends?|axes?|valeurs?|values?|"
    r"s[ée]ries?)\b",
    re.I,
)
_SORT = re.compile(
    r"\b(?:trie\w*|tri|classe\w*|ordonne\w*|range\w*|sort\w*|order\w*|rank\w*)\b(?P<rest>[^.;\n]{0,60})", re.I
)
_ASC = re.compile(r"(?<!d[ée])croissant|plus\s+petit|plus\s+bas|ascending|\basc\b|lowest|smallest", re.I)
# « du plus grand au plus petit », « from largest to smallest »: the extreme named FIRST gives the order, whatever
# words follow (live 02/12/2026: « trie du plus grand au plus petit » was sorted ascending, as « plus petit » matched)
_LOW = r"(?:plus\s+(?:petit|bas|faible)e?s?|moins\s+(?:grand|[ée]lev[ée]|fort|important)e?s?|smallest|lowest|least|minimum)"
_HIGH = (r"(?:plus\s+(?:grand|haut|fort|gros|[ée]lev[ée]|important)e?s?|largest|highest|biggest|greatest|most|"
         r"maximum)")
_RANGE = re.compile(rf"\b(?:du|de\s+la|de|from(?:\s+the)?)\s+(?P<a>{_LOW}|{_HIGH})\b[^.;\n]{{0,30}}?"
                    rf"\b(?:au|à\s+la|à|a|to(?:\s+the)?)\s+(?P<b>{_LOW}|{_HIGH})\b", re.I)  # fmt: skip
_DESC = re.compile(r"\bd[ée]croissant\w*|\bdescending\b|\bdesc\b|\b(?:highest|largest|biggest)\s+first\b", re.I)


def ascending(text: str) -> bool | None:
    """The order a sort asks for: True ascending, False descending, None not said. « du X au Y » / « from X to Y »
    is read by its first extreme; then the words croissant / décroissant / ascending / descending."""
    m = _RANGE.search(text or "")
    if m:
        return bool(re.fullmatch(_LOW, m.group("a"), re.I))
    if _DESC.search(text or ""):
        return False
    if _ASC.search(text or ""):
        return True
    return None
_ALPHA = re.compile(r"alphab[ée]t\w*|par\s+(?:nom|libell[ée])|by\s+(?:name|label)|a\s*(?:→|->|à|to)\s*z", re.I)
_HORIZONTAL = re.compile(r"\bhorizonta\w*|\bcouch[ée]e?s\b|\bsideways\b", re.I)
_VERTICAL = re.compile(r"\bverticale?s?\b|\bvertically\b|\bdebout\b", re.I)
_TITLE = re.compile(
    r"\b(?:titre|title|intitul[ée]|renomme\s+(?:le\s+)?graphique|rename\s+(?:the\s+)?chart|appelle[- ]le|"
    r"call\s+it|name\s+it)\b\s*(?:du\s+graphique\s+|of\s+the\s+chart\s+)?(?:en|par|à|a|:|=|to|as)?\s*"
    r"[«\"“']\s*(?P<t>[^»\"”']{2,100}?)\s*[»\"”']",
    re.I,
)
_TITLE_BARE = re.compile(
    r"\b(?:titre|title)\s*(?::|=)\s*(?P<t>[^\n.;]{2,100})$|\b(?:change|mets|modifie|set|change)\s+(?:le\s+|the\s+)?"
    r"(?:titre|title)\s+(?:en|par|à|to|as)\s+(?P<u>[^\n.;]{2,100})$",
    re.I,
)
_UNIT = re.compile(r"\b(?:unit[ée]|unit)\s*(?::|=|en|to|in)?\s*(?P<u>%|k€|M€|Md€|€|\$|£|[A-Za-zéû€$]{1,10})\b", re.I)
# a label: a first word, then up to three words that do not start with a digit (« T5 », « Île-de-France », « Q1 »)
_LAB = r"(?P<label>[^\d\s:,;=][^\s:,;=]*(?:\s+[^\s:,;=\d][^\s:,;=]*){0,3}?)"
_NUM = r"(?P<num>[-+]?\d+(?:[.,]\d+)?)\b"
_ADD = re.compile(
    r"\b(?:ajoute\w*|rajoute\w*|add|append|include)\s+(?:une?\s+(?:valeur|barre|point|ligne|colonne)\s+|"
    r"(?:a|an)\s+(?:value|bar|point|row)\s+|(?:le|la|les|the)\s+)?(?:pour\s+|for\s+)?"
    + _LAB + r"(?:\s*[:=]\s*|\s+(?:(?:à|a|avec|with|at|of|de)\s+)?)" + _NUM,
    re.I,
)
_SET = re.compile(
    r"\b(?:mets|met|passe|change|corrige|modifie|set|change|update|fix)\s+(?:la\s+valeur\s+de\s+|the\s+value\s+of\s+|"
    r"le\s+|la\s+|les\s+)?" + _LAB + r"\s*(?:à|a|=|:|to|en)\s*" + _NUM,
    re.I,
)
_REMOVE = re.compile(
    r"\b(?:retire\w*|supprime\w*|enl[eè]ve\w*|remove|delete|drop|exclude|ôte)\s+(?:la\s+barre\s+|le\s+point\s+|"
    r"la\s+valeur\s+|the\s+bar\s+|the\s+value\s+|le\s+|la\s+|les\s+|the\s+)?(?P<label>[^\s,;.]+(?:\s+\d{4})?)",
    re.I,
)
_RENAME = re.compile(
    r"\b(?:renomme\w*|rename)\s+(?P<old>[^\s,;.]+(?:\s+\d{4})?)\s+(?:en|to|as)\s+[«\"“']?(?P<new>[^»\"”',;.\n]{1,40})",
    re.I,
)
_SPLIT = re.compile(r"\s*(?:[,;\n]|\bet\b|\band\b|\bpuis\b|\bthen\b|\.\s)\s*", re.I)
_FILLER = re.compile(
    r"^(?:(?:change\w*|modifie\w*|mets|met|remplace\w*|set|make|put)\s*(?:le|la|les|the)?|s'?il\s+te\s+pla[iî]t|s'?il\s+vous\s+pla[iî]t|stp|svp|please|merci|thanks?|thank\s+you|ok|oui|yes|"
    r"(?:change\w*|modifie\w*|mets|met)?\s*(?:la|les|the)?\s*(?:couleurs?|colou?rs?)\s*(?:des|du|of\s+the|de\s+la)?\s*"
    r"(?:barres?|bars?|graphique|chart|secteurs|parts?)?|(?:du|le|the)?\s*graphique|chart)?\s*[.!?]*$",
    re.I,
)


def _labels_in(text: str, spec: dict) -> list[int]:
    """Indexes of the chart's labels named in ``text`` (whole words, « T1 » = « Q1 » = « 1er trimestre »)."""
    t = " " + fold(text) + " "
    return [i for i, r in enumerate(spec["rows"]) if any(k and f" {k} " in t for k in _label_keys(r[0]))]


def _label_keys(label) -> set[str]:
    keys = {fold(label)}
    c = canon(label)
    if re.fullmatch(r"t[1-4]", c):
        n = c[1]
        keys |= {f"t{n}", f"q{n}", f"t {n}", f"q {n}", f"trimestre {n}", f"quarter {n}"} | {
            f"{n}{o} trimestre" for o in ("er", "e", "eme", "nd", "rd", "th", "st")} | {
            f"{n}{o} quarter" for o in ("st", "nd", "rd", "th")}  # fmt: skip
    return keys


def _series_in(text: str, spec: dict) -> list[int]:
    t = " " + fold(text) + " "
    return [j for j, c in enumerate(spec["columns"][1:]) if len(spec["columns"]) > 2 and f" {fold(c)} " in t]


# a colour word directly followed by a number names a label (« Ajoute Bordeaux 260000 », « Orange 12 »), never a colour
_LABEL_NUM = re.compile(r"\s*(?:[:=]|(?:à|a|at|to|de|of|avec|with)\s)?\s*[-+]?\d")


def _colors_in(text: str) -> list[tuple[int, str]]:
    return [(m.start(), next(k for k, v in m.groupdict().items() if v)) for m in _COLOR_RX.finditer(text)
            if not _LABEL_NUM.match(text, m.end())]  # fmt: skip


# what may stand around an edit besides the chart's own labels (« trie du plus petit au plus grand », « T1 en vert
# stp »): verbs, colours, chart and type words, sort orders and filler. Anything else (« Pourquoi le ciel est bleu ? »,
# « Trie mes mails par date », « Fais un résumé en vert », « durée du trajet Paris Bordeaux ») is another request:
# no edit is read from the words, the model answers (and may still call edit_chart itself).
_BARE = re.compile(
    r"(?:le|la|les|l|ce|cet|cette|ces|mon|ma|mes|lui|leur|tout|tous|toutes|en|in|into|it|its|them|all|every|everything|ca|cela|ceci|that|this|"
    r"stp|svp|please|merci|thanks|moi|me|the|a|an|un|une|plutot|instead|rather|par|by|du|de|des|d|au|aux|to|from|"
    r"plus|petit|grand|bas|haut|haute|grande|petite|ordre|order|decroissante?|croissante?|descending|ascending|"
    r"highest|lowest|smallest|largest|biggest|first|premier|alphabetique|alphabetical|alphabetiquement|nom|name|label|"
    r"labels|libelles?|z|sens|inverse|reverse|y|peux|tu|can|you|could|pourrais|vous|pouvez|ok|oui|yes|maintenant|now|"
    r"aussi|also|too|encore|again|ensuite|then|et|and|puis|pour|for|with|avec|as|sous|forme|form|autres?|others?|"
    r"rest|reste|sauf|except|but|mais|mettre|mettrais|mettez|colorer|colorier|mets|highlight|souligne|surligne|"
    r"plain|instead|version|type|style|horizontales?|horizontal|horizontally|verticales?|vertical|vertically|couchees?|"
    r"sideways|debout|ligne|lignes|line|pie|donut|doughnut|histograms?|batons|refais|redo|redraw|plutot|so|en)",
    re.I,
)
_ASKS = re.compile(r"^\s*(?:pourquoi|why|quel(?:le)?s?|which|what|qu'est|est[- ]ce|combien|how\s+(?:much|many|come)|"
                   r"comment|how)\b", re.I)  # fmt: skip


def _bare(text: str, prev: dict) -> bool:
    """Nothing but the edit: the chart's labels and series, verbs, colours, chart words, sort orders, filler."""
    t = " " + fold(_COLOR_RX.sub(" ", text)) + " "
    keys = sorted({k for r in prev["rows"] for k in _label_keys(r[0])} | {fold(c) for c in prev["columns"][1:]},
                  key=len, reverse=True)  # fmt: skip
    for k in keys:
        if k:
            t = t.replace(f" {k} ", " ").replace(f" {k} ", " ")
    for w in t.split():
        if not (_BARE.fullmatch(w) or _VERB.fullmatch(w) or _SORT.fullmatch(w) or _CHART_WORD.fullmatch(w)
                or w.isdigit() or re.fullmatch(_ORD.replace("?", ""), w)):  # fmt: skip
            return False
    return True


def _tail_ok(tail: str) -> bool:
    """What follows a removed label in its clause: nothing, or the chart itself (« retire T2 du graphique »)."""
    t = _SPLIT.split(tail, 1)[0]
    return not re.search(r"\w", re.sub(r"\b(?:du|de|des|from|of|the|le|la|les|l)\b|" + _CHART_WORD.pattern[2:-2]
                                         + r"|\b(?:stp|svp|please|aussi|too)\b", " ", t, flags=re.I))


def parse_edit(request: str, prev: dict | None, lang: str = "fr") -> dict | None:
    """The edit the user's words ask of ``prev`` when every part of the request is understood; None otherwise
    (the model then fills the edit itself). A hint, never the decider when the router answered."""
    if not prev or not request or len(request) > 400:
        return None
    from birds.harness.agent import _KIND_ASKED

    text = " ".join(request.replace("’", "'").split())
    if _ASKS.match(text):
        return None  # « Pourquoi T4 est rouge ? »: a question about the chart, answered in words
    edit: dict = {}
    used = []  # spans of the request the parser understood
    # a title in quotes first: its words are not colours or labels
    m = _TITLE.search(text) or _TITLE_BARE.search(text)
    if m:
        edit["title"] = (m.group("t") if "t" in m.groupdict() and m.group("t") else m.group("u") or "").strip()
        text = text[: m.start()] + " " + text[m.end() :]
    m = _RENAME.search(text)
    if m and _find_label(m.group("old"), [str(r[0]) for r in prev["rows"]]) is not None:
        edit["rename"] = {m.group("old"): m.group("new").strip()}
        text = text[: m.start()] + " " + text[m.end() :]
    for rx, key in ((_SET, "set"), (_ADD, "add")):
        for m in list(rx.finditer(text)):
            label = m.group("label").strip()
            known = _find_label(label, [str(r[0]) for r in prev["rows"]]) is not None
            if (key == "set") != known or _CHART_WORD.fullmatch(label.split()[-1]):
                continue
            if _COLOR_RX.search(label) and not (known or _COLOR_RX.fullmatch(label)):
                continue  # « ajoute T5 en rouge à 230 »; « Ajoute Bordeaux 260000 » is a label (the city)
            edit.setdefault(key, {})[label] = m.group("num").strip()
            used.append(m.span())
    for m in _REMOVE.finditer(text):
        if _find_label(m.group("label"), [str(r[0]) for r in prev["rows"]]) is not None and _tail_ok(text[m.end():]):
            edit.setdefault("remove", []).append(m.group("label"))
            used.append(m.span())
    m = _SORT.search(text)
    if m:
        rest = m.group("rest")
        edit["sort"] = "label" if _ALPHA.search(rest) else "asc" if ascending(rest) else "desc"
    if _HORIZONTAL.search(text):
        edit["horizontal"] = True
    elif _VERTICAL.search(text) and prev.get("horizontal"):
        edit["horizontal"] = False
    no_colors = _COLOR_RX.sub(" ", text)
    kind = next((k for k, rx in _KIND_ASKED if rx.search(no_colors)), None)
    if kind and not re.search(r"\b(?:couleur|colou?r)", text, re.I):
        # « les barres en bleu » names bars as the thing coloured, not a type: only a type change asked as such
        if not (kind == "bar" and (_COLOR_RX.search(text) or edit.get("horizontal") is not None)):
            if kind != prev.get("type") or (kind == "bar" and prev.get("horizontal")):
                edit["type"] = kind
    m = _UNIT.search(text)
    if m and not _COLOR_RX.fullmatch(m.group("u")):
        edit["unit"] = m.group("u")
    # colours: each colour goes with the label(s) or series named in its own clause, or with every bar
    colors: dict = {}
    clauses = [c for c in _SPLIT.split(text) if c and c.strip()]
    pending: list[str] = []  # « T1 et T2 en bleu »: labels of clauses without a colour wait for the next colour
    for clause in clauses:
        found = _colors_in(clause)
        idx = _labels_in(clause, prev)
        ser = _series_in(clause, prev)
        if not found:
            if idx and not _VERB.search(clause) and not re.search(r"\d{2,}", clause):
                pending += [str(prev["rows"][i][0]) for i in idx]
            continue
        if len(found) > 1 and len(found) == len(idx):
            # « T1 bleu T2 vert » in one clause: in order
            for (_, key), i in zip(found, idx, strict=False):
                colors[str(prev["rows"][i][0])] = key
            continue
        key = found[-1][1]
        targets = [str(prev["rows"][i][0]) for i in idx] + [prev["columns"][j + 1] for j in ser] + pending
        pending = []
        if targets:
            for t in targets:
                colors[t] = key
        elif len(found) == 1:
            colors["all"] = key
    if colors:
        edit["colors"] = colors
    if not edit:
        return None
    # the rest of the words: only the edit itself (the spans read as a value, a removal or a unit are set aside)
    rest = text
    for a, b in sorted(used + [m.span() for m in _UNIT.finditer(text)], reverse=True):
        rest = rest[:a] + " " + rest[b:]
    if not _bare(rest, prev):
        return None
    # every clause understood? Anything left with content words (« ajoute une légende », « avec des étiquettes »)
    # is for the model, which may fill the rest of the edit
    for clause in clauses:
        c = clause.strip()
        if (
            _FILLER.match(c)
            or _colors_in(c)
            or _labels_in(c, prev)
            or _SORT.search(c)
            or _HORIZONTAL.search(c)
            or _VERTICAL.search(c)
            or any(rx.search(c) for _, rx in _KIND_ASKED)
            or _UNIT.search(c)
            or any(_tail_ok(c[m.end():]) for m in _REMOVE.finditer(c))
            or _ADD.search(c)
            or _SET.search(c)
            or re.search(r"\b(?:barres?|bars?|graphique|chart|par\s+valeur|by\s+value|décroissante?|"
                         r"descending|from\s+highest|highest\s+first|du\s+plus\s+grand)\b", c, re.I)
        ):
            continue
        if "title" in edit and not re.search(r"\w{3,}", c):
            continue
        return None
    return edit


def edit_ask(request: str, prev: dict | None) -> bool:
    """The request is about the chart just shown (a hint for the router and its fallback): a change verb or a chart
    word, and either a parsed edit or a colour / sort / type / title word, and no new set of figures of its own."""
    if not prev or not request:
        return False
    from birds.harness.agent import chart_howto, figures_in

    if chart_howto(request) and not _colors_in(request):
        return False
    got = figures_in(request)
    if got and sum(_find_label(r[0], [str(x[0]) for x in prev["rows"]]) is None for r in got[1]) >= 2:
        return False  # « fais un graphique : Paris 12, Lyon 8, Nice 5 »: a new chart, not an edit
    if parse_edit(request, prev) is not None:
        return True
    if len(re.findall(r"\d+(?:[.,]\d+)?", request)) >= 2 or _NEW_CHART.search(request) or _OTHER_THING.search(request):
        return False  # figures of its own, « une courbe de l'inflation », « le titre de la présentation »: not this chart
    if _VERB.search(request) and _IT.search(request) and len(request.split()) <= 12 and not _ELSEWHERE.search(request):
        # « Mets-le en violet fluo à paillettes », « make it sparkly »: the chart just shown, named by a pronoun. An
        # edit, even one the code cannot read: then said and the chart kept (audit 03/12/2026: it went to Bird's
        # generic introduction)
        return True
    return bool(_VERB.search(request) and _CHART_WORD.search(request))


# the chart just shown named by a pronoun bound to the verb (« mets-le », « passe-la », « make it », « turn it »)
_IT = re.compile(r"\w-(?:le|la|les)\b|\b(?:make|turn|set|paint|colou?r|switch|put|change)\s+it\b", re.I)
# ... unless the pronoun is taken elsewhere: a file, a format, code, a language or figures of its own (« fais-le en
# Excel », « make it a PDF », « mets-le en anglais », « change-le pour 2023 »: an export, a translation, new data,
# never a refusal of the chart's style; revue 03/12/2026)
_ELSEWHERE = re.compile(
    r"\d|\b(?:pdf|png|jpe?g|svg|gif|excel|xlsx?|csv|json|word|docx|powerpoint|pptx|python|javascript|js|html|code|"
    r"images?|picture|photo|dessin|drawing|fichier|file|anglais|english|fran[çc]ais|french|espagnol|spanish|allemand|"
    r"german|italien|italian|chinois|chinese|japonais|japanese|arabe|arabic|portugais|portuguese|langue|language)\b",
    re.I,
)


# a new chart of its own subject (« fais un diagramme de la part de marché », « show me a chart of revenue »)
_NEW_CHART = re.compile(
    r"\b(?:une?|a|an|another|autre|nouveau|nouvelle|new)\s+(?:\w+\s+)?(?:graphiques?|graphes?|courbes?|camemberts?|"
    r"histogrammes?|diagrammes?|charts?|graphs?|plots?)\s+(?:\w+\s+)?(?:de|des|du|d'|sur|qui|pour|of|about|on|that|"
    r"comparing|showing|for)\b",
    re.I,
)
# another thing named as what is changed (a known false trigger: « change le titre de la présentation »)
_OTHER_THING = re.compile(
    r"\b(?:pr[ée]sentation|diapos?|diaporama|slides?|deck|document|doc|page|site|mail|e-?mail|lettre|letter|rapport|"
    r"report|fichier|file|tableau|table|cv|note|carte|map|logo|texte|text)s?\b",
    re.I,
)


def note(prev: dict, lang: str = "fr") -> str:
    """What the model is told when the user edits the chart just shown: its data (from the memo) and the tool."""
    from birds.harness.history import MEMO_LABELS, chart_line

    lab = MEMO_LABELS["en" if lang == "en" else "fr"]
    line = chart_line(prev, lab)
    if lang == "en":
        return (f"\n\n(The previous answer showed this chart — {line}. To change it, call edit_chart with only the "
                "change asked: colours per label, type, horizontal, sort, title, unit, values to add, remove or set. "
                "Never write the chart as text.)")  # fmt: skip
    return (f"\n\n(La réponse précédente montrait ce graphique — {line}. Pour le modifier, appelle edit_chart avec "
            "seulement le changement demandé : couleurs par libellé, type, horizontal, tri, titre, unité, valeurs à "
            "ajouter, retirer ou changer. N'écris jamais le graphique en texte.)")  # fmt: skip


# ---------------------------------------------------------------- a chart written as text in the answer

_LEAK_HEAD = re.compile(
    r"(?:graphique affiché|chart shown) : « (?P<mtitle>[^»]*) » \("
    r"|\[?\s*(?:Chart|Graphique|Graph|Diagramme)\s*(?:affiché|shown|mis à jour|updated)?\s*:\s*[«\"“]\s*"
    r"(?P<title>[^»\"”\]\n]{1,120}?)\s*[»\"”]\s*\]?",
    re.I,
)
_LEAK_KEY = re.compile(
    r"(?P<key>Type|Colonnes|Columns|Lignes|Rows|Données|Data|Unité|Unit|Couleurs|Colou?rs|Titre|Title|Libellés|"
    r"Labels|Valeurs|Values)\s*:\s*",
    re.I,
)
_LEAK_ROW = re.compile(
    r"(?P<label>[^\W\d_][\w'’. -]{0,30}?|\d{4})\s*[,:=]\s*(?P<num>[-+]?\d[\d  ]*(?:[.,]\d+)?)"
    r"(?:\s*(?P<unit>%|k€|M€|€|\$))?(?:\s*[,:]\s*(?P<color>[^\W\d_][\w-]{1,15}))?",
    re.I,
)
_JSON_HINT = re.compile(r'"(?:rows|columns|labels|series|values)"\s*:', re.I)


_FENCE = re.compile(r"```[ \t]*(?P<lang>[\w+#.-]*)[^\n]*\n.*?(?:```|$)", re.S)
_TOOL_KEYS = ("title", "type", "unit", "columns")


def _in_code(text: str, at: int) -> bool:
    """``at`` is inside a fenced block of code (```python, ```js…): the user's code, never a chart. A bare or ```json
    block holding only the tool's JSON is the model's chart written as text."""
    for m in _FENCE.finditer(text):
        if m.start() <= at < m.end():
            return fold(m.group("lang")) not in ("", "json")
    return False


def _leaked_json(text: str):
    start = text.find("{")
    while start >= 0:
        depth, end = 0, -1
        for k in range(start, len(text)):
            ch = text[k]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    end = k
                    break
        if end < 0:
            return None
        chunk = text[start : end + 1]
        if _JSON_HINT.search(chunk):
            try:
                obj = json.loads(chunk)
            except ValueError:
                obj = None
            if isinstance(obj, dict) and not _in_code(text, start):
                call = isinstance(obj.get("arguments"), dict) and obj.get("name") in ("make_chart", "edit_chart")
                if call:
                    obj = obj["arguments"]
                # the tool's own call, or its arguments (a title or a type with the data): « {"labels": […],
                # "values": […]} » alone is a JSON example, not a chart
                if call or any(k in obj for k in _TOOL_KEYS):
                    return obj, start, end + 1
        start = text.find("{", end + 1)
    return None


def chart_turn(request: str, answer: str, prev_chart: dict | None = None, charted: bool = False) -> bool:
    """A turn where a chart written as text may be read back: a chart asked, the chart shown being changed, a chart
    made this turn, or the answer copying the memo's or the « [Chart: « … »] » syntax. Never on other turns: a code
    answer or a JSON example is the answer itself."""
    from birds.harness.agent import chart_ask

    if prev_chart or charted or chart_ask(request or ""):
        return True
    head = _LEAK_HEAD.search(answer or "")
    return bool(head and not _in_code(answer, head.start()))


def leaked_chart(text: str) -> tuple[dict, str] | None:
    """({title, type, columns, rows, unit, colors?}, the answer without it) when the answer writes a chart as text:
    the memo syntax, « [Chart: « … »] Type: bar Colonnes: … Lignes: T1, 120, bleu … », or the tool's JSON. None
    when there is none. The numbers are not trusted here: the caller checks where they come from."""
    from birds.harness.coerce import coerce_args

    src = str(text or "")
    got = _leaked_json(src)
    if got is not None:
        obj, a, b = got
        try:
            from birds.harness.guard import SCHEMAS

            args, _ = coerce_args("make_chart", dict(obj), SCHEMAS["make_chart"])
        except Exception:  # noqa: BLE001 - not a chart after all
            args = None
        if isinstance(args, dict) and args.get("rows") and args.get("columns"):
            rest = (src[:a] + src[b:]).strip()
            rest = re.sub(r"```(?:json)?\s*```", "", rest).strip()
            return {k: args[k] for k in ("title", "type", "columns", "rows", "unit") if k in args}, rest
    head = _LEAK_HEAD.search(src)
    if head is None or _in_code(src, head.start()):
        return None
    title = (head.group("title") or head.group("mtitle") or "").strip()
    start = head.start()
    body = src[head.end() :]
    if head.group("mtitle") is not None:  # the memo syntax copied: (type) colonnes A / B — rows
        spec = parse_memo_chart(src[start:])
        if spec is None:
            return None
        end = start + len(_MEMO_CHART.search(src[start:]).group(0))
        rest = (src[:start] + src[end:]).strip(" \n]")
        return {k: spec[k] for k in ("title", "type", "columns", "rows", "unit") if spec.get(k)} | (
            {"colors": spec["colors"]} if spec.get("colors") else {}), rest
    keys = list(_LEAK_KEY.finditer(body))
    if not keys or keys[0].start() > 40:
        return None
    fields: dict[str, str] = {}
    for i, k in enumerate(keys):
        end = keys[i + 1].start() if i + 1 < len(keys) else None
        val = body[k.end() : end]
        if end is None:
            # the last field stops at a blank line or at a sentence that is not data
            stop = re.search(r"\n\s*\n|(?<=[.!?])\s+(?=[A-ZÀ-Ý][a-zà-ÿ]{2,}\s)", val)
            val = val[: stop.start()] if stop else val
        fields[fold(k.group("key"))] = val.strip(" \n;|")
        last_end = k.end() + len(val)
    rows_txt = fields.get("lignes") or fields.get("rows") or fields.get("donnees") or fields.get("data") or ""
    rows, colors = [], {}
    for m in _LEAK_ROW.finditer(rows_txt):
        label = m.group("label").strip(" .-")
        try:
            from birds.harness.tools.chart import chart_number

            v = chart_number(m.group("num").strip(), "fr")[0]
        except Exception:  # noqa: BLE001
            continue
        rows.append([label, v])
        if m.group("color") and color_key(m.group("color")):
            colors[label] = color_key(m.group("color"))
    if len(rows) < 1:
        return None
    cols = [c.strip() for c in re.split(r"\s*[,/|]\s*", fields.get("colonnes") or fields.get("columns") or "") if c]
    if len(cols) != 2 or any(color_key(c) for c in cols):
        cols = [cols[0] if cols else "Libellé", (cols[1] if len(cols) > 1 and not color_key(cols[1]) else "Valeur")]
    kind = fold(fields.get("type") or "").split(" ")[0] if fields.get("type") else ""
    kind = _TYPE_ALIASES.get(kind, kind) if kind else ""
    unit = (fields.get("unite") or fields.get("unit") or "").split("\n")[0].strip(" .")[:12]
    if fold(unit) in ("unites", "units", "unite", "unit", "aucune", "none", ""):
        unit = ""
    out = {"title": title or (fields.get("titre") or fields.get("title") or ""), "columns": cols, "rows": rows}
    if kind in TYPES:
        out["type"] = kind
    if unit:
        out["unit"] = unit
    if colors:
        out["colors"] = {"points": colors}
    rest = (src[:start] + body[last_end:]).strip(" \n]")
    return out, rest


def leak_as_edit(leak: dict, prev: dict) -> dict | None:
    """A leaked chart that is the previous chart with changes (same labels): those changes as an edit."""
    labels = [str(r[0]) for r in prev["rows"]]
    rows = leak.get("rows") or []
    if not rows or any(_find_label(r[0], labels) is None for r in rows):
        return None
    edit: dict = {}
    pts = (leak.get("colors") or {}).get("points") or {}
    if pts:
        edit["colors"] = {labels[_find_label(k, labels)]: v for k, v in pts.items()}
    if leak.get("type") in TYPES and leak["type"] != prev.get("type"):
        edit["type"] = leak["type"]
    changed = {}
    for r in rows:
        i = _find_label(r[0], labels)
        if len(r) > 1 and r[1] is not None and prev["rows"][i][1] != r[1]:
            changed[labels[i]] = r[1]
    if changed:
        edit["set"] = changed
    if len(rows) < len(labels):
        edit["remove"] = [x for x in labels if all(_find_label(r[0], [x]) is None for r in rows)]
    order = [labels[_find_label(r[0], labels)] for r in rows]
    if order != [x for x in labels if x in order]:
        vals = [r[1] for r in rows]
        edit["sort"] = "desc" if vals == sorted(vals, reverse=True) else "asc" if vals == sorted(vals) else None
        if not edit["sort"]:
            edit.pop("sort")
    t = " ".join(str(leak.get("title") or "").split())
    if t and fold(t) != fold(prev.get("title")):
        edit["title"] = t
    return edit or None


__all__ = ["COLORS", "HEX", "apply_edit", "color_key", "edit_ask", "edit_chart", "leak_as_edit", "leaked_chart",
           "note", "parse_edit", "parse_memo_chart", "previous_chart"]  # fmt: skip
