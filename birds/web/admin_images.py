"""« Génération d'image — endpoints »: the owner's page /admin/images (docs/IMAGES.md, docs/ADMIN.md).

Which image endpoint Bird asks its pictures from: the list (label, kind, base address, model, the NAME of the
environment variable that holds the key, enabled, default), add / edit / disable / choose the default / remove, and
« Tester » (one small picture, shown with its time, or the error in plain words).

- Behind the admin session (``adm.gate``: 404 while the console is closed, 401 signed out; a write also wants the same
  origin and the ``X-Bird-Admin`` header). Every action leaves one audit line.
- A key is never typed, stored, returned or logged here: an entry names an environment variable (``HF_TOKEN`` or
  ``BIRD_IMAGE_*``), and the page only says whether that variable is set on this instance.
- An address is checked by the egress rules when it is saved (https, a public address, not on the deny list) and
  again at every call (birds/harness/imagegen.py).
- The list is one row of ``bird.app_settings`` (deploy/supabase/migrations/0021_image_endpoints.sql), read at most
  every 30 seconds by every instance; without Bird's database it stays in this process. Nothing stored: the
  environment's configuration applies (``BIRD_IMAGE_*``), else the built-in default.
"""

from __future__ import annotations

import base64
import dataclasses
import hashlib
import json
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Annotated

import httpx
from fastapi import Request
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, ConfigDict, Field

from birds.harness import guard
from birds.harness import imagegen as IG
from birds.web import cloud_pricing

TTL_S = 30.0
READ_TIMEOUT_S = 4.0
TEST_GAP_S = 8.0  # between two « Tester »: each one is a real, paid picture
TEST_PER_HOUR = 20  # and no more than this per hour on this instance (a stolen session cannot run up the bill)
TEST_PROMPT = "a small paper bird on a wooden desk, soft morning light"
ASSETS_DIR = Path(__file__).with_name("admin_images_static")
ASSETS = {"admin-images.js": "text/javascript", "admin-images.css": "text/css"}
PAGE_HEADERS = {"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow, noarchive"}


class StoreUnavailable(Exception):
    pass


class Endpoints:
    """The stored list. ``rpc(name, args)`` reaches Bird's database with the secret key; without it the list stays in
    this process. ``get`` never raises (the chat's path reads it)."""

    def __init__(self, *, ttl: float = TTL_S, monotonic=time.monotonic):
        self.ttl, self.monotonic = ttl, monotonic
        self.rpc: Callable[[str, dict], object] | None = None
        self._value: list[dict] | None = None
        self._at = -1e18
        self._gen = 0  # one more at each write: a read started before a write never puts the older list back
        self.reachable = True
        self._lock = threading.Lock()

    def attach(self, rpc) -> None:
        self.rpc = rpc
        self._at = -1e18

    @property
    def shared(self) -> bool:
        return self.rpc is not None

    @staticmethod
    def _read(out) -> list[dict] | None:
        if not isinstance(out, dict) or "endpoints" not in out:
            raise StoreUnavailable("unexpected answer")
        got = out.get("endpoints")
        if got is None:
            return None
        if not isinstance(got, list) or not all(isinstance(r, dict) for r in got):
            raise StoreUnavailable("unexpected answer")
        return got

    def get(self, *, fresh: bool = False) -> list[dict] | None:
        rpc = self.rpc
        if rpc is None:
            return self._value
        with self._lock:
            if not fresh and self.monotonic() - self._at < self.ttl:
                return self._value
            self._at = self.monotonic()  # one read per TTL, even when it fails
            gen = self._gen
        try:
            value = self._read(rpc("bird_image_endpoints", {"op": "get", "value": None}))
        except Exception:  # noqa: BLE001 - the last list seen stays; never an error on the chat's path
            self.reachable = False
            return self._value
        with self._lock:
            self.reachable = True
            if gen == self._gen:
                self._value = value
            return self._value

    def set(self, rows: list[dict] | None) -> None:
        """Replace the list (None: nothing stored, the environment decides again)."""
        if self.rpc is not None:
            try:
                value = self._read(self.rpc("bird_image_endpoints", {"op": "set", "value": rows}))
                if value != rows:
                    raise StoreUnavailable("unconfirmed image endpoints")
            except Exception:  # noqa: BLE001 - the store's words never go upward
                self.reachable = False
                raise StoreUnavailable("store unreachable") from None
            self.reachable = True
        else:
            value = rows
        with self._lock:
            self._value, self._at, self._gen = value, self.monotonic(), self._gen + 1


