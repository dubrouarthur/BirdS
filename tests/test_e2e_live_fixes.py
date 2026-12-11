"""The harness causes found by the live end-to-end battery of 09/12/2026 (docs/measures/e2e-live-2026-12-09.md):
116 everyday conversations played against the real model through /api/chat, read one by one. Each test is one cause."""

from __future__ import annotations

import pytest

from birds.harness import calc, draw, filejobs, history, intents
from birds.harness import router as R
from birds.harness.agent import figures_in
from birds.web.backends import strip_memo, strip_tool_echo

# ---------------------------------------------------------------- the drawing of the previous answer reaches the agent


def test_the_history_window_keeps_the_drawing_shown():
    """« ajoute un soleil » on the web path: the scene the app sends back went through history.window, which kept
    the chart and dropped the drawing; every change started a new drawing or failed on « mets », « plus »."""
    scene = {"scene": {"items": [{"shape": "house"}]}, "version": 1, "history": []}
    msgs = [
        {"role": "user", "content": "dessine une maison"},
        {"role": "assistant", "content": "Voici la maison.", "drawing": scene},
    ]
    kept, _, _ = history.window(msgs, 4000, lang="fr")
    assert kept[-1]["drawing"] == scene and set(kept[0]) == {"role", "content"}
    last = next(m for m in reversed(kept) if m["role"] == "assistant")
    assert isinstance(last.get("drawing"), dict)
    # the same check the agent makes (draw.previous_drawing reads the last assistant message of this history)
    assert draw.previous_drawing(kept) == draw.previous_drawing(msgs)


def test_the_history_window_keeps_chart_and_drawing_out_of_the_text():
    msgs = [
        {"role": "user", "content": "un graphique"},
        {"role": "assistant", "content": "Voici.", "chart": {"type": "bar"}, "drawing": {"scene": {}}},
    ]
    kept, _, _ = history.window(msgs, 4000, lang="fr")
    assert kept[-1]["content"] == "Voici." and kept[-1]["chart"] == {"type": "bar"} and "drawing" in kept[-1]


# ---------------------------------------------------------------- only the model's needs_web owes a search


def test_a_hybrid_decision_owes_a_search_only_on_the_models_word():
    """« fais un graphique de mes ventes : 2021 120… »: the loose hint reads a year and says « web »; merged over
    the model's needs_web false, it forced a « recherche web » item and the answer « aucun sujet web n'a été fourni »."""
    hint = R.Decision([], "auto", True, "regex")
    merged = R.merge(R.Decision([], "auto", False), hint)
    assert merged.needs_web is True  # the web tools stay open
    assert merged.meta["needs_web_model"] is False and not R.owes_search(merged)
    said = R.merge(R.Decision([], "auto", True), R.Decision([], "auto", False, "regex"))
    assert R.owes_search(said)
    # router off or failed: the parsers' decision is the only one, it holds
    assert R.owes_search(R.Decision([], "auto", True, "regex")) and not R.owes_search(R.Decision([], "auto", False, "regex"))
    assert R.owes_search(R.Decision([], "auto", True, "model"))


def test_the_forced_search_item_reads_owes_search():
    import inspect

    from birds.harness import agent

    src = inspect.getsource(agent.Agent._run)  # run() wraps _run (the step budget put back in a finally)
    assert "router.owes_search(plan.decision) and not plan.decision.get(\"office\")" in src


# ---------------------------------------------------------------- a short follow-up changes one value of a sum


@pytest.mark.parametrize(("prev", "ask", "lang", "has"), [
    ("convertis 5 miles en km", "et 12 miles ?", "fr", "19,3121 km"),
    ("convertis 5 miles en km", "et en mètres ?", "fr", "8 046,72 m"),
    ("combien font 15% de 240 ?", "et 20% ?", "fr", "48"),
    ("combien font 15% de 240 ?", "et de 300 ?", "fr", "45"),
    ("un article coute 89 euros HT, ca fait combien TTC ?", "et avec une tva a 5,5 ?", "fr", "93,90"),
    ("un article coute 89 euros HT, ca fait combien TTC ?", "et pour 120 euros ?", "fr", "144"),
    ("what is 15% of 240?", "and 20%?", "en", "48"),
    ("convert 5 miles to km", "what about 12 miles?", "en", "19.3121 km"),
    ("combien fait une remise de 20 % sur 150 euros ?", "et 30 % ?", "fr", "105"),
])  # fmt: skip
def test_a_follow_up_changes_one_value_of_the_previous_sum(prev, ask, lang, has):
    """Live: « convertis 5 miles en km » then « et 12 miles ? » was worked out by the model (« 19,2560 km »)."""
    merged = calc.refine_chain(ask, [prev], lang)
    assert merged, (prev, ask)
    assert has in calc.facts_for(merged, lang)[1].replace(" ", " ").replace("\xa0", " ")


