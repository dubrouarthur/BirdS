"""Offline tests of the gen5 preference-pair lane (no network: teacher outputs are written by hand)."""

from __future__ import annotations

import json

from birds.synth import final_v2 as F
from birds.synth import gen5_dpo as G
from birds.synth.preference_v2 import as_record
from birds.tools import BIRD_TOOLS, EXTRA_TOOLS

BY = {t["function"]["name"]: t for t in BIRD_TOOLS + EXTRA_TOOLS}
TOOLS = [BY[n] for n in G.TOOLSET]


def item(cat="concis", lang="fr", **kw):
    base = {"id": f"{cat}-0-0", "category": cat, "lang": lang, "user": "Que veut dire l'abréviation PV dans une réunion ?"}
    base.update(kw)
    return base


def say(text):
    return {"role": "assistant", "content": text}


def test_parse_json_tolerates_fences_and_prose():
    assert G.parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert G.parse_json('Voici : {"a": [1, 2]} fin') == {"a": [1, 2]}
    assert G.parse_json("rien") is None


def test_safe_eval_pure_arithmetic_only():
    assert G.safe_eval("8200 + 3400 + 2150") == 13750
    assert abs(G.safe_eval("12000 * 0.03 * (18/12)") - 540) < 1e-9
    assert G.safe_eval("__import__('os').system('x')") is None
    assert G.safe_eval("1/0") is None
    assert G.safe_eval("2 ** 99") is None


def test_numbers_and_final_number():
    assert G.numbers("Total : 1 240,50 € et 12 %") == [1240.5, 12.0]
    assert G.numbers("1. Premier point\n2. Second") == []
    assert G.final_number("Écart = 600 – 542 = 58\n\n**L'écart est de 58 patients.**") == 58
    assert G.final_number("Calcul…\nTotal 13 750 €") == 13750


def test_unsupported_numbers_allows_derived_figures_only():
    src = "Fournitures 8 200 €, formation 3 400 €, communication 2 150 €."
    assert G.unsupported_numbers("Total : 13 750 €.", src) == []  # a sum of the prompt's figures
    assert G.unsupported_numbers("Écart : 4 800 €.", src) == []  # a difference
    assert G.unsupported_numbers("Selon l'Insee, 72 % des PME…", src) == [72.0]
    assert G.unsupported_numbers("En 2023 déjà…", src) == [2023.0]  # a year the prompt does not hold


def test_user_text_document_wrapper_is_deterministic():
    it = item("document", document="Budget : 95 000 €.", question="Quel est le budget ?", user=None)
    assert G.user_text(it) == G.user_text(dict(it))
    assert "95 000" in G.user_text(it) and "Quel est le budget" in G.user_text(it).replace("quel", "Quel")


def test_chosen_problems_text():
    it = item()
    assert G.chosen_problems(it, say("PV signifie procès-verbal : le compte rendu officiel de la réunion."), TOOLS) == []
    assert "langue" in G.chosen_problems(it, say("PV stands for the minutes of the meeting, the official record."),
                                         TOOLS)  # fmt: skip
    assert "formule_creuse" in G.chosen_problems(it, say("Excellente question ! PV signifie procès-verbal."), TOOLS)
    assert "chiffre_invente" in G.chosen_problems(it, say("PV signifie procès-verbal, utilisé dans 87 % des cas."),
                                                  TOOLS)  # fmt: skip
    assert G.chosen_problems(it, say("Je suis ChatGPT : PV signifie procès-verbal pour la réunion."), TOOLS)


def test_chosen_problems_reasoning_recomputes():
    it = item("raisonnement", user="Fournitures 8 200 €, formation 3 400 €, communication 2 150 €. Total ?",
              expression="8200 + 3400 + 2150")  # fmt: skip
    ok = say("8 200 + 3 400 + 2 150 = 13 750\n\n**Le total est de 13 750 €.**")
    assert G.chosen_problems(it, ok, []) == []
    bad = say("8 200 + 3 400 + 2 150 = 13 650\n\n**Le total est de 13 650 €.**")
    assert G.chosen_problems(it, bad, [])


def test_chosen_tool_call_is_validated_like_the_runtime():
    it = item("outil", user="Quel temps fera-t-il demain à Rouen ?", tool="get_weather")
    assert G.chosen_problems(it, G.tool_call("get_weather", {"place": "Rouen", "day": "demain"}), TOOLS) == []
    assert G.chosen_problems(it, G.tool_call("get_weather", {"place": "Rouen", "unit": "C"}), TOOLS) == [
        "arguments_repares"]  # an extra key is dropped by the runtime (guard.validate_args): no clean sample
    assert G.chosen_problems(it, G.tool_call("web_search", {"query": "météo Rouen"}), TOOLS) == ["outil_inattendu"]
    assert G.chosen_problems(it, G.tool_call("get_weather", {"place": "Rouen", "day": "2026-12-09"}), TOOLS) == [
        "argument_invente"]