Rate = Annotated[int, Field(strict=True, ge=1, le=IG.MAX_RATE_MICROS)]


class Rates(BaseModel):
    """All four keys are required. Two nulls restore the route's automatic rate."""
    model_config = ConfigDict(extra="forbid")
    cost_micros: Rate | None
    price_micros: Rate | None
    edit_cost_micros: Rate | None
    edit_price_micros: Rate | None


class RateChange(Rates):
    previous: Rates
    rate_revision: str = Field(pattern=r"^[a-f0-9]{32}$")


def _rate_revision(row):
    # A provider change invalidates an open price editor even if both prices
    # were automatic. Labels, priority and availability can change independently.
    route = [row.get(k) for k in ("id", "kind", "model", "provider", "base_url", "key_env")]
    return hashlib.sha256(json.dumps(route).encode()).hexdigest()[:32]


class EndpointBody(BaseModel):
    """One entry as the page sends it. No field can carry a key (extra fields are refused)."""

    model_config = ConfigDict(extra="forbid")
    label: str = Field(max_length=120)
    kind: str = Field(max_length=24)
    base_url: str = Field(default="", max_length=400)
    model: str = Field(default="", max_length=200)
    key_env: str = Field(default=IG.DEFAULT_KEY_ENV, max_length=80)
    enabled: bool = True
    provider: str = Field(default="", max_length=60)
    steps: int = Field(default=0, ge=0, le=100)
    license: str = Field(default="", max_length=60)
    cost_micros: Rate | None = None
    price_micros: Rate | None = None
    edit_cost_micros: Rate | None = None
    edit_price_micros: Rate | None = None


def _check_margin(store: Endpoints, ep: IG.Endpoint) -> None:
    """Check prices in effect, including either operation restored to its automatic rate.

    clean_endpoint already enforces the local floor. A shared install also checks
    the current BirdCloud bundles and top-up fees, without contacting the provider.
    """
    if store.rpc is None:
        return
    rates = _rate_defaults(ep) | ep.public()
    pairs = [(rates[c], rates[p]) for c, p in IG.RATE_PAIRS if c in rates]
    if not pairs:
        return
    try:
        result = store.rpc("bird_cloud_pricing", {"op": "read", "p": {}})
        if result.get("ok") is not True:
            raise StoreUnavailable
        book = cloud_pricing.StoredPrice.model_validate(result["pricing"])
    except Exception:  # noqa: BLE001 - never echo database errors or accept an unverifiable price
        raise StoreUnavailable from None
    for cost, price in pairs:
        if not cloud_pricing.image_margin(book, cost, price):
            raise ValueError("image_margin")


class FlagBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


def _rate_defaults(ep: IG.Endpoint) -> dict:
    """Illustrate automatic rates only for known routes, without storing them as overrides."""
    from birds.web.image_costs import estimate_image_cost

    base = dataclasses.replace(ep, enabled=True, **{key: None for pair in IG.RATE_PAIRS for key in pair})
    rates = {}
    for index, target in enumerate((base, IG.edit_endpoint(base))):
        if target is None:
            continue
        route = IG.ImageRoute.of(target, is_edit=bool(index))
        example = estimate_image_cost(route, provider="fal-ai", width=1024, height=1024)
        if example and example.operation == ("edit" if index else "generate"):
            cost, price = IG.RATE_PAIRS[index]
            rates[cost] = example.cost_usd_micros
            rates[price] = example.amount_micros
    return rates


def _endpoint_view(ep: IG.Endpoint) -> dict:
    row, defaults = ep.public(), _rate_defaults(ep)
    state = {}
    for operation, (key, _) in zip(("generate", "edit"), IG.RATE_PAIRS, strict=True):
        state[operation] = "custom" if key in row else "automatic" if key in defaults else "missing"
    if IG.edit_endpoint(dataclasses.replace(ep, enabled=True)) is None:
        state["edit"] = "unsupported"
    return {**row, "model_label": ep.model_label, "key_set": bool(IG.key_of(ep)),
            "rate_defaults": defaults, "pricing": state, "rate_revision": _rate_revision(row)}


