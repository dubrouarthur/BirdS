"""Short follow-ups that re-use the previous turn's rich result: « et à Lyon ? », « et demain ? », « et en livres ? ».

The previous turn's widget is read from the memo the SERVER wrote after it (``history.memo``: « contexte :
get_weather {"place": "Lyon"} »), never from the model's text: the web app strips any memo the model imitates
(``strip_memo``) and only a memo that ends the assistant message is read. Its arguments are checked again here
(known tool, known keys, plain short strings, ISO currency codes), then only the slots the user's own words name
are replaced. A follow-up is short and made only of slots and filler words: « et à Lyon, combien de salariés ? »
leaves words unexplained and is not one. Pure functions, no I/O: see tests/test_followup.py.
"""

from __future__ import annotations

import json
import re

from birds.harness import intents

TOOLS = ("get_weather", "find_places", "convert_currency", "find_company", "clock", "lookup_entity")
LABEL = {"fr": "contexte", "en": "context"}
_KEYS = {
    "get_weather": ("place", "day"),
    "find_places": ("query", "near"),
    "convert_currency": ("from", "to", "amount"),
    "find_company": ("name",),
    "clock": ("cities", "mode"),
    "lookup_entity": ("name",),  # the person or the thing of the card: its own title (a namesake resolved)
}
_CTX = re.compile(r"(?:^|\|)\s*(?:contexte|context) : (?P<tool>[a-z_]+) (?P<args>\{[^|]*\})\s*(?:$|\|)")
_SAFE = re.compile(r"[^\[\]|<>{}\\\n\r\t\"]{1,80}")


def _clean_args(tool: str, args: object) -> dict | None:
    """Only known keys with plain values: anything else and the context is dropped whole."""
    if tool not in _KEYS or not isinstance(args, dict) or set(args) - set(_KEYS[tool]):
        return None
    out: dict = {}
    for k, v in args.items():
        if k == "amount":
            if not isinstance(v, int | float) or isinstance(v, bool) or not 0 < v < 1e13:
                return None
            out[k] = v
        elif k in ("from", "to"):
            if v not in intents.CURRENCIES:
                return None
            out[k] = v
        elif k == "cities":
            if not isinstance(v, list) or not 1 <= len(v) <= 4 or not all(isinstance(c, str) and _SAFE.fullmatch(c)
                                                                        for c in v):  # fmt: skip
                return None
            out[k] = list(v)
        elif k == "mode":
            if v not in ("time", "offset", "slot"):
                return None
            out[k] = v
        else:
            if not isinstance(v, str) or not _SAFE.fullmatch(v):
                return None
            out[k] = v
    return out or None


def memo_part(context: dict | None, lang: str) -> str:
    """« contexte : get_weather {"place": "Lyon"} » for history.memo, or ''."""
    if not context or context.get("tool") not in TOOLS:
        return ""
    args = _clean_args(context["tool"], context.get("args"))
    if not args:
        return ""
    return f"{LABEL['en' if lang == 'en' else 'fr']} : {context['tool']} {json.dumps(args, ensure_ascii=False)}"


def same_subject(prev: dict | None, tool: str, args: object) -> bool:
    """The model's own call re-asks the previous turn's rich result on the same subject (« elle a eu des enfants ? »
    after Marie Curie's card: lookup_entity {name: "Marie Curie"}). The follow-up is then the model's decision,
    grounded in the memo the server wrote: the routing hint yields to it (the regexes of ``resolve`` are only the
    cases known in advance)."""
    if not prev or prev.get("tool") != tool or tool == "clock" or not isinstance(args, dict):
        return False
    key = _KEYS[tool][0]
    a, b = str((prev.get("args") or {}).get(key) or ""), str(args.get(key) or "")
    fold = lambda t: " ".join(re.sub(r"\([^)]*\)", " ", t).casefold().split())  # noqa: E731
    return bool(fold(a)) and fold(a) == fold(b)


