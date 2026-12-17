"""Synthetic slide decks saved as PDF, shaped like the output of the usual producers.

Hand-written content streams, no third-party file. ``impress`` closes its page artifact twice and
tags table cells, ``powerpoint`` clips every tagged run and paints a gradient and a picture,
``slides`` flips the page and draws translucent text in an embedded face, ``keynote`` wraps each
slide in a form with a transparency group.
"""
from __future__ import annotations

import io
import zlib

from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    FloatObject,
    NameObject,
    NumberObject,
    RectangleObject,
    TextStringObject,
)

from birds.web import pdf_type

W, H = 960, 540
TEXTS = {
    "title": "Plan de lancement",
    "sub": "Stratégie commerciale et calendrier",
    "head": "Nos priorités",
    "one": "Ouvrir de nouveaux magasins",
    "two": "Fidéliser nos clients",
    "cell": "Responsable",
    "date": "Mars 2027",
}
ANSWERS = {
    "Plan de lancement": "Launch plan", "Stratégie commerciale et calendrier": "Sales strategy and schedule",
    "Nos priorités": "Our priorities", "Ouvrir de nouveaux magasins": "Open new stores",
    "Fidéliser nos clients": "Retain our customers", "Responsable": "Owner", "Mars 2027": "March 2027",
    "Confidentiel": "Confidential", "Tendance": "Trend",
}


def _dict(**values):
    return DictionaryObject({NameObject("/" + k): NameObject("/" + v) if type(v) is str else v
                             for k, v in values.items()})


def _nums(*values):
    return ArrayObject(FloatObject(v) for v in values)


def _stream(writer, data, **entries):
    obj = DecodedStreamObject()
    obj.set_data(data if isinstance(data, bytes) else data.encode("cp1252"))
    obj = obj.flate_encode()
    obj.update(_dict(**entries))
    return writer._add_object(obj)


def _image(writer):
    """A small synthetic photograph: smooth colour ramps, never a real picture."""
    width, height = 96, 54
    rows = bytes(c for y in range(height) for x in range(width)
                 for c in (40 + 2 * x, 60 + 3 * y, 200 - x - y))
    obj = DecodedStreamObject()
    obj._data = zlib.compress(rows)
    obj.update(_dict(Type="XObject", Subtype="Image", Width=NumberObject(width), Height=NumberObject(height),
                     ColorSpace="DeviceRGB", BitsPerComponent=NumberObject(8), Filter="FlateDecode"))
    return writer._add_object(obj)


def _shading(writer):
    function = _dict(FunctionType=NumberObject(2), Domain=_nums(0, 1), C0=_nums(.04, .1, .24),
                     C1=_nums(.15, .39, .92), N=NumberObject(1))
    shading = _dict(ShadingType=NumberObject(2), ColorSpace="DeviceRGB", Coords=_nums(0, 0, W, H),
                    Function=function, Extend=ArrayObject([NameObject("/true")] * 0))
    return writer._add_object(_dict(Type="Pattern", PatternType=NumberObject(2), Shading=shading))


def _base_fonts(writer):
    return _dict(F0=writer._add_object(_dict(Type="Font", Subtype="Type1", BaseFont="Helvetica",
                                             Encoding="WinAnsiEncoding")),
                 F1=writer._add_object(_dict(Type="Font", Subtype="Type1", BaseFont="Helvetica-Bold",
                                             Encoding="WinAnsiEncoding")))


def _lit(text):
    return "(" + text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ")"


def _run(x, y, text, size, font=0, color="0 g"):
    return f"BT /F{font} {size} Tf {color} 1 0 0 1 {x} {y} Tm {_lit(text)} Tj ET\n"


