"""Research before writing: the subject sheet of a deck or a document about something real (docs/HARNESS.md,
« Rechercher avant de rédiger »).

Owner's report (02/12/2026): « je demande à Bird de créer un powerpoint ou un doc sur quelqu'un ou quelque chose mais
il omet de faire des recherches dessus, du coup il hallucine ». A 4B model writes a biography from memory: invented
dates, quotations « d'un auteur inconnu », a company's figures. The harness now researches the subject itself, before
the plan or the file, with the tools it already trusts:

    decide  the router's structured output says the subject and whether it is researched (``office.subject``,
            ``office.research``: entity | topic | none). Code only vetoes (own material, attachment, pasted notes,
            template, fiction) and, when the router is off, guesses the subject from the words (``hint``), kept only
            if Wikipedia has a real card for it (never a name sent on a guess and kept on a disambiguation page).
    build   ``lookup_entity`` (Wikipedia summary CC BY-SA 4.0 + dated Wikidata facts CC0: the guard, the injection
            scan, the Wikimedia slot and its 7-day cache), then, for a topic or when no card exists, one web search
            (and one page at full depth). At most 6 numbered lines and 900 characters: the sheet.
    use     the sheet is given to the plan and to every write as « Faits établis [n] », its sources are numbered
            like the pipeline's own; with no sheet, the prompts say to stay general and the file says so.
    audit   before delivery, a point that writes a date, a figure or a quotation no source carries is dropped (an
            invented author is always dropped); names are counted only.

Nothing here calls a model. Everything a widget shows comes from a tool result.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from birds.harness import crew_checks as cc

MAX_LINES = 6
MAX_CHARS = 900
BUDGET_FAST_S = 6.0
BUDGET_FULL_S = 8.0
RESEARCH = ("entity", "topic", "none")

WP_LICENCE = "CC BY-SA 4.0"
WD_LICENCE = "CC0"

# ------------------------------------------------------------------ 1. the safety net (never a trigger)

_FIGURE = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)?(?![\w])")
# a possessive tied to the subject: « sur notre bilan », « sur Jean-Marc Dupuis, mon voisin », « about our Q3
# numbers », « avec mes notes »; never « … sur Marie Curie pour ma classe »
_OWN = re.compile(
    r"\b(?:sur|about|on|de|du|des|concernant|avec|with|from|à partir de|a partir de)\s+(?:[^\s]+\s+){0,2}?"
    r"(?:notre|nos|mon|ma|mes|our|my)\b|^\s*(?:notre|nos|mes|our|my)\b",
    re.I,
)
# documents a person writes for their own organisation or life: researched in no encyclopedia
_GENRE = re.compile(
    r"\b(?:r[èe]glement int[ée]rieur|charte|proc[ée]dure|compte[- ]rendu|ordre du jour|convocation|note de service|"
    r"fiche de poste|offre d'emploi|lettre de motivation|\bcv\b|curriculum|contrat|devis|facture|newsletter|"
    r"plan de formation|onboarding|cahier des charges|minutes|meeting notes|job description|cover letter|invoice|"
    r"business plan|pitch)\b",
    re.I,
)
_TEMPLATE = re.compile(r"\b(?:mod[èe]le vierge|trame|gabarit|template|canevas vide|blank)\b", re.I)
_FICTION = re.compile(
    r"\b(?:fictif|fictive|fictifs|fictives|imaginaire|invent[ée]e?s?|fictional|imaginary|made[- ]up|conte|"
    r"histoire pour enfants|fairy tale|bedtime story|po[èe]me|poem|nouvelle (?:fantastique|de science-fiction))\b",
    re.I,
)
_PASTED = re.compile(r"\b(?:à partir de ces|avec ces|from these|with these|ci-dessous|below|voici mes|here are my)\b",
                     re.I)  # fmt: skip


def veto(words: str, attached: bool = False) -> str | None:
    """Why this request must NOT be researched (the user's own material or a work of fiction), or None. A safety
    net only: the decision to research is the router's (or, router off, ``hint`` plus a real Wikipedia card)."""
    w = words or ""
    if attached:
        return "attachment"
    figs = [m for m in _FIGURE.findall(w) if not re.fullmatch(r"1\d{3}|20\d\d", m)]
    if len(figs) >= 2:
        return "figures"
    if len(w) > 400 or w.count("\n") >= 2 or _PASTED.search(w):
        return "pasted"
    if _OWN.search(w):
        return "own"
    if _GENRE.search(w):
        return "own_genre"
    if _TEMPLATE.search(w):
        return "template"
    if _FICTION.search(w):
        return "fiction"
    return None


_ART = r"(?:(?:le|la|les|un|une|des|du|de la|the|a|an)\s+|l['’]|de l['’])"
_LEAD = re.compile(
    rf"^{_ART}?(?:(?:histoire|history|vie|life|biographie|biography|parcours|carri[èe]re)\s+(?:de\s+|d['’]|du\s+|"
    rf"des\s+|of\s+){_ART}?)?",
    re.I,
)


_ABOUT = re.compile(r"\b(?:sur|about|on|concernant|à propos d[eu]|regarding)\s+[^\n]+", re.I)
# a deck or a document (the files this module researches for); a mail, a sheet or a code file never
FILE = re.compile(r"\b(?:pr[ée]sentation|diapo\w*|slides?|pptx?|powerpoint|deck|expos[ée]|document|docx?|word|"
                  r"rapport|report|dossier|fiche|note de synth[èe]se|synth[èe]se|essay|essai|biographie|biography)\b",
                  re.I)  # fmt: skip


def hint(words: str) -> str:
    """The subject the words name (« fais un powerpoint sur Marie Curie » -> « Marie Curie »), for the router-off
    fallback only: kept if Wikipedia has a real card for it (``build(..., hint_only=True)``)."""
    from birds.canvas import convert

    m = _ABOUT.search(words or "")
    s = convert.subject(m.group(0) if m else (words or ""))
    s = re.split(r"\s+(?:pour|for|en \d|in \d|de \d+|of \d+)\b", s)[0]
    s = _LEAD.sub("", s).strip(" ,;:.!?\"'«»")
    return s[:80]


@dataclass
class Choice:
    subject: str = ""
    research: str = "none"  # entity | topic | none
    source: str = "none"  # model | hint | veto:<why> | none
    hint_only: bool = False  # router off: the sheet is kept only on a real card that names the hint


def decide(words: str, attached: bool = False, plan=None) -> Choice:
    """The subject to research for a new deck or document, from the router's decision (the model decides) or, when
    the router is off, the words' hint. A veto (own material, fiction…) always wins."""
    why = veto(words, attached)
    if why:
        return Choice(source=f"veto:{why}")
    d = getattr(plan, "decision", None) if plan is not None else None
    if d is not None and getattr(plan, "active", False):
        c = d.get("office") if hasattr(d, "get") else None
        if c is None:
            return Choice(source="model")
        subject = str(c.args.get("subject") or "").strip()
        research = str(c.args.get("research") or ("entity" if subject else "none"))
        if not subject or research == "none":
            return Choice(source="model")
        return Choice(subject[:80], research if research in RESEARCH else "entity", "model")
    s = hint(words)
    if not s or len(s) < 3:
        return Choice(source="none")
    return Choice(s, "entity", "hint", hint_only=True)


# ------------------------------------------------------------------ 2. the sheet


@dataclass
class Sheet:
    subject: str = ""
    status: str = "skipped"  # found | none | unavailable | skipped
    lines: list[tuple[int, str]] = field(default_factory=list)  # (index in ``sources``, 1-based; text)
    sources: list[dict] = field(default_factory=list)  # {"url", "title", "licence"}
    corpus: str = ""  # every text the sheet was built from (the audit's evidence)
    widget: dict | None = None  # the entity card (lookup_entity's widget), shown as the research step's card
    qid: str = ""
    calls: list[str] = field(default_factory=list)
    seconds: float = 0.0
    research: str = "none"
    source: str = "none"

    @property
    def found(self) -> bool:
        return self.status == "found" and bool(self.lines)

    def as_dict(self) -> dict:
        return {"subject": self.subject, "status": self.status, "lines": len(self.lines),
                "sources": len(self.sources), "qid": self.qid, "calls": list(self.calls),
                "seconds": round(self.seconds, 2), "research": self.research, "source": self.source}  # fmt: skip


def _sentences(text: str, k: int) -> list[str]:
    out = [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-ZÀ-Ý«\"])", text or "") if len(s.strip()) >= 25]
    return out[:k]


