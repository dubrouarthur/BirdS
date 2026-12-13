"""The two hooks around a model turn when the user's workbook is in the conversation (called by
``analysis.hooks.prepare`` / ``finish``, which hand plain computations to the data card as before).

``prepare``: opens the workbook (.xlsx, .xlsm, .csv), replays the patch log the browser sent, audits it, asks the
planner what the turn wants (edit, query, audit, explain) and does it: a patch is validated and applied (version
N+1), or held for a confirmation when it deletes; a query is computed with its provenance; a formula is read with
its precedents. It returns the workbook card (built from these results only) and the note the model gets.

``finish``: every number of the model's answer is checked against the harness's facts; an answer with a number
found nowhere is replaced by the harness's own sentence (the change summary).
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import secrets
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from birds.harness.data_notes import WORKBOOK_MARKERS as MARKERS
from birds.harness.workbook import audit as A
from birds.harness.workbook import formula as F
from birds.harness.workbook import steps as STEPS
from birds.harness.workbook import summary as S
from birds.harness.workbook import values as V
from birds.harness.workbook.model import TABULAR_EXT, WorkbookError, open_book, predicted_losses
from birds.harness.workbook.refs import cell_name, quote_sheet

log = logging.getLogger("bird.workbook")

MAX_CARD_ROWS = 200
MAX_DIFF_ROWS = 40
MAX_PATCHES = 200
HISTORY_ERROR = {
    "fr": "L’historique du classeur est incomplet. Aucune modification appliquée. Rouvrez la dernière version valide",
    "en": "The workbook history is incomplete. No changes were applied. Reopen the last valid version",
}
HISTORY_FULL = {
    "fr": "Le classeur a atteint la limite de 200 modifications. Téléchargez la dernière version puis rouvrez-la",
    "en": "The workbook reached the limit of 200 changes. Download the latest version and reopen it",
}

NOTES = {
    "edit": {"fr": "\n\n[Bird a modifié « {name} » : version {version}. Changements appliqués par Bird :\n{lines}\n"
                   "Écris 1 à 3 phrases qui résument ces changements (la carte montre le détail avec « Annuler ») ; "
                   "n'invente aucun autre changement ni aucun chiffre.]",
             "en": "\n\n[Bird modified '{name}': version {version}. Changes applied by Bird:\n{lines}\nWrite 1 to 3 "
                   "sentences summing up these changes (the card shows the detail with 'Undo'); do not invent any "
                   "other change or figure.]"},
    "confirm": {"fr": "\n\n[Bird propose une modification de « {name} » qui demande l'accord de l'utilisateur :\n"
                      "{lines}\nDis en une phrase que la carte permet de l'appliquer ou de l'annuler.]",
                "en": "\n\n[Bird proposes a change to '{name}' that needs the user's approval:\n{lines}\nSay in one "
                      "sentence that the card lets them apply or cancel it.]"},
    "audit": {"fr": "\n\n[Bird a vérifié « {name} » : {line}.\n{lines}\nPrésente ces points en 2 à 4 phrases, sans en "
                    "inventer ; la carte propose « Tout corriger ».]",
              "en": "\n\n[Bird checked '{name}': {line}.\n{lines}\nPresent these points in 2 to 4 sentences, "
                    "inventing none; the card offers 'Fix all'.]"},
    "clean": {"fr": "\n\n[Bird a vérifié « {name} » : aucune erreur de formule ni incohérence trouvée. Dis-le en une "
                    "phrase.]",
              "en": "\n\n[Bird checked '{name}': no formula error or inconsistency found. Say so in one sentence.]"},
    "calc": {"fr": "\n\n[Bird a calculé sur « {name} », plage {range} : {label} = {value} ({numbers} nombres sur "
                   "{cells} cellules). Donne ce résultat en une phrase, avec ce chiffre exactement ; n'en calcule et "
                   "n'en invente aucun autre.]",
             "en": "\n\n[Bird computed on '{name}', range {range}: {label} = {value} ({numbers} numbers out of {cells} "
                   "cells). Give this result in one sentence, with this exact figure; do not compute or invent any "
                   "other.]"},
    "explain": {"fr": "\n\n[Bird a lu la formule de {lines}\nExplique en 2 à 4 phrases ce que calcule cette formule, "
                      "pas à pas, avec ces valeurs uniquement.]",
                "en": "\n\n[Bird read the formula of {lines}\nExplain in 2 to 4 sentences what this formula "
                      "computes, step by step, with these values only.]"},
    "query": {"fr": "\n\n[Bird a calculé sur « {name} » ({source}, {n} lignes) :\n{title}\n{table}\nCommente ce "
                    "résultat en 2 à 4 phrases, avec ces chiffres uniquement ; le tableau est affiché.]",
              "en": "\n\n[Bird computed on '{name}' ({source}, {n} rows):\n{title}\n{table}\nComment on this result "
                    "in 2 to 4 sentences, with these figures only; the table is shown.]"},
    "refused": {"fr": "\n\n[La modification demandée n'a pas pu être appliquée à « {name} » : {why}. Explique-le en "
                      "une phrase et propose une autre façon de faire.]",
                "en": "\n\n[The change asked could not be applied to '{name}': {why}. Explain it in one sentence "
                      "and suggest another way.]"},
    "nofix": {"fr": "\n\n[Bird n'a trouvé aucun point corrigeable dans {where} de « {name} » : rien n'a été modifié, "
                    "aucune nouvelle version. Dis-le en une phrase.]",
              "en": "\n\n[Bird found nothing it can fix in {where} of '{name}': nothing was changed, no new version. "
                    "Say so in one sentence.]"},
    "unchanged": {"fr": "\n\n[Bird n'a rien eu à modifier dans « {name} » : {where} est déjà comme demandé, aucune "
                        "nouvelle version. Dis-le en une phrase.]",
                  "en": "\n\n[Bird had nothing to change in '{name}': {where} is already as asked, no new version. "
                        "Say so in one sentence.]"},
}  # fmt: skip
TEXT = {
    "edit": {"fr": "Voici la version {version} de **{name}** :", "en": "Here is version {version} of **{name}**:"},
    "confirm": {"fr": "Cette modification de **{name}** demande votre accord : {line} Appliquez-la depuis la carte, "
                      "ou annulez-la.",
                "en": "This change to **{name}** needs your approval: {line} Apply it from the card, or cancel it."},
    "audit": {"fr": "J'ai vérifié **{name}** : {line}. La carte détaille chaque point ; « Tout corriger » applique les "
                    "corrections calculées par Bird, dans une nouvelle version.",
              "en": "I checked **{name}**: {line}. The card lists each point; 'Fix all' applies the fixes Bird "
                    "computed, as a new version."},
    "clean": {"fr": "J'ai vérifié **{name}** : aucune erreur de formule ni incohérence trouvée.",
              "en": "I checked **{name}**: no formula error or inconsistency found."},
    "explain": {"fr": "Voici ce que contient {ref} :", "en": "Here is what {ref} holds:"},
    "calc": {"fr": "{label} de {range} : **{value}** ({numbers} nombres sur {cells} cellules), calculé par Bird sur "
                   "**{name}**.",
             "en": "{label} of {range}: **{value}** ({numbers} numbers out of {cells} cells), computed by Bird on "
                   "**{name}**."},
    "query": {"fr": "Calculé par Bird sur **{name}** ({source}) : {title}.",
              "en": "Computed by Bird on **{name}** ({source}): {title}."},
    "refused": {"fr": "Je n'ai pas pu appliquer cette modification à **{name}** : {why}.",
                "en": "I could not apply this change to **{name}**: {why}."},
    "nofix": {"fr": "Aucun point corrigeable dans {where} : rien n'a été modifié dans **{name}**.",
              "en": "Nothing to fix in {where}: **{name}** was not changed."},
    "unchanged": {"fr": "Rien à changer dans **{name}** : {where} est déjà comme demandé.",
                  "en": "Nothing to change in **{name}**: {where} is already as asked."},
}  # fmt: skip
# ops whose whole effect is on the cells' values or formats: no changed cell means nothing was done
SAME_WITHOUT_DIFF = frozenset({"number_format", "clean", "fill_blanks", "sort_range", "dedupe", "set_values"})


@dataclass
class WbPrep:
    name: str
    card: dict
    note: str
    text: str  # the harness's own answer (the demo, and the fallback of finish)
    allowed: list[float] = field(default_factory=list)
    lang: str = "fr"
    plan: dict | None = None
    planned: dict = field(default_factory=dict)
    about: bool = True
    result: dict | None = None
    workbook: bool = True


class ToAgent(Exception):  # noqa: N818 - a hand-over, not an error
    """The workbook turn is handed to the agent loop (Bird 35B, « l'agent a la main »): the typed plan cannot do
    what is asked — the planner said so (intent « agent »), or its plan was refused after its correction, or no
    model plan came back for an edit and only the rules' guess was left. The agent loop then edits the real file
    with edit_office_file / run_office_script (birds/harness/officetools.py), whose report is checked by the harness.

    Raised, not returned, on purpose: ``analysis.hooks.prepare`` (the only caller) returns None for any exception
    of the workbook module (« the analysis must never lose the turn »), and a turn with no data preparation is the
    agent loop's (web/backends.py: ``af = … data_prep is None …``). A returned value would be profiled as a plain
    table by the data card, and the agent loop switched off. ``why`` is logged (event « workbook_to_agent »)."""

    def __init__(self, why: str, meta: dict | None = None):
        super().__init__(why)
        self.why, self.meta = why, dict(meta or {})


def agent_profile(llm) -> bool:
    """The model ``llm`` reaches runs its chat turn as an agent loop (models.Autonomy.agent_first, Bird 35B) and
    the loop is not switched off (BIRD_AGENT_FIRST=0): a workbook turn may then be handed to it (``ToAgent``).
    BIRD_WORKBOOK_HANDOVER=0 keeps the turn in the workbook module whatever happens (the « before » arm of an A/B)."""
    import os

    if os.environ.get("BIRD_AGENT_FIRST", "").strip() == "0" or os.environ.get("BIRD_WORKBOOK_HANDOVER", "").strip() == "0":
        return False
    try:
        from birds.harness import agentsystem, models

        m = models.spec_of(llm)
        # the system in force (console choice « Guidé », environment), not the registry's default
        return bool(m is not None and agentsystem.autonomy(m).agent_first)
    except Exception:  # noqa: BLE001
        return False


def _newer_version(workspace: Path, name: str) -> bool:
    try:
        from birds.harness import officetools

        current = officetools.family(name)[2]
        return name.lower().endswith(".xlsx") and max(officetools.versions(Path(workspace), name), default=0) > current
    except Exception:  # noqa: BLE001
        return False


def _delivery_copy(root: Path, path: Path, latest: Path) -> bool:
    """Only the request's exact duplicate from a previous answer, never a canvas or an output."""
    from birds.harness.tools.actions import MADE_DIR, NOW_TURN

    turn = latest.parent
    if (turn.parent != root / MADE_DIR or not re.fullmatch(r"[0-9]{4}", turn.name)
            or int(turn.name) >= NOW_TURN or latest.name != path.name):
        return False
    try:
        return (not turn.parent.is_symlink() and not turn.is_symlink() and not latest.is_symlink()
                and latest.stat().st_size == path.stat().st_size and latest.read_bytes() == path.read_bytes())
    except OSError:
        return False


def _as_seen(path: Path, st, mirror: Path | None = None) -> bool:
    """Before the agent loop takes the turn: the request's own copy of an .xlsx becomes the workbook as the person
    sees it, the browser's patch log replayed (``st``). The loop's office tools (read_file, edit_office_file,
    run_office_script) open the file on disk: without this they started again from the file as first attached and
    the changes of the earlier turns were lost in the version they delivered (live 11/12/2026, « ventes-2025.xlsx »:
    turn 1's « Synthèse » sheet and chart were missing from turn 2's file). Only a file with a patch log (a web
    request, whose workspace is its own temporary copy); never raises."""
    temps = []

    def stage(target, content):
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as f:
            temp = Path(f.name)
            temps.append(temp)
            f.write(content)
        return temp

    try:
        if not st.history or path.suffix.lower() != ".xlsx":
            return True
        from birds.harness.workbook import export as E

        data, _, _, report = E.save(st, "xlsx")
        if not data or report.get("lost"):
            return False
        rendered = stage(path, data)
        if mirror is None:
            rendered.replace(path)
        else:
            # The table reader opens the attachment, whereas Office resolves the prior delivery.
            # Prepare both copies before publishing either. Roll back if the second rename fails.
            twin = stage(mirror, data)
            original = stage(path, path.read_bytes())
            rendered.replace(path)
            try:
                twin.replace(mirror)
            except OSError:
                original.replace(path)
                raise
        return True
    except Exception:  # noqa: BLE001 - never leave part of the workbook on disk
        log.warning("workbook not materialized for the agent loop")
        return False
    finally:
        for temp in temps:
            temp.unlink(missing_ok=True)


def _hand_over(why: str, meta: dict) -> ToAgent:
    log.info(json.dumps({"event": "workbook_to_agent", "why": why[:200],
                         **{k: meta[k] for k in ("source", "rounds", "seconds", "refused", "fallback") if k in meta}},
                        ensure_ascii=False, default=str))  # fmt: skip
    return ToAgent(why, meta)


@dataclass
class Handoff:
    """A plain computation, handed back to the data card: the analysis spec the planner's call chose (``obj``:
    {"analysis": …, "chart": …}), or None when no model decided (rules, or a failed call: ``source``)."""

    obj: dict | None
    source: str
    meta: dict = field(default_factory=dict)


def handles(name: str) -> bool:
    return str(name).lower().endswith(TABULAR_EXT)


def _patches_for(patches: dict | None, name: str) -> list:
    if not patches:
        return []
    got = patches.get(name) or patches.get(Path(name).name) or []
    return got if isinstance(got, list) else []


def _selection_for(selection: dict | None, name: str) -> dict | None:
    if not isinstance(selection, dict):
        return None
    got = selection.get(name) or selection.get(Path(name).name)
    return got if isinstance(got, dict) else None


def load(path: Path, name: str, patches: list, lang: str = "fr"):
    """(state, replay error or ''): the workbook with the browser's patch log replayed."""
    from birds.harness.workbook.ops import State, apply, validate

    st = State(open_book(path, name))
    for i, p in enumerate(patches[:MAX_PATCHES]):
        try:
            apply(st, validate(p, st), lang=lang, with_diff=False)
        except Exception as e:  # noqa: BLE001 - malformed history must never expose a half-applied patch
            # apply mutates the book operation by operation. Rebuild only on failure,
            # from the original and the complete patches before the failed one.
            clean = State(open_book(path, name))
            for prior in patches[:i]:
                apply(clean, validate(prior, clean), lang=lang, with_diff=False)
            return clean, str(e) or type(e).__name__
    return st, HISTORY_FULL[lang] if len(patches) > MAX_PATCHES else ""


def _blocked(st, lang: str, reason: str) -> WbPrep:
    """A final refusal, without a patch, a partial grid, or a hand-off to another editor."""
    card = {"type": "workbook", "name": st.name, "lang": lang, "version": st.version,
            "intent": "edit", "error": reason, "next": []}
    return _prep(st, card, "refused", lang, {"why": reason}, [], None, {"source": "history"})


def stage_xlsx(workspace, names, patches, selection, lang):
    """Replay only the active attachment before even the plain table reader opens it.

    The web request has its own copy. Keep the replayed state for the planner, so a chart
    move or an insertion does not run twice. A different version cannot inherit this log.
    """
    if not patches:
        return None
    from birds.harness import officetools

    path = next((workspace / n for n in names if handles(n) and (workspace / n).is_file()), None)
    if path is None or path.suffix.lower() != ".xlsx":
        return None
    log_entries = _patches_for(patches, path.name)
    if not log_entries or (selection and _selection_for(selection, path.name) is None):
        return None
    root = workspace.resolve()
    if path.is_symlink() or path.parent.is_symlink() or path.resolve().parent not in (root, root / "pieces-jointes"):
        return None
    st, error = load(path, path.name, log_entries, lang)
    versions = officetools.versions(workspace, path.name)
    latest = versions.get(max(versions, default=0))
    if error or latest is None:
        return _blocked(st, lang, HISTORY_ERROR[lang])
    mirror = latest if latest != path.resolve() else None
    if mirror and not _delivery_copy(root, path, mirror):
        return _blocked(st, lang, HISTORY_ERROR[lang])
    if not _as_seen(path, st, mirror):
        return _blocked(st, lang, HISTORY_ERROR[lang])
    return st


def prepare(workspace: Path, names: list[str], words: str, lang: str = "fr", *, llm=None, tok=None, history=None,
            mode: str = "rules", structured: str = "", budget: float | None = None, cache_salt: str | None = None,
            fresh: list[str] | None = None, patches: dict | None = None,
            frame=None, selection: dict | None = None, staged=None) -> WbPrep | Handoff | None:  # fmt: skip
    """The workbook turn; a ``Handoff`` when the turn is a plain computation (or none) for the data card; None when
    there is no workbook. ``frame``: the main table as the data card reads it (the analysis part of the schema).
    ``selection``: {file name: {"sheet", "range"}}, the range selected in the workbook's Bird panel (a turn sent from
    the panel is about the workbook: the planner reads it, the rules take it as the default range)."""
    from birds.harness.workbook import planner

    lang = "en" if lang == "en" else "fr"
    path = next((workspace / n for n in names if str(n).lower().endswith(TABULAR_EXT) and (workspace / n).is_file()),
                None)  # fmt: skip
    if path is None:
        return None
    # the agent loop works on the same workbook, with the same patch log, when the turn ends up its own
    # (agenttool.py: edit_workbook keeps the element, its identity and its versions)
    from birds.harness.workbook import agenttool

    agenttool.note_state(workspace, names, patches)
    name = path.name
    new = fresh is None or name in {Path(n).name for n in fresh}
    try:
        if staged is None:
            staged = stage_xlsx(workspace, names, patches, selection, lang)
        if isinstance(staged, WbPrep):
            return staged
        st, replay_err = (staged, "") if staged is not None else load(path, name, _patches_for(patches, name), lang)
        if replay_err:
            return _blocked(st, lang, HISTORY_ERROR[lang])
        findings = A.run(st.book, st.map, lang)
        picked = _selection_for(selection, name) if selection else None
        if picked and picked.get("soft") and not planner.points_at_selection(words):
            picked = None  # selected in the sheet, not what the request is about
        scope = planner.scope_of(st, picked) if picked else None
        more = planner.scope_more(st, picked) if scope is not None else []
        # the agent loop takes the turn only for a request typed in the chat (a turn sent from the workbook's own
        # panel, with its selection, stays the panel's: its answer is drawn on the open grid)
        to_agent = mode != "rules" and llm is not None and not selection and agent_profile(llm)
        # the agent loop already delivered a newer version of this .xlsx (« ventes-v2.xlsx »): the file on which
        # the browser's patch log replays is no longer the latest, the loop goes on from its own version
        stale = to_agent and _newer_version(workspace, name)
        planned = None if stale else planner.decide(llm if mode != "rules" else None, tok, st, words or "", findings, lang=lang, mode=mode,
                                 structured=structured, budget=budget or planner.BUDGET_S,
                                 cache_salt=cache_salt, frame=frame, history=history, selection=scope, more=more,
                                 agent=to_agent)  # fmt: skip
    except WorkbookError:
        return None
    except Exception:  # noqa: BLE001 - the workbook must never lose the turn
        log.warning("workbook prepare failed", exc_info=True)
        return None
    if stale:
        raise _hand_over("a newer version of this file was made by the agent loop", {"source": "version"})
    plan = planned.plan
    meta = {"source": planned.source, **planned.meta}
    if to_agent:
        # never a silent partial plan: what the model could not plan is not replaced by the rules' guess of an edit
        # (live 11/12/2026, three changes asked: the refused model plan fell back to rules that made none of them)
        if plan is not None and plan["intent"] == planner.AGENT:
            raise _hand_over("the planner handed over", meta)
        if planned.source == "fallback" and (meta.get("invalid") or (plan is not None and plan["intent"] == "edit")):
            raise _hand_over(str(meta.get("fallback") or "no model plan"), meta)
    if plan is None or plan["intent"] in ("none", "formula_help") or (
            plan["intent"] == "query" and not plan["query"] and not plan.get("calc")):  # fmt: skip
        # the data card (analysis.hooks) or the model alone: the analysis this same call chose, when a model chose
        if planned.source != "model":
            return Handoff(None, planned.source, {"workbook": planned.source, **planned.meta})
        obj = plan.get("analysis") if plan and plan["intent"] == "query" else {"analysis": None, "chart": "auto"}
        return Handoff(obj, "model", {"workbook": "model", **planned.meta})
    if scope is not None:
        meta["selection"] = ", ".join(a.text() for a in [*more, scope])
    if not new and scope is None and plan["intent"] == "audit" and not re.search(r"fichier|classeur|tableau|excel|feuille|formule|workbook|"
                                                               r"file|sheet|spreadsheet", (words or "").lower()):  # fmt: skip
        return None
    try:
        got = _do(st, plan, findings, words or "", lang, meta)
    except Exception:  # noqa: BLE001
        log.warning("workbook turn failed", exc_info=True)
        return None
    if got.planned.get("source") == "history":
        return got
    if to_agent and got.card.get("error") and plan["intent"] == "edit":
        # A refused operation can mutate st. The staged file still has only the user's edits.
        raise _hand_over("the patch was refused when applied: " + str(got.card["error"]), meta)
    if to_agent and (got.card.get("patch") or {}).get("applied") and got.note.endswith("]"):
        # a model that can call tools is told the work is done (live 11/12/2026, Bird 35B: after the patch was
        # applied it read the file again, ran Python and made a second workbook with make_sheet); the trained
        # note of the other models is left byte for byte
        got.note = got.note[:-1] + (" The workbook is already changed: call no tool and make no other file.]"
                                    if lang == "en" else
                                    " Le classeur est déjà modifié : n'appelle aucun outil et ne crée aucun autre "
                                    "fichier.]")  # fmt: skip
    return got


def _do(st, plan: dict, findings: list[dict], words: str, lang: str, meta: dict) -> WbPrep:
    from birds.harness.workbook.ops import PatchError, apply, needs_confirm

    intent = plan["intent"]
    if intent == "edit" and len(st.history) >= MAX_PATCHES:
        return _blocked(st, lang, HISTORY_FULL[lang])
    name = st.name
    card = base_card(st, findings, lang)
    card["intent"] = intent
    allowed: list[float] = [float(st.version), float(len(findings))]
    if intent == "edit":
        patch = plan["patch"]
        why = needs_confirm(patch, st)
        if why:
            lines = _preview_lines(st, patch, lang)
            card["patch"] = {"id": _pid(patch), "title": patch.get("title") or "", "lines": lines, "confirm": why,
                             "applied": False, "ops": patch}  # fmt: skip
            card["next"] = []
            allowed += _nums(" ".join(lines))
            return _prep(st, card, "confirm", lang, {"lines": "\n".join(f"- {x}" for x in lines),
                                                     "line": " ; ".join(lines)}, allowed, plan, meta)  # fmt: skip
        try:
            res = apply(st, patch, lang=lang)
        except PatchError as e:
            reason = e.fr if lang != "en" else str(e)
            card["error"] = reason
            card["next"] = S.next_steps(st, [], findings, lang, asked=words)
            return _prep(st, card, "refused", lang, {"why": reason}, allowed, plan, meta)
        if not res["diff"]["total"] and all(op["op"] in SAME_WITHOUT_DIFF for op in patch["ops"]):
            # nothing to do (« mets en euros » on cells already in euros): no empty version in the history
            where = ", ".join(dict.fromkeys(str(f["range"]) for f in res["facts"] if f.get("range")))[:120] or name
            card["unchanged"] = where
            allowed += _nums(where)  # « E4:E15 » named by the answer is not an invented number
            card["next"] = S.next_steps(st, [], findings, lang, asked=words)
            return _prep(st, card, "unchanged", lang, {"where": where}, allowed, plan, meta)
        left = A.run(st.book, st.map, lang)
        lines = S.lines(res["facts"], lang) or [S.title_of(res["facts"], lang)]
        stored = {**patch, "title": S.title_of(res["facts"], lang)}
        card.update(base_card(st, left, lang))
        card["intent"] = intent
        card["patch"] = {"id": _pid(stored), "title": stored["title"], "lines": lines, "applied": True,
                         "ops": stored, "diff": _slim_diff(res["diff"]), "unchecked": res["unchecked"][:20],
                         "steps": STEPS.of(res["facts"], lang)}  # fmt: skip
        # a summary written to a new sheet: the card shows it as a grid (its cells are all new, a diff would only
        # list them one by one), with its provenance; the diff keeps the cells of the sheets that already existed
        created = {f["sheet"] for f in res["facts"] if f.get("kind") == "write_query" and f.get("created")}
        if created:
            d = card["patch"]["diff"]
            kept = [c for c in d["cells"] if c["sheet"] not in created]
            d.update({"cells": kept, "total": d["total"] - (len(d["cells"]) - len(kept))})
        for op in patch["ops"]:
            if op["op"] == "write_query":
                from birds.harness.workbook.query import QueryError, chart_of, run_query

                try:
                    qres = run_query(st, op["query"], lang)
                except QueryError:
                    break
                card["query"] = {**{k: qres[k] for k in ("title", "columns", "source", "n_in", "n_out", "n_used", "kind",
                                                         "unit", "notes", "fmts")},
                                 "rows": qres["rows"][:MAX_CARD_ROWS], "cite": qres["cite"][:MAX_CARD_ROWS],
                                 "chart": chart_of(qres, lang, name), "query": op["query"], "added": True}  # fmt: skip
                for row in qres["rows"][:MAX_CARD_ROWS]:
                    allowed += [float(x) for x in row if isinstance(x, int | float) and not isinstance(x, bool)]
                break
        card["next"] = S.next_steps(st, res["facts"], left, lang, asked=words)
        allowed += _nums(" ".join(lines)) + _diff_numbers(res["diff"])
        return _prep(st, card, "edit", lang, {"lines": "\n".join(f"- {x}" for x in lines),
                                              "version": st.version}, allowed, plan, meta)  # fmt: skip
    if intent == "query" and plan.get("calc"):
        from birds.harness.analysis.cells import fmt_value
        from birds.harness.workbook import calc as C

        g = st.map.main_region()
        res = C.run(st, plan["calc"]["fn"], plan["calc"]["range"], lang, g.sheet if g else st.book.sheets[0].name)
        shown = fmt_value(res["value"], res["unit"], lang)
        card["calc"] = {**res, "text": shown}
        # the next steps stay on the same cells: two other figures, then what the audit proposes
        others = [f for f in ("sum", "mean", "max", "min", "count") if f != res["fn"]
                  and (res["numbers"] or f == "count")][:2]  # fmt: skip
        en = lang == "en"
        card["next"] = [{"label": f"{C.WORDS['en' if en else 'fr'][f]} {'of' if en else 'de'} {res['range']}",
                         "ask": f"{C.WORDS['en' if en else 'fr'][f]} {'of' if en else 'de'} {res['range']}"}
                        for f in others] + S.next_steps(st, [], findings, lang, asked=words)[:1]
        allowed += [float(res["value"]), float(res["numbers"]), float(res["cells"]), float(res["filled"])]
        allowed += _nums(res["range"] + " " + shown)
        return _prep(st, card, "calc", lang, {"label": res["label"], "range": res["range"], "value": shown,
                                              "numbers": res["numbers"], "cells": res["cells"]}, allowed, plan, meta)  # fmt: skip
    if intent == "audit":
        card["next"] = S.next_steps(st, [], findings, lang, asked=words)
        if plan.get("nofix"):
            # « corrige les erreurs ici » with nothing fixable in the selection: nothing changes, no version
            card["nofix"] = plan["nofix"]
            allowed += _nums(plan["nofix"])
            return _prep(st, card, "nofix", lang, {"where": plan["nofix"]}, allowed, plan, meta)
        if not findings:
            return _prep(st, card, "clean", lang, {}, allowed, plan, meta)
        line = A.summary_line(findings, lang)
        lines = "\n".join(f"- {f['id']} : {f['text']}" for f in findings[:20])
        allowed += _nums(line + " " + lines)
        return _prep(st, card, "audit", lang, {"line": line, "lines": lines}, allowed, plan, meta)
    if intent == "explain":
        ex = explain(st, plan["explain"]["range"], lang)
        card["explain"] = ex
        card["next"] = S.next_steps(st, [], findings, lang, asked=words)
        lines = []
        for c in ex["cells"]:
            prec = " ; ".join(f"{p['ref']} = {p['text']}" for p in c["precedents"][:8])
            lines.append(f"{c['ref']} : {c.get('formula') or c['text']} = {c['text']}" + (
                f". {'Antécédents' if lang != 'en' else 'Precedents'} : {prec}" if prec else ""))  # fmt: skip
            allowed += [v for v in [c.get("value")] + [p.get("value") for p in c["precedents"]] if isinstance(v, int | float)]
        allowed += _nums(" ".join(lines))
        return _prep(st, card, "explain", lang, {"lines": "\n".join(lines), "ref": ex["range"]}, allowed, plan, meta)
    # intent == "query"
    from birds.harness.workbook.query import QueryError, chart_of, run_query

    try:
        res = run_query(st, plan["query"], lang)
    except QueryError as e:
        card["error"] = e.fr if lang != "en" else str(e)
        return _prep(st, card, "refused", lang, {"why": card["error"]}, allowed, plan, meta)
    if plan.get("chart") and plan["chart"] != "auto":
        res["chart"] = plan["chart"]
    card["query"] = {**{k: res[k] for k in ("title", "columns", "source", "n_in", "n_out", "n_used", "kind", "unit",
                                            "notes", "fmts")},
                     "rows": res["rows"][:MAX_CARD_ROWS], "cite": res["cite"][:MAX_CARD_ROWS],
                     "chart": chart_of(res, lang, name), "query": plan["query"]}  # fmt: skip
    card["next"] = S.next_steps(st, [], findings, lang, asked=words)
    for row in res["rows"][:MAX_CARD_ROWS]:
        allowed += [float(x) for x in row if isinstance(x, int | float) and not isinstance(x, bool)]
    allowed.append(float(res["n_in"]))
    table = "\n".join(" | ".join(str(x) for x in row) for row in [res["columns"]] + res["rows"][:24])
    return _prep(st, card, "query", lang, {"source": res["source"], "n": res["n_used"], "title": res["title"],
                                           "table": table}, allowed, plan, meta, result=res)  # fmt: skip


def _prep(st, card, kind, lang, fields, allowed, plan, meta, result=None) -> WbPrep:
    lg = "en" if lang == "en" else "fr"
    fields = {"name": st.name, "version": st.version, **fields}
    note = NOTES[kind][lg].format(**fields)
    line = fields.get("line") or ""
    if kind == "edit":
        text = TEXT["edit"][lg].format(**fields) + "\n\n" + "\n".join(f"- {x}" for x in card["patch"]["lines"])
    elif kind == "explain":
        text = TEXT["explain"][lg].format(ref=fields["ref"]) + "\n\n" + "\n".join(
            f"- {x}" for x in fields["lines"].split("\n"))  # fmt: skip
    else:
        text = TEXT[kind][lg].format(**{**fields, "line": line})
    if notice := card.get("import_notice"):
        if kind == "clean":
            text = (f"Je n’ai trouvé aucune incohérence dans les valeurs importées de **{st.name}**." if lg == "fr"
                    else f"I found no inconsistencies in the values imported from **{st.name}**.")
            note = (f"\n\n[Bird a vérifié « {st.name} ». {text}]" if lg == "fr"
                    else f"\n\n[Bird checked '{st.name}'. {text}]")
        note += f"\n[{notice}]"
        if kind in ("clean", "audit", "nofix"):
            text += "\n\n" + notice
    card["text_note"] = kind
    return WbPrep(st.name, card, note, text, allowed, lg, plan, meta, True, result)


def act_event(prep) -> dict | None:
    """The ``act`` event of a turn whose patch the harness applied (« voir Bird agir »): sent on the stream as soon as
    the patch is applied, before the model writes a word, so the grid open beside the chat replays it while the answer
    streams (workbook.js, sheet-assist.js). The same patch, id and steps as the card the turn ends with: the page adopts
    it once. Built from the card (the harness's facts), never from the model's text; None for any other turn."""
    card = getattr(prep, "card", None) or {}
    p = card.get("patch") or {}
    if card.get("type") != "workbook" or not p.get("applied") or not p.get("ops"):
        return None
    diff = p.get("diff") or {}
    return {"type": "act", "kind": "workbook", "name": card.get("name"), "version": card.get("version"),
            "patch": {"id": p.get("id"), "applied": True, "title": p.get("title") or "", "ops": p["ops"],
                      "lines": p.get("lines") or [], "steps": p.get("steps") or [],
                      "diff": {"cells": (diff.get("cells") or [])[:1], "total": diff.get("total", 0),
                               "counts": diff.get("counts") or {}, "changed": diff.get("changed") or []}}}  # fmt: skip


def _pid(patch: dict) -> str:
    """Identify an edit event, even when its operations repeat an earlier edit."""
    return "p" + secrets.token_hex(10)


def _nums(text: str) -> list[float]:
    from birds.harness.analysis.verify import numbers_in

    return [float(v) for v, _ in numbers_in(text)]


def _diff_numbers(diff: dict) -> list[float]:
    out = []
    for row in diff.get("cells", [])[:200]:
        for side in ("before", "after"):
            out += _nums(row[side].get("t") or "")
    return out


def _slim_diff(diff: dict) -> dict:
    return {"cells": diff["cells"][:MAX_DIFF_ROWS], "total": diff["total"], "counts": diff.get("counts") or {},
            "changed": diff.get("changed", [])[:2000]}  # fmt: skip


def _preview_lines(st, patch: dict, lang: str) -> list[str]:
    """What a patch held for confirmation would do (« Cette modification supprime 1 ligne en double »)."""
    fr = lang != "en"
    out = []
    for op in patch["ops"]:
        if op["op"] == "dedupe":
            from birds.harness.workbook.ops import region_of

            g = region_of(st, op["region"])
            keys = op.get("keys")
            cols = [g.col(k).c for k in keys] if keys else [ci.c for ci in g.columns if not ci.formulas]
            s = st.book.sheet(g.sheet)
            seen, n = set(), 0
            for r in range(g.r0, g.r1 + 1):
                k = tuple(A._norm(s.cells.get((r, c))) for c in cols)
                n += k in seen
                seen.add(k)
            out.append(f"Cette modification supprime {n} ligne{'s' if n > 1 else ''} en double dans {g.id}." if fr else
                       f"This change removes {n} duplicate row{'s' if n > 1 else ''} in {g.id}.")  # fmt: skip
        elif op["op"] in ("delete_rows", "delete_cols"):
            what = ("ligne" if op["op"] == "delete_rows" else "colonne") if fr else (
                "row" if op["op"] == "delete_rows" else "column")  # fmt: skip
            n = int(op.get("count") or 1)
            out.append(f"Cette modification supprime {n} {what}{'s' if n > 1 else ''} ({op.get('at')})." if fr else
                       f"This change deletes {n} {what}{'s' if n > 1 else ''} ({op.get('at')}).")  # fmt: skip
        elif op["op"] == "delete_sheet":
            out.append(f"Cette modification supprime la feuille « {op.get('name')} »." if fr else
                       f"This change deletes the sheet '{op.get('name')}'.")  # fmt: skip
        elif op["op"] in ("set_values", "clear"):
            out.append(f"Cette modification remplace des cellules remplies de {op.get('range')}." if fr else
                       f"This change overwrites filled cells of {op.get('range')}.")  # fmt: skip
    return out or ([("Appliquer cette modification ?" if fr else "Apply this change?")])


# ---------------------------------------------------------------- the card


def import_info(st, lang: str) -> dict:
    if getattr(st, "source_format", None) != "xls":
        return {}
    from .legacy import NOTICE

    return {"source_format": "xls", "import_notice": NOTICE[lang]}


def base_card(st, findings: list[dict], lang: str) -> dict:
    """The workbook card's common part: name, stats, sheets, audit line and items, preservation, versions."""
    book = st.book
    inv = st.inventory or {}
    lost = predicted_losses(inv)
    regions = st.map.all_regions()
    main = st.map.main_region()
    return {
        "type": "workbook", **import_info(st, lang),
        "id": "wb-" + hashlib.sha256(f"{st.name}|{st.version}|{len(st.history)}".encode()).hexdigest()[:10],
        "name": st.name, "lang": lang, "kind": st.kind, "version": st.version,
        "stats": {"sheets": len(book.sheets), "tables": len(book.tables), "formulas": book.formula_count(),
                  "rows": main.n if main else 0},
        "sheets": [{"name": s.name, "rows": s.max_row, "cols": s.max_col, "hidden": s.hidden} for s in book.sheets],
        "regions": [{"id": g.id, "sheet": g.sheet, "table": g.table, "n": g.n} for g in regions[:12]],
        "audit": {"line": A.summary_line(findings, lang), "fixable": sum(1 for f in findings if f["fixable"] and
                                                                            f["code"] != "DUP"),
                  "items": [{"id": f["id"], "code": f["code"], "range": f["range"], "text": f["text"],
                             "fixable": f["fixable"]} for f in findings[:30]]},
        "preservation": {"lost": lost, "macros": bool(inv.get("macros")), "signed": bool(inv.get("macro_signature")),
                         "pivots": inv.get("pivots", 0), "links": inv.get("external_links", 0)},
        "versions": [{"n": 1, "title": "Fichier d'origine" if lang != "en" else "Original file"}] + [
            {"n": h["version"], "title": S.title_of(h["facts"], lang)} for h in st.history],
        "unchecked": len(book.engine.unchecked),
    }  # fmt: skip


def explain(st, rng: str, lang: str = "fr") -> dict:
    """The formulas of a range (at most 6 cells) in the reader's language, their values and their precedents."""
    from birds.harness.workbook.ops import resolve
    from birds.harness.workbook.refs import Area

    a = resolve(st, rng)
    book = st.book
    cells = []
    for r, c in list(a.cells())[:6]:
        raw = book.raw(a.sheet, r, c)
        v = book.value(a.sheet, r, c)
        item = {"ref": f"{quote_sheet(a.sheet)}!{cell_name(r, c)}", "text": book.display(a.sheet, r, c, lang),
                "value": v if isinstance(v, int | float) and not isinstance(v, bool) else None, "precedents": [],
                "functions": []}  # fmt: skip
        if isinstance(raw, str) and raw.startswith("="):
            item["formula"] = F.to_display(raw, lang)
            item["formula_en"] = F.to_display(raw, "en")
            try:
                item["functions"] = sorted(F.functions_in(F.parse(raw)))
            except F.FormulaError:
                pass
            item["unchecked"] = (a.sheet, r, c) in book.engine.unchecked
            item["error"] = isinstance(v, V.XLError)
            for sh, r0, c0, r1, c1 in F.references(raw, a.sheet)[:6]:
                if not book.has_sheet(sh):
                    item["precedents"].append({"ref": f"{sh}!?", "text": "#REF!", "value": None})
                    continue
                mr, mc = book.bounds(sh)
                area = Area(sh, r0, c0, min(r1, mr), min(c1, mc))
                if area.size > 8:
                    item["precedents"].append({"ref": area.text(), "text": f"{area.size} cellules" if lang != "en"
                                               else f"{area.size} cells", "value": None})  # fmt: skip
                    continue
                for rr, cc in area.cells():
                    pv = book.value(book.sheet_name(sh), rr, cc)
                    item["precedents"].append({
                        "ref": (f"{quote_sheet(sh)}!" if sh.lower() != a.sheet.lower() else "") + cell_name(rr, cc),
                        "text": book.display(book.sheet_name(sh), rr, cc, lang),
                        "value": pv if isinstance(pv, int | float) and not isinstance(pv, bool) else None})  # fmt: skip
        cells.append(item)
    return {"range": a.text(), "cells": cells}


# ---------------------------------------------------------------- finish


def finish(run, prep: WbPrep, request: str = "") -> None:
    from birds.harness.analysis.verify import check_numbers

    answer = str(getattr(run, "answer", "") or "")
    bad = check_numbers(answer, prep.allowed, request) if answer else []
    if prep.planned.get("source") == "history" or bad or not answer.strip():
        run.answer = prep.text
        run.report = {**(getattr(run, "report", None) or {}), "workbook_check": {"replaced": True,
                                                                                "unverified": bad[:10]}}  # fmt: skip
    else:
        run.report = {**(getattr(run, "report", None) or {}), "workbook_check": {"ok": True}}


def strip_note(text: str) -> str:
    cut = min((i for i in (text.find(m) for m in MARKERS) if i >= 0), default=-1)
    return text if cut < 0 else text[:cut]


__all__ = ["MARKERS", "Handoff", "WbPrep", "act_event", "handles", "base_card", "explain", "finish", "load", "prepare", "strip_note"]
