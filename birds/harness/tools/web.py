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
        f"Search unavailable: {EMPTY_LIMIT} searches in this answer found nothing. Do not search again. "
        f"Tell the user so in one plain sentence, e.g. {said} Give no price, time, rate, date or statistic as a "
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
# ``recency`` (tool schema, training records of scripts/build_tools_mix.py); these words only fill it in when absent.
_RECENT_WORDS = re.compile(
    r"\b(?:aujourd'?hui|ce matin|ce soir|cette semaine|derni[eè]res?(?: nouvelles| infos?| actualit[ée]s)?|"
    r"en ce moment|actuellement|today|this morning|this week|latest|breaking|right now)\b", re.I
)


def recency_of(args: dict, ctx) -> str | None:
    """The freshness to ask the engines for: the model's ``recency`` (validated), else the hint above."""
    from birds.harness.tools.search import RECENCY
    from birds.harness.tools.search_budget import STATS

    value = args.get("recency")
    if value in RECENCY:
        return value
    words = f"{args.get('query') or ''} {getattr(ctx, 'request', '') or ''}"
    if _RECENT_WORDS.search(words):
        STATS.count("recency_hint")
        return "week"
    return None


def _failed_step(tried: list[dict]) -> dict:
    """The step of the trace that really failed last (not the head of the chain, never a tier that was not asked
    because the time ran out, nor an instance still running)."""
    asked = [t for t in tried or [] if t.get("code") not in ("skipped_budget", "pending")]
    bad = [t for t in asked if t.get("code") not in ("ok", "empty", "low_quality")]
    return bad[-1] if bad else (asked[-1] if asked else {})


def _trail(tried: list[dict]) -> list[dict]:
    """The trace for the UI: label and code of each step, no URL, no query."""
    return [{"label": str(t.get("label") or t.get("backend") or "")[:40], "code": str(t.get("code") or "")}
            for t in tried or []][:8]  # fmt: skip


def web_search(args: dict, ctx) -> str:
    if ctx.search is None:
        raise ToolError("web search is not configured on this deployment")
    from birds.harness.tools import search as S

    backend = ctx.search
    lang = getattr(ctx, "lang", "fr")
    if getattr(ctx, "empty_searches", 0) >= EMPTY_LIMIT:
        ctx.step_info = {"backend": getattr(backend, "name", "?"), "label": getattr(backend, "label", ""),
                         "code": "search_exhausted"}  # fmt: skip
        raise ToolError(f"{UNAVAILABLE} {_no_figures(lang)}")
    query = " ".join(str(args.get("query") or "").split())
    alt = " ".join(str(args.get("alt_query") or "").split())[:120]
    alt = alt if alt and S.R.fold(alt) != S.R.fold(query) else ""
    if tainted(ctx):
        check_untrusted_query(query, ctx)
        if alt:
            check_untrusted_query(alt, ctx)
    recency = recency_of(args, ctx)
    ctx.last_query = query  # read_page picks its passages with it (never logged)
    try:
        results, info = S.search_many(backend, [query, alt], args.get("max_results") or 5, ctx.lang, recency=recency)
    except Exception as e:
        tried = list(getattr(e, "tried", None) or [])
        bad = _failed_step(tried)
        code = e.code if isinstance(e, SearchError) else S.code_of(e)
        label = bad.get("label") or (backend.label_for(lang) if hasattr(backend, "label_for") else
                                     getattr(backend, "label", ""))  # fmt: skip
        ctx.step_info = {"backend": bad.get("backend") or getattr(backend, "name", "?"), "label": label,
                         "code": code, **({"tried": _trail(tried)} if tried else {})}  # fmt: skip
        ctx.empty_searches = getattr(ctx, "empty_searches", 0) + 1
        if ctx.empty_searches >= EMPTY_LIMIT:
            raise ToolError(f"{UNAVAILABLE} {_no_figures(lang)}") from e
        raise ToolError(UNAVAILABLE) from e
    from birds.harness import safety

    results = safety.clean_results(results)  # adult sites never reach the model nor the page
    tried = info.pop("tried", None) or []
    ctx.step_info = {k: v for k, v in info.items() if k in ("backend", "label", "engines", "down", "via", "cached",
                                                             "fallback_from", "fallback_code", "merged", "instances", "alt_query")}  # fmt: skip
    if not ctx.step_info.get("label"):
        ctx.step_info["label"] = backend.label_for(ctx.lang) if hasattr(backend, "label_for") else getattr(
            backend, "label", "")  # fmt: skip
    ctx.step_info.setdefault("backend", getattr(backend, "name", "?"))
    if len(tried) > 1:
        ctx.step_info["tried"] = _trail(tried)
    if recency:
        ctx.step_info["recency"] = recency
    # the memo of the turn keeps titles and URLs only (follow-ups: "the second source"); the short snippet and the
    # date are for the source cards of the UI (birds.web.widgets.enrich_sources), never for the memo
    ctx.step_info["results"] = [
        {
            "title": " ".join(str(r.get("title") or "").split())[:150],
            "url": str(r.get("url") or ""),
            "snippet": _short(r.get("snippet"), 160),
            "date": str(r.get("date") or "")[:32],
        }
        for r in results[:5]
    ]
    for r in results:
        url = str(r.get("url") or "")
        if url and url not in ctx.found:
            ctx.found.append(url)
    from birds.harness.intents import images

    wide = images(getattr(ctx, "request", "") or "") is not None  # « des photos de Kyoto »: pictures are the answer
    for r in results[: 5 if wide else 3]:  # image candidates for the UI only, never put in the model's text
        if r.get("image"):
            add_image(ctx, str(r["image"]), str(r.get("url") or ""), str(r.get("title") or ""), "", "search")
    if not results:
        ctx.empty_searches = getattr(ctx, "empty_searches", 0) + 1
        if ctx.empty_searches >= EMPTY_LIMIT:
            return _no_figures(lang)
        return f"{NO_RESULTS} Try once more with fewer, simpler keywords, or answer without the search."
    lines = [f"Today's date: {_today(ctx)}. Results:"]
    for i, r in enumerate(results, 1):
        snippet = " ".join(str(r.get("snippet") or "").split())[:300]
        date = f" ({r['date']})" if r.get("date") else ""
        lines.append(f"{i}. {' '.join(str(r.get('title') or '').split())[:150]}{date}\n   {r.get('url')}\n   {snippet}")
    return "\n".join(lines)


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
_CONSENT_WALL = re.compile(r"cookies?|consentement|consent|vie priv[ée]e|privacy|accepter|accept all|tout accepter",
                           re.I)  # fmt: skip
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


