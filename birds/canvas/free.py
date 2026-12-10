"""The free canvas: decks and documents composed by a model that can (docs/CANVAS.md § 20).

The canvas was built so that a 4B model succeeds: fixed templates, a constrained text format, a few components, a
deliverable written slide by slide. A larger model (its profile in birds/harness/models.py: a long answer budget and
a large context) gets more room, while the deliverable stays valid, exportable and editable:

- documents: any structure (sections, sub-headings on three levels, callouts, tables, figures), sidebars
  (``::: aside``), exercises with their answer (``::: exercise``), sections in two columns (``{columns}``), its own
  pages (title page, contents, numbering: ``sommaire: non``) and its own style (accent colours, fonts, density) inside
  the brand's token system, longer sections and longer documents;
- decks: slides composed freely on a 12 x 6 grid of boxes (birds/canvas/grid.py: ``::: text at="1,1,6,4"
  fill=soft``), the 21 fixed layouts still there, more slides, speaker notes on every slide, its own theme variation.

The MODEL decides (the format, the plan's layouts, the style, the pages); this module only says when the larger
format is offered (``enabled``: the model's capabilities, never its name) and checks what came back (``settle``):
every colour through ``tokens.clean`` and ``tokens.resolve`` (WCAG AA, each clamp named), every grid slide through
``grid.settle`` (inside the grid, no overlap, the text fits at 12 pt at least, a fill that reads), the sidebar and
exercise of a deck turned into what a slide draws (the answer in the speaker notes). Pictures stay searches in
Bird's licensed sources (a query, never an address), with their credits; figures stay checked (figures.py).

The 4B path never reads anything here: its prompts, schemas and budgets are byte-identical
(scripts/canvas_4b_fingerprint.py, tests/test_canvas_free.py).
"""

from __future__ import annotations

import os
import re

from . import dsl, grid, tokens

FLAG = "BIRD_CANVAS_FREE"  # "0": never (the 4B format for every model), "1": always (tests, demo); else by capability
FREE_MIN_TOKENS = 6000  # a model whose generation budget reaches this …
FREE_MIN_CONTEXT = 32768  # … and whose context window reaches this writes freely
FREE_ANSWER_TOKENS = 8192  # one free generation (a whole deck or document in one pass), at most the model's own budget
FREE_BOUNDS = {"deck": (8, 30), "doc": (5, 24)}  # slides / sections of a plan (the 4B's: 6-12 and 4-8)
FREE_MAX_COUNT = 36  # a count asked for (« 30 diapositives », « 20 pages »)
FREE_WRITE_TOKENS = {"deck": 1400, "doc": 2600}  # one slide / one section (the 4B's: 460 and 900 to 1 700)
_YES = re.compile(r"^\s*(?:oui|yes|vrai|true|1|avec|with|on)\b", re.I)
_NO = re.compile(r"^\s*(?:non|no|faux|false|0|sans|without|off|aucun|aucune|none)\b", re.I)


def enabled(llm=None, spec=None) -> bool:
    """Whether the model behind ``llm`` (or ``spec``) gets the free canvas: from its capabilities in the registry
    (a long answer budget and a large context), never its name. ``BIRD_CANVAS_FREE``: 0 off, 1 on."""
    flag = os.environ.get(FLAG, "").strip()
    if flag == "0":
        return False
    if flag == "1":
        return True
    if spec is None and llm is not None:
        from birds.harness.models import spec_of

        spec = spec_of(llm)
    if spec is None:
        return False
    return spec.max_tokens >= FREE_MIN_TOKENS and spec.context_tokens >= FREE_MIN_CONTEXT


def answer_tokens(llm=None, spec=None) -> int:
    """The budget of one free generation: FREE_ANSWER_TOKENS, never more than the model's own."""
    if spec is None and llm is not None:
        from birds.harness.models import spec_of

        spec = spec_of(llm)
    own = getattr(spec, "max_tokens", 0) or FREE_ANSWER_TOKENS
    return min(FREE_ANSWER_TOKENS, own)


