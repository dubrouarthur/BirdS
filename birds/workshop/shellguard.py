"""Guards of the agent's shell, read from the command the MODEL chose (never from the person's message): they are
safety rails, not routing (CLAUDE.md « le modèle décide »). Plan docs/audit/2026-12-11/qwencode-atelier-PLAN.md § 2.3.

Taken from Qwen Code 0.29.9 (Apache-2.0, Qwen Team; built on Gemini CLI, Google LLC): its ShellTool refuses a
trailing ``&`` (« use is_background »), a foreground ``sleep`` of 2 s or more (the ``# intentional-sleep:`` escape is
kept), ``pkill`` / ``killall`` (« use task_stop »), an install started in the background (its
ContainerExecutionEnvironment), and hints ``is_background`` after a slow command. Its output cut (1/5 head, 4/5 tail
around « … [OUTPUT TRUNCATED] … ») is ``cut`` here.

    refusal(command, background=False, lang="fr") -> str | None   the text the model reads instead of a run
    slow_hint(duration_ms, timeout_s, lang) -> str                  "" or the hint
    cut(text, limit=30_000, lang) -> (text, was_cut)
"""

from __future__ import annotations

import re

from birds.canvas import work as workmod

CUT_AT = 30_000  # characters of a command's output the model reads at once (Qwen: 30 000)
_QUOTED = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"")
_COMMENT = re.compile(r"(?:^|\s)#.*$", re.M)
_TRAILING_AMP = re.compile(r"(?<![&|>0-9])&\s*$")
_SLEEP = re.compile(r"(?:^|[;&|(]|\bthen|\bdo|\s)\s*sleep\s+(\d+(?:\.\d+)?)(s?)\b")
_AT_START = r"(?:^|[;&|(]|\bthen\b|\bdo\b|\bsudo\b|\bexec\b|\bxargs\b)\s*"  # in command position
_KILL = re.compile(_AT_START + r"(?:(?:pkill|killall)\b|kill\s+(?:-\w+\s+)*(?:-1|0|\$\$)(?:\s|$|;))", re.M)

TEXTS = {
    "amp": {"fr": "Refusé : ne termine pas une commande par « & ». Pour un serveur ou une surveillance, relance-la avec "
                  "is_background: true (sans « & ») ; la fin te sera signalée.",
            "en": "Refused: do not end a command with « & ». For a server or a watcher, run it again with "
                  "is_background: true (without « & »); you will be told when it ends."},
    "sleep": {"fr": "Refusé : « sleep {n} » au premier plan bloque le tour. Lance la commande longue avec "
                    "is_background: true, puis lis sa sortie ; sa fin te sera signalée. (Si l'attente est voulue, "
                    "ajoute « # intentional-sleep: <raison> ».)",
              "en": "Refused: « sleep {n} » in the foreground blocks the turn. Start the long command with "
                    "is_background: true, then read its output; you will be told when it ends. (If the wait is "
                    "intended, add « # intentional-sleep: <reason> ».)"},
    "kill": {"fr": "Refusé : n'arrête pas des processus avec pkill, killall ou kill -1. Arrête une tâche de fond avec "
                   "task_stop et son identifiant.",
             "en": "Refused: do not stop processes with pkill, killall or kill -1. Stop a background task with "
                   "task_stop and its id."},
    "install_bg": {"fr": "Refusé : les installations de paquets se font au premier plan (sans is_background), pour "
                         "que leur résultat soit connu avant la suite.",
                   "en": "Refused: package installs run in the foreground (without is_background), so that their "
                         "result is known before what follows."},
    "slow": {"fr": "\nCette commande a pris {s} s. La prochaine fois, lance-la avec is_background: true ; ne la relance "
                   "pas maintenant.",
             "en": "\nThis command took {s} s. Next time, run it with is_background: true; do not run it again now."},
    "cut": {"fr": "\n… [SORTIE COUPÉE : {n} caractères retirés au milieu] …\n",
            "en": "\n… [OUTPUT TRUNCATED: {n} characters removed in the middle] …\n"},
}


def _t(key: str, lang: str, **kw) -> str:
    return TEXTS[key]["en" if lang == "en" else "fr"].format(**kw)


def _bare(command: str) -> str:
    """The command without its quoted strings: « echo "&" » or « grep 'sleep 5' » are not what they quote."""
    return _QUOTED.sub("''", command)


def refusal(command: str, *, background: bool = False, lang: str = "fr") -> str | None:
    """The refusal of ``command`` before it runs, or None (it may run)."""
    raw = str(command or "")
    bare = _bare(raw)
    code = _COMMENT.sub("", bare)  # what runs (a comment may say anything)
    if background and workmod.is_install(raw):
        return _t("install_bg", lang)
    if _TRAILING_AMP.search(code.rstrip()):
        return _t("amp", lang)
    if _KILL.search(code):
        return _t("kill", lang)
    if not background and "intentional-sleep:" not in raw:
        for m in _SLEEP.finditer(code):
            if float(m.group(1)) >= 2:
                return _t("sleep", lang, n=m.group(1))
    return None


def slow_hint(duration_ms, timeout_s: float, lang: str = "fr") -> str:
    """Qwen's hint after a foreground command that took more than max(1 s, half its time limit): next time, in the
    background."""
    if not isinstance(duration_ms, (int, float)) or isinstance(duration_ms, bool):
        return ""
    s = duration_ms / 1000
    return _t("slow", lang, s=round(s)) if s > max(1.0, float(timeout_s) / 2) else ""


def cut(text: str, limit: int = CUT_AT, lang: str = "fr") -> tuple[str, bool]:
    """``text`` within ``limit`` characters: its first fifth and last four fifths (the end holds the summary of a
    test run, the error of a build)."""
    text = str(text or "")
    if len(text) <= limit:
        return text, False
    head = limit // 5
    tail = limit - head
    return text[:head] + _t("cut", lang, n=len(text) - limit) + text[-tail:], True
