"""Synthetic CSV pairs, re-opened with a different XLSX library."""

import subprocess
import sys
from decimal import Decimal, localcontext
from io import BytesIO
from pathlib import Path

import pytest
from openpyxl import load_workbook

from scripts import prototype_rapprochement as proto

INVOICES = "facture;montant;devise\n"
PAYMENTS = "reglement;facture;montant;devise\n"


def _book(invoices="", payments=""):
    raw = proto.reconcile((INVOICES + invoices).encode(), (PAYMENTS + payments).encode())
    return load_workbook(BytesIO(raw))


def _data(sheet):
    return list(sheet.iter_rows(min_row=4, values_only=True))


def test_split_payments_and_unmatched_amounts_do_not_cancel_each_other():
    book = _book(
        "0001;0,30;EUR\n1;8;EUR\n\nT1;16,50;EUR\nt1;10;EUR\nC;20;CHF",
        "A;0001;0,10;EUR\nB;0001;0,20;EUR\nC;1;4;EUR\nD;T1;20.50;EUR\n"
        "E;1;4;CHF\nF;introuvable;12;EUR\nG;C;20;CHF\nH;C;40;CAD",
    )
    assert book.sheetnames == ["Synthèse", "Factures", "Règlements"]
    assert _data(book["Synthèse"]) == [
        ("CAD", 0, 40, 0, 0, 0, 0, 40),
        ("CHF", 20, 24, 20, 0, 0, 0, 4),
        ("EUR", 34.8, 36.8, 24.8, 14, 4, 12, 0),
    ]
    assert _data(book["Factures"]) == [
        (2, "0001", "EUR", 0.3, 2, 0.3, 0, 0, "Soldée"),
        (3, "1", "EUR", 8, 1, 4, 4, 0, "Partielle"),
        (5, "T1", "EUR", 16.5, 1, 20.5, 0, 4, "Trop-perçu"),
        (6, "t1", "EUR", 10, 0, 0, 10, 0, "Non réglée"),
        (7, "C", "CHF", 20, 1, 20, 0, 0, "Soldée"),
    ]
    assert _data(book["Règlements"])[4:] == [
        (6, "E", "1", "CHF", 4, "Devise incompatible", 3),
        (7, "F", "introuvable", "EUR", 12, "Sans facture", None),
        (8, "G", "C", "CHF", 20, "Affecté", 7),
        (9, "H", "C", "CAD", 40, "Devise incompatible", 7),
    ]
    for sheet in book:
        assert sheet.freeze_panes == "B4" and sheet.auto_filter.ref
    assert book["Factures"]["F4"].number_format == "#,##0.00"


def test_utf8_bom_accented_header_and_identifiers_are_literal():
    raw = proto.reconcile(
        '\ufeffFacture;Montant;Devise\r\n"=1+1";2,75;EUR\r\n"01;X";1;EUR'.encode(),
        'Règlement;Facture;Montant;Devise\nhttps://example.org/id;=1+1;2,75;EUR\n-01;"01;X";1;EUR'.encode(),
    )
    book = load_workbook(BytesIO(raw))
    assert book["Factures"]["B4"].value == "=1+1"
    assert book["Factures"]["B5"].value == "01;X"
    assert book["Règlements"]["B5"].value == "-01"
    assert book["Règlements"]["B4"].value == "https://example.org/id"
    assert all(c.data_type != "f" and c.hyperlink is None for s in book for row in s for c in row)


def test_one_header_only_file_still_reports_unmatched_rows():
    assert _data(_book("A;4;EUR")["Synthèse"]) == [("EUR", 4, 0, 0, 4, 0, 0, 0)]
    assert _data(_book("", "T;A;4;EUR")["Synthèse"]) == [("EUR", 0, 4, 0, 0, 0, 4, 0)]
    with pytest.raises(ValueError, match="vides"):
        _book()


@pytest.mark.parametrize(("invoices", "payments", "message"), [
    ("01;1;EUR\n01;1;EUR", "", "Factures, ligne 3 .*ligne 2"),
    ("01;1;EUR\n01;5;USD", "", "Factures, ligne 3 .*ligne 2"),
    ("01;2;EUR", "A;01;1;EUR\nA;01;1;EUR", "Règlements, ligne 3 .*ligne 2"),
    ("", "A;01;1;EUR\nA;02;2;USD", "Règlements, ligne 3 .*ligne 2"),
    (" ;5;EUR", "", "identifiant"),
    (" A;5;EUR", "", "identifiant"),
    ("_x005F_;5;EUR", "", "séquence réservée"),
    ("A;5;EUR", "Tx005F_1;A;5;EUR", "séquence réservée"),
    ("A\tB;5;EUR", "", "identifiant"),
    ("A\u200b;5;EUR", "", "identifiant"),
    ("A;5;", "", "devise"),
    ("A;5;JPY", "", "devise"),
    ("A;5;EUR;20", "", "colonnes"),
    ("", "A;5;EUR", "colonnes"),
    ("A;99;EUR", ";A;99;EUR", "identifiant"),
    ("A;99;EUR", "T;;99;EUR", "identifiant"),
    ('"A;5;EUR', "", "Factures, ligne 2"),
])
def test_bad_identifiers_duplicates_and_malformed_csv_fail_closed(invoices, payments, message):
    with pytest.raises(ValueError, match=message):
        _book(invoices, payments)


