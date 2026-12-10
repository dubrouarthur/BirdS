"""QR codes made by Bird (make_qr): a link, a text, a Wi-Fi network, a contact card (vCard) or a SEPA payment (EPC).

Everything is computed here with segno (BSD licence, ISO/IEC 18004): no network, no third-party generator. The
payload follows the format each phone reads: ``WIFI:T:WPA;S:…;P:…;;`` (the de facto Wi-Fi format), vCard 3.0
(RFC 2426), and the European Payments Council's « SEPA Credit Transfer » QR (EPC069-12, version 002, UTF-8, EUR,
an amount from 0.01 to 999 999 999.99, an IBAN whose mod-97 key is right, a beneficiary of at most 70 characters).

Every value comes from the user's own words (``fields`` reads them; a value the model writes is kept only if the user
wrote it: ``grounded``). Privacy: nothing is logged (guard.PRIVATE_ARGS masks every field), nothing is cached
(answer_cache keeps public tools only), the card shows a password or an IBAN masked until the person reveals it, and
an IBAN never leaves the server except inside the person's own card.

Pure functions, no I/O.
"""

from __future__ import annotations

import re
import unicodedata
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

KINDS = ("url", "text", "wifi", "vcard", "epc")
MAX_TEXT = 600
QUIET = 4  # the quiet zone ISO/IEC 18004 asks for, in modules
SOURCE = {
    "fr": {"label": "QR code généré par Bird (segno, licence BSD)", "license": "Norme ISO/IEC 18004 — libre "
           "réutilisation", "epc": "Format EPC069-12 du Conseil européen des paiements (virement SEPA)"},
    "en": {"label": "QR code made by Bird (segno, BSD licence)", "license": "ISO/IEC 18004 standard — free to reuse",
           "epc": "European Payments Council EPC069-12 format (SEPA credit transfer)"},
}  # fmt: skip


class QrError(ValueError):
    """A value that cannot be encoded as asked; ``str(e)`` says why (English, for the model)."""


def fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or "").replace("’", "'"))
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


# ---------------------------------------------------------------- reading the user's words

_URL = re.compile(r"\b(?:https?://[^\s<>\"'«»]+|www\.[^\s<>\"'«»]+|[a-z0-9][a-z0-9-]{0,62}(?:\.[a-z0-9-]{1,63})*\."
                  r"(?:fr|com|org|net|eu|io|be|ch|ca|de|es|it|uk|co|app|dev|gouv\.fr|info|biz|me|ai)(?:/[^\s<>\"'«»]*)?)",
                  re.I)  # fmt: skip
_EMAIL = re.compile(r"\b[\w.+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63})+\b")
_PHONE = re.compile(r"(?<![\w+])(?:\+\d{1,3}[\s.]?\(?\d\)?(?:[\s.-]?\d{1,4}){2,5}|0\d(?:[\s.-]?\d{2}){4})(?!\d)")
_QUOTED = re.compile(r"[«\"“]\s*([^»\"”]{1,600}?)\s*[»\"”]")
_SSID = re.compile(r"\b(?:r[ée]seau|ssid|wi-?fi|wlan|network|box)\s*(?:wi-?fi\s*)?(?:nomm[ée]|appel[ée]|named|called|:|=)?"
                   r"\s*[«\"“]?\s*(?P<v>[^\s«»\"“”,;]{1,32}(?:\s+[^\s«»\"“”,;:]{1,32}){0,2}?)\s*[»\"”]?"
                   r"(?=\s*(?:,|;|$|\s+(?:avec|et|with|and|mot|mdp|password|pass|cl[ée]|code|s[ée]curit|wpa|wep)\b))",
                   re.I)  # fmt: skip
_PASS = re.compile(r"\b(?:mot\s+de\s+passe|mdp|password|passcode|cl[ée]\s+wi-?fi|cl[ée]\s+wpa|cl[ée]\s+de\s+s[ée]curit[ée]|"
                   r"key)\s*(?:est|is|:|=)?\s*[«\"“]?\s*(?P<v>[^\s«»\"“”]{1,63})\s*[»\"”]?", re.I)  # fmt: skip
