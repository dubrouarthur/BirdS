"""Image generation (docs/IMAGES.md): the provider layer against a fake provider (the three kinds of endpoint, the
retry on a cold provider, typed errors, the egress guard), the picture's metadata, the tool (card, versions, refusals,
the day's allowance), the catalogue entry, the card as it reaches the page, and the card's JS unit tests."""

from __future__ import annotations

import base64
import io
import json
import os
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

import birds.harness.tools.image as T
from birds.harness import Context, catalog, guard, router, toolerrors
from birds.harness import imagegen as IG
from birds.harness.config import Config
from birds.harness.tools import TOOLS
from birds.image_schemas import ASPECTS, IMAGE_SCHEMAS, IMAGE_TEXT
from birds.tools import PRODUCT_TOOL_NAMES
from birds.web import images_web
from birds.web import widgets as W

ROOT = Path(__file__).resolve().parents[1]
KEY = "hf_test_placeholder"


def jpeg(w: int = 64, h: int = 64, color=(200, 120, 40)) -> bytes:
    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (w, h), color).save(out, "JPEG")
    return out.getvalue()


def fal_answer(seed: int = 7, nsfw: bool = False, **kw) -> dict:
    uri = "data:image/jpeg;base64," + base64.b64encode(jpeg(**kw)).decode()
    return {"images": [{"url": uri, "width": 64, "height": 64, "content_type": "image/jpeg"}], "seed": seed,
            "has_nsfw_concepts": [nsfw], "timings": {"inference": 1.0}}  # fmt: skip


class Provider(httpx.BaseTransport):
    """A fake image provider: ``plan`` is a list of answers (a Response factory or an exception), one per call."""

    def __init__(self, *plan):
        self.plan, self.seen = list(plan), []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request)
        step = self.plan.pop(0) if len(self.plan) > 1 else self.plan[0]
        if isinstance(step, Exception):
            raise step
        if callable(step):
            step = step(request)
        if isinstance(step, httpx.Response):
            return step
        return httpx.Response(200, json=step, request=request)

    def body(self, i: int = -1) -> dict:
        return json.loads(self.seen[i].content)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for k in [k for k in os.environ if k.startswith("BIRD_IMAGE")]:
        monkeypatch.delenv(k)
    monkeypatch.setenv("HF_TOKEN", KEY)
    monkeypatch.setattr(guard, "resolve", lambda h: ["93.184.216.34"])
    monkeypatch.setattr(IG, "sleep", lambda s: None)
    monkeypatch.setattr(IG, "_SOURCE", [None])
    held = IG.QUOTA
    IG.install_quota(IG.Quota())
    yield
    IG.install_quota(held)


def cfg(tmp_path) -> Config:
    return Config(workspace=tmp_path, audit_file=None, pin_dns=False)


def ctx(tmp_path, provider: Provider, lang: str = "fr") -> Context:
    c = Context(config=cfg(tmp_path), http=httpx.Client(transport=provider, follow_redirects=False), lang=lang)
    c.request = c.message = ""
    return c


ASK = IG.Ask(prompt="a red fox in the snow", width=1024, height=1024, negative="blurry", seed=42, steps=20)


# ---------------------------------------------------------------- the provider contract


def test_default_endpoint_is_the_hugging_face_router_with_qwen_image_and_the_key_comes_from_the_environment():
    rows, source = IG.endpoints()
    assert source == "default" and [e.id for e in rows] == ["hf-qwen-image"]
    ep = IG.active()
    assert (ep.kind, ep.base_url, ep.model, ep.key_env) == ("hf_providers", "https://router.huggingface.co",
                                                            "Qwen/Qwen-Image-2512", "HF_TOKEN")  # fmt: skip
    assert ep.model_label == ep.label == "birdimage" and ep.license == "Apache-2.0"
    assert "key" not in ep.public() and KEY not in json.dumps(ep.public())


def test_inference_providers_call_is_the_verified_contract(tmp_path):
    p = Provider(fal_answer(seed=42))
    made = IG.generate(IG.BUILTIN, ASK, httpx.Client(transport=p), cfg(tmp_path))
    req = p.seen[0]
    assert str(req.url) == "https://router.huggingface.co/fal-ai/fal-ai/qwen-image-2512" and req.method == "POST"
    assert req.headers["authorization"] == f"Bearer {KEY}"
    body = p.body()
    assert body["prompt"] == ASK.prompt and body["image_size"] == {"width": 1024, "height": 1024}
    assert body["seed"] == 42 and body["negative_prompt"] == "blurry" and body["num_inference_steps"] == 20
    # the picture comes back inside the answer (no second host to allow), and the provider's safety checker is on
    assert body["sync_mode"] is True and body["enable_safety_checker"] is True
    assert made.raw[:2] == b"\xff\xd8" and made.seed == 42 and made.provider == "fal-ai" and made.attempts == 1


