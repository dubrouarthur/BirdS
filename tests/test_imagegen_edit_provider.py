"""Image editing from synthetic pixels. No model or external image host is contacted."""

from __future__ import annotations

import base64
import io
import json
from dataclasses import replace
from email import policy
from email.parser import BytesParser

import httpx
import pytest
from PIL import Image, PngImagePlugin

from birds.harness import guard
from birds.harness import imagegen as IG
from birds.harness.config import Config

ASK = IG.Ask("Change the background to blue", 1216, 832, negative="blur", seed=0, steps=20)
EDIT_URL = "https://router.huggingface.co/fal-ai/fal-ai/qwen-image-edit-plus"
SECRET = "PRIVATE_REFERENCE_MARKER"


def uri(fmt="PNG", size=(88, 52), *, orientation=None, color="red"):
    buf = io.BytesIO()
    image = Image.new("RGB", size, color)
    options = {}
    if fmt == "PNG":
        info = PngImagePlugin.PngInfo()
        info.add_text("author", SECRET)
        options["pnginfo"] = info
    if orientation:
        exif = Image.Exif()
        exif[274] = orientation
        exif[270] = SECRET
        options["exif"] = exif
    image.save(buf, fmt, **options)
    return "data:image/" + fmt.lower() + ";base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def pixels(src):
    return base64.b64decode(src.split(",", 1)[1])


@pytest.fixture
def config(monkeypatch, tmp_path):
    monkeypatch.setattr(guard, "resolve", lambda _: ["93.184.216.34"])
    monkeypatch.setenv("BIRD_IMAGE_TEST", "fake-test-key")
    monkeypatch.setenv("HF_TOKEN", "unused-fake-key")
    return Config(workspace=tmp_path, audit_file=None, pin_dns=False)


def test_edit_uses_actual_conditioning_on_same_gateway_with_clean_oriented_pixels(config):
    ep = replace(IG.BUILTIN, key_env="BIRD_IMAGE_TEST")
    editor = IG.edit_endpoint(ep)
    assert editor.model == "Qwen/Qwen-Image-Edit-2511" and editor.provider == "fal-ai"
    assert (editor.key_env, editor.base_url) == (ep.key_env, ep.base_url)
    assert editor.label == editor.model_label == "Bird Image" and IG.edit_endpoint(editor) == editor
    refs = [uri("JPEG", orientation=6), uri("PNG", color="green"), uri("WEBP", color="blue")]
    assert IG.validate_references(refs) == (52, 88)
    assert IG.validate_references([refs[1]]) == (88, 52)
    sent = []
    output = uri("JPEG", color="yellow")

    def serve(request):
        sent.append(request)
        assert request.method == "POST" and str(request.url) == EDIT_URL
        assert request.headers["authorization"] == "Bearer fake-test-key"
        body = json.loads(request.content)
        assert body["sync_mode"] is True and body["enable_safety_checker"] is True
        assert body["num_images"] == 1 and body["output_format"] == "jpeg"
        assert body["prompt"] == ASK.prompt and body["negative_prompt"] == ASK.negative
        assert body["image_size"] == {"width": 1216, "height": 832}
        assert body["seed"] == 0 and body["num_inference_steps"] == 20
        assert len(body["image_urls"]) == 3
        for index, src in enumerate(body["image_urls"]):
            assert src.startswith("data:image/jpeg;base64,")
            raw = pixels(src)
            assert SECRET.encode() not in raw and raw != pixels(refs[index])
            with Image.open(io.BytesIO(raw)) as im:
                assert not im.getexif() and im.format == "JPEG"
                assert im.size == ((52, 88) if index == 0 else (88, 52))
                rgb = im.getpixel((1, 1))
                assert max(range(3), key=rgb.__getitem__) == index
        return httpx.Response(200, json={"images": [{"url": output}], "seed": 17, "has_nsfw_concepts": [False]})

    with httpx.Client(transport=httpx.MockTransport(serve)) as client:
        made = IG.generate(ep, ASK, client, config, references=refs)
    assert made.provider == "fal-ai" and made.seed == 17 and made.raw == pixels(output)
    assert len(sent) == 1
    caller = IG.Caller("fixture", 1, references=tuple(refs), edit_requested=True)
    assert "base64" not in repr(caller) and caller == replace(caller, references=())


def test_prior_bird_prompt_and_xmp_are_removed_and_long_images_are_scaled(config):
    raw, _, _ = IG.encode(pixels(uri("JPEG", (2000, 1100))), {"bird": IG.META_VERSION, "prompt": SECRET})
    src = "data:image/jpeg;base64," + base64.b64encode(raw).decode()
    assert SECRET.encode() in raw

    def serve(request):
        data = pixels(json.loads(request.content)["image_urls"][0])
        assert SECRET.encode() not in data and b"xmpmeta" not in data
        assert len(data) <= IG.MAX_REFERENCE_UPLOAD
        with Image.open(io.BytesIO(data)) as im:
            assert max(im.size) <= 1536
        return httpx.Response(200, json={"images": [{"url": uri("JPEG")}]})

    with httpx.Client(transport=httpx.MockTransport(serve)) as client:
        IG.generate(IG.edit_endpoint(IG.BUILTIN), ASK, client, config, references=(src,))


