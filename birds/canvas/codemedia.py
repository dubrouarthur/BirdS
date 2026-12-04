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


# the pictures missed (live 04/12/2026, « toujours pas d'images » after a page made without any): an ask too
_MISSING = re.compile(
    r"(?i)\b(?:toujours|encore|il\s+n['’]y\s+a|y\s+a|o[uù]\s+sont|still|where\s+are)\b[^.?!:;\n]{0,20}?"
    r"\b(?:pas\s+d['’]?\s*|aucune?\s+|the\s+|les\s+|no\s+|any\s+)?" + _PICS + r"\b|"
    r"\b(?:toujours|still)\s+pas\s+d['’]?\s*" + _PICS + r"|"
    r"^\W*(?:pas|aucune?|no)\s+(?:d['’]\s*)?" + _PICS + r"\W*$|"
    r"\b(?:je\s+ne\s+vois|on\s+ne\s+voit|i\s+(?:can['’]?t|cannot|don['’]t)\s+see)\b[^.?!:;\n]{0,24}?\b" + _PICS)
# one picture to change (« change l'image du haut », « une autre photo pour la plage », « remplace la photo »)
_REPLACE = re.compile(
    r"(?i)\b(?:change\w*|remplac\w*|modifi\w*|replace|swap)\b\s+(?:l['’]\s*|la\s+|les\s+|the\s+|cette\s+|this\s+)?"
    r"(?:premi[eè]re\s+|first\s+|top\s+)?(?:images?|photos?|illustrations?|visuels?|pictures?)\b|"
    r"\b(?:une?\s+autre|d['’]autres|another|other|new|nouvelles?)\s+(?:images?|photos?|pictures?|visuels?)\b")
# no pictures any more (« sans images », « retire les photos »): the harness takes them out, credits included
_REMOVE = re.compile(r"(?i)\b(?:sans|retire\w*|enl[eè]ve\w*|supprim\w*|remove|without|delete|no\s+more|drop)\s+"
                     r"(?:les\s+|des\s+|toutes\s+les\s+|the\s+|all\s+(?:the\s+)?|l['’]\s*|la\s+|cette\s+)?"
                     r"(?:(?:premi[eè]re|first)\s+)?(?:images?|photos?|illustrations?|pictures?|visuels?)\b")


def _size_or_brand(w: str) -> bool:
    """What is done to the pictures already there (their size), or an image that is not a picture (a brand's)."""
    m = _NO.search(w)
    return bool(m) and not re.match(r"(?i)(?:sans|retire|enl[eè]ve|supprim|remove|without|delete|no)\b", m.group(0))


def wants(words: str) -> bool:
    """The request speaks of adding pictures to the page (the model's plan then decides which, or none): « ajoute des
    images », « avec des photos », and the pictures missed (« toujours pas d'images », « où sont les images ? »)."""
    w = str(words or "")
    if _REMOVE.search(w) or _size_or_brand(w):
        return False
    return bool(_MISSING.search(w)) or (bool(_WANT.search(w)) and not _NO.search(w))


def edit_hint(words: str) -> str:
    """The rules' reading of a picture edit on an open page: ``add`` | ``replace`` | ``remove`` | ''. A hint: it
    decides only whether Bird is asked (``ask_edit``), and stands in when Bird cannot answer."""
    w = str(words or "")
    if _size_or_brand(w):
        return ""
    if _REMOVE.search(w):
        return "remove"
    if _REPLACE.search(w):
        return "replace"
    return "add" if wants(w) else ""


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


def messages(words: str, files: list[dict], lang: str, limit: int = MAX_PLANNED, subject: str = "") -> list[dict]:
    if not files:  # a page about to be written: what it is about stands in for its headings
        return create_messages(words, subject, lang, limit)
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


