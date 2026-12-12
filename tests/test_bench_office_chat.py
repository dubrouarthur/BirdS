"""No live service, credentials, existing chat logs or private fixtures needed."""

import base64
import io
import json
import shutil

import httpx
import pytest
from docx import Document
from openpyxl import load_workbook
from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches

from scripts import bench_office_chat as bench


def encoded(data):
    return base64.b64encode(data).decode("ascii")


def delivered(case, defect=""):
    word = case == "word"
    sources = bench.payload(case)["made"]
    raw = base64.b64decode(sources[-1 if defect == "wrong_source" else 0]["content"])
    if word:
        doc = Document(io.BytesIO(raw))
        if defect != "unchanged":
            doc.paragraphs[1].text = "Acme progresse de 17 % cette année."
        if defect == "header":
            doc.sections[0].header.paragraphs[0].text = ""
    else:
        doc = Presentation(io.BytesIO(raw))
        slide = doc.slides[2]
        table = next(s for s in slide.shapes if s.has_table).table
        table.cell(1, 0).text = "Operations"
        if defect == "table":
            table.cell(1, 1).text = "0"
        if defect == "notes":
            slide.notes_slide.notes_text_frame.text = ""
    media, pages = {}, []
    for i in range(1 if word else 3):
        buf = io.BytesIO()
        Image.new("RGB", (32, 32), (20, 40, i * 80)).save(buf, format="JPEG")
        media[str(i)] = encoded(buf.getvalue()) if defect != "broken_preview" else "invalid"
        alt = "17 % AZUR" if word else "Operations"
        shot = {"img": str(i), "alt": "stale" if defect == "stale_preview" else alt}
        pages.append(shot if word else {"shapes": [shot]})
    preview = {"rendered": True, "total": len(pages), "media": media, "pages" if word else "slides": pages}
    name = "wrong" if defect == "version" else bench.EXPECTED[case]
    return {"name": name, "data": encoded(bench._save(doc)), "preview": preview}


def events(case, defect="", model="bird-35b"):
    return [
        {"type": "step", "index": 0, "status": "running", "seconds": 0},
        {"type": "step", "index": 0, "status": "done", "seconds": 0.4},
        {"type": "delta", "content": "synthetic-private-marker"},
        {"type": "answer", "content": "Success", "files": [delivered(case, defect)]},
        {"type": "usage", "model_id": model, "first_token_seconds": 0.23, "seconds": 2.5},
        {"type": "usage", "model_id": model, "first_token_seconds": 0.23, "seconds": 2.5},
        {"type": "done"},
    ]


def response(rows):
    return httpx.Response(
        200,
        headers={"content-type": "text/event-stream"},
        text="".join("data: " + json.dumps(row) + "\n\n" for row in rows),
    )


@pytest.mark.parametrize("model, reason", [(None, "model_unverified"), ("other-private-model", "model_mismatch")])
def test_model_is_checked_from_the_response(model, reason):
    rows = events("word")
    for row in rows:
        if row["type"] == "usage":
            row["model_id"] = model
    result = bench.run("word", live=True, transport=httpx.MockTransport(lambda req: response(rows)))
    assert result["error"] == reason and "other-private-model" not in json.dumps(result)


@pytest.mark.parametrize("model,flags", [("bird-35b", []), ("bird-35b-fast", ["--model", "bird-35b-fast"])])
def test_two_temporary_anonymous_calls_and_redacted_metrics(monkeypatch, tmp_path, capsys, model, flags):
    requests = []

    def send(req):
        assert str(req.url) == bench.BASE + "/api/chat" and req.method == "POST"
        assert req.headers["x-bird-mode"] == "server"
        assert not {"authorization", "cookie", "x-api-key"}.intersection(req.headers)
        data = json.loads(req.content)
        assert data["temporary"] is True and data["model"] == model
        case = bench.CASES[len(requests)]
        assert len(data["made"]) == (2 if case == "word" else 1)
        requests.append(data)
        return response(events(case, model=model))

    real_client = httpx.Client

    def client(**kw):
        assert kw["trust_env"] is True and kw["follow_redirects"] is False
        return real_client(**{**kw, "transport": httpx.MockTransport(send)})

    monkeypatch.setattr(bench.httpx, "Client", client)
    report = tmp_path / "counters.json"
    assert bench.main(["--live", "--out", str(report), *flags]) == 0
    assert len(requests) == 2
    raw = report.read_text()
    assert capsys.readouterr().out == raw
    assert all(
        value not in raw
        for value in ("synthetic-private-marker", "AZUR", "NACRE", "Acme", "Operations", "docx", "pptx")
    )
    for item in json.loads(raw)["results"].values():
        assert item["model"] == item["requested_model"] == model
        assert item["headers_s"] <= item["first_delta_s"] <= item["answer_s"] <= item["done_s"]
        assert item["steps"] == 1 and item["steps_s"] == 0.4 and item["first_token_s"] == 0.23
        assert item["server_s"] == 2.5 and all(item["checks"].values())


