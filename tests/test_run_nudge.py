"""A result asked « en Python », the program handed over instead (turnchecks.code_not_run): the hint behind the
single reminder to run it on Bird's computer. The model decides after the reminder."""

import json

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


@pytest.mark.parametrize("prefill,user,note,held", [
    ("", "fais une présentation sur le vélo en ville", "", True),  # make_slides
    ("", "crée un tableur Excel avec trois colonnes : nom, prix, quantité", "", True),  # make_sheet
    ("", "rédige un mail à paul@example.com pour décaler la réunion", "", True),  # draft_email
    ("", "résume ce PDF", "\n\n[Fichier joint : a.pdf]", True),  # read_file
    ("", "que dit la page 2 de ce document ?", "\n\n[Fichier joint : a.pdf]", True),
    ("", "summarize this PDF", "\n\n[Attached file : a.pdf]", True),
    ("", "fais-moi un document Word à partir de ce PDF", "\n\n[Fichier joint : a.pdf]", True),  # read_file + make_document
    ("file_job", "passe ce CSV en Excel", "\n\n[Fichier joint : v.csv]", False),  # a recognised job stays a job
    ("file_job", "convertis ce PDF en JPG", "\n\n[Fichier joint : a.pdf]", False),
    ("", "extrais les images de ce PDF", "\n\n[Fichier joint : a.pdf]", False),  # no tool of Bird's does it
    ("", "simule 10000 lancers de dés et fais un rapport", "", False),  # the computing is no make_* tool's
    ("", "génère en Python un fichier Excel des ventes", "", False),  # the person's own words
    ("", "bonjour, comment vas-tu ?", "", False),
])  # fmt: skip
def test_the_task_plan_also_keeps_the_computer_out(prefill, user, note, held):
    from birds.harness import plan

    kinds = [i.kind for i in plan.extract(user, "fr", user + note, False)]
    assert t.native_first(prefill, False, False, False, user, planned=kinds) is held


class _Tok:
    def apply_chat_template(self, messages, tools=None, enable_thinking=False, tokenize=False, add_generation_prompt=False):
        return json.dumps({"tools": [x["function"]["name"] for x in tools or []]})


@pytest.mark.parametrize("user,files,offered", [
    ("fais une présentation sur le vélo en ville", {}, set()),
    ("rédige un mail à paul@example.com pour décaler la réunion", {}, set()),
    ("résume ce PDF", {"a.pdf": b"%PDF-1.4"}, set()),
    ("simule 10000 lancers de dés et donne la distribution", {}, {"run_python"}),
    ("trace la courbe de sin(x) en Python", {}, {"run_python"}),
])  # fmt: skip
def test_the_model_is_not_handed_the_computer_for_what_another_tool_does(tmp_path, user, files, offered):
    from birds.harness import Agent, Config, FakeClient

    for name, raw in files.items():
        (tmp_path / name).write_bytes(raw)
    cfg = Config(workspace=tmp_path, audit_file=None, runner_url="http://127.0.0.1:9",
                 runner_token="test-token-0123456789abcdefgh")  # fmt: skip
    llm = FakeClient(["D'accord."] * 6)
    note = "".join(f"\n\n[Fichier joint : {n}]" for n in files)
    Agent(llm, _Tok(), cfg, search=None).run(user + note, attached=bool(files), lang="fr")
    assert {"run_python", "file_job"} & set(json.loads(llm.prompts[0])["tools"]) == offered
