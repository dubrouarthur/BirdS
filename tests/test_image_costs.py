"""Provider costs are private estimates for validated outputs, never a fee for seeing a picture."""

from contextlib import contextmanager
from dataclasses import asdict, replace
from unittest.mock import Mock

import httpx
import pytest

from birds.harness import guard
from birds.harness import imagegen as IG
from birds.harness.tools import image
from birds.web.backends import HarnessBackend
from birds.web.cloud_usage import ChatMeter
from birds.web.image_costs import ImageCost, estimate_image_cost
from tests.test_backend_image_edit import run as run_multimodal
from tests.test_imagegen import KEY, Provider, ctx, fal_answer


@pytest.mark.parametrize("size", [IG.TEST_SIZE, *IG.SIZES.values()])
def test_current_sizes_and_edit_with_same_endpoint_id(size):
    kwargs = dict(provider="fal-ai", width=size[0], height=size[1])
    editor = IG.edit_endpoint(IG.BUILTIN)
    assert editor.id == IG.BUILTIN.id
    assert estimate_image_cost(IG.BUILTIN, **kwargs) == ImageCost("generate", 1, 20_000)
    assert estimate_image_cost(editor, **kwargs) == ImageCost("edit", 1, 30_000)


def test_estimated_units_round_up_per_output_and_retries_are_not_additional_outputs():
    kwargs = dict(provider="fal-ai", width=2048, height=1024)
    assert estimate_image_cost(IG.BUILTIN, attempts=2, **kwargs) == ImageCost("generate", 2, 40_000)
    assert estimate_image_cost(IG.edit_endpoint(IG.BUILTIN), **(kwargs | {"height": 1025})) == ImageCost(
        "edit", 3, 90_000
    )


@pytest.mark.parametrize("change", [
    {"provider": "hf-inference"}, {"provider": "openai"}, {"provider": ""},
    {"height": 0}, {"width": -1}, {"width": True}, {"height": "1024"}, {"width": 1.0},
    {"width": 4096, "height": 4097}, {"attempts": True}, {"attempts": 0}, {"attempts": 3},
])
def test_unrecognized_or_invalid_receipts_are_unknown(change):
    kwargs = dict(provider="fal-ai", width=1024, height=1024)
    assert estimate_image_cost(IG.BUILTIN, **(kwargs | change)) is None


def test_custom_services_and_changed_provider_routes_cannot_inherit_the_price(monkeypatch):
    kwargs = dict(provider="fal-ai", width=1024, height=1024)
    for override in [
        {"kind": "hf_endpoint"}, {"kind": "openai_images"}, {"model": "other/image"},
        {"base_url": "https://router.huggingface.co.example.org"}, {"provider": "hf-inference"},
    ]:
        assert estimate_image_cost(replace(IG.BUILTIN, **override), **kwargs) is None
    monkeypatch.setattr(IG, "KNOWN_MAPPING", {IG.DEFAULT_MODEL: {"fal-ai": "fal-ai/new-route"}})
    monkeypatch.setattr(IG, "EDIT_PROVIDER_ID", "fal-ai/new-editor")
    assert estimate_image_cost(IG.BUILTIN, **kwargs) is None
    assert estimate_image_cost(IG.edit_endpoint(IG.BUILTIN), **kwargs) is None


@pytest.fixture
def local(monkeypatch):
    monkeypatch.setattr(guard, "resolve", lambda h: ["93.184.216.34"])
    monkeypatch.setattr(IG, "active", lambda: replace(IG.BUILTIN, label="private-label"))
    monkeypatch.setattr(IG, "key_of", lambda ep: KEY)
    monkeypatch.setattr(IG, "sleep", lambda s: None)
    monkeypatch.setattr(IG, "QUOTA", IG.Quota())


@contextmanager
def watching(observer, **options):
    who = IG.Caller("private-caller", 1, on_image=observer, **options)
    token = IG.begin(who)
    try:
        yield who
    finally:
        IG.end(token)


