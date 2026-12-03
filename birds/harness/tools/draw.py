"""draw_scene: the drawing tool. The router decides THAT a drawing is wanted (catalog.py); one more short structured
call (the composer, ``compose``) writes the scene as named primitives with places, sizes and colours; the harness
checks it, adds what the request names and the scene lacks (the anchoring guard), lays out and renders it
(birds/harness/draw.py). An edit (« ajoute un soleil », « mets-le en bleu ») is read by the edit parser when every
word is understood, else by the composer as a list of operations on the scene the app sent back. No model, no
endpoint, or an unusable answer: the scene is made from the user's words alone (``draw.compose_rules``).

The card comes from the validated scene, never from the answer's text; the result tells the model what was drawn, in
one line, so it presents the drawing instead of describing or « drawing » it in text.
"""

from __future__ import annotations

import json
import time

from birds.harness import draw as D
from birds.harness import draw_intents as DI
from birds.harness.guard import ToolError

from .opendata import http

MAX_TOKENS = 520
MAX_OPS_TOKENS = 200
BUDGET_S = 8.0
STOP = ["<|im_end|>", "<|endoftext|>"]

_HEAD = {
    "fr": (
        "Tu composes un dessin simple pour Bird à partir de formes déjà dessinées. Réponds par UN objet JSON : "
        '{"title":…,"background":…,"ground":…,"items":[{"kind":…,"x":…,"y":…,"size":…,"color":…}]}. '
        "Toile 100 × 75, horizon à y = 55 ; x, y : le bas de ce qui est posé au sol (y entre 56 et 72, plus grand = "
        "plus près), le centre de ce qui est dans le ciel (y entre 5 et 40) ; size : la hauteur (3 à 80). Le sujet "
        "demandé au premier plan au centre, grand ; le soleil en haut à droite ; au plus 24 formes ; seulement des "
        "formes de la liste, la couleur seulement si elle est demandée ou utile. Formes : "
    ),
    "en": (
        "You compose a simple drawing for Bird from shapes already drawn. Answer with ONE JSON object: "
        '{"title":…,"background":…,"ground":…,"items":[{"kind":…,"x":…,"y":…,"size":…,"color":…}]}. '
        "Canvas 100 × 75, horizon at y = 55; x, y: the bottom of what stands on the ground (y from 56 to 72, larger "
        "= nearer), the centre of what is in the sky (y from 5 to 40); size: the height (3 to 80). The subject in "
        "front in the middle, large; the sun at the top right; at most 24 shapes; only shapes of the list, a colour "
        "only when asked or useful. Shapes: "
    ),
}  # fmt: skip
_SHOTS = (
    ("dessine-moi un mouton", {"title": "Un mouton", "background": "day", "ground": "grass", "items": [
        {"kind": "cloud", "x": 22, "y": 14, "size": 14}, {"kind": "sun", "x": 82, "y": 14, "size": 18},
        {"kind": "bush", "x": 80, "y": 60, "size": 10}, {"kind": "sheep", "x": 50, "y": 68, "size": 30}]}),
    ("une maison avec un arbre et un soleil", {"title": "Une maison, un arbre et un soleil", "background": "day",
                                               "ground": "grass", "items": [
        {"kind": "sun", "x": 82, "y": 14, "size": 18}, {"kind": "tree", "x": 76, "y": 62, "size": 30},
        {"kind": "house", "x": 46, "y": 66, "size": 38}]}),
    ("un dessin d'anniversaire : un gâteau et trois ballons", {"title": "Joyeux anniversaire", "background": "day",
                                                               "ground": "grass", "items": [
        {"kind": "balloon", "x": 30, "y": 42, "size": 22, "color": "red"},
        {"kind": "balloon", "x": 42, "y": 38, "size": 22, "color": "yellow"},
        {"kind": "balloon", "x": 70, "y": 42, "size": 22, "color": "blue"},
        {"kind": "gift", "x": 26, "y": 66, "size": 12}, {"kind": "cake", "x": 52, "y": 68, "size": 22}]}),
)  # fmt: skip
_OPS_HEAD = {
    "fr": ("Tu modifies le dessin ci-dessous selon le message. Réponds par UN objet JSON {\"ops\":[…]} ; opérations : "
           'add (kind, x, y, size, color), remove (target : une forme du dessin), set (target : une forme, "main" pour '
           'le sujet ou "all" ; color, scale ×, x, y, flip), background (value), ground (value), title (value).'),
    "en": ("You change the drawing below as the message asks. Answer with ONE JSON object {\"ops\":[…]}; operations: "
           'add (kind, x, y, size, color), remove (target: a shape of the drawing), set (target: a shape, "main" for '
           'the subject or "all"; color, scale ×, x, y, flip), background (value), ground (value), title (value).'),
}  # fmt: skip


