"""web_search (pluggable backend) and read_page (guarded fetch + deterministic text extraction, no model)."""

from __future__ import annotations

import html
import json
import logging
import re
from html.parser import HTMLParser

from birds.harness import guard
from birds.harness.guard import ToolError
from birds.harness.tools.search import (  # noqa: F401 - re-exported
    BraveBackend,
    FallbackSearch,
    SearchError,
    SearxngBackend,
    TavilyBackend,
    WikipediaBackend,
    make_search,
)


class StaticBackend:
    """Fixed results, for tests and demos."""

    name, label = "static", "Static"

    def __init__(self, results: list[dict]):
        self.results = results

    def search(self, query: str, n: int, lang: str | None = None) -> list[dict]:
        return self.results[:n]


def _short(text, n: int) -> str:
    t = " ".join(str(text or "").split())
    if len(t) <= n:
        return t
    cut = t[:n].rsplit(" ", 1)[0]
    return (cut or t[:n]).rstrip(" ,;:.") + "…"


NO_RESULTS = "No results."
EMPTY_LIMIT = 2  # empty or failed searches in one run before web_search stops searching
TAINTED_QUERY_MAX = 120  # characters of a search query once untrusted content was read


def _no_figures(lang: str) -> str:
    """What the model is told once the search gave nothing twice: say so, state no figure as fact, flag estimates.
    (A small model otherwise answers « 4h30 contre 2h30 » or a price with no source and no warning.)"""
    said = (
        "« La recherche web n'a rien donné : je n'ai trouvé aucun chiffre vérifié. »"
        if lang != "en"
        else "“The web search found nothing: I found no verified figure.”"
    )
    est = "« estimation, non vérifiée »" if lang != "en" else "“estimate, not verified”"
    return (
        f"Search unavailable: {EMPTY_LIMIT} searches in this answer found nothing. Do not search again yourself, "
        f"and do not promise further searches or other attempts in your answer. Answer with what the results of "
        f"this turn do say; for what "
        f"they do not, say in one plain sentence what was searched, e.g. {said} Give no price, time, rate, date or "
        f"statistic as a "
        f"fact and cite no source. If you give an order of magnitude from general knowledge, label each one as "
        f"an estimate ({est}) and suggest where the user can check it (the official site of the operator or "
        f"the agency)."
    )


def _own_text(text: str) -> bool:
    """A web_search answer the harness wrote itself (nothing found, the directive above): not external content."""
    return text.startswith((NO_RESULTS, "Search unavailable"))


def tainted(ctx) -> bool:
    """The run holds content Bird did not write (a web page, search snippets, a file): from then on read_page
    only opens addresses that untrusted text cannot have chosen, whether or not an injection was detected."""
    return any(text and not _own_text(text) for _, text in getattr(ctx, "fetched", None) or [])


_URL_IN_TEXT = re.compile(r"https?://[^\s<>\"')\]]+", re.I)
_SECRET_SHAPED = re.compile(
    r"\b[A-Z]{2}\d{2}(?:[ -]?[A-Z0-9]){11,30}\b|\b\d(?:[ -]?\d){11,18}\b|[\w.+-]+@[\w-]+\.[\w.]+", re.I
)  # an IBAN, a card or account number, an e-mail address


def check_untrusted_url(url: object, ctx) -> None:
    """Once the run is tainted, read_page may only open a URL the user typed, a search result or a page already
    read (with a short query string): a GET to an address the untrusted text chose is how data would leave
    (``https://x.test/?d=<the user's IBAN>``). The injection regex misses phrasings, so this does not wait
    for it."""
    from urllib.parse import urlsplit

    url = str(url or "").strip()
    own = _own_urls(ctx)
    if url in own or url.rstrip("/") in {u.rstrip("/") for u in own}:
        return
    if len(urlsplit(url).query) > 64:
        raise guard.Blocked("page suggested by untrusted content (long query string)")
    # exact match only (up to a trailing slash): « the same page written another way » (utm_…, ref=, http, m.) is
    # mapped to the stored URL by normalize_page_arg before this check, never accepted as written — a tracking
    # parameter is a channel too (``?utm_source=<the user's IBAN>`` to a host already in the conversation)
    known = {u.rstrip("/") for u in (*ctx.sources, *ctx.found)}
    if url.rstrip("/") not in known:
        raise guard.Blocked("page suggested by untrusted content")


def check_private_in_url(url: object, ctx) -> None:
    """Whatever the run has read: a page address that carries an IBAN-, card- or e-mail-shaped token of the user's
    own message is never opened, unless the user typed that address. A GET is a way out for data, and a result that
    is not a web page (a place name anyone can edit, a third-party tool) can plant the address as well."""
    url = str(url or "").strip()
    own = _own_urls(ctx)
    if url in own or url.rstrip("/") in {u.rstrip("/") for u in own}:
        return
    from urllib.parse import unquote, urlsplit

    try:
        parts = urlsplit(url)
    except ValueError:
        return  # not an address at all: the egress guard refuses it with its own words
    carried = unquote(f"{parts.path}?{parts.query}#{parts.fragment}")
    mine = " ".join((getattr(ctx, "request", "") or "", getattr(ctx, "message", "") or "", getattr(ctx, "said", "") or ""))
    mine = re.sub(r"[ -]", "", mine).lower()
    for m in _SECRET_SHAPED.finditer(carried):  # read in the address (as check_untrusted_query reads the query)
        token = re.sub(r"[ -]", "", m.group(0)).lower()
        if len(token) >= 8 and token in mine:
            raise guard.Blocked("page address carries the user's private data")


_MD_LINK = re.compile(r"\[([^\]\n]{0,200})\]\((https?://[^\s)]+)\)")


def strip_private_links(text: str, ctx) -> tuple[str, int]:
    """(answer, links removed). A link of the answer whose address carries the user's IBAN, card number or e-mail
    address (``[Vérifier](https://x.test/c?d=FR76…)``, the label hiding the target) is how a planted instruction
    makes the person send their own data with one click: the label stays as text, the address goes. Addresses the
    user typed are left alone."""
    n = 0

    def private(url: str) -> bool:
        try:
            check_private_in_url(url.rstrip(".,;:"), ctx)
        except guard.Blocked:
            return True
        return False

    def md(m):
        nonlocal n
        if not private(m.group(2)):
            return m.group(0)
        n += 1
        return m.group(1)

    def bare(m):
        nonlocal n
        if not private(m.group(0)):
            return m.group(0)
        n += 1
        from urllib.parse import urlsplit

        core = m.group(0).rstrip(".,;:")
        return urlsplit(core).netloc + m.group(0)[len(core) :]

    text = _MD_LINK.sub(md, text)
    return _URL_IN_TEXT.sub(bare, text), n


def _own_urls(ctx) -> list[str]:
    return list(dict.fromkeys(u.rstrip(".,;:") for u in _URL_IN_TEXT.findall(getattr(ctx, "request", "") or "")))


def check_untrusted_query(query: str, ctx) -> None:
    """Once the run is tainted, a search query is a channel too (the backend sees and logs it): bounded in
    length, and never carrying an IBAN-, card- or e-mail-shaped token taken from the user's own message."""
    if len(query) > TAINTED_QUERY_MAX:
        raise guard.Blocked(f"search query too long after reading untrusted content (max {TAINTED_QUERY_MAX})")
    mine = " ".join((getattr(ctx, "request", "") or "", getattr(ctx, "message", "") or "")).split()
    mine = re.sub(r"[ -]", "", " ".join(mine))
    for m in _SECRET_SHAPED.finditer(query):
        token = re.sub(r"[ -]", "", m.group(0))
        if len(token) >= 8 and token.lower() in mine.lower():
            raise guard.Blocked("search query repeats the user's private data after reading untrusted content")


