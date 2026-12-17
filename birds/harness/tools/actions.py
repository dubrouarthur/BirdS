"""draft_email (never sends) and run_python (on Bird Runner when one is configured; the local mode is NOT a sandbox)."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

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
    revise = getattr(ctx, "draft_revise", None)
    if isinstance(revise, bool):  # agent-first: the model said it itself (agentfirst.adapt), no rule decides
        edit = bool(active) and revise
        ctx.draft_revise = None  # one call's answer: a second draft in the same turn says its own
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


def terminal_card(code: str, got: dict, files: list[str], lang: str = "python", *,
                  runner_kind: str | None = None) -> dict:
    """The « Exécution » card (birds/web/static/terminal.js): what the runner really ran and printed, nothing else.
    A long output keeps its end (where the result and the error are), and the card says so.
    Only the caller knows the selected route. Never infer it from output or network access."""
    from birds.harness import pyfix

    out, err = str(got.get("stdout") or ""), pyfix.short_paths(str(got.get("stderr") or ""))
    ms = got.get("duration_ms")
    return {"type": "terminal", "v": 1, "lang": lang, "code": code[:TERMINAL_CODE],
            "stdout": out[-TERMINAL_OUT:].strip("\n"), "stderr": err[-TERMINAL_ERR:].strip("\n"),
            "cut": bool(got.get("truncated")) or len(out) > TERMINAL_OUT or len(err) > TERMINAL_ERR,
            "exit_code": int(got.get("exit_code") or 0), "timed_out": bool(got.get("timed_out")),
            "ms": int(ms) if isinstance(ms, (int, float)) else None, "files": files,
            "isolated": got.get("network") == "isolated", **_card_network(got),
            **({"runner_kind": runner_kind} if runner_kind in ("private", "shared") else {})}  # fmt: skip


def _card_network(got: dict) -> dict:
    """What the card says of the run's network (v5): the package registries it reached through the runner's gate and
    what the gate refused, from the runner's own count; nothing when the gate was closed."""
    if not got.get("packages"):
        return {}
    rows = [{"host": str(e.get("host") or "?")[:60], "down": int(e.get("down") or 0), "denied": int(e.get("denied") or 0)}
            for e in (got.get("egress") or []) if isinstance(e, dict)][:6]  # fmt: skip
    return {"packages": True, "egress": rows, **({"blocked": True} if got.get("blocked") else {})}


RUNNER_DIR = "runner"  # under <workspace>/bird_out: the files a run wrote on the remote computer, brought back
RUNNER_SEND = 8  # files of the conversation put on the remote computer for a run (Config.runner_files per model)
RUNNER_BACK = 8  # files a run wrote that are brought back as downloads
RUNNER_BACK_BYTES = 12_000_000  # in all
RUNNER_LIST_TOP = 50  # deploy/runner/runner.py LIST_TOP. A full listing may be truncated.
RUNNER_BOOKS = (".xlsx", ".xlsm")
RUNNER_TEMP_BOOK = re.compile(r"^(?:~\$|\.|_|(?:tmp|temp|scratch|intermediate|recalc)(?:[-_. ]|$))|[.-](?:tmp|part)\.", re.I)


def _files_cap(cfg, default: int) -> int:
    """Files sent to one run, or brought back from it: the model's profile (Config.runner_files), never below the
    default. The byte limits (RUNNER_BACK_BYTES, runner.MAX_TRANSFER) are the runner's own and stay the same."""
    return max(default, int(getattr(cfg, "runner_files", default) or default))


def _out_caps(cfg) -> tuple[int, int]:
    """(stdout, stderr) characters of a run passed back to the model: the model's profile (birds/harness/models.py)."""
    return (max(1, int(getattr(cfg, "runner_out_chars", 4000) or 4000)),
            max(1, int(getattr(cfg, "runner_err_chars", 1500) or 1500)))  # fmt: skip
_RUNNER_NAME = re.compile(r"[A-Za-z0-9À-ÿ_][A-Za-z0-9À-ÿ._ ()+,=@-]{0,119}")  # the runner's own rule for a file name


# the files Bird delivered in EARLIER turns of the conversation (a document it made, a figure a run drew, a converted
# file), sent back by the app like the attachments and written here by the web backend (birds/web/made.py): one folder
# per turn, « 007/figure-1.png ». Inputs only, exactly as untrusted as an attachment; never a result of this run.
MADE_DIR = ".bird_made"
NOW_TURN = 9999  # the deliverable open in the canvas, as it stands now (its current version): the newest of all


def _own_files(ctx) -> dict[str, Path]:
    """The attachments, the documents Bird made in this run and the pictures sent with the message."""
    from birds.harness.office_media import USER_DIR
    from birds.harness.tools.files import OUT_DIR, _near_files

    root = ctx.workspace.resolve()
    made = [root / rel for rel in ctx.files if RUNNER_DIR not in Path(rel).parts and (root / rel).is_file()]
    out: dict[str, Path] = {}
    for f in [*_near_files(root), *made]:
        if "canvas" in f.relative_to(root).parts[:1] or (OUT_DIR in f.parts and f not in made):
            continue
        out.setdefault(f.name, f)
    pictures = root / USER_DIR
    if pictures.is_dir():
        for f in sorted(p for p in pictures.iterdir() if p.is_file() and not p.name.startswith("."))[:RUNNER_SEND]:
            plain = re.sub(r"^\d\d-", "", f.name)  # « 01-photo.jpg » (office_media.keep_user_images) → « photo.jpg »
            out.setdefault(plain if plain not in out else f.name, f)
    return out


