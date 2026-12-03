"""The demo's e-mail drafts (no model): built from the conversation's own words, never a canned reply to another
request (audit 4: « Rédige un mail pour décaler la réunion de lundi à mardi » was answered with a reply to Camille
about an offer).

A draft starts from the last e-mail request (a meeting moved from one day to another, or the recorded reply to
Camille's offer), then each later chip applies to it in order (warmer, a reply deadline, shorter, the other language):
every turn shows the new version, never the same text again, and the chips left are the ones not applied yet.
Everything is the user's own words or a fixed sentence; no address, name or date is made up."""

from __future__ import annotations

import re
import unicodedata

DAYS = {
    "fr": ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"],
    "en": ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"],
}
_EDITS = {
    "warm": re.compile(r"chaleureu|plus chaleur|warm(?:er)?\b|friendlier", re.I),
    "formal": re.compile(r"plus formel|formal", re.I),
    "deadline": re.compile(r"date limite|d[ée]lai de r[ée]ponse|deadline|reply by", re.I),
    "short": re.compile(r"plus court|raccourci|shorter|shorten", re.I),
    "to_en": re.compile(r"(?:tradui\w*|translat\w*).{0,30}\b(?:en anglais|into english|to english)", re.I),
    "to_fr": re.compile(r"(?:tradui\w*|translat\w*).{0,30}\b(?:en fran[çc]ais|into french|to french)", re.I),
}
_MAIL = re.compile(r"\b(?:e-?mails?|mails?|courriels?)\b", re.I)
_MOVE = re.compile(r"d[ée]cal\w*|d[ée]plac\w*|report\w*|avanc\w*|\bmov\w*|reschedul\w*|push\w*|postpon\w*", re.I)
_EVENT = {
    "fr": [(re.compile(r"rendez-vous|rdv", re.I), "notre rendez-vous", "Rendez-vous"),
           (re.compile(r"\bpoint\b", re.I), "notre point", "Point"),
           (re.compile(r".", re.S), "notre réunion", "Réunion")],
    "en": [(re.compile(r"appointment", re.I), "our appointment", "Appointment"),
           (re.compile(r"\bcall\b", re.I), "our call", "Call"),
           (re.compile(r".", re.S), "our meeting", "Meeting")],
}

# the closing chips, each said in the conversation's language (nextsteps.DEMO « mail » keeps the first two)
CHIPS = {
    "fr": {"warm": ("Rends le ton plus chaleureux", "Rends ce mail plus chaleureux, sans changer le fond."),
           "formal": ("Ton plus formel", "Rends ce mail plus formel, sans changer le fond."),
           "short": ("Plus court", "Rends ce mail plus court."),
           "deadline": ("Ajoute une date limite", "Ajoute au mail une date limite de réponse vendredi."),
           "to_en": ("En anglais", "Traduis ce mail en anglais."),
           "to_fr": ("En français", "Traduis ce mail en français.")},
    "en": {"warm": ("Make the tone warmer", "Make this email warmer without changing what it says."),
           "formal": ("More formal tone", "Make this email more formal without changing what it says."),
           "short": ("Shorter", "Make this e-mail shorter."),
           "deadline": ("Add a reply deadline", "Add a reply deadline of Friday to the email."),
           "to_en": ("In English", "Translate this e-mail into English."),
           "to_fr": ("In French", "Translate this e-mail into French.")},
}
SAID = {
    "warm": ("un ton plus chaleureux", "a warmer tone"),
    "formal": ("un ton plus formel", "a more formal tone"),
    "deadline": ("une date limite de réponse, vendredi", "a reply deadline, Friday"),
    "short": ("une version plus courte", "a shorter version"),
    "to_en": ("la version anglaise", "the English version"),
    "to_fr": ("la version française", "the French version"),
}


def _plain(text: str) -> str:
    return unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()


def edit_of(text: str) -> str:
    """The chip a message applies to the draft shown ('' : none)."""
    for name, rx in _EDITS.items():
        if rx.search(text or ""):
            return name
    return ""


def _days(text: str) -> list[str]:
    """The weekdays named, in the order they are said (FR or EN), as indexes 0-6."""
    low = _plain(text)
    found = []
    for lg in ("fr", "en"):
        for i, d in enumerate(DAYS[lg]):
            for m in re.finditer(rf"\b{d}", low):
                found.append((m.start(), i))
    return [i for _, i in sorted(found)]


def base_of(text: str) -> dict | None:
    """A new e-mail request: a meeting moved (two weekdays and a move verb), or the recorded reply."""
    if not _MAIL.search(text or "") or edit_of(text):
        return None
    days = _days(text)
    if _MOVE.search(text) and len(days) >= 2 and days[0] != days[1]:
        return {"kind": "move", "src": days[0], "dst": days[1], "words": text}
    return {"kind": "reply"}


