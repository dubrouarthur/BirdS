"""« Vos droits et démarches » (module ``find_demarche``): the DILA's Service-Public.gouv.fr XML read into a compact
local index (birds/harness/demarches_index.py), the weekly importer (scripts/demarches_import.py), the model's
structured choice of the fiche and situation, the card the harness builds from the fiche alone, its routing
(catalogue entry, grounding, veto, hint parser, bench family) and the JS card's unit tests.

The fixture is a subset of 31 REAL fiches of the DILA's « vosdroits » dataset (Particuliers, schema 3.4, Licence
Ouverte 2.0): tests/fixtures/demarches/README.md says where it comes from. No legal content is written by hand here.
"""

from __future__ import annotations

import copy
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import date, datetime
from pathlib import Path

import pytest

from birds.harness import Config, Context, catalog, demarches_intents, opendata_route
from birds.harness import demarches_index as D
from birds.harness import router as R
from birds.harness.guard import ToolError
from birds.harness.tools.opendata import OPENDATA_TOOLS
from birds.harness.tools.opendata import demarches as T
from birds.web import opendata_widgets

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import bench_demarches as B  # noqa: E402
import demarches_import  # noqa: E402

SAMPLE = ROOT / "tests" / "fixtures" / "demarches" / "vosdroits-part-sample.zip"
TODAY = date(2026, 12, 4)


@pytest.fixture(scope="module")
def fiches():
    return {f["id"]: f for f in D.parse_zip(SAMPLE, "Particuliers")}


def _xml(name: str) -> bytes:
    with zipfile.ZipFile(SAMPLE) as zf:
        return zf.read(next(n for n in zf.namelist() if n.endswith("/" + name) or n == name))


class Tok:
    def apply_chat_template(self, messages, **kw):
        return "\n".join(m["content"] for m in messages) + "\n"


class FakeLLM:
    def __init__(self, *answers):
        self.answers, self.prompts, self.extras = list(answers), [], []

    def generate(self, prompt, max_tokens, stop, deadline=None, extra=None):
        self.prompts.append(prompt)
        self.extras.append(extra)
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return {"text": a, "completion_tokens": 20}


def _ctx(lang="fr", drawer=None):
    c = Context(config=Config(workspace=Path(tempfile.gettempdir()), audit_file=None), http=None, lang=lang)
    c.today = TODAY
    if drawer is not None:
        c.drawer = drawer
    return c


def _run(args, **kw):
    ctx = _ctx(**kw)
    return OPENDATA_TOOLS["find_demarche"](dict(args), ctx), ctx


# ---------------------------------------------------------------- the DILA's XML, read as it is


def test_the_fixture_holds_real_fiches_and_says_where_they_come_from(fiches):
    readme = (ROOT / "tests" / "fixtures" / "demarches" / "README.md").read_text(encoding="utf-8")
    assert "Licence Ouverte" in readme and "DILA" in readme and "vosdroits" in readme
    assert len(fiches) == 30  # 31 files: one « Recherche guidée » (a questionnaire) is skipped, never guessed
    assert "F35272" not in fiches
    for f in fiches.values():
        assert f["url"].startswith("https://www.service-public.fr/particuliers/vosdroits/F")
        assert len(f["updated"]) == 10 and f["updated"][:2] == "20"
        assert f["situations"] and all(s["steps"] for s in f["situations"])


def test_a_fiche_with_situations_keeps_each_case_its_steps_forms_and_delay(fiches):
    f = fiches["F1420"]  # extrait de casier judiciaire (bulletin n° 3)
    assert f["title"].startswith("Demande d'extrait de casier judiciaire")
    assert [s["title"] for s in f["situations"]] == ["Vous êtes né en métropole", "Vous êtes né en outre-mer",
                                                     "Vous êtes né à l'étranger"]  # fmt: skip
    assert [c["num"] for c in f["cerfa"]] == ["10071*16"] and f["cerfa"][0]["url"].startswith("https://")
    assert any(s["kind"] == "Téléservice" for s in f["services"])
    dl = D.deadlines(f["situations"][2]["steps"])
    assert dl and dl[0]["n"] == 2 and dl[0]["unit"] == "weeks"


