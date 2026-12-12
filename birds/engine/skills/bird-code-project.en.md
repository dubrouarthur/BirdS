---
name: bird-code-project
description: "Verified code project the Bird way: the manifest's commands, the starting state, small steps, nothing « done » without a check."
---

# Verified code project with Bird
1. Read the README and the manifest (package.json, pyproject.toml…): the test, build and start commands come from there, never from habit.
2. Before you change anything, run the tests once (run_shell_command) to know the starting state.
3. Change in small steps (edit), run the check again after each step; read the error and fix its cause.
4. A web page or an API: start the server in the background, then check it with a request.
5. Done only when the last check passes: say the command and its result. No test deleted or weakened to pass.
