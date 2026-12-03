"""Pictures of a code page (birds/canvas/codemedia.py, canvas_web.plan_code_pictures / guard_code_pictures) and the
other fixes of the « Châteaux de la Loire » report (02/12/2026): canvas files readable, no empty fence in the
answer, reasoning floor of canvas edits, pictures inside a document's sentence."""

from __future__ import annotations

import io
import json

import pytest

from birds.canvas import code, codemedia, dsl, images, turn
from tests.test_canvas import _app, _canvas_body, _chat

UNSPLASH = "https://images.unsplash.com/photo-1548625361-987767906794?auto=format&fit=crop&w=600&q=80"
PAGE = ('<!doctype html>\n<html lang="fr"><head><meta charset="utf-8"><title>Châteaux de la Loire</title>\n'
        '<link rel="stylesheet" href="style.css"></head>\n<body>\n<h1>Châteaux de la Loire</h1>\n'
        '<section><h2>Château de Chambord</h2><p>Le plus grand.</p></section>\n'
        '<section><h2>Château de Chenonceau</h2><p>Le château des dames.</p></section>\n'
        '<section><h2>Contact</h2><p>Écrivez-nous.</p></section>\n</body></html>')  # fmt: skip
DOC = {"kind": "code", "title": "Châteaux de la Loire", "lang": "fr",
       "code": code.make_code([{"name": "index.html", "lang": "html", "text": PAGE},
                               {"name": "style.css", "lang": "css", "text": "h2 { color: navy }"}])}  # fmt: skip


def _jpeg(w: int = 64, h: int = 48) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (w, h), (120, 140, 160)).save(buf, "JPEG")
    return buf.getvalue()


def _media(query: str, mid: str):
    from birds.harness import office_media as om

    name = query.replace(" ", "_")
    return om.Media(id=mid, kind="web", data=_jpeg(), fmt="jpeg", w=64, h=48, alt=query, title=name,
                    credit="Photo : Jean Dupont — CC BY-SA 4.0 — Wikimedia Commons", licence="CC BY-SA 4.0",
                    source=f"https://commons.wikimedia.org/wiki/File:{name}.jpg")  # fmt: skip


# ------------------------------------------------------------------ the request and the plan


@pytest.mark.parametrize("words", ["ajoute des images", "Ajoute des photos des châteaux", "mets quelques images",
                                   "illustre la page", "add some pictures", "insère une photo de Chambord",
                                   "des photos des châteaux", "avec une image de fond", "ajoute une image de la ville"])
def test_picture_asks(words):
    assert codemedia.wants(words)


@pytest.mark.parametrize("words", ["ajoute une page contact", "change le thème en bleu", "retire les images",
                                   "remove the pictures", "corrige l'erreur du script", "sans images",
                                   # review 03/12/2026: a bare « des » / « une » before the word was enough
                                   "travaille notre image de marque", "imagine une page d'accueil", "ajoute une icône",
                                   "change la taille des images", "une image vaut mille mots : raccourcis",
                                   "donne une meilleure image de l'entreprise", "improve the brand image",
                                   "compresse les images", "les images sont trop grandes"])
def test_not_picture_asks(words):
    assert not codemedia.wants(words)


def test_the_model_plan_is_validated():
    ok = codemedia.check({"images": [{"subject": "Château de Chambord", "english": "Chambord castle", "alt": "Chambord"},
                                     {"subject": "https://images.unsplash.com/x.jpg", "english": "", "alt": "x"},
                                     {"subject": "graphique des visites", "english": "visits chart", "alt": "g"},
                                     {"subject": "château de chambord", "english": "", "alt": "twice"}]})  # fmt: skip
    assert [x["subject"] for x in ok] == ["Château de Chambord"]
    assert codemedia.check({"images": []}) == []  # no picture helps: a valid plan
    assert codemedia.check({"nope": 1}) is None and codemedia.check("x") is None
    assert codemedia.schema()["properties"]["images"]["maxItems"] == codemedia.MAX_PLANNED


def test_headings_stand_in_when_the_model_cannot_answer():
    subjects = [x["subject"] for x in codemedia.by_rule(code.files_of(DOC))]
    assert subjects == ["Château de Chambord", "Château de Chenonceau"]  # « Contact » names no picture
    js = [{"name": "script.js", "lang": "js", "text": "const c = [{ nom: 'Azay-le-Rideau', img: '' }]"}]
    assert codemedia.by_rule(js)[0]["subject"] == "Azay-le-Rideau"


