"""« Espace de projets plein » (docs/CODE_PROJECTS.md « Espace plein »): the space is checked BEFORE Bird codes.

A new code request that the work loop would build in a NEW project of a signed-in account reads the account's usage
once (codegit_store.RemoteStore.usage: one RPC) before any model call of the turn's canvas (the kit call, the brief,
the loop). When the space is full, the harness answers by itself: no model call, no project created, a short
answer in the turn's language, the « projectspace » card (the numbers read from the store, the button that opens
« Gérer mes dépôts Bird ») and one chip that sends the same request again once room is made.

Full means the count is reached (``projects >= max_projects``) or less than ``reserve`` is left (a first version
could not be saved). Unknown never blocks: a store without per-account quotas (on disk: ``usage`` is None), an RPC
that fails or answers something malformed, a visitor, a repository the person attached: the turn goes on as before
and the creation RPC still enforces the count. A refusal that only shows later keeps its own path, with the same
card for a signed-in account: a creation refused (another tab made the last project) writes the page at once in the
canvas (canvas_web.run_canvas, ``attach``); a first version refused for its bytes (nothing saved, the reservation
released: canvas_work.run_new) gets the check's own answer, card and relaunch chip (``first_version_refused``). A
visitor keeps the store's notice.

The card's ``need`` is the free room a new project needs: the reserve, or the size of the first version the store
refused when it is larger. The page says from it, after a deletion, whether a new project fits or what is still
missing; a card without it promises nothing.

Every number of the answer and the card comes from the store's answer, never from the model's text.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

# room kept for the first version of a new project (a page, its styles and scripts): below it, a new project could
# not even save its page. Never more than a tenth of a small quota (BIRD_CODE_QUOTA_MB=1 must still allow projects)
RESERVE_BYTES = 2_000_000
# followups.js PROMPT_MAX: a chip's prompt is cut there in the page, so a longer request is never resent cut
CHIP_PROMPT_MAX = 200
CHIP_FALLBACK = {"fr": "Reprends ma demande et écris la page en entier.",
                 "en": "Pick up my request and write the whole page."}  # fmt: skip (canvas_web.RETRY_CHIP_FALLBACK)
MANAGE = {"fr": "Gérer mes dépôts Bird", "en": "Manage Bird repositories"}  # repo-picker.js, cloud-center.js
KINDS = ("projects", "bytes")
# the event that takes a task list down when nothing was made (plan.js: under two items, no list): its items were
# never started, so it is never closed as « Partiellement fait » (backends._canvas_with_plan, canvas_work.run_new).
# « source: model » also ends the canvas's capture of the model's list (backends._canvas_with_plan ``watch``)
PLAN_DOWN = {"type": "plan", "source": "model", "items": [], "final": True}


def _lg(lang) -> str:
    return "en" if lang == "en" else "fr"


def read(store, owner: str) -> dict | None:
    """The account's usage ``{projects, bytes, max_projects, max_bytes}`` (whole numbers, read once), or None: no
    per-account quota (the disk store), a store error, a malformed answer. None never blocks a request."""
    usage = getattr(store, "usage", None)
    if not owner or not callable(usage):
        return None
    try:
        got = usage(owner)
    except Exception:  # noqa: BLE001 - the store is down or refused: the creation RPC still enforces the count
        return None
    if not isinstance(got, dict):
        return None
    out = {}
    for key in ("projects", "bytes", "max_projects", "max_bytes"):
        value = got.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            return None
        out[key] = value
    return out


def reserve(usage: dict) -> int:
    return min(RESERVE_BYTES, usage["max_bytes"] // 10)


def full(usage: dict | None) -> str:
    """« projects » (the count is reached), « bytes » (no room left for a first version), "" (room, or unknown)."""
    if not usage:
        return ""
    if usage["projects"] >= usage["max_projects"]:
        return "projects"
    if usage["bytes"] > usage["max_bytes"] - reserve(usage):
        return "bytes"
    return ""


def _num(value: float, digits: int, lang: str) -> str:
    """Intl.NumberFormat (fr-FR, en-GB) with at most ``digits`` decimals, as the page shows numbers (core.js): the
    shortest decimal of the value (``repr``, like ICU), rounded half away from zero."""
    q = Decimal(repr(value)).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
    whole, _, frac = format(q, "f").partition(".")
    frac = frac.rstrip("0")
    en = lang == "en"
    whole = f"{int(whole):,}".replace(",", "," if en else "\u202f")
    return whole + ((("." if en else ",") + frac) if frac else "")


def size(n: int, lang: str) -> str:
    """A size as the page writes it (core.js fmtBytes): decimal units, « 198,5 Mo » / « 198.5 MB »."""
    lg = _lg(lang)
    unit = {"fr": ("octets", "ko", "Mo"), "en": ("bytes", "kB", "MB")}[lg]
    if not n:
        return f"0 {unit[1]}"
    if n < 1000:
        return f"{_num(n, 0, lg)} {unit[0]}"
    if n < 1_000_000:
        return f"{_num(n / 1000, 1 if n < 10_000 else 0, lg)} {unit[1]}"
    return f"{_num(n / 1e6, 1, lg)} {unit[2]}"


def card(usage: dict, which: str, lang: str, asks: list | None = None, need: int | None = None) -> dict:
    """The « projectspace » card (projectspace.js): the store's numbers only. ``asks``: the card's own next ask
    (``relaunch``), drawn as a chip by the page (widgets.js widgetAsks): the page never offers a chip that sends the
    very request it answers, unless the card says it can be asked again; this one can, once room is made. ``need``:
    the free room a new project needs (module docstring), left out when unknown."""
    out = {"type": "projectspace", "v": 1, "lang": _lg(lang), "projects": usage["projects"],
           "max_projects": usage["max_projects"], "bytes": usage["bytes"], "max_bytes": usage["max_bytes"],
           "full": which if which in KINDS else "bytes"}  # fmt: skip
    if isinstance(need, int) and not isinstance(need, bool) and need >= 0:
        out["need"] = need
    if asks:
        out["asks"] = [dict(a) for a in asks]
    return out


def answer(usage: dict, which: str, lang: str) -> str:
    """The harness's own answer: what is full, with the numbers, and what to do (FR first, EN parity)."""
    lg = _lg(lang)
    n, top = usage["projects"], usage["max_projects"]
    if lg == "en":
        what = (f"({_num(n, 0, lg)} of {_num(top, 0, lg)} project{'s' if top > 1 else ''})" if which == "projects"
                else f"({size(usage['bytes'], lg)} of {size(usage['max_bytes'], lg)} used): there is no room left "
                     "for a new project")  # fmt: skip
        return (f"Your project space is full {what}. Delete the projects you no longer need in "
                f"“{MANAGE['en']}” (export them first to keep a copy), then send the request again.")
    what = (f"({_num(n, 0, lg)} projet{'s' if n > 1 else ''} sur {_num(top, 0, lg)})" if which == "projects"
            else f"({size(usage['bytes'], lg)} utilisés sur {size(usage['max_bytes'], lg)}) : il ne reste plus la "
                 "place d’un nouveau projet")  # fmt: skip
    return (f"Votre espace de projets est plein {what}. Supprimez les projets dont vous n’avez plus besoin dans "
            f"« {MANAGE['fr']} » (exportez-les d’abord pour en garder une copie), puis relancez la demande.")


