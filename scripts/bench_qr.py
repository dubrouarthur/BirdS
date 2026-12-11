"""QR codes made by Bird (make_qr): the family of the trigger bench (scripts/trigger_bench.py) and of the router dataset
(router_data.py), and an offline bench of the field reading and the payloads (run this file).

- ``QR_YES``: (ask, kind): a link, a text, a Wi-Fi network, a contact card, a SEPA payment (EPC), FR and EN;
- ``QR_NO``: the look-alikes: reading or scanning a QR code, a how-to, the safety of QR codes, a QR code inside a
  deliverable (a poster, a deck), code or another tool that makes one, payments and Wi-Fi without a QR code;
- ``QR_FIELDS``: (ask, kind, the fields the harness must read in the words): the values the code holds come from the
  user's words, never from the model.

Offline bench: ``.venv/bin/python scripts/bench_qr.py`` scores the parser (yes / no / kind) and the field reading, and
makes each code (segno) to check its payload (Wi-Fi escaping, EPC lines, IBAN mod 97).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# a valid French test IBAN (mod 97), never a real account
IBAN = "FR76 3000 6000 0112 3456 7890 189"

QR_YES = [
    # links
    ("crée un QR code vers https://bird.fr/menu", "url"),
    ("fais-moi un QR code pour le lien www.mairie-exemple.fr/inscriptions", "url"),
    ("génère un code QR de l'adresse https://exemple.org/avis", "url"),
    ("j'ai besoin d'un QR code qui renvoie vers https://forms.exemple.fr/sondage", "url"),
    ("make a QR code for https://example.com/menu", "url"),
    ("create a QR code linking to example.org/feedback", "url"),
    # texts
    ("fais un QR code avec le texte « Bienvenue au salon, stand B12 »", "text"),
    ("génère un QR code contenant « Merci pour votre visite ! »", "text"),
    ("make a QR code with the text \"Table 12 - order at the counter\"", "text"),
    # Wi-Fi
    ("fais un QR code wifi pour le réseau « Maison-5G », mot de passe Soleil2027!", "wifi"),
    ("crée un QR code Wi-Fi : réseau Atelier_Invites, mot de passe lune-bleue-42", "wifi"),
    ("QR code wifi pour mes invités, SSID CafeDuPort, sans mot de passe", "wifi"),
    ("génère le QR code du wifi invités : réseau Hotel-Guest, clé WPA bienvenue2027", "wifi"),
    ("make a Wi-Fi QR code: network HomeNet, password blue-fox-77", "wifi"),
    ("create a wifi QR code for the guest network called Office-Guest with password welcome123", "wifi"),
    # contact cards
    ("fais un QR code de carte de visite : Marie Dupont, 06 12 34 56 78, marie.dupont@exemple.fr", "vcard"),
    ("crée un QR code vCard pour Jean Martin, société Atelier Lune, jean@atelier-lune.fr", "vcard"),
    ("génère un QR code avec mes coordonnées : Paul Durand, +33 6 98 76 54 32", "vcard"),
    ("make a contact card QR code: Marie Curie, +33 6 12 34 56 78, marie@example.org", "vcard"),
    ("create a vCard QR code for John Smith, john@example.com", "vcard"),
    # SEPA payments (EPC)
    (f"QR code de paiement de 120,50 € à Atelier Lune, IBAN {IBAN}, référence Facture 42", "epc"),
    (f"fais un QR code de virement SEPA pour payer 45 € à Jean Dupont, IBAN {IBAN}", "epc"),
    (f"génère un QR code pour régler la facture F-2027-03 : bénéficiaire Plomberie Martin, IBAN {IBAN}, 380 €", "epc"),
    (f"crée un QR code de paiement sans montant pour l'association Les Amis du Port, IBAN {IBAN}", "epc"),
    (f"make a SEPA payment QR code: pay €75 to Green Garden Ltd, IBAN {IBAN}, reference INV-1007", "epc"),
]

QR_NO = [
    # reading, scanning
    "comment scanner un QR code avec mon téléphone ?",
    "lis ce QR code",
    "que contient ce QR code ?",
    "scan this QR code for me",
    "where does this QR code lead?",
    # how-to, safety, definitions
    "c'est quoi un QR code ?",
    "comment fonctionne un QR code ?",
    "les QR codes sont-ils dangereux ?",
    "how do QR codes work?",
    "what is quishing?",
    "quelle appli pour lire les QR codes ?",
    # inside a deliverable, code, other tools
    "fais une affiche pour le salon avec un QR code vers notre site",
    "fais une présentation avec un QR code à la fin",
    "écris un script Python qui génère des QR codes",
    "comment générer un QR code dans Excel ?",
    "generate a QR code in JavaScript with a library",
    # payments and Wi-Fi without a QR code
    f"vérifie cet IBAN : {IBAN}",
    "fais un virement de 50 € à mon frère",
    "mon wifi ne marche plus",
    "quel est le mot de passe du wifi ?",
    "écris un mail pour demander le paiement de la facture 42",
    "envoie-moi le lien du site",
    "Pourquoi le ciel est bleu ?",
    "merci !",
]

QR_FIELDS = [
    ("fais un QR code wifi pour le réseau « Maison-5G », mot de passe Soleil2027!", "wifi",
     {"ssid": "Maison-5G", "password": "Soleil2027!"}),
    ("crée un QR code Wi-Fi : réseau Atelier_Invites, mot de passe lune-bleue-42", "wifi",
     {"ssid": "Atelier_Invites", "password": "lune-bleue-42"}),
    ("QR code wifi pour mes invités, SSID CafeDuPort, sans mot de passe", "wifi",
     {"ssid": "CafeDuPort", "security": "nopass"}),
    ("make a Wi-Fi QR code: network HomeNet, password blue-fox-77", "wifi", {"ssid": "HomeNet", "password": "blue-fox-77"}),
    ("fais un QR code de carte de visite : Marie Dupont, 06 12 34 56 78, marie.dupont@exemple.fr", "vcard",
     {"name": "Marie Dupont", "email": "marie.dupont@exemple.fr"}),
    ("make a contact card QR code: Marie Curie, +33 6 12 34 56 78, marie@example.org", "vcard",
     {"name": "Marie Curie", "email": "marie@example.org"}),
    (f"QR code de paiement de 120,50 € à Atelier Lune, IBAN {IBAN}, référence Facture 42", "epc",
     {"beneficiary": "Atelier Lune", "amount": "120,50", "reference": "Facture 42"}),
    (f"make a SEPA payment QR code: pay €75 to Green Garden Ltd, IBAN {IBAN}, reference INV-1007", "epc",
     {"beneficiary": "Green Garden Ltd", "reference": "INV-1007"}),
]


def _lang(q: str) -> str:
    from birds.harness.agent import detect_lang

    return "en" if detect_lang(q) == "en" else "fr"


def started(item) -> bool:
    """The QR parser starts make_qr for these words (first card), of the kind named."""
    from birds.harness import opendata_intents

    q, kind = item
    found = [i for i in opendata_intents.detect(q, False, _lang(q)) if i.args]
    return bool(found and found[0].tool == "make_qr" and found[0].args.get("kind") == kind)


def touched(q: str) -> bool:
    """Any make_qr call started (a "no" must start none), router-off path."""
    from birds.harness import opendata_intents

    return any(i.tool == "make_qr" and i.args for i in opendata_intents.detect(q, False, _lang(q)))


def read_ok(item) -> bool:
    """The harness reads each value in the words, and the code is made (segno)."""
    from birds.harness import qrmake as Q

    q, kind, want = item
    f = Q.fields(q, kind)
    if any(str(f.get(k, "")).replace(" ", "") != str(v).replace(" ", "") for k, v in want.items()):
        return False
    try:
        Q.make(kind, f, _lang(q))
    except Q.QrError:
        return False
    return True


def offline() -> dict:
    yes = sum(started(x) for x in QR_YES)
    no = sum(not touched(q) for q in QR_NO)
    rd = sum(read_ok(x) for x in QR_FIELDS)
    return {"yes": f"{yes}/{len(QR_YES)}", "no": f"{no}/{len(QR_NO)}", "fields": f"{rd}/{len(QR_FIELDS)}"}


if __name__ == "__main__":
    import json

    print(json.dumps(offline(), indent=1, ensure_ascii=False))