def test_invalid_or_remote_sources_never_reach_a_network_or_an_error_message(config, monkeypatch):
    def no_network(*a, **k):
        pytest.fail("unexpected network operation")

    monkeypatch.setattr(guard, "resolve", no_network)
    data = uri()
    bad = [
        [],
        [data] * 4,
        "not-a-list",
        ["https://external.invalid/" + SECRET],
        ["file:///tmp/image"],
        [data, "data:image/svg+xml;base64,PHN2Zy8+"],
        [data.replace("image/png", "image/jpeg")],
        ["data:image/png;base64," + SECRET],
        [uri(size=(8, 8))],
        [None],
    ]
    with httpx.Client(transport=httpx.MockTransport(no_network)) as client:
        with pytest.raises(IG.ImageError) as err:
            IG.generate(IG.edit_endpoint(IG.BUILTIN), ASK, client, config)
        assert err.value.code == "bad_reference"
        for refs in bad:
            with pytest.raises(IG.ImageError) as err:
                IG.generate(IG.BUILTIN, ASK, client, config, references=refs)
            assert err.value.code == "bad_reference" and SECRET not in str(err.value)
            with pytest.raises(IG.ImageError):
                IG.validate_references(refs)
        monkeypatch.setattr(IG, "MAX_REFERENCES_BYTES", len(pixels(data)))
        with pytest.raises(IG.ImageError):
            IG.validate_references([data, data])
        monkeypatch.setattr(IG, "MAX_REFERENCE_BYTES", 12)
        with pytest.raises(IG.ImageError):
            IG.validate_references([data])


def test_unsupported_editor_never_falls_back_to_prompt_or_leaks_a_key(config):
    assert IG.edit_endpoint(None) is None
    with httpx.Client(transport=httpx.MockTransport(lambda _: pytest.fail("unexpected request"))) as client:
        for updates in (
            {"enabled": False},
            {"provider": "hf-inference"},
            {"provider": "other"},
            {"kind": "hf_endpoint"},
            {"model": "Other/Generator"},
            {"base_url": "https://other.invalid"},
            {"kind": "openai_images", "base_url": "https://other.invalid", "model": "gpt-image-1"},
        ):
            ep = replace(IG.BUILTIN, **updates)
            assert IG.edit_endpoint(ep) is None
            with pytest.raises(IG.ImageError) as err:
                IG.generate(ep, ASK, client, config, references=[uri()])
            assert err.value.code == "edit_unsupported"


@pytest.mark.parametrize(
    ("status", "result", "code"),
    [
        (200, {"images": [{"url": "https://cdn.invalid/output.jpg"}]}, "bad_answer"),
        (200, {"images": [{"url": "https://cdn.invalid/output.jpg"}], "has_nsfw_concepts": [True]}, "filtered"),
        (307, {}, "bad_answer"),
        (422, {"error": "content policy violation"}, "filtered"),
        (503, {"error": SECRET}, "down"),
    ],
)
def test_inline_only_no_redirect_no_repeat_upload_on_failure(config, status, result, code):
    calls = []

    def serve(request):
        calls.append(str(request.url))
        return httpx.Response(status, json=result, headers={"Location": "https://unrelated.invalid/path"})

    with httpx.Client(transport=httpx.MockTransport(serve), follow_redirects=True) as client:
        with pytest.raises(IG.ImageError) as err:
            IG.generate(IG.BUILTIN, ASK, client, config, references=[uri()])
    assert err.value.code == code and calls == [EDIT_URL] and SECRET not in str(err.value)


@pytest.mark.parametrize("suffix", ["", "/images/generations", "/images/edits"])
def test_openai_compatible_editor_receives_multipart_at_its_own_endpoint(config, suffix):
    ep = IG.Endpoint(
        "fixture", "Test", "openai_images", "https://images.invalid/v1" + suffix, "gpt-image-1", "BIRD_IMAGE_TEST"
    )
    assert IG.edit_endpoint(ep) == ep
    out = uri("JPEG")

    def serve(request):
        assert str(request.url) == "https://images.invalid/v1/images/edits"
        assert request.headers["authorization"] == "Bearer fake-test-key"
        boundary = request.headers["content-type"]
        assert boundary.startswith("multipart/form-data; boundary=")
        message = BytesParser(policy=policy.default).parsebytes(
            b"Content-Type: " + boundary.encode() + b"\r\n\r\n" + request.content
        )
        fields, images = {}, []
        for part in message.iter_parts():
            name = part.get_param("name", header="content-disposition")
            if name == "image[]":
                assert part.get_content_type() == "image/jpeg"
                images.append(part.get_payload(decode=True))
            else:
                fields[name] = part.get_content()
        assert fields == {"prompt": ASK.prompt, "model": "gpt-image-1", "n": "1", "size": "1536x1024"}
        assert len(images) == 2 and all(SECRET.encode() not in image for image in images)
        return httpx.Response(200, json={"data": [{"b64_json": out.split(",")[1]}]})

    with httpx.Client(transport=httpx.MockTransport(serve)) as client:
        made = IG.generate(ep, ASK, client, config, references=[uri(), uri("JPEG", orientation=8)])
    assert made.provider == "openai" and made.raw == pixels(out)
