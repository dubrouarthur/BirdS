"""One private, bounded Qwen Code invocation for a Bird project. Only the server constructs this capability."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import time
from contextlib import contextmanager
from dataclasses import replace
from types import SimpleNamespace

from birds import workshop
from birds.canvas.gitrepo import GitError
from birds.engine import extras, modes, session, skills, voice
from birds.envs import public_web, route
from birds.harness import compaction, guard, runner
from birds.harness.tools import scope
from birds.web import atelier_plan, atelier_sources, workspace_access
from birds.workshop import engine, relay, relay_gate, store
from birds.workshop.policy import packages_match, project_policy
from birds.workshop.workspace import Workspace, WorkspaceError, manager_connect

ORIGIN = "https://www.askbird.io"
ENVIRONMENT = "7c63619a-f7e4-4c9e-8883-63dd4fafd923"

# Only these coarse categories may leave the process. A CLI tool can have a user-defined name.
_TOOL_FAMILIES = {
    "run_shell_command": "shell",
    "write_file": "file_write", "edit": "file_write",
    "read_file": "file_read", "read_many_files": "file_read",
    "glob": "file_search", "grep_search": "file_search", "list_directory": "file_search",
    "web_search": "web", "read_page": "web", "check_page": "browser",
    "todo_write": "plan", "task_stop": "task",
}


class _Checks:
    """Track unresolved tool failures privately. The CLI can exit successfully after failed actions."""

    def __init__(self):
        self.pending = {}
        self.failures = {}
        self._keys = {}
        self._plans = {}
        self._foreground = {}
        self._revision = 0
        self._suite_issues = {}
        self._shell_edits = set()
        self.flow = []  # Turn-local only; consumed on the final snapshot.
        self._ambiguous = []  # One boolean per flow. No additional copy of typed inputs.
        self.failed_pages = set()  # Generic checks have no flow. Never include these paths in a receipt.
        self._open_checks = 0
        self.preview_repair = ""
        self.ran_command = False
        self.ran_tests = False
        self.recovered = False
        self.wrote = False

    @property
    def empty_suite(self):
        return any(reason == "empty" for _, reason in self._suite_issues.values())

    @property
    def unresolved_suite(self):
        return bool(self._suite_issues)

    def suite_notice(self, lang):
        from birds.canvas import work_evidence

        reasons = {reason for _, reason in self._suite_issues.values()}
        notes = []
        if "empty" in reasons:
            notes.append("Au moins une commande de test n’a exécuté aucun test." if lang != "en" else
                         "At least one test command ran no tests.")
        for reason in ("skipped", "conflict"):
            if reason in reasons:
                label = "Tests à vérifier" if lang != "en" else "Tests to verify"
                detail = work_evidence.suite_notice({"suite_issue": reason}, "en" if lang == "en" else "fr")
                notes.append(f"{label} — {detail}.")
        return " ".join(notes)

    @staticmethod
    def _key(event, *, complete=False):
        tool, args = event["tool"], dict(event.get("arguments") or {})
        if tool == "run_shell_command":
            args.pop("description", None)
            if not args.get("command"):
                return tool, event["index"]
            # Qwen Code 0.29.9 uses timeout (milliseconds) only to bound a foreground wait.
            # After a fix the same test can finish under a different budget. Preserve the command,
            # directory and all other execution options. A background launch cannot prove completion.
            if args.get("is_background", False) is False:
                from birds.workshop.agent_tools import TIMEOUT_MS_MAX

                args.pop("is_background", None)
                timeout = args.get("timeout")
                if type(timeout) is int and 1 <= timeout <= TIMEOUT_MS_MAX:
                    args.pop("timeout")
        if tool == "write_file" and args.get("file_path"):
            # A full replacement can fix the previous write with different content.
            args = {"file_path": args["file_path"]}
        raw = json.dumps(args, sort_keys=True, ensure_ascii=False)
        if not args or (not complete and "…" in raw):  # a display-only excerpt cannot prove an exact retry
            return tool, event["index"]
        return tool, hashlib.sha256(raw.encode("utf-8", "surrogatepass")).digest()

    def record_start(self, index, tool, args):
        # The display mapper clips lists at 80 entries. Count the full snapshot, never keep its text.
        if tool == "todo_write":
            self._plans[index] = atelier_plan.Progress.from_args(args)
        self._keys[index] = self._key({"index": index, "tool": tool, "arguments": args}, complete=True)

    def _remember_flow(self, args, info):
        from birds.workshop import preview_stdio

        try:
            entry = preview_stdio._path(args.get("entry", "index.html"), (".html", ".htm"))
            checks = preview_stdio.flow_checks(args["flow"])
        except ValueError:
            return  # An invalid follow-up cannot erase an earlier check.
        action = checks[1]
        ambiguous = info.get("inconclusive_control") is True and preview_stdio._earlier_step_only(action)
        item = entry, checks
        if item in self.flow:
            i = self.flow.index(item)
            self._ambiguous[i] &= ambiguous  # A measured failure always retains its original assertion.
            return
        if len(self.flow) >= preview_stdio.MAX_CALLS:
            return
        if action["expect"].get("text"):
            # A change in the opening screen cannot prove a second action. Accept
            # a more specific result for the very same steps, then replay it on Git.
            for i in reversed(range(len(self.flow))):
                page, previous = self.flow[i]
                if self._ambiguous[i] and page == entry and previous[1]["steps"] == action["steps"]:
                    del self.flow[i], self._ambiguous[i]
        self.flow.append(item)  # flow_checks copies the steps and rebuilds the assertion.
        self._ambiguous.append(ambiguous)

    def observe(self, event):
        i, tool, status = event["index"], event["tool"], event["status"]
        if status == "running":
            key = self._keys.pop(i, None) or self._key(event)
            self.pending[i] = key, self.failures.get(key)
            if tool == "run_shell_command":
                changes, runs, tests = _shell_effect(event.get("arguments") or {})
                if changes:
                    self._shell_edits.add(i)
                if runs or tests:
                    self._foreground[i] = runs, tests, self._revision, self._suite_issues.get(key)
            return
        key, prior = self.pending.pop(i, ((tool, i), None))
        work = (event.get("info") or {}).get("work") or {}
        runs, tests, revision, prior_issue = self._foreground.pop(i, (False, None, None, None))
        current = revision == self._revision and not event.get("code")
        can_verify = (runs and current and type(work.get("exit")) is int and work["exit"] == 0
                      and work.get("ok", True) is True)
        changes = tool in engine.WRITE_TOOLS or i in self._shell_edits
        self._shell_edits.discard(i)
        if status == "error":
            self.failures[key] = i, event.get("code"), work.get("exit")
        elif status == "done":
            if tool == "check_page":
                args = event.get("arguments") or {}
                count = (event.get("info") or {}).get("open_checks")
                if type(count) is int and 0 <= count <= 32:
                    if count:
                        self.preview_repair = "pending"
                        if count > self._open_checks and "flow" not in args:
                            from birds.workshop import preview_stdio

                            try:
                                entry = preview_stdio._path(args.get("entry", "index.html"), (".html", ".htm"))
                            except ValueError:
                                entry = ""  # An unknown target cannot be replaced with the homepage.
                            self.failed_pages.add(entry)
                    elif self.preview_repair:
                        # A draft retry does not cover later edits or the final Git merge.
                        self.preview_repair = "rechecked"
                    self._open_checks = count
                if "flow" in args:
                    self._remember_flow(args, event.get("info") or {})
            if changes:
                # Results already in flight cannot attest to a subsequent edit.
                self.wrote |= tool in engine.WRITE_TOOLS
                self.ran_command = False
                self.ran_tests = False
                self._revision += 1
            if can_verify and tests:
                # Suite identity includes the working directory. Running a different suite or completing
                # one already in flight cannot undo an empty discovery, even after an intervening edit.
                empty = work["empty_suite"] if "empty_suite" in work else engine.empty_suite(event.get("preview") or "")
                reason = work.get("suite_issue")
                if empty or reason in ("skipped", "conflict"):
                    # Match both the suite and its generation. A different or already-running pass
                    # cannot settle a new problem in this directory.
                    self._suite_issues[key] = i, reason if reason in ("skipped", "conflict") else "empty"
                    can_verify = self.ran_tests = self.ran_command = False
                elif prior_issue is not None and self._suite_issues.get(key) == prior_issue:
                    del self._suite_issues[key]
            elif tests and revision == self._revision:
                # A masked retry cannot borrow an earlier successful suite's exit status.
                self.ran_tests = self.ran_command = False
            self.ran_command |= can_verify
            self.ran_tests |= can_verify and tests is True
            # A success already in flight at the time of failure is not a retry.
            # A bare legacy "done" can acknowledge a retry, but is never evidence of tests passing.
            retry = tests is None or can_verify or (runs and current and "info" not in event)
            if prior and retry and self.failures.get(key) == prior and key not in self._suite_issues:
                del self.failures[key]
                self.recovered = True
        if i in self._plans:
            progress = self._plans.pop(i)
            return progress if atelier_plan.Progress.accepted(event) else None
        return atelier_plan.Progress.from_step(event)

    def incident(self, denied=0):
        """One bounded summary per turn, never individual tools, arguments, hashes, codes or paths."""
        denied = min(999, max(0, denied)) if type(denied) is int else 0
        if not (self.failures or self.pending or denied):
            return {}
        # Report one representative cause. A confirmed failure takes precedence over a missing result.
        family, cause = "unknown", "denied"
        if self.failures:
            (tool, _), (_, code, exit_code) = max(self.failures.items(), key=lambda item: item[1][0])
            family = _TOOL_FAMILIES.get(tool, "other")
            if code == "timeout":
                cause = "timeout"
            elif code == "cancelled":
                cause = "cancelled"
            elif family == "shell" and type(exit_code) is int and exit_code:
                cause = "nonzero_exit"
            else:
                cause = "failed"
        elif self.pending:
            (tool, _), _ = self.pending[max(self.pending)]
            family, cause = _TOOL_FAMILIES.get(tool, "other"), "missing_result"
        return {"tool_family": family, "tool_cause": cause, "tool_failures": min(999, len(self.failures)),
                "tool_pending": min(999, len(self.pending)), "tool_denied": denied}

    def notice(self, lang, denied=False):
        fr = lang != "en"
        lines = []
        shell = [v for (tool, _), v in self.failures.items() if tool == "run_shell_command"]
        if shell:
            _, code, number = shell[-1]
            if code == "timeout":
                lines.append("Une commande a dépassé le délai prévu." if fr else "A command timed out.")
            elif code == "cancelled":
                lines.append("Une commande a été annulée." if fr else "A command was cancelled.")
            elif type(number) is int and number:
                lines.append(f"Une commande a échoué avec le code {number}." if fr else
                             f"A command failed with exit code {number}.")
            else:
                lines.append("Une commande a échoué." if fr else "A command failed.")
        files = sum(tool in engine.WRITE_TOOLS for tool, _ in self.failures)
        if files:
            lines.append("Une modification de fichier a échoué." if fr else "A file change failed.")
        plans = sum(tool == "todo_write" for tool, _ in self.failures)
        if plans:
            lines.append("Le plan n’a pas pu être mis à jour." if fr else "The plan could not be updated.")
        if len(self.failures) > len(shell) + files + plans:
            lines.append("Une action de l’Atelier a échoué." if fr else "A workspace action failed.")
        if self.pending:
            lines.append("Le résultat d’une action reste inconnu." if fr else "An action returned no result.")
        if denied:
            lines.append("Une action n’a pas été autorisée." if fr else "An action was not authorized.")
        if self.unresolved_suite:
            lines.append(self.suite_notice(lang))
        if self.recovered and not lines:
            lines.append("Les étapes en échec ont réussi après un nouvel essai." if fr else
                         "Previously failed steps succeeded on retry.")
        return " ".join(lines)


_QUOTED = re.compile(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"")
_INFO = re.compile(
    r"(?:echo|printf|pwd|ls|cat|true|cd|whoami|which|head|tail|wc|find|tree|grep|rg|"
    r"git\s+(?:status|log|branch|show|rev-parse)|\S+\s+(?:--version|--help|-V)|"
    r"(?:npm|pnpm|yarn)\s+(?:ls|list)|(?:python[\d.]*\s+-m\s+)?pip3?\s+(?:list|freeze|show))(?=[\s<>]|$)")
_WRITES = re.compile(
    r"(?:cp|mv|rm|tee|touch|install|sed\s+(?:-i\S*|--in-place\S*)|git\s+(?:restore|checkout|reset)|"
    r"(?:npm|pnpm|yarn)\s+(?:install|add|ci|i)|(?:python[\d.]*\s+-m\s+)?pip3?\s+install)(?=\s|$)")
_NO_TEST = re.compile(
    r"(?:^|\s)(?:--(?:version|help|collect-?only|co|fixtures|markers|setup-plan|showConfig|listTests|list|"
    r"dry-run|no-run|if-present)|-[hV])(?=\s|$)|"
    r"^(?:[\w./-]+/)?(?:node\s+(?:--check|-c|-v)|python[\d.]*\s+(?:-[BIq]+\s+)*-m\s+(?:py_compile|compileall)|"
    r"(?:(?:npx|pnpm\s+exec|yarn)\s+)?(?:tsc|eslint|vitest\s+list)|"
    r"(?:npm|pnpm|yarn)\s+(?:run\s+)?(?:build|lint|typecheck))(?=\s|$)")
_UNIT = re.compile(
    r"^(?:(?:[\w./-]+/)?(?:"
    r"python[\d.]*\s+(?:-[BIq]+\s+)*-m\s+(?:pytest|unittest)|pytest|"
    r"node\s+--test|(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?test(?::unit)?|"
    r"(?:(?:npx|pnpm\s+exec|yarn)\s+)?(?:jest|vitest|mocha)|"
    r"(?:go|cargo|dotnet|deno)\s+test)|"
    r"(?:(?:bash|sh|python[\d.]*|node)\s+)?(?:[\w.-]+/)*(?:run[_-]?)?tests?(?:_\w+)?\.(?:sh|py|[cm]?js)"
    r")(?=\s|$)")


def _shell_effect(args):
    """Recognize common writes and informational commands, not arbitrary scripts or test coverage.

    Only the final command can supply a successful exit. Never use these hints for permissions.
    """
    command = args.get("command")
    if not isinstance(command, str) or len(command) > engine.ARG_MAX:
        return False, False, False  # a clipped command cannot attest to its final exit
    edits, runs, attempted = False, False, False
    # Exclude data (including here-document bodies) and descriptor duplication
    # before considering separators. An output file is not a test result.
    line = re.sub(r"\d?>&\d+", " ", _QUOTED.sub("arg", command.strip().rstrip(";")))
    if "<<" in line:
        line = line.partition("<<")[0]
    for part in re.split(r"[;&|\n]+", line):
        part = part.strip()
        info = _INFO.match(part)
        writes = _WRITES.match(part)
        if writes or (info and ">" in part):
            edits = True
        runs = bool(part and not (writes or info or _NO_TEST.search(part)))
        attempted |= runs and bool(_UNIT.match(part))
    # A fallback may never have executed. A pipeline or independent commands may also hide a
    # failing test behind a later success. Keep ordinary "cd app && npm test" chains.
    masked = re.search(r"[;|\n]|(?<!&)&(?!&)", line)
    foreground = runs and not masked and args.get("is_background", False) is False
    return edits, foreground, bool(_UNIT.match(part)) if foreground else attempted


# Remove unsupported stock verdicts, preserving explanations, suggestions and code.
_DONE = re.compile(
    r"^(?:terminé|fini|c[’']est fait|tout (?:fonctionne|est prêt)|done|completed|all done|everything works|"
    r"(?P<unit>(?:(?:tous )?les |all )?(?P<count>[1-9]\d{0,5})(?:/(?P=count))? (?:unit )?tests(?: unitaires)? "
    r"(?:passent|ont réussi|sont passés|pass(?:ed)?|are passing)|"
    r"(?:(?:tous )?les )?tests unitaires (?:passent|ont réussi|sont passés|réussis|passés)|"
    r"(?:all )?unit tests (?:pass(?:ed)?|are passing))|"
    r"(?P<tests>(?:tous )?les tests (?:passent|ont réussi|sont passés)|tests (?:réussis|passés)|"
    r"(?:all )?tests (?:pass(?:ed)?|are passing))|"
    r"(?P<checks>tout est passé|everything passed|(?:all )?checks (?:pass(?:ed)?|are passing)))"
    r"(?:\s*[*!.✅]+\s*|$)", re.I)
_SAVED = re.compile(
    r"^(?:j[’']ai (?:ajouté|modifié|corrigé|enregistré|créé|mis à jour)|"
    r"(?:le |les )?fichiers? (?:(?:a|ont) été |est |sont )?(?:enregistré|modifié)s?|"
    r"i(?:[’']ve| have)? (?:added|changed|updated|saved|created|fixed|committed)|"
    r"(?:the )?files? (?:was |were |has been |have been )?saved)\b", re.I)


# A browser rendering and a completed user journey are distinct. Remove unqualified
# outcome claims sentence by sentence, leaving edit details, caveats and code intact.
_PAGE_CLAIM = re.compile(
    r"^(?:(?:j[’']ai |nous avons |i(?:[’']ve| have)? |we(?:[’']ve| have)? )?"
    r"(?:(?:enfin|bien|maintenant|désormais|now|finally)\s+)*"
    r"(?:corrigé|vérifié|réparé|résolu|validé|fixed|verified|repaired|resolved|confirmed|checked)\b|"
    r"(?:(?:la|the) )?page (?:vérifiée|validée|verified|checked)(?=\s*(?:[.!*✅]|$))|"
    r"(?:[^.!?\x60«»“”\"]{1,110}?\s)?"
    r"(?:(?:est|sont|a été|ont été|c[’']est)\s+(?:(?:bien|désormais|maintenant|enfin|entièrement)\s+)*"
    r"(?:corrigé|réparé|vérifié|résolu|réglé|validé|fonctionnel|opérationnel|prêt)e?s?|"
    r"(?:is|are|has been|have been|was|were|(?:it|game)[’']s)\s+(?:(?:now|fully|successfully|finally)\s+)*"
    r"(?:fixed|repaired|resolved|verified|confirmed|working|functional|ready)|"
    r"(?:fonctionne(?:nt)?|marche(?:nt)?|works?)(?:\s+(?:correctement|maintenant|désormais|bien|"
    r"à nouveau|parfaitement|comme prévu|properly|now|again|correctly|perfectly|as expected))*"
    r"(?=\s*(?:[.!*✅]|$)))\b)", re.I)
_UNCERTAIN = re.compile(
    r"(?:\b(?:si|whether|if|unless|cannot|can[’']t|not sure|not confirmed|not verified)\b|"
    r"\b(?:ne (?:peux|peut|puisse|sais) pas|à vérifier|sans (?:confirmer|vérifier))\b)", re.I)
_AFTER_ACTION = re.compile(
    r"(?=.*\b(?:captures?|screenshots?)\b)(?=.*\b(?:après (?:le |un )?clic|after (?:the |a )?click(?:ing)?))", re.I)
_SENTENCES = re.compile(r"(?:(?<=[.!?])|(?<=[.!?]\*\*)|(?<=[.!?]__))(?=[ \t])")
_QUALIFIER = re.compile(r"(?:\b(?:mais|but)|[:;—–])\s+", re.I)


def _claims_page_result(part):
    text = part.lstrip(" #\t*✅-").replace("**", "").replace("__", "").rstrip()
    if not text or text[0] in '\x60«“">' or text.endswith("?") or _UNCERTAIN.search(text):
        return False
    return bool(_PAGE_CLAIM.match(text) or _AFTER_ACTION.match(text))


def _review_outcome(part):
    # Keep a concrete explanation or limitation attached to a verdict, even
    # when the turn saved nothing and the leading edit itself is unsupported.
    if part.lstrip().startswith(("`", "«", "“", '"', ">")):
        return part
    if split := _QUALIFIER.search(part):
        before, after = part[:split.start()].rstrip(" ,"), part[split.end():]
        if before.count("`") % 2 == 0:
            if _claims_page_result(before):
                return "" if _claims_page_result(after) else (" " + after[:1].upper() + after[1:])
            if before and not _UNCERTAIN.search(before) and _claims_page_result(after):
                return before + "."
    return "" if _claims_page_result(part) else part


def _without_verdict(text, *, unsaved, only_unverified=False, page_checked=False, command_checked=False,
                     unconfirmed_page=False):
    def unsupported(hit):
        return hit["unit"] or (not command_checked and (hit["tests"] or (hit["checks"] and not page_checked)))

    kept, fenced = [], False
    unverified = False
    result_list = False
    for line in text.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
        elif not fenced:
            # A terminal calculation is not evidence that the displayed controls worked.
            # Keep expected values and caveats, without a success heading or checkmarks.
            if unconfirmed_page:
                label = line.strip(" #*✅_✓✔:").casefold()
                if label in ("testé", "testée", "tests réussis", "vérifié", "tested", "verified", "tests passed"):
                    unverified = result_list = True
                    continue
                if result_list and re.match(r"^\s*(?:[-*+] |\d+[.)] )", line):
                    line = re.sub(r"\s*(?:✅|✓|✔)\ufe0f?\s*$", "", line)
                elif line.strip():
                    result_list = False
            body = line.lstrip(" #*✅-")
            # A denied edit may be followed by another stock verdict on the same line.
            while body:
                if hit := _DONE.match(body):
                    if unsupported(hit):
                        unverified = True
                    line = body = body[hit.end():]
                elif unsaved and _SAVED.match(body):
                    parts = _SENTENCES.split(body, maxsplit=1)
                    if unconfirmed_page and _review_outcome(parts[0]) != parts[0]:
                        break  # preserve any qualification in the sentence pass below
                    line = body = parts[1].lstrip() if len(parts) > 1 else ""
                else:
                    break
            # Keep the explanation before a standalone verdict. Don't parse quoted
            # snippets, inline code or a qualified statement such as "tests passed before the edit".
            parts = _SENTENCES.split(line)
            inline = ""
            for i, part in enumerate(parts):
                if unconfirmed_page and not inline:
                    parts[i] = _review_outcome(part)
                if i and not inline:
                    claim = _DONE.fullmatch(part.lstrip(" \t*✅"))
                    if claim and unsupported(claim):
                        unverified = True
                        parts[i] = ""
                for ticks in re.findall("`+", part):
                    if not inline or ticks == inline:
                        inline = "" if inline else ticks
            line = "".join(parts)
        kept.append(line)
    if only_unverified and not unverified:
        return text
    return "\n".join(kept).strip()


def _page_evidence(page, lang, *, visual=False):
    """Keep the saved revision's measurements separate from the outcome of an interaction."""
    fr = lang != "en"
    card = page.get("card") or {}
    acc = page.get("accept") or {}
    kind = page.get("interaction_kind")
    total = acc.get("total") or 0
    ran = acc.get("status") == "ran" and total > 0
    needs_flow = page.get("interactive") or kind or acc
    flow_missing = needs_flow and (not ran or acc.get("passed") != total or acc.get("skipped"))
    widths = card.get("widths") or ()
    absent = [w for w in (360, 1280) if w not in widths]
    incomplete = bool(not page.get("checked") or not page.get("ok") or page.get("problems")
                      or flow_missing or card.get("timed_out") or absent)
    if incomplete:
        page["ok"] = False
        if page.get("checked") and card:
            card["status"] = "issues"
    if page.get("checked") and (incomplete or needs_flow or visual):
        sizes = [f"{w} px" for w in (360, 1280) if w in widths]
        lines = []
        if sizes:
            lines.append("Mesures du navigateur à " + " et ".join(sizes) + "." if fr else
                         "Browser measurements at " + " and ".join(sizes) + ".")
        if card.get("timed_out"):
            lines.append("Le délai du contrôle a expiré." if fr else "The browser check timed out.")
        if len(absent) == 1:
            lines.append(f"Aucune mesure à {absent[0]} px." if fr else f"No measurement at {absent[0]} px.")
        if page.get("control") == "effect":
            lines.append("Après le démarrage, une touche fléchée a produit un changement distinct dans la scène."
                         if fr else "After launch, an arrow key produced a distinct change in the scene.")
        elif page.get("control"):
            lines.append("Le menu a disparu. L’effet de la touche en jeu reste à confirmer." if fr else
                         "The menu closed. The effect of the in-game key remains unconfirmed.")
        elif kind == "start" and ran:
            lines.append("Le contrôle de démarrage cherche uniquement à voir si le menu disparaît." if fr else
                         "The startup check only tests whether the menu disappears.")
        elif kind == "add" and ran:
            lines.append("Le contrôle porte sur l’ajout d’une tâche, sans tester sa conservation après rechargement."
                         if fr else "The check covers adding a task, without testing persistence after a reload.")
        elif kind == "change" and ran:
            lines.append("Le scénario recherche un changement visuel, sans valider le résultat attendu." if fr else
                         "The scenario checks for a visual change without validating the expected outcome.")
        if ran and (card.get("previews") or card.get("looked")):
            if "1280-after" in (card.get("looked") or ()):
                lines.append("Bird a examiné la vue après interaction à 1 280 px." if fr else
                             "Bird reviewed the view after the interaction at 1,280 px.")
            elif any(p.get("phase") == "after" for p in card.get("previews") or () if isinstance(p, dict)):
                lines.append("La capture après interaction à 1 280 px est disponible, sans examen visuel par Bird."
                             if fr else "The 1,280 px post-action screenshot is available. Bird did not review it.")
            else:
                lines.append("Les captures précèdent l’action." if fr else "Screenshots are from before the action.")
        if visual and not card.get("looked"):
            lines.append("Bird n’a pas examiné les captures de cette version." if fr else
                         "Bird did not review screenshots of this revision.")
        page["coverage"] = " ".join(lines) or ("Contrôle incomplet." if fr else "Incomplete check.")
    return incomplete, kind in ("start", "change", "add") or (visual and not card.get("looked"))


