"""The email draft shown stays the conversation's open element (owner's report, 04/12/2026).

« Rédige un mail pour décaler la réunion de lundi à mardi », « dis-lui aussi qu'il faudra apporter des pains au
chocolat », then « fais-lui une blague » twice: the third and fourth turns made no draft and answered the stock « Le
brouillon est prêt à relire ; ajoute l'adresse du destinataire sur la carte. » alone. Each change to the draft is now
its next version (draft_email again, « Version n » on the card), the router says whether a message changes the draft
(its « edit » of the open element, the parsers' guess as hint and fallback), one reminder follows a status-only or
repeated answer, the signature is the person's first name or a field on the card, and the Réflexion panel never
shows the tool result's format instructions."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx
import pytest

from birds.harness import Agent, Config, FakeClient, nextsteps, reflexion, turnchecks
from birds.harness import router as R
from birds.harness.agent import DRAFT_EDIT_NOTE
from birds.harness.config import Context
from birds.harness.history import active_draft, memo, memo_draft, window
from birds.harness.tools.actions import draft_email, guidance, sign

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from test_chart import Tok, call  # noqa: E402

STOCK = "Le brouillon est prêt à relire ; ajoute l’adresse du destinataire sur la carte."
T1 = "Rédige un mail pour décaler la réunion de lundi à mardi"
T2 = "dis lui aussi qu'il faudra apporter des pains au chocolat"
T3 = "fais lui une blague"
SUBJECT = "Report de notre réunion"
BODY1 = ("Bonjour,\n\nJe te propose de décaler notre réunion de lundi à mardi. Dis-moi si ce créneau te convient.\n\n"
         "Merci,\n[Votre nom]")
BODY2 = BODY1.replace("\n\nMerci,", "\n\nN'oublie pas d'apporter des pains au chocolat.\n\nMerci,")
JOKE = "Et une petite blague pour la route : pourquoi les plongeurs plongent-ils en arrière ? Parce que sinon, ils tombent dans le bateau !"
BODY3 = BODY2.replace("\n\nMerci,", f"\n\n{JOKE}\n\nMerci,")


def tools_said(llm, i):
    return [m for m in json.loads(llm.prompts[i])["messages"] if m.get("role") == "tool"]


def user_said(llm, i):
    return [m for m in json.loads(llm.prompts[i])["messages"] if m.get("role") == "user"][-1]["content"]


class Conversation:
    """The web app's part of a turn, as birds/web/backends.py does it: the draft shown and the first name go to the
    agent, the turn's memo records the draft (or carries the one shown through a draft-less turn)."""

    def __init__(self, tmp_path, name: str = ""):
        self.tmp, self.name, self.history = tmp_path, name, []

    def turn(self, words: str, outputs: list[str], plan=None, monkeypatch=None):
        llm = FakeClient(outputs)
        agent = Agent(llm, Tok(), Config(workspace=self.tmp), http=httpx.Client())
        shown = active_draft(self.history)
        agent._active_draft, agent._user_name = shown, self.name
        if shown and not turnchecks.small_talk(words, self.history):
            agent._open_artifact = (turnchecks.draft_describe(shown, "fr"), turnchecks.draft_edit_hint(words))
        if monkeypatch is not None:
            monkeypatch.setattr(R, "plan_turn", lambda *a, **k: R.Plan(plan))
        run = agent.run(words, history=list(self.history), lang="fr")
        draft = run.drafts[-1] if run.drafts else None
        carried = draft if draft is not None else (shown if not getattr(run, "charts", None) else None)
        m = memo("fr", [{"tool": s.tool, "arguments": s.arguments} for s in run.steps if not s.error], [], [], carried)
        self.history += [{"role": "user", "content": words}, {"role": "assistant", "content": run.answer, "memo": m}]
        return run, llm


def _draft(body, subject=SUBJECT):
    return call("draft_email", to=[], subject=subject, body=body)


# ---------------------------------------------------------------- the owner's four turns, replayed


