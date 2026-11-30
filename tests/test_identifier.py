"""Identifier checks (check_identifier): the exact computations (IBAN mod 97 and RIB key, Luhn, the French VAT key,
country formats), finding an identifier in a sentence, the parser on the bench set, grounding and vetoes, the tool
on recorded answers (VIES, the company register), the « format only » path when VIES is down, privacy (no value in
a log line, no cached VIES answer), the card's widget and the scripted demo."""

from __future__ import annotations

import io
import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from birds.harness import Config, Context, catalog, guard
from birds.harness import identifiers as I
from birds.harness import router as R
from birds.harness.guard import ToolError
from birds.harness.tools.opendata import http
from birds.harness.tools.opendata import identifier as T
from birds.web import backends, demo_widgets, opendata_demo
from birds.web.widgets import build_widgets

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import bench_identifier as BI  # noqa: E402

IBAN_FR = "FR76 3000 6000 0112 3456 7890 189"  # the registry's own French sample


def _ctx(lang="fr", recorded=demo_widgets.recorded):
    ctx = Context(config=Config(workspace=Path(tempfile.gettempdir()), audit_file=None), http=None, lang=lang)
    ctx.recorded = recorded
    return ctx


def _run(args, lang="fr", recorded=demo_widgets.recorded):
    ctx = _ctx(lang, recorded)
    text = T.check_identifier(dict(args), ctx)
    return text, ctx.step_info["widget"], ctx


# ---------------------------------------------------------------- exact computations


@pytest.mark.parametrize("iban", [IBAN_FR, "DE89 3704 0044 0532 0130 00", "GB82 WEST 1234 5698 7654 32",
                                  "ES91 2100 0418 4502 0005 1332", "IT60 X054 2811 1010 0000 0123 456",
                                  "NL91 ABNA 0417 1643 00", "BE68 5390 0754 7034", "fr1420041010050500013m02606"])  # fmt: skip
def test_registry_sample_ibans_are_valid(iban):
    got = I.check_iban(iban)
    assert got["valid"] and got["checks"]["mod97"] is True and got["checks"]["length"] is True


def test_one_wrong_character_breaks_the_mod_97_check_and_every_single_digit_typo_is_caught():
    v = I.compact(IBAN_FR)
    for i in range(4, len(v)):
        typo = v[:i] + str((int(v[i]) + 1) % 10) + v[i + 1 :]
        assert not I.check_iban(typo)["valid"], typo


def test_an_iban_says_what_is_wrong_country_length_or_key():
    assert I.check_iban("XX12 3456 7890 1234 5678")["checks"] == {"country": False, "length": None, "mod97": None}
    short = I.check_iban("FR76 3000 6000 0112 3456 7890 18")
    assert short["checks"]["length"] is False and short["checks"]["mod97"] is None and short["expected_length"] == 27
    assert not short["valid"]


def test_a_french_iban_gives_its_bank_branch_and_rib_key_and_names_only_listed_banks():
    post = I.check_iban("FR14 2004 1010 0505 0001 3M02 606")
    assert (post["bank_code"], post["branch_code"], post["bank"]) == ("20041", "01005", "La Banque Postale")
    assert post["checks"]["rib"] is True
    other = I.check_iban(IBAN_FR)
    assert other["bank_code"] == "30006" and "bank" not in other  # a code out of the list is never given a name
    assert "bank_code" not in I.check_iban("DE89370400440532013000")


def test_iban_for_computes_the_check_digits():
    assert I.iban_for("FR", "30006000011234567890189") == I.compact(IBAN_FR)
    assert I.iban_for("de", "370400440532013000") == "DE89370400440532013000"


@pytest.mark.parametrize("value,kind,valid", [("383474814", "siren", True), ("383 474 814 00027", "siret", True),
                                              ("383474815", "siren", False), ("38347481400028", "siret", False),
                                              ("552 100 554", "siren", True)])  # fmt: skip
def test_siren_and_siret_luhn_keys(value, kind, valid):
    got = I.check_siren(value)
    assert (got["kind"], got["valid"]) == (kind, valid)


def test_la_poste_establishments_follow_their_own_rule():
    # 356 000 000 + NIC: valid when Luhn holds or when the digits sum to a multiple of 5
    assert I.check_siren("35600000000048")["valid"]
    odd = next(f"356000000{n:05d}" for n in range(1, 500) if not I.luhn(f"356000000{n:05d}")
               and sum(map(int, f"356000000{n:05d}")) % 5 == 0)  # fmt: skip
    assert I.check_siren(odd)["valid"] and I.check_siren(odd)["la_poste"]


