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
# Observe a literal directory prefix only. Never convert it to an executable
# receipt or merge it with a directory argument (shell CDPATH may differ).
_CD_SUITE = re.compile(
    r"""^cd[ \t]+(?:--[ \t]+)?(?P<path>[\w./-]{1,256}|'[\w ./-]{1,256}'|"[\w ./-]{1,256}")[ \t]*&&[ \t]*""")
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
                    r"0 passing|tests:[ \t]+0 total)|(?:#|ℹ) tests 0)\b", re.I)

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
                and not receipt.get("timed_out") and not receipt.get("changed_during_run")
                and type(receipt.get("exit")) is int
                and not receipt.get("background") and not receipt.get("empty_suite") and not receipt.get("suite_issue")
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


# A process can explicitly return 0 after a test runner reported a failure,
# or when every test was skipped. Treat structured negative evidence as a
# reason to keep the check open. Output can never grant a permission or a pass.
_COLOR = re.compile(r"\x1b\[[0-9;]{0,40}m")
_PY_SKIP = re.compile(r"^[1-9]\d* skipped(?:, \d+ (?:deselected|warnings?))*(?: in [\d.]+s(?: \([\d:]+\))?)?$")
_PY_ERROR = re.compile(r"^(?:\d+ (?:passed|failed|skipped|errors?|xfailed|xpassed|deselected|warnings?), )*"
                       r"[1-9]\d* (?:failed|errors?)(?:, \d+ [a-z]+)*(?: in [\d.]+s(?: \([\d:]+\))?)?$")
_PY_RESULT = re.compile(r"^[1-9]\d* (?:passed|xpassed|xfailed)(?:, \d+ (?:passed|warnings?|skipped|deselected|xfailed|xpassed))*"
                        r"(?: in [\d.]+s(?: \([\d:]+\))?)?$")
_UNIT_RUN = re.compile(r"(?m)^Ran \d+ tests? in [\d.]+s$")
_UNIT_SKIP = re.compile(r"(?m)^Ran ([1-9]\d{0,8}) tests? in [\d.]+s\n\s*OK \(skipped=\1\)$")
_UNIT_FAIL = re.compile(r"(?m)^FAILED \((?:[a-zA-Z ]+=\d+, )*(?:failures|errors|unexpected successes)=[1-9]\d*(?:, [a-zA-Z ]+=\d+)*\)$")
_NODE_TOTAL = re.compile(r"(?m)^(?:#|ℹ) (tests|pass|fail|skipped|todo|cancelled) (\d{1,9})[ \t]*$")


_JS_COUNTS = re.compile(r"(\d{1,9}) (passed|failed|skipped|todo|pending|errors?|obsolete)")
_JEST_TOTAL = re.compile(r"(Test Suites|Tests|Snapshots):\s+(.+?, )?(\d{1,9}) total")
_VITEST_TOTAL = re.compile(r"(Test Files|Tests)\s+(.+?) \((\d{1,9})\)")
_RUST_TOTAL = re.compile(r"test result: (ok|FAILED)\. (\d{1,9}) passed; (\d{1,9}) failed; (\d{1,9}) ignored;"
                        r" \d+ measured; \d+ filtered out;(?: finished in [\d.]+s)?")


def _other_issue(runner: str, text: str) -> str:
    """Conservative footer checks for common JS runners and Rust test binaries."""
    rust = runner == "cargo test"
    if not rust and not (runner.endswith(("jest", "vitest")) or runner.startswith(("npm ", "yarn ", "pnpm ", "bun "))):
        return ""
    skipped = passed = 0
    for raw in text.splitlines():
        line = raw.strip()
        if len(line) > 320:
            continue
        if rust:
            # Cargo runs multiple binaries. A final empty doctest is not an empty project.
            row = _RUST_TOTAL.fullmatch(line)
            if row:
                if row[1] == "FAILED" or int(row[3]):
                    return "conflict"
                passed += int(row[2])
                skipped += int(row[4])
            continue
        if re.fullmatch(r"Errors\s+[1-9]\d{0,8} errors?", line):
            return "conflict"
        row = _JEST_TOTAL.fullmatch(line) or _VITEST_TOTAL.fullmatch(line)
        if not row or not row[2]:
            continue
        parts = re.split(r"\s*[,|]\s*", row[2].removesuffix(", "))
        counts = {}
        for part in parts:
            match = _JS_COUNTS.fullmatch(part)
            if not match or match[2] in counts:
                break
            counts[match[2]] = int(match[1])
        else:
            if counts.get("failed") or counts.get("error") or counts.get("errors"):
                return "conflict"
            if row[1] == "Tests" and sum(counts.values()) == int(row[3]):
                passed += counts.get("passed", 0)
                skipped += sum(counts.get(k, 0) for k in ("skipped", "todo", "pending"))
    return "skipped" if skipped and not passed else ""


