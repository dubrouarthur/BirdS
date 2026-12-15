"""Conversation history for the next turn: a token budget, coarse cuts, and a compact memo of past tool use.

Why coarse cuts: the model server (vLLM) caches the key/values of prompt PREFIXES it has already seen. If each new
turn dropped one more old message, the start of the prompt would change at every turn and nothing could be
reused. So whole turns are dropped in blocks of ``block`` turns: the cut point moves rarely, and between two moves
the rendered prompt of turn N+1 starts with exactly the bytes of turn N's prompt.

Nothing here calls the model. Dropped turns are summarised extractively in a fixed-format note appended to the
system message: the person's standing instructions (birds.harness.standing, typed, from templates), then one line
per dropped turn (the request's first sentences, the first sentence of Bird's answer, the files, sources and figures
of its memo), the newest lines kept whole and the oldest folded into an aggregate with a quoted opening brief.
"""

from __future__ import annotations

import re

CHARS_PER_TOKEN = 3.5  # conservative for French text; the budget is an estimate, the server counts exactly
NOTE = {
    "fr": "Plus tôt dans cette conversation (résumé, tours retirés pour rester court) :",
    "en": "Earlier in this conversation (summarised, turns removed to stay short):",
}
MEMO_LABELS = {
    "fr": {
        "head": "Mémo de ce tour",
        "tools": "outils",
        "sources": "sources",
        "files": "fichiers créés",
        "draft": "brouillon de mail",
        "results": "résultats de recherche",
        "notsent": "non envoyé",
        "to": "à",
        "body": "corps",
        "redraft": "pour le modifier, rappeler draft_email",
        "chart": "graphique affiché",
        "columns": "colonnes",
        "figures": "chiffres lus",
        "todo": "reste à faire",
        "open": "plan de Bird, étapes non cochées à vérifier",
    },
    "en": {
        "head": "Memo of this turn",
        "tools": "tools",
        "sources": "sources",
        "files": "files created",
        "draft": "email draft",
        "results": "search results",
        "notsent": "not sent",
        "to": "to",
        "body": "body",
        "redraft": "to change it, call draft_email again",
        "chart": "chart shown",
        "columns": "columns",
        "figures": "figures read",
        "todo": "still to do",
        "open": "Bird's plan, unchecked steps to verify",
    },
}


def tokens(text: str) -> int:
    return int(len(text or "") / CHARS_PER_TOKEN) + 4  # + a few tokens of chat-template framing per message


def _plain(text: str, limit: int) -> str:
    """One line, no markup that the chat template or the defang step could react to."""
    s = " ".join(str(text or "").replace("<", "‹").replace(">", "›").split())
    return s if len(s) <= limit else s[: limit - 1].rstrip() + "…"


def _field(text: str, limit: int) -> str:
    """A value inside the memo (a title, a file name, a label): one line, and none of the memo's own separators
    (« | » between parts, « [ ] » around the memo and the source numbers), so the memo can be read back exactly."""
    s = str(text or "").replace("|", "/").replace("[", "(").replace("]", ")")
    return _plain(s, limit)


def _url(url: str, limit: int, compact: bool = False) -> str:
    """A URL for the memo; ``compact``: without its query string and fragment (tracking parameters, mostly)."""
    u = _plain(url, 400).replace("|", "%7C").replace("[", "%5B").replace("]", "%5D").replace(" ", "%20")
    if compact:
        u = re.split(r"[?#]", u, maxsplit=1)[0]
    return u if len(u) <= limit else u[: limit - 1] + "…"


INTERRUPTED = {"fr": "[réponse interrompue]", "en": "[answer interrupted]"}
MEMO_CAP = 2400
# the memo as rendered in the history: the turn's memo plus the canvas line and the data-analysis line appended to it
# (birds.web.canvas_web.memo_with_canvas, analysis.hooks.memo_line); whole lines only, never a line cut in two
RENDER_CAP = MEMO_CAP + 1400
CHART_CAP = 400
BODY_CAP = 1500  # the mail draft's body, so « plus court » or « traduis-le » has the mail to work from


def _quoted(text: str, limit: int) -> str:
    """User or model text inside a memo: no « | », brackets or guillemets, so it can never read as a memo part
    (a follow-up context, a chart line) that the harness acts on."""
    s = _plain(text, limit)
    return s.translate(str.maketrans({"|": "¦", "[": "(", "]": ")", "«": '"', "»": '"'}))


def _num(v) -> str:
    if v is None:
        return "–"
    return f"{v:g}" if isinstance(v, float) else str(v)


def chart_state(chart: dict) -> str:
    """What a follow-up edit must keep (birds/harness/chartedit.py): colours, horizontal bars, version, where the
    numbers came from. ' {couleurs T1=blue, T2=green ; horizontal ; v2 ; src=request}', '' for a plain v1 chart."""
    parts = []
    colors = chart.get("colors") or {}
    pairs = [(k, v) for kind in ("points", "series") for k, v in (colors.get(kind) or {}).items()]
    if pairs:
        tag = "couleurs" if (colors.get("points") or {}) else "séries"
        parts.append(tag + " " + ", ".join(f"{_plain(k, 24).replace('=', '-')}={v}" for k, v in pairs[:12]))
    if chart.get("horizontal"):
        parts.append("horizontal")
    if int(chart.get("version") or 1) > 1:
        parts.append(f"v{int(chart['version'])}")
    if chart.get("source") in ("request", "file", "web", "data", "example", "answer") and (parts or chart.get("source") != "request"):
        parts.append(f"src={chart['source']}")
    return " {" + " ; ".join(parts) + "}" if parts else ""


def chart_line(chart: dict, lab: dict) -> str:
    """'graphique : « CA » (bar, k€) colonnes Trimestre / CA — T1 120 ; T2 135', at most CHART_CAP characters. Rows are
    kept whole: a row that does not fit is left out (« ; … »), never cut in the middle of its number."""
    cols = [str(c) for c in chart.get("columns") or []]
    unit = f", {_field(chart['unit'], 16)}" if chart.get("unit") else ""
    head = (
        f"{lab['chart']} : « {_field(chart.get('title'), 80)} » ({_field(chart.get('type'), 12)}{unit}) "
        f"{lab['columns']} {' / '.join(_field(c, 30) for c in cols)}{chart_state(chart)} — "
    )
    rows = [_field(r[0], 30) + " " + "/".join(_field(_num(v), 16) for v in r[1:]) for r in chart.get("rows") or [] if r]
    line = head + " ; ".join(rows)
    if len(line) <= CHART_CAP:
        return line
    kept: list[str] = []
    for r in rows:
        if len(head) + len(" ; ".join([*kept, r])) + 4 > CHART_CAP:
            break
        kept.append(r)
    return head + " ; ".join([*kept, "…"])


