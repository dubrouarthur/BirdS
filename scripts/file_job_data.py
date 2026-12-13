"""Training examples and router cases of the catalogue module « file_job » (birds/harness/filejobs.py,
docs/RUNNER.md § Tâches de fichiers dans le chat).

``records`` builds, for scripts/build_tools_mix.py:
- task « router »: the decision with the catalogue of a turn that holds a file (default modules + file_job), the
  job and its parameters copied from the words; and the opposite decision (no module) for a task on the document's
  CONTENT or a how-to, the false triggers of the live report (« convertis ce PDF en JPG » read instead of converted);
- task « tool_call_extra »: the main model's own call, the message as the app sends it (« [Fichier joint : …] »):
  ``file_job`` for a job, ``read_file`` for the content.
Every label is checked by the harness: accepted by ``filejobs.check`` on the files of the example and by the router's
own validation (arguments, grounding of the numbers in the words, vetoes); a label the harness would refuse is never
taught. Wordings the parsers do not read are taught too: the model decides, the parsers are hints. The templates are worded apart from the bench (scripts/bench_filejob.py), whose phrases never
reach train; held-out templates go to eval.

``router_items`` are the router's evaluation cases (scripts/router_eval.py --file-job): the bench phrases."""

from __future__ import annotations

import hashlib
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from birds.harness import catalog, filejobs, intents  # noqa: E402
from birds.harness import router as R  # noqa: E402

PDFS = ["rapport.pdf", "facture-mars.pdf", "contrat.pdf", "scan-2026.pdf", "devis.pdf", "releve.pdf", "bail.pdf"]
PDFS_EN = ["report.pdf", "invoice.pdf", "contract.pdf", "scan.pdf", "quote.pdf", "statement.pdf"]
PHOTOS = ["photo.jpg", "IMG_2041.jpeg", "recu.png", "logo.png", "capture.webp", "plan.jpg"]
TABLES = {"csv": ["ventes.csv", "clients.csv", "export.csv"], "xlsx": ["budget.xlsx", "stock.xlsx"], "json": ["data.json"]}
OFFICE = ["note.docx", "offre.pptx", "compte-rendu.odt", "budget.xlsx", "memo.md", "lettre.rtf"]
MADE = ["rapport-ventes-20261209.docx", "Offre-2026.pptx", "Budget-previsionnel.xlsx", "Compte-rendu.docx"]

