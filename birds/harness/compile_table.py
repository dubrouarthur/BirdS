"""A table compiled from public sources (« fais pour tous les épisodes »), on the deep research machinery.

Owner report 04/12/2026 (« on a un gros souci »): after a sourced answer on the Star Academy 2026 audiences, Bird
offered « un tableau récapitulatif des scores par épisode si vous me donnez les dates » and then answered « fais pour
tous les episodes » four times with the same « Ce que je vous demande : dates, épisodes, scores » block, no search at
all. A request to compile public data (the audiences of each episode, a price month by month, a season's results) is a
gathering loop the harness runs and the model drives, one short typed generation at a time:

    plan (1 generation, plan_search: one query per date, week, episode or item, plus one for the total count)
    -> searches in parallel -> up to 10 pages read (the research caps) -> 3 row extractors in parallel (record_rows:
    each row with its source number and the exact quote holding its values) -> checks in code (the quote is in its
    page, every figure of a cell is in its quote; a cell that fails becomes « non trouvé ») -> the table by code:
    one row per key (deduplicated), a Source column ([n] per row), « N épisodes trouvés sur M au total » (M only when
    a source writes it; « au total », never « diffusés »: a season's announced count holds episodes not yet shown),
    the sources and what Bird did.

Nothing the model writes outside a quote found in a page reaches the table: no example row, no figure from memory.
Budget: the research's (6 generations at most, 4 used here; t0 + 240 s; reading stops at t0 + 110 s), progress on
the research board (« Ce que Bird a fait »). The table is shown inline (Markdown, a Source column) and as a table card
(``table_widget``: today the sortable matrix card; the inline/sheet table of fix/tables can replace it there).

``NOTE`` is the single agent's version of the same order (router off, no team): search, read, table with sources,
gaps said, never ask the user for public data.
"""

from __future__ import annotations

import re
import time

from birds.harness import crew_checks as cc
from birds.harness.agent import Run
from birds.harness.crew import checked_sub_questions
from birds.harness.crew_tools import PLAN_SEARCH, _fn
from birds.harness.research import (
    EXTRACTORS,
    GROUP_CHARS,
    Research,
    _pl,
    date_key,
    numbers_in,
    nums,
    quoted,
    research_card,
)

MAX_QUERIES = 8
MAX_ROWS = 60
MAX_COLS = 2  # value columns (the key, the date and the source come on top)
NOT_FOUND = {"fr": "non trouvé", "en": "not found"}

_S = {"type": "string"}
RECORD_ROWS = _fn(
    "record_rows",
    "Record the rows of the table found in the extracts: each with its source number and the exact quote holding "
    "its values; the total count if an extract writes it.",
    {
        "columns": {"type": "array", "items": _S, "description": "Names of the value columns (1 or 2)."},
        "rows": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "key": {"type": "string", "description": "The episode, date or item, as written."},
                    "date": {"type": "string", "description": "Date written in the quote, or empty."},
                    "values": {"type": "array", "items": _S, "description": "The values, in the columns' order."},
                    "source": {"type": "integer", "description": "Number of the extract [n]."},
                    "quote": {"type": "string", "description": "Exact words copied from the extract."},
                },
                "required": ["key", "values", "source", "quote"],
            },
        },
        "total": {
            "type": "object",
            "description": "How many episodes, dates or items exist in all, only when an extract writes it.",
            "properties": {"count": {"type": "integer"}, "source": {"type": "integer"}, "quote": _S},
        },
    },
    ["rows"],
)

ROWS = {
    "fr": {"episode": ("Épisode", "épisode", "épisodes", "trouvés", "au total"),
           "date": ("Date", "date", "dates", "trouvées", "au total"),
           "item": ("Élément", "ligne", "lignes", "trouvées", "au total")},
    "en": {"episode": ("Episode", "episode", "episodes", "found", "in all"),
           "date": ("Date", "date", "dates", "found", "in all"),
           "item": ("Item", "row", "rows", "found", "in all")},
}  # fmt: skip

