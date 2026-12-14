"""Return the native Office outputs of one still-open work-docs MCP session to its chat."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import time
from contextlib import ExitStack
from io import BytesIO
from pathlib import Path, PurePosixPath
from types import SimpleNamespace

from birds.engine import catalog, execute, store
from birds.envs import public_web
from birds.harness import guard
from birds.harness.agent import Step
from birds.harness.tools.files import read_sources

_NATIVE = {"make_deck": ("pptx", "deck"), "make_word": ("docx", "document"), "make_excel": ("xlsx", "workbook")}
_EDITS = ("edit_office_file", "run_office_script")
_OUTPUT = PurePosixPath("bird_out")


def pdf_pair(tool, step) -> tuple[str, str] | None:
    """Only the native writer's own optional PDF is allowed to fail separately."""
    ext, slot = _NATIVE[tool]
    meta = step.info.get(slot) or {}
    name = meta.get("file")
    if (ext not in ("docx", "xlsx") or meta.get("unchanged")
            or not (meta.get("pdf") is True or step.arguments.get("pdf") is True)
            or not isinstance(name, str) or not name.endswith("." + ext) or PurePosixPath(name).name != name):
        return None
    return str(_OUTPUT / name), str((_OUTPUT / "runner" / name).with_suffix(".pdf"))


def missing_pdf(tool, info, text, lang):
    """Replace the writer's opening claim, retaining its checks and revision guidance."""
    meta = info[_NATIVE[tool][1]]
    meta.update(pdf=False, pdf_missing=True)
    name = guard.redact(meta["file"])
    note = (f"Fichier modifiable conservé ({name}). PDF non joint. Signale cette limite."
            if lang == "fr" else f"Editable file saved ({name}). PDF not attached. Mention this limitation.")
    _, newline, checks = text.partition("\n")
    return note + newline + checks


def _content_issue(data, ext, manifest, meta, lang="en") -> tuple[str, str] | None:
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


