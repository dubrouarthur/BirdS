"""The model selector's server side (docs/MODELS.md): which hosted models this deployment offers, which one answers a
turn, and the per-turn client that keeps every call of the turn on that model.

- ``Hosted.public()``: the selector's list for /api/health (id, label, FR/EN line, available or why not). Never an
  endpoint, a served name or a key.
- ``Hosted.choose(asked)``: the request's ``model`` checked against the registry. Unknown, or a model that is not
  available (not configured, its endpoint down): the default model answers and the turn says so (``notice``), never
  an error at send time. Explicit external profiles are the exception: reject them if unavailable.
- ``Hosted.for_turn(key, emit)``: the backend of that model for ONE turn. For a model other than the default its
  client is a ``models.TurnClient``: router, structured calls, the answer and the tools that call the model all go
  to the chosen model; if it fails before anything was shown, the rest of the turn moves to the default model and the
  page is told (a ``notice`` event), and the usage event names the model that really answered.

Bird local serves the default model only: the others are listed, disabled, « En ligne uniquement ».

The owner switches models on and off in the console (birds/web/model_switch.py): a model switched off is never chosen,
never probed (a probe wakes a paused machine), never a fallback; it is listed « En réserve » (reason ``disabled``).
Every model off: ``all_off()``, the page explains the voluntary shutdown, a turn is refused with
``models_disabled``.
"""

from __future__ import annotations

import copy
import time

from birds.harness import models
from birds.harness.history import CHARS_PER_TOKEN

from .model_switch import ModelSwitch, SwitchUnavailable

DEFAULT = models.DEFAULT
FACTORY = models.BIRD_35B_FACTORY.key
EXPLICIT_KEYS = models.EXPLICIT_KEYS
BIRD_ROUTES = frozenset({FACTORY, models.BIRD_35B.key, models.BIRD_35B_FAST.key})


def public_routes(rows: list[dict]) -> list[dict]:
    """One Bird35B choice. Retain the selected backend ID for capabilities and transfer checks."""
    keys = (models.BIRD_35B.key, FACTORY)
    selected = max((row for row in rows if row["id"] in keys),
                   key=lambda row: (row["default"], row["available"], row["reason"] == "down",
                                    row["id"] != FACTORY), default=None)
    return [row for row in rows if row["id"] not in keys or row is selected]


class _ProviderStatus(models.Status):
    """The external router has no per-replica health probe. Only live turns can report an outage."""

    def get(self) -> str:
        with self._lock:
            if self.value in ("down", "waking") and self.clock() - self.at < self.ttl:
                return self.value
        # Eligible for the next explicit request. Never send a test generation or fetch the router catalogue.
        return "ready"


def _refreshing(status) -> bool:
    """Status.get can still return a stale outage while its background probe has not answered."""
    return getattr(status, "_running", False)


