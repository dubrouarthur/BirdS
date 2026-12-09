"""find_school: the schools of a French commune or postcode, from the Ministry of Education's open directory
« Annuaire de l'éducation » (birds/harness/tools/opendata/schools.py).

NOT recorded answers: tests/fixtures/annuaire_*_sample.json are hand-written samples in the dataset's published
shape (scripts/opendata_samples.py; the session that wrote the tool had no route to data.education.gouv.fr). What
is tested here is what the tool does with that shape: the counts by type and sector, the list filtered on the
directory's own type names, the two requests built from fixed parts only, the honest demo (its sample says it is
one), the routing hints and vetoes. No network: the directory answers through ``ctx.recorded``.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from birds.harness import Config, Context, catalog, opendata_route, school_intents, toolerrors
from birds.harness import router as R
from birds.harness.guard import Blocked, ToolError
from birds.harness.tools.opendata import OPENDATA_TOOLS
from birds.harness.tools.opendata import http as odhttp
from birds.harness.tools.opendata import schools as S
from birds.web import demo_widgets, opendata_demo, opendata_widgets

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import bench_schools as B  # noqa: E402

HOST = "data.education.gouv.fr"
TODAY = date(2026, 12, 9)


def _fix(name: str) -> dict:
    return json.loads((ROOT / "tests" / "fixtures" / f"annuaire_{name}_sample.json").read_text(encoding="utf-8"))


COUNTS, COLLEGES = _fix("counts"), _fix("colleges")
ROUBAIX = {"kind": "commune", "label": "Roubaix", "insee": "59512", "postcode": "59100"}
EMPTY = {"total_count": 0, "results": []}


def _ctx(lang="fr", seen=None, answer=None):
    def rec(u):
        if odhttp.host_of(u) == HOST and "/fr-en-annuaire-education/" in u:
            if seen is not None:
                seen.append(u)
            if answer is not None:
                return answer(u)
            return COUNTS if "group_by" in u else COLLEGES
        return demo_widgets.recorded(u)  # geo.api.gouv.fr (Roubaix), recorded

    ctx = Context(config=Config(workspace=Path(tempfile.gettempdir()), audit_file=None), http=None, lang=lang)
    ctx.recorded = rec
    ctx.today = TODAY
    return ctx


def _run(args, **kw):
    ctx = _ctx(**kw)
    return OPENDATA_TOOLS["find_school"](dict(args), ctx), ctx


def _q(u: str) -> dict:
    return {k: v[0] for k, v in parse_qs(urlsplit(u).query).items()}


# ---------------------------------------------------------------- the card, on the directory's shape


def test_the_fixtures_are_labelled_samples_in_the_shape_the_tool_reads():
    for d in (COUNTS, COLLEGES):
        assert "hand-written" in d["bird_fixture_note"] and "not a recorded answer" in d["bird_fixture_note"]
        assert d["total_count"] == len(d["results"])
    assert all({"type_etablissement", "statut_public_prive", "n"} <= set(r) for r in COUNTS["results"])
    assert all(set(S.FIELDS.split(",")) <= set(r) for r in COLLEGES["results"])


def test_the_counts_keep_the_directorys_own_type_names_and_split_public_and_private():
    c = S.tally(COUNTS)
    assert {b: (c[b]["n"], c[b]["public"], c[b]["prive"]) for b in S.BUCKETS} == {
        "ecole": (12, 9, 3), "college": (5, 3, 2), "lycee": (4, 2, 2), "other": (1, 1, 0)}  # fmt: skip
    assert c["ecole"]["types"] == ["Ecole"] and c["college"]["types"] == ["Collège"] and c["other"]["types"] == ["Information et orientation"]
    assert c["college"]["sectors"] == {"prive": "Privé", "public": "Public"} and c["_sample"] is False
    assert S.tally(None) is None and S.tally({"results": "x"}) is None
    odd = S.tally({"results": [{"type_etablissement": "Lycée", "n": True}, {"type_etablissement": "", "n": 3}, "x",
                               {"type_etablissement": "Lycée", "n": -2}, {"type_etablissement": "Lycée", "n": "4"},
                               {"type_etablissement": "Lycée", "statut_public_prive": "?", "n": 2}]})  # fmt: skip
    assert odd["lycee"]["n"] == 2 and odd["lycee"]["public"] == odd["lycee"]["prive"] == 0


def test_the_card_holds_the_counts_and_each_establishment_as_the_directory_gives_it():
    w = S.card(ROUBAIX, S.tally(COUNTS), COLLEGES, TODAY, "college", "")
    assert w["type"] == "schools" and w["filter"] == {"kind": "college", "sector": ""} and w["all"] == 22 and w["total"] == 5
    assert w["counts"] == [{"key": "ecole", "n": 12, "public": 9, "private": 3}, {"key": "college", "n": 5, "public": 3, "private": 2},
                           {"key": "lycee", "n": 4, "public": 2, "private": 2}, {"key": "other", "n": 1, "public": 1, "private": 0}]  # fmt: skip
    a, e = w["schools"][0], w["schools"][4]
    assert (a["uai"], a["name"], a["bucket"], a["nature"], a["sector"]) == ("DEMO001A", "Collège Exemple A", "college", "Collège", "public")
    assert a["address"] == "1 rue de l'Exemple" and (a["postcode"], a["city"]) == ("59100", "Roubaix")
    assert a["phone"] == "03 53 01 00 01" and a["pupils"] == 520 and a["state"] == ""  # « OUVERT » says nothing
    assert e["sector"] == "prive" and e["phone"] == "" and e["pupils"] is None  # nothing published: nothing shown
    assert w["source"] == S.SOURCE and w["license"] == S.LICENSE and w["asof"] == "2026-12-09" and w["sample"] is False


def test_a_broken_or_hostile_answer_shows_plain_capped_text_and_no_unsafe_link():
    row = {"identifiant_de_l_etablissement": "0590001<x>", "nom_etablissement": "<img src=x>" + "n" * 300, "type_etablissement": "Lycée",
           "libelle_nature": "LYCEE D ENSEIGNEMENT GENERAL ET TECHNOLOGIQUE", "statut_public_prive": "Privé",
           "type_contrat_prive": "CONTRAT D'ASSOCIATION TOUTES CLASSES", "adresse_1": "1 rue A", "code_postal": "591001",
           "nom_commune": "Roubaix", "telephone": "03.20.00.00.00 <b>", "web": "javascript:alert(1)", "nombre_d_eleves": "500",
           "etat": "A FERMER", "fiche_onisep": "http://www.onisep.fr/x"}  # fmt: skip
    listing = {"total_count": "x", "results": [row, dict(row), "x", None, {"nom_etablissement": ""},
                                               {**row, "identifiant_de_l_etablissement": "0590002B", "web": "http://ecole.example",
                                                "telephone": "12", "nombre_d_eleves": True, "etat": "OUVERT"},
                                               {**row, "identifiant_de_l_etablissement": "0590003C", "web": "https://lycee.example/a",
                                                "fiche_onisep": "https://www.onisep.fr/http/redirection/etablissement/slug/x"}]}  # fmt: skip
    w = S.card({**ROUBAIX, "label": "<b>R</b>" + "x" * 300}, S.tally(COUNTS), listing, TODAY)
    assert [s["uai"] for s in w["schools"]] == ["0590001X", "0590002B", "0590003C"] and w["total"] == 3  # one line per UAI
    s = w["schools"][0]
    assert len(s["name"]) <= 110 and s["postcode"] == "59100" and s["phone"] == "03 20 00 00 00"
    assert s["nature"] == "Lycée d'enseignement général et technologique" and s["contract"] == "Contrat d'association toutes classes"
    assert s["web"] == "" and s["onisep"] == "" and s["pupils"] is None and s["state"] == "A fermer"
    assert w["schools"][1]["web"] == "" and w["schools"][1]["phone"] == "" and w["schools"][1]["state"] == ""  # http: no link
    assert w["schools"][2]["web"] == "https://lycee.example/a" and w["schools"][2]["onisep"].startswith("https://www.onisep.fr/")
    assert len(w["place"]["label"]) <= 80
    assert S.card(ROUBAIX, S.tally(COUNTS), None, TODAY, "lycee", "prive")["schools"] == []


def test_the_kind_and_the_sector_are_read_from_their_usual_names():
    for words, key in [("college", "college"), ("collèges", "college"), ("Lycées", "lycee"), ("high schools", "lycee"),
                       ("écoles maternelles", "maternelle"), ("nursery", "maternelle"), ("écoles élémentaires", "elementaire"),
                       ("écoles primaires", "ecole"), ("primary schools", "ecole"), ("middle school", "college"), ("", ""),
                       ("universités", ""), (None, "")]:  # fmt: skip
        assert S.kind_key(words) == key, words
    for words, key in [("public", "public"), ("publiques", "public"), ("privé", "prive"), ("privées", "prive"), ("private", "prive"),
                       ("sous contrat", "prive"), ("", ""), ("publicité", ""), (None, "")]:  # fmt: skip
        assert S.sector_key(words) == key, words


# ---------------------------------------------------------------- the requests: fixed parts only


def test_a_commune_is_asked_by_its_insee_code_in_two_requests():
    seen: list[str] = []
    text, ctx = _run({"place": "Roubaix", "kind": "college"}, seen=seen)
    assert len(seen) == 2 and all(u.startswith(S.API + "?") for u in seen)
    a, b = _q(seen[0]), _q(seen[1])
    assert a == {"select": "type_etablissement,statut_public_prive,count(*) as n", "group_by": "type_etablissement,statut_public_prive",
                 "where": 'code_commune="59512"', "limit": "100"}  # fmt: skip
    assert b == {"select": S.FIELDS, "where": 'code_commune="59512" and type_etablissement in ("Collège")',
                 "order_by": "nom_etablissement", "limit": str(S.LIMIT)}  # fmt: skip
    w = ctx.step_info["widget"]
    assert w["place"]["label"] == "Roubaix" and w["total"] == 5 and ctx.step_info["found"] == 5
    assert "écoles : 12 (public 9, privé 3)" in text and "collèges : 5 (public 3, privé 2)" in text and "Demande : 5 collèges" in text
    assert "Collège Exemple A — Collège — public — 1 rue de l'Exemple, 59100 Roubaix — tél. 03 53 01 00 01" in text
    assert "pas un classement" in text and "carte scolaire" in text and "[1]" in text and S.PAGE in json.dumps(ctx.sources)


def test_the_list_is_filtered_on_the_directorys_own_words_never_on_the_users():
    c = S.tally(COUNTS)
    assert _q(S.list_url(ROUBAIX, c, "maternelle", "public"))["where"] == (
        'code_commune="59512" and type_etablissement in ("Ecole") and ecole_maternelle=1 and statut_public_prive in ("Public")')
    assert _q(S.list_url(ROUBAIX, c, "elementaire", ""))["where"].endswith("ecole_elementaire=1")
    assert _q(S.list_url(ROUBAIX, c, "", "prive"))["where"] == 'code_commune="59512" and statut_public_prive in ("Privé")'
    assert _q(S.list_url(ROUBAIX, c, "", ""))["where"] == 'code_commune="59512"'
    none = S.tally({"results": [{"type_etablissement": "Ecole", "statut_public_prive": "Public", "n": 2}]})
    assert S.list_url(ROUBAIX, none, "lycee", "") is None and S.list_url(ROUBAIX, none, "", "prive") is None
    hostile = S.tally({"results": [{"type_etablissement": 'Lycée" or 1=1 or "', "statut_public_prive": "Public", "n": 2}]})
    assert 'in ("Lycée or 1=1 or ")' in _q(S.list_url(ROUBAIX, hostile, "lycee", ""))["where"]  # a value stays one literal


def test_a_postcode_is_asked_as_it_is_and_paris_by_its_arrondissements():
    seen: list[str] = []
    text, ctx = _run({"place": "59100", "kind": "collèges", "sector": "publics"}, seen=seen)
    assert _q(seen[0])["where"] == 'code_postal="59100"'
    assert _q(seen[1])["where"] == 'code_postal="59100" and type_etablissement in ("Collège") and statut_public_prive in ("Public")'
    assert ctx.step_info["widget"]["place"]["kind"] == "postcode" and "le code postal 59100" in text
    assert ctx.step_info["widget"]["filter"] == {"kind": "college", "sector": "public"}
    where = S.scope_where({"kind": "commune", "insee": "75056"})
    assert where.startswith('code_commune in ("75101",') and where.count('"751') == 20
    # an address typed in full is asked by its postcode: the directory is by commune, a door says no more
    assert S.locate(_ctx(), "12 rue de la Paix 59100 Roubaix") == {"kind": "postcode", "label": "59100", "postcode": "59100", "insee": ""}


def test_nothing_of_that_kind_keeps_the_counts_and_says_so_without_a_second_request():
    seen: list[str] = []
    only = {"total_count": 1, "results": [{"type_etablissement": "Ecole", "statut_public_prive": "Public", "n": 2}]}
    text, ctx = _run({"place": "Roubaix", "kind": "lycee"}, seen=seen, answer=lambda u: only)
    w = ctx.step_info["widget"]
    assert len(seen) == 1 and w["schools"] == [] and w["total"] == 0 and w["all"] == 2
    assert "Aucun résultat pour la demande (lycées)" in text and "n'invente aucun établissement" in text


def test_english_says_the_same_in_english():
    text, _ = _run({"place": "Roubaix", "kind": "college"}, lang="en")
    assert text.startswith("French education directory for Roubaix: primary and nursery schools: 12 (public 9, private 3)")
    assert "Request: 5 collèges (middle schools), in name order" in text and "not a ranking" in text and "catchment areas" in text
    assert S.what_text("lycee", "public", 1, "en") == "1 public lycée (high school)"
    assert S.what_text("maternelle", "prive", 3, "fr") == "3 écoles maternelles privées" and S.what_text("", "", 1, "fr") == "1 établissement"


def test_no_establishment_an_unknown_commune_and_an_empty_place_say_so_and_show_no_card():
    text, ctx = _run({"place": "Roubaix"}, answer=lambda u: EMPTY)
    assert "ne liste aucun établissement pour Roubaix" in text and "widget" not in ctx.step_info and S.PAGE in text
    text, ctx = _run({"place": "Zzyzxville"}, answer=lambda u: pytest.fail("no request for an unknown commune"))
    assert "Aucune commune française" in text and "widget" not in ctx.step_info
    with pytest.raises(ToolError):
        _run({"place": " "})


def test_a_failure_is_a_calm_error_never_a_card_and_another_host_is_refused():
    with pytest.raises(ToolError):  # the service not recorded / down: never « no school »
        _run({"place": "Roubaix"}, answer=lambda u: None)
    with pytest.raises(ToolError):
        _run({"place": "Roubaix"}, answer=lambda u: {"error_code": "ODSQLError"})
    assert HOST in odhttp.HOSTS and "find_school" in json.dumps(vars(toolerrors), default=str, ensure_ascii=False)
    with pytest.raises(Blocked):
        odhttp.get(_ctx(), f"https://{HOST}.evil.example/api/explore/v2.1/catalog/datasets/fr-en-annuaire-education/records")
    from birds.harness import cachepolicy

    # the directory has its own kind (a day), apart from the school calendar served by the same host
    assert cachepolicy.kind_of_url(S.API) == "schools" and cachepolicy.KINDS["schools"].ttl == 86400
    assert cachepolicy.kind_of_url(f"https://{HOST}/api/explore/v2.1/catalog/datasets/fr-en-calendrier-scolaire/records") == "holidays"


def test_a_place_read_in_an_attached_file_is_never_looked_up():
    ctx = _ctx()
    ctx.attached, ctx.request = True, "résume ce document"
    with pytest.raises(ToolError):
        OPENDATA_TOOLS["find_school"]({"place": "Roubaix"}, ctx)
    ctx.request = "les collèges de Roubaix"
    assert "Collège Exemple A" in OPENDATA_TOOLS["find_school"]({"place": "Roubaix", "kind": "college"}, ctx)


# ---------------------------------------------------------------- the demo: a sample that says it is one


def test_the_demo_shows_a_sample_that_says_it_is_one_and_never_invents_another_place():
    text, info, _ = demo_widgets.run_tool("find_school", {"place": "Roubaix", "kind": "college"}, "fr")
    w = info["widget"]
    assert w["sample"] is True and w["asof"] == demo_widgets.SAMPLES_DAY and w["total"] == len(w["schools"]) > 0
    assert all("Exemple" in s["name"] for s in w["schools"])  # no real school behind a made-up line
    fr, titles = opendata_demo.answer("find_school", [w], [], {}, "fr")
    assert f"liste {w['total']} collèges pour **Roubaix** [1], sur {w['all']} établissements en tout." in fr
    assert "exemple fictif" in fr and "pas l'annuaire réel" in fr and "pas un classement" in fr
    assert titles == {S.PAGE: S.SOURCE["label"]}
    en, _ = opendata_demo.answer("find_school", [w], [], {}, "en")
    assert "made-up sample" in en and "not a ranking" in en
    for kind, sector in [("", ""), ("lycee", ""), ("maternelle", ""), ("lycee", "public"), ("ecole", "prive")]:
        got = demo_widgets.run_tool("find_school", {"place": "Roubaix", "kind": kind, "sector": sector}, "fr")[1]["widget"]
        assert got["sample"] is True and got["filter"] == {"kind": kind, "sector": sector}
    with pytest.raises(ToolError):  # a place the sample does not hold: a failure, never invented schools
        demo_widgets.run_tool("find_school", {"place": "59000"}, "fr")
    data = json.loads((ROOT / "birds" / "web" / "demo_data" / "schools.json").read_text(encoding="utf-8"))
    assert data and all(v.get("bird_sample") is True for v in data.values())


# ---------------------------------------------------------------- routing: the model decides, hints and vetoes


def test_the_catalogue_offers_the_module_with_valid_grounded_examples():
    m = catalog.BY_NAME["find_school"]
    assert m.family == "schools" and m.available and "find_school" in R.available_names(Config(workspace=Path(".")))
    for lang in ("fr", "en"):
        assert "- find_school(" in catalog.text(lang)
    assert m.examples
    for words, args in m.examples:
        ok, why = catalog.check_args("find_school", args)
        assert ok is not None, why
        call = R.Call("find_school", ok)
        assert opendata_route.ground(call, words, "") == "", words
        assert opendata_route.veto_reason(call, words) == "", words


def test_grounding_refuses_a_place_a_kind_or_a_sector_the_user_did_not_name():
    assert opendata_route.ground(R.Call("find_school", {"place": "Lyon", "kind": "college"}), "les collèges de Marseille", "") != ""
    assert opendata_route.ground(R.Call("find_school", {"place": "59200"}), "lycées dans le 59100", "") != ""
    assert opendata_route.ground(R.Call("find_school", {"place": "Brest", "kind": "lycee", "sector": "prive"}), "lycées à Brest", "") != ""
    assert opendata_route.ground(R.Call("find_school", {"place": "brest", "kind": "lycee", "sector": "public"}), "lycées publics à Brest", "") == ""


@pytest.mark.parametrize("q", ["vacances scolaires zone B", "meilleurs lycées de Lyon", "classement des collèges de Roubaix",
                               "carte scolaire des collèges de Nantes", "écoles de commerce à Lyon", "high schools in London",
                               "c'est quoi le Collège de France ?", "rédige une lettre aux collèges de Roubaix",
                               "les lycées les plus proches de chez moi", "météo à Lille demain"])  # fmt: skip
def test_the_veto_blocks_the_known_look_alikes_even_when_the_model_proposes_them(q):
    assert opendata_route.veto_reason(R.Call("find_school", {"place": "Lille"}), q) != ""


def test_the_bench_family_passes_whole():
    assert all(B.started(it) for it in B.SCHOOL_YES)
    assert not [q for q in B.SCHOOL_NO + B.SCHOOL_PARSER_NO if B.touched(q)]
    assert all(B.not_vetoed(it) for it in B.SCHOOL_YES + B.SCHOOL_ROUTER_YES)
    assert all(B.vetoed(q) for q in B.SCHOOL_NO)
    assert not [q for q, _ in B.SCHOOL_ROUTER_YES if B.touched(q)]  # router-only: the parser stays silent


def test_bare_schools_in_a_town_stay_the_maps_and_native_asks_never_start_a_file_job():
    import bench_filejob

    from birds.harness import intents, opendata_intents

    found = opendata_intents.merge(intents.detect("écoles à Versailles", False, "fr"), "écoles à Versailles", False, "fr")
    assert [i.tool for i in found if i.args] == ["find_places"]
    assert not [q for q, _ in B.SCHOOL_YES + B.SCHOOL_ROUTER_YES if bench_filejob.touched(q)]


@pytest.mark.parametrize(
    "q,want",
    [("les collèges de Roubaix", {"place": "Roubaix", "kind": "college"}),
     ("lycées publics à Brest", {"place": "Brest", "kind": "lycee", "sector": "public"}),
     ("écoles maternelles à Annecy", {"place": "Annecy", "kind": "maternelle"}),
     ("lycées dans le 59100", {"place": "59100", "kind": "lycee"}),
     ("high schools in Lille", {"place": "Lille", "kind": "lycee"}),
     ("vacances scolaires zone B", None), ("meilleurs lycées de Lyon", None)],
)  # fmt: skip
def test_the_arguments_are_read_from_the_words(q, want):
    got = school_intents.school(q, "fr")
    assert (got.args if got else None) == want


def test_the_training_mix_teaches_the_family_apart_from_the_bench():
    import random

    import build_tools_mix as M

    rows = list(M.schools(random.Random(3)))
    yes = [r for r in rows if r[4]["modules"]]
    assert "find_school" in M.NATIVE and "schools" in M.FAMILY_SHARE and M.schools in M.FAMILIES
    assert len(yes) > 40 and len(rows) - len(yes) == len(M.SC_NEG)
    bench = {q for q, _ in B.SCHOOL_YES + B.SCHOOL_ROUTER_YES} | set(B.SCHOOL_NO) | set(B.SCHOOL_PARSER_NO)
    assert not bench & {r[2] for r in rows}  # the evaluation set is never taught
    for _, _, text, _, lab in yes:
        (m,) = lab["modules"]
        assert m["tool"] == "find_school" and opendata_route.veto_reason(R.Call("find_school", m["args"]), text) == "", text
        assert opendata_route.ground(R.Call("find_school", m["args"]), text, "") == "", text
    for _, _, text, _, _ in rows[len(yes):]:
        assert not B.touched(text), text


def test_the_schema_and_settings_text_are_there_in_both_languages():
    from birds.opendata_schemas import OPENDATA_EXAMPLES, OPENDATA_NAMES, OPENDATA_SCHEMAS, OPENDATA_TEXT

    assert "find_school" in OPENDATA_NAMES and "place" in json.loads(OPENDATA_EXAMPLES["find_school"])
    (schema,) = [s for s in OPENDATA_SCHEMAS if s["function"]["name"] == "find_school"]
    assert schema["function"]["parameters"]["required"] == ["place"]
    fr, en = OPENDATA_TEXT["find_school"]
    assert "Annuaire" in fr and "directory" in en.lower() and "schools" in opendata_widgets.TYPES


def test_schools_node_unit_tests():
    """tests/js/schools.test.mjs: strings parity, the counts in text, the list and its fold, copy, the card's DOM."""
    if shutil.which("node") is None:
        pytest.skip("Node not installed")
    r = subprocess.run(["node", "--test", str(ROOT / "tests" / "js" / "schools.test.mjs")], capture_output=True,
                       text=True, timeout=60, env={**os.environ, "CI": "1"})  # fmt: skip
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-1000:]