@pytest.mark.parametrize(("prev", "ask"), [
    ("convertis 5 miles en km", "et 12 miles à pied ça use ?"),
    ("combien font 15% de 240 ?", "et 20% de réduction sur un pull à 50 ?"),
    ("convertis 5 miles en km", "et 3 kg ?"),
    ("combien font 15% de 240 ?", "et toi ça va ?"),
    ("combien font 15% de 240 ?", "merci"),
    ("combien font 15% de 240 ?", "et la capitale de l'Australie ?"),
])  # fmt: skip
def test_another_question_is_never_merged_into_the_previous_sum(prev, ask):
    assert calc.refine_chain(ask, [prev], "fr") is None


def test_a_chain_of_follow_ups_keeps_each_change_and_stops_at_another_subject():
    assert calc.refine_chain("et 30 ?", ["convertis 5 miles en km", "et 12 miles ?"], "fr") == "30 mi en km"
    assert calc.refine_chain("et 20 % ?", ["combien font 15% de 240 ?", "quelle est la capitale du Chili ?"], "fr") is None


# ---------------------------------------------------------------- the mean of the chart shown is computed, not guessed

CHART = {"title": "Notes", "type": "bar", "columns": ["Libellé", "Valeur"],
         "rows": [["Lea", 14], ["Tom", 9], ["Ines", 17], ["Hugo", 12]]}  # fmt: skip


def test_the_mean_of_the_chart_shown_comes_from_the_harness():
    """Live: on 14, 9, 17, 12 the model answered « Moyenne : 13,50 (40,50 / 3) »."""
    note = calc.chart_facts("c'est quoi la moyenne ?", CHART, "fr")
    assert "total 52" in note and "moyenne 13 " in note and "minimum 9 (Tom)" in note and "maximum 17 (Ines)" in note
    en = calc.chart_facts("what's the average?", CHART, "en")
    assert "mean 13;" in en and "highest 17 (Ines)" in en


def test_chart_facts_stay_out_of_everything_else():
    assert calc.chart_facts("merci", CHART, "fr") == ""
    assert calc.chart_facts("explique la moyenne", CHART, "fr") == ""  # an explanation, not a sum
    assert calc.chart_facts("c'est quoi la moyenne ?", None, "fr") == ""
    two = {**CHART, "columns": ["Libellé", "A", "B"], "rows": [["x", 1, 2], ["y", 3, 4]]}
    assert calc.chart_facts("c'est quoi la moyenne ?", two, "fr") == ""  # two series: which one is not said


# ---------------------------------------------------------------- the rows read in the user's words


def test_a_label_never_starts_inside_a_word_and_mixed_scales_become_numbers():
    """Live: « compare en graphique la population de Paris 2,1 millions, Lyon 520 000, Marseille 870 000 » drew
    « raphique la population de Paris » at 2,1 next to Lyon at 520 000."""
    got = figures_in("compare en graphique la population de Paris 2,1 millions, Lyon 520 000, Marseille 870 000")
    assert got is not None
    assert got[1] == [["Paris", "2100000"], ["Lyon", "520000"], ["Marseille", "870000"]] and got[2] == ""


def test_rows_on_one_scale_keep_what_was_written():
    got = figures_in("Paris 2,1 millions, Lyon 0,5 million, Marseille 0,9 million")
    assert got[1] == [["Paris", "2,1"], ["Lyon", "0,5"], ["Marseille", "0,9"]] and got[2] == "M"
    got = figures_in("CA 2022 : 1,2 M€, 2023 : 1,5 M€, 2024 : 1,9 M€")
    assert got[1] == [["2022", "1,2"], ["2023", "1,5"], ["2024", "1,9"]] and got[2] == "M€"
    got = figures_in("voici les notes : Lea 14, Tom 9, Ines 17, Hugo 12. fais un graphique")
    assert [r[0] for r in got[1]] == ["Lea", "Tom", "Ines", "Hugo"]


# ---------------------------------------------------------------- nothing of the harness in the answer