def relaunch(text: str, lang: str) -> dict:
    """« Relancer la demande »: the person's own request, whole; too long for a chip, a prompt that points to it."""
    lg = _lg(lang)
    said = " ".join(str(text or "").split())
    prompt = said if said and len(said) <= CHIP_PROMPT_MAX else CHIP_FALLBACK[lg]
    return {"label": "Send the request again" if lg == "en" else "Relancer la demande", "prompt": prompt}


def asked(request, words: str, lang: str) -> str:
    """The request in the person's own words (the backend's reading: their last message, with the request a
    clarifying question was about), never a model's paraphrase; ``words`` when the request carries no message."""
    messages = getattr(request, "messages", None)
    last = messages[-1] if isinstance(messages, list) and messages else None
    if isinstance(last, dict) and last.get("role") == "user" and isinstance(last.get("content"), str):
        from birds.harness import clarify

        from .backends import own_words

        try:
            return clarify.merge(messages[:-1], own_words(last["content"]), _lg(lang)) or words
        except Exception:  # noqa: BLE001 - a history it cannot read: the words of the turn
            return words
    return words


def refusal(usage: dict, which: str, lang: str, text: str):
    """The turn's answer when the space is full: written by the harness, with the card and the relaunch chip."""
    from birds.harness.agent import Run

    lg = _lg(lang)
    chip = relaunch(text, lg)
    run = Run(lang=lg, answer=answer(usage, which, lg), stop_reason="answer")
    run.harness_answer = True  # no figure check of the store's numbers: they are the evidence (backends.py)
    # the chip twice, one source: the card's ask (the page's chip row) and the turn's suggestions (every client)
    run.widgets = [card(usage, which, lg, asks=[chip], need=reserve(usage))]
    run.chips = [chip]
    run.report = {"project_space": which}  # backends.py: no next-steps call, the chip is the next step
    return run


