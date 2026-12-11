"""The reference card of a medicine (birds/harness/tools/opendata/medicine.py, birds/harness/medicines_index.py,
scripts/medicines_import.py): the index built from the public medicines database's real files, the search, the card,
the mandatory « not medical advice » wording, the veto on advice, the gate (not offered without an index), the import
script's « keep the previous one » rule, the demo's honesty, the JS card's unit tests.

``tests/fixtures/bdpm/*.txt`` are the real rows of 53 specialities cut from the eleven files of
base-donnees-publique.medicaments.gouv.fr/telechargement on 2026-12-09 (the base's own update date: 30/11/2026), bytes
and encodings untouched (some files are UTF-8, others Windows-1252). ``birds/web/demo_data/medicines.zip`` is the index
built from them: the demo's and the tests' sample.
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

import pytest

from birds.harness import Config, Context, catalog, medicine_intents, opendata_route
from birds.harness import medicines_index as M
from birds.harness import router as R
from birds.harness.guard import ToolError
from birds.harness.tools.opendata import OPENDATA_TOOLS
from birds.harness.tools.opendata import medicine as T
from birds.web import demo_widgets, opendata_demo, opendata_widgets

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import bench_medicine as B  # noqa: E402
import medicines_import as IMP  # noqa: E402

FX = ROOT / "tests" / "fixtures" / "bdpm"
TODAY = date(2026, 12, 9)


def _files() -> dict[str, bytes]:
    return {key: (FX / path.rsplit("/", 1)[1]).read_bytes() for key, (path, _, _) in M.FILES.items()}


@pytest.fixture(scope="module")
def idx(tmp_path_factory):
    path = tmp_path_factory.mktemp("med") / "index.zip"
    M.write(path, M.build(_files(), "2026-12-09", "2026-11-30"))
    return M.load(path)


def _ctx(lang="fr"):
    ctx = Context(config=Config(workspace=Path(tempfile.gettempdir()), audit_file=None), http=None, lang=lang)
    ctx.recorded = demo_widgets.recorded  # a recorded run reads the packaged sample, never a developer's own index
    ctx.today = TODAY
    return ctx


def _run(name, lang="fr"):
    ctx = _ctx(lang)
    return OPENDATA_TOOLS["find_medicine"]({"name": name}, ctx), ctx


def _one(idx, q):
    hits, how = idx.search(q)
    assert hits, q
    return idx.get(hits[0])


# ---------------------------------------------------------------- the index, from the real files


def test_the_fixtures_are_the_site_s_own_files_in_their_own_encodings():
    files = _files()
    assert set(files) == set(M.FILES) and all(files.values())
    for key, (_, width, _) in M.FILES.items():
        got = M.rows(files[key], width)
        assert got and all(len(r) == width for r in got), key  # tab-separated, no header, the documented width
    with pytest.raises(UnicodeDecodeError):  # the specialities file is Windows-1252, as the site serves it
        files["cis"].decode("utf-8")
    files["cip"].decode("utf-8")  # the packs file is UTF-8
    assert any("é" in r[1] for r in M.rows(files["cis"], 12)) and not any("Ã" in r[1] for r in M.rows(files["cis"], 12))


def test_the_index_reads_every_block_of_a_speciality(idx):
    assert idx.updated == "2026-11-30" and idx.built == "2026-12-09" and len(idx.docs) == 53
    m = _one(idx, "Doliprane 1000 mg comprimé")
    assert m["name"] == "DOLIPRANE 1000 mg, comprimé" and m["form"] == "comprimé" and m["routes"] == ["orale"]
    assert m["marketed"] == "Commercialisée" and m["amm"]["status"] == "Autorisation active" and m["holders"]
    assert [(s["name"], s["dose"], s["per"]) for s in m["substances"] if s["part"] == "SA"] == [("PARACÉTAMOL", "1000 mg", "un comprimé")]
    pack = next(p for p in m["packs"] if p["rate"])
    assert pack["rate"] == "65 %" and pack["price"] and len(pack["cip13"]) == 13 and pack["date"][:2] in ("19", "20")
    assert _one(idx, "clomipramine")["generic"]["type"] == "generic" and _one(idx, "clamoxyl 1 g")["generic"]["type"] == "princeps"
    o = _one(idx, "ozempic 1")
    assert o["rx"] == ["liste I"] and o["atc"] == "A10BJ06" and o["amm"]["eu"].startswith("EU/1/")
    assert o["smr"] and o["smr"][0]["value"] in ("Important", "Modéré", "Faible", "Insuffisant") and o["smr"][0]["date"] >= o["smr"][-1]["date"]
    assert o["smr"][0]["url"].startswith("https://www.has-sante.fr/") and o["info"] and o["info"][0]["url"].startswith("https://ansm.sante.fr/")
    a = _one(idx, "adakveo")
    assert a["flag"] == "Alerte" and a["watch"] is True and a["amm"]["status"] == "Autorisation retirée" and a["marketed"] == "Non commercialisée"
    c = _one(idx, "clomipramine")
    assert c["supply"] and c["supply"][0]["status"] == "Tension d'approvisionnement" and c["supply"][0]["url"].startswith("https://ansm.sante.fr/")


def test_an_opinion_is_never_rewritten_only_cut_with_an_ellipsis_and_its_link(idx):
    for cis in idx.docs:
        for o in idx.get(cis)["smr"] + idx.get(cis)["asmr"]:
            assert len(o["text"]) <= M.MAX_OPINION + 1 and "<" not in o["text"]
            assert not o["url"] or o["url"].startswith("https://www.has-sante.fr/")
    full = {M.clean(r[5], 10**6) for r in M.rows(_files()["smr"], 6) + M.rows(_files()["asmr"], 6)}
    cut = [o["text"] for cis in idx.docs for o in idx.get(cis)["smr"] + idx.get(cis)["asmr"] if o["text"].endswith("…")]
    assert cut and all(any(f.startswith(t[:-1]) for f in full) for t in cut)  # the source's own words, word for word


def test_links_only_go_to_the_official_hosts(idx):
    for cis in idx.docs:
        m = idx.get(cis)
        for u in [x["url"] for x in m["info"] + m["supply"] + m["smr"] + m["asmr"] if x.get("url")]:
            assert u.startswith("https://") and u.split("/")[2] in M.LINK_HOSTS, u
    assert M._link("https://evil.example/x") == "" and M._link("javascript:alert(1)") == ""
    assert M._link("https://ansm.sante.fr.evil.example/x") == "" and M._link('https://ansm.sante.fr/x"onload=1') == ""
    assert M._link("http://ansm.sante.fr/actualites/x") == "https://ansm.sante.fr/actualites/x"


@pytest.mark.parametrize(
    "q,how,first",
    [("Doliprane 1000 mg comprimé", "exact", "DOLIPRANE 1000 mg, comprimé"), ("DOLIPRANE 1000 MG, COMPRIME", "exact", "DOLIPRANE 1000 mg, comprimé"),
     ("skenan lp 10", "name", "SKENAN L.P. 10 mg, microgranules à libération prolongée en gélule"),
     ("levothyrox 50", "name", "LEVOTHYROX 50 microgrammes, comprimé sécable"), ("paracétamol", "substance", None), ("phloroglucinol", "substance", None)],
)  # fmt: skip
def test_the_search_reads_exact_words_of_a_name_or_of_a_substance(idx, q, how, first):
    hits, got = idx.search(q)
    assert got == how and hits
    if first:
        assert idx.docs[hits[0]][0] == first
    assert idx.search("zzzz") == ([], "") or not idx.search("zzzz")[0]
    assert not idx.search("doliprane 9999")[0] and not idx.search("")[0]  # no fuzzy match: never another medicine


def test_a_code_finds_its_speciality(idx):
    hits, how = idx.search("62944693")
    assert how == "code" and idx.docs[hits[0]][0].startswith("SPASFON LYOC 80 mg")
    cip = next(iter(idx.cip))
    assert idx.search(cip) == ([idx.cip[cip]], "code")


def test_paracetamol_lists_the_names_first_then_the_specialities_that_contain_it(idx):
    hits, _ = idx.search("paracétamol")
    names = [idx.docs[c][0] for c in hits]
    assert names[0].startswith("PARACETAMOL") and any(n.startswith("DOLIPRANE") for n in names)
    assert max(i for i, n in enumerate(names) if n.startswith("PARACETAMOL")) < min(i for i, n in enumerate(names) if n.startswith("DOLIPRANE"))


# ---------------------------------------------------------------- the card and the tool's text


def test_one_exact_name_shows_its_record_with_the_mandatory_wording():
    text, ctx = _run("Doliprane 1000 mg comprimé")
    w = ctx.step_info["widget"]
    assert w["type"] == "medicine" and w["mode"] == "medicine" and w["med"]["name"] == "DOLIPRANE 1000 mg, comprimé"
    assert w["med"]["page"] == f"{M.SITE}/medicament/{w['med']['cis']}/extrait"
    assert w["updated"] == "2026-11-30" and w["built"] == "2026-12-09" and w["stale"] is False  # the licence: source and update date
    assert w["source"]["url"].startswith(M.SITE) and w["license"]["label"] == "Licence Ouverte"
    assert ctx.step_info["found"] == 1 and ctx.sources == [T.PAGE]
    assert "pas un avis médical" in text and "ne donne aucune posologie" in text and "aucune association ni interaction" in text
    assert "demandez à votre médecin ou à votre pharmacien" in text and "n'ajoute aucune affirmation médicale" in text
    assert "PARACÉTAMOL 1000 mg" in text and "65 %" in text and "[1]" in text and "30/11/2026" in text
    got = opendata_widgets.prepare(json.loads(json.dumps(w)), b"k" * 32)  # the server's widget gate
    assert got["type"] == "medicine" and got["med"]["name"] == w["med"]["name"]


def test_a_name_with_several_strengths_shows_a_list_and_never_picks_one():
    text, ctx = _run("doliprane")
    w = ctx.step_info["widget"]
    assert w["mode"] == "list" and w["total"] == 18 and len(w["items"]) == T.MAX_LIST and "med" not in w
    assert all("DOLIPRANE" in it["name"] and len(it["cis"]) == 8 and "PARACÉTAMOL" in it["substances"] for it in w["items"])
    assert "sans en choisir une à la place de la personne" in text and "pas un avis médical" in text
    assert "demandez à votre médecin ou à votre pharmacien" in text
    en, ctx = _run("Spasfon", "en")
    assert ctx.step_info["widget"]["mode"] == "list" and "without choosing for the person" in en and "not medical advice" in en
    assert "ask your doctor or pharmacist" in en


def test_the_english_text_keeps_the_same_rules():
    text, ctx = _run("Clamoxyl 1 g", "en")
    assert ctx.step_info["widget"]["mode"] == "medicine"
    assert "not medical advice" in text and "give no dosage" in text and "no combination or interaction" in text
    assert "ask your doctor or pharmacist" in text


def test_an_unknown_name_says_so_and_shows_no_card_and_an_empty_one_asks():
    text, ctx = _run("Zzyzxamol 500 mg")
    assert "Aucune spécialité" in text and "widget" not in ctx.step_info and ctx.step_info["found"] == 0
    assert "n'invente aucune information" in text and "aucun conseil médical" in text and ctx.sources == []
    with pytest.raises(ToolError):
        _run(" ")


def test_every_card_of_the_sample_fits_the_widget_cap(idx):
    for cis in idx.docs:
        w = T.card(idx.get(cis), idx, TODAY, "q", True)
        assert len(json.dumps(w, ensure_ascii=False).encode()) <= T.MAX_CARD_BYTES <= 8000, w["med"]["name"]
        assert w["med"]["page"].endswith(f"/{cis}/extrait")
    big = T.card(_one(idx, "ozempic 1"), idx, TODAY)
    assert big["med"]["smr"] and big["med"]["packs"]  # what is cut first is the oldest opinion, never the record's core


def test_safety_information_past_its_end_date_is_left_out(idx):
    m = _one(idx, "ozempic 1")
    assert len(T._current(m["info"], date(2030, 1, 1))) < len(T._current(m["info"], TODAY)) <= len(m["info"])


def test_an_old_import_is_said_on_the_card_outside_recorded_runs(idx):
    m = _one(idx, "spasfon lyoc 80")
    assert T.card(m, idx, date(2027, 3, 1), "", False)["stale"] is True
    assert T.card(m, idx, date(2027, 3, 1), "", True)["stale"] is False and T.card(m, idx, TODAY, "", False)["stale"] is False


def test_a_name_read_in_an_attached_file_is_never_looked_up():
    ctx = _ctx()
    ctx.attached, ctx.request = True, "résume cette ordonnance"
    with pytest.raises(ToolError, match="attached file"):
        OPENDATA_TOOLS["find_medicine"]({"name": "Spasfon"}, ctx)


# ---------------------------------------------------------------- offered only once imported; the import script


def test_without_an_index_the_module_is_not_offered_and_the_tool_says_why(monkeypatch, tmp_path):
    assert "find_medicine" in R.available_names(Config(workspace=Path(".")))  # the tests' sample (conftest)
    monkeypatch.setenv("BIRD_MEDICINES_INDEX", str(tmp_path / "none.zip"))
    assert M.ready() is False and "find_medicine" not in R.available_names(Config(workspace=Path(".")))
    ctx = Context(config=Config(workspace=Path(tempfile.gettempdir()), audit_file=None), http=None, lang="fr")
    with pytest.raises(ToolError, match="not imported"):
        OPENDATA_TOOLS["find_medicine"]({"name": "Spasfon"}, ctx)
    (tmp_path / "none.zip").write_bytes(b"not a zip")
    assert M.load() is None  # an unreadable file is no index


def test_the_tool_never_downloads_anything_at_request_time():
    src = (ROOT / "birds" / "harness" / "tools" / "opendata" / "medicine.py").read_text(encoding="utf-8")
    assert "http.get(" not in src and "fetch" not in src.replace("fetched", "")
    assert "find_medicine" not in json.dumps(sorted(__import__("birds.harness.answer_cache", fromlist=["x"]).PUBLIC_TOOLS))


def test_the_import_keeps_the_previous_index_when_a_download_is_incomplete(tmp_path):
    out = tmp_path / "index.zip"
    good = IMP.run(out, _files(), 10, "2026-11-30", "2026-12-09")
    assert good["kept_previous"] is False and good["medicines"] == 53 and out.is_file()
    before = out.read_bytes()
    files = _files()
    assert IMP.run(out, {k: v for k, v in files.items() if k != "compo"}, 10, "2026-11-30")["kept_previous"] is True  # a core file missing
    assert IMP.run(out, files, 5000, "2026-11-30")["why"] == "too few specialities"  # a truncated download
    assert IMP.run(out, files, 10, "")["why"] == "no update date"  # the licence asks for it: no card without it
    assert out.read_bytes() == before
    optional = IMP.run(out, {k: files[k] for k in ("cis", "cip", "compo")}, 10, "2026-11-30", "2026-12-09")
    assert optional["kept_previous"] is False and M.load(out).get("62944693")["smr"] == []
    assert IMP.updated_on("<p>Dernière mise à jour le 30/11/2026</p>") == "2026-11-30" and IMP.updated_on("<p>rien</p>") == ""
    assert IMP.main(["--dir", str(FX), "--out", str(tmp_path / "b.zip"), "--updated", "2026-11-30", "--min", "10"]) == 0
    assert IMP.main(["--dir", str(tmp_path), "--out", str(tmp_path / "c.zip"), "--updated", "2026-11-30"]) == 2 and not (tmp_path / "c.zip").exists()


def test_the_packaged_demo_sample_is_the_index_of_the_fixtures(idx):
    demo = M.load(M.DEMO_PATH)
    assert demo is not None and set(demo.docs) == set(idx.docs) and demo.updated == idx.updated
    assert demo.get("62944693") == idx.get("62944693")


# ---------------------------------------------------------------- the demo


def test_the_demo_answers_from_the_record_only_and_always_ends_on_the_doctor_or_pharmacist():
    _, ctx = _run("Doliprane 1000 mg comprimé")
    w = ctx.step_info["widget"]
    text, titles = opendata_demo.answer("find_medicine", [w], [], {}, "fr")
    assert "**DOLIPRANE 1000 mg, comprimé** [1]" in text and "paracétamol 1000 mg" in text and "65 %" in text
    assert text.endswith("pas un avis médical. Pour tout usage, demandez à votre médecin ou à votre pharmacien.")
    assert titles == {w["source"]["url"]: w["source"]["label"]}
    _, ctx = _run("doliprane")
    lst, _ = opendata_demo.answer("find_medicine", [ctx.step_info["widget"]], [], {}, "en")
    assert "18 products" in lst and "pick the exact product" in lst and lst.endswith("ask your doctor or pharmacist.")
    none, titles = opendata_demo.answer("find_medicine", [], [], {}, "fr")
    assert "échantillon de démonstration" in none and "jamais un avis médical" in none and titles == {}
    for word in ("posologie", "prenez", "comprimés par jour", "take "):
        assert word not in text and word not in lst


# ---------------------------------------------------------------- routing: the model decides, hints and vetoes


def test_the_catalogue_offers_the_module_with_valid_grounded_examples():
    m = catalog.BY_NAME["find_medicine"]
    assert m.family == "medicine" and m.available
    for lang in ("fr", "en"):
        assert "- find_medicine(" in catalog.text(lang)
    for words, args in m.examples:
        ok, why = catalog.check_args("find_medicine", args)
        assert ok is not None, why
        call = R.Call("find_medicine", ok)
        assert opendata_route.ground(call, words, "") == "", words
        assert opendata_route.veto_reason(call, words) == "", words


def test_grounding_refuses_a_medicine_or_a_strength_the_user_did_not_name():
    g = opendata_route.ground
    assert g(R.Call("find_medicine", {"name": "Dafalgan"}), "le Doliprane est-il remboursé ?", "") != ""
    assert g(R.Call("find_medicine", {"name": "Doliprane 1000 mg"}), "le Doliprane est-il remboursé ?", "") != ""  # a strength made up
    assert g(R.Call("find_medicine", {"name": "paracétamol"}), "que prendre contre le mal de tête ?", "") != ""
    assert g(R.Call("find_medicine", {"name": "doliprane"}), "le Doliprane est-il remboursé ?", "") == ""


@pytest.mark.parametrize("q", ["que prendre contre le mal de tête ?", "quel médicament contre la toux ?", "quelle dose pour un enfant de 20 kg ?",
                               "j'ai de la fièvre, qu'est-ce que je peux prendre ?", "what should I take for a headache?",
                               "c'est quoi un générique ?", "quel médicament pour mon chien ?", "le cannabis est-il un médicament ?",
                               "rédige un article sur les médicaments génériques", "météo à Nice demain"])  # fmt: skip
def test_advice_with_no_medicine_named_and_the_look_alikes_never_get_a_card(q):
    assert opendata_route.veto_reason(R.Call("find_medicine", {"name": "paracétamol"}), q) != ""
    assert medicine_intents.medicine(q) is None


@pytest.mark.parametrize("q,name", B.MED_ADVICE_NAMED)
def test_advice_that_names_a_medicine_is_never_prefilled_and_the_card_forbids_advice(q, name):
    assert medicine_intents.medicine(q) is None and not B.touched(q)  # the parser never starts a card on advice
    assert B.not_vetoed((q, name))  # the model may show the reference card of the medicine named


def test_the_bench_family_passes_whole():
    assert all(B.started(it) for it in B.MED_YES)
    assert not [q for q in B.MED_NO + [q for q, _ in B.MED_ADVICE_NAMED] if B.touched(q)]
    assert all(B.not_vetoed(it) for it in B.MED_YES + B.MED_ROUTER_YES + B.MED_ADVICE_NAMED)
    assert all(B.vetoed(q) for q in B.MED_NO)
    assert not [q for q, _ in B.MED_ROUTER_YES if B.touched(q)]  # router-only: the parser stays silent


def test_native_asks_never_start_a_file_job_of_bird_runner():
    import bench_filejob

    assert not [q for q, _ in B.MED_YES + B.MED_ROUTER_YES if bench_filejob.touched(q)]


@pytest.mark.parametrize(
    "q,want",
    [("le Doliprane 1000 mg est-il remboursé ?", "Doliprane 1000 mg"), ("fiche du médicament Spasfon", "Spasfon"),
     ("rupture de stock d'amoxicilline 1 g ?", "amoxicilline 1 g"), ("c'est quoi le doliprane ?", "doliprane"),
     ("Fiche du médicament SPASFON LYOC 80 mg, lyophilisat oral (CIS 62944693)", "62944693"),
     ("Toutes les spécialités du médicament CLOMIPRAMINE VIATRIS", "CLOMIPRAMINE"),
     ("que prendre contre le mal de tête ?", ""), ("c'est quoi un générique ?", "")],
)  # fmt: skip
def test_the_name_is_read_from_the_words(q, want):
    assert medicine_intents.name_in(q) == want


def test_the_card_s_own_asks_open_the_record_or_the_list():
    from birds.harness import intents, opendata_intents

    for q, mode in (("Fiche du médicament SPASFON LYOC 80 mg, lyophilisat oral (CIS 62944693)", "medicine"),
                    ("Toutes les spécialités du médicament DOLIPRANE", "list")):  # fmt: skip
        got = [i for i in opendata_intents.merge(intents.detect(q, False, "fr"), q, False, "fr") if i.args]
        assert [i.tool for i in got] == ["find_medicine"], q
        _, ctx = _run(got[0].args["name"])
        assert ctx.step_info["widget"]["mode"] == mode


def test_the_schema_and_settings_text_are_there_in_both_languages():
    from birds.opendata_schemas import OPENDATA_EXAMPLES, OPENDATA_NAMES, OPENDATA_SCHEMAS, OPENDATA_TEXT

    assert "find_medicine" in OPENDATA_NAMES and "name" in json.loads(OPENDATA_EXAMPLES["find_medicine"])
    (schema,) = [s for s in OPENDATA_SCHEMAS if s["function"]["name"] == "find_medicine"]
    assert schema["function"]["parameters"]["required"] == ["name"]
    fr, en = OPENDATA_TEXT["find_medicine"]
    assert "médicament" in fr and "medicine" in en.lower() and "medicine" in opendata_widgets.TYPES


def test_medicine_node_unit_tests():
    """tests/js/medicine.test.mjs: strings parity, the mandatory note, the record, the list, copy, hostile strings."""
    if shutil.which("node") is None:
        pytest.skip("Node not installed")
    r = subprocess.run(["node", "--test", str(ROOT / "tests" / "js" / "medicine.test.mjs")], capture_output=True,
                       text=True, timeout=60, env={**os.environ, "CI": "1"})  # fmt: skip
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-1000:]