# the inverse of chart_line, for « en courbe plutôt »: the chart shown is carried as data, never re-read from prose
_CHART_LINE = re.compile(
    r"(?:graphique affiché|chart shown) : « (?P<title>.*?) » \((?P<type>[a-z0-9]+)(?:, (?P<unit>[^()]{1,24}))?\) "
    r"(?:colonnes|columns) (?P<cols>.*?)(?: \{(?P<state>[^}]*)\})? — (?P<rows>.*?)(?= \| |\]\s*(?:\n|$)|\n|$)"
)


def _value(v: str):
    if v == "–":
        return None
    n = float(v)  # ValueError for anything chart_line did not write
    return int(n) if n.is_integer() and "e" not in v and "." not in v else n


def charts_in(text: str) -> list[dict]:
    """The charts a turn memo records (``chart_line``), as {title, type, unit, columns, rows}: every series of every
    row, in order. A row cut by the memo cap is dropped; a line that does not read back cleanly is skipped whole."""
    out = []
    for m in _CHART_LINE.finditer(text or ""):
        cols = [c.strip() for c in m.group("cols").split(" / ")]
        raw = [r.strip() for r in m.group("rows").split(" ; ") if r.strip()]
        if raw and raw[-1].endswith("…"):
            raw.pop()  # cut by CHART_CAP or MEMO_CAP: its numbers are not all there
        rows = []
        try:
            for r in raw:
                label, _, vals = r.rpartition(" ")
                values = [_value(v) for v in vals.split("/")]
                if not label or len(values) != len(cols) - 1:
                    raise ValueError(r)
                rows.append([label, *values])
        except ValueError:
            continue
        if len(cols) >= 2 and rows:
            out.append({"title": m.group("title"), "type": m.group("type"), "unit": (m.group("unit") or "").strip(),
                        "columns": cols, "rows": rows})  # fmt: skip
    return out


SUMMARY_CAP = 2100
SUMMARY_LINE = 300  # one dropped turn in the summary note, at most


def _version_tag(draft: dict) -> str:
    """« v2 » after the draft label when the draft is a later version of the one shown before (version 1: nothing, so
    a first draft's memo stays byte for byte what it was)."""
    try:
        v = int(draft.get("version") or 1)
    except (TypeError, ValueError):
        v = 1
    return f" v{v}" if v > 1 else ""


# the draft line of a memo, read back: « brouillon de mail v2 : « Objet » (non envoyé ; …) », then the body part
_DRAFT_LINE = re.compile(r"(?:brouillon de mail|email draft)(?: v(?P<v>\d+))? : « (?P<subject>[^«»]*) » \(")
_DRAFT_BODY = re.compile(r"\| (?:(?:à|to) : (?P<to>[^|\]]*?) ; )?(?:corps|body) : (?P<body>[^|\]]*)\]\s*$")


def memo_draft(memo_text: str) -> dict | None:
    """The email draft a turn's memo records ({to, subject, body, version}), or None. The body comes back on one line
    (the memo keeps none of its line breaks): it is what the model reads, never what the card shows."""
    head = str(memo_text or "").split("\n", 1)[0]
    m = _DRAFT_LINE.search(head)
    if not m:
        return None
    b = _DRAFT_BODY.search(head)
    to = [a.strip().strip('"') for a in (b.group("to") or "").split(",") if a.strip()] if b else []
    return {"to": to, "subject": m.group("subject").strip(), "body": (b.group("body").strip() if b else ""),
            "version": int(m.group("v") or 1)}


def active_draft(history: list[dict] | None) -> dict | None:
    """The email draft still shown at the end of the conversation: the one the last answer's memo records (a draft
    made then, or one a draft-less answer carried on), or None. « fais-lui une blague » two turns after the draft
    still means that draft (owner's report, 04/12/2026)."""
    last = next((m for m in reversed(history or []) if isinstance(m, dict) and m.get("role") == "assistant"), None)
    return memo_draft(str((last or {}).get("memo") or "")) if last else None


def _open_steps(plan: dict | None, lang: str) -> str:
    """Only the final checklist, not a union of old updates. A model checkbox is not delivery evidence."""
    if not plan or plan.get("source") != "model" or not plan.get("final"):
        return ""
    from birds.harness.guard import redact, wrap_untrusted

    lab = MEMO_LABELS["en" if lang == "en" else "fr"]
    # Keep the item in progress even if it appears late in the list. Preserve the
    # order, number and labels (up to 60 chars) shown on the checklist.
    pending = [(i, item) for i, item in enumerate(plan.get("items") or [], 1)
               if item.get("kind") == "todo" and item.get("status") in ("running", "todo")]
    selected = sorted(pending, key=lambda pair: pair[1]["status"] != "running")[:4]
    labels = []
    for i, item in sorted(selected):
        label = _quoted(redact(str(item.get("label") or "")), 60)
        if label:
            mark = "in progress — " if lang == "en" else "en cours — "
            labels.append(f"{i}. {mark if item['status'] == 'running' else ''}« {label} »")
    if not labels:
        return ""
    text = " ; ".join(labels) + (f" (+{len(pending) - 4})" if len(pending) > 4 else "")
    return f"{lab['open']} : " + _field(wrap_untrusted(text, lang), 440)


