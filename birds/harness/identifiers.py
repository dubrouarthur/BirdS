"""Exact checks of business identifiers, computed here (never by the model, never sent anywhere):

- IBAN (ISO 13616): country and its registered length, the mod 97 check (ISO 7064), and for France and Monaco the
  bank and branch codes with the RIB key;
- SIREN (9 digits) and SIRET (14 digits): the Luhn key (INSEE), with La Poste's own rule for its SIRETs;
- intra-community VAT number: the member state's format, and for France the key computed from the SIREN.

Pure functions: no network, no logging. An identifier is personal or business-sensitive data: callers never write
one to a log (``mask`` gives what may be shown in a step line or a log).
"""

from __future__ import annotations

import re

# ISO 13616 registry: country code -> total IBAN length
IBAN_LENGTHS = {
    "AD": 24, "AE": 23, "AL": 28, "AT": 20, "AZ": 28, "BA": 20, "BE": 16, "BG": 22, "BH": 22, "BR": 29, "BY": 28,
    "CH": 21, "CR": 22, "CY": 28, "CZ": 24, "DE": 22, "DK": 18, "DO": 28, "EE": 20, "EG": 29, "ES": 24, "FI": 18,
    "FO": 18, "FR": 27, "GB": 22, "GE": 22, "GI": 23, "GL": 18, "GR": 27, "GT": 28, "HR": 21, "HU": 28, "IE": 22,
    "IL": 23, "IQ": 23, "IS": 26, "IT": 27, "JO": 30, "KW": 30, "KZ": 20, "LB": 28, "LC": 32, "LI": 21, "LT": 20,
    "LU": 20, "LV": 21, "MC": 27, "MD": 24, "ME": 22, "MK": 19, "MR": 27, "MT": 31, "MU": 30, "NL": 18, "NO": 15,
    "PK": 24, "PL": 28, "PS": 29, "PT": 25, "QA": 29, "RO": 24, "RS": 22, "SA": 24, "SC": 31, "SE": 24, "SI": 19,
    "SK": 24, "SM": 27, "ST": 25, "SV": 28, "TL": 23, "TN": 24, "TR": 26, "UA": 29, "VA": 22, "VG": 24, "XK": 20,
}  # fmt: skip

# French bank codes (the first five digits of a French BBAN) known offline: a short list of national codes, each one
# public on the bank's own RIBs. Any other code is shown as a code, never guessed as a name.
FR_BANKS = {
    "30004": "BNP Paribas",
    "30003": "Société Générale",
    "30002": "LCL (Crédit Lyonnais)",
    "20041": "La Banque Postale",
    "30066": "CIC",
    "10278": "Crédit Mutuel",
    "40618": "BoursoBank (Boursorama)",
    "16958": "Qonto",
}

# member state prefix -> the national part of its VAT number (European Commission, VIES « FAQ: structure »)
VAT_FORMATS = {
    "AT": r"U\d{8}", "BE": r"[01]\d{9}", "BG": r"\d{9,10}", "CY": r"\d{8}[A-Z]", "CZ": r"\d{8,10}", "DE": r"\d{9}",
    "DK": r"\d{8}", "EE": r"\d{9}", "EL": r"\d{9}", "ES": r"[A-Z0-9]\d{7}[A-Z0-9]", "FI": r"\d{8}",
    "FR": r"[A-HJ-NP-Z0-9]{2}\d{9}", "HR": r"\d{11}", "HU": r"\d{8}", "IE": r"\d{7}[A-Z]{1,2}|\d[A-Z+*]\d{5}[A-Z]",
    "IT": r"\d{11}", "LT": r"\d{9}|\d{12}", "LU": r"\d{8}", "LV": r"\d{11}", "MT": r"\d{8}", "NL": r"\d{9}B\d{2}",
    "PL": r"\d{10}", "PT": r"\d{9}", "RO": r"\d{2,10}", "SE": r"\d{12}", "SI": r"\d{8}", "SK": r"\d{10}",
    "XI": r"\d{9}|\d{12}|GD\d{3}|HA\d{3}",
}  # fmt: skip
VAT_ISO = {"EL": "GR", "XI": "GB"}  # the prefix's country, where it is not the ISO code (Greece, Northern Ireland)
LA_POSTE = "356000000"
KINDS = ("iban", "siren", "siret", "vat")

_SEP = re.compile(r"[\s.\-_/  ]+")


def compact(value) -> str:
    """Upper case, without the spaces, dots and dashes people write in an identifier."""
    return _SEP.sub("", str(value or "")).upper()


def luhn(digits: str) -> bool:
    if not digits.isdigit():
        return False
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2:
            n = n * 2 - 9 if n > 4 else n * 2
        total += n
    return total % 10 == 0


def mod97(iban: str) -> int:
    """ISO 7064 mod 97-10 of an IBAN (letters A=10 … Z=35, the first four characters moved to the end)."""
    s = iban[4:] + iban[:4]
    rem = 0
    for ch in s:
        v = int(ch, 36)
        rem = (rem * (100 if v > 9 else 10) + v) % 97
    return rem