def test_a_memo_followed_by_the_analysis_note_is_cut_whole():
    """Live: « [Mémo de ce tour — …] [Analyse de « ventes.csv » — {"analysis":…}] » reached the screen."""
    leak = (
        "Avril arrive en tête avec 51.\n\n[Mémo de ce tour — outils : le graphique « Retours par mois » | graphique "
        "affiché : « Retours par mois » (bar) colonnes mois / retours {src=file} — avril 51 ; juin 47] [Analyse de "
        '« ventes.csv » — {"analysis":{"op":"aggregate","measure":"retours","agg":"sum","by":"mois"},"chart":"line",'
        '"version":2}]'
    )
    assert strip_memo(leak) == "Avril arrive en tête avec 51."
    assert strip_memo('Ok.\n[Analyse de « v.csv » — {"analysis":{"a":[1,2]},"chart":"bar"}]') == "Ok."
    assert strip_memo("Voici.\n\n[Mémo de ce tour — outils : x [1] y]") == "Voici."
    assert strip_memo("Un lien [ici](https://x.fr) reste.") == "Un lien [ici](https://x.fr) reste."
    assert strip_memo("Analyse de « v.csv » — rien à couper [1]") == "Analyse de « v.csv » — rien à couper [1]"


def test_a_tool_or_job_name_in_prose_becomes_words_that_agree():
    """Live: « file_job ne gère pas… » was shown as « mes outils ne gère pas… », and « l'outil `merge_pdf` » as is."""
    out = strip_tool_echo("file_job ne gère pas cette demande.", "fr")
    assert out == "La conversion de fichiers ne gère pas cette demande."
    out = strip_tool_echo("Impossible : l'outil `merge_pdf` exige deux documents.", "fr")
    assert "merge_pdf" not in out and "« Fusion de PDF » exige deux documents." in out
    assert strip_tool_echo("L'outil memory_lookup ne répond pas.", "fr") == "Mon outil ne répond pas."
    assert strip_tool_echo("The tool convert_image needs a picture.", "en") == "“Image conversion” needs a picture."
    assert strip_tool_echo("Voici `read_file(path)` dans votre code.", "fr") == "Voici `read_file(path)` dans votre code."


# ---------------------------------------------------------------- file jobs fit the files at hand


def test_a_pdf_job_on_pictures_runs_as_its_picture_twin():
    """Live: « compresse cette image » → compress_pdf, « fusionne ces deux fichiers en un seul pdf » on two pictures
    → merge_pdf: « aucun fichier de la conversation ne convient »."""
    assert filejobs.adapt("compress_pdf", ["photo.png"], {"quality": "screen"}) == (
        "convert_image", {"format": "jpg", "max_side": 1600})  # fmt: skip
    assert filejobs.adapt("merge_pdf", ["affiche.jpg", "photo.png"], {}) == ("images_to_pdf", {})
    # a PDF at hand: the job asked is the job run, and its own error says what is missing
    assert filejobs.adapt("merge_pdf", ["a.pdf", "photo.png"], {}) == ("merge_pdf", {})
    assert filejobs.adapt("compress_pdf", ["a.pdf"], {"quality": "screen"}) == ("compress_pdf", {"quality": "screen"})
    assert filejobs.adapt("merge_pdf", ["notes.txt"], {}) == ("merge_pdf", {})


def test_a_resized_picture_keeps_its_own_format():
    """Live: « réduis cette photo à 800 pixels de large » on photo.png gave a .jpg."""
    assert filejobs.adapt("convert_image", ["photo.png"], {"max_side": 800}) == (
        "convert_image", {"max_side": 800, "format": "png"})  # fmt: skip
    assert filejobs.adapt("convert_image", ["a.jpeg"], {"max_side": 800})[1]["format"] == "jpg"
    assert filejobs.adapt("convert_image", ["photo.png"], {"max_side": 800, "format": "webp"})[1]["format"] == "webp"
    assert "format" not in filejobs.adapt("convert_image", ["photo.png"], {})[1]  # a conversion: the job's default


@pytest.mark.parametrize("ask", [
    "convertis en png", "convertis ce fichier en pdf", "convert this to png", "fusionne ces deux pdf",
    "compresse ce pdf", "zippe ces fichiers",
])  # fmt: skip
def test_a_file_job_asked_with_no_file_is_hinted(ask):
    """Live: « convertis en png » with nothing attached → « je n'ai accès à aucun outil externe »."""
    assert intents.file_job_without_file(ask, "fr")


@pytest.mark.parametrize("ask", [
    "comment convertir un pdf en jpg ?", "convertis 5 miles en km", "convertis 100 dollars en euros",
    "convertis ce texte en liste", "traduis en anglais", "convertis en majuscules", "bonjour",
    "écris un script python qui convertit un png en pdf", "résume ce pdf",
])  # fmt: skip
def test_no_file_hint_on_other_asks(ask):
    assert not intents.file_job_without_file(ask, "fr")


def test_the_no_file_note_asks_for_the_file_in_both_languages():
    assert set(intents.FILE_JOB_NO_FILE) == {"fr", "en"}
    assert "joindre" in intents.FILE_JOB_NO_FILE["fr"] and "attach" in intents.FILE_JOB_NO_FILE["en"]