def record_usage(run, usage):
    """Keep both the turn history and the chat meter in sync with the relay."""
    if not usage:
        return
    from .backends import _auxiliary_usage

    counts = _auxiliary_usage({"prompt_tokens": usage.get("prompt"), "completion_tokens": usage.get("completion"),
                               "cached_tokens": usage.get("cached")})
    if counts["prompt_tokens"] is None or counts["completion_tokens"] is None:
        run.report["tokens_exact"] = False
    run.usage = [counts]
    run.report.update({k: v or 0 for k, v in counts.items()})


def _resources(request, uid):
    """Consult only the server's signed-in account offer. Never read a plan from the chat payload."""
    if os.getenv("BIRD_ATELIER_MAX") != "1" or not uid:
        return None
    resolve = getattr(request.app.state, "cloud_offer", None)
    if not callable(resolve):
        return None
    try:
        offer = resolve(request)
    except Exception:  # noqa: BLE001 - a failed entitlement lookup grants no extra resources
        return None
    if not isinstance(offer, dict) or offer.get("uid") != uid or offer.get("plan_id") != "max":
        return None
    remaining = offer.get("remaining_micros")
    if type(remaining) is int and remaining > 0:
        return workshop.lifecycle.Resources.MAX
    return None


def manager_for(settings, *, resources=None):
    manager = workshop.build(settings, resources=resources) if resources is not None else workshop.build(settings)
    if manager is not None:
        manager.runner_env = {**manager.runner_env, "RUNNER_BIRD_RELAY": "1"}
    return manager