_OPEN = re.compile(r"\b(?:sans\s+mot\s+de\s+passe|ouvert|open\s+network|no\s+password|without\s+(?:a\s+)?password|"
                   r"nopass)\b", re.I)  # fmt: skip
_AMOUNT = re.compile(r"(?<![\w.,])(?P<v>\d{1,3}(?:[   .]\d{3})*(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)\s*"
                     r"(?:€|eur(?:os?)?\b)|(?:€|EUR)\s*(?P<w>\d+(?:[.,]\d{1,2})?)", re.I)  # fmt: skip
_BIC = re.compile(r"\b(?:bic|swift)\s*(?::|=)?\s*(?P<v>[A-Z]{4}[A-Z]{2}[A-Z0-9]{2}(?:[A-Z0-9]{3})?)\b", re.I)
_BENEF = re.compile(r"\b(?:b[ée]n[ée]ficiaire|[àa]\s+l'ordre\s+de|au\s+nom\s+de|beneficiary|payee|pay\s+to|"
                    r"titulaire)\s*(?::|=)?\s*[«\"“]?\s*(?P<v>[^,;«»\"“”\n]{2,70}?)\s*[»\"”]?"
                    r"(?=\s*(?:,|;|$|\s+(?:iban|bic|montant|pour|avec|r[ée]f|motif|de\s+\d|amount|for|with)\b))",
                    re.I)  # fmt: skip
_REF = re.compile(r"\b(?:(?:r[ée]f[ée]rence|motif|libell[ée]|communication|reference|memo|remittance)\b|r[ée]f\b\.?)\s*"
                  r"(?::|=)?\s*[«\"“]?\s*(?P<v>[^,;«»\"“”\n]{1,140}?)\s*[»\"”]?(?=\s*(?:,|;|$|\s+(?:iban|bic|montant|"
                  r"pour|amount)\b))", re.I)  # fmt: skip
_INVOICE = re.compile(r"\b(?:facture|invoice)\s*(?:n[°o]\s*|no\.?\s*|#\s*)?(?P<v>[A-Z0-9][\w/-]{1,30})", re.I)
_NAME = re.compile(r"\b(?:nom|name|contact|(?:carte\s+de\s+(?:visite|contact)|vcard|business\s+card|contact\s+card)"
                   r"(?:\s+(?:de|pour|for|of))?|pour|for)\s*(?::|=)?\s*(?P<v>[A-ZÀ-Ý][\w'À-ÿ-]+(?:\s+[A-ZÀ-Ý][\w'À-ÿ-]+){1,3})")  # fmt: skip
_ORG = re.compile(r"\b(?:soci[ée]t[ée]|entreprise|company|organisation|organization|chez|at)\s*(?::|=)?\s*"
                  r"(?P<v>[A-ZÀ-Ý0-9][\w&'À-ÿ.-]*(?:\s+[A-ZÀ-Ý0-9][\w&'À-ÿ.-]*){0,3})")  # fmt: skip
# « paiement de 120 € à Atelier Lune », « pay €50 to Jean Dupont »: a capitalised name after à / to (fallback)
_TO = re.compile(r"(?:\b[àa]|\bto)\s+(?P<v>[A-ZÀ-Ý][\w&'À-ÿ.-]*(?:\s+(?:[A-ZÀ-Ý0-9][\w&'À-ÿ.-]*|de|du|des|la|le|et|&)){0,5})"
                 r"(?=\s*(?:,|;|$|\s+(?:iban|bic|montant|pour|avec|r[ée]f|amount|for|with)\b))")  # fmt: skip
# « … QR code: Marie Curie, +33 … »: the first capitalised name after a colon (fallback)
_COLON_NAME = re.compile(r":\s*(?P<v>[A-ZÀ-Ý][\w'À-ÿ-]+(?:\s+[A-ZÀ-Ý][\w'À-ÿ-]+){1,3})(?=\s*(?:,|;|$|\s+\+?\d))")
_TITLE = re.compile(r"\b(?:poste|fonction|titre|job\s+title|title|r[ôo]le)\s*(?::|=)\s*(?P<v>[^,;\n]{2,60}?)"
                    r"(?=\s*(?:,|;|$))", re.I)  # fmt: skip


