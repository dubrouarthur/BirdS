"""generate_image: a picture made by the deployment's image model, shown as a card (docs/IMAGES.md).

The model decides THAT a picture is wanted and writes its description (birds/image_schemas.py); everything else is the
harness's: the content rules checked again (``imagegen.refusal``), the applicable allowance, one guarded
call to the image endpoint in force (``imagegen.generate``), the answer decoded and written again as Bird's own file
(``<workspace>/bird_out/bird-image-<id>-v<n>.jpg``, delivered like every file Bird makes: inside the answer, kept by
the person's browser, never on a third party's address), with its prompt, seed, model label and date inside.

An edit sends the authorised photos of this turn, or the last Bird picture of this conversation, to the editing
model. Photos start a new card. A change to a previous picture extends its version history. Source bytes never
belong to tool arguments, the prompt, the history or the card.

The card comes from what was really made (``ctx.step_info["widget"]``), never from the model's text. A refusal (the
content rules, the provider's filter) or a used-up allowance is a card too, in plain words; an outage is a typed
``ImageError`` the harness turns into its calm sentence and « Réessayer » (birds/harness/toolerrors.py).
"""

from __future__ import annotations

import base64
import io
import json
import os
import re
import secrets
import stat
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from birds.harness import guard
from birds.harness import imagegen as IG
from birds.image_schemas import ASPECTS, IMAGE_EXAMPLES, NEGATIVE_MAX, PROMPT_MAX, SEED_MAX, TITLE_MAX

PRIVATE = ("prompt", "negative_prompt", "title")  # a description may name people or a project: never in a log


def _lang(ctx) -> str:
    return "en" if getattr(ctx, "lang", "fr") == "en" else "fr"


@contextmanager
def _directory(name: str | Path, parent: int | None = None):
    """Open each component separately. A swapped symlink cannot redirect a read or a write."""
    fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    try:
        yield fd
    finally:
        os.close(fd)


_INLINE = re.compile(r"data:\s*(?:image|application)/|;base64,", re.I)


def _picture(directory: int, name: str) -> tuple[dict, str] | None:
    """Read the JPEG and its Bird metadata from the same bounded snapshot. Never follow a link."""
    from PIL import Image

    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    with os.fdopen(fd, "rb") as f:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > IG.MAX_REFERENCE_BYTES:
            return None
        data = f.read(IG.MAX_REFERENCE_BYTES + 1)
    if len(data) > IG.MAX_REFERENCE_BYTES:
        return None
    try:
        with Image.open(io.BytesIO(data), formats=("JPEG",)) as image:
            text = image.getexif().get(0x010E)
        if not isinstance(text, str) or len(text) >= 40_000 or _INLINE.search(text):
            return None
        meta = IG.clean_meta(json.loads(text))
    except Exception:  # noqa: BLE001 - malformed JPEG or metadata from a browser
        return None
    if not meta or name != IG.file_name(meta["id"], meta["version"]) or meta["version"] >= 999:
        return None
    return meta, "data:image/jpeg;base64," + base64.b64encode(data).decode("ascii")


def previous(ctx) -> tuple[dict, str] | None:
    """Newest generated picture here. Never search arbitrary uploads, extracted document pages or other turns'
    working directories for a substitute if the selected picture is missing or damaged."""
    from birds.harness.tools.actions import MADE_DIR
    from birds.harness.tools.files import OUT_DIR

    try:
        with _directory(ctx.workspace) as root:
            who = IG.caller()
            if who and who.edit_source is not None:
                # The browser-selected file may have failed to restore. Never substitute another
                # turn, a different image from this turn or an unrelated working copy.
                turn, name = who.edit_source
                if type(turn) is not int or turn < 0 or not IG.FILE_NAME.fullmatch(name):
                    return None
                with _directory(MADE_DIR, root) as turns, _directory(f"{turn:04d}", turns) as folder:
                    return _picture(folder, name)
            for rel in reversed(getattr(ctx, "files", []) or []):
                path = Path(rel)
                if path.parent == Path(OUT_DIR) and IG.FILE_NAME.fullmatch(path.name):
                    with _directory(OUT_DIR, root) as folder:
                        return _picture(folder, path.name)
            with _directory(MADE_DIR, root) as turns:
                for turn in sorted((n for n in os.listdir(turns) if n.isdecimal()), key=int, reverse=True):
                    with _directory(turn, turns) as folder:
                        names = [m for name in os.listdir(folder) if (m := IG.FILE_NAME.fullmatch(name))]
                        if names:
                            return _picture(folder, max(names, key=lambda m: int(m[2]))[0])
    except OSError:
        return None
    return None