# ------------------------------------------------------------------ the guard


def test_invented_addresses_are_found_everywhere_and_replaced_or_removed():
    files = [
        {"name": "index.html", "lang": "html", "text":
            f'<img src="{UNSPLASH}" alt="Château de Chenonceau">\n<img src="https://picsum.photos/400" alt="">\n'
            '<img src="images/chateau-de-chambord.jpg" alt="Chambord">\n<img src="data:image/png;base64,AA" alt="">\n'
            '<img src="photos/blois.jpg" alt="Château de Blois">\n'
            '<img src="https://example.org/mine.png" alt="mine">'},
        {"name": "style.css", "lang": "css", "text":
            ".hero { background: url('https://images.unsplash.com/photo-1.jpg') }\n"
            "@font-face { src: url(https://fonts.example/f.woff2) }"},
        {"name": "script.js", "lang": "js", "text":
            "const c = [{ name: 'Amboise', img: 'https://upload.wikimedia.org/x/Amboise.jpg' }];"},
    ]  # fmt: skip
    allowed = codemedia.allowed_urls("voici mon image https://example.org/mine.png")
    bad = codemedia.scan(files, allowed, {"index.html", "images/chateau-de-chambord.jpg"})
    got = {(x["how"], x["url"]): x["query"] for x in bad}
    assert got[("img", UNSPLASH)] == "Château de Chenonceau"
    assert got[("img", "https://picsum.photos/400")] == ""  # nothing says what it shows: removed
    assert got[("img", "photos/blois.jpg")] == "Château de Blois"  # a local name no file carries
    assert got[("js", "https://upload.wikimedia.org/x/Amboise.jpg")] == "Amboise"  # the name beside it
    assert ("css", "https://images.unsplash.com/photo-1.jpg") in got
    assert not any("example.org" in u or "woff2" in u or u.startswith("data:") for _, u in got)  # the person's own
    out = codemedia.apply(files, bad, {UNSPLASH: "images/chateau-de-chenonceau.jpg"})
    text = "\n".join(f["text"] for f in out)
    assert "unsplash" not in text and "picsum" not in text and "photos/blois" not in text
    assert 'src="images/chateau-de-chenonceau.jpg"' in text and "upload.wikimedia" not in text
    assert "background: none" in text and "https://example.org/mine.png" in text
    assert codemedia.report(bad, {UNSPLASH: "x"}, "fr").startswith("5 adresses d'image écrites sans source")


def test_credits_footer_and_alt_texts_are_written_and_kept_up_to_date():
    doc = {"kind": "code", "media": {}}
    name, entry = codemedia.register(doc, _media("Château de Chambord", "w1"), "Château de Chambord",
                                     "Le château de Chambord")  # fmt: skip
    assert name == "images/chateau-de-chambord.jpg" and entry["file"] == name and entry["data"]
    files = [{"name": "index.html", "lang": "html", "text": f'<body><img src="{name}" alt=""></body>'}]
    out = codemedia.with_credits(files, doc, "fr")[0]["text"]
    assert 'alt="Le château de Chambord"' in out and 'data-bird="credits"' in out
    assert "Crédits des images" in out and "Jean Dupont" in out and "CC BY-SA 4.0" in out
    assert 'href="https://commons.wikimedia.org/wiki/File:Château_de_Chambord.jpg"' in out
    again = codemedia.with_credits([{**files[0], "text": out}], doc, "fr")[0]["text"]
    assert again.count('data-bird="credits"') == 1  # rewritten, never doubled
    import re

    gone = codemedia.with_credits([{**files[0], "text": re.sub(r"<img[^>]*>", "", out)}], doc, "fr")[0]["text"]
    assert "data-bird" not in gone
    assert "images/chateau-de-chambord.jpg" in codemedia.credits_md({"media": doc["media"]})


def test_the_picture_file_survives_the_browser_round_trip():
    doc = json.loads(json.dumps(DOC))
    doc["media"] = {"w1": {"kind": "web", "alt": "a", "credit": "c", "licence": "CC0", "source": "https://x.org/a",
                           "file": "images/chambord.jpg"},
                    "w2": {"kind": "web", "alt": "b", "file": "../../etc/passwd"}}  # fmt: skip
    out = dsl.validate(doc)
    assert out["media"]["w1"]["file"] == "images/chambord.jpg" and "file" not in out["media"]["w2"]


