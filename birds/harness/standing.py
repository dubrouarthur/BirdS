"""Standing instructions: what the person asked about the WAY Bird answers, for the whole conversation.

« Tutoie-moi et réponds toujours sans emoji, en trois points maximum » is said once, in turn 1. When that turn
leaves the history window (birds.harness.history), the constraint must not leave with it, and a Mode Agent team
(birds.harness.crew) must follow it too. So the directives are kept as a small TYPED record (address, emoji, number
of points, number of words, short answers, audience, the name to use) and rendered from fixed templates: the
person's raw text is never replayed as an instruction (an injection in a pasted page cannot become a « standing
instruction »).

The fields are typed so that the model's structured output can fill them (``merge(decided=…)``: a router field,
when one exists, wins). The patterns below are the hint and the safety net, as everywhere in the harness: they only
recognise explicit directives (« tutoie-moi », « sans emoji », « en 3 points max », « pour des CM2 »), and a later
directive replaces an earlier one (« tu peux me vouvoyer »). Pure functions, no I/O: tests/test_history_memory.py.
"""

from __future__ import annotations

import re

_NUM = {"un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8,
        "neuf": 9, "dix": 10, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "seven": 7, "eight": 8,
        "nine": 9, "ten": 10}  # fmt: skip
_N = r"(\d{1,2}|un|une|deux|trois|quatre|cinq|six|sept|huit|neuf|dix|one|two|three|four|five|seven|eight|nine|ten)"

_TU = re.compile(
    r"\b(?:tutoie[- ]moi|tutoie[- ]nous|on se tutoie|on peut se tutoyer|tu peux me tutoyer|tutoyons[- ]nous|"
    r"pas de vouvoiement|arr[êe]te de me vouvoyer)\b",
    re.I,
)
_VOUS = re.compile(
    r"\b(?:vouvoie[- ]moi|vouvoyez[- ]moi|on se vouvoie|merci de me vouvoyer|tu peux me vouvoyer|"
    r"pas de tutoiement|arr[êe]te de me tutoyer)\b",
    re.I,
)
_EMO = r"(?:[ée]mojis?|[ée]moticônes?|smileys?|emojis?|emoji)"
_NO_EMOJI = re.compile(
    rf"\b(?:sans|pas d['’]|pas de|aucun|aucune|jamais d['’]|jamais de|z[ée]ro|arr[êe]te (?:les|d['’]utiliser des|de "
    rf"mettre des))\s*{_EMO}|\b(?:no|without|don['’]?t use|stop using|never use)\s+(?:any\s+)?{_EMO}",
    re.I,
)
_EMOJI_OK = re.compile(
    rf"\b(?:tu peux|vous pouvez|you can|feel free to)\s+(?:mettre|utiliser|ajouter|use|add)\s+(?:des\s+|some\s+)?{_EMO}",
    re.I,
)
_POINTS = re.compile(
    rf"\b(?:en|au plus|maximum|max\.?|pas plus de|in|at most|no more than|max(?:imum)?(?: of)?)\s+{_N}\s+"
    rf"(?:points?|puces?|bullets?|bullet points?)(?:\s+(?:maximum|max\.?|au plus|maxi|at most))?\b",
    re.I,
)
_POINTS_MAX = re.compile(
    r"\b(?:maximum|max\.?|au plus|maxi|at most)\b|\b(?:au plus|pas plus de|at most|no more than)\s", re.I
)
_WORDS = re.compile(
    r"\b(?:en|au plus|maximum|max\.?|pas plus de|moins de|in|under|at most|no more than|max(?:imum)?(?: of)?)\s+"
    r"(\d{2,4})\s+(?:mots|words)\b",
    re.I,
)
_SHORT = re.compile(
    r"\b(?:r[ée]ponds?|r[ée]pondez|r[ée]ponses?|sois|soyez)\s+(?:toujours\s+|plus\s+)?(?:courte?s?|br[èe]f|br[èe]ve?s?|"
    r"concise?s?|succinct\w*)\b|\b(?:keep (?:it|your answers|answers) (?:short|brief)|be (?:brief|concise)|"
    r"short answers)\b",
    re.I,
)
_LONG_OK = re.compile(
    r"\b(?:tu peux|vous pouvez|you can)\s+(?:faire|[ée]crire|write|be)\s+(?:plus )?(?:long|longer)\b", re.I
)
_NAME = re.compile(r"\b(?:[Aa]ppelle[- ]moi|[Aa]ppelez[- ]moi|[Cc]all me)\s+([A-ZÀ-Ý][a-zà-ÿ'-]{1,20})\b")
_GRADE = r"CP|CE1|CE2|CM1|CM2|6e|6ème|5e|5ème|4e|4ème|3e|3ème|seconde|premi[èe]re|terminale"
_AUD_WORDS = {
    "collégiens": ("collégiens", "middle-school pupils"), "lycéens": ("lycéens", "high-school students"),
    "enfants": ("enfants", "children"), "débutants": ("débutants", "beginners"), "étudiants": ("étudiants", "students"),
    "seniors": ("seniors", "seniors"), "kids": ("enfants", "children"), "children": ("enfants", "children"),
    "beginners": ("débutants", "beginners"), "students": ("étudiants", "students"),
}  # fmt: skip
_AUDIENCE = re.compile(
    rf"\b(?:pour|à|aux|for|to)\s+(?:des|mes|les|nos|un public d[e'’]|une classe de|ma classe de|my|our|a class of)?\s*"
    rf"(?:élèves de\s+|classe de\s+)?(?P<who>{_GRADE}|collégiens|lycéens|enfants|débutants|étudiants|seniors|kids|"
    r"children|beginners|students)\b",
    re.I,
)
# the audience is a standing fact only when the person says what they are preparing for it, not « un gâteau pour
# des enfants » asked once
_AUD_CONTEXT = re.compile(
    r"\b(?:cours|classe|le[çc]on|élèves|eleves|public|exposé|expose|atelier|formation|je pr[ée]pare|on pr[ée]pare|"
    r"je donne|j'enseigne|lesson|class|audience|workshop|I(?:'m| am) preparing|I teach)\b",
    re.I,
)
FIELDS = ("address", "emoji", "points", "words", "short", "audience", "name")


