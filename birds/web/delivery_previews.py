"""Associate previews by the file actually written, even among images, scripts, PDFs and multiple versions."""
from __future__ import annotations

import base64
import secrets
from pathlib import Path

_TYPES = {".docx": "document", ".pptx": "slides", ".xlsx": "sheet"}
_NATIVE = {"make_word": "document", "make_excel": "workbook", "make_deck": "deck"}
_LEGACY = {"make_document": ".docx", "make_sheet": ".xlsx", "make_slides": ".pptx"}


def delivery_cards(run, outputs: list[tuple[str, dict]]) -> list[dict]:
    """Collapse repeated creations and verified edit chains, leaving the agent's files and steps intact."""
    from birds.harness import deckcode

    if len(outputs) < 2:
        return [entry for _, entry in outputs]
    created = set()
    for step in run.steps:
        if not step.error and step.tool in ("edit_office_file", "run_office_script"):
            # The last copy can still be withheld or too large after collection. Never
            # hide the previous download in that case, or lend its preview to the final one.
            info = step.info or {}
            meta = info.get("office")
            if (info.get("engine") and isinstance(meta, dict) and meta.get("supersedes")
                    and outputs[-1][0] == "bird_out/" + meta.get("file", "")
                    and meta["supersedes"] == [rel for rel, _ in outputs[:-1]]
                    and all(entry.get("data") and not entry.get("error") for _, entry in outputs)):
                return [outputs[-1][1]]
        if step.error or step.tool != "make_deck":
            continue
        deck = (step.info or {}).get("deck")
        if isinstance(deck, dict) and deck.get("version") == 1 and isinstance(deck.get("file"), str):
            created.add("bird_out/" + deck["file"])
    cards, seen = [], {}
    for rel, entry in outputs:
        # A runner export, explicit version or failed download keeps its own card.
        if len(created) > 1 and rel in created and rel == "bird_out/" + entry["name"] and entry.get("data"):
            key = deckcode.reissue_key(entry["name"], base64.b64decode(entry["data"], validate=True))
            if key and key in seen:
                first = seen[key]
                preview = entry.get("preview")
                if preview and (not first["preview"] or
                                (preview.get("rendered") and not first["preview"].get("rendered"))):
                    first["preview"] = preview
                continue
            if key:
                seen[key] = entry
        cards.append(entry)
    return cards


def delivered_previews(run) -> tuple[dict, str | None]:
    from .backends import written_preview

    files = {str(f) for f in run.files if Path(f).parent == Path("bird_out")}
    matched, legacy, revision = {}, {}, None
    for step in run.steps:
        if step.error:
            continue
        tool, info = step.tool, getattr(step, "info", None) or {}
        if tool in ("edit_office_file", "run_office_script"):
            name = (info.get("office") or {}).get("file")
            if name and f"bird_out/{name}" in files and Path(name).suffix.lower() in (".docx", ".pptx"):
                revision = f"bird_out/{name}"
                matched.pop(revision, None)
                preview = info.get("preview")
                if (isinstance(preview, dict) and preview.get("rendered") is True
                        and preview.get("kind") == _TYPES[Path(name).suffix.lower()]):
                    matched[revision] = preview
            continue
        if tool not in _LEGACY and tool not in _NATIVE:
            continue
        name = info.get("preview_file") or (info.get(_NATIVE.get(tool)) or {}).get("file")
        preview = written_preview(tool, step.arguments, info)
        if not name and tool in _LEGACY:
            legacy.setdefault(_LEGACY[tool], []).append(preview)
        elif name:
            rel = f"bird_out/{name}"
            # Later attempts invalidate earlier previews, even if a renderer failed.
            matched.pop(rel, None)
            kind = (preview or {}).get("kind")
            ext = Path(name).suffix.lower()
            if rel in files and (kind == _TYPES.get(ext) or (ext == ".xlsx" and kind == "document")) and preview:
                matched[rel] = preview
    # Older saved turns did not name the output in their step metadata. Only an unambiguous pair is safe.
    for ext, candidates in legacy.items():
        possible = [f for f in files if f.lower().endswith(ext)]
        if len(candidates) == len(possible) == 1 and possible[0] != revision and candidates[0]:
            matched.setdefault(possible[0], candidates[0])
    return matched, revision


def render_revision(entry, cfg, ctx, lang) -> dict | None:
    """At most one new rendering per turn, only for a native Office edit that has no preview of its own."""
    try:
        raw = base64.b64decode(entry["data"], validate=True)
    except (ValueError, KeyError, TypeError):
        return None
    return render_copy(entry["name"], raw, cfg, lang, lambda: 0 if ctx.cancel.is_set() else ctx.seconds_left())


def render_copy(name, raw, cfg, lang, remaining) -> dict | None:
    """Render the checked output bytes in a fresh directory, within the current turn's budget."""
    from birds.harness import runner

    if (not runner.configured(cfg) or getattr(cfg, "runner_ask", None) is not False
            or remaining() < 60):
        return None
    try:
        from birds.canvas import officecode
        from birds.harness import deckrender, docrender

        ext = Path(name).suffix.lower().lstrip(".")
        if ext not in ("docx", "pptx"):
            return None
        if officecode.validate(raw, ext):
            return None
        # A fresh isolated directory prevents collisions with previous generations, uploads or console jobs.
        session, src = secrets.token_hex(20), "out." + ext
        runner.put_file(cfg, session, src, raw)
        if remaining() < 45:
            return None
        res = runner.execute(cfg, docrender.program(src, lang, keep_pdf=False), session=session, timeout=25)
        if res.get("exit_code") != 0 or remaining() <= 0:
            return None
        render = docrender.unpack(runner.get_file(cfg, session, "render.zip"))
        if not render.jpegs or len(render.jpegs) != min(render.pages, docrender.MAX_PAGES):
            return None
        title = Path(name).stem
        if ext == "pptx":
            slides = [{"title": " ".join(t.split())[:160]} for t in render.texts]
            preview = deckrender.preview({"title": title, "slides": slides}, render.jpegs)
            preview["total"] = render.pages
            return preview
        return docrender.preview({"title": title}, render, ext)
    except Exception:  # noqa: BLE001 - a missing preview cannot block the verified original download
        return None