PROMPTS = {
    "fr": {
        "plan": "Sujet : {topic}. La demande : un tableau compilé de sources publiques, une ligne par {row}. Écris 4 à "
        "8 requêtes web courtes (3 à 8 mots-clés, sans guillemets ni opérateur), chacune visant une partie des lignes "
        "(une date, une semaine, un numéro d'{row} ou un mois précis), plus une requête pour le nombre total "
        "d'{rows}. Chaque sous-question dit quelle partie elle couvre. Donne aussi topic : le sujet en quelques mots. "
        "Année en cours : {year}. Appelle plan_search.",
        "extract": "Voici des extraits numérotés [n]. Relève les lignes du tableau : {topic}, une ligne par {row}. "
        "Pour chaque ligne : key (l'{row} tel qu'il est écrit), date si elle est écrite, values (au plus 2 valeurs, "
        "dans l'ordre des colonnes), le numéro de l'extrait et la citation exacte, recopiée mot pour mot, qui contient "
        "ces valeurs. columns : le nom des colonnes de valeurs (par exemple « Téléspectateurs », « Part d'audience »). "
        "total : le nombre total d'{rows} s'il est écrit, avec sa citation. N'invente rien : une valeur absente de "
        "l'extrait reste vide. Appelle record_rows.",
    },
    "en": {
        "plan": "Topic: {topic}. The request: a table compiled from public sources, one row per {row}. Write 4 to 8 "
        "short web queries (3 to 8 keywords, no quotes or operators), each aimed at a part of the rows (one date, one "
        "week, one {row} number or one month), plus one query for the total number of {rows}. Each sub-question says "
        "which part it covers. Also give topic: the subject in a few words. Current year: {year}. Call plan_search.",
        "extract": "Here are numbered extracts [n]. Record the rows of the table: {topic}, one row per {row}. For each "
        "row: key (the {row} as written), date if written, values (at most 2, in the columns' order), the extract "
        "number and the exact quote, copied word for word, holding these values. columns: the names of the value "
        "columns (e.g. « Viewers », « Share »). total: the total number of {rows} if written, with its quote. Invent "
        "nothing: a value missing from the extract stays empty. Call record_rows.",
    },
}

NOTE = {
    "fr": "\n\n[Tableau à compiler — {subject}] Cherche ces données publiques toi-même : web_search (une requête par "
    "date, semaine, épisode ou élément si besoin), read_page sur les meilleures pages, puis le tableau : une ligne "
    "par {row} avec sa source [n], « non trouvé » pour une case absente des pages, et le nombre de lignes trouvées "
    "sur le total quand une source l'écrit. Ne demande jamais ces données à l'utilisateur ; aucune ligne d'exemple.",
    "en": "\n\n[Table to compile — {subject}] Look this public data up yourself: web_search (one query per date, week, "
    "episode or item if needed), read_page on the best pages, then the table: one row per {row} with its source [n], "
    "« not found » for a cell missing from the pages, and how many rows were found out of the total when a source "
    "writes it. Never ask the user for this data; no example row.",
}
REASON = {"fr": "tableau compilé de sources publiques : recherches, lecture, une ligne vérifiée par source",
          "en": "a table compiled from public sources: searches, reading, each row checked in its source"}  # fmt: skip


def note(subject: str, rows: str, lang: str) -> str:
    lg = "en" if lang == "en" else "fr"
    return NOTE[lg].format(subject=subject[:120], row=ROWS[lg].get(rows, ROWS[lg]["item"])[1])


# ------------------------------------------------------------------ checks in code


def _clean(v, limit: int) -> str:
    return " ".join(str(v or "").split())[:limit].strip(" ;,")


def _column_names(raw, lang: str) -> list[str]:
    names = []
    for c in raw if isinstance(raw, list) else []:
        c = _clean(c, 30)
        if c and not re.search(r"\d", c) and not re.search(r"[\[\]{}<>|]", c) and c not in names:
            names.append(c)
    base = ["Valeur", "Valeur 2"] if lang != "en" else ["Value", "Value 2"]
    return (names + base[len(names):])[:MAX_COLS]