@pytest.mark.parametrize(
    ("case", "defect", "key"),
    [
        ("word", "wrong_source", "target"),
        ("word", "unchanged", "edit"),
        ("word", "version", "version"),
        ("word", "header", "header"),
        ("word", "broken_preview", "preview"),
        ("slides", "stale_preview", "preview"),
        ("slides", "table", "table"),
        ("slides", "notes", "notes"),
    ],
)
def test_success_claim_cannot_hide_a_damaged_or_wrong_file(case, defect, key):
    result = bench.run(case, live=True, transport=httpx.MockTransport(lambda req: response(events(case, defect))))
    assert result["error"] == "verification" and not result["checks"][key]


@pytest.mark.parametrize("reason", ["timeout", "http", "incomplete", "stream_error", "missing_answer"])
def test_stream_failure_is_safe_and_not_retried(reason):
    count = 0

    def send(request):
        nonlocal count
        count += 1
        if reason == "timeout":
            raise httpx.ReadTimeout("private-error")
        if reason == "http":
            return httpx.Response(429, text="private-error")
        if reason == "stream_error":
            return response([{"type": "error", "message": "private-error"}])
        return response([{"type": "done"}] if reason == "missing_answer" else events("word")[:-1])

    result = bench.run("word", live=True, transport=httpx.MockTransport(send))
    assert count == 1 and result["error"] == reason and "private-error" not in str(result)


def test_full_and_fast_replays_cannot_be_confused(tmp_path, capsys):
    source = tmp_path / "fast.jsonl"
    rows = events("slides", model="bird-35b-fast")
    source.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
    replay = ["--case", "slides", "--replay", str(source)]
    assert bench.main(replay) == 1
    assert json.loads(capsys.readouterr().out)["results"]["slides"]["error"] == "model_mismatch"
    assert bench.main([*replay, "--model", "bird-35b-fast"]) == 0
    assert json.loads(capsys.readouterr().out)["results"]["slides"]["model"] == "bird-35b-fast"
    rows[-2]["model_id"] = "bird-35b"
    source.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
    result = bench.run("slides", replay=source, model="bird-35b-fast")
    assert result["error"] == "model_mismatch" and "model" not in result
    with pytest.raises(SystemExit):
        bench.main([*replay, "--model", "unknown"])


def test_replay_never_contacts_a_server_or_invents_timestamps(monkeypatch, tmp_path):
    monkeypatch.setattr(bench.httpx, "Client", lambda **kw: pytest.fail("unexpected network"))
    path = tmp_path / "fixture.jsonl"
    path.write_text("\n".join(map(json.dumps, events("word"))))
    result = bench.run("word", replay=path)
    assert result["error"] is None and result["first_token_s"] == 0.23
    assert result["headers_s"] is result["answer_s"] is result["done_s"] is None
    with pytest.raises(SystemExit):
        bench.main(["--replay", str(path), str(path), "--out", str(path)])
    assert bench.run("word", replay=path)["error"] is None


@pytest.mark.skipif(
    not (
        (shutil.which("soffice") or shutil.which("libreoffice"))
        and all(shutil.which(x) for x in ("pdfinfo", "pdftoppm", "pdftotext"))
    ),
    reason="needs LibreOffice and Poppler",
)
@pytest.mark.parametrize("args,cases", [([], ["word", "slides"]), (["--case", "conversion"], ["conversion"])])
def test_default_uses_only_the_local_editor_and_real_renders(monkeypatch, capsys, args, cases):
    monkeypatch.setattr(bench.httpx, "Client", lambda **kw: pytest.fail("unexpected network"))
    assert bench.main(args) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["mode"] == "offline" and list(report["results"]) == cases
    assert all(result["checks"]["preview"] for result in report["results"].values())


