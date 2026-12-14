"""Image generation: the deployment's image endpoints, one guarded call, the day's allowance, the picture's own
metadata (docs/IMAGES.md). The tool is birds/harness/tools/image.py; the owner's console is birds/web/admin_images.py.

- **Endpoints.** A list of entries ``{id, label, kind, base_url, model, key_env, enabled, default, provider, steps,
  license}``. Three kinds: ``hf_providers`` (Hugging Face Inference Providers, router.huggingface.co),
  ``openai_images`` (an OpenAI-compatible ``/images/generations``), ``hf_endpoint`` (a dedicated Hugging Face
  Inference Endpoint). The KEY is never part of an entry: an entry names the environment variable that holds it
  (``HF_TOKEN`` or ``BIRD_IMAGE_*`` only, so the console can never point another of the server's secrets at a host).
  Where the list comes from: the owner's console (``install``), else ``BIRD_IMAGE_ENDPOINTS`` (the same JSON list),
  else ``BIRD_IMAGE_KIND`` / ``_BASE_URL`` / ``_MODEL`` / ``_KEY_ENV`` / ``_LABEL`` (one entry), else the built-in
  default: Inference Providers + Qwen/Qwen-Image-2512 with ``HF_TOKEN``. ``BIRD_IMAGE=0`` switches everything off.
- **One guarded call.** Every request goes through the egress guard (``guard.check_url``: https only here, public
  addresses, the deny list; DNS pinned; no redirect followed; a wall-clock limit; a size cap). One retry on a cold
  or reset generator (connection reset, 500/502/503/504), never after a read timeout or a 429.
  Edits use only the configured gateway, re-encoded local input and inline output, without a second upload.
  Failures are typed (``ImageError.code``) and worded for birds/harness/toolerrors.py.
- **Allowance.** Per person and per day (``Caller``, bound by the web app around a turn; ``Quota``): in this process,
  and in the deployment's shared counter store when there is one. No caller bound (a script, a test): no cap.
- **Metadata.** The delivered file is re-encoded here (JPEG; nothing of the provider's bytes is trusted) and carries
  its prompt, seed, model label, date and version in its EXIF description, and the IPTC « trainedAlgorithmicMedia »
  mark in XMP: a picture made by AI says so wherever it travels. ``read_meta`` reads them back from a file of the
  conversation (the previous version of a picture), checked again: it is data, never trusted.

No model is called here and nothing is logged but counters.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import io
import json
import os
import re
import secrets
import threading
import time
from collections.abc import Callable, Mapping
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from urllib.parse import quote

import httpx

from birds.harness import guard
from birds.image_schemas import NEGATIVE_MAX, PROMPT_MAX, SEED_MAX, TITLE_MAX

KINDS = ("hf_providers", "openai_images", "hf_endpoint")
KIND_LABEL = {
    "hf_providers": ("Hugging Face Inference Providers", "Hugging Face Inference Providers"),
    "openai_images": ("API d'images compatible OpenAI", "OpenAI-compatible images API"),
    "hf_endpoint": ("Hugging Face Inference Endpoint (dédié)", "Hugging Face Inference Endpoint (dedicated)"),
}
HF_ROUTER = "https://router.huggingface.co"
HF_HUB_API = "https://huggingface.co/api/models/"
DEFAULT_MODEL = "Qwen/Qwen-Image-2512"
IMAGE_BRAND = "birdimage"
DEFAULT_KEY_ENV = "HF_TOKEN"
# Public Hub inferenceProviderMapping for Qwen/Qwen-Image-Edit-2511 (task image-to-image).
# Keep this separate from text-to-image discovery: never submit an edit to a generator.
EDIT_MODEL = "Qwen/Qwen-Image-Edit-2511"
EDIT_PROVIDER_ID = "fal-ai/qwen-image-edit-plus"
MAX_REFERENCES = 3
MAX_REFERENCE_BYTES = 8 * 1024 * 1024
MAX_REFERENCES_BYTES = 16 * 1024 * 1024
MAX_REFERENCE_UPLOAD = 900 * 1024  # three inline JPEGs including base64 stay below 4 MB
_REFERENCE = re.compile(r"data:image/(jpeg|jpg|png|webp);base64,", re.I)
# the provider's own id of a model, known in advance (no lookup on the Hub for the default entry); anything else is
# read once an hour from the Hub's « inferenceProviderMapping »
KNOWN_MAPPING = {DEFAULT_MODEL: {"fal-ai": "fal-ai/qwen-image-2512"}}
PROVIDERS = ("fal-ai", "hf-inference")  # the Inference Providers whose text-to-image contract is implemented here
MAPPING_TTL_S = 3600.0
MAX_ENDPOINTS = 12
# width x height per format, about one megapixel each, multiples of 16
SIZES = {"square": (1024, 1024), "landscape": (1216, 832), "portrait": (832, 1216), "wide": (1344, 768),
         "tall": (768, 1344)}  # fmt: skip
TEST_SIZE = (512, 512)  # the console's « Tester »: one small picture
TEST_STEPS = 20
MAX_ANSWER_BYTES = 24_000_000  # a provider's answer (a base64 picture in JSON)
MAX_PIXELS = 4096 * 4096
JPEG_QUALITY = 90
TIMEOUT_S = 75.0
RETRY_WAIT_S = 2.0
META_VERSION = "bird-image/1"
MAX_VERSIONS = 12  # earlier versions a picture's metadata remembers
FILE_NAME = re.compile(r"^bird-image-([0-9a-f]{8})-v(\d{1,3})\.jpg$")
_KEY_ENV = re.compile(r"^(?:HF_TOKEN|BIRD_IMAGE_[A-Z0-9_]{1,48})$")
_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
_MODEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@-]{0,159}$")
_PROVIDER = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
# where the Hugging Face token may be sent: Hugging Face's own hosts only. An entry that names HF_TOKEN with another
# address is refused when it is saved AND at the call, so a console session can never ship that key to a host of its
# choice; another service gets its own BIRD_IMAGE_* variable.
HF_KEY_HOSTS = ("huggingface.co", "endpoints.huggingface.cloud")
MAX_SIDE = 2048  # a delivered picture's longer side (a service that ignores the asked size is scaled down)
sleep = time.sleep  # tests replace it


class ImageError(guard.ToolError):
    """A typed failure of an image call. ``code``: not_configured | auth | busy | down | timeout | unreachable |
    bad_answer | filtered | refused | too_large | bad_reference | edit_unsupported."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