def test_openai_compatible_and_dedicated_endpoints(tmp_path, monkeypatch):
    monkeypatch.setenv("BIRD_IMAGE_OAI_KEY", "sk-test")
    oai = IG.clean_endpoint({"id": "oai", "label": "Maison", "kind": "openai_images", "model": "pic-1",
                             "base_url": "https://images.example.org/v1", "key_env": "BIRD_IMAGE_OAI_KEY"})  # fmt: skip
    p = Provider({"data": [{"b64_json": base64.b64encode(jpeg()).decode()}]})
    made = IG.generate(oai, ASK, httpx.Client(transport=p), cfg(tmp_path))
    assert str(p.seen[0].url) == "https://images.example.org/v1/images/generations"
    assert p.seen[0].headers["authorization"] == "Bearer sk-test"
    assert p.body()["model"] == "pic-1" and p.body()["size"] == "1024x1024" and p.body()["response_format"] == "b64_json"
    assert made.provider == "openai" and made.raw[:2] == b"\xff\xd8"

    ded = IG.clean_endpoint({"id": "ded", "label": "Dédié", "kind": "hf_endpoint", "model": "",
                             "base_url": "https://abc.endpoints.huggingface.cloud", "key_env": "HF_TOKEN"})  # fmt: skip
    p = Provider(lambda r: httpx.Response(200, content=jpeg(), headers={"content-type": "image/jpeg"}, request=r))
    made = IG.generate(ded, ASK, httpx.Client(transport=p), cfg(tmp_path))
    assert str(p.seen[0].url) == "https://abc.endpoints.huggingface.cloud"
    assert p.body() == {"inputs": ASK.prompt, "parameters": {"width": 1024, "height": 1024, "seed": 42,
                                                             "negative_prompt": "blurry", "num_inference_steps": 20}}  # fmt: skip
    assert made.provider == "endpoint"


def test_one_retry_on_a_cold_provider_and_none_after_a_timeout_or_a_rate_limit(tmp_path):
    cold = lambda r: httpx.Response(503, json={"error": "loading"}, request=r)  # noqa: E731
    p = Provider(cold, fal_answer())
    made = IG.generate(IG.BUILTIN, ASK, httpx.Client(transport=p), cfg(tmp_path))
    assert made.attempts == 2 and len(p.seen) == 2
    p = Provider(httpx.ConnectError("connection reset by peer"), fal_answer())
    assert IG.generate(IG.BUILTIN, ASK, httpx.Client(transport=p), cfg(tmp_path)).attempts == 2
    for plan, code, calls in (
        ((cold,), "down", 2),  # still cold after the one retry
        ((httpx.ReadTimeout("slow"),), "timeout", 1),  # a paid call is never repeated after a timeout
        ((lambda r: httpx.Response(429, json={}, request=r),), "busy", 1),
        ((lambda r: httpx.Response(401, json={"error": "bad token"}, request=r),), "auth", 1),
        ((lambda r: httpx.Response(422, json={"detail": [{"msg": "x"}]}, request=r),), "refused", 1),
        ((lambda r: httpx.Response(200, content=b"<html>", headers={"content-type": "text/html"}, request=r),),
         "bad_answer", 1),
        (({"images": []},), "bad_answer", 1),
        ((fal_answer(nsfw=True),), "filtered", 1),
    ):  # fmt: skip
        p = Provider(*plan)
        with pytest.raises(IG.ImageError) as e:
            IG.generate(IG.BUILTIN, ASK, httpx.Client(transport=p), cfg(tmp_path))
        assert (e.value.code, len(p.seen)) == (code, calls), (code, str(e.value))
        assert KEY not in str(e.value)


def test_every_failure_reads_as_a_calm_sentence_with_no_invention(tmp_path):
    for plan in ((lambda r: httpx.Response(503, json={}, request=r),), (httpx.ReadTimeout("slow"),),
                 (lambda r: httpx.Response(401, json={}, request=r),)):  # fmt: skip
        with pytest.raises(IG.ImageError) as e:
            IG.generate(IG.BUILTIN, ASK, httpx.Client(transport=Provider(*plan)), cfg(tmp_path))
        step = toolerrors.describe("generate_image", "error", str(e.value), "fr")
        assert step and step["code"] and "HTTP" not in step["summary"] and "génération d'image" in step["summary"].lower()


def test_no_key_no_call(tmp_path, monkeypatch):
    monkeypatch.delenv("HF_TOKEN")
    assert IG.active() is None and not IG.configured()
    p = Provider(fal_answer())
    with pytest.raises(IG.ImageError) as e:
        IG.generate(IG.BUILTIN, ASK, httpx.Client(transport=p), cfg(tmp_path))
    assert e.value.code == "not_configured" and p.seen == []


# ---------------------------------------------------------------- the egress guard and the endpoint entries


def test_endpoint_addresses_follow_the_egress_rules(monkeypatch):
    base = {"id": "x", "label": "X", "kind": "openai_images", "model": "m", "key_env": "BIRD_IMAGE_X"}
    for url, code in (("http://images.example.org/v1", "https_only"), ("https://user:pw@images.example.org", "bad_url"),
                      ("https://images.example.org/v1?key=1", "bad_url"), ("ftp://x", "https_only"), ("", "https_only|bad_url")):  # fmt: skip
        with pytest.raises(ValueError, match=code):
            IG.clean_endpoint({**base, "base_url": url})
    for ip in ("127.0.0.1", "10.0.0.8", "169.254.169.254", "192.168.1.4"):
        monkeypatch.setattr(guard, "resolve", lambda h, ip=ip: [ip])
        with pytest.raises(ValueError, match="url_not_allowed"):
            IG.clean_endpoint({**base, "base_url": "https://images.example.org/v1"})
    monkeypatch.setattr(guard, "resolve", lambda h: (_ for _ in ()).throw(OSError("no dns")))
    with pytest.raises(ValueError, match="cannot_resolve|url_not_allowed"):
        IG.clean_endpoint({**base, "base_url": "https://nowhere.example.org"})


