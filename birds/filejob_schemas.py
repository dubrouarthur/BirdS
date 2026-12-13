"""Schema of the ``file_job`` tool (birds/harness/tools/actions.py), appended to ``birds.tools.EXTRA_TOOLS``.

One tool for the vetted file jobs of Bird's remote computer (birds/harness/filejobs.py, docs/RUNNER.md): the model
chooses the job and a few checked parameters, the harness wrote the program. Offered only when Bird Runner is
configured AND the conversation holds a file (``Agent._allowed`` withdraws it otherwise), and like every extra tool
only on a turn the router or a parser routed it in: an ordinary turn keeps the trained tool block byte for byte.
Pure data, no import from the harness (birds.tools imports this module); ``tests/test_file_job.py`` checks that the
job names and the parameter choices here are exactly those of ``filejobs.JOBS``.
"""

from __future__ import annotations

from birds.opendata_schemas import _fn

FILEJOB_NAMES = ["file_job"]
JOB_NAMES = ["pdf_to_images", "pdf_to_pptx", "images_to_pdf", "merge_pdf", "split_pdf", "convert_image", "convert_table",
             "zip_files", "office_to_pdf", "compress_pdf", "ocr_pdf_or_image"]  # fmt: skip
FORMATS = ["jpg", "png", "webp", "xlsx", "csv", "json"]
QUALITIES = ["screen", "ebook", "printer"]

FILEJOB_SCHEMAS: list[dict] = [
    _fn(
        "file_job",
        "Convert or assemble the files of the conversation (the attachments, a file you just made) on Bird's remote "
        "computer, with a tested program: pdf_to_images (each page as JPG or PNG), pdf_to_pptx (faithful visual "
        "copy only: each PDF page is a whole image on a PowerPoint slide. Tell the user objects and text are "
        "not individually editable. Never use for a rewrite, translation or editable reconstruction), images_to_pdf, merge_pdf, "
        "split_pdf (keep some pages), convert_image (JPG, PNG, WebP; resize), convert_table (CSV, Excel, JSON), "
        "zip_files, office_to_pdf (Word, PowerPoint, Excel, OpenDocument, Markdown, HTML, text to PDF), compress_pdf "
        "(a smaller PDF), ocr_pdf_or_image (the text of a scan, as a .txt). The results are given to the user as "
        "downloads. Use it when the user asks to convert, merge, split, compress or zip their files; never to read, "
        "summarise or translate a document (read_file).",
        {
            "job": {"type": "string", "enum": JOB_NAMES, "description": "The job to run."},
            "format": {"type": "string", "enum": FORMATS,
                       "description": "Output format: jpg or png (pdf_to_images), jpg, png or webp (convert_image), "
                       "xlsx, csv or json (convert_table)."},
            "dpi": {"type": "integer", "minimum": 72, "maximum": 300,
                    "description": "pdf_to_images: resolution of the pictures (default 150)."},
            "pages": {"type": "string", "description": "split_pdf: the pages to keep, e.g. 2-4 or 1,3,5-7."},
            "max_side": {"type": "integer", "minimum": 0, "maximum": 8000,
                         "description": "convert_image: longest side in pixels, to make the picture smaller."},
            "quality": {"type": "string", "enum": QUALITIES,
                        "description": "compress_pdf: screen (smallest), ebook (default) or printer."},
        },
        ["job"],
    ),
]  # fmt: skip
FILEJOB_EXAMPLES = {"file_job": '{"job": "pdf_to_images", "format": "jpg"}'}
FILEJOB_TEXT = {
    "file_job": ("Convertit, fusionne, découpe, allège ou archive vos fichiers sur l'ordinateur distant de Bird ; "
                 "résultats téléchargeables ici",
                 "Converts, merges, splits, shrinks or zips your files on Bird's remote computer; results "
                 "downloadable here"),
    "file_job_off": ("Désactivé : les conversions de fichiers demandent l'ordinateur distant de Bird, absent de ce "
                     "déploiement",
                     "Off: file conversions need Bird's remote computer, which this deployment does not have"),
}  # fmt: skip