def _suite_issue(runner: str, output: str) -> str:
    """Inspect footer lines only. Never retain test names, paths, or exception text."""
    text = _COLOR.sub("", output[-8192:]).replace("\r\n", "\n")
    if runner.endswith("pytest"):
        for line in reversed(text.splitlines()[-12:]):
            footer = line.strip(" =\t")
            if len(footer) > 256:
                continue
            if _PY_ERROR.fullmatch(footer):
                return "conflict"
            if _PY_SKIP.fullmatch(footer):
                return "skipped"
            if _PY_RESULT.fullmatch(footer):
                return ""
    elif runner.endswith("unittest"):
        # A test may itself run a failing suite. Only inspect the outer summary.
        last_run = next(reversed(list(_UNIT_RUN.finditer(text))), None)
        if last_run:
            text = text[last_run.start():]
        if _UNIT_FAIL.search(text):
            return "conflict"
        if _UNIT_SKIP.search(text):
            return "skipped"
    elif runner == "node --test":
        counts = {}
        for label, amount in _NODE_TOTAL.findall(text):
            if label == "tests":
                counts = {}
            counts[label] = int(amount)
        if counts.get("fail") or counts.get("cancelled"):
            return "conflict"
        if (counts.get("pass") == 0 and counts.get("fail") == 0 and counts.get("tests")
                and counts.get("skipped", 0) + counts.get("todo", 0) == counts["tests"]):
            return "skipped"
    else:
        return _other_issue(runner, text)
    return ""


def command_issue(command: str, output: str) -> str:
    """Classify only negative reports from the final suite, before a UI clips its output.

    The caller must independently verify a successful, foreground test invocation.
    Never interpret a shell string as authorization to run or retry anything.
    """
    if not isinstance(command, str) or len(command) > 20_000:
        return ""
    suite = command.strip().rstrip(";").rsplit("&&", 1)[-1].strip()
    wrapper = _ENV.match(suite)
    if wrapper:
        suite = suite[wrapper.end():]
    match = _SUITE.match(suite)
    if not match or _DISCOVERY.search(suite) or re.search(r"[;|\n&<>`]", suite):
        return ""
    return _suite_issue(" ".join(match["runner"].split()), output)


def suite_notice(receipt: dict, lang: str) -> str:
    issue = receipt.get("suite_issue")
    if issue == "skipped":
        return "tous les tests ont été ignorés" if lang == "fr" else "all tests were skipped"
    if issue == "conflict":
        return ("le bilan signale un échec malgré un code de sortie nul" if lang == "fr" else
                "test report indicates failure despite exit code zero")
    return ""


def _scope(cwd: str) -> str:
    """Only collapse obvious aliases of a relative directory. Never resolve a parent or a symlink."""
    if (not isinstance(cwd, str) or len(cwd) > 128 or cwd.startswith("/") or ".." in cwd.split("/")
            or not re.fullmatch(r"[\w./-]*", cwd)):
        return cwd
    return "/".join(part for part in cwd.split("/") if part and part != ".")


def _scoped_suite(cmd: str) -> str:
    prefix = _CD_SUITE.match(cmd)
    if prefix:
        path = prefix["path"].strip("\"'")
        if not path.startswith(("/", "-")) and ".." not in path.split("/"):
            return cmd[prefix.end():]
    return cmd


