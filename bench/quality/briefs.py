"""Compound briefs based on OSWorld checks. No published OSWorld tasks or scores."""
from pathlib import Path

from docx import Document
from pptx import Presentation

if __package__:
    from . import osworld_metrics as metrics
else:
    import osworld_metrics as metrics

TASKS = {
    "word-briefing": {
        "file": "memo.docx",
        "prompt": """Rédige memo.docx en deux pages. Ouvre la première page par un paragraphe centré explicitement dans Word, exactement « Bilan des ateliers ». Sous le titre, indique en chiffres dans le texte les 48 inscrits et les 36 présents ainsi que le taux de présence, calculé en pourcentage entier. Utilise exactement un saut de page manuel dans un paragraphe indépendant entre les pages. Sur la seconde page, écris « Prochaine session » comme titre de niveau Heading 1. Ajoute un tableau Word modifiable de 2 colonnes et 3 lignes. Titres Action et Échéance, puis Invitations et 12 mai, puis Relance et 19 mai. Mets en gras toutes les cellules de la première ligne.""",
    },
    "slides-briefing": {
        "file": "briefing.pptx",
        "prompt": """Create briefing.pptx as a two-slide widescreen 16:9 board briefing. Use only native editable shapes. Slide 1 has the exact title “Service recovery” in a separate paragraph with explicit bold on every title run and a size of at least 36 pt. Put “April review” in a separate subtitle shape. Add at least two visible non-text geometric shapes as an illustration. Slide 2 has the exact bold heading “Backlog” and three distinct text shapes with these labels and values: “March 240”, “April 180”, and “Reduction X%”. Calculate X as an integer. No objects may extend outside either slide.""",
    },
}


def grade(task, path):
    if task == "word-briefing":
        doc = Document(Path(path))
        paras = doc.paragraphs
        heads = [p for p in paras if p.style.name == "Heading 1"]
        breaks = [i for i, p in enumerate(paras) if p._p.xpath('.//w:br[@w:type="page"]')]
        before = " ".join(p.text for p in paras[:breaks[0]]).replace(" ", "").replace("\xa0", "").replace("\u202f", "") if breaks else ""
        rows = list(doc.tables[0].rows) if len(doc.tables) == 1 else []
        return {
            "title": bool(paras) and paras[0].text == "Bilan des ateliers",
            "osworld_centering": metrics.is_first_line_centered(path),
            "osworld_page_break": metrics.contains_page_break(path, {"page_break_count": 1}),
            "second_heading": len(heads) == 1 and heads[0].text == "Prochaine session" and bool(breaks)
                              and any(p.text == heads[0].text for p in paras[breaks[0]+1:]),
            "input_counts": "48inscrits" in before and "36présents" in before,
            "attendance": "75%" in before and "175%" not in before,
            "native_schedule": [[c.text for c in r.cells] for r in rows] == [
                ["Action", "Échéance"], ["Invitations", "12 mai"], ["Relance", "19 mai"]],
            "table_header": bool(rows) and all(any(r.bold and r.text == c.text for p in c.paragraphs
                                                 for r in p.runs) for c in rows[0].cells),
        }
    if task != "slides-briefing":
        raise KeyError(task)
    deck = Presentation(path)
    views = list(deck.slides)
    text = [[s for s in metrics.get_all_text_shapes(v) if s.text.strip()] for v in views]
    title = "Service recovery"
    def bold(n, label):
        return metrics._has_required_bold_text(deck, {"slide": n, "text": label})

    w, h = deck.slide_width, deck.slide_height
    return {
        "widescreen": len(views) == 2 and abs(w/h - 16/9) < 0.002,
        "osworld_cover": bold(1, title),
        "osworld_heading": bold(2, "Backlog"),
        "title_scale": bool(views) and any(
            s.text == title and all(r.font.size and r.font.size.pt >= 36
                                    for p in s.text_frame.paragraphs for r in p.runs if r.text)
            for s in text[0]),
        "subtitle": bool(views) and "April review" in {s.text for s in text[0]},
        "editable_geometry": bool(views) and sum(
            s.shape_type == 1 and not s.text.strip() and s.width > 0 and s.height > 0
            for s in views[0].shapes) >= 2,
        "figures": len(views) == 2 and {"March 240", "April 180", "Reduction 25%"} <= {s.text for s in text[1]},
        "on_slide": bool(views) and all(0 <= s.left <= s.left + s.width <= w and
                                        0 <= s.top <= s.top + s.height <= h
                                        for slide in views for s in slide.shapes),
    }
