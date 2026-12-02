"""The answer text the person reads: no harness jargon, no raw OSM syntax, no card copied as a log line, no list item
glued to the wrong place, no script switch (« échanges parfaits », answer-format pass of 02/12/2026).

Every case comes from a recorded live run (docs/measures/local-practical-2026-11-28.json, followups-2026-11-28.json,
brand-eval-2026-11-28-v*.json); offline: a scripted model, no network."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from birds.harness import Agent, Config, FakeClient, facts
from birds.harness.config import Context
from birds.harness.tools.actions import draft_email
from birds.harness.tools.places import _line, _tail, human_hours
from birds.web import rescue
from birds.web.answer_checks import clean_draft_answer, fix_foreign_script
from birds.web.backends import strip_tool_echo
from tests.scenarios.model import Tok

ROOT = Path(__file__).resolve().parents[1]
OSM_CODE = re.compile(r"\b(Mo|Tu|We|Th|Fr|Sa|Su|PH)\b|24/7")

# ---------------------------------------------------------------- 1. a dropped place goes with its address


def _cards(*places):
    return [{"type": "places", "mode": "near", "places": [dict(p) for p in places]}]


def test_a_dropped_place_takes_its_address_and_distance_lines_with_it():
    answer = (
        "Voici les supermarchés :\n\n1. **Lidl**  \n   Rue X — à 161 m\n\n2. **Carrefour Marseille**  \n"
        "   Rue Y, 13000 Marseille — à 200 m\n\n3. **Monoprix**  \n   Rue Z — à 300 m\n\nBonne journée."
    )
    cards = _cards({"name": "Lidl", "kind": "supermarché"}, {"name": "Monoprix", "kind": "supermarché"})
    out, kept, dropped = rescue._drop_unknown_items(answer, cards, set())
    assert (kept, dropped) == (2, 1)
    assert "Marseille" not in out and "Rue Y" not in out
    assert out == (
        "Voici les supermarchés :\n\n1. **Lidl**  \n   Rue X — à 161 m\n\n2. **Monoprix**  \n   Rue Z — à 300 m"
        "\n\nBonne journée."
    )


def test_a_generic_name_for_a_place_of_that_kind_is_a_result_not_an_unknown_item():
    # verify12 « parking près de l'hôpital de Nantes »: « 2. **Parking** » is the card's unnamed car park
    answer = ("1. **Visiteurs — parking**\n   Rue Rita Levi-Montalcini — à 191 m\n\n2. **Parking**\n"
              "   Rue Rita Levi-Montalcini — à 221 m\n\n3. **Parking souterrain**\n   Rue Gertrude Belle Elion — à 232 m")  # fmt: skip
    cards = _cards({"name": "Visiteurs — parking", "kind": "parking"}, {"name": "Parking", "kind": "parking"},
                   {"name": "", "kind": "Parking"})  # fmt: skip
    out, kept, dropped = rescue._drop_unknown_items(answer, cards, set())
    assert (kept, dropped) == (3, 0) and out == answer


def test_a_nested_list_under_a_dropped_place_goes_too_and_tips_stay():
    answer = ("- **Pharmacie du Port** — à 120 m\n  - horaires : 9 h-19 h\n- **Pharmacie de Marseille** — 13001 "
              "Marseille\n  - adresse : 1 rue X\n- Pensez au 3237 la nuit.")  # fmt: skip
    out, kept, dropped = rescue._drop_unknown_items(answer, _cards({"name": "Pharmacie du Port"}), set())
    assert dropped == 1 and "Marseille" not in out and "1 rue X" not in out
    assert "horaires : 9 h-19 h" in out and "3237" in out


# ---------------------------------------------------------------- 2. opening hours in words


@pytest.mark.parametrize(
    "raw, fr, en",
    [
        ("Mo-Sa 08:30-20:30; Su 08:30-12:30", "du lundi au samedi 8 h 30-20 h 30, dimanche 8 h 30-12 h 30",
         "Monday to Saturday 08:30-20:30; Sunday 08:30-12:30"),
        ("Mo-Fr 07:00-19:30; PH off", "du lundi au vendredi 7 h-19 h 30, fermé les jours fériés",
         "Monday to Friday 07:00-19:30; closed on public holidays"),
        ("Su,PH 08:30-19:30", "dimanche et jours fériés 8 h 30-19 h 30", "Sunday and public holidays 08:30-19:30"),
        ("Mo,We-Fr 09:00-12:00,14:00-18:00; PH off",
         "lundi et du mercredi au vendredi 9 h-12 h et 14 h-18 h, fermé les jours fériés",
         "Monday and Wednesday to Friday 09:00-12:00 and 14:00-18:00; closed on public holidays"),
        ("24/7", "ouvert 24 h/24, 7 j/7", "open 24/7"),
        ("Mo-Su 00:00-24:00", "tous les jours 24 h/24", "every day 24 hours"),
        ("sunrise-sunset", "", ""),  # beyond the subset: left out of the text (the card shows it)
        ("Mo-Fr 08:00-12:00 open \"sur rendez-vous\"", "", ""),
    ],
)  # fmt: skip
def test_osm_opening_hours_are_said_in_words(raw, fr, en):
    assert human_hours(raw, "fr") == fr
    assert human_hours(raw, "en") == en


def test_the_tool_text_and_the_harness_answer_never_carry_osm_codes():
    from birds.harness import geo

    hours = ["Mo-Sa 08:30-20:30; Su 08:30-12:30", "Mo-Fr 07:00-19:30; PH off", "Su,PH 08:30-19:30",
             "Mo,We-Fr 09:00-12:00; PH fermé", "24/7"]  # fmt: skip
    for h in hours:
        p = geo.Place(name="Poste", kind="bureau de poste", address="1 rue A, 56000 Vannes", lat=47.65, lon=-2.76,
                      distance_m=300, hours=h)  # fmt: skip
        assert not OSM_CODE.search(_line(1, p, "fr").split(" — https://")[0]), h
    card = [{"type": "places", "mode": "near", "center": {"name": "Vannes"},
             "places": [{"name": f"P{i}", "address": "1 rue A", "distance_m": 100, "hours": h}
                        for i, h in enumerate(hours)]}]  # fmt: skip
    assert not OSM_CODE.search(rescue.places_answer(card, "fr"))


# ---------------------------------------------------------------- 3. the near instruction is consistent


def test_the_near_instruction_asks_for_one_or_two_sentences_not_a_copy_of_the_card():
    for lang in ("fr", "en"):
        tail = _tail(lang, "near")
        assert not re.search(r"chacun avec son nom, son adresse|each with its name, address", tail)
        assert re.search(r"une ou deux phrases|one or two sentences", tail)
        assert re.search(r"carte ci-dessous|map below", tail)


# ---------------------------------------------------------------- 4 and 6. harness jargon and chart notes


def test_a_source_line_citing_an_internal_tool_is_removed():
    recorded = "La gare la plus proche de Chantilly est Chantilly-Gouvieux, à 4,1 km.\n\n[1] réponse de l'outil find_places"
    assert strip_tool_echo(recorded) == "La gare la plus proche de Chantilly est Chantilly-Gouvieux, à 4,1 km."
    assert strip_tool_echo("Il fait 12 °C à Lyon (source : get_weather).") == "Il fait 12 °C à Lyon."
    assert strip_tool_echo("J'ai utilisé `web_search` pour vérifier.") == "J'ai utilisé la recherche web pour vérifier."
    assert strip_tool_echo("I checked with the tool web_search first.") == "I checked with web search first."


def test_code_and_ordinary_identifiers_are_left_alone():
    code = "Voici :\n\n```python\ndef read_file(path):\n    return  open(path).read()\n```\n\nAppelez `my_func`."
    assert strip_tool_echo(code) == code
    prose = "Le graphique montre une hausse : bravo ! Prix : 12 € ; voir `df.read_csv`."
    assert strip_tool_echo(prose) == prose


def test_a_tool_name_that_is_the_users_own_identifier_stays():
    """read_file, run_python, web_search are also ordinary function names: the user's code is never relabelled."""
    asked = "La fonction `read_file` ouvre le fichier et renvoie son contenu."
    assert strip_tool_echo(asked, "fr", "Écris une fonction read_file en Python") == asked
    call = "Here, read_file(path) returns the text; then call run_python() and `web_search.run(q)`."
    assert strip_tool_echo(call, "en") == call
    fenced = "```python\ndef web_search(q):\n    ...\n```\n\nLa fonction `web_search` renvoie une liste."
    assert strip_tool_echo(fenced, "fr") == fenced
    # jargon in prose still goes, and the label follows the answer's language
    assert strip_tool_echo("Selon web_search, il fera beau.", "fr") == "Selon la recherche web, il fera beau."
    assert strip_tool_echo("According to web_search, it will be sunny.", "en") == (
        "According to web search, it will be sunny."
    )


