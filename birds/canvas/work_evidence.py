"""Small, turn-local ledger for the classic project_run loop.

A command's exit code is a process observation, not a proof of correctness.
Only the same foreground suite, in the same directory, can retire a failed
observation. A change of revision makes every earlier pass stale. Keep this
outside the transcript so context reduction cannot silently lose a failure.
"""

from __future__ import annotations

import hashlib
import json
import re
import shlex

MAX_CHECKS = 12
# Recognition is deliberately wider than automatic replay. Store no output,
# command arguments or path for commands outside the small replay grammar.
_SUITE = re.compile(
    r"^(?:[\w./-]+/)?(?P<runner>(?:python[\d.]*\s+(?:-[BIq]+\s+)*-m\s+)?(?:pytest|unittest)|"
    r"node\s+--test|(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?test(?::unit)?|"
    r"(?:(?:npx|pnpm\s+exec|yarn)\s+)?(?:jest|vitest|mocha)|"
    r"(?:go|cargo|dotnet|deno|make)\s+test|python3?\s+(?:test|check)\.py)(?=\s|$)")
# Only an optional env and unquoted literal assignments or a simple reference.
# No shell evaluation, no value lookup. An expansion needs additional evidence.
_KEY = r"[A-Za-z_][A-Za-z0-9_]*"
_ASSIGN = rf"{_KEY}=(?:[A-Za-z0-9_./:+,@%-]*|\$(?:{_KEY}|\{{{_KEY}\}}))[ \t]+"
_ENV = re.compile(rf"^(?:env[ \t]+(?:{_ASSIGN})*|(?:{_ASSIGN})+)")
_POS_PYTEST = re.compile(r"(?m)^[ \t=]*[1-9]\d* passed(?:, [1-9]\d* (?:warnings?|skipped|deselected|xfailed))*"
                         r"(?: in [\d.]+s)?[ \t=]*\r?$")
_POS_NODE = re.compile(r"(?m)^#[ \t]+pass[ \t]+[1-9]\d*[ \t]*\r?$")
_NEGATIVE = re.compile(r"(?im)(?:\b[1-9]\d* (?:failed|errors?)\b|^(?:not ok\b|#\s+fail\s+[1-9]|Traceback \())")


def _positive_summary(runner: str, output: str) -> bool:
    if _NEGATIVE.search(output):
        return False
    if runner.endswith("pytest"):
        return bool(_POS_PYTEST.search(output))
    return runner == "node --test" and bool(_POS_NODE.search(output))


_ENV_PLAIN = re.compile(r"[A-Za-z0-9_./:+,@%= \t-]+")
_DISCOVERY = re.compile(r"(?:^|\s)(?:--(?:version|help|collect-?only|co|fixtures|markers|setup-plan|"
                        r"showConfig|listTests|list|dry-run|no-run|if-present)|-[hV])(?=\s|$)")
# Same negative evidence as the separate Qwen CLI path, without importing its runtime.
_EMPTY = re.compile(r"(?:\b(?:ran 0 tests|no test(?:s| files) (?:found|ran|to run)|collected 0 items|"
                    r"0 passing|tests: 0 total)|(?:#|ℹ) tests 0)\b", re.I)

# Only literal test invocations in the isolated project runner. Preserve an optional
# literal diagnostic prefix. No interpolations, writes, arbitrary scripts, custom
# plugins, arbitrary flags, package-manager tasks or shell pipelines. The original
# tool's budgets, permissions and sandbox still apply to every generated request.
_LITERAL = r"(?:[\w./-]+|'[\w .:/-]+')"
_PREFIX = rf"(?:(?:echo|printf '%s') +{_LITERAL} +&& +)?"
_CHECK = re.compile(
    _PREFIX + r"(?:(?:python3? -m )?(?:pytest|unittest)(?: +(?:-[qvx]+|-p no:cacheprovider|"
    r"(?:[\w.-]+/)*[\w.-]+\.py))*|node --test(?: +(?:[\w.-]+/)*[\w.-]+\.[cm]?js)*|"
    rf"python3? check\.py|grep -q +{_LITERAL} +[\w./-]+)")


