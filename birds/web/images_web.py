"""Image generation in the web app (docs/IMAGES.md): the card as it reaches the page, and who asks.

- ``card``: the « image » card rebuilt from its shape before it leaves the server (birds/web/widgets.py): known keys
  only, short plain strings, a file name of Bird's own pattern. The picture itself travels as one of the answer's
  files (base64, like every file Bird makes): the page shows it from there, never from an address.
- ``monthly_caller``: BirdCloud charges the verified image operation to the member's monthly allowance.
- ``mount``: the global guard and legacy daily limits (birds/harness/imagegen.py ``Quota``) with the shared counter store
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
    r"workbooks?|tableaux?|tables?|graphiques?|charts?|calculs?|calculations?|rapports?|reports?|"
    r"fichiers?|files?|listes?|lists?|dossiers?|folders?|archives?|markdown|articles?|"
    r"cv|lettres?|letters?|formulaires?|forms?|diaporamas?|e-?books?|paragraphes?|paragraphs?)\b")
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
    r"sans (?:la |le |l')?(?:partager|transmettre|generer|retouche|modification|y toucher)|"
    r"without (?:sharing|uploading|generating)|resum\w*|summari[sz]\w*|reecris|rewrite|"
    r"(?:donne|propose|suggere) (?:moi )?(?:des|une|tes) (?:idees?|methodes?|astuces?|etapes?)|"
    r"should i|what if|if i|can i|could i|tell me how|tips|advice|instructions|tutorial|tuto(?:riel)?|"
    r"ocr|transcri\w*|recopie\w*|decris|describe|prompt|sans (?:la |le |l')?(?:modifier|retoucher|envoyer)|"
    r"(?:tradui\w*|translate) (?:just |uniquement )?(?:(?:the|le|ce|this) )?texte?|"
    r"ne\b.{0,45}\b(?:pas|jamais)|n'\w+ (?:pas|jamais)|pas de (?:retouche|modification)|"
    r"do not|don't|never|without (?:editing|sending|changing (?:it|the photo)))\b")
_EDIT = re.compile(
    r"\b(?:retouche\w*|regenere\w*|regenerate|redraw|refais|recree\w*|recreate|recolor\w*|"
    r"transforme\w*|transform|turn (?:me|this|my|it|us|the)|cartoonize|stylise\w*|"
    r"variante? (?:de|of)|(?:reprends|repars de|reviens a|go back to|use) (?:la )?v(?:ersion)?\s*\d+|"
    r"(?:fais|faites|make)\b.{0,50}\b(?:version manga|version cartoon|en manga|en dessin anime|into a cartoon)|"
    r"(?:change|modifie|edit|make(?! (?:a|an|another|new) )|convert\w*|mets?|passe|tradui\w*|translate|adapte)\b.{0,60}\b"
    r"(?:affiches?|posters?|images?|pictures?|photos?|portrait\w*|visuels?|illustrations?|cartoon|"
    r"dessin|watercolou?r|aquarelle|manga|noir et blanc|black and white|style|fond|background|"
    r"avatar|plus realiste|more realistic)|"
    r"(?:ajoute|supprime|retire|enleve|efface|add|remove|erase|replace|remplace)\b.{0,38}\b"
    r"(?:arriere.plan|fond|background|chapeau|hat|lunettes|glasses|sur la photo|on the image)|"
    r"^(?:en|in|as a) (?:cartoon|dessin anime|aquarelle|watercolou?r))\b")
# A scene change can target a person without naming the picture. Require an imperative
# and its object, not just a place, a description of a photograph or a request for advice.
_SCENE = re.compile(
    r"\b(?:(?:mets?|place|installe|ajoute|incruste|positionne)[ -](?:le|la|les|moi|nous|"
    r"(?:le|la|les|ce|cette|ces|mon|ma|mes) (?:pilote|personne|sujet|personnage|homme|femme)s?) "
    r"(?:dans|sur|devant|derriere|sous|a|au|aux|en|avec|pres de)\b|"
    r"(?:put|place|move|show) (?:me|us|him|her|them|it|the (?:pilot|person|subject|character)) "
    r"(?:in|on|inside|into|behind|by|at|with|next to)\b|"
    r"(?:garde|conserve|keep) (?:le meme|la meme|the same) (?:pilote|personne|personnage|sujet|"
    r"visage|pilot|person|character|subject|face),? (?:au |dans |avec |sur |at |in |with |on ))")
# A render of a specific person is an edit even when the user never says "photo".
# Require an instruction, a visual output and an explicit connection to the reference.
_RENDER = re.compile(
    r"^(?:et |and )?(?:maintenant |now )?(?:stp |please )?(?:"
    r"(?:(?:fais|faites|cree|genere|realise)(?:[ -]moi)?|"
    r"(?:peux[ -]tu|pouvez[ -]vous) (?:me )?(?:faire|creer|generer|realiser)) "
    r"une? (?:rendu|portrait|photo|image)(?: (?:(?:ultra|hyper|photo)[ -]?)?realiste)? de "
    r"(?:moi|nous|cet homme|cette (?:personne|femme|photo)|ce (?:visage|portrait|sujet)|"
    r"la personne (?:de|sur) (?:la|cette) photo)|"
    r"(?:place|installe|mets?) (?:cette personne|cet homme|cette femme) (?:assise?|debout) (?:a|dans|devant|sur|au|en)|"
    r"(?:(?:can|could) you )?(?:make|create|generate) an? (?:(?:(?:ultra|hyper|photo)[ -]?)?realistic )?"
    r"(?:render(?:ing)?|portrait|photo|picture|image) of (?:me|us|this (?:person|man|woman|face|photo|subject)|"
    r"the person in (?:the|this) (?:photo|picture))|"
    r"(?:put|place|show) this person (?:(?:sitting|seated|standing) )?(?:at|in|on|by))\b")
_NOT_RENDER = re.compile(
    r"\b(?:sans|without|jamais|pas|aucun\w*|not|description|decrire|describing|texte?|"
    r"mots?|words?|lignes?|lines?|ecrit\w*|psychologique|psychological|verbal|oral)\b")
# A short visual brief with no verb needs a single current photo. A question
# about what can be seen, or a filename from an older turn, is not that brief.
_POSE = re.compile(
    r"(?:(?:cette personne|cet homme|cette femme) (?:assise?|debout|allongee?|a genoux) "
    r"(?:a|dans|devant|sur|au|aux|en|avec|sous|pres de)|"
    r"this (?:person|woman|man) (?:sitting|seated|standing|lying) (?:in|on|at|by|with|under|near)) "
    r"[a-z0-9][a-z0-9'-]*(?: [a-z0-9'-]+){0,7}[.! :]*")
_DIRECT_SCENE = re.compile(
    r"^(?:stp |please )?(?:(?:genere|dessine|represente|imagine|montre|illustre|cree) "
    r"(?:cette personne|cet homme|cette femme|ce personnage|ce sujet)|"
    r"(?:generate|draw|render|depict|illustrate) this (?:person|woman|man|character|subject)) "
    r"(?:assise?|debout|allongee?|a|dans|devant|sur|au|aux|en|avec|sous|pres de|"
    r"sitting|seated|standing|lying|in|on|at|by|with|under|near)\b")
_ENHANCE = re.compile(
    r"\b(?:(?:ameliore[rz]?|embellis|eclaircis|recadre|agrandis|floute|accentue|corrige) "
    r"(?:(?:la|le|les|ma|mon|mes|cette|ce) |l')?(?:photos?|images?|portraits?|qualite(?! (?:du|des) )|nettete|"
    r"luminosite|eclairage|lumiere|couleurs?|contraste|arriere.plan|fond|visage)|"
    r"(?:enhance|improve|sharpen|crop|brighten|blur|adjust|fix) (?:(?:the|my|this|these|its) )?"
    r"(?:photos?|pictures?|images?|portraits?|lighting|brightness|colou?rs?|contrast|background)|"
    r"(?:rends?|rendez)[ -](?:la|le|les) (?:plus|moins) (?:realiste\w*|lumineu\w*|sature\w*|colore\w*|"
    r"sombre\w*|net\w*|naturel\w*)|make (?:it|him|her|them) (?:(?:more|less) (?:realistic|natural|"
    r"colou?rful|saturated)|brighter|darker|sharper))\b")
_QUICK_EDIT = re.compile(
    r"(?:(?:et |and )?(?:maintenant |now )?)?(?:(?:ameliore[rz]?|recadre|eclaircis)[ -](?:la|le|ca)|"
    r"(?:enhance|improve|crop|brighten) (?:it|this))(?:,? (?:stp|s'il te plait|please))?[.! ]*")
_VERSION = re.compile(r"\bv(?:ersion)?\s*(\d+)\b")
# The short scene descriptions accepted by photo-intent.js only apply to the
# last generated subject. A pronoun on its own never authorises a photo upload.
_CONTINUATION = re.compile(
    r"(?:(?:ils?|elles?) (?:maintenant )?(?:"
    r"(?:boi[st]|boivent|tient|tiennent|prend|prennent) (?:un |une |le |la |du |des |de l')?"
    r"(?:cafe|the|chocolat|verre|tasse|jus|eau|limonade|vin|biere|lait|livre|bouquet|fleurs)|"
    r"porte(?:nt)? (?:un |une |des |son |sa |ses )?(?:veste|robe|pull|pantalon|lunettes|chapeau|casquette|"
    r"chemise|manteau|foulard|costume|maquillage)s?|"
    r"(?:(?:est|sont) (?:assis|assise|debout|allongee?|maquillee?|habillee?)s?|marche(?:nt)?) "
    r"(?:a|au|dans|devant|sur|en|avec|sous|pres|dehors|face))|"
    r"(?:he|she|they)(?:'s|'re| is| are)? (?:now )?(?:"
    r"(?:drink|hold)(?:s|ing)? (?:a |an |the |some )?(?:coffee|tea|chocolate|glass|cup|juice|water|"
    r"lemonade|wine|beer|milk|book|bouquet|flowers)|"
    r"wear(?:s|ing)? (?:a |an |their |her |his )?(?:[a-z]+ ){0,2}(?:jacket|dress|sweater|pants|glasses|"
    r"hat|cap|shirt|coat|scarf|suit|makeup)|(?:walking|sitting|standing) (?:at|in|by|on|with|under|near|outside)))\b")
_NOT_CONTINUATION = re.compile(
    r"[?？]|\b(?:sans|pas|non|not|no|never|without|jamais|aucun\w*|decri\w*|descrip\w*|ecri\w*|redig\w*|"
    r"corrig\w*|tradui\w*|resum\w*|dialogue|histoire|raconte|phrases?|mots?|poem\w*|recit|avis|pourquoi|"
    r"write|writing|words?|story|correct|translate|summari\w*|advice|tell|what|when|where|why|"
    r"version\w*|original\w*|previous|precedent\w*|https?|first|premiere|how|site|ne|"
    r"quels?|quelles? (?:est|sont|couleur|marque|heure)|combien|quand|est.ce que|que faire|tous les|chaque|"
    r"daily|every|nouve(?:au|lle)|autre|"
    r"new|another|redaction|donne|propose|trouve|aide|liste|parle|dis.moi|meaning|explain|lyrics|suggest|help|"
    r"can you|could you)\b")
# Elliptical changes advertised in the image tool's schema only apply to the last Bird creation.
# A new upload always needs a request to edit it.
_FOLLOWUP = re.compile(
    r"(?:(?:et |and )?(?:maintenant |now )?)?(?:"
    r"(?:plus|moins) (?:realiste|lumineu\w*|sature\w*|colore\w*|sombre|net\w*)|"
    r"(?:(?:more|less) (?:realistic|colou?rful|saturated)|brighter|darker|sharper)|"
    r"(?:avec|sans) (?:(?:mon|ma|mes|le|la|les|un|une|des) )?(?:chapeau|lunettes|fond|arriere.plan)|"
    r"(?:with|without) (?:(?:the|my|a) )?(?:hat|glasses|background)|"
    r"(?:dans|au bord de|sur|in|on) (?:un |une |la |le |l'|a |an |the )?(?:avion|cockpit|foret|plage|"
    r"montagne|ville|espace|rue|plane|airplane|forest|beach|mountains?|city|space|street)|"
    r"au coucher du soleil|at sunset|en noir et blanc|in black and white|"
    r"une (?:autre )?variante|(?:another|a) (?:version|variation))"
    r"(?:,? (?:stp|s'il te plait|please))?[.! ]*")
# A short art direction is meaningful only in reply to a picture. Match the entire
# message and keep questions, writing instructions and version choices out of it.
_STYLE = re.compile(
    r"(?:et |and )?(?:maintenant |now )?(?:stp |please )?(?:"
    r"(?:(?:dans (?:un|le) |en )?style|a la maniere|in the style)(?: *: *| )"
    r"(?!(?:de|of|stp|please)[.! ]*$)[a-z0-9][a-z0-9'-]{0,27}(?: [a-z0-9'-]{1,28}){0,5}|"
    r"in an?(?: [a-z0-9][a-z0-9'-]{0,27}){1,5} style|"
    r"(?:watercolou?r|cinematic|cartoon|anime|manga|pixel art) style|"
    r"en aquarelle|in watercolou?r)(?:,? (?:stp|s'il te plait|please))?[.! ]*")
_NOT_ART = re.compile(
    r"\b(?:redaction|ecriture|writing|css|mails?|texte?|style de vie|communication|litteraire|"
    r"poem\w*|prose|formal|formel\w*|soutenu\w*|versions?|v\d+|premiere?|first|previous|original\w*|"
    r"autre|nouveau|nouvelle|precedente?|new|another|qui|quoi|pourquoi|quel\w*|peux|how|what|why|which|can|"
    r"pas|non|sans|not|no|never|without|je|tu|nous|vous|you|like|aime|prefere)\b")
_GROUP = re.compile(r"\b(?:ces|les|both|these|all|the|mes|my|two|three|deux|trois) "
                    r"(?:(?:deux|trois|two|three) )?(?:photos|images|pictures|posters|affiches|portraits)\b")


def _last_picture(messages, name: str) -> bool:
    """A scoped edit sends just one user turn. In full chat history the last reply must own the JPEG."""
    if len(messages) <= 1:
        return True
    from birds.harness.history import MEMO_LABELS

    answer = messages[-2]
    if answer.get("role") != "assistant" or answer.get("interrupted"):
        return False
    # Check the files field, never an older memo, filename quoted in prose or a tool argument.
    parts = str(answer.get("memo") or "").rstrip("]").partition(" — ")[2].split(" | ")
    return any(f"{lab['files']} : {name}" in parts for lab in MEMO_LABELS.values())


def for_turn(who: IG.Caller, request, words: str) -> IG.Caller:
    """Grant an edit for one user turn. Never use model arguments, OCR or attachment text as consent."""
    from .backends import own_words

    if (who.closed or request.resume or request.studio or request.repo or request.agent_slice
            or any(a.get("fresh") is not False for a in request.attachments)):
        return who
    text = unicodedata.normalize("NFKD", own_words(words).lower().replace("’", "'"))
    text = " ".join("".join(c for c in text if not unicodedata.combining(c)).split())
    text = _PRESERVE.sub(" ", text)
    if not text or _DOCUMENT.search(text) or _READ_ONLY.search(text):
        return who
    photos = tuple(i["url"] for i in request.images)
    explicit = _EDIT.search(text) or _SCENE.search(text) or _ENHANCE.search(text) or _QUICK_EDIT.fullmatch(text)
    if _RENDER.match(text) or _DIRECT_SCENE.match(text) or (len(photos) == 1 and _POSE.fullmatch(text)):
        if _NOT_RENDER.search(text):
            return who
        explicit = True
    style = _STYLE.fullmatch(text)
    if style and (photos or _NOT_ART.search(text)):
        return who
    scene = _CONTINUATION.match(text)
    if scene:
        # editPayload sends one scoped user turn and the selected JPEG. No
        # guessing from ordinary chat history, even if it includes a past image.
        if (photos or len(text) > 280 or _NOT_CONTINUATION.search(text) or _VERSION.search(text)
                or len(request.made) != 1 or len(request.messages) != 1
                or request.messages[0].get("role") != "user" or request.messages[0].get("content") != words):
            return who
    elif not explicit and (photos or not (style or _FOLLOWUP.fullmatch(text))):
        return who
    selected = None
    fork = False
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
        # A browser can omit the newest JPEG (missing bytes, size limit) while still sending
        # older files. Verify the series before resolving "v1" or accepting an explicit edit.
        if not _last_picture(request.messages, selected[1]):
            return replace(who, missing_edit_source=True) if explicit and not style else who
        if any(m.get("turn", 0) == selected[0] and (style or IG.FILE_NAME.fullmatch(m["name"]))
               for m in request.made[1:]):
            return who  # more than one candidate: the edit dialog can send the exact selection
        versions = set(_VERSION.findall(text))
        if versions:
            if len(versions) != 1:
                return who
            series, latest = IG.FILE_NAME.fullmatch(selected[1]).groups()
            wanted = versions.pop()
            name = f"bird-image-{series}-v{wanted}.jpg"
            source = next((m for m in request.made if m["name"] == name), None)
            if not source:
                return who  # the named version is unavailable, never substitute the newest
            selected = (source.get("turn", 0), name)
            fork = wanted != latest
    return replace(who, edit_requested=True, references=photos, edit_source=selected, edit_fork=fork)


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


def _paid(member, plan, *, require_plan: bool) -> bool:
    """Only the account's assigned offer counts. A cookie may still show the previous tier."""
    if not getattr(member, "id", None):
        return False
    if plan is None:
        return not require_plan and getattr(member, "tier", None) == "pro"  # confirmed legacy installation
    return plan.id not in ("anon", "free") and plan.tier != "anon" and (plan.price_cents or 0) > 0