_ORDINALS = (
    ("premier", "première", "first"), ("deuxième", "second"), ("troisième", "third"), ("quatrième", "fourth"),
    ("cinquième", "fifth"), ("sixième", "sixth"), ("septième", "seventh"), ("huitième", "eighth"),
    ("neuvième", "ninth"), ("dixième", "tenth"), ("onzième", "eleventh"), ("douzième", "twelfth"),
    ("treizième", "thirteenth"), ("quatorzième", "fourteenth"), ("quinzième", "fifteenth"),
    ("seizième", "sixteenth"), ("dix-septième", "seventeenth"), ("dix-huitième", "eighteenth"),
    ("dix-neuvième", "nineteenth"), ("vingtième", "twentieth"),
)  # fmt: skip


def _key_in(key: str, text: str) -> bool:
    """Every number of the key is written in ``text``, as a figure or as an ordinal (« Prime 3 » from « le
    troisième prime », « 1er », « 3e »)."""
    folded = cc.fold(text)
    for _raw, v, _y in nums(key):
        n = int(v) if float(v).is_integer() else None
        if numbers_in(_raw, text):
            continue
        words = _ORDINALS[n - 1] if n and 1 <= n <= len(_ORDINALS) else ()
        if n and (any(re.search(rf"(?<![a-z]){re.escape(cc.fold(w))}(?![a-z])", folded) for w in words)
                  or re.search(rf"(?<!\d){n}\s*(?:er|re|e|eme|ème|nd|rd|th|st)\b", text)):  # fmt: skip
            continue
        return False
    return True


_MONTH = (r"janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[uû]t|septembre|octobre|novembre|d[ée]cembre|january|"
          r"february|march|april|june|july|august|september|october|november|december")
# a date written in a quote (« samedi 24 octobre 2026 », « 24/10/2026 », « 2026-10-24 », « octobre 2026 », « 2026 »):
# its day and year are never a cell's value, nor an episode's number
_DATE_SPAN = re.compile(
    rf"\b(?:[0-3]?\d(?:er|st|nd|rd|th)?\s+)?(?:{_MONTH})(?:\s+[0-3]?\d(?:st|nd|rd|th)?,?)?(?:\s+(?:1[89]|20)\d\d)?\b|"
    r"\b[0-3]?\d[/.-][01]?\d[/.-](?:\d{4}|\d{2})\b|\b(?:1[89]|20)\d\d-[01]\d-[0-3]\d\b|\b(?:1[89]|20)\d\d\b",
    re.I,
)
_ROW_WORD = (r"(?:[ée]pisodes?|primes?|[ée]missions?|semaines?|journ[ée]es?|[ée]tapes?|matchs?|weeks?|matchdays?|"
             r"stages?|n°|#|ep\.?)")


def _no_dates(text: str) -> str:
    return _DATE_SPAN.sub(" ", text or "")


def _key_ok(key: str, quote: str) -> bool:
    """The key is in its quote: its date part (« 24 octobre 2026 ») among the quote's numbers, its other numbers
    (« Prime 24 ») outside the quote's dates, as figures or ordinals (``_key_in``)."""
    dates = " ".join(m.group(0) for m in _DATE_SPAN.finditer(key))
    return (not dates or numbers_in(dates, quote)) and _key_in(_no_dates(key), _no_dates(quote))


def _value_text(key: str, quote: str) -> str:
    """The part of the quote a value may come from: its dates out (« diffusé le samedi 24 octobre 2026 » gives no
    audience of 24 nor a share of 2026) and the key's own number out (« le prime 3 » gives no value of 3)."""
    text = _no_dates(quote)
    for _raw, v, _y in nums(_no_dates(key)):
        if float(v).is_integer():
            text = re.sub(rf"(\b{_ROW_WORD}\s*){int(v)}(?![\d,.])", r"\1 ", text, flags=re.I)
    return text