def conversion_file(defect=""):
    """Build the evidence independently of the offline BirdDeck script."""
    deck = Presentation()
    titles = ["Ventes cumulées", "Réalisé et objectif", "Écarts en k€", "Suivre les ventes au T4"]
    if defect == "year":
        titles[0] += " 2024"
    for title in titles:
        deck.slides.add_slide(deck.slide_layouts[5]).shapes.title.text = title
    box = (Inches(1), Inches(2), Inches(8), Inches(4))
    delta = "−10" if defect == "totals" else "+10"
    deck.slides[0].shapes.add_textbox(*box).text = f"380 k€ réalisés, 370 k€ visés, écart de {delta} k€."
    chart = CategoryChartData()
    chart.categories = ["T2", "T1", "T3"] if defect == "quarters" else ["T1", "T2", "T3"]
    actual, target = ("Objectif", "Réalisé") if defect == "labels" else ("Réalisé", "Objectif")
    if defect != "single":
        chart.add_series(target, [100, 130, 140] if defect != "series" else [100, 125, 140])
    chart.add_series(actual, [105, 125, 150])
    deck.slides[1].shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, *box, chart)
    if defect == "bullets":
        deck.slides[2].shapes.add_textbox(*box).text = "T1 +5 k€\nT2 −5 k€\nT3 +10 k€"
    else:
        gap = {"sign": "5", "percent": "−5 %"}.get(defect, "−5 k€")
        rows = [("Trimestre", "Écart"), ("T1", "+5 k€"), ("T2", gap), ("T3", "+10 k€")]
        table = deck.slides[2].shapes.add_table(4, 2, *box).table
        for row, values in zip(table.rows, rows, strict=True):
            for cell, value in zip(row.cells, values, strict=True):
                cell.text = value
    preview = {
        "kind": "slides",
        "total": 4,
        "slides": [{"title": title, "shapes": [{"p": [{"text": title}]}]} for title in titles],
    }
    return {"name": "bilan.pptx", "data": encoded(bench._save(deck)), "preview": preview}


def test_conversion_payload_uses_the_original_synthetic_workbook():
    data = bench.payload("conversion")
    assert data["lang"] == "fr" and data["temporary"] and data["model"] == "bird-35b"
    assert data["messages"] == [{"role": "user", "content": bench.CONVERSION_PROMPT}]
    (source,) = data["made"]
    assert source["name"] == "ventes.xlsx" and source["turn"] == 1
    book = load_workbook(io.BytesIO(base64.b64decode(source["content"])))
    assert list(book["Ventes"].values) == [
        ("Trimestre", "Réalisé (k€)", "Objectif (k€)"),
        ("T1", 105, 100),
        ("T2", 125, 130),
        ("T3", 150, 140),
    ]


@pytest.mark.parametrize(
    "defect,failed",
    [
        ("single", {"dual_series", "chart_values"}),
        ("series", {"chart_values"}),
        ("labels", {"chart_values"}),
        ("quarters", {"chart_values"}),
        ("bullets", {"table", "quarterly_gaps"}),
        ("sign", {"quarterly_gaps"}),
        ("percent", {"quarterly_gaps"}),
        ("totals", {"totals"}),
        ("year", {"no_invented_year"}),
    ],
)
def test_conversion_checks_native_objects_and_data_separately(defect, failed):
    checks = bench.checks("conversion", [conversion_file(defect)])
    assert {name for name, valid in checks.items() if not valid} == failed


