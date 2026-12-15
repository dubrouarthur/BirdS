"""Read and patch the submitted Office package in memory. Never rebuild a plan or run embedded code."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import re
import stat
import threading
import time
import zipfile
from contextlib import ExitStack
from pathlib import PurePosixPath
from types import SimpleNamespace
from urllib.parse import unquote, urlsplit

from lxml import etree

from birds.harness.tools.files import ZIP_MAX_BYTES, ZIP_MAX_RATIO

from .native_chart_edit import ChartReadOnly, ChartValues, validate_matrix
from .office_edit import MAX_FILE_B64, MAX_TEXT, NativeBody, _err

_MAX_PARTS = 2_000
_MAX_RESPONSE = 4_350_000  # leave headroom on the hosted deployment, even for an image-heavy file
_MAIN = {"docx": "word/document.xml", "pptx": "ppt/presentation.xml", "xlsx": "xl/workbook.xml"}
_CONTENT = {"docx": "wordprocessingml.document", "pptx": "presentationml.presentation", "xlsx": "spreadsheetml.sheet"}
_UNSAFE = re.compile(r"macroenabled|vbaproject|vbadata|activex|oleobject|attachedtemplate|afchunk|"
                     r"macrosheet|externallink|_xmlsignatures|digital-signature|customui/", re.I)
_FIELDS = re.compile(r"\b(?:DDE(?:AUTO)?|INCLUDETEXT|INCLUDEPICTURE|LINK|MACROBUTTON)\b", re.I)


def _part(name: str) -> str:
    name = unquote(name)
    if (not name or any(ord(c) < 32 for c in name) or "\\" in name or ":" in name
            or any(p in {"", ".", ".."} for p in name.split("/")) or _UNSAFE.search(name)):
        raise ValueError
    return name


def _relationships(root, name: str, main: str) -> None:
    base = PurePosixPath(name).parent.parent
    primary = []
    for rel in root:
        kind, target = rel.get("Type", "").rsplit("/", 1)[-1].lower(), rel.get("Target", "")
        if not kind or not target or _UNSAFE.search(kind):
            raise ValueError
        if rel.get("TargetMode", "Internal") != "Internal":
            # Preserve ordinary citations. A linked image, template or workbook must never be fetched.
            url = urlsplit(target)
            if (rel.get("TargetMode") != "External" or kind != "hyperlink"
                    or url.scheme not in {"https", "http", "mailto"}):
                raise ValueError
            continue
        path = unquote(target.split("#", 1)[0])
        if path.startswith("//"):
            raise ValueError
        parts = [] if path.startswith("/") else list(base.parts)
        for part in path.split("/"):
            if part == "..":
                if not parts:
                    raise ValueError
                parts.pop()
            elif part not in ("", "."):
                parts.append(_part(part))
        if kind == "officedocument":
            primary.append("/".join(parts))
    if name == "_rels/.rels" and primary != [main]:
        raise ValueError


def _check_xml(content: bytes, name: str, ext: str) -> None:
    if len(content) > 8_000_000:
        raise OverflowError
    parser = etree.XMLParser(resolve_entities=False, load_dtd=False, no_network=True,
                             remove_comments=True, remove_pis=True)
    root = etree.fromstring(content, parser)
    if root.getroottree().docinfo.doctype:
        raise ValueError
    if name == "[Content_Types].xml":
        expected = f"application/vnd.openxmlformats-officedocument.{_CONTENT[ext]}.main+xml"
        if [x.get("ContentType") for x in root if x.get("PartName") == "/" + _MAIN[ext]] != [expected]:
            raise ValueError
        if any(_UNSAFE.search(v) for x in root for v in x.attrib.values()):
            raise ValueError
    elif name.lower().endswith(".rels"):
        _relationships(root, name, _MAIN[ext])
    elif name.startswith("word/"):
        # Word can split a field instruction across multiple styled runs.
        fields = "".join(el.text or "" for el in root.iter("{*}instrText"))
        if _FIELDS.search(fields) or any(_FIELDS.search(v) for el in root.iter("{*}fldSimple")
                                         for k, v in el.attrib.items() if k.endswith("}instr")):
            raise ValueError


def _check_package(data: bytes, ext: str, remaining: list[int] | None = None) -> None:
    """Check all parts before an Office parser or the optional renderer receives them, including chart data."""
    if not data.startswith(b"PK\x03\x04"):
        raise ValueError
    if remaining is None:
        remaining = [_MAX_PARTS, ZIP_MAX_BYTES]
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        infos = archive.infolist()
        size = sum(i.file_size for i in infos)
        packed = max(1, sum(i.compress_size for i in infos))
        remaining[0] -= len(infos)
        remaining[1] -= size
        if min(remaining) < 0 or (size > 2_000_000 and size > packed * ZIP_MAX_RATIO):
            raise OverflowError
        if not {"[Content_Types].xml", "_rels/.rels", _MAIN[ext]} <= set(archive.namelist()):
            raise ValueError
        seen = set()
        for item in infos:
            name = _part(item.orig_filename.removesuffix("/"))
            key = name.casefold()
            if (key in seen or stat.S_ISLNK(item.external_attr >> 16) or item.flag_bits & 1
                    or item.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
                raise ValueError
            seen.add(key)
            if item.is_dir():
                continue
            content = archive.read(item)  # checks the local header, overlap and CRC
            if key.endswith(".xlsx") and ext != "xlsx" and "/embeddings/" in key:
                _check_package(content, "xlsx", remaining)
            elif "/embeddings/" in key or content.startswith((b"\xd0\xcf\x11\xe0", b"PK\x03\x04")):
                raise ValueError
            elif key.endswith((".xml", ".rels", ".vml")):
                _check_xml(content, name, ext)
            elif not (key.endswith((".png", ".jpeg", ".jpg", ".gif", ".bmp", ".tif", ".tiff", ".emf", ".wmf", ".webp"))
                      or re.fullmatch(r"(ppt|word)/printersettings/printersettings\d+\.bin", key)):
                raise ValueError


def _preview(body, settings, encoded: str, request):
    from birds.harness import runner

    from . import accounts, canvas_work, chat_runner, delivery_previews, workspace_access
    from .backends import RunContext

    if request is None or canvas_work.asks_runs(body, settings):
        return None
    ctx = RunContext(emit=lambda _: None, cancel=threading.Event(), sign=lambda _: "", deadline=time.monotonic() + 90)
    state = request.app.state
    member = state.account_of(request)
    if member is None and request.cookies.get(accounts.COOKIE):
        return None  # An unresolved session is not permission to send a private file to a shared machine.
    with ExitStack() as stack:
        cfg = SimpleNamespace(runner_url=settings.runner_url, runner_token=settings.runner_token, runner_ask=False)
        if member is not None:
            # Editing is local. Only the optional render needs a fresh zero-unit plan read.
            policy = state.accounts.policy(member)
            if policy is None:
                return None
            usage = state.accounts.usage(member, policy, state.quota_clock(), fresh=True)
            if usage is None or usage.plan is None:
                return None
            access = usage.plan.access
            if not access.chat or not access.files:
                return None
            if access.sandbox is True:
                grant = workspace_access.from_quota(member, usage)
                if not grant or not grant.required:
                    return None
                chat_runner.attach(ctx, request, settings, grant, SimpleNamespace(conversation_id=None), stack)
                cfg.runner_url = cfg.runner_token = None
                cfg.runner_lease = ctx.runner_lease
        if not runner.configured(cfg):
            return None
        return delivery_previews.render_revision({"name": body.name, "data": encoded}, cfg, ctx, body.lang)


def _bytes(value) -> int:
    return len(json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode())


def apply(body: NativeBody, settings, *, request=None) -> dict:
    lang = body.lang == "en"
    ext = PurePosixPath(body.name).suffix[1:].lower()
    if ext not in {"docx", "pptx"} or re.search(r"[\\/:\x00-\x1f]", body.name):
        raise _err(415, "bad_file", "Choose a DOCX or PPTX file." if lang else "Choisissez un fichier DOCX ou PPTX.")
    limit = min(MAX_FILE_B64 * 3 // 4, settings.max_inline_file_bytes)
    try:
        chart_edit = False
        for edit in body.edits:
            if "chartValues" in edit:
                if ext != "pptx":
                    raise ValueError
                chart_edit = True
                validate_matrix(edit["chartValues"])
        raw = base64.b64decode(body.data, validate=True)
        if len(raw) > limit or _bytes(body.edits) > MAX_TEXT * 4:
            raise OverflowError
        ids = [e.get("id") for e in body.edits]
        if (any(not isinstance(i, str) or not i or len(i) > 160 for i in ids) or len(set(ids)) != len(ids)
                or any(isinstance(v, (list, dict)) for e in body.edits for k, v in e.items() if k not in ("inline", "chartValues"))):
            raise ValueError
        inline_count = 0
        for edit in body.edits:
            ranges = edit.get("inline", [])
            if not isinstance(ranges, list) or len(ranges) > 500:
                raise ValueError
            inline_count += len(ranges)
            if inline_count > 2000 or any(not isinstance(span, dict) or set(span) - {
                "start", "end", "bold", "italic", "underline", "color", "size",
            } or any(isinstance(v, (list, dict)) for v in span.values()) for span in ranges):
                raise ValueError
        digest = hashlib.sha256(raw).hexdigest()
    except OverflowError:
        raise _too_large(lang) from None
    except ChartValues:
        raise _bad_chart_values(lang) from None
    except (ValueError, TypeError, RecursionError):
        raise _invalid(lang) from None
    if (body.edits or body.sha256) and digest != (body.sha256 or "").lower():
        raise _err(409, "version_mismatch", "Reopen the file before editing." if lang else
                   "Rouvrez le fichier avant de le modifier.")
    if ext == "pptx":
        from . import native_slides as handler
    else:
        from . import native_word as handler
    try:
        try:
            _check_package(raw, ext)
        except ValueError:
            if chart_edit:
                raise ChartReadOnly from None
            raise
        backgrounds = {}
        if ext == "pptx":
            data, blocks = handler.process(raw, body.edits, backgrounds=backgrounds)
        else:
            data, blocks = handler.process(raw, body.edits)
        if len(data) > limit:
            raise OverflowError
        result = {"blocks": blocks, "sha256": hashlib.sha256(data).hexdigest(),
                  "kind": "slides" if ext == "pptx" else "document"}
        if body.edits:
            _check_package(data, ext)
            result["data"] = base64.b64encode(data).decode("ascii")
        if ext == "pptx":
            # Blank slides have no blocks. The actual page size also matters when no render is available.
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                (width, height), names = handler._slides(archive)
                if theme := handler.bird_theme(archive, names):
                    from . import native_cover

                    result["theme"] = theme
                    if covers := native_cover.options(archive, data, (width, height), names, theme):
                        result["covers"] = list(covers)
            result.update(total=len(names), aspect=width / height, widthPt=width / 12_700, backgrounds=backgrounds)
        response_size = _bytes(result)
        if response_size > _MAX_RESPONSE and any("thumb" in b or "thumbnail" in b for b in blocks):
            # Keep the original media in the download. Only the optional editor previews are expendable.
            for block in blocks:
                block.pop("thumb", None)
                block.pop("thumbnail", None)
            response_size = _bytes(result)
        if response_size > _MAX_RESPONSE and any("chart" in b for b in blocks):
            for block in blocks:
                for key in ("chart", "chartEditable", "chartMin", "chartMax"):
                    block.pop(key, None)
            response_size = _bytes(result)
        if response_size > _MAX_RESPONSE:
            raise OverflowError
    except OverflowError:
        raise _too_large(lang) from None
    except ChartReadOnly:
        raise _err(422, "chart_read_only",
                   "This chart cannot be edited safely. Use a simple chart with its own local worksheet." if lang else
                   "Ce graphique est en lecture seule. Utilisez un graphique simple avec son propre classeur intégré.") from None
    except ChartValues:
        raise _bad_chart_values(lang) from None
    except Exception:  # noqa: BLE001 - malformed package, unsupported edit or library error, no reflected content
        raise _invalid(lang) from None
    if body.edits:
        try:
            preview = _preview(body, settings, result["data"], request)
            if (preview and preview.get("kind") == result["kind"]
                    and response_size + _bytes(preview) + 12 <= _MAX_RESPONSE):
                result["preview"] = preview
        except Exception:  # noqa: BLE001 - a failed optional render never invalidates the verified download
            pass
    return result


def _bad_chart_values(en):
    return _err(422, "chart_values", "Keep the original number of points and check the values and axis limits." if en else
                "Conservez le nombre de points initial et vérifiez les valeurs et les limites des axes.")


def _invalid(en):
    return _err(422, "invalid_office", "This file or edit is unsupported." if en else
                "Bird ne peut pas appliquer cette modification à ce fichier.")


def _too_large(en):
    return _err(413, "too_large", "This file is too large to edit." if en else
                "Ce fichier est trop volumineux pour être modifié.")
