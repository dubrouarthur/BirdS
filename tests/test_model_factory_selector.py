"""The external backup may start an informed chat, never take over a live one."""
from dataclasses import replace
from types import SimpleNamespace

import httpx
import pytest

from birds.harness import models
from birds.harness.llm import CompletionsClient, EndpointError, FakeClient
from birds.web import models_web
from birds.web.model_switch import ModelSwitch

FAST, BIG, FOUR, FACTORY = models.BIRD_35B_FAST.key, models.BIRD_35B.key, models.DEFAULT, models.BIRD_35B_FACTORY.key


def _selector(states=None, enabled=None, *, configured=True, demo=False, **options):
    probes = []

    def backend(key):
        llm = FakeClient([key])
        llm.status = lambda: probes.append(key) or (states or {}).get(key, "down")
        return SimpleNamespace(llm=llm, model_key=key)

    switch = ModelSwitch(None if enabled is None else frozenset(enabled))
    extra = {key: backend(key) for key in (FAST, BIG)}
    if configured:
        extra[FACTORY] = backend(FACTORY)
    return models_web.Hosted(None if demo else backend(FOUR), extra, switch=switch, **options), probes


def test_last_resort_then_automatic_return_to_owned_endpoints():
    hosted, probes = _selector({FAST: "paused", BIG: "down", FOUR: "paused"})
    assert hosted.choose(None) == (FACTORY, None)
    assert hosted.factory_ready() and hosted.extra_ready(factory=False) is None
    selected, = [row for row in hosted.public() if row["default"]]
    assert selected["id"] == FACTORY and selected["available"]
    assert hosted.why_not(FACTORY) is None and hosted.current() is None
    assert not hasattr(models_web.Following(hosted.current), "llm")
    assert hosted.for_turn(FACTORY).llm.generate("explicit", 10, [])["text"] == FACTORY
    assert probes == [FAST, BIG, FOUR]
    for key in (FOUR, BIG, FAST):
        hosted.status[key].note("ready")
        assert not hosted.factory_ready()
        assert hosted.choose(None) == (key, None)
        assert hosted.current().model_key == key
        assert hosted.why_not(FACTORY) is None  # admin sees it configured and ready
        row, = [r for r in hosted.public() if r["id"] == FACTORY]
        assert not row["available"] and not row["default"] and row["reason"] == "disabled"
    assert probes == [FAST, BIG, FOUR]


@pytest.mark.parametrize("states,seen", [
    ({FAST: "ready"}, [FAST]),
    ({BIG: "ready"}, [FAST, BIG]),
    ({BIG: "waking"}, [FAST, BIG]),
    ({FOUR: "ready"}, [FAST, BIG, FOUR]),
    ({FOUR: "waking"}, [FAST, BIG, FOUR]),
])
def test_no_bypass_or_unnecessary_probe(states, seen):
    hosted, probes = _selector(states, choice=True, preferred=FACTORY)
    assert hosted.choose(FACTORY)[0] != FACTORY
    assert hosted.choose(None)[0] != FACTORY
    assert not hosted.factory_ready()
    assert probes == seen


@pytest.mark.parametrize("checking", [FAST, FOUR])
def test_stale_failure_during_a_slow_status_refresh_is_not_a_confirmed_outage(checking):
    hosted, probes = _selector()
    status = hosted.status[checking]
    status.note("paused")
    status.at -= status.ttl + 1
    status._running = True  # another request has started a refresh, its result is still unknown
    assert not hosted.factory_ready()
    assert hosted.choose(None)[0] != FACTORY
    assert FACTORY not in probes and (checking == FOUR or FOUR not in probes)
    status._running = False
    status.note("ready")
    assert hosted.choose(None) == (checking, None)


@pytest.mark.parametrize("options", [{"local": True, "served": FACTORY}, {"demo": True}, {"configured": False}])
def test_factory_absent_from_local_demo_and_unconfigured(options):
    hosted, probes = _selector(**options)
    assert not hosted.factory_ready() and hosted.backend(FACTORY) is None
    assert hosted.choose(FACTORY)[0] != FACTORY
    assert all(row["id"] != FACTORY for row in hosted.public())
    assert FACTORY not in probes