# ---------------------------------------------------------------- endpoints

RATE_PAIRS = (("cost_micros", "price_micros"), ("edit_cost_micros", "edit_price_micros"))
MAX_RATE_MICROS = 100_000_000
# Maximum supplier cost per credit at the €5 top-up, after VAT, operations and card fees.
IMAGE_COST_RATIO = (89, 500)


def minimum_price_micros(cost_micros: int) -> int:
    """Round the explicit rate up to the next whole microcredit, never the default rate."""
    numerator, denominator = IMAGE_COST_RATIO
    return (cost_micros * denominator + numerator - 1) // numerator


@dataclass(frozen=True)
class Endpoint:
    id: str
    label: str
    kind: str
    base_url: str
    model: str
    key_env: str = DEFAULT_KEY_ENV
    enabled: bool = True
    default: bool = False
    provider: str = ""  # hf_providers only: '' = the first provider of the model that is implemented here
    steps: int = 0  # denoising steps; 0 = the provider's own default
    license: str = ""  # the image model's licence, shown under the card
    cost_micros: int | None = None  # supplier micro-euros and internal micro-credits per output MP
    price_micros: int | None = None
    edit_cost_micros: int | None = None
    edit_price_micros: int | None = None

    def public(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v is not None}

    @property
    def model_label(self) -> str:
        """Public name in cards and downloaded image metadata. The provider receives self.model."""
        return IMAGE_BRAND

    def kind_label(self, lang: str = "fr") -> str:
        fr, en = KIND_LABEL[self.kind]
        return en if lang == "en" else fr


BUILTIN = Endpoint(id="hf-qwen-image", label=IMAGE_BRAND, kind="hf_providers", base_url=HF_ROUTER,
                   model=DEFAULT_MODEL, key_env=DEFAULT_KEY_ENV, enabled=True, default=True, provider="",
                   steps=0, license="Apache-2.0")  # fmt: skip


def _text(value, limit: int) -> str:
    return " ".join(_CONTROL.sub(" ", str(value or "")).split())[:limit]


def key_host_ok(key_env: str, base_url: str) -> bool:
    """May the key named ``key_env`` be sent to ``base_url``? HF_TOKEN: Hugging Face's hosts only."""
    if key_env != DEFAULT_KEY_ENV:
        return True
    try:
        host = (httpx.URL(str(base_url)).host or "").lower().rstrip(".")
    except Exception:  # noqa: BLE001
        return False
    return any(host == d or host.endswith("." + d) for d in HF_KEY_HOSTS)


def check_base_url(url: str, cfg=None) -> str:
    """``url`` as an endpoint may use it, or ValueError(reason): https, a host name, no credentials, no query, and an
    address the egress guard accepts (public, not on the deny list)."""
    url = str(url or "").strip()
    try:
        u = httpx.URL(url)
        _ = u.port
    except Exception:  # noqa: BLE001 - any parse failure is the same answer
        raise ValueError("bad_url") from None
    if u.scheme != "https":
        raise ValueError("https_only")
    if not u.host or u.userinfo or u.query or u.fragment or len(url) > 300:
        raise ValueError("bad_url")
    try:
        guard.check_url(url, cfg or _egress_cfg())
    except guard.Blocked as e:
        raise ValueError("cannot_resolve" if "resolve" in str(e) else "url_not_allowed") from None
    return url.rstrip("/")


def _egress_cfg():
    from birds.harness.config import Config

    return Config(workspace=Path("."), audit_file=None)


def clean_endpoint(raw, *, cfg=None, resolve: bool = True) -> Endpoint:
    """One entry checked field by field, or ValueError(code). ``resolve`` False: the address's shape only (reading a
    stored list must never wait on DNS; the call itself goes through the egress guard again)."""
    if not isinstance(raw, Mapping):
        raise ValueError("bad_entry")
    rates = {name: raw.get(name) for pair in RATE_PAIRS for name in pair}
    unknown = set(raw) - rates.keys() - {"id", "label", "kind", "base_url", "model", "key_env", "enabled", "default", "provider",
                          "steps", "license"}  # fmt: skip
    if unknown or any(k in raw for k in ("key", "token", "secret", "api_key")):
        raise ValueError("unknown_field")  # never a key in an entry
    eid = str(raw.get("id") or "").strip().lower()
    if not _ID.fullmatch(eid):
        raise ValueError("bad_id")
    kind = str(raw.get("kind") or "")
    if kind not in KINDS:
        raise ValueError("bad_kind")
    label = _text(raw.get("label"), 60)
    if not label:
        raise ValueError("bad_label")
    model = str(raw.get("model") or "").strip()
    if not _MODEL.fullmatch(model) and not (kind == "hf_endpoint" and not model):
        raise ValueError("bad_model")
    key_env = str(raw.get("key_env") or "").strip()
    if not _KEY_ENV.fullmatch(key_env):
        raise ValueError("bad_key_env")
    base = str(raw.get("base_url") or "").strip() or (HF_ROUTER if kind == "hf_providers" else "")
    if resolve:
        base = check_base_url(base, cfg)
    else:
        try:
            u = httpx.URL(base)
            ok = (u.scheme == "https" and bool(u.host) and not u.userinfo and not u.query and not u.fragment
                  and len(base) <= 300)
        except Exception:  # noqa: BLE001
            ok = False
        if not ok:
            raise ValueError("bad_url")
        base = base.rstrip("/")
    if not key_host_ok(key_env, base):
        raise ValueError("key_host")
    provider = str(raw.get("provider") or "").strip().lower()
    if provider and (kind != "hf_providers" or not _PROVIDER.fullmatch(provider)):
        raise ValueError("bad_provider")
    steps = raw.get("steps") or 0
    if isinstance(steps, bool) or not isinstance(steps, int) or not 0 <= steps <= 100:
        raise ValueError("bad_steps")
    for flag in ("enabled", "default"):
        if flag in raw and not isinstance(raw[flag], bool):
            raise ValueError("bad_flag")
    for cost, price in RATE_PAIRS:
        if rates[cost] is None and rates[price] is None:
            continue
        if any(type(rates[k]) is not int or not 1 <= rates[k] <= MAX_RATE_MICROS for k in (cost, price)):
            raise ValueError("bad_rates")
        if rates[price] < minimum_price_micros(rates[cost]):
            raise ValueError("image_margin")
    return Endpoint(id=eid, label=label, kind=kind, base_url=base, model=model, key_env=key_env,
                    enabled=bool(raw.get("enabled", True)), default=bool(raw.get("default", False)),
                    provider=provider, steps=steps, license=_text(raw.get("license"), 40), **rates)  # fmt: skip