def made_groups(workspace) -> list[tuple[int, dict[str, Path]]]:
    """[(turn, {name: path})] of the files Bird delivered in earlier turns, the newest turn first. A name appears
    once, in its newest turn."""
    root = Path(workspace).resolve() / MADE_DIR
    if not root.is_dir() or root.is_symlink():
        return []
    seen: set[str] = set()
    out = []
    turns = (d for d in root.iterdir() if d.is_dir() and not d.is_symlink() and d.name.isdigit())
    for d in sorted(turns, key=lambda d: -int(d.name)):
        group = {f.name: f for f in sorted(d.iterdir())
                 if f.is_file() and not f.is_symlink() and not f.name.startswith(".") and f.name not in seen}
        seen |= set(group)
        if group:
            out.append((int(d.name), group))
    return out


def conversation_files(ctx) -> dict[str, Path]:
    """{name on the remote computer: path here} of the conversation's files a run or a file job may work on: the
    attachments, the documents Bird made in this run, the pictures sent with the message (their copies, under the
    name the person gave them), then the files Bird delivered in earlier turns (the newest first). Never the open
    canvas's own working files."""
    out = _own_files(ctx)
    for _, group in made_groups(ctx.workspace):
        for name, f in group.items():
            out.setdefault(name, f)
    # a name the remote computer would refuse (« Capture d’écran 2026-12-09 à 21.04.11.png »: the typographic
    # apostrophe of a Mac's screenshots) travels under a plain one, never left out of the jobs
    safe: dict[str, Path] = {}
    for name, f in out.items():
        if _RUNNER_NAME.fullmatch(name):
            safe[name] = f
            continue
        # Two Greek titles can both reduce to "fichier.pdf". Keep both and
        # never take the name of a real attachment still to come.
        alias = runner_name(name)
        stem, suffix = Path(alias).stem, Path(alias).suffix
        i = 1
        while alias in out or alias in safe:
            i += 1
            tail = f"-{i}{suffix[:16]}"
            alias = stem[:120 - len(tail)] + tail
        safe[alias] = f
    return safe


def runner_name(name: str) -> str:
    """``name`` as the remote computer accepts it: its own letters kept, anything else a hyphen."""
    plain = re.sub(r"[^A-Za-z0-9À-ÿ._ ()+,=@-]", "-", name.replace("’", "-").replace("'", "-"))[:120]
    return plain if _RUNNER_NAME.fullmatch(plain) else "fichier" + (Path(name).suffix.lower() if re.fullmatch(r"\.[A-Za-z0-9]{1,8}", Path(name).suffix) else "")


PICTURE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".gif")  # what a document takes (re-encoded); never SVG


def conversation_pictures(ctx) -> dict[str, Path]:
    """{name: path} of the pictures a document of this run may place by name (« ![légende](figure-1.png) »): what a
    run of this turn drew on the remote computer, then the conversation's own (sent with the message, delivered in
    earlier turns). The newest first; a name is a key here, never a path."""
    root = ctx.workspace.resolve()
    out: dict[str, Path] = {}
    for rel in reversed(list(getattr(ctx, "files", None) or [])):
        f = root / rel
        if RUNNER_DIR in Path(rel).parts and f.suffix.lower() in PICTURE_SUFFIXES and f.is_file():
            out.setdefault(f.name, f)
    for name, f in conversation_files(ctx).items():
        if f.suffix.lower() in PICTURE_SUFFIXES:
            out.setdefault(name, f)
    return out


_SIDECAR = re.compile(r"\.(?:jpe?g|png|webp|heic|gif|bmp|tiff?)\.txt$", re.I)  # what Bird read in a picture: not a file


def _takes(name: str, f: Path) -> bool:
    return bool(_RUNNER_NAME.fullmatch(name)) and not _SIDECAR.search(name) and f.stat().st_size <= runner.MAX_TRANSFER


def job_files(ctx) -> list[str]:
    """The names a file job may be given (filejobs.check): the conversation's files the runner can take."""
    names = [n for n, f in conversation_files(ctx).items() if _takes(n, f)]
    # what an earlier job of this run made is already on the remote computer and comes first: « convertis ce Word
    # en PDF puis en JPG » chains on the PDF just made, the newest result first
    made = [n for n in reversed(getattr(ctx, "_runner_made", None) or []) if n not in names]
    return [*made, *names]


RUNNER_TRANSFERS = 3  # files sent or read back at the same time (the runner serves 4 requests at once)


def _together(fn, items: list) -> list:
    """``fn`` on each item, a few at a time, results in order: the files of a turn travel together, not in a row."""
    if len(items) < 2:
        return [fn(i) for i in items]
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=min(RUNNER_TRANSFERS, len(items))) as pool:
        return list(pool.map(fn, items))


def job_tiers(ctx) -> list[list[str]]:
    """The same names as ``job_files``, as the groups a request can mean, the likeliest first; a job takes the first
    group that can feed it (``job_inputs``), and the hint reads them in the same order (``intents.file_job``).

    « Convertis-le en PDF » right after Bird made a document means that document, not every Word file of the
    conversation; « fusionne ces deux PDF » with two PDFs attached means those two, not a PDF made earlier too.
    Order: what an earlier step of this run made; the files this message brings; what Bird delivered last (the
    open deliverable as it stands, then the latest turn that made files); the attachments; each older turn;
    everything together."""
    own = [n for n, f in _own_files(ctx).items() if _takes(n, f)]
    run_made = [n for n in reversed(getattr(ctx, "_runner_made", None) or [])]
    groups = [[n for n, f in g.items() if _takes(n, f) and n not in own] for _, g in made_groups(ctx.workspace)]
    groups = [g for g in groups if g]
    tiers = [run_made]
    if getattr(ctx, "attached", False):
        tiers += [own, *groups]
    else:
        tiers += [*groups[:1], own, *groups[1:]]
    tiers.append(job_files(ctx))
    out: list[list[str]] = []
    for t in tiers:
        if t and t not in out:
            out.append(t)
    return out


