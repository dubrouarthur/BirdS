"""Fixed bilingual Office briefs and deterministic, read-only WordprocessingML checks."""

import os
import posixpath
import re
import stat
from io import BytesIO
from pathlib import Path
from unicodedata import normalize
from xml.etree import ElementTree as ET
from zipfile import ZipFile

TASKS = {
    "word-minutes": {
        "file": "comite.docx",
        "prompt": """Rédige comite.docx, un compte rendu bilingue du comité Atlas. Livre un vrai Word modifiable, sans image.
Utilise le style Word Title pour « Comité Atlas / Atlas committee », puis le style Heading 1 pour deux sections dans cet ordre, « Décisions » et « Decisions ». Le titre et les titres de section sont des paragraphes distincts.
Dans chaque section, présente les deux arbitrages en deux véritables paragraphes à puces Word, dans l'ordre ci-dessous, puis une phrase de contrôle hors liste. Rédige en français puis en anglais. Conserve les codes de lot.
Le lot L-17 est approuvé avec un plafond de 4 800 EUR. La phrase française doit contenir « approuvé » et l'anglaise « approved ».
Le lot L-23 est reporté dans l'attente de deux devis. Fais figurer « reporté » et « deux devis », puis « deferred » et « two quotes ».
Dans la phrase de contrôle de chaque langue, confie à Finance la vérification de L-17 avant le 12 juin 2027, écrit « 12 June 2027 » en anglais. Mentionne le service, le code et la date dans la même phrase.
Place « ATLAS · Interne / Internal » dans l'en-tête Word courant. N'ajoute ni troisième décision, ni section supplémentaire.""",
    },
    "word-sourcing": {
        "file": "procurement.docx",
        "prompt": """Create procurement.docx, an editable sourcing recommendation for 120 identical units. Use Word Title for “Supply decision”, then Heading 1 for “Quotes” and “Recommendation”, in that order. Place the exact running header “SOURCING / INTERNAL” in the Word header.
Under Quotes insert one native Word table. Use precisely these six headers in the order shown.
Bid | Unit EUR | Freight EUR | Rebate EUR | Days | Landed EUR. Keep the following row order and fill in the missing totals yourself. Show whole numbers, no currency suffixes in cells. Freight and rebate apply once per order.
Cobalt offers 52 per unit, freight 180, rebate 120, delivery 10 days.
Indigo offers 51 per unit, freight 300, no rebate, delivery 8 days.
Ochre offers 54 per unit, freight 60, rebate 300, delivery 16 days.
Make the entire header row explicitly bold and set Word's repeat-header property. Right-align all numeric body cells. Do not add a totals row.
The maximum acceptable lead time is 12 days. Buy at the lowest landed cost among eligible bids. Under Recommendation, write two paragraphs. Start the first with “Select” followed by the winning bid, state its total in EUR and quantify savings in EUR versus the other eligible bid, naming it. Start the second with “Exclude” followed by the rejected bid, and state both its actual days and the 12-day limit. Use digits for amounts and durations.""",
    },
    "word-policy": {
        "file": "continuite.docx",
        "prompt": """Crée continuite.docx, une procédure de continuité pour un entrepôt. Utilise une seule section Word, sans page de garde séparée, avec trois pages logiques. Place exactement deux sauts de page Word, juste avant les titres des pages 2 et 3. Un saut explicite ou la propriété « saut de page avant » du titre convient.
Page 1. Style Title pour « Continuité logistique », puis Heading 1 pour « Déclenchement ». Dans un même paragraphe, indique que le responsable de quart déclenche la procédure après 30 minutes sans réseau. Précise dans un second paragraphe que le « registre papier » devient la référence.
Page 2. Heading 1 pour « Mode dégradé ». Écris trois véritables paragraphes numérotés par Word, exactement « Ouvrir le registre », « Attribuer un numéro unique » et « Faire signer la sortie », dans cet ordre.
Page 3. Heading 1 pour « Reprise ». Place un seul tableau Word éditable, avec les trois lignes exactes ci-dessous.
Contrôle | Responsable
Rapprochement | Stock
Validation | Direction
La première ligne est en gras explicite. Sous le tableau, ajoute une phrase contenant « 24 heures » et « écarts » pour fixer leur délai de traitement.
Sur toutes les pages, l'en-tête courant affiche exactement « LOG-04 · v2 ». Le pied de page doit utiliser les champs automatiques Word PAGE puis NUMPAGES et afficher « Page [numéro] sur [total] ». N'écris pas les numéros à la main. Aucun autre titre de niveau 1.""",
    },
}