def _fold_words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]{3,}", cc.fold(text)) if w not in _STOP}


_STOP = set("les des une sur pour par avec dans aux the and of from".split())


def _names_it(title: str, subject: str) -> bool:
    """The card's title is the subject asked (accents, case and a typo's letters aside): « Marie Curie » for
    « marie curiee », never « Mercure (planète) » for « Mercure de France »."""
    a, b = _fold_words(title), _fold_words(subject)
    if not a or not b:
        return False
    def inside(xs: set[str], ys: set[str]) -> bool:  # every word of xs in ys (a typo's last letters aside)
        return all(w in ys or any(len(w) >= 5 and w[:5] == y[:5] for y in ys) for w in xs)

    return inside(b, a) or inside(a, b)


def _card(widget: dict, k_extract: int = 3, k_facts: int = 4) -> list[tuple[str, str]]:
    """(source key, text) lines from an entity card: identity, the summary's first sentences, dated facts."""
    title = str(widget.get("title") or "")
    out: list[tuple[str, str]] = []
    desc = str(widget.get("description") or "")
    if desc:
        out.append(("wp", f"{title} : {desc}"))
    for s in _sentences(str(widget.get("extract") or ""), k_extract):
        out.append(("wp", s))
    for f in (widget.get("facts") or [])[:k_facts]:
        if not isinstance(f, dict) or not f.get("value"):
            continue
        line = f"{f.get('label', '')} : {f['value']}" + (f" ({f['date']})" if f.get("date") else "")
        out.append(("wd", line.strip(" :")))
    return out