def create_messages(words: str, subject: str, lang: str, limit: int = MAX_PLANNED) -> list[dict]:
    """The picture plan of a page Bird is about to write (« Crée un mini-site sur Biarritz avec des images »): the
    first picture is the page's top one (the subject as a whole), the others its real parts."""
    if lang == "en":
        ask = ("[Pictures] Bird is about to write this web page and the person wants pictures in it. Choose what each "
               'photo shows, in JSON only:\n{"images": [{"subject": "<the real thing the photo shows, precise and '
               'searchable>", "english": "<the same in 2 to 4 English words>", "alt": "<its alternative text, one '
               'short sentence>"}]}\n'
               f"Rules: at most {limit}; the first one is the top picture of the page (the subject as a whole: a view "
               "of the town, the monument, the animal); the next ones are real parts of the subject (a beach, a "
               "monument, a district, a dish), each named with the subject (\"Grande Plage Biarritz\"); never a "
               'private person, a logo, a chart or figures; none helps: {"images": []}. Never an address.')
    else:
        ask = ("[Images] Bird va écrire cette page web et la personne y veut des images. Choisis ce que montre chaque "
               'photo, en JSON seulement :\n{"images": [{"subject": "<la chose réelle que montre la photo, précise et '
               'cherchable>", "english": "<la même en 2 à 4 mots anglais>", "alt": "<son texte alternatif, une phrase '
               'courte>"}]}\n'
               f"Règles : {limit} au plus ; la première est l'image du haut de la page (le sujet dans son ensemble : "
               "une vue de la ville, le monument, l'animal) ; les suivantes, des parties réelles du sujet (une plage, "
               "un monument, un quartier, un plat), chacune nommée avec le sujet (« Grande Plage Biarritz ») ; jamais "
               "une personne privée, un logo, un graphique ou des chiffres ; aucune utile : "
               '{"images": []}. Jamais d\'adresse.')
    about = ("Subject: " if lang == "en" else "Sujet : ") + (subject or "-")
    req = ("Request: " if lang == "en" else "Demande : ") + " ".join(str(words or "").split())[:300]
    return [{"role": "user", "content": f"{ask}\n\n{req}\n{about}"}]


def by_subject(subject: str, lang: str = "fr", words: str = "") -> list[dict]:
    """The plan of a new page when Bird cannot answer: one top picture of its subject (never a guessed part); no
    named subject: the request's object (« mes chaussures de trail »), alt text its own words."""
    from . import images

    s = images.clean_query(_plain(subject, 80))
    if s and images.variants(s):
        return [{"subject": s, "english": "", "alt": (f"Vue de {s}" if lang != "en" else f"View of {s}")[:140]}]
    s = request_subject(words) if words else ""
    return [{"subject": s, "english": "", "alt": (s[:1].upper() + s[1:])[:140]}] if s else []


_OBJECT = re.compile(
    r"(?i)\b(?:sur|pour|about|for|on|of)\s+(?:(?:mes|mon|ma|notre|nos|votre|vos|le|la|les|l['’]|un|une|des|my|our|"
    r"your|the|a|an)\s*)?(?P<what>[^,.;:!?\n]{3,60}?)\s*(?:,|\.|;|:|!|\?|$|\b(?:avec|with|sans|without|en\s+"
    r"(?:fran[cç]ais|anglais)|qui|that)\b)")


def request_subject(words: str) -> str:
    """What a page without a named subject shows (« une landing page pour mes chaussures de trail, avec des photos »
    → « chaussures de trail »): the rules' stand-in when Bird cannot answer (live, ``create_messages`` decides)."""
    from . import images

    m = _OBJECT.search(_plain(words, 300))
    what = images.clean_query(m.group("what")) if m else ""
    return what if what and images.variants(what) and len(what.split()) <= 6 else ""


