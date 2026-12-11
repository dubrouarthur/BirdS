"""Server-side finishing of the open-data cards (birds/harness/tools/opendata) before they reach the browser.

The browser never contacts a third party (strict CSP): the entity card's Wikimedia picture becomes a signed
same-origin ``/api/img`` URL, and the commune and route cards get a signed static map (``/api/map``). Everything else in a
card comes from the tool's result as it is. A picture without a known licence was already dropped by the tool.
"""

from __future__ import annotations

from urllib.parse import urlsplit

TYPES = ("calendar", "entity", "tenders", "papers", "commune", "quote", "plot", "route", "identifier", "water", "brief", "draw", "energy", "demarche", "recipe", "air", "risks", "dpe", "medicine", "fuel", "schools", "diagram", "qr", "connector")  # quote: markets; plot: the grapher; route: road routes
IMAGE_TTL = 7 * 86400.0
_IMAGE_HOSTS = {"upload.wikimedia.org"}


def prepare(w: dict, secret: bytes, layer: str = "osm", geo_on: bool = True) -> dict:
    from . import tokens
    from .widgets import _map_for

    if w.get("type") == "entity":
        img = w.get("image") or None
        src = str((img or {}).get("src") or "")
        try:
            host = (urlsplit(src).hostname or "").lower()
        except ValueError:
            host = ""
        if img and src.startswith("https://") and host in _IMAGE_HOSTS and img.get("license"):
            img["src"] = tokens.sign_image_url(src, secret, IMAGE_TTL)
        else:
            w["image"] = None
    elif w.get("type") == "commune":
        pts = []
        a = w.get("address") or {}
        if a.get("lat") is not None and a.get("lon") is not None:
            pts = [(a["lat"], a["lon"])]
        else:
            c = (w.get("communes") or [{}])[0] or {}
            if w.get("mode") == "commune" and c.get("lat") is not None and c.get("lon") is not None:
                pts = [(c["lat"], c["lon"])]
        kind = "address" if w.get("mode") == "address" else "city"
        w["map"] = _map_for(pts, secret, kind, layer) if (pts and geo_on) else None
    elif w.get("type") == "route":
        # the frame fits the whole line (its box and both ends); the line itself is drawn by the browser over the
        # same Web-Mercator frame, from the tool's points only
        b = w.get("bbox") or []
        pts = [(w["from"]["lat"], w["from"]["lon"]), (w["to"]["lat"], w["to"]["lon"])]
        if len(b) == 4:
            pts += [(b[0], b[1]), (b[2], b[3])]
        w["map"] = _map_for(pts, secret, "", layer) if geo_on else None
    elif w.get("type") == "connector":
        # MCP connectors (birds/harness/tools/connectors.py): each candidate's « Connecter » is signed here, so the
        # address connected is exactly the one the card shows (birds/web/studio/chat_connectors.py)
        from .studio.chat_connectors import card_token

        for c in w.get("candidates") or []:
            if isinstance(c, dict) and c.get("url") and not c.get("refused") and not c.get("linked"):
                c["token"] = card_token(c, secret)
    elif w.get("type") == "recipe":
        # the dish's picture, as the pictures of the pages read under a web answer: signed, served by this server
        # (never by the publisher's host), credited by the card's source line; anything else is no picture
        src = str(w.get("image") or "")
        ok = src.startswith("https://") and len(src) < 1000
        w["image"] = tokens.sign_image_url(src, secret, IMAGE_TTL) if ok else ""
    return w
