"""Private estimates for generated output only. No charges, no inference, no input-image surcharge.

Public fal prices checked 2026-12-14 (docs/COUT_IMAGES.md). Pin both model and upstream
route so changing the default model cannot silently transfer a historical price.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from birds.harness import imagegen as IG

_PIXELS_PER_MP = 1024 * 1024  # fal's published per-megapixel example, not a payment receipt


@dataclass(frozen=True, slots=True)
class ImageCost:
    operation: Literal["generate", "edit"]
    megapixels: int
    cost_usd_micros: int


def estimate_image_cost(
    endpoint: IG.ImageRoute | IG.Endpoint, *, provider: str, width: int, height: int, attempts: int = 1,
) -> ImageCost | None:
    """One validated provider output at its original resolution. None means unknown, never free.

    A retry does not prove a second output. Only a separate, validated image receives its own estimate.
    """
    if isinstance(endpoint, IG.Endpoint):
        endpoint = IG.ImageRoute.of(endpoint)
    if (not isinstance(endpoint, IG.ImageRoute) or endpoint.kind != "hf_providers" or endpoint.hf_router is not True
            or provider != "fal-ai" or endpoint.provider not in ("", provider)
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
    if (endpoint.model == "Qwen/Qwen-Image-2512"
            and IG.KNOWN_MAPPING.get(endpoint.model, {}).get(provider) == "fal-ai/qwen-image-2512"):
        return ImageCost("generate", units, units * 20_000)
    if (endpoint.model == IG.EDIT_MODEL == "Qwen/Qwen-Image-Edit-2511"
            and IG.EDIT_PROVIDER_ID == "fal-ai/qwen-image-edit-plus"):
        return ImageCost("edit", units, units * 30_000)
    return None