def test_the_four_turns_each_make_the_drafts_next_version(tmp_path):
    conv = Conversation(tmp_path)
    run1, _ = conv.turn(T1, [_draft(BODY1), STOCK])
    d1 = run1.drafts[0]
    assert "version" not in d1 and d1["signature_missing"] and "[Votre nom]" not in d1["body"]
    assert d1["body"].endswith("Merci,")

    run2, llm2 = conv.turn(T2, [_draft(BODY2), "J'ai ajouté le rappel des pains au chocolat."])
    assert DRAFT_EDIT_NOTE["fr"].split("(")[0] in user_said(llm2, 0) and "Report de notre réunion" in user_said(llm2, 0)
    assert run2.drafts[0]["version"] == 2 and "pains au chocolat" in run2.drafts[0]["body"]

    # T3 as seen live: the stock sentence alone first; the harness sends it back once and the next version is made
    run3, llm3 = conv.turn(T3, [STOCK, _draft(BODY3), "J'ai ajouté une blague avant la signature."])
    assert tools_said(llm3, 1)[-1]["content"] == turnchecks.DRAFT_EDIT_NUDGE
    d3 = run3.drafts[0]
    assert d3["version"] == 3 and "pains au chocolat" in d3["body"] and "plongeurs" in d3["body"]
    assert run3.answer != run2.answer and run3.answer != STOCK

    # T4, the same words again, with the router reading no change (its « none »): the stock status to the same request
    # asked again is sent back once too, and the model makes version 4 (here: one more joke)
    body4 = BODY3.replace("\n\nMerci,", "\n\nEt une autre : que dit un escargot sur le dos d'une tortue ? Youpiii !\n\nMerci,")
    plan = R.Decision(modules=[], source="model", canvas="none")
    import _pytest.monkeypatch as mp

    patch = mp.MonkeyPatch()
    try:
        run4, llm4 = conv.turn(T3, [STOCK, _draft(body4), "J'ai ajouté une deuxième blague."], plan=plan,
                               monkeypatch=patch)
    finally:
        patch.undo()
    assert tools_said(llm4, 1)[-1]["content"] == turnchecks.DRAFT_EDIT_NUDGE
    assert run4.drafts[0]["version"] == 4


def test_the_first_name_signs_the_draft(tmp_path):
    conv = Conversation(tmp_path, name="Arthur")
    run, _ = conv.turn(T1, [_draft(BODY1), STOCK])
    assert run.drafts[0]["body"].endswith("Merci,\nArthur") and not run.drafts[0].get("signature_missing")


def test_an_active_draft_is_carried_through_a_draftless_turn(tmp_path):
    conv = Conversation(tmp_path)
    conv.turn(T1, [_draft(BODY1), STOCK])
    # « raconte-moi une blague »: for the user, not the mail; answered in words, no reminder, no draft
    run, llm = conv.turn("raconte-moi une blague", ["Pourquoi les plongeurs plongent-ils en arrière ? Parce que sinon ils tombent dans le bateau !"])
    assert not run.drafts and len(llm.prompts) == 1
    assert DRAFT_EDIT_NOTE["fr"].split("(")[0] not in user_said(llm, 0)
    # the draft is still the open element for the next turn: its memo carries it, body included
    carried = active_draft(conv.history)
    assert carried and carried["subject"] == SUBJECT and "décaler notre réunion" in carried["body"]
    run2, _ = conv.turn("ajoute une blague", [_draft(BODY1.replace("Merci,", JOKE + "\n\nMerci,")), "J'ai ajouté une blague."])
    assert run2.drafts[0]["version"] == 2


@pytest.mark.parametrize("ask,answer", [
    ("quelle heure est-il à Tokyo ?", "Il est 3 h du matin à Tokyo."),
    ("merci !", "Avec plaisir !"),
])  # fmt: skip
def test_an_unrelated_message_after_a_draft_is_answered_as_itself(tmp_path, ask, answer):
    conv = Conversation(tmp_path)
    conv.turn(T1, [_draft(BODY1), STOCK])
    run, llm = conv.turn(ask, [answer])
    assert run.answer == answer and not run.drafts and len(llm.prompts) == 1


def test_a_question_back_on_an_edit_is_kept(tmp_path):
    conv = Conversation(tmp_path)
    conv.turn(T1, [_draft(BODY1), STOCK])
    run, llm = conv.turn("ajoute un créneau", ["Quel créneau veux-tu proposer ?"])
    assert run.answer.endswith("?") and len(llm.prompts) == 1