class Hosted:
    def __init__(self, default_backend, extra: dict | None = None, *, local: bool = False,
                 preferred: str | None = None, served: str | None = None, choice: bool = False,
                 switch: ModelSwitch | None = None):  # fmt: skip
        """``default_backend``: the deployment's own (Bird S 4B), or None (demo only). ``extra``: {key: backend}
        for the other configured models. ``local``: this process is a Bird local. ``preferred``: evaluations only
        (BIRD_MODEL_EVAL): the model a request that names none is answered by. ``switch``: which models the owner
        switched on (birds/web/model_switch.py); none given: every model is on."""
        self.switch = switch if switch is not None else ModelSwitch()
        self.preferred = (preferred if models.known(preferred) and preferred not in models.EXTERNAL_KEYS
                          and preferred in (extra or {}) else None)
        # the model the deployment's own backend runs (Bird S 4B; Bird 35B in a Bird local installed with it)
        self.served = served if models.known(served) and served not in models.EXTERNAL_KEYS else models.DEFAULT
        self.default = default_backend
        self.extra = dict(extra or {})
        self.local = local
        # people choose their model only when the deployment says so (BIRD_MODEL_CHOICE): otherwise the priority
        # system does (models.PRIORITY, owner 10/12/2026: « pour l'instant ne permet pas aux gens de changer de
        # modèle, c'est le système de priorité qui les gère »)
        self.choice = choice
        if not choice or local or default_backend is None:
            for key in EXPLICIT_KEYS:
                self.extra.pop(key, None)
        self.status = {k: (_ProviderStatus if k in models.EXTERNAL_KEYS else models.Status)(b.llm)
                       for k, b in self.extra.items()}
        if self.extra and default_backend is not None and hasattr(default_backend, "llm"):
            # with a second model configured, the default's own endpoint is watched too: when only one of them
            # answers, the turn goes to that one (owner 10/12/2026)
            self.status[models.DEFAULT] = models.Status(default_backend.llm)

    # ---- switched on by the owner
    def on(self, key: str) -> bool:
        """``key`` is switched on in the console (always on Bird local: it runs the model installed on the computer)."""
        if key in EXPLICIT_KEYS:
            return self.backend(key) is not None and self.switch.on(key)
        if key == FACTORY:
            return not self.local and self.default is not None and self.switch.on(key)
        return self.local or self.switch.on(key)

    def selection(self) -> str:
        """Owner's choice for this deployment, before filtering by account or checking availability."""
        if self.local or self.default is None:
            return "ready"
        return self.switch.selection((models.DEFAULT, *self.extra))

    def all_off(self) -> bool:
        return self.selection() == "off"

    def lead_state(self) -> str:
        """« ready » | « waking » | « down » of the model a conversation starts on, when the default model is
        switched off (the default's endpoint is then never probed): the first one switched on, in priority order."""
        key = self.first_choice()
        if not self.on(key):
            # Only a manual choice remains. Never probe the disabled default or preselect a paid model.
            return "ready" if any(self.why_not(k) is None for k in EXPLICIT_KEYS) else "down"
        st = self.status.get(key)
        return st.get() if st is not None else "down"

    def lead_since(self) -> int | None:
        # Match the source of the health indicator without triggering another probe.
        st = self.status.get(self.extra_starting() or models.DEFAULT)
        since = getattr(st, "since", None)
        return int(since) if since and getattr(st, "value", None) == "waking" else None

    # ---- availability
    def why_not(self, key: str, *, cached: bool = False) -> str | None:
        """None when ``key`` can answer now, else the reason code (models.REASONS)."""
        m = models.REGISTRY.get(key)
        if m is None:
            return "not_configured"
        if not self.on(key) and self.backend(key) is not None:
            return "disabled"  # before any probe: a model switched off is never woken to say it is off
        if self.local:  # Bird local runs one model, the one installed on this computer
            if key == self.served:
                return None if self.default is not None else "not_configured"
            return "not_installed" if m.local else "online_only"
        if key == models.DEFAULT:
            if self.default is None:
                return "not_configured"
            st = self.status.get(key)
            if cached or self.extra_ready(factory=False) or self.extra_starting():
                # the 35B answers: the 4B is not probed (a probe wakes a paused machine for nothing, owner
                # 10/12/2026: « d'abord le 35B puis le 4B »); it starts only if someone picks it. What a live turn
                # already saw (a failure noted « down ») still counts
                return "down" if st is not None and st.value == "down" else None
            return "down" if st is not None and st.get() == "down" else None
        if key not in self.extra or self.default is None:
            return "not_configured"
        st = self.status[key]
        return "down" if (st.value if cached and key not in models.EXTERNAL_KEYS else st.get()) == "down" else None

    def alternative(self, key: str) -> str | None:
        """Another configured model that can answer now (the default first), or None. Never on Bird local."""
        if self.local or key in EXPLICIT_KEYS:
            return None
        for other in (*self.ranked(), models.DEFAULT) if not self.choice else (models.DEFAULT, *self.ranked()):
            if other != key and self.on(other) and self.backend(other) is not None and self.why_not(other) is None:
                return other
        return FACTORY if key != FACTORY and self.factory_ready() else None

    def extra_ready(self, *, factory: bool = True) -> str | None:
        """Only consider the external backup after every enabled Bird endpoint, including the 4B, is down."""
        if self.local or self.default is None:
            return None
        all_down = True
        for key in self.ranked():
            st = self.status.get(key)
            state = st.get() if st else None
            if state == "ready":
                return key  # the first ready in priority order: the ones after it are not probed (never woken)
            if state != "down" or _refreshing(st):
                all_down = False  # starting or unconfirmed: neither wake the 4B nor send data elsewhere
        if factory and all_down and FACTORY in self.extra and self.on(FACTORY):
            st = self.status.get(DEFAULT)
            if self.on(DEFAULT) and (st is None or st.get() != "down" or _refreshing(st)):
                return None
            if self.status[FACTORY].get() == "ready":
                return FACTORY
        return None

    def factory_ready(self) -> bool:
        """Whether a new chat may use the external backup, never a fallback for an in-flight turn."""
        return FACTORY in self.extra and self.on(FACTORY) and self.extra_ready() == FACTORY

    def extra_starting(self) -> str | None:
        """The first other model last seen « waking » (a restart, a revision update), or None. While it starts, the
        default model is neither probed nor woken (owner 10/12/2026: « bird-s-4b continue à s'initialiser quand le
        35B est actif »): its last known state is used. Reads cached values only."""
        if self.local:
            return None
        for key in self.ranked():
            st = self.status.get(key)
            if st is not None and (st.value == "waking" or (_refreshing(st) and st.value != "ready")):
                return key
        return None

    def ranked(self) -> list[str]:
        """Bird's own additional endpoints. The external router is never in the in-turn fallback chain."""
        order = {k: i for i, k in enumerate(models.PRIORITY)}
        return sorted((k for k in self.extra if k not in models.EXTERNAL_KEYS and self.on(k)),
                      key=lambda k: order.get(k, len(order)))

    def next_after(self, key: str) -> str | None:
        """The model that takes over when ``key`` fails in a turn: the next one in priority order already seen
        « ready » (never probed: a probe would wake it), else the default model; None when the default model is
        switched off (the turn then says the chosen model is waking, never moves to a model the owner put away)."""
        if key in models.EXTERNAL_KEYS:
            return None
        keys = [k for k in (*self.ranked(), models.DEFAULT)]
        for other in keys[keys.index(key) + 1:] if key in keys else keys:
            st = self.status.get(other)
            if other != models.DEFAULT and st is not None and st.value == "ready":
                return other
        return models.DEFAULT if self.on(models.DEFAULT) else None

    def first_choice(self) -> str:
        """The model a conversation starts on: Bird 35B when its endpoint is ready (owner 10/12/2026: « par défaut
        essaie de mettre les gens sur le 35B si les deux sont dispo »), else the default model; with the default
        switched off, the first model switched on (even while it wakes: its own calm « se réveille »)."""
        ready = self.extra_ready()
        if ready or self.on(models.DEFAULT):
            return ready or models.DEFAULT
        ranked = self.ranked()
        if not ranked and FACTORY in self.extra and self.on(FACTORY):
            return FACTORY  # only enabled model, even during its cooldown; never wake a disabled endpoint
        return next((k for k in ranked if self.why_not(k) is None), ranked[0] if ranked else models.DEFAULT)

    def preselected(self) -> str:
        """The model the selector starts on: the first choice, or the one that answers when it does not."""
        if self.local:
            return self.served
        first = self.first_choice()
        if self.why_not(first) is None:
            return first
        return self.alternative(first) or (models.DEFAULT if self.on(models.DEFAULT) else first)

    def public(self, *, hosted_state: str | None = None) -> list[dict]:
        if self.default is None:
            return []
        out = []
        start = self.preselected()
        for key, m in models.REGISTRY.items():
            if key in models.EXTERNAL_KEYS and self.backend(key) is None:
                continue
            # preselected() already checked the priority chain. Listing a hidden
            # backup must not start a paused replica or delay the health response.
            why = self.why_not(key, cached=not self.choice and key != start)
            if key == FACTORY and key != start and why is None:
                why = "disabled"  # shown as a reserve; manual selection cannot override the priority chain
            # With a single hosted backend the health probe belongs to endpoint.model_state,
            # not this selector. Reuse its observation for display without probing or changing routing.
            if (hosted_state == "down" and not self.local and not self.extra
                    and key == models.DEFAULT and why is None):
                why = "down"
            out.append(models.public(m, available=why is None, reason=why,
                                     default=key == start,
                                     context=getattr(self.backend(key), "served_context", None)))
        return out

    # ---- one turn
    def choose(self, asked: str | None) -> tuple[str, str | None]:
        """(the key that answers, the notice code or None). No ``model`` sent: the default, silently."""
        if asked in EXPLICIT_KEYS:
            return asked, "model_unavailable" if self.why_not(asked) else None
        if asked == FACTORY or (not self.choice and not self.local):
            asked = None  # the priority system chooses (a page that still sends a model is not followed)
        if not asked and self.preferred:
            asked = self.preferred  # an evaluation run (BIRD_MODEL_EVAL): checked as if the page had sent it
        if asked and not models.known(asked):
            asked, code = models.DEFAULT, "model_unknown"
        else:
            asked, code = asked or self.first_choice(), None
        if self.why_not(asked) is None:
            return asked, code
        # the chosen model cannot answer now: the one that can (only one of them is up), else the default, which
        # may still be waking up
        alt = self.alternative(asked)
        if alt is not None:
            return alt, code or "model_unavailable"
        # nobody answers now: the default (it may still be waking up), or, when the owner switched it off, the first
        # model switched on (its own waking state, never the default woken behind the owner's back)
        last = models.DEFAULT if self.local or self.on(models.DEFAULT) else self.first_choice()
        return last, code or ("model_unavailable" if asked != last else None)

    def bound(self, token: str, secret: bytes, current: str, binding_of) -> str:
        """The model a signed state (a confirmation, a plan, a long task's next slice) was issued by, when it is one
        of ours and still configured; else ``current``. A confirmation is never refused because the selector moved
        meanwhile: the model that asked finishes its own action."""
        from birds.web import tokens

        try:
            bind = (tokens.verify(token, secret) or {}).get("bind")
        except Exception:  # noqa: BLE001 - the turn's own verification says why, with its stable code
            return current
        for key in (models.DEFAULT, *self.extra):
            if key in EXPLICIT_KEYS and current != key:
                continue  # a signed plan cannot opt the next request into a paid model
            b = self.backend(key)
            if b is not None and self.on(key) and binding_of(b) == bind:  # never a model switched off since
                return key
        return current

    def backend(self, key: str):
        if key in models.EXTERNAL_KEYS and (self.local or self.default is None):
            return None
        if key in EXPLICIT_KEYS and not self.choice:
            return None
        if key == models.DEFAULT or (self.local and key == self.served):
            return self.default
        return self.extra.get(key)

    def current(self):
        """The backend of the model a new conversation starts on, for the side features (agents of Bird AI Studio,
        commit messages, knowledge datasets, memory): the priority model, never a probe of the default's machine
        while a higher model answers or starts."""
        if self.local:
            return self.default
        key = self.extra_ready() or self.extra_starting()
        if key == FACTORY:
            return None  # background work cannot silently export data through the chat backup
        if key:
            return self.extra.get(key)
        if not self.on(models.DEFAULT):  # the default switched off in the console: the first model switched on
            return next((self.extra[k] for k in self.ranked()), None)
        return self.default

    def with_recovery(self, admitted, key, offer, refresh, emit, cancel, *, pinned=False):
        """One inference recovery on the admitted Bird product. Never restart backend.run or tools.

        The dynamic catalogue and explicitly selected partners are outside this policy. No
        in-flight transfer from an internal model to a third party. An anonymous trial can
        only reconnect to its already displayed route.
        """
        full, fast = models.BIRD_35B.key, models.BIRD_35B_FAST.key
        if self.local or key not in BIRD_ROUTES or not isinstance(admitted.llm, models.TurnClient):
            return admitted
        primary = admitted.llm.current

        def authorised():
            # A backup may have been switched off since admission. An unavailable
            # control plane must not silently authorise a new transfer.
            try:
                self.switch.enabled(fresh=True)
            except SwitchUnavailable:
                return False
            if cancel.is_set() or not self.on(key):
                return False
            if offer is None:
                return key == FACTORY
            current = refresh()
            return bool(current and current.get("remaining_micros", 0) > 0 and
                        all(current.get(k) == offer[k] for k in ("uid", "plan_id", "version", "month", "rates")))

        def recover(error, deadline):
            # A read/write timeout, a partial SSE stream, or a gateway timeout can follow
            # a billable generation. Absence of visible text alone is not enough.
            rejected = (error.kind in ("server", "endpoint_down", "waking")
                        and error.status in (429, 502, 503))
            if not (error.unsent or rejected) or cancel.is_set():
                return None
            if deadline is not None and time.monotonic() + 2 >= deadline:
                return None
            if not authorised():
                return None
            if offer and not pinned and _compatible_price(offer, key):
                for candidate in (full, fast):
                    if candidate == key or not self.on(candidate):
                        continue
                    target = self.backend(candidate)
                    status = self.status.get(candidate)
                    if target is None or status is None or target.llm is primary:
                        continue
                    if not _compatible_replica(primary, key, target, candidate):
                        continue
                    # Only use a confirmed live route. Never probe a disabled endpoint.
                    if status.get() == "ready" and not _refreshing(status) and self.on(candidate):
                        if cancel.is_set() or deadline is not None and time.monotonic() + 1 >= deadline:
                            return None
                        return candidate, _BirdReplica(target.llm) if key == FACTORY else target.llm
            if key != FACTORY:
                return None  # dedicated clients already have their own bounded retry
            delay = max(1, error.retry_after or 0)
            if delay > 5 or deadline is not None and time.monotonic() + delay + 2 >= deadline:
                return None
            if cancel.wait(delay) or not self.on(key):
                return None
            # Same fixed HF router, credentials, profile and rate. No choice of a
            # subprovider via a prompt, custom suffix, URL override or redirect.
            return key, primary

        def switched(_why):
            other = turn.llm.answered_by
            if other != key and key in self.status:
                self.status[key].note("down")
            emit(notice("model_retry" if other == key else "model_fallback", key, other))

        turn = copy.copy(admitted)
        turn.llm = models.TurnClient(primary, None, key, key, on_switch=switched, recover=recover)
        # Keep the original capability and tool set. The normal TurnClient fallback
        # binds to the old 4B renderer, which would strip the structured chat payload.
        return turn

    def for_turn(self, key: str, emit=None, *, allow_fallback: bool = True):
        """The backend for one turn (a shallow copy with its own TurnClient for a model other than the default)."""
        if (key == FACTORY or not allow_fallback) and not self.on(key):
            # A paid turn must not evaluate current() or wake a different model.
            return self.current() if allow_fallback else None
        base = self.backend(key)
        if key in EXPLICIT_KEYS and (base is None or base is self.default or self.why_not(key)):
            return None  # fail closed before admission, never silently change provider
        if base is None:
            return self.default if allow_fallback else None
        # a second model falls back to the default when it fails before anything was shown; the default's own turn
        # is plain (its prompts are rendered for it alone): when it is down, choose() already sent the turn to the
        # model that answers
        if key == models.DEFAULT or base is self.default:
            return self.default
        other = self.next_after(key) if allow_fallback else None
        status = self.status.get(key)

        def switched(why: str) -> None:
            if status is not None and why in ("unreachable", "endpoint_down", "unknown_model", "wrong_route",
                                              "unauthorized"):  # fmt: skip
                status.note("paused" if turn.llm.switched_paused else "down")
            if emit is not None:
                emit(notice("model_fallback", key, other))

        turn = copy.copy(base)
        fb = self.backend(other) if other is not None else None
        fallback = fb.llm if fb is not None else None  # None: no fallback, the chosen model's own error is shown
        turn.llm = models.TurnClient(base.llm, fallback, key, other or key, on_switch=switched)
        if hasattr(getattr(turn, "tok", None), "bound"):  # after a fallback, prompts are rendered for the model really reached
            turn.tok = turn.tok.bound(turn.llm)
        return turn