def observe(project: dict, args: dict, receipt: dict, output: str = "") -> None:
    """Record only a matching receipt. A lost result revokes an earlier pass."""
    cmd, cwd = str(args.get("command") or "").strip(), args.get("directory") or ""
    if (args.get("background") or receipt.get("background") or not cmd or receipt.get("command") != cmd
            or (receipt.get("directory") or "") != cwd):
        return
    scoped = _scoped_suite(cmd)
    wrapper = _ENV.match(scoped)
    suite = scoped[wrapper.end():] if wrapper else scoped
    match = _SUITE.match(suite)
    node = bool(_NODE.match(suite) and not _NODE_TEST.search(suite))
    if not match and not node and not _PYTHON.search(cmd):
        return
    # Validate the exact transport receipt first. Only the identity of a test
    # uses lexical aliases. Keep the actual directory for any permitted retry.
    scope = _scope(cwd) if match else cwd
    key = hashlib.sha256(json.dumps([scope, cmd]).encode()).hexdigest()[:32]
    if not match:
        _observe_script(project, key, receipt, output, node)
        return
    if _DISCOVERY.search(suite):
        return
    checks = project.setdefault("check_evidence", {})
    if key not in checks and len(checks) >= MAX_CHECKS:
        # Never evict outstanding failures, nor silently attest to a larger set.
        project["check_overflow"] = True
        return
    row = {"runner": " ".join(match["runner"].split())[:40], "head": receipt.get("head"), "status": "unknown"}
    # Once a check changed the tree, even a later explicit read-only pass
    # cannot authorize executing it automatically after another edit.
    if receipt.get("changed_during_run") or checks.get(key, {}).get("no_replay"):
        row["no_replay"] = True
    checks[key] = row
    if (receipt.get("complete") is not True or receipt.get("unverified") or receipt.get("timed_out")
            or type(receipt.get("exit")) is not int or not row["head"]):
        return
    if (wrapper or scoped != cmd) and not _ENV_PLAIN.fullmatch(suite):
        return  # shell syntax can replace or hide the suite's exit status
    if receipt["exit"] or not receipt.get("ok"):
        row["status"] = "failed"
    elif wrapper and "$" in wrapper[0] and not _positive_summary(row["runner"], output):
        return  # the variable may expand to multiple words, zero exit alone is insufficient
    elif re.search(r"[;|\n&<>$`]", suite):
        return  # the exit could be another process's
    elif issue := _suite_issue(row["runner"], output):
        # Keep the real process exit and the suite outcome distinct. No automatic replay.
        row["status"] = receipt["suite_issue"] = issue
        return
    elif receipt.get("empty_suite") or _EMPTY.search(output):
        row["status"] = "empty"
    elif receipt.get("changed_during_run"):
        row["status"] = "changed"
    else:
        row["status"] = "ok"
        # Additional evidence only for a bounded reminder, never for a permission.
        # Keep a boolean, never a copy of the test output or a path.
        if not wrapper:
            text = _COLOR.sub("", output[-8192:]).replace("\r\n", "\n")
            runner = row["runner"]
            if (_positive_summary(runner, text)
                    or (runner == "node --test" and re.search(r"(?m)^ℹ pass [1-9]\d{0,8}$", text)
                        and not _NEGATIVE.search(text))
                    or (runner.endswith("unittest") and _UNIT_RUN.search(text)
                        and re.search(r"(?m)^OK$", text) and not _NEGATIVE.search(text))):
                row["confirmed_summary"] = True
    if scoped == cmd and not wrapper and not row.get("no_replay") and replayable(receipt):
        row.update(command=cmd, directory=cwd)


def pending(project: dict, head) -> list[dict]:
    rows = (project.get("check_evidence") or {}).values()
    return [row for row in rows if row["status"] != "ok" or row["head"] != head]


def current_test(project: dict, head) -> bool:
    """A positive summary on this revision and no conflicting or unresolved evidence."""
    last = project.get("last_run") or {}
    return bool(head and head == project.get("head") and head == last.get("head")
                and last.get("complete") is True and last.get("ok") is True
                and type(last.get("exit")) is int and last["exit"] == 0
                and not any(last.get(k) for k in ("unverified", "background", "timed_out", "empty_suite",
                                                 "suite_issue", "changed_during_run"))
                and not project.get("check_overflow") and not pending(project, head)
                and not project.get("script_diagnostic")
                and any(r.get("confirmed_summary") is True for r in (project.get("check_evidence") or {}).values()))