def test_a_conditioned_fragment_is_kept_only_where_it_repeats_its_block_s_own_answers(fiches):
    steps = fiches["F1420"]["situations"][2]["steps"]  # « né à l'étranger »: its fragments repeat that answer
    how = next(st for st in steps if st["title"].startswith("Comment faire"))
    text = " ".join(ln["x"] for ln in how["lines"])
    assert "téléservice du ministère de la justice" in text and "cerfa n°10071" in text
    assert how["lines"][-1]["t"] != "h"  # never a sub-heading whose text was cut away
    assert {f for f, x in fiches.items() if x["partial"]} == {"F12006", "F1427", "F1726", "F14128"}
    frag = D.parse_fiche(b'<Publication ID="F9" spUrl="https://www.service-public.fr/particuliers/vosdroits/F9">'
                         b'<dc:title xmlns:dc="http://purl.org/dc/elements/1.1/">Exemple</dc:title><Texte><Chapitre>'
                         b'<Titre><Paragraphe>Section</Paragraphe></Titre><Paragraphe>Toujours.</Paragraphe>'
                         b'<FragmentConditionne><Condition><estVrai var="T1"/></Condition><Paragraphe>Selon une '
                         b'r\xc3\xa9ponse.</Paragraphe></FragmentConditionne></Chapitre></Texte></Publication>')  # fmt: skip
    assert frag["partial"] and "Selon" not in json.dumps(frag, ensure_ascii=False)


def test_text_is_read_whole_inline_tags_joined_without_gaps(fiches):
    text = json.dumps(fiches["F3156"], ensure_ascii=False)
    assert "naissance (sauf" in text and "naissance(sauf" not in text
    dl = next(d["text"] for d in D.deadlines(fiches["F3156"]["situations"][0]["steps"]) if d["text"].startswith("dans les"))
    assert dl.startswith("dans les 6 mois qui suivent la naissance") and dl.endswith("de l'enfant…")  # whole words
    assert [d["text"] for d in D.deadlines(fiches["F171"]["situations"][0]["steps"])][1] == \
        "dans les 48 heures (dimanches et jours fériés non compris)"
    assert " ,"not in fiches["F3156"]["intro"]


def test_a_fiche_with_a_dtd_or_an_entity_is_refused():
    bomb = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><Publication ID="F1">&a;</Publication>'
    with pytest.raises(ValueError):
        D.parse_fiche(bomb)
    assert D.parse_fiche(_xml("F35272.xml")) is None  # a guided search: no text of its own


def test_a_zip_with_a_broken_file_skips_it_and_keeps_the_rest():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("vosdroits/F1.xml", b"<Publication ID='F1'><unclosed>")
        zf.writestr("vosdroits/F961.xml", _xml("F961.xml"))
        zf.writestr("vosdroits/notes.txt", b"nothing")
    got = D.parse_zip(buf.getvalue(), "Particuliers")
    assert [f["id"] for f in got] == ["F961"]


# ---------------------------------------------------------------- the index: compact, read on demand, BM25


def test_the_index_is_written_atomically_and_read_back_lazily(tmp_path, fiches):
    p = D.write(tmp_path / "index.zip", D.build(list(fiches.values()), [{"audience": "part"}], "2026-12-01"))
    idx = D.load(p)
    assert idx.built == "2026-12-01" and len(idx.docs) == 30
    assert idx.brief("F2883")["situations"] == ["CDI", "CDD", "Intérim", "Apprenti"]
    assert idx.get("F2883")["title"] == "Démission d'un salarié" and idx.get("F0") is None
    assert p.stat().st_size < 200_000  # 30 fiches: about 100 kB
    with zipfile.ZipFile(p) as zf:
        meta = json.loads(zf.read("meta.json"))
    assert meta["format"] == D.FORMAT and meta["license"]["label"] == "Licence Ouverte 2.0"


@pytest.mark.parametrize("q,want", [("casier judiciaire né à l'étranger", "F1420"), ("congé paternité salarié", "F3156"),
                                    ("démission préavis CDD", "F2883"), ("procuration vote", "F1604"),
                                    ("carte grise perdue duplicata", "F1726"), ("déclarer une naissance", "F961")])  # fmt: skip
def test_the_search_finds_the_fiche_of_the_need(q, want):
    idx = D.load()
    assert idx.search(q, 3)[0][0] == want


def test_the_search_finds_nothing_for_what_no_fiche_covers():
    assert D.load().search("recette de crêpes bretonnes", 3) == []