def memo(
    lang: str,
    steps: list[dict],
    sources: list[dict],
    files: list[str],
    draft: dict | None,
    results: list[dict] | None = None,
    charts: list[dict] | None = None,
    context: dict | None = None,
    figures: list | None = None,
    todo: list[str] | None = None,
    plan: dict | None = None,
) -> str:
    """Deterministic, compact record of what the tools did in one turn: tool names and key arguments, pages read and
    search result titles and URLs (so "the second source" can be answered later), files made, draft subject, the data
    of the charts shown (so "refais-le en courbe" can chart it again), and the arguments of the rich result shown (so « et
    à Lyon ? » can ask it again, see followup.py). ``figures`` are the labelled totals the tools read
    (facts.key_figures: « Total TTC 300,00 € », label and amount only), so « envoie ces totaux par mail » has them
    next turn; ``todo`` is what the task plan could not complete, so « vas-y, fais le mail » knows what is left.
    A model-authored checklist from plan is only an unverified record of the remaining steps.
    Never raw tool output, never excerpts, never an image transcription (it lives in the user turn).

    ONE numbering: the pages read keep their citation numbers ([1], [2] of the answer) and the search results not
    read follow them ([3], [4]…), so « la deuxième source » means the same page in the answer and in the memo.

    At most MEMO_CAP characters, and never a part cut in two: when it is too long, the parts a follow-up relies on
    least are shortened first (search results, then sources: shorter titles, URLs without their query string), then
    left out; the context and the charts (« et à Lyon ? », « en barres plutôt ») are the last ones touched."""
    lab = MEMO_LABELS["en" if lang == "en" else "fr"]

    def tools_part(level: int) -> str:
        used = []
        for s in steps[:8]:
            tool, a = _field(s.get("tool") or "", 40), s.get("arguments") or {}
            key = a.get("query") or a.get("url") or a.get("path") or a.get("title") or a.get("subject") or a.get("name") or ""
            if key and a.get("url") == key:
                key = _url(key, 80 if level == 0 else 50, compact=level > 0)
            used.append(f"{tool} « {_field(key, 80 if level == 0 else 40)} »" if key else tool)
        return f"{lab['tools']} : " + " ; ".join(used) if used else ""

    read = [s for s in sources[:6]]
    seen = {str(s.get("url") or "") for s in sources}
    others = [r for r in (results or []) if str(r.get("url") or "") not in seen][:5]
    first = max([int(s.get("n") or 0) for s in read if str(s.get("n") or "").isdigit()] + [len(sources)]) + 1

    def sources_part(level: int) -> str:
        if not read:
            return ""
        t, u = ((90, 160), (60, 110), (40, 90))[min(level, 2)]
        rows = read if level < 2 else read[:4]
        return f"{lab['sources']} : " + " ; ".join(
            f"[{s.get('n')}] {_field(s.get('title'), t)} ({_url(s.get('url'), u, compact=level > 0)})" for s in rows
        )

    def results_part(level: int) -> str:
        if not others:
            return ""
        t, u = ((70, 120), (50, 90))[min(level, 1)]
        return f"{lab['results']} : " + " ; ".join(
            f"[{first + i}] {_field(r.get('title'), t)} ({_url(r.get('url'), u, compact=level > 0)})"
            for i, r in enumerate(others)
        )

    def figures_part(level: int) -> str:
        if not figures:
            return ""
        return f"{lab['figures']} : " + " ; ".join(
            f"{_field(f[0], 32)} {_field(f[1], 24)}" for f in figures[: 6 if level == 0 else 3]
        )

    ctx_part = ""
    if context:
        from birds.harness.followup import memo_part

        ctx_part = memo_part(context, lang)
    shown_files = sorted(_revision_order(len(files))[:6]) if files else []
    fixed = {
        "files": f"{lab['files']} : " + ", ".join(_field(files[i], 80) for i in shown_files) if files else "",
        "draft": f"{lab['draft']}{_version_tag(draft)} : « {_field(draft.get('subject'), 120)} » ({lab['notsent']} ; "
                 f"{lab['redraft']})" if draft else "",
        "context": ctx_part,
        # Explicitly missing deliverables take precedence over checkboxes. Do not add model text
        # to plan["missing"], which also supplies prompts written in the person's own voice.
        "todo": f"{lab['todo']} : " + ", ".join(_field(t, 40) for t in todo[:4]) if todo else _open_steps(plan, lang),
    }
    chart_lines = [chart_line(c, lab) for c in (charts or [])[:3]]
    # shortening steps, in order: (part, level); level -1 leaves the part out
    level = {"tools": 0, "sources": 0, "results": 0, "figures": 0, "charts": len(chart_lines)}
    steps_down = [("results", 1), ("sources", 1), ("tools", 1), ("results", -1), ("tools", -1), ("figures", 1),
                  ("sources", 2), ("charts", 1), ("figures", -1), ("sources", -1)]  # fmt: skip

    def render() -> str:
        def at(name, fn):
            return fn(level[name]) if level[name] >= 0 else ""

        parts = [at("tools", tools_part), at("sources", sources_part), at("results", results_part), fixed["files"],
                 fixed["draft"], fixed["context"], at("figures", figures_part), fixed["todo"],
                 *chart_lines[: level["charts"]]]  # fmt: skip
        parts = [p for p in parts if p]
        if draft and str(draft.get("body") or "").strip():
            # last, so the memo cap only ever shortens the body: every other part stays whole
            to = ", ".join(_quoted(a, 80) for a in list(draft.get("to") or [])[:4])
            lead = (f"{lab['to']} : {to} ; " if to else "") + f"{lab['body']} : "
            room = min(BODY_CAP, MEMO_CAP - len(f"[{lab['head']} — " + " | ".join(parts)) - len(lead) - 4)
            if room >= 200:
                parts.append(lead + _quoted(draft["body"], room))
        return f"[{lab['head']} — " + " | ".join(parts) + "]" if parts else ""

    out = render()
    for name, lv in steps_down:
        if len(out) <= MEMO_CAP:
            break
        level[name] = lv
        out = render()
    # If the model's checklist pushes a very dense memo over budget, keep the actual file references.
    if len(out) > MEMO_CAP and not todo and fixed["todo"]:
        fixed["todo"] = ""
        out = render()
    for name in ("files", "draft", "todo", "context"):  # still too long (unreachable with today's part caps)
        if len(out) <= MEMO_CAP:
            break
        fixed[name] = ""
        out = render()
    return out


# ------------------------------------------------------------------ reading a memo back (structurally)

_HEADS = ("[Mémo de ce tour — ", "[Memo of this turn — ")
_SOURCE = re.compile(r"\[(\d{1,3})\] (.*?) \((\S+)\)(?= ; \[\d|$)")


def reply_excerpt(text: str, cut: int, floor: int) -> str:
    """Shorten rendered prose after an overflow. Keep the structured memo intact for follow-ups."""
    from birds.harness.guard import truncate_both

    # _render appends one memo (possibly followed by a canvas or analysis line)
    # and an optional interruption notice. A memo alone is not shrinkable.
    end = max(text.rfind(head) for head in _HEADS)
    if end < 0:
        end = max(text.rfind(head) for head in ("[canvas ", "[Analyse de ", "[Analysis of "))
    if end < 0:
        end = len(text)
    return truncate_both(text[:end], max(floor, end - cut)) + text[end:]


