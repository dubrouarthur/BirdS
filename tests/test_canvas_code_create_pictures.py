"""A new page with pictures, researched before writing, and the picture edits of the next turns (owner's report
04/12/2026: « Crée un mini-site sur biarritz avec des images » came back with an emoji, « à compléter » for every
figure and two mail chips; « toujours pas d'images » then). docs/CANVAS.md § images des pages."""

from __future__ import annotations

import io
import json
import re

import pytest

from birds.canvas import code, codekit, codemedia, images, turn
from tests.test_canvas import _app, _canvas_body, _chat

CORPUS = ("Biarritz est une commune française située dans le département des Pyrénées-Atlantiques, en région "
          "Nouvelle-Aquitaine. Station balnéaire de la côte basque, elle est connue pour la Grande Plage, le Rocher "
          "de la Vierge et le surf.")  # fmt: skip
WIKI = {"url": "https://fr.wikipedia.org/wiki/Biarritz", "title": "Biarritz — Wikipédia", "licence": "CC BY-SA 4.0"}

PAGE = """```html index.html
<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Biarritz — la perle de la côte basque</title>
<link rel="stylesheet" href="kit.css"><link rel="stylesheet" href="style.css"></head>
<body>
<section class="hero"><div class="wrap hero-grid">
<div><p class="eyebrow">Côte basque</p><h1>Biarritz</h1>
<p class="lead">Biarritz est une station balnéaire de la côte basque. Elle compte 99 999 surfeurs par an.</p></div>
<img class="hero-media" src="images/biarritz.jpg" alt="Vue de Biarritz" fetchpriority="high">
</div></section>
<main class="wrap">
<section class="section"><h2>La Grande Plage</h2><p>La Grande Plage est connue pour le surf.</p>
<img src="https://images.unsplash.com/photo-1.jpg" alt="Grande Plage"></section>
<dl class="facts card"><dt>Département</dt><dd>Pyrénées-Atlantiques</dd><dt>Population</dt><dd>25 404 habitants</dd></dl>
</main>
</body></html>
```
```css style.css
h1 { color: var(--accent); }
```
"""


def _jpeg(w: int = 640, h: int = 427, exif: bool = False) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    im = Image.new("RGB", (w, h), (90, 140, 190))
    if exif:
        ex = Image.Exif()
        ex[0x010F] = "CameraMaker"  # Make
        ex[0x8825] = {}  # GPS IFD
        im.save(buf, "JPEG", exif=ex.tobytes())
    else:
        im.save(buf, "JPEG")
    return buf.getvalue()


def _media(query: str, mid: str, n: int = 0):
    from birds.harness import office_media as om

    name = re.sub(r"\W+", "_", query)
    return om.Media(id=mid, kind="web", data=_jpeg(), fmt="jpeg", w=640, h=427, alt=query, title=name,
                    credit="Photo : Jean Dupont — CC BY-SA 4.0 — Wikimedia Commons", licence="CC BY-SA 4.0",
                    source=f"https://commons.wikimedia.org/wiki/File:{name}{n or ''}.jpg")  # fmt: skip


def _kit(monkeypatch, images_: bool, subject: str = "Biarritz", source: str = "model"):
    picked = codekit.Picked("minisite", [], [], images_, subject, source=source)
    monkeypatch.setattr(codekit, "decide", lambda *a, **k: picked)


def _sheet(monkeypatch, found: bool = True, seen: list | None = None):
    from birds.harness import grounding

    def build(tool, choice, lang="fr", **k):
        if seen is not None:
            seen.append(choice)
        if not found:
            return grounding.Sheet(subject=choice.subject, status="none")
        return grounding.Sheet(subject=choice.subject, status="found", lines=[(1, CORPUS)], sources=[WIKI],
                               corpus=CORPUS, research="entity", source=choice.source)  # fmt: skip

    monkeypatch.setattr(grounding, "build", build)


def _final(events):
    return [e for e in events if e["type"] == "canvas" and e["phase"] == "final"][-1]


def _page(doc) -> str:
    return next(f["text"] for f in doc["code"]["files"] if f["name"] == "index.html")


# ------------------------------------------------------------------ the rules' readings (hints only)