def test_the_french_chart_note_is_removed_in_both_forms():
    bracket = ("Voici : [Graphique affiché à l'utilisateur (ne cite pas cette note) : « PIB » (France), données "
               "Eurostat] Le PIB monte.")  # fmt: skip
    assert strip_tool_echo(bracket) == "Voici : Le PIB monte."
    line = ("Le PIB monte.\nGraphique affiché à l'utilisateur (ne cite pas cette note) : « PIB » (France), données "
            "réelles Eurostat.\nNe redessine pas le graphique et ne recopie pas tous les chiffres.\nFin.")  # fmt: skip
    assert strip_tool_echo(line) == "Le PIB monte.\nFin."
    sci = "Voici la courbe. [Graphique scientifique affiché à l'utilisateur (ne cite pas cette note). Courbes : sin]"
    assert strip_tool_echo(sci) == "Voici la courbe."


# ---------------------------------------------------------------- 7. Chinese characters in a French answer


RELANCE = "Le mail est prêt : à马丁@exemple.com, objet « Relance : devis envoyé le 14 novembre »."


def test_cjk_in_a_french_answer_is_detected_outside_code_and_quotes():
    assert facts.foreign_script(RELANCE, "fr", "Relance Martin (martin@exemple.com) pour le devis")
    assert not facts.foreign_script("Bonjour se dit « 你好 » en chinois.", "fr", "Comment dit-on bonjour ?")
    assert not facts.foreign_script("Voici : `print('你好')`", "fr", "un print")
    assert not facts.foreign_script("你好 veut dire bonjour.", "fr", "Que veut dire 你好 ?")
    assert not facts.foreign_script("Bonjour se dit 你好.", "fr", "Comment dit-on bonjour en chinois ?")