def test_without_an_import_the_module_is_not_offered_and_says_so(monkeypatch, tmp_path):
    monkeypatch.setenv("BIRD_DEMARCHES_INDEX", str(tmp_path / "missing.zip"))
    assert not D.ready()
    assert "find_demarche" not in R.available_names(Config(workspace=Path(".")))
    text, ctx = _run({"query": "congé paternité"})
    assert "pas encore importées" in text and "n'invente" in text and "widget" not in (ctx.step_info or {})


def test_the_index_is_found_in_bird_home_for_bird_local_and_the_secure_mode(monkeypatch, tmp_path, fiches):
    monkeypatch.delenv("BIRD_DEMARCHES_INDEX")
    monkeypatch.setenv("BIRD_HOME", str(tmp_path))
    D.write(tmp_path / "demarches" / "index.zip", D.build(list(fiches.values()), [], "2026-12-01"))
    assert D.default_path() == tmp_path / "demarches" / "index.zip" and D.ready()


# ---------------------------------------------------------------- the weekly importer


def test_the_importer_writes_the_index_and_keeps_the_previous_one_on_a_short_read(tmp_path, capsys):
    out = tmp_path / "index.zip"
    assert demarches_import.main(["--out", str(out), "--zip", f"part={SAMPLE}", "--min", "10"]) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["fiches"] == 30 and out.is_file() and rep["bytes"] == out.stat().st_size
    before = out.read_bytes()
    assert demarches_import.main(["--out", str(out), "--zip", f"part={SAMPLE}", "--min", "1000"]) == 2
    assert json.loads(capsys.readouterr().out)["kept_previous"] and out.read_bytes() == before


def test_the_importer_reaches_only_the_dila_through_the_egress_guard():
    assert demarches_import.HOSTS == ("lecomarquage.service-public.fr",)
    assert all(u.startswith("https://lecomarquage.service-public.fr/") for urls in D.DATASETS.values() for u in urls)
    with pytest.raises(Exception):  # noqa: B017 - any refusal: the guard never lets another host through
        demarches_import.fetch("https://example.org/vosdroits-latest.zip", timeout=2)


# ---------------------------------------------------------------- the model's choice, the card


def _cands(q):
    idx = D.load()
    return [(fid, idx.brief(fid), s) for fid, s in idx.search(q, T.K)]


def test_the_model_chooses_the_fiche_and_the_situation_from_a_closed_list():
    llm = FakeLLM('{"fiche_id": "F1420", "situation": "Vous êtes né à l\'étranger"}')
    drawer = {"llm": llm, "tok": Tok(), "structured": "structured_outputs"}
    fid, sit, meta = T.choose(drawer, "casier judiciaire", "né à l'étranger", _cands("casier judiciaire"))
    assert (fid, sit, meta["by"]) == ("F1420", "Vous êtes né à l'étranger", "model")
    schema = llm.extras[0]["structured_outputs"]["json"]
    assert "F1420" in schema["properties"]["fiche_id"]["enum"] and "none" in schema["properties"]["fiche_id"]["enum"]
    assert "Vous êtes né à l'étranger" in llm.prompts[0]


def test_a_made_up_fiche_or_situation_is_never_kept():
    drawer = {"llm": FakeLLM('{"fiche_id": "F99999", "situation": ""}'), "tok": Tok(), "structured": "structured_outputs"}
    fid, _, meta = T.choose(drawer, "casier judiciaire", "", _cands("casier judiciaire"))
    assert meta["invalid"] and meta["by"] == "bm25" and fid == "F1420"
    drawer = {"llm": FakeLLM('{"fiche_id": "F1420", "situation": "Vous êtes martien"}'), "tok": Tok(),
              "structured": "structured_outputs"}  # fmt: skip
    assert T.choose(drawer, "casier judiciaire", "", _cands("casier judiciaire"))[:2] == ("F1420", "")
    drawer = {"llm": FakeLLM('{"fiche_id": "none", "situation": ""}'), "tok": Tok(), "structured": "structured_outputs"}
    assert T.choose(drawer, "casier judiciaire", "", _cands("casier judiciaire"))[0] == ""


def test_without_a_model_the_best_match_above_the_threshold_and_the_situation_words():
    fid, sit, meta = T.choose(None, "casier judiciaire", "né à l'étranger", _cands("casier judiciaire étranger"))
    assert (fid, sit, meta["by"]) == ("F1420", "Vous êtes né à l'étranger", "bm25")
    weak = [("F961", D.load().brief("F961"), 1.0)]
    assert T.choose(None, "un mot", "", weak)[0] == ""