def memo_parts(text: str) -> dict[str, list[str]]:
    """The parts of the memo found in ``text`` (a memo field, or an answer the memo was rendered after): label ->
    values, e.g. {'sources': ['[1] Insee (https://…)'], 'graphique affiché': [...]}. The memo's own values never hold
    « | » or « [ ] » (``_field``), so the parts are split exactly. {} without a memo."""
    text = str(text or "")
    start = max(text.rfind(_HEADS[0]), text.rfind(_HEADS[1]))
    if start < 0:
        return {}
    body = text[start:].split(" — ", 1)[1]
    end = body.find("]\n")  # the memo, before the canvas or data line that may follow it
    body = body[:end] if end >= 0 else body
    body = re.sub(r"\]\s*(?:\[(?:canvas|Analyse de|Analysis of) .*)?$", "", body.rstrip())
    out: dict[str, list[str]] = {}
    for part in body.split(" | "):
        label, sep, value = part.partition(" : ")
        if sep:
            out.setdefault(label.strip(), []).append(value.strip())
    return out


def memo_sources(text: str) -> list[dict]:
    """The pages read in the turn this memo describes: [{'n', 'title', 'url'}], in citation order. Read back so that
    « tes sources ? » on the next turn shows them again (birds.harness.agent), and so that the summary of a dropped
    turn keeps « titre (url) »."""
    parts = memo_parts(text)
    raw = (parts.get("sources") or [""])[0]
    out = []
    for m in _SOURCE.finditer(raw):
        url = m.group(3)
        if re.match(r"https?://", url) and not url.endswith("…"):
            out.append({"n": int(m.group(1)), "title": m.group(2).strip(), "url": url})
    return out


# ------------------------------------------------------------------ a request built on the conversation

_DOC_NOUN = (
    r"(?:document|doc|fichier|rapport|pdf|texte|note|notes|pi[èe]ce jointe|compte[- ]rendu|[ée]tude|article|"
    r"tableur|tableau|file|report|attachment|paper|study|text|spreadsheet)"
)
_FILE_BACK = re.compile(
    r"\b(?:fais[- ]en|tire[- ]en|tires?[- ]en|transforme[- ](?:le|la|les)|résume[- ](?:le|la)|"
    rf"(?:à|a) partir (?:du|de ce|de cette|de la|de l['’]|des|de mon|de ma|de mes)\s+{_DOC_NOUN}|"
    rf"(?:d['’]apr[èe]s|selon|avec|sur|dans)\s+(?:ce|cet|cette|le|la|l['’]|mon|ma|du|les)\s*{_DOC_NOUN}|"
    rf"(?:ce|cet|cette|le|la|l['’])\s*{_DOC_NOUN}\s+(?:joint|jointe|envoy[ée]e?|que je t['’]ai|d['’]avant|"
    r"précédent|precedent)|"
    rf"(?:from|of|on|using|based on)\s+(?:the|this|that|my)\s+{_DOC_NOUN}|make (?:it|this|that) into|turn (?:it|this|"
    r"that) into)\b",
    re.I,
)
_TALK_BACK = re.compile(
    r"\b(?:ce qu['’](?:on|il|elle) (?:vient de|a) (?:dire|dit|voir|vu|écrire|écrit|trouver|trouvé)|ce que tu "
    r"(?:viens de|as) (?:dire|dit|écrire|écrit|expliquer|expliqué|trouver|trouvé|proposer|proposé)|(?:ta|cette|la) "
    r"(?:réponse|reponse|explication|liste)(?: précédente| d['’]avant)?|notre (?:échange|conversation|discussion)|"
    r"(?:tout )?ça en (?:présentation|document|diapos?|deck|rapport)|ces (?:infos|informations|idées|points|"
    r"éléments)|what (?:we|you) (?:just )?(?:said|discussed|wrote|found|explained)|your (?:last |previous )?"
    r"(?:answer|explanation|list)|this (?:conversation|discussion|chat)|our (?:chat|conversation|discussion)|"
    r"(?:all )?(?:this|that) (?:into|as) (?:a )?(?:deck|presentation|document|report|slides))",
    re.I,
)


def builds_on(words: str, earlier_files: list[str] | None = None, answered: bool = False) -> str:
    """What a request for a new deck or document is built from, when it is not its own words: « file » (a document
    attached in an EARLIER turn: « fais-en une présentation », « à partir du rapport », or its name), « conversation »
    (« transforme ce qu'on vient de dire en document », after an answer), or ''. A hint for the canvas turn, which
    then makes the deliverable in one generation that reads the history and the files (the step-by-step pipeline only
    reads the request's words). The router's research decision stays the model's (birds.harness.grounding)."""
    w = " ".join(str(words or "").split())
    if not w:
        return ""
    names = [str(n) for n in earlier_files or [] if n]
    if names:
        low = w.lower()
        for n in names:
            stem = n.rsplit(".", 1)[0].lower()
            if n.lower() in low or (len(stem) >= 4 and re.search(rf"\b{re.escape(stem)}\b", low)):
                return "file"
        if _FILE_BACK.search(w):
            return "file"
    if answered and (_TALK_BACK.search(w) or re.search(r"\b(?:fais[- ]en|make it into|turn it into)\b", w, re.I)):
        return "conversation"
    return ""


# ------------------------------------------------------------------ the window


def _turns(history: list[dict]) -> list[list[dict]]:
    """Group messages into turns: a user message and the assistant message(s) that follow it."""
    turns: list[list[dict]] = []
    for m in history:
        if m.get("role") == "user" or not turns:
            turns.append([m])
        else:
            turns[-1].append(m)
    return turns


def cap(text: str, cap_chars: int, *, keep_tail: int = 0) -> str:
    """Head 2/3 + tail 1/3 by default. Retain a longer memo when it fits beside the answer's opening."""
    if len(text) <= cap_chars:
        return text
    head = (cap_chars * 2) // 3
    if keep_tail < cap_chars:
        head = min(head, cap_chars - keep_tail)
    tail = cap_chars - head
    return text[:head] + "\n[…]\n" + text[-tail:]


