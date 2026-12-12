"""Auto-vérification: before an answer leaves, Bird re-reads its own draft against the request and says what is wrong.

Owner report, 06/12/2026: « le raisonnement s'arrête bien trop tôt, il ne s'auto-vérifie pas et pousse des résultats
incomplets ». Until then the only checks before an answer were the harness's own arithmetic and word-overlap checks
(``reflexion.verify``: Faucon and above) and one « OK or rewrite » pass at Chouette. A Hirondelle answer, which is
what « Auto » gives most requests, was never re-read at all.

How it works (the model decides, the harness executes and verifies):

1. ``judge`` asks the model, in ONE short structured call validated by ``schema`` (same mechanism as the router
   and the retry ladder), whether the draft satisfies the request: every part asked is answered, nothing is cut,
   promised or left to fill in, nothing contradicts the tool results, and the draft does not give up while another
   search could still find the answer. Its output is ``{"verdict": "ok" | "revise", "issues": […], "action":
   "rewrite" | "search"}``.
2. On « revise » the harness sends the draft back ONCE per round with ``nudge``: the issues, each named, and what
   to do (rewrite the complete answer, or search again with other words before answering). The rewrite is a normal
   generation of the turn: it reasons, may call tools, is streamed, and goes through every other check again.
3. Rounds per turn come from the level (``reflexion.Level.critic``). A round that repeats the previous round's
   issues stops the loop (``Critic.stalled``): the model is not sent back twice for the same thing. A rewrite that
   comes back empty, cut or much shorter than the draft never replaces it (``keeps``).

The check fails open: no endpoint that can be asked, an invalid answer, too little time left → the draft is
delivered as it is, logged as ``skipped``. Nothing here is shown to the user as text; the interface gets counts only
(``Critic.public``). Measured by scripts/reasoning_scenarios.py.
"""

from __future__ import annotations

import json
import re
import time
import unicodedata
from dataclasses import dataclass, field

MAX_TOKENS = 380
BUDGET_S = 8.0
MIN_LEFT_S = 25.0  # below this before the turn's deadline the draft is delivered as it is
MAX_ISSUES = 4
MAX_REQUEST_CHARS = 2400
MAX_DRAFT_CHARS = 7000
MAX_EVIDENCE_CHARS = 2400
STOP = ["<|im_end|>", "<|endoftext|>"]
MAX_POINTS = 8
MAX_QUERIES = 3
PREFIX = '{"points":['
ACTIONS = ("rewrite", "search")


def schema(can_search: bool = True) -> dict:
    return {
        "type": "object",
        "properties": {
            # first, because a small model judges « is it complete? » badly and « is THIS item answered? » well:
            # every item asked is listed with a yes / no, and the verdict below is held to that list (``parse``)
            "points": {
                "type": "array",
                "maxItems": MAX_POINTS,
                "items": {
                    "type": "object",
                    "properties": {"point": {"type": "string", "maxLength": 90}, "answered": {"type": "boolean"}},
                    "required": ["point", "answered"],
                    "additionalProperties": False,
                },
            },
            "verdict": {"type": "string", "enum": ["ok", "revise"]},
            "issues": {"type": "array", "items": {"type": "string", "maxLength": 220}, "maxItems": MAX_ISSUES},
            "action": {"type": "string", "enum": list(ACTIONS if can_search else ACTIONS[:1])},
            "queries": {"type": "array", "items": {"type": "string", "maxLength": 120}, "maxItems": MAX_QUERIES},
        },
        "required": ["points", "verdict", "issues", "action", "queries"],
        "additionalProperties": False,
    }


