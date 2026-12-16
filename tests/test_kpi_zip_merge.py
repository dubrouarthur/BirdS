"""A ZIP holding one file per order is one table (audit 16/12/2026, DOC-9)."""

import io
import zipfile

import pytest
from openpyxl import Workbook

from birds.web import kpi_data


def _zip(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return out.getvalue()


def _order(n):
    return f"Référence;Produit;Montant\nCMD-{n}-0;Chaise;{10 + n}\nCMD-{n}-1;Table;{100 + n}\n".encode()


def test_files_with_the_same_columns_are_merged_and_counted():
    raw = _zip({f"commandes/commande_{n:03d}.csv": _order(n) for n in range(1, 101)})
    data = kpi_data.analyze("commandes.zip", raw, value="Montant", lang="fr")
    assert data["rows"] == 200
    assert data["total"] == sum(10 + n + 100 + n for n in range(1, 101))
    assert "Bird a regroupé les 100 fichiers du ZIP, qui ont les mêmes colonnes." in data["warnings"]
    english = kpi_data.analyze("orders.zip", raw, value="Montant", lang="en")
    assert "Bird merged the 100 files of the ZIP, which share the same columns." in english["warnings"]


def test_workbooks_with_the_same_columns_are_merged():
    files = {}
    for n in (1, 2, 3):
        book = Workbook()
        sheet = book.active
        sheet.append(["Produit", "Montant"])
        sheet.append(["Chaise", 10 * n])
        sheet.append(["Table", 100 * n])
        out = io.BytesIO()
        book.save(out)
        files[f"mois_{n}.xlsx"] = out.getvalue()
    data = kpi_data.analyze("mois.zip", _zip(files), lang="fr")
    assert data["rows"] == 6 and data["total"] == 660


def test_different_columns_are_refused_by_file_name():
    raw = _zip({"a.csv": _order(1), "b.csv": b"Client;Ville;Total\nDurand;Nantes;12\nMartin;Rennes;7\n"})
    with pytest.raises(kpi_data._Error) as refused:
        kpi_data.analyze("mix.zip", raw, lang="fr")
    assert "« a.csv » et « b.csv »" in str(refused.value) and "mêmes colonnes" in str(refused.value)


def test_a_single_table_and_the_size_limit_are_unchanged():
    one = kpi_data.analyze("one.zip", _zip({"ventes.csv": _order(4)}), lang="fr")
    assert one["rows"] == 2 and not any("regroupé" in w for w in one["warnings"])
    big = b"Produit;Montant\n" + b"Chaise;12\n" * 250_000
    with pytest.raises(kpi_data._Error):
        kpi_data.analyze("big.zip", _zip({"a.csv": big, "b.csv": big}), lang="fr")
    with pytest.raises(kpi_data._Error):
        kpi_data.analyze("empty.zip", _zip({"lisezmoi.txt": b"rien"}), lang="fr")


def test_the_same_table_twice_is_never_added_up():
    raw = _zip({"ventes.csv": _order(1), "copie/ventes.tsv": _order(1)})
    with pytest.raises(kpi_data._Error) as refused:
        kpi_data.analyze("double.zip", raw, lang="fr")
    assert "mêmes lignes" in str(refused.value)


def test_the_same_data_in_another_format_or_order_is_never_added_up():
    """Review 16/12/2026: a.csv beside the same rows as a.xlsx (numbers instead of text) was merged, totals doubled."""
    import io

    from openpyxl import Workbook

    csv = b"Produit;Montant\nChaise;10\nTable;100,5\n"
    book, out = Workbook(), io.BytesIO()
    for row in (["Produit", "Montant"], ["Chaise", 10], ["Table", 100.5]):
        book.active.append(row)
    book.save(out)
    for other in ({"a.xlsx": out.getvalue()}, {"b.csv": b"Produit;Montant\nTable;100,5\nChaise;10\n"},
                  {"b.csv": b"Produit,Montant\r\nChaise,10\r\nTable,100.5\r\n"}):
        with pytest.raises(kpi_data._Error) as refused:
            kpi_data.analyze("double.zip", _zip({"a.csv": csv, **other}), lang="fr", value="Montant")
        assert "mêmes lignes" in str(refused.value)