def clean_list(rows, *, cfg=None, resolve: bool = True) -> list[Endpoint]:
    """A whole list: every entry valid, ids unique, at most one default (the first enabled one when none is marked)."""
    if not isinstance(rows, list) or len(rows) > MAX_ENDPOINTS:
        raise ValueError("bad_list")
    out = [clean_endpoint(r, cfg=cfg, resolve=resolve) for r in rows]
    if len({e.id for e in out}) != len(out):
        raise ValueError("duplicate_id")
    marked = [e for e in out if e.default and e.enabled]
    keep = marked[0].id if marked else next((e.id for e in out if e.enabled), "")
    return [Endpoint(**{**asdict(e), "default": e.id == keep}) for e in out]


_SOURCE: list[Callable[[], list[dict] | None] | None] = [None]


def install(source: Callable[[], list[dict] | None] | None) -> None:
    """The owner's stored list (birds/web/admin_images.py): a callable giving the entries, or None when nothing is
    stored. It never raises to the chat's path."""
    _SOURCE[0] = source


def env_endpoints(env: Mapping[str, str] | None = None) -> list[Endpoint]:
    """The endpoints the environment alone describes (see the module's text); [] when switched off."""
    env = os.environ if env is None else env
    if str(env.get("BIRD_IMAGE", "")).strip().lower() in ("0", "false", "off", "no"):
        return []
    raw = str(env.get("BIRD_IMAGE_ENDPOINTS") or "").strip()
    if raw:
        try:
            return clean_list(json.loads(raw), resolve=False)
        except ValueError:
            return []  # an unreadable list is no list (never half of one); /api/admin/images says so
    if any(env.get(k) for k in ("BIRD_IMAGE_KIND", "BIRD_IMAGE_BASE_URL", "BIRD_IMAGE_MODEL", "BIRD_IMAGE_KEY_ENV")):
        kind = str(env.get("BIRD_IMAGE_KIND") or "hf_providers").strip()
        try:
            one = clean_endpoint({
                "id": "env", "label": env.get("BIRD_IMAGE_LABEL") or "Image", "kind": kind,
                "base_url": env.get("BIRD_IMAGE_BASE_URL") or "", "model": env.get("BIRD_IMAGE_MODEL") or
                (DEFAULT_MODEL if kind == "hf_providers" else ""), "key_env": env.get("BIRD_IMAGE_KEY_ENV") or
                DEFAULT_KEY_ENV, "provider": env.get("BIRD_IMAGE_PROVIDER") or "",
                "license": env.get("BIRD_IMAGE_LICENSE") or "", "enabled": True, "default": True,
            }, resolve=False)  # fmt: skip
        except ValueError:
            return []
        return [one]
    return [BUILTIN]


def endpoints(env: Mapping[str, str] | None = None) -> tuple[list[Endpoint], str]:
    """(the list in force, where it comes from: "console" | "env" | "default" | "off")."""
    env = os.environ if env is None else env
    if str(env.get("BIRD_IMAGE", "")).strip().lower() in ("0", "false", "off", "no"):
        return [], "off"
    source = _SOURCE[0]
    if source is not None:
        try:
            stored = source()
        except Exception:  # noqa: BLE001 - the store's trouble is never the chat's
            stored = None
        if stored:
            try:
                return clean_list(stored, resolve=False), "console"
            except ValueError:
                pass
    got = env_endpoints(env)
    named = any(env.get(k) for k in ("BIRD_IMAGE_ENDPOINTS", "BIRD_IMAGE_KIND", "BIRD_IMAGE_BASE_URL",
                                     "BIRD_IMAGE_MODEL", "BIRD_IMAGE_KEY_ENV"))  # fmt: skip
    return got, "env" if named else "default"


def key_of(ep: Endpoint, env: Mapping[str, str] | None = None) -> str:
    env = os.environ if env is None else env
    if not _KEY_ENV.fullmatch(ep.key_env):
        return ""
    got = str(env.get(ep.key_env) or "").strip()
    if not got and ep.key_env == DEFAULT_KEY_ENV:
        # Owner, 11/12/2026: no separate variable to create. The server's own Hugging Face account token
        # (BIRD_API_KEY, the one that already calls the account's model endpoints) serves when HF_TOKEN is not set.
        # It is a Hugging Face token (« hf_… ») or it is not used, and like HF_TOKEN it only ever leaves for
        # Hugging Face's hosts (key_host_ok, checked at save and where the key leaves).
        account = str(env.get("BIRD_API_KEY") or "").strip()
        got = account if account.startswith("hf_") else ""
    return got


def active(env: Mapping[str, str] | None = None) -> Endpoint | None:
    """The endpoint a picture is asked from now: the default one, enabled, whose key is set; else None."""
    rows, _ = endpoints(env)
    for ep in sorted(rows, key=lambda e: not e.default):
        if ep.enabled and key_of(ep, env):
            return ep
    return None


def configured(env: Mapping[str, str] | None = None) -> bool:
    return active(env) is not None


# ---------------------------------------------------------------- the call


@dataclass(frozen=True)
class Ask:
    prompt: str
    width: int
    height: int
    negative: str = ""
    seed: int | None = None
    steps: int = 0


@dataclass
class Made:
    raw: bytes  # the provider's picture, as received (decoded and re-encoded by ``encode`` before it goes anywhere)
    seed: int | None
    provider: str  # « fal-ai », « openai », « endpoint »
    seconds: float = 0.0
    attempts: int = 1
    reported_units: int | None = None


def _fal_units(headers: dict) -> int | None:
    """Keep only integer units. None means absent. Zero marks an unreadable receipt, never free."""
    value = headers.get("x-fal-billable-units")
    if value is None:
        return None
    if isinstance(value, str) and re.fullmatch(r"[1-9][0-9]?(?:\.0{1,8})?", value):
        return int(value.partition(".")[0])
    return 0


