"""Organise a completed, generated web page without a model round trip.

The frame can implicitly load unlinked CSS/JS, whereas a ZIP opened on disk cannot. Give
the two the same entry point. Keep source bytes and execution order; never split a streaming
draft, a template, a data script or a module (file:// does not load external ES modules).
"""
from __future__ import annotations

import re
from html.parser import HTMLParser

from . import code

# Match only the classic fallback served by canvas-vendor.js. A module or an authored
# file with the same name must keep its own dependency and its original script tag.
_THREE = re.compile(r"/?(?:[\w.-]+/)*three\.min\.js(?:[?#].*)?", re.I | re.ASCII)
_SCRIPT_END = re.compile(r"\s*</script\s*>", re.I)

_ONE = re.compile(
    r"\b(?:mono[- ]?fichier|(?:un|1) (?:fichier (?:html )?(?:unique|autonome)|(?:seul|unique) fichier|"
    r"seul (?:index\.)?html)|fichier unique|(?:tout )?(?:dans|en) (?:un |1 )(?:fichier|index\.html)|"
    r"tout[- ]en[- ]un|(?:index\.)?html autonome|(?:one|single|standalone|self[- ]contained)[- ](?:single )?"
    r"(?:html[- ])?(?:file|document)|(?:standalone|self[- ]contained) html|single[- ]page html file|inline (?:css|js))\b", re.I)
_MANY = re.compile(
    r"\b(?:multi[- ]?(?:fichiers?|files?)|(?:plusieurs|[2-9]|deux|trois|several|multiple|two|three) "
    r"(?:fichiers|files)|(?:fichiers|files) (?:distincts|séparés|separes|separately)|"
    r"(?:s[ée]par\w*|d[ée]coup\w*|separate|split)\b[^.?!\n]{0,60}\b(?:fichiers?|files?|css|javascript|scripts?|js)|"
    r"(?:css|javascript|scripts?|js) (?:s[ée]par[ée]s?|separately))\b", re.I)


_ASSET_PREFIX = re.compile(r"[\s\ufeff]+|//[^\r\n\u2028\u2029]*|/\*.*?(?:\*/|\Z)", re.S)


def _has_source(source: str) -> bool:
    """A generated stub or unfinished comment can load in Chromium without an error."""
    pos = 0
    while match := _ASSET_PREFIX.match(source, pos):
        pos = match.end()
    return pos < len(source)


def supplied_files(files: list[dict]) -> set[str]:
    """The continuation, project gate and direct repair must agree about comment-only assets."""
    return {f["name"] for f in files if (
        _has_source(f["text"]) if f["name"].lower().endswith((".css", ".js", ".mjs")) else f["text"].strip()
    )}


def single_file(words: str) -> bool:
    return bool(_ONE.search(words or ""))


def separate(words: str) -> bool:
    return bool(_MANY.search(words or "")) and not single_file(words)


def substantial(src: str) -> bool:
    return len(src) >= 1800 or src.count("\n") >= 45 or len(re.findall(r"<section\b", src, re.I)) >= 3


class _Page(HTMLParser):
    """Only collect source ranges. Serialising an HTML tree would alter unrelated lines."""
    def __init__(self, src: str):
        super().__init__(convert_charrefs=False)
        self.starts = [0, *(m.end() for m in re.finditer("\n", src))]
        self.skip = []
        self.pending = None
        self.inline = []
        self.links = {}
        self.refs = []
        self.bundled = set()
        self.ends = {}
        self.head = 0
        self.unsafe = False
        self.has_base = False
        self.has_script = False
        self.inline_script = False
        self.hidden_panels = set()
        self.feed(src)
        self.close()

    def pos(self):
        line, col = self.getpos()
        return self.starts[line - 1] + col

    def handle_starttag(self, tag, attrs):
        if tag in {"template", "svg", "math", "textarea", "title", "noscript", "xmp", "iframe"}:
            self.skip.append(tag)
        if self.skip:
            return
        attrs = dict(attrs)
        if (tag in {"div", "section", "aside", "main"} and "hidden" in attrs
                and (attrs["hidden"] or "").lower() in ("", "hidden")):
            for name in (attrs.get("class") or "").split():
                self.hidden_panels.add("." + name)
            if attrs.get("id"):
                self.hidden_panels.add("#" + attrs["id"])
        if tag in {"head", "html"}:
            self.head = self.pos() + len(self.get_starttag_text())
        if tag == "base":
            self.has_base = True
        if tag == "base" or (attrs.get("http-equiv") or "").lower() == "content-security-policy":
            self.unsafe = True
        if tag == "script":
            mime = (attrs.get("type") or "").strip().lower()
            if mime in {"", "module", "text/javascript", "application/javascript", "text/ecmascript",
                        "application/ecmascript", "application/x-javascript"}:
                if (attrs.get("src") or "").strip():
                    self.has_script = True
                elif "src" not in attrs:
                    self.inline_script = True
        if tag == "script" or tag == "link" and "stylesheet" in (attrs.get("rel") or "").lower().split():
            ref = (attrs.get("src" if tag == "script" else "href") or "").strip()
            if ref:
                path = re.split("[?#]", ref, maxsplit=1)[0].removeprefix("./")
                self.links[path] = self.get_starttag_text() + ("</script>" if tag == "script" else "")
                self.refs.append((path, self.pos(), self.get_starttag_text()))
                if (tag == "script" and _THREE.fullmatch(ref)
                        and (attrs.get("type") or "").strip().lower() in {"", "text/javascript", "application/javascript"}):
                    self.bundled.add(self.pos())
        if tag in {"script", "style"} and not attrs.keys() - {"type"}:
            mime = (attrs.get("type") or "").lower().strip()
            if not mime or mime in ({"text/css"} if tag == "style" else {"text/javascript", "application/javascript"}):
                start = self.pos()
                self.pending = (tag, start, start + len(self.get_starttag_text()))

    def handle_data(self, data):
        if self.inline_script and not self.has_script and _has_source(data):
            self.has_script = True

    def handle_endtag(self, tag):
        if tag == "script":
            self.inline_script = False
        if self.skip:
            if self.skip[-1] == tag:
                self.skip.pop()
            return
        if tag in {"head", "body", "html"}:
            self.ends[tag] = self.pos()
        if self.pending and self.pending[0] == tag:
            self.inline.append((*self.pending, self.pos()))
            self.pending = None


