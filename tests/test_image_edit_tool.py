"""Image editing at the tool boundary. Only synthetic local photos and an in-memory provider."""

from __future__ import annotations

import base64
import io
import json
from contextlib import contextmanager

import pytest
from PIL import Image

from birds.harness import guard
from birds.harness import imagegen as IG
from birds.harness.tools import image
from tests.test_imagegen import KEY, Provider, ctx, fal_answer, jpeg


def photo(width=90, height=160):
    return "data:image/jpeg;base64," + base64.b64encode(jpeg(width, height)).decode("ascii")


@contextmanager
def caller(*sources, edit=True, limit=1):
    token = IG.begin(IG.Caller("test-editor", limit, references=sources, edit_requested=edit))
    try:
        yield
    finally:
        IG.end(token)


@pytest.fixture
def provider(monkeypatch):
    monkeypatch.setattr(guard, "resolve", lambda h: ["93.184.216.34"])
    monkeypatch.setattr(IG, "active", lambda: IG.BUILTIN)
    monkeypatch.setenv("HF_TOKEN", KEY)
    monkeypatch.setattr(IG, "QUOTA", IG.Quota())
    return Provider(fal_answer())


@pytest.mark.parametrize(("lang", "expected"), [("fr", "Retoucher"), ("en", "click Edit")])
def test_received_but_ambiguous_photo_never_prompts_reupload(tmp_path, provider, lang, expected):
    token = IG.begin(IG.Caller("fixture", 1, upload_present=True))
    try:
        with pytest.raises(IG.ImageError, match=expected):
            image.generate_image({"prompt": "Move them to a cafe", "edit": "change"}, ctx(tmp_path, provider, lang))
        assert not provider.seen
    finally:
        IG.end(token)


@pytest.mark.parametrize(("lang", "request_text", "prompt"), [
    ("fr", "Transforme-moi en personnage de BD", "Keep my expression, outfit and pose. Use a cartoon style."),
    ("en", "Redo this poster in English", "Replace “Soleil” with “Sun”. Preserve the layout and all other text."),
])
def test_authorised_photo_beats_previous_picture_even_if_model_omits_edit(tmp_path, provider, lang, request_text, prompt):
    c = ctx(tmp_path, provider, lang)
    image.generate_image({"prompt": "A square oil painting of a star"}, c)
    first_id = c.step_info["widget"]["id"]
    c.request = request_text
    source = photo()
    with caller(source):
        note = image.generate_image({"prompt": prompt}, c)
        assert source not in repr(IG.caller())
        assert source not in note + json.dumps(c.step_info)
        assert "data:image" not in note + json.dumps(c.step_info)
        assert provider.body()["prompt"] == prompt
        assert len(provider.body()["image_urls"]) == 1
        card = c.step_info["widget"]
        assert card["aspect"] == "tall" and card["source"]["model"] == IG.edit_endpoint(IG.BUILTIN).model_label
        assert card["id"] != first_id and card["version"] == 1 and not card["history"]
        assert card["left"] == 0 and b"data:image" not in (tmp_path / c.files[-1]).read_bytes()
        image.generate_image({"prompt": prompt, "edit": "change"}, c)
        assert c.step_info["widget"]["state"] == "quota" and len(provider.seen) == 2


def test_select_previous_pixels_without_text_metadata_or_other_files(tmp_path, provider):
    c = ctx(tmp_path, provider)
    image.generate_image({"prompt": "Project-Cobalt, an illustration of the sea", "aspect": "wide"}, c)
    first = c.step_info["widget"]
    with caller():
        image.generate_image({"prompt": "Add the sun to the horizon"}, c)
    pic = base64.b64decode(provider.body()["image_urls"][0].split(",", 1)[1])
    assert pic.startswith(b"\xff\xd8") and b"Project-Cobalt" not in pic
    assert "Project-Cobalt" not in provider.body()["prompt"]
    card = c.step_info["widget"]
    assert card["version"] == 2 and card["id"] == first["id"] and card["aspect"] == "wide"
    with caller(photo(), edit=False, limit=2):
        image.generate_image({"prompt": "A new picture of a country house", "edit": "new"}, c)
    assert "image_urls" not in provider.body() and c.step_info["widget"]["id"] != first["id"]