@pytest.mark.usefixtures("local")
def test_one_private_observation_uses_decoded_size_before_resize_not_prompt_or_json(tmp_path):
    # The synthetic provider advertises 64x64 and sends 3000x700. Bird locally shrinks it for delivery.
    p = Provider(httpx.Response(503), fal_answer(w=3000, h=700))
    c, observer = ctx(tmp_path, p), Mock()
    with watching(observer):
        note = image.generate_image({"prompt": "private-prompt"}, c)
        assert c.step_info["widget"]["width"] == IG.MAX_SIDE
        image.generate_image({"prompt": "another one"}, c)
        assert c.step_info["widget"]["state"] == "quota"
    assert len(p.seen) == 2
    observer.assert_called_once()
    route, = observer.call_args.args
    assert asdict(route) == {"id": IG.BUILTIN.id, "model": IG.DEFAULT_MODEL, "kind": "hf_providers",
                             "provider": "", "hf_router": True, "reported_units": None, "is_edit": False,
                             "cost_micros": None, "price_micros": None, "edit_cost_micros": None, "edit_price_micros": None}
    assert observer.call_args.kwargs == {"provider": "fal-ai", "width": 3000, "height": 700, "attempts": 2}
    assert estimate_image_cost(route, **observer.call_args.kwargs) == ImageCost("generate", 3, 60_000)
    assert "private-" not in str(observer.call_args) and KEY not in str(observer.call_args)
    assert "cost_usd_micros" not in note + repr(c.step_info)


@pytest.mark.usefixtures("local")
@pytest.mark.parametrize("header", ["2", "2.0", "0", "-2", "2.5", "17", "2, 1", "private-header"])
def test_fal_units_take_precedence_and_only_bounded_numbers_cross_the_hook(tmp_path, header):
    p = Provider(httpx.Response(200, json=fal_answer(), headers={"X-Fal-Billable-Units": header}))
    observer, c = Mock(), ctx(tmp_path, p)
    with watching(observer):
        image.generate_image({"prompt": "The lake at dusk"}, c)
    observer.assert_called_once()
    route, = observer.call_args.args
    assert "private-header" not in repr(observer.call_args) + repr(c.step_info)
    estimate = estimate_image_cost(route, **observer.call_args.kwargs)
    if header in ("2", "2.0"):
        assert route.reported_units == 2 and estimate == ImageCost("generate", 2, 40_000)
    else:
        assert estimate is None


@pytest.mark.usefixtures("local")
def test_authorised_edit_of_two_uploads_is_one_edit_and_hook_is_local(tmp_path):
    photos = tuple(fal_answer(seed=i)["images"][0]["url"] for i in [1, 2])
    observer, other = Mock(), Mock()
    c = ctx(tmp_path, Provider(fal_answer()))
    with watching(observer, edit_requested=True, references=photos):
        with watching(other, closed=True):
            image.generate_image({"prompt": "A lake"}, c)
        image.generate_image({"prompt": "Retoucher les couleurs"}, c)
    other.assert_not_called()
    observer.assert_called_once()
    route, = observer.call_args.args
    assert route.id == IG.BUILTIN.id and route.model == IG.EDIT_MODEL
    assert estimate_image_cost(route, **observer.call_args.kwargs) == ImageCost("edit", 1, 30_000)
    assert "data:image" not in repr(observer.call_args)
    assert c.step_info["widget"]["version"] == 1


@pytest.mark.usefixtures("local")
@pytest.mark.parametrize("answer", [
    fal_answer(nsfw=True), {"images": [{"url": "data:image/jpeg;base64,bm90LWFuLWltYWdl"}]},
    httpx.Response(429), httpx.Response(503),
])
def test_unverified_outputs_do_not_fire_the_hook(tmp_path, answer):
    observer, c = Mock(), ctx(tmp_path, Provider(answer))
    with watching(observer) as who:
        try:
            image.generate_image({"prompt": "An evening landscape"}, c)
        except IG.ImageError:
            pass
        assert IG.QUOTA.used(who) == 0
    observer.assert_not_called()


@pytest.mark.usefixtures("local")
def test_private_provider_cost_and_delivery_quota_are_separate(tmp_path, monkeypatch):
    observer, c = Mock(), ctx(tmp_path, Provider(fal_answer()))
    monkeypatch.setattr(image, "_deliver", Mock(side_effect=IG.ImageError("down", "save failed")))
    with watching(observer) as who, pytest.raises(IG.ImageError):
        image.generate_image({"prompt": "The lake at dusk"}, c)
    observer.assert_called_once()
    assert IG.QUOTA.used(who) == 0


@pytest.mark.usefixtures("local")
def test_observer_failure_never_changes_the_image_or_leaks_to_the_chat(tmp_path):
    observer, c = Mock(side_effect=RuntimeError("private-failure")), ctx(tmp_path, Provider(fal_answer()))
    with watching(observer) as who:
        note = image.generate_image({"prompt": "The moon at night"}, c)
    observer.assert_called_once()
    assert IG.QUOTA.used(who) == 1 and c.step_info["widget"]["state"] == "ok"
    assert "private-failure" not in note + repr(c.step_info)