def _finish(writer):
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def impress(*, tagged=True, wide=True):
    """LibreOffice Impress: the page artifact is closed twice, table cells carry their own tags."""
    width = W if wide else 720
    writer = PdfWriter()
    fonts = _base_fonts(writer)

    def tag(name, number, body):
        return f"/{name}<</MCID {number}>>BDC\n{body}EMC\n" if tagged else body

    opening = f"/Artifact BMC\nq 0 0 {width} {H} re W* n 1 g 0 0 {width} {H} re f*\nEMC\n" if tagged else "q\n"
    pages = [
        opening + f".04 .1 .24 rg 0 0 {width} {H} re f*\n.15 .39 .92 rg 0 0 {width} 64 re f*\n"
        + ("EMC\n" if tagged else "")
        + tag("P", 1, "q " + _run(72, 324, TEXTS["title"], 54, 1, "1 g") + "Q\n")
        + tag("P", 2, "q " + _run(72, 239, TEXTS["sub"], 24, 0, ".8 .85 1 rg") + "Q\n") + "Q\n",
        opening + f".96 .96 .98 rg 0 0 {width} {H} re f*\n" + ("EMC\n" if tagged else "")
        + tag("P", 1, "q " + _run(72, 460, TEXTS["head"], 34, 1, ".04 .1 .24 rg") + "Q\n")
        + ".31 .5 .74 rg 72 300 400 40 re f* .82 .85 .91 rg 72 260 400 40 re f*\n"
        + tag("TH", 2, "q " + _run(80, 314, TEXTS["cell"], 14, 0, "1 g") + "Q\n")
        + tag("TD", 3, "q " + _run(80, 274, TEXTS["date"], 14) + "Q\n")
        + tag("Figure", 4, "q .75 .31 .3 rg 560 240 60 160 re f* Q\n") + "Q\n",
    ]
    for raw in pages:
        page = writer.add_blank_page(width, H)
        page[NameObject("/Contents")] = _stream(writer, raw)
        page[NameObject("/Resources")] = _dict(Font=fonts)
    if tagged:
        root = _dict(Type="StructTreeRoot")
        ref = writer._add_object(root)
        cell = _dict(Type="StructElem", S="TD", P=ref, Pg=writer.pages[1].indirect_reference, K=NumberObject(3),
                     A=_dict(O="Table", ColSpan=NumberObject(1), RowSpan=NumberObject(1)))
        figure = _dict(Type="StructElem", S="Figure", P=ref, Pg=writer.pages[1].indirect_reference,
                       K=NumberObject(4), Alt=TextStringObject("Graphique des ventes"),
                       A=ArrayObject([_dict(O="Layout", BBox=_nums(560, 240, 620, 400), Placement="Block")]))
        root[NameObject("/K")] = ArrayObject([writer._add_object(cell), writer._add_object(figure)])
        writer.root_object[NameObject("/StructTreeRoot")] = ref
        writer.root_object[NameObject("/MarkInfo")] = _dict(Marked=NameObject("/true"))
        writer.root_object[NameObject("/Lang")] = TextStringObject("fr-FR")
    # Impress opens the first slide and lists the slides as bookmarks: navigation only.
    first = writer.pages[0].indirect_reference
    writer.root_object[NameObject("/OpenAction")] = ArrayObject(
        [first, NameObject("/XYZ"), NumberObject(0), NumberObject(H), NumberObject(0)])
    writer.add_outline_item("Diapo 1", 0)
    return _finish(writer)


def powerpoint(extra="", *, link=True):
    """PowerPoint « save as PDF »: tagged runs, each inside its own clip, a gradient, a picture."""
    writer = PdfWriter()
    fonts = _base_fonts(writer)
    resources = _dict(Font=fonts, XObject=_dict(Image5=_image(writer)), Pattern=_dict(P1=_shading(writer)),
                      ExtGState=_dict(GS1=_dict(Type="ExtGState", ca=FloatObject(.5), CA=FloatObject(.5))))

    def para(number, x, y, text, size, font=0, color="0 g"):
        return (f"/P <</MCID {number}>> BDC q 0.000008871 0 {W} {H} re W* n\n" + _run(x, y, text, size, font, color)
                + "Q EMC\n")

    pages = [
        f"/Artifact <</Type /Background>> BDC q /Pattern cs /P1 scn 0 0 {W} {H} re f Q EMC\n"
        + para(0, 72, 320, TEXTS["title"], 54, 1, "1 g") + para(1, 72, 240, TEXTS["sub"], 24, 0, "1 g"),
        f"/Artifact BMC q 1 g 0 0 {W} {H} re f Q EMC\n"
        + "/Figure <</MCID 0>> BDC q 480 0 0 270 440 200 cm /Image5 Do Q EMC\n"
        + "/Artifact BMC q /GS1 gs .15 .39 .92 rg 60 180 320 240 re f Q EMC\n"
        + para(1, 72, 460, TEXTS["head"], 34, 1) + para(2, 80, 380, TEXTS["one"], 20)
        + para(3, 80, 340, TEXTS["two"], 20) + "/Span <</Lang (en-US)>> BDC EMC\n" + extra,
    ]
    for raw in pages:
        page = writer.add_blank_page(W, H)
        page[NameObject("/Contents")] = _stream(writer, raw)
        page[NameObject("/Resources")] = resources
        page[NameObject("/Group")] = _dict(Type="Group", S="Transparency", CS="DeviceRGB")
    if link:
        writer.pages[1][NameObject("/Annots")] = ArrayObject([writer._add_object(_dict(
            Type="Annot", Subtype="Link", Rect=RectangleObject([80, 330, 300, 360]),
            A=_dict(Type="Action", S="URI", URI=TextStringObject("https://example.org/plan"))))])
    writer.root_object[NameObject("/MarkInfo")] = _dict(Marked=NameObject("/true"))
    writer.root_object[NameObject("/Lang")] = TextStringObject("fr-FR")
    writer.root_object[NameObject("/ViewerPreferences")] = _dict(DisplayDocTitle=NameObject("/true"))
    return _finish(writer)