def test_the_tool_shows_the_card_cites_the_fiche_and_bounds_the_answer():
    llm = FakeLLM('{"fiche_id": "F1420", "situation": "Vous êtes né à l\'étranger"}')
    text, ctx = _run({"query": "extrait de casier judiciaire", "situation": "né à l'étranger"},
                     drawer={"llm": llm, "tok": Tok(), "structured": "structured_outputs"})  # fmt: skip
    w = ctx.step_info["widget"]
    assert w["type"] == "demarche" and w["id"] == "F1420" and w["selected"] == 2
    assert w["source"] == {"label": "Service-Public.gouv.fr (DILA)",
                           "url": "https://www.service-public.fr/particuliers/vosdroits/F1420"}  # fmt: skip
    assert w["license"]["label"] == "Licence Ouverte 2.0" and w["updated"] == "2023-08-11" and w["asof"] == "2026-12-04"
    assert w["cerfa"][0]["num"] == "10071*16" and not w["partial"]  # its fragments only repeat the situation
    # « dans un délai de 2 semaines maximum » says neither from when nor that it runs from today: quoted, never dated
    assert w["deadlines"][0]["text"] == "dans un délai de 2 semaines maximum" and w["deadlines"][0]["date"] == ""
    assert ctx.step_info["pick"] == "model" and ctx.sources
    assert "mise à jour le 2023-08-11" in text and "[1]" in text and "ces faits seulement" in text
    assert "10071*16" in text and "Vous êtes né à l'étranger" in text


def test_the_card_offers_two_or_three_next_asks_from_the_fiche_itself(fiches):
    w = T.card(fiches["F2883"], "CDD", TODAY)
    assert w["selected"] == 1 and 2 <= len(w["asks"]) <= 3
    assert w["asks"][0] == {"label": "Cas : CDI", "prompt": "Démarche « Démission d'un salarié » : CDI"}
    w = T.card(fiches["F1420"], "", TODAY)
    assert w["asks"][0]["prompt"] == "Démarche « Demande d'extrait de casier judiciaire (bulletin n°3) » : " \
                                     "je suis né en outre-mer"


def test_in_english_the_next_asks_are_english_and_the_notes_are_named(fiches):
    w = T.card(fiches["F2883"], "CDD", TODAY, "en")
    assert 2 <= len(w["asks"]) <= 3
    assert w["asks"][0] == {"label": "Case: CDI", "prompt": "Procedure “Démission d'un salarié”: my situation is “CDI”"}
    assert all("Démarche" not in a["prompt"] and "ouvrés" not in a["prompt"] for a in w["asks"])
    assert {"label": "Steps in English", "prompt": "Procedure “Démission d'un salarié”: explain each step in English"} \
        in w["asks"]
    assert sum(2 <= len(T.card(f, "", TODAY)["asks"]) <= 3 for f in fiches.values()) == 30  # every fiche, in French


def test_a_section_of_loose_paragraphs_never_repeats_the_tab_s_title(fiches):
    for f in fiches.values():
        for s in f["situations"]:
            assert all(st["title"] != s["title"] or not s["title"] for st in s["steps"]), f["id"]
            assert all(st["title"] != f["title"] for st in s["steps"]), f["id"]
            assert all(a["title"] or b["title"] for a, b in zip(s["steps"], s["steps"][1:], strict=False)), f["id"]  # one run


def test_the_card_always_fits_even_a_huge_fiche(fiches):
    big = copy.deepcopy(fiches["F1420"])
    long = [{"t": "p", "x": "Un paragraphe officiel assez long pour remplir la fiche. " * 6} for _ in range(30)]
    big["situations"] = [{"title": f"Situation {i}", "steps": [{"title": f"Étape {j}", "lines": list(long), "cases": [
        {"title": f"Cas {k}", "lines": list(long)} for k in range(6)]} for j in range(12)]} for i in range(6)]
    w = T.card(big, "Situation 4", TODAY)
    assert T._size(w) <= T.CARD_BYTES
    assert w["situations"][w["selected"]]["title"] == "Situation 4"