def view(store: Endpoints, *, fresh: bool = False) -> dict:
    store.get(fresh=fresh)
    rows, source = IG.endpoints()
    act = IG.active()
    return {
        "endpoints": [_endpoint_view(e) for e in rows],
        "source": source,  # console | env | default | off
        "active": act.id if act is not None else None,
        "kinds": [{"id": k, "fr": IG.KIND_LABEL[k][0], "en": IG.KIND_LABEL[k][1]} for k in IG.KINDS],
        "default_key_env": IG.DEFAULT_KEY_ENV, "hf_router": IG.HF_ROUTER, "max": IG.MAX_ENDPOINTS,
        "shared": store.shared, "reachable": store.reachable, "check_s": int(TTL_S),
    }  # fmt: skip


def register(app, s, adm, accounts=None, *, api_error, audit, rpc=None, http_factory=None) -> Endpoints:
    """The store (installed as imagegen's first source) and the page's routes. ``http_factory``: tests."""
    store = app.state.image_endpoints = Endpoints()
    db = getattr(accounts, "auth", None)
    if rpc is None and db is not None:
        rpc = lambda n, a: db.rpc(n, a, timeout=READ_TIMEOUT_S)  # noqa: E731
    if rpc is not None:
        store.attach(rpc)
    IG.install(store.get)
    last_test = [-1e18]
    recent_tests: list[float] = []
    test_lock = threading.Lock()
    write_lock = threading.Lock()

    def closed():
        return api_error(404, "not_found", "not found")

    def bad(code: str):
        return api_error(422, code, MESSAGES.get(code, "this entry is not valid"))

    def current() -> list[dict]:
        """The list an edit starts from: the one in force (the first edit copies the environment's into the store)."""
        store.get(fresh=True)
        if store.shared and not store.reachable:
            raise api_error(503, "unavailable", "could not read current image settings")
        rows, _ = IG.endpoints()
        return [e.public() for e in rows]

    def save(rows: list[dict], via: str, action: str, eid: str, *, previous=None, check_price=True) -> dict:
        try:
            endpoints = IG.clean_list(rows, resolve=False)
            if check_price:
                _check_margin(store, next(e for e in endpoints if e.id == eid))
            clean = [e.public() for e in endpoints]
        except StoreUnavailable:
            audit(action, via, False, public={"endpoint": eid})
            raise api_error(503, "unavailable", "could not verify pricing") from None
        except ValueError as e:
            audit(action, via, False, public={"endpoint": eid})
            raise bad(str(e)) from None
        try:
            with write_lock:
                if previous is not None and current() != previous:
                    audit(action, via, False, public={"endpoint": eid})
                    raise api_error(409, "conflict", "image settings changed, refresh before saving")
                store.set(clean)
        except StoreUnavailable:
            audit(action, via, False, public={"endpoint": eid})
            raise api_error(503, "unavailable", "the database did not answer, try again shortly") from None
        audit(action, via, True, public={"endpoint": eid})
        return view(store)

    def check_id(eid: str) -> str:
        eid = (eid or "").strip().lower()
        if not IG._ID.fullmatch(eid):
            raise closed()
        return eid

    # --- the page and its two files
    @app.get("/admin/images", include_in_schema=False)
    def admin_images_page() -> HTMLResponse:
        if not adm.open:
            raise closed()
        return HTMLResponse(PAGE, headers=PAGE_HEADERS)

    @app.get("/admin/images/assets/{name}", include_in_schema=False)
    def admin_images_asset(name: str):
        if not adm.open or name not in ASSETS:
            raise closed()
        return FileResponse(ASSETS_DIR / name, media_type=ASSETS[name], headers=PAGE_HEADERS)

    # --- the list
    @app.get("/api/admin/images", include_in_schema=False)
    def admin_images(request: Request) -> dict:
        adm.gate(request)
        return view(store, fresh=True)

    @app.patch("/api/admin/images/{eid}/rates", include_in_schema=False)
    def admin_image_rates(eid: str, body: RateChange, request: Request) -> dict:
        """Only rate keys may change. Never round-trip an address or credential setting."""
        p = adm.gate(request, write=True)
        eid = check_id(eid)
        rows = current()
        old = next((r for r in rows if r["id"] == eid), None)
        if old is None:
            raise closed()
        if _rate_revision(old) != body.rate_revision or any(
                old.get(key) != value for key, value in body.previous.model_dump().items()):
            audit("image_rates", p["via"], False, public={"endpoint": eid})
            raise api_error(409, "conflict", "image provider or prices changed, refresh before saving")
        try:
            rates = body.model_dump(exclude={"previous", "rate_revision"})
            updated = IG.clean_endpoint(old | rates, resolve=False).public()
        except ValueError as exc:
            audit("image_rates", p["via"], False, public={"endpoint": eid})
            raise bad(str(exc)) from None
        return save([updated if r["id"] == eid else r for r in rows], p["via"], "image_rates", eid, previous=rows)

    @app.put("/api/admin/images/{eid}", include_in_schema=False)
    def admin_image_put(eid: str, body: EndpointBody, request: Request) -> dict:
        """Add (a new id) or edit (a known one). The address goes through the egress rules now."""
        p = adm.gate(request, write=True)
        eid = check_id(eid)
        rows = current()
        old = next((r for r in rows if r["id"] == eid), None)
        raw = {"id": eid, **body.model_dump(), "default": bool(old and old["default"])}
        try:
            inherited = False
            for pair in IG.RATE_PAIRS:
                # Older clients omit both fields. Two explicit nulls restore automatic pricing.
                supplied = body.model_fields_set.intersection(pair)
                if len(supplied) == 1:
                    raise ValueError("bad_rates")
                if not supplied and old:
                    raw.update({name: old.get(name) for name in pair})
                    inherited |= pair[0] in old
            entry = IG.clean_endpoint(raw, resolve=True).public()
            if inherited and _rate_revision(old) != _rate_revision(entry):
                raise ValueError("bad_rates")
        except ValueError as e:
            audit("image_endpoint", p["via"], False, public={"endpoint": eid})
            raise bad(str(e)) from None
        updated = [entry if r["id"] == eid else r for r in rows] if old else [*rows, entry]
        if len(updated) > IG.MAX_ENDPOINTS:
            raise bad("bad_list")
        return save(updated, p["via"], "image_endpoint", eid, previous=rows)

    @app.post("/api/admin/images/{eid}/enabled", include_in_schema=False)
    def admin_image_enabled(eid: str, body: FlagBody, request: Request) -> dict:
        p = adm.gate(request, write=True)
        eid = check_id(eid)
        rows = current()
        if not any(r["id"] == eid for r in rows):
            raise closed()
        updated = [{**r, "enabled": body.enabled} if r["id"] == eid else r for r in rows]
        return save(updated, p["via"], "image_endpoint_on" if body.enabled else "image_endpoint_off", eid,
                    previous=rows, check_price=body.enabled)

    @app.post("/api/admin/images/{eid}/default", include_in_schema=False)
    def admin_image_default(eid: str, request: Request) -> dict:
        p = adm.gate(request, write=True)
        eid = check_id(eid)
        rows = current()
        one = next((r for r in rows if r["id"] == eid), None)
        if one is None:
            raise closed()
        if not one["enabled"]:
            audit("image_endpoint_default", p["via"], False, public={"endpoint": eid})
            raise bad("default_disabled")
        return save([{**r, "default": r["id"] == eid} for r in rows], p["via"], "image_endpoint_default", eid,
                    previous=rows)

    @app.delete("/api/admin/images/{eid}", include_in_schema=False)
    def admin_image_delete(eid: str, request: Request) -> dict:
        p = adm.gate(request, write=True)
        eid = check_id(eid)
        rows = current()
        if not any(r["id"] == eid for r in rows):
            raise closed()
        return save([r for r in rows if r["id"] != eid], p["via"], "image_endpoint_delete", eid,
                    previous=rows, check_price=False)

    @app.post("/api/admin/images/reset", include_in_schema=False)
    def admin_images_reset(request: Request) -> dict:
        """Forget the stored list: the environment's configuration (or the built-in default) applies again."""
        p = adm.gate(request, write=True)
        try:
            store.set(None)
        except StoreUnavailable:
            audit("image_endpoints_reset", p["via"], False)
            raise api_error(503, "unavailable", "the database did not answer, try again shortly") from None
        audit("image_endpoints_reset", p["via"], True)
        return view(store)

    # --- « Tester »: one small picture from that endpoint, now
    @app.post("/api/admin/images/{eid}/test", include_in_schema=False)
    def admin_image_test(eid: str, request: Request) -> dict:
        p = adm.gate(request, write=True)
        eid = check_id(eid)
        store.get(fresh=True)
        ep = next((e for e in IG.endpoints()[0] if e.id == eid), None)
        if ep is None:
            raise closed()
        if not IG.key_of(ep):
            audit("image_endpoint_test", p["via"], False, public={"endpoint": eid})
            return {"ok": False, "code": "no_key", "key_env": ep.key_env}
        with test_lock:
            now = time.monotonic()
            if now - last_test[0] < TEST_GAP_S:
                raise api_error(429, "too_fast", "one test at a time, try again in a few seconds")
            recent_tests[:] = [t for t in recent_tests if now - t < 3600.0]
            if len(recent_tests) >= TEST_PER_HOUR:
                raise api_error(429, "too_many", "too many tests this hour, try again later")
            last_test[0] = now
            recent_tests.append(now)
        width, height = IG.TEST_SIZE
        ask = IG.Ask(prompt=TEST_PROMPT, width=width, height=height, seed=1, steps=ep.steps or IG.TEST_STEPS)
        http = http_factory() if http_factory is not None else httpx.Client(follow_redirects=False)
        try:
            # the deployment's own egress setting (BIRD_PIN_DNS), as for the chat's tool
            cfg = dataclasses.replace(IG._egress_cfg(), pin_dns=bool(getattr(s, "pin_dns", True)))
            made = IG.generate(ep, ask, http, cfg)
            data, w, h = IG.encode(made.raw, {"bird": IG.META_VERSION, "title": "test", "ai_generated": True})
        except IG.ImageError as e:
            audit("image_endpoint_test", p["via"], False, public={"endpoint": eid, "code": e.code})
            return {"ok": False, "code": e.code, "detail": guard.redact(str(e))[:300]}
        except guard.Blocked:
            audit("image_endpoint_test", p["via"], False, public={"endpoint": eid, "code": "blocked"})
            return {"ok": False, "code": "url_not_allowed"}
        finally:
            http.close()
        audit("image_endpoint_test", p["via"], True, public={"endpoint": eid})
        return {"ok": True, "seconds": made.seconds, "attempts": made.attempts, "provider": made.provider,
                "width": w, "height": h, "bytes": len(data), "mime": "image/jpeg",
                "data": base64.b64encode(data).decode("ascii")}  # fmt: skip

    return store