def local_assets(src: str) -> list[str]:
    """Only direct dependencies of a static page, never URLs, templates or scripts in examples."""
    return page_sources(src)[0]


def page_sources(src: str) -> tuple[list[str], bool]:
    """Check links and script presence without rewriting any HTML, including pages with a CSP."""
    try:
        page = _Page(src)
    except (AssertionError, ValueError):
        return [], False
    if page.has_base:  # Unlike a CSP, a base URL can change where local paths point.
        return [], page.has_script
    # Check each tag before deduplicating. A module may reference the same path as a classic script.
    return list(dict.fromkeys(
        path for path, pos, tag in page.refs
        if not (pos in page.bundled and _SCRIPT_END.match(src, pos + len(tag)))
        and not path.startswith("//") and re.fullmatch(r"[a-z0-9_./-]{1,160}\.(?:css|m?js)", path, re.I | re.ASCII)
    )), page.has_script


def organize(files: list[dict], words: str, *, before: list[dict] | None = None,
             force_split: bool = False) -> list[dict]:
    """Return original files on any ambiguity. Only generated root pages are candidates."""
    pages = [f for f in files if f["lang"] == "html"]
    if len(pages) != 1 or "/" in pages[0]["name"] or single_file(words):
        return files
    page = pages[0]
    src = page["text"]
    old = {f["name"]: f["text"] for f in before or []}
    asked = force_split or separate(words)
    if not asked and old.get(page["name"]) == src:
        return files
    try:
        tags = _Page(src)
        previous = _Page(old[page["name"]]) if page["name"] in old else None
    except (AssertionError, ValueError):
        return files
    if tags.unsafe or tags.pending or tags.skip:
        return files
    assets = [f for f in files if f["lang"] in ("css", "js")
              and re.fullmatch(r"(?:[\w-]+/)*[\w.-]+\.(?:css|m?js)", f["name"], re.I)]
    occupied = {f["name"].lower() for f in files} | {s.lower() for s in tags.links}
    # A revision keeps the previous structure. A small isolated example stays easy to copy.
    split = asked or (substantial(src) and (not old or any(f["name"] in old for f in assets)))
    changes, added = [], []
    # Chat fences are flattened by code.safe_name. Repair only an unambiguous relative path
    # to the same basename. A Git project that really has css/style.css keeps that path.
    by_name = {f["name"] for f in assets}
    for path, start, tag in tags.refs:
        name = path.rsplit("/", 1)[-1]
        if (path in by_name or name not in by_name or name in tags.links
                or not re.fullmatch(r"(?:[\w-]+/)+[\w.-]+", path)):
            continue
        at = tag.find(path)
        if at >= 0 and tag.count(path) == 1:
            changes.append((start + at, start + at + len(path), name))
            tags.links[name] = tag
    if split:
        for tag, start, a, b in tags.inline:
            end = src.find(">", b)
            body = src[a:b]
            if end < 0 or not body.strip() or tag == "script" and "currentScript" in body:
                continue
            lang = "css" if tag == "style" else "js"
            matched = next((f["name"] for f in assets if f["lang"] == lang and f["name"] not in tags.links
                            and f["text"].strip() == body.strip()), None)
            if matched:
                # The answer repeated a whole existing file inline. Run that source exactly once.
                tags.links[matched] = _tag(matched, lang)
                changes.append((start, end + 1, tags.links[matched]))
                continue
            if len(files) + len(added) >= code.MAX_FILES:
                break
            name = code.DEFAULT_NAME[lang]
            n = 1
            while name in occupied:
                n += 1
                name = f"{'style' if lang == 'css' else 'script'}-{n}.{lang}"
            occupied.add(name)
            added.append({"name": name, "lang": lang, "text": body})
            changes.append((start, end + 1, _tag(name, lang)))
    # Explicitly link standalone fences too. Preserve a revision's original defer and query
    # string. Don't promote test helpers, modules, or arbitrary extra repository scripts.
    for lang in ("css", "js"):
        siblings = [f for f in assets if f["lang"] == lang and f["name"] not in tags.links]
        if previous:
            order = {name: i for i, name in enumerate(previous.links)}
            siblings.sort(key=lambda f: order.get(f["name"], len(order)))
        insert = []
        for f in siblings:
            name = f["name"]
            if not f["text"].strip():
                continue
            prior = previous.links.get(name) if previous else None
            if prior:
                insert.append(prior)
            elif (name not in old and len(siblings) == 1 and "/" not in name
                  and not name.endswith((".mjs", ".test.js", ".spec.js"))
                  and not re.search(r"(?m)^\s*(?:export|import)\s", f["text"])):
                insert.append(_tag(name, lang))
        if insert:
            pos = tags.ends.get("head", tags.head) if lang == "css" else tags.ends.get("body", tags.ends.get("html", len(src)))
            changes.append((pos, pos, "\n".join(insert) + "\n"))
    if not changes:
        return files
    for start, end, replacement in sorted(changes, reverse=True):
        src = src[:start] + replacement + src[end:]
    out = [{**f, "text": src} if f is page else f for f in files] + added
    if len(src) > code.MAX_FILE or sum(len(f["text"]) for f in out) > code.MAX_TOTAL:
        return files
    return out


