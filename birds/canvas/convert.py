"""Other ways into the document model, and the harness's reading of plain bullets.

* ``from_tool``: the trained tools (make_slides, make_document, make_sheet) keep working. Whatever arguments the
  model gave them become a canvas document too, so a turn where the model falls back on its training (a JSON
  tool call instead of the text format) still opens a canvas, and the Mode Agent's decks do as well.
* ``enrich``: a small model writes bullets, not blocks. A slide that is one list of « 2023 : 1,1 M€ » lines is a
  chart; dated steps are a timeline; « « … » — Auteur » is a quotation; short figures stay with their units;
  readings with qualifiers are a table. Same rules as the office engine (office_plan), so the
  canvas and the .pptx agree. Nothing is invented: every value comes from the bullets.
"""

from __future__ import annotations

import re

from . import dsl, sheetfx

_CITES = re.compile(r"\s?\[\^?\d{1,2}\]")


def _list_items(bullets) -> list[str]:
    out = []
    for b in bullets or []:
        s = str(b if b is not None else "")
        if not s.strip():
            continue
        lvl = 1 if s.startswith(("  ", "\t")) else 0
        out.append(("  " if lvl else "") + dsl._cut(dsl._clean_inline(s), 600))
    return out


def cover_subtitle(value: str) -> str:
    """Some legacy decks kept the example ellipsis as a real subtitle."""
    return "" if re.fullmatch(r"[\s.…_–—-]+", value) else value


def _process(items: list[str]) -> dict | None:
    """Only number a process if the author provided the same sequence from 1, with short step names."""
    from birds.harness import office

    if not 3 <= len(items) <= 5:
        return None
    labels = []
    for i, raw in enumerate(items, 1):
        line = office.plain(raw)
        m = office._STEP.match(line)
        if not m or re.match(r"\d+\.\d", line) or re.findall(r"\d+", m[0]) != [str(i)] or not line[m.end():].strip():
            return None
        labels.append(line[m.end():].strip())
    steps = dsl.card_items(labels)
    if len(steps) != len(labels) or any(not x["title"] or len(x["title"]) > 32 or len(x["text"]) > 90 for x in steps):
        return None
    return {"t": "steps", "items": steps}


def slide_parts(title: str, bullets: list[str], lang: str = "fr") -> list[dict]:
    """The parts a list of bullets really is (see the module doc); a plain list when it is nothing else."""
    from birds.harness import office, office_plan

    items = [b for b in bullets if str(b).strip()]
    # a bullet that is a picture (« [Albatros en vol](…commons…File:….jpg) », « [Photo : X] ») is an image search,
    # never a line of text with an address in it
    pics = [{"t": "image", "query": dsl._cut(w, 120), "alt": dsl._cut(w, 160), "caption": ""}
            for w in (dsl.image_line(str(b)) for b in items) if w]  # fmt: skip
    if pics:
        items = [b for b in items if not dsl.image_line(str(b))]
        # A caller explicitly placed photos. Making a table/chart next to them would hide the pictures.
        points = [{"t": "list", "items": _list_items(items)[: dsl.MAX_ITEMS], "ordered": False}] if items else []
        return [*points, *pics[:2]]
    if not items:
        return []
    if q := office_plan.quote_of(items):
        return [{"t": "quote", "text": dsl._cut(q[0], 600), "by": dsl._cut(q[1], 120)}]
    if spec := office_plan.series_of(title, items):
        part = {
            "t": "chart",
            "type": spec["type"],
            "unit": spec.get("unit") or "",
            "title": spec.get("title") or "",
            "columns": [str(c) for c in spec["columns"]],
            "rows": spec["rows"][: dsl.MAX_ROWS],
            "source": "",
        }
        rest = [{"t": "text", "text": dsl._cut(office_plan._plain(x), 600)} for x in spec.get("takeaway") or []]
        return [part, *rest]
    if tl := office_plan.timeline_of(items):
        return [{"t": "timeline", "items": [{"when": dsl._cut(w, 40), "what": dsl._cut(x, 300)} for w, x in tl]}]
    if rows := office_plan.table_of(items):
        return [{"t": "table", "rows": [[dsl._cut(c, 300) for c in r] for r in rows][: dsl.MAX_ROWS]}]
    if rows := office_plan.measurements_of(items):
        if any(detail or len(value) > 12 for _, value, detail in rows):
            return [{"t": "table", "rows": office_plan.measurement_table(rows, lang)}]
        return [{"t": "kpi", "items": [{"value": value, "label": label, "delta": ""} for label, value, _ in rows]}]
    if step := _process(items):
        return [step]
    if not any(_CITES.search(line) for line in items) and (cmp := office_plan.compare_of(title, items)):
        a, pa, b, pb = cmp
        if all(sum(map(len, side)) <= 200 for side in (pa, pb)):
            return [{"t": "compare", "columns": [{"title": a, "items": pa}, {"title": b, "items": pb}]}]
    # a citation « [1] » is never a figure (seen live: « Elle alimente le lac de Grand-Lieu [1] » drawn as the key
    # figure « 1 », its label « … [ ] »): the figures are read without the markers, which go back to the label
    bare = [_CITES.sub("", str(x)).strip() for x in items]
    if not any(s.startswith("  ") for s in items) and office.render_kind(bare) == "kpi":
        tiles = []
        for b, plain in zip(items, bare, strict=True):
            try:
                big, label, delta = office._kpi_split(plain)
            except (IndexError, ValueError):
                return [{"t": "list", "items": _list_items(items)[: dsl.MAX_ITEMS], "ordered": False}]
            marks = "".join(f" {m}" for m in re.findall(r"\[\^?\d{1,2}\]", str(b)))
            tiles.append({"value": dsl._cut(big, 40), "label": dsl._cut(label + marks, 120),
                          "delta": dsl._cut(delta, 24)})  # fmt: skip
        return dsl.settle_kpi({"t": "kpi", "items": tiles[:6]})
    return [{"t": "list", "items": _list_items(items)[: dsl.MAX_ITEMS], "ordered": False}]