def _strip_url(u: str) -> str:
    return u.rstrip(".,;:!?)»")


def find_url(text: str) -> str:
    t = re.sub(_EMAIL, " ", text or "")
    m = _URL.search(t)
    return _strip_url(m.group(0)) if m else ""


def fields(text: str, kind: str) -> dict:
    """The values of a ``kind`` the user's words give, as written (nothing guessed). Pure."""
    t = " ".join(str(text or "").split())
    out: dict = {}
    if kind == "url":
        u = find_url(t)
        if u:
            out["data"] = u
    elif kind == "text":
        m = _QUOTED.search(t)
        if m:
            out["data"] = m.group(1).strip()
        else:
            m = re.search(r"(?:contenant|qui\s+(?:dit|affiche)|avec\s+le\s+texte|containing|that\s+says|with\s+the\s+text)"
                          r"\s*:?\s*(.{1,600})$", t, re.I)  # fmt: skip
            if m:
                out["data"] = m.group(1).strip(" .")
            else:
                m = re.search(r":\s*(.{1,600})$", t)
                if m:
                    out["data"] = m.group(1).strip()
    elif kind == "wifi":
        for m in _SSID.finditer(t):
            v = re.sub(r"^(?:(?:r[ée]seau|ssid|wi-?fi|network|nomm[ée]|appel[ée]|named|called)\b\s*:?\s*)+", "",
                       m.group("v").strip(), flags=re.I).strip(" «»\"“”")  # fmt: skip
            if v and not re.fullmatch(r"(?:avec|et|with|and|mot|mdp|password|pass|invit[ée]s?|guests?|qr(?:\s*-?\s*codes?)?|codes?)", v, re.I) and \
                    not re.match(r"(?:des?|du|pour|of|for|the|le|la|les|mon|ma|notre|my|our)\b", v, re.I):
                out["ssid"] = v
                break
        m = _PASS.search(t)
        if m:
            out["password"] = m.group("v").rstrip(",;")
        if _OPEN.search(t):
            out["security"] = "nopass"
            out.pop("password", None)
        elif re.search(r"\bwep\b", t, re.I):
            out["security"] = "WEP"
        if re.search(r"\b(?:cach[ée]|masqu[ée]|hidden)\b", t, re.I):
            out["hidden"] = "yes"
    elif kind == "vcard":
        m = _NAME.search(t) or _COLON_NAME.search(t)
        if m and re.fullmatch(r"(?:QR|Qr)(?:\s+\w+)?", m.group("v").strip()):
            m = _COLON_NAME.search(t)
        if m:
            out["name"] = m.group("v").strip()
        m = _EMAIL.search(t)
        if m:
            out["email"] = m.group(0)
        m = _PHONE.search(t)
        if m:
            out["phone"] = m.group(0).strip()
        m = _ORG.search(t)
        if m and m.group("v") not in (out.get("name") or ""):
            out["org"] = m.group("v").strip()
        m = _TITLE.search(t)
        if m:
            out["title"] = m.group("v").strip()
        u = find_url(t)
        if u and "@" not in u and u not in (out.get("email") or ""):
            out["url"] = u
    elif kind == "epc":
        from birds.harness import identifiers as I

        for k, v in I.find(t):
            if k == "iban":
                out["iban"] = v
                break
        m = _AMOUNT.search(t)
        if m:
            out["amount"] = (m.group("v") or m.group("w")).replace(" ", "").replace(" ", "").replace(" ", "")
        m = _BIC.search(t)
        if m:
            out["bic"] = m.group("v").upper()
        m = _BENEF.search(t) or _TO.search(t)
        if m:
            out["beneficiary"] = m.group("v").strip()
        m = _REF.search(t) or _INVOICE.search(t)
        if m:
            out["reference"] = (m.group(0) if m.re is _INVOICE else m.group("v")).strip()
    return out


def grounded(value: str, src: str) -> bool:
    """A value the model wrote is one the user typed (spaces, case and accents aside)."""
    v = re.sub(r"\s+", "", fold(value))
    s = re.sub(r"\s+", "", fold(src))
    return bool(v) and v in s


# ---------------------------------------------------------------- payloads