def _memo_text(memo_text: str) -> str:
    """The memo as rendered after its answer: each line flattened, whole lines only, at most RENDER_CAP characters."""
    out: list[str] = []
    size = 0
    for line in str(memo_text or "").splitlines():
        line = _plain(line, RENDER_CAP)
        if not line:
            continue
        if size + len(line) + 1 > RENDER_CAP:
            break
        out.append(line)
        size += len(line) + 1
    return " ".join(out)


# the modules an answer showed, sent back by the app as data for the harness (never rendered into the prompt)
SHOWN = ("chart", "drawing", "diagram")


def _render(m: dict, lang: str, cap_chars: int) -> dict:
    content = str(m.get("content") or "")
    keep_tail = 0
    if m.get("role") == "assistant":
        if m.get("memo"):
            suffix = "\n\n" + _memo_text(m["memo"])
            content = (content + suffix).strip()
            keep_tail = len(suffix)
        if m.get("interrupted"):
            notice = "\n\n" + INTERRUPTED["en" if lang == "en" else "fr"]
            content += notice
            keep_tail += len(notice)
        # the chart or the drawing that answer showed, as data for the harness (« trie par valeur » edits the
        # chart's rows, followup.previous_chart; « ajoute un soleil » the drawing's scene, draw.previous_drawing);
        # never rendered into the prompt, so the prefix and the budget are unchanged. Live 09/12/2026: the drawing
        # was dropped here, so every change to a drawing started a new one or failed on « mets », « plus », « enlève »
        # (the diagram too, 10/12/2026: dropped here, « ajoute une étape » after a diagram drew a new one, version 1)
        shown = {k: m[k] for k in SHOWN if isinstance(m.get(k), dict)}
        if shown:
            return {"role": "assistant", "content": cap(content, cap_chars, keep_tail=keep_tail), **shown}
    return {"role": m["role"], "content": cap(content, cap_chars, keep_tail=keep_tail)}


def _still_shown(kept: list[dict]) -> list[dict]:
    """A chart or a drawing stays « the one on screen » across one answer in words: chart → « c'est quoi la
    moyenne ? » → « enlève Tom » still edits that chart (live 09/12/2026: the edit was answered as another mean,
    since only the very last answer was read). One exchange only, and never over an answer that showed its own."""
    if len(kept) >= 3 and all(m.get("role") == r for m, r in zip(kept[-3:], ("assistant", "user", "assistant"),
                                                               strict=True)):  # fmt: skip
        last, before = kept[-1], kept[-3]
        if not any(k in last for k in SHOWN):
            carried = {k: before[k] for k in SHOWN if k in before}
            if carried:
                return [*kept[:-1], {**last, **carried}]
    return kept


# ------------------------------------------------------------------ the summary of dropped turns

_NOTES = re.compile(r"\n*\[(?:Fichier joint|Attached file|Document de la conversation[^:]*|Document from this "
                    r"conversation[^:]*|Image[^:\]]*|Attached image) : ([^\]\n]+)\][^\n]*",
                    re.I)  # fmt: skip
_TRANSCRIPT = re.compile(r"(?m)^\[(?:Image jointe|Attached image) : [^\n]*\]\n|^\[(?:Donnée externe|External data)\s*:")
_MD = re.compile(r"(?m)^\s*(?:#{1,6}\s+|[-*+]\s+|\d+[.)]\s+|>\s*)|[*_`|]+")


def before_transcript(text: str) -> str:
    """prepare_turn appends OCR as untrusted data. Never recast it as the person's request or a correction."""
    marker = _TRANSCRIPT.search(text)
    return text[: marker.start()] if marker else text


def _sentences(text: str, limit: int) -> str:
    """The first sentence(s) of ``text`` within ``limit`` characters: whole sentences when they fit, else the first
    one cut at a word."""
    s = " ".join(str(text or "").split())
    if len(s) <= limit:
        return s
    out = ""
    for sent in re.split(r"(?<=[.!?…])\s+", s):
        if len(out) + len(sent) + 1 > limit:
            break
        out = (out + " " + sent).strip()
    if out:
        return out
    cut = s[: limit - 1].rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:") + "…"


def _ask(user: dict | None) -> tuple[str, list[str]]:
    """Keep the request's opening and a short final sentence (often a correction), plus its files."""
    text = str((user or {}).get("content") or "")
    names = [_field(n, 60) for n in _NOTES.findall(text)]
    own = _NOTES.sub("", before_transcript(text)).replace("<", "‹").replace(">", "›")
    if len(own) > 160:
        last = re.split(r"(?<=[.!?…])\s+|\n+", own.strip())[-1].strip()
        if 0 < len(last) <= 80 and len(" ".join(own.split())) > 160:
            opening = _sentences(own, 160 - len(last) - 3).rstrip("…")
            return opening + " … " + _quoted(last, 80), names
    return _sentences(own, 160), names


def _gist(answer: str) -> str:
    """The first sentence of Bird's answer (the decision, the figure, the name kept), without markup or memo."""
    text = str(answer or "")
    start = max(text.rfind(_HEADS[0]), text.rfind(_HEADS[1]))
    text = text[:start] if start >= 0 else text
    text = re.sub(r"\[(?:réponse interrompue|answer interrupted)\]|\[\d{1,3}\]", "", text)
    lines = [ln for ln in text.splitlines() if ln.strip() and not re.match(r"\s*(?:#{1,6}\s|\|)", ln)]  # no heading
    text = _MD.sub("", " ".join(ln.strip() for ln in lines).replace("<", "‹").replace(">", "›"))
    out = ""
    for sent in re.split(r"(?<=[.!?…])\s+", " ".join(text.split())):
        out = (out + " " + sent).strip()
        if len(out) >= 40:  # « Bien sûr ! » alone says nothing: up to the first informative sentence
            break
    return _sentences(out, 110)


def _revision_order(size: int) -> list[int]:
    """Prefer the final version, then the original, then other recent revisions. Render in source order."""
    return [size - 1, 0, *range(size - 2, 0, -1)] if size > 1 else list(range(size))