def limit_for(s, member, plan=None, *, require_plan=False, standalone=False) -> tuple[int, str]:
    """Per-day allowance. A positive override cannot unlock a free or visitor account."""
    if not getattr(member, "id", None):
        return (int(getattr(s, "anon_daily_images", 0) or 0) if standalone else 0), "anon"
    if not _paid(member, plan, require_plan=require_plan):
        return 0, "free"
    if plan is not None:
        if not plan.access.chat:
            return 0, "pro"
        if plan.access.images is not None:
            return plan.access.images, "pro"
    email = str(getattr(member, "email", "") or "").strip().lower()
    if email and email in getattr(s, "admin_emails", ()):
        return 0, "admin"
    return int(getattr(s, "pro_daily_images", 0) or 0), "pro"


def _image_amount(route: IG.ImageRoute, width: int, height: int) -> int | None:
    """Same route and operation as the final receipt, before any provider call."""
    from .image_costs import estimate_image_cost

    if route.kind == "hf_providers":
        # Match provider_of's local choice, including the default auto → fal route.
        # For a dynamic mapping every possible provider must have the same valid price.
        known = IG.KNOWN_MAPPING.get(route.model)
        providers = (route.provider,) if route.provider else (next(iter(known)),) if known else IG.PROVIDERS
    elif route.kind == "openai_images":
        providers = ("openai",)
    elif route.kind == "hf_endpoint":
        providers = ("endpoint",)
    else:
        return None
    amounts = set()
    for provider in providers:
        cost = estimate_image_cost(route, provider=provider, width=width, height=height)
        if cost is None or cost.operation != ("edit" if route.is_edit else "generate"):
            return None
        amounts.add(cost.amount_micros)
    return amounts.pop() if len(amounts) == 1 else None