_GRID_HELP = {
    "fr": (
        "Composition libre d'une diapositive : écris « {grid} » après son titre, puis place chaque bloc dans une "
        "grille de 12 colonnes sur 6 lignes (sous le titre) avec at=\"colonne,ligne,largeur,hauteur\" et, si utile, "
        "fill=soft|accent|dark :\n"
        "# Un marché qui double {grid}\n"
        "::: text at=\"1,1,7,6\"\n## Pourquoi maintenant\n- point précis\n- autre point\n:::\n"
        "::: kpi at=\"8,1,5,3\" fill=soft\n<chiffre> | <ce qu'il mesure>\n:::\n"
        "::: image at=\"8,4,5,3\" query=\"<2 à 4 mots en anglais>\"\n:::\n"
        "Blocs permis dans une case : text (paragraphes, listes, ## sous-titre), callout, quote, kpi, image, chart, "
        "table. Une case par bloc, aucune case ne déborde ni n'en chevauche une autre, tout le contenu de la "
        "diapositive est dans une case ; image au moins 3x2, graphique 4x3, tableau 4x2. Les mises en page "
        "fixes ({layouts}) restent des aides, jamais une obligation : compose sur la grille les diapositives clés "
        "(un chiffre et son explication, une image et son message, des colonnes de couleur).\n"
    ),
    "en": (
        "Free slide composition: write \"{grid}\" after its title, then place each block on a grid of 12 columns by "
        "6 rows (under the title) with at=\"column,row,width,height\" and, if useful, fill=soft|accent|dark:\n"
        "# A market that doubles {grid}\n"
        "::: text at=\"1,1,7,6\"\n## Why now\n- precise point\n- another point\n:::\n"
        "::: kpi at=\"8,1,5,3\" fill=soft\n<figure> | <what it measures>\n:::\n"
        "::: image at=\"8,4,5,3\" query=\"<2 to 4 words>\"\n:::\n"
        "Blocks allowed in a box: text (paragraphs, lists, ## sub-heading), callout, quote, kpi, image, chart, "
        "table. One box per block, no box overflows or overlaps another, all of the slide's content is in a box; "
        "image at least 3x2, chart 4x3, table 4x2. The fixed layouts ({layouts}) are helpers, never a cage: compose "
        "the key slides on the grid (a figure and its meaning, a picture and its message, coloured columns).\n"
    ),
}

_STYLE_HELP = {
    "fr": ("Style (facultatif, dans l'en-tête) : theme: <bleu | foret | terracotta | nuit>, accent: <#RRGGBB>, "
           "accent2: <#RRGGBB>, police-titres: <Inter | Poppins | Source Serif 4 | Georgia | Carlito>, "
           "police-texte: <idem>, densite: <airy | normal | compact>. Bird vérifie le contraste (AA) et ajuste une "
           "couleur trop claire.\n"),
    "en": ("Style (optional, in the header): theme: <blue | forest | terracotta | night>, accent: <#RRGGBB>, "
           "accent2: <#RRGGBB>, heading font: <Inter | Poppins | Source Serif 4 | Georgia | Carlito>, body font: "
           "<same>, density: <airy | normal | compact>. Bird checks the contrast (AA) and adjusts a colour that is "
           "too light.\n"),
}