def enrich(doc: dict) -> dict:
    """Read the plain lists of a deck as what they are (in place); a slide with a block already chosen by the
    model, or with more than one list, is left as written."""
    from . import layouts

    if doc.get("kind") != "deck":
        return doc
    if doc.get("subtitle"):
        doc["subtitle"] = cover_subtitle(doc["subtitle"])
    for b in doc.get("blocks") or []:
        if b.get("role") == "sources" or str(b.get("title") or "").strip().lower() in (
            "sources", "références", "references", "sources (suite)", "sources (cont.)",
        ):
            continue  # « [1] Titre — https://… » / « CC BY-SA 4.0 » is a reference, never a key figure (citations.attach)
        if b.get("layout") == "grid" or (b.get("layout") and layouts.fits(b, b["layout"])):
            continue  # a layout already chosen by the author, including a grid, stays as written
        parts = b.get("parts") or []
        lists = [p for p in parts if p.get("t") == "list"]
        others = [p for p in parts if p.get("t") not in ("list", "text")]
        if len(lists) != 1 or others or lists[0].get("ordered") and len(lists[0]["items"]) > 6:
            continue
        new = slide_parts(b.get("title") or "", lists[0]["items"], doc.get("lang") or "fr")
        if len(parts) > 1 and new and new[0]["t"] in layouts._MAIN_ONLY:
            continue  # a standalone diagram would hide an accompanying sentence or add an unwanted slide
        if new and new[0]["t"] != "list":
            at = parts.index(lists[0])
            b["parts"] = parts[:at] + new + parts[at + 1 :]
    return doc


_CODE_NAME = re.compile(r"\.(?:html?|css|js|ts|jsx|tsx|py|svg)$", re.I)
_CODE_BODY = re.compile(r"(?is)```\s*(?:html|css|javascript|js|python|py|svg)\b|<!doctype html|<html[\s>]|<script[\s>]")


def _is_code(a: dict) -> bool:
    """A make_document call that is really code: a file name for a title, or sections that are code."""
    text = " ".join(str(s.get("content") or "") for s in (a.get("sections") or []) if isinstance(s, dict))
    return bool(_CODE_NAME.search(str(a.get("title") or "").strip())) or bool(_CODE_BODY.search(text[:20000]))