def preview_digest(tool, data, meta, preview):
    """Bind the action, checks, ordered pages and captions to the download inside the sealed call record."""
    digest = hashlib.sha256(hashlib.sha256(data).digest())
    fields = ("file", "version", "pages", "slides", "checked", "defects", "rendered")
    evidence = (tool, {k: meta[k] for k in fields if k in meta}, preview)
    # Stream individual JSON values. Never duplicate a whole deck's base64 payload.
    encoder = json.JSONEncoder(sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    for chunk in encoder.iterencode(evidence):
        digest.update(chunk.encode())
    return digest.hexdigest()


def draft_issue(tool, info, files, workspace, lang) -> tuple[str, str] | None:
    """Check only the writer's new output, before replying to the CLI. Never run its script or build a preview."""
    from birds.canvas import officemap
    from birds.harness import deckcode

    ext, slot = _NATIVE[tool]
    try:
        meta = info[slot]
        path = _OUTPUT / meta["file"]
        if (path.parent != _OUTPUT or path.suffix.lower() != "." + ext or path.name != meta["file"]
                or not any(f["name"] == str(path) for f in files)):
            raise ValueError
        data = (workspace / path).read_bytes()
        officemap.check_zip(data)
        manifest = {}
        if ext == "pptx":
            embedded = deckcode.embedded(data)
            if not embedded:
                raise ValueError
            manifest = embedded[1]
        problem = _content_issue(data, ext, manifest, meta, lang)
    except Exception:  # No parser diagnostics or file text in a tool response.
        return "office_unreadable", ("Fichier non livré. Impossible de vérifier son contenu." if lang == "fr"
                                     else "File not delivered. Its contents could not be verified.")
    if problem:
        issue, reason = problem
        hint = (f'Brouillon non livré. Correction possible avec {tool}, path="{path.name}" et replace ou code.'
                if lang == "fr" else f'Draft not delivered. To revise, use {tool} with path="{path.name}" and replace or code.')
        return "office_" + issue, guard.redact(f"{reason} {hint}")
    if isinstance(info.get("preview"), dict) and meta.get("rendered") is True:
        try:
            info["preview_digest"] = preview_digest(tool, data, meta, info["preview"])
        except (TypeError, ValueError, RecursionError):
            info.pop("preview", None)  # A malformed optional preview must not block a verified file.
    return None


def _preview(tool, info, meta, manifest, ext, data):
    """Rebuild from the rendering of this call only. Never replay a model argument or rerun a script."""
    from PIL import Image

    from birds.harness import deckrender, docrender

    if tool in _NATIVE and meta.get("rendered") is not True:
        if ext == "xlsx":
            try:
                grid = docrender.grid_preview(data, manifest.get("lang", "fr"))
                return grid if grid["pages"] else None
            except Exception:
                pass  # An optional excerpt may be unavailable even for a verified workbook.
        return None
    try:
        prev = info["preview"]
        if not isinstance(prev, dict) or prev.get("rendered") is not True:
            return None
        slides = ext == "pptx"
        total = len(manifest["slides"]) if slides else manifest["pages"]
        if (type(total) is not int or total <= 0 or type(prev["total"]) is not int or prev["total"] != total
                or prev["kind"] != ("slides" if slides else "document")):
            return None
        if tool in _NATIVE:
            reported = meta.get("slides" if slides else "pages")
            if type(reported) is not int or reported != total:
                return None
        if not info.get("preview_digest") or info["preview_digest"] != preview_digest(tool, data, meta, prev):
            return None
        pages = [s["shapes"][0] for s in prev["slides"]] if slides else prev["pages"]
        keys = [p["img"] for p in pages]
        if len(keys) != min(total, 30 if slides else docrender.MAX_PAGES):
            return None
        if tool in _NATIVE and manifest.get("preview_keys") != keys:
            return None
        images = [base64.b64decode(prev["media"][k], validate=True) for k in keys]
        # A renderer can return a truncated scan before the preview hashes are
        # created. Decode at reduced resolution without rewriting the images.
        for img in images:
            with Image.open(BytesIO(img), formats=["JPEG"]) as page:
                page.draft("L", (128, 128))
                page.load()
        if slides:
            result = deckrender.preview(manifest, images)
            result["total"] = total
            rebuilt = [s["shapes"][0] for s in result["slides"]]
        else:
            texts = [p.get("alt", "") for p in pages]
            result = docrender.preview(manifest, docrender.Rendered(images, texts=texts, pages=total), ext)
            rebuilt = result["pages"]
        if [p["img"] for p in rebuilt] == keys:
            return result
    except (TypeError, ValueError, KeyError, AttributeError, IndexError, OSError, SyntaxError, RecursionError,
            Image.DecompressionBombError):
        pass
    return None


def _office_info(tool, info, path, data):
    from birds.canvas import officecode, officemap
    from birds.harness import deckcode, doccode

    ext = path.suffix[1:].lower()
    expected, slot = _NATIVE.get(tool, (ext, "office"))
    meta = info[slot]
    if ext != expected or meta["file"] != path.name:
        raise ValueError
    officemap.check_zip(data)
    if officecode.validate(data, ext):
        raise ValueError
    problems = deckcode.package_problems(data) if ext == "pptx" else doccode.package_problems(data, ext)
    if problems:
        raise ValueError
    # Keep only public rendering metadata. A sealed call may contain the original request, code and file contents.
    safe = {"file": path.name}
    for key in ("version", "pages", "slides", "layouts", "defects", "pdf", "pdf_missing"):
        if type(meta.get(key)) in (int, bool):
            safe[key] = meta[key]
    out = {"engine": True, slot: safe}
    if tool in _NATIVE:
        writer = deckcode if ext == "pptx" else doccode
        embedded = writer.embedded(data)
        if not embedded or embedded[1].get("fp") != writer.fingerprint(data):
            raise ValueError
        if issue := _content_issue(data, ext, embedded[1], meta):
            return {"issue": issue[0]}
        preview = _preview(tool, info, meta, embedded[1], ext, data)
        safe["rendered"] = bool(preview and preview.get("rendered"))
        # A capped excerpt is useful, but cannot prove a full layout check.
        if ext in ("docx", "pptx"):
            pages = "slides" if ext == "pptx" else "pages"
            defects = embedded[1].get("defects")
            if isinstance(defects, list):
                safe["defects"] = max(safe.get("defects", 0), len(defects))
            safe["checked"] = (meta.get("checked") is True and safe["rendered"]
                               and type(meta.get("defects")) is int and meta["defects"] == 0 and defects == []
                               and len(preview[pages]) == preview["total"])
        if preview:
            out["preview"] = preview
    elif ext in ("docx", "pptx"):
        # Only the sealed result of this exact copy. Rebuild the public preview
        # rather than returning an internal call record or arbitrary media.
        prev = info.get("preview")
        safe.update(checked=False, rendered=False)
        if info.get("preview_fkey") != execute._fkey(data) or not isinstance(prev, dict):
            return out
        manifest = {"title": path.stem, "pages": prev.get("total")}
        if ext == "pptx":
            from pptx import Presentation

            count = len(Presentation(BytesIO(data)).slides)
            slides = prev.get("slides")
            if (not isinstance(slides, list) or count != len(slides)
                    or not all(isinstance(s, dict) for s in slides)):
                return out
            manifest["slides"] = [{"title": str(s.get("title") or "")[:160]} for s in slides]
        preview = _preview(tool, info, meta, manifest, ext, data)
        if preview and (ext == "pptx" or len(preview["pages"]) == preview["total"]):
            out["preview"] = preview
            safe["rendered"] = True
            safe.pop("checked")  # Rendering an edit does not certify its layout.
    return out


def _mark_final_edit(row, ordered, calls, steps):
    """Mark one uninterrupted edit of a selected document, preserving every file for the final checks."""
    from birds.harness import officetools

    source = (row.get("context") or {}).get("office_revision")
    files = row["state"]["files"]
    if len(ordered) < 2 or not isinstance(source, str) or not files.get(source, {}).get("own"):
        return
    if re.search(r"\b(?:versions|variantes?|variants?|copies|fichiers|files|alternatives?|interm[ée]diaires?|"
                 r"intermediate|each step|chaque [ée]tape)\b", row["request"], re.I):
        return
    original = PurePosixPath(source).name
    stem, ext, version = officetools.family(original)
    if ext not in (".docx", ".pptx"):
        return
    for rel in ordered:
        cid = files[rel]["call"]
        _, tool, info = steps[cid]
        widgets = calls[cid].get("widgets")
        if tool not in _EDITS or not isinstance(widgets, list) or len(widgets) != 1:
            return
        # "from" is Bird's own report after reopening the file. A numbered name alone
        # cannot distinguish two edits of one revision from two independent branches.
        report = widgets[0]
        meta = info["office"]
        if (not isinstance(report, dict) or report.get("type") != "officeedit" or report.get("name") != original
                or report.get("file") != meta["file"] or report.get("how") not in ("operations", "script")
                or report.get("from") != version or report.get("version") != version + 1
                or meta.get("version") != version + 1 or report.get("refused") != [] or report.get("lost") != ""
                or officetools.family(meta["file"]) != (stem, ext, version + 1)):
            return
        version += 1
    meta["supersedes"] = list(ordered)[:-1]


def _read(db, row):
    from birds.harness import deckcode

    files = row["state"]["files"]
    inputs = {f["fkey"] for f in files.values() if f.get("own")}
    calls, outputs, steps, companions = {}, {}, {}, {}
    remaining = min(store.MAX_FILE, row["limits"]["file_bytes"])
    for rel, item in files.items():
        path = PurePosixPath(rel)
        ext = path.suffix.lower()
        if item.get("own") or ext not in (".docx", ".pptx", ".xlsx", ".pdf"):
            continue
        cid, key, size = item["call"], item["fkey"], item["size"]
        if not store.CALL_ID.fullmatch(cid) or not store.FKEY.fullmatch(key):
            raise ValueError
        if cid not in calls:
            calls[cid] = db.get_call(row["owner"], row["tid"], cid)
        rec = calls[cid]
        if rec["call_id"] != cid:
            raise ValueError
        tool, step = rec["bird"], rec["step"]
        if tool not in _NATIVE and tool not in _EDITS:
            continue
        # A draft refused by the MCP content check remains available to its writer for revision.
        # Verify it independently and retain the precise issue, never the download or its PDF.
        refused = (rec["status"] == "error" and tool in ("make_word", "make_deck")
                   and step.get("error") in ("office_empty", "office_incomplete"))
        if ((not refused and (rec["status"] != "done" or step.get("error")))
                or step["decision"] not in ("allow", "confirmed")):
            continue
        if rec["tool"] != tool or step["tool"] != tool or catalog.PARENT[tool] not in row["tools"]:
            raise ValueError
        context = row.get("context", {})
        if context.get("office_pair") is True:
            if tool not in ("make_word", "make_deck"):
                raise ValueError
        elif context.get("office_subject", tool) != tool:
            raise ValueError
        parent = _OUTPUT / "runner" if ext == ".pdf" else _OUTPUT
        if path.parent != parent or path.name.startswith(".") or str(path) != rel or not execute._rel_ok(rel):
            raise ValueError
        if key in inputs or {"name": rel, "fkey": key, "size": size} not in rec["files"]:
            raise ValueError
        if type(size) is not int or not 0 < size <= remaining:
            raise ValueError
        remaining -= size
        data = db.get_file(row["owner"], row["tid"], key)
        if len(data) != size or execute._fkey(data) != key:
            raise ValueError
        if ext == ".pdf":
            if cid in companions or not data.startswith(b"%PDF-") or not data.rstrip().endswith(b"%%EOF"):
                raise ValueError
            companions[cid] = path.name
        else:
            if cid in steps:
                raise ValueError
            info = _office_info(tool, step["info"], path, data)
            if refused and step["error"] != "office_" + info.get("issue", ""):
                raise ValueError
            steps[cid] = (step["generation"], tool, info)
        outputs[rel] = (step["generation"], ext == ".pdf", data, cid)
    for cid, name in companions.items():
        _, tool, info = steps[cid]
        if "issue" in info:
            continue  # Its PDF will also be excluded.
        if tool not in ("make_word", "make_excel"):
            raise ValueError
        meta = info[_NATIVE[tool][1]]
        if meta.get("pdf") is not True or PurePosixPath(meta["file"]).with_suffix(".pdf").name != name:
            raise ValueError
    # JSON object order is not reliable in a store. Deliver revisions in tool order, each PDF after its source.
    rejected = {cid for cid, (_, _, info) in steps.items() if "issue" in info}
    by_turn = sorted(outputs.items(), key=lambda pair: pair[1][:2])
    # Validate every call above, including reissues. Keep all steps and the first verified copy
    # with its own preview. A repeated title or an explicit edit is never evidence of a retry.
    ordered, seen = {}, {}
    multiple = sum(tool == "make_deck" for _, tool, _ in steps.values()) > 1
    for rel, (_, _, data, cid) in by_turn:
        if cid in rejected:
            continue
        _, tool, info = steps[cid]
        if multiple and tool == "make_deck" and info["deck"].get("version") == 1:
            key = deckcode.reissue_key(info["deck"]["file"], data)
            if key is not None:
                rendered = bool(info.get("preview"))
                if key in seen:
                    prior, has_preview = seen[key]
                    if has_preview or not rendered:
                        continue
                    del ordered[prior]
                seen[key] = rel, rendered
        ordered[rel] = data
    _mark_final_edit(row, ordered, calls, steps)
    return ordered, sorted(steps.values(), key=lambda s: s[0])


def _write(root, outputs):
    """Never follow a symlink or replace a file. Roll back this collection only on failure."""
    with ExitStack() as stack, ExitStack() as rollback:
        def directory(name, parent=None):
            if parent is not None:
                try:
                    os.mkdir(name, mode=0o700, dir_fd=parent)
                except FileExistsError:
                    pass
            fd = os.open(name, os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            stack.callback(os.close, fd)
            return fd

        out = directory("bird_out", directory(root))
        for rel, data in outputs.items():
            path = PurePosixPath(rel)
            parent = out if path.parent == _OUTPUT else directory("runner", out)
            fd = os.open(path.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=parent)
            rollback.callback(os.unlink, path.name, dir_fd=parent)
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
        rollback.pop_all()


def collect(db, tid, owner_key, workspace, run) -> int:
    """Collect before revocation. Keep the CLI's answer, status and diagnostics unchanged."""
    try:
        if not store.TID.fullmatch(tid) or not store.OWNER.fullmatch(owner_key):
            raise ValueError
        row, _, revoked = db.load_session(tid)
        if revoked or row["owner"] != owner_key or row["tid"] != tid or row["mode"] != "work-docs":
            raise ValueError
        if row["exp"] <= time.time():
            raise ValueError
        outputs, steps = _read(db, row)
        names = {str(f).casefold() for f in run.files}
        for rel in outputs:
            if rel.casefold() in names:
                raise ValueError
            names.add(rel.casefold())
        sources = []
        for url in row["state"]["sources"]:
            if not public_web.publishable_source(url):
                break  # preserve numbering even when an unsafe source has to be dropped
            sources.append(url)
        titles = read_sources(SimpleNamespace(sources=sources, fetched=row["state"].get("fetched")))
        if outputs:
            _write(Path(workspace), outputs)
    except Exception:
        raise ValueError("office_delivery") from None

    run.files.extend(outputs)
    run.sources.extend(url for url in sources if url not in run.sources)
    for entry in titles:
        run.source_titles.setdefault(entry["url"], guard.redact(entry["title"])[:160])
    issues, missing_preview = {}, {}
    for _, tool, info in steps:
        # A subsequent successful correction supersedes a rejected draft of the same format.
        if "issue" in info:
            issues[tool] = info["issue"]
            continue
        issues.pop(tool, None)
        if tool != "make_deck" or str(_OUTPUT / info["deck"]["file"]) in outputs:
            missing_preview[tool] = not info.get("preview")
        match = next((s for s in run.steps if not s.error and s.tool.removeprefix("mcp__bird__") == tool
                      and not any(k in s.info for k in ("deck", "document", "workbook", "office"))), None)
        if match is None:
            run.steps.append(Step(len(run.steps), tool, {}, info=info))
        else:
            match.tool = tool
            # The original info is also held by an already emitted public CLI event.
            match.info = {k: v for k, v in match.info.items() if not k.startswith("preview")}
            match.info.update(info)
    if issues:
        run.report["office_delivery_issues"] = issues
    if any(missing_preview.values()):
        run.report["office_preview_missing"] = True
    return len(outputs)
