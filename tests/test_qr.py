"""QR codes made by Bird (make_qr): the payloads (Wi-Fi escaping, vCard, EPC lines), the modules as one path, the
values read in the user's words and never invented, the privacy of passwords and IBANs, the intents and vetoes."""

from __future__ import annotations

import json
import re
from types import SimpleNamespace

import pytest

from birds.harness import guard
from birds.harness import qr_intents as QI
from birds.harness import qrmake as Q
from birds.harness.guard import ToolError
from birds.harness.tools import qr as T

IBAN = "FR7630006000011234567890189"  # a valid test IBAN (mod 97), never a real account


# ---------------------------------------------------------------- payloads


def test_url_payload_gets_a_scheme():
    data, show = Q.payload("url", {"data": "bird.fr/menu"})
    assert data == "https://bird.fr/menu" and show["url"] == data
    with pytest.raises(Q.QrError):
        Q.payload("url", {"data": "javascript:alert(1) <x>"})


def test_wifi_payload_escapes_special_characters():
    data, show = Q.payload("wifi", {"ssid": "Café;Port", "password": 'a"b:c\\d'})
    assert data.startswith("WIFI:") and "T:WPA" in data
    assert r"S:Café\;Port" in data and r'P:a\"b\:c\\d' in data
    assert show["password"] == 'a"b:c\\d'


def test_wifi_open_and_missing_password():
    data, show = Q.payload("wifi", {"ssid": "Invites", "security": "nopass"})
    assert "T:nopass" in data and "P:" not in data
    with pytest.raises(Q.QrError, match="password"):
        Q.payload("wifi", {"ssid": "Invites"})


def test_vcard_payload():
    data, show = Q.payload("vcard", {"name": "Marie Curie", "phone": "+33 6 12 34 56 78", "email": "marie@example.org"})
    assert data.startswith("BEGIN:VCARD") and "N:Curie;Marie" in data and "EMAIL:marie@example.org" in data
    with pytest.raises(Q.QrError):
        Q.payload("vcard", {"name": "Marie Curie", "email": "not an email"})


def test_epc_payload_follows_epc069_12():
    data, show = Q.payload("epc", {"iban": IBAN, "beneficiary": "Atelier Lune", "amount": "120,50",
                                   "reference": "Facture 42"})  # fmt: skip
    lines = data.split("\n")
    assert lines[:4] == ["BCD", "002", "1", "SCT"]
    assert lines[5] == "Atelier Lune" and lines[6] == IBAN and lines[7] == "EUR120.50" and lines[10] == "Facture 42"
    assert len(data.encode()) <= 331


def test_epc_without_amount_and_bad_iban():
    data, show = Q.payload("epc", {"iban": IBAN, "beneficiary": "Les Amis du Port"})
    assert len(data.split("\n")) == 7 and show["amount"] == ""  # trailing empty lines left out (EPC069-12)
    bad = IBAN[:-1] + ("0" if IBAN[-1] != "0" else "1")
    with pytest.raises(Q.QrError, match="mod 97"):
        Q.payload("epc", {"iban": bad, "beneficiary": "X"})
    with pytest.raises(Q.QrError):
        Q.payload("epc", {"iban": IBAN, "beneficiary": "X", "amount": "0"})


def test_modules_are_one_checked_path():
    import segno

    w = Q.make("url", {"data": "https://bird.fr"})
    assert re.fullmatch(r"(?:M\d+ \d+h\d+v1h-\d+z)+", w["path"])
    qr = segno.make("https://bird.fr", error="q", micro=False, boost_error=False)
    dark = sum(sum(1 for v in row if v) for row in qr.matrix)
    assert sum(int(n) for n in re.findall(r"h(\d+)v", w["path"])) == dark
    assert w["size"] == len(qr.matrix) + 2 * Q.QUIET and w["error"] == "Q"
    assert 2 <= len(w["asks"]) <= 3 and "segno" in w["source"]["label"]


def test_text_too_long_is_refused():
    with pytest.raises(Q.QrError):
        Q.make("text", {"data": "x" * (Q.MAX_TEXT + 1)})


def test_largest_card_fits_the_widget_cap():
    from birds.web.widgets import MAX_QR_BYTES

    w = Q.make("text", {"data": "Bonjour " * 75})
    assert len(json.dumps(w, ensure_ascii=False, separators=(",", ":"))) <= MAX_QR_BYTES


# ---------------------------------------------------------------- the user's words