def test_a_delay_in_working_days_is_left_to_the_calendar_never_computed_here():
    steps = [{"title": "Délai", "lines": [{"t": "p", "x": "L'employeur répond dans les 15 jours ouvrés à partir de la "
                                                         "réception de votre demande."}], "cases": []}]  # fmt: skip
    f = {"id": "F1", "title": "Exemple", "url": "https://www.service-public.fr/particuliers/vosdroits/F1",
         "situations": [{"title": "", "steps": steps}], "related": []}  # fmt: skip
    w = T.card(f, "", TODAY)
    assert w["deadlines"][0]["unit"] == "workdays" and w["deadlines"][0]["date"] == ""
    assert {"label": "Date à J+15 ouvrés", "prompt": "J+15 ouvrés à partir du 2026-12-04"} in w["asks"]


def test_a_delay_is_dated_only_when_the_fiche_says_it_runs_from_the_person_s_own_act(fiches):
    """The review of 2026-12-04: a date from today for « 3 jours avant le 1er tour » or « dans les 12 mois précédant
    votre inscription » is a date the fiche never wrote."""
    def dls(fid, si=0):
        return {d["text"]: d["date"] for d in T.card(fiches[fid], fiches[fid]["situations"][si]["title"], TODAY)["deadlines"]}

    texts = " ".join(" ".join(dls(f, i)) for f in fiches for i in range(len(fiches[f]["situations"])))
    for gone in ("avant le 1er tour", "avant la date de congé", "précédant votre inscription", "12 mois précédents",
                 "délai de 3 ans est ouvert"):  # before an event, a look-back, a new period: no delay to meet
        assert gone not in texts
    assert set(dls("F1367").values()) <= {""} and set(dls("F2265").values()) <= {""}
    assert all(not d for d in dls("F14860").values())  # « dans les 12 mois suivant la fin de votre contrat »: quoted
    assert all(not d for d in dls("F930").values())  # « l'année qui suit l'expiration du délai de 10 jours »
    assert all(not d for d in dls("F3156").values())  # from the birth, not from today
    assert all(not d for f in ("F1341", "F21089") for d in dls(f).values())  # from when the card is ready
    assert dls("F2441")["dans un délai de 14 jours calendaires à partir de la date de la signature"] == "2026-12-18"
    assert dls("F2882")["dans un délai de 2 mois à partir de la réception de la décision que vous souhaitez "
                        "contester"] == "2027-02-04"  # fmt: skip
    # a delay in working days with no start of the person's own: no « J+n ouvrés » ask either
    assert not any("ouvrés" in a["label"] for a in T.card(fiches["F1050"], "", TODAY)["asks"])


def test_no_fiche_says_so_and_shows_no_card():
    text, ctx = _run({"query": "recette de crêpes bretonnes"})
    assert "Aucune fiche officielle" in text and "n'invente" in text and "widget" not in (ctx.step_info or {})
    with pytest.raises(ToolError):
        _run({"query": " "})


def test_in_english_the_same_fiche_with_an_english_instruction():
    text, ctx = _run({"query": "criminal record extract"}, lang="en")
    assert ctx.step_info["widget"]["id"] == "F1420" and "Answer in English" in text and "[1]" in text


def test_every_card_fits_the_history_and_reaches_the_page_without_touching_the_cached_fiche(fiches):
    from types import SimpleNamespace

    from birds.web.widgets import build_widgets

    idx = D.load()
    for fid in fiches:
        before = json.dumps(idx.get(fid), sort_keys=True)
        w = T.card(idx.get(fid), "", TODAY)
        assert T._size(w) <= T.CARD_BYTES, fid
        assert json.dumps(idx.get(fid), sort_keys=True) == before  # the card trims its own copy
        step = SimpleNamespace(tool="find_demarche", info={"widget": w}, error=None)
        got = build_widgets([step], "x", "fr", datetime(2026, 12, 4, 9), b"k" * 32)
        assert [x["type"] for x in got] == ["demarche"], fid
    big = T.card(idx.get("F14860"), "", TODAY)  # the largest fiche (39 kB whole): fewer paragraphs, the rest « more »
    assert big["situations"][0]["steps"][0]["title"] == idx.get("F14860")["situations"][0]["steps"][0]["title"]
    assert any(st["more"] for s in big["situations"] for st in s["steps"])


def test_the_card_passes_the_server_s_widget_gate():
    assert "demarche" in opendata_widgets.TYPES
    _, ctx = _run({"query": "congé paternité salarié"})
    w = opendata_widgets.prepare(json.loads(json.dumps(ctx.step_info["widget"])), b"k" * 32)
    assert w["type"] == "demarche" and w["id"] == "F3156"