def test_the_final_check_asks_once_for_an_answer_in_the_latin_script(tmp_path):
    llm = FakeClient([RELANCE, "Le mail est prêt pour martin@exemple.com, objet « Relance : devis »."])
    run = Agent(llm, Tok(), Config(workspace=tmp_path, audit_file=None)).run(
        "Confirme-moi le mail de relance à martin@exemple.com", lang="fr"
    )
    reminders = [m for m in run.messages if m["role"] == "tool" and "Chinese, Japanese or Korean" in m["content"]]
    assert len(reminders) == 1 and len(llm.prompts) == 2
    assert run.answer == "Le mail est prêt pour martin@exemple.com, objet « Relance : devis »."


def test_a_garbled_address_left_takes_the_card_value_and_is_counted():
    out, hit = fix_foreign_script(RELANCE, "fr", "relance martin", {"to": ["martin@exemple.com"]})
    assert hit and out.startswith("Le mail est prêt : à martin@exemple.com, objet")
    assert fix_foreign_script("Tout va bien.", "fr") == ("Tout va bien.", False)


# ---------------------------------------------------------------- 11. the email draft is not parroted


def test_the_draft_tool_result_gives_facts_and_one_guidance_line_never_a_template():
    c = Context(config=Config(workspace=Path(".")), http=None)
    c.request = "Write a two-line thank-you note to a colleague who covered my shift."
    r = draft_email({"to": ["colleague@example.com"], "subject": "Thanks", "body": "Thanks for covering."}, c)
    state = json.loads(r.split("\n", 1)[0])
    assert state == {"draft": "saved", "shown_as_card": True, "sent": False, "can_send": False,
                     "recipient_missing": True, "made_up_address_removed": True}  # fmt: skip
    assert not re.search(r"\b(To|Subject|Body):", r) and "colleague@example.com" not in r
    assert "one natural sentence" in r and c.drafts[0]["to"] == []
    assert c.step_info["rejected"] == ["colleague@example.com"]


def test_the_recorded_log_line_answer_is_cleaned():
    recorded = ("The note is ready to review. To: colleague@example.com. Subject: Thanks for covering my shift. Body: "
                "Thanks for covering my shift. I really appreciate it.")  # fmt: skip
    draft = {"to": [], "subject": "Thanks for covering my shift", "body": "Thanks…"}
    assert clean_draft_answer(recorded, draft, ["colleague@example.com"]) == "The note is ready to review."
    fr = "Le brouillon est prêt pour proprietaire@email.com.\nObjet : Fuite\nCorps : Bonjour, …"
    assert clean_draft_answer(fr, draft, ["proprietaire@email.com"]) == "Le brouillon est prêt."
    assert clean_draft_answer(recorded, None) == recorded  # no draft card: nothing to compare with


def test_recorded_answers_lose_their_tool_names():
    """The recorded live answers (local-practical, 28/11/2026) shown through the final clean-up: no tool name left."""
    rows = json.loads((ROOT / "docs/measures/local-practical-2026-11-28.json").read_text(encoding="utf-8"))
    answers = [str(c.get("answer") or "") for arm in rows.values() for c in arm]
    assert sum("find_places" in a for a in answers) == 2  # after12 and verify12, the Chantilly case
    assert not any("find_places" in strip_tool_echo(a) for a in answers)


def test_a_fence_under_a_list_item_is_checked_without_its_indent():
    from birds.web.tidy import code_checks

    text = "1. Lancez :\n   ```python\n   import os\n   print(os.name)\n   ```\n2. Fini."
    assert code_checks(text) == [{"i": 0, "n": 2, "lang": "python", "ok": True, "kind": "ok"}]
