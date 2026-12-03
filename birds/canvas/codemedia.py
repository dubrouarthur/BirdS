"""Pictures of a code page (docs/CANVAS.md § images des pages) : never an address the model wrote.

A page written in the canvas runs in an isolated preview without network (``FRAME_CSP``: images ``data:`` / ``blob:``
only), and an address the model writes is unverifiable anyway (live 02/12/2026, « ajoute des images » to « Châteaux
de la Loire »: an Unsplash URL out of nowhere, maybe not even a château). So:

- **plan** (« ajoute des images », « mets des photos des châteaux ») — Bird chooses what each picture shows (ONE
  short structured call, validated by ``check``; the page's headings stand in when it cannot answer), the harness
  searches free-licence pictures for each subject (``images.search_web``: Openverse then Wikimedia Commons, licence
  read and checked, author and source kept), and the pictures found become files of the page
  (``images/chambord.jpg``: the bytes travel as ``canvas_media`` like a deck's, the document keeps their credit in
  ``doc.media[id]`` with ``file``). The patch the model then writes is told to use exactly these files;
- **guard** — after the patch, every picture address in the files (``<img src>``, ``srcset``, CSS ``url()``, a JS
  string) that does not come from the person's own words or a tool result of this conversation is taken out: the
  harness searches a free picture for what it was meant to show (its ``alt``, its card's name) and puts the local
  file in its place, or removes it, and says so. A local name that no file carries is treated the same way;
- **credits** — a page that shows such pictures carries a credit footer the harness writes and keeps up to date
  (author, licence, source link: ``with_credits``), every picture has its ``alt``, and the .zip holds the picture
  files and a CREDITS.md (canvas-code.js).

Rules here are only the hints and the safety net; the subjects are the model's.
"""

from __future__ import annotations

import html
import re
import time
import unicodedata

ASSET_DIR = "images"
MAX_PLANNED = 4  # pictures searched for one « ajoute des images » (the searches run 3 at a time, cached)
MAX_GUARDED = 6  # invented addresses replaced by a search in one turn; the others are removed
CODE_BYTES = 110_000  # one picture of a page: sharp at 960 px, light enough for the event stream and the .zip
CODE_SIDE = 1200
MAX_TOKENS = 240
BUDGET_S = 5.0
STOP = ["<|im_end|>", "<|endoftext|>"]
PREFIX = '{"images":'
_FILE = re.compile(r"images/[a-z0-9][a-z0-9-]{0,47}\.(?:jpg|png)")

# ---------------------------------------------------------------- what asks for pictures (a hint, never the decider)

_PICS = (r"(?:images?|photos?|photographies?|illustrations?|visuels?|pictures?|pics?|vignettes?|thumbnails?|"
         r"galerie\s+(?:de\s+)?photos?|photo\s+gallery)")
# an adding word before the pictures (« ajoute des images », « avec une image de fond »), or the pictures alone as the
# whole ask (« des photos des châteaux ? »); a bare determiner is not one (« change la taille des images »: review
# 03/12/2026)
_WANT = re.compile(
    r"(?i)\b(?:ajout\w*|met[st]?|mettre|ins[eè]r\w*|illustr\w*|int[eè]gr\w*|rajout\w*|place\w*|add\w*|put|insert|"
    r"include|with|avec|plus\s+d['e]|more)\b[^.?!:;\n]{0,40}?\b" + _PICS + r"\b|"
    r"^\W*(?:(?:et\s+|and\s+|puis\s+)?(?:des|une?|quelques|some|a)\s+)?" + _PICS + r"\b[^.?!:;\n]{0,60}[.?!]?\s*$|"
    r"\b(?:illustre|illustrate)\b"
)
_NO = re.compile(r"(?i)\b(?:sans|retire\w*|enl[eè]ve\w*|supprim\w*|remove|without|delete|no)\s+(?:les\s+|des\s+|the\s+)?"
                 r"(?:images?|photos?|illustrations?|pictures?)\b|"
                 # the image a brand or a company gives, never a picture
                 r"\bimages?\s+(?:de\s+marque|d['e]\s*(?:l['a]\s*|la\s+|le\s+|notre\s+|votre\s+|son\s+|leur\s+)?"
                 r"(?:entreprise|soci[ée]t[ée]|marque|bo[iî]te|agence))\b|"
                 r"\bbrand\s+image\b|\bimage\s+of\s+(?:the\s+|our\s+|your\s+)?(?:brand|company|firm)\b|"
                 r"\bune\s+image\s+vaut\b|\ba\s+picture\s+is\s+worth\b|"
                 # what is done to the pictures already there (their size, their place), not new ones
                 r"\b(?:taille|dimensions?|alignement|r[ée]solution|poids|size|alignment|resolution|weight)\s+"
                 r"(?:des|de\s+l['a]\s*|of\s+the)\s*(?:images?|photos?|pictures?)\b")