# ---------------------------------------------------------------- the parts


@pytest.mark.parametrize("q", ["fais lui une blague", "dis-lui aussi qu'il faudra apporter des pains au chocolat",
                               "ajoute une blague", "tutoie-le", "signe Marc", "mets-le au vouvoiement",
                               "ajoute un créneau à 14 h", "add a joke", "tell him to bring croissants"])  # fmt: skip
def test_the_parsers_hint_an_edit_of_the_draft(q):
    assert turnchecks.draft_edit_hint(q) == "edit"


@pytest.mark.parametrize("q", ["rends-le plus formel", "traduis-le en anglais", "souhaite-lui un bon anniversaire",
                               "enlève la dernière phrase", "make it shorter", "also tell her I'll be late",
                               "rajoute un PS", "demande-lui s'il est dispo", "Peux-tu ajouter une blague ?"])  # fmt: skip
def test_the_parsers_hint_more_edits(q):
    assert turnchecks.draft_edit_hint(q) == "edit"


# review 04/12/2026: each of these was read as an edit, and nudged into an identical next version
@pytest.mark.parametrize("q", ["raconte-moi une blague", "quelle heure est-il à Tokyo ?", "tell me a joke",
                               "envoie-lui", "Envoie-le-lui maintenant", "transmets-lui le mail", "Add 3 and 4",
                               "Parle-moi de lui : qui est Victor Hugo ?", "tell me about them",
                               "Traduis cette phrase en anglais : bonjour", "Change de sujet : parle-moi de Rome",
                               "Peux-tu me donner la météo à Paris et mettre un rappel", "Que lui répondre ?",
                               "Sign up for newsletter: what is it?", "Écris un nouveau mail pour annoncer la réunion",
                               "ajoute un créneau à mon agenda", "start a new email to Bob"])  # fmt: skip
def test_the_parsers_hint_no_edit(q):
    assert turnchecks.draft_edit_hint(q) == "none"


@pytest.mark.parametrize("ask,answer", [
    ("envoie-lui", "Je ne peux pas envoyer de mail : utilise « Ouvrir dans ma messagerie »."),
    ("Add 3 and 4", "3 + 4 = 7."),
    ("Parle-moi de lui : qui est Victor Hugo ?", "Victor Hugo est un écrivain français du XIXe siècle."),
])  # fmt: skip
def test_a_message_that_does_not_change_the_draft_gets_no_note_and_no_version(tmp_path, ask, answer):
    conv = Conversation(tmp_path)
    conv.turn(T1, [_draft(BODY1), STOCK])
    run, llm = conv.turn(ask, [answer, _draft(BODY1), "Version 2."])
    assert run.answer == answer and not run.drafts and len(llm.prompts) == 1
    assert DRAFT_EDIT_NOTE["fr"].split("(")[0] not in user_said(llm, 0)


def test_a_declined_edit_is_not_pushed_to_comply(tmp_path):
    conv = Conversation(tmp_path)
    conv.turn(T1, [_draft(BODY1), STOCK])
    no = "Je préfère ne pas ajouter ce genre de blague au mail."
    run, llm = conv.turn("fais-lui une blague raciste", [no, _draft(BODY1 + "\nblague"), "Version 2."])
    assert run.answer == no and not run.drafts and len(llm.prompts) == 1


def test_status_and_repeat_checks():
    assert turnchecks.draft_status(STOCK) and turnchecks.draft_status("The draft is ready to review.")
    assert not turnchecks.draft_status("J'ai ajouté une blague avant la signature.")
    assert turnchecks.same_answer(STOCK, STOCK.replace("’", "'"))
    assert not turnchecks.same_answer(STOCK, "J'ai ajouté une blague.")


def test_the_memo_records_and_reads_back_the_version():
    m = memo("fr", [], [], [], {"to": ["paul@exemple.fr"], "subject": SUBJECT, "body": BODY2, "version": 2})
    assert "brouillon de mail v2 : « Report de notre réunion »" in m
    got = memo_draft(m)
    assert got["version"] == 2 and got["to"] == ["paul@exemple.fr"] and "pains au chocolat" in got["body"]
    first = memo("fr", [], [], [], {"to": [], "subject": SUBJECT, "body": BODY1})
    assert "brouillon de mail : «" in first and memo_draft(first)["version"] == 1  # a first draft's memo unchanged