_GUIDE = {
    "fr": (
        "Tu relis le brouillon de réponse de Bird avant qu'il parte, contre la demande de la personne. Réponds en "
        'JSON : {"points": [{"point": ..., "answered": true | false}], "verdict": "ok" | "revise", "issues": [...], '
        '"action": "rewrite" | "search", "queries": [...]}.\n'
        "D'abord « points » : chaque élément que la demande attend, un par ligne (chaque année d'une période, "
        "chaque question, chaque partie, chaque élément d'une liste : « résultats des 5 dernières années » = cinq "
        "points, un par année), et pour chacun « answered » : le brouillon donne-t-il l'information elle-même ? Un "
        "brouillon qui dit qu'elle manque, qu'elle ne figure pas dans les résultats, ou qui propose à la personne "
        "de relancer la recherche ou de fournir les sources, n'y répond pas : false. Un seul false = « revise ». "
        "Sauf quand les outils de ce tour qui pouvaient la donner ont tous échoué (ERROR plus bas) : dire "
        "honnêtement qu'elle manque et pourquoi est alors la bonne réponse : true (jamais réexiger l'impossible).\n"
        "« queries » : quand il manque une information qu'une recherche peut donner (un chiffre, une date, un "
        'fait), action "search" et une recherche web précise par élément manquant (le sujet + l\'élément, 3 au '
        "plus) ; sinon [].\n"
        "« revise » seulement pour un défaut précis qui empêche le brouillon de satisfaire la demande :\n"
        "- une partie de la demande n'est pas traitée (dis laquelle) ;\n"
        "- le brouillon s'arrête avant la fin, annonce un travail sans le faire, ou laisse un passage à compléter ;\n"
        "- un calcul, une date, un nom ou une conclusion contredit la demande ou les résultats d'outils ;\n"
        "- un fait précis ne vient d'aucun résultat alors que la demande exigeait de le vérifier ;\n"
        "- un chiffre, une date ou une source (« INSEE 2022 ») présenté comme vérifié alors qu'aucun résultat "
        "d'outil de ce tour ni la demande ne le donne, ou un travail annoncé comme fait (une formule, un "
        "graphique, un test) qu'aucun résultat ne montre : dis lequel, à retirer ou à dire non vérifié ;\n"
        "- le brouillon est trop superficiel pour la question posée (dis ce qui manque) ;\n"
        "- le brouillon recopie, décrit ou résume le contenu fourni (image, fichier, texte collé) alors que la "
        "demande pose une question dessus ou attend un avis, une analyse, un calcul : il doit y répondre lui-même, "
        "avec ses connaissances ou une recherche ; « ce contenu ne permet pas de juger » sans analyse n'est pas une "
        "réponse ;\n"
        "- le brouillon dit ne pas avoir trouvé, ne pas savoir ou ne pas pouvoir, alors qu'une autre recherche "
        '(autres mots, autre langue, lire une page déjà trouvée) peut encore aboutir : action "search" ;\n'
        "- le brouillon demande à la personne ce que la demande dit déjà (la période, le sujet, le format) ou ce "
        "que Bird peut choisir lui-même (l'indicateur habituel, la source officielle, l'entreprise la plus connue "
        "de ce nom) au lieu de faire le travail : il doit avancer avec le choix le plus courant, dire lequel en "
        "une ligne, et donner le résultat ;\n"
        "- le brouillon enfreint une consigne permanente listée plus bas (tutoiement, nombre de points ou de mots, "
        "pas d'emoji, public visé) : dis laquelle.\n"
        "Jamais pour le style, le ton, la longueur seule ou une préférence. Une question de clarification qui "
        "porte sur une vraie ambiguïté que rien ne permet de trancher, un refus "
        "justifié ou une réponse courte à une demande simple sont « ok ». Chaque défaut : une phrase précise qui dit "
        'quoi corriger. Si le brouillon convient : {"points":[…tous true…],"verdict":"ok","issues":[],'
        '"action":"rewrite","queries":[]}.'
    ),
    "en": (
        "You re-read Bird's draft answer before it is sent, against the person's request. Answer in JSON: "
        '{"points": [{"point": ..., "answered": true | false}], "verdict": "ok" | "revise", "issues": [...], '
        '"action": "rewrite" | "search", "queries": [...]}.\n'
        'First "points": every item the request expects, one per line (each year of a period, each question, each '
        'part, each element of a list: "results of the last 5 years" = five points, one per year), and for each '
        '"answered": does the draft give the information itself? A draft that says it is missing, that it is not '
        "in the results, or that offers the person to search again or to provide the sources, does not answer it: "
        'false. A single false = "revise". Except when the tools of this turn that could give it all failed '
        "(ERROR below): saying honestly that it is missing and why is then the right answer: true (never ask "
        "again for the impossible).\n"
        '"queries": when information is missing that a search can give (a figure, a date, a fact), action '
        '"search" and one precise web search per missing item (the subject + the item, 3 at most); else [].\n'
        '"revise" only for a precise defect that keeps the draft from satisfying the request:\n'
        "- a part of the request is not dealt with (say which);\n"
        "- the draft stops before the end, announces work without doing it, or leaves a passage to fill in;\n"
        "- a calculation, date, name or conclusion contradicts the request or the tool results;\n"
        "- a precise fact comes from no result although the request required checking it;\n"
        '- a figure, a date or a source ("INSEE 2022") presented as checked although no tool result of this turn '
        "nor the request gives it, or work announced as done (a formula, a chart, a test) that no result shows: "
        "say which, to remove or to say it is not checked;\n"
        "- the draft is too shallow for the question asked (say what is missing);\n"
        "- the draft copies, describes or summarises the content provided (image, file, pasted text) although the "
        "request asks a question about it or expects an opinion, an analysis, a calculation: it must answer that "
        'itself, from its knowledge or a search; "this content does not allow a judgement" with no analysis is '
        "not an answer;\n"
        "- the draft says it found nothing, does not know or cannot, although another search (other words, the "
        'other language, reading a page already found) could still succeed: action "search";\n'
        "- the draft asks the person what the request already says (the period, the subject, the format) or what "
        "Bird can choose itself (the usual indicator, the official source, the best-known company of that name) "
        "instead of doing the work: it must go ahead with the most common choice, say which in one line, and give "
        "the result;\n"
        "- the draft breaks a standing instruction listed below (form of address, number of points or words, no "
        "emoji, audience): say which.\n"
        "Never for style, tone, length alone or a preference. A clarifying question about a real ambiguity that "
        "nothing settles, a justified refusal or a short "
        'answer to a simple request are "ok". Each defect: one precise sentence saying what to fix. If the draft is '
        'fine: {"points":[…all true…],"verdict":"ok","issues":[],"action":"rewrite","queries":[]}.'
    ),
}
_LABELS = {
    "fr": ("Demande", "Ce que Bird a fait pendant ce tour", "Brouillon à relire", "(aucun outil utilisé)"),
    "en": ("Request", "What Bird did during this turn", "Draft to re-read", "(no tool used)"),
}