def manager_for_grant(settings, grant, *, resources=None):
    """Apply the same account cap to projects, Office and the Microsoft 365 add-in."""
    manager = manager_for(settings, resources=resources) if resources is not None else manager_for(settings)
    if manager is not None and grant.limit is not None:
        # Per-request manager, shared database. The atomic fleet cap remains independent.
        manager.cap = min(grant.limit, getattr(manager, "fleet_cap", grant.limit))
    return manager


def project_key(secret, token, *, packages=True):
    # A VM's package gate is immutable. A distinct signing domain lets a previous
    # task finish under its original lease, rather than force-destroying it.
    domain = "code-project:" if packages else "code-project-no-packages:"
    return hmac.new(secret, (domain + token).encode(), hashlib.sha256).hexdigest()[:24]


def runner_issue(health):
    """Same requirements in the read-only Session panel and immediately before launching a task."""
    if not isinstance(health, dict) or health.get("ready") is not True or health.get("ok") is not True:
        return "not_ready"
    if health.get("network") != "isolated" or health.get("sessions") != "separated":
        return "isolation"
    if not isinstance(health.get("background"), dict) or not health["background"]:
        return "background"
    if health.get("bird_relay") != relay_gate.VERSION:
        return "relay_version"
    return ""


def services(state):
    """Local configuration only. No model request or sandbox launch on a panel read."""
    get_relay = getattr(state, "engine_relay", None)
    gateway = get_relay() if get_relay else None
    db = (getattr(state, "engine", None) or {}).get("store")
    if not gateway or not gateway.health().get("upstream"):
        return gateway, db, "no_relay"
    # A configured relay does not prove that inference is available. Reuse
    # the selector's fresh evidence without waking a GPU on a panel read.
    hosted = getattr(state, "hosted", None)
    status = getattr(hosted, "status", {}).get(gateway.cfg.profile)
    if status and status.value == "down" and status.clock() - status.at < status.ttl:
        return gateway, db, "no_relay"
    return gateway, db, "no_store" if db is None else ""


