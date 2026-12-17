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
    entry = path.rsplit("/", 1)[-1].lower() in ("index.html", "index.htm")
    if text and not _ONLY_DECLARATION.fullmatch(text) and not continuation and (text.startswith("#!") or (entry and not re.search(r"<[a-zA-Z!]", text))):
        return ("No change saved. This is a marker, not a page: it has no HTML. Do not send it again. Send the real "
                "page now in content, starting with <!doctype html> and holding its visible content. A first real "
                "version of under 120 lines is fine: extend it afterwards with project_edit, or project_write "
                "with append.")
    if text and not _ONLY_DECLARATION.fullmatch(text):
        return ""
    return ("No change saved. The HTML body is missing. Send the whole page in one content parameter, "
            "including visible content. For a long page write a short working version first, then extend "
            "it. Do not retry the same patch.")


_MARKUP_EXT = (".html", ".htm", ".svg", ".xml")
_CODE_EXT = (".js", ".mjs", ".cjs", ".css", ".ts", ".jsx", ".tsx", ".json")
_RAW_TAG = re.compile(r"<[a-zA-Z!/?]")
_ESCAPED_TAG = re.compile(r"&lt;[a-zA-Z!/?][^<>]{0,400}?&gt;", re.S)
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