def test_admin_switch_and_real_failure_cooldown_without_probes():
    hosted, probes = _selector(enabled=[FACTORY])
    assert hosted.choose(None) == (FACTORY, None)
    assert hosted.current() is None and not hosted.all_off()
    hosted.status[FACTORY].note("down")
    assert hosted.why_not(FACTORY) == "down" and not hosted.factory_ready()
    assert hosted.lead_state() == "down" and hosted.first_choice() == FACTORY
    hosted.status[FACTORY].at -= hosted.status[FACTORY].ttl + 1
    assert hosted.factory_ready()
    hosted.switch.set([])
    assert hosted.why_not(FACTORY) == "disabled"
    assert hosted.all_off() and hosted.current() is None and hosted.for_turn(FACTORY) is None
    hosted.switch.set([FAST, BIG, FOUR])
    assert not hosted.factory_ready() and hosted.choose(None)[0] != FACTORY
    assert probes == [FAST, BIG, FOUR]


def test_failure_mid_turn_never_exports_the_prompt_to_factory():
    hosted, probes = _selector({FAST: "ready"}, [FAST, FACTORY])
    assert hosted.choose(None) == (FAST, None)
    assert hosted.next_after(FAST) is None and hosted.next_after(FACTORY) is None

    def fail(*args, **kwargs):
        raise EndpointError("unreachable", "offline")

    hosted.extra[FAST].llm.generate = fail
    turn = hosted.for_turn(FAST)
    with pytest.raises(EndpointError):
        turn.llm.generate("private", 10, [])
    assert hosted.extra[FACTORY].llm.prompts == [] and probes == [FAST]


@pytest.mark.parametrize("status,paused,backup", [(400, True, True), (403, False, True), (503, False, False)])
def test_pause_detection_uses_only_the_owned_status_route(status, paused, backup):
    requests = []

    def handle(request):
        requests.append((request.method, request.url.path))
        return httpx.Response(status, json={"error": "Bad Request: Your endpoint is paused" if status == 400 else "error"})

    llm = CompletionsClient("https://x.example/v1", "m", transport=httpx.MockTransport(handle))
    hosted = models_web.Hosted(SimpleNamespace(llm=llm), {FACTORY: SimpleNamespace(llm=FakeClient([]))})
    assert hosted.factory_ready() is backup
    assert hosted.status[FOUR].paused is paused
    assert (hosted.choose(None)[0] == FACTORY) is backup
    assert requests == [("GET", "/v1/models")]


@pytest.mark.parametrize("change", [{"api_key": "  "}, {"model": "other"}, {"route": "raw"},
                                    {"base_url": "https://other.example/v1"}])
def test_invalid_factory_endpoint_never_constructs_a_client(change):
    spec = models.BIRD_35B_FACTORY
    endpoint = models.endpoint(spec, {spec.env_key: "test"})
    settings = SimpleNamespace(model_endpoints={FACTORY: replace(endpoint, **change)})
    assert models_web.build_extra(settings, None, None) == {}


def test_factory_has_a_dedicated_client_and_skips_shared_answer_cache(monkeypatch):
    from birds.harness import answer_cache
    from birds.harness.factory import FactoryClient
    from birds.web.settings import Settings

    spec = models.BIRD_35B_FACTORY
    settings = Settings.from_env({spec.env_key: "test_private_marker"})
    monkeypatch.setattr(answer_cache, "wrap", lambda *_: pytest.fail("shared answer cache"))
    monkeypatch.setattr(models_web, "system_tokens", lambda _: 8000)
    extra = models_web.build_extra(settings, lambda _: {}, lambda _: None)
    client = extra[FACTORY].llm
    assert isinstance(client, FactoryClient) and client.route == "chat"
    assert client.model_spec == spec and client.context_limit == spec.context_tokens
    hosted = models_web.Hosted(SimpleNamespace(llm=FakeClient([])), extra, switch=ModelSwitch(frozenset([FACTORY])))
    public = str(hosted.public())
    assert FACTORY in public and all(value not in public for value in ("test_private_marker", spec.served,
                                                                     models.FACTORY_BASE_URL))