def _dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def messages(request: str, lang: str = "fr") -> list[dict]:
    lg = "en" if lang == "en" else "fr"
    head = _HEAD[lg] + ", ".join(D.KINDS) + ". background : " + "|".join(D.BACKGROUNDS) + " ; ground : " + \
        "|".join(D.GROUNDS) + " ; color : " + "|".join(D.PALETTE) + "."  # fmt: skip
    shots = "\n".join(f"« {q} » → {_dump(a)}" for q, a in _SHOTS)
    system = head + "\n" + ("Exemples :" if lg == "fr" else "Examples:") + "\n" + shots
    return [{"role": "system", "content": system},
            {"role": "user", "content": "Message" + (" : " if lg == "fr" else ": ") + " ".join(request.split())[:400]}]


def op_messages(request: str, scene: dict, lang: str = "fr") -> list[dict]:
    lg = "en" if lang == "en" else "fr"
    slim = {"background": scene["background"], "ground": scene["ground"],
            "items": [{k: v for k, v in it.items() if k in ("kind", "x", "y", "size", "color")} for it in scene["items"]]}
    system = _OPS_HEAD[lg] + " kind : " + ", ".join(D.KINDS) + "."
    sep = " : " if lg == "fr" else ": "
    return [{"role": "system", "content": system},
            {"role": "user", "content": ("Dessin" if lg == "fr" else "Drawing") + sep + _dump(slim) + "\nMessage" + sep
             + " ".join(request.split())[:300]}]  # fmt: skip


def _call(drawer: dict, msgs: list[dict], schema: dict, max_tokens: int) -> tuple[dict | None, dict]:
    """One structured call (temperature 0, thinking off). (object, meta); never raises."""
    from birds.harness.router import parse_raw, structured_extra
    from birds.render import prompt as render_prompt

    llm, tok, kind = drawer.get("llm"), drawer.get("tok"), drawer.get("structured", "")
    meta: dict = {"structured": kind or "prompt"}
    if llm is None or tok is None:
        return None, {**meta, "skipped": "no model"}
    try:
        prompt = render_prompt(tok, msgs, [], False)
    except Exception as e:  # noqa: BLE001 - a tokenizer without template: the rules then
        return None, {**meta, "error": type(e).__name__}
    if not kind:
        prompt += "{"
    extra = {"temperature": 0, **structured_extra(kind, schema)}
    if drawer.get("cache_salt"):
        extra["cache_salt"] = drawer["cache_salt"]
    t0 = time.monotonic()
    try:
        out = llm.generate(prompt, max_tokens, STOP, deadline=t0 + float(drawer.get("budget") or BUDGET_S), extra=extra)
    except Exception as e:  # noqa: BLE001 - an endpoint error: the rules then
        return None, {**meta, "error": getattr(e, "kind", type(e).__name__), "seconds": round(time.monotonic() - t0, 2)}
    meta["seconds"] = round(time.monotonic() - t0, 2)
    meta["usage"] = {k: out.get(k) for k in ("prompt_tokens", "completion_tokens", "cached_tokens") if k in out}
    try:
        obj = parse_raw(out.get("text") or "", "" if kind else "{")
    except ValueError:
        return None, {**meta, "invalid": True}
    return obj, meta


def compose(drawer: dict | None, request: str, lang: str = "fr") -> tuple[dict | None, dict]:
    """The composer's scene for this request (checked), or (None, meta)."""
    if not drawer:
        return None, {"skipped": "router off"}
    obj, meta = _call(drawer, messages(request, lang), D.SCHEMA, MAX_TOKENS)
    if obj is None:
        return None, meta
    scene, dropped = D.normalize(obj, subject=request, lang=lang)
    meta["dropped"] = dropped
    if scene is None:
        meta["invalid"] = True
    return scene, meta


def compose_ops(drawer: dict | None, request: str, scene: dict, lang: str = "fr") -> tuple[list | None, dict]:
    if not drawer:
        return None, {"skipped": "router off"}
    obj, meta = _call(drawer, op_messages(request, scene, lang), D.OP_SCHEMA, MAX_OPS_TOKENS)
    ops = obj.get("ops") if isinstance(obj, dict) else None
    return (ops if isinstance(ops, list) and ops else None), meta


def _restore(text: str, prev: dict) -> dict | None:
    """« reviens à la version 2 », « restore version 1 »: that earlier scene, made current again."""
    import re

    m = re.search(r"\b(?:version|v)\s*(\d{1,2})\b", D.fold(text))
    if not m or not re.search(r"\b(?:reviens|revenir|retour|restaure\w*|remets?|restore|go\s+back|revert|back)\b",
                              D.fold(text)):  # fmt: skip
        return None
    n = int(m.group(1))
    hist = prev.get("history") or []
    # the card keeps the LAST versions (draw.widget drops the oldest past 20 or 40 kB): history[0] is version
    # ``first``, not always version 1; the card numbers them the same way (static/draw.js)
    first = max(1, int(prev.get("version") or 1) - len(hist))
    i = n - first
    return hist[i] if 0 <= i < len(hist) else None