# what a refused entry says (English, for the API; the page has its own FR/EN sentence per code)
MESSAGES = {
    "bad_entry": "this entry is not valid",
    "unknown_field": "an entry never carries a key: name the environment variable that holds it",
    "bad_id": "the id is 1 to 32 lowercase letters, digits or hyphens",
    "bad_kind": "kind is hf_providers, openai_images or hf_endpoint",
    "bad_label": "a label is needed",
    "bad_model": "the model id is not valid",
    "bad_key_env": "the key's variable is HF_TOKEN or a name starting with BIRD_IMAGE_",
    "bad_url": "the address is not a valid https address",
    "https_only": "the address must start with https://",
    "cannot_resolve": "this host name does not resolve",
    "url_not_allowed": "this address is not allowed (private or blocked by the egress rules)",
    "key_host": "HF_TOKEN is only sent to Hugging Face; give another service its own BIRD_IMAGE_* variable",
    "bad_provider": "the provider name is not valid for this kind",
    "bad_steps": "steps is a number from 0 to 100",
    "bad_rates": "specify a positive supplier cost and credit price together, or clear both",
    "image_margin": "supplier cost must not exceed 17.8% of the credit price and BirdCloud must retain a 60% margin",
    "bad_flag": "enabled and default are true or false",
    "bad_list": "at most 12 endpoints",
    "duplicate_id": "this id is already used",
    "default_disabled": "enable this endpoint before making it the default",
}

