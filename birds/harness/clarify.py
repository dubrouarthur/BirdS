"""A clarifying question, decided by the model (« ask_user »).

When a request misses the one thing Bird needs to do it well (« fais un document sur la directive »: which one?
« trouve-moi un train pour Lyon »: which day?), the router answers, next to its modules, an optional ``ask``:
``{"question": "…?", "options": [2-4 short answers], "missing": "subject|date|place|data|audience|format|other"}``.
The harness checks it here (sizes, language, distinct options, nothing that looks like an instruction) and then
asks: no generation, the question as the answer and a card with the options, « Passer, fais au mieux » and a field
(birds/web/static/ask-user.js). The person's reply comes back as the next message and is read together with the
request it answers (``merge``); Bird never asks twice in a row.

The model decides. The rules below never trigger a question: they only drop one on known over-asking (a request
that already names its subject, its date or its place, a factual question, small talk, an attachment, a reply to
a question just asked, « fais au mieux »). Measured by the trigger bench (scripts/bench_clarify.py) and the router
dataset (scripts/router_data.py, family « clarify »).
"""

from __future__ import annotations

import re
import unicodedata

MISSING = ("subject", "date", "place", "data", "audience", "format", "other")
MAX_QUESTION = 140
MAX_OPTION = 40
MIN_OPTIONS, MAX_OPTIONS = 2, 4

# the fixed way out, never the model's words: « Passer, fais au mieux » sends this as the next message
SKIP = {"fr": "Fais au mieux sans plus de précisions.", "en": "Go ahead with your best guess."}
SKIP_LABEL = {"fr": "Passer, fais au mieux", "en": "Skip, use your best guess"}

# the rule shown to the router (system message, after the catalogue: static, it keeps the prompt's cached prefix)
RULE = {
    "fr": (
        'Question (rare) : si le message demande un travail mais qu\'il manque UNE information sans laquelle le '
        'résultat serait faux ou au hasard (sujet vague, date d\'un trajet, public…), ajoute "ask":{"question":"…?",'
        '"options":["2 à 4 réponses courtes"],"missing":"subject|date|place|data|audience|format|other"}. Jamais '
        "quand la demande est claire, pour une question de connaissance, une conversation, ou juste après une "
        "question de Bird."
    ),
    "en": (
        "Question (rare): if the message asks for work but ONE piece of information is missing without which the "
        'result would be wrong or a guess (vague subject, date of a trip, audience…), add "ask":{"question":"…?",'
        '"options":["2 to 4 short answers"],"missing":"subject|date|place|data|audience|format|other"}. Never when '
        "the request is clear, for a knowledge question, small talk, or right after a question from Bird."
    ),
}
# the router's fixed examples (router._FEW_SHOT): two asks and two clear look-alikes per language
EXAMPLES = {
    "fr": (
        ("Message : fais un document sur la directive",
         '{"modules":[{"tool":"office","args":{"kind":"document"}}],"agent":"auto","needs_web":false,"ask":'
         '{"question":"Sur quelle directive voulez-vous le document ?","options":["NIS2 (cybersécurité)",'
         '"CSRD (durabilité)","Directive Machines"],"missing":"subject"}}'),
        ("Message : trouve-moi un train pour Lyon", '{"modules":[],"agent":"off","needs_web":false,"ask":'
         '{"question":"Pour quel jour et depuis quelle gare ?","options":["Demain matin depuis Paris",'
         '"Ce week-end depuis Paris","Une autre date"],"missing":"date"}}'),
        ("Message : fais un document sur la directive NIS2", '{"modules":[{"tool":"office","args":{"kind":"document",'
         '"subject":"directive NIS2","research":"topic"}}],"agent":"auto","needs_web":true}'),
        ("Tour précédent : question de Bird : « Sur quelle directive ? » | demande : fais un document sur la "
         "directive\nMessage : fais un document sur la directive — CSRD", '{"modules":[{"tool":"office","args":{"kind":"document","subject":"CSRD",'
         '"research":"topic"}}],"agent":"auto","needs_web":true}'),
    ),
    "en": (
        ("Message: write a report on the regulation", '{"modules":[{"tool":"office","args":{"kind":"document"}}],'
         '"agent":"auto","needs_web":false,"ask":{"question":"Which regulation should the report cover?",'
         '"options":["GDPR","EU AI Act","DORA"],"missing":"subject"}}'),
        ("Message: find me a train to Lyon", '{"modules":[],"agent":"off","needs_web":false,"ask":{"question":'
         '"For which day, and from which station?","options":["Tomorrow morning from Paris","This weekend from '
         'Paris","Another date"],"missing":"date"}}'),
        ("Message: explain the GDPR", '{"modules":[],"agent":"off","needs_web":false}'),
        ("Previous turn: Bird asked : « Which regulation? » | request: write a report on the regulation\nMessage: "
         "write a report on the regulation", '{"modules":[{"tool":"office","args":{"kind":"document"}}],'
         '"agent":"auto","needs_web":false}'),
    ),
}  # fmt: skip