@pytest.mark.parametrize("text,kind,want", [
    ("fais un QR code wifi pour le réseau « Maison-5G », mot de passe Soleil2027!", "wifi",
     {"ssid": "Maison-5G", "password": "Soleil2027!"}),
    ("make a Wi-Fi QR code: network HomeNet, password blue-fox-77", "wifi", {"ssid": "HomeNet", "password": "blue-fox-77"}),
    ("QR code wifi pour mes invités, SSID CafeDuPort, sans mot de passe", "wifi", {"ssid": "CafeDuPort",
                                                                                 "security": "nopass"}),
    ("make a contact card QR code: Marie Curie, +33 6 12 34 56 78, marie@example.org", "vcard",
     {"name": "Marie Curie", "email": "marie@example.org"}),
    (f"QR code de paiement de 120,50 € à Atelier Lune, IBAN {IBAN}, référence Facture 42", "epc",
     {"beneficiary": "Atelier Lune", "iban": IBAN, "amount": "120,50", "reference": "Facture 42"}),
    ("crée un QR code vers https://bird.fr/menu.", "url", {"data": "https://bird.fr/menu"}),
])  # fmt: skip
def test_fields_from_the_words(text, kind, want):
    f = Q.fields(text, kind)
    for k, v in want.items():
        assert f.get(k) == v, (k, f)


def test_refais_is_no_reference():
    assert "reference" not in Q.fields("Refais ce QR code de paiement sans montant", "epc")


def _ctx(request, said=""):
    return SimpleNamespace(request=request, said=said or request, lang="fr", step_info=None)


def test_tool_never_encodes_a_value_the_user_did_not_write():
    ctx = _ctx("fais un QR code wifi pour le réseau Maison, mot de passe Soleil2027")
    T.make_qr({"kind": "wifi", "password": "Inventé123"}, ctx)
    assert ctx.step_info["widget"]["show"]["password"] == "Soleil2027"
    ctx = _ctx("fais un QR code wifi pour le réseau Maison")
    with pytest.raises(ToolError, match="never invent"):
        T.make_qr({"kind": "wifi", "password": "Inventé123"}, ctx)
    assert ctx.step_info is None


def test_change_of_the_code_just_made_reads_the_earlier_message():
    first = f"QR code de paiement de 120,50 € à Atelier Lune, IBAN {IBAN}, référence Facture 42"
    again = "Refais ce QR code de paiement sans montant, à saisir par le payeur"
    ctx = _ctx(again, said=first + "\n" + again)
    T.make_qr({"kind": "epc"}, ctx)
    show = ctx.step_info["widget"]["show"]
    assert show["iban"] == IBAN and show["amount"] == "" and show["reference"] == "Facture 42"


# ---------------------------------------------------------------- privacy


def test_result_never_repeats_the_password_or_the_iban():
    ctx = _ctx("fais un QR code wifi pour le réseau Maison, mot de passe Soleil2027")
    text = T.make_qr({"kind": "wifi"}, ctx)
    assert "Soleil2027" not in text and "Maison" in text
    ctx = _ctx(f"QR code de paiement de 45 € à Jean Dupont, IBAN {IBAN}")
    text = T.make_qr({"kind": "epc"}, ctx)
    assert IBAN not in text and "1234" not in text and "FR76" in text
    w = ctx.step_info["widget"]
    assert IBAN not in w["title"] and IBAN not in w["alt"]


def test_arguments_are_masked_in_logs():
    masked = guard.private_args("make_qr", {"kind": "wifi", "ssid": "Maison", "password": "Soleil2027"})
    assert "Soleil2027" not in json.dumps(masked) and masked["kind"] == "wifi"
    masked = guard.private_args("make_qr", {"kind": "epc", "iban": IBAN})
    assert IBAN not in json.dumps(masked)


def test_never_cached():
    from birds.harness import answer_cache

    assert "make_qr" not in answer_cache.PUBLIC_TOOLS and "make_diagram" not in answer_cache.PUBLIC_TOOLS


# ---------------------------------------------------------------- intents


@pytest.mark.parametrize("text,kind", [
    ("crée un QR code vers https://bird.fr/menu", "url"),
    ("fais un QR code wifi pour le réseau « Maison-5G », mot de passe Soleil2027!", "wifi"),
    ("fais un QR code de carte de visite : Marie Dupont, 06 12 34 56 78", "vcard"),
    (f"QR code de paiement de 120 € à Atelier Lune, IBAN {IBAN}", "epc"),
    ("génère un QR code contenant « Merci pour votre visite ! »", "text"),
])  # fmt: skip
def test_qr_intent(text, kind):
    i = QI.qr(text, "fr")
    assert i is not None and i.tool == "make_qr" and i.args["kind"] == kind


@pytest.mark.parametrize("text", [
    "comment scanner un QR code avec mon téléphone ?", "lis ce QR code", "les QR codes sont-ils dangereux ?",
    "fais une affiche pour le salon avec un QR code vers notre site", "écris un script Python qui génère des QR codes",
    f"vérifie cet IBAN : {IBAN}", "mon wifi ne marche plus",
])  # fmt: skip
def test_qr_near_misses(text):
    assert QI.qr(text, "fr") is None


def test_ground_refuses_an_invented_iban():
    other = "DE89370400440532013000"
    assert QI.ground({"kind": "epc", "iban": other}, f"paiement IBAN {IBAN}", "") != ""
    assert QI.ground({"kind": "epc", "iban": IBAN}, f"paiement IBAN {IBAN}", "") == ""
