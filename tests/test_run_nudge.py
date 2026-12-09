"""A result asked « en Python », the program handed over instead (turnchecks.code_not_run): the hint behind the
single reminder to run it on Bird's computer. The model decides after the reminder."""

import pytest

from birds.harness import turnchecks as t

CODE = "Voici :\n```python\nimport qrcode\nqrcode.make('https://bird.fr').save('qr.png')\n```\nIl suppose qrcode installé."


@pytest.mark.parametrize("user,expected", [
    ("génère en Python un QR code vers bird.fr", True),
    ("trace avec seaborn la distribution de ces notes : 12, 14, 9, 16", True),
    ("exécute ce calcul : somme des carrés de 1 à 100", True),
    ("run a simulation of 10000 dice rolls in Python", True),
    ("convertis ce PDF en JPEG avec Python", True),
    ("écris un script Python qui génère un QR code", False),
    ("comment générer un QR code en Python ?", False),
    ("montre-moi le code pour trier une liste en python", False),
    ("fais-moi une fonction python de tri", False),
    ("write a Python class for a stack", False),
    ("résume ce texte", False),
])  # fmt: skip
def test_only_a_result_asked_with_python_is_sent_back(user, expected):
    assert t.code_not_run(CODE, user) is expected


def test_an_answer_without_a_program_is_left_alone():
    assert not t.code_not_run("Le QR code est prêt, il est sous cette réponse.", "génère en Python un QR code")
    assert "run_python" in t.RUN_IT_NUDGE


@pytest.mark.parametrize("prefill,card,office,chart,user,held", [
    ("get_weather", False, False, False, "météo à Lyon demain", True),
    ("", True, False, False, "mensualité d'un prêt de 200 000 € sur 20 ans à 3,5 %", True),
    ("", False, True, False, "fais un document sur le télétravail", True),
    ("", False, False, True, "mets ces chiffres en graphique : 12, 15, 9", True),
    ("file_job", False, False, False, "convertis ce PDF en JPG", False),
    ("", False, False, False, "simule 10 000 lancers de dés", False),
    ("", False, False, True, "trace avec seaborn la distribution : 12, 15, 9", False),  # the person asked for Python
    ("", True, False, False, "calcule en Python la mensualité d'un prêt", False),
])  # fmt: skip
def test_the_computer_stays_out_of_a_turn_another_tool_answers(prefill, card, office, chart, user, held):
    assert t.native_first(prefill, card, office, chart, user) is held