def test_conversion_replay_is_opt_in_and_local(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(bench.httpx, "Client", lambda **kw: pytest.fail("unexpected network"))
    path = tmp_path / "synthetic.jsonl"
    rows = [
        {"type": "answer", "files": [conversion_file()]},
        {"type": "usage", "model_id": bench.MODEL},
        {"type": "done"},
    ]
    path.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
    assert bench.main(["--case", "conversion", "--replay", str(path)]) == 0
    report = capsys.readouterr().out
    assert "bilan.pptx" not in report and "Ventes" not in report
    assert list(json.loads(report)["results"]) == ["conversion"]
    rows[0]["files"] = [conversion_file("bullets")]
    path.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
    assert bench.main(["--case", "conversion", "--replay", str(path)]) == 1
    assert json.loads(capsys.readouterr().out)["results"]["conversion"]["error"] == "verification"
    with pytest.raises(SystemExit):
        bench.main(["--replay", str(path)])


def eiffel_file(root, defect=""):
    from birds.canvas.birddeck import Deck
    from birds.harness import deckcode, deckrender

    picture = root / "photo.jpg"
    Image.new("RGB", (480, 640), "green").save(picture)
    photo = {"id": "img1", "file": "photo.jpg", "kind": "web", "credit": "Auteur — CC BY 4.0"}
    (root / "images.json").write_text(json.dumps([photo]))
    deck = Deck("La tour Eiffel", folder=str(root))
    deck.source(1, "Tour Eiffel", "https://example.org/tour")
    deck.cover(image="img1")
    deck.big_number("330 m", "Hauteur avec antenne", title="Le sommet a changé", source=1)
    deck.timeline("Du chantier à l’ouverture", [("1887", "Fondations"), ("1889", "Inauguration")])
    deck.steps("Le montage des pièces", [("Préparer", "Percer les trous"), ("Assembler", "Poser les rivets")])
    if defect == "echo":
        deck.two_columns("Une tour contestée puis plébiscitée", ("Une tour", ["contestée"]), ("puis", ["plébiscitée"]))
    if defect == "address":
        deck.closing("Le rôle de la tour dans la culture", ["Adresse officielle : 5, avenue Anatole-France",
                                                            "Site officiel : https://example.org"])
    raw = (root / deck.save(sources_slide=False)).read_bytes()
    if defect in ("placeholder", "contradiction"):
        pptx = Presentation(io.BytesIO(raw))
        box = pptx.slides[0].shapes.add_textbox(Inches(1), Inches(3), Inches(2), Inches(1))
        box.text = "…" if defect == "placeholder" else "Une seule alerte au lancement\nAucune alerte au lancement."
        raw = bench._save(pptx)
    meta = json.loads((root / "deck.json").read_text())
    shots = []
    for i in range(len(meta["slides"])):
        buf = io.BytesIO()
        Image.new("RGB", (160, 90), (70, i * 40, 100)).save(buf, "JPEG")
        shots.append(buf.getvalue())
    preview = deckrender.preview(meta, shots)
    meta["preview_keys"] = [s["shapes"][0]["img"] for s in preview["slides"]]
    meta["fp"] = deckcode.fingerprint(raw)
    meta["pictures"] = [deckcode.picture_meta(photo, picture.read_bytes())]
    if defect == "stale":
        meta["fp"] = "previous-version"
    elif defect == "preview":
        preview["slides"].reverse()
    elif defect == "credit":
        meta["pictures"][0]["credit"] = "Unrelated photographer"
    elif defect == "photo":
        meta["pictures"][0]["sha"] = "different-bytes"
    elif defect == "sources":
        meta["sources"]["1"]["url"] = "https://example.org/absent"
    elif defect == "titles":
        meta["slides"][1]["title"] = "Introduction"
    elif defect == "variety":
        for slide in meta["slides"][1:]:
            slide["layout"] = "bullets"
    return {"name": "synthetic.pptx", "data": encoded(deckcode.embed(raw, "d.save()", meta)), "preview": preview}


@pytest.mark.parametrize(
    ("defect", "key"),
    [
        ("stale", "native"),
        ("preview", "preview"),
        ("photo", "embedded_photo"),
        ("credit", "visible_credit"),
        ("sources", "sources"),
        ("titles", "specific_titles"),
        ("variety", "variety"),
        ("placeholder", "no_placeholders"),
        ("contradiction", "consistent_counts"),
        ("echo", "substantive_content"),
        ("address", "substantive_content"),
    ],
)
def test_eiffel_does_not_trust_a_file_extension_or_detached_evidence(tmp_path, defect, key):
    assert not bench.checks("eiffel", [eiffel_file(tmp_path, defect)])[key]


@pytest.mark.parametrize(
    "text,valid",
    [
        ("Un seul accident mortel durant la construction\nAucun accident mortel durant la construction", False),
        ("• Pas d’incident à l'ouverture. [2]\n1 incident à l’ouverture", False),
        ("No service outage in 2024.\nOne single service outage in 2024", False),
        ("0 interruption ce mois\nUne interruption ce mois", False),
        ("Aucune alerte en 2025\nUne alerte en 2026", True),
        ("Aucun accident mortel\nUn seul accident sans gravité", True),
        ("Aucune erreur\n0 erreur", True),
        ("Aucune panne\nIl y a un an, une panne", True),
    ],
)
def test_opposite_counts_require_the_same_claim_and_period(text, valid):
    assert bench._consistent_counts(text) is valid


def test_eiffel_replay_uses_an_open_brief_and_never_calls_bird(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(bench.httpx, "Client", lambda **kw: pytest.fail("unexpected network"))
    with pytest.raises(SystemExit):
        bench.main(["--case", "eiffel"])
    data = bench.payload("eiffel")
    assert data["messages"] == [{"role": "user", "content": "Fais une présentation sur la tour Eiffel"}]
    assert data["temporary"] and not data["made"]
    path = tmp_path / "synthetic.jsonl"
    rows = [
        {"type": "answer", "files": [eiffel_file(tmp_path)]},
        {"type": "usage", "model_id": bench.MODEL},
        {"type": "done"},
    ]
    path.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
    assert bench.main(["--case", "eiffel", "--replay", str(path)]) == 0
    report = capsys.readouterr().out
    assert "Auteur" not in report and "example.org" not in report and "synthetic.pptx" not in report
    assert all(json.loads(report)["results"]["eiffel"]["checks"].values())


def _edit_eiffel(root, mutate):
    """Recompute the package fingerprint, retaining the original per-slide evidence."""
    from birds.harness import deckcode

    file = eiffel_file(root)
    raw = base64.b64decode(file["data"])
    code, meta = deckcode.embedded(raw)
    deck = Presentation(io.BytesIO(raw))
    mutate(deck)
    changed = bench._save(deck)
    meta["fp"] = deckcode.fingerprint(changed)
    file["data"] = encoded(deckcode.embed(changed, code, meta))
    out = bench.checks("eiffel", [file])
    assert out["native"] and out["preview"]
    return out


@pytest.mark.parametrize("value,valid", [
    ("33 000 m", False), ("330 cm", False), ("330\u202fmètres", True), ("0,330 km", True), ("33 000 cm", True),
])
def test_eiffel_measures_belong_in_the_visible_slide(tmp_path, value, valid):
    def update(deck):
        next(sh for sh in deck.slides[1].shapes if sh.has_text_frame and sh.text == "330 m").text = value
    result = _edit_eiffel(tmp_path, update)
    assert result["consistent_counts"] is valid
    assert all(result.values()) is valid


def test_eiffel_source_cannot_move_to_an_unrelated_slide(tmp_path):
    def detach(deck):
        notes = deck.slides[1].notes_slide.notes_text_frame
        url = "https://example.org/tour"
        notes.text = notes.text.replace(url, "")
        deck.slides[3].notes_slide.notes_text_frame.text += "\n" + url
    assert not _edit_eiffel(tmp_path, detach)["sources"]


def test_eiffel_titles_cannot_replace_the_body_even_if_notes_survive(tmp_path):
    def empty(deck):
        for slide in list(deck.slides)[2:]:
            for sh in list(slide.shapes):
                if sh.shape_id != slide.shapes.title.shape_id:
                    sh._element.getparent().remove(sh._element)
    assert not _edit_eiffel(tmp_path, empty)["editable"]


@pytest.mark.parametrize("bibliography", [True, False])
def test_eiffel_keeps_diagrams_with_spoken_explanations_and_numbered_sources(tmp_path, monkeypatch, bibliography):
    from birds.canvas.birddeck import Deck

    save = Deck.save

    def append_diagram(deck, **kwargs):
        deck.source(2, "Les piliers", "https://example.org/piliers")
        deck.custom("Une base de quatre piliers", source=2, notes="Montrer les quatre appuis du premier étage.")
        for x in (10, 70):
            for y in (10, 70):
                deck.draw("rect", x, y, 15, 15)
        deck.chart("La tour et sa base", "bar", ["Hauteur", "Largeur"], {"Mesures": [330, 125]},
                   source=[1, 2], unit="m", notes="Distinguer hauteur et largeur.")
        return save(deck, sources_slide=bibliography)

    monkeypatch.setattr(Deck, "save", append_diagram)
    assert all(bench.checks("eiffel", [eiffel_file(tmp_path)]).values())

    def remove_chart(deck):
        for slide in deck.slides:
            for shape in list(slide.shapes):
                if shape.has_chart:
                    shape._element.getparent().remove(shape._element)
    assert not _edit_eiffel(tmp_path, remove_chart)["editable"]