def _turn_line(k: int, turn: list[dict], lang: str) -> tuple[str, dict]:
    """« - Tour 3 : « demande » → Bird : « première phrase » (fichiers : … ; sources : titre (url)) », and what the
    aggregate line of older turns needs (files, sites)."""
    fr = lang != "en"
    user = next((m for m in turn if m.get("role") == "user"), None)
    ask, joined = _ask(user)
    answers = [m for m in turn if m.get("role") == "assistant"]
    gist = _gist(answers[-1].get("content") if answers else "")
    files, srcs, figs = list(joined), [], []
    for m in answers:
        memo_text = str(m.get("memo") or "") or str(m.get("content") or "")
        parts = memo_parts(memo_text)
        for v in parts.get("fichiers créés", []) + parts.get("files created", []):
            files += [f.strip() for f in v.split(", ") if f.strip()]
        srcs += memo_sources(memo_text)
        for v in parts.get("chiffres lus", []) + parts.get("figures read", []):
            figs.append(v)
    extra = []
    min_gist = 60
    if files:
        names = list(dict.fromkeys(files))
        label = "fichiers : " if fr else "files: "
        # Select whole names before joining, otherwise clipping the end of a long
        # list would silently discard the newest version again.
        room = SUMMARY_LINE - min_gist - len(label) - len(" (…)")
        shown = []
        for i in _revision_order(len(names)):
            if len(names[i]) <= room:
                shown.append(i)
                room -= len(names[i]) + len(", ")
            if len(shown) == 4:
                break
        if shown:
            extra.append(label + ", ".join(names[i] for i in sorted(shown)))
    if srcs:
        extra.append(
            ("sources : " if fr else "sources: ")
            + " ; ".join(f"{_field(s['title'], 50)} ({_url(s['url'], 90, compact=True)})" for s in srcs[:2])
        )
    if figs:
        extra.append(("chiffres : " if fr else "figures: ") + _field(figs[0], 80))
    head = f"- {'Tour' if fr else 'Turn'} {k}"
    if answers and answers[-1].get("interrupted"):
        head += " " + INTERRUPTED["fr" if fr else "en"]
    if ask:
        head += f" : « {ask} »"
    line = head + (f" → Bird : {gist}" if gist else "")
    tail = f" ({' ; '.join(extra)})" if extra else ""
    if len(line) + len(tail) > SUMMARY_LINE:  # the request and the answer give way before the files and the sources
        room = max(min_gist, SUMMARY_LINE - len(tail))
        line = line if len(line) <= room else line[: room - 1].rstrip() + "…"
        tail = tail if len(line) + len(tail) <= SUMMARY_LINE else tail[: SUMMARY_LINE - len(line) - 2].rstrip() + "…)"
    sites = [re.sub(r"^https?://(?:www\.)?", "", s["url"]).split("/")[0] for s in srcs]
    return line + tail, {"files": files, "sites": sites}


def _aggregate(n_from: int, n_to: int, infos: list[dict], lang: str, limit: int) -> str:
    """One line for the oldest dropped turns: their numbers, the files they made and the sites they read."""
    fr = lang != "en"
    files = list(dict.fromkeys(f for i in infos for f in i["files"]))
    sites = list(dict.fromkeys(s for i in infos for s in i["sites"]))
    head = (f"- Tours {n_from} à {n_to} (plus anciens, détail retiré)" if fr else
            f"- Turns {n_from} to {n_to} (older, detail removed)") if n_to > n_from else (
            f"- Tour {n_from} (plus ancien, détail retiré)" if fr else f"- Turn {n_from} (older, detail removed)")  # fmt: skip
    line = head + (" : " if files or sites else "")
    # Do not trade the original and latest file for a long list of domains.
    priority = [files[i] for i in _revision_order(len(files))[:2]]
    reserved = ("fichiers : " if fr else "files: ") + ", ".join(priority) if priority else ""
    if len(files) > len(priority):
        reserved += f" (+{len(files) - len(priority)})"
    tail = ""
    for site in sites[:4]:
        trial = (tail + ", " if tail else ("sites lus : " if fr else "sites read: ")) + site
        if len(line) + len(reserved) + len(trial) + 3 <= limit:
            tail = trial
    shown = []
    for i in _revision_order(len(files)):  # whole names only; the count of those left out
        more = len(files) - len(shown) - 1
        bit = ("fichiers : " if fr else "files: ") + ", ".join(files[j] for j in [*shown, i])
        bit += f" (+{more})" if more else ""
        if len(line) + len(bit) + len(tail) + 3 > limit:
            continue
        shown.append(i)
    if shown:
        left = len(files) - len(shown)
        line += ("fichiers : " if fr else "files: ") + ", ".join(files[j] for j in sorted(shown))
        line += f" (+{left})" if left else ""
    elif files:
        line += f"{len(files)} " + ("fichiers" if fr else "files")
    if tail:
        line += (" ; " if files else "") + tail
    return line if len(line) <= limit else line[: limit - 1].rstrip(" ,;") + "…"


def _opening_brief(turn: list[dict], lang: str) -> str:
    """Quote only the earliest available user's own words, excluding OCR and redacting before truncation."""
    from birds.harness.guard import redact

    text = next((m.get("content") for m in turn if m.get("role") == "user"), "")
    ask, _ = _ask({"content": redact(before_transcript(str(text or "")))})
    if not ask:
        return ""
    label = (
        "Earlier request (later changes take precedence)"
        if lang == "en"
        else "Demande antérieure (les corrections ultérieures priment)"
    )
    return f"- {label} « {_quoted(ask, 160)} »"


_PROJECT = re.compile(
    r"\b(?:projet|project|dossier|rapport|report|budget|présentation|presentation|dashboard|tableau de bord|"
    r"kpi|tableur|classeur|spreadsheet|workbook|excel|diaporama|diapo(?:sitive)?s?|slides?|powerpoint|"
    r"site|website|application|jeu|game)\b|\.(?:pptx|xlsx|csv|docx|zip|html|pdf)\b",
    re.I,
)
_REVISED = re.compile(
    r"\b(?:correction|rectification|finalement|désormais|au lieu de|plutôt|remplace|instead|actually|"
    r"revised|updated|replace)\b", re.I
)
_RESET = re.compile(r"^(?:oublie|nouveau projet|autre sujet|repars de zéro|forget|new project|start over)\b", re.I)
BRIEF_MAX_CHARS = 480  # two quotes of 160 characters plus the external-data warning and their label


def _historical_text(raw: str) -> str:
    text = before_transcript(raw[:2048]).split("\n[", 1)[0].strip()
    return "" if text.startswith(("[", ">", "```")) else text


