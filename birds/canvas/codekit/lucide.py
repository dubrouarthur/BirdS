"""Optional, passive SVGs from lucide-static 1.91.0. See LUCIDE-LICENSE and docs/THIRD_PARTY.md.

These six icons are outside the Feather derivative list in the pinned license. Keep
the ISC notice in every example so it travels in the HTML itself, including ZIPs.
"""

from __future__ import annotations

NOTICE = """<!-- lucide-static 1.91.0
ISC License

Copyright (c) 2026 Lucide Icons and Contributors

Permission to use, copy, modify, and/or distribute this software for any
purpose with or without fee is hereby granted, provided that the above
copyright notice and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES
WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF
MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR
ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN
ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF
OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.
-->"""

# Original SVG child elements, without XML namespace, comments or wrapper attributes.
ICONS = {
    "house": '<path d="M15 21v-8a1 1 0 0 0-1-1h-4a1 1 0 0 0-1 1v8"/><path d="M3 10a2 2 0 0 1 .709-1.528l7-6a2 2 0 0 1 2.582 0l7 6A2 2 0 0 1 21 10v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "route": '<path d="M9 5h8.5a1 1 0 0 1 0 7h-11a1 1 0 0 0 0 7H15"/><circle cx="18" cy="19" r="3"/><circle cx="6" cy="5" r="3"/>',
    "map-pin": '<path d="M20 10c0 4.993-5.539 10.193-7.399 11.799a1 1 0 0 1-1.202 0C9.539 20.193 4 14.993 4 10a8 8 0 0 1 16 0"/><circle cx="12" cy="10" r="3"/>',
    "image": '<rect width="18" height="18" x="3" y="3" rx="2" ry="2"/><circle cx="9" cy="9" r="2"/><path d="m21 15-3.086-3.086a2 2 0 0 0-2.828 0L6 21"/>',
    "calendar-days": '<path d="M8 2v3"/><path d="M16 2v3"/><rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 9h18"/><path d="M8 13h.01"/><path d="M12 13h.01"/><path d="M16 13h.01"/><path d="M8 17h.01"/><path d="M12 17h.01"/><path d="M16 17h.01"/>',
    "book-open": '<path d="M12 5v16"/><path d="M20.001 19A2 2 0 0 0 22 17V5a2 2 0 0 0-1.999-2L16 3.002A5 5 0 0 0 12 5a5 5 0 0 0-4-2H4a2 2 0 0 0-2 2v12a2 2 0 0 0 1.999 2H8a5 5 0 0 1 4 2 5 5 0 0 1 4-2z"/>',
}


def icon(name: str) -> str:
    """Decoration beside visible text. No raw user values, URLs or executable tags."""
    return (
        '<svg aria-hidden="true" width="22" height="22" viewBox="0 0 24 24" fill="none" '
        'stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
        + ICONS[name]
        + "</svg>"
    )


def _links(lang: str) -> str:
    route, book = ("Itinéraires", "Carnet") if lang == "fr" else ("Routes", "Journal")
    return (
        NOTICE + '\n<div class="trails">'
        f'<a href="guide.html">{icon("route")}{route}</a>'
        f'<a href="journal.html">{icon("book-open")}{book}</a></div>\n'
        "<style>.trails{display:flex;gap:1em;flex-wrap:wrap}"
        ".trails a{display:flex;align-items:center;gap:.5em;min-height:44px;color:inherit;text-underline-offset:.23em}</style>"
    )


LINKS = {
    "fr": "liens avec icônes Lucide intégrées, garder la notice ISC",
    "en": "links with inline Lucide icons, keep the ISC notice",
    "code": _links("fr"),
    "code_en": _links("en"),
}


def guide(lang: str) -> str:
    intro = (
        "# Icônes Lucide hors ligne\n"
        "Si utile, copie les SVG choisis à côté d’un libellé visible. Ils héritent de sa couleur. "
        "Copie aussi le commentaire de licence complet dans chaque fichier qui les contient."
        if lang == "fr"
        else "# Offline Lucide icons\n"
        "Optionally copy selected SVGs beside a visible label. They inherit its colour. "
        "Include the full licence comment in every file containing these icons."
    )
    return (
        intro
        + "\n\n```html\n"
        + _links(lang)
        + "\n"
        + "".join(f"<!-- {name} -->\n{icon(name)}\n" for name in ICONS if name not in ("route", "book-open"))
        + "```\n"
    )