def build(tool, choice: Choice, lang: str = "fr", *, full: bool = False, budget_s: float | None = None,
          unavailable: str = "") -> Sheet:  # fmt: skip
    """The subject sheet. ``tool(name, args) -> (step, text, ctx)`` is the harness's own tool call (validation,
    egress guard, injection scan); None or ``unavailable`` (secure mode, no egress): status unavailable, no call."""
    t0 = time.monotonic()
    sh = Sheet(subject=choice.subject, research=choice.research, source=choice.source)
    if not choice.subject or choice.research == "none":
        return sh
    if tool is None or unavailable:
        sh.status = "unavailable"
        return sh
    budget = budget_s if budget_s is not None else (BUDGET_FULL_S if full else BUDGET_FAST_S)
    until = t0 + budget
    pieces: list[tuple[str, str]] = []
    keys: dict[str, int] = {}
    blocked = 0

    def add_source(key: str, url: str, title: str, licence: str) -> None:
        if key not in keys and url.startswith("https://"):
            sh.sources.append({"url": url, "title": title[:120], "licence": licence})
            keys[key] = len(sh.sources)

    # a) Wikipedia + Wikidata (cached, licensed)
    try:
        sh.calls.append("lookup_entity")
        step, text, _ctx = tool("lookup_entity", {"name": choice.subject})
        w = (getattr(step, "info", None) or {}).get("widget")
        if getattr(step, "decision", "") == "blocked":
            blocked += 1
        if not getattr(step, "error", None) and not getattr(step, "flags", None) and isinstance(w, dict) and \
                w.get("qid") and (not choice.hint_only or _names_it(str(w.get("title") or ""), choice.subject)):  # fmt: skip
            sh.widget, sh.qid = w, str(w.get("qid") or "")
            add_source("wp", str(w.get("url") or ""), f"{w.get('title', '')} — Wikipédia" if lang != "en"
                       else f"{w.get('title', '')} — Wikipedia", WP_LICENCE)  # fmt: skip
            add_source("wd", str(w.get("wikidata") or ""), f"{w.get('title', '')} — Wikidata", WD_LICENCE)
            pieces = _card(w)
            sh.corpus += "\n" + str(w.get("extract") or "") + "\n" + str(w.get("description") or "") + "\n" + \
                "\n".join(t for _, t in pieces)  # fmt: skip
    except Exception:  # noqa: BLE001 - a lookup that fails leaves the web search, never a broken turn
        pass
    # b) a topic, or no card: one web search (snippets), one page at full depth
    if not choice.hint_only and (not pieces or choice.research == "topic") and time.monotonic() < until:
        try:
            sh.calls.append("web_search")
            step, text, ctx = tool("web_search", {"query": choice.subject[:200], "max_results": 4})
            if getattr(step, "decision", "") == "blocked":
                blocked += 1
            results = [] if getattr(step, "error", None) else list((getattr(step, "info", None) or {}).get("results")
                                                                    or [])  # fmt: skip
            want = _fold_words(choice.subject)
            results = [r for r in results if want & _fold_words(f"{r.get('title', '')} {r.get('snippet', '')}")]
            read = False
            if full and results and time.monotonic() < until:
                r = results[0]
                url = str(r.get("url") or "")
                if url.startswith("https://"):
                    sh.calls.append("read_page")
                    step2, page, _ = tool("read_page", {"url": url}, ctx=ctx)
                    if not getattr(step2, "error", None) and not getattr(step2, "flags", None):
                        body = page.split("\n\n", 1)[-1]
                        ext = cc.evidence(body, list(want)[:8], None, 600, need_figure=False)
                        sents = [s for s in re.split(r"(?<=[.!?])\s+|\n+", ext) if 40 <= len(s) <= 300][:3]
                        if sents:
                            add_source(url, url, str(r.get("title") or url), "")
                            pieces += [(url, s) for s in sents]
                            sh.corpus += "\n" + body[:20000]
                            read = True
            if not read:
                for r in results[:3]:
                    url, snip = str(r.get("url") or ""), " ".join(str(r.get("snippet") or "").split())
                    if url.startswith("https://") and len(snip) >= 40:
                        add_source(url, url, str(r.get("title") or url), "")
                        pieces.append((url, snip[:240]))
                        sh.corpus += "\n" + snip
        except Exception:  # noqa: BLE001
            pass
    total = 0
    for key, text in pieces:
        if key not in keys or len(sh.lines) >= MAX_LINES:
            continue
        text = " ".join(text.split())
        if total + len(text) > MAX_CHARS:
            text = text[: max(0, MAX_CHARS - total)].rsplit(" ", 1)[0]
            if len(text) < 25:
                break
        sh.lines.append((keys[key], text))
        total += len(text)
    sh.sources = [s for i, s in enumerate(sh.sources, 1) if any(n == i for n, _ in sh.lines)] or []
    if sh.lines:  # renumber after dropping unused sources
        old = sorted({n for n, _ in sh.lines})
        remap = {o: i for i, o in enumerate(old, 1)}
        sh.lines = [(remap[n], t) for n, t in sh.lines]
    sh.status = "found" if sh.lines else ("unavailable" if blocked and blocked == len(sh.calls) else "none")
    sh.seconds = time.monotonic() - t0
    return sh