class _BirdReplica:
    """Preserve the admitted tools and messages, update the server identity and thinking boundary."""

    def __init__(self, client):
        self._client = client

    def __getattr__(self, name):
        return getattr(self._client, name)

    def generate(self, prompt, *args, **kwargs):
        chat = getattr(prompt, "chat", None)
        if chat:
            messages = list(chat["messages"])
            text = str(prompt)
            for i, message in enumerate(messages):
                if message.get("role") != "system":
                    continue
                content = message.get("content")
                for lang, previous in models.BIRD_35B_FACTORY.identity.items():
                    if isinstance(content, str) and previous in content:
                        identity = self.model_spec.identity[lang]
                        messages[i] = {**message, "content": content.replace(previous, identity, 1)}
                        text = text.replace(previous, identity, 1)
                        break
                break
            rendered = models.Rendered(text)
            rendered.expects_think_close = getattr(prompt, "expects_think_close", False)
            rendered.chat = {**chat, "messages": messages,
                             "kwargs": self.model_spec.template_kwargs(rendered.expects_think_close)}
            prompt = rendered
        return self._client.generate(prompt, *args, **kwargs)


def _compatible_price(offer, key):
    """The admitted rate applies to every call of this turn, including a signed continuation.

    A replica must have the same or higher published rates across all three components.
    Bird absorbs any difference. Never overcharge for a less expensive fallback, nor
    mix separate tariffs inside a single cumulative receipt.
    """
    from .cloud_usage import rate_id

    def prices(rate):
        return rate["input_micros"], rate["output_micros"], rate.get("cached_input_micros", rate["input_micros"])

    rates = offer["rates"]
    old, new = rates.get(rate_id(key)), rates.get("bird35")
    return bool(old and new and old.get("enabled") and new.get("enabled")
                and all(a <= b for a, b in zip(prices(old), prices(new), strict=True)))