@pytest.mark.usefixtures("local")
def test_actual_meter_keeps_generation_separate_from_user_supplied_content(tmp_path):
    meter = ChatMeter("synthetic", "bird35")
    c, rpc = ctx(tmp_path, Provider(fal_answer())), Mock(return_value={"ok": True})
    with watching(meter.observe_image):
        image.generate_image({"prompt": "private-prompt"}, c)
    meter.observe({"type": "usage", "tokens_kind": "counted", "prompt_tokens": 94, "completion_tokens": 5})
    meter.finish(rpc, True)
    rpc.assert_called_once()
    payload = rpc.call_args.args[1]["p"]
    assert payload["images"] == 1 and payload["image_unknown"] == 0 and payload["image_cost_micros"] == 20_000
    assert payload["image_amount_micros"] == 33_334
    assert payload["prompt_tokens"] == 94 and payload["completion_tokens"] == 5
    assert "private-" not in repr(payload) and KEY not in repr(payload) and IG.BUILTIN.id not in repr(payload)
    assert "image_cost_micros" not in repr(c.step_info)


@pytest.mark.parametrize(("text", "expected"), [("Analyse cette facture.", 2), ("Transcris cette photo", 1)])
def test_ocr_and_vision_are_counted_once_per_model_request_without_generated_images(monkeypatch, text, expected):
    _, calls, events = run_multimodal(monkeypatch, text=text, edit=False)
    meter = ChatMeter("synthetic", "bird35")
    for event in events:
        meter.observe(event)
    assert len(calls) == expected
    assert meter.counts == {"prompt_tokens": 23 * expected, "completion_tokens": 4 * expected, "cached_tokens": 0}
    assert meter.images == meter.image_cost == meter.unknown == 0


@pytest.mark.parametrize("partial", [
    {"prompt_tokens": None}, {"completion_tokens": None}, {"prompt_tokens": False},
    {"completion_tokens": -1}, {"cached_tokens": 24}, {"cached_tokens": "unavailable"},
])
@pytest.mark.parametrize(("text", "expected"), [("Analyse cette facture.", 2), ("Transcris cette photo", 1)])
def test_missing_or_invalid_ocr_usage_never_masquerades_as_a_counted_total(monkeypatch, partial, text, expected):
    read = HarnessBackend._read_images

    def incomplete(*args, **kwargs):
        texts, usages = read(*args, **kwargs)
        usages[0].update(partial)
        return texts, usages

    monkeypatch.setattr(HarnessBackend, "_read_images", incomplete)
    _, calls, events = run_multimodal(monkeypatch, text=text, edit=False)
    assert len(calls) == expected and any(e["type"] == "answer" for e in events)
    receipt = [e for e in events if e["type"] == "usage"][-1]
    assert receipt["tokens_kind"] == "estimated"
    assert receipt["prompt_tokens"] >= 23 * (expected - 1) and receipt["completion_tokens"] >= 4 * (expected - 1)
    meter = ChatMeter("synthetic", "bird35")
    meter.observe(receipt)
    assert meter.has_receipt and not meter.counts and meter.images == 0


@pytest.mark.parametrize("suggestions", [{}, {"prompt_tokens": 13}, {"prompt_tokens": 13, "completion_tokens": 9}])
def test_suggestions_preserve_measured_vision_usage_and_never_repeat_it(monkeypatch, suggestions):
    from birds.harness import nextsteps, router

    # Do not include process-wide structured-output discovery probes in the user's calls.
    monkeypatch.setattr(router, "structured_kind", lambda *args, **kwargs: None)
    monkeypatch.setattr(nextsteps, "wanted", lambda *_: True)
    monkeypatch.setattr(HarnessBackend, "_suggest", lambda *args, **kwargs: {"usage": suggestions, "seconds": 0.1})
    _, calls, events = run_multimodal(monkeypatch, text="Analyse cette facture.", edit=False, auto=True)
    first, last = [e for e in events if e["type"] == "usage"]
    measured = "completion_tokens" in suggestions
    assert first["tokens_kind"] == "counted" and last["tokens_kind"] == ("counted" if measured else "estimated")
    assert (first["prompt_tokens"], first["completion_tokens"]) == (23 * len(calls), 4 * len(calls))
    meter = ChatMeter("synthetic", "bird35")
    meter.observe(first)
    meter.observe(last)
    rows = []
    meter.finish(lambda _, p: rows.append(p["p"]) or {"ok": True, "recorded": True}, True)
    assert len(rows) == (1 if measured else 2)
    primary = rows[0]
    assert primary["prompt_tokens"] == first["prompt_tokens"] + (13 if measured else 0)
    assert primary["completion_tokens"] == first["completion_tokens"] + (9 if measured else 0)
    assert "images" not in primary  # The uploaded invoice is input, never a generated image.
    if not measured:
        # A separate incomplete receipt carries no estimates and no copy of the input.
        partial = rows[1]
        assert partial.keys() == {"uid", "ref", "model_id", "started_at"}
        assert partial["ref"] != primary["ref"] and partial["model_id"] == primary["model_id"]


