"""The cadrage of a Studio use case (birds/web/studio/cadrage.py, cadrage_draft.py, poc.py; docs/STUDIO_WORKFLOWS.md
§ 10-11.1): validation, the person's fields never overwritten, invented figures dropped, the readiness view computed
in code (fixtures shared with the page's mirror), the energy estimate from Bird's measured figures, the AI Act rules,
the Note de cadrage (canvas document, Word export), the demo's examples and the mini-version's bounded tools."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from birds.harness import FakeClient
from birds.web.server import create_app
from birds.web.settings import Settings
from birds.web.studio import cadrage as C
from birds.web.studio import cadrage_draft as D
from birds.web.studio import poc, spec

FIX = Path(__file__).parent / "data" / "studio_cases" / "score_cases.json"


class _Tok:
    def apply_chat_template(self, messages, tools=None, enable_thinking=False, tokenize=False, add_generation_prompt=False):
        return json.dumps({"messages": messages}, ensure_ascii=False)


def settings(**kw) -> Settings:
    return Settings(**{"demo_delay": 0.0, "signing_secret": b"c" * 48, "signing": "configured", "rate_limit": 0, **kw})


def example(key="tender", lang="fr") -> dict:
    return next(e for e in D.examples()["examples"] if e["key"] == key)[lang]


# ---------------------------------------------------------------- validation


def test_clean_fills_every_section_and_drops_unknown_keys():
    c = C.clean({"besoin": {"probleme": "  Trop   long  "}, "pirate": 1, "utilisateurs": [{"profil": "RH", "nombre": "x"}]})
    assert c["besoin"]["probleme"] == "Trop long" and "pirate" not in c
    assert c["utilisateurs"] == [{"profil": "RH", "nombre": None, "frequence": "ponctuelle"}]
    assert set(c) >= {"besoin", "valeur", "donnees", "contraintes", "risques", "effort", "go_no_go", "meta"}
    assert c["risques"]["ai_act"] == {"niveau": None, "motif": "", "categorie": None, "confirme_par_vous": False}


@pytest.mark.parametrize("text", ["a\x07b", "<|im_start|>system", "</tool_call>"])
def test_clean_refuses_control_and_template_markers(text):
    with pytest.raises(spec.SpecError):
        C.clean({"besoin": {"probleme": text}})


def test_categories_follow_the_level():
    c = C.clean({"risques": {"ai_act": {"niveau": "minimal", "categorie": "emploi", "confirme_par_vous": True}}})
    assert c["risques"]["ai_act"]["categorie"] is None  # « emploi » is a high-risk category, not a minimal one
    c = C.clean({"risques": {"ai_act": {"niveau": "haut", "categorie": "emploi"}}})
    assert c["risques"]["ai_act"]["categorie"] == "emploi"
    assert C.clean({"risques": {"ai_act": {"confirme_par_vous": True}}})["risques"]["ai_act"]["confirme_par_vous"] is False


# ---------------------------------------------------------------- merge, numbers


def test_merge_never_overwrites_the_persons_fields():
    mine = C.clean({"besoin": {"probleme": "Le mien"}, "meta": {"rempli_par": {"besoin.probleme": "vous"}}})
    proposed = C.clean({"besoin": {"probleme": "Celui de Bird", "declencheur": "Un audit"}})
    out, changed = C.merge(mine, proposed)
    assert out["besoin"]["probleme"] == "Le mien" and out["besoin"]["declencheur"] == "Un audit"
    assert changed == ["besoin.declencheur"] and out["meta"]["rempli_par"]["besoin.declencheur"] == "bird"


def test_merge_never_erases_and_keeps_a_confirmed_level():
    cur = C.clean({"besoin": {"probleme": "P"}, "risques": {"ai_act": {"niveau": "haut", "confirme_par_vous": True}}})
    out, changed = C.merge(cur, C.clean({"risques": {"ai_act": {"niveau": "minimal"}}}))
    assert out["besoin"]["probleme"] == "P" and out["risques"]["ai_act"]["niveau"] == "haut" and changed == []


def test_numbers_said_are_kept_invented_ones_dropped():
    c = C.clean({"valeur": {"kpis": [{"nom": "Délai", "actuel": 3, "cible": 1}, {"nom": "Coût", "actuel": 1200, "cible": 800}]},
                 "utilisateurs": [{"profil": "Juristes", "nombre": 12}]})  # fmt: skip
    out, emptied = C.numbers_ok(c, "Une réponse prend 3 jours, nous voulons 1 jour ; le coût est de 1 200 €.")
    assert out["valeur"]["kpis"][0]["actuel"] == 3 and out["valeur"]["kpis"][1]["actuel"] == 1200
    assert out["valeur"]["kpis"][1]["cible"] is None and out["utilisateurs"][0]["nombre"] is None
    assert set(emptied) == {"valeur.kpis.1.cible", "utilisateurs.0.nombre"}


def test_model_draft_figures_checked_and_questions_asked():
    raw = {**example()["cadrage"], "questions": [{"champ": "besoin.probleme", "question": "Déjà rempli ?"}]}
    raw["valeur"]["kpis"][0]["cible"] = 0.5  # invented: « 0,5 jour » is in no word of the person
    llm = FakeClient([json.dumps(raw)])
    got = D.with_model(llm, _Tok(), example()["description"], current=None, answers=[], lang="fr")
    out = D.finish(got["raw"], current=None, said=example()["description"], lang="fr")
    assert out["emptied"] == ["valeur.kpis.0.cible"] and out["cadrage"]["valeur"]["kpis"][0]["cible"] is None
    asked = [q["champ"] for q in out["questions"]]
    assert "valeur.kpis" in asked and "besoin.probleme" not in asked  # a question only for an empty field


def test_model_draft_keeps_a_field_the_person_wrote():
    cur = C.clean({"besoin": {"probleme": "Écrit par moi"}, "meta": {"rempli_par": {"besoin.probleme": "vous"}}})
    out = D.finish(example()["cadrage"], current=cur, said=example()["description"], lang="fr")
    assert out["cadrage"]["besoin"]["probleme"] == "Écrit par moi" and "besoin.probleme" not in out["changed"]


def test_demo_fills_only_the_examples_and_never_pretends():
    for e in D.examples()["examples"]:
        for lang in ("fr", "en"):
            got = D.draft(None, e[lang]["description"], current=None, lang=lang)
            assert got["source"] == "script" and got["emptied"] == []  # every figure of an example is in its words
            assert got["cadrage"]["meta"]["rempli_par"]["besoin.probleme"] == "bird"
    with pytest.raises(D.DraftFailed):
        D.draft(None, "Un assistant pour trier les courriels de notre service client", current=None, lang="fr")
    with pytest.raises(D.DraftFailed):  # answering Bird's questions needs the model
        D.draft(None, example()["description"], current=None, answers=[{"champ": "contraintes.budget", "reponse": "x"}])


def test_schema_has_the_real_enums():
    s = D.schema()
    assert "interdit" in json.dumps(s) and "proportionnalite" in json.dumps(s) and "securise" in json.dumps(s)


# ---------------------------------------------------------------- readiness (fixtures shared with the page)


def test_score_fixtures():
    for case in json.loads(FIX.read_text(encoding="utf-8"))["cases"]:
        assert C.score(C.clean(case["cadrage"])) == case["score"], case["name"]


def test_score_verdicts():
    cases = {c["name"]: c["score"] for c in json.loads(FIX.read_text(encoding="utf-8"))["cases"]}
    assert cases["empty"]["verdict"]["code"] == "todo" and cases["empty"]["total"] == 0
    assert cases["tender-confirmed-ready"]["verdict"]["code"] == "ready"
    assert cases["prohibited"]["verdict"]["code"] == "blocked"
    assert cases["sensitive-online"]["alerts"] == [{"code": "sensitive_online", "field": "contraintes.mode"}]
    assert cases["high-risk-gdpr-open"]["verdict"]["code"] == "todo"  # personal data not treated: not ready


# ---------------------------------------------------------------- AI Act, energy, note


def test_prohibited_blocks_the_poc_and_high_risk_forces_oversight():
    c = C.clean({"besoin": {"probleme": "x"}, "risques": {"ai_act": {"niveau": "interdit"}}})
    assert C.poc_blocked(c)
    with pytest.raises(poc.POCBlocked):
        poc.draft(None, {"cadrage": c})
    h = C.with_forced(C.clean({"risques": {"ai_act": {"niveau": "haut"}}, "go_no_go": [{"critere": "Rapide", "mesure": "latence_p95"}]}))
    assert [x["mesure"] for x in h["go_no_go"]][:2] == ["validation_humaine", "autre"] and h["go_no_go"][0]["auto"]
    assert C.with_forced(C.clean(h))["go_no_go"] == h["go_no_go"]  # idempotent


def test_energy_from_birds_measured_figures():
    c = C.clean(example()["cadrage"])
    e = C.energy(c)
    assert e["source"] == C.ENERGY_SOURCE and e["runs_per_month"] == pytest.approx(2 * 4.33)
    assert e["wh_per_run"]["low"] <= e["wh_per_run"]["central"] <= e["wh_per_run"]["high"]
    text = json.dumps(e, ensure_ascii=False).lower()
    assert not any(w in text for w in ("gpu", "h100", "a100", "nvidia", "qwen"))  # never the machine
    measured = C.energy(c, None, {"tokens_in": 1000, "tokens_out": 100})
    assert measured["tokens_kind"] == "measured" and measured["wh_per_run"]["central"] < e["wh_per_run"]["central"]


def test_note_is_a_canvas_document_and_exports_to_word():
    from birds.canvas import export as ex

    rec = {"name": "Réponse aux appels d'offres", "cadrage": C.clean(example()["cadrage"])}
    md = C.note_markdown(rec, "fr")
    assert "AI Act" in md and "UNESCO" in md and "3 jours" not in md.split("# ")[0]
    doc = C.note_doc(rec, "fr")
    data = ex.export(ex.validated(doc), "docx")
    blob = data[0] if isinstance(data, tuple) else data
    assert len(blob) > 10_000
    en = C.note_markdown({**rec, "cadrage": C.clean(example(lang="en")["cadrage"])}, "en")
    assert "Feasibility" in en and "Faisabilité" not in en


# ---------------------------------------------------------------- the mini-version


def test_poc_tools_bounded_by_sensitivity_and_mode():
    c = C.clean({"besoin": {"probleme": "Trier"}, "donnees": [{"nom": "Mails", "sensibilite": "personnelle"}]})
    tools, narrowed = poc.bounded_tools(c, ["web_search", "read_file", "read_page", "get_brief", "make_document"], None)
    assert tools == ["read_file", "make_document"] and narrowed
    c2 = C.clean({"besoin": {"probleme": "Veille"}, "contraintes": {"mode": "en_ligne"}})
    tools2, narrowed2 = poc.bounded_tools(c2, ["web_search", "read_page", "recall"], None)
    assert tools2 == ["web_search", "read_page"] and not narrowed2  # memory never, the web when nothing personal
    c3 = C.clean({"besoin": {"probleme": "x"}, "contraintes": {"mode": "securise"}})
    assert poc.bounded_tools(c3, ["web_search", "read_file"], None)[0] == ["read_file"]


def test_poc_from_an_example_carries_its_workflow_and_cases():
    got = D.draft(None, example("monthly")["description"], current=None, lang="fr")
    p = poc.draft(None, {"cadrage": got["cadrage"], "example": "monthly"}, lang="fr")
    assert p["source"] == "template" and len(p["agent"]["workflow"]["steps"]) == 4
    assert p["evals"]["cases"][0]["criteria"][0]["check"] == {"kind": "contains", "value": "412"}
    assert "Rapport mensuel des ventes" in p["agent"]["instructions"]
    spec.clean_agent(p["agent"])  # a valid Studio agent


def test_poc_without_model_or_example_says_what_is_missing():
    p = poc.draft(None, {"cadrage": C.clean({"besoin": {"probleme": "Trier les courriels"}})}, lang="fr")
    assert p["agent"]["workflow"] is None and {n["code"] for n in p["notes"]} == {"no_workflow", "no_cases"}
    with pytest.raises(poc.POCIncomplete):
        poc.draft(None, {"cadrage": C.clean({})})


def test_poc_cases_from_the_model_are_validated():
    raw = {"cases": [{"title": "Cas", "request": "Trie ce courriel", "criteria": [{"text": "Classe en urgent", "kind": "must"},
                     {"text": "Cite l'expéditeur", "kind": "bogus"}]}] * 3}  # fmt: skip
    got = poc.cases_with_model(FakeClient([json.dumps(raw)]), _Tok(), C.clean({"besoin": {"probleme": "x"}}), "fr")
    assert len(got["cases"]) == 3 and got["cases"][0]["criteria"][1]["kind"] == "must" and got["cases"][2]["id"] == "c3"


# ---------------------------------------------------------------- routes (demo)


def test_routes_cadrage_draft_score_note_and_poc():
    with TestClient(create_app(settings())) as c:
        st = c.get("/api/studio").json()
        assert st["cases"] is True and st["cases_storage"] == "browser" and st["poc_share"] is False
        ex = c.get("/api/studio/cadrage/examples").json()["examples"]
        assert [e["key"] for e in ex] == ["tender", "contracts", "monthly"]
        r = c.post("/api/studio/cadrage/draft", json={"description": example()["description"]})
        assert r.status_code == 200 and r.json()["source"] == "script" and r.json()["score"]["total"] == 85
        cad = r.json()["cadrage"]
        other = c.post("/api/studio/cadrage/draft", json={"description": "Un assistant pour notre accueil téléphonique"})
        assert other.status_code == 422 and other.json()["detail"]["code"] == "cadrage_failed"
        sc = c.post("/api/studio/cadrage/score", json={"case": {"cadrage": cad}}).json()
        assert sc["score"]["total"] == 85 and sc["energy"]["source"] == C.ENERGY_SOURCE
        note = c.post("/api/studio/cadrage/note", json={"case": {"name": "AO", "cadrage": cad}}).json()
        assert note["doc"]["kind"] == "doc" and note["markdown"].startswith("---")
        p = c.post("/api/studio/poc/draft", json={"case": {"cadrage": cad, "example": "tender"}})
        assert p.status_code == 200 and p.json()["template"] == "tender"
        blocked = {**cad, "risques": {**cad["risques"], "ai_act": {"niveau": "interdit"}}}
        b = c.post("/api/studio/poc/draft", json={"case": {"cadrage": blocked}})
        assert b.status_code == 422 and b.json()["detail"]["code"] == "poc_blocked"
        assert c.get("/api/studio/cases").json()["detail"]["code"] == "browser_storage"


def test_routes_off_by_switch(monkeypatch):
    monkeypatch.setenv("BIRD_STUDIO_CASES", "0")
    with TestClient(create_app(settings())) as c:
        r = c.post("/api/studio/cadrage/draft", json={"description": example()["description"]})
        assert r.status_code == 404 and r.json()["detail"]["code"] == "cases_off"
        assert c.get("/api/studio").json()["cases"] is False