@pytest.mark.parametrize("amount", ["1,001", "0", "0.00", "-0,01", "1,2.5", "1e3", "NaN", "3 000", "", "１"])
def test_rejects_ambiguous_or_non_positive_amounts(amount):
    with pytest.raises(ValueError, match="montant"):
        _book(f"A;{amount};EUR")


def test_incompatible_sources_never_produce_a_partial_report():
    with pytest.raises(ValueError, match="en-tête"):
        proto.reconcile(b"montant;facture;devise\n5;A;EUR", PAYMENTS.encode())
    with pytest.raises(ValueError, match="UTF-8"):
        proto.reconcile(INVOICES.encode(), b"\xff")
    with pytest.raises(ValueError, match="supérieur"):
        proto.reconcile(b"x" * (proto.MAX_BYTES + 1), PAYMENTS.encode())
    with pytest.raises(ValueError, match="centimes"):
        _book("A;9999999999999,99;EUR\nB;0,01;EUR")
    with pytest.raises(ValueError, match="centimes"):
        _book("", "T;A;9999999999999,99;EUR\nS;A;0,01;EUR")


def test_record_limit_is_checked_before_export(monkeypatch):
    monkeypatch.setattr(proto, "MAX_ROWS", 2)
    with pytest.raises(ValueError, match="Règlements, ligne 4 .*limite"):
        _book("001;4;EUR", "A;001;1;EUR\nB;001;1;EUR\nC;001;2;EUR")


def test_roundtrip_is_independent_of_callers_decimal_context():
    with localcontext() as ctx:
        ctx.prec = 4
        book = _book("001;100,01;EUR", "A;001;100;EUR")
    assert _data(book["Synthèse"]) == [("EUR", 100.01, 100, 100, 0.01, 0, 0, 0)]


def test_many_payments_keep_the_last_cent_and_the_source_lines():
    rows = "\n".join(f"R{i};001;0,01;EUR" for i in range(1, 1001))
    book = _book("001;10,01;EUR", rows)
    assert proto._amount("9999999999999,99") == 999_999_999_999_999
    assert proto._money(1) == Decimal("0.01")
    assert _data(book["Factures"]) == [(2, "001", "EUR", 10.01, 1000, 10, 0.01, 0, "Partielle")]
    assert _data(book["Règlements"])[-1] == (1001, "R1000", "001", "EUR", 0.01, "Affecté", 2)


def test_cli_never_overwrites_input_or_an_existing_output(tmp_path):
    a, b, target = tmp_path / "factures.csv", tmp_path / "reglements.csv", tmp_path / "pointage.xlsx"
    a.write_text(INVOICES + "001;3;EUR", encoding="utf-8")
    b.write_text(PAYMENTS + "T;001;3;EUR", encoding="utf-8")
    args = [sys.executable, "-IB", str(Path(proto.__file__).resolve()), str(a), str(b)]
    subprocess.run([*args, str(target)], check=True, capture_output=True)
    raw = target.read_bytes()
    assert _data(load_workbook(BytesIO(raw))["Factures"])[0][-1] == "Soldée"
    for path in [a, target]:
        result = subprocess.run([*args, str(path)], check=False, capture_output=True)
        assert result.returncode == 2
    assert target.read_bytes() == raw
    assert a.read_text(encoding="utf-8") == INVOICES + "001;3;EUR"


CREDITS = "avoir;facture;montant;devise\n"
REVERSALS = "avoir;facture;montant;devise;annule\n"


def _credited(invoices="", payments="", notes="", header=REVERSALS):
    raw = proto.reconcile((INVOICES + invoices).encode(), (PAYMENTS + payments).encode(), (header + notes).encode())
    return load_workbook(BytesIO(raw))