# ------------------------------------------------------------------ a turn: plan, search, patch, guard


ANSWER = ("Voici :\n```html index.html\nindex.html\n```\n```html index.html\n"
          + PAGE.replace("<p>Le plus grand.</p>", '<img src="images/chateau-de-chambord.jpg" alt="Le château de '
                         'Chambord"><p>Le plus grand.</p>')
          .replace("<p>Le château des dames.</p>", f'<img src="{UNSPLASH}" alt="Château de Chenonceau"><p>Le château '
                   'des dames.</p>')
          + "\n```\nLes images sont ajoutées.")  # fmt: skip


def test_add_pictures_to_a_page_plans_searches_and_never_keeps_an_invented_address(monkeypatch):
    from fastapi.testclient import TestClient

    from birds.canvas import codekit

    seen = []

    def search(q, fetch, exclude=None, mid="w1", deadline=None, judge=None, lang="", also=()):
        seen.append(q)
        return _media(q, mid)

    monkeypatch.setattr(images, "search_web", search)
    monkeypatch.setattr(codekit, "resolve_mode", lambda *a, **k: ("model", "json"))
    plan = [{"subject": "Château de Chambord", "english": "Chambord castle", "alt": "Le château de Chambord"},
            {"subject": "Château de Chenonceau", "english": "Chenonceau castle", "alt": "Château de Chenonceau"}]
    monkeypatch.setattr(codemedia, "ask", lambda *a, **k: (plan, {"seconds": 0.1}))
    app, llm = _app([ANSWER])
    with TestClient(app) as client:
        events = _chat(client, "ajoute des images", canvas=_canvas_body(DOC, "a0123456789ab", 3))
    steps = [e for e in events if e["type"] == "step"]
    assert [(s["index"], s["tool"], s["arguments"]["query"]) for s in steps if s["status"] == "running"][:2] == [
        (0, "find_images", "Château de Chambord"), (1, "find_images", "Château de Chenonceau")]
    assert {s["status"] for s in steps if s["tool"] == "find_images"} >= {"done"}
    assert seen[:2] == ["Château de Chambord", "Château de Chenonceau"]
    prompt = json.loads(llm.prompts[-1] if llm.prompts[-1].startswith("{") else llm.prompts[0])
    sent = prompt["messages"][-1]["content"]
    assert "[Images trouvées par Bird]" in sent and "images/chateau-de-chambord.jpg" in sent
    media = [m for e in events if e["type"] == "canvas_media" for m in e["media"]]
    assert {m["file"] for m in media} == {"images/chateau-de-chambord.jpg", "images/chateau-de-chenonceau.jpg"}
    final = [e for e in events if e["type"] == "canvas" and e["phase"] == "final"][-1]
    page = next(f["text"] for f in final["doc"]["code"]["files"] if f["name"] == "index.html")
    assert "unsplash" not in json.dumps(final["doc"])
    assert 'src="images/chateau-de-chenonceau.jpg"' in page and 'data-bird="credits"' in page
    assert {m["file"] for m in final["doc"]["media"].values()} == {"images/chateau-de-chambord.jpg",
                                                                    "images/chateau-de-chenonceau.jpg"}
    answer = next(e for e in events if e["type"] == "answer")
    assert "```" not in answer["content"]  # no empty « HTML · Copier » block
    assert "2 images sous licence libre dans la page" in answer["content"] and "Jean Dupont" in answer["content"]
    assert "1 adresse d'image écrite sans source vérifiable : 1 remplacée" in answer["content"]
    assert answer["canvas"]["hints"]["images"] is True  # no « Ajouter des images » chip after this turn