@pytest.mark.parametrize("words", ["toujours pas d'images", "toujours pas dimages", "où sont les images ?",
                                   "il n'y a pas d'images", "still no pictures", "Crée un mini-site sur biarritz avec "
                                   "des images", "site vitrine de la Dune du Pilat avec photos"])  # fmt: skip
def test_missing_pictures_are_an_ask(words):
    assert codemedia.wants(words) and codemedia.edit_hint(words) == "add"


@pytest.mark.parametrize("words,op", [("change l'image du haut", "replace"), ("une autre photo pour la plage", "replace"),
                                      ("remplace la photo du phare", "replace"), ("change the top picture", "replace"),
                                      ("sans images", "remove"), ("retire les photos", "remove"),
                                      ("remove the pictures", "remove"), ("change la taille des images", ""),
                                      ("travaille notre image de marque", ""), ("un calculateur de TVA", ""),
                                      ("ajoute une page contact", "")])  # fmt: skip
def test_picture_edits_are_read_as_hints(words, op):
    assert codemedia.edit_hint(words) == op
    assert not codemedia.wants(words)


def test_the_kit_hint_reads_pictures_and_a_subject_typed_without_its_capital():
    h = codekit.hint("Crée un mini-site sur biarritz avec des images")
    assert h["template"] == "minisite" and h["images"] is True and h["subject"].lower() == "biarritz"
    assert codekit.hint("Fais un portfolio sans images")["images"] is False
    assert codekit.hint("un calculateur de TVA") == {"template": "none", "patterns": [], "apis": [], "images": False,
                                                     "subject": ""}  # fmt: skip
    # one's own business is never a subject to research
    assert codekit.hint("Crée un site vitrine pour ma boulangerie avec des photos")["subject"] == ""


def test_bird_decides_pictures_and_subject_and_the_person_s_no_wins():
    class LLM:
        def __init__(self, text):
            self.text = text

        def generate(self, *a, **k):
            return {"text": self.text}

    from tests.test_codekit import _Tok

    yes = '{"template":"minisite","patterns":[],"apis":[],"images":true,"subject":"Biarritz"}'
    got = codekit.decide(LLM(yes), _Tok(), "un minisite sur biarritz", structured="x")
    assert got.source == "model" and got.images is True and got.subject == "Biarritz"
    assert codekit.decide(LLM(yes), _Tok(), "un minisite sur biarritz sans images", structured="x").images is False
    old = '{"template":"minisite","patterns":[],"apis":[]}'  # an older answer: the rules' reading stands in
    got = codekit.decide(LLM(old), _Tok(), "Crée un mini-site sur biarritz avec des images", structured="x")
    assert got.images is True and got.subject.lower() == "biarritz"
    assert "images" in got.as_dict() and "subject" in got.as_dict()


def test_a_new_page_plan_and_its_fallback():
    msgs = codemedia.messages("Crée un mini-site sur Biarritz avec des images", [], "fr", subject="Biarritz")
    assert "image du haut" in msgs[0]["content"] and "Sujet : Biarritz" in msgs[0]["content"]
    assert "top picture" in codemedia.messages("a site about Biarritz", [], "en", subject="Biarritz")[0]["content"]
    assert codemedia.by_subject("Biarritz") == [{"subject": "Biarritz", "english": "", "alt": "Vue de Biarritz"}]
    assert codemedia.by_subject("") == []
    # no named subject: the request's object (the rules' stand-in), never a guess
    words = "Crée une landing page pour mes chaussures de trail, avec des photos"
    assert codemedia.by_subject("", "fr", words) == [{"subject": "chaussures de trail", "english": "",
                                                      "alt": "Chaussures de trail"}]  # fmt: skip
    assert codemedia.request_subject("Make a landing page for our coffee roastery with photos") == "coffee roastery"
    assert codemedia.by_subject("", "fr", "Crée une page web avec des images") == []
    assert codemedia.with_subject("Grande Plage", "Biarritz") == "Grande Plage Biarritz"
    assert codemedia.with_subject("Château de Chambord", "Châteaux de la Loire") == "Château de Chambord"
    assert codemedia.with_subject("Biarritz", "Biarritz") == "Biarritz"