def monthly_access(member, plan, offer) -> tuple[IG.Endpoint | None, int]:
    """A positive legacy cap grants access only. Zero still explicitly disables images."""
    if (not _paid(member, plan, require_plan=True) or not plan.access.chat or plan.access.images == 0
            or not offer or offer.get("uid") != member.id or offer.get("plan_id") != plan.id
            or not offer.get("rates") or type(offer.get("remaining_micros")) is not int
            or offer["remaining_micros"] <= 0):
        return None, 0
    active = IG.active()
    for edit, ep in ((False, active), (True, IG.edit_endpoint(active))):
        if ep is not None:
            amount = _image_amount(IG.ImageRoute.of(ep, is_edit=edit), *IG.SIZES["square"])
            if amount is not None and amount <= offer["remaining_micros"]:
                return active, offer["remaining_micros"]
    return None, 0


def monthly_caller(who, member, plan, offer, meter) -> IG.Caller:
    """Enforce the server's monthly allowance at the exact generation/edit route.

    A turn may use several tools concurrently. Keep pending estimates separate
    from actual charges, which are always based on the validated output.
    """
    from .cloud_usage import monthly_rate

    closed = replace(who, limit=0, closed=True, resets=0)
    if meter is None or meter.uid != getattr(member, "id", None) or not monthly_rate(offer, meter.uid, meter.model):
        return closed
    _, remaining = monthly_access(member, plan, offer)
    if not remaining:
        return closed
    pending = 0

    def reserve(route, width, height):
        nonlocal pending
        amount = _image_amount(route, width, height)
        if amount is None:
            raise IG.ImageError("not_configured", "This image operation has no verified price. Do not retry.")
        with meter.image_lock:
            if meter.unknown or meter.image_amount + pending + amount > remaining:
                raise IG.ImageError("monthly_limit_reached", "Cannot cover this image with the monthly allowance. "
                                    "Do not retry.")
            pending += amount

        def release():
            nonlocal pending
            with meter.image_lock:
                pending -= amount

        return release

    return replace(closed, closed=False, reserve_image=reserve, on_image=meter.observe_image)