def with_subject(query: str, subject: str) -> str:
    """A part of the subject searched with the subject's name (« Grande Plage » on a page about Biarritz → « Grande
    Plage Biarritz »): the libraries hold many beaches. Never twice the same words."""
    from .codekit import fold

    q, s = str(query or "").strip(), str(subject or "").strip()
    if not s or not q or fold(s) in fold(q) or len(q.split()) + len(s.split()) > 8:
        return q
    stems = {w[:5] for w in re.findall(r"[a-z]{4,}", fold(q))}
    if any(w[:5] in stems for w in re.findall(r"[a-z]{4,}", fold(s))):  # « Château de Chambord » on « Châteaux… »
        return q
    return f"{q} {s}"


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
        cache_salt: str | None = None, subject: str = "") -> tuple[list[dict] | None, dict]:  # fmt: skip
    """One short call: Bird's picture plan for the page (``files`` empty: the page about to be written, on
    ``subject``), or None (and why) when there is none to use."""
    if llm is None:
        return None, {"fallback": "no_model"}
    from birds.harness.router import parse_raw, structured_extra
    from birds.render import prompt as render_prompt

    prompt = render_prompt(tok, messages(words, files, lang, subject=subject), [], False)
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


# ---------------------------------------------------------------- a picture edit on an open page (one call)

OPS = ("add", "replace", "remove", "none")
EDIT_PREFIX = '{"op":'


def edit_schema() -> dict:
    return {"type": "object",
            "properties": {"op": {"type": "string", "enum": list(OPS)},
                           "target": {"type": "string", "maxLength": 60},
                           "subject": {"type": "string", "maxLength": 80}},
            "required": ["op", "target", "subject"], "additionalProperties": False}  # fmt: skip


def edit_messages(words: str, files: list[dict], doc: dict, lang: str) -> list[dict]:
    pics = used(files, doc)
    rows = "\n".join(f"- {m['file']} : {m.get('alt') or m.get('query') or ''}" for m in pics) or "-"
    if lang == "en":
        ask = ("[Pictures] What does the person ask of the page's pictures? JSON only: "
               '{"op": "add|replace|remove|none", "target": "<hero | all | the file name>", "subject": "<what the '
               'new picture shows, for replace or add; empty otherwise>"}. add: more pictures (or the pictures are '
               "missing); replace: another picture instead of one (hero: the top one); remove: no picture any more "
               "(all) or one less; none: something else (their size, their layout, a brand image).")
    else:
        ask = ("[Images] Que demande la personne aux images de la page ? JSON seulement : "
               '{"op": "add|replace|remove|none", "target": "<hero | all | le nom du fichier>", "subject": "<ce que '
               'montre la nouvelle image, pour replace ou add ; vide sinon>"}. add : plus d\'images (ou elles '
               "manquent) ; replace : une autre image à la place d'une (hero : celle du haut) ; remove : plus "
               "d'images (all) ou une de moins ; none : autre chose (leur taille, leur place, une image de marque).")
    req = ("Request: " if lang == "en" else "Demande : ") + " ".join(str(words or "").split())[:300]
    head = ("Pictures of the page (the first is the top one):" if lang == "en"
            else "Images de la page (la première est celle du haut) :")  # fmt: skip
    return [{"role": "user", "content": f"{ask}\n\n{req}\n{head}\n{rows}"}]


def check_edit(obj, files: list[dict], doc: dict) -> dict | None:
    """The model's reading, validated: a known op, a target the page has (hero, all, or one of its picture files)."""
    if not isinstance(obj, dict) or obj.get("op") not in OPS:
        return None
    names = [m["file"] for m in used(files, doc)]
    target = str(obj.get("target") or "").strip().lstrip("./")
    if target not in names:
        target = "all" if target.lower() in ("all", "tout", "toutes") or obj["op"] == "remove" and not target else (
            "hero" if names else "")
    return {"op": obj["op"], "target": target, "subject": _plain(obj.get("subject"), 80)}