def _compatible_replica(primary, key, target, candidate):
    old, new = models.spec_of(primary), models.spec_of(target.llm)
    if not old or old.key != key or not new or new.key != candidate:
        return False
    if not new.tool_loop or not new.vision or not target.images or old.template != new.template:
        return False
    if getattr(target.llm, "route", None) != "chat" or not getattr(target.llm, "chat_ok", True):
        return False

    def window(llm, spec):
        return min(spec.context_tokens, getattr(llm, "context_limit", None) or spec.context_tokens,
                   getattr(llm, "served_context", None) or spec.context_tokens)

    return window(target.llm, new) >= window(primary, old) and new.max_tokens >= old.max_tokens


def notice(code: str, asked: str | None = None, answer: str | None = None) -> dict:
    """The page's notice: a short sentence (FR/EN) and the model that answers instead (``answer``, the default
    when not said)."""
    d = models.spec(answer if models.known(answer) else models.DEFAULT)
    name = models.REGISTRY[asked].label if models.known(asked) else ""
    words = {
        "model_retry": ("Connexion à {d} interrompue. Bird reprend l’étape en cours.",
                        "Connection to {d} interrupted. Bird is resuming the current step."),
        "model_unknown": ("Ce modèle n'existe pas : {d} vous répond.", "This model does not exist: {d} answers you."),
        "model_unavailable": ("{m} n'est pas disponible pour le moment : {d} vous répond.",
                              "{m} is not available right now: {d} answers you."),
        "model_fallback": ("{m} ne répond pas : {d} prend le relais pour ce message.",
                           "{m} is not answering: {d} takes over for this message."),
    }[code]  # fmt: skip
    if code == "model_fallback" and d.label == name:
        words = ("Bird reprend l’étape en cours sur une autre instance de {d}.",
                 "Bird is resuming the current step on another {d} instance.")
    return {"type": "notice", "code": code, "model_id": d.key, "model_label": d.label,
            "message": {"fr": words[0].format(m=name, d=d.label), "en": words[1].format(m=name, d=d.label)}}  # fmt: skip