def test_credit_notes_are_neither_cash_nor_a_way_to_clear_another_invoice():
    book = _credited(
        "01;100;EUR\n1;20;EUR\nC;25;EUR\nD;8;EUR\nE;10;EUR",
        "A;01;100;EUR\nB;1;12;EUR\nC;E;10;EUR",
        "A;01;10;EUR\nB;1;8;EUR\nC;C;25;EUR\nD;D;3,92;EUR",
        CREDITS,
    )
    assert book.sheetnames == ["Synthèse", "Factures", "Règlements", "Bilan des avoirs", "Avoirs"]
    assert _data(book["Synthèse"]) == [("EUR", 163, 46.92, 116.08, 122, 122, 4.08, 10, 0, 0)]
    assert _data(book["Factures"]) == [
        (2, "01", "EUR", 100, 10, 90, 1, 100, 0, 10, "Trop-perçu"),
        (3, "1", "EUR", 20, 8, 12, 1, 12, 0, 0, "Soldée"),
        (4, "C", "EUR", 25, 25, 0, 0, 0, 0, 0, "Soldée par avoir"),
        (5, "D", "EUR", 8, 3.92, 4.08, 0, 0, 4.08, 0, "Partielle"),
        (6, "E", "EUR", 10, 0, 10, 1, 10, 0, 0, "Soldée"),
    ]
    assert _data(book["Bilan des avoirs"]) == [("EUR", 46.92, 0, 46.92, 46.92, 0, 0)]
    assert _data(book["Règlements"]) == _data(_book("01;100;EUR\n1;20;EUR\nC;25;EUR\nD;8;EUR\nE;10;EUR",
                                                      "A;01;100;EUR\nB;1;12;EUR\nC;E;10;EUR")["Règlements"])
    assert all(s.auto_filter.ref and s.freeze_panes == "B4" for s in book)
    assert book["Avoirs"]["G4"].number_format == "#,##0.00"


@pytest.mark.parametrize("reverse", [False, True])
def test_partial_or_full_credit_reversal_can_precede_the_original(reverse):
    notes = ["001;A;1,50;CHF;", "1;A;0.25;CHF;001", "002;A;0,26;CHF;001",
             "003;A;0,85;CHF;", "004;A;0,85;CHF;003"]
    if reverse:
        notes.reverse()
    book = _credited("A;1;CHF", "", "\n".join(notes))
    assert _data(book["Bilan des avoirs"]) == [("CHF", 2.35, 1.36, 0.99, 0.99, 0, 0)]
    assert _data(book["Synthèse"]) == [("CHF", 1, 0.99, 0.01, 0, 0, 0.01, 0, 0, 0)]
    entries = {r[1]: r for r in _data(book["Avoirs"])}
    assert entries["001"][4:] == (1.5, None, 0.99, "Déduit", 2)
    assert entries["1"][4:] == (0.25, "001", None, "Contrepassation", 2)
    assert entries["003"][4:] == (0.85, None, 0, "Annulé", 2)
    assert entries["004"][0] == (2 if reverse else 6)


def test_credits_without_a_matching_invoice_are_traceable_by_currency_after_cancellation():
    book = _credited("a;100;EUR", "X;a;20;CAD", "A;a;50;CAD;\nB;A;80;USD;\nC;A;5;USD;B\nD;A;7;EUR;")
    assert _data(book["Synthèse"]) == [
        ("CAD", 0, 0, 0, 20, 0, 0, 0, 0, 20),
        ("EUR", 100, 0, 100, 0, 0, 100, 0, 0, 0),
        ("USD", 0, 0, 0, 0, 0, 0, 0, 0, 0),
    ]
    assert _data(book["Bilan des avoirs"]) == [
        ("CAD", 50, 0, 50, 0, 0, 50),
        ("EUR", 7, 0, 7, 0, 7, 0),
        ("USD", 80, 5, 75, 0, 75, 0),
    ]
    assert _data(book["Avoirs"])[:2] == [
        (2, "A", "a", "CAD", 50, None, 50, "Devise incompatible", 2),
        (3, "B", "A", "USD", 80, None, 75, "Sans facture", None),
    ]
    assert _data(_credited(notes="A;Z;1;USD;")["Bilan des avoirs"]) == [("USD", 1, 0, 1, 0, 1, 0)]


@pytest.mark.parametrize(("notes", "reason"), [
    ("A;F;3;EUR;\nA;F;3;EUR;", "déjà présent"),
    ("A;F;3;EUR;\nA;F;3;EUR;A", "déjà présent"),
    ("A;F;3;EUR;\nA;G;2;USD;", "déjà présent"),
    ("A;F;2;EUR;A", "avoir initial"),
    ("A;F;2;EUR;PAY", "avoir initial"),
    ("A;F;2;EUR;B\nB;F;2;EUR;A", "avoir initial"),
    ("A;F;3;EUR;\nB;F;1;EUR;A\nC;F;1;EUR;B", "avoir initial"),
    ("A;F;3;EUR;\nB;G;1;EUR;A", "facture ou devise"),
    ("A;F;3;EUR;\nB;F;1;GBP;A", "facture ou devise"),
    ("A;F;3;EUR;\nB;F;2;EUR;A\nC;F;1,01;EUR;A", "annulations supérieures"),
    ("A;F;3;EUR;\nB;F;3,01;EUR;A", "annulations supérieures"),
    ("A;F;3;EUR;\nB;F;7,01;EUR;", "avoirs nets supérieurs"),
    ("A;F;0;EUR;", "montant positif"),
    ("A;F;-1;EUR;", "montant positif"),
    ("A;F;1;EUR;\nB;F;-1;EUR;A", "montant positif"),
    ("A;F;3;JPY;", "devise"),
    ("A;F;1;EUR; ", "identifiant"),
])
def test_duplicate_credit_notes_or_invalid_reversals_cannot_create_a_workbook(notes, reason):
    with pytest.raises(ValueError, match=f"Avoirs, ligne [234] .*{reason}"):
        _credited("F;10;EUR", "PAY;F;4;EUR", notes)