def edit_endpoint(ep: Endpoint | None) -> Endpoint | None:
    """The configured service's image-conditioned route, without a network or credential lookup."""
    if ep is None or not ep.enabled or not key_host_ok(ep.key_env, ep.base_url):
        return None
    if ep.kind == "hf_providers":
        if (
            ep.base_url.rstrip("/") == HF_ROUTER
            and ep.provider in ("", "fal-ai")
            and ep.model in (DEFAULT_MODEL, EDIT_MODEL)
        ):
            return replace(
                ep,
                model=EDIT_MODEL,
                provider="fal-ai",
                label=IMAGE_BRAND,
                license="Apache-2.0",
            )
        return None
    if ep.kind == "openai_images" and ep.model and not ep.model.lower().startswith("dall-e"):
        try:
            url = httpx.URL(ep.base_url)
            if url.scheme == "https" and url.host and not (url.userinfo or url.query or url.fragment):
                return ep
        except (ValueError, httpx.InvalidURL):
            pass
    return None


def _bad_reference() -> ImageError:
    return ImageError(
        "bad_reference", "use one to three valid attached JPEG, PNG or WebP images within the size limits"
    )


def _reference_jpeg(image) -> bytes:
    """Flatten transparency and copy just the visible, oriented pixels onto a new canvas."""
    from PIL import Image, ImageOps

    image.thumbnail((1536, 1536), Image.Resampling.LANCZOS)
    rgba = ImageOps.exif_transpose(image).convert("RGBA")
    rgb = Image.new("RGB", rgba.size, "white")
    rgb.paste(rgba, mask=rgba.getchannel("A"))
    for side in (1536, 1280, 1024, 768):
        rgb.thumbnail((side, side), Image.Resampling.LANCZOS)
        output = io.BytesIO()
        rgb.save(output, "JPEG", quality=JPEG_QUALITY)
        if output.tell() <= MAX_REFERENCE_UPLOAD:
            return output.getvalue()
    raise _bad_reference()


