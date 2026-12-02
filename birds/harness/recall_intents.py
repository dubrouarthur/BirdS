"""Hints, fallback and false-trigger guard of the personal recall modules (catalogue: ``recall``, ``open_deliverable``,
``memory_lookup``, ``memory_forget``; tools in birds/harness/tools/recall.py).

The model decides (CLAUDE.md): the router's catalogue offers these modules when the turn carries the person's recall,
and the model chooses them. What is here only:
- ``detect``: what the words alone would start, the FALLBACK when the router is off or failed (and the bench's hint);
- ``veto_reason``: known false triggers, applied to the router's choice too (« oublie la phrase précédente » in a text
  being edited, « retiens bien ceci pour l'examen », « retrouver une conversation WhatsApp », « que sais-tu de
  Napoléon ? »), but never against what ``detect`` itself reads in the same words;
- ``ground``: a query the model wrote must come from the user's words.
Pure functions, no I/O. Families « recall » and « recall_cross » of scripts/trigger_bench.py measure them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

NAMES = frozenset({"recall", "open_deliverable", "memory_lookup", "memory_forget"})

_PAST = (
    r"(?:on\s+(?:en\s+)?(?:avait|a)\s+(?:parl[ée]|dit|vu|travaill[ée]|fait|[ée]chang[ée]|discut[ée])|"
    r"(?:tu\s+m'|vous\s+m')avai[st]\s+(?:dit|r[ée]pondu|fait|propos[ée]|donn[ée]|conseill[ée]|envoy[ée]|expliqu[ée])|"
    r"je\s+(?:t'|vous\s+)avais\s+(?:demand[ée]|dit|parl[ée]|envoy[ée])|la\s+derni[èe]re\s+fois|l'autre\s+(?:jour|fois)|"
    r"we\s+(?:talked|discussed|said|spoke|worked)|did\s+we\s+(?:talk|discuss|say)|you\s+(?:told|gave|sent|showed)\s+me|"
    r"i\s+(?:asked|told)\s+you|last\s+time|(?:earlier|previous|past|old)\s+(?:chats?|conversations?|exchanges?))"
)
_RECALL = re.compile(
    r"(?:\b(?:retrouve[sz]?|retrouver|recherche[sz]?|cherche[sz]?|remontre[sz]?|rappelle[sz]?[- ]moi|redis[- ]moi|"
    r"find|search|look\s+up|pull\s+up|remind\s+me|dig\s+up)\b[^.?!]{0,50}"
    r"\b(?:conversations?|[ée]changes?|discussions?|chats?|ce\s+qu|ce\s+que|what|where|when)\b)|" + _PAST,
    re.I,
)
_RECALL_NOT = re.compile(
    r"\b(?:whatsapp|messenger|signal|telegram|teams|slack|discord|instagram|sms|imessage|gmail|outlook|"
    r"(?:cette|la\s+pr[ée]sente)\s+(?:conversation|discussion)|this\s+(?:conversation|chat)|"
    r"conversion|histoire\s+o[uù]|une\s+histoire|a\s+story|un\s+po[èe]me|a\s+poem|"
    r"(?:r[ée]dige|[ée]cris|write|draft)\w*\s+(?:un|une|a|an)\s+(?:mail|e-?mail|message|lettre|letter))\b",
    re.I,
)
_DELIV = (r"(?:pr[ée]sentation|deck|diapos?|slides?|powerpoint|document|doc|rapport|compte[- ]rendu|tableau|tableur|"
          r"feuille|sheet|spreadsheet|mail|e-?mail|brouillon|draft|page|site|report|memo|note)")  # fmt: skip
_OPEN = re.compile(
    r"\b(?:rouvr\w*|r[ée]ouvr\w*|reprend\w*|retrouve[sz]?|ressor[st]\w*|o[uù]\s+est|o[uù]\s+sont|reopen|open\s+(?:up\s+)?"
    r"(?:again|my|the\s+\w+\s+(?:you|we))|find\s+my|where(?:'s|\s+is|\s+are)\s+(?:my|the))\b[^.?!]{0,40}?\b"
    + _DELIV + r"s?\b",
    re.I,
)
_MINE = re.compile(r"\b(?:ma|mon|mes|notre|nos|my|our|que\s+tu|qu'on|you\s+made|we\s+made|d'hier|de\s+la\s+semaine|"
                   r"again|yesterday|last\s+week|derni[èe]re?|(?:semaine|fois)\s+pass[ée]e)\b", re.I)  # fmt: skip
_LOOKUP = re.compile(
    r"\b(?:qu'?est[- ]ce\s+que\s+tu\s+(?:sais|retiens|connais|as\s+retenu)\s+(?:de|sur)\s+(?:moi|mon|ma|mes)|"
    r"que\s+(?:sais|retiens|connais)[- ]tu\s+(?:de|sur)\s+(?:moi|mon|ma|mes)\b|ce\s+que\s+tu\s+(?:sais|retiens)\s+"
    r"(?:de|sur)\s+moi|tu\s+te\s+souviens\s+de\s+(?:moi|mon\s+m[ée]tier)|what\s+do\s+you\s+(?:know|remember)\s+about\s+"
    r"(?:me|my)\b|what\s+have\s+you\s+(?:learned|remembered|kept)\s+about\s+me|what\s+(?:notes|memories)\s+do\s+you\s+"
    r"(?:have|keep))",
    re.I,
)
_FORGET = re.compile(
    r"(?<!n')(?<!ne\s)\b(?:oublie[sz]?|efface[sz]?|supprime[sz]?|retire[sz]?)\s+(?:que\s+(?:je|j')|ce\s+que\s+tu\s+"
    r"(?:sais|retiens)|tout\s+ce\s+que\s+tu\s+(?:sais|retiens)|(?:le|ce|ton|ces|tes)\s+rep[èe]res?|ma\s+m[ée]moire|"
    r"mon\s+(?:m[ée]tier|travail|poste|r[ôo]le))|\bne\s+retiens\s+plus\b|\barr[êe]te\s+de\s+retenir\b|"
    r"\bforget\s+(?:that\s+i|what\s+you\s+know|everything\s+you\s+know|my\s+(?:job|role|work)|that\s+note|"
    r"the\s+note)|\bstop\s+remembering\b|\bdon'?t\s+remember\s+that\s+i\b",
    re.I,
)
_FORGET_NOT = re.compile(r"\b(?:phrase|paragraphe|texte|ligne|mot|consigne|instruction|sentence|paragraph|text|line|"
                         r"word|previous|pr[ée]c[ée]dente?|mail|code|ce\s+que\s+je\s+viens)\b", re.I)  # fmt: skip
_STUDY = re.compile(r"\b(?:retiens\s+bien|pour\s+l'examen|for\s+the\s+exam|m[ée]morise|memori[sz]e|"
                    r"souviens[- ]toi\s+de\s+la|remember\s+the\s+alamo)\b", re.I)  # fmt: skip
_TOPIC = re.compile(r"\b(?:sur|à\s+propos\s+d[eu']?|au\s+sujet\s+d[eu']?|concernant|pour|about|regarding|for)\s+"
                    r"(.{2,80}?)\s*[?.!]*$", re.I)  # fmt: skip
_TRIM = re.compile(r"^(?:l[ae']\s*|les\s+|le\s+|la\s+|un\s+|une\s+|the\s+|my\s+|ma\s+|mon\s+|mes\s+)", re.I)


@dataclass
class Found:
    tool: str
    args: dict = field(default_factory=dict)


def topic(text: str) -> str:
    """The subject the words name (« … sur le budget 2027 » → « budget 2027 »), or the message's content words."""
    t = " ".join(str(text or "").split())
    m = _TOPIC.search(t)
    if m:
        return _TRIM.sub("", m.group(1).strip(" «»\"'")).strip()[:80]
    from birds.web.workspace.recall import words

    return " ".join(words(t))[:80]