def test_the_french_vat_number_is_computed_from_the_siren():
    assert I.fr_vat_key("383474814") == "89" and I.check_siren("383474814")["vat"] == "FR89383474814"
    assert I.check_vat("FR 89 383 474 814")["valid"]
    bad = I.check_vat("FR00383474814")
    assert bad["checks"]["key"] is False and not bad["valid"]


@pytest.mark.parametrize("value,ok", [("DE129273398", True), ("DE12927339", False), ("IT00743110157", True),
                                      ("NL859048078B01", True), ("ESB58378431", True), ("ATU12345678", True),
                                      ("GR094259216", True), ("EL094259216", True), ("ZZ123456789", False),
                                      ("BE0123456789", True), ("BE2123456789", False)])  # fmt: skip
def test_vat_numbers_follow_their_member_state_format(value, ok):
    got = I.check_vat(value)
    assert got["valid"] is ok
    if value.startswith("GR"):
        assert got["prefix"] == "EL" and got["country"] == "GR"


@pytest.mark.parametrize("value,hint,kind", [(IBAN_FR, "", "iban"), ("FR89383474814", "", "vat"), ("383474814", "", "siren"),
                                             ("38347481400027", "", "siret"), ("89383474814", "vat", "vat"),
                                             ("89383474814", "", ""), ("12345", "", ""), ("bonjour", "", ""),
                                             ("DE89370400440532013000", "", "iban"), ("DE129273398", "", "vat")])  # fmt: skip
def test_the_kind_is_read_from_the_identifier_itself(value, hint, kind):
    assert I.kind_of(value, hint) == kind


def test_identifiers_are_found_in_a_sentence_without_swallowing_its_words():
    t = (f"vérifie l'IBAN {IBAN_FR} et la TVA FR89383474814, siret 383 474 814 00027, tel 06 12 34 56 78, "
         "le 2026-11-30, pour 1 234 567,89 €")  # fmt: skip
    assert I.find(t) == [("iban", I.compact(IBAN_FR)), ("vat", "FR89383474814"), ("siret", "38347481400027")]
    assert I.find("IBAN: GB82 WEST 1234 5698 7654 32 merci") == [("iban", "GB82WEST12345698765432")]
    assert I.find("référence FR2026 du dossier") == [] and I.find("appelle le 06 12 34 56 78") == []


def test_mask_keeps_four_characters_and_two():
    assert I.mask(IBAN_FR) == "FR76…89" and I.compact(IBAN_FR) not in I.mask(IBAN_FR)


# ---------------------------------------------------------------- choice: parser (a hint), catalogue, grounding, vetoes


@pytest.mark.parametrize("item", BI.IDENT_YES, ids=[q[:50] for q, _ in BI.IDENT_YES])
def test_the_parser_starts_every_verification_ask(item):
    assert BI.started(item)


@pytest.mark.parametrize("q", BI.IDENT_NO)
def test_the_parser_stays_silent_on_howtos_writing_company_cards_and_other_digits(q):
    assert not BI.touched(q)


def test_a_right_siren_to_check_keeps_its_company_card_and_a_wrong_one_gets_the_verdict():
    from birds.harness import intents, opendata_intents

    def first(q):
        return next(i.tool for i in opendata_intents.merge(intents.detect(q), q) if i.args)

    assert first("vérifie le siren 383 474 814") == "find_company"
    assert first("vérifie le siren 383 474 815") == "check_identifier"
    assert first("le siren 383 474 814 est-il valide ?") == "check_identifier"


def test_an_identifier_next_to_an_attached_file_is_only_offered():
    from birds.harness import opendata_intents

    (got,) = opendata_intents.detect(f"vérifie cet IBAN : {IBAN_FR}", attached=True)
    assert got.tool == "check_identifier" and got.args is None


def test_the_catalogue_offers_check_identifier_with_grounded_examples():
    m = catalog.BY_NAME["check_identifier"]
    assert m.family == "identifier" and m.kind == catalog.PREFILL
    for words, args in m.examples:
        clean, why = catalog.check_args("check_identifier", args)
        assert clean is not None, why
        assert not R.ground(R.Call("check_identifier", clean), words, ""), words
        assert not R.veto_reason(R.Call("check_identifier", clean), words), words
    assert "check_identifier" in R.available_names(Config(workspace=Path(".")))


def test_an_identifier_the_user_did_not_type_is_refused():
    call = R.Call("check_identifier", {"value": "FR7630006000011234567890189"})
    assert R.ground(call, "vérifie cet IBAN : DE89 3704 0044 0532 0130 00", "")
    assert not R.ground(call, f"vérifie cet iban {IBAN_FR.lower()}", "")
    assert R.ground(R.Call("check_identifier", {"value": "12345"}), "vérifie 12345", "")