def context_of(steps, widgets=None) -> dict | None:
    """The rich result a follow-up can lean on: the last successful widget tool call of the turn, else the world
    clock the harness computed. Arguments only (never a tool result)."""
    for s in reversed(list(steps or [])):
        tool = getattr(s, "tool", None) or (s.get("tool") if isinstance(s, dict) else None)
        err = getattr(s, "error", None) if not isinstance(s, dict) else s.get("error")
        args = getattr(s, "arguments", None) if not isinstance(s, dict) else s.get("arguments")
        if tool == "lookup_entity" and not err:
            # the card's own title (« Pierre Martin (homme politique) », a namesake resolved): « et son âge ? » is
            # about that one; a person found on the web only keeps the name asked (her follow-up searches it again)
            info = (getattr(s, "info", None) if not isinstance(s, dict) else s.get("info")) or {}
            w = info.get("widget") if isinstance(info.get("widget"), dict) else {}
            name = ""
            if w and (w.get("kind") == "human" or w.get("about") == "founder"):
                name = str(w.get("title") or "")
            elif info.get("found") == 0 and info.get("person") and not info.get("homonyms"):
                name = str(info.get("asked") or "")
            got = _clean_args(tool, {"name": " ".join(name.split())[:80]}) if name else None
            if got:
                return {"tool": tool, "args": got}
            continue
        if tool in _KEYS and tool != "clock" and not err and isinstance(args, dict):
            keep = {k: v for k, v in args.items() if k in _KEYS[tool] and v not in (None, "")}
            got = _clean_args(tool, keep)
            if got:
                return {"tool": tool, "args": got}
    for w in reversed(list(widgets or [])):
        if isinstance(w, dict) and w.get("type") == "ask_place" and w.get("kind") in _KIND_KEYS:
            # « une pharmacie autour de moi » was answered with « près de quel lieu ? »: the reply is that place
            return {"tool": "find_places", "args": {"query": w["kind"]}}
        if isinstance(w, dict) and w.get("type") == "clock":
            names = [
                str(r.get("name") or "") for r in w.get("cities") or [] if isinstance(r, dict) and not r.get("user")
            ]
            got = _clean_args("clock", {"cities": names[:4], "mode": w.get("mode") or "time"})
            if got:
                return {"tool": "clock", "args": got}
    return None


def previous(history: list[dict] | None) -> dict | None:
    """The context of the LAST assistant message, read from the memo that ends it (or its ``memo`` field)."""
    last = next((m for m in reversed(history or []) if m.get("role") in ("assistant", "user")), None)
    if not last or last.get("role") != "assistant":
        return None
    for text in (last.get("memo"), last.get("content")):
        text = str(text or "").rstrip()
        start = max(text.rfind("[Mémo de ce tour —"), text.rfind("[Memo of this turn —"))
        if start < 0 or not text.endswith("]"):
            continue
        c = _CTX.search(text[start + 1 : -1].split("—", 1)[1])
        if not c:
            return None
        try:
            args = json.loads(c.group("args"))
        except ValueError:
            return None
        got = _clean_args(c.group("tool"), args)
        return {"tool": c.group("tool"), "args": got} if got else None
    return None


def from_summary(context: str) -> dict | None:
    """The previous turn's call from the router's summary (« contexte : get_weather {…} | demande : … »), checked
    like ``previous`` (known tool, known keys, plain values), else None."""
    c = _CTX.search(context or "")
    if not c:
        return None
    try:
        args = json.loads(c.group("args"))
    except ValueError:
        return None
    got = _clean_args(c.group("tool"), args)
    return {"tool": c.group("tool"), "args": got} if got else None


# « ok », « merci ! », « super, merci », "thanks", "got it": an acknowledgment asks for nothing, never a module (live
# 02/12: « ok » re-ran the previous turn's weather, map, rate, company and chart). « oui » / "yes" are not here: they
# may accept something the answer offered.
ACK = re.compile(
    r"^\W*(?:(?:ok(?:ay|é|ey)?|d'acc(?:ord)?|dac|merci(?:\s+(?:beaucoup|bien|bcp|infiniment|encore))?|super|parfait|"
    r"top|g[ée]nial|cool|nickel|impec(?:cable)?|entendu|bien\s+re[çc]u|re[çc]u|not[ée]|vu|compris|[çc]a\s+marche|"
    r"tr[èe]s\s+bien|c'est\s+(?:bon|not[ée]|parfait|top|super|clair)|thanks?(?:\s+(?:you|a\s+lot|so\s+much))?|thx|ty|"
    r"great|nice|perfect|awesome|got\s+it|sounds\s+good|understood|noted|alright|all\s+right|fine|cheers|"
    r"good|bien|ok\s+merci)[\s,.!…:;)]*)+\W*$",
    re.I,
)