def from_tool(tool: str, args: dict, lang: str = "fr") -> dict | None:
    """The document a make_slides / make_document / make_sheet call describes (None for anything else)."""
    a = args if isinstance(args, dict) else {}
    if tool == "make_slides":
        doc = dsl.empty("deck", lang)
        doc["theme"] = dsl.theme_of(a.get("theme"))
        for s in (a.get("slides") or [])[: dsl.MAX_BLOCKS]:
            if not isinstance(s, dict):
                continue
            bullets = [str(x) for x in (s.get("bullets") or []) if isinstance(x, str | int | float)]
            doc["blocks"].append({"id": dsl.new_id(doc), "title": dsl._cut(str(s.get("title") or ""), dsl.MAX_TITLE),
                                  "parts": slide_parts(str(s.get("title") or ""), bullets, lang),
                                  "notes": dsl._cut(str(s.get("notes") or ""), dsl.MAX_TEXT)})  # fmt: skip
    elif tool == "make_document" and _is_code(a):
        # code the model put in a « document » (« code moi une mini calculatrice web » → mini-calculatrice.html):
        # the canvas shows it as code with its live preview, never as a one-section report
        from birds.canvas import code as codefiles
        from birds.canvas import turn as cturn

        text = "\n\n".join(str(s.get("content") or "") for s in (a.get("sections") or []) if isinstance(s, dict))
        found = codefiles.parse_files(text)
        name = codefiles.safe_name(str(a.get("title") or ""))
        if found and found.get("files") and len(found["files"]) == 1 and name and "." in name:
            found["files"][0]["name"] = name  # the title the model gave the file (« mini-calculatrice.html »)
        title = re.sub(r"\.(?:html?|css|js|ts|py|svg)$", "", str(a.get("title") or ""), flags=re.I).replace("-", " ")
        doc = cturn.code_doc(found, lang, dsl._cut(title.strip().capitalize(), dsl.MAX_TITLE))
        if doc is None:
            return None
        return doc
    elif tool == "make_document":
        doc = dsl.empty("doc", lang)
        for s in (a.get("sections") or [])[: dsl.MAX_BLOCKS]:
            if not isinstance(s, dict):
                continue
            lines = str(s.get("content") or "").replace("\r\n", "\n").split("\n")
            parts = dsl._content_parts(lines, [])[: dsl.MAX_PARTS]
            doc["blocks"].append({"id": dsl.new_id(doc), "title": dsl._cut(str(s.get("heading") or ""), dsl.MAX_TITLE),
                                  "parts": parts, "notes": ""})  # fmt: skip
    elif tool == "make_sheet":
        doc = dsl.empty("sheet", lang)
        cols = [dsl._cut(str(c), 120) for c in (a.get("columns") or [])[: dsl.MAX_SHEET_COLS]]
        rows = []
        for r in (a.get("rows") or [])[: dsl.MAX_SHEET_ROWS]:
            if isinstance(r, list):
                # the file's formulas count the header as row 1, the panel's A1 is the first data row
                cells = ["" if c is None else sheetfx.from_ooxml(str(c)) for c in r][: len(cols)]
                rows.append(cells + [""] * (len(cols) - len(cells)))
        doc["sheet"] = {"columns": cols, "rows": rows}
        doc.pop("blocks", None)
    else:
        return None
    doc["title"] = dsl._cut(str(a.get("title") or ""), dsl.MAX_TITLE)
    doc["subtitle"] = dsl._cut(str(a.get("subtitle") or ""), dsl.MAX_TITLE)
    if doc["kind"] == "deck":
        doc["subtitle"] = cover_subtitle(doc["subtitle"])
    return doc


def sheet_from_table(text: str, title: str = "", lang: str = "fr") -> dict | None:
    """The first Markdown table of a text as a sheet (« Ouvrir en tableur » on an answer's table)."""
    lines = str(text or "").split("\n")
    rows = dsl.table_rows([ln for ln in lines if "|" in ln])
    if len(rows) < 2:
        return None
    doc = dsl.empty("sheet", lang)
    doc.pop("blocks", None)
    doc["title"] = title
    doc["sheet"] = {"columns": rows[0], "rows": rows[1:]}
    return doc


_VERB = (r"(?:faire|cr[ée]er|r[ée]diger|[ée]crire|pr[ée]parer|fais|fait|faites|cr[ée]+e?z?|r[ée]dige[sz]?|[ée]cri[st]|pr[ée]pare[sz]?|code[sz]?|g[ée]n[èe]re[sz]?|"
         r"dessine[sz]?|monte[sz]?|con[çc]oi[st]|propose[sz]?|make|create|write|build|draft|prepare|design|generate)")
_COUNT = r"(?:\d+|deux|trois|quatre|cinq|six|sept|huit|dix|two|three|four|five|six|ten)"
_UNIT = r"(?:diapositives?|diapos?|slides?|pages?|sections?|parties|questions|mots|words|parts?)"
# the deliverable named before its subject: « une note de cadrage », « un pitch deck », « une page produit »
_KIND = (r"(?:pitch[\s-]deck|landing[\s-]page|note\s+de\s+(?:cadrage|synth[èe]se)|document\s+de\s+(?:cadrage|synth[èe]se)|"
         r"compte[\s-]rendu|proposition\s+commerciale|tableau\s+de\s+(?:bord|donn[ée]es)|page\s+(?:web|produit|"
         r"portfolio|m[ée]t[ée]o|de\s+tarifs|d'accueil)|(?:mini[\s-]?)?site(?:\s+web)?|mini[\s-]jeu|pr[ée]sentation|"
         r"diaporama|deck|slides|diapos?|document|note|rapport|lettre|courrier|proc[ée]dure|guide|fiche|page|quiz|"
         r"application|appli|app|formulaire|convertisseur|calculatrice|jeu|presentation|report|letter|memo|"
         r"brief|website|page|dashboard|form|game|calculator|converter)")