def test_a_page_picture_carries_no_camera_or_place_metadata():
    from PIL import Image

    from birds.harness import office_media as om

    m = om.Media(id="w1", kind="web", data=_jpeg(2400, 1600, exif=True), fmt="jpeg", w=2400, h=1600, alt="a",
                 title="a", credit="c", licence="CC0", source="https://commons.wikimedia.org/wiki/File:A.jpg")  # fmt: skip
    assert Image.open(io.BytesIO(m.data)).getexif()  # the file as found had EXIF
    doc: dict = {"kind": "code"}
    name, entry = codemedia.register(doc, m, "Biarritz", "Vue de Biarritz")
    im = Image.open(io.BytesIO(m.data))
    assert not im.getexif() and "exif" not in im.info and max(im.size) <= codemedia.CODE_SIDE
    assert len(m.data) <= codemedia.CODE_BYTES and name == "images/biarritz.jpg"


# ------------------------------------------------------------------ a creation with pictures, researched


def test_a_new_page_about_a_place_gets_real_pictures_research_and_credits(monkeypatch):
    from fastapi.testclient import TestClient

    seen, research = [], []

    def search(q, fetch, exclude=None, mid="w1", deadline=None, judge=None, lang="", also=()):
        seen.append(q)
        return _media(q, mid)

    monkeypatch.setattr(images, "search_web", search)
    monkeypatch.setattr(codekit, "resolve_mode", lambda *a, **k: ("model", "json"))
    _kit(monkeypatch, True)
    _sheet(monkeypatch, seen=research)
    plan = [{"subject": "Biarritz", "english": "Biarritz", "alt": "Vue de Biarritz depuis la mer"},
            {"subject": "Grande Plage", "english": "Grande Plage beach", "alt": "La Grande Plage"},
            {"subject": "Rocher de la Vierge", "english": "Virgin rock", "alt": "Le Rocher de la Vierge"}]
    monkeypatch.setattr(codemedia, "ask", lambda *a, **k: (plan, {"seconds": 0.1}))
    app, llm = _app([PAGE])
    with TestClient(app) as client:
        events = _chat(client, "Crée un mini-site sur biarritz avec des images")
    # the searches: the top picture is the subject, a part is searched with its name
    assert set(seen[:3]) == {"Biarritz", "Grande Plage Biarritz", "Rocher de la Vierge Biarritz"}  # 3 at a time
    steps = [e for e in events if e["type"] == "step" and e["tool"] == "find_images" and e["status"] == "done"]
    assert len(steps) == 3
    # the model was told which files to use, and the research before writing
    sent = json.loads(llm.prompts[0])["messages"][-1]["content"]
    assert "[Images trouvées par Bird]" in sent and "images/biarritz.jpg en image du haut" in sent
    assert "Faits établis sur « Biarritz »" in sent and "illustre avec .art" in sent  # the rule's other branch
    assert research and research[0].subject == "Biarritz" and research[0].source == "model"
    final = _final(events)
    page = _page(final["doc"])
    # hero and gallery: every picture Bird found is shown, with its alt text, the others loaded lazily
    assert 'class="hero-media" src="images/biarritz.jpg"' in page
    assert 'data-section="gallery"' in page and page.count('loading="lazy"') >= 1
    assert "images/rocher-de-la-vierge.jpg" in page
    assert "unsplash" not in json.dumps(final["doc"])
    for tag in re.findall(r"<img\b[^>]*>", page):
        assert re.search(r'\balt="[^"]+"', tag), tag
    # credits and sources, written by Bird
    assert 'data-bird="credits"' in page and "Jean Dupont" in page and "CC BY-SA 4.0" in page
    assert 'data-bird="sources"' in page and "https://fr.wikipedia.org/wiki/Biarritz" in page
    # the research audit: an invented figure is taken out, a figure no source gives is « à compléter »
    assert "99 999" not in page and "25 404" not in page and "<dd>à compléter</dd>" in page
    assert "<dd>Pyrénées-Atlantiques</dd>" in page and "station balnéaire de la côte basque" in page
    assert {m["file"] for m in final["doc"]["media"].values()} == {
        "images/biarritz.jpg", "images/grande-plage.jpg", "images/rocher-de-la-vierge.jpg"}
    answer = next(e for e in events if e["type"] == "answer")
    said = answer["content"]
    assert "3 images sous licence libre dans la page" in said and "Sources : 1" in said
    assert "aucune image ni police en ligne" not in said.lower()
    assert answer["canvas"]["hints"]["pictures"] == 3


