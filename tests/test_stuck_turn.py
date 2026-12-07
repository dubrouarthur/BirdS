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
    _, err = guard.validate_args(
        "draft_email", {"to": "a@b.fr", "subject": "s", "body": "b", "cc_all": True}, ALLOWED, []
    )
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


def test_the_reasoning_reaches_the_page_while_it_is_written():
    """Hooks.on_think: whole words, a few at a time, redacted, never the answer nor the tool markup; a new reasoning
    is announced by an empty piece (the page starts its live text over)."""
    said, thought = [], []
    s = A.AnswerStream(said.append, True, None, thought.append)
    text = (
        "Je dois trouver le résultat net de TotalEnergies pour chaque année, de 2020 à 2024, puis tracer la "
        "courbe. Clé : sk-ant-api03-AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA fin.</think>Voici la réponse. "
    )
    for i in range(0, len(text), 7):
        s.feed(text[i : i + 7])
    s.finish()
    assert thought[0] == "" and len(thought) >= 3
    live = "".join(thought)
    assert live.startswith("Je dois trouver le résultat net") and live.rstrip().endswith("fin.")
    assert "sk-ant-api03" not in live and "Voici" not in live and "</think>" not in live
    assert "".join(said).strip() == "Voici la réponse."


def test_no_reasoning_hook_changes_nothing():
    said = []
    s = A.AnswerStream(said.append, True)
    s.feed("réflexion</think>Bonjour à tous. ")
    s.finish()
    assert "".join(said).strip() == "Bonjour à tous."


def test_the_self_check_is_given_the_standing_instructions_of_the_whole_conversation():
    from birds.harness import selfcheck

    history = [{"role": "user", "content": "Tutoie-moi et réponds en 3 points maximum, sans emoji."},
               {"role": "assistant", "content": "Entendu."}] + [
        m for k in range(12) for m in ({"role": "user", "content": f"Question {k} ?"},
                                       {"role": "assistant", "content": f"Réponse {k}."})]  # fmt: skip
    lines = A.Agent._standing_lines(history, "Et pour les congés payés ?", "fr")
    assert "Tutoyer la personne." in lines and "Aucun emoji." in lines and any("3 points" in x for x in lines)
    seen = selfcheck.context(history, False, "fr", 0.0, standing=lines)
    assert "Consignes permanentes" in seen and "- Au plus 3 points par réponse." in seen
    msgs = selfcheck.messages("Et pour les congés payés ?", "Voici six points…", "", "fr", seen=seen)
    assert "Au plus 3 points" in " ".join(str(m["content"]) for m in msgs)
    assert "consigne permanente" in selfcheck._GUIDE["fr"] and "standing instruction" in selfcheck._GUIDE["en"]
    assert A.Agent._standing_lines([], "Bonjour", "fr") == []


def test_a_placeholder_citation_mark_is_no_source():
    """Live, 07/12/2026 (« Fais un tableau des abonnements foreflight »): a « Source » column of [k] on every row."""
    text = (
        "| Plan | Source |\n|---|---|\n| Starter | [k] |\n| Essential | [k] |\n| Premium | [k] |\n\n"
        "Les prix viennent du site [1], pas des extraits [k]."
    )
    out = A.placeholders_out(text)
    assert "[k]" not in out and "Source" not in out and "| Starter|" in out.replace(" |", "|")
    assert "[1]" in out
    kept = "| Plan | Prix |\n|---|---|\n| Starter | 10 € [1] |\n| Pro | 20 € [k] |"
    assert "Prix" in A.placeholders_out(kept) and "[1]" in A.placeholders_out(kept)
    same = "Le tableau t[k] vaut 3 ; voir [1]."
    assert A.placeholders_out(same) == same
    from birds.harness import persist, selfcheck

    assert (
        "[k]" not in persist.NOTE[0] + persist.NOTE[1]
        if isinstance(persist.NOTE, tuple)
        else "[k]" not in str(persist.NOTE)
    )
    assert "[k]" not in selfcheck.AFTER_SEARCH


