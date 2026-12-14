"""Form widgets are not page text. Warn on the right pages without exposing field data."""

from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NullObject,
    NumberObject,
    RectangleObject,
    TextStringObject,
)

from birds.harness.config import Config, Context
from birds.harness.tools import files


def _form(path, *, blank=False, malformed=False):
    writer = PdfWriter()
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    for label in (b"Guide", b"Adresse de facturation - indiquez votre ville"):
        page = writer.add_blank_page(450, 200)
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)}),
        })
        if not blank or label == b"Guide":
            stream = DecodedStreamObject()
            stream.set_data(b"BT /F1 12 Tf 25 160 Td (" + label + b") Tj ET")
            page[NameObject("/Contents")] = writer._add_object(stream)
    link = DictionaryObject({NameObject("/Subtype"): NameObject("/Link")})
    writer.pages[0][NameObject("/Annots")] = ArrayObject([writer._add_object(link)])
    field = DictionaryObject({
        NameObject("/FT"): NameObject("/Tx"),
        NameObject("/T"): TextStringObject("ConfidentialName"),
        NameObject("/V"): TextStringObject("Lyon"),
    })
    parent = writer._add_object(field)
    widget = writer._add_object(DictionaryObject({
        NameObject("/Subtype"): NameObject("/Widget"),
        NameObject("/Rect"): RectangleObject((25, 100, 200, 130)),
        NameObject("/P"): page.indirect_reference,
        NameObject("/Parent"): parent,
        NameObject("/F"): NumberObject(2),  # Hidden annotation.
    }))
    field[NameObject("/Kids")] = ArrayObject([widget])
    page[NameObject("/Annots")] = writer._add_object(ArrayObject([NullObject() if malformed else widget]))
    writer.root_object[NameObject("/AcroForm")] = DictionaryObject({NameObject("/Fields"): ArrayObject([parent])})
    writer.write(path)


def test_field_warning_only_on_the_right_page_without_field_data(tmp_path):
    path = tmp_path / "request.pdf"
    _form(path)
    original = path.read_bytes()
    assert PdfReader(path).get_form_text_fields() == {"ConfidentialName": "Lyon"}
    pages = files.pdf_pages(path)
    assert [page.has_form_fields for page in pages] == [False, True]
    assert files.pdf_scanned(pages) == []
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, lang="fr")
    args = {"path": path.name}
    assert "field" not in files.read_file({**args, "pages": "1"}, ctx)
    for result in (files.read_file(args, ctx), files.read_file({**args, "pages": "2"}, ctx)):
        assert "[page 2]\n[Form fields detected." in result
        assert "may omit field values" in result and "Adresse de facturation" in result
        assert "ConfidentialName" not in result and "Lyon" not in result
    assert path.read_bytes() == original


def test_field_only_page_and_ocr_transcription_keep_the_warning(tmp_path):
    path = tmp_path / "form.pdf"
    _form(path, blank=True)
    text = files._pdf(path)
    assert "[page 2]\n[Form fields detected." in text and "scanned image" not in text
    files.pdf_sidecar(path).write_text('{"2":"Transcription"}', encoding="utf-8")
    page = files.window(files._pdf(path), "2")
    assert "Transcription" in page and "may omit field values" in page and "Lyon" not in page


def test_bad_annotation_keeps_readable_text_with_uncertainty(tmp_path):
    path = tmp_path / "broken.pdf"
    _form(path, malformed=True)
    page = files.window(files._pdf(path), "2")
    assert "Could not check for form fields" in page and "Adresse de facturation" in page
