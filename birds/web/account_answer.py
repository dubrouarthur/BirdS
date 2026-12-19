"""Finish an existing history entry when its reader left before the answer.

Only a complete, self-contained result can replace a pending account turn.
Unfinished tools, approvals and continuation tokens stay on the ordinary
short-lived replay path. No execution, generation or new conversation here.
"""
from __future__ import annotations

import json
import re
import time

from birds.web.made import SUFFIXES
from birds.web.workspace import crypto
from birds.web.workspace.api import MAX_CONV_JSON

# Mirror the durable parts of app.js handleEvent. Never save the transport
# envelope, temporary thoughts, title tickets or commands for the client.
_ANSWER = (
    "content", "sources", "draft_email", "stop_reason", "awaiting_input", "memo", "images", "charts", "web_images",
    "picture_subject", "code_checks", "widgets", "figures", "sig", "fallback", "reflexion",
)
_PENDING = {"confirm", "error", "work_continue", "agent_slice"}
_DELIVERY = re.compile(r"[^/\\\x00-\x1f]+(?:" + "|".join(map(re.escape, SUFFIXES)) + ")", re.I)


def _pick(data, keys):
    return {k: data[k] for k in keys if k in data}


def _canvas(conv, turn, ref, event, media, now):
    """Match canvas-history.js. Reject stale bases and unsupported edit operations."""
    aid, doc = event["aid"], event["doc"]
    if not ref or aid != ref.get("aid") or not re.fullmatch(r"a[0-9a-f]{12}|l[0-9a-f]{6,20}", aid):
        return False
    if doc.get("kind") not in {"code", "deck", "doc", "sheet"}:
        return False
    state = conv.setdefault("canvas", {"list": {}})
    art = state["list"].setdefault(aid, {"aid": aid, "kind": doc["kind"], "versions": [], "cur": 0})
    versions = art["versions"]
    base = event.get("base")
    made = turn.get("canvasMade")
    if made:
        # The last browser save may already include the final document.
        if (made["aid"] != aid or not versions or versions[-1]["n"] != made["n"]
                or not versions[-1].get("bird") or versions[-1]["doc"] != doc):
            return False
    else:
        if versions and (not base or versions[art["cur"]]["n"] != base or art.get("draft")):
            return False
        n = versions[-1]["n"] + 1 if versions else 1
        version = {"n": n, "doc": doc, "label": str(event.get("label") or "")[:80], "at": now, "bird": True}
        if isinstance(event.get("changes"), list):
            version["changes"] = event["changes"][:12]
        versions.append(version)
        art.update(cur=len(versions) - 1, fresh=True, draft=None)
        turn["canvasMade"] = {"aid": aid, "n": n, "base": base}
    project = event.get("project")
    if project:
        if (doc["kind"] != "code" or not isinstance(project, dict)
                or not re.fullmatch(r"cp_[0-9a-f]{32}", str(project.get("id") or ""))):
            return False
        previous = art.get("project") or {}
        if previous and previous.get("id") != project["id"]:
            return False
        linked = _pick(project, ("id", "branch", "name"))
        if previous.get("auto"):
            linked["auto"] = True
        head = project.get("head")
        if isinstance(head, str) and re.fullmatch(r"[0-9a-f]{40}", head):
            if versions[-1].get("sha") not in (None, head):
                return False
            if any(v.get("sha") == head and v["doc"].get("code") != doc.get("code") for v in versions[:-1]):
                return False
            linked["head"] = versions[-1]["sha"] = head
        art["project"] = linked
    if event.get("open") is not False and (not state.get("active") or state["active"] == aid):
        state["active"] = aid
    for batch in media:
        for pic in batch["media"]:
            if batch["aid"] != aid or len(pic.get("data") or "") > 90_000:
                return False  # a larger picture needs the browser's downscaler
            conv.setdefault("canvasMedia", {})[f"{aid}:{pic['id']}"] = pic
    turn.pop("canvasLive", None)
    turn["answer"]["canvas"] = {**_pick(ref, ("aid", "kind", "hints", "next", "files")),
                               "doc": bool(ref.get("doc")), "version": turn["canvasMade"]["n"]}
    return True


def _files(turn, answer):
    files = turn.setdefault("files", [])
    if any(f.get("nativeEdit") or f.get("wb") for f in files):
        return False
    for file in answer.get("files") or []:
        if not file.get("name") or not isinstance(file.get("data"), str):
            return False
        if len(file["data"]) > 400_000 and not _DELIVERY.fullmatch(file["name"]):
            return False
        if not any(f["name"] == file["name"] and f.get("data") == file["data"] for f in files):
            files.append(file)
    return True


