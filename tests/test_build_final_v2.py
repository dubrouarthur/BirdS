"""scripts/build_final_v2.py and birds/synth/final_v2.py: conversion of the teacher examples, one common format,
identity and brand rules, contamination, encodability, deduplication across sources, eval split, DPO, manifest."""

from __future__ import annotations

import json
import re
import sys
from datetime import date, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_final_v2 as B  # noqa: E402

from birds.harness.template import TemplateTokenizer  # noqa: E402
from birds.schema import errors  # noqa: E402
from birds.sources.identity import DEFAULT_SYSTEM  # noqa: E402
from birds.synth import contam_gate  # noqa: E402
from birds.synth import final_v2 as F  # noqa: E402
from birds.synth import preference_v2 as P  # noqa: E402


class FakeTok(TemplateTokenizer):
    """The real chat template, a word-level tokenizer with offsets (no tokenizer.json needed)."""

    _RX = re.compile(r"<\|[^|]+\|>|\s*[^\s<]+\s*|\s+|<")

    def __init__(self, path: str = ""):
        super().__init__()

    def __call__(self, text, add_special_tokens=False, return_offsets_mapping=True):
        spans = [(m.start(), m.end()) for m in self._RX.finditer(text)]
        return {"input_ids": [hash(text[a:b]) % 50000 for a, b in spans], "offset_mapping": spans}


TOOLS = [{"type": "function", "function": {"name": "get_weather", "description": "Weather of a town.",
                                           "parameters": {"type": "object", "properties": {"city": {"type": "string"}},
                                                          "required": ["city"]}}}]  # fmt: skip


def sys_fr():
    return {"role": "system", "content": DEFAULT_SYSTEM["fr"] + "\n\nDate du jour : lundi 4 mai 2026 (Europe/Paris)."}


def rec(i, source, user, answer, lang="fr", **kw):
    r = {"id": f"{source}-{i}", "source": source, "license": "apache-2.0", "lang": lang, "task": kw.pop("task", "t"),
         "thinking": False, "messages": [{"role": "user", "content": user}, {"role": "assistant", "content": answer}]}  # fmt: skip
    r.update(kw)
    return r


def qa(user, answer, reasoning, teacher="openai/gpt-oss-120b", source="teacher_corp"):
    return {"messages": [{"role": "user", "content": user},
                         {"role": "assistant", "content": answer, "reasoning_content": reasoning}],
            "source": source, "meta": {"secteur": "chimie", "role": "acheteuse", "tache": "t", "teacher": teacher,
                                       "provider": "hf"}}  # fmt: skip


def write(path: Path, rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), "utf-8")


BENCH_Q = "Quelle est la capitale administrative de la Mongolie intérieure selon le banc de test ?"