# the words that make a message a follow-up of one module, when the call's arguments come only from the previous
# turn: « et demain ? » (weather), « et en livres ? » (rate), « et des hôtels ? » (map). With none of them and no
# slot read by ``resolve``, the previous module is not run again (« la courbe d'apprentissage d'Excel est raide »).
_CUES = {
    "get_weather": r"m[ée]t[ée]o|weather|forecast|temps|beau|fait-il|il\s+fait|nuageux|orages?|cloudy|storm\w*|pr[ée]visions?|pluie|pleuv\w*|rain\w*|soleil|sunny|neige\w*|"
                   r"snow\w*|vent|wind\w*|temp[ée]ratures?|degr[ée]s|chaud|froid|hot|cold|parapluie|umbrella|demain|"
                   r"tomorrow|week-?end|lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|monday|tuesday|"
                   r"wednesday|thursday|friday|saturday|sunday|ce\s+soir|tonight|apr[èe]s-demain",
    "convert_currency": r"\d|devises?|currenc\w*|taux|rate|change|convert\w*|euros?|dollars?|livres?|pounds?|yens?|"
                        r"francs?|yuans?|€|\$|£|¥",
    "find_places": r"restaurants?|h[ôo]tels?|pharmacies?|caf[ée]s?|bars?|mus[ée]es?|parkings?|gares?|boulangeries?|"
                   r"magasins?|shops?|stores?|autour|pr[èe]s|proches?|à\s+c[ôo]t[ée]|coin|alentours|nearby|near|around|close|carte|plan|map|"
                   r"adresses?|address|o[ùu]|where|itin[ée]raire|y\s+aller|ouverts?|open|horaires?|hours",
    "find_company": r"salari[ée]s|effectifs?|employ\w*|chiffre\s+d'affaires|ca|revenue|turnover|si[èe]ge|"
                    r"headquarters|dirigeants?|ceo|pdg|siren|siret|cr[ée]{2}e|fond[ée]e|founded|bilan|r[ée]sultats?|"
                    r"comptes|capital|activit[ée]|naf|ape|adresse|address|entreprise|soci[ée]t[ée]|company",
    "clock": r"heures?|time|d[ée]calage|fuseau|offset|cr[ée]neau|slot|horaires?|quelle\s+heure|what\s+time|"
             r"\d{1,2}\s*h|am|pm",
    "images": r"images?|photos?|pictures?|illustrations?|visuels?|montre|show",
}
# « encore », « d'autres ? », "more", "another one": the same module again, whatever it is (a reply made of these words
# alone, after a module, asks for more of it)
MORE = re.compile(
    r"^\W*(?:(?:et|and|ok|okay)\W+)?(?:encore(?:\s+(?:une?|des|plus))?|d'autres|une?\s+autre|plus|more|another(?:\s+one)?|"
    r"other\s+ones|again|one\s+more|la\s+suite|suivante?s?|next)(?:\s+(?:svp|stp|please|s'il\s+te\s+pla[iî]t|"
    r"s'il\s+vous\s+pla[iî]t))?\W*$",
    re.I,
)
_CUE_RE = {k: re.compile(r"(?<![\w'])(?:" + v + r")(?![\w])", re.I) for k, v in _CUES.items()}
_ISO = re.compile(r"\b[A-Z]{3}\b")


def cue(tool: str, text: str) -> bool | None:
    """True / False: the words do / do not name this module's slots; None: no list for this module (not checked)."""
    if tool == "lookup_entity":
        from birds.harness import person

        return person.follow_up(text)
    rx = _CUE_RE.get(tool)
    if rx is None:
        return None
    return bool(rx.search(text or "") or (tool == "convert_currency" and _ISO.search(text or "")))


# ---------------------------------------------------------------- reading the follow-up

_LEAD = re.compile(
    r"^(?:(?:ok|okay|d'accord|merci|super|parfait|top|thanks|great|cool)[\s,!.]+)?"
    r"(?:et\s+(?:pour|sinon|si|avec|du\s+coup)?|and\s+(?:for|what\s+about|how\s+about|with|in|if)?|"
    r"(?:pareil|idem|m[êe]me\s+chose|la\s+m[êe]me)\s+(?:pour|avec|à|a|en)?|same\s+(?:thing\s+)?for|"
    r"what\s+about|how\s+about|sinon|plut[ôo]t|maintenant|now|aussi)\b\s*",
    re.I,
)
# « non, plutôt à Lyon », « pas Paris, Lyon », « no, I meant London »: a correction of the previous ask leads with a
# « no » (or « pas <the old value>, ») and sometimes « je voulais dire »; what follows is read like any follow-up
_CORRECTION = re.compile(
    r"^(?:(?:non|nan|no|nope)\b[\s,!.]*|pas\s+(?!loin\b|maintenant\b|now\b)[\w'À-ÿ-]+(?:\s+[\w'À-ÿ-]+)?\s*,\s*)?"
    r"(?:(?:je\s+voulais\s+dire|je\s+parlais\s+d[eu']?|c'[ée]tait|I\s+meant|I\s+mean)\b\s*)?",
    re.I,
)
_FILL = frozenset(
    """à a au aux en in at for sur on de du des d' la le les l' the pour vers avec with alors plutôt plutot aussi
    sinon donc maintenant now too also instead then please stp svp merci ça ca quoi là-bas la-bas there là
    y fait il fera what how about pareil idem""".split()
)
_AROUND = re.compile(
    r"\b(?:autour(?:\s+d[eu']?)?|à\s+c[ôo]t[ée](?:\s+d[eu']?)?|pr[eè]s(?:\s+d[eu']?)?|pas\s+loin(?:\s+d[eu']?)?|"
    r"proches?(?:\s+d[eu']?)?|dans\s+le\s+coin|du\s+coin|à\s+proximit[ée](?:\s+d[eu']?)?|aux\s+alentours|"
    r"around(?:\s+there|\s+it)?|nearby|near\s+(?:there|it|by)|close\s+by|next\s+to\s+it|sur\s+place)",
    re.I,
)
_WX_WORD = re.compile(r"\b(?:la\s+)?(?:m[ée]t[ée]o|weather|forecast|temps|pr[ée]visions?)\b", re.I)
_KIND_ANY = re.compile(
    r"\b(?:(?:des|les|un|une|quelques|some|any|the|a)\s+)?(?:bons?\s+|good\s+)?" + intents._KIND + r"\b", re.I
)
_CUR_TO = re.compile(r"\b(?:en|in|to|into|vers)\s+(?P<to>" + intents._CUR + r")(?!\w)", re.I)
_AMOUNT = re.compile(r"(?<![\w.,])" + intents._AMT + r"(?:\s*(?P<cur>" + intents._CUR + r")(?!\w))?", re.I)
_CUR_ALONE = re.compile(r"^(?:les\s+|le\s+|la\s+|the\s+)?(?P<to>" + intents._CUR + r")$", re.I)


