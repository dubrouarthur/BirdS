"""Documents as addressable blocks: named operations, inspect → act → verify, today's make_document calls kept
(birds/canvas/docops.py, docs/measures/documents-2026-12-10.md)."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from birds.canvas import convert, docops, dsl, images, patch, turn
from scripts import bench_documents as B
from tests.test_canvas_edit_check import OK, Probe


def _same(a, b) -> bool:
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


# ------------------------------------------------------------------ the fixed bench, case by case


@pytest.mark.parametrize("case", B.ROUTES, ids=[c[0][:40] for c in B.ROUTES])
def test_reported_bugs_route_as_expected(case):
    words, own, want = case
    assert B.route_ok(words, own, want), B.route(words, own)


@pytest.mark.parametrize("case", B.ANSWERS, ids=[c[0] for c in B.ANSWERS])
def test_model_answers_give_the_change_and_nothing_else(case):
    ok, why = B.answer_ok(case)
    assert ok, why


@pytest.mark.parametrize("case", B.TOOL_CALLS, ids=[c[0] for c in B.TOOL_CALLS])
def test_todays_make_document_calls_are_replayed_as_operations(case):
    ok, why = B.tool_ok(case)
    assert ok, why


def test_the_bench_is_whole():
    out = B.run()
    assert out["total"][0] == out["total"][1]


# ------------------------------------------------------------------ untouched blocks are byte-identical


@pytest.mark.parametrize("text", [
    "@append b2\n- Associer les élèves au suivi",
    "@cell b4 1 1 = 65 000",
    "@after b1\n# Enjeux\nUn paragraphe.",
    "@move b5 after b1",
    '{"ops": [{"op": "append_to_section", "id": "b3", "content": "- Octobre 2027 : réception"}]}',
])
def test_every_operation_leaves_the_other_blocks_byte_identical(text):
    old = B.base()
    ops, _ = patch.parse_patch(text, old, "")
    new = patch.apply_all(old, ops)[0]
    touched = {o.get("id") for o in ops}
    for b in old["blocks"]:
        if b["id"] not in touched:
            assert _same(b, next(x for x in new["blocks"] if x["id"] == b["id"]))


def test_append_keeps_the_section_and_adds_after_it():
    old = B.base()
    new = patch.apply_all(old, patch.parse_patch("@append b1\nLe budget évoluera à 120 000 euros.", old, "")[0])[0]
    b0, b1 = old["blocks"][0], new["blocks"][0]
    assert b1["parts"][: len(b0["parts"])] == b0["parts"] and b1["parts"][-1]["text"].startswith("Le budget évoluera")


def test_a_deck_ignores_document_only_lines():
    deck = dsl.parse("# Un\n- a\n# Deux\n- b", "deck", "fr")
    ops, how = patch.parse_patch("@cell b1 1 1 = 3\n@read b2", deck, "")
    assert ops == [] and how == "none"


# ------------------------------------------------------------------ verify: diff, rollback, errors for the model


def test_the_budget_bug_is_rolled_back_with_an_actionable_error():
    old = B.base()
    words = "ajoute que le budget évoluera de 100 000 à 120 000 euros en 2027"
    damaged = patch.apply_all(old, patch.parse_patch("@replace b1\n# Contexte\nLe budget évoluera.", old, words)[0])[0]
    g = docops.guard(old, damaged, words)
    assert g.rolled == ["b1"] and _same(g.doc, old)
    assert "@append b1" in g.issues[0] and "restored" in g.issues[0]


def test_shortening_when_asked_is_kept():
    old = B.base()
    words = "raccourcis la section contexte"
    short = patch.apply_all(old, patch.parse_patch("@replace b1\n# Contexte\nÉcole de 1962, 240 élèves.", old,
                                                   words)[0])[0]  # fmt: skip
    g = docops.guard(old, short, words)
    assert not g.rolled and not _same(g.doc, old)


def test_an_unasked_deletion_is_put_back_in_place():
    old = B.base()
    new = dsl.clone(old)
    new["blocks"].pop(2)
    g = docops.guard(old, new, "ajoute une phrase sur la région")
    assert [b["id"] for b in g.doc["blocks"]] == [b["id"] for b in old["blocks"]] and g.rolled == ["b3"]
    assert not docops.guard(old, new, "supprime le calendrier").rolled


def test_the_diff_summary_names_blocks_and_words():
    old = B.base()
    new = patch.apply_all(old, patch.parse_patch("@append b1\nUne phrase de plus ici.", old, "")[0])[0]
    d = docops.diff(old, new)
    assert d.ids("changed") == ["b1"] and len(d.same) == len(old["blocks"]) - 1
    s = docops.summary(d)
    assert "b1 “Contexte” changed (+5 / −0 words" in s and "Identical byte for byte: 4 block(s)" in s
    assert d.ui()[0] == {"id": "b1", "name": "Contexte", "status": "changed", "plus": 5, "minus": 0}


def test_errors_say_what_to_write_instead():
    old = B.base()
    ops, _, errors = docops.from_json({"ops": [{"op": "replace_block", "id": "b9", "content": "x"},
                                               {"op": "insert_figure", "source": "ventes.png"},
                                               {"op": "rewrite_all"}]}, old, {})  # fmt: skip
    assert ops == [] and len(errors) == 3
    assert "no block 'b9'; the blocks are b1, b2, b3, b4, b5" in errors[0]
    assert "holds no figure" in errors[1] and "ask the user" in errors[1]
    assert "use one of insert_after" in errors[2]
    new, done, failed = patch.apply(old, [{"op": "cell", "id": "b4", "row": 9, "col": 1, "value": "1"}])
    assert not done and "its table has 4 rows and 2 columns, row 0 is the header" in failed[0]


# ------------------------------------------------------------------ inspect: what the model sees


def test_a_long_document_shows_its_outline_and_the_full_text_of_the_blocks_asked():
    long = dsl.clone(B.base())
    for b in long["blocks"]:
        b["parts"].append({"t": "text", "text": "Remplissage. " * 120})
    text = docops.outline_for(long, "ajoute que le budget évoluera de 100 000 à 120 000 euros")
    assert "[b1] Contexte —" in text and "# [b4] Budget" in text and "| Toiture | 10 000 |" in text
    assert "@read <tag>" in text and len(text) < len(dsl.to_dsl(long))
    assert docops.relevant(long, "améliore la section 2") == ["b2"]


def test_the_document_prompt_lists_the_block_operations():
    p = turn.Plan("patch", "doc", "a0123456789ab", B.base(), 2)
    msg = turn.turn_message(p, "ajoute que le budget évoluera", "fr")
    for op in ("@append <repère>", "@cell <repère>", "@figure after", "@read <repère>", "@replace <repère>"):
        assert op in msg
    deck = turn.Plan("patch", "deck", "a0123456789ab", dsl.parse("# Un\n- a", "deck", "fr"), 2)
    assert "@cell" not in turn.turn_message(deck, "ajoute une diapo", "fr")


# ------------------------------------------------------------------ backward compatibility: today's call format


def test_a_make_document_call_never_drops_or_rewrites_what_it_left_out():
    from birds.web import canvas_web

    old = B.base()
    args = {"title": "Rénovation", "sections": [{"heading": "Objectifs", "content": "- Un seul objectif"},
                                                {"heading": "Annexe", "content": "Texte de l'annexe."}]}  # fmt: skip
    new = canvas_web.merge_tool_doc(old, convert.from_tool("make_document", args, "fr"), "complète les objectifs")
    ids = [b["id"] for b in new["blocks"]]
    assert ids == ["b1", "b2", "b6", "b3", "b4", "b5"]  # the new section where the call put it: after Objectifs
    cur = {b["id"]: b for b in new["blocks"]}
    assert cur["b6"]["title"] == "Annexe" and cur["b2"]["parts"][0]["items"] == ["Un seul objectif"]
    for b in old["blocks"]:
        if b["id"] != "b2":
            assert _same(b, cur[b["id"]])


# ------------------------------------------------------------------ the web stack: inspect → act → verify


def _turn(monkeypatch, llm, text):
    from birds.web.backends import HarnessBackend
    from birds.web.server import create_app
    from tests.test_web import _Tok, post_chat, settings

    monkeypatch.setattr(images, "search_commons", lambda *a, **k: None)
    base = B.base()
    app = create_app(settings(), server_backend=HarnessBackend(llm, _Tok(), kind="completions", model="bird-test"))
    with TestClient(app) as client:
        events = post_chat(client, {"messages": [{"role": "user", "content": text}], "reflexion": "auto",
                                    "canvas": {"aid": "a0123456789ab", "version": 2, "doc": base}})  # fmt: skip
    final = [e for e in events if e["type"] == "canvas" and e["phase"] == "final"]
    return base, final, events


def test_a_damaging_answer_is_rolled_back_and_asked_again_with_the_reason(monkeypatch):
    words = "ajoute que le budget évoluera de 100 000 à 120 000 euros en 2027"
    bad = "ok.</think>@replace b1\n# Contexte\nLe budget évoluera de 100 000 à 120 000 euros en 2027.\n"
    good = "ok.</think>@append b4\nLe budget évoluera de 100 000 à 120 000 euros en 2027.\n"
    llm = Probe([bad, good], edit=[OK])
    base, final, _ = _turn(monkeypatch, llm, words)
    doc = final[-1]["doc"]
    assert _same(doc["blocks"][0], base["blocks"][0])  # section 1 intact
    assert "120 000" in json.dumps(doc["blocks"][3], ensure_ascii=False)
    retry = llm.prompts[-1]
    assert "lost" in retry and "@append b1" in retry and "after the rollback" in retry
    assert [(c["name"], c["status"], c["minus"]) for c in final[-1]["changes"]] == [("Budget", "changed", 0)]


def test_read_first_then_act(monkeypatch):
    llm = Probe(["ok.</think>@read b4\n", "ok.</think>@cell b4 2 1 = 35 000\n"], edit=[OK])
    base, final, _ = _turn(monkeypatch, llm, "mets les fenêtres à 35 000 dans le tableau du budget")
    assert "| Fenêtres | 30 000 |" in llm.prompts[-1] and "full text of the sections you asked" in llm.prompts[-1]
    rows = next(p["rows"] for p in final[-1]["doc"]["blocks"][3]["parts"] if p["t"] == "table")
    assert rows[2] == ["Fenêtres", "35 000"]
    for i in (0, 1, 2, 4):
        assert _same(final[-1]["doc"]["blocks"][i], base["blocks"][i])


def test_the_bitcoin_chart_is_fetched_and_placed_by_the_harness(monkeypatch):
    from birds.web import canvas_web

    calls = []

    def fake_runner(agent, lang, words):
        def tool(name, args, ctx=None):
            from types import SimpleNamespace

            calls.append((name, args))
            spec = {"id": "c1", "type": "line", "title": "Bitcoin — 1 an (USD)", "unit": "USD",
                    "columns": ["Date", "Bitcoin"], "rows": [["2026-01-01", 90000], ["2026-06-01", 95000],
                                                             ["2026-12-01", 99000]],
                    "source": "data", "data_source": {"label": "CoinGecko", "url": "https://www.coingecko.com",
                                                      "license": "CC BY", "license_url": ""}}  # fmt: skip
            return SimpleNamespace(error=None), "ok", SimpleNamespace(charts=[spec])

        return tool

    monkeypatch.setattr(canvas_web, "tool_runner", fake_runner)
    llm = Probe([])
    base, final, events = _turn(monkeypatch, llm, "insère une courbe du bitcoin dans ce document")
    assert calls == [("get_quote", {"symbols": "Bitcoin"})]
    doc = final[-1]["doc"]
    chart = [p for b in doc["blocks"] for p in b["parts"] if p["t"] == "chart"]
    assert chart and chart[0]["rows"][-1][1] == 99000 and "CoinGecko" in chart[0]["source"]
    cur = {b["id"]: b for b in doc["blocks"]}
    for b in base["blocks"]:
        assert _same(b, cur[b["id"]])


def test_no_data_means_no_version_and_a_plain_answer(monkeypatch):
    from types import SimpleNamespace

    from birds.web import canvas_web

    monkeypatch.setattr(canvas_web, "tool_runner", lambda *a: (lambda name, args, ctx=None: (
        SimpleNamespace(error="unreachable"), "", SimpleNamespace(charts=[]))))
    _, final, events = _turn(monkeypatch, Probe([]), "insère une courbe du bitcoin dans ce document")
    answer = next(e for e in events if e["type"] == "answer")
    assert not final and "Je n'ai pas pu obtenir les données" in answer["content"]


# ------------------------------------------------------------------ live 10/12/2026 (tests/e2e/documents_ops.spec.js)


def test_the_place_word_nearest_the_end_names_the_section():
    from birds.canvas import inserts

    doc = B.base()
    got = inserts.title_place("insère l'image jointe dans le document après le contexte", doc)
    assert got and got[:2] == ("after", "b1")
    assert inserts.title_place("insère l'image dans le document", doc) is None


def _three_columns():
    doc = B.base()
    doc["blocks"][3]["parts"] = [{"t": "table", "rows": [["Poste", "Montant prévu", "Statut"],
                                                         ["Budget total", "100 000 euros", "À préciser"],
                                                         ["Toiture", "10 000", "Voté"]]}]  # fmt: skip
    return doc


def test_a_value_by_row_label_goes_to_the_column_of_figures_never_the_last_one():
    doc = _three_columns()
    op = docops.cell_by_label(doc, "b4", "Budget total = 120 000 euros")
    assert op == {"op": "cell", "id": "b4", "row": 1, "col": 1, "value": "120 000 euros"}
    asked = docops.cell_by_label(doc, "b4", "Toiture = voté en janvier")
    assert isinstance(asked, str) and "| <column>" in asked and "Statut" in asked
    assert docops.cell_by_label(doc, "b4", "Toiture | Statut = Reporté")["col"] == 2


def test_a_value_copied_into_another_column_is_put_back():
    base = _three_columns()
    new = dsl.clone(base)
    new["blocks"][3]["parts"][0]["rows"][1] = ["Budget total", "120 000 euros", "120 000 euros"]
    g = docops.guard(base, new, "ajoute que le budget évoluera de 100 000 à 120 000 euros")
    assert g.doc["blocks"][3]["parts"][0]["rows"][1] == ["Budget total", "120 000 euros", "À préciser"]
    assert g.repaired and not g.rolled


def test_a_placeholder_label_on_every_bullet_is_taken_away():
    base = B.base()
    new = dsl.clone(base)
    new["blocks"][1]["parts"] = [{"t": "list", "ordered": False,
                                  "items": ["point : suivre les dépenses", "point : comparer au budget"]}]  # fmt: skip
    g = docops.guard(base, new, "raccourcis les objectifs")
    assert g.doc["blocks"][1]["parts"][0]["items"] == ["suivre les dépenses", "comparer au budget"]


def test_an_appended_fact_is_named_completed_not_rewritten():
    base = B.base()
    new = patch.apply_all(base, [{"op": "append", "id": "b4", "part": {"t": "text", "text": "Il évoluera."}}])[0]
    assert turn.describe_change(base, new, "fr")[1] == "Section 4 « Budget » complétée"
    assert turn.describe_change(base, new, "en")[1] == "Section 4 “Budget” completed"


def test_the_harness_sentence_of_an_edit_is_not_checked_as_the_models_figures(monkeypatch):
    words = "ajoute que le budget évoluera de 100 000 à 120 000 euros en 2027"
    good = ("ok.</think>@replace b2\n# Objectifs\n- Réduire de 40 % la consommation de chauffage d'ici 2028\n"
            "- Améliorer le confort d'été des salles de classe\n"
            "- Tenir le budget, qui évoluera de 100 000 à 120 000 euros en 2027\n")  # fmt: skip
    _, final, events = _turn(monkeypatch, Probe([good], edit=[OK]), words)
    answer = next(e for e in events if e["type"] == "answer")
    assert final and "3 points" in answer["content"] and "figures" not in answer


def test_a_direct_version_carries_the_servers_change_list(monkeypatch):
    _, final, _ = _turn(monkeypatch, Probe([]), "déplace la section objectifs après le budget")
    assert [(c["id"], c["status"]) for c in final[-1]["changes"]] == [("b2", "moved")]


def test_a_fact_never_becomes_new_sections_when_its_section_exists():
    base = B.base()
    new = dsl.clone(base)
    new["blocks"].append({"id": "b6", "title": "Évolution du budget", "parts": [{"t": "text", "text": "120 000 €."}]})
    g = docops.guard(base, new, "ajoute que le budget évoluera de 100 000 à 120 000 euros")
    assert g.rolled == ["b6"] and g.doc == base and "@append b4" in g.issues[0]
    asked = docops.guard(base, new, "ajoute une section qui dit que le budget évoluera à 120 000 euros")
    assert not asked.rolled and asked.doc == new


def test_a_chart_of_typed_figures_is_not_titled_with_where_it_goes():
    doc = B.base()
    p = turn.own_chart_plan("insère un graphique de la consommation dans le document : 2022 215, 2023 190, 2024 160",
                            {"aid": "a1", "version": 1}, doc, "doc", "fr")  # fmt: skip
    assert p and p.ops[0]["block"]["title"] == "Consommation"