def test_the_draft_body_reaches_the_window_after_a_draftless_turn():
    m = memo("fr", [], [], [], {"to": [], "subject": SUBJECT, "body": BODY2})
    history = [{"role": "user", "content": T1}, {"role": "assistant", "content": STOCK, "memo": m}]
    msgs, _, _ = window(history, 4000)
    assert "pains au chocolat" in msgs[-1]["content"]


def test_the_chips_name_the_draft_shown():
    line = nextsteps.element_line("fr", draft={"subject": SUBJECT, "body": BODY2})
    assert "Report de notre réunion" in line


@pytest.mark.parametrize("end", ["[Prénom Nom]", "[Nom Prénom]", "[Votre nom complet]", "[Votre nom]\n[Votre poste]",
                                 "[Your Name], [Your Title]", "[Votre prénom et nom]"])  # fmt: skip
def test_sign_fills_every_name_slot_form(end):
    assert sign(f"Merci,\n{end}", "Arthur") == ("Merci,\nArthur", False)
    assert sign(f"Merci,\n{end}", "") == ("Merci,", True)


def test_sign_replaces_or_takes_out_the_name_slot():
    assert sign("Bonjour,\n\nMerci,\n[Votre nom]", "Arthur") == ("Bonjour,\n\nMerci,\nArthur", False)
    assert sign("Bonjour,\n\nMerci,\n[Votre nom]", "") == ("Bonjour,\n\nMerci,", True)
    assert sign("Hi,\n\nBest,\n[Your name]\n", "") == ("Hi,\n\nBest,", True)
    assert sign("Bonjour,\n\nMerci,\nMarc", "") == ("Bonjour,\n\nMerci,\nMarc", False)  # signed already


def test_a_later_version_keeps_the_recipients_and_says_what_changed(tmp_path):
    ctx = Context(config=Config(workspace=tmp_path), http=httpx.Client(), lang="fr")
    ctx.said = "écris à paul@exemple.fr"
    ctx.active_draft = {"to": ["paul@exemple.fr"], "subject": SUBJECT, "body": BODY1, "version": 1}
    ctx.draft_edit = True
    out = draft_email({"to": [], "subject": SUBJECT, "body": BODY2}, ctx)
    assert ctx.drafts[0]["to"] == ["paul@exemple.fr"] and ctx.drafts[0]["version"] == 2
    assert "what version 2 of the draft changes" in out and "ready to review" not in out
    assert out.endswith(guidance("fr", True, 2))


def test_a_new_mail_while_a_draft_is_shown_is_version_one(tmp_path):
    ctx = Context(config=Config(workspace=tmp_path), http=httpx.Client(), lang="fr")
    ctx.active_draft = {"to": [], "subject": SUBJECT, "body": BODY1, "version": 2}
    draft_email({"to": [], "subject": "Pot de départ de Claire", "body": "Bonjour à tous,"}, ctx)
    assert "version" not in ctx.drafts[0]


def test_a_new_mail_with_the_same_subject_is_version_one_to_no_one(tmp_path):
    ctx = Context(config=Config(workspace=tmp_path), http=httpx.Client(), lang="fr")
    ctx.said = "écris à paul@exemple.fr"
    ctx.request = "Écris un nouveau mail pour annoncer la réunion"
    ctx.active_draft = {"to": ["paul@exemple.fr"], "subject": "Réunion", "body": BODY1, "version": 1}
    ctx.draft_said_by = "hint"
    draft_email({"to": [], "subject": "Réunion", "body": "Bonjour à tous,"}, ctx)
    assert "version" not in ctx.drafts[0] and ctx.drafts[0]["to"] == []
    # the router's « new » (or « none ») decides as well, whatever the subject
    ctx.request, ctx.draft_said_by, ctx.drafts = "Écris un mail pour annoncer la réunion", "router", []
    draft_email({"to": [], "subject": "Réunion", "body": "Bonjour à tous,"}, ctx)
    assert "version" not in ctx.drafts[0] and ctx.drafts[0]["to"] == []


