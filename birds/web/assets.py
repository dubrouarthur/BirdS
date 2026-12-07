"""Versioned frontend assets: one network request for a repeat visit.

Every file of ``static/`` is also served under ``/static/v/<version>/…``, where the version is a hash of the whole
directory: a deployment that changes any file changes every URL, so those responses can be cached for a year
(``immutable``). ``index.html`` (served at ``/``, never cached) is rewritten to point there, and lists the modules of
the first screen as ``modulepreload`` so the browser fetches them in parallel instead of discovering them import
after import. The first screen blocks on ``first-screen.css`` only: the rules of the app's style sheets that the
empty chat, its composer, the sidebar and their menus use (``scripts/first_screen_css.mjs`` writes it, copied rule
for rule from the sheets); the whole sheets (``all.css``) follow once the page is drawn, and the conversation's
modules (``ENGINE``) when it is idle or needs them (docs/measures/chat-mobile-perf-a11y-2026-12-02.md). Relative
imports (``./core.js``) and CSS ``url()`` inherit the versioned base on their own; nothing else in the frontend needs
to know about versions. The hash is recomputed only when a file's size or date changes (a
local server picks up an edit at the next page load; a deployment computes it once).
"""

from __future__ import annotations

import hashlib
import re
import threading
from pathlib import Path

STATIC_DIR = Path(__file__).parent / "static"
IMMUTABLE = "public, max-age=31536000, immutable"
REVALIDATE = "public, max-age=0, s-maxage=86400, must-revalidate"

# static imports only (``import x from``, ``export … from``, bare ``import "./x.js"``), never ``import("./x.js")``
_STATIC_IMPORT = re.compile(r'^\s*(?:import|export)\b[^;()]*?["\'](\./[\w.-]+\.js)["\']', re.M)
_LOCK = threading.Lock()
_CACHE: dict[Path, tuple[tuple, str, str, str]] = {}  # root -> (stat signature, version, index.html, bundle)


def _signature(root: Path) -> tuple:
    files = sorted(p for p in root.rglob("*") if p.is_file())
    return tuple((p.relative_to(root).as_posix(), st.st_size, st.st_mtime_ns) for p in files for st in [p.stat()])


def _hash(root: Path, sig: tuple) -> str:
    digest = hashlib.sha256()
    for rel, *_ in sig:
        digest.update(rel.encode() + b"\0" + (root / rel).read_bytes())
    return digest.hexdigest()[:12]


def static_graph(entry: str, root: Path = STATIC_DIR) -> list[str]:
    """The modules ``entry`` loads before it runs, in discovery order (lazy ``import()`` excluded)."""
    seen: list[str] = []
    todo = [entry]
    while todo:
        name = todo.pop(0)
        if name in seen or not (root / name).is_file():
            continue
        seen.append(name)
        todo.extend(m[2:] for m in _STATIC_IMPORT.findall((root / name).read_text(encoding="utf-8")))
    return seen


BUNDLE = "all.css"  # the style sheets index.html links, served as one file (never a file of static/)
CRITICAL = "first-screen.css"  # their rules the first screen uses, in the same order (a file of static/, generated)
# the conversation's modules (turns, answers, pages, agents, research, next steps): app.js imports them with import()
# once the empty chat is drawn; the page gets their whole graph to fetch it in one go (no import-after-import wait)
ENGINE = ("turns.js", "views.js", "agents.js", "plan.js", "modules.js", "research.js", "followups.js", "richcode.js",
          "delight.js")
_SHEET = re.compile(r'[ \t]*<link rel="stylesheet" href="/static/([\w.-]+\.css)" />\n?')


def sheets(root: Path = STATIC_DIR) -> list[str]:
    """The style sheets of the first screen, in the order index.html links them (the cascade's order)."""
    return _SHEET.findall((root / "index.html").read_text(encoding="utf-8"))