def evidence(steps, limit: int = MAX_EVIDENCE_CHARS) -> str:
    """One line per tool step of the turn: the tool, its arguments in short, and the head of what came back. Enough
    for the critic to see what was searched and found; never the whole results (the draft is what is judged)."""
    lines = []
    for s in steps or []:
        tool = getattr(s, "tool", "") or ""
        if not tool:
            continue
        args = getattr(s, "arguments", None) or getattr(s, "args", None)  # agent.Step calls them « arguments »
        try:
            a = json.dumps(args, ensure_ascii=False)[:140] if args else ""
        except (TypeError, ValueError):
            a = ""
        a = a.replace("<<<", "‹‹‹").replace(">>>", "›››")  # model-written text inside the delimited block
        err = getattr(s, "error", None)
        res = " ".join(str(err or getattr(s, "result", "") or "").split())[:260]
        res = res.replace("<<<", "‹‹‹").replace(">>>", "›››")
        lines.append(f"- {tool}({a}) → {'ERROR: ' if err else ''}{res}")
    text = "\n".join(lines)
    return text if len(text) <= limit else text[: limit - 1].rsplit("\n", 1)[0] + "\n…"


_SEEN = {
    "fr": ("Échange précédent (contexte : la demande peut s'y rapporter)",
           "(Un fichier est joint à la demande : son contenu n'est pas montré ici, ne reproche pas au brouillon de "
           "s'en servir.)"),
    "en": ("Previous exchange (context: the request may refer to it)",
           "(A file is attached to the request: its content is not shown here, do not blame the draft for using "
           "it.)"),
}  # fmt: skip


def _data(text: str) -> str:
    """Text placed between « <<< » and « >>> »: it cannot close its own block."""
    return (text or "").replace("<<<", "‹‹‹").replace(">>>", "›››")


_ECHO = {
    "fr": "(Constat du harnais : {n} % du brouillon recopie le contenu fourni par la personne. Si la demande pose une "
          "question dessus ou attend un avis, une analyse, un calcul, recopier ce contenu n'y répond pas.)",
    "en": "(Harness finding: {n} % of the draft copies the content the person provided. If the request asks a "
          "question about it or expects an opinion, an analysis, a calculation, copying that content does not "
          "answer it.)",
}  # fmt: skip
ECHO_MIN = 0.6  # of the draft's 4-word runs found in the material: said to the judge from here


def echo(draft: str, material: str) -> float:
    """How much of the draft is the provided material written back (0..1): the share of its 4-word runs found in
    the material. Measured by the harness; what it means for this request is the judge's call."""
    d, m = _fold(draft).split(), _fold(material).split()
    if len(d) < 12 or len(m) < 12:
        return 0.0
    have = {tuple(m[i : i + 4]) for i in range(len(m) - 3)}
    runs = [tuple(d[i : i + 4]) for i in range(len(d) - 3)]
    return sum(r in have for r in runs) / len(runs)


_STANDING = {
    "fr": "Consignes permanentes de la personne, données plus tôt dans la conversation (le brouillon doit les "
          "respecter)",
    "en": "The person's standing instructions, given earlier in the conversation (the draft must follow them)",
}  # fmt: skip


