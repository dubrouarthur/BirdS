"""Private, bounded images on the final browser check. No real model, network or browser required."""
from __future__ import annotations

import base64
import io
import json
import random
from dataclasses import replace
from types import SimpleNamespace

import pytest
from PIL import Image

from birds.canvas import pagecheck
from birds.harness import figures
from birds.web import api_v1, share, widgets
from birds.web.backends import HarnessBackend
from birds.web.workspace.recall import docs_of
from tests.test_code_path import CHECKS, WRITE, new, result, script_accept, store  # noqa: F401
from tests.test_pagecheck import DARKBUG, JPEG, PNG, _script, _turn, checked, shot_checked
from tests.test_share import RING, raw_conv, sign
from tests.test_work_loop import call, fake_runner  # noqa: F401
from tests.test_work_new_project import Ctx, agent_for, script_checks


def raster(size, *, noisy=False, fmt="JPEG"):
    buf = io.BytesIO()
    img = (Image.frombytes("L", size, random.Random(123).randbytes(size[0] * size[1])) if noisy
           else Image.new("RGB", size, "#2159cc"))
    img.save(buf, fmt, quality=52, exif=b"Exif\0\0PRIVATE")
    return base64.b64encode(buf.getvalue() + b"PRIVATE").decode("ascii")


def report(*, noisy=False):
    return replace(checked(), shots=(
        pagecheck.Shot(360, "dark", raster((360, 740), noisy=noisy)),
        pagecheck.Shot(1280, "light", raster((640, 400), noisy=noisy)),
        pagecheck.Shot(360, "light", raster((360, 740), noisy=noisy)),
    ))


@pytest.mark.parametrize("noisy", [False, True])
def test_previews_are_decoded_reencoded_prioritized_and_bounded(noisy):
    check = report(noisy=noisy)
    opts = dict(rounds=2, fixed=1, looked=("360", "360-dark"), seen_rounds=1)
    card = check.preview_card("en", **opts)
    images = card.pop("previews")
    assert card == check.card("en", **opts)
    assert 2 <= len(images) <= 3
    assert [(p["width"], p["scheme"]) for p in images] == list(pagecheck.PREVIEW_VIEWS[:len(images)])
    assert len(json.dumps(images)) <= 33_000
    for p in images:
        assert set(p) == {"width", "scheme", "jpeg"}
        data = base64.b64decode(p["jpeg"], validate=True)
        assert b"PRIVATE" not in data and data.endswith(b"\xff\xd9")
        with Image.open(io.BytesIO(data)) as img:
            assert img.format == "JPEG" and not img.getexif()
            assert 120 <= img.width <= 640 and img.height <= 640
            img.load()
    if not noisy:
        assert len(images) == 3


def test_fail_closed_missing_oversized_truncated_and_unrecognized_shots():
    good = pagecheck.Shot(1280, "light", PNG, "png")
    check = replace(checked(), shots=(good, good))
    assert len(check.preview_card()["previews"]) == 1
    for shot in (replace(good, data="not base64"), replace(good, data=JPEG), replace(good, data="A" * 300004),
                 replace(good, mime="svg"), replace(good, data=raster((1281, 200), fmt="PNG")),
                 replace(good, mime="jpeg", data=JPEG[:100]), replace(good, scheme="night"),
                 replace(good, width=768), replace(good, data="data:image/png;base64," + PNG)):
        bad = replace(checked(), shots=(shot,))
        assert bad.preview_card() == bad.card()
    for c in (checked(), replace(check, status="unavailable")):
        assert c.preview_card() == c.card()


def test_only_final_canvas_card_contains_the_final_check(monkeypatch, caplog):
    c = shot_checked()
    calls = _script(monkeypatch, [c])
    _, events, _, cards = _turn([f"```html\n{DARKBUG}\n```", '{"verdict":"ok","defects":[]}'])
    assert len(calls) == 1 and len(cards[0]["previews"]) == 3
    assert all("previews" not in json.dumps(e) for e in events if e["type"] != "answer")
    assert cards[0]["previews"][0]["jpeg"] not in caplog.text


@pytest.mark.usefixtures("fake_runner")
def test_loop_does_not_store_or_log_images(store, tmp_path, monkeypatch):  # noqa: F811
    check = report()
    checks = script_checks(monkeypatch, [check])
    script_accept(monkeypatch, [result(True, True)])
    monkeypatch.setattr(pagecheck, "look", lambda *a, **k: pagecheck.Look(looked=True))
    ctx = Ctx()
    run = new(agent_for(tmp_path, [WRITE, call("check_page", checks=CHECKS), "La page est prête."]), ctx)
    assert len(checks) == 1 and run.widgets[-1]["previews"] == check.preview_card()["previews"]
    meta = store.meta(run.canvas["project"]["id"])
    payload = repr([ctx.events, meta, run.steps, run.messages, run.report])
    assert "previews" not in payload and check.shots[0].data not in payload


def test_preview_budget_preserves_all_facts_before_images(monkeypatch):
    check = report()
    page = check.preview_card()
    others = [{"type": "calc", "value": "a" * 7400} for _ in range(6)]
    run = SimpleNamespace(steps=[], widgets=[page, *others])
    req = SimpleNamespace(tz=None, messages=[], attachments=None, resume=None)
    ctx = SimpleNamespace(geo={}, secret=None)

    def build():
        return HarnessBackend._widgets(None, run, req, ctx, "fr", None)

    first, *kept = build()
    assert kept == others and 0 < len(first.pop("previews")) < len(page["previews"])
    assert first == check.card()
    assert "previews" in page  # do not mutate the source
    for geo, resume in ((True, "yes"), (False, None)):
        req.resume, ctx.geo = resume, {"on": geo}
        assert build() == [page]
    monkeypatch.setattr(widgets, "MAX_TOTAL_BYTES", widgets._size(check.card()) + 1)
    assert build() == [check.card()]


def test_images_never_enter_shares_or_search_even_when_files_included():
    card = shot_checked().preview_card()
    conv = raw_conv()
    conv["turns"][1]["answer"]["widgets"] = [card]
    sign(conv)
    for opts in (share.Options(), share.Options(files=True, mask=False)):
        snap, _ = share.build(conv, opts, RING)
        assert snap["turns"][1]["answer"]["widgets"] == [shot_checked().card()]
    assert card["previews"][0]["jpeg"] not in repr(docs_of("c1", conv, "Hello"))


def test_images_never_become_figure_evidence_or_public_api_cards():
    check = shot_checked()
    card = check.preview_card()
    assert api_v1.card(card) == api_v1.card(check.card())
    assert figures.evidence_of([], widgets=[card]) == figures.evidence_of([], widgets=[check.card()])
    assert "previews" in card
