"""The page a small model wrote, made whole: what a browser silently guesses, written down once so that the preview,
the downloaded files and a phone read the same page.

Measured on the real pages of the live code evaluation (docs/measures/code-eval-2026-11-28-*.json,
``scripts/bench_canvas_quality.py``): two of nine pages had no ``<meta name="viewport">`` (a phone shows them at
980 px, zoomed out), and a page cut by the length limit can end inside a ``<style>``, a ``<script>`` or a comment,
which then swallows the rest of the page. Each fix is technical, never content: the page's own words, classes and
scripts are left as they are, and every fix is named (``repairs``).

- no ``<!doctype html>``: added (quirks mode otherwise: boxes, tables and fonts sized differently);
- ``<html>`` without ``lang``: the conversation's language (screen readers, hyphenation);
- no ``<meta charset>`` / no viewport: added at the top of ``<head>``;
- a fragment (no ``<html>``, ``<head>`` or ``<body>``): put in a whole page, its first heading as the title;
- a comment, ``<style>``, ``<script>`` or ``<textarea>`` left open, a missing ``</body>`` / ``</html>``: closed.

Idempotent and pure; nothing here runs the code.
"""

from __future__ import annotations

import html as _html
import re

_DOCTYPE = re.compile(r"^\s*(?:<!--.*?-->\s*)*<!doctype\s", re.I | re.S)
_HTML_OPEN = re.compile(r"<html\b[^>]*>", re.I)
_HEAD_OPEN = re.compile(r"<head\b[^>]*>", re.I)
_CHARSET = re.compile(r"<meta\b[^>]*\bcharset\s*=", re.I)
_VIEWPORT = re.compile(r"<meta\b[^>]*\bname\s*=\s*[\"']?viewport\b", re.I)
_RAW = ("script", "style", "textarea")
_ONLY_DECLARATION = re.compile(
    r"(?:<|&lt;)?!?\s*doctype(?:\s+html(?:\s+(?:public|system)\b[^<>\n]*)?)?\s*(?:>|&gt;)?", re.I
)


# A missing first chunk can leave a script tail (including SVG templates and
# closing tags) in place of the entry page. Plain text and HTML fragments are OK.
_SCRIPT_START = re.compile(r"^(?:[})]|(?:async\s+)?function\s+[\w$]+\s*\(|(?:const|let|var)\s+[\w$]+\s*=)")
_SCRIPT_LINE = re.compile(r"(?m)^[ \t]*(?:function\s+[\w$]+\s*\(|(?:const|let|var)\s+[\w$]+\s*=|return\s+[^;]+;)")


def incomplete_html(path: str, content: str | bytes, *, continuation: bool = False) -> str:
    """Block lost file bodies before saving, without trying to reconstruct missing HTML.

    Fragments, compact apps and partial writes remain legal. A DOCTYPE alone
    (even when its leading '<!' disappeared) cannot stand in for the page.
    """
    if not path.lower().endswith((".html", ".htm")):
        return ""
    text = content.decode("utf-8", "replace") if isinstance(content, bytes) else content
    text = text.lstrip("\ufeff").strip()
    if (not continuation and path.rsplit("/", 1)[-1].lower() in ("index.html", "index.htm")
            and _SCRIPT_START.match(text) and (_SCRIPT_LINE.search(text) or "</script>" in text.lower())):
        return ("No change saved. This starts inside JavaScript, not at the start of the page. "
                "Keep the existing version. Write a short index.html with visible HTML and a relative "
                "script tag first. Write the JavaScript separately to script.js. Do not delete the page.")
    # A marker in place of the page (« #!/usr/bin/env html », « # placeholder »): a shebang is never HTML, and an
    # entry page without a single tag is not a page. Said at once, with what to send, instead of being saved and
    # then rewritten identically until the work stops.
    # Real code, under a shebang or not, is named as code below (``wrong_kind``'s NOT_HTML: « write this code to
    # script.js »), never as a marker to drop (review 17/12/2026: the 3D game's script behind « #!/usr/bin/env node »).
    entry = path.rsplit("/", 1)[-1].lower() in ("index.html", "index.htm")
    rest = text.partition("\n")[2] if text.startswith("#!") else text
    code = bool(rest.strip()) and wrong_kind(path, rest)[0] == "not_html"
    if text and not _ONLY_DECLARATION.fullmatch(text) and not continuation and not code and (text.startswith("#!") or (entry and not re.search(r"<[a-zA-Z!]", text))):  # fmt: skip
        return ("No change saved. This is a marker, not a page: it has no HTML. Do not send it again. Send the real "
                "page now in content, starting with <!doctype html> and holding its visible content. A first real "
                "version of under 120 lines is fine: extend it afterwards with project_edit, or project_write "
                "with append.")
    if text and not _ONLY_DECLARATION.fullmatch(text):
        return ""
    return ("No change saved. The HTML body is missing. Send the whole page in one content parameter, "
            "including visible content. For a long page write a short working version first, then extend "
            "it. Do not retry the same patch.")