# (template id, lang, job, words with {slots}, files: a callable of the rng)
YES = [
    ("fj_img_fr", "fr", "pdf_to_images", "j'ai besoin de ce PDF en {fmt}", lambda r: [r.choice(PDFS)]),
    ("fj_img_each", "fr", "pdf_to_images", "sors-moi chaque page de ce PDF en image {fmt}", lambda r: [r.choice(PDFS)]),
    ("fj_img_dpi", "fr", "pdf_to_images", "exporte le PDF en {fmt} à {dpi} dpi", lambda r: [r.choice(PDFS)]),
    ("fj_img_vous", "fr", "pdf_to_images", "pourriez-vous convertir ce document PDF en {fmt} ?", lambda r: [r.choice(PDFS)]),
    ("fj_img_en", "en", "pdf_to_images", "I need this PDF as {fmt} images", lambda r: [r.choice(PDFS_EN)]),
    ("fj_img_en2", "en", "pdf_to_images", "export the PDF to {fmt} at {dpi} dpi", lambda r: [r.choice(PDFS_EN)]),
    # An exact visual conversion keeps one page per slide. Edits and translations below need the agent.
    ("fj_ppt_fr", "fr", "pdf_to_pptx", "passe mon PDF en PowerPoint, une diapo par page", lambda r: [r.choice(PDFS)]),
    ("fj_ppt_layout_fr", "fr", "pdf_to_pptx", "convertis le PDF en PPTX en gardant la mise en page",
     lambda r: [r.choice(PDFS)]),
    ("fj_ppt_en", "en", "pdf_to_pptx", "turn this PDF into a PowerPoint, one slide per page", lambda r: [r.choice(PDFS_EN)]),
    ("fj_ppt_layout_en", "en", "pdf_to_pptx", "export my PDF as PPTX preserving the original layout",
     lambda r: [r.choice(PDFS_EN)]),
    ("fj_merge_fr", "fr", "merge_pdf", "réunis ces PDF en un seul fichier", lambda r: r.sample(PDFS, r.randint(2, 4))),
    ("fj_merge_fr2", "fr", "merge_pdf", "peux-tu assembler ces documents PDF ?", lambda r: r.sample(PDFS, 2)),
    ("fj_merge_fr3", "fr", "merge_pdf", "regroupe les PDF dans un seul document", lambda r: r.sample(PDFS, 3)),
    ("fj_merge_en", "en", "merge_pdf", "join these PDFs into a single file", lambda r: r.sample(PDFS_EN, 2)),
    ("fj_merge_en2", "en", "merge_pdf", "can you merge the PDFs I attached?", lambda r: r.sample(PDFS_EN, 3)),
    ("fj_split_fr", "fr", "split_pdf", "je veux seulement les pages {a} à {b} de ce PDF", lambda r: [r.choice(PDFS)]),
    ("fj_split_fr2", "fr", "split_pdf", "sors la page {a} de ce document", lambda r: [r.choice(PDFS)]),
    ("fj_split_fr3", "fr", "split_pdf", "ne garde que les pages {a}, {b} et {c}", lambda r: [r.choice(PDFS)]),
    ("fj_split_fr4", "fr", "split_pdf", "extrais les {a} premières pages du PDF", lambda r: [r.choice(PDFS)]),
    ("fj_split_en", "en", "split_pdf", "I only want pages {a} to {b} of this PDF", lambda r: [r.choice(PDFS_EN)]),
    ("fj_split_en2", "en", "split_pdf", "pull out page {a} from the PDF", lambda r: [r.choice(PDFS_EN)]),
    ("fj_table_xlsx", "fr", "convert_table", "transforme ce CSV en fichier Excel", lambda r: [r.choice(TABLES["csv"])]),
    ("fj_table_csv", "fr", "convert_table", "convertis ce classeur Excel en CSV", lambda r: [r.choice(TABLES["xlsx"])]),
    ("fj_table_json", "fr", "convert_table", "passe ce CSV en JSON", lambda r: [r.choice(TABLES["csv"])]),
    ("fj_table_en", "en", "convert_table", "convert this CSV to an Excel file", lambda r: [r.choice(TABLES["csv"])]),
    ("fj_table_en2", "en", "convert_table", "export this Excel file to CSV", lambda r: [r.choice(TABLES["xlsx"])]),
    ("fj_topdf_fr", "fr", "images_to_pdf", "rassemble ces photos dans un PDF", lambda r: r.sample(PHOTOS, r.randint(2, 4))),
    ("fj_topdf_fr2", "fr", "images_to_pdf", "fais un PDF avec ces images", lambda r: r.sample(PHOTOS, 2)),
    ("fj_topdf_fr3", "fr", "images_to_pdf", "transforme cette image en PDF", lambda r: [r.choice(PHOTOS)]),
    ("fj_topdf_en", "en", "images_to_pdf", "turn these photos into one PDF", lambda r: r.sample(PHOTOS, 3)),
    ("fj_image_fr", "fr", "convert_image", "passe cette image en {ifmt}", lambda r: [r.choice(PHOTOS)]),
    ("fj_image_px", "fr", "convert_image", "réduis cette image à {px} px", lambda r: [r.choice(PHOTOS)]),
    ("fj_image_both", "fr", "convert_image", "redimensionne ces photos à {px} pixels en {ifmt}", lambda r: r.sample(PHOTOS, 2)),
    ("fj_image_en", "en", "convert_image", "convert this image to {ifmt}", lambda r: [r.choice(PHOTOS)]),
    ("fj_image_en2", "en", "convert_image", "resize this photo to {px} px", lambda r: [r.choice(PHOTOS)]),
    ("fj_zip_fr", "fr", "zip_files", "mets ces fichiers dans un zip", lambda r: r.sample(PDFS + PHOTOS, 3)),
    ("fj_zip_fr2", "fr", "zip_files", "zippe-moi tout ça", lambda r: r.sample(PDFS + OFFICE, 2)),
    ("fj_zip_en", "en", "zip_files", "put these files in a zip archive", lambda r: r.sample(PDFS_EN + PHOTOS, 3)),
    ("fj_office_fr", "fr", "office_to_pdf", "convertis ce document en PDF", lambda r: [r.choice(OFFICE)]),
    ("fj_office_fr2", "fr", "office_to_pdf", "j'ai besoin de ce fichier Word en PDF", lambda r: ["note.docx"]),
    ("fj_office_fr3", "fr", "office_to_pdf", "exporte cette présentation en PDF", lambda r: ["offre.pptx"]),
    ("fj_office_en", "en", "office_to_pdf", "convert this document to PDF", lambda r: [r.choice(OFFICE)]),
    ("fj_office_en2", "en", "office_to_pdf", "save this presentation as a PDF", lambda r: ["offre.pptx"]),
    ("fj_small_fr", "fr", "compress_pdf", "ce PDF est trop lourd, compresse-le", lambda r: [r.choice(PDFS)]),
    ("fj_small_fr2", "fr", "compress_pdf", "réduis le poids de ce PDF", lambda r: [r.choice(PDFS)]),
    ("fj_small_fr3", "fr", "compress_pdf", "rends ce PDF plus léger", lambda r: [r.choice(PDFS)]),
    ("fj_small_en", "en", "compress_pdf", "compress this PDF", lambda r: [r.choice(PDFS_EN)]),
    ("fj_small_en2", "en", "compress_pdf", "shrink the PDF so I can email it", lambda r: [r.choice(PDFS_EN)]),
    ("fj_ocr_fr", "fr", "ocr_pdf_or_image", "passe ce scan à l'OCR", lambda r: [r.choice(["scan-2026.pdf", "recu.png"])]),
    ("fj_ocr_fr2", "fr", "ocr_pdf_or_image", "fais une reconnaissance de texte sur cette image", lambda r: [r.choice(PHOTOS)]),
    ("fj_ocr_en", "en", "ocr_pdf_or_image", "OCR this scanned PDF", lambda r: [r.choice(PDFS_EN)]),
    # a file Bird delivered earlier in the conversation, or the deliverable open in the canvas: nothing is attached
    # and no file is named (docs/HARNESS.md § 32); the files at hand are the conversation's
    ("fj_made_pdf", "fr", "office_to_pdf", "mets-le en PDF", lambda r: [r.choice(MADE)]),
    ("fj_made_pdf2", "fr", "office_to_pdf", "il me faut la version PDF", lambda r: [r.choice(MADE)]),
    ("fj_made_pdf3", "fr", "office_to_pdf", "tu peux me le sortir en PDF ?", lambda r: [r.choice(MADE)]),
    ("fj_made_pdf4", "fr", "office_to_pdf", "parfait, passe-le en PDF", lambda r: [r.choice(MADE)]),
    ("fj_made_pdf5", "fr", "office_to_pdf", "transforme le document que tu viens de faire en PDF", lambda r: [MADE[0]]),
    ("fj_made_pdf_en", "en", "office_to_pdf", "now turn it into a PDF", lambda r: [r.choice(MADE)]),
    ("fj_made_pdf_en2", "en", "office_to_pdf", "I need the PDF version", lambda r: [r.choice(MADE)]),
    ("fj_made_fig", "fr", "images_to_pdf", "mets cette figure dans un PDF", lambda r: ["figure-1.png"]),
    ("fj_made_fig2", "fr", "convert_image", "passe la figure en {ifmt}", lambda r: ["figure-1.png"]),
    ("fj_made_zip", "fr", "zip_files", "fais une archive zip avec le document et la figure",
     lambda r: [r.choice(MADE), "figure-1.png"]),
    ("fj_made_zip_en", "en", "zip_files", "zip everything you made", lambda r: [r.choice(MADE), "figure-1.png"]),
]
# templates whose file is one Bird made: no « [Fichier joint : …] » note exists for them, so only the router's
# decision is taught (the main model's own call is taught with the note the app really sends)
NO_NOTE = {t[0] for t in YES if t[0].startswith("fj_made_")}