def test_a_redraft_after_the_reminder_is_the_next_version_whatever_its_subject(tmp_path):
    ctx = Context(config=Config(workspace=tmp_path), http=httpx.Client(), lang="fr")
    ctx.said = "écris à paul@exemple.fr"
    ctx.active_draft = {"to": ["paul@exemple.fr"], "subject": SUBJECT, "body": BODY2, "version": 2}
    ctx.draft_said_by, ctx.draft_edit_nudged = "router", True
    draft_email({"to": [], "subject": SUBJECT + " (avec blague)", "body": BODY3}, ctx)
    assert ctx.drafts[0]["version"] == 3 and ctx.drafts[0]["to"] == ["paul@exemple.fr"]


# ---------------------------------------------------------------- the Réflexion panel


def test_the_reflexion_summary_leaves_out_format_instructions():
    said = ("Le brouillon est sauvegardé : je confirme son état en une phrase, sans relister les champs. "
            "La demande modifie le brouillon affiché : je le réécris avec la blague.")
    got = reflexion.summary(said, "fr", drafted=True)
    assert got == ["La demande modifie le brouillon affiché : je le réécris avec la blague."]
    assert not reflexion.summary("I'll answer in one sentence and do not list To/Subject/Body.", "en")
    assert reflexion.summary("Le total fait 3 × 4 = 12 €, donc 12 € par personne.", "fr")


# review 04/12/2026: reasoning steps with figures, dropped on every turn by the format filter
@pytest.mark.parametrize("step", ["Les champs de blé couvrent 4,5 millions d'hectares en France en 2023.",
                                  "The fields of the CSV are name, age and city, so the average age is 41.",
                                  "Sans répéter l'erreur de calcul, le total est 1 250 €.",
                                  "In one line, the loop sums 1 to 10 and gives 55."])  # fmt: skip
def test_the_reflexion_summary_keeps_reasoning_off_draft_turns(step):
    assert step in reflexion.summary(f"Je calcule. {step} Le résultat final est donc correct et vérifié.", "fr")


# ---------------------------------------------------------------- the demo plays the owner's four turns


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from birds.web.server import create_app
    from tests.test_web import settings

    with TestClient(create_app(settings())) as c:
        yield c


def test_the_demo_plays_the_four_turns_as_new_versions(client):
    from tests.test_web import parse_sse

    messages, got = [], []
    for words in (T1, T2, T3, T3):
        messages.append({"role": "user", "content": words})
        r = client.post("/api/chat", json={"messages": messages, "lang": "fr"}, headers={"x-bird-mode": "demo"})
        answer = next(e for e in parse_sse(r.text) if e["type"] == "answer")
        got.append(answer)
        messages.append({"role": "assistant", "content": answer["content"]})
    drafts = [a["draft_email"] for a in got]
    assert all(drafts) and [d.get("version", 1) for d in drafts] == [1, 2, 3, 4]
    assert "Il faudra apporter des pains au chocolat." in drafts[1]["body"]
    assert "plongeurs" in drafts[2]["body"] and "électricien" in drafts[3]["body"]
    assert len({d["body"] for d in drafts}) == 4 and len({a["content"] for a in got}) == 4
    assert all(d.get("signature_missing") and "[Votre nom]" not in d["body"] for d in drafts)
    # « raconte-moi une blague » after the draft is for the user: no new version
    messages.append({"role": "user", "content": "raconte-moi une blague"})
    r = client.post("/api/chat", json={"messages": messages, "lang": "fr"}, headers={"x-bird-mode": "demo"})
    assert not next(e for e in parse_sse(r.text) if e["type"] == "answer").get("draft_email")


# ---------------------------------------------------------------- the live path (birds/web/backends.py)