@pytest.fixture
def scratch(tmp_path, monkeypatch):
    s = tmp_path / "s"
    tool_call = {"role": "assistant", "content": "", "tool_calls": [
        {"type": "function", "function": {"name": "get_weather", "arguments": {"city": "Lyon"}}}]}  # fmt: skip
    mix = [
        {**rec(0, "bird_tools_v2", "Quel temps fait-il à Lyon ?", "", meta={"sub": "call"}, tools=TOOLS),
         "messages": [sys_fr(), {"role": "user", "content": "Quel temps fait-il à Lyon ?"}, tool_call]},
        rec(1, "bird_work_v2", "Résume ce compte rendu en trois points.", "1. Budget validé. 2. Recrutement. 3. Date.",
            meta={"sub": "edit_intent"}),
        rec(2, "smol_rewrite", "Rewrite this sentence formally: hey there.", "Good afternoon."),  # v1 recall: dropped
        rec(3, "bird_tools_v2", "Fais un appel invalide.", "", meta={"sub": "call"}, tools=TOOLS,
            messages=[{"role": "user", "content": "Fais un appel invalide."}, {"role": "assistant", "content": "",
                      "tool_calls": [{"type": "function", "function": {"name": "get_weather",
                                                                       "arguments": {"town": 3}}}]}]),
    ]  # fmt: skip
    write(s / "mix_v2" / "train.jsonl", mix)
    write(s / "mix_v2" / "eval.jsonl", [rec(9, "bird_work_v2", "Classe ces notes par thème.", "Thème A : x.",
                                            meta={"sub": "edit_intent"})])  # fmt: skip
    write(s / "qa" / "clean.jsonl", [
        qa("Rédige un courrier de relance pour une facture impayée de 45 jours.", "Madame, Monsieur, ...",
           "Il faut d'abord rappeler la facture, puis le délai, et enfin proposer une solution."),
        qa("Combien font 12 % de 250 euros ?", "12 % de 250 € font 30 €.",
           "On calcule 250 fois 0,12, ce qui donne 30, donc la réponse est 30 euros.",
           teacher="DeepSeek-V4.1-Flash-1017", source="teacher_think"),
        qa("Explique la TVA intracommunautaire.", "La TVA intracommunautaire ...",
           "The user asks about the intra-community VAT, so I should explain the reverse charge and the rules.",
           source="teacher_think"),  # English reasoning on a French example: dropped
        qa("Présente-toi.", "Je suis Qwen, un modèle d'Alibaba.", "Je dois me présenter correctement ici."),  # brand
    ])  # fmt: skip
    write(s / "corporate_v2" / "train.jsonl", [
        {**rec(0, "bird_corporate_v2", "Écris un mail au fournisseur pour décaler la livraison.", "Bonjour, ...",
               task="corporate_mail"), "messages": [sys_fr(), {"role": "user", "content":
                "Écris un mail au fournisseur pour décaler la livraison."}, {"role": "assistant",
                                                                             "content": "Bonjour, ..."}]}])  # fmt: skip
    pairs, _ = P.generate(120, seed=3)
    write(s / "pref3" / "pairs_train.jsonl", pairs[:6])
    write(s / "pref3" / "pairs_dev.jsonl", pairs[6:8])
    sft = [P.as_record(p, "chosen") for p in pairs[:6]]
    write(s / "pref3" / "sft_chosen.jsonl", sft + [P.as_record(pairs[6], "chosen")])  # a dev prompt: dropped
    write(s / "data-v2" / "existing" / "train.jsonl", [
        rec(0, "smol_rewrite", "Rewrite formally: the meeting got moved.", "The meeting has been rescheduled.", "en"),
        rec(1, "smol_summarize", "Résume ce compte rendu en trois points !", "1. Budget validé. 2. Recrutement. 3. Date."),
        rec(2, "smol_rewrite", BENCH_Q, "Hohhot.", "fr"),  # copies a bench item: contamination
        rec(3, "nemotron_agentic", "Book a table.", "Done.", "en"),  # licence under review: excluded
    ])  # fmt: skip
    write(s / "data-v2" / "open_more" / "euromultisynth_fr" / "part-00000.jsonl", [
        rec(0, "euromultisynth_fr", "Rédige une note de service sur le télétravail.", "Note de service : ...",
            task="work_office"),
        rec(1, "euromultisynth_fr", "Écris un rapport complet.", "mot " * 9000, task="work_office"),  # too long
    ])  # fmt: skip
    write(s / "data-v2" / "open_more" / "oasst2" / "part-00000.jsonl",
          [rec(i, "oasst2", f"Question générale numéro {i} sur la cuisine française ?", f"Réponse {i}.") for i in range(30)])
    write(s / "bench.jsonl", [{"id": "b1", "messages": [{"role": "user", "content": BENCH_Q}]}])
    (s / "tok.json").write_text("{}", "utf-8")
    monkeypatch.setattr(F, "QwenTok", FakeTok)
    build_index = contam_gate.build_index
    monkeypatch.setattr(contam_gate, "build_index", lambda extra=(): build_index(globs=(), extra=extra))
    return s


def run(s: Path, out: Path):
    return B.main(["--scratch", str(s), "--out", str(out), "--tokenizer", str(s / "tok.json"), "--bench",
                   str(s / "bench.jsonl"), "--max-len", "8000", "--dpo-max-len", "8000", "--workers", "2"])  # fmt: skip


def read(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text("utf-8").splitlines() if x.strip()]