def schema() -> dict:
    """The ``ask`` field of the router's decision (catalog.decision_schema), optional."""
    return {
        "type": "object",
        "properties": {
            "question": {"type": "string", "minLength": 4, "maxLength": MAX_QUESTION},
            "options": {"type": "array", "items": {"type": "string", "minLength": 1, "maxLength": MAX_OPTION},
                        "minItems": MIN_OPTIONS, "maxItems": MAX_OPTIONS},
            "missing": {"type": "string", "enum": list(MISSING)},
        },
        "required": ["question", "options", "missing"],
        "additionalProperties": False,
    }  # fmt: skip


def fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


_BAD = re.compile(r"[\[\]{}<>|\\\n\r\t`]|https?://|www\.", re.I)
_FR_WORDS = re.compile(r"\b(?:quel(?:le)?s?|pour|sur|depuis|vous|votre|vos|de|du|des|la|le|les|quand|o[uù]|"
                       r"lequel|laquelle|combien|souhaitez|voulez|est-ce)\b", re.I)  # fmt: skip
_EN_WORDS = re.compile(r"\b(?:which|what|when|where|who|for|from|the|you|your|should|would|do|does|how)\b", re.I)


def _lang_of(q: str) -> str:
    fr, en = len(_FR_WORDS.findall(q)), len(_EN_WORDS.findall(q))
    return "fr" if fr > en else "en" if en > fr else ""


def _clean(v, cap: int) -> str | None:
    if not isinstance(v, str):
        return None
    v = " ".join(v.split()).strip()
    if not v or len(v) > cap or _BAD.search(v):
        return None
    from birds.harness import guard

    return None if guard.scan_injection(v) else v


def parse(raw, lang: str = "fr") -> tuple[dict | None, str]:
    """(ask, '') or (None, why): the shape the card can show, checked; nothing repaired by guessing."""
    if raw in (None, "", {}, []):
        return None, ""
    if not isinstance(raw, dict):
        return None, "ask is not an object"
    q = _clean(raw.get("question"), MAX_QUESTION)
    if q is None:
        return None, "question missing, too long or unsafe"
    if not q.endswith("?"):
        return None, "question does not end with « ? »"
    got = _lang_of(q)
    if got and got != ("en" if lang == "en" else "fr"):
        return None, "question not in the turn's language"
    opts = raw.get("options")
    if not isinstance(opts, list):
        return None, "options are not a list"
    out: list[str] = []
    for o in opts:
        o = _clean(o, MAX_OPTION)
        if o is None:
            return None, "an option is empty, too long or unsafe"
        o = o.rstrip(" .;")
        if fold(o) and fold(o) not in {fold(x) for x in out} and fold(o) not in (fold(SKIP["fr"]), fold(SKIP["en"])):
            out.append(o)
    if not MIN_OPTIONS <= len(out) <= MAX_OPTIONS:
        return None, "2 to 4 distinct options"
    missing = str(raw.get("missing") or "other").strip().lower()
    return {"question": q, "options": out, "missing": missing if missing in MISSING else "other"}, ""


# ---------------------------------------------------------------- the guard against over-asking (never a trigger)