# ---------------------------------------------------------------- a place named in something to write


def test_a_place_inside_a_cv_starts_no_place_search():
    """Live: « fais moi un cv… 3 ans d'experience au cafe de la gare a Nantes » → find_places(cafe, Nantes), then
    « Je ne peux pas créer le fichier CV »."""
    ask = "fais moi un cv pour un poste de serveur, je m'appelle Tom Leroy, 3 ans d'experience au cafe de la gare a Nantes"
    assert intents.places(ask, "fr") is None
    hit = intents.places("trouve-moi un café sympa à Nantes", "fr")
    assert hit is not None and hit.args == {"query": "cafe", "near": "Nantes"}
    assert intents.places("un café à Nantes", "fr") is not None


def test_a_bare_m_is_a_metre_never_a_million():
    got = figures_in("table 2 m, chaise 80, lit 190")
    assert got is not None and got[1][0] == ["table", "2"]


def test_a_figure_written_with_its_scale_is_the_users_figure():
    """The rows put on one scale stay « the user's figures » for make_chart's check (nothing invented)."""
    from birds.harness.tools.chart import _numbers_in

    seen = _numbers_in("Paris 2,1 millions, Lyon 520 000, Marseille 870 000")
    assert {2100000.0, 520000.0, 870000.0} <= seen
    assert 5000000.0 not in _numbers_in("une planche de 5 m de long")


def test_a_chart_stays_the_one_on_screen_across_one_answer_in_words():
    """Live: chart → « c'est quoi la moyenne ? » → « enleve Tom » was answered as another mean: only the very last
    answer was read for the chart to edit."""
    from birds.harness import chartedit

    chart = {**CHART, "source": "request"}
    msgs = [
        {"role": "user", "content": "voici les notes : Lea 14, Tom 9, Ines 17, Hugo 12. fais un graphique"},
        {"role": "assistant", "content": "Ines arrive en tête.", "chart": chart},
        {"role": "user", "content": "c'est quoi la moyenne ?"},
        {"role": "assistant", "content": "Moyenne : 13."},
    ]
    kept, _, _ = history.window(msgs, 4000, lang="fr")
    assert kept[-1]["chart"] == chart and kept[-1]["content"] == "Moyenne : 13."
    prev = chartedit.previous_chart(kept)
    assert prev is not None and chartedit.parse_edit("enleve Tom", prev) == {"remove": ["Tom"]}
    # one exchange only: two answers in words later, nothing is carried
    later = [*msgs, {"role": "user", "content": "merci"}, {"role": "assistant", "content": "Avec plaisir."}]
    kept, _, _ = history.window(later, 4000, lang="fr")
    assert "chart" not in kept[-1]
    # an answer that showed its own element keeps it
    own = [*msgs[:3], {"role": "assistant", "content": "Voici.", "drawing": {"scene": {}}}]
    kept, _, _ = history.window(own, 4000, lang="fr")
    assert "chart" not in kept[-1] and "drawing" in kept[-1]


# ---------------------------------------------------------------- a file handed over that nobody made


def test_a_file_handed_over_by_name_while_nothing_was_made_is_not_passed_on():
    """Live: « mets la en noir et blanc » after two real conversions → no tool, and « Voici la version en noir et
    blanc : photo-converti-converti-nb.jpg. »"""
    from birds.harness.agent import phantom_files

    known = ["photo.png", "photo-converti-converti.jpg"]
    out = phantom_files("Voici la version en noir et blanc : photo-converti-converti-nb.jpg.", known, "fr")
    assert out == "Je n'ai pas créé photo-converti-converti-nb.jpg : aucun fichier n'a été produit dans ce tour."
    kept = "La conversion est prête : photo-converti-converti.jpg."
    assert phantom_files(kept, known, "fr") == kept  # a file the conversation holds
    advice = "Enregistrez-le sous photo-nb.jpg depuis votre logiciel."
    assert phantom_files(advice, known, "fr") == advice  # advice, not a delivery
    assert phantom_files("Here is your file: report.pdf.", known, "en") == (
        "I did not make report.pdf: no file was produced in this turn.")  # fmt: skip
    assert phantom_files("Bonjour.", known, "fr") == "Bonjour."


def test_a_drawing_change_that_cannot_be_made_is_explained_in_the_persons_language():
    """Live: « Reformule ce que tu veux changer (add a sun, a colour, bigger, …) » in a French answer."""
    import inspect

    from birds.harness.tools import draw as draw_tool

    src = inspect.getsource(draw_tool.draw_scene)
    assert "ajouter un soleil, une autre couleur, plus grand, de nuit" in src and "add a sun, another colour" in src