_RIB_LETTERS = {**{c: str(i % 9 + 1) for i, c in enumerate("ABCDEFGHI")}, **{c: str(i % 9 + 1) for i, c in enumerate("JKLMNOPQR")},
                **{c: str(i % 9 + 2) for i, c in enumerate("STUVWXYZ")}}  # fmt: skip


def rib_key_ok(bban: str) -> bool:
    """The French RIB key: 97 − ((89 × bank + 15 × branch + 3 × account) mod 97), letters of the account read as
    digits (A, J = 1; B, K, S = 2; … I, R, Z = 9)."""
    if len(bban) != 23 or not bban[:10].isdigit() or not bban[21:].isdigit():
        return False
    account = "".join(_RIB_LETTERS.get(c, c) for c in bban[10:21])
    if not account.isdigit():
        return False
    return 97 - (89 * int(bban[:5]) + 15 * int(bban[5:10]) + 3 * int(account)) % 97 == int(bban[21:])


def iban_for(country: str, bban: str) -> str:
    """The IBAN of a BBAN: its two check digits computed (98 − mod 97 of BBAN + country + « 00 »)."""
    cc, b = country.upper(), compact(bban)
    return f"{cc}{98 - mod97(f'{cc}00{b}'):02d}{b}"


def fr_vat_key(siren: str) -> str:
    """The two-digit key of a French VAT number: (12 + 3 × (SIREN mod 97)) mod 97."""
    return f"{(12 + 3 * (int(siren) % 97)) % 97:02d}"


def kind_of(value, hint: str = "") -> str:
    """iban | siren | siret | vat, or '' when the text is none of them. ``hint``: the kind the caller named."""
    v = compact(value)
    h = str(hint or "").strip().lower()
    h = {"tva": "vat", "rib": "iban"}.get(h, h)
    if not v:
        return ""
    if h == "vat" and v.isdigit() and len(v) == 11:  # « TVA 40303265045 »: a French number without its prefix
        return "vat"
    if v.isdigit():
        if h in ("siren", "siret") and len(v) in (9, 14):
            return "siret" if len(v) == 14 else "siren"
        return {9: "siren", 14: "siret"}.get(len(v), "")
    if not re.fullmatch(r"[A-Z]{2}[A-Z0-9+*]{2,32}", v):
        return ""
    cc = "EL" if v[:2] == "GR" and len(v) == 11 else v[:2]
    if cc in VAT_FORMATS and re.fullmatch(VAT_FORMATS[cc], v[2:]):
        return "vat"
    if h in ("iban", "vat"):
        return h
    if v[2:4].isdigit() and len(v) >= 15:
        return "iban"
    return "vat" if cc in VAT_FORMATS else ""


def group4(v: str) -> str:
    return " ".join(v[i : i + 4] for i in range(0, len(v), 4))


def mask(value) -> str:
    """What may be shown in a step line or written to a log: the first four and last two characters."""
    v = compact(value)
    return v if len(v) <= 6 else f"{v[:4]}…{v[-2:]}"


def check_iban(value) -> dict:
    """{kind, value, pretty, valid, checks: {country, length, mod97[, rib]}, country, [bank_code, branch_code, bank]}.
    A check is True, False, or None when an earlier one failed and it could not be made."""
    v = compact(value)
    out = {"kind": "iban", "value": v, "pretty": group4(v), "country": v[:2] if v[:2].isalpha() else "",
           "checks": {"country": None, "length": None, "mod97": None}, "expected_length": None}  # fmt: skip
    want = IBAN_LENGTHS.get(v[:2])
    shaped = bool(re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]+", v))
    out["checks"]["country"] = want is not None
    out["expected_length"] = want
    if want is not None:
        out["checks"]["length"] = len(v) == want
    if shaped and want is not None and len(v) == want:
        out["checks"]["mod97"] = mod97(v) == 1
    if v[:2] in ("FR", "MC") and shaped and len(v) == 27:
        bban = v[4:]
        out["bank_code"], out["branch_code"] = bban[:5], bban[5:10]
        out["checks"]["rib"] = rib_key_ok(bban)
        if v[:2] == "FR" and bban[:5] in FR_BANKS:
            out["bank"] = FR_BANKS[bban[:5]]
    out["valid"] = all(x is True for x in out["checks"].values())
    return out


def check_siren(value) -> dict:
    """SIREN or SIRET by its length: {kind, value, pretty, valid, checks: {digits, luhn}, siren, [nic], vat}."""
    v = compact(value)
    kind = "siret" if len(v) == 14 else "siren"
    ok_digits = v.isdigit() and len(v) in (9, 14)
    out = {"kind": kind, "value": v, "checks": {"digits": ok_digits, "luhn": None},
           "pretty": " ".join(x for x in (v[:3], v[3:6], v[6:9], v[9:]) if x)}  # fmt: skip
    if ok_digits:
        key = luhn(v)
        if kind == "siret" and not key and v[:9] == LA_POSTE:
            key = sum(int(c) for c in v) % 5 == 0  # La Poste's establishments: the sum of the digits, multiple of 5
            out["la_poste"] = True
        out["checks"]["luhn"] = key
        if kind == "siret":
            out["checks"]["siren"] = luhn(v[:9])
            out["nic"] = v[9:]
        out["siren"] = v[:9]
        if luhn(v[:9]):
            out["vat"] = f"FR{fr_vat_key(v[:9])}{v[:9]}"
    out["valid"] = all(x is True for x in out["checks"].values())
    return out