def check_rows(raw, pages: dict[int, dict]) -> tuple[list[dict], dict]:
    """Keep the rows whose quote is in their page; a value whose figures are not all in the quote is blanked (« non
    trouvé »), a row left with no value is dropped. The key's numbers must be in the quote, as figures or ordinals
    (« Prime 3 » from a quote that never says 3 or « troisième » is not a row); the date's in the quote or its page."""
    stats = {"seen": 0, "no_quote": 0, "blanked": 0, "empty": 0}
    out = []
    for r in raw if isinstance(raw, list) else []:
        if not isinstance(r, dict):
            continue
        stats["seen"] += 1
        try:
            n = int(r.get("source"))
        except (TypeError, ValueError):
            n = -1
        page = pages.get(n)
        key, quote = _clean(r.get("key"), 60), _clean(r.get("quote"), 400)
        if page is None or not key or not quoted(quote, page["text"]):
            stats["no_quote"] += 1
            continue
        if not _key_ok(key, quote):  # the quote holds the row: its key's numbers too, never a date's
            stats["no_quote"] += 1
            continue
        allowed = _value_text(key, quote)
        date = _clean(r.get("date"), 40)
        if date and not numbers_in(date, quote, years_from=page["text"]):
            date = ""
        values = []
        for v in (r.get("values") or [])[:MAX_COLS] if isinstance(r.get("values"), list) else []:
            v = _clean(v, 40)
            if v and (not re.search(r"\d", v) or not numbers_in(v, allowed)):
                stats["blanked"] += 1  # a figure not in its quote (its dates and key number out), or a word
                v = ""
            values.append(v)
        if not any(values):
            stats["empty"] += 1
            continue
        out.append({"key": key, "date": date, "values": values + [""] * (MAX_COLS - len(values)), "n": n,
                    "quote": quote})  # fmt: skip
        if len(out) >= MAX_ROWS:
            break
    return out, stats


def check_total(raw, pages: dict[int, dict]) -> dict | None:
    """The total count, only when its quote is in its page and writes that very number."""
    if not isinstance(raw, dict):
        return None
    try:
        count, n = int(raw.get("count")), int(raw.get("source"))
    except (TypeError, ValueError):
        return None
    page, quote = pages.get(n), _clean(raw.get("quote"), 300)
    if page is None or not 0 < count < 1000 or not quoted(quote, page["text"]) or not numbers_in(str(count), quote):
        return None
    return {"count": count, "n": n, "quote": quote}


def _order(row: dict, kind: str, i: int) -> tuple:
    if kind == "episode":
        m = re.search(r"\d+", row["key"])
        if m:
            return (0, int(m.group(0)), i)
    k = date_key(row["date"] or row["key"])
    return (1, k, i) if k else (2, "", i)


def merge_rows(rows: list[dict], kind: str) -> list[dict]:
    """One row per key (folded): the first sourced row wins, its empty cells filled by a later row of the same key
    (the source of a filled cell is kept with the row's own). Sorted by episode number, else by date, else as found."""
    by: dict[str, dict] = {}
    order: list[str] = []
    for r in rows:
        k = cc.fold(r["key"])
        if k not in by:
            by[k] = {**r, "values": list(r["values"]), "ns": [r["n"]]}
            order.append(k)
            continue
        cur = by[k]
        for j, v in enumerate(r["values"]):
            if v and not cur["values"][j]:
                cur["values"][j] = v
                if r["n"] not in cur["ns"]:
                    cur["ns"].append(r["n"])
        if not cur["date"] and r["date"]:
            cur["date"] = r["date"]
    out = [by[k] for k in order]
    return [r for _, r in sorted(((_order(r, kind, i), r) for i, r in enumerate(out)), key=lambda x: x[0])]