def test_no_picture_found_adds_nothing_and_says_so(monkeypatch):
    from fastapi.testclient import TestClient

    from birds.canvas import codekit

    monkeypatch.setattr(images, "search_web", lambda *a, **k: None)
    monkeypatch.setattr(codekit, "resolve_mode", lambda *a, **k: ("rules", ""))
    app, llm = _app([ANSWER])
    with TestClient(app) as client:
        events = _chat(client, "ajoute des images", canvas=_canvas_body(DOC, "a0123456789ab", 3))
    sent = json.loads(llm.prompts[0])["messages"][-1]["content"]
    assert "Bird n'a trouvé aucune image sous licence libre" in sent
    assert [s for s in events if s["type"] == "step" and s["tool"] == "find_images" and s["status"] == "error"]
    final = [e for e in events if e["type"] == "canvas" and e["phase"] == "final"][-1]
    page = json.dumps(final["doc"])
    assert "unsplash" not in page and "chateau-de-chambord.jpg" not in page  # a local name no file carries: removed
    answer = next(e for e in events if e["type"] == "answer")["content"]
    assert "aucune image sous licence libre" in answer and "2 retirées" in answer


# ------------------------------------------------------------------ the other fixes of the report


def test_canvas_code_files_are_readable_and_the_kit_is_its_summary(tmp_path):
    from types import SimpleNamespace

    from birds.harness import repair
    from birds.harness.tools import files as ftools
    from birds.web import canvas_web

    kit = {"name": "kit.css", "lang": "css", "text": "/* kit.css — le kit de Bird */\n:root{--bg:#fff}\n" * 40}
    doc = {**DOC, "code": code.make_code([*code.files_of(DOC), kit])}
    paths = canvas_web.materialize({"aid": "a1", "version": 1, "doc": doc}, tmp_path)
    assert "canvas/style.css" in paths and "canvas/kit.css" in paths
    ctx = SimpleNamespace(workspace=tmp_path, config=SimpleNamespace(max_file_bytes=1_000_000), attached=False,
                          files=[])  # fmt: skip
    assert ftools.read_file({"path": "canvas/style.css"}, ctx) == "h2 { color: navy }"
    summary = ftools.read_file({"path": "canvas/kit.css"}, ctx)
    assert "le kit de Bird (résumé)" in summary and "ne le réécris jamais" in summary and len(summary) < 2000
    assert ftools.read_file({"path": "kit.css"}, ctx) == summary  # found by its name
    # the same read under two spellings is one call for the repeat guard: never twice in a row
    assert repair.canonical("read_file", {"path": "canvas/kit.css"}) == repair.canonical("read_file", {"path": "kit.css"})


def test_an_empty_fence_never_reaches_the_answer():
    found = code.parse_files(ANSWER)
    assert [f["name"] for f in found["files"]] == ["index.html"]
    assert "```" in found["before"]  # the fence holding only « index.html » (live 02/12/2026)
    out = turn.chat_text("code", {"kind": "code", "code": code.make_code(found["files"])}, "fr", found["before"],
                         found["after"], verb="patch", version=4,
                         changes=[{"name": "index.html", "status": "changed", "plus": 2, "minus": 2}])  # fmt: skip
    assert "```" not in out and "index.html +2 −2" in out
    assert code.prose("**index.html**\n```html\n<p>x</p>\n```\nFini.") == "Fini."


def test_a_picture_inside_a_document_sentence_is_searched_never_kept():
    r: list[str] = []
    doc = dsl.parse(f"# Rapport\n## Chambord\nLe château ![Chambord]({UNSPLASH}) est grand.\n"
                    '<img src="https://images.unsplash.com/photo-2.jpg" alt="Chenonceau">\n'
                    f"![]({UNSPLASH})\n", "doc", "fr", r)  # fmt: skip
    parts = doc["blocks"][0]["parts"]
    assert parts[0] == {"t": "text", "text": "Le château est grand."}
    assert [p["query"] for p in parts if p["t"] == "image"] == ["Chambord", "Chenonceau"]  # an id names nothing
    assert "unsplash" not in json.dumps(doc)


def test_reasoning_floor_of_canvas_turns():
    from birds.web import canvas_web

    p = turn.Plan("patch", "code", "a1", DOC, 3)
    assert canvas_web.reasoning_floor(p, 2) == "faucon" and canvas_web.reasoning_floor(p, 0) == "hirondelle"
    assert canvas_web.reasoning_floor(turn.Plan("direct", "doc", "a1"), 0) is None


