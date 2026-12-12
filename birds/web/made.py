"""The files Bird delivered earlier in a conversation, at hand again (docs/HARNESS.md § 32).

A document Bird made, a figure a run drew on the remote computer, a converted file: the browser holds them (the
download cards of the answers) and sends them back with the next message, like the attachments. Here they are
checked and written under ``<workspace>/.bird_made/<turn>/<name>`` so that a file job (« convertis-le en PDF »), a
run or a document (« ajoute cette figure au document ») can take them. The deliverable open in the canvas joins them
as it stands now (its current version, built by the same exports as its download buttons).

Nothing here is trusted beyond « a file of this conversation »: the names are reduced to safe basenames of known
types, the bytes are data (a picture is re-encoded before it enters a document, a job reads them on the isolated
remote computer), the count and the sizes are capped, and a file never leaves this folder as a result.
"""

from __future__ import annotations

import base64
import binascii
import re
import shutil
from pathlib import Path

from birds.harness.tools.actions import MADE_DIR, NOW_TURN

MAX_FILES = 8
# what Bird itself delivers (make_document / make_slides / make_sheet, a run's results, a file job's)
SUFFIXES = (".docx", ".pptx", ".xlsx", ".xlsm", ".pdf", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".csv", ".tsv", ".json",
            ".txt", ".md", ".zip")  # fmt: skip
PICTURES = (".png", ".jpg", ".jpeg", ".webp", ".gif")
_B64 = re.compile(r"[A-Za-z0-9+/=]*")
_EXPORT = {"doc": "docx", "deck": "pptx", "sheet": "xlsx"}


def clean(items, sanitize) -> list[dict]:
    """[{name, content (base64), turn}] as the harness takes them: safe names of known types, one entry per name
    (the newest turn's), at most MAX_FILES. ``items``: objects or dicts with name / content / turn."""
    out: dict[str, dict] = {}
    for it in items or []:
        get = it.get if isinstance(it, dict) else lambda k, it=it: getattr(it, k, None)
        name, content, turn = sanitize(str(get("name") or "")), get("content"), get("turn")
        if not name.lower().endswith(SUFFIXES) or not isinstance(content, str) or not content:
            continue
        if not _B64.fullmatch(content):
            continue
        turn = turn if isinstance(turn, int) and not isinstance(turn, bool) and 0 <= turn < NOW_TURN else 0
        if name not in out or out[name]["turn"] < turn:
            out[name] = {"name": name, "content": content, "turn": turn}
    return sorted(out.values(), key=lambda m: -m["turn"])[:MAX_FILES]


def write(workspace: Path, made: list[dict] | None) -> list[str]:
    """The earlier deliverables written under <workspace>/.bird_made/<turn>/ (the folder is emptied first: a
    workspace kept between turns never piles up old copies). Returns their names; an entry that does not decode is
    left out."""
    root = Path(workspace) / MADE_DIR
    if root.is_symlink():
        root.unlink()
    elif root.exists():
        shutil.rmtree(root, ignore_errors=True)
    names = []
    for m in made or []:
        try:
            raw = base64.b64decode(m["content"], validate=True)
        except (binascii.Error, ValueError, KeyError, TypeError):
            continue
        if not raw:
            continue
        d = root / f"{int(m.get('turn') or 0):04d}"
        d.mkdir(parents=True, exist_ok=True)
        (d / m["name"]).write_bytes(raw)
        names.append(m["name"])
    return names


def open_name(canvas: dict | None) -> str:
    """The file name of the deliverable open in the canvas, as its export names it ('' when none can be exported)."""
    doc = (canvas or {}).get("doc") if isinstance(canvas, dict) else None
    if not isinstance(doc, dict) or doc.get("kind") not in _EXPORT:
        return ""
    if doc["kind"] == "sheet":
        if not (doc.get("sheet") or {}).get("columns"):
            return ""
    elif not doc.get("blocks"):
        return ""
    from birds.canvas import export as ex

    fallback = {"deck": "Présentation", "doc": "Document", "sheet": "Tableau"}[doc["kind"]]
    return ex.safe_name(doc.get("title") or fallback, _EXPORT[doc["kind"]])


def pictures_used(doc: dict) -> set[str]:
    used = {p.get("media") for b in doc.get("blocks") or [] for p in b.get("parts") or [] if p.get("t") == "image"}
    cover = doc.get("cover") or {}
    if cover.get("media") and not cover.get("off"):
        used.add(cover["media"])
    return {m for m in used if m}