def wants(words: str) -> bool:
    """The request speaks of adding pictures to the page (the model's plan then decides which, or none)."""
    w = str(words or "")
    return bool(_WANT.search(w)) and not _NO.search(w)


# ---------------------------------------------------------------- reading the page


def _text(s: str) -> str:
    s = re.sub(r"<[^>]+>", " ", s or "")
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


_HEAD = re.compile(r"<(h[1-4])\b[^>]*>([\s\S]{1,300}?)</\1\s*>", re.I)
_GENERIC = re.compile(r"(?i)^(?:accueil|home|contact|nous contacter|contact us|à propos|a propos|about(?: us)?|menu|"
                      r"navigation|faq|questions?|mentions l[ée]gales|legal|footer|sources?|cr[ée]dits?|"
                      r"newsletter|inscription|sign ?up|merci|thanks?|introduction|conclusion|tarifs?|pricing|"
                      r"services?|t[ée]moignages?|testimonials?|horaires?|informations? pratiques?)\W*$")


def outline(files: list[dict]) -> dict:
    """The page in a few lines: its title, its headings (h1-h4), and the names its scripts list (« name: 'Chambord'
    »): what the model chooses pictures from, and the subjects that stand in when it cannot answer."""
    page = "\n".join(f["text"] for f in files if f.get("lang") == "html")
    js = "\n".join(f["text"] for f in files if f.get("lang") == "js")
    m = re.search(r"<title[^>]*>([\s\S]{1,200}?)</title>", page, re.I)
    title = _text(m.group(1)) if m else ""
    heads = []
    for _, inner in _HEAD.findall(page):
        t = _text(inner)[:80]
        if t and t not in heads:
            heads.append(t)
    for t in re.findall(r"""\b(?:name|nom|title|titre)\s*:\s*["'`]([^"'`\n]{3,60})["'`]""", js):
        t = t.strip()
        if t and t not in heads:
            heads.append(t)
    return {"title": title, "heads": heads[:16]}


def by_rule(files: list[dict], limit: int = MAX_PLANNED) -> list[dict]:
    """The subjects when the model cannot answer: the page's named things (h2-h4, the names its script lists), the
    headings that name a part of a page (« Contact », « À propos ») left out."""
    o = outline(files)
    heads = [h for h in o["heads"] if not _GENERIC.match(h) and h != o["title"]]
    subjects = heads[1:] if len(heads) > limit else heads
    out = [{"subject": h, "english": "", "alt": h} for h in subjects[:limit]]
    if not out and o["title"]:
        out = [{"subject": o["title"], "english": "", "alt": o["title"]}]
    return out


# ---------------------------------------------------------------- Bird's plan (one structured call)


def schema(limit: int = MAX_PLANNED) -> dict:
    item = {"type": "object",
            "properties": {"subject": {"type": "string", "maxLength": 80},
                           "english": {"type": "string", "maxLength": 80},
                           "alt": {"type": "string", "maxLength": 140}},
            "required": ["subject", "english", "alt"], "additionalProperties": False}  # fmt: skip
    return {"type": "object", "properties": {"images": {"type": "array", "maxItems": limit, "items": item}},
            "required": ["images"], "additionalProperties": False}  # fmt: skip