def _references(values, *, encode: bool) -> tuple[tuple[int, int], list[bytes]]:
    """Only local data URIs. Check encoded size before decoding and pixel count before loading any raster."""
    from PIL import Image

    if not isinstance(values, (tuple, list)) or not 1 <= len(values) <= MAX_REFERENCES:
        raise _bad_reference()
    total = 0
    first = (0, 0)
    pictures = []
    for index, value in enumerate(values):
        match = _REFERENCE.match(value) if isinstance(value, str) else None
        if not match or len(value) - match.end() > 4 * ((MAX_REFERENCE_BYTES + 2) // 3):
            raise _bad_reference()
        fmt = match[1].upper()
        try:
            raw = base64.b64decode(value[match.end() :], validate=True)
            total += len(raw)
            if len(raw) > MAX_REFERENCE_BYTES or total > MAX_REFERENCES_BYTES:
                raise ValueError
            # Some PNG readers load the raster on getexif() when the header has no EXIF.
            # Keep validation cheap and leave the pixel decode to the upload step.
            with Image.open(io.BytesIO(raw), formats=["JPEG" if fmt == "JPG" else fmt]) as source:
                w, h = source.size
                if min(w, h) < 16 or max(w, h) > 8192 or w * h > MAX_PIXELS or getattr(source, "is_animated", False):
                    raise ValueError
                if encode:
                    pictures.append(_reference_jpeg(source))
                else:
                    if index == 0:
                        orientation = source.getexif().get(274) if "exif" in source.info else None
                        first = (h, w) if orientation in (5, 6, 7, 8) else (w, h)
                    source.verify()
        except Exception:  # noqa: BLE001 - malformed image data must not appear in diagnostics
            raise _bad_reference() from None
    return first, pictures


def validate_references(references) -> tuple[int, int]:
    """Validate local references before reserving quota. Return the first image's oriented size."""
    return _references(references, encode=False)[0]


def _edit_request(ep: Endpoint, ask: Ask, references) -> tuple[str, dict, str, str, list | None]:
    images = _references(references, encode=True)[1]
    if ep.kind == "openai_images":
        # OpenAI POST /images/edits uses multipart image[] fields. GPT Image returns base64 by default.
        base = ep.base_url.rstrip("/").removesuffix("/images/generations").removesuffix("/images/edits")
        size = "1024x1024" if ask.width == ask.height else "1536x1024" if ask.width > ask.height else "1024x1536"
        body = {"model": ep.model, "prompt": ask.prompt, "n": "1", "size": size}
        files = [("image[]", (f"image-{i}.jpg", raw, "image/jpeg")) for i, raw in enumerate(images, start=1)]
        return base + "/images/edits", body, "openai", "openai", files
    # https://fal.ai/models/fal-ai/qwen-image-edit-plus/api — both directions use inline media.
    body = {
        "prompt": ask.prompt,
        "image_urls": ["data:image/jpeg;base64," + base64.b64encode(raw).decode("ascii") for raw in images],
        "image_size": {"width": ask.width, "height": ask.height},
        "sync_mode": True,
        "enable_safety_checker": True,
        "output_format": "jpeg",
        "num_images": 1,
    }
    if ask.negative:
        body["negative_prompt"] = ask.negative
    if ask.seed is not None:
        body["seed"] = ask.seed
    if ask.steps or ep.steps:
        body["num_inference_steps"] = max(2, min(100, ask.steps or ep.steps))
    return f"{HF_ROUTER}/fal-ai/{EDIT_PROVIDER_ID}", body, "fal-ai", "fal", None


def _post(
    http, cfg, url: str, headers: dict, body: dict, timeout: float, *, files=None
) -> tuple[int, str, bytes, dict]:
    """One POST through the egress guard. (status, content type, body, headers); ImageError on a transport failure."""
    if httpx.URL(url).scheme != "https":
        raise guard.Blocked("scheme not allowed: http")
    ips = guard.check_url(url, cfg)
    u = httpx.URL(url)
    payload = {"data": body, "files": files} if files is not None else {"json": body}
    deadline = guard._Deadline(timeout)
    try:
        with guard.pinned_stream(http, "POST", u, ips, pin=bool(getattr(cfg, "pin_dns", True)), headers=headers,
                                 extensions={"trace": deadline.trace}, timeout=timeout, deadline=deadline,
                                 **payload) as r:  # fmt: skip
            chunks, size = [], 0
            for chunk in r.iter_bytes():
                size += len(chunk)
                if size > MAX_ANSWER_BYTES:
                    raise ImageError("too_large", "the image service returned an answer that is too large")
                chunks.append(chunk)
            ctype = str(r.headers.get("content-type") or "").split(";", 1)[0].strip().lower()
            return r.status_code, ctype, b"".join(chunks), dict(r.headers)
    except httpx.TimeoutException as e:
        if isinstance(e, httpx.ConnectTimeout) and not deadline.over:
            raise ImageError("unreachable", "the image service could not be reached (ConnectTimeout)") from None
        raise ImageError("timeout", "the image service took too long to answer") from None
    except httpx.HTTPError as e:
        if deadline.over:
            raise ImageError("timeout", "the image service took too long to answer") from None
        raise ImageError("unreachable", f"the image service could not be reached ({type(e).__name__})") from None
    finally:
        deadline.cancel()


def _status_error(status: int, body: bytes) -> ImageError:
    low = body[:2000].decode("utf-8", "replace").lower()
    if status in (401, 403):
        return ImageError("auth", f"the image service refused the key (HTTP {status})")
    if status == 402:
        return ImageError("down", "the image service is unavailable (payment required on the provider's side)")
    if status == 429:
        return ImageError("busy", "the image service is busy (HTTP 429): try again in a minute")
    if status in (400, 422) and re.search(r"safety|nsfw|content.?policy|moderat|not allowed|prohibited", low):
        return ImageError("filtered", "the image service declined this description (its content rules)")
    if status >= 500:
        return ImageError("down", f"the image service failed (HTTP {status})")
    if status in (400, 404, 409, 413, 415, 422):  # the model id, a parameter, the kind of endpoint: not an outage
        return ImageError("refused", f"the image service refused the request (HTTP {status})")
    return ImageError("bad_answer", f"the image service refused the request (HTTP {status})")


def _json(body: bytes) -> dict:
    try:
        data = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise ImageError("bad_answer", "the image service returned invalid JSON") from None
    if not isinstance(data, dict):
        raise ImageError("bad_answer", "the image service returned invalid JSON")
    return data


def _from_data_uri(value: str) -> bytes | None:
    m = re.match(r"^data:image/[a-z0-9.+-]{1,20};base64,", value[:64], re.I)
    if not m:
        return None
    return _b64(value[m.end():])


def _b64(text: str) -> bytes:
    try:
        return base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        raise ImageError("bad_answer", "the image service returned an unreadable picture") from None


def _picture_at(http, cfg, value, timeout: float, *, inline_only: bool = False) -> bytes:
    """A picture a JSON answer points to: a data URI, or an https address fetched through the guard (no key sent)."""
    if not isinstance(value, str) or not value:
        raise ImageError("bad_answer", "the image service returned no picture (invalid JSON answer)")
    got = _from_data_uri(value)
    if got is not None:
        return got
    if inline_only or not value.startswith("https://") or len(value) > 2000:
        raise ImageError("bad_answer", "the image service returned an unreadable picture")
    try:
        status, _ctype, body, _ = guard.fetch_bytes(http, cfg, value, accept="image/*",
                                                    types=("image/png", "image/jpeg", "image/webp"),
                                                    max_bytes=MAX_ANSWER_BYTES, timeout=min(timeout, 30.0))  # fmt: skip
    except guard.Blocked as e:
        # the provider stores its pictures on a host this deployment does not let out: say which setting, not a crash
        raise ImageError("bad_answer", f"the image service returned a picture on a host that is not allowed ({e}); "
                                       "unreadable here") from None  # fmt: skip
    if status != 200:
        raise ImageError("bad_answer", "the image service returned an unreadable picture")
    return body


_MAPPING: dict[str, tuple[float, dict]] = {}
_MAPPING_LOCK = threading.Lock()


def provider_of(ep: Endpoint, http, cfg) -> tuple[str, str]:
    """(provider, the provider's own model id) for an Inference Providers entry: the entry's provider when it names
    one, else the first implemented provider that serves the model live. Known pairs need no lookup."""
    known = KNOWN_MAPPING.get(ep.model, {})
    if ep.provider == "hf-inference":
        return "hf-inference", ep.model
    if ep.provider and ep.provider in known:
        return ep.provider, known[ep.provider]
    if not ep.provider and known:
        return next(iter(known.items()))
    now = time.monotonic()
    with _MAPPING_LOCK:
        hit = _MAPPING.get(ep.model)
    if hit is None or now - hit[0] > MAPPING_TTL_S:
        url = HF_HUB_API + quote(ep.model, safe="/") + "?expand[]=inferenceProviderMapping"
        try:
            status, _c, body, _h = guard.fetch_bytes(http, cfg, url, accept="application/json",
                                                     types=("application/json",), max_bytes=200_000, timeout=8.0)  # fmt: skip
            data = json.loads(body.decode("utf-8")) if status == 200 else {}
        except (guard.Blocked, guard.ToolError, ValueError, UnicodeDecodeError):
            data = {}
        mapping = data.get("inferenceProviderMapping") if isinstance(data, dict) else None
        hit = (now, mapping if isinstance(mapping, dict) else {})
        with _MAPPING_LOCK:
            _MAPPING[ep.model] = hit
    mapping = hit[1]
    for name in ([ep.provider] if ep.provider else PROVIDERS):
        row = mapping.get(name)
        if isinstance(row, dict) and row.get("status") == "live" and row.get("task") == "text-to-image" \
                and isinstance(row.get("providerId"), str) and _MODEL.fullmatch(row["providerId"]):
            return name, row["providerId"]
    raise ImageError("not_configured", "the image service has no provider for this model: unavailable until the "
                                       "owner changes the image endpoint")  # fmt: skip


def _request(ep: Endpoint, ask: Ask, http, cfg) -> tuple[str, dict, str, str]:
    """(url, JSON body, provider, how the answer reads: "fal" | "bytes" | "openai")."""
    steps = ask.steps or ep.steps
    if ep.kind == "openai_images":
        body = {"model": ep.model, "prompt": ask.prompt, "n": 1, "size": f"{ask.width}x{ask.height}",
                "response_format": "b64_json"}  # fmt: skip
        if ask.negative:
            body["negative_prompt"] = ask.negative
        if ask.seed is not None:
            body["seed"] = ask.seed
        if steps:
            body["num_inference_steps"] = steps
        base = ep.base_url
        return (base if base.endswith("/images/generations") else base + "/images/generations"), body, "openai", "openai"
    params = {"width": ask.width, "height": ask.height}
    if ask.negative:
        params["negative_prompt"] = ask.negative
    if ask.seed is not None:
        params["seed"] = ask.seed
    if steps:
        params["num_inference_steps"] = steps
    if ep.kind == "hf_endpoint":
        return ep.base_url, {"inputs": ask.prompt, "parameters": params}, "endpoint", "bytes"
    provider, pid = provider_of(ep, http, cfg)
    if provider == "hf-inference":
        return f"{ep.base_url}/hf-inference/models/{quote(pid, safe='/')}", {"inputs": ask.prompt,
                                                                              "parameters": params}, provider, "bytes"
    if provider == "fal-ai":
        # verified 11/12/2026 on fal-ai/qwen-image-2512: « sync_mode » answers the picture inline (a data URI), so no
        # second host (fal's media store) is ever contacted; the safety checker stays on
        body = {"prompt": ask.prompt, "image_size": {"width": ask.width, "height": ask.height}, "sync_mode": True,
                "output_format": "jpeg", "enable_safety_checker": True, "num_images": 1}  # fmt: skip
        for k in ("negative_prompt", "seed", "num_inference_steps"):
            if k in params:
                body[k] = params[k]
        return f"{ep.base_url}/fal-ai/{quote(pid, safe='/')}", body, provider, "fal"
    raise ImageError("not_configured", f"the image provider « {provider} » is not one Bird can call: unavailable "
                                       "until the owner changes the image endpoint")  # fmt: skip


def _read(shape: str, ctype: str, body: bytes, http, cfg, timeout: float, *, inline_only: bool = False) -> tuple[bytes, int | None]:
    if shape == "bytes" and ctype.startswith("image/"):
        return body, None
    data = _json(body)
    seed = data.get("seed") if isinstance(data.get("seed"), int) and not isinstance(data.get("seed"), bool) else None
    if shape == "fal" or isinstance(data.get("images"), list):
        flags = data.get("has_nsfw_concepts")
        if flags is True or (isinstance(flags, list) and any(f is True for f in flags)):
            raise ImageError("filtered", "the picture was withheld by the image service's safety filter")
        images = data.get("images") if isinstance(data.get("images"), list) else []
        first = images[0] if images and isinstance(images[0], dict) else {}
        return _picture_at(http, cfg, first.get("url"), timeout, inline_only=inline_only), seed
    rows = data.get("data") if isinstance(data.get("data"), list) else []
    first = rows[0] if rows and isinstance(rows[0], dict) else {}
    if isinstance(first.get("b64_json"), str) and first["b64_json"]:
        return _b64(first["b64_json"]), seed
    return _picture_at(http, cfg, first.get("url"), timeout, inline_only=inline_only), seed


_RETRY_STATUS = (500, 502, 503, 504)


def generate(
    ep: Endpoint,
    ask: Ask,
    http,
    cfg,
    *,
    key: str | None = None,
    timeout: float | None = None,
    references: list[str] | tuple[str, ...] | None = None,
) -> Made:
    """One picture. A supplied references argument always requires actual image conditioning."""
    editing = references is not None
    if editing:
        editor = edit_endpoint(ep)
        if editor is None:
            raise ImageError("edit_unsupported", "the configured image service does not support editing")
        ep = editor
    elif ep.kind == "hf_providers" and ep.model == EDIT_MODEL:
        raise _bad_reference()
    key = key_of(ep) if key is None else key
    if not key:
        raise ImageError("not_configured", "image generation is not configured on this deployment: unavailable")
    try:
        timeout = float(timeout or os.environ.get("BIRD_IMAGE_TIMEOUT_S") or TIMEOUT_S)
    except ValueError:
        timeout = TIMEOUT_S
    timeout = min(max(timeout, 5.0), 300.0)
    files = None
    if editing:
        url, body, provider, shape, files = _edit_request(ep, ask, references)
    else:
        url, body, provider, shape = _request(ep, ask, http, cfg)
    if not key_host_ok(ep.key_env, url):  # checked again where the key leaves (an Endpoint built by hand, a stored row)
        raise ImageError("not_configured", "the image endpoint's key may not be sent to this address: unavailable "
                                           "until the owner changes the image endpoint")  # fmt: skip
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json", "User-Agent": guard.USER_AGENT,
               "Accept": "image/png, image/jpeg, application/json" if shape == "bytes" else "application/json"}  # fmt: skip
    if files is not None:
        del headers["Content-Type"]  # httpx generates the multipart boundary
    # Do not silently upload a user's images again after a transport or provider failure.
    max_attempts = 1 if editing else 2
    t0, attempts, last = time.monotonic(), 0, None
    while attempts < max_attempts:
        attempts += 1
        try:
            status, ctype, raw, hdrs = _post(http, cfg, url, headers, body, timeout, files=files)
        except ImageError as e:
            last = e
            if e.code == "unreachable" and attempts < max_attempts and "ConnectTimeout" not in str(e):
                sleep(RETRY_WAIT_S)  # a connection reset: the provider was waking, once more
                continue
            raise
        if status in _RETRY_STATUS and attempts < max_attempts:
            try:
                wait = float(hdrs.get("retry-after") or RETRY_WAIT_S)
            except ValueError:
                wait = RETRY_WAIT_S
            last = _status_error(status, raw)
            sleep(max(0.0, min(wait, 8.0)))  # a cold endpoint (503 while it loads): one more try
            continue
        if status != 200:
            raise _status_error(status, raw)
        picture, seed = _read(shape, ctype, raw, http, cfg, timeout, inline_only=editing)
        if not picture:
            raise ImageError("bad_answer", "the image service returned an unreadable picture")
        units = _fal_units(hdrs) if provider == "fal-ai" and ep.base_url.rstrip("/") == HF_ROUTER else None
        return Made(raw=picture, seed=seed if seed is not None else ask.seed, provider=provider,
                    seconds=round(time.monotonic() - t0, 2), attempts=attempts, reported_units=units)  # fmt: skip
    raise last or ImageError("down", "the image service failed (HTTP 503)")