def export_open(workspace: Path, canvas: dict | None, media: dict[str, str] | None = None) -> tuple[str, int]:
    """The open deliverable as it stands now, written as the newest file of the conversation: (its name, the number
    of its pictures the browser did not send with the message and the file therefore lacks). ('', 0) when there is
    nothing to export or the export fails: the turn goes on without it."""
    name = open_name(canvas)
    if not name:
        return "", 0
    from birds.canvas import export as ex

    doc = canvas["doc"]
    media = {k: v for k, v in (media or {}).items() if isinstance(v, str)}
    try:
        data, _, _ = ex.export(doc, _EXPORT[doc["kind"]], media)
    except Exception:  # noqa: BLE001 - a deliverable that cannot be built is simply not at hand
        return "", 0
    d = Path(workspace) / MADE_DIR / f"{NOW_TURN:04d}"
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_bytes(data)
    missing = len(pictures_used(doc) - set(media)) if doc["kind"] != "sheet" else 0
    return name, missing


def prepare(workspace: Path, request, runner_on: bool) -> dict:
    """Everything of the conversation's earlier work put at hand for this turn: {"made": names, "open": the open
    deliverable's file name or '', "missing": its pictures not sent}. The open deliverable is built only when a
    remote computer can work on it."""
    names = write(workspace, getattr(request, "made", None))
    opened, missing = "", 0
    if runner_on:
        opened, missing = export_open(workspace, getattr(request, "canvas", None), getattr(request, "canvas_media", None))
    return {"made": names, "open": opened, "missing": missing}


def pictures(request) -> list[dict]:
    """The pictures of the conversation a document can take: [{name, turn, raw}] — the ones sent with this message
    (the newest), then those Bird delivered (a run's figure, a converted page), the newest first. ``raw`` is the
    file as received: it is re-encoded before it enters a document (office_media.prepare)."""
    out, seen = [], set()
    for img in getattr(request, "images", None) or []:
        m = re.match(r"^data:image/(?:png|jpeg|webp|gif);base64,([A-Za-z0-9+/=]+)$", str(img.get("url") or ""))
        name = str(img.get("name") or "")
        if m and name and name not in seen:
            seen.add(name)
            out.append({"name": name, "turn": NOW_TURN, "b64": m.group(1), "own": True})
    for m in sorted(getattr(request, "made", None) or [], key=lambda m: -int(m.get("turn") or 0)):
        if m["name"].lower().endswith(PICTURES) and m["name"] not in seen:
            seen.add(m["name"])
            out.append({"name": m["name"], "turn": int(m.get("turn") or 0), "b64": m["content"]})
    return out


def raw_of(picture: dict) -> bytes:
    try:
        return base64.b64decode(picture.get("b64") or "", validate=True)
    except (binascii.Error, ValueError):
        return b""


def job_view(workspace: Path, cfg, attached: bool) -> tuple[list[str], list[list[str]]]:
    """(names, groups) of the files a vetted job could take in this turn, as the agent will see them once it runs
    (tools/actions.job_files / job_tiers): known before the canvas plan, so « exporte en PDF » with a deliverable
    open is the remote computer's job, never a change of the document. ([], []) without Bird Runner."""
    from types import SimpleNamespace

    from birds.harness import runner
    from birds.harness.tools import actions

    if not runner.configured(cfg) or "file_job" not in getattr(cfg, "allowed_tools", ()) \
            or not getattr(cfg, "widgets", True):
        return [], []
    view = SimpleNamespace(workspace=Path(workspace), files=[], attached=bool(attached))
    try:
        return actions.job_files(view), actions.job_tiers(view)
    except OSError:
        return [], []


def with_run_pictures(pictures: list, workspace: Path, files) -> list:
    """``pictures`` with, in front, the pictures a run of THIS turn brought back from the remote computer
    (<workspace>/bird_out/runner): a document made in the same turn may place them by name."""
    from birds.harness.tools.actions import RUNNER_DIR

    out, seen = [], set()
    for rel in reversed([str(f) for f in files or []]):
        path = Path(workspace) / rel
        if RUNNER_DIR in Path(rel).parts and path.suffix.lower() in PICTURES and path.name not in seen:
            try:
                raw = path.read_bytes()[:20_000_000]
            except OSError:
                continue
            seen.add(path.name)
            out.append({"name": path.name, "turn": NOW_TURN, "raw": raw})
    return [*out, *(p for p in pictures or [] if p.get("name") not in seen)]