# the parameters said in the words, per template (the job alone otherwise): the label is the template's, so a wording
# the parsers do not read is taught too; it is still checked by the harness (filejobs.check, the router's grounding)
ARGS = {
    "fj_img_fr": {"format": "{fmt}"}, "fj_img_each": {"format": "{fmt}"}, "fj_img_dpi": {"format": "{fmt}", "dpi": "{dpi}"},
    "fj_img_vous": {"format": "{fmt}"}, "fj_img_en": {"format": "{fmt}"}, "fj_img_en2": {"format": "{fmt}", "dpi": "{dpi}"},
    "fj_split_fr": {"pages": "{a}-{b}"}, "fj_split_fr2": {"pages": "{a}"}, "fj_split_fr3": {"pages": "{a},{b},{c}"},
    "fj_split_fr4": {"pages": "1-{a}"}, "fj_split_en": {"pages": "{a}-{b}"}, "fj_split_en2": {"pages": "{a}"},
    "fj_table_xlsx": {"format": "xlsx"}, "fj_table_csv": {"format": "csv"}, "fj_table_json": {"format": "json"},
    "fj_table_en": {"format": "xlsx"}, "fj_table_en2": {"format": "csv"},
    "fj_image_fr": {"format": "{ifmt}"}, "fj_image_px": {"max_side": "{px}"},
    "fj_image_both": {"max_side": "{px}", "format": "{ifmt}"}, "fj_image_en": {"format": "{ifmt}"},
    "fj_image_en2": {"max_side": "{px}"},
    "fj_made_fig2": {"format": "{ifmt}"},
}  # fmt: skip
_TAIL = {"fr": ["", "", "", " stp", " s'il te plaît", ", merci"], "en": ["", "", "", " please", ", thanks"]}