def draw_scene(args: dict, ctx) -> str:
    lang = http.lang_of(ctx)
    lg = "en" if lang == "en" else "fr"
    request = " ".join(str(getattr(ctx, "request", "") or args.get("subject") or "").split())
    subject = str(args.get("subject") or "") or request
    why = DI.veto(request) if request else ""
    if why in ("draw: content Bird never draws", "draw: a brand's logo (trademark)", "draw: a real person's likeness"):
        raise ToolError(
            "Bird does not draw this (" + why.split(": ", 1)[1] + "). Say so in one calm sentence and offer a simple "
            "drawing of something else; never describe or draw it in text"
        )
    drawer = getattr(ctx, "drawer", None)
    prev = getattr(ctx, "prev_drawing", None)
    style = str(args.get("style") or "")
    meta: dict = {}
    origin = "rules"
    dropped: list[str] = []
    version, history = 1, []
    scene = None
    editing = prev is not None and args.get("edit") != "new" and (
        args.get("edit") == "change" or DI.edit(request, prev["scene"]) is not None or _restore(request, prev) is not None)
    if editing:
        back = _restore(request, prev)
        if back is not None:
            scene, origin = back, "restore"
        else:
            ops = D.parse_edit(request, prev["scene"])
            if ops is None:
                ops, meta = compose_ops(drawer, request, prev["scene"], lang)
                origin = "model" if ops else origin
            if ops:
                scene, dropped = D.apply_ops(prev["scene"], ops, lang=lang)
        if scene is None:
            raise ToolError(
                "this change could not be made to the drawing shown. Ask in one sentence what to change (add a sun, "
                "a colour, bigger, night scene); never describe or draw it in text"
            )
        version, history = prev["version"] + 1, [*prev.get("history", []), prev["scene"]]
    else:
        missing = D.unknown_subject(request or subject)
        if missing:  # no shape for it: never another shape under its name (D.unknown_subject)
            raise ToolError(
                f"Bird has no shape for « {missing} ». Say in one sentence that Bird makes simple drawings of everyday "
                "things (animals, houses, landscapes, vehicles, a cake, a logo sketch), offer a free-licence image "
                "search instead; never describe or draw it in text (no ASCII art, no SVG, no code)"
            )
        scene, meta = compose(drawer, request or subject, lang)
        if scene is not None:
            origin = "model"
            dropped = meta.get("dropped") or []
            scene, added = D.anchor(scene, request or subject, lang)
            if added:
                meta["anchored"] = added
        else:
            scene = D.compose_rules(request or subject, lang=lang, style=style)
            if scene is None and subject != request:
                scene = D.compose_rules(subject, lang=lang, style=style)
        if scene is None:
            raise ToolError(
                "Bird has no shapes for this subject. Say in one sentence that Bird makes simple drawings of everyday "
                "things (animals, houses, landscapes, vehicles, a cake, a logo sketch), offer a free-licence image "
                "search instead; never describe or draw it in text (no ASCII art, no SVG, no code)"
            )
    if style in D.STYLES and style != "flat" and not scene.get("style"):
        scene = {**scene, "style": style}
    try:
        w = D.widget(scene, lang=lang, version=version, history=history, dropped=dropped, origin=origin)
    except ValueError:
        raise ToolError("the drawing is too large; say so and offer a simpler one") from None
    ctx.step_info = {"widget": w, "items": len(scene["items"]), "origin": origin, "version": version,
                     "composer": {k: v for k, v in meta.items() if k != "dropped"}}  # fmt: skip
    return result(w, lg)


def result(w: dict, lang: str) -> str:
    fr = lang != "en"
    what = D.summary(w["scene"], lang)
    v = w["version"]
    dropped = ", ".join(w.get("dropped") or [])
    if fr:
        out = (f"Dessin affiché à l'utilisateur sous ta réponse (ne cite pas cette note) : {what}"
               + (f", version {v}" if v > 1 else "") + ". ")  # fmt: skip
        if dropped:
            out += f"Bird n'a pas de forme pour : {dropped} ; dis-le en une phrase. "
        out += ("Présente le dessin en une ou deux phrases chaleureuses, sans le décrire forme par forme, sans "
                "dessin en texte, ni ASCII, ni SVG, ni code, ni lien ; ne dis jamais que tu ne peux pas dessiner.")
    else:
        out = (f"Drawing shown to the user under your answer (do not quote this note): {what}"
               + (f", version {v}" if v > 1 else "") + ". ")  # fmt: skip
        if dropped:
            out += f"Bird has no shape for: {dropped}; say so in one sentence. "
        out += ("Present the drawing in one or two warm sentences, without listing its shapes, without text art, "
                "ASCII, SVG, code or links; never say you cannot draw.")
    return out