def _amount(raw: str) -> Decimal:
    s = str(raw or "").strip().replace(" ", "").replace(" ", "").replace(" ", "")
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?", s):  # 1.250,50
        s = s.replace(".", "").replace(",", ".")
    s = s.replace(",", ".")
    try:
        d = Decimal(s).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except InvalidOperation:
        raise QrError(f"« {raw[:20]} » is not an amount") from None
    if not Decimal("0.01") <= d <= Decimal("999999999.99"):
        raise QrError("a SEPA QR amount is between 0.01 and 999 999 999.99 EUR")
    return d


def _clean(v, limit: int) -> str:
    s = re.sub(r"[\x00-\x1f\x7f]", " ", str(v or "")).strip()
    return " ".join(s.split())[:limit]


def payload(kind: str, f: dict) -> tuple[str, dict]:
    """(the encoded text, what the card shows) for ``kind`` and its fields; raises QrError."""
    from segno import helpers

    if kind == "url":
        u = _clean(f.get("data"), 600)
        if not u:
            raise QrError("no link given")
        if not re.match(r"https?://", u, re.I):
            u = "https://" + u
        if not re.fullmatch(r"https?://[^\s<>\"]{3,600}", u):
            raise QrError("not a web address")
        return u, {"url": u}
    if kind == "text":
        s = str(f.get("data") or "").strip()
        if not s:
            raise QrError("no text given")
        if len(s) > MAX_TEXT:
            raise QrError(f"a text of at most {MAX_TEXT} characters")
        return s, {"text": s}
    if kind == "wifi":
        ssid = _clean(f.get("ssid"), 32)
        if not ssid:
            raise QrError("the network name (SSID) is missing")
        sec = str(f.get("security") or "").upper()
        pw = str(f.get("password") or "")
        if sec in ("NOPASS", "NONE", "OPEN"):
            sec, pw = "nopass", ""
        elif not pw:
            raise QrError("the Wi-Fi password is missing (or say the network is open)")
        else:
            sec = "WEP" if sec == "WEP" else "WPA"
            if len(pw) > 63:
                raise QrError("a Wi-Fi password has at most 63 characters")
        hidden = str(f.get("hidden") or "").lower() in ("yes", "true", "1", "oui")
        data = helpers.make_wifi_data(ssid=ssid, password=pw or None, security=sec, hidden=hidden)
        return data, {"ssid": ssid, "security": "WPA/WPA2/WPA3" if sec == "WPA" else sec, "password": pw,
                      "hidden": hidden}  # fmt: skip
    if kind == "vcard":
        name = _clean(f.get("name"), 80)
        if not name:
            raise QrError("the contact's name is missing")
        parts = name.split()
        n = f"{parts[-1]};{' '.join(parts[:-1])}" if len(parts) > 1 else name
        email = _clean(f.get("email"), 120)
        if email and not _EMAIL.fullmatch(email):
            raise QrError("the email address does not read")
        phone = _clean(f.get("phone"), 30)
        if phone and not re.fullmatch(r"\+?[\d\s().-]{6,30}", phone):
            raise QrError("the phone number does not read")
        url = _clean(f.get("url"), 200)
        if url and not re.match(r"https?://", url, re.I):
            url = "https://" + url
        data = helpers.make_vcard_data(name=n, displayname=name, email=email or None, phone=phone or None,
                                       url=url or None, org=_clean(f.get("org"), 80) or None,
                                       title=_clean(f.get("title"), 60) or None)  # fmt: skip
        show = {k: v for k, v in (("name", name), ("org", _clean(f.get("org"), 80)), ("title", _clean(f.get("title"), 60)),
                                  ("phone", phone), ("email", email), ("url", url)) if v}  # fmt: skip
        return data, show
    if kind == "epc":
        from birds.harness import identifiers as I

        iban = I.compact(str(f.get("iban") or ""))
        if not iban:
            raise QrError("the IBAN is missing")
        res = I.check(iban)
        if res.get("kind") != "iban" or not res.get("valid"):
            raise QrError("the IBAN's key is wrong (mod 97): check it before making a payment code")
        name = _clean(f.get("beneficiary"), 70)
        if not name:
            raise QrError("the beneficiary's name is missing")
        amount = _amount(f["amount"]) if str(f.get("amount") or "").strip() else None
        bic = _clean(f.get("bic"), 11).upper().replace(" ", "")
        if bic and not re.fullmatch(r"[A-Z]{6}[A-Z0-9]{2}(?:[A-Z0-9]{3})?", bic):
            raise QrError("the BIC does not read")
        ref = _clean(f.get("reference"), 140)
        # EPC069-12 v002: BCD, 002, 1 (UTF-8), SCT, BIC (optional in the EEA), name, IBAN, EUR amount, purpose,
        # structured reference (empty), unstructured remittance text
        lines = ["BCD", "002", "1", "SCT", bic, name, iban, f"EUR{amount}" if amount is not None else "", "", "", ref]
        data = "\n".join(lines).rstrip("\n")
        if len(data.encode("utf-8")) > 331:
            raise QrError("the payment text is too long for the EPC format")
        show = {"beneficiary": name, "iban": iban, "bic": bic, "amount": str(amount) if amount is not None else "",
                "reference": ref}  # fmt: skip
        return data, show
    raise QrError(f"unknown kind {kind}")


