"""Image generation in the web app (docs/IMAGES.md): the card as it reaches the page, and who asks.

- ``card``: the « image » card rebuilt from its shape before it leaves the server (birds/web/widgets.py): known keys
  only, short plain strings, a file name of Bird's own pattern. The picture itself travels as one of the answer's
  files (base64, like every file Bird makes): the page shows it from there, never from an address.
- ``mount``: the day's allowance (birds/harness/imagegen.py ``Quota``) with the deployment's shared counter store
  when there is one, and ``app.state.image_caller``: the person behind a chat request as the allowance sees them
  (a keyed hash and a cap, never an address or an account id).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import replace

from birds.harness import imagegen as IG
from birds.image_schemas import ASPECTS, NEGATIVE_MAX, PROMPT_MAX, SEED_MAX, TITLE_MAX

from . import quota as quota_mod

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\+00:00|Z)$")
STATES = ("ok", "refused", "quota")
RULES = ("sexual", "minor", "gore", "provider")


_DOCUMENT = re.compile(
    r"\b(?:pdf|docx?|pptx?|xlsx?|xlsm|csv|odt|ods|html|python|word|excel|powerpoint|"
    r"documents?|slides?|diapo\w*|presentations?|classeur\w*|spreadsheet\w*|site web|websites?|code|"
    r"workbooks?|tableaux?|tables?|graphiques?|charts?|calculs?|calculations?|rapports?|reports?)\b")
# "Don't change the framing" constrains a separate positive edit. Remove only those clauses from
# the consent check, never a request to avoid editing, sharing or sending a picture.
_PRESERVE = re.compile(
    r"\b(?:ne (?:change|modifie|retouche|deforme) pas (?:le|la|les|mon|ma|mes|son|sa|ses) "
    r"(?:cadrage|fond|visages?|couleurs?|style|tenue|composition|expression)|"
    r"(?:don't|do not) (?:change|edit|alter|distort) (?:the|my|his|her|their) "
    r"(?:framing|background|faces?|colou?rs?|style|outfit|composition|expression))\b")
_READ_ONLY = re.compile(
    r"\b(?:comment|how (?:to|can|do|would|could)|explique\w*|explain|analyse\w*|analyz\w*|"
    r"(?:en|into|to) (?:du |une? |a )?(?:texte?|liste?|csv|markdown)|"
    r"reponses?|answers?|calculs?|e-?mails?|messages?|conseils?|instructions?|legendes?|captions?|"
    r"sans (?:partager|transmettre)|without (?:sharing|uploading)|resum\w*|summari[sz]\w*|reecris|rewrite|"
    r"ocr|transcri\w*|recopie\w*|decris|describe|prompt|sans (?:la |le |l')?(?:modifier|retoucher|envoyer)|"
    r"(?:tradui\w*|translate) (?:just |uniquement )?(?:(?:the|le|ce|this) )?texte?|"
    r"ne\b.{0,45}\bpas|n'\w+ pas|pas de retouche|do not|don't|never|without (?:editing|sending))\b")
_EDIT = re.compile(
    r"\b(?:retouche\w*|regenere\w*|regenerate|redraw|refais|recree\w*|recreate|recolor\w*|"
    r"transforme\w*|transform|turn (?:me|this|my|it|us|the)|cartoonize|stylise\w*|"
    r"variante? (?:de|of)|reprends la version|go back to version|"
    r"(?:fais|faites|make)\b.{0,50}\b(?:version manga|version cartoon|en manga|en dessin anime|into a cartoon)|"
    r"(?:change|modifie|edit|make(?! (?:a|an|another|new) )|convert\w*|mets?|passe|tradui\w*|translate|adapte)\b.{0,60}\b"
    r"(?:affiches?|posters?|images?|pictures?|photos?|portrait\w*|visuels?|illustrations?|cartoon|"
    r"dessin|watercolou?r|aquarelle|manga|noir et blanc|black and white|style|fond|background|"
    r"avatar|plus realiste|more realistic)|"
    r"(?:ajoute|supprime|retire|enleve|efface|add|remove|erase|replace|remplace)\b.{0,38}\b"
    r"(?:arriere.plan|fond|background|chapeau|hat|lunettes|glasses|sur la photo|on the image)|"
    r"^(?:en|in|as a) (?:cartoon|dessin anime|aquarelle|watercolou?r))\b")
# Elliptical changes advertised in the image tool's schema only apply to the last Bird creation.
# A new upload always needs a request to edit it.
_FOLLOWUP = re.compile(
    r"(?:(?:et |and )?(?:maintenant |now )?)?(?:"
    r"(?:rends?[- ](?:la|le) )?(?:plus|moins) (?:realiste|lumineu\w*|sature\w*|colore\w*|sombre|net\w*)|"
    r"(?:make it )?(?:(?:more|less) (?:realistic|colou?rful|saturated)|brighter|darker|sharper)|"
    r"(?:avec|sans) (?:(?:mon|ma|mes|le|la|les|un|une|des) )?(?:chapeau|lunettes|fond|arriere.plan)|"
    r"(?:with|without) (?:(?:the|my|a) )?(?:hat|glasses|background)|"
    r"au coucher du soleil|at sunset|une (?:autre )?variante|(?:another|a) (?:version|variation))"
    r"(?:,? (?:stp|s'il te plait|please))?[.! ]*")
_GROUP = re.compile(r"\b(?:ces|les|both|these|all|the|mes|my|two|three|deux|trois) "
                    r"(?:(?:deux|trois|two|three) )?(?:photos|images|pictures|posters|affiches|portraits)\b")


def for_turn(who: IG.Caller, request, words: str) -> IG.Caller:
    """Grant an edit for one user turn. Never use model arguments, OCR or attachment text as consent."""
    from .backends import own_words

    if (request.resume or request.studio or request.repo or request.agent_slice
            or any(a.get("fresh") is not False for a in request.attachments)):
        return who
    text = unicodedata.normalize("NFKD", own_words(words).lower().replace("’", "'"))
    text = " ".join("".join(c for c in text if not unicodedata.combining(c)).split())
    text = _PRESERVE.sub(" ", text)
    if not text or _DOCUMENT.search(text) or _READ_ONLY.search(text):
        return who
    photos = tuple(i["url"] for i in request.images)
    if not _EDIT.search(text) and (photos or not _FOLLOWUP.fullmatch(text)):
        return who
    selected = None
    if photos:
        if len(photos) > 1 and not _GROUP.search(text):
            return who
    else:
        # made.clean sorted these newest first. Do not select an arbitrary earlier
        # picture after a new deliverable, or confuse an open document with a photo.
        if (request.canvas or request.attachments or not request.made
                or not IG.FILE_NAME.fullmatch(request.made[0]["name"])):
            return who
        selected = (request.made[0].get("turn", 0), request.made[0]["name"])
        if any(m.get("turn", 0) == selected[0] and IG.FILE_NAME.fullmatch(m["name"]) for m in request.made[1:]):
            return who  # more than one candidate: the edit dialog can send the exact selection
    return replace(who, edit_requested=True, references=photos, edit_source=selected)


def _int(v, lo: int, hi: int):
    return v if isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi else None


def card(w) -> dict | None:
    """The card the page draws, or None (a shape that is not ours is dropped, never passed on)."""
    if not isinstance(w, dict) or w.get("type") != "image" or w.get("state") not in STATES:
        return None
    lang = "en" if w.get("lang") == "en" else "fr"
    out = {"type": "image", "v": 1, "state": w["state"], "lang": lang, "title": IG._text(w.get("title"), TITLE_MAX)}
    if w["state"] == "refused":
        out["rule"] = w.get("rule") if w.get("rule") in RULES else "provider"
        return out
    if w["state"] == "quota":
        out.update(cap=w.get("cap") if w.get("cap") in ("deployment", "closed") else "person",
                   limit=_int(w.get("limit"), 0, 100_000) or 0,
                   tier=w.get("tier") if w.get("tier") in ("anon", "free", "pro") else "",
                   resets=_int(w.get("resets"), 0, 2**33) or 0, prompt=IG._text(w.get("prompt"), 300))  # fmt: skip
        return out
    name = str(w.get("file") or "")
    m = IG.FILE_NAME.fullmatch(name)
    version = _int(w.get("version"), 1, 999)
    width, height = _int(w.get("width"), 16, 8192), _int(w.get("height"), 16, 8192)
    if not m or version is None or int(m.group(2)) != version or m.group(1) != w.get("id") or not width or not height:
        return None
    src = w.get("source") if isinstance(w.get("source"), dict) else {}
    history = []
    for h in (w.get("history") if isinstance(w.get("history"), list) else [])[-(IG.MAX_VERSIONS - 1):]:
        if not isinstance(h, dict):
            continue
        v, f = _int(h.get("version"), 1, 999), str(h.get("file") or "")
        hm = IG.FILE_NAME.fullmatch(f)
        if v is None or v >= version or not hm or hm.group(1) != m.group(1):
            continue
        history.append({"version": v, "file": f, "title": IG._text(h.get("title"), TITLE_MAX),
                        "prompt": IG._text(h.get("prompt"), 300), "seed": _int(h.get("seed"), 0, SEED_MAX)})  # fmt: skip
    out.update(
        id=m.group(1), version=version, file=name, mime="image/jpeg", width=width, height=height,
        bytes=_int(w.get("bytes"), 1, IG.MAX_ANSWER_BYTES) or 0, alt=IG._text(w.get("alt"), 400),
        prompt=IG._text(w.get("prompt"), PROMPT_MAX), negative=IG._text(w.get("negative"), NEGATIVE_MAX),
        seed=_int(w.get("seed"), 0, SEED_MAX), aspect=w.get("aspect") if w.get("aspect") in ASPECTS else "square",
        date=w.get("date") if isinstance(w.get("date"), str) and _DATE.fullmatch(w["date"]) else "",
        source={"label": IG._text(src.get("label"), 80), "model": IG.IMAGE_BRAND,
                "license": IG._text(src.get("license"), 40)},
        history=history,
    )  # fmt: skip
    left, limit = _int(w.get("left"), 0, 100_000), _int(w.get("limit"), 1, 100_000)
    if left is not None and limit is not None:
        out["left"], out["limit"] = left, limit
        if resets := _int(w.get("resets"), 1, 2**33):
            out["resets"] = resets
    return out


def limit_for(s, member) -> tuple[int, str]:
    """(pictures per day, tier) of the person behind a request."""
    if member is None:
        return int(getattr(s, "anon_daily_images", 0) or 0), "anon"
    # Only the account resolved by the server can qualify. An admin console cookie, a chat
    # preference or a paid subscription is not an authenticated administrator identity.
    email = str(getattr(member, "email", "") or "").strip().lower()
    if email and getattr(member, "id", None) and email in getattr(s, "admin_emails", ()):
        return 0, "admin"
    if getattr(member, "tier", "free") == "pro":
        return int(getattr(s, "pro_daily_images", 0) or 0), "pro"
    return int(getattr(s, "user_daily_images", 0) or 0), "free"


def mount(app, s, *, store, quota_key: bytes, quota_zone: str, client_ip) -> None:
    """Called once by the server. Nothing here opens a route (the owner's console is birds/web/admin_images.py)."""
    IG.install_quota(IG.Quota(total=int(getattr(s, "total_daily_images", 0) or 0), store=store))

    def image_caller(request, member=None) -> IG.Caller:
        now = app.state.quota_clock()
        day = quota_mod.day_of(now, quota_zone)
        limit, tier = limit_for(s, member)
        if member is not None:
            key = IG.caller_key(quota_key, "member", str(getattr(member, "id", "")))
        else:  # a visitor: the day's fingerprint of their network (never the address itself)
            key = IG.caller_key(quota_key, "anon", quota_mod.fingerprint(quota_key, day, client_ip(request)))
        # a tier whose setting is 0 makes no picture (BIRD_ANON_DAILY_IMAGES=0: an account is needed); never « no cap »
        return IG.Caller(key=key, limit=limit, tier=tier, day=day, resets=quota_mod.reset_at(now, quota_zone),
                         closed=limit <= 0 and tier != "admin")  # fmt: skip

    app.state.image_caller = image_caller