# a file is at hand and the catalogue offers file_job, yet no job: the content of the document, a how-to, a
# deliverable to write, the chat's own text. The router answers no module; the main model reads the file (``read``).
NO = [
    ("fjno_sum", "fr", "fais-moi un résumé de ce PDF", lambda r: [r.choice(PDFS)], True),
    ("fjno_points", "fr", "quels sont les points importants de ce document ?", lambda r: [r.choice(PDFS)], True),
    ("fjno_translate", "fr", "traduis ce PDF en anglais", lambda r: [r.choice(PDFS)], True),
    ("fjno_page", "fr", "que dit la page {a} de ce PDF ?", lambda r: [r.choice(PDFS)], True),
    ("fjno_pages", "fr", "résume-moi les pages {a} à {b}", lambda r: [r.choice(PDFS)], True),
    ("fjno_total", "fr", "quel est le montant total de cette facture ?", lambda r: ["facture-mars.pdf"], True),
    ("fjno_analyse", "fr", "analyse ce fichier et dis-moi ce qui ressort", lambda r: [r.choice(TABLES["csv"])], True),
    ("fjno_fix", "fr", "corrige l'orthographe de ce document", lambda r: ["note.docx"], True),
    ("fjno_deck", "fr", "prépare une présentation à partir de ce document", lambda r: [r.choice(PDFS)], True),
    ("fjno_ppt_edit_fr", "fr", "convertis ce PDF en PowerPoint avec du texte modifiable", lambda r: [r.choice(PDFS)], True),
    ("fjno_ppt_lang_fr", "fr", "traduis ce PDF en anglais et livre la présentation en PPTX",
     lambda r: [r.choice(PDFS)], True),
    ("fjno_ppt_edit_en", "en", "turn this PDF into PowerPoint with editable charts", lambda r: [r.choice(PDFS_EN)], True),
    ("fjno_ppt_lang_en", "en", "translate this PDF into French and export it to PPTX",
     lambda r: [r.choice(PDFS_EN)], True),
    ("fjno_mail", "fr", "rédige un mail de réponse à ce courrier", lambda r: [r.choice(PDFS)], True),
    ("fjno_howto", "fr", "comment fusionner deux PDF sur Mac ?", lambda r: [r.choice(PDFS)], False),
    ("fjno_howto2", "fr", "quel outil pour convertir un PDF en image ?", lambda r: [r.choice(PDFS)], False),
    ("fjno_diff", "fr", "quelle différence entre PNG et WebP ?", lambda r: [r.choice(PHOTOS)], False),
    ("fjno_chat", "fr", "mets ta réponse en PDF", lambda r: [r.choice(PDFS)], False),
    ("fjno_text", "fr", "raccourcis ce texte à {px} caractères", lambda r: [r.choice(OFFICE)], False),
    ("fjno_sum_en", "en", "give me a summary of this PDF", lambda r: [r.choice(PDFS_EN)], True),
    ("fjno_translate_en", "en", "translate this PDF into French", lambda r: [r.choice(PDFS_EN)], True),
    ("fjno_page_en", "en", "what is on page {a} of this PDF?", lambda r: [r.choice(PDFS_EN)], True),
    ("fjno_howto_en", "en", "how can I merge two PDFs on Windows?", lambda r: [r.choice(PDFS_EN)], False),
    ("fjno_script_en", "en", "write a Python script that converts a PDF to PNG", lambda r: [r.choice(PDFS_EN)], False),
    # a document Bird made is at hand: a request about its content or its layout is an edit, never an export
    ("fjno_made_add", "fr", "ajoute une partie sur l'export en PDF", lambda r: [r.choice(MADE)], False),
    ("fjno_made_fig", "fr", "place la figure dans le document, après l'introduction", lambda r: [MADE[0], "figure-1.png"], False),
    ("fjno_made_chart", "fr", "intègre le graphique au rapport", lambda r: [MADE[0]], False),
    ("fjno_made_how", "fr", "est-ce que le PDF garde la mise en page ?", lambda r: [r.choice(MADE)], False),
    ("fjno_made_fig_en", "en", "put the figure in the report", lambda r: [MADE[0], "figure-1.png"], False),
]

