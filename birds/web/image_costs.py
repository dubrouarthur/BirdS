"""Private estimates for generated output only. No charges, no inference, no input-image surcharge.

Public fal prices checked 2026-12-14 (docs/COUT_IMAGES.md). Pin both model and upstream
route so changing the default model cannot silently transfer a historical price.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from birds.harness import imagegen as IG
from birds.web.credit_pricing import suggested_debit

_PIXELS_PER_MP = 1024 * 1024  # fal's published per-megapixel example, not a payment receipt


@dataclass(frozen=True, slots=True)
class ImageCost:
    operation: Literal["generate", "edit"]
    megapixels: int
    cost_usd_micros: int  # legacy name, published defaults assume one USD per EUR
    configured_amount: int | None = None

    @property
    def amount_micros(self) -> int:
        if self.configured_amount is not None:
            return self.configured_amount
        # Round the tariff once per MP, like a configured rate. Admission,
        # receipts and the price displayed for one MP use identical micros.
        return self.megapixels * suggested_debit(self.cost_usd_micros // self.megapixels)


def estimate_image_cost(
    endpoint: IG.ImageRoute | IG.Endpoint, *, provider: str, width: int, height: int, attempts: int = 1,
) -> ImageCost | None:
    """One validated provider output at its original resolution. None means unknown, never free.

    A retry does not prove a second output. Only a separate, validated image receives its own estimate.
    """
    if isinstance(endpoint, IG.Endpoint):
        endpoint = IG.ImageRoute.of(endpoint)
    if (not isinstance(endpoint, IG.ImageRoute) or type(endpoint.is_edit) is not bool
            or type(attempts) is not int or attempts not in (1, 2)
            or type(width) is not int or type(height) is not int
            or not 16 <= width <= IG.MAX_PIXELS or not 16 <= height <= IG.MAX_PIXELS
            or width * height > IG.MAX_PIXELS):
        return None
    units = endpoint.reported_units
    if units is None:
        units = (width * height + _PIXELS_PER_MP - 1) // _PIXELS_PER_MP
    elif type(units) is not int or not 1 <= units <= IG.MAX_PIXELS // _PIXELS_PER_MP:
        return None  # conflicting or malformed receipt, don't substitute an optimistic estimate
    # A configured price applies only to the route that produced this output.
    # A model name on an OpenAI-compatible server does not select an HF editor.
    allowed = {"hf_providers": IG.PROVIDERS, "openai_images": ("openai",), "hf_endpoint": ("endpoint",)}
    if provider not in allowed.get(endpoint.kind, ()) or endpoint.provider not in ("", provider):
        return None
    edit = endpoint.is_edit or (endpoint.kind == "hf_providers" and endpoint.model == IG.EDIT_MODEL)
    cost, price = ((endpoint.edit_cost_micros, endpoint.edit_price_micros) if edit
                   else (endpoint.cost_micros, endpoint.price_micros))
    if cost is not None or price is not None:
        if (type(cost) is not int or type(price) is not int or not 1 <= cost <= IG.MAX_RATE_MICROS
                or not 1 <= price <= IG.MAX_RATE_MICROS):
            return None
        return ImageCost("edit" if edit else "generate", units, units * cost, units * price)
    if endpoint.kind != "hf_providers" or endpoint.hf_router is not True or provider != "fal-ai":
        return None
    if (not edit and endpoint.model == "Qwen/Qwen-Image-2512"
            and IG.KNOWN_MAPPING.get(endpoint.model, {}).get(provider) == "fal-ai/qwen-image-2512"):
        return ImageCost("generate", units, units * 20_000)
    if (endpoint.model == IG.EDIT_MODEL == "Qwen/Qwen-Image-Edit-2511"
            and IG.EDIT_PROVIDER_ID == "fal-ai/qwen-image-edit-plus"):
        return ImageCost("edit", units, units * 30_000)
    return None


def route_cost(route: IG.ImageRoute, width: int, height: int) -> ImageCost | None:
    """Same route and operation as the final receipt, before any provider call."""
    if route.kind == "hf_providers":
        # Match provider_of's local choice, including the default auto → fal route.
        # For a dynamic mapping every possible provider must have the same valid price.
        known = IG.KNOWN_MAPPING.get(route.model)
        providers = (route.provider,) if route.provider else (next(iter(known)),) if known else IG.PROVIDERS
    elif route.kind == "openai_images":
        providers = ("openai",)
    elif route.kind == "hf_endpoint":
        providers = ("endpoint",)
    else:
        return None
    estimates = set()
    for provider in providers:
        cost = estimate_image_cost(route, provider=provider, width=width, height=height)
        if cost is None or cost.operation != ("edit" if route.is_edit else "generate"):
            return None
        estimates.add(cost)
    return estimates.pop() if len(estimates) == 1 else None
