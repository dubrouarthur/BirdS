"""Pictures for a document that came without any (docs/CANVAS.md § images des documents).

A document made by the trained tool (``make_document``: a title and sections of text) has no picture, and one
written in the canvas often has none either. Here a document gets a header picture and up to three figures, where
the subject shows: Bird chooses what each photo shows (one short structured call, validated below), the section
titles stand in when it cannot answer, and the pictures themselves are searched, checked and credited by the
harness (``images.resolve``: free licences only, author, licence and source kept, a caption under each figure).
Nothing is made up: a query that finds nothing leaves no trace in the document.

``plan`` adds the image parts (queries only); ``images.resolve`` gives them pictures; ``prune`` removes the parts
that found none, so an adopted document never shows empty « Chercher une image » frames it did not ask for.
"""

from __future__ import annotations

import re
import time

from birds.harness import office_media as om

from . import images

MAX_FIGURES = 3  # figures in the sections; the header picture comes on top
MAX_ASKED = 5  # « ajoute des images »: the slides or sections that show something, the cover on top
MAX_TOKENS = 220
BUDGET_S = 6.0
STOP = ["<|im_end|>", "<|endoftext|>"]
PREFIX = '{"header":'
# a letter or minutes carry no photograph; the other templates may (the model says « none » when nothing shows)
NO_PICTURES = {"lettre", "compte-rendu"}
# working documents (a project brief, a proposal, a procedure): their titles name no picture — only the model, which
# reads the subject, may choose one there
TITLES_SKIP = {"cadrage", "proposition", "procedure"}
# section headings that name a part of the document, never a thing a photo shows
_GENERIC = re.compile(
    r"^(?:\d+[.)]?\s*)?(?:introduction|conclusions?|sommaire|r[ée]sum[ée]|synth[èe]se|annexes?|sources?|r[ée]f[ée]rences?|"
    r"bibliographie|contexte|objectifs?|enjeux|budget|planning|calendrier|risques?|prochaines? [ée]tapes?|"
    r"recommandations?|m[ée]thod\w*|d[ée]finitions?|glossaire|remerciements|pr[ée]ambule|avant-propos|"
    r"summary|overview|background|goals?|objectives?|timeline|schedule|risks?|next steps?|recommendations?|"
    r"methodology|definitions?|glossary|appendix|appendices|references|key (?:figures|takeaways)|"
    r"chiffres? cl[ée]s?|points? cl[ée]s?|[àa] retenir|en bref|perspectives?|bilan|faq|questions?)\b[\s:.!?]*$",
    re.I,
)
_ARTICLE = re.compile(r"^(?:\d+[.)]\s*)?(?:les?|la|l['’]|des?|du|un|une|the|an?|pourquoi|comment|why|how)\s+", re.I)


def most(doc: dict, asked: bool = False) -> int:
    """How many slides or sections may get a picture: three figures for a new document, five when asked."""
    return min(MAX_ASKED, len(doc.get("blocks") or [])) if asked else MAX_FIGURES


def wanted(doc: dict, asked: bool = False) -> bool:
    """A real document (two sections at least) that is not a letter or minutes and has fewer than two pictures.
    ``asked`` (« ajoute des images », « illustre la présentation »): a deck or a document the person wants
    illustrated, with a slide or section still without a picture (a letter included: the person asked)."""
    if not isinstance(doc, dict):
        return False
    if asked:
        blocks = doc.get("blocks") or []
        bare = [b for b in blocks if not any(p.get("t") in ("image", "chart") for p in b.get("parts") or [])]
        return doc.get("kind") in ("deck", "doc") and bool(blocks) and (bool(bare) or not (doc.get("cover") or {})
                                                                         .get("media"))  # fmt: skip
    if doc.get("kind") != "doc" or doc.get("template") in NO_PICTURES:
        return False
    blocks = doc.get("blocks") or []
    if len(blocks) < 2:
        return False
    return sum(1 for b in blocks for p in b.get("parts") or [] if p.get("t") == "image") < 2