def test_reversal_identifiers_are_literal_and_payments_cannot_be_negative():
    with pytest.raises(ValueError, match="Règlements, ligne 2 .*montant positif"):
        _credited("A;1;EUR", "P;A;-1;EUR", "C;A;1;EUR;")
    book = _credited("A;1;EUR", "", "=1+1;A;1;EUR;\nhttps://example.org/id;A;1;EUR;=1+1")
    assert _data(book["Factures"])[0][-1] == "Non réglée"
    assert book["Avoirs"]["F5"].value == "=1+1"
    assert all(c.data_type != "f" and c.hyperlink is None for s in book for row in s for c in row)


def test_credits_header_size_precision_and_record_limits(monkeypatch):
    raw = b"facture;montant;devise\nF;1;EUR"
    for bad in (b"", PAYMENTS.encode(), CREDITS.encode() + b"A;F;1;EUR;B"):
        with pytest.raises(ValueError, match="Avoirs, ligne"):
            proto.reconcile(raw, PAYMENTS.encode(), bad)
    with pytest.raises(ValueError, match="supérieur"):
        proto.reconcile(raw, PAYMENTS.encode(), b"x" * (proto.MAX_BYTES + 1))
    with pytest.raises(ValueError, match="centimes"):
        _credited(notes="N;Z;9999999999999,99;EUR;\nB;Z;0,01;EUR;")
    monkeypatch.setattr(proto, "MAX_ROWS", 1)
    with pytest.raises(ValueError, match="Avoirs, ligne 3 .*limite"):
        _credited(notes="N;Z;0,01;EUR;\nB;Z;0,01;EUR;")


def test_cli_supplies_a_separate_credit_file_without_touching_negative_or_unknown_transactions(tmp_path):
    a, b, c, out = [tmp_path / name for name in ["i.csv", "p.csv", "c.csv", "out.xlsx"]]
    a.write_text(INVOICES + "01;100;EUR", encoding="utf-8")
    b.write_text(PAYMENTS + "P;01;30;EUR", encoding="utf-8")
    args = [sys.executable, "-IB", str(Path(proto.__file__).resolve()), str(a), str(b), str(out), "--avoirs", str(c)]
    c.write_text(CREDITS + "C;01;-20;EUR", encoding="utf-8")
    bad = subprocess.run(args, capture_output=True, check=False)
    assert bad.returncode == 2 and not out.exists()
    c.write_text(CREDITS + "C;01;20;EUR", encoding="utf-8")
    subprocess.run(args, capture_output=True, check=True)
    assert _data(load_workbook(out)["Synthèse"]) == [("EUR", 100, 20, 80, 30, 30, 50, 0, 0, 0)]


def test_one_guard_digit_keeps_printed_cents_precise_for_both_totals_and_individual_notes():
    amount = "999999999999,99"
    book = _credited(f"F;{amount};EUR", "", f"A;F;{amount};EUR", CREDITS)
    for sheet, cell in [("Synthèse", "B4"), ("Bilan des avoirs", "E4"), ("Avoirs", "G4")]:
        assert Decimal(str(book[sheet][cell].value)) == Decimal("999999999999.99")
    with pytest.raises(ValueError, match="centimes"):
        _credited(notes="A;F;9999999999999,99;EUR", header=CREDITS)
    with pytest.raises(ValueError, match="centimes"):
        _credited(notes=f"A;F;{amount};EUR\nB;F;0,01;EUR", header=CREDITS)
    with pytest.raises(ValueError, match="centimes"):
        _book(f"F;{amount};EUR\nG;0,01;EUR")


def test_credit_import_with_only_headers_preserves_the_original_three_sheets_and_headers():
    standard = _book("F;100;CHF", "P;F;50;CHF")
    with_empty_register = _credited("F;100;CHF", "P;F;50;CHF")
    assert with_empty_register.sheetnames == standard.sheetnames
    for sheet in standard:
        assert list(with_empty_register[sheet.title].values) == list(sheet.values)