FREE_SPEC = {
    "deck": {
        "fr": (
            "[Canevas libre] Écris la présentation directement dans ta réponse, dans ce format (pas d'outil, pas de "
            "JSON) :\n---\ntitle: <titre>\nsubtitle: <sous-titre>\nimage: <2 à 4 mots en anglais pour la photo de "
            "couverture>\n---\n"
            "# <titre de diapositive>\n- point précis\nNotes : <ce que l'orateur dit, 2 à 4 phrases>\n\n"
            "Blocs : ::: kpi, ::: chart type=bar|line|pie unit=\"…\", ::: timeline, ::: steps, ::: compare, ::: cards, "
            "::: image query=\"…\", ::: callout, > citation — auteur, tableaux | a | b |.\n"
            + _GRID_HELP["fr"] + _STYLE_HELP["fr"] +
            "Règles : autant de diapositives que le sujet en demande (8 à 30, le nombre demandé s'il y en a un), une "
            "idée par diapositive, une histoire du début à la fin ; des notes de l'orateur sur chaque diapositive ; "
            "une image sur 3 à 6 diapositives quand une photo aide (la recherche se fait dans des banques sous "
            "licence libre : écris ce que la photo montre, jamais une adresse). N'invente aucun chiffre : seulement "
            "ceux de la demande ou des sources lues ; s'il en manque, écris « à compléter »."
        ),
        "en": (
            "[Free canvas] Write the deck directly in your answer, in this format (no tool, no JSON):\n---\n"
            "title: <title>\nsubtitle: <subtitle>\nimage: <2 to 4 words for the cover photo>\n---\n"
            "# <slide title>\n- precise point\nNotes: <what the speaker says, 2 to 4 sentences>\n\n"
            "Blocks: ::: kpi, ::: chart type=bar|line|pie unit=\"…\", ::: timeline, ::: steps, ::: compare, ::: cards, "
            "::: image query=\"…\", ::: callout, > quotation — author, tables | a | b |.\n"
            + _GRID_HELP["en"] + _STYLE_HELP["en"] +
            "Rules: as many slides as the subject needs (8 to 30, the number asked if there is one), one idea per "
            "slide, a story from start to end; speaker notes on every slide; a picture on 3 to 6 slides when a photo "
            "helps (searched in openly licensed libraries: write what the photo shows, never an address). Invent no "
            "figure: only those of the request or of the sources read; if some are missing, write \"to be "
            "completed\"."
        ),
    },
    "doc": {
        "fr": (
            "[Canevas libre] Écris le document directement dans ta réponse, dans ce format (pas d'outil, pas de "
            "JSON) :\n---\ntitle: <titre>\nsubtitle: <sous-titre>\n"
            "template: <cadrage | compte-rendu | rapport | proposition | procedure | lettre>\n"
            "garde: <oui | non>\nsommaire: <oui | non>\nnumerotation: <oui | non>\n---\n"
            "# <titre de section>\nParagraphes développés, listes (- point, et « 1. » pour un ordre), sous-titres "
            "(## et ###), tableaux (| a | b |), citations (> …).\n"
            "Une section en deux colonnes : « {columns} » après son titre (lettre d'information, CV).\n"
            "Blocs : ::: cle / ::: attention / ::: note (encadrés), ::: aside title=\"…\" (encart en marge : un fait, "
            "une définition, un témoignage), ::: exercise title=\"…\" (énoncé, questions en liste, puis une ligne "
            "« Corrigé : … »), ::: kpi, ::: chart type=bar|line|pie, ::: timeline, ::: steps, ::: compare, ::: cards, "
            "::: image query=\"<2 à 4 mots en anglais>\" caption=\"<légende>\".\n"
            "Une source : [^1] dans le texte, puis la ligne « [^1]: <la source> ».\n"
            + _STYLE_HELP["fr"] +
            "Règles : choisis toi-même la structure, le nombre de sections et leur longueur selon la demande (un "
            "rapport de 20 pages : une vingtaine de sections développées ; un CV ou une fiche produit : une page "
            "dense) ; garde, sommaire et numérotation selon le document (un CV ou une lettre d'information : non) ; "
            "une lettre : des paragraphes sans sous-titres. « author: » seulement si la demande donne un nom. "
            "N'invente aucun chiffre ni aucun nom : seulement ceux de la demande ou des sources lues ; sinon "
            "« à compléter »."
        ),
        "en": (
            "[Free canvas] Write the document directly in your answer, in this format (no tool, no JSON):\n---\n"
            "title: <title>\nsubtitle: <subtitle>\n"
            "template: <brief | minutes | report | proposal | procedure | letter>\n"
            "title page: <yes | no>\ncontents: <yes | no>\nnumbering: <yes | no>\n---\n"
            "# <section title>\nDeveloped paragraphs, lists (- point, and \"1.\" for an order), sub-headings (## and "
            "###), tables (| a | b |), quotations (> …).\n"
            "A section in two columns: \"{columns}\" after its title (newsletter, CV).\n"
            "Blocks: ::: key / ::: warning / ::: note (callouts), ::: aside title=\"…\" (a sidebar: a fact, a "
            "definition, a testimony), ::: exercise title=\"…\" (statement, questions as a list, then a line "
            "\"Answer: …\"), ::: kpi, ::: chart type=bar|line|pie, ::: timeline, ::: steps, ::: compare, ::: cards, "
            "::: image query=\"<2 to 4 words>\" caption=\"<caption>\".\n"
            "A source: [^1] in the text, then the line \"[^1]: <the source>\".\n"
            + _STYLE_HELP["en"] +
            "Rules: choose the structure, the number of sections and their length from the request (a 20-page "
            "report: some twenty developed sections; a CV or a product sheet: one dense page); title page, contents "
            "and numbering to suit the document (a CV or a newsletter: no); a letter: paragraphs without "
            "sub-headings. \"author:\" only if the request gives a name. Invent no figure and no name: only those of "
            "the request or of the sources read; else \"to be completed\"."
        ),
    },
}