def _strip(text: str) -> str:
    t = " ".join(intents._POLITE.sub(" ", (text or "").replace("’", "'")).split()).strip(" ?!.,;:")
    t = _CORRECTION.sub("", t, count=1).strip(" ?!.,;:")
    for _ in range(2):
        t = _LEAD.sub("", t).strip(" ?!.,;:")
    return t


def _leftover(t: str) -> str:
    words = [w for w in re.split(r"\s+", t.strip(" ?!.,;:")) if w]
    while words and words[0].lower().strip(",") in _FILL:
        words.pop(0)
    while words and words[-1].lower().strip(",") in _FILL:
        words.pop()
    return " ".join(words).strip(" ,'")


def _named(place: str) -> bool:
    """A town or a named place, never a person, a document or an office notion."""
    if not place or len(place) > 60 or len(place.split()) > 4 or intents._NEVER.search(place):
        return False
    if intents._not_a_place(place) or all(w.lower() in intents.FIRST_NAMES for w in place.split()):
        return False
    if re.search(r"[\d,;:?!]", place) or all(w.lower() in _FILL for w in place.split()):
        return False
    # a proper name (« New York », « Aix-en-Provence », « Saint-Denis »), a known town typed in lowercase, or a
    # landmark of a named place (« gare de Lyon »): « Lyon combien de salariés » is none of them
    return bool(_PROPER.fullmatch(place)) or intents.known_place(place) or bool(
        intents._LANDMARK.match(place) and _PROPER.search(place) and len(place.split()) <= 4
        and re.fullmatch(r"[\wÀ-ÿ'-]+(?:\s+(?:de|du|des|d'|la|le|l')?\s*[A-ZÀ-Ý][\wÀ-ÿ'-]*)+", place)
    )


_PROPER = re.compile(r"[A-ZÀ-Ý][\wÀ-ÿ'-]*(?:\s+(?:(?:de|du|des|la|le|les|sur|en|d'|l'|of|the|upon)\s+)*[A-ZÀ-Ý][\wÀ-ÿ'-]*)*")


_KIND_KEYS = frozenset(k for _, k in intents.KINDS)


def _place_of(prev: dict) -> str:
    a = prev["args"]
    if prev["tool"] == "get_weather":
        return a.get("place", "")
    if prev["tool"] == "find_places":
        if a.get("near") and a.get("query", "").lower() in _KIND_KEYS:
            return a["near"]
        if a.get("near") or " ; " in a.get("query", "") or a.get("query", "").lower() in _KIND_KEYS:
            return ""  # a route, a list, or a kind with no place yet (« autour de moi »)
        return a.get("query", "")
    return ""


_WEEKDAY_DATE = re.compile(
    r"\b(?:lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|monday|tuesday|wednesday|thursday|friday|saturday|"
    r"sunday),?\s+(?:the\s+)?(?P<date>\d{1,2}(?:er|st|nd|rd|th)?\s+(?:janvier|f[ée]vrier|mars|avril|mai|juin|juillet|"
    r"ao[uû]t|septembre|octobre|novembre|d[ée]cembre|january|february|march|april|may|june|july|august|september|"
    r"october|november|december))\b", re.I)