def _subject(text: str) -> str:
    q = images.clean_query(text)
    for _ in range(2):
        q = _ARTICLE.sub("", q)
    return q.strip()


def by_rule(doc: dict, asked: bool = False) -> dict:
    """The stand-in when the model gives no plan: the document's subject for the header, and the sections whose
    title names something (never « Introduction », « Budget », a statistic or a table)."""
    if doc.get("template") in TITLES_SKIP and not asked:
        return {"header": "", "sections": []}
    title = _subject(doc.get("title") or "")
    out = {"header": title if images.variants(title) else "", "sections": []}
    core = images.short_query(title)
    for i, b in enumerate(doc.get("blocks") or [], start=1):
        if len(out["sections"]) >= most(doc, asked):
            break
        name = str(b.get("title") or "").strip()
        if not name or _GENERIC.match(name) or _GENERIC.match(_subject(name)) or any(p.get("t") in ("image", "chart") for p in b.get("parts") or []):
            continue
        q = _subject(name)
        if len(re.findall(r"[\wÀ-ÿ]{4,}", q)) < 1 or not images.variants(q):
            continue
        # the document's subject first: « Restoration works » alone found a Japanese trading post, « Colosseum
        # restoration works » asks for two of its words in a picture's title (images.relevant) and, shortened,
        # falls back on the subject itself (measured: docs/measures/doc-pictures-2026-11-30.md)
        if core and not set(om.words(core)) & set(om.words(q)):
            q = f"{core} {q}"
        out["sections"].append({"n": i, "query": q[:80], "caption": name})
    return out