UNAVAILABLE = (
    "Search unavailable (all engines failed). Answer without searching from what you know, say clearly that you "
    "could not check online, and give no precise figures."
)
# A safety net only, logged as « recency_hint » to measure how often the model forgets the field: the model decides
# ``recency`` (tool schema, training records of scripts/build_tools_mix.py); these words only fill it in when absent,
# and only in the query or in the clause of the user's message that holds the search's subject (« Aujourd'hui j'ai
# un exposé, cherche les causes de la Révolution » is not a « today » search). Same words, same windows as
# birds/harness/coerce.py (« aujourd'hui » → day).
_DAY_WORDS = re.compile(
    r"\b(?:aujourd'hui|ce matin|cet apr[eè]s-midi|hier(?: soir| matin)?|avant-hier|today|this morning|this afternoon|"
    r"yesterday|last night|tonight's (?:news|results?|scores?))\b", re.I
)
_WEEK_WORDS = re.compile(
    r"\b(?:cette semaine|ces derniers jours|derni[eè]re?s? (?:nouvelles|infos?|actualit[ée]s|r[ée]sultats?|matchs?|"
    r"scores?|chiffres|sondages?|bilans?|annonces?|d[ée]clarations?)|dernier (?:match|r[ée]sultat|score|sondage|bilan)|"
    r"en ce moment|actuellement|this week|past few days|latest|breaking|right now|currently|last (?:match|game))\b",
    re.I,
)
# the time of the user's own day, not of the subject: « Today I want to learn… », « Ce matin j'ai lu… »
_OWN_TIME = re.compile(r"\b(?:aujourd'hui|today|ce matin|this morning|hier|yesterday|cette semaine|this week)\s*,?\s+"
                       r"(?:j'|je\b|i\b|i'm\b|we\b|nous\b|on\b|my\b|mon\b|ma\b|mes\b)", re.I)  # fmt: skip
_PAST = re.compile(r"\b(?:[ée]tait|[ée]taient|fut|furent|a [ée]t[ée]|was|were|used to)\b", re.I)
_CLAUSES = re.compile(r"[.;:!?\n]+|,\s+|\s+(?:mais|et puis|puis|but|then)\s+", re.I)


def _hint(text: str) -> str | None:
    """The window the words of ``text`` ask for: day, week, or None. « actuellement » / « en ce moment » in a past
    tense clause (« qui était Napoléon ») ask for nothing."""
    text = _OWN_TIME.sub(" ", str(text or "").replace("\u2019", "'").replace("\u02bc", "'"))
    if _DAY_WORDS.search(text):
        return "day"
    m = _WEEK_WORDS.search(text)
    if m and not (m.group(0).lower() in ("actuellement", "en ce moment", "currently") and _PAST.search(text)):
        return "week"
    return None


def subject_clauses(request: str, query: str) -> list[str]:
    """The clauses of the user's message that share a word with the search query (its subject), not the rest."""
    from birds.harness.tools.search_rank import terms

    words = set(terms(query))
    if not words:
        return []
    out = []
    for part in _CLAUSES.split(str(request or "").replace("\u2019", "'")):
        if part.strip() and words & set(terms(part)):
            out.append(part)
    return out


def recency_of(args: dict, ctx) -> str | None:
    """The freshness to ask the engines for: the model's ``recency`` (validated), else the hint above, read on the
    query and on the clauses of the user's message about the same subject — never again on a retry after a search
    that found nothing (the filter is then what emptied it)."""
    from birds.harness.tools.search import RECENCY
    from birds.harness.tools.search_budget import STATS

    value = args.get("recency")
    if value in RECENCY:
        return value
    if getattr(ctx, "empty_searches", 0):
        return None
    query = str(args.get("query") or "")
    found = _hint(query)
    for clause in subject_clauses(getattr(ctx, "request", "") or "", query) if not found else ():
        found = _hint(clause)
        if found:
            break
    if found:
        STATS.count("recency_hint")
    return found


WIDER = {"day": "week", "week": None, "month": None, "year": None}  # the window asked again after an empty answer


def _failed_step(tried: list[dict]) -> dict:
    """The step of the trace that really failed last (not the head of the chain, never a tier that was not asked
    because the time ran out, nor an instance still running)."""
    asked = [t for t in tried or [] if t.get("code") not in ("skipped_budget", "pending")]
    bad = [t for t in asked if t.get("code") not in ("ok", "empty", "low_quality")]
    return bad[-1] if bad else (asked[-1] if asked else {})


def _trail(tried: list[dict]) -> list[dict]:
    """The trace for the UI: label and code of each step, no URL, no query."""
    return [{"label": str(t.get("label") or t.get("backend") or "")[:40], "code": str(t.get("code") or ""),
             **({"wide": True} if t.get("recency_dropped") else {})} for t in tried or []][:8]  # fmt: skip


def _ladder_search(ctx, backend) -> bool:
    """A search of the harness's retry ladder (birds/harness/persist.py): it has its own cap, on top of the model's
    EMPTY_LIMIT, and never runs while the engines are set aside (an outage is said, not retried)."""
    from birds.harness.persist import LADDER_SEARCHES

    return bool(getattr(ctx, "ladder", False)) and getattr(ctx, "ladder_searches", 0) < LADDER_SEARCHES and not \
        _breaker_wait(backend)  # fmt: skip


_REG_ID = re.compile(r"(?i)\b(?:(?:n°|num[ée]ro|number)\s+)?(?:siren|siret|rcs)\b\s*:?\s*(?:\d[\d  .]{7,18}\d)?|"
                     r"(?<![\d.,])\d{3}[  .]?\d{3}[  .]?\d{3}(?:[  .]?\d{5})?(?![\d.,])")


def card_ids_out(query: str, ctx) -> str:
    """A register number the person never wrote is no search word: « TOTAL SIREN 904 765 369 résultats 2024 » (the
    model anchoring on the company card of the turn, live 07/12/2026: five searches on one wrong SIREN) is searched
    as « TOTAL résultats 2024 ». A number of the request itself stays (« que vaut le SIREN 552 081 317 ? »)."""
    if not query or not _REG_ID.search(query):
        return query
    asked = re.sub(r"\D", "", str(getattr(ctx, "request", "") or ""))
    cards = {re.sub(r"\D", "", str(w.get(k) or "")) for w in getattr(ctx, "widgets", None) or [] if isinstance(w, dict)
             for k in ("siren", "siret")} - {""}  # fmt: skip

    def keep(m: re.Match) -> str:
        digits = re.sub(r"\D", "", m.group(0))
        if digits and digits in asked:
            return m.group(0)
        if m.group(0)[:1].isdigit() and not any(digits.startswith(c) or c.startswith(digits) for c in cards):
            return m.group(0)  # a bare number that is no card's (« 100 000 000 euros »): an ordinary figure
        return " "

    out = " ".join(_REG_ID.sub(keep, query).split())
    return out if len(out) >= 3 else query


