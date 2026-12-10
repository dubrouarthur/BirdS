"""Every property of every product tool declares its ``type`` (nested objects and array items included).

An untyped property leaves the server's tool parser (llama.cpp ``--jinja``, vLLM) and Bird's own repair guessing what
a value is: « 0612345678 » or « 3.10 » could come back as numbers. Checked on all of PRODUCT_TOOLS
(docs/measures/toolcall-verify-35b-fast-2026-12-10.md)."""

from __future__ import annotations

from birds.harness import guard
from birds.tools import PRODUCT_TOOLS

COMBINATORS = ("anyOf", "oneOf", "allOf", "$ref")


def untyped(node: dict, path: str) -> list[str]:
    bad = []
    if not isinstance(node, dict):
        return bad
    for key, spec in (node.get("properties") or {}).items():
        p = f"{path}.{key}"
        if not isinstance(spec, dict) or ("type" not in spec and not any(c in spec for c in COMBINATORS)):
            bad.append(p)
        bad += untyped(spec, p) if isinstance(spec, dict) else []
    items = node.get("items")
    if isinstance(items, dict):
        if "type" not in items and not any(c in items for c in COMBINATORS):
            bad.append(path + "[]")
        bad += untyped(items, path + "[]")
    extra = node.get("additionalProperties")
    if isinstance(extra, dict):
        if "type" not in extra and not any(c in extra for c in COMBINATORS):
            bad.append(path + "{*}")
        bad += untyped(extra, path + "{*}")
    return bad


def test_walker_finds_untyped_nested_properties():
    schema = {"type": "object", "properties": {
        "a": {"description": "no type"},
        "b": {"type": "array", "items": {"properties": {"c": {"type": "string"}, "d": {}}}},
        "e": {"anyOf": [{"type": "string"}, {"type": "number"}]},
        "f": {"type": "object", "additionalProperties": {"description": "no type"}},
    }}  # fmt: skip
    assert untyped(schema, "t") == ["t.a", "t.b[]", "t.b[].d", "t.f{*}"]


def test_every_product_tool_property_is_typed():
    assert len(PRODUCT_TOOLS) >= 46
    bad = [p for t in PRODUCT_TOOLS for p in untyped(t["function"]["parameters"], t["function"]["name"])]
    assert bad == []


def test_guard_schemas_are_typed_too():
    # the guard validates against its own copies (a few keys added): they must stay typed as well
    bad = [p for name, schema in guard.SCHEMAS.items() for p in untyped(schema, name)]
    assert bad == []


def test_every_tool_is_an_object_with_known_required_keys():
    for t in PRODUCT_TOOLS:
        params = t["function"]["parameters"]
        assert params.get("type") == "object", t["function"]["name"]
        assert set(params.get("required") or []) <= set(params.get("properties") or {}), t["function"]["name"]
