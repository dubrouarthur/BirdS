"""Identifier family of the trigger bench (scripts/trigger_bench.py) and of the router dataset (router_data.py).

- ``IDENT_YES``: (ask, arguments the check_identifier call must carry): an IBAN to verify (French and foreign,
  grouped or not, valid or with a typo), a VAT number, a SIREN or SIRET the user asks to verify, FR and EN;
- ``IDENT_NO``: the look-alikes: how-tos and definitions (no identifier written), a piece of writing or code that
  quotes one, an example to invent, a company card asked by its SIREN (find_company keeps it), amounts, phone
  numbers, dates and order numbers that look like digits to check;
- ``IDENT_ROUTER_YES``: clear asks the parser does not read (router-only).

Every identifier here is a documentation example (IBAN registry samples) or a company's public number.
Arguments are compared without spaces or case (``identifiers.compact``).
"""

from __future__ import annotations

IDENT_YES = [
    # IBAN
    ("vérifie cet IBAN : FR76 3000 6000 0112 3456 7890 189", {"value": "FR7630006000011234567890189", "kind": "iban"}),
    ("cet IBAN est-il valide ? FR7630006000011234567890189", {"value": "FR7630006000011234567890189", "kind": "iban"}),
    ("IBAN FR14 2004 1010 0505 0001 3M02 606, c'est bon ?", {"value": "FR1420041010050500013M02606", "kind": "iban"}),
    ("FR76 3000 6000 0112 3456 7890 189", {"value": "FR7630006000011234567890189", "kind": "iban"}),
    ("peux-tu contrôler le RIB de mon fournisseur : DE89 3704 0044 0532 0130 00",
     {"value": "DE89370400440532013000", "kind": "iban"}),
    ("j'ai un doute sur cet iban GB82 WEST 1234 5698 7654 32", {"value": "GB82WEST12345698765432", "kind": "iban"}),
    ("est-ce que l'IBAN ES91 2100 0418 4502 0005 1332 est correct", {"value": "ES9121000418450200051332",
                                                                    "kind": "iban"}),
    ("l'iban fr7630006000011234567890188 est faux ?", {"value": "FR7630006000011234567890188", "kind": "iban"}),
    ("de quelle banque est l'IBAN FR14 2004 1010 0505 0001 3M02 606 ?", {"value": "FR1420041010050500013M02606",
                                                                        "kind": "iban"}),
    ("IT60 X054 2811 1010 0000 0123 456 valide ?", {"value": "IT60X0542811101000000123456", "kind": "iban"}),
    ("check this IBAN: NL91 ABNA 0417 1643 00", {"value": "NL91ABNA0417164300", "kind": "iban"}),
    ("is BE68 5390 0754 7034 a valid IBAN?", {"value": "BE68539007547034", "kind": "iban"}),
    ("verify the IBAN GB82WEST12345698765432 please", {"value": "GB82WEST12345698765432", "kind": "iban"}),
    # VAT numbers
    ("vérifie le numéro de TVA FR89383474814", {"value": "FR89383474814", "kind": "vat"}),
    ("le numéro de TVA intracommunautaire FR 89 383 474 814 est-il valide ?", {"value": "FR89383474814",
                                                                              "kind": "vat"}),
    ("TVA DE129273398 valide ?", {"value": "DE129273398", "kind": "vat"}),
    ("n° TVA de mon fournisseur italien : IT00743110157, tu peux le vérifier dans VIES ?",
     {"value": "IT00743110157", "kind": "vat"}),
    ("FR40303265045", {"value": "FR40303265045", "kind": "vat"}),
    ("contrôle ce numéro de tva NL859048078B01", {"value": "NL859048078B01", "kind": "vat"}),
    ("is the VAT number FR89383474814 valid?", {"value": "FR89383474814", "kind": "vat"}),
    ("check VAT number ESB58378431 in VIES", {"value": "ESB58378431", "kind": "vat"}),
    # SIREN / SIRET to verify
    ("le SIRET 383 474 814 00027 est-il valide ?", {"value": "38347481400027", "kind": "siret"}),
    ("vérifie ce SIREN : 383474815", {"value": "383474815", "kind": "siren"}),  # a wrong key: said, not searched
    ("ce numéro de siret est-il correct : 38347481400028", {"value": "38347481400028", "kind": "siret"}),
    ("contrôle la clé du SIREN 552 100 554", {"value": "552100554", "kind": "siren"}),
    ("le siret 732 829 320 00074 est-il bien formé ?", {"value": "73282932000074", "kind": "siret"}),
    ("is the SIREN 383474814 valid?", {"value": "383474814", "kind": "siren"}),
    ("j'ai un SIRET sur un devis reçu, 38347481400027, il existe ?", {"value": "38347481400027", "kind": "siret"}),
]  # fmt: skip