def job_inputs(ctx, job: str, params: dict | None = None) -> list[str]:
    """The files ``job`` works on: the first group of ``job_tiers`` that can feed it (filejobs.JobError when none
    can, raised on the whole list so the message counts every file of the conversation)."""
    from birds.harness import filejobs

    if not getattr(filejobs.JOBS.get(str(job)), "inputs", None):
        # an archive takes any file: everything at hand, or, when the message brings files, those and this run's
        # results (never a file of an earlier turn nobody spoke of)
        if getattr(ctx, "attached", False):
            own = [n for n, f in _own_files(ctx).items() if _takes(n, f)]
            return [*[n for n in reversed(getattr(ctx, "_runner_made", None) or []) if n not in own], *own]
        return job_files(ctx)
    for names in job_tiers(ctx):
        try:
            filejobs.check(job, names, params)
            return names
        except filejobs.JobError:
            continue
    return job_files(ctx)


def _runner_send(cfg, ctx, session: str, client=None, need: list[str] | None = None) -> dict[str, int]:
    """The conversation's files (attachments, the documents Bird made) put in the run's folder on the remote
    computer, once per run: {name: bytes}. ``need``: the inputs of a file job, sent first and whatever the count (a
    later job of the run may need a file the first one left behind). A file the runner cannot take is left out and
    named in the result."""
    sent = getattr(ctx, "_runner_sent", None)
    files = conversation_files(ctx)
    if sent is not None:
        names = [n for n in need or [] if n not in sent and n in files and n not in (getattr(ctx, "_runner_made", None) or [])]
        skipped = getattr(ctx, "_runner_skipped", None) or []
        # A writer can make a new document between two console commands.
        # Send only new outputs, and only if the previous complete listing
        # showed the name free. Never replace an attachment or the runner's work.
        top = getattr(ctx, "_runner_top", None)
        if top is not None and not need:
            from birds.harness.tools.files import OUT_DIR

            folder = ctx.workspace.resolve() / OUT_DIR
            names.extend(n for n, f in files.items() if f.parent == folder and not f.is_symlink()
                         and n not in sent and n not in skipped and n not in top)
    else:
        sent, skipped = {}, []
        first = [n for n in need or [] if n in files]
        names = [*first, *(n for n in files if n not in first)]
    todo = []
    for name in names:
        f = files[name]
        if len(sent) + len(todo) >= _files_cap(cfg, RUNNER_SEND) and name not in (need or []):
            break
        if not _RUNNER_NAME.fullmatch(name) or f.stat().st_size > runner.MAX_TRANSFER:
            skipped.append(name)
            continue
        todo.append((name, f))

    def put(item):
        name, f = item
        try:
            raw = f.read_bytes()
            runner.put_file(cfg, session, name, raw, client=client)
        except runner.RunnerError as e:
            return e
        return len(raw), hashlib.sha256(raw).digest() if name.lower().endswith((*RUNNER_BOOKS, ".xls")) else None

    books = getattr(ctx, "_runner_input_books", None) or set()
    for (name, _), got in zip(todo, _together(put, todo), strict=True):
        if isinstance(got, runner.RunnerDown):
            raise got  # it does not answer: the run would only wait as long
        if isinstance(got, Exception):
            skipped.append(name)
        else:
            sent[name], digest = got
            if digest:
                books.add(digest)
    ctx._runner_input_books = books
    ctx._runner_sent, ctx._runner_skipped = sent, skipped
    return sent


def _book_problem(ctx, data: bytes) -> str:
    """Cheap preflight for the model. The web layer reopens the final workbook with the guarded reader."""
    import io
    import zipfile

    if hashlib.sha256(data).digest() in getattr(ctx, "_runner_input_books", ()):
        return "unchanged copy of an input"
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if all(p in archive.NameToInfo for p in ("[Content_Types].xml", "xl/workbook.xml")):
                return ""
    except (zipfile.BadZipFile, ValueError, OSError):
        pass
    return "incomplete or invalid Excel workbook"


def _runner_back(cfg, ctx, session: str, listing: list, client=None, *, failed=False, complete=True) -> list[str]:
    """The files this run wrote or changed (the runner says which), brought back under <workspace>/bird_out/runner
    and offered as downloads: their names. A file that was only sent, or left as it was, is not a result."""
    from birds.harness.tools.files import OUT_DIR

    out_dir = ctx.workspace.resolve() / OUT_DIR / RUNNER_DIR
    back, total, wanted = [], 0, []
    one = int(getattr(cfg, "runner_file_bytes", 0) or 0) or RUNNER_BACK_BYTES  # what the front end can hand over
    left = ctx._runner_left = []  # written by the run and not handed over: said to the model, never passed over
    problems = ctx._runner_book_errors = []
    # Retire a deleted or superseded workbook even if the next write failed.
    # A moved draft also stops being a download after a complete successful listing.
    # Only update the delivery list. Never delete a local or remote file.
    top = {str(f["name"]): f for f in listing if "/" not in str(f["name"])}
    complete = complete and len(top) < RUNNER_LIST_TOP
    if complete and not failed:
        ctx._runner_top = set(top)
    moved = {Path(f["name"]).name for f in listing if "/" in f["name"] and f.get("changed")}
    retired = set()
    prefix = f"{OUT_DIR}/{RUNNER_DIR}/"
    for rel in list(ctx.files):
        if not rel.startswith(prefix):
            continue
        name = Path(rel).name
        previous = top.get(name)
        removed = previous is None and complete
        if rel.lower().endswith(RUNNER_BOOKS):
            retire = removed or (previous and previous.get("changed"))
        else:
            # Missing alone could also mean a lost session or an older runner.
            retire = removed and not failed and name in moved and name in (getattr(ctx, "_runner_made", None) or [])
        if retire:
            ctx.files.remove(rel)
            retired.add(name)
    for f in listing:
        name, size = str(f.get("name") or ""), int(f.get("bytes") or 0)
        if not f.get("changed") or not _RUNNER_NAME.fullmatch(name):
            continue
        if name.lower().endswith(RUNNER_BOOKS) and (failed or size <= 0 or RUNNER_TEMP_BOOK.search(name)):
            why = "command failed" if failed else "empty file" if size <= 0 else "temporary file"
            problems.append(f"{name} ({why})")
            continue
        if size <= 0:
            continue
        if len(wanted) >= _files_cap(cfg, RUNNER_BACK) or size > one or total + size > RUNNER_BACK_BYTES:
            left.append(f"{name} ({max(1, round(size / 1_000_000))} MB)" if size > one else name)
            continue
        total += size
        wanted.append(name)

    def get(name):
        try:
            return runner.get_file(cfg, session, name, client=client)
        except runner.RunnerError as e:
            return e

    for name, data in zip(wanted, _together(get, wanted), strict=True):
        if isinstance(data, Exception):
            left.append(name)
            continue
        if name.lower().endswith(RUNNER_BOOKS) and (why := _book_problem(ctx, data)):
            problems.append(f"{name} ({why})")
            continue
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / name).write_bytes(data)
        rel = f"{OUT_DIR}/{RUNNER_DIR}/{name}"
        if rel not in ctx.files:
            ctx.files.append(rel)
        back.append(name)
    ctx._runner_made = [*[n for n in getattr(ctx, "_runner_made", None) or [] if n not in back and n not in retired], *back]
    return back