def test_the_ladder_searches_what_the_answer_says_is_missing():
    from birds.harness import persist

    said = "| Plan |\n|---|\n| Starter |\n\nLes prix et les caractéristiques de chaque abonnement ne figurent pas dans les résultats."
    assert persist.missing_words(said, "abonnements foreflight") == ["prix", "caractéristiques"]
    assert persist.missing_words("The prices of each plan are not in the search results.", "foreflight plans") == [
        "prices"
    ]
    assert persist.missing_words("Voici le tableau complet.", "abonnements foreflight") == []
    ladder = persist.Ladder()
    rungs = persist.fallback("Fais un tableau des abonnements foreflight", [], [], ladder, {"web_search"}, "fr", said)
    assert rungs[0].action == "narrow" and rungs[0].query == "abonnements foreflight prix caractéristiques"


def test_work_handed_back_is_a_give_up_and_a_legitimate_answer_is_not():
    from birds.harness import persist

    assert persist.hands_back(
        "Colles-les ici ou indique-moi quels critères tu veux comparer (prix, durée d’essai, etc.) "
        "et je te prépare le tableau."
    )
    assert persist.hands_back("Send me the list and I'll build the table.")
    holders = "| Abonnement | Prix |\n|---|---|\n| À compléter | à compléter [1] |\n| À compléter | à compléter [1] |"
    assert persist.placeholder_table(holders) and persist.hands_back(holders)
    for fine in (
        "| Poste | Statut |\n|---|---|\n| A | À définir |\n| B | Fait |",
        "| Offre | Prix |\n|---|---|\n| Free | 0 € |\n| Plus | à compléter |\n| Pro | 229 € |",
        "Indique la date dans la cellule A1 et le total se met à jour.",
        "Quelle période voulez-vous couvrir ?",
        "Envoyez le courrier en recommandé et je vous conseille de garder une copie.",
    ):
        assert not persist.hands_back(fine), fine


def test_a_sheet_of_placeholders_is_refused():
    from birds.harness.tools import files

    rows = [["À compléter", "à compléter"], ["À compléter", "à compléter"], ["À compléter", "TBD"]]
    assert files.sheet_rows_placeholders({"rows": rows})
    assert not files.sheet_rows_placeholders({"rows": [["Free", "0 €"], ["Plus", "à compléter"]]})
    assert not files.sheet_rows_placeholders({"rows": [["Free", "0 €"]]})


def test_an_image_already_read_is_never_asked_for_again(tmp_path):
    from birds.harness import Agent, Config, FakeClient, turnchecks
    from birds.harness.template import TemplateTokenizer

    blind = (
        "Je ne peux pas voir le contenu de l’image : je l’analyse avec l’outil mes outils, qui a besoin du chemin "
        "du fichier. Colle-le ici ou indique-le, et je recrée le premier tableau."
    )
    user = (
        "Recrée le premier tableau\n\n[Image jointe : photo.jpg]\n| Étape | Carburant |\n|---|---|\n| Roulage | 5 |"
        "\n| Trajet | 42 |"
    )
    assert turnchecks.blind_to_image(blind, user)
    assert not turnchecks.blind_to_image(blind, "Recrée le premier tableau")
    assert not turnchecks.blind_to_image("| Étape | Carburant |\n|---|---|\n| Roulage | 5 |", user)
    table = "| Étape | Carburant |\n|---|---|\n| Roulage | 5 |\n| Trajet | 42 |"
    llm = FakeClient([blind, table])
    agent = Agent(llm, TemplateTokenizer(), Config(workspace=tmp_path, audit_file=None, search_default="none"),
                  confirm=lambda *_: False)  # fmt: skip
    run = agent.run(user, lang="fr")
    assert "Trajet | 42" in run.answer and "chemin du fichier" not in run.answer
    assert any(turnchecks.IMAGE_SEEN_NUDGE in str(m.get("content")) for m in run.messages)
