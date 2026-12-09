"""draft_email (never sends) and run_python (on Bird Runner when one is configured; the local mode is NOT a sandbox)."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile

from birds.harness import runner
from birds.harness.guard import ToolError

_ADDRESS = re.compile(r"[^@\s<>,;\"']+@[^@\s<>,;\"']+\.[^@\s<>,;\"'.]+")


def recipients(to: list) -> tuple[list[str], str]:
    """(email addresses, the rest): 'Marc Petit' is not an address, so it is shown as a name to complete instead
    of ending up in the mailto: link. 'Marc <marc@x.fr>' keeps its address."""
    addresses, names = [], []
    for item in to or []:
        text = " ".join(str(item).split())
        m = _ADDRESS.search(text)
        if m and m.group(0) not in addresses:
            addresses.append(m.group(0))
        elif text and not m:
            names.append(text)
    return addresses, ", ".join(names)


def given_by_user(address: str, ctx) -> bool:
    """An address someone wrote: the user (this message, an earlier one, a document they attached) or a page read
    for this request (a contact page; a tainted run asks the user to confirm, guard.py). Never one the model made up:
    « proprietaire@email.com » for « mon propriétaire » is not an address anyone gave."""
    seen = " ".join([ctx.said, ctx.request, ctx.message, *(text for _kind, text in ctx.fetched)])
    return re.search(rf"(?<![\w.+-]){re.escape(address)}(?![\w-])", seen, re.I) is not None


# the slots a draft leaves at its end (« [Votre nom] », « [Prénom Nom] », « [Votre nom complet] », « [Votre nom]\n
# [Votre poste] », "[Your name]"): the person's first name when « Votre ton » gives it, else a fillable « Signature »
# field on the card; never a bracket left in the body (review 04/12/2026). One of the trailing slots names the person.
_SLOT_WORDS = (
    r"(?:votre|vos|ton|ta|tes|your|the)?\s*(?:pr[ée]nom|nom|name|first\s+name|last\s+name|full\s+name|signature|"
    r"poste|fonction|titre|title|position|r[ôo]le|role|job\s+title|entreprise|soci[ée]t[ée]|company|organisation|"
    r"organization|service|d[ée]partement|department|t[ée]l[ée]phone|t[ée]l\.?|phone|num[ée]ro|number|coordonn[ée]es|"
    r"contact(?:\s+details)?|e-?mail|adresse|address)"
)
_SLOT = rf"\[\s*{_SLOT_WORDS}(?:\s*(?:et|and|&|/|,|-)?\s*{_SLOT_WORDS})*(?:\s+complet|\s+complète|\s+complete)?\s*\]"
_NAME_SLOTS = re.compile(rf"(?:\n[ \t]*{_SLOT}(?:[ \t]*(?:,|-|\||/)?[ \t]*{_SLOT})*[ \t]*)+\s*$", re.I)
_NAMES_PERSON = re.compile(r"pr[ée]nom|\bnom\b|name|signature", re.I)


def sign(body: str, name: str) -> tuple[str, bool]:
    """(body, signature_missing): the trailing slots replaced by ``name``, or taken out (the card asks for it).
    A body with no slot is left as written (signed by the person, or by no one: their choice)."""
    m = _NAME_SLOTS.search(body or "")
    if not m or not _NAMES_PERSON.search(m.group(0)):
        return body, False
    head = body[: m.start()].rstrip()
    return (head + "\n" + name, False) if name else (head, True)


def guidance(lang: str, has_to: bool, version: int = 1) -> str:
    """The tool result's guidance line, also the synth data's (corporate_v2_base.draft_result): one sentence on what
    this version is (a first draft, or what changed), never a stock line repeated turn after turn."""
    what = ("saying the draft is ready to review" if version <= 1 else
            f"saying in a few words what version {version} of the draft changes")
    return (
        "\nDraft saved and shown as a card (copy buttons, open-in-mail-app link). You cannot send emails: never "
        # the conversation's language, never the draft's (live 02/12/2026: « traduis-le en anglais » in a French
        # conversation was answered « The draft is ready »)
        f"offer to send it. Answer with one natural sentence in {'English' if lang == 'en' else 'French'} (the "
        f"conversation's language, whatever the draft's) {what}"
        + (" and that the recipient's address is to be added on the card" if not has_to else "")
        + "; do not list To/Subject/Body, do not repeat the text and write no email address."
    )


# The tool result is all the model knows about the card, and a small model echoes its wording. It is written in the
# run's language (the English « ready to review » came back as « prêt à votre review » in French answers), asks for
# a one-line summary of what the draft says (the next turn knows it too), and no « not sent » disclaimer: the card
# already shows it. Recorded live: docs/measures/followups-2026-11-28-verify.json (v_mail_pot, v_linkedin).
# A change to the draft shown (ctx.active_draft, « fais-lui une blague ») is its next version: same recipients
# unless new ones are given, and an answer that says what changed (owner's report 04/12/2026: the stock « Le
# brouillon est prêt à relire » came back three turns in a row).
def draft_email(args: dict, ctx) -> str:
    lang = getattr(ctx, "lang", "fr") or "fr"
    to, hint = recipients(list(args["to"]))
    made_up = [a for a in to if not given_by_user(a, ctx)]
    to = [a for a in to if a not in made_up]
    from birds.harness.brandguard import unsign

    active = getattr(ctx, "active_draft", None) or None
    subject = str(args["subject"])
    # the draft's next version: the router (or, when it is off, the parsers' guess) read a change to it, or the
    # reminder to make that version was sent this turn. The same subject counts only when the router did not answer
    # and no other mail is asked (« écris un nouveau mail … » with the same subject is version 1, to no one).
    from birds.harness.turnchecks import NEW_MAIL

    same = " ".join(subject.lower().split()) == " ".join(str((active or {}).get("subject") or "").lower().split())
    same = same and getattr(ctx, "draft_said_by", "") != "router" and not NEW_MAIL.search(str(getattr(ctx, "request", "") or ""))
    edit = bool(active) and (bool(getattr(ctx, "draft_edit", False)) or bool(getattr(ctx, "draft_edit_nudged", False))
                             or same)
    if edit and not to and not hint:  # the recipients of the draft shown stay, when the user had given them
        to = [a for a in active.get("to") or [] if _ADDRESS.fullmatch(a) and given_by_user(a, ctx)]
    # the user's mail, never signed « Bird » (« Merci,\nBird », brand bench 02/12): the user's name, or a slot
    body, unsigned = sign(unsign(str(args["body"]), lang), getattr(ctx, "user_name", "") or "")
    version = int(active.get("version") or 1) + 1 if edit else 1
    draft = {"to": to, "subject": subject, "body": body, "tone": args.get("tone") or "neutral"}
    if version > 1:
        draft["version"] = version
    if unsigned:
        draft["signature_missing"] = True  # the card shows a « Signature » field the copy and mailto: use
    if hint:
        draft["to_hint"] = hint  # shown on the card as a recipient to complete
    ctx.drafts.append(draft)  # shown by the UI; the harness has no way to send mail
    if made_up:
        ctx.step_info = {**(getattr(ctx, "step_info", None) or {}), "rejected": made_up}  # never shown in the answer
    state = {"draft": "saved", "shown_as_card": True, "sent": False, "can_send": False,
             "recipient_missing": not to, "made_up_address_removed": bool(made_up)}  # fmt: skip
    if version > 1:
        state["version"] = version
    if unsigned:
        state["signature_on_card"] = True
    if hint:
        state["recipient_to_complete"] = hint
    # compact facts + one guidance line: the old « To: … Subject: … » template was copied as is into the answer
    # (« The note is ready to review. To: colleague@example.com. Subject: … Body: … », 3/3 EN brand-eval runs)
    return json.dumps(state, ensure_ascii=False) + guidance(lang, bool(to), version)


def _limits(cpu_s: int):
    def apply():  # runs in the child just before exec
        import resource

        resource.setrlimit(resource.RLIMIT_CPU, (cpu_s, cpu_s + 1))
        resource.setrlimit(resource.RLIMIT_FSIZE, (10_000_000, 10_000_000))
        resource.setrlimit(resource.RLIMIT_AS, (2_000_000_000, 2_000_000_000))

    return apply


TERMINAL_CODE, TERMINAL_OUT, TERMINAL_ERR = 2400, 3200, 1200  # characters kept on the card (8 kB in all)


def terminal_card(code: str, got: dict, files: list[str], lang: str = "python") -> dict:
    """The « Exécution » card (birds/web/static/terminal.js): what the runner really ran and printed, nothing else.
    A long output keeps its end (where the result and the error are), and the card says so."""
    out, err = str(got.get("stdout") or ""), str(got.get("stderr") or "")
    ms = got.get("duration_ms")
    return {"type": "terminal", "v": 1, "lang": lang, "code": code[:TERMINAL_CODE],
            "stdout": out[-TERMINAL_OUT:].strip("\n"), "stderr": err[-TERMINAL_ERR:].strip("\n"),
            "cut": bool(got.get("truncated")) or len(out) > TERMINAL_OUT or len(err) > TERMINAL_ERR,
            "exit_code": int(got.get("exit_code") or 0), "timed_out": bool(got.get("timed_out")),
            "ms": int(ms) if isinstance(ms, (int, float)) else None, "files": files,
            "isolated": got.get("network") == "isolated"}  # fmt: skip


def run_python(args: dict, ctx) -> str:
    cfg = ctx.config
    if runner.configured(cfg):  # a remote, disposable machine: nothing runs on the application's own
        try:
            got = runner.execute(cfg, str(args["code"]), timeout=cfg.python_wall_s, session=runner.session_of(cfg, ctx))
        except runner.RunnerError as e:
            raise ToolError(str(e)) from None
        if got.get("timed_out"):
            raise ToolError(f"the code ran longer than {cfg.python_wall_s:g} s and was stopped")
        out = str(got.get("stdout") or "")[-4000:]
        if got.get("exit_code"):
            out += f"\n[exit code {got['exit_code']}]\n" + str(got.get("stderr") or "")[-1500:]
        files = [str(f.get("name"))[:80] for f in got.get("files") or [] if isinstance(f, dict) and f.get("name")][:12]
        ctx.step_info = {**(getattr(ctx, "step_info", None) or {}),
                         "runner": {"remote": True, "ms": got.get("duration_ms"), "files": files},
                         "widget": terminal_card(str(args["code"]), got, files)}  # fmt: skip
        return out.strip() or "(no output)"
    if not cfg.allow_python:
        raise ToolError(
            "run_python is not enabled on this deployment. Do the calculation directly, or say that code execution is unavailable."
        )
    with tempfile.TemporaryDirectory(prefix="bird_py_") as tmp:
        # -I: isolated mode (no user site, no PYTHON* variables, no cwd on sys.path). The environment is emptied so
        # no token, proxy setting or credential of the host process is handed to the code. This is hygiene, not
        # isolation: the code still runs as the same user and can open files and sockets.
        try:
            p = subprocess.run(
                [sys.executable, "-I", "-c", args["code"]],
                cwd=tmp,
                capture_output=True,
                text=True,
                timeout=cfg.python_wall_s,
                env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "HOME": tmp},
                stdin=subprocess.DEVNULL,
                preexec_fn=_limits(cfg.python_cpu_s),
            )
        except subprocess.TimeoutExpired:
            raise ToolError(f"the code ran longer than {cfg.python_wall_s:g} s and was stopped") from None
    out = p.stdout[-4000:]
    if p.returncode != 0:
        out += f"\n[exit code {p.returncode}]\n" + p.stderr[-1500:]
    return out.strip() or "(no output)"