@pytest.mark.parametrize("text", [f"rédige un mail avec notre IBAN {IBAN_FR}", "comment vérifier un IBAN ?",
                                  "écris une fonction Python qui valide l'IBAN FR7630006000011234567890189"])  # fmt: skip
def test_the_veto_blocks_writing_and_howtos_even_from_the_model(text):
    assert R.veto_reason(R.Call("check_identifier", {"value": IBAN_FR}), text)


def test_a_router_only_ask_is_grounded_and_not_vetoed():
    for q, want in BI.IDENT_ROUTER_YES:
        assert not BI.touched(q)  # the parser leaves it to the model
        assert not R.veto_reason(R.Call("check_identifier", want), q), q
        assert not R.ground(R.Call("check_identifier", want), q, ""), q


# ---------------------------------------------------------------- the tool


def test_an_iban_is_checked_without_any_request():
    def no_network(url):
        raise AssertionError(f"an IBAN must never leave the server: {url}")

    text, w, ctx = _run({"value": IBAN_FR}, recorded=no_network)
    assert (w["type"], w["kind"], w["status"], w["value"]) == ("identifier", "iban", "valid", IBAN_FR)
    assert w["country"] == {"code": "FR", "name": "France"} and w["bank_code"] == "30006" and "bank" not in w
    assert [c["id"] for c in w["checks"]] == ["country", "length", "mod97", "rib"] and all(c["ok"] for c in w["checks"])
    assert "VALIDE" in text and "ne prouve" in text and ctx.sources == []
    assert w["sources"][0]["license"]["label"]


def test_a_wrong_iban_says_which_check_failed_in_both_languages():
    text, w, _ = _run({"value": "FR76 3000 6000 0112 3456 7890 188"})
    assert w["status"] == "invalid" and "INVALIDE" in text and "mod 97 : non" in text
    en, w2, _ = _run({"value": "FR76 3000 6000 0112 3456 7890 18"}, "en")
    assert w2["status"] == "invalid" and "expected 27" in en and "not computed" in en


def test_a_siret_with_a_right_key_names_its_company_from_the_register():
    text, w, ctx = _run({"value": "383 474 814 00027"})
    assert w["kind"] == "siret" and w["status"] == "valid" and w["vat"] == "FR89383474814"
    assert w["company"]["found"] and w["company"]["name"] == "AIRBUS" and w["company"]["status"] == "active"
    assert {"id": "register", "ok": True} in w["checks"]
    assert "AIRBUS" in text and "[1]" in text and ctx.sources and "FR89383474814" in text
    assert [s["label"] for s in w["sources"]][-1] == "Annuaire des entreprises"


def test_a_wrong_key_is_said_and_never_looked_up():
    def no_network(url):
        raise AssertionError("a number with a wrong key is not searched")

    text, w, _ = _run({"value": "383474815"}, recorded=no_network)
    assert w["status"] == "invalid" and "INCORRECTE" in text and "company" not in w and "vat" not in w


def test_a_right_key_absent_from_the_register_and_an_unreachable_register_are_told_apart():
    _, w, _ = _run({"value": "552 100 554"})  # a right key the demo recording does not hold
    assert w["status"] == "valid" and {"id": "register", "ok": False} in w["checks"] and "company" not in w

    def down(url):
        raise ToolError("the service could not be reached")

    text, w, _ = _run({"value": "383474814"}, recorded=down)
    assert w["status"] == "valid" and {"id": "register", "ok": None} in w["checks"] and "non consulté" in text


def test_a_vat_number_is_confirmed_by_vies_with_the_holder_vies_gives():
    text, w, ctx = _run({"value": "FR89383474814"})
    assert w["status"] == "valid" and w["vies"]["state"] == "registered" and w["vies"]["name"] == "SAS AIRBUS"
    assert "BLAGNAC" in w["vies"]["address"] and w["siren"] == "383474814"
    assert "VALIDE" in text and "SAS AIRBUS" in text and ctx.sources == [T.VIES_PAGE]
    assert w["sources"][-1]["label"].startswith("VIES")
    _, de, _ = _run({"value": "DE129273398"}, "en")
    assert de["status"] == "valid" and de["vies"]["name"] == ""  # « --- »: the member state gives no name


def test_vies_saying_no_makes_the_number_invalid_and_a_wrong_french_key_too():
    text, w, _ = _run({"value": "IT00000000000"})
    assert w["status"] == "invalid" and w["local"] is True and w["vies"]["state"] == "unregistered"
    assert "NON VALIDE" in text
    _, fr, _ = _run({"value": "FR00383474814"})
    assert fr["status"] == "invalid" and fr["local"] is False


@pytest.mark.parametrize("answer", [None, {}, {"isValid": False, "userError": "MS_MAX_CONCURRENT_REQ"},
                                    {"isValid": False, "userError": "MS_UNAVAILABLE"}, ["junk"]])  # fmt: skip