def _num(s: str) -> int | None:
    s = s.lower()
    n = int(s) if s.isdigit() else _NUM.get(s)
    return n if n is not None and 1 <= n <= 50 else None


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?\n])\s+", text or "") if s.strip()]


def from_text(text: str) -> dict:
    """The directives one message gives (a field set to None cancels an earlier one: « tu peux mettre des emoji »)."""
    from birds.harness.history import before_transcript

    out: dict = {}
    # only the person's own words: no attachment note, no transcription, no pasted block
    own = re.split(r"\n\n\[(?:Fichier joint|Attached file|Image|Document de la conversation)", str(text or ""))[0]
    own = before_transcript(own)[:2000]
    if _TU.search(own):
        out["address"] = "tu"
    if _VOUS.search(own):
        out["address"] = "vous"
    if _NO_EMOJI.search(own):
        out["emoji"] = "none"
    elif _EMOJI_OK.search(own):
        out["emoji"] = None
    for m in _POINTS.finditer(own):
        n = _num(m.group(1))
        if n and _POINTS_MAX.search(m.group(0)) or n and re.search(r"\btoujours|always|à chaque|each time", own, re.I):
            out["points"] = n
    m = _WORDS.search(own)
    if m and (n := int(m.group(1))) and 10 <= n <= 2000 and re.search(
        r"\btoujours|always|désormais|dorénavant|à partir de maintenant|from now on|à chaque|each|every|réponses|"
        r"answers", own, re.I):  # fmt: skip
        out["words"] = n
    if _SHORT.search(own):
        out["short"] = True
    elif _LONG_OK.search(own):
        out["short"] = None
    m = _NAME.search(own)
    if m:
        out["name"] = m.group(1)
    for s in _sentences(own):
        a = _AUDIENCE.search(s)
        if a and _AUD_CONTEXT.search(s):
            out["audience"] = a.group("who")
    return out


def merge(messages: list[dict] | None, decided: dict | None = None) -> dict:
    """The standing directives of a conversation: the user messages in order, a later directive replacing an earlier
    one. ``decided``: the same typed fields from the model's structured output, which win over the patterns."""
    out: dict = {}
    for m in messages or []:
        if isinstance(m, dict) and m.get("role") == "user":
            for k, v in from_text(str(m.get("content") or "")).items():
                if v is None:
                    out.pop(k, None)
                else:
                    out[k] = v
    for k, v in (decided or {}).items():
        if k in FIELDS:
            if v in (None, ""):
                out.pop(k, None)
            else:
                out[k] = v
    return {k: out[k] for k in FIELDS if k in out}