# ---------------------------------------------------------------- a file of the wrong kind
#
# Production, 17/12/2026 (« mini jeu 3D »): index.html held the game's JavaScript, with the markup of its template
# strings entity-escaped; the preview showed the source as text. The name says what a file is for the preview, the
# check and the download, so the content has to agree with it. Structure only: where the first tag is and what the
# lines before it look like. Same rule as ``notPage`` in birds/web/static/canvas-code.js.

_TAG = re.compile(r"<(?:!doctype\b|!--|/?[a-z][a-z0-9-]*(?=[\s/>]))", re.I)
_LEAD_COMMENTS = re.compile(r"^(?:\s*<!--.*?-->)*\s*", re.S)
_SURE = re.compile(r"(?:#!|import\s*[\w$*{\"']|export\s+(?:default|const|let|var|function|class|\{|\*)|[\"']use strict[\"'])")
_CODE = re.compile(
    r"(?://|/\*|\*|(?:const|let|var)\s+[\w$\[{]|(?:async\s+)?function\b|class\s+[\w$]+|"
    r"[(!]\s*(?:async\s*)?(?:function\b|\([^)]*\)\s*=>)|@(?:import|media|charset|font-face|keyframes)\b)|"
    r"(?![{][{%#]).*(?:[;{]|(?:^|[^%}])\})\s*$"
)
_ENTITY_END = re.compile(r"&#?\w+;\s*$")  # « Bonjour&nbsp; »: text, not a statement
_PAGE_START = re.compile(r"<(?:!doctype\b|html\b|head\b|body\b)", re.I)
_STATIC_MODULE = re.compile(
    r"(?:^|[\n;}])[ \t]*(?:import\s*(?:\"\"|[\w$]+\s*(?:,|from\b)|\*\s*as\b|\{)|"
    r"export\s*(?:default\b|const\b|let\b|var\b|function\b|class\b|async\b|\{|\*))"
)
_JS_NOISE = re.compile(
    r"/\*.*?\*/|//[^\n]*|`(?:\\.|[^`\\])*`|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'", re.S
)

_CSS_START = re.compile(r"\s*(?:@(?:import|media|charset|font-face|keyframes)\b|[.#\w:*\[][^{}<>;=()]*\{)")

NOT_HTML = ("No change saved. {path} would hold {what}, not HTML: a page starts with markup. Write {path} as a "
            "short page (<!doctype html>, the visible elements, <link rel=\"stylesheet\" href=\"style.css\"> and "
            "<script type=\"module\" src=\"script.js\"></script>), and write this code to script.js (styles to "
            "style.css) with a separate project_write.")
ENTITY_ESCAPED = ("No change saved. The content of {path} is entity-escaped (&lt; and &gt; where the markup needs "
                  "real < and >): a browser would show the source as text. Send the same content with real < and > "
                  "characters.")
IS_HTML = ("No change saved. {path} would hold an HTML page, not {kind}. Write the page to index.html and only the "
           "{kind} to {path}, without <script> or <style> tags around it.")


def uses_modules(js: str) -> bool:
    """A static ``import`` or an ``export``: a classic ``<script>`` holding it is a SyntaxError (canvas-code.js)."""
    return bool(_STATIC_MODULE.search(_JS_NOISE.sub(lambda m: "" if m.group(0)[0] == "/" else '""', str(js or ""))))


def _script_lead(text: str) -> bool:
    """True when the text before the first tag reads as a script or a stylesheet (lines of code, no markup)."""
    src = _LEAD_COMMENTS.sub("", text.lstrip("\ufeff"), count=1)
    m = _TAG.search(src)
    if m and m.start() == 0:
        return False
    lines = [ln.strip() for ln in (src[: m.start()] if m else src).split("\n") if ln.strip()][:60]
    if not lines:
        return False
    if _SURE.match(lines[0]):
        return True
    code = sum(1 for ln in lines if _SURE.match(ln) or (_CODE.match(ln) and not _ENTITY_END.search(ln)))
    return code * 2 >= len(lines) and code >= (3 if m else 1)