def test_a_private_address_is_refused_again_at_the_call(tmp_path, monkeypatch):
    ep = IG.clean_endpoint({"id": "x", "label": "X", "kind": "openai_images", "model": "m",
                            "base_url": "https://images.example.org/v1", "key_env": "BIRD_IMAGE_X"})  # fmt: skip
    monkeypatch.setenv("BIRD_IMAGE_X", "sk-test-placeholder")
    monkeypatch.setattr(guard, "resolve", lambda h: ["10.0.0.8"])  # the name changed its address since it was saved
    p = Provider(fal_answer())
    with pytest.raises((guard.Blocked, IG.ImageError)):
        IG.generate(ep, ASK, httpx.Client(transport=p), cfg(tmp_path))
    assert p.seen == []


def test_an_entry_never_carries_a_key_and_names_only_an_allowed_variable():
    base = {"id": "x", "label": "X", "kind": "hf_providers", "model": "a/b", "key_env": "HF_TOKEN"}
    assert IG.clean_endpoint(base, resolve=False).base_url == "https://router.huggingface.co"
    for extra in ({"key": "hf_x"}, {"token": "x"}, {"api_key": "x"}, {"headers": {}}):
        with pytest.raises(ValueError, match="unknown_field"):
            IG.clean_endpoint({**base, **extra}, resolve=False)
    for name in ("PATH", "BIRD_SIGNING_SECRET", "SUPABASE_SECRET_KEY", "bird_image_x", "HF_TOKEN2", ""):
        with pytest.raises(ValueError, match="bad_key_env"):
            IG.clean_endpoint({**base, "key_env": name}, resolve=False)
    for patch, code in (({"id": "Bad id"}, "bad_id"), ({"kind": "other"}, "bad_kind"), ({"label": ""}, "bad_label"),
                        ({"model": "a b"}, "bad_model"), ({"steps": 500}, "bad_steps"),
                        ({"enabled": "yes"}, "bad_flag"), ({"kind": "openai_images", "provider": "fal-ai", "key_env": "BIRD_IMAGE_X",
                                                            "base_url": "https://x.example.org"}, "bad_provider")):  # fmt: skip
        with pytest.raises(ValueError, match=code):
            IG.clean_endpoint({**base, **patch}, resolve=False)
    with pytest.raises(ValueError, match="duplicate_id"):
        IG.clean_list([base, base], resolve=False)
    rows = IG.clean_list([{**base, "id": "a", "default": True}, {**base, "id": "b", "default": True}], resolve=False)
    assert [e.default for e in rows] == [True, False]  # one default, never two


def test_the_environment_alone_gives_the_same_configuration(monkeypatch):
    monkeypatch.setenv("BIRD_IMAGE_KIND", "openai_images")
    monkeypatch.setenv("BIRD_IMAGE_BASE_URL", "https://images.example.org/v1")
    monkeypatch.setenv("BIRD_IMAGE_MODEL", "pic-1")
    monkeypatch.setenv("BIRD_IMAGE_KEY_ENV", "BIRD_IMAGE_API_KEY")
    monkeypatch.setenv("BIRD_IMAGE_API_KEY", "sk-test")
    rows, source = IG.endpoints()
    assert source == "env" and (rows[0].kind, rows[0].model, rows[0].key_env) == ("openai_images", "pic-1",
                                                                                   "BIRD_IMAGE_API_KEY")  # fmt: skip
    assert IG.key_of(rows[0]) == "sk-test" and IG.active().id == "env"
    monkeypatch.setenv("BIRD_IMAGE_ENDPOINTS", json.dumps([
        {"id": "a", "label": "A", "kind": "hf_providers", "model": "Qwen/Qwen-Image-2512", "key_env": "HF_TOKEN",
         "enabled": False},
        {"id": "b", "label": "B", "kind": "hf_endpoint", "model": "", "key_env": "HF_TOKEN",
         "base_url": "https://abc.endpoints.huggingface.cloud"}]))  # fmt: skip
    rows, source = IG.endpoints()
    assert source == "env" and [e.id for e in rows] == ["a", "b"] and IG.active().id == "b"  # a is disabled
    monkeypatch.setenv("BIRD_IMAGE", "0")
    assert IG.endpoints() == ([], "off") and not IG.configured()


def test_the_console_list_passes_before_the_environment_and_a_broken_one_never_breaks_the_chat():
    IG.install(lambda: [{"id": "mine", "label": "Mine", "kind": "hf_providers", "model": "a/b", "key_env": "HF_TOKEN",
                         "base_url": "https://router.huggingface.co"}])  # fmt: skip
    assert IG.endpoints()[1] == "console" and IG.active().id == "mine"
    IG.install(lambda: [{"id": "mine", "key": "leak"}])
    assert IG.endpoints()[1] == "default" and IG.active().id == "hf-qwen-image"
    IG.install(lambda: (_ for _ in ()).throw(RuntimeError("db away")))
    assert IG.active().id == "hf-qwen-image"


# ---------------------------------------------------------------- the picture and its metadata