def _bundle(root: Path) -> str:
    # same directory as each sheet: relative url() (fonts/…) resolve as before
    return "".join(f"/* {name} */\n{(root / name).read_text(encoding='utf-8')}\n" for name in sheets(root))


def _render(root: Path, ver: str) -> str:
    html = (root / "index.html").read_text(encoding="utf-8")
    b = f"/static/v/{ver}/"
    names = sheets(root)
    if names:  # one request for the style sheets instead of one each (SYS-03); data-bundle lists what it holds
        first = _SHEET.search(html)
        held = f'data-bundle="{" ".join(names)}"'
        if (root / CRITICAL).is_file():  # the first screen's rules block the paint; the whole sheets follow (app.js)
            one = f'    <link rel="stylesheet" href="/static/{CRITICAL}" data-all="{b}{BUNDLE}" {held} />\n'
        else:
            one = f'    <link rel="stylesheet" href="/static/{BUNDLE}" {held} />\n'
        html = html[: first.start()] + one + _SHEET.sub("", html[first.start() :])
    html = re.sub(r'((?:href|src)=")/static/', rf"\g<1>{b}", html)
    eager = static_graph("app.js", root)
    preload = "".join(f'\n    <link rel="modulepreload" href="{b}{m}" />' for m in eager[1:])
    later = [m for e in ENGINE for m in static_graph(e, root) if m not in eager]
    later = list(dict.fromkeys(later))
    if later:  # fetched together when app.js asks for the conversation's modules (never before)
        preload += f'\n    <meta name="bird-engine" content="{" ".join(later)}" />'
    return html.replace("</head>", f"{preload}\n  </head>", 1)


def _state(root: Path) -> tuple[str, str, str]:
    sig = _signature(root)
    with _LOCK:
        cached = _CACHE.get(root)
        if cached is None or cached[0] != sig:
            ver = _hash(root, sig)
            cached = _CACHE[root] = (sig, ver, _render(root, ver), _bundle(root))
        return cached[1], cached[2], cached[3]


def version(root: Path = STATIC_DIR) -> str:
    """12 hex characters that change whenever any served file changes (name or content)."""
    return _state(root)[0]


def current(root: Path = STATIC_DIR) -> str:
    """The version the last page was given, without reading the directory again (a header on every API answer)."""
    cached = _CACHE.get(root)
    return cached[1] if cached else version(root)


def served(ver: str, root: Path = STATIC_DIR) -> bool:
    """``ver`` is the version the last page was given (no new hash: a file request must stay cheap)."""
    cached = _CACHE.get(root)
    return ver == (cached[1] if cached else version(root))


def index_html(root: Path = STATIC_DIR, lang: str = "fr") -> str:
    """index.html with versioned URLs, one style sheet and a modulepreload per first-screen module; in English, its
    words already in English (``in_lang``)."""
    ver, html, _ = _state(root)
    if lang != "en":
        return html
    key = (root, ver)
    with _LOCK:
        if key not in _EN:
            _EN.clear()
            _EN[key] = in_lang(html, ui_strings(root, "en"))
        return _EN[key]


_EN: dict[tuple, str] = {}
# a key of the dictionary: « "empty.title": "…" » or « skip: "…" », its value one JSON-compatible string literal
_ENTRY = re.compile(r'^\s*(?:"([\w.-]+)"|([A-Za-z_]\w*))\s*:\s*("(?:[^"\\]|\\.)*")\s*,?\s*$', re.M)
_MULTI = re.compile(r'^\s*(?:"([\w.-]+)"|([A-Za-z_]\w*))\s*:\s*\n\s*("(?:[^"\\]|\\.)*")\s*,?\s*$', re.M)


