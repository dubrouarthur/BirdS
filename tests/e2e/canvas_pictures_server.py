"""A local Bird for tests/e2e/canvas_code_pictures.spec.js: a scripted model (no endpoint), and the picture search
answering with the real free-licence photographs the demo already records (Mont-Saint-Michel, Flickr via Openverse,
real authors and licences; birds/web/static/demo/msm-*.webp). Nothing is fetched.
    .venv/bin/python tests/e2e/canvas_pictures_server.py 9262 &"""

import sys
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from birds.canvas import images  # noqa: E402
from birds.harness import office_media as om  # noqa: E402
from birds.harness.llm import FakeClient  # noqa: E402
from birds.web.backends import HarnessBackend  # noqa: E402
from birds.web.server import create_app  # noqa: E402
from tests.test_web import _Tok, settings  # noqa: E402

SHOTS = {
    "abbaye": ("msm-2", "https://www.flickr.com/photos/82955120@N05/13590815493", "Mont Saint-Michel Abbey - Pink Fantasy",
               "Bold Frontiers", "CC BY 2.0"),
    "baie": ("msm-1", "https://www.flickr.com/photos/107126237@N06/20973641965", "Mont Saint Michel pano",
             "tomas.defranceschi", "Domaine public"),
    "ciel": ("msm-3", "https://www.flickr.com/photos/80901381@N04/7830315484", "Stormy Sky Above Mont Saint-Michel",
             "A Guy Taking Pictures", "CC BY 2.0"),
}


def recorded(q: str, mid: str):
    ql = q.lower()
    key = "abbaye" if "abba" in ql else "baie" if ("baie" in ql or "bay" in ql or "marée" in ql) else "ciel"
    name, page, title, author, lic = SHOTS[key]
    from PIL import Image

    im = Image.open(ROOT / "birds/web/static/demo" / f"{name}.webp").convert("RGB")
    data, fmt, w, h = om.encode(im, 200_000, 1280)
    return om.Media(id=mid, kind="web", data=data, fmt=fmt, w=w, h=h, alt=title, title=title,
                    credit=f"{author} — {lic} — Flickr via Openverse", licence=lic, source=page)


images.search_web = lambda q, fetch, exclude=None, mid="w1", deadline=None, judge=None, lang="", also=(): recorded(q, mid)

PAGE = """```html index.html
<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Le Mont-Saint-Michel</title>
<link rel="stylesheet" href="style.css"></head>
<body>
<header class="hero wrap"><p class="eyebrow">Normandie</p><h1>Le Mont-Saint-Michel</h1>
<p class="lead">Une abbaye sur un rocher, au milieu de la plus grande baie à marées d'Europe.</p></header>
<main class="wrap grid">
<article class="card"><h2>L'abbaye</h2><p>Bâtie du VIIIe au XVIe siècle, elle domine le rocher à 80 mètres.</p></article>
<article class="card"><h2>La baie à marée basse</h2><p>Jusqu'à 14 mètres de marnage : la mer se retire à perte de vue.</p></article>
</main>
<footer class="site-foot wrap"><p class="muted small">Page d'exemple créée avec Bird.</p></footer>
</body></html>
```
```css style.css
.grid { grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); }
.card h2 { color: var(--accent); }
.card img { border-radius: 12px; width: 100%; height: auto; aspect-ratio: 3 / 2; object-fit: cover; }
```"""

PATCH = """```html index.html
<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Le Mont-Saint-Michel</title>
<link rel="stylesheet" href="kit.css">
<link rel="stylesheet" href="style.css"></head>
<body>
<header class="hero wrap"><p class="eyebrow">Normandie</p><h1>Le Mont-Saint-Michel</h1>
<p class="lead">Une abbaye sur un rocher, au milieu de la plus grande baie à marées d'Europe.</p></header>
<main class="wrap grid">
<article class="card"><img src="images/l-abbaye.jpg" alt="L'abbaye du Mont-Saint-Michel au coucher du soleil"><h2>L'abbaye</h2><p>Bâtie du VIIIe au XVIe siècle, elle domine le rocher à 80 mètres.</p></article>
<article class="card"><img src="https://images.unsplash.com/photo-1548625361-987767906794?auto=format&fit=crop&w=600&q=80" alt="La baie à marée basse"><h2>La baie à marée basse</h2><p>Jusqu'à 14 mètres de marnage : la mer se retire à perte de vue.</p></article>
</main>
<footer class="site-foot wrap"><p class="muted small">Page d'exemple créée avec Bird.</p></footer>
</body></html>
```"""

DOC = """---
title: Le Mont-Saint-Michel
template: rapport
---
# L'abbaye
Bâtie du VIIIe au XVIe siècle, l'abbaye domine le rocher à 80 mètres au-dessus de la baie.
::: image query="Mont Saint-Michel abbaye" caption="L'abbaye au coucher du soleil"
:::

# La baie
Jusqu'à 14 mètres de marnage : la mer se retire à perte de vue, puis revient « à la vitesse d'un cheval au galop ».
Le panorama ![La baie](https://images.unsplash.com/photo-1520637836862-4d197d17c55a?w=1200) se découvre depuis les remparts.
"""


class Scripted(FakeClient):
    def generate(self, prompt, max_tokens, stop, *, on_token=None, think_limit=None, **kw):
        if "Écris seulement le ou les fichiers à changer" in prompt:
            self.outputs = [PATCH]
        elif "[Images] La personne demande des images dans cette page web" in prompt:
            self.outputs = ['{"images": [{"subject": "L\'abbaye", "english": "Mont Saint-Michel abbey", "alt": '
                            '"L\'abbaye du Mont-Saint-Michel au coucher du soleil"}, {"subject": "La baie à marée '
                            'basse", "english": "Mont Saint-Michel bay low tide", "alt": "La baie à marée basse"}]}']
        elif '"level"' in prompt[-400:] or "colibri" in prompt[-2000:]:
            self.outputs = ['{"level":"hirondelle"}']
        elif "[Canevas]" in prompt and ("document" in prompt.split("[Canevas]")[-1][:200].lower()):
            self.outputs = [DOC]
        elif "[Canevas]" in prompt or "[Canvas]" in prompt:
            self.outputs = [PAGE]
        else:
            self.outputs = [""]
        return super().generate(prompt, max_tokens, stop, on_token=on_token, think_limit=think_limit, **kw)


backend = HarnessBackend(Scripted([]), _Tok(), kind="completions", model="bird-test")
app = create_app(settings(), server_backend=backend)
uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]), log_level="warning")
