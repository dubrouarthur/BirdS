"""Contract of a browser-independent result and the limits of writing one."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")

from birds.web import account_answer
from birds.web.workspace import crypto
from birds.web.workspace.api import WorkspaceConfig
from birds.web.workspace.store import MemoryWorkspace

AID = "a0123456789ab"
TID = "detached"
DOC = {"kind": "code", "title": "Loire", "code": {"lang": "html", "text": "<h1>Chambord</h1>"}}
CANVAS = {"type": "canvas", "phase": "final", "aid": AID, "doc": DOC, "label": "Création"}
REF = {"aid": AID, "kind": "code", "version": 1}
ANSWER = {"type": "answer", "content": "Quatre châteaux", "sources": []}
END = {"type": "final", "pending": []}
DONE = {"type": "done"}


def pending():
    return {"id": "c1", "turns": [{"role": "user", "content": "Crée un site."}, {
        "role": "assistant", "mode": "server", "id": "a1", "status": "error",
        "error": {"code": "dropped"}, "resume": {"id": TID},
    }]}


def frames(*events):
    return ["data: " + json.dumps(event) + "\n\n" for event in events]


@pytest.mark.parametrize("name", ["Budget.ZIP", "revenus.xlsm", "notes.md", "courbe.gif", "résumé.csv",
                                  "tableau.tsv", "données.json", "équipe.txt"])
def test_generated_files_beyond_small_file_boundary_follow_account_after_browser_close(name):
    conv = pending()
    file = {"name": name, "data": "YWJj" * 100_001}
    assert account_answer.complete(conv, TID, frames({**ANSWER, "files": [file]}, END, DONE), 10)
    assert account_answer.fits(conv)
    assert conv["turns"][-1]["files"] == [file]


@pytest.mark.parametrize("name", ["../base.zip", "docs\\base.txt", "base.exe", "a.html", ".csv", "a\nfile.md"])
def test_large_file_with_unknown_or_invalid_name_stays_on_replay_path(name):
    file = {"name": name, "data": "YWJj" * 100_001}
    assert not account_answer.complete(pending(), TID, frames({**ANSWER, "files": [file]}, END, DONE), 10)


def test_projection_has_no_actions_tickets_live_notes_or_duplicate_steps():
    conv = pending()
    raw = frames(
        {"type": "reasoning_live", "content": "omitted"},
        {"type": "connectors", "keys": "omitted"},
        {"type": "quota", "n": "omitted"},
        {"type": "step", "index": 1, "status": "running"},
        {"type": "step", "index": 1, "status": "done", "label": "Ouvrir"},
        {"type": "step", "index": 2, "status": "running"},
        {"type": "plan", "final": True, "items": [{"label": "Site", "status": "done"}]},
        {"type": "usage", "model_id": "bird35b"},
        {**ANSWER, "charts": [{"type": "bar", "rows": [[1]]}], "token": "omitted"},
        {**END, "title_ticket": "omitted"}, DONE,
    )
    assert account_answer.complete(conv, TID, raw, 1000)
    turn = conv["turns"][-1]
    assert turn["status"] == "done" and turn["completedFrom"] == TID and not turn.get("resume")
    assert turn["model"] == "bird35b" and turn["plan"]["final"] and turn["answer"]["charts"]
    assert [step["label"] for step in turn["steps"]] == ["Ouvrir"]
    assert "omitted" not in json.dumps(conv)


@pytest.mark.parametrize("change", [
    {"shared": True}, {"hidden": True}, {"mode": "local"}, {"status": "stopped"},
    {"resume": {"id": "other"}}, {"resume": {"id": TID, "project": True}},
    {"resume": {"id": TID, "base": {"files": 1}}}, {"error": {"code": "network"}},
    {"files": [{"nativeEdit": True}]},
])
def test_only_project_onto_the_exact_interrupted_server_reply(change):
    conv = pending()
    conv["turns"][-1].update(change)
    assert not account_answer.complete(conv, TID, frames(ANSWER, END, DONE), 10)


@pytest.mark.parametrize("events", [
    [ANSWER], [ANSWER, END], [END, ANSWER, DONE], [ANSWER, ANSWER, END, DONE],
    [ANSWER, {**END, "atelier_pending": True}, DONE],
    [ANSWER, {"type": "error"}, END, DONE], [{"type": "agent_slice"}, ANSWER, END, DONE],
    [{**ANSWER, "stop_reason": "length"}, END, DONE],
    [{**ANSWER, "canvas": REF}, END, DONE],
    [{**CANVAS, "phase": "stream"}, {**ANSWER, "canvas": REF}, END, DONE],
    [CANVAS, {**ANSWER, "canvas": {**REF, "aid": "wrong"}}, END, DONE],
])
def test_retain_replay_for_unfinished_unsupported_or_mismatched_results(events):
    assert not account_answer.complete(pending(), TID, frames(*events), 10)


def test_same_result_keeps_one_version_and_one_file_and_respects_the_edit_base():
    conv = pending()
    pdf = {"name": "fiche.pdf", "data": "YWJjZA=="}
    reply = {**ANSWER, "canvas": REF, "files": [pdf]}
    conv["turns"][-1]["files"] = [pdf]
    assert account_answer.complete(conv, TID, frames(CANVAS, reply, END, DONE), 10)
    turn, art = conv["turns"][-1], conv["canvas"]["list"][AID]
    turn.update(pending()["turns"][-1])
    assert account_answer.complete(conv, TID, frames(CANVAS, reply, END, DONE), 11)
    assert turn["files"] == [pdf] and len(art["versions"]) == 1
    conv["turns"][-1] = pending()["turns"][-1]
    edited = {**CANVAS, "doc": {**DOC, "title": "Val de Loire"}}
    assert not account_answer.complete(conv, TID, frames({**edited, "base": 3}, reply, END, DONE), 12)
    assert account_answer.complete(conv, TID, frames({**edited, "base": 1}, reply, END, DONE), 13)
    assert art["cur"] == 1 and [v["n"] for v in art["versions"]] == [1, 2]
    assert conv["turns"][-1]["answer"]["canvas"]["version"] == 2


def test_prefer_original_office_bytes_to_a_reconstructible_preview(monkeypatch):
    conv = pending()
    monkeypatch.setattr(account_answer, "MAX_CONV_JSON", 2000)
    deck = {"name": "bilan.pptx", "data": "YWJj" * 100,
            "preview": {"rendered": True, "title": "Résultats", "total": 3, "media": "p" * 3000}}
    assert account_answer.complete(conv, TID, frames({**ANSWER, "files": [deck]}, END, DONE), 10)
    assert account_answer.fits(conv)
    file, = conv["turns"][-1]["files"]
    assert file["data"] == deck["data"] and file["preview"] == {"title": "Résultats", "total": 3}
    file["data"] *= 10
    assert not account_answer.fits(conv)


def test_rotation_preserves_sealed_project_title_flags_and_account_owner():
    user = SimpleNamespace(id="owner", tier="pro")
    old, new = ("v1", b"s" * 32), ("v2", b"v" * 32)
    ring = crypto.Keyring([old])
    cfg = WorkspaceConfig(store=MemoryWorkspace(), ring=crypto.Keyring([new, old]), account_history=True)
    metadata = {"title": "Vendredi", "project": "p1234"}
    def seal(data, kind):
        return crypto.b64(crypto.seal(ring, data, uid=user.id, rid="c1", kind=kind)[1])
    saved = cfg.store.call("put", user.id, {
        "id": "c1", "base_rev": 0, "key_id": "v1", "meta": seal(metadata, "meta"),
        "body": seal(pending(), "conv"), "max_convs": 10, "max_bytes": 1000000,
        "updated": 900, "created": 400, "pin": 600, "arch": 610, "att": "image", "n": 2,
    })
    assert saved["ok"]
    assert account_answer.persist(cfg, user, "c1", TID, frames(ANSWER, END, DONE))
    assert not account_answer.persist(cfg, user, "c1", TID, frames(ANSWER, END, DONE))
    row = cfg.store.call("get", user.id, {"id": "c1"})
    assert row["key_id"] == "v2" and row["pin"] == 600 and row["arch"] == 610 and row["att"] == "image"
    assert crypto.open_(cfg.ring, "v2", crypto.unb64(row["meta"]), uid=user.id, kind="meta", rid="c1") == metadata


def test_detached_canvas_keeps_commit_for_each_revision_and_replays_idempotently():
    conv = pending()
    project = {"id": "cp_" + "1" * 32, "head": "a" * 40, "branch": "main"}
    event = {**CANVAS, "project": project}
    reply = {**ANSWER, "canvas": REF}
    assert account_answer.complete(conv, TID, frames(event, reply, END, DONE), 10)
    art = conv["canvas"]["list"][AID]
    conv["turns"][-1].update(pending()["turns"][-1])
    assert account_answer.complete(conv, TID, frames(event, reply, END, DONE), 11)
    assert [v["sha"] for v in art["versions"]] == ["a" * 40]
    conv["turns"][-1] = pending()["turns"][-1]
    edit = {**event, "base": 1, "doc": {**DOC, "code": {"lang": "html", "text": "Suite"}},
            "project": {**project, "head": "b" * 40}}
    assert account_answer.complete(conv, TID, frames(edit, reply, END, DONE), 12)
    assert [v["sha"] for v in art["versions"]] == ["a" * 40, "b" * 40]
    conv["turns"][-1].update(pending()["turns"][-1])
    assert not account_answer.complete(conv, TID, frames({**edit, "project": project}, reply, END, DONE), 13)


@pytest.mark.parametrize("head", [None, "bad", "a" * 41, ["b" * 40]])
def test_detached_invalid_revision_is_never_restorable(head):
    conv = pending()
    event = {**CANVAS, "project": {"id": "cp_" + "1" * 32, "head": head}}
    assert account_answer.complete(conv, TID, frames(event, {**ANSWER, "canvas": REF}, END, DONE), 10)
    art = conv["canvas"]["list"][AID]
    assert "sha" not in art["versions"][0] and not art["project"].get("head")