def test_vies_down_or_busy_is_format_only_never_invalid(answer):
    text, w, _ = _run({"value": "FR89383474814"}, recorded=lambda url: answer)
    assert w["status"] == "format_only" and {"id": "vies", "ok": None} in w["checks"]
    assert "FORMAT SEULE" in text


def test_a_format_that_is_wrong_is_never_sent_to_vies():
    def no_network(url):
        raise AssertionError("a malformed VAT number is not sent")

    _, w, _ = _run({"value": "DE12927339", "kind": "vat"}, recorded=no_network)
    assert w["status"] == "invalid" and "vies" not in w


def test_anything_else_asks_the_user_for_the_identifier():
    with pytest.raises(ToolError, match="not an IBAN"):
        _run({"value": "bonjour"})


# ---------------------------------------------------------------- privacy


def test_the_audit_line_never_holds_the_identifier():
    out = io.StringIO()
    audit = guard.Audit(Path(tempfile.mkdtemp()) / "audit.jsonl")
    args = {"value": IBAN_FR, "kind": "iban"}
    audit.log("tool_call", tool="check_identifier", arguments=guard.short_args(guard.private_args("check_identifier", args)))
    line = audit.path.read_text()
    assert "3000" not in line and "7890" not in line and '"kind": "iban"' in line and "masqué" in line
    guard.Audit(None, stream=out).log("tool_call", tool="check_identifier",
                                      arguments=guard.short_args(guard.private_args("check_identifier", args)))  # fmt: skip
    assert "3000" not in out.getvalue()
    assert guard.private_args("find_company", {"name": "Airbus"}) == {"name": "Airbus"}  # other tools unchanged


def test_the_agent_masks_private_arguments_in_its_audit_call():
    src = (ROOT / "birds" / "harness" / "agent.py").read_text()
    assert "guard.short_args(guard.private_args(name, step.arguments))" in src


def test_a_vies_answer_is_never_cached(monkeypatch):
    from birds.harness import geo

    calls = []

    def fake_fetch(client, cfg, u, **kw):
        calls.append(u)
        body = json.dumps({"isValid": True, "userError": "VALID", "name": "SAS AIRBUS", "address": "BLAGNAC",
                           "requestDate": "2026-11-30T00:00:00Z"}).encode()  # fmt: skip
        return 200, "application/json", body, {}

    monkeypatch.setattr(guard, "fetch_bytes", fake_fetch)
    monkeypatch.setattr(geo.POLICY, "wait_turn", lambda host: None)
    for _ in range(2):
        ctx = Context(config=Config(workspace=Path(tempfile.mkdtemp()), audit_file=None), http=object(), lang="fr")
        T.check_identifier({"value": "FR89383474814"}, ctx)
        assert ctx.step_info["widget"]["vies"]["name"] == "SAS AIRBUS"
    assert len(calls) == 2  # asked again: nothing was kept
    assert not any("vies" in str(k).lower() or "AIRBUS" in json.dumps(v, default=str) for k, v in geo.POLICY.cache.items())
    assert "ec.europa.eu" in http.HOSTS


# ---------------------------------------------------------------- the card and the demo


def test_the_card_goes_through_build_widgets_unchanged_and_stays_small():
    _, _, ctx = _run({"value": "383 474 814 00027"})
    step = SimpleNamespace(tool="check_identifier", info=ctx.step_info, error=None)
    (w,) = build_widgets([step], "le SIRET 383 474 814 00027 est-il valide ?", "fr", None, b"k")
    assert w["type"] == "identifier" and w["company"]["name"] == "AIRBUS" and len(json.dumps(w)) < 3000


def test_the_scripted_demo_answers_from_the_card():
    assert backends.widget_scenario(f"vérifie cet IBAN : {IBAN_FR}") == "opendata"
    assert backends.widget_scenario("comment vérifier un IBAN ?") != "opendata"
    charts: list = []
    for args, lang, words in (
        ({"value": IBAN_FR}, "fr", ("**valide**", "ne prouve pas")),
        ({"value": "FR7630006000011234567890188"}, "fr", ("**pas valide**", "mod 97")),
        ({"value": "383 474 814 00027"}, "fr", ("**valide**", "**AIRBUS**", "[1]")),
        ({"value": "FR89383474814"}, "en", ("**valid**", "SAS AIRBUS", "[1]")),
    ):
        _, info, _ = demo_widgets.run_tool("check_identifier", args, lang, charts)
        text, titles = opendata_demo.answer("check_identifier", [info["widget"]], charts, info, lang)
        assert all(x in text for x in words), text
    assert T.VIES_PAGE in titles