def project_brief(asks: list[str], previous: tuple[str, str] = ("", "")) -> tuple[str, str]:
    """Two short quotes from user turns still submitted, before the HTTP or model cut. No model or store.
    Limit both the scan and the work on discarded, not yet validated text. Ignore generated context,
    including image transcriptions, file notices and shared quotes. Redact before reducing to a sentence."""
    from birds.harness.guard import redact

    def quote(text: str) -> str:
        return _quoted(_ask({"content": redact(text)})[0], 160)

    opening, revision = previous
    latest = ""
    for i, raw in enumerate(asks):
        text = _historical_text(raw)
        if _RESET.match(text) and (i or opening):
            return "", ""
        if not opening:
            if i or not _PROJECT.search(text):
                return "", ""
            opening = quote(text)
        elif _REVISED.search(text):
            latest = text
    return opening, quote(latest) if latest else revision


def brief_note(brief: tuple[str, str], summary: str, lang: str, recent: list[dict]) -> str:
    """Only missing quotes, as data on a past user turn. Never append these to the system or current request."""
    from birds.harness.guard import wrap_untrusted

    opening, revision = brief
    if not opening:
        return ""
    for message in recent:
        if message.get("role") == "user":
            text = _historical_text(message.get("content") or "")
            if _RESET.match(text):
                return ""
            if _REVISED.search(text):
                revision = ""
    quotes = [f"« {q} »" for q in (opening, revision) if q and q not in summary]
    if not quotes:
        return ""
    label = ("Earlier requests. Later changes take precedence." if lang == "en"
             else "Demandes antérieures. Les corrections ultérieures priment.")
    return "\n\n" + wrap_untrusted(label + "\n" + "\n".join(quotes), lang)


def _summary(turns: list[list[dict]], lang: str, standing: dict | None = None) -> str:
    """The note of the dropped turns: the person's standing instructions first (birds.harness.standing), then one
    line per turn, numbered from the conversation's start. Within SUMMARY_CAP, the NEWEST lines stay whole and the
    older ones are folded into an aggregate line (files made, sites read) and a quoted opening brief."""
    from birds.harness import standing as standing_mod

    lng = "en" if lang == "en" else "fr"
    head = NOTE[lng]
    pinned = standing_mod.block(standing, lng)
    built = [_turn_line(k, t, lng) for k, t in enumerate(turns, 1)]
    room = SUMMARY_CAP - len(head) - 1 - (len(pinned) + 1 if pinned else 0)
    reserve = SUMMARY_LINE  # for the aggregate line, when older turns do not fit
    kept: list[str] = []
    used = 0
    first_kept = len(built)
    for i in range(len(built) - 1, -1, -1):
        line = built[i][0]
        need = len(line) + 1
        if used + need > room - (reserve if i > 0 else 0):
            break
        kept.insert(0, line)
        used += need
        first_kept = i
    lines = []
    if first_kept > 0:
        # A failed facts call must not leave a project reduced to filenames. Keep the opening as
        # historical data, not a standing instruction, within the same budget as the other lines.
        brief = _opening_brief(turns[0], lng)
        if brief:
            used += len(brief) + 1
            while kept and used + reserve > room:
                used -= len(kept.pop(0)) + 1
                first_kept += 1
            kept.insert(0, brief)
        lines.append(
            _aggregate(
                1, first_kept, [b[1] for b in built[:first_kept]], lng, min(SUMMARY_LINE, max(80, room - used - 1))
            )
        )
    lines += kept
    out = head + "\n" + "\n".join(lines)
    return (pinned + "\n" + out if pinned else out)[: SUMMARY_CAP + len(pinned) + 1]


def _carry_checklist(turn: list[dict], number: int, kept: list[dict], lang: str, cap_chars: int, room: int) -> int:
    """Quote the preceding answer's open steps as historical data. Preserve the assistant
    role and leave the more recent answer and its original memo last."""
    from birds.harness.guard import UNTRUSTED_NOTE, redact, wrap_untrusted

    if kept[0]["role"] != "user" or _RESET.match(_historical_text(kept[0]["content"])):
        return 0
    target = next((m for m in kept if m["role"] == "assistant"), None)
    answer = next((m for m in reversed(turn) if m.get("role") == "assistant"), {})
    if target is None or not answer.get("memo"):
        return 0
    parts = memo_parts(answer["memo"])
    keys = [lab[key] for lab in MEMO_LABELS.values() for key in ("todo", "open")]
    pending = next((parts[key][0] for key in keys if parts.get(key)), "")
    if not pending:
        return 0
    original = target["content"]
    newer = memo_parts(original)
    if any(key in newer for key in keys) or any("todo_write" in part for lab in MEMO_LABELS.values()
                                              for part in newer.get(lab["tools"], [])):
        return 0  # a later checklist, including a fully checked one, supersedes the earlier plan
    label = (f"Unchecked at turn {number}. Verify against later work and the current request."
             if lang == "en" else f"Non coché au tour {number}. Vérifier selon la suite et la demande actuelle.")
    # The client supplies history. Apply the warning independently of any marker in the original.
    for warning in UNTRUSTED_NOTE.values():
        pending = pending.removeprefix(_field(warning, 100)).lstrip()
    quote = _quoted(redact(pending), 440)
    field = label + " : " + _field(wrap_untrusted(f"« {quote} »", lang), 540)
    # Only inside the memo: don't turn it into visible prose for a correction or a translation.
    at = max(original.rfind(head) + len(head) for head in _HEADS if head in original) if newer else 0
    if at:
        if len(original) - at + len(field) + 30 > RENDER_CAP:
            return 0
        result = original[:at] + field + " | " + original[at:]
    else:
        head = MEMO_LABELS["en" if lang == "en" else "fr"]["head"]
        result = f"{original}\n\n[{head} — {field}]"
    cost = tokens(result) - tokens(original)
    if len(result) > cap_chars or cost > room:
        return 0
    target["content"] = result
    return cost


