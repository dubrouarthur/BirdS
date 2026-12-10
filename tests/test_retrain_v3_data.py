"""The § 9 training records (scripts/retrain_v3_data.py) and the v3 mix builder (scripts/build_mix_v3.py): labels
the harness accepts, nothing of a bench in train, whole templates held out, the team label, the audits."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_mix_v3 as B  # noqa: E402
import build_tools_mix as T  # noqa: E402
import retrain_v3_data as V  # noqa: E402

from birds.harness import router as R  # noqa: E402


@pytest.fixture(scope="module")
def recs():
    return V.records(T, 0, with_teacher=False)


def _decision(rec: dict) -> dict:
    return json.loads(rec["messages"][-1]["content"])


def test_every_family_of_section_9_has_records(recs):
    for fam in V.FAMILIES:
        got = recs["stats"][fam]
        assert got["train"] >= 20, (fam, got)
    assert recs["held"] and all(r["template"] not in recs["held"] for r in recs["train"])
    assert all(r["template"] in recs["held"] for r in recs["eval"])


def test_no_bench_phrase_reaches_train(recs):
    folds = V._bench_folds()
    for bench in ("comment faire un kig ha farz ?", "il me faut une pizza", "add a rainbow",
                  "ajoute une courbe de l'évolution du chômage en France"):  # fmt: skip
        assert R.fold(bench) in folds
    for r in recs["train"] + recs["eval"]:
        if r["task"] == "router":
            text, follow = B.router_message(r)
            assert follow or R.fold(text) not in folds, text


def test_labels_are_the_ones_the_harness_accepts(recs):
    by = {}
    for r in recs["train"]:
        if r["task"] == "router":
            by.setdefault(r["family"], []).append((B.router_message(r)[0], _decision(r)))
    # a dish, a life situation, a heavy use, a bare need: the module, its argument from the person's own words
    assert all(d["modules"][0]["tool"] == "find_recipe" for t, d in by["recipe"] if d["modules"])
    assert any("recette" not in t.lower() and d["modules"] for t, d in by["recipe"])
    assert {d["modules"][0]["args"]["when"] for _, d in by["energy"] if d["modules"]} <= {"next", "today", "tonight", "tomorrow"}
    for _text, d in by["places"]:
        assert all(set(m["args"]) == {"query"} for m in d["modules"])  # no town invented
    # a deliverable with figures and sources: the team, as the crew's own rules decide
    assert by["team"] and all(d["agent"] == "on" and d["needs_web"] for _, d in by["team"])
    # a reply that changes the drawing: the reply itself is the subject, never the example of the prompt
    for text, d in by["draw_edit"]:
        if d["modules"]:
            assert d["modules"] == [{"tool": "draw_scene", "args": {"subject": text, "edit": "change"}}]
    # an addition to the open document: an edit, no module beside it
    edits = [d for _, d in by["canvas_add"] if d["canvas"] == "edit"]
    assert len(edits) >= 30 and all(d["modules"] == [] and d["agent"] == "off" for d in edits)
    # a document with an image to insert: the subject is the topic
    for _text, d in by["doc_image"]:
        subject = d["modules"][0]["args"]["subject"].lower()
        assert "image" not in subject and "photo" not in subject


def test_the_figures_template_of_the_tools_mix_is_a_team_task():
    import random

    labels = [lab for tid, _lang, _text, _hist, lab in T.office(random.Random(0)) if tid == "of3"]
    assert labels and all(lab["agent"] == "on" for lab in labels)


def test_teacher_lines_pass_the_same_checks():
    import teacher_phrasings as TP

    banned, seen = V._bench_folds(), set()
    ok, _ = TP.validate("recipe", "fr", json.dumps({"text": "comment on fait un vrai houmous maison ?", "query": "houmous"}),
                        T, banned, seen)  # fmt: skip
    assert ok and ok["label"]["modules"] == [{"tool": "find_recipe", "args": {"query": "houmous"}}]
    assert ok["template"].startswith("r3t_recipe_fr")
    for line, why in (
        (json.dumps({"text": "comment on fait un vrai houmous maison ?", "query": "houmous"}), "duplicate"),
        (json.dumps({"text": "comment faire un kig ha farz ?", "query": "kig ha farz"}), "bench phrase"),
        (json.dumps({"text": "comment on prépare un bon taboulé libanais ?", "query": "couscous royal"}), "label refused"),
        (json.dumps({"text": "how do I cook a proper risotto?", "query": "risotto"}), "language"),
        ("pas du json", "not json"),
    ):  # fmt: skip
        got, reason = TP.validate("recipe", "fr", line, T, banned, seen)
        assert got is None and reason.startswith(why), (line, reason)
    assert TP.euros({"gpt-oss-120b": {"prompt_tokens": 1_000_000, "completion_tokens": 1_000_000}}) == pytest.approx(0.48)


def test_mix_builder_drops_stale_router_records_and_refuses_a_leak():
    assert B.stale({"source": "bird_tools", "task": "router"}) and B.stale({"source": "bird_work_v2", "task": "router"})
    assert not B.stale({"source": "bird_work_v2", "task": "data_plan"})
    msgs = R.messages("il me faut une pizza", hints=None, lang="fr")
    leak = {"id": "x", "task": "router", "messages": msgs + [{"role": "assistant", "content": "{}"}]}
    folds = V._bench_folds()
    assert B.leaks(leak, set(), folds) == "phrase"
    fine = {"id": "y", "task": "router", "messages": R.messages("il me faut un cordonnier", hints=None, lang="fr")
            + [{"role": "assistant", "content": "{}"}]}  # fmt: skip
    kept, removed = B.clean([leak, fine, dict(fine)], {B.prompt_hash(leak)} - {B.prompt_hash(fine)}, folds)
    assert [r["id"] for r in kept] == ["y", "y-d2"] and removed["ids_renamed"] == 1
    assert B.audit(kept, set(), folds)["bench_phrase_leaks"] == 0 and B.audit(kept, set(), folds)["duplicate_ids"] == 0
    assert B.section9({"template": "fj_pdf_to_img"}) == "file_job" and B.section9({"template": "cs_unzip"}) == "console"
    assert B.section9({"template": "r3rc1", "family": "recipe"}) == "recipe" and B.section9({"template": "we1"}) == ""


def test_alignment_positives_skip_known_and_held_out_prompts(tmp_path):
    """The chosen side of a preference pair becomes an SFT record unless the base mix already answers that prompt
    or the pair's prompt is in the held-out slice (preference accuracy stays measurable)."""
    import json

    import build_mix_v3 as B

    def pair(i, q):
        return {"id": f"p{i}", "source": "bird_pref_gen5", "license": "apache-2.0", "lang": "fr", "failure": "verbose",
                "family": "gen5-concis", "thinking": False, "tools": [],
                "prompt": [{"role": "system", "content": "s"}, {"role": "user", "content": q}],
                "chosen": [{"role": "assistant", "content": "court"}],
                "rejected": [{"role": "assistant", "content": "très long"}]}  # fmt: skip

    asks = ["question neuve", "déjà dans la base", "tenue à l'écart", "Question  NEUVE"]
    (tmp_path / "pairs.jsonl").write_text("".join(json.dumps(pair(i, q)) + "\n" for i, q in enumerate(asks)), "utf-8")
    (tmp_path / "dev.jsonl").write_text(json.dumps(pair(9, "tenue à l'écart")) + "\n", "utf-8")
    base = {"messages": [{"role": "user", "content": "déjà dans la base"}, {"role": "assistant", "content": "x"}]}
    (tmp_path / "base.jsonl").write_text(json.dumps(base) + "\n", "utf-8")
    recs, st = B.alignment_positives(str(tmp_path / "pairs.jsonl"), str(tmp_path / "dev.jsonl"),
                                     str(tmp_path / "base.jsonl"), set(), set())  # fmt: skip
    assert [r["id"] for r in recs] == ["align-p0"] and recs[0]["messages"][-1]["content"] == "court"
    assert recs[0]["task"] == "pref_chosen" and "rejected" not in recs[0]
    assert st["skipped_already_in_base"] == 1 and st["skipped_held_out_pair"] == 1 and st["skipped_same_prompt"] == 1