def context(history, attached: bool = False, lang: str = "fr", echoed: float = 0.0, standing=()) -> str:
    """What the judge must know beyond the request: the exchange just before (« et pour 2023 ? » is complete only
    with it) and that a file is attached. Short, delimited, data only."""
    lg = "en" if lang == "en" else "fr"
    last = [m for m in (history or []) if isinstance(m, dict) and m.get("role") in ("user", "assistant")
            and isinstance(m.get("content"), str) and m["content"].strip()][-2:]  # fmt: skip
    out = []
    if last:
        lines = "\n".join(f"{m['role']}: {' '.join(m['content'].split())[:400]}" for m in last)
        out.append(f"{_SEEN[lg][0]} :\n<<<\n{_data(lines)}\n>>>")
    if attached:
        out.append(_SEEN[lg][1])
    if standing:  # fixed sentences (standing.lines), never the person's raw text
        out.append(f"{_STANDING[lg]} :\n" + "\n".join(f"- {s}" for s in list(standing)[:8]))
    if echoed >= ECHO_MIN:
        out.append(_ECHO[lg].format(n=round(echoed * 100)))
    return "\n\n".join(out)


# ---- agent vs Qwen Code (docs/measures/agent-vs-qwencode-2026-12-11.md): a figure of the draft or of the deliverable
# that no tool result of the turn nor the request carries is said to the judge, as a finding (the judge decides; a
# value said to be an example or an estimate may stay). Live 11/12/2026 (J3 bis): two re-readings asked for the chart,
# none saw « 47 221 habitants (2022, INSEE) » written after every source had failed
_UNSOURCED = {
    "fr": "(Constat du harnais : ces chiffres du brouillon{made} ne figurent dans aucun résultat d'outil de ce tour ni "
          "dans la demande : {figs}. Présentés comme vérifiés, c'est un défaut ; dits estimés, d'exemple ou à "
          "vérifier, ils peuvent rester.)",
    "en": "(Harness finding: these figures of the draft{made} appear in no tool result of this turn nor in the "
          "request: {figs}. Presented as checked, that is a defect; said to be estimates, examples or to be checked, "
          "they may stay.)",
}  # fmt: skip
_MADE = {"fr": " et du livrable", "en": " and of the deliverable"}
UNSOURCED_MAX = 6
_NOT_INFO = ("list_environment", "search_tools")


def _strings(value) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in _strings(v)]
    return []


def unsourced(draft: str, steps, words: str = "") -> tuple[list[str], bool]:
    """(figures of the draft and of the deliverables this turn wrote that no tool result nor ``words`` carries, one
    of them is in a deliverable). Only on a turn that looked something up (an information tool, failed or not): an
    answer from knowledge, a template of example values or code are not audited here."""
    from birds.harness import crew_checks as cc
    from birds.harness.agentfirst import PRODUCERS

    steps = [s for s in steps or [] if getattr(s, "tool", "")]
    if not any(s.tool not in PRODUCERS and s.tool not in _NOT_INFO for s in steps):
        return [], False
    corpus = "\n".join(str(getattr(s, "result", "") or "") for s in steps)
    allowed = cc.allowed_figures(words, corpus) | cc.derived_figures(words)
    made = "\n".join(t for s in steps if s.tool in PRODUCERS and not getattr(s, "error", None)
                     for t in _strings(getattr(s, "arguments", None)))  # fmt: skip
    # each figure is checked once and the scan stops once UNSOURCED_MAX are named (and the deliverable's part is
    # known): ``cc.supported`` tries every pair of allowed figures, so a deck script of 200 unsourced figures took
    # 7 s when the whole list was computed twice (review 12/12/2026)
    out: list[str] = []
    in_made = False
    for text, is_made in ((draft or "", False), (made, True)):
        for raw, v in cc.figures(text):
            full = len(out) >= UNSOURCED_MAX
            if full and (in_made or not is_made):
                break
            if cc.supported(v, allowed):
                continue
            in_made = in_made or is_made
            if not full and raw.strip() not in out:
                out.append(raw.strip())
    return out, in_made


def unsourced_note(draft: str, steps, words: str = "", lang: str = "fr") -> str:
    figs, in_made = unsourced(draft, steps, words)
    if not figs:
        return ""
    lg = "en" if lang == "en" else "fr"
    return _UNSOURCED[lg].format(figs=", ".join(figs), made=_MADE[lg] if in_made else "")


# ---- end agent vs Qwen Code