def _literal(cmd: str, cwd: str) -> bool:
    return bool(len(cmd) <= 512 and len(cwd) <= 128 and not cwd.startswith("/")
                and ".." not in cmd and ".." not in cwd and re.fullmatch(r"[\w./-]*", cwd)
                and _CHECK.fullmatch(cmd))


def replayable(receipt: dict) -> bool:
    """Only allowlisted checks with a complete foreground receipt, in the existing sandbox."""
    return bool(receipt.get("head") and receipt.get("complete") is True and not receipt.get("unverified")
                and not receipt.get("timed_out") and type(receipt.get("exit")) is int
                and not receipt.get("background") and not receipt.get("empty_suite")
                and _literal(receipt.get("command") or "", receipt.get("directory") or ""))


# Ad hoc scripts have no stable test-suite identity. Keep a single advisory
# for a Python traceback or uncaught Node.js exception, separately from a pass.
_PYTHON = re.compile(r"(?:^|[\s;&|/])python(?:[23](?:\.\d+)?)?(?=[ \t])")
_TRACE = re.compile(r"(?m)^Traceback \(most recent call last\):[ \t]*\r?$")
_EXCEPTION = re.compile(r"(?m)^[\w.]{0,80}(?:Error|Exception)(?::|\r?$)")
_COMPILE_ERROR = re.compile(
    r'(?m)^  File "[^"\r\n]+", line \d+\r?\n(?:[ \t]+[^\n]*\n){0,3}(?:SyntaxError|IndentationError|TabError):')


# Only direct Node scripts, never tools printing logs or test reporters. Require both
# a runtime frame and Node's crash footer: logging a caught Error also prints a stack.
_NODE = re.compile(r"^(?:cd[ \t]+[\w./-]+[ \t]*(?:&&|;)[ \t]*)?(?:[\w./-]+/)?node(?:js)?[ \t]+")
_NODE_TEST = re.compile(r"(?:^|\s)--test(?:[-=\s]|$)")
_NODE_ERROR = re.compile(r"(?m)^[\w.]{0,80}(?:Error|Exception)(?: \[\w+\])?(?::|\r?$)")
_NODE_FRAME = re.compile(r"(?m)^[ \t]+at [^\r\n]{0,300}(?:node:internal/[\w./-]+|\.[cm]?js|\[(?:eval|stdin)\]):\d+:\d+")
_NODE_FOOTER = re.compile(r"(?m)^Node\.js v\d+\.\d+\.\d+\r?$")


def _observe_script(project, key, receipt, output, node):
    if (receipt.get("complete") is not True or receipt.get("unverified")
            or receipt.get("timed_out") or type(receipt.get("exit")) is not int or not receipt.get("head")):
        return
    if node:
        trace = _NODE_ERROR.search(output)
        frame = trace and _NODE_FRAME.search(output, trace.end(), trace.end() + 4096)
        failed = frame and _NODE_FOOTER.search(output, frame.end(), frame.end() + 4096)
    else:
        trace = _TRACE.search(output)
        failed = (trace and _EXCEPTION.search(output, trace.end())) or _COMPILE_ERROR.search(output)
    if failed:
        project["script_diagnostic"] = {"key": key, "head": receipt["head"], "masked": receipt["exit"] == 0}
        if node:
            project["script_diagnostic"]["runtime"] = "Node.js"
    elif (receipt["exit"] == 0 and receipt.get("ok") and not trace
          and (project.get("script_diagnostic") or {}).get("key") == key):
        project.pop("script_diagnostic", None)


def diagnostic(project, lang):
    """Report a historical observation, never infer a verified failure or authorize replay."""
    previous = project.get("script_diagnostic")
    if not previous:
        return ""
    runtime = "JavaScript (Node.js)" if previous.get("runtime") == "Node.js" else "Python"
    if lang == "fr":
        return (f"Un script {runtime} a affiché une exception" +
                (" malgré un code de sortie nul" if previous["masked"] else "") +
                ". Vérifie le résultat concerné ou explique si cette exception était attendue.")
    return (f"A {runtime} script reported an exception" +
            (" despite a zero exit status" if previous["masked"] else "") +
            ". Check the affected behavior or explain if the exception was expected.")