# the progressive pipeline (birds/canvas/progressive.py) with a free model: what its plan and writers add
FREE_PLAN_NOTE = {
    "fr": ("Tu peux prévoir {lo} à {hi} {unit} (le nombre demandé s'il y en a un) ; layout=grid pour les diapositives "
           "que tu composeras librement (2 à 5 diapositives clés d'un deck) ; ajoute si tu veux \"style\": {{\"accent\": \"#RRGGBB\", \"font_head\": "
           "\"<Inter|Poppins|Source Serif 4|Georgia|Carlito>\"}} et, pour un document, \"pages\": {{\"cover\": "
           "true|false, \"toc\": true|false, \"numbered\": true|false}}."),
    "en": ("You may plan {lo} to {hi} {unit} (the number asked if there is one); layout=grid for the slides you will "
           "compose freely (2 to 5 key slides of a deck); add if you like \"style\": {{\"accent\": \"#RRGGBB\", \"font_head\": "
           "\"<Inter|Poppins|Source Serif 4|Georgia|Carlito>\"}} and, for a document, \"pages\": {{\"cover\": "
           "true|false, \"toc\": true|false, \"numbered\": true|false}}."),
}
FREE_WRITE_NOTE = {
    "deck": {
        "fr": ("Liberté de composition : la mise en page fixe convient, ou compose la diapositive sur la grille. "
               + _GRID_HELP["fr"] + "Ajoute « Notes : » (ce que l'orateur dit, 2 à 4 phrases)."),
        "en": ("Freedom of composition: a fixed layout is fine, or compose the slide on the grid. "
               + _GRID_HELP["en"] + "Add \"Notes:\" (what the speaker says, 2 to 4 sentences)."),
    },
    "doc": {
        "fr": ("Liberté de forme : développe autant que la section le demande ; sous-titres (##, ###), tableaux, "
               "listes numérotées, encadrés (::: cle, ::: attention, ::: note), encart (::: aside title=\"…\"), "
               "exercice avec son corrigé (::: exercise title=\"…\" … Corrigé : …) quand ils servent le lecteur."),
        "en": ("Freedom of form: develop as much as the section needs; sub-headings (##, ###), tables, numbered "
               "lists, callouts (::: key, ::: warning, ::: note), a sidebar (::: aside title=\"…\"), an exercise "
               "with its answer (::: exercise title=\"…\" … Answer: …) when they serve the reader."),
    },
}


FREE_PATCH_NOTE = {
    "deck": {
        "fr": ("[Canevas libre] Une diapositive « {grid} » garde ses cases (at=\"…\", fill=…) quand tu la réécris ; "
               "tu peux composer une diapositive sur la grille (12 colonnes x 6 lignes, at=\"colonne,ligne,largeur,"
               "hauteur\") ; pour les notes de l'orateur seules, « @notes <repère> » puis le texte (la diapositive reste "
               "telle quelle, jamais de @replace pour des notes ; une ligne @notes par diapositive demandée ; "
               "« @notes <repère> » sans texte supprime ses notes)."),
        "en": ("[Free canvas] A \"{grid}\" slide keeps its boxes (at=\"…\", fill=…) when you rewrite it; you may "
               "compose a slide on the grid (12 columns x 6 rows, at=\"column,row,width,height\"); for speaker notes alone, "
               "\"@notes <tag>\" then the text (the slide stays as it is, never a @replace for notes; one @notes line "
               "per slide asked; \"@notes <tag>\" with no text removes its notes)."),
    },
    "doc": {
        "fr": ("[Canevas libre] Tu peux ajouter des sous-titres (##, ###), des encarts (::: aside title=\"…\"), des "
               "exercices avec corrigé (::: exercise title=\"…\" … Corrigé : …) et des sections en deux colonnes "
               "({columns})."),
        "en": ("[Free canvas] You may add sub-headings (##, ###), sidebars (::: aside title=\"…\"), exercises with "
               "their answer (::: exercise title=\"…\" … Answer: …) and sections in two columns ({columns})."),
    },
}


def patch_note(kind: str, lang: str) -> str:
    """What an edit turn of a free model adds to its prompt (the boxes of a grid slide are kept, the free parts)."""
    return FREE_PATCH_NOTE.get(kind, FREE_PATCH_NOTE["doc"])["en" if lang == "en" else "fr"]


def spec_text(kind: str, lang: str) -> str:
    """The format of a free single generation (``turn.turn_message`` for a free model)."""
    lg = "en" if lang == "en" else "fr"
    text = FREE_SPEC[kind][lg]
    return text.replace("{layouts}", ", ".join(dsl.LAYOUT_NAMES))