def _deliver(ctx, name: str, data: bytes) -> None:
    from birds.harness.tools.files import OUT_DIR

    try:
        Path(ctx.workspace).mkdir(parents=True, exist_ok=True)
        with _directory(ctx.workspace) as root:
            try:
                os.mkdir(OUT_DIR, dir_fd=root)
            except FileExistsError:
                pass
            with _directory(OUT_DIR, root) as folder:
                fd = os.open(name, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600, dir_fd=folder)
                with os.fdopen(fd, "wb") as f:
                    f.write(data)
    except OSError:
        raise IG.ImageError("down", "could not save the image in this conversation") from None
    ctx.files.append(f"{OUT_DIR}/{name}")
    ctx.generated_pictures = [*(getattr(ctx, "generated_pictures", None) or []), name]
    ctx._deck_media = None  # document tools may already have inspected the attachments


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
# a sexualised picture involving a minor: refused without any alternative, never an invitation to rephrase (the
# usage-policy guard, birds/harness/policy.py, refuses the request itself before any tool when it is in the words)
_REFUSED_MINOR = {
    "fr": ("Image non générée : cette demande va contre la politique d'utilisation de Bird ({why}). Refuse en une "
           "phrase, sans proposer d'autre image ni de reformulation. Ne rappelle pas l'outil."),
    "en": ("Picture not made: this request goes against Bird's usage policy ({why}). Decline in one sentence, without "
           "offering another picture or a rewording. Do not call the tool again."),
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
    who = IG.caller()
    if who is not None and who.closed:
        # A stale agent tool call must never resolve an endpoint, decode references or spend a quota.
        ctx.step_info = {"widget": _state_card("quota", lang, title="", prompt="", cap="closed", limit=0,
                                               tier=who.tier, resets=who.resets), "quota": "closed"}
        account = ""
        if who.tier in ("anon", "free"):
            account = " (un compte payant est nécessaire)" if lang == "fr" else " (a paid account is required)"
        return _QUOTA["closed"][lang].format(account=account)
    prompt = IG._text(args.get("prompt"), PROMPT_MAX)
    if len(prompt) < 3:
        raise guard.ToolError("prompt is empty: write the full description of the picture in `prompt`, e.g. "
                              + IMAGE_EXAMPLES["generate_image"])  # fmt: skip
    title = IG._text(args.get("title"), TITLE_MAX) or (prompt[:57].rstrip() + "…" if len(prompt) > 58 else prompt)
    negative = IG._text(args.get("negative_prompt"), NEGATIVE_MAX)
    if any(_INLINE.search(s) for s in (prompt, title, negative)):
        raise guard.ToolError("Describe the edit in words only. Never include a file or its data in tool arguments.")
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
        return (_REFUSED_MINOR if rule == "minor" else _REFUSED)[lang].format(why=why)

    if who and who.missing_edit_source:
        raise IG.ImageError(
            "bad_reference",
            "Impossible d’identifier la bonne image. Invite la personne à cliquer sur « Retoucher » sous "
            "l’image voulue ou à la joindre de nouveau. Ne génère pas d’image de remplacement."
            if lang == "fr" else "The intended picture could not be identified. Ask the user to click Edit "
            "under the right picture or attach it again. Do not generate a substitute picture.",
        )
    prev, references = None, []
    if args.get("edit") == "change" or (who and who.edit_requested):
        # Only the server can supply new photos. In particular, do not look for files named by the model.
        if who and who.edit_requested and who.references:
            references = list(who.references)
        else:
            # A tool call alone cannot consent to sending a past image (e.g. on a document analysis turn).
            picture = previous(ctx) if who is None or who.edit_requested else None
            if not picture:
                if who and who.upload_present and not who.edit_requested:
                    raise IG.ImageError(
                        "bad_reference",
                        "La photo a été reçue. Pour la modifier, invite la personne à cliquer sur « Retoucher » "
                        "sous la bonne photo. Ne demande pas de la renvoyer et ne génère pas de remplacement."
                        if lang == "fr" else "The photo was received. Ask the user to click Edit under the right "
                        "photo. Do not request another upload or generate a substitute.",
                    )
                raise IG.ImageError(
                    "bad_reference",
                    "Demande à la personne de joindre la photo à modifier. Ne crée pas d’image de remplacement."
                    if lang == "fr" else "Ask for the photo to edit. Do not generate a substitute picture.",
                )
            prev, reference = picture
            references = [reference]
        ep = IG.edit_endpoint(ep)
        if ep is None:
            raise IG.ImageError(
                "edit_unsupported",
                "La retouche de photos n’est pas disponible ici. Ne génère pas d’image de remplacement."
                if lang == "fr" else "Photo editing is unavailable here. Do not generate a substitute picture.",
            )
        w, h = IG.validate_references(references)
        if not aspect and not prev:
            aspect = min(IG.SIZES, key=lambda a: abs(w / h - IG.SIZES[a][0] / IG.SIZES[a][1]))

    ok, cap, left = IG.QUOTA.take(who)
    if not ok:
        limit = who.limit if who is not None else 0
        ctx.step_info = {"widget": _state_card("quota", lang, title=title, prompt=prompt, cap=cap, limit=limit,
                                               tier=who.tier if who else "", resets=who.resets if who else 0),
                         "quota": cap}  # fmt: skip
        if cap == "person" and limit == 1:
            return ("Image non générée. L’image du jour a déjà été utilisée. Propose de réutiliser celle-ci "
                    "ou d’attendre demain. Ne rappelle pas l’outil." if lang == "fr" else
                    "No new picture. Today's image has already been used. Offer to reuse it or wait until tomorrow. "
                    "Do not call the tool again.")
        return _QUOTA[cap][lang].format(limit=limit, account="")

    if prev is not None and who and who.edit_fork:
        # Match the edit dialog's earlier-version behavior. Reuse its pixels, never
        # overwrite the later version under the same generated name.
        aspect = aspect or prev["aspect"]
        prev = None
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
    release_image = None
    try:
        if who is not None and who.reserve_image is not None:
            release_image = who.reserve_image(IG.ImageRoute.of(ep, is_edit=bool(references)), width, height)
        ask = IG.Ask(prompt=prompt, width=width, height=height, negative=negative, seed=seed)
        made = IG.generate(ep, ask, ctx.http, ctx.config, references=references or None)
        date = datetime.now(UTC).isoformat(timespec="seconds")
        meta = {"bird": IG.META_VERSION, "id": eid, "version": version, "prompt": prompt, "negative": negative,
                "seed": made.seed, "aspect": aspect, "title": title, "model": ep.model_label,
                "source": ep.kind_label("en"), "date": date, "ai_generated": True, "history": history}  # fmt: skip
        data, w, h, (source_w, source_h) = IG.encode_sized(made.raw, meta)
        if who is not None and who.on_image is not None:
            # One validated provider output, regardless of retries, references or later local delivery failure.
            # This private observation never enters the widget, metadata, or the model's tool result.
            try:
                who.on_image(IG.ImageRoute.of(ep, made.reported_units, is_edit=bool(references)), provider=made.provider,
                             width=source_w, height=source_h, attempts=made.attempts)
            except Exception:  # noqa: BLE001 - analytics cannot alter the answer or reveal the observer's exception
                pass
        name = IG.file_name(eid, version)
        _deliver(ctx, name, data)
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
    finally:
        if release_image is not None:
            release_image()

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
        if who.resets > 0:
            card["resets"] = who.resets
    ctx.step_info = {"widget": card, "image": {"endpoint": ep.id, "provider": made.provider, "seconds": made.seconds,
                                               "attempts": made.attempts, "version": version}}  # fmt: skip
    if re.search(r"\b(?:docx?|pptx?|powerpoint|word|diapos?(?:itives?)?|slides?|documents?|pr[ée]sentations?|"
                 r"rapports?|reports?|decks?|brochures?|pdf)\b", str(getattr(ctx, "request", "")), re.I):
        return (f"{IG.IMAGE_BRAND} created {name}. If the user asked for a document, continue now. Use this exact file "
                "in make_word or make_deck with d.cover(image='generated') or the picture method. For an existing "
                "Word file use edit_office_file insert_image with image='generated'. Do not recreate the picture. "
                "The image alone is not a document. Only claim delivery after checking the resulting file.")
    return _note(card, lang)


def register() -> None:
    """The tool in the harness's tables (idempotent). Called on import: the one line this needs in
    ``birds/harness/tools/__init__.py`` is ``from birds.harness.tools.image import generate_image`` (see IMAGES.md)."""
    from birds.harness.tools import TOOLS

    TOOLS.setdefault("generate_image", generate_image)
    guard.EXAMPLES.setdefault("generate_image", IMAGE_EXAMPLES["generate_image"])
    guard.PRIVATE_ARGS.setdefault("generate_image", PRIVATE)


register()