def test_build_end_to_end(scratch, tmp_path):
    out = tmp_path / "out"
    assert run(scratch, out) == 0
    train, ev = read(out / "sft" / "train.jsonl"), read(out / "sft" / "eval.jsonl")
    m = json.loads((out / "manifest.json").read_text("utf-8"))
    for r in train + ev:  # one common format, valid, tagged
        assert not errors(r), (r["id"], errors(r))
        assert r["block"] in F.BLOCKS and r["group"] in F.PLAN
    assert len({r["id"] for r in train + ev}) == len(train) + len(ev)
    srcs = {r["source"] for r in train}
    assert "teacher_corp" in srcs and "teacher_think" in srcs and "bird_corporate_v2" in srcs
    assert "nemotron_agentic" not in srcs  # excluded licence
    assert not any(r["source"] == "smol_rewrite" and r["id"].startswith("smol_rewrite-2") for r in train)  # mix recall
    # teacher conversion: Bird system prompt in the user's language + date line; licence of the teacher; reasoning
    t = next(r for r in train + ev if r["source"] == "teacher_think")
    assert t["messages"][0]["content"].startswith(DEFAULT_SYSTEM["fr"])
    assert re.search(r"\n\nDate du jour : \w+ \d+ \w+ 20\d\d \(Europe/Paris\)\.$", t["messages"][0]["content"])
    assert t["license"] == "mit" and t["thinking"] and t["messages"][-1]["reasoning_content"]
    rej = m["rejections"]["total"]
    for reason in ("reflexion_en_anglais", "nom_modele_base", "contamination_exact", "trop_long", "appel_invalide",
                   "doublon", "invite_du_dev_dpo"):  # fmt: skip
        assert rej.get(reason), (reason, rej)
    # eval held out: the mix_v2 eval record, never a train prompt
    assert any(r["source"] == "bird_work_v2" and "Classe ces notes" in r["messages"][-2]["content"] for r in ev)
    tr_users = {F.keys(r)[1] for r in train}
    assert not any(F.keys(r)[1] in tr_users for r in ev)
    # DPO: pairs kept as they are
    assert len(read(out / "dpo" / "pairs_train.jsonl")) == 6 and len(read(out / "dpo" / "pairs_dev.jsonl")) == 2
    # manifest: counts and hashes match the files
    assert m["totals"]["records"] == len(train) and m["eval"]["records"] == len(ev)
    assert m["files"]["sft/train.jsonl"]["lines"] == len(train)
    assert sum(b["records"] for b in m["blocks"].values()) == len(train)
    assert m["totals"]["tokens"] > 0 and m["max_len"] == 8000
    readme = (out / "README.md").read_text("utf-8")
    assert "jeu d'entraînement final" in readme and "bird_job.py train" in readme


def test_build_is_deterministic(scratch, tmp_path):
    run(scratch, tmp_path / "a")
    run(scratch, tmp_path / "b")
    a = json.loads((tmp_path / "a" / "manifest.json").read_text("utf-8"))["files"]
    b = json.loads((tmp_path / "b" / "manifest.json").read_text("utf-8"))["files"]
    assert a == b


def test_convert_qa_and_licences():
    r = F.convert_qa(qa("Comment calculer une marge brute ?", "Marge = CA - coût.", "On soustrait le coût au CA.",
                        teacher="Qwen3.8-27B"))  # fmt: skip
    assert not errors(r) and r["license"] == "apache-2.0" and r["lang"] == "fr" and r["thinking"]
    assert r["meta"]["teacher"] == "Qwen3.8-27B" and r["id"].startswith("teacher_corp-")
    assert F.teacher_name({"teacher": "DeepSeek-V4.1-Flash-1017"}) == "DeepSeek-V4.1-Flash"
    assert F.convert_qa(qa("Question ?", "Réponse.", "Je réfléchis.", teacher="openai/gpt-oss-120b"))["id"] == \
        F.convert_qa(qa("Question ?", "Réponse.", "Je réfléchis.", teacher="openai/gpt-oss-120b"))["id"]
    with pytest.raises(ValueError):
        F.convert_qa(qa("Question ?", "Réponse.", "x", teacher="some-closed-model"))


def test_date_line_matches_the_harness():
    from birds.synth.tools_v2 import date_line

    for lang in ("fr", "en"):
        d = date(2026, 12, 3)
        assert F.date_line(lang, d) == date_line(lang, datetime(2026, 12, 3))


