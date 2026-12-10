"""A tool's result that carries pictures for the model: a screenshot of the page it wrote, a render, a figure.

The agent's tool results are text (what the template and the raw route carry). A model with vision
(``models.ModelSpec.vision``) can ALSO look at what a tool produced, the way a person looks at the page they just
built: ``ToolResult`` is that text with ``images`` attached (data URLs only, never a remote address: the server
would fetch it, and nothing leaves through the model's endpoint). The agent puts them on the tool message
(``{"role": "tool", "content": ..., "images": [...]}``) and the chat route sends them as ``image_url`` parts of that
tool message (``chatroute.openai_messages``), under an image budget; a model without vision, the raw route and a
turn that fell back to another model get the text alone.

Idea from Kimi Code (Moonshot AI, MIT licence): pictures returned inside tool results, natively, rather than only
on the user's message (docs/THIRD_PARTY.md). Written for Bird; no code copied.
"""

from __future__ import annotations

import re

# a picture the model may look at: a data URL of an accepted raster format, base64, never an address to fetch
DATA_IMAGE = re.compile(r"^data:image/(?:png|jpeg|webp);base64,[A-Za-z0-9+/=]{16,}$")


def is_data_image(url) -> bool:
    return isinstance(url, str) and bool(DATA_IMAGE.fullmatch(url))


class ToolResult(str):
    """The text of a tool's result (a ``str``: every existing use of a result is unchanged) and its ``images``."""

    images: tuple[str, ...] = ()

    def __new__(cls, text: str = "", images=()):
        obj = super().__new__(cls, text)
        obj.images = tuple(u for u in (images or ()) if is_data_image(u))
        return obj


def images_of(result) -> list[str]:
    """The pictures a result carries (none for a plain string)."""
    return list(getattr(result, "images", ()) or ())


def without_images(messages: list[dict]) -> list[dict]:
    """The messages with no picture on them (for a model without vision, a saved state, a log)."""
    return [{k: v for k, v in m.items() if k != "images"} if isinstance(m, dict) and "images" in m else m
            for m in messages or []]  # fmt: skip