def messages(words: str, files: list[dict], lang: str, limit: int = MAX_PLANNED) -> list[dict]:
    o = outline(files)
    lines = "\n".join(f"- {h}" for h in o["heads"]) or "-"
    if lang == "en":
        ask = ("[Pictures] The person asks for pictures in this web page. Choose what each photo shows, in JSON "
               'only:\n{"images": [{"subject": "<the real thing the photo shows, as named on the page>", "english": '
               '"<the same in 2 to 4 English words>", "alt": "<its alternative text, one short sentence>"}]}\n'
               f"Rules: at most {limit}, one per part of the page that shows a real thing (a place, a monument, a "
               "person by name, an animal, an object, a dish); never a photo for a form, figures, a chart or a "
               'contact block; none needed: {"images": []}. Never an address.')
    else:
        ask = ("[Images] La personne demande des images dans cette page web. Choisis ce que montre chaque photo, en "
               'JSON seulement :\n{"images": [{"subject": "<la chose réelle que montre la photo, nommée comme sur '
               'la page>", "english": "<la même en 2 à 4 mots anglais>", "alt": "<son texte alternatif, une phrase '
               'courte>"}]}\n'
               f"Règles : {limit} au plus, une par partie de la page qui montre une chose réelle (un lieu, un "
               "monument, une personne nommée, un animal, un objet, un plat) ; jamais de photo pour un formulaire, des "
               'chiffres, un graphique ou un bloc contact ; aucune utile : {"images": []}. Jamais d\'adresse.')
    head = ("Page: " if lang == "en" else "Page : ") + (o["title"] or "-")
    req = ("Request: " if lang == "en" else "Demande : ") + " ".join(str(words or "").split())[:300]
    return [{"role": "user", "content": f"{ask}\n\n{req}\n{head}\n{lines}"}]


def _plain(s: object, n: int) -> str:
    s = re.sub(r"(?i)\b(?:https?:)?//\S+", " ", str(s or ""))
    return re.sub(r"\s+", " ", re.sub(r"[<>*_`#\[\]{}\"]", " ", s)).strip(" .,;:-")[:n]


def check(obj, limit: int = MAX_PLANNED) -> list[dict] | None:
    """The model's plan, validated: searchable subjects (never a chart, never an address), short plain alt texts,
    each subject once. ``[]`` is a valid plan (no picture helps); None: not a plan at all."""
    from . import images

    if not isinstance(obj, dict) or not isinstance(obj.get("images"), list):
        return None
    out, seen = [], set()
    for it in obj["images"]:
        if not isinstance(it, dict) or len(out) >= limit:
            continue
        subject = images.clean_query(_plain(it.get("subject"), 80))
        english = images.clean_query(_plain(it.get("english"), 80))
        if not images.variants(subject or english) or (subject or english).lower() in seen:
            continue
        seen.add((subject or english).lower())
        out.append({"subject": subject or english, "english": english, "alt": _plain(it.get("alt"), 140) or subject})
    return out


def ask(llm, tok, words: str, files: list[dict], lang: str, *, structured: str = "", budget: float = BUDGET_S,
        cache_salt: str | None = None) -> tuple[list[dict] | None, dict]:  # fmt: skip
    """One short call: Bird's picture plan for the page, or None (and why) when there is none to use."""
    if llm is None:
        return None, {"fallback": "no_model"}
    from birds.harness.router import parse_raw, structured_extra
    from birds.render import prompt as render_prompt

    prompt = render_prompt(tok, messages(words, files, lang), [], False)
    if not structured:
        prompt += PREFIX
    extra = {"temperature": 0, **structured_extra(structured, schema())}
    if cache_salt:
        extra["cache_salt"] = cache_salt
    t0 = time.monotonic()
    try:
        out = llm.generate(prompt, MAX_TOKENS, STOP, deadline=t0 + budget, extra=extra)
    except Exception as e:  # noqa: BLE001 - an endpoint error: the headings stand in
        return None, {"fallback": getattr(e, "kind", type(e).__name__), "seconds": round(time.monotonic() - t0, 3)}
    meta = {"seconds": round(time.monotonic() - t0, 3)}
    try:
        obj = parse_raw(out.get("text") or "", "" if structured else PREFIX)
    except ValueError:
        return None, {**meta, "fallback": "invalid_json"}
    got = check(obj)
    return (got, meta) if got is not None else (None, {**meta, "fallback": "not_a_plan"})


# ---------------------------------------------------------------- the pictures as files of the page


def slug(text: str, taken: set[str] | None = None, fmt: str = "jpeg") -> str:
    """``images/chateau-de-chambord.jpg``: a file name from the subject, never one the model chose, unique."""
    s = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:40].strip("-") or "image"
    ext = "png" if fmt == "png" else "jpg"
    taken = taken or set()
    name, n = f"{ASSET_DIR}/{s}.{ext}", 2
    while name in taken:
        name, n = f"{ASSET_DIR}/{s}-{n}.{ext}", n + 1
    return name