def test_brand_rules():
    bird = {"source": "bird_x", "messages": [sys_fr(), {"role": "user", "content": "Qui es-tu ?"},
                                             {"role": "assistant", "content": "Je suis Bird, conçu en France."}]}  # fmt: skip
    assert F.brand_problem(bird) is None
    other = {"source": "oasst2", "messages": [{"role": "user", "content": "Who are you?"},
                                              {"role": "assistant", "content": "I am ChatGPT, made by OpenAI."}]}  # fmt: skip
    assert F.brand_problem(other) == "autre_identite"
    base = {"source": "oasst2", "messages": [{"role": "user", "content": "Hello"},
                                             {"role": "assistant", "content": "Hi, Qwen here."}]}  # fmt: skip
    assert F.brand_problem(base) == "nom_modele_base"
    asked = {"source": "oasst2", "messages": [{"role": "user", "content": "Compare Qwen and Llama licences."},
                                              {"role": "assistant", "content": "Qwen uses ..."}]}  # fmt: skip
    assert F.brand_problem(asked) is None  # the user wrote the name


def test_encode_check_lengths_and_keys():
    tok = FakeTok()
    r = rec(0, "x", "Bonjour", "Bonjour, que puis-je faire ?")
    why, st = F.encode_check(tok, r, 600)
    assert why is None and st["examples"] == 1 and 0 < st["labels"] < st["tokens"] == st["longest"]
    assert F.encode_check(tok, r, st["longest"] - 1)[0] == "trop_long"
    a, b = rec(0, "x", "Résume : le texte.", "Ok."), rec(1, "y", "résume le texte", "Ok.")
    assert F.keys(a) == F.keys(b)  # normalized first user turn + answer
    assert F.in_eval(F.keys(a)[1]) == F.in_eval(F.keys(b)[1])


def test_quality_problems():
    pt = rec(0, "smoltalk2_aya_fr", "Qual cor absorve todas as outras?", "A cor que absorve todas as outras é o preto, "
             "porque ela não reflete a luz.", "en")  # fmt: skip
    assert F.quality_problem(pt, "om:smoltalk2_aya_fr") == "langue_incoherente"
    ok = rec(1, "oasst2", "How do I boil an egg?", "Put the egg in boiling water for nine minutes, then cool it.", "en")
    assert F.quality_problem(ok, "om:oasst2") is None
    hint = rec(2, "openthoughts_agent", "## Hints from prior attempts\n\n1) check node", "Done.", "en")
    assert F.quality_problem(hint, "om:openthoughts_agent") == "indices_de_tentatives"


def test_trace_language():
    def think(rc):
        r = rec(0, "x", "Peux-tu résumer ce mail ?", "Voici le résumé.")
        r["thinking"] = True
        r["messages"][-1]["reasoning_content"] = rc
        return r

    en = think('We need answer in French. User: "Peux-tu me préparer un e-mail pour la direction ?" so I write it.')
    assert F.trace_lang_problem(en) == "reflexion_en_anglais"  # the quoted French request does not count
    assert F.trace_lang_problem(think("Il faut d'abord relire le mail, puis en tirer les trois points clés.")) is None
    mail = think("We need answer in French likely. User asks us to write a reply to this email; we should keep the tone "
                 "formal, thank them for the documents and then confirm the meeting with the whole team next week. "
                 "Let's draft the answer now. " + "Bonjour, je vous remercie pour le dossier et la "
                 "réunion de la semaine, nous avons bien reçu les pièces et nous revenons vers vous. " * 3)
    assert F.trace_lang_problem(mail) == "reflexion_en_anglais"  # an English trace that pastes the French mail
    stripped = F.strip_english_trace(en)
    assert not stripped["thinking"] and "reasoning_content" not in stripped["messages"][-1] and not errors(stripped)


def test_groups_cover_the_plan():
    assert F.group_of("mix", {"source": "bird_tools_v2", "meta": {"sub": "loop"}}) == "mix:tools_v2:loop"
    assert F.group_of("mix", {"source": "nemotron_fr"}) == "mix:recall_v1"  # replaced by existing
    assert "mix:recall_v1" in F.EXCLUDED
    assert F.group_of("om", {"source": "nemotron_if_chat", "thinking": True}) == "om:nemotron_if_chat:think"
    assert set(F.EXCLUDED).isdisjoint(F.PLAN)
    assert {b for b, _ in F.PLAN.values()} == set(F.BLOCKS)