TERMINAL_IMAGES = 3  # pictures of a run shown in its card (a figure drawn with matplotlib or seaborn, a converted page)
# bytes of those pictures in all, as the card carries them: the card travels with the answer and is kept in the
# conversation (birds/web/widgets.MAX_TERMINAL_BYTES). A larger picture is shown as a smaller preview made from the
# runner's own bytes; the file itself is the download.
TERMINAL_IMAGE_BYTES = 27_000
_IMAGE_MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
               ".gif": "image/gif"}  # fmt: skip
_PREVIEWS = ((640, 72), (480, 68), (360, 62), (240, 55), (160, 50))  # (longest side in px, JPEG quality), tried in order


def _preview(path: Path, budget: int) -> bytes | None:
    """A JPEG preview of ``path`` that fits ``budget`` bytes, or None (Pillow missing, not a picture it can open)."""
    try:
        import io

        from PIL import Image

        with Image.open(path) as im:
            im.load()
            if im.mode in ("RGBA", "LA", "P"):
                rgba = im.convert("RGBA")
                flat = Image.new("RGB", rgba.size, "white")
                flat.paste(rgba, mask=rgba.split()[-1])
            else:
                flat = im.convert("RGB")
        for side, quality in _PREVIEWS:
            small = flat.copy()
            small.thumbnail((side, side))
            buf = io.BytesIO()
            small.save(buf, "JPEG", quality=quality, optimize=True)
            if buf.tell() <= budget:
                return buf.getvalue()
    except Exception:  # noqa: BLE001 - a file a program wrote: any failure to open it means « no preview »
        return None
    return None


def _runner_images(ctx, back: list[str]) -> list[dict]:
    """The pictures among the files a run brought back, for the « Exécution » card to show under the output: the
    bytes the runner wrote when they are small, else a preview made from them (``preview``: True). SVG is left out
    (a program's SVG is not shown as a picture)."""
    import base64

    from birds.harness.tools.files import OUT_DIR

    out_dir = ctx.workspace.resolve() / OUT_DIR / RUNNER_DIR
    paths = [out_dir / n for n in back if _IMAGE_MIME.get(Path(n).suffix.lower()) and (out_dir / n).is_file()]
    paths = paths[:TERMINAL_IMAGES]
    images = []
    for path in paths:
        budget = TERMINAL_IMAGE_BYTES // len(paths)
        mime, data, preview = _IMAGE_MIME[path.suffix.lower()], None, False
        if path.stat().st_size <= budget:
            data = path.read_bytes()
        elif (small := _preview(path, budget)) is not None:
            mime, data, preview = "image/jpeg", small, True
        if data is None:
            continue  # it stays a download
        image = {"name": path.name, "mime": mime, "data": base64.b64encode(data).decode("ascii")}
        if preview:
            image["preview"] = True
        images.append(image)
    return images


def runner_run(ctx, code: str, title: str = "", timeout: float = 0.0, kind: str = "python",
               need: list[str] | None = None, send: str | None = None) -> tuple[dict, list[str], str]:  # fmt: skip
    """Run ``code`` on Bird Runner with the conversation's files at hand: (the runner's result, the files brought
    back as downloads, the text for the model). Leaves the « Exécution » card in the step's info. ``timeout``: a
    vetted job's own limit (a LibreOffice conversion), never below the deployment's. ``kind`` "shell": a command
    line of the console (run_command) instead of a Python program. ``send``: the program actually run when it is not
    ``code`` itself (run_python's state wrapper, birds/harness/pystate.py): the card and the model still see ``code``,
    and the wrapper's own line is taken out of the output (``ctx._py_state``: what it said)."""
    cfg = ctx.config
    session = runner.session_of(cfg, ctx)
    # the model's profile (a build or an install takes longer than a calculation), never below the deployment's own
    wall = max(float(cfg.python_wall_s), float(getattr(cfg, "runner_wall_s", 0.0) or 0.0), float(timeout or 0.0))
    # The same cookie-free connection pool as native Office operations. Authentication and the
    # working folder remain per request. Never pass the general-purpose web client to the runner.
    return _runner_run(ctx, cfg, runner._client(), session, wall, code, title, kind, need, send)