def table(rows: list[dict], columns: list[str], kind: str, lang: str) -> tuple[list[str], list[list[str]]]:
    """(header, cells): the key, the date when any row has one, the value columns, the Source ([n] per row); a
    missing cell says « non trouvé »."""
    lg = "en" if lang == "en" else "fr"
    miss = NOT_FOUND[lg]
    dated = any(r["date"] for r in rows) and kind != "date"
    head = [ROWS[lg][kind][0]] + (["Date"] if dated else []) + columns + ["Source"]
    cells = []
    for r in rows:
        line = [r["key"]] + ([r["date"] or miss] if dated else [])
        line += [v or miss for v in r["values"][: len(columns)]]
        line.append(" ".join(f"[{n}]" for n in r["ns"]))
        cells.append(line)
    return head, cells


def markdown_table(head: list[str], cells: list[list[str]]) -> str:
    def esc(c: str) -> str:
        return str(c).replace("|", "/")

    lines = ["| " + " | ".join(esc(h) for h in head) + " |", "|" + "|".join("---" for _ in head) + "|"]
    lines += ["| " + " | ".join(esc(c) for c in row) + " |" for row in cells]
    return "\n".join(lines)


def count_line(found: int, total: dict | None, kind: str, lang: str) -> str:
    lg = "en" if lang == "en" else "fr"
    _, one, many, got, of = ROWS[lg][kind]
    noun = many if (found > 1 if lg == "fr" else found != 1) else one
    if lg == "fr" and kind == "episode" and found <= 1:
        got = "trouvé"
    elif lg == "fr" and found <= 1:
        got = "trouvée"
    if total:
        # « au total » / « in all »: the count a source writes (an announced season included), never « diffusés »
        return (f"**{found} {noun} {got} sur {total['count']} {of}** [{total['n']}]" if lg == "fr" else
                f"**{found} {noun} {got} out of {total['count']} {of}** [{total['n']}]")
    return (f"**{found} {noun} {got}** ; nombre total non trouvé dans les sources" if lg == "fr" else
            f"**{found} {noun} {got}**; total count not found in the sources")


def table_widget(head: list[str], cells: list[list[str]], title: str, lang: str) -> dict | None:
    """The table card of the compiled rows (thin adapter: today the sortable matrix card, origin « sources »; the
    inline/sheet table mechanism of fix/tables can take its place here without touching the recipe)."""
    from birds.harness import modules

    fr = lang != "en"
    return modules.matrix(head, cells, title=title, lang=lang, origin="sources",
                          notes=["Chaque ligne vient de la page citée ; « non trouvé » : absent des pages lues." if fr
                                 else "Each row comes from the page cited; « not found »: missing from the pages "
                                 "read."])  # fmt: skip


def chips(kind: str, gaps: bool, lang: str) -> list[dict]:
    """2-3 next steps Bird can do itself (continuity: the table is shown again, as a new version, on each)."""
    fr = lang != "en"
    out = []
    if gaps:
        out.append({"label": "Complète les cases manquantes" if fr else "Fill in the missing cells",
                    "prompt": "Cherche les valeurs « non trouvé » et complète le tableau" if fr else
                    "Look up the « not found » values and complete the table"})  # fmt: skip
    out.append({"label": "Trace la courbe" if fr else "Plot it",
                "prompt": "Trace la courbe de ce tableau" if fr else "Plot this table as a line chart"})
    out.append({"label": "Exporte en tableur" if fr else "Export as a spreadsheet",
                "prompt": "Exporte ce tableau en tableur (.xlsx)" if fr else "Export this table as a spreadsheet (.xlsx)"})
    return out[:3]


# ------------------------------------------------------------------ the recipe


