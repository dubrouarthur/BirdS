"""Hints for make_qr (birds/harness/tools/qr.py): a QR code the user asks Bird to MAKE, of a link, a text, a Wi-Fi
network, a contact card or a SEPA payment, with its values in their own words. The model decides; this parser only
prefills the clear asks and names the known look-alikes (reading or scanning a QR code, a how-to, a QR code inside a
document, code that makes one, a payment by QR code to understand). Pure, no I/O."""

from __future__ import annotations

import re

from birds.harness import qrmake as Q
from birds.harness.intents import Intent

CUE = re.compile(r"\b(?:qr\s*-?\s*codes?|qrcodes?|codes?\s+qr|flashcodes?|qr)\b", re.I)
_MAKE = re.compile(
    r"\b(?:fai[st]|faire|faites|refai[st]|refaire|ajoute[rz]?|redo|cr[ée]e[rz]?|g[ée]n[èe]re[rz]?|g[ée]n[ée]ration|pr[ée]pare[rz]?|donne[rz]?(?:-moi)?|"
    r"il\s+me\s+faut|j'ai\s+besoin\s+d'|je\s+veux|je\s+voudrais|peux-tu|pourrais-tu|transforme[rz]?|convertis|mets?|"
    r"make|create|generate|build|give\s+me|i\s+need|can\s+you|could\s+you|turn|convert|encode)\b|^\s*(?:un\s+|une\s+|a\s+)?"
    r"(?:qr|code\s+qr)",
    re.I,
)
_HOWTO = re.compile(
    r"^\s*(?:comment|how\b|pourquoi|why\b|est-ce\s+qu|qu['’]est-ce|c['’]est\s+quoi|what\s+(?:is|are)|quel(?:le)?s?\s+"
    r"(?:est|sont|appli|application|logiciel|site)|which\s+(?:app|site|tool))|\b(?:fonctionne|works?|s[ée]curis[ée]|"
    r"dangereux|safe|arnaque|scam|quishing|phishing|histoire|history)\b",
    re.I,
)
_READ = re.compile(r"\b(?:lis|lire|lit|scanne[rz]?|scanner|scan|d[ée]code[rz]?|decode|flashe[rz]?|read|"
                   r"que\s+(?:dit|contient)|what\s+does|ce\s+qr\s+code\s+(?:m[eè]ne|renvoie)|where\s+does)\b", re.I)  # fmt: skip
_CODE = re.compile(r"\b(?:python|javascript|js|php|java|biblioth[èe]que|library|lib|api|npm|pip|script|fonction|function|"
                   r"excel|word|powerpoint|canva|html)\b", re.I)  # fmt: skip
_DELIVERABLE = re.compile(r"\b(?:pr[ée]sentation|diapo\w*|slides?|document|rapport|affiche|flyer|carte\s+de\s+visite\s+"
                          r"imprim\w*|site|page|menu\s+du\s+restaurant)\b.{0,40}\b(?:avec|with|contenant)\b", re.I)  # fmt: skip

_WIFI = re.compile(r"\b(?:wi-?fi|wlan|ssid|r[ée]seau\s+(?:sans\s+fil|invit[ée]s?)|guest\s+network)\b", re.I)
_VCARD = re.compile(r"\b(?:vcard|v-card|carte\s+de\s+(?:visite|contact)|business\s+card|contact\s+card|"
                    r"coordonn[ée]es|mes\s+contacts?|my\s+contact)\b", re.I)  # fmt: skip
_EPC = re.compile(r"\b(?:paiement|payer|virement|iban|sepa|epc|r[èe]glement|payment|pay|transfer|facture|invoice)\b",
                  re.I)  # fmt: skip
_URLW = re.compile(r"\b(?:lien|url|site|page|adresse\s+web|link|website|web\s+address)\b", re.I)
_TEXTW = re.compile(r"\b(?:texte|text|message|phrase|contenant|containing|qui\s+dit|that\s+says)\b", re.I)


def _clean(text: str) -> str:
    return " ".join(str(text or "").replace("’", "'").split())


def kind_of(text: str) -> str:
    t = _clean(text)
    if _WIFI.search(t):
        return "wifi"
    if _VCARD.search(t):
        return "vcard"
    if _EPC.search(t):
        return "epc"
    if Q.find_url(t) or _URLW.search(t):
        return "url"
    if _TEXTW.search(t) or Q._QUOTED.search(t):
        return "text"
    return ""


def veto(text: str) -> str:
    t = _clean(text)
    if not CUE.search(t):
        return "qr: no QR code named in the user's words"
    if _HOWTO.search(t):
        return "qr false trigger (a how-to or a question about QR codes)"
    if _READ.search(t):
        return "qr false trigger (a QR code to read or scan, not to make)"
    if _CODE.search(t):
        return "qr false trigger (code or another tool that makes one)"
    if _DELIVERABLE.search(t):
        return "qr: part of a deliverable"
    return ""


def qr(text: str, lang: str = "fr") -> Intent | None:
    """make_qr for these words when they clearly ask to make a QR code, with its kind and its values."""
    t = _clean(text)
    if not t or len(t) > 800 or veto(t) or not _MAKE.search(t):
        return None
    kind = kind_of(t)
    if not kind:
        return None
    f = Q.fields(t, kind)
    args: dict = {"kind": kind}
    if kind in ("url", "text") and f.get("data"):
        args["data"] = f["data"][:200]
    return Intent("make_qr", args, keep_web=False, mode="make")


def ground(args: dict, text: str, context: str) -> str:
    """'' when every value the model wrote is in the user's words (a link, a network, a name, an IBAN, an amount)."""
    src = (text or "") + " " + (context or "")
    for k, v in args.items():
        if k in ("kind", "security", "hidden") or v in (None, ""):
            continue
        if k == "iban":
            from birds.harness.identifier_intents import grounded as iban_grounded

            if not iban_grounded(str(v), src):
                return "iban not in the user's words"
            continue
        if k == "amount":
            digits = re.sub(r"\D", "", str(v)).lstrip("0")
            if digits and digits.rstrip("0") not in re.sub(r"\D", "", src):
                return "amount not in the user's words"
            continue
        val = str(v)
        if k == "data" and args.get("kind") == "url":
            val = re.sub(r"^https?://", "", val, flags=re.I).rstrip("/")
        if not Q.grounded(val, src):
            return f"{k} not in the user's words"
    return ""