def assets(doc: dict | None) -> dict[str, dict]:
    """The pictures the page carries: {file name: its media record (id, credit, licence, source, alt…)}."""
    out = {}
    for mid, m in ((doc or {}).get("media") or {}).items():
        if isinstance(m, dict) and _FILE.fullmatch(str(m.get("file") or "")):
            out[m["file"]] = {**m, "id": mid}
    return out


def lighter(m):
    """A page's copy of a found picture (``om.Media``): at most CODE_SIDE px and CODE_BYTES, same credit."""
    from birds.harness import office_media as om

    try:
        im = om._open(m.data)
        data, fmt, w, h = om.encode(im, CODE_BYTES, CODE_SIDE)
    except Exception:  # noqa: BLE001 - the picture as found
        return m
    m.data, m.fmt, m.w, m.h = data, fmt, w, h
    return m


def register(doc: dict, m, subject: str, alt: str) -> tuple[str, dict]:
    """A found picture (``om.Media``) becomes a file of the page: (its file name, its browser entry)."""
    from . import images

    m = lighter(m)
    taken = set(assets(doc))
    name = slug(subject, taken, m.fmt)
    entry = images.to_entry(m, subject)
    entry["alt"] = (alt or m.alt or subject)[:160]
    entry["file"] = name
    doc.setdefault("media", {})[m.id] = {k: entry[k] for k in ("kind", "alt", "credit", "licence", "source", "w",
                                                               "h", "query", "title", "file")}  # fmt: skip
    return name, entry


def prompt_line(found: list[tuple[str, dict]], lang: str) -> str:
    """What the patch model is told: the picture files Bird found, to use as they are (never another address)."""
    if not found:
        return ""
    rows = "\n".join(f"- {name} : {e.get('alt') or e.get('query')}" for name, e in found)
    if lang == "en":
        return (f"[Pictures found by Bird] Free-licence pictures, already files of the page:\n{rows}\n"
                "Use exactly these names in <img src=\"…\" alt=\"…\"> (or CSS url(…)) where each subject is shown, "
                "with its alt text. Never write another picture address (http…): the preview has no network and an "
                "address you did not get from a tool is invented. Bird adds the credits (author, licence, source) "
                "at the bottom of the page.")
    return (f"[Images trouvées par Bird] Images sous licence libre, déjà fichiers de la page :\n{rows}\n"
            "Utilise exactement ces noms dans <img src=\"…\" alt=\"…\"> (ou url(…) en CSS) là où chaque sujet est "
            "montré, avec son texte alternatif. N'écris jamais d'autre adresse d'image (http…) : l'aperçu n'a pas de "
            "réseau et une adresse qui ne vient pas d'un outil est inventée. Bird ajoute les crédits (auteur, "
            "licence, source) en bas de page.")


NONE_FOUND = {
    "fr": "[Images] Bird n'a trouvé aucune image sous licence libre pour cette page. N'ajoute aucune image ni "
          "adresse d'image (http…) : garde la page telle quelle, ou illustre avec .art (emoji ou SVG dessiné).",
    "en": "[Pictures] Bird found no free-licence picture for this page. Add no picture and no picture address "
          "(http…): keep the page as it is, or illustrate with .art (an emoji or a drawn SVG).",
}

# ---------------------------------------------------------------- the guard: no picture address the model made up

_IMG_HOSTS = (r"(?:[\w-]+\.)*(?:unsplash\.com|picsum\.photos|pexels\.com|pixabay\.com|placehold\.co|placeholder\.com|"
              r"placekitten\.com|loremflickr\.com|dummyimage\.com|wikimedia\.org|wikipedia\.org|staticflickr\.com|"
              r"flickr\.com|cloudinary\.com|imgur\.com|giphy\.com|shutterstock\.com|istockphoto\.com|gettyimages\.\w+|"
              r"freepik\.com|googleusercontent\.com|ggpht\.com|twimg\.com|fbcdn\.net|cdninstagram\.com)")  # fmt: skip
