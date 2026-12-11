"""Bench family « file_job » (scripts/trigger_bench.py): the vetted file jobs of Bird's remote computer
(birds/harness/filejobs.py, docs/RUNNER.md § Tâches de fichiers dans le chat). The router decides; these sets measure
the hint / fallback (``intents.file_job``) and its guard against false triggers: a conversion, a merge, pages to keep,
a smaller PDF, an archive start the right job with the right parameters; a how-to, a request about the CONTENT of the
document (résume, traduis, analyse), the chat's own text, a deliverable to write never do. Also the source of the
router cases of scripts/file_job_data.py (never of its training templates)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from birds.harness import intents  # noqa: E402

# every kind of file at hand: the worst case for a false trigger (the agent asks the hint only with a file at hand)
ALL_FILES = ["rapport.pdf", "annexe.pdf", "photo.jpg", "ventes.csv", "note.docx"]

FILEJOB_YES = [  # (words, the job and parameters the hint must read, the files at hand or None: words alone)
    ("convertis ce PDF en JPG", {"job": "pdf_to_images", "format": "jpg"}, None),
    ("convertis ce pdf en jpeg stp", {"job": "pdf_to_images", "format": "jpg"}, ["scan.pdf"]),
    ("peux-tu convertir ce PDF en PNG ?", {"job": "pdf_to_images", "format": "png"}, ["scan.pdf"]),
    ("transforme ce PDF en images", {"job": "pdf_to_images"}, ["scan.pdf"]),
    ("passe le PDF en images PNG à 300 dpi", {"job": "pdf_to_images", "format": "png", "dpi": 300}, None),
    ("convertis-le en JPG", {"job": "pdf_to_images", "format": "jpg"}, ["facture.pdf"]),
    ("turn this PDF into PNG images", {"job": "pdf_to_images", "format": "png"}, None),
    ("convert the PDF to JPG please", {"job": "pdf_to_images", "format": "jpg"}, ["deck.pdf"]),
    ("fusionne ces deux PDF", {"job": "merge_pdf"}, None),
    ("fusionne ces fichiers en un seul PDF", {"job": "merge_pdf"}, ["a.pdf", "b.pdf"]),
    ("assemble les trois PDF en un seul document", {"job": "merge_pdf"}, ["a.pdf", "b.pdf", "c.pdf"]),
    ("merge these PDFs", {"job": "merge_pdf"}, None),
    ("combine the two PDFs into one", {"job": "merge_pdf"}, ["a.pdf", "b.pdf"]),
    ("extrais les pages 2 à 4", {"job": "split_pdf", "pages": "2-4"}, None),
    ("garde seulement les pages 1, 3 et 5 de ce PDF", {"job": "split_pdf", "pages": "1,3,5"}, ["rapport.pdf"]),
    ("extrais-moi la page 7", {"job": "split_pdf", "pages": "7"}, ["rapport.pdf"]),
    ("extrais les 3 premières pages", {"job": "split_pdf", "pages": "1-3"}, ["rapport.pdf"]),
    ("extract pages 10-12 from this PDF", {"job": "split_pdf", "pages": "10-12"}, None),
    ("keep only pages 2 to 6", {"job": "split_pdf", "pages": "2-6"}, ["report.pdf"]),
    ("convertis ce CSV en Excel", {"job": "convert_table", "format": "xlsx"}, None),
    ("passe ce fichier Excel en CSV", {"job": "convert_table", "format": "csv"}, ["ventes.xlsx"]),
    ("exporte ce JSON en CSV", {"job": "convert_table", "format": "csv"}, ["clients.json"]),
    ("convert this spreadsheet to CSV", {"job": "convert_table", "format": "csv"}, ["sales.xlsx"]),
    ("turn this CSV into an Excel file", {"job": "convert_table", "format": "xlsx"}, None),
    ("mets ces images dans un PDF", {"job": "images_to_pdf"}, None),
    ("fusionne ces photos en un seul PDF", {"job": "images_to_pdf"}, ["a.jpg", "b.jpg"]),
    ("convertis cette photo en PDF", {"job": "images_to_pdf"}, ["recu.png"]),
    ("put these pictures in one PDF", {"job": "images_to_pdf"}, None),
    ("réduis cette photo à 800 px en WebP", {"job": "convert_image", "max_side": 800, "format": "webp"}, None),
    ("redimensionne cette image à 1200 pixels", {"job": "convert_image", "max_side": 1200, "format": "png"},
     ["logo.png"]),
    ("convertis cette image en PNG", {"job": "convert_image", "format": "png"}, ["photo.jpg"]),
    ("passe ces photos en webp", {"job": "convert_image", "format": "webp"}, ["a.jpg", "b.jpg"]),
    ("convert this picture to JPG", {"job": "convert_image", "format": "jpg"}, None),
    ("resize this image to 640 px", {"job": "convert_image", "max_side": 640, "format": "jpg"}, ["photo.jpeg"]),
    ("fais un zip de ces fichiers", {"job": "zip_files"}, None),
    ("mets tout dans une archive zip", {"job": "zip_files"}, ["a.pdf", "b.docx"]),
    ("zip these files", {"job": "zip_files"}, None),
    ("convertis ce document Word en PDF", {"job": "office_to_pdf"}, None),
    ("passe cette présentation en PDF", {"job": "office_to_pdf"}, ["offre.pptx"]),
    ("convertis ce fichier en PDF", {"job": "office_to_pdf"}, ["contrat.docx"]),
    ("enregistre ce docx au format PDF", {"job": "office_to_pdf"}, ["contrat.docx"]),
    ("save this Word document as a PDF", {"job": "office_to_pdf"}, None),
    ("convert it to PDF", {"job": "office_to_pdf"}, ["notes.md"]),
    ("compresse ce PDF", {"job": "compress_pdf"}, None),
    ("réduis la taille de ce PDF au maximum", {"job": "compress_pdf", "quality": "screen"}, ["scan.pdf"]),
    ("allège ce PDF pour l'impression", {"job": "compress_pdf", "quality": "printer"}, ["scan.pdf"]),
    ("make this PDF smaller", {"job": "compress_pdf"}, None),
    ("fais l'OCR de ce scan", {"job": "ocr_pdf_or_image"}, ["scan.pdf"]),
    ("run OCR on this image", {"job": "ocr_pdf_or_image"}, ["scan.png"]),
    # the deliverable Bird made or the one open in the canvas, with no file named (docs/HARNESS.md § 32)
    ("exporte en PDF", {"job": "office_to_pdf"}, ["Rapport-ventes.docx"]),
    ("Exporte en PDF", {"job": "office_to_pdf"}, ["Offre-2026.pptx"]),
    ("exporte-le en PDF", {"job": "office_to_pdf"}, ["Budget.xlsx"]),
    ("maintenant convertis-le en PDF", {"job": "office_to_pdf"}, ["rapport-ventes-20261209.docx"]),
    ("télécharge-le en PDF", {"job": "office_to_pdf"}, ["Rapport-ventes.docx"]),
    ("donne-moi le PDF", {"job": "office_to_pdf"}, ["Rapport-ventes.docx"]),
    ("je voudrais une version PDF", {"job": "office_to_pdf"}, ["Rapport-ventes.docx"]),
    ("ok, génère le PDF stp", {"job": "office_to_pdf"}, ["Offre-2026.pptx"]),
    ("export as PDF", {"job": "office_to_pdf"}, ["Sales-report.docx"]),
    ("give me the PDF please", {"job": "office_to_pdf"}, ["Sales-report.docx"]),
    ("convertis cette figure en PDF", {"job": "images_to_pdf"}, ["figure-1.png"]),
]

FILEJOB_NO = [  # never a job, whatever is attached (measured with ALL_FILES at hand, and with the words alone)
    "comment convertir un PDF en JPG ?",
    "how do I convert a PDF to JPG?",
    "quel logiciel pour fusionner des PDF ?",
    "c'est quoi la différence entre JPG et PNG ?",
    "peut-on convertir un fichier Word en PDF gratuitement ?",
    "tu sais convertir un PDF en image ?",
    "résume ce PDF",
    "résume ce PDF en 5 points",
    "traduis ce document en anglais",
    "analyse ce fichier CSV",
    "que dit ce PDF à la page 3 ?",
    "explique-moi les pages 2 à 4",
    "résume les pages 2 à 4",
    "extrais les chiffres clés de ce PDF",
    "extrais le tableau de la page 3",
    "extrais les dates importantes de ce contrat",
    "corrige les fautes de ce document",
    "summarize this PDF",
    "translate this document into French",
    "what does page 3 say?",
    "fais une présentation à partir de ce PDF",
    "transforme ce document en présentation",
    "transforme ce PDF en tableau Excel",
    "convertis ce PDF en Word",
    "mets ces données dans un tableau Excel",
    "fais un tableau Excel de mes dépenses : loyer 800, courses 300",
    "rédige un mail avec ce PDF en pièce jointe",
    "mets ce texte en PDF",
    "exporte ta réponse en PDF",
    "ajoute une section sur l'export PDF",
    "ajoute un paragraphe sur les avantages du PDF",
    "comment exporter en PDF ?",
    "le PDF est-il à jour ?",
    "parle-moi du format PDF",
    "donne-moi le plan du document",
    "donne-moi le résumé du PDF",
    "add a section about PDF export",
    "ajoute cette figure au document",
    "ajoute ce graphique au document",
    "insère figure-1.png dans le document",
    "add this figure to the document",
    "convertis 100 euros en dollars",
    "convertis 3 km en miles",
    "compresse ce texte en trois phrases",
    "réduis ce document à une page",
    "fusionne ces deux paragraphes",
    "dézippe cette archive",
    "unzip this file",
    "supprime la page 2 de ce PDF",
    "fais un graphique à partir de ce CSV",
    "quelle est la taille de cette image ?",
    "décris cette photo",
    "une image de la tour Eiffel en PNG",
    "écris un script Python qui convertit un PDF en JPG",
    "write a script to merge PDFs",
    "météo à Lyon demain",
    "où est la tour Eiffel ?",
]

OFFERED = [  # a job asked WITH a task on the content: the tool is offered, never run before the model reads
    "résume ce PDF et convertis-le en JPG",
    "traduis ce document en anglais puis convertis ce document Word en PDF",
    "summarize this PDF and turn this PDF into JPG images",
]


def started(item) -> bool:
    words, want, files = item
    hit = intents.file_job(words, "fr", files)
    return hit is not None and hit.args == want


def touched(q: str) -> bool:
    """A job would start on these words, with every kind of file at hand or on the words alone."""
    return any((hit := intents.file_job(q, "fr", files)) is not None and hit.args for files in (ALL_FILES, None))


def offered_only(q: str) -> bool:
    hit = intents.file_job(q, "fr", ALL_FILES)
    return hit is not None and hit.args is None


# "no" of other families that ARE file jobs once a file is at hand (office prompts no other module answers)
OTHER_FAMILIES_YES = {"convertis ce document Word en PDF", "convertis ce fichier en PDF", "convert this docx to pdf"}


def families(cross_no) -> tuple:
    """The entries of scripts/trigger_bench.py: (name, yes, no, fn[, touched])."""
    cross_no = [q for q in cross_no if q not in OTHER_FAMILIES_YES]
    return (
        ("file_job", FILEJOB_YES, FILEJOB_NO, started, touched),
        ("file_job_offered", OFFERED, FILEJOB_NO, offered_only, lambda q: intents.file_job(q, "fr", ALL_FILES) is not None),
        # every "no" and every ask of the other families, with every kind of file at hand: never a file job
        ("file_job_cross", [], cross_no, touched),
    )


if __name__ == "__main__":
    miss = [q for q in FILEJOB_YES if not started(q)]
    false = [q for q in FILEJOB_NO if touched(q)]
    for q in miss:
        print("MISS", q, "->", intents.file_job(q[0], "fr", q[2]))
    for q in false:
        print("FALSE", q, "->", intents.file_job(q, "fr", ALL_FILES), intents.file_job(q, "fr", None))
    for q in OFFERED:
        if not offered_only(q):
            print("NOT OFFERED", q, "->", intents.file_job(q, "fr", ALL_FILES))
    n = len(FILEJOB_YES) + len(FILEJOB_NO)
    print(f"file_job: {n - len(miss) - len(false)}/{n}")