def observe(project: dict, args: dict, receipt: dict, output: str = "") -> None:
    """Record only a matching receipt. A lost result revokes an earlier pass."""
    cmd, cwd = str(args.get("command") or "").strip(), args.get("directory") or ""
    if (args.get("background") or receipt.get("background") or not cmd or receipt.get("command") != cmd
            or (receipt.get("directory") or "") != cwd):
        return
    wrapper = _ENV.match(cmd)
    suite = cmd[wrapper.end():] if wrapper else cmd
    match = _SUITE.match(suite)
    node = bool(_NODE.match(suite) and not _NODE_TEST.search(suite))
    if not match and not node and not _PYTHON.search(cmd):
        return
    key = hashlib.sha256(json.dumps([cwd, cmd]).encode()).hexdigest()[:32]
    if not match:
        _observe_script(project, key, receipt, output, node)
        return
    if _DISCOVERY.search(cmd):
        return
    checks = project.setdefault("check_evidence", {})
    if key not in checks and len(checks) >= MAX_CHECKS:
        # Never evict outstanding failures, nor silently attest to a larger set.
        project["check_overflow"] = True
        return
    row = {"runner": " ".join(match["runner"].split())[:40], "head": receipt.get("head"), "status": "unknown"}
    checks[key] = row
    if (receipt.get("complete") is not True or receipt.get("unverified") or receipt.get("timed_out")
            or type(receipt.get("exit")) is not int or not row["head"]):
        return
    if wrapper and not _ENV_PLAIN.fullmatch(suite):
        return  # shell syntax can replace or hide the suite's exit status
    if receipt["exit"] or not receipt.get("ok"):
        row["status"] = "failed"
    elif receipt.get("empty_suite") or _EMPTY.search(output):
        row["status"] = "empty"
    elif wrapper and "$" in wrapper[0] and not _positive_summary(row["runner"], output):
        return  # the variable may expand to multiple words, zero exit alone is insufficient
    elif re.search(r"[;|\n&<>$`]", suite):
        return  # the exit could be another process's
    else:
        row["status"] = "ok"
    if not wrapper and replayable(receipt):
        row.update(command=cmd, directory=cwd)


def pending(project: dict, head) -> list[dict]:
    rows = (project.get("check_evidence") or {}).values()
    return [row for row in rows if row["status"] != "ok" or row["head"] != head]


def retry(project: dict, head, *, subdirectories: bool) -> dict | None:
    """Prioritize failed observations. A current failure calls for diagnosis, never a blind retry."""
    if not head:
        return None
    for row in sorted(pending(project, head), key=lambda r: r["status"] == "ok"):
        if (row.get("command") and row.get("head") and row["head"] != head and row["status"] in ("failed", "ok")
                and (subdirectories or not row["directory"]) and _literal(row["command"], row["directory"])):
            return row
    return None


def summary(project: dict, head, lang: str) -> str:
    fr = lang == "fr"
    labels = {"failed": "échec" if fr else "failed", "unknown": "sans résultat" if fr else "unconfirmed",
              "empty": "aucun test exécuté" if fr else "no tests run"}
    lines = []
    outstanding = pending(project, head)
    for row in outstanding[:4]:
        status = labels.get(row["status"], "")
        if row["head"] != head:
            status = (status + ", " if status else "") + ("version antérieure" if fr else "earlier revision")
        lines.append(f"{row['runner']} ({status})")
    if len(outstanding) > 4:
        lines.append(f"+{len(outstanding) - 4}")
    if project.get("check_overflow"):
        lines.append("suivi incomplet" if fr else "incomplete tracking")
    if not lines:
        return ""
    return ("Tests à vérifier — " if fr else "Tests to verify — ") + ", ".join(lines) + "."