_IMG_EXT = r"\.(?:jpe?g|png|gif|webp|avif|svg|bmp|tiff?)(?:[?#][^\s\"'`)]*)?"
_REMOTE = re.compile(r"(?i)^\s*(?:https?:)?//")
_IMG_LIKE = re.compile(rf"(?i)^\s*(?:https?:)?//(?:{_IMG_HOSTS}(?:[/:?#]|$)|[^\s\"'`)]+{_IMG_EXT}$)")
_LOCAL_IMG = re.compile(rf"(?i)^(?!data:|blob:|#|[a-z][\w+.-]*:|//)[^\s\"'`)]+{_IMG_EXT}$")
_TAG = re.compile(r"<(img|source)\b[^>]*>", re.I)
# the other places a page shows a picture (review 03/12/2026: they went through): an SVG <image href>, a video's
# poster, an <input type=image>, and an image address in any other tag (<link rel=icon>, <meta og:image>, <object>,
# <embed>, <iframe>); a link (<a href>) is never a picture
_OTHER_TAG = re.compile(r"<(?!(?:img|source|a|script|style)\b)([a-z][\w:-]*)\b[^>]*>", re.I)
_OTHER_ATTR = re.compile(r"""(\s(?:xlink:href|href|src|poster|data|content))\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>"']+))""",
                         re.I)  # fmt: skip
_ALWAYS = {("image", "href"), ("image", "xlink:href"), ("video", "poster"), ("input", "src"), ("feimage", "href"),
           ("feimage", "xlink:href")}  # fmt: skip
_IMAGE_SET = re.compile(r"""(?:-webkit-)?image-set\(([^;{}]*?)\)\s*(?=[;}"'\n]|!)""", re.I)
_QUOTED = re.compile(r"""(["'])((?:https?:)?//[^"'\s]{4,600})\1""")
_FONT_FACE = re.compile(r"@font-face\s*\{[^}]*\}", re.I)
# a script string that is a picture by where it goes (« img.src = "https://cdn…/castle?w=600" », « photo: "…" »)
_JS_PIC_CTX = re.compile(r"""(?:\.(?:src|poster|srcset)|backgroundImage|setAttribute\(\s*["'](?:src|srcset|poster|href)["']\s*,|"""
                         r"""\b(?:img|image|images|photo|photos|picture|thumb\w*|src|poster|cover|avatar|background|"""
                         r"""illustration|visuel)\s*:|\bnew\s+Image\b[^;]{0,40}?\.src)\s*=?\s*$""", re.I)  # fmt: skip
_ATTR = r"""\b{name}\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>"']+))"""
_CSS_URL = re.compile(r"""url\(\s*(["']?)([^"')\s]+)\1\s*\)""", re.I)
_JS_STR = re.compile(r"""(["'`])((?:https?:)?//[^"'`\s]{4,600})\1""")
_URL_IN_TEXT = re.compile(r"(?i)\bhttps?://[^\s<>\"'`)\]]+")


def _attr(tag: str, name: str) -> str | None:
    m = re.search(_ATTR.format(name=name), tag, re.I)
    return None if not m else html.unescape(next(g for g in m.groups() if g is not None))


def _norm(url: str) -> str:
    u = str(url or "").strip()
    u = "https:" + u if u.startswith("//") else u
    return re.sub(r"^http://", "https://", u).rstrip("/").lower()


def allowed_urls(*texts: object) -> set[str]:
    """The addresses a page may show as pictures: those the person wrote, and those a tool returned this
    conversation (sources read, pictures found). Normalized (``_norm``)."""
    out = set()
    for t in texts:
        if isinstance(t, (list, tuple, set)):
            out |= allowed_urls(*t)
        elif isinstance(t, dict):
            out |= allowed_urls(*[v for v in t.values() if isinstance(v, (str, list, dict))])
        elif t:
            out |= {_norm(u.rstrip(".,;:!?»")) for u in _URL_IN_TEXT.findall(str(t))}
    return out


def _context_name(text: str, at: int) -> str:
    """The name next to a picture address in a script (« { nom: 'Chambord', img: 'https://…' } »)."""
    back = text[max(0, at - 260) : at]
    found = re.findall(r"""\b(?:name|nom|title|titre|alt|label|libelle|libellé)\s*:\s*["'`]([^"'`\n]{2,80})["'`]""",
                       back)  # fmt: skip
    return found[-1].strip() if found else ""