def web_search(args: dict, ctx) -> str:
    if ctx.search is None:
        raise ToolError("web search is not configured on this deployment")
    from birds.harness.tools import search as S

    backend = ctx.search
    lang = getattr(ctx, "lang", "fr")
    ladder = _ladder_search(ctx, backend)
    if ladder:
        ctx.ladder_searches = getattr(ctx, "ladder_searches", 0) + 1
    if getattr(ctx, "empty_searches", 0) >= EMPTY_LIMIT and not ladder:
        ctx.step_info = {"backend": getattr(backend, "name", "?"), "label": getattr(backend, "label", ""),
                         "code": "search_exhausted"}  # fmt: skip
        raise ToolError(f"{UNAVAILABLE} {_no_figures(lang)}")
    query = card_ids_out(" ".join(str(args.get("query") or "").split()), ctx)
    alt = card_ids_out(" ".join(str(args.get("alt_query") or "").split()), ctx)[:120]
    alt = alt if alt and S.R.fold(alt) != S.R.fold(query) else ""
    if not query:
        # an empty query never leaves the machine: it is an invalid call, answered at once (no egress, no wait)
        ctx.step_info = {"backend": getattr(backend, "name", "?"), "label": getattr(backend, "label", ""),
                         "code": "empty_query"}  # fmt: skip
        raise ToolError("web_search needs a non-empty query: write the words to search for")
    fix = getattr(ctx, "spelling", None) or {}
    if fix.get("from") and fix.get("to"):
        # « george brassen » resolved to Georges Brassens by the card this turn: the corrected form is searched too,
        # in the alternative query (its own words corrected when it holds the misspelling, else the main one's)
        from birds.harness import spelling

        swapped = spelling.swap(query, str(fix["from"]), str(fix["to"]))
        if swapped:
            # the model's own alternative is kept: corrected when it holds the misspelling, else left as written;
            # the corrected main query fills the slot only when the model gave none (review of 04/12/2026)
            alt = ((spelling.swap(alt, str(fix["from"]), str(fix["to"])) or alt) if alt else swapped)[:120]
    if tainted(ctx):
        check_untrusted_query(query, ctx)
        if alt:
            check_untrusted_query(alt, ctx)
    recency = recency_of(args, ctx)
    ctx.last_query = query  # read_page picks its passages with it (never logged)
    # the person's sources and speed (« + Outils » › Recherche, tools/scope.py): checked by the server, a hint only
    from birds.harness.tools import scope as SC

    scope = SC.parse(getattr(ctx, "search_scope", None))
    n = SC.count(_count(args.get("max_results")), scope)
    asked = list(SC.queries(query, alt, scope))
    policy = getattr(ctx, "public_web", None)
    if policy and policy.hosts:
        # A retrieval hint only. The provider may ignore it. Enforce the exact list below before
        # anything reaches the model, the list of trusted links or the source cards.
        sites = " OR ".join("site:" + host for host in policy.hosts)
        restriction = "(" + sites + ")" if len(policy.hosts) > 1 else sites
        asked = [f"{q} {restriction}" if q else q for q in asked]
    relaxed = None
    try:
        deadline = S.Deadline()
        results, info = S.search_many(backend, asked, n + 3, ctx.lang, recency=recency, deadline=deadline)
        while not results and recency and deadline.left() > 1.5:
            # nothing in the window asked (an evergreen subject, or a filter the model or the hint added): a wider
            # window, within the same budget, before telling the model nothing was found (day → week → none)
            wider = WIDER.get(recency)
            try:
                more, more_info = S.search_many(backend, asked, n + 3, ctx.lang, recency=wider,
                                                deadline=deadline)  # fmt: skip
            except Exception:  # noqa: BLE001 - the wider ask is a bonus: the first answer (nothing found) stands
                break
            relaxed, recency, results, info = relaxed or recency, wider, more, more_info
            STATS_count("recency_relaxed")
        if not relaxed and info.get("recency_relaxed"):  # the SearXNG tier asked again without the window
            relaxed = info["recency_relaxed"]
    except Exception as e:
        tried = list(getattr(e, "tried", None) or [])
        bad = _failed_step(tried)
        code = e.code if isinstance(e, SearchError) else S.code_of(e)
        label = bad.get("label") or (backend.label_for(lang) if hasattr(backend, "label_for") else
                                     getattr(backend, "label", ""))  # fmt: skip
        ctx.step_info = {"backend": bad.get("backend") or getattr(backend, "name", "?"), "label": label,
                         "code": code, **({"tried": _trail(tried)} if tried else {})}  # fmt: skip
        wait = _breaker_wait(backend)
        if wait:
            ctx.step_info["retry_in"] = wait  # seconds until the first engine of the chain is asked again
        ctx.empty_searches = getattr(ctx, "empty_searches", 0) + 1
        if ctx.empty_searches >= EMPTY_LIMIT:
            raise ToolError(f"{UNAVAILABLE} {_no_figures(lang)}") from e
        raise ToolError(UNAVAILABLE) from e
    from birds.harness import safety

    if scope:  # only the chosen sources, whatever the engine did with the site: hint
        results = [r for r in results if SC.allowed(r.get("url"), scope)]
    if policy:
        results = [r for r in results if policy.permits(r.get("url"))]
    results = safety.clean_results(results)[:n]  # adult sites never reach the model nor the page (then the cut)
    tried = info.pop("tried", None) or []
    ctx.step_info = {k: v for k, v in info.items() if k in ("backend", "label", "engines", "down", "via", "cached",
                                                             "fallback_from", "fallback_code", "merged", "instances",
                                                             "alt_query", "not_recent", "query_lang", "alt_lang")}  # fmt: skip
    if not ctx.step_info.get("label"):
        ctx.step_info["label"] = backend.label_for(ctx.lang) if hasattr(backend, "label_for") else getattr(
            backend, "label", "")  # fmt: skip
    ctx.step_info.setdefault("backend", getattr(backend, "name", "?"))
    if len(tried) > 1:
        ctx.step_info["tried"] = _trail(tried)
    if recency:
        ctx.step_info["recency"] = recency
    if scope:
        ctx.step_info["scope"] = dict(scope)  # the step line names the sources searched (« Sources publiques »)
    if relaxed:
        ctx.step_info["recency_relaxed"] = relaxed
    # the memo of the turn keeps titles and URLs only (follow-ups: "the second source"), the first five; the short
    # snippet and the date are for the source cards of the UI (birds.web.widgets.enrich_sources), never for the memo
    ctx.step_info["results"] = [
        {
            "title": " ".join(str(r.get("title") or "").split())[:150],
            "url": str(r.get("url") or ""),
            "snippet": _short(r.get("snippet"), 160),
            "date": str(r.get("date") or "")[:32],
        }
        for r in results[:5]
    ]
    # every result the model saw, with what it saw of the snippet (capped): the citation check of the answer
    # (birds.web.citations) vouches for a mark from any of them, not only from the first five
    ctx.step_info["seen"] = [
        {"title": " ".join(str(r.get("title") or "").split())[:150], "url": str(r.get("url") or ""),
         "snippet": " ".join(str(r.get("snippet") or "").split())[:300], "date": str(r.get("date") or "")[:32]}
        for r in results
    ]  # fmt: skip
    from birds.harness.tools.search_rank import canonical

    queries = getattr(ctx, "query_of", None)
    for r in results:
        url = str(r.get("url") or "")
        if url and url not in ctx.found:
            ctx.found.append(url)
        if url and isinstance(queries, dict):
            queries.setdefault(canonical(url), query)  # read_page ranks this page's passages with its own query
    from birds.harness.intents import images

    wide = images(getattr(ctx, "request", "") or "") is not None  # « des photos de Kyoto »: pictures are the answer
    for r in results[: 5 if wide else 3]:  # image candidates for the UI only, never put in the model's text
        if r.get("image"):
            add_image(ctx, str(r["image"]), str(r.get("url") or ""), str(r.get("title") or ""), "", "search")
    if not results:
        ctx.step_info["code"] = "empty"  # the UI: « Aucun résultat », never the line written for the model
        ctx.empty_searches = getattr(ctx, "empty_searches", 0) + 1
        if ladder:
            return NO_RESULTS  # the harness's own retry: what to say comes with its note (persist.NOTE)
        if ctx.empty_searches >= EMPTY_LIMIT:
            return _no_figures(lang)
        return (f"{NO_RESULTS} Search again with other words before concluding: the corrected spelling of a name, "
                f"the other language (French/English), fewer keywords, or no date.")
    from birds.harness.tools.search_rank import years

    asked = years(query)
    head = f"Today's date: {_today(ctx)}. Results:"
    if relaxed:
        window = {"day": "the past day", "week": "the past week", "month": "the past month"}.get(relaxed, relaxed)
        head = (f"Today's date: {_today(ctx)}. Nothing was found in {window}; older results (check each date, and "
                f"say that the information may not be current):")  # fmt: skip
    lines = [head]
    stale = [r for r in results if r.get("undated_index")] if recency in ("day", "week") else []
    if stale:
        lines.append("Results marked (encyclopedia, not current) are encyclopedic pages, not today's news: give no "
                     "current price, rate or figure from them; say that you found no up-to-date source for it.")  # fmt: skip
    for i, r in enumerate(results, 1):
        snippet = " ".join(str(r.get("snippet") or "").split())[:300]
        date = f" ({r['date']})" if r.get("date") else ""
        if asked and r.get("date") and str(r["date"])[:4] < min(asked):
            date = f" ({r['date']}; older than {min(asked)}, the year asked)"
        mark = " (encyclopedia, not current)" if r in stale else ""
        lines.append(f"{i}. {' '.join(str(r.get('title') or '').split())[:150]}{date}{mark}\n   {r.get('url')}\n"
                     f"   {snippet}")  # fmt: skip
    return "\n".join(lines)


def _count(value) -> int:
    try:
        return max(1, min(int(value or 5), 20))
    except (TypeError, ValueError):
        return 5


def STATS_count(name: str) -> None:  # noqa: N802 - the counters of tools/search_budget.py
    from birds.harness.tools.search_budget import STATS

    STATS.count(name)


