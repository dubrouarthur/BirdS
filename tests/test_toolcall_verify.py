"""scripts/toolcall_verify.py offline: the frozen set, the scorer on recorded outputs (known numbers), the gate."""

from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

from birds.harness.chatroute import call_text

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def tv():
    spec = importlib.util.spec_from_file_location("toolcall_verify", ROOT / "scripts" / "toolcall_verify.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _call(name: str, **params) -> str:
    """A call as the raw route reads it (the model's own XML format, values written as the model writes them)."""
    body = "".join(f"<parameter={k}>\n{v}\n</parameter>\n" for k, v in params.items())
    return f"<tool_call>\n<function={name}>\n{body}</function>\n</tool_call>"


# ---------------------------------------------------------------- the frozen set


def test_set_is_frozen_balanced_and_uses_real_tools(tv):
    cases, sha = tv.load_set()
    assert sha == hashlib.sha256(tv.SET.read_bytes()).hexdigest()
    assert len(cases) == 40 and len({c["id"] for c in cases}) == 40
    assert sum(c["lang"] == "fr" for c in cases) == 20 and sum(c["lang"] == "en" for c in cases) == 20
    assert sum(bool(c["want"]) for c in cases) == 28 and sum(not c["want"] for c in cases) == 12
    assert sum(bool(c.get("stability")) for c in cases) == 12
    wanted = {n for c in cases for n in c["want"]}
    assert wanted <= set(tv.OFFERED_NAMES)
    assert len(wanted) >= 18  # varied catalogue tools, not one tool asked 28 times
    asks = " ".join(c["ask"] for c in cases)
    for trap in ("73282932000074", "0612345678", "FR7630006000011234567890189", "59100", "3.10", "1234,56",
                 "99.99", "2026-12-15"):  # fmt: skip
        assert trap in asks
    # the frozen set is the one the committed measure ran on
    measure = json.loads((ROOT / "docs" / "measures" / "toolcall-verify-35b-fast-2026-12-10.json").read_text())
    assert measure["meta"]["set_sha256"] == sha


def test_offered_tools_are_the_product_schemas_without_session_bound_ones(tv):
    from birds.tools import PRODUCT_TOOLS

    assert all(t in PRODUCT_TOOLS for t in tv.OFFERED)  # the very objects, not copies or toy tools
    assert "get_weather" in tv.OFFERED_NAMES and "recall" not in tv.OFFERED_NAMES
    assert len(tv.OFFERED) == len(PRODUCT_TOOLS) - len(tv.SESSION_BOUND)


# ---------------------------------------------------------------- the scorer on recorded outputs


def _records(tv):
    cases = {c["id"]: c for c in tv.load_set()[0]}
    raw = [
        # SIRET written as a bare number: decoded as an integer (schema KO before), the guard writes it back
        {"id": "fr-siret", "route": "raw", "finish_native": "stop", "seconds": 1.0, "prompt_tokens": 100,
         "completion_tokens": 20, "text": _call("check_identifier", value="73282932000074", kind="siret")},
        {"id": "fr-weather-lyon", "route": "raw", "finish_native": "stop", "seconds": 2.0, "prompt_tokens": 100,
         "completion_tokens": 10, "text": _call("get_weather", place="Lyon", day="demain")},
        {"id": "fr-none-hello", "route": "raw", "finish_native": "stop", "seconds": 0.5, "prompt_tokens": 90,
         "completion_tokens": 5, "text": "Bonjour ! Je vais bien, merci."},
        # a false trigger
        {"id": "fr-none-thanks", "route": "raw", "finish_native": "stop", "seconds": 0.5, "prompt_tokens": 90,
         "completion_tokens": 8, "text": _call("get_weather", place="Paris")},
        # cut in the middle of a call: malformed, and no call is read (a false negative)
        {"id": "fr-qr-text-310", "route": "raw", "finish_native": "length", "seconds": 4.0, "prompt_tokens": 95,
         "completion_tokens": 1024, "text": "<tool_call>\n<function=make_qr>\n<parameter=kind>\ntext"},
    ]  # fmt: skip
    native = {"choices": [{"finish_reason": "tool_calls", "message": {"content": None, "tool_calls": [
        {"type": "function", "function": {"name": "make_qr", "arguments": '{"kind": "text", "data": 3.1}'}}]}}],
        "system_fingerprint": "b1234-abc", "model": "bird-35b-fast"}  # fmt: skip
    chat = [
        # the server parsed « 3.10 » as the number 3.1: native schema KO; read back by Bird, the guard repairs the type
        # but the trap value is lost (« 3.1 », not « 3.10 »)
        {"id": "fr-qr-text-310", "route": "chat", "finish_native": "tool_calls", "seconds": 3.0, "prompt_tokens": 120,
         "completion_tokens": 30, "response": native, "text": call_text("make_qr", {"kind": "text", "data": 3.1})},
        {"id": "fr-none-hello", "route": "chat", "seconds": 0.2, "text": "",
         "error": "bad_request: HTTP 400"},
    ]  # fmt: skip
    recs = raw + chat
    for r in recs:
        r["judged"] = tv.judge(cases[r["id"]], r)
    return list(cases.values()), recs


def test_judge_reads_calls_schema_and_traps(tv):
    _, recs = _records(tv)
    siret = recs[0]["judged"]["calls"][0]
    assert siret["name"] == "check_identifier" and siret["arguments"]["value"] == 73282932000074
    assert siret["before"] is False and "string" in siret["why_before"]
    assert siret["after"] is True and siret["repaired"]["value"] == "73282932000074"
    assert siret["traps"] == [("value|name", True)]
    assert recs[4]["judged"]["calls"] == [] and recs[4]["judged"]["malformed"] == [
        "tool call opened and never finished"
    ]
    lost = recs[5]["judged"]["calls"][0]
    assert lost["before"] is False and lost["after"] is True and lost["traps"] == [("data", False)]
    assert recs[5]["judged"]["native"] == [{"name": "make_qr", "before": False}]
    assert recs[6]["judged"]["malformed"][0].startswith("error: bad_request")


def test_summary_gives_known_numbers(tv):
    cases, recs = _records(tv)
    s = tv.summarize(cases, recs)
    raw = s["raw"]
    assert (raw["TP"], raw["FP"], raw["FN"], raw["TN"]) == (2, 1, 1, 1)
    assert raw["precision"] == 0.667 and raw["recall"] == 0.667 and raw["f1"] == 0.667
    assert raw["right_tool"] == 2 and raw["right_tool_rate"] == 0.667
    assert raw["calls"] == 3 and raw["schema_before"] == 0.667 and raw["schema_after"] == 1.0
    assert raw["traps"] == 1 and raw["traps_kept"] == 1
    assert raw["malformed"] == 1 and raw["finish"] == {"length": 1, "stop": 4}
    assert raw["seconds_mean"] == 1.6 and raw["prompt_tokens"] == 475 and raw["completion_tokens"] == 1067
    chat = s["chat"]
    assert (chat["TP"], chat["FP"], chat["FN"], chat["TN"]) == (1, 0, 0, 1)
    assert chat["f1"] == 1.0 and chat["schema_before"] == 0.0 and chat["schema_after"] == 1.0
    assert chat["traps"] == 1 and chat["traps_kept"] == 0
    assert chat["malformed"] == 1 and chat["native_calls"] == 1 and chat["native_schema_before"] == 0.0
    assert chat["finish"] == {"None": 1, "tool_calls": 1}


def test_trap_matching_rules(tv):
    case = {"want": ["convert_currency"], "expect": {"amount": {"eq": 1234.56}, "from|to": {"has": "CHF"}}}
    assert tv.trap_kept(case, {"amount": 1234.56, "from": "EUR", "to": "CHF"}) == [("amount", True), ("from|to", True)]
    assert tv.trap_kept(case, {"amount": "1234,56", "to": "EUR"}) == [("amount", True), ("from|to", False)]
    assert tv.trap_kept(case, {"amount": 123456}) == [("amount", False), ("from|to", False)]
    assert tv.trap_kept({"expect": {"phone": {"eq": "0612345678"}}}, {"phone": "612345678"}) == [("phone", False)]


def test_agreement_between_two_passes(tv):
    _, recs = _records(tv)
    again = json.loads(json.dumps(recs))
    again[1]["judged"]["calls"][0]["arguments"] = {"place": "Lyon"}
    again[2]["judged"]["calls"] = [{"name": "get_weather", "arguments": {}}]
    assert tv.agreement(recs, again) == {"n": 7, "same_tools": 0.857, "same_args": 0.714}


def test_rescore_reproduces_a_stored_run(tv, tmp_path):
    cases, recs = _records(tv)
    stored = {"meta": {"set": "evals/toolcall/set.jsonl", "set_sha256": tv.load_set()[1]},
              "records": [{k: v for k, v in r.items() if k != "judged"} for r in recs]}  # fmt: skip
    p = tmp_path / "run.json"
    p.write_text(json.dumps(stored))
    assert tv.rescore(p)["summary"] == tv.summarize(cases, recs)


# ---------------------------------------------------------------- the gate


def _run(f1_raw=1.0, f1_chat=1.0, after_raw=1.0, after_chat=1.0, bad=0, sha="s", prod="raw"):
    def route(f1, after):
        return {"f1": f1, "precision": 1.0, "recall": 1.0, "schema_before": 0.9, "schema_after": after, "calls": 28,
                "malformed": bad, "traps_kept": 10, "seconds_mean": 1.0}  # fmt: skip

    return {"meta": {"set_sha256": sha, "production_route": prod, "system_fingerprint": "b1", "served_model": "m"},
            "summary": {"raw": route(f1_raw, after_raw), "chat": route(f1_chat, after_chat)}}  # fmt: skip


@pytest.mark.parametrize(
    ("new", "fails"),
    [
        (_run(), []),
        (_run(f1_raw=0.95), []),  # a drop of exactly 0.05 passes
        (_run(f1_raw=0.94), ["raw: F1 dropped"]),
        (_run(f1_chat=0.90), ["chat: F1 dropped"]),
        (_run(after_raw=0.96), ["raw (production): schema accuracy after repair"]),
        (_run(after_chat=0.96), []),  # not the production route: reported, not gated
        (_run(after_chat=0.96, prod="chat"), ["chat (production): schema accuracy after repair"]),
        (_run(bad=1), ["raw: 1 malformed", "chat: 1 malformed"]),
        (_run(sha="other"), ["not on the same frozen set"]),
    ],
)
def test_gate(tv, new, fails):
    lines, got = tv.gate(_run(), new)
    assert len(got) == len(fails)
    for want, have in zip(fails, got, strict=True):
        assert want in have
    assert any(line.startswith("[raw production]") for line in lines) == (new["meta"]["production_route"] == "raw")


def test_compare_exit_code(tv, tmp_path, capsys):
    old, good, bad = tmp_path / "old.json", tmp_path / "good.json", tmp_path / "bad.json"
    old.write_text(json.dumps(_run()))
    good.write_text(json.dumps(_run(f1_chat=0.97)))
    bad.write_text(json.dumps(_run(f1_raw=0.80)))
    assert tv.main(["--compare", str(old), str(good)]) == 0
    assert "GATE PASS" in capsys.readouterr().out
    assert tv.main(["--compare", str(old), str(bad)]) == 1
    out = capsys.readouterr().out
    assert "GATE FAIL" in out and "f1 1.0 -> 0.8 (-0.200)" in out
