"""The static OpenAPI 3.1 description of the Bird API v1 (site/assets/bird-api-openapi.json), built from the request
models of birds/web/api_v1.py. The app keeps ``openapi_url=None``: the file is published as is, and
tests/test_openapi_contract.py checks it still matches the mounted routes and the models.

Regenerate: .venv/bin/python -m birds.web.api_openapi > site/assets/bird-api-openapi.json
"""

from __future__ import annotations

import json

from . import api_v1 as V

ROUTES = {
    ("post", "/api/v1/run"): ("RunBody", "Run", "Le harnais complet de Bird (raisonnement, vision, outils)."),
    ("post", "/api/v1/documents/extract"): ("ExtractBody", "DocumentExtract",
                                            "Extraire des données selon votre JSON Schema, citées."),
    ("post", "/api/v1/documents/ask"): ("AskBody", "DocumentAnswer", "Répondre à une question sur des documents, citée."),
    ("post", "/api/v1/documents/summarize"): ("SummarizeBody", "DocumentSummary",
                                              "Résumer des documents, points clés par page."),
    ("post", "/api/v1/documents/ocr"): ("OcrBody", "DocumentOcr", "Lire le texte des documents, page par page, OCR compris."),
    ("post", "/api/v1/chat/completions"): ("ChatCompletionsBody", "ChatCompletion", "Compatibilité OpenAI Chat Completions."),
    ("get", "/api/v1/models"): (None, "Models", "Le modèle et ses capacités."),
    ("get", "/api/v1/me"): (None, "Me", "La clé, ses limites, la tarification bêta."),
    ("get", "/api/v1/wallet"): (None, "Wallet", "Le solde de crédits et les 50 derniers mouvements."),
}  # fmt: skip
ERRORS = ("400", "401", "402", "403", "409", "413", "415", "422", "429", "500", "503", "504")
GET_ERRORS = ("400", "401", "403", "429", "500", "503")

_STR, _INT, _BOOL, _NUM = {"type": "string"}, {"type": "integer"}, {"type": "boolean"}, {"type": "number"}
_ARR = {"type": "array"}


def _obj(required: list[str], props: dict) -> dict:
    return {"type": "object", "required": required, "properties": props}