# ---------------------------------------------------------------- routing: the model decides, hints and vetoes


def test_the_catalogue_offers_the_module_with_valid_grounded_examples():
    m = catalog.BY_NAME["find_demarche"]
    assert m.family == "demarches" and m.available and "find_demarche" in R.available_names(Config(workspace=Path(".")))
    for lang in ("fr", "en"):
        assert "- find_demarche(" in catalog.text(lang)
    for words, args in m.examples:
        ok, why = catalog.check_args("find_demarche", args)
        assert ok is not None, why
        call = R.Call("find_demarche", ok)
        assert opendata_route.ground(call, words, "") == "", words
        assert opendata_route.veto_reason(call, words) == "", words


def test_grounding_refuses_a_need_the_user_did_not_say():
    call = R.Call("find_demarche", {"query": "naturalisation"})
    assert opendata_route.ground(call, "quel temps fera-t-il demain ?", "") != ""
    assert opendata_route.ground(R.Call("find_demarche", {"query": "congé pat"}), "congé paternité salarié", "") == ""


@pytest.mark.parametrize("q", B.DEMARCHE_NO[:12] + ["météo à Lyon demain", "fais un graphique du taux de chômage"])
def test_the_veto_blocks_the_known_look_alikes_even_when_the_model_proposes_them(q):
    assert opendata_route.veto_reason(R.Call("find_demarche", {"query": q[:80]}), q) != "", q


@pytest.mark.parametrize("q", ["quel est le document à fournir pour une carte d'identité ?",
                               "je suis frontalier suisse, comment toucher le chômage en France ?",
                               "comment obtenir la carte du combattant ?",
                               "how do I renew my French passport in the US?"])
def test_the_veto_never_blocks_a_real_procedure_the_model_calls(q):
    """Review of 2026-12-04: « le document à fournir », a neighbour country with « en France », « la carte du
    combattant » are procedures, not look-alikes."""
    assert opendata_route.veto_reason(R.Call("find_demarche", {"query": q[:80]}), q) == "", q


def test_the_veto_still_blocks_another_country_and_the_person_s_own_document():
    for q in ("congé paternité en Suisse pour un français", "congé paternité en Belgique",
              "quel est le préavis du contrat.txt ?", "résume le document joint sur la rupture conventionnelle"):
        assert opendata_route.veto_reason(R.Call("find_demarche", {"query": q[:80]}), q) != "", q


def test_grounding_needs_a_word_of_the_user_even_when_their_words_are_on_topic():
    assert not demarches_intents.grounded("naturalisation", "congé paternité salarié")
    assert demarches_intents.grounded("carte d'identité", "how do I renew my French ID card?")  # its French words
    assert demarches_intents.grounded("", "congé paternité salarié")


# without a model, the BM25 order alone: these asks reached a wrong fiche (the identity card for a passport, the
# birth for a death…); the fixture has no fiche for them, so « none » is the right answer (calibration recorded in
# docs/measures/demarches-2026-12-04.md)
WRONG_WITHOUT_MODEL = ["comment faire un passeport ?", "déclarer un décès", "divorce par consentement mutuel",
                       "renouveler mon titre de séjour", "carte vitale perdue", "perte de mon permis",
                       "comment obtenir la carte du combattant ?",
                       "je suis frontalier suisse, comment toucher le chômage en France ?"]  # fmt: skip


@pytest.mark.parametrize("q", WRONG_WITHOUT_MODEL + ["how do I renew my passport"])
def test_the_fallback_says_none_rather_than_a_fiche_about_something_else(q):
    lang = "en" if q.startswith("how") else "fr"
    idx = D.load()
    cands = [(fid, idx.brief(fid), s) for fid, s in idx.search(T.search_words(q), T.K)]
    assert T.choose(None, q, "", cands, lang, idx)[0] == "", q


def test_the_fallback_keeps_the_clear_asks_of_the_bench():
    idx = D.load()
    got = 0
    for q, _ in B.DEMARCHE_YES:
        lang = "en" if q[:4] in ("how ", "I lo") else "fr"
        cands = [(fid, idx.brief(fid), s) for fid, s in idx.search(T.search_words(q), T.K)]
        got += bool(cands and T.choose(None, q, "", cands, lang, idx)[0])
    assert got >= 25, got  # 26 of 33 on the 30-fiche fixture (the others have no fiche here, or a wrong one)