def account_owner(request) -> str:
    """The owner of the projects this request makes, when it is a signed-in account (« user:… »), else ""."""
    from . import canvas_work

    owner = canvas_work._owner(request)
    return owner if owner.startswith("user:") else ""


def precheck(request, lang: str, words: str):
    """The full-space answer (``refusal``) when this new project cannot be made, else None (the turn goes on).
    Called before the first model call of a new code request the loop would build in a NEW project."""
    from . import canvas_work, codegit_web

    ref = getattr(request, "repo", None)
    if isinstance(ref, dict) and ref.get("id"):
        return None  # the repository the person attached: nothing new is made
    owner = account_owner(request)
    if not owner:
        return None  # a visitor: the creation RPC counts their projects, as before
    usage = read(codegit_web.STORE, owner)
    which = full(usage)
    if not which:
        return None
    canvas_work.code_path("answer", "precheck", "space_full")
    return refusal(usage, which, lang, asked(request, words, lang))


def attach(run, request, lang: str) -> bool:
    """A creation refused after the check (a race with another tab): the same card for a signed-in account, under
    the page written at once. Visitors keep the notice alone. ``need`` only when the numbers show the space full."""
    from . import codegit_web

    owner = account_owner(request)
    usage = read(codegit_web.STORE, owner) if owner else None
    if usage is None or not isinstance(getattr(run, "widgets", None), list):
        return False
    which = full(usage) or ("projects" if usage["projects"] >= usage["max_projects"] else "bytes")
    run.widgets.append(card(usage, which, lang, need=reserve(usage) if full(usage) else None))
    return True


def first_version_refused(run, request, lang: str, words: str, size: int | None = None) -> bool:
    """A NEW project's first version refused for its bytes (canvas_work.run_new: nothing saved): for a signed-in
    account, ``run`` becomes the check's own answer, card and relaunch chip, its steps, usage and meter kept; its
    task list is taken down (nothing was made). ``size``: what the refused version weighed, as the store counted it
    (codegit_store ``GitError.size``): the room it needs, when larger than the reserve. False for a visitor or an
    unknown space: the store's message stays."""
    from . import codegit_web

    owner = account_owner(request)
    usage = read(codegit_web.STORE, owner) if owner else None
    if usage is None:
        return False
    lg = _lg(lang)
    sized = isinstance(size, int) and not isinstance(size, bool) and size > 0
    # the room this version needs: its own size when the store said it, else the reserve if the numbers show the
    # space full by it, else unknown (the card then promises nothing after a deletion)
    need = max(reserve(usage), size) if sized else reserve(usage) if full(usage) else None
    which = full(usage) or "bytes"  # no room for this version: its bytes, whatever the reserve says
    chip = relaunch(asked(request, words, lg), lg)
    run.answer = answer(usage, which, lg)
    run.widgets = [*(getattr(run, "widgets", None) or []), card(usage, which, lg, asks=[chip], need=need)]
    run.chips = [chip]
    run.plan = None
    run.harness_answer = True
    run.report["project_space"] = which  # backends.py: no next-steps call, the task list taken down
    return True