class Compile(Research):
    """Plan per row, search, read, extract rows with their quotes, check them in code, the table by code."""

    def _plan(self) -> list[tuple[str, str]]:
        lanes = [("planificateur", "plan"), ("chercheur", "research")]
        lanes += [(f"lecteur_{i}", "brief") for i in range(1, EXTRACTORS + 1)]
        return lanes + [("verificateur", "check")]

    def _research_run(self) -> Run:
        return self._compile_run()

    def _subject(self) -> str:
        """The router's grounded subject (decision.signals), else the one the server reads in the conversation;
        never « fais pour tous les épisodes »."""
        from birds.harness import router

        got = _clean((self.d.signals or {}).get("subject"), 120)
        return got or router.compile_subject(getattr(self, "kept", None), self.lang) or super()._subject()

    def _kind(self) -> str:
        k = (self.d.signals or {}).get("rows")
        return k if k in ("episode", "date", "item") else "item"

    # -------------------------------------------------------------- 1. plan: one query per part of the rows
    def _compile_plan(self, topic: str, kind: str) -> tuple[list[str], list[str], str]:
        fr = self.lang == "fr"
        lg = "fr" if fr else "en"
        year = time.localtime().tm_year
        data = ("Demande : " if fr else "Request: ") + self.instr + "\n" + ("Sujet : " if fr else "Subject: ") + topic
        if self.history:
            data = self.history + "\n\n" + data
        self._step("planificateur", "running", "plan")
        prompt = PROMPTS[lg]["plan"].format(topic=topic, row=ROWS[lg][kind][1], rows=ROWS[lg][kind][2], year=year)
        g = self._gen("planificateur", "plan", self._user(data, prompt), [PLAN_SEARCH], 520, temperature=0.0,
                      until=self.t0 + 40)  # fmt: skip
        args = self._args(g, "plan_search") or {}
        pairs = checked_sub_questions(args, topic + " " + self.instr, MAX_QUERIES)
        planned = bool(pairs)
        topic = (self._planned_topic(args) if planned else None) or topic
        if not pairs:  # the plan failed: queries written by code from the subject only (no facts in them)
            many = ROWS[lg][kind][2]
            pairs = [(f"{topic} ({many})", f"{topic} {('par ' + ROWS[lg][kind][1]) if fr else ('per ' + ROWS[lg][kind][1])}"),
                     (f"{topic} — {('nombre de ' + many) if fr else ('number of ' + many)}", f"{topic} {year}"),
                     (topic, topic)]  # fmt: skip
        questions = [q for q, _ in pairs]
        queries = list(dict.fromkeys(qq for _, qq in pairs))[:MAX_QUERIES]
        self.trace["planned"] = len(questions) if planned else 0
        self.board["topic"] = topic
        self._board(phase="search", questions=[{"id": f"q{i + 1}", "text": q, "query": qq, "status": "open",
                                                "claims": 0} for i, (q, qq) in enumerate(pairs)],
                    queries=[{"q": q, "status": "queued", "results": 0} for q in queries])  # fmt: skip
        detail = (f"{_pl(len(queries), 'requête', 'requêtes')}" if fr else _pl(len(queries), "query", "queries", False)
                  ) if planned else ("plan par défaut" if fr else "default plan")  # fmt: skip
        if g:
            self._step("planificateur", "done", "plan", tokens=g["tokens"], seconds=g["seconds"], detail=detail,
                       questions=questions[:3], planned=planned)  # fmt: skip
        else:
            self._step("planificateur", "done", "plan", detail=detail, questions=questions[:3])
        return questions, queries, topic

    # -------------------------------------------------------------- 3. rows, checked in code
    def _extract_rows(self, pages: list[dict], topic: str, kind: str) -> tuple[list[dict], dict, list[str], dict | None]:
        from concurrent.futures import as_completed

        lg = "en" if self.lang == "en" else "fr"
        groups: list[list[dict]] = [[] for _ in range(EXTRACTORS)]
        for i, p in enumerate(pages):
            groups[i % EXTRACTORS].append(p)
        by_n = {p["n"]: p for p in pages}
        jobs = [(f"lecteur_{i + 1}", g) for i, g in enumerate(groups) if g]
        for i in range(len(jobs), EXTRACTORS):
            self._step(f"lecteur_{i + 1}", "skipped", "brief", detail="—")
        self._board(phase="extract")
        prompt = PROMPTS[lg]["extract"].format(topic=topic, row=ROWS[lg][kind][1], rows=ROWS[lg][kind][2])

        def one(job):
            lane, group = job
            data, size = [], 0
            for p in group:
                block = f"[{p['n']}] {p['title']}" + (f" ({p['domain']})" if p["domain"] else "") + "\n" + p["extract"]
                if size + len(block) > GROUP_CHARS:
                    block = block[: max(0, GROUP_CHARS - size)]
                data.append(block)
                size += len(block)
            g = self._gen(lane, "brief", self._user("\n\n".join(data), prompt), [RECORD_ROWS], 1600, temperature=0.0,
                          until=self.t0 + 175)  # fmt: skip
            args = self._args(g, "record_rows") or {}
            raw = args.get("rows")
            if isinstance(raw, str):
                raw = cc.json_repair(raw)
            mine = {p["n"]: by_n[p["n"]] for p in group}
            got, stats = check_rows(raw, mine)
            total = check_total(args.get("total") if not isinstance(args.get("total"), str)
                                else cc.json_repair(args["total"]), mine)  # fmt: skip
            if g:
                self._step(lane, "done", "brief", tokens=g["tokens"], seconds=g["seconds"],
                           detail=(f"{_pl(len(got), 'ligne vérifiée', 'lignes vérifiées')} sur {stats['seen']}" if lg == "fr"
                                   else f"{_pl(len(got), 'row checked', 'rows checked', False)} of {stats['seen']}"))  # fmt: skip
            return got, stats, args.get("columns"), total

        rows, totals, names, total = [], {"seen": 0, "no_quote": 0, "blanked": 0, "empty": 0}, [], None
        for f in as_completed([self.pool.submit(one, j) for j in jobs]):
            got, stats, cols, tot = f.result()
            rows += got
            for k in totals:
                totals[k] += stats[k]
            if cols and not names:
                names = cols
            if tot and (total is None or tot["count"] > total["count"]):
                total = tot
            for s in self.board["sources"]:
                if s.get("n"):
                    s["claims"] = sum(1 for r in rows if r["n"] == s["n"])
            self._board(claims={"seen": totals["seen"], "checked": len(rows), "dropped": totals["seen"] - len(rows),
                                "crossed": 0})  # fmt: skip
        self.trace.update(rows=len(rows), rows_seen=totals["seen"])
        return rows, totals, _column_names(names, self.lang), total

    # -------------------------------------------------------------- the whole run
    def _compile_run(self) -> Run:
        fr = self.lang == "fr"
        lg = "fr" if fr else "en"
        kind = self._kind()
        topic = self._subject()
        self._board_init(topic)
        self.consulted = []
        questions, queries, topic = self._compile_plan(topic, kind)
        pages = self._gather(queries, topic)
        raw_rows, stats, columns, total = self._extract_rows(pages, topic, kind)
        self._step("verificateur", "running", "check")
        rows = merge_rows(raw_rows, kind)
        head, cells = table(rows, columns, kind, lg)
        gaps = sum(c == NOT_FOUND[lg] for line in cells for c in line)
        title = (f"{topic[:1].upper()}{topic[1:]} — tableau compilé" if fr else f"{topic[:1].upper()}{topic[1:]} — compiled table")[:120]
        used = sorted({n for r in rows for n in r["ns"]} | ({total["n"]} if total else set()))
        by_n = {p["n"]: p for p in pages}
        parts = [f"## {title}", ""]
        if rows:
            parts += [markdown_table(head, cells), "", count_line(len(rows), total, kind, lg)]
            if gaps:
                parts.append(f"« {NOT_FOUND[lg]} » : {_pl(gaps, 'case absente', 'cases absentes')} des pages lues."
                             if fr else f"« {NOT_FOUND[lg]} »: {_pl(gaps, 'cell', 'cells', False)} missing from the "
                             "pages read.")  # fmt: skip
        else:
            parts.append(f"Aucune ligne vérifiable trouvée dans les {_pl(len(pages), 'page lue', 'pages lues')} : je "
                         "n'écris aucun chiffre qui ne soit pas dans une source." if fr else
                         f"No checkable row found in the {_pl(len(pages), 'page', 'pages', False)} read: I write no "
                         "figure that is not in a source.")  # fmt: skip
        if used:
            parts += ["", "### Sources" if fr else "### Sources", ""]
            parts += [f"{n}. [{by_n[n]['title'][:90]}]({by_n[n]['url']}) — {by_n[n]['domain']}" for n in used if n in by_n]
        did = [
            (f"{_pl(len(queries), 'recherche', 'recherches')}, {_pl(self.trace.get('read', 0), 'page lue', 'pages lues')}, "
             f"{_pl(len(pages), 'source retenue', 'sources retenues')}" if fr else
             f"{_pl(len(queries), 'search', 'searches', False)}, {_pl(self.trace.get('read', 0), 'page', 'pages', False)} "
             f"read, {_pl(len(pages), 'source', 'sources', False)} kept"),
            (f"{_pl(stats['seen'], 'ligne relevée', 'lignes relevées')}, {_pl(len(raw_rows), 'vérifiée', 'vérifiées')} "
             "mot pour mot dans sa source" + (f", {_pl(stats['blanked'], 'case vidée', 'cases vidées')} (chiffre absent "
                                             "de la citation)" if stats["blanked"] else "") if fr else
             f"{_pl(stats['seen'], 'row', 'rows', False)} found, {len(raw_rows)} checked word for word in their source"
             + (f", {_pl(stats['blanked'], 'cell', 'cells', False)} blanked (figure not in the quote)"
                if stats["blanked"] else "")),
            ("tableau écrit par le code à partir des seules lignes vérifiées" if fr else
             "table written by code from the checked rows only"),
        ]  # fmt: skip
        parts += ["", "### Ce que Bird a fait" if fr else "### What Bird did", ""] + [f"- {t}" for t in did]
        answer = "\n".join(parts)
        self._step("verificateur", "done", "check",
                   detail=(f"{_pl(len(rows), ROWS[lg][kind][1], ROWS[lg][kind][2])} · {_pl(gaps, 'case manquante', 'cases manquantes')}"
                           if fr else f"{_pl(len(rows), ROWS[lg][kind][1], ROWS[lg][kind][2], False)} · {gaps} missing"))  # fmt: skip
        counts = {"queries": len(queries), "read": self.trace.get("read", 0), "kept": len(pages), "claims": len(raw_rows),
                  "dropped": stats["seen"] - len(raw_rows), "rows": len(rows), "gaps": gaps,
                  "total": total["count"] if total else None}  # fmt: skip
        claims = [{"n": r["n"], "claim": r["key"], "quote": r["quote"], "date": r["date"], "entities": [],
                   "relations": []} for r in raw_rows]  # fmt: skip
        for q in self.board["questions"]:  # a query whose pages gave a row is resolved; the others are thin
            q["status"] = "resolved" if any(p.get("qid") == q["id"] and p["n"] in used for p in pages) else "thin"
        run = Run(lang=self.lang, flagged=self.flagged, stop_reason="answer")
        web = [p for p in pages if p["url"]]
        run.sources = [p["url"] for p in web]
        run.source_titles = {p["url"]: p["title"] for p in web}
        card = research_card(topic, questions, pages, claims, counts, self.lang)
        card["resolved"] = [q["status"] == "resolved" for q in self.board["questions"]]
        run.widgets = [card]
        tw = table_widget(head, cells, title, self.lang) if rows else None
        if tw:
            run.widgets.append(tw)
        run.chips = chips(kind, bool(gaps), self.lang) if rows else [
            {"label": "Chercher d'autres sources" if fr else "Search other sources",
             "prompt": f"Cherche d'autres sources sur {topic} et refais le tableau" if fr else
             f"Search other sources on {topic} and build the table again"}]  # fmt: skip
        self._board(phase="done")
        run.answer = answer
        self._stream(answer)
        run.usage = list(self.usage)
        run.steps = [s for _, s in sorted(self.steps, key=lambda x: x[0])]
        run.images = list(self.images)
        run.messages = [{"role": "assistant", "content": answer}]
        run.report = self._report()
        caveats = [f"{gaps} « {NOT_FOUND[lg]} »"] if gaps else []
        self._emit(self._done_event(bool(rows), "verificateur", run.report, caveats))
        return run

