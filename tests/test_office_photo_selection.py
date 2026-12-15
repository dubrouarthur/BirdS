"""One credited image per subject. Public sources, model and all network requests are fixture data."""
import io
import re
import shutil
from types import SimpleNamespace
from urllib.parse import unquote

import pytest
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from birds.harness import deckcode
from birds.harness import office_media as om
from birds.harness.agent import TOOLS
from tests.test_agent_first import agent_for, call
from tests.test_deckcode import _ctx, _Run, cfg  # noqa: F401
from tests.test_deckcode_gate import _jpeg
from tests.test_native_office_routing import RUNNER

BASE = "https://upload.wikimedia.org/wikipedia/commons/thumb/a/ab/"
PAGE = "https://commons.wikimedia.org/wiki/File:"
REQUEST = "Fais une présentation sur la tour Eiffel à Paris."


def photo(title):
    return om.Media("fixture", "web", title=title, source=PAGE + title.replace(" ", "_") + ".jpg",
                    credit="Atelier — CC BY 4.0 — Wikimedia Commons", licence="CC BY 4.0")


def script(title="La tour Eiffel", cover=""):
    return ('from birddeck import Deck\n' + f'd = Deck("{title}")\nd.cover({cover})\n'
            'd.bullets("Repères", ["Observer la structure.", "Lire les détails."])\nd.save()')


@pytest.mark.parametrize("title,photos,expected", [
    ("La tour Eiffel", ["Paris"], ""),
    ("La tour Eiffel", ["Tour de France"], ""),
    ("La tour Eiffel à Paris", ["Paris", "Tour Eiffel"], "img2"),
    ("La tour Eiffel à Paris", ["Tour Eiffel", "Paris"], "img1"),
    ("La tour Eiffel", ["Gustave Eiffel", "Tour Eiffel"], "img2"),
    ("Le château de Blois", ["Chateau de Blois"], "img1"),
    ("Apollo 11", ["Apollo 12"], ""),
    ("Paris et Rome", ["Paris", "Rome"], ""),
    ("Paris", ["Paris"], "img1"),
])
def test_cover_photo_is_specific_and_the_verified_list_keeps_its_order(title, photos, expected):
    ctx = SimpleNamespace(office_photos=[photo(s) for s in photos], request=REQUEST)
    code = deckcode.finish_draft(ctx, script(title))
    assert code == script(title, f'image="{expected}"' if expected else "")
    assert [m.title for m in ctx.office_photos] == photos
    assert deckcode.finish_draft(ctx, code) == code


def test_a_chosen_picture_or_a_body_photo_is_not_duplicated():
    ctx = SimpleNamespace(office_photos=[photo("Paris"), photo("Tour Eiffel")], request=REQUEST)
    for code in (script(cover='image="img1"'), script(cover='image=None'),
                 script().replace('d.save()', 'd.image_text("Le fer", "img2", text="Détail")\nd.save()')):
        assert deckcode.finish_draft(ctx, code) == code


def test_agent_hints_only_the_photo_of_the_current_entry(monkeypatch, tmp_path):
    def lookup(args, ctx):
        m = photo(args["name"])
        if m.title != "Seine":
            ctx.office_photos = [*getattr(ctx, "office_photos", []), m]
        ctx.step_info = {"widget": {"type": "entity", "title": m.title, "image": {"page": m.source}}, "found": 1}
        return "Fiche de test."

    monkeypatch.setitem(TOOLS, "lookup_entity", lookup)
    monkeypatch.setattr(deckcode, "run", lambda *args: "Built: test.pptx")
    agent, llm = agent_for([call("lookup_entity", name=n) for n in ("Paris", "Tour Eiffel", "Seine")] +
                           [call("make_deck", code=script()), "Voici le fichier."], tmp_path, **RUNNER)
    agent.run(REQUEST, lang="fr")
    results = [m["content"] for m in llm.prompts[-1]["messages"] if m["role"] == "tool" and "Fiche de test" in m["content"]]
    assert [re.findall(r'd.cover\(image="(img\d)"\)', r) for r in results] == [["img1"], ["img2"], []]


class Commons:
    def __init__(self, substitute="", licence="CC BY-SA 4.0"):
        self.substitute, self.licence = substitute, licence
        self.lookups, self.downloads = [], []

    def json(self, url):
        name = unquote(url).split("File:")[-1]
        self.lookups.append(name)
        data = {"thumburl": candidate(self.substitute or name)["src"], "descriptionurl": PAGE + name,
                "extmetadata": {"Artist": {"value": "Atelier"}, "LicenseShortName": {"value": self.licence}}}
        return {"query": {"pages": [{"imageinfo": [data]}]}}

    def image(self, src):
        self.downloads.append(src)
        stream = io.BytesIO()
        Image.new("RGB", (640, 480), "#9da366").save(stream, "JPEG")
        return stream.getvalue()