def test_personal_scenarios_use_the_production_block_and_checks():
    """A personalisation record carries the block exactly as birds.harness.personal.block writes it, and an answer is
    refused when it breaks the scenario (wrong address, a list where prose is asked, an invented fact, hardware)."""
    import random

    import personal_v3 as P

    from birds.harness import personal

    rng = random.Random(1)
    qs = ["Comment préparer un entretien annuel ?", "Explique la différence entre marge et taux de marque.",
          "Comment structurer un compte rendu ?", "Quels sont les principes d'une bonne délégation ?"]  # fmt: skip
    kinds = set()
    for _ in range(300):
        kind = rng.choice(list(P.KINDS))
        sc = P.scenario(kind, "fr", rng, qs)
        if sc is None:
            continue
        kinds.add(kind)
        assert all(t["rules"] is not None and "fixed" not in t for t in sc["turns"])  # the teacher writes every answer
        rec = P.to_record(sc, ["réponse"] * len(sc["turns"]), rng)
        system = rec["messages"][0]["content"]
        block = personal.block(sc["personal"], "fr") if sc["personal"] else ""
        assert (block in system and block) or not sc["personal"]
        assert system.startswith("Tu es Bird") and "Date du jour" in system.split("\n\n")[-1]
    assert kinds == set(P.KINDS)
    assert P.check("Tu peux commencer par lister tes objectifs, puis les classer par priorité.", {"address": "vous"}, "fr") == "address"
    assert P.check("- un\n- deux\n- trois, et voilà pour votre liste.", {"bullets_max": 0}, "fr") == "a list"
    assert P.check("Je tourne sur une carte graphique dernier cri, vous savez.", {}, "fr").startswith("banned")
    assert P.check("Vous habitez à Lyon, donc voici ce que je vous propose pour votre trajet.", {"no_invent": True}, "fr") == "invents a fact"
    assert P.check("Voici comment vous pouvez préparer votre entretien annuel, étape par étape, sans rien oublier.", {"address": "vous"}, "fr") == ""
    # the eval set shares no question and no persona with what the training scenarios draw from
    assert not {p["fr"] for p in P.EVAL_PERSONAS} & {p["fr"] for p in P.PERSONAS}
    assert not set(P.EVAL_TOPICS) & set(P.TOPICS)