def check_vat(value) -> dict:
    """{kind, value, pretty, valid, checks: {country, format[, key, siren]}, country, number}: ``valid`` here is the
    local verdict only (format and, for France, the key); whether the number is registered is VIES's answer."""
    v = compact(value)
    if v.isdigit() and len(v) == 11:
        v = "FR" + v
    if v[:2] == "GR":
        v = "EL" + v[2:]
    cc, num = v[:2], v[2:]
    out = {"kind": "vat", "value": v, "pretty": f"{cc} {num}" if num else v, "country": VAT_ISO.get(cc, cc),
           "prefix": cc, "number": num, "checks": {"country": cc in VAT_FORMATS, "format": None}}  # fmt: skip
    if cc in VAT_FORMATS:
        out["checks"]["format"] = bool(re.fullmatch(VAT_FORMATS[cc], num))
    if cc == "FR" and out["checks"]["format"]:
        siren = num[2:]
        out["siren"] = siren
        out["checks"]["siren"] = luhn(siren)
        if num[:2].isdigit():
            out["checks"]["key"] = num[:2] == fr_vat_key(siren)
        else:
            out["letter_key"] = True  # a key with letters (allowed by the format): only VIES can confirm it
    out["valid"] = all(x is True for x in out["checks"].values())
    return out


def check(value, hint: str = "") -> dict | None:
    kind = kind_of(value, hint)
    if not kind:
        return None
    return {"iban": check_iban, "siren": check_siren, "siret": check_siren, "vat": check_vat}[kind](value)


# ---------------------------------------------------------------- finding one in a sentence

_IBAN_HEAD = re.compile(r"(?<![A-Za-z0-9])([A-Za-z]{2}\d{2})(?=[ .\-]?[A-Za-z0-9])")
_IBAN_PIECE = re.compile(r"[ .\-]?([A-Za-z0-9]{1,30})(?![A-Za-z0-9])|[ .\-]?([A-Za-z0-9]+)")
_VAT_IN = re.compile(r"(?<![A-Za-z0-9])((?:AT|BE|BG|CY|CZ|DE|DK|EE|EL|GR|ES|FI|FR|HR|HU|IE|IT|LT|LU|LV|MT|NL|PL|PT|RO|SE|"
                     r"SI|SK|XI)[ ]?[A-Z0-9+*]{2}(?:[ .]?[A-Z0-9]{1,4}){1,4})(?![A-Za-z0-9])")  # fmt: skip
_DIGITS_IN = re.compile(r"(?<![\d.,A-Za-z])\d(?:[ .\u00a0\u202f]?\d)*(?![A-Za-z])")


def _iban_at(t: str, m) -> tuple[str, int] | None:
    """The IBAN that starts at ``m`` (country and check digits): the groups that follow, joined up to the country's
    registered length; a word of the sentence (« et », « merci ») is never swallowed."""
    head = m.group(1).upper()
    want = IBAN_LENGTHS.get(head[:2])
    if want is None:
        return None
    v, pos = head, m.end()
    while len(v) < 34:
        p = _IBAN_PIECE.match(t, pos)
        piece = (p.group(1) or p.group(2) or "") if p else ""
        # a group of an IBAN holds a digit or is written in capitals (« WEST », « ABNA »)
        if not piece or not (any(c.isdigit() for c in piece) or piece.isupper()) or len(v) + len(piece) > 34:
            break
        v, pos = v + piece.upper(), p.end()
        if len(v) == want:
            break
    return (v, pos) if len(v) >= 15 else None


def find(text: str) -> list[tuple[str, str]]:
    """The identifiers written in ``text``: [(kind, compact value)], an IBAN first, then VAT numbers, then 9 or 14
    digits (a SIREN or SIRET by their length, valid or not: the check says which)."""
    t = str(text or "")
    out: list[tuple[str, str]] = []
    spans: list[tuple[int, int]] = []

    def free(a: int, b: int) -> bool:
        return all(b <= x or a >= y for x, y in spans)

    for m in _IBAN_HEAD.finditer(t):
        got = _iban_at(t, m)
        if got and free(m.start(), got[1]) and kind_of(got[0]) == "iban":
            out.append(("iban", got[0]))
            spans.append((m.start(), got[1]))
    for m in _VAT_IN.finditer(t):
        v = compact(m.group(1))
        fmt = VAT_FORMATS.get("EL" if v[:2] == "GR" else v[:2], "$^")
        if free(*m.span()) and kind_of(v) == "vat" and re.fullmatch(fmt, v[2:]):
            out.append(("vat", v))
            spans.append(m.span())
    for m in _DIGITS_IN.finditer(t):
        v = compact(m.group(0))
        if free(*m.span()) and len(v) in (9, 14) and not re.match(r"[.,]\d", t[m.end() :]):
            out.append(("siret" if len(v) == 14 else "siren", v))
    return out