def resolve(text: str, prev: dict | None, lang: str = "fr") -> intents.Intent | None:
    """The call a short follow-up asks for, given the previous turn's context, or None. For the world clock the
    Intent is ``clock`` with ``args = {"text": <a complete clock ask>}`` that the harness reads like the user's."""
    if not prev or prev.get("tool") not in TOOLS:
        return None
    if prev["tool"] == "lookup_entity":  # « et son âge ? », « où travaille-t-il ? »: the same person, by her title
        from birds.harness import person

        name = str(prev["args"].get("name") or "")
        return intents.Intent("lookup_entity", {"name": name}, keep_web=person.current(text)) \
            if name and person.follow_up(text) else None  # fmt: skip
    raw = " ".join((text or "").split())
    if not raw or len(raw) > 80 or "\n" in (text or ""):
        return None
    t = _strip(raw)
    if not t or len(t.split()) > 9:  # 9: « des hôtels près de la gare du Nord »; 7 past the place branch below
        return None
    tool, a = prev["tool"], dict(prev["args"])
    # slots in the user's words, each removed as it is read; whatever is left must be a place or nothing
    kind = ""
    # the reply to « près de quel lieu ? » (after « une pharmacie autour de moi ») is the place, whole: « à la gare
    # de Lyon » is not a search for stations
    asked = tool == "find_places" and not a.get("near") and a.get("query", "").lower() in _KIND_KEYS
    # « et près de la gare du Nord ? » after « pharmacies près de la gare de Lyon »: what follows « près de » is the
    # place, whole, landmark included; a kind is only read before it (« et des hôtels près de la gare du Nord ? »)
    near = _AROUND.search(t)
    tail = _leftover(t[near.end() :]) if near else ""
    if near and tail and _named(tail) and tool in ("find_places", "get_weather"):
        m = None if asked else _KIND_ANY.search(t[: near.start()])
        if m:
            kind = intents._kind_of(m.group("kind"))
        t, there = t[: near.start()], tail
        t = (t[: m.start()] + " " + t[m.end() :]).strip() if m else t
        if _leftover(t):
            return None  # words before « près de » that are not a kind: an ordinary request
        if not kind and (tool != "find_places" or a.get("query", "").lower() not in _KIND_KEYS):
            return None  # « et près de la gare du Nord ? » after the weather or a named place: ambiguous
        return intents.Intent("find_places", {"query": kind or a["query"], "near": there}, keep_web=False, mode="near")
    if len(t.split()) > 7:
        return None
    m = None if asked else _KIND_ANY.search(t)
    if m:
        kind = intents._kind_of(m.group("kind"))
        t = (t[: m.start()] + " " + t[m.end() :]).strip()
    around = bool(_AROUND.search(t))
    t = _AROUND.sub(" ", t)
    wx = bool(_WX_WORD.search(t))
    t = _WX_WORD.sub(" ", t)
    day = ""
    # « et le mardi 24 novembre à Lyon ? » (the weather card's « Et le lendemain ? », followups.js): the date says the
    # day, the weekday before it is read with it, never left over as an unknown place (audit 4)
    t = _WEEKDAY_DATE.sub(r"\g<date>", t)
    d = intents._WX_DAY.search(t)
    if d:
        day = " ".join(d.group(0).split())
        t = (t[: d.start()] + " " + t[d.end() :]).strip()
    to = amount = cur = ""
    c = _CUR_TO.search(t)
    if c:
        to = intents.currency_code(c.group("to"))
        t = (t[: c.start()] + " " + t[c.end() :]).strip()
    elif tool == "convert_currency" and _CUR_ALONE.match(_leftover(t)):
        to = intents.currency_code(_CUR_ALONE.match(_leftover(t)).group("to"))
        t = ""
    n = _AMOUNT.search(t) if tool == "convert_currency" else None
    if n:
        amount = intents.parse_amount(n.group("amt"))
        cur = intents.currency_code(n.group("cur") or "")
        t = (t[: n.start()] + " " + t[n.end() :]).strip()
    place = _leftover(t)
    if place and not _named(place):
        return None  # words that are not slots: an ordinary request, never a follow-up
    if tool == "convert_currency":
        if kind or day or wx or around or place or not (to or amount):
            return None
        args = dict(a)
        if amount:
            args["amount"] = amount
        if cur:
            args["from"] = cur
        if to:
            args["to"] = to
        if args["from"] == args["to"]:
            args["to"] = a["from"] if a["from"] != args["from"] else ("EUR" if args["from"] != "EUR" else "USD")
        return intents.Intent("convert_currency", args, keep_web=False) if args != a else None
    if to or amount:
        return None
    if tool == "clock":
        if kind or day or wx or around or not place:
            return None
        cities = [c for c in a.get("cities", []) if c.lower() != place.lower()]
        if a.get("mode") == "slot":
            ask = f"créneau commun entre {', '.join(cities[:3])} et {place}" if cities else f"heure locale à {place}"
        elif a.get("mode") == "offset":
            ask = f"décalage horaire avec {place}"
        else:
            ask = f"quelle heure est-il à {place}"
        return intents.Intent("clock", {"text": ask}, keep_web=False)
    if tool == "find_company":
        if kind or day or wx or around or not place or intents.known_place(place) or not place[:1].isupper():
            return None
        return intents.Intent("find_company", {"name": place}, keep_web=False)
    where = place or _place_of(prev)
    if kind:  # « et des restaurants autour ? », « et les hôtels à Lyon ? »
        if day or wx or not where or (not place and not around and tool != "find_places"):
            return None
        return intents.Intent("find_places", {"query": kind, "near": where}, keep_web=False, mode="near")
    if tool == "get_weather" or wx:
        if around or not where or not (place or day or (wx and tool != "get_weather")):
            return None
        args = {"place": where}
        day = day or (a.get("day", "") if tool == "get_weather" and place else "")
        if day and not re.fullmatch(r"(?:aujourd'hui|today)", day, re.I):
            args["day"] = day
        return intents.Intent("get_weather", args, keep_web=False)
    # find_places: « et à Lyon ? » moves the same search; « et la tour Eiffel ? » looks up a new place
    if day or around or not place:
        return None
    if a.get("query", "").lower() in _KIND_KEYS:  # « et à Lyon ? » after « pharmacies près de … » or « … de moi »
        return intents.Intent("find_places", {"query": a["query"], "near": place}, keep_web=False, mode="near")
    if a.get("near") or " ; " in a.get("query", ""):
        return None  # a route or a list: « et à Lyon ? » is ambiguous
    return intents.Intent("find_places", {"query": place}, keep_web=False, mode="where")