def detect(text: str, lang: str = "fr") -> Found | None:
    """The recall module these words alone would start (the fallback), or None."""
    t = " ".join(str(text or "").split())
    if not t or len(t) > 400:
        return None
    if _FORGET.search(t) and not _FORGET_NOT.search(t):
        m = _FORGET.search(t)
        q = t[m.end():].strip(" :,.?!«»\"'") or t
        return Found("memory_forget", {"query": q[:120]})
    if _LOOKUP.search(t):
        rest = re.sub(r".*\b(?:de|sur|about)\s+(?:moi|me)\b", "", t, flags=re.I).strip(" ?.!,")
        return Found("memory_lookup", {"query": topic(rest) if rest and rest != t else ""})
    if _STUDY.search(t) or _RECALL_NOT.search(t):
        return None
    if _OPEN.search(t) and _MINE.search(t):
        return Found("open_deliverable", {"query": topic(t)})
    if _RECALL.search(t):
        q = topic(t)
        return Found("recall", {"query": q, "kind": "all"}) if q else None
    return None


def veto_reason(tool: str, text: str) -> str:
    """'' or the known false trigger that blocks the router's recall module (never against ``detect``'s own)."""
    t = " ".join(str(text or "").split())
    mine = detect(t)
    if mine is not None and mine.tool == tool:
        return ""
    if tool == "memory_forget" and (_FORGET_NOT.search(t) or not _FORGET.search(t)):
        return "not about the memory: a text, a sentence, an instruction"
    if tool == "memory_lookup" and not _LOOKUP.search(t):
        return "a question about something else, not about the user"
    if tool in ("recall", "open_deliverable"):
        if _STUDY.search(t):
            return "something to learn, not a past exchange"
        if _RECALL_NOT.search(t):
            return "another app's conversation, this conversation, or a text to write"
        if tool == "open_deliverable" and not (_OPEN.search(t) and _MINE.search(t)) and not _RECALL.search(t):
            return "a new deliverable, not a past one"
        if tool == "recall" and not (_RECALL.search(t) or _OPEN.search(t)):
            return "no past exchange in the words"
    return ""


def ground(tool: str, args: dict, text: str, context: str = "") -> str:
    """'' when the query comes from the user's words (an empty one only for memory_lookup)."""
    from birds.harness.router import grounded

    q = str(args.get("query") or "").strip()
    if tool in ("memory_lookup", "memory_forget"):
        # the query only picks which of the person's OWN notes the card shows; nothing is erased without « Oublier »
        # (live 02/12: « forget that I work at Acme » → the model's paraphrase was refused, the card never shown)
        return "" if q or tool == "memory_lookup" else "no query"
    if not q:
        return "no query"
    from birds.web.workspace.recall import words

    mine = set(words(text + " " + context))
    theirs = words(q)
    if grounded(q, text, context) or (theirs and sum(1 for w in theirs if w in mine) / len(theirs) >= 0.6):
        return ""
    return "query not in the user's words"