def test_a_new_page_without_pictures_asked_away_gets_none(monkeypatch):
    from fastapi.testclient import TestClient

    called = []
    monkeypatch.setattr(images, "search_web", lambda *a, **k: called.append(1))
    monkeypatch.setattr(codekit, "resolve_mode", lambda *a, **k: ("rules", ""))
    _kit(monkeypatch, False, subject="")
    app, llm = _app([PAGE.replace('<img class="hero-media" src="images/biarritz.jpg" alt="Vue de Biarritz" '
                                  'fetchpriority="high">', '<div class="art">🌊</div>')])  # fmt: skip
    with TestClient(app) as client:
        events = _chat(client, "Fais un mini-site sur Biarritz, sans images")
    assert not called and not [e for e in events if e["type"] == "step" and e["tool"] == "find_images"]
    sent = json.loads(llm.prompts[0])["messages"][-1]["content"]
    assert "déjà fichiers de la page" not in sent
    final = _final(events)
    assert "media" not in final["doc"] and 'data-bird="credits"' not in _page(final["doc"])
    assert "unsplash" not in json.dumps(final["doc"])  # the guard still runs


def test_the_rules_stand_in_with_one_picture_of_the_subject(monkeypatch):
    from fastapi.testclient import TestClient

    seen = []
    monkeypatch.setattr(images, "search_web", lambda q, *a, **k: seen.append(q) or _media(q, k.get("mid") or a[2]))
    monkeypatch.setattr(codekit, "resolve_mode", lambda *a, **k: ("rules", ""))
    _sheet(monkeypatch, found=False)
    app, llm = _app([PAGE])
    with TestClient(app) as client:
        events = _chat(client, "Crée un mini-site sur biarritz avec des images")
    assert seen[0] == "Biarritz"  # then the guard's search for the address the model made up
    page = _page(_final(events)["doc"])
    assert "images/biarritz.jpg" in page and 'data-bird="credits"' in page