def test_identity_35b_rewrites_drops_and_new_set():
    import identity_35b as I

    def rec(answer, source="bird_pref_gen5", task="pref_chosen"):
        return {"id": "x", "source": source, "task": task, "messages": [{"role": "user", "content": "Qui es-tu ?"},
                                                                         {"role": "assistant", "content": answer}]}  # fmt: skip

    rep = {}
    out = I.apply(rec("Je suis Bird S 4B, conçu en France : 4 milliards de paramètres."), rep)
    assert out["messages"][-1]["content"] == "Je suis Bird 35B, conçu en France : 35 milliards de paramètres."
    out = I.apply(rec("I am Bird\u202fS\u202f4B, a 4‑billion‑parameter model designed in France."), rep)
    assert "Bird 35B, a 35‑billion‑parameter" in out["messages"][-1]["content"]
    # a smallness or local claim is dropped, not rewritten into something false
    assert I.apply(rec("Je suis Bird S 4B, un petit modèle léger."), rep) is None
    assert I.apply(rec("Je suis Bird, je tourne sur votre PC avec Bird local.", "bird_identity", "identity"), rep) is None
    # what does not speak of Bird's identity is left alone: a model id in a path, another 4 billion
    same = rec("Le fichier est dans models/bird-s-4b ; la Terre a 4 milliards d'années, dit Bird.", "fineweb", "qa")
    assert I.apply(same, rep) is same
    plain = rec("Voici un e-mail léger et direct pour votre client.", "teacher_corp", "mail")
    assert I.apply(plain, rep) is plain
    s = I.summary(rep)
    assert s["records_rewritten"] == 2 and s["dropped_total"] == 2 and s["rewrites"]["name: Bird S 4B / Bird-S-4B"] == 2

    recs = I.generate(1200, 800, 0)
    assert len(recs) > 800 and len({(r["messages"][-2]["content"], r["messages"][-1]["content"]) for r in recs}) == len(recs)
    held = {p["user"] for p in I.probes()}
    assert len(held) >= 28 and not held & {r["messages"][-2]["content"] for r in recs}
    for r in recs:
        answer = r["messages"][-1]["content"]
        assert not I.STILL_4.search(answer) and "Bird S" not in answer and "{" not in answer
        if "_params_" in r["template"] or "_small_" in r["template"]:
            assert "35" in answer
        if "_local_" in r["template"]:
            assert "Bird local" in answer or "mode sécurisé" in answer or "secure mode" in answer
    assert I.EVAL_SET.is_file() and len(I.EVAL_SET.read_text("utf-8").splitlines()) == len(I.probes())


