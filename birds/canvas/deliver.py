"""« Exporte-le en .docx » on an open deliverable (the router's canvas « deliver », catalog.CANVAS_CHOICES): the file of
the version shown is handed over, nothing rewritten. The page builds it (canvas.js exportAs: its pictures, and a Word
file opened from the person's own .docx comes back patched); the harness says so in its own words, with next steps."""

from __future__ import annotations

import re

from .turn import NAMES

# the formats the page can hand each kind over in (canvas.js exportAs), the first one by default
FORMATS = {"doc": ("docx", "pdf", "md", "html"), "deck": ("pptx", "pdf", "docx", "md"), "sheet": ("xlsx", "csv")}
_FORMAT_WORDS = (("docx", r"docx|word"), ("pptx", r"pptx|power ?point"), ("xlsx", r"xlsx|excel"), ("pdf", r"pdf"),
                 ("csv", r"csv"), ("md", r"markdown|\.md"), ("html", r"html|page web|web page"))  # fmt: skip


def format_of(words: str, kind: str) -> str:
    """The format named in the words when this kind can be handed over in it, else the kind's own file."""
    allowed = FORMATS.get(kind, ("docx",))
    for fmt, rx in _FORMAT_WORDS:
        if fmt in allowed and re.search(rf"(?:\b|\.)(?:{rx})\b", words or "", re.I):
            return fmt
    return allowed[0]


def said(kind: str, fmt: str, title: str, lang: str) -> str:
    """The harness's own sentence for a deliverable handed over as a file (never the model's text)."""
    what = NAMES.get(kind, NAMES["doc"])["en" if lang == "en" else "fr"]
    name = f"« {title} »" if title and lang != "en" else f"“{title}”" if title else ""
    if fmt == "pdf":
        return (f"Here is {what} {name} as PDF: the print window opens, choose « Save as PDF »." if lang == "en" else
                f"Voici {what} {name} en PDF : la fenêtre d'impression s'ouvre, choisissez « Enregistrer en PDF ».")
    return (f"Here is {what} {name} as a .{fmt} file: the download starts, and the canvas's ⬇ button makes it again "
            f"at any time. Its content is unchanged." if lang == "en" else
            f"Voici {what} {name} en fichier .{fmt} : le téléchargement démarre, et le bouton ⬇ du canevas le refait "
            f"à tout moment. Son contenu est inchangé.").replace("  ", " ")


def chips(kind: str, fmt: str, lang: str) -> list[dict]:
    """Two or three next steps after a file was handed over: another format, then a change of the content."""
    en = lang == "en"
    names = {"docx": "Word", "pptx": "PowerPoint", "xlsx": "Excel", "pdf": "PDF", "csv": "CSV", "md": "Markdown"}
    other = next((f for f in FORMATS.get(kind, ()) if f != fmt and f in names), "")
    chips = []
    if other:
        chips.append({"label": f"Export as {names[other]}" if en else f"Exporte en {names[other]}",
                      "prompt": f"Export it as {names[other]}." if en else f"Exporte-le en {names[other]}."})
    more = {"doc": (("Add a table of contents", "Ajoute un sommaire"), ("Make it more concise", "Rends-le plus concis")),
            "deck": (("Add speaker notes", "Ajoute des notes de l'orateur"), ("Add a conclusion slide",
                                                                             "Ajoute une diapo de conclusion")),
            "sheet": (("Add a Total row", "Ajoute une ligne Total"), ("Make it a chart", "Fais-en un graphique"))}
    for e, f in more.get(kind, ()):
        chips.append({"label": e if en else f, "prompt": (e if en else f) + "."})
    return chips[:3]