def lines_for(sheet: Sheet, title: str, k: int = 3) -> list[tuple[int, str]]:
    """The identity line, then the ``k`` lines that share the most words with a slide's title."""
    if not sheet.lines:
        return []
    head, rest = sheet.lines[0], sheet.lines[1:]
    want = _fold_words(title)
    ranked = sorted(rest, key=lambda x: -len(want & _fold_words(x[1])))
    return [head] + ranked[:k]


def note(sheet: Sheet, lang: str, numbers: dict[int, int] | None = None, lines: list | None = None) -> str:
    """The sheet as a prompt block (``numbers`` maps the sheet's source index to the turn's citation number); with
    no sheet, the honest instruction."""
    fr = lang != "en"
    if sheet.found:
        rows = lines if lines is not None else sheet.lines
        num = numbers or {}
        body = "".join(f"[{num.get(n, n)}] {t}\n" for n, t in rows)
        return (f"Faits établis sur « {sheet.subject} » (sources vérifiées) :\n{body}"
                "Appuie-toi sur ces faits et cite-les par leur numéro ; n'ajoute aucune date, aucun chiffre, aucune "
                "citation ni aucun nom qui n'y figure pas ou ne vient pas de la demande.\n" if fr else
                f"Established facts about \"{sheet.subject}\" (checked sources):\n{body}"
                "Rely on these facts and cite them by number; add no date, figure, quotation or name that is not "
                "here or in the request.\n")  # fmt: skip
    if sheet.status in ("none", "unavailable"):
        return (f"Aucune source trouvée sur « {sheet.subject} » : reste général, n'écris ni date, ni chiffre, ni "
                "citation, ni nom absent de la demande, et propose à l'utilisateur de préciser ou d'ajouter ses "
                "sources.\n" if fr else
                f"No source found about \"{sheet.subject}\": stay general, write no date, figure, quotation or name "
                "that is not in the request, and offer the user to add details or sources.\n")  # fmt: skip
    return ""


def notice(sheet: Sheet, lang: str, secure: bool = False) -> str:
    """The warn callout of a file written without research (shown in the file and said in the chat)."""
    fr = lang != "en"
    if secure:
        return ("Rédigé sans recherche (mode sécurisé : hors ligne) — noms et dates à vérifier." if fr else
                "Written without research (secure mode: offline) — check names and dates.")  # fmt: skip
    return (f"Rédigé sans recherche : aucune source trouvée sur « {sheet.subject} » — noms et dates à vérifier."
            if fr else f"Written without research: no source found about \"{sheet.subject}\" — check names and "
            "dates.")  # fmt: skip


# ------------------------------------------------------------------ 3. the audit (before delivery)


def _this_years() -> set[int]:
    y = time.localtime().tm_year
    return {y, y + 1}