_CHECKS = {
    "word-minutes": (
        "outline",
        "running_header",
        "french_bullets",
        "english_bullets",
        "approval_fr",
        "approval_en",
        "deferral_fr",
        "deferral_en",
        "follow_up_fr",
        "follow_up_en",
    ),
    "word-sourcing": (
        "outline",
        "running_header",
        "quotes_table",
        "quote_inputs",
        "landed_costs",
        "bold_repeating_header",
        "numeric_alignment",
        "winner",
        "savings",
        "lead_time",
    ),
    "word-policy": (
        "outline",
        "three_logical_pages",
        "running_header",
        "dynamic_page_count",
        "trigger",
        "paper_record",
        "numbered_steps",
        "recovery_table",
        "table_header",
        "reconciliation",
    ),
}

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_ID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def _read(path):
    path = Path(path)
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError
    with os.fdopen(os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)), "rb") as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            raise ValueError
        data = f.read(6_000_001)
    if len(data) > 6_000_000:
        raise ValueError
    with ZipFile(BytesIO(data)) as archive:
        parts = archive.infolist()
        if (
            len(parts) > 512
            or len(set(archive.namelist())) != len(parts)
            or sum(p.file_size for p in parts) > 18_000_000
        ):
            raise ValueError
        xml = {}
        for item in parts:
            name = item.filename
            if (
                item.file_size > 3_000_000
                or item.flag_bits & 1
                or name.startswith("/")
                or ".." in name.split("/")
                or "\\" in name
                or name.lower().endswith((".bin", ".exe"))
            ):
                raise ValueError
            if not name.endswith((".xml", ".rels")):
                continue
            raw = archive.read(item)
            if b"\0" in raw or b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
                raise ValueError
            if name in (
                "[Content_Types].xml",
                "_rels/.rels",
                "word/_rels/document.xml.rels",
                "word/document.xml",
                "word/styles.xml",
                "word/numbering.xml",
            ) or re.fullmatch(r"word/(header|footer)\d*\.xml", name):
                xml[name] = ET.fromstring(raw)
        if not any(
            n.get("PartName") == "/word/document.xml"
            and n.get("ContentType")
            == "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
            for n in xml["[Content_Types].xml"]
        ):
            raise ValueError
        if not any(
            n.get("Type", "").endswith("/officeDocument") and n.get("Target", "").lstrip("/") == "word/document.xml"
            for n in xml["_rels/.rels"]
        ):
            raise ValueError
        return xml


def _nodes(parent, path):
    return parent.findall(path.replace("w:", _W))


def _val(parent, path, default=""):
    items = _nodes(parent, path)
    return items[0].get(_W + "val", default) if items else default


def _on(parent, path):
    return _val(parent, path, "true") not in ("0", "false", "off") and bool(_nodes(parent, path))


def _runs(parent):
    return [r for r in _nodes(parent, ".//w:r") if not _on(r, "w:rPr/w:vanish")]


def _norm(s):
    return normalize("NFC", " ".join(s.split()))


def _text(parent):
    return _norm("".join(n.text or "" for r in _runs(parent) for n in r if n.tag == _W + "t"))


def _story(xml, section, kind):
    refs = [n for n in _nodes(section, "w:" + kind + "Reference") if n.get(_W + "type") == "default"]
    if len(refs) != 1:
        return None
    for rel in xml.get("word/_rels/document.xml.rels", ()):
        if (
            rel.get("Id") == refs[0].get(_ID)
            and rel.get("Type", "").endswith("/" + kind)
            and rel.get("TargetMode") != "External"
        ):
            name = posixpath.normpath(posixpath.join("word", rel.get("Target", ""))).lstrip("/")
            target = xml.get(name)
            if target is not None and target.tag == _W + {"header": "hdr", "footer": "ftr"}[kind]:
                return target
    return None


def _page_fields(footer):
    """Match live fields at their actual position, ignoring cached field results."""
    if footer is None:
        return False
    tokens = []
    code = None
    for elem in footer.iter():
        if elem.tag == _W + "fldSimple":
            tokens.append("{" + elem.get(_W + "instr", "").strip().upper().split()[0] + "}")
        elif elem.tag == _W + "fldChar":
            kind = elem.get(_W + "fldCharType")
            if kind == "begin":
                code = ""
            if kind == "end" and code is not None:
                tokens.append("{" + code.strip().upper().split()[0] + "}")
                code = None
        elif elem.tag == _W + "instrText" and code is not None:
            code += elem.text or ""
        elif elem.tag == _W + "t" and code is None:
            tokens.append(elem.text or "")
    text = re.sub(r"(\{PAGE\}|\{NUMPAGES\})\d+", r"\1", _norm("".join(tokens)))
    return code is None and text == "Page {PAGE} sur {NUMPAGES}"


