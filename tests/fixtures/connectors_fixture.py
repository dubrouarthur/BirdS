"""A fixture catalogue for the connector library (tests/test_studio_connectors.py and the e2e server): three
connectors served in memory by ``fake_mcp.py``. « Carnet » is open, « Coffre » asks for a bearer token, « Agenda »
only offers OAuth (so it is « bientôt »). The MCP client, the egress checks, the sealing and the API stay the real
ones: only the socket is replaced (an httpx MockTransport routed by the Host header, since the client connects to
the address it checked) and the fixture's names resolve to a public test address.

« Carnet » is catalogued on purpose as **all read-only** (3 of 3) although its ``create_note`` writes: the tests use
it to show that a catalogue entry grants nothing, the server's own annotations gate the calls.
"""

from __future__ import annotations

import httpx
from fake_mcp import FakeMcp

TOKEN = "coffre-token-0123456789-SECRET"
PUBLIC_IP = "93.184.216.34"
CARNET, COFFRE, AGENDA = "https://carnet.example.com/mcp", "https://coffre.example.com/mcp", "https://agenda.example.com/mcp"
_OK = {"fr": "initialize et tools/list réussis contre le serveur de test.",
       "en": "initialize and tools/list succeeded against the test server."}  # fmt: skip
_REFUSED = {"fr": "Le serveur de test répond 401 sans jeton.", "en": "The test server answers 401 without a token."}
CATALOGUE = {
    "version": 1,
    "reviewed": "2026-12-09",
    "categories": [{"id": "notes", "fr": "Notes", "en": "Notes"}, {"id": "agenda", "fr": "Agenda", "en": "Calendar"}],
    "connectors": [
        {"id": "carnet", "name": "Carnet", "publisher": "Bird (test)", "monogram": "Ca", "category": "notes",
         "description": {"fr": "Chercher et créer des notes dans un carnet de test.",
                         "en": "Search and create notes in a test notebook."},
         "url": CARNET, "status": "available", "auth": {"kind": "none"},
         "sends": {"fr": "les mots cherchés et le texte des notes créées",
                   "en": "the words searched and the text of the notes created"},
         "registry": None, "docs_url": "https://carnet.example.com/docs",
         "verified": {"date": "2026-12-09", "result": "open", "server": "Carnet 0.3", "tools": 3, "read_only": 3,
                      "what": _OK}},
        {"id": "coffre", "name": "Coffre", "publisher": "Bird (test)", "monogram": "Co", "category": "notes",
         "description": {"fr": "Le même carnet, derrière un jeton.", "en": "The same notebook, behind a token."},
         "url": COFFRE, "status": "available",
         "auth": {"kind": "bearer", "token_url": "https://coffre.example.com/tokens",
                  "token_note": {"fr": "Un jeton du serveur de test.", "en": "A token of the test server."}},
         "sends": {"fr": "les mots cherchés", "en": "the words searched"},
         "registry": "com.example/coffre",
         "verified": {"date": "2026-12-09", "result": "unauthorized", "server": "", "tools": None, "read_only": None,
                      "what": _REFUSED}},
        {"id": "agenda", "name": "Agenda", "publisher": "Bird (test)", "monogram": "Ag", "category": "agenda",
         "description": {"fr": "Un agenda qui ne propose qu'OAuth.", "en": "A calendar that only offers OAuth."},
         "url": AGENDA, "status": "soon", "auth": {"kind": "oauth"}, "registry": None,
         "docs_url": "https://agenda.example.com/docs",
         "verified": {"date": "2026-12-09", "result": "unauthorized", "server": "", "tools": None, "read_only": None,
                      "what": _REFUSED}},
    ],
}  # fmt: skip


def servers(*, sse: bool = False) -> dict[str, FakeMcp]:
    return {"carnet.example.com": FakeMcp(sse=sse), "coffre.example.com": FakeMcp(token=TOKEN)}


def transport(fakes: dict[str, FakeMcp]) -> httpx.MockTransport:
    """One socket for the fixture's hosts, routed by the Host header; any other host answers as an OAuth server
    does (401 and a WWW-Authenticate header)."""

    def route(request: httpx.Request) -> httpx.Response:
        fake = fakes.get(request.headers.get("host", "").split(":")[0])
        if fake is None:
            return httpx.Response(401, headers={"www-authenticate": 'Bearer realm="OAuth"'})
        status, headers, body = fake.handle(request.method, request.url.path, dict(request.headers), request.content)
        return httpx.Response(status, headers=headers, content=body)

    return httpx.MockTransport(route)