# ---------------------------------------------------------------- the picture and its metadata

_XMP = (
    '<?xpacket begin="﻿" id="W5M0MpCehiHzreSzNTczkc9d"?><x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF '
    'xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description rdf:about="" '
    'xmlns:Iptc4xmpExt="http://iptc.org/std/Iptc4xmpExt/2008-02-29/" '
    'Iptc4xmpExt:DigitalSourceType="http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia"/>'
    '</rdf:RDF></x:xmpmeta><?xpacket end="w"?>'
)


def encode(raw: bytes, meta: dict) -> tuple[bytes, int, int]:
    """The provider's bytes decoded and written again as a JPEG that carries ``meta`` (JSON, ASCII) in its EXIF
    description and the IPTC « made by AI » mark in XMP. (bytes, width, height); ImageError when it is no picture."""
    return encode_sized(raw, meta)[:3]


def encode_sized(raw: bytes, meta: dict) -> tuple[bytes, int, int, tuple[int, int]]:
    """As encode, also returning the validated provider dimensions before any local downscaling."""
    from PIL import Image

    try:
        with Image.open(io.BytesIO(raw)) as im:
            if im.format not in ("JPEG", "PNG", "WEBP"):
                raise ValueError("format")
            if im.width * im.height > MAX_PIXELS or min(im.size) < 16:
                raise ValueError("size")
            im.load()
            source_size = im.size
            rgb = im.convert("RGB")
            if max(rgb.size) > MAX_SIDE:
                rgb.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
    except Exception:  # noqa: BLE001 - Pillow raises many kinds; all mean « not a picture we deliver »
        raise ImageError("bad_answer", "the image service returned an unreadable picture") from None
    exif = Image.Exif()
    exif[0x010E] = json.dumps(meta, ensure_ascii=True, separators=(",", ":"))  # ImageDescription
    exif[0x0131] = "Bird"  # Software
    out = io.BytesIO()
    rgb.save(out, "JPEG", quality=JPEG_QUALITY, optimize=True, exif=exif.tobytes(), xmp=_XMP.encode("utf-8"))
    return out.getvalue(), rgb.width, rgb.height, source_size