def complete(conv, tid, frames, now):
    """Build the same final answer on a private, freshly decrypted snapshot.

    False means discard the entire snapshot, including any partially built
    canvas. A client may still recover the full original stream.
    """
    turn = conv["turns"][-1]
    resume = turn.get("resume") or {}
    if (conv.get("temp") or conv.get("device") or turn.get("shared") or turn.get("hidden")
            or turn.get("role") != "assistant" or turn.get("mode") != "server"
            or resume.get("id") != tid or resume.get("project") or resume.get("base")
            or turn.get("status") != "error" or (turn.get("error") or {}).get("code") != "dropped"
            or turn.get("confirm") or turn.get("crew")):
        return False
    events = [json.loads(f.removeprefix("data: ")) for f in frames]
    if not events or events[-1]["type"] != "done" or any(e["type"] in _PENDING for e in events):
        return False
    answers = [e for e in events if e["type"] == "answer"]
    finals = [e for e in events if e["type"] == "final"]
    if len(answers) != 1 or len(finals) != 1 or finals[0].get("atelier_pending"):
        return False
    answer = answers[0]
    if (events.index(answer) > events.index(finals[0]) or answer.get("stop_reason", "answer") != "answer"
            or not (answer.get("content") or answer.get("files") or answer.get("canvas"))):
        return False
    if not _files(turn, answer):
        return False
    turn["answer"] = {"content": "", "sources": [], "stop_reason": "answer", **_pick(answer, _ANSWER)}
    artifacts = [e for e in events if e["type"] == "canvas" and e.get("phase") != "stream"]
    media = [e for e in events if e["type"] == "canvas_media"]
    ref = answer.get("canvas")
    if artifacts or media or ref or turn.get("canvasMade"):
        if len(artifacts) != 1 or artifacts[0].get("phase") != "final":
            return False
        if not _canvas(conv, turn, ref, artifacts[0], media, now):
            return False
    steps = {}
    for e in events:
        if e["type"] == "step":
            steps[e["index"]] = e
        elif e["type"] == "usage":
            turn["usage"] = e
            if e.get("model_id"):
                turn["model"] = e["model_id"]
        elif e["type"] == "plan" and e.get("final") and e.get("items"):
            turn["plan"] = e
    if isinstance(answer.get("plan"), dict) and answer["plan"].get("items"):
        turn["plan"] = answer["plan"]
    if turn.get("plan") and not turn["plan"].get("final"):
        turn.pop("plan")
    turn["steps"] = [s for s in steps.values() if s.get("status") != "running"]
    turn.pop("resume")
    turn.update(status="done", error=None, completedFrom=tid)
    return True


def fits(conv):
    def size():
        return len(json.dumps(conv, ensure_ascii=False, separators=(",", ":")).encode())
    if size() <= MAX_CONV_JSON:
        return True
    # The editor can regenerate document thumbnails. Never truncate file bytes.
    for file in conv["turns"][-1]["files"]:
        preview = file.get("preview") or {}
        if preview.get("rendered") and preview.get("media") and file["name"].lower().endswith((".pptx", ".docx")):
            file["preview"] = _pick(preview, ("title", "total"))
    return size() <= MAX_CONV_JSON


def persist(cfg, member, cid, tid, frames, *, expected_rev=None):
    """Single CAS, using the same consent guard, encryption and quotas as a browser PUT."""
    uid = member.id
    row = cfg.store.call("get", uid, {"id": cid})
    if row["rev"] <= 0 or row["id"] != cid or (expected_rev is not None and row["rev"] != expected_rev):
        return False
    conv = crypto.open_(cfg.ring, row["key_id"], crypto.unb64(row["body"]), uid=uid, kind="conv", rid=cid)
    if conv.get("id") != cid or not complete(conv, tid, frames, int(time.time() * 1000)) or not fits(conv):
        return False
    kid, data = crypto.seal(cfg.ring, conv, uid=uid, kind="conv", rid=cid)
    meta = row["meta"]
    if kid != row["key_id"]:
        old = crypto.open_(cfg.ring, row["key_id"], crypto.unb64(meta), uid=uid, kind="meta", rid=cid)
        meta = crypto.b64(crypto.seal(cfg.ring, old, uid=uid, kind="meta", rid=cid)[1])
    max_convs, max_bytes = cfg.quotas.get(member.tier, cfg.quotas["free"])
    result = cfg.store.call("put", uid, {
        **{k: row[k] for k in ("id", "updated", "created", "n", "att", "pin", "arch")},
        "base_rev": row["rev"], "key_id": kid, "meta": meta, "body": crypto.b64(data),
        "max_convs": max_convs, "max_bytes": max_bytes, "_sync_guard": True,
    })
    return result.get("ok") is True