def slides(*, alpha=.87):
    """Google Slides: the page is flipped, text sits in an embedded face, grey text is translucent."""
    writer = PdfWriter()
    chars = set("".join(TEXTS.values()))
    fonts = _dict(F4=pdf_type.embed(writer, False, chars), F5=pdf_type.embed(writer, True, chars))
    resources = _dict(Font=fonts, XObject=_dict(X6=_image(writer)),
                      ExtGState=_dict(G3=_dict(ca=FloatObject(1), BM="Normal"),
                                      G7=_dict(ca=FloatObject(alpha), BM="Normal")))

    def run(x, y, text, size, font=4, state="G3", color="0 0 0 rg"):
        # The page matrix is flipped, each run flips back: upright on the page.
        return (f"q {x - 6} {y - size} {W - x} {size * 1.5} re W n /{state} gs {color} BT /F{font} {size} Tf "
                f"1 0 0 -1 {x} {y} Tm <{text.encode('utf-16-be').hex()}> Tj ET Q\n")

    pages = [
        f"1 0 0 -1 0 {H} cm\nq 0 0 {W} {H} re W n /G3 gs .04 .1 .24 rg 0 0 {W} {H} re f Q\n"
        + run(72, 230, TEXTS["title"], 54, 5, color="1 1 1 rg") + run(72, 300, TEXTS["sub"], 24, state="G7", color="1 1 1 rg"),
        f"1 0 0 -1 0 {H} cm\nq 0 0 {W} {H} re W n /G3 gs 1 1 1 rg 0 0 {W} {H} re f Q\n"
        + "q 400 0 0 -225 500 380 cm /X6 Do Q\n"
        + run(72, 90, TEXTS["head"], 34, 5) + run(80, 170, TEXTS["one"], 20, state="G7")
        + run(80, 210, TEXTS["two"], 20, state="G7"),
    ]
    for raw in pages:
        page = writer.add_blank_page(W, H)
        page[NameObject("/Contents")] = _stream(writer, raw)
        page[NameObject("/Resources")] = resources
        page[NameObject("/Group")] = _dict(Type="Group", S="Transparency", CS="DeviceRGB", I=NameObject("/true"))
    return _finish(writer)


def keynote(extra=""):
    """Keynote and PowerPoint on a Mac: each slide is one form with a transparency group."""
    writer = PdfWriter()
    fonts = _base_fonts(writer)
    image = _image(writer)
    inner = _stream(
        writer, ".15 .39 .92 rg 0 0 300 120 re f\n" + _run(20, 50, TEXTS["cell"], 20, 0, "1 g"),
        Type="XObject", Subtype="Form", BBox=RectangleObject([0, 0, 300, 120]), Resources=_dict(Font=fonts),
        Group=_dict(S="Transparency", CS="DeviceRGB"))
    bodies = [
        f".04 .1 .24 rg 0 0 {W} {H} re f\n" + _run(72, 320, TEXTS["title"], 54, 1, "1 g")
        + _run(72, 240, TEXTS["sub"], 24, 0, ".8 .85 1 rg"),
        f"1 g 0 0 {W} {H} re f\nq 960 0 0 540 0 0 cm /Im1 Do Q\n" + _run(72, 460, TEXTS["head"], 34, 1, "1 g")
        + _run(80, 380, TEXTS["one"], 20, 0, "1 g") + "q 1 0 0 1 560 120 cm /Fm2 Do Q\n" + extra,
    ]
    for raw in bodies:
        form = _stream(
            writer, raw, Type="XObject", Subtype="Form", BBox=RectangleObject([0, 0, W, H]),
            Resources=_dict(Font=fonts, XObject=_dict(Im1=image, Fm2=inner)),
            Group=_dict(S="Transparency", CS="DeviceRGB", I=NameObject("/true")))
        page = writer.add_blank_page(W, H)
        page[NameObject("/Contents")] = _stream(writer, f"q 0 0 {W} {H} re W n /Fm1 Do Q\n")
        page[NameObject("/Resources")] = _dict(XObject=_dict(Fm1=form))
    return _finish(writer)


def custom(*streams, alpha=.2, root=None):
    """Free-form slides: Helvetica as F0 / F1, a picture as /Image5, a translucent state as /GS1."""
    writer = PdfWriter()
    resources = _dict(Font=_base_fonts(writer), XObject=_dict(Image5=_image(writer)),
                      ExtGState=_dict(GS1=_dict(Type="ExtGState", ca=FloatObject(alpha), CA=FloatObject(alpha))))
    for raw in streams:
        page = writer.add_blank_page(W, H)
        page[NameObject("/Contents")] = _stream(writer, raw)
        page[NameObject("/Resources")] = resources
    for key, value in (root or {}).items():
        writer.root_object[NameObject(key)] = value
    return _finish(writer)


BACKGROUND = f".04 .1 .24 rg 0 0 {W} {H} re f\n"
PICTURE = f"q {W} 0 0 {H} 0 0 cm /Image5 Do Q\n"


def line(x, y, text, size=24, font=0, color="1 g"):
    return _run(x, y, text, size, font, color)