_NOTE = {"fr": "Fichier joint", "en": "Attached file"}  # the app's own note (birds/web/backends.py)


def names() -> set[str]:
    """The catalogue of a turn that holds a file, on a deployment with Bird's remote computer."""
    return {m.name for m in catalog.MODULES if m.available} | {"file_job"}


def _slots(rng) -> dict:
    a = rng.randint(2, 9)
    b = a + rng.randint(1, 6)
    return {"fmt": rng.choice(["JPG", "PNG", "jpeg", "png"]), "ifmt": rng.choice(["PNG", "JPG", "WebP"]),
            "dpi": rng.choice([100, 150, 200, 300]), "px": rng.choice([640, 800, 1024, 1200, 1600]),
            "a": a, "b": b, "c": b + rng.randint(1, 4)}  # fmt: skip


def _args(tid: str, job: str, slots: dict) -> dict:
    out = {"job": job}
    for k, v in ARGS.get(tid, {}).items():
        v = v.format(**slots).lower().replace("jpeg", "jpg")
        out[k] = int(v) if k in ("dpi", "max_side") else v
    return out


def _hints(text: str, lang: str, files: list[str], rng) -> R.Decision | None:
    """The hints of the turn as the server builds them (router.file_job_base), dropped three times in ten: the
    decision must stand on the words alone."""
    if rng.random() < 0.3:
        return None
    base = R.regex_decision(text, attached=True, lang=lang)
    hit = intents.file_job(text, lang, files)
    if hit is not None and hit.args:
        base.modules = [R.Call("file_job", dict(hit.args)), *(c for c in base.modules if c.tool != "office")]
        base.modules = base.modules[: catalog.MAX_MODULES]
    return base


def _router(text, lang, files, modules, rng, mod, rid) -> dict:
    msgs = R.messages(text, hints=_hints(text, lang, files, rng), lang=lang, names=names())
    msgs.append({"role": "assistant", "content": mod.decision_json({"modules": modules, "agent": "off",
                                                                     "needs_web": False})})  # fmt: skip
    return {"id": rid, "source": mod.SOURCE, "license": mod.LICENSE, "lang": lang, "task": "router",
            "thinking": False, "messages": msgs}  # fmt: skip