IDENT_NO = [
    # how-tos, definitions, formats: nothing written to verify
    "comment vérifier un IBAN ?",
    "c'est quoi un numéro de TVA intracommunautaire ?",
    "comment est calculée la clé d'un SIRET ?",
    "quelle est la différence entre SIREN et SIRET ?",
    "combien de caractères dans un IBAN français ?",
    "how do I validate an IBAN?",
    "what is a VAT number?",
    # writing, code, an example to make: the identifier is content
    "rédige un mail à la compta avec notre IBAN FR76 3000 6000 0112 3456 7890 189",
    "écris une fonction Python qui valide un IBAN",
    "génère un IBAN de test valide",
    "donne-moi une regex pour vérifier un numéro de SIRET",
    "mets cet IBAN sur la facture : FR76 3000 6000 0112 3456 7890 189",
    "traduis en anglais : notre numéro de TVA est FR89383474814",
    "write an email with our VAT number FR89383474814",
    "anonymise ce texte : IBAN FR76 3000 6000 0112 3456 7890 189",
    # a company card asked by its number: find_company's
    "fiche de la société 383 474 814",
    "SIREN 383474814",
    "vérifie le siren 383 474 814",  # a right key and « vérifie »: the company card, as before
    "qui est derrière le siret 38347481400027 ?",
    "quelle entreprise a le SIREN 552 100 554 ?",
    # digits that are not identifiers to verify
    "le chiffre d'affaires est de 123 456 789 euros, vérifie le calcul de la marge à 12 %",
    "vérifie ce numéro de téléphone : 06 12 34 56 78",
    "commande n° 20261130 4589 : où en est-elle ?",
    "vérifie l'orthographe de ce texte",
    "vérifie mon calcul : 1 250 x 12 = 15 000",
    "valide ce plan en trois parties",
    "check my spelling please",
    "mon RIB a changé, que dois-je faire ?",
    "numéro de suivi 6A12345678901, c'est valide combien de temps ?",
    "référence FR2026 du dossier client",
    "le vol AF1234 est-il à l'heure ?",
]

# clear asks the parser leaves to the model (router-only)
IDENT_ROUTER_YES = [
    ("on m'a donné ces coordonnées bancaires, je peux payer ? FR76 3000 6000 0112 3456 7890 189 au nom de la société "
     "Dupont, à régler avant vendredi si possible, dis-moi si tu vois une erreur dans le numéro",
     {"value": "FR7630006000011234567890189"}),
    ("38347481400027 : ce numéro d'établissement est bien formé ?", {"value": "38347481400027"}),
    ("mon client me donne FR89383474814 comme identifiant fiscal européen pour la facture sans taxe, je peux m'y fier ?",
     {"value": "FR89383474814"}),
]  # fmt: skip

# asks of this family that sit in another family's "no" list: none today
OTHER_FAMILIES_YES: set[str] = set()


def args_match(got: dict, want: dict) -> bool:
    from birds.harness.identifiers import compact

    if compact(got.get("value")) != compact(want.get("value")):
        return False
    return "kind" not in want or not got.get("kind") or got["kind"] == want["kind"]


def _lang(q: str) -> str:
    from birds.harness.agent import detect_lang

    return "en" if detect_lang(q) == "en" else "fr"


def _found(q: str):
    """What the harness starts for these words (the agent's parsers, then the open-data merge, as Agent.run)."""
    from birds.harness import intents, opendata_intents

    lang = _lang(q)
    return opendata_intents.merge(intents.detect(q, False, lang), q, False, lang)


def started(item) -> bool:
    """The parser starts the expected check_identifier call, and no company card beside it."""
    q, want = item
    pre = [i for i in _found(q) if i.args]
    return bool(pre and pre[0].tool == "check_identifier" and args_match(pre[0].args, want)
                and not any(i.tool == "find_company" for i in pre))  # fmt: skip


def touched(q: str) -> bool:
    """Any check_identifier call started (a "no" must start none)."""
    return any(i.tool == "check_identifier" and i.args for i in _found(q))
