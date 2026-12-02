"""The static OpenAPI 3.1 description of the Bird API v1 (site/assets/bird-api-openapi.json), built from the request
models of birds/web/api_v1.py. The app keeps ``openapi_url=None``: the file is published as is, and
tests/test_openapi_contract.py checks it still matches the mounted routes and the models.

Regenerate: .venv/bin/python -m birds.web.api_openapi > site/assets/bird-api-openapi.json
"""

from __future__ import annotations

import json

from . import api_v1 as V

ROUTES = {
    ("post", "/api/v1/run"): ("RunBody", "Le harnais complet de Bird (raisonnement, vision, outils)."),
    ("post", "/api/v1/documents/extract"): ("ExtractBody", "Extraire des données selon votre JSON Schema, citées."),
    ("post", "/api/v1/documents/ask"): ("AskBody", "Répondre à une question sur des documents, citée."),
    ("post", "/api/v1/documents/summarize"): ("SummarizeBody", "Résumer des documents, points clés par page."),
    ("post", "/api/v1/documents/ocr"): ("OcrBody", "Lire le texte des documents, page par page, OCR compris."),
    ("post", "/api/v1/chat/completions"): (None, "Compatibilité OpenAI Chat Completions."),
    ("get", "/api/v1/models"): (None, "Le modèle et ses capacités."),
    ("get", "/api/v1/me"): (None, "La clé, ses limites, la tarification bêta."),
    ("get", "/api/v1/wallet"): (None, "Le solde de crédits et les 50 derniers mouvements."),
}
ERRORS = ("400", "401", "402", "403", "409", "413", "415", "422", "429", "500", "503", "504")


def spec() -> dict:
    schemas: dict = {}
    for name in ("RunBody", "ExtractBody", "AskBody", "SummarizeBody", "OcrBody"):
        s = getattr(V, name).model_json_schema(ref_template="#/components/schemas/{model}", by_alias=True)
        schemas.update(s.pop("$defs", {}))
        schemas[name] = s
    schemas["Error"] = {
        "type": "object",
        "required": ["error"],
        "properties": {"error": {"type": "object", "required": ["type", "code", "message", "request_id", "retryable"],
                                 "properties": {"type": {"type": "string"}, "code": {"type": "string"},
                                                "message": {"type": "string"}, "param": {"type": ["string", "null"]},
                                                "request_id": {"type": "string"}, "retryable": {"type": "boolean"}}}},
    }  # fmt: skip
    paths: dict = {}
    for (method, path), (model, summary) in ROUTES.items():
        op: dict = {"summary": summary, "security": [{"bearer": []}],
                    "responses": {"200": {"description": "OK (JSON, or text/event-stream with stream: true)"},
                                  **{c: {"description": "Error", "content": {"application/json": {
                                      "schema": {"$ref": "#/components/schemas/Error"}}}} for c in ERRORS}}}  # fmt: skip
        if method == "post":
            body = {"$ref": f"#/components/schemas/{model}"} if model else {"type": "object"}
            op["requestBody"] = {"required": True, "content": {"application/json": {"schema": body}}}
            op["parameters"] = [{"name": "Idempotency-Key", "in": "header", "required": False,
                                 "schema": {"type": "string", "pattern": "^[A-Za-z0-9_-]{8,128}$"}}]  # fmt: skip
        paths.setdefault(path, {})[method] = op
    return {
        "openapi": "3.1.0",
        "info": {"title": "Bird API", "version": "v1",
                 "description": "Bird Documents et le harnais complet de Bird, par API. Bêta sur invitation, crédits "
                                "prépayés, tarif bêta susceptible d'évoluer. Conçu en France. Voir docs/API.md."},
        "servers": [{"url": "/"}],
        "components": {"securitySchemes": {"bearer": {"type": "http", "scheme": "bearer",
                                                      "description": "bird_sk_live_… ou bird_sk_test_…"}},
                       "schemas": schemas},
        "paths": paths,
    }  # fmt: skip


def dumps() -> str:
    return json.dumps(spec(), ensure_ascii=False, indent=1, sort_keys=True) + "\n"


if __name__ == "__main__":
    print(dumps(), end="")