_SKIP_WORDS = re.compile(
    r"\b(?:fais\s+(?:au\s+mieux|comme\s+tu\s+(?:veux|penses|le\s+sens))|faites\s+au\s+mieux|peu\s+importe|"
    r"n'importe\s+(?:la)?quel(?:le)?|comme\s+tu\s+veux|sans\s+plus\s+de\s+pr[ée]cisions?|choisis\s+(?:pour\s+moi|toi)|"
    r"best\s+guess|go\s+ahead|whatever|any(?:one|thing)?\s+(?:is\s+fine|will\s+do)|you\s+(?:choose|decide|pick)|"
    r"surprise\s+me|up\s+to\s+you)\b",
    re.I,
)
# a question of knowledge or a how-to: answered from what Bird knows, never with a question back
_KNOWLEDGE = re.compile(
    r"^\W*(?:(?:et|and|alors|so)\s+)?(?:c'est\s+quoi|qu'est[- ]ce|que\s+(?:veut|signifie|dit)|quel(?:le)?s?\s+(?:est|sont)|"
    r"pourquoi|comment\s+(?:fonctionne|marche|faire|on|je|puis)|explique|d[ée]finis|d[ée]finition|r[ée]sume[- ]moi|"
    r"parle[- ]moi|dis[- ]moi|qui\s+(?:est|a|était)|o[uù]\s+(?:est|se\s+trouve)|combien|"
    r"what(?:'s|\s+is|\s+are|\s+does)|why|how\s+(?:does|do|to|can|is)|explain|define|tell\s+me\s+about|who\s+(?:is|was)|"
    r"where\s+is|summari[sz]e)\b",
    re.I,
)
_DECLINE = re.compile(r"^\W*(?:non|no|nope|pas\s+(?:maintenant|besoin|la\s+peine)|not\s+now|c'est\s+(?:not[ée]|bon)|"
                      r"[çc]a\s+ira|that's\s+(?:all|fine|it))\b", re.I)  # fmt: skip
# the verbs of a piece of work asked (a question with none of them is answered, never asked back)
_WORK = re.compile(
    r"\b(?:fai[st]|faire|r[ée]dige\w*|[ée]cri[st]|[ée]crire|pr[ée]pare\w*|cr[ée]e[rsz]?|trouve\w*|cherche\w*|"
    r"organise\w*|planifie\w*|r[ée]serve\w*|g[ée]n[èe]re\w*|propose\w*|compose\w*|con[çc]oi[st]|"
    r"make|write|draft|prepare|create|find|book|plan|build|design|generate|organi[sz]e)\b",
    re.I,
)
_DATE = re.compile(
    r"\b(?:\d{1,2}(?:er)?\s*(?:/|\.|-|\s)\s*(?:\d{1,2}|janv\w*|f[ée]vr\w*|mars|avr\w*|mai|juin|juil\w*|ao[uû]t|sept\w*|"
    r"oct\w*|nov\w*|d[ée]c\w*|jan\w*|feb\w*|apr\w*|may|jun\w*|jul\w*|aug\w*|sep\w*|dec\w*)|"
    r"aujourd'hui|demain|apr[èe]s[- ]demain|ce\s+(?:soir|matin|week-?end)|cette\s+semaine|la\s+semaine\s+prochaine|"
    r"lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|today|tomorrow|tonight|this\s+(?:weekend|week|evening)|"
    r"next\s+(?:week|monday|tuesday|wednesday|thursday|friday|saturday|sunday)|monday|tuesday|wednesday|thursday|"
    r"friday|saturday|sunday|\d{1,2}\s*h(?:\s*\d{2})?|\d{1,2}(?::\d{2})?\s*(?:am|pm)|20\d\d)\b",
    re.I,
)
# a named thing after the first word: a capitalised word, an acronym, a figure or a quoted title
_NAMED = re.compile(r"(?<!^)(?<![.!?]\s)\b(?:[A-ZÉÈÀÂÎÔÛ][\wÀ-ÿ'-]{1,}|[A-Z0-9]{2,}\w*)|«[^»]{2,}»|\"[^\"]{2,}\"|\d")
_GENERIC_CAPS = {"je", "j", "tu", "il", "elle", "on", "nous", "vous", "i", "fais", "fait", "make", "write", "bird",
                 "merci", "please", "stp", "svp", "ok", "bonjour", "hello", "hi", "i ll", "i m", "i d", "i ve"}  # fmt: skip
_DATA = re.compile(r":\s*\S.{12,}|\d+(?:[.,]\d+)?\s*(?:%|€|\$|k€|m€|eur|usd|euros?|dollars?)|\n.{8,}", re.I | re.S)


def _named(text: str) -> bool:
    for m in _NAMED.finditer(text or ""):
        w = m.group(0)
        if w[:1].isdigit() or w[:1] in "«\"" or fold(w) not in _GENERIC_CAPS:
            return True
    return False


