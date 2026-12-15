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
import re
import time

from birds.harness import draw as D
from birds.harness import draw_intents as DI
from birds.harness.guard import ToolError

from .opendata import http

MAX_TOKENS = 300
MAX_OPS_TOKENS = 200
BUDGET_S = 8.0
STOP = ["<|im_end|>", "<|endoftext|>"]

_HEAD = {
    "fr": (
        "Tu composes un dessin pour Bird avec des formes déjà dessinées. Réponds par UN objet JSON {title, composition, "
        "setting, time, weather, season, palette, style, subject, others, text, unmet}. Bird place et dessine tout : "
        "n'écris aucune coordonnée. composition : portrait (gros plan d'un personnage), scene, landscape (paysage "
        "large), room (intérieur), underwater, sky (ce qui vole), duo (deux personnages), group (plusieurs du même), "
        "card (carte), logo, auto. subject : ce que la demande dessine d'abord, avec pose, expression, accessories, "
        "on (ce sur quoi il est) ou inside (ce dans quoi il est) seulement si les mots le disent. others : seulement "
        "ce que la demande nomme ou ce que son thème appelle (anniversaire → gâteau, ballons), avec where : left, "
        "right, behind, front, near, sky, held, on_subject ; jamais de soleil ni de nuage ajoutés d'office, Bird "
        "habille la scène. Une couleur seulement si elle est demandée. unmet : ce que la demande nomme et qui n'a "
        "aucune forme (au plus 4). Formes : "
    ),
    "en": (
        "You compose a drawing for Bird from shapes already drawn. Answer with ONE JSON object {title, composition, "
        "setting, time, weather, season, palette, style, subject, others, text, unmet}. Bird places and draws "
        "everything: write no coordinates. composition: portrait (a close-up of a character), scene, landscape (a "
        "wide view), room (indoors), underwater, sky (what flies), duo (two characters), group (several of the same), "
        "card, logo, auto. subject: what the request draws first, with pose, expression, accessories, on (what it "
        "sits on) or inside (what it is in) only when the words say so. others: only what the request names or what "
        "its theme calls for (a birthday → a cake, balloons), with where: left, right, behind, front, near, sky, held, "
        "on_subject; never a sun or a cloud by default, Bird dresses the scene. A colour only when asked. unmet: what "
        "the request names that has no shape (at most 4). Shapes: "
    ),
}  # fmt: skip
# varied examples (live 02/12/2026: with three shots, the first one, a sheep with a cloud, a sun and a bush, was
# copied for every animal; the owner's « dessine un chat » came back as that sheep scene with a cat)
_SHOTS = (
    ("un chat qui dort sur le canapé", {"title": "Un chat qui dort sur le canapé", "composition": "room",
                                         "setting": "room", "time": "day",
                                         "subject": {"kind": "cat", "pose": "sleep", "on": "sofa"}}),
    ("dessine un hibou dans la forêt la nuit", {"title": "Un hibou dans la forêt", "composition": "scene",
                                                 "setting": "forest", "time": "night", "subject": {"kind": "owl"},
                                                 "others": [{"kind": "moon", "where": "sky"}]}),
    ("un portrait de mon chien avec un chapeau de fête", {"title": "Mon chien", "composition": "portrait",
                                                           "setting": "garden", "time": "day",
                                                           "subject": {"kind": "dog", "expression": "happy",
                                                                       "accessories": ["party_hat"]}}),
    ("un paysage de montagne au coucher du soleil, à l'aquarelle", {"title": "Montagnes au coucher du soleil",
                                                                    "composition": "landscape", "setting": "mountains",
                                                                    "time": "sunset", "style": "watercolor",
                                                                    "subject": {"kind": "mountain"},
                                                                    "others": [{"kind": "lake", "where": "front"},
                                                                               {"kind": "pine", "count": 2,
                                                                                "where": "left"}]}),
    ("une carte d'anniversaire pour Léa", {"title": "Joyeux anniversaire Léa", "composition": "card",
                                           "setting": "plain", "time": "day", "subject": {"kind": "cake"},
                                           "others": [{"kind": "balloon", "count": 3, "where": "sky"},
                                                      {"kind": "gift", "count": 2, "where": "near"}],
                                           "text": "Joyeux anniversaire Léa"}),
    ("esquisse un logo pour la boulangerie « Le Fournil »", {"title": "Le Fournil", "composition": "logo",
                                                              "setting": "plain", "time": "day",
                                                              "subject": {"kind": "croissant"}, "text": "Le Fournil"}),
    ("des poissons au fond de la mer", {"title": "Le fond de la mer", "composition": "underwater",
                                         "setting": "underwater", "time": "day", "subject": {"kind": "fish", "count": 3},
                                         "others": [{"kind": "octopus", "where": "right"}]}),
    ("un robot et un dragon qui jouent sous la pluie, style crayon", {"title": "Un robot et un dragon",
                                                                       "composition": "duo", "setting": "countryside",
                                                                       "time": "day", "weather": "rain",
                                                                       "style": "crayon", "subject": {"kind": "robot"},
                                                                       "others": [{"kind": "dragon", "where": "right"}]}),
    ("un chat qui joue de la guitare en automne", {"title": "Un chat musicien", "composition": "scene",
                                                    "setting": "garden", "time": "day", "season": "autumn",
                                                    "subject": {"kind": "cat", "expression": "happy"},
                                                    "others": [{"kind": "music_note", "count": 2, "where": "sky"}],
                                                    "unmet": ["guitare"]}),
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
    from birds.harness import draw_build as B

    lg = "en" if lang == "en" else "fr"
    sep = " : " if lg == "fr" else ": "
    head = _HEAD[lg] + ", ".join(D.KINDS) + ". setting" + sep + "|".join(B.SETTINGS) + " ; pose" + sep + \
        "|".join(B.POSES) + " ; accessories" + sep + "|".join(B.ACCS) + " ; weather" + sep + "|".join(B.WEATHERS) + \
        " ; season" + sep + "|".join(B.SEASONS) + " ; style" + sep + "|".join(B.STYLES) + " ; palette" + sep + \
        "|".join(B.PALETTES) + " ; color" + sep + "|".join(D.PALETTE) + "."  # fmt: skip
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
    """The composer's scene for this request: its spec checked (birds/harness/draw_build.py SPEC_SCHEMA), laid out by
    the templates with the request's variant; or (None, meta). A v1 answer (items with places) is still read."""
    from birds.harness import draw_build as B

    if not drawer:
        return None, {"skipped": "router off"}
    obj, meta = _call(drawer, messages(request, lang), B.SPEC_SCHEMA, MAX_TOKENS)
    if obj is None:
        return None, meta
    if isinstance(obj, dict) and isinstance(obj.get("items"), list) and "subject" not in obj:
        scene, dropped = D.normalize(obj, subject=request, lang=lang)
    else:
        spec, dropped = B.normalize_spec(obj)
        scene = None
        if spec is not None:
            # the words' own hints fill what the model left out (a style, a pose the request names)
            hint = B.spec_from_words(request, lang=lang)
            if hint:
                spec = B.guard_subject(spec, hint, request)
                for key, default in (("style", "flat"), ("weather", "clear"), ("season", "none"), ("palette", "vivid")):
                    if spec[key] == default and hint[key] != default:
                        spec[key] = hint[key]
                if hint["subject"]["kind"] == spec["subject"]["kind"]:
                    for key in ("pose", "accessories", "on", "inside"):
                        if key in hint["subject"] and key not in spec["subject"]:
                            spec["subject"][key] = hint["subject"][key]
                spec["unmet"] = list(dict.fromkeys(spec["unmet"] + hint["unmet"]))[:4]
            scene = B.build(spec, B.variant_of(request), lang=lang, request=request)
            meta["spec"] = {k: v for k, v in spec.items() if k in ("composition", "setting", "time", "weather",
                                                                    "season", "style")}  # fmt: skip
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
    if drawer is None and getattr(ctx, "agent_first", False) and callable(getattr(ctx, "drawer_of", None)):
        try:
            drawer = ctx.drawer_of()  # a native call (agent-first): the composer's model resolved now, as diagrams do
        except Exception:  # noqa: BLE001 - the words alone then
            drawer = None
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
                if scene is not None:
                    scene.pop("unmet", None)
        if scene is None:
            # the examples in the person's language: the model copies them as they are (live 09/12/2026: « Reformule
            # ce que tu veux changer (add a sun, a colour, bigger, …) »)
            examples = ("add a sun, another colour, bigger, a night scene" if lang == "en"
                        else "ajouter un soleil, une autre couleur, plus grand, de nuit")  # fmt: skip
            raise ToolError(
                "this change could not be made to the drawing shown, which stays as it is. Say so in one sentence "
                f"and offer the changes Bird makes ({examples}); never describe or draw it in text"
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
            dropped = (meta.get("dropped") or []) + list(scene.pop("unmet", []) or [])
            scene, added = D.anchor(scene, request or subject, lang)
            if added:
                meta["anchored"] = added
        else:
            scene = D.compose_rules(request or subject, lang=lang, style=style)
            if scene is None and subject != request:
                scene = D.compose_rules(subject, lang=lang, style=style)
            if scene is not None:
                dropped = list(scene.pop("unmet", []) or [])
        if scene is None:
            raise ToolError(
                "Bird has no shapes for this subject. Say in one sentence that Bird makes simple drawings of everyday "
                "things (animals, houses, landscapes, vehicles, a cake, a logo sketch), offer a free-licence image "
                "search instead; never describe or draw it in text (no ASCII art, no SVG, no code)"
            )
    if not editing:
        # A chosen style survives edits and replays. A new, plain drawing starts
        # in coloured pencil unless the person asked for a clean vector look.
        words = request or subject
        if re.search(D._FLAT + r"|\b(?:aplats?|vectoriel\w*|vector|sans grain|sans bruit|no grain)\b", words, re.I):
            scene = {**scene, "style": "flat"}
        elif not scene.get("style") or scene.get("style") == "flat":
            scene = {**scene, "style": style if style in D.STYLES else "crayon"}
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
            out += (f"Bird n'a pas encore de forme pour : {dropped} (le dessin ne le montre pas) ; dis-le en une "
                    "phrase, sans t'excuser. ")
        out += ("Présente le dessin en une ou deux phrases chaleureuses, sans le décrire forme par forme, sans "
                "dessin en texte, ni ASCII, ni SVG, ni code, ni lien ; ne dis jamais que tu ne peux pas dessiner.")
    else:
        out = (f"Drawing shown to the user under your answer (do not quote this note): {what}"
               + (f", version {v}" if v > 1 else "") + ". ")  # fmt: skip
        if dropped:
            out += f"Bird has no shape yet for: {dropped} (the drawing does not show it); say so in one sentence. "
        out += ("Present the drawing in one or two warm sentences, without listing its shapes, without text art, "
                "ASCII, SVG, code or links; never say you cannot draw.")
    return out