def _list_style(xml, paragraph):
    style_id = _val(paragraph, "w:pPr/w:pStyle")
    style = next((s for s in xml.get("word/styles.xml", ()) if s.get(_W + "styleId") == style_id), None)
    numbering = xml.get("word/numbering.xml", ())
    for source in (paragraph, style):
        if source is None:
            continue
        num_id = _val(source, "w:pPr/w:numPr/w:numId")
        if not num_id:
            continue
        level = _val(source, "w:pPr/w:numPr/w:ilvl", "0")
        for num in numbering:
            if num.tag == _W + "num" and num.get(_W + "numId") == num_id and num_id != "0":
                key = _val(num, "w:abstractNumId")
                for definition in numbering:
                    if definition.get(_W + "abstractNumId") == key:
                        for item in _nodes(definition, "w:lvl"):
                            if item.get(_W + "ilvl") == level:
                                return _val(item, "w:numFmt")
        break
    return ""


def _table(blocks, rows, cols):
    tables = [t for t in blocks if t.tag == _W + "tbl"]
    if len(tables) != 1:
        return []
    cells = [_nodes(r, "w:tc") for r in _nodes(tables[0], "w:tr")]
    if len(cells) != rows or any(len(row) != cols for row in cells) or _nodes(tables[0], ".//w:vMerge"):
        return []
    if any(_val(c, "w:tcPr/w:gridSpan", "1") != "1" for row in cells for c in row):
        return []
    return cells


def _bold(cells):
    return all(
        _text(c) and all(_on(r, "w:rPr/w:b") for r in _runs(c) if any((n.text or "").strip() for n in _nodes(r, "w:t")))
        for c in cells
    )


def _paragraphs(blocks):
    return [p for p in blocks if p.tag == _W + "p" and _text(p)]


def _minutes(xml, before, after, out):
    for lang, blocks, label, approved, deferred, quotes, date in [
        ("fr", before, "french_bullets", "approuvé", "reporté", "deux devis", "12 juin 2027"),
        ("en", after, "english_bullets", "approved", "deferred", "two quotes", "12 june 2027"),
    ]:
        pars = _paragraphs(blocks)
        if len(pars) != 3:
            continue
        out[label] = [_list_style(xml, p) for p in pars] == ["bullet", "bullet", ""]
        first, second, follow = [_text(p).casefold() for p in pars]
        out["approval_" + lang] = (
            re.search(r"\bl-17\b", first)
            and approved in first
            and re.search(r"(?<![\d-])4[ ,]?800\s*eur\b", first)
            and not re.search(r"not approved|pas approuvé|non approuvé", first)
        )
        out["deferral_" + lang] = (
            re.search(r"\bl-23\b", second)
            and deferred in second
            and quotes in second
            and not re.search(r"not deferred|pas reporté|non reporté", second)
        )
        out["follow_up_" + lang] = any(
            re.search(r"\bfinance\b", s) and re.search(r"\bl-17\b", s) and date in s for s in re.split(r"[.!?]", follow)
        )


def _sourcing(xml, before, after, out):
    cells = _table(before, 4, 6)
    if cells:
        values = [[_text(c) for c in row] for row in cells]
        out["quotes_table"] = values[0] == ["Bid", "Unit EUR", "Freight EUR", "Rebate EUR", "Days", "Landed EUR"]
        bids = [("Cobalt", 52, 180, 120, 10), ("Indigo", 51, 300, 0, 8), ("Ochre", 54, 60, 300, 16)]
        out["quote_inputs"] = [r[:5] for r in values[1:]] == [[str(x) for x in bid] for bid in bids]
        out["landed_costs"] = [re.sub("[ ,]", "", r[5]) for r in values[1:]] == [
            str(120 * unit + freight - rebate) for _, unit, freight, rebate, _ in bids
        ]
        row = next(t for t in before if t.tag == _W + "tbl").find(_W + "tr")
        out["bold_repeating_header"] = _bold(cells[0]) and _on(row, "w:trPr/w:tblHeader")
        out["numeric_alignment"] = all(
            _text(c) and all(_val(p, "w:pPr/w:jc") in ("right", "end") for p in _paragraphs(c))
            for r in cells[1:]
            for c in r[1:]
        )
    paragraphs = _paragraphs(after)
    if len(paragraphs) != 2:
        return
    winner, reason = [_text(p).casefold() for p in paragraphs]
    out["winner"] = re.match(r"select cobalt\b", winner) and re.search(
        r"\b(?:6[ ,]?300\s*eur|eur\s*6[ ,]?300)\b", winner
    )
    out["savings"] = (
        re.search(r"\bindigo\b", winner)
        and re.search(r"\b(?:120\s*eur|eur\s*120)\b", winner)
        and re.search(r"sav|less|cheaper|below|lower|difference", winner)
    )
    out["lead_time"] = (
        re.match(r"exclude ochre\b", reason)
        and re.search(r"\b16\b", reason)
        and re.search(r"\b12\b", reason)
        and "day" in reason
    )


