"""Offline evaluation of new code pages with pictures and research (live report 04/12/2026: « Crée un mini-site sur
biarritz avec des images » came back with an emoji, « à compléter » and two mail chips; « toujours pas d'images »).

    .venv/bin/python scripts/code_create_images_eval.py                 # this tree
    .venv/bin/python scripts/code_create_images_eval.py --before BASE   # BASE: an older tree (git archive), same set

A fixed set of code-canvas turns, run through the real web turn (server, canvas, guard) with no model and no
network: the model is scripted (it writes what production wrote: an emoji in .art, a figure, an invented Unsplash
address, and ignores the picture files it was given — the worst case), the picture search answers with recorded
fixtures, the research with a recorded Wikipedia sheet, the kit's decision is the rules' (live, the model decides:
codekit.decide). Measures, per tree:

- ``pictures_asked``: asked pages (a city minisite « avec des images », a product landing « avec des photos ») whose
  final version shows local free-licence picture files, each with its alt text, and the credit footer;
- ``pictures_refused``: pages that want none (a portfolio « sans images », a page on a company) with no picture;
- ``invented_left``: picture addresses the model made up still in a final page (all cases);
- ``researched``: the page on a real subject carries a « Sources » footer and lost its unsourced figure;
- ``turns``: the next turns on an open page — « toujours pas d'images » adds pictures, « change l'image du haut »
  replaces the top one (new file, credit updated), « sans images » takes them out with their credits;
- ``mail_chips``: a mail next step under a web page, dropped by the next steps' check;
- ``refusals`` (review 04/12/2026): « pas d'images », « je ne veux pas d'images », « no pictures » on the open page
  take its pictures out (never add some), and a model reading « remove all images » removes them all;
- ``remembered_no``: after « sans images », a later edit where the model writes a picture address gets no picture;
- ``unsourced_tiles``: key-figure tiles and definitions no source carries still on a researched page (lower is
  better), and ``kept_facts`` the sourced ones kept;
- ``page_chips``: page features with a mail in their name (« formulaire newsletter », « lien mailto ») kept.
Prints one JSON line per tree; ``--before`` prints both and the deltas.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

UNSPLASH = "https://images.unsplash.com/photo-1507525428034-b723cf961d3e?w=1200"
CORPUS = ("Biarritz est une commune française située dans le département des Pyrénées-Atlantiques, en région "
          "Nouvelle-Aquitaine. Station balnéaire de la côte basque, elle est connue pour la Grande Plage, le Rocher "
          "de la Vierge et le surf.")  # fmt: skip


def page(title: str, h2: str, extra: str = "", invent: bool = False) -> str:
    """What the model wrote in production: an emoji in .art (« Aucune image ni police en ligne »), a figure no
    source gives; ``invent``: an address it made up too (the other recorded shape)."""
    pic = f"<img src=\"{UNSPLASH}\" alt=\"{h2}\">" if invent else ""
    return (f"```html index.html\n<!doctype html><html lang=\"fr\"><head><meta charset=\"utf-8\"><title>{title}</title>"
            "<link rel=\"stylesheet\" href=\"kit.css\"><link rel=\"stylesheet\" href=\"style.css\"></head><body>"
            f"<section class=\"hero\"><div class=\"wrap hero-grid\"><div><h1>{title.split(' — ')[0]}</h1>"
            f"<p class=\"lead\">{extra or 'Une page claire.'}</p></div><div class=\"art\" role=\"img\" "
            "aria-label=\"illustration\">🌊</div></div></section><main class=\"wrap\">"
            f"<section class=\"section\"><h2>{h2}</h2><p>Un texte.</p>{pic}</section>"
            "</main></body></html>\n```\n```css style.css\nh1{color:var(--accent)}\n```\n")


CREATE = [
    ("city", "Crée un mini-site sur biarritz avec des images", True,
     page("Biarritz — la perle de la côte basque", "La Grande Plage",
          "Biarritz est une station balnéaire de la côte basque. Elle accueille 99 999 surfeurs par an.")),
    ("product", "Crée une landing page pour mes chaussures de trail, avec des photos", True,
     page("Trail X — chaussures de trail", "Accroche sur tous les terrains")),
    ("portfolio", "Fais un portfolio de photographe sans images", False, page("Portfolio — Léa", "Projets", invent=True)),
    ("company", "Crée une page sur notre entreprise de plomberie", False, page("Plomberie Martin — Lyon", "Services", invent=True)),
]


def _jpeg() -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (900, 600), (70, 120, 170)).save(buf, "JPEG")
    return buf.getvalue()


def _patch(found=True):
    """The recorded search and research (no network)."""
    from birds.canvas import codekit, images
    from birds.harness import grounding
    from birds.harness import office_media as om

    n = {"k": 0}

    def search(q, fetch, exclude=None, mid="w1", deadline=None, judge=None, lang="", also=()):
        n["k"] += 1
        name = re.sub(r"\W+", "_", q)
        return om.Media(id=mid, kind="web", data=_jpeg(), fmt="jpeg", w=900, h=600, alt=q, title=name,
                        credit="Photo : fixture — CC BY-SA 4.0 — Wikimedia Commons", licence="CC BY-SA 4.0",
                        source=f"https://commons.wikimedia.org/wiki/File:{name}_{n['k']}.jpg")  # fmt: skip

    images.search_web = search
    codekit.resolve_mode = lambda *a, **k: ("rules", "")

    def build(tool, choice, lang="fr", **k):
        if "biarritz" not in choice.subject.lower():
            return grounding.Sheet(subject=choice.subject, status="none")
        return grounding.Sheet(subject=choice.subject, status="found", lines=[(1, CORPUS)], corpus=CORPUS,
                               sources=[{"url": "https://fr.wikipedia.org/wiki/Biarritz", "title": "Biarritz",
                                         "licence": "CC BY-SA 4.0"}], research="entity", source=choice.source)  # fmt: skip

    grounding.build = build


def _final(events):
    finals = [e for e in events if e.get("type") == "canvas" and e.get("phase") == "final"]
    return finals[-1]["doc"] if finals else None


def _index(doc) -> str:
    if not doc:
        return ""
    return next((f["text"] for f in doc["code"]["files"] if f["name"] == "index.html"), "")


def _shows_pictures(text: str) -> bool:
    imgs = re.findall(r"<img\b[^>]*>", text)
    local = [t for t in imgs if re.search(r'src="images/[\w-]+\.(?:jpg|png)"', t)]
    return bool(local) and all(re.search(r'\balt="[^"]+"', t) for t in local) and 'data-bird="credits"' in text


def measure() -> dict:
    from fastapi.testclient import TestClient

    from birds.canvas import code
    from tests.test_canvas import _app, _canvas_body, _chat

    _patch()
    out = {"pictures_asked": [0, 0], "pictures_refused": [0, 0], "invented_left": 0, "researched": [0, 1],
           "turns": [0, 3], "mail_chips": [0, 1], "refusals": [0, 4], "remembered_no": [0, 1], "unsourced_tiles": 0,
           "kept_facts": [0, 2], "page_chips": [0, 2]}
    city = None
    for cid, words, asked, answer in CREATE:
        app, _llm = _app([answer])
        with TestClient(app) as client:
            doc = _final(_chat(client, words))
        text = _index(doc)
        out["invented_left"] += text.count("unsplash")
        key = "pictures_asked" if asked else "pictures_refused"
        out[key][1] += 1
        out[key][0] += int(_shows_pictures(text) if asked else "<img" not in text)
        if cid == "city":
            city = doc
            out["researched"][0] += int('data-bird="sources"' in text and "99 999" not in text)
    # ---- the next turns on an open page about Biarritz
    bare = {"kind": "code", "title": "Biarritz", "lang": "fr", "code": code.make_code([
        {"name": "index.html", "lang": "html", "text": page("Biarritz — un minisite", "La Grande Plage").split(
            "\n", 1)[1].rsplit("\n```\n```css", 1)[0]}])}  # fmt: skip
    same = "```html index.html\n" + _index(bare) + "\n```"
    app, _ = _app([same])
    with TestClient(app) as client:
        doc = _final(_chat(client, "toujours pas d'images", canvas=_canvas_body(bare, "a0123456789ab", 1)))
    out["turns"][0] += int(_shows_pictures(_index(doc)))
    if city and _shows_pictures(_index(city)):
        old = set(re.findall(r'src="(images/[\w-]+\.jpg)"', _index(city)))
        top = re.search(r'<img\b[^>]*src="(images/[\w-]+\.jpg)"', _index(city)).group(1)
        app, _ = _app(["```html index.html\n" + _index(city) + "\n```"])
        with TestClient(app) as client:
            doc = _final(_chat(client, "change l'image du haut", canvas=_canvas_body(city, "a0123456789ab", 1)))
        new = _index(doc)
        out["turns"][0] += int(top not in new and bool(set(re.findall(r'src="(images/[\w-]+\.jpg)"', new)) - old)
                               and 'data-bird="credits"' in new)  # fmt: skip
        app, _ = _app(["```html index.html\n" + _index(city) + "\n```"])
        with TestClient(app) as client:
            doc = _final(_chat(client, "sans images", canvas=_canvas_body(city, "a0123456789ab", 1)))
        new = _index(doc)
        out["turns"][0] += int(bool(doc) and "<img" not in new and "data-bird=\"credits\"" not in new)
        for words in ("pas d'images", "je ne veux pas d'images", "no pictures"):
            app, _ = _app(["```html index.html\n" + _index(city) + "\n```"])
            with TestClient(app) as client:
                doc = _final(_chat(client, words, canvas=_canvas_body(city, "a0123456789ab", 1)))
            new = _index(doc) if doc else _index(city)
            out["refusals"][0] += int("<img" not in new and not set(re.findall(r'src="(images/[\w-]+\.jpg)"', new))
                                      - set(re.findall(r'src="(images/[\w-]+\.jpg)"', _index(city))))  # fmt: skip
        from birds.canvas import codemedia

        got = codemedia.check_edit({"op": "remove", "target": "all images"}, code.files_of(city), city)
        out["refusals"][0] += int(bool(got) and got["target"] == "all")
    # ---- « sans images » two turns ago, then a section the model illustrates with an address it made up
    from tests.test_web import post_chat

    plain = {"kind": "code", "title": "Biarritz", "lang": "fr", "code": code.make_code([{"name": "index.html",
             "lang": "html", "text": "<!doctype html><html lang=\"fr\"><body><h1>Biarritz</h1></body></html>"}])}
    patched = ("```html index.html\n<!doctype html><html lang=\"fr\"><body><h1>Biarritz</h1><section><h2>Les plages</h2>"
               f"<img src=\"{UNSPLASH}\" alt=\"Grande Plage\"><p>Du sable.</p></section></body></html>\n```")
    msgs = [{"role": "user", "content": "Fais un site sur Biarritz"}, {"role": "assistant", "content": "Voici."},
            {"role": "user", "content": "sans images"}, {"role": "assistant", "content": "Images retirées."},
            {"role": "user", "content": "ajoute une section sur les plages"}]  # fmt: skip
    app, _ = _app([patched])
    with TestClient(app) as client:
        doc = _final(post_chat(client, {"messages": msgs, "canvas": _canvas_body(plain, "a0123456789ab", 3)}))
    out["remembered_no"][0] += int(bool(doc) and "<img" not in _index(doc) and "Les plages" in _index(doc))
    # ---- the research audit of key-figure tiles and definitions (the Minisite template's « En chiffres »)
    from birds.canvas import codemedia
    from birds.harness import grounding

    ev = grounding.Evidence(CORPUS + " La commune compte 25 404 habitants.", CREATE[0][1], subject="Biarritz")
    tiles = ('<dl class="facts card"><dt>Département</dt><dd>Pyrénées-Atlantiques</dd><dt>Population</dt>'
             '<dd>25 404 habitants</dd><dt>Plages</dt><dd>6</dd></dl><section id="chiffres"><h2>En chiffres</h2>'
             '<div class="kpis"><div class="card kpi"><p class="label">Plages</p><p class="value">6</p></div>'
             '<div class="card kpi"><p class="label">Km de côte</p><p class="value">12</p></div>'
             '<div class="card kpi"><p class="label">Surfeurs</p><p class="value">3 millions</p></div></div></section>')
    audited = codemedia.audit_page([{"name": "index.html", "lang": "html", "text": tiles}], ev, "fr")[0][0]["text"]
    out["unsourced_tiles"] = sum(int(x in audited) for x in ('<dd>6</dd>', '"value">6<', '"value">12<', "3 millions"))
    out["kept_facts"][0] = sum(int(x in audited) for x in ("Pyrénées-Atlantiques", "25 404 habitants"))
    # ---- the next steps under the page
    from birds.harness import nextsteps as N

    obj = {"suggestions": [{"needs": "office", "label": "Fais un brouillon de mail de lancement",
                            "prompt": "Fais un brouillon de mail de lancement."}]}  # fmt: skip
    element = N.element_line("fr", canvas="code « Biarritz » v1 (index.html, kit.css, style.css) — page web")
    try:
        kept, _ = N.validate(obj, request=CREATE[0][1], element=element)
    except TypeError:  # an older tree: no element in the check
        kept, _ = N.validate(obj, request=CREATE[0][1])
    out["mail_chips"][0] += int(not kept)
    page_steps = {"suggestions": [{"needs": "edit", "label": "Ajouter un formulaire newsletter",
                                   "prompt": "Ajoute un formulaire newsletter à la page."},
                                  {"needs": "edit", "label": "Ajouter un lien mailto",
                                   "prompt": "Ajoute un lien mailto vers l'office de tourisme."}]}  # fmt: skip
    try:
        kept, _ = N.validate(page_steps, request=CREATE[0][1], element=element)
    except TypeError:
        kept, _ = N.validate(page_steps, request=CREATE[0][1])
    out["page_chips"][0] += len(kept)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--before", help="an older tree to measure the same way")
    ap.add_argument("--root", help=argparse.SUPPRESS)
    a = ap.parse_args()
    if a.root:
        sys.path.insert(0, a.root)
        os.chdir(a.root)
        print(json.dumps(measure(), ensure_ascii=False))
        return
    sys.path.insert(0, str(ROOT))
    now = measure()
    if not a.before:
        print(json.dumps(now, ensure_ascii=False))
        return
    raw = subprocess.run([sys.executable, __file__, "--root", a.before], capture_output=True, text=True, check=True,
                         env={**os.environ, "PYTHONPATH": a.before}).stdout.strip().splitlines()[-1]  # fmt: skip
    before = json.loads(raw)
    print(json.dumps({"before": before, "after": now}, ensure_ascii=False))


if __name__ == "__main__":
    main()