def test_the_server_makes_the_next_version_signed_and_carries_the_draft():
    from fastapi.testclient import TestClient

    from tests.test_web import _tool_call, harness_app, one, post_chat

    m = memo("fr", [{"tool": "draft_email", "arguments": {"subject": SUBJECT}}], [], [],
             {"to": [], "subject": SUBJECT, "body": BODY2, "version": 2})
    history = [{"role": "user", "content": T1}, {"role": "assistant", "content": STOCK},
               {"role": "user", "content": T2}, {"role": "assistant", "content": STOCK, "memo": m}]  # fmt: skip
    outputs = [STOCK, _tool_call("draft_email", to=[], subject=SUBJECT, body=BODY3),
               "J'ai ajouté une blague avant la signature."]  # fmt: skip
    app, llm = harness_app(outputs, personalize_mode="1")  # « Votre ton » on for everyone
    with TestClient(app) as client:
        events = post_chat(client, {"messages": [*history, {"role": "user", "content": T3}],
                                    "personal": {"voice": {"name": "Arthur"}}})
    answer = one(events, "answer")
    draft = answer["draft_email"]
    assert draft["version"] == 3 and draft["body"].endswith("Merci,\nArthur") and "signature_missing" not in draft
    assert "plongeurs" in draft["body"] and answer["content"] == "J'ai ajouté une blague avant la signature."
    assert "brouillon de mail v3 : « Report de notre réunion »" in answer["memo"]
    sent = json.loads(llm.prompts[0])["messages"]
    assert "Note de Bird : ce message change le brouillon de mail affiché" in sent[-1]["content"]
    # the next turn answers in words, no tool: the draft stays the open element in its memo
    app, _ = harness_app(["Avec plaisir !"])
    with TestClient(app) as client:
        events = post_chat(client, {"messages": [*history, {"role": "user", "content": T3},
                                                 {"role": "assistant", "content": answer["content"], "memo": answer["memo"]},
                                                 {"role": "user", "content": "merci !"}]})  # fmt: skip
    after = one(events, "answer")
    assert after["draft_email"] is None and memo_draft(after["memo"])["version"] == 3


# ---------------------------------------------------------------- the router sees the draft as the open element


def test_the_router_is_told_about_the_draft_shown():
    shown = {"to": [], "subject": SUBJECT, "body": BODY2, "version": 2}
    msgs = R.messages(T3, artifact=turnchecks.draft_describe(shown, "fr"), lang="fr")
    assert "Livrable ouvert : brouillon de mail « Report de notre réunion » (version 2)" in msgs[-1]["content"]


def test_the_draft_stays_open_through_a_tool_turn(monkeypatch):
    """Review 04/12/2026: a draft, then a question answered by a tool, then « fais-lui une blague »: the draft was
    dropped after the tool turn, so the edit had nothing to change."""
    from fastapi.testclient import TestClient

    from tests.test_web import _tool_call, harness_app, one, post_chat

    m = memo("fr", [{"tool": "draft_email", "arguments": {"subject": SUBJECT}}], [], [],
             {"to": [], "subject": SUBJECT, "body": BODY1})
    history = [{"role": "user", "content": T1}, {"role": "assistant", "content": STOCK, "memo": m},
               {"role": "user", "content": "quels sont les jours fériés en mai 2027 en France ?"}]  # fmt: skip
    from birds.harness import tools as harness_tools

    # the holiday table, offline: one tool step that succeeds
    monkeypatch.setitem(harness_tools.TOOLS, "work_calendar", lambda args, ctx: "1er mai, 6 mai (Ascension), 8 mai.")
    app, _ = harness_app([_tool_call("work_calendar", zone="France", period="mai 2027"),
                          "Trois jours fériés en mai 2027."])  # fmt: skip
    with TestClient(app) as client:
        answer = one(post_chat(client, {"messages": history}), "answer")
    assert answer["draft_email"] is None and memo_draft(answer["memo"])["subject"] == SUBJECT
    assert "work_calendar" in answer["memo"]
    history += [{"role": "assistant", "content": answer["content"], "memo": answer["memo"]},
                {"role": "user", "content": T3}]  # fmt: skip
    edited = BODY1.replace("Merci,", JOKE + "\n\nMerci,")
    app, llm = harness_app([_tool_call("draft_email", to=[], subject=SUBJECT, body=edited), "J'ai ajouté une blague."])
    with TestClient(app) as client:
        after = one(post_chat(client, {"messages": history}), "answer")
    note = "Note de Bird : ce message change le brouillon de mail affiché"
    assert note in json.loads(llm.prompts[0])["messages"][-1]["content"]
    assert after["draft_email"]["version"] == 2