def window(
    history: list[dict], budget_tokens: int, *, lang: str = "fr", msg_cap_tokens: int = 3168, facts_for=None,
    keep_reasoning: int = 0, keep_turns: int = 2, on_compact=None,
) -> tuple[list[dict], str, dict]:
    """(messages to send, summary note or "", stats). ``history`` excludes the system and the current user message.

    Hysteresis cut: the kept history grows until it passes HIGH = budget; then the oldest whole turns are dropped
    until it is under LOW = HIGH / 2. The cut is replayed over the conversation from its start, so it is a pure
    function of the history (stateless server) and only moves about once per HIGH/2 tokens of new conversation:
    between two moves, turn N+1's prompt starts with exactly the bytes of turn N's prompt (vLLM prefix cache).
    Every message is capped at ``msg_cap_tokens`` (a longer tail for memos). The newest turn is always kept.

    The note carries the standing instructions of the DROPPED turns (the kept ones still show them in their own
    words): it changes only when the cut moves, so the prefix cache is kept.

    ``facts_for(blocks, lang) -> [[{"turn", "fact"}], …]`` (birds.harness.compaction.facts_for): the facts the model
    kept of each block of dropped turns, one block per move of the cut ({"first": number of its first turn,
    "turns": its turns}), checked against those turns; they follow the extractive lines in the note. None: the
    extractive note alone (the training data, the offline tools).

    ``keep_reasoning`` (tokens; 0 = never, the default): the reasoning an earlier answer carries (``reasoning``, the
    page's « keepthink » arm, birds/harness/codearms.py) goes back with it as ``reasoning_content``, for the newest
    ``keep_turns`` answers that kept turns hold, within this many tokens AND the room the kept turns leave in the
    budget: over it, the oldest reasoning goes first, then a newer one is cut to its end; no turn is ever dropped
    for a reasoning, and the cut above is computed without them (the prefix moves the same way).
    """
    from birds.harness import standing as standing_mod

    cap_chars = int(msg_cap_tokens * CHARS_PER_TOKEN)
    turns = _turns([m for m in history if m.get("role") in ("user", "assistant")])
    rendered = [[_render(m, lang, cap_chars) for m in t] for t in turns]
    sizes = [sum(tokens(m["content"]) for m in t) for t in rendered]
    high, low = budget_tokens, budget_tokens // 2
    drop, running, carried, moved = 0, 0, 0, False
    cuts = [0]  # where the cut stood after each move: the blocks of dropped turns, each summarised once
    for k, size in enumerate(sizes):  # replay: as if each turn were the newest
        running += size
        moved = False
        if running > high:
            while drop < k and running > low:
                running -= sizes[drop] + carried
                carried = 0
                drop += 1
                moved = True
            if moved:
                cuts.append(drop)
                # Charge the quote once, when the cut moves. A growing suffix must not rewrite the prefix.
                carried = _carry_checklist(turns[drop - 1], drop, rendered[drop], lang, cap_chars, high - running)
                running += carried
    kept = _still_shown([m for t in rendered[drop:] for m in t])
    thought = 0
    if keep_reasoning > 0:
        kept, thought = _with_reasoning(kept, [m for t in turns[drop:] for m in t],
                                        min(keep_reasoning, max(0, budget_tokens - sum(tokens(m["content"]) for m in kept))),
                                        keep_turns)  # fmt: skip
    if moved and on_compact:  # replaying an unchanged cut is not another compaction
        on_compact()
    gone = turns[:drop]
    pinned = standing_mod.merge([m for t in gone for m in t]) if drop else {}
    note = _summary(gone, lang, pinned) if drop else ""
    n_facts = 0
    if drop and facts_for is not None:
        blocks = [{"first": a + 1, "turns": turns[a:b]} for a, b in zip(cuts, cuts[1:], strict=False) if b > a]
        try:
            facts = list(facts_for(blocks, "en" if lang == "en" else "fr") or [])
        except Exception:  # noqa: BLE001 - the extractive note stands in
            facts = []
        block = facts_block(facts, lang)
        if block:
            note += "\n" + block
            n_facts = block.count("\n")  # one line per displayed fact below the heading
    stats = {
        "turns": len(turns),
        "dropped_turns": drop,
        "cut_moved": moved,
        "history_tokens_est": sum(tokens(m["content"]) for m in kept),
        "full_tokens_est": sum(sizes),
        "budget": budget_tokens,
        **({"summary": "facts" if n_facts else "extractive", "facts": n_facts,
            "summary_tokens_est": tokens(note)} if drop else {}),
        **({"standing": sorted(pinned)} if pinned else {}),
        **({"reasoning_tokens_est": thought} if keep_reasoning > 0 else {}),
    }
    return kept, note, stats


def _with_reasoning(kept: list[dict], originals: list[dict], budget: int, turns: int) -> tuple[list[dict], int]:
    """(kept with ``reasoning_content`` on the newest answers that carried one, its estimated tokens): newest first,
    while ``budget`` lasts; the one that no longer fits whole keeps its end (its plan), then nothing older."""
    out, used, n = list(kept), 0, 0
    for i in range(len(out) - 1, -1, -1):
        if n >= turns or used >= budget:
            break
        src = originals[i] if i < len(originals) else {}
        text = str(src.get("reasoning") or "").strip() if out[i].get("role") == "assistant" else ""
        if not text:
            continue
        left = budget - used
        if tokens(text) > left:
            text = text[-int(left * CHARS_PER_TOKEN):].lstrip()
            if tokens(text) < 200:  # a few words of a reasoning say nothing: none rather than a fragment
                break
        out[i] = {**out[i], "reasoning_content": text}
        used, n = used + tokens(text), n + 1
    return out, used


FACTS_HEAD = {
    "fr": "Faits retenus de ces tours (historique, les dernières corrections de la personne priment) :",
    "en": "Facts kept from these turns (history, the person's latest corrections take priority):",
}
FACTS_CAP = 1100  # characters shared by all blocks of dropped turns


def facts_block(facts: list[list[dict]], lang: str) -> str:
    """Share space in rounds, one whole fact per block. A fixed per-block character budget can shrink below
    one line and silently erase every fact. Give each block's latest revision first choice, then its original
    brief, then the remaining details from newest to oldest. Render in chronological order."""
    lng = "en" if lang == "en" else "fr"
    groups = []
    for block in reversed(facts):
        rows = []
        for i, f in enumerate(block or []):
            if not isinstance(f, dict) or not f.get("fact"):
                continue
            k = int(f.get("turn") or 0)
            line = f"- {'tour' if lng == 'fr' else 'turn'} {k} : {_quoted(f['fact'], 180)}"
            rows.append((k, i, line))
        if rows:
            rows.sort()
            groups.append([rows[i] for i in _revision_order(len(rows))])
    remaining = FACTS_CAP
    selected = []
    for rank in range(max(map(len, groups), default=0)):
        for group in groups:
            if rank < len(group) and len(group[rank][2]) + 1 <= remaining:
                selected.append(group[rank])
                remaining -= len(group[rank][2]) + 1
    lines = [line for _, _, line in sorted(selected)]
    return FACTS_HEAD[lng] + "\n" + "\n".join(lines) if lines else ""
