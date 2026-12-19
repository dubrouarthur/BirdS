"""Native Office body checks shared by delivery and the offline command."""

from __future__ import annotations

from io import BytesIO


def content_issue(data, ext, manifest, meta, lang="en", *, unplanned_deck=False) -> tuple[str, str] | None:
    """Opening an Office package does not prove its body is populated. Ignore headers, notes and previews."""
    fr = lang == "fr"

    def populated(root):
        for node in root.iter():
            if not isinstance(node.tag, str):
                continue
            tag = node.tag.rsplit("}", 1)[-1]
            if tag == "t" and (node.text or "").replace("\u200b", "").replace("\ufeff", "").strip():
                return True
            if tag in {"blip", "imagedata", "chart", "custGeom", "cxnSp", "relIds"}:
                return True  # A photo, chart or diagram can be the whole content.
        return False

    if ext == "xlsx":
        from birds.harness import workbook_evidence

        return workbook_evidence.issue(data, manifest, lang)
    if ext == "docx":
        from docx import Document

        if not populated(Document(BytesIO(data)).element.body):
            return "empty", "Le corps du document est vide." if fr else "The document body is empty."
    elif ext == "pptx":
        from pptx import Presentation

        slides = Presentation(BytesIO(data)).slides
        body = [populated(slide.element) for slide in slides]
        if not any(body):
            return "empty", "Toutes les diapositives sont vides." if fr else "All slides are empty."
        if unplanned_deck:  # A standalone, non-Bird deck carries no plan to compare against.
            return None
        planned = manifest.get("slides") or []
        n = len(slides)
        if n != len(planned):
            plural = "s" if n > 1 else ""
            return "incomplete", (f"Le fichier contient {n} diapositive{plural} au lieu de {len(planned)}."
                                  if fr else f"The file contains {n} slide{plural} instead of {len(planned)}.")
        if n != meta.get("slides"):
            return "incomplete", ("Le nombre de diapositives diffère du nombre annoncé."
                                  if fr else "The slide count differs from the reported count.")
        # A deliberately blank separator is fine. A missing slide with a declared title is not.
        for i, (present, slide) in enumerate(zip(body, planned, strict=True), 1):
            if not present and slide.get("title"):
                return "incomplete", (f"La diapositive {i} est vide malgré son titre annoncé."
                                      if fr else f"Slide {i} is empty despite its planned title.")
    return None