def test_no_picture_found_on_a_new_page_leaves_no_address_and_says_so(monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setattr(images, "search_web", lambda *a, **k: None)
    monkeypatch.setattr(codekit, "resolve_mode", lambda *a, **k: ("rules", ""))
    _kit(monkeypatch, True, source="hint")
    _sheet(monkeypatch, found=False)
    app, llm = _app([PAGE])
    with TestClient(app) as client:
        events = _chat(client, "Crée un mini-site sur biarritz avec des images")
    sent = json.loads(llm.prompts[0])["messages"][-1]["content"]
    assert "Bird n'a trouvé aucune image sous licence libre" in sent
    final = _final(events)
    page = _page(final["doc"])
    assert "unsplash" not in page and "images/biarritz.jpg" not in page and "http" not in re.sub(
        r'href="https://[^"]+"|xmlns="[^"]+"', "", page)  # fmt: skip
    said = next(e for e in events if e["type"] == "answer")["content"]
    assert "aucune image sous licence libre" in said


# ------------------------------------------------------------------ the next turns


def _with_pictures() -> dict:
    page = ('<!doctype html><html lang="fr"><head><title>Biarritz — la perle de la côte basque</title></head><body>'
            '<section class="hero"><h1>Biarritz</h1><img class="hero-media" src="images/biarritz.jpg" '
            'alt="Vue de Biarritz"></section>'
            '<section class="section" data-section="gallery"><div class="gallery">'
            '<figure><img src="images/grande-plage.jpg" alt="La Grande Plage" loading="lazy">'
            "<figcaption>La Grande Plage</figcaption></figure></div></section>"
            "</body></html>")  # fmt: skip
    doc = {"kind": "code", "title": "Biarritz", "lang": "fr",
           "code": code.make_code([{"name": "index.html", "lang": "html", "text": page}])}  # fmt: skip
    for i, (f, q) in enumerate((("images/biarritz.jpg", "Biarritz"), ("images/grande-plage.jpg", "Grande Plage")), 1):
        doc["media"] = {**doc.get("media", {}), f"w{i}": {
            "kind": "web", "alt": q, "query": q, "credit": f"Photo {i} — CC BY 2.0", "licence": "CC BY 2.0",
            "source": f"https://commons.wikimedia.org/wiki/File:{i}.jpg", "file": f}}  # fmt: skip
    files = codemedia.with_credits(code.files_of(doc), doc, "fr")
    doc["code"] = code.make_code(files)
    return doc


def test_still_no_pictures_adds_them_to_the_open_page(monkeypatch):
    from fastapi.testclient import TestClient

    page = ('<!doctype html><html lang="fr"><head><title>Biarritz — un minisite pour le découvrir</title></head>'
            '<body><section class="hero"><h1>Biarritz</h1><div class="art" role="img" aria-label="vague">🌊</div>'
            "</section><section><h2>La Grande Plage</h2><p>Du surf.</p></section></body></html>")  # fmt: skip
    doc = {"kind": "code", "title": "Biarritz", "lang": "fr",
           "code": code.make_code([{"name": "index.html", "lang": "html", "text": page}])}  # fmt: skip
    seen = []
    monkeypatch.setattr(images, "search_web", lambda q, *a, **k: seen.append(q) or _media(q, a[2]))
    monkeypatch.setattr(codekit, "resolve_mode", lambda *a, **k: ("rules", ""))
    unchanged = "```html index.html\n" + page.replace("Du surf.", "Du surf, toute l'année.") + "\n```"
    app, llm = _app([unchanged])
    with TestClient(app) as client:
        events = _chat(client, "toujours pas d'images", canvas=_canvas_body(doc, "a0123456789ab", 1))
    assert sorted(seen) == ["Biarritz", "La Grande Plage Biarritz"]  # the headings, a part with its subject
    final = _final(events)
    out = _page(final["doc"])
    # the model left them out: the first takes the drawn illustration's place, the other goes under its heading
    assert 'class="hero-media" src="images/biarritz.jpg"' in out and "🌊" not in out
    assert re.search(r"<h2>La Grande Plage</h2>\s*<img[^>]*src=\"images/la-grande-plage.jpg\"", out)
    assert 'data-bird="credits"' in out and final["base"] == 1


def test_change_the_top_picture_is_done_by_bird_itself(monkeypatch):
    from fastapi.testclient import TestClient

    excluded = []

    def search(q, fetch, exclude=None, mid="w1", deadline=None, judge=None, lang="", also=()):
        excluded.append((q, list(exclude or [])))
        return _media(q, mid, n=7)

    monkeypatch.setattr(images, "search_web", search)
    monkeypatch.setattr(codekit, "resolve_mode", lambda *a, **k: ("rules", ""))
    app, llm = _app([])
    with TestClient(app) as client:
        events = _chat(client, "change l'image du haut", canvas=_canvas_body(_with_pictures(), "a0123456789ab", 2))
    assert llm.prompts == []  # no patch written by the model, no address it could invent
    q, ex = excluded[0]
    assert q == "Biarritz" and "https://commons.wikimedia.org/wiki/File:1.jpg" in ex
    final = _final(events)
    out = _page(final["doc"])
    assert "images/biarritz.jpg" not in out and 'class="hero-media" src="images/biarritz-2.jpg"' in out
    files = {m["file"] for m in final["doc"]["media"].values()}
    assert "images/grande-plage.jpg" in files and len(files) == 2
    assert "Photo 1 — CC BY 2.0" not in out and "Jean Dupont" in out  # the credit follows the picture
    assert final["changes"] and final["base"] == 2
    answer = next(e for e in events if e["type"] == "answer")
    assert "Image du haut remplacée" in answer["content"] and "Jean Dupont" in answer["content"]
    assert answer["canvas"]["version"] == 3
    assert any(c["label"] == "Une autre image" for c in answer.get("chips") or answer["canvas"].get("next") or [])


def test_no_pictures_takes_them_out_with_their_credits(monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setattr(codekit, "resolve_mode", lambda *a, **k: ("rules", ""))
    app, llm = _app([])
    with TestClient(app) as client:
        events = _chat(client, "sans images", canvas=_canvas_body(_with_pictures(), "a0123456789ab", 2))
    assert llm.prompts == []
    final = _final(events)
    out = _page(final["doc"])
    assert "<img" not in out and "data-bird" not in out and 'data-section="gallery"' not in out
    assert "<h1>Biarritz</h1>" in out and not final["doc"].get("media")
    said = next(e for e in events if e["type"] == "answer")["content"]
    assert "2 images retirées de la page" in said


def test_bird_reads_the_picture_edit_and_validates_it():
    doc = _with_pictures()
    files = code.files_of(doc)
    assert codemedia.check_edit({"op": "replace", "target": "images/grande-plage.jpg", "subject": "plage"}, files,
                                doc) == {"op": "replace", "target": "images/grande-plage.jpg", "subject": "plage"}  # fmt: skip
    assert codemedia.check_edit({"op": "replace", "target": "../../etc/passwd", "subject": ""}, files,
                                doc)["target"] == "hero"  # fmt: skip
    assert codemedia.check_edit({"op": "delete"}, files, doc) is None
    assert codemedia.edit_by_rule("enlève la première image", files, doc) == {"op": "remove", "target": "hero",
                                                                             "subject": ""}  # fmt: skip
    assert [m["file"] for m in codemedia.targets(files, doc, "hero")] == ["images/biarritz.jpg"]
    assert "images/biarritz.jpg" in codemedia.edit_messages("change l'image du haut", files, doc, "fr")[0]["content"]


# ------------------------------------------------------------------ the page's research, its chips


def test_the_page_audit_keeps_sourced_text_and_never_touches_scripts_or_footers():
    from birds.harness import grounding

    ev = grounding.Evidence(CORPUS, "un mini-site sur biarritz", subject="Biarritz")
    files = [{"name": "index.html", "lang": "html", "text":
              "<p>Biarritz est une commune des Pyrénées-Atlantiques. Elle a été fondée en 1342.</p>"
              "<ul><li>La Grande Plage</li><li>Ouverte en 1854 par Napoléon III</li></ul>"
              "<script>const y = 1854;</script><footer><p>Créée en 2026 avec Bird.</p></footer>"}]  # fmt: skip
    out, removed = codemedia.audit_page(files, ev, "fr")
    text = out[0]["text"]
    assert "Pyrénées-Atlantiques" in text and "1342" not in text and "<li>à compléter</li>" in text
    assert "const y = 1854" in text and "Créée en 2026" in text and removed >= 2
    src = codemedia.with_sources(out, [{"n": 1, **WIKI}], "fr")[0]["text"]
    assert 'data-bird="sources"' in src and '<li value="1">' in src
    again = codemedia.with_sources([{**out[0], "text": src}], [{"n": 1, **WIKI}], "fr")[0]["text"]
    assert again.count('data-bird="sources"') == 1


def test_a_mail_step_under_a_web_page_is_dropped():
    from birds.harness import nextsteps as N

    element = N.element_line("fr", canvas="code « Biarritz » v1 (index.html, kit.css, style.css) — page web, 3 images")
    obj = {"suggestions": [
        {"needs": "office", "label": "Fais un brouillon de mail de lancement", "prompt": "Fais un brouillon de mail."},
        {"needs": "edit", "label": "Ajoute une carte", "prompt": "Ajoute une carte de la ville à la page."}]}
    kept, dropped = N.validate(obj, request="Crée un mini-site sur biarritz avec des images", element=element)
    assert [k["label"] for k in kept] == ["Ajoute une carte"] and ("Fais un brouillon de mail de lancement",
                                                                   "off_element") in dropped  # fmt: skip
    kept, _ = N.validate(obj, request="un site et un mail pour l'annoncer", element=element)
    assert len(kept) == 2  # the person spoke of a mail
    assert len(N.validate(obj, request="x", element="")[0]) == 2  # no page shown: not this rule's call


def test_the_open_page_is_described_as_a_web_page_with_its_pictures():
    d = turn.describe({"doc": _with_pictures(), "version": 2}, "fr")
    assert d.startswith("code « Biarritz » v2 (index.html)") and d.endswith("— page web, 2 images")
    assert turn.describe({"doc": _with_pictures(), "version": 2}, "en").endswith("— web page, 2 pictures")
    py = {"kind": "code", "title": "s", "code": code.make_code([{"name": "main.py", "lang": "python", "text": "1"}])}
    assert "page web" not in turn.describe({"doc": py, "version": 1}, "fr")