# ---------------------------------------------------------------- « en camembert plutôt » after a chart

_CHART_TYPE = re.compile(
    r"^(?:(?:et|and|ok|plut[ôo]t|maintenant|now|instead|alors)\s+)*(?:(?:refais|refaites|remets|mets|passe|"
    r"transforme|redo|make|show|turn)(?:[- ](?:le|la|les|moi|it|that))?\s+)?(?:(?:le|la|ce|it|that|this)\s+)?(?:(?:chart|graph)\s+)?"
    r"(?:(?:en|in|as|into|sous\s+forme\s+(?:de|d')|version|format)\s+)?(?:(?:un|une|a|an)\s+)?"
    r"(?:graphique\s+|chart\s+|graph\s+|diagramme\s+)?(?:en\s+)?"
    r"(?P<kind>courbes?|lignes?|barres?|b[âa]tons|camemberts?|secteurs|histogrammes?|donuts?|anneau|lines?|bars?|"
    r"pies?|columns?|colonnes)(?:\s+(?:chart|graph))?(?:\s+(?:plut[ôo]t|instead|alors|maintenant|now|stp|svp|"
    r"please|merci))*$",
    re.I,
)


def chart_retype(text: str) -> bool:
    """« en camembert plutôt », « et en courbe ? », « plutôt en barres », « as a pie chart »: only a chart type."""
    t = " ".join(intents._POLITE.sub(" ", (text or "").replace("’", "'")).split()).strip(" ?!.,;:")
    return bool(t) and len(t) <= 60 and bool(_CHART_TYPE.match(t))


# ---------------------------------------------------------------- « trie par valeur », « ajoute une série » after a chart
# The chips under a chart (followups.js) and the same words typed: edits of the chart's own rows, made by the harness
# on the chart the server drew last turn (``previous_chart``: its structured data the app sends back, else the memo
# line), never rows re-typed by the model from a memo capped at history.CHART_CAP characters.

_LEAD_EDIT = r"^(?:(?:et|ok|okay|alors|maintenant|now|puis|then|and)[\s,]+)*"
_SORT = re.compile(
    _LEAD_EDIT + r"(?:trie|tri|classe|ordonne|range|sort|order|rank)(?:[- ](?:le|la|les|moi|it|them))?\b"
    r"(?P<rest>.{0,80})$",
    re.I,
)
_SORT_WHAT = re.compile(
    r"\b(?:valeurs?|values?|d[ée]croissante?s?|croissante?s?|ascending|descending|highest|lowest|biggest|smallest|"
    r"largest|plus (?:grand|petit|haut|bas|fort|faible)e?s?|ordre|order|taille|size|graphique|chart|barres?|bars?)\b",
    re.I,
)
_ASC = re.compile(r"\b(?:croissante?s?|ascending|lowest first|smallest first|du plus (?:petit|bas|faible))\b", re.I)
_DESC_WORD = re.compile(r"\bd[ée]croissante?s?\b", re.I)
# « trie le tableau », « trie mes mails »: another element than the chart
_OTHER_THING = re.compile(r"\b(?:tableau|table|tableur|feuille|sheet|liste|list|mails?|e-?mails?|fichiers?|files?|"
                          r"documents?|diapos?|slides?|lignes? du tableau)\b", re.I)
