"""make_qr: a QR code made by Bird (link, text, Wi-Fi, contact card, SEPA payment), shown as a card.

The router (or the model natively) decides THAT a QR code is wanted and of which kind; the values come from the user's
own words: the harness reads them (``qrmake.fields``) and keeps a value the model wrote only if the user typed it
(``qrmake.grounded``, ``identifier_intents.grounded`` for an IBAN). segno (BSD) computes the code here: no network.

Privacy: nothing is logged (``guard.PRIVATE_ARGS`` masks every value), nothing is cached, the IBAN is checked here
(mod 97) and never leaves the server except inside the person's own card; the model's result names the network,
never its password, and shows an IBAN masked.
"""

from __future__ import annotations

import re

from birds.harness import qr_intents as QI
from birds.harness import qrmake as Q
from birds.harness.guard import ToolError

from .opendata import http

# the field that makes a QR code another one: without it in this message, the words change the previous code
PRIMARY = {"url": "data", "text": "data", "wifi": "ssid", "vcard": "name", "epc": "iban"}
_NO_AMOUNT = re.compile(r"\b(?:sans\s+montant|montant\s+libre|without\s+(?:an?\s+|the\s+)?amount|no\s+amount|"
                        r"open\s+amount)\b", re.I)  # fmt: skip

FIELDS = ("data", "ssid", "password", "security", "hidden", "name", "org", "title", "phone", "email", "url", "iban",
          "bic", "beneficiary", "amount", "reference")  # fmt: skip


def make_qr(args: dict, ctx) -> str:
    lang = http.lang_of(ctx)
    lg = "en" if lang == "en" else "fr"
    request = " ".join(str(getattr(ctx, "request", "") or "").split())
    said = str(getattr(ctx, "said", "") or "") or request
    kind = str(args.get("kind") or "") or QI.kind_of(request)
    if kind not in Q.KINDS:
        raise ToolError("say which QR code to make in one sentence: a link, a text, a Wi-Fi network, a contact card or "
                        "a SEPA payment")  # fmt: skip
    found = Q.fields(request, kind)
    f = dict(found)
    earlier = said.replace(request, " ") if request and request in said else ""
    if PRIMARY[kind] not in found and earlier.strip():
        # « refais-le sans montant », « ajoute mon site web »: the change of the code just made, the rest from the
        # user's earlier messages (their own words, never the model's); a new network or IBAN starts from scratch
        for k, v in Q.fields(earlier, kind).items():
            f.setdefault(k, v)
    if kind == "epc" and _NO_AMOUNT.search(request):
        f.pop("amount", None)
    dropped = []
    for k in FIELDS:
        v = args.get(k)
        if v in (None, "") or k in f:
            continue
        one = {"kind": kind, k: v}
        if QI.ground(one, said, "") == "" or k in ("security", "hidden"):
            f[k] = v
        else:
            dropped.append(k)  # a value the user never wrote is never encoded
    try:
        w = Q.make(kind, f, lg)
    except Q.QrError as e:
        raise ToolError(
            f"the QR code could not be made: {e}. Ask in one sentence for what is missing or wrong (never invent a "
            "value: no network name, password, IBAN or amount the user did not write)"
        ) from None
    ctx.step_info = {"widget": w, "kind": kind, "version": w["version"], "dropped": dropped}
    return result(w, lg)


def result(w: dict, lang: str) -> str:
    fr = lang != "en"
    s = w["show"]
    what = w["alt"]
    extra = ""
    if w["kind"] == "epc":
        extra = (" Montant : " + (s["amount"].replace(".", ",") + " €" if s.get("amount") else "laissé libre (la personne "
                 "le saisit en scannant)") + "." if fr else
                 " Amount: " + ("€" + s["amount"] if s.get("amount") else "left open (entered when scanning)") + ".")  # fmt: skip
    if w["kind"] == "wifi" and s.get("security") != "nopass":
        extra = (" Le mot de passe est dans le code ; ne le répète pas." if fr else
                 " The password is in the code; do not repeat it.")  # fmt: skip
    if fr:
        return (f"QR code affiché à l'utilisateur sous ta réponse (ne cite pas cette note) : {what}.{extra} Version "
                f"{w['version']}, correction {w['error']}. Présente-le en une ou deux phrases (comment l'utiliser, le "
                "tester avant impression) ; ne dessine aucun QR code en texte, ne donne aucun lien vers un générateur.")
    return (f"QR code shown to the user under your answer (do not quote this note): {what}.{extra} Version "
            f"{w['version']}, error correction {w['error']}. Present it in one or two sentences (how to use it, test it "
            "before printing); never draw a QR code in text, never link to a generator.")