def _runner_run(ctx, cfg, client, session: str, wall: float, code: str, title: str,
                kind: str = "python", need: list[str] | None = None,
                send: str | None = None) -> tuple[dict, list[str], str]:  # fmt: skip
    from birds.harness import pystate

    lang = "sh" if kind == "shell" else "python"
    tell = getattr(ctx, "progress", None)  # the output while it runs, for the console
    if send is not None and tell is not None:
        tell = pystate.LiveFilter(tell)  # the state wrapper's own line never reaches the console
    try:
        sent = _runner_send(cfg, ctx, session, client, need)
        ctx._runner_top = None  # a failed or interrupted command might still have written a file
        got = runner.execute(cfg, code if send is None else send, kind=kind, timeout=wall, session=session,
                             client=client, on_output=tell)  # fmt: skip
    except runner.RunnerLost as e:
        # Sent, reply lost: the attempt is recorded (the card says so, with the route the server chose), and the
        # model is told the command may have run. Never replayed here.
        card = {**terminal_card(code, {}, [], lang, runner_kind=runner.kind_of(cfg)), "live": "failed", "lost": True}
        ctx.step_info = {"runner": {"remote": True, "lost": True}, "widget": card}
        raise ToolError(str(e)) from None
    except runner.RunnerError as e:
        raise ToolError(str(e)) from None
    if send is not None:  # the wrapper's line, out of what the card, the model and pyfix read
        clean, ctx._py_state = pystate.split(str(got.get("stdout") or ""))
        got = {**got, "stdout": clean}
    if got.get("timed_out"):
        card = terminal_card(code, got, [], lang, runner_kind=runner.kind_of(cfg))
        ctx.step_info = {"runner": {"remote": True}, "widget": card}
        if got.get("quota") == "session_run":
            # Stopped by what was left of the hour's computing time (the runner says so), not because it was slow:
            # the model must not rewrite or retry a program that had no time to run.
            card["quota"] = "session_run"
            had = got.get("limit_s")
            after = f" after {float(had):g} s" if isinstance(had, (int, float)) and not isinstance(had, bool) else ""
            raise ToolError(f"stopped{after}: {runner.QUOTA_HOUR}. The program was not too slow: do not rewrite or "
                            "retry it now")
        limit = got.get("limit_s") if isinstance(got.get("limit_s"), (int, float)) else wall
        if kind == "shell":
            raise ToolError(f"the command ran longer than {limit:g} s and was stopped. Nothing can be typed into it "
                            "(no keyboard input), so a command that waits for an answer, opens an editor or a pager, "
                            "or serves forever never ends: do not run the same line again. Give its input on the "
                            "command line (flags, a here-document, `yes |`), make it shorter, or start a server as a "
                            "background task when that tool is offered")
        raise ToolError(f"the code ran longer than {limit:g} s and was stopped")
    n_out, n_err = _out_caps(cfg)
    out = str(got.get("stdout") or "")[-n_out:]
    if got.get("exit_code"):
        out += f"\n[exit code {got['exit_code']}]\n" + str(got.get("stderr") or "")[-n_err:]
    elif kind == "shell" and str(got.get("stderr") or "").strip():
        # a command that « succeeded » may still have complained (the last one of a « ; » chain decides the code)
        out += "\n[stderr]\n" + str(got["stderr"])[-max(800, n_err * 800 // 1500):]
    raw_files = got.get("files")
    listing = [f for f in raw_files or [] if isinstance(f, dict) and isinstance(f.get("name"), str) and f["name"]]
    complete = isinstance(raw_files, list) and len(listing) == len(raw_files)
    # « Fichiers écrits »: what this run wrote or changed, never a file that was only there (sent, or left by an
    # earlier command)
    files = [str(f["name"])[:80] for f in listing if f.get("changed")][:12]
    back = _runner_back(cfg, ctx, session, listing, client, failed=bool(got.get("exit_code")), complete=complete)
    card = terminal_card(code, got, files, lang, runner_kind=runner.kind_of(cfg))
    refused = _net_refused(got, code, kind)
    if refused:
        card["net_refused"] = True  # the console says « Accès réseau refusé », never a plain « Terminé »
    card["downloads"] = back
    card["images"] = _runner_images(ctx, back)
    if send is not None and (said := pystate.card(getattr(ctx, "_py_state", None))):
        card["state"] = said  # « Reprend 3 variables … » on the card (terminal.js)
    if title:
        card["job"] = title
    ctx.step_info = {**(getattr(ctx, "step_info", None) or {}),
                     "runner": {"remote": True, "ms": got.get("duration_ms"), "files": files, "back": back},
                     "widget": card}  # fmt: skip
    notes = []
    added = sent.keys() - getattr(ctx, "_runner_told", set())
    if added:
        ctx._runner_told = set(sent)
        notes.append("Files of the conversation available in the working folder: " + ", ".join(sorted(added)) + ".")
    if getattr(ctx, "_runner_skipped", None) and not back and not sent:
        notes.append("Not available there (too large or unusual name): " + ", ".join(ctx._runner_skipped[:6]) + ".")
    if back:
        notes.append("Files written and shown to the user as download cards: " + ", ".join(back)
                     + ". Do not write their path.")  # fmt: skip
    if getattr(ctx, "_runner_left", None):
        notes.append("Written but NOT handed to the user (too large or too many for one answer): "
                     + ", ".join(ctx._runner_left[:6]) + ". Say so plainly and offer a smaller result (fewer pages, a "
                     "lower resolution, one file at a time); never say these files are available.")  # fmt: skip
    if problems := getattr(ctx, "_runner_book_errors", None):
        notes.append("Workbooks NOT delivered: " + ", ".join(problems[:8]) + ". Do not announce them. "
                     "If the user asked for a workbook, fix it and save the complete result under a final filename.")
    notes += _workbench_notes(ctx, got, code, kind, no_network=refused)
    notes += _where_note(ctx, cfg)
    if card["images"]:
        # the model does not see them: it says what its code plotted, never how the picture looks (nothing invented)
        notes.append("The user sees these pictures under your answer: " + ", ".join(i["name"] for i in card["images"])
                     + ". You cannot see them: describe what your code plotted (the data, the axes, the series), never "
                     "how the picture looks; do not describe them as attached.")  # fmt: skip
    ctx._runner_notes = notes  # what the run handed over, for a caller that rewrites the rest (run_python's failures)
    return got, back, "\n".join([out.strip() or "(no output)", *notes])


_INSTALL = re.compile(r"\b(?:pip3?|python3?\s+-m\s+pip|uv\s+pip)\s+install\b|\b(?:npm|pnpm|yarn)\s+(?:install|i|add)\b")
_TEMP_PATH = re.compile(r"(?<![\w./])/(?:tmp|var/tmp|dev/shm)(?![\w.-])|\b(?:tempfile|mktemp|TMPDIR)\b")


# A command that reaches for the Internet on a machine whose runner says « network: isolated » (no packages gate).
# Evidence only: the runner's own statement, plus what the tools printed or the network client the line launched.
_NET_FAILED = re.compile(r"Could not resolve host|unable to resolve host|Temporary failure in name resolution|"
                         r"Name or service not known|Network is unreachable|\bgetaddrinfo\b|\bENOTFOUND\b|"
                         r"\bEAI_AGAIN\b|No matching distribution found|Could not find a version that satisfies", re.I)
# at a command position only (the start, after « ; », « && », « | », « ( », a new line): « echo curl » is not one
_NET_CLIENT = re.compile(r"(?:^|[;&|(`\n]|\$\()\s*(?:curl|wget|git\s+(?:clone|fetch|pull|push|ls-remote))\s")
_NET_LOOPBACK = re.compile(r"\b(?:localhost|127\.\d+\.\d+\.\d+|0\.0\.0\.0)\b|\[::1\]")
_NET_REMOTE = re.compile(r"https?://(?!localhost\b|127\.|0\.0\.0\.0|\[::1\])|\bgit@|\bssh://")


def _net_refused(got: dict, code: str, kind: str) -> bool:
    """True when this run tried the Internet on a machine without any (the runner's own « network: isolated », gate
    closed): a name that did not resolve in what it printed, or a download client in the command line itself (a
    « curl -s … | head » ends with exit code zero and prints nothing). A call to the machine's own loopback (the dev
    server a task started) is not a refusal."""
    if got.get("network") != "isolated" or got.get("packages"):
        return False
    from birds.harness import pyfix

    said = f"{str(got.get('stderr') or '')[-2000:]}\n{str(got.get('stdout') or '')[-2000:]}"
    if _NET_FAILED.search(said) or pyfix._NETWORK.search(said):
        return True
    if kind != "shell" or not _NET_CLIENT.search(code or ""):
        return False
    return bool(_NET_REMOTE.search(code)) or not _NET_LOOPBACK.search(code)


WHERE_NOTE = {
    "private": "Where this ran (a fact from Bird's server, valid for this call): Bird's private sandbox (« Sandbox "
               "privée » in French), a virtual machine reserved for this account. If the user asks where the code ran, "
               "say exactly that; never describe it as the user's own computer or as a shared service.",
    "shared": "Where this ran (a fact from Bird's server, valid for this call): Bird's public sandbox (« Sandbox "
              "publique » in French), a shared service where each conversation runs isolated. If the user asks where "
              "the code ran, say exactly that; never describe it as a private machine or as the user's own computer.",
}


def _where_note(ctx, cfg) -> list[str]:
    """Which sandbox really ran this call, from the route the server chose (runner.kind_of), told to the model once
    per request and again whenever it changes. Never inferred from output, and nothing is said when it is unknown."""
    kind = runner.kind_of(cfg)
    if kind not in WHERE_NOTE or getattr(ctx, "_runner_told_where", None) == kind:
        return []
    ctx._runner_told_where = kind
    return [WHERE_NOTE[kind]]


def _workbench_notes(ctx, got: dict, code: str, kind: str, *, no_network: bool = False) -> list[str]:
    """What the model must know of the computer it works on (v5), from the runner's own result: files written in
    subfolders (a project) are not handed over one by one; the package registries are reachable through the runner's
    gate, or there is no network at all; what the gate refused; a session cut off for abuse."""
    notes = []
    if _TEMP_PATH.search(code):
        notes.append("Temporary folders such as /tmp may be empty in the next call. Create ./work/ in the working "
                     "folder and keep intermediate files there across commands. Put only final downloads at the top.")
    nested = got.get("nested") if isinstance(got.get("nested"), dict) else {}
    if int(nested.get("changed") or 0):
        names = [str(f["name"]) for f in got.get("files") or [] if isinstance(f, dict) and "/" in str(f.get("name"))
                 and f.get("changed")][:8]  # fmt: skip
        top = sorted({n.split("/", 1)[0] for n in names})
        notes.append(f"Written in subfolders ({nested['changed']} files: {', '.join(names)}): they stay in the working "
                     "folder for the next commands and are NOT handed to the user one by one. To give the user a "
                     "project or a folder, make one archive at the top of the working folder (e.g. `zip -qr "
                     f"{(top[0] if top else 'projet')}.zip {(top[0] if top else 'projet')}`), or copy the deliverable "
                     "to the top.")  # fmt: skip
    if got.get("blocked"):
        notes.append("The remote computer cut this conversation's network access: its traffic looked like more than a "
                     "package download. Do not try again; tell the user plainly.")  # fmt: skip
    elif got.get("packages"):
        if not getattr(ctx, "_runner_told_packages", False):
            ctx._runner_told_packages = True
            notes.append("Network here: ONLY the package registries, through Bird's filtered gate (pip install: "
                         "wheels only; npm install: no install scripts). Nothing else on the Internet is reachable.")
        refused = sorted({str(e.get("host")) for e in got.get("egress") or [] if isinstance(e, dict) and e.get("denied")})
        if refused:
            notes.append("Refused by the gate (not a package registry): " + ", ".join(refused[:5]) + ". There is no "
                         "other network here; do not try other addresses.")  # fmt: skip
            notes.append("Even exit code zero does not confirm a download. Check the actual data before using it.")
            if {"api-adresse.data.gouv.fr", "data.geopf.fr"}.intersection(refused):
                notes.append("For a French address use Bird's find_commune(name=...) tool only if available "
                             "and permitted. Do not retry with another shell endpoint.")
    elif _INSTALL.search(code or "") and got.get("exit_code"):
        notes.append("This remote computer has no network: nothing can be installed. Use what is already there (Python: "
                     "numpy, pandas, matplotlib, scipy, scikit-learn, openpyxl, python-docx, reportlab, pytest…; Node.js, "
                     "npm, TypeScript; gcc, make) or tell the user that this library is not available.")  # fmt: skip
    if no_network and not got.get("blocked"):
        notes.append("The command DID run, in Bird's sandbox, which has no Internet access here: nothing was downloaded "
                     "or fetched. Even exit code zero does not confirm a download; check the actual data before using "
                     "it. Do not try other addresses or tools from the console. Use Bird's web tools if they are "
                     "offered, or the conversation's files, and tell the user plainly. Never conclude that there is no "
                     "sandbox.")  # fmt: skip
    return notes


def run_file_job(ctx, job: str, params: dict | None = None, lang: str = "fr") -> str:
    """A vetted file job (birds/harness/filejobs.py) on Bird Runner, on the conversation's files: the text for the
    model. The harness wrote the program; the model only chose the job."""
    from birds.harness import filejobs

    cfg = ctx.config
    if not runner.configured(cfg):
        raise ToolError("file jobs need Bird's remote computer, which is not configured on this deployment")
    # the group of files the request means: this run's results (a chained step), the files the message brings, what
    # Bird delivered last, the attachments (``job_tiers``)
    names = job_inputs(ctx, job, params)
    fitted, params = filejobs.adapt(job, names, params)
    if fitted != job:
        job, names = fitted, job_inputs(ctx, fitted, params)
    try:
        j, used, _ = filejobs.check(job, names, params)
        code = filejobs.program(job, names, params)
    except filejobs.JobError as e:
        why = str(e)
        big = [n for n, f in conversation_files(ctx).items() if f.stat().st_size > runner.MAX_TRANSFER]
        if big and "needs" in why:  # the file is there, but the remote computer cannot take it
            why = f"the file {big[0]} is larger than {runner.MAX_TRANSFER // 1048576} MB: too large for this job"
        # what the person reads on the step, in their language (never the check's English line)
        ctx.step_info = {**(getattr(ctx, "step_info", None) or {}), "code": "tool_job",
                         "summary": filejobs.reason(why, lang)}  # fmt: skip
        raise ToolError(why) from None
    got, back, text = runner_run(ctx, code, title=j.en if lang == "en" else j.fr, timeout=j.timeout, need=used)
    if got.get("exit_code"):
        err = (str(got.get("stderr") or "").strip().splitlines() or ["the job failed"])[-1]
        said = filejobs.reason(err, lang)
        info = dict(getattr(ctx, "step_info", None) or {})
        if isinstance(info.get("widget"), dict):
            info["widget"] = {**info["widget"], "note": said}  # the console says it under the program's own line
        ctx.step_info = {**info, "code": "tool_job", "summary": said}
        raise ToolError(f"{j.name} failed: {err[:200]}. Tell the user so in one sentence; nothing was made.")
    return text


FILE_JOB_PARAMS = ("format", "dpi", "pages", "max_side", "quality")


def file_job(args: dict, ctx) -> str:
    """The ``file_job`` tool: one vetted job on the files of the conversation. The result tells the model what was
    made and that the person already has it (download cards, pictures in the « Exécution » card): one or two
    sentences are the answer, nothing is read again."""
    lang = "en" if getattr(ctx, "lang", "fr") == "en" else "fr"
    params = {k: args[k] for k in FILE_JOB_PARAMS if args.get(k) not in (None, "")}
    text = run_file_job(ctx, str(args.get("job") or ""), params, lang)
    return (text + "\nThe job is done: the files above are already under your answer. Answer in one or two sentences in "
            + ("English" if lang == "en" else "French") + " saying what was made (how many files or pages, the "
            "format); do not call read_file, do not list paths, do not describe the steps.")


def run_command(args: dict, ctx) -> str:
    """The ``run_command`` tool: one shell command in the console of Bird's remote computer, in the conversation's
    working folder (same isolation, quotas and time limit as a program; nothing ever runs on the application's own
    machine). The result is what the command printed, its exit code, and what it wrote."""
    from birds.console_schemas import MAX_COMMAND

    cfg = ctx.config
    if not runner.configured(cfg):
        raise ToolError("the console needs Bird's remote computer, which is not configured on this deployment")
    command = str(args.get("command") or "").strip()
    if not command:
        raise ToolError('the command is empty: give one command line, e.g. {"command": "ls -la"}')
    if len(command) > MAX_COMMAND:
        raise ToolError(f"the command is longer than {MAX_COMMAND} characters: write a program with run_python instead")
    return runner_run(ctx, command, kind="shell")[2]


def _python_seen(ctx, code: str, diag, card: dict | None) -> int:
    """Record one run of run_python in this request (birds/harness/pyfix.py): the failures in a row, and on the
    « Exécution » card its rank, the error located in the program, or what a fix changed since the failed run before.
    Returns the failures in a row after this run."""
    from birds.harness import pyfix

    runs = int(getattr(ctx, "_py_runs", 0) or 0) + 1
    fails = int(getattr(ctx, "_py_failures", 0) or 0)
    last = getattr(ctx, "_py_last", None) or {}
    fails = fails + 1 if diag is not None else 0
    if card is not None:
        card["attempt"] = runs
        if diag is not None:
            card["diag"] = diag.card()
            card["fails"] = fails
            card["max_fails"] = pyfix.MAX_FAILURES
        # a fix is said only when it ran: a new attempt that fails again shows its own error, never « Corrige … »
        if diag is None and last.get("diag") and last.get("code") is not None and last["code"] != code:
            card["fix"] = {"after": last["diag"], **pyfix.changes(last["code"], code)}
            card["fix"]["diff"] = card["fix"]["diff"][:1500]
    ctx._py_runs, ctx._py_failures = runs, fails
    ctx._py_last = {"code": code, "diag": diag.card() if diag is not None else None}
    return fails


def _folder_files(ctx, got: dict | None = None) -> dict[str, Path]:
    """The files in the run's working folder, by name: the conversation's (local copies) and those the runner lists."""
    files = dict(conversation_files(ctx))
    for f in (got or {}).get("files") or []:
        if isinstance(f, dict) and f.get("name"):
            files.setdefault(str(f["name"])[:120], Path("/nonexistent") / str(f["name"])[:120])
    return files


def run_python(args: dict, ctx) -> str:
    """Run a Python program (on Bird Runner when configured). A failure comes back located in the program, with one
    grounded hint and the attempts left (birds/harness/pyfix.py): the model fixes its own program, at most
    ``pyfix.MAX_FAILURES`` failed runs in a row per request."""
    from birds.harness import pyfix, pystate

    cfg = ctx.config
    remote = runner.configured(cfg)
    if not remote and not cfg.allow_python:
        raise ToolError(
            "run_python is not enabled on this deployment. Do the calculation directly, or say that code execution is unavailable."
        )
    code = str(args["code"])
    fails = int(getattr(ctx, "_py_failures", 0) or 0)
    if fails >= pyfix.MAX_FAILURES:
        raise ToolError(pyfix.STOP_TEXT.format(n=fails))
    pre = pyfix.preflight(code)
    if pre is not None:  # compiled here, never executed: no round trip for a syntax error
        card = None
        if remote:
            got = {"stdout": "", "stderr": pyfix.syntax_stderr(pre), "exit_code": 1, "duration_ms": 0}
            card = terminal_card(code, got, [], "python")
            card["checked"] = "syntax"  # the card says « not run: syntax error », never « ran »
            ctx.step_info = {"runner": {"remote": True, "checked": True}, "widget": card}
        n = _python_seen(ctx, code, pre, card)
        return "Not run: the program does not compile.\n" + pyfix.failure_text(pre, n)
    if remote:  # a remote, disposable machine: nothing runs on the application's own
        # the conversation's Python state, put back before the program and saved after it (birds/harness/pystate.py);
        # off, the program sent is the model's own, byte for byte
        keep = pystate.enabled(cfg)
        send = pystate.wrap(code) if keep else None
        if send is not None and len(send) > runner.MAX_CODE:
            send = None  # too long once wrapped: this run goes as it is, without the state
        ctx._py_state = None
        try:
            got, _back, text = runner_run(ctx, code, send=send)
        except ToolError as e:
            if "ran longer" not in str(e):
                raise  # the runner did not run it (unreachable, busy): not the program's failure
            d = pyfix.diagnose(code, "", timed_out=True, wall=float(cfg.python_wall_s))
            card = (getattr(ctx, "step_info", None) or {}).get("widget")
            n = _python_seen(ctx, code, d, card if isinstance(card, dict) else None)
            kept = ("\nThis run was stopped before its variables could be kept; those kept by earlier runs are still "
                    "there.") if send is not None else ""  # fmt: skip
            raise ToolError(f"{e}\n{pyfix.failure_text(d, n)}{kept}") from None
        card = (getattr(ctx, "step_info", None) or {}).get("widget")
        card = card if isinstance(card, dict) else None
        kept = pystate.note(getattr(ctx, "_py_state", None)) if send is not None else ""
        if not got.get("exit_code"):
            fixed = int(getattr(ctx, "_py_failures", 0) or 0)
            _python_seen(ctx, code, None, card)
            if fixed:
                text += (f"\nThe corrected program ran after {fixed} failed attempt{'s' if fixed > 1 else ''}. Answer "
                         "from this output; say in a few words what was corrected only if it matters to the user.")  # fmt: skip
            return text + (f"\n{kept}" if kept else "")
        d = pyfix.diagnose(code, str(got.get("stderr") or ""), exit_code=int(got.get("exit_code") or 1),
                           files=_folder_files(ctx, got), state=send is not None)  # fmt: skip
        n = _python_seen(ctx, code, d, card)
        # what the run printed and the files it handed over stay; the raw error is shortened, then located
        n_out, _ = _out_caps(cfg)
        return "\n".join([pyfix.result_text(str(got.get("stdout") or ""), str(got.get("stderr") or ""),
                                            int(got.get("exit_code") or 1), d, n, n_out),
                          *(getattr(ctx, "_runner_notes", None) or []), *([kept] if kept else [])])  # fmt: skip
    with tempfile.TemporaryDirectory(prefix="bird_py_") as tmp:
        # -I: isolated mode (no user site, no PYTHON* variables, no cwd on sys.path). The environment is emptied so
        # no token, proxy setting or credential of the host process is handed to the code. This is hygiene, not
        # isolation: the code still runs as the same user and can open files and sockets.
        try:
            p = subprocess.run(
                [sys.executable, "-I", "-c", code],
                cwd=tmp,
                capture_output=True,
                text=True,
                timeout=cfg.python_wall_s,
                env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "HOME": tmp},
                stdin=subprocess.DEVNULL,
                preexec_fn=_limits(cfg.python_cpu_s),
            )
        except subprocess.TimeoutExpired:
            d = pyfix.diagnose(code, "", timed_out=True, wall=float(cfg.python_wall_s))
            n = _python_seen(ctx, code, d, None)
            raise ToolError(f"the code ran longer than {cfg.python_wall_s:g} s and was stopped\n"
                            + pyfix.failure_text(d, n)) from None  # fmt: skip
    n_out, n_err = _out_caps(cfg)
    if p.returncode != 0:
        d = pyfix.diagnose(code, p.stderr, exit_code=p.returncode)
        return pyfix.result_text(p.stdout, p.stderr, p.returncode, d, _python_seen(ctx, code, d, None), n_out)
    _python_seen(ctx, code, None, None)
    return p.stdout[-n_out:].strip() or "(no output)"