_TOP = re.compile(
    _LEAD_EDIT + r"(?:(?:ne\s+)?garde|conserve|montre|affiche|keep|show|only|just)?\s*(?:seulement|only|que|juste)?\s*"
    r"(?:les|the)?\s*(?:top\s*(?P<n1>\d{1,2})|(?P<n2>\d{1,2})\s+(?:premi[eè]r(?:e|s|es)?|plus\s+(?:grand|gros|fort|"
    r"[ée]lev[ée])e?s?|meilleur(?:e|s|es)?|first|largest|biggest|highest|top))\b.{0,40}$",
    re.I,
)
_TITLE = re.compile(
    _LEAD_EDIT + r"(?:(?:renomme|rebaptise|intitule)(?:\s+(?:le|ce)\s+(?:graphique|diagramme)|[- ](?:le|la|moi))?"
    r"\s+(?:en|par|:)?|(?:change|modifie|mets|remplace)\s+(?:le\s+)?titre(?:\s+du\s+(?:graphique|diagramme))?\s*"
    r"(?:en|par|:|pour)?|titre\s*:|rename(?:\s+(?:it|the\s+chart|this\s+chart))?\s+(?:to|as)?|(?:change|set)\s+the\s+"
    r"(?:chart\s+)?title\s+to|title\s*:|title\s+it)\s*(?P<title>.{2,80})$",
    re.I,
)
_SERIES = re.compile(
    _LEAD_EDIT + r"(?:ajoute|rajoute|add)\s+(?:une|la|a|the)?\s*(?:autre\s+|nouvelle\s+|seconde?\s+|another\s+|new\s+)?"
    r"(?:s[ée]rie|series)\b(?P<rest>.{0,300})$",
    re.I | re.S,
)


def chart_edit(text: str) -> dict | None:
    """The chart edit asked, or None: {"op": "sort", "desc": bool} | {"op": "top", "n": int} |
    {"op": "title", "title": str} | {"op": "series", "text": str}. A hint read in the user's words (the chips send
    exactly these sentences); the router decides whether a chart is made this turn."""
    t = " ".join(intents._POLITE.sub(" ", (text or "").replace("’", "'")).split()).strip()
    if not t or len(t) > 340:
        return None
    if m := _SERIES.match(t):
        rest = m.group("rest").strip(" .")
        rest = re.sub(r"^(?:au|du|to|in)\s+(?:graphique|diagramme|the\s+chart|chart)\b", "", rest, flags=re.I)
        rest = rest.strip(" :.")
        return {"op": "series", "text": rest} if re.search(r"\d", rest) else None  # its figures, or the model asks
    t = t.strip(" ?!.;")
    if len(t) > 120:
        return None
    if m := _TITLE.match(t):
        title = m.group("title").strip(" «»\"'“”:")
        ok = 2 <= len(title) <= 80 and not re.search(r"[<>{}\[\]|\\]", title)
        return {"op": "title", "title": title} if ok else None
    if m := _TOP.match(t):
        n = int(m.group("n1") or m.group("n2"))
        return {"op": "top", "n": n} if n >= 1 else None
    if (m := _SORT.match(t)) and (_SORT_WHAT.search(m.group("rest")) or not m.group("rest").strip()) \
            and not _OTHER_THING.search(m.group("rest")):  # fmt: skip
        from birds.harness.chartedit import ascending

        order = ascending(t)
        asc = order if order is not None else bool(_ASC.search(t)) and not _DESC_WORD.search(t)
        return {"op": "sort", "desc": not asc}
    return None


_CHART_TYPES = ("bar", "line", "pie")


def previous_chart(history: list[dict] | None) -> dict | None:
    """The chart the LAST assistant message showed, as the app sends it back (``chart``: the structured data the
    server drew, never the model's text), checked: a known type, 2 to 7 columns, 1 to 50 rows of a short label and
    numbers. None when there is none or it is malformed (the memo line is then read instead)."""
    last = next((m for m in reversed(history or []) if m.get("role") in ("assistant", "user")), None)
    if not last or last.get("role") != "assistant" or not isinstance(last.get("chart"), dict):
        return None
    c = last["chart"]
    cols, rows = c.get("columns"), c.get("rows")
    if c.get("type") not in _CHART_TYPES or not isinstance(cols, list) or not isinstance(rows, list):
        return None
    if not 2 <= len(cols) <= 7 or not 1 <= len(rows) <= 50:
        return None
    if not all(isinstance(x, str) and len(x) <= 80 for x in cols):
        return None
    clean = []
    for r in rows:
        if not isinstance(r, list) or len(r) != len(cols) or isinstance(r[0], bool):
            return None
        if not isinstance(r[0], str | int | float) or len(str(r[0])) > 80:
            return None
        if not all(v is None or (isinstance(v, int | float) and not isinstance(v, bool)) for v in r[1:]):
            return None
        clean.append([str(r[0]), *r[1:]])
    title = c.get("title") if isinstance(c.get("title"), str) else ""
    unit = c.get("unit") if isinstance(c.get("unit"), str) and len(c.get("unit")) <= 12 else ""
    out = {"title": title[:120], "type": c["type"], "columns": list(cols), "rows": clean}
    if unit:
        out["unit"] = unit
    return out