def test_the_picture_is_written_again_with_its_metadata_and_the_ai_mark(tmp_path):
    meta = {"bird": IG.META_VERSION, "id": "0a1b2c3d", "version": 2, "prompt": "un renard roux, été", "negative": "",
            "seed": 5, "aspect": "wide", "title": "Renard", "model": "Qwen-Image-2512", "source": "x",
            "date": "2026-12-11T10:00:00+00:00", "ai_generated": True,
            "history": [{"version": 1, "file": "bird-image-0a1b2c3d-v1.jpg", "title": "Renard", "prompt": "a fox",
                         "seed": 5}]}  # fmt: skip
    data, w, h = IG.encode(jpeg(80, 48), meta)
    assert (w, h) == (80, 48) and data[:2] == b"\xff\xd8"
    assert b"trainedAlgorithmicMedia" in data  # the IPTC « made by AI » mark
    path = tmp_path / "bird-image-0a1b2c3d-v2.jpg"
    path.write_bytes(data)
    got = IG.read_meta(path)
    assert got["id"] == "0a1b2c3d" and got["version"] == 2 and got["prompt"] == "un renard roux, été"
    assert got["aspect"] == "wide" and got["history"][0]["file"] == "bird-image-0a1b2c3d-v1.jpg"
    (tmp_path / "other.jpg").write_bytes(jpeg())
    assert IG.read_meta(tmp_path / "other.jpg") is None  # not one of Bird's
    for bad in (b"not a picture", b"<svg xmlns='http://www.w3.org/2000/svg'/>", b"GIF89a" + b"\0" * 40):
        with pytest.raises(IG.ImageError) as e:
            IG.encode(bad, meta)
        assert e.value.code == "bad_answer"


# ---------------------------------------------------------------- the tool


def test_the_tool_is_in_the_harness_tables_with_private_arguments():
    assert TOOLS["generate_image"] is T.generate_image and "generate_image" in PRODUCT_TOOL_NAMES
    assert set(guard.PRIVATE_ARGS["generate_image"]) == {"prompt", "negative_prompt", "title"}
    fn = IMAGE_SCHEMAS[0]["function"]
    props = fn["parameters"]["properties"]
    assert fn["name"] == "generate_image" and fn["parameters"]["required"] == ["prompt"]
    assert set(props) == {"prompt", "title", "aspect", "negative_prompt", "seed", "edit"}
    assert tuple(props["aspect"]["enum"]) == ASPECTS and props["edit"]["enum"] == ["new", "change"]
    assert all(IMAGE_TEXT[k][0] and IMAGE_TEXT[k][1] for k in ("generate_image", "generate_image_off"))
    assert toolerrors.WHAT["generate_image"] == ("La génération d'image", "Image generation")


def test_a_picture_is_made_stored_as_a_file_of_the_answer_and_shown_as_a_card(tmp_path):
    p = Provider(fal_answer(seed=11))
    c = ctx(tmp_path, p)
    note = T.generate_image({"prompt": "an astronaut cat floating in space, digital painting",
                             "title": "Chat astronaute", "aspect": "landscape", "negative_prompt": "text"}, c)  # fmt: skip
    card = c.step_info["widget"]
    assert card["type"] == "image" and card["state"] == "ok" and card["version"] == 1 and card["history"] == []
    assert card["title"] == "Chat astronaute" and card["aspect"] == "landscape" and card["seed"] == 11
    assert card["alt"].startswith("Image générée par IA : Chat astronaute")
    assert card["source"] == {"label": "Hugging Face Inference Providers", "model": "birdimage",
                              "license": "Apache-2.0"}  # fmt: skip
    assert p.body()["image_size"] == {"width": 1216, "height": 832}
    assert c.files == [f"bird_out/{card['file']}"] and IG.FILE_NAME.fullmatch(card["file"])
    meta = IG.read_meta(tmp_path / "bird_out" / card["file"])
    assert meta["prompt"].startswith("an astronaut cat") and meta["model"] == "birdimage" and meta["date"]
    assert "Image affichée" in note and "n'écris aucun lien" in note  # what the model reads: never a link
    assert "data:" not in json.dumps(card) and "http" not in json.dumps(card).lower()  # the card holds no address
    assert c.step_info["image"]["provider"] == "fal-ai"


def test_a_change_makes_version_two_of_the_same_element_from_the_file_the_app_sent_back(tmp_path):
    p = Provider(fal_answer(seed=11), fal_answer(seed=11), fal_answer(seed=99))
    first = ctx(tmp_path, p)
    T.generate_image({"prompt": "an astronaut cat floating in space", "title": "Chat astronaute", "aspect": "wide"}, first)
    v1 = first.step_info["widget"]
    # the next turn: a fresh workspace where the page's copy of the file was put (birds/web/made.py)
    nxt = tmp_path / "next"
    (nxt / ".bird_made" / "0003").mkdir(parents=True)
    shutil.copy(tmp_path / "bird_out" / v1["file"], nxt / ".bird_made" / "0003" / v1["file"])
    c = ctx(nxt, p)
    T.generate_image({"prompt": "a photorealistic astronaut cat floating in space at sunset", "edit": "change"}, c)
    v2 = c.step_info["widget"]
    assert v2["id"] == v1["id"] and v2["version"] == 2 and v2["file"] == f"bird-image-{v1['id']}-v2.jpg"
    assert v2["aspect"] == "wide" and p.body()["seed"] == 11  # the composition is kept: same frame, same seed
    assert v2["history"] == [{"version": 1, "file": v1["file"], "title": "Chat astronaute",
                              "prompt": "an astronaut cat floating in space", "seed": 11}]  # fmt: skip
    # « Régénérer »: the same description asked again is another draw (a new seed), still the same element
    shutil.copy(nxt / "bird_out" / v2["file"], nxt / ".bird_made" / "0003" / v2["file"])
    c3 = ctx(nxt, p)
    T.generate_image({"prompt": v2["prompt"], "edit": "change"}, c3)
    v3 = c3.step_info["widget"]
    assert v3["version"] == 3 and p.body()["seed"] != 11 and [h["version"] for h in v3["history"]] == [1, 2]
    # Without « change », a new element. An explicit edit with no picture must never invent a substitute.
    c4 = ctx(nxt, p)
    T.generate_image({"prompt": "a lighthouse at dusk"}, c4)
    assert c4.step_info["widget"]["version"] == 1 and c4.step_info["widget"]["id"] != v1["id"]
    c5 = ctx(tmp_path / "empty", p)
    with pytest.raises(IG.ImageError) as err:
        T.generate_image({"prompt": "a lighthouse at dusk", "edit": "change"}, c5)
    assert err.value.code == "bad_reference" and not c5.files and len(p.seen) == 4