# a word before the deliverable's name: « a short report », « a detailed Word report », « une petite note »
_ADJ = (r"(?:petite?s?|courte?s?|nouvelle?s?|nouveaux?|simple|short|brief|quick|detailed|full|complete|new|summary|"
        r"one[\s-]page|word(?=\s+(?:document|report|rapport|note|letter|lettre|memo|brief)\b))")  # « a word game » keeps it
# who the deliverable is for, not what it is about: « … pour des lycéens », « … pour le comité de direction »
_AUDIENCE = (r"(?:lyc[ée]ens|[ée]l[èe]ves|[ée]tudiants|enfants|[ée]lus?|conseil|comit[ée]|direction|investisseurs|"
             r"clients|nouveaux\s+arrivants|[ée]quipe|coll[èe]gues|managers?|board|students|investors|team)")


def subject(words: str) -> str:
    """A title from the request when the model gave none: « fais une présentation sur le télétravail en 2026 »
    -> 'Le télétravail en 2026'; « fais une présentation de 6 diapositives sur le vélo en ville » -> 'Le vélo en
    ville'; « rédige un document Word : note de cadrage pour le projet CRM » -> 'Le projet CRM'. The request's own
    words only (never invented); '' when nothing is left. Fixed set: tests/test_canvas_subject.py."""
    s = re.sub(r"\s+", " ", str(words or "")).strip()
    head, colon, tail = s.partition(":")
    if colon and re.search(rf"\b(?:{_KIND}|word|docx|pdf)\s*$", head.strip(), re.I) and tail.strip():
        s = tail.strip()  # « Rédige un document Word : note de cadrage pour … »: what follows is the request
    elif colon:
        s = head.strip()  # « … une page produit : prix, couleur… »: the details are not the subject
    s = re.sub(rf"^(?:(?:(?:peux|pourrais)[\s-]tu\s+(?:me\s+|m['’])?|(?:can|could) you\s+|merci de\s+|please\s+)?"
               rf"{_VERB}\b(?:\s+up\b)?\s*(?:-?moi\s+|me\s+)?|(?:give|send) me\s+|put together\s+|"
               rf"i (?:need|want|would like|['’]d like)\s+|j['’]ai besoin d['’]\s*|je (?:veux|voudrais)\s+|"
               rf"il me faut\s+)",
               "", s, flags=re.I)  # fmt: skip
    s = re.sub(r"^(?:un|une|le|la|les|des|l'|mon|ma|mes|notre|nos|a|an|the|my|our)\s+", "", s, flags=re.I)
    s = re.sub(rf"^{_COUNT}[\s-]{_UNIT}\s+", "", s, flags=re.I)  # « a 5-slide deck », « a two-page report »
    kind = re.match(rf"^(?:{_ADJ}\s+){{0,2}}{_KIND}\b(?:(?:\s+(?:en|in))?\s+(?:word|docx|pdf|web|html)\b)?",
                    s, re.I)  # fmt: skip
    if kind:
        s = s[kind.end():].strip()
        s = re.sub(r"^(?:qui|that|which)\s+\S+\s+", "", s, flags=re.I)  # « une présentation qui compare … »
        # « une présentation complète sur Rome », « a guide to Python »: the word after the name is not the subject
        s = re.sub(r"^(?:compl[èe]te?s?|d[ée]taill[ée]e?s?|courte?s?|rapide?s?|synth[ée]tiques?)\s+(?=(?:sur|de|du|des|"
                   r"d['’]|concernant|pour)\b)", "", s, flags=re.I)  # fmt: skip
        if re.search(r"(?:guide|introduction|intro)$", kind.group(0), re.I):
            s = re.sub(r"^to\s+(?=\S)", "on ", s, flags=re.I)
    of = re.match(r"^(?:de|du|des|d['’]|of)\s*(?=\S)", s, re.I) if kind else None
    s = re.sub(rf"^(?:de|en|of|in|with)\s+{_COUNT}\s+{_UNIT}\b\s*", "", s, flags=re.I)
    # « a report for the board about cycling »: the audience said first is not the subject either
    s = re.sub(rf"^(?:pour|for)\s+(?:(?:un|une|des|le|la|les|l'|mon|ma|nos|notre|the|our|a)\s*)?{_AUDIENCE}\s+(?=\S)",
               "", s, flags=re.I)  # fmt: skip
    # « … sur le vélo », « … about cycling »: what follows is the subject, one word included (« a report on cycling »
    # is « Cycling », never « Report cycling »: revue 03/12/2026)
    topic = re.match(r"^(?:sur|about|on|concernant|regarding|à propos d[eu]|au sujet d[eu])\s+", s, re.I) is not None
    s = re.sub(r"^(?:(?:sur|about|on|concernant|regarding|à propos d[eu]|au sujet d[eu]|pour|for|de|du|des|of)\s+|"
               r"d['’]\s*)", "", s, flags=re.I)  # fmt: skip
    # « pour présenter notre startup », « pour parler des Lychaons »: the purpose's verb is not the subject
    s = re.sub(r"^(?:[a-zàâçéèêëîïôûù]{3,}(?:er|ir|re|oir))\s+(?:(?:des|du|de)\s+|d['’])?(?=\S)", "", s, flags=re.I)
    s = re.split(rf"(?:^|\s+)(?:avec|with|(?:en|in|de|of) \d+ {_UNIT}\b|pour (?:lundi|demain)\b|"
                 rf"pour (?:[a-zàâçéèêëîïôûù]{{2,}}(?:er|ir|re|oir))\b|to (?:sell|show|help|present|explain)\b|"
                 rf"(?:pour|for) (?:(?:un|une|des|le|la|les|l'|mon|ma|nos|notre|the|our|a)\s*)?{_AUDIENCE}\b|"
                 rf"en (?:html|css|javascript|js)\b|in (?:html|javascript)\b|qui |that |étape par étape|step by step|"
                 rf"(?:à|a) partir d(?:e|es|u)\s+(?:(?:ces|mes|nos|vos|les|la|cette)\s+)?(?:notes?|éléments|points)\b|"
                 rf"from (?:(?:these|my|our|the)\s+)?notes\b|"
                 rf"[,;.!?])",
                 s, flags=re.I)[0]  # fmt: skip
    s = s.strip(" ,;:-?!")
    if kind and (not s or not re.search(r"[A-Za-zÀ-ÿ]{2}" if topic else r"[A-Za-zÀ-ÿ]{3}", s) or len(s.split()) == 1 and s.islower()
                 and not topic):  # fmt: skip
        # « une application kanban », « une calculatrice simple »: the deliverable is the subject
        s = (kind.group(0) + (" " + of.group(0).strip() + (" " if of.group(0).strip()[-1] not in "'’" else "")
                              if of and s else " " if s else "") + s).strip()
        s = re.sub(rf"^(?:{_ADJ}\s+)+", "", s, flags=re.I)
        s = re.sub(r"\s+(?:simple|word|docx|pdf|web)$", "", s, flags=re.I)
    elif kind and of and not topic and re.fullmatch(r"(?:la|le|l['’]|the)\s*[a-zàâçéèêëîïôûù]+"
                                                         r"(?:\s+(?:d['’]\s*|de\s+|du\s+)[a-zàâçéèêëîïôûù]+)?", s, re.I):
        # « le compte rendu de la réunion »: a bare « la réunion » is not a subject, the deliverable names it
        s = re.sub(rf"^(?:{_ADJ}\s+)+", "", kind.group(0), flags=re.I) + " " + of.group(0).strip() + " " + s
    if not re.search(r"[A-Za-zÀ-ÿ]{2}", s):
        return ""
    return s[:1].upper() + s[1:90]


def from_json_text(text: str, lang: str = "fr") -> dict | None:
    """A small model sometimes writes the trained tool's arguments as JSON text instead of calling the tool
    (« {"title": …, "slides": [...]} », in a fence or not). That JSON, when it is one, becomes the document."""
    import json

    src = str(text or "")
    start, end = src.find("{"), src.rfind("}")
    if start < 0 or end <= start or not re.search(r'"(?:slides|sections)"\s*:', src):
        return None
    try:
        args = json.loads(src[start : end + 1])
    except ValueError:
        return None
    if not isinstance(args, dict):
        return None
    if isinstance(args.get("arguments"), dict):  # {"name": "make_slides", "arguments": {...}}
        args = args["arguments"]
    tool = "make_slides" if isinstance(args.get("slides"), list) else "make_document"
    if tool == "make_document" and not isinstance(args.get("sections"), list):
        return None
    doc = from_tool(tool, args, lang)
    return doc if doc and doc.get("blocks") else None
