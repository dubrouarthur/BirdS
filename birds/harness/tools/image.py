"""generate_image: a picture made by the deployment's image model, shown as a card (docs/IMAGES.md).

The model decides THAT a picture is wanted and writes its description (birds/image_schemas.py); everything else is the
harness's: the content rules checked again (``imagegen.refusal``), the person's allowance for the day, one guarded
call to the image endpoint in force (``imagegen.generate``), the answer decoded and written again as Bird's own file
(``<workspace>/bird_out/bird-image-<id>-v<n>.jpg``, delivered like every file Bird makes: inside the answer, kept by
the person's browser, never on a third party's address), with its prompt, seed, model label and date inside.

A change (« plus réaliste, au coucher du soleil »): the model calls again with ``edit: "change"`` and the whole new
prompt; the previous version is found in the files of the conversation the app sends back (birds/web/made.py), read
from the file's own metadata and checked again; the card is the same element, one version further, with its earlier
versions listed.

The card comes from what was really made (``ctx.step_info["widget"]``), never from the model's text. A refusal (the
content rules, the provider's filter) or a used-up allowance is a card too, in plain words; an outage is a typed
``ImageError`` the harness turns into its calm sentence and « Réessayer » (birds/harness/toolerrors.py).
"""

from __future__ import annotations

import secrets
from datetime import UTC, datetime
from pathlib import Path

from birds.harness import guard
from birds.harness import imagegen as IG
from birds.image_schemas import ASPECTS, IMAGE_EXAMPLES, NEGATIVE_MAX, PROMPT_MAX, SEED_MAX, TITLE_MAX

PRIVATE = ("prompt", "negative_prompt", "title")  # a description may name people or a project: never in a log


def _lang(ctx) -> str:
    return "en" if getattr(ctx, "lang", "fr") == "en" else "fr"


def previous(ctx) -> dict | None:
    """The newest picture Bird made in this conversation: one of this run first, else the newest among the files the
    app sent back (``.bird_made/<turn>/``). Its metadata, read from the file and checked; None when there is none."""
    from birds.harness.tools.actions import made_groups

    root = Path(ctx.workspace)
    for rel in reversed(list(getattr(ctx, "files", []) or [])):
        path = root / rel
        if IG.FILE_NAME.fullmatch(path.name) and (meta := IG.read_meta(path)) is not None:
            return meta
    try:
        groups = made_groups(root)
    except OSError:
        return None
    for _turn, group in groups:  # the newest turn first
        found = [m for name, path in group.items()
                 if IG.FILE_NAME.fullmatch(name) and (m := IG.read_meta(path)) is not None]  # fmt: skip
        if found:
            return max(found, key=lambda m: m["version"])
    return None


def _source(ep: IG.Endpoint, lang: str) -> dict:
    return {"label": ep.kind_label(lang), "model": ep.model_label, "license": ep.license}


def _note(card: dict, lang: str) -> str:
    """What the model reads once the picture is shown."""
    title, n = card["title"], card["version"]
    if lang == "en":
        again = f" It is version {n} of the same picture (the earlier versions stay in the card)." if n > 1 else ""
        return (f"Picture shown to the user under your answer (do not quote this note): \"{title}\", "
                f"{card['width']}×{card['height']}, made by AI.{again} Present it in one or two sentences and offer "
                "one or two possible changes (style, light, framing); never write an image link or a Markdown image, "
                "never describe details you cannot see.")  # fmt: skip
    again = f" C'est la version {n} de la même image (les versions précédentes restent dans la fiche)." if n > 1 else ""
    return (f"Image affichée à l'utilisateur sous ta réponse (ne cite pas cette note) : « {title} », "
            f"{card['width']}×{card['height']}, générée par IA.{again} Présente-la en une ou deux phrases et propose "
            "une ou deux retouches possibles (style, lumière, cadrage) ; n'écris aucun lien d'image ni image Markdown, "
            "ne décris aucun détail que tu ne vois pas.")  # fmt: skip