def _url_words(url: str) -> str:
    """The words of an address's file name when they name something (« chateau-de-chenonceau.jpg »); never a
    photo id (« photo-1548625361-987767906794 »)."""
    from .dsl import _words_of_url

    words = [w for w in re.findall(r"[A-Za-zÀ-ÿ]{3,}", _words_of_url(url)) if w.lower() not in
             {"photo", "image", "img", "pic", "picture", "auto", "format", "crop", "fit", "large", "small", "thumb",
              "jpg", "jpeg", "png", "webp", "file", "fichier", "upload", "wiki", "commons", "px"}]  # fmt: skip
    return " ".join(words[:5]) if len(words) >= 1 and sum(len(w) for w in words) >= 5 else ""


def scan(files: list[dict], allowed: set[str], have: set[str] | None = None) -> list[dict]:
    """Every picture address of the files that is invented: remote and not in ``allowed``, or local and carried by no
    file of the page (``have``: the page's file names and picture files). [{'url', 'query', 'file', 'how'}]: what it
    was meant to show (alt text, the name beside it in a script, the words of its file name) is the search."""
    have = {h.lower() for h in (have or set())}
    out: list[dict] = []

    def invented(u: str) -> bool:
        if not u or u.startswith(("data:", "blob:", "#")):
            return False
        if _REMOTE.match(u):
            return _norm(u) not in allowed
        return bool(_LOCAL_IMG.match(u)) and u.strip().lstrip("./").lower() not in have and \
            u.strip().rsplit("/", 1)[-1].lower() not in {h.rsplit("/", 1)[-1] for h in have}  # fmt: skip

    for f in files:
        text, lang = f.get("text") or "", f.get("lang")
        if lang == "html":
            for m in _TAG.finditer(text):
                tag = m.group(0)
                src = _attr(tag, "src") or ""
                alt = _attr(tag, "alt") or _attr(tag, "title") or ""
                if invented(src):
                    out.append({"url": src, "query": alt or _url_words(src), "file": f["name"], "how": m.group(1).lower()})
                for part in (_attr(tag, "srcset") or "").split(","):
                    u = part.strip().split(" ")[0]
                    if invented(u):
                        out.append({"url": u, "query": alt or _url_words(u), "file": f["name"], "how": "srcset"})
            for m in _OTHER_TAG.finditer(text):
                name, tag = m.group(1).lower(), m.group(0)
                if name == "input" and (_attr(tag, "type") or "").lower() != "image":
                    continue
                for a in _OTHER_ATTR.finditer(tag):
                    attr = a.group(1).strip().lower()
                    u = html.unescape(next(g for g in a.groups()[1:] if g is not None))
                    if not invented(u) or ((name, attr) not in _ALWAYS and not _IMG_LIKE.match(u)):
                        continue
                    out.append({"url": u, "query": _attr(tag, "alt") or _attr(tag, "aria-label") or _url_words(u),
                                "file": f["name"], "how": name})  # fmt: skip
        if lang in ("html", "css", "js"):
            fonts = [(m.start(), m.end()) for m in _FONT_FACE.finditer(text)]
            for m in _CSS_URL.finditer(text):
                u = m.group(2)
                if not invented(u) or any(a <= m.start() < b for a, b in fonts):
                    continue
                if lang == "js" and not _REMOTE.match(u):
                    continue
                if re.search(r"@import\s*$", text[max(0, m.start() - 12) : m.start()], re.I):
                    continue  # a style sheet, not a picture
                if not re.search(r"(?i)\.(?:woff2?|ttf|otf|eot|css)(?:[?#]|$)", u):
                    out.append({"url": u, "query": _url_words(u), "file": f["name"], "how": "css"})
            for m in _IMAGE_SET.finditer(text):
                for q in _QUOTED.finditer(m.group(1)):
                    if invented(q.group(2)):
                        out.append({"url": q.group(2), "query": _url_words(q.group(2)), "file": f["name"], "how": "css"})
        scripts = [text] if lang == "js" else re.findall(r"<script\b[^>]*>([\s\S]*?)</script\s*>", text, re.I) \
            if lang == "html" else []  # fmt: skip
        for js in scripts:
            for m in _JS_STR.finditer(js):
                u = m.group(2)
                if invented(u) and (_IMG_LIKE.match(u) or _JS_PIC_CTX.search(js[max(0, m.start() - 80) : m.start()])):
                    out.append({"url": u, "query": _context_name(js, m.start()) or _url_words(u), "file": f["name"],
                                "how": "js"})  # fmt: skip
    seen, uniq = set(), []
    for x in out:  # one address once (its first use says what it shows)
        if x["url"] not in seen:
            seen.add(x["url"])
            uniq.append(x)
    return uniq


