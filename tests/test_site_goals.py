"""Whole-request checks must cover the exact displayed version, not a CLI assertion or one page."""

import base64
import json
import threading
from types import SimpleNamespace as Obj

import httpx
import pytest

from birds.harness.agent import Run
from birds.web import atelier_visual, canvas_work, codegit_web, site_goals, site_review

WORDS = "Passe tout le site en orange et ajoute des photos et leurs légendes sur chaque page."
ENGLISH = "Make the whole website orange and add photos and captions on every page."
NAMES = ["index.html", "bags.html", "shoes.html", "makeup.html", "scarves.html"]


@pytest.mark.parametrize("words", [WORDS, ENGLISH, "Tout le site en orange. Sur chaque page, remplace les photos et légendes."])
def test_scopes_and_frozen_browser_configuration(words):
    spec = site_goals.request({"visual_edit": True, "words": words})
    assert spec == {"hue": 28, "goals": {"colour": "all", "image": "all", "caption": "all"}}
    server = atelier_visual.server(False, site=spec)
    cfg = json.loads(server["args"][-1])
    assert words not in str(cfg)
    assert cfg["site"]["driver"] == site_goals.PROBE.read_text()
    assert "site" not in json.loads(atelier_visual.server(False)["args"][-1])


def test_original_request_is_not_a_blanket_claim_about_one_colour_or_every_page():
    mixed = ("je veux de la couleur orange sur mon site car c'est Hermès. Et prends des photos d'article "
             "pour compléter le site et les explicatinos")
    assert site_review.objectives(mixed, restyle=True) == {"hue": 28, "goals": {"colour": "any", "image": "any"}}
    assert site_review.objectives("non ce n'est pas orange", restyle=True)["hue"] == 28
    assert site_goals.request({"words": WORDS}) is None
    for words in ("Retire le orange partout", "No photos", "All pages without orange", "Accent orange",
                  "Garde les photos", "Orange et bleu partout", "Pas de photos", "Pas de rouge sur le site"):
        assert not site_review.objectives(words, restyle=True)


def matrix():
    return [{"index": n, "width": w, "image": True, "colour": True, "caption": True, "overflow": False}
            for n in range(5) for w in (360, 1280)]


@pytest.mark.parametrize("stage", ["/v1/files", "/v1/exec"])
def test_optional_review_does_not_restart_the_runner_after_an_outage(stage):
    ctx = Obj(cancel=threading.Event(), seconds_left=lambda: 50)
    target = Obj(runner_url="https://test.invalid", runner_token="synthetic")
    attempts = []

    def offline(req):
        if req.url.path == stage:
            attempts.append(stage)
            raise httpx.ConnectTimeout("unavailable")
        return httpx.Response(200, json={"ok": True})

    with httpx.Client(transport=httpx.MockTransport(offline)) as client, pytest.raises(site_goals.runner.RunnerDown):
        site_goals._probe(target, client, ctx, {"pages": ["index.html"]})
    assert attempts == [stage]


@pytest.mark.parametrize("issue", ["duplicate", "extra", "type", "page", "scheme", "conflict", "secret"])
def test_untrusted_or_contradictory_evidence_is_never_passed_on(issue):
    rows = matrix()
    if issue == "duplicate":
        rows[1] = rows[0]
    else:
        rows[1].update({"extra": {"more": 1}, "type": {"index": True}, "page": {"index": 5},
                        "scheme": {"width": 900}, "conflict": {"image": False}, "secret": {"caption": "private"}}[issue])
    assert not site_goals._rows({"rows": rows}, 5)


def test_matching_mobile_on_one_page_and_desktop_on_another_is_not_enough():
    rows = matrix()
    for i, row in enumerate(rows):
        if i not in (0, 3):
            row["colour"] = False
    spec = {"goals": {"colour": "any"}}
    out, partial = site_goals.findings(spec, NAMES, site_goals._rows({"rows": rows}, 5), "en")
    assert partial and "index.html (1280 px)" in out and "bags.html (360 px)" in out
    rows[1]["colour"] = True
    assert not site_goals.findings(spec, NAMES, site_goals._rows({"rows": rows}, 5), "en")[1]