def responses() -> dict:
    """The response objects (what tests/test_openapi_contract.py checks real responses against)."""
    ints = {"type": "array", "items": _INT}
    document = _obj(["name", "kind", "pages_total", "pages_read", "pages_ocr", "pages_unread", "coverage"], {
        "name": _STR, "kind": {"enum": ["pdf", "docx", "xlsx", "pptx", "image", "text"]},
        "pages_total": {"type": ["integer", "null"]}, "pages_read": ints, "pages_ocr": ints, "pages_unread": ints,
        "coverage": {"enum": ["complete", "partial", "none"]}, "error": _STR})
    usage = _obj(["input_tokens", "output_tokens", "seconds"], {
        "input_tokens": _INT, "output_tokens": _INT, "cached_tokens": _INT, "seconds": _NUM,
        "energy_wh": {"type": ["number", "null"]}, "co2_g": {"type": ["number", "null"]},
        "energy_method": {"type": ["string", "null"]}})
    credits = _obj(["charged", "balance", "breakdown"], {"charged": _INT, "balance": {"type": ["integer", "null"]},
                                                         "breakdown": {"type": "object"}})
    common = {"documents": {"type": "array", "items": {"$ref": "#/components/schemas/Document"}},
              "warnings": {"type": "array", "items": _STR}, "reasoning": _obj(["level", "chosen_by"], {
                  "level": _STR, "chosen_by": {"enum": ["model", "caller"]}, "summary": _ARR, "plan": _ARR}),
              "usage": {"$ref": "#/components/schemas/Usage"}, "credits": {"$ref": "#/components/schemas/Credits"},
              "metadata": {"type": "object"}, "id": _STR, "status": {"enum": ["completed", "incomplete"]}}
    req = ["id", "object", "status", "documents", "warnings", "usage", "credits"]
    cite = _obj(["file", "page", "quote", "verified"], {"n": _INT, "file": {"type": ["string", "null"]}, "page": _INT,
                                                       "quote": _STR, "verified": _BOOL,
                                                       "value_in_quote": {"type": ["boolean", "null"]}})
    verr = {"type": "array", "items": _obj(["path", "message"], {"path": _STR, "keyword": _STR, "message": _STR})}
    return {
        "Document": document, "Usage": usage, "Credits": credits, "Citation": cite,
        "Run": _obj(req + ["model", "stop_reason", "answer", "data", "steps"], {
            **common, "object": {"const": "run"}, "api_version": {"const": "v1"}, "model": _STR,
            "stop_reason": {"enum": ["end", "length", "time", "confirmation_required"]},
            "answer": _obj(["text", "citations"], {"text": _STR, "citations": _ARR}), "data": {},
            "data_check": {"type": ["object", "null"]}, "images_read": _ARR, "sources": _ARR, "cards": _ARR,
            "files": _ARR, "steps": _ARR}),
        "DocumentExtract": _obj(req + ["data", "citations", "unverified", "missing", "validation"], {
            **common, "object": {"const": "document.extract"}, "data": {},
            "citations": {"type": "object", "additionalProperties": {"type": "array",
                                                                     "items": {"$ref": "#/components/schemas/Citation"}}},
            "unverified": {"type": "array", "items": _STR}, "missing": {"type": "array", "items": _STR},
            "validation": _obj(["valid", "repaired", "errors"], {"valid": _BOOL, "repaired": _BOOL, "errors": verr})}),
        "DocumentAnswer": _obj(req + ["answer", "found", "citations"], {
            **common, "object": {"const": "document.answer"}, "answer": _STR, "found": _BOOL,
            "citations": {"type": "array", "items": {"$ref": "#/components/schemas/Citation"}}}),
        "DocumentSummary": _obj(req + ["summary", "key_points"], {
            **common, "object": {"const": "document.summary"}, "summary": _STR,
            "key_points": {"type": "array", "items": _obj(["text", "pages"], {"text": _STR, "file": _STR,
                                                                              "pages": ints})}}),
        "DocumentOcr": _obj(req + ["pages"], {
            **common, "object": {"const": "document.ocr"},
            "pages": {"type": "array", "items": _obj(["file", "page", "kind", "text"], {
                "file": _STR, "page": _INT, "kind": {"enum": ["text", "ocr", "unreadable"]}, "text": _STR})}}),
        "ChatCompletionsBody": _obj(["messages"], {
            "model": _STR, "messages": {"type": "array", "minItems": 1, "items": _obj(["role", "content"], {
                "role": {"enum": ["user", "assistant", "system", "developer"]},
                "content": {"type": ["string", "array"]}})},
            "stream": _BOOL, "max_tokens": _INT, "max_completion_tokens": _INT, "response_format": {"type": "object"},
            "bird": {"type": "object", "description": "reasoning, tools, instructions, lang, metadata (RunBody)"}}),
        "ChatCompletion": _obj(["id", "object", "created", "model", "choices", "usage", "bird"], {
            "id": {"type": "string", "pattern": "^chatcmpl-"}, "object": {"const": "chat.completion"},
            "created": _INT, "model": _STR, "choices": {"type": "array", "items": _obj(["index", "message",
                                                                                         "finish_reason"], {
                "index": _INT, "message": _obj(["role", "content"], {"role": {"const": "assistant"}, "content": _STR,
                                                                     "refusal": {"type": ["string", "null"]}}),
                "finish_reason": {"enum": ["stop", "length", "content_filter"]}})},
            "usage": _obj(["prompt_tokens", "completion_tokens", "total_tokens"], {
                "prompt_tokens": _INT, "completion_tokens": _INT, "total_tokens": _INT}), "bird": {"type": "object"}}),
        "Models": _obj(["object", "data"], {"object": {"const": "list"}, "data": {"type": "array", "items": _obj(
            ["id", "object", "capabilities"], {"id": _STR, "object": {"const": "model"}, "capabilities": {"type": "object"}})}}),
        "Me": _obj(["key", "limits", "pricing"], {"key": _obj(["prefix", "mode"], {"prefix": _STR, "mode": {
            "enum": ["live", "test"]}}), "limits": {"type": "object"}, "pricing": _obj(["unit", "status"], {
                "unit": _STR, "status": {"const": "beta"}})}),
        "Wallet": _obj(["balance", "unit", "ledger"], {"balance": _INT, "unit": _STR, "ledger": {"type": "array",
            "items": _obj(["delta", "reason"], {"at": {}, "delta": _INT, "reason": {
                "enum": ["grant", "hold", "settle_refund", "admin_debit"]}, "ref": _STR,
                "key_prefix": {"type": ["string", "null"]}})}}),
    }  # fmt: skip


def spec() -> dict:
    schemas: dict = {}
    for name in ("RunBody", "ExtractBody", "AskBody", "SummarizeBody", "OcrBody"):
        s = getattr(V, name).model_json_schema(ref_template="#/components/schemas/{model}", by_alias=True)
        schemas.update(s.pop("$defs", {}))
        schemas[name] = s
    # /run takes user and assistant messages (system words go in ``instructions``); the compatibility route maps
    # its system and developer messages itself (ChatCompletionsBody)
    schemas["MessageIn"]["properties"]["role"]["enum"] = ["user", "assistant"]
    schemas.update(responses())
    schemas["Error"] = {
        "type": "object",
        "required": ["error"],
        "properties": {"error": {"type": "object", "required": ["type", "code", "message", "request_id", "retryable"],
                                 "properties": {"type": {"type": "string"}, "code": {"type": "string"},
                                                "message": {"type": "string"}, "param": {"type": ["string", "null"]},
                                                "request_id": {"type": "string"}, "retryable": {"type": "boolean"}}}},
    }  # fmt: skip
    paths: dict = {}
    for (method, path), (model, out, summary) in ROUTES.items():
        ok = {"application/json": {"schema": {"$ref": f"#/components/schemas/{out}"}}}
        if method == "post":
            ok["text/event-stream"] = {"schema": {"type": "string", "description": "stream: true (docs/API.md §7)"}}
        op: dict = {"summary": summary, "security": [{"bearer": []}],
                    "responses": {"200": {"description": "OK", "content": ok},
                                  **{c: {"description": "Error", "content": {"application/json": {
                                      "schema": {"$ref": "#/components/schemas/Error"}}}}
                                     for c in (ERRORS if method == "post" else GET_ERRORS)}}}  # fmt: skip
        if method == "post":
            body = {"$ref": f"#/components/schemas/{model}"}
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