def schema(sections: int, limit: int = MAX_FIGURES) -> dict:
    return {
        "type": "object",
        "properties": {
            "header": {"type": "string", "maxLength": 80},
            "sections": {
                "type": "array",
                "maxItems": limit,
                "items": {
                    "type": "object",
                    "properties": {
                        "n": {"type": "integer", "minimum": 1, "maximum": max(1, sections)},
                        "query": {"type": "string", "maxLength": 80},
                        "caption": {"type": "string", "maxLength": 140},
                    },
                    "required": ["n", "query", "caption"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["header", "sections"],
        "additionalProperties": False,
    }


def messages(doc: dict, lang: str, limit: int = MAX_FIGURES) -> list[dict]:
    lines = [f"{i}. {str(b.get('title') or '').strip()[:90]}" for i, b in enumerate(doc.get("blocks") or [], 1)]
    if doc.get("kind") == "deck":
        return _deck_messages(doc, lang, limit, lines)
    if lang == "en":
        ask = (
            "[Pictures] Choose the photographs of this document, in JSON only:\n"
            '{"header": "<what the header photo shows, 2 to 4 English words, or none>", "sections": [{"n": <section '
            'number>, "query": "<what the photo shows, 2 to 4 English words>", "caption": "<its caption, one short '
            'sentence>"}]}\n'
            f"Rules: at most {limit} sections, only where a real thing shows (a place, an object, an animal, "
            "a scene, a trade); never a photo for figures, a method, a budget, a summary or a conclusion; a letter "
            'or minutes: "none" and no section. Captions in the document\'s language.'
        )
    else:
        ask = (
            "[Images] Choisis les photographies de ce document, en JSON seulement :\n"
            '{"header": "<ce que montre la photo d\'en-tête, 2 à 4 mots en anglais, ou none>", "sections": [{"n": '
            '<numéro de section>, "query": "<ce que montre la photo, 2 à 4 mots en anglais>", "caption": "<sa '
            'légende, une phrase courte>"}]}\n'
            f"Règles : {limit} sections au plus, seulement là où une chose réelle se montre (un lieu, un "
            "objet, un animal, une scène, un métier) ; jamais de photo pour des chiffres, une méthode, un budget, "
            "un résumé ou une conclusion ; une lettre ou un compte rendu : « none » et aucune section. Légendes dans "
            "la langue du document."
        )
    head = f"{'Document' if lang == 'en' else 'Document'} : {str(doc.get('title') or '').strip()[:120]}"
    return [{"role": "user", "content": f"{ask}\n\n{head}\n" + "\n".join(lines)}]


def _deck_messages(doc: dict, lang: str, limit: int, lines: list[str]) -> list[dict]:
    if lang == "en":
        ask = (
            "[Pictures] The person asks for pictures in this presentation. Choose them, in JSON only:\n"
            '{"header": "<what the cover photo shows, 2 to 4 English words>", "sections": [{"n": <slide number>, '
            '"query": "<what the photo shows, 2 to 4 English words>", "caption": "<its caption, one short '
            'sentence>"}]}\n'
            f"Rules: at most {limit} slides, those where a real thing shows (a person by name, a place, a building, "
            "an object, a scene); never a photo for figures, a chart, a method or a conclusion; the subject's own "
            "name in the query when the slide is about it. Captions in the presentation's language."
        )
    else:
        ask = (
            "[Images] La personne demande des images dans cette présentation. Choisis-les, en JSON seulement :\n"
            '{"header": "<ce que montre la photo de couverture, 2 à 4 mots en anglais>", "sections": [{"n": '
            '<numéro de diapositive>, "query": "<ce que montre la photo, 2 à 4 mots en anglais>", "caption": '
            '"<sa légende, une phrase courte>"}]}\n'
            f"Règles : {limit} diapositives au plus, celles où une chose réelle se montre (une personne nommée, un "
            "lieu, un bâtiment, un objet, une scène) ; jamais de photo pour des chiffres, un graphique, une méthode "
            "ou une conclusion ; le nom du sujet dans la requête quand la diapositive en parle. Légendes dans la "
            "langue de la présentation."
        )
    head = f"{'Presentation' if lang == 'en' else 'Présentation'} : {str(doc.get('title') or '').strip()[:120]}"
    return [{"role": "user", "content": f"{ask}\n\n{head}\n" + "\n".join(lines)}]


def check(obj, sections: int, limit: int = MAX_FIGURES) -> dict | None:
    """The model's plan, validated: known sections once each, searchable queries (never a chart or a statistic),
    captions as plain short text. None when it is not a plan at all."""
    if not isinstance(obj, dict) or not isinstance(obj.get("sections", []), list):
        return None
    header = _subject(str(obj.get("header") or ""))
    if header.lower() in ("none", "aucune", "aucun", "null") or not images.variants(header):
        header = ""
    out = {"header": header[:80], "sections": []}
    seen: set[int] = set()
    for s in obj.get("sections") or []:
        if not isinstance(s, dict) or len(out["sections"]) >= limit:
            continue
        try:
            n = int(s.get("n"))
        except (TypeError, ValueError):
            continue
        q = images.clean_query(str(s.get("query") or ""))
        if not (1 <= n <= sections) or n in seen or not images.variants(q):
            continue
        seen.add(n)
        caption = re.sub(r"\s+", " ", re.sub(r"[<>*_`#\[\]]", "", str(s.get("caption") or ""))).strip()[:140]
        out["sections"].append({"n": n, "query": q[:80], "caption": caption})
    return out


def ask(llm, tok, doc: dict, lang: str, *, structured: str = "", budget: float = BUDGET_S,
        cache_salt: str | None = None, asked: bool = False) -> tuple[dict | None, dict]:  # fmt: skip
    """One short call: Bird's picture plan for the document, or None (and why) when there is none to use."""
    meta: dict = {}
    if llm is None:
        return None, {"fallback": "no_model"}
    from birds.harness.router import parse_raw, structured_extra
    from birds.render import prompt as render_prompt

    n = len(doc.get("blocks") or [])
    limit = most(doc, asked)
    prompt = render_prompt(tok, messages(doc, lang, limit), [], False)
    if not structured:
        prompt += PREFIX
    extra = {"temperature": 0, **structured_extra(structured, schema(n, limit))}
    if cache_salt:
        extra["cache_salt"] = cache_salt
    t0 = time.monotonic()
    try:
        out = llm.generate(prompt, MAX_TOKENS, STOP, deadline=t0 + budget, extra=extra)
    except Exception as e:  # noqa: BLE001 - an endpoint error: the titles stand in
        return None, {"fallback": getattr(e, "kind", type(e).__name__), "seconds": round(time.monotonic() - t0, 3)}
    meta["seconds"] = round(time.monotonic() - t0, 3)
    try:
        obj = parse_raw(out.get("text") or "", "" if structured else PREFIX)
    except ValueError:
        return None, {**meta, "fallback": "invalid_json"}
    got = check(obj, n, limit)
    if got is None:
        return None, {**meta, "fallback": "not_a_plan"}
    return got, meta


def plan(doc: dict, lang: str = "fr", chosen: dict | None = None, repairs: list[str] | None = None,
         asked: bool = False) -> int:
    """Add the image parts of ``chosen`` (the model's validated plan; the titles' when None) to a document that
    wants pictures. Returns how many searches were added (header included). Each added part is marked ``auto``:
    ``prune`` removes those that find no picture."""
    if not wanted(doc, asked):
        return 0
    picked = chosen if chosen is not None else by_rule(doc, asked)
    blocks = doc.get("blocks") or []
    added = 0
    if picked.get("header") and not (doc.get("cover") or {}).get("query") and not (doc.get("cover") or {}).get("media"):
        doc["cover"] = {"query": picked["header"], "auto": True}
        added += 1
    for s in picked.get("sections") or []:
        b = blocks[s["n"] - 1] if 1 <= s["n"] <= len(blocks) else None
        if b is None or any(p.get("t") in ("image", "chart") for p in b.get("parts") or []):
            continue
        if asked and doc.get("kind") == "deck" and len(b.get("parts") or []) >= 3:
            continue  # a full slide (list, key figures and a quote): a picture would squeeze it
        q = s["query"]
        b.setdefault("parts", []).append({"t": "image", "query": q, "alt": q, "caption": s.get("caption") or "",
                                          "auto": True})  # fmt: skip
        added += 1
    if repairs is not None and added:
        repairs.append(f"pictures planned: {added} ({'model' if chosen is not None else 'titles'})")
    return added


def prune(doc: dict) -> int:
    """Remove the planned pictures that found nothing, or found a picture the document already shows (two searches
    that fall back on the subject), and the working marks. Returns how many were removed."""
    gone = 0
    media = doc.get("media") or {}
    seen: set[str] = set()

    def twice(mid: str) -> bool:
        src = str((media.get(mid) or {}).get("source") or "")
        if src and src in seen:
            media.pop(mid, None)
            return True
        if src:
            seen.add(src)
        return False

    cover = doc.get("cover")
    if isinstance(cover, dict) and cover.get("auto"):
        if not cover.get("media"):
            doc.pop("cover", None)
            gone += 1
        else:
            cover.pop("auto", None)
            cover.pop("missing", None)
            twice(cover["media"])
    elif isinstance(cover, dict) and cover.get("media"):
        twice(cover["media"])
    for b in doc.get("blocks") or []:
        keep = []
        for p in b.get("parts") or []:
            if p.get("t") == "image" and p.get("auto"):
                if not p.get("media") or twice(p["media"]):
                    gone += 1
                    continue
                for k in ("auto", "missing", "pending"):
                    p.pop(k, None)
            elif p.get("t") == "image" and p.get("media"):
                twice(p["media"])
            keep.append(p)
        b["parts"] = keep
    return gone
