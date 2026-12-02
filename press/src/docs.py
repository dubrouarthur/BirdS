"""Press documents: the Markdown texts of press/ as print-ready HTML pages (then PDF with pdf.js).

    .venv/bin/python press/src/docs.py <out folder>      # writes <out>/<name>.html for every document below

The press/*.md files are drafts: they keep the « [À compléter : …] » placeholders for what the owner still has to
provide. Everything public (the PDFs, the Markdown in the ZIP) is built from public(md), which drops every line, table
row or section that still holds a placeholder: a journalist never receives an unfinished line.
press/interne/ (the spokesperson guide) is never built, linked or zipped.

No dependency: the texts use a small Markdown subset (headings, paragraphs, bold, italic, lists, quotes, tables,
rules), converted here. The pages use Bird's design system (Plus Jakarta Sans + DM Sans, self-hosted from
site/assets/fonts, ink #0D0D10, cobalt #1D4ED8) and Bird's own mark (site/assets/mark.svg).
"""

from __future__ import annotations

import html
import re
import sys
from pathlib import Path

PRESS = Path(__file__).resolve().parents[1]
ROOT = PRESS.parent
FONTS = (ROOT / "site" / "assets" / "fonts").as_uri()
MARK = (ROOT / "site" / "assets" / "mark.svg").read_text(encoding="utf-8")
MARK = re.sub(r"<title>.*?</title>", "", MARK).replace('role="img" aria-label="Bird"', 'aria-hidden="true"')

DOCS = {  # file -> (lang, label in the page header)
    "communique-01-petit-modele-francais-fr.md": ("fr", "Communiqué de presse"),
    "release-01-small-french-model-en.md": ("en", "Press release"),
    "fiche-produit-fr.md": ("fr", "Fiche produit"),
    "fact-sheet-en.md": ("en", "Fact sheet"),
    "messages-cles-faq-fr.md": ("fr", "Messages clés et questions fréquentes"),
    "key-messages-faq-en.md": ("en", "Key messages and FAQ"),
}
PLACEHOLDER = re.compile(r"\[(?:À compléter|To be completed)[^\]]*\]")


def public(md: str) -> str:
    """The press-facing text: placeholders removed with the line, row or section they would leave unfinished."""
    out: list[str] = []
    for line in md.split("\n"):
        if not PLACEHOLDER.search(line):
            out.append(line)
            continue
        rest = PLACEHOLDER.sub("", line)
        rest = re.sub(r"(\s*·\s*)+$", "", rest.rstrip()).rstrip()
        core = re.sub(r"^(- |\| )", "", rest).strip(" |")
        if not core or core.endswith(":") or rest.startswith("|"):
            continue  # nothing left but a label: drop the whole line or row
        out.append(rest)
    text = "\n".join(out)
    # a heading left with no content under it (e.g. « Contact presse ») goes too
    text = re.sub(r"^#{2,} [^\n]+\n+(?=#{1,2} |\Z)", "", text, flags=re.M)
    text = re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"
    assert not PLACEHOLDER.search(text)
    return text


def typo(s: str, lang: str) -> str:
    """French typography on plain text: no-break spaces before : ; ! ? » and after «. English text is unchanged."""
    if lang != "fr":
        return s
    s = re.sub(r" ([;!?])", "\u202f\\1", s)
    s = re.sub(r" ([:»])", "\u00a0\\1", s)
    return s.replace("« ", "«\u00a0")


