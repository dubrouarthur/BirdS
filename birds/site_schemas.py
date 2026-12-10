"""The schema of ``look_at_site`` (birds/harness/tools/site.py, docs/LOOK_AT_SITE.md): look at a public web page to
draw design inspiration from it. Not part of the trained set: offered when the router (the model) chooses the module
« look_at_site » (catalog.py), to a model that writes its pages freely (Bird 35B)."""

from __future__ import annotations

SITE_SCHEMAS: list[dict] = [
    {
        "type": "function",
        "function": {
            "name": "look_at_site",
            "description": (
                "Look at a public web page the user names, to draw design inspiration from it: Bird opens it in its "
                "own browser (offline, without the site's scripts) and returns its palette, fonts, type scale, "
                "spacing, corner radius, layout and components, with a screenshot. Use it when the user asks to be "
                "inspired by a site, to copy a site's style or look, or to compare their page with one. Inspiration "
                "only: never copy the site's text, logo or pictures."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "The page's address as the user gave it (e.g. "
                            "https://www.example.com or example.com)."},
                    "what": {"type": "string", "description": "Optional: what to look at most (e.g. colours, the "
                             "header, the pricing table)."},
                },
                "required": ["url"],
                "additionalProperties": False,
            },
        },
    }
]
SITE_NAMES = frozenset(t["function"]["name"] for t in SITE_SCHEMAS)
SITE_TEXT = {  # the « available tools » panel (birds/web/server.py tools_info)
    "look_at_site": ("Regarde un site public pour s'en inspirer : capture, palette, polices et mise en page, lues par "
                     "le serveur de Bird sans exécuter le site ; l'inspiration, jamais la copie",
                     "Looks at a public site for inspiration: screenshot, palette, fonts and layout, read by Bird's "
                     "server without running the site; inspiration, never a copy"),
    "look_at_site_off": ("Désactivé ici : regarder un site pour s'en inspirer est proposé avec Bird 35B, dans le "
                         "canevas de code",
                         "Off here: looking at a site for inspiration comes with Bird 35B, in the code canvas"),
}  # fmt: skip