PLACEHOLDER = ("No change saved. This is a placeholder, not the content of {path}. Do not create a file to fill "
               "later: send its real content now in content. A first real part of under 120 lines is fine: extend "
               "it afterwards with project_edit, or with project_write and \"append\": true.")  # fmt: skip
_HOLDER = re.compile(r"(?i)(?:placeholder|todo|tbd|tbc|stub|\.\.\.|…|[àa]\s+compl[ée]ter)\s*\d*\s*(?:removed|here|ici)?")
_COMMENT_MARKS = re.compile(r"[#/*<>!\-\s]+")


def placeholder_only(path: str, content: str | bytes) -> str:
    """Why a page, a style sheet or a script must not be saved (it holds a marker alone: « PLACEHOLDER2 »,
    « // TODO », « # placeholder removed »), or ''. A file created to be filled later costs a write, then edits
    that fail on a text nobody remembers; the first write of a file is real content."""
    if not path.lower().endswith((".html", ".htm", ".css", ".js", ".mjs")):
        return ""
    text = _text(content)
    if len(text) > 200:
        return ""
    bare = _COMMENT_MARKS.sub(" ", text).strip()
    return PLACEHOLDER.format(path=path) if _HOLDER.fullmatch(bare) else ""


def wrong_kind(path: str, content: str | bytes) -> tuple[str, str]:
    """(kind, what to tell the model) when the WHOLE text of a file is not what its name says, else ("", "").

    ``not_html``: an .html file that is a script or a stylesheet; ``entity_escaped``: an .html file whose markup is
    written with ``&lt;`` / ``&gt;`` and has no real tag; ``is_html``: a .js / .css file that is an HTML page.
    A short text without a tag, text before the markup and a page that shows ``&lt;`` inside real markup are legal.
    """
    low = path.lower()
    text = content.decode("utf-8", "replace") if isinstance(content, bytes) else str(content or "")
    body = _LEAD_COMMENTS.sub("", text.lstrip("\ufeff"), count=1)
    if low.endswith((".js", ".mjs", ".css")):
        kind = "CSS" if low.endswith(".css") else "JavaScript"
        if _PAGE_START.match(body) or re.match(r"<style\b" if kind == "CSS" else r"<script\b", body, re.I):
            return "is_html", IS_HTML.format(path=path, kind=kind)
        return "", ""
    if not low.endswith((".html", ".htm")) or not body.strip():
        return "", ""
    if not _TAG.search(body) and "&lt;" in body and _TAG.match(_html.unescape(body).lstrip()):
        return "entity_escaped", ENTITY_ESCAPED.format(path=path)
    if _script_lead(text):
        what = "CSS" if _CSS_START.match(body) else "JavaScript"
        return "not_html", NOT_HTML.format(path=path, what=what)
    return "", ""


PAGE_CLOSED = ("No change saved. {path} already ends with its closing tags: nothing can be appended after them. To "
               "add to the page, use project_edit to insert before </body>. JavaScript goes to script.js and styles "
               "to style.css, each with its own project_write.")
APPEND_CODE = ("No change saved. This part is {what}, and {path} has no open <script> or <style> at its end: appended "
               "there it would show as text on the page. Write it to {file} with a separate project_write (append "
               "only continues the SAME file).")


def open_raw(text: str) -> str:
    """The raw-text element (``script``, ``style``…) or ``comment`` the text ends inside, else ""."""
    from html.parser import HTMLParser

    class Seen(HTMLParser):
        last = ""

        def handle_starttag(self, tag, attrs):
            self.last = tag

    p = Seen(convert_charrefs=False)
    try:
        p.feed(text)
    except Exception:  # noqa: BLE001 - a text the parser cannot read: fall back on the tag count
        return next((t for t in _RAW if _unclosed(text, t)), "")
    if p.cdata_elem:
        return p.cdata_elem
    if p.last == "textarea" and _unclosed(text, "textarea"):
        return "textarea"
    return "comment" if text.rfind("<!--") > text.rfind("-->") else ""