def test_configured_generation_and_edit_tariffs_follow_each_validated_output():
    endpoint = replace(IG.BUILTIN, cost_micros=10000, price_micros=70000,
                       edit_cost_micros=20000, edit_price_micros=180000)
    meter = ChatMeter("synthetic", "bird-35b")
    meter.observe_image(endpoint, provider="fal-ai", width=2048, height=1024)
    meter.observe_image(IG.ImageRoute.of(IG.edit_endpoint(endpoint), is_edit=True),
                        provider="fal-ai", width=1024, height=1024)
    recorded = []
    meter.finish(lambda _, p: recorded.append(p["p"]) or {"ok": True}, True)
    row, = recorded
    assert (row["images"], row["image_cost_micros"], row["image_amount_micros"]) == (2, 40000, 320000)
    assert "private" not in repr(row)


@pytest.mark.parametrize(("configured", "expected"), [(False, 83_334), (True, 300_000)])
def test_automatic_price_change_preserves_explicit_legacy_rates(configured, expected):
    ep = IG.BUILTIN
    if configured:
        ep = replace(ep, cost_micros=20_000, price_micros=120_000,
                     edit_cost_micros=30_000, edit_price_micros=180_000)
    meter = ChatMeter("synthetic", "bird-35b")
    for route in [IG.ImageRoute.of(ep), IG.ImageRoute.of(IG.edit_endpoint(ep), is_edit=True)]:
        meter.observe_image(route, provider="fal-ai", width=1024, height=1024)
    rows = []
    meter.finish(lambda _, p: rows.append(p["p"]) or {"ok": True}, True)
    row, = rows
    assert (row["images"], row["image_cost_micros"], row["image_amount_micros"]) == (2, 50_000, expected)


def test_same_image_model_does_not_inherit_the_wrong_operation_price():
    endpoint = replace(IG.BUILTIN, kind="openai_images", model="studio", cost_micros=10000, price_micros=89000)
    args = dict(provider="openai", width=1024, height=1024)
    assert estimate_image_cost(endpoint, **args).amount_micros == 89000
    assert estimate_image_cost(IG.ImageRoute.of(endpoint, is_edit=True), **args) is None
    assert estimate_image_cost(replace(endpoint, price_micros=1), **args).amount_micros == 1


@pytest.mark.parametrize("editing", [False, True])
@pytest.mark.parametrize("price", [1, 20_001, 60_003, 112_366])
def test_admission_and_receipt_apply_the_same_explicit_price_per_megapixel(editing, price):
    from birds.web.images_web import _image_amount

    cost_field, price_field = IG.RATE_PAIRS[int(editing)]
    ep = IG.edit_endpoint(IG.BUILTIN) if editing else IG.BUILTIN
    route = IG.ImageRoute.of(ep, is_edit=editing)
    args = dict(provider="fal-ai", width=2048, height=1024)
    auto = estimate_image_cost(route, **args)
    assert auto.amount_micros == (100_000 if editing else 66_668)
    assert auto.amount_micros == 2 * estimate_image_cost(route, provider="fal-ai", width=1024, height=1024).amount_micros
    assert _image_amount(route, 2048, 1024) == auto.amount_micros
    # Never replace an explicit low price with a calculated margin or an automatic rate.
    priced = replace(route, **{cost_field: 20_001, price_field: price})
    assert _image_amount(priced, 2048, 1024) == 2 * price
    invalid = replace(priced, **{price_field: 0})
    assert _image_amount(invalid, 2048, 1024) is None
    assert estimate_image_cost(invalid, **args) is None
    meter = ChatMeter("synthetic", "bird-35b")
    meter.observe_image(priced, **args)
    recorded = []
    meter.finish(lambda _, p: recorded.append(p["p"]) or {"ok": True}, True)
    row, = recorded
    assert (row["images"], row["image_cost_micros"], row["image_amount_micros"]) == (1, 40_002, 2 * price)
