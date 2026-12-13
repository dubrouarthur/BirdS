"""A stylesheet can be loaded without changing a single pixel of the hero."""
import base64
import io
import threading
from types import SimpleNamespace as Obj

import pytest
from PIL import Image

from birds.canvas import pagecheck
from birds.web import atelier_page, site_review


def render(color):
    data = io.BytesIO()
    picture = color if isinstance(color, Image.Image) else Image.new("RGB", (192, 128), color)
    picture.save(data, format="JPEG")
    return pagecheck.PageCheck("checked", rendered=True, overflow={360: 0, 1280: 0}, shots=tuple(
        pagecheck.Shot(w, "light", base64.b64encode(data.getvalue()).decode()) for w in (360, 1280)))


@pytest.mark.parametrize("request_text", ["Je veux que tout le site soit de couleur orange",
                                          "Make the whole website orange"])
def test_visible_surface_only(request_text):
    assert site_review.missing_colour(request_text, render("#111111")) == [360, 1280]
    assert not site_review.missing_colour(request_text, render("#cb4e0c"))
    for words in ("Retire le orange partout", "All pages without orange", "Accent orange", "Orange et bleu partout"):
        assert not site_review.missing_colour(words, render("black"))
    assert not site_review.missing_colour(request_text, pagecheck.unavailable("time"))


def test_warm_photo_is_not_evidence_of_a_site_wide_orange_theme():
    scene = Image.new("RGB", (640, 480), "#ffffff")
    scene.paste("#111111", (0, 0, 640, 68))
    for x in range(310, 590, 12):
        scene.paste("#E8590C", (x, 135, x + 7, 375))
    assert site_review.missing_colour("Tout le site en orange", render(scene)) == [360, 1280]
    scene.paste("#C44D00", (0, 0, 640, 68))
    assert not site_review.missing_colour("Tout le site en orange", render(scene))


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_render_and_clean_console_do_not_prove_a_colour_change(monkeypatch, lang):
    snap = atelier_page.Snapshot(lang, rename=False)
    snap.head = "b"
    snap.doc = {"kind": "code", "code": {"files": [
        {"name": "index.html", "lang": "html", "text": "<body>Exemple</body>"},
        {"name": "style.css", "lang": "css", "text": ":root{--accent:#c44d00}body{background:black}"}]}}
    monkeypatch.setattr(pagecheck, "check", lambda *a, **k: render("black"))
    kw = dict(target=None, client=None, session="test", health={"browser": True}, layout="auto",
              ctx=Obj(cancel=threading.Event(), seconds_left=lambda: 120), visual_edit="Orange partout")
    assert snap.verify(head="a", **kw) is None
    report = snap.verify(head="b", **kw)
    assert report["checked"] and not report["ok"] and report["card"]["status"] == "issues"
    assert "360 / 1280" in str(report["problems"])