def apply(files: list[dict], found: list[dict], put: dict[str, str]) -> list[dict]:
    """The files with each invented address of ``found`` replaced by its local picture (``put[url]``) or taken out:
    an ``<img>`` without picture is removed (its ``<figure>`` caption stays readable text), a ``srcset`` dropped, a
    CSS ``url()`` becomes ``none``, a script string becomes ''."""
    bad = {x["url"] for x in found}
    out = []
    for f in files:
        text, lang = f.get("text") or "", f.get("lang")
        if lang == "html":

            def tag_fix(m: re.Match) -> str:
                tag = m.group(0)
                src = _attr(tag, "src") or ""
                srcset = _attr(tag, "srcset")
                if srcset is not None and any(p.strip().split(" ")[0] in bad for p in srcset.split(",")):
                    tag = re.sub(r"\s*\b(?:srcset|sizes)\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s>]+)", "", tag, flags=re.I)
                if src in bad:
                    local = put.get(src)
                    if not local:
                        return "" if m.group(1).lower() == "img" or srcset is None else tag
                    tag = re.sub(_ATTR.format(name="src"), lambda _m: f'src="{local}"', tag, count=1, flags=re.I)
                return tag

            text = _TAG.sub(tag_fix, text)

            def other_fix(m: re.Match) -> str:
                tag = m.group(0)

                def attr_fix(a: re.Match) -> str:
                    u = html.unescape(next(g for g in a.groups()[1:] if g is not None))
                    if u not in bad:
                        return a.group(0)
                    return f'{a.group(1)}="{put[u]}"' if put.get(u) else ""

                return _OTHER_ATTR.sub(attr_fix, tag)

            text = _OTHER_TAG.sub(other_fix, text)
        if lang in ("html", "css", "js"):
            text = _IMAGE_SET.sub(lambda m: (m.group(0) if not any(q.group(2) in bad for q in _QUOTED.finditer(m.group(1)))
                                             else next((f'url("{put[q.group(2)]}")' for q in _QUOTED.finditer(m.group(1))
                                                        if put.get(q.group(2))), "none")), text)  # fmt: skip
            text = _CSS_URL.sub(lambda m: (f'url("{put[m.group(2)]}")' if put.get(m.group(2)) else "none")
                                if m.group(2) in bad else m.group(0), text)  # fmt: skip
        if lang in ("html", "js"):
            text = _JS_STR.sub(lambda m: (f"{m.group(1)}{put.get(m.group(2), '')}{m.group(1)}" if m.group(2) in bad
                                          else m.group(0)), text)  # fmt: skip
        out.append({**f, "text": text})
    return out


def report(found: list[dict], put: dict[str, str], lang: str) -> str:
    """One sentence for the chat when the guard changed something (the harness says it, not the model)."""
    if not found:
        return ""
    kept = sum(1 for x in found if put.get(x["url"]))
    gone = len(found) - kept
    fr = lang != "en"
    parts = []
    if kept:
        parts.append(f"{kept} remplacée{'s' if kept > 1 else ''} par une image sous licence libre trouvée par Bird "
                     "(crédit en bas de page)" if fr else
                     f"{kept} replaced by a free-licence picture Bird found (credit at the bottom of the page)")
    if gone:
        parts.append(f"{gone} retirée{'s' if gone > 1 else ''} (rien de vérifiable à la place)" if fr else
                     f"{gone} removed (nothing verifiable to put instead)")
    n = len(found)
    head = (f"{n} adresse{'s' if n > 1 else ''} d'image écrite{'s' if n > 1 else ''} sans source vérifiable : "
            if fr else f"{n} picture address{'es' if n > 1 else ''} written without a verifiable source: ")
    return head + " ; ".join(parts) + "."


# ---------------------------------------------------------------- credits, alt texts


def used(files: list[dict], doc: dict) -> list[dict]:
    """The page's pictures its files really show, in their order of first use."""
    have = assets(doc)
    text = "\n".join(f.get("text") or "" for f in files)
    hits = sorted((text.find(name), name) for name in have if name in text)
    return [have[n] for _, n in hits]