def test_a_native_call_gets_the_model_s_pick_too():
    llm = FakeLLM('{"fiche_id": "F1420", "situation": ""}')
    ctx = _ctx()
    ctx.drawer_of = lambda: {"llm": llm, "tok": Tok(), "structured": "structured_outputs"}
    T.find_demarche({"query": "casier judiciaire"}, ctx)
    assert ctx.step_info["pick"] == "model" and llm.prompts


def test_the_bench_family_passes_whole():
    assert all(B.started(it) for it in B.DEMARCHE_YES)
    assert not [q for q in B.DEMARCHE_NO if B.touched(q)]
    assert not [q for q, _ in B.DEMARCHE_ROUTER_YES if B.touched(q)]  # the model's own: no parser reads them


def test_the_query_is_the_need_in_the_user_s_words_within_a_catalogue_string():
    assert demarches_intents.query_of("Bonjour, dis-moi comment refaire ma carte d'identité ?") == \
        "comment refaire ma carte d'identité ?"
    long = "je voudrais savoir comment " + "faire une demande de logement social " * 4
    q = demarches_intents.query_of(long)
    assert len(q) <= 80 and not q.endswith(" ") and q.startswith("comment faire")


def test_the_schema_and_settings_text_are_there_in_both_languages():
    from birds.opendata_schemas import OPENDATA_EXAMPLES, OPENDATA_NAMES, OPENDATA_SCHEMAS, OPENDATA_TEXT

    assert "find_demarche" in OPENDATA_NAMES and json.loads(OPENDATA_EXAMPLES["find_demarche"])["query"]
    (schema,) = [s for s in OPENDATA_SCHEMAS if s["function"]["name"] == "find_demarche"]
    assert schema["function"]["parameters"]["required"] == ["query"]
    fr, en = OPENDATA_TEXT["find_demarche"]
    assert "Service-Public" in fr and "Service-Public" in en


def test_the_demo_sentence_is_written_from_the_card():
    from birds.web import opendata_demo

    _, ctx = _run({"query": "extrait de casier judiciaire", "situation": "né à l'étranger"})
    w = ctx.step_info["widget"]
    text, titles = opendata_demo.answer("find_demarche", [w], [], {}, "fr")
    assert "« **Demande d'extrait de casier judiciaire (bulletin n°3)** »" in text and "[1]" in text
    assert "cerfa n° 10071*16" in text and "11 août 2023" in text and "(Vous êtes né à l'étranger)" in text
    assert titles == {w["source"]["url"]: "Service-Public.gouv.fr (DILA)"}
    en, _ = opendata_demo.answer("find_demarche", [w], [], {}, "en")
    assert "August 11, 2023" in en and "form cerfa no. 10071*16" in en


def test_demarche_node_unit_tests():
    """tests/js/demarche.test.mjs: strings parity, tabs, steps, forms, footer, copy, the card under the tiny DOM."""
    if shutil.which("node") is None:
        pytest.skip("Node not installed")
    r = subprocess.run(["node", "--test", str(ROOT / "tests" / "js" / "demarche.test.mjs")], capture_output=True,
                       text=True, timeout=60, env={**os.environ, "CI": "1"})  # fmt: skip
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-1000:]


def test_the_retrain_teaches_the_call_with_examples_apart_from_the_bench():
    """Review of 2026-12-04: PRODUCT_TOOLS offers find_demarche in every v2 system prompt, so the v2 mix must hold
    calls of it (else it learns never to call it); none copies an evaluation item."""
    import random

    from birds.synth import contam_gate, tools_v2

    assert "find_demarche" in tools_v2.GENERATORS and "find_demarche" in tools_v2.FOLLOWUPS
    assert "find_demarche" in tools_v2.SCHEMAS
    gate, rng, n = contam_gate.default_index(), random.Random(7), 0
    for i in range(240):
        lang = "en" if i % 3 == 0 else "fr"
        rec = tools_v2.call_record(tools_v2.g_demarche(rng, lang), rng) if i % 4 else \
            tools_v2.followup_record("find_demarche", rng)
        assert not tools_v2.validate(rec), tools_v2.validate(rec)
        assert not contam_gate.record_hit(rec, gate)
        n += "find_demarche" in rec["meta"]["calls"]
    assert n == 240