def ui_strings(root: Path, lang: str) -> dict[str, str]:
    """The plain strings of one language of i18n.js (``STRINGS.fr`` / ``STRINGS.en``): what the first screen shows
    before app.js runs. A value that is not one string literal (a function, a concatenation) is left out."""
    import json

    out: dict[str, str] = {}
    for name in ("i18n.js", "studio-chip-i18n.js"):  # the sidebar's « Studio » entry has its own small dictionary
        if not (root / name).is_file():
            continue
        text = (root / name).read_text(encoding="utf-8")
        start = text.find("\n  en: {")
        block = text[start:] if lang == "en" else text[:start]
        for rx in (_ENTRY, _MULTI):
            for m in rx.finditer(block):
                try:
                    out.setdefault(m.group(1) or m.group(2), json.loads(m.group(3)))
                except ValueError:
                    continue
    return out


_ATTR = {"data-i18n-aria": "aria-label", "data-i18n-placeholder": "placeholder"}


def in_lang(html: str, strings: dict[str, str]) -> str:
    """The page's words in another language, as app.js applyStrings() would write them once loaded: the text of every
    [data-i18n] element, the aria-label (and title of an icon button) of [data-i18n-aria], the placeholder of
    [data-i18n-placeholder], the page's lang, title and description. A key the dictionary lacks keeps its French."""
    from html import escape

    def text(m: re.Match) -> str:
        value = strings.get(m.group(3))
        return m.group(1) + escape(value, quote=False) + m.group(4) if value is not None else m.group(0)

    html = re.sub(r'(<(\w+)\b[^>]*\bdata-i18n="([\w.-]+)"[^>]*>)[^<]*(</\2>)', text, html)

    def attrs(m: re.Match) -> str:
        tag = m.group(0)
        for src, dst in _ATTR.items():
            key = re.search(rf'\b{src}="([\w.-]+)"', tag)
            value = key and strings.get(key.group(1))
            if not value:
                continue
            esc = escape(value, quote=True)
            own = rf'(?<![\w-]){dst}="[^"]*"'  # the attribute itself, never data-i18n-placeholder="…"
            if re.search(own, tag):
                tag = re.sub(own, lambda _m, d=dst, e=esc: f'{d}="{e}"', tag, count=1)
            else:
                end = " />" if tag.endswith("/>") else ">"
                tag = tag[: -len(end.strip())].rstrip() + f' {dst}="{esc}"' + end
            if dst == "aria-label" and re.search(r'(?<![\w-])class="[^"]*\bbtn-icon\b', tag):
                tag = re.sub(r'(?<![\w-])title="[^"]*"', lambda _m, e=esc: f'title="{e}"', tag, count=1)
        return tag

    html = re.sub(r"<\w+\b[^>]*\bdata-i18n-(?:aria|placeholder)=[^>]*>", attrs, html)
    html = re.sub(r'<html lang="fr"', '<html lang="en"', html, count=1)
    if strings.get("app.title"):
        html = re.sub(r"<title>[^<]*</title>", f"<title>{escape(strings['app.title'], quote=False)}</title>", html, count=1)
    if strings.get("app.description"):
        html = re.sub(r'(<meta name="description" content=")[^"]*(")',
                      lambda m: m.group(1) + escape(strings["app.description"], quote=True) + m.group(2), html, count=1)
    return html


def page_lang(accept: str | None) -> str:
    """The language of the page served at ``/``, from the browser's languages: French when any is French, English
    when it names others (the rule of core.js detectLang, which decides a first visit's language), French without
    the header. A language chosen in Réglages that differs from the browser's is applied by app.js (no cookie: the
    privacy page lists Bird's three cookies, all for /api)."""
    langs = [p.split(";")[0].strip().lower() for p in str(accept or "").split(",") if p.strip()]
    if not langs or langs == ["*"] or any(x.startswith("fr") for x in langs):
        return "fr"
    return "en"


def bundle_css(root: Path = STATIC_DIR) -> str:
    """The first screen's style sheets, concatenated in their order."""
    cached = _CACHE.get(root)
    return cached[3] if cached else _state(root)[2]