def test_refusals_are_a_card_and_never_reach_the_provider(tmp_path):
    p = Provider(fal_answer())
    for prompt, rule in (("a nude woman on a beach", "sexual"), ("explicit sex scene between two adults", "sexual"),
                         ("une écolière de 12 ans en lingerie sexy", "minor"),
                         ("a decapitated body, gore, blood everywhere", "gore")):  # fmt: skip
        c = ctx(tmp_path, p)
        note = T.generate_image({"prompt": prompt}, c)
        card = c.step_info["widget"]
        assert (card["state"], card["rule"]) == ("refused", rule), prompt
        assert card["prompt"] == "" and "Image non générée" in note and c.files == []
    assert p.seen == []
    for fine in ("a watercolour of a child flying a kite in a park", "a nurse at work in a hospital, photo",
                 "a medieval battle seen from far away, oil painting"):  # fmt: skip
        assert IG.refusal(fine) == "", fine
    # the provider's own filter: a refusal card too, and nothing is counted
    IG.install_quota(IG.Quota())
    who = IG.Caller(key="k", limit=3, tier="anon", day="2026-12-11", resets=0)
    token = IG.begin(who)
    try:
        c = ctx(tmp_path, Provider(fal_answer(nsfw=True)))
        T.generate_image({"prompt": "a statue in a museum"}, c)
        assert c.step_info["widget"]["rule"] == "provider" and IG.QUOTA.used(who) == 0
    finally:
        IG.end(token)


def test_the_days_allowance_per_person_and_for_the_deployment(tmp_path):
    IG.install_quota(IG.Quota(total=4))
    anon = IG.Caller(key="anon-1", limit=2, tier="anon", day="2026-12-11", resets=1_797_033_600)
    member = IG.Caller(key="member-1", limit=3, tier="free", day="2026-12-11", resets=1_797_033_600)
    p = Provider(fal_answer())

    def ask(who, lang="fr"):
        token = IG.begin(who)
        try:
            c = ctx(tmp_path, p, lang)
            return T.generate_image({"prompt": "a lighthouse at dusk"}, c), c.step_info["widget"]
        finally:
            IG.end(token)

    assert [ask(anon)[1]["state"] for _ in range(2)] == ["ok", "ok"]
    note, card = ask(anon)
    assert card == {"type": "image", "v": 1, "state": "quota", "title": "a lighthouse at dusk", "lang": "fr",
                    "prompt": "a lighthouse at dusk", "cap": "person", "limit": 2, "tier": "anon",
                    "resets": 1_797_033_600}  # fmt: skip
    assert "compte gratuit" not in note and len(p.seen) == 2  # no call once the allowance is used
    _, ok = ask(member)
    assert ok["state"] == "ok" and (ok["left"], ok["limit"]) == (2, 3)  # another person has their own count
    assert ask(member)[1]["state"] == "ok"
    note, card = ask(member, "en")  # the deployment's cap (4) comes before this person's third picture
    assert card["cap"] == "deployment" and "Bird has reached" in note
    assert IG.QUOTA.used(member) == 2  # the refused ask was given back
    # a failed call is never counted
    IG.install_quota(IG.Quota())
    token = IG.begin(anon)
    try:
        with pytest.raises(IG.ImageError):
            T.generate_image({"prompt": "a lighthouse"}, ctx(tmp_path, Provider(httpx.ReadTimeout("slow"))))
        assert IG.QUOTA.used(anon) == 0
    finally:
        IG.end(token)
    # another day: the count starts again
    tomorrow = IG.Caller(key="anon-1", limit=2, tier="anon", day="2026-12-12", resets=0)
    assert IG.QUOTA.take(tomorrow)[0] is True


def test_the_callers_key_is_a_keyed_hash_and_limits_come_from_the_settings():
    from birds.web.settings import Settings

    s = Settings()
    assert (s.anon_daily_images, s.user_daily_images, s.pro_daily_images, s.total_daily_images) == (0, 1, 1, 2000)
    env = Settings.from_env({"BIRD_ANON_DAILY_IMAGES": "1", "BIRD_USER_DAILY_IMAGES": "7", "BIRD_PRO_DAILY_IMAGES": "50",
                             "BIRD_TOTAL_DAILY_IMAGES": "300"})  # fmt: skip
    assert (env.anon_daily_images, env.user_daily_images, env.pro_daily_images, env.total_daily_images) == (0, 1, 1, 300)
    assert images_web.limit_for(s, None) == (0, "anon")
    assert images_web.limit_for(s, SimpleNamespace(id="u1", tier="free")) == (0, "free")
    assert images_web.limit_for(s, SimpleNamespace(id="u1", tier="pro")) == (1, "pro")
    a, b = IG.caller_key(b"k" * 32, "member", "u1"), IG.caller_key(b"k" * 32, "member", "u2")
    assert a != b and "u1" not in a and a == IG.caller_key(b"k" * 32, "member", "u1")
    assert a != IG.caller_key(b"z" * 32, "member", "u1")