def problem(text: str, corpus: str, words: str, *, figures: bool = True) -> str:
    """Why this point must go ('' when it may stay): a date, a figure or a quotation no source carries, or a
    quotation of an invented author."""
    t = re.sub(r"\[\^?\d{1,2}\]", " ", text or "")
    if cc.GENERIC_AUTHOR.search(t) and (cc.quotations(t) or re.search(r"citation|quote", t, re.I)):
        return "quote_author"
    for q in cc.quotations(t):
        if not cc.quote_supported(q, corpus, words):
            return "quote"
    if cc.unsupported_dates(t, corpus, words, keep=_this_years()):
        return "date"
    if figures and cc.unsupported(t, cc.allowed_figures(words, corpus)):
        return "figure"
    return ""


@dataclass
class Audit:
    dropped: dict = field(default_factory=dict)  # reason -> count
    names: int = 0  # unsupported names (counted, not dropped)

    @property
    def removed(self) -> int:
        return sum(self.dropped.values())

    def count(self, why: str) -> None:
        self.dropped[why] = self.dropped.get(why, 0) + 1

    def as_dict(self) -> dict:
        return {"removed": self.removed, **{f"removed_{k}": v for k, v in self.dropped.items()},
                "unsupported_names": self.names}  # fmt: skip


def _keep(text: str, corpus: str, words: str, a: Audit, figures: bool) -> bool:
    why = problem(text, corpus, words, figures=figures)
    if why:
        a.count(why)
        return False
    a.names += len(cc.unsupported_names(re.sub(r"\[\^?\d{1,2}\]", " ", text or ""), corpus, words))
    return True


def audit_block(block: dict, corpus: str, words: str, a: Audit, *, figures: bool = False) -> None:
    """A canvas block (deck slide or doc section): points, sentences and items checked one by one. ``figures``
    False when the caller already ran its own figure check (progressive.check_figures)."""
    keep_parts = []
    for p in block.get("parts") or []:
        t = p.get("t")
        if t == "list":
            items = [x for x in p.get("items") or [] if _keep(str(x), corpus, words, a, figures)]
            if not items:
                continue
            p["items"] = items
        elif t in ("text", "callout"):
            sents = re.split(r"(?<=[.!?])\s+", p.get("text") or "")
            kept = [s for s in sents if _keep(s, corpus, words, a, figures)]
            if not kept:
                continue
            p["text"] = " ".join(kept)
        elif t == "quote":
            text = f"« {p.get('text') or ''} » {p.get('by') or ''}"
            if cc.GENERIC_AUTHOR.search(str(p.get("by") or "")):
                a.count("quote_author")
                continue
            if not cc.quote_supported(str(p.get("text") or ""), corpus, words):
                a.count("quote")
                continue
            if not _keep(text, corpus, words, a, figures):
                continue
        elif t in ("kpi", "timeline", "steps", "cards"):
            items = [x for x in p.get("items") or [] if _keep(" ".join(str(v) for v in (x.values() if isinstance(
                x, dict) else [x])), corpus, words, a, figures)]  # fmt: skip
            if not items:
                continue
            p["items"] = items
        elif t == "compare":
            for col in p.get("columns") or []:
                col["items"] = [x for x in col.get("items") or [] if _keep(str(x), corpus, words, a, figures)]
        elif t == "table":
            rows = p.get("rows") or []
            kept = rows[:1] + [r for r in rows[1:] if _keep(" ".join(map(str, r)), corpus, words, a, figures)]
            if len(kept) < 2:
                continue
            p["rows"] = kept
        keep_parts.append(p)
    block["parts"] = keep_parts


def audit_args(tool: str, args: dict, corpus: str, words: str) -> tuple[dict, Audit]:
    """make_slides / make_document arguments (the trained tools): every bullet or sentence checked, a slide left
    empty keeps its title only."""
    a = Audit()
    out = dict(args)
    if tool == "make_slides":
        slides = []
        for s in out.get("slides") or []:
            if not isinstance(s, dict):
                continue
            s = dict(s)
            s["bullets"] = [b for b in s.get("bullets") or [] if _keep(str(b), corpus, words, a, True)]
            slides.append(s)
        out["slides"] = slides
    elif tool == "make_document":
        secs = []
        for s in out.get("sections") or []:
            if not isinstance(s, dict):
                continue
            s = dict(s)
            paras = []
            for para in str(s.get("content") or "").split("\n"):
                sents = re.split(r"(?<=[.!?])\s+", para)
                paras.append(" ".join(x for x in sents if not x.strip() or _keep(x, corpus, words, a, True)))
            s["content"] = "\n".join(paras).strip()
            secs.append(s)
        out["sections"] = secs
    return out, a


def corpus_of(sheet: Sheet) -> str:
    return sheet.corpus + "\n" + "\n".join(t for _, t in sheet.lines)