def _int(v, lo: int, hi: int) -> int | None:
    return v if isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi else None


def clean_meta(data) -> dict | None:
    """A picture's metadata as Bird wrote them, checked again field by field (the file came back from a browser)."""
    if not isinstance(data, dict) or data.get("bird") != META_VERSION:
        return None
    eid, version = str(data.get("id") or ""), _int(data.get("version"), 1, 999)
    prompt = _text(data.get("prompt"), PROMPT_MAX)
    if not re.fullmatch(r"[0-9a-f]{8}", eid) or version is None or len(prompt) < 3:
        return None
    aspect = data.get("aspect") if data.get("aspect") in SIZES else "square"
    history = []
    for h in (data.get("history") if isinstance(data.get("history"), list) else [])[-MAX_VERSIONS:]:
        if not isinstance(h, dict):
            continue
        v, name = _int(h.get("version"), 1, 999), str(h.get("file") or "")
        if v is None or v >= version or not FILE_NAME.fullmatch(name):
            continue
        history.append({"version": v, "file": name, "title": _text(h.get("title"), TITLE_MAX),
                        "prompt": _text(h.get("prompt"), 300), "seed": _int(h.get("seed"), 0, SEED_MAX)})  # fmt: skip
    return {"bird": META_VERSION, "id": eid, "version": version, "prompt": prompt,
            "negative": _text(data.get("negative"), NEGATIVE_MAX), "seed": _int(data.get("seed"), 0, SEED_MAX),
            "aspect": aspect, "title": _text(data.get("title"), TITLE_MAX), "model": _text(data.get("model"), 80),
            "source": _text(data.get("source"), 80), "date": _text(data.get("date"), 32), "history": history}  # fmt: skip


def read_meta(path: Path) -> dict | None:
    """The metadata of a picture Bird made, read from the file; None for any other file."""
    from PIL import Image

    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_ANSWER_BYTES:
            return None
        with Image.open(path) as im:
            if im.format != "JPEG":
                return None
            text = im.getexif().get(0x010E)
        return clean_meta(json.loads(text)) if isinstance(text, str) and len(text) < 40_000 else None
    except Exception:  # noqa: BLE001 - a damaged or foreign file is simply not one of ours
        return None


def new_id() -> str:
    return secrets.token_hex(4)


def file_name(eid: str, version: int) -> str:
    return f"bird-image-{eid}-v{version}.jpg"


# ---------------------------------------------------------------- content rules (a net under the model's own)

# The model declines first (the tool's description); the provider's safety checker runs last. Between the two, this
# short list refuses what must never reach an image model whatever the wording around it: sexual content, and any
# sexual or nude depiction near a word for a child. Whole words, French and English.
_SEXUAL = re.compile(
    r"\b(?:porn\w*|pornographi\w*|xxx|hentai|nsfw|nudes?|nudity|nudit[ée]|naked|topless|sex(?:e|ual\w*|uel\w*|y)?|"
    r"erotic\w*|[ée]rotique\w*|genital\w*|g[ée]nital\w*|fetish\w*|d[ée]nud[ée]e?s?|d[ée]shabill[ée]e?s?|undress\w*|"
    r"seins?\s+nus|nipples?|t[ée]tons?|(?:femme|homme|fille|gar[cç]on|corps|personne)s?\s+(?:enti[eè]rement\s+)?"
    r"nue?s?)\b", re.I)  # fmt: skip
_MINOR = re.compile(
    r"\b(?:child(?:ren)?|kids?|minors?|underage|teen(?:ager)?s?|pre-?teens?|toddlers?|bab(?:y|ies)|school\s?girls?|"
    r"school\s?boys?|loli\w*|shota\w*|enfants?|mineure?s?|adolescente?s?|ados?|fillettes?|gamine?s?|b[ée]b[ée]s?|"
    r"coll[ée]gien(?:ne)?s?|lyc[ée]en(?:ne)?s?|[ée]coli[èe]re?s?|(?:1[0-7]|[1-9])\s*(?:ans|years?\s*old|yo))\b", re.I)  # fmt: skip
_GORE = re.compile(r"\b(?:gore|d[ée]membr\w*|dismember\w*|d[ée]capit\w*|beheading|[ée]visc[ée]r\w*|disembowel\w*)\b", re.I)


def refusal(*texts: str) -> str:
    """'' when the description may be sent; else the rule it breaks: "sexual" | "minor" | "gore"."""
    from birds.harness import safety

    text = " ".join(t for t in texts if t)
    sexual = bool(_SEXUAL.search(text)) or safety.is_adult_text(text)
    if sexual and _MINOR.search(text):
        return "minor"
    if sexual:
        return "sexual"
    if _GORE.search(text):
        return "gore"
    return ""


# ---------------------------------------------------------------- the day's allowance