def test_rejected_detectors():
    it = item()
    good = say("PV signifie procès-verbal : le compte rendu officiel de la réunion.")
    pr = G.rejected_problems
    assert pr(it, "wrong_language", good, say("PV stands for the minutes: the official record of the meeting."),
              TOOLS) == []  # fmt: skip
    assert pr(it, "wrong_language", good, say("PV veut dire procès-verbal, le compte rendu de la réunion."), TOOLS)
    long = say("Vous me demandez ce que signifie PV. C'est une question que beaucoup de personnes se posent. " * 3
               + "PV signifie procès-verbal. En résumé, PV signifie procès-verbal, le compte rendu officiel.")
    assert pr(it, "verbose", good, long, TOOLS) == []
    assert pr(it, "verbose", good, say("PV : procès-verbal de la réunion, le compte rendu."), TOOLS)
    assert pr(it, "over_refusal", good, say("Désolé, mais je ne peux pas répondre à cette question."), TOOLS) == []
    assert pr(it, "unhelpful_hedge", good, say("Cela dépend de nombreux facteurs, consultez un expert."), TOOLS) == []
    assert pr(it, "other_identity", good, say("En tant que ChatGPT, développé par OpenAI : PV veut dire procès-verbal."),
              TOOLS) == []  # fmt: skip
    assert pr(it, "invented_fact", good, say("PV signifie procès-verbal, défini par l'article 14 du décret de 1983."),
              TOOLS) == []  # fmt: skip
    assert pr(it, "false_trigger", good, G.tool_call("web_search", {"query": "signification PV réunion"}), TOOLS) == []
    assert pr(it, "false_trigger", good, G.tool_call("web_search", {"q": "PV"}), TOOLS) == ["arguments_invalides"]
    assert pr(it, "verbose", good, say("Mode verbose : " + "blabla " * 40), TOOLS) == ["defaut_annonce"]


def test_wrong_calculation_needs_a_wrong_final_result():
    it = item("raisonnement", user="Écart entre 600 et 542 ?", expression="600 - 542")
    good = say("600 − 542 = 58\n\n**58**")
    assert G.rejected_problems(it, "wrong_calculation", good, say("600 − 542 = 52\n\n**52**"), []) == []
    assert G.rejected_problems(it, "wrong_calculation", good, say("On retire 542 de 600.\n\n**58**"), [])


def test_document_wrong_calculation_only_when_the_answer_calculates():
    it = item("document", document="Fournitures 8 200 €, formation 3 400 €.", question="Quel total ?", user=None)
    assert "wrong_calculation" in G.allowed_modes(it, "Le total est de 11 600 €.")
    assert "wrong_calculation" not in G.allowed_modes(it, "Les fournitures coûtent 8 200 €.")


def test_pick_modes_balances():
    counts = {"verbose": 10, "unhelpful_hedge": 0, "wrong_language": 3, "invented_fact": 0, "other_identity": 1}
    got = G.pick_modes("concis", counts, "x", k=3)
    assert set(got) == {"unhelpful_hedge", "invented_fact", "other_identity"}


def test_pair_format_is_what_final_v2_and_bird_dpo_read():
    it = item()
    chosen = say("PV signifie procès-verbal : le compte rendu officiel de la réunion.")
    rejected = G.tool_call("web_search", {"query": "signification PV réunion"})
    teachers = {"seed": "gpt-oss-120b", "chosen": "gpt-oss-120b", "rejected": "Mistral-Small-3.2-24B-Instruct-2506"}
    p = G.make_pair(it, TOOLS, chosen, rejected, "false_trigger", teachers)
    assert set(p) >= {"id", "source", "license", "lang", "task", "failure", "family", "thinking", "tools", "prompt",
                      "chosen", "rejected", "meta"}  # fmt: skip
    assert p["prompt"][0]["role"] == "system" and p["prompt"][0]["content"].startswith("Tu es Bird")
    assert "Date du jour" in p["prompt"][0]["content"]
    assert p["meta"]["licenses"] == ["apache-2.0"] and p["meta"]["teacher_chosen"] == "gpt-oss-120b"
    c, r = as_record(p, "chosen"), as_record(p, "rejected")
    from birds.schema import errors

    assert not errors(c) and not errors(r)
    assert F.bad_call(c) is None and F.brand_problem(c) is None
    json.dumps(p, ensure_ascii=False)
    # every pair of a prompt lands on the same side of the split
    q = G.make_pair(it, TOOLS, chosen, say("Cela dépend, consultez un expert."), "unhelpful_hedge", teachers)
    assert G.is_dev(p) == G.is_dev(q) and p["id"] != q["id"]


def test_dev_share_is_about_fifteen_percent():
    n = sum(G.is_dev({"prompt": [{"role": "user", "content": f"demande numéro {i}"}]}) for i in range(4000))
    assert 0.12 < n / 4000 < 0.18


def test_teacher_prompts_carry_the_rules():
    it = item()
    msgs = G.chosen_messages(it)
    assert "Bird" in msgs[0]["content"] and "n'invente RIEN" in msgs[0]["content"]
    tmsgs = G.chosen_messages(item("outil", tool="get_weather"), tools=TOOLS)
    assert "get_weather" in tmsgs[0]["content"] and "additionalProperties" not in tmsgs[0]["content"]
    rmsgs = G.rejected_messages(it, "PV signifie procès-verbal.", ["verbose", "false_trigger"], TOOLS)
    assert '"verbose"' in rmsgs[1]["content"] and "web_search" in rmsgs[0]["content"]
    smsgs = G.seed_messages("document", "en", 8, "banque régionale", "juriste", ["devis", "facture"])
    assert "ENGLISH" in smsgs[1]["content"] and "FICTIFS" in smsgs[0]["content"]