def protect_hidden(files: list[dict]) -> list[dict]:
    """Keep an explicitly hidden screen out of view until the generated script opens it.

    A plain display:grid on an overlay wins over the browser's default hidden
    style. Repair only a matching, simple panel rule on a freshly authored page.
    Never add a stylesheet just to the preview, or override a custom hidden state.
    """
    pages = [f for f in files if f["lang"] == "html"]
    if len(pages) != 1 or "/" in pages[0]["name"] or "hidden" not in pages[0]["text"].lower():
        return files
    page = pages[0]
    src = page["text"]
    try:
        tags = _Page(src)
    except (AssertionError, ValueError):
        return files
    if tags.unsafe or tags.pending or tags.skip or not tags.hidden_panels or not tags.has_script:
        return files
    scripts = [src[a:b] for tag, _, a, b in tags.inline if tag == "script"]
    sheets = [(page, b, src[a:b]) for tag, _, a, b in tags.inline if tag == "style"]
    for f in files:
        link = tags.links.get(f["name"])
        if not link:
            continue
        if f["lang"] == "js":
            scripts.append(f["text"])
        if f["lang"] == "css":
            if re.search(r"\b(?:integrity|alternate|media|disabled)\b", link, re.I):
                return files
            sheets.append((f, len(f["text"]), f["text"]))
    if not any(re.search(r"""\.hidden\s*=(?!=)|\.(?:toggle|remove|set)Attribute\(\s*['"]hidden['"]""", js)
               for js in scripts) or any(re.search(r"\[\s*hidden\b", css, re.I) for _, _, css in sheets):
        return files
    for target, at, css in sheets:
        panels = set()
        css = re.sub(r"/\*.*?(?:\*/|\Z)", "", css, flags=re.S)
        for selector, body in re.findall(r"(?:\A|(?<=\}))\s*([.#][A-Za-z_][\w-]{0,79})\s*\{([^{}]*)\}", css, re.ASCII):
            if (selector in tags.hidden_panels
                    and re.search(r"(?:^|;)\s*position\s*:\s*(?:fixed|absolute)\s*(?:;|$)", body, re.I)
                    and re.search(r"(?:^|;)\s*display\s*:\s*(?:grid|flex|block)\s*(?:;|$)", body, re.I)):
                panels.add(selector)
        if panels:
            selectors = ", ".join(s + '[hidden]:not([hidden="until-found" i])' for s in sorted(panels))
            rule = "\n" + selectors + " { display: none !important; }\n"
            text = target["text"]
            if len(text) + len(rule) <= code.MAX_FILE and sum(len(f["text"]) for f in files) + len(rule) <= code.MAX_TOTAL:
                return [{**f, "text": text[:at] + rule + text[at:]} if f is target else f for f in files]
    return files


def _tag(name, lang):
    return f'<link rel="stylesheet" href="{name}">' if lang == "css" else f'<script src="{name}"></script>'