def read_html(page: str, url: str) -> dict:
    """{title, text, date, site, partial}: trafilatura for precision first, for recall when the text is short, the
    minimal parser next, the page's description last (``partial``). Metadata (date, site) from trafilatura."""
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
        doc = extract_metadata(page, default_url=url)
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


def _wall(page: str, text: str) -> str | None:
    """Why a page is unreadable without a browser (a JavaScript shell, a cookie wall), or None. Only for a short
    text: a real article that mentions cookies is read as usual."""
    if len(text) >= SHORT_TEXT:
        return None
    if _JS_WALL.search(page) or ("<noscript" in page.lower() and len(text) < 120):
        return "javascript"
    if len(_CONSENT_WALL.findall(text)) >= 2:
        return "consent"
    return None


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
        raise ToolError("this PDF takes too long to read (too complex or malformed). Choose another result.") from None
    except Exception as e:  # noqa: BLE001 - an encrypted or broken PDF, or one over pypdf's limits
        raise ToolError("this PDF cannot be read (encrypted or damaged). Choose another result.") from e
    from birds.harness.tools.files import SCANNED_CHARS

    if not any(len(t) >= SCANNED_CHARS for t in pages):
        raise ToolError("this PDF has no text layer, no text (scanned pages): Bird reads no image of a PDF found on "
                        "the web. Choose another result.")  # fmt: skip
    parts = [f"[page {i}]\n{t}" for i, t in enumerate(pages, 1) if t]
    if more:
        parts.append(f"[… the PDF has more than {PDF_MAX_PAGES} pages: only the first {PDF_MAX_PAGES} were read]")
    return "\n\n".join(parts)


def read_page(args: dict, ctx) -> str:
    from birds.harness import safety

    raw = str(args.get("url") or "")
    target = normalize_page_arg(raw, ctx)
    if safety.is_adult_url(target):
        raise ToolError("this page is an adult site: Bird does not read it. Use another source.")
    try:
        if tainted(ctx):
            check_untrusted_url(target, ctx)
        url, ctype, body = guard.fetch(ctx, target, extra_types={"application/pdf": PDF_MAX_BYTES}, full_type=True)
    except guard.Blocked as e:
        _refused(str(e).split(":")[0], target)
        raise
    if safety.is_adult_url(url):  # after redirects
        raise ToolError("this page is an adult site: Bird does not read it. Use another source.")
    base_type = ctype.split(";")[0].strip().lower()
    head = [f"URL: {url}"]
    if base_type == "application/pdf" or body[:5] == b"%PDF-":
        text, is_html, page = read_pdf(body), False, ""
        head.append("Type: PDF")
    else:
        page = decode_page(body, ctype)
        is_html = "html" in base_type or page.lstrip()[:15].lower().startswith(("<!doctype", "<html"))
        if is_html:
            got = read_html(page, url)
            text = got["text"]
            if safety.is_adult_text(got["title"]):
                raise ToolError("this page is adult content: Bird does not read it. Use another source.")
            wall = _wall(page, text)
            if wall:
                raise ToolError("this page is unreadable without a browser (it needs JavaScript or a cookie consent): "
                                "choose another result.")  # fmt: skip
            head += [f"Title: {got['title']}"] if got["title"] else []
            head += [f"Date: {got['date']}"] if got["date"] else []
            head += [f"Site: {got['site']}"] if got["site"] else []
            if got["partial"]:
                head.append("Note: page read partially (its main text could not be extracted)")
            title = got["title"]
        else:
            text = page.strip()
    if not text:
        raise ToolError("the page has no readable text (it may need JavaScript): choose another result.")
    query = getattr(ctx, "last_query", "") or ""
    cap = max(1000, int(getattr(ctx.config, "max_result_chars", 6000)) - 400)
    if query and len(text) > cap:  # a long page: its introduction and the passages about the question (BM25)
        from birds.harness.tools.search_rank import passages

        text, cut = passages(query, text, cap)
        if cut:
            head.append("Note: long page, the passages closest to the search were kept ([…] marks the gaps)")
    if url not in ctx.sources:
        ctx.sources.append(url)
    if is_html:
        found = extract_image(page, url)  # for the UI only: the model gets the text, never the image URL
        if found:
            add_image(ctx, found["src"], url, title, found["alt"], "page")
    # the page's number in the sources panel, as every data tool gives it (fx, weather, entity): the model cites
    # this number, never the position of the search result it came from
    n_src = ctx.sources.index(url) + 1
    cite = f"Source à citer : [{n_src}]" if getattr(ctx, "lang", "fr") != "en" else f"Source to cite: [{n_src}]"
    head.append(cite)
    return "\n".join(head) + "\n\n" + text