def edit_by_rule(words: str, files: list[dict], doc: dict) -> dict:
    """The rules' reading when Bird cannot answer: the op of ``edit_hint``, the top picture or all of them."""
    op = edit_hint(words) or "none"
    names = [m["file"] for m in used(files, doc)]
    w = str(words or "").lower()
    target = next((n for n in names if n.rsplit("/", 1)[-1].rsplit(".", 1)[0].replace("-", " ") in w), "")
    if not target:
        one = re.search(r"(?i)\b(?:l['’]\s*image|la\s+photo|the\s+picture|the\s+photo|premi[eè]re|first|du\s+haut|top)"
                        r"\b", w)
        target = "hero" if op == "replace" or (op == "remove" and one) else "all"
    return {"op": op, "target": target, "subject": ""}


def ask_edit(llm, tok, words: str, files: list[dict], doc: dict, lang: str, *, structured: str = "",
             budget: float = BUDGET_S, cache_salt: str | None = None) -> tuple[dict | None, dict]:  # fmt: skip
    """One short call: what the person asks of the page's pictures (add | replace | remove | none), or None."""
    if llm is None:
        return None, {"fallback": "no_model"}
    from birds.harness.router import parse_raw, structured_extra
    from birds.render import prompt as render_prompt

    prompt = render_prompt(tok, edit_messages(words, files, doc, lang), [], False)
    if not structured:
        prompt += EDIT_PREFIX
    extra = {"temperature": 0, **structured_extra(structured, edit_schema())}
    if cache_salt:
        extra["cache_salt"] = cache_salt
    t0 = time.monotonic()
    try:
        out = llm.generate(prompt, 80, STOP, deadline=t0 + budget, extra=extra)
    except Exception as e:  # noqa: BLE001 - the rules then
        return None, {"fallback": getattr(e, "kind", type(e).__name__), "seconds": round(time.monotonic() - t0, 3)}
    meta = {"seconds": round(time.monotonic() - t0, 3)}
    try:
        obj = parse_raw(out.get("text") or "", "" if structured else EDIT_PREFIX)
    except ValueError:
        return None, {**meta, "fallback": "invalid_json"}
    got = check_edit(obj, files, doc)
    return (got, meta) if got is not None else (None, {**meta, "fallback": "not_an_edit"})


def targets(files: list[dict], doc: dict, target: str) -> list[dict]:
    """The page's pictures an edit concerns: the top one (``hero``: the first shown), one file, or all."""
    pics = used(files, doc)
    if target == "hero":
        return pics[:1]
    one = [m for m in pics if m["file"] == target]
    return one or pics


_FIGURE = re.compile(r"<figure\b[^>]*>(?:(?!</figure>)[\s\S]){0,600}?</figure\s*>", re.I)
_GALLERY_SECTION = re.compile(r"\n?[ \t]*<section\b[^>]*\bdata-section=[\"']gallery[\"'][^>]*>[\s\S]*?</section\s*>",
                              re.I)  # fmt: skip


def remove_pictures(files: list[dict], names: set[str]) -> list[dict]:
    """The files without the pictures ``names``: their ``<figure>`` (caption included) or ``<img>``/``<source>``,
    a CSS ``url()`` becomes ``none``, a script string ''; a gallery left with no picture goes too."""
    def gone(u: str) -> bool:
        return str(u or "").strip().lstrip("./") in names

    out = []
    for f in files:
        text, lang = f.get("text") or "", f.get("lang")
        if lang == "html":
            text = _FIGURE.sub(lambda m: "" if any(gone(_attr(t.group(0), "src") or "") for t in _TAG.finditer(
                m.group(0))) and not re.search(r"<(?:p|h\d|ul|ol|table)\b", m.group(0), re.I) else m.group(0), text)  # fmt: skip
            text = _TAG.sub(lambda m: "" if gone(_attr(m.group(0), "src") or "") or any(
                gone(p.strip().split(" ")[0]) for p in (_attr(m.group(0), "srcset") or "").split(",") if p.strip())
                else m.group(0), text)  # fmt: skip
            text = _GALLERY_SECTION.sub(lambda m: m.group(0) if re.search(r"<img\b", m.group(0), re.I) else "", text)
        if lang in ("html", "css", "js"):
            text = _CSS_URL.sub(lambda m: "none" if gone(m.group(2)) else m.group(0), text)
        if lang in ("html", "js"):
            text = re.sub(r"""(["'`])(\.?/?images/[a-z0-9-]+\.(?:jpg|png))\1""",
                          lambda m: f"{m.group(1)}{m.group(1)}" if gone(m.group(2)) else m.group(0), text)  # fmt: skip
        out.append({**f, "text": text})
    return out


