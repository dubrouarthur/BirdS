"""A refusal, a plan and a tool receipt are not written deliverables. Offline, FR and EN."""

import pytest

from birds.harness import Agent, Config, FakeClient, plan
from birds.harness.agent import Hooks, Step
from tests.scenarios.model import Tok

ASK = {
    "fr": "Compare Paris et Lyon et résume les points clés.",
    "en": "Compare Paris and Lyon and summarize the key points.",
}


@pytest.mark.parametrize("lang,text,complete", [
    ("fr", "Je ne peux pas.", set()),
    ("fr", "Désolé, je ne peux pas comparer ces villes ni résumer leurs différences.", set()),
    ("fr", "Il me manque les chiffres. Pouvez-vous les préciser ?", set()),
    ("fr", "Voici la comparaison et le résumé.", set()),
    ("fr", "Je vais comparer puis résumer les deux.", set()),
    ("fr", "Bien sûr, je vais comparer les deux. Merci pour votre patience.", set()),
    ("fr", "**En résumé :** je vais comparer les deux.", set()),
    ("fr", "Pas de données pour comparer les deux. À bientôt !", set()),
    ("fr", "Je ne peux pas. N’hésitez pas à m’envoyer les deux documents.", set()),
    ("fr", "« Paris est plus chère que Lyon.\nEn bref, choisissez Lyon. »", set()),
    ("fr", "Paris est plus chère que Lyon. Bonne journée !", {"compare"}),
    ("fr", "« Paris » coûte plus cher que « Lyon ». En bref, choisissez « Lyon ».", {"compare", "summary"}),
    ("fr", "En bref, « A » > « B ».", {"compare", "summary"}),
    ("fr", "| Ville | Coût |\n|---|---|\n|Paris| |\n|Lyon|—|", set()),
    ("fr", ASK["fr"], set()),
    ("fr", "Je ne peux pas. Merci de préciser les données.", set()),
    ("fr", "Comparaison : Paris est plus chère que Lyon. Résumé : Lyon coûte moins.", {"compare", "summary"}),
    ("fr", "Le résumé et la comparaison sont prêts.", set()),
    ("fr", "Paris est plus chère que Lyon.", {"compare"}),
    ("fr", "Paris est plus chère que Lyon. Je ne peux pas résumer le reste.", {"compare"}),
    ("fr", "Je ne peux pas les comparer. En bref, Paris est la capitale de la France.", {"summary"}),
    ("fr", "Paris est plus chère que Lyon. En bref, Lyon a l’avantage sur le budget.", {"compare", "summary"}),
    ("fr", "En bref, Paris est plus chère que Lyon.", {"compare", "summary"}),
    ("fr", "Je ne peux pas envoyer le fichier, mais en bref, Paris coûte plus cher que Lyon.", {"compare", "summary"}),
    ("en", "I can't.", set()),
    ("en", "I can’t compare Paris and Lyon, sorry.", set()),
    ("en", "I’m unable to summarise either report.", set()),
    ("en", "Sure!", set()),
    ("en", "I will compare and summarize the two cities.", set()),
    ("en", "Of course, I will compare both cities. Thanks for your patience.", set()),
    ("en", "In short, I’ll compare both cities.", set()),
    ("en", "To summarize: I can compare both cities.", set()),
    ("en", "No data to compare both cities.", set()),
    ("en", "I don’t know. Kind regards.", set()),
    ("en", "I don’t have the figures for both cities. Feel free to share them.", set()),
    ("en", "You wrote: “Paris is larger than Lyon. In short, choose Lyon.”", set()),
    ("en", "You asked: 'Paris is larger than Lyon. In short, choose Lyon.'", set()),
    ("en", "I can’t. `Paris is larger than Lyon. In short, choose Lyon.`", set()),
    ("en", "Paris is larger than Lyon. Have a nice day!", {"compare"}),
    ("en", "I cannot help. In short, choose Lyon. Let me know if you want both.", {"summary"}),
    ("en", "Sure, in short, \"Paris\" is larger than \"Lyon\".", {"compare", "summary"}),
    ("en", "Paris is larger than Lyon. I cannot summarise the document.", {"compare"}),
    ("en", "I cannot compare these cities. Summary: Paris is the capital of France.", {"summary"}),
    ("en", "Paris is more expensive than Lyon. In short, choose Lyon to save money.", {"compare", "summary"}),
    ("en", "| City | Cost |\n|---|---|\n|Paris|120|\n|Lyon|85|", {"compare"}),
    ("en", "| City |\n|---|\n|Paris|\n|Lyon|", set()),
    ("en", "## Comparison of both cities\n## Summary", set()),
    ("en", "~~~\nParis is larger than Lyon.\n~~~", set()),
    ("en", "```text\nParis is larger than Lyon.\n```", set()),
])
def test_text_evidence_is_per_item_and_rechecked_after_replacement(lang, text, complete):
    items = plan.extract(ASK[lang], lang)
    assert [i.kind for i in items] == ["compare", "summary"]
    final = plan.to_dict(plan.status(items, [], text, set()), lang, final=True)
    assert {s["kind"] for s in final["items"] if s["status"] == "done"} == complete
    assert final["done"] == len(complete)
    assert final.get("missing", []) == [i.label for i in items if i.kind not in complete]
    assert bool(final.get("partial")) == (len(complete) != 2)
    before = plan.to_dict(plan.status(items, [], "In short, A is larger than B.", set()), lang, final=True)
    empty = plan.to_dict(plan.status(items, [], "", set()), lang, final=True)
    assert plan.settle(before, text) == plan.settle(empty, text) == final
    assert before["done"] == 2 and empty["done"] == 0


@pytest.mark.parametrize("lang,text", [
    ("fr", "Je ne peux pas."),
    ("en", "I can't."),
    ("fr", "En résumé, je vais comparer les deux."),
    ("en", "I cannot help. Feel free to ask about both cities."),
])
def test_no_false_success_event_or_extra_retry_on_refusal(tmp_path, lang, text):
    events = []
    client = FakeClient([text, "never"])
    agent = Agent(client, Tok(), Config(workspace=tmp_path, audit_file=None, allowed_tools=()),
                  hooks=Hooks(on_plan=events.append))
    run = agent.run(ASK[lang], lang=lang)
    assert run.answer == text and len(client.prompts) == 1
    assert run.plan == events[-1] and run.plan["final"]
    assert run.plan["partial"] and run.plan["total"] == 2
    assert all(event["done"] == 0 for event in events)


def test_tool_success_and_metadata_do_not_supply_an_unrelated_comparison_or_summary():
    items = plan.extract("Compare Paris et Lyon, résume les points clés et crée un tableur.")
    steps = [Step(0, "make_sheet", {"title": "Paris vs Lyon"})]
    for answer in ["", "Le tableur est prêt."]:
        st = plan.status(items, steps, answer + '\n{"title":"Paris vs Lyon"}', {"make_sheet"}, answer=answer)
        assert [s["kind"] for s in st if s["status"] == "done"] == ["sheet"]
    assert [s["status"] for s in plan.status(items, steps, "", {"make_sheet"})] == ["todo", "todo", "done"]


def test_a_short_summary_can_itself_contain_a_comparison():
    items = plan.extract("Résume les prix et prépare un mail.")
    st = plan.status(items, [], "Paris coûte plus cher que Lyon.", {"draft_email"})
    assert [(s["kind"], s["status"]) for s in st] == [("summary", "done"), ("mail", "todo")]
    assert [s["kind"] for s in plan.missing(st, answered=True)] == ["mail"]