def test_auto_never_reasons_below_the_floor(monkeypatch, tmp_path):
    from birds.harness import FakeClient
    from birds.harness import reflexion as reflex
    from birds.harness.agent import Agent, Hooks
    from birds.harness.config import Config
    from tests.test_web import _Tok

    monkeypatch.setattr(reflex, "decide", lambda *a, **k: reflex.Choice("colibri", "model"))
    seen = []
    cfg = Config(workspace=tmp_path, reflexion_floor="faucon")
    agent = Agent(FakeClient(["Bonjour."]), _Tok(), cfg, hooks=Hooks(on_reflexion=seen.append))
    agent.run("ajoute des images", reflexion="auto")
    assert seen[0]["level"] == "faucon"
    seen.clear()
    Agent(FakeClient(["Bonjour."]), _Tok(), cfg, hooks=Hooks(on_reflexion=seen.append)).run("x", reflexion="colibri")
    assert seen[0]["level"] == "colibri"  # a bird the person chose stays


# ------------------------------------------------------------------ review 03/12/2026: the other ways in


@pytest.mark.parametrize("name,lang,text,url", [
    ("index.html", "html", '<svg><image href="https://x.org/d.jpg" width="10"/></svg>', "https://x.org/d.jpg"),
    ("index.html", "html", '<svg><image xlink:href="https://x.org/e"/></svg>', "https://x.org/e"),
    ("index.html", "html", '<video poster="https://x.org/h"></video>', "https://x.org/h"),
    ("index.html", "html", '<input type="image" src="https://x.org/i">', "https://x.org/i"),
    ("index.html", "html", '<link rel="icon" href="https://x.org/j.png">', "https://x.org/j.png"),
    ("index.html", "html", '<meta property="og:image" content="https://x.org/k.jpg">', "https://x.org/k.jpg"),
    ("index.html", "html", '<object data="https://x.org/m.svg"></object>', "https://x.org/m.svg"),
    ("index.html", "html", '<div style="background:url(https://images.example.com/abc123)"></div>',
     "https://images.example.com/abc123"),
    ("style.css", "css", '.h{background-image:image-set("https://x.org/g.jpg" 1x);color:red}', "https://x.org/g.jpg"),
    ("script.js", "js", 'const i = new Image(); i.src = "https://cdn.example.com/castle?w=600";',
     "https://cdn.example.com/castle?w=600"),
    ("script.js", "js", "const d = [{ nom: 'Chambord', photo: 'https://cdn.example.com/c1' }];",
     "https://cdn.example.com/c1"),
    ("script.js", "js", 'el.style.backgroundImage = "url(https://x.org/q)";', "https://x.org/q"),
])
def test_every_way_a_page_shows_a_picture_is_guarded(name, lang, text, url):
    files = [{"name": name, "lang": lang, "text": text}]
    bad = codemedia.scan(files, set(), {name})
    assert [x["url"] for x in bad] == [url]
    assert url not in codemedia.apply(files, bad, {})[0]["text"]
    put = codemedia.apply(files, bad, {url: "images/chambord.jpg"})[0]["text"]
    assert url not in put and "images/chambord.jpg" in put


@pytest.mark.parametrize("name,lang,text", [
    ("index.html", "html", '<a href="https://fr.wikipedia.org/wiki/Chambord">Wikipédia</a><abbr title="x">x</abbr>'),
    ("index.html", "html", '<link rel="stylesheet" href="kit.css"><link rel="preconnect" href="https://fonts.gstatic.com">'),
    ("style.css", "css", "@import url(https://fonts.googleapis.com/css2?family=Inter);"),
    ("style.css", "css", "@font-face{font-family:X;src:url(https://x.org/font)}"),
    ("script.js", "js", 'fetch("https://api.open-meteo.com/v1/forecast?latitude=47")'),
])
def test_links_fonts_and_apis_are_not_pictures(name, lang, text):
    files = [{"name": name, "lang": lang, "text": text}]
    assert codemedia.scan(files, set(), {name, "kit.css"}) == []


def test_two_files_of_the_same_name_in_two_folders_are_two_reads():
    from birds.harness import repair

    c = repair.canonical
    assert c("read_file", {"path": "canvas/kit.css"}) == c("read_file", {"path": "./kit.css"})
    assert c("read_file", {"path": "pieces-jointes/mail.txt"}) == c("read_file", {"path": "mail.txt"})
    assert c("read_file", {"path": "data/a.csv"}) != c("read_file", {"path": "b/a.csv"})
    assert c("read_file", {"path": "src/index.html"}) != c("read_file", {"path": "index.html"})