def bad_append(path: str, old: str | bytes, part: str | bytes) -> tuple[str, str]:
    """(kind, what to tell the model) when ``part`` cannot continue the page ``old``, else ("", ""): the page is
    already closed, or the part is a script or a stylesheet and nothing is open to receive it, or the whole result
    is not a page (``wrong_kind``). A part that continues an open ``<script>`` / ``<style>`` and markup added to an
    unfinished page are the normal way to write a long file."""
    if not path.lower().endswith((".html", ".htm")):
        return wrong_kind(path, _text(old) + "\n" + _text(part)) if _text(old).strip() else ("", "")
    before, more = _text(old), _text(part)
    if not before.strip() or not more.strip():
        return "", ""
    inside = open_raw(before)
    if not inside:
        if re.search(r"</(?:html|body)\s*>\s*$", before, re.I):
            return "page_closed", PAGE_CLOSED.format(path=path)
        if _script_lead(more):
            css = bool(_CSS_START.match(more))
            return "not_html", APPEND_CODE.format(path=path, what="CSS" if css else "JavaScript",
                                                  file="style.css" if css else "script.js")
    return wrong_kind(path, before + "\n" + more)


def _text(content: str | bytes) -> str:
    return content.decode("utf-8", "replace") if isinstance(content, bytes) else str(content or "")


_MARKUP_EXT = (".html", ".htm", ".svg", ".xml")
_CODE_EXT = (".js", ".mjs", ".cjs", ".css", ".ts", ".jsx", ".tsx", ".json")
_RAW_TAG = re.compile(r"<[a-zA-Z!/?]")
# a tag written « &lt;div …&gt; » or only half escaped, « &lt;div …> » (live 17/12/2026: the hosted 35B escapes the « < »
# of a page it sends and nothing else; the page was refused as « a marker » five times in a row)
_ESCAPED_TAG = re.compile(r"&lt;[a-zA-Z!/?][^<>]{0,400}?(?:&gt;|>)", re.S)
_ENTITY = re.compile(r"&(?:lt|gt|amp|quot|apos|#39|#x27|#34|#x22);")


def decode_entities(path: str, text: str) -> tuple[str, bool]:
    """A source file that arrives wholly entity-escaped (« &lt;!doctype html&gt; », « =&gt; », « &amp;&amp; »)
    is decoded once, so the page is saved as a page instead of being shown as text or refused in a loop.

    Only the unambiguous case: a markup file with escaped tags and not one raw tag, or a code file with several
    entities and no raw « < », « > » or bare « & ». A real page that shows escaped code inside its markup has raw
    tags and is left exactly as written.
    """
    low = path.lower()
    if not text or "&" not in text:
        return text, False
    if low.endswith(_MARKUP_EXT):
        if _RAW_TAG.search(text) or not (_ESCAPED_TAG.search(text) or "&amp;lt;" in text):
            return text, False
    elif low.endswith(_CODE_EXT):
        rest = _ENTITY.sub("", text)
        if len(_ENTITY.findall(text)) < 3 or "<" in rest or ">" in rest or "&" in rest:
            return text, False
    else:
        return text, False
    out = _html.unescape(text)
    # written through two layers (« &amp;lt;html&amp;gt; »): one more pass, never more
    if low.endswith(_MARKUP_EXT) and not _RAW_TAG.search(out) and _ESCAPED_TAG.search(out):
        out = _html.unescape(out)
    return out, out != text


def decode_edits(path: str, before: str, edits: object) -> tuple[object, bool]:
    """The edits of a markup or code file whose quotes arrive entity-escaped, decoded: an ``old`` that is not in the
    file as sent but is once decoded (the model escapes what it sends: its ``new`` is decoded with it), and a ``new``
    made of escaped tags with no raw tag, unless the text it replaces is itself escaped code the page shows. Anything
    else, and any other shape, is returned as it came."""
    if not isinstance(edits, list) or not path.lower().endswith(_MARKUP_EXT + _CODE_EXT):
        return edits, False
    out, changed = [], False
    for e in edits:
        if not isinstance(e, dict) or not isinstance(e.get("old"), str) or not isinstance(e.get("new"), str):
            out.append(e)
            continue
        old, new = e["old"], e["new"]
        plain = _html.unescape(old)
        if old and old not in before and plain != old and plain in before:
            old, new = plain, _html.unescape(new)
        elif "&lt;" not in old and path.lower().endswith(_MARKUP_EXT):
            new = decode_entities(path, new)[0]
        if (old, new) != (e["old"], e["new"]):
            changed = True
            e = {**e, "old": old, "new": new}
        out.append(e)
    return (out, True) if changed else (edits, False)