def probe(receipt: dict) -> bool:
    """A display or save operation alone cannot establish that the deliverable works.

    Classify only simple commands. Never execute, authorize or retain them here.
    Ambiguous shell combinations stay outside this advisory.
    """
    cmd = str(receipt.get("command") or "").strip()
    if not cmd or len(cmd) > 1024 or any(c in cmd for c in "\n\r;&|<>$`\\()"):
        return False
    try:
        words = shlex.split(cmd)
    except ValueError:
        return False
    if not words:
        return False
    if words[0] in {"pwd", "true", "ls", "cat", "head", "tail", "nl"} or words[1:] == ["--version"]:
        return True
    if words[:2] == ["sed", "-n"]:
        return len(words) >= 4 and bool(re.fullmatch(r"\d+(?:,\d+)?p", words[2])) and all(
            not path.startswith("-") for path in words[3:])
    if words[0] != "git":
        return False
    args = words[1:]
    if args[:1] == ["--no-pager"]:
        args = args[1:]
    if not args:
        return False
    if args[0] == "branch":
        return args[1:] == ["--show-current"]
    if args[0] in {"diff", "show", "log"}:
        return not any(arg.startswith(("--check", "--exit-code", "--quiet", "--ext-diff")) for arg in args[1:])
    return args[0] in {"status", "add", "commit", "ls-files"}


def review(project: dict, mem: dict, lang: str, step: int, limit: int) -> str:
    """Two bounded reminders, outside tool output. Never evaluate or repeat task code here."""
    if limit < 12:
        return ""
    fr = lang == "fr"
    last = project.get("last_run") or {}
    if step == 3 and not mem.get("acceptance_prompt") and not project.get("made"):
        mem["acceptance_prompt"] = True
        return (
            "Avant de poursuivre les recherches, choisis le contrôle qui pourrait réfuter ta solution. "
            "Si une création est demandée, enregistre une première version exploitable dès maintenant."
            if fr else
            "Pick a check that could falsify the solution. If a file is required, save a working first "
            "version now instead of continuing to explore. Preserve the user's constraints.")
    if limit - step != 5 or mem.get("review_prompt"):
        return ""
    mem["review_prompt"] = True
    if not project.get("made"):
        return (
            "Aucune modification enregistrée. Si une livraison est demandée, produis-la puis vérifie-la."
            if fr else
            "No saved change observed. If a deliverable was requested, produce it first and then verify it.")
    if issue := summary(project, project.get("head"), lang):
        return issue + (" Traite ce point avant de terminer." if fr else " Address this before finishing.")
    if last and not last.get("ok"):
        return (
            "Le dernier appel n’a pas confirmé le résultat. Diagnostique la cause avant un nouvel essai."
            if fr else
            "The last command did not establish success. Diagnose the failure before another attempt.")
    return (
        "Vérifie le livrable enregistré du point de vue du destinataire, avec un cas limite. "
        "Après une correction, répète le contrôle. Si les exigences sont satisfaites, termine."
        if fr else
        "Review the saved deliverable from the recipient's perspective. Try a boundary case against the actual "
        "file. After a fix, repeat the check. Once the requirements hold, finish instead of polishing further.")


def restart_goal(lang: str, changed: bool) -> str:
    """A distinct next objective without quoting or replaying untrusted tool data."""
    if lang == "fr":
        goal = ("Garde les changements. Vérifie une propriété du résultat sur un seul exemple." if changed else
                "Isole un exemple minimal qui distingue deux hypothèses. Diffère l’optimisation.")
        return goal + (" Commence par cet essai avec un outil autorisé. Respecte la lecture seule. "
                       "Si aucun essai sûr n’est possible, indique le point précis qui bloque.")
    goal = ("Keep existing changes. Test one property of the saved result on a single example." if changed else
            "Pick a tiny input that distinguishes two hypotheses. Defer optimization.")
    return goal + (" Start with one permitted tool call to check only that example. Honor read-only requests. "
                   "If no safe experiment is possible, identify the exact blocker.")


def reserve_goal(lang: str, left: int) -> str:
    if lang == "fr":
        return (f"Commandes restantes au maximum — {left}. Utilise la lecture de fichiers pour consulter le code. "
                "Garde une commande pour tester la version livrée, même après une correction.")
    return (f"At most {left} shell commands remain. Use file reads to inspect code. "
            "Reserve a command for testing the delivered version, including after a repair.")