def rename_picture(files: list[dict], old: str, new: str, alt: str = "") -> list[dict]:
    """The files with the picture ``old`` shown as ``new`` (every use: src, srcset, CSS, script) and, in its
    ``<img>``, its new alt text."""
    pat = re.compile(r"(?<![\w/.-])(?:\./)?" + re.escape(old) + r"(?![\w.-])")
    out = []
    for f in files:
        text = f.get("text") or ""
        if f.get("lang") == "html" and alt:
            esc = html.escape(alt[:160], quote=True)

            def fix(m: re.Match, esc=esc) -> str:
                tag = m.group(0)
                if (_attr(tag, "src") or "").lstrip("./") != old:
                    return tag
                tag = re.sub(r"\s*\balt\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s>]+)", "", tag, flags=re.I)
                return re.sub(r"<img\b", f'<img alt="{esc}"', tag, count=1, flags=re.I)

            text = re.sub(r"<img\b[^>]*>", fix, text, flags=re.I)
        out.append({**f, "text": pat.sub(new, text)})
    return out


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


def prompt_line(found: list[tuple[str, dict]], lang: str, create: bool = False) -> str:
    """What the model is told: the picture files Bird found, to use as they are (never another address). On a new
    page, the first one is the top picture and the others a gallery."""
    if not found:
        return ""
    rows = "\n".join(f"- {name} : {e.get('alt') or e.get('query')}" for name, e in found)
    if create:
        first, w, h = found[0][0], found[0][1].get("w") or 1200, found[0][1].get("h") or 800
        if lang == "en":
            return (f"[Pictures found by Bird] Free-licence pictures, already files of the page:\n{rows}\n"
                    f"Use exactly these names, with their alt text: {first} as the top picture, in the hero instead "
                    f"of .art (<img class=\"hero-media\" src=\"{first}\" alt=\"…\" width=\"{w}\" height=\"{h}\" "
                    "fetchpriority=\"high\">), the others in a gallery (<div class=\"gallery\"><figure><img src=\"…\" "
                    "alt=\"…\" loading=\"lazy\"><figcaption>…</figcaption></figure></div>) or beside their section. "
                    "Never write another picture address (http…): the preview has no network. Bird adds the credits "
                    "(author, licence, source) at the bottom of the page.")
        return (f"[Images trouvées par Bird] Images sous licence libre, déjà fichiers de la page :\n{rows}\n"
                f"Utilise exactement ces noms, avec leur texte alternatif : {first} en image du haut, dans le héros "
                f"à la place de .art (<img class=\"hero-media\" src=\"{first}\" alt=\"…\" width=\"{w}\" "
                f"height=\"{h}\" fetchpriority=\"high\">), les autres en galerie (<div class=\"gallery\"><figure>"
                "<img src=\"…\" alt=\"…\" loading=\"lazy\"><figcaption>…</figcaption></figure></div>) ou dans leur "
                "section. N'écris jamais d'autre adresse d'image (http…) : l'aperçu n'a pas de réseau. Bird ajoute "
                "les crédits (auteur, licence, source) en bas de page.")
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