def overasked(text: str, ask: dict, *, context: str = "", attached: bool = False, modules=(), history=None) -> str:
    """'' or why this question is a known over-ask: dropped, the turn goes on as if none was asked. A guard only:
    it never makes a question appear."""
    from birds.harness import turnchecks

    t = " ".join((text or "").split())
    if attached:
        return "an attachment brings the material"
    if asked_before(context) or previous_question(history):
        return "right after a question from Bird"
    if _SKIP_WORDS.search(t):
        return "the user said to go ahead"
    from birds.harness import followup

    if not t or turnchecks.small_talk(t, history) or followup.ACK.match(t) or _DECLINE.match(t):
        return "small talk, a thanks or a no"
    if t.endswith("?") and not _WORK.search(t):
        return "a question to answer, no work asked"
    if len(t.split()) > 30:
        return "a long request carries its own details"
    if _KNOWLEDGE.match(t):
        return "a knowledge question or a how-to"
    for c in modules or ():
        tool, args = getattr(c, "tool", ""), getattr(c, "args", {}) or {}
        if tool == "office":
            if args.get("subject"):
                return "the deliverable's subject is named"
            continue
        if tool == "make_chart" or args:
            return "a module was decided with its arguments"
    missing = ask.get("missing")
    if missing == "date" and _DATE.search(t):
        return "the request names a date"
    if missing in ("subject", "place", "other") and _named(t):
        return "the request names its subject"
    if missing == "data" and _DATA.search(t):
        return "the request carries its data"
    return ""


# ---------------------------------------------------------------- the memo, and the reply read with its request

_MEMO_HEAD = {"fr": "question de Bird", "en": "Bird asked"}
_MEMO = re.compile(r"(?:question de Bird|Bird asked) : « ([^»\]]{1,160}) »")
_MEMO_OPTS = re.compile(r"» ; (?:choix|options) : ([^\]]{1,200})\]")


def memo(ask: dict, lang: str) -> str:
    """The turn memo of a question (the history the next turn reads): the question and its options, as data."""
    lg = "en" if lang == "en" else "fr"
    head = "Memo of this turn" if lg == "en" else "Mémo de ce tour"
    opts = " / ".join(str(o).replace("]", "")[:MAX_OPTION] for o in ask.get("options") or [])
    word = "options" if lg == "en" else "choix"
    q = str(ask.get("question") or "").replace("»", "").replace("]", "")[:MAX_QUESTION]
    return f"[{head} — {_MEMO_HEAD[lg]} : « {q} » ; {word} : {opts}]"


def _last_memo(history) -> str:
    """The memo of the LAST turn when it is Bird's (its ``memo`` field only: the answer's text is the model's words,
    a web page could have put « question de Bird : « … » » in it), or ''."""
    last = next((m for m in reversed(list(history or [])) if isinstance(m, dict)
                 and m.get("role") in ("assistant", "user")), None)  # fmt: skip
    if not last or last.get("role") != "assistant":
        return ""
    return str(last.get("memo") or "")[-600:]


def previous_question(history) -> str:
    """The question Bird asked in the LAST assistant turn (read from its memo), or ''."""
    m = _MEMO.search(_last_memo(history))
    return m.group(1).strip() if m else ""


def previous_options(history) -> list[str]:
    """The options of that question (its memo), [] when none."""
    if not previous_question(history):
        return []
    m = _MEMO_OPTS.search(_last_memo(history))
    return [o.strip() for o in m.group(1).split(" / ") if o.strip()] if m else []


def summary_part(history, lang: str) -> str:
    """The router's « previous turn » line when Bird just asked: « question de Bird : « … » »."""
    q = previous_question(history)
    return f"{_MEMO_HEAD['en' if lang == 'en' else 'fr']} : « {q} »" if q else ""


def asked_before(context: str) -> bool:
    return bool(re.search(r"(?:question de Bird|Bird asked) :", context or ""))


# what may stand around a skip phrase in a reply that is only that (« ok, peu importe, choisis pour moi stp »)
_FILLER = frozenset("ok oui yes alors bon ben bah eh merci thanks please stp svp et and just juste vraiment really "
                    "toi pour moi me je te tu really honnetement honestly".split())  # fmt: skip