def build_extra(s, harness_config, fetch_client) -> dict:
    """{key: HarnessBackend} for each model other than the default with an endpoint configured (Settings)."""
    from birds.harness import CompletionsClient, answer_cache
    from birds.harness.template import TemplateTokenizer
    from birds.web.backends import HarnessBackend

    out = {}
    for key, epnt in (getattr(s, "model_endpoints", None) or {}).items():
        m = models.REGISTRY.get(key)
        if m is None or key == models.DEFAULT:
            continue
        if key in EXPLICIT_KEYS and not getattr(s, "model_choice", False):
            continue
        if key in models.EXTERNAL_KEYS:
            if (not (epnt.api_key or "").strip() or epnt.base_url != models.FACTORY_BASE_URL
                    or epnt.model != m.served or epnt.route != "chat" or epnt.context != m.context_tokens):
                continue
            from birds.harness.factory import ExplicitClient, FactoryClient

            llm = (ExplicitClient(key, epnt.api_key, timeout=s.max_seconds) if key in EXPLICIT_KEYS
                   else FactoryClient(epnt.api_key, timeout=s.max_seconds))
        else:
            llm = CompletionsClient(epnt.base_url, epnt.model, epnt.api_key, timeout=s.max_seconds)
        llm.model_spec = m  # its thinking kwargs on the chat route, its sampling for the answers (models.sampling_of)
        llm.route = epnt.route  # raw | chat | auto (models.ModelSpec.route, BIRD_MODEL_35B_ROUTE)
        llm.served_context = epnt.context  # what the deployment says it serves (read by codearms.think_room only)
        if epnt.context:
            # the context the engine serves, known from the start: no refused request to learn it (llm.py; its
            # characters per token are then read from the endpoint's own answers)
            llm.context_limit = epnt.context
        if key not in models.EXTERNAL_KEYS:
            llm = answer_cache.wrap(llm, s)
        cfg = {**harness_config(s), **m.config()}
        if epnt.context:  # the context this endpoint is said to serve (e.g. BIRD_MODEL_35B_FAST_CONTEXT)
            cfg["context_tokens"] = int(epnt.context)
        # the Consommation panel: this model's own figures, or none (« estimation à venir »), never the 4B's
        cfg.update(models.energy_config(m), measure_gpu=False)
        b = HarnessBackend(llm, models.tokenizer_for(TemplateTokenizer(), m, own=models.template_of(m)), kind="completions", model=epnt.model,
                           config=cfg, http=fetch_client(s), history_tokens=m.history_tokens,
                           msg_cap_tokens=m.history_msg_tokens, cache_isolation=s.cache_isolation)  # fmt: skip
        if epnt.context:
            # the history budget holds in that context, beside the system message (measured) and the answer
            b.system_tokens = system_tokens(b)
            b.history_tokens, b.msg_cap_tokens = models.fit_history(m, epnt.context, b.system_tokens)
        b.canvas = s.canvas
        b.history_facts = s.history_facts
        b.model_key = key
        if key in EXPLICIT_KEYS:
            b.images = m.vision  # no implicit OCR call to a text-only route for scanned PDFs
        b.served_context = epnt.context
        out[key] = b
    return out


def system_tokens(b) -> int:
    """The system message the agent sends with every step, its full tool catalogue and the model's identity, in
    tokens: rendered with the backend's own template (the longer of FR and EN), at ``CHARS_PER_TOKEN``."""
    import tempfile
    from pathlib import Path

    from birds.harness import Agent, Config
    from birds.render import prompt as render_prompt
    from birds.sources.identity import DEFAULT_SYSTEM

    agent = Agent(b.llm, b.tok, Config(workspace=Path(tempfile.gettempdir()), audit_file=None, **b.config),
                  http=b.http, search=b.search)  # fmt: skip
    longest = max(len(str(render_prompt(b.tok, [{"role": "system", "content": DEFAULT_SYSTEM[lang]},
                                                {"role": "user", "content": ""}], agent.tools, True)))
                  for lang in ("fr", "en"))  # fmt: skip
    return int(longest / CHARS_PER_TOKEN) + 1


class Following:
    """A backend that is, at each use, the priority model's (``Hosted.current``): what the side features hold instead
    of the default model's backend, so that using them never wakes a paused machine while Bird 35B answers."""

    def __init__(self, get):
        self._get = get

    def snapshot(self):
        return self._get()

    def __getattr__(self, name):
        return getattr(self._get(), name)