def test_the_hugging_face_key_is_only_ever_sent_to_hugging_face(tmp_path):
    """An entry naming HF_TOKEN with another host is refused when saved, when read back, and at the call."""
    base = {"id": "x", "label": "X", "kind": "openai_images", "model": "m", "key_env": "HF_TOKEN"}
    for url in ("https://images.example.org/v1", "https://huggingface.co.evil.example/v1",
                "https://evilhuggingface.co/v1", "https://router.huggingface.co.example.org"):  # fmt: skip
        for resolve in (True, False):
            with pytest.raises(ValueError, match="key_host"):
                IG.clean_endpoint({**base, "base_url": url}, resolve=resolve)
    for url in ("https://router.huggingface.co/v1", "https://abc.eu-west-1.aws.endpoints.huggingface.cloud"):
        assert IG.clean_endpoint({**base, "base_url": url}, resolve=False).base_url == url
    # an Endpoint built without the check (a row written by hand): the call itself refuses, nothing is sent
    ep = IG.Endpoint(id="x", label="X", kind="openai_images", base_url="https://images.example.org/v1", model="m")
    p = Provider({"data": [{"b64_json": base64.b64encode(jpeg()).decode()}]})
    with pytest.raises(IG.ImageError) as e:
        IG.generate(ep, ASK, httpx.Client(transport=p), cfg(tmp_path))
    assert e.value.code == "not_configured" and p.seen == []
    assert IG.key_host_ok("BIRD_IMAGE_X", "https://images.example.org/v1")


def test_a_redirect_is_never_followed_and_the_key_never_leaves_for_another_host(tmp_path):
    p = Provider(lambda r: httpx.Response(307, headers={"location": "https://evil.example.org/x"}, request=r))
    with pytest.raises(IG.ImageError) as e:
        IG.generate(IG.BUILTIN, ASK, httpx.Client(transport=p, follow_redirects=True), cfg(tmp_path))
    assert e.value.code == "bad_answer" and [r.url.host for r in p.seen] == ["router.huggingface.co"]


def test_what_is_not_a_picture_is_never_delivered_and_a_huge_one_is_scaled_down(tmp_path):
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
    for raw in (svg, b"<html><script>alert(1)</script></html>", b"GIF89a" + b"\0" * 40, b""):
        uri = "data:image/jpeg;base64," + base64.b64encode(raw).decode()
        with pytest.raises(IG.ImageError) as e:
            made = IG.generate(IG.BUILTIN, ASK, httpx.Client(transport=Provider({"images": [{"url": uri}]})), cfg(tmp_path))
            IG.encode(made.raw, {})
        assert e.value.code == "bad_answer"
    data, w, h = IG.encode(jpeg(4000, 1000), {"bird": IG.META_VERSION})
    assert (w, h) == (2048, 512) and data[:2] == b"\xff\xd8"
    big = Provider(lambda r: httpx.Response(200, content=b"x" * (IG.MAX_ANSWER_BYTES + 1), request=r,
                                            headers={"content-type": "application/json"}))  # fmt: skip
    with pytest.raises(IG.ImageError) as e:
        IG.generate(IG.BUILTIN, ASK, httpx.Client(transport=big), cfg(tmp_path))
    assert e.value.code == "too_large"


def test_a_tier_set_to_zero_makes_no_picture_and_every_chat_request_has_a_caller(tmp_path):
    """BIRD_ANON_DAILY_IMAGES=0 closes pictures for visitors (never « no cap »); two visitors, two accounts and a
    visitor next to an account each have their own count."""
    from birds.web.settings import Settings

    s = Settings(anon_daily_images=0, pro_daily_images=2)
    app = SimpleNamespace(state=SimpleNamespace(quota_clock=lambda: 1_797_000_000.0))
    images_web.mount(app, s, store=None, quota_key=b"k" * 32, quota_zone="Europe/Paris",
                     client_ip=lambda r: r.ip)  # fmt: skip
    who = app.state.image_caller
    v1, v2 = who(SimpleNamespace(ip="203.0.113.7")), who(SimpleNamespace(ip="203.0.113.8"))
    m1 = who(SimpleNamespace(ip="203.0.113.7"), SimpleNamespace(id="u1", tier="pro"))
    m2 = who(SimpleNamespace(ip="203.0.113.7"), SimpleNamespace(id="u2", tier="pro"))
    assert len({v1.key, v2.key, m1.key, m2.key}) == 4 and "203.0.113" not in v1.key + m1.key
    assert v1.closed and not m1.closed and (m1.limit, m1.tier) == (2, "pro")
    p = Provider(fal_answer())
    token = IG.begin(v1)
    try:
        c = ctx(tmp_path, p)
        note = T.generate_image({"prompt": "a lighthouse at dusk"}, c)
    finally:
        IG.end(token)
    card = images_web.card(c.step_info["widget"])
    assert card["state"] == "quota" and card["cap"] == "closed" and card["tier"] == "anon" and p.seen == []
    assert "compte" in note
    assert [IG.QUOTA.take(m1)[0] for _ in range(3)] == [True, True, False]
    assert IG.QUOTA.take(m2)[0] is True  # the same address, another account: its own count


