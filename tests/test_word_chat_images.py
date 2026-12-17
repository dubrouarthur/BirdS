"""Word embeds chat pictures as OOXML media. Reopen after both scripted and typed edits, with no image service."""

from __future__ import annotations

import io
import zipfile
from types import SimpleNamespace

import pytest
from docx import Document
from docx.shared import Cm
from PIL import Image

from birds.canvas import officemap
from birds.harness import doccode, guard, imagegen, officetools
from birds.harness.config import Config, Context
from birds.harness.tools import actions, files
from tests.test_doccode import _ctx, cfg  # noqa: F401

RUN = SimpleNamespace(lang="fr", flagged=False)
PROMPT = "PRIVATE_PROMPT_do_not_embed"
SCRIPT = """from birddoc import Doc
d = Doc("Visite des jardins", kind="memo")
d.cover(image="generated")
d.heading("Les fleurs", 1)
d.para("La visite commence près du portail.")
d.image("plan.png", caption="Plan du jardin")
d.save()
"""


def picture(size=(500, 300), color=(0, 130, 180, 130)):
    buf = io.BytesIO()
    Image.new("RGBA", size, color).save(buf, "PNG")
    return buf.getvalue()


def generated(root, version, color, size=(240, 720)):
    name = imagegen.file_name("aa116611", version)
    meta = {
        "bird": imagegen.META_VERSION,
        "version": version,
        "id": "aa116611",
        "title": f"Jardin {version}",
        "prompt": PROMPT,
    }
    data, _, _ = imagegen.encode(picture(size, color), meta)
    root.mkdir(exist_ok=True, parents=True)
    (root / name).write_bytes(data)
    return name


def context(root):
    return Context(config=Config(workspace=root, audit_file=None), http=None, request="Insère les illustrations")


def earlier(root):
    folder = root / actions.MADE_DIR / "0001"
    name = generated(folder, 1, (220, 30, 50, 255))
    (folder / "plan.png").write_bytes(picture())
    return name


def current(ctx):
    name = generated(ctx.workspace / files.OUT_DIR, 2, (40, 100, 230, 255), size=(600, 300))
    ctx.files.append(f"{files.OUT_DIR}/{name}")
    ctx.generated_pictures = [name]
    return name


def reopen(path):
    doc = Document(path)
    with zipfile.ZipFile(path) as z:
        assert not any(PROMPT.encode() in z.read(n) for n in z.namelist())
        assert b'TargetMode="External"' not in z.read("word/_rels/document.xml.rels")
        assert b"r:link=" not in z.read("word/document.xml")
    media = []
    for shape in doc.inline_shapes:
        rid = shape._inline.graphic.graphicData.pic.blipFill.blip.embed
        part = doc.part.related_parts[rid]
        assert str(part.partname).startswith("/word/media/")
        with Image.open(io.BytesIO(part.blob)) as im:
            im.load()
            assert shape.width / shape.height == pytest.approx(im.width / im.height, rel=0.001)
            media.append((im.format, im.size, shape._inline.docPr.get("descr"), part.blob))
    return doc, media


def test_make_word_pins_generated_image_across_a_second_script_and_keeps_png(cfg, tmp_path):  # noqa: F811
    earlier(tmp_path)
    ctx = _ctx(cfg, tmp_path, "Fais un document Word sur les jardins avec ces illustrations")
    doccode.run(None, {"code": SCRIPT}, RUN, ctx, "docx")
    first = tmp_path / ctx.files[-1]
    d, media = reopen(first)
    assert [m[:3] for m in media] == [("JPEG", (240, 720), "Jardin 1"), ("PNG", (500, 300), "Plan du jardin")]
    assert d.inline_shapes[0].height <= Cm(8.5)
    code, meta = doccode.embedded(first.read_bytes())
    assert '"generated"' not in code and len(meta["pictures"]) == 2
    assert all(not ({"alias", "generated"} & m.keys()) for m in meta["pictures"])
    assert "Sources" not in [p.text for p in d.paragraphs]
    assert [p.text for p in d.paragraphs if "BirdImage" in p.text] == ["Crédit : Illustration générée par IA · BirdImage v1"]
    assert not any("birdimage" in p.text for p in d.paragraphs)  # the public name, never the internal id
    assert "Jardin 1" in officemap.outline(first.read_bytes(), first.name)["text"]

    # A new generation in a later turn must not silently overwrite the previous cover.
    ctx = _ctx(cfg, tmp_path, "Ajoute une illustration après le plan du jardin.")
    current(ctx)
    edit = {"old": "d.save()", "new": 'd.image("generated", caption="Le bassin")\nd.save()'}
    doccode.run(None, {"path": first.name, "replace": [edit]}, RUN, ctx, "docx")
    second = tmp_path / ctx.files[-1]
    assert second.name.endswith("-v2.docx")
    _, updated = reopen(second)
    assert updated[:2] == media
    assert updated[2][:3] == ("JPEG", (600, 300), "Le bassin")


