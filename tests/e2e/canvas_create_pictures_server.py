"""A local Bird for tests/e2e/canvas_code_create_pictures.spec.js (live report 04/12/2026: « Crée un mini-site sur
biarritz avec des images » came back with an emoji and « à compléter »). A scripted model (no endpoint) that writes
what production wrote (an emoji in .art, a figure no source gives); the picture search answers with the real
free-licence photographs the demo already records (Mont-Saint-Michel, Flickr via Openverse, real authors and licences;
birds/web/static/demo/msm-*.webp), the research with a recorded Wikipedia sheet. Nothing is fetched.
    .venv/bin/python tests/e2e/canvas_create_pictures_server.py 9263 &"""

import os
import sys
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("BIRD_ROUTER", "model")  # the model decides (scripted here), as live

from birds.canvas import images  # noqa: E402
from birds.harness import grounding  # noqa: E402
from birds.harness import office_media as om  # noqa: E402
from birds.harness.llm import FakeClient  # noqa: E402
from birds.web.backends import HarnessBackend  # noqa: E402
from birds.web.server import create_app  # noqa: E402
from tests.test_web import _Tok, settings  # noqa: E402

SHOTS = [
    ("msm-1", "https://www.flickr.com/photos/107126237@N06/20973641965", "Mont Saint Michel pano",
     "tomas.defranceschi", "Domaine public"),
    ("msm-2", "https://www.flickr.com/photos/82955120@N05/13590815493", "Mont Saint-Michel Abbey - Pink Fantasy",
     "Bold Frontiers", "CC BY 2.0"),
    ("msm-3", "https://www.flickr.com/photos/80901381@N04/7830315484", "Stormy Sky Above Mont Saint-Michel",
     "A Guy Taking Pictures", "CC BY 2.0"),
]  # fmt: skip


def recorded(q: str, mid: str, exclude=None):
    """The first recorded photograph the query fits and the page does not hold yet (« change l'image du haut »)."""
    ql, gone = q.lower(), set(exclude or ())
    order = ([1] if "abba" in ql else [2] if ("ciel" in ql or "sky" in ql) else [0]) + [0, 1, 2]
    for k in order:
        name, page, title, author, lic = SHOTS[k]
        if page in gone:
            continue
        from PIL import Image

        im = Image.open(ROOT / "birds/web/static/demo" / f"{name}.webp").convert("RGB")
        data, fmt, w, h = om.encode(im, 200_000, 1280)
        return om.Media(id=mid, kind="web", data=data, fmt=fmt, w=w, h=h, alt=title, title=title,
                        credit=f"{author} — {lic} — Flickr via Openverse", licence=lic, source=page)  # fmt: skip
    return None


images.search_web = (lambda q, fetch, exclude=None, mid="w1", deadline=None, judge=None, lang="", also=():
                     recorded(q, mid, exclude))  # fmt: skip

CORPUS = ("Le Mont-Saint-Michel est une commune française située dans le département de la Manche, en Normandie. "
          "Le site, avec sa baie, est inscrit au patrimoine mondial de l'UNESCO depuis 1979. L'abbaye du "
          "Mont-Saint-Michel est un édifice religieux catholique bâti sur le rocher.")  # fmt: skip


def recorded_sheet(tool, choice, lang="fr", **k):
    if "michel" not in choice.subject.lower():
        return grounding.Sheet(subject=choice.subject, status="none")
    return grounding.Sheet(subject=choice.subject, status="found", lines=[(1, CORPUS)], corpus=CORPUS,
                           sources=[{"url": "https://fr.wikipedia.org/wiki/Mont-Saint-Michel",
                                     "title": "Mont-Saint-Michel — Wikipédia", "licence": "CC BY-SA 4.0"}],
                           research="entity", source=choice.source)  # fmt: skip


grounding.build = recorded_sheet

# what production wrote: the drawn illustration (an emoji) in .art, a figure no source gives
PAGE = """```html index.html
<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Le Mont-Saint-Michel — merveille de l'Occident</title>
<link rel="stylesheet" href="kit.css"><link rel="stylesheet" href="style.css"></head>
<body>
<header class="site-head"><div class="wrap bar"><a class="brand" href="#">Mont-Saint-Michel</a></div></header>
<section class="hero"><div class="wrap hero-grid"><div><p class="eyebrow">Normandie</p>
<h1>Le Mont-Saint-Michel</h1>
<p class="lead">Une commune de la Manche, en Normandie, inscrite avec sa baie au patrimoine mondial de l'UNESCO
depuis 1979 [1].</p>
<p class="lead">Il accueille 3 456 789 visiteurs chaque année.</p></div>
<div class="art" role="img" aria-label="illustration">🏰</div></div></section>
<main class="wrap">
<section class="section"><h2>L'abbaye</h2><p>Un édifice religieux catholique bâti sur le rocher [1].</p></section>
</main>
<footer class="site-foot"><div class="wrap"><p class="muted small">Page créée avec Bird.</p></div></footer>
</body></html>
```
```css style.css
.hero h1 { color: var(--accent); }
```"""

PLAN = ('{"images": [{"subject": "Mont-Saint-Michel", "english": "Mont Saint-Michel", "alt": "Le Mont-Saint-Michel '
        'vu depuis la baie"}, {"subject": "Abbaye du Mont-Saint-Michel", "english": "Mont Saint-Michel abbey", "alt": '
        '"L\'abbaye au sommet du rocher"}]}')  # fmt: skip  (the third recorded photograph: the new top picture)
KIT = ('{"template": "minisite", "patterns": ["gallery"], "apis": [], "images": true, '
       '"subject": "Mont-Saint-Michel"}')  # fmt: skip


class Scripted(FakeClient):
    def generate(self, prompt, max_tokens, stop, *, on_token=None, think_limit=None, **kw):
        tail = prompt[-3000:]
        if "Tu choisis, pour la page web que Bird va écrire" in prompt:
            self.outputs = [KIT]
        elif "[Images] Bird va écrire cette page web" in tail:
            self.outputs = [PLAN]
        elif "[Images] Que demande la personne aux images" in tail:
            last = tail.rsplit("Demande", 1)[-1].lower()
            op = ('{"op": "remove", "target": "all", "subject": ""}' if "sans" in last else
                  '{"op": "replace", "target": "hero", "subject": "Mont-Saint-Michel"}' if "change" in last else
                  '{"op": "add", "target": "all", "subject": ""}')  # fmt: skip
            self.outputs = [op]
        elif '"level"' in prompt[-400:] or "colibri" in prompt[-2000:]:
            self.outputs = ['{"level":"hirondelle"}']
        elif "[Canevas]" in prompt or "[Canvas]" in prompt:
            self.outputs = [PAGE]
        else:
            self.outputs = [""]
        return super().generate(prompt, max_tokens, stop, on_token=on_token, think_limit=think_limit, **kw)


backend = HarnessBackend(Scripted([]), _Tok(), kind="completions", model="bird-test")
app = create_app(settings(), server_backend=backend)
uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]), log_level="warning")