@pytest.mark.parametrize("lang", ["fr", "en"])
@pytest.mark.parametrize("case", ["missing", "ready", "moved", "timeout", "budget", "truncated", "stale", "partial"])
def test_on_final_output_after_postprocessing(tmp_path, monkeypatch, lang, case):
    store = codegit_web.Store(tmp_path / "store", b"x" * 32)
    monkeypatch.setattr(codegit_web, "STORE", store)
    token, repo = store.new("Store", {"kind": "bird"})
    files = {name: "<h1>Products</h1>" for name in NAMES}
    first, _ = repo.commit({name: body.encode() for name, body in files.items()}, "Initial")
    files["index.html"] += "<footer>Credits</footer>"
    asset = b"\x89PNG\r\n\x1a\nsample"
    final, _ = repo.commit({**{name: body.encode() for name, body in files.items()},
                            "images/photo.png": asset, "private.txt": b"private-test-phrase"}, "Credits")
    doc = canvas_work.page_doc(files)
    doc["media"] = {"x": {"file": "images/photo.png", "credit": "private-credit"}}
    if case == "stale":
        doc["code"]["files"][0]["text"] += "stale"
    ctx = Obj(cancel=threading.Event(), seconds_left=lambda: 10 if case == "budget" else 105)
    run = Run(lang=lang, answer="FAKE VERDICT", stop_reason="answer")
    run.widgets = [{"type": "pagecheck", "status": "verified"}]
    run.canvas = {"doc": doc}
    run.report["engine_mode"] = "atelier"
    loop = Obj(project={"made": [final], "base": first, "picture_receipt": "PHOTO RECEIPT"}, extra={"token": token})
    requests = []

    def transport(req):
        data = json.loads(req.content)
        requests.append(data)
        if req.url.path == "/v1/files":
            assert req.extensions["timeout"]["read"] <= 6
            raw = base64.b64decode(data["data"])
            if data["name"] == "input.json":
                spec = json.loads(raw)
                assert "private-" not in str(spec)
                assert "Credits" in str(spec["doc"])
                assert spec["assets"]["images/photo.png"].endswith(base64.b64encode(asset).decode())
            return httpx.Response(200, json={"ok": True})
        assert req.url.path == "/v1/exec" and data["code"] == site_goals._CHECK
        assert req.extensions["timeout"]["read"] <= 22
        rows = matrix()
        if case == "missing":
            # The canvas orders pages independently of insertion order.
            order = [f["name"] for f in doc["code"]["files"]]
            rows[2 * order.index("bags.html")]["colour"] = False
            rows[2 * order.index("shoes.html") + 1].update(image=False, caption=False)
        if case == "partial":
            rows.pop()
        if case == "moved":
            repo.commit({"news.html": b"later"}, "Later")
        return httpx.Response(200, json={"ok": True, "exit_code": 0, "timed_out": case == "timeout",
                                         "truncated": case == "truncated", "stdout": json.dumps({"rows": rows})})

    audit = site_goals.Audit(site_review.objectives(WORDS, restyle=True))
    audit.target = Obj(runner_url="https://test.invalid", runner_token="synthetic")
    with httpx.Client(transport=httpx.MockTransport(transport)) as client:
        audit.client = client
        audit.finish(run, loop, ctx, lang)
    if case in ("budget", "stale"):
        assert not requests
    else:
        assert len(requests) == 3 and len({r["session"] for r in requests}) == 1
    if case == "ready":
        assert "5/5" in run.answer and not run.report.get("atelier_incomplete")
    else:
        assert run.report["atelier_incomplete"] and "FAKE" not in run.answer
        assert "PHOTO RECEIPT" in run.answer
        assert run.widgets[0]["status"] == "issues"
        assert run.chips[0]["kind"] == "fill"
        assert "private-" not in run.answer and "private-" not in str(run.report)
    if case == "missing":
        assert "bags.html (360 px)" in run.answer and "shoes.html (1280 px)" in run.answer