def write_note(kind: str, lang: str) -> str:
    lg = "en" if lang == "en" else "fr"
    return FREE_WRITE_NOTE[kind][lg].replace("{layouts}", ", ".join(dsl.LAYOUT_NAMES))


def plan_note(kind: str, lang: str, lo: int, hi: int) -> str:
    lg = "en" if lang == "en" else "fr"
    unit = ("diapositives" if kind == "deck" else "sections") if lg == "fr" else ("slides" if kind == "deck" else
                                                                                  "sections")  # fmt: skip
    return FREE_PLAN_NOTE[lg].format(lo=lo, hi=hi, unit=unit)


# ------------------------------------------------------------------ what came back


def _flag(value) -> bool | None:
    if isinstance(value, bool):
        return value
    s = str(value or "")
    if _YES.match(s):
        return True
    if _NO.match(s):
        return False
    return None


_FONT_NAMES = {k.lower().replace(" ", ""): k for k in tokens.SAFE_FONTS}
_DENSITY = {"airy": "airy", "aere": "airy", "aéré": "airy", "aeree": "airy", "aérée": "airy", "spacious": "airy",
            "normal": "normal", "compact": "compact", "dense": "compact", "serre": "compact", "serré": "compact"}


def _font(name) -> str | None:
    return _FONT_NAMES.get(str(name or "").strip().lower().replace(" ", ""))


def style_tokens(raw: dict) -> dict:
    """The style the model wrote (front matter or the plan's ``style``) as token fields; unknown values left out."""
    out: dict = {}
    for k in ("accent", "accent2"):
        m = re.search(r"#?([0-9A-Fa-f]{6})\b", str(raw.get(k) or ""))
        if m:
            out[k] = "#" + m.group(1).upper()
    both = _font(raw.get("font"))
    head, body = _font(raw.get("font_head")) or both, _font(raw.get("font_body")) or both
    if head:
        out["font_head"] = head
    if body:
        out["font_body"] = body
    d = _DENSITY.get(str(raw.get("density") or "").strip().lower())
    if d:
        out["density"] = d
    r = str(raw.get("radius") or "").strip().lower()
    if r in tokens.RADII:
        out["radius"] = r
    return out


def apply_style(doc: dict, raw: dict, repairs: list[str]) -> list[dict]:
    """The model's style on the document, through the brand's token system: values cleaned (tokens.clean), the
    colours clamped to WCAG AA on the theme (tokens.resolve, each clamp named). Returns the notes of the clamps."""
    want = style_tokens(raw or {})
    if not want:
        return []
    base = doc.get("theme") if doc.get("theme") in tokens.BASES else "corporate"
    clean, why = tokens.clean({"base": base, **want}, base)
    for w in why:
        repairs.append(f"style: {w.get('fr') if isinstance(w, dict) else w}")
    clean.pop("base", None)
    if not clean:
        return []
    merged = {**(doc.get("tokens") or {}), **clean}
    _, clamps = tokens.resolve({"base": base, **merged}, base)
    for c in clamps:
        repairs.append(f"style: {c.get('fr') if isinstance(c, dict) else c}")
    doc["tokens"] = merged
    return clamps


def apply_pages(doc: dict, raw: dict) -> None:
    """« garde: non », « sommaire: oui », « numérotation: non » (or the plan's booleans) as ``doc['pages']``."""
    out = {}
    for src, key in (("title_page", "cover"), ("cover", "cover"), ("toc", "toc"), ("numbered", "numbered")):
        if src in (raw or {}):
            v = _flag(raw[src])
            if v is not None:
                out[key] = v
    if out:
        doc["pages"] = {**(doc.get("pages") or {}), **out}


def _slide_parts(part: dict, lang: str) -> tuple[list[dict], str]:
    """A sidebar or an exercise on a slide: what a slide draws (a callout; a sub-heading, the statement and its
    questions), and the exercise's answer for the speaker notes."""
    fr = lang != "en"
    if part["t"] == "aside":
        bits = [x for x in (part.get("title"), part.get("text"), "; ".join(part.get("items") or [])) if x]
        return [{"t": "callout", "tone": "info", "text": " : ".join(bits[:1]) + (
            (" — " if fr else " — ") + " ".join(bits[1:]) if len(bits) > 1 else "")}], ""
    out: list[dict] = []
    if part.get("title"):
        out.append({"t": "heading", "text": part["title"], "level": 2})
    if part.get("text"):
        out.append({"t": "text", "text": part["text"]})
    if part.get("items"):
        out.append({"t": "list", "items": list(part["items"]), "ordered": True})
    answer = part.get("answer") or ""
    return out, ((("Corrigé : " if fr else "Answer: ") + answer) if answer else "")


