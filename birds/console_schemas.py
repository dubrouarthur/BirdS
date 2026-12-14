"""Schema of the ``run_command`` tool (birds/harness/tools/actions.py), appended to ``birds.tools.EXTRA_TOOLS``.

The console of Bird's remote computer (docs/RUNNER.md): one shell command in the working folder of the
conversation, where its files and what the earlier runs wrote still are. Offered only when Bird Runner is configured
(``Agent._allowed``), and like every extra tool only on a turn that calls for it: the person's own words ask for the
console (``turnchecks.console_wanted``, a hint), or Bird already ran a program this turn and goes on working there
(``Agent.run``). An ordinary turn keeps the trained tool block byte for byte. Pure data, no import from the harness.
"""

from __future__ import annotations

from birds.opendata_schemas import _fn

CONSOLE_NAMES = ["run_command"]
MAX_COMMAND = 16000  # characters of one command line: a heredoc that writes a file of a project fits (v5)

CONSOLE_SCHEMAS: list[dict] = [
    _fn(
        "run_command",
        "Run one shell command in the console of Bird's remote computer, in the working folder of the conversation: "
        "the attached files are there, and so is what an earlier command or program wrote (folders too: a project "
        "stays there for the session). For multi-step work create ./work/ for intermediate files. /tmp, /var/tmp "
        "and /dev/shm can disappear after each command. Keep only final deliverables at the top level. "
        "Use it to look before acting (ls -la, file, head, wc -l, unzip -l, "
        "pdfinfo), to run command-line tools on the files (unzip, zip, grep, sort, sed, awk, jq, sqlite3, pdftotext, "
        "qpdf, gs, magick, ffmpeg, tesseract, libreoffice), and to build and check real work: write a project's "
        "files, run python3, node, npm, tsc, gcc, make or pytest, and test a small web server by starting it in the "
        "background and fetching it with curl on 127.0.0.1 in the same command (it stops when the command ends). No "
        "Internet; the result says when the package registries (pip install, npm install) are reachable. One command "
        "per call; pipes, && and heredocs are fine. You get what it printed and its exit code; the files it wrote at "
        "the top of the folder are given to the user as downloads (zip a folder to give it). Not for what another "
        "tool already does, and never to answer a question you can answer directly.",
        {
            "command": {"type": "string", "maxLength": MAX_COMMAND,
                        "description": "The command line, as typed in a POSIX shell (sh)."},
        },
        ["command"],
    ),
]  # fmt: skip
CONSOLE_EXAMPLES = {"run_command": '{"command": "ls -la"}'}
CONSOLE_TEXT = {
    "run_command": ("Travaille dans la console de l'ordinateur distant de Bird : commandes sur vos fichiers, petits "
                    "projets compilés et testés, serveur local, isolé et sans accès à Internet ; vous voyez chaque "
                    "commande et sa sortie",
                    "Works in the console of Bird's remote computer: commands on your files, small projects built and "
                    "tested, a local server, isolated with no Internet access; you see each command and its output"),
    "run_command_off": ("Désactivé : la console demande l'ordinateur distant de Bird, absent de ce déploiement",
                        "Off: the console needs Bird's remote computer, which this deployment does not have"),
}  # fmt: skip