def chart_source(history: list[dict] | None) -> tuple[str, list[float]] | None:
    """(source, its numbers) of the chart the last assistant message showed: an edit of its rows keeps where they
    came from (« vos chiffres », a file, the web), instead of reading as figures of the model's own."""
    chart = previous_chart(history)
    if chart is None:
        return None
    last = next(m for m in reversed(history or []) if m.get("role") in ("assistant", "user"))
    src = last["chart"].get("source")
    if src not in ("request", "file", "web", "data", "example", "answer"):  # « model »: never vouched for again
        return None
    return src, [float(v) for r in chart["rows"] for v in r[1:] if v is not None]


def _series_values(text: str, rows: list[list]) -> tuple[str, list] | None:
    """(series name, one value per row) read in the user's words: « Objectif : 130, 140, 150 », « T1 130 ; T2 140 ;
    T3 150 » (labels in any order), « 130 140 150 ». None unless there is exactly one number per row."""
    from birds.harness.tools.chart import NotANumber, chart_number

    text = text.strip()
    name = ""
    head = re.match(r"^\s*(?P<name>[^:;,]{2,40}?)\s*:\s*(?P<rest>.+)$", text, re.S)
    if head and (re.search(r"[^\W\d_]", head.group("name")) or re.fullmatch(r"(?:19|20)\d\d", head.group("name"))):
        name, text = head.group("name").strip(" «»\"'"), head.group("rest")
    by_label = {}  # one number after each row label, in any order
    for r in rows:
        m = re.search(rf"(?<!\w){re.escape(str(r[0]))}\s*[:=]?\s*([-+]?\d[\d  .,]*)", text, re.I)
        if m:
            try:
                by_label[str(r[0])] = chart_number(m.group(1).strip(" .,"))[0]
            except NotANumber:
                pass
    if len(by_label) == len(rows) and all(v is not None for v in by_label.values()):
        return name, [by_label[str(r[0])] for r in rows]
    if not name:
        lead = re.match(r"^\s*(?P<name>[^\d:;,]{2,40}?)\s+(?=[-+]?\d)", text)
        if lead and not re.search(r"\b(?:avec|with|de|of|les|the|valeurs?|values?)$", lead.group("name"), re.I):
            name, text = lead.group("name").strip(), text[lead.end() :]
    if ";" in text:
        parts = [p for p in re.split(r"\s*;\s*", text) if p.strip()]
    else:
        parts = re.findall(r"[-+]?\d+(?:[.,]\d+)?", text)
    values = []
    for p in parts:
        try:
            v = chart_number(p.strip(" ."))[0]
        except NotANumber:
            return None
        if v is None:
            return None
        values.append(v)
    return (name, values) if len(values) == len(rows) else None


def apply_chart_edit(chart: dict, edit: dict, lang: str = "fr") -> dict | None:
    """The make_chart arguments of ``chart`` with ``edit`` applied, or None when it cannot be (a sort of one row, a
    series whose values do not match the rows, a 7th series). Pure; the tool validates the result again."""
    out = {**chart, "columns": list(chart["columns"]), "rows": [list(r) for r in chart["rows"]]}
    op = edit.get("op")
    if op in ("sort", "top"):
        if len(out["rows"]) < 2:
            return None
        known = [r for r in out["rows"] if r[1] is not None]
        known.sort(key=lambda r: r[1], reverse=edit.get("desc", True))
        out["rows"] = known + [r for r in out["rows"] if r[1] is None]
        if op == "top":
            n = int(edit.get("n") or 0)
            if not 1 <= n < len(out["rows"]):
                return None
            out["rows"] = out["rows"][:n]
        if out["type"] == "line":
            out["type"] = "bar"  # a curve through sorted labels would read as a trend that is not there
        return out
    if op == "title":
        out["title"] = edit["title"]
        return out
    if op == "series":
        if len(out["columns"]) >= 7:
            return None
        got = _series_values(edit.get("text") or "", out["rows"])
        if got is None:
            return None
        name, values = got
        n = len(out["columns"])
        out["columns"].append(name or (f"Series {n}" if lang == "en" else f"Série {n}"))
        for r, v in zip(out["rows"], values, strict=True):
            r.append(v)
        if out["type"] == "pie":
            out["type"] = "bar"  # a pie shows one series
        return out
    return None
