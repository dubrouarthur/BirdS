"""EditIntent: one short structured call says WHAT a design edit does; code then does it.

« Change les couleurs : violet #6D28D9 et police Poppins », « mets la diapo 3 en deux colonnes », « ajoute une
section tarifs »: before (89a9d9d) these reached the canvas only as a free rewrite (PATCH) — a 4B model rewrote
slides to « change the colours » and nothing changed, or the theme cycled to the next preset whatever was asked. Now
the model answers a tiny JSON (``schema``: an action, a block id from the real ids, a component and a layout from
short enums, style fields; ``max_tokens`` 120), validated like every structured output (``check``), and the
executor (``apply``) changes the document in code: tokens for a restyle (tokens.py), ``layouts.fits`` for a layout
(a refusal applies the nearest layout that fits and offers the change that would allow the asked one), the
component registry for a conversion or an addition (components.py), today's operations for delete / move / rename,
and today's PATCH for anything else (``other``: no regression of free edits).

Honesty (CLAUDE.md: nothing invented): a colour or a font is applied only when the WORDS name it (``brand.extract``:
a hex written, a colour named, a font named); a hex the model emits that the words do not hold is dropped. A
data-bearing component added without figures shows « [à compléter] » and a chip asking for them.

Without a model (offline, the demo, a failed call) ``rules`` reads the same intent from the words (a hint and a
fallback, never the decider when the model answered). Compound asks (« violet et deux colonnes ») are split into at
most three steps executed in order, one version whose label lists each step.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field

from . import brand, components, dsl, layouts, patch, tokens

ACTIONS = ("restyle", "relayout", "component", "add", "delete", "move", "rename", "other")
DOC_LAYOUTS = ("flow", "columns", "sidebar")  # « sidebar » is reserved: ``fits`` refuses it until Phase 2
MAX_TOKENS = 120
BUDGET_S = 4.0
MAX_STEPS = 3
STOP = ["<|im_end|>", "<|endoftext|>", "\n\n"]
PREFIX = '{"action":'


def layout_names(kind: str) -> tuple[str, ...]:
    return DOC_LAYOUTS if kind == "doc" else dsl.LAYOUT_NAMES if kind == "deck" else ()


def schema(doc: dict) -> dict:
    """The EditIntent schema for this document: the real block ids and the components and layouts of its kind as
    enums (a 4B model reads short enums well; it never types an id that does not exist)."""
    kind = doc.get("kind") or "deck"
    ids = [b["id"] for b in doc.get("blocks") or []][: dsl.MAX_BLOCKS]
    hexrx = "^(#[0-9A-Fa-f]{6})?$"
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["action"],
        "properties": {
            "action": {"enum": list(ACTIONS)},
            "target": {"enum": ["", "all", *ids]},
            "after": {"enum": ["", "end", *ids]},
            "component": {"enum": ["", *components.offered(kind)]},
            "layout": {"enum": ["", *layout_names(kind)]},
            "style": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "base": {"enum": ["", *tokens.BASES]},
                    "accent": {"type": "string", "pattern": hexrx},
                    "font": {"enum": ["", *tokens.SAFE_FONTS]},
                    "density": {"enum": ["", *tokens.DENSITIES]},
                },
            },
            "what": {"type": "string", "maxLength": 160},
        },
    }


# ------------------------------------------------------------------ the prompt

_HEAD = {
    "fr": (
        "Tu lis une demande de modification d'un livrable ouvert et tu dis QUOI faire, en UNE ligne JSON. "
        "action : restyle (couleurs, police, thème, aéré/compact), relayout (mise en page d'un bloc : colonnes, image "
        "à gauche…), component (transformer un bloc en frise, tableau, jauge…), add (ajouter un bloc d'un composant), "
        "delete, move, rename, other (réécrire, raccourcir, développer, traduire : tout le reste). target : l'id du "
        "bloc visé (\"all\" : tout le livrable). « La diapo 3 » est la troisième que la personne voit : la "
        "couverture est la diapo 1, le plan donne le numéro de chaque bloc. Une couleur ou une police seulement si la "
        "demande la cite ; sinon laisse vide."
    ),
    "en": (
        "You read a request to change an open deliverable and say WHAT to do, as ONE JSON line. action: restyle "
        "(colours, font, theme, airy/compact), relayout (a block's layout: columns, picture on the left…), component "
        "(turn a block into a timeline, table, gauge…), add (add a block of a component), delete, move, rename, other "
        "(rewrite, shorten, expand, translate: everything else). target: the id of the block meant (\"all\": the whole "
        "deliverable). \"Slide 3\" is the third one the person sees: the cover is slide 1, the outline gives each "
        "block's number. A colour or a font only when the request names it; otherwise leave it empty."
    ),
}
EXAMPLES = [
    ("Change les couleurs : violet #6D28D9 et police Poppins",
     {"action": "restyle", "target": "all", "style": {"accent": "#6D28D9", "font": "Poppins"}}),
    # « diapo 3 » of a deck is its second block (the cover is slide 1): the outline says « b2 · diapo 3 »
    ("Mets la diapo 3 en deux colonnes", {"action": "relayout", "target": "b2", "layout": "columns"}),
    ("Ajoute une section tarifs à la fin", {"action": "add", "after": "end", "component": "pricing"}),
    ("Transforme la partie planning en frise", {"action": "component", "target": "b2", "component": "timeline"}),
    ("Rends le tout plus épuré", {"action": "restyle", "target": "all", "style": {"density": "airy"}}),
    ("Raccourcis l'introduction", {"action": "other", "target": "b1"}),
]  # fmt: skip


def _dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def outline(doc: dict, limit: int = 18, lang: str = "fr") -> str:
    """One line per block: « b3 · diapo 4 · bullets · Marché (4 points) », the model's map of the real ids and of the
    numbers the person sees (``patch.shown_no``: a deck's cover is slide 1)."""
    deck, en = doc.get("kind") == "deck", lang == "en"
    lines = [("(cover · slide 1: title and subtitle)" if en else "(couverture · diapo 1 : titre et sous-titre)")] if deck \
        else []  # fmt: skip
    blocks = doc.get("blocks") or []
    for k, b in enumerate(blocks[:limit]):
        lay = layouts.pick(b, k, len(blocks)) if deck else (b.get("layout") or "flow")
        kinds = ",".join(dict.fromkeys(p.get("t") for p in b.get("parts") or []))
        no = f"{('slide' if en else 'diapo') if deck else 'section'} {patch.shown_no(doc, k)}"
        lines.append(f"{b['id']} · {no} · {lay} · {(b.get('title') or '')[:60]} ({kinds})")
    return "\n".join(lines)


def hints_line(found: dict, lang: str = "fr") -> str:
    en = lang == "en"
    bits = []
    if found.get("hex"):
        bits.append(("colours named: " if en else "couleurs citées : ") + ", ".join(found["hex"]))
    if found.get("fonts"):
        bits.append(("font named: " if en else "police citée : ") + ", ".join(found["fonts"]))
    for name, near in found.get("unknown_fonts") or []:
        bits.append(f"{name} unavailable, nearest: {near}" if en else f"{name} indisponible, la plus proche : {near}")
    return " ; ".join(bits)


def messages(words: str, doc: dict, lang: str = "fr") -> list[dict]:
    lg = "en" if lang == "en" else "fr"
    sep = ": " if lg == "en" else " : "
    ex = "\n".join(f"« {q} » → {_dump(a)}" for q, a in EXAMPLES)
    system = f"{_HEAD[lg]}\n{'Examples' if lg == 'en' else 'Exemples'}{sep.rstrip()}\n{ex}"
    found = brand.extract(words)
    turn = [f"{'Deliverable' if lg == 'en' else 'Livrable'}{sep}{doc.get('kind')} « {doc.get('title') or ''} »",
            outline(doc, lang=lg)]  # fmt: skip
    h = hints_line(found, lg)
    if h:
        turn.append(("Hints" if lg == "en" else "Indices") + sep + h)
    turn.append(("Request" if lg == "en" else "Demande") + sep + " ".join(str(words or "").split())[:400])
    return [{"role": "system", "content": system}, {"role": "user", "content": "\n".join(turn)}]


# ------------------------------------------------------------------ validation (the model's answer, and the rules')


def check(obj, doc: dict, words: str) -> tuple[dict | None, list[dict]]:
    """(clean intent, notes) or (None, [why]). Enums enforced; a hex or a font the words do not name is dropped
    (named in the notes); an unknown font named in the words becomes the nearest bundled one, said."""
    notes: list[dict] = []
    if not isinstance(obj, dict) or obj.get("action") not in ACTIONS:
        return None, [{"fr": "intention illisible", "en": "unreadable intent"}]
    kind = doc.get("kind") or "deck"
    ids = {b["id"] for b in doc.get("blocks") or []}
    out = {"action": obj["action"], "target": "", "after": "", "component": "", "layout": "", "style": {},
           "what": str(obj.get("what") or "")[:160]}  # fmt: skip
    t = obj.get("target")
    out["target"] = t if t in ids or t == "all" else ""
    a = obj.get("after")
    out["after"] = a if a in ids or a == "end" else ""
    c = obj.get("component")
    out["component"] = c if c in components.offered(kind) else ""
    lay = obj.get("layout")
    out["layout"] = lay if lay in layout_names(kind) else ""
    found = brand.extract(words)
    style = obj.get("style") if isinstance(obj.get("style"), dict) else {}
    clean: dict = {}
    if style.get("base") in tokens.BASES:
        clean["base"] = style["base"]
    acc = str(style.get("accent") or "").upper()
    if acc:
        if re.fullmatch(r"#[0-9A-F]{6}", acc) and acc in found["hex"]:
            clean["accent"] = acc
        elif found["hex"]:  # « mets du violet » and the model's own violet: the colour the words name
            clean["accent"] = found["hex"][0]
        else:
            notes.append({"fr": f"couleur {acc[:9]} non citée dans la demande : ignorée",
                          "en": f"colour {acc[:9]} not named in the request: ignored"})  # fmt: skip
    font = style.get("font") or ""
    if font:
        near = dict((n.lower(), f) for n, f in found["unknown_fonts"])
        if font in found["fonts"] or (font in tokens.SAFE_FONTS and font in near.values()):
            clean["font"] = font
        else:
            notes.append({"fr": f"police {str(font)[:30]} non citée dans la demande : ignorée",
                          "en": f"font {str(font)[:30]} not named in the request: ignored"})  # fmt: skip
    if style.get("density") in tokens.DENSITIES:
        clean["density"] = style["density"]
    out["style"] = clean
    return out, notes


# ------------------------------------------------------------------ the rules: offline intent, a hint and a fallback

_ADD = re.compile(r"\b(?:ajoute[rz]?|rajoute[rz]?|ins[èe]re[rz]?|cr[ée]e[rz]?|add|insert|create|append|mets? (?:une?|des))\b",
                  re.I)  # fmt: skip
_CONVERT = re.compile(r"\b(?:transforme[rz]?|convertis|convertir|change[rz]? en|passe[rz]?\s+(?:\S+\s+){0,3}en|mets?\s+"
                      r"(?:\S+\s+){0,4}(?:en|sous forme de)|turn|convert|make it a|as a|sous forme d['’e])\b",
                      re.I)  # fmt: skip
_AIRY = re.compile(r"\b(?:[ée]pur[ée]e?s?|a[ée]r[ée]e?s?|minimal\w*|sobre|respire|plus d['’]espace|clean(?:er)?|"
                   r"airy|airier|minimalist|less cluttered|more space)\b", re.I)  # fmt: skip
_COMPACT = re.compile(r"\b(?:compact\w*|dense|serr[ée]e?s?|resserr\w*|tighter|denser)\b", re.I)
_STYLE_WORD = re.compile(r"\b(?:couleurs?|colou?rs?|palette|charte(?: graphique)?|polices?|fonts?|typo\w*|"
                         r"th[èe]me|style|look|design|identit[ée] visuelle|branding|marque|brand|teinte|accent)\b",
                         re.I)  # fmt: skip
_BRAND_ASK = re.compile(r"\b(?:ma|notre|nos|mes|my|our)\s+(?:marque|charte|couleurs|identit[ée]|brand|colou?rs)\b", re.I)
_HEAD_ONLY = re.compile(r"\b(?:titres?|headings?|titles?|intertitres?)\b", re.I)
_LAYOUT_ASKS = (
    (re.compile(r"\b(?:en|in|on|sur)\s+(?:deux|2|two)\s+(?:colonnes|columns)\b|\bdeux colonnes\b|\btwo[- ]column", re.I),
     "columns"),
    (re.compile(r"\b(?:image|photo|picture)\s+(?:à|a)\s+gauche\b|\b(?:image|photo|picture)\s+(?:on the |to the )?left\b",
                re.I), "image-left"),
    (re.compile(r"\b(?:image|photo|picture)\s+(?:à|a)\s+droite\b|\b(?:image|photo|picture)\s+(?:on the |to the )?right\b",
                re.I), "image-right"),
    (re.compile(r"\b(?:plein cadre|pleine page|full[- ]bleed|full screen|plein [ée]cran)\b", re.I), "image-full"),
    (re.compile(r"\b(?:en|as an?)\s+(?:intercalaire|divider)\b", re.I), "section"),
    (re.compile(r"\b(?:une seule colonne|single column|one column|pleine largeur)\b", re.I), "flow"),
)  # fmt: skip


_ELEMENT = re.compile(r"\b(?:(?:le|la|les|du|des|ce|cette|the|this)\s+(?:titres?|sous-titres?|boutons?|liens?|fonds?|"
                      r"textes?|paragraphes?|menu|pied de page|bandeau|chiffres?|title|titles|buttons?|links?|"
                      r"background|text|footer|banner|numbers?|bordures?|borders?))\b", re.I)  # fmt: skip
_SCOPE = re.compile(r"\b(?:couleurs?|colou?rs?|palette|charte|accent|th[èe]me|theme|tout|partout|everything|"
                    r"everywhere|site|page|pr[ée]sentation|deck|document|marque|brand)\b", re.I)  # fmt: skip


def _target(words: str, doc: dict, pointed: str | None) -> str:
    ids = patch.refs(words, doc)
    if ids:
        return ids[0]
    if pointed:
        return pointed
    t = patch.named_target(words, doc) if doc.get("kind") in ("deck", "doc") else None
    if t:
        return t
    # « la section Analyse », « la partie Marché »: a block whose title is named
    said = patch._fold(words)
    for b in doc.get("blocks") or []:
        title = patch._fold(b.get("title") or "")
        if len(title) >= 4 and re.search(rf"\b{re.escape(title)}\b", said):
            return b["id"]
    return ""


# known false triggers of the design words (a guard, never the decider): text to WRITE about a design subject
# (« ajoute un paragraphe sur nos couleurs de marque », « add a sentence about the red team »), a block's content
# trimmed (« plus épuré en supprimant les répétitions »), a component's content put INTO a block that exists
# (« ajoute les tarifs de la concurrence dans la conclusion »)
_WRITE_ABOUT = re.compile(
    r"\b(?:paragraphes?|phrases?|lignes?|passages?|mots?|paragraphs?|sentences?|lines?|words?)\s+(?:sur|à propos|"
    r"concernant|qui (?:explique|parle|d[ée]crit)|about|on|regarding|explaining)\b|"
    r"\b(?:explique[rz]?|parle[rz]?\s+(?:de|du|des)|d[ée]cri[st]|raconte[rz]?|explain|talk about|describe|mention)\b",
    re.I)  # fmt: skip
# the style of the WRITING (« change le style d'écriture, plus formel », « un ton plus léger »), not the look
_PROSE = re.compile(r"\b(?:style d['’][ée]criture|style r[ée]dactionnel|writing style|(?:le|un|du|the|a)\s+tone?|registre|formel|"
                    r"formal|familier|casual|plus direct|more direct)\b", re.I)  # fmt: skip
_TRIM = re.compile(r"\b(?:en (?:supprimant|retirant|enlevant|coupant|raccourcissant)|supprime[rz]?|retire[rz]?|"
                   r"enl[èe]ve[rz]?|raccourcis|abr[èe]ge|removing|cutting|shorten\w*|trim\w*|remove|delete)\b",
                   re.I)  # fmt: skip
_WHOLE = re.compile(r"\b(?:mise en page|layout|tout|partout|ensemble|entier|everything|everywhere|whole|all|"
                    r"document|pr[ée]sentation|deck|site|page)\b", re.I)  # fmt: skip
_INTO = re.compile(r"\b(?:dans|into|in)\s+(?:la|le|l['’]|les|the|cette|ce|this)\s*(.{2,60})", re.I)


def rules(words: str, doc: dict, pointed: str | None = None) -> dict:
    """The intent the words alone show (the offline path; the model's hint). Always a valid intent."""
    w = str(words or "")
    kind = doc.get("kind") or "deck"
    found = brand.extract(w)
    out: dict = {"action": "other", "target": "", "after": "", "component": "", "layout": "", "style": {}, "what": ""}
    if _WRITE_ABOUT.search(w) or (_PROSE.search(w) and not found["hex"] and not found["fonts"]):
        # text to write (on a design subject or not): the model's edit of the block it names
        out["target"] = _target(w, doc, pointed) if kind in ("deck", "doc") else ""
        return out
    lay = next((name for rx, name in _LAYOUT_ASKS if rx.search(w)), "")
    comp = components.mentioned(w, kind)
    if lay and kind in ("deck", "doc") and not (comp and comp.name != "columns" and _ADD.search(w)):
        if kind == "doc" and lay not in DOC_LAYOUTS:
            lay = ""
        elif kind == "deck" and lay == "flow":
            lay = "bullets"
        if lay:
            out.update(action="relayout", layout=lay, target=_target(w, doc, pointed))
            return out
    if comp is not None and comp.name != "columns":
        if _ADD.search(w):
            into = _INTO.search(w)
            inside = _target(into.group(1), doc, None) if into and kind in ("deck", "doc") else ""
            if inside:  # « ajoute les tarifs de la concurrence dans la conclusion »: written into that block
                out.update(target=inside, component=comp.name)
                return out
            out.update(action="add", component=comp.name, after=_after(w, doc))
            return out
        if _CONVERT.search(w) and _target(w, doc, pointed):
            out.update(action="component", component=comp.name, target=_target(w, doc, pointed))
            return out
    style: dict = {}
    m = dsl.named_preset(w) or patch._THEME_NAME.search(w)
    if m and _STYLE_WORD.search(w):
        style["base"] = dsl.theme_of(m.group(1)) or ""
        if not style["base"]:
            style.pop("base")
    if found["hex"] and _ELEMENT.search(w) and not _SCOPE.search(w):
        # « mets le titre en vert », « le bouton en #E11D48 »: one element's colour, written by the model (its
        # patch), not the brand's accent on everything
        out["target"] = _target(w, doc, pointed) if kind in ("deck", "doc") else ""
        return out
    if found["hex"]:
        style["accent"] = found["hex"][0]
        if style.get("base") and m and m.group(1).lower() in ("bleu", "vert", "noir", "orange", "blue", "green"):
            style.pop("base")  # « en vert » names a colour, not the « forest » theme, when it is a colour named
    if found["fonts"]:
        style["font"] = found["fonts"][0]
    elif found["unknown_fonts"]:
        style["font"] = found["unknown_fonts"][0][1]
    if _AIRY.search(w):
        style["density"] = "airy"
    elif _COMPACT.search(w):
        style["density"] = "compact"
    named = _target(w, doc, None) if kind in ("deck", "doc") else ""
    if (set(style) == {"density"} or not style and _STYLE_WORD.search(w)) and named and not _WHOLE.search(w):
        # « rends la conclusion plus compacte », « change le thème de l'intro : parle d'avenir »: that block's
        # content (the tokens hold the whole deliverable's look, never one block's)
        out["target"] = named
        return out
    if not style and re.search(r"\b(?:th[èe]me|theme)\s+(?:de la|du|de l['’]|des|of the|of)\s", w, re.I):
        out["target"] = named  # « change the theme of the intro to sustainability »: its subject, not its look
        return out
    if style.get("density") and not set(style) - {"density"} and _TRIM.search(w):
        out["target"] = named  # « plus épuré en supprimant les répétitions »: a rewrite, not the spacing
        return out
    if style or (_STYLE_WORD.search(w) and (_BRAND_ASK.search(w) or re.search(
            r"\b(?:change|autre|another|different|nouveau|nouvelle|new)\b", w, re.I))):  # fmt: skip
        out.update(action="restyle", target="all", style=style)
        return out
    if kind in ("deck", "doc"):  # a free edit: the block it names, for the model's patch (or today's operations)
        out["target"] = _target(w, doc, pointed)
        if out["target"] and patch._DELETE.search(w) and not patch._IMAGE_WORD.search(w):
            out["action"] = "delete"
    return out


def _after(words: str, doc: dict) -> str:
    m = re.search(r"\b(?:apr[èe]s|after)\b(.{0,60})", words or "", re.I)
    if m:
        ids = patch.refs(m.group(1), doc) or ([_target(m.group(1), doc, None)] if _target(m.group(1), doc, None) else [])
        if ids:
            return ids[0]
    return "end"


# ------------------------------------------------------------------ the model call


@dataclass
class Decided:
    intent: dict
    source: str = "rules"  # model | rules | fallback
    notes: list = field(default_factory=list)
    meta: dict = field(default_factory=dict)


def decide(llm, tok, words: str, doc: dict, *, lang: str = "fr", mode: str = "hybrid", structured: str = "",
           pointed: str | None = None, budget: float = BUDGET_S) -> Decided:  # fmt: skip
    """One EditIntent call. Never raises: no model, an error or an invalid answer gives the rules' intent."""
    base = rules(words, doc, pointed)
    meta: dict = {"mode": mode, "hint": base["action"]}
    if mode == "rules" or llm is None or tok is None:
        return Decided(base, "rules", meta=meta)
    from birds.harness.router import parse_raw, structured_extra
    from birds.render import prompt as render_prompt

    p = render_prompt(tok, messages(words, doc, lang), [], False)
    if not structured:
        p += PREFIX
    extra = {"temperature": 0, **structured_extra(structured, schema(doc))}
    t0 = time.monotonic()
    try:
        out = llm.generate(p, MAX_TOKENS, STOP, deadline=t0 + budget, extra=extra)
    except Exception as e:  # noqa: BLE001 - an endpoint error: the rules then
        meta.update({"fallback": getattr(e, "kind", type(e).__name__), "seconds": round(time.monotonic() - t0, 3)})
        return Decided(base, "fallback", meta=meta)
    meta["seconds"] = round(time.monotonic() - t0, 3)
    try:
        obj = parse_raw(out.get("text") or "", "" if structured else PREFIX)
    except ValueError:
        meta["fallback"] = "invalid_json"
        return Decided(base, "fallback", meta=meta)
    got, notes = check(obj, doc, words)
    if got is None:
        meta["fallback"] = "invalid_intent"
        return Decided(base, "fallback", meta=meta)
    if got["action"] in ("relayout", "component", "rename", "delete", "move") and not got["target"]:
        got["target"] = _target(words, doc, pointed)  # the model's action, the words' block when it gave none
    return Decided(got, "model", notes, meta)


# ------------------------------------------------------------------ the executor: code does the change


@dataclass
class Result:
    ops: list[dict] = field(default_factory=list)
    notes: list[dict] = field(default_factory=list)  # « Ajustements automatiques » (FR/EN)
    label: str = ""
    chips: list[dict] = field(default_factory=list)
    said: str = ""
    hint: str = ""  # for ``other`` / ``add`` written by the model: one line of guidance appended to its prompt
    applied: bool = False


_NEAR = {
    "columns": ("image-left", "image-right", "bullets", "compare"), "bullets": ("columns", "statement"),
    "versus": ("compare", "columns", "bullets"), "compare": ("versus", "columns", "bullets"),
    "image-left": ("image-right", "image-full"), "image-right": ("image-left", "image-full"),
    "image-full": ("image-left", "image-right"), "kpis": ("figure", "bullets"), "figure": ("kpis", "statement"),
    "steps": ("cards", "timeline", "bullets"), "cards": ("steps", "bullets"), "timeline": ("steps", "cards"),
    "chart": ("table",), "table": ("chart",), "statement": ("section", "bullets"), "section": ("statement",),
    "agenda": ("bullets", "columns"), "closing": ("section", "statement"), "quote": ("statement",),
}  # fmt: skip
LAYOUT_LABEL = {
    "columns": ("deux colonnes", "two columns"), "bullets": ("liste", "list"), "image-left": ("image à gauche",
    "picture on the left"), "image-right": ("image à droite", "picture on the right"), "image-full": ("image plein "
    "cadre", "full-bleed picture"), "compare": ("comparaison", "comparison"), "versus": ("face-à-face", "versus"),
    "steps": ("étapes", "steps"), "cards": ("cartes", "cards"), "timeline": ("frise", "timeline"),
    "kpis": ("indicateurs", "KPIs"), "figure": ("chiffre clé", "key figure"), "statement": ("message", "statement"),
    "section": ("intercalaire", "divider"), "flow": ("une colonne", "one column"), "chart": ("graphique", "chart"),
    "table": ("tableau", "table"), "quote": ("citation", "quote"), "agenda": ("sommaire", "agenda"),
    "closing": ("conclusion", "closing"),
}  # fmt: skip


def _ll(name: str, en: bool) -> str:
    return LAYOUT_LABEL.get(name, (name, name))[1 if en else 0]


def _unit(doc: dict, en: bool) -> str:
    return ("slide" if en else "diapo") if doc.get("kind") == "deck" else ("section" if en else "section")


def _num(doc: dict, bid: str) -> int:
    """The number the person sees on the block (``patch.shown_no``): what « la diapo 3 » says and reads back."""
    return patch.shown_no(doc, patch._index(doc, bid))


def apply(it: dict, doc: dict, words: str, lang: str = "fr") -> Result:
    """The intent made into operations on ``doc`` (nothing is changed here: ``patch.apply_all`` applies them)."""
    en = lang == "en"
    r = Result()
    act = it.get("action")
    kind = doc.get("kind") or "deck"
    if act == "restyle":
        r = _restyle(it, doc, words, en, r)
        if kind == "code" and r.ops:
            style = next((o["tokens"] for o in r.ops if o["op"] == "style"), None)
            code = site_restyle(doc, style) if style else None
            r.ops = [{"op": "style", "tokens": style}, {"op": "code", "code": code}] if code else []
            r.applied = bool(r.ops)
            r.chips = [c for c in r.chips if "site" not in c["prompt"]]
            if style and (style.get("font_head") or style.get("font_body")):
                r.notes.append({"fr": "la police s'affiche sur les ordinateurs qui l'ont ; sinon la police du kit",
                                "en": "the font shows where it is installed; the kit's font otherwise"})  # fmt: skip
        return r
    if kind == "code":
        return r  # a page: the model's code patch (with the kit's pattern when one fits, see ``site_hint``)
    blocks = doc.get("blocks") or []
    bid = it.get("target") if it.get("target") in {b["id"] for b in blocks} else ""
    if act == "relayout" and bid and it.get("layout"):
        return _relayout(doc, bid, it["layout"], en, r)
    if act == "component" and bid and it.get("component"):
        return _convert(doc, bid, components.BY_NAME[it["component"]], en, r, words)
    if act == "add" and it.get("component"):
        return _add(doc, components.BY_NAME[it["component"]], it.get("after") or "end", words, en, r)
    if act == "delete" and bid:
        r.ops = [{"op": "delete", "id": bid}]
    elif act == "move" and bid and it.get("after"):
        r.ops = [{"op": "move", "id": bid, "after": it["after"]}]
    elif act == "rename" and bid and it.get("what") and patch._fold(it["what"]).strip() in patch._fold(words or ""):
        # the new title is the person's words (« renomme la diapo 3 en Bilan »), never the model's paraphrase
        r.ops = [{"op": "retitle", "id": bid, "title": it["what"][:120]}]
    r.applied = bool(r.ops)
    return r


def _restyle(it: dict, doc: dict, words: str, en: bool, r: Result) -> Result:
    found = brand.extract(words)
    style = dict(it.get("style") or {})
    toks: dict = {}
    names = {hx: w for w, hx in found["named"]}
    if style.get("accent"):
        toks["accent"] = style["accent"]
        rest = [h for h in found["hex"] if h != style["accent"]]
        if rest:
            toks["accent2"] = rest[0]  # the second colour the words name
    font = style.get("font")
    if font:
        key = "font_head" if _HEAD_ONLY.search(words or "") and not re.search(r"\b(?:texte|text|corps|body|tout|"
                                                                           r"all)\b", words or "", re.I) else ""
        if key:
            toks["font_head"] = font
        else:
            toks["font_head"] = toks["font_body"] = font
        for name, near in found["unknown_fonts"]:
            if near == font:
                r.notes.append(brand.font_note(name, near))
    if style.get("density"):
        toks["density"] = style["density"]
    ops: list[dict] = []
    if style.get("base") and style["base"] != doc.get("theme"):
        ops.append({"op": "theme", "theme": style["base"]})
    if toks:
        ops.append({"op": "style", "tokens": toks})
        pal, repairs = tokens.of_doc({**doc, "theme": style.get("base") or doc.get("theme"),
                                      "tokens": tokens.merge(doc, toks)})  # fmt: skip
        r.notes += repairs
    r.ops = ops
    r.applied = bool(ops)
    if not ops:
        if not _BRAND_ASK.search(words or "") and _STYLE_WORD.search(words or ""):
            # « change le design »: which style is the person's choice (the theme no longer cycles on its own)
            from birds.harness.office import THEME_NAMES

            r.said = ("Which style would you like? Pick a theme, or give your colours and I apply them." if en else
                      "Quel style préférez-vous ? Choisissez un thème, ou donnez vos couleurs et je les applique.")
            others = [t for t in ("modern", "night", "warm", "forest", "corporate") if t != doc.get("theme")][:2]
            r.chips = [_chip((f"{THEME_NAMES[t]['en']} theme" if en else f"Thème {THEME_NAMES[t]['fr']}"),
                             (f"Use the {THEME_NAMES[t]['en']} theme" if en else
                              f"Passe au thème {THEME_NAMES[t]['fr']}")) for t in others]  # fmt: skip
            r.chips.append(_fill_colours(en))
            return r
        if _BRAND_ASK.search(words or "") or _STYLE_WORD.search(words or ""):
            r.said = ("Which colours should I use? Give them as codes (e.g. #1E3A8A) or by name (navy, gold…): I "
                      "apply only the colours you name." if en else "Quelles couleurs dois-je appliquer ? Indiquez-les "
                      "en code (ex. #1E3A8A) ou par leur nom (bleu marine, or…) : je n'applique que les couleurs que "
                      "vous citez.")  # fmt: skip
            r.chips = [_fill_colours(en)]
        return r
    shown = {**toks, "font": font}
    lab = tokens.label(shown, names, "en" if en else "fr")
    if style.get("base"):
        from birds.harness.office import THEME_NAMES

        tn = THEME_NAMES.get(style["base"], {}).get("en" if en else "fr", style["base"])
        lab = (f"{tn} theme" if en else f"Thème {tn}") + (" · " + lab if lab else "")
    r.label = lab
    r.said = (lab + ".") if lab else ("Style updated." if en else "Style mis à jour.")
    colours = any(k in toks for k in ("accent", "accent2"))
    r.chips = [_chip(("Back to the previous colours" if en else "Revenir aux couleurs d'avant") if colours else
                     ("Undo" if en else "Annuler"), "Undo the last change" if en else
                     "Annule la dernière modification")]  # fmt: skip
    if "font_body" not in toks:
        r.chips.append(_chip("Change the heading font" if en else "Changer la police des titres",
                             "Use Source Serif 4 for the headings" if en else "Mets les titres en Source Serif 4"))
    if toks.get("density") != "airy":
        # (« Appliquer aussi au site » was offered here: with the deck open it rewrote the deck, no site was made)
        r.chips.append(_chip("Airier layout" if en else "Mise en page plus aérée",
                             "Make the layout airier" if en else "Rends la mise en page plus aérée"))  # fmt: skip
    r.chips = r.chips[:3]
    return r


def _relayout(doc: dict, bid: str, name: str, en: bool, r: Result) -> Result:
    b = doc["blocks"][patch._index(doc, bid)]
    n = _num(doc, bid)  # « la diapo 3 » is the third slide shown, the cover being slide 1 (patch.refs)
    unit = _unit(doc, en)
    if doc.get("kind") == "doc":
        if name == "sidebar":
            r.notes.append({"fr": "la mise en page « encadré latéral » arrive bientôt : section laissée sur une colonne",
                            "en": "the sidebar layout is coming soon: section kept on one column"})  # fmt: skip
            return r
        if name == "columns" and len(b.get("parts") or []) < 2 and not any(
                len(p.get("text") or "") > 300 or len(p.get("items") or []) >= 4 for p in b.get("parts") or []):  # fmt: skip
            r.notes.append({"fr": "section trop courte pour deux colonnes : laissée telle quelle",
                            "en": "section too short for two columns: left as it is"})  # fmt: skip
            r.chips = [_chip("Expand this section" if en else "Développer cette section",
                             f"Expand section {n}" if en else f"Développe la section {n}")]  # fmt: skip
            return r
        r.ops = [{"op": "layout", "id": bid, "layout": name}]
        r.applied = True
        title = str(b.get("title") or "").strip()[:40]
        named = (f" “{title}”" if en else f" « {title} »") if title else ""
        r.label = (f"Layout: section {n}{named} in {_ll(name, True)}" if en
                   else f"Mise en page : section {n}{named} en {_ll(name, False)}")  # fmt: skip
        r.said = r.label + "."
        other = "flow" if name == "columns" else "columns"
        r.chips = [_chip(f"Back to {_ll(other, True)}" if en else f"Repasser en {_ll(other, False)}",
                         f"Put section {n} in {_ll(other, True)}" if en else f"Mets la section {n} en {_ll(other, False)}")]
        return r
    if layouts.fits(b, name):
        r.ops = [{"op": "layout", "id": bid, "layout": name}]
        r.applied = True
        r.label = (f"Layout: {unit} {n} in {_ll(name, True)}" if en
                   else f"Mise en page : {unit} {n} en {_ll(name, False)}")  # fmt: skip
        r.said = r.label + "."
        alts = [x for x in layouts.compatible(b) if x != name][:2]
        r.chips = [_chip(_ll(x, en).capitalize(), (f"Put slide {n} as {_ll(x, True)}" if en else
                                                   f"Mets la diapo {n} en {_ll(x, False)}")) for x in alts]  # fmt: skip
        return r
    # refused: the nearest layout that fits, and the change that would allow the asked one (never a silent refusal)
    fit = [x for x in _NEAR.get(name, ()) if layouts.fits(b, x)] or layouts.compatible(b)
    has_img = any(p.get("t") == "image" for p in b.get("parts") or [])
    if fit:
        alt = fit[0]
        r.ops = [{"op": "layout", "id": bid, "layout": alt}]
        r.applied = True
        r.label = (f"Layout: {unit} {n} in {_ll(alt, True)}" if en else f"Mise en page : {unit} {n} en {_ll(alt, False)}")
    img_blocks = has_img and name in ("columns", "bullets", "compare", "versus")
    why_fr = "l'image prend la place de la deuxième colonne" if img_blocks else "son contenu ne s'y prête pas"
    why_en = "the picture takes the room of the second column" if img_blocks else "its content does not suit it"
    why = why_en if en else why_fr
    r.notes.append({"fr": f"{_ll(name, False)} impossible pour la diapo {n} : {why_fr}"
                          + (f" ; {_ll(fit[0], False)} à la place" if fit else ""),
                    "en": f"{_ll(name, True)} not possible for slide {n}: {why_en}"
                          + (f"; {_ll(fit[0], True)} instead" if fit else "")})  # fmt: skip
    r.said = (f"Slide {n} can't take {_ll(name, True)} as it is ({why})" if en else
              f"La diapo {n} ne peut pas passer en {_ll(name, False)} telle quelle ({why})")  # fmt: skip
    r.said += (f": I used {_ll(fit[0], True)} instead." if en else f" : je l'ai mise en {_ll(fit[0], False)} à la "
               "place.") if fit else "."  # fmt: skip
    if has_img and name in ("columns", "bullets", "compare", "versus"):
        r.chips.append(_chip("Remove the picture to use two columns" if en else
                             "Retirer l'image pour passer en deux colonnes",
                             f"Remove the picture from slide {n} then put slide {n} in two columns" if en else
                             f"Retire l'image de la diapo {n} puis mets la diapo {n} en deux colonnes"))  # fmt: skip
    for x in fit[1:3]:
        r.chips.append(_chip(_ll(x, en).capitalize(), f"Put slide {n} as {_ll(x, True)}" if en else
                             f"Mets la diapo {n} en {_ll(x, False)}"))  # fmt: skip
    r.chips = r.chips[:3]
    return r


def _items(b: dict) -> list[dict]:
    return layouts.items_of(b)


def _convert(doc: dict, bid: str, c: components.Component, en: bool, r: Result, words: str) -> Result:
    b = doc["blocks"][patch._index(doc, bid)]
    items = _items(b)
    n = _num(doc, bid)
    keep = [p for p in b.get("parts") or [] if p.get("t") == "image"]
    part = None
    if c.part in ("timeline",) and items:
        part = {"t": "timeline", "items": [{"when": x["title"][:40], "what": x["text"] or x["title"]} for x in items]}
    elif c.part in ("steps", "cards") and items:
        part = {"t": c.part, "items": items[:8]}
    elif c.part == "list" and items:
        part = {"t": "list", "items": [f"{x['title']} : {x['text']}".strip(" :") for x in items], "ordered": False}
    elif c.part == "table" and items:
        head = ["Item", "Detail"] if en else ["Élément", "Détail"]
        part = {"t": "table", "rows": [head, *[[x["title"], x["text"]] for x in items]]}
    elif c.part == "kpi":
        got = [k for k in (dsl.kpi_item(f"{x['title']} : {x['text']}" if x["text"] else x["title"]) for x in items)
               if k and k.get("value")]  # fmt: skip
        if got:
            part = {"t": "kpi", "items": got[:6]}
        else:
            part = components.placeholder_part(c, "en" if en else "fr")
            r.chips.append(_chip("Give the figures" if en else "Indiquez les chiffres",
                                 f"The figures of section {n}: " if en else f"Les chiffres de la section {n} : ",
                                 fill=True))  # fmt: skip
    elif c.part == "compare" and items and len(items) >= 2:
        half = (len(items) + 1) // 2
        part = {"t": "compare", "columns": [{"title": items[0]["title"], "items": [x["text"] or x["title"] for x in
                                                                                   items[1:half]] or [""]},
                                            {"title": items[half]["title"], "items": [x["text"] or x["title"] for x in
                                                                                      items[half + 1:]] or [""]}]}
    if part is None:
        r.hint = f"::: {c.part}"
        return r  # nothing to convert from (no items): the model rewrites the block in that component
    nb = {"id": bid, "title": b.get("title") or "", "parts": [part, *keep][: dsl.MAX_PARTS], "notes": b.get("notes", "")}
    r.ops = [{"op": "replace", "id": bid, "block": nb}]
    r.applied = True
    lab = c.label.get("en" if en else "fr", c.name)
    r.label = (f"{_unit(doc, True).capitalize()} {n} as a {lab}" if en else f"{_unit(doc, False).capitalize()} {n} en {lab}")
    r.said = r.label + "."
    if c.part != c.name:
        r.notes.append(components.note(c, lab))
    r.chips = [_chip("Undo" if en else "Annuler", "Undo the last change" if en else "Annule la dernière modification")]
    return r


def _add(doc: dict, c: components.Component, after: str, words: str, en: bool, r: Result) -> Result:
    from . import figures

    lab = c.label.get("en" if en else "fr", c.name)
    # « une jauge du taux de remplissage »: the block is titled with what it shows, not « Jauge »
    subj = components.subject_of(words, c)
    if c.layout == "columns":
        return r
    if not c.needs_data or c.name in components.GENERIC:
        # the content is written by the model (« un tableau des actions », « une frise du projet »), in that component
        r.hint = (f"Write the new block as `::: {c.part}`." if en else f"Écris le nouveau bloc en `::: {c.part}`.")
        return r
    got = figures.pairs(words)
    if len(got) >= 2 and c.part in ("kpi", "table"):
        if c.part == "kpi":
            part = {"t": "kpi", "items": [{"value": dsl._fmt(v) + (f" {u}" if u else ""), "label": label, "delta": ""}
                                          for label, v, u in got[:6]]}  # fmt: skip
        else:
            part = {"t": "table", "rows": [["", ""], *[[label, dsl._fmt(v) + (f" {u}" if u else "")]
                                                      for label, v, u in got[:12]]]}  # fmt: skip
    else:
        part = components.placeholder_part(c, "en" if en else "fr", subj[:1].upper() + subj[1:])
        # a chip that WRITES the start of the message, the person completes it with their own prices or figures:
        # a sent example (« Mes tarifs : Essentiel 9 € … ») would have been filled in as theirs (nothing invented)
        ask = {"pricing": ("Give your prices", "My prices: ", "Indiquez vos tarifs", "Mes tarifs : ")}.get(
            c.name, ("Give the figures", "The figures: ", "Indiquez les chiffres", "Les chiffres : "))  # fmt: skip
        r.chips.append(_chip(ask[0] if en else ask[2], ask[1] if en else ask[3], fill=True))
        r.notes.append({"fr": f"{lab} : aucun chiffre fourni, cases « [à compléter] »",
                        "en": f"{lab}: no figures given, cells “[to be completed]”"})  # fmt: skip
    title = (subj or lab)[:1].upper() + (subj or lab)[1:]
    r.ops = [{"op": "insert", "after": after or "end", "block": {"id": "", "title": title, "parts": [part], "notes": ""}}]
    r.applied = True
    r.label = f"“{title}” block added" if en else f"Bloc « {title} » ajouté"
    r.said = r.label + "."
    r.chips = r.chips[:1] + [_chip("Undo" if en else "Annuler",
                                   "Undo the last change" if en else "Annule la dernière modification")]
    return r


_LINK_TOKENS = '<link rel="stylesheet" href="tokens.css">'

_SITE_COLOR = r"(?:" + "|".join(rx for rx, _ in brand.NAMED) + r"|#[\da-f]{3}(?:[\da-f]{3})?)"
_SITE_FEEDBACK = re.compile(
    r"(?:(?:non|no)[,!. ]+)?(?:(?:ce |c'|le site |la page )(?:n')?est (?:toujours |encore )?pas (?:en )?|"
    r"(?:it|this|the (?:site|page|website)) (?:still )?is(?:n't| not) |it's (?:still )?not |still not )"
    + _SITE_COLOR + r"[.! ]*", re.I,
)
_SITE_WISH = re.compile(
    r"^(?:je (?:veux|voudrais|souhaite)|j'aimerais|i (?:want|would like)|i'd like|make|mets?)\b", re.I,
)
_SITE = re.compile(r"\b(?:le|mon|ce|la|ma|cette|notre|the|my|our|this) (?:(?:whole|entire) )?"
                   r"(?:(?:mini-?)?site|page|website)\b", re.I)
NEW_SITE = re.compile(r"\b(?:un nouveau|une nouvelle|a new|another)\s+(?:mini[- ]?)?(?:site|page|website)\b", re.I)
_HUE = re.compile(rf"(?<!\w){_SITE_COLOR}(?!\w)", re.I)


def site_request(words: str) -> bool:
    """Explicit requests and corrections without an edit verb, only while a web page is open."""
    w = " ".join(words.replace("’", "'").split())
    return bool(_SITE_FEEDBACK.fullmatch(w) or (
        _SITE_WISH.match(w) and _SITE.search(w) and not NEW_SITE.search(w)
        and (re.search(r"\b(?:couleurs?|colou?rs?|palette|police|font)\b", w, re.I)
             or re.search(rf"\b(?:site|page|website) (?:to be |soit |en )?{_SITE_COLOR}\b", w, re.I))
    ))


def _kit_palette(words: str, files: list[dict]) -> bool:
    """Fast path for a simple accent change on an unmodified Bird kit. Uncertain CSS needs an editor."""
    from . import codekit

    rest = _HUE.sub(" ", words.casefold().replace("’", "'"))
    if not set(re.findall(r"\w+", rest)) <= {
        "passe", "mets", "met", "change", "utilise", "la", "le", "en", "au", "de", "du", "mon", "couleur",
        "principale", "site", "page", "palette", "accent", "make", "the", "main", "colour", "color", "s",
        "website", "use", "primary", "to", "set", "switch", "please", "stp",
    }:
        return False
    html = [f["text"] for f in files if f["lang"] == "html"]
    css = {f["name"]: f["text"] for f in files if f["lang"] == "css"}
    if len(html) != 1 or css.pop("kit.css", "") != codekit.kit_css() or "tokens.css" in css:
        return False
    if '<link rel="stylesheet" href="kit.css">' not in html[0] or not codekit._KIT_USED.search(html[0]):
        return False
    return not re.search(r"<style\b|--accent\s*:|\b(?:color|background(?:-color)?)\s*:",
                         "\n".join([html[0], *css.values()]), re.I)


SITE_STYLE = {
    "fr": "Traite toute la demande dans le projet existant, y compris les images et les textes demandés. "
          "Lis les styles réellement chargés et modifie les règles qui déterminent le rendu. Un changement de "
          "tokens.css seul ne prouve rien. Vérifie le résultat visible à 360 et 1280 px si possible et précise "
          "ce qui manque ou n’a pas été vérifié.",
    "en": "Handle the entire request in the existing project, including any requested images and text. "
          "Inspect the loaded styles and edit the rules that actually control rendering. A change to tokens.css "
          "alone proves nothing. Check the visible result at 360 and 1280 px when possible and state what is "
          "missing or unverified.",
}


# an element of class « art » (the kit's illustrations) with its own --tone in its style attribute
_ART_TONE = re.compile(r'(<[a-z]+\b[^>]*\bclass="[^"]*\bart\b[^"]*"[^>]*?)\s+style="(\s*--tone\s*:\s*#[0-9a-fA-F]{3,8}\s*;?)'
                       r'([^"]*)"', re.I)


def site_restyle(doc: dict, toks: dict) -> dict | None:
    """A page's ``code`` after a restyle: only ``tokens.css`` is written (the kit's variables from the palette, with
    its dark-mode block), linked right after kit.css (or first) in every HTML file. No other file changes. None when
    the document is not a page."""
    from . import code as codefiles

    if doc.get("kind") != "code":
        return None
    files = codefiles.files_of(doc)
    if not any(f.get("lang") == "html" for f in files):
        return None
    pal, _ = tokens.of_doc({**doc, "tokens": tokens.merge(doc, toks)})
    css = tokens.kit_css(pal)
    out = [dict(f) for f in files if f.get("name") != "tokens.css"]
    for f in out:
        if f.get("lang") != "html":
            continue
        # an illustration tinted in the old colour (« <div class="art" style="--tone:#3047c9"> ») follows the new
        # accent: kit.css draws it in var(--accent) when it has no tone of its own (audit 03/12/2026)
        f["text"] = html = _ART_TONE.sub(
            lambda m: m.group(1) + (f' style="{m.group(3).strip()}"' if m.group(3).strip(" ;") else ""), f["text"])
        if "tokens.css" in html:
            continue
        m = re.search(r"<link\b[^>]*href=[\"']?kit\.css[^>]*>", html, re.I)
        if m:
            html = html[: m.end()] + "\n" + _LINK_TOKENS + html[m.end():]
        else:
            m = re.search(r"<link\b[^>]*rel=[\"']?stylesheet[^>]*>|<style\b|</head\s*>", html, re.I)
            at = m.start() if m else 0
            html = html[:at] + _LINK_TOKENS + "\n" + html[at:]
        f["text"] = html
    kit_at = next((i for i, f in enumerate(out) if f.get("name") == "kit.css"), 0)
    out.insert(kit_at + 1, {"name": "tokens.css", "lang": "css", "text": css})
    return codefiles.make_code(out, (doc.get("code") or {}).get("entry"))


def site_hint(words: str, doc: dict, lang: str = "fr") -> str:
    """« ajoute une section tarifs » on a kit page: the kit's own pattern for it (codekit/patterns.py) and the kit's
    variable names, appended to the code patch prompt, so the new section looks like the rest of the page."""
    from . import codekit

    c = components.mentioned(words, "site")
    if c is None:
        return ""
    name = c.pattern or _SITE_PATTERN.get(c.name, c.name)
    p = codekit.PATTERNS.get(name)
    if not p:
        return ""
    lg = "en" if lang == "en" else "fr"
    head = (f"[Kit component {name}] {p[lg]}: start from it, keep the kit's classes and variables (var(--accent), "
            "var(--surface), var(--radius)); a price or a figure not given stays « [to be completed] »." if lg == "en"
            else f"[Composant du kit {name}] {p[lg]} : pars de lui, garde les classes et les variables du kit "
            "(var(--accent), var(--surface), var(--radius)) ; un prix ou un chiffre non donné reste « [à compléter] ».")
    return f"{head}\n```html\n{blank_figures(p['code'].rstrip(), lg)}\n```"


_FIG_TEXT = re.compile(r"[−+-]?\d[\d\u202f\u00a0 .,]*(?:\s?(?:k€|M€|€|%|\$|£|M\b|k\b))?")


def blank_figures(code: str, lang: str = "fr") -> str:
    """A kit pattern shown to the model with its sample figures blanked (« 9 € », « ▲ 8,9 % », « 2019 », the rows
    of a sample table): a 4B model copies a pattern's numbers into the person's page, so the pattern it starts from
    holds « [à compléter] » where a price, a figure or a date goes (CLAUDE.md: nothing invented)."""
    blank = "[to be completed]" if lang == "en" else "[à compléter]"
    out = re.sub(r"\b(data-month|datetime|value)=\"[^\"]*\d[^\"]*\"", r'\1=""', code)
    out = re.sub(r"(\bconst\s+ROWS\s*=\s*)\[.*?\];", r"\1[]; // " + ("the rows the person gives" if lang == "en"
                 else "les lignes que la personne donne"), out, flags=re.S)  # fmt: skip

    def text(m: re.Match) -> str:
        return ">" + _FIG_TEXT.sub(blank, m.group(1)) + "<"

    parts = re.split(r"(<script\b.*?</script>)", out, flags=re.S | re.I)
    return "".join(x if x.lower().startswith("<script") else re.sub(r">([^<]*\d[^<]*)<", text, x) for x in parts)


_SITE_PATTERN = {"faq": "accordion", "team": "cards", "gallery": "cards", "gauge": "kpis", "kpi": "kpis",
                 "steps": "timeline", "compare": "data-table", "table": "data-table"}  # fmt: skip


def _chip(label: str, prompt: str, fill: bool = False) -> dict:
    """A next step. ``fill``: the chip writes the start of a message the person completes (their colours, prices,
    figures) instead of sending it: a chip never sends a value the person did not give."""
    out = {"label": label[:60], "prompt": prompt[:200]}
    if fill:
        out["kind"] = "fill"
    return out


def _fill_colours(en: bool) -> dict:
    return _chip("Give your colours (e.g. #1E3A8A)" if en else "Indiquez vos couleurs (ex. #1E3A8A)",
                 "My colours: " if en else "Mes couleurs : ", fill=True)


# ------------------------------------------------------------------ compound asks and the whole turn

_SPLIT = re.compile(r"\s*(?:;|\bpuis\b|\bthen\b|(?:,\s*(?:et\s+|and\s+)?|\s(?:et|and)\s+)(?=(?:re)?(?:mets?|"
                    r"passe|ajoute|rajoute|change|transforme|retire|enl[èe]ve|supprime|put|add|change|turn|remove|"
                    r"make|use|utilise|applique|[ée]change|intervertis|duplique|d[ée]place|renomme|swap|duplicate|move|delete|"
                    r"rename)\b))\s*", re.I)  # fmt: skip


# the operations of a code step that the model's edit turn (turn.PATCH: @delete, @move, @title) writes as well
_MODEL_OPS = ("delete", "move", "retitle")
_ALL_STEPS = {
    "fr": "La demande contient plusieurs changements : écris une opération pour CHACUN (aucun n'est déjà fait), "
          "dans l'ordre demandé.",
    "en": "The request holds several changes: write one operation for EACH of them (none is done yet), in the "
          "order asked.",
}


def steps(words: str) -> list[str]:
    """« violet #6D28D9, mets la diapo 3 en deux colonnes et ajoute une jauge » -> three steps (at most 3). A colour
    list (« violet et or ») stays one step: only a new verb starts a step."""
    parts = [p.strip(" ,.") for p in _SPLIT.split(words or "") if p and p.strip(" ,.")]
    if len(parts) <= 1:
        return [str(words or "").strip()]
    merged: list[str] = []
    for p in parts:
        if merged and len(p.split()) <= 2:
            merged[-1] += " et " + p  # « violet, or » was a list, not a step
        else:
            merged.append(p)
    return merged[:MAX_STEPS]


@dataclass
class Edit:
    """A design edit planned for this turn: the operations of every step, what the version and the chat say."""

    ops: list[dict]
    label: str
    said: str
    notes: list[dict]
    chips: list[dict]
    intents: list[dict]
    hint: str = ""
    source: str = "rules"
    site_restyle: bool = False


def plan(words: str, doc: dict, lang: str = "fr", pointed: str | None = None, decide_fn=None, *,
         project: bool = False) -> Edit | None:
    """The design edit of ``words`` on ``doc``: each step decided (``decide_fn(words, doc)`` -> Decided, else the
    rules) and executed in code. None when no step could be done by code (the model's PATCH then, as before)."""
    en = lang == "en"
    site = False
    if doc.get("kind") == "code":
        from . import code, codemedia

        files = code.files_of(doc)
        site = any(f.get("lang") == "html" for f in files) and (project or not _kit_palette(words, files))
        if site and (site_request(words) or brand.extract(words)["hex"]
                     or _STYLE_WORD.search(words) and (codemedia.edit_hint(words) or len(steps(words)) > 1)):
            # Keep the whole request in one project turn, before a short classifier can drop a second goal.
            return Edit([], "", "", [], [], [], SITE_STYLE["en" if en else "fr"], site_restyle=True)
    cur = doc
    ops: list[dict] = []
    labels, said, notes, chips, intents, hints = [], [], [], [], [], []
    undone: list[str] = []  # the steps code could not do (``other``: the model writes them)
    source = "rules"
    last_target = pointed
    for k, step in enumerate(steps(words)):
        # each step read on the deliverable AS SHOWN (« supprime la diapo 2 et mets la diapo 3 en deux colonnes »:
        # « diapo 3 » is the third the person sees, not the third once slide 2 is gone); ids stay stable
        d = decide_fn(step, doc) if decide_fn else Decided(rules(step, doc, last_target))
        it = d.intent
        if not it.get("target") and last_target and it.get("action") in ("relayout", "component", "rename"):
            it["target"] = last_target
        source = d.source if k == 0 else source
        intents.append(it)
        if site and it.get("action") == "restyle" and it.get("style"):
            return Edit([], "", "", [], [], intents, SITE_STYLE["en" if en else "fr"], source, site_restyle=True)
        r = apply(it, cur, step, lang)
        notes += d.notes + r.notes
        if not r.applied:
            direct = patch.direct_ops(step, doc, last_target) if cur.get("kind") in ("deck", "doc") else None
            if direct and any(o.get("id") and patch._index(cur, o["id"]) < 0 for o in direct[0]):
                direct = None  # a block an earlier step removed
            if direct:  # « retire l'image de la diapo 3 » inside a compound ask: today's direct operations
                r.ops, r.applied = direct[0], True
                from .turn import direct_plan

                dp = direct_plan(cur.get("kind") or "deck", "a", cur, 1, direct[0], direct[1], lang)
                r.label, r.said = dp.label, dp.said
        if not r.applied:
            if r.hint:
                hints.append(r.hint)
            if r.said and not ops:  # « mets les couleurs de ma marque » with none named: ask, change nothing
                return Edit([], "", r.said, notes, r.chips, intents, source=source)
            if r.notes and r.chips and not ops:  # a layout the section cannot take: said, never a silent no-op
                said_no = "; ".join(n["en" if en else "fr"] for n in r.notes)
                return Edit([], "", said_no[:1].upper() + said_no[1:] + ".", notes, r.chips, intents, source=source)
            undone.append(step)
            continue
        if not r.label and r.ops and r.ops[0].get("op") in ("delete", "move", "retitle"):
            from .turn import direct_plan

            dp = direct_plan(cur.get("kind") or "deck", "a", cur, 1, r.ops, r.ops[0]["op"], lang)
            r.label, r.said = dp.label, dp.said  # « Diapositive 2 « B » supprimée », never an empty label
        ops += r.ops
        cur = patch.apply_all(cur, r.ops)[0]
        last_target = it.get("target") or last_target
        if r.label:
            labels.append(r.label)
        said.append(r.said or r.label)
        for c in r.chips:
            if c not in chips:
                chips.append(c)
    if not ops:
        return Edit([], "", "", notes, [], intents, " ".join(hints), source) if hints else None
    if undone and all(o.get("op") in _MODEL_OPS for o in ops):
        # a compound ask with a step only the model can write (« supprime la dernière diapo et mets le tableau à
        # jour avec 3 lignes de plus »): before 11/12/2026 the code's step was applied and the other one dropped
        # without a word (live, Bird 35B: 1 change of 2 made, the answer said « supprimée » only). The steps code did
        # here are ones the model's own edit turn writes too (@delete, @move, @title): the WHOLE request goes to it,
        # in one version, with a line saying that every change is to be made.
        return Edit([], "", "", notes, [], intents, " ".join([*hints, _ALL_STEPS["en" if en else "fr"]]), source)
    label = " · ".join(dict.fromkeys(labels))[:120]
    text = " ".join(s for s in said if s)
    if undone:
        # the code's steps are ones the model's edit turn cannot write (colours, a layout, a component): they are
        # applied, and what is left is SAID, with one chip per step left that asks for it alone (never a silent drop)
        left = " ; ".join(f"« {u} »" for u in undone)
        text += ("\n\nNot done yet in this version: " if en else "\n\nPas encore fait dans cette version : ") + left + "."
        chips = [*[_chip(u[:60], u) for u in undone], *chips]
    if notes:
        text += ("\n\nAutomatic adjustments: " if en else "\n\nAjustements automatiques : ") + "; ".join(
            n["en" if en else "fr"] for n in notes) + "."  # fmt: skip
    return Edit(ops, label, text.strip(), notes, chips[:3], intents, " ".join(hints), source)