def _policy(xml, before, after, out):
    pars = _paragraphs(before)
    out["numbered_steps"] = [_text(p) for p in pars] == [
        "Ouvrir le registre",
        "Attribuer un numéro unique",
        "Faire signer la sortie",
    ] and all(_list_style(xml, p) == "decimal" for p in pars)
    cells = _table(after, 3, 2)
    if cells:
        out["recovery_table"] = [[_text(c) for c in r] for r in cells] == [
            ["Contrôle", "Responsable"],
            ["Rapprochement", "Stock"],
            ["Validation", "Direction"],
        ]
        out["table_header"] = _bold(cells[0])
        table = next(t for t in after if t.tag == _W + "tbl")
        out["reconciliation"] = any(
            re.search(r"\b24 heures\b", _text(p).lower()) and "écarts" in _text(p).lower()
            for p in _paragraphs(after[after.index(table) + 1 :])
        )


def _analyse(task, xml, out):
    body = xml["word/document.xml"].find(_W + "body")
    blocks = list(body)
    title, names, header = {
        "word-minutes": ("Comité Atlas / Atlas committee", ["Décisions", "Decisions"], "ATLAS · Interne / Internal"),
        "word-sourcing": ("Supply decision", ["Quotes", "Recommendation"], "SOURCING / INTERNAL"),
        "word-policy": ("Continuité logistique", ["Déclenchement", "Mode dégradé", "Reprise"], "LOG-04 · v2"),
    }[task]
    titles = [(i, _text(p)) for i, p in enumerate(blocks) if _val(p, "w:pPr/w:pStyle") == "Title"]
    heads = [(i, _text(p)) for i, p in enumerate(blocks) if _val(p, "w:pPr/w:pStyle") == "Heading1"]
    out["outline"] = (
        len(titles) == 1 and titles[0][1] == title and [t for _, t in heads] == names and titles[0][0] < heads[0][0]
    )
    sections = _nodes(body, ".//w:sectPr")
    if len(sections) == 1:
        head = _story(xml, sections[0], "header")
        out["running_header"] = head is not None and _text(head) == header
        if task == "word-policy":
            out["dynamic_page_count"] = _page_fields(_story(xml, sections[0], "footer"))
    positions = {_text(p): i for i, p in enumerate(blocks) if p.tag == _W + "p"}
    if not all(name in positions for name in names):
        return
    start, end = [positions[n] for n in names[-2:]]
    if task == "word-policy":
        breaks = []
        for i, p in enumerate(blocks):
            if _on(p, "w:pPr/w:pageBreakBefore"):
                breaks.append(i)
            for br in _nodes(p, './/w:br[@w:type="page"]'):
                nodes = list(p.iter())
                rest = nodes[nodes.index(br) + 1 :]
                breaks.append(i if any(n.tag == _W + "t" and n.text for n in rest) else i + 1)
        out["three_logical_pages"] = len(sections) == 1 and positions[names[0]] < start < end and breaks == [start, end]
        opening = [_text(p).casefold() for p in _paragraphs(blocks[positions[names[0]] + 1 : start])]
        out["trigger"] = (
            opening
            and "responsable de quart" in opening[0]
            and re.search(r"\b30 minutes\b", opening[0])
            and "réseau" in opening[0]
        )
        out["paper_record"] = len(opening) >= 2 and "registre papier" in opening[1]
    if start < end:
        {"word-minutes": _minutes, "word-sourcing": _sourcing, "word-policy": _policy}[task](
            xml, blocks[start + 1 : end], blocks[end + 1 :], out
        )


def grade(task_id, path):
    """Ten Boolean observations. Unreadable input cannot earn credit."""
    checks = dict.fromkeys(_CHECKS[task_id], False)
    try:
        _analyse(task_id, _read(path), checks)
    except Exception:
        return dict.fromkeys(checks, False)
    return {name: bool(value) for name, value in checks.items()}