_ART = re.compile(r"<(div|span|figure)\b[^>]*\bclass=[\"'][^\"']*\bart\b[^\"']*[\"'][^>]*>[\s\S]{0,600}?</\1\s*>", re.I)


def img_tag(m: dict, *, hero: bool = False) -> str:
    """One picture of the page as written by Bird: its file, alt text and size; the top one loads first, the others
    lazily (kit.css: .hero-media, .gallery)."""
    alt = html.escape(str(m.get("alt") or m.get("query") or "")[:160], quote=True)
    size = f' width="{int(m["w"])}" height="{int(m["h"])}"' if m.get("w") and m.get("h") else ""
    if hero:
        return f'<img class="hero-media" src="{m["file"]}" alt="{alt}"{size} fetchpriority="high" decoding="async">'
    return f'<img src="{m["file"]}" alt="{alt}"{size} loading="lazy" decoding="async">'


def gallery_html(pics: list[dict], lang: str) -> str:
    fr = lang != "en"
    figs = "".join(f"<figure>{img_tag(m)}<figcaption>{html.escape(str(m.get('alt') or m.get('query') or '')[:120])}"
                   "</figcaption></figure>" for m in pics)  # fmt: skip
    head = "En images" if fr else "In pictures"
    return (f'<section class="section" id="{"galerie" if fr else "gallery"}" data-section="gallery">'
            f'<div class="wrap"><h2>{head}</h2><div class="gallery">{figs}</div></div></section>')


def place_unused(files: list[dict], doc: dict, names: list[str], lang: str, *, hero: bool = True) -> list[dict]:
    """Pictures Bird found that the page does not show yet: the first one takes the place of the hero's drawn
    illustration (.art) when the page still has it, the others go in a gallery before the page's footer. Used when
    the person asked for pictures and the model left them out."""
    from . import code as codefiles

    have = assets(doc)
    text_all = "\n".join(f.get("text") or "" for f in files)
    left = [have[n] for n in names if n in have and n not in text_all]
    if not left or not files:
        return files
    out = [dict(f) for f in files]
    e = out[codefiles.entry_index(out)]
    if e.get("lang") != "html":
        return files
    text = e["text"]
    if hero and _ART.search(text):
        text = _ART.sub(lambda _m: img_tag(left[0], hero=True), text, count=1)
        left = left[1:]
    if left:
        block = gallery_html(left, lang)
        m = (re.search(r"(?i)</main\s*>", text) or re.search(r"(?i)<footer\b", text) or
             re.search(r"(?i)</body\s*>", text))  # fmt: skip
        text = (text[: m.start()] + block + "\n" + text[m.start():]) if m else text.rstrip() + "\n" + block + "\n"
    e["text"] = text
    return out


_SOURCES = re.compile(r"\n?[ \t]*<footer\b[^>]*\bdata-bird=[\"']sources[\"'][^>]*>[\s\S]*?</footer>[ \t]*", re.I)


def sources_html(sources: list[dict], lang: str) -> str:
    """The page's « Sources » footer: what the research before writing read (numbered as the page cites them)."""
    items = []
    for s in sources[:8]:
        url = str(s.get("url") or "")
        if not url.startswith("https://"):
            continue
        title = html.escape(str(s.get("title") or url.split("/")[2])[:120])
        lic = html.escape(str(s.get("licence") or "")[:60])
        n = int(s.get("n") or len(items) + 1)
        items.append(f'<li value="{n}"><a href="{html.escape(url, quote=True)}" rel="noopener">{title}</a>'
                     + (f" — {lic}" if lic else "") + "</li>")  # fmt: skip
    if not items:
        return ""
    style = ("max-width:72rem;margin:2rem auto 0;padding:1rem 1.25rem 0;font-size:.8125rem;line-height:1.5;"
             "color:var(--muted,inherit);border-top:1px solid var(--line,rgba(127,127,127,.3))")
    return (f'<footer class="bird-sources" data-bird="sources" style="{style}">'
            f'<p style="margin:0 0 .25rem;font-weight:600">{"Sources" if lang != "en" else "Sources"}</p>'
            f'<ol style="margin:0;padding-left:1.4rem">{"".join(items)}</ol></footer>')