def _audience(who: str, lang: str) -> str:
    w = who.lower()
    if re.fullmatch(_GRADE, who, re.I):
        return f"élèves de {who}" if lang != "en" else f"pupils in {who}"
    fr, en = _AUD_WORDS.get(w, (who, who))
    return fr if lang != "en" else en


def lines(d: dict | None, lang: str = "fr") -> list[str]:
    """The directives as sentences from fixed templates (never the person's raw text)."""
    if not d:
        return []
    fr = lang != "en"
    out = []
    if d.get("address") == "tu":
        out.append("Tutoyer la personne." if fr else "Address the person informally (French « tu »).")
    elif d.get("address") == "vous":
        out.append("Vouvoyer la personne." if fr else "Address the person formally (French « vous »).")
    if d.get("name") and re.fullmatch(r"[A-ZÀ-Ý][a-zà-ÿ'-]{1,20}", str(d["name"])):
        out.append(f"Appeler la personne {d['name']}." if fr else f"Call the person {d['name']}.")
    if d.get("emoji") == "none":
        out.append("Aucun emoji." if fr else "No emoji.")
    if isinstance(d.get("points"), int):
        out.append(f"Au plus {d['points']} points par réponse." if fr else f"At most {d['points']} points per answer.")
    if isinstance(d.get("words"), int):
        out.append(f"Au plus {d['words']} mots par réponse." if fr else f"At most {d['words']} words per answer.")
    if d.get("short"):
        out.append("Réponses courtes." if fr else "Short answers.")
    if d.get("audience"):
        out.append(("Public : " if fr else "Audience: ") + _audience(str(d["audience"]), lang) + ".")
    return out


HEAD = {
    "fr": "Consignes données par la personne plus tôt (toujours valables) :",
    "en": "Instructions the person gave earlier (still valid):",
}


def block(d: dict | None, lang: str = "fr") -> str:
    """« Consignes … :\\n- Tutoyer la personne.\\n- Aucun emoji. », or ''."""
    got = lines(d, lang)
    return HEAD["en" if lang == "en" else "fr"] + "\n" + "\n".join(f"- {x}" for x in got) if got else ""


# ---------------------------------------------------------------- the directives of turns the history window dropped

_KIND = (
    ("address", re.compile(r"^(?:Tutoyer|Vouvoyer|Address the person)")),
    ("name", re.compile(r"^(?:Appeler la personne|Call the person)")),
    ("emoji", re.compile(r"^(?:Aucun emoji|No emoji)")),
    ("points", re.compile(r"^(?:Au plus \d+ points|At most \d+ points)")),
    ("words", re.compile(r"^(?:Au plus \d+ mots|At most \d+ words)")),
    ("short", re.compile(r"^(?:Réponses courtes|Short answers)")),
    ("audience", re.compile(r"^(?:Public :|Audience:)")),
)


def kind(line: str) -> str:
    """The field one of ``lines``' sentences states ('' for anything else: only our own templates are read back)."""
    return next((k for k, rx in _KIND if rx.match(line or "")), "")


def pinned(history: list[dict] | None) -> list[str]:
    """The sentences the history window pinned for the turns it dropped (``block`` in the summary note), read back
    from the conversation as the model sees it. Only lines that are our own templates."""
    out: list[str] = []
    for m in history or []:
        text = str((m or {}).get("content") or "") if isinstance(m, dict) else ""
        for head in HEAD.values():
            at = text.find(head)
            if at < 0:
                continue
            for ln in text[at + len(head) :].splitlines()[1:]:
                if not ln.startswith("- "):
                    break
                if kind(ln[2:]) and ln[2:] not in out:
                    out.append(ln[2:])
    return out


def over_window(history: list[dict] | None, request: str, lang: str = "fr") -> list[str]:
    """The standing instructions of the WHOLE conversation: those of the turns still shown, then those pinned for the
    dropped turns unless a later message replaced or lifted them (« tu peux me vouvoyer », « remets des emojis »)."""
    msgs = [*(history or []), {"role": "user", "content": request}]
    fresh = lines(merge(msgs), lang)
    touched = {k for m in msgs if isinstance(m, dict) and m.get("role") == "user"
               for k in from_text(str(m.get("content") or ""))}  # fmt: skip
    taken = {kind(x) for x in fresh} | touched
    return fresh + [x for x in pinned(history) if kind(x) not in taken]