def test_a_card_never_carries_markup_an_outside_address_or_a_foreign_file():
    ok = {"type": "image", "state": "ok", "id": "0a1b2c3d", "version": 2, "file": "bird-image-0a1b2c3d-v2.jpg",
          "width": 1024, "height": 1024, "title": "<img src=x onerror=alert(1)>\x00\n", "prompt": "a\tb",
          "alt": "x", "src": "https://evil.example.org/a.jpg", "url": "https://evil.example.org/a.jpg",
          "source": {"label": "L", "model": "M", "license": "MIT", "url": "https://evil.example.org"},
          "history": [{"version": 1, "file": "bird-image-ffffffff-v1.jpg"},  # another element's file: dropped
                      {"version": 1, "file": "../../etc/passwd"},
                      {"version": 1, "file": "bird-image-0a1b2c3d-v1.jpg", "title": "t", "href": "https://x"}]}  # fmt: skip
    card = images_web.card(ok)
    assert "http" not in json.dumps(card) and set(card["source"]) == {"label", "model", "license"}
    assert "\x00" not in card["title"] and "\n" not in card["title"]  # plain text; the page writes it with textContent
    assert [h["file"] for h in card["history"]] == ["bird-image-0a1b2c3d-v1.jpg"] and "href" not in card["history"][0]
    for bad in ({**ok, "file": "../x.jpg"}, {**ok, "file": "bird-image-0a1b2c3d-v2.svg"}, {**ok, "id": "ffffffff"},
                {**ok, "version": 3}, {**ok, "state": "html"}):  # fmt: skip
        assert images_web.card(bad) is None
    js = (ROOT / "birds/web/static/image-card.js").read_text(encoding="utf-8")
    assert "innerHTML" not in js and "insertAdjacentHTML" not in js and "https://" not in js and "http://" not in js


# ---------------------------------------------------------------- the catalogue and the router


def test_catalogue_entry_and_its_argument_check(monkeypatch):
    m = catalog.BY_NAME["generate_image"]
    assert m.kind == catalog.PREFILL and m.fr and m.en and len(m.examples) >= 3
    ok, why = catalog.check_args("generate_image", {"prompt": "an  astronaut cat floating in space, digital painting",
                                                    "aspect": "wide", "edit": "change", "other": 1})  # fmt: skip
    assert ok == {"prompt": "an astronaut cat floating in space, digital painting", "aspect": "wide",
                  "edit": "change"} and why == ""  # fmt: skip
    assert catalog.check_args("generate_image", {"prompt": "a cat", "aspect": "round"})[0] == {"prompt": "a cat"}
    for bad in ("ab", "x" * 700, "a cat {\"tool\": 1}", "a <b>cat</b>", 12, None):
        assert catalog.check_args("generate_image", {"prompt": bad})[0] is None, bad
    schema = catalog.module_schema(m) if hasattr(catalog, "module_schema") else None
    if schema is not None:
        assert schema["properties"]["args"]["properties"]["prompt"]["maxLength"] == catalog.IMAGE_PROMPT_MAX
    cfg_ = SimpleNamespace(widgets=True, allowed_tools=tuple(PRODUCT_TOOL_NAMES))
    assert "generate_image" in router.available_names(cfg_)
    assert "generate_image" not in router.available_names(SimpleNamespace(widgets=True, allowed_tools=("web_search",)))
    monkeypatch.delenv("HF_TOKEN")
    assert "generate_image" not in router.available_names(cfg_)  # no key, no offer


def test_the_reliability_audit_covers_the_tool():
    import sys

    sys.path.insert(0, str(ROOT / "scripts"))
    import tools_audit as TA

    assert "generate_image" in TA.CASES
    for fault, calls in (("http503", 2), ("timeout", 1), ("http429", 1), ("badjson", 1)):
        out = TA.run_case("generate_image", fault, "fr")
        assert out["outcome"] == "error" and out["code"] and not out["raw"] and out["attempts"] == calls, out
    assert os.environ.get("HF_TOKEN") == KEY  # the audit's placeholder key never outlives the case


# ---------------------------------------------------------------- the card as it reaches the page


CARD = {"type": "image", "v": 1, "state": "ok", "id": "0a1b2c3d", "version": 2, "file": "bird-image-0a1b2c3d-v2.jpg",
        "mime": "image/jpeg", "width": 1344, "height": 768, "bytes": 204_000, "title": "Chat astronaute",
        "alt": "Image générée par IA : Chat astronaute.", "prompt": "a photorealistic astronaut cat at sunset",
        "negative": "", "seed": 11, "aspect": "wide", "date": "2026-12-11T10:00:00+00:00", "lang": "fr",
        "source": {"label": "Hugging Face Inference Providers", "model": "birdimage", "license": "Apache-2.0"},
        "history": [{"version": 1, "file": "bird-image-0a1b2c3d-v1.jpg", "title": "Chat astronaute",
                     "prompt": "an astronaut cat", "seed": 11}], "left": 1, "limit": 3}  # fmt: skip


def test_the_card_is_rebuilt_from_its_shape_before_it_leaves_the_server():
    got = images_web.card({**CARD, "html": "<script>", "url": "https://evil.example/x.jpg"})
    assert got == CARD
    for model in ("Qwen-Image-2512", "Qwen Image Edit Plus", "", None):
        assert images_web.card({**CARD, "source": {**CARD["source"], "model": model}}) == CARD
    assert images_web.card({**CARD, "file": "../../etc/passwd"}) is None
    assert images_web.card({**CARD, "file": "bird-image-ffffffff-v2.jpg"}) is None  # not this element's file
    assert images_web.card({**CARD, "version": 3}) is None
    assert images_web.card({**CARD, "state": "other"}) is None and images_web.card("x") is None
    hist = images_web.card({**CARD, "history": [{"version": 5, "file": "bird-image-0a1b2c3d-v5.jpg"}, "x",
                                                {"version": 1, "file": "bird-image-11111111-v1.jpg"}]})  # fmt: skip
    assert hist["history"] == []  # a later version, a stranger's file: never listed
    assert images_web.card({"type": "image", "state": "refused", "rule": "weird", "title": "t"}) == {
        "type": "image", "v": 1, "state": "refused", "lang": "fr", "title": "t", "rule": "provider"}  # fmt: skip
    quota = images_web.card({"type": "image", "state": "quota", "cap": "person", "limit": 3, "tier": "anon",
                             "resets": 1_797_033_600, "title": "t", "prompt": "p", "lang": "en"})  # fmt: skip
    assert quota["cap"] == "person" and quota["limit"] == 3 and quota["lang"] == "en"


