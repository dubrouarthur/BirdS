"""The schema of ``generate_image`` (birds/harness/tools/image.py, docs/IMAGES.md): a picture made by an image model
behind one of the deployment's image endpoints (birds/harness/imagegen.py). Not part of the trained set: appended to
``birds.tools.EXTRA_TOOLS``; offered only where an image endpoint is configured (birds/web/server.py harness_config).

The model decides THAT a picture is wanted and writes the prompt; the harness makes the call, checks the answer and
builds the card (never from the model's text)."""

from __future__ import annotations

ASPECTS = ("square", "landscape", "portrait", "wide", "tall")
PROMPT_MAX = 1200
NEGATIVE_MAX = 300
TITLE_MAX = 80
SEED_MAX = 2**31 - 1

IMAGE_SCHEMAS: list[dict] = [
    {
        "type": "function",
        "function": {
            "name": "generate_image",
            "description": (
                "Make or edit a picture with Bird's image model (photo, illustration, poster, logo idea, wallpaper) and "
                "show it to the user as a card. Use it when the user asks to generate, create, make or imagine an "
                "IMAGE, a photo, an illustration or a visual (« génère une image de … », « crée une illustration », "
                "« fais-moi un visuel », \"generate a picture of …\"). Not for a chart of data (make_chart), a "
                "diagram (make_diagram), a QR code (make_qr), a simple drawing made of Bird's own shapes when the "
                "user says « dessine » (draw_scene), nor to FIND existing photos on the web. Write `prompt` "
                "yourself, in English, rich and concrete: subject, setting, style (photo, watercolour, 3D, flat "
                "illustration…), light, framing, mood; a text to show in the picture stays in its own language, in "
                "quotes. Use edit \"change\" to transform attached photos (« transforme-moi en personnage de BD », "
                "\"turn me into a cartoon\", \"redo this poster in English\") or revise the last generated picture "
                "(« plus réaliste », « au coucher du soleil », « sans le chapeau », « régénère », « une variante »). "
                "Describe the change and what must stay intact (likeness, framing, layout, logos). For translation "
                "give the exact replacement wording and preserve every other detail. Omit aspect to keep the framing. "
                "Bird supplies the actual pixels. Never paste data, URLs or paths. If no source is available ask "
                "for the image, never invent a substitute. Never for sexual content, a sexualised or nude person, "
                "anyone who looks under 18 in a sexual or violent scene, a real person in a degrading, sexual or "
                "deceptive scene (a fake photo of a politician, a celebrity or a private person), gore, extremist "
                "propaganda, or a forged official document: decline in one sentence instead of calling. After the "
                "call, finish any requested Word or PowerPoint file with this picture before answering. For a "
                "picture alone, present it in one or two sentences. Never write an image link or Markdown image."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "prompt": {
                        "type": "string", "minLength": 3, "maxLength": PROMPT_MAX,
                        "description": "The full description of the picture, in English (see above).",
                    },
                    "title": {
                        "type": "string", "maxLength": TITLE_MAX,
                        "description": "A short title of the picture in the user's language (e.g. « Chat "
                                       "astronaute »).",
                    },
                    "aspect": {
                        "type": "string", "enum": list(ASPECTS),
                        "description": "Format: square (default), landscape (3:2), portrait (2:3), wide (16:9), "
                                       "tall (9:16, a phone wallpaper or a story).",
                    },
                    "negative_prompt": {
                        "type": "string", "maxLength": NEGATIVE_MAX,
                        "description": "Optional: what the picture must NOT show (e.g. text, watermark, people).",
                    },
                    "seed": {
                        "type": "integer", "minimum": 0, "maximum": SEED_MAX,
                        "description": "Optional: a seed to get the same picture again; leave it out otherwise.",
                    },
                    "edit": {
                        "type": "string", "enum": ["new", "change"],
                        "description": "\"change\": edit photos attached to this message or, if none, the last Bird "
                                       "picture in this conversation. \"new\" (default): unrelated new picture.",
                    },
                },
                "required": ["prompt"],
                "additionalProperties": False,
            },
        },
    }
]
IMAGE_NAMES = frozenset(t["function"]["name"] for t in IMAGE_SCHEMAS)
IMAGE_EXAMPLES = {
    "generate_image": '{"prompt": "An astronaut cat floating in space, Earth in the background, photorealistic, '
                      'soft rim light", "title": "Chat astronaute", "aspect": "square"}',
}
IMAGE_TEXT = {  # the « available tools » panel (birds/web/server.py tools_info)
    "generate_image": ("Crée une image ou retouche une photo jointe (IA, selon le service disponible)",
                       "Creates a picture or edits an attached photo (AI, depending on the service available)"),
    "generate_image_off": ("Désactivé ici : aucun service d'image n'est configuré sur ce déploiement",
                           "Off here: no image service is configured on this deployment"),
}  # fmt: skip