def final_suite(project: dict, args: dict, head) -> bool:
    """Reserve one slot for a requested literal suite, never a shell chain or a repeated check."""
    cmd = args.get("command")
    cwd = args.get("directory") or ""
    if (not head or head != project.get("head") or not project.get("made")
            or project["made"][-1] != head or args.get("background") or project.get("check_overflow")
            or not isinstance(cwd, str) or not isinstance(cmd, str) or not _literal(cmd, cwd)
            or not re.fullmatch(r"(?:(?:python3? -m )?(?:pytest|unittest)|node --test)(?: .*)?", cmd)):
        return False
    # A previous attempt at this revision, even if inconclusive, already had its turn.
    return not any(row.get("head") == head for row in (project.get("check_evidence") or {}).values())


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
              "changed": "fichiers modifiés pendant le test" if fr else "files changed during the test",
              "empty": "aucun test exécuté" if fr else "no tests run",
              **{i: suite_notice({"suite_issue": i}, lang) for i in ("skipped", "conflict")}}
    lines = []
    outstanding = pending(project, head)
    for row in outstanding[:4]:
        status = labels.get(row["status"], "")
        if row["head"] != head and row["status"] != "changed":
            status = (status + ", " if status else "") + ("version antérieure" if fr else "earlier revision")
        lines.append(f"{row['runner']} ({status})")
    if len(outstanding) > 4:
        lines.append(f"+{len(outstanding) - 4}")
    if project.get("check_overflow"):
        lines.append("suivi incomplet" if fr else "incomplete tracking")
    if not lines:
        return ""
    return ("Tests à vérifier — " if fr else "Tests to verify — ") + ", ".join(lines) + "."


_REVIEW = re.compile(
    r"(?:git (?:--no-pager )?(?:status(?: (?:-sb|-s|--short|--porcelain(?:=v1)?))?|diff(?: --stat)?)"
    r"|(?:cat|head|tail|nl) (?:-- )?[\w./-]+)")
_PASSED = re.compile(r"[1-9]\d* passed(?:, [1-9]\d* warnings?)?(?: in [\d.]+s(?: \([\d:]+\))?)?")


def reviewed_head(project: dict, args: dict, output: str, prior) -> str:
    """Keep the revision of an observed root test through adjacent read-only checks.

    A hint only. Never authorize a command, change the ledger, mark a
    deliverable complete or skip the final revision and Git checks.
    """
    head = project.get("head")
    last = project.get("last_run") or {}
    cmd = args.get("command")
    if (not isinstance(cmd, str) or len(cmd) > 512 or not isinstance(head, str) or not 0 < len(head) <= 128
            or not project.get("made") or project["made"][-1] != head
            or args.get("background") or (args.get("directory") or "") not in ("", ".")
            or (last.get("directory") or "") != (args.get("directory") or "")
            or last.get("command") != cmd.strip() or not current_test(project, head)):
        return ""
    if prior == head and _REVIEW.fullmatch(cmd.strip()):
        return head
    if not re.fullmatch(r"(?:python3? -m )?pytest(?: -[qvx]+)*", cmd.strip()):
        return ""
    # No selected test, ambiguous status or omitted report earns this exemption.
    if not isinstance(output, str) or len(output) > 16384:
        return ""
    # The web runner appends this footer. Its structured exit and
    # revision were already checked above. Text alone never suffices.
    report = _COLOR.sub("", output).strip().removesuffix("\n[exit code 0]").rstrip()
    if (not report or _NEGATIVE.search(report) or _EMPTY.search(report)
            or re.search(r"(?i)\b(?:skipped|deselected|xfailed|xpassed|omitted|truncated|run-last-failure)\b", report)):
        return ""
    return head if _PASSED.fullmatch(report.splitlines()[-1].strip(" =\t")) else ""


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