def candidate(name, title=""):
    return {"src": f"{BASE}{name}/960px-{name}", "title": title or name[:-4].replace("_", " ")}


def test_specific_file_beats_generic_article_and_an_early_namesake_without_extra_lookups():
    fetch = Commons()
    candidates = [candidate("Gustave_Eiffel.jpg"), candidate("Tour_de_France.jpg"), candidate("Paris.jpg"),
                  candidate("Portrait.jpg", "Paris — la Tour Eiffel"), candidate("Tour_Eiffel_Paris.jpg")]
    [picked] = om.web_images(candidates, fetch, REQUEST, limit=1)
    assert fetch.lookups == ["Tour_Eiffel_Paris.jpg"] and len(fetch.downloads) == 1
    assert picked.source == PAGE + "Tour_Eiffel_Paris.jpg" and "CC BY-SA" in picked.credit


@pytest.mark.parametrize("title", ["Gustave_Eiffel.jpg", "Tour_de_France.jpg", "Presentation.jpg"])
def test_a_name_fragment_or_format_word_does_not_authorise_a_download(title):
    fetch = Commons()
    assert not om.web_images([candidate(title)], fetch, "Fais une présentation sur la tour Eiffel")
    assert not fetch.lookups and not fetch.downloads


def test_a_different_file_or_a_restricted_licence_is_never_downloaded():
    for fetch in (Commons("Other.jpg"), Commons(licence="CC BY-NC"), Commons(licence="CC BY-ND")):
        assert not om.web_images([candidate("Brooklyn_Bridge.jpg")], fetch, "Brooklyn Bridge")
        assert not fetch.downloads


def test_a_commons_thumbnail_already_resolved_by_the_entity_is_never_fetched_twice(monkeypatch, tmp_path):
    fetch = Commons()
    monkeypatch.setattr(om, "Fetcher", lambda *args: fetch)
    m = photo("Tour Eiffel")
    m.data = _jpeg((140, 180, 90))
    ctx = SimpleNamespace(office_photos=[m], request=REQUEST, images=[candidate("Tour_Eiffel.jpg")],
                          workspace=tmp_path, config=object(), http=object())
    assert deckcode._media(ctx) == [m]
    assert not fetch.lookups and not fetch.downloads


@pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice required")
def test_second_picture_stays_on_the_cover_after_reopening_and_editing(cfg, tmp_path):  # noqa: F811
    city, tower = photo("Paris"), photo("Tour Eiffel")
    for item, rgb in [(city, (20, 200, 80)), (tower, (84, 100, 230))]:
        item.data, item.w, item.h = _jpeg(rgb), 640, 400
    ctx = _ctx(cfg, tmp_path, "Fais 3 diapositives sur la tour Eiffel à Paris.")
    ctx.office_photos = [city, tower]
    code = script().replace("d.save()", 'd.two_columns("Deux regards", ("Du quai", ["Le fer."]), '
                            '("Du pont", ["La silhouette."]))\nd.save(sources_slide=False)')
    deckcode.run(None, {"code": code}, _Run(), ctx)
    first = tmp_path / ctx.files[0]
    edit = _ctx(cfg, tmp_path, "Change le titre de la diapo 2 en Étapes")
    edit.office_photos = [city]
    deckcode.run(None, {"path": first.name, "replace": [{"old": "Repères", "new": "Étapes"}]}, _Run(), edit)
    for result in (ctx, edit):
        data = (tmp_path / result.files[0]).read_bytes()
        source, manifest = deckcode.embedded(data)
        assert not manifest["defects"]
        assert result.step_info["deck"]["rendered"], getattr(result, "_deck_render_error", "missing slide images")
        assert 'image="img2"' in source and [p["id"] for p in manifest["pictures"]] == ["img2"]
        assert manifest["pictures"][0]["credit"] == tower.credit
        cover = Presentation(io.BytesIO(data)).slides[0]
        assert [s.image.blob for s in cover.shapes if s.shape_type == MSO_SHAPE_TYPE.PICTURE] == [tower.data]
    assert edit.step_info["deck"]["changed_slides"] == [2]


def test_a_parent_article_cannot_turn_a_portrait_into_a_photo_of_a_landmark():
    fetch = Commons()
    assert not om.web_images([candidate("Gustave_Eiffel.jpg", "La tour Eiffel")], fetch, "La tour Eiffel")
    assert not fetch.lookups


def test_a_translated_filename_and_a_duplicate_thumbnail_keep_one_complete_credit():
    fetch = Commons()
    candidates = [candidate("Eiffel%20Tower.jpg"), candidate("Eiffel_Tower.jpg")]
    [image] = om.web_images(candidates, fetch, "Tour Eiffel")
    assert fetch.lookups == ["Eiffel_Tower.jpg"] and len(fetch.downloads) == 1
    assert image.credit == "Atelier — CC BY-SA 4.0 — Wikimedia Commons"