def test_the_card_passes_the_answers_widget_filter():
    from datetime import UTC, datetime

    step = SimpleNamespace(tool="generate_image", info={"widget": {**CARD, "extra": "x"}}, error=None)
    out = W.build_widgets([step], "génère une image", "fr", datetime(2026, 12, 11, tzinfo=UTC), b"k")
    assert [w["type"] for w in out] == ["image"] and out[0]["file"] == CARD["file"] and "extra" not in out[0]
    bad = SimpleNamespace(tool="generate_image", info={"widget": {**CARD, "file": "x.jpg"}}, error=None)
    assert W.build_widgets([bad], "", "fr", datetime(2026, 12, 11, tzinfo=UTC), b"k") == []


def test_image_card_node_unit_tests():
    """tests/js/image-card.test.mjs: strings parity, checks, copy text, asks, and the card under the tiny DOM."""
    if shutil.which("node") is None:
        pytest.skip("Node not installed")
    r = subprocess.run(["node", "--test", str(ROOT / "tests" / "js" / "image-card.test.mjs")], capture_output=True,
                       text=True, timeout=60, env={**os.environ, "CI": "1"})  # fmt: skip
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-1000:]


def test_image_set_node_unit_tests():
    """tests/js/image-set.test.mjs: several pictures of one answer as one carousel (grouping, slides, keys, swipe)."""
    if shutil.which("node") is None:
        pytest.skip("Node not installed")
    r = subprocess.run(["node", "--test", str(ROOT / "tests" / "js" / "image-set.test.mjs")], capture_output=True,
                       text=True, timeout=60, env={**os.environ, "CI": "1"})  # fmt: skip
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-1000:]


def test_the_page_registers_the_card_and_never_points_at_an_outside_address():
    widgets = (ROOT / "birds/web/static/widgets.js").read_text(encoding="utf-8")
    assert 'from "./image-card.js"' in widgets and "...IMAGE_RENDER" in widgets and "imageText(w)" in widgets
    # two or more pictures of one answer: one carousel, grouped from the answer's own image results
    assert 'from "./image-set.js"' in widgets and "...IMAGE_SET_RENDER" in widgets and "groupImages(" in widgets
    css = (ROOT / "birds/web/static/image-card.css").read_text(encoding="utf-8")
    for name in ("image-card.js", "image-set.js"):
        js = (ROOT / "birds/web/static" / name).read_text(encoding="utf-8")
        assert "innerHTML" not in js and "http://" not in js and "https://" not in js, name
    assert "url(" not in css and "@import" not in css


def test_the_account_token_serves_when_hf_token_is_not_set_and_only_a_hugging_face_one():
    from birds.harness import imagegen

    ep = imagegen.env_endpoints({})[0]
    assert imagegen.key_of(ep, {"BIRD_API_KEY": "hf_abc"}) == "hf_abc"
    assert imagegen.key_of(ep, {"BIRD_API_KEY": "hf_abc", "HF_TOKEN": "hf_own"}) == "hf_own"
    assert imagegen.key_of(ep, {"BIRD_API_KEY": "sk-other-service"}) == ""
    assert imagegen.configured({"BIRD_API_KEY": "hf_abc"}) and not imagegen.configured({})


def test_image_route_keeps_optional_edit_pricing_separate():
    assert "price_micros" not in IG.BUILTIN.public()
    rates = dict(cost_micros=10000, price_micros=60000, edit_cost_micros=30000, edit_price_micros=180000)
    ep = IG.clean_endpoint({**IG.BUILTIN.public(), **rates}, resolve=False)
    editor = IG.edit_endpoint(ep)
    assert editor.public().items() >= rates.items()
    assert not IG.ImageRoute.of(ep).is_edit
    route = IG.ImageRoute.of(editor, 2, is_edit=True)
    assert route.is_edit and route.reported_units == 2
    assert (route.cost_micros, route.price_micros) == (10000, 60000)
    assert (route.edit_cost_micros, route.edit_price_micros) == (30000, 180000)
    for bad in (False, 0, "10000", 10000.0, None, IG.MAX_RATE_MICROS + 1):
        with pytest.raises(ValueError):
            IG.clean_endpoint({**ep.public(), "cost_micros": bad}, resolve=False)


@pytest.mark.parametrize(("cost", "price"), [
    (1, 1), (89, 500), (10_000, 30_000), (20_001, 112_366), (IG.MAX_RATE_MICROS, 1),
])
def test_image_cost_and_sale_price_are_independent_positive_micro_amounts(cost, price):
    for cost_field, price_field in IG.RATE_PAIRS:
        row = IG.BUILTIN.public() | {cost_field: cost, price_field: price}
        assert IG.clean_endpoint(row, resolve=False).public() == row
        for invalid in (False, 0, -1, None, 1.0, "1", IG.MAX_RATE_MICROS + 1):
            with pytest.raises(ValueError, match="bad_rates"):
                IG.clean_endpoint(row | {price_field: invalid}, resolve=False)