def _trace(stage, outcome, reason, *, ms=0, steps=0, commits=0, checks=None, denied=0):
    # Never include account, project, prompt, output, address or exception text.
    try:
        incident = checks.incident(denied) if checks is not None else {}
        if checks is not None and checks.preview_repair:
            incident["preview_repair"] = checks.preview_repair
        print(json.dumps({"event": "atelier_turn", "stage": stage, "outcome": outcome, "reason": reason,
                          "ms": ms, "steps": steps, "commits": commits, **incident}), flush=True)
    except OSError:
        pass


def allowed(*, admin):
    """Same deployment and rollout checks for chat and the Microsoft 365 pane."""
    return (engine.enabled(owner=admin) and route.allowed("BIRD_ATELIER", owner=admin)
            and os.getenv("BIRD_ATELIER_RAILWAY_ENVIRONMENT") == ENVIRONMENT)


def project_tools_supported(request, model_key, uid):
    """A hosted provider may drive project tools without ever entering the fixed-model CLI relay."""
    from . import catalogue_backend, cloud_usage, models_web

    state = request.app.state
    if not uid or not isinstance(model_key, str) or getattr(state, "bird_local", None) is not None:
        return False
    built_in = model_key in (models_web.FACTORY, "bird-35b", "bird-35b-fast")
    if not built_in and not model_key.startswith("ext-"):
        return False
    resolve = getattr(state, "monthly_offer", None)
    offer = resolve(request) if callable(resolve) else None
    if not cloud_usage.monthly_rate(offer, uid, model_key) or not offer.get("remaining_micros"):
        return False
    if built_in:
        hosted = getattr(state, "hosted", None)
        return bool(hosted and hosted.on(model_key) and hosted.backend(model_key) is not None)
    return catalogue_backend.ready(offer["rates"][model_key])