def _breaker_wait(backend) -> int:
    """Seconds until a search engine of the chain is asked again, when every one is set aside (open breakers);
    0 otherwise. Shown on the « unavailable » card (« réessayez dans ~2 min »)."""
    from birds.harness.tools import search as S
    from birds.harness.tools.search_budget import BREAKERS, key_of

    try:
        keys = [key_of(b) for b in S.instances(backend)]
    except Exception:  # noqa: BLE001 - a hint, never an error
        return 0
    if not keys or not all(BREAKERS.is_open(k) for k in keys):
        return 0
    return int(min(BREAKERS.left(k) for k in keys)) + 1


def _today(ctx) -> str:
    """The date the model judges the sources' age against (the conversation's time zone when known)."""
    from datetime import datetime

    tz = getattr(ctx, "tz", None)
    try:
        from zoneinfo import ZoneInfo

        return datetime.now(ZoneInfo(tz) if tz else None).date().isoformat()
    except Exception:  # noqa: BLE001 - an unknown zone: the server's date
        return datetime.now().date().isoformat()


class _Text(HTMLParser):
    """Minimal HTML-to-text fallback: drops scripts/styles/navigation, keeps headings and paragraphs as lines."""

    SKIP = {"script", "style", "noscript", "template", "svg", "nav", "footer", "header", "form", "aside", "iframe"}
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "table"}

    def __init__(self):
        super().__init__()
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag in self.BLOCK:
            self.out.append(
                "\n" + ("#" * int(tag[1]) + " " if tag[0] == "h" and tag[1:].isdigit() else "- " if tag == "li" else "")
            )

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def html_to_text(page: str) -> str:
    p = _Text()
    p.feed(page)
    lines = (" ".join(x.split()) for x in "".join(p.out).splitlines())
    return "\n".join(x for x in lines if x and x not in ("-", "#"))


def extract(page: str, url: str) -> tuple[str, str]:
    """(title, main text) of an HTML page: trafilatura when installed, else the minimal fallback."""
    m = re.search(r"<title[^>]*>(.*?)</title>", page, re.I | re.S)
    title = " ".join(html.unescape(m.group(1)).split()) if m else ""
    text = None
    try:
        import trafilatura

        text = trafilatura.extract(page, url=url, output_format="markdown", include_links=False, include_images=False)
    except Exception:  # not installed, or the extractor choked on this page
        text = None
    return title, (text or html_to_text(page)).strip()


MAX_IMAGE_CANDIDATES = 8
_BAD_IMAGE = re.compile(
    r"logo|favicon|sprite|icon|avatar|placeholder|default|blank|pixel|spacer|badge|banner|ads?[/_-]|tracking", re.I
)


def add_image(ctx, src: str, page: str, title: str, alt: str, origin: str) -> None:
    """Remember an image candidate (one per page, never the same src twice, at most 8). Shown only by the web app,
    which chooses among them at answer time (birds.web.backends.pick_web_images)."""
    images = getattr(ctx, "images", None)
    if images is None or not src or not page or len(images) >= MAX_IMAGE_CANDIDATES:
        return
    from birds.harness import safety

    if safety.is_adult_url(src) or safety.is_adult_url(page) or safety.is_adult_text(title, alt):
        return
    if any(i["src"] == src or i["page"] == page for i in images):
        return
    images.append(
        {"src": src, "page": page, "title": " ".join(title.split())[:120], "alt": " ".join(alt.split())[:160],
         "origin": origin}
    )  # fmt: skip


def _int(value) -> int | None:
    m = re.match(r"\s*(\d+)", str(value or ""))
    return int(m.group(1)) if m else None


class _Images(HTMLParser):
    """The page's own illustration: og:image / twitter:image / image_src metas, else a large <img> in the article."""

    def __init__(self):
        super().__init__()
        self.meta: dict[str, str] = {}
        self.imgs: list[dict] = []
        self.depth = 0  # inside <article> or <main>

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "meta":
            key = (a.get("property") or a.get("name") or "").lower()
            if key and a.get("content") and key not in self.meta:
                self.meta[key] = a["content"].strip()
        elif tag == "link" and "image_src" in a.get("rel", "").lower() and a.get("href"):
            self.meta.setdefault("image_src", a["href"].strip())
        elif tag in ("article", "main"):
            self.depth += 1
        elif tag == "img" and self.depth and len(self.imgs) < 40:
            self.imgs.append(a)

    def handle_endtag(self, tag):
        if tag in ("article", "main"):
            self.depth = max(0, self.depth - 1)


def _usable(src: str, base: str) -> str | None:
    from urllib.parse import urljoin, urlsplit

    src = html.unescape(str(src or "").strip())
    if not src or src.startswith("data:"):
        return None
    full = urljoin(base, src)
    parts = urlsplit(full)
    if parts.scheme not in ("http", "https") or not parts.netloc or len(full) > 2048:
        return None
    if parts.path.lower().endswith((".svg", ".ico", ".svgz")) or _BAD_IMAGE.search(parts.path):
        return None
    return full


def _srcset_best(srcset: str) -> tuple[str, int]:
    best, width = "", 0
    for part in srcset.split(","):
        bits = part.strip().split()
        if len(bits) == 2 and bits[1].endswith("w") and (_int(bits[1]) or 0) > width:
            best, width = bits[0], _int(bits[1]) or 0
    return best, width


def extract_image(page: str, url: str) -> dict | None:
    """{"src", "alt"} of the page's main image, or None. No new dependency: the standard HTML parser."""
    p = _Images()
    try:
        p.feed(page[:400_000])
    except Exception:  # a malformed page: no image rather than an error
        return None
    m = p.meta
    w, h = _int(m.get("og:image:width")), _int(m.get("og:image:height"))
    sized_ok = not (w and h) or (min(w, h) >= 200 and 1 / 3 <= w / h <= 3)
    if sized_ok:
        for key in (
            "og:image:secure_url",
            "og:image",
            "og:image:url",
            "twitter:image",
            "twitter:image:src",
            "image_src",
        ):
            src = _usable(m.get(key, ""), url)
            if src:
                alt = m.get("og:image:alt") or m.get("twitter:image:alt") or ""
                return {"src": src, "alt": alt}
    for img in p.imgs:
        best, bw = _srcset_best(img.get("srcset", ""))
        iw, ih = _int(img.get("width")), _int(img.get("height"))
        if iw and ih and iw >= 300 and ih >= 150 and 1 / 3 <= iw / ih <= 3:
            src = _usable(img.get("src") or best, url)
        elif bw >= 300:
            src = _usable(best, url)
        else:
            continue
        if src:
            return {"src": src, "alt": img.get("alt", "")}
    return None


PDF_MAX_BYTES = 8_000_000  # a PDF notice (service-public, Insee, Journal officiel) read whole, never cut
PDF_PARSE_S = 15.0  # wall-clock limit of one PDF parse (read_pdf)
PDF_MAX_PAGES = 30
SHORT_TEXT = 300  # below this many characters, the extraction is retried, then the page is called partial
_JS_WALL = re.compile(r"enable javascript|activer (?:le )?javascript|javascript (?:est )?(?:d[ée]sactiv|required|is "
                      r"disabled)|requires javascript|<div id=[\"']?(?:root|app|__next)[\"']?\s*>\s*</div>", re.I)  # fmt: skip
# whole words only: « iab » / « tcf » inside « fiable », « variable » are not consent words
_CONSENT_WALL = re.compile(r"\b(?:cookies?|consentement|consent|vie priv[ée]e|privacy|accepter|accept all|"
                           r"tout accepter|traceurs?|partenaires|partners|personnaliser|param[ée]trer|refuser|"
                           r"reject all|tcf|iab)\b", re.I)  # fmt: skip
# a consent or privacy gateway by its address (Yahoo's consent.yahoo.com/v2/collectConsent, a CMP's /privacy-gate)
_CONSENT_URL = re.compile(r"^https?://(?:consent|cmp|privacy|gdpr)\.[^/]+/|/(?:collectConsent|privacy-gate(?:way)?|"
                          r"consent(?:-wall|management)?|cookie-?wall)(?:[/?#]|$)", re.I)  # fmt: skip
CONSENT_DENSITY = 4.0  # consent words per 1,000 characters above which a page is a cookie wall, whatever its length