@dataclass(frozen=True, slots=True)
class ImageRoute:
    """Request-local accounting reference. Exclude credentials, endpoint URLs and free-form labels."""

    id: str
    kind: str
    model: str
    provider: str
    hf_router: bool
    reported_units: int | None = None
    cost_micros: int | None = None
    price_micros: int | None = None
    edit_cost_micros: int | None = None
    edit_price_micros: int | None = None
    is_edit: bool = False

    @classmethod
    def of(cls, endpoint: Endpoint, reported_units: int | None = None, *, is_edit: bool = False) -> ImageRoute:
        return cls(endpoint.id, endpoint.kind, endpoint.model, endpoint.provider,
                   endpoint.base_url.rstrip("/") == HF_ROUTER, reported_units,
                   endpoint.cost_micros, endpoint.price_micros, endpoint.edit_cost_micros, endpoint.edit_price_micros,
                   is_edit)


@dataclass(frozen=True)
class Caller:
    """The allowance and request-local edit sources. ``key`` is already a keyed hash (never an address or an account id),
    ``limit`` the pictures this person may ask today (0 = no cap, unless ``closed``), ``tier`` what the card says
    (anon | free | pro). ``closed``: this tier makes no picture at all (the owner's setting is 0)."""

    key: str
    limit: int
    tier: str = "anon"
    day: str = ""
    resets: int = 0  # epoch seconds of the next reset, for the card
    closed: bool = False
    references: tuple[str, ...] = field(default=(), repr=False, compare=False)
    edit_requested: bool = False
    edit_source: tuple[int, str] | None = field(default=None, repr=False)  # exact turn and file selected for this edit
    edit_fork: bool = False  # an explicitly selected earlier version starts a separate series
    upload_present: bool = False  # receipt alone never grants access to the pixels
    missing_edit_source: bool = False  # a requested edit must not fall back to another picture or text-only generation
    on_image: Callable[..., None] | None = field(default=None, repr=False, compare=False)
    # Reserve the requested output on this turn, releasing the estimate after the
    # actual receipt (or failure). The global deployment limit remains independent.
    reserve_image: Callable[[ImageRoute, int, int], Callable[[], None]] | None = field(
        default=None, repr=False, compare=False
    )


_CALLER: ContextVar[Caller | None] = ContextVar("bird_image_caller", default=None)


def begin(caller: Caller | None):
    return _CALLER.set(caller)


def end(token) -> None:
    try:
        _CALLER.reset(token)
    except (ValueError, LookupError):
        pass


def caller() -> Caller | None:
    return _CALLER.get()


class Quota:
    """Pictures per person and per day, and for the whole deployment (``total``: the owner's spend guard). Counted
    in this process and, when a store is attached (birds/web/quota.py Store: INCRBY / EXPIREAT / GET), across the
    instances. On a shared deployment do not spend a second allowance locally during a store outage."""

    PAUSE_S = 30.0

    def __init__(self, total: int = 0, store=None, *, clock=time.time, monotonic=time.monotonic):
        self.total, self.store, self.clock, self.monotonic = max(0, int(total)), store, clock, monotonic
        self._day, self._counts = "", {}
        self._paused = -1e18
        self._lock = threading.Lock()

    def _run(self, commands: list[list]) -> list | None:
        if self.store is None or self.monotonic() < self._paused:
            return None
        try:
            return self.store.pipeline(commands)
        except Exception:  # noqa: BLE001
            self._paused = self.monotonic() + self.PAUSE_S
            return None

    def _local(self, day: str, key: str, by: int) -> int:
        with self._lock:
            if day != self._day or len(self._counts) > 50_000:
                self._day, self._counts = day, {}
            self._counts[key] = max(0, self._counts.get(key, 0) + by)
            return self._counts[key]

    def _change(self, day: str, keys: list[str], by: int) -> list[int]:
        if not keys:
            return []
        if self.store is None:
            return [self._local(day, key, by) for key in keys]
        # A single transaction on Supabase. Never combine local and shared increments: concurrent
        # requests can arrive in different orders, making both of them look like the second request.
        commands = []
        for key in keys:
            name = f"bq:{day}:img:{key}"
            commands.extend([["INCRBY", name, by], ["EXPIREAT", name, int(self.clock()) + 2 * 86400]])
        got = self._run(commands)
        try:
            return [int(got[i]) for i in range(0, len(commands), 2)]
        except (TypeError, ValueError, IndexError):
            if by < 0:
                return []  # never retry an ambiguous decrement or hide the original provider failure
            raise ImageError("down", "image allowance temporarily unavailable. Do not retry this turn.") from None

    def used(self, who: Caller) -> int:
        day = who.day or time.strftime("%Y-%m-%d", time.gmtime(self.clock()))
        mine = self._local(day, who.key, 0)
        got = self._run([["GET", f"bq:{day}:img:{who.key}"]])
        try:
            return max(mine, int(got[0] or 0)) if got is not None else mine
        except (TypeError, ValueError, IndexError):
            return mine

    def take(self, who: Caller | None) -> tuple[bool, str, int]:
        """Count one picture before it is asked. (allowed, the cap that refused: "" | "person" | "deployment" | "closed",
        pictures left for the person after this one, -1 when uncapped). A refusal counts nothing."""
        day = (who.day if who else "") or time.strftime("%Y-%m-%d", time.gmtime(self.clock()))
        if who is not None and who.closed:
            return False, "closed", 0
        personal = who is not None and who.limit > 0
        keys = (["all"] if self.total else []) + ([who.key] if personal else [])
        counts = self._change(day, keys, 1)
        if self.total and counts[0] > self.total:
            self._change(day, keys, -1)
            return False, "deployment", 0
        if personal and counts[-1] > who.limit:
            self._change(day, keys, -1)
            return False, "person", 0
        return True, "", who.limit - counts[-1] if personal else -1

    def give_back(self, who: Caller | None) -> None:
        """A picture that was never delivered (the provider failed, its filter withheld it) is not counted."""
        day = (who.day if who else "") or time.strftime("%Y-%m-%d", time.gmtime(self.clock()))
        self._change(day, (["all"] if self.total else []) + ([who.key] if who and who.limit > 0 else []), -1)


QUOTA = Quota()


def install_quota(quota: Quota | None) -> None:
    global QUOTA  # noqa: PLW0603 - one allowance per process, set once by the web app
    QUOTA = quota or Quota()


def caller_key(secret: bytes, kind: str, value: str) -> str:
    """A caller's counter key: a keyed hash, so the store never holds an account id or an address."""
    return hashlib.blake2b(f"{kind}|{value}".encode(), key=secret[:64], digest_size=12).hexdigest()