def bind(request, settings, model_key=None, grant: workspace_access.Grant | None = None):
    from .studio import identity

    if not engine.enabled(owner=True) or not route.allowed("BIRD_ATELIER", owner=True):
        return None
    ident = identity.current(request)
    admin = bool(ident.email and ident.email.lower() in settings.admin_emails)
    if (not ident.user_id or not isinstance(grant, workspace_access.Grant) or grant.uid != ident.user_id
            or not grant.eligible or not allowed(admin=admin)):
        return None
    owner = f"user:{ident.user_id}"
    state = request.app.state
    if model_key is not None:
        # A deployment has one fixed upstream. Never run a selected model's work on a different one.
        profile = getattr(state, "engine_profile", None)
        if profile is None:
            getter = getattr(state, "engine_relay", None)
            gateway = getter() if getter else None
            profile = gateway.cfg.profile if gateway else None
        if model_key != profile:
            return None

    def get_manager():
        # Consult the original HTTP request only when the project owner and ordinary gates have passed.
        resources = _resources(request, ident.user_id) if grant.plan_id == "max" else None
        return manager_for_grant(settings, grant, resources=resources)

    def execute(**kw):
        return drive(settings=settings, owner=owner, state=state, get_manager=get_manager, **kw)

    execute.manager = get_manager  # the session panel uses the same class for a read-only peek
    execute.required = grant.required

    # This capability cannot be supplied by a chat client. Respect a narrower
    # Office rollout as well as both existing server-side Atelier gates.
    if modes.on("work-docs", owner=admin):
        def documents(**kw):
            from . import office_turn

            return office_turn.drive(settings=settings, owner=owner, state=state, get_manager=get_manager, **kw)

        execute.office = documents

    return execute


@contextmanager
def step_stream(ctx):
    """Only pass steps and explicit activity boundaries. No CLI messages, metadata or summaries."""
    with compaction.progress(lambda state, _: ctx.emit({"type": "status", "state": state})) as mark:
        def steps(events):
            for event in events:
                if event["type"] == "engine":
                    mark(event.get("state") == "compacting")
                elif event["type"] == "step":
                    mark(False)
                    yield event
                elif event["type"] in ("delta", "answer", "thought"):
                    mark(False)
        yield steps


def attempt(agent, request, ctx, extra, prompt, history, lang, tainted):
    from birds.harness.llm import Cancelled

    from . import canvas_work, codegit_web, site_goals

    execute = getattr(request, "atelier_turn", None)
    if not execute:
        return None
    cancel = getattr(ctx, "cancel", None)
    if cancel is not None and cancel.is_set():
        raise Cancelled
    reason = ("untrusted" if tainted else "confirmation" if canvas_work.asks_runs(request, agent.cfg)
              else "studio" if getattr(request, "studio", None) else "")
    if reason:
        _trace("policy", "fallback", reason)
        extra["atelier_fallback"] = reason
        return None
    receipt = getattr(ctx, "atelier_receipt", None)
    if receipt is not None:
        receipt.canvas = (extra.get("aid"), extra.get("version") or None)
    if hasattr(ctx, "atelier_capacity"):
        del ctx.atelier_capacity  # a previous attempt is not evidence about this project
    review = {"visual_edit": extra["words"]} if extra.get("visual_edit") else {}
    if goals := site_goals.request(extra):
        review["audit"] = site_goals.Audit(goals)
    result = execute(agent=agent, request=request, ctx=ctx, projects=codegit_web.STORE,
                     token=extra["token"], prompt=prompt, history=history, lang=lang, **review)
    if result is None:
        # A stop during preparation must never start the classic loop.
        if cancel is not None and cancel.is_set():
            raise Cancelled
        reason, limit = getattr(ctx, "atelier_capacity", ("unavailable", None))
        extra["atelier_fallback"] = reason if reason in ("cap", "fleet") else "unavailable"
        if reason == "cap" and type(limit) is int and 1 <= limit <= 10:
            extra["atelier_limit"] = limit
        return None
    run, commits = result
    # Only the final project read can confirm that the displayed revision is
    # still the one we checked. Save that result for a reload on another worker.
    finished = False
    try:
        run = _finalize(run, commits, agent, ctx, extra, lang, audit=review.get("audit"))
        finished = True
        return run
    finally:
        if receipt is not None:
            receipt.end(commits[-1] if commits else None, extra.get("aid"), extra.get("version") or None,
                        bool(run.report.get("engine_failure")),
                        incomplete=not finished or bool(run.report.get("atelier_incomplete")))


def _finalize(run, commits, agent, ctx, extra, lang, *, audit=None):
    from . import canvas_web, canvas_work

    run.report["engine_mode"] = "atelier"
    page = run.report.pop("atelier_page", None)
    expected = commits[-1] if commits else extra.get("base")
    stale_page = page and (not expected or page.get("head") != expected)
    if stale_page or (extra.get("new") and not extra.get("base") and not commits):
        run.report["atelier_incomplete"] = True
    notice = run.report.get("atelier_notice")
    if run.report.get("atelier_recovery_pending") or run.report.get("engine_failure") == "setup":
        run.chips = []  # never suggest repeating a command whose outcome is still unknown
        return run
    if extra.get("new") and not extra.get("base") and not commits:
        # Keep the actual reason (save failure, timeout, etc). A Qwen invocation
        # never ran the classic loop's second attempt.
        if run.report.get("engine_failure") is None:
            no_file = ("No file was saved in the project." if lang == "en" else
                       "Aucun fichier n’a été enregistré dans le projet.")
            details = _without_verdict(run.answer, unsaved=True)
            run.answer = (details + "\n\n" if details else "") + no_file
        retry = canvas_web.retry_chip(extra["words"], lang)
        if run.report.get("engine_failure") == "timeout":
            # There is no saved revision to resume. Let the person inspect or
            # amend the original request before they start another run.
            run.chips = [{**retry, "kind": "fill"}, atelier_plan.timeout_choices(lang)[1]]
        else:
            run.chips = [retry]
        return run
    # Never replay an already started task through the conventional loop.
    loop = SimpleNamespace(agent=agent, extra={**extra, "reasked": True, "page": False},
                           project={"base": extra["base"], "made": commits})
    if page and not stale_page:
        loop.project["last_page"] = page
    # A writer can also move the Git head during review. finish() checks the live
    # revision and flags that change, even on a read-only turn. Preserve its summary.
    incomplete = run.report.get("atelier_incomplete")
    run = canvas_work.finish(run, loop, ctx, lang)
    if run.report.get("project_error"):
        run.report["atelier_incomplete"] = True
    if stale_page or (not incomplete and run.report.get("atelier_incomplete")):
        run.answer = _without_verdict(run.answer, unsaved=False, unconfirmed_page=bool(page or extra.get("visual_edit")))
    # A picture receipt can replace the model's answer during finalization.
    if notice and not run.answer.startswith(notice) and not run.report.get("project_error"):
        run.answer = notice + "\n\n" + run.answer
    if run.report.get("engine_failure") == "timeout" and not run.report.get("project_error"):
        run.chips = atelier_plan.timeout_choices(lang)
    elif run.report.get("atelier_plan_open") and not run.report.get("project_error"):
        run.chips = [atelier_plan.resume_chip(lang), *(run.chips or [])[:2]]
    if audit:
        # Picture placement and licence credits can produce a later revision than the CLI harvest.
        audit.finish(run, loop, ctx, lang)
    return run