def with_sources(files: list[dict], sources: list[dict], lang: str) -> list[dict]:
    """The files with the research's « Sources » footer (written by Bird, before the picture credits)."""
    from . import code as codefiles

    if not files:
        return files
    out = [dict(f) for f in files]
    e = out[codefiles.entry_index(out)]
    if e.get("lang") != "html":
        return out
    text = _SOURCES.sub("", e["text"])
    block = sources_html(sources, lang)
    if block:
        m = (re.search(r"(?i)<footer\b[^>]*data-bird=[\"']credits", text) or re.search(r"(?i)</body\s*>", text))
        text = (text[: m.start()] + block + "\n" + text[m.start():]) if m else text.rstrip() + "\n" + block + "\n"
    e["text"] = text
    return out


# the page's own text a research audit reads: a leaf paragraph, list item, definition or cell (no tag inside but
# inline ones), never a heading, a script or the footers Bird writes
_LEAF = re.compile(r"<(p|li|dd|td|figcaption)\b([^>]*)>((?:(?!<(?:/?(?:p|li|dd|td|ul|ol|div|section|figcaption|table|"
                   r"h\d|script|style))\b)[\s\S]){1,1200}?)</\1\s*>", re.I)  # fmt: skip


def audit_page(files: list[dict], ev, lang: str) -> tuple[list[dict], int]:
    """The page's claims checked against the research (grounding's own audit, sentence by sentence): a paragraph
    keeps only its sourced sentences (gone when none is left), a list item, a definition or a cell no source carries
    becomes « à compléter ». Returns (files, how many claims were taken out). ``ev``: a grounding.Evidence."""
    from birds.harness import grounding

    a = grounding.Audit()
    todo = "à compléter" if lang != "en" else "to be completed"
    out = []
    for f in files:
        if f.get("lang") != "html":
            out.append(f)
            continue
        text = f.get("text") or ""
        cut = [(m.start(), m.end()) for m in re.finditer(r"<(script|style|footer)\b[\s\S]*?</\1\s*>", text, re.I)]

        def fix(m: re.Match, cut=cut) -> str:
            if any(a0 <= m.start() < b0 for a0, b0 in cut):
                return m.group(0)
            tag, attrs, inner = m.group(1).lower(), m.group(2), m.group(3)
            plain = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", inner))).strip()
            if len(plain) < 4 or plain == todo:
                return m.group(0)
            if tag == "p":
                if "<" in inner:  # inline tags: kept whole, or dropped whole
                    return m.group(0) if grounding._keep(plain, ev, a, True) else ""
                kept = grounding._trim_text(plain, ev, a, True)
                return f"<p{attrs}>{html.escape(kept, quote=False)}</p>" if kept else ""
            return m.group(0) if grounding._keep(plain, ev, a, True) else f"<{tag}{attrs}>{todo}</{m.group(1)}>"

        out.append({**f, "text": _LEAF.sub(fix, text)})
    return out, a.removed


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


__all__ = ["ASSET_DIR", "NONE_FOUND", "OPS", "allowed_urls", "apply", "ask", "ask_edit", "assets", "audit_page",
           "by_rule", "by_subject", "request_subject", "check", "check_edit", "create_messages", "credits_html", "credits_md",
           "edit_by_rule", "edit_hint", "edit_messages", "edit_schema", "gallery_html", "img_tag", "messages",
           "outline", "place_unused", "prompt_line", "register", "remove_pictures", "rename_picture", "report", "scan",
           "schema", "slug", "sources_html", "targets", "used", "wants", "with_credits", "with_sources",
           "with_subject"]  # fmt: skip
