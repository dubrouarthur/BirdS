"""Offline check_page progress, without a browser, network or model."""

import io
import json
import signal
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from birds.workshop import preview_stdio as preview

DRIVER = "trusted launcher source"
SITE = {"driver": DRIVER, "hue": 28, "goals": {"colour": "all", "image": "any", "caption": "any"}}
CONFIG = {"site": SITE, "frame": {"html": "private-frame"}, "bundler": {"code": "private-bundle"}, "vision": False}
ENTRY = {"entry": "sub/shop.html"}
SMALL = {"index": 0, "width": 360, "colour": False, "image": True, "caption": False, "overflow": True}
LARGE = {**SMALL, "width": 1280, "colour": True, "caption": True, "overflow": False}
BASE = {"ok": True, "rendered": True, "clicks": {"tried": 2, "clicked": 1, "errors": 1}, "errors_total": 1,
        "widths": {"360": {"rendered": True, "overflow_px": 72}, "1280": {"rendered": True, "overflow_px": 0}}}


@pytest.fixture
def check(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    Path("sub").mkdir()
    Path("sub/shop.html").write_text('<link rel="stylesheet" href="style.css"><p>private-title</p><img src="p.png">')
    Path("sub/style.css").write_text("body{color:red}")
    Path("sub/p.png").write_bytes(b"private-photo")

    def invoke(*args, config=CONFIG):
        requests = [dict(jsonrpc="2.0", method="tools/call", id=n, params={"name": "check_page", "arguments": a})
                    for n, a in enumerate(args)]
        data = "\n".join(map(json.dumps, requests)).encode()
        monkeypatch.setattr(preview.sys, "stdin", SimpleNamespace(buffer=io.BytesIO(data)))
        preview.serve(config)
        wire = capsys.readouterr().out
        assert all(secret not in wire for secret in ("private-", "shop.html", "style.css", "sub/", DRIVER, str(tmp_path)))
        replies = [json.loads(line)["result"] for line in wire.splitlines()]
        assert len(replies) == len(requests) and not any(r.get("isError") for r in replies)
        return [json.loads(r["content"][0]["text"]) for r in replies]

    return invoke


@pytest.mark.parametrize("timeout", [False, True])
def test_one_snapshot_in_isolated_processes_keeps_primary_metrics_even_on_probe_timeout(check, monkeypatch, timeout):
    calls, killed = [], []
    monkeypatch.setenv("BIRD_MODEL_KEY", "private-credential")
    monkeypatch.setattr(preview.os, "killpg", lambda *args: killed.append(args))

    class Process:
        pid = 123

        def __init__(self, cmd, *, cwd, stdin, stderr, stdout, env, start_new_session):
            folder = Path(cwd)
            assert cmd[0] == "/usr/bin/node" and cmd[2] == str(folder / "input.json")
            assert env["HOME"] == env["TMPDIR"] == cwd and "BIRD_MODEL_KEY" not in env
            assert stdin == stderr == subprocess.DEVNULL and start_new_session
            spec = json.loads(Path(cmd[2]).read_text())
            if not calls:
                assert cmd[1] == preview.CHECKER and spec["widths"] == [360, 1280]
                Path("sub/shop.html").unlink()  # a second project read would now fail
                stdout.write(json.dumps(BASE).encode())
            else:
                assert cmd[1] == str(folder / "site_probe.cjs") and Path(cmd[1]).read_text() == DRIVER
                assert spec == {**{k: calls[0][0][k] for k in ("doc", "frame", "bundler")},
                                "pages": ["shop.html"], "hue": 28, "assets": {}}
                assert [f["name"] for f in spec["doc"]["code"]["files"]] == ["shop.html", "style.css"]
                stdout.write(json.dumps({"rows": [LARGE, SMALL]}).encode())
            calls.append((spec, folder))

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            pass

        def wait(self, *, timeout):
            assert timeout == 17
            if len(calls) == 2 and fail_probe:
                raise subprocess.TimeoutExpired("private-timeout", timeout)
            return 0

    fail_probe = timeout
    monkeypatch.setattr(preview.subprocess, "Popen", Process)
    report, = check(ENTRY)
    assert len(calls) == 2 and calls[0][1] != calls[1][1] and all(not folder.exists() for _, folder in calls)
    assert report["widths"] == BASE["widths"] and report["clicks"] == BASE["clicks"] and report["remaining"] == 2
    widths = report["site"]["widths"]
    if timeout:
        assert killed == [(123, signal.SIGKILL)] and widths["1280"]["colour"] == "unconfirmed"
        assert "incomplete" in str(report["site"]["advice"])
    else:
        assert not killed and report["site"]["scope"] == "this_page"
        assert widths["360"] == {"colour": "unconfirmed", "image": "detected", "caption": "unconfirmed", "overflow": True}
        assert widths["1280"] == {"colour": "detected", "image": "detected", "caption": "detected", "overflow": False}
        for word in ("background", "figcaption", "overflow", "finalization"):
            assert word in str(report["site"]["advice"])


@pytest.mark.parametrize("rows", [
    None, [], [LARGE, LARGE], [SMALL, {**LARGE, "index": False}], [{**SMALL, "index": 1}, LARGE],
    [SMALL, {**LARGE, "width": 1280.0}], [SMALL, {**LARGE, "colour": 1}], [SMALL, {**LARGE, "image": False}],
    [SMALL, {**LARGE, "overflow": "private-text"}], [SMALL, {**LARGE, "url": "private-url"}],
])
def test_invalid_receipts_never_confirm_or_expose_page_data(check, monkeypatch, rows):
    monkeypatch.setattr(preview, "_run", lambda spec, driver=None: {"rows": rows} if driver else BASE)
    report, = check(ENTRY)
    assert report["errors_total"] == 1
    assert report["site"]["widths"]["360"]["overflow"] is True  # primary evidence still counts
    assert report["site"]["widths"]["1280"]["overflow"] is None
    for view in report["site"]["widths"].values():
        assert all(view[k] == "unconfirmed" for k in SITE["goals"])


def test_target_probe_cannot_hide_a_timed_out_main_check_or_displace_screenshots(check, monkeypatch):
    base = {**BASE, "timed_out": True, "shots": [{"width": 360, "scheme": "light", "jpeg": "/9j//9k="}]}
    complete = {"rows": [{**LARGE, "width": 360}, LARGE]}
    monkeypatch.setattr(preview, "_run", lambda spec, driver=None: complete if driver else base)
    report, = check(ENTRY, config={**CONFIG, "vision": True})
    assert report["timed_out"] and report["screenshots"] == [{"width": 360, "scheme": "light"}]
    assert report["site"]["widths"]["360"]["overflow"] is True
    for view in report["site"]["widths"].values():
        assert all(view[k] == "unconfirmed" for k in SITE["goals"])


def test_partial_results_never_infer_the_other_width_or_an_unmeasured_colour(check, monkeypatch):
    monkeypatch.setattr(preview, "_run", lambda spec, driver=None: {"rows": [LARGE]} if driver else BASE)
    config = {**CONFIG, "site": {**SITE, "hue": None, "goals": {"colour": "any", "image": "any"}}}
    report, = check(ENTRY, config=config)
    views = report["site"]["widths"]
    assert "caption" not in views["1280"] and views["1280"]["colour"] == "unconfirmed"
    assert views["1280"]["image"] == "detected" and views["360"]["image"] == "unconfirmed"


@pytest.mark.parametrize("change", ["entry", "files", "flow", "measurements", "unchanged"])
def test_progress_hint_cannot_block_a_retry_and_compares_inputs_and_evidence(check, monkeypatch, change):
    calls = []

    def browser(config, doc, checks):
        calls.append(doc)
        if len(calls) == 2 and change == "files":
            Path("sub/style.css").write_text("body{color:orange}")
        return {**BASE, "errors_total": int(change != "measurements" or len(calls) < 3)}

    monkeypatch.setattr(preview, "_browser", browser)
    last = dict(ENTRY)
    if change == "entry":
        last["entry"] = "sub/item.html"
        Path(last["entry"]).write_text(Path(ENTRY["entry"]).read_text())
    if change == "flow":
        last["flow"] = {"steps": [{"do": "click", "target": "private-target"}], "appears": "private-result"}
    first, second, third = check(ENTRY, ENTRY, last, config={"vision": False})
    assert len(calls) == 3 and [r["remaining"] for r in (first, second, third)] == [2, 1, 0]
    assert "site" not in first and "progress_hint" not in first
    assert "different fix" in second["progress_hint"]
    assert ("progress_hint" in third) == (change == "unchanged")