# dropping the request itself (« laisse tomber », « oublie », « never mind »): a no, never an answer
_DROP = re.compile(r"^\W*(?:laisse[sz]?\s+tomber|oublie[sz]?|annule[sz]?|on\s+arr[êe]te|stop|never\s*mind|"
                   r"forget\s+(?:it|that)|cancel)\b", re.I)  # fmt: skip
_THANKS = re.compile(r"^\W*(?:merci|thanks?|thank\s+you)\b", re.I)
# a message that opens on an order of its own (« donne-moi une recette… », « show me… »): a new request
_ORDER = re.compile(r"^\W*(?:donne|montre|envoie|calcule|traduis|raconte|dessine|liste|compare|ajoute|"
                    r"give|show|send|tell|translate|calculate|compute|draw|list|compare|add)(?:[- ]?(?:moi|me|nous|us)\b|\s)",
                    re.I)  # fmt: skip


def is_skip(said: str) -> bool:
    """« fais au mieux »: the fixed sentence of the card's « Passer » button, or a short reply that is ONLY a skip
    phrase (« peu importe », « whatever », « choisis pour moi »). A skip phrase inside an answer (« samedi, peu importe
    l'heure ») is part of that answer, never a skip."""
    t = " ".join(str(said or "").split())
    if not t:
        return False
    if fold(t) in (fold(SKIP["fr"]), fold(SKIP["en"])):
        return True
    if len(t.split()) > 8 or not _SKIP_WORDS.search(t):
        return False
    return all(w in _FILLER for w in fold(_SKIP_WORDS.sub(" ", t)).split())


def reads_as_answer(said: str, options=()) -> bool:
    """Whether the message after a question reads as its answer (a known non-answer is passed as it is, and the
    router, which sees « question de Bird : … » in the previous turn, decides what it is). One of the options, or a
    short reply with no request of its own: never a no, a thanks, small talk, a new question or a new piece of work
    (« fais plutôt une présentation sur la CSRD »). A safety net around the model's reading, never a trigger."""
    t = " ".join(str(said or "").split())
    if not t:
        return False
    if fold(t) in {fold(o) for o in options or ()}:
        return True
    from birds.harness import followup, turnchecks

    if followup.ACK.match(t) or turnchecks.small_talk(t) or _DROP.match(t):
        return False
    if (_DECLINE.match(t) or _THANKS.match(t)) and not (_named(t) or _DATE.search(t)):
        # « non laisse tomber », « merci, je reviendrai »; « non, la CSRD » answers
        return False
    if t.endswith("?") and (len(t.split()) > 3 or _KNOWLEDGE.match(t) or _WORK.search(t)):
        return False  # a question of its own (« Quel temps fait-il à Lyon demain ? »)
    if _WORK.search(t) or _KNOWLEDGE.match(t) or _ORDER.match(t):
        return False  # a request of its own: its own words, its own plan
    return len(t.split()) <= 20


def merge(history, answer: str, lang: str = "fr") -> str:
    """The words this turn is read with: the request Bird asked about, with the person's answer (« fais un document
    sur la directive — NIS2 »: no colon, so the deliverable's title keeps the answer); « fais au mieux » keeps the
    request as it was. ``answer`` alone when the previous turn was not a question, or when the message is not an
    answer (a no, a thanks, a new request: ``reads_as_answer``)."""
    if not previous_question(history):
        return answer
    users = [m for m in list(history or []) if isinstance(m, dict) and m.get("role") == "user"]
    before = " ".join(str(users[-1].get("content") or "").split())[:600] if users else ""
    said = " ".join(str(answer or "").split())
    if not before or not said:
        return answer
    if is_skip(said):
        return before
    if not reads_as_answer(said, previous_options(history)):
        return answer
    return f"{before.rstrip(' .?!')} — {said[:300]}"


def card(ask: dict, lang: str, words: str = "") -> dict | None:
    """The « ask_user » card: the checked question and options, the fixed « skip » option, the person's own words.
    Built again here from the shape only (never trusted as it came)."""
    lg = "en" if lang == "en" else "fr"
    got, _why = parse({k: ask.get(k) for k in ("question", "options", "missing")}, lg) if isinstance(ask, dict) \
        else (None, "")  # fmt: skip
    if got is None:
        return None
    return {"type": "ask_user", "v": 1, "question": got["question"], "options": got["options"],
            "missing": got["missing"], "skip": SKIP[lg], "lang": lg,
            "ask": " ".join(str(words or "").split())[:160]}  # fmt: skip