def _core(base: dict, lg: str) -> tuple[str, str, str, list[str], str]:
    """(greeting, subject, core sentence(s), recipients, closing) of the first version."""
    fr = lg == "fr"
    if base["kind"] == "move":
        src, dst = DAYS[lg][base["src"]], DAYS[lg][base["dst"]]
        if not fr:
            src, dst = src.capitalize(), dst.capitalize()
        what, title = next((w, t) for rx, w, t in _EVENT[lg] if rx.search(base.get("words") or ""))
        if fr:
            return ("Bonjour à tous,", f"{title} décalé{'e' if title == 'Réunion' else ''} à {dst}",
                    f"Je vous propose de décaler {what} de {src} à {dst}, à la même heure. "
                    "Dites-moi si ce nouveau créneau vous convient.", [], "Bien cordialement,")
        return ("Hello all,", f"{title} moved to {dst}",
                f"I suggest we move {what} from {src} to {dst}, at the same time. "
                "Let me know if the new slot works for you.", [], "Kind regards,")
    if fr:
        return ("Bonjour Camille,", "Votre offre du 14 février",
                "Merci pour votre offre. Le périmètre nous convient. Avant de valider, pourriez-vous confirmer le "
                "délai de livraison et les conditions de paiement ?", ["camille@example.org"], "Bien cordialement,")
    return ("Hello Camille,", "Your offer of 14 February",
            "Thank you for your offer. The scope works for us. Before we confirm, could you confirm the delivery "
            "time and the payment terms?", ["camille@example.org"], "Kind regards,")


def draft(messages: list[dict], lang: str) -> dict:
    """The draft as the conversation has made it: {to, subject, body, version, applied, lang, base}."""
    users = [str(m.get("content") or "") for m in messages if m.get("role") == "user"]
    start, base = 0, {"kind": "reply"}
    for i, text in enumerate(users):
        b = base_of(text)
        if b:
            start, base = i, b
    applied: list[str] = []  # every change, in order (the version count)
    held: set[str] = set()  # what the draft holds now: a deadline, shorter, and one tone (warm or formal) at most
    lg = "en" if lang == "en" else "fr"
    for text in users[start + 1:]:
        e = edit_of(text)
        if e in ("to_en", "to_fr"):
            if lg == ("en" if e == "to_en" else "fr"):
                continue  # already in that language: no new version
            lg = "en" if e == "to_en" else "fr"
        elif not e or e in held:
            continue
        else:
            held -= {"warm", "formal"} if e in ("warm", "formal") else set()
            held.add(e)
        applied.append(e)
    greet, subject, core, to, close = _core(base, lg)
    fr = lg == "fr"
    lines = [core]
    if "warm" in held:
        greet += "\n\n" + ("J'espère que vous allez bien." if fr else "I hope you are well.")
        close = "Merci d'avance, et très belle journée," if fr else "Thanks in advance, and have a lovely day,"
    if "formal" in held:
        lines[0] = lines[0].replace("Je vous propose de", "Je me permets de vous proposer de").replace(
            "I suggest we", "I would like to suggest that we")
        close = ("Je vous remercie par avance et vous prie d'agréer mes salutations distinguées," if fr
                 else "Thank you in advance. Yours sincerely,")
    if "deadline" in held:
        lines.append("Pourriez-vous me répondre d'ici vendredi ?" if fr else "Could you reply by Friday?")
    if "short" in held:
        lines = [re.split(r"(?<=[.?!])\s", lines[0])[0]] + lines[1:]
        greet = greet.split("\n\n")[0]
    body = greet + "\n\n" + " ".join(lines) + "\n\n" + close
    return {"to": to, "subject": subject, "body": body, "version": 1 + len(applied), "applied": applied,
            "held": sorted(held), "lang": lg, "base": base["kind"]}


def chips(d: dict, lang: str) -> list[tuple[str, str]]:
    """Two or three next steps the draft does not hold yet (one already applied is never offered again)."""
    lg = "en" if lang == "en" else "fr"
    other = "to_fr" if d["lang"] == "en" else "to_en"
    held = set(d["held"])
    # a warmer tone first, then the deadline and « shorter » once each; the other tone only when nothing else is
    # left (a tone and its opposite in turn would only go back and forth)
    toned = held & {"warm", "formal"}
    out = [CHIPS[lg][k] for k in ("deadline", "short") if k not in held]
    if not toned:
        out.insert(0, CHIPS[lg]["warm"])
    elif len(out) < 1:
        out.append(CHIPS[lg]["formal" if "warm" in toned else "warm"])
    return (out[:2] + [CHIPS[lg][other]])[:3]


def said(d: dict, lang: str) -> str:
    """The answer's sentence: what this version changed, and that Bird sends nothing."""
    fr = lang != "en"
    if d["version"] == 1:
        if d["base"] == "move":
            return ("Voici un brouillon pour décaler la réunion. Ajoutez les destinataires sur la carte, relisez-le, "
                    "puis envoyez-le vous-même : Bird n'envoie rien." if fr else
                    "Here is a draft to move the meeting. Add the recipients on the card, read it, then send it "
                    "yourself: Bird sends nothing.")  # fmt: skip
        return ("Voici un brouillon de réponse à Camille. Il confirme que l'offre convient et demande le "
                "**délai de livraison** et les **conditions de paiement**.\n\n"
                "Relisez-le, puis envoyez-le vous-même : Bird n'envoie rien." if fr else
                "Here is a draft reply to Camille. It confirms the offer works and asks for the "
                "**delivery time** and the **payment terms**.\n\n"
                "Read it, then send it yourself: Bird sends nothing.")  # fmt: skip
    last = SAID[d["applied"][-1]][0 if fr else 1]
    return (f"Version {d['version']} du brouillon, avec {last}. Relisez-la sur la carte : Bird n'envoie rien." if fr
            else f"Version {d['version']} of the draft, with {last}. Read it on the card: Bird sends nothing.")
