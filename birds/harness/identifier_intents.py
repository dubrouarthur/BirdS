"""Hints for check_identifier (birds/harness/tools/opendata/identifier.py): an IBAN, a VAT number, or a SIREN /
SIRET the user asks to verify, written in their own words. The model decides; this parser only prefills the clear
asks and names the known look-alikes (a piece of writing that quotes an IBAN, a made-up example, code)."""

from __future__ import annotations

import re

from birds.harness import identifiers as I
from birds.harness.intents import Intent

# « vérifie », « est-il valide », « c'est bon ? », « check », « is … valid »
VERIFY = re.compile(
    r"v[ée]rifi\w*|valid\w*|contr[ôo]l\w*|\bcorrecte?s?\b|\bbon\b|\bjuste\b|\bexiste\b|\bfaux\b|\berron[ée]e?\b|"
    r"\bcheck\w*|\bverif\w*|\bright\b|\bwrong\b|\bcl[ée]\b|\bluhn\b|\bmod\s*97\b|\bdoute\b|"
    r"quelle\s+banque|which\s+bank|quel\s+pays|which\s+country",
    re.I,
)
VALIDITY = re.compile(r"valid\w*|\bcorrecte?s?\b|\bbon\b|\bjuste\b|\bexiste\b|\bfaux\b|\berron[ée]e?\b|\bright\b|"
                      r"\bwrong\b|\bcl[ée]\b|\bluhn\b|bien\s+form[ée]", re.I)  # fmt: skip
SIREN_WORD = re.compile(r"\b(?:siren|siret)\b", re.I)
# a piece of writing, code or a made-up example: the identifier is content there, never something to verify
WRITING = re.compile(
    r"\b(?:r[ée]dig\w*|[ée]cri(?:s|re|vez|t)\b|mail|e-mail|courriel|lettre|tradui\w*|translat\w*|draft|write|"
    r"reformule\w*|r[ée]sum\w*|summari[sz]\w*|script|python|javascript|regex|fonction|function|g[ée]n[èe]re\w*|"
    r"generate|invente\w*|mets\s+en\s+forme|formate\w*|masque\w*|anonymis\w*)\b",
    re.I,
)
SHORT = 48  # a message that is little more than the identifier itself


def identifier(text: str, lang: str = "fr") -> Intent | None:
    t = " ".join(str(text or "").replace("’", "'").split())
    if not t or len(t) > 240 or WRITING.search(t):
        return None
    found = I.find(t)
    if not found:
        return None
    kind, value = found[0]
    asks = bool(VERIFY.search(t) or VALIDITY.search(t))
    if kind == "iban":
        ok = asks or len(t) <= SHORT  # « voici notre IBAN … pour la facture »: quoted, not to verify
    elif kind == "vat":
        ok = asks or len(t) <= SHORT
    else:
        # nine or fourteen digits: a company number only when the words say so AND ask to verify it. A number whose
        # key is right and that is only « to check » keeps its company card (find_company, as before); the verdict
        # card is for a question about validity itself, or a number whose key is wrong
        ok = asks and SIREN_WORD.search(t) and (VALIDITY.search(t) or not I.check(value)["valid"])
    if not ok:
        return None
    return Intent("check_identifier", {"value": value, "kind": kind}, keep_web=False, mode="verify")


def grounded(value: str, src: str) -> bool:
    """The identifier the model wrote is one the user typed (spaces, dots and case aside)."""
    v, s = I.compact(value), I.compact(src)
    if len(v) < 9:
        return False
    alt = "GR" + v[2:] if v.startswith("EL") else "EL" + v[2:] if v.startswith("GR") else v
    return v in s or alt in s or (v.startswith("FR") and len(v) == 13 and v[2:] in s)


def veto(text: str) -> str:
    t = text or ""
    if not I.find(t):
        return "identifier: none written in the user's words"
    if WRITING.search(t):
        return "identifier false trigger (writing, code or an example to produce)"
    return ""