def _native(text, lang, files, call, mod, rid) -> dict:
    from birds.filejob_schemas import FILEJOB_SCHEMAS

    tools = mod.BIRD_TOOLS + [t for t in mod.EXTRA_TOOLS if t["function"]["name"] in mod.NATIVE] + list(FILEJOB_SCHEMAS)
    user = text + "\n\n" + "\n".join(f"[{_NOTE[lang]} : pieces-jointes/{f}]" for f in files)
    msgs = [{"role": "system", "content": mod.DEFAULT_SYSTEM[lang]}, {"role": "user", "content": user},
            {"role": "assistant", "content": "", "tool_calls": [{"type": "function", "function": call}]}]
    return {"id": rid, "source": mod.SOURCE, "license": mod.LICENSE, "lang": lang, "task": "tool_call_extra",
            "thinking": False, "tools": tools, "messages": msgs}  # fmt: skip


def records(mod, seed: int = 0, per_template: int = 6, heldout_share: float = 0.12) -> dict:
    """{"train": […], "eval": […], "held": [template ids]}; ``mod`` is scripts/build_tools_mix (its constants)."""
    import bench_filejob as BF

    rng = random.Random(f"{seed}-file-job")
    ids = [t[0] for t in YES + NO]
    held = {t for t in ids if int(hashlib.sha1(f"{seed}{t}".encode()).hexdigest(), 16) % 1000 < heldout_share * 1000 * 2}
    bench = {R.fold(q) for q, *_ in BF.FILEJOB_YES} | {R.fold(q) for q in (*BF.FILEJOB_NO, *BF.OFFERED)}
    out, seen = {"train": [], "eval": [], "held": sorted(held)}, set()
    for tid, lang, job, tpl, pick in YES:
        split = "eval" if tid in held else "train"
        for _ in range(per_template):
            slots = _slots(rng)
            text, files = tpl.format(**slots).rstrip(" ?") + rng.choice(_TAIL[lang]), pick(rng)
            key = R.fold(text)  # one decision per wording: the router never sees the files
            if key in seen or key in bench:
                continue
            args = _args(tid, job, slots)
            call = R.Call("file_job", args)
            try:
                filejobs.check(job, files, {k: v for k, v in args.items() if k != "job"})
            except filejobs.JobError:
                continue
            if catalog.check_args("file_job", args)[0] is None or R.ground(call, text, "", lang) \
                    or R.veto_reason(call, text, attached=True, lang=lang):
                continue
            seen.add(key)
            n = len(out[split])
            out[split].append({**_router(text, lang, files, [{"tool": "file_job", "args": args}], rng, mod,
                                         f"{mod.SOURCE}-{split}-fj{n:06d}"), "template": tid})  # fmt: skip
            if tid in NO_NOTE:
                continue
            out[split].append({**_native(text, lang, files, {"name": "file_job", "arguments": args}, mod,
                                         f"{mod.SOURCE}-{split}-fjn{n:06d}"), "template": tid})  # fmt: skip
    for tid, lang, tpl, pick, read in NO:
        split = "eval" if tid in held else "train"
        for _ in range(per_template):
            text, files = tpl.format(**_slots(rng)), pick(rng)
            key = R.fold(text)
            hit = intents.file_job(text, lang, files)
            if key in seen or key in bench or (hit is not None and hit.args):
                continue  # words the harness would start a job on are never taught as « no job »
            seen.add(key)
            n = len(out[split])
            out[split].append({**_router(text, lang, files, [], rng, mod, f"{mod.SOURCE}-{split}-fjno{n:06d}"),
                               "template": tid})  # fmt: skip
            if read:  # the content of the document: the file is read, never handed to a job
                out[split].append({**_native(text, lang, files, {"name": "read_file", "arguments": {
                    "path": f"pieces-jointes/{files[0]}"}}, mod, f"{mod.SOURCE}-{split}-fjr{n:06d}"), "template": tid})
    return out


def router_items() -> list[dict]:
    """The router's cases (scripts/router_eval.py --file-job): the bench phrases, the catalogue with file_job."""
    import bench_filejob as BF

    item = lambda q, label, expect=None, files=None: {  # noqa: E731
        "family": "file_job", "text": q, "history": None, "label": label, "expect": expect, "tools": ["file_job"],
        "agent": False, "files": list(files or [])}  # the files at hand, as the turn would know them
    out = [item(q, "yes", {"tool": "file_job", "args": dict(want)}, files) for q, want, files in BF.FILEJOB_YES]
    return out + [item(q, "no") for q in BF.FILEJOB_NO]
