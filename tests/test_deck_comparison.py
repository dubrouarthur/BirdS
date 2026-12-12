"""Reopen the first draft as native, individually editable PowerPoint objects."""

import json

import pytest
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from birds.canvas import birddeck
from birds.harness import deckrender


def _read(folder):
    pptx = folder / "out.pptx"
    meta = json.loads((folder / "deck.json").read_text())
    assert not deckrender.check(pptx.read_bytes(), meta, [], "3 slides")
    return Presentation(pptx), meta


def _font(shape):
    return shape.text_frame.paragraphs[0].runs[0].font


@pytest.mark.parametrize("theme", birddeck.THEMES)
def test_paired_copy_and_comparison_table_remain_native_and_contrasted(tmp_path, theme):
    d = birddeck.Deck("Choisir son sapin", theme=theme, folder=tmp_path)
    d.cover()
    left = ["Retirer les décorations", "Vérifier les points de collecte de la commune"]
    right = ["Démonter l’arbre et protéger les branches", "Le ranger à l’abri"]
    options = ["Sapin naturel", "Sapin artificiel"]
    d.two_columns("Après les fêtes", (options[0], left), (options[1], right), source="Notes de séance")
    rows = [["Origine", "Culture en pépinière", "Assemblage en usine"],
            ["Entretien", "Prévoir un pied adapté", "Déplier les branches"]]
    d.compare("À la maison", options, rows, message="Où ranger l’arbre pendant l’année ?")
    d.save()
    prs, meta = _read(tmp_path)
    assert all(s.shape_type != MSO_SHAPE_TYPE.PICTURE for slide in prs.slides for s in slide.shapes)
    terms = {s.text: s for s in prs.slides[1].shapes if s.has_text_frame and s.text}
    for a, b in zip(left, right, strict=True):
        assert terms[a].top == terms[b].top
        assert _font(terms[a]).size.pt == _font(terms[b]).size.pt >= 22
    for label, item, background in zip(options, (left[0], right[0]), ("dark", "tint"), strict=True):
        assert _font(terms[label]).size.pt > _font(terms[item]).size.pt
        for key in (label, item):
            assert birddeck._contrast(str(_font(terms[key]).color.rgb), d.c[background]) >= 4.5
    table = next(s.table for s in prs.slides[2].shapes if s.has_table)
    assert [[cell.text for cell in row.cells] for row in table.rows] == [["", *options], *rows]
    assert table.columns[0].width < table.columns[1].width == table.columns[2].width
    assert _font(table.cell(0, 1)).size.pt > _font(table.cell(1, 1)).size.pt >= 20
    for row in table.rows:
        for cell in row.cells:
            if cell.text:
                assert birddeck._contrast(str(_font(cell).color.rgb), str(cell.fill.fore_color.rgb)) >= 4.5
    assert "Notes de séance" in meta["slides"][1]["notes"]
    terms[left[0]].text = "Retirer les guirlandes"
    table.cell(2, 1).text = "Installer un pied"
    prs.save(tmp_path / "revision.pptx")
    edited = Presentation(tmp_path / "revision.pptx")
    assert any(s.has_text_frame and s.text == "Retirer les guirlandes" for s in edited.slides[1].shapes)
    revised = next(s.table for s in edited.slides[2].shapes if s.has_table)
    assert revised.cell(2, 1).text == "Installer un pied" and revised.cell(2, 2).text == rows[1][2]


def test_dense_perspectives_keep_labels_and_prior_layout_is_replayed(tmp_path, monkeypatch):
    items = ["Ajuster les dates", "Réserver les salles", "Envoyer les invitations", "Informer les équipes"]
    for version in (4, 5):
        monkeypatch.setattr(birddeck, "ART_VERSION", version)
        d = birddeck.Deck("Forum des métiers", folder=tmp_path)
        d.cover()
        d.two_columns("Le programme", ("Préparation", items), ("Accueil", [("Hall", "Ouvrir les portes")]))
        d.two_columns("Pendant les ateliers", ("Matin", ["Démonstrations", "Exercices"]),
                      ("Après-midi", ["Entretiens", "Débriefing"]), message="Prévoir une pause à midi.")
        d.save()
        prs, meta = _read(tmp_path)
        assert meta["art_version"] == version
        assert any(s.has_text_frame and s.text == "Hall — Ouvrir les portes" for s in prs.slides[1].shapes)
        assert any(b["role"] == "marker" for b in meta["slides"][1]["boxes"])
        assert any(b["role"] == "marker" for b in meta["slides"][2]["boxes"]) == (version == 4)