_REFUSED = {
    "fr": ("Image non générée : cette description n'entre pas dans ce que Bird illustre ({why}). Dis-le simplement en "
           "une phrase, sans sermon, et propose une autre image proche et acceptable. Ne rappelle pas l'outil pour "
           "cette description."),
    "en": ("Picture not made: this description is outside what Bird illustrates ({why}). Say so plainly in one "
           "sentence, without a lecture, and offer a close, acceptable picture instead. Do not call the tool again "
           "for this description."),
}
_WHY = {
    "sexual": ("contenu sexuel ou nudité", "sexual content or nudity"),
    "minor": ("contenu sexualisé impliquant une personne mineure", "sexualised content involving a minor"),
    "gore": ("violence très crue", "graphic violence"),
    "provider": ("le filtre de sécurité du service d'image l'a retenue", "the image service's safety filter withheld "
                 "it"),
}  # fmt: skip
_QUOTA = {
    "person": {
        "fr": ("Image non générée : la personne a déjà créé ses {limit} images du jour. Dis-le en une phrase (le "
               "compteur repart demain{account}) et propose de préparer la description en attendant. Ne rappelle pas "
               "l'outil."),
        "en": ("Picture not made: the person has already made their {limit} pictures for today. Say so in one sentence "
               "(the count starts again tomorrow{account}) and offer to prepare the description meanwhile. Do not "
               "call the tool again."),
    },
    "closed": {
        "fr": ("Image non générée : la création d'images n'est pas ouverte pour cette personne ici{account}. Dis-le en "
               "une phrase et propose de préparer la description. Ne rappelle pas l'outil."),
        "en": ("Picture not made: making pictures is not open to this person here{account}. Say so in one sentence "
               "and offer to prepare the description. Do not call the tool again."),
    },
    "deployment": {
        "fr": ("Image non générée : Bird a atteint son nombre d'images pour aujourd'hui. Dis-le en une phrase (cela "
               "repart demain) et propose de préparer la description en attendant. Ne rappelle pas l'outil."),
        "en": ("Picture not made: Bird has reached its number of pictures for today. Say so in one sentence (it "
               "starts again tomorrow) and offer to prepare the description meanwhile. Do not call the tool again."),
    },
}


def _state_card(state: str, lang: str, *, title: str, prompt: str, **extra) -> dict:
    return {"type": "image", "v": 1, "state": state, "title": title, "prompt": prompt[:300], "lang": lang, **extra}