_CREDITS = re.compile(r"\n?[ \t]*<footer\b[^>]*\bdata-bird=[\"']credits[\"'][^>]*>[\s\S]*?</footer>[ \t]*", re.I)


def credits_html(pics: list[dict], lang: str) -> str:
    if not pics:
        return ""
    fr = lang != "en"
    items = []
    for m in pics:
        what = html.escape(str(m.get("alt") or m.get("query") or "")[:80])
        credit = html.escape(str(m.get("credit") or "")[:200])
        lic = str(m.get("licence") or "")
        credit += ("" if not lic or lic in str(m.get("credit") or "") else ", " + html.escape(lic[:60]))
        src = str(m.get("source") or "")
        link = (f' — <a href="{html.escape(src, quote=True)}" rel="noopener">{"source" if fr else "source"}</a>'
                if src.startswith("https://") else "")
        items.append(f"<li>{what} : {credit}{link}</li>" if fr else f"<li>{what}: {credit}{link}</li>")
    head = "Crédits des images" if fr else "Picture credits"
    style = ("max-width:72rem;margin:2rem auto 0;padding:1rem 1.25rem 1.5rem;font-size:.8125rem;line-height:1.5;"
             "color:var(--muted,inherit);border-top:1px solid var(--line,rgba(127,127,127,.3))")
    return (f'<footer class="bird-credits" data-bird="credits" style="{style}">'
            f'<p style="margin:0 0 .25rem;font-weight:600">{head}</p>'
            f'<ul style="margin:0;padding-left:1.1rem">{"".join(items)}</ul></footer>')


def _alt_fix(text: str, have: dict[str, dict]) -> str:
    """An ``<img>`` of a page's picture always has its alt text."""

    def fix(m: re.Match) -> str:
        tag = m.group(0)
        src = (_attr(tag, "src") or "").lstrip("./")
        rec = have.get(src)
        if rec is None or (_attr(tag, "alt") or "").strip():
            return tag
        tag = re.sub(r"\s*\balt\s*=\s*(?:\"\"|'')", "", tag)
        alt = html.escape(str(rec.get("alt") or rec.get("query") or "")[:160], quote=True)
        return re.sub(r"<img\b", f'<img alt="{alt}"', tag, count=1, flags=re.I)

    return re.sub(r"<img\b[^>]*>", fix, text, flags=re.I)


def with_credits(files: list[dict], doc: dict, lang: str) -> list[dict]:
    """The files with the credit footer of the pictures they show (written by Bird, kept up to date, removed when no
    picture is left) in the page, and an alt text on each picture."""
    from . import code as codefiles

    if not files:
        return files
    have = assets(doc)
    pics = used(files, doc)
    i = codefiles.entry_index(files)
    out = [dict(f) for f in files]
    for f in out:
        if f.get("lang") == "html" and have:
            f["text"] = _alt_fix(f["text"], have)
    e = out[i]
    if e.get("lang") != "html":
        return out
    text = _CREDITS.sub("", e["text"])
    block = credits_html(pics, lang)
    if block:
        text = (re.sub(r"(?i)</body\s*>", lambda m: block + "\n" + m.group(0), text, count=1)
                if re.search(r"(?i)</body\s*>", text) else text.rstrip() + "\n" + block + "\n")  # fmt: skip
    e["text"] = text
    return out


def credits_md(doc: dict, lang: str = "fr") -> str:
    """CREDITS.md of the .zip (also built in the browser: canvas-code.js ``creditsFile``)."""
    pics = list(assets(doc).values())
    if not pics:
        return ""
    fr = lang != "en"
    lines = ["# Crédits des images" if fr else "# Picture credits", ""]
    for m in pics:
        lines.append(f"- `{m['file']}` — {m.get('alt') or ''} — {m.get('credit') or ''}"
                     + (f" ({m['licence']})" if m.get("licence") and m["licence"] not in (m.get("credit") or "") else "")
                     + (f" — {m['source']}" if m.get("source") else ""))  # fmt: skip
    return "\n".join(lines) + "\n"


__all__ = ["ASSET_DIR", "NONE_FOUND", "allowed_urls", "apply", "ask", "assets", "by_rule", "check", "credits_html",
           "credits_md", "messages", "outline", "prompt_line", "register", "report", "scan", "schema", "slug",
           "used", "wants", "with_credits"]  # fmt: skip