PAGE = """<!doctype html>
<html lang="fr">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
    <meta name="color-scheme" content="light dark" />
    <meta name="robots" content="noindex, nofollow, noarchive" />
    <meta name="referrer" content="no-referrer" />
    <title>birdimage · Administration</title>
    <link rel="icon" href="/static/brand/favicon.svg" type="image/svg+xml" />
    <link rel="stylesheet" href="/admin/assets/admin.css" />
    <link rel="stylesheet" href="/admin/images/assets/admin-images.css" />
    <script src="/static/theme.js"></script>
    <script type="module" src="/admin/images/assets/admin-images.js"></script>
  </head>
  <body>
    <a class="skip" href="#main">Aller au contenu</a>
    <header class="top">
      <div class="brand">
        <span class="wordmark">Bird</span>
        <span class="pill" id="pill">Administration</span>
      </div>
      <div class="top-actions">
        <a class="btn btn-quiet" id="back" href="/admin">← Console</a>
        <button id="btn-lang" class="btn btn-quiet" type="button" lang="en">English</button>
      </div>
    </header>
    <main id="main" tabindex="-1">
      <p class="loading" id="boot" role="status">Chargement…</p>
    </main>
    <div id="toast" class="toast" role="status" aria-live="polite"></div>
  </body>
</html>
"""