def _check_stop(ctx, receipt):
    """A final read, a save or a page review may outlive a stop accepted by another web instance."""
    if not ctx.cancel.is_set() and receipt is not None and receipt.started and receipt.stopped():
        ctx.cancel.set()


def drive(*, settings, owner, state, agent, request, ctx, projects, token, prompt, history, lang, visual_edit="", audit=None,
          get_manager=None):
    """Only fall back before launch. A new jail per turn avoids stale uploads and concurrent writers
    sharing a token file. Git plus the recent conversation are the continuation across VM replacements."""
    from birds.harness.agent import Run, Step

    from . import atelier_page, atelier_visual, canvas_web

    secret = settings.signing_secret
    turn_id = secrets.token_hex(16)
    commits = []
    mcp_id = None
    active = None
    started = False
    run = Run(lang=lang, stop_reason="answer")
    run.report["engine_mode"] = "atelier"
    checks = _Checks()
    denied = 0
    plan = None
    since = time.monotonic()
    stage, reason = "owner", ""
    try:
        if not store.account_id(owner) or projects.owner(token) != owner:
            return None
        stage = "budget"
        if ctx.seconds_left() < 100 or ctx.cancel.is_set():
            return None
        stage = "relay"
        gateway, db, reason = services(state)
        if reason:
            return None
        stage = "configuration"
        manager = get_manager() if get_manager else manager_for(settings)
        if manager is None:
            return None
        enhanced = getattr(manager, "resources", None) is workshop.lifecycle.Resources.MAX
        machine_policy = project_policy(projects.meta(token))
        project = project_key(secret, token, packages=machine_policy.packages)
        layout = atelier_page.layout(request)
        snapshot = atelier_page.Snapshot(lang, rename=not getattr(request, "repo", None))
        from .project_runner import report

        report(ctx, "private", "preparing")
        for attempt_no in range(2):
            stage = "machine"
            wait_s = min(getattr(manager, "wait_s", 60), max(0, ctx.seconds_left() - 100))
            ws = Workspace(manager_connect(manager, owner, project, machine_policy, wait_s=wait_s),
                           store=projects, token=token,
                           state={"page_layout": layout, "max_result": enhanced, "packages": machine_policy.packages},
                           session=route.session_for(secret, owner, project + turn_id),
                           on_commit=commits.append, lang=lang, environment_owner=owner)
            ws.prepare_metadata = snapshot.prepare
            target = ws.target()
            stage = "health"
            health = runner.health(target)
            if health is not None or attempt_no or ctx.cancel.is_set() or ctx.seconds_left() <= 100 + runner.CONNECT_S:
                break
            # A recently used machine can disappear while the manager still trusts its address. Have it
            # recheck the cached machine (twice) and replace it only if necessary, before any work starts.
            manager.doubt(owner, project)
        reason = runner_issue(health)
        if not reason and not packages_match(machine_policy, health):
            reason = "isolation"
        if reason:
            stage = {"not_ready": "health", "isolation": "isolation"}.get(reason, "runner")
            return None
        stage = "engine"
        if not (engine.available(ws) or {}).get("verified"):
            reason = "unverified"
            return None
        stage = "budget"
        budget = modes.budget("atelier")
        ceiling = modes.BUDGETS["atelier"]
        if enhanced:
            # More slots never buy extra generations, tools or runtime. Respect smaller operator limits.
            budget = replace(budget, generations=min(budget.generations, ceiling.generations),
                             calls=min(budget.calls, ceiling.calls), seconds=min(budget.seconds, ceiling.seconds))
        seconds = min(int(ctx.seconds_left()) - 40, budget.seconds)
        if seconds < 60 or ctx.cancel.is_set():
            return None
        stage = "session"
        offered = set(agent._allowed())
        # Snapshot only the owner's server-side setting. A project file, prompt or MCP tool cannot
        # widen the permission. Deployment, last-message consent and project policy all apply.
        policy = public_web.load(projects.meta(token) or None)
        report(ctx, "private", "ready", web_mode=policy.mode,
               packages=all(item in (health.get("packages") or []) for item in ("npm", "pypi")))
        words, web_tools = atelier_sources.web_access(request, offered, policy)
        allowed = (offered & {"calculator"}) | web_tools
        account = session.owner_key(secret, owner[5:])
        context = {"search_scope": scope.parse(getattr(request, "search", None)), public_web.KEY: policy.public()}
        grant = atelier_sources.api_grant(secret, account, project, turn_id, token, words, policy)
        if grant and "read_page" in web_tools:
            context["api_grant"] = grant
        elif policy.mode == "ask" and web_tools:
            allowed |= offered & {"get_statistics", "lookup_entity"}
        refs = extras.refs(getattr(request, "connectors", None))
        mcp_token, record = session.open_session(
            db, secret, owner=account, cid=project, turn=turn_id, mode="atelier",
            machine=relay.machine_key(target.machine), lang=lang, request=words if web_tools else prompt,
            tools=sorted(allowed), model=gateway.cfg.profile, web="bird" if web_tools else "off",
            context=context if web_tools else None,
            engine_tools=engine.MACHINE_TOOLS, extras=refs,
            budget=replace(budget, seconds=seconds, file_bytes=min(budget.file_bytes, ceiling.file_bytes),
                           per_minute=min(budget.per_minute, ceiling.per_minute)))
        mcp_id = record["tid"]
        auth = engine.turn_token(gateway, secret=secret, account=owner, machine_address=target.machine,
                                 turn=turn_id, budget_s=seconds)
        stage = "prepare"
        browser = health.get("browser") is True
        vision = browser and canvas_web.page_sees(agent)
        hooks = atelier_visual.repair_hooks(seconds) if browser and seconds > 60 else {}
        if browser and audit:
            audit.target, audit.client = target, ws._client
            preview = atelier_visual.server(vision, site=audit.spec, repair=bool(hooks))
        else:
            preview = atelier_visual.server(vision, repair=bool(hooks)) if browser else None
        active = engine.EngineTurn(ws, relay_url=engine.relay_base(ORIGIN), token=auth, state={}, turn_id=turn_id,
                                   budget_s=seconds, max_turns=budget.generations, max_tools=budget.calls, lang=lang,
                                   web=False, counters=gateway.counters,
                                   mcp={"url": ORIGIN + "/api/engine/mcp", "token": mcp_token, "more": bool(refs),
                                        "preview": preview, "vision": vision})
        system = voice.compose("atelier", lang, model=gateway.cfg.profile, tools=engine.MACHINE_TOOLS,
                               web="on" if web_tools else "off-admin")
        system += atelier_sources.instructions(web_tools, policy)
        from birds.workshop import project_shell

        environment = project_shell.current(projects, token, owner)
        if hint := project_shell.hint(environment):
            system += "\n" + hint
        if audit:
            system += ("\nSplit the request into testable outcomes. Use todo_write for independent changes. "
                       "Check affected pages, especially secondary pages. Inspect check_page.site per width. "
                       "When a goal is unconfirmed, fix its cause and repeat the check on the edited version. "
                       "Treat local images awaiting final placement as unverified. Keep unmet outcomes open. "
                       "A new success never resolves an unrelated failure. Report remaining work by outcome.")
        system += (f"\nBudget: {seconds}s, {budget.generations} turns, {budget.calls} tool calls. "
                   "For a large follow-up, save the first useful change early, then work incrementally. "
                   "Reuse existing files and assets. Avoid repeated searches for the same missing image. "
                   "You decide when to end the turn. Saving a file or passing a check is not a stop signal. "
                   "Inspect the current files before editing. Keep the requested goal and acceptance checks in "
                   "your plan. For logic changes, inspect the existing tests. Add a focused regression test "
                   "when appropriate, reproduce the bug, fix it, then rerun the test and relevant suite in the "
                   "foreground. Use the project's runner, or built-in node --test or python3 -m unittest if suitable. "
                   "Check how many tests ran. Compilation and rendering do not verify unit behavior. "
                   "Never weaken a test to pass. After a failure, fix its "
                   "cause and rerun the same check. A test before a later edit or a background launch cannot "
                   "verify that edit. Report unresolved failures. Do not claim a save or a commit. "
                   "When resuming, compare the original request with the current files and continue only the "
                   "unfinished work. Before answering, match each requested outcome to actual files or test "
                   "results. Update todo_write if used. Leave unverified items open and say what remains.")
        offered = (*engine.MACHINE_TOOLS, *sorted(allowed))
        names = voice.resolve(offered, "atelier", True)
        guides = {name: skills.render(name, lang, names) for name in skills.for_turn("atelier", offered)}
        if "bird-code-project" in guides:
            system += "\n" + skills.body("bird-code-project", lang, names)
        if preview:
            system += atelier_visual.GUIDE
            system += (
                '\nFor an interactive page, test beyond the menu with check_page.flow. For example, '
                '{"flow":{"steps":[{"do":"click","target":"Jouer"}],"expect":{"gone":"Jouer"}}} '
                'tests dismissal only. Prefer "appears":"new result text" in flow for an observable result. '
                'For canvas, "expect":{"changed":true} detects a visual change only. Neither confirms the '
                'requested behavior. Only screenshots explicitly marked phase=after show the result. Inspect '
                'that frame against the requested change. For a game, test gameplay beyond Start with a '
                'control the app implements and a specific observable result. A menu disappearing alone does '
                'not establish that gameplay or object geometry is correct. Report only what was tested.'
            )
        with manager.heartbeat(owner, project):
            # Preparing the model's context and opening the session may outlast a cancellation.
            if ctx.cancel.is_set() or ctx.seconds_left() < 100:
                stage = "budget"
                return None
            stage = "launch"
            receipt = getattr(ctx, "atelier_receipt", None)
            if receipt is not None:
                receipt.begin(token, lang)
            next_stop_check = time.monotonic() + 6
            started = True
            # The pinned CLI leaves todo_write disabled by default, even when the prompt advertises it.
            cli_settings = voice.settings()
            if preview and hooks:
                cli_settings["hooks"] = hooks
            cli_settings.setdefault("tools", {})["todoWrite"] = {"enabled": True}
            preferences = project_shell.preferences(environment)
            if preferences and len(prompt) + len(preferences) + 2 <= engine.PROMPT_MAX:
                prompt = preferences + "\n\n" + prompt
            active.start(prompt, history=history, system_prompt=system, voice_settings=cli_settings, skills=guides)
            if isinstance(getattr(active, "mapper", None), engine.Mapper):
                active.mapper.on_tool_start = checks.record_start
            if receipt is not None and receipt.started:
                receipt.track(ws, turn_id, active.run["tid"])
            stage = "poll"
            step_base = getattr(ctx, "next_step", 0)
            end = min(ctx.deadline - 25, time.monotonic() + seconds)
            with step_stream(ctx) as steps:
                while not active.done:
                    if receipt is not None and time.monotonic() >= next_stop_check:
                        if receipt.stopped():
                            ctx.cancel.set()
                        next_stop_check = time.monotonic() + 6
                    if ctx.cancel.is_set() or time.monotonic() >= end:
                        active.cancel(timed_out=not ctx.cancel.is_set())
                        break
                    for event in steps(active.poll(wait_s=2)):
                        if (event["tool"] == "todo_write" and event["status"] == "done"
                                and not atelier_plan.Progress.accepted(event)):
                            # The CLI can encode a veto in an ordinary result. Never expose the hook's text.
                            event = {**event, "status": "error", "code": "engine_tool",
                                     "summary": "Plan inchangé" if lang != "en" else "Plan unchanged"}
                        progress = checks.observe(event)
                        # Tool stdout, arguments and file contents may contain project secrets.
                        label = guard.redact(event["summary"].replace(auth, "***").replace(mcp_token, "***"))[:200]
                        if progress is not None:
                            plan = progress
                            label = plan.summary(lang)
                            if receipt is not None:
                                receipt.progress = plan
                        info = {"engine": True}
                        ctx.emit({**event, "index": step_base + event["index"], "arguments": {},
                                  "summary": label, "preview": "", "info": info})
                        if event["status"] != "running":
                            run.steps.append(Step(len(run.steps), event["tool"], {}, result=label,
                                                  seconds=event["seconds"], error=event.get("code"), info=info))
            stage = "finish"
            if receipt is not None and receipt.started and not receipt.saving():
                reason = run.report["engine_failure"] = "unavailable"
                run.answer = engine.failure("unavailable", lang)
                return run, []
            recovered, collecting = None, False
            try:
                result = active.finish(label="Bird Atelier")
            except GitError as exc:
                if exc.code != "store_error" or receipt is None or not receipt.candidate or commits:
                    raise
                # The acknowledgement may have been lost after Git accepted the archive.
                # Verify the exact publication. Never retry the upload or the user's command.
                active._revoke()
                result = engine.TurnResult(False, engine.failure("save", lang), reason="save")
                recovered, collecting = receipt.recover_publication(projects)
            denied = result.denied
            disconnected = active.run.get("lost") == "down" or active.run.get("harvest_interrupted")
            if (disconnected and not commits and receipt is not None and not active.run.get("stopped")
                    and not ctx.cancel.is_set()):
                # The job may have finished even if output or a snapshot was lost. The relay is
                # revoked. Never restart Qwen or execute a command to reconstruct its answer.
                stage = "recover"
                recovered, collecting = receipt.recover_lost(settings, projects, ctx.seconds_left())
            if recovered:
                commits.append(recovered)
            if result.ok:
                _check_stop(ctx, receipt)
            page = None
            head = commits[-1] if commits else None
            # A request to correct the rendering needs evidence even if the CLI
            # concludes that the source already contains the desired style.
            previewed = bool(visual_edit) or any(s.tool == "check_page" and not s.error for s in run.steps)
            # A successful CLI preview can accompany a README-only commit or an
            # identical harvest. Neither prepares an HTML snapshot at save time.
            # Re-read only the accepted revision, never another writer's live tree.
            if (previewed and result.ok and not ctx.cancel.is_set() and not snapshot.head
                    and not (result.saved and (result.saved.conflicts or result.saved.skipped))):
                head = head or ws.st["sync"].get("commit")
                snapshot.unchanged(projects, token, head)
            if result.ok and head and not ctx.cancel.is_set():
                stage = "page"
                page = snapshot.verify(head=head, target=target, layout=layout if commits else "",
                                       session=route.session_for(secret, owner, project + turn_id + "-page"),
                                       client=ws._client, health=health, ctx=ctx,
                                       reviewer=agent.llm if vision or (browser and atelier_visual.hosted_review(agent)) else None,
                                       visual_edit=visual_edit, flow=checks.flow,
                                       failed_pages=checks.failed_pages)
                _check_stop(ctx, receipt)
        if result.ok and ctx.cancel.is_set():
            # Keep the commit and usage, but never publish screenshots from a cancelled review.
            result.ok, result.reason, result.answer = False, "stopped", engine.failure("stopped", lang)
        elif page:
            page["head"] = head
            run.report["atelier_page"] = page
        if checks.preview_repair:
            run.report["preview_repair"] = checks.preview_repair
        if not result.ok:
            run.report["engine_failure"] = result.reason
            reason = result.reason if result.reason in engine.FAILURES else "failed"
        answer = guard.redact(result.answer.replace(auth, "***").replace(mcp_token, "***"))
        run.answer = voice.scrub(answer, lang, prompt)[0]
        if recovered:
            reason = "recovered"
            run.report["atelier_incomplete"] = True
            run.answer = ("Une version du projet a été récupérée après la coupure de l’Atelier. "
                          "Je n’ai pas pu confirmer la fin de la tâche. Vérifiez le résultat." if lang != "en" else
                          "A project version was recovered after the workspace connection dropped. "
                          "I couldn’t confirm task completion. Please check the result.")
        elif collecting:
            from .atelier_resume import pending_message

            run.report["atelier_recovery_pending"] = True
            run.answer = pending_message(lang)
        if web_tools:
            run.sources = atelier_sources.read_sources(db, record)
        save_note = result.saved.note(lang) if result.saved and (result.saved.skipped or result.saved.conflicts) else ""
        issue = checks.failures or checks.pending or result.denied
        # A recovered archive does not erase errors already reported by the task.
        notice = checks.notice(lang, result.denied) if result.ok or (recovered and issue) else ""
        pending = plan and plan.open and reason != "stopped"
        if pending:
            run.report["atelier_plan_open"] = True
            notice = " ".join(filter(None, (notice, plan.notice(lang))))
        if result.ok and not reason and (page or previewed):
            # The final receipt, never an intermediate preview or click count, covers this exact revision.
            incomplete, limited = _page_evidence(page or {}, lang, visual=bool(visual_edit and commits))
            if incomplete or limited:
                details = _without_verdict(run.answer, unsaved=not commits or bool(save_note), unconfirmed_page=True)
                if incomplete or details != run.answer.strip():
                    reason = "page_issue"
                    run.answer = details
                    if page and page.get("checked") and page.get("card"):
                        page["card"]["status"] = "issues"
                        page["ok"] = False
                    problems = (page or {}).get("problems") or []
                    if not problems:
                        problems = ["Je n’ai pas pu confirmer le résultat demandé sur cette version." if lang != "en"
                                    else "I couldn’t confirm the requested result on this version."]
                    notice = " ".join(filter(None, (notice, *problems)))
        # A concurrent edit can merge without a conflict. sync.accept lists the paths
        # that differ from the machine in resend, including server-side page splits.
        # Only the later browser check can still cover this exact Git tree.
        changed_at_save = bool(result.saved and result.saved.resend)
        if result.ok and checks.unresolved_suite and not (issue or save_note or reason):
            reason = "unverified"
        if result.ok and not (issue or save_note or reason) and (not checks.ran_tests or changed_at_save):
            reviewed = _without_verdict(run.answer, unsaved=False, only_unverified=True,
                                        page_checked=bool(page and page["checked"]),
                                        command_checked=checks.ran_command and not changed_at_save)
            if reviewed != run.answer:
                run.answer = reviewed
                reason = "unverified"
                warning = ("Je ne peux pas confirmer les tests sur la version actuelle." if lang != "en" else
                           "I can't confirm the test results for the current version.")
                if changed_at_save and checks.ran_command:
                    warning = ("Les commandes ont été exécutées sur une autre version. Vérifiez la version enregistrée."
                               if lang != "en" else "Commands ran on a different version. Check the saved version.")
                notice = " ".join(filter(None, (notice, warning)))
        if result.ok and (issue or save_note or pending or reason):
            reason = "tool_error" if issue else "partial_save" if save_note else reason or "open_plan"
            run.report["atelier_incomplete"] = True
        if reason or (not commits and (checks.wrote or _SAVED.match(run.answer.lstrip(" #*✅-")))):
            run.answer = _without_verdict(run.answer, unsaved=not commits or bool(save_note),
                                          unconfirmed_page=bool(result.ok and issue))
        if notice:
            run.report["atelier_notice"] = notice
            run.answer = (notice + "\n\n" + run.answer).strip()
        if save_note:
            run.answer = (run.answer + "\n" + save_note).strip()
        record_usage(run, result.usage)
        visual_usage = (page or {}).pop("review_usage", {})
        if visual_usage:
            run.usage.append(visual_usage)
            for k in ("prompt_tokens", "completion_tokens", "cached_tokens"):
                run.report[k] = (run.report.get(k) or 0) + visual_usage.get(k, 0)
        stage = "finished"
    except Exception as exc:  # noqa: BLE001 - never expose machine or model diagnostics
        reason = "unexpected"
        if isinstance(exc, WorkspaceError):
            if started and stage == "launch" and exc.code == "setup":
                reason = run.report["engine_failure"] = "setup"
                run.answer = engine.failure(reason, lang)
                return run, commits
            if exc.message in ("cap", "fleet", "backoff", "timeout", "provider", "store"):
                reason = exc.message
            elif exc.code in ("down", "runner", "unavailable", "sync", "too_large", "bg_full"):
                reason = exc.code
        if started and stage == "launch" and active.run.get("upload_failed"):
            started = False  # spec upload failed, before the launch request, safe to fall back
            stage = "upload"
            if receipt is not None and receipt.started:
                if receipt.stopped():  # a stop on another worker is also binding in the classic loop
                    ctx.cancel.set()
                else:
                    receipt.stop()
                receipt.started = False
        if not started:
            # Keep drive's pre-launch None contract. Only capacity decisions by the
            # machine manager can be shown alongside the classic project's steps.
            if stage == "machine" and reason in ("cap", "fleet"):
                ctx.atelier_capacity = (reason, getattr(manager, "cap", None))
            return None
        run.report["engine_failure"] = "unavailable"
        run.answer = engine.failure("unavailable", lang)
    finally:
        outcome = "fallback" if not started else "failed" if reason else "completed"
        if not started and ctx.cancel.is_set():
            outcome, reason = "cancelled", "stopped"
        elif not started and not reason:
            reason = {"budget": "time_left", "owner": "wrong_owner", "configuration": "no_manager"}.get(stage, "unavailable")
        if run.report.get("atelier_incomplete"):
            outcome = "partial"
        _trace(stage, outcome, reason, ms=int((time.monotonic() - since) * 1000), steps=len(run.steps),
               commits=len(commits), checks=checks, denied=denied)
        if active is not None:
            if not active.done:
                active.cancel()
            active._revoke()
        if mcp_id:
            try:
                session.revoke(db, mcp_id)
            except Exception:  # noqa: BLE001 - the session also has a short expiry
                pass
    return run, commits