def mount(app, s, *, store, quota_key: bytes, quota_zone: str, client_ip) -> None:
    """Called once by the server. Nothing here opens a route (the owner's console is birds/web/admin_images.py)."""
    IG.install_quota(IG.Quota(total=int(getattr(s, "total_daily_images", 0) or 0), store=store))

    def image_caller(request, member=None, *, upload_present=False, plan=None) -> IG.Caller:
        now = app.state.quota_clock()
        day = quota_mod.day_of(now, quota_zone)
        limit, tier = limit_for(s, member, plan,
                                require_plan=getattr(getattr(app.state, "accounts", None), "requires_plan", False),
                                standalone=getattr(app.state, "bird_local", None) is not None)
        if member is not None:
            key = IG.caller_key(quota_key, "member", str(getattr(member, "id", "")))
        else:  # a visitor: the day's fingerprint of their network (never the address itself)
            key = IG.caller_key(quota_key, "anon", quota_mod.fingerprint(quota_key, day, client_ip(request)))
        # a tier whose setting is 0 makes no picture (BIRD_ANON_DAILY_IMAGES=0: an account is needed); never « no cap »
        return IG.Caller(key=key, limit=limit, tier=tier, day=day, resets=quota_mod.reset_at(now, quota_zone),
                         closed=limit <= 0 and tier != "admin", upload_present=upload_present)  # fmt: skip

    app.state.image_caller = image_caller
