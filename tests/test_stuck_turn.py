"""A turn that gets stuck on refused calls or on a question the request already answers (live, 07/12/2026):
« elle a eu des enfants ? » after Marie Curie's card, « les résultats de l'entreprise total les 5 dernières années et
fait un graphique ». The end-to-end runs are scripts/reasoning_data.py (followup_refused_lookup, asks_what_is_given)."""

from types import SimpleNamespace

from birds.harness import agent as A
from birds.harness import followup, guard, plan
from birds.harness.tools.web import card_ids_out

ALLOWED = {"lookup_entity", "web_search", "make_slides", "draft_email", "find_company"}


def test_a_stray_argument_of_a_lookup_is_dropped_not_refused():
    notes: list = []
    args, err = guard.validate_args("lookup_entity", {"name": "Marie Curie", "question": "enfants"}, ALLOWED, notes)
    assert err is None and args == {"name": "Marie Curie"}
    assert any("question" in n for n in notes)


def test_a_lookup_missing_its_own_argument_is_still_refused():
    _, err = guard.validate_args("lookup_entity", {"question": "enfants"}, ALLOWED, [])
    assert err and "lookup_entity" in err


def test_a_tool_that_writes_keeps_the_strict_check():
    _, err = guard.validate_args("draft_email", {"to": "a@b.fr", "subject": "s", "body": "b", "cc_all": True}, ALLOWED, [])
    assert err and "invalid arguments" in err


def test_the_model_re_asking_the_previous_card_is_a_follow_up():
    prev = {"tool": "lookup_entity", "args": {"name": "Marie Curie"}}
    assert followup.same_subject(prev, "lookup_entity", {"name": "marie  curie"})
    assert followup.same_subject({"tool": "lookup_entity", "args": {"name": "Pierre Martin (homme politique)"}},
                                 "lookup_entity", {"name": "Pierre Martin"})  # fmt: skip
    assert not followup.same_subject(prev, "lookup_entity", {"name": "Pierre Curie"})
    assert not followup.same_subject(prev, "find_company", {"name": "Marie Curie"})
    assert not followup.same_subject(None, "lookup_entity", {"name": "Marie Curie"})


def test_a_card_register_number_is_no_search_word():
    ctx = SimpleNamespace(request="donne moi les resultats de l'entreprise total les 5 dernieres annees",
                          widgets=[{"type": "company", "siren": "904765369"}])  # fmt: skip
    assert card_ids_out("TOTAL SIREN 904 765 369 résultats 2024", ctx) == "TOTAL résultats 2024"
    assert card_ids_out("TOTAL 904 765 369 bilan", ctx) == "TOTAL bilan"
    assert card_ids_out("budget 100 000 000 euros", ctx) == "budget 100 000 000 euros"
    assert card_ids_out("TotalEnergies résultat net 2023 2022", ctx) == "TotalEnergies résultat net 2023 2022"


def test_a_register_number_the_person_wrote_stays():
    ctx = SimpleNamespace(request="que vaut le SIREN 552 081 317 ?", widgets=[])
    assert card_ids_out("SIREN 552 081 317 entreprise", ctx) == "SIREN 552 081 317 entreprise"


def test_a_company_called_total_is_not_a_request_for_totals():
    assert not plan._TOTALS.search("donne moi les resultats de l'entreprise total les 5 dernieres annees")
    assert plan._TOTALS.search("fais un tableau des lignes avec les totaux")
    assert plan._TOTALS.search("add the total at the bottom")


def test_cited_list_rows_can_be_charted_and_titled():
    text = ("Résultat net de TotalEnergies (l'entreprise la plus connue de ce nom), en milliards de dollars :\n"
            "- 2020 : -7,2 [2]\n- 2021 : 16,0 [2]\n- 2022 : 20,5 [1]\n- 2023 : 21,4 [1]\n- 2024 : 15,8 [1]")  # fmt: skip
    cols, rows, _ = A.figures_in(text)
    assert [r[0] for r in rows] == ["2020", "2021", "2022", "2023", "2024"] and rows[0][1] == "-7,2"
    assert A.lead_title(text) == "Résultat net de TotalEnergies, en milliards de dollars"
    assert A.lead_title("Voici.\n- a : 1") == ""
    call = A.chart_call("fais un graphique", (cols, rows, ""), "fr", A.lead_title(text))
    assert call["title"].startswith("Résultat net de TotalEnergies")