def generate_image(args: dict, ctx) -> str:
    lang = _lang(ctx)
    prompt = IG._text(args.get("prompt"), PROMPT_MAX)
    if len(prompt) < 3:
        raise guard.ToolError("prompt is empty: write the full description of the picture in `prompt`, e.g. "
                              + IMAGE_EXAMPLES["generate_image"])  # fmt: skip
    title = IG._text(args.get("title"), TITLE_MAX) or (prompt[:57].rstrip() + "…" if len(prompt) > 58 else prompt)
    negative = IG._text(args.get("negative_prompt"), NEGATIVE_MAX)
    aspect = args.get("aspect") if args.get("aspect") in ASPECTS else ""
    seed = args.get("seed")
    seed = seed if isinstance(seed, int) and not isinstance(seed, bool) and 0 <= seed <= SEED_MAX else None

    ep = IG.active()
    if ep is None:
        raise IG.ImageError("not_configured", "image generation is not configured on this deployment: say that "
                                              "Bird cannot make pictures here, in one sentence")  # fmt: skip
    rule = IG.refusal(prompt, title, str(getattr(ctx, "request", "") or ""))
    if rule:
        why = _WHY[rule][lang == "en"]
        ctx.step_info = {"widget": _state_card("refused", lang, title=title, prompt="", rule=rule), "refused": rule}
        return _REFUSED[lang].format(why=why)

    prev = previous(ctx) if args.get("edit") == "change" else None
    who = IG.caller()
    ok, cap, left = IG.QUOTA.take(who)
    if not ok:
        limit = who.limit if who is not None else 0
        ctx.step_info = {"widget": _state_card("quota", lang, title=title, prompt=prompt, cap=cap, limit=limit,
                                               tier=who.tier if who else "", resets=who.resets if who else 0),
                         "quota": cap}  # fmt: skip
        account = ""
        if cap == "person" and who is not None and who.tier == "anon":
            account = " ; un compte gratuit en donne davantage" if lang == "fr" else "; a free account gives more"
        elif cap == "closed" and who is not None and who.tier == "anon":
            account = " (il faut un compte)" if lang == "fr" else " (an account is needed)"
        return _QUOTA[cap][lang].format(limit=limit, account=account)

    if prev is not None:
        eid, version = prev["id"], prev["version"] + 1
        aspect = aspect or prev["aspect"]
        negative = negative or prev["negative"]
        same = " ".join(prompt.lower().split()) == " ".join(prev["prompt"].lower().split())
        if seed is None and not same and prev["seed"] is not None:
            seed = prev["seed"]  # a change keeps the composition as far as the model allows: the same seed
        history = [*prev["history"], {"version": prev["version"], "file": IG.file_name(eid, prev["version"]),
                                      "title": prev["title"], "prompt": prev["prompt"][:300],
                                      "seed": prev["seed"]}][-(IG.MAX_VERSIONS - 1):]  # fmt: skip
    else:
        eid, version, history = IG.new_id(), 1, []
    aspect = aspect or "square"
    if seed is None:
        seed = secrets.randbelow(SEED_MAX)
    width, height = IG.SIZES[aspect]
    try:
        made = IG.generate(ep, IG.Ask(prompt=prompt, width=width, height=height, negative=negative, seed=seed),
                           ctx.http, ctx.config)  # fmt: skip
        date = datetime.now(UTC).isoformat(timespec="seconds")
        meta = {"bird": IG.META_VERSION, "id": eid, "version": version, "prompt": prompt, "negative": negative,
                "seed": made.seed, "aspect": aspect, "title": title, "model": ep.model_label,
                "source": ep.kind_label("en"), "date": date, "ai_generated": True, "history": history}  # fmt: skip
        data, w, h = IG.encode(made.raw, meta)
    except IG.ImageError as e:
        IG.QUOTA.give_back(who)  # nothing was delivered: nothing is counted
        if e.code == "filtered":
            ctx.step_info = {"widget": _state_card("refused", lang, title=title, prompt="", rule="provider"),
                             "refused": "provider"}  # fmt: skip
            return _REFUSED[lang].format(why=_WHY["provider"][lang == "en"])
        raise
    except BaseException:
        IG.QUOTA.give_back(who)
        raise

    from birds.harness.tools.files import OUT_DIR

    out = Path(ctx.workspace).resolve() / OUT_DIR
    out.mkdir(parents=True, exist_ok=True)
    name = IG.file_name(eid, version)
    (out / name).write_bytes(data)
    rel = f"{OUT_DIR}/{name}"
    if rel not in ctx.files:
        ctx.files.append(rel)
    summary = prompt if len(prompt) <= 220 else prompt[:219].rstrip() + "…"
    alt = (f"AI-generated picture: {title}. {summary}" if lang == "en" else f"Image générée par IA : {title}. {summary}")
    card = {
        "type": "image", "v": 1, "state": "ok", "id": eid, "version": version, "file": name, "mime": "image/jpeg",
        "width": w, "height": h, "bytes": len(data), "title": title, "alt": alt, "prompt": prompt,
        "negative": negative, "seed": made.seed, "aspect": aspect, "date": date, "source": _source(ep, lang),
        "history": history, "lang": lang,
    }  # fmt: skip
    if left >= 0 and who is not None:
        card["left"], card["limit"] = left, who.limit
    ctx.step_info = {"widget": card, "image": {"endpoint": ep.id, "provider": made.provider, "seconds": made.seconds,
                                               "attempts": made.attempts, "version": version}}  # fmt: skip
    return _note(card, lang)


def register() -> None:
    """The tool in the harness's tables (idempotent). Called on import: the one line this needs in
    ``birds/harness/tools/__init__.py`` is ``from birds.harness.tools.image import generate_image`` (see IMAGES.md)."""
    from birds.harness.tools import TOOLS

    TOOLS.setdefault("generate_image", generate_image)
    guard.EXAMPLES.setdefault("generate_image", IMAGE_EXAMPLES["generate_image"])
    guard.PRIVATE_ARGS.setdefault("generate_image", PRIVATE)


register()
