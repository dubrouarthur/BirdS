"""A generated Word script can cite the same verified source inline or by number."""

import json

import pytest
from docx import Document

from birds.canvas.birddoc import Doc, DocError


def _doc(folder):
    sources = [{"n": 1, "title": "Le monument", "url": "https://example.org/monument"},
               {"n": 2, "title": "La radio", "url": "https://example.org/radio"}]
    (folder / "sources.json").write_text(json.dumps(sources))
    return Doc("La tour et la radio", kind="memo", folder=folder)


def test_word_keeps_the_number_at_the_claim_and_lists_each_source_once(tmp_path):
    d = _doc(tmp_path)
    d.lead("La tour surplombe la Seine [1].")
    d.para("La tour ouvre en **1889** [1]. Une liaison est établie en 1898 [2].", source=[1, 2])
    d.callout("La radio prolonge sa vie [2].", title="La radio", source=2)
    d.callout("Le monument accueille des antennes.", source=[1, "1", "[1]"])
    doc = Document(d.save())
    paragraphs = [p.text for p in doc.paragraphs]
    assert "La tour surplombe la Seine [1]." in paragraphs
    assert "La tour ouvre en 1889 [1]. Une liaison est établie en 1898 [2]." in paragraphs
    assert doc.tables[0].cell(0, 0).text == "La radio\nLa radio prolonge sa vie [2]."
    assert doc.tables[1].cell(0, 0).text == "Le monument accueille des antennes. [1]"
    assert sum(line.startswith("[1] Le monument") for line in paragraphs) == 1
    assert sum(line.startswith("[2] La radio") for line in paragraphs) == 1
    manifest = json.loads((tmp_path / "doc.json").read_text())
    assert list(manifest["sources"]) == ["1", "2"] and manifest["fields"] == []


def test_partial_overlap_and_inline_only_register_each_reference(tmp_path):
    d = _doc(tmp_path)
    d.para("Une tour [1].", source=[1, 2])
    d.callout("Une liaison [2].")
    doc = Document(d.save())
    assert "Une tour [1]. [2]" in [p.text for p in doc.paragraphs]
    assert doc.tables[0].cell(0, 0).text == "Une liaison [2]."
    assert d.cited == [1, 2]


@pytest.mark.parametrize("method", ["lead", "para", "callout"])
@pytest.mark.parametrize("text,source,error", [
    ("Une tour [99].", None, "source 99 is unknown"),
    ("Une tour [1].", "[99]", "source 99 is unknown"),
    ("Une tour [99].", 99, "source 99 is unknown"),
    ("Une tour [X].", 1, "placeholder"),
    ("Une tour [1].", "Voir [99]", "source number"),
])
def test_numbered_citations_never_bypass_validation(tmp_path, method, text, source, error):
    d = _doc(tmp_path)
    getattr(d, method)(text, source=source)
    with pytest.raises(DocError, match=error):
        d.save()