def inline(s: str) -> str:
    s = html.escape(s, quote=False)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", s)
    s = re.sub(r"`(.+?)`", r"<code>\1</code>", s)
    s = re.sub(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", r'<a href="mailto:\g<0>">\g<0></a>', s)  # the press contact, clickable
    # French typography: thin no-break space before ; ! ?, no-break space before : and inside « », in numbers and units
    s = re.sub(r" ([;!?])", "\u202f\\1", s)
    s = re.sub(r" ([:»])", "\u00a0\\1", s)
    s = s.replace("« ", "«\u00a0")
    s = re.sub(r"(\d) (\d{3})\b", "\\1\u202f\\2", s)
    s = re.sub(r"(\d) (Wh|mL|L|h|%|fois|milliards|times|billion|tokens)\b", "\\1\u00a0\\2", s)
    return s


def md_to_html(md: str) -> str:
    out: list[str] = []
    lines = md.strip("\n").split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        if line.startswith("#"):
            level = len(line) - len(line.lstrip("#"))
            out.append(f"<h{level}>{inline(line[level:].strip())}</h{level}>")
            i += 1
        elif line.strip() == "---":
            out.append("<hr>")
            i += 1
        elif line.startswith(">"):
            block = []
            while i < len(lines) and lines[i].startswith(">"):
                block.append(lines[i][1:].strip())
                i += 1
            paras = [p for p in "\n".join(block).split("\n\n") if p.strip()]
            body = "".join(f"<p>{inline(' '.join(p.split()))}</p>" for p in paras[:-1] or paras)
            foot = f"<footer>{inline(paras[-1])}</footer>" if len(paras) > 1 else ""
            out.append(f"<blockquote>{body}{foot}</blockquote>")
        elif line.startswith("- "):
            items = []
            while i < len(lines) and lines[i].startswith("- "):
                items.append(f"<li>{inline(lines[i][2:])}</li>")
                i += 1
            out.append("<ul>" + "".join(items) + "</ul>")
        elif line.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            head, body = rows[0], [r for r in rows[2:]]
            thead = "" if not any(head) else "<thead><tr>" + "".join(f"<th>{inline(c)}</th>" for c in head) + "</tr></thead>"
            tbody = "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in body)
            out.append(f"<table>{thead}<tbody>{tbody}</tbody></table>")
        else:
            para = []
            while i < len(lines) and lines[i].strip() and not re.match(r"(#|>|- |\||---$)", lines[i]):
                para.append(lines[i].strip())
                i += 1
            out.append(f"<p>{inline(' '.join(para))}</p>")
    return "\n".join(out)


CSS = """
@font-face{font-family:"Plus Jakarta Sans";font-weight:200 800;src:url("FONTS/plus-jakarta-sans-latin-wght-normal.woff2") format("woff2")}
@font-face{font-family:"Plus Jakarta Sans";font-weight:200 800;src:url("FONTS/plus-jakarta-sans-latin-ext-wght-normal.woff2") format("woff2");unicode-range:U+0100-02BA,U+1E00-1EFF,U+2020,U+20A0-20C0,U+2113}
@font-face{font-family:"DM Sans";font-weight:100 1000;src:url("FONTS/dm-sans-latin-wght-normal.woff2") format("woff2")}
@font-face{font-family:"DM Sans";font-weight:100 1000;src:url("FONTS/dm-sans-latin-ext-wght-normal.woff2") format("woff2");unicode-range:U+0100-02BA,U+1E00-1EFF,U+2020,U+20A0-20C0,U+2113}
@page{size:A4;margin:18mm 20mm 20mm}
*{box-sizing:border-box}
html{-webkit-print-color-adjust:exact;print-color-adjust:exact}
body{margin:0;font:10pt/1.5 "DM Sans",system-ui,sans-serif;color:#0D0D10;background:#fff;font-variant-numeric:tabular-nums;hyphens:auto}
.top{display:flex;align-items:center;justify-content:space-between;padding-bottom:9mm;margin-bottom:8mm;border-bottom:1px solid #E4E4E7}
.brand{display:flex;align-items:center;gap:8px;font:700 15pt "Plus Jakarta Sans",sans-serif;letter-spacing:-.02em}
.brand svg{width:26px;height:auto}
.kind{font-size:8.5pt;color:#52525B;letter-spacing:.01em}
h1{font:700 20pt/1.2 "Plus Jakarta Sans",sans-serif;letter-spacing:-.025em;margin:2mm 0 5mm;text-wrap:balance}
h2{font:600 12pt/1.3 "Plus Jakarta Sans",sans-serif;letter-spacing:-.015em;margin:7mm 0 2mm;break-after:avoid}
p{margin:0 0 3mm;text-wrap:pretty}
p:first-of-type strong:only-child{font-weight:500;color:#52525B;font-size:9pt}
h1+p em{display:block;font-size:11.5pt;line-height:1.5;color:#0D0D10;font-style:normal}
h1+p{margin-bottom:6mm;padding-bottom:6mm;border-bottom:1px solid #E4E4E7}
blockquote{margin:6mm 0;padding:5mm 0;border-top:1px solid #E4E4E7;border-bottom:1px solid #E4E4E7;break-inside:avoid}
blockquote p{font:500 12pt/1.45 "Plus Jakarta Sans",sans-serif;letter-spacing:-.01em;margin:0}
blockquote footer{margin-top:3mm;font-size:9pt;color:#52525B}
hr{border:0;border-top:1px solid #E4E4E7;margin:8mm 0 2mm}
ul{margin:0 0 3mm;padding-left:5mm}
li{margin:0 0 1.5mm}
table{width:100%;border-collapse:collapse;margin:2mm 0 4mm;font-size:9.5pt}
tr{break-inside:avoid}
.fiche table{break-inside:avoid}
th,td{text-align:left;vertical-align:top;padding:2mm 3mm 2mm 0;border-bottom:1px solid #E4E4E7}
th{font-weight:600}
td:first-child{white-space:nowrap;color:#52525B;width:30%}
tr:has(>td:nth-child(3))>td,tr:has(>th:nth-child(3))>th{white-space:normal;width:33%;color:inherit}
table:has(td:nth-child(3)){table-layout:fixed;font-size:9pt}
a{color:#1D4ED8}
.fiche body{font-size:9pt;line-height:1.4}
.fiche .top{padding-bottom:5mm;margin-bottom:5mm}
.fiche main{columns:2;column-gap:9mm}
.fiche main>p:first-child,.fiche h1,.fiche h1+p{column-span:all}
.fiche h1{font-size:17pt;margin:1mm 0 2mm}
.fiche h1+p{margin-bottom:4mm;padding-bottom:4mm}
.fiche h2{font-size:10.5pt;margin:4mm 0 1.5mm}
.fiche h2:first-of-type{margin-top:0}
.fiche p{margin-bottom:2mm}
.fiche p:has(>strong:only-child){break-after:avoid;margin:2.5mm 0 1mm}
.fiche p:has(>strong:only-child)+ul{break-before:avoid}
.fiche ul{padding-left:4mm;margin-bottom:2mm}
.fiche li{margin-bottom:.8mm}
.fiche table{font-size:8.3pt;margin:1mm 0 2mm}
.fiche td{padding:1.2mm 2mm 1.2mm 0}
.fiche td:first-child{white-space:normal;width:28%}
.foot{margin-top:3mm;padding-top:3mm;border-top:1px solid #E4E4E7;font-size:7.6pt;line-height:1.4;color:#3F3F46;columns:2;column-gap:9mm}
.foot h2{font-size:9pt;margin:0 0 1mm}
.foot ul{margin:0;padding-left:4mm}
.foot li{margin-bottom:.6mm}
"""


def page(md: str, lang: str, kind: str) -> str:
    fiche = "fiche" if kind in ("Fiche produit", "Fact sheet") else ""
    title = re.search(r"^# (.+)$", md, re.M).group(1)
    body, foot = md, ""
    cut = re.search(r"^## (Contact presse|Press contact)$", md, re.M)
    if fiche and cut:  # one page: the press contact, once filled in, in a full-width band under the two columns
        body, foot = md[: cut.start()], f'<section class="foot">{md_to_html(md[cut.start():])}</section>'
    return (
        f'<!doctype html><html lang="{lang}" class="{fiche}"><head><meta charset="utf-8">'
        f"<title>{html.escape(title)}</title><style>{CSS.replace('FONTS', FONTS)}</style></head>"
        f'<body><header class="top"><span class="brand">{MARK}Bird</span><span class="kind">{kind} · askbird.io</span></header>'
        f"<main>{md_to_html(body)}</main>{foot}</body></html>"
    )


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for name, (lang, kind) in DOCS.items():
        md = public((PRESS / name).read_text(encoding="utf-8"))
        (out / name.replace(".md", ".html")).write_text(page(md, lang, kind), encoding="utf-8")
        print(out / name.replace(".md", ".html"))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