def prepare_doc(tmp_path):
    doc = Document()
    doc.sections[0].header.paragraphs[0].text = "En-tête"
    doc.add_heading("Parcours", level=1)
    doc.add_paragraph("La visite commence.")
    doc.add_table(rows=1, cols=1).cell(0, 0).text = "Point de rencontre"
    doc.add_paragraph("Fin.")
    file = tmp_path / "guide.docx"
    doc.save(file)
    return file


def insert(image, target="p1", caption=""):
    return {"op": "insert_image", "id": target, "image": image, "text": caption}


def change(ctx, *ops):
    officetools.edit(None, {"path": "guide.docx", "operations": list(ops)}, RUN, ctx)
    return ctx.workspace / ctx.files[-1]


def test_insert_named_current_and_previous_photos_after_paragraph_and_table_without_network(tmp_path, monkeypatch):
    file = prepare_doc(tmp_path)
    original = file.read_bytes()
    name = earlier(tmp_path)
    ctx = context(tmp_path)
    now = current(ctx)
    monkeypatch.setattr(files, "file_media", lambda *a, **k: pytest.fail("named images should use only local data"))
    path = change(
        ctx,
        insert(name),
        insert("plan.png", "p1", "Plan du jardin"),
        insert(now, "t1", "Le bassin"),
        {"op": "replace_text", "find": "Fin.", "replace": "Sortie."},
    )
    assert path.name == "guide-v2.docx" and file.read_bytes() == original
    doc, pics = reopen(path)
    assert [m[:3] for m in pics] == [
        ("JPEG", (240, 720), "Jardin 1"),
        ("PNG", (500, 300), "Plan du jardin"),
        ("JPEG", (600, 300), "Le bassin"),
    ]
    changes = ctx.office_reports[-1]["report"]["changes"]
    assert [c["after"] for c in changes if c["type"] == "picture"] == ["Jardin 1", "Plan du jardin", "Le bassin"]
    assert doc.sections[0].header.paragraphs[0].text == "En-tête"
    assert doc.inline_shapes[0].height <= Cm(15)
    assert doc.tables[0].cell(0, 0).text == "Point de rencontre"
    assert doc.tables[0]._tbl.getnext().xpath(".//w:drawing")
    assert [p.text for p in doc.paragraphs if p.text and "BirdImage v1" not in p.text] == [
        "Parcours",
        "Plan du jardin",
        "La visite commence.",
        "Le bassin",
        "Sortie.",
    ]
    assert sum("BirdImage v1" in p.text for p in doc.paragraphs) == 2
    again = change(ctx, {"op": "replace_text", "find": "Sortie.", "replace": "Départ."})
    assert reopen(again)[1] == pics


@pytest.mark.parametrize(
    "ref", ["https://example.org/a.png", "../plan.png", "/tmp/plan.png", "missing.png", "generated", "broken.jpg"]
)
def test_failed_image_never_reads_an_arbitrary_path_or_creates_a_revision(tmp_path, ref):
    source = prepare_doc(tmp_path)
    root = tmp_path / actions.MADE_DIR / "0001"
    root.mkdir(parents=True)
    (root / "broken.jpg").symlink_to(source)
    ctx = context(tmp_path)
    with pytest.raises(guard.ToolError, match="unknown chat picture"):
        change(ctx, insert(ref))
    assert not ctx.files


def test_insert_attachment_and_latest_generation_without_asking_for_web(tmp_path, monkeypatch):
    prepare_doc(tmp_path)
    earlier(tmp_path)
    ctx = context(tmp_path)
    folder = tmp_path / ".bird_images"
    folder.mkdir()
    (folder / "01-croquis.png").write_bytes(picture())
    receive = files.file_media

    def local_only(*args, **kwargs):
        assert kwargs["web"] is False
        return receive(*args, **kwargs)

    monkeypatch.setattr(files, "file_media", local_only)
    _, media = reopen(change(ctx, insert("img1"), insert("generated")))
    assert [m[0] for m in media] == ["PNG", "JPEG"]