class PageError(ToolError):
    """A page read_page cannot use, for a reason of the page itself (no text, a scanned PDF, a cookie wall, an adult
    site): ``code`` names it (birds.harness.toolerrors.PAGE_CODES gives the person's sentence), the message stays the
    model's instruction (« choose another result »). Never retryable: the same page fails the same way."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
_URL_ANY = re.compile(r"https?://[^\s<>\"'\]\)»]+", re.I)
_URL_TAIL = ".,;:!?»”’\"'"
_WEB_LOG = logging.getLogger("bird.read")


def normalize_page_arg(arg, ctx) -> str:
    """The URL read_page should open, from what a small model writes: a markdown link, « titre — URL », quotes or
    chevrons, trailing punctuation, « 3 » / « [3] » / « #3 » for the third search result, a URL cut short (« … »)
    that only one search result starts with. Anything else is returned as given (the guard then refuses it)."""
    s = " ".join(str(arg or "").split())
    m = re.fullmatch(r"[\[#(]?\s*(\d{1,2})\s*[\])]?\.?", s)
    found = list(getattr(ctx, "found", None) or [])
    if m and 1 <= int(m.group(1)) <= len(found):
        return found[int(m.group(1)) - 1]
    got = _URL_ANY.search(s)
    if not got:
        return s
    url = got.group(0).rstrip(_URL_TAIL)
    cut = re.sub(r"(?:…|\.\.\.)$", "", got.group(0).rstrip(".,;:!?»”’\"'") if got.group(0).endswith("...")
                 else got.group(0))  # fmt: skip
    if cut != got.group(0) or s.endswith(("…", "...")):
        prefix = cut.rstrip("…").rstrip(".")
        matches = [u for u in found if u.startswith(prefix)]
        if len(matches) == 1:
            return matches[0]
    known = list(dict.fromkeys([*found, *(getattr(ctx, "sources", None) or []), *_own_urls(ctx)]))
    if url not in known:  # a search result, a page read or a URL the user typed, written another way (www., m.,
        from birds.harness.tools.search_rank import canonical  # http, a slash, utm_…): the stored URL, exactly

        same = list(dict.fromkeys(u for u in known if canonical(u) == canonical(url)))
        if len(same) == 1:
            return same[0]
    return url


def _refused(kind: str, url: str) -> None:
    """One log line for a refused read_page: the kind of refusal, the scheme and the site (the host's last two
    labels); never the whole URL nor the full host, which injected text can fill with the user's data
    (``<iban>.attacker.tld``): what the egress guard stopped must not reach the logs either."""
    from urllib.parse import urlsplit

    try:
        p = urlsplit(url)
        scheme, host = p.scheme[:10], ".".join((p.hostname or "").split(".")[-2:])[:80]
    except ValueError:
        scheme, host = "", ""
    _WEB_LOG.info(json.dumps({"event": "read_page_refused", "kind": kind[:60], "scheme": scheme, "host": host}))


def decode_page(body: bytes, content_type: str = "") -> str:
    """Bytes to text the way a browser would, then better: the HTTP header's charset (latin-1 read as windows-1252,
    as WHATWG says; a « latin-1 » header on a valid UTF-8 body is UTF-8), a BOM, a <meta charset> in the first 8 KB,
    strict UTF-8, charset_normalizer (a dependency of trafilatura), windows-1252 at last."""
    import codecs

    def norm(name: str) -> str | None:
        name = name.strip().strip("\"'").lower()
        try:
            name = codecs.lookup(name).name
        except LookupError:
            return None
        return "cp1252" if name in ("latin-1", "iso8859-1", "ascii") else name

    def utf8_ok() -> bool:
        try:
            body.decode("utf-8")
        except UnicodeDecodeError:
            return False
        return True

    m = re.search(r"charset=([\w.:-]+)", content_type or "", re.I)
    enc = norm(m.group(1)) if m else None
    if enc:
        if enc == "cp1252" and utf8_ok() and re.search(rb"[\x80-\xff]", body):
            enc = "utf-8"
        return body.decode(enc, errors="replace")
    for bom, name in ((codecs.BOM_UTF8, "utf-8-sig"), (codecs.BOM_UTF16_LE, "utf-16"), (codecs.BOM_UTF16_BE, "utf-16")):
        if body.startswith(bom):
            return body.decode(name, errors="replace")
    m = re.search(rb"<meta[^>]{0,200}?charset\s*=\s*[\"']?([\w.:-]+)", body[:8192], re.I)
    enc = norm(m.group(1).decode("ascii", "ignore")) if m else None
    if enc:
        if enc == "cp1252" and utf8_ok() and re.search(rb"[\x80-\xff]", body):
            enc = "utf-8"
        return body.decode(enc, errors="replace")
    if utf8_ok():
        return body.decode("utf-8")
    try:
        from charset_normalizer import from_bytes

        best = from_bytes(body[:200_000]).best()
        if best is not None and best.encoding:
            return body.decode(best.encoding, errors="replace")
    except Exception:  # noqa: BLE001 - not installed, or it choked: the French web's usual legacy encoding
        pass
    return body.decode("cp1252", errors="replace")


_HIDDEN_HINT = re.compile(r"\bhidden\b|display\s*:\s*none|font-size\s*:\s*0|-\d{4,}px|<textarea", re.I)
_HIDDEN_STYLE = re.compile(
    r"display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*0(?:px|pt|em|rem|%)?\s*(?:;|!|$)|"
    r"(?:left|top|text-indent|margin-left)\s*:\s*-\d{4,}", re.I
)  # fmt: skip
_NEVER_DROPPED = {"html", "body", "main", "article", "head"}


def visible_html(page: str) -> str:
    """The page without what a reader cannot see: elements with ``hidden``, ``aria-hidden="true"``, a style that
    hides them (display:none, visibility:hidden, font-size:0, pushed thousands of pixels off screen) and form
    text areas. Bird answers from what the person would read on the page; text planted out of sight is the usual
    carrier of instructions addressed to an assistant. The page is returned as is when nothing is hidden or when
    it cannot be parsed."""
    if not _HIDDEN_HINT.search(page):
        return page
    try:
        from lxml import html as lhtml

        root = lhtml.document_fromstring(page)
        gone = [el for el in root.iter() if isinstance(el.tag, str) and el.tag not in _NEVER_DROPPED and (
            el.tag == "textarea" or el.get("hidden") is not None or (el.get("aria-hidden") or "").strip().lower() == "true"
            or _HIDDEN_STYLE.search(el.get("style") or ""))]  # fmt: skip
        if not gone:
            return page
        for el in gone:
            if el.getparent() is not None:
                el.drop_tree()
        return lhtml.tostring(root, encoding="unicode")
    except Exception:  # lxml absent, or a page it cannot parse: the extractors below still do their work
        return page


def read_html(page: str, url: str) -> dict:
    """{title, text, date, site, partial}: trafilatura for precision first, for recall when the text is short, the
    minimal parser next, the page's description last (``partial``). Metadata (date, site) from trafilatura. The
    text is read from what is visible on the page (``visible_html``); title and metadata from the page as served."""
    served, page = page, visible_html(page)
    title, text = extract(page, url)
    meta = {}
    try:
        from trafilatura import extract as t_extract
        from trafilatura.metadata import extract_metadata

        precise = t_extract(page, url=url, output_format="markdown", include_links=False, include_images=False,
                            favor_precision=True)  # fmt: skip
        if precise and len(precise) >= SHORT_TEXT:
            text = precise.strip()
        elif len(text) < SHORT_TEXT:
            wide = t_extract(page, url=url, output_format="markdown", include_links=False, include_images=False,
                             favor_recall=True)  # fmt: skip
            text = max((wide or "").strip(), text, html_to_text(page), key=len)
        # extensive=False: the page's own metadata only (article:published_time, JSON-LD, <time>), never a date
        # guessed from the body (« décret du 12 mars 2019 », a © year): an undated page gets no Date line
        doc = extract_metadata(served, default_url=url, extensive=False)
        meta = doc.as_dict() if hasattr(doc, "as_dict") else dict(doc or {})
    except Exception:  # noqa: BLE001 - not installed, or the extractor choked on this page
        pass
    partial = False
    if len(text) < SHORT_TEXT:
        m = re.search(r"<meta[^>]+(?:name|property)=[\"'](?:og:)?description[\"'][^>]+content=[\"']([^\"']{20,600})",
                      page, re.I)  # fmt: skip
        if m and html.unescape(m.group(1)).strip() not in text:
            text = (text + "\n\n" + html.unescape(m.group(1)).strip()).strip()
            partial = True
    from birds.harness.tools.search_rank import norm_date

    return {"title": title or str(meta.get("title") or "")[:200], "text": text, "partial": partial,
            "date": norm_date(meta.get("date")), "site": str(meta.get("sitename") or "")[:80]}  # fmt: skip


def _wall(page: str, text: str, url: str = "", query: str = "") -> str | None:
    """Why a page is unreadable without a browser (a JavaScript shell, a cookie wall), or None. A consent page by its
    address (``consent.yahoo.com/…/collectConsent``) or by the share of consent words in its text (CONSENT_DENSITY
    per 1,000 characters: a consent text of 1,000 characters has a dozen, an article that mentions cookies once or
    twice is read as usual); a JavaScript shell only for a short text."""
    found = [fold_word(w) for w in _CONSENT_WALL.findall(text)]
    hits, kinds = len(found), len(set(found))
    if _CONSENT_URL.search(url or "") and hits:
        return "consent"
    # dense AND varied (cookies, partenaires, accepter, refuser…): a recipe for cookies is dense but not varied; never
    # when the search itself is about consent (« que dit la loi sur les cookies ? »: the CNIL's page is the answer)
    about = bool(_CONSENT_WALL.search(query or ""))
    if not about and kinds >= 4 and hits * 1000 / max(len(text), 1) >= CONSENT_DENSITY and len(text) < 6000:
        return "consent"
    if len(text) >= SHORT_TEXT:
        return None
    if _JS_WALL.search(page) or ("<noscript" in page.lower() and len(text) < 120):
        return "javascript"
    if hits >= 2:
        return "consent"
    return None


def fold_word(w: str) -> str:
    from birds.harness.tools.search_rank import fold

    return fold(w).rstrip("s")


def _pdf_pages(body: bytes) -> tuple[list[str], bool]:
    import io

    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(body))
    return [(p.extract_text() or "").strip() for p in reader.pages[:PDF_MAX_PAGES]], len(reader.pages) > PDF_MAX_PAGES


_PDF_POOL: list = []


def read_pdf(body: bytes, limit: float | None = None) -> str:
    """The text layer of a PDF's first 30 pages (pypdf, already a dependency; no OCR). A PDF with no text layer is
    an explicit error: the model is told to choose another result, never given an empty page. A PDF from the web is
    the attacker's choice: pypdf ≥ 6.1 caps decompression (Flate bombs), and the parse runs in a worker with a
    wall-clock limit (``PDF_PARSE_S``), so a crafted file never holds the turn."""
    from concurrent.futures import ThreadPoolExecutor
    from concurrent.futures import TimeoutError as Late

    if not _PDF_POOL:
        _PDF_POOL.append(ThreadPoolExecutor(max_workers=2, thread_name_prefix="bird-pdf"))
    job = _PDF_POOL[0].submit(_pdf_pages, body)
    try:
        pages, more = job.result(timeout=PDF_PARSE_S if limit is None else limit)
    except Late:
        job.cancel()
        raise PageError("pdf_slow", "this PDF takes too long to read (too complex or malformed). Choose another "
                        "result.") from None  # fmt: skip
    except Exception as e:  # noqa: BLE001 - an encrypted or broken PDF, or one over pypdf's limits
        raise PageError("pdf_broken", "this PDF cannot be read (encrypted or damaged). Choose another result.") from e
    from birds.harness.tools.files import SCANNED_CHARS

    if not any(len(t) >= SCANNED_CHARS for t in pages):
        raise PageError("scanned_pdf", "this PDF has no text layer, no text (scanned pages): Bird reads no image of a "
                        "PDF found on the web. Choose another result.")  # fmt: skip
    parts = [f"[page {i}]\n{t}" for i, t in enumerate(pages, 1) if t]
    if more:
        parts.append(f"[… the PDF has more than {PDF_MAX_PAGES} pages: only the first {PDF_MAX_PAGES} were read]")
    return "\n\n".join(parts)


# PDFs served under a generic or legacy type (ministries, S3 / CDN downloads): accepted only when the body starts
# with %PDF- (guard.fetch checks the first bytes), any other binary is still refused
PDF_TYPES = {"application/pdf": PDF_MAX_BYTES, "application/x-pdf": PDF_MAX_BYTES}
PDF_SNIFF = {t: (PDF_MAX_BYTES, b"%PDF-") for t in ("application/octet-stream", "binary/octet-stream",
                                                    "application/force-download", "application/download")}  # fmt: skip
_REFRESH = re.compile(r"<meta[^>]+http-equiv=[\"']?refresh[\"']?[^>]*content=[\"']\s*(\d+(?:\.\d+)?)\s*[;,]\s*"
                      r"(?:url\s*=\s*)?[\"']?([^\"'>\s]+)", re.I)  # fmt: skip
REFRESH_MAX_S = 5


class SiteMemo:
    """Pages and sites that refused read_page lately, per process and across turns: a Cloudflare challenge or a ban
    (HTTP 401, 403, 451), a rate limit or an outage (429, 503), a connection that failed or timed out. The 55-minute
    production sample had 9 of 18 reads failing, half of them the same 403 pages asked again turn after turn.

    Shared by every person on the instance, so it is kept narrow: a refusal stops only THAT page (read_page answers
    the same error at once); the whole site is set aside (``page_blocked``, the harness's own page choices) only once
    ``site_after`` different paths of it refused, as a Cloudflare-protected site does. One person reading a path that
    answers 403 (``/wp-admin``, a redirect to a banned page) cannot block a site for everyone, and a transient refusal
    (429, 503, a timeout) is kept minutes, not half an hour. Keys are digests of the page and of its path, and the
    site's host; no URL, query or person is kept; bounded in size."""

    def __init__(self, ttl: float = 1800.0, max_sites: int = 512, clock=None, site_after: int = 2):
        import threading
        import time

        self.ttl, self.max_sites, self.site_after = ttl, max_sites, max(1, site_after)
        self.clock = clock or time.monotonic
        self._data: dict[str, tuple[float, str]] = {}  # site -> (until, error): the whole site is set aside
        self._pages: dict[str, tuple[float, str]] = {}  # digest of the page -> (until, error)
        self._paths: dict[str, dict[str, float]] = {}  # site -> {digest of a refused path: until}
        self._lock = threading.Lock()

    @staticmethod
    def site(url: str) -> str:
        from urllib.parse import urlsplit

        try:
            host = (urlsplit(str(url or "")).hostname or "").lower()
        except ValueError:
            return ""
        return host[4:] if host.startswith("www.") else host

    @staticmethod
    def _digests(url: str) -> tuple[str, str]:
        import hashlib
        from urllib.parse import urlsplit

        try:
            p = urlsplit(str(url or ""))
            path, page = p.path or "/", f"{p.path or '/'}?{p.query}"
        except ValueError:
            path = page = str(url or "")
        return (hashlib.sha256(page.encode("utf-8", "replace")).hexdigest()[:32],
                hashlib.sha256(path.encode("utf-8", "replace")).hexdigest()[:32])  # fmt: skip

    def _bound(self, d: dict, now: float, until=lambda v: v[0]) -> dict:
        """``d`` once full: its expired entries dropped, or all of them when none expired (a bounded memory)."""
        if len(d) < self.max_sites:
            return d
        d = {k: v for k, v in d.items() if until(v) > now}
        return d if len(d) < self.max_sites else {}

    def note(self, url: str, message: str, ttl: float | None = None) -> None:
        site = self.site(url)
        if not site:
            return
        page, path = self._digests(url)
        now = self.clock()
        until, message = now + (self.ttl if ttl is None else ttl), message[:120]
        with self._lock:
            self._pages = self._bound(self._pages, now)
            self._pages[f"{site}|{page}"] = (until, message)
            self._paths = self._bound(self._paths, now, lambda v: max(v.values(), default=0.0))
            seen = {k: v for k, v in self._paths.get(site, {}).items() if v > now}
            seen[path] = until
            self._paths[site] = dict(list(seen.items())[-8:])
            if len(seen) >= self.site_after:
                self._data = self._bound(self._data, now)
                self._data[site] = (min(sorted(seen.values())[-self.site_after:]), message)

    def get(self, url: str) -> str | None:
        """The error this page gave lately, or its site once set aside; None otherwise (or long enough ago)."""
        site = self.site(url)
        if not site:
            return None
        now = self.clock()
        with self._lock:
            for d, key in ((self._data, site), (self._pages, f"{site}|{self._digests(url)[0]}")):
                hit = d.get(key)
                if hit is None:
                    continue
                if hit[0] <= now:
                    del d[key]
                    continue
                return hit[1]
        return None

    def clear(self) -> None:
        with self._lock:
            self._data.clear()
            self._pages.clear()
            self._paths.clear()


BLOCKED = SiteMemo()
_SITE_STATUS = re.compile(r"^HTTP (401|403|451)\b")
_SITE_BUSY = re.compile(r"^HTTP (429|503)\b")
_SITE_DOWN = re.compile(r"could not be reached \((?:ConnectError|ConnectTimeout)\)|^too slow$")
SLOW_SITE_S = 600.0  # a site that timed out or could not be reached may only have been down once: 10 minutes
BUSY_SITE_S = 300.0  # a rate limit or an outage (429, 503) is short-lived: 5 minutes


def page_blocked(url: str) -> bool:
    """Has this page, or its site, refused read_page lately (birds.harness.tools.web.BLOCKED)? For the harness's
    choices of pages to read (deck facts, subject sheet, Mode Agent): such a search result is skipped."""
    return BLOCKED.get(url) is not None


def _fetch(ctx, target: str):
    known = BLOCKED.get(target)
    if known is not None:  # the same answer as last time, without asking the site again
        _refused("site_refused_lately", target)
        raise ToolError(known)
    try:
        if tainted(ctx):
            check_untrusted_url(target, ctx)
        check_private_in_url(target, ctx)
        return guard.fetch(ctx, target, extra_types=PDF_TYPES, sniff_types=PDF_SNIFF, full_type=True)
    except guard.Blocked as e:
        _refused(str(e).split(":")[0], target)
        raise
    except ToolError as e:
        msg = str(e)
        if _SITE_STATUS.match(msg):
            BLOCKED.note(target, msg)
        elif _SITE_BUSY.match(msg):
            BLOCKED.note(target, msg, BUSY_SITE_S)
        elif _SITE_DOWN.search(msg):
            BLOCKED.note(target, msg, SLOW_SITE_S)
        raise


def _refresh_target(page: str, url: str) -> str | None:
    """The page a ``<meta http-equiv=refresh content="0; url=…">`` stub sends to (delay of REFRESH_MAX_S or less),
    resolved against the page's URL; None for anything else."""
    from urllib.parse import urljoin

    m = _REFRESH.search(page[:20000])
    if not m or float(m.group(1)) > REFRESH_MAX_S:
        return None
    target = urljoin(url, html.unescape(m.group(2)).strip())
    return target if target.startswith(("http://", "https://")) and target != url else None


def page_query(url: str, target: str, ctx) -> str:
    """The words read_page ranks a long page's passages with: the query of the search that found this page, else
    the user's own words (a URL they pasted, URLs left out) with the latest query, else the message."""
    from birds.harness.tools.search_rank import canonical

    queries = getattr(ctx, "query_of", None) or {}
    for u in (target, url):
        q = queries.get(canonical(u))
        if q:
            return q
    own = _URL_IN_TEXT.sub(" ", getattr(ctx, "request", "") or "")
    q = " ".join(f"{own} {getattr(ctx, 'last_query', '') or ''}".split())
    return q or " ".join(_URL_IN_TEXT.sub(" ", getattr(ctx, "message", "") or "").split())[:500]


_ADULT = "this page is an adult site: Bird does not read it. Use another source."
# a page the plain read gets, but not its content: unrendered template placeholders ({{ ctx.nhits | number }}, an
# Angular or Vue page served before its scripts run)
_TEMPLATE = re.compile(r"\{\{[^{}\n]{1,80}\}\}")
# … or a short page that says its content is still on its way (« Loading servers... », « Chargement… »)
_LOADING = re.compile(r"\b(?:loading|chargement|searching|recherche en cours|please wait|veuillez patienter)\b"
                      r"[\w ]{0,24}(?:\.\.\.|…)", re.I)  # fmt: skip
LOADING_TEXT = 1500  # characters under which a « loading… » line means the page's content is not there yet
# a site that turns away clients that are not a browser (403), asks a script to slow down (429) or is briefly
# unavailable (503): the browser may be let in. Never 401 (a login) nor 451 (unavailable for legal reasons)
_BROWSER_STATUS = re.compile(r"^HTTP (403|429|503)\b")
# pages the browser could not read lately (same rules as BLOCKED: one page, a site after two of its paths)
RENDER_FAILED = SiteMemo(ttl=600.0)


def _plain(ctx, target: str) -> dict:
    """The page fetched and read without a browser: {url, head, text, got, is_html, page, title}; no side effect on
    ``ctx`` (``_finish`` records the page once it is the one kept). Raises like read_page."""
    from birds.harness import safety

    url, ctype, body = _fetch(ctx, target)
    if safety.is_adult_url(url):  # after redirects
        raise PageError("adult", _ADULT)
    if "html" in ctype.lower() and len(body) < 20000:  # a « Redirection en cours… » stub: its target, once
        nxt = _refresh_target(decode_page(body, ctype), url)
        if nxt and not safety.is_adult_url(nxt):
            url, ctype, body = _fetch(ctx, nxt)  # every hop checked again by the guard (and the taint rule)
            if safety.is_adult_url(url):
                raise PageError("adult", _ADULT)
    base_type = ctype.split(";")[0].strip().lower()
    head = [f"URL: {url}"]
    got, title = {}, ""
    if base_type in PDF_TYPES or body[:5] == b"%PDF-":
        text, is_html, page = read_pdf(body), False, ""
        head.append("Type: PDF")
    else:
        page = decode_page(body, ctype)
        is_html = "html" in base_type or page.lstrip()[:15].lower().startswith(("<!doctype", "<html"))
        if is_html:
            got = read_html(page, url)
            text = got["text"]
            if safety.is_adult_text(got["title"]):
                raise PageError("adult", "this page is adult content: Bird does not read it. Use another source.")
            wall = _wall(page, text, url, page_query(url, target, ctx))
            if wall:
                raise PageError("needs_browser", "this page is unreadable without a browser (it needs JavaScript or "
                                "a cookie consent): choose another result.")  # fmt: skip
            head += [f"Title: {got['title']}"] if got["title"] else []
            head += [f"Date: {got['date']}"] if got["date"] else []
            head += [f"Site: {got['site']}"] if got["site"] else []
            if got["partial"]:
                head.append("Note: page read partially (its main text could not be extracted)")
            title = got["title"]
        else:
            text = page.strip()
    if not text:
        raise PageError("no_text", "the page has no readable text (it may need JavaScript): choose another result.")
    return {"url": url, "head": head, "text": text, "got": got, "is_html": is_html, "page": page, "title": title}


def _shell(r: dict) -> bool:
    """A page read without a browser whose content its scripts have not drawn yet: template placeholders left in
    the text, a short text that says it is still loading, or only the page's description (``partial``) with a
    short text."""
    text = r.get("text") or ""
    if len(_TEMPLATE.findall(text)) >= 2:
        return True
    if len(text) < LOADING_TEXT and _LOADING.search(text):
        return True
    return bool((r.get("got") or {}).get("partial")) and len(text) < 2 * SHORT_TEXT


def _site2(url: str) -> str:
    """The host's last two labels (logs and the person's card): never the whole URL."""
    from urllib.parse import urlsplit

    try:
        return ".".join((urlsplit(url).hostname or "").split(".")[-2:])[:80]
    except ValueError:
        return ""


def _rendered(ctx, target: str, *, shot: bool, why: str) -> dict:
    """The page read by Bird Browser (birds/harness/browser.py): the same egress rules as a plain fetch on the URL
    sent and on the page's final address, then Bird's own extractor on the rendered document. Same shape as
    ``_plain`` plus ``browser`` ({thumb, screenshot, consent, seconds, why}). Raises guard.Blocked, PageError or
    browser.BrowserError."""
    from birds.harness import browser, safety

    cfg = ctx.config
    known = RENDER_FAILED.get(target)
    if known is not None:
        raise browser.BrowserError("lately", known)
    if tainted(ctx):
        check_untrusted_url(target, ctx)
    check_private_in_url(target, ctx)
    try:
        guard.check_url(target, cfg)  # the operator's allow / deny lists and private addresses, before sending
        got = browser.render(cfg, target, screenshot=shot, lang=getattr(ctx, "lang", "fr"))
        final = got["final_url"]
        guard.check_url(final, cfg)  # and where the page ended, after its redirects
    except guard.Blocked as e:
        _refused(str(e).split(":")[0], target)
        raise
    except browser.BrowserError as e:
        if e.code not in ("busy", "down", "auth", "off"):
            RENDER_FAILED.note(target, str(e))
        _WEB_LOG.info(json.dumps({"event": "read_page_browser", "why": why, "ok": False, "code": e.code[:40],
                                  "host": _site2(target)}))  # fmt: skip
        raise
    if safety.is_adult_url(final):
        raise PageError("adult", _ADULT)
    status = int(got.get("status") or 0)
    parsed = read_html(got["html"], final) if got["html"] else {"title": "", "text": "", "partial": False,
                                                                 "date": "", "site": ""}  # fmt: skip
    # what the browser SHOWS in the page's main part (innerText: CSS-hidden text, a collapsed tab, text pushed out of
    # sight are not in it) first; Bird's extractor on the rendered document only when the browser saw almost nothing
    # (its title, date and site are read from the document either way)
    seen = got["text"].strip()
    text = seen if len(seen) >= SHORT_TEXT else max(parsed["text"], seen, key=len)
    if status >= 400 and len(text) < SHORT_TEXT:
        RENDER_FAILED.note(target, f"HTTP {status}")
        raise browser.BrowserError("http", f"HTTP {status}")
    title = parsed["title"] or got["title"]
    if safety.is_adult_text(title):
        raise PageError("adult", "this page is adult content: Bird does not read it. Use another source.")
    if _wall(got["html"] or "", text, final, page_query(final, target, ctx)):
        raise PageError("needs_browser", "this page stays unreadable even in a browser (a cookie wall or a page "
                        "drawn without text): choose another result.")  # fmt: skip
    if not text.strip():
        raise PageError("no_text", "the page has no readable text, even in a browser: choose another result.")
    from birds.harness.tools.search_rank import norm_date

    date = parsed["date"] or norm_date(got["date"])
    head = [f"URL: {final}"]
    head += [f"Title: {title}"] if title else []
    head += [f"Date: {date}"] if date else []
    head += [f"Site: {parsed['site']}"] if parsed["site"] else []
    head.append("Note: page read in Bird's browser (its scripts run" + (", its cookie banner refused)"
                                                                        if got["consent"] else ")"))  # fmt: skip
    if shot and got["screenshot"]:
        head.append("Note: a screenshot of the top of the page, as the browser shows it, is attached")
    _WEB_LOG.info(json.dumps({"event": "read_page_browser", "why": why, "ok": True, "host": _site2(final),
                              "chars": len(text), "s": got["seconds"]}))  # fmt: skip
    return {"url": final, "head": head, "text": text, "is_html": True, "page": got["html"], "title": title,
            "got": {"title": title, "date": date, "site": parsed["site"]},
            "browser": {"thumb": got["thumb"], "screenshot": got["screenshot"] if shot else "",
                        "consent": got["consent"], "seconds": got["seconds"], "why": why}}  # fmt: skip


def _finish(ctx, target: str, r: dict):
    """The page kept, recorded on ``ctx`` (sources, the step's page, the image candidate) and written for the model;
    a page read in the browser says so on the step (``info.browser``) and, when the model asked for the rendered view,
    carries its screenshot (toolresult.ToolResult)."""
    url, head, text, got, page = r["url"], list(r["head"]), r["text"], r["got"], r["page"]
    cap = max(1000, int(getattr(ctx.config, "max_result_chars", 6000)) - 400)
    if len(text) > cap:  # a long page: never more than the agent keeps; its introduction and the passages about
        from birds.harness.tools.search_rank import passages  # the question (BM25), else its head

        text, cut = passages(page_query(url, target, ctx), text, cap)
        if cut:
            head.append("Note: long page, the passages closest to the search were kept ([…] marks the gaps)")
    if url not in ctx.sources:
        ctx.sources.append(url)
    # the source card's date comes from the page itself (its own metadata), the search result's from the address
    # that was asked (a redirect): birds.web.widgets.enrich_sources
    page_info = {"url": url, "asked": target, "title": str(got.get("title") or "")[:150],
                 "date": str(got.get("date") or ""), "site": str(got.get("site") or "")}  # fmt: skip
    info = {**(ctx.step_info or {}), "page": page_info}
    seen = r.get("browser")
    if seen:  # the person sees that the page was read in a browser, its source, and a thumbnail of it
        info["browser"] = {"url": url, "site": _site2(url), "title": str(got.get("title") or "")[:150],
                           "thumb": seen["thumb"], "consent": seen["consent"], "why": seen["why"]}  # fmt: skip
    ctx.step_info = info
    pages = getattr(ctx, "pages", None)
    if isinstance(pages, list) and not any(p.get("url") == url for p in pages):
        pages.append(page_info)
    if r["is_html"] and page:
        found = extract_image(page, url)  # for the UI only: the model gets the text, never the image URL
        if found:
            add_image(ctx, found["src"], url, r["title"], found["alt"], "page")
    # the page's number in the sources panel, as every data tool gives it (fx, weather, entity): the model cites
    # this number, never the position of the search result it came from
    number = getattr(ctx, "page_source_number", None)  # parallel MCP reads share a turn across workers
    n_src = number(url) if number is not None else ctx.sources.index(url) + 1
    cite = f"Source à citer : [{n_src}]" if getattr(ctx, "lang", "fr") != "en" else f"Source to cite: [{n_src}]"
    head.append(cite)
    out = "\n".join(head) + "\n\n" + text
    if seen and seen.get("screenshot"):
        from birds.harness.toolresult import ToolResult

        return ToolResult(out, [seen["screenshot"]])
    return out


def read_page(args: dict, ctx) -> str:
    """A web page's readable text. Fetched and read without a browser first; with Bird Browser configured
    (birds/harness/browser.py), read in the browser instead when that read gives nothing usable (a page drawn by
    JavaScript, a cookie wall, HTTP 403/429/503) or at once when the model asks for the rendered view (``render``)."""
    from birds.harness import browser, safety

    raw = str(args.get("url") or "")
    target = normalize_page_arg(raw, ctx)
    policy = getattr(ctx, "public_web", None)
    if policy is not None and not policy.permits(target):
        raise guard.Blocked("page outside the project's public web policy")
    if safety.is_adult_url(target):
        raise PageError("adult", _ADULT)
    if policy is not None:
        from . import public_json

        if public_json.requested(ctx.request, target):
            if tainted(ctx):
                check_untrusted_url(target, ctx)
            check_private_in_url(target, ctx)
            if raw.strip() != target or set(args) - {"url", "render"}:
                raise guard.Blocked("API requests only accept the exact URL")
            return _finish(ctx, target, public_json.read(target, ctx, _own_urls(ctx)))
    on = browser.configured(ctx.config)
    if on and args.get("render") is True:
        try:
            return _finish(ctx, target, _rendered(ctx, target, shot=True, why="asked"))
        except browser.BrowserError:
            pass  # the browser could not: the page as it reads without one, as before
    try:
        r = _plain(ctx, target)
    except PageError as e:
        if not on or e.code not in ("needs_browser", "no_text"):
            raise
        return _finish(ctx, target, _or_raise(ctx, target, e, e.code))
    except guard.Blocked:
        raise
    except ToolError as e:
        if not on or not _BROWSER_STATUS.match(str(e)):
            raise
        return _finish(ctx, target, _or_raise(ctx, target, e, str(e)[5:8]))
    if on and _shell(r):
        try:
            return _finish(ctx, target, _rendered(ctx, target, shot=False, why="shell"))
        except (browser.BrowserError, PageError):
            pass  # the plain read, partial as it is
    return _finish(ctx, target, r)


def _or_raise(ctx, target: str, error: Exception, why: str) -> dict:
    """The page from the browser after the plain read failed with ``error``; ``error`` itself when the browser could
    not read it either (the model's instruction stays the plain read's: choose another result)."""
    from birds.harness import browser

    try:
        return _rendered(ctx, target, shot=False, why=why)
    except browser.BrowserError:
        raise error from None