def matrix_path(qr) -> tuple[str, int]:
    """(SVG path of the dark modules, size with the quiet zone): one rectangle per horizontal run."""
    rows = [list(r) for r in qr.matrix]
    n = len(rows)
    parts = []
    for y, row in enumerate(rows):
        x = 0
        while x < n:
            if row[x]:
                s = x
                while x < n and row[x]:
                    x += 1
                parts.append(f"M{s + QUIET} {y + QUIET}h{x - s}v1h-{x - s}z")
            else:
                x += 1
    return "".join(parts), n + 2 * QUIET


def make(kind: str, f: dict, lang: str = "fr") -> dict:
    """The card for a QR code: the modules as one SVG path, what it encodes (for the eye and screen readers),
    version, correction level, the next steps. Raises QrError."""
    import segno

    if kind not in KINDS:
        raise QrError(f"unknown kind {kind}")
    data, show = payload(kind, f)
    # a printed code meant to be scanned from a distance keeps quartile correction; a long payload drops to medium
    err = "q" if len(data.encode("utf-8")) <= 400 else "m"
    if kind == "epc":
        err = "m"  # EPC069-12 asks for level M
    try:
        qr = segno.make(data, error=err, micro=False, boost_error=False, encoding="utf-8" if kind == "epc" else None)
    except Exception:  # noqa: BLE001 - segno's DataOverflowError and the like
        raise QrError("too much data for one QR code") from None
    path, size = matrix_path(qr)
    lg = "en" if lang == "en" else "fr"
    w = {"type": "qr", "v": 1, "kind": kind, "path": path, "size": size, "version": int(qr.version),
         "error": str(qr.error).upper(), "show": show, "chars": len(data), "asks": asks(kind, show, lg),
         "source": {"label": SOURCE[lg]["label"], "license": SOURCE[lg]["license"]}}  # fmt: skip
    if kind == "epc":
        w["source"]["format"] = SOURCE[lg]["epc"]
    w["title"] = title(kind, show, lg)
    w["alt"] = alt(kind, show, lg)
    return w


def mask_iban(iban: str) -> str:
    s = re.sub(r"\s+", "", iban or "")
    return f"{s[:4]} •••• {s[-3:]}" if len(s) > 8 else "••••"


def title(kind: str, show: dict, lang: str = "fr") -> str:
    fr = lang != "en"
    if kind == "url":
        host = re.sub(r"^https?://", "", show["url"]).split("/")[0]
        return f"Lien vers {host}" if fr else f"Link to {host}"
    if kind == "text":
        return "Texte" if fr else "Text"
    if kind == "wifi":
        return f"Wi-Fi « {show['ssid']} »" if fr else f"Wi-Fi “{show['ssid']}”"
    if kind == "vcard":
        return f"Contact : {show['name']}" if fr else f"Contact: {show['name']}"
    amt = show.get("amount")
    who = show["beneficiary"]
    if fr:
        return f"Paiement à {who}" + (f" — {amt.replace('.', ',')} €" if amt else "")
    return f"Payment to {who}" + (f" — €{amt}" if amt else "")