@pytest.mark.parametrize("bad", [
    "https://example.com/image.jpg", "file:///tmp/picture.png", "data:application/pdf;base64,JVBERg==",
    "data:image/png;base64,JVBERg==", "data:image/jpeg;base64,not_an_image",
])
def test_invalid_deferred_source_is_never_replaced_by_an_older_picture(tmp_path, provider, bad):
    c = ctx(tmp_path, provider)
    image.generate_image({"prompt": "A starry night"}, c)
    with caller(bad), pytest.raises(IG.ImageError) as err:
        image.generate_image({"prompt": "Turn this into a drawing"}, c)
    assert err.value.code == "bad_reference" and bad not in str(err.value)
    assert len(provider.seen) == 1 and len(c.files) == 1


@pytest.mark.parametrize("path", ["outside", "turn", "root", "file", "hardlink", "renamed", "document", "output"])
def test_previous_source_cannot_escape_the_workspace_or_borrow_another_file(tmp_path, provider, path):
    other = tmp_path / "other"
    c = ctx(other, provider)
    image.generate_image({"prompt": "A starry night"}, c)
    src = other / c.files[0]
    root = tmp_path / "here"
    root.mkdir()
    d = root / ".bird_made" / "0003"
    c = ctx(root, provider)
    if path == "outside":
        c.files.extend([f"../other/bird_out/{src.name}", str(src)])
    elif path == "turn":
        d.parent.mkdir()
        d.symlink_to(src.parent, target_is_directory=True)
    elif path == "root":
        prior = other / "0003"
        prior.mkdir()
        (prior / src.name).write_bytes(src.read_bytes())
        d.parent.symlink_to(other, target_is_directory=True)
    elif path == "output":
        (root / "bird_out").symlink_to(src.parent, target_is_directory=True)
        c.files.append(f"bird_out/{src.name}")
    elif path == "document":
        (root / src.name).write_bytes(src.read_bytes())
        c.files.append(src.name)
    else:
        d.mkdir(parents=True)
        if path == "file":
            (d / src.name).symlink_to(src)
        elif path == "hardlink":
            (d / src.name).hardlink_to(src)
        else:
            (d / src.name.replace("-v1", "-v2")).write_bytes(src.read_bytes())
    with caller(), pytest.raises(IG.ImageError) as err:
        image.generate_image({"prompt": "Add a lighthouse", "edit": "change"}, c)
    assert err.value.code == "bad_reference" and len(provider.seen) == 1


def test_unsupported_editor_never_falls_back_to_generation(tmp_path, provider, monkeypatch):
    monkeypatch.setattr(IG, "edit_endpoint", lambda ep: None)
    with caller(photo()), pytest.raises(IG.ImageError) as err:
        image.generate_image({"prompt": "Make this a cartoon"}, ctx(tmp_path, provider))
    assert err.value.code == "edit_unsupported" and not provider.seen


def test_refusal_precedes_edit_and_filtered_edits_restore_quota(tmp_path, provider):
    c = ctx(tmp_path, provider)
    provider.plan = [fal_answer(nsfw=True), fal_answer()]
    with caller(photo()):
        image.generate_image({"prompt": "Nudity"}, c)
        assert c.step_info["refused"] == "sexual" and not provider.seen
        image.generate_image({"prompt": "Add a hat"}, c)
        assert c.step_info["refused"] == "provider" and not c.files
        image.generate_image({"prompt": "Add a blue sky"}, c)
        assert c.step_info["widget"]["left"] == 0 and len(c.files) == 1


def test_model_cannot_authorise_sending_an_earlier_picture(tmp_path, provider, monkeypatch):
    c = ctx(tmp_path, provider)
    c.request = "Summarise the attached PDF"
    monkeypatch.setattr(image, "previous", lambda c: pytest.fail("unexpected search for a historic image"))
    with caller(edit=False), pytest.raises(IG.ImageError) as err:
        image.generate_image({"prompt": "Make this a poster", "edit": "change"}, c)
    assert err.value.code == "bad_reference" and not provider.seen


def test_mobile_rotation_and_multiple_formats_preserve_reference_order(tmp_path, provider):
    refs = []
    for kind, size in (("JPEG", (160, 90)), ("PNG", (90, 90)), ("WEBP", (54, 72))):
        buf = io.BytesIO()
        exif = Image.Exif()
        if kind == "JPEG":
            exif[274] = 6  # landscape sensor, phone held upright
        Image.new("RGB", size).save(buf, kind, exif=exif)
        refs.append(f"data:image/{kind.lower()};base64," + base64.b64encode(buf.getvalue()).decode("ascii"))
    c = ctx(tmp_path, provider)
    with caller(*refs):
        image.generate_image({"prompt": "Make the first photo look like the other two", "edit": "change"}, c)
    assert c.step_info["widget"]["aspect"] == "tall"
    sizes = []
    for uri in provider.body()["image_urls"]:
        with Image.open(io.BytesIO(base64.b64decode(uri.split(",", 1)[1]))) as im:
            sizes.append(im.size)
    assert sizes == [(90, 160), (90, 90), (54, 72)]