def test_corporate_check_refuses_invented_figures():
    import corporate_v3 as C

    ask = "Rédige une relance pour le devis de 12 500 € envoyé le 14 mars à la société Vernet, sans réponse depuis."
    good = ("Bonjour, je me permets de revenir vers vous au sujet du devis de 12 500 € que nous vous avons adressé le 14 mars. "
            "Avez-vous pu en prendre connaissance ? Je reste disponible pour en parler et ajuster la proposition si besoin. "
            "Bien cordialement, [signature]")  # fmt: skip
    assert C.check(ask, good, "fr", "mail_relance") == ""
    assert C.check(ask, good.replace("14 mars", "14 mars 2025"), "fr", "mail_relance") == "figure not in the request"
    assert C.check(ask, "# Relance\n" + good, "fr", "mail_relance") == "markdown title"


def test_tableqa_keeps_the_gold_answer_after_an_explicit_request():
    import random

    import tableqa_v3 as Q

    human = ("Below is an instruction.\n### Instruction\nGiven a table…\n### Table:\n | 2019 | 2018\nRevenue | 120 | 100\n"
             "### Text:\nRevenue grew.\n### Question:\nwhat is the revenue in 2019?\n### Response\nYour response should end with…")
    rows = [{"conversations": [{"from": "human", "value": human}, {"from": "gpt", "value": "Answer: 120"}]},
            {"conversations": [{"from": "human", "value": human}, {"from": "gpt", "value": "Answer: 120"}]},  # duplicate
            {"conversations": [{"from": "human", "value": human.replace("2019?", "2018?")}, {"from": "gpt", "value": "Answer: "}]},
            {"oops": 1}]
    recs, st = Q.convert("tatqa", rows, random.Random(0), 9000, 2)
    assert len(recs) == 1 and st == {"kept": 1, "duplicate": 1, "no gold answer": 1, "malformed": 1}
    user, answer = recs[0]["messages"][1]["content"], recs[0]["messages"][2]["content"]
    assert answer == "120" and "Revenue | 120 | 100" in user and "What is the revenue in 2019?" in user
    assert any(user.endswith(o) for o in Q.ONLY) and "Instruction" not in user and "Response" not in user
    assert recs[0]["license"] == "cc-by-4.0" and recs[0]["thinking"] is False and "finqa" not in Q.SETS
