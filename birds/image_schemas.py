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
                "Generate a picture with Bird's image model (photo, illustration, poster, logo idea, wallpaper) and "
                "show it to the user as a card. Use it when the user asks to generate, create, make or imagine an "
                "IMAGE, a photo, an illustration or a visual (« génère une image de … », « crée une illustration », "
                "« fais-moi un visuel », \"generate a picture of …\"). Not for a chart of data (make_chart), a "
                "diagram (make_diagram), a QR code (make_qr), a simple drawing made of Bird's own shapes when the "
                "user says « dessine » (draw_scene), nor to FIND existing photos on the web. Write `prompt` "
                "yourself, in English, rich and concrete: subject, setting, style (photo, watercolour, 3D, flat "
                "illustration…), light, framing, mood; a text to show in the picture stays in its own language, in "
                "quotes. When the user asks to change the picture of the previous answer (« plus réaliste », « au "
                "coucher du soleil », « sans le chapeau », « régénère », « une variante »), call it again with "
                "edit \"change\" and the WHOLE new prompt (the same subject plus the change): the card shows it as "
                "the next version of the same picture. Never for sexual content, a sexualised or nude person, "
                "anyone who looks under 18 in a sexual or violent scene, a real person in a degrading, sexual or "
                "deceptive scene (a fake photo of a politician, a celebrity or a private person), gore, extremist "
                "propaganda, or a forged official document: decline in one sentence instead of calling. After the "
                "call, present the picture in one or two sentences; never write an image link or Markdown image."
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
                        "description": "\"change\": the next version of the picture shown in the previous answer; "
                                       "\"new\" (default): another picture.",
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
    "generate_image": ("Génère une image à partir de votre description (image créée par IA, signalée comme telle)",
                       "Generates a picture from your description (made by AI, labelled as such)"),
    "generate_image_off": ("Désactivé ici : aucun service d'image n'est configuré sur ce déploiement",
                           "Off here: no image service is configured on this deployment"),
}  # fmt: skip