def test_output_links_never_redirect_delivery_or_charge_for_a_failed_save(tmp_path, provider):
    c = ctx(tmp_path, provider)
    other = tmp_path / "elsewhere"
    other.mkdir()
    out = tmp_path / "bird_out"
    out.symlink_to(other, target_is_directory=True)
    with caller(photo()):
        with pytest.raises(IG.ImageError):
            image.generate_image({"prompt": "Add a hat"}, c)
        assert not c.files and not list(other.iterdir())
        out.unlink()
        image.generate_image({"prompt": "Add a blue hat"}, c)
        assert c.step_info["widget"]["state"] == "ok" and c.step_info["widget"]["left"] == 0


def test_missing_selected_generation_never_falls_back_to_another_picture(tmp_path, provider):
    from birds.web import images_web
    from birds.web.backends import ChatRequest
    from birds.web.made import write

    c = ctx(tmp_path, provider)
    image.generate_image({"prompt": "Orange sunset"}, c)
    card = c.step_info["widget"]
    older = {"name": card["file"], "turn": 1, "content": base64.b64encode((tmp_path / c.files[0]).read_bytes()).decode()}
    # A missing entry can result from validation while restoring browser files.
    selected = {"name": "bird-image-87654321-v1.jpg", "turn": 2, "content": "not-base-64"}
    request = ChatRequest([], made=[selected, older])
    actor = images_web.for_turn(IG.Caller("editor", 1), request, "Retouche cette image. Ajoute un chapeau.")
    assert actor.edit_requested
    other = tmp_path / "next-turn"
    write(other, request.made)
    token = IG.begin(actor)
    try:
        with pytest.raises(IG.ImageError) as err:
            image.generate_image({"prompt": "Add a hat"}, ctx(other, provider))
        assert err.value.code == "bad_reference"
    finally:
        IG.end(token)
    assert len(provider.seen) == 1


@pytest.mark.parametrize(("lang", "words"), [
    ("fr", "Reprends la version 1 et ajoute des lunettes"),
    ("en", "Go back to v1 and change the background"),
    ("fr", "Retouche cette image. Ajoute des nuages."),
    ("en", "Edit this image. Add some clouds."),
])
def test_missing_latest_series_in_full_chat_never_edits_a_different_picture(tmp_path, provider, lang, words):
    from birds.harness.history import memo
    from birds.web import images_web
    from birds.web.backends import ChatRequest
    from birds.web.made import write

    c = ctx(tmp_path, provider, lang)
    image.generate_image({"prompt": "Orange sunset"}, c)
    first = c.step_info["widget"]["file"]
    older = {"name": first, "turn": 1, "content": base64.b64encode((tmp_path / c.files[0]).read_bytes()).decode()}
    # The user can see two series. Only the older JPEG still fits in the browser's return payload.
    latest = "bird-image-87654321-v2.jpg"

    def reply(name):
        return {"role": "assistant", "content": "OK", "memo": memo(lang, [], [], [name], None)}

    history = [{"role": "user", "content": "A"}, reply(first), {"role": "user", "content": "B"},
               reply(latest), {"role": "user", "content": words}]
    request = ChatRequest(history, made=[older])
    workspace = tmp_path / "next-turn"
    write(workspace, request.made)
    actor = images_web.for_turn(IG.Caller("editor", 1), request, words)
    token = IG.begin(actor)
    try:
        # A missing or incorrect edit flag cannot trigger paid text-only generation either.
        for extra in ({}, {"edit": "new"}, {"edit": "change"}):
            with pytest.raises(IG.ImageError, match="Retoucher" if lang == "fr" else "click Edit") as err:
                image.generate_image({"prompt": "Add the requested detail", **extra}, ctx(workspace, provider, lang))
            assert err.value.code == "bad_reference"
        assert not actor.edit_requested and not actor.references and not actor.edit_source
        assert len(provider.seen) == 1
        assert IG.QUOTA.take(actor)[0]
    finally:
        IG.end(token)