def alt(kind: str, show: dict, lang: str = "fr") -> str:
    """What the code holds, said without the secret (a Wi-Fi password, a full IBAN)."""
    fr = lang != "en"
    if kind == "url":
        return (f"QR code qui ouvre {show['url']}" if fr else f"QR code that opens {show['url']}")
    if kind == "text":
        return (f"QR code du texte : {show['text'][:200]}" if fr else f"QR code of the text: {show['text'][:200]}")
    if kind == "wifi":
        return (f"QR code de connexion au Wi-Fi « {show['ssid']} »" + (" (réseau ouvert)" if show["security"] ==
                                                                        "nopass" else "") if fr else
                f"QR code to join the Wi-Fi “{show['ssid']}”" + (" (open network)" if show["security"] == "nopass"
                                                                  else ""))  # fmt: skip
    if kind == "vcard":
        return (f"QR code de la carte de contact de {show['name']}" if fr else
                f"QR code of {show['name']}'s contact card")  # fmt: skip
    return (f"QR code de virement SEPA à {show['beneficiary']}, IBAN {mask_iban(show['iban'])}"
            + (f", {show['amount'].replace('.', ',')} €" if show.get("amount") else "") if fr else
            f"SEPA transfer QR code to {show['beneficiary']}, IBAN {mask_iban(show['iban'])}"
            + (f", €{show['amount']}" if show.get("amount") else ""))  # fmt: skip


def asks(kind: str, show: dict, lang: str = "fr") -> list[dict]:
    fr = lang != "en"
    out: list[tuple[str, str]] = []
    if kind == "url":
        out.append(("La même chose en carte de contact", "Fais un QR code de carte de contact avec mon nom, mon "
                    "téléphone et mon e-mail") if fr else ("A contact card too", "Make a contact card QR code with my "
                                                           "name, phone and email"))  # fmt: skip
        out.append(("Un QR code Wi-Fi", "Fais un QR code pour le Wi-Fi des invités") if fr else
                   ("A Wi-Fi QR code", "Make a QR code for the guest Wi-Fi"))  # fmt: skip
    elif kind == "wifi":
        out.append(("Une affichette « Wi-Fi invités »", "Rédige une affichette courte « Wi-Fi invités » pour accompagner "
                    "ce QR code") if fr else ("A « Guest Wi-Fi » notice", "Write a short « Guest Wi-Fi » notice to go "
                                              "with this QR code"))  # fmt: skip
        out.append(("Un QR code vers notre site", "Fais un QR code vers notre site web") if fr else
                   ("A QR code to our website", "Make a QR code to our website"))  # fmt: skip
    elif kind == "vcard":
        out.append(("Ajouter un site web", "Ajoute l'adresse de mon site web à la carte de contact") if fr else
                   ("Add a website", "Add my website to the contact card"))  # fmt: skip
        out.append(("Une signature d'e-mail", "Rédige une signature d'e-mail avec ces coordonnées") if fr else
                   ("An email signature", "Write an email signature with these details"))  # fmt: skip
    elif kind == "epc":
        if not show.get("amount"):
            out.append(("Ajouter un montant", "Ajoute un montant au QR code de paiement") if fr else
                       ("Add an amount", "Add an amount to the payment QR code"))  # fmt: skip
        if show.get("amount"):
            out.append(("Le même sans montant", "Refais ce QR code de paiement sans montant, à saisir par le payeur")
                       if fr else ("Same without an amount", "Redo this payment QR code without an amount, entered by "
                                   "the payer"))  # fmt: skip
        out.append(("Rédiger la relance de facture", "Rédige un mail de relance de facture qui mentionne ce QR code de "
                    "paiement") if fr else ("Write the invoice reminder", "Write an invoice reminder email that "
                                            "mentions this payment QR code"))  # fmt: skip
    else:
        out.append(("En lien web plutôt", "Fais plutôt un QR code vers une adresse web") if fr else
                   ("As a web link instead", "Make a QR code to a web address instead"))  # fmt: skip
    return [{"label": a, "prompt": b} for a, b in out[:3]]