def _lang_attr(tag: str) -> bool:
    return bool(re.search(r"\blang\s*=", tag, re.I))


def _unclosed(text: str, tag: str) -> bool:
    """True when the last ``<tag>`` has no ``</tag>`` after it (its content would run to the end of the page)."""
    opens = [m.end() for m in re.finditer(rf"<{tag}\b[^>]*>", text, re.I)]
    if not opens:
        return False
    return re.search(rf"</{tag}\s*>", text[opens[-1] :], re.I) is None


def _title_of(text: str) -> str:
    m = re.search(r"<h1\b[^>]*>(.*?)</h1\s*>", text, re.I | re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", m.group(1))).strip()[:80] if m else ""


def tidy_html(text: str, lang: str = "fr") -> tuple[str, list[str]]:
    """The page with what is missing added and what is left open closed; the list says what was done."""
    src = str(text or "")
    if not src.strip():
        return src, []
    notes: list[str] = []
    lg = "en" if lang == "en" else "fr"
    s = src
    # what is left open first: an open comment or <style> would hide what is added at the end
    if s.rfind("<!--") > s.rfind("-->"):
        s = s.rstrip() + " -->\n"
        notes.append("unclosed comment closed")
    for tag in _RAW:
        if _unclosed(s, tag):
            s = s.rstrip() + f"\n</{tag}>\n"
            notes.append(f"unclosed <{tag}> closed")
    whole = bool(_HTML_OPEN.search(s) or _HEAD_OPEN.search(s) or re.search(r"<body\b", s, re.I))
    if not whole:
        title = _title_of(s)
        s = (f'<!doctype html>\n<html lang="{lg}">\n<head>\n<meta charset="utf-8">\n'
             f'<meta name="viewport" content="width=device-width, initial-scale=1">\n'
             f"<title>{_html.escape(title)}</title>\n</head>\n<body>\n{s.strip()}\n</body>\n</html>\n")  # fmt: skip
        notes.append("fragment put in a whole page")
        return s, notes
    if not _DOCTYPE.match(s):
        s = "<!doctype html>\n" + s.lstrip()
        notes.append("doctype added")
    m = _HTML_OPEN.search(s)
    if m and not _lang_attr(m.group(0)):
        tag = m.group(0)[:-1].rstrip("/ ") + f' lang="{lg}">'
        s = s[: m.start()] + tag + s[m.end() :]
        notes.append("lang added")
    head_end = re.search(r"</head\s*>", s, re.I)
    head = s[: head_end.start()] if head_end else s[: (re.search(r"<body\b", s, re.I) or re.search(r"$", s)).start()]
    add = []
    if not _CHARSET.search(head):
        add.append('<meta charset="utf-8">')
        notes.append("charset added")
    if not _VIEWPORT.search(head):
        add.append('<meta name="viewport" content="width=device-width, initial-scale=1">')
        notes.append("viewport added")
    if add:
        at = _HEAD_OPEN.search(s) or _HTML_OPEN.search(s)
        pos = at.end() if at else 0
        s = s[:pos] + "\n" + "\n".join(add) + s[pos:]
    if re.search(r"<body\b", s, re.I) and not re.search(r"</body\s*>", s, re.I):
        s = s.rstrip() + "\n</body>\n"
        notes.append("</body> added")
    if _HTML_OPEN.search(s) and not re.search(r"</html\s*>", s, re.I):
        s = s.rstrip() + "\n</html>\n"
        notes.append("</html> added")
    return s, notes


def tidy_files(files: list[dict], lang: str = "fr", only: set[str] | None = None) -> tuple[list[dict], list[str]]:
    """Every HTML file of a page tidied (``only``: just these names — the files a patch turn rewrote); new dicts,
    the fixes named with their file."""
    out, notes = [], []
    for f in files:
        if f.get("lang") == "html" and (only is None or f.get("name") in only):
            text, done = tidy_html(f.get("text", ""), lang)
            out.append(dict(f, text=text))
            notes += [f"{f.get('name')}: {d}" for d in done]
        else:
            out.append(dict(f))
    return out, notes