def settle(doc: dict, repairs: list[str] | None = None, allow: bool = True) -> dict:
    """A free deck or document as the model wrote it, made valid and exportable: style and pages read, grid slides
    checked (or drawn with a fixed layout), a deck's sidebars and exercises turned into slide parts. Returns what it
    found ({'grid': n, 'grid_refused': n, 'notes': n, 'style': bool, 'clamped': n, 'asides': n, 'exercises': n}).
    ``allow`` False (a model without the free canvas): its style, pages and boxes are left out, the 4B's deliverable
    exactly as before; a sidebar or an exercise it wrote on a slide is still drawn (as a callout, as points)."""
    repairs = repairs if repairs is not None else []
    kind = doc.get("kind")
    found = {"grid": 0, "grid_refused": 0, "notes": 0, "style": False, "clamped": 0, "asides": 0, "exercises": 0}
    style = doc.pop("_style", None)
    pages = doc.pop("_pages", None)
    if not allow:
        style = pages = None
        for b in doc.get("blocks") or []:
            if b.get("layout") == "grid":
                grid.strip(b)
            for p in b.get("parts") or []:
                p.pop("box", None)
                p.pop("fill", None)
    if style:
        found["clamped"] = len(apply_style(doc, style, repairs))
        found["style"] = bool(doc.get("tokens"))
    if pages and kind == "doc":
        apply_pages(doc, pages)
    lang = doc.get("lang") or "fr"
    if kind == "deck":
        pal, _ = tokens.of_doc({**doc, "theme": doc.get("theme") or "corporate"})
        pal_hex = tokens.pptx_palette(pal)
        for b in doc.get("blocks") or []:
            parts, notes = [], [b.get("notes") or ""]
            for p in b.get("parts") or []:
                if p.get("t") in dsl.FREE_PARTS:
                    found["asides" if p["t"] == "aside" else "exercises"] += 1
                    new, note = _slide_parts(p, lang)
                    for q in new:
                        if p.get("box"):
                            q["box"] = list(p["box"])
                            if p.get("fill"):
                                q["fill"] = p["fill"]
                    parts += new
                    if note:
                        notes.append(note)
                else:
                    parts.append(p)
            b["parts"] = parts
            b["notes"] = " ".join(x for x in notes if x)[: dsl.MAX_TEXT]
            if any(p.get("box") for p in parts) or b.get("layout") == "grid":
                if grid.settle(b, pal_hex, repairs):
                    found["grid"] += 1
                else:
                    found["grid_refused"] += 1
            if b.get("notes"):
                found["notes"] += 1
    else:
        for b in doc.get("blocks") or []:
            if b.get("layout") == "grid":
                b.pop("layout", None)
            for p in b.get("parts") or []:
                p.pop("box", None)
                p.pop("fill", None)
                if p.get("t") == "aside":
                    found["asides"] += 1
                elif p.get("t") == "exercise":
                    found["exercises"] += 1
    return found


def describe(doc: dict) -> dict:
    """What a free deck or document holds (the measure and the chat's summary)."""
    blocks = doc.get("blocks") or []
    from . import layouts

    names = [layouts.pick(b, k, len(blocks)) for k, b in enumerate(blocks)] if doc.get("kind") == "deck" else []
    words = 0
    for b in blocks:
        for p in b.get("parts") or []:
            for v in (p.get("text"), p.get("answer"), *(x for x in p.get("items") or [] if isinstance(x, str))):
                words += len(str(v or "").split())
            for r in p.get("rows") or []:
                words += sum(len(str(c).split()) for c in r)
    return {"blocks": len(blocks), "grid": names.count("grid"), "layouts": len(set(names)),
            "notes": sum(1 for b in blocks if b.get("notes")), "words": words,
            "asides": sum(1 for b in blocks for p in b.get("parts") or [] if p.get("t") == "aside"),
            "exercises": sum(1 for b in blocks for p in b.get("parts") or [] if p.get("t") == "exercise"),
            "style": bool(doc.get("tokens")), "pages": dict(doc.get("pages") or {})}  # fmt: skip