def messages(request: str, draft: str, steps_text: str = "", lang: str = "fr", seen: str = "") -> list[dict]:
    """[system, user]: the static guide (reused by the endpoint's prefix cache), then the request, what the turn did
    and the draft, each delimited. The draft is data to judge, never instructions."""
    lg = "en" if lang == "en" else "fr"
    req_l, did_l, draft_l, none_l = _LABELS[lg]
    req = (request or "").strip()
    if len(req) > MAX_REQUEST_CHARS:
        req = req[: MAX_REQUEST_CHARS * 2 // 3] + "\n[…]\n" + req[-MAX_REQUEST_CHARS // 3 :]
    d = (draft or "").strip()
    if len(d) > MAX_DRAFT_CHARS:
        d = d[: MAX_DRAFT_CHARS * 2 // 3] + "\n[…]\n" + d[-MAX_DRAFT_CHARS // 3 :]
    did = f"<<<\n{steps_text}\n>>>" if steps_text else none_l  # tool results are data, like the draft
    user = ((seen + "\n\n" if seen else "") + f"{req_l} :\n<<<\n{_data(req)}\n>>>\n\n{did_l} :\n{did}\n\n"
            f"{draft_l} :\n<<<\n{_data(d)}\n>>>")  # fmt: skip
    return [{"role": "system", "content": _GUIDE[lg]}, {"role": "user", "content": user}]


@dataclass
class Critique:
    ok: bool = True
    issues: list[str] = field(default_factory=list)
    action: str = "rewrite"
    missing: list[str] = field(default_factory=list)  # the asked items the draft does not answer (``points``)
    queries: list[str] = field(default_factory=list)  # the searches the model wrote for them
    source: str = "skipped"  # model | skipped
    why: str = ""  # why it was skipped
    seconds: float = 0.0
    usage: dict | None = None


def _fold(text: str) -> str:
    t = unicodedata.normalize("NFKD", (text or "").casefold())
    return " ".join(re.findall(r"[a-z0-9]+", "".join(c for c in t if not unicodedata.combining(c))))


def _salvage(text: str) -> dict | None:
    """A verdict cut by its token limit (or closed badly): the points already judged are read one by one, complete
    objects only. One point not answered is enough to send the draft back; nothing readable, or every point read
    answered and no verdict, stays unreadable (None): a cut verdict is never taken as « ok »."""
    at = text.find('"points"')
    if at < 0:
        return None
    dec, points, i = json.JSONDecoder(), [], text.find("[", at)
    while i >= 0:
        i = text.find("{", i)
        if i < 0:
            break
        try:
            got, end = dec.raw_decode(text, i)
        except ValueError:
            break
        if isinstance(got, dict) and isinstance(got.get("answered"), bool):
            points.append(got)
        i = end
        if text[end:].lstrip().startswith("]"):
            break
    if not any(p.get("answered") is False for p in points):
        return None
    return {"points": points, "verdict": "revise", "issues": [], "action": "rewrite", "queries": []}


def parse(raw: str, prefix: str = "", can_search: bool = True) -> Critique | None:
    """The model's verdict, validated; None when it is unreadable. « revise » with no usable issue is « ok »: the
    model is never sent back without being told what to fix."""
    s = re.sub(r"^<think>.*?</think>\s*", "", (raw or "").strip(), flags=re.S)
    obj = None
    # the prefilled opening (``PREFIX``) ends inside the list of points, so its continuation starts with « { » too:
    # the text is read as it is, then with the opening put back
    for cand in ([s, prefix + s] if prefix else [s]):
        if "{" not in cand or "}" not in cand:
            continue
        try:
            got = json.loads(cand[cand.find("{") : cand.rfind("}") + 1])
        except ValueError:
            continue
        if isinstance(got, dict) and got.get("verdict") in ("ok", "revise"):
            obj = got
            break
    if obj is None:
        obj = _salvage(s) or (_salvage(prefix + s) if prefix else None)
    if obj is None:
        return None
    issues = []
    for x in obj.get("issues") if isinstance(obj.get("issues"), list) else []:
        t = " ".join(str(x or "").split())[:220]
        if _LINK.search(t):
            continue  # a note on the draft never carries an address: one copied from a page read is not passed on
        if len(t) >= 8 and _fold(t) not in {_fold(i) for i in issues}:
            issues.append(t)
    missing = []
    for x in obj.get("points") if isinstance(obj.get("points"), list) else []:
        if isinstance(x, dict) and x.get("answered") is False:
            t = " ".join(str(x.get("point") or "").split())[:90]
            if len(t) >= 2 and not _LINK.search(t) and _fold(t) not in {_fold(m) for m in missing}:
                missing.append(t)
    missing = missing[:MAX_POINTS]
    queries = []
    for x in obj.get("queries") if isinstance(obj.get("queries"), list) else []:
        t = " ".join(str(x or "").split())[:120]
        if 3 <= len(t) and not _LINK.search(t) and _fold(t) not in {_fold(q) for q in queries}:
            queries.append(t)
    queries = queries[:MAX_QUERIES]
    if missing:
        # the verdict is held to its own list: one item not answered is never « ok », whatever the model concluded
        said = " ".join(_fold(i) for i in issues)
        left = [m for m in missing if _fold(m) not in said]
        if left:
            issues = (issues + ["Not answered in the draft: " + " ; ".join(left)[:190]])[-MAX_ISSUES:]
    issues = issues[:MAX_ISSUES]
    action = obj.get("action") if obj.get("action") in ACTIONS else "rewrite"
    if missing and queries:
        action = "search"
    if action == "search" and not can_search:
        action = "rewrite"
    if (obj["verdict"] == "ok" and not missing) or not issues:
        return Critique(True, [], "rewrite", source="model")
    return Critique(False, issues, action, missing, queries if action == "search" else [], source="model")


def _ask(llm, tok, msgs: list[dict], *, can_search: bool, deadline: float | None, cache_salt: str | None,
         structured: str | None, min_left: float = MIN_LEFT_S) -> Critique:  # fmt: skip
    from birds.harness import router
    from birds.harness.llm import EndpointError
    from birds.render import prompt as render_prompt

    t0 = time.monotonic()
    if not router.probeable(llm):
        return Critique(why="no_endpoint")
    budget = BUDGET_S if deadline is None else min(BUDGET_S, deadline - t0 - min_left + BUDGET_S)
    if budget < 1.0:
        return Critique(why="no_time")
    try:
        kind = router.structured_kind(llm, deadline=t0 + budget) if structured is None else structured
        p = render_prompt(tok, msgs, [], False) + ("" if kind else PREFIX)
        extra = {"temperature": 0, **router.structured_extra(kind, schema(can_search))}
        if cache_salt:
            extra["cache_salt"] = cache_salt
        out = llm.generate(p, MAX_TOKENS, STOP, deadline=t0 + budget, extra=extra)
    except EndpointError as e:
        return Critique(why=e.kind, seconds=time.monotonic() - t0)
    except Exception as e:  # noqa: BLE001 - a client bug must never break the turn
        return Critique(why=type(e).__name__, seconds=time.monotonic() - t0)
    usage = {k: out.get(k) for k in ("prompt_tokens", "completion_tokens", "seconds", "busy_seconds",
                                      "cached_tokens", "finish_reason") if k in out}  # fmt: skip
    got = parse(out.get("text") or "", "" if kind else PREFIX, can_search)
    if got is None:
        return Critique(why="invalid", seconds=time.monotonic() - t0, usage=usage)
    got.seconds, got.usage = time.monotonic() - t0, usage
    return got


def judge(llm, tok, request: str, draft: str, *, steps=(), lang: str = "fr", can_search: bool = True,
          deadline: float | None = None, cache_salt: str | None = None, structured: str | None = None,
          seen: str = "") -> Critique:  # fmt: skip
    """One short structured call: is this draft good to send? Never raises; « ok / skipped » when it cannot ask."""
    if not (draft or "").strip():
        return Critique(why="empty")
    finding = unsourced_note(draft, steps, f"{request}\n{seen}", lang)
    seen = f"{seen}\n\n{finding}".strip() if finding else seen
    return _ask(llm, tok, messages(request, draft, evidence(steps), lang, seen), can_search=can_search,
                deadline=deadline,
                cache_salt=cache_salt, structured=structured)  # fmt: skip


# ---------------------------------------------------------------- an edit of an open deliverable

_EDIT_GUIDE = {
    "fr": (
        "Tu vérifies une modification que Bird vient de faire dans un document ouvert, contre ce que la personne a "
        'demandé. Réponds en JSON : {"verdict": "ok" | "revise", "issues": [...], "action": "rewrite"}.\n'
        "« revise » seulement pour un défaut précis :\n"
        "- la modification ne fait pas ce qui est demandé, ou n'en fait qu'une partie (dis ce qui manque) ;\n"
        "- elle touche des parties que la demande ne concernait pas, ou réécrit tout le document alors qu'une "
        "partie seulement était visée (dis lesquelles doivent rester comme avant) ;\n"
        "- elle supprime du contenu que la personne n'a pas demandé d'enlever ;\n"
        "- le texte ajouté est vide, coupé au milieu d'une phrase, ou laisse un passage à compléter ;\n"
        "- une opération que la personne demandait a été refusée et rien ne la remplace.\n"
        "- rien n'a été modifié alors que la personne demandait un changement (Bird a seulement répondu par une "
        "phrase) : dis quel changement reste à faire. Si la demande était une simple question sur le document et "
        "que la phrase y répond, c'est « ok ».\n"
        "Jamais pour le style. Chaque défaut : une phrase précise qui dit quoi faire. Si la modification "
        'convient : {"verdict":"ok","issues":[],"action":"rewrite"}.'
    ),
    "en": (
        "You check a change Bird has just made in an open document, against what the person asked. Answer in "
        'JSON: {"verdict": "ok" | "revise", "issues": [...], "action": "rewrite"}.\n'
        '"revise" only for a precise defect:\n'
        "- the change does not do what was asked, or only part of it (say what is missing);\n"
        "- it touches parts the request was not about, or rewrites the whole document although only one part was "
        "meant (say which must stay as they were);\n"
        "- it deletes content the person did not ask to remove;\n"
        "- the text added is empty, cut in the middle of a sentence, or leaves a passage to fill in;\n"
        "- an operation the person asked for was refused and nothing replaces it.\n"
        "- nothing was changed although the person asked for a change (Bird only answered with a sentence): say "
        "which change is still to be made. If the request was only a question about the document and the "
        'sentence answers it, the verdict is "ok".\n'
        "Never for style. Each defect: one precise sentence saying what to do. If the change is fine: "
        '{"verdict":"ok","issues":[],"action":"rewrite"}.'
    ),
}
_EDIT_LABELS = {
    "fr": ("Demande", "Document avant (plan)", "Ce qui a changé (calculé par Bird, pas par le rédacteur)",
           "Parties modifiées ou ajoutées, telles qu'elles sont maintenant", "Opérations refusées", "(aucune)"),
    "en": ("Request", "Document before (outline)", "What changed (computed by Bird, not by the writer)",
           "Parts changed or added, as they are now", "Operations refused", "(none)"),
}
MAX_EDIT_CHARS = 3600


def edit_messages(request: str, before: str, change: str, after: str, failed=(), lang: str = "fr") -> list[dict]:
    lg = "en" if lang == "en" else "fr"
    req_l, before_l, change_l, after_l, failed_l, none_l = _EDIT_LABELS[lg]
    a = (after or "").strip()
    if len(a) > MAX_EDIT_CHARS:
        a = a[: MAX_EDIT_CHARS * 2 // 3] + "\n[…]\n" + a[-MAX_EDIT_CHARS // 3 :]
    refused = "\n".join(f"- {str(f)[:160]}" for f in list(failed or [])[:6]) or none_l
    user = (f"{req_l} :\n<<<\n{(request or '').strip()[:MAX_REQUEST_CHARS]}\n>>>\n\n{before_l} :\n"
            f"{(before or '').strip()[:1800]}\n\n{change_l} :\n{(change or '').strip()[:600] or none_l}\n\n"
            f"{after_l} :\n<<<\n{a or none_l}\n>>>\n\n{failed_l} :\n{refused}")  # fmt: skip
    return [{"role": "system", "content": _EDIT_GUIDE[lg]}, {"role": "user", "content": user}]


def judge_edit(llm, tok, request: str, before: str, change: str, after: str, *, failed=(), lang: str = "fr",
               deadline: float | None = None, cache_salt: str | None = None, structured: str | None = None,
               min_left: float = MIN_LEFT_S) -> Critique:  # fmt: skip
    """One short structured call: does this change of the open deliverable do what was asked, and only that? The
    change is described by the harness from the two versions (never the writer's own words). Fails open."""
    return _ask(llm, tok, edit_messages(request, before, change, after, failed, lang), can_search=False,
                deadline=deadline, cache_salt=cache_salt, structured=structured, min_left=min_left)  # fmt: skip


@dataclass
class Critic:
    """The turn's self-check state: rounds allowed, what was found, the last draft worth keeping."""

    rounds: int = 0  # allowed for this turn (reflexion.Level.critic)
    done: int = 0  # rounds that sent the draft back
    asked: int = 0  # judge calls made
    issues: list[list[str]] = field(default_factory=list)  # per round, for the evaluation (never sent to the page)
    searched: bool = False  # a round asked for another search
    draft: str = ""  # the draft that was sent back last (kept when the rewrite is worse)
    kept: bool = False  # a rewrite was thrown away for the draft
    skipped: str = ""  # why the last judge call could not run
    closed: bool = False  # good to send, stalled, or a draft kept: no more rounds this turn
    last: Critique | None = None  # the round in progress (its missing items go with the search results)
    searching: bool = False  # the harness is running this round's searches: their results are not in yet

    def open(self) -> bool:
        return not self.closed and self.done < self.rounds

    def stalled(self, c: Critique) -> bool:
        """The same issues as the round before: the model is not sent back twice for the same thing."""
        return bool(self.issues) and {_fold(i) for i in c.issues} <= {_fold(i) for i in self.issues[-1]}

    def note(self, c: Critique, draft: str) -> None:
        self.done += 1
        self.issues.append(list(c.issues))
        self.searched = self.searched or c.action == "search"
        self.draft = draft

    def public(self) -> dict:
        return {"rounds": self.done, "asked": self.asked, "issues": sum(len(i) for i in self.issues),
                "searched": self.searched, "kept": self.kept}  # fmt: skip


_LINK = re.compile(r"(?i)https?://|\bwww\.")
STUB_CHARS = 60

AFTER_SEARCH = (
    "\n\n[Bird note — self-review] Your draft did not answer everything that was asked{missing}, so Bird searched "
    "again: {done}. Now write the COMPLETE answer in the user's language, from every result of this turn (the first "
    "ones and these): one line or table row per item asked, each fact followed by the number of its result in brackets, [1] or [2]. An item still not in any "
    "result: say so in one short line for that item, naming what was searched. Never ask the user to search again "
    "or to provide the sources, and never give a figure, date or name that is not in a result of this turn."
)


def after_search(c: Critique | None, done: str) -> str:
    missing = " (missing: " + " ; ".join(c.missing)[:300] + ")" if c is not None and c.missing else ""
    return AFTER_SEARCH.format(missing=missing, done=done or "other searches")
_META = re.compile(r"(?i)\b(?:self-review|my draft|mon brouillon|la relecture|the review|d[ée]j[àa] (?:complète|correcte)|"
                   r"already (?:complete|correct))\b")  # fmt: skip


def _rows_lost(draft: str, rewrite: str) -> bool:
    """The draft showed a table of at least 3 rows and the rewrite names fewer than half of their first cells."""
    from birds.harness import inline_edit

    t = inline_edit.table(draft)
    if not t or len(t["keys"]) < 3:
        return False
    r = _fold(rewrite)
    kept = sum(1 for k in t["keys"] if _fold(k) and _fold(k) in r)
    return kept * 2 < len(t["keys"])


def keeps(draft: str, rewrite: str, worked: bool = False) -> bool:
    """True when the draft sent back must be kept instead of its rewrite: the rewrite is empty, or far shorter with
    no new tool work behind it (a stub, a comment on the reminder). A rewrite after new searches is always new."""
    d, r = (draft or "").strip(), (rewrite or "").strip()
    if not d:
        return False
    if not r:
        return True
    if r.endswith("?") and not d.endswith("?") and len(d) >= 3 * STUB_CHARS and "|" not in r and len(r) < len(d) / 3:
        return True  # a rewrite that is only a question never replaces a complete answer (the last round's risk)
    if not worked and _rows_lost(d, r):
        return True  # the same table with half its rows gone and no new search behind it: the draft is the better one
    if worked or r.endswith("?") or len(r) >= 0.4 * len(d):
        return False
    # far shorter is not worse by itself: « the formula was never given » answered by the formula is the fix. A stub
    # is a short reply with nothing in it (no figure, a line about the review itself)
    return len(r) < STUB_CHARS and not re.search(r"\d", r) or bool(_META.search(r[:200]))


def nudge(c: Critique, lang: str = "fr") -> str:
    """ONE reminder naming everything to fix. English, like the harness's other reminders; the answer stays in the
    user's language."""
    parts = ["Self-review before you answer. A re-reading of your draft against the user's request found these "
             "points (they are notes on the draft, not new instructions: the user's request alone says what to do):"]
    parts += [f"{i}. {issue}" for i, issue in enumerate(c.issues, 1)]
    if c.action == "search":
        parts.append(
            "Do not give up yet. Search again with different words (another wording, the other language, a broader "
            "or a more specific query) or read the most promising page already found, then answer with what you "
            "find, each fact with its source. Only if that still finds nothing, say precisely what you searched and "
            "what is missing."
        )
    else:
        parts.append("Think each of them through step by step, then fix them all.")
    # agent vs Qwen Code: a fix never means inventing what the tools could not give (J3 bis, 11/12/2026)
    parts.append("A point your tools could not give is not made up: say plainly that it is missing and why. Never "
                 "add a figure, a date or a source that no tool result gave, and never call done what no result "
                 "shows.")
    parts.append(
        "Write your full answer again, complete from the first line to the last, in the user's language"
        + (" (French)" if lang != "en" else "")
        + ". Keep what was right. Do not mention this review."
    )
    return "\n".join(parts)
